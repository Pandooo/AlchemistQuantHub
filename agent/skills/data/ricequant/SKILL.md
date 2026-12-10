---
name: ricequant
description: 米筐 RQData 数据运维工具。通过 rqdatac Python API 获取 A股/期货/期权/基金/指数/可转债/宏观等全品类金融数据。支持动态 API 探索、分批取数即落盘、每日 1GB 配额管控、官方文档兜底查询。触发词：/data ricequant、米筐数据、rqdata、rqdatac。插件：auto-data。未来将替代 gild 成为核心数据源。
argument-hint: [用户意图描述]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, WebFetch, WebSearch, AskUserQuestion]
phase: forward
depends-on:
  - "rqdatac SDK 已安装 + license 已配置 (config/settings.yaml: ricequant.license_key/license_keys)"
  - "新闻数据需 rqdatac_news（项目依赖 rqdatac-news；官方安装 pip install \"rqdatac[news]\"）"
  - "网络可达 www.ricequant.com (init/取数)"
produces:
  - ".data/raw/ricequant/<dataset>/{year}.parquet (默认按年；新闻为 {year}-{month}.parquet)"
  - ".data/raw/ricequant/FIELD_INDEX.md (扫描派生)"
  - "logs/ricequant/.quota/<date>.json (配额日志)"
  - "data/pipeline/sources/ricequant/config.yaml (新数据集注册)"
  - "<user_path>/<name>.parquet + <name>.manifest.json (点状 repair bundle)"
---

# /auto-data:ricequant — 米筐 RQData 数据运维

## ⚠ 字段查询硬约束

**通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束"**: 字段判断前必扫 `.data/raw/ricequant/FIELD_INDEX.md` 或等价 API 索引, 不允许只读单表 README 外推. ricequant 特例: 全品类 API (股票/期货/期权/基金/指数/可转债/宏观), 不同品类的字段命名空间分离, 跨品类不可类比.

## ⚠ README 字段描述完整性硬约束

**生成或修改 dataset README 的字段定义表时, 字段说明列必须对齐官方文档完整描述, 不得省略语义细节**:

1. **括号注释不可省略**: 官方文档中的括号注释（取值说明、空值语义、数据范围、计算公式、适用范围等）是字段语义的关键部分, 必须完整保留
   - ❌ `write_off_date | datetime64 | 回购注销公告日`
   - ✅ `write_off_date | datetime64 | 回购注销公告日（该字段为空的时候代表这行记录尚未完成注销，有日期的时候代表已完成注销）`
2. **官方文档查阅顺序**: `.cache/online_docs/*.md` (本地缓存) → `references/api_catalog.md` → 在线 `curl` 拉取 (见 `references/online_docs.md`)
3. **文档-API 映射**: 通过 `data/pipeline/sources/ricequant/config.yaml` 中 dataset 的 `api` 字段定位对应 API 函数, 再在官方文档中定位返回值表
4. **存量审计**: `.cache/field_audit_report_20260610.txt` 记录了 47 个数据集 202 个字段的描述缺失清单 (2026-06-10 审计), 修复存量时参照此报告

## 用途

AI 辅助的米筐 RQData 全品类数据运维工具。覆盖场景：

1. **数据探索** — 用户描述数据需求 → 在 API 目录中定位 → 确认字段和结构 → 执行取数
2. **批量取数** — 分批拉取历史数据，每批即刻落盘 parquet，防止配额超限丢失
3. **增量更新** — 在已有数据基础上仅拉取缺失日期的增量数据
4. **配额管控** — 多账号接力：账号耗尽以 **API 真实返回 Quota exceeded 的显式标记** (`api_exhausted`) 为唯一事实源，标记后自动切换下一账号；本地估算记账仅作观测参考，**不做预防性限额 gate** (账号官方配额差异大 — 4×1G + 1×20G，估算 gate 会假到量)
5. **状态检查** — 检查已缓存数据的完整性和覆盖范围
6. **官方文档查询** — 在线兜底拉取米筐官方文档（含 RQData / RQAlphaPlus / RQFactor / RQOptimizer / RQPAttr）

## reference 索引

| 文件 | 内容 |
|------|------|
| [references/api_catalog.md](references/api_catalog.md) | **优先**: 125 API 完整目录 + 管道覆盖状态 (已审计) |
| [references/naming_conventions.md](references/naming_conventions.md) | 米筐 ↔ 项目标准编码/字段/数据集命名映射 |
| [references/asset_code_query.md](references/asset_code_query.md) | 资产代码强校验 (股票/期货/期权/ETF/中文名解析) |
| [references/pitfall.md](references/pitfall.md) | 10 大常见陷阱 (代码格式/字段后缀/复权/试用限制 等) |
| [references/online_docs.md](references/online_docs.md) | 官方文档 curl 查询指南 (兜底用) |
| `data/pipeline/sources/ricequant/FINANCIAL_DESIGN.md` | **财务数据集群专项设计** (MRQ/ALL/Q/TTM 口径) |
| `data/pipeline/sources/ricequant/config.yaml` | **数据集注册中心** (37 个 fin + 100 个普通数据集 phase 编排) |

---

## 试用账号约束（当前阶段）

| 约束项 | 说明 |
|--------|------|
| 每日流量 | 账号间差异大（当前 4×1GB + 1×20GB）；**不做本地限额 gate**，API 报 Quota exceeded 即标记该账号当日耗尽并接力下一账号，全部标记后停止等次日重置 |
| 港股 | **不可用** (`market='hk'` 返回 0 行) |
| A股/期货/期权 | 无时间区间限制，历史数据可按需抽样 |
| 试用 0 行 API | BARRA 风险因子 / 期权 Greeks / 部分一致预期 (详见 api_catalog 中 `(试用0行)` 标注) |
| 核心原则 | **分区有界**：默认一取一落；新闻只允许在内存中聚合一个自然月，禁止全年聚合 |

---

## 编码体系

米筐使用 `order_book_id` 作为统一合约标识：

| 资产 | 格式 | 示例 |
|------|------|------|
| A股 | `{代码}.XSHE` / `{代码}.XSHG` | `000001.XSHE`（平安银行）、`600000.XSHG`（浦发银行）|
| 指数 | `{代码}.XSHG` / `{代码}.XSHE` | `000300.XSHG`（沪深300）、`000905.XSHG`（中证500）|
| ETF | `{代码}.XSHE` / `{代码}.XSHG` | `510300.XSHG`（沪深300ETF）|
| 期货 | `{品种}{合约月}` | `IF2401`（沪深300股指期货）|
| 期权 | `{代码}.XSHG` 等 | `10005765.XSHG` |
| 可转债 | `{代码}.XSHE` / `{代码}.XSHG` | `113009.XSHG` |
| 基金(场外) | `{代码}.OF` | `000001.OF` |

**强校验原则** — 任何 API 涉及标的代码时，**必须**先按 [asset_code_query.md](references/asset_code_query.md) 三步法确认真实代码:
1. 推断资产类型 / 名称 / 市场
2. 期货 → 推断 underlying 品种 + `futures.get_dominant`；期权 → 推断 underlying (期货品种 或 ETF/股票 order_book_id)
3. 其他资产 → `browse_rqdata.py instruments` 或 `.data/raw/ricequant/cn_*_instrument/` parquet 反查

**与项目标准编码的转换**：
- 米筐 `000001.XSHE` ↔ 项目 `000001.SZ`
- 米筐 `600000.XSHG` ↔ 项目 `600000.SH`
- 转换函数:
  - **正式 API** (回测/策略/quant_core 业务代码): `quant_core.data.rqalpha_bridge.to_obid / to_std_code / to_obids` — 优先调 `rqdatac.id_convert`, 未 init 时降级本地纯字符串规则; 覆盖股票/指数/北交所/期货/场外基金. `RQAlphaPlusRunner.run()` 已自动在前置位转换 universe/benchmark/init_positions
  - **skill 局部** (取数管线 normalize secucode 列): `scripts/rq_fetcher.py` 内的 `normalize_code()` / `to_rq_code()`

**认证方式**：通过 `config/settings.yaml` 的 `ricequant.license_key` 或 `ricequant.license_keys` (多账号接力) 配置；脚本内部 `rqdatac.init("license", key)` 初始化。

---

## 数据结构类型

沿用项目通用分类：

| 类型 | 说明 | 典型 API |
|------|------|----------|
| **OV** | Object-Value，快照型 | `all_instruments()` |
| **OTV** | Object-Time-Value，时序型 | `get_price()`, `get_factor()` |
| **OOTV** | Object-Object-Time-Value，关系时序型 | `fund.get_holdings()`, `index_components()`, `index_weights()` |

---

## ★ 前置检查 (每次进入 skill 强制执行)

任何数据操作前，按顺序检查:

```bash
# 1. license + 网络连通性（安全输出；只打印 SDK 版本/CONNECTED）
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py check-connection

# 2. 当前配额状态 (多账号汇总)
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_quota.py status

# 3. 本地数据现状
ls .data/raw/ricequant/ | wc -l       # 已落地数据集数
head -5 .data/raw/ricequant/README.md  # 数据源总览
```

任何一步失败 → 必须先解决，禁止继续:
- license 失败 → 提示用户检查 `config/settings.yaml` 的 `ricequant.license_key(s)` 或申请试用 `https://www.ricequant.com/welcome/trial/rqsdk-cloud`
- 网络失败 → 检查 `ping www.ricequant.com`，配置代理后重试
- 配额已耗尽 (全部账号被 API 标记 api_exhausted) → 等次日 0 点重置; 若 RQ 端已重置但本地标记/记账残留, 把 `logs/ricequant/.quota/<今日>*.json` 归档到 `stale_<日期>_after_quota_refresh/` (有先例目录)

> **凭据日志硬门**: 禁止调用/打印 `rqdatac.info()`；其字符串包含完整 license。
> 连接检查只能使用上面的 `check-connection`，输出不超过 `CONNECTED + rqdatac_version`。

---

## API 分层查询策略 (优先级从高到低)

| 层 | 入口 | 适用 |
|----|------|------|
| L1 | [references/api_catalog.md](references/api_catalog.md) | 已审计 125 API + 覆盖状态 — **绝大多数查询从这里开始** |
| L2 | `scripts/browse_rqdata.py` (categories/apis/fields/factors/sample) | 实时调 rqdatac 验证字段/合约/样本 |
| L3 | [references/online_docs.md](references/online_docs.md) → 官方文档 curl | L1 没列 (新 API / 罕用参数) 时兜底 |

**禁忌**: 跳过 L1 直接 L3 → 浪费时间 + 与 AQH 已审计字典脱节. 任何 L3 发现的新 API 必须回填到 L1.

---

## ★ 数据管道架构 (主路径 — 取数必读)

ricequant 已有完整 pipeline 框架. 任何 **新增/更新数据集** 都应走 pipeline, 而不是用一次性脚本。

### 双轨说明

| 轨道 | 位置 | 用途 | 何时用 |
|------|------|------|--------|
| **Pipeline (主)** | `data/pipeline/sources/ricequant/` | **正式数据落地** — config.yaml 注册的所有数据集 | 99% 场景 |
| Scripts (ad-hoc) | `agent/skills/data/ricequant/scripts/` | 探索/抽样/一次性诊断 (`browse_rqdata.py`, `rq_quota.py`) | 数据字典探索、配额查询 |

### Pipeline 目录结构

```
data/pipeline/sources/ricequant/
├── config.yaml             # 数据集注册中心 (datasets + phases + defaults)
├── pipeline.py             # 编排层 (RqPipeline class)
├── cli.py                  # CLI 入口 (run / phase / run-all / update / clean / verify / status / quota)
├── fetcher.py              # API 调用 (5 种 mode: A/B/C/D/E + statements 参数支持)
├── storage.py              # parquet 写入 (按年/月分区 + dedup + schema 检测)
├── structurer.py           # 字段标准化 (米筐 ↔ 项目编码 + dtype 归一)
├── quota.py                # 配额管理 (多账号接力)
└── FINANCIAL_DESIGN.md     # 财务数据集群专项设计 ⭐
```

### 数据集注册 (config.yaml 关键字段)

```yaml
datasets:
  cn_cs_fin/bs/ALL:                          # 数据集名 = 缓存目录
    mode: E                                   # E = 财务/PIT mode
    api: get_pit_financials_ex                # 米筐 API
    api_kwargs: {statements: "all"}           # 含修正前全版本
    batch_size: 50                            # 每批标的数
    dedup_keys: [secu_code, quarter, info_date]  # 写盘前去重键
    storage_subdir: cn_cs_fin/bs/ALL          # 落地子目录
    fields:                                   # 字段列表内联 (完整 ~200 字段定义在 config.yaml)
```

### Mode 设计 (fetcher.py)

| Mode | 含义 | 典型 API |
|------|------|---------|
| **A** | OTV 时序 (按年×标的批) | `get_price`, `get_factor` |
| **B** | OV 快照 (全市场一次拉) | `all_instruments`, `get_trading_dates` |
| **C** | OOTV 关系时序 (按日期循环) | `index_weights`, `fund.get_holdings` |
| **D** | 期货/期权专属 | `futures.get_dominant_price`, `options.get_*` |
| **E** | 财务/PIT (季度循环 + 二分法字段容错) | `get_pit_financials_ex`, `consensus.*` |
| **F** | 指数区间数据 (区间调用 + 可选事件快照压缩) | `index_components`, `index_weights` |
| **custom** | 特殊有界分区/专用协议 | `news.get_stock_news`（按月×股票批） |

### Phase 编排

```
Phase 0 — Instrument 基础信息 (12 数据集, 必先跑)
Phase 1 — A股核心 (行情/复权/财务/因子/行业/指数, ~25 数据集)
Phase 1b — A股公司行为/一致预期
Phase 1c — A股扩展 (分钟线/换手率/特殊价位)
Phase 2 — 指数/ETF/可转债/基金/期货/期权
Phase 3 — 宏观/风险因子/Alt-data
Phase 11 — 个股新闻舆情（rqdatac_news；2024-07 起接续 Smartag）
```

### CLI 标准动作

```bash
# 跑单个数据集
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py run "cn_cs_fin/bs/ALL"

# 跑单个 phase
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py phase 1

# 跑全部 (Phase 0 → 3)
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py run-all

# 仅 A股 (Phase 1/1b/1c)
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py run-all --cs-only

# 增量更新 (检测缺失年份 + 刷新当年)
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py update "cn_cs_quote_1d"

# 新闻初始回补：每月独立落盘；封闭月已存在则跳过，当前月从月初完整刷新
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py run \
  "cn_cs_news_sentiment" -y 2024 -y 2025 -y 2026

# 新闻日常增量：只补缺失月并完整替换当前开放月；不要加 --force
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py update \
  "cn_cs_news_sentiment"

# Smartag 月度 TAR 交付：每次只临时展开一个月，按 ZIP hash 幂等续跑
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py smartag-tar-import \
  --input-dir "/path/to/smartag-monthly-delivery" \
  --chunk-size 100000 --strict-unknown

# 先只校验新闻主体；不会写 raw，也不会同时解压全部月份
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py smartag-tar-import \
  --input-dir "/path/to/smartag-monthly-delivery" \
  --tables news_info --chunk-size 100000 --dry-run

# 字段侧历史补全 (大表按需落库新增指标; 只请求指定字段并并回已有年度 parquet)
# 注: cn_cs_factor_{financial,valuation,profitability,technical}_1d 已退役
#     全量因子库 cn_cs_factor_1d (13,482 因子, 按官方类型子目录分库) 替代
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py backfill-fields "cn_cs_fin/bs/ALL" \
  --fields "new_field_a,new_field_b"

# 全量因子库分类增量更新 (默认维护 cn_cs_factor_1d/<category>/{year}.parquet)
# 起点 = 年度宽表末日回看 3 个交易日 (config update.overlap_trading_days); 20 点前不把今天列为目标日;
# 缺口超过 5 个交易日按窗口串行分段 (update.factor_window_trading_days)。
# ★ eod_indicator / financial_indicator / income_statement 三类已由 NAS 日更托管 (update_all 的 factor_lib 档),
#   本机勿再手动跑, 见 references/nas_delegation.md §11
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py update-all-factors

# 分类级 4 进程并行 (默认): 4 个 category worker 分别写 cn_cs_factor_1d/<category>/，互不共享 parquet 输出
# --workers 仍表示单个 category 内股票 batch 并行数；默认 1，避免嵌套进程暴增
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py update-all-factors --category-workers 4

# 只更新指定分类；可重复传入 --category 或用逗号分隔
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py update-all-factors \
  --category eod_indicator --category financial_indicator

# 旧 chunk 根目录仅作兼容/备份续跑，需显式指定
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py update-all-factors \
  --layout chunk --dataset-root cn_cs_factor_all_1d_chunk1000

# schema 损坏或需要全量重建时才强制 replace；字段扩展优先用 backfill-fields
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py run "cn_cs_fin/cf/ALL" --force --replace

# 状态盘点 (所有数据集)
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py status

# schema 显示
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py status "cn_cs_quote_1d" --schema

# 完整性校验 (损坏文件 + schema 一致性)
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py verify

# 清理 (按年 / 仅清进度标记)
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py clean "cn_cs_quote_1d" -y 2020 2021
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py clean "cn_cs_quote_1d" --progress-only

# 配额状态
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py quota
```

### 财务数据集群 (★ 特殊设计)

详见 `data/pipeline/sources/ricequant/FINANCIAL_DESIGN.md`。核心结构:

```
.data/raw/ricequant/cn_cs_fin/
├── bs/                          # 资产负债表
│   ├── MRQ/{year}.parquet       # statements="latest" — "当前最佳真值" (1行/期)
│   └── ALL/{year}.parquet       # statements="all"    — 严格 PIT (含修正前)
├── is/                          # 利润表
│   ├── MRQ/
│   ├── ALL/
│   ├── Q/    [待建 transform]   # 单季 = 当期MRQ - 上期MRQ
│   └── TTM/  [待建 transform]   # 滚动12月 = 最近4季Q求和
└── cf/                          # 现金流量表 (同上)
```

**关键约束 (常见误解)**:

| 口径 | 是否 PIT | 何时用 |
|------|---------|--------|
| MRQ (latest) | ❌ Latest-snapshot | 因子库截面快照 / 当前真值展示 |
| ALL (all)    | ✅ 严格 PIT | 历史回测 / 防前视偏差 |
| `cn_cs_fin_pit` (老版 31 字段) | ❌ deprecated | 已被 `cn_cs_fin/{bs,is,cf}/ALL` 取代, 待删 |

### 何时用 scripts/rq_fetcher.py?

- **不应该**: 任何在 config.yaml 已注册的数据集 — 都走 pipeline
- **可以**: 临时探索 (取数验证字段) / 一次性测试 / pipeline 之外的快速兜底
- **必须**: 新数据集**先在 config.yaml 注册 + 跑通**, 再考虑是否需要扩展 fetcher mode

### Pipeline 反模式 (禁止)

| ❌ 反模式 | ✅ 正确做法 |
|---|---|
| 直接 `pd.DataFrame.to_parquet` 写 `.data/raw/ricequant/` | 走 `pipeline.run_dataset()` 经 storage.py 写 (含 dedup/schema/encoding) |
| 用 `rq_fetcher.py fetch --dataset cn_cs_fin/bs/ALL` 拉 | 用 `cli.py run "cn_cs_fin/bs/ALL"` (复用 quota 接力 + 进度) |
| 在 scripts/ 写一次性 bootstrap_xxx.py | 在 config.yaml 注册新数据集 + 必要时扩展 mode |
| 跳过 Phase 0 直接跑 Phase 1 | Instrument 是上游依赖, 必先 Phase 0 |

---

## 工作流程

### Phase 1: 理解用户意图

解析用户的自然语言描述，提取以下维度：

| 维度 | 示例 |
|------|------|
| 资产类别 | 股票、指数、基金、期货、期权、可转债、宏观 |
| 数据类型 | 行情、财务、因子、成分、持仓、估值、风险因子、一致预期 |
| 频率 | tick、1min、5min、15min、30min、60min、1d、1w |
| 时间范围 | 起止日期 |
| 标的范围 | 全市场 / 指定股票池 / 指数成分 |

**意图不明确时** → AskUserQuestion：
- "你需要哪类资产的数据？"
- "数据频率是什么？日线还是分钟线？"
- "需要覆盖的时间范围？"
- "全市场还是特定标的？"

### Phase 2: API 定位与确认 (L1 → L2 → L3)

```
1. Read references/api_catalog.md → grep 关键词
   命中 → 取 API 名 + 参数列表 → 跳到 Phase 3
   未命中 → 继续 L2

2. Run scripts/browse_rqdata.py apis --category <stock|future|option|...>
   或 browse_rqdata.py factors --keyword <关键词>
   命中 → 跳到 Phase 3 (同时回填 api_catalog.md)
   未命中 → 继续 L3

3. curl https://www.ricequant.com/doc/document-index.txt → grep <topic>
   定位到具体 .md → curl 拉下保存 /tmp/ → Read 定位 API
   仍未命中 → AskUserQuestion 让用户确认需求是否合理 / 改用其他数据源
```

**字段验证**: 找到 API 后，用 `browse_rqdata.py fields --api <name> --symbol <sample>` 实拉验证字段，避免文档过期。

**确认流程** → AskUserQuestion 向用户展示:
- 选中的 API 函数及关键参数
- 预估数据量和配额消耗
- 建议的本地存储结构 (数据集命名 / 分区)

### Phase 3: 检查本地已有数据

```bash
# 查看已有米筐数据集
ls .data/raw/ricequant/

# 查看特定数据集 README + 字段
cat .data/raw/ricequant/{dataset}/README.md
grep -A 20 "^## {dataset}" .data/raw/ricequant/FIELD_INDEX.md
```

对照 `.data/raw/ricequant/FETCH_PLAN.md` 和 `.data/raw/ricequant/FIELD_INDEX.md`：

| 场景 | 决策 |
|------|------|
| 数据已存在且完整 | 告知用户，建议增量更新 `rq_fetcher.py update --dataset ...` |
| 数据存在但缺失日期 | 仅拉取缺失部分 (rq_fetcher 自动检测) |
| 数据不存在 | 新建数据集，先走 Phase 4 协商命名 |

### Phase 4: 协商本地数据结构（强制 ASK）

**禁止**: 未经用户确认直接创建数据集目录。

使用 AskUserQuestion 向用户展示：
1. 建议的数据集命名（遵循 [naming_conventions.md](references/naming_conventions.md)）
2. 建议的分区方式（按年 / 按代码 / 快照）
3. 字段列表和类型
4. 预估存储空间
5. 与已有数据的关系（如与 gild 同类数据的对比、是否复用 cn_cs_instrument 反查）

### Phase 5: 配额预估与确认（强制 ASK）

```bash
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_quota.py estimate \
  --api get_price --symbols 4000 --days 250 --frequency 1d
```

展示给用户：
- 预估数据量（MB）
- 占当前账号 / 总账号配额百分比
- 建议分多少天完成
- 如超限 → 建议多账号接力策略

**配额超过当日 90%** → 必须 AskUserQuestion 确认后才能执行。

### Phase 6: 执行取数 (★ 优先走 pipeline)

**默认路径** — 走 pipeline cli:

```bash
# 已在 config.yaml 注册的数据集
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py run "cn_cs_quote_1d"

# 限定年份 (替代 start-date/end-date)
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py run "cn_cs_quote_1d" -y 2024 -y 2025

# schema 不一致 / 字段扩展 → --replace 覆写
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py run "cn_cs_fin/bs/ALL" --force --replace

# 跑整个 phase
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py phase 1
```

**新闻专用约束**：

- `rqdatac_news` 必须在 `rqdatac.init()` 前导入；`quota.py` 与探索脚本会自动注册扩展命名空间。
- raw 唯一键为 `(secu_code, datetime, news_id)`；`datetime` 是 `ann_date`，`original_time` 是 `biz_date`。
- `datetime < original_time` 的记录保留在 raw 并标记 `pit_valid=False`，检索索引/MCP 必须隔离。
- 完整自然月最多 100 个股票一批，在内存中只聚合当前一个月；任一 batch 失败时整月不写，全市场整月空结果硬失败。
- 历史封闭月默认不重拉，当前开放月始终从月初重拉并原子替换。除明确修复历史外，不对新闻使用 `--force`。

**新数据集** — 先在 config.yaml 注册:

```yaml
datasets:
  cn_cs_my_new_dataset:
    mode: A                              # 选 A/B/C/D/E 之一
    api: <米筐 API 名>
    api_kwargs: {<参数>}
    batch_size: 100
    dedup_keys: [secu_code, date]
```

注册后再走 `cli.py run`。

**Ad-hoc 兜底** (仅用于 config 之外的临时取数):

```bash
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py fetch \
  --api get_price --dataset cn_temp_test --start-date 2024-01-01 --end-date 2024-12-31
```

核心原则 (无论走哪条路径都保证):
- **一取一落** — 每个 batch 取到后立即写入 parquet，不在内存中积累
- **配额实时追踪** — 每批写入后更新 `logs/ricequant/.quota/` 日志
- **断点续传** — 下次运行自动检测已有数据，跳过已取批次
- **超限自动切换** — 当前账号接近 STOP_THRESHOLD 时自动切下一个账号
- **全部账号耗尽** → 自动暂停，写明日 0 点恢复计划
- **schema 检测** — pipeline storage 自动检测 schema 漂移并提示 `--replace`

### Phase 7: 验证与收尾

1. 数据完整性验证:
```bash
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py validate \
  --dataset cn_eq_stock_quote_1d
```

2. 文档同步 (P9 信任靠文档):
   - 创建/更新 `.data/raw/ricequant/{dataset}/README.md`
   - 更新 `.data/raw/ricequant/FIELD_INDEX.md` (扫描派生)
   - 更新 `.data/raw/ricequant/README.md` 数据集清单
   - 如本次发现新 API → 回填 `references/api_catalog.md` (覆盖状态标记)
   - 如本次踩坑 → 回填 `references/pitfall.md`

3. 数据质检 (可选):
```bash
/auto-data:dq --source ricequant --dataset cn_eq_stock_quote_1d
```

---

## 关键 API 分类速查

| 分类 | 核心函数 | 说明 | 对应 gild 数据 |
|------|----------|------|----------------|
| **合约信息** | `all_instruments()`, `instruments()` | 全市场合约列表 | SecuMain |
| **行情数据** | `get_price()` | OHLCV + 复权 | QT_DailyQuote |
| **财务数据** | `get_pit_financials_ex()` | PIT 三表 | LC_BalanceSheet 等 |
| **因子数据** | `get_factor()` | 技术+基本面因子 | — |
| **指数成分** | `index_components(start_date/end_date, return_create_tm=True)` | 指数成分事件快照；保留首个快照、成分集合变化日和区间末日 watermark 完整成分 | LC_IndexComponents |
| **指数权重** | `index_weights(start_date/end_date)` | 指数成分权重 | LC_IndexComponentsWeight |
| **指数行情** | `get_price()` (INDX) | 指数 OHLCV | QT_IndexQuote |
| **基金净值** | `fund.get_nav()` | 单位/累计/调整净值 | MF_NetValue |
| **基金持仓** | `fund.get_holdings()` | 重仓持仓 | MF_StockPortfolioDetail |
| **期货行情** | `get_price()` / `futures.get_dominant_price()` | 主力连续 | — |
| **期权Greeks** | `options.get_greeks()` | IV/Delta/Gamma等 (试用0行) | — |
| **可转债** | `convertible.get_indicators()` | 转股溢价率等 | Bond_ConBDStockChange |
| **风险因子** | `get_factor_exposure()` | BARRA 因子暴露 (试用0行) | — |
| **一致预期** | `consensus.get_comp_indicators()` | 盈利预测 | — |
| **宏观数据** | `econ.get_factors()` | 宏观指标 | — |
| **行业分类** | `get_instrument_industry()` | 申万/中信/聚源 | LC_ExgIndustry |
| **交易日历** | `get_trading_dates()` | 全市场交易日列表 (`market=cn/hk`, **注意**: 不是 `get_trading_calendar`) | QT_TradingDayNew |

> 完整列表 (含 124 已审计 API + 真缺失/试用限制标注) 见 [references/api_catalog.md](references/api_catalog.md)

---

## 工具脚本

### browse_rqdata.py — 数据字典动态探索 (L2)

```bash
# 列出所有资产类别
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py categories

# 列出某类资产的可用 API
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py apis --category stock

# 查看 API 的可用字段 (实拉验证)
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py fields \
  --api get_price --symbol 000001.XSHE

# 查看合约信息
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py instruments \
  --type CS --date 2024-01-02 --limit 50

# 搜索因子
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py factors --keyword "pe"

# 查看行业分类
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py industry \
  --source sws_2021 --level 1

# 查看交易日历
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py calendar \
  --start 2024-01-01 --end 2024-12-31

# 查看配额
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py quota

# 抽样调用
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py sample \
  --api get_price --symbol 000001.XSHE --days 5
```

### rq_fetcher.py — 取数引擎

```bash
# 取数（自动分批、即落盘、配额追踪、断点续传、账号接力）
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py fetch \
  --api get_price \
  --dataset cn_eq_stock_quote_1d \
  --start-date 2010-01-01 \
  --end-date 2024-12-31 \
  --batch-size 100

# 增量更新（自动检测缺失日期）
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py update \
  --dataset cn_eq_stock_quote_1d

# 验证数据完整性
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py validate \
  --dataset cn_eq_stock_quote_1d

# 查看取数进度
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py status \
  --dataset cn_eq_stock_quote_1d
```

#### fetch-daily — 按交易日切任务的多账号并行取数 (行情类首选, 2026-07-08)

单交易日 = 单任务: worker 拉一天全市场 → 原子写 `.daily_parts/<date>.parquet`
(整日完整才落盘, part 存在 = 断点完成); 父进程收尾把 parts **流式 unique merge**
进按年文件 (按日整体替换, 逐 row-group 处理, 1.3 亿行年文件 merge 峰值 <1GB)。

优势 vs `fetch` (按标的×整段范围): ① 单 worker 内存 ~单日数据量 (1m 全市场约
125 万行 / 150MB), 不随日期范围增长; ② 默认每账号 1 进程 (5 账号 = 5 并行);
③ 年文件全程原子, 只在 merge 时被单写者触碰一次。

```bash
# quote_1m 增量补拉 (推荐日常用法; 06-12 半天水位日直接含入, merge 按日替换去重)
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py fetch-daily \
  --dataset cn_cs_quote_1m --start-date 2026-06-12 --end-date 2026-07-07 \
  --frequency 1m

# 拉取与合并分离 (错峰 IO: 先拉 parts, 空闲时再合并)
... fetch-daily --dataset cn_cs_quote_1m --start-date ... --end-date ... --no-merge
... fetch-daily --dataset cn_cs_quote_1m --start-date ... --end-date ... --merge-only

# --workers 0 (默认) = 账号数 (每账号 1 进程); --batch-size 500 = 单日内按标的批大小
```

#### repair patch — 本地 API 点状取数 + 本地/云端离线事务修复（2026-07-11）

`fetch-daily` 是**整日全市场替换**，`backfill_gaps_cs_quote_1m.py` 是**缺口追加**；二者都不能用于“少数已存在 bar 的值异常”修复。云端又可能没有 RQData license/SDK，因此正式修复必须分成两个职责隔离的命令：

1. `fetch-repair-patch`：只在有 RQData 的本机按 inventory 点状取数，生成很小的 parquet+manifest；**不读、不写 raw**。
2. `apply-repair-patch`：本地和云端复用原 inventory + parquet + manifest 三件套，完全离线校验并事务修复年度 raw；**不 import/初始化 rqdatac**。

执行前必须先取得用户对数据修复与本次 API 配额消耗的明确确认。

```bash
# 0) inventory：allow_empty 默认 false。只有实拉确认供应商返回 0 行且需要
#    delete-only 的股日才能显式 true。停牌本身不是理由：在固定
#    skip_suspended=false 口径下，600817.SH/2012-05-17 实际返回 240 根平盘零量 bar。
# date,secu_code,allow_empty
# 2012-05-17,600817.SH,false
# 2012-05-17,600818.SH,false

# 1) 本机联网点状取数：只生成 bundle，绝不碰 raw
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py \
  fetch-repair-patch \
  --inventory /path/repair_stock_days.csv \
  --patch /path/cn_cs_quote_1m_repair.parquet

# 输出默认配对：
# /path/repair_stock_days.csv               # scope 外部 SHA 锚，必须原样保留
# /path/cn_cs_quote_1m_repair.parquet
# /path/cn_cs_quote_1m_repair.manifest.json

# 2) 本机先完全离线 dry-run，再应用；dataset-dir 可显式指向任意副本
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py \
  apply-repair-patch \
  --inventory /path/repair_stock_days.csv \
  --patch /path/cn_cs_quote_1m_repair.parquet \
  --dataset-dir .data/raw/ricequant/cn_cs_quote_1m \
  --dry-run
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py \
  apply-repair-patch \
  --inventory /path/repair_stock_days.csv \
  --patch /path/cn_cs_quote_1m_repair.parquet \
  --dataset-dir .data/raw/ricequant/cn_cs_quote_1m

# 3) 只上传上面三个小文件（原 inventory + patch + manifest，保持文件名和 SHA
#    不变）；云端无需 rqdatac。路径须遵循 auto-aliyun:aliyun-environment 规范
#    （公共只读入口 /lakebase/public/raw，个人可写区 /lakebase/<user>/workspace/）。
#    若云端使用个人 COW overlay，先做完整计划：
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py \
  prepare-repair-overlay \
  --shared-raw-root /lakebase/public/raw \
  --personal-raw-root /lakebase/<user>/workspace/aqh-data/raw \
  --dry-run

# prepare dry-run 审核后去掉 --dry-run 应用。personal raw/ricequant/cn_cs_quote_1m
# 三层必须是真目录；若 personal raw 当前是共享根 symlink，命令会 fail-closed，
# 必须在用户批准后先只移除该个人 symlink，再重跑 prepare（绝不改共享源）。

# 4) 在本人 CPU 账号（quant01/quant02）做离线 apply（不进 GPU Pod）；先 dry-run。
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_fetcher.py \
  apply-repair-patch \
  --inventory /lakebase/<user>/workspace/patch/repair_stock_days.csv \
  --patch /lakebase/<user>/workspace/patch/cn_cs_quote_1m_repair.parquet \
  --dataset-dir /lakebase/<user>/workspace/aqh-data/raw/ricequant/cn_cs_quote_1m \
  --dry-run
# 审核 manifest 中的 requested/empty/synthetic_fields/sha256 后去掉 --dry-run。
```

硬门：

- API 口径锁死 `get_price(frequency='1m', adjust_type='none', skip_suspended=False)`，不依赖 SDK 默认值；停牌日保留并以前值填充平盘零量 bar。真实请求字段只含 `open/high/low/close/volume/total_turnover`；任一核心字段缺失硬失败。manifest `api_contract` 必须逐项固化该口径。
- `num_trades` 在 2021-06-25 前官方不可用，补丁统一按该 dataset README 口径填 `0.0`，且 manifest 的 `synthetic_fields` 必须逐股日记录；不能把核心字段也用合成值兜底。
- manifest 固化 API 口径、parquet Arrow schema、parquet SHA-256、inventory 文件名/SHA-256/rows、requested stock-days、显式 `allow_empty`、实际 empty stock-days、synthetic fields。apply 强制传原 inventory，逐字节 SHA 和 canonical scope 必须与 manifest 完全一致；manifest 自哈希不能单独扩张 delete scope。
- API 空返回默认硬失败。只有 inventory 对该股日显式 `allow_empty=true` 时才允许 manifest 记录空股日，并在 apply 中执行 delete-only；不能凭“可能停牌”自动放行。
- apply 按 stock-day **delete-then-insert**，不能仅覆盖同分钟键；这样 API bar 数变化和停牌空返回都不会残留旧 bar。delete-only 重跑时，只有 manifest/原 inventory 均为 `allow_empty=true` 且 patch 对该股日为 0 行，才允许写前 scope 已为 0 行；其他 missing-existing 一律失败。
- apply 以一个 parquet row-group + 小 patch 为内存上限：输入/候选/写后都证明 `(secu_code,datetime)` 跨 row-group 严格递增唯一，并校验 `output=input-deleted+patch` 行数恒等式与写后 scope 精确相等；禁止整年 `pd.read_parquet` 物化。
- 所有受影响年度先全部 staging，再统一原子 commit；任一年度写后验证失败，全部年度恢复原文件/软链。`KeyboardInterrupt/SystemExit` 也先恢复再原样传播；progress 只在整个跨年度事务成功后提交。
- `.repair_patch_writer.lock` 使用 stdlib `fcntl.flock(LOCK_EX|LOCK_NB)` 覆盖 recovery→preflight→transaction→progress；锁文件可常驻但进程退出/崩溃自动释锁，第二个活跃 apply 直接失败，不能把首进程的活 journal 误判为崩溃事务。文件系统不支持可靠 flock 时 fail-closed。
- dataset 同目录持久化 `.repair_patch_transaction.json`，记录 target/backup/staged/year/patch SHA。apply 每次开始先自动恢复旧 journal；恢复通过临时 hardlink/symlink 克隆 backup，不消费唯一备份，恢复完成并 fsync 后先删 journal 再清 backup，因此进程 SIGKILL/主机崩溃可幂等续恢复。
- 新云文件系统上线前必须在目标 dataset 目录做 `fcntl.flock` 与 directory `fsync` 小文件 smoke；不支持时禁止 apply。当前实现会 fail-closed 并保留可恢复 journal/backup，不能为了兼容挂载而跳过持久化门。
- 年度软链以 COW 变为个人真实文件，共享文件不变。同一 inventory+patch+manifest 可分别应用于本地 raw 与云端个人 raw，结果必须一致。
- 正式修复后必须重建受影响 matrix 并重跑 `/auto-data:dq`，不能以 apply 命令成功替代数据质量验收。

旧 `repair-price --inventory ...` 仅保留单机一步式兼容入口，底层写入同样是 row-group 流式；它不支持 `allow_empty/delete-only`，也不能承担跨机器传输。新任务一律使用两阶段命令。

### rq_quota.py — 多账号配额管理

```bash
# 查看今日配额（所有账号汇总）
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_quota.py status

# 预估取数消耗
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_quota.py estimate \
  --api get_price --symbols 5000 --days 250 --frequency 1d

# 查看历史配额日志
.venv/bin/python3 agent/skills/data/ricequant/scripts/rq_quota.py history --days 7
```

### update_all.py — 一键全量更新

```bash
# 跑全部已注册数据集的增量更新 (适合每日 cron / gateway)
.venv/bin/python3 agent/skills/data/ricequant/scripts/update_all.py

# 多账号任务池并行 (推荐): --workers 0 = 读 settings parallel 段 (账号数×2, 当前 10)
# worker 绑定账号 round-robin, 规避单账号连接数超限 (见 pitfall.md §11)
.venv/bin/python3 agent/skills/data/ricequant/scripts/update_all.py --workers 0

# 调试: 全程 pin 单账号
.venv/bin/python3 agent/skills/data/ricequant/scripts/update_all.py --datasets cn_cs_vwap_1d --account 1
```

### bootstrap_cs_quote_1m.py — 分钟线批量回补

```bash
# 分钟级历史行情专用回补 (超大流量, 单独走)
.venv/bin/python3 agent/skills/data/ricequant/scripts/bootstrap_cs_quote_1m.py
```

---

## 配额安全机制

### 三级保护 (单账号)

| 级别 | 触发条件 | 行为 |
|------|----------|------|
| **INFO** | 已用 < 70% | 正常取数，每批记录 |
| **WARN** | 已用 70%-90% | 黄色警告，继续执行 |
| **STOP** | 已用 ≥ 90% | 自动切下一个可用账号；全部 STOP → 暂停 |

### 多账号接力 (配置)

`config/settings.yaml`:
```yaml
data_sources:
  ricequant:
    license_key: "<primary>"            # 单账号
    license_keys:                       # 多账号 (覆盖单账号)
      - "<acct0>"
      - "<acct1>"
      - "<acct2>"
    daily_quota_bytes: 1073741824       # 可覆盖默认 1GB
    quota_warn_pct: 0.70
    quota_stop_pct: 0.90
```

总可用配额 = 账号数 × 1GB/天。

### 配额日志

```
logs/ricequant/.quota/
├── 2026-05-12.json           # 全局聚合日志
├── 2026-05-12_acct0.json     # 账号 0 单独日志
├── 2026-05-12_acct1.json     # 账号 1 单独日志
└── summary.json              # 跨天汇总
```

每条记录: `timestamp / api / dataset / symbols_count / rows_fetched / bytes_estimated / cumulative_bytes / account_idx`

---

## ASK 触发点

以下场景必须使用 AskUserQuestion，禁止自行决定：

| 场景 | 原因 |
|------|------|
| 确定数据集命名和目录结构 | 命名影响全局一致性 |
| 确认 API 选择和字段列表 | 避免取到不需要的数据浪费配额 |
| 配额消耗超过 90% | 试用账号资源有限 |
| 数据与 gild / 已有 ricequant 数据重叠 | 用户需决定是否替换 |
| 遇到 API 返回异常 / 试用 0 行 | 可能是权限不足或参数错误 (见 pitfall.md §8) |
| 首次执行大批量取数 | 确认分批策略和时间安排 |
| L3 在线文档发现新 API 而 L1 未列 | 用户决策是否纳入管道 |

---

## 与 gild 的对比和迁移路径

米筐作为 gild 的替代数据源，优势在于：
- **API 直连** — 无需手动导出+邮件传输
- **实时性** — 可获取盘中实时数据
- **增量简单** — 自动检测缺失日期
- **品类更全** — 覆盖期货、期权、可转债等 gild 未覆盖品类

迁移策略：
1. 在 `.data/raw/ricequant/` 建立平行数据集
2. 通过 `/auto-data:align` 做数据对比验证
3. 验证通过后逐步切换引用源
4. gild 数据保留作为备份和交叉验证

---

## 与其他 Ricequant 生态组件的关系

| 组件 | 在 AQH 的位置 | 引用方向 |
|------|---------------|----------|
| **RQData** (本 skill) | `agent/skills/data/ricequant/` | 数据源, 落地到 `.data/raw/ricequant/` → matrix |
| **RQAlphaPlus** | `strategy/` 引用 (回测) | 通过 `quant_core/data/rqalpha_bridge/` 引用本数据 |
| **RQFactor** | `factor/` 可选引用 | 自定义算子用 `quant_core/factor/ops/`，不直接引米筐 |
| **RQOptimizer** | `quant_core/optimizer/` 可选 | 替代 cvxpy 的备选方案 |
| **RQPAttr** | 未接入 | 如需引入需新建独立模块评审 |

跨组件文档查询见 [references/online_docs.md](references/online_docs.md) §4.

---

## 存储约定

### 目录结构

```
.data/raw/ricequant/
├── README.md                     # 数据源总览
├── FIELD_INDEX.md                # 全量字段索引 (扫描派生, 不手改)
├── FETCH_PLAN.md                 # 数据拉取计划 (拉取顺序/命名/策略)
├── .quota/                       # 配额日志 + 进度追踪（不同步 OSS）
│   ├── 2026-05-12.json           # 每日配额使用记录 (聚合)
│   ├── 2026-05-12_acct{N}.json   # 每账号单独
│   └── fetch_progress.json       # 拉取进度 (断点续传)
│
│── Instrument 基础信息 (按米筐 type 分类) ──────────
├── cn_cs_instrument/             # A股合约 (5546)
├── cn_etf_instrument/            # ETF (1682)
├── cn_indx_instrument/           # 指数 (7835)
├── cn_future_instrument/         # 期货 (10963)
├── cn_option_instrument/         # 期权 (208366)
├── cn_convertible_instrument/    # 可转债 (1139)
├── cn_lof_instrument/            # LOF (533)
├── cn_spot_instrument/           # 现货 (19)
├── cn_repo_instrument/           # 回购 (20)
├── cn_reits_instrument/          # REITs (82)
├── cn_fund_instrument/           # 场内基金汇总 (2744)
│
│── A股时序数据 ─────────────────────────────────
├── cn_cs_quote_1d/               # A股日线行情
│   ├── README.md
│   └── {year}.parquet            # 2005~当年
├── cn_cs_adj_factor/             # A股复权因子
├── cn_cs_factor_1d/              # 全量因子库 (13,482 因子, 13 类型, 按类型子目录分库)
│
│── 指数/宏观 ───────────────────────────────────
├── cn_indx_component/            # 指数成分事件快照 (变化日 + watermark 完整成分集合)
├── cn_macro_yield_curve/         # 国债收益率曲线
├── cn_macro_shibor/              # Shibor 利率
└── trading_calendar/             # 全市场交易日历 (market=cn/hk)
```

> 完整拉取计划和命名规范见 `.data/raw/ricequant/FETCH_PLAN.md`。当前已落地 136 个数据集 (`ls .data/raw/ricequant/ | wc -l` 校验)。

### parquet 写入规范
- 压缩: snappy
- 分区: 按年（默认）
- 去重: 每次写入前按主键去重
- 编码: 字符串列 utf-8
- 合约代码: 统一转为项目标准格式（SH/SZ 后缀）通过 `normalize_code()`

### gitignore 边界

```
.data/raw/ricequant/**          # 数据本体不入 git
agent/skills/data/ricequant/.cache/**  # 临时在线文档缓存不入 git
```

---

## 关键参考

- 数据三层规范 → `CLAUDE.md` § "数据三层 (硬约束)" / § "数据使用流程"
- 项目独立性 (P11) → `CLAUDE.md` § "P11 — 项目独立性"
- raw 字段判断硬约束 (P3) → `CLAUDE.md` § "★ raw 字段判断硬约束"
- matrix 入口 → `agent/skills/data/matrix/SKILL.md`
- 数据对齐校验 → `/auto-data:align`
- 数据质检 → `/auto-data:dq`
