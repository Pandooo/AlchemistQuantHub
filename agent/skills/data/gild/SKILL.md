---
name: gild
description: 聚源数据库 (JYDB) 数据运维工具。用户已合规购买聚源金融数据服务并享有完整使用授权，数据仅用于内部量化研究，不做二次分发或对外销售。聚源为本地落地数据库（Oracle），Agent 通过数据字典定位表+生成 SQL，由用户在授权网络环境手动搬运数据到本地缓存。触发词：/auto-data:gild
argument-hint: [数据需求描述]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on: ["用户在授权 Oracle 环境可执行 gild_export.py 并把 packages 邮件搬运回本地"]
produces:
  - ".data/raw/gild/<dataset>/{year}.parquet (by_year)"
  - ".data/raw/gild/<dataset>/all.parquet (snapshot)"
  - ".data/raw/gild/FIELD_INDEX.md (扫描派生)"
  - "data/pipeline/registry.yaml (条目更新)"
---

# /auto-data:gild — 聚源数据库 (JYDB) 数据运维

## ⚠ 字段查询硬约束

**通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束"**: 字段判断前必扫 `.data/raw/gild/FIELD_INDEX.md`, 不允许只读单表 README 外推. gild 特例: 行业分类有 `standard` 字段标识不同版本 (e.g. standard=9 旧申万到 2019, standard=38 新申万 1990-至今), 选错版本会导致样本截止. 财报分 `Q/MRQ/TTM` 多种汇总形态, 选错会导致单季度 vs 累计数据混淆.

## 🚨 P0 — 科创板数据分表必读 (更新 2026-04-28)

聚源对"国内上市公司数据库" (product 103) 与"科创板数据库" (product 489) **物理分表**。

**所有 A 股数据查询默认只覆盖主板/创业板/中小板, 不含科创板 (688xxx/689xxx)**：
- `LC_BalanceSheetAll` / `LC_IncomeStatementAll` / `LC_CashFlowStatementAll` —— 数据字典明确标注"不含科创板"
- `LC_DIndicesForValuation` / `LC_MainSHListNew` / `LC_SHNumber` / `QT_DailyQuote` / `QT_PriceLimit` / `LC_Dividend` / `QT_StockAdjustFactor` / `LC_ShareStru` / `LC_ExecutivesHoldings` / `LC_RewardStat` / `LC_LeaderPosition` / `LC_ExgIndustry` 等同理
- 科创板对应独立表 **`LC_STIB*`** (LC_STIBBalanceSheet / LC_STIBDailyQuote / LC_STIBMainSHList / ...)

### ✅ 架构决策 (2026-04-28): STIB 已合并到 gild_export.py 主流程

**不再需要独立的科创板补拉脚本**（`gild_starboard_backfill.py` / `gild_starboard_merge.py` 已废弃设计）。`agent/skills/data/gild/scripts/gild_export.py` 在导出时同时查询主板表 + 对应 STIB 表，合并后写入同一 parquet。

**统一导出流水线**:
```
远程 Oracle (主板 SQL + STIB SQL 同批) → 邮件搬运 → 本地导入 → (可选) 衍生刷新
```
- 远程: `python3 gild_export.py --only <keys>` → 主板 + STIB 自动合并, 输出 `gild_packages/*.bin`
- 本地 (全量): `agent/skills/data/gild/scripts/gild_import.py <收件目录>` → 直接归档到 `.data/raw/gild/`
- 本地 (增量): `agent/skills/data/gild/scripts/gild_merge_incr.py <收件目录>` → 将 `incr.parquet` 按年合并入缓存
- 本地 (衍生刷新): 若涉及 fininfo → 重跑 `data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/`

**三类表处理策略** (在 gild_export.py 中的实现方式):

| 类型 | 主表 | 科创板数据 | gild_export.py 实现 |
|---|---|---|---|
| **A. 物理分表** | LC_BalanceSheetAll / QT_DailyQuote 等 | LC_STIBBalanceSheet / LC_STIBDailyQuote | DATASETS 条目同时含 `sql_fn` + `stib_sql_fn`; 导出引擎自动 concat 后写入同一文件 |
| **B. 跨市场表 + SecuCategory 过滤** | C_EX_Stock / C_EX_TargetPrice / LC_FreeFloat / LC_SpecialTrade | 与主板同表 | WHERE 去掉 `SecuCategory=1`; 无需 `stib_sql_fn` |
| **C. STIB 无 CompanyCode 的特殊表** | LC_LeaderPosition | LC_STIBLeaderPosition (无 CompanyCode) | `stib_sql_fn` 中 JOIN LC_STIBLeaderIntroduce 经 RID→ID 反查 CompanyCode |

**STIB 合并细节** (gild_export.py 内部逻辑):
1. **by_year 非分块**: STIB df 在内存中与主板 df concat → 写同一 parquet
2. **by_year 分块大表** (如 quote_1d): 主板分块写完后, 小批 STIB 数据 read-back concat → 覆写
3. **snapshot 快照**: 同内存 concat 方式
4. **增量 `-i N`**: `_sql_to_incremental()` 同样作用于 STIB SQL 模板, 产出含 STIB 的 `incr.parquet`
5. **年份守卫**: 科创板 2019-07-22 开板, `year < 2019` 时跳过 STIB 查询

**Agent 硬约束**:
1. **新增 A 股数据集时**, 在 `agent/skills/data/gild/scripts/gild_export.py` 的 DATASETS 条目中必须同时注册 `stib_sql_fn`（Type A）或修改 WHERE（Type B），禁止只导主板数据
2. **定位 A 股数据时**, 必须查 references/ 明确说明 STIB 对应关系
3. **排查 `.data/raw/gild/` 数据异常**时, 优先检查 688*/689* 覆盖率, 若为 0 且时间>2019-07 → 需用含 STIB 的新版 gild_export.py 重新导出该年份

**使用限制** (策略开发前必读):
1. 回测 2019-07-22 后, **必须**核验 `df[df.secu_code.str.startswith(('688','689'))]` 行数>0
2. 新增 A 股源表时, 必须同步在 `gild_export.py::DATASETS` 中登记 `stib_sql_fn`（或放宽 WHERE）
3. 定位已有 A 股数据时, **必须**查 references/tables_stock.md 的 STIB 对应关系
4. **字段差异遗留**: 合并后 bulletintype / accountingstandards / position (code) / sequencenumber 等字段科创板行为 NaN, 下游需处理
5. `cn_eq_stock_fininfo_wind/` 派生视图自动含科创板 (依赖 fininfo 已合并), 增量时需重跑衍生管道
6. **永久缺失**: `cn_eq_stock_suppcust` 科创板数据 (LC_STIBSuppCustDetail 聚源未落表)

**科创板独立库分组 (product 489)**:
- 基本资料 (490) / 行业板块 (491) / 分红融资 (492) / 股东股本 (493) / 公告资讯 (494) / 行情交易 (495)
- 财务报表 (496) / 报表附注 (497) / 财务指标 (498) / 财务衍生 (499) / 人力资源 (500) / 公司治理 (501)
- 产品供销 (504) / 核心技术 (505) / 重大事项 (507)

**详细数据集状态表 + 审计命令**: 见 `.data/raw/gild/README.md` "P0 — 科创板数据分表" 章节

---

## 🇺🇸 P0 — 美股口径必读 (2026-09-03 对接)

聚源美股库 (product 105) 已对接 **基本资料(157) 7 表 + 行情交易(159) 1 表 + 融资分红(160) 2 表 + 公司行为(4065) 1 表**，共 11 个数据集。完整表映射见 `references/tables_us_stock.md`。

### 三条硬约束

1. **secucode 不是主键** — 美股退市 ticker 会被新发行人复用 (主表实测 1,848 行重复)。所有美股表 unique_key 一律以 **`innercode`** 打头，跨表关联/拼历史行情必须用 innercode，secucode 只作展示。

2. **US_SecuMain 不等于美股** — 主表是"美国等境外市场"，含约 700 行非美交易所证券 (新加坡/台湾/澳洲等)，且 69,930 行中 OTC 占 48,053 行 (69%)。SQL **不在库侧裁剪市场**，保留 `secumarket` 列由消费端过滤：严格三大主板用 `secumarket IN (76, 77, 78)` (AMEX/NASDAQ/NYSE)，在市约 5,500 只。

3. **没有现成复权因子表** — `US_DailyQuote` 是未复权行情，聚源美股库无 `HK_AdjustingFactor` / `QT_StockAdjustFactor` 的对应物。自建复权需三表合并：`US_Dividend` (现金分红, 2015-03-26起) + `US_CapEvents` (拆并股/送红股 + AdjustmentFactor, 2016-10-27起) + `US_ADRRatioChange` (ADR比例, 2019-12-19起)。**行情从 1990 年起而事件表最早 2015 年 —— 2015 年前的美股复权聚源做不了，长历史需 CRSP / FMP。**

### 全类别口径

`us_stock_basic` 与 `us_stock_quote_1d` **不过滤 SecuCategory** (2026-09-03 口径变更)：普通股74 / ADR75 / 优先股55 / ETF62 / 临时证券78 / GDR101 / 其他DR 201-208 全收，消费端按 `secucategory` 列自行过滤。

> ⚠️ 旧缓存是 `SecuCategory=74` (行情) 与 `IN (74,75)` (主表) 的窄口径且缺 6 列，**口径变更后必须全量重导，不能只跑 `-i N` 增量**。

### 实测落地状态 (2026-09-03)

**7/11 有数据**: quote_1d (3435万行, 1990-2026 连续) / dividend (19.4万) / basicinfo (11.6万) / marking (4.9万) / secu_changes (1.7万) / cap_events (7,909) / code_rel (649)。
**4/11 本聚源实例无数据** (导出 0 行, 代码与注册均保留待回灌): `us_company_info` / `us_company_changes` / `us_stock_adr_ratio` / `us_stock_ipo`。

> 两处主键实测校正 (窄键把真实数据误判为重复): `dividend` 需加 `dirdecipubldate+dividendps+dividendpayabledate`
> (同一除息日多笔派息); `cap_events` 需加 `pubdate+eventtype` (同一事件多次公告修订, 消费取最新 pubdate)。
> 详见 `references/tables_us_stock.md`。

### 全量口径 (无主观日期截断)

10 个 snapshot 表 SQL **零 WHERE**, 库里有多少导多少; 唯一按年切片的 `us_stock_quote_1d` 区间为 `[1960, 当前年+1]`。

> ⚠️ 全局 `YEAR_START = 1990` 是 **A 股导向的默认值**, 原调用点 `ys = max(args.year_start, ds.year_start)`
> 使它成为所有 by_year 数据集的硬下界 —— 数据集声明的更早起点会被静默抬高。2026-09-03 已修复为
> "用户未显式传 `--year-start` 时以 dataset 声明为准"。**新增 by_year 数据集时务必显式声明 `year_start`,
> 不要默认继承 1990。**
>
> 仍受此默认影响、尚未处理的数据集: `hk_stock_quote_1d` (字典 1980 起, 实导 1990, 缺 10 年)、
> `exec_holdings` (字典 1989 起, 实导 1990, 缺 1 年) —— 补齐需重导对应数据集, 待用户决策。

### 语义陷阱

- `US_Dividend.DividendPS` 含义随 `BonusType` 切换：**490-股票股利时是"每 100 股送股股数"**，其余类型才是"每 1 股现金股息" —— 直接求和算股息率会把送股混进现金分红。
- `US_DailyQuote.TurnoverValue` 单位是**万**；`AvgPrice` = 成交额/成交量。
- 跨市场/板块迁移的证券，连续行情要用 `US_CodeRelationship.RelatedInnerCode` 拼接。
- `US_CapEvents` 复杂事件 (同日 ≥2 个资本事件) 明细在 `ComplexEvents*` / `CompEveO*` / `CompEveS*` 列，只读 `SharechangeRatioX/Y` 会漏。

### Agent 硬约束

- 新增美股数据集时，SQL 一律 `LEFT JOIN US_SecuMain` 带出 innercode + secucode + secumarket，并在 DATASETS 声明 `since_col` (UpdateTime) 与 `merge_key` (innercode 打头)。
- 美股表**无 STIB 概念**，不要套用 `stib_sql_fn`。

---

## 增量更新模式 (-i N)

`gild_export.py` 支持增量模式，只导出最近 N 天的数据，用于日常/定期维护（无需全量重出大包）。

### 增量导出（远端）

```bash
# 过去 30 天增量，指定数据集
python3 gild_export.py -i 30 --only stock_quote_1d valuation_1d fin_derived

# 过去 7 天，全量数据集
python3 gild_export.py -i 7
```

**增量模式工作原理**:
- `_sql_to_incremental()` 自动将 `WHERE EXTRACT(YEAR ...) = :year` 改写为日期范围过滤（`trading_day >= SYSDATE - N` 等）
- snapshot 类型数据集无法改写 SQL，仍做全量导出（量小，无妨）
- 产出文件写入 `{dataset}/incr.parquet`（不覆盖年度 `{year}.parquet`，由本地合并脚本处理）
- STIB 数据同样走增量过滤，与主板数据写入同一 `incr.parquet`

### 增量导入 + 合并（本地，两步）

```bash
# Step 1: 解包（同全量流程，写到临时目录）
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py /path/to/received/ --dest /tmp/gild_incr

# Step 2: 增量合并（将 incr.parquet 写回年度文件）
.venv/bin/python3 agent/skills/data/gild/scripts/gild_merge_incr.py /tmp/gild_incr

# 或：直接传分片目录，gild_merge_incr.py 自动解包
.venv/bin/python3 agent/skills/data/gild/scripts/gild_merge_incr.py /path/to/received/
```

**`gild_merge_incr.py` 合并逻辑**:
- `snapshot` 数据集: 直接覆盖 `.data/raw/gild/` 中对应文件 + 全行去重
- `by_year` 数据集 (`incr.parquet`):
  1. 按日期列将增量数据拆分到各年份
  2. 截断缓存年度文件中与增量重叠的日期区间（防止重复）
  3. Concat + 按主键去重 → 写回对应年度 parquet

### 增量更新后必须执行

```bash
# 去重验证（以 stock_quote_1d 为例）
.venv/bin/python3 -c "
import pandas as pd
df = pd.read_parquet('.data/raw/gild/cn_eq_stock_quote_1d/2026.parquet')
dup = df.duplicated(subset=['secucode','tradingday'], keep=False)
print(f'重复行: {dup.sum()} / {len(df)}')
stib = df['secucode'].astype(str).str.startswith(('688','689'))
print(f'STIB 行: {stib.sum()} / {len(df)}')
"
# 衍生管道刷新（若 fininfo 有更新）
.venv/bin/python3 data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/cli.py run
```

---

## 授权声明（首次进入必读）

- **数据来源合规**：用户已向恒生聚源正式购买 JYDB 金融数据服务，享有该数据库的完整使用授权。
- **使用边界**：所获取数据仅用于本团队内部量化研究、策略回测与报告撰写，**不对外销售、不二次分发、不用于任何商业转售**。
- **为何要"半自动搬运"**：聚源数据库部署在授权内网（Oracle 实例），当前开发机网络环境无法直连该数据库。为了让 AI Agent 仍能高效推进研究，我们构建了"AI 定位表+生成 SQL → 用户在授权环境执行并搬运 parquet → AI 验证"的半自动流水线。整个流程**不涉及任何绕过授权、破解鉴权或抓取未授权数据的行为**，仅是在合法授权范围内做人机协作。

## 核心理念

**数据字典驱动 + 人工搬运，Agent 负责定位和验证。**

聚源是落地数据库（Oracle 11.x，非 API），数据获取流程与 iFinD 等 API 数据源不同：
- Agent 无法直接调用 API 拉取数据
- Agent 的职责：定位所需的表和字段 → 生成 SQL → 告知用户搬运路径 → 验证导入数据

```
用户需求 → 查 references/ → [已有] → 生成 SQL + 存储路径 → 告知用户搬运
                           → [未知] → 查数据字典网站 → 定位表 → 生成 SQL
                                                        ↓
                                              沉淀到 references/
```

---

## ⚠️ 聚源编码体系

聚源不使用市场通用代码（如 600519.SH），而是使用内部编码系统：

| 编码 | 含义 | 说明 |
|------|------|------|
| **InnerCode** | 证券内部代码 | 同一公司的不同证券品种有不同 InnerCode |
| **CompanyCode** | 公司内部代码 | 同一公司所有证券共享一个 CompanyCode |
| **SecuCode** | 证券代码 | 如 "600519"（纯数字，不含交易所后缀） |
| **SecuMarket** | 证券市场 | 83=上交所, 90=深交所（常量表 CT_SystemConst LB=201） |

**SecuMain 是所有表的关联枢纽**：
- 股票/基金表通过 `InnerCode` 或 `CompanyCode` 关联到 SecuMain
- SecuMain 提供 `SecuCode`（证券代码）+ `SecuMarket`（交易所）的映射
- 导出数据时**必须 JOIN SecuMain** 添加可读的证券代码

---

## 数据结构类型

| 结构 | 主键 | 典型场景 | 聚源特点 |
|------|------|---------|---------|
| **OV** | InnerCode | 基本信息、公司概况 | 直接导出快照 |
| **OTV** | CompanyCode + EndDate | 财务报表、宏观指标 | 按报告期分 parquet |
| **OOTV** | 父码 + 子码 + 日期 | 基金持仓、指数成分 | 关联两个 InnerCode |

---

## 工作流程（5 Phase）

### Phase 1: 理解需求 + 定位表

1. 提取维度：资产类别 / 数据类型 / 频率 / 地区
2. 判定数据结构类型 (OV / OTV / OOTV)
3. **查 references/**：
   - `references/tables_stock.md` — A股相关表
   - `references/tables_fund.md` — 基金相关表
   - `references/tables_index.md` — 指数相关表
   - `references/tables_macro.md` — 宏观/利率相关表
   - `references/tables_hk_stock.md` — 港股相关表 (基本信息/行情/财务)
   - `references/tables_us_stock.md` — 美股相关表 (基本资料/行情/融资分红/公司行为)
4. 已有映射 → Phase 3；未覆盖 → Phase 2

### Phase 2: 数据字典探索

当 references/ 未覆盖目标数据时，**必须**通过数据字典枚举完整分类树定位目标表。

#### 标准探索流程（必须按此顺序，不可仅依赖本地 grep）

```bash
# Step 1: 枚举分类树 (32个一级, 数百个二级分组)
.venv/bin/python3 agent/skills/data/gild/scripts/browse_gildata.py explore

# Step 2: 根据数据需求语义匹配分类名, 钻取目标分组
.venv/bin/python3 agent/skills/data/gild/scripts/browse_gildata.py tables --group {group_id}

# Step 3: 查看表结构 (字段、类型、备注)
.venv/bin/python3 agent/skills/data/gild/scripts/browse_gildata.py columns --table-id {table_id}

# Step 4: (可选) 关键词搜索 — 优先搜索本地缓存, 未命中时会尝试在线
.venv/bin/python3 agent/skills/data/gild/scripts/browse_gildata.py search --keyword "关键词"
```

数据字典网站: https://dd.gildata.com/ — **凭据不入 git**, 首次使用需在 `config/settings.yaml` (已被 .gitignore 排除) 配置:

```yaml
data_sources:
  gild:
    dict_username: "<数据字典用户名>"
    dict_password: "<数据字典密码>"
```

模板见 `config/settings.example.yaml` 的 `data_sources.gild` 段; 也可用环境变量
`AQH__DATA_SOURCES__GILD__DICT_USERNAME` / `AQH__DATA_SOURCES__GILD__DICT_PASSWORD` 覆盖。
未配置时 `browse_gildata.py` 会直接报错并打印配置指引。

#### ⚠️ 探索注意事项

- **不要仅搜索 `complete_table_schema.json` 或 `product_8_tree.json`** — 这些只包含已导出表的 schema，非完整 JYDB 目录
- **`search --keyword` 覆盖有限** — 优先搜索本地缓存，如未命中应手动检查在线分类树
- **推荐方式**: 先 `explore` 全览分类 → 按分类 ID 钻取，而非仅关键词搜索

#### 常见数据需求 → 分类/表快速索引

| 数据需求 | 分类 ID | 分类名 | 主表 | 导出状态 |
|---------|--------|--------|------|---------|
| 主营业务构成(按地区/产品/行业) | 137 | 上市公司财务报表 | LC_MainOperIncome (361) | main_oper_income |
| 前五大客户/供应商 | 520 | 上市公司产品供销 | LC_SuppCustDetail | supp_cust |
| 大股东持股+质押 | 134 | 上市公司股东与股本 | LC_MainSHListNew | top10_shareholders |
| 股东户数 | 134 | 上市公司股东与股本 | LC_SHNumber | holder_num |
| 分析师评级统计 (90d) | — | 一致预期 | C_EX_Stock (1091) | analyst_rating |
| 分析师目标价统计 (90d) | — | 一致预期 | C_EX_TargetPrice (1081) | analyst_target_price |
| ST/退市历史 | 132 | 基本资料 | LC_SpecialTrade | st_history |
| 行业分类变动 | 133 | 行业板块 | LC_ExgIndustry | industry_class |
| 财务报表附注 | 138 | 财务报表附注 | LC_BSItemPSCN / LC_ISItemPSCN | notes_bs / notes_is |
| 管理层持股 | 147 | 公司治理 | LC_ExecutivesHoldings | exec_holdings |
| 指数估值+股息率 | 238 | 指数衍生指标 | LC_IndexDerivative (2487) | index_valuation |
| 日线估值 | 136 | 股票行情 | LC_DIndicesForValuation | valuation_1d |
| 分析师预测 | 140 | 财务衍生指标 | LC_ConsensusForecast | consensus |
| 管理层报酬 | 147 | 公司治理 | LC_RewardStat | reward_stat |
| 领导人任职 | 147 | 公司治理 | LC_LeaderPosition | leader_position |
| 基金净值 | 191 | 公募基金净值 | MF_NetValue + MF_AdjustingFactor | fund_nav |
| 基金份额变动 | 196 | 公募基金持有人及份额变动 | MF_SharesChange | fund_share |
| 基金经理变更 | 188 | 公募基金主体信息 | MF_FundManagerNew | fund_manager |
| 基金分红明细（除息日+派现金额）| 190 | 公募基金收益分配 | MF_Dividend (table_id=450) | fund_dividend |
| 个股日行情+复权 | 136 | 上市公司股票行情 | QT_DailyQuote + QT_StockAdjustFactor | stock_quote_1d |
| 股票涨跌停价 | 136 | 上市公司股票行情 | QT_PriceLimit | price_limit |
| 分红送股转增拆股 | 135 | 上市公司融资与分红 | LC_Dividend | dividend |
| 港股基本信息 | 149 | 港股基本资料 | HK_SecuMain + HK_StockArchives | hk_stock_basic |
| 港股日行情 | 155 | 港股行情 | QT_HKDailyQuote | hk_stock_quote_1d |
| 港股复权因子 | 155 | 港股行情 | HK_AdjustingFactor | hk_adj_factor |
| 港股行情指标 | 155 | 港股行情 | QT_HKDailyQuoteIndex | hk_valuation_1d |
| 港股财务指标 | 154 | 港股业绩与财务 | HK_FinancialIndex | hk_fin_index |
| 港股BS/IS/CF竖表 | 154 | 港股业绩与财务 | HK_BalanceSheet / HK_IncomeStatement / HK_CashFlowStatement | hk_bs / hk_is / hk_cf |
| 港股BS/IS/CF简表 | 154 | 港股业绩与财务 | HK_BalanceSheetGEST / HK_IncomeStatementGEST / HK_CashFlowStatementST | hk_bs_gest / hk_is_gest / hk_cf_st |
| 港股指数成分进出 | 152 | 港股指数 | HK_IndexComponent | hk_index_members |
| 港股指数成分权重 | 152 | 港股指数 | HK_IndexCPsWeight | — (未对接, SQL 已备) |
| 可转债基本信息+到期日+转股期 | 167 | 可转债信息 | Bond_ConBDBasicInfo (757) + Bond_Code (802) | bond_convert_basic (待落地) |
| 美股证券主表 (全类别) | 157 | 美股基本资料 | US_SecuMain (896) | us_stock_basic |
| 美股公司概况 | 157 | 美股基本资料 | US_CompanyInfo (895) | us_company_info |
| 美股证券标识 (币种/ADR比例) | 157 | 美股基本资料 | US_SecuMarking (2838) | us_stock_marking |
| 美股ADR比例变更 | 157 | 美股基本资料 | US_ADRRatioChange (2846) | us_stock_adr_ratio |
| 美股证券事项变更 (代码/上市状态) | 157 | 美股基本资料 | US_SecuChanges (2171) | us_stock_secu_changes |
| 美股公司事项变更 (名称/地址) | 157 | 美股基本资料 | US_CompanyChanges (2172) | us_company_changes |
| 美股代码关联 (跨市场迁移) | 157 | 美股基本资料 | US_CodeRelationship (2174) | us_stock_code_rel |
| 美股日行情 | 159 | 美股行情交易 | US_DailyQuote (903) | us_stock_quote_1d |
| 美股分红 (除息日/每股股息) | 160 | 美股融资分红 | US_Dividend (2994) | us_stock_dividend |
| 美股IPO发行与上市 | 160 | 美股融资分红 | US_IPOIssue (2839) | us_stock_ipo |
| 美股资本事件 (拆并股/送红股) | 4065 | 美股公司行为 | US_CapEvents (2995) | us_stock_cap_events |

**沉淀知识**: 发现新表后，更新对应的 `references/tables_*.md` 和上方快速索引。

### Phase 3: 数据搬运（一键导出 + 邮件传输 + 本地导入）

聚源在封闭网络中，数据通过邮件附件搬运（≤50MB/封）。

#### 脚本架构

```
agent/skills/data/gild/scripts/
├── browse_gildata.py          数据字典探索 (本地执行)
├── gild_export.py        ★    远端导出脚本 (自包含, cp 到 Oracle 环境执行)
├── gild_export_config.example.json  Oracle 凭据模板 (实配 gild_export_config.json 不入 git)
├── gild_import.py              本地导入: 拼接分片→解压→校验→归档
├── gild_merge_incr.py          增量合并 (incr.parquet → 年度 parquet)
├── merge_adj_factor.py        adj_factor 特殊合并工具 (本地执行)
└── validate_import.py         导入验证 (本地执行)
```

**关键原则**: `gild_export.py` 是自包含单文件，**仅 SQL/STIB/打包逻辑修改在这里发生**。用户将此文件 cp 到聚源数据库可达的环境执行，产出 tar.gz 分片后邮件搬回。**每次更新 gild_export.py 后必须将最新版本同步到远端环境**，否则新加的 STIB SQL 或修复不会生效。在 AQH 本机可以跑 `--list / --dry-run` 看清单（无 oracledb 也能跑，因已做条件 import）。

**新增数据集要求**（必须同时完成以下两步）:
1. 在 `agent/skills/data/gild/scripts/gild_export.py` 的 DATASETS 字典中注册新条目（含 `stib_sql_fn` 或修改 WHERE）
2. 在 `references/tables_*.md` 中更新对应表的 STIB 对应关系说明

**导出（远程 Oracle 环境）**:
```bash
# 在远端环境 (Oracle 可达, 已安装 oracledb / sqlalchemy / pandas / pyarrow):
cp <AQH>/agent/skills/data/gild/scripts/gild_export.py ~/gild_workspace/
cd ~/gild_workspace/

# 首次: 配置 Oracle 凭据 (脚本内不再硬编码; --list/--dry-run 不需要凭据)
cp <AQH>/agent/skills/data/gild/scripts/gild_export_config.example.json ./gild_export_config.json
vi gild_export_config.json && chmod 600 gild_export_config.json   # 填 user/password/host/service_name
# 或走环境变量: export GILD_ORACLE_USER=... GILD_ORACLE_PASSWORD=... GILD_ORACLE_HOST=... GILD_ORACLE_SERVICE_NAME=...
# 或单次指定:   python3 gild_export.py --conn-str 'oracle+oracledb://...' --only bs

python3 gild_export.py --list                                     # 查看所有数据集
python3 gild_export.py --only bs is cf valuation_1d stock_quote_1d  # 全量指定集合
python3 gild_export.py --only stock_quote_1d --year-start 2026    # 指定年份
python3 gild_export.py -i 30 --only stock_quote_1d valuation_1d   # 增量最近30天
python3 gild_export.py --dry-run --only bs                        # 仅打印 SQL
# 输出: ./gild_packages/ 下的 ≤48MB 分片文件（含主板+STIB合并数据）
```

**本地清单预览** (远端执行前先在 AQH 本机检查):
```bash
.venv/bin/python3 agent/skills/data/gild/scripts/gild_export.py --list
```

### ★ 汇报约定: 引导用户复制脚本到远端

任何会触发远端导出的工作流, 在汇报时**必须**给出一键复制脚本到 macOS 剪贴板的命令, 便于用户 Cmd+V 粘到目标位置 (Finder / 邮件附件 / SCP 目标):

```bash
# gild_export.py 文件本身 → macOS 剪贴板 (粘出文件而非文本)
osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Users/panyue/Projects/AlchemistQuantHub/agent/skills/data/gild/scripts/gild_export.py")'
```

**汇报模板** (agent 决定需要远端 export 时按此输出):

```
需要在远端聚源 Oracle 服务器执行导出。请按以下步骤:

1. 复制脚本文件到剪贴板:
   <osascript 命令上面那行>

2. 切到 Finder / U盘 / 邮件附件框, Cmd+V 粘出 gild_export.py (177KB, 含 STIB 合并)

2b. 远端首次运行前配好 Oracle 凭据 (脚本已不含明文凭据):
   同目录放 gild_export_config.json (模板 gild_export_config.example.json),
   或 export GILD_ORACLE_USER / GILD_ORACLE_PASSWORD / GILD_ORACLE_HOST / GILD_ORACLE_SERVICE_NAME

3. 在远端环境跑:
   python3 gild_export.py -i 30 --only <数据集列表>
   (财报已按 InfoPublDate 真增量, 含跨年披露)

4. 收件后告诉我接收路径, 我跑本地 gild_import + gild_merge_incr
```

导出脚本自动处理:
- SQLAlchemy + oracledb 连接 Oracle
- 主板 SQL + STIB SQL 同批执行，concat 后写入同一 parquet
- Oracle 查询 → parquet (zstd 压缩) → tar.gz → 按 48MB 分片
- 大表自动降级拆分: 年→半年→行分块（STIB 量小，不分块直接 concat）
- 异常捕获: 单数据集失败不阻断其余导出；STIB 查询失败降级为仅主板数据
- 输出 manifest.json: MD5 校验 + 行数统计

**传输**: 将 `gild_packages/` 下的文件逐个邮件发送。

**导入（本地）**:
```bash
# 全量导入（直接覆盖对应年度 parquet）
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py /path/to/received/
# 自动: 拼接分片 → 解压 → MD5 校验 → 归档到 .data/raw/gild/

# 增量导入（先解包，再合并 incr.parquet 到年度文件）
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py /path/to/received/ --dest /tmp/gild_incr
.venv/bin/python3 agent/skills/data/gild/scripts/gild_merge_incr.py /tmp/gild_incr
```

**SQL 模板通用规则**（定义在 `gild_datasets.py` 中）:
```sql
-- 1. 必须 JOIN SecuMain 获取可读代码（除宏观/收益率表外）
-- 2. 双 JOIN 场景: 基金持仓(基金+股票)、指数成分(指数+股票) 需 alias
-- 3. WHERE 过滤: SecuCategory (证券类别) + SecuMarket (市场)
-- 4. 常量字段: IfMerged 等用 WHERE 筛选；EnterpriseType 等导出原值
-- 5. 命名: CamelCase 自动转 snake_case（与 ifind 风格一致）
```

> 详细关联依赖: `references/join_dependencies.md`

### Phase 4: 验证导入数据

导入完成后运行验证:

```bash
.venv/bin/python3 agent/skills/data/gild/scripts/validate_import.py --all
```

验证项：
- 文件存在性 + parquet 可读性
- 列名按 `raw_registry` + parquet schema + README/FIELD_INDEX 别名解析，不在脚本中硬编码表级列名
- 主键唯一性按 `raw_registry.unique_key` 解析后的实际列检查
- 行数和日期范围合理性

### Phase 5: 收尾

1. 更新 `.data/raw/gild/FIELD_INDEX.md`
2. 更新 `data/pipeline/CATALOG.md`
3. 更新 `data/pipeline/registry.yaml`

---

## 知识体系

```
agent/skills/data/gild/references/
├── data_dictionary_overview.md    # 聚源数据库总览（编码体系、分类、常量表）
├── join_dependencies.md           # 全表关联依赖汇总（remark 字段系统提取）
├── tables_stock.md                # A股: 基本信息 + 财务报表 + 附注
├── tables_fund.md                 # 基金: 基本信息 + 重仓持仓
├── tables_index.md                # 指数: 基本信息 + 成分进出 + 权重
├── tables_macro.md                # 宏观: CPI/PPI + 债券收益率
├── tables_hk_stock.md             # 港股: 基本信息 + 行情 + 财务报表
├── tables_us_stock.md             # 美股: 基本资料 + 行情 + 融资分红 + 公司行为 (含复权自建指引)
├── naming_conventions.md          # gild 命名约定（复用 ifind 规范）
└── _raw/                          # 获取原始数据（JSON，gitignore）
```

---

## 已对接数据集

> 缓存路径遵循命名约定 `.data/raw/gild/{数据集名}/`，详见 `references/naming_conventions.md`。当前状态和完整配置见 `data/pipeline/registry.yaml`。
>
> **STIB 列说明**: ✅ = gild_export.py 已含 STIB SQL（新导出自动含科创板）；⚠️ = 历史缓存可能仍缺 2026 年 STIB 数据，需重新导出；— = 非 A 股数据集或无 STIB 对应。

| 数据集 | 聚源表 | STIB | gild_export.py key |
|--------|--------|------|--------------------|
| cn_eq_stock_basicinfo | SecuMain + LC_StockArchives | — | basicinfo |
| cn_fund_basicinfo | SecuMain + MF_FundArchives | — | fund_basicinfo |
| cn_eq_index_basicinfo | SecuMain + LC_IndexBasicInfo | — | index_basicinfo |
| cn_eq_stock_fininfo/bs | LC_BalanceSheetAll | ✅ LC_STIBBalanceSheet | bs |
| cn_eq_stock_fininfo/is | LC_IncomeStatementAll | ✅ LC_STIBIncomeState | is |
| cn_eq_stock_fininfo/cf | LC_CashFlowStatementAll | ✅ LC_STIBCashFlowState | cf |
| cn_eq_stock_fininfo/fin_derived | LC_FinancialIndex (财务衍生) | ✅ LC_STIBFinancialIndex | fin_derived |
| cn_eq_stock_fininfo_notes | LC_BalanceSheetPSCN / LC_IncomeStatementPSCN | — | notes_bs / notes_is |
| cn_fund_portfolio | MF_KeyStockPortfolio | — | fund_portfolio |
| cn_eq_index_members | LC_IndexComponent | — | index_members |
| cn_eq_index_weight | LC_IndexComponentsWeight | — | index_weight |
| cn_eq_index_valuation | LC_IndexDerivative | — | index_valuation |
| cn_macro_price | ED_ConsumerPriceIndex / ED_ProducerPIForMP | — | macro_price |
| cn_fi_rate | Bond_SAPYieldCurve | — | fi_rate |
| cn_fund_nav | MF_NetValue + MF_AdjustingFactor | — | fund_nav |
| cn_fund_share | MF_SharesChange | — | fund_share |
| cn_fund_manager | MF_FundManagerNew | — | fund_manager |
| cn_eq_stock_quote_1d | QT_DailyQuote | ✅ LC_STIBDailyQuote | stock_quote_1d |
| cn_eq_stock_adj_factor | QT_StockAdjustFactor | ✅ LC_STIBAdjustingFactor (快照) | stock_adj_factor |
| cn_eq_stock_price_limit | QT_PriceLimit | ✅ LC_STIBPriceLimit | price_limit |
| cn_eq_stock_dividinfo | LC_Dividend | ✅ LC_STIBDividend (快照) | dividend |
| cn_eq_stock_valuation_1d | LC_DIndicesForValuation | ✅ LC_STIBDIndiForValue | valuation_1d |
| cn_eq_stock_holdnum | LC_SHNumber (按 EndDate 年分区) | ✅ LC_STIBSHNumber | holder_num |
| cn_eq_stock_top10holders | LC_MainSHListNew | ✅ LC_STIBMainSHList | top10_shareholders |
| cn_eq_stock_express | LC_FSPerformedLetters (业绩快报) | ✅ LC_STIBPerformLetters | express |
| cn_eq_stock_forecast | LC_PerformanceForecast (业绩预告) | ✅ LC_STIBPerformForecast | forecast |
| cn_eq_stock_analyst_rating | C_EX_Stock (90d 评级统计, Type B) | ✅ 同表含科创板 | analyst_rating |
| cn_eq_stock_analyst_target_price | C_EX_TargetPrice (90d 目标价, Type B) | ✅ 同表含科创板 | analyst_target_price |
| hk_eq_stock_basicinfo | HK_SecuMain + HK_StockArchives | — | hk_stock_basic |
| hk_eq_stock_quote_1d | QT_HKDailyQuote | — | hk_stock_quote_1d |
| hk_eq_stock_adj_factor | HK_AdjustingFactor | — | hk_adj_factor |
| hk_eq_stock_valuation_1d | QT_HKDailyQuoteIndex | — | hk_valuation_1d |
| hk_eq_stock_fininfo/fin_index | HK_FinancialIndex | — | hk_fin_index |
| hk_eq_stock_fininfo/bs | HK_BalanceSheet (竖表) | — | hk_bs |
| hk_eq_stock_fininfo/is | HK_IncomeStatement (竖表) | — | hk_is |
| hk_eq_stock_fininfo/cf | HK_CashFlowStatement (竖表) | — | hk_cf |
| hk_eq_stock_fininfo/bs_gest | HK_BalanceSheetGEST (简表) | — | hk_bs_gest |
| hk_eq_stock_fininfo/is_gest | HK_IncomeStatementGEST (简表) | — | hk_is_gest |
| hk_eq_stock_fininfo/cf_st | HK_CashFlowStatementST (简表) | — | hk_cf_st |
| hk_eq_index_members | HK_IndexComponent | — | hk_index_members |
| us_eq_stock_basicinfo | US_SecuMain (全证券类别) | — | us_stock_basic |
| us_eq_company_info | US_CompanyInfo | — | us_company_info |
| us_eq_stock_marking | US_SecuMarking | — | us_stock_marking |
| us_eq_stock_adr_ratio | US_ADRRatioChange | — | us_stock_adr_ratio |
| us_eq_stock_secu_changes | US_SecuChanges | — | us_stock_secu_changes |
| us_eq_company_changes | US_CompanyChanges | — | us_company_changes |
| us_eq_stock_code_rel | US_CodeRelationship | — | us_stock_code_rel |
| us_eq_stock_quote_1d | US_DailyQuote (全证券类别) | — | us_stock_quote_1d |
| us_eq_stock_dividend | US_Dividend | — | us_stock_dividend |
| us_eq_stock_ipo | US_IPOIssue | — | us_stock_ipo |
| us_eq_stock_cap_events | US_CapEvents | — | us_stock_cap_events |
| cn_bond_convert (**待落地**) | Bond_ConBDBasicInfo (757) + Bond_Code (802) | — | — |
| cn_eq_stock_main_oper_income | LC_MainOperIncome (361) 主营业务构成 | — (无 STIB 对应表) | main_oper_income |

---

## ASK 触发点

| 场景 | 操作 |
|------|------|
| references/ 未覆盖目标表 | AskUserQuestion 确认是否需要探索数据字典 |
| 数据结构/存储路径未确认 | 展示建议 + 请求确认 |
| SQL 生成完成 | 展示 SQL + 存储指令，请用户执行搬运 |
| 导入验证发现异常 | 展示问题 + 修复建议 |
| 新增 A 股数据集时无 STIB 对应表 | 说明 STIB 空缺原因（永久缺失 vs 未对接）+ 确认处理策略 |
| 增量合并后发现重复行 | 展示重复主键 + 建议全量重导该年度 |
| 历史数据中 688/689 行数为 0 (时间>2019-07) | 提示缓存为旧版导出（无 STIB），给出重新导出命令 |
