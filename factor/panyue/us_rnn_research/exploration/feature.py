#!/usr/bin/env python3
"""us_rnn_research 特征层 — 数据加载 / 规模通道 / pack 扩维 / dataloader。

SPEC 0.1.1 §4.7 三文件划分的第一层。职责边界:
  · 本文件: 读 matrix → 派生 7 通道 → pack 扩维 (继承 abcm r3) → scaler → GPU 常驻包
  · train.py: 模型 / 损失 / 训练 / 推理 (import 本文件)
  · factor.py: BaseFactor 推理壳 (P5 standalone, **不 import 本文件**)

## 与 us_abcm_research 的关系 (SPEC §5.3)

本项目是 abcm r3 weekly 的**受控对照**, 故 pack 不重建而是**继承源 pack 增量扩维**:

    源 pack (abcm, 只读) ──┬─ 逐字继承: dates / symbols / close_adj / y_* /
                           │            base_train_mask / feature_eligibility
                           └─ A1 硬门: 本文件从 matrix **独立重算**的前 6 通道与
                                       源 pack 逐元素相等 (atol=0), 不等即 fail-closed

A1 不是同义反复 —— 它验证的是本文件的数据管线 (复权口径 / 轴对齐 / 池投影) 与 abcm
等价。将来源 pack 不可得时 (handoff 交付), 凭本文件即可重建等价 pack。

## 为什么 feature_eligibility 继承而不重算

`_server_feat_day_availability` 的判定是 `available |= (标准化后 != 0)` 跨特征维取**或**。
规模通道对市值缺失的标的填 0, 而 `(clip(0,lo,hi) − mu) / std` 在 `mu ≠ 0` 时**不等于 0** ——
让第 7 维参与会把"完全没有价格数据、只是市值缺失被填了 0"的标的错误地判成可用。
语义上也应如此: "这只票今天有没有数据"是价格通道的判据, 规模通道不构成准入条件。

## P14 工程标准

`GpuPack` 把 fields / close / labels / scaler 一次性常驻 GPU, per-step 采样全 torch 算子;
CPU 路径仅作 selftest fallback。ep 级中继保护在 train.py。
"""
from __future__ import annotations

import argparse
import json
import warnings
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

RESEARCH_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# ══════════════════════════════════════════════════════════════════════════
# SPEC 契约常量
# ══════════════════════════════════════════════════════════════════════════

VARIANT = "us_rnn_weekly_r1_ohlcv_ohlc4_logcap"   # SPEC §3.4
ROUND_NAME = "r1"
PACK_SCHEMA_VERSION = 1                            # SPEC §3.4 artifact_schema

# SPEC §3.1 d_in=7, 字段顺序不可漂移
FIELDS = ("open", "high", "low", "close", "volume", "ohlc4", "logcap_z")
PRICE_FIELD_INDICES = (0, 1, 2, 3, 5)   # 除以窗口末日复权 close 的五个通道
VOLUME_FIELD_INDEX = 4
CAP_FIELD_INDEX = 6
HIGH_FIELD_INDEX = 1

# SPEC §3.1 geometry (weekly)
GROUP_SIZE = 5
SEQ_LEN = 30
LOOKBACK = GROUP_SIZE * SEQ_LEN          # 150

# SPEC §3.1 scaler / 准入
REF_END = "2019-01-01"                   # preprocess_anchor: < 2019
MAD_MULT = 7.5                           # 位置级 scaler 的 MeanAD 截尾倍数
CAP_WINSOR_MAD = 5.0                     # SPEC §3.1 cap_winsorize [假设]
MIN_WINDOW_DAYS = 2
MIN_CROSS_SECTION = 30                   # SPEC §3.3
PANEL_START = "2006-01-01"               # 与 abcm r3 pack 同起点

# SPEC §3.3 标签窗 (与 abcm r3 同)
SHORT_HORIZON = 10                       # MSE 项: raw fwd_short
LONG_HORIZON = 20                        # RankIC 项: rank_cdf(fwd_long)

# SPEC §5.1 matrix 依赖 (gild chain_id 轴)
MX_OPEN = "gild_us_eq_stock_1d_open"
MX_HIGH = "gild_us_eq_stock_1d_high"
MX_LOW = "gild_us_eq_stock_1d_low"
MX_CLOSE = "gild_us_eq_stock_1d_close"
MX_VOLUME = "gild_us_eq_stock_1d_volume"
MX_ADJ_FACTOR = "gild_us_eq_stock_1d_adj_factor"
MX_MARKET_CAP = "gild_us_eq_stock_1d_market_cap"     # ★ 本项目新增
MX_IS_MODELABLE = "gild_us_eq_stock_static_is_modelable"
MX_IS_ACTIVE = "gild_us_eq_stock_1d_is_active"

DYNAMIC_MATRIX_NAMES = (
    MX_OPEN, MX_HIGH, MX_LOW, MX_CLOSE, MX_VOLUME, MX_ADJ_FACTOR, MX_MARKET_CAP,
)

# 源 pack (abcm r3 weekly, 只读)
SOURCE_PACK = (
    ROOT / "factor" / "panyue" / "us_abcm_research" / "rounds" / "r3" / "cache"
    / "pack_us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri.pt"
)
SOURCE_FIELDS = ("open", "high", "low", "close", "volume", "ohlc4")

ROUND_DIR = Path(
    os.environ.get("AQH_FACTOR_ROUND_DIR") or (RESEARCH_DIR / "rounds" / ROUND_NAME)
)
PACK_PATH = ROUND_DIR / "cache" / f"pack_{VARIANT}.pt"


def _log(message: str) -> None:
    print(f"[feature] {message}", flush=True)


# ══════════════════════════════════════════════════════════════════════════
# matrix 读取 (SPEC §5.1)
# ══════════════════════════════════════════════════════════════════════════

def load_wide(name: str) -> pd.DataFrame:
    """MatrixAdapter 读全历史 → wide [date × symbol]; 双 index 取 ann_date 层去重。"""
    from quant_core.data.adapter import MatrixAdapter

    frame = MatrixAdapter(ROOT / ".data" / "matrix").get_matrix(name)
    if isinstance(frame.index, pd.MultiIndex):
        idx = pd.to_datetime(frame.index.get_level_values(0))
        frame = frame.copy()
        frame.index = idx
        frame = frame[~frame.index.duplicated(keep="last")]
    frame.index = pd.to_datetime(frame.index)
    return frame.sort_index()


def total_return_adjusted(name: str, adj_factor: pd.DataFrame) -> pd.DataFrame:
    """清洗名义价 × 全收益复权因子 (SPEC §3.1: 复权在消费层做)。

    任何要算收益的地方都必须走本函数 —— 直接用名义价会把拆股跳变当成真实收益。
    """
    nominal = load_wide(name)
    return nominal * adj_factor.reindex(index=nominal.index, columns=nominal.columns)


def universe_axis(source_symbols: list[str]) -> tuple[list[str], dict]:
    """股票轴 = matrix 可建模池 ∩ 数据列 (SPEC §3.1 universe, 沿用 abcm r3 宽域)。

    universe 职能在 matrix 层, factor 侧只做投影 —— 复算既会漂移也违反 P2。
    """
    modelable = load_wide(MX_IS_MODELABLE)
    if modelable.empty:
        raise ValueError(f"{MX_IS_MODELABLE} 为空")
    flag = pd.to_numeric(modelable.iloc[-1], errors="coerce")
    pool = set(flag.index[flag.eq(1.0)].astype(str))
    selected = [s for s in source_symbols if str(s) in pool]
    audit = {
        "source_symbols": len(source_symbols),
        "pool_symbols_total": int(flag.eq(1.0).sum()),
        "selected_symbols": len(selected),
        "off_pool_dropped": len(source_symbols) - len(selected),
        "universe_source_matrix": MX_IS_MODELABLE,
        "universe_policy": "abcm_r3_wide_domain_matrix_pool_projection",
        "point_in_time": False,
    }
    if len(selected) < MIN_CROSS_SECTION:
        raise ValueError(f"池内股票轴过小: {audit}")
    return selected, audit


def identity_support(
    dates: pd.DatetimeIndex, symbols: list[str]
) -> tuple[np.ndarray, dict]:
    """支持区间掩码 = matrix 池层 is_active (SPEC §3.1); factor 侧不复算。"""
    active = load_wide(MX_IS_ACTIVE)
    missing = [s for s in symbols if s not in active.columns]
    if missing:
        raise ValueError(
            f"{MX_IS_ACTIVE} 缺 {len(missing)} 个 symbol 列 (样例 {missing[:10]}); "
            "股票轴与池层不一致"
        )
    values = active.reindex(index=dates, columns=symbols).to_numpy(dtype="float64")
    support = np.isfinite(values) & (values > 0.5)
    audit = {
        "support_source_matrix": MX_IS_ACTIVE,
        "supported_stock_days": int(support.sum()),
        "total_stock_days": int(support.size),
        "point_in_time": False,
    }
    return support.astype(bool), audit


# ══════════════════════════════════════════════════════════════════════════
# 规模通道 (SPEC §4.1)
# ══════════════════════════════════════════════════════════════════════════

def build_cap_channel(
    cap_arr: np.ndarray, support: np.ndarray
) -> tuple[np.ndarray, dict]:
    """log 市值 → 域内 ±5·MAD 截尾 → 域内逐日截面 z-score → 缺失填 0。

    对窗口内**每个日期各自**计算 (不只是末日), 域 = `identity_support` (与标签排名同域)。
    方向: 值越大 = 当日截面里市值越大; 缺失填 0 落在截面中位规模位置 (SPEC.9 R2)。
    """
    if cap_arr.shape != support.shape:
        raise ValueError(f"cap {cap_arr.shape} != support {support.shape}")
    values = np.asarray(cap_arr, dtype="float64").copy()
    values[~support] = np.nan
    values[~np.isfinite(values) | (values <= 0)] = np.nan
    with np.errstate(invalid="ignore", divide="ignore"):
        logged = np.log(values)
    finite = np.isfinite(logged)
    per_day = finite.sum(axis=1)
    # 早年有整日无市值的截面, nanmedian/nanmean 会对全 NaN 行发 RuntimeWarning;
    # 这些行由下面的 `thin` 判定整天置 0, 警告本身无信息量, 显式静音。
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        # 域内逐日中位数与 MAD (对极端市值稳健), 用于截尾
        median = np.nanmedian(np.where(finite, logged, np.nan), axis=1, keepdims=True)
        mad = np.nanmedian(
            np.where(finite, np.abs(logged - median), np.nan), axis=1, keepdims=True
        )
        mad = np.where(np.isfinite(mad) & (mad > 1e-8), mad, 1e-8)
        lo, hi = median - CAP_WINSOR_MAD * mad, median + CAP_WINSOR_MAD * mad
        clipped = np.clip(logged, lo, hi)
        mean = np.nanmean(np.where(finite, clipped, np.nan), axis=1, keepdims=True)
        std = np.nanstd(np.where(finite, clipped, np.nan), axis=1, keepdims=True)
        zscored = (clipped - mean) / (std + 1e-8)
    # 逐日有效样本过少的日整天置 0 (截面统计量无意义)
    thin = (per_day < MIN_CROSS_SECTION)[:, None]
    zscored = np.where(thin, 0.0, zscored)
    channel = np.nan_to_num(zscored, nan=0.0, posinf=0.0, neginf=0.0)

    audit = {
        "cap_source_matrix": MX_MARKET_CAP,
        "finite_stock_days": int(finite.sum()),
        "total_stock_days": int(finite.size),
        "coverage": round(float(finite.sum()) / float(max(finite.size, 1)), 6),
        "days_below_min_cross_section": int(thin.sum()),
        "winsor_mad_mult": CAP_WINSOR_MAD,
        "missing_fill": 0.0,
        "domain": "identity_support",
    }
    return channel.astype(np.float32), audit


def cap_coverage_by_year(
    channel: np.ndarray, cap_arr: np.ndarray, support: np.ndarray,
    dates: np.ndarray,
) -> pd.DataFrame:
    """逐年记录规模通道的非零占比 — SPEC.9 R2 监控项 ③ 的对账入口。"""
    finite = np.isfinite(cap_arr) & (cap_arr > 0) & support
    years = pd.DatetimeIndex(dates).year
    frame = pd.DataFrame(
        {
            "year": years,
            "cap_finite": finite.sum(axis=1),
            "in_domain": support.sum(axis=1),
            "channel_nonzero": (channel != 0).sum(axis=1),
        }
    )
    grouped = frame.groupby("year").mean().round(1)
    grouped["cap_cover"] = (grouped.cap_finite / grouped.in_domain).map(
        lambda v: f"{v:.1%}"
    )
    return grouped


# ══════════════════════════════════════════════════════════════════════════
# 标签 (SPEC §3.1) — 与 abcm r3 同一实现, 用于交叉验证 + 生成 raw 短窗标签
# ══════════════════════════════════════════════════════════════════════════

def forward_returns(close: np.ndarray, horizon: int) -> np.ndarray:
    """T+1 建仓到 T+1+horizon 平仓的前瞻收益 (SPEC §4.5: `close[t+h+1]/close[t+1] − 1`)。"""
    total, n_symbols = close.shape
    out = np.full((total, n_symbols), np.nan, dtype=np.float64)
    if total <= horizon + 1:
        return out
    with np.errstate(invalid="ignore", divide="ignore"):
        out[: total - horizon - 1] = close[horizon + 1:] / close[1: total - horizon] - 1.0
    return out


def rank_cdf(returns: np.ndarray) -> np.ndarray:
    """逐日截面 秩 → 经验 CDF `(rank + 0.5) / n` ∈ (0,1); n < 10 整日 NaN。"""
    values = returns.astype(np.float64)
    out = np.full_like(values, np.nan)
    for t in range(values.shape[0]):
        row = values[t]
        valid = ~np.isnan(row)
        n = int(valid.sum())
        if n < 10:
            continue
        ranks = np.argsort(np.argsort(row[valid]))
        out[t, valid] = (ranks + 0.5) / n
    return out.astype(np.float32)


# ══════════════════════════════════════════════════════════════════════════
# 位置级 scaler (SPEC §3.1; 与 abcm 同算法, 通道数 6 → 7)
# ══════════════════════════════════════════════════════════════════════════

def fit_position_scaler(
    fields_arr: np.ndarray,
    close_arr: np.ndarray,
    dates: np.ndarray,
    *,
    lookback: int = LOOKBACK,
    ref_end: str = REF_END,
    mad_mult: float = MAD_MULT,
    log_every: int = 0,
) -> np.ndarray:
    """流式三遍 per-position 统计 → (4, lookback, F) = [lo; hi; mu; std]。

    均值中心 MeanAD winsorize (非 median-MAD)。候选日 = `dates[t] < ref_end` 且 `t >= lookback`。
    候选样本门 `ok` 跨所有通道取 finite-and —— 规模通道已 fillna 0 (有限), 故 `ok` 与
    abcm 6 通道时**完全相同**, 这正是前 6 维统计量能与源 pack 逐元素相等的原因。
    """
    total, _, n_fields = fields_arr.shape
    ref_cut = np.datetime64(ref_end)
    candidates = [t for t in range(lookback, total) if dates[t] < ref_cut]
    if not candidates:
        raise ValueError(f"scaler 无候选日: dates[{lookback}]={dates[lookback]} >= {ref_end}")

    def _blocks():
        for k, t in enumerate(candidates):
            window = fields_arr[t - lookback + 1: t + 1].astype(np.float64)
            close = close_arr[t].astype(np.float64)
            close = np.where(np.abs(close) > 1e-8, close, np.nan)
            block = window.transpose(0, 2, 1).copy()
            block[:, PRICE_FIELD_INDICES, :] /= close[None, None, :]
            ok = np.isfinite(block).all(axis=(0, 1)) & np.isfinite(close)
            if log_every and k % log_every == 0:
                _log(f"  scaler pass day {k}/{len(candidates)} ok={int(ok.sum())}")
            if ok.any():
                yield block[:, :, ok]

    sum1 = np.zeros((lookback, n_fields), dtype=np.float64)
    count = np.zeros((lookback, n_fields), dtype=np.float64)
    for block in _blocks():
        sum1 += block.sum(axis=2)
        count += block.shape[2]
    if count.max() < 50:
        raise ValueError(f"scaler 完整窗样本不足: max cnt={count.max()}")
    mean = np.where(count > 0, sum1 / np.maximum(count, 1.0), 0.0)

    sum_ad = np.zeros((lookback, n_fields), dtype=np.float64)
    for block in _blocks():
        sum_ad += np.abs(block - mean[:, :, None]).sum(axis=2)
    mean_ad = np.maximum(np.where(count > 0, sum_ad / np.maximum(count, 1.0), 0.0), 1e-8)
    lo, hi = mean - mad_mult * mean_ad, mean + mad_mult * mean_ad

    sum_c = np.zeros((lookback, n_fields), dtype=np.float64)
    sum_sq = np.zeros((lookback, n_fields), dtype=np.float64)
    for block in _blocks():
        clipped = np.clip(block, lo[:, :, None], hi[:, :, None])
        sum_c += clipped.sum(axis=2)
        sum_sq += (clipped * clipped).sum(axis=2)
    mu = np.where(count > 0, sum_c / np.maximum(count, 1.0), 0.0)
    var = np.maximum(
        np.where(count > 0, sum_sq / np.maximum(count, 1.0), 1.0) - mu * mu, 0.0
    )
    std = np.maximum(np.sqrt(var), 1e-8)
    return np.stack([lo, hi, mu, std]).astype(np.float32)


# ══════════════════════════════════════════════════════════════════════════
# 单日截面样本 (SPEC §4.0/§4.2)
# ══════════════════════════════════════════════════════════════════════════

def build_day_sample(
    fields_arr: np.ndarray,
    close_arr: np.ndarray,
    t: int,
    norm_stats: np.ndarray,
    y_mask_label: np.ndarray | None = None,
    extra_valid: np.ndarray | None = None,
    *,
    group_size: int = GROUP_SIZE,
    seq_len: int = SEQ_LEN,
) -> tuple[np.ndarray, np.ndarray]:
    """交易日 t → (x (N, seq_len, F, group_size) float32, mask (N,) bool)。

    `y_mask_label=None` 是无标签 serving 路径; 调用方仍须以 pack 的
    `feature_eligibility` 作为最终 serving mask (serving 不读任何标签, SPEC §4.5)。
    """
    _, n_symbols, n_fields = fields_arr.shape
    expected = (4, group_size * seq_len, n_fields)
    if tuple(norm_stats.shape) != expected:
        raise ValueError(f"norm_stats 应为 {expected}, 实际 {tuple(norm_stats.shape)}")

    x = np.zeros((n_symbols, seq_len, n_fields, group_size), dtype=np.float32)
    last_close = close_arr[t].astype(np.float64)
    last_close = np.where(np.abs(last_close) > 1e-8, last_close, 1.0)
    inv_close = (1.0 / last_close).astype(np.float64)

    for g in range(seq_len):
        end = t - g * group_size + 1
        start = end - group_size
        if start < 0:
            continue
        data = fields_arr[start:end].astype(np.float64).transpose(1, 2, 0)
        data[:, PRICE_FIELD_INDICES, :] *= inv_close[:, None, None]
        x[:, seq_len - 1 - g, :, :] = data

    valid = np.any(np.nan_to_num(x[:, -1, HIGH_FIELD_INDEX, :]) != 0, axis=1)
    window_start = max(0, t - group_size * seq_len + 1)
    close_window = close_arr[window_start: t + 1]
    n_valid = np.sum(np.isfinite(close_window) & (close_window != 0), axis=0)
    valid = valid & (n_valid >= MIN_WINDOW_DAYS)
    if extra_valid is not None:
        valid = valid & extra_valid

    stats = norm_stats.reshape(4, seq_len, group_size, n_fields).transpose(0, 1, 3, 2)
    np.clip(x, stats[0][None], stats[1][None], out=x)
    x -= stats[2][None]
    x /= stats[3][None] + 1e-8
    np.nan_to_num(x, copy=False, nan=0.0)

    mask = valid if y_mask_label is None else ((~np.isnan(y_mask_label[t])) & valid)
    return x, mask


# ══════════════════════════════════════════════════════════════════════════
# pack 扩维 (SPEC §5.3) — 继承 abcm r3 weekly pack + 第 7 通道
# ══════════════════════════════════════════════════════════════════════════

# A1 硬门 (SPEC §8): 独立重算的前 6 通道必须与源 pack 逐元素相等。
# 两侧都是 float32 且来自同一 matrix + 同一复权口径, 故差异应恰为 0; 留 atol 只为
# 容忍 numpy/pandas 版本间的 reindex 顺序差, 不容忍任何口径差异。
A1_ATOL = 0.0


def load_source_pack(path: Path = SOURCE_PACK) -> dict:
    if not path.exists():
        raise FileNotFoundError(
            f"源 pack 不存在: {path}\n"
            "SPEC §5.3: 源 pack 不可得时须按 abcm SPEC 0.5.0 §5.0 宽域定义重建全部 7 通道"
        )
    _log(f"载入源 pack (只读): {path.name}  {path.stat().st_size / 2**30:.2f} GB")
    return torch.load(path, map_location="cpu", weights_only=False)


def _assert_equal(name: str, new, old, *, atol: float = A1_ATOL) -> dict:
    """A1 硬门的单项断言; 返回审计记录。"""
    new_arr, old_arr = np.asarray(new), np.asarray(old)
    if new_arr.shape != old_arr.shape:
        raise ValueError(f"A1 FAIL [{name}] shape {new_arr.shape} != 源 {old_arr.shape}")
    if new_arr.dtype.kind in "fc":
        both_nan = np.isnan(new_arr) & np.isnan(old_arr)
        diff = np.abs(np.where(both_nan, 0.0, new_arr - old_arr))
        diff = np.nan_to_num(diff, nan=np.inf)
        max_diff = float(diff.max()) if diff.size else 0.0
        n_bad = int((diff > atol).sum())
        if n_bad:
            idx = np.unravel_index(int(np.argmax(diff)), diff.shape)
            raise ValueError(
                f"A1 FAIL [{name}] {n_bad} 个元素超出 atol={atol}; "
                f"max_diff={max_diff:.6g} @ {idx} (新 {new_arr[idx]!r} vs 源 {old_arr[idx]!r})"
            )
        record = {"shape": list(new_arr.shape), "max_abs_diff": max_diff}
    else:
        n_bad = int((new_arr != old_arr).sum())
        if n_bad:
            where = np.argwhere(new_arr != old_arr)[:5]
            raise ValueError(f"A1 FAIL [{name}] {n_bad} 项不等; 样例 idx={where.tolist()}")
        record = {"shape": list(new_arr.shape), "max_abs_diff": 0.0}
    _log(f"  A1 PASS [{name}] shape={record['shape']} max_diff={record['max_abs_diff']:.3g}")
    return record


def _assert_mask_equal(name: str, new: np.ndarray, old: np.ndarray) -> dict:
    """比对"有值模式 + 逐日有效数", 不比数值 —— 用于 rank 标签。

    ★ 为什么 rank 标签不能逐元素比: `rank_cdf` 用 `np.argsort(np.argsort(·))`, 而
    `np.argsort` 默认 quicksort 对**并列值**的相对顺序不稳定。实测差异 100% 落在并列格上
    (抽查 2,345 个差异格全部命中), 并列来源是 fwd 收益恰好相等的标的 —— 主要是价格完全
    没动的那些 (首个差异日 2006-01-03 的并列取值就是 `0.0`, 涉及 12 只)。abcm 自己重跑
    源 pack 也会得到不同的 tie 顺序, 故这不是实现差异。
    **真正验证 `forward_returns` 实现的是 raw 标签的逐元素相等** (实测 max_diff=0)。
    """
    a, b = ~np.isnan(np.asarray(new)), ~np.isnan(np.asarray(old))
    if a.shape != b.shape:
        raise ValueError(f"A1 FAIL [{name}] shape {a.shape} != 源 {b.shape}")
    if not (a == b).all():
        only_new, only_old = int((a & ~b).sum()), int((b & ~a).sum())
        raise ValueError(
            f"A1 FAIL [{name}] 有值模式不一致: 只我有 {only_new:,} / 只源有 {only_old:,}"
        )
    n_new, n_old = a.sum(axis=1), b.sum(axis=1)
    bad_days = int((n_new != n_old).sum())
    if bad_days:
        raise ValueError(f"A1 FAIL [{name}] {bad_days} 天的截面有效数不同")
    _log(f"  A1 PASS [{name}] 有值模式与逐日有效数一致 (共 {int(a.sum()):,} 格)")
    return {"shape": list(a.shape), "finite_cells": int(a.sum()),
            "compared": "mask_and_daily_count_only", "reason": "rank tie-break 不稳定"}


def build_pack(
    *,
    end: str | None = None,
    source_pack_path: Path = SOURCE_PACK,
    out_path: Path = PACK_PATH,
    scaler_log_every: int = 0,
    a1_only: bool = False,
) -> dict:
    """从 matrix 重算 7 通道面板, 过 A1 硬门, 落 pack。

    `a1_only=True` 跑到 A1 硬门与规模通道就停 —— scaler 三遍流式很贵 (2006-2018 约
    3,270 个候选日 × 3 遍), 而 A1 只需几分钟就能回答"数据管线对不对"这个前提问题,
    故先验它再决定要不要花 scaler 的钱。
    """
    started = time.time()
    source = load_source_pack(source_pack_path)

    adj_factor = load_wide(MX_ADJ_FACTOR)
    open_frame = total_return_adjusted(MX_OPEN, adj_factor)
    high_frame = total_return_adjusted(MX_HIGH, adj_factor)
    low_frame = total_return_adjusted(MX_LOW, adj_factor)
    close_frame = total_return_adjusted(MX_CLOSE, adj_factor)
    volume_frame = load_wide(MX_VOLUME)            # 成交量不复权 (SPEC §3.1)
    cap_frame = load_wide(MX_MARKET_CAP)           # 市值不复权 (as-traded)

    dates = close_frame.index[close_frame.index >= pd.Timestamp(PANEL_START)]
    if end:
        dates = dates[dates <= pd.Timestamp(end)]
    symbols, universe_audit = universe_axis([str(c) for c in close_frame.columns])
    if len(dates) <= LOOKBACK or len(symbols) < MIN_CROSS_SECTION:
        raise ValueError(f"pack 轴过小: dates={len(dates)} symbols={len(symbols)}")
    _log(f"面板: {len(dates)} 日 × {len(symbols)} chain ({dates[0].date()} → {dates[-1].date()})")
    _log(f"universe: {universe_audit}")

    def aligned(frame: pd.DataFrame) -> np.ndarray:
        return frame.reindex(index=dates, columns=symbols).to_numpy(dtype=np.float64)

    open_arr, high_arr = aligned(open_frame), aligned(high_frame)
    low_arr, close_arr = aligned(low_frame), aligned(close_frame)
    volume_arr, cap_arr = aligned(volume_frame), aligned(cap_frame)

    support, support_audit = identity_support(dates, symbols)
    for array in (open_arr, high_arr, low_arr, close_arr, volume_arr):
        array[~support] = np.nan
    _log(f"identity_support: {support_audit}")

    ohlc4_arr = (open_arr + high_arr + low_arr + close_arr) / 4.0
    price_fields = np.stack(
        [open_arr, high_arr, low_arr, close_arr, volume_arr, ohlc4_arr], axis=2
    ).astype(np.float32)

    # ── A1 硬门 (SPEC §8): 独立重算 vs 源 pack ────────────────────────────
    _log("A1 硬门: 独立重算的前 6 通道 vs abcm r3 weekly pack")
    src_fields = np.asarray(source["feature_names"], dtype=str).tolist()
    if tuple(src_fields) != SOURCE_FIELDS:
        raise ValueError(f"源 pack 通道顺序异常: {src_fields}")
    a1 = {
        "dates": _assert_equal(
            "dates",
            dates.to_numpy(dtype="datetime64[ns]").astype("int64"),
            np.asarray(source["dates"], dtype="datetime64[ns]").astype("int64"),
        ),
        "symbols": _assert_equal(
            "symbols",
            np.asarray(symbols, dtype=str),
            np.asarray(source["symbols"], dtype=str),
        ),
        "fields_first6": _assert_equal("fields[:6]", price_fields, source["fields"]),
        "close_adj": _assert_equal(
            "close_adj", close_arr.astype(np.float32), source["close_adj"]
        ),
    }

    # ── 标签: raw 短窗现算 + 用 rank 一致性反向验证前瞻收益实现 ──────────────
    # 源 pack 只存了 rank_cdf(fwd_short) / rank_cdf(fwd_long) / raw fwd_long,
    # **没有 raw fwd_short** —— 而 SPEC §4.3 的 MSE 项要的正是它, 故在此现算。
    # 现算的 rank_cdf 与源 pack 的两个 rank 标签逐元素相等, 即证明本文件的
    # `forward_returns` 与 abcm 同实现, 从而现算的 raw 短窗标签可信。
    # ★ 不额外施加 support: `forward_returns(close,h)[t] = close[t+h+1]/close[t+1] − 1`
    # **不依赖 t 本身的 close**, 而 close_arr 已被 support 置空, NaN 传播是自然的。
    # 若再对 t 施加 support, 会多置空"t 不在支持区间但 t+1 与 t+h+1 在"的格 —— A1 实测
    # 这会造成 9,414,073 个元素与 r3 不一致。(abcm 0.5.0 的 `fwd[~domain_support]=nan`
    # 是流动性域的新增语义, r3 宽域没有这一步。)
    fwd_short = forward_returns(close_arr, SHORT_HORIZON)
    fwd_long = forward_returns(close_arr, LONG_HORIZON)
    # 硬门: raw 标签逐元素相等 —— 这是验证 `forward_returns` 实现的唯一可靠方式
    # (raw 值无并列问题; 实测 max_diff=0, 超 0 的格 0)
    a1["y_raw_long"] = _assert_equal(
        "raw fwd_long", fwd_long.astype(np.float32), source["y_eval_raw"]
    )
    # rank 标签只比有值模式与逐日有效数 (原因见 `_assert_mask_equal` 文档)
    a1["y_rank_short"] = _assert_mask_equal(
        "rank_cdf(fwd_short)", rank_cdf(fwd_short), source["y_mse"]
    )
    a1["y_rank_long"] = _assert_mask_equal(
        "rank_cdf(fwd_long)", rank_cdf(fwd_long), source["y_rsq"]
    )

    # ── 第 7 通道 ──────────────────────────────────────────────────────────
    cap_channel, cap_audit = build_cap_channel(cap_arr, support)
    _log(f"规模通道: {cap_audit}")
    dates_np = dates.to_numpy(dtype="datetime64[ns]")
    coverage = cap_coverage_by_year(cap_channel, cap_arr, support, dates_np)
    _log("规模通道逐年覆盖 (SPEC.9 R2 监控项 ③):\n" + coverage.to_string())

    fields = np.concatenate([price_fields, cap_channel[:, :, None]], axis=2)
    if fields.shape[2] != len(FIELDS):
        raise ValueError(f"通道数 {fields.shape[2]} != {len(FIELDS)}")
    if not np.isfinite(fields[:, :, CAP_FIELD_INDEX]).all():
        raise ValueError("规模通道含非有限值 —— fillna=0 未生效")

    if a1_only:
        _log(
            f"--a1-only: A1 硬门全部 PASS ({len(a1)} 项), 跳过 scaler 与落盘; "
            f"耗时 {time.time() - started:.0f}s"
        )
        return {"a1_gate": a1, "cap_audit": cap_audit,
                "cap_coverage_by_year": coverage.to_dict(orient="index")}

    # ── scaler: 7 维一次拟合, 前 6 维与源 pack 比对 ────────────────────────
    _log(f"拟合位置级 scaler (lookback={LOOKBACK}, anchor<{REF_END}, 三遍流式)")
    scaler = fit_position_scaler(
        fields, close_arr.astype(np.float32), dates_np, log_every=scaler_log_every
    )
    a1["scaler_first6"] = _assert_equal(
        "scaler[:, :, :6]", scaler[:, :, :len(SOURCE_FIELDS)], source["scaler"]
    )

    payload = {
        "schema_version": PACK_SCHEMA_VERSION,
        "variant": VARIANT,
        "path": "weekly",
        "lookback": LOOKBACK,
        "sequence_steps": SEQ_LEN,
        "group_size": GROUP_SIZE,
        "feature_names": np.asarray(FIELDS, dtype=str),
        "price_field_indices": np.asarray(PRICE_FIELD_INDICES, dtype=np.int16),
        "cap_field_index": CAP_FIELD_INDEX,
        "dates": dates_np,
        "symbols": np.asarray(symbols, dtype=str),
        "fields": fields,
        "close_adj": close_arr.astype(np.float32),
        "scaler": scaler,
        # 标签: rank 与掩码逐字继承源 pack (与对照组样本域逐格相同);
        # raw 短窗现算 (源 pack 无此字段), 其可信性由上面的 A1 rank 一致性反证
        "y_rank": np.asarray(source["y_rsq"]),        # rank_cdf(fwd_long=20) → RankIC 项 (主)
        "y_raw_short": fwd_short.astype(np.float32),  # raw fwd_short=10 → MSE 项 (副)
        "y_raw_long": np.asarray(source["y_eval_raw"]),   # raw fwd_long, IC 旁路读数
        "short_horizon": SHORT_HORIZON,
        "long_horizon": LONG_HORIZON,
        "base_train_mask": np.asarray(source["base_train_mask"]).astype(bool),
        "feature_eligibility": np.asarray(source["feature_eligibility"]).astype(bool),
        "a1_gate": a1,
        "universe_audit": universe_audit,
        "support_audit": support_audit,
        "cap_audit": cap_audit,
        "cap_coverage_by_year": coverage.to_dict(orient="index"),
        "source_pack": {
            "path": str(source_pack_path),
            "variant": str(source.get("variant", "")),
            "schema_version": int(source.get("schema_version", -1)),
            "code_sha256": str(source.get("code_sha256", "")),
        },
        "provenance": {
            "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "spec_version": "0.1.1",
            "matrices": list(DYNAMIC_MATRIX_NAMES),
            "recipe": (
                "继承 abcm r3 weekly pack 的 dates/symbols/labels/masks, "
                "独立重算前 6 通道并过 A1 硬门, 新增第 7 通道 logcap_z"
            ),
        },
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    torch.save(payload, tmp)
    os.replace(tmp, out_path)
    _log(
        f"pack 写入 {out_path}  {out_path.stat().st_size / 2**30:.2f} GB  "
        f"耗时 {time.time() - started:.0f}s"
    )
    return payload


# ══════════════════════════════════════════════════════════════════════════
# 通道嫁接 (低带宽上云路径)
# ══════════════════════════════════════════════════════════════════════════

def graft_channel(
    *,
    graft_path: Path,
    source_pack_path: Path = SOURCE_PACK,
    out_path: Path = PACK_PATH,
) -> dict:
    """用「源 pack (前 6 通道) + 规模通道文件」在远端拼出完整 pack。

    ## 为什么需要这条路径

    完整 pack 是 2.11 GB, 而实测本地到 featurize 的上行只有 **0.13 MB/s** (skill 记的
    4.9 MB/s 是下行或另一时段), 传完要 4 小时 —— GPU 全程空转计费。但远端云盘上
    **已有 abcm r3 weekly 源 pack** (前 6 通道 / 标签 / 掩码 / 前 6 维 scaler 全都在),
    真正缺的只有第 7 通道 `[T, N] float32` ≈ 152 MB。传 152 MB 而不是 2,158 MB。

    ## 与本地 build-pack 的等价性

    前 6 通道来自**同一个源 pack**、逐字继承; 第 7 通道与全量 scaler 是本地
    `build_pack` 算好后原样带过来的 —— 故拼出的 pack 与本地产物**逐位相同**,
    并由本函数的 `_assert_equal` 校验 dates / symbols 一致后才写盘。
    A1 硬门的结论 (本地已 8 项全 PASS) 随通道文件的 `a1_gate` 字段一并带过来。
    """
    if not graft_path.exists():
        raise FileNotFoundError(f"通道文件不存在: {graft_path}")
    source = load_source_pack(source_pack_path)
    _log(f"载入通道文件: {graft_path.name}  {graft_path.stat().st_size / 2**20:.0f} MB")
    graft = torch.load(graft_path, map_location="cpu", weights_only=False)

    if str(graft.get("variant")) != VARIANT:
        raise ValueError(f"通道文件 variant 不匹配: {graft.get('variant')} != {VARIANT}")
    if tuple(np.asarray(graft["feature_names"], dtype=str).tolist()) != FIELDS:
        raise ValueError(f"通道文件通道契约漂移: {graft['feature_names']}")
    recorded = str(graft.get("source_pack", {}).get("code_sha256", ""))
    actual = str(source.get("code_sha256", ""))
    if recorded and actual and recorded != actual:
        raise ValueError(
            f"源 pack 指纹不一致 —— 本地建通道文件时用的是 {recorded[:12]}…, "
            f"远端这份是 {actual[:12]}…; 两者不是同一个 pack"
        )

    # 轴一致性: 通道文件与源 pack 必须同轴, 否则拼出来是错位的
    _assert_equal(
        "graft dates vs 源 pack",
        np.asarray(graft["dates"], dtype="datetime64[ns]").astype("int64"),
        np.asarray(source["dates"], dtype="datetime64[ns]").astype("int64"),
    )
    _assert_equal(
        "graft symbols vs 源 pack",
        np.asarray(graft["symbols"], dtype=str), np.asarray(source["symbols"], dtype=str),
    )

    price_fields = np.asarray(source["fields"], dtype=np.float32)
    cap_channel = np.asarray(graft["cap_channel"], dtype=np.float32)
    if cap_channel.shape != price_fields.shape[:2]:
        raise ValueError(f"通道 shape {cap_channel.shape} != {price_fields.shape[:2]}")
    if not np.isfinite(cap_channel).all():
        raise ValueError("规模通道含非有限值 —— fillna=0 未生效")
    fields = np.concatenate([price_fields, cap_channel[:, :, None]], axis=2)

    scaler = np.asarray(graft["scaler"], dtype=np.float32)
    if scaler.shape != (4, LOOKBACK, len(FIELDS)):
        raise ValueError(f"scaler 形状 {scaler.shape} != {(4, LOOKBACK, len(FIELDS))}")
    _assert_equal(
        "graft scaler[:, :, :6] vs 源 pack",
        scaler[:, :, :len(SOURCE_FIELDS)], source["scaler"],
    )

    payload = {
        "schema_version": PACK_SCHEMA_VERSION,
        "variant": VARIANT,
        "path": "weekly",
        "lookback": LOOKBACK,
        "sequence_steps": SEQ_LEN,
        "group_size": GROUP_SIZE,
        "feature_names": np.asarray(FIELDS, dtype=str),
        "price_field_indices": np.asarray(PRICE_FIELD_INDICES, dtype=np.int16),
        "cap_field_index": CAP_FIELD_INDEX,
        "dates": np.asarray(source["dates"], dtype="datetime64[ns]"),
        "symbols": np.asarray(source["symbols"], dtype=str),
        "fields": fields,
        "close_adj": np.asarray(source["close_adj"], dtype=np.float32),
        "scaler": scaler,
        "y_rank": np.asarray(source["y_rsq"]),
        # 源 pack 没存 raw 短窗标签, 但它有 close_adj —— 现算比传 145 MB 划算。
        # 本地 A1 已证 `forward_returns` 与 abcm 逐元素相同 (raw fwd_long max_diff=0),
        # 且这里用的就是源 pack 自己的 close_adj, 故与本地 build-pack 结果逐位一致。
        "y_raw_short": forward_returns(
            np.asarray(source["close_adj"], dtype=np.float64), int(graft["short_horizon"])
        ).astype(np.float32),
        "y_raw_long": np.asarray(source["y_eval_raw"]),
        "short_horizon": int(graft["short_horizon"]),
        "long_horizon": int(graft["long_horizon"]),
        "base_train_mask": np.asarray(source["base_train_mask"]).astype(bool),
        "feature_eligibility": np.asarray(source["feature_eligibility"]).astype(bool),
        "a1_gate": graft["a1_gate"],
        "cap_audit": graft["cap_audit"],
        "cap_coverage_by_year": graft["cap_coverage_by_year"],
        "source_pack": graft["source_pack"],
        "provenance": {
            **dict(graft.get("provenance", {})),
            "grafted_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "graft_note": (
                "由「源 pack 前 6 通道 + 本地算好的第 7 通道与 scaler」拼装, "
                "与本地 build-pack 产物逐位相同; A1 结论随通道文件带入"
            ),
        },
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    torch.save(payload, tmp)
    os.replace(tmp, out_path)
    _log(f"pack 拼装完成 → {out_path}  {out_path.stat().st_size / 2**30:.2f} GB")
    return payload


# ══════════════════════════════════════════════════════════════════════════
# P14 GPU 全调度 — 训练数据常驻显存, per-step 采样全 torch 算子
# ══════════════════════════════════════════════════════════════════════════

class GpuPack:
    """pack 张量常驻 device; `sample(t)` 在 device 上构造单日截面样本。

    P14: fields / close / labels / scaler 一次性 `to(device)`, 消除 host→device 传输与
    CPU/GPU 交替空转。CPU 路径 (`device.type != "cuda"`) 数值与 `build_day_sample`
    一致, 仅作 selftest fallback。
    """

    def __init__(self, payload: dict, device: torch.device | str = "cuda"):
        self.device = torch.device(device)
        self.variant = str(payload["variant"])
        self.lookback = int(payload["lookback"])
        self.seq_len = int(payload["sequence_steps"])
        self.group_size = int(payload["group_size"])
        self.feature_names = tuple(np.asarray(payload["feature_names"], dtype=str).tolist())
        if self.feature_names != FIELDS:
            raise ValueError(f"pack 通道顺序 {self.feature_names} != 契约 {FIELDS}")
        self.dates = np.asarray(payload["dates"], dtype="datetime64[ns]")
        self.symbols = np.asarray(payload["symbols"], dtype=str)
        self.short_horizon = int(payload["short_horizon"])
        self.long_horizon = int(payload["long_horizon"])

        to = lambda a, dtype: torch.as_tensor(  # noqa: E731
            np.asarray(a), dtype=dtype
        ).to(self.device)
        self.fields = to(payload["fields"], torch.float32)              # [T,N,F]
        self.close = to(payload["close_adj"], torch.float32)            # [T,N]
        self.y_rank = to(payload["y_rank"], torch.float32)              # [T,N]
        self.y_raw_short = to(payload["y_raw_short"], torch.float32)    # [T,N]
        self.train_mask = to(payload["base_train_mask"], torch.bool)    # [T,N]
        self.eligibility = to(payload["feature_eligibility"], torch.bool)

        stats = np.asarray(payload["scaler"]).reshape(
            4, self.seq_len, self.group_size, len(FIELDS)
        ).transpose(0, 1, 3, 2)                                          # (4,S,F,G)
        self.lo, self.hi, self.mu, self.std = (
            to(stats[i], torch.float32).unsqueeze(0) for i in range(4)
        )
        price_idx = np.asarray(payload["price_field_indices"], dtype=np.int64)
        self.price_idx = torch.as_tensor(price_idx, dtype=torch.long).to(self.device)
        self.n_dates, self.n_symbols, self.n_fields = self.fields.shape

    def sample(self, t: int, *, labelled: bool = True) -> tuple[torch.Tensor, torch.Tensor]:
        """交易日索引 t → (x [N,S,F,G], mask [N])。全部在 device 上完成。"""
        if t < self.lookback - 1:
            raise ValueError(f"t={t} 不足一个 lookback ({self.lookback})")
        start = t - self.lookback + 1
        window = self.fields[start: t + 1]                       # [L,N,F]
        last_close = self.close[t]
        last_close = torch.where(
            last_close.abs() > 1e-8, last_close, torch.ones_like(last_close)
        ).view(1, -1, 1)

        scaled = window.clone()
        # ★ 用**除法**而非乘倒数 —— 不是风格问题, 是数值正确性问题:
        # 窗口末日的 close 除以自己恒等于 1.0, 于是位置级 scaler 在该位置整个退化
        # (实测 `scaler[:, 149, close]` 是 lo=hi=mu=1, std 落到 1e-8 兜底值), 标准化的
        # 放大倍数达 5000 万倍。float32 下 `36.68 × (1/36.68) = 0.99999994` 只差半个 ULP,
        # 放大后变成 **−2.98**; 而 IEEE 754 保证 `x / x` 对有限非零 x 精确返回 1.0。
        # numpy 路径 (`build_day_sample`) 因中间用 float64 算未暴露此问题, 两路一致性
        # 检查 (verify-pack) 正是靠这一项抓住它的。
        scaled[:, :, self.price_idx] = scaled[:, :, self.price_idx] / last_close
        # [L,N,F] → 正序分块 [S,G,N,F] → [N,S,F,G]
        blocks = scaled.view(self.seq_len, self.group_size, self.n_symbols, self.n_fields)
        x = blocks.permute(2, 0, 3, 1).contiguous()

        valid = (torch.nan_to_num(x[:, -1, HIGH_FIELD_INDEX, :]) != 0).any(dim=1)
        close_window = self.close[start: t + 1]
        n_valid = (torch.isfinite(close_window) & (close_window != 0)).sum(dim=0)
        valid = valid & (n_valid >= MIN_WINDOW_DAYS)
        valid = valid & self.eligibility[t]
        if labelled:
            valid = valid & self.train_mask[t] & torch.isfinite(self.y_rank[t])

        x = torch.clamp(x, self.lo, self.hi)
        x = (x - self.mu) / (self.std + 1e-8)
        x = torch.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
        return x, valid

    def eligible_dates(self, start: str | None = None, end: str | None = None) -> np.ndarray:
        """可用于训练/推理的日期索引 (足够 lookback 且截面样本达标)。"""
        idx = np.arange(self.lookback - 1, self.n_dates)
        if start:
            idx = idx[self.dates[idx] >= np.datetime64(start)]
        if end:
            idx = idx[self.dates[idx] <= np.datetime64(end)]
        return idx


def load_pack(path: Path = PACK_PATH, device: str = "cpu") -> GpuPack:
    if not path.exists():
        raise FileNotFoundError(f"pack 不存在: {path}; 先跑 `feature.py build-pack`")
    payload = torch.load(path, map_location="cpu", weights_only=False)
    return GpuPack(payload, device=device)


# ══════════════════════════════════════════════════════════════════════════
# CLI
# ══════════════════════════════════════════════════════════════════════════

def cmd_build_pack(args) -> int:
    build_pack(
        end=args.end,
        source_pack_path=Path(args.source_pack) if args.source_pack else SOURCE_PACK,
        out_path=Path(args.out) if args.out else PACK_PATH,
        scaler_log_every=args.scaler_log_every,
        a1_only=args.a1_only,
    )
    return 0


def cmd_graft(args) -> int:
    graft_channel(
        graft_path=Path(args.graft),
        source_pack_path=Path(args.source_pack) if args.source_pack else SOURCE_PACK,
        out_path=Path(args.out) if args.out else PACK_PATH,
    )
    return 0


def cmd_verify_pack(args) -> int:
    """复检已落盘 pack 的契约与 A1 记录 (不重算, 只读)。"""
    path = Path(args.out) if args.out else PACK_PATH
    payload = torch.load(path, map_location="cpu", weights_only=False)
    checks: list[tuple[str, bool, str]] = []

    names = tuple(np.asarray(payload["feature_names"], dtype=str).tolist())
    checks.append(("通道顺序", names == FIELDS, f"{names}"))
    checks.append(("schema", int(payload["schema_version"]) == PACK_SCHEMA_VERSION,
                   str(payload["schema_version"])))
    checks.append(("variant", str(payload["variant"]) == VARIANT, str(payload["variant"])))
    fields = np.asarray(payload["fields"])
    checks.append(("fields 形状", fields.shape[2] == len(FIELDS), str(fields.shape)))
    cap = fields[:, :, CAP_FIELD_INDEX]
    checks.append(("规模通道全有限", bool(np.isfinite(cap).all()),
                   f"nonzero={float((cap != 0).mean()):.1%}"))
    a1 = payload.get("a1_gate", {})
    for key, record in a1.items():
        if "max_abs_diff" in record:
            diff = float(record["max_abs_diff"])
            checks.append((f"A1 {key}", diff <= A1_ATOL, f"max_diff={diff:.3g}"))
        else:
            checks.append((f"A1 {key}", record.get("finite_cells", 0) > 0,
                           f"{record.get('compared')} cells={record.get('finite_cells', 0):,}"))
    scaler = np.asarray(payload["scaler"])
    checks.append(("scaler 形状", scaler.shape == (4, LOOKBACK, len(FIELDS)), str(scaler.shape)))
    checks.append(("scaler 有限", bool(np.isfinite(scaler).all()), ""))

    # numpy 与 GPU 两条采样路径数值一致 (P14 CPU fallback 正确性)
    pack = GpuPack(payload, device="cpu")
    t = int(pack.eligible_dates()[len(pack.eligible_dates()) // 2])
    x_gpu, mask_gpu = pack.sample(t, labelled=False)
    x_np, mask_np = build_day_sample(
        fields, np.asarray(payload["close_adj"]), t, scaler, None,
        np.asarray(payload["feature_eligibility"])[t],
    )
    max_diff = float(np.abs(x_gpu.numpy() - x_np).max())
    checks.append(("两路采样一致", max_diff < 1e-5, f"max_diff={max_diff:.3g}"))
    checks.append(("两路 mask 一致",
                   bool((mask_gpu.numpy() == mask_np).all()),
                   f"n={int(mask_gpu.sum())}"))

    failed = 0
    print(f"\n=== verify-pack — {path.name} ===")
    for name, ok, detail in checks:
        print(f"  {'✅' if ok else '❌'} {name}: {detail}")
        failed += 0 if ok else 1
    coverage = payload.get("cap_coverage_by_year")
    if coverage:
        print("\n规模通道逐年覆盖 (SPEC.9 R2 监控项 ③):")
        print(pd.DataFrame(coverage).T.to_string())
    print(f"\n{'PASS' if not failed else f'FAIL ({failed} 项)'}")
    return 0 if not failed else 2


def main() -> int:
    parser = argparse.ArgumentParser(description="us_rnn_research 特征层")
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build-pack", help="从 matrix 重算 7 通道并过 A1 硬门")
    build.add_argument("--end", default=None, help="面板终点 YYYY-MM-DD")
    build.add_argument("--source-pack", default=None, help="abcm r3 weekly pack 路径")
    build.add_argument("--out", default=None, help="输出 pack 路径")
    build.add_argument("--scaler-log-every", type=int, default=0)
    build.add_argument("--a1-only", action="store_true",
                       help="只跑到 A1 硬门 + 规模通道, 不拟合 scaler 不落盘")
    build.set_defaults(func=cmd_build_pack)

    graft = sub.add_parser(
        "graft", help="低带宽路径: 源 pack (前6通道) + 规模通道文件 → 完整 pack")
    graft.add_argument("--graft", required=True, help="规模通道文件 graft_*.pt")
    graft.add_argument("--source-pack", default=None)
    graft.add_argument("--out", default=None)
    graft.set_defaults(func=cmd_graft)

    verify = sub.add_parser("verify-pack", help="复检已落盘 pack")
    verify.add_argument("--out", default=None)
    verify.set_defaults(func=cmd_verify_pack)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
