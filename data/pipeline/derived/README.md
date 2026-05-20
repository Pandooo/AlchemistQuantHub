# Derived Data Pipeline

派生数据管线 — 多源 raw 经二次计算后产出 matrix 层数据。

## 与 raw_to_matrix 的区别

| 维度 | raw_to_matrix | derived pipeline |
|------|--------------|-----------------|
| 输入 | 单源 raw (1:1) | 多源 raw (N:1) 或 raw + matrix |
| 计算 | 格式转换 + pivot | 非平凡计算 (回归 / 聚合 / 补全) |
| 输出 | 标准 matrix (.parquet + .md) | 同左 |
| 命名 | `<src>_<region>_<asset>_<cat>_<dt>_<ind>` | `derived_<region>_<asset>_<cat>_<dt>_<ind>` 或按主源命名 |
| 消费 | `MatrixAdapter.get_matrix()` | 同左 |

## 目录结构

```
derived/
├── README.md                              本文件
├── build_citic_l1_index_quote.py          中信一级行业指数日行情 (filter+pivot)
├── build_fund_industry_alloc.py           基金行业配置 (全持仓+行业分类聚合)
├── build_fund_quarterly_mock.py           基金季度模拟组合 (截面补全法)
└── build_fund_hf_position.py             基金高频行业仓位 (Lasso 回归)
```

## 执行方式

```bash
.venv/bin/python3 data/pipeline/derived/<script>.py
```
