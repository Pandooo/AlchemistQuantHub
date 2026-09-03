from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from quant_core.factor.backtest import run_score_backtest


ROOT = Path(__file__).resolve().parents[7]
ROUND_DIR = ROOT / "factor/panyue/xlstm_factorvae_multifreq/rounds/r3"
MODEL_DIR = ROUND_DIR / "factors/XLSTM_FVAE_COMBINED"
SERVING_DIR = ROUND_DIR / "results/stage1_serving"
BASELINE_DIR = ROUND_DIR / "results/stage2_candidate_standard_backtest_2018_2020"
OUT_ROOT = ROUND_DIR / "results/stage2_xgb_diagnostic_2018_2020"
DATASETS = ("daily", "weekly", "intraday")
ROLLING_WINDOWS = (5, 10, 20)


def _parse_years(raw: str) -> list[int]:
    if "-" in raw:
        start, end = raw.split("-", 1)
        return list(range(int(start), int(end) + 1))
    return [int(part) for part in raw.split(",") if part.strip()]


def _row_rank(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.rank(axis=1, pct=True)


def _cs_robust_zscore(frame: pd.DataFrame) -> pd.DataFrame:
    median = frame.median(axis=1, skipna=True)
    mad = frame.sub(median, axis=0).abs().median(axis=1, skipna=True)
    scale = (1.4826 * mad).replace(0, np.nan)
    out = frame.sub(median, axis=0).div(scale, axis=0)
    return out.clip(-5.0, 5.0).replace([np.inf, -np.inf], np.nan).fillna(0.0)


def _cs_zscore_target(frame: pd.DataFrame) -> pd.DataFrame:
    mean = frame.mean(axis=1, skipna=True)
    std = frame.std(axis=1, skipna=True).replace(0, np.nan)
    out = frame.sub(mean, axis=0).div(std, axis=0)
    return out.clip(-5.0, 5.0)


def _load_seed_scores(years: list[int]) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    missing: list[str] = []
    for dataset in DATASETS:
        for seed in range(5):
            parts: list[pd.DataFrame] = []
            for year in years:
                path = SERVING_DIR / dataset / str(year) / f"seed_{seed}_score.parquet"
                if not path.exists():
                    missing.append(str(path))
                    continue
                frame = pd.read_parquet(path)
                frame.index = pd.to_datetime(frame.index)
                parts.append(frame.sort_index().sort_index(axis=1))
            if parts:
                stacked = pd.concat(parts).sort_index()
                if stacked.index.has_duplicates:
                    stacked = stacked.groupby(level=0).last()
                frames[f"{dataset}_seed{seed}"] = stacked
    if missing:
        raise FileNotFoundError("missing stage1 serving score files:\n" + "\n".join(missing[:30]))
    return frames


def _align_frames(frames: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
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


def _make_feature_frames(seed_scores: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    ranked = {name: _row_rank(frame) for name, frame in seed_scores.items()}
    features: dict[str, pd.DataFrame] = {}
    dataset_means: dict[str, pd.DataFrame] = {}
    for dataset in DATASETS:
        seed_names = [f"{dataset}_seed{seed}" for seed in range(5)]
        seed_stack = [ranked[name] for name in seed_names]
        for name in seed_names:
            features[f"{name}_rank"] = ranked[name]
        dataset_means[dataset] = sum(seed_stack[1:], seed_stack[0]) / len(seed_stack)
        seed_arr = np.stack([frame.to_numpy(dtype=np.float32) for frame in seed_stack], axis=0)
        features[f"{dataset}_seed_std"] = pd.DataFrame(
            np.nanstd(seed_arr, axis=0),
            index=seed_stack[0].index,
            columns=seed_stack[0].columns,
        )
        features[f"{dataset}_mean_rank"] = dataset_means[dataset]
    equal_rank3 = sum(dataset_means[name] for name in DATASETS) / len(DATASETS)
    features["equal_rank3"] = equal_rank3
    rolling_sources = {**dataset_means, "equal_rank3": equal_rank3}
    for source_name, frame in rolling_sources.items():
        for window in ROLLING_WINDOWS:
            features[f"{source_name}_mean_rank_avg{window}"] = frame.rolling(window, min_periods=2).mean()
            features[f"{source_name}_mean_rank_std{window}"] = frame.rolling(window, min_periods=2).std()
    return {name: _cs_robust_zscore(frame) for name, frame in features.items()}


def _load_forward_returns(years: list[int]) -> pd.DataFrame:
    path = BASELINE_DIR / "intraday_mean" / "forward_returns_20d.parquet"
    if not path.exists():
        raise FileNotFoundError(path)
    frame = pd.read_parquet(path)
    frame.index = pd.to_datetime(frame.index)
    frame = frame.loc[frame.index.year.isin(years)].sort_index().sort_index(axis=1)
    return frame


def _date_positions(dates: pd.DatetimeIndex) -> dict[pd.Timestamp, int]:
    return {pd.Timestamp(dt): i for i, dt in enumerate(dates)}


def _eligible_train_dates(dates: pd.DatetimeIndex, pred_year: int) -> pd.DatetimeIndex:
    pos = _date_positions(dates)
    asof = pd.Timestamp(f"{pred_year - 1}-12-31")
    out: list[pd.Timestamp] = []
    for dt in dates:
        label_end_pos = pos[pd.Timestamp(dt)] + 21
        if label_end_pos >= len(dates):
            continue
        if dates[label_end_pos] <= asof:
            out.append(pd.Timestamp(dt))
    return pd.DatetimeIndex(out)


def _flatten_for_dates(
    features: dict[str, pd.DataFrame],
    target: pd.DataFrame,
    dates: pd.DatetimeIndex,
    *,
    max_samples: int,
    seed: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    feature_names = list(features)
    arrays = [features[name].loc[dates].to_numpy(dtype=np.float32) for name in feature_names]
    x3 = np.stack(arrays, axis=-1)
    y2 = target.loc[dates].to_numpy(dtype=np.float32)
    valid = np.isfinite(y2)
    valid &= np.isfinite(x3).all(axis=-1)
    date_idx, symbol_idx = np.where(valid)
    if max_samples > 0 and len(date_idx) > max_samples:
        rng = np.random.default_rng(seed)
        take = rng.choice(len(date_idx), size=max_samples, replace=False)
        date_idx = date_idx[take]
        symbol_idx = symbol_idx[take]
    x = x3[date_idx, symbol_idx, :]
    y = y2[date_idx, symbol_idx]
    return x, y, date_idx, symbol_idx


def _predict_for_dates(
    booster: xgb.Booster,
    features: dict[str, pd.DataFrame],
    dates: pd.DatetimeIndex,
    columns: pd.Index,
    *,
    batch_dates: int,
) -> pd.DataFrame:
    feature_names = list(features)
    rows: list[pd.DataFrame] = []
    for start in range(0, len(dates), batch_dates):
        chunk_dates = dates[start:start + batch_dates]
        arrays = [features[name].loc[chunk_dates].to_numpy(dtype=np.float32) for name in feature_names]
        x3 = np.stack(arrays, axis=-1)
        flat = x3.reshape(-1, x3.shape[-1])
        pred = booster.predict(xgb.DMatrix(flat), iteration_range=(0, booster.best_iteration + 1))
        pred2 = pred.reshape(len(chunk_dates), len(columns))
        rows.append(pd.DataFrame(pred2, index=chunk_dates, columns=columns))
    score = pd.concat(rows).sort_index()
    return score.rank(axis=1, pct=True)


def _train_booster(
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_valid: np.ndarray,
    y_valid: np.ndarray,
    *,
    args: argparse.Namespace,
) -> xgb.Booster:
    params = {
        "objective": "reg:squarederror",
        "tree_method": "hist",
        "eta": float(args.learning_rate),
        "max_depth": int(args.max_depth),
        "min_child_weight": float(args.min_child_weight),
        "subsample": float(args.subsample),
        "colsample_bytree": float(args.colsample_bytree),
        "alpha": float(args.reg_alpha),
        "lambda": float(args.reg_lambda),
        "eval_metric": "rmse",
        "nthread": int(args.n_jobs),
        "seed": int(args.seed),
    }
    evals = [(xgb.DMatrix(x_train, label=y_train), "train")]
    if len(x_valid) and len(y_valid):
        evals.append((xgb.DMatrix(x_valid, label=y_valid), "valid"))
    return xgb.train(
        params,
        xgb.DMatrix(x_train, label=y_train),
        num_boost_round=int(args.num_boost_round),
        evals=evals,
        early_stopping_rounds=int(args.early_stopping_rounds),
        verbose_eval=int(args.verbose_eval) if int(args.verbose_eval) > 0 else False,
    )


def _run_backtest(name: str, score: pd.DataFrame, params: dict) -> dict:
    out_dir = OUT_ROOT / name
    out_dir.mkdir(parents=True, exist_ok=True)
    score_path = out_dir / "score.parquet"
    score.to_parquet(score_path)
    run_score_backtest(score_path, out_dir, params, write_legacy=True, write_charts=True)
    summary = pd.read_parquet(out_dir / "summary.parquet").iloc[0].to_dict()
    groups = pd.read_parquet(out_dir / "group_summary.parquet")
    summary["candidate"] = name
    summary["g19_cumulative_return"] = float(groups.loc[groups["group"] == "G19", "cumulative_return"].iloc[0])
    summary["g20_cumulative_return"] = float(groups.loc[groups["group"] == "G20", "cumulative_return"].iloc[0])
    summary["g20_minus_g19"] = summary["g20_cumulative_return"] - summary["g19_cumulative_return"]
    return summary


def _params(start: str, end: str) -> dict:
    params = json.loads((MODEL_DIR / "params.json").read_text(encoding="utf-8"))
    params["start"] = start
    params["end"] = end
    params["write_processed_score"] = True
    return params


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--years", default="2018-2020")
    parser.add_argument("--mode", choices=("walk_forward", "insample_upper", "both"), default="both")
    parser.add_argument("--fallback-2018", choices=("intraday_mean", "equal_rank3", "none"), default="intraday_mean")
    parser.add_argument("--max-train-samples", type=int, default=700_000)
    parser.add_argument("--max-valid-samples", type=int, default=200_000)
    parser.add_argument("--valid-tail-dates", type=int, default=60)
    parser.add_argument("--num-boost-round", type=int, default=500)
    parser.add_argument("--early-stopping-rounds", type=int, default=40)
    parser.add_argument("--learning-rate", type=float, default=0.1)
    parser.add_argument("--max-depth", type=int, default=6)
    parser.add_argument("--min-child-weight", type=float, default=50.0)
    parser.add_argument("--subsample", type=float, default=0.8)
    parser.add_argument("--colsample-bytree", type=float, default=0.7)
    parser.add_argument("--reg-alpha", type=float, default=0.0)
    parser.add_argument("--reg-lambda", type=float, default=200.0)
    parser.add_argument("--n-jobs", type=int, default=10)
    parser.add_argument("--seed", type=int, default=48)
    parser.add_argument("--predict-batch-dates", type=int, default=20)
    parser.add_argument("--verbose-eval", type=int, default=50)
    args = parser.parse_args()

    years = _parse_years(args.years)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    seed_scores = _align_frames(_load_seed_scores(years))
    forward_returns = _load_forward_returns(years)
    all_frames = _align_frames({**seed_scores, "forward_returns": forward_returns})
    forward_returns = all_frames.pop("forward_returns")
    seed_scores = all_frames
    features = _make_feature_frames(seed_scores)
    target = _cs_zscore_target(forward_returns)
    dates = forward_returns.index
    columns = forward_returns.columns

    rows: list[dict] = []
    scores_to_test: dict[str, pd.DataFrame] = {}
    model_meta: dict[str, dict] = {
        "years": years,
        "feature_count": len(features),
        "feature_names": list(features),
        "target": "cross_section_zscore_clipped_fwd_ret20",
        "x_preprocess": "per_date_robust_zscore_clip_[-5,5]_fill0",
        "note": "diagnostic prototype; production hyperparams still require user review",
        "xgboost_params": vars(args),
    }

    if args.mode in {"walk_forward", "both"}:
        pieces: list[pd.DataFrame] = []
        wf_meta: dict[str, dict] = {}
        for year in years:
            pred_dates = dates[dates.year == year]
            train_dates = _eligible_train_dates(dates, year)
            train_dates = train_dates[train_dates.year < year]
            if len(train_dates) == 0:
                if args.fallback_2018 == "none":
                    continue
                fallback_path = BASELINE_DIR / args.fallback_2018 / "score.parquet"
                fallback = pd.read_parquet(fallback_path)
                fallback.index = pd.to_datetime(fallback.index)
                pieces.append(fallback.loc[pred_dates].reindex(columns=columns))
                wf_meta[str(year)] = {"mode": "fallback", "candidate": args.fallback_2018, "dates": len(pred_dates)}
                continue
            valid_dates = train_dates[-int(args.valid_tail_dates):]
            fit_dates = train_dates[:-int(args.valid_tail_dates)] if len(train_dates) > int(args.valid_tail_dates) else train_dates
            x_train, y_train, _, _ = _flatten_for_dates(
                features,
                target,
                fit_dates,
                max_samples=int(args.max_train_samples),
                seed=int(args.seed) + year,
            )
            x_valid, y_valid, _, _ = _flatten_for_dates(
                features,
                target,
                valid_dates,
                max_samples=int(args.max_valid_samples),
                seed=int(args.seed) + year + 1000,
            )
            booster = _train_booster(x_train, y_train, x_valid, y_valid, args=args)
            pieces.append(_predict_for_dates(booster, features, pred_dates, columns, batch_dates=int(args.predict_batch_dates)))
            wf_meta[str(year)] = {
                "mode": "xgb_walk_forward",
                "train_dates": [str(fit_dates.min().date()), str(fit_dates.max().date())],
                "valid_dates": [str(valid_dates.min().date()), str(valid_dates.max().date())],
                "train_samples": int(len(y_train)),
                "valid_samples": int(len(y_valid)),
                "best_iteration": int(booster.best_iteration),
                "best_score": float(booster.best_score),
            }
        score = pd.concat(pieces).sort_index()
        name = f"xgb_walk_forward_{min(score.index).year}_{max(score.index).year}"
        scores_to_test[name] = score
        model_meta[name] = wf_meta

    if args.mode in {"insample_upper", "both"}:
        split = max(1, int(len(dates) * 0.8))
        fit_dates = dates[:split]
        valid_dates = dates[split:]
        x_train, y_train, _, _ = _flatten_for_dates(
            features,
            target,
            fit_dates,
            max_samples=int(args.max_train_samples),
            seed=int(args.seed),
        )
        x_valid, y_valid, _, _ = _flatten_for_dates(
            features,
            target,
            valid_dates,
            max_samples=int(args.max_valid_samples),
            seed=int(args.seed) + 1000,
        )
        booster = _train_booster(x_train, y_train, x_valid, y_valid, args=args)
        score = _predict_for_dates(booster, features, dates, columns, batch_dates=int(args.predict_batch_dates))
        name = f"xgb_insample_upper_{min(years)}_{max(years)}"
        scores_to_test[name] = score
        model_meta[name] = {
            "mode": "insample_upper_with_forward_bias",
            "train_samples": int(len(y_train)),
            "valid_samples": int(len(y_valid)),
            "best_iteration": int(booster.best_iteration),
            "best_score": float(booster.best_score),
        }

    for name, score in scores_to_test.items():
        params = _params(str(score.index.min().date()), str(score.index.max().date()))
        print("backtest", name, score.shape, flush=True)
        rows.append(_run_backtest(name, score, params))

    summary = pd.DataFrame(rows)
    summary.to_csv(OUT_ROOT / "xgb_diagnostic_summary.csv", index=False)
    (OUT_ROOT / "xgb_diagnostic_config.json").write_text(
        json.dumps(model_meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(summary.to_string(index=False), flush=True)
    print("output", OUT_ROOT, flush=True)


if __name__ == "__main__":
    main()
