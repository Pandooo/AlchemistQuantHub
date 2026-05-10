"""约束类 (cvxpy.Constraint 工厂)。

每个 Constraint 子类实现 to_cvxpy(weights, ctx) 返回 cvxpy.Constraint list。
ctx 携带辅助数据 (基准权重 / 行业映射 / 风格暴露 / 上一期权重 / ...)。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import cvxpy as cvx
import pandas as pd


@dataclass
class ConstraintContext:
    symbols: list[str]
    benchmark_weights: pd.Series | None = None
    industry_map: pd.Series | None = None  # symbol → industry
    style_exposures: pd.DataFrame | None = None  # symbol × style
    prev_weights: pd.Series | None = None
    extras: dict[str, Any] = field(default_factory=dict)


class Constraint:
    """约束 ABC。to_cvxpy 返回 cvxpy.Constraint list (允许多条)。"""

    def to_cvxpy(self, weights: cvx.Variable, ctx: ConstraintContext) -> list:
        raise NotImplementedError


@dataclass
class LongOnlyConstraint(Constraint):
    def to_cvxpy(self, weights: cvx.Variable, ctx: ConstraintContext) -> list:
        return [weights >= 0]


@dataclass
class FullyInvestedConstraint(Constraint):
    target: float = 1.0

    def to_cvxpy(self, weights: cvx.Variable, ctx: ConstraintContext) -> list:
        return [cvx.sum(weights) == self.target]


@dataclass
class TurnoverConstraint(Constraint):
    """双边换手率上限。"""

    max_turnover: float = 1.0

    def to_cvxpy(self, weights: cvx.Variable, ctx: ConstraintContext) -> list:
        if ctx.prev_weights is None:
            return []
        prev = ctx.prev_weights.reindex(ctx.symbols).fillna(0.0).to_numpy()
        return [cvx.sum(cvx.abs(weights - prev)) <= self.max_turnover]


@dataclass
class IndustryNeutralConstraint(Constraint):
    """行业中性: 行业总权重 = 基准权重 ± deviation。"""

    deviation: float = 0.0

    def to_cvxpy(self, weights: cvx.Variable, ctx: ConstraintContext) -> list:
        if ctx.industry_map is None or ctx.benchmark_weights is None:
            return []
        result = []
        bench = ctx.benchmark_weights.reindex(ctx.symbols).fillna(0.0)
        for industry in ctx.industry_map.dropna().unique():
            mask = (ctx.industry_map.reindex(ctx.symbols) == industry).fillna(False).to_numpy()
            if not mask.any():
                continue
            bench_total = float(bench[mask].sum())
            result.append(cvx.sum(weights[mask]) >= bench_total - self.deviation)
            result.append(cvx.sum(weights[mask]) <= bench_total + self.deviation)
        return result


@dataclass
class StyleNeutralConstraint(Constraint):
    """风格中性: 组合在 styles 维度的暴露 = 基准暴露 ± deviation。"""

    deviation: float = 0.0
    styles: list[str] = field(default_factory=list)

    def to_cvxpy(self, weights: cvx.Variable, ctx: ConstraintContext) -> list:
        if ctx.style_exposures is None or ctx.benchmark_weights is None:
            return []
        result = []
        bench = ctx.benchmark_weights.reindex(ctx.symbols).fillna(0.0).to_numpy()
        for style in self.styles or list(ctx.style_exposures.columns):
            if style not in ctx.style_exposures.columns:
                continue
            beta = ctx.style_exposures[style].reindex(ctx.symbols).fillna(0.0).to_numpy()
            bench_exp = float(beta @ bench)
            result.append(beta @ weights >= bench_exp - self.deviation)
            result.append(beta @ weights <= bench_exp + self.deviation)
        return result


@dataclass
class BenchmarkDeviationConstraint(Constraint):
    """单资产相对基准偏离上下限。"""

    max_deviation: float = 0.01

    def to_cvxpy(self, weights: cvx.Variable, ctx: ConstraintContext) -> list:
        if ctx.benchmark_weights is None:
            return []
        bench = ctx.benchmark_weights.reindex(ctx.symbols).fillna(0.0).to_numpy()
        return [
            weights - bench <= self.max_deviation,
            bench - weights <= self.max_deviation,
        ]
