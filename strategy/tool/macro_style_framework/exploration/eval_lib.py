"""评价公共库 (SPEC.4.82, 第四十一轮方案三)。今后新脚本的时间窗口、防前视检查、增量评价一律调这里, 不在脚本里手写下标。

- Clock: 由信号月末与持有期卖出日算出「第 t 个月末能看到哪些持有期」; window(t, 长度) 给评估区间。
- lookahead_check: 把检验月之后才了结的持有期收益换成随机数, 重跑管线, 检验月及之前的输出必须逐位相同。
- paired / nw_t: 「加这一步」对「不加这一步」的逐月对数超额差, 18 个域每月取平均后求年化与 Newey–West t。
- verdict: 按噪声底 (安慰剂增量) 判定一个增量是否成立。"""
from __future__ import annotations

from typing import Callable, Iterable

import numpy as np
import pandas as pd

H2 = pd.Timestamp("2021-01-01")                       # 前后两段的分界 (按信号月末)
NW_LAG = 6


# ---------------------------------------------------------------- 一、时间窗口
class Clock:
    """sig[s] = 第 s 个信号月末; exit[s] = 第 s 期持有期的卖出日 (第 s+1 个信号月末后首个交易日收盘)。未了结的期 exit 可为空。"""

    def __init__(self, sig, exit_):
        self.sig = pd.DatetimeIndex(sig)
        self.exit = pd.DatetimeIndex(exit_)
        sv, ev = self.sig.values, self.exit.values
        done = ~pd.isna(self.exit)
        # 第 t 个月末可见 = 卖出日 ≤ 该月末; 卖出日单调递增, 所以可见期是一段前缀
        self.visible_n = np.array([int((done & (ev <= sv[t])).sum()) for t in range(len(sv))])

    def last_visible(self, t: int) -> int:
        return int(self.visible_n[t]) - 1

    def window(self, t: int, n: int) -> tuple[int, int]:
        """第 t 个月末可用的最近 n 期, 半开区间 [lo, hi)。"""
        hi = self.last_visible(t) + 1
        return hi - n, hi

    def future_rows(self, c: int) -> np.ndarray:
        """在第 c 个月末还没了结的持有期 (含尚未了结、卖出日为空的期)。"""
        ev = self.exit.values
        seen = ~pd.isna(self.exit) & (ev <= self.sig.values[c])
        return np.flatnonzero(~seen)

    def assert_gap(self, gap: int = 2, start: int = 2, end: int | None = None):
        """断言最后一个可见期 = t − gap (既有脚本「止于 t−2」的写法); end = 只查到已了结持有期覆盖得到的月份。"""
        bad = [t for t in range(start, len(self.sig) if end is None else end) if self.last_visible(t) != t - gap]
        assert not bad, f"最后可见期 ≠ t−{gap} 的月份: {[str(self.sig[t].date()) for t in bad[:5]]}"


# ---------------------------------------------------------------- 二、防前视自动测试
def perturb_after(RET: np.ndarray, clock: Clock, c: int, seed: int = 20261127) -> np.ndarray:
    """把第 c 个月末之后才了结的持有期收益换成随机数 (正态, 标准差 0.1; 缺失位置不变)。"""
    R = RET.copy(); rows = clock.future_rows(c); rng = np.random.default_rng(seed + c)
    sub = R[rows]; m = ~np.isnan(sub); sub[m] = rng.normal(0.0, 0.1, int(m.sum())); R[rows] = sub
    return R


def _same(a, b) -> bool:
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, (tuple, list)):
        return isinstance(b, (tuple, list)) and len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    a, b = np.asarray(a), np.asarray(b)
    if a.shape != b.shape or a.dtype != b.dtype:
        return False
    return bool(np.array_equal(a, b, equal_nan=a.dtype.kind == "f"))


def lookahead_check(run_fn: Callable[[np.ndarray, list[int]], dict], RET: np.ndarray, clock: Clock, cutoffs: Iterable[int],
                    months_of: Callable[[int], list[int]], base: dict | None = None, perturbed: Callable[[int], np.ndarray] | None = None,
                    label: str = "") -> pd.DataFrame:
    """run_fn(收益面板, 要输出的月份) → {月: {项: 数组}}。对每个检验月 c, 用扰动后的面板重跑, 比对 months_of(c) 里每个月每一项。
    perturbed(c) 可传入预先算好的扰动面板 (多条管线共用同一份随机数)。返回逐 (检验月, 项) 的比对表。"""
    cutoffs = list(cutoffs)
    need = sorted({t for c in cutoffs for t in months_of(c)})
    base = run_fn(RET, need) if base is None else base
    rows = []
    for c in cutoffs:
        Rp = perturbed(c) if perturbed is not None else perturb_after(RET, clock, c)
        got = run_fn(Rp, months_of(c))
        keys = sorted({k for t in months_of(c) for k in base.get(t, {})})
        for k in keys:
            ms = [t for t in months_of(c) if k in base.get(t, {})]
            bad = [t for t in ms if not _same(base[t][k], got.get(t, {}).get(k))]
            rows.append({"管线": label, "检验月": str(clock.sig[c].date()), "项": k, "比对月数": len(ms), "不一致月数": len(bad),
                         "首个不一致月": str(clock.sig[bad[0]].date()) if bad else ""})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- 三、配对增量与多域合并
def log_excess(net: pd.Series, bench: pd.Series) -> pd.Series:
    r = net.dropna()
    return np.log1p(r) - np.log1p(bench.reindex(r.index))


def nw_t(x, lag: int = NW_LAG) -> float:
    """均值的 Newey–West t (Bartlett 权重)。"""
    x = np.asarray(x, dtype=float); x = x[~np.isnan(x)]; n = len(x)
    if n < 12:
        return np.nan
    e = x - x.mean(); s = e @ e / n
    for k in range(1, lag + 1):
        s += 2 * (1 - k / (lag + 1)) * (e[k:] @ e[:-k]) / n
    return float(x.mean() / np.sqrt(s / n)) if s > 0 else np.nan


def paired(nets_a: dict, nets_b: dict, benches: dict, doms: list[str]) -> tuple[pd.DataFrame, dict]:
    """nets_*: {域: 月度净收益}; 返回 (月 × 域 的对数超额差, 汇总)。年化单位为「个点」(对数收益 × 1200)。"""
    D = pd.DataFrame({d: log_excess(nets_a[d], benches[d]) - log_excess(nets_b[d], benches[d]) for d in doms})
    m = D.mean(axis=1).dropna()
    dm = D.mean() * 1200
    sgn = np.sign(m.mean())
    C = D.dropna().corr().values; rho = float(C[np.triu_indices(len(doms), 1)].mean()) if len(doms) > 1 else np.nan
    out = {"每年%": float(m.mean() * 1200), "NW t": nw_t(m), "普通 t": float(m.mean() / m.std() * np.sqrt(len(m))),
           "按域聚类 t(参考)": float(dm.mean() / dm.std(ddof=1) * np.sqrt(len(dm))) if dm.std() > 0 else np.nan,
           "前段每年%": float(m[m.index < H2].mean() * 1200), "后段每年%": float(m[m.index >= H2].mean() * 1200),
           "为正的域": int((dm > 0).sum()), "同向的域": int((np.sign(dm) == sgn).sum()), "月数": int(len(m)),
           "域间平均相关": rho, "有效独立域数": float(len(doms) / (1 + (len(doms) - 1) * rho)) if rho == rho else np.nan}
    return D, out


# ---------------------------------------------------------------- 四、噪声底判定
def noise_floor(placebos: dict[str, dict]) -> dict:
    """placebos: {扰动名: paired 汇总}。F = 年化绝对值最大, Ft = NW |t| 最大。"""
    F = max(abs(v["每年%"]) for v in placebos.values()); Ft = max(abs(v["NW t"]) for v in placebos.values())
    return {"F": float(F), "Ft": float(Ft)}


def verdict(s: dict, floor: dict, n_dom: int = 18, min_dom: int = 12) -> dict:
    """SPEC.4.82 第五节: ① |年化| ≥ 2F ② |NW t| ≥ max(2, Ft) ③ 前后两段同号 ④ 同向的域 ≥ 12/18。"""
    c1 = abs(s["每年%"]) >= 2 * floor["F"]
    c2 = abs(s["NW t"]) >= max(2.0, floor["Ft"])
    c3 = np.sign(s["前段每年%"]) == np.sign(s["后段每年%"]) != 0
    c4 = s["同向的域"] >= min_dom * n_dom / 18
    return {"①幅度≥2F": bool(c1), "②t≥max(2,Ft)": bool(c2), "③两段同号": bool(c3), "④同向域≥12": bool(c4),
            "结论": "成立" if (c1 and c2 and c3 and c4) else "在噪声内"}
