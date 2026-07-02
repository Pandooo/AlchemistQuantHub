"""PIT-safe feature pack construction for AI committee strategy research."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

from _feature_pack_schema import hash_json, hash_text, validate_feature_pack


DEFAULT_WINDOWS = (20, 60, 120)
DEFAULT_UNIVERSE_MATRIX = "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member"
DEFAULT_BENCHMARK_WEIGHT_MATRIX = "gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight"
DEFAULT_BENCHMARK_SYMBOL = "000906.XSHG"
DEFAULT_FACTOR_ANALYSIS_UNIVERSE = "000906_xshg"
DEFAULT_FACTOR_ANALYSIS_VARIANT = ("raw", "rebalance_20d")
DEFAULT_RESEARCH_INPUT_CONTRACT = {
    "schema_version": "ai_committee_research_input_contract.v1",
    "pack_profile": "agent_research",
    "include": {
        "benchmark_weights": False,
        "factor_correlation_snapshot": False,
        "symbols_sample": False,
    },
    "style_views": ["growth", "value", "large_cap", "small_cap"],
    "post_selection_diagnostics": {
        "factor_correlation": True,
        "coverage_overlap": True,
    },
    "agent_workspace": {
        "allow_tmp_scripts": True,
        "write_scope": "rounds/rN/agent_workspaces/<rebalance_date>/<agent>/",
        "network": "disabled_by_default",
    },
}

INDEX_INDICATOR_MATRICES = {
    "pe_ttm": "ricequant_cn_eq_index_indicator_1d_pe_ttm",
    "pb_lf": "ricequant_cn_eq_index_indicator_1d_pb_lf",
    "pb_ttm": "ricequant_cn_eq_index_indicator_1d_pb_ttm",
    "dividend_yield_ttm": "ricequant_cn_eq_index_indicator_1d_dividend_yield_ttm",
    "total_market_value": "ricequant_cn_eq_index_indicator_1d_total_market_value",
    "free_circulation_market_value": "ricequant_cn_eq_index_indicator_1d_free_circulation_market_value",
}

CNE5_STYLE_MATRICES = {
    "growth": "mkt_cn_eq_stock_barra_cne5_1d_growth",
    "value_btop": "mkt_cn_eq_stock_barra_cne5_1d_btop",
    "size": "mkt_cn_eq_stock_barra_cne5_1d_size",
    "beta": "mkt_cn_eq_stock_barra_cne5_1d_beta",
    "earnings_yield": "mkt_cn_eq_stock_barra_cne5_1d_earnyild",
}

CORE_MATRIX_INPUTS = {
    "stock_close": "ricequant_cn_eq_stock_quote_1d_close",
    "index_close": "ricequant_cn_eq_index_quote_1d_close",
    "turnover_month": "ricequant_cn_eq_stock_turnover_1d_month",
    "industry_zx1": "gild_cn_eq_stock_industry_zx1_firstindustrycode",
    "rf_yield_curve": "gild_cn_fi_rate_1d_yield_rate",
    # Legacy derived matrix: return calculation and stock-axis broadcast belong
    # here. Use wind_cn_eq_index_wanda_1d_s_dq_close as the raw-state input when this
    # feature pack is migrated.
    "market_wanda_return": "wind_cn_eq_stock_market_1d_wanda_return",
}


def _read_frame(path: Path) -> pd.DataFrame:
    if path.suffix == ".parquet":
        return pd.read_parquet(path)
    if path.suffix == ".csv":
        return pd.read_csv(path, index_col=0, parse_dates=True)
    raise ValueError(f"unsupported score file: {path}")


def _json_float(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(out) or math.isinf(out):
        return None
    return out


def _json_int(value: Any) -> int | None:
    try:
        if pd.isna(value):
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _series_numeric(values: pd.Series) -> pd.Series:
    return pd.to_numeric(values, errors="coerce").dropna()


def _to_datetime_index(values: Any) -> pd.DatetimeIndex:
    try:
        return pd.DatetimeIndex(pd.to_datetime(values, errors="coerce", format="mixed"))
    except TypeError:
        return pd.DatetimeIndex(pd.to_datetime(values, errors="coerce"))


def _series_stats(values: pd.Series) -> dict[str, Any]:
    numeric = _series_numeric(values)
    return {
        "count": int(numeric.shape[0]),
        "mean": _json_float(numeric.mean()) if not numeric.empty else None,
        "std": _json_float(numeric.std(ddof=0)) if numeric.shape[0] > 1 else 0.0,
        "median": _json_float(numeric.median()) if not numeric.empty else None,
        "min": _json_float(numeric.min()) if not numeric.empty else None,
        "max": _json_float(numeric.max()) if not numeric.empty else None,
    }


def _tail_window_stats(series: pd.Series, windows: tuple[int, ...] = DEFAULT_WINDOWS) -> dict[str, Any]:
    out: dict[str, Any] = {}
    numeric = _series_numeric(series).sort_index()
    for window in windows:
        tail = numeric.tail(window)
        out[str(window)] = {
            "rows": int(tail.shape[0]),
            "mean": _json_float(tail.mean()) if not tail.empty else None,
            "std": _json_float(tail.std(ddof=0)) if tail.shape[0] > 1 else 0.0,
            "last": _json_float(tail.iloc[-1]) if not tail.empty else None,
        }
    return out


def _latest_value(series: pd.Series) -> Any:
    observed = series.dropna()
    if observed.empty:
        return None
    value = observed.iloc[-1]
    return _json_float(value)


def _percentile_rank(series: pd.Series) -> float | None:
    numeric = _series_numeric(series)
    if numeric.empty:
        return None
    latest = numeric.iloc[-1]
    return _json_float((numeric <= latest).mean())


def _max_observed_date_from_index(index: pd.Index, asof_date: str) -> str:
    asof = pd.Timestamp(asof_date)
    if isinstance(index, pd.MultiIndex):
        dates = _to_datetime_index(index.get_level_values(0))
    else:
        dates = _to_datetime_index(index)
    dates = dates.dropna()
    dates = dates[dates <= asof]
    if dates.empty:
        return asof.date().isoformat()
    return dates.max().date().isoformat()


def _matrix_metadata_record(matrix_root: str | Path, name: str, *, role: str) -> dict[str, Any]:
    md_path = Path(matrix_root) / f"{name}.md"
    if not md_path.exists():
        raise FileNotFoundError(f"matrix metadata md not found: {md_path}")
    text = md_path.read_text(encoding="utf-8")
    return {
        "source_type": "matrix",
        "role": role,
        "name": name,
        "metadata_md": str(md_path),
        "metadata_hash": hash_text(text),
    }


def _matrix_input_record(
    matrix_root: str | Path,
    name: str,
    *,
    role: str,
    asof_date: str,
    max_observed_date: str | None = None,
) -> dict[str, Any]:
    record = _matrix_metadata_record(matrix_root, name, role=role)
    record["max_observed_date"] = max_observed_date or asof_date
    return record


def summarize_factor_score(
    factor_code: str,
    score: pd.DataFrame,
    *,
    asof_date: str,
    universe_symbols: list[str] | None = None,
    windows: tuple[int, ...] = DEFAULT_WINDOWS,
) -> dict[str, Any]:
    """Summarize one factor score panel using only rows <= asof_date."""
    if not isinstance(score.index, pd.DatetimeIndex):
        score = score.copy()
        score.index = _to_datetime_index(score.index)
    score = score.loc[score.index.notna()]
    if universe_symbols:
        score = score.reindex(columns=universe_symbols)
    asof = pd.Timestamp(asof_date)
    past = score.loc[score.index <= asof].sort_index()
    if past.empty:
        raise ValueError(f"{factor_code}: no score rows <= {asof_date}")

    latest = past.iloc[-1].dropna()
    summary: dict[str, Any] = {
        "factor_code": factor_code,
        "last_observed_date": past.index[-1].date().isoformat(),
        "n_symbols": int(score.shape[1]),
        "latest_non_null": int(latest.shape[0]),
        "latest_mean": float(latest.mean()) if not latest.empty else None,
        "latest_std": float(latest.std(ddof=0)) if latest.shape[0] > 1 else 0.0,
        "windows": {},
    }
    for window in windows:
        tail = past.tail(window)
        valid = tail.notna()
        flat = pd.Series(tail.to_numpy().ravel()).dropna()
        summary["windows"][str(window)] = {
            "rows": int(tail.shape[0]),
            "coverage": float(valid.sum().sum() / valid.size) if valid.size else 0.0,
            "mean": float(flat.mean()) if not flat.empty else None,
            "std": float(flat.std(ddof=0)) if flat.shape[0] > 1 else 0.0,
        }
    return summary


def _read_score_panel_subset(path: Path, universe_symbols: list[str] | None) -> pd.DataFrame:
    if not universe_symbols:
        return pd.read_parquet(path)
    try:
        import pyarrow.parquet as pq

        schema_cols = set(pq.read_schema(path).names)
        columns = [symbol for symbol in universe_symbols if symbol in schema_cols]
    except Exception:  # noqa: BLE001 - fallback keeps the feature pack builder usable.
        columns = []
    if columns:
        return pd.read_parquet(path, columns=columns)
    return pd.read_parquet(path)


def _summarize_ic_series(
    ic_path: Path,
    *,
    asof_date: str,
    windows: tuple[int, ...] = DEFAULT_WINDOWS,
) -> dict[str, Any]:
    if not ic_path.exists():
        return {"status": "missing"}
    frame = pd.read_parquet(ic_path)
    if not isinstance(frame.index, pd.DatetimeIndex):
        frame = frame.copy()
        frame.index = _to_datetime_index(frame.index)
    frame = frame.loc[frame.index.notna()]
    frame = frame.loc[frame.index <= pd.Timestamp(asof_date)].sort_index()
    if frame.empty:
        return {"status": "empty_before_asof"}
    numeric = frame.select_dtypes(include="number")
    if numeric.empty:
        return {"status": "no_numeric_columns"}
    column = "ic_20d" if "ic_20d" in numeric.columns else str(numeric.columns[0])
    series = numeric[column].dropna()
    out = {
        "status": "ok",
        "path": str(ic_path),
        "column": column,
        "last_observed_date": series.index[-1].date().isoformat() if not series.empty else None,
        "latest": _json_float(series.iloc[-1]) if not series.empty else None,
        "windows": {},
    }
    for window in windows:
        tail = series.tail(window)
        std = tail.std(ddof=0) if tail.shape[0] > 1 else 0.0
        mean = tail.mean() if not tail.empty else None
        out["windows"][str(window)] = {
            "rows": int(tail.shape[0]),
            "mean": _json_float(mean) if mean is not None else None,
            "std": _json_float(std),
            "ir": _json_float(mean / std) if mean is not None and std else None,
        }
    return out


def _summarize_drawdown(
    drawdown_path: Path,
    *,
    asof_date: str,
    windows: tuple[int, ...] = DEFAULT_WINDOWS,
) -> dict[str, Any]:
    if not drawdown_path.exists():
        return {"status": "missing"}
    frame = pd.read_parquet(drawdown_path)
    if not isinstance(frame.index, pd.DatetimeIndex):
        frame = frame.copy()
        frame.index = _to_datetime_index(frame.index)
    frame = frame.loc[frame.index.notna()]
    frame = frame.loc[frame.index <= pd.Timestamp(asof_date)].sort_index()
    if frame.empty:
        return {"status": "empty_before_asof"}
    columns = [col for col in ("group_top_relative_drawdown", "relative_drawdown", "long_short_drawdown") if col in frame]
    if not columns:
        columns = [str(col) for col in frame.select_dtypes(include="number").columns[:3]]
    out: dict[str, Any] = {"status": "ok", "path": str(drawdown_path), "columns": columns, "windows": {}}
    for window in windows:
        tail = frame[columns].tail(window)
        out["windows"][str(window)] = {
            str(col): _json_float(pd.to_numeric(tail[col], errors="coerce").min())
            for col in columns
        }
    return out


def _factor_analysis_dir(
    cache_dir: Path,
    *,
    universe_id: str,
    analysis_variant: tuple[str, str],
) -> Path:
    return cache_dir / "analysis" / universe_id / analysis_variant[0] / analysis_variant[1]


def _factor_cache_dir_from_entity(cache_root: Path, entity: dict[str, Any]) -> Path:
    source_path = Path(str(entity.get("source_path") or ""))
    parts = list(source_path.parts)
    name = str(entity.get("entity_code", "")).lower()
    category = str(entity.get("category") or "unknown")
    if len(parts) >= 2:
        maybe_version = parts[-1]
        if maybe_version.startswith("v") and len(parts) >= 2:
            name = parts[-2]
        else:
            name = parts[-1]
    return cache_root / category / name


def discover_standard_factor_cache_entries(
    *,
    cache_root: str | Path = ".data/factor/result",
) -> list[dict[str, Any]]:
    """Discover standard factor score cache entries from StateIndex."""
    from quant_core.state_index import query

    root = Path(cache_root)
    entries: list[dict[str, Any]] = []
    for entity in sorted(
        query.list_entities("factor_standard", with_cache=True, active_only=True),
        key=lambda item: item["entity_code"],
    ):
        cache_dir = _factor_cache_dir_from_entity(root, entity)
        score_path = cache_dir / "score.parquet"
        if not score_path.exists():
            fallback = sorted(root.glob(f"*/{Path(cache_dir).name}/score.parquet"))
            score_path = fallback[0] if fallback else score_path
            cache_dir = score_path.parent if score_path.exists() else cache_dir
        entries.append({
            "entity": entity,
            "factor_code": str(entity["entity_code"]),
            "category": entity.get("category"),
            "display_name": entity.get("display_name"),
            "source_path": entity.get("source_path"),
            "cache_dir": cache_dir,
            "score_path": score_path,
            "score_available": score_path.exists(),
        })
    return entries


def _factor_style_exposure(
    latest_score: pd.Series,
    style_exposures: dict[str, pd.Series],
) -> dict[str, Any]:
    score = _series_numeric(latest_score)
    out: dict[str, Any] = {}
    for style, exposure in style_exposures.items():
        joined = pd.concat([score.rename("score"), _series_numeric(exposure).rename("exposure")], axis=1).dropna()
        if joined.shape[0] < 30:
            out[style] = None
            continue
        out[style] = _json_float(joined["score"].corr(joined["exposure"]))
    return out


def normalize_research_input_contract(contract: dict[str, Any] | None) -> dict[str, Any]:
    """Merge SPEC-level research input overrides with plugin defaults."""
    merged = json.loads(json.dumps(DEFAULT_RESEARCH_INPUT_CONTRACT))
    if not isinstance(contract, dict):
        return merged
    for key, value in contract.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key].update(value)
        else:
            merged[key] = value
    return merged


def _include_section(contract: dict[str, Any], key: str, *, default: bool = False) -> bool:
    include = contract.get("include") or {}
    if not isinstance(include, dict):
        return default
    return bool(include.get(key, default))


def _project_style_state(style_state: dict[str, Any], contract: dict[str, Any]) -> dict[str, Any]:
    requested = contract.get("style_views") or ["growth", "value", "large_cap", "small_cap"]
    if not isinstance(requested, list):
        requested = ["growth", "value", "large_cap", "small_cap"]
    out: dict[str, Any] = {
        "schema_version": "ai_committee_style_state.role_view.v1",
        "source_model": "barra_cne5",
        "styles": {},
    }
    raw = style_state or {}
    for style in requested:
        if style == "growth":
            out["styles"]["growth"] = {
                "role": "growth",
                "inputs": {"growth": raw.get("growth")},
                "interpretation": "CNE5 growth exposure and percentile state.",
            }
        elif style == "value":
            out["styles"]["value"] = {
                "role": "value",
                "inputs": {
                    "value_btop": raw.get("value_btop"),
                    "earnings_yield": raw.get("earnings_yield"),
                },
                "interpretation": "CNE5 btop and earnings yield proxies for value.",
            }
        elif style == "large_cap":
            out["styles"]["large_cap"] = {
                "role": "large_cap",
                "inputs": {"size": raw.get("size")},
                "interpretation": "Positive CNE5 size exposure proxy.",
            }
        elif style == "small_cap":
            out["styles"]["small_cap"] = {
                "role": "small_cap",
                "inputs": {"size": raw.get("size")},
                "interpretation": "Negative CNE5 size exposure proxy.",
            }
        elif style in raw:
            out["styles"][str(style)] = {
                "role": str(style),
                "inputs": {str(style): raw.get(style)},
            }
    return out


def build_feature_pack(
    *,
    asof_date: str,
    rebalance_date: str,
    factor_scores: dict[str, pd.DataFrame],
    universe_symbols: list[str] | None = None,
    strategy_boundary: dict[str, Any] | None = None,
    input_sources: list[dict[str, Any]] | None = None,
    market_state: dict[str, Any] | None = None,
    style_state: dict[str, Any] | None = None,
    research_input_contract: dict[str, Any] | None = None,
) -> dict[str, Any]:
    contract = normalize_research_input_contract(research_input_contract)
    factor_summaries = {
        code: summarize_factor_score(
            code,
            score,
            asof_date=asof_date,
            universe_symbols=universe_symbols,
        )
        for code, score in sorted(factor_scores.items())
    }
    inputs = input_sources or [
        {
            "source_type": "factor_cache",
            "name": code,
            "max_observed_date": summary["last_observed_date"],
        }
        for code, summary in factor_summaries.items()
    ]
    pack = {
        "schema_version": "ai_committee_feature_pack.v1",
        "asof_date": asof_date,
        "rebalance_date": rebalance_date,
        "strategy_boundary": strategy_boundary or {},
        "research_input_contract": contract,
        "inputs": inputs,
        "universe": {
            "n_symbols": len(universe_symbols) if universe_symbols is not None else None,
        },
        "factor_summaries": factor_summaries,
        "style_state": _project_style_state(style_state or {}, contract),
        "market_state": market_state or {},
    }
    if _include_section(contract, "symbols_sample") and universe_symbols:
        pack["universe"]["symbols_sample"] = list(universe_symbols[:10])
    issues = validate_feature_pack(pack)
    if issues:
        raise ValueError("; ".join(issues))
    pack["feature_pack_hash"] = hash_json(pack)
    return pack


def _state_series(
    adapter: Any,
    matrix_name: str,
    asof_date: str,
    *,
    universe_symbols: list[str] | None = None,
) -> pd.Series:
    series = adapter.state_at(matrix_name, asof_date, universe=universe_symbols)
    return series.sort_index()


def _panel_window(
    adapter: Any,
    matrix_name: str,
    asof_date: str,
    *,
    days: int = 420,
    universe_symbols: list[str] | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    start = (pd.Timestamp(asof_date) - pd.Timedelta(days=days)).date().isoformat()
    frame = adapter.get_matrix(
        matrix_name,
        T=asof_date,
        start=start,
        end=asof_date,
        universe=universe_symbols,
        columns=columns,
        warn_stale=False,
    )
    if not isinstance(frame.index, pd.DatetimeIndex):
        frame = frame.copy()
        frame.index = _to_datetime_index(frame.index)
    frame = frame.loc[frame.index.notna()]
    return frame.sort_index()


def _build_universe_and_benchmark(
    adapter: Any,
    *,
    asof_date: str,
    universe_matrix: str,
    benchmark_weight_matrix: str,
) -> tuple[list[str], pd.Series]:
    membership = _state_series(adapter, universe_matrix, asof_date)
    universe = sorted(str(sym) for sym, value in membership.dropna().items() if float(value) > 0)
    raw_weight = _state_series(adapter, benchmark_weight_matrix, asof_date, universe_symbols=universe)
    weight = pd.to_numeric(raw_weight, errors="coerce").fillna(0.0)
    if weight.sum() > 1.5:
        weight = weight / 100.0
    if weight.sum() > 0:
        weight = weight / weight.sum()
    return universe, weight


def _build_index_indicator_state(
    adapter: Any,
    *,
    asof_date: str,
    benchmark_symbol: str,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, matrix_name in INDEX_INDICATOR_MATRICES.items():
        try:
            frame = _panel_window(
                adapter,
                matrix_name,
                asof_date,
                days=365 * 5,
                columns=[benchmark_symbol],
            )
            series = frame[benchmark_symbol] if benchmark_symbol in frame.columns else frame.iloc[:, 0]
            out[key] = {
                "latest": _latest_value(series),
                "last_observed_date": _max_observed_date_from_index(series.dropna().index, asof_date),
                "percentile_5y": _percentile_rank(series),
                "windows": _tail_window_stats(series),
            }
        except Exception as exc:  # noqa: BLE001
            out[key] = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
    pe = out.get("pe_ttm", {}).get("latest")
    if pe and pe > 0:
        out["earnings_yield_from_pe_ttm"] = _json_float(1.0 / pe)
    return out


def _build_fed_model_state(
    adapter: Any,
    *,
    asof_date: str,
    earnings_yield: float | None,
    rf_column: str = "curve10_yt1_10y",
) -> dict[str, Any]:
    try:
        frame = _panel_window(
            adapter,
            CORE_MATRIX_INPUTS["rf_yield_curve"],
            asof_date,
            days=365 * 5,
            columns=[rf_column],
        )
        series = frame[rf_column] if rf_column in frame.columns else frame.iloc[:, 0]
    except Exception as exc:  # noqa: BLE001
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
    rf_latest = _latest_value(series)
    rf_decimal = rf_latest / 100.0 if rf_latest is not None and abs(rf_latest) > 1 else rf_latest
    return {
        "status": "ok",
        "rf_column": rf_column,
        "rf_latest": rf_latest,
        "rf_latest_decimal": _json_float(rf_decimal),
        "rf_percentile_5y": _percentile_rank(series),
        "equity_earnings_yield": earnings_yield,
        "fed_spread": _json_float(earnings_yield - rf_decimal) if earnings_yield is not None and rf_decimal is not None else None,
    }


def _build_return_state(
    adapter: Any,
    *,
    asof_date: str,
    benchmark_symbol: str,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    try:
        close = _panel_window(
            adapter,
            CORE_MATRIX_INPUTS["index_close"],
            asof_date,
            days=365,
            columns=[benchmark_symbol],
        )
        series = close[benchmark_symbol] if benchmark_symbol in close.columns else close.iloc[:, 0]
        ret = pd.to_numeric(series, errors="coerce").dropna().pct_change().dropna()
        out["benchmark"] = {
            "last_close": _latest_value(series),
            "last_observed_date": _max_observed_date_from_index(series.dropna().index, asof_date),
            "return_windows": {},
            "vol_windows": {},
        }
        for window in DEFAULT_WINDOWS:
            tail_close = pd.to_numeric(series, errors="coerce").dropna().tail(window + 1)
            tail_ret = ret.tail(window)
            out["benchmark"]["return_windows"][str(window)] = (
                _json_float(tail_close.iloc[-1] / tail_close.iloc[0] - 1.0)
                if tail_close.shape[0] >= 2
                else None
            )
            out["benchmark"]["vol_windows"][str(window)] = (
                _json_float(tail_ret.std(ddof=0) * math.sqrt(252))
                if tail_ret.shape[0] > 1
                else None
            )
    except Exception as exc:  # noqa: BLE001
        out["benchmark"] = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}

    try:
        market = _panel_window(
            adapter,
            CORE_MATRIX_INPUTS["market_wanda_return"],
            asof_date,
            days=365,
        )
        series = market.select_dtypes(include="number").iloc[:, 0].dropna()
        out["wanda_market_return"] = {
            "column": str(series.name),
            "last_observed_date": _max_observed_date_from_index(series.index, asof_date),
            "latest": _json_float(series.iloc[-1]) if not series.empty else None,
            "windows": _tail_window_stats(series),
        }
    except Exception as exc:  # noqa: BLE001
        out["wanda_market_return"] = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
    return out


def _build_turnover_state(
    adapter: Any,
    *,
    asof_date: str,
    universe_symbols: list[str],
) -> dict[str, Any]:
    try:
        turnover = _panel_window(
            adapter,
            CORE_MATRIX_INPUTS["turnover_month"],
            asof_date,
            days=365 * 2,
            universe_symbols=universe_symbols,
        )
    except Exception as exc:  # noqa: BLE001
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
    median_series = turnover.apply(lambda row: _series_numeric(row).median(), axis=1).dropna()
    latest_cross = turnover.iloc[-1].dropna() if not turnover.empty else pd.Series(dtype=float)
    return {
        "status": "ok",
        "last_observed_date": _max_observed_date_from_index(turnover.index, asof_date),
        "latest_cross_section": _series_stats(latest_cross),
        "median_turnover_percentile_2y": _percentile_rank(median_series),
        "median_turnover_windows": _tail_window_stats(median_series),
    }


def _build_style_state(
    adapter: Any,
    *,
    asof_date: str,
    universe_symbols: list[str],
    benchmark_weights: pd.Series,
) -> tuple[dict[str, Any], dict[str, pd.Series]]:
    out: dict[str, Any] = {}
    latest_exposures: dict[str, pd.Series] = {}
    aligned_weight = pd.to_numeric(benchmark_weights.reindex(universe_symbols), errors="coerce").fillna(0.0)
    if aligned_weight.sum() > 0:
        aligned_weight = aligned_weight / aligned_weight.sum()
    for style, matrix_name in CNE5_STYLE_MATRICES.items():
        try:
            latest = _state_series(adapter, matrix_name, asof_date, universe_symbols=universe_symbols)
            latest = pd.to_numeric(latest, errors="coerce")
            latest_exposures[style] = latest
            history = _panel_window(
                adapter,
                matrix_name,
                asof_date,
                days=365,
                universe_symbols=universe_symbols,
            )
            cross_mean = history.apply(lambda row: _series_numeric(row).mean(), axis=1).dropna()
            weighted_mean = None
            joined = pd.concat([latest.rename("exposure"), aligned_weight.rename("weight")], axis=1).dropna()
            if not joined.empty and joined["weight"].sum() > 0:
                weighted_mean = (joined["exposure"] * joined["weight"]).sum() / joined["weight"].sum()
            out[style] = {
                "matrix": matrix_name,
                "last_observed_date": _max_observed_date_from_index(history.index, asof_date),
                "latest_cross_section": _series_stats(latest),
                "benchmark_weighted_mean": _json_float(weighted_mean),
                "cross_section_mean_percentile_1y": _percentile_rank(cross_mean),
                "cross_section_mean_windows": _tail_window_stats(cross_mean),
            }
        except Exception as exc:  # noqa: BLE001
            out[style] = {"status": "failed", "matrix": matrix_name, "error": f"{type(exc).__name__}: {exc}"}
    out["style_proxy_definitions"] = {
        "growth": "CNE5 growth exposure level and factor correlation",
        "value": "CNE5 btop + earnings_yield exposure proxies",
        "large_cap": "positive CNE5 size exposure proxy",
        "small_cap": "negative CNE5 size exposure proxy",
    }
    return out, latest_exposures


def _build_industry_state(
    adapter: Any,
    *,
    asof_date: str,
    universe_symbols: list[str],
) -> dict[str, Any]:
    try:
        industry = _state_series(
            adapter,
            CORE_MATRIX_INPUTS["industry_zx1"],
            asof_date,
            universe_symbols=universe_symbols,
        ).dropna()
    except Exception as exc:  # noqa: BLE001
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
    counts = industry.astype(str).value_counts()
    out: dict[str, Any] = {
        "status": "ok",
        "n_industries": int(counts.shape[0]),
        "top_industries_by_count": [
            {"industry": str(ind), "count": int(cnt), "weight_equal": _json_float(cnt / len(universe_symbols))}
            for ind, cnt in counts.head(10).items()
        ],
    }
    try:
        close = _panel_window(
            adapter,
            CORE_MATRIX_INPUTS["stock_close"],
            asof_date,
            days=160,
            universe_symbols=universe_symbols,
        )
        industry_returns: dict[str, Any] = {}
        for window in (20, 60, 120):
            if close.shape[0] < window + 1:
                continue
            returns = close.tail(window + 1).iloc[-1] / close.tail(window + 1).iloc[0] - 1.0
            by_industry = returns.groupby(industry.reindex(returns.index).astype(str)).median().dropna()
            industry_returns[str(window)] = [
                {"industry": str(ind), "median_return": _json_float(value)}
                for ind, value in by_industry.sort_values(ascending=False).head(10).items()
            ]
        out["top_industry_returns"] = industry_returns
    except Exception as exc:  # noqa: BLE001
        out["industry_return_status"] = f"failed: {type(exc).__name__}: {exc}"
    return out


def _factor_correlation_snapshot(latest_scores: dict[str, pd.Series]) -> dict[str, Any]:
    if len(latest_scores) < 2:
        return {"status": "insufficient_factors", "n_factors": len(latest_scores)}
    frame = pd.DataFrame(latest_scores)
    corr = frame.corr(min_periods=80)
    pairs: list[dict[str, Any]] = []
    columns = list(corr.columns)
    values: list[float] = []
    for i, left in enumerate(columns):
        for right in columns[i + 1:]:
            value = _json_float(corr.loc[left, right])
            if value is None:
                continue
            values.append(abs(value))
            pairs.append({"left": left, "right": right, "corr": value, "abs_corr": abs(value)})
    pairs.sort(key=lambda item: item["abs_corr"], reverse=True)
    return {
        "status": "ok",
        "n_factors": len(latest_scores),
        "n_pairs": len(pairs),
        "median_abs_corr": _json_float(pd.Series(values).median()) if values else None,
        "max_abs_corr": _json_float(pairs[0]["abs_corr"]) if pairs else None,
        "top_abs_corr_pairs": pairs[:30],
    }


def build_full_standard_feature_pack(
    *,
    asof_date: str,
    rebalance_date: str,
    strategy_boundary: dict[str, Any] | None = None,
    matrix_root: str | Path = ".data/matrix",
    factor_cache_root: str | Path = ".data/factor/result",
    universe_matrix: str = DEFAULT_UNIVERSE_MATRIX,
    benchmark_weight_matrix: str = DEFAULT_BENCHMARK_WEIGHT_MATRIX,
    benchmark_symbol: str = DEFAULT_BENCHMARK_SYMBOL,
    analysis_universe: str = DEFAULT_FACTOR_ANALYSIS_UNIVERSE,
    analysis_variant: tuple[str, str] = DEFAULT_FACTOR_ANALYSIS_VARIANT,
    max_factors: int | None = None,
    research_input_contract: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Build a PIT-safe full-open standard factor feature pack.

    The pack uses StateIndex for standard factor discovery, factor score cache for
    score summaries, and MatrixAdapter for market/style state. All matrix inputs
    are accompanied by metadata md hashes in the returned resource manifest.
    """
    from quant_core.data.matrix import MatrixAdapter

    contract = normalize_research_input_contract(research_input_contract)
    adapter = MatrixAdapter(matrix_root=matrix_root, auto_update=False)
    inputs: list[dict[str, Any]] = []
    resource_manifest: list[dict[str, Any]] = []

    matrix_names = {
        "universe": universe_matrix,
        "benchmark_weight": benchmark_weight_matrix,
        **CORE_MATRIX_INPUTS,
        **INDEX_INDICATOR_MATRICES,
        **CNE5_STYLE_MATRICES,
    }
    for role, name in sorted(matrix_names.items()):
        record = _matrix_input_record(matrix_root, name, role=role, asof_date=asof_date)
        inputs.append(record)
        resource_manifest.append(record)

    universe_symbols, benchmark_weights = _build_universe_and_benchmark(
        adapter,
        asof_date=asof_date,
        universe_matrix=universe_matrix,
        benchmark_weight_matrix=benchmark_weight_matrix,
    )
    style_state, style_exposures = _build_style_state(
        adapter,
        asof_date=asof_date,
        universe_symbols=universe_symbols,
        benchmark_weights=benchmark_weights,
    )
    index_state = _build_index_indicator_state(
        adapter,
        asof_date=asof_date,
        benchmark_symbol=benchmark_symbol,
    )
    market_state = {
        "index_indicators": index_state,
        "fed_model": _build_fed_model_state(
            adapter,
            asof_date=asof_date,
            earnings_yield=index_state.get("earnings_yield_from_pe_ttm"),
        ),
        "returns": _build_return_state(
            adapter,
            asof_date=asof_date,
            benchmark_symbol=benchmark_symbol,
        ),
        "turnover": _build_turnover_state(
            adapter,
            asof_date=asof_date,
            universe_symbols=universe_symbols,
        ),
        "industry": _build_industry_state(
            adapter,
            asof_date=asof_date,
            universe_symbols=universe_symbols,
        ),
    }

    factor_entries = discover_standard_factor_cache_entries(cache_root=factor_cache_root)
    if max_factors is not None:
        factor_entries = factor_entries[:max_factors]
    factor_summaries: dict[str, Any] = {}
    latest_scores: dict[str, pd.Series] = {}
    available = 0
    missing = 0
    analysis_missing = 0
    for entry in factor_entries:
        entity = entry["entity"]
        code = entry["factor_code"]
        standard_record = {
            "source_type": "factor_standard",
            "name": code,
            "category": entry.get("category"),
            "source_path": entry.get("source_path"),
            "lifecycle_state": entity.get("lifecycle_state"),
            "validation_status": entity.get("validation_status"),
        }
        inputs.append(standard_record)
        resource_manifest.append(standard_record)
        if not entry["score_available"]:
            missing += 1
            factor_summaries[code] = {
                "factor_code": code,
                "status": "score_missing",
                "category": entry.get("category"),
                "display_name": entry.get("display_name"),
                "source_path": entry.get("source_path"),
                "score_path": str(entry["score_path"]),
            }
            continue
        score_path = Path(entry["score_path"])
        try:
            score = _read_score_panel_subset(score_path, universe_symbols)
            summary = summarize_factor_score(
                code,
                score,
                asof_date=asof_date,
                universe_symbols=universe_symbols,
            )
            score_for_latest = score.copy()
            score_for_latest.index = _to_datetime_index(score_for_latest.index)
            score_for_latest = score_for_latest.loc[score_for_latest.index.notna()]
            latest = score_for_latest.loc[score_for_latest.index <= pd.Timestamp(asof_date)].sort_index().iloc[-1]
            latest = latest.reindex(universe_symbols).dropna()
            latest_scores[code] = pd.to_numeric(latest, errors="coerce")
            summary.update({
                "status": "ok",
                "category": entry.get("category"),
                "display_name": entry.get("display_name"),
                "source_path": entry.get("source_path"),
                "score_path": str(score_path),
                "style_exposure": _factor_style_exposure(latest, style_exposures),
            })
            analysis_dir = _factor_analysis_dir(
                Path(entry["cache_dir"]),
                universe_id=analysis_universe,
                analysis_variant=analysis_variant,
            )
            ic_summary = _summarize_ic_series(analysis_dir / "ic_series.parquet", asof_date=asof_date)
            drawdown_summary = _summarize_drawdown(analysis_dir / "drawdown.parquet", asof_date=asof_date)
            summary["analysis"] = {
                "analysis_dir": str(analysis_dir),
                "ic_series": ic_summary,
                "drawdown": drawdown_summary,
                "note": "analysis metrics are recomputed from time-series artifacts filtered <= asof_date; full-sample summary.json is not used for PIT metrics",
            }
            if ic_summary.get("status") != "ok":
                analysis_missing += 1
            available += 1
            factor_summaries[code] = summary
            cache_record = {
                "source_type": "factor_cache",
                "name": code,
                "path": str(score_path),
                "max_observed_date": summary["last_observed_date"],
                "analysis_dir": str(analysis_dir),
            }
            inputs.append(cache_record)
            resource_manifest.append(cache_record)
        except Exception as exc:  # noqa: BLE001
            missing += 1
            factor_summaries[code] = {
                "factor_code": code,
                "status": "failed",
                "category": entry.get("category"),
                "display_name": entry.get("display_name"),
                "source_path": entry.get("source_path"),
                "score_path": str(score_path),
                "error": f"{type(exc).__name__}: {exc}",
            }

    pack = {
        "schema_version": "ai_committee_feature_pack.v1",
        "asof_date": asof_date,
        "rebalance_date": rebalance_date,
        "strategy_boundary": strategy_boundary or {},
        "research_input_contract": contract,
        "inputs": inputs,
        "universe": {
            "name": "CSI800",
            "matrix": universe_matrix,
            "benchmark": benchmark_symbol,
            "n_symbols": len(universe_symbols),
        },
        "factor_pool": {
            "mode": "all_standard_factor_cache",
            "requested_factor_count": len(factor_entries),
            "available_score_count": available,
            "missing_or_failed_score_count": missing,
            "analysis_ic_missing_count": analysis_missing,
            "categories": {
                str(category): int(count)
                for category, count in pd.Series([entry.get("category") for entry in factor_entries]).value_counts(dropna=False).items()
            },
        },
        "factor_summaries": factor_summaries,
        "style_state": _project_style_state(style_state, contract),
        "market_state": market_state,
    }
    if _include_section(contract, "symbols_sample"):
        pack["universe"]["symbols_sample"] = universe_symbols[:10]
    if _include_section(contract, "benchmark_weights"):
        pack["benchmark_weights"] = {
            "matrix": benchmark_weight_matrix,
            "sum": _json_float(benchmark_weights.sum()),
            "non_zero": int((benchmark_weights > 0).sum()),
            "top_weights": [
                {"symbol": str(symbol), "weight": _json_float(weight)}
                for symbol, weight in benchmark_weights.sort_values(ascending=False).head(20).items()
            ],
        }
    if _include_section(contract, "factor_correlation_snapshot"):
        pack["factor_correlation_snapshot"] = _factor_correlation_snapshot(latest_scores)
    issues = validate_feature_pack(pack)
    if issues:
        raise ValueError("; ".join(issues))
    pack["feature_pack_hash"] = hash_json(pack)
    return pack, resource_manifest


def _parse_factor_score_args(values: list[str]) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for item in values:
        if "=" not in item:
            raise ValueError("--factor-score must be CODE=PATH")
        code, raw_path = item.split("=", 1)
        out[code] = _read_frame(Path(raw_path))
    return out


def _load_json_arg(path: str | None) -> Any:
    if not path:
        return None
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _load_universe_from_matrix(name: str, asof_date: str, metadata_md: str) -> list[str]:
    md_path = Path(metadata_md)
    if not md_path.exists():
        raise FileNotFoundError(f"universe metadata md not found: {metadata_md}")
    # Reading metadata is a deliberate provenance gate before matrix consumption.
    md_path.read_text(encoding="utf-8")
    from quant_core.data.matrix import MatrixAdapter

    membership = MatrixAdapter(auto_update=False).state_at(name, asof_date)
    return sorted(str(sym) for sym, value in membership.dropna().items() if float(value) > 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build PIT-safe AI committee feature pack")
    parser.add_argument("--asof-date", required=True)
    parser.add_argument("--rebalance-date", required=True)
    parser.add_argument("--full-standard-factor-pool", action="store_true", help="Discover all factor_standard entries and summarize standard score cache")
    parser.add_argument("--matrix-root", default=".data/matrix")
    parser.add_argument("--factor-cache-root", default=".data/factor/result")
    parser.add_argument("--benchmark-symbol", default=DEFAULT_BENCHMARK_SYMBOL)
    parser.add_argument("--benchmark-weight-matrix", default=DEFAULT_BENCHMARK_WEIGHT_MATRIX)
    parser.add_argument("--analysis-universe", default=DEFAULT_FACTOR_ANALYSIS_UNIVERSE)
    parser.add_argument("--analysis-variant", default="/".join(DEFAULT_FACTOR_ANALYSIS_VARIANT), help="factor analysis variant, e.g. raw/rebalance_20d")
    parser.add_argument("--max-factors", type=int, default=None, help="debug/smoke only; omit for full-open pool")
    parser.add_argument("--resource-manifest-output", default=None)
    parser.add_argument("--factor-score", action="append", default=[], help="FACTOR_CODE=score.parquet")
    parser.add_argument("--strategy-boundary-json", default=None)
    parser.add_argument("--input-source-json", default=None)
    parser.add_argument("--market-state-json", default=None)
    parser.add_argument("--style-state-json", default=None)
    parser.add_argument("--research-input-contract-json", default=None)
    parser.add_argument("--universe-matrix", default=None)
    parser.add_argument("--universe-metadata-md", default=None)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    boundary = _load_json_arg(args.strategy_boundary_json) or {}
    research_input_contract = _load_json_arg(args.research_input_contract_json)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)

    if args.full_standard_factor_pool:
        variant_parts = tuple(part for part in args.analysis_variant.split("/") if part)
        if len(variant_parts) != 2:
            raise ValueError("--analysis-variant must look like raw/rebalance_20d")
        pack, resource_manifest = build_full_standard_feature_pack(
            asof_date=args.asof_date,
            rebalance_date=args.rebalance_date,
            strategy_boundary=boundary,
            matrix_root=args.matrix_root,
            factor_cache_root=args.factor_cache_root,
            universe_matrix=args.universe_matrix or DEFAULT_UNIVERSE_MATRIX,
            benchmark_weight_matrix=args.benchmark_weight_matrix,
            benchmark_symbol=args.benchmark_symbol,
            analysis_universe=args.analysis_universe,
            analysis_variant=(variant_parts[0], variant_parts[1]),
            max_factors=args.max_factors,
            research_input_contract=research_input_contract,
        )
        out.write_text(json.dumps(pack, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if args.resource_manifest_output:
            manifest_path = Path(args.resource_manifest_output)
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_payload = {
                "schema_version": "ai_committee_resource_manifest.v1",
                "asof_date": args.asof_date,
                "rebalance_date": args.rebalance_date,
                "feature_pack_path": str(out),
                "feature_pack_hash": pack["feature_pack_hash"],
                "resources": resource_manifest,
                "resource_manifest_hash": hash_json(resource_manifest),
            }
            manifest_path.write_text(
                json.dumps(manifest_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
        print(out)
        return 0

    input_sources = _load_json_arg(args.input_source_json)
    market_state = _load_json_arg(args.market_state_json) or {}
    style_state = _load_json_arg(args.style_state_json) or {}
    universe_symbols = None
    if args.universe_matrix:
        if not args.universe_metadata_md:
            raise ValueError("--universe-metadata-md is required with --universe-matrix")
        universe_symbols = _load_universe_from_matrix(
            args.universe_matrix,
            args.asof_date,
            args.universe_metadata_md,
        )
    pack = build_feature_pack(
        asof_date=args.asof_date,
        rebalance_date=args.rebalance_date,
        factor_scores=_parse_factor_score_args(args.factor_score),
        universe_symbols=universe_symbols,
        strategy_boundary=boundary,
        input_sources=input_sources,
        market_state=market_state,
        style_state=style_state,
        research_input_contract=research_input_contract,
    )
    out.write_text(json.dumps(pack, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
