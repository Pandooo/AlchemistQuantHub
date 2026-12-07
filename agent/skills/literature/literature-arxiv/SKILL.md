---
name: literature-arxiv
description: arXiv 论文检索 / 查看 / 下载工具，把 arXiv 作为 auto-literature 的第三个清单来源接入。触发词：/auto-literature:literature-arxiv、arxiv、检索论文、找论文、下载论文、查 arxiv。当用户想从 arXiv 找量化/金融工程/机器学习相关论文、按关键词或分类检索、查看某篇 arxiv 论文摘要、或下载某个 arxiv id 的 PDF 时，使用本 skill；不要自己手写 arxiv 爬虫或绕过 catalog 直接 to_parquet。
argument-hint: "[search|view|download|harvest] [--query KW] [--category q-fin] [--id ARXIV_ID] [--set cs.LG]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on:
  - "外网可达 export.arxiv.org / oaipmh.arxiv.org / arxiv.org (研究员本机, 非沙箱)"
  - ".venv 含 pandas + pyarrow (catalog parquet 读写)"
  - "download 动作需系统 pdftotext (poppler)"
produces:
  - ".data/literature/catalog/arxiv/<year>.parquet (清单层, 新来源)"
  - ".data/literature/pools/triage.parquet (命中论文入初检池)"
  - ".data/literature/docs/arxiv/<arxiv_id>.{pdf,md} (download 时正文)"
  - ".data/literature/mirror/arxiv/<集合>.parquet + state.json (检索接口被拦时的 OAI-PMH 本地镜像)"
---

# /auto-literature:literature-arxiv — arXiv 检索 / 查看 / 下载

## 用途

把 arXiv 作为 gangtise / manual 之外的**第三个清单来源**接入文献运维三池流。解决三件事:

1. **检索** — 按关键词 + 分类拉论文清单, 落 `catalog/arxiv/`, 命中论文入 `triage` 池
2. **查看** — 给一个 arxiv id, 看标题/作者/分类/摘要, 决定要不要深入
3. **下载** — 给一个 arxiv id, 下 PDF + 抽正文到 `docs/arxiv/`, 供 `literature-review` 粗读

所有确定性工作 (拼 API query / 解析 Atom / 落 parquet / 下 PDF) 走 bundled 脚本
`scripts/arxiv_client.py` (P1: LLM 不直接做计算)。你只负责判断: 查什么词、用哪个分类、命中里哪些值得留、要不要下载。

## 为什么 arXiv 不走 literature-screen

`literature-screen` 的筛选规则 (类别白名单 quant/futures/...、页数≥10、定期汇报关键词)
是为**券商研报**设计的, arXiv 论文的 `primary_category` 是 `q-fin.PM` 这类, 一律命不中白名单,
若走 screen 会被全部误废。

所以本 skill 的设计是: **arXiv 的检索 query 本身就是筛选** —— 用户给的关键词 + 分类已表达研究意图,
命中论文直接进 `triage`, 然后和其它来源一样走标准的 `literature-review` → `research` 流程。
这既"融入三池流", 又不破坏 screen 的研报语义。

## 输入

| 动作 | 参数 | 说明 |
|------|------|------|
| `search` (默认) | `--query` | 关键词, 落到 arXiv `all:` 字段 (多词自动作短语) |
| | `--category` | 分类, **默认 `q-fin`** (展开为全部 q-fin 子类 OR); 可逗号多值如 `cs.LG,stat.ML`; 物理因子等私域可指定 `physics.*` |
| | `--date-start` | 起始日期 `YYYY-MM-DD`, 客户端后过滤 (可选) |
| | `--max-results` | 返回上限, 默认 20 |
| | `--no-triage` | 只落 catalog 不入 triage (纯盘点时用) |
| | `--source` | `auto` (默认: 检索接口被拦时改用本地镜像) / `api` / `mirror` |
| `view` | `--id` | arxiv id (如 `2406.01234`, 可带或不带版本号) |
| `download` | `--id` | arxiv id, 下 PDF + 抽正文 |
| `harvest` | `--set` | 分类 (`q-fin` / `cs.LG` / `stat.ML`) 或 OAI 集合名 (`cs:cs:LG`); 预先收割本地镜像 |
| | `--from` / `--until` | 按记录最后修改日的收割区间; `--from` 缺省接上次收割日 |

### ★ 检索接口被拦时的兜底 (2026-12-02)

`export.arxiv.org/api/query` 自 2026-12-01 前后被 arXiv 防火墙拦截: 美国代理出口、阿里云、上海移动家宽三条线路
同样 403, 同域名首页/摘要页与 arxiv.org 主站、PDF 均正常, 状态页无公告; 其他开源项目同日报同样的 403。
**不是本机或代理配置问题, 换代理无效**。脚本在 403/406 时自动改走官方 OAI-PMH (`oaipmh.arxiv.org/oai`, arXivRaw 格式):

- `view` / `download`: GetRecord 按编号取元数据 (含最新版本号), PDF 仍从 arxiv.org/pdf 下载
- `search`: 先把所需分类增量收割到 `.data/literature/mirror/arxiv/` (首次: q-fin 从 2007 年起全量、其他分类从
  2024-01-01 起; 之后只补新增), 再在本地按"短语匹配标题+摘要、分类取交集、按提交日倒序"检索, 命中照旧写
  catalog + triage。输出会标注"来源: OAI-PMH 本地镜像"与覆盖区间 —— **覆盖区间之外的论文搜不到**, 汇报时要说明
- 物理类分类无法自动映射集合名, 用 `harvest --set <集合名>` 显式指定 (集合名见 `oaipmh.arxiv.org/oai?verb=ListSets`)
- **禁止**: 抓 `arxiv.org/search` (robots 禁止)、伪装浏览器身份绕过拦截
- 接口恢复后 `auto` 自动回到检索接口, 无需改动

`--query` 与 `--category` 至少给一个。用户只说"找点动量因子的论文"这类模糊需求时,
你来翻译成具体的 `--query`(英文关键词) + 合适的分类。

## 输出

- `search`: 更新 `catalog/arxiv/<year>.parquet` + `triage.parquet`, 输出命中清单 (前 10 条标题/分类/日期)
- `view`: 打印单篇完整元数据 + 摘要 (不落盘)
- `download`: `docs/arxiv/<id>.pdf` + `docs/arxiv/<id>.md` (带 frontmatter 的正文)
- `harvest`: 更新 `mirror/arxiv/<集合>.parquet` + `state.json` (只是检索底座, 不入三池、不进文献库页面)

## 执行步骤

### Step 0: 确认 catalog 约束

首次接入前快速确认 `.data/literature/` 下 `catalog/`、`pools/`、`docs/` 目录在位
(脚本会自动 `mkdir`, 但读一眼避免路径误解)。

### Step 1: 把用户意图翻译成检索参数

模糊需求 → 具体参数。举例:

- "找动量相关的量化论文" → `--query momentum --category q-fin`
- "最近半年组合优化的论文" → `--query "portfolio optimization" --category q-fin --date-start 2026-01-01`
- "用深度学习做截面选股的" → `--query "cross-sectional stock" --category q-fin,cs.LG`

分类拿不准时**默认 q-fin**。若用户明显是物理因子/ML 等私域研究, 再指定对应分类。
如果关键词需要中译英或有歧义, 而误判会让用户说"不是我要的", 用 `AskUserQuestion` 确认一次。

### Step 2: 跑检索

```bash
.venv/bin/python3 agent/skills/literature/literature-arxiv/scripts/arxiv_client.py \
    search --query "momentum" --category q-fin --max-results 20 --json
```

`--json` 拿结构化结果便于你判断; 不加 `--json` 则是给人看的清单。
脚本会自动: 拼 query → 请求 arXiv API (带合规 User-Agent) → 解析 → 落 catalog → 入 triage (去重)。

### Step 3: 汇报命中 + 引导下一步

```
arXiv 检索: momentum [q-fin]
命中 18 篇 | catalog 新增 18 | triage 新增 16 (2 篇已在池中)

值得关注 (前几篇):
1. 2406.01234 (q-fin.PM, 20240603) — Cross-Sectional Momentum with Deep RL ...
2. ...

下一步: triage 已新增 16 篇, 可执行 /auto-literature:literature-review 粗读评估,
或对某篇先 view/download 看正文。
```

### Step 4 (按需): 查看 / 下载单篇

用户对某篇感兴趣时:

```bash
# 查看摘要 (决策用)
.venv/bin/python3 .../arxiv_client.py view --id 2406.01234

# 下载 PDF + 抽正文 (供 review)
.venv/bin/python3 .../arxiv_client.py download --id 2406.01234
```

`download` 产出的 `docs/arxiv/<id>.md` 就是 `literature-review` 读的正文, 两者天然衔接。

## 注意事项

- **API 礼貌**: arXiv 要求描述性 User-Agent (脚本已带) + 连续请求间隔 ≥3 秒 (download 自带 sleep)。
  不要在循环里高频调用 search; 一次 search 单请求即可。默认 UA 会被 403。
- **doc_id 稳定性**: 用不带版本号的 arxiv id (`2406.01234`) 作 doc_id, 跨版本去重一致。
- **去重**: search 对 catalog 按 arxiv_id 去重, 对 triage 检查"是否已在任意池", 重复跑安全幂等。
- **不要绕过脚本**: 不自写 urllib 抓取 / 不自己 `df.to_parquet` 到 catalog —— 走脚本保证字段一致 +
  UnifiedCatalog 能正确读 (反模式同 gangtise/manual)。
- **数据问题不自行妥协**: 若 API 不可达 / 字段缺失, 停下来 `AskUserQuestion`, 不偷偷改检索范围充数。
- **沙箱限制**: 评测沙箱无外网, search/view 可用 `--fixture <xml>` 喂本地 Atom 样本离线跑; 真实检索在本机。

## 上下游

- 上游: 用户指令 (`/auto-literature:literature-arxiv` 或 `/literature arxiv`) / 研究中需要找论文
- 平级: 与 `literature-screen` (券商研报来源) 并列, 同写 `triage` 池
- 下游: `literature-review` 从 triage 取条目粗读 → `research` 池 → `auto-factor-replicate` / `auto-strategy-replicate` 复现
- 共享: `UnifiedCatalog` 已扩展 `arxiv` 来源, web 文献库页面 / screen 的 `list_all(source="arxiv")` 可统一查询
