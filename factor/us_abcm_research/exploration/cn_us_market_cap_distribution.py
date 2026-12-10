#!/usr/bin/env python3
"""CN/US ABCM 市值加权原始收益分布诊断。

本脚本只消费 matrix，保持训练暂停。市值是横截面观察权重，不进入模型六维特征。
输出自包含 HTML、JSON 与可复算 CSV。
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Iterable

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from quant_core.data.adapter import MatrixAdapter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_r1 as FM  # noqa: E402  (SPEC 0.3.32: 窗口跟随 SHORT/LONG_HORIZON)


ROOT = Path(__file__).resolve().parents[3]
MATRIX_ROOT = ROOT / ".data" / "matrix"
DEFAULT_OUTPUT = (
    ROOT
    / "factor"
    / "panyue"
    / "us_abcm_research"
    / "rounds"
    / "r3"
    / "results"
    / "market_cap_distribution"
)
SEED = 20260831
YEARS = tuple(range(2010, 2020))
SCHEMES = ("equal", "log_relative", "cap_softmax")
# SPEC 0.3.32: 主档跟随 LONG_HORIZON (10), 辅档跟随 SHORT_HORIZON (5)。
LONG_H = int(FM.LONG_HORIZON)
SHORT_H = int(FM.SHORT_HORIZON)
METRICS = ("fwd1", "fwd_long")

US_PRICE = "fmp_us_acs_eod_1d_close_cash_total_return_adj"
US_CAP = "fmp_us_acs_mkt_cap_1d_market_cap_repaired"
US_COMMON = "fmp_us_security_static_is_primary_common_non_adr"
US_CIK = "fmp_us_security_profile_static_cik"
US_LISTED = "fmp_us_security_static_listed_date"
US_DELISTED = "fmp_us_security_static_delisted_date"
CN_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
CN_ADJ = "ricequant_cn_eq_stock_quote_1d_adj_factor"
CN_CAP = "ricequant_cn_eq_stock_valuation_1d_market_cap"
CN_MEMBER = "ricequant_cn_eq_stock_universe_1d_all_market_member"


def _log(message: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def _wide(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    if isinstance(out.index, pd.MultiIndex):
        level = "biz_date" if "biz_date" in out.index.names else out.index.names[-1]
        out.index = pd.to_datetime(out.index.get_level_values(level))
    else:
        out.index = pd.to_datetime(out.index)
    out.index = out.index.normalize()
    out = out[~out.index.duplicated(keep="last")].sort_index()
    out.columns = out.columns.astype(str)
    return out


def load_matrix(
    adapter: MatrixAdapter,
    name: str,
    *,
    through: pd.Timestamp | None = None,
    rows: Iterable[pd.Timestamp] | None = None,
) -> pd.DataFrame:
    """MatrixAdapter 唯一消费入口；按需立即裁行以控制内存。"""
    frame = adapter.get_matrix(name, T=None if through is None else str(through.date()))
    frame = _wide(frame)
    if rows is not None:
        frame = frame.reindex(pd.DatetimeIndex(rows))
    return frame


def select_shared_dates(
    us_index: pd.DatetimeIndex,
    cn_index: pd.DatetimeIndex,
    *,
    seed: int = SEED,
) -> pd.DatetimeIndex:
    """固定 seed，在 2010—2019 每年各抽一个有完整前后窗口的共同交易日。"""
    us_index = pd.DatetimeIndex(us_index).sort_values().unique()
    cn_index = pd.DatetimeIndex(cn_index).sort_values().unique()
    common = us_index.intersection(cn_index)
    us_pos = {day: i for i, day in enumerate(us_index)}
    cn_pos = {day: i for i, day in enumerate(cn_index)}
    common = pd.DatetimeIndex(
        day
        for day in common
        if us_pos[day] >= 20
        and cn_pos[day] >= 20
        and us_pos[day] + 21 < len(us_index)
        and cn_pos[day] + 21 < len(cn_index)
    )
    rng = np.random.default_rng(seed)
    chosen: list[pd.Timestamp] = []
    for year in YEARS:
        candidates = common[common.year == year]
        if len(candidates) == 0:
            raise ValueError(f"{year} 年没有满足前20/后21 session 的共同交易日")
        chosen.append(pd.Timestamp(candidates[int(rng.integers(len(candidates)))]))
    return pd.DatetimeIndex(chosen).sort_values()


def needed_price_rows(
    index: pd.DatetimeIndex, sample_dates: Iterable[pd.Timestamp]
) -> pd.DatetimeIndex:
    rows: set[pd.Timestamp] = set()
    index = pd.DatetimeIndex(index)
    for day in sample_dates:
        pos = int(index.get_loc(pd.Timestamp(day)))
        rows.update(
            pd.Timestamp(x)
            for x in index[pos - LONG_H : pos + LONG_H + 2]
        )
    return pd.DatetimeIndex(sorted(rows))


def scheme_weights(cap: np.ndarray, scheme: str) -> np.ndarray:
    """返回归一化观察权重；log_relative 对币种和单位缩放不敏感。"""
    cap = np.asarray(cap, dtype=np.float64)
    if cap.ndim != 1 or len(cap) == 0:
        raise ValueError("cap 必须是一维非空数组")
    if not np.isfinite(cap).all() or np.any(cap <= 0):
        raise ValueError("cap 必须全部有限且为正")
    if scheme == "equal":
        raw = np.ones_like(cap)
    elif scheme == "log_relative":
        median = float(np.median(cap))
        raw = np.log1p(cap / median)
    elif scheme == "cap_softmax":
        log_cap = np.log(cap)
        raw = np.exp(log_cap - np.max(log_cap))
    else:
        raise ValueError(f"未知 weighting scheme: {scheme}")
    total = float(raw.sum())
    if not np.isfinite(total) or total <= 0:
        raise ValueError(f"{scheme} 权重退化")
    return raw / total


def weighted_quantile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    values = np.asarray(values, dtype=np.float64)
    weights = np.asarray(weights, dtype=np.float64)
    valid = np.isfinite(values) & np.isfinite(weights) & (weights > 0)
    values, weights = values[valid], weights[valid]
    if len(values) == 0:
        return math.nan
    order = np.argsort(values, kind="mergesort")
    values, weights = values[order], weights[order]
    cdf = np.cumsum(weights)
    cdf /= cdf[-1]
    return float(np.interp(float(q), cdf, values))


def _rank_corr(left: np.ndarray, right: np.ndarray) -> float:
    valid = np.isfinite(left) & np.isfinite(right)
    if int(valid.sum()) < 3:
        return math.nan
    lrank = pd.Series(left[valid]).rank(method="average").to_numpy()
    rrank = pd.Series(right[valid]).rank(method="average").to_numpy()
    if np.std(lrank) <= 0 or np.std(rrank) <= 0:
        return math.nan
    return float(np.corrcoef(lrank, rrank)[0, 1])


def _clean_cik(value: object, symbol: str) -> str:
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "<na>", "0", "0.0"}:
        return f"SYMBOL:{symbol}"
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    return f"CIK:{text.zfill(10)}"


def build_observations(
    *,
    market: str,
    sample_dates: pd.DatetimeIndex,
    price: pd.DataFrame,
    cap: pd.DataFrame,
    eligibility: pd.DataFrame | pd.Series,
    cik: pd.Series | None = None,
    listed_date: pd.Series | None = None,
    delisted_date: pd.Series | None = None,
) -> pd.DataFrame:
    """按 T 市值构造 T+1→T+2 与 T+1→T+21 原始收益。"""
    symbols = price.columns.intersection(cap.columns)
    if isinstance(eligibility, pd.DataFrame):
        symbols = symbols.intersection(eligibility.columns)
    else:
        symbols = symbols.intersection(eligibility.index)
    if market == "US":
        symbols = symbols.difference(pd.Index(["ATRI"]))
    price = price.reindex(columns=symbols)
    cap = cap.reindex(index=sample_dates, columns=symbols)
    records: list[pd.DataFrame] = []
    for day in sample_dates:
        pos = int(price.index.get_loc(day))
        start = price.iloc[pos + 1]
        with np.errstate(invalid="ignore", divide="ignore"):
            fwd1 = price.iloc[pos + 2] / start - 1.0
            fwd_long = price.iloc[pos + 1 + LONG_H] / start - 1.0
        trailing = price.iloc[pos - LONG_H : pos + 1].pct_change(
            fill_method=None
        ).iloc[1:]
        vol_long = trailing.std(axis=0, ddof=0)
        trailing_short = price.iloc[pos - SHORT_H : pos + 1].pct_change(
            fill_method=None
        ).iloc[1:]
        vol_short = trailing_short.std(axis=0, ddof=0)
        cap_row = cap.loc[day]
        if isinstance(eligibility, pd.DataFrame):
            eligible = eligibility.reindex(
                index=sample_dates, columns=symbols
            ).loc[day].fillna(0).astype(bool)
        else:
            eligible = eligibility.reindex(symbols).fillna(0).astype(bool)
        listed = pd.Series(pd.NaT, index=symbols, dtype="datetime64[ns]")
        delisted = pd.Series(pd.NaT, index=symbols, dtype="datetime64[ns]")
        if market == "US":
            if listed_date is None or delisted_date is None:
                raise ValueError("US 诊断必须提供当前 listed/delisted 身份端点")
            listed = pd.to_datetime(
                listed_date.reindex(symbols), errors="coerce"
            )
            delisted = pd.to_datetime(
                delisted_date.reindex(symbols), errors="coerce"
            )
            identity_interval = (
                listed.notna()
                & (listed <= day)
                & (delisted.isna() | (day <= delisted))
            )
            eligible &= identity_interval
        valid = eligible & np.isfinite(cap_row) & (cap_row > 0)
        frame = pd.DataFrame(
            {
                "date": day,
                "market": market,
                "view": "security_line" if market == "US" else "listed_security",
                "symbol": symbols,
                "market_cap": cap_row.to_numpy(dtype=np.float64),
                "fwd1": fwd1.to_numpy(dtype=np.float64),
                "fwd_long": fwd_long.to_numpy(dtype=np.float64),
                "vol_long": vol_long.to_numpy(dtype=np.float64),
                "vol_short": vol_short.to_numpy(dtype=np.float64),
                "current_listed_date": listed.to_numpy(),
                "current_delisted_date": delisted.to_numpy(),
            }
        )
        frame = frame.loc[valid.to_numpy()].copy()
        if market == "US":
            cik_values = (
                pd.Series(index=symbols, dtype=object)
                if cik is None
                else cik.reindex(symbols)
            )
            frame["issuer_id"] = [
                _clean_cik(value, symbol)
                for value, symbol in zip(
                    cik_values.loc[frame["symbol"]].to_numpy(),
                    frame["symbol"],
                    strict=True,
                )
            ]
        else:
            frame["issuer_id"] = "SYMBOL:" + frame["symbol"].astype(str)
        records.append(frame)
    return pd.concat(records, ignore_index=True)


def issuer_deduplicate(us: pd.DataFrame) -> pd.DataFrame:
    """当前 CIK 敏感性视图：issuer cap 只计一次，share-class 收益等权平均。"""
    rows: list[dict[str, object]] = []
    for (day, issuer), group in us.groupby(["date", "issuer_id"], sort=True):
        rows.append(
            {
                "date": day,
                "market": "US",
                "view": "issuer_dedup_non_pit",
                "symbol": "|".join(sorted(group["symbol"].astype(str))),
                "issuer_id": issuer,
                "market_cap": float(group["market_cap"].max()),
                "fwd1": float(group["fwd1"].mean(skipna=True)),
                "fwd_long": float(group["fwd_long"].mean(skipna=True)),
                "vol_long": float(group["vol_long"].mean(skipna=True)),
                "security_lines": int(len(group)),
                "current_listed_date": group["current_listed_date"].min(),
                "current_delisted_date": group["current_delisted_date"].max(),
            }
        )
    return pd.DataFrame(rows)


def pooled_values_weights(
    observations: pd.DataFrame, metric: str, scheme: str
) -> tuple[np.ndarray, np.ndarray]:
    values: list[np.ndarray] = []
    weights: list[np.ndarray] = []
    groups = []
    for _, group in observations.groupby("date", sort=True):
        valid = (
            np.isfinite(group[metric].to_numpy(dtype=np.float64))
            & np.isfinite(group["market_cap"].to_numpy(dtype=np.float64))
            & (group["market_cap"].to_numpy(dtype=np.float64) > 0)
        )
        group = group.loc[valid]
        if len(group):
            groups.append(group)
    if not groups:
        return np.array([], dtype=np.float64), np.array([], dtype=np.float64)
    date_mass = 1.0 / len(groups)
    for group in groups:
        x = group[metric].to_numpy(dtype=np.float64)
        w = scheme_weights(group["market_cap"].to_numpy(dtype=np.float64), scheme)
        values.append(x)
        weights.append(w * date_mass)
    x = np.concatenate(values)
    w = np.concatenate(weights)
    return x, w / w.sum()


def distribution_stats(
    values: np.ndarray, weights: np.ndarray, *, tail_threshold: float
) -> dict[str, float | int]:
    valid = np.isfinite(values) & np.isfinite(weights) & (weights > 0)
    x, w = values[valid], weights[valid]
    if len(x) == 0:
        return {"n": 0}
    w = w / w.sum()
    mean = float(np.sum(w * x))
    var = float(np.sum(w * np.square(x - mean)))
    std = math.sqrt(max(var, 0.0))
    p05 = weighted_quantile(x, w, 0.05)
    p95 = weighted_quantile(x, w, 0.95)
    downside = x <= p05
    upside = x >= p95
    return {
        "n": int(len(x)),
        "mean": mean,
        "std": std,
        "p01": weighted_quantile(x, w, 0.01),
        "p05": p05,
        "p50": weighted_quantile(x, w, 0.50),
        "p95": p95,
        "p99": weighted_quantile(x, w, 0.99),
        "es05": float(np.sum(w[downside] * x[downside]) / w[downside].sum()),
        "es95": float(np.sum(w[upside] * x[upside]) / w[upside].sum()),
        "tail_abs": float(w[np.abs(x) >= tail_threshold].sum()),
        "effective_n": float(1.0 / np.sum(np.square(w))),
        "top1_weight": float(np.max(w)),
        "top10_weight": float(np.sort(w)[-min(10, len(w)) :].sum()),
        "hhi": float(np.sum(np.square(w))),
    }


def summarize_distributions(observations: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for (market, view), group in observations.groupby(["market", "view"], sort=True):
        for metric in METRICS:
            threshold = 0.05 if metric == "fwd1" else 0.20
            for scheme in SCHEMES:
                x, w = pooled_values_weights(group, metric, scheme)
                row = {
                    "market": market,
                    "view": view,
                    "scope": "pooled_equal_date_mass",
                    "metric": metric,
                    "scheme": scheme,
                }
                row.update(distribution_stats(x, w, tail_threshold=threshold))
                rows.append(row)
                for day, day_group in group.groupby("date", sort=True):
                    valid = np.isfinite(day_group[metric]) & np.isfinite(
                        day_group["market_cap"]
                    )
                    part = day_group.loc[valid & (day_group["market_cap"] > 0)]
                    if len(part) == 0:
                        continue
                    dw = scheme_weights(part["market_cap"].to_numpy(), scheme)
                    date_row = {
                        "market": market,
                        "view": view,
                        "scope": str(pd.Timestamp(day).date()),
                        "metric": metric,
                        "scheme": scheme,
                    }
                    date_row.update(
                        distribution_stats(
                            part[metric].to_numpy(), dw, tail_threshold=threshold
                        )
                    )
                    rows.append(date_row)
    return pd.DataFrame(rows)


def relationship_summary(observations: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for (market, view, day), group in observations.groupby(
        ["market", "view", "date"], sort=True
    ):
        log_cap = np.log(group["market_cap"].to_numpy(dtype=np.float64))
        for metric in ("vol_long", "fwd1", "fwd_long"):
            target = group[metric].to_numpy(dtype=np.float64)
            if metric != "vol_long":
                target = np.abs(target)
            rows.append(
                {
                    "market": market,
                    "view": view,
                    "date": str(pd.Timestamp(day).date()),
                    "target": metric if metric == "vol_long" else f"abs_{metric}",
                    "spearman_log_cap": _rank_corr(log_cap, target),
                    "n": int(np.isfinite(log_cap * target).sum()),
                }
            )
    return pd.DataFrame(rows)


def size_decile_summary(observations: pd.DataFrame) -> pd.DataFrame:
    pieces: list[pd.DataFrame] = []
    for (market, view, day), group in observations.groupby(
        ["market", "view", "date"], sort=True
    ):
        group = group.copy()
        rank = group["market_cap"].rank(method="first", pct=True)
        group["cap_decile"] = np.minimum(np.ceil(rank * 10), 10).astype(int)
        part = (
            group.groupby("cap_decile")
            .agg(
                vol_long=("vol_long", "median"),
                abs_fwd1=("fwd1", lambda x: float(np.nanmedian(np.abs(x)))),
                abs_fwd_long=("fwd_long", lambda x: float(np.nanmedian(np.abs(x)))),
                n=("symbol", "size"),
            )
            .reset_index()
        )
        part.insert(0, "date", str(pd.Timestamp(day).date()))
        part.insert(0, "view", view)
        part.insert(0, "market", market)
        pieces.append(part)
    per_date = pd.concat(pieces, ignore_index=True)
    return (
        per_date.groupby(["market", "view", "cap_decile"], as_index=False)
        .agg(
            vol_long=("vol_long", "mean"),
            abs_fwd1=("abs_fwd1", "mean"),
            abs_fwd_long=("abs_fwd_long", "mean"),
            mean_n=("n", "mean"),
        )
    )


def comparison_table(summary: pd.DataFrame) -> pd.DataFrame:
    pooled = summary[summary["scope"] == "pooled_equal_date_mass"]
    cn = pooled[
        (pooled["market"] == "CN") & (pooled["view"] == "listed_security")
    ]
    rows: list[dict[str, object]] = []
    for view in ("security_line", "issuer_dedup_non_pit"):
        us = pooled[(pooled["market"] == "US") & (pooled["view"] == view)]
        for metric in METRICS:
            for scheme in SCHEMES:
                left = cn[(cn["metric"] == metric) & (cn["scheme"] == scheme)]
                right = us[(us["metric"] == metric) & (us["scheme"] == scheme)]
                if len(left) != 1 or len(right) != 1:
                    continue
                cn_row, us_row = left.iloc[0], right.iloc[0]
                ratio = float(us_row["std"] / cn_row["std"])
                rows.append(
                    {
                        "us_view": view,
                        "metric": metric,
                        "scheme": scheme,
                        "cn_std": float(cn_row["std"]),
                        "us_std": float(us_row["std"]),
                        "us_cn_std_ratio": ratio,
                        "log_std_gap": abs(math.log(ratio)),
                        "cn_tail_abs": float(cn_row["tail_abs"]),
                        "us_tail_abs": float(us_row["tail_abs"]),
                        "cn_effective_n": float(cn_row["effective_n"]),
                        "us_effective_n": float(us_row["effective_n"]),
                    }
                )
    return pd.DataFrame(rows)


def critical_outliers(observations: pd.DataFrame) -> pd.DataFrame:
    """只标记、不删除：超过 SPEC 0.3.28 门槛即阻断权重解释。"""
    us = observations[
        (observations["market"] == "US")
        & (observations["view"] == "security_line")
    ].copy()
    us["critical_fwd1"] = us["fwd1"].abs() > 10.0
    us["critical_fwd_long"] = us["fwd_long"].abs() > 100.0
    out = us[us["critical_fwd1"] | us["critical_fwd_long"]].copy()
    if out.empty:
        return out
    out["reason"] = np.select(
        [
            out["critical_fwd1"] & out["critical_fwd_long"],
            out["critical_fwd1"],
            out["critical_fwd_long"],
        ],
        ["abs_fwd1_gt_10_and_abs_fwd20_gt_100", "abs_fwd1_gt_10", "abs_fwd20_gt_100"],
        default="",
    )
    return out[
        [
            "date",
            "symbol",
            "issuer_id",
            "market_cap",
            "fwd1",
            "fwd_long",
            "vol_long",
            "current_listed_date",
            "current_delisted_date",
            "reason",
        ]
    ].sort_values(["date", "symbol"])


def _image_uri(fig: plt.Figure) -> str:
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def ecdf_figure(observations: pd.DataFrame) -> str:
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
    colors = {"CN": "#2563eb", "US": "#dc2626"}
    styles = {"equal": "-", "log_relative": "--", "cap_softmax": ":"}
    labels = {
        "equal": "equal",
        "log_relative": "log1p(cap/median)",
        "cap_softmax": "cap",
    }
    views = {"CN": "listed_security", "US": "security_line"}
    for ax, metric, limit in zip(axes, METRICS, (0.20, 0.60), strict=True):
        for market, view in views.items():
            group = observations[
                (observations["market"] == market) & (observations["view"] == view)
            ]
            for scheme in SCHEMES:
                x, w = pooled_values_weights(group, metric, scheme)
                order = np.argsort(x)
                x, w = x[order], w[order]
                y = np.cumsum(w)
                keep = (x >= -limit) & (x <= limit)
                ax.plot(
                    x[keep],
                    y[keep],
                    color=colors[market],
                    linestyle=styles[scheme],
                    linewidth=1.6,
                    label=f"{market} · {labels[scheme]}",
                )
        ax.axvline(0, color="#64748b", linewidth=0.8)
        ax.set_title(f"Weighted ECDF · {metric}")
        ax.set_xlabel("raw return")
        ax.set_ylabel("cumulative mass")
        ax.grid(alpha=0.2)
    handles, legend_labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, legend_labels, loc="lower center", ncol=3, frameon=False)
    fig.tight_layout(rect=(0, 0.12, 1, 1))
    return _image_uri(fig)


def decile_figure(deciles: pd.DataFrame) -> str:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for market, view, color in (
        ("CN", "listed_security", "#2563eb"),
        ("US", "security_line", "#dc2626"),
    ):
        part = deciles[(deciles["market"] == market) & (deciles["view"] == view)]
        axes[0].plot(
            part["cap_decile"], part["vol_long"], marker="o", color=color, label=market
        )
        axes[1].plot(
            part["cap_decile"],
            part["abs_fwd_long"],
            marker="o",
            color=color,
            label=market,
        )
    axes[0].set_title("Trailing 20-session volatility")
    axes[1].set_title("Absolute faithful H20 return")
    for ax in axes:
        ax.set_xlabel("market-cap decile (1=small, 10=large)")
        ax.grid(alpha=0.2)
        ax.legend(frameon=False)
    fig.tight_layout()
    return _image_uri(fig)


def gap_figure(comparison: pd.DataFrame) -> str:
    part = comparison[comparison["us_view"] == "security_line"].copy()
    part["key"] = part["metric"] + " · " + part["scheme"]
    fig, ax = plt.subplots(figsize=(10, 4))
    colors = [
        {"equal": "#94a3b8", "log_relative": "#f59e0b", "cap_softmax": "#10b981"}[x]
        for x in part["scheme"]
    ]
    ax.bar(part["key"], part["us_cn_std_ratio"], color=colors)
    ax.axhline(1.0, color="#111827", linewidth=1)
    ax.set_ylabel("US std / CN std")
    ax.set_title("Cross-market raw-return scale ratio (closer to 1 is closer)")
    ax.tick_params(axis="x", rotation=30)
    ax.grid(axis="y", alpha=0.2)
    fig.tight_layout()
    return _image_uri(fig)


def _atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _latest_integrity_audit() -> tuple[Path | None, dict[str, object]]:
    paths = sorted(
        (ROOT / "logs" / "dq_reports" / "fmp").glob(
            "fmp_mkt_cap_integrity_*.json"
        )
    )
    if not paths:
        return None, {}
    path = paths[-1]
    payload = json.loads(path.read_text(encoding="utf-8"))
    return path, dict(payload.get("summary", {}))


def _fmt_pct(frame: pd.DataFrame, columns: Iterable[str]) -> pd.DataFrame:
    out = frame.copy()
    for col in columns:
        if col in out:
            out[col] = out[col].map(
                lambda x: "" if pd.isna(x) else f"{float(x):.3%}"
            )
    return out


def build_html(
    *,
    sample_dates: pd.DatetimeIndex,
    summary: pd.DataFrame,
    relationships: pd.DataFrame,
    deciles: pd.DataFrame,
    comparison: pd.DataFrame,
    observation_counts: pd.DataFrame,
    outliers: pd.DataFrame,
    audit_path: Path | None,
    audit_summary: dict[str, object],
    ecdf_uri: str,
    decile_uri: str,
    gap_uri: str,
) -> str:
    pooled = summary[summary["scope"] == "pooled_equal_date_mass"].copy()
    display_cols = [
        "market",
        "view",
        "metric",
        "scheme",
        "n",
        "mean",
        "std",
        "p01",
        "p05",
        "p50",
        "p95",
        "p99",
        "es05",
        "es95",
        "tail_abs",
        "effective_n",
        "top10_weight",
    ]
    pooled_display = _fmt_pct(
        pooled[display_cols],
        (
            "mean",
            "std",
            "p01",
            "p05",
            "p50",
            "p95",
            "p99",
            "es05",
            "es95",
            "tail_abs",
            "top10_weight",
        ),
    )
    comp_display = comparison.copy()
    comp_display["cn_std"] = comp_display["cn_std"].map(lambda x: f"{x:.3%}")
    comp_display["us_std"] = comp_display["us_std"].map(lambda x: f"{x:.3%}")
    comp_display["us_cn_std_ratio"] = comp_display["us_cn_std_ratio"].map(
        lambda x: f"{x:.3f}×"
    )
    comp_display["cn_tail_abs"] = comp_display["cn_tail_abs"].map(
        lambda x: f"{x:.2%}"
    )
    comp_display["us_tail_abs"] = comp_display["us_tail_abs"].map(
        lambda x: f"{x:.2%}"
    )
    rel_mean = (
        relationships.groupby(["market", "view", "target"], as_index=False)
        .agg(
            mean_spearman=("spearman_log_cap", "mean"),
            min_spearman=("spearman_log_cap", "min"),
            max_spearman=("spearman_log_cap", "max"),
            mean_n=("n", "mean"),
        )
    )
    scores = (
        comparison[comparison["us_view"] == "security_line"]
        .groupby("scheme")["log_std_gap"]
        .mean()
        .sort_values()
    )
    best_scheme = str(scores.index[0])
    equal_score = float(scores.get("equal", math.nan))
    best_score = float(scores.iloc[0])
    data_integrity_pass = outliers.empty
    if not data_integrity_pass:
        weighting_text = (
            f"DATA_INTEGRITY_FAIL：身份端点过滤后仍有 {len(outliers)} 个临界异常。"
            "这些原值没有被删除或截尾，因此当前 CN/US 波动尺度和权重优劣均不可解释。"
        )
    elif best_scheme == "equal":
        weighting_text = "市值加权没有缩小 CN/US 原始收益波动尺度差，暂不支持改标签/早停口径。"
    else:
        weighting_text = (
            f"在仅比较波动尺度的描述性距离下，{best_scheme} 最接近 A 股；"
            f"平均 |log(US std/CN std)| 从等权 {equal_score:.3f} 降至 {best_score:.3f}。"
        )
    audit_href = "" if audit_path is None else str(audit_path.resolve())
    audit_cards = {
        "有证据修复 stock-day": audit_summary.get("repair_rows", "N/A"),
        "隔离异常 stock-day": audit_summary.get("quarantine_rows", "N/A"),
        "旧规则误收证券": audit_summary.get("legacy_v2_to_v3_symbols", "N/A"),
        "其中进入市值矩阵": audit_summary.get(
            "legacy_v2_to_v3_cap_symbols", "N/A"
        ),
        "ticker 复用候选": audit_summary.get("ticker_reuse_candidates", "N/A"),
    }
    cards_html = "".join(
        f"<div class='card'><span>{key}</span><b>{value}</b></div>"
        for key, value in audit_cards.items()
    )
    sample_table = pd.DataFrame(
        {"year": sample_dates.year, "shared_session": sample_dates.date}
    ).to_html(index=False, border=0)
    gate_status = "PASS" if data_integrity_pass else "DATA_INTEGRITY_FAIL"
    outlier_table = (
        "<p>无临界异常。</p>"
        if outliers.empty
        else _fmt_pct(
            outliers,
            ("fwd1", "fwd_long", "vol_long"),
        ).to_html(index=False, border=0)
    )
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CN-US 市值加权收益分布对比</title>
<style>
body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif;margin:0;background:#f8fafc;color:#172033}}
main{{max-width:1320px;margin:auto;padding:28px}} h1{{margin:0 0 8px}} h2{{margin-top:30px}}
.lead{{font-size:17px;color:#475569}} .status{{background:#fff7ed;border-left:5px solid #f97316;padding:14px 18px;border-radius:8px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin:18px 0}}
.card{{background:white;border:1px solid #e2e8f0;border-radius:10px;padding:14px;display:flex;flex-direction:column;gap:8px}}
.card span{{font-size:13px;color:#64748b}} .card b{{font-size:24px}}
.panel{{background:white;border:1px solid #e2e8f0;border-radius:12px;padding:18px;margin:14px 0;overflow:auto}}
table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{border-bottom:1px solid #e2e8f0;padding:7px 9px;text-align:right;white-space:nowrap}}
th:first-child,td:first-child{{text-align:left}} th{{background:#f1f5f9;position:sticky;top:0}}
img{{max-width:100%;height:auto}} code{{background:#eef2ff;padding:2px 5px;border-radius:4px}} .warn{{color:#b45309}}
</style></head>
<body><main>
<h1>CN-US 市值加权原始收益分布对比</h1>
<p class="lead">US ABCM 0.3.28 · 固定 seed {SEED} · 2010—2019 每年一个共同交易日</p>
<div class="status"><b>训练状态：PAUSED · 数据门：{gate_status}</b><br>本报告只判断统计口径，不修改六维特征、rank-CDF 标签、faithful R²、早停或模型。</div>
<div class="cards">{cards_html}</div>
<section class="panel"><h2>先说结论</h2>
<p>{weighting_text}</p>
<p>这只是十个横截面的诊断证据，不能自动授权训练。US 身份筛选和 CIK 去重来自当前静态快照，均为 <b>NON_PIT</b>；正式历史训练仍缺永久证券身份桥。</p>
</section>
<section class="panel"><h2>临界收益异常（原值保留，不截尾）</h2>
<p>门槛：`abs(fwd1)&gt;10` 或 `abs(fwd_long)&gt;100`。命中即禁止解释权重优劣。</p>
{outlier_table}</section>
<section class="panel"><h2>抽样日期与样本数</h2>{sample_table}
{observation_counts.to_html(index=False, border=0)}</section>
<section class="panel"><h2>加权经验分布</h2>
<p>“加权收益分布”按观察权重构造经验 CDF，不是把每只收益直接乘权重。每个日期先归一化，再给十个日期等质量。1日=`T+1→T+2`；H20=`T+1→T+21`，与 ABCM faithful forward-return 索引一致。</p>
<img src="{ecdf_uri}" alt="weighted ECDF"></section>
<section class="panel"><h2>CN/US 波动尺度比</h2><img src="{gap_uri}" alt="std ratio">
{comp_display.to_html(index=False, border=0)}</section>
<section class="panel"><h2>市值与波动/尾部关系</h2><img src="{decile_uri}" alt="cap deciles">
{rel_mean.to_html(index=False, border=0, float_format=lambda x: f"{x:.4f}")}</section>
<section class="panel"><h2>完整 pooled 统计</h2>{pooled_display.to_html(index=False, border=0)}</section>
<section class="panel"><h2>口径说明</h2>
<ul>
<li><b>equal</b>：每只证券等权。</li>
<li><b>log_relative</b>：`log1p(cap / 当日横截面中位数)` 后归一化；对人民币/美元和元/万元换算不敏感。</li>
<li><b>cap_softmax</b>：温度 1 的 `softmax(log cap)`，数学上严格等于 `cap/sum(cap)`。</li>
<li>CN：米筐历史全市场 membership、总市值、未复权 close×adj_factor。</li>
<li>US：FMP 修复市值、当前普通股非 ADR 静态分类、当前 listed/delisted 身份支持区间、现金全收益 close，剔除 ATRI；issuer 视图以当前 CIK 去重，issuer cap 取同组最大值，share-class 收益等权平均。</li>
</ul>
<p class="warn">局限：FMP ticker 不是永久证券 ID；当前身份/CIK 不能倒填为历史 PIT。市值 5000 行截断、无证据 ADR 单位与 share-class 映射不做猜测。</p>
<p>FMP 修复审计：<a href="{audit_href}">{audit_href or "未找到"}</a></p>
</section>
</main></body></html>"""


def run(output_dir: Path = DEFAULT_OUTPUT) -> dict[str, object]:
    adapter = MatrixAdapter(MATRIX_ROOT)
    through = pd.Timestamp("2020-03-31")
    _log("加载 CN/US faithful 价格轴并选择固定共同交易日")
    us_all = load_matrix(adapter, US_PRICE, through=through)
    cn_close_all = load_matrix(adapter, CN_CLOSE, through=through)
    sample_dates = select_shared_dates(us_all.index, cn_close_all.index)
    _log("sample=" + ",".join(str(x.date()) for x in sample_dates))

    us_rows = needed_price_rows(us_all.index, sample_dates)
    cn_rows = needed_price_rows(cn_close_all.index, sample_dates)
    us_price = us_all.reindex(us_rows)
    cn_close = cn_close_all.reindex(cn_rows)
    del us_all, cn_close_all

    _log("加载 CN adj factor、两市场市值与历史/静态 eligibility")
    cn_adj = load_matrix(adapter, CN_ADJ, through=through, rows=cn_rows)
    cn_price = cn_close * cn_adj.reindex(
        index=cn_close.index, columns=cn_close.columns
    )
    del cn_close, cn_adj
    us_cap = load_matrix(adapter, US_CAP, through=through, rows=sample_dates)
    cn_cap = load_matrix(adapter, CN_CAP, through=through, rows=sample_dates)
    cn_member = load_matrix(
        adapter, CN_MEMBER, through=through, rows=sample_dates
    )
    us_common_frame = load_matrix(adapter, US_COMMON)
    us_cik_frame = load_matrix(adapter, US_CIK)
    us_listed_frame = load_matrix(adapter, US_LISTED)
    us_delisted_frame = load_matrix(adapter, US_DELISTED)
    us_common = us_common_frame.iloc[-1]
    us_cik = us_cik_frame.iloc[-1]
    us_listed = us_listed_frame.iloc[-1]
    us_delisted = us_delisted_frame.iloc[-1]

    _log("构造原始收益横截面与当前 CIK 去重敏感性视图")
    cn_obs = build_observations(
        market="CN",
        sample_dates=sample_dates,
        price=cn_price,
        cap=cn_cap,
        eligibility=cn_member,
    )
    us_obs = build_observations(
        market="US",
        sample_dates=sample_dates,
        price=us_price,
        cap=us_cap,
        eligibility=us_common,
        cik=us_cik,
        listed_date=us_listed,
        delisted_date=us_delisted,
    )
    us_issuer = issuer_deduplicate(us_obs)
    observations = pd.concat([cn_obs, us_obs, us_issuer], ignore_index=True)

    _log("计算三种权重、尾部、集中度与市值-波动关系")
    summary = summarize_distributions(observations)
    relationships = relationship_summary(observations)
    deciles = size_decile_summary(observations)
    comparison = comparison_table(summary)
    outliers = critical_outliers(observations)
    counts = (
        observations.groupby(["market", "view", "date"], as_index=False)
        .agg(
            securities=("symbol", "size"),
            valid_fwd1=("fwd1", "count"),
            valid_fwd_long=("fwd_long", "count"),
            valid_vol20=("vol_long", "count"),
        )
    )
    counts["date"] = counts["date"].dt.date.astype(str)

    audit_path, audit_summary = _latest_integrity_audit()
    ecdf_uri = ecdf_figure(observations)
    decile_uri = decile_figure(deciles)
    gap_uri = gap_figure(comparison)
    html_text = build_html(
        sample_dates=sample_dates,
        summary=summary,
        relationships=relationships,
        deciles=deciles,
        comparison=comparison,
        observation_counts=counts,
        outliers=outliers,
        audit_path=audit_path,
        audit_summary=audit_summary,
        ecdf_uri=ecdf_uri,
        decile_uri=decile_uri,
        gap_uri=gap_uri,
    )

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = output_dir / f"cn_us_market_cap_distribution_{stamp}"
    paths = {
        "html": stem.with_suffix(".html"),
        "json": stem.with_suffix(".json"),
        "summary_csv": Path(str(stem) + "_summary.csv"),
        "per_date_csv": Path(str(stem) + "_per_date.csv"),
        "relationships_csv": Path(str(stem) + "_relationships.csv"),
        "deciles_csv": Path(str(stem) + "_deciles.csv"),
        "observations_csv": Path(str(stem) + "_observations.csv"),
        "critical_outliers_csv": Path(str(stem) + "_critical_outliers.csv"),
    }
    _atomic_text(paths["html"], html_text)
    summary.to_csv(paths["summary_csv"], index=False)
    counts.to_csv(paths["per_date_csv"], index=False)
    relationships.to_csv(paths["relationships_csv"], index=False)
    deciles.to_csv(paths["deciles_csv"], index=False)
    observations.to_csv(paths["observations_csv"], index=False)
    outliers.to_csv(paths["critical_outliers_csv"], index=False)
    payload = {
        "schema": "aqh.cn_us_market_cap_distribution.v1",
        "generated_at": datetime.now().astimezone().isoformat(),
        "training_status": (
            "PAUSED_DATA_INTEGRITY_FAIL"
            if len(outliers)
            else "PAUSED_PENDING_USER_REVIEW"
        ),
        "data_integrity_gate": {
            "status": "FAIL" if len(outliers) else "PASS",
            "critical_outlier_rows": int(len(outliers)),
            "thresholds": {"abs_fwd1": 10.0, "abs_fwd_long": 100.0},
        },
        "seed": SEED,
        "sample_dates": [str(x.date()) for x in sample_dates],
        "matrix_inputs": [
            US_PRICE,
            US_CAP,
            US_COMMON,
            US_CIK,
            US_LISTED,
            US_DELISTED,
            CN_CLOSE,
            CN_ADJ,
            CN_CAP,
            CN_MEMBER,
        ],
        "weighting": {
            "equal": "1/n",
            "log_relative": "log1p(cap/cross_section_median), normalized",
            "cap_softmax": "softmax(log(cap), temperature=1) == cap/sum(cap)",
        },
        "identity_status": "US current snapshot NON_PIT; issuer view current CIK NON_PIT",
        "integrity_audit": None if audit_path is None else str(audit_path.resolve()),
        "integrity_summary": audit_summary,
        "comparison": comparison.to_dict(orient="records"),
        "critical_outliers": outliers.assign(
            date=outliers["date"].astype(str),
            current_listed_date=outliers["current_listed_date"].astype(str),
            current_delisted_date=outliers["current_delisted_date"].astype(str),
        ).to_dict(orient="records"),
        "artifacts": {key: str(value.resolve()) for key, value in paths.items()},
    }
    _atomic_text(
        paths["json"], json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    )
    _log(f"HTML={paths['html']}")
    return payload


def selftest() -> None:
    cap = np.array([10.0, 20.0, 70.0])
    assert np.allclose(
        scheme_weights(cap, "cap_softmax"), cap / cap.sum(), atol=1e-14
    )
    assert np.allclose(
        scheme_weights(cap, "log_relative"),
        scheme_weights(cap * 1.0e8, "log_relative"),
        atol=1e-14,
    )
    assert weighted_quantile(
        np.array([1.0, 2.0, 3.0]), np.ones(3) / 3, 0.5
    ) == 1.5
    dates = pd.date_range("2009-01-01", "2020-12-31", freq="B")
    selected = select_shared_dates(dates, dates, seed=SEED)
    assert len(selected) == 10 and tuple(selected.year) == YEARS
    print("selftest PASS")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        selftest()
    else:
        run(args.output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
