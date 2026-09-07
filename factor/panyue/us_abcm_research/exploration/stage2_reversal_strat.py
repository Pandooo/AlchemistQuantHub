#!/usr/bin/env python3
"""基于「alpha 强度随市场状态变化」构建策略 (用户 2026-09-07 反转假设的落地检验)。

诊断结论: alpha 在任何状态下 IC 都为正 (非反转), 但强度随状态剧变 —— 回撤最深档 IC fwd20 +0.0571
(全样本 +0.0181), 市场刚大涨档几乎归零 (胜率 0.459); den 极低事件日 +20 天 IC 冲到 +0.1143。

三类策略 (全部严格 OOS: 状态分位用扩张窗, 信号只用 t 日可知信息):
  R  纯反转 (对照)        score = −mu            —— 若反转假设成立它该赢
  CR 条件反转            极端态反号, 常态正向
  SE 状态增强 (不反号)    极端态满仓/集中, 亢奋态降仓
基准 ^SP500TR, S&P500 域, 月末调仓 T+1 建仓, 千 1.5; 指标 = 标准六件套前四项。
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from scipy.stats import rankdata

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator                # noqa: E402
import index_domain_backtest as IDB                          # noqa: E402
from gild_vs_fmp_backtest import _wide                       # noqa: E402

ROOT = HERE.parent / "rounds/r4/stage2_timing"


def mdd(n): return float((n / n.cummax() - 1).min() * 100)
def ann(n):
    y = (n.index[-1] - n.index[0]).days / 365.25
    return float((n.iloc[-1] ** (1 / y) - 1) * 100)


def main() -> int:
    ev = SP500Evaluator(ROOT / "r3_weekly"); T = ev.T
    mw = json.loads((ROOT / "r3_weekly/meta.json").read_text())
    md = json.loads((ROOT / "r3_daily/meta.json").read_text())
    aw = np.array(["_a" in n for n in mw["names"]]); ad = np.array(["_a" in n for n in md["names"]])
    X = np.concatenate([np.load(ROOT / "r3_daily/expo.npy")[:, :, ad],
                        np.load(ROOT / "r3_weekly/expo.npy")[:, :, aw]], axis=2)
    mu = np.where(ev.elig, np.nanmean(np.where(np.isfinite(X), X, np.nan), axis=2), np.nan)
    del X
    den = np.nanmean(mu, axis=1)
    A = ev.close
    fwd = np.full_like(A, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        fwd[:T - 21] = A[21:] / A[1:T - 20] - 1.0
    fwd[~ev.elig] = np.nan

    b = _wide(IDB.BENCH_MATRIX).reindex(ev.dates, method="ffill")
    gspc = b["^GSPC"]
    ddown = (gspc / gspc.rolling(250, min_periods=60).max() - 1).to_numpy()
    ret5 = gspc.pct_change(5).to_numpy()

    def expq(v, q, minp=252):
        return pd.Series(v, index=ev.dates).expanding(minp).quantile(q).to_numpy()

    # 状态标记 (严格 OOS)
    deep = np.isfinite(ddown) & (ddown <= expq(ddown, 0.20))        # 回撤最深 20%
    hot = np.isfinite(ret5) & (ret5 >= expq(ret5, 0.80))            # 市场刚大涨 20%
    dlow = np.isfinite(den) & (den <= expq(den, 0.05))              # den 极低 5% (事件)
    # 事件后 10~30 日窗口
    post = np.zeros(T, bool)
    for i in np.flatnonzero(dlow):
        post[min(i + 10, T - 1):min(i + 31, T)] = True
    print(f"[strat] 状态覆盖: 回撤最深 {deep.sum()} 日 · 刚大涨 {hot.sum()} 日 · "
          f"den极低事件 {dlow.sum()} 日 · 事件后10~30日 {post.sum()} 日")

    def smooth(x, N):
        s = pd.DataFrame(x).rolling(N, min_periods=max(1, N // 3)).mean().to_numpy()
        s[~ev.elig] = np.nan
        return s

    N = 60          # 用较短平滑, 避免长窗把状态信息抹平
    base = smooth(mu, N)
    S = {}
    S["基线 mu 平滑60 (正向)"] = (base, None)
    S["R 纯反转 −mu"] = (-base, None)
    # 条件反转: 极端态当日反号 (信号层), 其余正向
    for lbl, st in (("回撤最深档", deep), ("den极低事件日", dlow)):
        sc = base.copy()
        sc[st] = -sc[st]
        S[f"CR 条件反转 @{lbl}"] = (sc, None)
    # 状态增强: 不反号, 只调仓位
    expo_deep = np.where(deep, 1.0, 0.6)                    # 回撤深时满仓, 常态六成
    expo_hot = np.where(hot, 0.5, 1.0)                      # 刚大涨时半仓
    expo_post = np.where(post, 1.0, 0.6)                    # 事件后 10~30 日满仓
    S["SE 回撤深满仓/常态6成"] = (base, expo_deep)
    S["SE 刚大涨半仓"] = (base, expo_hot)
    S["SE 事件后10-30日满仓"] = (base, expo_post)

    def ic_stats(sc):
        v = []
        for t in range(T):
            m = ev.elig[t] & np.isfinite(sc[t]) & np.isfinite(fwd[t])
            if m.sum() < 60: continue
            v.append(np.corrcoef(rankdata(sc[t][m]), rankdata(fwd[t][m]))[0, 1])
        a = np.asarray(v); return float(np.nanmean(a)), float(np.nanmean(a > 0))

    rows = []
    print(f"\n{'策略':<26s}{'IC均值':>9s}{'IC胜率':>8s}{'10组绝对%':>10s}{'10组MDD%':>10s}"
          f"{'20组绝对%':>10s}{'20组MDD%':>10s}{'20组相对%':>10s}{'20组相对MDD%':>13s}")
    for name, (sc, expo) in S.items():
        icm, icw = ic_stats(sc)
        kw = {} if expo is None else {"exposure": expo}
        g10 = ev.run_groups(sc, "me", 10); g20 = ev.run_groups(sc, "me", 20)
        n10, n20, bm = g10["nav"]["G10"], g20["nav"]["G20"], g20["nav"]["BENCH"]
        if expo is not None:      # 仓位择时只作用在多头组合上, 用 run_phase 的 exposure
            n20 = ev.run_phase(sc, "me", 25, exposure=expo)["nav"]     # Top25 ≈ 20 组的多头组
            n10 = ev.run_phase(sc, "me", 50, exposure=expo)["nav"]
            bm = ev.bench.reindex(n20.index, method="ffill"); bm = bm / bm.iloc[0]
        r = {"策略": name, "IC均值": icm, "IC胜率": icw,
             "10组多头绝对年化%": ann(n10), "10组多头绝对MDD%": mdd(n10),
             "20组多头绝对年化%": ann(n20), "20组多头绝对MDD%": mdd(n20),
             "20组多头相对年化%": ann(n20) - ann(bm), "20组多头相对MDD%": mdd(n20 / bm)}
        rows.append(r)
        print(f"{name:<26s}{icm:>+9.4f}{icw:>8.3f}{r['10组多头绝对年化%']:>+10.2f}{r['10组多头绝对MDD%']:>+10.2f}"
              f"{r['20组多头绝对年化%']:>+10.2f}{r['20组多头绝对MDD%']:>+10.2f}"
              f"{r['20组多头相对年化%']:>+10.2f}{r['20组多头相对MDD%']:>+13.2f}")
    pd.DataFrame(rows).to_parquet(ROOT / "reversal_strat.parquet")
    print(f"\n基准 ^SP500TR 年化 {ann(ev.bench / ev.bench.iloc[0]):.2f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
