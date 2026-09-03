from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.factor.backtest import run_score_backtest


ROOT = Path(__file__).resolve().parents[7]
ROUND_DIR = ROOT / "factor/panyue/xlstm_factorvae_multifreq/rounds/r3"
MODEL_DIR = ROUND_DIR / "factors/XLSTM_FVAE_COMBINED"
SERVING_DIR = ROUND_DIR / "results/stage1_serving"
DEBUG_DIR = ROUND_DIR / "results/stage2_debug_2018_2020"
OUT_ROOT = ROUND_DIR / "results/stage2_candidate_standard_backtest_2018_2020"
YEARS = (2018, 2019, 2020)
DATASETS = ("daily", "weekly", "intraday")


def _load_seed_mean(dataset: str) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for year in YEARS:
        for seed in range(5):
            path = SERVING_DIR / dataset / str(year) / f"seed_{seed}_score.parquet"
            if not path.exists():
                raise FileNotFoundError(path)
            frame = pd.read_parquet(path)
            frame.index = pd.to_datetime(frame.index)
            frames.append(frame.sort_index().sort_index(axis=1))
    stacked = pd.concat(frames).sort_index()
    if stacked.index.has_duplicates:
        stacked = stacked.groupby(level=0).last()
    return stacked


def _row_rank(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.rank(axis=1, pct=True)


def _align(frames: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    idx = None
    cols = None
    for frame in frames.values():
        idx = frame.index if idx is None else idx.intersection(frame.index)
        cols = frame.columns if cols is None else cols.intersection(frame.columns)
    assert idx is not None and cols is not None
    idx = idx.sort_values()
    cols = cols.sort_values()
    return {name: frame.loc[idx, cols] for name, frame in frames.items()}


def _weighted_rank(frames: dict[str, pd.DataFrame], weights_by_year: dict[int, list[float]]) -> pd.DataFrame:
    pieces: list[pd.DataFrame] = []
    ranked = {name: _row_rank(frame) for name, frame in frames.items()}
    for year in YEARS:
        idx = ranked["daily"].index[ranked["daily"].index.year == year]
        weights = np.asarray(weights_by_year[year], dtype=float)
        combo = None
        for weight, dataset in zip(weights, DATASETS, strict=True):
            part = ranked[dataset].loc[idx] * weight
            combo = part if combo is None else combo.add(part, fill_value=0.0)
        pieces.append(combo)
    return pd.concat(pieces).sort_index()


def _run_candidate(name: str, score: pd.DataFrame, params: dict) -> None:
    out_dir = OUT_ROOT / name
    out_dir.mkdir(parents=True, exist_ok=True)
    score_path = out_dir / "score.parquet"
    score.to_parquet(score_path)
    run_score_backtest(score_path, out_dir, params, write_legacy=True, write_charts=True)


def main() -> None:
    params = json.loads((MODEL_DIR / "params.json").read_text(encoding="utf-8"))
    params["start"] = "2018-01-01"
    params["end"] = "2020-12-31"
    params["write_processed_score"] = True

    seed_means = _align({dataset: _load_seed_mean(dataset) for dataset in DATASETS})
    weights = json.loads((DEBUG_DIR / "weights.json").read_text(encoding="utf-8"))
    rolling_raw = weights.get("rolling") or weights.get("rolling_weights")
    if not rolling_raw:
        raise KeyError("weights.json must contain rolling or rolling_weights")
    rolling = {int(year): values for year, values in rolling_raw.items()}

    candidates = {
        "daily_mean": _row_rank(seed_means["daily"]),
        "weekly_mean": _row_rank(seed_means["weekly"]),
        "intraday_mean": _row_rank(seed_means["intraday"]),
        "equal_rank3": sum(_row_rank(seed_means[name]) for name in DATASETS) / 3.0,
        "rolling_rankic_weight": _weighted_rank(seed_means, rolling),
    }

    for name, score in candidates.items():
        print("run", name, score.shape, flush=True)
        _run_candidate(name, score, params)

    rows = []
    for name in candidates:
        summary = pd.read_parquet(OUT_ROOT / name / "summary.parquet").iloc[0].to_dict()
        group = pd.read_parquet(OUT_ROOT / name / "group_summary.parquet")
        row = {"candidate": name, **summary}
        row["g19_cumulative_return"] = float(group.loc[group["group"] == "G19", "cumulative_return"].iloc[0])
        row["g20_cumulative_return"] = float(group.loc[group["group"] == "G20", "cumulative_return"].iloc[0])
        row["g20_minus_g19"] = row["g20_cumulative_return"] - row["g19_cumulative_return"]
        rows.append(row)
    pd.DataFrame(rows).to_csv(OUT_ROOT / "candidate_standard_summary.csv", index=False)
    print("output", OUT_ROOT, flush=True)


if __name__ == "__main__":
    main()
