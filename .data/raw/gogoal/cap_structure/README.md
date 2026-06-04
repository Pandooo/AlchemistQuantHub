---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# cap_structure (公司股本结构表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `bas_comp_capstructure` | 类型: by_year | 主键: (stock_code, declare_date)

缓存路径: `.cache/gogoal/cap_structure/cn_eq_cap_structure/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| company_code | 公司代码   | varchar |  |
| stock_code | 股票代码   | varchar |  |
| stock_name | 股票简称   | varchar |  |
| declare_date | 变动公告日   | date |  |
| chg_startdate | 变动起始日   | date |  |
| chg_enddate | 变动截止日   | date |  |
| tot_cap | 总股本 | numeric | total capital          单位：万股 当证券类型为CDR时，可通过stock_cdr_ratio股票 |
| trad_share | 流通股 | numeric | tradable shares       单位：万股 当证券类型为CDR时，该项不存在，可参考trad_cdr_sha |
| trad_a_share | 流通A股 | numeric | tradable A shares 单位：万股 |
| trad_b_share | 流通B股 | numeric | tradable B shares 单位：万股 |
| trad_h_share | 流通H股 | numeric | tradable H shares 单位：万股 |
| restr_trad_share | 限售流通股 | numeric | restricted tradable shares       单位：万股 当证券类型为CDR时，该项不存在，可参考r |
| restr_trad_a_share | 限售流通A股 | numeric | restricted tradable A shares 单位：万股 |
| restr_trad_b_share | 限售流通B股 | numeric | restricted tradable B shares 单位：万股 |
| restr_trad_h_share | 限售流通H股 | numeric | restricted tradable C shares 单位：万股 |
| non_trad_share | 非流通股 | numeric | non tradable shares 单位：万股 |
| chg_reason | 股份变动原因 | varchar | change reason |
| chg_type | 股份变动类型 | varchar |  |
| allot_cap | 配股增加股本 | numeric | capital from allotment 单位：万股 |
| transdiv_cap | 转增送股增加股本 | numeric | capital from reserves transferring and stock dividend 单位：万股 |
| secdebt_cap | 增发或债转股增加股本 | numeric | capital from secondary public offering and debt for equity s |
| buydraw_cap | 回购或缩股减少股份 | numeric | capital from buying back and drawing back 单位：万股 |
| xr_xd_date | 除权除息日 | date | exclude right and exclude dividend  date |
| is_valid | 是否有效 | int |  |
| restr_trad_cdr_share | 限售流通CDR   | numeric | 单位：万份 |
| trad_cdr_share | 流通CDR   | numeric | 单位：万份 |
| stock_cdr_ratio | 股票与CDR的转换比例   | numeric | 代表每股股票可转换为stock_cdr_ratio份CDR |

## 枚举值定义与算法说明

### chg_type (股份变动类型)

```
代码 中文名
1001 送、转股
1002 IPO
1003 发行前股本
1004 配股
1005 增发
1006 债转股
1007 股份性质变动
1008 其它上市
1009 定期报告
1010 拆细
1011 历史遗留
1012 吸收合并
1013 回购
1014 超额配售
1015 非经营资产剥离
1016 资产重组
1017 股权分置
1018 股改追送
1019 公司成立
1020 权证行权
1021 股权激励
1022 报价转让
1023 代办股份转让
1024 增发发行结果
1025 缩股
1026 优先股发行
```

### is_valid (是否有效)

```
代码 中文名
0    否
1    是
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/gogoal/cap_structure/cn_eq_cap_structure/2024.parquet')
```
