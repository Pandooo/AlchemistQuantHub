"""价格湍流线性模型的严格样本外预测评价器。

本脚本只消费 ``train_linear.py`` 生成的 PIT research cache 与 exact-month
artifact。评价样本沿用冻结的全局五交易日锚点，避免另造一套特征计算路径；
未来标签仍由训练器的唯一实现生成，不进入 Factor Dependency。

输出包括逐桶预测、年度/全期指标、月度机制增量、日期块 bootstrap 置信区间、
标签分解诊断和 artifact 审计。bootstrap 参数没有写入 SPEC，必须由命令行显式
给出，脚本不提供隐式默认值。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, Final

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score


def _load_training_module() -> ModuleType:
    path = Path(__file__).resolve().with_name("train_linear.py")
    name = "_aqh_price_turbulence_train_linear"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载训练器: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


training = _load_training_module()

STAGES: Final = tuple(zip(("M0", "M1", "M2", "M3"), training.STAGE_FEATURE_COUNTS, strict=True))
STAGE_PAIRS: Final = (("M0", "M1"), ("M1", "M2"), ("M2", "M3"))
DIAGNOSTIC_TARGETS: Final = ("y_log", "y_rv", "y_trend", "y_rough", "y_anchor")
PREDICTION_FORMAT: Final = "price_turbulence_prediction_evaluation_v1"


class EvaluationContractError(RuntimeError):
    """评价输入、artifact 或冻结口径不一致。"""


def _canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write_parquet(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        frame.to_parquet(tmp)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _stable_sigmoid(values: np.ndarray) -> np.ndarray:
    linear = np.asarray(values, dtype=np.float64)
    result = np.empty_like(linear)
    positive = linear >= 0.0
    result[positive] = 1.0 / (1.0 + np.exp(-linear[positive]))
    exp_value = np.exp(linear[~positive])
    result[~positive] = exp_value / (1.0 + exp_value)
    return result


def _transform_stage(
    values: np.ndarray,
    arrays: Mapping[str, np.ndarray],
    head: str,
    stage: str,
    endpoint: int,
    indicator_mask: np.ndarray,
) -> np.ndarray:
    prefix = f"{head}_{stage.lower()}"
    raw = np.asarray(values[:, :endpoint], dtype=np.float64)
    fill = np.asarray(arrays[f"{prefix}_fill"], dtype=np.float64)
    scale = np.asarray(arrays[f"{prefix}_scale"], dtype=np.float64)
    constant = np.asarray(arrays[f"{prefix}_constant"], dtype=bool)
    indicator = np.asarray(indicator_mask[:endpoint], dtype=bool)
    if raw.shape[1] != endpoint or any(item.shape != (endpoint,) for item in (fill, scale, constant)):
        raise EvaluationContractError(f"{head}/{stage} 模型或输入 shape 不匹配")
    if not np.isfinite(raw[:, indicator]).all() or not np.isin(raw[:, indicator], (0.0, 1.0)).all():
        raise EvaluationContractError(f"{head}/{stage} 缺失指示列不是完整0/1")
    transformed = np.empty_like(raw)
    transformed[:, indicator] = raw[:, indicator]
    continuous = ~indicator
    filled = np.where(np.isfinite(raw[:, continuous]), raw[:, continuous], fill[continuous])
    continuous_constant = constant[continuous]
    scaled = np.zeros_like(filled)
    nonconstant = ~continuous_constant
    if not np.all(scale[continuous][nonconstant] > 0.0):
        raise EvaluationContractError(f"{head}/{stage} 非常数连续列scale必须为正")
    scaled[:, nonconstant] = (filled[:, nonconstant] - fill[continuous][nonconstant]) / scale[continuous][nonconstant]
    transformed[:, continuous] = np.clip(scaled, -8.0, 8.0)
    if not np.isfinite(transformed).all():
        raise EvaluationContractError(f"{head}/{stage} 变换后存在非有限特征")
    return transformed


def _decode_manifest(arrays: Mapping[str, np.ndarray]) -> dict[str, Any]:
    if "manifest_json" not in arrays:
        raise EvaluationContractError("artifact 缺 manifest_json")
    raw = np.asarray(arrays["manifest_json"])
    if raw.ndim != 0 or raw.dtype.kind not in {"U", "S"}:
        raise EvaluationContractError("artifact manifest_json 必须是UTF-8标量")
    value = raw.item()
    text = value.decode("utf-8") if isinstance(value, bytes) else str(value)
    manifest = json.loads(text)
    if not isinstance(manifest, dict):
        raise EvaluationContractError("artifact manifest_json 必须解码为object")
    return manifest


def _artifact_registry() -> dict[str, Any]:
    path = training._artifact_output_dir() / "monthly_registry.json"
    if not path.is_file():
        raise EvaluationContractError(f"缺月度artifact registry: {path}")
    registry = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(registry, dict) or not isinstance(registry.get("months"), dict):
        raise EvaluationContractError("月度artifact registry格式无效")
    return registry


def _load_artifact(
    month: str,
    *,
    contract: Any,
    calendar: pd.DatetimeIndex,
    registry: Mapping[str, Any],
) -> tuple[dict[str, np.ndarray], dict[str, Any], dict[str, Any]]:
    plan = training.make_month_plan(month, calendar)
    path = training._artifact_output_dir() / f"{month}.pt"
    entry = registry.get("months", {}).get(month)
    if not path.is_file() or not isinstance(entry, Mapping):
        raise EvaluationContractError(f"缺 exact-month artifact 或registry项: {month}")
    if entry.get("path") != path.name or entry.get("sha256") != _sha256_file(path):
        raise EvaluationContractError(f"artifact与registry哈希不一致: {month}")
    arrays = training._load_safe_npz(path)
    manifest = _decode_manifest(arrays)
    payload = {name: value for name, value in arrays.items() if name != "manifest_json"}
    if manifest.get("payload_hash") != training._payload_hash(payload):
        raise EvaluationContractError(f"artifact payload_hash不一致: {month}")
    visible_calendar = calendar[calendar <= plan.serving_start]
    contract.module._validate_artifact_manifest(
        manifest,
        plan.serving_start,
        month,
        visible_calendar,
    )
    return (
        payload,
        manifest,
        {
            "month": month,
            "path": str(path),
            "sha256": entry["sha256"],
            "manifest_sha256": manifest["manifest_hash"],
            "payload_sha256": manifest["payload_hash"],
            "train_asof": manifest["train_asof"],
            "max_feature_anchor": manifest["max_feature_anchor"],
            "serving_start": manifest["serving_start"],
            "serving_end": manifest["serving_end"],
            "training_source_sha256": manifest["training_source_sha256"],
        },
    )


def _predict_month(
    frame: pd.DataFrame,
    arrays: Mapping[str, np.ndarray],
    contract: Any,
) -> pd.DataFrame:
    values = frame.loc[:, list(contract.feature_names)].to_numpy(dtype=np.float64)
    output = frame.loc[
        :,
        [
            "y_level",
            "y_log",
            "y_rv",
            "y_trend",
            "y_rough",
            "y_anchor",
            "risk_set",
            "hazard_event",
        ],
    ].copy()
    for stage, endpoint in STAGES:
        for head in ("hazard", "severity"):
            transformed = _transform_stage(
                values,
                arrays,
                head,
                stage,
                endpoint,
                contract.indicator_mask,
            )
            prefix = f"{head}_{stage.lower()}"
            coef = np.asarray(arrays[f"{prefix}_coef"], dtype=np.float64)
            intercept = float(np.asarray(arrays[f"{prefix}_intercept"]).reshape(-1)[0])
            linear = transformed @ coef + intercept
            if head == "hazard":
                prediction = _stable_sigmoid(linear)
                prediction = np.where(output["risk_set"].fillna(False).to_numpy(), prediction, np.nan)
            else:
                with np.errstate(over="ignore", invalid="ignore"):
                    prediction = np.maximum(np.expm1(linear), 0.0)
            if np.isinf(prediction).any():
                raise EvaluationContractError(f"{head}/{stage} 推理产生无穷值")
            output[f"{head}_{stage.lower()}"] = prediction
    return output


def _date_weights(frame: pd.DataFrame, multiplicity: Mapping[pd.Timestamp, int] | None = None) -> np.ndarray:
    dates = pd.DatetimeIndex(frame.index.get_level_values("date")).normalize()
    counts = pd.Series(1, index=dates).groupby(level=0).sum()
    if multiplicity is None:
        raw = np.asarray([1.0 / float(counts.loc[date]) for date in dates], dtype=np.float64)
    else:
        raw = np.asarray(
            [float(multiplicity.get(date, 0)) / float(counts.loc[date]) for date in dates],
            dtype=np.float64,
        )
    if not np.isfinite(raw).all() or raw.sum() <= 0.0:
        raise EvaluationContractError("日期等权权重为空或无效")
    return raw / raw.mean()


def _weighted_calibration(
    target: np.ndarray,
    probability: np.ndarray,
    weight: np.ndarray,
) -> tuple[float, float]:
    lower = np.nextafter(0.0, 1.0)
    upper = np.nextafter(1.0, 0.0)
    logit = np.log(np.clip(probability, lower, upper)) - np.log1p(-np.clip(probability, lower, upper))
    design = np.column_stack((np.ones(len(logit), dtype=np.float64), logit))
    prevalence = float(np.average(target, weights=weight))
    prevalence = float(np.clip(prevalence, lower, upper))
    beta = np.asarray([math.log(prevalence / (1.0 - prevalence)), 1.0], dtype=np.float64)
    tolerance = math.sqrt(np.finfo(np.float64).eps)
    for _ in range(100):
        fitted = _stable_sigmoid(design @ beta)
        gradient = design.T @ (weight * (fitted - target))
        curvature = weight * fitted * (1.0 - fitted)
        hessian = design.T @ (design * curvature[:, None])
        step = np.linalg.lstsq(hessian, gradient, rcond=None)[0]
        if not np.isfinite(step).all():
            return float("nan"), float("nan")
        candidate = beta - step
        if np.max(np.abs(step)) <= tolerance * (1.0 + np.max(np.abs(beta))):
            beta = candidate
            break
        beta = candidate
    if not np.isfinite(beta).all():
        return float("nan"), float("nan")
    return float(beta[0]), float(beta[1])


def _daily_ic(
    frame: pd.DataFrame,
    prediction: str,
    target: str,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for date, group in frame[[prediction, target]].dropna().groupby(level="date", sort=True):
        if len(group) < 3 or group[prediction].nunique() < 2 or group[target].nunique() < 2:
            continue
        rows.append(
            {
                "date": pd.Timestamp(date).normalize(),
                "pearson": float(group[prediction].corr(group[target], method="pearson")),
                "rank": float(group[prediction].corr(group[target], method="spearman")),
            }
        )
    return pd.DataFrame(rows).set_index("date") if rows else pd.DataFrame(columns=["pearson", "rank"])


def _paired_daily_delta(
    frame: pd.DataFrame,
    previous: str,
    current: str,
    *,
    head: str,
    metric: str,
) -> pd.Series:
    """先在同日同样本算阶段差，再交给日期块 bootstrap。

    这样“日期块”重采样的是每日横截面预测增量，而不是把百万级股票日
    样本反复物理复制；每个日期仍然只有一票，不受扩池后股票数影响。
    """

    target = "hazard_event" if head == "hazard" else "y_level"
    work = frame[[previous, current, target]].dropna()
    rows: list[tuple[pd.Timestamp, float]] = []
    for date, group in work.groupby(level="date", sort=True):
        y = group[target].to_numpy(dtype=np.float64)
        old = group[previous].to_numpy(dtype=np.float64)
        new = group[current].to_numpy(dtype=np.float64)
        if head == "hazard" and metric == "roc_auc":
            if len(np.unique(y)) != 2:
                continue
            delta = float(roc_auc_score(y, new) - roc_auc_score(y, old))
        elif head == "hazard" and metric == "brier":
            delta = float(np.mean(np.square(y - old)) - np.mean(np.square(y - new)))
        elif head == "severity" and metric in {"rank_ic", "pearson_ic"}:
            if len(group) < 3 or np.unique(y).size < 2 or np.unique(old).size < 2 or np.unique(new).size < 2:
                continue
            method = "spearman" if metric == "rank_ic" else "pearson"
            old_ic = group[previous].corr(group[target], method=method)
            new_ic = group[current].corr(group[target], method=method)
            delta = float(new_ic - old_ic)
        else:
            raise ValueError(f"不支持的机制指标: head={head}, metric={metric}")
        if np.isfinite(delta):
            rows.append((pd.Timestamp(date).normalize(), delta))
    if not rows:
        raise EvaluationContractError(f"{head}/{metric} 没有有效的逐日配对增量")
    return pd.Series(
        [value for _, value in rows],
        index=pd.DatetimeIndex([date for date, _ in rows], name="date"),
        name="delta",
        dtype=np.float64,
    )


def _cross_sectional_deciles(
    frame: pd.DataFrame,
    prediction: str,
    target: str,
    multiplicity: Mapping[pd.Timestamp, int] | None = None,
) -> list[dict[str, Any]]:
    work = frame[[prediction, target]].dropna().copy()
    if work.empty:
        return []
    rank = work[prediction].groupby(level="date", sort=False).rank(method="first", pct=True)
    work["decile"] = np.minimum(np.ceil(rank.to_numpy() * 10.0).astype(int), 10)
    weight = _date_weights(work, multiplicity)
    work["weight"] = weight
    rows: list[dict[str, Any]] = []
    for decile, group in work.groupby("decile", sort=True):
        rows.append(
            {
                "decile": int(decile),
                "target_mean": float(np.average(group[target], weights=group["weight"])),
                "sample_count": int(len(group)),
            }
        )
    return rows


def _hazard_metrics(
    frame: pd.DataFrame,
    prediction: str,
    *,
    multiplicity: Mapping[pd.Timestamp, int] | None = None,
) -> dict[str, Any]:
    work = frame[[prediction, "hazard_event", "hazard_base_rate"]].dropna()
    if work.empty or work["hazard_event"].nunique() != 2:
        raise EvaluationContractError(f"Hazard评价样本为空或仅一类: {prediction}")
    target = work["hazard_event"].to_numpy(dtype=np.float64)
    probability = work[prediction].to_numpy(dtype=np.float64)
    baseline = work["hazard_base_rate"].to_numpy(dtype=np.float64)
    weight = _date_weights(work, multiplicity)
    brier = float(np.average(np.square(target - probability), weights=weight))
    baseline_brier = float(np.average(np.square(target - baseline), weights=weight))
    intercept, slope = _weighted_calibration(target, probability, weight)
    return {
        "sample_count": int(len(work)),
        "date_count": int(work.index.get_level_values("date").nunique()),
        "event_count": int(target.sum()),
        "event_rate": float(np.average(target, weights=weight)),
        "roc_auc": float(roc_auc_score(target, probability, sample_weight=weight)),
        "pr_auc": float(average_precision_score(target, probability, sample_weight=weight)),
        "brier": brier,
        "baseline_brier": baseline_brier,
        "brier_skill": float(1.0 - brier / baseline_brier) if baseline_brier > 0.0 else float("nan"),
        "calibration_intercept": intercept,
        "calibration_slope": slope,
        "deciles": _cross_sectional_deciles(work, prediction, "hazard_event", multiplicity),
    }


def _severity_metrics(
    frame: pd.DataFrame,
    prediction: str,
    target: str = "y_level",
    *,
    multiplicity: Mapping[pd.Timestamp, int] | None = None,
) -> dict[str, Any]:
    work = frame[[prediction, target]].dropna()
    if work.empty:
        raise EvaluationContractError(f"Severity评价样本为空: {prediction}/{target}")
    actual = work[target].to_numpy(dtype=np.float64)
    forecast = work[prediction].to_numpy(dtype=np.float64)
    weight = _date_weights(work, multiplicity)
    mean = float(np.average(actual, weights=weight))
    denominator = float(np.sum(weight * np.square(actual - mean)))
    daily = _daily_ic(work, prediction, target)
    if daily.empty:
        pearson_ic = rank_ic = float("nan")
    else:
        if multiplicity is None:
            daily_weight = np.ones(len(daily), dtype=np.float64)
        else:
            daily_weight = np.asarray(
                [float(multiplicity.get(pd.Timestamp(date), 0)) for date in daily.index],
                dtype=np.float64,
            )
        valid = daily_weight > 0.0
        pearson_ic = float(np.average(daily.loc[valid, "pearson"], weights=daily_weight[valid]))
        rank_ic = float(np.average(daily.loc[valid, "rank"], weights=daily_weight[valid]))
    return {
        "sample_count": int(len(work)),
        "date_count": int(work.index.get_level_values("date").nunique()),
        "ic_date_count": int(len(daily)),
        "pearson_ic": pearson_ic,
        "rank_ic": rank_ic,
        "mae": float(np.average(np.abs(actual - forecast), weights=weight)),
        "r2": float(1.0 - np.sum(weight * np.square(actual - forecast)) / denominator)
        if denominator > 0.0
        else float("nan"),
        "deciles": _cross_sectional_deciles(work, prediction, target, multiplicity),
    }


def _metric_without_deciles(metrics: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in metrics.items() if key != "deciles"}


def _moving_block_multiplicity(
    dates: pd.DatetimeIndex,
    block_length: int,
    rng: np.random.Generator,
) -> dict[pd.Timestamp, int]:
    unique = pd.DatetimeIndex(dates).normalize().unique().sort_values()
    if block_length <= 0 or block_length > len(unique):
        raise ValueError(f"bootstrap block_length必须在[1,{len(unique)}]内")
    starts = rng.integers(0, len(unique) - block_length + 1, size=math.ceil(len(unique) / block_length))
    sampled = np.concatenate([np.arange(start, start + block_length) for start in starts])[: len(unique)]
    counts = np.bincount(sampled, minlength=len(unique))
    return {pd.Timestamp(unique[pos]): int(count) for pos, count in enumerate(counts) if count > 0}


def _bootstrap_delta(
    frame: pd.DataFrame,
    previous: str,
    current: str,
    *,
    head: str,
    metric: str,
    block_length: int,
    samples: int,
    confidence: float,
    seed: int,
) -> dict[str, Any]:
    daily = _paired_daily_delta(
        frame,
        previous,
        current,
        head=head,
        metric=metric,
    )
    dates = pd.DatetimeIndex(daily.index).normalize().unique().sort_values()
    if len(dates) < block_length:
        raise EvaluationContractError(f"{head}/{metric} 日期数{len(dates)}小于bootstrap块长{block_length}")
    estimate = float(daily.mean())
    rng = np.random.default_rng(seed)
    draws: list[float] = []
    for _ in range(samples):
        multiplicity = _moving_block_multiplicity(dates, block_length, rng)
        weights = np.asarray(
            [float(multiplicity.get(pd.Timestamp(date), 0)) for date in daily.index],
            dtype=np.float64,
        )
        if weights.sum() > 0.0:
            draws.append(float(np.average(daily.to_numpy(dtype=np.float64), weights=weights)))
    minimum_valid = math.ceil(samples * 0.90)
    if len(draws) < minimum_valid:
        raise EvaluationContractError(f"{head}/{metric} bootstrap有效重复仅{len(draws)}/{samples}，低于90%")
    alpha = (1.0 - confidence) / 2.0
    array = np.asarray(draws, dtype=np.float64)
    return {
        "estimate": float(estimate),
        "ci_low": float(np.quantile(array, alpha)),
        "ci_high": float(np.quantile(array, 1.0 - alpha)),
        "bootstrap_mean": float(array.mean()),
        "valid_samples": int(len(array)),
    }


def _seed_for(seed: int, *parts: Any) -> int:
    payload = "|".join([str(seed), *(str(part) for part in parts)]).encode("utf-8")
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "little")


def _monthly_training_base_rates(
    daily_parts: Sequence[pd.DataFrame],
    months: Sequence[str],
    calendar: pd.DatetimeIndex,
) -> dict[str, float]:
    daily = pd.concat(daily_parts).groupby(level=0).sum().sort_index()
    rates: dict[str, float] = {}
    for month in months:
        plan = training.make_month_plan(month, calendar)
        sample = daily.loc[(daily.index >= training.RESEARCH_START) & (daily.index <= plan.max_feature_anchor)]
        sample = sample.loc[sample["count"] > 0]
        if sample.empty:
            raise EvaluationContractError(f"{month} 无法重建月度训练基准率")
        rates[month] = float((sample["events"] / sample["count"]).mean())
    return rates


def _scope_metrics(frame: pd.DataFrame, scope: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    metrics_rows: list[dict[str, Any]] = []
    decile_rows: list[dict[str, Any]] = []
    for stage, _ in STAGES:
        for head, fn in (("hazard", _hazard_metrics), ("severity", _severity_metrics)):
            prediction = f"{head}_{stage.lower()}"
            metrics = fn(frame, prediction)
            metrics_rows.append({"scope": scope, "head": head, "stage": stage, **_metric_without_deciles(metrics)})
            decile_rows.extend(
                {
                    "scope": scope,
                    "head": head,
                    "stage": stage,
                    **row,
                }
                for row in metrics["deciles"]
            )
    return metrics_rows, decile_rows


def _mechanism_rows(frame: pd.DataFrame, scope: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for previous, current in STAGE_PAIRS:
        old_h = _hazard_metrics(frame, f"hazard_{previous.lower()}")
        new_h = _hazard_metrics(frame, f"hazard_{current.lower()}")
        hazard_previous = f"hazard_{previous.lower()}"
        hazard_current = f"hazard_{current.lower()}"
        severity_previous = f"severity_{previous.lower()}"
        severity_current = f"severity_{current.lower()}"
        delta_auc = _paired_daily_delta(
            frame,
            hazard_previous,
            hazard_current,
            head="hazard",
            metric="roc_auc",
        )
        brier_improvement = _paired_daily_delta(
            frame,
            hazard_previous,
            hazard_current,
            head="hazard",
            metric="brier",
        )
        delta_pearson = _paired_daily_delta(
            frame,
            severity_previous,
            severity_current,
            head="severity",
            metric="pearson_ic",
        )
        delta_rank = _paired_daily_delta(
            frame,
            severity_previous,
            severity_current,
            head="severity",
            metric="rank_ic",
        )
        rows.append(
            {
                "scope": scope,
                "transition": f"{current}-{previous}",
                "delta_auc": float(delta_auc.mean()),
                "delta_pr_auc": float(new_h["pr_auc"] - old_h["pr_auc"]),
                "brier_change": float(-brier_improvement.mean()),
                "brier_improvement": float(brier_improvement.mean()),
                "delta_brier_skill": float(new_h["brier_skill"] - old_h["brier_skill"]),
                "delta_pearson_ic": float(delta_pearson.mean()),
                "delta_rank_ic": float(delta_rank.mean()),
                "paired_auc_date_count": int(len(delta_auc)),
                "paired_brier_date_count": int(len(brier_improvement)),
                "paired_ic_date_count": int(len(delta_rank)),
            }
        )
    return rows


def _report_markdown(
    summary: Mapping[str, Any],
    metrics: pd.DataFrame,
    mechanism: pd.DataFrame,
    bootstrap: pd.DataFrame,
) -> str:
    aggregate = metrics.loc[(metrics["scope"] == "ALL") & (metrics["stage"] == "M3")]
    hazard = aggregate.loc[aggregate["head"] == "hazard"].iloc[0]
    severity = aggregate.loc[aggregate["head"] == "severity"].iloc[0]
    lines = [
        "# 价格湍流主要预测评价",
        "",
        f"> 评价区间: {summary['start']} ~ {summary['end']} · 全局锚点步长: {summary['evaluation_stride']}交易日",
        "",
        "## M3 全期结果",
        "",
        f"- Hazard ROC-AUC: {hazard['roc_auc']:.6f}",
        f"- Hazard PR-AUC: {hazard['pr_auc']:.6f}",
        f"- Hazard Brier Skill: {hazard['brier_skill']:.6f}",
        f"- Hazard 校准斜率/截距: {hazard['calibration_slope']:.6f} / {hazard['calibration_intercept']:.6f}",
        f"- Severity Pearson IC / Rank IC: {severity['pearson_ic']:.6f} / {severity['rank_ic']:.6f}",
        f"- Severity MAE / R²: {severity['mae']:.6f} / {severity['r2']:.6f}",
        "",
        "## 机制增量",
        "",
        mechanism.loc[mechanism["scope"] == "ALL"].to_markdown(index=False),
        "",
        "## 日期块 bootstrap",
        "",
        bootstrap.loc[bootstrap["scope"] == "ALL"].to_markdown(index=False),
        "",
    ]
    return "\n".join(lines)


def evaluate(
    start: str,
    end: str,
    output_dir: Path,
    *,
    bootstrap_block_anchors: int,
    bootstrap_samples: int,
    confidence: float,
    seed: int,
) -> Path:
    if bootstrap_block_anchors <= 0:
        raise ValueError("bootstrap_block_anchors必须为正")
    if bootstrap_samples <= 0:
        raise ValueError("bootstrap_samples必须为正")
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence必须在(0,1)内")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"评价输出目录非空，拒绝覆盖: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    predictions_dir = output_dir / "predictions"
    predictions_dir.mkdir(parents=True, exist_ok=True)

    contract = training.load_factor_contract()
    adapter = training.MatrixAdapter(code_style="wind")
    calendar = training._calendar(adapter, contract)
    begin = pd.Timestamp(start).normalize()
    finish = pd.Timestamp(end).normalize()
    if begin < training.OOS_START or finish > training.SPEC_END or finish < begin:
        raise EvaluationContractError(
            f"评价区间必须位于冻结OOS区间 {training.OOS_START.date()}~{training.SPEC_END.date()}"
        )
    anchors = training.global_anchor_dates(calendar)
    evaluation_dates = anchors[(anchors >= begin) & (anchors <= finish)]
    if evaluation_dates.empty:
        raise EvaluationContractError("评价区间没有全局锚点")
    months = training._month_sequence(begin.strftime("%Y-%m"), finish.strftime("%Y-%m"))
    registry = _artifact_registry()
    artifact_cache: dict[str, tuple[dict[str, np.ndarray], dict[str, Any]]] = {}
    artifact_audit: list[dict[str, Any]] = []
    for month in months:
        arrays, manifest, audit = _load_artifact(
            month,
            contract=contract,
            calendar=calendar,
            registry=registry,
        )
        artifact_cache[month] = (arrays, manifest)
        artifact_audit.append(audit)
    training_hashes = {row["training_source_sha256"] for row in artifact_audit}
    if len(training_hashes) != 1:
        raise EvaluationContractError("月度artifact training_source_sha256不唯一，疑似训练中途改码")

    prediction_parts: list[pd.DataFrame] = []
    daily_training_parts: list[pd.DataFrame] = []
    prediction_audit: list[dict[str, Any]] = []
    seen_symbols: set[str] = set()
    for key, features, state in training._iter_feature_state_cache_parts(contract):
        labels = training._forward_labels(state, calendar, anchor_dates=None)
        table = features.join(labels, how="inner", rsuffix="_state")
        table_dates = pd.DatetimeIndex(table.index.get_level_values("date")).normalize()
        table = table.loc[table_dates.isin(anchors)]
        hazard_valid = (
            table["eligible"].eq(1.0)
            & table["risk_set"].fillna(False)
            & np.isfinite(table["hazard_event"].to_numpy(dtype=np.float64))
        )
        daily = (
            table.loc[hazard_valid, ["hazard_event"]]
            .groupby(level="date")
            .agg(
                events=("hazard_event", "sum"),
                count=("hazard_event", "size"),
            )
        )
        daily_training_parts.append(daily)

        oos_dates = pd.DatetimeIndex(table.index.get_level_values("date")).normalize()
        oos = table.loc[(oos_dates >= begin) & (oos_dates <= finish)].copy()
        if oos.empty:
            continue
        symbols = set(map(str, oos.index.get_level_values("symbol").unique()))
        overlap = seen_symbols.intersection(symbols)
        if overlap:
            raise EvaluationContractError(f"cache股票分桶重复: {sorted(overlap)[:3]}")
        seen_symbols.update(symbols)
        pieces: list[pd.DataFrame] = []
        month_key = pd.DatetimeIndex(oos.index.get_level_values("date")).strftime("%Y-%m")
        for month in pd.Index(month_key).unique():
            month_frame = oos.loc[month_key == month]
            arrays, _ = artifact_cache[str(month)]
            pieces.append(_predict_month(month_frame, arrays, contract))
        prediction = pd.concat(pieces).sort_index()
        path = predictions_dir / f"{key}.parquet"
        _atomic_write_parquet(path, prediction)
        prediction_parts.append(prediction)
        prediction_audit.append(
            {
                "key": key,
                "path": str(path),
                "sha256": _sha256_file(path),
                "rows": int(len(prediction)),
                "symbols": int(prediction.index.get_level_values("symbol").nunique()),
                "start": str(prediction.index.get_level_values("date").min().date()),
                "end": str(prediction.index.get_level_values("date").max().date()),
            }
        )
        print(f"evaluate: completed cache part {key}", flush=True)
    if not prediction_parts or not daily_training_parts:
        raise EvaluationContractError("没有生成任何OOS预测或训练基准率统计")
    base_rates = _monthly_training_base_rates(daily_training_parts, months, calendar)
    predictions = pd.concat(prediction_parts).sort_index()
    prediction_months = pd.DatetimeIndex(predictions.index.get_level_values("date")).strftime("%Y-%m")
    predictions["hazard_base_rate"] = np.asarray([base_rates[month] for month in prediction_months])

    metrics_rows: list[dict[str, Any]] = []
    decile_rows: list[dict[str, Any]] = []
    mechanism_rows: list[dict[str, Any]] = []
    bootstrap_rows: list[dict[str, Any]] = []
    scopes: list[tuple[str, pd.DataFrame]] = [("ALL", predictions)]
    years = pd.DatetimeIndex(predictions.index.get_level_values("date")).year
    scopes.extend((str(year), predictions.loc[years == year]) for year in sorted(pd.unique(years)))
    for scope, scoped in scopes:
        scope_metrics, scope_deciles = _scope_metrics(scoped, scope)
        metrics_rows.extend(scope_metrics)
        decile_rows.extend(scope_deciles)
        mechanism_rows.extend(_mechanism_rows(scoped, scope))
        for previous, current in STAGE_PAIRS:
            for head, metric in (("hazard", "roc_auc"), ("hazard", "brier"), ("severity", "rank_ic")):
                result = _bootstrap_delta(
                    scoped,
                    f"{head}_{previous.lower()}",
                    f"{head}_{current.lower()}",
                    head=head,
                    metric=metric,
                    block_length=bootstrap_block_anchors,
                    samples=bootstrap_samples,
                    confidence=confidence,
                    seed=_seed_for(seed, scope, head, metric, previous, current),
                )
                bootstrap_rows.append(
                    {
                        "scope": scope,
                        "transition": f"{current}-{previous}",
                        "head": head,
                        "metric": "brier_improvement" if metric == "brier" else f"delta_{metric}",
                        **result,
                    }
                )

    monthly_rows: list[dict[str, Any]] = []
    for month in months:
        selected = predictions.loc[prediction_months == month]
        if selected.empty:
            raise EvaluationContractError(f"服务月没有评价锚点: {month}")
        plan = training.make_month_plan(month, calendar)
        complete = begin <= plan.serving_start and finish >= plan.serving_end
        for row in _mechanism_rows(selected, month):
            monthly_rows.append({**row, "complete_service_month": bool(complete)})

    diagnostic_rows: list[dict[str, Any]] = []
    for scope, scoped in scopes:
        for target in DIAGNOSTIC_TARGETS:
            result = _severity_metrics(scoped, "severity_m3", target=target)
            diagnostic_rows.append(
                {
                    "scope": scope,
                    "stage": "M3",
                    "target": target,
                    **_metric_without_deciles(result),
                }
            )

    metrics = pd.DataFrame(metrics_rows)
    deciles = pd.DataFrame(decile_rows)
    mechanism = pd.DataFrame(mechanism_rows)
    bootstrap = pd.DataFrame(bootstrap_rows)
    monthly = pd.DataFrame(monthly_rows)
    diagnostics = pd.DataFrame(diagnostic_rows)
    complete_m32 = monthly.loc[monthly["complete_service_month"] & monthly["transition"].eq("M3-M2")]
    stability = {
        "complete_month_count": int(len(complete_m32)),
        "m3_ge_m2_auc_fraction": float((complete_m32["delta_auc"] >= 0.0).mean()),
        "m3_ge_m2_brier_fraction": float((complete_m32["brier_improvement"] >= 0.0).mean()),
        "m3_ge_m2_rank_ic_fraction": float((complete_m32["delta_rank_ic"] >= 0.0).mean()),
    }
    yearly_hazard = metrics.loc[(metrics["scope"] != "ALL") & (metrics["head"] == "hazard")]
    event_weighted: list[dict[str, Any]] = []
    for stage, group in yearly_hazard.groupby("stage", sort=False):
        weights = group["event_count"].to_numpy(dtype=np.float64)
        row: dict[str, Any] = {"stage": stage, "event_count": int(weights.sum())}
        for metric in (
            "roc_auc",
            "pr_auc",
            "brier",
            "baseline_brier",
            "brier_skill",
            "calibration_intercept",
            "calibration_slope",
        ):
            values = group[metric].to_numpy(dtype=np.float64)
            valid = np.isfinite(values) & (weights > 0.0)
            row[metric] = float(np.average(values[valid], weights=weights[valid]))
        event_weighted.append(row)

    summary = {
        "format": PREDICTION_FORMAT,
        "start": str(begin.date()),
        "end": str(finish.date()),
        "evaluation_stride": training.GLOBAL_STRIDE,
        "evaluation_anchor_count": int(len(evaluation_dates)),
        "prediction_rows": int(len(predictions)),
        "prediction_dates": int(predictions.index.get_level_values("date").nunique()),
        "prediction_symbols": int(predictions.index.get_level_values("symbol").nunique()),
        "monthly_training_base_rates": base_rates,
        "hazard_event_weighted_yearly": event_weighted,
        "monthly_direction_stability": stability,
        "bootstrap": {
            "method": (
                "non-circular moving block over paired daily cross-sectional metric deltas on frozen evaluation anchors"
            ),
            "block_anchors": bootstrap_block_anchors,
            "samples": bootstrap_samples,
            "confidence": confidence,
            "seed": seed,
        },
    }
    outputs = {
        "metrics.parquet": metrics,
        "deciles.parquet": deciles,
        "mechanism_deltas.parquet": mechanism,
        "mechanism_bootstrap.parquet": bootstrap,
        "monthly_mechanism.parquet": monthly,
        "diagnostic_labels.parquet": diagnostics,
        "artifact_audit.parquet": pd.DataFrame(artifact_audit),
        "prediction_parts_audit.parquet": pd.DataFrame(prediction_audit),
    }
    for name, frame in outputs.items():
        _atomic_write_parquet(output_dir / name, frame)
    training._atomic_write_json(output_dir / "summary.json", summary, overwrite=False)
    report = _report_markdown(summary, metrics, mechanism, bootstrap)
    training._atomic_write_bytes(output_dir / "REPORT.md", report.encode("utf-8"), overwrite=False)
    manifest = {
        "format": PREDICTION_FORMAT,
        "evaluation_source_sha256": _sha256_file(Path(__file__).resolve()),
        "factor_source_sha256": contract.code_hash,
        "spec_sha256": contract.spec_hash,
        "training_source_sha256": next(iter(training_hashes)),
        "inputs": {
            "artifact_registry": str(training._artifact_output_dir() / "monthly_registry.json"),
            "feature_cache": str(training._cache_writer().root),
        },
        "outputs": {
            name: {"sha256": _sha256_file(output_dir / name), "rows": int(len(frame))}
            for name, frame in outputs.items()
        },
        "prediction_parts": prediction_audit,
        "summary_sha256": _sha256_file(output_dir / "summary.json"),
        "report_sha256": _sha256_file(output_dir / "REPORT.md"),
    }
    training._atomic_write_json(output_dir / "manifest.json", manifest, overwrite=False)
    return output_dir


def selftest() -> None:
    dates = pd.bdate_range("2024-01-02", periods=12)
    index = pd.MultiIndex.from_product([dates, ["000001.SZ", "000002.SZ", "000003.SZ"]], names=["date", "symbol"])
    target = np.tile([0.0, 0.0, 1.0], len(dates))
    probability = np.tile([0.05, 0.20, 0.90], len(dates))
    frame = pd.DataFrame(
        {
            "hazard_event": target,
            "hazard_base_rate": 1.0 / 3.0,
            "hazard_m0": np.full(len(index), 1.0 / 3.0),
            "hazard_m1": probability,
            "y_level": np.tile([0.1, 0.2, 0.5], len(dates)),
            "severity_m0": np.full(len(index), 0.2),
            "severity_m1": np.tile([0.1, 0.2, 0.5], len(dates)),
        },
        index=index,
    )
    hazard = _hazard_metrics(frame, "hazard_m1")
    severity = _severity_metrics(frame, "severity_m1")
    assert hazard["roc_auc"] == 1.0 and hazard["brier_skill"] > 0.0
    assert np.isclose(severity["rank_ic"], 1.0) and np.isclose(severity["r2"], 1.0)
    first = _bootstrap_delta(
        frame,
        "hazard_m0",
        "hazard_m1",
        head="hazard",
        metric="brier",
        block_length=3,
        samples=50,
        confidence=0.95,
        seed=7,
    )
    second = _bootstrap_delta(
        frame,
        "hazard_m0",
        "hazard_m1",
        head="hazard",
        metric="brier",
        block_length=3,
        samples=50,
        confidence=0.95,
        seed=7,
    )
    assert first == second and first["estimate"] > 0.0
    print("selftest: PASS")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="生成严格OOS预测评价产物")
    run.add_argument("start")
    run.add_argument("end")
    run.add_argument("output_dir", type=Path)
    run.add_argument("--bootstrap-block-anchors", type=int, required=True)
    run.add_argument("--bootstrap-samples", type=int, required=True)
    run.add_argument("--confidence", type=float, required=True)
    run.add_argument("--seed", type=int, required=True)
    sub.add_parser("selftest", help="运行纯合成数据确定性自检")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "selftest":
        selftest()
        return 0
    if args.command == "run":
        print(
            evaluate(
                args.start,
                args.end,
                args.output_dir,
                bootstrap_block_anchors=args.bootstrap_block_anchors,
                bootstrap_samples=args.bootstrap_samples,
                confidence=args.confidence,
                seed=args.seed,
            )
        )
        return 0
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
