"""
自动执行（auto）
================

把策略（policy）和下载器（download）接起来：
机器自己判断「下哪些、走哪条路」，然后一口气跑完，最后给一份清单。

两条触发场景，对应蕾子的原话：
- 高分推荐 → 自动下，下了直接读
- 模糊不清 → 自动下，下了再判
"""

from pathlib import Path

from . import policy, download


def execute(plan_result, out_dir, gap=3.0, headless=True, quiet=False):
    """
    按策略执行下载。
    镜像站没配置时，只跑 OA 直下，并提示镜像部分被跳过。
    返回合并后的记录列表。
    """
    out = Path(out_dir)
    records = []

    # 1) OA 直链：直接 urllib 下载，不启动浏览器
    direct_papers = [paper for paper, _ in plan_result["direct"]]
    if direct_papers:
        if not quiet:
            print(f"—— 直下 {len(direct_papers)} 篇 ——")
        records.extend(download.download_oa(direct_papers, out, gap=gap, quiet=quiet))

    # 2) 镜像部分：有配置才跑，缺配置不报错，给人话提示
    mirror_papers = [paper for paper, _ in plan_result["mirror"]]
    if mirror_papers:
        if download.mirror_config():
            if not quiet:
                print(f"—— 镜像站下载 {len(mirror_papers)} 篇 ——")
            records.extend(download.download_mirror(
                mirror_papers, out, gap=max(gap, 5.0), headless=headless, quiet=quiet))
        elif not quiet:
            print(f"—— 跳过 {len(mirror_papers)} 篇：镜像站未配置 "
                  "（设置 PAPER_RADAR_USER 等环境变量后可自动下载）——")

    if records:
        download.write_report(records, out / "download_report.csv")
    return records
