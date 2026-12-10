"""R8 unified summary: ranking + year-by-year excess matrix.

Pure read-only aggregation over rounds/r8/strategies/<code>/:
  - summary.json          → excess_annual_returns / excess_max_drawdown / excess_sharpe
  - statistic_by_year.csv → per-year excess_annual_return (rqalpha-computed)

Outputs:
  - rounds/r8/results/r8_all_summary.json   (ranking + per-year + all_positive flag)
  - console table: ranked by excess annual return, with每年超额 + 全正标记

No re-run, no hardcoded strategy list — fully driven by what exists on disk.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))

ROUND_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r8"
STRAT_DIR = ROUND_DIR / "strategies"
OUT_DIR = ROUND_DIR / "results"

# Wave membership for grouping (mirrors frontend WAVE_DEFS)
WAVE = {
    "w7": ["R8_ZTHRESH_SW", "R8_ZTHRESH_TIGHT_SW", "R8_DUALMOM_SW_K15",
           "R8_DUALMOM_SW_K10", "R8_DUALMOM_SW_K7", "R8_HITRATE_SW_K15",
           "R8_HITRATE_SW_K10", "R8_HITRATE_TIGHT_SW_K10", "R8_ROBUST_SW_K15",
           "R8_ROBUST_SW_K10", "R8_COMP_SW_K7", "R8_MULTIZ_SW_K10", "R8_MULTIZ_SW_K7"],
}


def _wave_of(code: str) -> str:
    for w, codes in WAVE.items():
        if code in codes:
            return w
    return "w1-6"


def _excess_sharpe(sdir: Path) -> float | None:
    """Excess-return Sharpe from nav.csv / benchmark_nav.csv (annualized)."""
    nav_p = sdir / "nav.csv"
    bmk_p = sdir / "benchmark_nav.csv"
    if not (nav_p.exists() and bmk_p.exists()):
        return None
    try:
        nav = pd.read_csv(nav_p, parse_dates=["date"]).set_index("date")["unit_net_value"]
        bmk = pd.read_csv(bmk_p, parse_dates=["date"]).set_index("date")["benchmark_nav"]
        ex = (nav / bmk).reindex(nav.index.union(bmk.index)).dropna()
        r = ex.pct_change().dropna()
        if len(r) < 20 or r.std() < 1e-12:
            return None
        return float(r.mean() / r.std() * (252 ** 0.5))
    except Exception:
        return None


def _monthly_excess_smoothness(sdir: Path):
    """Monthly excess-return smoothness (W9 universal target).

    Returns (max_consec_down_months, n_down_months, total_months) where a
    "down month" = monthly excess NAV declined MoM. New target: ≤1 consecutive
    down month.
    """
    nav_p = sdir / "nav.csv"
    bmk_p = sdir / "benchmark_nav.csv"
    if not (nav_p.exists() and bmk_p.exists()):
        return None
    try:
        nav = pd.read_csv(nav_p, parse_dates=["date"]).set_index("date")["unit_net_value"]
        bmk = pd.read_csv(bmk_p, parse_dates=["date"]).set_index("date")["benchmark_nav"]
        idx = nav.index.intersection(bmk.index)
        ex = (nav.reindex(idx) / bmk.reindex(idx)).dropna()
        me = ex.resample("ME").last().dropna()          # month-end excess NAV
        mret = me.pct_change().dropna()                 # monthly excess return
        down = mret < 0
        max_streak = cur = 0
        for d in down:
            cur = cur + 1 if d else 0
            max_streak = max(max_streak, cur)
        return int(max_streak), int(down.sum()), int(len(mret))
    except Exception:
        return None


def load_one(sdir: Path) -> dict | None:
    code = sdir.name
    stat_all = sdir / "statistic_all.csv"
    byyear = sdir / "statistic_by_year.csv"
    if not stat_all.exists():
        return None
    try:
        sa = pd.read_csv(stat_all)
    except Exception:
        return None
    if sa.empty or "excess_annualized_return" not in sa.columns:
        return None
    row0 = sa.iloc[0]

    def _g(col):
        v = row0.get(col)
        return float(v) if pd.notna(v) else None

    rec = {
        "code": code,
        "wave": _wave_of(code),
        "excess_ann": _g("excess_annualized_return"),
        "excess_mdd": _g("excess_max_drawdown"),
        "excess_sharpe": _excess_sharpe(sdir),
        "ann": _g("annualized_returns"),
        "mdd": _g("max_drawdown"),
        "sharpe": _g("sharpe"),
        "turnover": _g("turnover"),
        "yearly": {},
        "all_positive": None,
        "neg_years": [],
        "max_down_streak": None,
        "n_down_months": None,
        "total_months": None,
    }

    sm = _monthly_excess_smoothness(sdir)
    if sm is not None:
        rec["max_down_streak"], rec["n_down_months"], rec["total_months"] = sm

    if byyear.exists():
        df = pd.read_csv(byyear)
        for _, row in df.iterrows():
            y = int(row["date"])
            rec["yearly"][y] = round(float(row["excess_annual_return"]), 4)
        # "每年都有超额": exclude partial current year 2026 from hard gate
        full_years = {y: e for y, e in rec["yearly"].items() if y < 2026}
        rec["all_positive"] = all(e > 0 for e in full_years.values()) if full_years else None
        rec["neg_years"] = sorted(y for y, e in rec["yearly"].items() if e <= 0)

    return rec


def main():
    sdirs = sorted(d for d in STRAT_DIR.iterdir() if d.is_dir())
    recs = [r for r in (load_one(d) for d in sdirs) if r is not None]
    recs = [r for r in recs if r["excess_ann"] is not None]
    recs.sort(key=lambda r: -r["excess_ann"])

    years = sorted({y for r in recs for y in r["yearly"].keys()})

    # ── Ranking table ──
    print("=" * 96)
    print(f"R8 RANKING — {len(recs)} strategies (sorted by excess annual return)")
    print("=" * 96)
    print(f"{'#':>3} {'Strategy':<26} {'Wave':<6} {'ExAnn%':>8} {'ExMDD%':>8} "
          f"{'ExShrp':>7} {'每年正':>6} {'连跌月':>6}")
    print("-" * 100)
    for i, r in enumerate(recs, 1):
        ann = r["excess_ann"] * 100
        mdd = (r["excess_mdd"] or 0) * 100
        shrp = r["excess_sharpe"] or 0
        flag = "✓" if r["all_positive"] else ("✗" if r["all_positive"] is False else "?")
        streak = r["max_down_streak"]
        sm = "?" if streak is None else (f"{streak}✓" if streak <= 1 else str(streak))
        print(f"{i:>3} {r['code']:<26} {r['wave']:<6} {ann:>8.2f} {-abs(mdd):>8.2f} "
              f"{shrp:>7.2f} {flag:>6} {sm:>6}")

    # ── Year-by-year excess matrix ──
    print()
    print("=" * 96)
    print("YEAR-BY-YEAR EXCESS RETURN (%)  — ✓ = 每年都有超额 (2026 部分年不计入硬门)")
    print("=" * 96)
    hdr = f"{'Strategy':<26}" + "".join(f"{y:>7}" for y in years) + "  全正?"
    print(hdr)
    print("-" * len(hdr))
    for r in recs:
        row = f"{r['code']:<26}"
        for y in years:
            if y in r["yearly"]:
                ex = r["yearly"][y] * 100
                mark = "!" if ex <= 0 else " "
                row += f"{ex:>6.1f}{mark}"
            else:
                row += "    N/A"
        row += f"  {'✓' if r['all_positive'] else '✗'}"
        print(row)

    # ── All-positive shortlist ──
    allpos = [r for r in recs if r["all_positive"]]
    print()
    print("=" * 96)
    print(f"★ 每年都有超额 (2015-2025 全正) 的策略: {len(allpos)} 个")
    print("=" * 96)
    for r in allpos:
        print(f"  {r['code']:<26} ExAnn={r['excess_ann']*100:>6.2f}%  "
              f"ExMDD={-abs((r['excess_mdd'] or 0)*100):>6.2f}%  ExShrp={r['excess_sharpe']:>5.2f}")

    # ── W9 new universal target: monthly excess smoothness (≤1 consec down month) ──
    smooth = [r for r in recs if r["max_down_streak"] is not None and r["max_down_streak"] <= 1]
    smooth.sort(key=lambda r: -r["excess_ann"])
    print()
    print("=" * 96)
    print(f"★ W9 通用目标: 超额月环比连续下跌≤1个月 的策略: {len(smooth)} 个")
    print("=" * 96)
    for r in smooth:
        print(f"  {r['code']:<26} ExAnn={r['excess_ann']*100:>6.2f}%  "
              f"ExMDD={-abs((r['excess_mdd'] or 0)*100):>6.2f}%  连跌={r['max_down_streak']}月  "
              f"下跌月={r['n_down_months']}/{r['total_months']}  每年正={'✓' if r['all_positive'] else '✗'}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / "r8_all_summary.json"
    with open(out_path, "w") as f:
        json.dump({"strategies": recs, "years": years,
                   "all_positive_codes": [r["code"] for r in allpos],
                   "smooth_codes": [r["code"] for r in smooth]},
                  f, indent=2, ensure_ascii=False)
    print(f"\nSaved: {out_path}  ({len(recs)} strategies)")


if __name__ == "__main__":
    main()
