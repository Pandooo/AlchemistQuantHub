"""波浪算法核心 (确定性, 因果): 多浪级 ZigZag 拐点 + 斐波那契反推 + 艾略特硬规则检查。

- zigzag(): ATR 倍数反转确认拐点; 拐点价取 high/low (博主用影线极值, 如 NVDA 2025-04-07 low 86.62);
  每个拐点带 confirm_i (被确认的 bar), 回测/反推只用 confirm_i <= t 的拐点 → 无未来信息
- fib_match(): 给定点位与时刻, 在当时已确认拐点 (+ 当时未确认的最新极值) 上搜索
  a + r·(b−a) (回撤/延伸) 与 c + r·(b−a) (投影) 两族, 返回误差最小的解释
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

DEGREES = (2.0, 3.0, 5.0, 8.0, 13.0)  # ATR(20) 倍数, 由小到大近似 小/次级/中级/基本/大级
RATIOS = np.array([0.2, 0.236, 0.3, 0.382, 0.5, 0.618, 0.7, 0.786, 0.8, 0.9, 1.0,
                   1.272, 1.382, 1.5, 1.618, 2.0, 2.618, 3.0, 4.236])
# a + r(b-a): r<1 即「回撤 1-r」; 只保留与经典/博主相关的回撤族 + 延伸族
RETR_SET = 1 - np.array([0.2, 0.236, 0.3, 0.382, 0.5, 0.618, 0.7, 0.786, 0.8, 0.9])
EXT_SET = np.array([1.272, 1.382, 1.5, 1.618, 2.0, 2.618, 3.0, 4.236])
PROJ_SET = np.array([0.618, 1.0, 1.272, 1.618, 2.0, 2.618])


def atr(df: pd.DataFrame, n: int = 20) -> np.ndarray:
    h, l, c = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum.reduce([h - l, np.abs(h - pc), np.abs(l - pc)])
    return pd.Series(tr).rolling(n, min_periods=5).mean().bfill().to_numpy()


@dataclass
class Pivot:
    i: int          # 拐点所在 bar
    price: float
    kind: int       # +1 高点 / -1 低点
    confirm_i: int  # 被确认的 bar
    degree: float


def zigzag(df: pd.DataFrame, mult: float, a: np.ndarray | None = None) -> list[Pivot]:
    h, l = df["high"].to_numpy(), df["low"].to_numpy()
    a = atr(df) if a is None else a
    piv: list[Pivot] = []
    trend = 0  # +1: 上一个拐点是低点, 正在追踪最高点; -1 反之; 0 未定
    hi_i = lo_i = 0
    for t in range(1, len(h)):
        thr = mult * a[t]
        if trend == 1:
            if h[t] > h[hi_i]:
                hi_i = t
            elif h[hi_i] - l[t] >= thr:  # 同一根 bar 创新高不确认 (日内先后顺序未知)
                piv.append(Pivot(hi_i, float(h[hi_i]), +1, t, mult))
                trend, lo_i = -1, t
        elif trend == -1:
            if l[t] < l[lo_i]:
                lo_i = t
            elif h[t] - l[lo_i] >= thr:
                piv.append(Pivot(lo_i, float(l[lo_i]), -1, t, mult))
                trend, hi_i = 1, t
        else:
            if h[t] > h[hi_i]:
                hi_i = t
            if l[t] < l[lo_i]:
                lo_i = t
            if lo_i < t and h[t] - l[lo_i] >= thr:
                piv.append(Pivot(lo_i, float(l[lo_i]), -1, t, mult))
                trend, hi_i = 1, t
            elif hi_i < t and h[hi_i] - l[t] >= thr:
                piv.append(Pivot(hi_i, float(h[hi_i]), +1, t, mult))
                trend, lo_i = -1, t
    return piv


def multi_zigzag(df: pd.DataFrame) -> list[Pivot]:
    a = atr(df)
    out = []
    for m in DEGREES:
        out += zigzag(df, m, a)
    return out


def known_pivots(piv: list[Pivot], df: pd.DataFrame, t: int, lookback: int = 900) -> list[tuple[int, float, int]]:
    """t 时刻已确认的拐点 (去重), 外加 t 时刻尚未确认的最新高/低极值 (博主常拿最新极值作锚)。"""
    seen = {}
    for p in piv:
        if p.confirm_i <= t and p.i >= t - lookback:
            seen[(p.i, p.kind)] = (p.i, p.price, p.kind)
    h, l = df["high"].to_numpy(), df["low"].to_numpy()
    last_i = max([k[0] for k in seen], default=max(0, t - 60))
    if last_i < t:
        j = last_i + int(np.argmax(h[last_i:t + 1]))
        seen.setdefault((j, 1), (j, float(h[j]), 1))
        j = last_i + int(np.argmin(l[last_i:t + 1]))
        seen.setdefault((j, -1), (j, float(l[j]), -1))
    return sorted(seen.values())


def fib_match(level: float, pts: list[tuple[int, float, int]], tol: float = 0.0015, max_pts: int = 40):
    """返回 (误差, 公式族, r, 锚点) 的最优解释; 无解释返回 None。"""
    pts = pts[-max_pts:]
    if len(pts) < 2:
        return None
    idx = np.array([p[0] for p in pts])
    pr = np.array([p[1] for p in pts])
    kd = np.array([p[2] for p in pts])
    best = None
    ia, ib = np.triu_indices(len(pts), k=1)
    m = kd[ia] != kd[ib]
    ia, ib = ia[m], ib[m]
    A, B = pr[ia], pr[ib]
    for fam, rs in (("retr", RETR_SET), ("ext", EXT_SET)):
        fit = A[:, None] + rs[None, :] * (B - A)[:, None]
        err = np.abs(fit / level - 1)
        k = np.unravel_index(np.nanargmin(err), err.shape)
        e = err[k]
        if e <= tol and (best is None or e < best[0]):
            r = rs[k[1]]
            best = (float(e), fam, float(1 - r) if fam == "retr" else float(r),
                    (int(idx[ia[k[0]]]), float(A[k[0]]), int(idx[ib[k[0]]]), float(B[k[0]])))
    # 投影: c + r(b-a), a<b<c 时间顺序且 a,c 同类型 (如 1 浪起点/终点 + 2 浪低点 → 3 浪目标)
    n = len(pts)
    if n >= 3:
        tri = [(x, y, z) for x in range(max(0, n - 15), n) for y in range(x + 1, n) for z in range(y + 1, n)
               if kd[x] != kd[y] and kd[z] == kd[x]]
        if tri:
            T = np.array(tri)
            fit = pr[T[:, 2]][:, None] + PROJ_SET[None, :] * (pr[T[:, 1]] - pr[T[:, 0]])[:, None]
            err = np.abs(fit / level - 1)
            k = np.unravel_index(np.nanargmin(err), err.shape)
            e = err[k]
            if e <= tol and (best is None or e < best[0]):
                x, y, z = T[k[0]]
                best = (float(e), "proj", float(PROJ_SET[k[1]]), (int(idx[x]), float(pr[x]), int(idx[y]), float(pr[y]), int(idx[z]), float(pr[z])))
    return best


def impulse_ok(p: list[float], up: bool = True) -> bool:
    """艾略特三条硬规则 (p0..p5 为拐点价): 2 浪不破 1 浪起点 / 3 浪不最短 / 4 浪不进 1 浪区。"""
    s = 1 if up else -1
    q = [s * x for x in p]
    if not (q[1] > q[0] and q[2] > q[0] and q[3] > q[1] and q[4] > q[1] and q[5] > q[4]):
        return False
    w1, w3, w5 = q[1] - q[0], q[3] - q[2], q[5] - q[4]
    return not (w3 < w1 and w3 < w5)
