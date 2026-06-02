"""Deterministic portfolio construction for AI committee reports."""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from _committee_schema import hash_json
from quant_core.optimizer import portfolio_optimize
from quant_core.optimizer.bounds import Bounds


@dataclass(frozen=True)
class PortfolioBuildConfig:
    asof_date: str
    universe_matrix: str
    universe_metadata_md: str
    close_matrix: str
    close_metadata_md: str
    portfolio_mode: str = "index_enhancement"
    market_cap_matrix: str | None = None
    market_cap_metadata_md: str | None = None
    benchmark_weight_matrix: str | None = None
    benchmark_weight_metadata_md: str | None = None
    covariance_lookback_days: int = 120
    max_active_weight: float = 0.01
    max_holdings: int = 100
    max_weight: float = 0.05
    active_l2_reg: float = 1e-3
    te_lambda: float = 25.0
    solver: str = "CLARABEL"


def _read_json(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: str | Path, data: dict[str, Any]) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _read_metadata_gate(path: str | Path) -> None:
    md_path = Path(path)
    if not md_path.exists():
        raise FileNotFoundError(f"matrix metadata md not found: {path}")
    md_path.read_text(encoding="utf-8")


def _load_frame(path: str | Path) -> pd.DataFrame:
    p = Path(path)
    if p.suffix == ".parquet":
        return pd.read_parquet(p)
    if p.suffix == ".csv":
        return pd.read_csv(p, index_col=0, parse_dates=True)
    raise ValueError(f"unsupported factor score file: {p}")


def _latest_asof(panel: pd.DataFrame, asof_date: str, universe: list[str]) -> pd.Series:
    if not isinstance(panel.index, pd.DatetimeIndex):
        panel = panel.copy()
        panel.index = pd.to_datetime(panel.index)
    past = panel.loc[panel.index <= pd.Timestamp(asof_date)].sort_index()
    if past.empty:
        return pd.Series(index=universe, dtype=float)
    return past.iloc[-1].reindex(universe)


def _standardized_score(values: pd.Series) -> pd.Series:
    values = pd.to_numeric(values, errors="coerce")
    valid = values.dropna()
    if valid.empty:
        return pd.Series(0.0, index=values.index)
    lower = valid.quantile(0.01)
    upper = valid.quantile(0.99)
    clipped = valid.clip(lower=lower, upper=upper)
    std = float(clipped.std())
    if std <= 1e-12:
        standardized = clipped * 0.0
    else:
        standardized = (clipped - float(clipped.mean())) / std
    return standardized.reindex(values.index).fillna(0.0)


def composite_alpha(
    *,
    factor_scores: dict[str, pd.DataFrame],
    factor_weights: dict[str, float],
    asof_date: str,
    universe_symbols: list[str],
) -> pd.Series:
    """Build a cross-sectional alpha from latest PIT factor scores."""
    alpha = pd.Series(0.0, index=universe_symbols, dtype=float)
    total_abs = sum(abs(float(w)) for w in factor_weights.values() if isinstance(w, int | float))
    if total_abs <= 0:
        return alpha
    for factor_code, raw_weight in factor_weights.items():
        if factor_code not in factor_scores:
            continue
        weight = float(raw_weight) / total_abs
        latest = _latest_asof(factor_scores[factor_code], asof_date, universe_symbols)
        alpha = alpha.add(_standardized_score(latest) * weight, fill_value=0.0)
    alpha.name = "ai_committee_alpha"
    return alpha.fillna(0.0)


def load_universe_symbols(
    *,
    universe_matrix: str,
    metadata_md: str,
    asof_date: str,
) -> list[str]:
    _read_metadata_gate(metadata_md)
    from quant_core.data.adapter import MatrixAdapter

    membership = MatrixAdapter(auto_update=False).state_at(universe_matrix, asof_date)
    return sorted(str(sym) for sym, value in membership.dropna().items() if float(value) > 0)


def load_cap_weight_proxy(
    *,
    market_cap_matrix: str,
    metadata_md: str,
    asof_date: str,
    universe_symbols: list[str],
) -> pd.Series:
    _read_metadata_gate(metadata_md)
    from quant_core.data.adapter import MatrixAdapter

    cap = MatrixAdapter(auto_update=False).state_at(market_cap_matrix, asof_date, universe=universe_symbols)
    cap = pd.to_numeric(cap, errors="coerce").reindex(universe_symbols).clip(lower=0).fillna(0.0)
    if float(cap.sum()) <= 0:
        return pd.Series(1.0 / len(universe_symbols), index=universe_symbols, name="benchmark_weights")
    weights = cap / float(cap.sum())
    weights.name = "benchmark_weights"
    return weights


def load_official_benchmark_weights(
    *,
    benchmark_weight_matrix: str,
    metadata_md: str,
    asof_date: str,
    universe_symbols: list[str],
) -> tuple[pd.Series, dict[str, Any]]:
    _read_metadata_gate(metadata_md)
    from quant_core.data.adapter import MatrixAdapter

    raw = MatrixAdapter(auto_update=False).state_at(
        benchmark_weight_matrix,
        asof_date,
        universe=universe_symbols,
    )
    weights = pd.to_numeric(raw, errors="coerce").reindex(universe_symbols).clip(lower=0).fillna(0.0)
    raw_sum = float(weights.sum())
    source_unit = "percent" if raw_sum > 1.5 else "ratio"
    if source_unit == "percent":
        weights = weights / 100.0
    weights = _normalize_weights(weights)
    weights.name = "benchmark_weights"
    return weights, {
        "benchmark_weight_policy": "official_gild_event_snapshot",
        "benchmark_matrix": benchmark_weight_matrix,
        "benchmark_weight_source_unit": source_unit,
        "benchmark_weight_raw_sum": round(raw_sum, 12),
    }


def load_equal_weight_fallback(universe_symbols: list[str]) -> tuple[pd.Series, dict[str, Any]]:
    weights = pd.Series(1.0 / len(universe_symbols), index=universe_symbols, name="benchmark_weights")
    return weights, {
        "benchmark_weight_policy": "equal_weight_fallback",
        "benchmark_matrix": None,
    }


def _make_diagonal_covariance(variance: pd.Series) -> pd.DataFrame:
    import numpy as np

    symbols = list(variance.index)
    return pd.DataFrame(np.diag(variance.to_numpy()), index=symbols, columns=symbols)


def load_covariance(
    *,
    close_matrix: str,
    metadata_md: str,
    asof_date: str,
    universe_symbols: list[str],
    lookback_days: int,
) -> pd.DataFrame:
    _read_metadata_gate(metadata_md)
    from quant_core.data.adapter import MatrixAdapter

    asof = pd.Timestamp(asof_date)
    start = (asof - pd.Timedelta(days=max(lookback_days * 3, 180))).date().isoformat()
    close = MatrixAdapter(auto_update=False).load_panel(
        close_matrix,
        start=start,
        end=asof.date().isoformat(),
        universe=universe_symbols,
    )
    returns = close.pct_change(fill_method=None).tail(lookback_days)
    variance = returns.var(skipna=True).reindex(universe_symbols).fillna(0.0).clip(lower=1e-6)
    return _make_diagonal_covariance(variance)


def optimize_index_enhancement_weights(
    *,
    alpha: pd.Series,
    benchmark_weights: pd.Series,
    sigma: pd.DataFrame,
    max_active_weight: float = 0.01,
    te_lambda: float = 25.0,
    solver: str = "CLARABEL",
) -> tuple[pd.Series, dict[str, Any]]:
    symbols = list(alpha.index)
    try:
        weights = portfolio_optimize(
            "index_enhancement",
            alpha=alpha.reindex(symbols).fillna(0.0),
            sigma=sigma.reindex(index=symbols, columns=symbols).fillna(0.0),
            benchmark_weights=benchmark_weights.reindex(symbols).fillna(0.0),
            bounds=Bounds(lower=0.0, upper=1.0),
            asset_deviation=max_active_weight,
            industry_deviation=None,
            style_deviation=None,
            te_lambda=te_lambda,
            solver=solver,
        )
        status = "optimized"
    except Exception as exc:  # noqa: BLE001
        weights = benchmark_weights.reindex(symbols).fillna(0.0)
        status = "optimizer_failed_benchmark_fallback"
        meta = {
            "optimizer_status": status,
            "optimizer_error": f"{type(exc).__name__}: {exc}",
        }
        return _normalize_weights(weights), meta

    weights = _normalize_weights(weights.clip(lower=0.0))
    meta = {
        "optimizer_status": status,
        "max_active_weight": max_active_weight,
        "te_lambda": te_lambda,
        "solver": solver,
    }
    return weights, meta


def _alpha_weighted_top_alpha_weights(
    *,
    alpha: pd.Series,
    max_holdings: int,
) -> tuple[pd.Series, dict[str, Any]]:
    alpha = pd.to_numeric(alpha, errors="coerce").fillna(0.0)
    n_keep = min(len(alpha), max_holdings if max_holdings > 0 else len(alpha))
    selected = alpha.sort_values(ascending=False).head(n_keep)
    if selected.empty:
        return _normalize_weights(pd.Series(0.0, index=alpha.index)), {
            "optimizer_status": "active_long_only_empty_alpha_equal_weight_fallback",
            "engine": "active_long_only",
            "weighting_policy": "alpha_weighted_top_alpha",
        }
    spread = float(selected.max() - selected.min())
    if spread <= 1e-12:
        raw = pd.Series(1.0, index=selected.index)
    else:
        floor = max(spread * 1e-6, 1e-12)
        raw = selected - float(selected.min()) + floor
    weights = pd.Series(0.0, index=alpha.index)
    weights.loc[raw.index] = raw
    return _normalize_weights(weights), {
        "optimizer_status": "active_long_only_alpha_weighted_top_alpha",
        "engine": "active_long_only",
        "n_alpha_selected": int(len(selected)),
        "weighting_policy": "alpha_weighted_top_alpha",
        "alpha_weight_floor": floor if spread > 1e-12 else None,
    }


def optimize_active_long_only_weights(
    *,
    alpha: pd.Series,
    max_holdings: int,
    max_weight: float = 0.05,
    l2_reg: float = 1e-3,
    solver: str = "CLARABEL",
) -> tuple[pd.Series, dict[str, Any]]:
    """Build a constrained active long-only portfolio from PIT alpha ranks."""
    alpha = pd.to_numeric(alpha, errors="coerce").fillna(0.0)
    n_keep = min(len(alpha), max_holdings if max_holdings > 0 else len(alpha))
    selected = alpha.sort_values(ascending=False).head(n_keep)
    if selected.empty:
        return _normalize_weights(pd.Series(0.0, index=alpha.index)), {
            "optimizer_status": "active_long_only_empty_alpha_equal_weight_fallback",
            "engine": "active_long_only",
            "weighting_policy": "convex_alpha_l2_top_alpha",
        }
    effective_max_weight = max_weight if max_weight > 0 else 1.0
    effective_max_weight = min(1.0, max(effective_max_weight, 1.0 / len(selected)))
    alpha_scale = max(float(selected.abs().max()), 1e-12)
    alpha_values = (selected / alpha_scale).to_numpy(dtype=float)
    symbols = list(selected.index)

    try:
        import cvxpy as cvx

        def objective_builder(w):
            return alpha_values @ w - float(l2_reg) * cvx.sum_squares(w)

        solved = portfolio_optimize(
            "cvxpy_general",
            symbols=symbols,
            objective_builder=objective_builder,
            bounds=Bounds(lower=0.0, upper=effective_max_weight),
            solver=solver,
        )
        weights = pd.Series(0.0, index=alpha.index)
        weights.loc[solved.index] = solved.clip(lower=0.0)
        return _normalize_weights(weights), {
            "optimizer_status": "active_long_only_convex_optimized_top_alpha",
            "engine": "active_long_only",
            "n_alpha_selected": int(len(selected)),
            "weighting_policy": "convex_alpha_l2_top_alpha",
            "max_weight": max_weight,
            "effective_max_weight": effective_max_weight,
            "active_l2_reg": l2_reg,
            "alpha_scale": alpha_scale,
            "solver": solver,
        }
    except Exception as exc:  # noqa: BLE001
        weights, meta = _alpha_weighted_top_alpha_weights(alpha=alpha, max_holdings=max_holdings)
        meta.update(
            {
                "optimizer_status": "active_long_only_optimizer_failed_alpha_weighted_fallback",
                "optimizer_error": f"{type(exc).__name__}: {exc}",
                "max_weight": max_weight,
                "effective_max_weight": effective_max_weight,
                "active_l2_reg": l2_reg,
                "solver": solver,
            }
        )
        return weights, meta


def _normalize_weights(weights: pd.Series) -> pd.Series:
    weights = pd.to_numeric(weights, errors="coerce").fillna(0.0)
    total = float(weights.sum())
    if total <= 0:
        return pd.Series(1.0 / len(weights), index=weights.index)
    return weights / total


def enforce_max_holdings(weights: pd.Series, max_holdings: int) -> tuple[pd.Series, dict[str, Any]]:
    weights = pd.to_numeric(weights, errors="coerce").fillna(0.0).clip(lower=0.0)
    positive = weights[weights > 1e-12].sort_values(ascending=False)
    before = int(len(positive))
    if max_holdings <= 0 or before <= max_holdings:
        return _normalize_weights(weights), {
            "cardinality_policy": "none",
            "max_holdings": max_holdings,
            "n_holdings_before": before,
            "n_holdings_after": before,
        }
    kept = positive.head(max_holdings)
    sparse = pd.Series(0.0, index=weights.index)
    sparse.loc[kept.index] = kept
    normalized = _normalize_weights(sparse)
    return normalized, {
        "cardinality_policy": "top_weight_postprocess",
        "max_holdings": max_holdings,
        "n_holdings_before": before,
        "n_holdings_after": int((normalized > 1e-12).sum()),
    }


def enrich_committee_report_with_target_weights(
    *,
    feature_pack: dict[str, Any],
    committee_report: dict[str, Any],
    factor_scores: dict[str, pd.DataFrame],
    config: PortfolioBuildConfig,
) -> dict[str, Any]:
    universe = load_universe_symbols(
        universe_matrix=config.universe_matrix,
        metadata_md=config.universe_metadata_md,
        asof_date=config.asof_date,
    )
    factor_weights = {
        str(k): float(v)
        for k, v in committee_report.get("factor_weights", {}).items()
        if isinstance(v, int | float)
    }
    alpha = composite_alpha(
        factor_scores=factor_scores,
        factor_weights=factor_weights,
        asof_date=config.asof_date,
        universe_symbols=universe,
    )
    benchmark: pd.Series | None = None
    if config.portfolio_mode == "active_long_only":
        weights, optimizer_meta = optimize_active_long_only_weights(
            alpha=alpha,
            max_holdings=config.max_holdings,
            max_weight=config.max_weight,
            l2_reg=config.active_l2_reg,
            solver=config.solver,
        )
        benchmark_meta = {
            "benchmark_weight_policy": "not_used_active_long_only",
            "benchmark_matrix": None,
        }
    else:
        if config.benchmark_weight_matrix and config.benchmark_weight_metadata_md:
            benchmark, benchmark_meta = load_official_benchmark_weights(
                benchmark_weight_matrix=config.benchmark_weight_matrix,
                metadata_md=config.benchmark_weight_metadata_md,
                asof_date=config.asof_date,
                universe_symbols=universe,
            )
        elif config.market_cap_matrix and config.market_cap_metadata_md:
            benchmark = load_cap_weight_proxy(
                market_cap_matrix=config.market_cap_matrix,
                metadata_md=config.market_cap_metadata_md,
                asof_date=config.asof_date,
                universe_symbols=universe,
            )
            benchmark_meta = {
                "benchmark_weight_policy": "market_cap_proxy",
                "benchmark_matrix": config.market_cap_matrix,
            }
        else:
            benchmark, benchmark_meta = load_equal_weight_fallback(universe)
        sigma = load_covariance(
            close_matrix=config.close_matrix,
            metadata_md=config.close_metadata_md,
            asof_date=config.asof_date,
            universe_symbols=universe,
            lookback_days=config.covariance_lookback_days,
        )
        weights, optimizer_meta = optimize_index_enhancement_weights(
            alpha=alpha,
            benchmark_weights=benchmark,
            sigma=sigma,
            max_active_weight=config.max_active_weight,
            te_lambda=config.te_lambda,
            solver=config.solver,
        )
    weights, cardinality_meta = enforce_max_holdings(weights, config.max_holdings)
    optimizer_meta.update(cardinality_meta)

    report = dict(committee_report)
    manager_decision = dict(report.get("manager_decision") or {})
    manager_decision["target_weights"] = {
        symbol: round(float(weight), 12)
        for symbol, weight in weights.sort_index().items()
        if float(weight) > 1e-12
    }
    manager_decision["portfolio_build"] = {
        "status": optimizer_meta["optimizer_status"],
        "risk_model": "diagonal_stock_return_covariance" if config.portfolio_mode != "active_long_only" else "alpha_l2_no_covariance",
        "covariance_lookback_days": config.covariance_lookback_days if config.portfolio_mode != "active_long_only" else None,
        "n_symbols": len(universe),
        "active_weight_l1": (
            round(float((weights - benchmark.reindex(weights.index).fillna(0.0)).abs().sum()), 12)
            if benchmark is not None
            else None
        ),
        **benchmark_meta,
        **optimizer_meta,
    }
    report["manager_decision"] = manager_decision
    constraints = dict(report.get("portfolio_constraints") or {})
    constraints.update(
        {
            "engine": config.portfolio_mode,
            "benchmark_weight_policy": benchmark_meta["benchmark_weight_policy"],
            "max_active_weight": config.max_active_weight,
            "max_holdings": config.max_holdings,
            "max_weight": config.max_weight,
            "long_only": True,
            "fully_invested": True,
        }
    )
    report["portfolio_constraints"] = constraints
    risk_budget = dict(report.get("risk_budget") or {})
    risk_budget.update(
        {
            "te_lambda": config.te_lambda,
            "covariance_lookback_days": config.covariance_lookback_days,
            "active_l2_reg": config.active_l2_reg,
        }
    )
    report["risk_budget"] = risk_budget
    hash_payload = dict(report)
    hash_payload.pop("response_hash", None)
    report["response_hash"] = hash_json(hash_payload)
    return report


def _parse_factor_score_args(values: list[str]) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for item in values:
        if "=" not in item:
            raise ValueError("--factor-score must be CODE=PATH")
        code, raw_path = item.split("=", 1)
        out[code] = _load_frame(raw_path)
    return out


def _factor_scores_from_feature_pack(feature_pack: dict[str, Any], factor_codes: list[str]) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    summaries = feature_pack.get("factor_summaries") or {}
    for code in factor_codes:
        summary = summaries.get(code) or {}
        score_path = summary.get("score_path")
        if not score_path:
            continue
        out[code] = _load_frame(score_path)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Build target_weights for an AI committee report")
    parser.add_argument("--feature-pack", required=True)
    parser.add_argument("--committee-report", required=True)
    parser.add_argument("--factor-score", action="append", default=[], help="FACTOR_CODE=score.parquet; omitted factors are auto-loaded from feature_pack factor_summaries[].score_path")
    parser.add_argument("--universe-matrix", required=True)
    parser.add_argument("--universe-metadata-md", required=True)
    parser.add_argument("--close-matrix", required=True)
    parser.add_argument("--close-metadata-md", required=True)
    parser.add_argument("--portfolio-mode", default="index_enhancement", choices=["index_enhancement", "active_long_only"])
    parser.add_argument("--market-cap-matrix", default=None)
    parser.add_argument("--market-cap-metadata-md", default=None)
    parser.add_argument("--benchmark-weight-matrix", default=None)
    parser.add_argument("--benchmark-weight-metadata-md", default=None)
    parser.add_argument("--covariance-lookback-days", type=int, default=120)
    parser.add_argument("--max-active-weight", type=float, default=0.01)
    parser.add_argument("--max-holdings", type=int, default=100)
    parser.add_argument("--max-weight", type=float, default=0.05)
    parser.add_argument("--active-l2-reg", type=float, default=1e-3)
    parser.add_argument("--te-lambda", type=float, default=25.0)
    parser.add_argument("--solver", default="CLARABEL")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    feature_pack = _read_json(args.feature_pack)
    report = _read_json(args.committee_report)
    config = PortfolioBuildConfig(
        asof_date=feature_pack["asof_date"],
        universe_matrix=args.universe_matrix,
        universe_metadata_md=args.universe_metadata_md,
        close_matrix=args.close_matrix,
        close_metadata_md=args.close_metadata_md,
        portfolio_mode=args.portfolio_mode,
        market_cap_matrix=args.market_cap_matrix,
        market_cap_metadata_md=args.market_cap_metadata_md,
        benchmark_weight_matrix=args.benchmark_weight_matrix,
        benchmark_weight_metadata_md=args.benchmark_weight_metadata_md,
        covariance_lookback_days=args.covariance_lookback_days,
        max_active_weight=args.max_active_weight,
        max_holdings=args.max_holdings,
        max_weight=args.max_weight,
        active_l2_reg=args.active_l2_reg,
        te_lambda=args.te_lambda,
        solver=args.solver,
    )
    factor_scores = _parse_factor_score_args(args.factor_score)
    auto_factor_scores = _factor_scores_from_feature_pack(
        feature_pack,
        [str(code) for code in report.get("factor_weights", {}).keys()],
    )
    auto_factor_scores.update(factor_scores)
    enriched = enrich_committee_report_with_target_weights(
        feature_pack=feature_pack,
        committee_report=report,
        factor_scores=auto_factor_scores,
        config=config,
    )
    _write_json(args.output, enriched)
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
