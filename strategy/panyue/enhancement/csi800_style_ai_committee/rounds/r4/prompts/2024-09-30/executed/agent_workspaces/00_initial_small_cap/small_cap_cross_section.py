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

from quant_core.data.adapter import MatrixAdapter


ROOT = Path(__file__).resolve().parents[12]
ASOF = pd.Timestamp("2024-09-27")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-09-30.json"
OUT = Path(__file__).with_name("small_cap_cross_section.json")

CANDIDATES = [
    "AMOUNT_MONTHEND",
    "MIN_AMOUNT_5D",
    "AMOUNT_1M",
    "OVERNIGHT_CORR_COMBINED",
    "BP_MRQ_PCT_1Y",
    "REVERSE_6M_NONLIMIT",
    "SM_MKT_CAP",
]


def as_float(value):
    if pd.isna(value):
        return None
    return float(value)


def latest_row_before(df: pd.DataFrame, asof: pd.Timestamp) -> pd.Series:
    idx = pd.to_datetime(df.index)
    current = df.loc[idx <= asof]
    if current.empty:
        raise ValueError(f"no row <= {asof.date()}")
    return current.iloc[-1]


def main():
    feature_pack = json.loads(FEATURE_PACK.read_text())
    adapter = MatrixAdapter(auto_update=False)
    size_df = adapter.get_matrix("mkt_cn_eq_stock_barra_cne5_1d_size", end=str(ASOF.date()), warn_stale=False)
    turnover_df = adapter.get_matrix("ricequant_cn_eq_stock_turnover_1d_month", end=str(ASOF.date()), warn_stale=False)
    universe_df = adapter.get_matrix(
        "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
        end=str(ASOF.date()),
        warn_stale=False,
    )

    size = latest_row_before(size_df, ASOF)
    turnover = latest_row_before(turnover_df, ASOF)
    universe = latest_row_before(universe_df, ASOF).fillna(0).astype(float)
    members = universe.index[universe > 0]

    rows = []
    for code in CANDIDATES:
        summary = feature_pack["factor_summaries"][code]
        score_path = ROOT / summary["score_path"]
        score_df = pd.read_parquet(score_path)
        score = latest_row_before(score_df, ASOF).astype(float)
        aligned = pd.DataFrame(
            {
                "score": score,
                "size": size,
                "turnover": turnover,
            }
        ).loc[members]
        aligned = aligned.dropna(subset=["score", "size"])
        n = len(aligned)
        top_n = max(1, int(round(n * 0.1)))
        ranked = aligned.sort_values("score", ascending=False)
        top = ranked.head(top_n)
        bottom = ranked.tail(top_n)
        rows.append(
            {
                "factor": code,
                "n": n,
                "top_n": top_n,
                "score_date": str(pd.to_datetime(score_df.index[pd.to_datetime(score_df.index) <= ASOF][-1]).date()),
                "score_size_corr": as_float(aligned["score"].corr(aligned["size"])),
                "score_turnover_corr": as_float(aligned.dropna(subset=["turnover"])["score"].corr(
                    aligned.dropna(subset=["turnover"])["turnover"]
                )),
                "universe_size_median": as_float(aligned["size"].median()),
                "top_size_median": as_float(top["size"].median()),
                "bottom_size_median": as_float(bottom["size"].median()),
                "top_turnover_median": as_float(top["turnover"].median()),
                "universe_turnover_median": as_float(aligned["turnover"].median()),
                "bottom_turnover_median": as_float(bottom["turnover"].median()),
                "feature_pack_size_exposure": as_float(summary["style_exposure"]["size"]),
                "feature_pack_ic20_mean": as_float(summary["analysis"]["ic_series"]["windows"]["20"]["mean"]),
                "feature_pack_ic60_mean": as_float(summary["analysis"]["ic_series"]["windows"]["60"]["mean"]),
                "feature_pack_top_relative_dd20": as_float(
                    summary["analysis"]["drawdown"]["windows"]["20"]["group_top_relative_drawdown"]
                ),
            }
        )

    OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    print(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
