"""
可得性探测（probe）
==================

这是「文献雷达」区别于普通爬虫的地方。

普通爬虫只给你一堆题录，你还得自己一篇篇点开看能不能下。
probe 干的事是：拿到 DOI 后，去问 Unpaywall（一个专门记录「哪里有免费版本」
的开放数据库），直接告诉你这篇现在能不能白拿、从哪个链接拿。

Unpaywall 是什么：它由 OurResearch 维护，收录全球几千万篇文献的开放获取
（Open Access，简称 OA）副本位置。免费、无需注册，只要带一个邮箱参数即可。
"""

import urllib.parse
import urllib.request
import json

from .schema import Availability, Paper, OA_PDF, OA_LANDING, PREPRINT, ABSTRACT, CLOSED

UA = "paper-radar/0.1 (+https://github.com/guoguoieei/paper-radar)"


def probe_doi(doi, email):
    """
    用 DOI 去 Unpaywall 查免费版本。
    返回 Availability；查不到或出错时给 ABSTRACT（保守判断，不夸大可得性）。
    """
    if not doi:
        return Availability(tier=ABSTRACT, note="没有 DOI，无法自动探测")
    url = f"https://api.unpaywall.org/v2/{urllib.parse.quote(doi)}" \
          f"?email={urllib.parse.quote(email)}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as exc:                 # noqa: BLE001
        return Availability(tier=ABSTRACT, note=f"探测失败：{type(exc).__name__}")

    best = data.get("best_oa_location") or {}
    is_oa = bool(data.get("is_oa"))
    if not is_oa:
        return Availability(tier=CLOSED, note="Unpaywall 未找到任何免费版本")

    pdf = best.get("url_for_pdf") or ""
    landing = best.get("url_for_landing_page") or best.get("url") or ""
    host = best.get("host_type") or ""
    note_bits = []
    if host == "repository":
        note_bits.append("机构库/仓储有副本")
    elif host == "publisher":
        note_bits.append("出版方自行开放")
    if data.get("oa_status"):
        note_bits.append(f"OA 状态 {data['oa_status']}")

    tier = OA_PDF if pdf else (OA_LANDING if landing else ABSTRACT)
    return Availability(
        tier=tier,
        pdf_url=pdf,
        landing_url=landing,
        host_type=host,
        license=best.get("license") or "",
        note="，".join(note_bits) or "存在免费版本",
    )


def probe_papers(papers, email, limit=None, quiet=False):
    """
    批量探测。已有 availability（例如 arXiv 自带 pdf 链接）的不重复请求。
    返回被探测的篇数，结果就地写回 paper.availability。
    """
    done = 0
    for paper in papers:
        if limit is not None and done >= limit:
            break
        if paper.availability.pdf_url and paper.availability.tier == OA_PDF:
            continue
        if paper.kind == "preprint" and paper.source == "arxiv":
            continue
        paper.availability = probe_doi(paper.doi, email)
        done += 1
        if not quiet:
            print(f"  · {paper.title[:40]} → {paper.availability.label}")
    return done


def summarize_tiers(papers):
    """按可得性分层统计，给出「这批文献里有几篇能白拿」的结论。"""
    from .schema import TIER_ORDER
    counts = {}
    for paper in papers:
        counts[paper.availability.tier] = counts.get(paper.availability.tier, 0) + 1
    ordered = sorted(counts.items(), key=lambda kv: TIER_ORDER.get(kv[0], 9))
    total = sum(counts.values()) or 1
    return [{
        "tier": tier,
        "label": Availability(tier=tier).label,
        "count": count,
        "share": round(count / total, 2),
    } for tier, count in ordered]
