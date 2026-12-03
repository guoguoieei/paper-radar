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
