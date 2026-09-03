"""Two-score fair-universe comparison using the current AQH backtest engine.

This driver is intentionally narrower than ``backtest_r3.py``.  It compares one
research candidate with one baseline on one persisted common mask, while
reusing the same P13 parameters, market loader, completion identity and
``run_score_backtest`` implementation as the R3 core-40 workflow.

The R4 launcher uses the strict mode: the two formal scores must have identical
date axes, symbol axes and finite masks before market eligibility is applied.
That gate makes the experiment a controlled 8/8-vs-16/16 head-width ablation.
"""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing
import os
import shutil
import uuid
from collections.abc import Mapping, Sequence
from concurrent.futures import (
    ProcessPoolExecutor,
    ThreadPoolExecutor,
    as_completed,
)
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from factor.panyue.abcm_research.exploration import backtest_r3 as shared

SCHEMA_VERSION = 2
DEFAULT_VIEW = "fair_pairwise"
DEFAULT_MODES = ("monthly", "weekly")
BASELINE_SOURCE_LABEL = "stage1_weekly_ensemble"
BASELINE_SOURCE_VIEW = "native"
# SPEC §7.1B (用户裁决 2026-07-24): 复用源从 weekly 扩到 daily/intraday ensemble
# 与 huayuan long 树; 视图仍固定 native。short 树无 R3 对应, 走 --no-baseline。
BASELINE_SOURCE_LABELS = frozenset({
    "stage1_weekly_ensemble",
    "stage1_daily_ensemble",
    "stage1_intraday_ensemble",
    "huayuan_long_ensemble_combined",
})
KNOWN_VARIANTS = frozenset({
    "weekly_r4_alpha8_risk8",
    "daily_r4_alpha8_risk8",
    "intraday30m_r4_alpha8_risk8",
    "weekly_r3_server_aligned",
    "daily_r3_faithful",
    "intraday30m_r3_faithful",
    "huayuan_long_ensemble",
    "huayuan_short_ensemble",
})
COMPARISON_MANIFEST = "comparison_manifest.json"
OUTPUT_FILES = (
    "summary.parquet",
    "annual.parquet",
    "nav_panel.parquet",
    "relative_ratios.parquet",
    "paired_daily_return_ci.parquet",
    "coverage.parquet",
)


def validate_abcm_checkpoint_head_dimensions(
    payload: Mapping[str, Any],
    *,
    expected: tuple[int, int],
    require_manifest_dimensions: bool,
) -> tuple[int, int]:
    """Prove ABCM alpha/risk widths from tensors and cross-check metadata.

    R3 checkpoints predate explicit ``alpha_count``/``risk_count`` manifest
    fields, while R4 requires them.  The model tensors are therefore the
    authoritative source; an explicit manifest is an additional declaration
    that must agree with those tensors.
    """
    import torch

    if not isinstance(payload, Mapping):
        raise RuntimeError("checkpoint payload 必须是 mapping")
    state_dict = payload.get("state_dict")
    if not isinstance(state_dict, Mapping):
        raise RuntimeError("checkpoint 缺少 state_dict mapping")

    def tensor_shape(name: str, ndim: int) -> tuple[int, ...]:
        value = state_dict.get(name)
        if not torch.is_tensor(value):
            raise RuntimeError(f"checkpoint 缺少 tensor: {name}")
        shape = tuple(int(size) for size in value.shape)
        if len(shape) != ndim or any(size < 1 for size in shape):
            raise RuntimeError(f"checkpoint tensor shape 非法: {name}={shape}")
        return shape

    alpha_weight = tensor_shape("alpha_head.fc.weight", 2)
    alpha_bias = tensor_shape("alpha_head.fc.bias", 1)
    alpha_dim = alpha_weight[0]
    if alpha_bias != (alpha_dim,):
        raise RuntimeError(
            "checkpoint alpha head shape 不一致: "
            f"weight={alpha_weight}, bias={alpha_bias}"
        )

    risk_project_weight = tensor_shape("risk_head.project_X.weight", 2)
    risk_project_bias = tensor_shape("risk_head.project_X.bias", 1)
    risk_dim = risk_project_weight[0]
    if risk_project_bias != (risk_dim,) or risk_project_weight[1] != alpha_weight[1]:
        raise RuntimeError(
            "checkpoint risk projection shape 不一致: "
            f"alpha={alpha_weight}, weight={risk_project_weight}, "
            f"bias={risk_project_bias}"
        )
    for layer in ("fc_m1", "fc_m2", "fc_m3", "fc_out"):
        weight = tensor_shape(f"risk_head.{layer}.weight", 2)
        bias = tensor_shape(f"risk_head.{layer}.bias", 1)
        if weight != (risk_dim, risk_dim) or bias != (risk_dim,):
            raise RuntimeError(
                f"checkpoint risk head shape 不一致: {layer} "
                f"weight={weight}, bias={bias}, expected={risk_dim}"
            )

    actual = (alpha_dim, risk_dim)
    expected_dims = tuple(int(value) for value in expected)
    if actual != expected_dims:
        raise RuntimeError(
            f"checkpoint tensor head 维度不匹配: actual={actual}, "
            f"expected={expected_dims}"
        )

    manifest = payload.get("manifest")
    if not isinstance(manifest, Mapping):
        raise RuntimeError("checkpoint 缺少 manifest mapping")
    raw_alpha = manifest.get("alpha_count")
    raw_risk = manifest.get("risk_count")
    if (raw_alpha is None) != (raw_risk is None):
        raise RuntimeError(
            "checkpoint manifest alpha_count/risk_count 必须同时存在或同时缺失"
        )
    if raw_alpha is None:
        if require_manifest_dimensions:
            raise RuntimeError("checkpoint manifest 缺少显式 alpha/risk 维度")
        return actual

    if isinstance(raw_alpha, bool) or isinstance(raw_risk, bool):
        raise RuntimeError("checkpoint manifest alpha/risk 维度不可为 bool")
    try:
        declared = (int(raw_alpha), int(raw_risk))
    except (TypeError, ValueError) as exc:
        raise RuntimeError("checkpoint manifest alpha/risk 维度不可解析") from exc
    if declared != actual:
        raise RuntimeError(
            f"checkpoint manifest/tensor 头维度不一致: "
            f"manifest={declared}, tensor={actual}"
        )
    return actual


def _path(value: str | Path) -> Path:
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = shared.PROJECT_ROOT / candidate
    return candidate.resolve()


def _parse_modes(value: str | Sequence[str]) -> tuple[str, ...]:
    raw = [value] if isinstance(value, str) else list(value)
    modes: list[str] = []
    for item in raw:
        modes.extend(part.strip().lower() for part in str(item).split(","))
    result = tuple(mode for mode in modes if mode)
    if not result or len(result) != len(set(result)):
        raise ValueError(f"modes 必须非空且不重复: {result}")
    invalid = set(result) - set(shared.BACKTEST_MODES)
    if invalid:
        raise ValueError(f"modes 只允许 monthly/weekly: {sorted(invalid)}")
    return result


def _parse_years(value: str | None) -> tuple[int, ...] | None:
    if value is None:
        return None
    years: list[int] = []
    for raw in str(value).split(","):
        part = raw.strip()
        if not part:
            continue
        if "-" in part:
            start_text, end_text = part.split("-", 1)
            start, end = int(start_text), int(end_text)
            if start > end:
                raise ValueError(f"年份区间逆序: {part}")
            years.extend(range(start, end + 1))
        else:
            years.append(int(part))
    result = tuple(years)
    if not result or len(result) != len(set(result)):
        raise ValueError(f"required-years 必须非空且不重复: {result}")
    return result


def candidate_specs(
    *,
    candidate_label: str,
    candidate_score: str | Path,
    baseline_label: str | None = None,
    baseline_score: str | Path | None = None,
    candidate_variant: str | None = None,
    candidate_alpha_dim: int | None = None,
    candidate_risk_dim: int | None = None,
    baseline_variant: str | None = None,
    baseline_alpha_dim: int | None = None,
    baseline_risk_dim: int | None = None,
) -> tuple[shared.CandidateSpec, ...]:
    candidate_name = str(candidate_label).strip()
    if not candidate_name:
        raise ValueError("candidate label 必须非空")
    baseline_name = str(baseline_label).strip() if baseline_label is not None else None
    if baseline_name is not None and (not baseline_name or baseline_name == candidate_name):
        raise ValueError(f"candidate/baseline label 必须非空且不同: {(candidate_name, baseline_name)}")
    if (baseline_name is None) != (baseline_score is None):
        raise ValueError("baseline label/score 必须同时提供或同时省略 (--no-baseline)")

    def lineage(
        role: str,
        variant: str | None,
        alpha_dim: int | None,
        risk_dim: int | None,
    ) -> dict[str, Any]:
        values = (alpha_dim, risk_dim)
        if (alpha_dim is None) != (risk_dim is None):
            raise ValueError(f"{role} alpha/risk dim 必须同时提供或同时省略")
        if any(value is not None and int(value) < 1 for value in values):
            raise ValueError(f"{role} alpha/risk dim 必须为正整数: {values}")
        payload: dict[str, Any] = {"comparison_role": role}
        if variant is not None:
            normalized_variant = str(variant).strip()
            if normalized_variant not in KNOWN_VARIANTS:
                raise ValueError(f"{role} variant 必须是已知身份: {normalized_variant!r}")
            payload["variant"] = normalized_variant
        if alpha_dim is not None and risk_dim is not None:
            payload["head_dimensions"] = {
                "alpha": int(alpha_dim),
                "risk": int(risk_dim),
                "weak": int(alpha_dim) + int(risk_dim),
            }
        return payload

    candidate = shared.CandidateSpec(
        label=candidate_name,
        family="pairwise_candidate",
        role="candidate",
        paths=(_path(candidate_score),),
        metadata=lineage(
            "candidate",
            candidate_variant,
            candidate_alpha_dim,
            candidate_risk_dim,
        ),
    )
    if baseline_name is None:
        return (candidate,)
    baseline = shared.CandidateSpec(
        label=baseline_name,
        family="pairwise_baseline",
        role="baseline",
        paths=(_path(baseline_score),),
        metadata=lineage(
            "baseline",
            baseline_variant,
            baseline_alpha_dim,
            baseline_risk_dim,
        ),
    )
    return candidate, baseline


def validate_score_pair(
    candidate: shared.CandidateSpec,
    baseline: shared.CandidateSpec,
    *,
    end: pd.Timestamp | None,
    required_years: Sequence[int] | None,
    require_identical_axis_mask: bool,
) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    scores = {
        candidate.label: shared.load_candidate_score(candidate, end=end),
        baseline.label: shared.load_candidate_score(baseline, end=end),
    }
    candidate_frame = scores[candidate.label]
    baseline_frame = scores[baseline.label]
    if required_years is not None:
        expected = tuple(int(year) for year in required_years)
        for label, frame in scores.items():
            actual = tuple(sorted(set(int(year) for year in frame.index.year)))
            if actual != expected:
                raise RuntimeError(f"{label} formal 年份不匹配: actual={actual}, expected={expected}")

    index_equal = candidate_frame.index.equals(baseline_frame.index)
    columns_equal = candidate_frame.columns.equals(baseline_frame.columns)
    candidate_finite = pd.DataFrame(
        np.isfinite(candidate_frame.to_numpy()),
        index=candidate_frame.index,
        columns=candidate_frame.columns,
    )
    baseline_finite = pd.DataFrame(
        np.isfinite(baseline_frame.to_numpy()),
        index=baseline_frame.index,
        columns=baseline_frame.columns,
    )
    finite_equal = (
        index_equal
        and columns_equal
        and np.array_equal(
            candidate_finite.to_numpy(dtype=np.uint8),
            baseline_finite.to_numpy(dtype=np.uint8),
        )
    )
    if require_identical_axis_mask and not (index_equal and columns_equal and finite_equal):
        candidate_cells = int(candidate_finite.to_numpy(dtype=np.uint8).sum())
        baseline_cells = int(baseline_finite.to_numpy(dtype=np.uint8).sum())
        differing = None
        if index_equal and columns_equal:
            differing = int(
                np.count_nonzero(candidate_finite.to_numpy(dtype=np.uint8) != baseline_finite.to_numpy(dtype=np.uint8))
            )
        raise RuntimeError(
            "pairwise identity gate failed: "
            f"index_equal={index_equal}, columns_equal={columns_equal}, "
            f"finite_equal={finite_equal}, differing_cells={differing}, "
            f"candidate_finite={candidate_cells}, baseline_finite={baseline_cells}"
        )

    common_index = candidate_frame.index.intersection(baseline_frame.index, sort=False).sort_values()
    common_columns = pd.Index(sorted(candidate_frame.columns.intersection(baseline_frame.columns, sort=False)))
    if len(common_index) == 0 or len(common_columns) == 0:
        raise RuntimeError("candidate 与 baseline 没有共同 score 轴")
    finite_identity = None
    if index_equal and columns_equal:
        finite_identity = shared.frame_content_sha256(candidate_finite)
    identity = {
        "schema_version": SCHEMA_VERSION,
        "required_years": (list(int(year) for year in required_years) if required_years is not None else None),
        "require_identical_axis_mask": bool(require_identical_axis_mask),
        "index_equal": bool(index_equal),
        "columns_equal": bool(columns_equal),
        "finite_mask_equal": bool(finite_equal),
        "candidate_shape": list(candidate_frame.shape),
        "baseline_shape": list(baseline_frame.shape),
        "common_shape": [len(common_index), len(common_columns)],
        "candidate_index_sha256": shared.index_content_sha256(candidate_frame.index),
        "baseline_index_sha256": shared.index_content_sha256(baseline_frame.index),
        "candidate_columns_sha256": shared.index_content_sha256(candidate_frame.columns),
        "baseline_columns_sha256": shared.index_content_sha256(baseline_frame.columns),
        "finite_mask_sha256": finite_identity,
        "start": pd.Timestamp(common_index.min()).date().isoformat(),
        "end": pd.Timestamp(common_index.max()).date().isoformat(),
    }
    return scores, identity


def validate_score_single(
    candidate: shared.CandidateSpec,
    *,
    end: pd.Timestamp | None,
    required_years: Sequence[int] | None,
) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    """无 R3 基线时的单 score 轴校验 (SPEC §7.1B short 树 R4-only 模式)。"""
    frame = shared.load_candidate_score(candidate, end=end)
    if frame.empty:
        raise RuntimeError(f"{candidate.label} formal score 为空")
    if required_years is not None:
        expected = tuple(int(year) for year in required_years)
        actual = tuple(sorted(set(int(year) for year in frame.index.year)))
        if actual != expected:
            raise RuntimeError(
                f"{candidate.label} formal 年份不匹配: actual={actual}, expected={expected}"
            )
    finite = pd.DataFrame(
        np.isfinite(frame.to_numpy()),
        index=frame.index,
        columns=frame.columns,
    )
    identity = {
        "schema_version": SCHEMA_VERSION,
        "required_years": (list(int(year) for year in required_years) if required_years is not None else None),
        "require_identical_axis_mask": False,
        "index_equal": True,
        "columns_equal": True,
        "finite_mask_equal": True,
        "candidate_shape": list(frame.shape),
        "baseline_shape": None,
        "common_shape": list(frame.shape),
        "candidate_index_sha256": shared.index_content_sha256(frame.index),
        "baseline_index_sha256": None,
        "candidate_columns_sha256": shared.index_content_sha256(frame.columns),
        "baseline_columns_sha256": None,
        "finite_mask_sha256": shared.frame_content_sha256(finite),
        "start": pd.Timestamp(frame.index.min()).date().isoformat(),
        "end": pd.Timestamp(frame.index.max()).date().isoformat(),
    }
    return {candidate.label: frame}, identity


def expected_tasks(
    *,
    view: str,
    modes: Sequence[str],
    labels: Sequence[str],
) -> tuple[tuple[str, str, str], ...]:
    """Return the only coordinates that are executed: R4 monthly/weekly.

    ``labels`` retains the pairwise ordering contract (candidate first,
    baseline second), but the baseline is a read-only input and therefore is
    deliberately absent from this execution matrix.
    """
    if not str(view).strip():
        raise ValueError("view 不能为空")
    labels_tuple = tuple(str(label) for label in labels)
    if len(labels_tuple) not in (1, 2) or len(set(labels_tuple)) != len(labels_tuple):
        raise ValueError(f"pairwise 必须一到两个不同 label: {labels_tuple}")
    modes_tuple = _parse_modes(tuple(modes))
    return tuple((str(view), mode, labels_tuple[0]) for mode in modes_tuple)


def expected_comparison_inputs(
    *,
    view: str,
    modes: Sequence[str],
    labels: Sequence[str],
) -> tuple[tuple[str, str, str], ...]:
    if not str(view).strip():
        raise ValueError("view 不能为空")
    labels_tuple = tuple(str(label) for label in labels)
    if len(labels_tuple) not in (1, 2) or len(set(labels_tuple)) != len(labels_tuple):
        raise ValueError(f"pairwise 必须一到两个不同 label: {labels_tuple}")
    modes_tuple = _parse_modes(tuple(modes))
    return tuple(
        (str(view), mode, label)
        for mode in modes_tuple
        for label in labels_tuple
    )


def _inventory_payload(
    *,
    candidates: Sequence[shared.CandidateSpec],
    score_identity: Mapping[str, str],
    axis_identity: Mapping[str, Any],
    view: str,
    modes: Sequence[str],
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "candidate_label": candidates[0].label,
        "baseline_label": candidates[1].label if len(candidates) == 2 else None,
        "view": view,
        "modes": list(modes),
        "executed_tasks": [
            list(item)
            for item in expected_tasks(
                view=view,
                modes=modes,
                labels=[candidate.label for candidate in candidates],
            )
        ],
        "comparison_inputs": [
            list(item)
            for item in expected_comparison_inputs(
                view=view,
                modes=modes,
                labels=[candidate.label for candidate in candidates],
            )
        ],
        "axis_identity": dict(axis_identity),
        "candidates": [
            {
                "label": candidate.label,
                "role": candidate.role,
                "paths": [shared._display_path(path) for path in candidate.paths],
                "score_sha256": score_identity[candidate.label],
                "metadata": dict(candidate.metadata),
            }
            for candidate in candidates
        ],
    }


def _driver_runtime_identity(
    *,
    view: str,
    modes: Sequence[str],
    require_identical_axis_mask: bool,
    baseline_source_label: str | None,
    baseline_source_view: str | None,
) -> dict[str, Any]:
    identity = shared.runtime_contract_identity()
    identity.pop("benchmark_contract", None)
    identity["comparison_reference_contract"] = {
        "external_market_proxy": "disabled",
        "baseline_kind": (
            "read_only_completed_r3_reuse"
            if baseline_source_label is not None
            else "none"
        ),
        "baseline_source_view": baseline_source_view,
        "baseline_source_label": baseline_source_label,
    }
    identity["pairwise_driver"] = {
        "path": shared._display_path(Path(__file__)),
        "sha256": shared.sha256_file(Path(__file__)),
        "schema_version": SCHEMA_VERSION,
        "view": view,
        "modes": list(modes),
        "require_identical_axis_mask": bool(require_identical_axis_mask),
    }
    return identity


def _is_transient(parts: Sequence[str]) -> bool:
    return any(part.startswith(".") or ".tmp-" in part or ".tmp." in part or ".backup-" in part for part in parts)


def _active_markers(output_root: Path) -> dict[tuple[str, str, str], Path]:
    root = output_root / "backtests"
    result: dict[tuple[str, str, str], Path] = {}
    if not root.exists():
        return result
    for marker in root.rglob("_SUCCESS.json"):
        relative = marker.relative_to(root)
        if _is_transient(relative.parts):
            continue
        if len(relative.parts) != 4:
            raise RuntimeError(f"pairwise marker 布局非法: {relative}")
        coordinate = tuple(relative.parts[:3])
        if coordinate in result:
            raise RuntimeError(f"pairwise marker 坐标重复: {coordinate}")
        result[coordinate] = marker
    return result


def _annotate(frame: pd.DataFrame, marker: Mapping[str, Any]) -> pd.DataFrame:
    result = frame.copy().reset_index()
    result.insert(0, "candidate", marker["candidate"])
    result.insert(0, "mode", marker["mode"])
    result.insert(0, "view", marker["view"])
    return result


def _coordinates(frame: pd.DataFrame) -> set[tuple[str, str, str]]:
    required = ("view", "mode", "candidate")
    if frame.empty or not set(required).issubset(frame.columns):
        return set()
    return set(
        map(
            tuple,
            frame[list(required)].itertuples(index=False, name=None),
        )
    )


_REFERENCE_TOKENS = ("benchmark", "relative", "excess")
_MARKET_REFERENCE_TOKENS = ("benchmark", "equal_weight")


def build_r4_backtest_params(
    mode: str,
    *,
    start: str | pd.Timestamp,
    end: str | pd.Timestamp,
):
    """Reuse the P13 contract while permanently disabling a market proxy.

    ``run_factor_group_backtests`` sees ``benchmark=None`` and schedules only
    the twenty factor groups.  The engine's historical group-mean compatibility
    columns are removed immediately after the run and never become committed
    R4 comparison artifacts.
    """

    return replace(
        shared.build_backtest_params(mode, start=start, end=end),
        benchmark=None,
        benchmark_field=None,
    )


def _reference_free_params(params: Any) -> dict[str, Any]:
    payload = dict(params.to_dict())
    payload.pop("benchmark", None)
    payload.pop("benchmark_field", None)
    return payload


def _contains_reference_name(value: object) -> bool:
    text = str(value).strip().lower()
    return any(token in text for token in _REFERENCE_TOKENS)


def _contains_market_reference_name(value: object) -> bool:
    text = str(value).strip().lower()
    return any(token in text for token in _MARKET_REFERENCE_TOKENS)


def _reference_free_frame(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.loc[
        :,
        [column for column in frame.columns if not _contains_reference_name(column)],
    ].copy()


def _annualized_return(nav: pd.Series) -> float:
    clean = pd.to_numeric(nav, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if len(clean) < 2 or float(clean.iloc[0]) == 0.0:
        return float("nan")
    total = float(clean.iloc[-1] / clean.iloc[0] - 1.0)
    if total <= -1.0:
        return float("nan")
    return float((1.0 + total) ** (252.0 / max(len(clean) - 1, 1)) - 1.0)


def _max_drawdown(nav: pd.Series) -> float:
    clean = pd.to_numeric(nav, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if clean.empty:
        return float("nan")
    return float((clean / clean.cummax() - 1.0).min())


def _sharpe(nav: pd.Series) -> float:
    returns = (
        pd.to_numeric(nav, errors="coerce")
        .pct_change(fill_method=None)
        .replace([np.inf, -np.inf], np.nan)
        .dropna()
    )
    if len(returns) < 2:
        return float("nan")
    std = float(returns.std(ddof=1))
    if not np.isfinite(std) or abs(std) <= 1e-15:
        return float("nan")
    return float(returns.mean() / std * math.sqrt(252.0))


def _ic_stats(ic_series: pd.DataFrame, mode: str) -> tuple[float, float]:
    if ic_series.empty:
        return float("nan"), float("nan")
    period = 20 if mode == "monthly" else 5
    preferred = f"ic_{period}d"
    column = preferred if preferred in ic_series.columns else ic_series.columns[0]
    clean = (
        pd.to_numeric(ic_series[column], errors="coerce")
        .replace([np.inf, -np.inf], np.nan)
        .dropna()
    )
    if clean.empty:
        return float("nan"), float("nan")
    mean = float(clean.mean())
    std = float(clean.std(ddof=1)) if len(clean) >= 2 else float("nan")
    icir = (
        float(mean / std * math.sqrt(252.0 / period))
        if np.isfinite(std) and abs(std) > 1e-15
        else float("nan")
    )
    return mean, icir


def _coverage_mean(coverage: pd.DataFrame) -> float:
    if coverage.empty:
        return float("nan")
    clean = (
        pd.to_numeric(coverage.iloc[:, 0], errors="coerce")
        .replace([np.inf, -np.inf], np.nan)
        .dropna()
    )
    return float(clean.mean()) if len(clean) else float("nan")


def _absolute_summary(
    long_nav: pd.DataFrame,
    ic_series: pd.DataFrame,
    coverage: pd.DataFrame,
    *,
    mode: str,
) -> pd.DataFrame:
    nav = shared.long_nav_series(long_nav).astype("float64").dropna()
    total = (
        float(nav.iloc[-1] / nav.iloc[0] - 1.0)
        if len(nav) >= 2 and float(nav.iloc[0]) != 0.0
        else float("nan")
    )
    annualized = _annualized_return(nav)
    drawdown = _max_drawdown(nav)
    ic, icir = _ic_stats(ic_series, mode)
    return pd.DataFrame(
        [
            {
                "long_cumulative_return": total,
                "long_annualized_return": annualized,
                "max_drawdown": drawdown,
                "sharpe": _sharpe(nav),
                "calmar": (
                    annualized / abs(drawdown)
                    if np.isfinite(annualized)
                    and np.isfinite(drawdown)
                    and abs(drawdown) > 1e-12
                    else float("nan")
                ),
                "ic": ic,
                "icir": icir,
                "coverage": _coverage_mean(coverage),
                "n_periods": int(len(nav)),
                "rebalance_period": 20 if mode == "monthly" else 5,
            }
        ]
    )


def _absolute_annual(
    long_nav: pd.DataFrame,
    ic_series: pd.DataFrame,
    coverage: pd.DataFrame,
    *,
    mode: str,
) -> pd.DataFrame:
    nav = shared.long_nav_series(long_nav).astype("float64")
    rows: list[dict[str, Any]] = []
    for year in sorted(set(int(value) for value in nav.index.year)):
        nav_y = nav.loc[nav.index.year == year].dropna()
        ic_y = ic_series.loc[ic_series.index.year == year] if not ic_series.empty else pd.DataFrame()
        cov_y = coverage.loc[coverage.index.year == year] if not coverage.empty else pd.DataFrame()
        ic, icir = _ic_stats(ic_y, mode)
        rows.append(
            {
                "year": year,
                "long_cumulative_return": (
                    float(nav_y.iloc[-1] / nav_y.iloc[0] - 1.0)
                    if len(nav_y) >= 2 and float(nav_y.iloc[0]) != 0.0
                    else float("nan")
                ),
                "long_annualized_return": _annualized_return(nav_y),
                "max_drawdown": _max_drawdown(nav_y),
                "sharpe": _sharpe(nav_y),
                "ic": ic,
                "icir": icir,
                "coverage": _coverage_mean(cov_y),
                "n_periods": int(len(nav_y)),
            }
        )
    return pd.DataFrame(rows)


def _sanitize_r4_outputs(directory: Path, *, mode: str) -> None:
    for path in directory.glob("*.parquet"):
        frame = pd.read_parquet(path)
        clean = _reference_free_frame(frame)
        if len(clean.columns) != len(frame.columns):
            shared.atomic_write_parquet(clean, path)
    long_nav = pd.read_parquet(directory / "long_nav.parquet")
    ic_series = pd.read_parquet(directory / "ic_series.parquet")
    coverage = pd.read_parquet(directory / "coverage.parquet")
    shared.atomic_write_parquet(
        _absolute_summary(long_nav, ic_series, coverage, mode=mode),
        directory / "summary.parquet",
    )
    shared.atomic_write_parquet(
        _absolute_annual(long_nav, ic_series, coverage, mode=mode),
        directory / "summary_by_year.parquet",
    )


def _validate_r4_completion(directory: Path, params: Any) -> pd.DataFrame:
    missing = [
        name
        for name in shared.BACKTEST_REQUIRED_FILES
        if name != "_SUCCESS.json"
        and (
            not (directory / name).is_file()
            or (directory / name).stat().st_size == 0
        )
    ]
    if missing:
        raise RuntimeError(f"R4 completion gate 产物缺失/为空: {missing}")
    group_nav = pd.read_parquet(directory / "group_nav.parquet")
    if group_nav.empty or not group_nav.columns.is_unique or len(group_nav.columns) != int(params.n_groups):
        raise RuntimeError(
            "R4 completion gate group_nav 不完整: "
            f"expected={params.n_groups}, actual={len(group_nav.columns)}, rows={len(group_nav)}"
        )
    long_nav = pd.read_parquet(directory / "long_nav.parquet")
    long = shared.long_nav_series(long_nav)
    if (
        pd.to_numeric(long, errors="coerce")
        .replace([np.inf, -np.inf], np.nan)
        .dropna()
        .empty
    ):
        raise RuntimeError("R4 completion gate long NAV 为空")
    for path in directory.glob("*.parquet"):
        columns = pd.read_parquet(path).columns
        forbidden = [str(column) for column in columns if _contains_reference_name(column)]
        if forbidden:
            raise RuntimeError(f"R4 产物残留禁用参考列: {path.name}={forbidden}")
    params_payload = json.loads((directory / "params.json").read_text(encoding="utf-8"))
    if params_payload.get("benchmark") is not None or params_payload.get("benchmark_field") is not None:
        raise RuntimeError("R4 params 必须显式禁用市场参考")
    return long_nav


def _file_identity(path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "size": int(stat.st_size),
        "mtime_ns": int(stat.st_mtime_ns),
        "sha256": shared.sha256_file(path),
    }


def _inventory_score_spec(
    baseline_results_root: Path,
    source_label: str,
) -> tuple[shared.CandidateSpec, Mapping[str, Any], dict[str, Any]]:
    inventory_path = baseline_results_root / "inventory.json"
    if not inventory_path.is_file():
        raise RuntimeError(f"R3 baseline 缺 inventory.json: {inventory_path}")
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    if inventory.get("schema_version") != 2:
        raise RuntimeError("R3 baseline inventory schema 必须为2")
    if source_label not in inventory.get("formal_backtest_labels", []):
        raise RuntimeError(f"R3 baseline inventory 不含正式 label: {source_label}")
    rows = [
        row
        for row in inventory.get("candidates", [])
        if isinstance(row, Mapping) and row.get("label") == source_label
    ]
    if len(rows) != 1:
        raise RuntimeError(f"R3 baseline inventory label 必须唯一: {source_label}")
    row = rows[0]
    paths = tuple(_path(value) for value in row.get("paths", []))
    if not paths or any(not path.is_file() for path in paths):
        raise RuntimeError(f"R3 baseline inventory score 文件缺失: {paths}")
    spec = shared.CandidateSpec(
        label=source_label,
        family=str(row.get("family") or "stage1_ensemble"),
        role=str(row.get("role") or "r3"),
        paths=paths,
        metadata=dict(row.get("metadata") or {}),
    )
    score_identity = shared.candidate_score_sha256(spec)
    if row.get("score_sha256") != score_identity:
        raise RuntimeError("R3 baseline inventory score SHA 漂移")
    return spec, row, {
        "inventory": shared._display_path(inventory_path),
        "inventory_file": _file_identity(inventory_path),
        "score_files": {
            shared._display_path(path): _file_identity(path) for path in paths
        },
        "inventory_score_sha256": score_identity,
    }


def _validate_baseline_score_content(
    baseline: shared.CandidateSpec,
    *,
    baseline_results_root: Path,
    source_label: str,
    end: pd.Timestamp | None,
) -> dict[str, Any]:
    inventory_spec, _row, reference = _inventory_score_spec(
        baseline_results_root,
        source_label,
    )
    formal = shared.load_candidate_score(baseline, end=end)
    inventory_score = shared.load_candidate_score(inventory_spec, end=end)
    if not formal.index.equals(inventory_score.index) or not formal.columns.equals(inventory_score.columns):
        raise RuntimeError("R3 formal 与 inventory path ensemble 轴不一致")
    formal_sha = shared.frame_content_sha256(formal)
    inventory_content_sha = shared.frame_content_sha256(inventory_score)
    if formal_sha != inventory_content_sha:
        raise RuntimeError("R3 formal 与 inventory path ensemble 数值内容不一致")
    reference.update(
        {
            "source_label": source_label,
            "formal_score_files": {
                shared._display_path(path): _file_identity(path)
                for path in baseline.paths
            },
            "normalized_score_content_sha256": formal_sha,
            "shape": [int(formal.shape[0]), int(formal.shape[1])],
        }
    )
    return reference


def _validate_baseline_sources(
    *,
    baseline: shared.CandidateSpec,
    baseline_results_root: Path,
    source_label: str,
    source_view: str,
    modes: Sequence[str],
    mask: pd.DataFrame,
    market_identity: Mapping[str, Any],
    end: pd.Timestamp | None,
) -> dict[str, Any]:
    if source_label not in BASELINE_SOURCE_LABELS or source_view != BASELINE_SOURCE_VIEW:
        raise RuntimeError(
            "R3 只读复用源必须在 "
            f"{BASELINE_SOURCE_VIEW}/{sorted(BASELINE_SOURCE_LABELS)} 内: "
            f"{source_view}/{source_label}"
        )
    score_reference = _validate_baseline_score_content(
        baseline,
        baseline_results_root=baseline_results_root,
        source_label=source_label,
        end=end,
    )
    root_manifest_path = baseline_results_root / shared.BACKTEST_MANIFEST_NAME
    if not root_manifest_path.is_file():
        raise RuntimeError(f"R3 baseline 缺 backtest manifest: {root_manifest_path}")
    root_manifest = json.loads(root_manifest_path.read_text(encoding="utf-8"))
    completed = root_manifest.get("completed_tasks")
    if (
        root_manifest.get("schema_version") != 2
        or not isinstance(completed, list)
        or root_manifest.get("expected_task_count") != len(completed)
        or source_label not in root_manifest.get("formal_backtest_labels", [])
    ):
        raise RuntimeError("R3 baseline backtest manifest 未正式完成或 schema 漂移")

    mask_sha = shared.frame_content_sha256(mask.astype(bool))
    active_dates = mask.index[mask.astype(bool).any(axis=1)]
    if len(active_dates) == 0:
        raise RuntimeError("R3/R4 公共 mask 没有有效日期")
    start, finish = pd.Timestamp(active_dates.min()), pd.Timestamp(active_dates.max())
    expected_market_sha = shared.json_content_sha256(dict(market_identity))
    source_mask_path = (
        baseline_results_root
        / "masks"
        / source_view
        / f"{source_label}.parquet"
    )
    source_mask_manifest_path = source_mask_path.with_suffix(".manifest.json")
    if not source_mask_path.is_file() or not source_mask_manifest_path.is_file():
        raise RuntimeError("R3 baseline native mask 或 manifest 缺失")
    source_mask_manifest = json.loads(
        source_mask_manifest_path.read_text(encoding="utf-8")
    )
    source_mask = pd.read_parquet(source_mask_path).astype(bool)
    source_mask_sha = shared.frame_content_sha256(source_mask)
    source_active = source_mask.index[source_mask.any(axis=1)]
    if len(source_active) == 0:
        raise RuntimeError("R3 baseline native mask 没有有效日期")
    source_start = pd.Timestamp(source_active.min())
    source_finish = pd.Timestamp(source_active.max())
    # 截断感知复用 (SPEC §7.1B horizon_end): pairwise 窗口必须是 R3 执行窗口
    # 的左对齐前缀; R3 已完成任务按自身全窗验证, 产物按 pairwise finish 截断。
    if start != source_start or finish > source_finish:
        raise RuntimeError(
            "pairwise 窗口不是 R3 native 执行窗口的左对齐前缀: "
            f"pairwise=({start.date()}, {finish.date()}), "
            f"source=({source_start.date()}, {source_finish.date()})"
        )
    trimmed_source = source_mask.loc[:finish]
    trimmed_mask_equal = (
        trimmed_source.index.equals(mask.index)
        and trimmed_source.columns.equals(mask.columns)
        and shared.frame_content_sha256(trimmed_source) == mask_sha
    )
    provenance = source_mask_manifest.get("provenance")
    expected_source_score_sha = score_reference["inventory_score_sha256"]
    mask_checks = {
        "view": source_mask_manifest.get("view") == source_view,
        "candidate": source_mask_manifest.get("candidate_labels") == [source_label],
        "inventory": isinstance(provenance, Mapping)
        and provenance.get("inventory_sha256")
        == score_reference["inventory_file"]["sha256"],
        "score": isinstance(provenance, Mapping)
        and provenance.get("candidate_score_sha256")
        == {source_label: expected_source_score_sha},
        "parquet": source_mask_manifest.get("parquet_sha256")
        == shared.sha256_file(source_mask_path),
        "mask": source_mask_manifest.get("mask_sha256") == source_mask_sha,
        "trimmed_mask": trimmed_mask_equal,
    }
    failed_mask_checks = [name for name, passed in mask_checks.items() if not passed]
    if failed_mask_checks:
        raise RuntimeError(
            f"R3 baseline native mask gate failed: {failed_mask_checks}"
        )
    source_mask_reference = {
        "view": source_view,
        "source_candidate": source_label,
        "content_sha256": source_mask_sha,
        "parquet": {
            "path": shared._display_path(source_mask_path),
            **_file_identity(source_mask_path),
        },
        "manifest": {
            "path": shared._display_path(source_mask_manifest_path),
            **_file_identity(source_mask_manifest_path),
        },
    }
    sources: dict[str, Any] = {}
    data: dict[str, Any] = {}
    for mode in modes:
        directory = (
            baseline_results_root
            / "backtests"
            / source_view
            / mode
            / source_label
        )
        marker_path = directory / "_SUCCESS.json"
        if not marker_path.is_file():
            raise RuntimeError(f"R3 baseline 缺 source marker: {marker_path}")
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        root_entries = [
            item
            for item in completed
            if isinstance(item, Mapping)
            and (item.get("view"), item.get("mode"), item.get("candidate"))
            == (source_view, mode, source_label)
        ]
        if len(root_entries) != 1 or dict(root_entries[0]) != marker:
            raise RuntimeError(f"R3 baseline root/marker 不一致: {mode}")
        if marker.get("schema_version") != 2 or marker.get("write_legacy") is not False:
            raise RuntimeError(f"R3 baseline marker schema/write_legacy 漂移: {mode}")
        identity = marker.get("run_identity")
        if not isinstance(identity, Mapping):
            raise RuntimeError(f"R3 baseline marker 缺 run_identity: {mode}")
        expected_params = shared.build_backtest_params(
            mode,
            start=source_start,
            end=source_finish,
        )
        if marker.get("params") != expected_params.to_dict() or identity.get("params") != expected_params.to_dict():
            raise RuntimeError(f"R3 baseline P13 params 漂移: {mode}")
        if _reference_free_params(expected_params) != _reference_free_params(
            build_r4_backtest_params(mode, start=source_start, end=source_finish)
        ):
            raise RuntimeError(f"R3/R4 非参考 P13 params 不一致: {mode}")
        inventory_spec, row, _reference = _inventory_score_spec(
            baseline_results_root,
            source_label,
        )
        expected_source_score_sha = shared.candidate_score_sha256(inventory_spec)
        identity_market = identity.get("market")
        identity_runtime = identity.get("runtime")
        fee = identity_runtime.get("fee") if isinstance(identity_runtime, Mapping) else None
        calendar = (
            identity_runtime.get("calendar_contract")
            if isinstance(identity_runtime, Mapping)
            else None
        )
        checks = {
            "coordinates": (
                marker.get("view"), marker.get("mode"), marker.get("candidate")
            ) == (source_view, mode, source_label),
            "score_sha": marker.get("candidate_score_sha256")
            == row.get("score_sha256")
            == expected_source_score_sha,
            "mask_sha": marker.get("mask_sha256") == source_mask_sha == identity.get("mask_sha256"),
            "start": marker.get("start") == source_start.date().isoformat(),
            "end": marker.get("end") == source_finish.date().isoformat(),
            "params_sha": marker.get("params_sha256")
            == shared.json_content_sha256(expected_params.to_dict())
            == identity.get("params_sha256"),
            "run_identity_sha": marker.get("run_identity_sha256")
            == shared.json_content_sha256(identity),
            "market": isinstance(identity_market, Mapping)
            and shared.json_content_sha256(identity_market) == expected_market_sha
            and marker.get("market_identity_sha256") == expected_market_sha,
            "runtime": isinstance(identity_runtime, Mapping)
            and marker.get("runtime_contract_sha256")
            == shared.json_content_sha256(identity_runtime),
            "fee": isinstance(fee, Mapping)
            and fee.get("single_side_cost") == float(shared.SINGLE_SIDE_COST)
            and fee.get("buy_sell_symmetric") is True
            and fee.get("stamp_tax_included") is True
            and fee.get("minimum_commission") is None,
            "calendar": isinstance(calendar, Mapping)
            and calendar.get("monthly_signal") == "exchange_calendar_month_end"
            and calendar.get("weekly_signal") == "exchange_calendar_week_end"
            and calendar.get("entry") == "next_trade_day_close",
        }
        failed = [name for name, passed in checks.items() if not passed]
        if failed:
            raise RuntimeError(f"R3 baseline source gate failed {mode}: {failed}")
        shared._validate_backtest_completion_gate(directory, expected_params)
        group_nav = pd.read_parquet(directory / "group_nav.parquet")
        if group_nav.empty or len(group_nav.columns) != 20 or not group_nav.columns.is_unique:
            raise RuntimeError(f"R3 baseline 20组产物不完整: {mode}")
        long_nav = pd.read_parquet(directory / "long_nav.parquet")
        long = shared.long_nav_series(long_nav)
        if pd.to_numeric(long, errors="coerce").dropna().empty:
            raise RuntimeError(f"R3 baseline long NAV 为空: {mode}")
        files = {
            name: _file_identity(directory / name)
            for name in shared.BACKTEST_REQUIRED_FILES
        }
        sources[mode] = {
            "execution_kind": "reused",
            "view": source_view,
            "source_view": source_view,
            "mode": mode,
            "source_candidate": source_label,
            "directory": shared._display_path(directory),
            "files": files,
        }
        data[mode] = {
            "long_nav": _reference_free_frame(long_nav).loc[:finish],
            "ic_series": pd.read_parquet(directory / "ic_series.parquet").loc[:finish],
            "coverage": pd.read_parquet(directory / "coverage.parquet").loc[:finish],
        }
    return {
        "score_reference": score_reference,
        "root_manifest": {
            "path": shared._display_path(root_manifest_path),
            "file": _file_identity(root_manifest_path),
        },
        "source_mask": source_mask_reference,
        "sources": sources,
        "data": data,
    }


def _r4_run_identity(
    *,
    candidate: shared.CandidateSpec,
    score_sha: str,
    mask: pd.DataFrame,
    params: Any,
    market_identity: Mapping[str, Any],
    runtime_identity: Mapping[str, Any],
) -> dict[str, Any]:
    params_payload = _reference_free_params(params)
    return {
        "schema_version": SCHEMA_VERSION,
        "candidate": candidate.label,
        "candidate_score_sha256": score_sha,
        "mask_sha256": shared.frame_content_sha256(mask.astype(bool)),
        "params": params_payload,
        "params_sha256": shared.json_content_sha256(params_payload),
        "market": dict(market_identity),
        "runtime": dict(runtime_identity),
        "external_reference_disabled": True,
    }


def run_r4_backtest_task(
    candidate: shared.CandidateSpec,
    *,
    view: str,
    mode: str,
    mask: pd.DataFrame,
    market: Any,
    end: pd.Timestamp | None,
    output_root: Path,
    matrix_root: Path,
    matrix_preload: dict[str, Any] | None,
    skip_existing: bool,
    max_workers: int,
    executor: ProcessPoolExecutor,
    use_running_total_optimization: bool,
    candidate_score_identity: str,
    market_identity: Mapping[str, Any],
    runtime_identity: Mapping[str, Any],
) -> dict[str, Any]:
    output_dir = output_root / "backtests" / view / mode / candidate.label
    aligned_mask = mask.astype(bool).copy()
    score = shared.load_candidate_score(candidate, end=end).reindex(
        index=aligned_mask.index,
        columns=aligned_mask.columns,
    )
    start, finish = shared.mask_active_interval(aligned_mask)
    params = build_r4_backtest_params(mode, start=start, end=finish)
    runtime = shared.runtime_execution_identity(
        base_identity=runtime_identity,
        matrix_preload=matrix_preload,
        use_running_total_optimization=use_running_total_optimization,
    )
    identity = _r4_run_identity(
        candidate=candidate,
        score_sha=candidate_score_identity,
        mask=aligned_mask,
        params=params,
        market_identity=market_identity,
        runtime_identity=runtime,
    )
    identity_sha = shared.json_content_sha256(identity)
    if skip_existing and (output_dir / "_SUCCESS.json").is_file():
        try:
            _validate_r4_completion(output_dir, params)
            existing = json.loads((output_dir / "_SUCCESS.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, RuntimeError):
            existing = None
        if (
            isinstance(existing, Mapping)
            and existing.get("execution_kind") == "new"
            and existing.get("run_identity") == identity
            and existing.get("run_identity_sha256") == identity_sha
            and not _contains_market_reference_name(json.dumps(existing, ensure_ascii=False))
        ):
            return dict(existing)

    temporary = output_dir.with_name(f".{candidate.label}.tmp-{uuid.uuid4().hex}")
    if temporary.exists():
        shutil.rmtree(temporary)
    temporary.mkdir(parents=True, exist_ok=False)
    try:
        kwargs: dict[str, Any] = {
            "target_universe": aligned_mask,
            "tradeable": market.tradeable,
            "st": market.st,
            "suspended": market.suspended,
            "listed_days": market.listed_days,
            "data_loader": market.data_loader,
            "write_legacy": False,
            "write_charts": False,
            "matrix_root": str(matrix_root),
            "matrix_preload": matrix_preload,
            "max_workers": max_workers,
            "executor": executor,
        }
        if use_running_total_optimization:
            kwargs["use_running_total_optimization"] = True
        shared.run_score_backtest(
            score.where(aligned_mask),
            temporary,
            params,
            **kwargs,
        )
        _sanitize_r4_outputs(temporary, mode=mode)
        _validate_r4_completion(temporary, params)
        marker = {
            "schema_version": SCHEMA_VERSION,
            "execution_kind": "new",
            "candidate": candidate.label,
            "view": view,
            "mode": mode,
            "start": start.date().isoformat(),
            "end": finish.date().isoformat(),
            "mask_sha256": shared.frame_content_sha256(aligned_mask),
            "params": _reference_free_params(params),
            "candidate_score_sha256": candidate_score_identity,
            "params_sha256": identity["params_sha256"],
            "runtime_contract_sha256": shared.json_content_sha256(runtime),
            "market_identity_sha256": shared.json_content_sha256(dict(market_identity)),
            "run_identity": identity,
            "run_identity_sha256": identity_sha,
            "write_legacy": False,
            "output_files": {
                name: _file_identity(temporary / name)
                for name in shared.BACKTEST_REQUIRED_FILES
                if name != "_SUCCESS.json"
            },
        }
        marker_text = json.dumps(marker, ensure_ascii=False, sort_keys=True)
        if _contains_reference_name(marker_text):
            raise RuntimeError("R4 marker 含禁用市场参考语义")
        shared.atomic_write_json(marker, temporary / "_SUCCESS.json")
        shared._commit_directory(temporary, output_dir)
        return marker
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


def _comparison_input_sources(
    comparison_inputs: Sequence[tuple[str, str, str]],
    *,
    candidate_label: str,
    source_label: str | None = None,
    source_view: str | None = None,
) -> list[dict[str, Any]]:
    return [
        {
            "comparison_coordinate": list(coordinate),
            "execution_kind": (
                "new" if coordinate[2] == candidate_label else "reused"
            ),
            **(
                {}
                if coordinate[2] == candidate_label
                else {
                    "source_coordinate": [
                        source_view or BASELINE_SOURCE_VIEW,
                        coordinate[1],
                        source_label or BASELINE_SOURCE_LABEL,
                    ]
                }
            ),
        }
        for coordinate in comparison_inputs
    ]


def aggregate_pairwise(
    *,
    output_root: Path,
    candidates: Sequence[shared.CandidateSpec],
    score_identity: Mapping[str, str],
    mask: pd.DataFrame,
    view: str,
    modes: Sequence[str],
    inventory_sha256: str,
    axis_identity: Mapping[str, Any],
    baseline_bundle: Mapping[str, Any] | None,
    source_label: str | None = None,
    source_view: str | None = None,
) -> dict[str, Any]:
    labels = tuple(candidate.label for candidate in candidates)
    executed = expected_tasks(view=view, modes=modes, labels=labels)
    executed_set = set(executed)
    comparison_inputs = expected_comparison_inputs(
        view=view,
        modes=modes,
        labels=labels,
    )
    comparison_set = set(comparison_inputs)
    expected_input_sources = _comparison_input_sources(
        comparison_inputs,
        candidate_label=labels[0],
        source_label=source_label,
        source_view=source_view,
    )
    active = _active_markers(output_root)
    if set(active) != executed_set:
        raise RuntimeError(
            "R4 _SUCCESS 坐标不完整: "
            f"actual={sorted(active)}, expected={sorted(executed_set)}"
        )
    mask_sha = shared.frame_content_sha256(mask.astype(bool))
    summaries: list[pd.DataFrame] = []
    annual: list[pd.DataFrame] = []
    coverage: list[pd.DataFrame] = []
    nav_map: dict[tuple[str, str, str], pd.Series] = {}
    nav_panel: dict[str, pd.Series] = {}
    markers: list[dict[str, Any]] = []
    for coordinate in executed:
        marker_path = active[coordinate]
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        if (marker.get("view"), marker.get("mode"), marker.get("candidate")) != coordinate:
            raise RuntimeError(f"marker 内容坐标漂移: {marker_path}")
        label = coordinate[2]
        if marker.get("candidate_score_sha256") != score_identity[label]:
            raise RuntimeError(f"marker score SHA 漂移: {coordinate}")
        if marker.get("mask_sha256") != mask_sha:
            raise RuntimeError(f"marker mask SHA 漂移: {coordinate}")
        directory = marker_path.parent
        params = build_r4_backtest_params(
            coordinate[1],
            start=marker["start"],
            end=marker["end"],
        )
        _validate_r4_completion(directory, params)
        marker = dict(marker)
        markers.append(marker)
        nav = pd.read_parquet(directory / "long_nav.parquet")
        ic = pd.read_parquet(directory / "ic_series.parquet")
        cov = pd.read_parquet(directory / "coverage.parquet")
        summaries.append(_annotate(_absolute_summary(nav, ic, cov, mode=coordinate[1]), marker))
        annual.append(_annotate(_absolute_annual(nav, ic, cov, mode=coordinate[1]), marker))
        coverage.append(_annotate(cov, marker))
        long = shared.long_nav_series(nav)
        nav_map[coordinate] = long
        nav_panel["|".join((*coordinate, "long_nav"))] = long

    candidate_label = labels[0]
    baseline_label = labels[1] if len(labels) == 2 else None
    if baseline_label is not None:
        if not isinstance(baseline_bundle, Mapping):
            raise RuntimeError("R3 baseline bundle 缺失")
        baseline_data = baseline_bundle.get("data")
        baseline_sources = baseline_bundle.get("sources")
        if not isinstance(baseline_data, Mapping) or not isinstance(baseline_sources, Mapping):
            raise RuntimeError("R3 baseline bundle schema 非法")
        for mode in modes:
            item = baseline_data.get(mode)
            if not isinstance(item, Mapping):
                raise RuntimeError(f"R3 baseline data 缺失: {mode}")
            coordinate = (view, mode, baseline_label)
            nav = item.get("long_nav")
            ic = item.get("ic_series")
            cov = item.get("coverage")
            if not isinstance(nav, pd.DataFrame) or not isinstance(ic, pd.DataFrame) or not isinstance(cov, pd.DataFrame):
                raise RuntimeError(f"R3 baseline data frame schema 非法: {mode}")
            meta = {"view": view, "mode": mode, "candidate": baseline_label}
            summaries.append(_annotate(_absolute_summary(nav, ic, cov, mode=mode), meta))
            annual.append(_annotate(_absolute_annual(nav, ic, cov, mode=mode), meta))
            coverage.append(_annotate(cov, meta))
            long = shared.long_nav_series(nav)
            nav_map[coordinate] = long
            nav_panel["|".join((*coordinate, "long_nav"))] = long

    summary_frame = pd.concat(summaries, ignore_index=True, sort=False)
    annual_frame = pd.concat(annual, ignore_index=True, sort=False)
    coverage_frame = pd.concat(coverage, ignore_index=True, sort=False)
    nav_panel_frame = pd.concat(nav_panel, axis=1).sort_index()
    if len(summary_frame) != len(comparison_inputs) or _coordinates(summary_frame) != comparison_set:
        raise RuntimeError("pairwise summary 坐标不等于比较输入全集")
    for name, frame in (("annual", annual_frame), ("coverage", coverage_frame)):
        if _coordinates(frame) != comparison_set:
            raise RuntimeError(f"pairwise {name} 坐标不等于比较输入全集")

    if baseline_label is not None:
        ratio_rows: list[pd.DataFrame] = []
        ci_rows: list[dict[str, Any]] = []
        for mode in modes:
            candidate_coordinate = (view, mode, candidate_label)
            baseline_coordinate = (view, mode, baseline_label)
            candidate_nav = nav_map[candidate_coordinate]
            baseline_nav = nav_map[baseline_coordinate]
            aligned = pd.concat(
                [candidate_nav.rename("candidate"), baseline_nav.rename("baseline")],
                axis=1,
                join="inner",
            ).dropna()
            if aligned.empty:
                raise RuntimeError(f"{mode} R4/R3 long NAV 没有共同日期")
            relative = (
                (aligned["candidate"] / aligned["candidate"].iloc[0]) / (aligned["baseline"] / aligned["baseline"].iloc[0])
            ).rename("relative_nav_ratio")
            ratio = relative.reset_index().rename(columns={relative.index.name or "index": "date"})
            ratio.insert(1, "view", view)
            ratio.insert(2, "mode", mode)
            ratio.insert(3, "candidate", candidate_label)
            ratio.insert(4, "baseline", baseline_label)
            ratio_rows.append(ratio)
            ci_rows.append(
                {
                    "view": view,
                    "mode": mode,
                    "candidate": candidate_label,
                    "baseline": baseline_label,
                    **shared.paired_daily_return_ci(candidate_nav, baseline_nav),
                }
            )

        relative_ratios = pd.concat(ratio_rows, ignore_index=True, sort=False)
        paired_ci = pd.DataFrame(ci_rows)
        pair_columns = ["view", "mode", "candidate", "baseline"]
        expected_pairs = {(view, mode, candidate_label, baseline_label) for mode in modes}
        actual_pairs = set(
            map(
                tuple,
                paired_ci[pair_columns].itertuples(index=False, name=None),
            )
        )
        ratio_pairs = set(
            map(
                tuple,
                relative_ratios[pair_columns].itertuples(index=False, name=None),
            )
        )
        if len(paired_ci) != len(expected_pairs) or actual_pairs != expected_pairs or ratio_pairs != expected_pairs:
            raise RuntimeError("pairwise relative/CI 坐标不完整")
    else:
        expected_pairs = set()

    outputs = {
        "summary.parquet": summary_frame,
        "annual.parquet": annual_frame,
        "nav_panel.parquet": nav_panel_frame,
        "coverage.parquet": coverage_frame,
    }
    if baseline_label is not None:
        outputs["relative_ratios.parquet"] = relative_ratios
        outputs["paired_daily_return_ci.parquet"] = paired_ci
    for name, frame in outputs.items():
        shared.atomic_write_parquet(frame, output_root / name)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "candidate_label": candidate_label,
        "baseline_label": baseline_label,
        "view": view,
        "modes": list(modes),
        "executed_task_count": len(executed),
        "reused_baseline_task_count": len(modes) if baseline_label is not None else 0,
        "comparison_input_count": len(comparison_inputs),
        "expected_relative_pair_count": len(expected_pairs),
        "executed_tasks": [list(item) for item in executed],
        "comparison_inputs": [list(item) for item in comparison_inputs],
        "comparison_input_sources": expected_input_sources,
        "completed_tasks": markers,
        "reused_baseline_tasks": dict(baseline_sources) if baseline_label is not None else {},
        "baseline_score_reference": dict(baseline_bundle["score_reference"]) if baseline_label is not None else None,
        "baseline_root_manifest": dict(baseline_bundle["root_manifest"]) if baseline_label is not None else None,
        "baseline_source_mask": dict(baseline_bundle["source_mask"]) if baseline_label is not None else None,
        "inventory_sha256": inventory_sha256,
        "axis_identity": dict(axis_identity),
        "mask_sha256": mask_sha,
        "score_sha256": dict(score_identity),
        "comparison_policy": {
            "primary_view": view,
            "baseline": baseline_label,
            "r4_only_execution": True,
            "r3_read_only_reuse": True,
            "external_reference_disabled": True,
            "win_thresholds": None,
            "paired_ci_is_descriptive": True,
            "paired_ci_method": "descriptive_iid_normal_95",
            "paired_ci_strict_inference": False,
        },
        "outputs": {
            name: {
                "path": shared._display_path(output_root / name),
                "sha256": shared.sha256_file(output_root / name),
                "rows": int(len(frame)),
            }
            for name, frame in outputs.items()
        },
    }
    encoded = json.dumps(manifest, ensure_ascii=False, sort_keys=True)
    if _contains_market_reference_name(encoded):
        raise RuntimeError("comparison manifest 含禁用市场参考语义")
    shared.atomic_write_json(manifest, output_root / COMPARISON_MANIFEST)
    return manifest


def validate_final_outputs(
    *,
    output_root: Path,
    candidates: Sequence[shared.CandidateSpec],
    view: str,
    modes: Sequence[str],
    baseline_results_root: Path | None,
    baseline_source_label: str | None,
    baseline_source_view: str | None,
    expected_executed_task_count: int | None = None,
    expected_reused_baseline_task_count: int | None = None,
    expected_comparison_input_count: int | None = None,
    expected_relative_pair_count: int | None = None,
) -> dict[str, Any]:
    if baseline_source_label is None:
        if baseline_source_view is not None or baseline_results_root is not None:
            raise RuntimeError("无基线模式禁止携带 baseline 源参数")
    elif baseline_source_label not in BASELINE_SOURCE_LABELS or baseline_source_view != BASELINE_SOURCE_VIEW:
        raise RuntimeError(
            "R3 只读复用源固定为 "
            f"{BASELINE_SOURCE_VIEW}/{sorted(BASELINE_SOURCE_LABELS)} 内: "
            f"{baseline_source_view}/{baseline_source_label}"
        )
    manifest_path = output_root / COMPARISON_MANIFEST
    if not manifest_path.is_file():
        raise RuntimeError(f"缺少 pairwise manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    labels = tuple(candidate.label for candidate in candidates)
    executed = expected_tasks(view=view, modes=modes, labels=labels)
    executed_set = set(executed)
    comparison_inputs = expected_comparison_inputs(
        view=view,
        modes=modes,
        labels=labels,
    )
    comparison_set = set(comparison_inputs)
    baseline_label = labels[1] if len(labels) == 2 else None
    expected_input_sources = _comparison_input_sources(
        comparison_inputs,
        candidate_label=labels[0],
        source_label=baseline_source_label,
        source_view=baseline_source_view,
    )
    expected_reused_count = len(modes) if baseline_label is not None else 0
    expected_pair_count = len(modes) if baseline_label is not None else 0
    if expected_executed_task_count is not None and len(executed) != int(expected_executed_task_count):
        raise RuntimeError(
            "R4 执行任务数不符合固定实验设计: "
            f"actual={len(executed)}, expected={expected_executed_task_count}"
        )
    if expected_reused_baseline_task_count is not None and expected_reused_count != int(expected_reused_baseline_task_count):
        raise RuntimeError("R3 复用任务数不符合固定实验设计")
    if expected_comparison_input_count is not None and len(comparison_inputs) != int(expected_comparison_input_count):
        raise RuntimeError("比较输入数不符合固定实验设计")
    if expected_relative_pair_count is not None and expected_pair_count != int(expected_relative_pair_count):
        raise RuntimeError("pairwise 请求比较数不符合固定实验设计")
    if (
        manifest.get("schema_version") != SCHEMA_VERSION
        or manifest.get("candidate_label") != labels[0]
        or manifest.get("baseline_label") != baseline_label
        or manifest.get("view") != view
        or manifest.get("modes") != list(modes)
        or manifest.get("executed_task_count") != len(executed)
        or manifest.get("reused_baseline_task_count") != expected_reused_count
        or manifest.get("comparison_input_count") != len(comparison_inputs)
        or manifest.get("expected_relative_pair_count") != expected_pair_count
        or manifest.get("executed_tasks") != [list(item) for item in executed]
        or manifest.get("comparison_inputs") != [list(item) for item in comparison_inputs]
        or manifest.get("comparison_input_sources") != expected_input_sources
    ):
        raise RuntimeError("pairwise manifest 顶层契约漂移")
    if _contains_market_reference_name(json.dumps(manifest, ensure_ascii=False, sort_keys=True)):
        raise RuntimeError("pairwise manifest 含禁用市场参考语义")

    current_score_identity = {candidate.label: shared.candidate_score_sha256(candidate) for candidate in candidates}
    if manifest.get("score_sha256") != current_score_identity:
        raise RuntimeError("pairwise 输入 score 身份已漂移")
    inventory_path = output_root / "inventory.json"
    if not inventory_path.is_file() or manifest.get("inventory_sha256") != shared.sha256_file(inventory_path):
        raise RuntimeError("pairwise inventory 身份已漂移")
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    inventory_scores = {
        item.get("label"): item.get("score_sha256")
        for item in inventory.get("candidates", [])
        if isinstance(item, Mapping)
    }
    if inventory_scores != current_score_identity:
        raise RuntimeError("pairwise inventory 的 score 身份不完整")
    inventory_lineage = {
        item.get("label"): {
            "paths": item.get("paths"),
            "metadata": item.get("metadata"),
        }
        for item in inventory.get("candidates", [])
        if isinstance(item, Mapping)
    }
    expected_lineage = {
        candidate.label: {
            "paths": [shared._display_path(path) for path in candidate.paths],
            "metadata": dict(candidate.metadata),
        }
        for candidate in candidates
    }
    if inventory_lineage != expected_lineage:
        raise RuntimeError("pairwise inventory 的路径或头宽 lineage 已漂移")

    axis_identity = manifest.get("axis_identity")
    if not isinstance(axis_identity, Mapping):
        raise RuntimeError("pairwise manifest 缺 axis_identity")
    if baseline_label is not None:
        _, current_axis_identity = validate_score_pair(
            candidates[0],
            candidates[1],
            end=(pd.Timestamp(axis_identity["end"]) if axis_identity.get("end") is not None else None),
            required_years=axis_identity.get("required_years"),
            require_identical_axis_mask=bool(axis_identity.get("require_identical_axis_mask")),
        )
    else:
        _, current_axis_identity = validate_score_single(
            candidates[0],
            end=(pd.Timestamp(axis_identity["end"]) if axis_identity.get("end") is not None else None),
            required_years=axis_identity.get("required_years"),
        )
    if dict(axis_identity) != current_axis_identity:
        raise RuntimeError("pairwise score 轴或 finite mask 身份已漂移")

    mask_path = output_root / "masks" / f"{view}.parquet"
    mask_manifest_path = mask_path.with_suffix(".manifest.json")
    if not mask_path.is_file() or not mask_manifest_path.is_file():
        raise RuntimeError("pairwise 公共 mask 或其 manifest 缺失")
    current_mask = pd.read_parquet(mask_path).astype(bool)
    current_mask_sha = shared.frame_content_sha256(current_mask)
    mask_manifest = json.loads(mask_manifest_path.read_text(encoding="utf-8"))
    if (
        manifest.get("mask_sha256") != current_mask_sha
        or mask_manifest.get("mask_sha256") != current_mask_sha
        or mask_manifest.get("parquet_sha256") != shared.sha256_file(mask_path)
        or mask_manifest.get("view") != view
        or mask_manifest.get("candidate_labels") != list(labels)
    ):
        raise RuntimeError("pairwise 公共 mask 身份已漂移")

    completed = manifest.get("completed_tasks")
    if not isinstance(completed, list) or len(completed) != len(executed):
        raise RuntimeError("pairwise completed_tasks 数量不完整")
    completed_set = {
        (item.get("view"), item.get("mode"), item.get("candidate")) for item in completed if isinstance(item, Mapping)
    }
    if completed_set != executed_set:
        raise RuntimeError("pairwise completed_tasks 坐标不完整")
    active = _active_markers(output_root)
    if set(active) != executed_set:
        raise RuntimeError("R4 active _SUCCESS 坐标不完整")
    completed_by_coordinate = {(item["view"], item["mode"], item["candidate"]): item for item in completed}
    current_runtime = _driver_runtime_identity(
        view=view,
        modes=modes,
        require_identical_axis_mask=bool(axis_identity.get("require_identical_axis_mask")),
        baseline_source_label=baseline_source_label,
        baseline_source_view=baseline_source_view,
    )
    for coordinate, marker_path in active.items():
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        if marker != completed_by_coordinate[coordinate]:
            raise RuntimeError(f"pairwise marker 与 manifest 不一致: {coordinate}")
        if (
            marker.get("candidate_score_sha256") != current_score_identity[coordinate[2]]
            or marker.get("mask_sha256") != current_mask_sha
        ):
            raise RuntimeError(f"pairwise marker 输入身份漂移: {coordinate}")
        runtime = marker.get("run_identity", {}).get("runtime")
        if not isinstance(runtime, Mapping) or any(runtime.get(key) != value for key, value in current_runtime.items()):
            raise RuntimeError(f"pairwise marker runtime 契约漂移: {coordinate}")
        params = build_r4_backtest_params(coordinate[1], start=marker["start"], end=marker["end"])
        _validate_r4_completion(marker_path.parent, params)
        if marker.get("execution_kind") != "new":
            raise RuntimeError(f"R4 marker execution_kind 漂移: {coordinate}")
        expected_output_files = {
            name: _file_identity(marker_path.parent / name)
            for name in shared.BACKTEST_REQUIRED_FILES
            if name != "_SUCCESS.json"
        }
        if marker.get("output_files") != expected_output_files:
            raise RuntimeError(f"R4 marker output file 身份漂移: {coordinate}")
        if _contains_market_reference_name(json.dumps(marker, ensure_ascii=False, sort_keys=True)):
            raise RuntimeError(f"R4 marker 含禁用市场参考语义: {coordinate}")

    market_identity = completed[0].get("run_identity", {}).get("market")
    if not isinstance(market_identity, Mapping):
        raise RuntimeError("R4 marker 缺 market identity")
    if baseline_label is not None:
        baseline_bundle = _validate_baseline_sources(
            baseline=candidates[1],
            baseline_results_root=baseline_results_root,
            source_label=baseline_source_label,
            source_view=baseline_source_view,
            modes=modes,
            mask=current_mask,
            market_identity=market_identity,
            end=(pd.Timestamp(axis_identity["end"]) if axis_identity.get("end") else None),
        )
        if (
            manifest.get("reused_baseline_tasks") != baseline_bundle["sources"]
            or manifest.get("baseline_score_reference") != baseline_bundle["score_reference"]
            or manifest.get("baseline_root_manifest") != baseline_bundle["root_manifest"]
            or manifest.get("baseline_source_mask") != baseline_bundle["source_mask"]
        ):
            raise RuntimeError("R3 只读源文件身份已漂移")
    else:
        if (
            manifest.get("reused_baseline_tasks") not in (None, {})
            or manifest.get("baseline_score_reference") is not None
            or manifest.get("baseline_root_manifest") is not None
            or manifest.get("baseline_source_mask") is not None
        ):
            raise RuntimeError("无基线 manifest 残留 R3 复用字段")

    expected_output_names = tuple(
        name
        for name in OUTPUT_FILES
        if baseline_label is not None
        or name not in ("relative_ratios.parquet", "paired_daily_return_ci.parquet")
    )
    for name in expected_output_names:
        path = output_root / name
        entry = manifest.get("outputs", {}).get(name)
        if not path.is_file() or not isinstance(entry, Mapping) or entry.get("sha256") != shared.sha256_file(path):
            raise RuntimeError(f"pairwise output 身份漂移: {name}")
        if entry.get("rows") != len(pd.read_parquet(path)):
            raise RuntimeError(f"pairwise output 行数漂移: {name}")
    summary = pd.read_parquet(output_root / "summary.parquet")
    annual = pd.read_parquet(output_root / "annual.parquet")
    coverage = pd.read_parquet(output_root / "coverage.parquet")
    if len(summary) != len(comparison_inputs) or _coordinates(summary) != comparison_set:
        raise RuntimeError("pairwise summary 最终门失败")
    for name, frame in (("annual", annual), ("coverage", coverage)):
        if _coordinates(frame) != comparison_set:
            raise RuntimeError(f"pairwise {name} 最终坐标不完整")
    for frame_name, frame in (("summary", summary), ("annual", annual)):
        forbidden = [str(column) for column in frame.columns if _contains_reference_name(column)]
        if forbidden:
            raise RuntimeError(f"{frame_name} 残留市场参考列: {forbidden}")
    nav_panel = pd.read_parquet(output_root / "nav_panel.parquet")
    expected_nav_columns = {
        "|".join((view, mode, label, "long_nav"))
        for mode in modes
        for label in labels
    }
    if set(map(str, nav_panel.columns)) != expected_nav_columns:
        raise RuntimeError("nav_panel 必须每个 mode 恰好包含各 label 的 long NAV")
    if baseline_label is not None:
        paired = pd.read_parquet(output_root / "paired_daily_return_ci.parquet")
        relative = pd.read_parquet(output_root / "relative_ratios.parquet")
        pair_columns = ["view", "mode", "candidate", "baseline"]
        expected_pairs = {(view, mode, labels[0], labels[1]) for mode in modes}
        for name, frame in (("paired CI", paired), ("relative ratios", relative)):
            if not set(pair_columns).issubset(frame.columns):
                raise RuntimeError(f"{name} 缺比较坐标列")
            actual = set(
                map(
                    tuple,
                    frame[pair_columns].itertuples(index=False, name=None),
                )
            )
            if actual != expected_pairs:
                raise RuntimeError(f"{name} 比较坐标不完整")
    else:
        expected_pairs = set()
    transient = [
        str(path.relative_to(output_root))
        for path in output_root.rglob("*")
        if _is_transient(path.relative_to(output_root).parts)
    ]
    if transient:
        raise RuntimeError(f"pairwise 存在未提交临时路径: {transient[:10]}")
    return {
        "executed_tasks": len(executed),
        "reused_baseline_tasks": expected_reused_count,
        "comparison_inputs": len(comparison_inputs),
        "relative_pairs": len(expected_pairs),
        "summary_rows": len(summary),
        "manifest": shared._display_path(manifest_path),
    }


def run_pairwise(args: argparse.Namespace) -> dict[str, Any]:
    modes = _parse_modes(args.modes)
    required_years = _parse_years(args.required_years)
    end = pd.Timestamp(args.end) if args.end else None
    candidates = candidate_specs(
        candidate_label=args.candidate_label,
        candidate_score=args.candidate_score,
        baseline_label=args.baseline_label,
        baseline_score=args.baseline_score,
        candidate_variant=args.candidate_variant,
        candidate_alpha_dim=args.candidate_alpha_dim,
        candidate_risk_dim=args.candidate_risk_dim,
        baseline_variant=args.baseline_variant,
        baseline_alpha_dim=args.baseline_alpha_dim,
        baseline_risk_dim=args.baseline_risk_dim,
    )
    output_root = _path(args.output_root)
    baseline_results_root = _path(args.baseline_results_root) if args.baseline_results_root else None
    baseline_source_label = args.baseline_source_label or None
    baseline_source_view = args.baseline_source_view or None
    if len(candidates) == 2:
        if baseline_source_label is None:
            baseline_source_label = BASELINE_SOURCE_LABEL
        if baseline_source_view is None:
            baseline_source_view = BASELINE_SOURCE_VIEW
    if baseline_source_label is None:
        if baseline_source_view is not None or baseline_results_root is not None:
            raise RuntimeError("无基线模式禁止携带 baseline 源参数")
    elif baseline_source_label not in BASELINE_SOURCE_LABELS or baseline_source_view != BASELINE_SOURCE_VIEW:
        raise RuntimeError(
            "R3 只读复用源固定为 "
            f"{BASELINE_SOURCE_VIEW}/{sorted(BASELINE_SOURCE_LABELS)} 内: "
            f"{baseline_source_view}/{baseline_source_label}"
        )
    if (baseline_source_label is None) != (len(candidates) == 1):
        raise RuntimeError("candidate_specs 与 baseline 源参数不一致")
    output_root.mkdir(parents=True, exist_ok=True)
    if args.validate_only:
        return validate_final_outputs(
            output_root=output_root,
            candidates=candidates,
            view=args.view,
            modes=modes,
            baseline_results_root=baseline_results_root,
            baseline_source_label=baseline_source_label,
            baseline_source_view=baseline_source_view,
            expected_executed_task_count=args.expected_executed_task_count,
            expected_reused_baseline_task_count=args.expected_reused_baseline_task_count,
            expected_comparison_input_count=args.expected_comparison_input_count,
            expected_relative_pair_count=args.expected_relative_pair_count,
        )

    requested_tasks = expected_tasks(
        view=args.view,
        modes=modes,
        labels=[candidate.label for candidate in candidates],
    )
    comparison_inputs = expected_comparison_inputs(
        view=args.view,
        modes=modes,
        labels=[candidate.label for candidate in candidates],
    )
    baseline_label = candidates[1].label if len(candidates) == 2 else None
    expected_reused_count = len(modes) if baseline_label is not None else 0
    expected_pair_count = len(modes) if baseline_label is not None else 0
    if (
        args.expected_executed_task_count is not None
        and len(requested_tasks) != int(args.expected_executed_task_count)
    ):
        raise RuntimeError(
            "R4 执行任务数不符合固定实验设计: "
            f"actual={len(requested_tasks)}, expected={args.expected_executed_task_count}"
        )
    if (
        args.expected_reused_baseline_task_count is not None
        and expected_reused_count != int(args.expected_reused_baseline_task_count)
    ):
        raise RuntimeError("R3 复用任务数不符合固定实验设计")
    if (
        args.expected_comparison_input_count is not None
        and len(comparison_inputs) != int(args.expected_comparison_input_count)
    ):
        raise RuntimeError("比较输入数不符合固定实验设计")
    if args.expected_relative_pair_count is not None and expected_pair_count != int(args.expected_relative_pair_count):
        raise RuntimeError(
            f"pairwise 请求比较数不符合固定实验设计: actual={expected_pair_count}, expected={args.expected_relative_pair_count}"
        )

    if baseline_label is not None:
        scores, axis_identity = validate_score_pair(
            candidates[0],
            candidates[1],
            end=end,
            required_years=required_years,
            require_identical_axis_mask=args.require_identical_axis_mask,
        )
    else:
        scores, axis_identity = validate_score_single(
            candidates[0],
            end=end,
            required_years=required_years,
        )
    score_identity = {candidate.label: shared.candidate_score_sha256(candidate) for candidate in candidates}
    inventory = _inventory_payload(
        candidates=candidates,
        score_identity=score_identity,
        axis_identity=axis_identity,
        view=args.view,
        modes=modes,
    )
    inventory_path = shared.atomic_write_json(inventory, output_root / "inventory.json")

    candidate_frame = scores[candidates[0].label]
    if baseline_label is not None:
        common_index = (
            candidate_frame.index.intersection(scores[baseline_label].index, sort=False).sort_values()
        )
        common_columns = pd.Index(
            sorted(candidate_frame.columns.intersection(scores[baseline_label].columns, sort=False))
        )
    else:
        common_index = pd.DatetimeIndex(candidate_frame.index).sort_values()
        common_columns = pd.Index(sorted(candidate_frame.columns))
    preload: shared.R3MatrixPreload | None = None
    try:
        if args.preload_parent is not None:
            preload = shared.build_r3_matrix_preload(
                matrix_root=_path(args.matrix_root),
                preload_parent=args.preload_parent,
            )
        market = shared.load_market_data(
            matrix_root=_path(args.matrix_root),
            start=pd.Timestamp(common_index.min()),
            end=pd.Timestamp(common_index.max()),
            symbols=list(common_columns),
            preload_bundle=preload.bundle if preload is not None else None,
        )
        mask = shared.build_fair_mask(
            scores,
            market.all_market,
            market.listed_days,
            market.st,
            market.suspended,
            market.tradeable,
        )
        mask_path = output_root / "masks" / f"{args.view}.parquet"
        mask_manifest = shared.persist_mask(
            mask,
            mask_path,
            candidate_labels=[candidate.label for candidate in candidates],
            view=args.view,
            provenance={
                "inventory_sha256": shared.sha256_file(inventory_path),
                "score_sha256": score_identity,
                "axis_identity": axis_identity,
            },
        )
        shared.atomic_write_json(
            {
                "schema_version": SCHEMA_VERSION,
                "view": args.view,
                "candidate_labels": [candidate.label for candidate in candidates],
                "mask": mask_manifest,
            },
            output_root / "masks" / "manifest.json",
        )

        worker_count = int(args.max_workers or max(1, (os.cpu_count() or 4) - 2))
        task_workers = int(args.task_workers)
        if worker_count < 1 or task_workers < 1:
            raise ValueError("max-workers/task-workers 必须 >= 1")
        task_matrix = expected_tasks(
            view=args.view,
            modes=modes,
            labels=[candidate.label for candidate in candidates],
        )
        by_label = {candidate.label: candidate for candidate in candidates}
        runtime_identity = _driver_runtime_identity(
            view=args.view,
            modes=modes,
            require_identical_axis_mask=args.require_identical_axis_mask,
            baseline_source_label=baseline_source_label,
            baseline_source_view=baseline_source_view,
        )
        market_identity = shared.market_data_identity(market)
        preload_spec = preload.spec if preload is not None else None
        if baseline_label is not None:
            baseline_bundle: Mapping[str, Any] | None = _validate_baseline_sources(
                baseline=candidates[1],
                baseline_results_root=baseline_results_root,
                source_label=baseline_source_label,
                source_view=baseline_source_view,
                modes=modes,
                mask=mask,
                market_identity=market_identity,
                end=end,
            )
        else:
            baseline_bundle = None

        def execute(coordinate: tuple[str, str, str], executor):
            view, mode, label = coordinate
            if label != candidates[0].label:
                raise RuntimeError(f"scheduler 禁止执行 R3 baseline: {coordinate}")
            return run_r4_backtest_task(
                by_label[label],
                view=view,
                mode=mode,
                mask=mask,
                market=market,
                end=end,
                output_root=output_root,
                matrix_root=_path(args.matrix_root),
                matrix_preload=preload_spec,
                skip_existing=args.skip_existing,
                max_workers=worker_count,
                executor=executor,
                use_running_total_optimization=(args.use_running_total_optimization),
                candidate_score_identity=score_identity[label],
                market_identity=market_identity,
                runtime_identity=runtime_identity,
            )

        markers: dict[tuple[str, str, str], dict[str, Any]] = {}
        with ProcessPoolExecutor(
            max_workers=worker_count,
            max_tasks_per_child=1,
            mp_context=multiprocessing.get_context("spawn"),
        ) as process_pool:
            with ThreadPoolExecutor(max_workers=task_workers) as task_pool:
                futures = {
                    task_pool.submit(
                        execute,
                        coordinate,
                        process_pool,
                    ): coordinate
                    for coordinate in task_matrix
                }
                for future in as_completed(futures):
                    coordinate = futures[future]
                    markers[coordinate] = future.result()
        if set(markers) != set(task_matrix):
            raise RuntimeError("pairwise task scheduler 未返回完整坐标")

        manifest = aggregate_pairwise(
            output_root=output_root,
            candidates=candidates,
            score_identity=score_identity,
            mask=mask,
            view=args.view,
            modes=modes,
            inventory_sha256=shared.sha256_file(inventory_path),
            axis_identity=axis_identity,
            baseline_bundle=baseline_bundle,
            source_label=baseline_source_label,
            source_view=baseline_source_view,
        )
        validate_final_outputs(
            output_root=output_root,
            candidates=candidates,
            view=args.view,
            modes=modes,
            baseline_results_root=baseline_results_root,
            baseline_source_label=baseline_source_label,
            baseline_source_view=baseline_source_view,
            expected_executed_task_count=args.expected_executed_task_count,
            expected_reused_baseline_task_count=args.expected_reused_baseline_task_count,
            expected_comparison_input_count=args.expected_comparison_input_count,
            expected_relative_pair_count=args.expected_relative_pair_count,
        )
        return manifest
    finally:
        if preload is not None:
            preload.cleanup()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-label", required=True)
    parser.add_argument("--candidate-score", required=True)
    parser.add_argument("--candidate-variant", default=None)
    parser.add_argument("--candidate-alpha-dim", type=int, default=None)
    parser.add_argument("--candidate-risk-dim", type=int, default=None)
    parser.add_argument("--baseline-label", default=None)
    parser.add_argument("--baseline-score", default=None)
    parser.add_argument("--baseline-variant", default=None)
    parser.add_argument("--baseline-alpha-dim", type=int, default=None)
    parser.add_argument("--baseline-risk-dim", type=int, default=None)
    parser.add_argument("--baseline-results-root", default=None)
    parser.add_argument("--baseline-source-label", default=None)
    parser.add_argument("--baseline-source-view", default=None)
    parser.add_argument(
        "--no-baseline",
        action="store_true",
        help="R4-only 模式: 无 R3 复用基线 (SPEC §7.1B short 树)",
    )
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--matrix-root", default=str(shared.PROJECT_ROOT / ".data/matrix"))
    parser.add_argument("--view", default=DEFAULT_VIEW)
    parser.add_argument("--modes", default=",".join(DEFAULT_MODES))
    parser.add_argument("--required-years", default=None)
    parser.add_argument("--end", default=None)
    parser.add_argument("--require-identical-axis-mask", action="store_true")
    parser.add_argument("--max-workers", type=int, default=None)
    parser.add_argument("--task-workers", type=int, default=2)
    parser.add_argument("--preload-parent", default=None)
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument("--use-running-total-optimization", action="store_true")
    parser.add_argument("--expected-executed-task-count", type=int, default=None)
    parser.add_argument("--expected-reused-baseline-task-count", type=int, default=None)
    parser.add_argument("--expected-comparison-input-count", type=int, default=None)
    parser.add_argument("--expected-relative-pair-count", type=int, default=None)
    parser.add_argument("--validate-only", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.no_baseline:
        conflicts = [
            name
            for name in (
                "baseline_label",
                "baseline_score",
                "baseline_variant",
                "baseline_alpha_dim",
                "baseline_risk_dim",
                "baseline_results_root",
                "baseline_source_label",
                "baseline_source_view",
            )
            if getattr(args, name) is not None
        ]
        if conflicts:
            raise SystemExit(f"--no-baseline 与 baseline 参数互斥: {conflicts}")
    else:
        if not args.baseline_label or not args.baseline_score or not args.baseline_results_root:
            raise SystemExit("baseline 模式必须提供 --baseline-label/--baseline-score/--baseline-results-root")
    result = run_pairwise(args)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
