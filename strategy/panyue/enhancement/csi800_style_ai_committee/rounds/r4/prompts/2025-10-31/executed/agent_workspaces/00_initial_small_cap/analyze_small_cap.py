from __future__ import annotations

import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件仍使用旧 matrix 入口或直接 matrix parquet 路径。"
    " 单独维护、调整或跑通前必须迁移到 quant_core.data.matrix.MatrixAdapter/MatrixBuilder "
    "或 /auto-data:matrix CLI。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 旧入口仅作历史 research 兼容；维护时必须迁移到 quant_core.data.matrix。

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.data.adapter import MatrixAdapter


ROOT = next(p for p in Path(__file__).resolve().parents if (p / "config/settings.yaml").exists())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-10-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-10-31.json"
OUT = Path(__file__).with_name("small_cap_dossier.json")

ASOF = "2025-10-30"
START = "2024-10-01"


def _clean_float(value):
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(out) or math.isinf(out):
        return None
    return out


def _window_stats(series: pd.Series, n: int) -> dict:
    s = series.dropna().tail(n)
    if s.empty:
        return {"rows": 0}
    equity = (1.0 + s).cumprod()
    dd = equity / equity.cummax() - 1.0
    return {
        "rows": int(s.shape[0]),
        "compound_return": _clean_float(equity.iloc[-1] - 1.0),
        "annualized_vol": _clean_float(s.std(ddof=0) * np.sqrt(252)),
        "max_drawdown": _clean_float(dd.min()),
        "mean_daily": _clean_float(s.mean()),
        "hit_rate": _clean_float((s > 0).mean()),
    }


def factor_table(feature_pack: dict) -> list[dict]:
    rows = []
    for code, item in feature_pack["factor_summaries"].items():
        analysis = item.get("analysis", {})
        ic = analysis.get("ic_series", {}).get("windows", {})
        dd = analysis.get("drawdown", {}).get("windows", {})
        exposure = item.get("style_exposure") or {}
        row = {
            "factor": code,
            "display_name": item.get("display_name"),
            "category": item.get("category"),
            "status": item.get("status"),
            "last_observed_date": item.get("last_observed_date"),
            "latest_non_null": item.get("latest_non_null"),
            "size_exposure": _clean_float(exposure.get("size")),
            "beta_exposure": _clean_float(exposure.get("beta")),
            "growth_exposure": _clean_float(exposure.get("growth")),
            "earnings_yield_exposure": _clean_float(exposure.get("earnings_yield")),
            "value_btop_exposure": _clean_float(exposure.get("value_btop")),
            "ic20_mean": _clean_float((ic.get("20") or {}).get("mean")),
            "ic60_mean": _clean_float((ic.get("60") or {}).get("mean")),
            "ic120_mean": _clean_float((ic.get("120") or {}).get("mean")),
            "ir20": _clean_float((ic.get("20") or {}).get("ir")),
            "ir60": _clean_float((ic.get("60") or {}).get("ir")),
            "ir120": _clean_float((ic.get("120") or {}).get("ir")),
            "top_dd20": _clean_float((dd.get("20") or {}).get("group_top_relative_drawdown")),
            "top_dd60": _clean_float((dd.get("60") or {}).get("group_top_relative_drawdown")),
            "top_dd120": _clean_float((dd.get("120") or {}).get("group_top_relative_drawdown")),
            "score_path": item.get("score_path"),
            "source_path": item.get("source_path"),
        }
        current = row["status"] == "ok" and row["last_observed_date"] == ASOF and (row["latest_non_null"] or 0) >= 600
        row["current_usable"] = bool(current)
        if current and row["size_exposure"] is not None:
            dd_penalty = -0.30 if (row["top_dd20"] is not None and row["top_dd20"] < -0.15) else 0.0
            row["small_cap_fit_score"] = _clean_float(
                -1.2 * row["size_exposure"]
                + 2.0 * (row["ic20_mean"] or -1.0)
                + 1.0 * (row["ic60_mean"] or -1.0)
                + 0.5 * (row["ic120_mean"] or -1.0)
                + dd_penalty
            )
        else:
            row["small_cap_fit_score"] = None
        rows.append(row)
    return rows


def dynamic_size_spread() -> dict:
    adapter = MatrixAdapter(code_style="ricequant", auto_update=False)
    close = adapter.get_matrix("ricequant_cn_eq_stock_quote_1d_close", start=START, end=ASOF, warn_stale=False)
    size = adapter.get_matrix("mkt_cn_eq_stock_barra_cne5_1d_size", start=START, end=ASOF, warn_stale=False)
    member = adapter.get_matrix(
        "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
        start=START,
        end=ASOF,
        warn_stale=False,
    )
    turnover = adapter.get_matrix("ricequant_cn_eq_stock_turnover_1d_month", start=START, end=ASOF, warn_stale=False)

    dates = close.index.intersection(size.index).intersection(member.index).sort_values()
    close = close.reindex(dates)
    size = size.reindex(dates)
    member = member.reindex(dates)
    turnover = turnover.reindex(dates)
    returns = close.pct_change(fill_method=None)

    small_ret = []
    large_ret = []
    spread_ret = []
    counts = []
    small_turnover = []
    large_turnover = []
    out_dates = []

    for i in range(1, len(dates)):
        prev_date = dates[i - 1]
        date = dates[i]
        in_universe = member.loc[prev_date].fillna(0) > 0
        size_prev = size.loc[prev_date].where(in_universe).dropna()
        ret = returns.loc[date]
        if size_prev.shape[0] < 400:
            continue
        q25 = size_prev.quantile(0.25)
        q75 = size_prev.quantile(0.75)
        small_cols = size_prev[size_prev <= q25].index
        large_cols = size_prev[size_prev >= q75].index
        sr = ret.reindex(small_cols).dropna()
        lr = ret.reindex(large_cols).dropna()
        if sr.shape[0] < 100 or lr.shape[0] < 100:
            continue
        out_dates.append(str(pd.Timestamp(date).date()))
        small_ret.append(sr.mean())
        large_ret.append(lr.mean())
        spread_ret.append(sr.mean() - lr.mean())
        counts.append({"date": str(pd.Timestamp(date).date()), "small": int(sr.shape[0]), "large": int(lr.shape[0])})
        small_turnover.append(turnover.loc[prev_date].reindex(small_cols).median())
        large_turnover.append(turnover.loc[prev_date].reindex(large_cols).median())

    small_s = pd.Series(small_ret, index=pd.to_datetime(out_dates), name="small_q")
    large_s = pd.Series(large_ret, index=pd.to_datetime(out_dates), name="large_q")
    spread_s = pd.Series(spread_ret, index=pd.to_datetime(out_dates), name="small_minus_large")
    small_to = pd.Series(small_turnover, index=pd.to_datetime(out_dates), name="small_turnover")
    large_to = pd.Series(large_turnover, index=pd.to_datetime(out_dates), name="large_turnover")

    latest_date = dates[-1]
    latest_member = member.loc[latest_date].fillna(0) > 0
    latest_size = size.loc[latest_date].where(latest_member).dropna()
    q25 = latest_size.quantile(0.25)
    q75 = latest_size.quantile(0.75)
    latest_small = latest_size[latest_size <= q25].index
    latest_large = latest_size[latest_size >= q75].index
    latest_turnover = turnover.loc[latest_date]

    return {
        "asof_date": ASOF,
        "dates_used": [out_dates[0], out_dates[-1]] if out_dates else [],
        "current_universe_count": int(latest_member.sum()),
        "current_size_quantiles": {
            "q25": _clean_float(q25),
            "q50": _clean_float(latest_size.quantile(0.50)),
            "q75": _clean_float(q75),
        },
        "current_bucket_counts": {
            "small_q": int(len(latest_small)),
            "large_q": int(len(latest_large)),
        },
        "small_minus_large_windows": {str(n): _window_stats(spread_s, n) for n in (20, 60, 120, 252)},
        "small_abs_windows": {str(n): _window_stats(small_s, n) for n in (20, 60, 120, 252)},
        "large_abs_windows": {str(n): _window_stats(large_s, n) for n in (20, 60, 120, 252)},
        "turnover_by_size_bucket": {
            "latest_small_q_median_month_turnover": _clean_float(latest_turnover.reindex(latest_small).median()),
            "latest_large_q_median_month_turnover": _clean_float(latest_turnover.reindex(latest_large).median()),
            "window_small_q_median_month_turnover": {
                "20": _clean_float(small_to.tail(20).median()),
                "60": _clean_float(small_to.tail(60).median()),
                "120": _clean_float(small_to.tail(120).median()),
            },
            "window_large_q_median_month_turnover": {
                "20": _clean_float(large_to.tail(20).median()),
                "60": _clean_float(large_to.tail(60).median()),
                "120": _clean_float(large_to.tail(120).median()),
            },
        },
        "method_note": "daily small/large buckets are formed with previous trading day's CNE5 size within CSI800; return uses next daily close return; stock close matrix is unadjusted per metadata.",
    }


def main() -> None:
    feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    resource_manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    rows = factor_table(feature_pack)
    current_with_size = [r for r in rows if r["current_usable"] and r["size_exposure"] is not None]
    neg_size = [r for r in current_with_size if r["size_exposure"] < 0]
    top_by_size = sorted(neg_size, key=lambda r: r["size_exposure"])[:30]
    top_by_fit = sorted(
        [r for r in neg_size if r["small_cap_fit_score"] is not None],
        key=lambda r: r["small_cap_fit_score"],
        reverse=True,
    )[:40]
    stale_or_sparse = [
        {
            "factor": r["factor"],
            "category": r["category"],
            "display_name": r["display_name"],
            "last_observed_date": r["last_observed_date"],
            "latest_non_null": r["latest_non_null"],
            "size_exposure": r["size_exposure"],
        }
        for r in rows
        if r["status"] == "ok" and not r["current_usable"]
    ]
    result = {
        "feature_pack_path": str(FEATURE_PACK.relative_to(ROOT)),
        "resource_manifest_path": str(RESOURCE_MANIFEST.relative_to(ROOT)),
        "resource_manifest_counts": {
            kind: sum(1 for item in resource_manifest["resources"] if item.get("source_type") == kind)
            for kind in ("matrix", "factor_standard", "factor_cache")
        },
        "market_state": feature_pack["market_state"],
        "small_cap_style_state": feature_pack["style_state"]["styles"]["small_cap"],
        "factor_rankings": {
            "top_by_negative_size_exposure": top_by_size,
            "top_by_small_cap_fit_score": top_by_fit,
            "stale_or_sparse": stale_or_sparse,
        },
        "dynamic_size_spread": dynamic_size_spread(),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(OUT), "top_fit": [r["factor"] for r in top_by_fit[:10]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
