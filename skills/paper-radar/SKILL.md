---
name: paper-radar
description: "文献雷达 Paper Radar — 文献检索与下载工作台：多源检索（Crossref/arXiv/OpenAlex）、Unpaywall 免费可得性五层探测、四维评分排序、OA 直下与镜像站批量下载、MCP 工具。当用户问『找几篇讲 X 的文献』『这几篇能不能免费下』『先读哪几篇』或要批量下论文时使用。"
---

# 文献雷达 Paper Radar

本机定制版，仓库在 `/home/user/Doubao/paper-radar`，已 `pip install -e .`。

## 最重要的命令

```bash
paper-radar digest --top 5   # 这周读哪几篇（带「为什么读」）
```

用户真实目标是**找到想读的文献**，不是下载。所以默认先给判断，下载只是备用手段。

## 一条流水线

```
search（检索去重）→ probe（探测可得性）→ rank（四维排序）→ download（批量下）
```

## 常用命令

```bash
paper-radar search "关键词" --rows 20 --top 10     # 检索并打分
paper-radar probe --email 你的邮箱                  # 探测免费可得性
paper-radar rank --top 10 --explain                # 重排并解释第一名
paper-radar download --mode oa --out pdfs          # 只下开放全文
paper-radar download --mode mirror --titles t.txt  # 镜像站批量（需环境变量）
paper-radar status                                 # 本地库概况
paper-radar serve                                  # 看板 :8402
```

## 五层可得性

| 层 | 含义 | 能不能拿 |
|---|---|---|
| oa_pdf | 开放全文直链 | 直接下 |
| oa_landing | 免费落地页 | 点进去 |
| preprint | 预印本 | 能下，非正式版 |
| abstract | 只有题录摘要 | 正文在墙后 |
| closed | 付费墙 | 走机构/馆际 |

## 判断习惯

- 先看 `oa_pdf` 占比，再决定要不要走镜像站。
- 中文期刊 OA 比例低，落到 `abstract` 是常态，不要当成工具坏了。
- 镜像站账号只走环境变量：`PAPER_RADAR_USER` / `PAPER_RADAR_PASS` / `PAPER_RADAR_LOGIN_URL` / `PAPER_RADAR_ENTRY`。

## 红线

1. 不分发、不内置任何版权全文；`data/`、`pdfs/` 已在 `.gitignore`。
2. 不在对话或仓库里写死账号密码。
3. 下载只为个人阅读，不批量转售或公开传播。
