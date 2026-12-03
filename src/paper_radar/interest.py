"""
兴趣匹配（interest）
===================

雷达真正的核心不是「能不能下」，而是「这篇跟我有没有关系」。

所以这里放一份可改的「兴趣画像」（profile.json）：
- topics：你在意的几个方向，每个带权重和关键词
- avoid：你不想看的领域，命中扣分
- queries：雷达默认扫的检索词

改 profile.json 就等于改雷达的口味，不用动一行代码。
"""

import json
from pathlib import Path

DEFAULT_PROFILE = Path(__file__).resolve().parent / "profile.json"


def load_profile(path=None):
    path = Path(path) if path else DEFAULT_PROFILE
    return json.loads(path.read_text(encoding="utf-8"))


def _norm(text):
    return (text or "").lower().replace("　", " ")


def match(paper, profile):
    """
    判断一篇文献跟兴趣画像的匹配度。

    返回 dict：
      score     0-100 的兴趣分
      topics    命中的方向（按权重排序）
      hits      命中的关键词
      avoids    命中的回避词
      reason    一句话说明
    """
    body = _norm(f"{paper.title} {paper.abstract} {paper.venue}")

    topic_hits = []
    all_hits = []
    for topic in profile.get("topics", []):
        # must 是「门槛词」：一个都没命中，说明这个方向不算数
        # （避免「大概念」「教学设计」这种通用词把小学数学也拉进物理方向）
        must = topic.get("must") or []
        if must and not any(_norm(word) in body for word in must):
            continue
        matched = [kw for kw in topic.get("keywords", []) if _norm(kw) in body]
        if matched:
            # 标题命中的词更值钱
            title_bonus = sum(1 for kw in matched if _norm(kw) in _norm(paper.title))
            strength = len(matched) + title_bonus * 0.8
            topic_hits.append({
                "name": topic["name"],
                "weight": topic.get("weight", 1.0),
                "hits": matched,
                "strength": strength,
            })
            all_hits.extend(matched)

    avoid_hits = [item for item in profile.get("avoid", [])
                  if _norm(item["word"]) in body]

    if not topic_hits:
        score = 20
        reason = "没命中任何兴趣方向"
    else:
        # 匹配最强的那个方向为主，其余方向给少量加成
        topic_hits.sort(key=lambda t: t["strength"] * t["weight"], reverse=True)
        best = topic_hits[0]
        score = 55 + min(30, best["strength"] * 4) + best["weight"] * 10
        score += min(8, max(0, len(topic_hits) - 1) * 2)
        score = min(100, round(score))
        names = "、".join(t["name"] for t in topic_hits[:2])
        reason = f"命中【{names}】，关键词 {'/'.join(all_hits[:4])}"

    # 学科门槛：画像主线是物理，非物理学科的重教学类文献降权而不是排除
    # （保留一点「跨学科方法可借鉴」的空间，但别让它挤掉真正对口的）
    gate = profile.get("subject_gate") or {}
    gate_missed = bool(gate) and _norm(gate.get("word", "")) not in body
    if gate_missed:
        score = max(0, score - gate.get("penalty", 10))
        reason += f"；{gate.get('note', '非本学科')}"

    for item in avoid_hits:
        score = max(0, score - item.get("penalty", 10))

    if avoid_hits:
        reason += f"；但踩到回避词 {'/'.join(a['word'] for a in avoid_hits)}"

    return {
        "score": score,
        "topics": [t["name"] for t in topic_hits],
        "hits": all_hits[:8],
        "avoids": [a["word"] for a in avoid_hits],
        "reason": reason,
    }


def describe(profile):
    """给 CLI 用的一句话画像说明。"""
    names = " / ".join(t["name"] for t in profile.get("topics", []))
    return f"{profile.get('name', '兴趣画像')}：{names}"
