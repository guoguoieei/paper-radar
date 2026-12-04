# 文献雷达 Paper Radar

> 文献检索 · 免费可得性分层探测 · 四维评分排序 · 批量下载 · MCP Server
> 零第三方运行时依赖（纯 Python 标准库），克隆即用；可选 Playwright 走中文库镜像站批量下载。

**关键词**：文献检索 · 论文下载 · 开放获取 · OA · Unpaywall · Crossref · arXiv · OpenAlex · 文献综述 · 批量下载 · 知网 · CNKI · MCP · Agent Skill · 研究生 · 选题

![看板](docs/screenshot.jpg)

---

## 它解决什么

找文献最耗人的地方，从来不是「找不到」，而是**「翻不完」**。

检索给你 30 条标题，你得一篇篇判断：这篇跟我有关吗？它是新东西还是老调重弹？读它我能拿到什么？

文献雷达把这三个问题交给机器先跑一遍，最后只交给你**一份「这周值得读的 3 篇」，每篇带一句为什么**。

一句话：**它不是一个下载器，是一个用你的兴趣画像筛文献的雷达。**

### 和普通爬虫的差别

| 能力 | 普通检索脚本 | 本仓库 |
|---|---|---|
| 多源检索 | 一般只接一个库 | ✅ 三源合并 + 去重 |
| 中英文混合检索 | 常只支持英文 | ✅ 中文可用（Crossref 中文期刊库） |
| **免费可得性分层** | ❌ | ✅ 五层：开放全文 → 付费墙 |
| **该先读哪篇** | ❌ | ✅ **兴趣画像 + 五维评分 + 一句话理由** |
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

## 五维评分：先判断「值不值得读」

重心是**兴趣**，不是可得性——能不能下只是「够不够用」，不该主导排序：

| 维度 | 权重 | 看什么 |
|---|---|---|
| 兴趣度 interest | 40% | 命中你画像里的哪个方向、命中了哪些关键词 |
| 时效度 freshness | 18% | 是不是新东西，逐年衰减 |
| 权威度 authority | 16% | 来源类型 + 被引 + 是否核心刊 |
| 相关性 relevance | 14% | 这次查询词命中得实不实 |
| 可得性 access | 12% | 能不能拿到全文（够用就行） |

`digest` 的输出会给每篇一句 `为什么读`：命中哪个方向、新不新、被引多少、全文好不好拿。
`rank --explain` 则把任何一篇的分项和理由全摊开，方便你反驳它。

### 兴趣画像

口味写在 `src/paper_radar/profile.json`，改它不用改代码：

- `topics`：四个方向（物理教学与概念转变 / 生成式AI与教学 / 教师与课堂实证 / 学习科学与认知），各带权重和关键词
- `must`（门槛词）：每个方向「必须沾边」的词。比如物理方向必须有「物理」，否则「大概念」「教学设计」会把小学数学也拉进来
- `subject_gate`：学科门（默认「物理」），非本学科不是一刀切掉，而是降 15 分，留一点跨学科借鉴的余地
- `avoid`：不想看的领域（高能物理、凝聚态、生物、行政、思政…）命中扣分
- `queries`：雷达默认扫的五个检索词

换成你自己的方向，雷达就换口味。

## 快速开始

```bash
git clone https://github.com/guoguoieei/paper-radar.git
cd paper-radar
pip install -e .

# 0) 直接要结果：这周读哪几篇（最常用）
paper-radar digest --top 5

# 1) 单次检索（自动去重 + 打分）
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

## 二级源：博尔（Bohrium）

一级源（Crossref / arXiv / OpenAlex）只能拿公开题录。中文刊的**卷期页、中文摘要、
平台内的 OA 状态**，它们基本给不了。博尔是聚合库，这几样都有，所以定位是
**「一级源筛候选 → 博尔补细节」**，而不是让它当主检索。

```bash
# 需先装 bohr CLI 并登录：npm i -g @dptech-corp/bohr-cli && bohr auth login
paper-radar search "生成式人工智能 物理教学" --sources crossref bohrium
```

三条实测出来的注意事项（写进代码逻辑里了）：

| 事实 | 代码怎么应对 |
|---|---|
| 按次计费（约 ¥0.05/次，翻页另算） | 结果落 `data/cache/bohrium/`，同参数重复跑不再扣费 |
| `--year-from` 实际不生效（限 2025 仍返 2010 年的文章） | 年份过滤在本地做 |
| 纯语义召回、不认刊名，噪声大 | 只取字段，值不值得读交给五维评分 |
| 字段名反着来：`enName` 装中文，`zhName` 装英文 | 适配器统一正过来，有离线测试兜底 |

**默认不启用**——它花钱，只有你显式加 `--sources bohrium` 时才跑。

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

`titles.txt` 一行一个标题。脚本会逐篇检索、**核对标题是否一致**（精确匹配优先，
差一两个字时用字符相似度兜底，防止下错同名文章）、下载、失败重试、最后输出 `download_report.csv`。

> 账号只从环境变量读，仓库里没有任何站点地址和卡密。

### 自动下载：让雷达自己决定下哪些

目标是「找到想读的」，下载只是手段。机器按分数把文献分三档（见 `policy.py`）：

| 分数 | 档位 | 动作 |
| --- | --- | --- |
| ≥ 65 | 高分推荐 | 自动下载，下了直接读 |
| 45–64 | 模糊区 | 自动下载，光看题录判不准，下了再判 |
| < 45 | 不相关 | 跳过 |

有 OA 直链的走零依赖直下，其余走镜像站浏览器；镜像没配置时只跑直下并给出提示，不会报错。

```bash
# 扫完本周雷达，顺手按策略下载
paper-radar digest --download

# 对本地库已有文献直接跑策略
paper-radar download --auto
```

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
│   ├── scoring.py      # 五维评分（兴趣/时效/权威/相关/可得性）
│   ├── digest.py       # 本周雷达：按兴趣方向挑文并给理由
│   ├── interest.py     # 兴趣画像加载与打分
│   ├── policy.py       # 下载策略：高分推荐 + 模糊区两条触发线
│   ├── auto.py         # 按策略自动执行两条通路
│   ├── store.py        # 本地快照库
│   ├── download.py     # OA 直下 + 镜像站批量
│   ├── web.py          # 看板 + JSON API
│   ├── mcp_server.py   # MCP stdio 服务
│   └── cli.py          # 命令行
├── tests/              # 17 个离线测试，不联网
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
