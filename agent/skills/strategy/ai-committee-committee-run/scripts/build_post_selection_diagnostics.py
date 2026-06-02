#!/usr/bin/env python3
"""Build deterministic diagnostics after manager/researchers choose candidate factors."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd

from _committee_schema import hash_json


def _read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: str | Path, data: Any) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _candidate_factors_from_response(response: dict[str, Any]) -> list[str]:
    factors: list[str] = []
    if isinstance(response.get("factor_weights"), dict):
        factors.extend(str(code) for code in response["factor_weights"].keys())
    manager_decision = response.get("manager_decision") or {}
    if isinstance(manager_decision, dict):
        selected = manager_decision.get("selected_factors") or []
        if isinstance(selected, list):
            factors.extend(str(code) for code in selected)
    return sorted(set(factors))


def _latest_asof(score_path: str | Path, asof_date: str) -> pd.Series:
    frame = pd.read_parquet(score_path)
    if not isinstance(frame.index, pd.DatetimeIndex):
        frame = frame.copy()
        frame.index = pd.to_datetime(frame.index, errors="coerce", format="mixed")
    frame = frame.loc[frame.index.notna()]
    past = frame.loc[frame.index <= pd.Timestamp(asof_date)].sort_index()
    if past.empty:
        return pd.Series(dtype=float)
    return pd.to_numeric(past.iloc[-1], errors="coerce")


def build_post_selection_diagnostics(
    *,
    feature_pack: dict[str, Any],
    candidate_factors: list[str],
    high_corr_threshold: float = 0.85,
) -> dict[str, Any]:
    asof_date = str(feature_pack["asof_date"])
    summaries = feature_pack.get("factor_summaries") or {}
    available: dict[str, pd.Series] = {}
    factor_rows: list[dict[str, Any]] = []
    missing: list[dict[str, str]] = []
    for factor in sorted(set(candidate_factors)):
        summary = summaries.get(factor)
        if not isinstance(summary, dict):
            missing.append({"factor": factor, "reason": "not_in_feature_pack"})
            continue
        score_path = summary.get("score_path")
        if not score_path or not Path(score_path).exists():
            missing.append({"factor": factor, "reason": "score_path_missing"})
            continue
        latest = _latest_asof(score_path, asof_date)
        available[factor] = latest
        factor_rows.append({
            "factor": factor,
            "score_path": str(score_path),
            "latest_non_null": int(latest.dropna().shape[0]),
            "feature_pack_latest_non_null": summary.get("latest_non_null"),
            "last_observed_date": summary.get("last_observed_date"),
            "category": summary.get("category"),
            "display_name": summary.get("display_name"),
        })

    frame = pd.DataFrame(available)
    corr_pairs: list[dict[str, Any]] = []
    overlap_pairs: list[dict[str, Any]] = []
    if not frame.empty and frame.shape[1] >= 2:
        min_periods = max(2, min(80, int(frame.shape[0])))
        corr = frame.corr(min_periods=min_periods)
        columns = list(corr.columns)
        for i, left in enumerate(columns):
            left_valid = frame[left].notna()
            for right in columns[i + 1:]:
                right_valid = frame[right].notna()
                both = int((left_valid & right_valid).sum())
                either = int((left_valid | right_valid).sum())
                corr_value = corr.loc[left, right]
                corr_float = None if pd.isna(corr_value) else float(corr_value)
                item = {
                    "left": left,
                    "right": right,
                    "corr": corr_float,
                    "abs_corr": abs(corr_float) if corr_float is not None else None,
                    "overlap_count": both,
                    "overlap_ratio": float(both / either) if either else None,
                }
                corr_pairs.append(item)
                overlap_pairs.append({
                    "left": left,
                    "right": right,
                    "overlap_count": both,
                    "overlap_ratio": item["overlap_ratio"],
                })
    corr_pairs.sort(key=lambda item: item["abs_corr"] if item["abs_corr"] is not None else -1.0, reverse=True)
    high_corr_pairs = [
        item for item in corr_pairs
        if item["abs_corr"] is not None and item["abs_corr"] >= high_corr_threshold
    ]
    diagnostics = {
        "schema_version": "ai_committee_post_selection_diagnostics.v1",
        "asof_date": asof_date,
        "rebalance_date": feature_pack.get("rebalance_date"),
        "feature_pack_hash": feature_pack.get("feature_pack_hash") or hash_json(feature_pack),
        "candidate_factors": sorted(set(candidate_factors)),
        "available_factors": sorted(available),
        "missing_factors": missing,
        "factor_coverage": factor_rows,
        "factor_correlation": {
            "method": "latest_cross_section_pearson",
            "high_corr_threshold": high_corr_threshold,
            "n_pairs": len(corr_pairs),
            "top_abs_corr_pairs": corr_pairs[:30],
            "high_corr_pairs": high_corr_pairs,
        },
        "coverage_overlap": {
            "top_pairs": sorted(
                overlap_pairs,
                key=lambda item: item["overlap_ratio"] if item["overlap_ratio"] is not None else -1.0,
                reverse=True,
            )[:30],
        },
    }
    diagnostics["diagnostics_hash"] = hash_json(diagnostics)
    return diagnostics


def main() -> int:
    parser = argparse.ArgumentParser(description="Build post-selection candidate factor diagnostics")
    parser.add_argument("--feature-pack", required=True)
    parser.add_argument("--candidate-factor", action="append", default=[])
    parser.add_argument("--manager-response", default=None, help="manager candidate/final JSON used to extract selected factors")
    parser.add_argument("--high-corr-threshold", type=float, default=0.85)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    feature_pack = _read_json(args.feature_pack)
    candidate_factors = list(args.candidate_factor)
    if args.manager_response:
        candidate_factors.extend(_candidate_factors_from_response(_read_json(args.manager_response)))
    if not candidate_factors:
        raise ValueError("no candidate factors supplied")
    diagnostics = build_post_selection_diagnostics(
        feature_pack=feature_pack,
        candidate_factors=candidate_factors,
        high_corr_threshold=args.high_corr_threshold,
    )
    _write_json(args.output, diagnostics)
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
