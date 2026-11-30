"""定版口径常量 (唯一定义处)。

事实源: 研究项目 style_index_monitor 的 SPEC (版本 1.11.0, 六风格定版) 与其现行生成链
(r7_adopted → r12a/r12b → r13 → r15, 指数引擎含规模下限)。本模块只登记**定版后的生产口径**,
研究过程里的候选池、评估判据、对照方案一律不搬。每个常量注明出处的 SPEC 节号
(下文 "SPEC" 均指 style_index_monitor/SPEC.md; "总课题 SPEC" 指 macro_style_framework/SPEC.md)。

改动本文件 = 改风格定义, 必须先改研究 SPEC 并经用户裁定。
"""

from __future__ import annotations

# ════════════════════════ 样本与股票范围 ════════════════════════
#: 第一个信号月末 (SPEC.3 样本期: 信号月末 2009-12 起)
SIG_START = "2009-12-01"
#: 面板装载起点 (行情、滚动窗口的预热期; style_lib.LOAD_START)
LOAD_START = "2009-06-01"
#: 「上市满多少个交易日」的计数起点 (style_lib.build_cache: 后复权收盘价从 2000-01-01 起累计有值天数)
LISTED_COUNT_START = "2000-01-01"
#: 股票范围: 上市满 120 个交易日、非 ST、信号日不停牌且有成交、流通市值 > 0 (SPEC.3 股票域)
MIN_LISTED_DAYS = 120
#: 取月末值时允许沿用最近值的交易日数 (SPEC.4.45「沿用最近值的容忍天数按交易日执行」); 个别特征另设
FFILL_LIMIT = 5

# ════════════════════════ 特征预处理与合成 ════════════════════════
#: 去极值: 中位数 ± 3 倍绝对中位差 (SPEC.3 去极值 [Barra])
WINSOR_MAD = 3.0
#: 特征权重 ∝ 过去 36 个月的截面解释力 (SPEC.4.13 / 4.16; r6_gap_features.WIN)
WEIGHT_WINDOW = 36
#: 解释力窗口至少要有多少个月才按解释力加权, 不足则池内等权 (r6_gap_features.w_p1)
WEIGHT_MIN_MONTHS = 12
#: 风格内至少多少比例的特征有值才合成 (第四轮合成规则: 至少 1/3; r6_gap_features.pooled)
POOL_MIN_FRAC_DEN = 3
#: 0/1 特征: 绝对中位差为 0, 只做标准化不去极值 (style_lib.style_scores)
BINARY_KEYS = ("M4", "L9")

# ════════════════════════ 风格指数 ════════════════════════
#: 每个风格取可选池只数的 10%, 至少 20 只 (SPEC.3 风格指数; SPEC.4.49)
TOP_PCT = 0.10
MIN_PICKS = 20
#: 规模下限: 可投股票按流通市值从大到小累计覆盖 97.5% (SPEC.4.47 定义 / SPEC.4.49 裁定替换现行指数)
POOL_COVER = 0.975
#: 成分加权: 流通市值平方根 (SPEC.3 风格指数)
WEIGHTING = "sqrt_mv"
#: 单边综合费率千 1.5 (项目铁律 P13; 总课题 SPEC.4.100 / style_index_net.C1)
#: 扣费口径照搬 style_index_net.build_index: 换仓日收益 × (1 − 2 × 单边换手 × 费率), 记在新持有段第一天;
#: 单边换手 = ½ Σ|期初权重 − 上期期末漂移权重|, 首期记 1 (即首期扣 2 × 千 1.5)。
SINGLE_SIDE_COST = 0.0015

# ════════════════════════ 风格清单 ════════════════════════
STYLES = ("lvd", "micro", "valq", "growth", "nation", "big")
STYLE_CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长", "nation": "国家", "big": "大市值"}

# ════════════════════════ 特征池 (顺序即合成顺序, 不得调换) ════════════════════════
#: 低波红利 11 个、小微 6 个、成长 12 个 (SPEC.4.16 现行采用版 = pool.POOL_ADOPTED; 小微 M6/M8 自建 SPEC.4.50–4.51)
POOL = {
    "lvd": ("L1", "L7", "L2", "L3", "L4", "L5", "L6", "L8", "L10", "L13", "L9"),
    "micro": ("M1", "M2", "M3", "M4", "M6", "M8"),
    "growth": ("G1", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G12", "G13", "G15"),
    #: 价值 11 个 (SPEC.4.31–4.32 现行采用版第三版 = value_lib.POOL_V3); 银行与非银金融不参与 (SPEC.4.30)
    "valq": ("V1", "V2", "V3", "V4", "V7", "V8", "V9", "V12", "V13n", "V15", "V16"),
}
#: 特征方向 (由经济含义固定; style_lib.DESC_SIGN + pool.SIGN_NEW + value_lib.NEW_SIGN)
SIGN = {
    "L1": 1, "L2": -1, "L3": -1, "L4": -1, "L5": 1, "L6": 1, "L7": 1, "L8": 1, "L9": 1, "L10": 1, "L13": -1,
    "M1": -1, "M2": -1, "M3": 1, "M4": 1, "M6": 1, "M8": 1,
    "V1": 1, "V2": 1, "V3": 1, "V4": 1, "V7": -1, "V8": 1, "V9": -1, "V12": 1, "V13n": 1, "V15": -1, "V16": 1,
    "G1": 1, "G3": 1, "G4": 1, "G5": 1, "G6": 1, "G7": 1, "G8": 1, "G9": 1, "G10": 1, "G12": 1, "G13": 1, "G15": 1,
}
#: 同一份原始数据在两个风格里方向相反: 小微的「残差波动」M3 取低波红利的 L2 (style_lib.get_desc)
ALIAS = {"M3": "L2"}
FEATURE_CN = {
    "L1": "股息率", "L2": "残差波动", "L3": "Beta", "L4": "盈利波动", "L5": "净资产增长稳定性", "L6": "分红比率", "L7": "预期股息率",
    "L8": "大市值", "L9": "第一大股东国有", "L10": "分红持续性", "L13": "低换手",
    "M1": "流通市值", "M2": "成交额", "M3": "残差波动", "M4": "无分析师覆盖", "M6": "非流动性", "M8": "散户交易占比",
    "V1": "ROE", "V2": "毛利率", "V3": "ROE稳定性", "V4": "投入资本回报率", "V7": "带息负债占比", "V8": "资产毛利率", "V9": "重资产占比",
    "V12": "预收款占比", "V13n": "类现金资产占比(货币资金÷总资产)", "V15": "毛利率波动", "V16": "自由现金流占总资产",
    "G1": "Barra成长", "G3": "总资产同比", "G4": "预期净利增速", "G5": "收入增速", "G6": "收入五年增长", "G7": "研发强度",
    "G8": "在建工程占比", "G9": "预期收入增速", "G10": "净利增速", "G12": "预期净利三个月变化", "G13": "盈利加速", "G15": "下一年度预期净利增速",
    "N1": "境外收入规模", "N2": "占用上下游资金净额", "N3": "占用上下游资金占收入",
}

# ════════════════════════ 行业口径 ════════════════════════
#: 申万一级金融业: 银行、非银金融、金融服务(旧) —— 不参与价值打分 (SPEC.4.30; value_lib.FIN)
FIN_INDUSTRIES = (801780, 801790, 801190)
#: 国家风格的制造业范围 (SPEC.4.33; nation_lib.MANU, 含对应旧分类代码)
MANUFACTURING = (801080, 801730, 801890, 801880, 801110, 801030, 801140, 801130, 801740, 801770, 801150, 801050,
                 801040, 801710, 801070, 801090, 801100, 801060)
#: 行业取月末值时沿用最近值的容忍行数 (style_lib.build_cache: _at(sw, sig, cols, 400))
INDUSTRY_FFILL_LIMIT = 400

# ════════════════════════ 数据来源 (matrix 名) ════════════════════════
RQ, GD = "ricequant_cn_eq_stock_", "gild_cn_eq_stock_"
MX_CLOSE_ADJ = RQ + "quote_1d_close_adj"
MX_TURNOVER = RQ + "quote_1d_total_turnover"
MX_SUSPENDED = RQ + "quote_1d_suspended"
MX_ST = "ricequant_cn_cs_st"
MX_NEG_MV = GD + "valuation_1d_negotiablemv"
MX_TOTAL_MV = GD + "valuation_1d_totalmv"
MX_DIV_YIELD = RQ + "valuation_1d_dividend_yield_ttm"
MX_SW1 = RQ + "industry_sw1_firstindustrycode"
#: 只用到 5 个 Barra 暴露: 规模 (L8/M1/大市值)、Beta (L3)、残差波动 (L2/M3)、流动性 (L13)、成长 (G1)
BARRA_USED = ("size", "beta", "residual_volatility", "liquidity", "growth")
MX_BARRA = "mkt_cn_eq_stock_barra_cne5_1d_{}"
MX_CAPFLOW = GD + "capflow_1d_{side}_value_{size}"

#: 延伸模式的来源接替 (SPEC.4.45 接替表): 只在旧来源最后一个有值日之后生效 (style_lib.SPLICE_*)
SPLICE_DAILY = {
    MX_NEG_MV: RQ + "valuation_1d_a_share_market_val_in_circulation",
    MX_TOTAL_MV: RQ + "valuation_1d_market_cap",
    GD + "valuation_1d_pb": RQ + "valuation_1d_pb_ratio_lf",
    **{MX_BARRA.format(k): RQ + f"risk_style_1d_{k}" for k in
       ("size", "beta", "momentum", "residual_volatility", "non_linear_size", "book_to_price", "liquidity",
        "earnings_yield", "growth", "leverage")},
}
SPLICE_PIT = {
    GD + "fininfo_cf_pit_netoperatecashflow": RQ + "fin_cf_all_cash_flow_from_operating_activities",
    GD + "fininfo_cf_pit_fixintanotherassetacquicash": RQ + "fin_cf_all_cash_paid_for_asset",
}
#: 标准因子得分 → (接替 matrix, 变换): "level" 直接取值; "chg60" 取 60 个交易日变化率
SPLICE_SCORE = {
    "forecast_np_yoy_fy1": (RQ + "consensus_comp_1d_con_net_profit_growth_ratio_t1", "level"),
    "forecast_np_yoy_fy2": (RQ + "consensus_comp_1d_con_net_profit_growth_ratio_t2", "level"),
    "forecast_op_yoy_fy1": (RQ + "consensus_comp_1d_con_operating_revenue_growth_ratio_t1", "level"),
    "con_forecast_np_3mchg": (RQ + "consensus_comp_1d_con_net_profit_ftm", "chg60"),
}
#: 由标准因子得分直接取的特征 → (标准因子代码, 沿用最近值的容忍交易日数) (style_lib.build_cache / add_pool_descriptors)
FACTOR_FEATURES = {
    "L6": ("div_ratio2", 5), "L7": ("expected_dividend_yield", 25),
    "V1": ("roe_ttm", 5), "V2": ("gpm_ttm", 5), "V3": ("roe_rank_stb_3y", 5), "V4": ("roic_ttm", 5),
    "V7": ("idoa", 5), "V9": ("fix_const_in_prog", 5), "V12": ("advooper", 5), "V15": ("gpm_ttm_yoy", 5),
    "G4": ("forecast_np_yoy_fy1", 5), "G5": ("op_ttm_yoy", 5), "G9": ("forecast_op_yoy_fy1", 5), "G10": ("np_ttm_yoy", 5),
    "G12": ("con_forecast_np_3mchg", 5), "G13": ("np_ttm_acceleration", 5), "G15": ("forecast_np_yoy_fy2", 5),
}
#: 季报财务科目 (按公告日可见, 年内累计口径; SPEC.3 财务描述符的口径 0.4.1)
FIN_TTM_SOURCES = {
    "rev": RQ + "fin_is_all_revenue", "np": RQ + "fin_is_all_net_profit_parent_company", "cogs": RQ + "fin_is_all_cost_of_goods_sold",
    "rnd": RQ + "fin_is_all_r_n_d", "ta": RQ + "fin_bs_all_total_assets", "eq": RQ + "fin_bs_all_equity_parent_company",
    "cip": RQ + "fin_bs_all_construction_in_progress",
}
#: 季度网格起点 (style_lib._QGRID; 早于此的报告期不进入「当时可见的报告期 × 股票表」)
QGRID_START = "2003-03-31"
