from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.factor.backtest import run_score_backtest


ROOT = Path(__file__).resolve().parents[7]
ROUND_DIR = ROOT / "factor/panyue/xlstm_factorvae_multifreq/rounds/r3"
MODEL_DIR = ROUND_DIR / "factors/XLSTM_FVAE_COMBINED"
SERVING_DIR = ROUND_DIR / "results/stage1_serving"
OUT_ROOT = ROUND_DIR / "results/stage1_baseline_standard_backtests"
DATASETS = ("daily", "weekly", "intraday")
DEFAULT_PRIOR_WEIGHTS = (0.2, 0.2, 0.6)


def _parse_years(raw: str) -> list[int]:
    if "-" in raw:
        start, end = raw.split("-", 1)
        return list(range(int(start), int(end) + 1))
    return [int(part) for part in raw.split(",") if part.strip()]


def _load_seed_mean(dataset: str, years: list[int]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    missing: list[str] = []
    for year in years:
        for seed in range(5):
            path = SERVING_DIR / dataset / str(year) / f"seed_{seed}_score.parquet"
            if not path.exists():
                missing.append(str(path))
                continue
            frame = pd.read_parquet(path)
            frame.index = pd.to_datetime(frame.index)
            frames.append(frame.sort_index().sort_index(axis=1))
    if missing:
        raise FileNotFoundError("missing stage1 serving scores:\\n" + "\\n".join(missing[:30]))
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
    if idx is None or cols is None:
        raise ValueError("no frames to align")
    idx = idx.sort_values()
    cols = cols.sort_values()
    return {name: frame.loc[idx, cols] for name, frame in frames.items()}


def _weighted_rank(frames: dict[str, pd.DataFrame], weights: tuple[float, float, float]) -> pd.DataFrame:
    combo = None
    for weight, dataset in zip(weights, DATASETS, strict=True):
        part = _row_rank(frames[dataset]) * float(weight)
        combo = part if combo is None else combo.add(part, fill_value=0.0)
    assert combo is not None
    return combo


def _params_for_years(years: list[int]) -> dict:
    params = json.loads((MODEL_DIR / "params.json").read_text(encoding="utf-8"))
    params["start"] = f"{min(years)}-01-01"
    params["end"] = f"{max(years)}-12-31"
    params["write_processed_score"] = True
    return params


def _run_candidate(name: str, score: pd.DataFrame, out_dir: Path, params: dict) -> dict:
    target = out_dir / name
    target.mkdir(parents=True, exist_ok=True)
    score_path = target / "score.parquet"
    score.to_parquet(score_path)
    run_score_backtest(score_path, target, params, write_legacy=True, write_charts=True)

    summary = pd.read_parquet(target / "summary.parquet").iloc[0].to_dict()
    group = pd.read_parquet(target / "group_summary.parquet")
    summary["candidate"] = name
    summary["g19_cumulative_return"] = float(group.loc[group["group"] == "G19", "cumulative_return"].iloc[0])
    summary["g20_cumulative_return"] = float(group.loc[group["group"] == "G20", "cumulative_return"].iloc[0])
    summary["g20_minus_g19"] = summary["g20_cumulative_return"] - summary["g19_cumulative_return"]
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--years", required=True, help="single year, comma list, or closed range, e.g. 2022 or 2022-2024")
    parser.add_argument("--out-tag", default=None)
    parser.add_argument(
        "--prior-weights",
        default=",".join(str(x) for x in DEFAULT_PRIOR_WEIGHTS),
        help="daily,weekly,intraday weights for rolling_prior_weight",
    )
    args = parser.parse_args()

    years = _parse_years(args.years)
    weights = tuple(float(x) for x in args.prior_weights.split(","))
    if len(weights) != 3:
        raise ValueError("--prior-weights must have three comma-separated values")

    params = _params_for_years(years)
    tag = args.out_tag or f"{min(years)}_{max(years)}"
    out_dir = OUT_ROOT / tag
    out_dir.mkdir(parents=True, exist_ok=True)

    seed_means = _align({dataset: _load_seed_mean(dataset, years) for dataset in DATASETS})
    candidates = {
        "daily_mean": _row_rank(seed_means["daily"]),
        "weekly_mean": _row_rank(seed_means["weekly"]),
        "intraday_mean": _row_rank(seed_means["intraday"]),
        "equal_rank3": sum(_row_rank(seed_means[name]) for name in DATASETS) / 3.0,
        "rolling_prior_weight": _weighted_rank(seed_means, weights),
    }

    rows = []
    for name, score in candidates.items():
        print("run", name, score.shape, flush=True)
        rows.append(_run_candidate(name, score, out_dir, params))
    summary = pd.DataFrame(rows)
    summary.to_csv(out_dir / "stage1_baseline_summary.csv", index=False)
    (out_dir / "stage1_baseline_config.json").write_text(
        json.dumps({"years": years, "prior_weights": weights}, indent=2),
        encoding="utf-8",
    )
    print("output", out_dir, flush=True)


if __name__ == "__main__":
    main()
