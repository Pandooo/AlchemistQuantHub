# 期货相关表映射

## 分类: 期货数据库 (id: 110)

| 子分类 | ID | 说明 |
|--------|-----|------|
| 期货基本资料 | 212 | 标准合约、实际合约信息 |
| 期货行情 | 213 | 日高开低收、成交量额 (国内+海外) |
| 期货交易统计 | 214 | 按品种/合约/会员的成交持仓统计 |
| 期货公告 | 23802 | 交易所公告 |

---

## 1. 仓单与库存

### Fut_WRStatByOption — 期货仓单统计_按品种
- **表 ID**: 960
- **用途**: 国内四大商品期货交易所按品种的日度仓单数据和上期所周度库存数据
- **数据范围**: 2005年至今
- **更新频率**: 日更新 + 周更新
- **来源**: 上海期货交易所、上海国际能源交易中心、大连商品交易所、郑州商品交易所
- **编码体系**: 使用 `OptionCode` (品种代码，关联 CT_Product)，**不走 SecuMain**

#### 核心字段

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| VarietyInnerCode | 品种内部编码 | number(10) | 品种唯一标识 |
| EndDate | 截止日期 | date | 数据日期 |
| ExchangeCode | 交易所 | number(10) | LB=1324: 10=上期所, 11=能源中心, 13=大商所, 15=郑商所 |
| ReportPeriod | 数据统计期间 | number(10) | LB=1074: 5=日, 6=周 |
| OptionCode | 品种代码 | number(10) | 关联 CT_Product (ProductCategory=326) |
| OptionName | 品种名称 | varchar2(20) | 如: 铜、铝、锌、黄金、天然橡胶等 |
| UnitCode | 单位代码 | number(10) | LB=102: 8=千克, 12=吨, 24=张, 31=手, 33=桶 |
| UnitName | 单位名称 | varchar2(20) | |

**仓单数据**:

| 字段 | 中文名 | 类型 |
|------|--------|------|
| WRQPrior | 上期仓单量 | number(18,4) |
| WRQIncrease | 仓单增加量 | number(18,4) |
| WRQWriteOff | 仓单注销量 | number(18,4) |
| WRQCurrent | 本期仓单量 | number(18,4) |
| WRQPrediction | 有效预报量 | number(18,4) |

**库存数据**:

| 字段 | 中文名 | 类型 |
|------|--------|------|
| StockPrior | 上期库存小计 | number(18,4) |
| StockCurrent | 本期库存小计 | number(18,4) |
| AvailableStockPrior | 上期可用库容量 | number(18,4) |
| AvailableStockCurrent | 本期可用库容量 | number(18,4) |

#### 常量解码

- **ExchangeCode** → `CT_SystemConst` (LB=1324): 10=上海期货交易所, 11=上海国际能源交易中心, 13=大连商品交易所, 15=郑州商品交易所
- **ReportPeriod** → `CT_SystemConst` (LB=1074): 5=日, 6=周
- **OptionCode** → `CT_Product` (ProductCategory=326): 305=铜, 306=锡, 307=铅, 310=铝, 311=镍, 312=锌, 313=黄金, 314=白银, 315=天然橡胶 等
- **UnitCode** → `CT_SystemConst` (LB=102): 8=千克, 12=吨, 24=张, 31=手, 33=桶

#### 关联依赖

无需 JOIN SecuMain。品种通过 `OptionCode` 关联 `CT_Product`，SQL 中已通过 `CT_SystemConst` 解码交易所和统计期间。

---

## 2. 交易统计 (备用)

### Fut_TradeStat — 期货交易统计 (表 ID: 668)
- **用途**: 各交易所月末成交量、成交额、持仓量统计（含当月和累计）
- **数据范围**: 待确认

### Fut_TradeStatByContract — 期货交易统计_按交易合约 (表 ID: 958)
- **用途**: 按合约维度的成交量、成交额、持仓量 (月/周)
- **数据范围**: 2002年至今

### Fut_MemberRankByContract — 期货会员交易排名_按交易合约 (表 ID: 959)
- **用途**: 按合约维度的日度成交量/持买单/持卖单排名
- **数据范围**: 2002年至今
- **核心字段**: EndDate / ExchangeCode / ContractInnerCode / ContractCode / ReportPeriod(5=日) / RankNumber / MemberAbbr / MemberCode / IndicatorCode(1=成交量/3=持买仓量/4=持卖仓量) / IndicatorVolume / ChangeVolume
- **股指期货筛选**: ExchangeCode=20 (CFFEX) + IndicatorCode IN (3, 4) + ReportPeriod=5 + RankNumber<=20
- **对接数据集**: `cn_eq_fut_member_rank`

---

## 3. 金融期货行情

### Fut_TradingQuote — 金融期货每日行情 (表 ID: 957)
- **用途**: 股指期货、国债期货日行情数据 (OHLCV + 结算价 + 基差)
- **数据范围**: 2010年至今 (CFFEX)
- **核心字段**: ContractInnerCode / TradingDay / ContractCode / ExchangeCode / OptionCode(标的InnerCode) / SeriesFlag(1=当月/2=下月/3=隔季/4=下季) / MainContractMark(1=主力) / OHLC + SettlePrice / TurnoverVolume / OpenInterest / BasisValue / BasisAnnualYield
- **OptionCode 对应**: 46=上证50指数 / 3145=沪深300指数 / 4978=中证500指数 / 39144=中证1000指数
- **股指期货筛选**: ExchangeCode=20 + OptionCode IN (46, 3145, 4978, 39144)
- **对接数据集**: `cn_eq_fut_quote_1d`

---

## 4. 期权

### Opt_DailyQuote — 期权每日行情 (表 ID: 891)
- **用途**: SSE/SZSE ETF期权 + 商品期货期权 + CFFEX股指期权 日行情
- **数据范围**: 2015年至今
- **核心字段**: InnerCode(合约内部码) / TradingDate / ClosePrice / SettlePrice / Volume / OpenInterest / ImpliedVolatility
- **关联**: InnerCode → Opt_OptionContract.InnerCode 获取合约信息

### Opt_OptionContract — 期权合约基本信息 (表 ID: 887)
- **用途**: 期权合约静态信息快照 (行权价/到期日/标的/执行方式)
- **数据范围**: 2013年至今
- **核心字段**: InnerCode / TradingCode(合约交易代码) / ULAInnerCode(标的内部码) / ULAType(1=个股/2=ETF/3=商品期货/4=股指) / ContractType(2=认购/3=认沽) / ExerciseStyle(10=欧式/20=美式) / StrikePrice / ExpirationDate / DelistingDate / IfReal(1=真实)
- **ETF/股指期权筛选**: ULAType IN (2, 4) + IfReal=1
- **标的关联**: ULAInnerCode → SecuMain.InnerCode (ULAType=1/2/4时)
- **对接数据集**: `cn_eq_opt_quote_1d` / `cn_eq_opt_greeks_1d`

### Opt_DailyGreeks — 期权每日风险指标 (表 ID: 893)
- **用途**: 交易所发布的盘后原生希腊字母 (Delta/Gamma/Vega/Theta/Rho), 避免策略端 BSM 反算 Delta 的误差复合
- **数据范围**: 2015年至今
- **核心字段**: InnerCode / TradingDate / TradingCode / ContractAbbr / Delta / Theta / Gamma / Vega / Rho
- **覆盖**:
  - ETF 期权 (ULAType=2): SSE/SZSE 全 5 希腊字母
  - 股指期权 (ULAType=4): CFFEX IO/HO/MO 全 5 希腊字母
  - 商品期权 (ULAType=3): 仅 Delta, 其余 NULL — 故本管线过滤不搬
- **限制**: **无 ImpliedVolatility 字段** — IV 仍需本地 BSM 反算
- **关联**: InnerCode → Opt_OptionContract.InnerCode 获取 StrikePrice/ExpirationDate/ULAInnerCode
- **对接数据集**: `cn_eq_opt_greeks_1d`

### Opt_ULAContract — 期权品种 (表 ID: 886)
- **用途**: 期权品种静态信息 (合约单位/到期月份描述等)
- **数据范围**: 2013年至今
- **关联**: Opt_OptionContract.VarietyULAInnerCode → Opt_ULAContract.ULAInnerCode
