"""r1 稳健性: 镜像对照 + 波动率基准 + 「标的×月」块自助 (SPEC §3.2 补充)。

镜像对照: 每个事前目标 L (距 P0 为 d = ln(L/P0)), 在**同一发帖后窗口**里检查镜像价位 P0·e^{−d} 是否被触及。
  同时段、同波动 → 「目标命中 − 镜像命中」只剩方向信息 (波动/行情剧烈程度被完全扣掉)。
显著性: 按 (标的, 发帖月) 分块自助 5000 次 —— 同一段金价趋势里的几十个目标高度相关, 不能当独立样本。
运行 (项目根, 在 eval_blogger.py 之后): .venv/bin/python3 strategy/panyue/timing/elliott_wave_weibo/exploration/eval_robust.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import px  # noqa: E402

RNG = np.random.default_rng(3)


def block_boot(df: pd.DataFrame, stat, n: int = 5000) -> tuple[float, float, float]:
    keys = df["blk"].unique()
    groups = {k: g for k, g in df.groupby("blk")}
    vals = []
    for _ in range(n):
        pick = RNG.choice(keys, len(keys), replace=True)
        vals.append(stat(pd.concat([groups[k] for k in pick])))
    vals = np.array(vals)
    est = stat(df)
    return float(est), float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def mirror(A: pd.DataFrame) -> pd.DataFrame:
    P = px.get_px()
    out = []
    for r in A.itertuples():
        df = P[r.asset]
        _, i1 = px.locate(r.asset, r.avail_time)
        seg = df.iloc[i1:i1 + r.H]
        m = r.p0 * np.exp(-r.dist)
        mhit = bool((seg["low"] <= m).any()) if r.up else bool((seg["high"] >= m).any())
        out.append(mhit)
    A = A.copy()
    A["mirror_hit"] = out
    A["blk"] = A["asset"] + "|" + pd.to_datetime(A["avail_time"]).dt.strftime("%Y-%m")
    return A


def main() -> None:
    d = HERE / "data"
    A = mirror(pd.read_parquet(d / "eval_touch.parquet"))
    A.to_parquet(d / "eval_touch_robust.parquet", index=False)
    print("== A' 目标触及: 镜像对照 + 块自助 95% 区间 ==")
    for h in (20, 60):
        a = A[A.H == h]
        e1 = block_boot(a, lambda x: x.hit.mean() - x.mirror_hit.mean())
        e2 = block_boot(a, lambda x: x.hit.mean() - x.p_gbm.mean())
        e3 = block_boot(a, lambda x: x.hit.mean() - x.p_emp.mean())
        print(f"H={h} n={len(a)} 块={a.blk.nunique()} | 命中 {a.hit.mean():.3f} 镜像 {a.mirror_hit.mean():.3f} GBM {a.p_gbm.mean():.3f} 5年经验 {a.p_emp.mean():.3f}")
        print(f"   命中−镜像 {e1[0]:+.3f} [{e1[1]:+.3f},{e1[2]:+.3f}] | 命中−GBM {e2[0]:+.3f} [{e2[1]:+.3f},{e2[2]:+.3f}] | 命中−5年经验 {e3[0]:+.3f} [{e3[1]:+.3f},{e3[2]:+.3f}]")
        for nm, g in (("黄金", a[a.asset == "XAUUSD"]), ("非黄金", a[a.asset != "XAUUSD"])):
            if len(g) > 10:
                print(f"   {nm} n={len(g)} 命中 {g.hit.mean():.3f} 镜像 {g.mirror_hit.mean():.3f} 差 {g.hit.mean() - g.mirror_hit.mean():+.3f}")
        for src, g in a.groupby("src"):
            print(f"   来源 {src} n={len(g)} 命中 {g.hit.mean():.3f} 镜像 {g.mirror_hit.mean():.3f}")
    C = pd.read_parquet(d / "eval_direction.parquet")
    C["blk"] = C["asset"] + "|" + pd.to_datetime(C["time"]).dt.strftime("%Y-%m")
    print("== C' 方向判断: 块自助 ==")
    for h in (20, 60):
        c = C[C.H == h]
        e = block_boot(c, lambda x: x.correct.mean() - x.p_base.mean())
        x = block_boot(c, lambda x: x.excess.mean())
        print(f"H={h} n={len(c)} 块={c.blk.nunique()} 正确−基准 {e[0]:+.3f} [{e[1]:+.3f},{e[2]:+.3f}] | 取号超额 {x[0]:+.4f} [{x[1]:+.4f},{x[2]:+.4f}]")
    B = pd.read_parquet(d / "eval_lines.parquet")
    b = B[B.crossed].copy()
    b["blk"] = b["asset"] + "|" + pd.to_datetime(b["avail_time"]).dt.strftime("%Y-%m")
    e = block_boot(b, lambda x: x.signed_excess.mean())
    print(f"== B' 越线后取号超额 (块自助) n={len(b)}: {e[0]:+.4f} [{e[1]:+.4f},{e[2]:+.4f}] | 随机点位 {B.mc_mean.mean():+.4f}")
    for k, g in b.groupby("kind"):
        print(f"   {k} n={len(g)} 均值 {g.signed_excess.mean():+.4f}")


if __name__ == "__main__":
    main()
