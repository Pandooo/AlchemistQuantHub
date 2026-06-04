---
matrix_schema:
  symbol_col: contract_code
  form: OV
  field_roles:
    symbol: contract_code
---

# cn_cm_fut_contract — 商品期货合约基本信息

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

国内五大商品期货交易所全历史真实合约字典: 合约代码/上市日/最后交易日/交割日/乘数/保证金率等, 一行一个合约.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | Fut_ContractMain (table_id=953) |
| 导出脚本 | gild_export.py (key=cm_fut_contract) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | SHFE/INE/DCE/CZCE/GFEX, ContractType=1 (商品期货), IfReal=1 (真实合约) |
| 时间 | effective_date 1995-04 ~ 2026-05; last_trading_date ~ 2029-02 |
| 频率 | snapshot (全量覆盖, 按需刷新) |

## 3. 数据组织形式

**OV (Object x Value)** — 每个合约一行, 23 列静态属性. 含已摘牌合约, 单文件 snapshot.

## 4. 主键与唯一性

业务主键: `(contract_inner_code)` — 10,144 行内唯一. 辅助唯一键: `(contract_code)`.

## 5. 注意事项

1. delivery_date 约 23% 为 NULL, 建议以 last_trading_date 为主
2. 虚拟合约 (主力/连续/期货指数) 已通过 IfReal=1 过滤, 需主力信息走 cn_cm_fut_quote_1d
3. initial_margin_ratio / min_margin_ratio 覆盖率低 (~10%/~27%), 仅供参考
4. contract_state 枚举: 1=上市, 5=摘牌, 9=其他 (官方未声明 LB)
5. contract_multiplier 与 contract_multiplier_desc 鸡蛋等特例计量不一致, 优先用数值列

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 10,144 |
| 列数 | 23 |
| 可交易合约 | 845 |
| 已摘牌合约 | 9,226 |

## 字段定义

本地导出 23 列, 全部来源于 `Fut_ContractMain` (含 4 个 JOIN 派生的"名称"列). 官方 `Fut_ContractMain` 共 53 项 (含 4 个 group 标题占位行, 实际字段 49 列), 未导出字段见下方完整字段表的"是否导出"列.

### 本地导出字段 (23 列, 按 SQL `SELECT` 顺序)

| 列名(本地) | 列名(官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| contract_inner_code | ContractInnerCode | int64 | 否 | 合约内部编码 | 聚源主键, 与 `Fut_DailyQuote.InnerCode` 关联得到该合约的日行情 | ✓ |
| contract_code | ContractCode | str | 否 | 合约代码 | 交易所合约代码, 如 `RB2501` / `MA2409` | ✓ |
| contract_abbr | ContractAbbr | str | 是 | 合约简称 | 中文简称, 如 `沪铸造铝合金2511` | ✓ |
| exchange_code | ExchangeCode | int64 | 否 | 交易所代码 | [注2] `CT_SystemConst.LB=1324` 关联: 10-SHFE/11-INE/13-DCE/15-CZCE/17-GFEX/20-CFFEX/32-HKFE/... (本 unit 已过滤为 10/11/13/15/17) | ✓ |
| exchange_name | CT_SystemConst.MS | str | 是 | 交易所名称 | 由 SQL JOIN `CT_SystemConst (LB=1324)` 派生, 非 `Fut_ContractMain` 原生列 | ✓ |
| product_code | OptionCode | int64 | 否 | 合约标的 / 品种代码 | [注4] `CT_Product.ProductCode` 关联 (`ProductCategory=326`), 例: 410-螺纹钢, 322-PTA, 481-工业硅 等数百枚举值 (完整列表见 `Fut_ContractMain` 官方字典) | ✓ |
| product_name | CT_Product.ProductName | str | 是 | 品种名称 | 由 SQL JOIN `CT_Product` 派生 | ✓ |
| trading_code | Fut_FuturesContract.TradingCode | str | 是 | 品种交易代码 | 由 SQL JOIN `Fut_FuturesContract` (按 `Fut_ContractMain.VarietyInnerCode = Fut_FuturesContract.ContractInnerCode`) 派生, 如 `RB` / `MA` / `AD` | ✓ |
| contract_type | ContractType | int64 | 是 | 合约类型 | [注3] `CT_SystemConst.LB=1461` 关联: 1-商品期货, 2-货币期货, 3-利率期货, 4-股指期货, 5-虚拟货币期货, 6-股票期货 (本 unit 已过滤为 1) | ✓ |
| contract_type_name | CT_SystemConst.MS | str | 是 | 合约类型名称 | 由 SQL JOIN `CT_SystemConst (LB=1461)` 派生 | ✓ |
| delivery_year | DeliveryYear | str | 是 | 交割年 | varchar2(4), 字符串保留前导 0 | ✓ |
| delivery_month | DeliveryMonth | str | 是 | 交割月 | varchar2(2), 字符串保留前导 0 (如 `01`) | ✓ |
| effective_date | EffectiveDate | datetime | 是 | 生效日期 / 合约上市日 | 样本范围 1995-04-17 ~ 2026-05-27 | ✓ |
| last_trading_date | LastTradingDate | datetime | 是 | 最后交易日 | 样本范围 1995-05-15 ~ 2029-02-28 | ✓ |
| delivery_date | DeliveryDate | datetime | 是 | 交割日期 | 见 [注7] (来自 Fut_DailyQuote 备注): 2018-02-01 起聚源不再维护 `Fut_DailyQuote.SettlementDate`, 推荐使用本表 `DeliveryDate` 字段 | ✓ |
| last_delivery_date | LastDeliveryDate | datetime | 是 | 最后交割日期 |  | ✓ |
| contract_state | ContractState | int64 | 是 | 合约状态 | [注10] `CT_SystemConst` 枚举常量 (官方未在 remark 详列, 样本观测值: 1=上市/可交易, 5=摘牌/到期, 9=其他) | ✓ |
| contract_multiplier | CMValue | int64 | 是 | 合约乘数(数值) | [注7] (来自 Fut_ContractMain 备注): 股指期货时表示一指数点价值; 商品期货时表示一手合约的价值. 鸡蛋特例: 交易单位 5 吨/手, 报价 500 千克, 合约价值乘数 = 10 | ✓ |
| contract_multiplier_desc | ContractMultiplier | str | 是 | 交易单位/合约乘数 (描述) | 如 `10吨/手`, `5吨/手` | ✓ |
| price_unit | PriceUnit | str | 是 | 报价单位 | 如 `元(人民币)/吨` | ✓ |
| min_change_unit | LittlestChangeUnit | str | 是 | 最小变动价位 | 如 `5元/吨`, `1元/吨` | ✓ |
| initial_margin_ratio | InitialMarginRatio | float | 是 | 最初交易保证金率(%) | 样本覆盖率 ~ 10%, 多为旧合约或合约规则升级前为空 | ✓ |
| min_margin_ratio | MinMarginRatio | float | 是 | 最低交易保证金率(%) | 样本覆盖率 ~ 27% | ✓ |

### 官方完整字段一览 (53 项, 含未导出列)

按官方 group 分组. group 标题行 (无 `name`) 仅作分节标识, 不是真实列.

#### (Group: 表头 / 无 group)

| 列名(官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| ID | number(19) | 否 | ID | 自增主键 (聚源内部) | ✗ |
| ContractInnerCode | number(10) | 否 | 合约内部编码 | (本地 `contract_inner_code`) | ✓ |
| VarietyInnerCode | number(10) | 是 | 品种内部编码 | [注1] 与品种表 `Fut_FuturesContract.ContractInnerCode` 关联得到品种信息 | ✗ (仅作 JOIN 中间键派生 `trading_code`) |
| ContractCode | varchar2(10) | 否 | 合约代码 | (本地 `contract_code`) | ✓ |
| ContractAbbr | varchar2(50) | 是 | 合约简称 | (本地 `contract_abbr`) | ✓ |
| ContractName | varchar2(100) | 是 | 合约全称 |  | ✗ |
| ExchangeCode | number(10) | 否 | 交易所代码 | [注2] | ✓ |
| ContractType | number(10) | 是 | 合约类型 | [注3] (本 unit 过滤为 1) | ✓ |
| OptionCode | number(10) | 否 | 合约标的 / 品种代码 | [注4] (本地 `product_code`) | ✓ |
| IfReal | number(10) | 是 | 是否真实 | [注5] 1-是, 2-否, 3-测试合约 (本 unit 过滤 IfReal=1, 不再保留) | ✗ |
| ContinueContType | number(10) | 是 | 连续合约类型 | [注6] 1-主力, 2-期货指数, 3-次主力, 4-连续, 5-连一, 6-连二, 7-连三, 8-连四, 9-当月连续, 10-次月连续, 11-当季连续, 12-下季连续, 13-隔季连续 (本 unit `IfReal=1` 已排除虚拟合约, 该列实际全空) | ✗ |
| ISIN | varchar2(20) | 是 | ISIN 代码 | 仅 ~6% 合约有值 | ✗ |

#### Group: 合约单位

| 列名(官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| CMValue | number(10) | 是 | 合约乘数(数值) | [注7] (本地 `contract_multiplier`) | ✓ |
| ContractMultiplier | varchar2(50) | 是 | 交易单位/合约乘数 | (本地 `contract_multiplier_desc`) | ✓ |
| PriceUnit | varchar2(50) | 是 | 报价单位 | (本地 `price_unit`) | ✓ |
| LittlestChangeUnit | varchar2(50) | 是 | 最小变动价位 | (本地 `min_change_unit`) | ✓ |
| ChangePCTLimit | varchar2(200) | 是 | 每日涨跌幅度 | 文本描述 (如 `±4%`), 未导出 | ✗ |
| CurrencyCode | number(10) | 是 | 货币单位 | [注8] `CT_SystemConst.LB=1068` 关联, 1420-人民币元 为商品期货主流值 | ✗ |

#### Group: 合约日期

| 列名(官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| DeliveryYear | varchar2(4) | 是 | 交割年 | (本地 `delivery_year`) | ✓ |
| DeliveryMonth | varchar2(2) | 是 | 交割月 | (本地 `delivery_month`) | ✓ |
| EffectiveDate | date | 是 | 生效日期 | (本地 `effective_date`) | ✓ |
| LastTradingDate | date | 是 | 最后交易日 | (本地 `last_trading_date`) | ✓ |
| DeliveryDate | date | 是 | 交割日期 | (本地 `delivery_date`); 推荐替代 `Fut_DailyQuote.SettlementDate` (后者 2018-02-01 起停更, 见 Fut_DailyQuote [注7]) | ✓ |
| LastDeliveryDate | date | 是 | 最后交割日期 | (本地 `last_delivery_date`) | ✓ |

#### Group: 合约基础信息

| 列名(官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| DeliveryMethod | number(10) | 是 | 交割方式 | [注9] `CT_SystemConst` 关联枚举 | ✗ |
| DeliveryGrades | clob | 是 | 交割等级 | 长文本 (~47% 覆盖) | ✗ |
| InitialMarginRatio | number(9,6) | 是 | 最初交易保证金率(%) | (本地 `initial_margin_ratio`) | ✓ |
| MinMarginRatio | number(9,6) | 是 | 最低交易保证金率(%) | (本地 `min_margin_ratio`) | ✓ |
| TradingCommission | varchar2(100) | 是 | 交易手续费 | 文本描述 | ✗ |
| DeliveryCommission | varchar2(100) | 是 | 交割手续费 | 文本描述 | ✗ |
| SettPriceCode | number(10) | 是 | 结算价计算方式分类代码 |  | ✗ |
| SettPriceDesc | clob | 是 | 结算价计算方式 | 长文本 | ✗ |
| DeliSettPriceCode | number(10) | 是 | 交割结算价计算方式分类代码 |  | ✗ |
| DeliSettPriceDesc | clob | 是 | 交割结算价计算方式 | 长文本 | ✗ |
| ListBasisPrice | number(19,4) | 是 | 挂牌基准价 |  | ✗ |
| ChangePCTListPrice | number(18,10) | 是 | 挂牌价涨跌幅(%) |  | ✗ |

#### Group: 合约状态描述

| 列名(官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| ContractState | number(10) | 是 | 合约状态 | [注10] (本地 `contract_state`) | ✓ |
| ChangeReason | varchar2(200) | 是 | 变动原因 | 文本, 极稀疏 (~0.22%) | ✗ |

#### Group: 合约日期描述

| 列名(官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| ContractMonth | varchar2(100) | 是 | 合约月份 | 文本描述 | ✗ |
| ExchangeDate | varchar2(200) | 是 | 交易时间 | 文本 (如 `9:00-11:30, 13:30-15:00`) | ✗ |
| LastTradingDateDesc | varchar2(100) | 是 | 最后交易日描述 | 文本 | ✗ |
| LastTradingTimeDesc | varchar2(100) | 是 | 最后交易日交易时间描述 | 文本 | ✗ |
| DeliveryDateDesc | varchar2(100) | 是 | 交割日期描述 | 文本 | ✗ |
| LastDeliveryDateDesc | varchar2(100) | 是 | 最后交割日日期描述 | 文本 | ✗ |

#### Group: 合约概要

| 列名(官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| ContractIntroduction | clob | 是 | 合约简介 | 长文本 | ✗ |

#### Group: 表尾审计列

| 列名(官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| UpdateTime | date | 否 | 更新时间 | 聚源行更新时点 | ✗ |
| JSID | number(19) | 否 | JSID | 聚源行业务 ID | ✗ |

## 备注汇总

**Fut_ContractMain (table_id=953)**:

- **[注1] VarietyInnerCode (品种内部编码)**: 与期货品种表 `Fut_FuturesContract.ContractInnerCode` 关联得到该品种的相关信息.
- **[注2] ExchangeCode (交易所代码)**: 与 `CT_SystemConst.DM` 关联 (`LB = 1324 AND DM IN (10,11,13,15,17,20,32,33,37,38,39,40,41,43,44,51,52)`), 描述如: 10-上海期货交易所, 11-上海国际能源交易中心, 13-大连商品交易所, 15-郑州商品交易所, 17-广州期货交易所, 20-中国金融期货交易所, 32-香港期货交易所, 33-新加坡交易所, 37-伦敦金属交易所, 38-纽约商业交易所, 39-芝加哥期货交易所, 40-芝加哥商业交易所, 41-纽约期货交易所, 43-纽约商品交易所, 44-伦敦洲际交易所, 51-芝加哥国际货币市场, 52-欧洲能源交易所.
- **[注3] ContractType (合约类型)**: 与 `CT_SystemConst.DM` 关联 (`LB = 1461 AND DM NOT IN (99)`): 1-商品期货, 2-货币期货, 3-利率期货, 4-股指期货, 5-虚拟货币期货, 6-股票期货.
- **[注4] OptionCode (合约标的)**: 与 `CT_Product.ProductCode` 关联 (`ProductCategory = 326 AND ProductCode NOT IN (383)`), 含数百枚举值. 国内商品期货常用品种举例: 305-铜, 306-锡, 307-铅, 310-铝, 311-镍, 312-锌, 313-黄金, 314-白银, 315-天然橡胶, 320-燃料油, 321-聚氯乙烯, 322-PTA, 323-线型(LLDPE), 324-聚乙烯, 327-铁矿石, 330-玉米, 331-聚丙烯, 332-玉米淀粉, 334-大豆, 335-黄大豆1号, 340-黄大豆2号, 345-豆粕, 347-豆油, 348-菜籽油, 349-棕榈油, 365-强筋小麦, 371-棉花, 373-白糖, 374-玻璃, 376-甲醇, 377-油菜籽, 378-菜籽粕, 382-花生仁, 386-焦煤, 387-动力煤, 388-石油沥青, 389-棉纱, 390-鲜苹果, 391-纸浆, 392-乙二醇, 395-对二甲苯, 397-苯乙烯, 398-红枣, 410-螺纹钢, 411-线材, 413-热轧卷板, 414-焦炭, 427-鸡蛋, 429-硅铁, 430-硅锰, 441-20号胶, 442-尿素, 443-粳米, 444-不锈钢, 465-纯碱, 470-液化石油气, 472-涤纶短纤, 481-工业硅, 482-氧化铝, 483-碳酸锂, 484-丁二烯橡胶, 485-烧碱, 486-上海出口集装箱结算运价指数(欧洲), 491-瓶级聚酯切片, 492-原木, 493-多晶硅, 494-纯苯, 495-铸造铝合金, 496-丙烯, 498-胶版印刷纸. 完整字典见聚源在线文档 (含金融期货 / 海外品种数百项).
- **[注5] IfReal (是否真实)**: 与 `CT_SystemConst.DM` 关联 (`LB = 999 AND DM IN (1,2,3)`): 1-是, 2-否, 3-测试合约. 本 unit 过滤 `IfReal = 1`, 排除虚拟合约 (主力/连续/指数).
- **[注6] ContinueContType (连续合约类型)**: 与 `CT_SystemConst.DM` 关联 (`LB = 2352`): 1-主力, 2-期货指数, 3-次主力, 4-连续, 5-连一, 6-连二, 7-连三, 8-连四, 9-当月连续, 10-次月连续, 11-当季连续, 12-下季连续, 13-隔季连续. 本 unit `IfReal=1` 后该列实际全空.
- **[注7] CMValue (合约乘数数值)**: 当合约类型为股指期货时, 指一指数点的价值; 商品期货时指一手合约的价值. 大部分期货的交易单位和报价单位的计量单位一致, 但鸡蛋特例: 交易单位为 5 吨/手, 报价单位为 元(人民币)/500 千克, 因此 1 手鸡蛋的合约价值 = 10 (500 千克), 合约单位数值为 10.
- **[注8] CurrencyCode (货币单位)**: 与 `CT_SystemConst.DM` 关联 (`LB = 1068`), 商品期货国内合约主流值 1420-人民币元; 海外合约可见 1000-美元, 1100-港元, 3000-欧元, 3030-英镑, 1160-日本元 等数百枚举值.
- **[注9] DeliveryMethod (交割方式)**: 与 `CT_SystemConst.DM` 关联, 具体枚举见聚源在线文档 (官方 remark 未完整列出常量).
- **[注10] ContractState (合约状态)**: 官方 remark 未列出常量映射. 样本观测: 1-上市/可交易, 5-摘牌/到期, 9-其他. 实际使用时建议结合 `last_trading_date` 与当前日期判断.

**Fut_DailyQuote (table_id=667, 下游关联表, 不在本 unit 导出范围)** — 仅列出与本 unit 直接相关的两条:

- **[Fut_DailyQuote 注1] InnerCode (合约内部编码)**: 与 `Fut_ContractMain.ContractInnerCode` 关联得到合约基础信息.
- **[Fut_DailyQuote 注7] SettlementDate (交割日期)**: **从 2018-02-01 起该字段不再维护**, 应使用本 unit (`Fut_ContractMain.DeliveryDate`) 中的 `delivery_date`.

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
