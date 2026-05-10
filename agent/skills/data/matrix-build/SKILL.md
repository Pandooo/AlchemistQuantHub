---
name: matrix-build
description: raw → matrix 转换工具。包装 quant_core.data.adapter.raw_to_matrix, 按 5 形态 (OV/OTV/OOTV/OTTV/OTIV) 把已落地 raw 数据转换为 matrix + .md 4 节。触发词：/data matrix-build、转换矩阵、构建 matrix。插件：auto-data
argument-hint: [matrix_name 或 raw_dataset 或 form]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
depends-on: ["raw 数据已落地 (调对应源 skill 拉过)"]
produces: [".data/matrix/{matrix_name}.parquet", ".data/matrix/{matrix_name}.md"]
---

# /auto-data:matrix-build — raw → matrix 转换

## 用途

把 `.data/raw/<source>/<table>/` 已落地的原始数据按 5 种形态 (OV/OTV/OOTV/OTTV/OTIV) 转换为 `.data/matrix/<name>.parquet` + 强制 4 节 `.md` 文档。这是数据三层 (raw / matrix / cache) 的第 1 → 第 2 层桥梁。

## 工作流

```
用户意图: "把 ricequant 财报转 matrix"
         ↓
1. agent 查 data/registry.yaml 找 dataset 元数据 (date_col / asset_col / fields / partition)
2. agent 推断形态:
   - 单行快照 (无 date_col) → OV
   - 单时序 (date+asset+1 field) → OTV
   - 多 level 主键 (date+index_code+member_code) → OOTV
   - 一日多记录 (date+time+asset) → OTTV
   - 多 indicator (date+asset+多 fields, 财报场景) → OTIV
3. agent 用 ParquetPartitionLoader 加载 raw partition
4. agent 调 quant_core.data.adapter.raw_to_matrix.convert(raw_df, ...)
5. quant_core 内部:
   - form_handler.fit(raw_df, fields_spec)
   - form_handler.validate(matrix_df)
   - form_handler.write(matrix_df, name) → .parquet
   - md_generator.write() → .md 4 节强制 (含 4.1/4.2 自动 cross-link)
   - catalog_builder.upsert → CATALOG.md 同步
6. agent emit RunRecord 落地
```

## 主要调用 (agent 看完代码自己生成调用)

```python
from quant_core.data.adapter import raw_to_matrix, MatrixAdapter
from quant_core.data.raw_layer import RawCatalog, ParquetPartitionLoader

# Step 1: 查 dataset 元数据
catalog = RawCatalog()
spec = catalog.get("ricequant_financials_income")

# Step 2: 加载 raw
loader = ParquetPartitionLoader()
raw_df = loader.load_range(spec, start="2024-01-01", end="2024-12-31")

# Step 3: 转换 (OTIV 形态: 多 indicator 拆多 OTV)
paths = raw_to_matrix(
    raw_df=raw_df,
    matrix_name="ricequant_cn_eq_stock_fundamental_income_<indicator>",
    form="OTIV",
    fields_spec={
        "date_col": "report_date",
        "symbol_col": "order_book_id",
        "indicators": ["revenue", "net_profit", "gross_profit"],
    },
    md_meta={
        "matrix_source": "ricequant.financials.income (RQData)",
        "transform_desc": "OTIV: 季度披露, 拆 3 indicators 为 3 OTV 文件",
        "raw_path": ".data/raw/ricequant/financials/income/",
        "raw_fields": ["report_date", "announce_date", "revenue", "net_profit", "gross_profit"],
        "extract_snippet": "for ind in indicators: pivot(date, symbol, ind)",
        "scope": "A 股",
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
print(df.shape)
```

## 5 形态识别决策树

agent 拿到 raw 后判断形态:

```
raw_df 是否含 date_col?
├─ 否 → OV (无时序快照, 例: 股票中文名)
└─ 是 → 是否含 time/datetime 列 (一日多记录)?
        ├─ 是 → OTTV (例: 涨跌停异动, 二级 index)
        └─ 否 → 主键是 (date, asset) 还是 (date, level0, level1)?
                ├─ (date, asset) + 单 field → OTV (例: close)
                ├─ (date, asset) + 多 field → OTIV (例: 财报多指标, 拆多 OTV)
                └─ (date, level0, level1) → OOTV (例: 指数权重)
```

## 4 节 .md 强制

`raw_to_matrix.convert` 落 parquet 前会调 `MatrixMd.validate_complete()`, 任一节空 (matrix_source / transform_desc / raw_path / raw_fields / scope / frequency) → raise + 拒写。

agent 必须在 `md_meta` 字典中填全所有字段才能落地。

## 输入参数

| 参数 | 类型 | 说明 |
|---|---|---|
| raw_df | pd.DataFrame | 已加载的 raw 数据 (来自 ParquetPartitionLoader) |
| matrix_name | str | 目标 matrix 名 (符合 `<src>_<region>_<asset>_<cat>_<dt>_<ind>` 命名) |
| form | str | OV/OTV/OOTV/OTTV/OTIV |
| fields_spec | dict | 转换参数 (date_col/symbol_col/field/level0/level1/indicators) |
| md_meta | dict | .md 4 节内容 |

## 输出

- `.data/matrix/<name>.parquet` (OTIV 拆多文件)
- `.data/matrix/<name>.md` (4 节齐, 含 4.1/4.2 自动 cross-link)
- `.data/matrix/CATALOG.md` (派生, 自动 upsert)
- RunRecord 落地 `.platform/run_records/`

## 上下游

- 上游: 各源 skill (gild/ricequant/ifind/wind/mysteel/gogoal) 已拉过 raw
- 下游: matrix skill (检索/查询 matrix), factor/strategy 模块消费

## 常见错误

| 错误 | 原因 | 修复 |
|---|---|---|
| `MatrixMd 4 节不完整` | md_meta 缺字段 | 补全 matrix_source/transform_desc/raw_path/raw_fields/scope/frequency |
| `OTV index 必须单调递增` | raw 含重复日期 | unique_key 去重 (RawCatalog spec.unique_key) |
| `OOTV columns 必须 MultiIndex` | fields_spec 缺 level0/level1 | 检查 fields_spec |
| `未知 form` | form 拼错 | 五选一 OV/OTV/OOTV/OTTV/OTIV |

## 增量更新

raw 有更新时调 `MatrixUpdater.update(matrix_name, mode='incremental', form, fields_spec, incremental_callback)`:
- OTV/OTTV/OTIV 支持增量切片追加
- OV/OOTV 强制全量 rebuild

详见 `agent/skills/data/matrix/SKILL.md` 的"更新"章节。
