"""R9 汇总: 受限 AI 因子池探索冠军甄别 + 3 档目标 + base 平滑性门。

只读聚合 rounds/r9/strategies/<code>/:
  - statistic_all.csv → excess_annualized_return / excess_max_drawdown / annualized_returns / max_drawdown / sharpe / turnover
  - nav.csv + benchmark_nav.csv → 超额 Sharpe + 月度环比连续相对回撤 streak (base 目标)
  - statistic_by_year.csv → 逐年超额

r9 目标 (SPEC §9.0):
  base : 月度环比连续相对回撤数 ≤ 2 (超额 NAV 月环比最长连续下跌 ≤ 2 月)
  挑战 : 相对年化 ≥30% & 相对回撤 ≥-15%
  推荐 : 相对年化 ≥20% & 相对回撤 ≥-10%
  稳健 : 相对年化 ≥15% & 相对回撤 ≥-5%

输出: rounds/r9/results/r9_summary.json + 控制台排名表 (按相对年化排序, 标注档位/streak)。
无重跑, 全由磁盘驱动。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

ROUND_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r9"
STRAT_DIR = ROUND_DIR / "strategies"
OUT_DIR = ROUND_DIR / "results"

# 三档门 (相对年化下限, 相对回撤下限即 -X)
TIERS = [
    ("挑战", 0.30, -0.15),
    ("推荐", 0.20, -0.10),
    ("稳健", 0.15, -0.05),
]
BASE_STREAK_MAX = 2


def _excess_sharpe(sdir: Path) -> float | None:
    nav_p, bmk_p = sdir / "nav.csv", sdir / "benchmark_nav.csv"
    if not (nav_p.exists() and bmk_p.exists()):
        return None
    try:
        nav = pd.read_csv(nav_p, parse_dates=["date"]).set_index("date")["unit_net_value"]
        bmk = pd.read_csv(bmk_p, parse_dates=["date"]).set_index("date")["benchmark_nav"]
        idx = nav.index.intersection(bmk.index)
        ex = (nav.reindex(idx) / bmk.reindex(idx)).dropna()
        r = ex.pct_change().dropna()
        if len(r) < 20 or r.std() < 1e-12:
            return None
        return float(r.mean() / r.std() * (252 ** 0.5))
    except Exception:
        return None


def _monthly_excess_smoothness(sdir: Path):
    """(max_consec_down_months, n_down_months, total_months) of monthly excess NAV."""
    nav_p, bmk_p = sdir / "nav.csv", sdir / "benchmark_nav.csv"
    if not (nav_p.exists() and bmk_p.exists()):
        return None
    try:
        nav = pd.read_csv(nav_p, parse_dates=["date"]).set_index("date")["unit_net_value"]
        bmk = pd.read_csv(bmk_p, parse_dates=["date"]).set_index("date")["benchmark_nav"]
        idx = nav.index.intersection(bmk.index)
        ex = (nav.reindex(idx) / bmk.reindex(idx)).dropna()
        me = ex.resample("ME").last().dropna()
        mret = me.pct_change().dropna()
        down = mret < 0
        max_streak = cur = 0
        for d in down:
            cur = cur + 1 if d else 0
            max_streak = max(max_streak, cur)
        return int(max_streak), int(down.sum()), int(len(mret))
    except Exception:
        return None


def _tier_of(ex_ann: float | None, ex_mdd: float | None) -> str:
    if ex_ann is None or ex_mdd is None:
        return "none"
    for name, ann_min, mdd_min in TIERS:
        if ex_ann >= ann_min and ex_mdd >= mdd_min:
            return name
    return "none"


def load_one(sdir: Path) -> dict | None:
    code = sdir.name
    stat_all = sdir / "statistic_all.csv"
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

    byyear = sdir / "statistic_by_year.csv"
    if byyear.exists():
        df = pd.read_csv(byyear)
        for _, row in df.iterrows():
            y = int(row["date"])
            rec["yearly"][y] = round(float(row["excess_annual_return"]), 4)
        full = {y: e for y, e in rec["yearly"].items() if y < 2026}
        rec["all_positive"] = all(e > 0 for e in full.values()) if full else None
        rec["neg_years"] = sorted(y for y, e in rec["yearly"].items() if e <= 0)

    rec["tier"] = _tier_of(rec["excess_ann"], rec["excess_mdd"])
    streak = rec["max_down_streak"]
    rec["base_pass"] = (streak is not None and streak <= BASE_STREAK_MAX)
    return rec


def main():
    if not STRAT_DIR.exists():
        print(f"无 {STRAT_DIR}: 先跑回测", file=sys.stderr)
        return 1
    sdirs = sorted(d for d in STRAT_DIR.iterdir() if d.is_dir() and d.name.startswith("R9_"))
    recs = [r for r in (load_one(d) for d in sdirs) if r is not None]
    recs = [r for r in recs if r["excess_ann"] is not None]
    recs.sort(key=lambda r: -r["excess_ann"])
    years = sorted({y for r in recs for y in r["yearly"].keys()})

    print("=" * 110)
    print(f"R9 RANKING — {len(recs)} strategies (受限 AI 因子池, 按相对年化排序)")
    print("=" * 110)
    print(f"{'#':>3} {'Strategy':<32} {'相对年化':>8} {'相对回撤':>8} {'相对Shrp':>8} "
          f"{'年化':>7} {'回撤':>7} {'换手':>7} {'连跌月':>6} {'档位':>5} {'base':>5}")
    print("-" * 110)
    for i, r in enumerate(recs, 1):
        ea = (r["excess_ann"] or 0) * 100
        em = (r["excess_mdd"] or 0) * 100
        es = r["excess_sharpe"] or 0
        an = (r["ann"] or 0) * 100
        md = (r["mdd"] or 0) * 100
        to = r["turnover"] or 0
        stk = r["max_down_streak"]
        stk_s = "?" if stk is None else (f"{stk}{'✓' if stk <= BASE_STREAK_MAX else '✗'}")
        base_s = "✓" if r["base_pass"] else "✗"
        print(f"{i:>3} {r['code']:<32} {ea:>7.2f}% {-abs(em):>7.2f}% {es:>8.2f} "
              f"{an:>6.1f}% {-abs(md):>6.1f}% {to:>7.1f} {stk_s:>6} {r['tier']:>5} {base_s:>5}")

    # 达标清单 (tier != none AND base_pass)
    qualified = [r for r in recs if r["tier"] != "none" and r["base_pass"]]
    print()
    print("=" * 110)
    print(f"★ 同时满足 [档位达标 + base 月环比连续相对回撤≤2]: {len(qualified)} 个")
    print("=" * 110)
    for r in qualified:
        print(f"  [{r['tier']}] {r['code']:<34} 相对年化={r['excess_ann']*100:>6.2f}%  "
              f"相对回撤={-abs((r['excess_mdd'] or 0)*100):>6.2f}%  连跌={r['max_down_streak']}月  "
              f"相对Shrp={r['excess_sharpe']:>5.2f}")

    # 各档冠军 (该档内相对年化最高且 base_pass)
    print()
    print("各档冠军候选 (档内相对年化最高 + base 通过):")
    for tname, _, _ in TIERS:
        cands = [r for r in recs if r["tier"] == tname and r["base_pass"]]
        # 高档也满足低档要求, 这里按精确档归类已是互斥, 取该档最高
        if cands:
            best = max(cands, key=lambda r: r["excess_ann"])
            print(f"  {tname}: {best['code']} (相对年化 {best['excess_ann']*100:.2f}%, "
                  f"相对回撤 {-abs((best['excess_mdd'] or 0)*100):.2f}%, 连跌 {best['max_down_streak']}月)")
        else:
            print(f"  {tname}: 暂无达标")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / "r9_summary.json"
    with open(out_path, "w") as f:
        json.dump({"strategies": recs, "years": years,
                   "tiers": {t[0]: {"ann_min": t[1], "mdd_min": t[2]} for t in TIERS},
                   "base_streak_max": BASE_STREAK_MAX,
                   "qualified_codes": [r["code"] for r in qualified]},
                  f, indent=2, ensure_ascii=False)
    print(f"\nSaved: {out_path}  ({len(recs)} strategies)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
