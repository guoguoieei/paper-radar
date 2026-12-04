"""
二级源：博尔（Bohrium）
=======================

为什么叫「二级源」：一级源（Crossref / arXiv / OpenAlex）只看公开题录元数据，
拿不到中文刊的卷期页、中文摘要、平台 OA 状态。博尔是聚合库，这些字段它都有，
所以定位是「一级源筛出候选 → 博尔补全细节」，而不是让它当主检索。

三个必须知道的事实（都是实测出来的，不是猜的）：
1. 它按次计费（约 ¥0.05/次检索，翻页另算），所以这里做了磁盘缓存，
   同一个查询第二次跑不再花钱。
2. 它的 --year-from / --year-to 参数实际不生效（限 2025 仍返回 2010 的文章），
   年份过滤必须在本地做。
3. 它的排序是纯语义召回，不认刊名，噪声很大 —— 所以只负责补字段，
   值不值得读仍然交给 scoring 模块。

还有一个反直觉的字段命名（实测确认，别被名字骗了）：
    enName / enAbstract 装的是「中文」内容
    zhName / zhAbstract 装的是「英文」内容
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .schema import Paper, Availability, OA_LANDING, ABSTRACT

TIMEOUT = 90           # 单次 CLI 调用最长等待秒数
DEFAULT_SIZE = 10      # 一页条数：翻页会重复计费，默认只要一页


def available():
    """本机有没有 bohr CLI。没有就静默降级，不阻塞主流程。"""
    return shutil.which("bohr") is not None


def _cache_dir(base_dir=None):
    root = Path(base_dir or os.environ.get("PAPER_RADAR_DATA", Path.cwd() / "data"))
    return root / "cache" / "bohrium"


def _cache_key(cmd):
    """用完整命令做指纹：参数一变就是另一条缓存，不会串味。"""
    return hashlib.sha1(" ".join(cmd).encode("utf-8")).hexdigest()[:16]


def _has_cjk(text):
    return any("\u4e00" <= ch <= "\u9fff" for ch in (text or ""))


def _split_words(query, limit=4):
    """
    把一句人话切成检索关键词。
    博尔的 --word 是必填的，而且它更认「短语」而不是整句，
    所以按空格/标点切开，留长度 >= 2 的片段。
    """
    parts = re.split(r"[\s,，。、;；:：!！?？]+", query or "")
    words = [p for p in parts if len(p) >= 2]
    return words[:limit] or [query]


def _parse_venue(raw):
    """
    博尔的 publicationEnName 把「刊名 卷(期), 页码, 年」揉成一个字符串，例如：
        清华大学教育研究 4, 32-38, 2019
        西北师大学报: 社会科学版 57 (5), 52-60, 2020
    这里把它拆回 刊名 / 卷 / 期 / 页 / 年，拆不出来就整串当刊名。
    """
    text = (raw or "").strip()
    match = re.match(
        r"^(?P<venue>.*?)\s+(?P<vol>\d+)\s*(?:\(\s*(?P<iss>\d+)\s*\))?\s*,"
        r"\s*(?P<pages>[0-9\-–~]+)\s*,\s*(?P<year>\d{4})\s*$",
        text,
    )
    if not match:
        return text, "", "", ""
    return (match.group("venue").strip(), match.group("vol"),
            match.group("iss") or "", match.group("year"))


def _map_item(item):
    """博尔的一条记录 → 我们的 Paper。字段名反着来，这里统一正过来。"""
    zh_title = (item.get("enName") or "").strip()      # 名字叫 en，内容是中文
    en_title = (item.get("zhName") or "").strip()      # 名字叫 zh，内容是英文

    if _has_cjk(zh_title):
        title = zh_title
    elif _has_cjk(en_title):
        title = en_title
    else:
        title = zh_title or en_title
    if not title:
        return None

    zh_abs = (item.get("enAbstract") or "").strip()
    en_abs = (item.get("zhAbstract") or "").strip()
    abstract = zh_abs if _has_cjk(zh_abs) else en_abs
    abstract = re.sub(r"\s+", " ", abstract)[:1200]

    venue, volume, issue, venue_year = _parse_venue(item.get("publicationEnName"))
    cover = (item.get("coverDateStart") or "")[:4]
    year = int(cover) if cover.isdigit() else (int(venue_year) if venue_year.isdigit() else None)

    oa = (item.get("openAccess") or "").lower()
    if oa in ("open", "oa", "openaccess", "gold", "hybrid"):
        availability = Availability(tier=OA_LANDING, host_type="publisher",
                                    note="博尔标记为开放获取")
    elif item.get("pdfFlag"):
        availability = Availability(tier=OA_LANDING, host_type="publisher",
                                    note="博尔平台有 PDF（可能要登录）")
    else:
        availability = Availability(tier=ABSTRACT, note="仅题录摘要")

    authors = []
    for a in item.get("authors") or []:
        # 中文库常把多作者塞进一个字符串，用顿号/逗号分隔
        authors.extend(x.strip() for x in re.split(r"[，,、;；]", a) if x.strip())

    return Paper(
        title=title,
        source="bohrium",
        doi=(item.get("doi") or "").lower(),
        year=year,
        authors=authors[:8],
        venue=venue,
        abstract=abstract,
        citations=int(item.get("citationNums") or 0),
        url=item.get("paperUrl") or "",
        kind="preprint" if item.get("isPP") else "journal",
        availability=availability,
    )


def search_bohrium(query, rows=DEFAULT_SIZE, page=1, words=None, base_dir=None,
                   use_cache=True, quiet=True):
    """
    调 bohr CLI 做一次检索，返回 list[Paper]。

    计费保护：结果先落缓存再解析，同参数重复调用不重复扣费。
    CLI 不在、调用失败、返回不是合法 JSON —— 都抛异常交给上层跳过。
    """
    if not available():
        raise RuntimeError("未找到 bohr CLI（npm i -g @dptech-corp/bohr-cli）")

    words = words or _split_words(query)
    cmd = ["bohr", "paper", "search", query, "-o", "json", "-y",
           "--size", str(rows), "--page", str(page)]
    for word in words:
        cmd += ["--word", word]

    cache_path = _cache_dir(base_dir) / f"{_cache_key(cmd)}.json"
    if use_cache and cache_path.exists():
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
    else:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "").strip()[-300:]
            raise RuntimeError(f"bohr 调用失败：{tail}")
        payload = json.loads(proc.stdout)      # 不是 JSON 会直接抛 JSONDecodeError
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    items = (payload.get("data") or {}).get("items") or []
    papers = [p for p in (_map_item(item) for item in items) if p]
    if not quiet:
        print(f"  · 博尔补全 {len(papers)} 条题录")
    return papers
