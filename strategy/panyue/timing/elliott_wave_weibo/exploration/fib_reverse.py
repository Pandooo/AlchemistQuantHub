"""r2: 博主点位的斐波那契反推 + 显式比例位的锚点复现 (SPEC §3.4)。

1. 反推: 每个事前点位 (去重), 在发帖时已确认的多浪级拐点上找 a+r(b−a) / c+r(b−a) 的精确解释 (容差 0.15%)
   对照: 同一点位 ×exp(±U[1%,6%]) 随机扰动 5 次 → 随机点位的「被解释率」; 真实 − 对照 = 机械化斐波那契占比
2. 显式比例位 (OCR/正文写明「0.382回撤在X」): 用其声明的比例反查锚点, 衡量算法拐点能否复现博主的锚点
运行 (项目根): .venv/bin/python3 strategy/panyue/timing/elliott_wave_weibo/exploration/fib_reverse.py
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

RNG = np.random.default_rng(11)


def main() -> pd.DataFrame:
    P = px.get_px()
    lv = pd.read_parquet(HERE / "data" / "levels.parquet")
    lv = lv[(~lv.claim) & lv.asset.notna()].copy()
    lv["lv_key"] = lv.level.map(lambda x: float(f"{x:.4g}"))
    lv = lv.sort_values("avail_time").drop_duplicates(["asset", "lv_key", "kind"], keep="first")
    piv_cache = {}
    rows = []
    for r in lv.itertuples():
        df = P[r.asset]
        if (df.high == df.low).mean() > 0.5:  # 只有收盘价的标的 (A 股指数) 不做拐点反推
            continue
        i0, _ = px.locate(r.asset, r.avail_time)
        if i0 < 120:
            continue
        if r.asset not in piv_cache:
            piv_cache[r.asset] = we.multi_zigzag(df)
        pts = we.known_pivots(piv_cache[r.asset], df, i0)
        best = we.fib_match(r.level, pts)
        ctrl = []
        for _ in range(5):
            u = RNG.uniform(0.01, 0.06) * RNG.choice([-1, 1])
            ctrl.append(we.fib_match(r.level * np.exp(u), pts) is not None)
        anchor_ok = None
        if r.kind == "fib" and r.ratio and r.ratio == r.ratio:
            # 声明比例 r: 在 retr 族里找 (1-r) 或 ext 族里找 r 的锚点对, 容差 0.3%
            hit = False
            for (ia, pa, ka) in pts:
                for (ib, pb, kb) in pts:
                    if ib <= ia or ka == kb:
                        continue
                    for fit in (pb - r.ratio * (pb - pa), pb + r.ratio * (pb - pa)):
                        if abs(fit / r.level - 1) <= 0.003:
                            hit = True
                            break
                    if hit:
                        break
                if hit:
                    break
            anchor_ok = hit
        rows.append(dict(asset=r.asset, avail_time=r.avail_time, mblogid=r.mblogid, kind=r.kind, src=r.src,
                         level=r.level, stated_ratio=r.ratio, matched=best is not None,
                         err=best[0] if best else np.nan, family=best[1] if best else None,
                         ratio=best[2] if best else np.nan, anchors=str(best[3]) if best else None,
                         ctrl_rate=float(np.mean(ctrl)), anchor_ok=anchor_ok))
    res = pd.DataFrame(rows)
    res.to_parquet(HERE / "data" / "fib_reverse.parquet", index=False)
    return res


if __name__ == "__main__":
    res = main()
    print(f"点位 {len(res)} | 被斐波那契精确解释 {res.matched.mean():.3f} | 随机扰动对照 {res.ctrl_rate.mean():.3f}")
    print(res.groupby("kind").agg(n=("matched", "size"), real=("matched", "mean"), ctrl=("ctrl_rate", "mean")).round(3))
    m = res[res.matched]
    print(m.groupby(["family", "ratio"]).size().sort_values(ascending=False).head(20))
    f = res[res.kind == "fib"]
    if len(f):
        print(f"显式比例位 {len(f)} 个, 声明比例可在算法拐点上复现锚点: {f.anchor_ok.mean():.3f}")
        print(f.stated_ratio.value_counts().head(12))
