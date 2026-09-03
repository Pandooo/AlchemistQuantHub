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

import pandas as pd


ROOT = next(p for p in Path(__file__).resolve().parents if (p / "AGENTS.md").exists())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-10-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-10-31.json"
OUT_DIR = Path(__file__).resolve().parent
ASOF = pd.Timestamp("2024-10-30")


def win(summary, metric, window):
    try:
        return summary["analysis"]["ic_series"]["windows"][str(window)][metric]
    except Exception:
        return None


def draw(summary, metric, window):
    try:
        return summary["analysis"]["drawdown"]["windows"][str(window)][metric]
    except Exception:
        return None


def num(x, default=0.0):
    try:
        if x is None:
            return default
        return float(x)
    except Exception:
        return default


def read_last_cross_section(path, asof):
    df = pd.read_parquet(path)
    idx = df.index
    if isinstance(idx, pd.MultiIndex):
        ann = pd.to_datetime(idx.get_level_values(0))
        eligible = df[ann <= asof]
        dates = pd.to_datetime(eligible.index.get_level_values(0))
        last_date = dates.max()
        return eligible[dates == last_date].iloc[-1].dropna(), str(last_date.date())
    dates = pd.to_datetime(idx)
    eligible = df.loc[dates <= asof]
    eligible_dates = pd.to_datetime(eligible.index)
    last_date = eligible_dates.max()
    return eligible.loc[last_date].dropna(), str(last_date.date())


def main():
    fp = json.loads(FEATURE_PACK.read_text())
    rm = json.loads(RESOURCE_MANIFEST.read_text())

    rows = []
    for code, s in fp["factor_summaries"].items():
        exposure = s.get("style_exposure") or {}
        ic20 = win(s, "mean", 20)
        ic60 = win(s, "mean", 60)
        ic120 = win(s, "mean", 120)
        ir20 = win(s, "ir", 20)
        ir60 = win(s, "ir", 60)
        dd20 = draw(s, "group_top_relative_drawdown", 20)
        dd60 = draw(s, "group_top_relative_drawdown", 60)
        dd120 = draw(s, "group_top_relative_drawdown", 120)
        size_exp = exposure.get("size")
        liq_penalty = 1.0 if s.get("category") == "liquidity" else 0.0
        recent_ic = num(ic20) + 0.75 * num(ic60) + 0.35 * num(ic120)
        size_score = max(0.0, -num(size_exp))
        stability = 0.0
        if ic20 is not None and ic60 is not None and ic120 is not None:
            stability = sum(1 for x in [ic20, ic60, ic120] if x > 0) / 3.0
        drawdown_penalty = max(0.0, abs(num(dd20)) - 0.10) + 0.5 * max(0.0, abs(num(dd60)) - 0.12)
        composite = 2.5 * recent_ic + 1.2 * size_score + 0.45 * stability - 0.8 * drawdown_penalty - 0.15 * liq_penalty
        rows.append(
            {
                "factor": code,
                "category": s.get("category"),
                "display_name": s.get("display_name"),
                "status": s.get("status"),
                "score_path": s.get("score_path"),
                "source_path": s.get("source_path"),
                "coverage_20": (s.get("windows", {}).get("20", {}) or {}).get("coverage"),
                "latest_non_null": s.get("latest_non_null"),
                "size_exposure": size_exp,
                "beta_exposure": exposure.get("beta"),
                "growth_exposure": exposure.get("growth"),
                "earnings_yield_exposure": exposure.get("earnings_yield"),
                "value_btop_exposure": exposure.get("value_btop"),
                "ic20_mean": ic20,
                "ic60_mean": ic60,
                "ic120_mean": ic120,
                "ir20": ir20,
                "ir60": ir60,
                "dd20_top_rel": dd20,
                "dd60_top_rel": dd60,
                "dd120_top_rel": dd120,
                "composite_smallcap": composite,
            }
        )
    table = pd.DataFrame(rows)
    table.sort_values("composite_smallcap", ascending=False).to_csv(OUT_DIR / "small_cap_factor_ranking.csv", index=False)
    table.sort_values("size_exposure").head(35).to_csv(OUT_DIR / "most_negative_size_exposure.csv", index=False)

    resource_by_name = {r["name"]: r for r in rm["resources"] if r.get("source_type") == "matrix"}
    cross = {}
    matrix_specs = {
        "size": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_size.parquet",
        "turnover": ".data/matrix/ricequant_cn_eq_stock_turnover_1d_month.parquet",
        "universe": ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet",
    }
    try:
        size, size_date = read_last_cross_section(ROOT / matrix_specs["size"], ASOF)
        turnover, turnover_date = read_last_cross_section(ROOT / matrix_specs["turnover"], ASOF)
        universe, universe_date = read_last_cross_section(ROOT / matrix_specs["universe"], ASOF)
        members = universe[universe > 0].index.astype(str)
        common = sorted(set(members) & set(size.index.astype(str)) & set(turnover.index.astype(str)))
        size = size.reindex(common).astype(float)
        turnover = turnover.reindex(common).astype(float)
        small_q = size.quantile(0.2)
        large_q = size.quantile(0.8)
        small_mask = size <= small_q
        large_mask = size >= large_q
        cross = {
            "size_date": size_date,
            "turnover_date": turnover_date,
            "universe_date": universe_date,
            "member_count_common": int(len(common)),
            "size_quantiles": {str(k): float(v) for k, v in size.quantile([0.1, 0.2, 0.5, 0.8, 0.9]).items()},
            "turnover_median_all": float(turnover.median()),
            "turnover_median_smallest_20pct_by_cne5_size": float(turnover.loc[small_mask].median()),
            "turnover_median_largest_20pct_by_cne5_size": float(turnover.loc[large_mask].median()),
            "turnover_mean_smallest_20pct_by_cne5_size": float(turnover.loc[small_mask].mean()),
            "turnover_mean_largest_20pct_by_cne5_size": float(turnover.loc[large_mask].mean()),
        }
    except Exception as exc:
        cross = {"error": repr(exc)}

    style = fp["style_state"]["styles"]["small_cap"]["inputs"]["size"]
    market = fp["market_state"]
    top_small = table[(table["size_exposure"] < -0.15) & (table["ic20_mean"] > 0) & (table["ic60_mean"] > 0)]
    top_small = top_small.sort_values("composite_smallcap", ascending=False).head(20)
    top_all = table.sort_values("composite_smallcap", ascending=False).head(20)
    rejected_negative_ic = table[(table["size_exposure"] < -0.15) & (table["ic20_mean"] < 0) & (table["ic60_mean"] < 0)]
    rejected_negative_ic = rejected_negative_ic.sort_values("size_exposure").head(20)
    summary = {
        "asof_date": fp["asof_date"],
        "factor_count": len(fp["factor_summaries"]),
        "style_small_cap_size_state": style,
        "market_turnover_state": market["turnover"],
        "market_return_state": market["returns"],
        "fed_model": market["fed_model"],
        "index_valuation": market["index_indicators"],
        "industry_state": market["industry"],
        "cross_section_checks": cross,
        "top_smallcap_candidates": top_small.to_dict("records"),
        "top_composite_candidates": top_all.to_dict("records"),
        "smallcap_negative_ic_rejections": rejected_negative_ic.to_dict("records"),
        "candidate_pool_counts": {
            "negative_size_exposure_lt_-0_15": int((table["size_exposure"] < -0.15).sum()),
            "negative_size_and_positive_20_60_ic": int(((table["size_exposure"] < -0.15) & (table["ic20_mean"] > 0) & (table["ic60_mean"] > 0)).sum()),
            "liquidity_category": int((table["category"] == "liquidity").sum()),
        },
    }
    (OUT_DIR / "small_cap_research_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
