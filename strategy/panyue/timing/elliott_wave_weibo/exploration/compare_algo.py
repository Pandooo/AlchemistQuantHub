"""r2: 算法浪型 vs 博主 —— 收紧的斐波那契反推 + 同时刻同标的「算法自出目标」对比 (SPEC §3.4)。

1. 收紧反推: 只用 m≥5 浪级、最近 6 个已确认拐点的**相邻**段, 比例只取博主明说用过的
   回撤 {0.2,0.3,0.382,0.5,0.618,0.7} 与延伸/投影 {1.0,1.618}; 容差 0.3%。对照 = 点位随机扰动 ±1~6%
2. 算法自出目标 (不看博主): 在博主每个事前目标的发帖时刻, 取 m=5 级最近已确认拐点:
   - 最近拐点是高点 (上涨段刚结束) → 向下目标 = 该段 0.382 / 0.618 回撤
   - 最近拐点是低点 → 向上目标 = 低点 + 1.0 / 1.618 × 前一段上涨
   与博主同口径做触及 + 镜像对照; loss = |ln(博主点位 / 算法最近候选)|, 方向一致率
运行 (项目根): .venv/bin/python3 strategy/panyue/timing/elliott_wave_weibo/exploration/compare_algo.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import px  # noqa: E402
import wave_engine as we  # noqa: E402
from eval_robust import block_boot  # noqa: E402

RNG = np.random.default_rng(5)
RETR = np.array([0.2, 0.3, 0.382, 0.5, 0.618, 0.7])
EXT = np.array([1.0, 1.618])


def tight_match(level: float, pts: list[tuple[int, float, int]], tol: float = 0.003) -> tuple[bool, str | None]:
    pts = pts[-6:]
    for k in range(1, len(pts)):
        a, b = pts[k - 1][1], pts[k][1]
        for r in RETR:
            if abs((b - r * (b - a)) / level - 1) <= tol:
                return True, f"retr{r}"
        for r in EXT:
            if abs((b + r * (b - a)) / level - 1) <= tol:
                return True, f"ext{r}"
        if k >= 2:
            c0, c1 = pts[k - 2][1], pts[k - 1][1]
            for r in EXT:
                if abs((b + r * (c1 - c0)) / level - 1) <= tol:
                    return True, f"proj{r}"
    return False, None


def confirmed(piv: list[we.Pivot], t: int) -> list[tuple[int, float, int]]:
    return [(p.i, p.price, p.kind) for p in piv if p.confirm_i <= t]


def main() -> None:
    P = px.get_px()
    d = HERE / "data"
    A = pd.read_parquet(d / "eval_touch_robust.parquet")
    cache5, cache8 = {}, {}
    # 1. 收紧反推 (用全部事前去重点位)
    lv = pd.read_parquet(d / "levels.parquet")
    lv = lv[(~lv.claim) & lv.asset.notna()].copy()
    lv["k"] = lv.level.map(lambda x: float(f"{x:.4g}"))
    lv = lv.sort_values("avail_time").drop_duplicates(["asset", "k"])
    rows = []
    for r in lv.itertuples():
        df = P[r.asset]
        if (df.high == df.low).mean() > 0.5:
            continue
        i0, _ = px.locate(r.asset, r.avail_time)
        if i0 < 200:
            continue
        for m, cache in ((5.0, cache5), (8.0, cache8)):
            if r.asset not in cache:
                cache[r.asset] = we.zigzag(df, m)
        pts = sorted(set(confirmed(cache5[r.asset], i0) + confirmed(cache8[r.asset], i0)))
        ok, how = tight_match(r.level, pts)
        ctrl = np.mean([tight_match(r.level * np.exp(RNG.uniform(0.01, 0.06) * RNG.choice([-1, 1])), pts)[0] for _ in range(10)])
        rows.append(dict(asset=r.asset, kind=r.kind, ok=ok, how=how, ctrl=ctrl, avail_time=r.avail_time))
    T = pd.DataFrame(rows)
    T.to_parquet(d / "fib_tight.parquet", index=False)
    print(f"== 收紧反推: 点位 {len(T)} | 被解释 {T.ok.mean():.3f} | 随机扰动对照 {T.ctrl.mean():.3f} | 超额 {T.ok.mean() - T.ctrl.mean():+.3f}")
    print(T[T.ok].how.value_counts().head(10).to_string())
    for k, g in T.groupby("kind"):
        print(f"   {k:9s} n={len(g):3d} 解释 {g.ok.mean():.3f} 对照 {g.ctrl.mean():.3f}")

    # 2. 算法自出目标 @ 博主同一时刻
    out = []
    for r in A.drop_duplicates(["asset", "avail_time", "H"]).itertuples():
        df = P[r.asset]
        if (df.high == df.low).mean() > 0.5:
            continue
        i0, i1 = px.locate(r.asset, r.avail_time)
        if r.asset not in cache5:
            cache5[r.asset] = we.zigzag(df, 5.0)
        pts = confirmed(cache5[r.asset], i0)
        if len(pts) < 3:
            continue
        (ia, pa, ka), (ib, pb, kb) = pts[-2], pts[-1]
        if kb == 1:
            cands = [pb - x * (pb - pa) for x in (0.382, 0.618)]
        else:
            leg = pa - pts[-3][1] if pts[-3][2] == -1 else pa - pb
            cands = [pb + x * abs(leg) for x in (1.0, 1.618)]
        seg = df.iloc[i1:i1 + r.H]
        p0 = df["close"].iloc[i0]
        for lvl in cands:
            up = lvl > p0
            hit = bool((seg["high"] >= lvl).any()) if up else bool((seg["low"] <= lvl).any())
            mir = p0 * p0 / lvl
            mhit = bool((seg["low"] <= mir).any()) if up else bool((seg["high"] >= mir).any())
            out.append(dict(asset=r.asset, avail_time=r.avail_time, H=r.H, level=lvl, up=up, hit=hit, mirror_hit=mhit))
        same = A[(A.asset == r.asset) & (A.avail_time == r.avail_time) & (A.H == r.H)]
        for s in same.itertuples():
            near = min(cands, key=lambda c: abs(np.log(s.level / c)))
            out.append(dict(asset=r.asset, avail_time=r.avail_time, H=r.H, blogger_level=s.level,
                            loss=abs(np.log(s.level / near)), dir_agree=(s.up == (near > p0)), _cmp=True))
    O = pd.DataFrame(out)
    O.to_parquet(d / "compare_algo.parquet", index=False)
    alg = (O[O["_cmp"].isna()] if "_cmp" in O else O).copy()
    alg[["hit", "mirror_hit"]] = alg[["hit", "mirror_hit"]].astype(bool)
    cmp_ = O[O["_cmp"].fillna(False).astype(bool)].copy() if "_cmp" in O else pd.DataFrame()
    if len(cmp_):
        cmp_["dir_agree"] = cmp_["dir_agree"].astype(bool)
    print("== 算法自出目标 (博主同时刻) vs 博主 ==")
    for h in (20, 60):
        a = alg[alg.H == h].copy()
        a["blk"] = a["asset"] + "|" + pd.to_datetime(a["avail_time"]).dt.strftime("%Y-%m")
        e = block_boot(a, lambda x: x.hit.mean() - x.mirror_hit.mean(), n=2000)
        b = A[A.H == h]
        print(f"H={h} 算法 n={len(a)} 命中 {a.hit.mean():.3f} 镜像 {a.mirror_hit.mean():.3f} 差 {e[0]:+.3f} [{e[1]:+.3f},{e[2]:+.3f}]"
              f" | 博主 n={len(b)} 命中 {b.hit.mean():.3f} 镜像 {b.mirror_hit.mean():.3f} 差 {b.hit.mean() - b.mirror_hit.mean():+.3f}")
        c = cmp_[cmp_.H == h]
        if len(c):
            print(f"   loss(|ln 博主/算法最近候选|) 中位 {c.loss.median():.4f} 均值 {c.loss.mean():.4f} | ≤1% 占比 {(c.loss <= 0.01).mean():.3f} | 方向一致 {c.dir_agree.mean():.3f}")


if __name__ == "__main__":
    main()
