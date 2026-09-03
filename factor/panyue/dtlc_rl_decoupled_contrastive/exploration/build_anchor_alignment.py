"""Build round-local anchor alignment cards for DTLC factors.

The script only reads standard backtest artifacts under rounds/rN/factors/.
It does not run FactorRunner and does not mutate scores/checkpoints.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[4]
FACTOR_ROOT = ROOT / "factor/panyue/dtlc_rl_decoupled_contrastive"

FACTORS = [
    "BETA_TCN",
    "ALPHA_TRANSFORMER",
    "THETA_RESMLP",
    "DTLC_EQUAL",
    "DTLC_LINEAR",
    "DTLC_RL",
]

ANCHORS = {
    "BETA_TCN": {
        "source": "SPEC.8.2 / report table 2 p12",
        "rank_ic": 0.0969,
        "icir": 3.73,
        "top10_ann": 0.2773,
        "volatility": 0.2719,
        "ir": 1.02,
        "maxdd": -0.4580,
        "turnover": 0.79,
    },
    "ALPHA_TRANSFORMER": {
        "source": "SPEC.8.2 / report table 4 p14",
        "rank_ic": 0.1137,
        "icir": 4.19,
        "top10_ann": 0.3266,
        "volatility": 0.2304,
        "ir": 1.42,
        "maxdd": -0.2759,
        "turnover": 0.83,
    },
    "THETA_RESMLP": {
        "source": "SPEC.8.2 / report table 7 p17",
        "rank_ic": 0.0485,
        "icir": 1.87,
        "top10_ann": 0.2388,
        "volatility": 0.2396,
        "ir": 0.99,
        "maxdd": -0.3741,
        "turnover": 0.41,
    },
    "DTLC_EQUAL": {
        "source": "SPEC.8.2 / report table 8 p18",
        "rank_ic": 0.1202,
        "icir": 4.06,
        "top10_ann": 0.3246,
        "volatility": 0.2529,
        "ir": 1.28,
        "maxdd": -0.4065,
        "turnover": 0.71,
    },
    "DTLC_LINEAR": {
        "source": "SPEC.8.2 / report table 8 p18",
        "rank_ic": 0.1239,
        "icir": 4.25,
        "top10_ann": 0.3295,
        "volatility": 0.2439,
        "ir": 1.35,
        "maxdd": -0.3594,
        "turnover": 0.76,
    },
    "DTLC_RL": {
        "source": "SPEC.8.2 / report table 10 p21",
        "rank_ic": 0.1250,
        "icir": 4.38,
        "top10_ann": 0.3477,
        "volatility": 0.2541,
        "ir": 1.37,
        "maxdd": -0.4065,
        "turnover": 0.71,
    },
}

A1_RL_YEARLY_EXCESS = {
    2019: 0.0629,
    2020: 0.1732,
    2021: 0.4085,
    2022: 0.3104,
    2023: 0.2380,
    2024: 0.0323,
    2025: 0.2364,
}


@dataclass(frozen=True)
class MetricRow:
    name: str
    source: str
    expected: float | None
    actual: float | None
    tolerance: float | None
    status: str
    note: str = ""


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _fmt_pct(value: float | None) -> str:
    if value is None or pd.isna(value):
        return "NA"
    return f"{value * 100:+.2f}%"


def _fmt_num(value: float | None) -> str:
    if value is None or pd.isna(value):
        return "NA"
    return f"{value:.4f}"


def _judge(actual: float | None, expected: float | None, tolerance: float | None) -> str:
    if actual is None or expected is None or tolerance is None or pd.isna(actual):
        return "unmatched"
    diff = actual - expected
    if abs(diff) <= tolerance:
        return "within"
    if diff > 0:
        return "above"
    return "below"


def _status_mark(status: str) -> str:
    return {
        "within": "PASS",
        "above": "ABOVE",
        "below": "BELOW",
        "flag": "FLAG",
        "partial": "PARTIAL",
        "unmatched": "UNMATCHED",
    }.get(status, status.upper())


def _factor_actuals(factor_dir: Path) -> dict:
    summary = pd.read_parquet(factor_dir / "summary.parquet").iloc[0].to_dict()
    long_method = pd.read_parquet(factor_dir / "long_method_summary.parquet")
    group_top = long_method[long_method["long_method"] == "group_top"].iloc[0].to_dict()
    leakage = _read_json(factor_dir / "leakage_audit.json")
    params = _read_json(factor_dir / "params.json")
    barra = pd.read_parquet(factor_dir / "barra_correlation.parquet")
    return {
        "rank_ic": float(summary.get("ic")),
        "icir": float(summary.get("icir")),
        "top10_ann": float(group_top.get("annualized_return")),
        "volatility": float(group_top.get("volatility")),
        "ir": float(group_top.get("sharpe")),
        "maxdd": float(group_top.get("max_drawdown")),
        "turnover": None,
        "leakage_status": leakage.get("status"),
        "rebalance_period": params.get("rebalance_period"),
        "entry_lag": params.get("entry_lag"),
        "benchmark": params.get("benchmark"),
        "barra_columns": list(barra.columns),
        "chart_long_nav": factor_dir / "charts/long_nav.png",
        "chart_groups_nav": factor_dir / "charts/groups_nav.png",
        "chart_cum_ic": factor_dir / "charts/cumulative_ic.png",
    }


def _terminal_rows(factor_code: str, actual: dict) -> list[MetricRow]:
    anchor = ANCHORS[factor_code]
    source = anchor["source"]
    specs = [
        ("RankIC", "rank_ic", 0.02, _fmt_num),
        ("ICIR", "icir", 0.50, _fmt_num),
        ("Top10 annualized return", "top10_ann", 0.08, _fmt_pct),
        ("Annual volatility", "volatility", 0.06, _fmt_pct),
        ("IR / Sharpe", "ir", 0.30, _fmt_num),
        ("Max drawdown", "maxdd", 0.08, _fmt_pct),
        ("Monthly turnover", "turnover", None, _fmt_num),
    ]
    rows = []
    for label, key, tol, _formatter in specs:
        rows.append(
            MetricRow(
                name=label,
                source=source,
                expected=anchor.get(key),
                actual=actual.get(key),
                tolerance=tol,
                status=_judge(actual.get(key), anchor.get(key), tol),
                note="standard artifacts do not expose turnover" if key == "turnover" else "",
            )
        )
    return rows


def _yearly_relative_returns(nav_path: Path) -> dict[int, float]:
    nav = pd.read_parquet(nav_path)
    if "group_top_relative_nav" in nav.columns:
        rel = nav["group_top_relative_nav"].dropna()
    elif "long_relative_nav" in nav.columns:
        rel = nav["long_relative_nav"].dropna()
    else:
        return {}
    rel.index = pd.to_datetime(rel.index)
    out = {}
    for year, seg in rel.groupby(rel.index.year):
        seg = seg.dropna()
        if len(seg) > 1 and seg.iloc[0] != 0:
            out[int(year)] = float(seg.iloc[-1] / seg.iloc[0] - 1.0)
    return out


def _intermediate_rows(round_dir: Path, factor_code: str, all_actuals: dict[str, dict]) -> list[MetricRow]:
    rows: list[MetricRow] = []
    factor_dir = round_dir / "factors" / factor_code
    if factor_code == "DTLC_RL":
        yearly = _yearly_relative_returns(factor_dir / "long_nav.parquet")
        for year, expected in A1_RL_YEARLY_EXCESS.items():
            actual = yearly.get(year)
            rows.append(
                MetricRow(
                    name=f"A1 RL yearly excess {year}",
                    source="SPEC.8.3 / report table 11 p23",
                    expected=expected,
                    actual=actual,
                    tolerance=0.08,
                    status=_judge(actual, expected, 0.08),
                )
            )

    if factor_code in {"BETA_TCN", "ALPHA_TRANSFORMER", "THETA_RESMLP"}:
        rows.append(
            MetricRow(
                name={
                    "BETA_TCN": "A2 Barra correlation",
                    "ALPHA_TRANSFORMER": "A3 Barra/beta correlation",
                    "THETA_RESMLP": "A4 Barra/subspace correlation",
                }[factor_code],
                source="SPEC.8.3 / report figures 13/15/19",
                expected=None,
                actual=None,
                tolerance=None,
                status="unmatched",
                note="barra_correlation.parquet has no columns because params.json barra_fields=[]",
            )
        )

    if factor_code == "DTLC_LINEAR":
        missing = [c for c in ("BETA_TCN", "ALPHA_TRANSFORMER", "THETA_RESMLP") if c not in all_actuals]
        if missing:
            rows.append(
                MetricRow(
                    name="A5 fusion IC gain vs best single subspace",
                    source="SPEC.8.3 / report table 8 p18",
                    expected=0.1239 - 0.1137,
                    actual=None,
                    tolerance=None,
                    status="unmatched",
                    note=f"missing upstream artifacts: {', '.join(missing)}",
                )
            )
            return rows
        max_single = max(all_actuals[c]["rank_ic"] for c in ("BETA_TCN", "ALPHA_TRANSFORMER", "THETA_RESMLP"))
        actual = all_actuals["DTLC_LINEAR"]["rank_ic"] - max_single
        rows.append(
            MetricRow(
                name="A5 fusion IC gain vs best single subspace",
                source="SPEC.8.3 / report table 8 p18",
                expected=0.1239 - 0.1137,
                actual=actual,
                tolerance=0.02,
                status="within" if all_actuals["DTLC_LINEAR"]["rank_ic"] > max_single else "flag",
                note=f"linear_ic={all_actuals['DTLC_LINEAR']['rank_ic']:.4f}, best_single={max_single:.4f}",
            )
        )

    if factor_code == "DTLC_RL":
        if "DTLC_LINEAR" not in all_actuals:
            rows.append(
                MetricRow(
                    name="A6 PPO gain vs Linear",
                    source="SPEC.8.3 / report table 10 p21",
                    expected=0.3477 - 0.3295,
                    actual=None,
                    tolerance=None,
                    status="unmatched",
                    note="missing DTLC_LINEAR artifacts",
                )
            )
            return rows
        actual_ann_gain = all_actuals["DTLC_RL"]["top10_ann"] - all_actuals["DTLC_LINEAR"]["top10_ann"]
        expected_ann_gain = 0.3477 - 0.3295
        status = _judge(actual_ann_gain, expected_ann_gain, 0.02)
        rows.append(
            MetricRow(
                name="A6 PPO annualized return gain vs Linear",
                source="SPEC.8.3 / report table 10 p21",
                expected=expected_ann_gain,
                actual=actual_ann_gain,
                tolerance=0.02,
                status=status,
            )
        )
        ic_gain = all_actuals["DTLC_RL"]["rank_ic"] - all_actuals["DTLC_LINEAR"]["rank_ic"]
        rows.append(
            MetricRow(
                name="A6 PPO IC gain vs Linear",
                source="SPEC.8.3 / report table 10 p21",
                expected=0.1250 - 0.1239,
                actual=ic_gain,
                tolerance=0.01,
                status=_judge(ic_gain, 0.0011, 0.01),
                note="report says PPO mainly improves portfolio return; IC gain is tiny",
            )
        )
    return rows


def _row_to_md(row: MetricRow, percent: bool) -> str:
    fmt = _fmt_pct if percent else _fmt_num
    expected = fmt(row.expected)
    actual = fmt(row.actual)
    diff = "NA"
    if row.expected is not None and row.actual is not None:
        diff = fmt(row.actual - row.expected)
    return (
        f"| {row.name} | {row.source} | {expected} | {actual} | {diff} | "
        f"{_status_mark(row.status)} | {row.note} |"
    )


def _metric_is_percent(row: MetricRow) -> bool:
    return any(token in row.name.lower() for token in ["return", "volatility", "drawdown", "excess", "gain"])


def _write_factor_card(round_dir: Path, factor_code: str, all_actuals: dict[str, dict]) -> tuple[str, int]:
    factor_dir = round_dir / "factors" / factor_code
    actual = all_actuals[factor_code]
    terminal = _terminal_rows(factor_code, actual)
    intermediate = _intermediate_rows(round_dir, factor_code, all_actuals)
    rows = terminal + intermediate
    bad = sum(1 for r in rows if r.status in {"below", "flag", "unmatched"})

    lines = [
        f"# ALIGN_DIFF_{factor_code} — round {round_dir.name}",
        "",
        f"> Source: generated from standard backtest artifacts under `{factor_dir.relative_to(ROOT)}`.",
        f"> Leakage audit: `{actual['leakage_status']}`; entry_lag={actual['entry_lag']}; benchmark={actual['benchmark']}.",
        "",
        "## Terminal Anchors",
        "",
        "| Anchor | Source | Expected | Actual | Diff | Status | Note |",
        "|---|---|---:|---:|---:|---|---|",
    ]
    for row in terminal:
        lines.append(_row_to_md(row, _metric_is_percent(row)))

    lines.extend([
        "",
        "## Intermediate Anchors",
        "",
        "| Anchor | Source | Expected | Actual | Diff | Status | Note |",
        "|---|---|---:|---:|---:|---|---|",
    ])
    if intermediate:
        for row in intermediate:
            lines.append(_row_to_md(row, _metric_is_percent(row)))
    else:
        lines.append("| none | — | NA | NA | NA | UNMATCHED | no SPEC.8.3 factor-specific intermediate anchor |")

    chart_items = [
        ("long_nav", actual["chart_long_nav"]),
        ("groups_nav", actual["chart_groups_nav"]),
        ("cumulative_ic", actual["chart_cum_ic"]),
    ]
    lines.extend(["", "## Chart Artifacts", ""])
    for label, path in chart_items:
        if path.exists():
            lines.append(f"- {label}: `{path.relative_to(ROOT)}`")
        else:
            lines.append(f"- {label}: MISSING `{path.relative_to(ROOT)}`")

    lines.extend([
        "",
        "## Decision",
        "",
        _decision_text(factor_code, rows),
        "",
    ])
    out = round_dir / f"ALIGN_DIFF_{factor_code}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return str(out.relative_to(ROOT)), bad


def _decision_text(factor_code: str, rows: list[MetricRow]) -> str:
    terminal = [r for r in rows if not r.name.startswith("A")]
    below = [r for r in terminal if r.status == "below"]
    unmatched = [r for r in rows if r.status == "unmatched"]
    flags = [r for r in rows if r.status == "flag"]
    if flags:
        return "FLAG: hard contradiction against anchor. Stop standardization and inspect data/spec/calc chain."
    if below:
        names = ", ".join(r.name for r in below[:4])
        return f"BELOW: {factor_code} is below anchor on {names}. Treat as active research gap."
    if unmatched:
        names = ", ".join(r.name for r in unmatched[:4])
        return f"UNMATCHED: result anchors pass, but missing intermediate evidence: {names}."
    return "PASS: available anchors are within tolerance."


def build(round_dir: Path, factor_codes: list[str] | None = None) -> None:
    round_dir = round_dir.resolve()
    factor_root = round_dir / "factors"
    factor_codes = factor_codes or FACTORS
    all_actuals = {}
    required = list(dict.fromkeys([*factor_codes, "BETA_TCN", "ALPHA_TRANSFORMER", "THETA_RESMLP", "DTLC_LINEAR"]))
    for code in required:
        factor_dir = factor_root / code
        if factor_dir.exists() and (factor_dir / "summary.parquet").exists():
            all_actuals[code] = _factor_actuals(factor_dir)

    generated = []
    total_bad = 0
    for code in factor_codes:
        if code not in all_actuals:
            raise FileNotFoundError(f"missing factor artifacts: {factor_root / code}")
        rel, bad = _write_factor_card(round_dir, code, all_actuals)
        generated.append((code, rel, bad))
        total_bad += bad

    summary_lines = [
        f"# Anchor Alignment Summary — round {round_dir.name}",
        "",
        "Generated from standard backtest artifacts. Anchors come from SPEC.8.2/8.3.",
        "",
        "| Factor | RankIC actual | RankIC anchor | Top10 ann actual | Top10 ann anchor | Card | Open items |",
        "|---|---:|---:|---:|---:|---|---:|",
    ]
    for code, rel, bad in generated:
        actual = all_actuals[code]
        anchor = ANCHORS[code]
        summary_lines.append(
            f"| {code} | {_fmt_num(actual['rank_ic'])} | {_fmt_num(anchor['rank_ic'])} | "
            f"{_fmt_pct(actual['top10_ann'])} | {_fmt_pct(anchor['top10_ann'])} | `{rel}` | {bad} |"
        )

    single_codes = [c for c in ("BETA_TCN", "ALPHA_TRANSFORMER", "THETA_RESMLP") if c in all_actuals]
    summary_lines.extend([
        "",
        "## Cross-Factor Anchors",
        "",
        (
            f"- A5 fusion gain: DTLC_LINEAR IC {_fmt_num(all_actuals['DTLC_LINEAR']['rank_ic'])} "
            f"vs best single {_fmt_num(max(all_actuals[c]['rank_ic'] for c in single_codes))}."
            if "DTLC_LINEAR" in all_actuals and single_codes
            else "- A5 fusion gain: UNMATCHED (missing DTLC_LINEAR or single-space artifacts)."
        ),
        (
            f"- A6 PPO annualized gain: DTLC_RL {_fmt_pct(all_actuals['DTLC_RL']['top10_ann'])} "
            f"vs DTLC_LINEAR {_fmt_pct(all_actuals['DTLC_LINEAR']['top10_ann'])}."
            if "DTLC_RL" in all_actuals and "DTLC_LINEAR" in all_actuals
            else "- A6 PPO annualized gain: UNMATCHED (missing DTLC_RL or DTLC_LINEAR artifacts)."
        ),
        (
            f"- A6 PPO IC gain: DTLC_RL {_fmt_num(all_actuals['DTLC_RL']['rank_ic'])} "
            f"vs DTLC_LINEAR {_fmt_num(all_actuals['DTLC_LINEAR']['rank_ic'])}."
            if "DTLC_RL" in all_actuals and "DTLC_LINEAR" in all_actuals
            else "- A6 PPO IC gain: UNMATCHED (missing DTLC_RL or DTLC_LINEAR artifacts)."
        ),
        "",
        "## Next Gate",
        "",
        (
            "Open items remain. Do not standardize; run the next fix/train/infer/backtest cycle and regenerate these cards."
            if total_bad
            else "All available anchors pass. Remaining standard gate should focus on full align and leakage checks."
        ),
        "",
    ])
    (round_dir / "ANCHOR_ALIGNMENT_SUMMARY.md").write_text("\n".join(summary_lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--round-dir",
        type=Path,
        default=FACTOR_ROOT / "rounds/r2",
        help="Round directory containing factors/<FACTOR_CODE>/ standard artifacts.",
    )
    parser.add_argument(
        "--factors",
        default="",
        help="Comma-separated factor codes to generate. Default: all DTLC factors.",
    )
    args = parser.parse_args()
    factor_codes = [item.strip() for item in args.factors.split(",") if item.strip()] or None
    build(args.round_dir, factor_codes=factor_codes)


if __name__ == "__main__":
    main()
