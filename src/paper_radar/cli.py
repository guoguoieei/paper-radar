"""
命令行入口
==========

一条流水线串起来：

    search  →  probe  →  rank  →  download  →  report

用法示例：
    paper-radar search "生成式人工智能 物理教学" --rows 20
    paper-radar probe --email you@example.com
    paper-radar rank --top 10
    paper-radar download --mode oa
    paper-radar serve
"""

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .schema import Paper
from . import sources, probe, scoring, store, download


def _print_table(papers, show_score=True, limit=None):
    rows = papers[:limit] if limit else papers
    for i, paper in enumerate(rows, 1):
        tier = paper.availability.tier
        icon = {"oa_pdf": "🟢", "oa_landing": "🟡", "preprint": "🟣",
                "abstract": "🟠", "closed": "🔴"}.get(tier, "⚪")
        score = (paper.score or {}).get("total")
        score_txt = f"{score:>3}分" if score is not None else "  —  "
        year = paper.year or "----"
        print(f"{i:>2}. {icon} [{score_txt}] {year}  {paper.title[:52]}")
        bits = []
        if paper.venue:
            bits.append(paper.venue[:26])
        if paper.citations:
            bits.append(f"被引{paper.citations}")
        if paper.availability.note:
            bits.append(paper.availability.note)
        if bits:
            print(f"      └ {' · '.join(bits)}")


def cmd_digest(args):
    """选题雷达：把「这周读什么」变成 3 条带理由的判断。"""
    from . import digest, interest as interest_mod
    profile = interest_mod.load_profile(args.profile)
    print(f"画像：{interest_mod.describe(profile)}\n")

    result = digest.build(
        profile, rows=args.rows, top=args.top,
        email=args.email, do_probe=args.probe,
    )
    print(f"扫了 {result['scanned']} 条，去重后 {result['unique']} 篇，"
          f"挑出 {len(result['picked'])} 篇\n")

    for i, item in enumerate(result["picked"], 1):
        print(f"{i}. 【{item['score']}分】{item['title']}")
        meta = [str(item["year"] or "年份未知"), item["venue"] or "来源未知"]
        if item["citations"]:
            meta.append(f"被引{item['citations']}")
        meta.append(item["availability"])
        print(f"   {' · '.join(meta)}")
        print(f"   → {item['why']}")
        if item["doi"]:
            print(f"   DOI: {item['doi']}")
        print()

    if args.save:
        path = Path(args.data_dir) / f"digest-{args.save}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(digest.to_markdown(result), encoding="utf-8")
        print(f"已保存：{path}")

    if args.download:
        # 对全部去重文献跑策略，而不只是展示出来的那几篇
        from . import policy as policy_mod, auto
        plan_result = policy_mod.plan(result["papers"])
        print(f"自动下载策略：{policy_mod.summarize(plan_result)}\n")
        auto.execute(plan_result, Path(args.out), gap=args.gap, headless=not args.head)

    if result["errors"]:
        print(f"提示：{len(result['errors'])} 个数据源不可用，已跳过。")
    return 0


def cmd_search(args):
    papers, errors = sources.search(
        args.query, rows=args.rows, sources=tuple(args.sources), mailto=args.email,
    )
    if not papers:
        print("没有结果。" + (f"（数据源错误：{'; '.join(errors)}）" if errors else ""))
        return 1
    scoring.rank(papers, query=args.query, now_year=args.year)
    path = store.save_snapshot(papers, query=args.query, base_dir=args.data_dir)
    print(f"共 {len(papers)} 篇（去重后），已存快照 {path}\n")
    _print_table(papers, limit=args.top)
    if errors:
        print(f"\n提示：{len(errors)} 个数据源不可用，已自动跳过。")
    return 0


def cmd_probe(args):
    if args.clickable:
        papers = store.load_library(args.data_dir)
    else:
        latest_papers = store.latest_snapshot(args.data_dir)[1]
        papers = latest_papers or store.load_library(args.data_dir)
    if not papers:
        print("本地库是空的，先跑一次 search。")
        return 1
    done = probe.probe_papers(papers, email=args.email, limit=args.limit)
    store._merge_into_library(papers, Path(args.data_dir))
    print(f"\n探测完成 {done} 篇\n")
    for row in probe.summarize_tiers(papers):
        print(f"  {row['label']:<8} {row['count']:>3} 篇  {int(row['share']*100):>3}%")
    return 0


def cmd_rank(args):
    papers = store.latest_snapshot(args.data_dir)[1] or store.load_library(args.data_dir)
    if not papers:
        print("本地库是空的，先跑一次 search。")
        return 1
    scoring.rank(papers, query=args.query or "", top=args.top, now_year=args.year)
    _print_table(papers, limit=args.top)
    if args.explain and papers:
        print("\n—— 第一篇的分项解释 ——")
        for name, part in papers[0].score["breakdown"].items():
            print(f"  {name:<10} {part['score']:>3} 分（权重 {part['weight']}）：{part['why']}")
    return 0


def cmd_download(args):
    papers = store.latest_snapshot(args.data_dir)[1] or store.load_library(args.data_dir)
    if not papers:
        print("本地库是空的，先跑一次 search。")
        return 1

    # 自动模式：让策略决定下哪些、走哪条路
    if args.auto:
        from . import policy as policy_mod, auto
        plan_result = policy_mod.plan(papers)
        print(f"自动下载策略：{policy_mod.summarize(plan_result)}\n")
        records = auto.execute(plan_result, Path(args.out), gap=args.gap,
                               headless=not args.head)
        if not records:
            print("没有符合下载条件的文献。")
            return 0
        ok = sum(1 for r in records if r[1] in ("ok", "exists"))
        print(f"\n完成：成功 {ok}/{len(records)}")
        return 0

    if args.titles:
        titles = [line.strip() for line in Path(args.titles).read_text(encoding="utf-8").splitlines()
                  if line.strip()]
        records = download.download_mirror(
            titles, Path(args.out), gap=args.gap, headless=not args.head,
            chromium_path=args.chromium,
        )
    else:
        candidates = [p for p in papers
                      if p.availability.tier == "oa_pdf" and p.availability.pdf_url]
        if args.top:
            candidates = candidates[:args.top]
        if not candidates:
            print("本地库里没有可直下的 OA 全文。可先用 probe 探测，或改用 --titles 走镜像通路。")
            return 1
        print(f"准备下载 {len(candidates)} 篇开放全文…\n")
        records = download.download_oa(candidates, Path(args.out), gap=args.gap)

    report_path = download.write_report(records, Path(args.out) / "download_report.csv")
    ok = sum(1 for r in records if r[1] in ("ok", "exists"))
    print(f"\n完成：成功 {ok}/{len(records)}，清单 -> {report_path}")
    return 0


def cmd_status(args):
    info = store.meta(args.data_dir)
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_serve(args):
    from .web import serve
    serve(port=args.port, data_dir=args.data_dir)
    return 0


def cmd_genre(args):
    """体裁打标：单篇判定，或批量扫描卡片核对 genre 字段。"""
    from . import genre as genre_mod

    # 批量校验模式：扫描 memory-bank 的 Papers/cards 目录
    if args.check_cards:
        import glob
        import re
        missing, mismatch, ok = [], [], 0
        for f in sorted(glob.glob(os.path.join(args.check_cards, "*.md"))):
            text = open(f, encoding="utf-8").read()
            def _field(name):
                m = re.search(rf"^{name}:\s*\"?(.*?)\"?\s*$", text, re.M)
                return m.group(1) if m else ""
            venue, tags, title, kind = _field("venue"), _field("tags"), _field("title"), _field("kind")
            expected = genre_mod.classify_genre(venue=venue, tags=tags, title=title, kind=kind)
            current = _field("genre")
            if not current:
                missing.append(os.path.basename(f))
            elif current != expected:
                mismatch.append(f"{os.path.basename(f)}: 标「{current}」→ 应为「{expected}」")
            else:
                ok += 1
        print(f"卡片总数 {ok + len(missing) + len(mismatch)}｜一致 {ok}｜缺体裁 {len(missing)}｜不一致 {len(mismatch)}")
        for name in missing:
            print("  ❗ 缺 genre：", name)
        for line in mismatch:
            print("  ⚠️  体裁不符：", line)
        return 0

    # 单篇判定模式
    result = genre_mod.classify_genre(venue=args.venue, tags=args.tags,
                                      title=args.title, kind=args.kind)
    print(result)
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="paper-radar",
        description="文献雷达：检索 → 探测可得性 → 评分排序 → 批量下载",
    )
    parser.add_argument("--version", action="version", version=f"paper-radar {__version__}")
    parser.add_argument("--data-dir", default=str(store.DEFAULT_DIR),
                        help="本地库目录，默认 ./data")

    sub = parser.add_subparsers(dest="command", required=True)

    p_digest = sub.add_parser("digest", help="选题雷达：这周读哪几篇")
    p_digest.add_argument("--top", type=int, default=5)
    p_digest.add_argument("--rows", type=int, default=12, help="每个检索词取多少条")
    p_digest.add_argument("--email", default=sources.DEFAULT_MAILTO)
    p_digest.add_argument("--probe", action="store_true", help="顺便探测可得性（较慢）")
    p_digest.add_argument("--profile", default=None, help="自定义兴趣画像 JSON")
    p_digest.add_argument("--save", default=None, help="存成 digest-<日期>.md")
    p_digest.add_argument("--download", action="store_true",
                          help="按策略自动下载（高分推荐 + 模糊区）")
    p_digest.add_argument("--out", default="pdfs", help="PDF 落地目录")
    p_digest.add_argument("--gap", type=float, default=3.0, help="每篇间隔秒数")
    p_digest.add_argument("--head", action="store_true", help="镜像通路显示浏览器")
    p_digest.set_defaults(func=cmd_digest)

    p_search = sub.add_parser("search", help="多源检索并打分")
    p_search.add_argument("query")
    p_search.add_argument("--rows", type=int, default=20, help="每个源取多少条")
    p_search.add_argument("--top", type=int, default=15, help="终端展示前 N 条")
    p_search.add_argument("--sources", nargs="+",
                          default=["crossref", "arxiv", "openalex"],
                          choices=["crossref", "arxiv", "openalex", "bohrium"])
    p_search.add_argument("--email", default=sources.DEFAULT_MAILTO, help="礼貌池邮箱")
    p_search.add_argument("--year", type=int, default=None, help="按哪一年算时效，默认今年")
    p_search.set_defaults(func=cmd_search)

    p_probe = sub.add_parser("probe", help="探测免费可得性（Unpaywall）")
    p_probe.add_argument("--email", default=sources.DEFAULT_MAILTO)
    p_probe.add_argument("--limit", type=int, default=None)
    p_probe.add_argument("--clickable", action="store_true", help="探测本地总库而不是最近快照")
    p_probe.set_defaults(func=cmd_probe)

    p_rank = sub.add_parser("rank", help="对本地库重新打分排序")
    p_rank.add_argument("--top", type=int, default=15)
    p_rank.add_argument("--query", default="", help="重新算相关性用的查询词")
    p_rank.add_argument("--year", type=int, default=None)
    p_rank.add_argument("--explain", action="store_true", help="展开第一名的分项理由")
    p_rank.set_defaults(func=cmd_rank)

    p_dl = sub.add_parser("download", help="批量下载")
    p_dl.add_argument("--mode", choices=["oa", "mirror"], default="oa")
    p_dl.add_argument("--out", default="pdfs")
    p_dl.add_argument("--top", type=int, default=None)
    p_dl.add_argument("--titles", default=None, help="标题清单文件，存在则走镜像通路")
    p_dl.add_argument("--gap", type=float, default=2.0, help="每篇之间的间隔秒数")
    p_dl.add_argument("--head", action="store_true", help="镜像通路显示浏览器窗口")
    p_dl.add_argument("--chromium", default=None, help="chromium 可执行文件路径")
    p_dl.add_argument("--auto", action="store_true",
                      help="按策略自动决定下哪些（高分 + 模糊区）")
    p_dl.set_defaults(func=cmd_download)

    sub.add_parser("status", help="查看本地库概况").set_defaults(func=cmd_status)

    p_serve = sub.add_parser("serve", help="启动本地看板 + JSON API")
    p_serve.add_argument("--port", type=int, default=8402)
    p_serve.set_defaults(func=cmd_serve)

    p_genre = sub.add_parser("genre", help="体裁打标：单篇判定或批量核对卡片")
    p_genre.add_argument("--title", default="", help="论文题名")
    p_genre.add_argument("--venue", default="", help="出处 / 期刊 / 会议 / 学位单位")
    p_genre.add_argument("--tags", default="", help="标签，逗号分隔")
    p_genre.add_argument("--kind", default="journal",
                         choices=["journal", "thesis", "preprint", "conference"])
    p_genre.add_argument("--check-cards", default=None,
                         help="传入 Papers/cards 目录，批量核对 genre 字段")
    p_genre.set_defaults(func=cmd_genre)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
