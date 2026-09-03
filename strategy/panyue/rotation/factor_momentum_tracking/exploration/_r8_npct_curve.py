"""W10-1: n% impact curve for weekly fine-tuning.

Reads the COMP_SW_K10_EWM2_BM base (n=0) + BM_W{3,5,10,15,20,30} variants and
extracts the n% → (excess annual, excess MDD, excess sharpe, turnover, max
consecutive down-month) curve. All at T+1 close + 千1.5 fee.

Output: rounds/r8/results/r8_npct_curve.json + console table.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROUND_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r8"
STRAT_DIR = ROUND_DIR / "strategies"
OUT = ROUND_DIR / "results" / "r8_npct_curve.json"

# n% → strategy code (base = n=0)
SERIES = [
    (0, "R8_COMP_SW_K10_EWM2_BM"),
    (3, "R8_COMP_SW_K10_EWM2_BM_W3"),
    (5, "R8_COMP_SW_K10_EWM2_BM_W5"),
    (10, "R8_COMP_SW_K10_EWM2_BM_W10"),
    (15, "R8_COMP_SW_K10_EWM2_BM_W15"),
    (20, "R8_COMP_SW_K10_EWM2_BM_W20"),
    (30, "R8_COMP_SW_K10_EWM2_BM_W30"),
    (40, "R8_COMP_SW_K10_EWM2_BM_W40"),
    (50, "R8_COMP_SW_K10_EWM2_BM_W50"),
]


def _metrics(code: str) -> dict | None:
    sd = STRAT_DIR / code
    sa = sd / "statistic_all.csv"
    by = sd / "statistic_by_year.csv"
    nav_p, bmk_p = sd / "nav.csv", sd / "benchmark_nav.csv"
    if not sa.exists() or not pd.read_csv(sa).shape[0]:
        return None
    s = pd.read_csv(sa).iloc[0]
    rec = {
        "ann": round(float(s["excess_annualized_return"]) * 100, 2),
        "mdd": round(float(s["excess_max_drawdown"]) * 100, 2),
        "turnover": round(float(s["turnover"]), 1),
    }
    # excess sharpe + max down-streak from nav
    if nav_p.exists() and bmk_p.exists():
        nav = pd.read_csv(nav_p, parse_dates=["date"]).set_index("date")["unit_net_value"]
        bmk = pd.read_csv(bmk_p, parse_dates=["date"]).set_index("date")["benchmark_nav"]
        idx = nav.index.intersection(bmk.index)
        ex = (nav.reindex(idx) / bmk.reindex(idx)).dropna()
        r = ex.pct_change().dropna()
        rec["sharpe"] = round(float(r.mean() / r.std() * (252 ** 0.5)), 2) if r.std() > 1e-12 else None
        mret = ex.resample("ME").last().dropna().pct_change().dropna()
        ms = cur = 0
        for d in (mret < 0):
            cur = cur + 1 if d else 0
            ms = max(ms, cur)
        rec["down_streak"] = int(ms)
    if by.exists():
        d = pd.read_csv(by)
        neg = [int(x.date) for _, x in d.iterrows() if x.date < 2026 and x.excess_annual_return <= 0]
        rec["all_positive"] = not neg
        rec["neg_years"] = neg
    return rec


def main():
    rows = []
    print("=" * 84)
    print("W10-1 n% 影响曲线 — COMP_SW_K10_EWM2_BM 基座 (T+1 close, 千1.5)")
    print("=" * 84)
    print(f"{'n%':>4} {'超额年化%':>9} {'超额回撤%':>9} {'夏普':>6} {'换手':>7} {'连跌月':>6} {'每年正':>6}")
    print("-" * 84)
    for npct, code in SERIES:
        m = _metrics(code)
        if m is None:
            print(f"{npct:>4} {'(未完成)':>9}")
            continue
        rows.append({"n_pct": npct, "code": code, **m})
        ap = "✓" if m.get("all_positive") else "✗"
        print(f"{npct:>4} {m['ann']:>9.2f} {m['mdd']:>9.2f} {m.get('sharpe', 0):>6.2f} "
              f"{m['turnover']:>7.1f} {m.get('down_streak', 0):>5}月 {ap:>6}")

    if rows:
        base = next((r for r in rows if r["n_pct"] == 0), None)
        if base:
            print(f"\n基座(n=0): 超额年化 {base['ann']}% · 换手 {base['turnover']}")
            print("增益(相对基座):")
            for r in rows:
                if r["n_pct"] > 0:
                    print(f"  n={r['n_pct']}%: 超额年化 {r['ann'] - base['ann']:+.2f}pp · "
                          f"换手 {r['turnover'] - base['turnover']:+.1f} · 夏普 {r.get('sharpe',0) - base.get('sharpe',0):+.2f}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w") as f:
        json.dump({"series": rows}, f, indent=2, ensure_ascii=False)
    print(f"\nSaved: {OUT}")


if __name__ == "__main__":
    main()
