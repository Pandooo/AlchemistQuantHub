---
matrix_schema:
  ann_date_col: enddate
  biz_date_col: enddate
  symbol_col: fundcode
  form: OTTV
  field_roles:
    ann_date: enddate
    biz_date: enddate
    symbol: fundcode
    indicator: statperiod
    value: endshares
    start_date: startdate
  indicator_col: statperiod
  value_col: endshares
  start_date_col: startdate
  state_semantics: mixed_frequency_share_snapshot
  missing_semantics: requires_statperiod_filter
---

# cn_fund_share — 公募基金份额变动

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

公募基金份额生命周期: 期初/期末份额、申购/赎回/拆分流量、流通份额, 同表混合 6 种统计频率 (日/周/季/半年/年/截止时点), 由 statperiod 区分.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | MF_SharesChange (table_id=492) |
| 导出脚本 | gild_export.py (key=fund_share) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股公募基金 (SecuCategory=8, 含场内场外/已清盘) |
| 时间 | enddate 2001-09 ~ 2026-05; 日频 (996) 自 2005-02 起 |
| 频率 | 混合 (3=季/6=半年/12=年/993=截止时点/995=周/996=日) |

## 3. 数据组织形式

**OTV (Object x Time x Value)** — 多频率混合, 二维时间键 (statperiod + enddate) 共同决定一行. 消费时必须按 statperiod 切片.

## 4. 主键与唯一性

业务主键: `(fundcode, statperiod, enddate)` — 4,235,050 行内零重复.

## 5. 注意事项

1. 同表混合 6 种频率, fundcode+enddate 仅叠加 statperiod 后才唯一
2. 流量字段 (申购/赎回/份额变化) 仅报告期行填充 (~20%), 日频无流量
3. dividendreinvestment / shgiftin / shiftout 整列空, 不可消费
4. 996 日频仅覆盖 ~2,469 只基金 (ETF/LOF), 非全市场
5. statperiod 类型为字符串, 比较时用 `df['statperiod'] == '3'`
6. IfCombine=1 为合并披露行, 直接相加会重复计算

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 4,235,050 |
| 列数 | 17 |
| 唯一基金数 | 30,944 |
| 日频 (996) 行数 | 2,771,460 |

## 字段定义

> 列: `列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出`
> 备注列保留官方 `[注N]` 编号 + 完整中文枚举映射 (单元格内换行用 `<br>`)。

### Group: SecuMain 列 (sm.*)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| SecuCode | fundcode | varchar2(10) | False | 基金代码 | sm.SecuCode 直出, 6 位数字代码 (含场内 5 位/场外 6 位); 本地全数有值 | ✅ |
| SecuAbbr | fundabbr | varchar2(100) | True | 基金简称 | sm.SecuAbbr 直出; 本地全数有值 (value_rate 100%) | ✅ |

### Group: MF_SharesChange 列 (sc.*)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | False | ID | 原表主键, 本地未导出 | ❌ |
| InnerCode | — | number(10) | False | 基金内部编码 | [注1] 与 SecuMain.InnerCode 关联得基金代码 / 简称; 本地已通过 JOIN 替换为 fundcode / fundabbr | ❌ |
| TransCode | — | number(10) | True | 基金转型统一编码 | 本地未导出 (转型场景由 SecuMain 维护) | ❌ |
| InfoSource | — | varchar2(100) | True | 信息来源 | 本地未导出 (审计字段) | ❌ |
| InfoPublDate | — | date | True | 信息发布日期 | 本地未导出 (避免与 enddate 混淆) | ❌ |
| StatPeriod | statperiod | varchar2(20) | True | 统计区间 | [注2] 与 CT_SystemConst (LB=1087) 关联枚举: 3-季度, 6-半年, 12-年度, 993-截止时点, 995-周, 996-日。本地以字符串 `'3'/'6'/'12'/'993'/'995'/'996'` 落盘 (未 JOIN 中文名), value_rate 100% | ✅ |
| StartDate | startdate | date | True | 起始日期 | 期初日期; value_rate 20.14% (仅季/半年/年报告期填充, 993/996 多为空) | ✅ |
| EndDate | enddate | date | True | 截止日期 | 期末日期, 业务时间锚点; value_rate 100% (本地, 受 ORDER BY 限定) | ✅ |
| StartShares | startshares | number(18,4) | True | 期初份额(份) | value_rate 20.07%; 993/996 多为空 | ✅ |
| ApplyingShares | applyingshares | number(18,4) | True | 加:本期申购(份) | value_rate 18.50%; 仅季/半年/年报告期填充 | ✅ |
| RedeemShares | redeemshares | number(18,4) | True | 减:本期赎回(份) | value_rate 18.30%; 仅季/半年/年报告期填充 | ✅ |
| SplitShares | splitshares | number(18,4) | True | 拆分折算份额变动 | value_rate 0.35%, 仅极少基金有拆分事件 | ✅ |
| EndShares | endshares | number(18,4) | True | 期末份额(份) | value_rate 67.43%; 主要在报告期 + 部分 993 行填充 | ✅ |
| SharesChange | shareschange | number(18,4) | True | 基金份额变化(申购赎回净额)(份) | [注3] = 期末份额 - 期初份额; value_rate 20.07% | ✅ |
| RateOfSharesChange | rateofshareschange | number(18,6) | True | 基金份额变化率(%) | [注4] = (期末份额 - 期初份额) / 期初份额 × 100%; value_rate 19.70% | ✅ |
| FloatShares | floatshares | number(18,4) | True | 流通份额(份) | [注5] 当 StatPeriod=996-日, 为交易所披露的每日盘前场内份额; value_rate 65.44% (主要落在 996 行) | ✅ |
| DividendReinvestment | dividendreinvestment | number(18,4) | True | 红利再投资(份) | value_rate 0.00% (本地几乎全空, 官方源此列也仅 0.0% value_rate, **实际不可用**) | ✅ |
| ShgiftIn | shgiftin | number(18,4) | True | 同系基金转入(份) | value_rate 0.00% (同上, **实际不可用**) | ✅ |
| ShiftOut | shiftout | number(18,4) | True | 同系基金转出(份) | value_rate 0.00% (同上, **实际不可用**) | ✅ |
| IfCombine | ifcombine | number(10) | True | 是否合并披露 | [注6] 1-是 / 0-否; 本地 99.5% 行为 0, 19,670 行为 1 (合并披露的母子基金或多份额类基金) | ✅ |
| InsertTime | — | date | True | 插入时间 | 本地未导出 (审计字段) | ❌ |
| XGRQ | — | date | False | 更新日期 | 本地未导出 (无增量需求) | ❌ |
| JSID | — | number(19) | False | JSID | 内部记录序列, 本地未导出 | ❌ |

### 字段对齐汇总

- MF_SharesChange 官方 23 列 → 本地导出 15 列, 缺 8 列 (ID / InnerCode / TransCode / InfoSource / InfoPublDate / InsertTime / XGRQ / JSID; 均为内部/审计字段, 业务无消费需求)
- SecuMain 官方 20 列 → 仅按需取 2 列 (`SecuCode` 重命名为 `fundcode`, `SecuAbbr` 重命名为 `fundabbr`)
- 合计 17 列, 与 parquet `shape[1]` 完全一致

## 备注汇总

| 注号 | 字段 | 关联表/常量库 | 摘要 |
|---|---|---|---|
| 注1 | InnerCode | SecuMain.InnerCode | 取基金代码 / 简称 (本地已 JOIN, 替换为 fundcode / fundabbr) |
| 注2 | StatPeriod | CT_SystemConst (LB=1087) | 统计区间枚举: 3-季度, 6-半年, 12-年度, 993-截止时点, 995-周, 996-日 (本地未 JOIN 中文名, 消费侧自行映射) |
| 注3 | SharesChange | (派生) | 申购赎回净额 = EndShares - StartShares |
| 注4 | RateOfSharesChange | (派生) | 份额变化率 = (EndShares - StartShares) / StartShares × 100% |
| 注5 | FloatShares | (业务规则) | 当 StatPeriod=996, 为交易所披露每日盘前场内份额; 深交所上市基金上市后每日份额为交易所披露盘前份额 |
| 注6 | IfCombine | (枚举常量) | 1-是 / 0-否, 表示母子基金或多份额类是否合并披露 |
