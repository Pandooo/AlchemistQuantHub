---
matrix_schema:
  form: PENDING
  raw_structure: no_local_raw_or_schema_unconfirmed
  matrix_conversion: blocked_until_contract_ready
  conversion_note: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择
    OTV/OOTV/OTTV/OTIV handler。
---
# cn_cs_st_warning — ST 风险警示详情 (试用限制，暂无数据)

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `no_local_raw_or_schema_unconfirmed`
- 转换状态: `blocked_until_contract_ready`
- 说明: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择 OTV/OOTV/OTTV/OTIV handler。

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.st_warning()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 提供 A 股 ST 风险警示的详细信息，包含被实施风险警示的具体财务触发条件、监管依据和风险描述。与 `cn_cs_special_treatment`（记录变更事件）和 `cn_cs_st`（日度状态快照）形成三层互补：本数据集侧重于风险警示的**详细原因和监管依据**，适用于 ST 退市风险归因分析、财务风险因子构建、以及监管合规研究。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 落盘 parquet（当前因试用限制暂无数据）

## 数据概况

> **此目录当前为空目录，无任何 parquet 文件。**
>
> 原因：米筐 RQData **试用账号**不提供 `st_warning()` 接口权限，调用时返回权限不足错误。升级为正式订阅账号后方可拉取。

预期分区方式（升级后）：

- 覆盖范围：历史完整记录（约 1998 年起）
- 分区方式：单文件快照（含历史，数据量较小）或按年分区

## 目录结构

```
cn_cs_st_warning/
└── README.md        ← 当前仅有说明文件，无数据
```

升级账号后预期结构：

```
cn_cs_st_warning/
├── snapshot.parquet   ← 含历史完整记录的快照（预期）
└── README.md
```

## 字段定义

根据米筐 API 文档，预期字段如下：

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式） |
| start_date | datetime64[ns] | 风险警示开始日期 |
| end_date | datetime64[ns] | 风险警示结束日期（撤销日，仍在警示中则为 NaT 或空） |
| type | object | 警示类型（ST / *ST / 退市整理期等） |
| reason | object | 触发风险警示的具体原因（财务指标、违规事项等详细描述） |
| regulation | object | 适用监管条例或规则依据（可能为空） |

*实际字段以升级后拉取的真实数据为准，上述为基于 API 文档的预期推断。*

## 主键

预期为 `(secu_code, start_date)` — 每只股票每次风险警示起始时间唯一一行。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
- **试用账号权限不足**: 当前米筐 RQData 试用账号无法访问 `st_warning()` 接口，目录为空
- **与相关数据集的关系**:
  - `cn_cs_st`（日度状态）: 适合回测中逐日判断 ST 状态，已有数据
  - `cn_cs_special_treatment`（变更事件）: 记录每次状态变更的简称和类型，已有数据
  - `cn_cs_st_warning`（本数据集）: 提供风险警示的详细原因，是上述两者的**补充说明层**
- **升级后补数计划**: 正式订阅后执行全量历史拉取
- **数据量预期较小**: 历史 ST 记录总量约数千条，单文件 parquet 即可容纳

## 使用示例

数据到位后的预期使用方式：

```python
import pandas as pd

# 升级账号并拉取数据后
df = pd.read_parquet('.cache/ricequant/cn_cs_st_warning/snapshot.parquet')

# 查看某只股票的 ST 警示详情
stock_warning = df[df['secu_code'] == '000004.SZ'].sort_values('start_date')
print(stock_warning[['start_date', 'end_date', 'type', 'reason']].to_string())

# 统计各年新增 ST 警示数量及主要触发原因
df['year'] = df['start_date'].dt.year
print(df.groupby('year').size().tail(10))

# 与 special_treatment 联合分析：定位改名事件对应的具体原因
st_events = pd.read_parquet('.cache/ricequant/cn_cs_special_treatment/snapshot.parquet')
merged = st_events.merge(
    df[['secu_code', 'start_date', 'reason']],
    left_on=['secu_code', 'change_date'],
    right_on=['secu_code', 'start_date'],
    how='left'
)
```
