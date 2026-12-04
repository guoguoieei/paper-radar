"""
体裁打标离线测试
================

不联网，只验证 classify_genre 的五类判定与优先级。
"""

from paper_radar.genre import (
    classify_genre,
    GENRE_REVIEW,
    GENRE_THESIS,
    GENRE_BENCHMARK,
    GENRE_PREPRINT,
    GENRE_JOURNAL,
)


def test_review_by_tag():
    assert classify_genre(venue="中学物理教学参考", tags=["综述"],
                          title="信息技术与物理教学融合研究的现状、热点及展望") == GENRE_REVIEW


def test_thesis_by_venue():
    assert classify_genre(venue="华南师范大学硕士学位论文",
                          title="基于知识图谱的高中物理复习课教学设计") == GENRE_THESIS


def test_thesis_by_kind():
    assert classify_genre(venue="", title="某硕士论文", kind="thesis") == GENRE_THESIS


def test_benchmark_by_venue():
    assert classify_genre(venue="ACL", title="OmniPhys 中文物理多模态基准") == GENRE_BENCHMARK


def test_preprint_by_arxiv():
    assert classify_genre(venue="arXiv 预印本", title="IntelliChain 苏格拉底式对话") == GENRE_PREPRINT


def test_preprint_by_kind():
    assert classify_genre(title="某会议论文", kind="conference") == GENRE_PREPRINT


def test_journal_fallback():
    assert classify_genre(venue="物理教师",
                          title="DeepSeek 赋能中学物理教学价值、风险与应对") == GENRE_JOURNAL


def test_empty_input_defaults_journal():
    # 什么都没给，兜底期刊论文，不抛错
    assert classify_genre() == GENRE_JOURNAL


def test_benchmark_beats_thesis():
    # 优先级：基准·评测 高于 学位论文；题名含基准关键词应优先判基准
    g = classify_genre(venue="某大学硕士学位论文", title="多模态大模型评测基准构建", kind="thesis")
    assert g == GENRE_BENCHMARK
