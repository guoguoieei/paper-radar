"""
离线测试
========

这些测试不联网，用 sample_data 里的真实快照跑，
所以 clone 下来 `pytest` 立刻能过，不用担心数据源限流。
"""

import json
from pathlib import Path

import pytest

from paper_radar.schema import Paper, Availability, normalize_title, OA_PDF, ABSTRACT, CLOSED
from paper_radar import scoring
from paper_radar.probe import summarize_tiers

SAMPLE = Path(__file__).resolve().parent.parent / "src" / "paper_radar" / "sample_data"


def load_sample():
    data = json.loads((SAMPLE / "demo_papers.json").read_text(encoding="utf-8"))
    return [Paper.from_dict(item) for item in data]


def test_normalize_title_ignores_punctuation():
    a = normalize_title("生成式人工智能：在初中物理教学中的应用")
    b = normalize_title("生成式人工智能 在初中物理教学中的应用")
    assert a == b
    assert a != normalize_title("生成式人工智能在高中物理教学中的应用")


def test_sample_data_is_valid():
    papers = load_sample()
    assert len(papers) >= 10
    assert all(p.title for p in papers)


def test_access_score_prefers_open_fulltext():
    open_paper = Paper(title="A", availability=Availability(tier=OA_PDF, pdf_url="x"))
    closed = Paper(title="A", availability=Availability(tier=CLOSED))
    assert scoring.score_paper(open_paper, "A")["breakdown"]["access"]["score"] > \
           scoring.score_paper(closed, "A")["breakdown"]["access"]["score"]


def test_relevance_reacts_to_query():
    paper = load_sample()[0]
    hit = scoring.score_paper(paper, paper.title, now_year=2026)
    miss = scoring.score_paper(paper, "量子色动力学 胶子禁闭", now_year=2026)
    assert hit["breakdown"]["relevance"]["score"] > miss["breakdown"]["relevance"]["score"]


def test_freshness_decays_with_age():
    old = Paper(title="A", year=2000)
    new = Paper(title="A", year=2025)
    assert scoring.score_paper(new, "A", now_year=2026)["breakdown"]["freshness"]["score"] > \
           scoring.score_paper(old, "A", now_year=2026)["breakdown"]["freshness"]["score"]


def test_rank_orders_by_total_and_writes_back():
    papers = load_sample()
    ranked = scoring.rank(papers, query="生成式人工智能 物理教学", now_year=2026)
    totals = [p.score["total"] for p in ranked]
    assert totals == sorted(totals, reverse=True)
    assert ranked[0].score["breakdown"]["access"]["why"]


def test_weights_sum_to_one():
    assert abs(sum(scoring.WEIGHTS.values()) - 1.0) < 1e-9


def test_summarize_tiers_shares_sum_to_one():
    papers = load_sample()
    rows = summarize_tiers(papers)
    assert abs(sum(r["share"] for r in rows) - 1.0) < 0.05


# ---------------- 兴趣画像 ----------------

def test_interest_matches_physics_teaching():
    from paper_radar import interest
    profile = interest.load_profile()
    paper = Paper(title="生成式人工智能赋能高中物理概念转变教学")
    result = interest.match(paper, profile)
    assert result["score"] >= 70
    assert "物理教学与概念转变" in result["topics"]


def test_interest_penalizes_offtopic():
    from paper_radar import interest
    profile = interest.load_profile()
    paper = Paper(title="量子场论中的凝聚态拓扑相变")
    result = interest.match(paper, profile)
    assert result["score"] < 30


def test_five_dim_weights_sum_to_one():
    from paper_radar import interest
    profile = interest.load_profile()
    scored = scoring.score_paper(Paper(title="物理教学"), "物理", 2026, profile)
    total_weight = sum(v["weight"] for v in scored["breakdown"].values())
    assert abs(total_weight - 1.0) < 1e-9
    assert "interest" in scored["breakdown"]


def test_interest_outranks_access_when_reading():
    """她的真实目标：读什么 > 能不能下。同一篇，兴趣分高时应压过只是能下。"""
    from paper_radar import interest
    profile = interest.load_profile()
    relevant = Paper(title="高中物理 概念转变 教学设计 实证研究")
    off_topic_oa = Paper(title="凝聚态材料 半导体器件 制备")
    off_topic_oa.availability = Availability(tier=OA_PDF, pdf_url="x")
    ranked = scoring.rank([relevant, off_topic_oa], profile=profile, now_year=2026)
    assert ranked[0].title == relevant.title


def test_knowledge_graph_is_downgraded():
    """2026-12-04：她不再关心知识图谱，KG 文献应被回避词压到低分。"""
    from paper_radar import interest
    profile = interest.load_profile()
    kg = Paper(title="基于知识图谱Neo4j的高中物理本体构建研究")
    genai = Paper(title="生成式人工智能智能体在高中物理概念教学中的应用")
    assert interest.match(kg, profile)["score"] < 35
    assert interest.match(genai, profile)["score"] > 70


# ---------------- 下载策略 ----------------

def _paper(title, total, tier="abstract", pdf_url=""):
    p = Paper(title=title, availability=Availability(tier=tier, pdf_url=pdf_url))
    p.score = {"total": total}
    return p


def test_policy_routes_high_score_to_direct_when_oa():
    from paper_radar import policy
    result = policy.plan([_paper("A", 80, "oa_pdf", "http://x/a.pdf")])
    assert len(result["direct"]) == 1
    assert len(result["mirror"]) == 0


def test_policy_sends_high_score_paywalled_to_mirror():
    from paper_radar import policy
    result = policy.plan([_paper("A", 70, "abstract")])
    assert len(result["mirror"]) == 1
    assert "高分推荐" in result["mirror"][0][1]


def test_policy_ambiguous_band_downloads():
    from paper_radar import policy
    result = policy.plan([_paper("A", 50, "abstract")])
    assert len(result["mirror"]) == 1
    assert "模糊" in result["mirror"][0][1]


def test_policy_skips_low_score():
    from paper_radar import policy
    result = policy.plan([_paper("A", 20)])
    assert len(result["skipped"]) == 1
    assert not result["direct"] and not result["mirror"]
