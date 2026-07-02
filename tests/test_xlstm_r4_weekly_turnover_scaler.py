"""回归测试: r4 周K聚合的换手率 nansum-of-NaN 污染修复.

背景 (2026-06-28): `_aggregate_weekly_kline` 用 np.nansum 聚合 5 日块换手率, 全 NaN 块
(整块停牌 / 上市前) 被塌缩成 0.0 而非 NaN. `_fit_scaler` 又对**全部** symbol (含不可交易)
抽样, 于是 phantom-0 占据约一半样本, 把换手率 scaler 的 median 拖到 0、lower bound 拉成负值
(对严格非负特征不合理). 修复: 全 NaN 块保持 NaN, 让 scaler 只在真实成交上拟合.

本测试覆盖:
  1. numpy `_aggregate_weekly_kline` 全 NaN 换手块 → NaN (col 5 + feat9 col 6/8); 部分 NaN 块 → 有限和.
  2. torch 镜像 `_aggregate_weekly_kline_t` 与 numpy 数值一致 (含全 NaN 块, feat6 + feat9).
  3. `_fit_scaler` 拟合的换手率 scaler median > 0 且 lower bound >= 0; 对照"污染版"(plain nansum)
     验证修复确实把 median 从 ~0 抬正、把 lower 从负翻非负.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
TRAIN_R4 = ROOT / "factor" / "panyue" / "xlstm_factorvae_multifreq" / "exploration" / "train_r4.py"

torch = pytest.importorskip("torch")


def _load_train_r4():
    """以独立模块加载 train_r4 (注册 sys.modules 供 @dataclass 解析)."""
    spec = importlib.util.spec_from_file_location("train_r4_under_test", TRAIN_R4)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


M = _load_train_r4()
TURN_COLS = (5, 6, 8)   # 换手类列 (5=turnover, feat9: 6=流通换手, 8=开盘后半小时换手)


def _make_window(n_sym: int, n_feat: int, *, phantom: set[int], rng: np.random.Generator) -> np.ndarray:
    """构造 [150, n_sym, n_feat] 周K原始窗口. phantom 集合内的 symbol 全列全 NaN (模拟上市前/整窗停牌)."""
    lookback = M.FM.WEEKLY_LOOKBACK_DAYS
    win = np.empty((lookback, n_sym, n_feat), dtype=np.float32)
    # 价格 ~10 上下随机游走, 换手类 ~ 紧致正分布
    win[:, :, 0:5] = 10.0 + rng.normal(0, 0.5, size=(lookback, n_sym, 5)).astype(np.float32)
    for c in range(5, n_feat):
        win[:, :, c] = (0.02 * np.exp(rng.normal(0, 0.05, size=(lookback, n_sym)))).astype(np.float32)
    for s in phantom:
        win[:, s, :] = np.nan
    return win


# ---------------------------------------------------------------------------
# 1. numpy 聚合: 全 NaN 换手块 → NaN
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("n_feat", [6, 9])
def test_aggregate_weekly_kline_allnan_turnover_block_is_nan(n_feat):
    rng = np.random.default_rng(0)
    n_sym = 6
    phantom = {1, 4}                       # 两个全 NaN symbol
    win = _make_window(n_sym, n_feat, phantom=phantom, rng=rng)
    out = M._aggregate_weekly_kline(win)   # [30, n_sym, n_feat]

    turn_cols = [c for c in TURN_COLS if c < n_feat]
    for c in turn_cols:
        # phantom symbol 的所有块换手必须是 NaN (不是 nansum 塌缩的 0.0)
        for s in phantom:
            assert np.isnan(out[:, s, c]).all(), f"col {c} phantom sym {s} 应为 NaN"
        # 正常 symbol 的换手块必须是有限正数
        for s in set(range(n_sym)) - phantom:
            assert np.isfinite(out[:, s, c]).all() and (out[:, s, c] > 0).all(), f"col {c} sym {s} 应为有限正数"


def test_aggregate_weekly_kline_partial_nan_block_is_finite():
    """块内仅部分日 NaN (非全 NaN) → 仍是有限和 (nansum 行为不变, 只修全 NaN 塌缩)."""
    rng = np.random.default_rng(1)
    win = _make_window(4, 6, phantom=set(), rng=rng)
    # 让第 0 块 (前 5 日) 的 symbol 0 仅前 2 日有值
    win[2:5, 0, 5] = np.nan
    out = M._aggregate_weekly_kline(win)
    assert np.isfinite(out[0, 0, 5]) and out[0, 0, 5] > 0


# ---------------------------------------------------------------------------
# 2. torch 镜像与 numpy 数值一致 (含全 NaN 块, feat6 + feat9)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("n_feat", [6, 9])
def test_numpy_torch_weekly_aggregation_agree(n_feat):
    rng = np.random.default_rng(2)
    win = _make_window(8, n_feat, phantom={2, 5}, rng=rng)
    out_np = M._aggregate_weekly_kline(win)
    out_t = M._aggregate_weekly_kline_t(torch.from_numpy(win)).cpu().numpy()
    # NaN 位置一致 + 有限值数值一致 (float32 容差)
    np.testing.assert_array_equal(np.isnan(out_np), np.isnan(out_t))
    np.testing.assert_allclose(out_np, out_t, rtol=1e-5, atol=1e-5, equal_nan=True)


def test_torch_mirror_fills_feat9_channels():
    """torch 镜像必须填满 feat9 第 6/7/8 通道 (历史 bug: torch.empty 残留未初始化显存)."""
    rng = np.random.default_rng(3)
    win = _make_window(5, 9, phantom=set(), rng=rng)
    out_t = M._aggregate_weekly_kline_t(torch.from_numpy(win)).cpu().numpy()
    for c in (6, 7, 8):
        assert np.isfinite(out_t[:, :, c]).all(), f"feat9 col {c} 不应有未初始化/NaN 残留"


# ---------------------------------------------------------------------------
# 3. _fit_scaler: 换手率 scaler median > 0 且 lower >= 0 (污染修复)
# ---------------------------------------------------------------------------
def _build_pack_raw(n_dates: int, n_valid: int, n_phantom: int, *, rng):
    """[n_dates, n_sym, 6] 周K原始面板. 末段 n_phantom 个 symbol 全 NaN (上市前)."""
    n_sym = n_valid + n_phantom
    raw = np.empty((n_dates, n_sym, 6), dtype=np.float32)
    raw[:, :, 0:5] = 10.0 + rng.normal(0, 0.5, size=(n_dates, n_sym, 5)).astype(np.float32)
    raw[:, :, 5] = (0.02 * np.exp(rng.normal(0, 0.05, size=(n_dates, n_sym)))).astype(np.float32)
    raw[:, n_valid:, :] = np.nan          # phantom 不可交易 symbol
    dates = pd.date_range(end="2016-12-15", periods=n_dates, freq="B")  # 全部 <= PREPROCESS_ANCHOR
    return raw, dates


_TURNOVER_FEAT = 5   # 特征维下标 (scaler 形状 (model_seq, n_feat), 取换手率列全部时间步)


def test_fit_scaler_turnover_median_positive_and_lower_nonneg():
    rng = np.random.default_rng(7)
    seq_len = M.FM.WEEKLY_LOOKBACK_DAYS                 # weekly: seq_len = lookback days = 150
    raw, dates = _build_pack_raw(n_dates=seq_len + 70, n_valid=20, n_phantom=40, rng=rng)

    scaler = M._fit_scaler(raw, dates, seq_len, weekly_agg=True)
    median = np.asarray(scaler["median"], np.float64)
    lower = np.asarray(scaler["lower"], np.float64)
    assert median.ndim == 2, f"scaler 期望 per-(position,feature) 2D, 实得 {median.shape}"

    med_turn = median[:, _TURNOVER_FEAT]               # 全部周K时间步的换手率 median
    lo_turn = lower[:, _TURNOVER_FEAT]
    # 换手率: 修复后每个时间步 median 取真实成交中位数 (> 0), lower bound 非负 (非负特征不该有负下界)
    assert (med_turn > 0.0).all(), f"换手率 scaler median 应全正, min={med_turn.min()}"
    assert (lo_turn >= 0.0).all(), f"换手率 scaler lower bound 应全 >= 0, min={lo_turn.min()}"


def test_fit_scaler_fix_vs_contaminated(monkeypatch):
    """对照: 把 _blockwise_nansum_keepnan 退回 plain nansum (重现污染), median 被拖向 0、lower 转负."""
    rng = np.random.default_rng(7)
    seq_len = M.FM.WEEKLY_LOOKBACK_DAYS
    raw, dates = _build_pack_raw(n_dates=seq_len + 70, n_valid=20, n_phantom=40, rng=rng)

    fixed = M._fit_scaler(raw, dates, seq_len, weekly_agg=True)

    # 重现旧 bug: 全 NaN 块塌缩成 0.0
    monkeypatch.setattr(M, "_blockwise_nansum_keepnan", lambda slab: np.nansum(slab, axis=1))
    contaminated = M._fit_scaler(raw, dates, seq_len, weekly_agg=True)

    fixed_med = np.asarray(fixed["median"])[:, _TURNOVER_FEAT]
    cont_med = np.asarray(contaminated["median"])[:, _TURNOVER_FEAT]
    fixed_lo = np.asarray(fixed["lower"])[:, _TURNOVER_FEAT]
    cont_lo = np.asarray(contaminated["lower"])[:, _TURNOVER_FEAT]

    assert cont_med == pytest.approx(0.0, abs=1e-6), f"污染版 median 应被 phantom-0 拖到 ~0, max={cont_med.max()}"
    assert (cont_lo < 0.0).all(), f"污染版 lower 应为负, max={cont_lo.max()}"
    assert (fixed_med > cont_med).all(), "修复版 median 应高于污染版"
    assert (fixed_lo > cont_lo).all(), "修复版 lower 应高于污染版 (不再被 phantom-0 拉负)"


# ---------------------------------------------------------------------------
# 4. train (train_r4._window_norm) / serve (factor_r4._weekly_tensor_r4) 一致性
#    给定相同底层量价, 两条路径标准化后必须逐元素一致 (含 phantom/次新股早期全NaN块→中性0)
# ---------------------------------------------------------------------------
def _make_panels(n_days: int, symbols: list[str], *, phantom: set[str], ipo_cut: dict[str, int], rng):
    """构造 weekly 用 8 字段 DataFrame + 同源 raw[n_days, n_sym, 6]. ADJ=1, mktcap>0."""
    idx = pd.date_range(end="2016-12-15", periods=n_days, freq="B")
    n = len(symbols)
    o = (10 + rng.normal(0, 0.3, (n_days, n))).astype(np.float32)
    h = o + 0.5; lo = o - 0.5
    c = (o + rng.normal(0, 0.1, (n_days, n))).astype(np.float32)
    v = o.copy()
    amt = rng.uniform(1e7, 2e7, (n_days, n)).astype(np.float32)
    mc = rng.uniform(1e9, 2e9, (n_days, n)).astype(np.float32)
    for j, s in enumerate(symbols):
        if s in phantom:
            for a in (o, h, lo, c, v, amt, mc):
                a[:, j] = np.nan
        elif s in ipo_cut:
            k = ipo_cut[s]
            for a in (o, h, lo, c, v, amt, mc):
                a[:k, j] = np.nan
    turn = amt / np.where(mc > 0, mc, np.nan)
    raw = np.stack([o, h, lo, c, v, turn], axis=-1).astype(np.float32)   # train 同口径

    def _df(arr):
        return pd.DataFrame(arr, index=idx, columns=symbols)
    data = {M.FM.OPEN: _df(o), M.FM.HIGH: _df(h), M.FM.LOW: _df(lo), M.FM.CLOSE: _df(c),
            M.FM.VWAP: _df(v), M.FM.AMOUNT: _df(amt), M.FM.MARKET_CAP: _df(mc),
            M.FM.ADJ: _df(np.ones((n_days, n), np.float32))}
    return data, raw, idx


def test_train_serve_weekly_equivalence():
    rng = np.random.default_rng(11)
    lookback = M.FM.WEEKLY_LOOKBACK_DAYS
    symbols = [f"{i:06d}.XSHE" for i in range(6)]
    phantom = {symbols[0]}                 # 全程未上市
    ipo_cut = {symbols[1]: 37}             # 次新股: 前 37 日 NaN → 前 7 个 5 日块全 NaN
    data, raw, _ = _make_panels(lookback, symbols, phantom=phantom, ipo_cut=ipo_cut, rng=rng)

    # serve: factor_r4._weekly_tensor_r4
    x_serve, syms = M.FM._weekly_tensor_r4(data)          # [n_sym, 30, 6]
    assert syms == symbols                                # _common_symbols 保留全 NaN 列

    # train: train_r4._window_norm (weekly 聚合), 同一 150 日窗口
    seq = np.arange(0, lookback)
    x_train = M._window_norm(raw, seq, weekly_agg=True)   # [n_sym, 30, 6]

    # (a) scaler 前: 两路径逐元素一致 (NaN 位置 + 有限值)
    np.testing.assert_array_equal(np.isnan(x_train), np.isnan(x_serve))
    np.testing.assert_allclose(x_train, x_serve, rtol=1e-5, atol=1e-5, equal_nan=True)

    # phantom/次新股早期块的换手 (col 5) 在 scaler 前必须是 NaN (不是 nansum 塌缩的 0.0)
    ph_i = syms.index(symbols[0]); ipo_i = syms.index(symbols[1])
    assert np.isnan(x_serve[ph_i, :, 5]).all()
    assert np.isnan(x_serve[ipo_i, :7, 5]).all() and np.isfinite(x_serve[ipo_i, 7:, 5]).all()

    # (b) scaler 后: 仍逐元素一致, 且 phantom 全 NaN 块被中性化为 0.0 (与训练相同)
    scaler = M._fit_scaler(raw, pd.DatetimeIndex(data[M.FM.CLOSE].index), lookback, weekly_agg=True)
    y_train = M.FM._apply_scaler(x_train, scaler)
    y_serve = M.FM._apply_scaler(x_serve, scaler)
    np.testing.assert_allclose(y_train, y_serve, rtol=1e-5, atol=1e-5)
    assert np.isfinite(y_serve).all()                     # nan_to_num 后无 NaN/inf 残留
    assert y_serve[ph_i, :, 5] == pytest.approx(0.0, abs=1e-6)        # phantom 换手 → 中性 0
    assert y_serve[ipo_i, :7, 5] == pytest.approx(0.0, abs=1e-6)      # 次新股早期块 → 中性 0
