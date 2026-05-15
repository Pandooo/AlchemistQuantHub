"""ModelResult — ModelRunner 输出 (类比 FactorResult).

新增字段 (相对 FactorResult):
- source_factor_values: 训练 / 预测用的 source factor 值, 供 D6 评估卡片复算 peer 增量 IC
- peer_delta_ic_top3: 相对 source factors top-3 的 IC 增量 (M2 D5 占位 NaN, D6 接入)

beta — 接口未稳定 (model/README.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _safe_float(value: Any) -> float | None:
    try:
        f = float(value)
        if f != f:  # NaN
            return None
        return f
    except (TypeError, ValueError):
        return None


@dataclass
class ModelResult:
    scores: Any  # pd.DataFrame T×N
    source_factor_values: dict[str, Any]  # {factor_code: pd.DataFrame T×N}
    forward_returns: dict[int, Any]
    ic: dict[int, dict[str, Any]]
    ir: dict[int, float]
    annualized_icir: dict[int, float]
    peer_delta_ic_top3: dict[int, float] = field(default_factory=dict)
    coverage_series: Any = None  # pd.Series
    metrics: dict[str, Any] = field(default_factory=dict)
    cache_paths: dict[str, str] = field(default_factory=dict)
    from_cache: bool = False
    run_id: str = ""
    duration_ms: int = 0

    def to_summary(self) -> dict[str, Any]:
        """轻量摘要 (不含完整序列, 用于日志 / meta.md)."""
        scores = self.scores
        shape: list[int] = []
        if scores is not None and hasattr(scores, "shape"):
            shape = [int(scores.shape[0]), int(scores.shape[1])]
        coverage_mean: float | None = None
        cov = self.coverage_series
        if cov is not None and hasattr(cov, "mean"):
            try:
                coverage_mean = _safe_float(cov.mean(skipna=True))
            except Exception:  # noqa: BLE001 — 摘要场景不阻塞
                coverage_mean = None
        return {
            "shape": shape,
            "coverage_mean": coverage_mean,
            "source_factors": sorted(self.source_factor_values.keys()),
            "ic_mean": {h: _safe_float(v.get("ic_mean")) for h, v in self.ic.items()},
            "ic_std": {h: _safe_float(v.get("ic_std")) for h, v in self.ic.items()},
            "ir": {h: _safe_float(v) for h, v in self.ir.items()},
            "annualized_icir": {h: _safe_float(v) for h, v in self.annualized_icir.items()},
            "peer_delta_ic_top3": {
                h: _safe_float(v) for h, v in self.peer_delta_ic_top3.items()
            },
            "metrics": dict(self.metrics),
        }
