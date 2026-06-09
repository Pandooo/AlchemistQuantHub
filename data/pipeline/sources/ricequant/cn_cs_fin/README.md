# RiceQuant cn_cs_fin Matrix Builder

本目录维护 RiceQuant `cn_cs_fin/{bs,is,cf}/ALL` 已落地 raw 字段到股票级 PIT matrix 的转换脚本。

## 输入

- raw: `.data/raw/ricequant/cn_cs_fin/{bs,is,cf}/ALL/*.parquet`
- 主键: `secu_code`, `quarter`, `info_date`
- 字段发现: 以 raw parquet 实际列为准，并先参考 `.data/raw/ricequant/cn_cs_fin/FIELD_INDEX.md`

## 输出

- matrix: `.data/matrix/ricequant_cn_eq_stock_fin_{bs,is,cf}_all_<field>.parquet`
- metadata: 同名 `.md`

## 用法

```bash
.venv/bin/python3 data/pipeline/sources/ricequant/cn_cs_fin/build_fin_statement_matrices.py --statement bs --fields notes_payable
```

脚本只做 raw-direct PIT pivot，不在 matrix 层实现 TTM、单季差分、同比或业务组合公式。
