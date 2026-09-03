"""SPEC v3 首 Fold 训练、验证与 2022 未见推理窗口。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass

import pandas as pd

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_types import V3WindowSpec


class V3WindowError(ValueError):
    """窗口边界、数量、阶段或调用预算不闭合。"""


@dataclass(frozen=True)
class V3CallPlan:
    phase: str
    nominal_windows: int
    executable_windows: int
    forward_calls: int
    backward_calls: int
    rule_fusion_calls: int
    total_calls: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _month_start(year: int, month: int) -> pd.Timestamp:
    return pd.Timestamp(year=year, month=month, day=1)


def _window(
    cfg: V3ProjectConfig,
    *,
    phase: str,
    year: int,
    month: int,
    skipped_targets: dict[str, str],
    backward_mode: str,
) -> V3WindowSpec:
    cfg.require_hash(cfg.config_hash)
    target_start = _month_start(year, month)
    target_end = target_start + pd.DateOffset(
        months=int(cfg.get(cfg, "data.windows.target_horizon_months"))
    )
    context_start = target_start - pd.DateOffset(
        months=int(cfg.get(cfg, "data.windows.history_months"))
    )
    target_month = target_start.strftime("%Y-%m")
    reason = skipped_targets.get(target_month)
    return V3WindowSpec(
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


class V3WindowPlanner(V3ConfigBound):
    """只按 frozen config 推导边界，不因样本数移动训练窗口。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        super().__init__(cfg)

    def all_windows(self, cfg: V3ProjectConfig) -> tuple[V3WindowSpec, ...]:
        self.require_config(cfg)
        skipped_targets = {
            str(item["target_month"]): str(item["reason"])
            for item in cfg.get(cfg, "data.windows.train.skipped_targets")
        }
        windows: list[V3WindowSpec] = []
        train = cfg.get(cfg, "data.windows.train")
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
        validation = cfg.get(cfg, "data.windows.validation")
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
        inference = cfg.get(cfg, "data.windows.inference")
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
        cfg: V3ProjectConfig,
        phase: str,
        *,
        include_skipped: bool = True,
    ) -> tuple[V3WindowSpec, ...]:
        self.require_config(cfg)
        values = tuple(
            item for item in self.all_windows(cfg) if item.phase == phase
        )
        if include_skipped:
            return values
        return tuple(item for item in values if not item.skipped)

    def call_plan(
        self,
        cfg: V3ProjectConfig,
        phase: str,
    ) -> V3CallPlan:
        self.require_config(cfg)
        windows = self.for_phase(cfg, phase, include_skipped=True)
        executable = tuple(item for item in windows if not item.skipped)
        forward_per_window = int(
            cfg.get(cfg, "training.call_contract.forward_per_window")
        )
        backward_path = {
            "train": "training.call_contract.backward_per_train_window",
            "validation": (
                "training.call_contract.backward_per_validation_window"
            ),
            "inference": (
                "training.call_contract.backward_per_inference_window"
            ),
        }.get(str(phase))
        if backward_path is None:
            raise V3WindowError(f"未知 phase: {phase}")
        backward_per_window = int(cfg.get(cfg, backward_path))
        rule_fusion_path = {
            "train": "training.call_contract.rule_fusion_per_train_window",
            "validation": (
                "training.call_contract.rule_fusion_per_validation_window"
            ),
            "inference": (
                "training.call_contract.rule_fusion_per_inference_window"
            ),
        }[str(phase)]
        rule_fusion_per_window = int(cfg.get(cfg, rule_fusion_path))
        return V3CallPlan(
            phase=str(phase),
            nominal_windows=len(windows),
            executable_windows=len(executable),
            forward_calls=len(executable) * forward_per_window,
            backward_calls=len(executable) * backward_per_window,
            rule_fusion_calls=len(executable) * rule_fusion_per_window,
            total_calls=len(executable)
            * (
                forward_per_window
                + backward_per_window
                + rule_fusion_per_window
            ),
        )

    def _validate(
        self,
        cfg: V3ProjectConfig,
        windows: Iterable[V3WindowSpec],
    ) -> None:
        self.require_config(cfg)
        values = tuple(windows)
        ids = [item.window_id for item in values]
        if len(ids) != len(set(ids)):
            raise V3WindowError("window_id 重复")
        history_months = int(cfg.get(cfg, "data.windows.history_months"))
        for item in values:
            context_start = pd.Timestamp(item.context_start)
            context_end = pd.Timestamp(item.context_end)
            target_start = pd.Timestamp(item.target_start)
            target_end = pd.Timestamp(item.target_end)
            if not context_start < context_end == target_start < target_end:
                raise V3WindowError(f"{item.window_id} 时间边界非法")
            if context_start != target_start - pd.DateOffset(
                months=history_months
            ):
                raise V3WindowError(f"{item.window_id} 非六个完整自然月")
            if target_end != target_start + pd.DateOffset(months=1):
                raise V3WindowError(f"{item.window_id} 目标不是一个自然月")
            if item.phase == "validation" and item.backward_mode != "diagnostic_only":
                raise V3WindowError("validation backward 必须 diagnostic_only")
            if item.phase == "inference" and item.backward_mode != "disabled":
                raise V3WindowError("inference backward 必须 disabled")
        train = tuple(item for item in values if item.phase == "train")
        validation = tuple(item for item in values if item.phase == "validation")
        inference = tuple(item for item in values if item.phase == "inference")
        expected = {
            "train": int(
                cfg.get(cfg, "data.windows.train.nominal_window_count")
            ),
            "validation": int(
                cfg.get(cfg, "data.windows.validation.expected_window_count")
            ),
            "inference": int(
                cfg.get(cfg, "data.windows.inference.expected_window_count")
            ),
        }
        actual = {
            "train": len(train),
            "validation": len(validation),
            "inference": len(inference),
        }
        if actual != expected:
            raise V3WindowError(
                f"窗口数量与 config 不闭合: actual={actual}, expected={expected}"
            )
        train_actual = sum(not item.skipped for item in train)
        expected_train_actual = int(
            cfg.get(cfg, "data.windows.train.expected_actual_window_count")
        )
        if train_actual != expected_train_actual:
            raise V3WindowError("训练实际窗口数与 skipped 合同不闭合")
        forward_calls = int(
            cfg.get(cfg, "training.call_contract.forward_per_window")
        )
        train_backward = int(
            cfg.get(cfg, "training.call_contract.backward_per_train_window")
        )
        validation_backward = int(
            cfg.get(
                cfg,
                "training.call_contract.backward_per_validation_window",
            )
        )
        train_rule_fusion = int(
            cfg.get(cfg, "training.call_contract.rule_fusion_per_train_window")
        )
        validation_rule_fusion = int(
            cfg.get(
                cfg,
                "training.call_contract.rule_fusion_per_validation_window",
            )
        )
        first_epoch_calls = (
            train_actual
            * (forward_calls + train_backward + train_rule_fusion)
            + len(validation)
            * (
                forward_calls
                + validation_backward
                + validation_rule_fusion
            )
        )
        expected_calls = int(
            cfg.get(cfg, "training.call_contract.first_fold_calls_per_epoch")
        )
        if first_epoch_calls != expected_calls:
            raise V3WindowError(
                f"首 Fold 每 epoch 调用数漂移: {first_epoch_calls} != {expected_calls}"
            )


def window_manifest(cfg: V3ProjectConfig) -> dict[str, object]:
    cfg.require_hash(cfg.config_hash)
    planner = V3WindowPlanner(cfg)
    windows = planner.all_windows(cfg)
    plans = {
        phase: planner.call_plan(cfg, phase).to_dict()
        for phase in ("train", "validation", "inference")
    }
    return {
        "schema_version": "window_manifest.v3",
        "config_hash": cfg.config_hash,
        "windows": [item.to_dict() for item in windows],
        "call_plans": plans,
        "first_epoch_calls": int(plans["train"]["total_calls"])
        + int(plans["validation"]["total_calls"]),
    }
