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


ROOT = Path(__file__).resolve().parents[12]
ASOF = pd.Timestamp("2024-01-30")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-01-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-01-31.json"
OUT = Path(__file__).with_name("small_cap_research_summary.json")


def max_drawdown(nav: pd.Series) -> float:
    nav = nav.dropna()
    if nav.empty:
        return float("nan")
    peak = nav.cummax()
    return float((nav / peak - 1.0).min())


def cum_return(ret: pd.Series) -> float:
    ret = ret.dropna()
    if ret.empty:
        return float("nan")
    return float((1.0 + ret).prod() - 1.0)


def ann_vol(ret: pd.Series) -> float:
    ret = ret.dropna()
    if len(ret) < 2:
        return float("nan")
    return float(ret.std() * np.sqrt(252))


def load_pack() -> tuple[dict, dict]:
    return json.loads(FEATURE_PACK.read_text()), json.loads(RESOURCE_MANIFEST.read_text())


def factor_screen(pack: dict) -> dict:
    rows = []
    for code, s in pack["factor_summaries"].items():
        ic = s["analysis"]["ic_series"]["windows"]
        dd = s["analysis"]["drawdown"]["windows"]
        style = s["style_exposure"]
        rows.append(
            {
                "factor": code,
                "category": s["category"],
                "display_name": s["display_name"],
                "size_exposure": style.get("size"),
                "beta_exposure": style.get("beta"),
                "growth_exposure": style.get("growth"),
                "earnings_yield_exposure": style.get("earnings_yield"),
                "value_btop_exposure": style.get("value_btop"),
                "ic20_mean": ic["20"]["mean"],
                "ir20": ic["20"]["ir"],
                "ic60_mean": ic["60"]["mean"],
                "ir60": ic["60"]["ir"],
                "ic120_mean": ic["120"]["mean"],
                "ir120": ic["120"]["ir"],
                "latest_ic": s["analysis"]["ic_series"]["latest"],
                "top_relative_dd20": dd["20"]["group_top_relative_drawdown"],
                "long_short_dd20": dd["20"]["long_short_drawdown"],
                "coverage20": s["windows"]["20"]["coverage"],
                "score_path": s["score_path"],
                "source_path": s["source_path"],
            }
        )
    df = pd.DataFrame(rows)
    small = df[(df["size_exposure"] <= -0.15) & (df["coverage20"] >= 0.95)].copy()
    small["screen_score"] = (
        0.4 * small["ic20_mean"]
        + 0.4 * small["ic60_mean"]
        + 0.2 * small["ic120_mean"]
        + 0.03 * (-small["size_exposure"]).clip(0, 1)
        + 0.10 * small["top_relative_dd20"].clip(lower=-0.30, upper=0)
    )
    small = small.sort_values("screen_score", ascending=False)
    pure = df[df["factor"].isin(["SM_MKT_CAP", "MKT_CAP", "HOLDER_NUMBER"])]
    return {
        "negative_size_factor_count": int(len(small)),
        "top_negative_size_screen": small.head(15).replace({np.nan: None}).to_dict("records"),
        "pure_size_proxy_stats": pure.replace({np.nan: None}).to_dict("records"),
        "negative_size_bad_recent": small[(small["ic20_mean"] < 0) | (small["ic60_mean"] < 0)]
        .sort_values(["ic20_mean", "ic60_mean"])
        .head(15)
        .replace({np.nan: None})
        .to_dict("records"),
    }


def style_windows() -> dict:
    adapter = MatrixAdapter(ROOT / ".data/matrix", auto_update=False)
    start = "2023-01-01"
    end = ASOF.strftime("%Y-%m-%d")
    close = adapter.get_matrix(
        "ricequant_cn_eq_stock_quote_1d_close",
        start=start,
        end=end,
        warn_stale=False,
    )
    size = adapter.get_matrix(
        "mkt_cn_eq_stock_barra_cne5_1d_size",
        start=start,
        end=end,
        warn_stale=False,
    )
    member = adapter.get_matrix(
        "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
        start=start,
        end=end,
        warn_stale=False,
    )
    turnover = adapter.get_matrix(
        "ricequant_cn_eq_stock_turnover_1d_month",
        start=start,
        end=end,
        warn_stale=False,
    )

    common_cols = sorted(set(close.columns) & set(size.columns) & set(member.columns))
    close = close.loc[:ASOF, common_cols].sort_index()
    size = size.loc[:ASOF, common_cols].sort_index()
    member = member.loc[:ASOF, common_cols].sort_index()
    turnover = turnover.loc[:ASOF, sorted(set(turnover.columns) & set(common_cols))].sort_index()

    ret = close.pct_change(fill_method=None)
    small_ret = []
    large_ret = []
    ew_ret = []
    dates = []
    small_turn = []
    large_turn = []
    for i in range(1, len(ret.index)):
        d0 = ret.index[i - 1]
        d1 = ret.index[i]
        if d1 > ASOF:
            break
        m = member.loc[d0].fillna(0) > 0
        sz = size.loc[d0]
        r = ret.loc[d1]
        valid = m & sz.notna() & r.notna()
        if valid.sum() < 100:
            continue
        ranked = sz[valid].rank(method="first")
        n = int(valid.sum())
        small_names = ranked.nsmallest(max(1, n // 5)).index
        large_names = ranked.nlargest(max(1, n // 5)).index
        dates.append(d1)
        small_ret.append(float(r[small_names].mean()))
        large_ret.append(float(r[large_names].mean()))
        ew_ret.append(float(r[valid].mean()))
        if d0 in turnover.index:
            turn = turnover.loc[d0]
            small_turn.append(float(turn.reindex(small_names).median(skipna=True)))
            large_turn.append(float(turn.reindex(large_names).median(skipna=True)))
        else:
            small_turn.append(float("nan"))
            large_turn.append(float("nan"))

    style = pd.DataFrame(
        {
            "small_q_ret": small_ret,
            "large_q_ret": large_ret,
            "universe_ew_ret": ew_ret,
            "small_minus_large": np.array(small_ret) - np.array(large_ret),
            "small_turnover_median": small_turn,
            "large_turnover_median": large_turn,
        },
        index=pd.DatetimeIndex(dates),
    )
    out: dict[str, dict] = {}
    for w in [20, 60, 120, 252]:
        sub = style.tail(w)
        out[str(w)] = {
            "rows": int(len(sub)),
            "small_q_return": cum_return(sub["small_q_ret"]),
            "large_q_return": cum_return(sub["large_q_ret"]),
            "universe_ew_return": cum_return(sub["universe_ew_ret"]),
            "small_minus_large_return": cum_return(sub["small_minus_large"]),
            "small_minus_large_ann_vol": ann_vol(sub["small_minus_large"]),
            "small_minus_large_max_drawdown": max_drawdown((1 + sub["small_minus_large"]).cumprod()),
            "small_median_turnover_mean": float(sub["small_turnover_median"].mean(skipna=True)),
            "large_median_turnover_mean": float(sub["large_turnover_median"].mean(skipna=True)),
            "small_turnover_to_large": float(
                sub["small_turnover_median"].mean(skipna=True)
                / sub["large_turnover_median"].mean(skipna=True)
            ),
        }
    latest_date = style.index.max().strftime("%Y-%m-%d") if not style.empty else None
    return {"latest_date": latest_date, "windows": out}


def main() -> None:
    pack, manifest = load_pack()
    result = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "feature_pack_hash": pack["feature_pack_hash"],
        "resource_manifest_hash_actual": manifest.get("resource_manifest_hash"),
        "resource_count": len(manifest["resources"]),
        "market_state": pack["market_state"],
        "small_cap_style_state": pack["style_state"]["styles"]["small_cap"],
        "factor_screen": factor_screen(pack),
        "style_window_backcast": style_windows(),
        "notes": [
            "Style window backcast uses close matrix marked unadjusted; evidence is directional, not a backtest.",
            "Daily small-minus-large uses prior-day CNE5 size quintiles inside CSI800 and returns through asof_date only.",
        ],
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(OUT)


if __name__ == "__main__":
    main()
