---
name: ifind
description: 同花顺 iFinD 数据运维工具。禁止猜测指标名，必须通过探索脚本或 references/ 发现。触发词：/auto-data:ifind
argument-hint: [数据需求描述]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on: ["iFinD 浏览器已登录 (BFF API 需要 session cookie)", "iFinD API token 已配置 (config/settings.yaml: ifind.token)"]
produces:
  - ".data/raw/ifind/<dataset>/ (parquet, snappy)"
  - ".data/raw/ifind/FIELD_INDEX.md (扫描派生)"
  - "data/pipeline/sources/ifind/<source_name>/ (config.yaml + fetcher/recognizer/structurer/storage/pipeline/cli)"
  - "data/pipeline/CATALOG.md (条目更新)"
---

# /auto-data:ifind — 同花顺 iFinD 数据运维

## ⚠ 字段查询硬约束

**通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束"**: 字段判断前必扫 `.data/raw/ifind/FIELD_INDEX.md` 或等价指标树, 不允许只读单表 README 外推. ifind 特例: 指标名禁止猜测, 必须通过探索脚本或 `references/` 发现 (本 skill 核心理念).

## 核心理念

**知识飞轮 + 指标树探索，禁止猜测。**

```
用户需求 → 查 references/ → [已有] → 直接构建 pipeline
                           → [未知] → 指标树探索脚本 → 试取验证 → 构建 pipeline
                                                        ↓
                                              沉淀到 references/
```

---

## ⛔ 禁止猜测指标名

**绝对禁止**通过猜测命名模式（如 `ths_xxx_stock`、`ths_index_yyy_index`）来寻找指标。

iFinD 指标命名不规则（如 `ths_tzlxsjfl_fund`、`ths_publish_org_index`），猜测会：
- 大量 -4210 错误浪费时间和请求
- 遗漏可用指标
- 无法发现参数定义（paramList）

**唯一合法的指标发现路径**:
1. 查 `references/indicators_*.md` → 已有映射直接用
2. 缺失 → 股票/基金/指数等：运行 `explore_indicators.py` 脚本递归获取指标树
3. 缺失 → **EDB 宏观指标**：运行 `search_edb.py` 关键词搜索（树 API 限速时唯一可用路径）
4. 脚本需要 Chrome 已登录 → AskUserQuestion 请用户启动

```bash
# 启动 Chrome (用户操作)
.venv/bin/python3 agent/skills/data/ifind/scripts/browse_ifind.py launch-chrome

# 探索 EDB 指标 (关键词搜索，推荐)
.venv/bin/python3 agent/skills/data/ifind/scripts/search_edb.py CPI
.venv/bin/python3 agent/skills/data/ifind/scripts/search_edb.py 社会融资 --module 中国宏观

# 探索非 EDB 指标树 (agent 操作)
.venv/bin/python3 agent/skills/data/ifind/scripts/explore_indicators.py --type stk --depth 3
.venv/bin/python3 agent/skills/data/ifind/scripts/explore_indicators.py --type index --seq 660325 --depth 5 --output index_tree.json
```

根节点 seq: stk=599 fund=627107 index=660325 bond=646491 future=657455 option=661628 hk=655302

---

## 数据结构类型 — 首要判断（Phase 1 强制输出）

构建 pipeline 前**必须**先识别目标数据的结构类型。**结构类型决定 API 选择**，判断错误会导致返回空数据或格式不对。

| 结构 | 主键 | 判断依据 | iFinD 接口 | 路径 |
|------|------|---------|-----------|------|
| **OV** | 代码 → 值 | 数据不随时间变化（或只取最新快照） | **THS_BD** | A |
| **OTV** | 代码 + 日期 → 值 | 数据按日期连续变化 | **THS_HQ** (行情) / **THS_DS** (非行情) | B |
| **OOTV** | 父码 + 子码 + 日期 → 值 | 一个父实体包含多个子实体的时序数据 | THS_DS + indiparams / data_pool | C/D |

### ⚠️ 常见误判

| 数据 | ❌ 错误判断 | ✅ 正确判断 | 原因 |
|------|-----------|-----------|------|
| **财务报表** (利润表/资产负债表) | OV → THS_BD | **OTV → THS_DS** | 每个报告期有不同值，是时序数据 |
| **估值指标** (PE/PB) | OV → THS_BD | **OTV → THS_DS** | 每个交易日有不同值 |
| **行业分类** (申万/中信) | OTV → THS_DS | **OV → THS_BD** | 虽然会变但通常取最新快照 |
| **基金持仓明细** | OTV → THS_DS | **OOTV → THS_DS + 排名调参** | 每只基金持有多只股票 |
| **指数/板块成份** | OOTV → THS_DS | **OOTV → data_pool** | 走专题报表进出记录 |

**判断规则**: 问自己 "同一个代码，不同日期的值是否不同？" → 是=OTV/OOTV → 不用 THS_BD

---

## 工作流程（8 Phase）

### Phase 1: 理解需求 + 结构类型判定

1. 提取维度：资产类别 / 数据类型 / 频率 / 地区。意图不明确 → AskUserQuestion。
2. **强制输出**: 判定数据结构类型 (OV / OTV / OOTV)，参照上方"常见误判"表。
3. 由结构类型确定目标 API（THS_BD / THS_DS / THS_HQ / data_pool），**后续步骤不得更换 API**。

### Phase 2: 知识检索

1. Read `references/` 下经验文档 → 已覆盖则跳过浏览器探索，直接 Phase 4
2. Read `references/ths_api_catalog.md` → 有接口但缺细节 → Phase 3
3. Read `data/pipeline/CATALOG.md` → 已有 pipeline → 告知用户，建议增量更新

### Phase 3: 指标探索

**前置必读**: [terminal_navigation.md](references/terminal_navigation.md) — 终端页面所有功能的后端 API 映射。理解以下对应关系后再开始探索：

| 你需要的信息 | 后端 API | 输入 | 输出 |
|------------|---------|------|------|
| 有哪些资产类型 | `get_api_function_tree` | — | func→type 列表 |
| 有哪些指标（含字段名+参数） | `index_tree/list_by_seq` | type + seq | 指标树（递归） |
| **EDB 宏观指标搜索** ⭐ | `search/associate` | keyword | top-10 指标列表 |
| 有哪些标的分类 | `block_from_config` | func + type | 板块树 |
| 某分类下有哪些标的 | `data_pool p03291` | blockname | 代码列表 |

> 以上 BFF API 均在 `quantapi.10jqka.com.cn`，需要浏览器 session cookie（不是 ThsClient 的 API token）。

**指标发现的唯一路径**: references/ 查找 → 缺失则运行探索脚本 → 沉淀结果

#### 步骤 1: 查 references/

检查 `agent/skills/data/ifind/references/indicators_{asset}_{data_type}.md` 是否已有所需指标映射。
**已有** → 跳过探索，直接 Phase 4。

#### 步骤 2a: EDB 宏观指标 — 关键词搜索（树 API 限速时）

> **当前状态**: `get_zb_node` 树 API 被限速（429），EDB 指标发现必须使用此关键词搜索路径。

```bash
# 需要 Chrome 已登录 (BFF API 需要浏览器 session cookie)
# 如未启动 → AskUserQuestion 请用户执行:
#   .venv/bin/python3 agent/skills/data/ifind/scripts/browse_ifind.py launch-chrome

# EDB 关键词搜索 (agent 可直接运行)
.venv/bin/python3 agent/skills/data/ifind/scripts/search_edb.py <关键词>
.venv/bin/python3 agent/skills/data/ifind/scripts/search_edb.py <关键词> --module 中国宏观
.venv/bin/python3 agent/skills/data/ifind/scripts/search_edb.py <关键词> --json
```

返回结果直接包含 `displayid`（如 `M002826730`），可直接用于 `edb_service` API 拉取数据。
每次最多返回 10 条，不支持分页，换更精确的关键词可得到不同结果。

**找到指标后，必须按前缀归入正确的根分类:**

| 前缀 | 根分类 | config.yaml 组名 |
|------|--------|-----------------|
| M | 中国宏观 | china_macro |
| L | 利率走势 | interest_rate |
| G | 全球宏观 | global_macro |
| S | 行业经济 | industry_economy |
| W | 世界经济 | world_economy |
| Q | 区域宏观 | regional_macro |

**禁止创建自定义组名。** 所有指标必须添加到对应前缀的根分类组中，并加 `tags: [策略名]` 追踪来源。

#### 步骤 2a-bis: EDB 指标定位（验证分类 + 树路径）

```bash
# 验证指标所属根分类
.venv/bin/python3 agent/skills/data/ifind/scripts/locate_edb.py M002826730

# 含完整树路径 (额外 API 调用, 注意限流)
.venv/bin/python3 agent/skills/data/ifind/scripts/locate_edb.py --with-path M002826730

# 验证 config.yaml 中所有指标分类正确
.venv/bin/python3 agent/skills/data/ifind/scripts/locate_edb.py --from-config
```

locate 工具用 search API 的 `module` 字段确认根分类，可选用 `parent_id` + `get_zb_node` 获取树路径。

#### 步骤 2b: 非 EDB 指标 — 运行指标树探索脚本

```bash
# 需要 Chrome 已登录 (BFF API 需要浏览器 session cookie)
# 如未启动 → AskUserQuestion 请用户执行:
#   .venv/bin/python3 agent/skills/data/ifind/scripts/browse_ifind.py launch-chrome

# 探索指标树 (agent 可直接运行)
.venv/bin/python3 agent/skills/data/ifind/scripts/explore_indicators.py \
    --type {type} --seq {root_seq} --depth 4 --output {output.json}
```

脚本通过 Chrome CDP 调用 `index_tree/list_by_seq` BFF API，递归获取完整指标树。
叶子节点包含: `idxEnName` (API 字段名) + `paramList` (完整参数定义)。

**paramList 解读**: 详见 `terminal_navigation.md` §4 — `pId` 对应 indiparams 位置，`enumeration[].oldValue` 是传给 API 的实际值（不是 `value`）。

#### 步骤 3: 获取标的范围

用 `data_pool p03291` + `blockname` 获取标的代码列表。
blockname 通过 `block_from_config?func={func}&type={type}` 发现（同样需要 Chrome），或从已有 references/pipeline 中查找。

#### 步骤 4: 微批量试取验证

用探索发现的字段名 + 参数构造 API 请求，取 5 条验证返回数据正确。

> **⛔ 再次强调**: 禁止跳过步骤 1-2 直接猜测指标名。宁可 AskUserQuestion 请用户启动 Chrome，也不可猜测。

---

#### 路径 A: 截面数据 (THS_BD, OV 结构)

**适用**: 基本信息、分类信息等快照数据。
**不适用**: 财务报表、估值、行情等时序数据 → 走路径 B。

1. **标的范围**: `data_pool` p03291 + `blockname` 获取代码列表
2. **选择指标**: 从 explore_indicators.py 输出或 references/ 中选择（通常 10-20 个）
3. **构建请求**: `indipara` 数组格式，每个指标独立配置 `indiparams` 参数
4. **试取验证**: 取 5 条记录验证返回值

> THS_BD **必须**用 `client.ths_bd(codes, indipara_list)` 包装方法；
> `indicators` 字符串格式（-4210 错误）和 `client._post()` 直调均不推荐。

```python
resp = client.ths_bd(
    codes="600519.SH,000858.SZ",
    indipara=[
        {"indicator": "ths_name_stock",        "indiparams": []},
        {"indicator": "ths_listed_date_stock", "indiparams": ["2025-04-16"]},
    ],
)
```

#### 路径 B: 普通时序数据 (THS_HQ / THS_DS, OTV 结构)

**适用**: 行情 → THS_HQ（`indicators` 字符串格式），估值/财务/资金流等 → THS_DS（`indipara` 数组格式）。

1. **指标发现**: 同路径 A（explore_indicators.py 或 references/）
2. **额外参数**: 日期范围（startdate/enddate）、复权方式（CPS）、缺失值填充（Fill）、时间周期（Interval）
3. **THS_DS 用 `client.ths_ds(codes, indipara_list, startdate, enddate)`**，日期参数位留空 `""`
4. `startdate=enddate` 单日期技巧: 每只股票返回恰好 1 行, 精确控制 dataVol
5. `functionpara: {"Fill": "Blank"}` 空值不填充

```python
# THS_DS 估值时序
resp = client.ths_ds(
    codes="600519.SH,000858.SZ",
    indipara=[{"indicator": "ths_pe_ttm_stock", "indiparams": []}],
    startdate="2024-01-01",
    enddate="2024-12-31",
    functionpara={"Fill": "Blank"},
)

# THS_HQ 行情（indicators 字符串格式 —— 此接口特例）
resp = client.ths_hq(
    codes="600519.SH,000858.SZ",
    indicators="open,high,low,close,volume",
    startdate="2024-01-01",
    enddate="2024-12-31",
    functionpara={"CPS": "3", "Fill": "Blank"},
)
```

#### 路径 C: 专题报表 (data_pool, 含板块/指数 OOTV)

**适用**: 板块成份、指数成份、指数权重、进出记录。

- 导航到 `#/TopicReport/{pageKey}`（iframe 加载，browse_ifind.py 可能无法直接操作）
- 日期格式 `YYYYMMDD`（无连字符）

**板块/指数成份变动获取**:
1. 首次获取先用 p03321 查板块 ID → 选择板块进出记录(p03374)或指数进出记录(p03316)
2. 录入指数代码或板块 ID，全量起始日期默认 2000 年，不够则推到 1992 年
3. 获取完整成份变动历史

#### 路径 D: 定期公告序列 (THS_DS, OOTV 结构)

**适用**: 基金重仓、基金财务、股票财务等定期报告数据。
**不适用**: 指数权重/板块成份（走路径 C）。

> 详见 [methodology_periodic_series.md](references/methodology_periodic_series.md)

1. **选样例标的**: 基金→005741.OF，股票→600519.SH，其他→AskUserQuestion
2. **日期序列 + 披露日期**: `#/DateSeries` → 财务报表 → "中年报披露日期"+"季报披露日期"，Fill 选**空值**
3. **选业务指标**: 如 投资组合→持股明细→重仓股代码/名称/数量
4. **清洗**: 去空值，保留财报截止日（同一截止日可能有年报+季报两个披露日）
5. **调参**: 已选指标"参数"列齿轮按钮 → 调整排名值。`indiparams: ["", "{rank}"]` 第 2 元素=排名

---

#### 沉淀知识（每次探索后必须执行）

写入 `references/indicators_{asset}_{data_type}.md`，包含：指标映射、参数组合、数据格式、导航路径、踩坑记录。

**飞轮效应**: 每次探索扩充 references → 下次类似需求跳过浏览器 → 效率递增。

### Phase 4: 额度检查

```bash
.venv/bin/python3 agent/skills/data/ifind/scripts/check_quota.py
```

预估消耗 = 标的数 × 日期数 × 指标数。消耗 >10% 剩余 → AskUserQuestion 提醒，>50% → 强制确认。

**额度限制层级** (实测 2026-04):
- **月额度** (BasicDataStat): 默认 1.8M, 可申请提升至 5M+
- **周额度**: 独立于月额度，默认 5M/周，超出报 `-4301`
- **THS_DS 消耗池**: BasicDataStat (非 QuotesDataStat)
- **data_pool 也消耗 BasicDataStat**

> 错误码: `-4318` = 月额度耗尽, `-4301` = 周额度耗尽

### Phase 5: 微批量试取

**绝不跳过**。取 5 条记录验证数据正确性，展示样例给用户，AskUserQuestion 确认方案。

### Phase 6: 协商数据结构

AskUserQuestion 展示：目录名、分区方式（按年/按代码/快照）、预估空间。输出路径 `.data/raw/ifind/{dataset_dir}/`。

### Phase 7: Pipeline 设计与实现

#### 获取维度选择（fetch dimension）— 首要设计决策

OTV/OOTV 管道必须根据 O（标的）与 T（时间）的相对大小选择外层循环维度：

```
API 调用次数 = 外层维度 × ceil(内层维度 / 每批容量)
batch_size = row_limit / |indicators|    # THS_DS: 50000, THS_BD: 10000
```

| 场景 | O vs T | 策略 |
|------|--------|------|
| 日常增量（5000只 × 3天） | O >> T | **by_date**: 遍历日期，每批 N 只标的 |
| 初始化少标的（10只 × 2000天） | T >> O | **by_code**: 遍历标的，每批 M 天 |
| 初始化多标的（O ≈ T） | — | 计算两种方案调用次数，选少的 |

**示例**: 基金重仓 O=15000, T=80, indicators=50 → by_date **1,200次** vs by_code 15,000次，差 12.5 倍。

**Pipeline 必须支持**:
```bash
pipeline run --fetch-dim by_date|by_code|auto
```

> OV 快照数据无时间维度，只需按标的分批。

#### 大指标集 chunk 模式（指标数 >50 时强制）

当单层指标数超过 50 时，**必须**拆分为 chunk 逐批获取：

```
单次 API 调用 = codes × min(50, remaining_indicators) × 1 date
每个 chunk 成功后立即 merge 到 parquet (column merge)
检查点精确到 chunk 级: "{date}|{layer}_{chunk_idx}"
```

**为什么 chunk**: 单次 dataVol = codes × indicators, 5000只 × 186指标 = 930K。
拆成 50 指标/次: 5000 × 50 = 250K, 可控且中断可恢复。

**IPO 日期过滤** (OTV 历史获取): 越老的报告期越少股票在市。按 `IPO_year - 3 ≤ target_year` 过滤，
2025年约 5000 只, 2010年约 2300 只, 2000年约 1100 只, 大幅节省额度。

**Storage combine_first**: chunk 到达后用 `new_df.set_index(keys).combine_first(existing.set_index(keys))`
合并 — 同时支持列扩展 (新 chunk)、行追加 (新日期)、值覆盖 (重跑)。

#### 代码结构与规范

生成到 `data/pipeline/sources/ifind/{source_name}/`：

| 文件 | 职责 | 强制规则 |
|------|------|---------|
| `config.yaml` | 数据源配置 + fetch dimension | — |
| `pipeline.py` | 编排层 | 根据 fetch-dim 选择获取策略 |
| `cli.py` | CLI 入口 | 必须实现 `run` + `status`，暴露 `--fetch-dim` |
| `storage.py` | 写 parquet | **写前必须按主键去重** |
| `fetcher.py` | API 调用 | 使用共享 `ThsClient`，支持多种获取维度 |
| `recognizer.py` | 增量检测 | 缓存扫描 + 缺失检测 |
| `structurer.py` | 数据转换 | tables → DataFrame，统一列名 |

**通用规则**:
- 共享 Client: `from data.pipeline.clients.ths_client import create_ths_client`
- 存储: `.data/raw/ifind/` 下 parquet (snappy)
- 错误容忍: 单品种失败不终止，记录日志
- 额度感知: 批量请求前检查剩余额度

### Phase 8: 测试与收尾

1. 小范围测试 → 全量执行
2. 更新 `data/pipeline/CATALOG.md`
3. 更新 `.data/raw/ifind/FIELD_INDEX.md`
4. 为新缓存目录创建 `README.md`

---

## 知识体系

```
agent/skills/data/ifind/references/
├── ths_api_catalog.md              # API 接口总览 (7核心 + 5辅助)
├── naming_conventions.md           # 命名约定
├── terminal_navigation.md          # ⭐ BFF API 全映射: 指标树/板块树/参数定义 (Phase 3 必读)
├── indicators_stock_hq.md          # 历史行情指标 (THS_HQ)
├── indicators_stock_basicdata.md   # 股票基础数据 (THS_BD, 200+指标)
├── indicators_stock_ds.md          # 日期序列指标 (THS_DS)
├── indicators_topic_report.md      # 专题报表 (data_pool, 7报表)
├── indicators_fund_basicdata.md    # 基金基础数据 (THS_BD, 16指标, 6分类)
├── indicators_index_basicdata.md   # 指数基础数据 (THS_BD, 7指标)
├── indicators_stock_fininfo.md    # ⭐ A股财务报表 (THS_DS, 420+指标, 4公司类型×3表)
├── indicators_edb.md              # ⭐ 宏观经济数据库 (THS_EDB, displayid, 7大分类 + 搜索API)
├── methodology_periodic_series.md  # 定期公告序列方法论 (OOTV)
├── smart_stock_picking.md          # 智能选股 (自然语言→资产列表, ⚠️需验证)
└── ...                             # 持续扩充
```

**利用优先级**: references/ 已有 → 直接用 ＞ API catalog 有接口 → 快速验证 ＞ 浏览器探索 → 沉淀

---

## ASK 触发点

| 场景 | 操作 |
|------|------|
| 需要登录 / 浏览器障碍 | AskUserQuestion 请用户操作 |
| 数据结构 / 分区方案未确认 | 展示建议 + 请求确认 |
| 额度消耗 >10% 剩余 | 展示额度详情 + 确认 |
| 微批量试取结果异常 | 展示样例 + 替代方案 |
