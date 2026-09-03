"""市场研究 Agent v3/v2 训练过程的只读 Web 监控快照。"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from statistics import fmean
from typing import Any

import yaml

from quant_core.runtime.paths import data_root

V3_TRAINING_RUNTIME_DIR = data_root() / "cache" / "panyue_agent_market_research_training_v3_runtime"
V2_TRAINING_RUNTIME_DIR = data_root() / "cache" / "panyue_agent_market_research_training_v2_runtime"
TRAINING_RUNTIME_DIR = V3_TRAINING_RUNTIME_DIR
STAGES = ("semantic", "generation", "backward")
ROLE_LABELS = {
    "semantic": "semantic workspace",
    "generation": "generation",
    "backward": "backward",
}
TRACE_WINDOW_RE = re.compile(r"^(train|validation|inference):\d{4}-(0[1-9]|1[0-2])$")
V3_LEDGER_STAGES = (
    "workflow_forward",
    "alpha_forward",
    "beta_forward",
    "beta_backward",
    "alpha_backward",
    "workflow_backward",
)
V3_STAGE_LABELS = {
    "workflow_forward": "Workflow Forward",
    "anonymous_fusion": "匿名语义融合",
    "alpha_forward": "Alpha Forward",
    "beta_forward": "Beta Forward",
    "embedding_and_loss": "Embedding + RichLoss",
    "beta_backward": "Beta Backward",
    "alpha_backward": "Alpha Backward",
    "workflow_backward": "Workflow Backward",
    "optimizer_step": "13 PromptPatch Gate",
}
V3_PHASE_LABELS = {
    "train": "训练",
    "validation": "验证",
    "inference": "封版推理",
    "canary": "预正式 canary",
}
V3_PREFORMAL_REPORTS = (
    ("canary", "codex_canary.v3.json", "prompt_context_hash"),
    ("acceptance", "fixture_acceptance.v3.json", "initial_prompt_context_hash"),
)
V3_IDENTITY_REASONS = {
    "LEDGER_VERIFIED": "调用账本的 system_prompt_hash 与本地渲染一致，展示原文即运行时原文。",
    "RUNTIME_HASH_MISMATCH": (
        "账本记录的 system_prompt_hash 与当前渲染不同：运行时使用的是当时的 prompt，"
        "之后 config_v3.yaml 或 AGENTS.md 已变更；展示原文为当前投影，不代表历史运行事实。"
    ),
    "CHECKPOINT_HASH_MISMATCH": "checkpoint 声明的 prompt_hash 与其 rendered_prompt 实算值不一致，checkpoint 自身不自洽。",
    "CHECKPOINT_EXACT": "原文直接取自 checkpoint prompt_state，与训练态一致。",
    "DETERMINISTIC_PROJECTION": "该节点尚无调用账本，配置哈希与运行一致，原文为确定性投影。",
    "PROJECTED_CONFIG_DRIFT": "该节点尚无调用账本，且当前配置哈希与运行配置不同，原文仅为当前配置投影。",
    "PROJECTED_UNVERIFIED": "该节点既无调用账本也无 checkpoint 原文，无法确证运行时原文。",
}
V3_DRIFT_ATTRIBUTION_REASONS = {
    "NONE": "账本可确证的节点全部一致，未发现 prompt 身份漂移。",
    "CONFIG_DRIFT": "运行时 config_hash 与当前 config_v3.yaml 不同：运行开始后配置被修改，投影原文不等于历史原文。",
    "CAPABILITY_PROFILE_DRIFT": "AGENTS.md 能力画像哈希与 checkpoint 记录不同：prompt 的能力段已变更。",
    "NODE_TEMPLATE_DRIFT": "配置哈希一致但部分节点账本哈希不匹配：仅个别节点模板/学习规则发生变化。",
    "PROMPT_SOURCE_DRIFT": "全部有账本的节点哈希都不匹配：prompt 渲染源 (config 或 AGENTS.md) 已整体变更。",
    "UNVERIFIED": "尚无任何可确证节点 (无账本 system_prompt_hash 且无 checkpoint 原文)，身份不可判定。",
}
V3_OPERATOR_BASIS = (
    "evidence_coverage",
    "causal_integrity",
    "core_conflict",
    "regime_dynamics",
    "falsification",
    "cross_asset_transmission",
    "epistemic_synthesis",
    "narrative_literary",
)
PROJECT_ROOT = Path(__file__).resolve().parents[3]
V3_CONFIG_PATH = PROJECT_ROOT / "factor" / "panyue" / "agent_market_research_training" / "config_v3.yaml"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"训练运行文件不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"训练运行文件不是合法 JSON: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"训练运行文件根节点必须是对象: {path}")
    return value


def _trace_path(
    run_dir: Path,
    *,
    epoch: int,
    phase: str,
    window_id: str,
) -> Path:
    if epoch < 1:
        raise ValueError("epoch 必须大于等于 1")
    if phase not in {"train", "validation", "inference"}:
        raise ValueError(f"不支持的训练阶段: {phase}")
    match = TRACE_WINDOW_RE.fullmatch(window_id)
    if match is None or match.group(1) != phase:
        raise ValueError(f"非法或阶段不一致的 window_id: {window_id}")
    path = (run_dir / "epochs" / f"epoch_{epoch:03d}" / phase / window_id / "trace.json").resolve()
    if not path.is_relative_to(run_dir):
        raise ValueError("训练 trace 路径越界")
    return path


def _v3_trace_path_or_none(
    run_dir: Path,
    *,
    epoch: int,
    phase: str,
    window_id: str,
) -> Path | None:
    """正式布局窗口才有 trace 路径; canary 等账本窗口返回 None 而不报错。"""

    if epoch < 1 or phase not in {"train", "validation", "inference"}:
        return None
    match = TRACE_WINDOW_RE.fullmatch(window_id)
    if match is None or match.group(1) != phase:
        return None
    return _trace_path(run_dir, epoch=epoch, phase=phase, window_id=window_id)


def _text_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _correlation_matrix(value: Any) -> list[list[float]]:
    if not isinstance(value, list):
        return []
    matrix: list[list[float]] = []
    for row in value:
        if not isinstance(row, list):
            return []
        matrix.append([float(item) for item in row])
    return matrix


def _checkpoint_names(manifest: Mapping[str, Any]) -> tuple[str, str, str]:
    names = manifest.get("checkpoint_filenames")
    if not isinstance(names, Mapping):
        return (
            "active.resume.json",
            "annual_accepted.json",
            "inference_2022.resume.json",
        )
    return (
        str(names.get("active_resume_filename") or "active.resume.json"),
        str(names.get("annual_checkpoint_filename") or "annual_accepted.json"),
        str(names.get("inference_resume_filename") or "inference_2022.resume.json"),
    )


def _runtime_evidence_files(candidate: Path) -> list[Path]:
    names = (
        "run_manifest.json",
        "active.resume.json",
        "annual_accepted.json",
        "inference_2022.resume.json",
        "training.active.resume.json",
        "annual_accepted.v3.json",
        "inference_2022.active.resume.json",
        "formal_training_approval.v3.json",
    )
    evidence = [candidate / name for name in names if (candidate / name).is_file()]
    calls = candidate / "calls"
    if calls.is_dir():
        evidence.extend(calls.rglob("*.attempts.json"))
    epochs = candidate / "epochs"
    if epochs.is_dir():
        evidence.extend(epochs.rglob("trace.json"))
        evidence.extend(epochs.rglob("*.attempts.json"))
    return evidence


def _runtime_candidate(candidate: Path) -> tuple[int, Path] | None:
    if not candidate.is_dir():
        return None
    evidence = _runtime_evidence_files(candidate)
    if not evidence:
        return None
    return max(path.stat().st_mtime_ns for path in evidence), candidate


def _newest_runtime_under(root: Path) -> Path | None:
    direct = _runtime_candidate(root)
    if direct and ((root / "run_manifest.json").is_file() or (root / "calls").is_dir() or (root / "epochs").is_dir()):
        return root
    candidates = [row for candidate in root.iterdir() if (row := _runtime_candidate(candidate)) is not None]
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def _resolve_runtime_dir(runtime_dir: Path | None) -> Path:
    if runtime_dir is not None:
        root = runtime_dir.resolve()
        if not root.is_dir():
            raise FileNotFoundError(f"训练运行目录不存在: {root}")
        resolved = _newest_runtime_under(root)
        if resolved is None:
            raise FileNotFoundError(f"未发现可回放的训练运行事实: {root}")
        return resolved

    # V3 是当前事实源；仅当尚无任何 V3 运行资产时才回放 V2。
    for root in (V3_TRAINING_RUNTIME_DIR.resolve(), V2_TRAINING_RUNTIME_DIR.resolve()):
        if not root.is_dir():
            continue
        resolved = _newest_runtime_under(root)
        if resolved is not None:
            return resolved
    raise FileNotFoundError("未发现可回放的 V3/V2 训练运行事实")


def _resolved_config(manifest: Mapping[str, Any]) -> Mapping[str, Any]:
    value = manifest.get("resolved_config")
    return value if isinstance(value, Mapping) else {}


@lru_cache(maxsize=1)
def _v3_project_config() -> dict[str, Any]:
    if not V3_CONFIG_PATH.is_file():
        return {}
    value = yaml.safe_load(V3_CONFIG_PATH.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"V3 config 顶层必须是对象: {V3_CONFIG_PATH}")
    return value


def _runtime_manifest(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "run_manifest.json"
    return _read_json(path) if path.is_file() else {}


def _runtime_generation(
    run_dir: Path,
    manifest: Mapping[str, Any],
) -> str:
    config = _resolved_config(manifest)
    schema = str(config.get("schema_version") or manifest.get("schema_version") or "")
    spec_version = str(
        _nested(config, "project", "spec_version", default="")
        or _nested(manifest, "identity", "spec_version", default="")
    )
    if schema.startswith("agent_market_research_prompt_network.v3"):
        return "v3"
    if spec_version.startswith("3."):
        return "v3"
    if (run_dir / "training.active.resume.json").is_file() or (run_dir / "annual_accepted.v3.json").is_file():
        return "v3"
    calls = run_dir / "calls"
    if calls.is_dir() and any(calls.rglob("*.attempts.json")):
        return "v3"
    return "v2"


def _nested(value: Mapping[str, Any], *keys: str, default: Any = None) -> Any:
    current: Any = value
    for key in keys:
        if not isinstance(current, Mapping):
            return default
        current = current.get(key)
    return default if current is None else current


def _number(value: Any, *, field: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"训练 trace 缺少数值字段 {field}") from exc


def _off_diagonal_mean(matrix: Any) -> float | None:
    if not isinstance(matrix, list) or not matrix:
        return None
    values: list[float] = []
    for row_index, row in enumerate(matrix):
        if not isinstance(row, list):
            return None
        for column_index, value in enumerate(row):
            if row_index != column_index:
                values.append(float(value))
    return fmean(values) if values else None


def _loss_point(
    trace: Mapping[str, Any],
    *,
    phase: str,
    embedding_dimension: int,
) -> dict[str, Any]:
    components = trace.get("component_losses")
    if not isinstance(components, Mapping):
        raise ValueError("训练 trace.component_losses 必须是对象")
    semantic_mse = _number(components.get("semantic_mse"), field="semantic_mse")
    semantic_distance = embedding_dimension * semantic_mse / 2.0
    window_id = str(trace.get("window_id") or "")
    target_month = str(trace.get("target_month") or (window_id.split(":", 1)[1] if ":" in window_id else window_id))
    alpha_matrix = trace.get("alpha_correlation_matrix")
    beta_matrix = trace.get("beta_correlation_matrix")
    return {
        "phase": phase,
        "window_id": window_id,
        "target_month": target_month,
        "total": _number(trace.get("total_loss"), field="total_loss"),
        "semantic_mse": semantic_mse,
        "semantic_distance": semantic_distance,
        "semantic_cosine": 1.0 - semantic_distance,
        "residual": _number(components.get("residual"), field="residual"),
        "correlation": _number(components.get("correlation"), field="correlation"),
        "residual_count": int(trace.get("residual_count") or 0),
        "alpha_matrix": alpha_matrix if isinstance(alpha_matrix, list) else [],
        "beta_matrix": beta_matrix if isinstance(beta_matrix, list) else [],
        "alpha_mean": _off_diagonal_mean(alpha_matrix),
        "beta_mean": _off_diagonal_mean(beta_matrix),
        "prompt_start_hash": trace.get("prompt_start_hash"),
        "prompt_end_hash": trace.get("prompt_end_hash"),
        "applied_patch_count": int(trace.get("applied_patch_count") or 0),
    }


def _points(
    traces: Any,
    *,
    phase: str,
    embedding_dimension: int,
) -> list[dict[str, Any]]:
    if not isinstance(traces, list):
        return []
    points = [
        _loss_point(
            trace,
            phase=phase,
            embedding_dimension=embedding_dimension,
        )
        for trace in traces
        if isinstance(trace, Mapping)
    ]
    return sorted(points, key=lambda item: (item["target_month"], item["window_id"]))


def _epoch_row(
    value: Mapping[str, Any],
    *,
    embedding_dimension: int,
) -> dict[str, Any]:
    epoch = int(value.get("epoch") or 0)
    train = _points(
        value.get("train_traces"),
        phase="train",
        embedding_dimension=embedding_dimension,
    )
    validation = _points(
        value.get("validation_traces"),
        phase="validation",
        embedding_dimension=embedding_dimension,
    )
    return {
        "epoch": epoch,
        "verdict": value.get("verdict"),
        "validation_score": value.get("validation_score"),
        "patience_after": value.get("patience_after"),
        "train": train,
        "validation": validation,
        "train_mean_total": fmean(point["total"] for point in train) if train else None,
        "validation_mean_total": (fmean(point["total"] for point in validation) if validation else None),
    }


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@lru_cache(maxsize=8192)
def _ledger_summary_cached(path_text: str, mtime_ns: int) -> dict[str, Any]:
    del mtime_ns
    value = _read_json(Path(path_text))
    attempts = value.get("attempts")
    attempts = attempts if isinstance(attempts, list) else []
    status_counts: Counter[str] = Counter()
    error_counts: Counter[str] = Counter()
    success_seconds: float | None = None
    last_started_at: str | None = None
    for attempt in attempts:
        if not isinstance(attempt, Mapping):
            continue
        status = str(attempt.get("status") or "unknown")
        status_counts[status] += 1
        if attempt.get("started_at"):
            last_started_at = str(attempt["started_at"])
        if status == "success" and success_seconds is None:
            wall_time_ms = attempt.get("wall_time_ms")
            if wall_time_ms is not None:
                success_seconds = float(wall_time_ms) / 1000.0
        if status not in {"success", "started"}:
            label = str(attempt.get("validation_error") or attempt.get("error_class") or status)
            error_counts[label] += 1
    last_attempt = attempts[-1] if attempts and isinstance(attempts[-1], Mapping) else {}
    return {
        "attempt_count": sum(status_counts.values()),
        "status_counts": dict(status_counts),
        "error_counts": dict(error_counts),
        "last_status": str(last_attempt.get("status") or "pending"),
        "last_started_at": last_started_at,
        "has_success": status_counts.get("success", 0) > 0,
        "success_seconds": success_seconds,
    }


def _ledger_location(path: Path, run_dir: Path) -> dict[str, Any] | None:
    try:
        parts = path.relative_to(run_dir).parts
    except ValueError:
        return None
    if len(parts) < 7 or parts[0] != "epochs" or parts[4] != "calls":
        return None
    try:
        epoch = int(parts[1].removeprefix("epoch_"))
    except ValueError:
        return None
    archived = False
    if parts[5] in STAGES:
        stage = parts[5]
    elif len(parts) >= 9 and parts[5] == "recovery" and parts[6] == "superseded":
        stage = parts[7]
        archived = True
        if stage not in STAGES:
            return None
    else:
        return None
    return {
        "epoch": epoch,
        "phase": parts[2],
        "window_id": parts[3],
        "stage": stage,
        "archived": archived,
        "node_id": path.stem.split(".", 1)[0],
    }


def _ledger_records(run_dir: Path) -> list[dict[str, Any]]:
    epoch_root = run_dir / "epochs"
    if not epoch_root.is_dir():
        return []
    records: list[dict[str, Any]] = []
    for path in epoch_root.rglob("*.json"):
        location = _ledger_location(path, run_dir)
        if location is None:
            continue
        summary = _ledger_summary_cached(str(path), path.stat().st_mtime_ns)
        records.append(
            {
                **location,
                **summary,
                "path": str(path.relative_to(run_dir)),
                "mtime_ns": path.stat().st_mtime_ns,
            }
        )
    return records


def _planned_months(config: Mapping[str, Any], phase: str) -> list[str]:
    windows = _nested(config, "data", "windows", default={})
    phase_config = windows.get(phase) if isinstance(windows, Mapping) else None
    if not isinstance(phase_config, Mapping):
        return []
    months = [int(value) for value in phase_config.get("target_months") or []]
    if phase == "train":
        start_year = int(phase_config.get("start_year") or 0)
        end_year = int(phase_config.get("end_year") or 0)
        return [f"{year:04d}-{month:02d}" for year in range(start_year, end_year + 1) for month in months]
    year = int(phase_config.get("year") or 0)
    return [f"{year:04d}-{month:02d}" for month in months]


def _expected_nodes(config: Mapping[str, Any]) -> dict[str, list[str]]:
    semantic_count = int(_nested(config, "workflow", "semantic", "nodes_per_layer", default=8))
    generation_count = int(_nested(config, "workflow", "generation", "nodes_per_layer", default=4))
    semantic = [f"semantic_layer01_node{index:02d}" for index in range(1, semantic_count + 1)]
    generation = [f"generation_layer01_node{index:02d}" for index in range(1, generation_count + 1)]
    return {
        "semantic": semantic,
        "generation": generation,
        "backward": [*semantic, *generation],
    }


def _operator_map(config: Mapping[str, Any]) -> dict[str, str]:
    expected = _expected_nodes(config)
    basis = _nested(config, "workflow", "semantic", "operator_basis", default=[])
    basis = basis if isinstance(basis, list) else []
    result = {
        node_id: str(basis[index]) if index < len(basis) else "semantic"
        for index, node_id in enumerate(expected["semantic"])
    }
    result.update({node_id: "alpha_beta_head" for node_id in expected["generation"]})
    return result


def _current_barrier(
    *,
    run_dir: Path,
    config: Mapping[str, Any],
    records: list[dict[str, Any]],
    epoch: int,
    phase: str,
    window_id: str | None,
    timeout_seconds: int,
    now: datetime,
) -> dict[str, Any]:
    if not window_id:
        return {
            "stage": "idle",
            "label": "无活动窗口",
            "done": 0,
            "total": 0,
            "window_progress": 0.0,
            "nodes": [],
        }
    expected = _expected_nodes(config)
    stage_order = ["semantic", "generation"]
    if phase != "inference":
        stage_order.append("backward")
    main_records = {
        (record["stage"], record["node_id"]): record
        for record in records
        if record["epoch"] == epoch
        and record["phase"] == phase
        and record["window_id"] == window_id
        and not record["archived"]
    }
    successes = {
        stage: sum(bool(main_records.get((stage, node_id), {}).get("has_success")) for node_id in expected[stage])
        for stage in stage_order
    }
    current_stage = next(
        (stage for stage in stage_order if successes[stage] < len(expected[stage])),
        "checkpoint",
    )
    total_nodes = sum(len(expected[stage]) for stage in stage_order)
    done_nodes = sum(successes.values())
    if current_stage == "checkpoint":
        trace_ready = (run_dir / "epochs" / f"epoch_{epoch:03d}" / phase / window_id / "trace.json").is_file()
        return {
            "stage": "checkpoint",
            "label": "loss / checkpoint",
            "done": int(trace_ready),
            "total": 1,
            "window_progress": 100.0 if trace_ready else 99.0,
            "nodes": [],
        }

    max_attempts = int(_nested(config, "models", "workspace", "max_attempts", default=12))
    operators = _operator_map(config)
    node_rows: list[dict[str, Any]] = []
    for node_id in expected[current_stage]:
        record = main_records.get((current_stage, node_id))
        if record is None:
            node_rows.append(
                {
                    "id": node_id,
                    "operator": (
                        f"prompt_optimizer:{node_id}"
                        if current_stage == "backward"
                        else operators.get(node_id, current_stage)
                    ),
                    "status": "PENDING",
                    "attempts": 0,
                    "contract_errors": 0,
                    "timeouts": 0,
                    "success_seconds": None,
                    "last_started_at": None,
                }
            )
            continue
        counts = record["status_counts"]
        last_started_at = _parse_datetime(record.get("last_started_at"))
        stale = bool(
            record["last_status"] == "started"
            and last_started_at
            and (now - last_started_at).total_seconds() > timeout_seconds + 60
        )
        if record["has_success"]:
            status = "SUCCESS"
        elif record["last_status"] == "started":
            status = "STALE" if stale else "RUNNING"
        elif record["attempt_count"] >= max_attempts:
            status = "EXHAUSTED"
        elif record["attempt_count"]:
            status = "RETRYING"
        else:
            status = "PENDING"
        node_rows.append(
            {
                "id": node_id,
                "operator": (
                    f"prompt_optimizer:{node_id}"
                    if current_stage == "backward"
                    else operators.get(node_id, current_stage)
                ),
                "status": status,
                "attempts": record["attempt_count"],
                "contract_errors": int(counts.get("contract_error", 0)),
                "timeouts": int(counts.get("timeout", 0)),
                "success_seconds": record.get("success_seconds"),
                "last_started_at": record.get("last_started_at"),
            }
        )
    return {
        "stage": current_stage,
        "label": f"{current_stage} {successes[current_stage]}/{len(expected[current_stage])}",
        "done": successes[current_stage],
        "total": len(expected[current_stage]),
        "window_progress": 100.0 * done_nodes / total_nodes if total_nodes else 0.0,
        "nodes": node_rows,
    }


def _window_rows(
    *,
    config: Mapping[str, Any],
    epoch_row: Mapping[str, Any] | None,
    current_phase: str,
    current_window_id: str | None,
    barrier: Mapping[str, Any],
    recoveries: list[dict[str, Any]],
    inference_state: Mapping[str, Any] | None,
) -> list[dict[str, Any]]:
    epoch_row = epoch_row or {}
    completed = {
        "train": {item["target_month"]: item for item in epoch_row.get("train") or []},
        "validation": {item["target_month"]: item for item in epoch_row.get("validation") or []},
    }
    skipped_rows = _nested(config, "data", "windows", "train", "skipped_targets", default=[])
    skipped = {
        str(item.get("target_month")): str(item.get("reason") or "按合同跳过")
        for item in skipped_rows
        if isinstance(item, Mapping)
    }
    recovery_counts = Counter(str(item.get("window_id") or "") for item in recoveries)
    rows: list[dict[str, Any]] = []
    for phase in ("train", "validation"):
        for target in _planned_months(config, phase):
            window_id = f"{phase}:{target}"
            if phase == "train" and target in skipped:
                rows.append(
                    {
                        "id": window_id,
                        "group": phase,
                        "status": "SKIPPED",
                        "progress": 0.0,
                        "detail": skipped[target],
                    }
                )
                continue
            trace = completed[phase].get(target)
            if trace:
                recovery_note = (
                    f"；activation recovery ×{recovery_counts[window_id]}" if recovery_counts[window_id] else ""
                )
                rows.append(
                    {
                        "id": window_id,
                        "group": phase,
                        "status": "COMPLETE",
                        "progress": 100.0,
                        "detail": f"loss {trace['total']:.6f}{recovery_note}",
                    }
                )
            elif window_id == current_window_id:
                rows.append(
                    {
                        "id": window_id,
                        "group": phase,
                        "status": "RUNNING",
                        "progress": float(barrier.get("window_progress") or 0.0),
                        "detail": str(barrier.get("label") or "运行中"),
                    }
                )
            else:
                rows.append(
                    {
                        "id": window_id,
                        "group": phase,
                        "status": "PENDING",
                        "progress": 0.0,
                        "detail": ("诊断 backward，不更新 Prompt" if phase == "validation" else "待运行"),
                    }
                )

    verdict = epoch_row.get("verdict")
    rows.append(
        {
            "id": "checkpoint",
            "group": "checkpoint",
            "status": "COMPLETE" if verdict else "PENDING",
            "progress": 100.0 if verdict else 0.0,
            "detail": (
                f"{verdict} · validation {epoch_row.get('validation_score'):.6f}"
                if verdict and epoch_row.get("validation_score") is not None
                else "等待完整 Epoch 与 patience 判定"
            ),
        }
    )
    inference_completed = int((inference_state or {}).get("next_window_index") or 0)
    inference_total = len(_planned_months(config, "inference"))
    inference_status = str((inference_state or {}).get("status") or "PENDING")
    rows.append(
        {
            "id": "inference:2022",
            "group": "inference",
            "status": (
                "COMPLETE"
                if inference_status == "INFERENCE_COMPLETE"
                else ("RUNNING" if inference_state else "PENDING")
            ),
            "progress": (100.0 * inference_completed / inference_total if inference_total else 0.0),
            "detail": f"{inference_completed}/{inference_total} 个封版月度窗口",
        }
    )
    return rows


def _attempt_snapshot(
    *,
    config: Mapping[str, Any],
    records: list[dict[str, Any]],
    current_epoch: int,
    windows: list[dict[str, Any]],
) -> dict[str, Any]:
    current_records = [record for record in records if record["epoch"] == current_epoch]
    outcomes: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    roles: list[dict[str, Any]] = []
    for record in current_records:
        outcomes.update(record["status_counts"])
        errors.update(record["error_counts"])
    for stage in STAGES:
        stage_records = [record for record in current_records if record["stage"] == stage]
        counts: Counter[str] = Counter()
        for record in stage_records:
            counts.update(record["status_counts"])
        roles.append(
            {
                "role": ROLE_LABELS[stage],
                "ledgers": len(stage_records),
                "attempts": sum(counts.values()),
                "success": counts.get("success", 0),
                "contract_errors": counts.get("contract_error", 0),
                "timeouts": counts.get("timeout", 0),
                "started": counts.get("started", 0),
            }
        )
    window_status = {row["id"]: row["status"] for row in windows}
    window_groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for record in current_records:
        window_groups.setdefault((record["phase"], record["window_id"]), []).append(record)
    window_attempts: list[dict[str, Any]] = []
    expected = _expected_nodes(config)
    for (_, window_id), group in sorted(window_groups.items(), key=lambda item: item[0]):
        by_stage = {
            stage: sum(record["attempt_count"] for record in group if record["stage"] == stage) for stage in STAGES
        }
        nominal_nodes = len(expected["semantic"]) + len(expected["generation"])
        if group[0]["phase"] != "inference":
            nominal_nodes += len(expected["backward"])
        window_attempts.append(
            {
                "window": window_id,
                "status": window_status.get(window_id, "COMPLETE"),
                "semantic_attempts": by_stage["semantic"],
                "generation_attempts": by_stage["generation"],
                "backward_attempts": by_stage["backward"],
                "actual_attempts": sum(by_stage.values()),
                "nominal_nodes": nominal_nodes,
            }
        )
    actual_attempts = sum(outcomes.values())
    started = outcomes.get("started", 0)
    settled = actual_attempts - started
    return {
        "roles": roles,
        "outcomes": [
            {"label": "成功", "count": outcomes.get("success", 0), "kind": "success"},
            {
                "label": "合同拒绝",
                "count": outcomes.get("contract_error", 0),
                "kind": "error",
            },
            {"label": "超时", "count": outcomes.get("timeout", 0), "kind": "error"},
            {"label": "运行中", "count": started, "kind": "active"},
        ],
        "errors": [{"label": label, "count": count} for label, count in errors.most_common(20)],
        "window_attempts": window_attempts,
        "actual_attempts": actual_attempts,
        "settled_attempts": settled,
        "successful_nodes": outcomes.get("success", 0),
        "active_attempts": started,
        "attempt_success_rate": (outcomes.get("success", 0) / settled if settled else None),
    }


def _prompt_snapshot(
    *,
    manifest: Mapping[str, Any],
    state: Mapping[str, Any],
    epochs: list[dict[str, Any]],
    checkpoint_kind: str,
) -> dict[str, Any]:
    initial = manifest.get("initial_prompt_state")
    initial = initial if isinstance(initial, Mapping) else {}
    checkpoints = [
        {
            "label": "冷启动",
            "epoch": 0,
            "window": None,
            "hash": initial.get("context_hash"),
            "applied_patch_count": 0,
        }
    ]
    for epoch in epochs:
        for trace in epoch["train"]:
            checkpoints.append(
                {
                    "label": f"E{epoch['epoch']} {trace['target_month']}",
                    "epoch": epoch["epoch"],
                    "window": trace["window_id"],
                    "hash": trace.get("prompt_end_hash"),
                    "applied_patch_count": trace.get("applied_patch_count", 0),
                }
            )
    prompt_state_key = "candidate_prompt_state" if checkpoint_kind == "active_resume" else "prompt_state"
    current_prompt = state.get(prompt_state_key)
    current_prompt = current_prompt if isinstance(current_prompt, Mapping) else {}
    active_patches = state.get("prompt_patch_history")
    active_patches = active_patches if isinstance(active_patches, list) else []
    attempted = state.get("attempted_prompt_patch_history")
    attempted = attempted if isinstance(attempted, list) else []
    recovery_rows = state.get("activation_recovery_history")
    recovery_rows = recovery_rows if isinstance(recovery_rows, list) else []
    recoveries = []
    for row in recovery_rows:
        if not isinstance(row, Mapping):
            continue
        nodes = row.get("nodes")
        nodes = nodes if isinstance(nodes, list) else []
        recoveries.append(
            {
                "epoch": row.get("epoch"),
                "phase": row.get("phase"),
                "window_id": row.get("window_id"),
                "reason": row.get("reason"),
                "removed_rules": len(nodes),
                "nodes": [item.get("node_id") for item in nodes if isinstance(item, Mapping)],
                "context_hash_before": row.get("context_hash_before"),
                "context_hash_after": row.get("context_hash_after"),
            }
        )
    return {
        "initial_hash": initial.get("context_hash"),
        "current_hash": current_prompt.get("context_hash"),
        "checkpoints": checkpoints,
        "recoveries": recoveries,
        "effective_patch_count": len(active_patches),
        "attempted_patch_count": len(attempted),
    }


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _optional_number(value: Any) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _deep_value(value: Any, aliases: tuple[str, ...]) -> Any:
    wanted = {alias.lower() for alias in aliases}
    queue = [value]
    while queue:
        current = queue.pop(0)
        if isinstance(current, Mapping):
            for key, item in current.items():
                if str(key).lower() in wanted:
                    return item
            queue.extend(current.values())
        elif isinstance(current, list):
            queue.extend(current)
    return None


def _deep_number(value: Any, *aliases: str) -> float | None:
    return _optional_number(_deep_value(value, tuple(aliases)))


def _deep_matrix(value: Any, *aliases: str) -> list[list[float]]:
    candidate = _deep_value(value, tuple(aliases))
    try:
        return _correlation_matrix(candidate)
    except (TypeError, ValueError):
        return []


def _float_list(value: Any) -> list[float]:
    if not isinstance(value, list):
        return []
    try:
        return [float(item) for item in value]
    except (TypeError, ValueError):
        return []


def _normalized_entropy(weights: list[float]) -> float | None:
    positive = [max(0.0, item) for item in weights]
    total = sum(positive)
    if len(positive) < 2 or total <= 0:
        return None
    probabilities = [item / total for item in positive]
    return -sum(p * math.log(p) for p in probabilities if p > 0) / math.log(len(probabilities))


def _v3_loss_point(trace: Mapping[str, Any], *, phase: str) -> dict[str, Any] | None:
    rich_loss = _mapping(trace.get("rich_loss"))
    if not rich_loss and str(trace.get("schema_version") or "").startswith("rich_loss_bundle.v3"):
        rich_loss = trace
    components = _mapping(rich_loss.get("component_losses"))
    if not components:
        return None
    alpha_precision = _mapping(rich_loss.get("alpha_precision"))
    reaction = _mapping(rich_loss.get("reaction"))
    diversity = _mapping(rich_loss.get("diversity"))
    window = _mapping(trace.get("window"))
    window_id = str(window.get("window_id") or trace.get("window_id") or rich_loss.get("window_id") or "")
    target_month = str(
        window.get("target_month")
        or trace.get("target_month")
        or (window_id.rsplit(":", 1)[-1] if ":" in window_id else window_id)
    )
    l_alpha = _deep_number(components, "alpha", "l_alpha", "alpha_precision")
    l_reaction = _deep_number(
        components,
        "reaction_residual",
        "l_reaction_residual",
        "l_reaction",
        "reaction",
    )
    l_diversity = _deep_number(
        components,
        "diversity",
        "l_diversity",
        "l_div",
    )
    total = _optional_number(rich_loss.get("total_loss"))
    if total is None and None not in {l_alpha, l_reaction, l_diversity}:
        total = float(l_alpha) + float(l_reaction) + float(l_diversity)

    representations = {
        "semantic": _deep_number(alpha_precision, "semantic_distance", "semantic_loss", "semantic"),
        "logic": _deep_number(alpha_precision, "logic_distance", "logic_loss", "logic"),
        "evidence": _deep_number(alpha_precision, "evidence_distance", "evidence_loss", "evidence"),
        "style": _deep_number(alpha_precision, "style_distance", "style_loss", "style"),
    }
    reaction_atoms = rich_loss.get("reaction_atoms")
    reaction_atoms = reaction_atoms if isinstance(reaction_atoms, list) else []
    marginal_values = [
        value
        for atom in reaction_atoms
        if isinstance(atom, Mapping) and (value := _optional_number(atom.get("beta_marginal_improvement"))) is not None
    ]
    beta_marginal = _deep_number(
        reaction,
        "beta_marginal_improvement",
        "mean_beta_marginal_improvement",
        "beta_marginal_mean",
    )
    if beta_marginal is None and marginal_values:
        beta_marginal = fmean(marginal_values)
    responsibility = _float_list(
        _deep_value(
            {"reaction": reaction, "diversity": diversity},
            (
                "beta_responsibility",
                "beta_responsibilities",
                "responsibility_weights",
            ),
        )
    )
    responsibility_entropy = _deep_number(
        diversity,
        "beta_responsibility_entropy",
        "responsibility_entropy",
        "normalized_responsibility_entropy",
    )
    if responsibility_entropy is None:
        responsibility_entropy = _normalized_entropy(responsibility)

    matrices = {
        "alpha_original": _deep_matrix(
            diversity,
            "alpha_original_correlation_matrix",
            "alpha_raw_correlation_matrix",
            "alpha_original_matrix",
        ),
        "alpha_residual": _deep_matrix(
            diversity,
            "alpha_residual_correlation_matrix",
            "alpha_residualized_correlation_matrix",
            "alpha_residual_matrix",
        ),
        "beta_original": _deep_matrix(
            diversity,
            "beta_original_correlation_matrix",
            "beta_raw_correlation_matrix",
            "beta_original_matrix",
        ),
        "beta_residual": _deep_matrix(
            diversity,
            "beta_residual_correlation_matrix",
            "beta_residualized_correlation_matrix",
            "beta_residual_matrix",
        ),
    }
    alpha_matrix = matrices["alpha_residual"] or matrices["alpha_original"]
    beta_matrix = matrices["beta_residual"] or matrices["beta_original"]
    return {
        "phase": phase,
        "window_id": window_id,
        "target_month": target_month,
        "total": total,
        "l_alpha": l_alpha,
        "l_reaction": l_reaction,
        "l_diversity": l_diversity,
        "semantic_distance": representations["semantic"],
        "logic_distance": representations["logic"],
        "evidence_distance": representations["evidence"],
        "style_distance": representations["style"],
        "representation_distances": representations,
        "beta_marginal_improvement": beta_marginal,
        "beta_responsibility_entropy": responsibility_entropy,
        "beta_responsibility": responsibility,
        "matrices": matrices,
        "alpha_matrix": alpha_matrix,
        "beta_matrix": beta_matrix,
        "alpha_mean": _off_diagonal_mean(alpha_matrix),
        "beta_mean": _off_diagonal_mean(beta_matrix),
        "semantic_mse": None,
        "semantic_cosine": (None if representations["semantic"] is None else 1.0 - float(representations["semantic"])),
        "residual": l_reaction,
        "correlation": l_diversity,
        "residual_count": len(reaction_atoms),
        "prompt_start_hash": trace.get("prompt_start_hash"),
        "prompt_end_hash": trace.get("prompt_end_hash"),
        "applied_patch_count": int(trace.get("applied_patch_count") or 0),
        "model_call_count": int(trace.get("model_call_count") or 0),
    }


def _v3_epoch_row(value: Mapping[str, Any]) -> dict[str, Any]:
    epoch = int(value.get("epoch") or 0)

    def points(key: str, phase: str) -> list[dict[str, Any]]:
        traces = value.get(key)
        traces = traces if isinstance(traces, list) else []
        result = [
            point
            for trace in traces
            if isinstance(trace, Mapping) and (point := _v3_loss_point(trace, phase=phase)) is not None
        ]
        return sorted(result, key=lambda item: (item["target_month"], item["window_id"]))

    train = points("train_traces", "train")
    validation = points("validation_traces", "validation")
    return {
        "epoch": epoch,
        "verdict": value.get("verdict"),
        "validation_score": value.get("validation_score"),
        "patience_after": value.get("patience_after"),
        "train": train,
        "validation": validation,
        "train_mean_total": fmean(float(point["total"]) for point in train if point["total"] is not None)
        if any(point["total"] is not None for point in train)
        else None,
        "validation_mean_total": fmean(float(point["total"]) for point in validation if point["total"] is not None)
        if any(point["total"] is not None for point in validation)
        else None,
    }


def _v3_ledger_location(path: Path, run_dir: Path) -> dict[str, Any] | None:
    try:
        parts = path.relative_to(run_dir).parts
    except ValueError:
        return None
    if len(parts) >= 4 and parts[0] == "calls":
        window_id, stage = parts[1], parts[2]
        if stage not in V3_LEDGER_STAGES or parts[-2] in {"events", "audit"}:
            return None
        return {
            "epoch": 0,
            "phase": _v3_phase_from_window(window_id),
            "window_id": window_id,
            "stage": stage,
            "archived": False,
            "node_id": path.name.removesuffix(".attempts.json"),
        }
    if len(parts) >= 7 and parts[0] == "epochs" and parts[4] == "calls":
        try:
            epoch = int(parts[1].removeprefix("epoch_"))
        except ValueError:
            return None
        stage = parts[5]
        if stage not in V3_LEDGER_STAGES:
            return None
        return {
            "epoch": epoch,
            "phase": parts[2],
            "window_id": parts[3],
            "stage": stage,
            "archived": False,
            "node_id": path.name.removesuffix(".attempts.json"),
        }
    return None


def _v3_phase_from_window(window_id: str) -> str:
    lowered = window_id.lower()
    if lowered.startswith("validation"):
        return "validation"
    if lowered.startswith(("inference", "infer", "sealed")):
        return "inference"
    if lowered.startswith("train"):
        return "train"
    return "canary"


def _v3_ledger_records(run_dir: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    paths: list[Path] = []
    for root in (run_dir / "calls", run_dir / "epochs"):
        if root.is_dir():
            paths.extend(root.rglob("*.attempts.json"))
    for path in paths:
        location = _v3_ledger_location(path, run_dir)
        if location is None:
            continue
        summary = _ledger_summary_cached(str(path), path.stat().st_mtime_ns)
        ledger = _read_json(path)
        records.append(
            {
                **location,
                **summary,
                "path": str(path.relative_to(run_dir)),
                "mtime_ns": path.stat().st_mtime_ns,
                "model_role": ledger.get("model_role"),
                "model": ledger.get("model"),
                "reasoning_effort": ledger.get("reasoning_effort"),
                "config_hash": ledger.get("config_hash"),
                "system_prompt_hash": ledger.get("system_prompt_hash"),
            }
        )
    return records


def _v3_replay_windows(
    run_dir: Path,
    *,
    records: list[dict[str, Any]],
    epochs: list[dict[str, Any]],
    payload_output_kind: str = "v3_alpha_beta",
) -> list[dict[str, Any]]:
    """派生前端可回放的窗口清单: 正式 trace 窗口与 ledger-only 窗口并列, 各自标注正文是否落盘。"""

    rows: dict[tuple[int, str, str], dict[str, Any]] = {}

    def label(epoch: int, phase: str, window_id: str, target_month: str) -> str:
        head = "Canary" if epoch == 0 else f"E{epoch}"
        tail = target_month or window_id
        return f"{head} · {V3_PHASE_LABELS.get(phase, phase)} · {tail}"

    def row_for(epoch: int, phase: str, window_id: str, target_month: str) -> dict[str, Any]:
        key = (epoch, phase, window_id)
        row = rows.get(key)
        if row is None:
            row = rows[key] = {
                "key": f"{epoch}:{phase}:{window_id}",
                "epoch": epoch,
                "phase": phase,
                "window_id": window_id,
                "target_month": target_month,
                "label": label(epoch, phase, window_id, target_month),
                "payload_persisted": False,
                "output_kind": "v3_ledger_only",
                "ledger_count": 0,
                "attempt_count": 0,
                "success_count": 0,
            }
        return row

    for epoch_row in epochs:
        for phase in ("train", "validation"):
            for point in epoch_row[phase]:
                row = row_for(
                    int(epoch_row["epoch"]),
                    phase,
                    str(point["window_id"]),
                    str(point.get("target_month") or ""),
                )
                row["payload_persisted"] = True
                row["output_kind"] = payload_output_kind

    for record in records:
        epoch = int(record["epoch"])
        phase = str(record["phase"])
        window_id = str(record["window_id"])
        target_month = window_id.split(":", 1)[1] if ":" in window_id else ""
        row = row_for(epoch, phase, window_id, target_month)
        if not row["payload_persisted"]:
            trace_path = _v3_trace_path_or_none(run_dir, epoch=epoch, phase=phase, window_id=window_id)
            if trace_path is not None and trace_path.is_file():
                row["payload_persisted"] = True
                row["output_kind"] = payload_output_kind
        row["ledger_count"] += 1
        row["attempt_count"] += int(record["attempt_count"])
        row["success_count"] += int(record["status_counts"].get("success", 0))

    return sorted(rows.values(), key=lambda item: (item["epoch"], item["phase"], item["window_id"]))


def _v3_expected_nodes(config: Mapping[str, Any]) -> dict[str, list[str]]:
    workflow_count = int(_nested(config, "workflow", "workflow_layer", "nodes_per_layer", default=8))
    alpha_count = int(_nested(config, "workflow", "alpha_layer", "nodes_per_layer", default=4))
    beta_count = int(_nested(config, "workflow", "beta_layer", "nodes_per_layer", default=1))
    workflow = [f"workflow_node{index:02d}" for index in range(1, workflow_count + 1)]
    alpha = [f"alpha_node{index:02d}" for index in range(1, alpha_count + 1)]
    beta = [f"beta_node{index:02d}" for index in range(1, beta_count + 1)]
    return {
        "workflow_forward": workflow,
        "alpha_forward": alpha,
        "beta_forward": beta,
        "beta_backward": beta,
        "alpha_backward": alpha,
        "workflow_backward": workflow,
    }


def _v3_operator(node_id: str, stage: str) -> str:
    if stage == "workflow_forward":
        match = re.search(r"(\d+)$", node_id)
        index = int(match.group(1)) - 1 if match else -1
        return V3_OPERATOR_BASIS[index] if 0 <= index < len(V3_OPERATOR_BASIS) else stage
    if stage == "alpha_forward":
        return "dynamic_complete_report"
    if stage == "beta_forward":
        return "four_dynamic_core_conflicts"
    return f"prompt_optimizer:{node_id}"


def _same_window(left: str, right: str) -> bool:
    def normalize(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")

    return normalize(left) == normalize(right)


def _v3_current_barrier(
    *,
    config: Mapping[str, Any],
    records: list[dict[str, Any]],
    state: Mapping[str, Any],
    epoch: int,
    phase: str,
    window_id: str | None,
    timeout_seconds: int,
    now: datetime,
    is_canary: bool,
) -> dict[str, Any]:
    if not window_id:
        return {
            "stage": "idle",
            "label": "无活动窗口",
            "done": 0,
            "total": 0,
            "window_progress": 0.0,
            "nodes": [],
            "direction": "idle",
        }
    expected = _v3_expected_nodes(config)
    stage_order = ["workflow_forward", "alpha_forward", "beta_forward"]
    if phase != "inference" and not is_canary:
        stage_order.extend(["beta_backward", "alpha_backward", "workflow_backward"])
    matching = [
        record
        for record in records
        if (record["epoch"] in {0, epoch})
        and _same_window(str(record["window_id"]), window_id)
        and not record["archived"]
    ]
    main_records = {(record["stage"], record["node_id"]): record for record in matching}
    if is_canary:
        observed = sorted({record["node_id"] for record in matching})
        observed_stage = matching[-1]["stage"] if matching else "workflow_forward"
        expected = {**expected, observed_stage: observed or expected[observed_stage][:1]}
        stage_order = [observed_stage]
    successes = {
        stage: sum(bool(main_records.get((stage, node_id), {}).get("has_success")) for node_id in expected[stage])
        for stage in stage_order
    }
    resume_stage = str(state.get("resume_stage") or state.get("current_stage") or state.get("barrier") or "")
    if resume_stage in V3_STAGE_LABELS and resume_stage not in V3_LEDGER_STAGES:
        return {
            "stage": resume_stage,
            "label": V3_STAGE_LABELS[resume_stage],
            "done": 0,
            "total": 1,
            "window_progress": 0.0,
            "nodes": [],
            "direction": "backward" if "backward" in resume_stage else "forward",
        }
    current_stage = next(
        (stage for stage in stage_order if successes[stage] < len(expected[stage])),
        "checkpoint",
    )
    total_nodes = sum(len(expected[stage]) for stage in stage_order)
    done_nodes = sum(successes.values())
    if current_stage == "checkpoint":
        label = "Canary 调用闭环" if is_canary else "Embedding / Loss / checkpoint"
        return {
            "stage": "checkpoint",
            "label": label,
            "done": 1 if is_canary else 0,
            "total": 1,
            "window_progress": 100.0 if is_canary else 99.0,
            "nodes": [],
            "direction": "checkpoint",
        }
    max_attempts = int(_nested(config, "models", "runtime", "max_attempts", default=12))
    nodes: list[dict[str, Any]] = []
    for node_id in expected[current_stage]:
        record = main_records.get((current_stage, node_id))
        if record is None:
            nodes.append(
                {
                    "id": node_id,
                    "operator": _v3_operator(node_id, current_stage),
                    "stage": current_stage,
                    "status": "PENDING",
                    "attempts": 0,
                    "contract_errors": 0,
                    "timeouts": 0,
                    "success_seconds": None,
                    "last_started_at": None,
                }
            )
            continue
        counts = record["status_counts"]
        last_started_at = _parse_datetime(record.get("last_started_at"))
        stale = bool(
            record["last_status"] == "started"
            and last_started_at
            and (now - last_started_at).total_seconds() > timeout_seconds + 60
        )
        terminal_failures = sum(
            count
            for status, count in counts.items()
            if status
            in {
                "non_retryable_provider_error",
                "sandbox_audit_error",
                "forbidden_shell_event",
                "command_budget_exceeded",
                "event_contract_error",
            }
        )
        if record["has_success"]:
            status = "SUCCESS"
        elif record["last_status"] == "started":
            status = "STALE" if stale else "RUNNING"
        elif terminal_failures:
            status = "BLOCKED"
        elif record["attempt_count"] >= max_attempts:
            status = "EXHAUSTED"
        elif record["attempt_count"]:
            status = "RETRYING"
        else:
            status = "PENDING"
        nodes.append(
            {
                "id": node_id,
                "operator": _v3_operator(node_id, current_stage),
                "stage": current_stage,
                "status": status,
                "attempts": record["attempt_count"],
                "contract_errors": int(counts.get("contract_error", 0)),
                "timeouts": int(counts.get("timeout", 0)),
                "success_seconds": record.get("success_seconds"),
                "last_started_at": record.get("last_started_at"),
            }
        )
    direction = "backward" if "backward" in current_stage else "forward"
    return {
        "stage": current_stage,
        "label": (f"{V3_STAGE_LABELS[current_stage]} {successes[current_stage]}/{len(expected[current_stage])}"),
        "done": successes[current_stage],
        "total": len(expected[current_stage]),
        "window_progress": 100.0 * done_nodes / total_nodes if total_nodes else 0.0,
        "nodes": nodes,
        "direction": direction,
    }


def _v3_error_kind(status: str, label: str) -> str:
    text = f"{status} {label}".lower()
    if "pit" in text or "future" in text or "ann_date" in text:
        return "PIT"
    if "sandbox" in text or "shell" in text or "command_budget" in text:
        return "SANDBOX"
    if "provider" in text or "model_not_found" in text or "authentication" in text:
        return "PROVIDER"
    if "schema" in text or "json" in text or "contract" in text:
        return "SCHEMA"
    if status == "timeout":
        return "TIMEOUT"
    return "OTHER"


def _v3_attempt_snapshot(
    *,
    config: Mapping[str, Any],
    records: list[dict[str, Any]],
    epoch: int,
    windows: list[dict[str, Any]],
) -> dict[str, Any]:
    current = [record for record in records if record["epoch"] in {0, epoch}]
    outcomes: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    error_kinds: Counter[str] = Counter()
    for record in current:
        outcomes.update(record["status_counts"])
        errors.update(record["error_counts"])
        for status, count in record["status_counts"].items():
            if status in {"success", "started"}:
                continue
            labels = list(record["error_counts"]) or [status]
            kind = _v3_error_kind(status, labels[0])
            error_kinds[kind] += int(count)
    roles: list[dict[str, Any]] = []
    for stage in V3_LEDGER_STAGES:
        stage_records = [record for record in current if record["stage"] == stage]
        counts: Counter[str] = Counter()
        for record in stage_records:
            counts.update(record["status_counts"])
        roles.append(
            {
                "role": V3_STAGE_LABELS[stage],
                "stage": stage,
                "ledgers": len(stage_records),
                "attempts": sum(counts.values()),
                "success": counts.get("success", 0),
                "contract_errors": counts.get("contract_error", 0),
                "timeouts": counts.get("timeout", 0),
                "started": counts.get("started", 0),
            }
        )
    status_by_window = {row["id"]: row["status"] for row in windows}
    grouped: dict[str, list[dict[str, Any]]] = {}
    for record in current:
        grouped.setdefault(str(record["window_id"]), []).append(record)
    expected = _v3_expected_nodes(config)
    window_attempts = []
    for window_id, group in sorted(grouped.items()):
        stage_attempts = {
            stage: sum(record["attempt_count"] for record in group if record["stage"] == stage)
            for stage in V3_LEDGER_STAGES
        }
        phase = str(group[0]["phase"])
        stage_keys = list(V3_LEDGER_STAGES[:3])
        if phase not in {"inference", "canary"}:
            stage_keys.extend(V3_LEDGER_STAGES[3:])
        nominal = sum(len(expected[stage]) for stage in stage_keys)
        if phase == "canary":
            nominal = len(group)
        window_attempts.append(
            {
                "window": window_id,
                "status": status_by_window.get(window_id, "COMPLETE"),
                "stage_attempts": stage_attempts,
                "actual_attempts": sum(stage_attempts.values()),
                "nominal_nodes": nominal,
                "semantic_attempts": 0,
                "generation_attempts": sum(stage_attempts[key] for key in V3_LEDGER_STAGES[:3]),
                "backward_attempts": sum(stage_attempts[key] for key in V3_LEDGER_STAGES[3:]),
            }
        )
    actual = sum(outcomes.values())
    started = outcomes.get("started", 0)
    settled = actual - started
    return {
        "roles": roles,
        "outcomes": [
            {"label": "成功", "count": outcomes.get("success", 0), "kind": "success"},
            {"label": "Schema/合同", "count": error_kinds.get("SCHEMA", 0), "kind": "error"},
            {"label": "PIT", "count": error_kinds.get("PIT", 0), "kind": "error"},
            {"label": "Sandbox", "count": error_kinds.get("SANDBOX", 0), "kind": "error"},
            {"label": "Provider", "count": error_kinds.get("PROVIDER", 0), "kind": "error"},
            {"label": "超时", "count": outcomes.get("timeout", 0), "kind": "error"},
            {"label": "运行中", "count": started, "kind": "active"},
        ],
        "errors": [{"label": label, "count": count} for label, count in errors.most_common(20)],
        "error_classes": [
            {"kind": kind, "count": error_kinds.get(kind, 0)}
            for kind in ("SCHEMA", "PIT", "SANDBOX", "PROVIDER", "TIMEOUT", "OTHER")
        ],
        "window_attempts": window_attempts,
        "actual_attempts": actual,
        "settled_attempts": settled,
        "successful_nodes": outcomes.get("success", 0),
        "active_attempts": started,
        "attempt_success_rate": outcomes.get("success", 0) / settled if settled else None,
    }


def _v3_prompt_snapshot(
    *,
    run_dir: Path,
    manifest: Mapping[str, Any],
    state: Mapping[str, Any],
    epochs: list[dict[str, Any]],
    runtime_config_hash: Any,
) -> dict[str, Any]:
    initial = _mapping(manifest.get("initial_prompt_state") or state.get("initial_prompt_state"))
    current = _mapping(
        state.get("candidate_prompt_state") or state.get("prompt_state") or state.get("accepted_prompt_state")
    )
    nodes = current.get("nodes")
    nodes = nodes if isinstance(nodes, list) else []
    node_rows = []
    for row in nodes:
        if not isinstance(row, Mapping):
            continue
        rules = row.get("learned_rules")
        rules = rules if isinstance(rules, list) else []
        node_rows.append(
            {
                "node_id": row.get("node_id"),
                "node_kind": row.get("node_kind"),
                "operator_id": row.get("operator_id"),
                "prompt_hash": row.get("prompt_hash"),
                "learned_rule_count": len(rules),
            }
        )
    nodes_source = "checkpoint_prompt_state" if node_rows else "unavailable"
    # 投影始终计算: 它既是 checkpoint 缺失时的节点来源, 也是 context 身份比对的对照基准。
    try:
        _, _, projected_state, projection_source = _v3_prompt_projection(manifest)
    except (ImportError, KeyError, OSError, TypeError, ValueError):
        projected_state = None
        projection_source = "unavailable"
    projection_context_hash = str(projected_state.context_hash) if projected_state is not None else None
    if not node_rows and projected_state is not None:
        nodes_source = projection_source
        node_rows = [
            {
                "node_id": node.node_id,
                "node_kind": node.node_kind,
                "operator_id": node.operator_id,
                "prompt_hash": node.prompt_hash,
                "learned_rule_count": len(node.learned_rules),
            }
            for node in projected_state.nodes
        ]
    runtime_context_hash, runtime_context_source = _v3_runtime_prompt_context(run_dir, runtime_config_hash)
    patch_history = state.get("prompt_patch_history")
    patch_history = patch_history if isinstance(patch_history, list) else []
    attempted = state.get("attempted_prompt_patch_history")
    attempted = attempted if isinstance(attempted, list) else []
    deferred = state.get("deferred_prompt_patch_history")
    deferred = deferred if isinstance(deferred, list) else []
    rejected = state.get("rejected_prompt_patch_history")
    rejected = rejected if isinstance(rejected, list) else []
    initial_hash = initial.get("context_hash") or runtime_context_hash
    current_hash = current.get("context_hash")
    current_hash_source = "checkpoint_prompt_state" if current_hash else None
    if not current_hash and runtime_context_hash and not patch_history:
        # 尚无 PromptPatch 落地时, 运行起始 context 即当前 context; 有 patch 记录则不冒充。
        current_hash = runtime_context_hash
        current_hash_source = runtime_context_source
    if projection_context_hash is None or runtime_context_hash is None:
        context_identity = "UNVERIFIED"
    elif projection_context_hash == runtime_context_hash:
        context_identity = "MATCH"
    else:
        context_identity = "PROMPT_CONTEXT_DRIFT"
    checkpoints = [
        {
            "label": "冷启动",
            "epoch": 0,
            "window": None,
            "hash": initial_hash,
            "applied_patch_count": 0,
        }
    ]
    for epoch_row in epochs:
        for trace in epoch_row["train"]:
            checkpoints.append(
                {
                    "label": f"E{epoch_row['epoch']} {trace['target_month']}",
                    "epoch": epoch_row["epoch"],
                    "window": trace["window_id"],
                    "hash": trace.get("prompt_end_hash"),
                    "applied_patch_count": trace.get("applied_patch_count", 0),
                }
            )
    return {
        "initial_hash": initial_hash,
        "current_hash": current_hash,
        "current_hash_source": current_hash_source,
        "runtime_context_hash": runtime_context_hash,
        "runtime_context_hash_source": runtime_context_source,
        "projection_context_hash": projection_context_hash,
        "context_identity": context_identity,
        "nodes_source": nodes_source,
        "checkpoints": checkpoints,
        "recoveries": [],
        "nodes": node_rows,
        "expected_node_count": 13,
        "effective_patch_count": len(patch_history),
        "attempted_patch_count": len(attempted),
        "deferred_patch_count": len(deferred),
        "rejected_patch_count": len(rejected),
        "gate": {
            "operation": "atomic_thirteen_prompt_patch_gate",
            "min_support_atoms": 2,
            "min_support_documents": 2,
            "cross_topic_policy": "DEFER_CROSS_TOPIC_EVIDENCE",
            "validation_mode": "diagnostic_only",
        },
    }


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _v3_checkpoint_prompt_state(
    manifest: Mapping[str, Any],
    state: Mapping[str, Any],
) -> Mapping[str, Any]:
    for value in (
        state.get("candidate_prompt_state"),
        state.get("prompt_state"),
        state.get("accepted_prompt_state"),
        state.get("initial_prompt_state"),
        manifest.get("initial_prompt_state"),
    ):
        if isinstance(value, Mapping):
            return value
    return {}


def _v3_runtime_prompt_context(run_dir: Path, runtime_config_hash: Any) -> tuple[str | None, str | None]:
    """从预正式验收/canary 报告读取本次运行真实使用的 prompt context hash (只读事实, 不做投影)。"""

    config_hash = str(runtime_config_hash or "").strip()
    if not config_hash:
        return None, None
    for root in (run_dir, run_dir.parent):
        for kind, filename, key in V3_PREFORMAL_REPORTS:
            path = root / kind / config_hash / filename
            if not path.is_file():
                continue
            value = _read_json(path).get(key)
            if isinstance(value, str) and value.strip():
                return value.strip(), f"{kind}/{filename}#{key}"
    return None, None


def _v3_prompt_projection(
    manifest: Mapping[str, Any],
) -> tuple[Any, Any, Any, str]:
    """使用正式 V3 compiler 构造可审计投影，不在 Web 复制 prompt 业务逻辑。"""

    from factor.panyue.agent_market_research_training.exploration.v3_config import (
        V3ProjectConfig,
        canonical_v3_mapping_hash,
        load_v3_config,
    )
    from factor.panyue.agent_market_research_training.exploration.v3_prompt import (
        V3PromptCompiler,
    )

    resolved = _resolved_config(manifest)
    source = "current_config_v3"
    cfg = None
    if str(resolved.get("schema_version") or "").startswith("agent_market_research_prompt_network.v3"):
        try:
            config_hash = canonical_v3_mapping_hash(None, resolved)
            cfg = V3ProjectConfig(
                data=resolved,
                config_hash=config_hash,
                experiment=str(
                    _nested(
                        resolved,
                        "project",
                        "default_experiment",
                        default="runtime_resolved",
                    )
                ),
                source_path=V3_CONFIG_PATH,
            )
            compiler = V3PromptCompiler(cfg)
            prompt_state = compiler.initialize(cfg)
            source = "runtime_resolved_config"
            return cfg, compiler, prompt_state, source
        except (KeyError, TypeError, ValueError):
            cfg = None
    cfg = load_v3_config(None, V3_CONFIG_PATH)
    compiler = V3PromptCompiler(cfg)
    prompt_state = compiler.initialize(cfg)
    return cfg, compiler, prompt_state, source


def _v3_prompt_catalog(
    *,
    run_dir: Path,
    manifest: Mapping[str, Any],
) -> dict[str, Any]:
    checkpoint_path, checkpoint, checkpoint_kind = _v3_checkpoint(run_dir)
    state = _mapping(checkpoint.get("state"))
    records = _v3_ledger_records(run_dir)
    cfg, compiler, projected_state, projection_source = _v3_prompt_projection(manifest)
    projected_by_id = projected_state.by_id()
    checkpoint_prompt = _v3_checkpoint_prompt_state(manifest, state)
    checkpoint_nodes = checkpoint_prompt.get("nodes")
    checkpoint_nodes = checkpoint_nodes if isinstance(checkpoint_nodes, list) else []
    checkpoint_by_id = {
        str(row.get("node_id")): row for row in checkpoint_nodes if isinstance(row, Mapping) and row.get("node_id")
    }
    runtime_config_hash = (
        _nested(checkpoint, "identity", "config_hash", default=None)
        or checkpoint.get("config_hash")
        or next(
            (
                record.get("config_hash")
                for record in sorted(records, key=lambda item: item["mtime_ns"], reverse=True)
                if record.get("config_hash")
            ),
            None,
        )
    )
    runtime_profile_hash = checkpoint_prompt.get("agents_profile_hash")
    projected_profile = compiler.capability_profile(cfg)
    config_identity = (
        "UNVERIFIED"
        if not runtime_config_hash
        else "MATCH"
        if str(runtime_config_hash) == cfg.config_hash
        else "CONFIG_DRIFT"
    )
    profile_identity = (
        "UNVERIFIED"
        if not runtime_profile_hash
        else "MATCH"
        if str(runtime_profile_hash) == projected_profile.profile_hash
        else "PROFILE_DRIFT"
    )
    runtime_context_hash, runtime_context_source = _v3_runtime_prompt_context(run_dir, runtime_config_hash)
    projection_context_hash = str(projected_state.context_hash)
    context_identity = (
        "UNVERIFIED"
        if not runtime_context_hash
        else "MATCH"
        if runtime_context_hash == projection_context_hash
        else "PROMPT_CONTEXT_DRIFT"
    )
    latest_ledgers: dict[tuple[str, str], Mapping[str, Any]] = {}
    for record in sorted(records, key=lambda item: item["mtime_ns"], reverse=True):
        latest_ledgers.setdefault((str(record["stage"]), str(record["node_id"])), record)

    templates: dict[str, dict[str, Any]] = {}
    agents: list[dict[str, Any]] = []

    def add_agent(
        *,
        direction: str,
        stage: str,
        node_id: str,
        node_kind: str,
        operator_id: str | None,
        prompt_text: str,
        declared_hash: Any,
        source: str,
        learned_rule_count: int,
        shared_template_group: str,
    ) -> None:
        computed_hash = _sha256_text(prompt_text)
        declared = str(declared_hash or computed_hash)
        ledger = latest_ledgers.get((stage, node_id), {})
        actual_hash = ledger.get("system_prompt_hash")
        if declared != computed_hash:
            identity_status = "CHECKPOINT_HASH_MISMATCH"
        elif actual_hash and str(actual_hash) == computed_hash:
            identity_status = "LEDGER_VERIFIED"
        elif actual_hash:
            identity_status = "RUNTIME_HASH_MISMATCH"
        elif source == "checkpoint_prompt_state":
            identity_status = "CHECKPOINT_EXACT"
        elif config_identity == "MATCH" and profile_identity in {"MATCH", "UNVERIFIED"}:
            identity_status = "DETERMINISTIC_PROJECTION"
        elif config_identity == "CONFIG_DRIFT":
            identity_status = "PROJECTED_CONFIG_DRIFT"
        else:
            identity_status = "PROJECTED_UNVERIFIED"
        template_id = f"prompt_{computed_hash[:20]}"
        templates.setdefault(
            template_id,
            {
                "template_id": template_id,
                "prompt_hash": computed_hash,
                "prompt_text": prompt_text,
                "prompt_chars": len(prompt_text),
                "source": source,
            },
        )
        agents.append(
            {
                "agent_index": len(agents) + 1,
                "direction": direction,
                "stage": stage,
                "node_id": node_id,
                "node_kind": node_kind,
                "operator_id": operator_id,
                "template_id": template_id,
                "prompt_hash": computed_hash,
                "declared_prompt_hash": declared,
                "actual_system_prompt_hash": actual_hash,
                "identity_status": identity_status,
                "identity_reason": V3_IDENTITY_REASONS.get(identity_status, ""),
                "source": source,
                "learned_rule_count": learned_rule_count,
                "shared_template_group": shared_template_group,
            }
        )

    expected = _v3_expected_nodes(cfg.to_dict(cfg))
    for stage, kind in (
        ("workflow_forward", "workflow"),
        ("alpha_forward", "alpha"),
        ("beta_forward", "beta"),
    ):
        for node_id in expected[stage]:
            projected = projected_by_id[node_id]
            checkpoint_node = checkpoint_by_id.get(node_id)
            checkpoint_text = str(checkpoint_node.get("rendered_prompt") or "") if checkpoint_node else ""
            if checkpoint_text:
                prompt_text = checkpoint_text
                declared_hash = checkpoint_node.get("prompt_hash")
                source = "checkpoint_prompt_state"
                rules = checkpoint_node.get("learned_rules")
                learned_rule_count = len(rules) if isinstance(rules, list) else 0
                operator_id = (
                    str(checkpoint_node.get("operator_id"))
                    if checkpoint_node.get("operator_id") is not None
                    else projected.operator_id
                )
            else:
                prompt_text = projected.rendered_prompt
                declared_hash = projected.prompt_hash
                source = projection_source
                learned_rule_count = len(projected.learned_rules)
                operator_id = projected.operator_id
            add_agent(
                direction="forward",
                stage=stage,
                node_id=node_id,
                node_kind=kind,
                operator_id=operator_id,
                prompt_text=prompt_text,
                declared_hash=declared_hash,
                source=source,
                learned_rule_count=learned_rule_count,
                shared_template_group=(node_id if kind == "workflow" else f"{kind}_forward"),
            )

    for stage, kind in (
        ("beta_backward", "beta"),
        ("alpha_backward", "alpha"),
        ("workflow_backward", "workflow"),
    ):
        prompt_text = compiler.backward_prompt(cfg, kind)
        prompt_hash = _sha256_text(prompt_text)
        for node_id in expected[stage]:
            projected = projected_by_id[node_id]
            checkpoint_node = checkpoint_by_id.get(node_id)
            rules = checkpoint_node.get("learned_rules") if checkpoint_node else None
            add_agent(
                direction="backward",
                stage=stage,
                node_id=node_id,
                node_kind=kind,
                operator_id=projected.operator_id,
                prompt_text=prompt_text,
                declared_hash=prompt_hash,
                source=f"{projection_source}:backward_prompt",
                learned_rule_count=len(rules) if isinstance(rules, list) else 0,
                shared_template_group=f"{kind}_backward",
            )

    forward = [row for row in agents if row["direction"] == "forward"]
    backward = [row for row in agents if row["direction"] == "backward"]
    if len(forward) != 13 or len(backward) != 13:
        raise ValueError(f"V3 Prompt 审计应为 Forward 13 + Backward 13，实际 {len(forward)}+{len(backward)}")
    identity_summary = dict(Counter(str(row["identity_status"]) for row in agents))
    ledger_verified = identity_summary.get("LEDGER_VERIFIED", 0)
    ledger_mismatch = identity_summary.get("RUNTIME_HASH_MISMATCH", 0)
    if identity_summary.get("CHECKPOINT_HASH_MISMATCH"):
        drift_attribution = "CAPABILITY_PROFILE_DRIFT" if profile_identity == "PROFILE_DRIFT" else "NODE_TEMPLATE_DRIFT"
    elif config_identity == "CONFIG_DRIFT":
        drift_attribution = "CONFIG_DRIFT"
    elif profile_identity == "PROFILE_DRIFT":
        drift_attribution = "CAPABILITY_PROFILE_DRIFT"
    elif ledger_mismatch and ledger_verified:
        drift_attribution = "NODE_TEMPLATE_DRIFT"
    elif ledger_mismatch:
        drift_attribution = "PROMPT_SOURCE_DRIFT"
    elif ledger_verified or identity_summary.get("CHECKPOINT_EXACT"):
        drift_attribution = "NONE"
    else:
        drift_attribution = "UNVERIFIED"
    return {
        "schema_version": "agent_training_prompt_catalog.v3",
        "runtime_generation": "v3",
        "run_identity": run_dir.name,
        "checkpoint_kind": checkpoint_kind,
        "checkpoint_path_available": checkpoint_path is not None,
        "runtime_config_hash": runtime_config_hash,
        "projection_config_hash": cfg.config_hash,
        "config_identity": config_identity,
        "runtime_agents_profile_hash": runtime_profile_hash,
        "projection_agents_profile_hash": projected_profile.profile_hash,
        "profile_identity": profile_identity,
        "runtime_prompt_context_hash": runtime_context_hash,
        "runtime_prompt_context_hash_source": runtime_context_source,
        "projection_prompt_context_hash": projection_context_hash,
        "prompt_context_identity": context_identity,
        "identity_summary": identity_summary,
        "ledger_verified_count": ledger_verified,
        "ledger_mismatch_count": ledger_mismatch,
        "drift_attribution": drift_attribution,
        "drift_attribution_reason": V3_DRIFT_ATTRIBUTION_REASONS[drift_attribution],
        "projection_source": projection_source,
        "forward_count": len(forward),
        "backward_count": len(backward),
        "agent_count": len(agents),
        "unique_template_count": len(templates),
        "agents": agents,
        "templates": list(templates.values()),
    }


def _v3_topology(config: Mapping[str, Any]) -> dict[str, Any]:
    expected = _v3_expected_nodes(config)
    return {
        "forward": [
            {
                "key": "workflow_forward",
                "label": "Workflow",
                "count": len(expected["workflow_forward"]),
                "barrier": "8/8",
                "deterministic": False,
            },
            {
                "key": "anonymous_fusion",
                "label": "匿名语义融合",
                "count": 1,
                "barrier": "deterministic",
                "deterministic": True,
            },
            {
                "key": "alpha_forward",
                "label": "Alpha 完整报告",
                "count": len(expected["alpha_forward"]),
                "barrier": "4/4",
                "deterministic": False,
            },
            {
                "key": "beta_forward",
                "label": "Beta 核心矛盾",
                "count": len(expected["beta_forward"]),
                "barrier": "1/1",
                "deterministic": False,
            },
        ],
        "backward": [
            {
                "key": "beta_backward",
                "label": "Beta Backward",
                "count": len(expected["beta_backward"]),
                "barrier": "1/1",
                "deterministic": False,
            },
            {
                "key": "alpha_backward",
                "label": "Alpha Backward",
                "count": len(expected["alpha_backward"]),
                "barrier": "4/4",
                "deterministic": False,
            },
            {
                "key": "workflow_backward",
                "label": "Workflow Backward",
                "count": len(expected["workflow_backward"]),
                "barrier": "8/8",
                "deterministic": False,
            },
            {
                "key": "optimizer_step",
                "label": "13 PromptPatch Gate",
                "count": 13,
                "barrier": "atomic",
                "deterministic": True,
            },
        ],
        "forward_calls": 13,
        "backward_calls": 13,
        "train_window_calls": 26,
        "inference_window_calls": 13,
    }


def _v3_state_machine(state: Mapping[str, Any], *, ledger_only: bool) -> dict[str, Any]:
    steps = [
        "V3_SPEC_FROZEN",
        "V3_IMPLEMENTATION_IN_PROGRESS",
        "V3_FIXTURE_PASSED",
        "V3_REAL_CANARY_PASSED",
        "AWAITING_V3_FORMAL_TRAINING_APPROVAL",
        "V3_FORMAL_TRAINING_IN_PROGRESS",
        "V3_ANNUAL_CHECKPOINT_ACCEPTED",
        "V3_2022_INFERENCE_IN_PROGRESS",
        "AWAITING_POST_2022_ALIGNMENT",
    ]
    raw_status = str(state.get("status") or "")
    raw_status = {
        "RUNNING": "V3_FORMAL_TRAINING_IN_PROGRESS",
        "ANNUAL_ACCEPTED": "V3_ANNUAL_CHECKPOINT_ACCEPTED",
        "INFERENCE_RUNNING": "V3_2022_INFERENCE_IN_PROGRESS",
    }.get(raw_status, raw_status)
    current = (
        raw_status
        if raw_status in steps
        else ("V3_IMPLEMENTATION_IN_PROGRESS" if ledger_only else raw_status or "V3_SPEC_FROZEN")
    )
    current_index = steps.index(current) if current in steps else 0
    return {
        "current": current,
        "steps": [
            {
                "status": step,
                "state": "COMPLETE" if index < current_index else ("CURRENT" if index == current_index else "PENDING"),
            }
            for index, step in enumerate(steps)
        ],
        "human_gate": (
            "POST_2022_ALIGNMENT"
            if current == "AWAITING_POST_2022_ALIGNMENT"
            else "FORMAL_TRAINING_APPROVAL"
            if current_index <= steps.index("AWAITING_V3_FORMAL_TRAINING_APPROVAL")
            else "NONE"
        ),
    }


def _v3_window_rows(
    *,
    config: Mapping[str, Any],
    epochs: list[dict[str, Any]],
    current_window: str | None,
    current_phase: str,
    barrier: Mapping[str, Any],
    state: Mapping[str, Any],
) -> list[dict[str, Any]]:
    complete: dict[tuple[str, str], dict[str, Any]] = {}
    for epoch in epochs:
        for phase in ("train", "validation"):
            for point in epoch[phase]:
                complete[(phase, point["target_month"])] = point
    skipped_rows = _nested(config, "data", "windows", "train", "skipped_targets", default=[])
    skipped = {
        str(item.get("target_month")): str(item.get("reason") or "按合同跳过")
        for item in skipped_rows
        if isinstance(item, Mapping)
    }
    rows = []
    if current_phase == "canary" and current_window:
        rows.append(
            {
                "id": current_window,
                "group": "preformal canary",
                "status": "COMPLETE" if barrier.get("window_progress") == 100 else "RUNNING",
                "progress": float(barrier.get("window_progress") or 0.0),
                "detail": str(barrier.get("label") or "V3 runtime canary"),
            }
        )
    for phase in ("train", "validation"):
        for target in _planned_months(config, phase):
            window_id = f"{phase}:{target}"
            if phase == "train" and target in skipped:
                rows.append(
                    {"id": window_id, "group": phase, "status": "SKIPPED", "progress": 0.0, "detail": skipped[target]}
                )
                continue
            point = complete.get((phase, target))
            if point:
                total = point.get("total")
                detail = "RichLoss ready" if total is None else f"L_total {total:.6f}"
                rows.append(
                    {"id": window_id, "group": phase, "status": "COMPLETE", "progress": 100.0, "detail": detail}
                )
            elif current_window and _same_window(window_id, current_window):
                rows.append(
                    {
                        "id": window_id,
                        "group": phase,
                        "status": "RUNNING",
                        "progress": float(barrier.get("window_progress") or 0.0),
                        "detail": str(barrier.get("label") or "运行中"),
                    }
                )
            else:
                rows.append(
                    {
                        "id": window_id,
                        "group": phase,
                        "status": "PENDING",
                        "progress": 0.0,
                        "detail": "诊断 backward，不更新 Prompt" if phase == "validation" else "待运行",
                    }
                )
    inference_total = len(_planned_months(config, "inference"))
    inference_completed = int(state.get("inference_completed") or state.get("next_inference_window_index") or 0)
    rows.append(
        {
            "id": "inference:2022",
            "group": "inference",
            "status": "COMPLETE"
            if inference_total and inference_completed >= inference_total
            else ("RUNNING" if current_phase == "inference" else "PENDING"),
            "progress": 100.0 * inference_completed / inference_total if inference_total else 0.0,
            "detail": f"{inference_completed}/{inference_total} 个封版月度窗口",
        }
    )
    return rows


def _v3_checkpoint(run_dir: Path) -> tuple[Path | None, dict[str, Any], str]:
    candidates = (
        ("training.active.resume.json", "training_active_resume"),
        ("inference_2022.active.resume.json", "inference_active_resume"),
        ("annual_accepted.v3.json", "annual_accepted_v3"),
    )
    for filename, kind in candidates:
        path = run_dir / filename
        if path.is_file():
            return path, _read_json(path), kind
    return None, {}, "runtime_ledgers"


def _v3_epochs(run_dir: Path, state: Mapping[str, Any]) -> list[dict[str, Any]]:
    epochs: dict[int, dict[str, Any]] = {}
    history = state.get("history") or state.get("training_history")
    if isinstance(history, list):
        for item in history:
            if not isinstance(item, Mapping):
                continue
            row = _v3_epoch_row(item)
            if row["epoch"] > 0:
                epochs[row["epoch"]] = row
    current_epoch = int(state.get("epoch") or 0)
    if current_epoch > 0:
        current = _v3_epoch_row(
            {
                "epoch": current_epoch,
                "train_traces": state.get("current_train_traces"),
                "validation_traces": state.get("current_validation_traces"),
            }
        )
        if current["train"] or current["validation"]:
            epochs[current_epoch] = current
    trace_root = run_dir / "epochs"
    if trace_root.is_dir():
        for path in trace_root.rglob("trace.json"):
            try:
                parts = path.relative_to(run_dir).parts
                epoch = int(parts[1].removeprefix("epoch_"))
                phase = parts[2]
                trace = _read_json(path)
                point = _v3_loss_point(trace, phase=phase)
            except (IndexError, TypeError, ValueError):
                continue
            if point is None or phase not in {"train", "validation"}:
                continue
            row = epochs.setdefault(
                epoch,
                {
                    "epoch": epoch,
                    "verdict": None,
                    "validation_score": None,
                    "patience_after": None,
                    "train": [],
                    "validation": [],
                    "train_mean_total": None,
                    "validation_mean_total": None,
                },
            )
            existing = {item["window_id"] for item in row[phase]}
            if point["window_id"] not in existing:
                row[phase].append(point)
    for row in epochs.values():
        for phase in ("train", "validation"):
            row[phase].sort(key=lambda item: (item["target_month"], item["window_id"]))
            values = [float(item["total"]) for item in row[phase] if item["total"] is not None]
            row[f"{phase}_mean_total"] = fmean(values) if values else None
    return [epochs[key] for key in sorted(epochs)]


def _training_monitor_snapshot_v3(
    *,
    run_dir: Path,
    manifest: Mapping[str, Any],
) -> dict[str, Any]:
    now = datetime.now(UTC)
    config = _resolved_config(manifest) or _v3_project_config()
    checkpoint_path, checkpoint, checkpoint_kind = _v3_checkpoint(run_dir)
    state = _mapping(checkpoint.get("state"))
    records = _v3_ledger_records(run_dir)
    if not state and not records:
        raise FileNotFoundError(f"V3 运行目录没有 checkpoint 或调用账本: {run_dir}")
    epochs = _v3_epochs(run_dir, state)
    current_epoch = int(state.get("epoch") or state.get("best_epoch") or (epochs[-1]["epoch"] if epochs else 0))
    latest_record = max(records, key=lambda item: item["mtime_ns"]) if records else None
    current_phase = str(state.get("phase") or (latest_record or {}).get("phase") or "complete")
    current_window = (
        str(state.get("current_window") or state.get("window_id") or (latest_record or {}).get("window_id") or "")
        or None
    )
    if current_window is None and current_phase in {"train", "validation", "inference"}:
        months = _planned_months(config, current_phase)
        cursor = int(state.get("next_window_index") or 0)
        if cursor < len(months):
            current_window = f"{current_phase}:{months[cursor]}"
    is_canary = current_phase == "canary" or "canary" in run_dir.name.lower()
    timeout_seconds = int(_nested(config, "models", "runtime", "timeout_seconds", default=600))
    barrier = _v3_current_barrier(
        config=config,
        records=records,
        state=state,
        epoch=current_epoch,
        phase=current_phase,
        window_id=current_window,
        timeout_seconds=timeout_seconds,
        now=now,
        is_canary=is_canary,
    )
    windows = _v3_window_rows(
        config=config,
        epochs=epochs,
        current_window=current_window,
        current_phase=current_phase,
        barrier=barrier,
        state=state,
    )
    attempts = _v3_attempt_snapshot(
        config=config,
        records=records,
        epoch=current_epoch,
        windows=windows,
    )
    identity = _mapping(checkpoint.get("identity"))
    config_hash = identity.get("config_hash") or checkpoint.get("config_hash")
    if config_hash is None and records:
        config_hash = records[-1].get("config_hash")
    prompt = _v3_prompt_snapshot(
        run_dir=run_dir,
        manifest=manifest,
        state=state,
        epochs=epochs,
        runtime_config_hash=config_hash,
    )
    topology = _v3_topology(config)
    state_machine = _v3_state_machine(state, ledger_only=not bool(checkpoint))
    acceptance = _mapping(state.get("acceptance") or checkpoint.get("acceptance"))
    raw_checks = acceptance.get("checks")
    check_status: dict[str, str] = {}
    if isinstance(raw_checks, Mapping):
        check_status = {str(key): str(value) for key, value in raw_checks.items()}
    elif isinstance(raw_checks, list):
        for row in raw_checks:
            if isinstance(row, Mapping) and row.get("name"):
                check_status[str(row["name"])] = str(row.get("status") or "PENDING")
    required_checks = _nested(config, "acceptance", "required_checks", default=[])
    required_checks = required_checks if isinstance(required_checks, list) else []
    state_machine["acceptance_checks"] = [
        {"name": str(name), "status": check_status.get(str(name), "PENDING")} for name in required_checks
    ]

    activity_ns = [record["mtime_ns"] for record in records]
    if checkpoint_path is not None:
        activity_ns.append(checkpoint_path.stat().st_mtime_ns)
    if not activity_ns:
        activity_ns.append(run_dir.stat().st_mtime_ns)
    last_activity = datetime.fromtimestamp(max(activity_ns) / 1e9, tz=UTC)
    activity_age = max(0.0, (now - last_activity).total_seconds())
    node_statuses = {node["status"] for node in barrier["nodes"]}
    if "STALE" in node_statuses:
        health, reason = "STALE_OR_INTERRUPTED", "活动节点超过模型超时上限"
    elif "BLOCKED" in node_statuses:
        health, reason = "BLOCKED", "Provider、Schema 或 sandbox 存在 fail-closed 终态"
    elif "RUNNING" in node_statuses:
        health, reason = "ACTIVE", "当前 V3 barrier 存在运行中的节点"
    elif state_machine["current"] == "AWAITING_V3_FORMAL_TRAINING_APPROVAL":
        health, reason = "AWAITING_APPROVAL", "V3 预正式检查完成，等待人工批准正式训练"
    elif state_machine["current"] == "AWAITING_POST_2022_ALIGNMENT":
        health, reason = "AWAITING_ALIGNMENT", "2022 封版推理完成，等待事后对齐"
    elif is_canary and records and all(record["has_success"] for record in records):
        health, reason = "PREFORMAL_READY", "当前 runtime canary 调用账本已成功闭环"
    elif str(state.get("status") or "") in {"V3_ANNUAL_CHECKPOINT_ACCEPTED", "ANNUAL_ACCEPTED"}:
        health, reason = "COMPLETE", "V3 年度 accepted checkpoint 已生成"
    elif activity_age > timeout_seconds + 60 and str(state.get("status") or "").endswith("IN_PROGRESS"):
        health, reason = "IDLE_OR_INTERRUPTED", "运行状态仍在进行中，但目录长时间无活动"
    else:
        health, reason = "CHECKPOINTING", "当前没有活动调用，等待下一 barrier 或 checkpoint"

    identity_hash = str(checkpoint.get("identity_hash") or run_dir.name)
    train_total = int(_nested(config, "data", "windows", "train", "expected_actual_window_count", default=0))
    validation_total = int(_nested(config, "data", "windows", "validation", "expected_window_count", default=0))
    inference_total = int(_nested(config, "data", "windows", "inference", "expected_window_count", default=0))
    current_epoch_row = next((row for row in epochs if row["epoch"] == current_epoch), None)
    train_completed = len((current_epoch_row or {}).get("train") or [])
    validation_completed = len((current_epoch_row or {}).get("validation") or [])
    inference_completed = int(state.get("inference_completed") or state.get("next_inference_window_index") or 0)
    models = {
        role: {
            "model": _nested(config, "models", role, "model", default=""),
            "reasoning_effort": _nested(config, "models", role, "reasoning_effort", default=""),
        }
        for role in ("workflow", "alpha", "beta", "backward")
    }
    return {
        "meta": {
            "monitor_schema_version": "agent_training_monitor.v3",
            "runtime_generation": "v3",
            "snapshot_ts": now.isoformat(),
            "last_activity_at": last_activity.isoformat(),
            "last_activity_age_seconds": activity_age,
            "runtime_health": health,
            "runtime_health_reason": reason,
            "runtime_timeout_seconds": timeout_seconds,
            "checkpoint_kind": checkpoint_kind,
            "checkpoint_schema": checkpoint.get("schema_version") or "ledger-only",
            "identity_hash": identity_hash,
            "config_hash": config_hash,
            "dataset_hash": identity.get("dataset_hash"),
            "saved_at": checkpoint.get("saved_at"),
            "model": "Luna(high) Forward · Sol(high) Backward",
            "models": models,
            "embedding_model": _nested(config, "models", "embedding", "model", default=""),
            "embedding_dimension": int(_nested(config, "models", "embedding", "output_dimension", default=1024)),
            "spec_version": _nested(config, "project", "spec_version", default="3.0.0"),
            "topology": "Forward 8→Fusion→4→1 · Backward 1→4→8 · 13 PromptPatch Gate",
            "run_mode": "preformal_canary" if is_canary else "formal",
        },
        "progress": {
            "status": state_machine["current"],
            "epoch": current_epoch,
            "phase": current_phase,
            "train_completed": train_completed,
            "train_total": train_total,
            "validation_completed": validation_completed,
            "validation_total": validation_total,
            "inference_completed": inference_completed,
            "inference_total": inference_total,
            "nominal_epoch_calls": int(
                _nested(config, "training", "call_contract", "first_fold_calls_per_epoch", default=286)
            ),
            "successful_nodes": attempts["successful_nodes"],
            "active_nodes": attempts["active_attempts"],
            "actual_attempts": attempts["actual_attempts"],
            "settled_attempts": attempts["settled_attempts"],
            "attempt_success_rate": attempts["attempt_success_rate"],
            "prompt_patches": prompt["effective_patch_count"],
            "attempted_prompt_patches": prompt["attempted_patch_count"],
            "activation_recoveries": 0,
            "best_epoch": state.get("best_epoch"),
            "best_validation_score": state.get("best_validation_score"),
            "patience": int(state.get("patience") or 0),
            "current_window": current_window,
            "current_barrier": barrier["label"],
            "current_barrier_stage": barrier["stage"],
            "current_barrier_direction": barrier["direction"],
            "current_barrier_done": barrier["done"],
            "current_barrier_total": barrier["total"],
            "loss_ready_windows": train_completed,
        },
        "windows": windows,
        "replay_windows": _v3_replay_windows(run_dir, records=records, epochs=epochs),
        "current_nodes": barrier["nodes"],
        "roles": attempts["roles"],
        "outcomes": attempts["outcomes"],
        "errors": attempts["errors"],
        "error_classes": attempts["error_classes"],
        "window_attempts": attempts["window_attempts"],
        "epochs": epochs,
        "prompt": prompt,
        "topology": topology,
        "state_machine": state_machine,
        "loss_contract": {
            "formula": "L_total = L_alpha + L_reaction_residual + L_diversity",
            "weights": {"alpha": 1.0, "reaction_residual": 1.0, "diversity": 1.0},
            "alpha_views": ["semantic", "logic", "evidence", "style"],
            "reaction": "nonnegative simplex: Alpha(4) + Beta(4 conflicts)",
            "diversity": "common-theme residualized Alpha/Beta + Beta responsibility entropy",
        },
    }


def training_monitor_snapshot(*, runtime_dir: Path | None = None) -> dict[str, Any]:
    """动态投影最新训练 identity 的完整研究监控状态。"""
    now = datetime.now(UTC)
    run_dir = _resolve_runtime_dir(runtime_dir)
    manifest = _runtime_manifest(run_dir)
    if _runtime_generation(run_dir, manifest) == "v3":
        return _training_monitor_snapshot_v3(run_dir=run_dir, manifest=manifest)
    if not manifest:
        raise FileNotFoundError(f"V2 运行目录缺少 run_manifest.json: {run_dir}")
    config = _resolved_config(manifest)
    embedding_dimension = int(
        _nested(
            config,
            "models",
            "embedding",
            "output_dimension",
            default=1024,
        )
    )
    active_name, annual_name, inference_name = _checkpoint_names(manifest)
    active_path = run_dir / active_name
    annual_path = run_dir / annual_name
    inference_path = run_dir / inference_name
    if active_path.is_file():
        checkpoint_path = active_path
        checkpoint = _read_json(active_path)
        checkpoint_kind = "active_resume"
    elif annual_path.is_file():
        checkpoint_path = annual_path
        checkpoint = _read_json(annual_path)
        checkpoint_kind = "annual_accepted"
    else:
        raise FileNotFoundError(f"训练 checkpoint 不存在: {run_dir}")
    state = checkpoint.get("state")
    if not isinstance(state, Mapping):
        raise ValueError("训练 checkpoint.state 必须是对象")
    inference_checkpoint = _read_json(inference_path) if inference_path.is_file() else None
    inference_state = inference_checkpoint.get("state") if isinstance(inference_checkpoint, Mapping) else None
    inference_state = inference_state if isinstance(inference_state, Mapping) else None

    epochs_by_id: dict[int, dict[str, Any]] = {}
    history = state.get("history") if checkpoint_kind == "active_resume" else state.get("training_history")
    if isinstance(history, list):
        for item in history:
            if not isinstance(item, Mapping):
                continue
            row = _epoch_row(item, embedding_dimension=embedding_dimension)
            if row["epoch"] > 0:
                epochs_by_id[row["epoch"]] = row
    current_epoch = int(state.get("epoch") or state.get("best_epoch") or (max(epochs_by_id) if epochs_by_id else 0))
    if checkpoint_kind == "active_resume" and current_epoch not in epochs_by_id:
        epochs_by_id[current_epoch] = _epoch_row(
            {
                "epoch": current_epoch,
                "train_traces": state.get("current_train_traces"),
                "validation_traces": state.get("current_validation_traces"),
            },
            embedding_dimension=embedding_dimension,
        )
    epochs = [epochs_by_id[key] for key in sorted(epochs_by_id)]
    current_epoch_row = epochs_by_id.get(current_epoch)

    if checkpoint_kind == "active_resume":
        current_phase = str(state.get("phase") or "train")
        cursor = int(state.get("next_window_index") or 0)
    elif inference_state:
        current_phase = "inference"
        cursor = int(inference_state.get("next_window_index") or 0)
    else:
        current_phase = "complete"
        cursor = 0
    skipped = {
        str(item.get("target_month"))
        for item in _nested(config, "data", "windows", "train", "skipped_targets", default=[])
        if isinstance(item, Mapping)
    }
    phase_months = _planned_months(config, current_phase)
    if current_phase == "train":
        phase_months = [month for month in phase_months if month not in skipped]
    current_window_id = (
        f"{current_phase}:{phase_months[cursor]}"
        if current_phase in {"train", "validation", "inference"} and cursor < len(phase_months)
        else None
    )
    records = _ledger_records(run_dir)
    timeout_seconds = int(_nested(config, "models", "workspace", "timeout_seconds", default=600))
    barrier = _current_barrier(
        run_dir=run_dir,
        config=config,
        records=records,
        epoch=current_epoch,
        phase=current_phase,
        window_id=current_window_id,
        timeout_seconds=timeout_seconds,
        now=now,
    )
    prompt = _prompt_snapshot(
        manifest=manifest,
        state=state,
        epochs=epochs,
        checkpoint_kind=checkpoint_kind,
    )
    windows = _window_rows(
        config=config,
        epoch_row=current_epoch_row,
        current_phase=current_phase,
        current_window_id=current_window_id,
        barrier=barrier,
        recoveries=prompt["recoveries"],
        inference_state=inference_state,
    )
    attempts = _attempt_snapshot(
        config=config,
        records=records,
        current_epoch=current_epoch,
        windows=windows,
    )

    activity_mtimes = [checkpoint_path.stat().st_mtime_ns]
    activity_mtimes.extend(record["mtime_ns"] for record in records)
    if inference_path.is_file():
        activity_mtimes.append(inference_path.stat().st_mtime_ns)
    last_activity = datetime.fromtimestamp(max(activity_mtimes) / 1e9, tz=UTC)
    last_activity_age = max(0.0, (now - last_activity).total_seconds())
    current_node_statuses = {node["status"] for node in barrier["nodes"]}
    if "STALE" in current_node_statuses:
        runtime_health = "STALE_OR_INTERRUPTED"
        health_reason = "checkpoint仍为RUNNING，但活动节点已超过模型超时上限"
    elif "RUNNING" in current_node_statuses:
        runtime_health = "ACTIVE"
        health_reason = "当前 barrier 存在运行中的节点"
    elif current_phase == "complete" or str(state.get("status")) == "ANNUAL_ACCEPTED":
        runtime_health = "COMPLETE"
        health_reason = "年度训练 checkpoint 已完成"
    elif str(state.get("status")) == "RUNNING" and last_activity_age > timeout_seconds + 60:
        runtime_health = "IDLE_OR_INTERRUPTED"
        health_reason = "checkpoint仍为RUNNING，但运行目录长时间无活动"
    else:
        runtime_health = "CHECKPOINTING"
        health_reason = "当前无活动调用，等待下一 barrier/checkpoint"

    identity = checkpoint.get("identity")
    identity = identity if isinstance(identity, Mapping) else {}
    train_total = int(
        _nested(
            config,
            "data",
            "windows",
            "train",
            "expected_actual_window_count",
            default=0,
        )
    )
    validation_total = int(
        _nested(
            config,
            "data",
            "windows",
            "validation",
            "expected_window_count",
            default=0,
        )
    )
    inference_total = len(_planned_months(config, "inference"))
    inference_completed = int((inference_state or {}).get("next_window_index") or 0)
    train_completed = len((current_epoch_row or {}).get("train") or [])
    validation_completed = len((current_epoch_row or {}).get("validation") or [])
    nominal_epoch_calls = int(
        _nested(
            config,
            "training",
            "call_contract",
            "first_fold_calls_per_epoch",
            default=0,
        )
    )
    semantic_count = len(_expected_nodes(config)["semantic"])
    generation_count = len(_expected_nodes(config)["generation"])
    backward_count = len(_expected_nodes(config)["backward"])
    return {
        "meta": {
            "monitor_schema_version": "agent_training_monitor.v2_compat",
            "runtime_generation": "v2",
            "snapshot_ts": now.isoformat(),
            "last_activity_at": last_activity.isoformat(),
            "last_activity_age_seconds": last_activity_age,
            "runtime_health": runtime_health,
            "runtime_health_reason": health_reason,
            "runtime_timeout_seconds": timeout_seconds,
            "checkpoint_kind": checkpoint_kind,
            "checkpoint_schema": checkpoint.get("schema_version"),
            "identity_hash": checkpoint.get("identity_hash") or run_dir.name,
            "config_hash": identity.get("config_hash"),
            "dataset_hash": identity.get("dataset_hash"),
            "saved_at": checkpoint.get("saved_at"),
            "model": _nested(config, "models", "workspace", "model", default=""),
            "embedding_model": _nested(config, "models", "embedding", "model", default=""),
            "embedding_dimension": embedding_dimension,
            "spec_version": identity.get("spec_version"),
            "topology": (f"1×{semantic_count} semantic → 1×{generation_count} generation → {backward_count} backward"),
        },
        "progress": {
            "status": state.get("status") or checkpoint_kind.upper(),
            "epoch": current_epoch,
            "phase": current_phase,
            "train_completed": train_completed,
            "train_total": train_total,
            "validation_completed": validation_completed,
            "validation_total": validation_total,
            "inference_completed": inference_completed,
            "inference_total": inference_total,
            "nominal_epoch_calls": nominal_epoch_calls,
            "successful_nodes": attempts["successful_nodes"],
            "active_nodes": attempts["active_attempts"],
            "actual_attempts": attempts["actual_attempts"],
            "settled_attempts": attempts["settled_attempts"],
            "attempt_success_rate": attempts["attempt_success_rate"],
            "prompt_patches": prompt["effective_patch_count"],
            "attempted_prompt_patches": prompt["attempted_patch_count"],
            "activation_recoveries": len(prompt["recoveries"]),
            "best_epoch": state.get("best_epoch"),
            "best_validation_score": state.get("best_validation_score"),
            "patience": int(state.get("patience") or 0),
            "current_window": current_window_id,
            "current_barrier": barrier["label"],
            "current_barrier_done": barrier["done"],
            "current_barrier_total": barrier["total"],
            "loss_ready_windows": train_completed,
        },
        "windows": windows,
        "replay_windows": _v3_replay_windows(run_dir, records=[], epochs=epochs, payload_output_kind="v2_heads"),
        "current_nodes": barrier["nodes"],
        "roles": attempts["roles"],
        "outcomes": attempts["outcomes"],
        "errors": attempts["errors"],
        "window_attempts": attempts["window_attempts"],
        "epochs": epochs,
        "prompt": prompt,
        "semantic_mse": {
            "unit": "normalized_embedding_vector",
            "assignment": "dynamic_nearest_head",
            "formula": "mean_report(min_head(mean_dimension((teacher-head)^2)))",
            "cosine_relation": "1-cosine=(embedding_dimension/2)*mse",
        },
        "error_classes": [],
        "topology": {},
        "state_machine": {},
        "loss_contract": {
            "formula": "Semantic + Residual + Correlation",
            "weights": {"semantic": 1.0, "residual": 1.0, "correlation": 1.0},
        },
    }


def training_prompt_catalog_snapshot(*, runtime_dir: Path | None = None) -> dict[str, Any]:
    """按需返回 V3 Forward 13 + Backward 13 的完整系统 Prompt。"""

    run_dir = _resolve_runtime_dir(runtime_dir)
    manifest = _runtime_manifest(run_dir)
    if _runtime_generation(run_dir, manifest) != "v3":
        raise ValueError("26 Agent Prompt 审计仅适用于 V3 runtime")
    return _v3_prompt_catalog(run_dir=run_dir, manifest=manifest)


def _v3_trace_output_snapshot(
    *,
    trace_path: Path,
    epoch: int,
    phase: str,
    window_id: str,
) -> dict[str, Any]:
    trace = _read_json(trace_path)
    alpha_outputs = trace.get("alpha_outputs")
    if not isinstance(alpha_outputs, list) or not alpha_outputs:
        raise ValueError(f"V3 训练 trace 缺少 alpha_outputs: {trace_path}")
    alpha_reports = []
    for index, output in enumerate(alpha_outputs):
        if not isinstance(output, Mapping):
            raise ValueError(f"alpha_outputs[{index}] 必须是对象")
        report_text = str(output.get("report_text") or "").strip()
        if not report_text:
            raise ValueError(f"alpha_outputs[{index}] 缺少完整报告正文")
        alpha_reports.append(
            {
                "report_index": index,
                "report_label": f"A{index + 1}",
                "node_id": str(output.get("node_id") or f"alpha_node{index + 1:02d}"),
                "report_text": report_text,
                "evidence_refs": _text_list(output.get("evidence_refs")),
                "causal_refs": _text_list(output.get("causal_refs")),
                "conflict_refs": _text_list(output.get("conflict_refs")),
                "anonymous_block_refs": _text_list(output.get("anonymous_block_refs")),
                "claim_attribution": output.get("claim_attribution")
                if isinstance(output.get("claim_attribution"), list)
                else [],
                "invalidation_conditions": _text_list(output.get("invalidation_conditions")),
                "unresolved_questions": _text_list(output.get("unresolved_questions")),
                "output_hash": output.get("output_hash"),
            }
        )
    beta_output = _mapping(trace.get("beta_output"))
    conflicts = beta_output.get("conflicts")
    conflicts = conflicts if isinstance(conflicts, list) else []
    beta_conflicts = []
    for index, conflict in enumerate(conflicts):
        if not isinstance(conflict, Mapping):
            continue
        beta_conflicts.append(
            {
                "conflict_index": index,
                "conflict_label": f"C{index + 1}",
                "conflict_id": conflict.get("conflict_id"),
                "conflict_text": conflict.get("conflict_text"),
                "force_a": conflict.get("force_a"),
                "force_b": conflict.get("force_b"),
                "binding_constraint": conflict.get("binding_constraint"),
                "transmission_path": conflict.get("transmission_path"),
                "horizon": conflict.get("horizon"),
                "invalidation_conditions": _text_list(conflict.get("invalidation_conditions")),
                "uncertainty": conflict.get("uncertainty"),
                "alpha_claim_refs": _text_list(conflict.get("alpha_claim_refs")),
            }
        )
    fusion = _mapping(trace.get("fusion"))
    point = _v3_loss_point(trace, phase=phase)
    matrices = point.get("matrices") if point else {}
    return {
        "output_kind": "v3_alpha_beta",
        "payload_persisted": True,
        "epoch": epoch,
        "phase": phase,
        "window_id": window_id,
        "trace_hash": trace.get("trace_hash"),
        "prompt_start_hash": trace.get("prompt_start_hash"),
        "prompt_end_hash": trace.get("prompt_end_hash"),
        "alpha_reports": alpha_reports,
        "beta_conflicts": beta_conflicts,
        "beta_node_id": beta_output.get("node_id"),
        "beta_output_hash": beta_output.get("output_hash"),
        "fusion": {
            "source_block_count": fusion.get("source_block_count"),
            "duplicate_count": fusion.get("duplicate_count"),
            "retained_count": fusion.get("retained_count"),
            "truncated_count": fusion.get("truncated_count"),
            "visible_payload_hash": fusion.get("visible_payload_hash"),
            "sidecar_hash": fusion.get("sidecar_hash"),
        },
        "matrices": matrices,
        "reaction": point
        and {
            "beta_marginal_improvement": point.get("beta_marginal_improvement"),
            "beta_responsibility_entropy": point.get("beta_responsibility_entropy"),
            "beta_responsibility": point.get("beta_responsibility"),
        },
        # V2 API 客户端兼容字段；V3 前端读取 alpha_reports/beta_conflicts。
        "heads": [],
        "alpha_correlation_matrix": (
            (matrices or {}).get("alpha_residual") or (matrices or {}).get("alpha_original") or []
        ),
        "beta_correlation_matrix": (
            (matrices or {}).get("beta_residual") or (matrices or {}).get("beta_original") or []
        ),
    }


def _v3_jsonl_rows(path: Path, *, limit: int) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        try:
            value = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            rows.append(value)
        if len(rows) >= limit:
            break
    return rows


def _v3_ledger_call_detail(run_dir: Path, record: Mapping[str, Any]) -> dict[str, Any]:
    """把单个调用账本折叠成前端可读的审计事实, 不臆造未落盘的正文。"""

    ledger_path = run_dir / str(record["path"])
    ledger = _read_json(ledger_path)
    node_id = str(record["node_id"])
    audit_dir = ledger_path.parent / "audit" / f"{node_id}.attempts"
    attempts_raw = ledger.get("attempts")
    attempts_raw = attempts_raw if isinstance(attempts_raw, list) else []
    attempts: list[dict[str, Any]] = []
    commands: list[dict[str, Any]] = []
    usage_total: Counter[str] = Counter()
    for attempt in attempts_raw:
        if not isinstance(attempt, Mapping):
            continue
        usage = attempt.get("usage")
        if isinstance(usage, Mapping):
            for key, value in usage.items():
                if isinstance(value, int | float):
                    usage_total[str(key)] += int(value)
        command_events = attempt.get("command_events")
        command_events = command_events if isinstance(command_events, list) else []
        mcp_events = attempt.get("mcp_events")
        mcp_events = mcp_events if isinstance(mcp_events, list) else []
        for event in command_events:
            if not isinstance(event, Mapping) or len(commands) >= 60:
                continue
            argv = event.get("argv")
            argv = [str(item) for item in argv] if isinstance(argv, list) else []
            commands.append(
                {
                    "attempt": event.get("attempt"),
                    "event_id": event.get("event_id"),
                    "cwd": event.get("cwd"),
                    "exit_code": event.get("exit_code"),
                    "command": " ".join(argv[-1:]) or " ".join(argv),
                    "stdout_hash": event.get("stdout_hash"),
                }
            )
        attempts.append(
            {
                "attempt": attempt.get("attempt"),
                "status": attempt.get("status"),
                "started_at": attempt.get("started_at"),
                "ended_at": attempt.get("ended_at"),
                "wall_time_ms": attempt.get("wall_time_ms"),
                "activation_hash": attempt.get("activation_hash"),
                "response_hash": attempt.get("response_hash"),
                "stdout_hash": attempt.get("stdout_hash"),
                "event_ledger_hash": attempt.get("event_ledger_hash"),
                "event_ledger_path": attempt.get("event_ledger_path"),
                "sandbox_audit_hash": attempt.get("sandbox_audit_hash"),
                "usage": usage if isinstance(usage, Mapping) else {},
                "command_event_count": len(command_events),
                "mcp_event_count": len(mcp_events),
            }
        )
    data_access = [
        {
            "logical_table": row.get("logical_table"),
            "input_path": row.get("input_path"),
            "access_mode": row.get("access_mode"),
            "pit_upper_bound": row.get("pit_upper_bound"),
            "row_count": row.get("row_count"),
            "payload_hash": row.get("payload_hash"),
        }
        for row in _v3_jsonl_rows(audit_dir / "data_access_ledger.jsonl", limit=80)
    ]
    sandbox_audit = _read_json(audit_dir / "sandbox_audit.json") if (audit_dir / "sandbox_audit.json").is_file() else {}
    stage = str(record["stage"])
    return {
        "stage": stage,
        "stage_label": V3_STAGE_LABELS.get(stage, stage),
        "direction": "forward" if stage in V3_LEDGER_STAGES[:3] else "backward",
        "node_id": node_id,
        "call_id": ledger.get("call_id"),
        "model": ledger.get("model"),
        "model_role": ledger.get("model_role"),
        "reasoning_effort": ledger.get("reasoning_effort"),
        "cli_version": ledger.get("cli_version"),
        "expected_schema": ledger.get("expected_schema"),
        "last_status": record["last_status"],
        "has_success": record["has_success"],
        "attempt_count": record["attempt_count"],
        "ledger_relpath": str(record["path"]),
        "hashes": {
            "ledger_hash": ledger.get("ledger_hash"),
            "system_prompt_hash": ledger.get("system_prompt_hash"),
            "request_hash": ledger.get("request_hash"),
            "output_schema_hash": ledger.get("output_schema_hash"),
            "native_output_schema_hash": ledger.get("native_output_schema_hash"),
            "command_contract_hash": ledger.get("command_contract_hash"),
            "sandbox_profile_contract_hash": ledger.get("sandbox_profile_contract_hash"),
            "sandbox_input_manifest_hash": ledger.get("sandbox_input_manifest_hash"),
        },
        "terminal_error": ledger.get("terminal_error"),
        "attempts": attempts,
        "commands": commands,
        "data_access": data_access,
        "sandbox_audit": sandbox_audit,
        "usage_total": dict(usage_total),
    }


def _v3_ledger_output_snapshot(
    *,
    run_dir: Path,
    epoch: int,
    phase: str,
    window_id: str,
) -> dict[str, Any]:
    """正文未落盘的窗口 (预正式 canary 等) 只回放调用账本事实, 不伪造 Alpha/Beta 原文。"""

    records = [
        record
        for record in _v3_ledger_records(run_dir)
        if int(record["epoch"]) == epoch
        and str(record["phase"]) == phase
        and _same_window(str(record["window_id"]), window_id)
    ]
    if not records:
        raise FileNotFoundError(f"窗口既无 trace 正文也无调用账本: epoch={epoch} phase={phase} window={window_id}")
    records.sort(key=lambda item: (V3_LEDGER_STAGES.index(str(item["stage"])), str(item["node_id"])))
    calls = [_v3_ledger_call_detail(run_dir, record) for record in records]
    stage_summary = [
        {
            "stage": stage,
            "stage_label": V3_STAGE_LABELS.get(stage, stage),
            "calls": len(group),
            "attempts": sum(int(row["attempt_count"]) for row in group),
            "success": sum(1 for row in group if row["has_success"]),
        }
        for stage in V3_LEDGER_STAGES
        if (group := [row for row in calls if row["stage"] == stage])
    ]
    usage_total: Counter[str] = Counter()
    for call in calls:
        usage_total.update(call["usage_total"])
    return {
        "output_kind": "v3_ledger_only",
        "payload_persisted": False,
        "payload_absence_reason": (
            "该窗口只落盘 hash-only 调用账本 (预正式 canary 形态)，runner 未持久化 Alpha 报告与 Beta 矛盾正文；"
            "以下为账本内可回放的运行事实。"
        ),
        "epoch": epoch,
        "phase": phase,
        "window_id": window_id,
        "run_identity": run_dir.name,
        "trace_hash": None,
        "prompt_start_hash": None,
        "prompt_end_hash": None,
        "ledger_calls": calls,
        "stage_summary": stage_summary,
        "usage_total": dict(usage_total),
        # 与 v3_alpha_beta / v2_heads 保持同一响应外形，供前端统一渲染空态。
        "alpha_reports": [],
        "beta_conflicts": [],
        "heads": [],
        "matrices": {},
        "alpha_correlation_matrix": [],
        "beta_correlation_matrix": [],
    }


def _training_output_text_snapshot_v3(
    *,
    run_dir: Path,
    epoch: int,
    phase: str,
    window_id: str,
) -> dict[str, Any]:
    trace_path = _v3_trace_path_or_none(run_dir, epoch=epoch, phase=phase, window_id=window_id)
    if trace_path is not None and trace_path.is_file():
        return _v3_trace_output_snapshot(
            trace_path=trace_path,
            epoch=epoch,
            phase=phase,
            window_id=window_id,
        )
    return _v3_ledger_output_snapshot(
        run_dir=run_dir,
        epoch=epoch,
        phase=phase,
        window_id=window_id,
    )


def training_head_text_snapshot(
    *,
    epoch: int,
    phase: str,
    window_id: str,
    runtime_dir: Path | None = None,
) -> dict[str, Any]:
    """按需读取单窗口报告/矛盾原文，避免污染周期监控快照。"""
    run_dir = _resolve_runtime_dir(runtime_dir)
    manifest = _runtime_manifest(run_dir)
    if _runtime_generation(run_dir, manifest) == "v3":
        return _training_output_text_snapshot_v3(
            run_dir=run_dir,
            epoch=epoch,
            phase=phase,
            window_id=window_id,
        )
    trace_path = _trace_path(
        run_dir,
        epoch=epoch,
        phase=phase,
        window_id=window_id,
    )
    trace = _read_json(trace_path)
    outputs = trace.get("generation_outputs")
    if not isinstance(outputs, list) or not outputs:
        raise ValueError(f"训练 trace 缺少 generation_outputs: {trace_path}")

    heads: list[dict[str, Any]] = []
    for index, output in enumerate(outputs):
        if not isinstance(output, Mapping):
            raise ValueError(f"generation_outputs[{index}] 必须是对象")
        alpha_text = str(output.get("alpha_text") or "").strip()
        beta_text = str(output.get("beta_text") or "").strip()
        if not alpha_text or not beta_text:
            raise ValueError(f"generation_outputs[{index}] 缺少 alpha/beta 原文")
        heads.append(
            {
                "head_index": index,
                "head_label": f"H{index + 1}",
                "node_id": str(output.get("node_id") or f"head_{index + 1}"),
                "alpha_text": alpha_text,
                "beta_text": beta_text,
                "semantic_node_ids": _text_list(output.get("semantic_node_ids")),
                "evidence_refs": _text_list(output.get("evidence_refs")),
                "invalidation_conditions": _text_list(output.get("invalidation_conditions")),
                "unresolved_residual": _text_list(output.get("unresolved_residual")),
                "output_hash": output.get("output_hash"),
            }
        )

    rich_loss = trace.get("rich_loss")
    rich_loss = rich_loss if isinstance(rich_loss, Mapping) else {}
    return {
        "output_kind": "v2_heads",
        "payload_persisted": True,
        "epoch": epoch,
        "phase": phase,
        "window_id": window_id,
        "trace_hash": trace.get("trace_hash"),
        "prompt_start_hash": trace.get("prompt_start_hash"),
        "prompt_end_hash": trace.get("prompt_end_hash"),
        "alpha_correlation_matrix": _correlation_matrix(rich_loss.get("alpha_correlation_matrix")),
        "beta_correlation_matrix": _correlation_matrix(rich_loss.get("beta_correlation_matrix")),
        "heads": heads,
    }
