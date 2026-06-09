---
matrix_schema:
  ann_date_col: end_date
  biz_date_col: end_date
  symbol_col: curve_code
  form: OTV
  field_roles:
    ann_date: end_date
    biz_date: end_date
    symbol: curve_code
---

# cn_fi_rate — 中债债券收益率曲线 (CCDC)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

中债登发布的标准待偿期债券收益率曲线点数据, 含中债国债收益率曲线 (CGB, curve_code=10) 与中债政策性金融债收益率曲线 (CDB, curve_code=12)。到期/即期两种收益率类型, 17 个标准待偿期点位。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `Bond_CBYieldCurve` (table_id=993) |
| 导出脚本 | gild_export.py (key=fi_rate, SQL `_sql_yield_curve`) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 曲线 | CurveCode=10 (国债) + 12 (政金债) |
| 时间 | 2002-01-04 至今, 按年分区 |
| 频率 | 日频 |

## 3. 数据组织形式

**OTTV** — 多曲线 × 多日期 × 多待偿期点 × 多收益率类型 → 长表 (long format)。每行 = 一个 (曲线, 日期, 待偿期, 收益率类型) 组合。

## 4. 主键与唯一性

业务主键: `(end_date, curve_code, yield_type_code, years_to_maturity)`

## 5. 注意事项

1. `yield_rate` 为小数形式 (0.025 = 2.5%), 非百分数
2. 政金债曲线 (curve_code=12) 2016-08-12 后断流, 2017+ 仅有国债曲线
3. `curve_type` 中文名在 2016 前后改名, 消费时按 `curve_code` 数值过滤
4. 远期/浮动利率字段 (N/K/BaseRate/YieldValue) 已剔除, 仅保留固定利率到期/即期
5. 标准待偿期点位: 0, 0.08, 0.17, 0.25, 0.5, 0.75, 1, 2, 3, 5, 7, 10, 15, 20, 30, 40, 50 (17 个)

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 总行数 | ~283K |
| 列数 | 7 |
| 典型年规模 | 8K~20K 行/年 |

## 4. 字段定义

### 4.1 官方字典 vs 本地 schema 对照 (Bond_CBYieldCurve)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | — | number(19) | NOT NULL | ID | 主键 | ❌ 不导出 |
| `EndDate` | `end_date` | date → datetime64[us] | NOT NULL | 日期 | 统计截止日 (交易日), 分区键 | ✅ |
| `CurveType` | `curve_type` | varchar2(200) → str | NULL | 收益率曲线 | 中文曲线名 (注: 名称会随聚源命名规范演变, 见 §4.3) | ✅ |
| `CurveCode` | `curve_code` | number(10) → int64 | NULL | 收益率曲线代码 | [注1] 关联 `CT_SystemConst` LB=1448; 本单元仅保留 10/12, 见 §4.2 | ✅ |
| `YieldType` | `yield_type` | varchar2(100) → str | NULL | 收益率类型 | 中文 (到期 / 即期) | ✅ |
| `YieldTypeCode` | `yield_type_code` | number(10) → int64 | NULL | 收益率类型代码 | [注2] 关联 `CT_SystemConst` LB=1449; 本单元仅保留 1/2 | ✅ |
| `YearsToMaturity` | `years_to_maturity` | number(18,4) → float64 | NULL | 待偿期 | 单位: 年, 支持小数 (0=O/N, 0.08≈1M, 0.25=3M, ...) | ✅ |
| `Yield` | `yield_rate` | number(18,8) → float64 | NULL | 收益率 | **小数形式** (0.025 = 2.5%); Oracle 保留字, SQL 用 `yc."YIELD"` 双引号引用 | ✅ |
| `N` | — | number(18,4) | NULL | N(年) | 远期曲线参数 (`YieldTypeCode IN (3,4,5)` 时有意义); 本单元已过滤掉远期, 不导出 | ❌ 不导出 |
| `K` | — | number(18,4) | NULL | K(年) | 远期曲线参数 (同上) | ❌ 不导出 |
| `BaseRate` | — | number(18,8) | NULL | 估值日基础利率(%) | 浮动利率点差曲线用 (value_rate=0.24%) | ❌ 不导出 |
| `YieldValue` | — | number(18,8) | NULL | 收益率曲线数值(%) | 浮动利率点差曲线用 (value_rate=0.24%) | ❌ 不导出 |
| `UpdateTime` | — | date | NOT NULL | 更新时间 | 落库时间, 非业务时间 | ❌ 不导出 |
| `JSID` | — | number(19) | NOT NULL | JSID | 聚源内部 ID | ❌ 不导出 |

**官方 14 列, 本地 7 列, 不导出 7 列** (元数据 ID/UpdateTime/JSID + 远期/浮动利率专用 N/K/BaseRate/YieldValue)。

### 4.2 [注1] CurveCode 字典 (筛选维度)

源自 `CT_SystemConst` 表, `LB=1448`。官方共 ~300+ 条曲线代码, 本单元只保留 2 条:

| code | 曲线名 | 用途 |
|---|---|---|
| `10` | 中债国债收益率曲线 (历史名: 银行间固定利率国债收益率曲线) | 无风险利率主源, **CGB10Y / CGB1Y 数据基础** |
| `12` | 中债政策性金融债收益率曲线 (历史名: 银行间固定利率政策性金融债收益率曲线) | 政金债基准 (CDB), 用于债券因子 |

> 完整字典 (~300+ 条, 含国开/铁道/中票/城投/企业债/同业存单/中资美元债/中资欧元债等) 见聚源 `CT_SystemConst LB=1448`, 或官方页面 https://dd.gildata.com/#/tableShow/993/column 的 `CurveCode` 列 remark。

### 4.3 [注2] YieldTypeCode 字典

源自 `CT_SystemConst` 表, `LB=1449`。官方共 5 条, 本单元只保留 2 条:

| code | 类型 | 说明 | 是否保留 |
|---|---|---|---|
| `1` | 到期 (YTM) | 到期收益率, **无风险利率统一口径** | ✅ |
| `2` | 即期 (Spot) | 即期收益率, 用于构造贴现因子 | ✅ |
| `3` | 远期的到期 | 远期合约的到期收益率 | ❌ |
| `4` | 远期的即期 | 远期合约的即期收益率 | ❌ |
| `5` | 远期 | 远期利率 | ❌ |

### 4.4 CurveType 名称演变 (本地观察)

聚源对同一 `CurveCode` 的 `CurveType` 中文名做过历史变更, 使用时**以 `curve_code` 为准, 不依赖 `curve_type` 字面值**:

| curve_code | ~2015 之前 | ~2016 之后 |
|---|---|---|
| 10 | 银行间固定利率国债收益率曲线 | 中债国债收益率曲线 |
| 12 | 银行间固定利率政策性金融债收益率曲线 | 中债政策性金融债收益率曲线 |


## 11. 备注汇总 (官方 remark 已落)

- [注1] `CurveCode` → `CT_SystemConst` LB=1448 (300+ 条曲线分类) — 见 §4.2
- [注2] `YieldTypeCode` → `CT_SystemConst` LB=1449 (5 条收益率类型) — 见 §4.3
- 历史教训 (2026-04-22 multi_asset_allocator 修正): 表名从误用的 `Bond_SAPYieldCurve` 改为正确的 `Bond_CBYieldCurve` — 见 §2
- Oracle 保留字: `YIELD` 字段在 SQL 中必须 `yc."YIELD"` 双引号 + 大写引用 — 见 §4.1
- feedback: 无风险利率统一用中债 10Y 国债 (`curve_code=10, yield_type_code=1, years_to_maturity=10`) — 见 `feedback_risk_free_rate.md`
