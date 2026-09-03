#!/usr/bin/env python3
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
WORKSPACE = Path(__file__).resolve().parent
ASOF_DATE = "2025-08-28"
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-08-29.json"

CODES = [
    "RECON_QUART_EP",
    "RECON_EPTTM_ZSCORE",
    "RECON_QUART_ROE",
    "RECON_QUART_NP_YOY",
    "HOLDER_NUMBER_QOQ",
    "MKT_CAP",
    "QFII_MKTCAP",
    "PB_MRQ",
    "RECON_CON_EP",
]


def latest_score(path: Path, asof: str) -> pd.Series:
    df = pd.read_parquet(path)
    if isinstance(df.index, pd.MultiIndex):
        df = df.reset_index(level=0, drop=True)
    idx = pd.DatetimeIndex(pd.to_datetime(df.index))
    df.index = idx
    df = df.loc[df.index <= pd.Timestamp(asof)].sort_index()
    if df.empty:
        return pd.Series(dtype=float)
    s = df.iloc[-1].astype(float)
    s.name = str(df.index[-1].date())
    return s


def style_snapshot(adapter: MatrixAdapter, name: str, universe_symbols: list[str]) -> pd.Series:
    return adapter.state_at(name, ASOF_DATE, universe=universe_symbols).astype(float)


def top_bucket_summary(score: pd.Series, style: dict[str, pd.Series], industry: pd.Series) -> dict:
    common = score.dropna().index
    if len(common) == 0:
        return {"n": 0}
    q = max(1, int(np.ceil(len(common) * 0.2)))
    top = score.loc[common].sort_values(ascending=False).head(q).index
    bottom = score.loc[common].sort_values(ascending=True).head(q).index
    out = {
        "n_score": int(len(common)),
        "top20_n": int(len(top)),
        "top20_minus_bottom20": {},
        "top20_mean": {},
        "universe_mean": {},
    }
    for key, series in style.items():
        aligned = series.reindex(common)
        out["universe_mean"][key] = None if aligned.dropna().empty else float(aligned.mean())
        out["top20_mean"][key] = None if aligned.reindex(top).dropna().empty else float(aligned.reindex(top).mean())
        top_mean = aligned.reindex(top).mean()
        bot_mean = aligned.reindex(bottom).mean()
        out["top20_minus_bottom20"][key] = None if pd.isna(top_mean) or pd.isna(bot_mean) else float(top_mean - bot_mean)
    top_ind = industry.reindex(top).dropna().astype(str)
    if top_ind.empty:
        out["top20_max_industry_share"] = None
        out["top20_top_industries"] = []
    else:
        vc = top_ind.value_counts(normalize=True).head(5)
        out["top20_max_industry_share"] = float(vc.iloc[0])
        out["top20_top_industries"] = [{"industry": k, "share": float(v)} for k, v in vc.items()]
    return out


def main():
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    adapter = MatrixAdapter(ROOT / ".data/matrix", auto_update=False)

    universe = adapter.state_at(
        "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
        ASOF_DATE,
    )
    universe_symbols = universe[universe == 1].index.astype(str).tolist()

    style = {
        "size": style_snapshot(adapter, "mkt_cn_eq_stock_barra_cne5_1d_size", universe_symbols),
        "beta": style_snapshot(adapter, "mkt_cn_eq_stock_barra_cne5_1d_beta", universe_symbols),
        "value_btop": style_snapshot(adapter, "mkt_cn_eq_stock_barra_cne5_1d_btop", universe_symbols),
        "earnings_yield": style_snapshot(adapter, "mkt_cn_eq_stock_barra_cne5_1d_earnyild", universe_symbols),
        "growth": style_snapshot(adapter, "mkt_cn_eq_stock_barra_cne5_1d_growth", universe_symbols),
        "turnover_month": style_snapshot(adapter, "ricequant_cn_eq_stock_turnover_1d_month", universe_symbols),
    }
    industry = adapter.state_at(
        "gild_cn_eq_stock_industry_zx1_firstindustrycode",
        ASOF_DATE,
        universe=universe_symbols,
    )

    factor_outputs = {}
    for code in CODES:
        summary = feature["factor_summaries"][code]
        score = latest_score(ROOT / summary["score_path"], ASOF_DATE)
        score = score.reindex(universe_symbols)
        factor_outputs[code] = {
            "latest_score_date": score.name,
            "feature_style_exposure": summary.get("style_exposure", {}),
            "feature_ic_windows": summary.get("analysis", {}).get("ic_series", {}).get("windows", {}),
            "feature_drawdown_windows": summary.get("analysis", {}).get("drawdown", {}).get("windows", {}),
            "cross_section": top_bucket_summary(score, style, industry),
        }

    out = {
        "asof_date": ASOF_DATE,
        "universe_count": len(universe_symbols),
        "factor_outputs": factor_outputs,
    }
    (WORKSPACE / "large_cap_cross_section.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
