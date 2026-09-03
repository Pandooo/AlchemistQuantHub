from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from quant_core.factor.backtest import run_score_backtest


ROOT = Path(__file__).resolve().parents[7]
MODEL_DIR = (
    ROOT
    / "factor/panyue/xlstm_factorvae_multifreq/rounds/r3/factors/XLSTM_FVAE_COMBINED"
)
OUT_DIR = ROOT / "factor/panyue/xlstm_factorvae_multifreq/rounds/r3/results/v3_standard_backtest_2018_2020"
V3_MATRIX = ROOT / ".data/matrix/remote_hy_scores_v3.parquet"


def _to_rq_symbol(symbol: str) -> str:
    if symbol.endswith(".SZ"):
        return symbol[:-3] + ".XSHE"
    if symbol.endswith(".SH"):
        return symbol[:-3] + ".XSHG"
    return symbol


def _load_v3_score() -> pd.DataFrame:
    score = pd.read_parquet(V3_MATRIX)
    if isinstance(score.index, pd.MultiIndex):
        score = score.reset_index(level="ann_date", drop=True)
        score = score[~score.index.duplicated(keep="last")]
    score.index = pd.to_datetime(score.index)
    score = score.sort_index()
    score = score.loc[(score.index >= "2018-01-01") & (score.index <= "2020-12-31")]
    score.columns = [_to_rq_symbol(str(col)) for col in score.columns]
    score = score.loc[:, ~pd.Index(score.columns).duplicated(keep="last")]
    return score.sort_index(axis=1)


def main() -> None:
    params = json.loads((MODEL_DIR / "params.json").read_text(encoding="utf-8"))
    params["start"] = "2018-01-01"
    params["end"] = "2020-12-31"

    score = _load_v3_score()
    print("v3 score", score.shape, score.index.min(), score.index.max(), flush=True)
    run_score_backtest(score, OUT_DIR, params, write_legacy=True, write_charts=True)
    print("output", OUT_DIR, flush=True)
    print("charts", len(list((OUT_DIR / "charts").glob("*.png"))), flush=True)


if __name__ == "__main__":
    main()
