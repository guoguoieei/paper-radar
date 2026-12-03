"""
五维评分
========

为什么要评分：检索回来 20 篇，全部读完是不可能的。
雷达的价值不是「给你 20 个标题」，而是「告诉你先读哪 3 篇」。

**默认的五维重心在「值不值得读」，不是「能不能下」**：
- 兴趣度 interest：这篇跟你关心的方向有多近（权重最高）
- 时效度 freshness：是不是新东西，老经典单独看被引
- 权威度 authority：来源类型 + 被引 + 是否核心刊
- 相关性 relevance：这次查询词命中得实不实
- 可得性 access：能不能拿到全文（够用就行，不再主导排序）

四维模式（不传 profile）仍然保留，方便纯检索场景和旧测试。
"""

import re

# 四维：纯检索场景
WEIGHTS = {"access": 0.30, "relevance": 0.30, "authority": 0.25, "freshness": 0.15}

# 五维：带兴趣画像，重心转向「我想不想读」
WEIGHTS_WITH_INTEREST = {
    "interest": 0.40, "freshness": 0.18, "authority": 0.16,
    "relevance": 0.14, "access": 0.12,
}

# 核心期刊/权威出版方关键词，命中加分。可按学科自行扩充。
CORE_VENUE_HINTS = (
    "学报", "journal", "review", "nature", "science", "cell", "physics",
    "教育研究", "课程", "电化教育", "开放教育", "中国电化教育", "现代教育技术",
    "物理教师", "大学物理", "物理教学",
)

STRONG_SCHOOL_HINTS = ("大学", "学院", "研究院", "科学院")


def _tokens(text):
    """把查询切成词：中文按 2 字滑窗，英文按空格。用于算命中率。"""
    text = (text or "").lower()
    words = re.findall(r"[a-z][a-z0-9\-]+", text)
    cjk = re.findall(r"[\u4e00-\u9fff]+", text)
    grams = []
    for seg in cjk:
        if len(seg) <= 2:
            grams.append(seg)
        else:
            grams.extend(seg[i:i + 2] for i in range(len(seg) - 1))
    return set(words) | set(grams)


def score_paper(paper, query="", now_year=None, profile=None):
    """
    返回 dict：total（0-100）、各维分、以及每维的理由。
    profile 不为空时启用五维（兴趣度优先）。
    """
    import datetime
    from .interest import match

    now_year = now_year or datetime.date.today().year

    # ---- 可得性 ----
    tier = paper.availability.tier
    access_map = {"oa_pdf": 100, "oa_landing": 78, "preprint": 85,
                  "abstract": 35, "closed": 10}
    access = access_map.get(tier, 30)
    access_why = f"{paper.availability.label}" + (
        f"（{paper.availability.note}）" if paper.availability.note else "")

    # ---- 相关性 ----
    q_tokens = _tokens(query)
    body = f"{paper.title} {paper.abstract} {paper.venue}"
    if q_tokens:
        hit = len(q_tokens & _tokens(body))
        title_hit = len(q_tokens & _tokens(paper.title))
        ratio = min(1.0, (hit / len(q_tokens)) * 0.7
                    + (title_hit / max(1, len(q_tokens))) * 0.5)
        relevance = round(ratio * 100)
        relevance_why = f"命中 {hit}/{len(q_tokens)} 个查询词，标题命中 {title_hit} 个"
    else:
        relevance, relevance_why = 60, "未提供查询词，给中性分"

    # ---- 权威度 ----
    authority = 45
    venue = (paper.venue or "").lower()
    if any(h in venue for h in CORE_VENUE_HINTS):
        authority += 20
    if paper.kind == "thesis" and any(h in (paper.venue or "") for h in STRONG_SCHOOL_HINTS):
        authority += 12
    if paper.kind == "preprint":
        authority -= 10
    authority += min(25, paper.citations * 1.0
                     if paper.citations < 10 else 10 + (paper.citations - 10) * 0.5)
    authority = max(5, min(100, round(authority)))
    authority_why = f"{paper.venue or '来源未知'}；被引 {paper.citations} 次"

    # ---- 时效度 ----
    if paper.year:
        age = max(0, now_year - paper.year)
        freshness = max(0, round(100 - age * 7))
        freshness_why = f"{paper.year} 年，距今 {age} 年"
    else:
        freshness, freshness_why = 50, "年份未知"

    breakdown = {
        "access": {"score": access, "weight": 0, "why": access_why},
        "relevance": {"score": relevance, "weight": 0, "why": relevance_why},
        "authority": {"score": authority, "weight": 0, "why": authority_why},
        "freshness": {"score": freshness, "weight": 0, "why": freshness_why},
    }

    if profile:
        interest = match(paper, profile)
        weights = WEIGHTS_WITH_INTEREST
        breakdown["interest"] = {"score": interest["score"],
                                 "weight": weights["interest"],
                                 "why": interest["reason"]}
        breakdown["access"]["weight"] = weights["access"]
        breakdown["relevance"]["weight"] = weights["relevance"]
        breakdown["authority"]["weight"] = weights["authority"]
        breakdown["freshness"]["weight"] = weights["freshness"]
        total = round(sum(breakdown[k]["score"] * weights[k] for k in weights))
        return {"total": total, "breakdown": breakdown, "interest": interest}

    weights = WEIGHTS
    breakdown["access"]["weight"] = weights["access"]
    breakdown["relevance"]["weight"] = weights["relevance"]
    breakdown["authority"]["weight"] = weights["authority"]
    breakdown["freshness"]["weight"] = weights["freshness"]
    total = round(sum(breakdown[k]["score"] * weights[k] for k in weights))
    return {"total": total, "breakdown": breakdown}


def rank(papers, query="", top=None, now_year=None, profile=None):
    """给一批文献打分并排序，结果写回 paper.score。"""
    for paper in papers:
        paper.score = score_paper(paper, query, now_year, profile)
    papers.sort(key=lambda p: p.score["total"], reverse=True)
    return papers[:top] if top else papers
