---
matrix_schema:
  symbol_col: product_code
  form: OV
  field_roles:
    symbol: product_code
---

# cn_cm_fut_variety — 商品期货品种规格

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

国内五大商品期货交易所品种字典: 合约乘数/报价单位/最小变动价位/夜盘时间/保证金率等, 一行一个品种.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | Fut_FuturesContract (table_id=665) |
| 导出脚本 | gild_export.py (key=cm_fut_variety) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | SHFE/INE/DCE/CZCE/GFEX 五大交易所, ContractType=1 (商品期货) |
| 时间 | snapshot (无时间维度) |
| 频率 | snapshot (全量覆盖, 按需刷新) |

## 3. 数据组织形式

**OV (Object x Value)** — 每个品种一行, 19 列静态属性. 不带时间维度, 单文件 snapshot.

## 4. 主键与唯一性

业务主键: `(variety_inner_code)` — 87 行内唯一. 辅助唯一键: `(exchange_code, trading_code)`.

## 5. 注意事项

1. product_code dtype 漂移 (字符串/整数混存), 关联 cn_cm_fut_contract 时需类型对齐
2. daily_limit (涨跌幅) 稀疏 (~50%), 实际规则以交易所通告为准
3. margin_ratio 不能作精确风控参数, 仅供参考
4. 含 3 个已终止品种 (绿豆/硬冬白小麦/原油TAS), 通过 contract_state=5 识别
5. 不含金融期货 (ContractType=1 已过滤), 股指/国债期货需另建

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 87 |
| 列数 | 19 |
| 在挂品种数 | 84 |
| 已终止品种数 | 3 |

## 字段定义

本地导出 19 列, 全部来源于 `Fut_FuturesContract` (含 4 个 JOIN 派生的"名称"列). 官方 `Fut_FuturesContract` 共 31 项, 未导出字段见下方完整字段表的"是否导出"列.

### 本地导出字段 (19 列, 按 SQL `SELECT` 顺序)

| 列名(本地) | 列名(官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| variety_inner_code | ContractInnerCode | int64 | 否 | 品种内部编码 | 聚源主键, 与 `Fut_ContractMain.VarietyInnerCode` 关联得到该品种的所有合约 | ✓ |
| variety_name | ContractName | str | 否 | 品种名称 | 中文品种名 (如 `螺纹钢`、`白银`、`铸造铝合金`); 官方列对应"品种名称" | ✓ |
| trading_code | TradingCode | str | 是 | 品种交易代码 | 交易所/产业通用代码 (如 `RB`/`MA`/`AD`/`I`); 官方表覆盖率 99.54%, 本 unit 经过滤后样本全部非空 | ✓ |
| exchange_code | Exchange | int64 | 否 | 交易所代码 | [注2] 本 unit 已过滤为 10/11/13/15/17 (SHFE/INE/DCE/CZCE/GFEX) | ✓ |
| exchange_name | CT_SystemConst.MS | str | 是 | 交易所名称 | 由 SQL JOIN `CT_SystemConst (LB=1324)` 派生, 非 `Fut_FuturesContract` 原生列 | ✓ |
| contract_type | ContractType | int64 | 是 | 合约类型 | [注3] 本 unit 已过滤为 1 (商品期货) | ✓ |
| contract_type_name | CT_SystemConst.MS | str | 是 | 合约类型名称 | 由 SQL JOIN `CT_SystemConst (LB=1461)` 派生 | ✓ |
| product_code | CT_Product.ProductCode | str/int | 否 | 产品代码 / 交易标的 | [注1] 与 `Fut_FuturesContract.ContractOption` 关联得到, 例: 410-螺纹钢, 322-PTA, 386-焦煤, 495-铸造铝合金 等; 由 SQL JOIN `CT_Product (ProductCategory=326)` 派生 | ✓ |
| product_name | CT_Product.ProductName | str | 是 | 产品名称 | 由 SQL JOIN `CT_Product` 派生 (一般与 `variety_name` 一致或略有差异, 如 `黄玉米` vs `玉米`) | ✓ |
| contract_multi | ContractMulti | str | 是 | 交易单位/合约乘数 | 文本描述 (如 `10吨/手`、`15千克/手`、`5吨/手`); 官方表覆盖率 89.23% | ✓ |
| price_unit | PriceUnit | str | 是 | 报价单位 | 文本描述 (如 `元(人民币)/吨`、`元（人民币）/千克`); 官方表覆盖率 99.09% | ✓ |
| min_change_unit | LittlestChangeUnit | str | 是 | 最小变动价位 | 文本描述 (如 `5元/吨`、`1元/千克`); 官方表覆盖率 99.24% | ✓ |
| daily_limit | ChangePCTLim | str | 是 | 每日涨跌幅度 | 文本描述 (如 `上一交易日结算价±3%`); 官方表覆盖率 50.68%, 大量品种该列为空, 需结合交易所最新规则使用 | ✓ |
| contract_month | ContractMonth | str | 是 | 合约月份 | 文本描述 (如 `1～12月`); 官方表覆盖率 98.79% | ✓ |
| night_trading_time | NightTradingTime | str | 是 | 夜盘交易时间(描述) | 文本描述 (如 `每周一至周五的21:00至次日1:00...`); 官方表覆盖率 57.97%, 无夜盘品种为空 | ✓ |
| last_trading_date_rule | LastTradingDate | str | 是 | 最后交易日 (规则描述) | 文本描述 (如 `合约月份的15日(遇国家法定节假日顺延...)`); 注意官方表名为 `LastTradingDate` (本 unit 为避免与 `Fut_ContractMain.LastTradingDate` 的 date 字段歧义, 本地命名加 `_rule` 后缀); 官方表覆盖率 87.71% | ✓ |
| delivery_date_rule | DeliveryDate | str | 是 | 交割日期 (规则描述) | 文本描述 (如 `最后交易日后连续二个工作日`); 注意官方表名为 `DeliveryDate` (本 unit 为避免与 `Fut_ContractMain.DeliveryDate` 的 date 字段歧义, 本地命名加 `_rule` 后缀); 官方表覆盖率 9.71% (大量品种空缺) | ✓ |
| margin_ratio | MaintainRatio | float | 是 | 合约交易保证金率 | 数值 (如 0.05 = 5%); 官方表覆盖率 14.57%, 本 unit 样本 86/87 行非空, 仍不能作为精确风控参数 | ✓ |
| contract_state | ContractState | int64 | 是 | 品种状态 | [注7] 1-上市, 5-终止, 9-其他; 本 unit 样本观测 1 / 5 两个取值 | ✓ |

### 官方完整字段一览 (31 项, 含未导出列)

按字段顺序排列. `Fut_FuturesContract` 未按 group 分节.

| 列名(官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| ID | number(19) | 否 | ID | 聚源内部自增主键 | ✗ |
| ContractInnerCode | number(10) | 否 | 品种内部编码 | (本地 `variety_inner_code`) | ✓ |
| ContractName | varchar2(100) | 否 | 品种名称 | (本地 `variety_name`) | ✓ |
| ContractOption | number(10) | 否 | 交易标的 | [注1] 与 `CT_Product.ProductCode` 关联 (`ProductCategory = 326`) 得到品种标的, 官方枚举值见 [注1]. 本 unit 通过 SQL JOIN 直接派生为 `product_code` / `product_name`, 不保留原始 `ContractOption` 字段 | ✗ (派生为 product_code/product_name) |
| Exchange | number(10) | 否 | 交易所 | [注2] (本地 `exchange_code`) | ✓ |
| TradingCode | varchar2(10) | 是 | 交易代码 | (本地 `trading_code`) | ✓ |
| ContractType | number(10) | 是 | 合约类型 | [注3] (本 unit 过滤为 1, 本地 `contract_type`) | ✓ |
| ContractMulti | varchar2(50) | 是 | 交易单位/合约乘数 | (本地 `contract_multi`) | ✓ |
| PriceUnit | varchar2(50) | 是 | 报价单位 | (本地 `price_unit`) | ✓ |
| LittlestChangeUnit | varchar2(50) | 是 | 最小变动价位 | (本地 `min_change_unit`) | ✓ |
| ChangePCTLim | varchar2(200) | 是 | 每日涨跌幅度 | (本地 `daily_limit`) | ✓ |
| ContractMonth | varchar2(100) | 是 | 合约月份 | (本地 `contract_month`) | ✓ |
| CallAuctionTime | varchar2(200) | 是 | 集合竞价时间 | 文本描述, 官方表覆盖率 34.45%, 未导出 | ✗ |
| ExchangeDate | varchar2(200) | 是 | 交易时间 | 文本描述 (日盘交易时段, 如 `9:00-11:30, 13:30-15:00`), 官方表覆盖率 90.74%, 未导出 — 如需可在 `gild_export.py::_sql_cm_fut_variety` 中追加 `SELECT` | ✗ |
| NightTradingTime | varchar2(200) | 是 | 夜盘交易时间(描述) | (本地 `night_trading_time`) | ✓ |
| LastTradingDate | varchar2(100) | 是 | 最后交易日 (规则描述) | (本地 `last_trading_date_rule`); 注意官方此列为 varchar 规则描述, 与 `Fut_ContractMain.LastTradingDate` (date 类型, 单合约最后交易日) 同名异义 | ✓ |
| LastTradingTime | varchar2(100) | 是 | 最后交易日交易时间 | [注4] 针对国内交易所交易品种. 文本描述, 官方表覆盖率 45.68%, 未导出 | ✗ |
| DeliveryDate | varchar2(100) | 是 | 交割日期 (规则描述) | (本地 `delivery_date_rule`); 注意官方此列为 varchar 规则描述, 与 `Fut_ContractMain.DeliveryDate` (date 类型, 单合约交割日) 同名异义 | ✓ |
| LastDeliveryDate | varchar2(100) | 是 | 最后交割日 | 文本描述, 官方表覆盖率 30.35%, 未导出 | ✗ |
| DeliverableGrades | clob | 是 | 交割等级 | 长文本 (~52% 覆盖), 未导出 | ✗ |
| MaintainRatio | number(18,8) | 是 | 合约交易保证金率 | (本地 `margin_ratio`) | ✓ |
| Fee | varchar2(100) | 是 | 交易手续费 | 文本描述, 官方表覆盖率 10.62%, 未导出 | ✗ |
| SettlementPrice | clob | 是 | 结算价及计算方式 | 长文本 (~45% 覆盖), 未导出 | ✗ |
| FinalSettlementPrice | clob | 是 | 交割结算价及计算方式 | 长文本 (~68% 覆盖), 未导出 | ✗ |
| DeliveryMethod | number(10) | 是 | 交割方式 | [注5] 1-实物交割, 2-现金结算, 3-证券结算; 官方表覆盖率 96.81%, 未导出 | ✗ |
| DeliveryUnit | number(10) | 是 | 交割单位 | [注6] `CT_SystemConst.LB=102` 枚举 (1-元, 2-股, 12-吨, ...), 官方表覆盖率 10.47%, 未导出 | ✗ |
| DeliveryUnitValue | number(10) | 是 | 交割单位数值 | 官方表覆盖率 10.47%, 未导出 | ✗ |
| ContractIntroduction | clob | 是 | 合约简介 | 长文本 (~33% 覆盖), 未导出 | ✗ |
| ContractState | number(10) | 是 | 品种状态 | [注7] (本地 `contract_state`) | ✓ |
| UpdateTime | date | 否 | 更新时间 | 聚源行更新时点, 未导出 | ✗ |
| JSID | number(19) | 否 | JSID | 聚源行业务 ID, 未导出 | ✗ |

## 备注汇总

**Fut_FuturesContract (table_id=665)**:

- **[注1] ContractOption (交易标的)**: 与 `CT_Product.ProductCode` 关联 (`ProductCategory = 326`) 得到合约的标的名称. 官方枚举举例: 305-铜, 306-锡, 307-铅, 310-铝, 311-镍, 312-锌, 313-黄金, 314-白银, 315-天然橡胶, 317-布伦特原油, 318-轻质原油, 320-燃料油, 321-聚氯乙烯, 322-精对苯二甲酸(PTA), 324-聚乙烯, 326-胶合板, 327-铁矿石, 328-粳稻, 329-纤维板, 330-玉米, 331-聚丙烯, 332-玉米淀粉, 334-大豆, 335-黄大豆1号, 340-黄大豆2号, 345-豆粕, 347-豆油, 348-菜籽油, 349-棕榈油, 355-小麦, 360-普通小麦, 361-燕麦, 364-硬麦, 365-强筋小麦, 370-一号棉花, 371-棉花, 372-晚籼稻, 373-白糖, 374-玻璃, 375-绿豆, 376-甲醇, 377-油菜籽, 378-菜籽粕, 384-汽油, 385-天然气, 386-焦煤, 387-动力煤, 388-石油沥青, 410-螺纹钢, 411-线材, 412-早籼稻, 413-热轧卷板, 414-焦炭, 416-稻谷, 417-可可, 418-咖啡, 419-橙汁, 420-铂, 421-钯, 422-柴油, 423-活牛, 424-饲牛, 425-瘦肉猪, 426-三级牛奶, 427-鸡蛋, 429-硅铁, 430-硅锰. 完整字典见聚源在线文档 (含金融期货 / 海外品种数百项, 国内新增品种如 481-工业硅 / 482-氧化铝 / 483-碳酸锂 / 484-丁二烯橡胶 / 485-烧碱 / 491-瓶级聚酯切片 / 492-原木 / 493-多晶硅 / 494-纯苯 / 495-铸造铝合金 / 496-丙烯 / 498-胶版印刷纸 等亦见于本 unit 实际数据).
- **[注2] Exchange (交易所)**: 与 `CT_SystemConst.DM` 关联 (`LB = 1324 AND DM IN (10,11,13,15,17,20,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52)`), 描述如: 10-上海期货交易所, 11-上海国际能源交易中心, 13-大连商品交易所, 15-郑州商品交易所, 17-广州期货交易所, 20-中国金融期货交易所, 31-台湾期货交易所, 32-香港期货交易所, 33-新加坡交易所, 34-大阪证券交易所, 35-韩国证券期货交易所, 36-伦敦国际金融期货和期权交易所, 37-伦敦金属交易所, 38-纽约商业交易所, 39-芝加哥期货交易所, 40-芝加哥商业交易所, 41-纽约期货交易所, 42-东京工业品交易所, 43-纽约商品交易所, 44-伦敦洲际交易所, 45-巴西期货交易所, 46-纽约-泛欧交易所, 47-欧洲期货交易所, 48-悉尼期货交易所, 49-新加坡商品交易所, 50-印度国家证券交易所, 51-芝加哥国际货币市场, 52-欧洲能源交易所. 本 unit 已过滤为 10/11/13/15/17.
- **[注3] ContractType (合约类型)**: 与 `CT_SystemConst.DM` 关联 (`LB = 1461`): 1-商品期货, 2-货币期货, 3-利率期货, 4-股指期货, 5-虚拟货币期货. 本 unit 已过滤为 1.
- **[注4] LastTradingTime (最后交易日交易时间)**: 针对国内交易所交易品种, 不在本 unit 导出.
- **[注5] DeliveryMethod (交割方式)**: 与 `CT_SystemConst.DM` 关联 (`LB = 1462`): 1-实物交割, 2-现金结算, 3-证券结算. 不在本 unit 导出.
- **[注6] DeliveryUnit (交割单位)**: 与 `CT_SystemConst.DM` 关联 (`LB = 102`): 1-元, 2-股, 3-比值, 4-美元, 5-平方米, 6-人, 7-数值, 8-千克, 9-公里, 10-辆/台/架/艘, 11-客位, 12-吨, 13-千瓦, 14-个, 15-立方米, 16-人次, 17-公顷, 18-千瓦时, 19-次, 20-分钟, 21-户, 22-门/路/路端, 23-件, 24-张, 25-枚, 26-份, 27-年, 28-月, 29-日, 30-港元, 31-手, 32-周, 33-桶, 34-期, 35-克. 不在本 unit 导出.
- **[注7] ContractState (品种状态)**: 与 `CT_SystemConst.DM` 关联 (`LB = 1176 AND DM IN (1,5,9)`): 1-上市, 5-终止, 9-其他. 本 unit 样本观测 1 / 5 两个取值 (绿豆 GN、硬冬白小麦 WT、原油 TAS 指令派生为终止).

**CT_Product (table_id=24, 辅助查找表)**:

- **[CT_Product 注1] ProductCategory (产品分类)**: 与 `CT_SystemConst.DM` 关联 (`LB = 2 OR (LB = 1 AND DM IN (1593,1592,1591,1038,1036))`), 描述如: 10-内部编码, 11-公司代码, 205-证券信托公司, 206-省市表, 301-行业表, 311-临时公告关键词, 312-非公告关键词, 313-法律法规关键词, 314-研究报告关键词, 315-数据解读关键词, 316-专题关键词, 320-常规产品分类, 321-HS协调商品编码制度, 322-SITC标准国际贸易分类, 323-国民经济行业分类, 324-产业结构分类, 325-工业结构分类, **326-期货交易品种**, 327-海关产品编码, 328-现货交易品种, 1036-关联交易--关联关系, 1038-关联交易--交易类型, 1591-核算方法, 1592-资金来源, 1593-生产性生物资产--项目. 本 unit JOIN 时固定 `ProductCategory = 326`.

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
