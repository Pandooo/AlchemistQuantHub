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
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.data.adapter import MatrixAdapter


def find_project_root(path: Path) -> Path:
    for parent in [path.resolve().parent, *path.resolve().parents]:
        if (parent / "strategy/README.md").exists() and (parent / "quant_core/README.md").exists():
            return parent
    raise RuntimeError("Cannot locate AQH project root")


ROOT = find_project_root(Path(__file__))
ASOF = pd.Timestamp("2024-02-28")
START = "2023-01-03"
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-02-29.json"
OUT_DIR = Path(__file__).resolve().parent

M_MEMBER = "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member"
M_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
M_SIZE = "mkt_cn_eq_stock_barra_cne5_1d_size"
M_TURNOVER = "ricequant_cn_eq_stock_turnover_1d_month"
M_WEIGHT = "gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight"
M_INDUSTRY = "gild_cn_eq_stock_industry_zx1_firstindustrycode"

CANDIDATE_SCORE_CHECKS = [
    "QFII_MKTCAP",
    "RECON_EPTTM_ZSCORE",
    "RECON_PB_ROE",
    "NP_Q",
    "NP_TTM",
    "RECON_DIV_YIELD_TTM",
    "MOMENTUM_12M",
    "LONG_MOMENTUM",
    "STD_1M",
    "ATR_1M",
    "MKT_CAP",
    "ABCM_V3_SHORT",
]


def to_float(x):
    if x is None:
        return np.nan
    try:
        return float(x)
    except (TypeError, ValueError):
        return np.nan


def window_stats(series: pd.Series, windows=(20, 60, 120, 252)) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    clean = pd.to_numeric(series, errors="coerce").dropna()
    for n in windows:
        s = clean.tail(n)
        if s.empty:
            out[str(n)] = {"rows": 0}
            continue
        nav = (1.0 + s).cumprod()
        dd = nav / nav.cummax() - 1.0
        out[str(n)] = {
            "rows": int(len(s)),
            "cum_return": float(nav.iloc[-1] - 1.0),
            "ann_vol": float(s.std(ddof=0) * np.sqrt(252)),
            "mean_daily": float(s.mean()),
            "max_drawdown": float(dd.min()),
            "positive_ratio": float((s > 0).mean()),
        }
    return out


def hhi(values: pd.Series) -> float:
    counts = values.dropna().astype(str).value_counts(normalize=True)
    if counts.empty:
        return float("nan")
    return float((counts * counts).sum())


def eta_squared(values: pd.Series, groups: pd.Series) -> float:
    df = pd.concat([values.rename("x"), groups.rename("g")], axis=1).dropna()
    if len(df) < 10 or df["g"].nunique() < 2:
        return float("nan")
    overall = df["x"].mean()
    ss_between = df.groupby("g")["x"].apply(lambda s: len(s) * (s.mean() - overall) ** 2).sum()
    ss_total = ((df["x"] - overall) ** 2).sum()
    return float(ss_between / ss_total) if ss_total > 0 else float("nan")


def latest_score(path: Path, asof: pd.Timestamp, universe: list[str]) -> pd.Series:
    df = pd.read_parquet(path)
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")
    df = df.sort_index()
    df = df.loc[df.index <= asof]
    if df.empty:
        return pd.Series(dtype=float)
    row = pd.to_numeric(df.iloc[-1].reindex(universe), errors="coerce")
    row.name = str(df.index[-1].date())
    return row


def main() -> None:
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    summaries = feature["factor_summaries"]

    adapter = MatrixAdapter(matrix_root=ROOT / ".data/matrix", code_style="ricequant", auto_update=False)
    member_asof = adapter.state_at(M_MEMBER, ASOF)
    universe = member_asof[member_asof.fillna(0) > 0].index.astype(str).tolist()

    close = adapter.load_panel(M_CLOSE, start=START, end=str(ASOF.date()), universe=universe)
    calendar = close.index
    member = adapter.load_panel(M_MEMBER, start=START, end=str(ASOF.date()), universe=universe).reindex(calendar)
    size = adapter.load_panel(M_SIZE, start=START, end=str(ASOF.date()), universe=universe).reindex(calendar)
    turnover = adapter.load_panel(M_TURNOVER, start=START, end=str(ASOF.date()), universe=universe).reindex(calendar)
    weight_asof = adapter.state_at(M_WEIGHT, ASOF, universe=universe)
    industry_asof = adapter.state_at(M_INDUSTRY, ASOF, universe=universe)

    returns = close.pct_change(fill_method=None)
    size_prev = size.shift(1)
    member_prev = member.shift(1)
    rows = []
    for dt in returns.index:
        r = returns.loc[dt]
        s = size_prev.loc[dt]
        m = member_prev.loc[dt].fillna(0) > 0
        valid = r.notna() & s.notna() & m
        n = int(valid.sum())
        if n < 50:
            continue
        q = max(1, int(n * 0.2))
        top = s[valid].nlargest(q).index
        bottom = s[valid].nsmallest(q).index
        rows.append(
            {
                "date": dt,
                "n": n,
                "top_return": float(r.reindex(top).mean()),
                "bottom_return": float(r.reindex(bottom).mean()),
                "large_minus_small": float(r.reindex(top).mean() - r.reindex(bottom).mean()),
            }
        )
    style_ret = pd.DataFrame(rows).set_index("date").sort_index()

    latest_size = size.loc[:ASOF].iloc[-1]
    active = member.loc[:ASOF].iloc[-1].fillna(0) > 0
    valid_latest = active & latest_size.notna()
    q_latest = int(valid_latest.sum() * 0.2)
    large_names = latest_size[valid_latest].nlargest(q_latest).index
    small_names = latest_size[valid_latest].nsmallest(q_latest).index
    latest_turnover = turnover.loc[:ASOF].iloc[-1]
    weight_numeric = pd.to_numeric(weight_asof, errors="coerce").fillna(0.0)
    if weight_numeric.sum() > 1.5:
        weight_share = weight_numeric / 100.0
    else:
        weight_share = weight_numeric

    style_snapshot = {
        "asof": str(ASOF.date()),
        "universe_count": int(len(universe)),
        "size_latest": {
            "count": int(latest_size[valid_latest].count()),
            "mean": float(latest_size[valid_latest].mean()),
            "median": float(latest_size[valid_latest].median()),
            "top_quintile_mean": float(latest_size.reindex(large_names).mean()),
            "bottom_quintile_mean": float(latest_size.reindex(small_names).mean()),
        },
        "large_minus_small_return_windows": window_stats(style_ret["large_minus_small"]),
        "large_top_abs_return_windows": window_stats(style_ret["top_return"]),
        "small_bottom_abs_return_windows": window_stats(style_ret["bottom_return"]),
        "turnover_month_asof": {
            "universe_median": float(latest_turnover[valid_latest].median()),
            "large_quintile_median": float(latest_turnover.reindex(large_names).median()),
            "small_quintile_median": float(latest_turnover.reindex(small_names).median()),
            "large_vs_small_median_diff": float(
                latest_turnover.reindex(large_names).median() - latest_turnover.reindex(small_names).median()
            ),
        },
        "index_weight_concentration": {
            "weight_sum": float(weight_share.sum()),
            "top20_weight_share": float(weight_share.sort_values(ascending=False).head(20).sum()),
            "large_quintile_weight_share": float(weight_share.reindex(large_names).sum()),
            "small_quintile_weight_share": float(weight_share.reindex(small_names).sum()),
            "effective_names": float(1.0 / (weight_share[weight_share > 0] ** 2).sum()),
            "corr_weight_with_size": float(weight_share.corr(latest_size)),
        },
        "industry_concentration": {
            "large_quintile_hhi": hhi(industry_asof.reindex(large_names)),
            "small_quintile_hhi": hhi(industry_asof.reindex(small_names)),
            "large_top_industries": industry_asof.reindex(large_names).dropna().astype(str).value_counts().head(8).to_dict(),
            "small_top_industries": industry_asof.reindex(small_names).dropna().astype(str).value_counts().head(8).to_dict(),
        },
    }

    factor_rows = []
    for code, item in summaries.items():
        analysis = item.get("analysis", {})
        ic = analysis.get("ic_series", {}).get("windows", {})
        dd = analysis.get("drawdown", {}).get("windows", {})
        exp = item.get("style_exposure", {}) or {}
        factor_rows.append(
            {
                "factor": code,
                "display_name": item.get("display_name"),
                "category": item.get("category"),
                "source_path": item.get("source_path"),
                "score_path": item.get("score_path"),
                "latest_non_null": item.get("latest_non_null"),
                "size_exposure": to_float(exp.get("size")),
                "beta_exposure": to_float(exp.get("beta")),
                "earnings_yield_exposure": to_float(exp.get("earnings_yield")),
                "btop_exposure": to_float(exp.get("value_btop")),
                "growth_exposure": to_float(exp.get("growth")),
                "ic20_mean": to_float(ic.get("20", {}).get("mean")),
                "ic60_mean": to_float(ic.get("60", {}).get("mean")),
                "ic120_mean": to_float(ic.get("120", {}).get("mean")),
                "ic20_ir": to_float(ic.get("20", {}).get("ir")),
                "ic60_ir": to_float(ic.get("60", {}).get("ir")),
                "ic120_ir": to_float(ic.get("120", {}).get("ir")),
                "ic_latest": to_float(analysis.get("ic_series", {}).get("latest")),
                "drawdown_top_120": to_float(dd.get("120", {}).get("group_top_relative_drawdown")),
                "coverage20": to_float(item.get("windows", {}).get("20", {}).get("coverage")),
                "coverage120": to_float(item.get("windows", {}).get("120", {}).get("coverage")),
            }
        )
    factors = pd.DataFrame(factor_rows)
    factors["positive_ic_windows"] = (
        (factors[["ic20_mean", "ic60_mean", "ic120_mean"]] > 0).sum(axis=1)
    )
    factors["large_cap_relevance_score"] = (
        factors["size_exposure"].fillna(0)
        + 0.7 * factors["ic60_mean"].fillna(0)
        + 0.4 * factors["ic120_mean"].fillna(0)
        + 0.2 * factors["ic20_mean"].fillna(0)
        - 0.15 * factors["drawdown_top_120"].fillna(0).abs()
    )

    screen = factors.sort_values("large_cap_relevance_score", ascending=False).head(40)
    high_size_stable = factors[
        (factors["size_exposure"] >= 0.25)
        & (factors["ic60_mean"] > 0)
        & (factors["ic120_mean"] > 0)
        & (factors["latest_non_null"] >= 720)
    ].sort_values(["positive_ic_windows", "size_exposure", "ic60_mean"], ascending=False)

    score_checks = []
    for code in CANDIDATE_SCORE_CHECKS:
        item = summaries[code]
        score_path = ROOT / item["score_path"]
        score = latest_score(score_path, ASOF, universe)
        aligned = pd.concat(
            [
                score.rename("score"),
                latest_size.rename("size"),
                weight_share.rename("index_weight"),
                industry_asof.rename("industry"),
            ],
            axis=1,
        )
        score_checks.append(
            {
                "factor": code,
                "latest_score_date": score.name,
                "coverage": float(score.notna().mean()),
                "corr_score_size": float(aligned["score"].corr(aligned["size"])),
                "corr_score_index_weight": float(aligned["score"].corr(aligned["index_weight"])),
                "industry_eta_squared": eta_squared(aligned["score"], aligned["industry"]),
                "top_score_industry_hhi": hhi(aligned.nlargest(max(1, int(len(aligned) * 0.2)), "score")["industry"]),
                "bottom_score_industry_hhi": hhi(aligned.nsmallest(max(1, int(len(aligned) * 0.2)), "score")["industry"]),
            }
        )

    outputs = {
        "style_snapshot": style_snapshot,
        "market_state_extract": {
            "fed_model": feature["market_state"]["fed_model"],
            "benchmark_returns": feature["market_state"]["returns"]["benchmark"],
            "turnover": feature["market_state"]["turnover"],
            "index_indicators": feature["market_state"]["index_indicators"],
            "feature_large_cap_state": feature["style_state"]["styles"]["large_cap"],
        },
        "top_large_cap_factor_screen": screen.to_dict(orient="records"),
        "high_size_stable_factor_screen": high_size_stable.head(40).to_dict(orient="records"),
        "candidate_score_checks": score_checks,
    }

    (OUT_DIR / "large_cap_metrics.json").write_text(json.dumps(outputs, ensure_ascii=False, indent=2), encoding="utf-8")
    screen.to_csv(OUT_DIR / "large_cap_factor_screen_top40.csv", index=False)
    high_size_stable.head(80).to_csv(OUT_DIR / "large_cap_high_size_stable_factors.csv", index=False)


if __name__ == "__main__":
    main()
