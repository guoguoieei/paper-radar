"""
体裁自动打标（genre classification）
====================================

一篇文献按「体裁」分成五类，和主题书架（A/K/T/X/J/R）是两个独立维度：

    综述          对某领域现状 / 热点 / 进展做系统梳理的文章
    学位论文      硕士 / 博士学位论文（thesis）
    基准/评测     构建数据集、基准（benchmark），或做多模型横评的文章
    预印本/会议  arXiv 等预印本，或会议论文（preprint / conference）
    期刊论文     其余正式发表的中文期刊文章（journal，兜底类）

判定优先级（从高到低，命中即停）：
    基准·评测  >  学位论文  >  综述  >  预印本·会议  >  期刊论文

输入可以只给题名，也可以补齐 venue（出处）、tags（标签）、kind（原始文献类型）。
"""

from __future__ import annotations

# 五类体裁的固定取值，和 memory-bank 卡片 frontmatter 的 genre 字段保持一致
GENRE_REVIEW = "综述"
GENRE_THESIS = "学位论文"
GENRE_BENCHMARK = "基准/评测"
GENRE_PREPRINT = "预印本/会议"
GENRE_JOURNAL = "期刊论文"

_ALL = (
    GENRE_REVIEW,
    GENRE_THESIS,
    GENRE_BENCHMARK,
    GENRE_PREPRINT,
    GENRE_JOURNAL,
)


def classify_genre(venue: str = "", tags: str | list[str] | None = None,
                   title: str = "", kind: str = "journal") -> str:
    """根据题录信息判断体裁，返回五类之一。

    参数：
        venue: 出处 / 期刊 / 会议 / 学位授予单位，例如「中学物理教学参考」
        tags:  卡片标签列表，或逗号分隔的标签串
        title: 论文题名
        kind:  原始文献类型，取值 journal / thesis / preprint / conference

    说明：
        判定是启发式规则（关键词 + 原始类型），不是模型推断；
        拿不准时兜底为「期刊论文」，人工再复核。
    """
    venue = venue or ""
    title = title or ""
    kind = (kind or "journal").lower()

    # tags 统一成小写串，便于关键词包含判断
    if isinstance(tags, list):
        tag_text = " ".join(tags)
    else:
        tag_text = tags or ""
    blob = f"{venue} {tag_text} {title}".lower()

    # 1) 基准·评测：题名/出处里出现 benchmark、基准、评测、横评等关键词
    benchmark_hints = ("benchmark", "基准", "评测", "横评", "比价模型", "多模态基准")
    if any(h in blob for h in benchmark_hints) or "acl" in venue.lower():
        return GENRE_BENCHMARK

    # 2) 学位论文：出处写明「学位论文」，或原始类型是 thesis
    if "学位论文" in venue or kind == "thesis":
        return GENRE_THESIS

    # 3) 综述：标签带综述，或题名是「现状·热点·展望 / 进展与启示 / 研究热点」这类梳理型
    review_hints = ("综述", "现状、热点及展望", "进展与本土启示", "研究热点", "研究现状与")
    if "综述" in tag_text or any(h in title for h in review_hints):
        return GENRE_REVIEW

    # 4) 预印本·会议：arXiv 预印本，或会议论文
    if "arxiv" in venue.lower() or kind in ("preprint", "conference"):
        return GENRE_PREPRINT

    # 5) 兜底：正式期刊论文
    return GENRE_JOURNAL


if __name__ == "__main__":
    # 手动自测：python -m paper_radar.genre
    demo = [
        {"venue": "中学物理教学参考", "title": "信息技术与物理教学融合研究的现状、热点及展望", "tags": ["综述"]},
        {"venue": "华南师范大学硕士学位论文", "title": "基于知识图谱的高中物理复习课教学设计", "kind": "thesis"},
        {"venue": "ACL", "title": "OmniPhys 中文物理多模态基准", "tags": ["国际/综述"]},
        {"venue": "arXiv 预印本", "title": "IntelliChain 苏格拉底式对话", "kind": "preprint"},
        {"venue": "物理教师", "title": "DeepSeek 赋能中学物理教学价值、风险与应对"},
    ]
    for d in demo:
        print(classify_genre(**d), "<-", d["title"])
