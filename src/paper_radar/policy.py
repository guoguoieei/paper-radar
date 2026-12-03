"""
下载策略（policy）
=================

回答一个问题：**哪些文献值得机器自动下，下到哪个通道。**

不是所有文献都要下，规则直接对应蕾子的两句话：

1. 「得分高推荐给我看的也得下载」→ 高分档，下了直接读
2. 「模糊判断不清的时候要下载」→ 中间档，光看题录判不准，下了再判

再往下的低分档不碰，省流量也省时间。

通道怎么选：
- 本身有 OA PDF 直链 → 走直下（不打开浏览器，快）
- 其余中文文献 → 走镜像站（浏览器自动化）
"""

from .schema import OA_PDF

# 总分的两条线（和五维评分的 0-100 刻度对齐）
RECOMMEND_MIN = 65     # ≥65：高分推荐，下
AMBIGUOUS_MIN = 45     # 45-64：模糊区，下了再判；<45：跳过


def plan(papers):
    """
    给一批（已打分的）文献分类。

    返回 dict：
      direct   有 OA 直链，可直接下载的 [(paper, 理由)]
      mirror   需要走镜像站的 [(paper, 理由)]
      skipped  不下载的 [(paper, 理由)]
    """
    direct, mirror, skipped = [], [], []

    for paper in papers:
        total = (paper.score or {}).get("total", 0)
        if total >= RECOMMEND_MIN:
            reason = "高分推荐，下了直接读"
        elif total >= AMBIGUOUS_MIN:
            reason = "判断模糊，下了再判"
        else:
            skipped.append((paper, f"总分 {total}，低于 {AMBIGUOUS_MIN}，不下载"))
            continue

        if paper.availability.tier == OA_PDF and paper.availability.pdf_url:
            direct.append((paper, reason))
        else:
            mirror.append((paper, reason))

    return {"direct": direct, "mirror": mirror, "skipped": skipped}


def summarize(plan_result):
    """给终端打印的一句话汇总。"""
    return (f"直下 {len(plan_result['direct'])} 篇 · "
            f"镜像 {len(plan_result['mirror'])} 篇 · "
            f"跳过 {len(plan_result['skipped'])} 篇")
