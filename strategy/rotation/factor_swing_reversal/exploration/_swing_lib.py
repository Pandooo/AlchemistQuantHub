"""_swing_lib.py — RWPD (Rolling Window Pivot Detection) 状态机 + 摆动反转打分.

算法来源: tmp/价格摆动点检测算法_5882efe1.plan.md (SPEC.1 [P]).
迁移声明 (SPEC.4.2): 原文 30min bar open/close 双点检测 → 日频因子序列单点检测,
其余规则不变; 无需换月连续化.

PIT 铁则 (SPEC.4.2): 摆动点带两个时间戳 —
  pivot_time    极值 bar 时间 (信息发生时刻)
  confirmed_at  确认发生 bar 时间 (信息可用时刻, > pivot_time)
任何 T 截面打分只允许使用 confirmed_at <= T 的确认点; expanding 统计量
(amp_norm 中位数 / EV P75 门) 同样只用 confirmed_at <= T 的摆幅.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Pivot:
    pivot_time: pd.Timestamp   # 极值 bar 时间
    price: float               # 极值价格 (序列量纲)
    kind: str                  # 'H' / 'L'
    confirmed_at: pd.Timestamp # 确认 bar 时间 (>= pivot_time; 初始化点 = 第 W bar)


def detect_pivots(series: pd.Series, w: int,
                  w_h: int | None = None, w_l: int | None = None) -> list[Pivot]:
    """RWPD 状态机 (单点序列版). 返回确认摆动点列表 (严格 H/L 交替, 按确认顺序).

    series: 日频序列 (DatetimeIndex, 已 dropna); w: 确认窗口 (bar 数).
    w_h / w_l (SPEC.3.2 r4 H/L 分离): H / L 型 pending 的时间确认阈值,
    缺省 = w (对称基线)。初始化窗口固定用 w。依据: 涨缓跌急的不对称过程,
    H 点 85% 走时间确认 → W_H 短化使 veto 及时化。

    规则 (照 [P] 原文):
    - 初始化: 前 w 根 bar 内 argmax/argmin, 时间靠前者为 anchor (视为已确认,
      confirmed_at = 第 w 根 bar), 靠后者为 pending;
    - 滚动 (tau_p = 'H', 镜像对称):
        p > P_p                          → 更新 pending ← (t, p, 'H')
        p < P_a 或 bar_idx - idx_p >= w  → 确认: pending 入稳定列表
                                            空间确认 → 新 pending ← (t, p, 'L')
                                            时间确认 → 新 pending ← (argmin of
                                              price in bars (idx_p, idx], 'L')
                                            anchor ← 刚确认的 pending
    - 相等值不动作 (严格不等式).
    """
    s = series.dropna()
    n = len(s)
    if n < w + 1:
        return []
    w_h = w if w_h is None else w_h
    w_l = w if w_l is None else w_l
    idx = s.index
    vals = s.to_numpy(dtype=float)

    # ── 初始化: 前 w 根 bar ──
    init = vals[:w]
    i_max = int(np.argmax(init))
    i_min = int(np.argmin(init))
    if i_max == i_min:  # 常数前缀, 无法区分极值
        return []
    init_t = idx[w - 1]  # 初始化完成时刻
    if i_max > i_min:
        anchor_i, anchor_p, anchor_k = i_min, vals[i_min], "L"
        pend_i, pend_p, pend_k = i_max, vals[i_max], "H"
    else:
        anchor_i, anchor_p, anchor_k = i_max, vals[i_max], "H"
        pend_i, pend_p, pend_k = i_min, vals[i_min], "L"

    confirmed: list[Pivot] = [Pivot(idx[anchor_i], float(anchor_p), anchor_k, init_t)]

    # ── 滚动: 从第 w 根 bar 起逐点检测 ──
    for i in range(w, n):
        p = vals[i]
        t = idx[i]
        if pend_k == "H":
            if p > pend_p:
                pend_i, pend_p = i, p
                continue
            spatial = p < anchor_p
            temporal = (i - pend_i) >= w_h
            if spatial or temporal:
                confirmed.append(Pivot(idx[pend_i], float(pend_p), "H", t))
                anchor_i, anchor_p, anchor_k = pend_i, pend_p, "H"
                if spatial:
                    pend_i, pend_p, pend_k = i, p, "L"
                else:  # 时间确认: (idx_p, i] 内最小点
                    seg = vals[pend_i + 1: i + 1]
                    j = pend_i + 1 + int(np.argmin(seg))
                    pend_i, pend_p, pend_k = j, vals[j], "L"
        else:  # pend_k == "L", 镜像
            if p < pend_p:
                pend_i, pend_p = i, p
                continue
            spatial = p > anchor_p
            temporal = (i - pend_i) >= w_l
            if spatial or temporal:
                confirmed.append(Pivot(idx[pend_i], float(pend_p), "L", t))
                anchor_i, anchor_p, anchor_k = pend_i, pend_p, "L"
                if spatial:
                    pend_i, pend_p, pend_k = i, p, "H"
                else:  # 时间确认: (idx_p, i] 内最大点
                    seg = vals[pend_i + 1: i + 1]
                    j = pend_i + 1 + int(np.argmax(seg))
                    pend_i, pend_p, pend_k = j, vals[j], "H"

    return confirmed


def pivots_to_frame(pivots: list[Pivot]) -> pd.DataFrame:
    """确认点列表 → DataFrame (审计产物, SPEC.10 #1)."""
    if not pivots:
        return pd.DataFrame(columns=["pivot_time", "price", "kind", "confirmed_at"])
    return pd.DataFrame(
        {"pivot_time": [p.pivot_time for p in pivots],
         "price": [p.price for p in pivots],
         "kind": [p.kind for p in pivots],
         "confirmed_at": [p.confirmed_at for p in pivots]}
    )


def swing_score_at(
    series: pd.Series,
    pivots: list[Pivot],
    T: pd.Timestamp,
    *,
    log_scale: bool,
    min_swing_history: int = 4,
    ev_amp_quantile: float = 0.75,
) -> tuple[float, bool]:
    """T 截面摆动反转打分 (SPEC.4.3). 返回 (swing_score, ev_flag).

    只用 confirmed_at <= T 的确认点 (PIT 铁则); pivots 按确认顺序传入.

    swing_score = drawdown / amp_median
      drawdown  = ln(P_lastH) - ln(P(T))  (log_scale, S1/S2 NAV 量纲)
                = P_lastH - P(T)           (差值, S3/S4 IC 量纲)
      amp_median = median(相邻确认点摆幅), expanding (confirmed_at <= T)
    ev_flag = 最近确认点为 L 且该段 H→L 摆幅 >= expanding P75(全部摆幅, 含当段)
    摆动数 (相邻确认点对) < min_swing_history → (nan, False) 不参赛.
    """
    conf_times = [p.confirmed_at for p in pivots]
    k = bisect_right(conf_times, T)
    vis = pivots[:k]
    if len(vis) < min_swing_history + 1:
        return np.nan, False

    sv = series.dropna()
    sv_t = sv.loc[:T]
    if sv_t.empty:
        return np.nan, False
    p_now = float(sv_t.iloc[-1])

    def _val(x: float) -> float:
        return float(np.log(x)) if log_scale else float(x)

    if log_scale and (p_now <= 0 or any(p.price <= 0 for p in vis)):
        return np.nan, False

    # 摆幅序列 (相邻确认点, 交替保证同量纲差)
    amps = np.array([abs(_val(vis[i + 1].price) - _val(vis[i].price))
                     for i in range(len(vis) - 1)])
    amp_med = float(np.median(amps))
    if amp_med <= 1e-12:
        return np.nan, False

    last_h = next((p for p in reversed(vis) if p.kind == "H"), None)
    if last_h is None:
        return np.nan, False
    drawdown = _val(last_h.price) - _val(p_now)
    score = drawdown / amp_med

    # EV 门: 最近确认点为 L 且该段摆幅 >= expanding P75
    ev = False
    last = vis[-1]
    if last.kind == "L" and len(vis) >= 2:
        seg_amp = abs(_val(last.price) - _val(vis[-2].price))
        ev = bool(seg_amp >= float(np.quantile(amps, ev_amp_quantile)))
    return score, ev
