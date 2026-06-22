"""factor_momentum_r12 standalone — 强制推进 / PIT 活跃因子单元测试。

覆盖 standalone 脚本的水位强制推进机制核心逻辑 (合成数据, 不依赖 DB):
  · _in_live_force_window  — live 强制推进时间窗 [08:30, 15:00) 判定
  · active_factors_at      — PIT 活跃因子 (滞后阈值 + 无 look-ahead)
  · _build_me_active       — 月末活跃因子集预计算

设计背景: 历史上单个掉队因子 (如 SCORES_V1 卡在 1.5 年前) 通过 min(所有因子水位)
把全局水位绑架, 导致策略卡死无法推进。改造后推进上限改用收盘价水位, 每个调仓时点
只用「当时活跃」因子 (PIT 安全, 绝不用陈旧值 forward-fill)。本测试锁定该口径。
"""
from __future__ import annotations

import importlib.util
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

_MOD_PATH = (
    Path(__file__).resolve().parents[1]
    / "strategy/panyue/rotation/factor_momentum_tracking"
    / "standalone/factor_momentum_r12.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("fmr12_standalone", _MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m = _load_module()


def test_in_live_force_window():
    """[08:30, 15:00): 含起点, 不含止点。"""
    def W(h, mi):
        return m._in_live_force_window(
            datetime(2026, 6, 22, h, mi), m.LIVE_FORCE_START, m.LIVE_FORCE_END)

    assert W(8, 29) is False
    assert W(8, 30) is True    # 含起点
    assert W(13, 52) is True
    assert W(14, 59) is True
    assert W(15, 0) is False   # 不含止点
    assert W(16, 0) is False


@pytest.fixture
def synth():
    """100 个交易日 + 4 个不同水位的合成因子。

    A : 每天有值                → 任何时点活跃 (滞后 0)
    B : D[0..49] 连续, 后掉队    → D[99] 滞后 50 (stale); D[60] 滞后 11 (活跃)
    C : D[77] 才上线 (晚上线)    → D[99] 滞后 0 (活跃); D[60] 尚未上线 (PIT 不可见)
    Dd: D[0..77] 连续, 后掉队    → D[99] 滞后 22 (==阈值, 活跃边界); D[60] 滞后 0 (活跃)
    """
    cal = pd.bdate_range("2020-01-01", periods=100)
    D = list(cal)
    factor_dates = {
        "A":  pd.DatetimeIndex(D),
        "B":  pd.DatetimeIndex(D[:50]),
        "C":  pd.DatetimeIndex(D[77:]),
        "Dd": pd.DatetimeIndex(D[:78]),
    }
    return cal, D, factor_dates


def test_active_factors_basic(synth):
    cal, D, fd = synth
    # D[99]: A/C 滞后 0, Dd 滞后 22 (==STALE_THRESHOLD_DAYS) 活跃; B 滞后 50 stale
    assert m.active_factors_at(D[99], fd, cal, m.STALE_THRESHOLD_DAYS) == {"A", "C", "Dd"}


def test_active_factors_pit_no_lookahead(synth):
    """历史调仓时点绝不可见「未来才上线」的因子 (PIT 铁律)。"""
    cal, D, fd = synth
    res = m.active_factors_at(D[60], fd, cal, m.STALE_THRESHOLD_DAYS)
    # A 滞后 0, B 滞后 11, Dd(D[0..77] 含 D[60]) 滞后 0 → 活跃; C 在 D[77] 才上线, D[60] 不可见
    assert res == {"A", "B", "Dd"}
    assert "C" not in res   # PIT: 历史点看不见未来才上线的因子


def test_active_factors_boundary(synth):
    """滞后 == 阈值(22) 活跃; 滞后 == 23 stale。"""
    cal, D, fd = synth
    thr = m.STALE_THRESHOLD_DAYS
    assert "Dd" in m.active_factors_at(D[99], fd, cal, thr)  # 滞后 22
    fd_lag23 = {"E": pd.DatetimeIndex(D[:77])}               # 最新 D[76], 滞后 23
    assert m.active_factors_at(D[99], fd_lag23, cal, thr) == set()


def test_build_me_active(synth):
    cal, D, fd = synth
    month_ends = pd.DatetimeIndex([D[20], D[50], D[80], D[99]])
    me_act = m._build_me_active(month_ends, D[0], D[99], fd, cal, log_lo=D[80])
    assert set(me_act.keys()) == set(month_ends)
    assert me_act[D[99]] == {"A", "C", "Dd"}
    # 早期月末 D[20]: C 未上线; A/B/Dd 当时新鲜 → {A, B, Dd}
    assert me_act[D[20]] == {"A", "B", "Dd"}
