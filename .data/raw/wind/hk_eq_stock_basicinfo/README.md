---
matrix_schema:
  symbol_col: wind_code
  form: OV
  field_roles:
    symbol: wind_code
---

# hk_eq_stock_basicinfo — 港股基本信息 (Wind HKShareDescription)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]

## 数据来源

Wind 金融终端 Oracle 落地库，源表 **`HKShareDescription`**。
**接入方式**: 半自动搬运
- 远端 `scripts/wind_export.py --only hk_basicinfo` 导出
- 邮件搬运 → 本地 `skills/wind/scripts/wind_import.py` 入库 (单文件 `all.parquet`, 非年份分区)

**用途**: 港股基本信息 + **`s_info_compcode` → `wind_code` 映射字典** (JOIN key)。
港股 GSD 三表 (`hk_eq_stock_fininfo/bs|is|cf`) 主键只有 `s_info_compcode`, 取 `wind_code` 必须 JOIN 本表。

## 目录结构

```
hk_eq_stock_basicinfo/
├── README.md
└── all.parquet    # 单文件快照 (511,953 行, 含所有历史并行代码)
```

## 字段定义 (27 列)

| 字段 | 类型 | 说明 |
|------|------|------|
| `wind_code` | str | Wind 代码 (如 `00700.HK`) |
| `s_info_code` | str | 证券代码 (5 位, 如 `00700`) |
| `s_info_isincode` | str | ISIN 代码 |
| `s_info_name` | str | 证券简称 (中文) |
| `s_info_name_eng` | str | 证券英文简称 |
| `s_info_fullname` | str | 证券全称 (中文) |
| `s_info_fullname_eng` | str | 证券全称 (英文) |
| `securityclass` | str | 证券类别 |
| `securitysubclass` | str | 证券子类 |
| `securitytype` | str | 证券类型 |
| `s_info_countrycode` | str | 国家/地区代码 |
| `s_info_exchange_eng` | str | 交易所英文 (如 HKEX) |
| `s_info_exchange` | str | 交易所中文 |
| `s_info_listboard` | str | 上市板 (主板 / GEM) |
| `s_info_compcode` | str | **公司代码 (10 字符加密 ID, GSD 三表 JOIN key)** |
| `s_info_status` | str | 上市状态 (L=上市 / D=退市 / S=暂停) |
| `crncy_code` | str | 计价货币 |
| `s_info_par` | float | 每股面值 |
| `min_prc_chg_unit` | float | 最小价格变动单位 |
| `s_info_unitperlot` | int | 每手股数 |
| `s_info_listdate` | date | 上市日期 |
| `s_info_delistdate` | date | 退市日期 (未退市为 NaN) |
| `s_info_listprice` | float | 发行价 |
| `is_hksc` | int | 是否港股通标的 (1/0) |
| `istemporarysymbol` | int | 是否临时代码 (1/0) |
| `is_h` | int | 是否 H 股 (1/0) |
| `s_info_pinyin` | str | 简称拼音缩写 |

## 主键

`wind_code`

> 注意: 含 **历史并行代码** (一只股票历史上可能改过代码), 511,953 行并非 511K 只股票 (实际活跃约 3K+ 只)。
> 使用前建议按 `s_info_status='L'` 过滤活跃, 或按 `s_info_delistdate IS NULL` 过滤未退市。

## 使用示例

```python
import pandas as pd

basic = pd.read_parquet('.cache/wind/hk_eq_stock_basicinfo/all.parquet')

# s_info_compcode → wind_code 映射 (GSD JOIN 用)
code_map = basic[['s_info_compcode', 'wind_code']].drop_duplicates()

# 港股通标的
hksc = basic[basic.is_hksc == 1][['wind_code', 's_info_name']]

# H 股列表
h_share = basic[basic.is_h == 1]
```

## 已知限制

- 单文件非分区, 全量快照 (每次搬运完全覆盖, 无增量)
- 含大量历史/临时代码 (暗盘/权证/衍生品), 使用前按 `securityclass` + `s_info_status` 过滤
- `s_info_compcode` 是 **公司**级别键 (A+H 同一家公司共享), 不是证券级别
