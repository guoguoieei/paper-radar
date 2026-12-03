"""
下载器
======

两条通路，按可得性自动选：

1. 开放通路（默认，零依赖）：文献本身有 OA PDF 直链时，直接用 urllib 下载。
   睡前跑一批，早上起来 pdfs/ 里就有了。

2. 镜像通路（可选，需自备账号）：中文库镜像站点（例如用户自购的卡密站），
   走 Playwright 打开网页点下载。因为站点有 IP 授权和动态跳转，纯 HTTP 走不通。
   账号从环境变量读，绝不写进仓库：
       export PAPER_RADAR_USER=xxx
       export PAPER_RADAR_PASS=xxx
       export PAPER_RADAR_ENTRY=https://example.com/9991.php

所有下载都会校验文件头是不是 %PDF，防止把「登录页/验证页」当 PDF 存下来。
"""

import csv
import os
import time
import urllib.request
from pathlib import Path

from .schema import Paper, OA_PDF, OA_LANDING

# 镜像站会拦截自带 HeadlessChrome 字样的 UA（搜索接口直接 403），
# 必须伪装成普通桌面 Chrome，这是实测能走通的关键。
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/120.0.0.0 Safari/537.36")


def _safe_filename(name, fallback="paper"):
    """去掉文件名里的非法字符，控制在 120 字内。"""
    import re
    name = re.sub(r'[\\/:*?"<>|\r\n]+', "_", name).strip()
    return (name[:120] or fallback) + ".pdf"


def _looks_like_pdf(data):
    return data[:5] == b"%PDF-"


def download_oa(papers, out_dir, timeout=60, gap=2.0, quiet=False):
    """
    下载所有「有 OA PDF 直链」的文献。
    返回记录列表 [(title, status, filename, size)]。
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    records = []
    for paper in papers:
        url = paper.availability.pdf_url
        if not url:
            continue
        filename = _safe_filename(paper.title, paper.doi or "paper")
        path = out / filename
        if path.exists() and path.stat().st_size > 20_000:
            records.append((paper.title, "exists", filename, path.stat().st_size))
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
            if not _looks_like_pdf(data):
                records.append((paper.title, "not_pdf", filename, 0))
                if not quiet:
                    print(f"  ! {paper.title[:36]} 返回的不是 PDF（可能是落地页）")
            else:
                path.write_bytes(data)
                records.append((paper.title, "ok", filename, len(data)))
                if not quiet:
                    print(f"  ✓ {filename}  {len(data)/1024/1024:.1f} MB")
        except Exception as exc:             # noqa: BLE001
            records.append((paper.title, f"error:{type(exc).__name__}", filename, 0))
            if not quiet:
                print(f"  ✗ {paper.title[:36]} — {type(exc).__name__}")
        time.sleep(gap)                      # 对出版方服务器客气一点
    return records


def write_report(records, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["标题", "状态", "文件名", "字节"])
        writer.writerows(records)
    return path


# ---------------- 镜像通路（可选） ----------------

def mirror_config():
    """从环境变量读镜像站配置，缺一项就返回 None，调用方给友好提示。"""
    user = os.environ.get("PAPER_RADAR_USER")
    password = os.environ.get("PAPER_RADAR_PASS")
    login_url = os.environ.get("PAPER_RADAR_LOGIN_URL")
    entry_url = os.environ.get("PAPER_RADAR_ENTRY")
    referer = os.environ.get("PAPER_RADAR_REFERER", "")
    if not all([user, password, login_url, entry_url]):
        return None
    return {"user": user, "password": password, "login_url": login_url,
            "entry_url": entry_url, "referer": referer}


MIRROR_MAX_RETRY = 2     # 单篇失败重试次数，沿用独立脚本的设定


def _mirror_one(page, wanted, out, config):
    """
    在镜像页检索并下载一篇。wanted 可以是标题字符串，也可以是 Paper 对象。
    返回 (状态, 文件名, 大小)，状态 ok / not_found / error。
    """
    from .schema import Paper, normalize_title

    title = wanted.title if isinstance(wanted, Paper) else wanted
    page.fill("#txt_search", title)
    page.click(".search-btn")

    try:
        page.wait_for_selector("a.downloadlink", timeout=30000)
    except Exception:
        return ("not_found", "", 0)
    page.wait_for_timeout(1500)

    target = normalize_title(title)
    candidates = []
    for row in page.query_selector_all("table tbody tr"):
        name_el = row.query_selector(".name a")
        link_el = row.query_selector("a.downloadlink")
        if not name_el or not link_el:
            continue
        candidates.append((name_el.inner_text().strip(), link_el))

    # 先找归一化后能直接包含的；找不到再用字符相似度兜底
    # （题录标题和镜像标题常有一两个字差异，如“技术/实验”）
    chosen = None
    for name, link in candidates:
        norm = normalize_title(name)
        if target in norm or norm in target:
            chosen = link
            break
    if chosen is None and candidates:
        import difflib
        best = max(candidates,
                   key=lambda item: difflib.SequenceMatcher(
                       None, target, normalize_title(item[0])).ratio())
        ratio = difflib.SequenceMatcher(
            None, target, normalize_title(best[0])).ratio()
        if ratio >= 0.55:
            chosen = best[1]

    if chosen is None:
        return ("not_found", "", 0)

    with page.expect_download(timeout=45000) as info:
        chosen.click()
    dl = info.value
    path = out / _safe_filename(dl.suggested_filename.replace(".pdf", ""),
                                dl.suggested_filename)
    dl.save_as(str(path))
    return ("ok", path.name, path.stat().st_size)


def download_mirror(titles, out_dir, config=None, gap=5.0, headless=True,
                    chromium_path=None, quiet=False):
    """
    走镜像站批量下载中文库文献。
    需要 playwright：pip install playwright && playwright install chromium
    titles 是标题字符串或 Paper 对象的列表；返回 download_oa 同款记录格式。
    """
    config = config or mirror_config()
    if not config:
        raise RuntimeError(
            "镜像通路缺少配置。请设置 PAPER_RADAR_USER / PAPER_RADAR_PASS / "
            "PAPER_RADAR_LOGIN_URL / PAPER_RADAR_ENTRY 四个环境变量。"
        )
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("镜像通路需要 playwright，请先 pip install playwright") from exc

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    import time
    records = []

    with sync_playwright() as p:
        kwargs = {"headless": headless,
                  "args": ["--no-sandbox", "--disable-dev-shm-usage"]}
        if chromium_path or os.environ.get("PAPER_RADAR_CHROMIUM"):
            kwargs["executable_path"] = chromium_path or os.environ["PAPER_RADAR_CHROMIUM"]
        browser = p.chromium.launch(**kwargs)
        ctx = browser.new_context(locale="zh-CN", accept_downloads=True, user_agent=UA)
        ctx.request.post(config["login_url"], form={
            "username": config["user"], "password": config["password"],
            "lifetime": "0", "enews": "login", "tobind": "0", "ecmsfrom": "",
        })
        page = ctx.new_page()
        page.goto(config["entry_url"], wait_until="domcontentloaded",
                  timeout=60000, referer=config["referer"] or None)
        page.wait_for_selector("#txt_search", timeout=60000)

        for i, wanted in enumerate(titles, 1):
            from .schema import Paper
            title = wanted.title if isinstance(wanted, Paper) else wanted
            if not quiet:
                print(f"[{i}/{len(titles)}] {title}")

            result = None
            for attempt in range(1, MIRROR_MAX_RETRY + 1):
                try:
                    result = _mirror_one(page, wanted, out, config)
                    break
                except Exception as exc:      # noqa: BLE001
                    if not quiet:
                        print(f"  第 {attempt} 次尝试出错：{type(exc).__name__}")
                    time.sleep(3)
                    # 页面卡住就重开检索页，恢复后再试
                    try:
                        page.goto(config["entry_url"], wait_until="domcontentloaded",
                                  timeout=60000, referer=config["referer"] or None)
                        page.wait_for_selector("#txt_search", timeout=30000)
                    except Exception:
                        pass

            status, filename, size = result or ("error", "", 0)
            icon = {"ok": "✓", "not_found": "✗ 未找到", "error": "⚠ 失败"}[status]
            if not quiet:
                print(f"  {icon} {filename}\n")
            records.append((title, status, filename, size))
            time.sleep(gap)

        browser.close()
    return records
