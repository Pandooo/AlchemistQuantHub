"""planner — 一次批处理的执行计划 (三 wave: matrix 重建 → factor 增量 → 增量回测)。"""
from __future__ import annotations

from dataclasses import dataclass, field

from quant_core.scheduler import dag
from quant_core.scheduler.config import Line


@dataclass
class Plan:
    line: str
    mode: str
    matrix_tasks: list[str] = field(default_factory=list)
    factor_stage: bool = True
    backtest_stage: bool = False

    def is_empty(self) -> bool:
        return not self.matrix_tasks and not self.factor_stage and not self.backtest_stage

    def to_dict(self) -> dict:
        return {
            "line": self.line, "mode": self.mode,
            "wave1_matrix": self.matrix_tasks,
            "wave2_factor": self.factor_stage,
            "wave3_backtest": self.backtest_stage,
        }


def build_plan(line: Line | None = None, raw_datasets: list[str] | None = None) -> Plan:
    """生成执行计划。

    - sweep 模式 (v1 默认): 全图 raw 水位扫描, 过期 matrix 全部进 Wave1。
    - manifest 模式 (raw_datasets 非空): 只把受影响 matrix 里过期的进 Wave1。
    - Wave2/3 是否执行由线配置决定; 即使 Wave1 为空, factor 侧也可能有
      自身水位落后的增量要补 (update-all 内部按因子水位跳过已新鲜者, 幂等)。
    """
    name = line.name if line else "manual"
    mode = "manifest" if raw_datasets else (line.mode if line else "sweep")
    if raw_datasets:
        candidates = dag.raw_to_matrices(raw_datasets)
        matrix_tasks = dag.stale_matrices(candidates) if candidates else []
    else:
        matrix_tasks = dag.stale_matrices()
    return Plan(
        line=name,
        mode=mode,
        matrix_tasks=matrix_tasks,
        factor_stage=(line.factor if line else True),
        backtest_stage=(line.backtest if line else False),
    )
