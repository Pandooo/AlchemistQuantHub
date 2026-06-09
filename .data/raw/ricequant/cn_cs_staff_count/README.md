---
matrix_schema:
  ann_date_col: date
  biz_date_col: end_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: date
    biz_date: end_date
    symbol: secu_code
---

# cn_cs_staff_count — A股员工人数

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源（API）

```python
rqdatac.get_staff_count(codes, start_date, end_date)
```

参数说明：
- `codes`：股票代码列表，如 `["000001.XSHE", "600000.XSHG"]`
- `start_date`：公告日起始，如 `"2020-01-01"`
- `end_date`：公告日截止，如 `"2024-12-31"`

## 用途

- 构建人力资本相关因子（人均收入、人均利润等）
- 追踪公司扩张/收缩信号：员工人数增速与营收增速背离分析
- 行业横向比较：同行业人均产值对标
- 衔接 ESG 因子研究（劳工数据维度）

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_staff_count/
├── 2005.parquet
├── 2006.parquet
├── ...
└── 2025.parquet
```

共 21 个文件，总计约 0.8 MB。

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 证券代码（米筐格式） |
| date | datetime64 | 公告日期 |
| end_date | datetime64 | 截止日期（报告期末） |
| staff_count | int64 | 员工总数（人） |

## 主键

`(secu_code, date)`

## 已知限制

- 21 个 parquet 文件按年份分片存储
- 员工人数通常在年报中披露，半年报/季报不一定包含，更新频率约每年一次
- `end_date` 通常为上一年度末，`date` 为当年年报披露日，使用时注意时间偏移
- 部分公司员工口径包含派遣员工，部分仅含正式员工，跨公司比较需注意
- 合并/分拆重组前后员工人数存在跳变，时序使用时需做异常值处理

## 使用示例

```python
import rqdatac
rqdatac.init()

df = rqdatac.get_staff_count(
    codes=["000001.XSHE", "600000.XSHG"],
    start_date="2018-01-01",
    end_date="2024-12-31"
)
# 计算员工人数同比增速
df_sorted = df.sort_values(["secu_code", "end_date"])
df_sorted["staff_yoy"] = df_sorted.groupby("secu_code")["staff_count"].pct_change()
print(df_sorted[["secu_code", "end_date", "staff_count", "staff_yoy"]])
```
