---
name: matrix-build
description: matrix 层唯一总入口 — 包装 quant_core.data.adapter 全套 (raw_to_matrix / matrix_query / matrix_catalog / matrix_updater + form views + PIT). 主 agent 默认直接调本 skill, 复杂盘点可选委派 auto-data-ops 做 read-only 探索. 触发词：/auto-data:matrix-build、构建/检索/提取/反查/视图 matrix。插件：auto-data
argument-hint: [操作: build | search | get | inspect | view | update]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on:
  - "raw 数据已落地 (build 操作前调对应源 skill 拉过)"
  - "quant_core.data.adapter (raw_to_matrix / matrix_query / matrix_catalog / matrix_updater)"
  - "quant_core.data.raw_layer (RawCatalog / ParquetPartitionLoader)"
  - "quant_core.data.views (OOTVView / OTTVView / OTIVView / PointInTimeView)"
produces:
  - ".data/matrix/<name>.parquet (build 操作)"
  - ".data/matrix/<name>.md (build, 4 节强制)"
  - ".data/matrix/CATALOG.md (派生, build 自动 upsert)"
---

# /auto-data:matrix-build — matrix 层总入口

> **本 skill 是 matrix 层的唯一总入口** — 之前的独立 `matrix` skill 已合并进来. agent 在 matrix 层做的所有事都从这里走, **不再让 agent 直接拼 quant_core API**.
>
> **执行模式 (P10)**: 主 agent 默认直接读本 SKILL.md + import quant_core 干活. **不强制委派 subagent**. `auto-data-ops` 仅在"上下文压力大 / 多源大批量盘点"时做 read-only 探索, **不做 build / fetch / transform**.

---

## §1 6 类操作总览

| # | 操作 | 业务场景 | 调用入口 |
|---|------|--------|---------|
| 1 | **build** ★ 主操作 | "把 ricequant 财报转 matrix" | `raw_to_matrix(raw_df=..., ...)` (直接调用, 非 `.convert`) |
| 2 | **search** | "找跟收盘价有关的 matrix" | `MatrixCatalog.suggest / search_md / get_by_field / list_by_form / list_by_source` |
| 3 | **get** | "取 HS300 2024 年的收盘价" | `MatrixAdapter.get_matrix(name, start, end, universe)` |
| 4 | **inspect** | "这个 matrix 还有别的源吗 / 看下血缘" | `MatrixCatalog.alternatives_of / inspect` |
| 5 | **view** | "OOTV/OTTV/OTIV/PIT 形态查询" | `quant_core.data.views.{OOTVView, OTTVView, OTIVView, PointInTimeView}` |
| 6 | **update** | "更新到最新交易日" | `MatrixUpdater.detect_stale + update(mode='incremental'/'rebuild')` |

---

## §2 ★ build 全量构建铁律 (P10 防重复)

> **核心条款**: build 操作时, **必须一次性把目标指标的全量时序 + 全资产向**做成 matrix. 之后再有类似数据需求**不再重复 build**, 走 `update` 增量维护.

### 2.1 为什么要全量?

- matrix 是项目级共享资产 (P3), 不同因子/策略消费**同一份**, 不应 case-by-case 切片
- 切片 build 会导致同个指标多个 matrix 文件 (按时段切 / 按资产池切), 检索/反查混乱
- 全量后切片走 `MatrixAdapter.get_matrix(start, end, universe)` 在读时切, 不在写时切

### 2.2 全量定义 (强制)

| 维度 | 全量含义 | 反模式 (禁止) |
|------|---------|--------------|
| 时序 | 数据源 raw 起始日 ~ 最新交易日 (不要切到回测区间) | "只 build 2014-2024 因为我研究这个区间" ❌ |
| 资产 | 数据源覆盖的全部资产 (A 股全市场 / 全期货合约 / 全债券) | "只 build HS300 因为我策略只用 HS300" ❌ |
| 字段 | 同一逻辑分组的全部字段 (close 走 OTV; 财报多字段走 OTIV 拆多 OTV) | "我只用 close 不 build open/high/low" ❌ |

### 2.3 例外 (经用户授权)

- **存储成本极高场景** (1m 行情 5000 股 × 14 年 ≈ 几百 GB) — AskUser 确认是否接受全量
- **数据源 quota 限制** — 分批拉时仍按"全量目标"分多次完成, 不切到回测区间

### 2.4 ★ base matrix 语义边界: 只能存 raw-derived 状态, 不隐藏业务处理

> **硬条款**: `.data/matrix/` 只能是 raw 的结构化展开或原始状态表达 (**raw-derived state**)。
> 任何会改变研究/策略语义的业务处理, 必须在消费端实时实现, 不允许藏进 matrix 构建管线。

#### 2.4.1 允许写入 matrix 的处理

这些处理只改变存储形态或保留 raw 可见状态, 不引入业务假设:

| 类型 | 规则 |
|---|---|
| 形态整理 | 只把 raw 组织成标准 matrix 形态, 不改变指标语义 |
| 标准化 | 仅做代码格式、日期类型、索引结构、字段命名等机械规范化 |
| 原始维度保留 | raw 中影响解释的维度必须显式保留在 index / columns / matrix 名 / metadata 中 |
| 原始状态还原 | 区间、成员、分类等状态型 raw 可还原为完整事件日状态, 但不得补入业务判断 |
| 机械派生键 | 只允许生成可逆或可解释的结构化键, 不允许编码业务选择 |
| 供应商字段直落 | raw 中已存在的供应商派生字段可以直落, 但名称和 md 必须说明这是供应商口径 |

#### 2.4.2 禁止写入 matrix 的隐藏处理

下列逻辑会把消费层业务假设固化进共享数据资产, 一律禁止在 matrix build 中实现:

| 禁止项 | 应放位置 |
|---|---|
| 按业务时间窗口选择、滚动、聚合、重采样 | factor / strategy / web 消费端, 或明确的 standard cache |
| 统计处理、截面处理、排序、打分、中性化 | 消费端或 runner 后处理 |
| 跨源融合、fallback、覆盖率修补 | 消费端显式分支或上层数据产品, 不写成基础 matrix |
| 把单对象信号广播到另一资产轴 | 消费端按当次需求对齐 |
| 按某个策略/因子 universe 或回测区间裁剪 | `MatrixAdapter` 读时切片 |
| 为单个研究节点定制筛选、排序、标签 | 对应 research / standard 消费代码 |

#### 2.4.3 命名与文档要求

- matrix 名必须反映 raw 维度和字段, 不得用派生结果名掩盖处理过程。
- 如果 raw 本身已经是供应商派生字段, 名称必须显式带出 raw 口径, 不能再包装成平台计算口径。
- `.md` 的 `transform_desc` / `extract_snippet` 必须能复现从 raw 到 matrix 的结构化过程; 若需要解释业务公式, 说明该逻辑不应在 matrix 中。

Good / bad practice:

| Good | Bad |
|---|---|
| 名称描述 raw 维度: `<source>_<asset>_<dataset>_by_<raw_dim>_<field>` | 名称描述消费结果: `..._<window>_<stat>_<selected_bucket>` |
| md 写清结构化转换: "选列 → 标准化 → pivot" | md 把业务公式写成 matrix transform |

发现既有 matrix 违反本条款时: 先补 raw-state matrix, 在消费侧标注迁移说明, 再删除旧派生 matrix; 消费逻辑由对应节点后续修复。

#### 2.4.4 temp_matrix 例外域

研究特征、策略公式、滚动统计、跨源融合或高成本中间产物如确需持久化, 只能落到 `.data/temp_matrix/`, 命名:

```text
temp_<owner_code>_<indicator>_<freq>
```

约束:
- temp matrix 必须由 owner 的 factor/strategy/research 管线重建, 不走 raw→matrix data pipeline。
- `MatrixAdapter.get_matrix("temp_...")` 会自动读取 `.data/temp_matrix/`; 缺失或 metadata 标 stale 时抛出带 rebuild_hint 的错误。
- `.data/matrix/` 的基础 catalog / lineage scan / DQ 不扫描 temp matrix。
- standard 入库前若 temp 产物需要长期复用, 必须迁为 standard cache 或重新论证为 `source_normalized` base matrix。

---

## §3 build 工作流

```
用户意图: "把 ricequant 财报转 matrix"
         ↓
1. agent 查 data/registry.yaml 找 dataset 元数据 (date_col / asset_col / fields / partition)
2. agent 先做语义门控:
   - 目标 matrix 是否只是 raw-derived state?
   - 是否隐藏任何业务选择、统计处理、跨源融合、资产轴广播或研究节点裁剪?
   - 若命中隐藏处理: 停止 build, 改为补 raw-state matrix, 并让消费端处理业务逻辑
3. agent 推断形态:
   - 单行快照 (无 date_col) → OV
   - 单时序 (date+asset+1 field) → OTV
   - 多 level 主键 (date+index_code+member_code) → OOTV
   - 日内高频时点 / 一日多记录 (1min/5min/异动) → OTTV (单 DatetimeIndex)
   - 多 indicator (date+asset+多 fields, 财报场景) → OTIV
4. agent 用 ParquetPartitionLoader 加载 raw 全量分区 (★ 不切回测区间)
5. agent 调 raw_to_matrix(raw_df, ...) (★ 直接调用, 不是 raw_to_matrix.convert)
6. quant_core 内部:
   - form_handler.fit(raw_df, fields_spec)
   - form_handler.validate(matrix_df)
   - form_handler.write(matrix_df, name) → .parquet
   - md_generator.write() → .md 4 节强制 (含 4.1/4.2 自动 cross-link)
   - catalog_builder.upsert → CATALOG.md 同步
7. agent emit 结果对象 落地
```

### 3.1 主调用代码 (agent 看完自己生成调用)

```python
from quant_core.data.adapter import raw_to_matrix, MatrixAdapter
from quant_core.data.raw_layer import RawCatalog, ParquetPartitionLoader

# Step 1: 查 dataset 元数据
catalog = RawCatalog()
spec = catalog.get("ricequant_financials_income")

# Step 2: 加载 raw 全量 (★ 不传 start/end, 取 raw 全部分区)
loader = ParquetPartitionLoader()
raw_df = loader.load_all(spec)  # 全量

# Step 3: 转换 (OTIV 形态: 多 indicator 拆多 OTV)
paths = raw_to_matrix(
    raw_df=raw_df,
    matrix_name="ricequant_cn_eq_stock_fundamental_income_<indicator>",
    form="OTIV",
    fields_spec={
        "date_col": "report_date",
        "symbol_col": "order_book_id",
        "indicators": ["revenue", "net_profit", "gross_profit"],  # 该 raw 全部 indicator
    },
    md_meta={
        "matrix_source": "ricequant.financials.income (RQData)",
        "transform_desc": "OTIV: 季度披露, 拆 3 indicators 为 3 OTV 文件",
        "raw_path": ".data/raw/ricequant/financials/income/",
        "raw_fields": ["report_date", "announce_date", "revenue", "net_profit", "gross_profit"],
        "extract_snippet": "for ind in indicators: pivot(date, symbol, ind)",
        "scope": "A 股全市场",  # ★ 全资产
        "frequency": "1q",
        "known_limitations": [
            "report_date 是会计期间, 防未来信息必须经 PointInTimeView 用 announce_date 切",
            "跨年补报场景: 旧 report 可能有新 announce, 需 dq 校验"
        ],
    },
    matrix_root=".data/matrix",
    user="agent",
    version="v1",
)

# Step 4: 验证落地
adapter = MatrixAdapter()
df = adapter.get_matrix("ricequant_cn_eq_stock_fundamental_income_revenue")
print(df.shape)  # (T, N) 全量
```

### 3.2 5 形态识别决策树

```
raw_df 是否含 date_col?
├─ 否 → OV (无时序快照, 例: 股票中文名)
└─ 是 → 是否含 time/datetime 列 (一日多记录)?
        ├─ 是 → OTTV (例: 1min K 线 / 涨跌停异动; 单 DatetimeIndex 合并 date+time)
        └─ 否 → 主键是 (date, asset) 还是 (date, level0, level1)?
                ├─ (date, asset) + 单 field → OTV (例: close)
                ├─ (date, asset) + 多 field → OTIV (例: 财报多指标, 拆多 OTV)
                └─ (date, level0, level1) → OOTV (例: 指数权重)
```

### 3.2.1 ★ OTV 双 index 自动推断 (隐式行为, 必读)

`raw_to_matrix()` 内部会读取 raw README.md 的 `matrix_schema` YAML header, 自动推断 `ann_date_col` / `biz_date_col`, 然后**要求 `raw_df` 必须包含这些列**。不包含 → 报 KeyError。

| 场景 | raw README 声明 | raw_df 要求 | 推荐做法 |
|------|----------------|-------------|---------|
| 财报类 (ann≠biz) | `ann_date_col: info_date, biz_date_col: quarter` | raw_df 必须含 `info_date` + `quarter` | 子集选列时包含这两列 |
| 日频行情 (ann==biz) | `ann_date_col: date, biz_date_col: date` 或未声明 | raw_df 含 `date` 即可 | 若 raw README 未声明, 在 `fields_spec` 中显式传 `"ann_date_col": "date", "biz_date_col": "date"` 跳过推断 |
| 快照 OV (无时序) | 不适用 | 无双 index | — |

> **反模式**: 只传 `[date, symbol, field]` 三列但 raw README 声明了 `announcement_date` 作为 `ann_date_col` → 内部推断找不到列 → 报错。必须先 `Read raw/README.md` 的 `matrix_schema` 块确认列名。

### 3.2.2 ★ 稀疏 OTV 事件状态: 先还原完整事件日快照

当 raw 不是"某日某 symbol 的观测值", 而是"某 symbol 从进入日到退出日处于某状态"时, 禁止直接 `pivot(start_date × symbol)` 后让消费端 `ffill`。这类数据必须先从 OTV 稀疏事件还原成 **event_state_snapshot**:

#### 3.2.2.1 ★ 血缘优先: OOTV raw 降维成 OTV 时必须复原快照

判断事件型 matrix 不能只看 matrix 当前是不是 `(date, symbol) -> value`。必须先读 raw README / FIELD_INDEX 的血缘声明:

| raw 血缘信号 | 风险 | 正确处理 |
|---|---|---|
| raw README 明确标记为 `OOTV` | matrix 可能只是把第二对象维度过滤/降维后的 OTV, 仍保留事件状态语义 | 先识别 Object1 / Object2 / Time / Value, 再决定是否生成完整事件快照 |
| raw 名称或字段含 `members` / `components` / `weights` / `constituents` / 成分 / 权重 | 多数是"对象集合状态", 不是普通观测值 | 每个事件日必须能解释为该对象集合的完整状态 |
| raw 含 `index_code` / `fund_code` / `industry standard` / `component_code` 等第二对象维度 | 单独过滤某个对象后会把 OOTV 降维为 OTV | 降维后仍按原始血缘处理, 不能按普通 OTV 处理 |
| raw 含 `in/out` / `start/end` / `enter/remove` / `effective/cancel` 区间字段 | 退出事件本身改变状态 | 事件日快照必须显式写入退出后的状态 |

硬规则:

1. `members` / `components` 类区间成员关系: 必须从稀疏事件还原为"事件日完整成员状态"。若每个 universe 单独落日频 0/1 matrix, `0` 必须是显式非成员; 若保留稀疏事件日 matrix, 则使用 `event_state_snapshot`, 其中 `NaN` 是显式不在状态中。
2. `weights` 类成分权重: 每个权重日期必须是该指数/组合的完整权重快照。未出现在该快照的成分按语义写成显式 `NaN` 或 `0`, 不允许让旧权重跨快照列级延续。
3. 行业/分类归属: raw 若是区间或事件归属, 事件日行必须包含所有 symbol 的当前归属; 已退出/无归属的 symbol 必须保留显式 `NaN`。
4. 期货会员排名、十大股东、基金持仓明细等虽然也可能是 OOTV, 但如果语义是"披露截面观测/排名"而不是"成员状态", 不能机械套成员规则; 仍需按 raw README 的 Object2 语义判断。

盘点命令:

```bash
rg -n "OOTV|members|member|components|component|weights|weight|constituent|constituents|成分|权重" .data/raw/*/FIELD_INDEX.md .data/raw/*/*/README.md
rg -n "member|component|weight|constituent|成分|权重|ffill|event_state_snapshot|SUSPECT" .data/matrix/*.md
```

典型归类:

| raw 数据 | matrix 处理 |
|---|---|
| `gild.cn_eq_index_members` | 区间成员关系; 每个 universe 单独生成日频 0/1 as-of matrix, 或生成 event_state_snapshot |
| `gild.cn_eq_stock_industry` | 区间行业归属; 生成 `event_state_snapshot`, 消费端 row-level merge-asof |
| `gild.cn_eq_index_weight` / `ricequant.cn_indx_weight` | 权重快照; 按指数先还原完整权重快照, 禁止 sparse OTV 列级 ffill |
| `ricequant.cn_indx_component` / `cn_etf_components` | 成分快照; 每个采样日视作完整集合状态, 不可把缺失成分解释为未知后 ffill |

| 识别信号 | 正确处理 | 反模式 |
|---|---|---|
| raw 含 `start/enter/infopubldate` + `end/cancel/outdate` | 每条记录视作 `[start, end)` 区间 | 只保留进入事件 |
| 退出事件本身改变状态 | 事件日行必须包含全部 symbol 当前状态 | 退出状态缺失后再列级 ffill |
| `NaN` 表示明确不在状态中 | `NaN` 必须作为显式状态保留 | 把 `NaN` 当"未知, 沿用上一值" |

标准入口:

```python
from quant_core.data.adapter import (
    build_event_state_snapshots,
    event_state_snapshots_to_otv,
    raw_to_matrix,
)

snapshots = build_event_state_snapshots(
    raw_df,
    symbol_col="secucode",
    start_col="infopubldate",
    end_col="canceldate",
    value_col="firstindustrycode",
)
long_df = event_state_snapshots_to_otv(
    snapshots,
    date_col="infopubldate",
    symbol_col="secucode",
    value_col="firstindustrycode",
)
raw_to_matrix(
    raw_df=long_df,
    form="OTV",
    fields_spec={
        "date_col": "infopubldate",
        "ann_date_col": "infopubldate",
        "biz_date_col": "infopubldate",
        "symbol_col": "secucode",
        "field": "firstindustrycode",
        "symbols": list(snapshots.columns),
    },
    md_meta={
        "frequency": "event_state_snapshot",
        "known_limitations": [
            "index 为事件发生日期, 不是日频交易日",
            "NaN 是显式不在状态中, 消费端不得列级 ffill 覆盖",
        ],
    },
)
```

消费端必须走 `MatrixAdapter.load_state_panel(..., calendar=...)` 或 `state_at(...)`。Adapter 对 `frequency: event_state_snapshot` 使用 row-level merge-asof 把完整事件快照对齐到目标日历, 不做列级填充。

### 3.3 4 节 .md 强制

`raw_to_matrix.convert` 落 parquet 前会调 `MatrixMd.validate_complete()`, 任一节空 → raise + 拒写. agent 必须填全:

| 节 | 字段 | 必填 |
|---|---|---|
| §1 source | matrix_source / raw_path / raw_fields | ✅ |
| §2 transform | transform_desc / extract_snippet | ✅ |
| §3 scope | scope / frequency | ✅ (★ scope 必须明确"全市场"或具体 universe) |
| §4 alternatives | 4.1 同字段不同源 / 4.2 同源不同 indicator (catalog_builder 自动 cross-link, agent 不手填) | ✅ (派生) |

### 3.4 已存在 matrix 的处理

build 前必须先 search 同名是否已存在:

```python
from quant_core.data.adapter import MatrixCatalog
cat = MatrixCatalog()
existing = cat.inspect("ricequant_cn_eq_stock_fundamental_income_revenue")
if existing:
    # 走 update (§7), 不重复 build
    ...
```

### 3.5 research 私有构建脚本迁移规则

本节是 auto-factor-replicate/auto-strategy-replicate 的数据缺口补齐落点。若某个因子/策略需要从 raw 派生新 matrix, 有两条合法路径:

| 路径 | 入口节点 | 产物语义 |
|---|---|---|
| **直接 data pipeline** | construct §2.1 数据可用性盘点时, 数据语义已明确 | 直接创建 `data/pipeline/sources/<group>/<dataset>/`, 并通过本 skill 转 matrix |
| **research 临时草稿 → standard 迁移** | construct/backtest 阶段需要先探索特征工程 | 临时脚本可在 `exploration/`, 但 standard 前必须迁移到 data pipeline |

若 research 阶段临时写了 `exploration/build*matrix*.py`、`build*matrices*.py` 等 raw→matrix 辅助脚本, 标准化前必须把实逻辑迁移到 `data/pipeline/sources/<group>/<dataset>/`:

| 场景 | 推荐 group | 说明 |
|---|---|---|
| 外部数据源 raw → matrix | 对应源 (`ricequant` / `gild` / `wind` / `ifind` 等) | raw 有可追溯来源和 fetch/搬运流程 |
| 内部计算 / 高成本派生 | `internal` | 例如 1min raw 压缩为日频 microstructure matrix |
| manual 冻结快照上派生 | `internal` | manual raw 本身无 fetcher, 不在 `sources/manual` 建目录; 派生计算归 internal |

迁移后:
- research 旧脚本只能保留为 wrapper, 指向 data pipeline 入口
- SPEC.md 必须记录 `data/pipeline/sources/.../*.py` provenance
- `.data/matrix/<name>.md` 的 `extract_snippet` 应指向 pipeline 入口
- factor/strategy standard 包只声明 matrix 依赖, 不携带 matrix 构建脚本

---

## §4 search — matrix 检索 (★ 数据使用流程第 1 步)

```python
from quant_core.data.adapter import MatrixCatalog
from quant_core.data.field_registry import get_data_field_spec

cat = MatrixCatalog()

# 4.1 业务语义匹配
hits = cat.suggest("收盘价 行情", limit=5)
# → [(matrix_name, score), ...]

# 4.2 .md 全文搜索
hits = cat.search_md("HS300")

# 4.3 字段反查 (走 field_registry)
matrices = cat.get_by_field("close")
# → ['gild_cn_eq_index_quote_1d_close', ...] (主选 + 替代)

# 4.4 按形态过滤
otv_names = cat.list_by_form("OTV")
ootv_names = cat.list_by_form("OOTV")

# 4.5 按数据源
gild_names = cat.list_by_source("gild")
```

---

## §5 get — matrix 提取 (★ MatrixAdapter)

```python
from quant_core.data.adapter import MatrixAdapter

adapter = MatrixAdapter()

# 5.1 全量取
df = adapter.get_matrix("gild_cn_eq_index_quote_1d_close")

# 5.2 切日期 + universe (★ 在读时切, 不在 build 时切)
df = adapter.get_matrix(
    "gild_cn_eq_index_quote_1d_close",
    start="2024-01-01", end="2024-12-31",
    universe=["000001.XSHE", "000002.XSHE", "000300.XSHG"],
)

# 5.3 字段 → matrix 自动路由 (走 field_registry primary)
spec = get_data_field_spec("close")
df = adapter.get_matrix(spec.matrix_name)

# 5.4 按主备路由 (业务源偏好)
prefer_tushare = spec.resolve(prefer_source="tushare")
df = adapter.get_matrix(prefer_tushare)
```

---

## §6 inspect — matrix 反查 (alternatives + lineage)

```python
# 6.1 看 .md 第 4 节列出的替代 matrix
alt = cat.alternatives_of("gild_cn_eq_index_quote_1d_close")
# {'4.1': [{'path': 'tushare_...', 'diff_desc': '不同源同字段'}, ...],
#  '4.2': [{'path': 'gild_..._open', 'diff_desc': '同源不同 indicator'}, ...]}

# 6.2 inspect (parquet 元数据 + .md 摘要)
info = cat.inspect("gild_cn_eq_index_quote_1d_close")
# {shape, dtypes, first_index, last_index, alternatives, ...}

# 6.3 字段全部源 (主备列表)
spec = get_data_field_spec("close")
all_sources = spec.all_matrix_names
# ('gild_..._close', 'tushare_..._close', 'wind_..._close', 'ricequant_..._close')
```

---

## §7 update — matrix 增量更新 (★ MatrixUpdater)

> 已存在 matrix 不要重新 build, 走 update.

```python
from quant_core.data.adapter import MatrixUpdater

updater = MatrixUpdater()

# 7.1 检测是否 stale (raw mtime > matrix mtime / raw 末日 > matrix 末日)
if updater.detect_stale("gild_cn_eq_index_quote_1d_close",
                         raw_paths=[".data/raw/gild/cn_eq_index_quote_1d/"]):
    # 7.2 OTV/OTTV/OTIV 增量
    rec = updater.update(
        "gild_cn_eq_index_quote_1d_close",
        mode="incremental",
        form="OTV",
        fields_spec={"date_col": "trade_date", "symbol_col": "symbol", "field": "close"},
        incremental_callback=lambda last_date: load_new_raw(last_date),
    )

# 7.3 OV/OOTV 强制 rebuild (无法增量)
rec = updater.update(
    "gild_cn_eq_basic_static_meta_stock_name",
    mode="rebuild",
    rebuild_callback=lambda: full_rebuild_logic(),
)
```

---

## §8 view — 形态视图 (隐藏 MultiIndex 复杂度)

| 形态 | View | 典型查询 |
|---|---|---|
| OOTV | `OOTVView(df).members_at(date, level0)` | 取 HS300 在某日的成分权重 |
| OTTV | `OTTVView(df).events_on(date)` 或 `df.loc[date]` | 取某日所有分钟数据 / 异动事件 |
| OTIV | `OTIVView.discover(base_name).indicator(name)` | 取 ricequant 财报 revenue 单 indicator |
| ★ PIT | `PointInTimeView(df).latest_visible(obs_date, value_col)` | 财报防未来信息 (按 announce_date 切) |

### 8.1 OOTV: 指数成分股查询

```python
from quant_core.data.views import OOTVView

df = MatrixAdapter().get_matrix("gild_cn_eq_index_static_member_weight_hs300")
v = OOTVView(df)

# 某日 HS300 成分股权重
weights = v.members_at("2024-12-31", "000300.XSHG")
# → Series {'600519.XSHG': 0.05, '000001.XSHE': 0.04, ...}
```

### 8.2 OTTV: 日内高频时点 / 一日多事件

★ 2026-05-12 起 OTTV 使用单 DatetimeIndex (合并 date+time), 不再 MultiIndex.
可直接用 pandas partial datetime indexing 取某日数据.

```python
from quant_core.data.views import OTTVView

# 1min K 线
df = MatrixAdapter().get_matrix("manual_cn_eq_stock_quote_1m_2023_close",
                                 start="2023-10-30", end="2023-10-31")
# df.index 是 DatetimeIndex (分钟级)

v = OTTVView(df)
day = v.events_on("2023-10-30")            # 当日 241 分钟全数据
snap = v.intraday_at("2023-10-30", "09:30:00")  # 9:30 时刻横截面 Series

# 也可直接用 pandas
sub = df.loc["2023-10-30"]                 # partial datetime indexing
am = df.between_time("09:30", "11:30")     # 上午段
```

### 8.3 OTIV: 多 indicator 财报

```python
from quant_core.data.views import OTIVView

# 自动发现已落 indicators
v = OTIVView.discover("ricequant_cn_eq_stock_fundamental_income")
# v.indicators = ['gross_profit', 'net_profit', 'revenue']

# 取单 indicator (返 OTV)
revenue = v.indicator("revenue", start="2024-01-01")

# 多 indicator 面板
panel = v.panel(["revenue", "net_profit"])

# 每只资产最新一期
latest = v.latest_per_asset("revenue")
```

### 8.4 ★ PIT: 财报防未来信息 (核心)

```python
from quant_core.data.views import PointInTimeView

# 财报必经 PIT 视图! 防 (report_date != announce_date) 未来信息泄漏
raw_long = pd.read_parquet(".data/raw/ricequant/financials/income/2024.parquet")
pit = PointInTimeView(raw_long,
                      asset_col="order_book_id",
                      report_date_col="report_date",
                      announce_date_col="announce_date")

# obs_date 当天可见的最新一期 net_profit
latest = pit.latest_visible("2024-05-01", "net_profit")
# A 公司可见 (announce 4-25 ≤ 5-1), B 公司不可见 (announce 5-15 > 5-1)

# 构建 PIT 面板 (每行只含可见数据)
panel = pit.panel(obs_dates=["2024-04-01", "2024-04-25", "2024-05-01"], value_col="net_profit")

# sanity check: announce ≥ report
pit.assert_no_future_leak()
```

---

## §9 主 agent vs auto-data-ops 分工 (P10)

| 角色 | 职责 | 工具范围 |
|------|-----|---------|
| **主 agent** (默认) | 读本 SKILL.md, import quant_core, **执行 build / search / get / inspect / view / update** | 全工具 (Read/Write/Edit/Bash/Agent 等) |
| **auto-data-ops subagent** (可选) | 仅 read-only 数据可用性盘点 (Task A), 返回 HIT/PARTIAL/MISS 列表 + 路由建议 | Read/Glob/Grep/Bash (无 Write/Edit) |

### 何时主 agent 默认 vs 何时委派 subagent

| 场景 | 推荐 |
|------|-----|
| build / get / update 等执行类操作 | **主 agent 直接干**, 不委派 |
| 单个字段 / 单 matrix 检索 inspect | **主 agent 直接 cat.inspect** |
| 多需求批量盘点 (20+ 字段) | **委派 auto-data-ops** 做 read-only 盘点, 拿回结果后主 agent 执行 |
| SPEC §5 数据合约预检 | **委派 auto-data-ops** 返 HIT/MISS, 主 agent 决定补哪些, 调 source skill 拉 raw + matrix-build 转 |

### auto-data-ops 调用模板 (仅盘点)

```
任务: 为 {因子/策略名} 做本地数据可用性盘点 (read-only, 不拉/不转)
SPEC §5 数据需求:
  - 需求 A: ...
  - 需求 B: ...

对每项需求按"L3 cache → L2 matrix → L1 raw"层序判断:
  HIT (含层名) / PARTIAL / MISS (含建议补齐源)

禁止: Write/Edit/Bash 拉数据/Bash 转 matrix. 仅 Read/Glob/Grep 探索.
返回: 结构化 HIT/MISS 列表, 主 agent 据此决策.
```

---

## §10 输入参数 (build 操作)

| 参数 | 类型 | 说明 |
|---|---|---|
| raw_df | pd.DataFrame | 已加载的 raw 全量数据 (来自 ParquetPartitionLoader.load_all) |
| matrix_name | str | 目标 matrix 名 (`<src>_<region>_<asset>_<cat>_<dt>_<ind>` 命名) |
| form | str | OV/OTV/OOTV/OTTV/OTIV |
| fields_spec | dict | 转换参数 (date_col/symbol_col/field/level0/level1/indicators) |
| md_meta | dict | .md 4 节内容 (必含 scope=全市场 / frequency / 等) |

---

## §11 上下游

- **上游**:
  - 6 源 skill (gild/ricequant/ifind/wind/mysteel/gogoal) 已拉过 raw
  - `data/registry.yaml` 注册了 dataset 元数据
- **下游**:
  - factor/strategy 模块通过 `MatrixAdapter.get_matrix()` 消费
  - align skill 走 5 方一致性审计
  - dq skill 走数据质量校验
  - gateway 增量任务通过 update 维护新增交易日

---

## §12 常见错误

| 错误 | 原因 | 修复 |
|---|---|---|
| matrix 隐藏业务处理 | 违反 §2.4, 把消费层逻辑固化进共享数据 | 停止 build; 先构建 raw-state matrix, 业务逻辑移到消费端 |
| `MatrixMd 4 节不完整` | md_meta 缺字段 | 补全 matrix_source/transform_desc/raw_path/raw_fields/scope/frequency |
| `OTV index 必须单调递增` | raw 含重复日期 | unique_key 去重 (RawCatalog spec.unique_key) |
| `OOTV columns 必须 MultiIndex` | fields_spec 缺 level0/level1 | 检查 fields_spec |
| `未知 form` | form 拼错 | 五选一 OV/OTV/OOTV/OTTV/OTIV |
| `matrix 已存在 (build 前应先 search)` | 重复 build | 走 update (§7), 不重复 build |
| `raw 切片 build (违反 §2 全量铁律)` | 用户/agent 切到回测区间 | rebuild 全量后再用 get 在读时切 |
| `KeyError: 'announcement_date'` (双 index 列缺失) | raw_df 子集未包含 raw README 声明的 ann/biz date 列 | Read raw README `matrix_schema` 块确认列名, 在 raw_df 子集中包含; 或在 fields_spec 显式传 `ann_date_col`/`biz_date_col` 跳过推断 (见 §3.2.1) |

---

## §13 禁忌

- ❌ **build 时切到回测区间 / universe** (违反 §2 全量铁律)
- ❌ **raw 直接读 (绕过 matrix 层)** — 任何因子/策略消费必经 MatrixAdapter
- ❌ **委派 auto-data-ops 做 build/get/update** — subagent 仅做盘点 (read-only)
- ❌ **不更新 .md 直接改 .parquet** — md_generator 与 catalog_builder 联动失效
- ❌ **跨 raw 路径 build 同一 matrix** — 一个 matrix_name 对应固定 raw_path
