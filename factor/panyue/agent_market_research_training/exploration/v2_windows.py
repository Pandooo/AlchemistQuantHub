"""v2 半年训练、年度验证与逐月封版推理窗口。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import pandas as pd

from .v2_config import V2ConfigBound, V2ProjectConfig
from .v2_types import V2WindowSpec


class V2WindowError(ValueError):
    """窗口边界、计数或阶段合同不一致。"""


@dataclass(frozen=True)
class V2CallPlan:
    phase: str
    nominal_windows: int
    executable_windows: int
    forward_calls: int
    backward_calls: int
    total_calls: int


def _month_start(year: int, month: int) -> pd.Timestamp:
    return pd.Timestamp(year=year, month=month, day=1)


def _window(
    cfg: V2ProjectConfig,
    *,
    phase: str,
    year: int,
    month: int,
    skipped_targets: dict[str, str],
    backward_mode: str,
) -> V2WindowSpec:
    cfg.require_hash(cfg.config_hash)
    target_start = _month_start(year, month)
    target_end = target_start + pd.DateOffset(
        months=int(cfg.get("data.windows.target_horizon_months"))
    )
    context_start = target_start - pd.DateOffset(
        months=int(cfg.get("data.windows.history_months"))
    )
    target_month = target_start.strftime("%Y-%m")
    reason = skipped_targets.get(target_month)
    return V2WindowSpec(
        window_id=f"{phase}:{target_month}",
        phase=phase,
        target_month=target_month,
        context_start=context_start.isoformat(),
        context_end=target_start.isoformat(),
        target_start=target_start.isoformat(),
        target_end=target_end.isoformat(),
        skipped=reason is not None,
        skip_reason=reason,
        backward_mode="disabled" if reason is not None else backward_mode,
    )


class V2WindowPlanner(V2ConfigBound):
    """只由 config 推导窗口，不读取样本数来移动边界。"""

    def __init__(self, cfg: V2ProjectConfig) -> None:
        super().__init__(cfg)

    def all_windows(self, cfg: V2ProjectConfig) -> tuple[V2WindowSpec, ...]:
        self.require_config(cfg)
        skipped_targets = {
            str(item["target_month"]): str(item["reason"])
            for item in cfg.get("data.windows.train.skipped_targets")
        }
        windows: list[V2WindowSpec] = []
        train = cfg.get("data.windows.train")
        for year in range(int(train["start_year"]), int(train["end_year"]) + 1):
            for month in train["target_months"]:
                windows.append(
                    _window(
                        cfg,
                        phase="train",
                        year=year,
                        month=int(month),
                        skipped_targets=skipped_targets,
                        backward_mode="enabled",
                    )
                )
        validation = cfg.get("data.windows.validation")
        for month in validation["target_months"]:
            windows.append(
                _window(
                    cfg,
                    phase="validation",
                    year=int(validation["year"]),
                    month=int(month),
                    skipped_targets={},
                    backward_mode=str(validation["backward_mode"]),
                )
            )
        inference = cfg.get("data.windows.inference")
        for month in inference["target_months"]:
            windows.append(
                _window(
                    cfg,
                    phase="inference",
                    year=int(inference["year"]),
                    month=int(month),
                    skipped_targets={},
                    backward_mode=str(inference["backward_mode"]),
                )
            )
        self._validate(cfg, windows)
        return tuple(windows)

    def for_phase(
        self,
        cfg: V2ProjectConfig,
        phase: str,
        *,
        include_skipped: bool = True,
    ) -> tuple[V2WindowSpec, ...]:
        self.require_config(cfg)
        values = tuple(item for item in self.all_windows(cfg) if item.phase == phase)
        if include_skipped:
            return values
        return tuple(item for item in values if not item.skipped)

    def call_plan(self, cfg: V2ProjectConfig, phase: str) -> V2CallPlan:
        self.require_config(cfg)
        windows = self.for_phase(cfg, phase, include_skipped=True)
        executable = tuple(item for item in windows if not item.skipped)
        semantic = int(cfg.get("training.call_contract.semantic_forward_per_window"))
        generation = int(cfg.get("training.call_contract.generation_forward_per_window"))
        forward_per_window = semantic + generation
        if phase == "train":
            backward_per_window = int(
                cfg.get("training.call_contract.backward_per_train_window")
            )
        elif phase == "validation":
            backward_per_window = int(
                cfg.get("training.call_contract.backward_per_validation_window")
            )
        elif phase == "inference":
            backward_per_window = int(
                cfg.get("training.call_contract.backward_per_inference_window")
            )
        else:
            raise V2WindowError(f"未知 phase {phase!r}")
        return V2CallPlan(
            phase=phase,
            nominal_windows=len(windows),
            executable_windows=len(executable),
            forward_calls=len(executable) * forward_per_window,
            backward_calls=len(executable) * backward_per_window,
            total_calls=len(executable) * (forward_per_window + backward_per_window),
        )

    def _validate(
        self,
        cfg: V2ProjectConfig,
        windows: Iterable[V2WindowSpec],
    ) -> None:
        values = tuple(windows)
        ids = [item.window_id for item in values]
        if len(ids) != len(set(ids)):
            raise V2WindowError("window_id 重复")
        for item in values:
            context_start = pd.Timestamp(item.context_start)
            context_end = pd.Timestamp(item.context_end)
            target_start = pd.Timestamp(item.target_start)
            target_end = pd.Timestamp(item.target_end)
            if not context_start < context_end == target_start < target_end:
                raise V2WindowError(f"{item.window_id} 时间边界非法")
            if context_end - context_start < pd.Timedelta(days=180):
                raise V2WindowError(f"{item.window_id} 不足六个自然月")
            if target_end != target_start + pd.DateOffset(months=1):
                raise V2WindowError(f"{item.window_id} 目标不是一个自然月")
            if item.phase == "validation" and item.backward_mode != "diagnostic_only":
                raise V2WindowError("验证 backward 必须 diagnostic_only")
            if item.phase == "inference" and item.backward_mode != "disabled":
                raise V2WindowError("推理 backward 必须 disabled")
        train = [item for item in values if item.phase == "train"]
        validation = [item for item in values if item.phase == "validation"]
        inference = [item for item in values if item.phase == "inference"]
        if len(train) != int(cfg.get("data.windows.train.nominal_window_count")):
            raise V2WindowError("训练名义窗口数与 config 不一致")
        if len([item for item in train if not item.skipped]) != int(
            cfg.get("data.windows.train.expected_actual_window_count")
        ):
            raise V2WindowError("训练实际窗口数与 config 不一致")
        if len(validation) != int(
            cfg.get("data.windows.validation.expected_window_count")
        ):
            raise V2WindowError("验证窗口数与 config 不一致")
        if len(inference) != int(cfg.get("data.windows.inference.expected_window_count")):
            raise V2WindowError("推理窗口数与 config 不一致")


def window_manifest(cfg: V2ProjectConfig) -> dict[str, object]:
    planner = V2WindowPlanner(cfg)
    windows = planner.all_windows(cfg)
    plans = {
        phase: planner.call_plan(cfg, phase).__dict__
        for phase in ("train", "validation", "inference")
    }
    return {
        "schema_version": "window_manifest.v2",
        "config_hash": cfg.config_hash,
        "windows": [item.to_dict() for item in windows],
        "call_plans": plans,
        "first_epoch_calls": plans["train"]["total_calls"]
        + plans["validation"]["total_calls"],
    }
