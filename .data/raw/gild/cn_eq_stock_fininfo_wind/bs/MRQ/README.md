---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
---

# BS / MRQ — 资产负债表原始值 (Wind schema 视图)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo_wind/README|↑ cn_eq_stock_fininfo_wind]]

## 1. 来源 + 命名

聚源 `LC_BalanceSheetAll` (table_id=270, 239 列, 1989-12-31 至今) + `LC_STIBBalanceSheet` (科创板)
→ `data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/` 派生管线 (`mapping.yaml` v1.3-verified, BS 一致率 99.89%)
→ Wind snake_case 业务字段 + gild 原名元数据列 + `wind_code` / `report_period` 便利列。

字段命名/映射规则与完整映射表见 [[raw/gild/cn_eq_stock_fininfo_wind/README|`../../README.md`]] §3。

## 2. 口径

**MRQ** = 时点余额原始值 (balance 类), `transform = RENAME_FROM_GILD_MRQ` — 仅做字段重命名 + 元数据透传, 不做任何衍生计算。

## 3. 字段

**155 列** = 141 业务 (mapping.yaml `bs.rename`) + 14 元数据/便利列。

字段表 (`Wind 列名 | 聚源原名 | 中文名 | 类别 | 备注 | 是否导出`) 见 [[raw/gild/cn_eq_stock_fininfo_wind/README|`../../README.md`]] §3 示例 + [`mapping.yaml`](../../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/mapping.yaml) `reports.bs`。`not_available` 12 项 (银行/券商业务字段) + `wind_specific` 25 项不导出。

## 4. 主键 + PIT

`(secucode, enddate, infopubldate)` — 保留 `bulletintype` ∈ {20 正式, 10 预报, 70 修正, 30 比较, NaN 科创板} 全部 5 类。

> 🚨 **未去重**, 任何因子/信号必须按 `infopubldate <= signal_date` 过滤, 否则用到尚未披露的修正值, 引入前视偏差。

## 5. PIT 使用

```python
df = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/bs/MRQ/2024.parquet')
df_at_d = (df[df['infopubldate'] <= signal_date]
           .sort_values('infopubldate')
           .drop_duplicates(['secucode', 'enddate'], keep='last'))
```

## 6. 存储

- 路径: `.data/raw/gild/cn_eq_stock_fininfo_wind/bs/MRQ/{year}.parquet`
- 格式: Parquet (snappy), 按 `enddate` 年分区
- 年份: 1991-2026 (36 个文件), 2024 shape ≈ (23604, 155)

## 7. 限制

- 仅合并报表 (`ifmerged=1`); 母公司读 `cn_eq_stock_fininfo/bs/MRQ/`
- `EBIT` / `EBITDA` 等 wind 专有衍生不可还原 (不进字段表)
- 科创板 `bulletintype` / `accountingstandards` 为 NaN, 下游按 et=20 处理
