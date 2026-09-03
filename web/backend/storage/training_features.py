"""A股报告训练标签与扁平特征集的只读 Web 访问层。"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import pandas as pd
import pyarrow.dataset as ds

from quant_core.runtime.paths import data_root

FEATURE_CACHE_DIR = (
    data_root()
    / "cache"
    / "panyue_corpus_agent_market_research_training_features"
)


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


def _root(feature_dir: Path | None) -> Path:
    return (feature_dir or FEATURE_CACHE_DIR).resolve()


@lru_cache(maxsize=4)
def _load_frame_cached(path_text: str, mtime_ns: int) -> pd.DataFrame:
    del mtime_ns
    return pd.read_parquet(path_text)


def _load_frame(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"训练特征产物不存在: {path}")
    return _load_frame_cached(str(path), path.stat().st_mtime_ns)


def _display_row(row: dict[str, Any]) -> dict[str, Any]:
    result = {key: _clean(value) for key, value in row.items()}
    for column, target in (
        ("report_types_json", "report_types"),
        ("quality_flags_json", "quality_flags"),
        ("topics_json", "topics"),
        ("regime_tags_json", "regime_tags"),
    ):
        result[target] = _json_value(result.pop(column, ""), [])
    result["sample_rank"] = (
        int(result["sample_rank"]) if result.get("sample_rank") is not None else None
    )
    return result


def feature_summary(*, feature_dir: Path | None = None) -> dict[str, Any]:
    path = _root(feature_dir) / "feature_build_summary.parquet"
    frame = _load_frame(path)
    if frame.empty:
        raise FileNotFoundError(f"训练特征摘要为空: {path}")
    return {key: _clean(value) for key, value in frame.iloc[0].to_dict().items()}


def list_training_features(
    *,
    status: Literal["all", "valid", "failed", "pending"] = "all",
    selected: Literal["all", "selected", "unselected"] = "all",
    publish_year: int | None = None,
    report_type: str = "",
    query: str = "",
    page: int = 1,
    page_size: int = 30,
    feature_dir: Path | None = None,
) -> dict[str, Any]:
    path = _root(feature_dir) / "feature_replay_index.parquet"
    frame = _load_frame(path).copy()
    for column in (
        "title",
        "summary",
        "topics_json",
        "regime_tags_json",
        "primary_conflict_id",
        "label_error",
        "primary_report_type",
    ):
        frame[column] = frame[column].fillna("").astype(str)
    available_years = sorted(
        (
            int(value)
            for value in pd.to_numeric(
                frame["publish_year"], errors="coerce"
            ).dropna().unique()
        ),
        reverse=True,
    )
    available_types = sorted(
        value for value in frame["primary_report_type"].unique() if value
    )
    filtered = frame
    if status != "all":
        filtered = filtered.loc[filtered["status"].eq(status)]
    if selected == "selected":
        filtered = filtered.loc[filtered["selected"].eq(True)]
    elif selected == "unselected":
        filtered = filtered.loc[filtered["selected"].eq(False)]
    if publish_year is not None:
        filtered = filtered.loc[
            pd.to_numeric(filtered["publish_year"], errors="coerce").eq(publish_year)
        ]
    if report_type:
        filtered = filtered.loc[filtered["primary_report_type"].eq(report_type)]
    normalized_query = query.strip().casefold()
    if normalized_query:
        mask = pd.Series(False, index=filtered.index)
        for column in (
            "title",
            "summary",
            "topics_json",
            "regime_tags_json",
            "primary_conflict_id",
            "label_error",
        ):
            mask |= filtered[column].str.casefold().str.contains(
                normalized_query, regex=False, na=False
            )
        filtered = filtered.loc[mask]
    filtered = filtered.sort_values(
        ["selected", "sample_rank", "publish_ts", "document_id"],
        ascending=[False, True, False, True],
        na_position="last",
    )
    total = len(filtered)
    start = (page - 1) * page_size
    items = [
        _display_row(row)
        for row in filtered.iloc[start : start + page_size].to_dict(orient="records")
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "facets": {
            "publish_years": available_years,
            "report_types": available_types,
        },
    }


def _rows(
    root: Path,
    name: str,
    document_id: str,
    columns: list[str] | None = None,
) -> list[dict[str, Any]]:
    path = root / f"{name}.parquet"
    if not path.exists():
        raise FileNotFoundError(path)
    table = ds.dataset(path, format="parquet").to_table(
        columns=columns,
        filter=ds.field("document_id") == document_id,
    )
    return [
        {key: _clean(value) for key, value in row.items()}
        for row in table.to_pylist()
    ]


def get_training_feature(
    document_id: str, *, feature_dir: Path | None = None
) -> dict[str, Any]:
    root = _root(feature_dir)
    index_rows = _rows(root, "feature_replay_index", document_id)
    if not index_rows:
        raise KeyError(document_id)
    index = _display_row(index_rows[0])
    pack_rows = _rows(
        root,
        "feature_packs",
        document_id,
        [
            "document_id",
            "status",
            "attempts",
            "analysis",
            "feature_pack_json",
            "error",
            "labeled_at",
            "qoder_model",
            "prompt_version",
            "extractor_version",
        ],
    )
    pack_row = pack_rows[0] if pack_rows else {}
    feature_pack = _json_value(pack_row.pop("feature_pack_json", ""), {})

    table_columns = {
        "meta_documents": None,
        "evidence_items": [
            "document_id",
            "evidence_id",
            "surface_text",
            "standardized_concept",
            "indicator",
            "source",
            "time_range_json",
            "frequency",
            "value_or_direction_json",
            "comparison_basis",
            "evidence_role",
            "source_span_ids_json",
            "confidence",
        ],
        "causal_edges": [
            "document_id",
            "edge_id",
            "source_node",
            "relation",
            "target_node",
            "sign",
            "lag",
            "conditions_json",
            "failure_conditions_json",
            "evidence_refs_json",
            "source_span_ids_json",
        ],
        "causal_chains": None,
        "conflict_cards": [
            "document_id",
            "conflict_id",
            "force_a",
            "force_b",
            "binding_constraint",
            "dominant_force",
            "time_horizon",
            "resolution",
            "reversal_signals_json",
            "evidence_refs_json",
            "source_span_ids_json",
            "is_primary",
        ],
        "conclusions": [
            "document_id",
            "conclusion_id",
            "claim",
            "horizon",
            "confidence",
            "evidence_refs_json",
            "causal_chain_refs_json",
            "conflict_refs_json",
            "source_span_ids_json",
        ],
        "feature_audit": None,
    }
    tables = {
        name: _rows(root, name, document_id, columns)
        for name, columns in table_columns.items()
    }
    return {
        "index": index,
        "label": pack_row,
        "feature_pack": feature_pack,
        "meta": tables.pop("meta_documents"),
        "evidence_items": tables.pop("evidence_items"),
        "causal_edges": tables.pop("causal_edges"),
        "causal_chains": tables.pop("causal_chains"),
        "conflict_cards": tables.pop("conflict_cards"),
        "conclusions": tables.pop("conclusions"),
        "audit": tables.pop("feature_audit"),
    }
