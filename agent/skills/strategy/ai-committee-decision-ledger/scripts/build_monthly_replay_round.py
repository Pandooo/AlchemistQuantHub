#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd

from _committee_report import build_committee_report
from _feature_pack_builder import build_feature_pack
from _portfolio_builder import (
    PortfolioBuildConfig,
    _load_frame,
    enrich_committee_report_with_target_weights,
)
from _ledger_schema import (
    append_ledger_record,
    build_ledger_record,
    hash_json,
    validate_feature_pack,
)


def _read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: str | Path, data: Any) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _parse_factor_score_args(values: list[str]) -> dict[str, pd.DataFrame]:
    result: dict[str, pd.DataFrame] = {}
    for item in values:
        if "=" not in item:
            raise ValueError("--factor-score must be CODE=PATH")
        code, raw_path = item.split("=", 1)
        result[code] = _load_frame(raw_path)
    return result


def _month_end_schedule(close_matrix: str, metadata_md: str, start_date: str, end_date: str) -> list[tuple[str, str]]:
    Path(metadata_md).read_text(encoding="utf-8")
    from quant_core.data.adapter import MatrixAdapter

    start = (pd.Timestamp(start_date) - pd.Timedelta(days=14)).date().isoformat()
    close = MatrixAdapter(auto_update=False).load_panel(close_matrix, start=start, end=end_date)
    calendar = pd.DatetimeIndex(close.index).sort_values()
    in_range = calendar[(calendar >= pd.Timestamp(start_date)) & (calendar <= pd.Timestamp(end_date))]
    schedule: list[tuple[str, str]] = []
    for _, dates in pd.Series(in_range, index=in_range).groupby(in_range.to_period("M")):
        rebalance = pd.Timestamp(dates.iloc[-1])
        prior = calendar[calendar < rebalance]
        if len(prior) == 0:
            continue
        asof = pd.Timestamp(prior[-1])
        schedule.append((asof.date().isoformat(), rebalance.date().isoformat()))
    return schedule


def _input_sources(asof_date: str, factor_codes: list[str], universe_matrix: str, universe_md: str) -> list[dict[str, Any]]:
    sources = [
        {
            "source_type": "matrix",
            "name": universe_matrix,
            "max_observed_date": asof_date,
            "metadata_md": universe_md,
        }
    ]
    sources.extend(
        {
            "source_type": "factor_cache",
            "name": code,
            "max_observed_date": asof_date,
        }
        for code in factor_codes
    )
    return sources


def _rehash_feature_pack(pack: dict[str, Any]) -> dict[str, Any]:
    pack = dict(pack)
    pack.pop("feature_pack_hash", None)
    issues = validate_feature_pack(pack)
    if issues:
        raise ValueError("; ".join(issues))
    pack["feature_pack_hash"] = hash_json(pack)
    return pack


def _load_optional_json(path: str | None, default: Any) -> Any:
    if not path:
        return default
    return _read_json(path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build monthly AI committee replay round")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--strategy-boundary-json", required=True)
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--factor-score", action="append", required=True, help="FACTOR_CODE=score.parquet")
    parser.add_argument("--universe-matrix", required=True)
    parser.add_argument("--universe-metadata-md", required=True)
    parser.add_argument("--close-matrix", required=True)
    parser.add_argument("--close-metadata-md", required=True)
    parser.add_argument("--portfolio-mode", default="index_enhancement", choices=["index_enhancement", "active_long_only"])
    parser.add_argument("--market-cap-matrix", default=None)
    parser.add_argument("--market-cap-metadata-md", default=None)
    parser.add_argument("--market-state-json", default=None)
    parser.add_argument("--style-state-json", default=None)
    parser.add_argument("--provider", default="offline")
    parser.add_argument("--model", default="deterministic-fallback")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--covariance-lookback-days", type=int, default=120)
    parser.add_argument("--max-active-weight", type=float, default=0.01)
    parser.add_argument("--max-holdings", type=int, default=100)
    parser.add_argument("--max-weight", type=float, default=0.05)
    parser.add_argument("--active-l2-reg", type=float, default=1e-3)
    parser.add_argument("--te-lambda", type=float, default=25.0)
    parser.add_argument("--solver", default="CLARABEL")
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    feature_dir = round_dir / "feature_packs"
    report_dir = round_dir / "committee_reports"
    ledger_dir = round_dir / "decision_ledger"
    results_dir = round_dir / "results"
    for path in (feature_dir, report_dir, ledger_dir, results_dir):
        path.mkdir(parents=True, exist_ok=True)

    boundary = _read_json(args.strategy_boundary_json)
    market_state = _load_optional_json(args.market_state_json, {})
    style_state = _load_optional_json(args.style_state_json, {})
    factor_scores = _parse_factor_score_args(args.factor_score)
    factor_codes = sorted(factor_scores)
    schedule = _month_end_schedule(args.close_matrix, args.close_metadata_md, args.start_date, args.end_date)

    artifacts = []
    for asof_date, rebalance_date in schedule:
        from _portfolio_builder import load_universe_symbols

        universe = load_universe_symbols(
            universe_matrix=args.universe_matrix,
            metadata_md=args.universe_metadata_md,
            asof_date=asof_date,
        )
        pack = build_feature_pack(
            asof_date=asof_date,
            rebalance_date=rebalance_date,
            factor_scores=factor_scores,
            universe_symbols=universe,
            strategy_boundary=boundary,
            input_sources=_input_sources(asof_date, factor_codes, args.universe_matrix, args.universe_metadata_md),
            market_state={**market_state, "asof_date": asof_date},
            style_state={**style_state, "asof_date": asof_date},
        )
        pack = _rehash_feature_pack(pack)
        feature_path = feature_dir / f"{rebalance_date}.json"
        _write_json(feature_path, pack)

        report = build_committee_report(
            feature_pack=pack,
            provider=args.provider,
            model=args.model,
            rounds_requested=args.rounds,
        )
        report["created_at"] = f"{rebalance_date}T00:00:00+00:00"
        report = enrich_committee_report_with_target_weights(
            feature_pack=pack,
            committee_report=report,
            factor_scores=factor_scores,
            config=PortfolioBuildConfig(
                asof_date=asof_date,
                universe_matrix=args.universe_matrix,
                universe_metadata_md=args.universe_metadata_md,
                close_matrix=args.close_matrix,
                close_metadata_md=args.close_metadata_md,
                portfolio_mode=args.portfolio_mode,
                market_cap_matrix=args.market_cap_matrix,
                market_cap_metadata_md=args.market_cap_metadata_md,
                covariance_lookback_days=args.covariance_lookback_days,
                max_active_weight=args.max_active_weight,
                max_holdings=args.max_holdings,
                max_weight=args.max_weight,
                active_l2_reg=args.active_l2_reg,
                te_lambda=args.te_lambda,
                solver=args.solver,
            ),
        )
        report_path = report_dir / f"{rebalance_date}.json"
        _write_json(report_path, report)
        ledger_record = build_ledger_record(pack, report)
        ledger_path = append_ledger_record(ledger_record, ledger_dir)
        artifacts.append(
            {
                "asof_date": asof_date,
                "rebalance_date": rebalance_date,
                "feature_pack": str(feature_path),
                "committee_report": str(report_path),
                "ledger": str(ledger_path),
                "optimizer_status": report["manager_decision"]["portfolio_build"]["optimizer_status"],
                "n_target_weights": len(report["manager_decision"]["target_weights"]),
            }
        )

    summary = {
        "schema_version": "ai_committee_monthly_round_summary.v1",
        "round_dir": str(round_dir),
        "start_date": args.start_date,
        "end_date": args.end_date,
        "n_rebalances": len(artifacts),
        "artifacts": artifacts,
    }
    summary_path = results_dir / "monthly_round_summary.json"
    _write_json(summary_path, summary)
    print(summary_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
