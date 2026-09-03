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


ROOT = Path(__file__).resolve().parents[12]
ASOF = pd.Timestamp("2024-03-28")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-03-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-03-29.json"
OUT = Path(__file__).resolve().parent / "large_cap_research_tables.json"


def norm_symbol(symbol: str) -> str:
    s = str(symbol)
    if s.endswith(".XSHE"):
        return s[:6] + ".SZ"
    if s.endswith(".XSHG"):
        return s[:6] + ".SH"
    if s.endswith(".BJSE"):
        return s[:6] + ".BJ"
    return s


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.columns = [norm_symbol(c) for c in out.columns]
    return out.groupby(level=0, axis=1).last()


def row_asof(df: pd.DataFrame, asof: pd.Timestamp = ASOF) -> pd.Series:
    if isinstance(df.index, pd.MultiIndex):
        ann = pd.to_datetime(df.index.get_level_values("ann_date"))
        biz = pd.to_datetime(df.index.get_level_values("biz_date"))
        tmp = df.loc[(ann <= asof) & (biz <= asof)]
        if tmp.empty:
            return pd.Series(dtype=float)
        if "biz_date" in tmp.index.names:
            tmp = tmp.droplevel("ann_date")
        return tmp.sort_index().iloc[-1]
    idx = pd.to_datetime(df.index)
    tmp = df.loc[idx <= asof]
    if tmp.empty:
        return pd.Series(dtype=float)
    return tmp.sort_index().iloc[-1]


def rows_to_asof(df: pd.DataFrame, lookback: int, asof: pd.Timestamp = ASOF) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex):
        ann = pd.to_datetime(df.index.get_level_values("ann_date"))
        biz = pd.to_datetime(df.index.get_level_values("biz_date"))
        tmp = df.loc[(ann <= asof) & (biz <= asof)]
        if "biz_date" in tmp.index.names:
            tmp = tmp.droplevel("ann_date")
        tmp = tmp.groupby(level=0).last()
    else:
        idx = pd.to_datetime(df.index)
        tmp = df.loc[idx <= asof]
    return tmp.sort_index().tail(lookback)


def pearson(a: pd.Series, b: pd.Series) -> float:
    both = pd.concat([a, b], axis=1).dropna()
    if len(both) < 30:
        return np.nan
    if both.iloc[:, 0].nunique() <= 1 or both.iloc[:, 1].nunique() <= 1:
        return np.nan
    return float(both.iloc[:, 0].corr(both.iloc[:, 1]))


def rank_records(df: pd.DataFrame, cols, n=20):
    return (
        df.loc[:, cols]
        .replace([np.inf, -np.inf], np.nan)
        .round(6)
        .head(n)
        .where(pd.notnull(df.loc[:, cols].head(n)), None)
        .to_dict(orient="records")
    )


with FEATURE_PACK.open("r", encoding="utf-8") as f:
    fp = json.load(f)
with RESOURCE_MANIFEST.open("r", encoding="utf-8") as f:
    manifest = json.load(f)

resources = {r["name"]: r for r in manifest["resources"]}
factor_paths = {
    r["name"]: ROOT / r["path"]
    for r in manifest["resources"]
    if r.get("source_type") == "factor_cache" and r.get("path")
}

rows = []
for code, s in fp["factor_summaries"].items():
    a = s.get("analysis", {})
    ic = a.get("ic_series", {}).get("windows", {})
    dd = a.get("drawdown", {}).get("windows", {})
    se = s.get("style_exposure", {})
    rows.append(
        {
            "factor": code,
            "category": s.get("category"),
            "display_name": s.get("display_name"),
            "last_observed_date": s.get("last_observed_date"),
            "n_symbols": s.get("n_symbols"),
            "latest_non_null": s.get("latest_non_null"),
            "latest_std": s.get("latest_std"),
            "size_exp": se.get("size"),
            "beta_exp": se.get("beta"),
            "growth_exp": se.get("growth"),
            "value_btop_exp": se.get("value_btop"),
            "ey_exp": se.get("earnings_yield"),
            "ic20_mean": ic.get("20", {}).get("mean"),
            "ic20_ir": ic.get("20", {}).get("ir"),
            "ic60_mean": ic.get("60", {}).get("mean"),
            "ic60_ir": ic.get("60", {}).get("ir"),
            "ic120_mean": ic.get("120", {}).get("mean"),
            "ic120_ir": ic.get("120", {}).get("ir"),
            "ic_latest": a.get("ic_series", {}).get("latest"),
            "top_dd20": dd.get("20", {}).get("group_top_relative_drawdown"),
            "top_dd60": dd.get("60", {}).get("group_top_relative_drawdown"),
            "top_dd120": dd.get("120", {}).get("group_top_relative_drawdown"),
            "ls_dd60": dd.get("60", {}).get("long_short_drawdown"),
            "coverage20": s.get("windows", {}).get("20", {}).get("coverage"),
            "coverage60": s.get("windows", {}).get("60", {}).get("coverage"),
        }
    )

factors = pd.DataFrame(rows)
factors["observed_ok"] = factors["last_observed_date"].eq("2024-03-28")
factors["largecap_quality_score"] = (
    factors["size_exp"].fillna(-9)
    + 0.55 * factors["ic60_mean"].fillna(-1)
    + 0.35 * factors["ic120_mean"].fillna(-1)
    - 0.15 * factors["beta_exp"].fillna(0).clip(lower=0)
    + 0.15 * factors["ey_exp"].fillna(0)
)
base = factors.query("observed_ok and latest_non_null >= 760 and latest_std > 0")
positive_large = base.query("size_exp > 0 and ic60_mean > 0 and ic120_mean > 0")

top_size = base.sort_values("size_exp", ascending=False)
top_large_quality = positive_large.sort_values("largecap_quality_score", ascending=False)
top_liquidity_size = top_size.query("category in ['liquidity', 'size']")
top_non_liq_size = top_size.query("category not in ['liquidity', 'size']")

size = normalize_columns(pd.read_parquet(ROOT / ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_size.parquet"))
member = normalize_columns(pd.read_parquet(ROOT / ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet"))
close = normalize_columns(pd.read_parquet(ROOT / ".data/matrix/ricequant_cn_eq_stock_quote_1d_close.parquet"))
turnover = normalize_columns(pd.read_parquet(ROOT / ".data/matrix/ricequant_cn_eq_stock_turnover_1d_month.parquet"))
weight = normalize_columns(pd.read_parquet(ROOT / ".data/matrix/gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight.parquet"))
industry = normalize_columns(pd.read_parquet(ROOT / ".data/matrix/gild_cn_eq_stock_industry_zx1_firstindustrycode.parquet"))

size_row = row_asof(size)
member_row = row_asof(member).fillna(0)
close_to = rows_to_asof(close, 130)
turnover_row = row_asof(turnover)
weight_row = row_asof(weight)
industry_row = row_asof(industry)

universe = member_row[member_row > 0.5].index
universe = [c for c in universe if c in size_row.index and c in close_to.columns]
size_u = size_row.reindex(universe).dropna()
quintile = pd.qcut(size_u.rank(method="first"), 5, labels=["Q1_small", "Q2", "Q3", "Q4", "Q5_large"])

size_quintile_returns = {}
for window in [20, 60, 120]:
    if len(close_to) > window:
        ret = close_to.iloc[-1].reindex(size_u.index) / close_to.iloc[-1 - window].reindex(size_u.index) - 1
        panel = pd.DataFrame({"ret": ret, "q": quintile}).dropna()
        q = panel.groupby("q", observed=True)["ret"].agg(["count", "mean", "median"])
        size_quintile_returns[str(window)] = q.round(6).to_dict(orient="index")

q_panel = pd.DataFrame({"size": size_u, "q": quintile})
turn_panel = pd.DataFrame({"turnover_month": turnover_row.reindex(size_u.index), "q": quintile}).dropna()
weight_panel = pd.DataFrame({"weight": weight_row.reindex(size_u.index), "q": quintile}).dropna()
industry_panel = pd.DataFrame({"industry": industry_row.reindex(size_u.index), "q": quintile}).dropna()

large_ind_counts = (
    industry_panel[industry_panel["q"].eq("Q5_large")]
    .groupby("industry")
    .size()
    .sort_values(ascending=False)
    .head(10)
)

size_state = {
    "asof_universe_count": int(len(size_u)),
    "cne5_size_equal_weight_mean": float(size_u.mean()),
    "cne5_size_median": float(size_u.median()),
    "top_minus_bottom_size": float(size_u[quintile.eq("Q5_large")].mean() - size_u[quintile.eq("Q1_small")].mean()),
    "turnover_month_median_by_size_quintile": turn_panel.groupby("q", observed=True)["turnover_month"].median().round(6).to_dict(),
    "index_weight_share_by_size_quintile": (weight_panel.groupby("q", observed=True)["weight"].sum() / weight_panel["weight"].sum()).round(6).to_dict(),
    "index_weight_sum": float(weight_panel["weight"].sum()),
    "size_weight_corr": pearson(size_row.reindex(weight_panel.index), weight_panel["weight"]),
    "large_quintile_top_industry_counts": {str(k): int(v) for k, v in large_ind_counts.items()},
}

candidate_probe_codes = list(top_large_quality["factor"].head(30))
factor_exposure_stability = []
size_120 = rows_to_asof(size, 120)
member_120 = rows_to_asof(member, 120)
common_dates = size_120.index.intersection(member_120.index)
size_120 = size_120.loc[common_dates]
member_120 = member_120.loc[common_dates]

for code in candidate_probe_codes:
    path = factor_paths.get(code)
    if not path or not path.exists():
        continue
    score = normalize_columns(pd.read_parquet(path))
    score_120 = rows_to_asof(score, 120)
    dates = score_120.index.intersection(size_120.index)
    daily_corr = []
    for dt in dates:
        m = member_120.loc[dt].fillna(0)
        cols = m[m > 0.5].index
        common = [c for c in cols if c in score_120.columns and c in size_120.columns]
        if len(common) < 300:
            continue
        c = pearson(score_120.loc[dt, common], size_120.loc[dt, common])
        if not np.isnan(c):
            daily_corr.append((dt, c))
    vals = pd.Series([v for _, v in daily_corr])
    factor_exposure_stability.append(
        {
            "factor": code,
            "days": int(vals.count()),
            "size_corr_last": float(vals.iloc[-1]) if len(vals) else None,
            "size_corr_mean20": float(vals.tail(20).mean()) if len(vals) else None,
            "size_corr_mean60": float(vals.tail(60).mean()) if len(vals) else None,
            "size_corr_mean120": float(vals.tail(120).mean()) if len(vals) else None,
            "size_corr_std120": float(vals.tail(120).std()) if len(vals) > 1 else None,
        }
    )

stab = pd.DataFrame(factor_exposure_stability)
if not stab.empty:
    factors = factors.merge(stab, on="factor", how="left")
    top_large_quality = top_large_quality.merge(stab, on="factor", how="left")

out = {
    "feature_pack_path": str(FEATURE_PACK.relative_to(ROOT)),
    "resource_manifest_path": str(RESOURCE_MANIFEST.relative_to(ROOT)),
    "market_state": fp["market_state"],
    "large_cap_style_state": fp["style_state"]["styles"]["large_cap"],
    "size_quintile_state": size_state,
    "size_quintile_returns": size_quintile_returns,
    "top_size_exposure_factors": rank_records(
        top_size,
        ["factor", "category", "display_name", "size_exp", "beta_exp", "ey_exp", "ic20_mean", "ic60_mean", "ic120_mean", "top_dd60"],
        25,
    ),
    "top_largecap_quality_score": rank_records(
        top_large_quality,
        [
            "factor",
            "category",
            "display_name",
            "largecap_quality_score",
            "size_exp",
            "beta_exp",
            "growth_exp",
            "ey_exp",
            "ic20_mean",
            "ic60_mean",
            "ic120_mean",
            "top_dd60",
            "size_corr_last",
            "size_corr_mean20",
            "size_corr_mean60",
            "size_corr_mean120",
        ],
        30,
    ),
    "top_liquidity_or_pure_size": rank_records(
        top_liquidity_size,
        ["factor", "category", "display_name", "size_exp", "beta_exp", "ic20_mean", "ic60_mean", "ic120_mean", "top_dd60"],
        20,
    ),
    "top_non_liquidity_size": rank_records(
        top_non_liq_size,
        ["factor", "category", "display_name", "size_exp", "beta_exp", "ey_exp", "ic20_mean", "ic60_mean", "ic120_mean", "top_dd60"],
        20,
    ),
    "all_factor_table_path": "large_cap_factor_table.csv",
}

factors.sort_values(["size_exp", "ic60_mean"], ascending=False).to_csv(
    Path(__file__).resolve().parent / "large_cap_factor_table.csv", index=False
)
OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"wrote": str(OUT), "n_factors": len(factors), "n_positive_large": int(len(positive_large))}, ensure_ascii=False))
