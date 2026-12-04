"""
数据源适配器
============

每个源一个函数，统一返回 list[Paper]。
只用标准库 urllib，避免让用户为了跑一个检索装一堆依赖。

三个源的分工：
- Crossref：跨库的题录总索引，中文也能搜（有大量国内期刊 DOI），拿题录最稳。
- arXiv：预印本，物理/数学/CS 的开放全文，天生可下。
- OpenAlex：覆盖面最广，但公共 IP 容易 429，所以设计成「失败就跳过」。
"""

import json
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .schema import Paper, Availability, OA_PDF, PREPRINT

UA = "paper-radar/0.1 (+https://github.com/guoguoieei/paper-radar)"
DEFAULT_MAILTO = "radar@example.com"   # 礼貌池标识，OpenAlex/Unpaywall 都认这个


def _get_json(url, timeout=25, retries=2):
    """带 UA、带重试的 GET。429/5xx 会退避重试，最后失败就抛异常。"""
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "application/json",
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", "replace"))
        except Exception as exc:          # noqa: BLE001 - 这里就是要吞掉各种网络异常
            last = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"请求失败：{url} -> {last}")


def _year_from_crossref(item):
    for key in ("published-print", "published-online", "issued", "created"):
        parts = item.get(key, {}).get("date-parts")
        if parts and parts[0] and parts[0][0]:
            return int(parts[0][0])
    return None


def search_crossref(query, rows=20, mailto=DEFAULT_MAILTO):
    """Crossref 检索。rows 最大 100。"""
    params = urllib.parse.urlencode({
        "query": query,
        "rows": min(rows, 100),
        "select": "DOI,title,author,container-title,issued,created,"
                  "is-referenced-by-count,abstract,type,URL,short-container-title",
        "mailto": mailto,
    })
    data = _get_json(f"https://api.crossref.org/works?{params}")
    papers = []
    for item in data.get("message", {}).get("items", []):
        titles = item.get("title") or []
        if not titles:
            continue
        authors = []
        for a in item.get("author", [])[:8]:
            name = " ".join(filter(None, [a.get("given"), a.get("family")]))
            if name:
                authors.append(name)
        venue_list = item.get("container-title") or item.get("short-container-title") or []
        papers.append(Paper(
            title=titles[0].strip(),
            source="crossref",
            doi=(item.get("DOI") or "").lower(),
            year=_year_from_crossref(item),
            authors=authors,
            venue=(venue_list[0] if venue_list else ""),
            abstract=_strip_jats(item.get("abstract", "")),
            citations=int(item.get("is-referenced-by-count") or 0),
            url=item.get("URL", ""),
            kind="preprint" if item.get("type") == "posted-content" else "journal",
        ))
    return papers


def _strip_jats(html):
    """Crossref 的摘要带 JATS 标签，去掉标签留文字。"""
    import re
    text = re.sub(r"<[^>]+>", " ", html or "")
    return re.sub(r"\s+", " ", text).strip()[:1200]


def search_arxiv(query, max_results=20):
    """
    arXiv 检索，返回 Atom XML，用标准库解析。
    这里的查询语法和网页不同：all:xxx 表示全字段。
    """
    params = urllib.parse.urlencode({
        "search_query": f"all:{query}",
        "start": 0,
        "max_results": min(max_results, 50),
        "sortBy": "relevance",
    })
    url = f"https://export.arxiv.org/api/query?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as resp:
        raw = resp.read()

    ns = {"a": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(raw)
    papers = []
    for entry in root.findall("a:entry", ns):
        title = (entry.findtext("a:title", default="", namespaces=ns) or "").strip()
        title = " ".join(title.split())
        if not title:
            continue
        pdf_url = ""
        for link in entry.findall("a:link", ns):
            if link.get("title") == "pdf" or link.get("type") == "application/pdf":
                pdf_url = link.get("href", "")
        published = entry.findtext("a:published", default="", namespaces=ns) or ""
        authors = [a.findtext("a:name", default="", namespaces=ns)
                   for a in entry.findall("a:author", ns)]
        papers.append(Paper(
            title=title,
            source="arxiv",
            year=int(published[:4]) if published[:4].isdigit() else None,
            authors=[a for a in authors if a][:8],
            venue="arXiv",
            abstract=" ".join((entry.findtext("a:summary", default="", namespaces=ns) or "").split())[:1200],
            url=entry.findtext("a:id", default="", namespaces=ns) or "",
            kind="preprint",
            availability=Availability(tier=OA_PDF, pdf_url=pdf_url,
                                      host_type="preprint", note="arXiv 开放全文"),
        ))
    return papers


def search_openalex(query, per_page=20, mailto=DEFAULT_MAILTO):
    """
    OpenAlex 检索。公共出口经常 429，所以调用方要容错。
    返回的 abstract 是倒排索引（inverted index），需要还原成文字。
    """
    params = urllib.parse.urlencode({
        "search": query,
        "per-page": min(per_page, 50),
        "mailto": mailto,
    })
    data = _get_json(f"https://api.openalex.org/works?{params}", retries=1)
    papers = []
    for item in data.get("results", []):
        title = (item.get("title") or "").strip()
        if not title:
            continue
        host = (item.get("primary_location") or {}).get("source") or {}
        papers.append(Paper(
            title=title,
            source="openalex",
            doi=(item.get("doi") or "").replace("https://doi.org/", "").lower(),
            year=item.get("publication_year"),
            authors=[a.get("author", {}).get("display_name", "")
                     for a in item.get("authorships", [])[:8]],
            venue=host.get("display_name", "") or "",
            abstract=_rebuild_abstract(item.get("abstract_inverted_index")),
            citations=int(item.get("cited_by_count") or 0),
            url=item.get("id", ""),
            kind="preprint" if item.get("type") == "preprint" else "journal",
        ))
    return papers


def _rebuild_abstract(inverted):
    if not inverted:
        return ""
    pairs = []
    for word, positions in inverted.items():
        for pos in positions:
            pairs.append((pos, word))
    pairs.sort()
    return " ".join(w for _, w in pairs)[:1200]


def search(query, rows=20, sources=("crossref", "arxiv"), mailto=DEFAULT_MAILTO, quiet=False):
    """
    多源合并检索 + 按标题去重。
    sources 里某个源挂了不影响整体，失败会打印一行 warn（quiet=True 时不打印）。
    """
    merged: dict[str, Paper] = {}
    errors = []
    for name in sources:
        try:
            if name == "crossref":
                batch = search_crossref(query, rows, mailto)
            elif name == "arxiv":
                batch = search_arxiv(query, rows)
            elif name == "openalex":
                batch = search_openalex(query, rows, mailto)
            elif name == "bohrium":
                # 二级源：按次计费，只用来补题录/摘要，默认不参与每次检索
                from .sources_bohrium import search_bohrium
                batch = search_bohrium(query, rows=rows)
            else:
                errors.append(f"未知数据源：{name}")
                continue
        except Exception as exc:            # noqa: BLE001
            errors.append(f"{name}: {exc}")
            if not quiet:
                print(f"  ! {name} 不可用，已跳过（{type(exc).__name__}）")
            continue
        for paper in batch:
            key = paper.norm_title
            if not key:
                continue
            if key in merged:
                # 同一篇：优先保留有 DOI、摘要更完整的那条
                old = merged[key]
                if not old.doi and paper.doi:
                    merged[key] = paper
                elif old.doi and paper.doi and len(paper.abstract) > len(old.abstract):
                    old.abstract = paper.abstract
            else:
                merged[key] = paper
    return list(merged.values()), errors
