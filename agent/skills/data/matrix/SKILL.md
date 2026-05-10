---
name: matrix
description: matrix 层操作总入口。指引 agent 在 .data/matrix/ 上完成检索/提取/更新/反查/形态视图等所有操作, 包装 quant_core.data.adapter 的 MatrixAdapter / MatrixCatalog / MatrixUpdater + quant_core.data.views 的 4 个形态 helper + PIT 视图。触发词：/auto-data:matrix、矩阵检索、查询matrix、反查matrix。插件：auto-data
argument-hint: [操作意图: 检索 | 提取 | 更新 | 反查 | 视图]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
depends-on: ["matrix 已落地 (调 matrix-build skill)"]
produces: [".data/cache/<user>_<module>_<name>/<indicator>.parquet (可选)"]
---

# /auto-data:matrix — matrix 层操作总入口

## 用途

agent 在 matrix 层做 6 类核心操作, 都从这个 skill 入口走 — 不再让 agent 直接拼 quant_core API:

| 操作 | 业务场景 | 调用入口 |
|---|---|---|
| 1. 检索 (suggest/search/by_field) | 用户说"找跟收盘价有关的 matrix" | MatrixCatalog.suggest / search_md / get_by_field |
| 2. 新建 (raw → matrix) | 用户说"把这个 raw 转 matrix" | 路由到 matrix-build skill |
| 3. 提取 (切片/区间/池) | 用户说"取 HS300 2024 年的收盘价" | MatrixAdapter.get_matrix(start/end/universe) |
| 4. 更新 (增量) | 用户说"更新到最新交易日" | MatrixUpdater.update(mode='incremental') |
| 5. 反查 (alternatives/lineage) | 用户说"这个 matrix 还有别的源吗" | MatrixCatalog.alternatives_of / inspect |
| 6. 修复 (md/catalog) | 用户说"修一下 matrix 的 .md 4 节" | regenerate_md_alternatives + rebuild_catalog |

## 形态视图 (隐藏 MultiIndex 复杂度)

| 形态 | View | 典型查询 |
|---|---|---|
| OOTV | `OOTVView(df).members_at(date, level0)` | 取 HS300 在某日的成分权重 |
| OTTV | `OTTVView(df).events_on(date)` | 取某日所有涨跌停事件 |
| OTIV | `OTIVView.discover(base_name).indicator(name)` | 取 ricequant 财报 revenue 单 indicator |
| ★ PIT | `PointInTimeView(df).latest_visible(obs_date, value_col)` | 财报防未来信息 (按 announce_date 切) |

## 6 类操作详细指引

### 1. 检索 (★ 数据使用流程第 1 步)

```python
from quant_core.data.adapter import MatrixCatalog
from quant_core.data.field_registry import get_data_field_spec

cat = MatrixCatalog()

# 1.1 业务语义匹配
hits = cat.suggest("收盘价 行情", limit=5)
# → [(matrix_name, score), ...]

# 1.2 .md 全文搜索
hits = cat.search_md("HS300")
# → [(matrix_name, snippet), ...]

# 1.3 字段反查 (走 field_registry)
matrices = cat.get_by_field("close")
# → ['gild_cn_eq_index_quote_1d_close', ...] (主选 + 替代)

# 1.4 按形态过滤 (.md 关键词 + matrix_name 命名约定)
otv_names = cat.list_by_form("OTV")
ootv_names = cat.list_by_form("OOTV")

# 1.5 按数据源
gild_names = cat.list_by_source("gild")
```

### 2. 新建 (路由到 matrix-build)

不在本 skill 直接做, 路由:

```
若用户意图涉及"转换 / 落地 / 新建" → 让用户调 /auto-data:matrix-build
```

### 3. 提取 (★ MatrixAdapter)

```python
from quant_core.data.adapter import MatrixAdapter

adapter = MatrixAdapter()

# 3.1 全量取
df = adapter.get_matrix("gild_cn_eq_index_quote_1d_close")

# 3.2 切日期 + universe
df = adapter.get_matrix(
    "gild_cn_eq_index_quote_1d_close",
    start="2024-01-01", end="2024-12-31",
    universe=["000001.XSHE", "000002.XSHE", "000300.XSHG"],
)

# 3.3 字段 → matrix 自动路由 (走 field_registry primary)
spec = get_data_field_spec("close")
df = adapter.get_matrix(spec.matrix_name)

# 3.4 按主备路由 (业务源偏好)
prefer_tushare = spec.resolve(prefer_source="tushare")  # → tushare_cn_eq_index_quote_1d_close
df = adapter.get_matrix(prefer_tushare)
```

### 4. 更新 (★ MatrixUpdater 增量)

```python
from quant_core.data.adapter import MatrixUpdater

updater = MatrixUpdater()

# 4.1 检测是否 stale
if updater.detect_stale("gild_cn_eq_index_quote_1d_close",
                         raw_paths=[".data/raw/gild/cn_eq_index_quote_1d/"]):
    # 4.2 OTV/OTTV/OTIV 增量
    rec = updater.update(
        "gild_cn_eq_index_quote_1d_close",
        mode="incremental",
        form="OTV",
        fields_spec={"date_col": "trade_date", "symbol_col": "symbol", "field": "close"},
        incremental_callback=lambda last_date: load_new_raw(last_date),
    )

# 4.3 OV/OOTV 强制 rebuild
rec = updater.update(
    "gild_cn_eq_basic_static_meta_stock_name",
    mode="rebuild",
    rebuild_callback=lambda: full_rebuild_logic(),
)
```

### 5. 反查 (alternatives + lineage + inspect)

```python
# 5.1 看 .md 第 4 节列出的替代 matrix
alt = cat.alternatives_of("gild_cn_eq_index_quote_1d_close")
# {'4.1': [{'path': 'tushare_...', 'diff_desc': '不同源同字段'}, ...],
#  '4.2': [{'path': 'gild_..._open', 'diff_desc': '同源不同 indicator'}, ...]}

# 5.2 inspect (parquet 元数据 + .md 摘要)
info = cat.inspect("gild_cn_eq_index_quote_1d_close")
# {shape, dtypes, first_index, last_index, alternatives, ...}

# 5.3 字段全部源 (主备列表)
spec = get_data_field_spec("close")
all_sources = spec.all_matrix_names
# ('gild_..._close', 'tushare_..._close', 'wind_..._close', 'ricequant_..._close')
```

### 6. 修复 (md + catalog)

```python
from quant_core.data.align import regenerate_md_alternatives
from quant_core.data.adapter import rebuild_catalog

# 6.1 反向回填所有 .md 第 4 节 cross-link (有新 matrix 落地后)
n = regenerate_md_alternatives(matrix_root=".data/matrix")

# 6.2 重建 CATALOG.md (派生)
catalog_path = rebuild_catalog(matrix_root=".data/matrix")

# 6.3 修单个 .md 4 节缺失 → 调 matrix-build 重生
```

## 形态视图使用 (★ 进阶)

### OOTV: 指数成分股查询

```python
from quant_core.data.views import OOTVView

df = MatrixAdapter().get_matrix("gild_cn_eq_index_static_member_weight_hs300")
v = OOTVView(df)

# 某日 HS300 成分股权重
weights = v.members_at("2024-12-31", "000300.XSHG")
# → Series {'600519.XSHG': 0.05, '000001.XSHE': 0.04, ...}
```

### OTTV: 一日多事件

```python
from quant_core.data.views import OTTVView

df = MatrixAdapter().get_matrix("tushare_cn_eq_stock_event_intraday_anomaly")
v = OTTVView(df)

# 某日所有异动事件
events = v.events_on("2024-01-15")
# 某日某时刻
intraday = v.intraday_at("2024-01-15", "09:30")
```

### OTIV: 多 indicator 财报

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

### ★ PIT: 财报防未来信息 (核心)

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

## 上下游

- 上游: matrix-build (新建) + 6 源 skill (拉 raw) + align/dq (审计 matrix)
- 下游: factor/strategy 模块, web 看板

## 与 6 大原则对齐

- P3 数据三层: 本 skill 不读 raw, 不写 matrix (只通过 quant_core 间接调) — 严格遵守 P3
- P8 算子: 形态视图 (OOTV/OTTV/OTIV/PIT) 不算算子, 是查询 helper, 不矛盾
- P9 文档驱动: 本 SKILL.md 是给 agent 读, 不再让 agent 自己拼 API

## 6 类操作端到端 demo

详见 `tests/integration/test_m1_5b_e2e.py` (M1.5b 真实数据回测脚本)。
