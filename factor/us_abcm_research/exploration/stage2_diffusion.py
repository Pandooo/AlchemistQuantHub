#!/usr/bin/env python3
"""连续序列 / 环比扩散指数 实验 (用户 2026-09-07 提出)。

现有 ③ 用的是**水平值投票**: 数有多少个头把该股放在截面高位 (expo > 1)。
本实验改为**变化量**: 模型对该股的看法是否在**改善**。

  ① 每个头做 N 日环比变化      d_h(t,i) = expo_h(t,i) − expo_h(t−N,i)
  ② 逐日截面聚合成一致性因子:
       DI_net  净扩散 = (上升头数 − 下降头数) / 有效头数     ∈ [−1,1]
       DI_up   上升比例 = 上升头数 / 有效头数                ∈ [0,1]
       MEAN    平均变化 = mean_h(d_h)
  ③ 再取 M 日均值平滑

扫 N × M 网格找**平台**(不报尖点), 并对比头集 (alpha48 / all96) 与三种聚合方式。
粗筛用 3 相位 (月末/+0/+10) 均值, 精筛用完整 5 相位 × 三窗口 + 分组。
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, PHASES     # noqa: E402
from stage2_timing_styleref import smooth, csrank          # noqa: E402
import ensemble_group_backtest as E                        # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"
OUT = HERE.parent / "rounds/r4/stage2_timing"
NS = (1, 3, 5, 10, 21, 42, 63)
MS = (1, 5, 10, 21, 42, 63, 126)
COARSE = ("me", 0, 10)


def build(X: np.ndarray, sel: np.ndarray, N: int, elig: np.ndarray) -> dict[str, np.ndarray]:
    """一个 N 下的三种聚合。X (T,Nsp,H) float32; 变化量在**同一标的的时间序列**上算。"""
    Xs = X[:, :, sel]
    T = Xs.shape[0]
    d = np.full_like(Xs, np.nan)
    d[N:] = Xs[N:] - Xs[:-N]
    fin = np.isfinite(d)
    nh = fin.sum(axis=2).astype("float64")            # 有效头数
    up = (fin & (d > 0)).sum(axis=2).astype("float64")
    dn = (fin & (d < 0)).sum(axis=2).astype("float64")
    with np.errstate(invalid="ignore", divide="ignore"):
        di_net = np.where(nh >= 8, (up - dn) / nh, np.nan)
        di_up = np.where(nh >= 8, up / nh, np.nan)
        mean = np.where(nh >= 8, np.nansum(np.where(fin, d, 0.0), axis=2) / nh, np.nan)
    for a in (di_net, di_up, mean):
        a[~elig] = np.nan
    return {"DI_net": di_net, "DI_up": di_up, "MEAN": mean}


def main() -> int:
    ev = SP500Evaluator(BASE)
    X = ev.load_expo(BASE)
    kinds = np.array(["alpha" if "_a" in n else "risk" for n in ev.names])
    SEL = {"alpha48": kinds == "alpha", "all96": np.ones(96, bool)}
    print(f"[diff] 底座 {ev.T} 日 × {ev.N} 标的 × 96 头; N ∈ {NS}; M ∈ {MS}")

    def coarse(sc):
        return float(np.mean([ev.run_phase(sc, p, 20)["超额%"] for p in COARSE]))

    rows = []
    for sname, sel in SEL.items():
        for N in NS:
            fac = build(X, sel, N, ev.elig)
            for agg, base_sc in fac.items():
                for M in MS:
                    sc = smooth(base_sc, M, ev.elig) if M > 1 else base_sc
                    rows.append({"头集": sname, "聚合": agg, "N": N, "M": M, "粗筛超额": coarse(sc)})
            print(f"  {sname} N={N:<3d} 完成 (最好 {max(r['粗筛超额'] for r in rows if r['头集']==sname and r['N']==N):+.2f})")
    tab = pd.DataFrame(rows)
    tab.to_parquet(OUT / "diffusion_scan.parquet")

    print("\n== 粗筛平台图: 3 相位均超额 % (行=N 环比窗, 列=M 平滑窗) ==")
    for sname in SEL:
        for agg in ("DI_net", "DI_up", "MEAN"):
            sub = tab[(tab["头集"] == sname) & (tab["聚合"] == agg)]
            print(f"\n-- {sname} · {agg} --")
            print(sub.pivot(index="N", columns="M", values="粗筛超额").round(2).to_string())

    print("\n== 各族最好 ==")
    g = tab.groupby(["头集", "聚合"])["粗筛超额"].agg(["max", "mean", "count"]).round(2)
    print(g.sort_values("max", ascending=False).to_string())

    top = tab.sort_values("粗筛超额", ascending=False).head(12)
    print("\n== 粗筛 Top12 ==")
    print(top.round(2).to_string(index=False))
    json.dump(top.to_dict("records"), open(OUT / "diffusion_top.json", "w"), ensure_ascii=False, indent=2, default=float)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
