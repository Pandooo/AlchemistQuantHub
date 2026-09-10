"""us_abcm_research 0.3.29 — 美股 ABCM faithful 模型/损失/纯函数层（无 I/O）。

Stage-1 daily/weekly 对齐 abcm_research faithful r3 的模型、损失与训练语义；
intraday 与 Stage-2 不在本轮 US 同名路径范围。

数据适配（SPEC 0.3.14 §3.1, §5）:
  · 精确六维 = [open, high, low, close, volume, ohlc4]
  · OHLC: FMP full split-adjusted OHLC × cash-total-return adjfactor
  · volume: non-split-adjusted actual volume
  · ohlc4=(open+high+low+close)/4，在 pack/runtime 内直接派生
  · amount/VWAP/turnover/marketCap 均不是训练依赖
  · 默认 research 股票轴显式排除已确认 FMP 十进制错位的 ATRI；raw/matrix 不改
  · v0.3.29 隔离诊断进一步只保留当前明确普通股非 ADR，并以修复市值仅加权验证 R²

模型架构（= A 股 faithful Stage-1）:
  x daily=(N,6,6,5) / weekly=(N,30,6,5) → ResNet1DBlock (valid 塌窗 5→1, 无 BN, ELU, bias=False)
  → (N, 30, 16) → 双向 GRU (hidden64, 2层) → out[:,-1] (128)
  → alpha_head(128→16)+截面zscore / risk_head(ASTGNN 128→16)+截面zscore
  → alpha_pred = alpha.mean(-1)

损失 = MSE(alpha_pred, zscore(rank_cdf(fwd_short))) + R²(L1相对残差, [1,alpha_mean,16risk] on zscore(rank_cdf(fwd_long)))
     + 0.5·mean(corr²) 全 32 因子含对角 (λ_to=0 无 TO 项)
早停 = val 平均 L2 平方形 R² on raw fwd_long；等权与 log-cap 加权两变体并列 (0.3.32)。
精度 = 全模型/损失 fp32；patience 从 ep1 开始，无 min-epoch warmup。
"""
from __future__ import annotations

from functools import lru_cache

from pathlib import Path
import warnings

import numpy as np
import pandas as pd   # SPEC 0.6.0 (r5): 风格通道 rolling 统计量
import torch
import torch.nn as nn
import torch.nn.functional as F

# ── 口径常量 (= SPEC §3 参数词汇表) ──────────────────────────────────────────
# SPEC 0.5.0: universe 改流动性域 (ADV252 ≥ $1M ∨ 当日截面前 80%), 新 round r4 → 新 identity。
# r3 (`*_r3_ohlcv_ohlc4_ex_atri`, 0.4.x 宽域) 产物冻结只读, 其 pack 指纹已随本次代码改动失效。
VARIANT = "us_abcm_r4_ohlcv_ohlc4_liq1m"
PATH_VARIANTS = {
    "daily": "us_abcm_daily_r5_style14_liq1m",
    "weekly": "us_abcm_weekly_r5_style14_liq1m",
}
# ══════════════════════════════════════════════════════════════════════════
# SPEC 0.6.0 (r5): d_in 6 -> 14。前 6 维与 r1-r4 逐位相同, 第 7-14 维为 8 个
# 量价派生风格通道 (SPEC 3.7)。风格通道**不除以窗口末日 close** (非价格型),
# 故 PRICE_FIELD_INDICES 保持不变。
# ══════════════════════════════════════════════════════════════════════════
PRICE_FIELDS = ("open", "high", "low", "close", "volume", "ohlc4")
STYLE_FIELDS = ("mom", "rev", "vol", "beta", "ivol", "size", "liq", "turn")
FIELDS = PRICE_FIELDS + STYLE_FIELDS
PRICE_FIELD_INDICES = (0, 1, 2, 3, 5)
STYLE_FIELD_INDICES = tuple(range(len(PRICE_FIELDS), len(FIELDS)))   # (6..13)
# SPEC 3.7 逐通道窗口 (与 exploration/stage2_style_decomp.py 逐参数一致, 保证
# A9「风格剥净」检验与模型输入同源可比)
STYLE_MOM_LOOKBACK = 252          # 12-1 动量的长端
STYLE_MOM_SKIP = 21               # 剔除最近 21 日 (避开短期反转)
STYLE_MOM_MIN_PERIODS = 189
STYLE_REV_LOOKBACK = 21
STYLE_REV_MIN_PERIODS = 15
STYLE_VOL_WINDOW = 60
STYLE_VOL_MIN_PERIODS = 30
STYLE_BETA_WINDOW = 252
STYLE_BETA_MIN_PERIODS = 120
STYLE_IVOL_WINDOW = 60
STYLE_IVOL_MIN_PERIODS = 30
# SPEC 3.1 market_proxy: 域内等权日收益。**不用 ^GSPC** —— ① fmp_global_benchmark
# 属 FMP 链, SPEC 5.0 已将 FMP 整体降为 RETIRED 且明令不得进 pack; ② 该 matrix 仅
# 覆盖 2010-01-04 起, 而训练窗需回溯 2009 及以前 (weekly 再前推 150 日)。
STYLE_MARKET_PROXY = "domain_equal_weight"
STYLE_MIN_CROSS_SECTION = 30      # 截面 rank 的最小有效名数, 不足则该日整行留 NaN
def _load_research_exclusions() -> tuple[str, ...]:
    """SPEC 0.3.35: research 层排除清单**整体退役**, 恒返回空。

    原 538 只硬编码清单实测 286 只 (53.2%) 名义价完全干净 (AIG/ABEO/AAIC 等) ——
    判据把市值层错误 (provider 的 10^k 尺度错位) 与价格层错误混在了一张表。
    职能已上移 matrix 层的有原则判据 (SPEC 0.3.38 三层):
      bar 层  fmp_us_acs_eod_clean_1d_*  (中间层, 全轴 7,659 列)
              剔 pre-listed / 垃圾极小价 / 孤立尖峰 / 拼接接缝 / 改名重复
      身份层  fmp_us_security_static_is_primary_common_non_adr_clean (中间层)
              剔 SPAC (industry=="Shell Companies") / ADR / 不流动
      池投影层 fmp_us_acs_eod_mdl_1d_* (**本 factor 的消费入口**, 6,053 列)
              = 身份轴==1 ∩ 有 listedDate ∩ 支持区间内有 bar, 再统一施加
                [max(listedDate, 轴起点), delistedDate] 支持区间
    双层排除会对那 286 只二次误剔, 所以这里不再叠加。
    """
    return ()


RESEARCH_EXCLUDED_SYMBOLS = _load_research_exclusions()
RESEARCH_EXCLUDED_SYMBOL_SET = frozenset(RESEARCH_EXCLUDED_SYMBOLS)
RESEARCH_UNIVERSE_POLICY_ID = "matrix_layer_identity_plus_liquidity_domain_v0500"
# SPEC 0.5.0 §3.1 流动性域 (用户 2026-09-06): domain = identity_support ∧ [ADV252 ≥ ADV_MIN_USD ∨ pct_desc ≤ ADV_TOP_FRACTION]
MX_ADV = "gild_us_eq_stock_1d_adv252"   # 过去 252 日日均成交额 (美元), PIT, chain 轴
# SPEC 0.6.0 (r5) 风格通道数据源 —— 全部现成, r5 不新建任何 matrix
MX_STYLE_MARKET_CAP = "gild_us_eq_stock_1d_market_cap"   # size / turn 的分母

ADV_WINDOW_SESSIONS = 252                # matrix 侧口径 (matrix/gild/us_eq_stock_liquidity.py), 此处只作合约记录
ADV_MIN_PERIODS = 63
ADV_MIN_USD = 1_000_000.0                # 绝对子句
ADV_TOP_FRACTION = 0.80                  # 相对子句: 当日 identity_support 内按 ADV252 降序分位 ≤ 0.80 (前 80%)
OPEN_FIELD_INDEX = FIELDS.index("open")
HIGH_FIELD_INDEX = FIELDS.index("high")
CLOSE_FIELD_INDEX = FIELDS.index("close")
VOLUME_FIELD_INDEX = FIELDS.index("volume")
OHLC4_FIELD_INDEX = FIELDS.index("ohlc4")
GROUP_SIZE = 5
DAILY_SEQ_LEN = 6
WEEKLY_SEQ_LEN = 30
DAILY_LOOKBACK = GROUP_SIZE * DAILY_SEQ_LEN      # 30
WEEKLY_LOOKBACK = GROUP_SIZE * WEEKLY_SEQ_LEN    # 150
# weekly 默认入口继续使用这两个兼容别名；daily 由 path-specific API 显式选择。
SEQ_LEN = WEEKLY_SEQ_LEN
LOOKBACK = WEEKLY_LOOKBACK
FEATURE_GEOMETRIES = {
    "daily": {"lookback": DAILY_LOOKBACK, "sequence_steps": DAILY_SEQ_LEN},
    "weekly": {"lookback": WEEKLY_LOOKBACK, "sequence_steps": WEEKLY_SEQ_LEN},
}
N_ALPHA = 16                      # SPEC §3.2: 对齐 abcm r3
N_RISK = 16                       # SPEC §3.2: 对齐 abcm r3
HIDDEN_DIM = 64                   # SPEC §3.2: 双向输出 128
RNN_LAYERS = 2                    # SPEC §3.2
DROPOUT = 0.1                     # SPEC §3.2
RESNET_OUT1 = 8                   # SPEC §3.2
RESNET_OUT2 = 16                  # SPEC §3.2
KERNEL_SIZE = 3                   # SPEC §3.2
LAMBDA_ORTH = 0.5                 # SPEC §3.3
W_MSE = 1.0                       # SPEC 0.3.33: L_mse 相对权重, 1.0 = 母版
LEARNING_RATE = 1e-4              # SPEC §3.4
GRAD_CLIP = 15.0                  # SPEC §3.4
MAX_EPOCHS = 200                  # SPEC §3.4
EARLY_STOP_PATIENCE = 20          # SPEC §3.4
# SPEC 0.4.0 (用户 2026-09-04): patience **从第 10 个 epoch 起算** —— ep < 10 时
# no_improve 不累积, 故任何模型年最少跑满 10 ep。最佳 epoch 的记录与 checkpoint
# 选择仍从 ep1 正常进行, 本参数只推迟"停"的判定, 不改"选"的逻辑。
# ★ 若只取"ep10 前不停"而不改 patience 起点, 本参数在 patience=20 下**永不生效**
#   (任何早停最早也在 ep21), 等于空设。取当前语义后热启动年由 ~22 ep 抬到 30 ep。
EARLY_STOP_MIN_EPOCHS = 10        # SPEC §3.4 (0.4.0)
TRAIN_WINDOW_YEARS = 10           # SPEC §3.4
SHORT_HORIZON = 10                # SPEC §3.3 (0.3.34): 回归 A 股 faithful 母版; rank_cdf(fwd_short) → L_mse
LONG_HORIZON = 20                 # SPEC §3.3 (0.3.34): rank_cdf(fwd_long) → L_r2 **且 → 早停 eval**
# SPEC §3.4 (0.3.32): 派生式裁尾。标签 out[t]=close[t+h+1]/close[t+1]-1 要完全落在验证年内
# 需 t+h+1 <= L，故末尾恰好 h+1 天不可用；前视守卫按同一条件执行，此常量与其对齐。
VAL_TAIL_TRIM_DAYS = LONG_HORIZON + 1
MAD_MULT = 7.5                    # SPEC §3.1: MeanAD±7.5·MAD [继承 abcm r2]
REF_END = "2019-01-01"            # SPEC 0.3.14 §3.1: shifted with 2019 pre-roll
MIN_LIST_DAYS = 2                 # SPEC §3.1: 宽留存 [继承 abcm r2]
MIN_WINDOW_DAYS = 2               # SPEC §3.1: [继承 abcm r2]
MIN_CROSS_SECTION = 30            # SPEC §3.1: [继承 abcm r2]
# SPEC 0.3.34: S2 样本池门**已撤销**。原门 (nominal>$5 & cap>$2亿, 逐日) 的职能是压制
# raw 早停标签下微盘对横截面 SST 的支配, 该职能现由 rank_cdf 早停标签承担 (单点 y²
# 贡献从无界压到有界)。原门还有内生筛选缺陷: 剔除方向与收益相关 (跌破阈值才被剔),
# 逐日施加致标的随市场周期进出 (2009 通过率仅 57%, 约 21% 标的年内进出) —— "残缺语义"。
# 253 排除清单**保留**: 那是数量级错误的坏数据, rank 压不住错误价格序列。
MX_NOMINAL_CLOSE = "gild_us_eq_stock_1d_close"   # 0.4.0: 名义(未复权)价即 gild close; 供 DQ/审计, 不作 universe 门
# SPEC 0.4.0 (用户 2026-09-04): 5 → 3 seed。依据: 0.3.42 实测三个冷启动 seed 的
# best_r2 收在 0.0677~0.0692 (sigma 约 0.0006), 结果一致性显著好于收敛路径一致性
# (best@28/36/38), seed 间离散度小; 且 3 恰为并行度上限 (一卡一 seed, 年链串行不可拆)。
# 取 SEEDS 前三个而非另选, 以便与 0.3.x 的同 seed 结果可比。
# SPEC 0.6.0 (r5, 用户 2026-09-07): 单 seed。取 r4 weekly 三 seed 的**首个**, 使 r5 与 r4
# 可作同 seed 配对比较 (A7)。dag / infer 都按 SEEDS 迭代, 故这里改 1 个即全链路自洽。
# ★ 但 formal **不得**因此放行 —— formal 的门已与 SEEDS 解耦, 独立检查 FORMAL_MIN_SEEDS
#   (见下)。单 seed 结果只是研究对照读数, 不是可发布因子 (SPEC round_r5_score_path)。
SEEDS = (990203,)                 # SPEC §3.4 (0.6.0 / r5 单 seed)
R4_SEEDS = (990203, 3407, 1729)   # r4 三 seed, 仅供对照引用与历史记录
# formal 聚合的最小 seed 数, **独立于 SEEDS** —— 否则把 SEEDS 改成 1 个就会让
# formal 静默放行一个"单 seed 的 formal", 违反 SPEC "r5 不具 formal 资格"。
FORMAL_MIN_SEEDS = 3              # SPEC §3.4 formal_n_seeds (0.4.0)
HISTORY_WINDOW_BARS = 3000        # SPEC §3.1: matrix 拉取窗 [继承 abcm r2]
FEATURE_CONTRACT = {
    # SPEC 0.6.0 (r5): schema v3 —— d_in 6 -> 14。旧 v2 (6 通道) pack/checkpoint
    # 即使 shape 兼容也禁止互相加载。
    "schema": "aqh.us_abcm.features.v3",
    "fields": list(FIELDS),
    "price_field_indices": list(PRICE_FIELD_INDICES),
    "style_field_indices": list(STYLE_FIELD_INDICES),
    "volume_field_index": VOLUME_FIELD_INDEX,
    "derived_fields": {
        "ohlc4": "(open+high+low+close)/4",
    },
    # SPEC 3.7: 8 个量价派生风格通道
    "style_channels": {
        "fields": list(STYLE_FIELDS),
        "post_transform": "domain_cross_sectional_rank -> zscore -> fillna(0)",
        "rank_domain": "liquidity_support (SPEC 0.5.0 流动性域, PIT)",
        "divided_by_window_last_close": False,
        "market_proxy": STYLE_MARKET_PROXY,
        "windows": {
            "mom": {"lookback": STYLE_MOM_LOOKBACK, "skip": STYLE_MOM_SKIP,
                    "min_periods": STYLE_MOM_MIN_PERIODS},
            "rev": {"lookback": STYLE_REV_LOOKBACK,
                    "min_periods": STYLE_REV_MIN_PERIODS},
            "vol": {"window": STYLE_VOL_WINDOW,
                    "min_periods": STYLE_VOL_MIN_PERIODS},
            "beta": {"window": STYLE_BETA_WINDOW,
                     "min_periods": STYLE_BETA_MIN_PERIODS},
            "ivol": {"window": STYLE_IVOL_WINDOW,
                     "min_periods": STYLE_IVOL_MIN_PERIODS},
            "size": {"source": MX_STYLE_MARKET_CAP, "transform": "log"},
            "liq": {"source": MX_ADV, "transform": "log"},
            "turn": {"formula": "log(close_nominal * volume / market_cap)"},
        },
        "matrices": [MX_STYLE_MARKET_CAP, MX_ADV],
        "point_in_time": True,
        "eligibility_impact": (
            "none — 风格通道缺失只填 0, 不剔样本; 否则剔除与市值相关会破坏 r4<->r5 可比性"
        ),
    },
    "scaler_ref_end": REF_END,
    "universe_policy": {
        "id": RESEARCH_UNIVERSE_POLICY_ID,
        "excluded_symbols": list(RESEARCH_EXCLUDED_SYMBOLS),
        "scope": "us_abcm_research_pack_scaler_train_serving_formal",
        "raw_matrix_mutation": False,
        # SPEC 0.5.0 流动性域: 进合约 → 换域必换 pack/checkpoint identity
        "liquidity_domain": {
            "matrix": MX_ADV,
            "adv_window_sessions": ADV_WINDOW_SESSIONS,
            "adv_min_periods": ADV_MIN_PERIODS,
            "adv_min_usd": ADV_MIN_USD,
            "adv_top_fraction": ADV_TOP_FRACTION,
            "combine": "or",
            "point_in_time": True,
            "applies_to": "label_rank, knn_gate, scaler_fit, feature_eligibility, base_train_mask",
            "price_fields_masked": False,
        },
    },
}



def _normalized_symbol(value) -> str:
    if isinstance(value, (bytes, np.bytes_)):
        text = bytes(value).decode("utf-8")
    else:
        text = str(value)
    return text.strip().upper()

def is_research_excluded_symbol(value) -> bool:
    """Return whether one symbol is excluded by the versioned research policy."""
    return _normalized_symbol(value) in RESEARCH_EXCLUDED_SYMBOL_SET



def research_excluded_symbols_present(values) -> tuple[str, ...]:
    """Return configured exclusions observed on an input symbol axis."""
    observed = {
        _normalized_symbol(value)
        for value in values
        if is_research_excluded_symbol(value)
    }
    return tuple(
        symbol for symbol in RESEARCH_EXCLUDED_SYMBOLS if symbol in observed
    )


def filter_research_symbols(values) -> list:
    """Preserve source order while removing only the SPEC-authorized symbols."""
    return [
        value for value in values
        if not is_research_excluded_symbol(value)
    ]


def validate_research_symbol_axis(values) -> None:
    """Fail closed if a research artifact still contains an excluded symbol."""
    present = research_excluded_symbols_present(values)
    if present:
        raise ValueError(
            "research symbol axis contains SPEC-excluded symbols: "
            f"{list(present)}"
        )


def validate_feature_panel_contract(fields_arr: np.ndarray) -> None:
    """Validate exact six-field order semantics, including direct OHLC4."""
    fields = np.asarray(fields_arr)
    if fields.ndim != 3 or fields.shape[2] != len(FIELDS):
        raise ValueError(
            f"feature panel shape must be (T,N,{len(FIELDS)}), got {fields.shape}"
        )
    if np.isinf(fields).any():
        raise ValueError("feature panel contains +/-inf")
    price_inputs = fields[:, :, :4].astype(np.float64)
    expected = price_inputs.mean(axis=2)
    actual = fields[:, :, OHLC4_FIELD_INDEX].astype(np.float64)
    finite_prices = np.isfinite(price_inputs).all(axis=2)
    finite_actual = np.isfinite(actual)
    tolerance = 8.0 * np.finfo(np.float32).eps
    close_enough = np.isclose(
        actual, expected, rtol=tolerance, atol=tolerance, equal_nan=False
    )
    mismatch = (finite_actual != finite_prices) | (
        finite_prices & ~close_enough
    )
    if mismatch.any():
        first = tuple(int(value) for value in np.argwhere(mismatch)[0])
        raise ValueError(
            "direct ohlc4 contract mismatch at "
            f"date/symbol={first}: actual={actual[first]!r} "
            f"expected={expected[first]!r}"
        )


# ── FMP matrix 名 (SPEC §5 数据合约) ──────────────────────────────────────────
# SPEC 0.3.35: 迁移到自建清洗链。旧的 *_cash_total_return_adj 继承 provider 的 full
# close 复权判断, 实测与自建事件因子在 428 只证券上矛盾 (318 只从未被排除清单发现)。
# SPEC 0.3.37: matrix 只出事实 —— 四价改指**清洗名义价**, 复权由 build-pack 用
# MX_TOTAL_RETURN_ADJ_FACTOR 现算 (`名义价 x 因子`), 与旧的预复权 matrix 数值等价。
# SPEC 0.3.38: 全部改指 **matrix 池投影层** (`*_mdl_*`) —— universe 职能已整体下沉
# matrix 层, factor 不再自行施加身份门与 listed/delisted 支持区间。池层保证:
#   同 columns (6,053 只) / 同 index (5,445 交易日) / 同支持区间, 四价与成交量掩码
#   在全部标的上逐字节一致。中间层 `..._eod_clean_1d_*` 是全轴 7,659 列且无统一支持
#   区间, **不得再直接消费** (它是池定义的输入, 详见 matrix/README.md)。
# SPEC 0.4.0: **价格源整体迁移到聚源 (gild), 列键由 ticker 改 chain_id**。
# FMP 侧全部 `fmp_us_acs_*` 合约降为 RETIRED / 只读审计, 不得再进 pack/scaler/train。
# 依据: 同因子同口径只换价格源, 5 日持有多空 Sharpe 1.47 → 2.59、最大回撤 -67.8% → -26.2%;
# 差异集中在极少数期、每期由一只票主导 (FMP 给 APVO 记 +3,364% 的未复权反向拆股)。
# chain_id 的必要性: ticker 会变会复用; ISIN 把 SPAC 借壳合并 (Bite Acquisition 与
# Above Food 的 ISIN 与 companycode 全同) 且有 36 处区间重叠撞码; 只有 innercode
# 在区分性上不出错, 其连续性缺口由 matrix/gild/us_eq_stock_chain.py 缝合。
MX_HIGH = "gild_us_eq_stock_1d_high"
MX_OPEN = "gild_us_eq_stock_1d_open"
MX_LOW = "gild_us_eq_stock_1d_low"
MX_CLOSE = "gild_us_eq_stock_1d_close"
MX_VOLUME = "gild_us_eq_stock_1d_volume"
# 前复权收盘 / 原始收盘。0.3.37 的"matrix 只出事实、复权在消费层"结构不变 ——
# 四价仍是名义价, build-pack 现算 `名义价 x 因子`。
MX_TOTAL_RETURN_ADJ_FACTOR = "gild_us_eq_stock_1d_adj_factor"
# 池成员轴与支持区间掩码 (chain 轴, 与四价列轴严格一致)
MX_IS_MODELABLE = "gild_us_eq_stock_static_is_modelable"
MX_IS_ACTIVE = "gild_us_eq_stock_1d_is_active"
# 上市/退市端点: gild 的链级区间, 以距 1970-01-01 的天数存 (float32)
MX_SECURITY_LISTED = "gild_us_eq_stock_static_ipo_days"
MX_SECURITY_DELISTED = "gild_us_eq_stock_static_delist_days"
# 身份血缘桥: chain_id ↔ innercode ↔ ticker (供审计与成分股翻译, 非 pack 输入)
MX_CHAIN_LINEAGE = "gild_us_eq_stock_chain_lineage"
# ↓ 0.4.0 起无对应 gild 产出。普通股身份判据 (secucategory==74 ∩ secumarket∈{76,77,78})
#   已内化进 matrix 构建, 不再有独立的身份轴 matrix; 市值走 gild quote 的 marketcap
#   字段但当前不进 pack (0.3.35 起分组与早停权重一律等权, 市值已退出)。
MX_PRIMARY_COMMON_NON_ADR = None
MX_MARKET_CAP_REPAIRED = None


# ══════════════════════════════════════════════════════════════════════════
# 模型组件（镜像 abcm faithful daily/weekly；仅输入字段保留 FMP 适配）
# ══════════════════════════════════════════════════════════════════════════

class ResNet1DBlock(nn.Module):
    """= abcm r2 ResNet1DBlock: conv1(in→out1, k3, valid) → ELU → conv2(out1→out2, k3, valid)
    + shortcut conv(in→out2, k5, valid) 残差相加. 无 BN, bias=False, kaiming_normal init."""

    def __init__(self, in_channels: int, out1: int = RESNET_OUT1,
                 out2: int = RESNET_OUT2, kernel_size: int = KERNEL_SIZE):
        super().__init__()
        self.conv1 = nn.Conv1d(in_channels, out1, kernel_size, padding=0, bias=False)
        self.conv2 = nn.Conv1d(out1, out2, kernel_size, padding=0, bias=False)
        self.shortcut = nn.Conv1d(in_channels, out2, kernel_size=5, padding=0, bias=False)
        for m in self.modules():
            if isinstance(m, nn.Conv1d):
                nn.init.kaiming_normal_(m.weight, mode="fan_out", nonlinearity="relu")

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = F.elu(self.conv1(x))
        out = self.conv2(out)
        return out + self.shortcut(x)


class ResNetFrontend(nn.Module):
    """= abcm r2 ResNetFrontend: 单块 valid 塌窗 (W=5→1) + AdaptiveAvgPool1d(1)."""

    def __init__(self, in_channels: int):
        super().__init__()
        self.block = ResNet1DBlock(in_channels)
        self.pool = nn.AdaptiveAvgPool1d(1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.pool(self.block(x)).squeeze(-1)


class GRUEncoder(nn.Module):
    """双向 GRU (hidden64, 2层)，池化严格使用 ``out[:, -1]``。"""

    def __init__(self, input_dim: int, hidden_dim: int = HIDDEN_DIM,
                 num_layers: int = RNN_LAYERS, dropout: float = DROPOUT):
        super().__init__()
        self.gru = nn.GRU(input_dim, hidden_dim, num_layers, batch_first=True,
                          dropout=dropout if num_layers > 1 else 0.0,
                          bidirectional=True)
        self.output_dim = hidden_dim * 2   # 128

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.gru(x)             # (N, T, hidden*2)
        return out[:, -1]                # (N, hidden*2)


def _cs_zscore(x: torch.Tensor) -> torch.Tensor:
    """手动截面 z-score: (x − x.mean(0)) / (x.std(0) + 1e-5). N≤1 恒等."""
    if x.size(0) > 1:
        return (x - x.mean(dim=0, keepdim=True)) / (x.std(dim=0, keepdim=True) + 1e-5)
    return x


class AlphaHead(nn.Module):
    """FC → 手动截面 z-score (= abcm r2 AlphaHead)."""

    def __init__(self, hidden_dim: int, alpha_count: int):
        super().__init__()
        self.fc = nn.Linear(hidden_dim, alpha_count)

    def forward(self, h: torch.Tensor) -> torch.Tensor:
        return _cs_zscore(self.fc(h))


class ASTGNNRiskHead(nn.Module):
    """= abcm r2 ASTGNNRiskHead: risk 空间图传播 (非对称 m1·m2ᵀ, 去自环 + 残差).
    在 risk_count 维做图传播 (非 hidden 维)."""

    def __init__(self, hidden_dim: int, risk_count: int):
        super().__init__()
        self.project_X = nn.Linear(hidden_dim, risk_count)
        self.fc_m1 = nn.Linear(risk_count, risk_count)
        self.fc_m2 = nn.Linear(risk_count, risk_count)
        self.fc_m3 = nn.Linear(risk_count, risk_count)
        self.fc_out = nn.Linear(risk_count, risk_count)

    def forward(self, h: torch.Tensor) -> torch.Tensor:
        X_proj = self.project_X(h)
        M1, M2, M3 = self.fc_m1(X_proj), self.fc_m2(X_proj), self.fc_m3(X_proj)
        adj = torch.mm(M1, M2.t())
        n_ = adj.size(0)
        eye = torch.eye(n_, device=adj.device, dtype=adj.dtype)
        adj = adj * (1.0 - eye)
        adj = F.relu(adj)
        adj = F.softmax(adj, dim=-1)
        H = X_proj + torch.mm(adj, M3)
        return self.fc_out(H)


class UsAbcmModel(nn.Module):
    """US ABCM faithful Stage-1；诊断只允许同拓扑宽度/正则/几何参数覆盖。

    全模型与损失均使用 fp32。
    """

    def __init__(
        self,
        in_channels: int = len(FIELDS),
        alpha_count: int = N_ALPHA,
        risk_count: int = N_RISK,
        path: str = "weekly",
        hidden_dim: int = HIDDEN_DIM,
        dropout: float = DROPOUT,
        lookback: int | None = None,
    ):
        super().__init__()
        hidden_dim = int(hidden_dim)
        dropout = float(dropout)
        if hidden_dim <= 0:
            raise ValueError(f"hidden_dim 必须为正整数，实际={hidden_dim}")
        if not 0.0 <= dropout < 1.0:
            raise ValueError(f"dropout 必须位于 [0,1)，实际={dropout}")
        _, self.sequence_steps, _ = feature_geometry(path, lookback=lookback)
        self.path = str(path)
        self.hidden_dim = hidden_dim
        self.dropout = dropout
        self.lookback = lookback
        self.resnet = ResNetFrontend(in_channels)
        self.encoder = GRUEncoder(
            RESNET_OUT2, hidden_dim=hidden_dim, dropout=dropout,
        )
        enc_out = self.encoder.output_dim
        self.alpha_head = AlphaHead(enc_out, alpha_count)
        self.risk_head = ASTGNNRiskHead(enc_out, risk_count)
        self._apply_faithful_init()

    def _apply_faithful_init(self) -> None:
        for name, p in self.encoder.gru.named_parameters():
            if "weight" in name:
                nn.init.orthogonal_(p)
            elif "bias" in name:
                nn.init.zeros_(p)
        for head in (self.alpha_head, self.risk_head):
            for m in head.modules():
                if isinstance(m, nn.Linear):
                    nn.init.xavier_uniform_(m.weight)
                    if m.bias is not None:
                        nn.init.zeros_(m.bias)

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        """x: (N, T, C, W) 块图像序列 → dict."""
        if x.dtype != torch.float32:
            x = x.float()
        if x.ndim != 4:
            raise ValueError(f"expected x shape (N,T,C,W), got {tuple(x.shape)}")
        N, T, C, W = x.shape
        expected = (self.sequence_steps, len(FIELDS), GROUP_SIZE)
        if (T, C, W) != expected:
            raise ValueError(f"expected (T,C,W)={expected}, got {(T, C, W)}")
        feat = self.resnet(x.reshape(N * T, C, W)).reshape(N, T, -1)
        h = self.encoder(feat)                               # (N, 128) out-last
        alpha = self.alpha_head(h)                           # (N, 16) 截面 zscore
        risk = _cs_zscore(self.risk_head(h))                # (N, 16) 截面 zscore
        all_factors = torch.cat([alpha, risk], dim=-1)       # (N, 32)
        alpha_pred = alpha.mean(dim=-1)                     # (N,)
        return {"alpha": alpha, "alpha_pred": alpha_pred, "risk": risk,
                "all_factors": all_factors, "h": h}


# ══════════════════════════════════════════════════════════════════════════
# 损失 (= abcm r3 形式: y_mse=rank_cdf(fwd_short), y_rsq=rank_cdf(fwd_long))
# ══════════════════════════════════════════════════════════════════════════

def _zt(y: torch.Tensor) -> torch.Tensor:
    """逐 batch(=单日截面) z-score；全 tensor 分支避免标量 host sync。"""
    s = y.std()
    normalized = (y - y.mean()) / (s + 1e-8)
    return torch.where(s > 1e-8, normalized, y)


def _rsquare_loss(alpha: torch.Tensor, risk: torch.Tensor, y: torch.Tensor) -> torch.Tensor:
    """训练态 R² 项: 回归子 [1, alpha.mean(1), risk] + pinverse;
    ss_res = Σ|y_z − ŷ| (L1); ss_tot = Σ|y_z| (L1, 不去均值); loss = ss_res/ss_tot."""
    alpha = alpha.float()
    risk = risk.float()
    y = y.float()
    n = alpha.size(0)
    sy = y.std()
    normalized = (y - y.mean()) / (sy + 1e-8)
    ys = torch.where(sy > 1e-8, normalized, y)
    alpha_mean = alpha.mean(dim=1, keepdim=True)
    combined = torch.cat([alpha_mean, risk], dim=1)
    ones = torch.ones(n, 1, device=alpha.device, dtype=alpha.dtype)
    Fb = torch.cat([ones, combined], dim=1)
    try:
        beta = torch.linalg.pinv(Fb) @ ys.unsqueeze(-1)
    except RuntimeError:
        beta = torch.linalg.lstsq(Fb, ys.unsqueeze(-1)).solution
    y_pred = (Fb @ beta).squeeze(-1)
    ss_res = (ys - y_pred).abs().sum()
    ss_tot = ys.abs().sum()
    loss = ss_res / (ss_tot + 1e-8)
    return torch.where(ss_tot < 1e-6, torch.zeros_like(loss), loss)


def _ortho_penalty(factors: torch.Tensor) -> torch.Tensor:
    """正交惩罚: zscore → corr=(fnᵀfn)/N → mean(corr²) 含对角."""
    factors = factors.float()
    n = factors.size(0)
    fn = (factors - factors.mean(dim=0, keepdim=True)) \
        / (factors.std(dim=0, keepdim=True) + 1e-8)
    corr = (fn.t() @ fn) / n
    return (corr * corr).mean()


def abcm_loss(outputs: dict, mask: torch.Tensor,
              y_mse: torch.Tensor, y_rsq: torch.Tensor,
              lambda_orth: float = LAMBDA_ORTH,
              w_mse: float = 1.0) -> dict[str, torch.Tensor]:
    """= abcm r3 ABCMLoss.forward 生效路径。

    ``y_mse=rank_cdf(fwd_short)``，``y_rsq=rank_cdf(fwd_long)``；两者在损失内
    各做逐截面 z-score。
    """
    alpha_pred = outputs["alpha_pred"][mask]
    factors = outputs["all_factors"][mask]
    alpha = outputs["alpha"][mask]
    risk = outputs["risk"][mask]
    yr_mse = y_mse[mask]
    yr_rsq = y_rsq[mask]

    alpha_pred = torch.nan_to_num(alpha_pred, nan=0.0, posinf=0.0, neginf=0.0)
    alpha = torch.nan_to_num(alpha, nan=0.0, posinf=0.0, neginf=0.0)
    risk = torch.nan_to_num(risk, nan=0.0, posinf=0.0, neginf=0.0)
    factors = torch.nan_to_num(factors, nan=0.0, posinf=0.0, neginf=0.0)
    yr_mse = torch.nan_to_num(yr_mse, nan=0.0, posinf=0.0, neginf=0.0)
    yr_rsq = torch.nan_to_num(yr_rsq, nan=0.0, posinf=0.0, neginf=0.0)

    if alpha_pred.size(0) < 2:
        zero = alpha_pred.sum() * 0.0
        return {"total": zero, "mse": zero, "rsq": zero, "orth": zero}

    mse_loss = F.mse_loss(alpha_pred, _zt(yr_mse))
    rsq_loss = _rsquare_loss(alpha, risk, yr_rsq)
    orth_loss = _ortho_penalty(factors)
    # SPEC 0.3.33: w_mse 是 alpha 方向项相对联合解释项的权重, 默认 1.0 = 母版口径。
    total = w_mse * mse_loss + rsq_loss + lambda_orth * orth_loss

    safe_zero = torch.nan_to_num(
        alpha_pred, nan=0.0, posinf=0.0, neginf=0.0
    ).sum() * 0.0
    total = torch.where(torch.isfinite(total), total, safe_zero)

    return {"total": total, "mse": mse_loss.detach(),
            "rsq": rsq_loss.detach(), "orth": orth_loss.detach()}


# ══════════════════════════════════════════════════════════════════════════
# 早停指标 (= abcm r2 形式: L2 平方形 R², y = raw fwd_long)
# ══════════════════════════════════════════════════════════════════════════

def eval_rsquare(alpha: np.ndarray, risk: np.ndarray,
                 y: np.ndarray, mask: np.ndarray) -> float:
    """验证态 R² (L2): 回归子 [1, alpha.mean(1), risk] on 逐截面 zscore(y).
    r2 = 1 − Σ(y_z−ŷ)² / Σy_z². y = raw fwd_long 保留 NaN. m<30 → NaN. 越大越好."""
    m = mask.astype(bool) & np.isfinite(y)
    if m.sum() < MIN_CROSS_SECTION:
        return float("nan")
    try:
        a = alpha[m].astype(np.float64)
        r = risk[m].astype(np.float64)
        yy = y[m].astype(np.float64)
        sy = yy.std()
        yz = (yy - yy.mean()) / (sy + 1e-8) if sy > 1e-8 else yy
        Fb = np.concatenate([np.ones((len(yz), 1)), a.mean(axis=1, keepdims=True), r], axis=1)
        beta, *_ = np.linalg.lstsq(Fb, yz, rcond=None)
        y_pred = Fb @ beta
        ss_res = float(((yz - y_pred) ** 2).sum())
        ss_tot = float((yz ** 2).sum()) + 1e-8
        return 1.0 - ss_res / ss_tot
    except Exception:
        return float("nan")


def _average_tie_rank(values: np.ndarray) -> np.ndarray:
    """One-based average ranks, matching scipy.stats.rankdata(method='average')."""
    raw = np.asarray(values, dtype=np.float64)
    _, inverse, counts = np.unique(
        raw, return_inverse=True, return_counts=True
    )
    stops = np.cumsum(counts, dtype=np.float64)
    starts = stops - counts
    average_ranks = (starts + 1.0 + stops) * 0.5
    return average_ranks[inverse]


def rank_ic(pred: np.ndarray, actual: np.ndarray, mask: np.ndarray) -> float:
    """逐日截面 Spearman RankIC (展示用, 不参与早停)."""
    m = mask.astype(bool) & np.isfinite(actual) & np.isfinite(pred)
    if m.sum() < MIN_CROSS_SECTION:
        return float("nan")
    if np.ptp(pred[m]) <= 1e-12 or np.ptp(actual[m]) <= 1e-12:
        return float("nan")
    pred_rank = _average_tie_rank(pred[m])
    actual_rank = _average_tie_rank(actual[m])
    pred_rank -= pred_rank.mean()
    actual_rank -= actual_rank.mean()
    denominator = float(np.sqrt(
        np.dot(pred_rank, pred_rank) * np.dot(actual_rank, actual_rank)
    ))
    if not np.isfinite(denominator) or denominator <= 1e-12:
        return float("nan")
    value = float(np.dot(pred_rank, actual_rank) / denominator)
    return value if np.isfinite(value) else float("nan")


# ══════════════════════════════════════════════════════════════════════════
# 标签 (= abcm r2 rank_cdf)
# ══════════════════════════════════════════════════════════════════════════

def rank_cdf(returns: np.ndarray) -> np.ndarray:
    """逐日截面 秩→经验 CDF (rank + 0.5) / n ∈ (0,1). n<10 整日 NaN.
    非 probit — 可信源 v2.13 订正过此坑."""
    vals = returns.astype(np.float64)
    out = np.full_like(vals, np.nan)
    for t in range(vals.shape[0]):
        row = vals[t]
        valid = ~np.isnan(row)
        n = int(valid.sum())
        if n < 10:
            continue
        ranks = np.argsort(np.argsort(row[valid]))
        out[t, valid] = (ranks + 0.5) / n
    return out.astype(np.float32)


# ══════════════════════════════════════════════════════════════════════════
# SPEC 0.6.0 (r5) 风格通道 —— 8 个量价派生风格 (SPEC 3.7)
# ══════════════════════════════════════════════════════════════════════════

def _cs_rank_zscore(values: np.ndarray, domain: np.ndarray,
                    min_cross_section: int = STYLE_MIN_CROSS_SECTION) -> np.ndarray:
    """逐日在 domain 内做截面 rank -> zscore; 域外与缺失留 NaN (调用方填 0)。

    用 uniform rank 的 zscore 而非原始值 zscore:
      · 对厚尾稳健 (turn / vol / size 分布极偏), 无需 winsorize 自由度;
      · **不含任何除以截面统计量的构造** —— SPEC ⑫ 教训: alpha/风格类量的截面
        均值天然接近 0 且会跨零, 除法在此类量上系统性危险; rank 变换无此风险;
      · 每个截面日分布恒等 (均匀分布的 zscore, 域约 ±1.73), 位置级 scaler 的
        MeanAD winsorize 因此稳定, 不会出现 ⑭ 型 std -> 0 退化。
    """
    T, N = values.shape
    out = np.full((T, N), np.nan, dtype=np.float64)
    for t_idx in range(T):
        row = values[t_idx]
        m = domain[t_idx] & np.isfinite(row)
        n = int(m.sum())
        if n < min_cross_section:
            continue
        # argsort-argsort 得 0..n-1 升序名次 (与 rank_cdf 同法, 平局按出现序)
        ranks = np.argsort(np.argsort(row[m])).astype(np.float64)
        u = (ranks + 0.5) / n
        sd = u.std()
        if sd <= 0:
            continue
        out[t_idx, m] = (u - u.mean()) / sd
    return out


def _rolling_std(frame: pd.DataFrame, window: int, min_periods: int) -> np.ndarray:
    return frame.rolling(window, min_periods=min_periods).std().to_numpy(dtype=np.float64)


def build_style_channels(
    close_adj: np.ndarray,
    close_nominal: np.ndarray,
    volume: np.ndarray,
    market_cap: np.ndarray,
    adv252: np.ndarray,
    domain: np.ndarray,
    *,
    log: object = None,
) -> tuple[np.ndarray, dict]:
    """构造 SPEC 3.7 的 8 个风格通道 -> (T, N, 8) float32, 缺失已填 0。

    参数
    ----
    close_adj      : (T,N) cash-total-return-adjusted close, 用于收益率类通道
    close_nominal  : (T,N) 未复权名义价, 仅用于 turn 的美元成交额
    volume         : (T,N) 当日实际成交量 (不复权)
    market_cap     : (T,N) 市值
    adv252         : (T,N) 过去 252 日日均成交额 (美元, PIT)
    domain         : (T,N) bool, 截面 rank 的域 (liquidity_support)

    PIT 保证: 所有通道只使用 <= t 的数据 —— 全部为后视 rolling 窗口, 无 shift(-n);
    截面 rank 在同一交易日内做, 不跨日。
    """
    def _say(msg: str) -> None:
        if log is not None:
            log(msg)

    T, N = close_adj.shape
    dfa = pd.DataFrame(close_adj.astype(np.float64))
    ret = dfa.pct_change(fill_method=None)
    ret_np = ret.to_numpy(dtype=np.float64)

    # ── 市场代理: 域内等权日收益 (SPEC 3.1 market_proxy) ──────────────────
    masked_ret = np.where(domain & np.isfinite(ret_np), ret_np, np.nan)
    with warnings.catch_warnings():
        # 域为空的日子 (轴起点 / 全休市) nanmean 会告警; 下一行统一按 0 处理
        warnings.simplefilter("ignore", RuntimeWarning)
        mkt = np.nanmean(masked_ret, axis=1)
    mkt = np.where(np.isfinite(mkt), mkt, 0.0)
    mkt_s = pd.Series(mkt)
    _say(f"    style: market proxy = 域内等权, 有效日 {int(np.isfinite(mkt).sum())}/{T}")

    raw: dict[str, np.ndarray] = {}

    # ── 7. mom: 12-1 动量 P[t-21]/P[t-252]-1 ────────────────────────────
    p_skip = dfa.shift(STYLE_MOM_SKIP)
    p_long = dfa.shift(STYLE_MOM_LOOKBACK)
    valid_mom = dfa.notna().rolling(
        STYLE_MOM_LOOKBACK, min_periods=1).sum().to_numpy() >= STYLE_MOM_MIN_PERIODS
    with np.errstate(divide="ignore", invalid="ignore"):
        mom = p_skip.to_numpy() / p_long.to_numpy() - 1.0
    raw["mom"] = np.where(valid_mom, mom, np.nan)

    # ── 8. rev: 1 月反转 P[t]/P[t-21]-1 ─────────────────────────────────
    valid_rev = dfa.notna().rolling(
        STYLE_REV_LOOKBACK, min_periods=1).sum().to_numpy() >= STYLE_REV_MIN_PERIODS
    with np.errstate(divide="ignore", invalid="ignore"):
        rev = dfa.to_numpy() / dfa.shift(STYLE_REV_LOOKBACK).to_numpy() - 1.0
    raw["rev"] = np.where(valid_rev, rev, np.nan)

    # ── 9. vol: 60 日收益标准差 ─────────────────────────────────────────
    raw["vol"] = _rolling_std(ret, STYLE_VOL_WINDOW, STYLE_VOL_MIN_PERIODS)

    # ── 10. beta: cov(R_i, R_m, 252) / var(R_m, 252) ────────────────────
    cov = ret.rolling(STYLE_BETA_WINDOW,
                      min_periods=STYLE_BETA_MIN_PERIODS).cov(mkt_s).to_numpy(dtype=np.float64)
    var = mkt_s.rolling(STYLE_BETA_WINDOW,
                        min_periods=STYLE_BETA_MIN_PERIODS).var().to_numpy(dtype=np.float64)[:, None]
    beta = np.divide(cov, var, out=np.full_like(cov, np.nan),
                     where=np.isfinite(var) & (var > 0))
    raw["beta"] = beta

    # ── 11. ivol: 特质波动 = std(R_i - beta_i * R_m, 60) ────────────────
    resid = ret_np - beta * mkt[:, None]
    raw["ivol"] = _rolling_std(pd.DataFrame(resid), STYLE_IVOL_WINDOW, STYLE_IVOL_MIN_PERIODS)

    # ── 12. size / 13. liq / 14. turn: log 前先剔非正值 ────────────────
    # ★ 质检实测 volume 与 adv252 的 min = 0 (停牌 / 无成交), market_cap min 约 10 万;
    #   log(0) = -inf 会污染整条截面, 故非正值一律转 NaN 再交给截面 rank 排除。
    def _safe_log(arr: np.ndarray) -> np.ndarray:
        a = np.asarray(arr, dtype=np.float64)
        return np.log(np.where(np.isfinite(a) & (a > 0), a, np.nan))

    raw["size"] = _safe_log(market_cap)
    raw["liq"] = _safe_log(adv252)
    dollar_volume = np.asarray(close_nominal, dtype=np.float64) * np.asarray(volume, dtype=np.float64)
    mc = np.asarray(market_cap, dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        turnover = np.where(np.isfinite(mc) & (mc > 0), dollar_volume / mc, np.nan)
    raw["turn"] = _safe_log(turnover)

    # ── 统一后处理: 域内截面 rank -> zscore -> 填 0 ─────────────────────
    audit: dict[str, object] = {"market_proxy": STYLE_MARKET_PROXY, "channels": {}}
    out = np.zeros((T, N, len(STYLE_FIELDS)), dtype=np.float32)
    domain_cells = int(domain.sum())
    for k, name in enumerate(STYLE_FIELDS):
        if name not in raw:
            raise KeyError(f"风格通道 {name} 未构造")
        z = _cs_rank_zscore(raw[name], domain)
        filled = domain & ~np.isfinite(z)
        out[:, :, k] = np.nan_to_num(z, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)
        cov_rate = 1.0 - (int(filled.sum()) / max(domain_cells, 1))
        audit["channels"][name] = {
            "domain_coverage": round(cov_rate, 6),
            "filled_cells": int(filled.sum()),
        }
        _say(f"    style[{k + 6}] {name:5s} 域内覆盖 {cov_rate:.4f} "
             f"(填 0 {int(filled.sum()):,} 格)")
    audit["domain_cells"] = domain_cells
    return out, audit


# ══════════════════════════════════════════════════════════════════════════
# 全局标准化统计量 (= abcm r2 week_norm_stats_full: 均值中心 MeanAD)
# ══════════════════════════════════════════════════════════════════════════

def week_norm_stats_full(fields_arr: np.ndarray, close_arr: np.ndarray,
                         dates: np.ndarray, ref_end: str = REF_END,
                         mad_mult: float = MAD_MULT,
                         lookback: int = LOOKBACK,
                         log_every: int = 0) -> np.ndarray:
    """流式三遍 per-position 统计 → (4, lookback, F) = [lo; hi; mu; std].
    均值中心 MeanAD winsorize (非 median-MAD). 候选日 = dates[t] < ref_end 且 t ≥ lookback."""
    T, N, Fn = fields_arr.shape
    ref_cut = np.datetime64(ref_end)
    cand = [t for t in range(lookback, T) if dates[t] < ref_cut]
    if not cand:
        raise ValueError(f"scaler 无候选日: dates[{lookback}]={dates[lookback]} >= {ref_end}")

    def _blocks():
        for k, t in enumerate(cand):
            win = fields_arr[t - lookback + 1: t + 1].astype(np.float64)
            c = close_arr[t].astype(np.float64)
            c = np.where(np.abs(c) > 1e-8, c, np.nan)
            block = win.transpose(0, 2, 1).copy()
            block[:, PRICE_FIELD_INDICES, :] /= c[None, None, :]
            ok = np.isfinite(block).all(axis=(0, 1)) & np.isfinite(c)
            if log_every and k % log_every == 0:
                print(f"    scaler pass day {k}/{len(cand)} ok={int(ok.sum())}", flush=True)
            if ok.any():
                yield block[:, :, ok]

    s1 = np.zeros((lookback, Fn), dtype=np.float64)
    cnt = np.zeros((lookback, Fn), dtype=np.float64)
    for blk in _blocks():
        s1 += blk.sum(axis=2)
        cnt += blk.shape[2]
    if cnt.max() < 50:
        raise ValueError(f"scaler 完整窗样本不足: max cnt={cnt.max()}")
    mean = np.where(cnt > 0, s1 / np.maximum(cnt, 1.0), 0.0)

    sad = np.zeros((lookback, Fn), dtype=np.float64)
    for blk in _blocks():
        sad += np.abs(blk - mean[:, :, None]).sum(axis=2)
    mad = np.maximum(np.where(cnt > 0, sad / np.maximum(cnt, 1.0), 0.0), 1e-8)
    lo, hi = mean - mad_mult * mad, mean + mad_mult * mad

    sc = np.zeros((lookback, Fn), dtype=np.float64)
    scsq = np.zeros((lookback, Fn), dtype=np.float64)
    for blk in _blocks():
        cl = np.clip(blk, lo[:, :, None], hi[:, :, None])
        sc += cl.sum(axis=2)
        scsq += (cl * cl).sum(axis=2)
    mu = np.where(cnt > 0, sc / np.maximum(cnt, 1.0), 0.0)
    var = np.maximum(np.where(cnt > 0, scsq / np.maximum(cnt, 1.0), 1.0) - mu * mu, 0.0)
    std = np.maximum(np.sqrt(var), 1e-8)

    return np.stack([lo, hi, mu, std]).astype(np.float32)


def feature_geometry(
    path: str,
    *,
    lookback: int | None = None,
) -> tuple[int, int, int]:
    """返回几何；默认 faithful，诊断只允许覆盖 daily lookback。"""
    try:
        geometry = FEATURE_GEOMETRIES[str(path)]
    except KeyError as exc:
        raise ValueError(f"未知 US ABCM feature path: {path!r}") from exc
    default_lookback = int(geometry["lookback"])
    resolved = default_lookback if lookback is None else int(lookback)
    if resolved <= 0 or resolved % GROUP_SIZE:
        raise ValueError(
            f"lookback 必须为 {GROUP_SIZE} 的正整数倍，实际={resolved}"
        )
    if str(path) != "daily" and resolved != default_lookback:
        raise ValueError("0.3.25 lookback 消融只允许 daily")
    return resolved, resolved // GROUP_SIZE, GROUP_SIZE


@lru_cache(maxsize=None)
def _model_state_contract(
    path: str = "weekly",
    alpha_count: int = N_ALPHA,
    risk_count: int = N_RISK,
    hidden_dim: int = HIDDEN_DIM,
    dropout: float = DROPOUT,
    lookback: int | None = None,
) -> dict[str, tuple[tuple[int, ...], torch.dtype]]:
    """Return the exact state contract for one authorized head-width candidate."""
    # Contract discovery must not perturb the canonical training RNG stream.
    with torch.random.fork_rng(devices=[]):
        state = UsAbcmModel(
            path=path,
            alpha_count=int(alpha_count),
            risk_count=int(risk_count),
            hidden_dim=int(hidden_dim),
            dropout=float(dropout),
            lookback=lookback,
        ).state_dict()
    return {
        key: (tuple(value.shape), value.dtype)
        for key, value in state.items()
    }


MODEL_STATE_CONTRACT = _model_state_contract()


def validate_model_state_dict(
    state: dict,
    *,
    context: str,
    path: str = "weekly",
    alpha_count: int = N_ALPHA,
    risk_count: int = N_RISK,
    hidden_dim: int = HIDDEN_DIM,
    dropout: float = DROPOUT,
    lookback: int | None = None,
) -> None:
    """Fail closed on key, tensor shape, FP32 dtype, or finite-value drift."""
    if not isinstance(state, dict) or not state:
        raise ValueError(f"{context} state_dict missing or empty")
    contract = _model_state_contract(
        path=str(path),
        alpha_count=int(alpha_count),
        risk_count=int(risk_count),
        hidden_dim=int(hidden_dim),
        dropout=float(dropout),
        lookback=lookback,
    )
    actual_keys = set(state)
    expected_keys = set(contract)
    if actual_keys != expected_keys:
        missing = sorted(expected_keys - actual_keys)
        extra = sorted(actual_keys - expected_keys)
        raise ValueError(
            f"{context} state_dict keys mismatch: missing={missing[:5]} extra={extra[:5]}"
        )
    for key, value in state.items():
        expected_shape, expected_dtype = contract[key]
        if not isinstance(value, torch.Tensor):
            raise ValueError(f"{context} state_dict[{key}] is not a tensor")
        if tuple(value.shape) != expected_shape:
            raise ValueError(
                f"{context} state_dict[{key}] shape={tuple(value.shape)} "
                f"!= {expected_shape}"
            )
        if value.dtype != expected_dtype or value.dtype != torch.float32:
            raise ValueError(
                f"{context} state_dict[{key}] dtype={value.dtype} != torch.float32"
            )
        if not torch.isfinite(value).all():
            raise ValueError(f"{context} state_dict[{key}] contains non-finite values")


def feature_norm_stats_full(
    fields_arr: np.ndarray,
    close_arr: np.ndarray,
    dates: np.ndarray,
    *,
    path: str,
    lookback: int | None = None,
    ref_end: str = REF_END,
    mad_mult: float = MAD_MULT,
    log_every: int = 0,
) -> np.ndarray:
    """按 faithful 或显式诊断 lookback 拟合独立位置级 scaler。"""
    resolved_lookback, _, _ = feature_geometry(path, lookback=lookback)
    return week_norm_stats_full(
        fields_arr,
        close_arr,
        dates,
        ref_end=ref_end,
        mad_mult=mad_mult,
        lookback=resolved_lookback,
        log_every=log_every,
    )


# ══════════════════════════════════════════════════════════════════════════
# 单日截面样本构造 (= abcm r2 build_day_sample)
# ══════════════════════════════════════════════════════════════════════════

def build_day_sample(fields_arr: np.ndarray, close_arr: np.ndarray, t: int,
                     norm_stats: np.ndarray,
                     y_mask_label: np.ndarray | None,
                     extra_valid: np.ndarray | None = None,
                     gs: int = GROUP_SIZE, sl: int = SEQ_LEN
                     ) -> tuple[np.ndarray, np.ndarray]:
    """交易日 t → (x (N, sl, F, gs) float32, mask (N,) bool)。

    ``y_mask_label=None`` 是无标签 serving 路径；调用方仍须以 pack 中截至 T 的
    ``feature_eligibility`` 作为最终 serving mask。
    """
    T, N, Fn = fields_arr.shape
    x = np.zeros((N, sl, Fn, gs), dtype=np.float32)

    wlc = close_arr[t].astype(np.float64)
    # SPEC 0.6.0 (r5) — ⑭ 修复的 CPU 侧对偶: 与 train_r1._batch_gpu 一样改用
    # **除法** 而非乘倒数, 使 G2「GPU/CPU 两路采样一致」能判 max_diff = 0。
    # float64 下 x*(1/x) 同样可能差 ULP, 只是被精度掩盖; 除法则由 IEEE 754
    # 保证 x/x 精确为 1.0。两路必须用同一运算, 否则一致性回归无意义。
    safe_close = np.where(np.abs(wlc) > 1e-8, wlc, 1.0)

    for g in range(sl):
        g_end = t - g * gs + 1
        g_start = g_end - gs
        if g_start < 0:
            continue
        out_idx = sl - 1 - g
        data = fields_arr[g_start:g_end].astype(np.float64)
        data = data.transpose(1, 2, 0)
        data[:, PRICE_FIELD_INDICES, :] /= safe_close[:, None, None]
        x[:, out_idx, :, :] = data

    valid = np.any(
        np.nan_to_num(x[:, -1, HIGH_FIELD_INDEX, :]) != 0, axis=1
    )
    w0 = max(0, t - gs * sl + 1)
    cw = close_arr[w0:t + 1]
    n_valid = np.sum(np.isfinite(cw) & (cw != 0), axis=0)
    valid = valid & (n_valid >= MIN_WINDOW_DAYS)
    if extra_valid is not None:
        valid = valid & extra_valid

    ni = norm_stats.reshape(4, sl, gs, Fn).transpose(0, 1, 3, 2)
    lo, hi = ni[0][None], ni[1][None]
    mean, std = ni[2][None], ni[3][None]
    np.clip(x, lo, hi, out=x)
    x -= mean
    x /= (std + 1e-8)
    np.nan_to_num(x, copy=False, nan=0.0)

    mask = valid if y_mask_label is None else ((~np.isnan(y_mask_label[t])) & valid)
    return x, mask


def build_feature_path_sample(
    fields_arr: np.ndarray,
    close_arr: np.ndarray,
    t: int,
    norm_stats: np.ndarray,
    *,
    path: str,
    y_mask_label: np.ndarray | None = None,
    lookback: int | None = None,
    extra_valid: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """用同一日度六通道构造 faithful 或显式 daily 诊断几何。"""
    lookback, sequence_steps, group_size = feature_geometry(
        path, lookback=lookback,
    )
    expected = (4, lookback, len(FIELDS))
    if tuple(norm_stats.shape) != expected:
        raise ValueError(
            f"{path} norm_stats 形状应为 {expected}，实际 {tuple(norm_stats.shape)}"
        )
    return build_day_sample(
        fields_arr,
        close_arr,
        t,
        norm_stats,
        y_mask_label,
        extra_valid,
        gs=group_size,
        sl=sequence_steps,
    )
