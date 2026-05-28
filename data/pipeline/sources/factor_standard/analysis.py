"""Derived analysis artifacts for standard factor cache.

This module renders the project-side PNGs and companion parquet files used by
factor review pages. It consumes standard cache and matrix data; it does not
calculate factor scores.
"""

from __future__ import annotations

import argparse
import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
from quant_core.data.adapter import MatrixAdapter
from quant_core.factor.backtest import (
    build_staggered_backtest,
    rank_ic_series,
)
from quant_core.factor.runner import (
    infer_standard_factor_universe,
    load_target_universe_frame,
)


PROJECT_ROOT = Path(__file__).resolve().parents[4]


def run_factor_analysis(
    factor_code: str,
    *,
    horizon: int = 10,
    groups: int = 20,
    render_png: bool = True,
    force: bool = False,
) -> dict:
    pipeline = FactorStandardPipeline()
    entry = pipeline._find_entry(factor_code)
    if entry is None:
        raise ValueError(f"standard factor not found: {factor_code}")

    cache_dir = pipeline._cache_dir_for(entry)
    score = _read_frame(cache_dir / "score.parquet")
    if score is None or score.empty:
        raise FileNotFoundError(f"score.parquet is missing or empty: {cache_dir}")

    out_dir = cache_dir / f"analysis_{int(horizon)}d_{int(groups)}g"
    summary_path = out_dir / "summary.json"
    if summary_path.exists() and not force:
        return {"status": "skipped", "reason": "analysis exists", "output_dir": str(out_dir)}
    out_dir.mkdir(parents=True, exist_ok=True)

    adj_close = _load_adjusted_close(entry, score.index, horizon)
    filters = _load_backtest_filters(adj_close)
    tradeable = _tradeable_mask(adj_close, filters)

    universe_context = infer_standard_factor_universe(factor_code, project_root=PROJECT_ROOT)
    target_universe = (
        load_target_universe_frame(
            universe_context,
            score.index,
            project_root=PROJECT_ROOT,
            columns=score.columns,
        )
        if universe_context is not None
        else None
    )

    backtest = build_staggered_backtest(
        score,
        adj_close,
        horizon=horizon,
        groups=groups,
        tradeable=tradeable,
        target_universe=target_universe,
    )
    ic = rank_ic_series(
        score,
        adj_close,
        horizon=horizon,
        tradeable=tradeable,
        target_universe=target_universe,
    )
    nav = _nav_frame_from_returns(backtest.returns)
    group_nav = (1.0 + backtest.group_returns.fillna(0.0)).cumprod()

    backtest.returns.to_parquet(out_dir / "returns.parquet")
    nav.to_parquet(out_dir / "nav.parquet")
    backtest.group_returns.to_parquet(out_dir / "group_returns.parquet")
    group_nav.to_parquet(out_dir / "group_nav.parquet")
    ic.to_parquet(out_dir / "ic_daily.parquet")
    backtest.coverage.to_parquet(out_dir / "coverage.parquet")

    summary = _summary(
        factor_code=str(entry["factor_code"]).upper(),
        horizon=horizon,
        groups=groups,
        cache_dir=cache_dir,
        out_dir=out_dir,
        nav=nav,
        group_nav=group_nav,
        ic=ic,
        coverage=backtest.coverage,
        warnings=backtest.warnings,
        universe_context=universe_context,
    )
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=_json_default),
        encoding="utf-8",
    )

    if render_png:
        _render_pngs(out_dir, nav, group_nav, ic, backtest.coverage, horizon, groups, summary)

    return {"status": "done", "output_dir": str(out_dir), "summary": summary}


def _read_frame(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    frame = pd.read_parquet(path)
    if not isinstance(frame.index, pd.DatetimeIndex):
        frame = frame.copy()
        frame.index = pd.to_datetime(frame.index, format="mixed")
    return frame.sort_index()


def _price_fields_for_entry(entry: dict) -> tuple[str, str | None]:
    fields = {
        str(item.get("field", ""))
        for item in entry.get("matrix_inputs", [])
        if isinstance(item, dict)
    }
    close = next((field for field in fields if field.endswith("_close")), "")
    adj = next((field for field in fields if field.endswith("_adj_factor")), None)
    if not close:
        close = "ricequant_cn_eq_stock_quote_1d_close"
    return close, adj


def _load_adjusted_close(entry: dict, score_index: pd.Index, horizon: int) -> pd.DataFrame:
    close_field, adj_field = _price_fields_for_entry(entry)
    dates = pd.DatetimeIndex(score_index)
    start = (dates.min() - timedelta(days=10)).date().isoformat()
    end = (dates.max() + timedelta(days=max(45, int(horizon) * 4 + 20))).date().isoformat()
    adapter = MatrixAdapter(matrix_root=PROJECT_ROOT / ".data" / "matrix")
    close = adapter.get_matrix(close_field, start=start, end=end, warn_stale=False)
    if not isinstance(close.index, pd.DatetimeIndex):
        close = close.copy()
        close.index = pd.to_datetime(close.index)
    close = close.sort_index()
    if adj_field:
        adj = adapter.get_matrix(adj_field, start=start, end=end, warn_stale=False)
        adj = adj.reindex(index=close.index, columns=close.columns)
        close = close.astype("float64") * adj.astype("float64")
    return close.astype("float64")


def _load_backtest_filters(adj_close: pd.DataFrame) -> dict[str, pd.DataFrame]:
    adapter = MatrixAdapter(matrix_root=PROJECT_ROOT / ".data" / "matrix")
    start = adj_close.index.min().date().isoformat()
    end = adj_close.index.max().date().isoformat()
    filters: dict[str, pd.DataFrame] = {}
    optional = {
        "st": "ricequant_cn_cs_st",
        "suspended": "ricequant_cn_eq_stock_quote_1d_suspended",
        "listed_date": "ricequant_cn_cs_basicinfo_listed_date",
    }
    for key, field in optional.items():
        try:
            if key == "listed_date":
                frame = adapter.get_matrix(field, warn_stale=False)
            else:
                frame = adapter.get_matrix(field, start=start, end=end, warn_stale=False)
        except FileNotFoundError:
            continue
        if not isinstance(frame.index, pd.DatetimeIndex):
            frame = frame.copy()
            frame.index = pd.to_datetime(frame.index)
        filters[key] = frame.sort_index()
    return filters


def _tradeable_mask(
    adj_close: pd.DataFrame,
    filters: dict[str, pd.DataFrame],
    *,
    min_listed_days: int = 60,
) -> pd.DataFrame:
    mask = adj_close.notna()
    st = filters.get("st")
    if st is not None and not st.empty:
        st_flag = st.reindex(index=adj_close.index, columns=adj_close.columns).fillna(0.0).astype("float64")
        mask &= ~st_flag.ne(0.0)
    suspended = filters.get("suspended")
    if suspended is not None and not suspended.empty:
        suspended_flag = suspended.reindex(index=adj_close.index, columns=adj_close.columns).fillna(0.0).astype("float64")
        mask &= ~suspended_flag.ne(0.0)
    listed = filters.get("listed_date")
    if listed is not None and not listed.empty:
        listed_row = listed.iloc[-1].reindex(adj_close.columns)
        listed_dates = pd.to_datetime(listed_row, errors="coerce").to_numpy(dtype="datetime64[D]")
        date_values = adj_close.index.to_numpy(dtype="datetime64[D]")
        days = (date_values[:, None] - listed_dates[None, :]).astype("timedelta64[D]").astype("float64")
        listed_ok = np.isnat(listed_dates)[None, :] | (days >= float(min_listed_days))
        mask &= pd.DataFrame(listed_ok, index=adj_close.index, columns=adj_close.columns)
    return mask.fillna(False)


def _nav_frame_from_returns(returns: pd.DataFrame) -> pd.DataFrame:
    nav = pd.DataFrame(index=returns.index)
    nav["long_nav"] = (1.0 + returns["long"].fillna(0.0)).cumprod()
    nav["benchmark_nav"] = (1.0 + returns["benchmark"].fillna(0.0)).cumprod()
    nav["excess_nav"] = (1.0 + returns["excess"].fillna(0.0)).cumprod()
    nav["long_short_nav"] = (1.0 + returns["long_short"].fillna(0.0)).cumprod()
    nav["long_drawdown"] = nav["long_nav"] / nav["long_nav"].cummax() - 1.0
    nav["excess_drawdown"] = nav["excess_nav"] / nav["excess_nav"].cummax() - 1.0
    return nav


def _summary(
    *,
    factor_code: str,
    horizon: int,
    groups: int,
    cache_dir: Path,
    out_dir: Path,
    nav: pd.DataFrame,
    group_nav: pd.DataFrame,
    ic: pd.DataFrame,
    coverage: pd.DataFrame,
    warnings: list[str],
    universe_context,
) -> dict:
    ic_col = ic.columns[0] if not ic.empty else None
    ic_series = ic[ic_col].dropna() if ic_col is not None else pd.Series(dtype="float64")
    target_cov = coverage["target_coverage"].dropna() if "target_coverage" in coverage.columns else pd.Series(dtype="float64")
    market_cov = coverage["market_coverage"].dropna() if "market_coverage" in coverage.columns else pd.Series(dtype="float64")
    return {
        "factor_code": factor_code,
        "horizon": int(horizon),
        "groups": int(groups),
        "cache_dir": str(cache_dir.relative_to(PROJECT_ROOT)),
        "output_dir": str(out_dir.relative_to(PROJECT_ROOT)),
        "date_range": {
            "start": nav.index.min().date().isoformat() if not nav.empty else None,
            "end": nav.index.max().date().isoformat() if not nav.empty else None,
        },
        "target_universe": universe_context.pool if universe_context is not None else None,
        "target_universe_matrix": universe_context.matrix_name if universe_context is not None else None,
        "coverage_latest": _last_value(target_cov),
        "coverage_min": _safe_float(target_cov.min()) if not target_cov.empty else None,
        "coverage_mean": _safe_float(target_cov.mean()) if not target_cov.empty else None,
        "market_coverage_latest": _last_value(market_cov),
        "market_coverage_min": _safe_float(market_cov.min()) if not market_cov.empty else None,
        "market_coverage_mean": _safe_float(market_cov.mean()) if not market_cov.empty else None,
        "ic_mean": _safe_float(ic_series.mean()) if not ic_series.empty else None,
        "ic_latest": _last_value(ic_series),
        "cum_ic_latest": _safe_float(ic_series.fillna(0.0).cumsum().iloc[-1]) if not ic_series.empty else None,
        "long_nav_latest": _last_value(nav["long_nav"]) if "long_nav" in nav.columns else None,
        "excess_nav_latest": _last_value(nav["excess_nav"]) if "excess_nav" in nav.columns else None,
        "best_group": _best_group(group_nav),
        "warnings": warnings,
    }


def _render_pngs(
    out_dir: Path,
    nav: pd.DataFrame,
    group_nav: pd.DataFrame,
    ic: pd.DataFrame,
    coverage: pd.DataFrame,
    horizon: int,
    groups: int,
    summary: dict,
) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["font.sans-serif"] = [
        "Arial Unicode MS",
        "PingFang SC",
        "Heiti SC",
        "SimHei",
        "DejaVu Sans",
    ]

    _plot_ic_coverage(out_dir / "ic_coverage.png", ic, coverage, horizon, summary)
    _plot_nav_drawdown(out_dir / "nav_drawdown.png", nav)
    _plot_groups_nav(out_dir / "groups_nav.png", group_nav, groups)
    _plot_group_bar(out_dir / "group_bar.png", group_nav)


def _plot_ic_coverage(path: Path, ic: pd.DataFrame, coverage: pd.DataFrame, horizon: int, summary: dict) -> None:
    import matplotlib.pyplot as plt

    fig, (ax_ic, ax_cov) = plt.subplots(2, 1, figsize=(18, 9), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    title_universe = summary.get("target_universe") or "target"
    ic_col = ic.columns[0] if not ic.empty else None
    if ic_col is not None:
        ax_ic.plot(ic.index, ic[ic_col], color="#2563eb", linewidth=1.1, label=f"IC({horizon}d)")
        ax_cum = ax_ic.twinx()
        ax_cum.plot(ic.index, ic[ic_col].fillna(0.0).cumsum(), color="#dc2626", linewidth=1.4, label="累计IC")
        ax_cum.set_ylabel("累计IC")
        lines, labels = ax_ic.get_legend_handles_labels()
        lines2, labels2 = ax_cum.get_legend_handles_labels()
        ax_ic.legend(lines + lines2, labels + labels2, loc="upper left", frameon=False)
    ax_ic.axhline(0, color="#9ca3af", linewidth=0.8)
    ax_ic.set_ylabel("IC")
    ax_ic.set_title(f"{summary.get('factor_code', '')} | IC 与覆盖度")
    ax_ic.grid(True, color="#e5e7eb", linewidth=0.7)

    if "target_coverage" in coverage.columns:
        ax_cov.plot(coverage.index, coverage["target_coverage"], color="#0f766e", linewidth=1.4, label=f"目标 universe 覆盖率 ({title_universe})")
    if "market_coverage" in coverage.columns:
        ax_cov.plot(coverage.index, coverage["market_coverage"], color="#64748b", linewidth=1.0, linestyle="--", label="全市场可交易覆盖率")
    ax_cov.set_ylim(0, 1.02)
    ax_cov.set_ylabel("覆盖率")
    ax_cov.legend(loc="lower left", frameon=False)
    ax_cov.grid(True, color="#e5e7eb", linewidth=0.7)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def _plot_nav_drawdown(path: Path, nav: pd.DataFrame) -> None:
    import matplotlib.pyplot as plt

    fig, (ax_nav, ax_dd) = plt.subplots(2, 1, figsize=(18, 9), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    for col, label, color in [
        ("long_nav", "多头净值", "#2563eb"),
        ("benchmark_nav", "基准净值", "#94a3b8"),
        ("excess_nav", "相对基准净值", "#dc2626"),
        ("long_short_nav", "多空净值", "#7c3aed"),
    ]:
        if col in nav.columns:
            ax_nav.plot(nav.index, nav[col], linewidth=1.2, label=label, color=color)
    ax_nav.set_ylabel("净值")
    ax_nav.set_title("多头 / 基准 / 超额 / 多空净值")
    ax_nav.legend(loc="upper left", frameon=False)
    ax_nav.grid(True, color="#e5e7eb", linewidth=0.7)

    for col, label, color in [
        ("long_drawdown", "多头回撤", "#2563eb"),
        ("excess_drawdown", "相对基准回撤", "#dc2626"),
    ]:
        if col in nav.columns:
            ax_dd.fill_between(nav.index, nav[col], 0, alpha=0.18, color=color, label=label)
            ax_dd.plot(nav.index, nav[col], linewidth=0.8, color=color)
    ax_dd.set_ylabel("回撤")
    ax_dd.legend(loc="lower left", frameon=False)
    ax_dd.grid(True, color="#e5e7eb", linewidth=0.7)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def _plot_groups_nav(path: Path, group_nav: pd.DataFrame, groups: int) -> None:
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(18, 7))
    cmap = plt.get_cmap("viridis")
    denom = max(groups - 1, 1)
    for col in group_nav.columns:
        try:
            idx = int(col)
        except Exception:  # noqa: BLE001
            idx = 0
        ax.plot(group_nav.index, group_nav[col], linewidth=0.9, color=cmap(idx / denom), label=f"G{idx + 1}")
    ax.set_title(f"{groups}组净值")
    ax.set_ylabel("分组净值")
    ax.grid(True, color="#e5e7eb", linewidth=0.7)
    ax.legend(loc="upper left", ncol=4, frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def _plot_group_bar(path: Path, group_nav: pd.DataFrame) -> None:
    import matplotlib.pyplot as plt

    values = group_nav.iloc[-1] - 1.0 if not group_nav.empty else pd.Series(dtype="float64")
    labels = [f"G{int(col) + 1}" if str(col).isdigit() else str(col) for col in values.index]
    fig, ax = plt.subplots(figsize=(12, 5))
    ax.bar(labels, values.values, color="#0f766e")
    ax.axhline(0, color="#9ca3af", linewidth=0.8)
    ax.set_title("分组区间累计收益")
    ax.set_ylabel("累计收益")
    ax.grid(True, axis="y", color="#e5e7eb", linewidth=0.7)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def _best_group(group_nav: pd.DataFrame) -> str | None:
    if group_nav.empty:
        return None
    values = group_nav.iloc[-1] - 1.0
    if values.dropna().empty:
        return None
    col = values.idxmax()
    try:
        return f"G{int(col) + 1}"
    except Exception:  # noqa: BLE001
        return str(col)


def _last_value(series: pd.Series) -> float | None:
    values = series.dropna()
    if values.empty:
        return None
    return _safe_float(values.iloc[-1])


def _safe_float(value) -> float | None:
    try:
        out = float(value)
    except Exception:  # noqa: BLE001
        return None
    if not np.isfinite(out):
        return None
    return out


def _json_default(value):
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return _safe_float(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    return str(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="生成标准因子分析 parquet 与 PNG")
    parser.add_argument("factor_code")
    parser.add_argument("--horizon", type=int, default=10)
    parser.add_argument("--groups", type=int, default=20)
    parser.add_argument("--no-png", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    result = run_factor_analysis(
        args.factor_code,
        horizon=args.horizon,
        groups=args.groups,
        render_png=not args.no_png,
        force=args.force,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=_json_default))


if __name__ == "__main__":
    main()
