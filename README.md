# 文献雷达 Paper Radar

> 文献检索 · 免费可得性分层探测 · 四维评分排序 · 批量下载 · MCP Server
> 零第三方运行时依赖（纯 Python 标准库），克隆即用；可选 Playwright 走中文库镜像站批量下载。

**关键词**：文献检索 · 论文下载 · 开放获取 · OA · Unpaywall · Crossref · arXiv · OpenAlex · 文献综述 · 批量下载 · 知网 · CNKI · MCP · Agent Skill · 研究生 · 选题

![看板](docs/screenshot.jpg)

---

## 它解决什么

找文献的人都会遇到同一个岔路口：**搜到 30 篇，但不知道哪几篇现在就能拿到全文。**

普通做法是复制标题，一篇篇丢进知网/万方/百度学术去试，试完了发现大半在付费墙后，时间全花在「找不到」上。

文献雷达把这件事拆成三步，机器先跑一遍：

1. **找** —— Crossref / arXiv / OpenAlex 三源并行检索，按标题去重
2. **探** —— 用 Unpaywall 查每篇有没有免费副本，把「能拿到多少」分成五层
3. **排** —— 四维打分，直接告诉你先读哪 3 篇、为什么是它们

一句话：**把「30 篇里哪几篇值得读、哪几篇现在就能下」变成一个可执行的清单。**

### 和普通爬虫的差别

| 能力 | 普通检索脚本 | 本仓库 |
|---|---|---|
| 多源检索 | 一般只接一个库 | ✅ 三源合并 + 去重 |
| 中英文混合检索 | 常只支持英文 | ✅ 中文可用（Crossref 中文期刊库） |
| **免费可得性分层** | ❌ | ✅ **五层：开放全文 → 付费墙** |
| **该先读哪篇** | ❌ | ✅ **四维评分 + 分项理由** |
| 批量下载 | 手动点 | ✅ OA 直下 / 镜像站批量 |
| 给 AI 用 | ❌ | ✅ MCP Server |
| 本地看板 | ❌ | ✅ 纯标准库，零安装 |
| 第三方依赖 | 一堆 | **0**（镜像下载除外） |

---

## 五层可得性（核心概念）

文献不是「有」或「没有」，而是**分层能拿到多少**。这是本项目的判断基础：

| 层 | 含义 | 你能不能拿到 |
|---|---|---|
| 🟢 `oa_pdf` | 有开放获取 PDF 直链 | 直接下，零成本 |
| 🟡 `oa_landing` | 有免费落地页 | 点进去能看/能下 |
| 🟣 `preprint` | 只有预印本（arXiv 等） | 能下，但非正式发表版 |
| 🟠 `abstract` | 只有题录 + 摘要 + 目录 | 正文在墙后 |
| 🔴 `closed` | 连摘要都受限 | 得走机构/馆际 |

对应到中文场景：知网是「免费看目录和第一页、付费才整篇」；万方是「按篇数买套餐」；
Unpaywall 探的是**全球开放副本**，命中就说明这篇期刊在国外留了后门。

---

## 四维评分

不是拍脑袋的总分，每一维都能解释、能反驳：

| 维度 | 权重 | 看什么 |
|---|---|---|
| 可得性 access | 30% | 现在多容易拿到全文（按五层给分） |
| 相关性 relevance | 30% | 查询词在标题/摘要里的命中率，标题命中加权 |
| 权威度 authority | 25% | 来源类型 + 被引次数 + 是否核心刊/学位授予单位 |
| 时效度 freshness | 15% | 距今年份，逐年衰减 |

`rank --explain` 会把第一名的四项分数和理由全列出来，方便你判断它是不是在瞎排。

---

## 快速开始

```bash
git clone https://github.com/guoguoieei/paper-radar.git
cd paper-radar
pip install -e .

# 1) 检索（自动去重 + 打分）
paper-radar search "生成式人工智能 物理教学" --rows 20 --top 10

# 2) 探测免费可得性（换成你自己的邮箱，Unpaywall 要求带邮箱）
paper-radar probe --email you@example.com

# 3) 只看能白拿的，批量下载
paper-radar download --mode oa --out pdfs

# 4) 打开看板
paper-radar serve        # http://127.0.0.1:8402
```

`paper-radar status` 随时看本地库概况（多少篇、多少份快照、多少能白拿）。

---

## 批量下载

### 通路一：开放全文（默认，零依赖）

```bash
paper-radar download --mode oa
```

只下 `oa_pdf` 层的文献，自动校验文件头是不是 `%PDF-`，防止把登录页存成 PDF。
每篇之间默认停 2 秒，对出版方服务器客气一点。

### 通路二：中文库镜像站（需要自备账号）

有些中文库（期刊/学位论文）只走网页授权，纯 HTTP 拿不到。这时用 Playwright 走浏览器：

```bash
pip install -e ".[mirror]"
playwright install chromium

export PAPER_RADAR_USER=你的卡号
export PAPER_RADAR_PASS=你的密码
export PAPER_RADAR_LOGIN_URL=https://example.com/e/member/doaction.php
export PAPER_RADAR_ENTRY=https://example.com/9991.php
export PAPER_RADAR_REFERER=https://example.com/zhongwenku/

paper-radar download --mode mirror --titles titles.txt --out pdfs
```

`titles.txt` 一行一个标题。脚本会逐篇检索、**核对标题是否一致**（防止下错同名文章）、
下载、失败重试、最后输出 `download_report.csv`。

> 账号只从环境变量读，仓库里没有任何站点地址和卡密。

---

## 给 AI 助手用（MCP）

```bash
paper-radar-mcp
```

在 Claude Code / Cursor / Codex 的 MCP 配置里加上这个命令即可。提供四个工具：

| 工具 | 作用 |
|---|---|
| `search_papers` | 检索 + 打分，返回最值得读的几篇 |
| `probe_paper` | 按 DOI 探测能不能白拿 |
| `rank_papers` | 对本地库重排，附分项理由 |
| `list_downloadable` | 列出可直接下载的开放全文 |

然后你可以直接说「帮我找讲 X 的文献，看哪几篇能白下」，助手调工具而不是瞎编。

---

## JSON API

| 端点 | 参数 | 作用 |
|---|---|---|
| `/api/meta` | — | 库内篇数 / 快照数 / 开放全文数 |
| `/api/papers` | `q=`, `tier=`, `top=` | 本地库筛选 |
| `/api/paper` | `id=<归一化标题>` | 单篇详情 |
| `/api/probe` | `doi=`, `email=` | 即时探测 |
| `/api/score` | `q=` | 重新排序 |

看板里点开任意一条都能看摘要和被引，和番茄雷达的看板是同一套使用习惯。

---

## 三条红线

1. **仓库不内置任何版权全文。** 附的 `sample_data` 只是公开题录元数据快照（标题/作者/年份/被引），不含正文。
2. **不内置任何站点地址或账号密码。** 镜像通路全靠环境变量，仓库里没有可直接滥用的配置。
3. **不做批量分发。** 下载只为个人阅读，`data/` 与 `pdfs/` 默认被 `.gitignore` 排除，不会误传上仓库。

---

## 目录结构

```
paper-radar/
├── src/paper_radar/
│   ├── schema.py       # Paper / Availability / 五层定义
│   ├── sources.py      # Crossref / arXiv / OpenAlex 适配器
│   ├── probe.py        # Unpaywall 可得性探测
│   ├── scoring.py      # 四维评分
│   ├── store.py        # 本地快照库
│   ├── download.py     # OA 直下 + 镜像站批量
│   ├── web.py          # 看板 + JSON API
│   ├── mcp_server.py   # MCP stdio 服务
│   └── cli.py          # 命令行
├── tests/              # 8 个离线测试，不联网
├── skills/paper-radar/ # Agent Skill 描述
└── examples/           # 样例快照
```

---

## 已知限制

- **OpenAlex 公共出口经常 429**，脚本会自动跳过，不影响 Crossref/arXiv。
- **Unpaywall 免费额度有限**，连续探测几十篇后可能被限流，返回「探测失败」而不是报错崩掉。
- **中文期刊的 OA 比例低**，多数会落到 `abstract` 层，这是现实，不是 bug。
- 镜像站通的入口会变，脚本里所有地址都走环境变量，换入口不用改代码。

## License

MIT
