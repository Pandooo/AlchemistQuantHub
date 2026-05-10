"""
Barra CNE6 风险模型参数配置。

所有参数来自 SPEC v1.1，标注📖原文页码。
"""

from pathlib import Path

# ── 路径 ──────────────────────────────────────────────
# 从 data_pipeline/sources/internal/cn_eq_barra_cne6/_algos/algo_config.py
# 上溯 5 级到达 PROJECT_ROOT (AlchemistQuantHub/)
PROJECT_ROOT = Path(__file__).resolve().parents[5]
CACHE = PROJECT_ROOT / ".cache"

# ── 市场基准 ──────────────────────────────────────────
MARKET_INDEX = "000985.CSI"  # 中证全指 📖上篇p5

# ── 行业分类 ──────────────────────────────────────────
# 📖上篇p5 原文用中信一级, 2019.12 调整后 30 行业含综合金融.
# gild 里 standard=3 是旧版 29 行业 (缺综合金融);
# standard=37 是新版 33 行业 (含综合金融, 2003-2026, 5042 股票覆盖),
# 比 standard=3 多 "综合金融/消费者服务/电力设备及新能源/电子" 等新增一级.
INDUSTRY_STANDARD = 37

# ── WLS 回归 ──────────────────────────────────────────
# 权重 = sqrt(自由流通市值) 📖上篇p14
# 约束: Σ s_I * f_I = 0, s_I = 行业自由流通市值占比 📖上篇p14

# ── 去极值 ─────────────────────────────────────────────
OUTLIER_N_MAD = 5  # MAD 倍数 📖上篇p9（注意: 不乘1.4826）
# 不做去极值的描述变量 📖上篇p8
OUTLIER_SKIP = {"IGRO", "DTOP", "DTOPF"}

# ── 缺失值 ─────────────────────────────────────────────
# 行业中位数填充 📖上篇p10

# ── 正交化 ─────────────────────────────────────────────
# ResVol → [Beta, Size]  📖上篇p9
# LTR → [Momentum]  📖上篇p9
# Trading(INDMOM,Seasonality,STREV) → 全部16个LT因子 📖上篇p9

# ── 描述变量参数 ───────────────────────────────────────
# Beta / HSIGMA
BETA_WINDOW = 504        # 📖附录p39
BETA_HALFLIFE = 252      # 📖附录p39

# Residual Volatility
DASTD_WINDOW = 252       # 📖附录p41
DASTD_HALFLIFE = 42      # 📖附录p41
CMRA_MONTHS = 12         # 📖附录p41
DAYS_PER_MONTH = 21

# Liquidity
STOM_WINDOW = 21         # 📖附录p40
ATVR_WINDOW = 252        # 📖附录p40
ATVR_HALFLIFE = 63       # 📖附录p40

# Momentum
RSTR_WINDOW = 252        # 📖附录p40
RSTR_HALFLIFE = 126      # 📖附录p40
RSTR_LAG = 11            # 📖附录p40
RSTR_AVG_WINDOW = 11     # 📖附录p40

HALPHA_LAG = 11          # 📖附录p40
HALPHA_AVG_WINDOW = 11   # 📖附录p40

# Short-Term Reversal
STREV_WINDOW = 63        # 📖附录p41
STREV_HALFLIFE = 10      # 📖附录p41
STREV_LAG = 1            # 📖附录p41
STREV_AVG_WINDOW = 3     # 📖附录p41

# Industry Momentum
INDMOM_WINDOW = 126      # 6月 📖附录p39
INDMOM_HALFLIFE = 21     # 1月 📖附录p39
INDMOM_LAG = 3           # 📖附录p39
INDMOM_AVG_WINDOW = 3    # 📖附录p39

# Seasonality
SEASON_YEARS = 5         # 📖附录p41

# Long-Term Reversal
LTRSTR_WINDOW = 1040     # 📖附录p40
LTRSTR_HALFLIFE = 260    # 📖附录p40
LTRSTR_LAG = 273         # 📖附录p40
LTRSTR_AVG_WINDOW = 11   # 📖附录p40

# Growth
GROWTH_YEARS = 5         # 📖附录p39

# Earnings Variability
EVAR_YEARS = 5           # 📖附录p39

# Investment Quality
IQ_YEARS = 5             # 📖附录p39-40

# Analyst Sentiment
RR_MONTHS = 3            # 📖附录p39 "3个月的加权平均"
ETOPF_C_MONTHS = 4       # 📖附录p39 "4个月的加权平均"
EPSF_C_MONTHS = 4        # 📖附录p39 "4个月的加权平均"

# ── 大类因子合成权重 📖上篇p8,p13 ───────────────────────
CATEGORY_WEIGHTS = {
    "VALUE": {
        "Book-to-Price": 0.30,
        "Earnings Yield": 0.40,
        "Long-Term Reversal": 0.10,
        "Dividend Yield": 0.20,
    },
    "SIZE": {"Size": 0.90, "Mid Capitalization": 0.10},
    "MOMENTUM": {"Momentum": 1.00},
    "QUALITY": {
        "Leverage": 0.125,           # 取反后加权
        "Investment Quality": 0.25,
        "Earnings Variability": 0.125,  # 取反后加权
        "Earnings Quality": 0.25,
        "Profitability": 0.25,
    },
    "YIELD": {"Dividend Yield": 1.00},
    "VOLATILITY": {"Beta": 0.60, "Residual Volatility": 0.40},
    "GROWTH": {"Growth": 1.00},
    "LIQUIDITY": {"Liquidity": 1.00},
}
# 大类因子合成前取反的风格因子 📖上篇p13
NEGATE_IN_CATEGORY = {"Mid Capitalization", "Leverage", "Earnings Variability"}

# ── 风格因子 → 描述变量映射 ────────────────────────────
# 每个风格因子由哪些描述变量等权合成 📖上篇p7表1 + 附录
STYLE_DESCRIPTORS = {
    "Size": ["LNCAP"],
    "Beta": ["HBETA"],
    "Residual Volatility": ["HSIGMA", "DASTD", "CMRA"],
    "Liquidity": ["STOM", "STOQ", "STOA", "ATVR"],
    "Momentum": ["RSTR", "HALPHA"],
    "Short-Term Reversal": ["STREV"],
    "Industry Momentum": ["INDMOM"],
    "Seasonality": ["SEASON"],
    "Long-Term Reversal": ["LTRSTR", "LTHALPHA"],
    "Mid Capitalization": ["MIDCAP"],
    "Book-to-Price": ["BTOP"],
    "Earnings Yield": ["ETOP", "CETOP", "EM", "ETOPF"],  # ETOPF: Wind一致预期
    "Dividend Yield": ["DTOP", "DTOPF"],  # DTOPF: Wind一致预期
    "Earnings Quality": ["ABS", "ACF"],
    "Earnings Variability": ["VSAL", "VERN", "VFLO", "ETOPF_STD"],  # ETOPF_STD: Wind一致预期
    "Growth": ["EGRO", "SGRO", "EGRLF"],  # EGRLF: Wind一致预期
    "Leverage": ["MLEV", "BLEV", "DTOA"],
    "Profitability": ["ATO", "GP", "GPM", "ROA"],
    "Investment Quality": ["AGRO", "IGRO", "CXGRO"],
    "Analyst Sentiment": ["RR", "ETOPF_C", "EPSF_C"],
}

# Long Term Model 的 16 个风格因子 📖上篇p7
LT_FACTORS = [
    "Size", "Beta", "Residual Volatility", "Liquidity",
    "Momentum", "Long-Term Reversal", "Mid Capitalization",
    "Book-to-Price", "Earnings Yield", "Dividend Yield",
    "Earnings Quality", "Earnings Variability", "Growth",
    "Leverage", "Profitability", "Investment Quality",
]

# Trading Model 额外的 4 个因子 📖上篇p7
TRADING_FACTORS = ["Industry Momentum", "Seasonality", "Short-Term Reversal", "Analyst Sentiment"]

# ── 因子协方差矩阵参数 📖下篇 ────────────────────────
TAU_F_P = 200       # 协方差半衰期 📖下篇p4
H_F = 400           # 协方差回看窗口 📖下篇p4
TAU_F_G = 42        # 波动率半衰期 📖下篇p5
LAG_RHO = 2         # NW相关系数滞后 📖下篇p5
LAG_SIGMA = 1       # NW波动率滞后 📖下篇p5
TAU_VRA_F = 4       # 因子VRA半衰期 📖下篇p7
VRA_WINDOW = 60     # VRA窗口 📖下篇p7
MC_SIMULATIONS = 1000  # 蒙特卡洛模拟次数 [假设]

# ── 特质风险参数 📖下篇 ───────────────────────────────
TAU_S = 42           # 特质风险半衰期 📖下篇p9
L_D_S = 1            # 特质风险NW滞后 📖下篇p13
SHRINK_GROUPS = 10   # 贝叶斯收缩分组 📖下篇p11
TAU_VRA_S = TAU_VRA_F  # 特质VRA半衰期 📖下篇p13

# 结构化模型选用因子 📖下篇p15
STRUCTURAL_FACTORS = [
    "Size", "Liquidity", "Momentum", "Beta",
    "Mid Capitalization", "Residual Volatility",
]

# ── 股票池过滤 📖上篇p12 ──────────────────────────────
# Barra CNE5 官方数据对所有 IPO 新股在上市 Day-0 即赋因子暴露值 (2010/2015/2020/2024
# 样本验证 100% 首日覆盖 10 个因子). 国君原文 "上市不满 6 个月剔除" 是报告简化假设,
# 非 Barra 官方参数. 2026-04-22 对齐官方口径: 放宽到 21 交易日 (1 月), 仅剔除极新股
# 首日异常波动干扰截面标准化. 描述变量本身走动态窗口, 不再依赖 universe 过滤.
MIN_LIST_DAYS = 21
