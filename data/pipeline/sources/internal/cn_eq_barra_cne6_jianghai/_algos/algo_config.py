"""
Barra CNE6 江海版 风险模型参数配置.

对齐 `research/tool/barra_cne6_jianghai/SPEC.md` v1.2 + 江海证券 2025-12-10 研报
《股票多因子系列(五)：BARRA CNE6纯因子风险模型搭建与应用》.

与国君版关键差异:
  1. Beta 基准: 沪深 300 (国君是中证全指)
  2. Beta 窗口: 252 / 半衰期 63 (国君 504 / 252)
  3. STREV 窗口: 21 / 半衰期 5 (国君 63 / 10, 无滞后)
  4. MAD 倍数: 3 (国君 5)
  5. 8 一级 × 19 二级 × 39 三级 (国君 20 风格, 含 Sentiment)
  6. 无 Sentiment 系列 (RR/ETOPF_C/EPSF_C/EGRLF/ETOPF/ETOPF_STD/DTOPF)
  7. 预处理: MAD → Z-Score → 合成 → 市值加权标准化 → 截面中位数填充 (无行业填充, 无除 MidCap 外的正交化)
  8. Investment Quality 命名: TAGR/ISSGR/CAPEXGR (等价于国君 AGRO/IGRO/CXGRO)
  9. Earnings Yield: EPFWD/CETOP/EBITDA_EV (等价于国君 ETOP/CETOP/EM, 无 ETOPF)
 10. Growth: EGRLF/SGRLF (等价于国君 EGRO/SGRO, 无分析师 EGRLF)
"""

from pathlib import Path

# ── 路径 ──────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parents[5]
CACHE = PROJECT_ROOT / ".cache"

# ── 市场基准 ──────────────────────────────────────────
# 📖江海 p24 附录: "股票收益率对沪深300收益率进行时间序列回归".
# gild index 里沪深 300 是 secu_code=000300, exchange=CSI
MARKET_INDEX = "000300.CSI"

# ── 行业分类 ──────────────────────────────────────────
# 📖江海 p6 §2.1 "中信一级行业". gild standard=37 中信 2019 新版 33 行业含综合金融.
INDUSTRY_STANDARD = 37

# ── 去极值 ─────────────────────────────────────────────
# 📖江海 p7 §2.1 "3MAD 去极值". 国君是 5MAD.
OUTLIER_N_MAD = 3
# 江海: 全部描述变量都做去极值 (不像国君有 OUTLIER_SKIP 例外)
OUTLIER_SKIP: set[str] = set()

# ── 描述变量参数 (📖 p24 附录) ─────────────────────────
# Beta / HSIGMA — 沪深300回归, 窗口 252 日, 半衰期 63 日
BETA_WINDOW = 252
BETA_HALFLIFE = 63

# Residual Volatility — DASTD 窗口 252 / 半衰期 42 (同国君), CMRA 12 月
DASTD_WINDOW = 252
DASTD_HALFLIFE = 42
CMRA_MONTHS = 12
DAYS_PER_MONTH = 21

# Liquidity — STOM 21 日, STOQ T=3 月, STOA T=12 月, ATVR 252 / 63
STOM_WINDOW = 21
ATVR_WINDOW = 252
ATVR_HALFLIFE = 63

# Momentum RSTR — 窗口 252 / 半衰期 126, 滞后 11 日, 11 日等权平均
RSTR_WINDOW = 252
RSTR_HALFLIFE = 126
RSTR_LAG = 11
RSTR_AVG_WINDOW = 11

# HALPHA — 📖江海 p24 "取 BETA 回归的截距项", 无滞后平均描述
# 对齐 SPEC 字面理解: 直接取截距, 不做滞后/平均 (LAG=0/AVG=1 等效 identity)
HALPHA_LAG = 0
HALPHA_AVG_WINDOW = 1

# Short-Term Reversal — 📖 p24 窗口 21 日, 半衰期 5 日, 无滞后
STREV_WINDOW = 21
STREV_HALFLIFE = 5
STREV_LAG = 0           # 江海无滞后
STREV_AVG_WINDOW = 1    # 江海无平均

# Industry Momentum — 📖 p24 6 月 / 1 月 半衰期, 无滞后平均描述
# 对齐 SPEC 字面理解: INDMOM_s(t) = -(c_s·RS_s - RS_I), 直接取值不滞后
INDMOM_WINDOW = 126
INDMOM_HALFLIFE = 21
INDMOM_LAG = 0
INDMOM_AVG_WINDOW = 1

# Seasonality
SEASON_YEARS = 5

# Long-Term Reversal (Value 下)
LTRSTR_WINDOW = 1040
LTRSTR_HALFLIFE = 260
LTRSTR_LAG = 273
LTRSTR_AVG_WINDOW = 11

# Growth / Earnings Variability / Investment Quality 都用 5 年
GROWTH_YEARS = 5
EVAR_YEARS = 5
IQ_YEARS = 5

# ── 风格因子 → 三级描述变量映射 (📖 p6 表1 + 附录) ─────
# 江海 8 一级 × 19 二级 × 39 三级
# 说明: 二级因子等权合成为一级; 三级因子等权合成为二级. 为简化流水线, 这里
# 直接把二级因子作为"风格因子"级别 (与国君结构对齐), 一级在合成大类时处理.

STYLE_DESCRIPTORS = {
    # Size 一级
    "Size": ["LNCAP"],                                # 二级 Size
    "Mid Capitalization": ["MIDCAP"],                 # 二级 Mid Cap

    # Volatility 一级 (二级: Beta, Residual Volatility)
    "Beta": ["HBETA"],                                # 二级 Beta
    "Residual Volatility": ["HSIGMA", "DASTD", "CMRA"],  # 二级 Residual Volatility

    # Liquidity 一级 (二级: Liquidity)
    "Liquidity": ["STOM", "STOQ", "STOA", "ATVR"],

    # Momentum 一级 (二级: Short Term reversal, Seasonality, Industry Momentum, Momentum)
    "Short-Term Reversal": ["STREV"],
    "Seasonality": ["SEASON"],
    "Industry Momentum": ["INDMOM"],
    "Momentum": ["RSTR", "HALPHA"],

    # Quality 一级 (二级: Leverage, Earnings Variability, Earnings Quality, Profitability, Investment Quality)
    "Leverage": ["MLEV", "BLEV", "DTOA"],
    "Earnings Variability": ["VSAL", "VERN", "VFLO", "ETOPF_STD"],  # 🆕 v3 补 ETOPF_STD (Wind eps_dev)
    "Earnings Quality": ["ABS", "ACF"],
    "Profitability": ["ATO", "GP", "GPM", "ROA"],
    "Investment Quality": ["TAGR", "ISSGR", "CAPEXGR"],  # 江海命名 (国君 AGRO/IGRO/CXGRO)

    # Value 一级 (二级: BTOP, Earnings Yield, Long Term reversal)
    "Book-to-Price": ["BTOP"],
    # ETOPF 当前无 MKT forecast 源, 替代 matrix 接入前由 preprocessing 按可用描述变量合成.
    "Earnings Yield": ["EPFWD", "CETOP", "EBITDA_EV", "ETOPF"],
    "Long-Term Reversal": ["LTRSTR", "LTHALPHA"],

    # Growth 一级 (二级: Growth)
    # MKT forecast 源退役后, EGRLF/SGRLF 在 structurer 中使用历史财务 fallback.
    "Growth": ["EGRLF", "SGRLF"],

    # Dividend Yield 一级 (二级: Dividend Yield)
    # 🆕 v3: 补 DTOPF (Wind s_est_avgdps)
    "Dividend Yield": ["DTOP", "DTOPF"],

    # 🆕 v3: Sentiment 一级 (补齐 SPEC §B.15 原声称"数据不可得"的因子, 数据实际完全可得)
    # ETOPF/ETOPF_C/EPSF_C 当前无 MKT forecast 源; ETOPF_STD/DTOPF/RR 仍来自 Wind.
    # 注: ETOPF 归入 Earnings Yield 二级 (按 Barra 官方), DTOPF 归入 Dividend Yield 二级
    # Analyst Sentiment 二级本身含: RR + ETOPF_C + EPSF_C (SPEC 合成方式)
    "Analyst Sentiment": ["RR", "ETOPF_C", "EPSF_C"],
}

# ── 一级大类因子 → 二级风格因子等权合成 (📖 p6) ───────
# 江海: 三级→二级等权, 二级→一级等权, 无 NEGATE_IN_CATEGORY 取反
CATEGORY_WEIGHTS = {
    "Size_L1": {"Size": 0.5, "Mid Capitalization": 0.5},
    "Volatility_L1": {"Beta": 0.5, "Residual Volatility": 0.5},
    "Liquidity_L1": {"Liquidity": 1.0},
    "Momentum_L1": {
        "Short-Term Reversal": 0.25, "Seasonality": 0.25,
        "Industry Momentum": 0.25, "Momentum": 0.25,
    },
    "Quality_L1": {
        "Leverage": 0.2, "Earnings Variability": 0.2, "Earnings Quality": 0.2,
        "Profitability": 0.2, "Investment Quality": 0.2,
    },
    "Value_L1": {
        "Book-to-Price": 1/3, "Earnings Yield": 1/3, "Long-Term Reversal": 1/3,
    },
    "Growth_L1": {"Growth": 1.0},
    "DividendYield_L1": {"Dividend Yield": 1.0},
    # 🆕 v3: Sentiment 作为第 9 个一级因子 (对齐 Barra 官方 CNE6 完整 9×20 结构)
    "Sentiment_L1": {"Analyst Sentiment": 1.0},
}
# 江海不做取反
NEGATE_IN_CATEGORY: set[str] = set()

# LT_FACTORS / TRADING_FACTORS 江海不区分 Long Term 和 Trading Model,
# 这两个变量保留以兼容国君版的 regression 模块, 指向所有风格因子
LT_FACTORS = list(STYLE_DESCRIPTORS.keys())
TRADING_FACTORS: list[str] = []

# ── 因子协方差 (P3) 参数 (国君下篇参数保留, 江海原文未涉及) ─
TAU_F_P = 200
H_F = 400
TAU_F_G = 42
LAG_RHO = 2
LAG_SIGMA = 1
TAU_VRA_F = 4
VRA_WINDOW = 60
MC_SIMULATIONS = 1000

# ── 特质风险 (P4) 参数 (保留, 江海原文未涉及) ────────────
TAU_S = 42
L_D_S = 1
SHRINK_GROUPS = 10
TAU_VRA_S = TAU_VRA_F

# 结构化模型选用因子 (国君下篇 p15, 江海未明说, 保留相同选择)
STRUCTURAL_FACTORS = [
    "Size", "Liquidity", "Momentum", "Beta",
    "Mid Capitalization", "Residual Volatility",
]

# ── 股票池过滤 ──────────────────────────────────────────
# 江海 p7: "排除北交所、ST、停牌", 未明说 IPO 窗口.
# 对齐 Barra CNE5 官方: IPO Day-0 即有暴露, 窗口过滤只限 WLS 层.
MIN_LIST_DAYS = 21
