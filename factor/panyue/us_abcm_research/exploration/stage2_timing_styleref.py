#!/usr/bin/env python3
"""候选 vs **最优风格组合** 的增量检验 + 逐年拆解。

归因已证明候选的超额靠风格暴露。剩下的问题是: 候选相对一个**直接用风格搭出来的组合**
是否还有任何增量? 若无, 则 Stage-1 模型在 S&P 域内对择时毫无贡献 —— 用几行风格代码即可复制。
"""
from __future__ import annotations
import sys, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, PHASES     # noqa: E402
import ensemble_group_backtest as E                        # noqa: E402
import index_domain_backtest as IDB                        # noqa: E402
import multi_universe_backtest as MU                       # noqa: E402
from gild_vs_fmp_backtest import _wide                     # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"


def smooth(sc, k, elig):
    if k <= 1: return sc
    o = pd.DataFrame(sc).rolling(k, min_periods=max(1, k // 3)).mean().to_numpy()
    o[~elig] = np.nan; return o


def csrank(a, elig):
    """逐日截面 rank_pct − 0.5 (只在域内)。"""
    out = np.full_like(a, np.nan)
    for t in range(a.shape[0]):
        m = elig[t] & np.isfinite(a[t])
        n = m.sum()
        if n < 30: continue
        r = pd.Series(a[t][m]).rank(pct=True).to_numpy() - 0.5
        out[t, m] = r
    return out


def main() -> int:
    ev = SP500Evaluator(BASE)
    X = ev.load_expo(BASE)
    kinds = np.array(["alpha" if "_a" in n else "risk" for n in ev.names])
    A = ev.close
    dfA = pd.DataFrame(A, index=ev.dates)
    R = dfA.pct_change(fill_method=None)
    mom126 = dfA.pct_change(126, fill_method=None).to_numpy()
    vol60 = R.rolling(60, min_periods=30).std().to_numpy()
    mc = pd.read_parquet(MU.SC / "panel_marketcap.parquet").reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    size = np.log(np.where(mc > 0, mc, np.nan))
    sp = _wide(IDB.BENCH_MATRIX)["^GSPC"].reindex(ev.dates, method="ffill")
    mser = sp.pct_change()
    cov = R.rolling(252, min_periods=120).cov(mser).to_numpy()
    mvar = mser.rolling(252, min_periods=120).var().to_numpy()[:, None]
    beta = np.divide(cov, mvar, out=np.full_like(cov, np.nan), where=np.isfinite(mvar) & (mvar > 0))
    for v in (mom126, vol60, size, beta):
        v[~ev.elig] = np.nan

    rk = {"vol": csrank(vol60, ev.elig), "beta": csrank(beta, ev.elig),
          "mom": csrank(mom126, ev.elig), "size": csrank(size, ev.elig)}

    cons_a = np.nansum(X[:, :, kinds == "alpha"] > 1.0, axis=2).astype("float64"); cons_a[~ev.elig] = np.nan
    root = HERE.parent / "rounds/r3/results/stage1_serving/us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
    raw, _ = E.load_ensemble_scores(serving_root=root)
    raw.index = pd.DatetimeIndex(pd.to_datetime(raw.index)).normalize()
    raw = raw.reindex(index=ev.dates, columns=ev.symbols).to_numpy(); raw[~ev.elig] = np.nan

    def card(sc, tn=20):
        ex = np.array([ev.run_phase(sc, p, tn)["超额%"] for p in PHASES])
        me = ev.run_phase(sc, "me", tn)
        return {"月末": ex[0], "4相位均": ex[1:].mean(), "最差相位": ex.min(), "正年": me["正年数"],
                "最差年": me["最差年%"], "IR": me["IR"], "换手": me["年换手"], "逐年": me["逐年超额"]}

    CAND = {
        "★候选A 一致性alpha>1 平滑126": smooth(cons_a, 126, ev.elig),
        "★候选B raw 平滑147": smooth(raw, 147, ev.elig),
        "风格 高波动 vol": smooth(rk["vol"], 126, ev.elig),
        "风格 高beta": smooth(rk["beta"], 126, ev.elig),
        "风格 动量 mom126": smooth(rk["mom"], 126, ev.elig),
        "风格 大市值 size": smooth(rk["size"], 126, ev.elig),
        "组合 vol+beta": smooth(rk["vol"] + rk["beta"], 126, ev.elig),
        "组合 vol+beta+size": smooth(rk["vol"] + rk["beta"] + rk["size"], 126, ev.elig),
        "组合 vol+beta+mom+size": smooth(rk["vol"] + rk["beta"] + rk["mom"] + rk["size"], 126, ev.elig),
        "组合 vol+mom": smooth(rk["vol"] + rk["mom"], 126, ev.elig),
        "基线 raw 无平滑": raw,
    }
    print("== 候选 vs 纯风格组合 (S&P域 Top20, 月末+4相位, 千1.5, 对 ^SP500TR) ==")
    print(f"{'策略':<30s}{'月末':>8s}{'4相位均':>9s}{'最差相位':>9s}{'正年':>5s}{'最差年':>8s}{'IR':>7s}{'换手':>7s}")
    res = {}
    for lbl, sc in CAND.items():
        c = card(sc); res[lbl] = c
        print(f"{lbl:<30s}{c['月末']:+8.2f}{c['4相位均']:+9.2f}{c['最差相位']:+9.2f}{c['正年']:>5d}"
              f"{c['最差年']:+8.2f}{c['IR']:+7.2f}{c['换手']:>7.2f}")

    print("\n== 逐年超额 % (月末 Top20) ==")
    yrs = sorted(res["基线 raw 无平滑"]["逐年"].keys())
    print(f"{'策略':<30s}" + "".join(f"{y:>9d}" for y in yrs))
    for lbl, c in res.items():
        print(f"{lbl:<30s}" + "".join(f"{c['逐年'].get(y, float('nan')):>+9.1f}" for y in yrs))

    # 候选 A 对最优风格组合的时序回归 (增量检验)
    print("\n== 候选对风格组合的时序回归 (日超额, 月末Top20) ==")
    bm = ev.bench
    def exret(sc):
        nav = ev.run_phase(sc, "me", 20)["nav"]
        b = bm.reindex(nav.index, method="ffill"); b = b / b.iloc[0]
        return (nav.pct_change() - b.pct_change()).dropna()
    refs = {k: exret(CAND[k]) for k in ("组合 vol+beta", "组合 vol+beta+size", "组合 vol+beta+mom+size")}
    for cl in ("★候选A 一致性alpha>1 平滑126", "★候选B raw 平滑147"):
        y0 = exret(CAND[cl])
        for rl, x0 in refs.items():
            idx = y0.index.intersection(x0.index)
            y, x = y0.reindex(idx).to_numpy(), x0.reindex(idx).to_numpy()
            m = np.isfinite(y) & np.isfinite(x); y, x = y[m], x[m]
            Z = np.column_stack([np.ones(len(x)), x]); b_, *_ = np.linalg.lstsq(Z, y, rcond=None)
            resid = y - Z @ b_
            se = np.sqrt((resid @ resid) / (len(y) - 2) * np.linalg.inv(Z.T @ Z)[0, 0])
            print(f"  {cl:<28s} vs {rl:<22s} alpha {b_[0]*252*100:+7.2f}%/年  t {b_[0]/se:+6.2f}  β {b_[1]:+5.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
