#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd

from _feature_pack_impl import (
    DEFAULT_BENCHMARK_SYMBOL,
    DEFAULT_BENCHMARK_WEIGHT_MATRIX,
    DEFAULT_UNIVERSE_MATRIX,
    build_full_standard_feature_pack,
)
from _feature_pack_schema import hash_json


def _read_json(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: str | Path, data: Any) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _month_end_schedule(
    *,
    close_matrix: str,
    close_metadata_md: str,
    start_date: str,
    end_date: str,
    matrix_root: str | Path,
) -> list[dict[str, str]]:
    Path(close_metadata_md).read_text(encoding="utf-8")
    from quant_core.data.matrix import MatrixAdapter

    start = (pd.Timestamp(start_date) - pd.Timedelta(days=14)).date().isoformat()
    close = MatrixAdapter(matrix_root=matrix_root, auto_update=False).load_panel(
        close_matrix,
        start=start,
        end=end_date,
    )
    calendar = pd.DatetimeIndex(close.index).sort_values()
    in_range = calendar[(calendar >= pd.Timestamp(start_date)) & (calendar <= pd.Timestamp(end_date))]
    schedule: list[dict[str, str]] = []
    for _, dates in pd.Series(in_range, index=in_range).groupby(in_range.to_period("M")):
        rebalance = pd.Timestamp(dates.iloc[-1])
        prior = calendar[calendar < rebalance]
        if len(prior) == 0:
            continue
        asof = pd.Timestamp(prior[-1])
        schedule.append({
            "asof_date": asof.date().isoformat(),
            "rebalance_date": rebalance.date().isoformat(),
        })
    return schedule


def main() -> int:
    parser = argparse.ArgumentParser(description="Build monthly r3 full-standard AI committee feature packs")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--strategy-boundary-json", required=True)
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--close-matrix", default="ricequant_cn_eq_index_quote_1d_close")
    parser.add_argument("--close-metadata-md", default=".data/matrix/ricequant_cn_eq_index_quote_1d_close.md")
    parser.add_argument("--matrix-root", default=".data/matrix")
    parser.add_argument("--factor-cache-root", default=".data/factor/result")
    parser.add_argument("--universe-matrix", default=DEFAULT_UNIVERSE_MATRIX)
    parser.add_argument("--benchmark-weight-matrix", default=DEFAULT_BENCHMARK_WEIGHT_MATRIX)
    parser.add_argument("--benchmark-symbol", default=DEFAULT_BENCHMARK_SYMBOL)
    parser.add_argument("--research-input-contract-json", default=None)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    feature_dir = round_dir / "feature_packs"
    manifest_dir = round_dir / "resource_manifests"
    results_dir = round_dir / "results"
    for path in (feature_dir, manifest_dir, results_dir):
        path.mkdir(parents=True, exist_ok=True)

    boundary = _read_json(args.strategy_boundary_json)
    research_input_contract = _read_json(args.research_input_contract_json) if args.research_input_contract_json else None
    schedule = _month_end_schedule(
        close_matrix=args.close_matrix,
        close_metadata_md=args.close_metadata_md,
        start_date=args.start_date,
        end_date=args.end_date,
        matrix_root=args.matrix_root,
    )
    artifacts: list[dict[str, Any]] = []
    for item in schedule:
        rebalance_date = item["rebalance_date"]
        feature_path = feature_dir / f"{rebalance_date}.json"
        manifest_path = manifest_dir / f"{rebalance_date}.json"
        if feature_path.exists() and manifest_path.exists() and not args.force:
            pack = _read_json(feature_path)
            manifest = _read_json(manifest_path)
            artifacts.append({
                **item,
                "status": "skipped_existing",
                "feature_pack": str(feature_path),
                "feature_pack_hash": pack.get("feature_pack_hash"),
                "resource_manifest": str(manifest_path),
                "resource_manifest_hash": manifest.get("resource_manifest_hash"),
                "factor_count": len(pack.get("factor_summaries") or {}),
            })
            continue
        pack, resources = build_full_standard_feature_pack(
            asof_date=item["asof_date"],
            rebalance_date=rebalance_date,
            strategy_boundary=boundary,
            matrix_root=args.matrix_root,
            factor_cache_root=args.factor_cache_root,
            universe_matrix=args.universe_matrix,
            benchmark_weight_matrix=args.benchmark_weight_matrix,
            benchmark_symbol=args.benchmark_symbol,
            research_input_contract=research_input_contract,
        )
        _write_json(feature_path, pack)
        manifest_payload = {
            "schema_version": "ai_committee_resource_manifest.v1",
            "asof_date": item["asof_date"],
            "rebalance_date": rebalance_date,
            "feature_pack_path": str(feature_path),
            "feature_pack_hash": pack["feature_pack_hash"],
            "resources": resources,
            "resource_manifest_hash": hash_json(resources),
        }
        _write_json(manifest_path, manifest_payload)
        artifacts.append({
            **item,
            "status": "built",
            "feature_pack": str(feature_path),
            "feature_pack_hash": pack["feature_pack_hash"],
            "resource_manifest": str(manifest_path),
            "resource_manifest_hash": manifest_payload["resource_manifest_hash"],
            "factor_count": len(pack.get("factor_summaries") or {}),
            "universe_n": pack.get("universe", {}).get("n_symbols"),
            "factor_pool": pack.get("factor_pool", {}),
        })

    summary = {
        "schema_version": "ai_committee_monthly_feature_pack_summary.v1",
        "round_dir": str(round_dir),
        "start_date": args.start_date,
        "end_date": args.end_date,
        "n_rebalances": len(artifacts),
        "artifacts": artifacts,
    }
    summary_path = results_dir / "feature_pack_batch_summary.json"
    _write_json(summary_path, summary)
    print(summary_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
