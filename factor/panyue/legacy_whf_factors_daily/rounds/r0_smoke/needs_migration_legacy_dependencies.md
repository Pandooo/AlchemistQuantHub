# needs_migration 旧依赖追溯

生成日期: 2026-06-07

范围: `factor_inventory.csv` 中 `replication_status == needs_migration` 的 26 个 F2 因子。

目标: 不再继续用近似数据拟合 smoke；优先把无法迁移因子的旧数据库名、旧表名、旧文件路径和关键字段追出来，供后续人工找回旧数据核实。

## 全局旧数据入口

| 旧逻辑名 | 旧本地落地路径 | 旧库连接 | 旧源表 | 说明 |
|---|---|---|---|---|
| Wind 日行情 | `zipline_root()/Data/Wind/AShare/AShareEODPrices/data/{dt}.csv` | `wind/wind@wind_new` | `AShareEODPrices` | 由 `AShareEODPricesDumper` 导出；常用字段 `S_DQ_OPEN`, `S_DQ_CLOSE`, `S_DQ_PRECLOSE`, `S_DQ_VOLUME`, `S_DQ_AMOUNT`, `S_DQ_PCTCHANGE`, `S_DQ_AVGPRICE`, `S_DQ_ADJFACTOR`。 |
| Wind 日衍生指标 | `zipline_root()/Data/Wind/AShare/AShareEODDerivativeIndicator/data/{dt}.csv` | `wind/wind@wind_new` | `AShareEODDerivativeIndicator` | 由 `AShareEODDerivativeIndicatorDumper` 导出；旧 dumper 使用 `TRADE_DT = dt - 1 calendar day` 并落到前一交易日标签；常用字段 `TOT_SHR_TODAY`, `FLOAT_A_SHR_TODAY`, `S_VAL_MV`, `S_DQ_TURN`, `S_DQ_FREETURNOVER`。 |
| Wind 正式财报 `Income` | `zipline_root()/Data/Wind/AShare/AShareIncome/data/Q{Q}/{dt}.csv` | `wind/wind@wind_new` | `AShareIncome` | `AShareReportDataDumper(dbName="Income")`，普通口径 `STATEMENT_TYPE in (408001000, 408005000)`；`IncomeAdjusted` 使用 `STATEMENT_TYPE in (408004000, 408050000)`。 |
| Wind 资产负债表 `BalanceSheet` | `zipline_root()/Data/Wind/AShare/AShareBalanceSheet/data/Q{Q}/{dt}.csv` | `wind/wind@wind_new` | `AShareBalanceSheet` | 同 `AShareReportDataDumper`。 |
| Wind 现金流量表 `CashFlow` | `zipline_root()/Data/Wind/AShare/AShareCashFlow/data/Q{Q}/{dt}.csv` | `wind/wind@wind_new` | `AShareCashFlow` | 同 `AShareReportDataDumper`。 |
| 业绩快报 `ExpressNP/ExpressOR/ExpressOP` | `zipline_root()/Data/Wind/AShare/AShareExpress{NP,OR,OP}/data/Q{Q}/{dt}.csv` | `wind/wind@wind_new` | `AShareProfitExpress` + `AShareIncome` | `AShareProfitExpressDumper` 先取快报，再 concat 正式财报；`NP=NET_PROFIT_EXCL_MIN_INT_INC`, `OR=OPER_REV`, `OP=OPER_PROFIT`。 |
| 业绩预告混合源 `NoticeNPMin` | `zipline_root()/Data/Wind/AShare/AShareNoticeNPMin/data/Q{Q}/{dt}.csv` | `wind/wind@wind_new` | `AShareProfitNotice` + `AShareProfitExpress` + `AShareIncome` | `AShareProfitNoticeDumper(column="S_PROFITNOTICE_NETPROFITMIN")`；plain 口径用预告净利下限，快报和正式财报参与排序覆盖。 |
| 业绩预告调整源 `NoticeNPMinAdjusted` | `zipline_root()/Data/Wind/AShare/AShareNoticeNPMinAdjusted/data/Q{Q}/{dt}.csv` | `wind/wind@wind_new` | `AShareProfitNotice` + `AShareProfitExpress` + `AShareIncome` | `AShareProfitNoticeDumper(column="S_PROFITNOTICE_NET_PARENT_FIRM", data_type="Adjusted")`。 |
| Wind 研发费用专表 | `/data1/zipline_root/Data/Wind/AShare/AShareRDExpenseIndicator/data/{dt}.pkl` | `wind/wind@wind_new` | `AShareFinancialIndicator` | 由 `AShareRDExpenseIndicatorDumper` 导出字段 `RD_EXPENSE`, `S_FA_GRPS`。 |
| GoGoal 一致预期 | `zipline_root()/Data/Gogoal/ConForecastSTK/data/{dt}.pkl` | `GOGOAL2/Gogoal2_12345$@hqdb_19c` | `con_forecast_stk` | `ConForecastSTKDumper` 按 `con_date = dt` 导出。 |
| GoGoal 研报预测明细 | `zipline_root()/Data/Gogoal/RptForecastSTK/data/{dt}.pkl` | `GOGOAL2/Gogoal2_12345$@hqdb_19c` | `rpt_forecast_stk` | `RptForecastSTKDumper` 使用 `entrytime <= next_session(T) 09:00:00` 和近 730 天 `create_date`。 |
| GoGoal EPS 调整明细 | 旧因子代码直接 SQL 查询，无单独 dumper 文件命中 | `GOGOAL2/Gogoal2_12345$@hqdb_19c` | `rpt_earnings_adjust` | `PEPS_ADJUST_RETURN_3M` 直接查询，依赖 `ENTRYTIME <= next_session(T) 09:00:00`。 |
| 自定义 UEPERC pickle | `/data1/zipline_root/Data/CustomData/UEPERC.pickle` | `wind/wind@wind_new` + `GOGOAL2/Gogoal2_12345$@hqdb_19c` | `AShareIncome`, `AShareProfitExpress`, `AShareProfitNotice`, `rpt_forecast_stk` | `custom_dumpers/dumpers_ueperc.py` 生成，旧 factor 只读 pickle。 |
| HMD 1min KLine | `/data1/zipline_root/Data/HMD/MinuteData/Stock/data/{dt}.pkl` | HMD HTTP API | `hmd/getMDKLine` 或 `hmd_ty/getMDKLine` | 旧文件含 `date,time,open,high,low,close,volume,turnover,match_item,stock_code`。 |
| 本地旧 factor 输出 | `/data/Factor/{factor}/data/{dt}.csv` 或 `/data1/Factor_night/{factor}/data/{dt}.csv` | 本地文件 | 无表 | 用于 legacy-name 或模型类输出追溯；`get_factor_data()` 默认读 `/data/Factor`。 |

## 26 个待迁移因子旧依赖

| 因子 | 旧代码入口 | 旧数据入口 | 旧库 / 表 | 关键字段或备注 |
|---|---|---|---|---|
| `EBEV_SLHTZB` | `value.EBEV -> earning.EBITDA -> size.EV` | `AShareIncome`, `AShareCashFlow`, `AShareBalanceSheet`, `AShareEODPrices`, `AShareEODDerivativeIndicator` | Wind `AShareIncome`, `AShareCashFlow`, `AShareBalanceSheet`, `AShareEODPrices`, `AShareEODDerivativeIndicator` | numerator: `TOT_PROFIT`, `LESS_INT_EXP`, `DEPR_FA_COGA_DPBA`, `AMORT_INTANG_ASSETS`, `AMORT_LT_DEFERRED_EXP`; denominator EV: `S_DQ_CLOSE`, `TOT_SHR_TODAY`, `ST_BORROW`, `BORROW_CENTRAL_BANK`, `NON_CUR_LIAB_DUE_WITHIN_1Y`, `LT_BORROW`, `ST_BONDS_PAYABLE`, `BONDS_PAYABLE`, `MINORITY_INT`, `MONETARY_CAP`。 |
| `EBITEV_SLHTZB` | `value.EBITEV -> earning.EBIT -> size.EV` | 同 `EBEV` | 同 `EBEV` | numerator: `TTM(TOT_PROFIT) + TTM(LESS_INT_EXP)`；denominator 同 EV。 |
| `EP_Q_FAST_SLHTZB` | `value.EP_Q_FAST` | `AShareNoticeNPMin`, `AShareEODPrices`, `AShareEODDerivativeIndicator` | Wind `AShareProfitNotice`, `AShareProfitExpress`, `AShareIncome`, `AShareEODPrices`, `AShareEODDerivativeIndicator` | `Data_Q(NoticeNPMin, NET_PROFIT_EXCL_MIN_INT_INC, Q0) / TVALUE`。 |
| `HF_PRICE_SPIKE_MOMENT_STD_5_SLHTZB` | `high_frequency.HF_PRICE_SPIKE_MOMENT_STD_5` | HMD 1min pkl | HMD `getMDKLine` HTTP API | 读 `/data1/zipline_root/Data/HMD/MinuteData/Stock/data/{dt}.pkl`；字段 `time, close, volume, turnover` 等；旧公式使用 `93500:145500` 附近窗口和未来 5 分钟波动。 |
| `HF_VOL_PERIOD_MEAN_5_SLHTZB` | `high_frequency.HF_VOL_PERIOD_MEAN_5` | HMD 1min pkl | HMD `getMDKLine` HTTP API | 同 HMD；核心字段 `time, high, low, close`；旧窗口 `94000 < time < 144000`。 |
| `HF_VOL_PERIOD_STD_5_SLHTZB` | `high_frequency.HF_VOL_PERIOD_STD_5` | HMD 1min pkl | HMD `getMDKLine` HTTP API | 同 `HF_VOL_PERIOD_MEAN_5`。 |
| `NP_EX_TTM_ACCL_SLHTZB` | `growth.NP_EX_TTM_ACCL` | `AShareIncome` / `AShareIncomeAdjusted` | Wind `AShareIncome` | `TTM(Income, NET_PROFIT_AFTER_DED_NR_LP, Q0..Q3)` 后做四点二次项回归加速度。 |
| `NP_Q_G_YOY_FAST_SLHTZB` | `growth.NP_Q_G_YOY_FAST` | `AShareNoticeNPMin` | Wind `AShareProfitNotice`, `AShareProfitExpress`, `AShareIncome` | `Growth_Q_YOY(NoticeNPMin, NET_PROFIT_EXCL_MIN_INT_INC, Q0)`。 |
| `NP_TTM_G_ZSCORE_FAST_SLHTZB` | `growth.NP_TTM_G_ZSCORE_FAST` | `AShareNoticeNPMin` | Wind `AShareProfitNotice`, `AShareProfitExpress`, `AShareIncome` | 9 个季度 `TTM(NoticeNPMin, NET_PROFIT_EXCL_MIN_INT_INC)` 的 TTM 增速 zscore。 |
| `PEPS_ADJUST_RETURN_3M_SLHTZB` | `consensus_forecast.PEPS_ADJUST_RETURN_3M` | GoGoal SQL + Wind `AShareIncome` | GoGoal `rpt_earnings_adjust`; Wind `AShareIncome` | GoGoal 字段 `REPORT_ID, STOCK_CODE, ORGAN_ID, REPORT_YEAR, CURRENT_CREATE_DATE, PREVIOUS_CREATE_DATE, CURRENT_FORECAST_EPS, PREVIOUS_FORECAST_EPS, ENTRYTIME`；Wind 用 `AShareIncome.REPORT_PERIOD` 过滤已披露报告期。 |
| `RDExpenseDividedByGrossRevenue_SLHTZB` | `others.RDExpenseDividedByGrossRevenue` | `AShareRDExpenseIndicator`, `AShareEODDerivativeIndicator` | Wind `AShareFinancialIndicator`, `AShareEODDerivativeIndicator` | `AShareFinancialIndicator` 字段 `RD_EXPENSE, S_FA_GRPS`; 再除以 `TOT_SHR_TODAY * 10000`。 |
| `REC_TO_PAY_SLHTZB` | `quality.REC_TO_PAY` | `AShareBalanceSheet` / `AShareBalanceSheetAdjusted` | Wind `AShareBalanceSheet` | `NOTES_RCV + ACCT_RCV + PREPAY` 除以 `NOTES_PAYABLE + ACCT_PAYABLE + ADV_FROM_CUST`。 |
| `ROA_Q_DELTA` | `growth.ROA_Q_DELTA` 或旧本地 factor 输出 | `AShareIncome`, `AShareBalanceSheet`; 另需查 `/data/Factor/ROA_Q_DELTA` | Wind `AShareIncome`, `AShareBalanceSheet`; 本地文件无表 | 代码级公式为 `Growth_Ratio_Q_DELTA(Income.NET_PROFIT_EXCL_MIN_INT_INC / BalanceSheet.TOT_ASSETS)`；无后缀 smoke 与 `_SLHTZB` 不一致，需优先查旧 `/data/Factor/ROA_Q_DELTA` 或 `FactorList_New`。 |
| `ROA_Q_DELTA_FAST_SLHTZB` | `growth.ROA_Q_DELTA_FAST` | `AShareNoticeNPMin`, `AShareBalanceSheet` | Wind `AShareProfitNotice`, `AShareProfitExpress`, `AShareIncome`, `AShareBalanceSheet` | `Growth_Ratio_Q_DELTA(NoticeNPMin.NET_PROFIT_EXCL_MIN_INT_INC / BalanceSheet.TOT_ASSETS)`。 |
| `ROA_Q_DELTA_SLHTZB` | `growth.ROA_Q_DELTA` | `AShareIncome`, `AShareBalanceSheet` | Wind `AShareIncome`, `AShareBalanceSheet` | `Growth_Ratio_Q_DELTA(Income.NET_PROFIT_EXCL_MIN_INT_INC / BalanceSheet.TOT_ASSETS)`。 |
| `ROA_Q_FAST_SLHTZB` | `quality.ROA_Q_FAST` | `AShareNoticeNPMin`, `AShareBalanceSheet` | Wind `AShareProfitNotice`, `AShareProfitExpress`, `AShareIncome`, `AShareBalanceSheet` | `Data_Q(NoticeNPMin.NET_PROFIT_EXCL_MIN_INT_INC) / nanmean(TOT_ASSETS Q0,Q1)`。 |
| `ROA_Q_G_YOY_FAST_SLHTZB` | `growth.ROA_Q_G_YOY_FAST` | `AShareNoticeNPMin`, `AShareBalanceSheet` | Wind `AShareProfitNotice`, `AShareProfitExpress`, `AShareIncome`, `AShareBalanceSheet` | `Growth_Ratio_Q_YOY(NoticeNPMin.NET_PROFIT_EXCL_MIN_INT_INC / BalanceSheet.TOT_ASSETS)`。 |
| `ROE_Q_DELTA` | `growth.ROE_Q_DELTA` 或旧本地 factor 输出 | `AShareIncome`, `AShareBalanceSheet`; 已有线索 `/data/Factor/ROE_Q_DELTA/data/{dt}.csv` | Wind `AShareIncome`, `AShareBalanceSheet`; 本地文件无表 | 代码级公式为 `Growth_Ratio_Q_DELTA(Income.NET_PROFIT_EXCL_MIN_INT_INC / BalanceSheet.TOT_SHRHLDR_EQY_EXCL_MIN_INT)`；无后缀 smoke 不等于 `_SLHTZB`，此前 inventory 记录仅追到本地 factor 输出路径。 |
| `SALE_G_YOY_FAST_SLHTZB` | `growth.SALE_G_YOY_FAST` | `AShareExpressOR` | Wind `AShareProfitExpress`, `AShareIncome` | `Growth_YOY(ExpressOR.OPER_REV, Q0)`。 |
| `SALE_G_YOY_SLHTZB` | `growth.SALE_G_YOY` | `AShareIncome` / `AShareIncomeAdjusted` | Wind `AShareIncome` | `Growth_YOY(Income.OPER_REV, Q0)`。 |
| `SALE_Q_G_YOY_FAST_SLHTZB` | `growth.SALE_Q_G_YOY_FAST` | `AShareExpressOR` | Wind `AShareProfitExpress`, `AShareIncome` | `Growth_Q_YOY(ExpressOR.OPER_REV, Q0)`。 |
| `SALE_Q_G_YOY_SLHTZB` | `growth.SALE_Q_G_YOY` | `AShareIncome` / `AShareIncomeAdjusted` | Wind `AShareIncome` | `Growth_Q_YOY(Income.OPER_REV, Q0)`。 |
| `SUE0_NP_MIN_SLHTZB` | `earning_surprise.SUE0_NP_MIN` | `AShareNoticeNPMin` | Wind `AShareProfitNotice`, `AShareProfitExpress`, `AShareIncome` | 9 个季度 `Delta_Q_YOY(NoticeNPMin.NET_PROFIT_EXCL_MIN_INT_INC)` 的标准化意外净利。 |
| `UEPERC` | `consensus_forecast.UEPERC` | `/data1/zipline_root/Data/CustomData/UEPERC.pickle` | GoGoal `rpt_forecast_stk`; Wind `AShareIncome`, `AShareProfitExpress`, `AShareProfitNotice` | pickle 由 `custom_dumpers/dumpers_ueperc.py` 生成；预测端用 `REPORT_ID, ORGAN_ID, REPORT_YEAR, FORECAST_NP, CREATE_DATE, ENTRYTIME`。无后缀 smoke 不等于 `_SLHTZB`。 |
| `UEPERC_SLHTZB` | `consensus_forecast.UEPERC` | 同 `UEPERC` | 同 `UEPERC` | 同一旧类，但 F2 smoke 与无后缀 `UEPERC` 不一致，需分别找旧输出/旧 pickle 截面。 |
| `VOLUME_MOMENTUM_SLHTZB` | `technical.VOLUME_MOMENTUM` | `AShareEODPrices`, `AShareEODDerivativeIndicator`, `ValidPricePool` | Wind `AShareEODPrices`, `AShareEODDerivativeIndicator` | 使用 `TURNOVER = S_DQ_VOLUME / (FLOAT_A_SHR_TODAY * 10000)`, `S_DQ_OPEN`, `S_DQ_CLOSE`, `S_DQ_PRECLOSE`；`ValidPricePool` 也来自 `AShareEODPrices` 的涨跌停/成交量过滤。 |

## 后续人工核查优先级

1. 先找 Wind 日切文件或源表导出: `AShareNoticeNPMin`, `AShareExpressOR`, `AShareIncome`, `AShareBalanceSheet`, `AShareCashFlow`, `AShareRDExpenseIndicator`。
2. GoGoal 明细优先补 `ENTRYTIME`: `rpt_earnings_adjust` 和 `rpt_forecast_stk`。当前 AQH raw 缺 `ENTRYTIME` 是 PEPS/UEPERC 复原失败的关键风险。
3. 高频因子优先找旧 HMD pkl 原值: `/data1/zipline_root/Data/HMD/MinuteData/Stock/data/{dt}.pkl`，不要只比当前 manual 1min 源。
4. 无后缀 legacy-name (`ROA_Q_DELTA`, `ROE_Q_DELTA`, `UEPERC`) 需要查旧本地 factor 输出和 `FactorList_New`，不能用 `_SLHTZB` 公式替代。
