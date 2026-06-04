---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: reportarea
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: reportarea
---

# cn_macro_price — 宏观物价指数 (CPI / PPI)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

中国 CPI 居民消费价格指数 (整体 + 八大类 + 食品细项) 与 PPI 工业品出厂价格指数。全国口径 (ReportArea=1)。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | CPI: `ED_ConsumerPriceIndex` (table_id=558); PPI: `ED_ProducerPIForMP` (table_id=560) |
| 导出脚本 | gild_export.py (key=cpi / ppi) |

## 2. 覆盖范围

| 文件 | 时间 | 频率 |
|---|---|---|
| cpi.parquet | 2015-03 ~ 至今 | 月度 |
| ppi.parquet | 未落地 (SQL 异常待修) | 月度 |

## 3. 数据组织形式

- **CPI**: TV (列宽表), 每行 = (EndDate, ReportPeriod), 18 列指标并排。ReportPeriod: 11=同比 / 12=累计同比 / 21=环比
- **PPI**: OTV (长表), 每行 = (EndDate, IndexCode, IndexType), 按行业展开

## 4. 主键与唯一性

- CPI: `(enddate, reportperiod)` — 每月 3 行 (同比/累计同比/环比)
- PPI: `(enddate, indexcode, indextype, reportperiod)`

## 5. 注意事项

1. `ppi.parquet` 未落地 — SQL 误写 `InfoPublDate` (PPI 表实际为 `InfoSource`), 待修正
2. CPI 缺水产品列 (`CPIFishandSeaFood`), SQL 漏选
3. `cpieatout` 为 object dtype (几乎全 None), 使用前需 `pd.to_numeric(errors='coerce')`
4. 全国口径 (ReportArea=1), 无省市/城乡级数据
5. `infopubldate` 是 PIT 锚点, 通常 T+10~12 日发布
6. 数据起始 2015-03, 比聚源原始覆盖更短

## 6. 数据量速览

| 文件 | 行数 | 列数 |
|---|---|---|
| cpi.parquet | 402 | 20 |
| ppi.parquet | 未落地 | — |

## 5. 字段表 — CPI (ED_ConsumerPriceIndex, 官方 25 列, SQL 选 20 列落地)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | N | ID | 数据库自增主键 | ❌ 不导出 |
| EndDate | enddate | date → datetime64[us] | N | 截止日期 | 月末 | ✓ |
| InfoPublDate | infopubldate | date → datetime64[us] | Y | 信息发布日期 | 实际可消费时间 (PIT 锚点) | ✓ |
| Sources | — | varchar2(100) | Y | 信息来源 | — | ❌ 不导出 |
| ReportPeriod | reportperiod | number(10) → int64 | Y | 数据统计期间 | [注1] 11-上年同月, 12-上年同期, 21-上月=100 | ✓ |
| ReportArea | reportarea | number(10) → int64 | Y | 统计区域类别 | [注2] 1-全国; SQL 限定 = 1, 本地全为 1 | ✓ |
| Province | province | number(10) → object | Y | 省市 | [注3] ReportArea=1 时 Province 为 null, 本地 100% null | ✓ |
| CPI | cpi | number(18,6) → float64 | Y | 居民消费价格指数 | 整体 CPI | ✓ |
| CPIFood | cpifood | number(18,6) → float64 | Y | 一、食品 | 八大类之首 | ✓ |
| CPIGrain | cpigrain | number(18,6) → float64 | Y | 粮食 | 食品细项 | ✓ |
| CPIMeatPoultry | cpimeatpoultry | number(18,6) → float64 | Y | 肉禽及其制品 | 食品细项 | ✓ |
| CPIEgg | cpiegg | number(18,6) → float64 | Y | 蛋 | 食品细项 | ✓ |
| CPIFishandSeaFood | — | number(18,6) | Y | 水产品 | 食品细项 | ❌ 不导出 (SQL 未选) |
| CPIVegetable | cpivegetable | number(18,6) → float64 | Y | 鲜菜 | 食品细项 | ✓ |
| CPIFruits | cpifruits | number(18,6) → float64 | Y | 鲜果 | 食品细项 | ✓ |
| CPIEatOut | cpieatout | number(18,6) → object | Y | 在外用餐 | value_rate≈2%, 本地几乎全 None, 故落地为 object dtype | ✓ |
| CPITobacco | cpitobacco | number(18,6) → float64 | Y | 二、烟酒及用品 | 八大类 | ✓ |
| CPICloth | cpicloth | number(18,6) → float64 | Y | 三、衣着 | 八大类 | ✓ |
| CPIFamilyEquipmentService | cpifamilyequipmentservice | number(18,6) → float64 | Y | 四、家庭设备用品及服务 | 八大类 | ✓ |
| CPIMedicare | cpimedicare | number(18,6) → float64 | Y | 五、医疗保健及个人用品 | 八大类 | ✓ |
| CPITrafficCommunication | cpitrafficcommunication | number(18,6) → float64 | Y | 六、交通和通信 | 八大类 | ✓ |
| CPIEntertainmentService | cpientertainmentservice | number(18,6) → float64 | Y | 七、娱乐教育文化用品及服务 | 八大类 | ✓ |
| CPIHousing | cpihousing | number(18,6) → float64 | Y | 八、居住 | 八大类; SQL 中位置在 cpicloth 之后 (与官方 order_id=23 不同) | ✓ |
| XGRQ | — | date | N | 修改日期 | 内部维护字段 | ❌ 不导出 |
| JSID | — | number(19) | N | JSID | 内部 ETL 流水号 | ❌ 不导出 |

**CPI 字段表说明**:
- **本地落地列顺序** (依 SQL SELECT 顺序, 与官方 order_id 不同): enddate, infopubldate, reportperiod, reportarea, province, cpi, cpifood, cpigrain, cpimeatpoultry, cpiegg, cpivegetable, cpifruits, cpitobacco, cpicloth, cpihousing, cpimedicare, cpitrafficcommunication, cpientertainmentservice, cpifamilyequipmentservice, cpieatout.
- **未导出 5 列** (ID / Sources / CPIFishandSeaFood / XGRQ / JSID): 前两个是元数据, CPIFishandSeaFood 是水产品 (官方独立列, SQL 漏选, 如需可补 SQL), 后两个是聚源内部维护字段.
- **dtype 警告**: `cpieatout` 为 object dtype, 多为 `None`. 消费时建议 `pd.to_numeric(df['cpieatout'], errors='coerce')` 显式转 float.

## 6. 字段表 — PPI (ED_ProducerPIForMP, 官方 14 列, SQL 选 10 列落地)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | N | ID | 主键 | ❌ 不导出 |
| EndDate | enddate | date | N | 截止日期 | 月末 | ✓ |
| InfoSource | — | varchar2(100) | Y | 信息来源 | SQL 未选 (CPI 用的是 Sources, PPI 用 InfoSource, 字段名异构) | ❌ 不导出 |
| AdjustMark | adjustmark | number(10) | N | 调整标志 | [注1] 0-否, 1-是 (是否经历指数基准调整) | ✓ |
| ReportPeriod | reportperiod | number(10) | N | 数据统计期间 | [注2] 11-上年同月, 12-上年同期 (PPI 无 21=上月=100) | ✓ |
| ReportArea | reportarea | number(10) | N | 统计区域类别 | [注3] 1-全国, 5-省市; SQL 限定 = 1 | ✓ |
| Province | province | number(10) | Y | 省市 | [注4] ReportArea=1 时 null, ReportArea=5 时关联 LB=1145 | ✓ |
| IndexType | indextype | number(10) | Y | 指数类别 | [注5] 1001-工业结构分类指数, 1005-国民经济行业指数 | ✓ |
| IndexName | indexname | varchar2(100) | Y | 指数名称 | 行业/品类中文名 | ✓ |
| IndexCode | indexcode | number(10) | Y | 指数代码 | [注6] 关联 CT_Product 表 ProductCode (ProductCategory ∈ {323, 325}): 101-农林牧渔业, 106-采矿业, ... | ✓ |
| IndexValue | indexvalue | number(19,8) | Y | 指数 | PPI 指数值 | ✓ |
| Remarks | — | varchar2(500) | Y | 备注 | value_rate=0%, 实际全空 | ❌ 不导出 |
| XGRQ | — | date | N | 修改日期 | 内部维护 | ❌ 不导出 |
| JSID | — | number(19) | N | JSID | 内部流水号 | ❌ 不导出 |

**PPI 字段表说明**:
- **本地落地列顺序** (依 SQL SELECT 顺序): enddate, infopubldate (注: PPI SQL 仍写 InfoPublDate, 但 ED_ProducerPIForMP 实际是 InfoSource — gild_export 该 SQL 字段名与表结构不一致, 可能查询失败), reportperiod, reportarea, province, adjustmark, indextype, indexname, indexcode, indexvalue.
- **⚠ 已知 SQL 异常**: `_sql_ppi` 选了 `InfoPublDate`, 但 ED_ProducerPIForMP 官方字典无此字段 (PPI 用 `InfoSource` 而非 `InfoPublDate`). 需修正 SQL 后才能成功落地 ppi.parquet.
- 一行一 (EndDate, IndexCode, IndexType) 组合, 是典型的 OTV 长表布局.
