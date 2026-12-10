#!/usr/bin/env python3
"""候选策略的跨 Stage-1 路径复现检验 (S&P 500 域)。

候选③ (头一致性 α>1 + 平滑63) 是在 r3 weekly 上发现的。若它只在这一条路径上成立,
就是该路径特有的过拟合; 若在 r3 daily / r4 weekly / r4 daily 上同样成立, 机制才算稳健。
纯风格对照与 Stage-1 无关, 四路径应几乎一致 —— 用作 sanity check。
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
import index_domain_backtest as IDB                        # noqa: E402
import multi_universe_backtest as MU                       # noqa: E402
from gild_vs_fmp_backtest import _wide                     # noqa: E402

ROOT = HERE.parent / "rounds/r4/stage2_timing"
PATHS = {"r3 weekly": ("r3_weekly", "r3", "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"),
         "r3 daily": ("r3_daily", "r3", "us_abcm_daily_r3_ohlcv_ohlc4_ex_atri"),
         "r4 weekly": ("r4_weekly", "r4", "us_abcm_weekly_r4_ohlcv_ohlc4_liq1m"),
         "r4 daily": ("r4_daily", "r4", "us_abcm_daily_r4_ohlcv_ohlc4_liq1m")}
WINS = {"全期": None, "剔2020": "2021-01-01", "剔20&21": "2022-01-01"}


def main() -> int:
    rows = []
    for plabel, (sub, rnd, variant) in PATHS.items():
        base = ROOT / sub
        if not (base / "meta.json").is_file():
            print(f"[skip] {plabel}: 底座缺失"); continue
        ev = SP500Evaluator(base)
        X = ev.load_expo(base)
        kinds = np.array(["alpha" if "_a" in n else "risk" for n in ev.names])
        # 风格
        A = ev.close; dfA = pd.DataFrame(A, index=ev.dates); R = dfA.pct_change(fill_method=None)
        vol60 = R.rolling(60, min_periods=30).std().to_numpy()
        sp = _wide(IDB.BENCH_MATRIX)["^GSPC"].reindex(ev.dates, method="ffill"); ms = sp.pct_change()
        cov = R.rolling(252, min_periods=120).cov(ms).to_numpy()
        mv = ms.rolling(252, min_periods=120).var().to_numpy()[:, None]
        beta = np.divide(cov, mv, out=np.full_like(cov, np.nan), where=np.isfinite(mv) & (mv > 0))
        mc = pd.read_parquet(MU.SC / "panel_marketcap.parquet").reindex(index=ev.dates, columns=ev.symbols).to_numpy()
        size = np.log(np.where(mc > 0, mc, np.nan))
        for v in (vol60, beta, size): v[~ev.elig] = np.nan
        rk = {k: csrank(v, ev.elig) for k, v in (("vol", vol60), ("beta", beta), ("size", size))}
        # 候选
        srv = HERE.parent / f"rounds/{rnd}/results/stage1_serving/{variant}"
        raw, _ = E.load_ensemble_scores(serving_root=srv)
        raw.index = pd.DatetimeIndex(pd.to_datetime(raw.index)).normalize()
        raw = raw.reindex(index=ev.dates, columns=ev.symbols).to_numpy(); raw[~ev.elig] = np.nan
        cons = np.nansum(X[:, :, kinds == "alpha"] > 1.0, axis=2).astype("float64"); cons[~ev.elig] = np.nan
        C = {"③ 头一致性α>1 平滑63": smooth(cons, 63, ev.elig),
             "④ 头一致性α>1 平滑126": smooth(cons, 126, ev.elig),
             "⑥ raw 平滑147": smooth(raw, 147, ev.elig),
             "① 基线 raw": raw,
             "⑫ 纯风格 (对照)": smooth(rk["vol"] + rk["beta"] + rk["size"], 126, ev.elig)}
        print(f"\n[{plabel}] {ev.T} 日 × {ev.N} 标的 ({ev.dates[0].date()}→{ev.dates[-1].date()})")
        for name, sc in C.items():
            r = {"路径": plabel, "策略": name}
            for wl, st in WINS.items():
                ex = np.array([ev.run_phase(sc, p, 20, start=st)["超额%"] for p in PHASES])
                me = ev.run_phase(sc, "me", 20, start=st)
                r[f"{wl}_月末"] = ex[0]; r[f"{wl}_最差相位"] = ex.min()
                if wl == "全期":
                    r["正年"] = f"{me['正年数']}/{me['总年数']}"; r["最差年%"] = me["最差年%"]
                    r["IR"] = me["IR"]; r["年换手"] = me["年换手"]
            rows.append(r)
            print(f"   {name:<24s} 全期 {r['全期_月末']:+7.2f} (最差相位 {r['全期_最差相位']:+6.2f}) · "
                  f"剔2020 {r['剔2020_月末']:+7.2f} · 剔20&21 {r['剔20&21_月末']:+7.2f} · 最差年 {r['最差年%']:+6.2f}")
        del ev, X
    tab = pd.DataFrame(rows)
    tab.to_parquet(ROOT / "crosspath.parquet")
    print("\n" + "=" * 120)
    print("== 跨路径复现: 全期月末超额 % (行=策略, 列=Stage-1 路径) ==")
    print(tab.pivot(index="策略", columns="路径", values="全期_月末").round(2).to_string())
    print("\n== 剔除 2020 后 ==")
    print(tab.pivot(index="策略", columns="路径", values="剔2020_月末").round(2).to_string())
    print("\n== 最差相位 (全期) ==")
    print(tab.pivot(index="策略", columns="路径", values="全期_最差相位").round(2).to_string())
    print("\n== 最差年 % ==")
    print(tab.pivot(index="策略", columns="路径", values="最差年%").round(2).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
