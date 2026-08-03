"""专业短语抽取、评价与词典资产的只读 Web 访问层。"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from quant_core.runtime.paths import data_root

PHRASE_CACHE_DIR = (
    data_root()
    / "cache"
    / "panyue_agent_market_research_training_phrases"
)


def _root(phrase_dir: Path | None) -> Path:
    return (phrase_dir or PHRASE_CACHE_DIR).resolve()


def _clean(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        try:
            return value.item()
        except (TypeError, ValueError):
            pass
    return value


def _json_value(value: Any, default: Any) -> Any:
    cleaned = _clean(value)
    if cleaned in (None, ""):
        return default
    if isinstance(cleaned, (dict, list)):
        return cleaned
    try:
        return json.loads(str(cleaned))
    except json.JSONDecodeError:
        return default


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


@lru_cache(maxsize=12)
def _load_frame_cached(path_text: str, mtime_ns: int) -> pd.DataFrame:
    del mtime_ns
    return pd.read_parquet(path_text)


def _load_frame(path: Path, *, required: bool = True) -> pd.DataFrame:
    if not path.exists():
        if required:
            raise FileNotFoundError(f"专业短语产物不存在: {path}")
        return pd.DataFrame()
    return _load_frame_cached(str(path), path.stat().st_mtime_ns)


def _extraction_checkpoint_progress(
    root: Path,
    *,
    batch_ids: set[str] | None = None,
) -> dict[str, Any]:
    """统计候选抽取 checkpoint；可限定为初始批次进度口径。"""
    checkpoint_root = root / "checkpoints"
    progress: dict[str, Any] = {
        "total": 0,
        "valid": 0,
        "failed": 0,
        "unknown": 0,
        "provider_retry_batches": 0,
        "schema_retry_batches": 0,
        "models": {},
    }
    if not checkpoint_root.exists():
        return progress
    records_by_batch: dict[str, list[dict[str, Any]]] = {}
    provider_retry_ids: set[str] = set()
    schema_retry_ids: set[str] = set()
    for model_dir in sorted(checkpoint_root.iterdir()):
        if not model_dir.is_dir() or model_dir.name in {"evaluate", "describe"}:
            continue
        model_counts = {"total": 0, "valid": 0, "failed": 0, "unknown": 0}
        for path in model_dir.glob("*.json"):
            record = _read_json(path)
            batch_id = str(record.get("batch_id") or path.stem)
            if batch_ids is not None and batch_id not in batch_ids:
                continue
            status = str(record.get("status") or "unknown")
            bucket = status if status in {"valid", "failed"} else "unknown"
            model_counts["total"] += 1
            model_counts[bucket] += 1
            records_by_batch.setdefault(batch_id, []).append(record)
            attempts = record.get("attempts")
            if not isinstance(attempts, list):
                attempts = []
            if any(
                isinstance(attempt, dict)
                and not bool(attempt.get("provider_ok", False))
                for attempt in attempts
            ):
                provider_retry_ids.add(batch_id)
            if any(
                isinstance(attempt, dict)
                and bool(attempt.get("provider_ok", False))
                and bool(
                    attempt.get("errors")
                    or (
                        attempt.get("kind") == "schema"
                        and attempt.get("error")
                    )
                )
                for attempt in attempts
            ):
                schema_retry_ids.add(batch_id)
        progress["models"][model_dir.name] = model_counts
    progress["total"] = len(records_by_batch)
    for records in records_by_batch.values():
        statuses = {str(record.get("status") or "unknown") for record in records}
        if "valid" in statuses:
            progress["valid"] += 1
        elif "failed" in statuses:
            progress["failed"] += 1
        else:
            progress["unknown"] += 1
    progress["provider_retry_batches"] = len(provider_retry_ids)
    progress["schema_retry_batches"] = len(schema_retry_ids)
    return progress


def _decision_family(value: Any) -> str:
    decision = str(_clean(value) or "")
    if decision.startswith("accepted"):
        return "accepted"
    if decision.startswith("borderline"):
        return "borderline"
    return "rejected" if decision == "rejected" else "unknown"


def _display_row(row: dict[str, Any]) -> dict[str, Any]:
    result = {key: _clean(value) for key, value in row.items()}
    for column, target, default in (
        ("surface_forms_json", "surface_forms", []),
        ("categories_predicted_json", "categories_predicted", []),
        ("evidence_json", "evidence", []),
        ("source_occurrence_ids_json", "source_occurrence_ids", []),
    ):
        if column in result:
            result[target] = _json_value(result.pop(column), default)
    result["decision_family"] = _decision_family(result.get("asset_decision"))
    for column in (
        "document_count",
        "author_count",
        "occurrence_count",
        "pit_blocked_occurrence_count",
    ):
        if result.get(column) is not None:
            result[column] = int(result[column])
    return result


def phrase_summary(*, phrase_dir: Path | None = None) -> dict[str, Any]:
    root = _root(phrase_dir)
    if not root.exists():
        raise FileNotFoundError(f"专业短语 cache 不存在: {root}")
    run_state = _read_json(root / "run_state.json")
    run_metrics = _read_json(root / "run_metrics.json")
    asset_state = _read_json(root / "asset_run_state.json")
    asset_metrics = _read_json(root / "asset_metrics.json")

    manifest = _load_frame(root / "document_manifest.parquet", required=False)
    initial_batches = _load_frame(root / "initial_batch_plan.parquet", required=False)
    occurrences = _load_frame(root / "candidate_occurrence.parquet", required=False)
    groups = _load_frame(root / "phrase_groups.parquet", required=False)
    assets = _load_frame(root / "professional_phrase_assets.parquet", required=False)
    initial_batch_ids = (
        set(initial_batches["batch_id"].fillna("").astype(str))
        if not initial_batches.empty and "batch_id" in initial_batches
        else None
    )
    checkpoint_progress = _extraction_checkpoint_progress(
        root,
        batch_ids=initial_batch_ids,
    )
    decisions = (
        assets["asset_decision"].fillna("").astype(str).value_counts().to_dict()
        if not assets.empty and "asset_decision" in assets
        else {}
    )
    return {
        "extraction_status": run_state.get("status", "not_started"),
        "asset_status": asset_state.get("status", "not_started"),
        "pipeline_version": run_state.get("pipeline_version")
        or run_metrics.get("pipeline_version"),
        "model": run_state.get("model") or run_metrics.get("model"),
        "fallback_model": run_state.get("fallback_model")
        or run_metrics.get("fallback_model"),
        "selected_documents": int(
            run_state.get("selected_documents")
            or (
                manifest.get("selected_for_run", pd.Series(dtype=bool))
                .fillna(False)
                .astype(bool)
                .sum()
            )
        ),
        "missing_content": int(
            (
                manifest.get("coverage_status", pd.Series(dtype=str))
                .fillna("")
                .eq("missing_content")
                .sum()
            )
        ),
        "initial_batches": int(
            run_state.get("initial_batches") or len(initial_batches)
        ),
        # 兼容前端既有字段：checkpoint_count 专指有效抽取 checkpoint。
        "checkpoint_count": checkpoint_progress["valid"],
        "checkpoint_total_count": checkpoint_progress["total"],
        "checkpoint_failed_count": checkpoint_progress["failed"],
        "checkpoint_unknown_count": checkpoint_progress["unknown"],
        "checkpoint_provider_retry_batches": checkpoint_progress[
            "provider_retry_batches"
        ],
        "checkpoint_schema_retry_batches": checkpoint_progress[
            "schema_retry_batches"
        ],
        "checkpoint_models": checkpoint_progress["models"],
        "candidate_occurrences": int(
            asset_state.get("candidate_occurrences")
            or asset_metrics.get("candidate_occurrences")
            or run_metrics.get("candidate_occurrences")
            or len(occurrences)
        ),
        "phrase_groups": int(asset_metrics.get("phrase_groups") or len(groups)),
        "phrase_assets": len(assets),
        "accepted": int(
            sum(
                count
                for decision, count in decisions.items()
                if str(decision).startswith("accepted")
            )
        ),
        "borderline": int(
            sum(
                count
                for decision, count in decisions.items()
                if str(decision).startswith("borderline")
            )
        ),
        "rejected": int(decisions.get("rejected", 0)),
        "failed_batches": int(run_metrics.get("failed_batches", 0)),
        "unresolved_saturated_batches": len(
            run_metrics.get("unresolved_saturated_batches", [])
        ),
        "started_at": run_state.get("started_at"),
        "completed_at": asset_metrics.get("completed_at")
        or run_metrics.get("completed_at"),
    }


def list_professional_phrases(
    *,
    decision: Literal[
        "all", "accepted", "borderline", "rejected"
    ] = "all",
    phrase_type: Literal[
        "all", "alias", "expression", "jargon", "reject"
    ] = "all",
    support_state: str = "",
    query: str = "",
    page: int = 1,
    page_size: int = 30,
    phrase_dir: Path | None = None,
) -> dict[str, Any]:
    root = _root(phrase_dir)
    path = root / "professional_phrase_assets.parquet"
    frame = _load_frame(path).copy()
    for column in (
        "normalized_phrase",
        "asset_decision",
        "phrase_type",
        "support_state",
        "meaning_in_context",
        "use_when",
        "do_not_use_when",
        "evaluation_reason",
    ):
        if column not in frame:
            frame[column] = ""
        frame[column] = frame[column].fillna("").astype(str)
    frame["decision_family"] = frame["asset_decision"].map(_decision_family)
    support_states = sorted(
        value for value in frame["support_state"].unique() if value
    )
    if decision != "all":
        frame = frame.loc[frame["decision_family"].eq(decision)]
    if phrase_type != "all":
        frame = frame.loc[frame["phrase_type"].eq(phrase_type)]
    if support_state:
        frame = frame.loc[frame["support_state"].eq(support_state)]
    normalized_query = query.strip().casefold()
    if normalized_query:
        mask = pd.Series(False, index=frame.index)
        for column in (
            "normalized_phrase",
            "meaning_in_context",
            "use_when",
            "do_not_use_when",
            "evaluation_reason",
        ):
            mask |= frame[column].str.casefold().str.contains(
                normalized_query, regex=False, na=False
            )
        frame = frame.loc[mask]
    family_order = {"accepted": 0, "borderline": 1, "rejected": 2, "unknown": 3}
    frame["_decision_order"] = frame["decision_family"].map(family_order).fillna(3)
    frame = frame.sort_values(
        [
            "_decision_order",
            "document_count",
            "author_count",
            "normalized_phrase",
        ],
        ascending=[True, False, False, True],
        kind="mergesort",
    )
    total = len(frame)
    start = (page - 1) * page_size
    items = [
        _display_row(row)
        for row in frame.iloc[start : start + page_size]
        .drop(columns=["_decision_order"], errors="ignore")
        .to_dict(orient="records")
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "facets": {"support_states": support_states},
    }


def get_professional_phrase(
    phrase_id: str, *, phrase_dir: Path | None = None
) -> dict[str, Any]:
    path = _root(phrase_dir) / "professional_phrase_assets.parquet"
    frame = _load_frame(path)
    if "phrase_id" not in frame:
        raise KeyError(phrase_id)
    matched = frame.loc[frame["phrase_id"].astype(str).eq(phrase_id)]
    if matched.empty:
        raise KeyError(phrase_id)
    return _display_row(matched.iloc[0].to_dict())
