---
matrix_schema:
  form: PENDING
  raw_structure: mixed_schema_files
  matrix_conversion: blocked_until_contract_ready
  conversion_note: 同目录混有新版窄表与遗留 CPI 宽表, schema 不一致; 必须先拆成单一结构子数据集再转 matrix。
---
# cn_macro_data — 宏观指标时序数据

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

聚源新版宏观库时序数据, 按业务主题分文件。当前含社融存量 + 美元指数 + 遗留 CPI 宽表快照。通过 `indicator_code` 区分指标, `end_date` 区分时点。

## Matrix 转换状态

- raw 结构标签: `mixed_schema_files`
- 转换状态: `blocked_until_contract_ready`
- 说明: 同目录混有新版窄表与遗留 CPI 宽表, schema 不一致; 必须先拆成单一结构子数据集再转 matrix。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB (产品 13 新版宏观库) |
| 主表 | `C_ED_MacroIndicatorData` (table_id=1017) + `C_ED_IndicatorMain` (table_id=1042) |
| 导出脚本 | gild_export.py (key=macro_social_financing / usd_index) |

## 2. 覆盖范围

| 文件 | 主题 | 时间 | 频率 |
|---|---|---|---|
| social_financing.parquet | 社融存量 (3 个指标) | 2002~ | 月度 |
| usd_index.parquet | 美元指数收盘价 | 2019~ | 日度 |
| key_macro.parquet | 遗留 CPI 宽表 (旧 schema) | 历史快照 | 月度 |

## 3. 数据组织形式

**OTV** (新版窄表) — indicator_code × end_date × data_value。`key_macro.parquet` 为遗留宽表 (20 列), schema 不兼容。

## 4. 主键与唯一性

- 新版窄表: `(indicator_code, end_date)`
- 遗留 CPI 宽表: `(enddate, reportperiod)`

## 5. 注意事项

1. `key_macro.parquet` 是孤儿快照 (20 列宽表), 与新版窄表 schema 不兼容, 新版 CPI 走 `cn_macro_price/cpi.parquet`
2. `social_financing.parquet` 的 `pub_date` 全为 NaT, 不可用于 PIT 切分
3. `power_number` 当前全为 0 (按聚源标准单位呈现), 但代码应保留适配层
4. 按策略需求分文件组织, 非按指标分类树

## 6. 数据量速览

| 文件 | 行数 | 列数 |
|---|---|---|
| social_financing.parquet | 390 | 6 |
| usd_index.parquet | 1,966 | 6 |
| key_macro.parquet | 396 | 20 |

## 6. 字段表 — 新版窄表 (`social_financing.parquet`, `usd_index.parquet`)

> 来源 SQL: `SELECT d.IndicatorCode, m.IndicatorName, d.EndDate, d.InfoPublDate, d.DataValue, d.PowerNumber FROM C_ED_MacroIndicatorData d JOIN C_ED_IndicatorMain m ON d.IndicatorCode = m.IndicatorCode`

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `d.IndicatorCode` | `indicator_code` | number(10) | 否 | 指标代码 | [注1] 关联 `C_ED_IndicatorMain.IndicatorCode` 取指标元信息 | 是 |
| `m.IndicatorName` | `indicator_name` | varchar2(300) | 是 | 指标名称 | 来自 `C_ED_IndicatorMain` JOIN | 是 |
| `d.EndDate` | `end_date` | date | 是 | 截止日期 | 数据归属期 (月末/季末/日) | 是 |
| `d.InfoPublDate` | `pub_date` | date | 是 | 信息发布日期 | value_rate≈80.59%, 部分指标缺失 (如 social_financing 全为 NaT) | 是 |
| `d.DataValue` | `data_value` | number(28,6) | 是 | 指标数据 | 实际数值, 需结合 PowerNumber 还原量纲 | 是 |
| `d.PowerNumber` | `power_number` | number(5) | 是 | 量纲系数 | [注2] 10 的幂次, 0 表示按聚源标准单位呈现, 6 表示原始数据为百万 | 是 |
| `d.ID` | — | number(19) | 否 | ID | 行主键 (聚源内部, 不导出) | 否 |
| `d.UpdateTime` | — | date | 否 | 更新时间 | 聚源内部更新戳, 不导出 | 否 |
| `d.JSID` | — | number(19) | 否 | JSID | 聚源内部 ID, 不导出 | 否 |

源表官方 8 列, 本地 6 列, 缺 3 列 (ID / UpdateTime / JSID 均为聚源内部元字段, 不影响业务消费)。

### 已导入的指标代码

| IndicatorCode | IndicatorName | 文件 | 起始 |
|---|---|---|---|
| 150006346 | 社会融资规模存量:月 | social_financing | 2002~ |
| 150006690 | 社会融资规模存量:政府债券:月 | social_financing | 2017~ |
| 150006354 | 社会融资规模存量:同比:月 | social_financing | 2003~ |
| 190901135 | 美元指数收盘价:日 | usd_index | 2019-12-26~ (SQL 限 2019-01-01) |

## 7. 字段表 — 遗留 CPI 宽表 (`key_macro.parquet`)

> 来源 SQL: `SELECT EndDate, InfoPublDate, ReportPeriod, ReportArea, Province, CPI, CPIFood, ... FROM ED_ConsumerPriceIndex WHERE ReportArea = 1` (无 `ReportPeriod` 过滤, 故含 11/12/21 三套口径)

源表 `ED_ConsumerPriceIndex` (table_id=558, 官方 25 列), 本地导出 20 列:

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `EndDate` | `enddate` | date | 否 | 截止日期 | 月度数据归属期 | 是 |
| `InfoPublDate` | `infopubldate` | date | 是 | 信息发布日期 | value_rate≈98.57% | 是 |
| `ReportPeriod` | `reportperiod` | number(10) | 是 | 数据统计期间 | [注1] CT_SystemConst LB=1074: 11=上年同月(同比) / 12=上年同期(累计同比) / 21=上月=100(环比) | 是 |
| `ReportArea` | `reportarea` | number(10) | 是 | 统计区域类别 | [注2] CT_SystemConst LB=1076: 1=全国 / 2=城市 / 3=农村 / 4=36城市 / 5=省市 / 6=省市城市 / 7=省市农村 (本地仅 ReportArea=1 全国) | 是 |
| `Province` | `province` | number(10) | 是 | 省市 | [注3] CT_SystemConst LB=1145 (本地全国口径下基本为 NULL) | 是 |
| `CPI` | `cpi` | number(18,6) | 是 | 居民消费价格指数 | 总指数 | 是 |
| `CPIFood` | `cpifood` | number(18,6) | 是 | 一、食品 | | 是 |
| `CPIGrain` | `cpigrain` | number(18,6) | 是 | 粮食 | | 是 |
| `CPIMeatPoultry` | `cpimeatpoultry` | number(18,6) | 是 | 肉禽及其制品 | | 是 |
| `CPIEgg` | `cpiegg` | number(18,6) | 是 | 蛋 | | 是 |
| `CPIVegetable` | `cpivegetable` | number(18,6) | 是 | 鲜菜 | | 是 |
| `CPIFruits` | `cpifruits` | number(18,6) | 是 | 鲜果 | | 是 |
| `CPITobacco` | `cpitobacco` | number(18,6) | 是 | 二、烟酒及用品 | | 是 |
| `CPICloth` | `cpicloth` | number(18,6) | 是 | 三、衣着 | | 是 |
| `CPIHousing` | `cpihousing` | number(18,6) | 是 | 居住 | | 是 |
| `CPIMedicare` | `cpimedicare` | number(18,6) | 是 | 五、医疗保健及个人用品 | | 是 |
| `CPITrafficCommunication` | `cpitrafficcommunication` | number(18,6) | 是 | 交通和通信 | | 是 |
| `CPIEntertainmentService` | `cpientertainmentservice` | number(18,6) | 是 | 教育文化娱乐 | | 是 |
| `CPIFamilyEquipmentService` | `cpifamilyequipmentservice` | number(18,6) | 是 | 四、家庭设备用品及服务 | | 是 |
| `CPIEatOut` | `cpieatout` | number(18,6) | 是 | 在外用餐 | 本地多为 NULL (新分类口径) | 是 |
| (官方其余 5 列) | — | — | — | `ID` / `CPIFishandSeaFood` (水产品) / `Sources` / `UpdateTime` / `JSID` 等 | — | 否 |
