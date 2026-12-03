"""
选题雷达（digest）
==================

这才是这个工具真正的交付物：**一份「这周值得读的 3 篇」**。

不是 30 条标题，是 3 条带理由的判断：
    这篇为什么跟你有关、它新不新、你能不能拿到、值不值得读全文。

流程：画像里的几个检索词 → 各搜一批 → 去重 → 五维打分 → 每个方向最多留 2 篇。
为什么限制每方向 2 篇：怕 5 条全是同一个主题，看着热闹其实没增量。
"""

import datetime
from concurrent.futures import ThreadPoolExecutor

from . import sources, scoring, interest, probe as probe_mod


def _why_read(paper, now_year):
    """把分数翻译成人话，回答「凭什么读它」。"""
    parts = []
    interest_info = (paper.score or {}).get("interest") or {}
    if interest_info.get("reason"):
        parts.append(interest_info["reason"])

    if paper.year and paper.year >= now_year - 1 and paper.citations < 8:
        parts.append("刚发表、被引还少，可能是新切口")
    elif paper.citations >= 30:
        parts.append(f"被引 {paper.citations}，这个方向已有共识，适合打底")
    elif paper.citations:
        parts.append(f"被引 {paper.citations}，正在被看见")

    if paper.availability.tier in ("oa_pdf", "preprint"):
        parts.append("全文能直接拿到")
    elif paper.availability.tier == "oa_landing":
        parts.append("有免费落地页")
    elif paper.availability.tier == "abstract":
        parts.append("暂时只有题录，需走机构/馆际")
    return "；".join(parts)


def build(profile, rows=12, top=5, email=None, do_probe=False, now_year=None,
          sources_used=("crossref", "arxiv")):
    """
    生成一份选题雷达。返回 dict：queries / scanned / picked。
    do_probe=True 时会逐篇探测可得性（会多花时间，且 Unpaywall 有限流）。
    """
    now_year = now_year or datetime.date.today().year
    queries = profile.get("queries") or [profile.get("name", "")]
    merged = {}
    scanned = 0
    errors = []

    def fetch(query):
        return query, sources.search(query, rows=rows, sources=sources_used, quiet=True)

    # 几个检索词并行搜，避免串行等网络把一次摘要把人等到关页面
    with ThreadPoolExecutor(max_workers=max(1, min(5, len(queries)))) as pool:
        for query, (batch, errs) in pool.map(fetch, queries):
            scanned += len(batch)
            errors.extend(errs)
            for paper in batch:
                key = paper.norm_title
                if key and key not in merged:
                    merged[key] = paper

    papers = list(merged.values())
    if do_probe and email:
        probe_mod.probe_papers(papers, email=email, quiet=True)

    scoring.rank(papers, query=" ".join(queries), now_year=now_year, profile=profile)

    # 每个兴趣方向最多留 2 篇，避免一份清单全是同一个主题
    picked = []
    per_topic = {}
    for paper in papers:
        interest_info = (paper.score or {}).get("interest") or {}
        if interest_info.get("score", 0) < 45:
            continue                     # 跟画像没关系的不凑数
        topics = interest_info.get("topics") or ["其他"]
        main_topic = topics[0]
        if per_topic.get(main_topic, 0) >= 2:
            continue
        per_topic[main_topic] = per_topic.get(main_topic, 0) + 1
        picked.append(paper)
        if len(picked) >= top:
            break

    return {
        "queries": queries,
        "scanned": scanned,
        "unique": len(papers),
        "errors": errors,
        "picked": [{
            "title": p.title,
            "year": p.year,
            "venue": p.venue,
            "citations": p.citations,
            "doi": p.doi,
            "availability": p.availability.label,
            "score": p.score["total"],
            "why": _why_read(p, now_year),
            "topics": p.score["interest"]["topics"],
        } for p in picked],
        "papers": picked,
    }


def to_markdown(result, date_str=None):
    """把结果写成一份可留存的 Markdown。"""
    date_str = date_str or datetime.date.today().isoformat()
    lines = [f"# 文献雷达 · {date_str}", "",
             f"> 扫了 {result['scanned']} 条，去重后 {result['unique']} 篇，挑出 {len(result['picked'])} 篇。",
             ""]
    for i, item in enumerate(result["picked"], 1):
        lines.append(f"## {i}. {item['title']}")
        lines.append("")
        meta = [str(item["year"] or "年份未知"), item["venue"] or "来源未知"]
        if item["citations"]:
            meta.append(f"被引 {item['citations']}")
        meta.append(item["availability"])
        meta.append(f"总分 {item['score']}")
        lines.append(" · ".join(meta))
        lines.append("")
        lines.append(f"**为什么读**：{item['why']}")
        if item["doi"]:
            lines.append("")
            lines.append(f"DOI：`{item['doi']}`")
        lines.append("")
    return "\n".join(lines)
