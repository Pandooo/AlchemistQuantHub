#!/usr/bin/env python3
"""子样本稳健性: 全期 vs 剔除 2020 (COVID 崩盘+反弹) vs 2022 熊市 vs 2023-2026。

候选逐年拆解显示 2020 单年超额 +89~109%, 极可能主导全期年化。若剔除 2020 后超额塌掉,
则「稳定跑赢」不成立 —— 只是在一次极端行情里赢了一次。
"""
from __future__ import annotations
import sys, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, PHASES     # noqa: E402
from stage2_timing_styleref import smooth, csrank          # noqa: E402
import ensemble_group_backtest as E                        # noqa: E402
import index_domain_backtest as IDB                        # noqa: E402
import multi_universe_backtest as MU                       # noqa: E402
from gild_vs_fmp_backtest import _wide                     # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"
WINDOWS = {"全期 2020-2026": (None, None), "剔2020 (2021-)": ("2021-01-01", None),
           "剔20&21 (2022-)": ("2022-01-01", None), "近三年 (2024-)": ("2024-01-01", None),
           "仅2020": (None, "2020-12-31")}


def main() -> int:
    ev = SP500Evaluator(BASE)
    X = ev.load_expo(BASE)
    kinds = np.array(["alpha" if "_a" in n else "risk" for n in ev.names])
    A = ev.close; dfA = pd.DataFrame(A, index=ev.dates); R = dfA.pct_change(fill_method=None)
    vol60 = R.rolling(60, min_periods=30).std().to_numpy()
    sp = _wide(IDB.BENCH_MATRIX)["^GSPC"].reindex(ev.dates, method="ffill"); mser = sp.pct_change()
    cov = R.rolling(252, min_periods=120).cov(mser).to_numpy()
    mvar = mser.rolling(252, min_periods=120).var().to_numpy()[:, None]
    beta = np.divide(cov, mvar, out=np.full_like(cov, np.nan), where=np.isfinite(mvar) & (mvar > 0))
    mc = pd.read_parquet(MU.SC / "panel_marketcap.parquet").reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    size = np.log(np.where(mc > 0, mc, np.nan))
    for v in (vol60, beta, size): v[~ev.elig] = np.nan
    rk = {k: csrank(v, ev.elig) for k, v in (("vol", vol60), ("beta", beta), ("size", size))}

    cons_a = np.nansum(X[:, :, kinds == "alpha"] > 1.0, axis=2).astype("float64"); cons_a[~ev.elig] = np.nan
    root = HERE.parent / "rounds/r3/results/stage1_serving/us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
    raw, _ = E.load_ensemble_scores(serving_root=root)
    raw.index = pd.DatetimeIndex(pd.to_datetime(raw.index)).normalize()
    raw = raw.reindex(index=ev.dates, columns=ev.symbols).to_numpy(); raw[~ev.elig] = np.nan

    CAND = {"★A 一致性alpha>1 平滑126": smooth(cons_a, 126, ev.elig),
            "★B raw 平滑147": smooth(raw, 147, ev.elig),
            "风格 vol+beta+size": smooth(rk["vol"] + rk["beta"] + rk["size"], 126, ev.elig),
            "风格 高波动": smooth(rk["vol"], 126, ev.elig),
            "基线 raw 无平滑": raw}

    print("== 子样本稳健性 (S&P域 Top20 月末, 千1.5, 对 ^SP500TR) — 每格: 超额% (正年/总年) ==")
    print(f"{'策略':<26s}" + "".join(f"{w:>22s}" for w in WINDOWS))
    for lbl, sc in CAND.items():
        cells = []
        for w, (st, en) in WINDOWS.items():
            r = ev.run_phase(sc, "me", 20, start=st, end=en)
            cells.append(f"{r['超额%']:+8.2f} ({r['正年数']}/{r['总年数']})")
        print(f"{lbl:<26s}" + "".join(f"{c:>22s}" for c in cells))

    print("\n== 剔除 2020 后的 5 相位检验 (2021-01-01 起, Top20) ==")
    print(f"{'策略':<26s}{'月末':>9s}{'4相位均':>10s}{'最差相位':>10s}{'相位全正':>9s}{'正年':>6s}{'最差年':>9s}{'IR':>7s}")
    for lbl, sc in CAND.items():
        ex = np.array([ev.run_phase(sc, p, 20, start="2021-01-01")["超额%"] for p in PHASES])
        me = ev.run_phase(sc, "me", 20, start="2021-01-01")
        print(f"{lbl:<26s}{ex[0]:+9.2f}{ex[1:].mean():+10.2f}{ex.min():+10.2f}"
              f"{('全正✓' if (ex>0).all() else '有负✗'):>9s}{me['正年数']:>4d}/{me['总年数']:<2d}{me['最差年%']:+9.2f}{me['IR']:+7.2f}")

    print("\n== 剔除 2020 后 候选 vs 风格组合 的时序回归 ==")
    bm = ev.bench
    def exret(sc):
        nav = ev.run_phase(sc, "me", 20, start="2021-01-01")["nav"]
        b = bm.reindex(nav.index, method="ffill"); b = b / b.iloc[0]
        return (nav.pct_change() - b.pct_change()).dropna()
    ref = exret(CAND["风格 vol+beta+size"])
    for cl in ("★A 一致性alpha>1 平滑126", "★B raw 平滑147"):
        y0 = exret(CAND[cl]); idx = y0.index.intersection(ref.index)
        y, x = y0.reindex(idx).to_numpy(), ref.reindex(idx).to_numpy()
        m = np.isfinite(y) & np.isfinite(x); y, x = y[m], x[m]
        Z = np.column_stack([np.ones(len(x)), x]); b_, *_ = np.linalg.lstsq(Z, y, rcond=None)
        resid = y - Z @ b_
        se = np.sqrt((resid @ resid) / (len(y) - 2) * np.linalg.inv(Z.T @ Z)[0, 0])
        print(f"  {cl:<26s} alpha {b_[0]*252*100:+7.2f}%/年  t {b_[0]/se:+6.2f}  β {b_[1]:+5.2f}  N {len(y)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
