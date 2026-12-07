---
name: dq
description: 数据质量检测工具。对本地缓存(parquet)和数据库执行通用质量检查：日历交叉检验、数据量趋势、资产/指标覆盖变化、重复检测、静默不变检测。触发词：/auto-data:dq、数据质检、质量检查。插件：auto-data
argument-hint: "[full|incremental] [--source SOURCE] [--stale]"
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
phase: align
depends-on: ["raw / matrix 数据已落地 (任一数据源 skill + matrix 完成)"]
produces: ["logs/dq_reports/dq/{mode}_{source}_{timestamp}.md"]
---

# /auto-data:dq — 数据质量检测

## 用途

对已有的本地 raw 数据缓存（parquet）和数据库表执行系统化的数据质量检查，生成可读的质检报告并持久化到 `logs/dq_reports/<type>/`。

路径口径（事实源）：
- **DQ 报告不落 `.data/`（避免污染数据源 / 被 OSS 同步），统一落项目根 `logs/dq_reports/<type>/<report_name>.md`**（`logs/` 为 gitignore 非持久化目录）。`<type>` 按报告族分组：`dq/`（full/incremental 数据质检）、`provenance/`（派生数据 SPV 溯源）。
- standard factor code/result：`.data/factor/code/<factor_code>/v{N}/` / `.data/factor/result/<factor_code>/`
- standard strategy code/result：`.data/strategy/code/<cat>/<name>/v{N}/` / `.data/strategy/result/<cat>/<name>/`
- 杂项临时 cache 才使用 `.data/cache/<user>_<module>_<name>/`；本 skill 不指向旧 raw cache 根目录。

支持两种模式：

| 模式 | 触发场景 | 执行的检查项 |
|------|---------|-------------|
| **full** (全量) | 数据初始化 / 全量更新后 | [a] 日历交叉检验 + [b] 年度数据量趋势 + [e] 重复记录 |
| **incremental** (增量) | 增量更新后 | [c] 资产数量变化 + [d] 指标数量变化 + [e] 重复记录 |

可选检查：`--stale` 开启 [f] 多日数值静默不变检测（计算量较大，默认不执行）。

---

## 检查项一览

| ID | 检查项 | 模式 | 说明 |
|----|--------|------|------|
| a | 交易日历交叉检验 | full | 市场数据 trade_date 与交易日历数据交叉比对（日历路径从 `统一状态库 raw_registry 表 (registry-import raw 接入)` 查询） |
| b | 年度数据量趋势 | full | 按年聚合记录数，正常应逐年递增，递减需咨询用户 |
| c | 资产数量口径变化 | incremental | 最近 5 期的资产数 + MOM + YOY |
| d | 指标数量口径变化 | incremental | 最近 5 期的完全非空列数 + 变化趋势 |
| e | 重复记录检测 | full + incremental | 按唯一键检查重复 |
| f | 多日数值静默不变 | 可选 (--stale) | 同一资产在 3+ 期数值完全一致 |
| **g** | **派生数据随机样本溯源 (SPV)** | 独立工具 | **针对派生管道 (fininfo_x/fininfo_wind/barra_cne6/transform): 从目标 parquet 随机抽 N 个 (asset, date, column), 根据 formula registry 独立重算, 对比 derived vs recomputed; 发现形状合规但数值错误的 transformer bug** |

### g. 派生数据随机样本溯源 (Sample Provenance Verification)

**背景**: a-f 只看"数据形状" (日历/行数/列数/重复/静默), 无法发现派生管道的计算错误。Transformer 代码若有 bug (schema 漂移、索引错位、除零、类型转换异常), 产出的派生 parquet **形状合规但数值错误**, 现有 dq 完全不可见.

**实现**: `agent/skills/data/dq/scripts/provenance_check.py` — 独立 verifier, 不走 transformer 路径, 直接从 upstream 原始 parquet 按公式重算, 与 derived 值对比.

**公式注册** (Python 函数 registry, 支持 PIT + 多上游 + 递归依赖):
```python
FORMULA_REGISTRY = {
    "gild_fininfo_is_q":        ("is", "Q",        recompute_q),        # Q(D)=MRQ(D)-MRQ(D-1Q), Q1=MRQ(3)
    "gild_fininfo_is_ttm":      ("is", "TTM",      recompute_ttm),      # TTM(D,y)=MRQ(D,y)+MRQ(12,y-1)-MRQ(D,y-1)
    "gild_fininfo_is_mrq_yoy":  ("is", "MRQ_YOY",  recompute_mrq_yoy),  # YOY=(c-p)/|p|
    "gild_fininfo_is_q_yoy":    ("is", "Q_YOY",    recompute_q_yoy),    # 递归依赖 Q
    "gild_fininfo_is_ttm_yoy":  ("is", "TTM_YOY",  recompute_ttm_yoy),
    # cf/bs 共 11 个口径
}
```

**比对逻辑**:
- 绝对误差 `|a-b| < 1e-4` 或相对误差 `|a-b|/max(|a|,|b|) < 1e-4` → PASS
- 双 NaN → PASS; NaN vs 数值 → FAIL
- 上游缺失 (PREV_MRQ_MISSING 等) → SKIP (不记 FAIL)
- Code 字段 (enterprisetype/finrepformat 等枚举) 默认跳过 — 不参与数值衍生

**用法**:
```bash
# 单 dataset (快速验证)
.venv/bin/python3 agent/skills/data/dq/scripts/provenance_check.py \
    --dataset gild_fininfo_is_ttm --year 2024 -n 10

# 批量跑 fininfo_x 全部 11 个 + 落报告
.venv/bin/python3 agent/skills/data/dq/scripts/provenance_check.py \
    --all-fininfo-x --year 2024 -n 10 --save-report
```

**报告产出**: `logs/dq_reports/provenance/provenance_{dataset}_{year}_{ts}.md`

**扩展新派生管道**: 在 `FORMULA_REGISTRY` 加条目 + 实现 `recompute_fn(stmt, secu_code, end_date, col, infopubldate)` 即可. 其他派生管道 (fininfo_wind, barra_cne6, transform) 可复用本框架.

---

## 命令格式

```
/auto-data:dq                                         → 全量模式，全源扫描
/auto-data:dq full                                    → 全量模式
/auto-data:dq incremental                             → 增量模式
/auto-data:dq full --source cn_eq_stock_mktinfo_1d    → 仅检查指定数据源
/auto-data:dq incremental --stale                     → 增量 + 静默不变检测
```

---

## 执行步骤

### Step 0: 读取数据管线目录

**必须首先执行**: Read `data/pipeline/CATALOG.md`

获取所有数据源的索引（管线路径、缓存目录、存储后端），用于确定可检查的数据源范围。

### Step 1: 确定检查模式与范围

解析用户参数：
- **mode**: full / incremental（默认 full）
- **source**: 数据源名称，省略则遍历脚本中 `SOURCE_REGISTRY` 的所有数据源
- **--stale**: 是否开启静默不变检测

**ASK**: 如果用户未指定模式且意图不明确 → 询问"本次更新是全量初始化还是增量更新？"

### Step 2: 执行检查脚本

```bash
.venv/bin/python3 agent/skills/data/dq/scripts/dq_check.py {mode} [--source {source}] [--stale]
```

脚本按模式路由执行对应检查项，输出 Markdown 报告到 stdout，同时保存到 `logs/dq_reports/dq/`。

### Step 3: 解读报告与决策

对每个检查项的状态判断：
- **PASS** — 无需操作
- **WARN** — 展示给用户，需要人工判断是否正常
- **FAIL** — 高置信度问题，建议修复

**ASK 触发条件**（见下方）

### Step 4: 后续行动建议

根据质检结论，向用户推荐行动：
- 数据缺失 → 建议执行对应数据源 skill 补拉指定日期/年份
- 重复数据 → 建议排查 recognizer 增量边界逻辑
- 静默不变 → 建议确认数据源是否正常更新
- 全部通过 → 确认数据质量合格

---

## ASK 触发点

以下场景**必须**使用 AskUserQuestion，不得自行假设：

| 场景 | 操作 |
|------|------|
| 模式无法判断 | 询问"本次更新是全量还是增量？" |
| [a] 日历检验发现系统性缺失（>5 个交易日） | 展示缺失日期列表，询问"这些日期是否应该有数据？是否需要补拉？" |
| [b] 年度数据量出现递减 | 展示年度变动表，询问"以下年份数据量递减，是否符合预期？（如退市、数据源变更）" |
| [c] 资产数量环比下降超过 1% | 展示最近 5 期数据，询问"资产数量出现明显下降，是否因为退市/停牌/数据源变更？" |
| [d] 指标数量出现减少 | 展示变为空的列名，询问"以下指标最新一期全部为空，是否数据源故障？" |
| [e] 检测到重复记录 | 展示重复统计和示例，询问"是否需要去重？" |
| [f] 静默不变的资产数量超阈值 | 展示静默资产列表，询问"这些资产数据多日未变，是否数据源异常？" |

---

## 报告存储

质检报告持久化到 `logs/dq_reports/<type>/`（`logs/` 为 gitignore 非持久化目录，不污染 `.data/` 数据源）。`<type>` 按报告族分组，文件名格式：

```
logs/dq_reports/dq/{mode}_{source}_{YYYYMMDD_HHMMSS}.md            # dq_check 全量/增量
logs/dq_reports/provenance/provenance_{dataset}_{year}_{ts}.md      # SPV 派生溯源
```

示例：
- `logs/dq_reports/dq/full_cn_eq_stock_mktinfo_1d_20260326_143000.md`
- `logs/dq_reports/dq/incremental_all_20260326_150000.md`

历史报告可通过 `ls logs/dq_reports/dq/` 查看，方便回溯对比。

---

## 新数据源接入

质检方案设计为通用框架，新数据源只需在 `统一状态库 raw_registry 表 (registry-import raw 接入)` 中添加配置即可接入全部检查：

```yaml
new_source_name:
  backend: parquet              # 或 database
  cache_dir: new_source_name    # parquet 目录名（相对于 .data/raw/）
  # table: table_name           # 数据库表名（backend=database 时）
  date_col: trade_date          # 日期列名
  asset_col: ts_code            # 资产标识列名
  unique_key: [col1, col2]      # 唯一键列名
  exchange: SSE                 # 可选：对应日历（null 则跳过日历检验）
  # nested: true                # 可选：多级目录结构
```

数据源 skill 在创建管线后会自动更新此文件。

字段解析纪律：
- DQ 脚本不得硬编码任何具体数据集的日期列、资产列或唯一键。
- 运行时先从 `raw_registry` 读取 `date_col / asset_col / unique_key`，再以 parquet schema 为实际列名事实源解析命名漂移（例如 `listeddate` ↔ `listed_date`、`secucode` ↔ `secu_code`）。
- README / FIELD_INDEX 只作为别名辅助；若 schema 与 registry 无法对齐，应产出 WARN/FAIL 元数据问题，不得在代码中写表级特例。

---

## 工具脚本

### dq_check.py

数据质量检测主脚本。

```bash
# 全量检查全部数据源
.venv/bin/python3 agent/skills/data/dq/scripts/dq_check.py full

# 增量检查指定数据源
.venv/bin/python3 agent/skills/data/dq/scripts/dq_check.py incremental --source cn_eq_stock_mktinfo_1d

# 全量 + 静默不变检测
.venv/bin/python3 agent/skills/data/dq/scripts/dq_check.py full --stale
```

---

## 实现指引

本 skill **优先调 quant_core.data.dq 模块**:

```python
from quant_core.data.dq import check, full_check, incremental_check, write_report

# 1. 全量 dq 检查
report = check("gild_cn_eq_index_quote_1d_close", mode="full",
               matrix_root=".data/matrix")

# 2. 增量 dq (基于上次 report.last_index)
report = check("gild_cn_eq_index_quote_1d_close", mode="incremental",
               matrix_root=".data/matrix",
               last_report_path="logs/dq_reports/dq/clean__2024-12-31.json")

# 3. 落地 dq 报告 (显式传 root, 落 logs/ 不落 .data/)
write_report(report, root="logs/dq_reports/dq")
```

**检查项** (M1.5a 已实现):

| 项 | 严重性 | 触发条件 |
|---|---|---|
| shape_empty | error | matrix 为空 |
| missing | error | matrix.parquet 不存在 |
| inf_present | error | 含 inf 值 |
| duplicate_index | error | index 重复 |
| md_section_missing | error | matrix .md 缺 4 节 (走 align) |
| low_coverage | warning | 覆盖率 < 50% |
| zero_columns | warning | 全零列 |
| all_nan_rows | warning | 全 NaN 行 |
| index_not_monotonic | warning | index 非单调 |
| mixed_dtypes | warning | 列 dtype 混杂 ≥ 4 种 |
| extreme_outliers | info | 列含 \|z\| > 6 异常 |

**修复策略**:
- error → 必须修 (调对应源 skill 重拉 + matrix 重转)
- warning → 视情况 (覆盖率低可能是 universe 切片正常; 全零列考虑去除)
- info → 仅参考 (异常值可能是真实极端事件)

**矩阵规则审计** (新增, 与 align 配合):
- 同源同表的 matrix 应在 dq 上相对稳定 (跨期覆盖率 ±5% 内)
- 异常告警 → trigger align.audit 联动检查 5 方一致
