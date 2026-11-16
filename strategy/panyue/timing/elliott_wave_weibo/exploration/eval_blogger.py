"""r1: 博主事前点位与方向判断的前瞻检验 (SPEC §3.2)。

三项检验 (均只用事前、可公开获得的信息; claim=True 的事后宣称不进):
  A 目标触及: target/limit/range/fib 点位, 发帖后 H 根 bar 内是否触及;
    对照 = 同标的发帖前 5 年内「随机起点 + 同相对距离」的经验触及率 (p_emp), 另报零漂移 GBM 理论值 (p_gbm)
  B 越线后行为: monitor/support/resist/brk 点位, 发帖后 H 根内首次收盘越线 → 越线后 20 根超额收益
    (超额 = 减去该标的发帖前 5 年 20 根平均收益); 方向按博主语义 (向下跌破看弱 / 向上突破看强) 取号;
    对照 = 同标的随机起点、同相对距离的随机点位 (Monte Carlo 50 次/事件)
  C 方向判断: 子代理抽出的 forecast up/down, 发帖后 20/60 根收益符号; 对照 = 同标的发帖前 5 年同窗上涨频率
时点: T0 = 发帖时已收盘的最后一根 bar (P0 = 其收盘价); 检验窗从发帖后开盘的第一根 bar 起 (px.locate)。
运行 (项目根): .venv/bin/python3 strategy/panyue/timing/elliott_wave_weibo/exploration/eval_blogger.py
"""
from __future__ import annotations

import glob
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import px  # noqa: E402

HS = (20, 60)
LOOKBACK = 1260
RNG = np.random.default_rng(20261116)
TOUCH_KINDS = {"target", "limit", "range_lo", "range_hi", "fib"}
LINE_KINDS = {"monitor", "support", "resist", "brk"}


def fwd_extremes(df: pd.DataFrame, h: int) -> tuple[np.ndarray, np.ndarray]:
    """fmax[s] = max(high[s+1..s+h]) / close[s]; fmin 同理 (不足 h 根为 NaN)。"""
    hi, lo, c = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    n = len(c)
    fmax = np.full(n, np.nan)
    fmin = np.full(n, np.nan)
    hs = pd.Series(hi[::-1]).rolling(h, min_periods=h).max().to_numpy()[::-1]
    ls = pd.Series(lo[::-1]).rolling(h, min_periods=h).min().to_numpy()[::-1]
    fmax[:-1] = hs[1:] / c[:-1]
    fmin[:-1] = ls[1:] / c[:-1]
    return fmax, fmin


def dedupe(df: pd.DataFrame, kinds: set[str]) -> pd.DataFrame:
    d = df[(~df["claim"]) & df["asset"].notna() & df["kind"].isin(kinds)].copy()
    d["lv_key"] = d["level"].map(lambda x: float(f"{x:.4g}"))
    return d.sort_values("avail_time").drop_duplicates(["asset", "lv_key"], keep="first")


def test_touch(levels: pd.DataFrame) -> pd.DataFrame:
    P = px.get_px()
    cache: dict = {}
    rows = []
    for r in dedupe(levels, TOUCH_KINDS).itertuples():
        df = P[r.asset]
        i0, i1 = px.locate(r.asset, r.avail_time)
        if i0 < 60 or i1 >= len(df):
            continue
        p0 = df["close"].iloc[i0]
        ratio = r.level / p0
        if abs(np.log(ratio)) < 0.002:
            continue
        up = ratio > 1
        lr = np.log(df["close"]).diff().to_numpy()
        sig = np.nanstd(lr[max(1, i0 - 59):i0 + 1])
        for h in HS:
            if i1 + h > len(df):
                continue
            seg = df.iloc[i1:i1 + h]
            path = seg["high"].to_numpy() if up else seg["low"].to_numpy()
            hitpos = np.where(path >= r.level)[0] if up else np.where(path <= r.level)[0]
            key = (r.asset, h)
            if key not in cache:
                cache[key] = fwd_extremes(df, h)
            fmax, fmin = cache[key]
            lo = max(0, i0 - LOOKBACK)
            hist = (fmax if up else fmin)[lo:i0 - h]
            hist = hist[np.isfinite(hist)]
            if len(hist) < 120:
                continue
            p_emp = float(np.mean(hist >= ratio) if up else np.mean(hist <= ratio))
            p_gbm = float(2 * (1 - stats.norm.cdf(abs(np.log(ratio)) / (sig * np.sqrt(h))))) if sig > 0 else np.nan
            rows.append(dict(asset=r.asset, avail_time=r.avail_time, mblogid=r.mblogid, src=r.src, kind=r.kind,
                             level=r.level, p0=p0, dist=float(np.log(ratio)), up=up, H=h,
                             hit=bool(len(hitpos)), bars_to_hit=int(hitpos[0]) + 1 if len(hitpos) else np.nan,
                             p_emp=p_emp, p_gbm=min(p_gbm, 1.0)))
    return pd.DataFrame(rows)


def _first_cross(c: np.ndarray, level: float, below: bool) -> int | None:
    idx = np.where(c < level)[0] if below else np.where(c > level)[0]
    return int(idx[0]) if len(idx) else None


def _signed_excess(df: pd.DataFrame, i0: int, i1: int, level: float, h: int, k: int = 20) -> float | None:
    c = df["close"].to_numpy()
    below = level < c[i0]
    seg = c[i1:i1 + h]
    j = _first_cross(seg, level, below)
    if j is None:
        return None
    t = i1 + j
    if t + k >= len(c):
        return None
    fwd = np.log(c[t + k] / c[t])
    lo = max(1, i0 - LOOKBACK)
    base = np.log(c[lo + k:i0 + 1] / c[lo:i0 + 1 - k]).mean()
    ex = fwd - base
    return float(-ex if below else ex)


def test_lines(levels: pd.DataFrame, h: int = 60, k: int = 20, n_mc: int = 50) -> pd.DataFrame:
    P = px.get_px()
    rows = []
    for r in dedupe(levels, LINE_KINDS).itertuples():
        df = P[r.asset]
        i0, i1 = px.locate(r.asset, r.avail_time)
        if i0 < LOOKBACK // 4 or i1 + h + k >= len(df):
            continue
        p0 = df["close"].iloc[i0]
        rel = r.level / p0
        if abs(np.log(rel)) < 0.002:
            continue
        real = _signed_excess(df, i0, i1, r.level, h, k)
        lo = max(LOOKBACK // 4, i0 - LOOKBACK)
        sims = []
        for s in RNG.integers(lo, max(lo + 1, i0 - h - k), n_mc):
            v = _signed_excess(df, int(s), int(s) + 1, df["close"].iloc[int(s)] * rel, h, k)
            if v is not None:
                sims.append(v)
        rows.append(dict(asset=r.asset, avail_time=r.avail_time, mblogid=r.mblogid, kind=r.kind, level=r.level,
                         p0=p0, dist=float(np.log(rel)), crossed=real is not None, signed_excess=real,
                         mc_cross_rate=len(sims) / n_mc, mc_mean=float(np.mean(sims)) if sims else np.nan))
    return pd.DataFrame(rows)


def test_direction() -> pd.DataFrame:
    P = px.get_px()
    rows = []
    for f in glob.glob(str(HERE / "extract/predictions_part*.jsonl")):
        for l in open(f, encoding="utf-8"):
            try:
                d = json.loads(l)
            except json.JSONDecodeError:
                continue
            a = d.get("asset_key")
            if d.get("kind") not in ("forecast", "conditional") or d.get("direction") not in ("up", "down") or a not in P:
                continue
            notes = str(d.get("notes") or "")
            if "关注列表" in notes or "[重申]" in notes or "[进度]" in notes:
                continue
            t = pd.Timestamp(d["time"])
            df = P[a]
            i0, i1 = px.locate(a, t)
            if i0 < 260:
                continue
            c = df["close"].to_numpy()
            for h in HS:
                if i0 + 1 + h >= len(c):
                    continue
                ret = np.log(c[i0 + 1 + h] / c[i0 + 1])  # P13: T+1 收盘进场
                lo = max(1, i0 - LOOKBACK)
                hist = np.log(c[lo + h:i0 + 1] / c[lo:i0 + 1 - h])
                p_up = float(np.mean(hist > 0))
                sgn = 1 if d["direction"] == "up" else -1
                rows.append(dict(asset=a, time=t, mblogid=d.get("mblogid"), kind=d["kind"], dir=d["direction"], H=h,
                                 ret=float(ret), correct=bool(np.sign(ret) == sgn),
                                 p_base=p_up if sgn > 0 else 1 - p_up,
                                 excess=float(sgn * (ret - hist.mean()))))
    df = pd.DataFrame(rows)
    return df.drop_duplicates(["asset", "time", "dir", "H"]) if len(df) else df


def binom_z(hit: pd.Series, p: pd.Series) -> tuple[float, float]:
    e, v = p.sum(), (p * (1 - p)).sum()
    z = (hit.sum() - e) / np.sqrt(v) if v > 0 else np.nan
    return float(z), float(2 * (1 - stats.norm.cdf(abs(z))))


def main() -> None:
    levels = pd.read_parquet(HERE / "data" / "levels.parquet")
    out = HERE / "data"
    A = test_touch(levels)
    A.to_parquet(out / "eval_touch.parquet", index=False)
    B = test_lines(levels)
    B.to_parquet(out / "eval_lines.parquet", index=False)
    C = test_direction()
    C.to_parquet(out / "eval_direction.parquet", index=False)

    print("== A 目标触及 (事前, 去重) ==")
    for h in HS:
        a = A[A.H == h]
        if a.empty:
            continue
        z, p = binom_z(a.hit, a.p_emp)
        print(f"H={h}: n={len(a)} 命中率 {a.hit.mean():.3f} | 经验基准 {a.p_emp.mean():.3f} | GBM {a.p_gbm.mean():.3f} | z={z:.2f} p={p:.3g}")
        for g, gg in a.groupby("up"):
            z2, p2 = binom_z(gg.hit, gg.p_emp)
            print(f"   {'向上目标' if g else '向下目标'} n={len(gg)} 命中 {gg.hit.mean():.3f} 基准 {gg.p_emp.mean():.3f} z={z2:.2f}")
    print("== B 越线后 20 根超额 (按博主语义取号, 正=说对) ==")
    b = B[B.crossed]
    if len(b):
        t = stats.ttest_1samp(b.signed_excess, 0)
        print(f"n点位={len(B)} 越线={len(b)} 越线率 {B.crossed.mean():.3f} (随机点位 {B.mc_cross_rate.mean():.3f}) | "
              f"取号超额均值 {b.signed_excess.mean():.4f} t={t.statistic:.2f} | 随机点位均值 {B.mc_mean.mean():.4f}")
    print("== C 方向判断 ==")
    for h in HS:
        c = C[C.H == h]
        if c.empty:
            continue
        z, p = binom_z(c.correct, c.p_base)
        print(f"H={h}: n={len(c)} 正确率 {c.correct.mean():.3f} | 基准 {c.p_base.mean():.3f} | z={z:.2f} | 取号超额均值 {c.excess.mean():.4f}")


if __name__ == "__main__":
    main()
