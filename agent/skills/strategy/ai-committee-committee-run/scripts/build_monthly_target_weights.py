#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from _portfolio_builder import (
    PortfolioBuildConfig,
    _factor_scores_from_feature_pack,
    enrich_committee_report_with_target_weights,
)


def _read_json(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: str | Path, data: Any) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _date_in_range(date: str, start: str | None, end: str | None) -> bool:
    if start and date < start:
        return False
    if end and date > end:
        return False
    return True


def _existing_targets_match_requested_policy(report: dict[str, Any], portfolio_mode: str) -> bool:
    existing_targets = (report.get("manager_decision") or {}).get("target_weights") or {}
    if not existing_targets:
        return False
    portfolio_build = (report.get("manager_decision") or {}).get("portfolio_build") or {}
    constraints = report.get("portfolio_constraints") or {}
    if constraints.get("engine") and constraints.get("engine") != portfolio_mode:
        return False
    if portfolio_mode != "active_long_only":
        return True
    return (
        portfolio_build.get("status") == "active_long_only_convex_optimized_top_alpha"
        and portfolio_build.get("weighting_policy") == "convex_alpha_l2_top_alpha"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Build target_weights for monthly AI committee reports")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--end-date", default=None)
    parser.add_argument("--universe-matrix", default="ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member")
    parser.add_argument("--universe-metadata-md", default=".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.md")
    parser.add_argument("--close-matrix", default="ricequant_cn_eq_stock_quote_1d_close")
    parser.add_argument("--close-metadata-md", default=".data/matrix/ricequant_cn_eq_stock_quote_1d_close.md")
    parser.add_argument("--portfolio-mode", default="index_enhancement", choices=["index_enhancement", "active_long_only"])
    parser.add_argument("--benchmark-weight-matrix", default="gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight")
    parser.add_argument("--benchmark-weight-metadata-md", default=".data/matrix/gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight.md")
    parser.add_argument("--covariance-lookback-days", type=int, default=120)
    parser.add_argument("--max-active-weight", type=float, default=0.01)
    parser.add_argument("--max-holdings", type=int, default=100)
    parser.add_argument("--max-weight", type=float, default=0.05)
    parser.add_argument("--active-l2-reg", type=float, default=1e-3)
    parser.add_argument("--te-lambda", type=float, default=25.0)
    parser.add_argument("--solver", default="CLARABEL")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--stop-on-failure", action="store_true")
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    feature_dir = round_dir / "feature_packs"
    report_dir = round_dir / "committee_reports"
    results_dir = round_dir / "results"
    artifacts: list[dict[str, Any]] = []
    exit_code = 0
    for report_path in sorted(report_dir.glob("*.json")):
        if report_path.name.endswith(".raw.json"):
            continue
        rebalance_date = report_path.stem
        if not _date_in_range(rebalance_date, args.start_date, args.end_date):
            continue
        feature_path = feature_dir / f"{rebalance_date}.json"
        item: dict[str, Any] = {
            "rebalance_date": rebalance_date,
            "feature_pack": str(feature_path),
            "committee_report": str(report_path),
        }
        if not feature_path.exists():
            item["status"] = "missing_feature_pack"
            artifacts.append(item)
            exit_code = 1
            if args.stop_on_failure:
                break
            continue
        feature_pack = _read_json(feature_path)
        report = _read_json(report_path)
        existing_targets = (report.get("manager_decision") or {}).get("target_weights") or {}
        if existing_targets and not args.force and _existing_targets_match_requested_policy(report, args.portfolio_mode):
            item.update({
                "status": "skipped_existing",
                "n_target_weights": len(existing_targets),
                "portfolio_build": (report.get("manager_decision") or {}).get("portfolio_build") or {},
            })
            artifacts.append(item)
            continue
        factor_scores = _factor_scores_from_feature_pack(
            feature_pack,
            [str(code) for code in report.get("factor_weights", {}).keys()],
        )
        try:
            enriched = enrich_committee_report_with_target_weights(
                feature_pack=feature_pack,
                committee_report=report,
                factor_scores=factor_scores,
                config=PortfolioBuildConfig(
                    asof_date=feature_pack["asof_date"],
                    universe_matrix=args.universe_matrix,
                    universe_metadata_md=args.universe_metadata_md,
                    close_matrix=args.close_matrix,
                    close_metadata_md=args.close_metadata_md,
                    portfolio_mode=args.portfolio_mode,
                    benchmark_weight_matrix=args.benchmark_weight_matrix,
                    benchmark_weight_metadata_md=args.benchmark_weight_metadata_md,
                    covariance_lookback_days=args.covariance_lookback_days,
                    max_active_weight=args.max_active_weight,
                    max_holdings=args.max_holdings,
                    max_weight=args.max_weight,
                    active_l2_reg=args.active_l2_reg,
                    te_lambda=args.te_lambda,
                    solver=args.solver,
                ),
            )
        except Exception as exc:  # noqa: BLE001
            item["status"] = "failed"
            item["error"] = f"{type(exc).__name__}: {exc}"
            artifacts.append(item)
            exit_code = 1
            if args.stop_on_failure:
                break
            continue
        _write_json(report_path, enriched)
        portfolio_build = (enriched.get("manager_decision") or {}).get("portfolio_build") or {}
        item.update({
            "status": "built",
            "n_target_weights": len((enriched.get("manager_decision") or {}).get("target_weights") or {}),
            "portfolio_build": portfolio_build,
        })
        artifacts.append(item)

    summary = {
        "schema_version": "ai_committee_monthly_target_weight_summary.v1",
        "round_dir": str(round_dir),
        "n_attempted": len(artifacts),
        "artifacts": artifacts,
    }
    summary_path = results_dir / "target_weight_batch_summary.json"
    _write_json(summary_path, summary)
    print(summary_path)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
