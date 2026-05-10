# 聚源数据命名约定

> 复用 `skills/ifind/references/naming_conventions.md` 相同规范。
> 聚源数据统一存储在 `.data/raw/gild/` 下，与 ifind / ricequant 等数据源区分。

## 存储路径

```
.data/raw/
├── ifind/             # iFinD 数据
├── ricequant/         # 米筐 RQData 数据
└── gild/              # 聚源数据
    ├── FIELD_INDEX.md
    ├── cn_eq_stock_basicinfo/
    ├── cn_fund_basicinfo/
    ├── cn_eq_index_basicinfo/
    ├── cn_eq_stock_fininfo/
    │   ├── bs/MRQ/{year}.parquet    # 资产负债表 (时点值)
    │   ├── is/MRQ/{year}.parquet    # 利润表 (年初至今累计)
    │   └── cf/MRQ/{year}.parquet    # 现金流量表 (年初至今累计)
    ├── cn_fund_portfolio/
    ├── cn_eq_index_members/
    ├── cn_eq_index_weight/
    ├── cn_macro_price/
    └── cn_fi_rate/
```

## 命名规则

一级目录格式: `{地区}_{大类}_{具体资产}_{数据类型}_{可选周期}`

与 ifind/ricequant 保持一致，确保跨数据源可对比。

## 列名约定

聚源原始字段为驼峰式（如 CompanyCode），导出到本地缓存时统一转为小写下划线：

| 聚源原始 | 本地列名 | 说明 |
|---------|---------|------|
| SecuCode | secu_code | 证券代码 |
| SecuAbbr | secu_abbr | 证券简称 |
| SecuMarket | exchange | 转换为 SH/SZ |
| EndDate | end_date | 报告期/截止日 |
| InfoPublDate | info_pub_date | 信息发布日 |
| CompanyCode | — | 不导出（已通过 JOIN 解码） |
| InnerCode | — | 不导出（已通过 JOIN 解码） |
| XGRQ | — | 不导出（维护用字段） |
| JSID | — | 不导出（内部 ID） |
