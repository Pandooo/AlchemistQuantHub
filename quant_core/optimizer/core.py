"""portfolio_optimize — 路由到具体优化引擎 + 落 RunRecord。

支持 engine: mv / risk_parity / tracking_error / cvxpy_general / index_enhancement
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Callable

import cvxpy as cvx
import pandas as pd

from quant_core.optimizer.bounds import Bounds
from quant_core.optimizer.constraints import Constraint
from quant_core.optimizer.cvxpy_general_optimizer import cvxpy_general_optimize
from quant_core.optimizer.index_enhancement_optimizer import index_enhancement_optimize
from quant_core.optimizer.mv_optimizer import mv_optimize
from quant_core.optimizer.risk_parity_optimizer import risk_parity_optimize
from quant_core.optimizer.tracking_error_optimizer import tracking_error_optimize
from quant_core.runtime import RunRecord, TaskState


def _hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def portfolio_optimize(
    engine: str,
    *,
    symbols: list[str] | None = None,
    mu: pd.Series | None = None,
    sigma: pd.DataFrame | None = None,
    alpha: pd.Series | None = None,
    benchmark_weights: pd.Series | None = None,
    objective_builder: Callable[[cvx.Variable], cvx.Expression] | None = None,
    bounds: Bounds | None = None,
    constraints: list[Constraint] | None = None,
    industry_map: pd.Series | None = None,
    style_exposures: pd.DataFrame | None = None,
    prev_weights: pd.Series | None = None,
    record_root: str = ".platform",
    emit_record: bool = True,
    **engine_kwargs: Any,
) -> tuple[pd.Series, RunRecord]:
    """路由 + RunRecord 包装。返回 (weights, record)。"""
    record = RunRecord(
        runner="portfolio_optimize",
        version="1.0.0",
        core_version="1.0.0a0",
        inputs_hash=_hash(
            {
                "engine": engine,
                "symbols": symbols,
                "has_mu": mu is not None,
                "has_alpha": alpha is not None,
                "has_bench": benchmark_weights is not None,
                "kwargs": list(engine_kwargs.keys()),
            }
        ),
        outputs_path=f"_inmemory:portfolio_optimize_{engine}",
        status=TaskState.RUNNING,
    )

    try:
        if engine == "mv":
            if mu is None or sigma is None:
                raise ValueError("engine=mv 需要 mu + sigma")
            weights = mv_optimize(
                mu=mu, sigma=sigma, bounds=bounds, constraints=constraints,
                benchmark_weights=benchmark_weights,
                industry_map=industry_map, style_exposures=style_exposures,
                prev_weights=prev_weights, **engine_kwargs,
            )
        elif engine == "risk_parity":
            if sigma is None:
                raise ValueError("engine=risk_parity 需要 sigma")
            weights = risk_parity_optimize(sigma=sigma, bounds=bounds, **engine_kwargs)
        elif engine == "tracking_error":
            if sigma is None or benchmark_weights is None:
                raise ValueError("engine=tracking_error 需要 sigma + benchmark_weights")
            weights = tracking_error_optimize(
                sigma=sigma, benchmark_weights=benchmark_weights,
                bounds=bounds, constraints=constraints,
                industry_map=industry_map, style_exposures=style_exposures,
                prev_weights=prev_weights, **engine_kwargs,
            )
        elif engine == "cvxpy_general":
            if symbols is None or objective_builder is None:
                raise ValueError("engine=cvxpy_general 需要 symbols + objective_builder")
            weights = cvxpy_general_optimize(
                symbols=symbols, objective_builder=objective_builder,
                bounds=bounds, constraints=constraints,
                benchmark_weights=benchmark_weights,
                industry_map=industry_map, style_exposures=style_exposures,
                prev_weights=prev_weights, **engine_kwargs,
            )
        elif engine == "index_enhancement":
            if alpha is None or sigma is None or benchmark_weights is None:
                raise ValueError("engine=index_enhancement 需要 alpha + sigma + benchmark_weights")
            weights = index_enhancement_optimize(
                alpha=alpha, sigma=sigma, benchmark_weights=benchmark_weights,
                bounds=bounds,
                industry_map=industry_map, style_exposures=style_exposures,
                prev_weights=prev_weights, **engine_kwargs,
            )
        else:
            raise ValueError(f"未知 engine: {engine!r}")
        record.status = TaskState.SUCCEEDED
        return weights, record
    except Exception as exc:
        record.status = TaskState.FAILED
        record.error_message = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if emit_record:
            try:
                record.write(record_root)
            except Exception:  # noqa: BLE001
                pass
