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


ROOT = Path(__file__).resolve().parents[12]
OUT_DIR = Path(__file__).resolve().parent
ASOF = pd.Timestamp("2025-11-27")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-11-28.json"

MATRIX = ROOT / ".data/matrix"


def load_latest_frame(path: Path, asof: pd.Timestamp) -> pd.Series:
    frame = pd.read_parquet(path)
    if isinstance(frame.index, pd.MultiIndex):
        ann = pd.to_datetime(frame.index.get_level_values("ann_date"))
        biz = pd.to_datetime(frame.index.get_level_values("biz_date"))
        frame = frame.loc[(ann <= asof) & (biz <= asof)]
        if frame.empty:
            raise ValueError(f"no PIT data <= {asof.date()} in {path}")
        frame = frame.copy()
        frame["_biz_date"] = pd.to_datetime(frame.index.get_level_values("biz_date"))
        frame = frame.sort_index().groupby("_biz_date").last()
    else:
        index = pd.to_datetime(frame.index)
        frame.index = index
        frame = frame.loc[frame.index <= asof]
    if frame.empty:
        raise ValueError(f"no data <= {asof.date()} in {path}")
    return frame.iloc[-1]


def zscore(series: pd.Series) -> pd.Series:
    series = pd.to_numeric(series, errors="coerce")
    std = series.std()
    if not np.isfinite(std) or std == 0:
        return series * np.nan
    return (series - series.mean()) / std


def normalize_symbol(symbol: str) -> str:
    if symbol.endswith(".SZ"):
        return symbol[:-3] + ".XSHE"
    if symbol.endswith(".SH"):
        return symbol[:-3] + ".XSHG"
    if symbol.endswith(".BJ"):
        return symbol[:-3] + ".BJSE"
    return symbol


def normalize_index(series: pd.Series) -> pd.Series:
    series = series.copy()
    series.index = [normalize_symbol(str(item)) for item in series.index]
    return series


def main() -> None:
    with FEATURE_PACK.open("r", encoding="utf-8") as f:
        pack = json.load(f)

    universe = load_latest_frame(
        MATRIX / "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet",
        ASOF,
    )
    symbols = [normalize_symbol(str(symbol)) for symbol in universe[universe == 1].index]
    style = {
        "cne5_growth": normalize_index(load_latest_frame(MATRIX / "mkt_cn_eq_stock_barra_cne5_1d_growth.parquet", ASOF)),
        "cne5_size": normalize_index(load_latest_frame(MATRIX / "mkt_cn_eq_stock_barra_cne5_1d_size.parquet", ASOF)),
        "cne5_btop": normalize_index(load_latest_frame(MATRIX / "mkt_cn_eq_stock_barra_cne5_1d_btop.parquet", ASOF)),
        "cne5_earnyild": normalize_index(load_latest_frame(MATRIX / "mkt_cn_eq_stock_barra_cne5_1d_earnyild.parquet", ASOF)),
        "turnover_month": normalize_index(load_latest_frame(MATRIX / "ricequant_cn_eq_stock_turnover_1d_month.parquet", ASOF)),
    }
    style = {key: pd.to_numeric(value.reindex(symbols), errors="coerce") for key, value in style.items()}

    candidates = [
        "SUE",
        "SUR",
        "NP_TTM_YOY",
        "ROE_TTM_YOY",
        "FORECAST_NP_YOY_FY2",
        "NP_Q_STDADJ_ACCELERATION",
        "ROE_PROTECTOR",
        "CON_FORECAST_NP_3MCHG",
    ]
    rows = []
    for code in candidates:
        summary = pack["factor_summaries"].get(code)
        if not summary:
            continue
        score = load_latest_frame(ROOT / summary["score_path"], ASOF).reindex(symbols)
        score = pd.to_numeric(score, errors="coerce")
        valid = score.dropna()
        if valid.empty or valid.std() == 0:
            rows.append({
                "factor": code,
                "valid_count": int(valid.shape[0]),
                "top_count": 0,
                "status": "degenerate_score",
            })
            continue
        threshold = valid.quantile(0.8)
        top = valid[valid >= threshold].index
        bottom = valid[valid <= valid.quantile(0.2)].index
        row = {
            "factor": code,
            "display_name": summary["display_name"],
            "valid_count": int(valid.shape[0]),
            "top_count": int(len(top)),
            "status": "ok",
            "score_std": float(valid.std()),
        }
        for key, exposure in style.items():
            row[f"top_{key}_mean"] = float(exposure.reindex(top).mean())
            row[f"bottom_{key}_mean"] = float(exposure.reindex(bottom).mean())
            row[f"top_minus_bottom_{key}"] = float(exposure.reindex(top).mean() - exposure.reindex(bottom).mean())
            row[f"score_corr_{key}"] = float(score.corr(exposure))
        rows.append(row)

    out = {
        "asof_date": ASOF.strftime("%Y-%m-%d"),
        "universe_count": int(len(symbols)),
        "rows": rows,
    }
    with (OUT_DIR / "growth_cross_section_check.json").open("w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
