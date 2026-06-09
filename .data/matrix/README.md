---
matrix_schema:
  form: INDEX
  raw_structure: matrix_root
  matrix_conversion: not_direct_dataset
  conversion_note: matrix 层 README，非单个数据集。
---

# Matrix 层

> 导航: [[raw/README|← raw 数据]] · [[CATALOG|CATALOG 索引]]

`.data/matrix/` 是 raw 与 factor/strategy/web 之间的稳定基础数据协议层。所有消费端 (因子、策略、Web) 只通过 `MatrixAdapter` 读取 matrix，不直接读 raw。

## Matrix Class 分类

| class | 语义 | 来源 | 构建入口 | 准入条件 |
|---|---|---|---|---|
| `raw_direct` | raw 字段机械转宽表 | raw parquet | `MatrixBuilder.build_base_matrix()` | — |
| `raw_state` | raw 区间/事件状态的 PIT 安全表达 | raw parquet | `MatrixBuilder.build_base_matrix()` | — |
| `source_normalized` | 源内规范化或供应商/源内可审计派生 | raw parquet | `MatrixBuilder.build_base_matrix()` | `derivation` 非空 |
| `factor` | 因子预计算基础指标 | 其他 base matrix | `MatrixBuilder.build_factor_frame()` | `owner_code` + `derivation`/`transform_desc` 非空 |

前三类 (raw_direct / raw_state / source_normalized) 由 raw→matrix data pipeline 维护，上游是 `.data/raw/` 中的原始数据。

**factor 类** 是因子研究驱动的预计算指标 (如 ROE_Q / ROA_TTM / ROIC_Q)。它们的上游不是 raw，而是其他 base matrix (如财务三表 matrix)。由 factor owner 代码维护，不走 data-pipeline-update。`.md` §2 渲染为"上游 matrix 描述"而非"raw 使用描述"。

## 物理结构

```
.data/matrix/
├── README.md                  本文档
├── CATALOG.md                 派生索引 (勿手改, catalog-rebuild 重建)
├── <name>.parquet             宽表数据 (MultiIndex(ann_date, biz_date) × stock_codes)
└── <name>.md                  元数据文档 (4 节强制)
```

每个 matrix 同时有 `.parquet` 和 `.md` 两个文件，命名完全一致。`.md` 缺失时 `MatrixAdapter` 可读但审计不通过。

## .md 4 节规范

每个 matrix 的 `.md` 文件必须包含以下 4 节:

| 节 | 标题 | 内容 |
|---|---|---|
| §1 | 来源信息 | matrix_source / matrix_class / transform_desc / 初始化时间 / 版本; factor 类额外有 owner_code + rebuild_hint |
| §2 | raw 使用描述 (或 上游 matrix 描述) | raw 路径 + 字段 + 提取片段; factor 类为上游 matrix 名 + 构建脚本 |
| §3 | 使用限制 + 数据局限 | 适用范围 / 时间范围 / 复权方式 / 频率 / 已知局限 |
| §4 | 数据替代方向 | 4.1 同类型不同源 / 4.2 同源其他可替代 |

## 消费 API

```python
from quant_core.data.matrix import MatrixAdapter

adapter = MatrixAdapter()

# 读取完整 matrix
df = adapter.get_matrix("ricequant_cn_eq_stock_quote_1d_close_price")

# PIT 切片 (ann_date <= T, groupby biz_date.last)
df = adapter.get_matrix("ricequant_cn_eq_stock_profit_1d_roe_q", T="2025-06-01")
```

factor matrix 和 raw 类 matrix 的消费方式完全一致 — `MatrixAdapter.get_matrix()` 对消费端透明。

## 构建 API

```python
from quant_core.data.matrix import MatrixBuilder

builder = MatrixBuilder()

# raw 类 matrix (raw_direct / raw_state / source_normalized)
builder.build_base_matrix(matrix_df=df, matrix_name="...", md_meta={...})

# factor 类 matrix
builder.build_factor_frame(
    matrix_df=df,
    matrix_name="ricequant_cn_eq_stock_profit_1d_roe_q",
    md_meta={"matrix_source": "...", "transform_desc": "quarter(NP-NONREC)/equity", ...},
    owner_code="legacy_single_factors_daily",
    rebuild_hint=".venv/bin/python3 build_temp_matrices.py --factors ROE_Q",
    upstream_matrices=["ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company", ...],
)
```

## 当前 factor matrix

| matrix 名 | 公式 | owner_code |
|---|---|---|
| `ricequant_cn_eq_stock_profit_1d_roe_q` | quarter(NP_parent - NONREC) / equity_parent | legacy_single_factors_daily |
| `ricequant_cn_eq_stock_profit_1d_roe_ttm` | TTM(NP_DEDUCT) / roll_4q_mean(EQUITY) | legacy_single_factors_daily |
| `ricequant_cn_eq_stock_profit_1d_roa_q` | quarter(NP_parent - NONREC) / total_assets | legacy_single_factors_daily |
| `ricequant_cn_eq_stock_profit_1d_roa_ttm` | TTM(NP_parent - NONREC) / roll_4q_mean(total_assets) | legacy_single_factors_daily |
| `ricequant_cn_eq_stock_profit_1d_roic_q` | quarter(OP - TAX + FIN_EXP) / invested_capital | legacy_single_factors_daily |
| `ricequant_cn_eq_stock_profit_1d_roic_ttm` | TTM(OP - TAX + FIN_EXP) / roll_4q_mean(invested_capital) | legacy_single_factors_daily |

## 相关文档

- 构建侧工程: agent/skills/data/matrix/SKILL.md
- 治理规则: `quant_core/data/adapter/matrix_governance.py`
- .md 渲染: `quant_core/data/adapter/md_generator.py`
- temp matrix: .data/temp_matrix/CATALOG.md
