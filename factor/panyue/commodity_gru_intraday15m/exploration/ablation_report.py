from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

import config as CFG


TARGET_PORTFOLIO_DEFAULT = "top3_bottom3_long_short"


def _load_summary(round_name: str, portfolio: str) -> dict | None:
    factors_dir = CFG.round_dir(round_name) / "factors"
    if not factors_dir.exists():
        return None
    for summary_path in sorted(factors_dir.glob("*/summary.parquet")):
        summary = pd.read_parquet(summary_path)
        if "portfolio" not in summary.columns:
            summary = summary.reset_index()
        hit = summary[summary["portfolio"].astype(str).eq(portfolio)]
        if hit.empty:
            continue
        row = hit.iloc[0].to_dict()
        row["round"] = round_name
        row["factor_dir"] = str(summary_path.parent)
        row["portfolio"] = portfolio
        return row
    return None


def _safe_float(value: object) -> float | None:
    try:
        out = float(value)
    except Exception:
        return None
    return out if pd.notna(out) else None


def build_report(rounds: list[str], *, portfolio: str, max_dd: float, min_ann: float) -> pd.DataFrame:
    rows: list[dict] = []
    for round_name in rounds:
        row = _load_summary(round_name, portfolio)
        if row is None:
            rows.append(
                {
                    "round": round_name,
                    "portfolio": portfolio,
                    "status": "missing",
                    "annualized_return": None,
                    "max_drawdown": None,
                    "abs_max_drawdown": None,
                    "sharpe": None,
                    "calmar": None,
                    "cumulative_return": None,
                    "hit_target": False,
                    "factor_dir": None,
                }
            )
            continue
        ann = _safe_float(row.get("annualized_return"))
        dd = _safe_float(row.get("max_drawdown"))
        hit = ann is not None and dd is not None and ann > min_ann and abs(dd) < max_dd
        rows.append(
            {
                "round": round_name,
                "portfolio": portfolio,
                "status": "ready",
                "annualized_return": ann,
                "max_drawdown": dd,
                "abs_max_drawdown": abs(dd) if dd is not None else None,
                "sharpe": _safe_float(row.get("sharpe")),
                "calmar": _safe_float(row.get("calmar")),
                "cumulative_return": _safe_float(row.get("cumulative_return")),
                "hit_target": bool(hit),
                "factor_dir": row.get("factor_dir"),
            }
        )
    report = pd.DataFrame(rows)
    if "hit_target" in report.columns:
        report = report.sort_values(
            ["hit_target", "annualized_return", "abs_max_drawdown"],
            ascending=[False, False, True],
            na_position="last",
        )
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Summarize commodity GRU top/bottom3 ablation results.")
    parser.add_argument("--rounds", required=True, help="Comma-separated round names.")
    parser.add_argument("--portfolio", default=TARGET_PORTFOLIO_DEFAULT)
    parser.add_argument("--max-dd", type=float, default=0.10)
    parser.add_argument("--min-ann", type=float, default=0.30)
    parser.add_argument("--output", default="")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    rounds = [item.strip() for item in str(args.rounds).split(",") if item.strip()]
    report = build_report(rounds, portfolio=args.portfolio, max_dd=float(args.max_dd), min_ann=float(args.min_ann))
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.suffix.lower() == ".json":
            out.write_text(json.dumps(report.to_dict(orient="records"), ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            report.to_csv(out, index=False)
    print(report.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
