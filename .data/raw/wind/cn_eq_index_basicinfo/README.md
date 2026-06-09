---
matrix_schema:
  symbol_col: wind_code
  form: OV
  field_roles:
    symbol: wind_code
---

# cn_eq_index_basicinfo — Wind 指数基本信息

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游: [[matrix/CATALOG|matrix catalog]]

## 数据来源

Wind 金融终端 Oracle 落地库，源表 `AIndexDescription`。

接入方式: `agent/skills/data/wind/scripts/wind_export.py --only index_all` 远端导出，邮件搬运后用 `wind_import.py` 导入。

## 目录结构

```
cn_eq_index_basicinfo/
├── README.md
└── all.parquet
```

## 覆盖

- 分区: snapshot
- 行数: 70,237
- 主键: `(wind_code)`

## 关键字段

`wind_code`, `s_info_code`, `s_info_name`, `s_info_compname`, `s_info_exchmarket`, `s_info_index_baseper`, `s_info_index_basept`, `s_info_listdate`, `s_info_index_weightsrule`, `s_info_publisher`, `s_info_indexstyle`, `index_intro`, `weight_type_name`, `s_info_indextype`

## 已知限制

- 这是 raw 层数据，不直接用于因子/策略；消费前应通过 matrix-build 转为 matrix。
- 指数族、基日、编制规则字段覆盖以 Wind 原表为准，使用前需读 [[raw/wind/FIELD_INDEX|字段索引]] 并抽样检查目标指数。
