#!/usr/bin/env python3
"""us_abcm_research r6 — 数据整理 / 特征面板 / 标签构造 (三文件划分之「特征」层)。

SPEC 0.8.0 (⑰): r6 三文件划分 —— 本文件负责**整理数据 + 构建 dataloader**:
matrix 装载、特征面板、**五套标签构造 (A/B/C/D/E)**、掩码与全域判定、位置级 scaler、
逐日样本切片。`factor_r6.py` 负责模型/损失, `train_r6.py` 托管训练/推理。
依赖方向单向: train_r6 → factor_r6 → feature_r6 (本文件不 import 另两个)。

★ r6 相对 r3 的差异**只在标签**:
  · 特征 = r3 的 **6 通道纯量价** [open,high,low,close,volume,ohlc4], d_in 恒为 6
  · universe = r3 的 **identity_support 全可建模池** (不施加 r4 的流动性截断)
  · 模型 / 损失 / 编码器 / 超参 / 费率 与 r3 逐位相同
★ 五套标签见 `LABEL_VARIANTS` 与 `build_labels()`。市值与波动率**只作标签构造的中间量**,
  **不得进入 fields 特征张量** —— 违反即 `validate_feature_panel_contract` 报错。
"""
from __future__ import annotations

import warnings

from functools import lru_cache
from pathlib import Path
import numpy as np
import pandas as pd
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
PATH_VARIANTS = {
    "daily": "us_abcm_daily_r6_label_{variant}",
    "weekly": "us_abcm_weekly_r6_label_{variant}",
}
# ══════════════════════════════════════════════════════════════════════════
# SPEC 0.8.0 (r6): 特征回到 r3 的 6 通道纯量价。**d_in 恒为 6** ——
# r5 的 8 个风格通道已判负 (⑯) 不再引入; r6 的全部改动都在标签侧。
# ══════════════════════════════════════════════════════════════════════════
FIELDS = ("open", "high", "low", "close", "volume", "ohlc4")
PRICE_FIELD_INDICES = (0, 1, 2, 3, 5)
# ── r6 标签构造参数 (SPEC 0.8.0 ⑰) ───────────────────────────────────────
# 这些量**只用于构造标签**, 不进 fields; d_in 恒为 6。
VOL_PAST_WINDOW = 60          # 事前波动率窗口 (相对标准误约 9%)
VOL_PAST_MIN_PERIODS = 30
VOL_FLOOR_QUANTILE = 0.01     # 除法类分母 floor = 域内当日 1% 分位, 防极低波动放大标签
LABEL_MIN_CROSS_SECTION = 50  # 逐日截面 OLS/rank 的最小有效名数
LABEL_VARIANTS = ("baseline", "A", "B", "C", "D", "E")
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
# ── SPEC 0.9.0 ⑱ universe_v090 的两道剔除门 (用户 2026-09-09) ───────────────
# 上市年限门: **自然日**, 非交易日 —— 用户确认的剔除量表按自然日算。
MIN_LISTED_DAYS = 365
# 退市公告门: t < delist_announce 才保留。无退市记录 (NaN) 的链恒保留。
APPLY_DELIST_ANNOUNCE_CUT = True

RESEARCH_UNIVERSE_POLICY_ID = "matrix_layer_identity_seasoned_nodelist_v0900"  # r7: r6 全域 + 上市满1年 + 剔已公告退市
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
    # SPEC 0.8.0 (r6): schema v4 —— 特征回到 r3 的 6 通道 (与 v2 逐位相同),
    # 但**标签**按变体改造, 故 identity 必须与 v2 区分, 防止 r3 的 pack/checkpoint 被误加载。
    "schema": "aqh.us_abcm.features.v4",
    "fields": list(FIELDS),
    "price_field_indices": list(PRICE_FIELD_INDICES),
    "volume_field_index": VOLUME_FIELD_INDEX,
    "derived_fields": {
        "ohlc4": "(open+high+low+close)/4",
    },
    "scaler_ref_end": REF_END,
    # ★ r6 的改动全部在标签侧; 特征与 r3 相同
    "label_variants": {
        "A": "resid(fwd ~ log(market_cap)) 逐日截面 OLS, 两个标签都改",
        "B": "fwd10 / vol60_past (事前 Sharpe), 只改 MSE 项",
        "C": "resid(fwd ~ vol60_past) 逐日截面 OLS, 两个标签都改",
        "D": "fwd10 / vol_fut10, 只改 MSE 项",
        "E": "resid(fwd ~ vol_fut{h}) 同期对齐, 两个标签都改",
        "baseline": "r3 原口径 rank_cdf(fwd), 不改 (仅作 pack 内对照)",
    },
    "label_side_inputs": {
        "matrices": [MX_STYLE_MARKET_CAP],
        "derived": ["vol60_past", "vol_fut10", "vol_fut20"],
        "usage": "label_construction_only",
        "forbidden_in": ["fields", "inference", "serving"],
        "note": "★ 市值与波动率只作标签构造中间量; d_in 恒为 6, 推理路径不消费这些量",
    },
    "universe_policy": {
        "id": RESEARCH_UNIVERSE_POLICY_ID,
        "excluded_symbols": list(RESEARCH_EXCLUDED_SYMBOLS),
        "scope": "us_abcm_research_pack_scaler_train_serving_formal",
        "raw_matrix_mutation": False,
        # ★ r6 回到 r3 全域: 不施加 r4 的流动性截断 (用户 2026-09-08 裁定:
        #   r4 的 universe 截断"结果也没什么效果", r6 解决的是同一问题, 故基准取 r3)
        "liquidity_domain": None,
        "domain": "identity_support (全可建模池, 与 r3 一致)",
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
# SPEC 0.9.0 ⑱: 退市**公告**日 (≠ 上面的最晚交易日)。源 = secu_changes 的 1101「上市→终止」
# 事件的 infopubldate (缺失回退 effectivedate)。★ 公告中位提前 0 天, 只能做「公告日起剔除」,
# 不能做提前预警; 严禁用生效日前 N 日反推 (前视)。
MX_DELIST_ANNOUNCE = "gild_us_eq_stock_static_delist_announce_days"
# 身份血缘桥: chain_id ↔ innercode ↔ ticker (供审计与成分股翻译, 非 pack 输入)
MX_CHAIN_LINEAGE = "gild_us_eq_stock_chain_lineage"
# ↓ 0.4.0 起无对应 gild 产出。普通股身份判据 (secucategory==74 ∩ secumarket∈{76,77,78})
#   已内化进 matrix 构建, 不再有独立的身份轴 matrix; 市值走 gild quote 的 marketcap
#   字段但当前不进 pack (0.3.35 起分组与早停权重一律等权, 市值已退出)。
MX_PRIMARY_COMMON_NON_ADR = None
MX_MARKET_CAP_REPAIRED = None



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



def _cs_rank_zscore(values: np.ndarray, domain: np.ndarray,
                    min_cross_section: int = MIN_CROSS_SECTION) -> np.ndarray:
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



# ══════════════════════════════════════════════════════════════════════════
# SPEC 0.8.0 (r6) 五套标签构造 —— 这是 r6 相对 r3 的**唯一**差异
# ══════════════════════════════════════════════════════════════════════════
#
#   变体   调整对象              方式        y_mse (fwd_short)          y_rsq/早停 (fwd_long)
#   ----   ------------------    --------    -----------------------    ----------------------
#   base   —                     —           rank_cdf(fwd_s)            rank_cdf(fwd_l)      = r3
#   A      log(market_cap)       OLS 残差    rank_cdf(resid)            rank_cdf(resid)
#   B      过去60日已实现波动率   除法        rank_cdf(fwd_s/vol_past)   **不变**
#   C      过去60日已实现波动率   OLS 残差    rank_cdf(resid)            rank_cdf(resid)
#   D      未来同期已实现波动率   除法        rank_cdf(fwd_s/vol_fut_s)  **不变**
#   E      未来同期已实现波动率   OLS 残差    rank_cdf(resid)            rank_cdf(resid)
#
# 除法类 (B/D) 只改 MSE 项 —— 除法改变标签量纲与分布, 用于早停会使选点口径与 r3 不可比;
#   保持早停不变即让「选点标准」与 r3 严格可比, 差异压在训练目标一处 (用户 2026-09-08 裁定)。
# 残差类 (A/C/E) 两个标签一并改 —— 残差不改变量纲 (仍是收益单位), 一并改使训练目标与
#   早停口径内部自洽。
#
# ★ 前视性质: 标签**本就允许使用未来信息** (既有 fwd_short/fwd_long 即是), 故 D/E 的未来
#   波动率不构成前视。硬约束只有一条: 这些量不得进入 fields —— 见 validate_feature_panel_contract。


def realized_vol_past(close_adj: np.ndarray,
                      window: int = VOL_PAST_WINDOW,
                      min_periods: int = VOL_PAST_MIN_PERIODS) -> np.ndarray:
    """过去 window 日已实现波动率 (事前, t 时刻可见)。"""
    ret = pd.DataFrame(close_adj.astype(np.float64)).pct_change(fill_method=None)
    return ret.rolling(window, min_periods=min_periods).std().to_numpy(dtype=np.float64)


def realized_vol_future(close_adj: np.ndarray, horizon: int) -> np.ndarray:
    """未来 horizon 日已实现波动率, 与 `_forward_returns` 的区间对齐。

    `_forward_returns` 定义 out[t] = close[t+h+1]/close[t+1] - 1, 即持有区间是
    (t+1, t+h+1]。故这里统计同一区间内的日收益标准差。
    """
    arr = np.asarray(close_adj, dtype=np.float64)
    T = arr.shape[0]
    ret = pd.DataFrame(arr).pct_change(fill_method=None).to_numpy(dtype=np.float64)
    out = np.full_like(arr, np.nan)
    for t in range(T):
        a, b = t + 2, t + horizon + 2      # 收益序列上对应 (t+1, t+h+1]
        if b > T:
            break
        win = ret[a - 1:b - 1]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            out[t] = np.nanstd(win, axis=0, ddof=1)
    return out


def _cs_ols_residual(y: np.ndarray, x: np.ndarray, domain: np.ndarray,
                     min_cross_section: int = LABEL_MIN_CROSS_SECTION) -> np.ndarray:
    """逐日截面把 y 对 x 做 OLS 取残差 (含截距)。域外与无效位置返回 NaN。"""
    out = np.full_like(y, np.nan, dtype=np.float64)
    for t in range(y.shape[0]):
        m = domain[t] & np.isfinite(y[t]) & np.isfinite(x[t])
        n = int(m.sum())
        if n < min_cross_section:
            continue
        yy = y[t][m]
        X = np.column_stack([np.ones(n), x[t][m]])
        try:
            beta, *_ = np.linalg.lstsq(X, yy, rcond=None)
        except np.linalg.LinAlgError:
            continue
        out[t][m] = yy - X @ beta
    return out


def _cs_divide(y: np.ndarray, denom: np.ndarray, domain: np.ndarray,
               floor_q: float = VOL_FLOOR_QUANTILE) -> np.ndarray:
    """y / denom, 分母按域内当日 floor_q 分位设下限。

    波动率恒为正故无跨零风险 ([[cross-zero-denominator-trap]] 说的符号反转不会发生),
    但极低波动标的会把标签放大到失真, 故设 floor。
    """
    out = np.full_like(y, np.nan, dtype=np.float64)
    for t in range(y.shape[0]):
        m = domain[t] & np.isfinite(y[t]) & np.isfinite(denom[t]) & (denom[t] > 0)
        n = int(m.sum())
        if n < LABEL_MIN_CROSS_SECTION:
            continue
        d = denom[t][m]
        floor = np.quantile(d, floor_q)
        if not np.isfinite(floor) or floor <= 0:
            floor = np.finfo(np.float64).tiny
        out[t][m] = y[t][m] / np.maximum(d, floor)
    return out


def build_labels(variant: str,
                 fwd_short: np.ndarray,
                 fwd_long: np.ndarray,
                 domain: np.ndarray,
                 *,
                 log_market_cap: np.ndarray | None = None,
                 vol_past: np.ndarray | None = None,
                 vol_fut_short: np.ndarray | None = None,
                 vol_fut_long: np.ndarray | None = None,
                 log=None) -> dict:
    """按变体构造 (y_mse, y_rsq, y_eval, y_eval_raw)。

    返回的 y_mse / y_rsq / y_eval 均为 rank_cdf 后的值; y_eval_raw 恒为**原始** fwd_long
    (IC 旁路, 用于保持"对 raw 收益预测力"这一独立读数, 与 r3 一致, 任何变体都不改)。
    """
    if variant not in LABEL_VARIANTS:
        raise ValueError(f"未知标签变体 {variant!r}; 允许 {LABEL_VARIANTS}")

    def _say(m):
        if log is not None:
            log(m)

    s = np.where(domain, fwd_short, np.nan)
    l = np.where(domain, fwd_long, np.nan)

    if variant == "baseline":
        ms, ml = s, l
    elif variant == "A":
        if log_market_cap is None:
            raise ValueError("变体 A 需要 log_market_cap")
        ms = _cs_ols_residual(s, log_market_cap, domain)
        ml = _cs_ols_residual(l, log_market_cap, domain)
    elif variant == "B":
        if vol_past is None:
            raise ValueError("变体 B 需要 vol_past")
        ms, ml = _cs_divide(s, vol_past, domain), l          # 只改 MSE 项
    elif variant == "C":
        if vol_past is None:
            raise ValueError("变体 C 需要 vol_past")
        ms = _cs_ols_residual(s, vol_past, domain)
        ml = _cs_ols_residual(l, vol_past, domain)
    elif variant == "D":
        if vol_fut_short is None:
            raise ValueError("变体 D 需要 vol_fut_short")
        ms, ml = _cs_divide(s, vol_fut_short, domain), l     # 只改 MSE 项
    else:  # E
        if vol_fut_short is None or vol_fut_long is None:
            raise ValueError("变体 E 需要 vol_fut_short / vol_fut_long")
        ms = _cs_ols_residual(s, vol_fut_short, domain)
        ml = _cs_ols_residual(l, vol_fut_long, domain)

    y_mse = rank_cdf(ms)
    y_rsq = rank_cdf(ml)
    cov_s = float(np.isfinite(ms[domain]).mean()) if domain.any() else float("nan")
    cov_l = float(np.isfinite(ml[domain]).mean()) if domain.any() else float("nan")
    _say(f"    label[{variant}] 域内有效率 y_mse={cov_s:.4f} y_rsq={cov_l:.4f}")
    return {
        "y_mse": y_mse,
        "y_rsq": y_rsq,
        "y_eval": y_rsq.astype(np.float32),        # 早停指标 = y_rsq (与 r3 结构一致)
        "y_eval_raw": l.astype(np.float32),        # IC 旁路恒用原始 fwd_long
        "audit": {"variant": variant, "y_mse_coverage": round(cov_s, 6),
                   "y_rsq_coverage": round(cov_l, 6)},
    }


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
