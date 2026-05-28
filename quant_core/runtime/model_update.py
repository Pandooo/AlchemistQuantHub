"""Model artifact update planning for standard model factors.

This module is intentionally deterministic. It decides whether a standard
factor can infer new scores with existing model artifacts or must train missing
checkpoint years first. It does not launch training jobs or call any cloud API.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from quant_core.runtime.checkpoint_registry import audit_checkpoint_metadata


@dataclass(frozen=True)
class ModelInferenceRange:
    factor_code: str
    dataset: str
    mode: str
    score_year: int
    model_year: int
    start: str
    end: str
    reason: str = ""


@dataclass(frozen=True)
class ModelTrainingTask:
    factor_code: str
    dataset: str
    mode: str
    year: int
    seeds: list[int]
    missing_seeds: list[int]
    train_entrypoint: str | None = None
    trigger_start: str = ""
    trigger_end: str = ""
    output_relative_path: str = "artifacts/checkpoints"
    reason: str = ""


@dataclass(frozen=True)
class ModelBlockedRange:
    factor_code: str
    dataset: str
    mode: str
    score_year: int
    start: str
    end: str
    reason: str


@dataclass(frozen=True)
class ModelYearAlias:
    dataset: str
    mode: str
    score_year: int
    model_year: int


@dataclass(frozen=True)
class ModelUpdatePlan:
    factor_code: str
    status: str
    start: str
    end: str
    inference_policy: str
    retrain_start_year: int | None
    allow_year_alias: bool
    cache_dir: str
    checkpoint_dir: str
    inferable_ranges: list[ModelInferenceRange] = field(default_factory=list)
    training_tasks: list[ModelTrainingTask] = field(default_factory=list)
    blocked_ranges: list[ModelBlockedRange] = field(default_factory=list)
    model_year_aliases: list[ModelYearAlias] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    def alias_env_json(self) -> str:
        return json.dumps(
            [asdict(alias) for alias in self.model_year_aliases],
            ensure_ascii=False,
        )


def _date(value: str) -> date:
    return datetime.fromisoformat(str(value)[:10]).date()


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}
    return False


def _year_segments(start: str, end: str) -> list[tuple[int, str, str]]:
    start_d = _date(start)
    end_d = _date(end)
    if start_d > end_d:
        return []
    out: list[tuple[int, str, str]] = []
    for year in range(start_d.year, end_d.year + 1):
        seg_start = max(start_d, date(year, 1, 1))
        seg_end = min(end_d, date(year, 12, 31))
        if seg_start <= seg_end:
            out.append((year, seg_start.isoformat(), seg_end.isoformat()))
    return out


def _int_list(raw: Any, *, default_count: int | None = None) -> list[int]:
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes, bytearray)):
        values = []
        for item in raw:
            try:
                values.append(int(item))
            except (TypeError, ValueError):
                continue
        return sorted(dict.fromkeys(values))
    if default_count is not None and default_count > 0:
        return list(range(default_count))
    return []


def _records_from_registry(registry_path: Path) -> list[dict[str, Any]]:
    if not registry_path.exists():
        return []
    try:
        payload = json.loads(registry_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    records = payload.get("records") if isinstance(payload, dict) else None
    return [rec for rec in (records or []) if isinstance(rec, dict)]


def _record_metadata_ok(
    rec: Mapping[str, Any],
    *,
    required_checkpoint_version: int | None,
    required_metadata_keys: Sequence[str],
) -> tuple[bool, str]:
    metadata = rec.get("metadata") if isinstance(rec.get("metadata"), Mapping) else {}
    if required_checkpoint_version is not None:
        try:
            version = int(metadata.get("checkpoint_version"))
        except (TypeError, ValueError):
            return False, "missing checkpoint_version"
        if version != int(required_checkpoint_version):
            return False, f"checkpoint_version={version} required={required_checkpoint_version}"
    for key in required_metadata_keys:
        if key not in metadata or metadata.get(key) in (None, ""):
            return False, f"missing metadata.{key}"
    try:
        year = int(rec.get("year"))
    except (TypeError, ValueError):
        return False, "invalid checkpoint year"
    findings = audit_checkpoint_metadata(
        str(rec.get("dataset") or ""),
        str(rec.get("mode") or ""),
        year,
        metadata,
    )
    errors = [item for item in findings if item.severity.upper() == "ERROR"]
    if errors:
        sample = "; ".join(f"{item.code}: {item.message}" for item in errors[:3])
        suffix = "" if len(errors) <= 3 else f"; +{len(errors) - 3} more"
        return False, f"checkpoint metadata audit failed: {sample}{suffix}"
    return True, ""


def _coverage(
    records: Sequence[Mapping[str, Any]],
    *,
    required_checkpoint_version: int | None = None,
    required_metadata_keys: Sequence[str] = (),
) -> tuple[dict[tuple[str, str, int], set[int]], list[str]]:
    out: dict[tuple[str, str, int], set[int]] = {}
    warnings: list[str] = []
    for rec in records:
        ok, reason = _record_metadata_ok(
            rec,
            required_checkpoint_version=required_checkpoint_version,
            required_metadata_keys=required_metadata_keys,
        )
        if not ok:
            warnings.append(
                "checkpoint ignored: "
                f"{rec.get('dataset')}/{rec.get('mode')} year={rec.get('year')} seed={rec.get('seed')}: {reason}"
            )
            continue
        try:
            key = (str(rec.get("dataset") or ""), str(rec.get("mode") or ""), int(rec.get("year")))
            seed = int(rec.get("seed"))
        except (TypeError, ValueError):
            continue
        out.setdefault(key, set()).add(seed)
    return out, warnings


def _available_complete_years(
    coverage: Mapping[tuple[str, str, int], set[int]],
    *,
    dataset: str,
    mode: str,
    expected_seeds: set[int],
) -> list[int]:
    years = []
    for ds, md, year in coverage:
        if ds == dataset and md == mode and expected_seeds.issubset(coverage[(ds, md, year)]):
            years.append(year)
    return sorted(set(years))


def _missing_seeds(
    coverage: Mapping[tuple[str, str, int], set[int]],
    *,
    dataset: str,
    mode: str,
    year: int,
    expected_seeds: set[int],
) -> list[int]:
    existing = coverage.get((dataset, mode, year), set())
    return sorted(expected_seeds.difference(existing))


def plan_model_update(
    *,
    factor_code: str,
    entry: Mapping[str, Any],
    cache_dir: str | Path,
    start: str,
    end: str,
) -> ModelUpdatePlan | None:
    """Plan model artifact usage for a standard factor update window.

    Returns None when the factor is not a model factor or has no update policy.
    """

    artifacts = entry.get("model_artifacts") or {}
    policy = entry.get("model_update_policy") or {}
    if not isinstance(artifacts, Mapping) or artifacts.get("type") != "torch_checkpoints":
        return None
    if not isinstance(policy, Mapping) or not policy:
        return None

    cache_path = Path(cache_dir)
    checkpoint_rel = str(artifacts.get("cache_relative_path") or "artifacts/checkpoints")
    registry_rel = str(artifacts.get("registry") or f"{checkpoint_rel}/checkpoint_registry.json")
    checkpoint_dir = cache_path / checkpoint_rel
    registry_path = cache_path / registry_rel

    expected_seed_count = artifacts.get("expected_seed_count")
    if expected_seed_count is None:
        expected_seed_count = (policy.get("resource_profile") or {}).get("expected_seed_count")
    seeds = _int_list(artifacts.get("seeds"), default_count=int(expected_seed_count or 0) or None)
    if not seeds:
        seeds = [0]
    expected_seeds = set(seeds)

    datasets = [str(x) for x in (artifacts.get("datasets") or []) if str(x)]
    modes = [str(x) for x in (artifacts.get("modes") or []) if str(x)]
    records = _records_from_registry(registry_path)
    if not datasets:
        datasets = sorted({str(r.get("dataset")) for r in records if r.get("dataset")})
    if not modes:
        modes = sorted({str(r.get("mode")) for r in records if r.get("mode")})
    if not datasets:
        datasets = [""]
    if not modes:
        modes = [""]

    inference_policy = str(policy.get("inference_policy") or "exact_year")
    retrain_raw = policy.get("retrain_start_year")
    retrain_start_year = int(retrain_raw) if retrain_raw not in (None, "") else None
    allow_year_alias = _truthy(policy.get("allow_year_alias"))
    train_entrypoint = policy.get("train_entrypoint")
    train_entrypoint_str = str(train_entrypoint) if train_entrypoint else None
    required_version_raw = artifacts.get("required_checkpoint_version", policy.get("required_checkpoint_version"))
    try:
        required_checkpoint_version = int(required_version_raw) if required_version_raw not in (None, "") else None
    except (TypeError, ValueError):
        required_checkpoint_version = None
    required_metadata_keys = [
        str(key)
        for key in (artifacts.get("required_metadata_keys") or policy.get("required_metadata_keys") or [])
        if str(key)
    ]

    cov, metadata_warnings = _coverage(
        records,
        required_checkpoint_version=required_checkpoint_version,
        required_metadata_keys=required_metadata_keys,
    )
    inferable: list[ModelInferenceRange] = []
    tasks_by_key: dict[tuple[str, str, int], ModelTrainingTask] = {}
    blocked: list[ModelBlockedRange] = []
    aliases: list[ModelYearAlias] = []
    warnings: list[str] = metadata_warnings

    if policy.get("kind") not in (None, "", "annual_checkpoint"):
        warnings.append(f"unsupported model_update_policy.kind={policy.get('kind')!r}")

    for score_year, seg_start, seg_end in _year_segments(start, end):
        for dataset in datasets:
            for mode in modes:
                available_years = _available_complete_years(
                    cov,
                    dataset=dataset,
                    mode=mode,
                    expected_seeds=expected_seeds,
                )
                model_year: int | None = None
                if inference_policy == "latest_available_until_retrain_start" and (
                    retrain_start_year is not None and score_year < retrain_start_year
                ):
                    candidates = [year for year in available_years if year <= score_year]
                    if candidates:
                        candidate_year = max(candidates)
                        if candidate_year == score_year or allow_year_alias:
                            model_year = candidate_year
                        else:
                            warnings.append(
                                "model year alias blocked: "
                                f"{factor_code} {dataset}/{mode} score_year={score_year} "
                                f"candidate_model_year={candidate_year}; "
                                "set model_update_policy.allow_year_alias=true to permit fallback"
                            )
                if model_year is None:
                    missing = _missing_seeds(
                        cov,
                        dataset=dataset,
                        mode=mode,
                        year=score_year,
                        expected_seeds=expected_seeds,
                    )
                    if not missing:
                        model_year = score_year
                    else:
                        key = (dataset, mode, score_year)
                        tasks_by_key[key] = ModelTrainingTask(
                            factor_code=factor_code,
                            dataset=dataset,
                            mode=mode,
                            year=score_year,
                            seeds=seeds,
                            missing_seeds=missing,
                            train_entrypoint=train_entrypoint_str,
                            trigger_start=f"{score_year}-01-01",
                            trigger_end=f"{score_year}-12-31",
                            output_relative_path=checkpoint_rel,
                            reason="missing checkpoint seeds",
                        )
                        continue

                if model_year is None:
                    blocked.append(
                        ModelBlockedRange(
                            factor_code=factor_code,
                            dataset=dataset,
                            mode=mode,
                            score_year=score_year,
                            start=seg_start,
                            end=seg_end,
                            reason="no complete checkpoint year available for inference policy",
                        )
                    )
                    continue

                inferable.append(
                    ModelInferenceRange(
                        factor_code=factor_code,
                        dataset=dataset,
                        mode=mode,
                        score_year=score_year,
                        model_year=model_year,
                        start=seg_start,
                        end=seg_end,
                        reason="checkpoint available",
                    )
                )
                if model_year != score_year:
                    aliases.append(
                        ModelYearAlias(
                            dataset=dataset,
                            mode=mode,
                            score_year=score_year,
                            model_year=model_year,
                        )
                    )

    training_tasks = sorted(
        tasks_by_key.values(),
        key=lambda item: (item.dataset, item.mode, item.year),
    )
    if blocked:
        status = "blocked"
    elif training_tasks:
        status = "requires_training"
    elif inferable:
        status = "ready_to_infer"
    else:
        status = "empty"

    return ModelUpdatePlan(
        factor_code=factor_code,
        status=status,
        start=start,
        end=end,
        inference_policy=inference_policy,
        retrain_start_year=retrain_start_year,
        allow_year_alias=allow_year_alias,
        cache_dir=str(cache_path),
        checkpoint_dir=str(checkpoint_dir),
        inferable_ranges=inferable,
        training_tasks=training_tasks,
        blocked_ranges=blocked,
        model_year_aliases=aliases,
        warnings=warnings,
    )


class ModelUpdatePlanner:
    """Thin object wrapper for callers that prefer a planner instance."""

    def __init__(self, *, factor_code: str, entry: Mapping[str, Any], cache_dir: str | Path):
        self.factor_code = factor_code
        self.entry = entry
        self.cache_dir = cache_dir

    def plan(self, *, start: str, end: str) -> ModelUpdatePlan | None:
        return plan_model_update(
            factor_code=self.factor_code,
            entry=self.entry,
            cache_dir=self.cache_dir,
            start=start,
            end=end,
        )
