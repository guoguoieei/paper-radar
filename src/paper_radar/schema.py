"""
数据模型
========

整个工具只围绕一个对象转：Paper（一篇文献）。

想清楚一件事：文献不是「有」或「没有」，而是分层能拿到多少。
所以每篇 Paper 都带一个 availability（可得性）字段，取值见 AccessTier。
"""

from dataclasses import dataclass, field, asdict
from typing import Any


# ---------------- 可得性分层 ----------------
# 这一层是项目的核心概念：判断一篇论文「现在能不能读到、读到多少」。
OA_PDF = "oa_pdf"          # 有开放获取 PDF 直链，直接能下
OA_LANDING = "oa_landing"  # 有免费落地页，点进去能看/能下
PREPRINT = "preprint"      # 只有预印本（arXiv 等），非正式发表版
ABSTRACT = "abstract"      # 只有题录 + 摘要 + 目录，正文在墙后
CLOSED = "closed"          # 连摘要都受限

TIER_LABEL = {
    OA_PDF: "开放全文",
    OA_LANDING: "免费落地页",
    PREPRINT: "预印本",
    ABSTRACT: "仅题录摘要",
    CLOSED: "付费墙",
}

# 从「最容易拿到」到「最难拿到」的排序权重，用于汇总和展示
TIER_ORDER = {OA_PDF: 0, OA_LANDING: 1, PREPRINT: 2, ABSTRACT: 3, CLOSED: 4}


@dataclass
class Availability:
    """一篇文献的可得性探测结果。"""
    tier: str = ABSTRACT
    pdf_url: str = ""          # 能直接拿到 PDF 的地址（没有就空）
    landing_url: str = ""      # 免费落地页
    host_type: str = ""        # repository / publisher / preprint
    license: str = ""
    note: str = ""             # 人话解释，例如「有 PMC 版本」

    @property
    def label(self):
        return TIER_LABEL.get(self.tier, self.tier)


@dataclass
class Paper:
    """一篇文献的题录信息 + 可得性。"""
    title: str
    source: str = ""                 # 来自哪个源：crossref / arxiv / openalex / cnki
    doi: str = ""
    year: int | None = None
    authors: list[str] = field(default_factory=list)
    venue: str = ""                  # 期刊 / 会议 / 学位授予单位
    abstract: str = ""
    citations: int = 0
    url: str = ""
    kind: str = "journal"            # journal / thesis / preprint / conference
    availability: Availability = field(default_factory=Availability)
    score: dict[str, Any] | None = None   # 由 scoring 模块填充

    def to_dict(self):
        data = asdict(self)
        data["availability"]["label"] = self.availability.label
        return data

    @classmethod
    def from_dict(cls, data):
        availability = Availability(**{k: v for k, v in data.get("availability", {}).items()
                                       if k != "label"})
        fields = {k: v for k, v in data.items() if k not in ("availability",)}
        paper = cls(**fields)
        paper.availability = availability
        return paper

    @property
    def norm_title(self):
        return normalize_title(self.title)


def normalize_title(text: str) -> str:
    """
    标题归一化：只留字母数字和汉字，去掉空格、标点、全角符号。
    用途是判重和「检索结果是不是我要的那篇」。
    """
    import re
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", (text or "").lower())
