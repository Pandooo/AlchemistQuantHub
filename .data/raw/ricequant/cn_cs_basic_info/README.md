---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_cs_basic_info — A股基础信息快照

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.instruments()` / `rqdatac.get_basic_info()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: A 股全市场股票的基础标识信息，记录证券代码与中文简称的映射关系。适用于代码-名称转换、股票池筛选、报告展示等场景。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 全量快照存为单文件 parquet

## 数据概况

- **覆盖范围**: 全市场快照（含已退市股票）
- **总行数**: 5,547（截至最后更新时）
- **总大小**: 约 0.2 MB
- **分区**: 不分区，单文件快照

## 目录结构

全量快照，不按年分区：

```
cn_cs_basic_info/
├── snapshot.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 (000001.SZ 格式，已转换自米筐 order_book_id) |
| symbol | object | 证券中文简称（如"平安银行"、"万科A"） |

## 主键

`secu_code` — 每只股票唯一一行。

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
- **静态快照**: 该文件为某时刻的全量快照，不随时间变化更新；股票简称变更（如 ST 摘帽/戴帽）不会自动反映
- **含已退市股票**: 快照包含历史上所有上市过的 A 股标的，退市股票不会从快照中删除
- **仅含代码和简称**: 不包含上市日期、所属行业、总股本等详细信息，如需完整基本面数据请使用 `cn_cs_instrument` 数据集
- **简称时效性**: 对于历史回测中的股票简称，应使用当时的简称而非当前快照值

## 使用示例

```python
import pandas as pd

# 读取基础信息
info = pd.read_parquet('.cache/ricequant/cn_cs_basic_info/snapshot.parquet')

# 代码转名称
code_to_name = info.set_index('secu_code')['symbol'].to_dict()
print(code_to_name.get('000001.SZ'))  # 平安银行

# 名称模糊搜索
matched = info[info['symbol'].str.contains('银行', na=False)]
print(matched)

# 获取全量股票代码列表
all_codes = info['secu_code'].tolist()
print(f"共 {len(all_codes)} 只股票（含历史退市）")
```
