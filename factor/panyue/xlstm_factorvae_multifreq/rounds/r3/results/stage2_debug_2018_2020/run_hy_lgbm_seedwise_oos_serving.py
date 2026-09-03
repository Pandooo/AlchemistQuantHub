from __future__ import annotations

import argparse
import gc
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

import run_full_xgb_weak_oos_serving as full


ROOT = full.ROOT
ROUND_DIR = full.ROUND_DIR
OUT_ROOT = ROUND_DIR / "results/stage2_lgbm_hy_seedwise_2018_2020"
YEARLY_ROOT = OUT_ROOT / "yearly"
DATASETS = full.DATASETS
SOURCE_SEEDS = (990203, 3407, 1729, 1447, 42)


def _set_output_root(path: Path) -> None:
    global OUT_ROOT, YEARLY_ROOT
    OUT_ROOT = path
    YEARLY_ROOT = OUT_ROOT / "yearly"
    full._set_output_root(path)


def _source_seed(seed_idx: int) -> int:
    if seed_idx < len(SOURCE_SEEDS):
        return SOURCE_SEEDS[seed_idx]
    return 100000 + seed_idx


def _load_seed_features(year: int, *, seed_idx: int, scope: str, include_score_variance: bool) -> pd.DataFrame:
    if scope == "oos":
        wide_dir = full.STAGE1_OOS_DIR
        weak_dir = full.STAGE1_OOS_WEAK_DIR
    elif scope == "serving":
        wide_dir = full.STAGE1_SERVING_DIR
        weak_dir = full.STAGE1_SERVING_WEAK_DIR
    else:
        raise ValueError(scope)

    parts: list[pd.Series | pd.DataFrame] = []
    missing: list[str] = []
    for dataset in DATASETS:
        stem = f"{dataset}_seed{seed_idx}"
        score_path = wide_dir / dataset / str(year) / f"seed_{seed_idx}_score.parquet"
        variance_path = wide_dir / dataset / str(year) / f"seed_{seed_idx}_variance.parquet"
        weak_path = weak_dir / dataset / str(year) / f"seed_{seed_idx}_weak.parquet"
        if include_score_variance:
            for path in (score_path, variance_path):
                if not path.exists():
                    missing.append(str(path))
        if not weak_path.exists():
            missing.append(str(weak_path))
        if missing:
            continue
        if include_score_variance:
            parts.append(full._read_wide_feature(score_path, f"{stem}_score_rank", mode="score"))
            parts.append(full._read_wide_feature(variance_path, f"{stem}_variance_log", mode="variance"))
        parts.append(full._read_weak_features(weak_path, stem))
    if missing:
        raise FileNotFoundError("missing HY-style feature files:\n" + "\n".join(missing[:40]))
    features = pd.concat(parts, axis=1, join="outer", copy=False).sort_index()
    features = features.fillna(0.0).astype(np.float32, copy=False)
    if features.empty:
        raise ValueError(f"{scope} {year} seed={seed_idx} features are empty")
    return features


def _oos_train_years(year: int, all_years: list[int], history_years: int) -> list[int]:
    candidates = [candidate for candidate in all_years if candidate <= year]
    if history_years > 0:
        candidates = [candidate for candidate in candidates if candidate >= year - history_years + 1]
    return candidates or [year]


def _load_seed_oos_features(
    year: int,
    *,
    seed_idx: int,
    all_years: list[int],
    history_years: int,
    include_score_variance: bool,
) -> tuple[pd.DataFrame, list[int]]:
    train_years = _oos_train_years(year, all_years, history_years)
    frames = [
        _load_seed_features(train_year, seed_idx=seed_idx, scope="oos", include_score_variance=include_score_variance)
        for train_year in train_years
    ]
    features = pd.concat(frames, axis=0, copy=False).sort_index()
    if features.index.has_duplicates:
        features = features.groupby(level=[0, 1]).last()
    return features.astype(np.float32, copy=False), train_years


def _fit_dates_after_tail_cut(index: pd.MultiIndex, holdout_tail_dates: int) -> pd.DatetimeIndex:
    dates = full._unique_dates(index)
    if holdout_tail_dates > 0 and len(dates) > holdout_tail_dates:
        return dates[:-holdout_tail_dates]
    return dates


def _train_lgbm(
    features: pd.DataFrame,
    target: pd.Series,
    fit_dates: pd.DatetimeIndex,
    *,
    seed: int,
    args: argparse.Namespace,
) -> lgb.Booster:
    fit_pos = full._row_positions_for_dates(features.index, fit_dates)
    x_train = np.ascontiguousarray(features.iloc[fit_pos].to_numpy(dtype=np.float32, copy=False))
    y_train = np.ascontiguousarray(target.iloc[fit_pos].to_numpy(dtype=np.float32, copy=False))
    dataset = lgb.Dataset(x_train, label=y_train, feature_name=[str(c) for c in features.columns], free_raw_data=True)
    params = {
        "objective": "regression",
        "boosting_type": "gbdt",
        "num_leaves": int(args.num_leaves),
        "min_data_in_leaf": int(args.min_data_in_leaf),
        "subsample": float(args.subsample),
        "colsample_bytree": float(args.colsample_bytree),
        "learning_rate": float(args.learning_rate),
        "verbose": int(args.verbose),
        "nthread": int(args.n_jobs),
        "seed": int(seed),
        "force_col_wise": True,
    }
    booster = lgb.train(params, dataset, num_boost_round=int(args.num_boost_round))
    del dataset, x_train, y_train
    gc.collect()
    return booster


def _predict_lgbm(booster: lgb.Booster, features: pd.DataFrame, *, batch_rows: int) -> pd.Series:
    pieces: list[pd.Series] = []
    for start in range(0, len(features), batch_rows):
        stop = min(start + batch_rows, len(features))
        x = np.ascontiguousarray(features.iloc[start:stop].to_numpy(dtype=np.float32, copy=False))
        pred = booster.predict(x, num_iteration=booster.current_iteration())
        pieces.append(pd.Series(np.asarray(pred, dtype=np.float32), index=features.index[start:stop]))
        del x
    return pd.concat(pieces).sort_index()


def _train_predict_seed(
    year: int,
    seed_idx: int,
    target_all: pd.Series,
    *,
    all_years: list[int],
    args: argparse.Namespace,
) -> tuple[pd.Series, dict]:
    print(f"year {year} seed {seed_idx}: load HY-style OOS features", flush=True)
    features, train_years = _load_seed_oos_features(
        year,
        seed_idx=seed_idx,
        all_years=all_years,
        history_years=int(args.train_history_years),
        include_score_variance=not args.weak_only,
    )
    features, target = full._align_features_target(features, target_all)
    fit_dates = _fit_dates_after_tail_cut(features.index, int(args.holdout_tail_dates))
    print(
        f"year {year} seed {seed_idx}: train_years={train_years}, rows={len(features):,}, "
        f"features={features.shape[1]}, fit_dates={len(fit_dates)}",
        flush=True,
    )
    source_seed = _source_seed(seed_idx)
    booster = _train_lgbm(features, target, fit_dates, seed=source_seed, args=args)
    del features, target
    gc.collect()

    print(f"year {year} seed {seed_idx}: load serving features", flush=True)
    serving = _load_seed_features(
        year,
        seed_idx=seed_idx,
        scope="serving",
        include_score_variance=not args.weak_only,
    )
    pred = _predict_lgbm(booster, serving, batch_rows=int(args.predict_batch_rows))
    meta = {
        "seed_idx": int(seed_idx),
        "source_seed": int(source_seed),
        "train_years": train_years,
        "feature_count": int(serving.shape[1]),
        "serving_rows": int(len(serving)),
        "num_trees": int(booster.current_iteration()),
    }
    del booster, serving
    gc.collect()
    return pred.astype(np.float32), meta


def _train_predict_year(year: int, target_all: pd.Series, *, all_years: list[int], args: argparse.Namespace) -> tuple[pd.DataFrame, dict]:
    out_dir = YEARLY_ROOT / str(year)
    score_path = out_dir / "score.parquet"
    manifest_path = out_dir / "manifest.json"
    expected_feature_count = len(DATASETS) * (64 if args.weak_only else 66)
    if args.resume_existing and score_path.exists() and manifest_path.exists():
        meta = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected = {
            "year": year,
            "model": "hy_lgbm_seedwise",
            "target_horizon": int(args.target_horizon),
            "train_years": _oos_train_years(year, all_years, int(args.train_history_years)),
            "feature_count_per_seed": expected_feature_count,
        }
        if all(meta.get(k) == v for k, v in expected.items()):
            print(f"year {year}: resume HY-style existing score", flush=True)
            score = pd.read_parquet(score_path)
            score.index = pd.to_datetime(score.index)
            return score.sort_index().sort_index(axis=1), meta
        print(f"year {year}: existing HY-style artifact stale, recompute", flush=True)

    seed_scores: list[pd.Series] = []
    seed_meta: list[dict] = []
    for seed_idx in range(5):
        pred, meta = _train_predict_seed(year, seed_idx, target_all, all_years=all_years, args=args)
        seed_scores.append(pred)
        seed_meta.append(meta)
    stacked = pd.concat(seed_scores, axis=1)
    stacked.columns = [f"seed_{i}" for i in range(len(seed_scores))]
    averaged = stacked.mean(axis=1).astype(np.float32)
    score = averaged.unstack("order_book_id").sort_index().sort_index(axis=1)
    score.index = pd.to_datetime(score.index)
    out_dir.mkdir(parents=True, exist_ok=True)
    score.to_parquet(score_path)
    meta = {
        "year": year,
        "model": "hy_lgbm_seedwise",
        "source": "tmp/树模型 train3_stylenet.py + multiseeds_stylenet.py",
        "target_horizon": int(args.target_horizon),
        "train_years": _oos_train_years(year, all_years, int(args.train_history_years)),
        "feature_count_per_seed": expected_feature_count,
        "seed_meta": seed_meta,
        "params": {
            "objective": "regression",
            "boosting_type": "gbdt",
            "num_leaves": int(args.num_leaves),
            "min_data_in_leaf": int(args.min_data_in_leaf),
            "subsample": float(args.subsample),
            "colsample_bytree": float(args.colsample_bytree),
            "learning_rate": float(args.learning_rate),
            "num_boost_round": int(args.num_boost_round),
            "holdout_tail_dates": int(args.holdout_tail_dates),
            "weak_only": bool(args.weak_only),
        },
    }
    manifest_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return score, meta


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--years", default="2018-2020")
    parser.add_argument("--output-root", default=None)
    parser.add_argument("--run-name", default="lgbm_hy_seedwise")
    parser.add_argument("--target-horizon", type=int, default=10)
    parser.add_argument("--train-history-years", type=int, default=99)
    parser.add_argument("--num-boost-round", type=int, default=200)
    parser.add_argument("--learning-rate", type=float, default=0.1)
    parser.add_argument("--num-leaves", type=int, default=200)
    parser.add_argument("--min-data-in-leaf", type=int, default=1000)
    parser.add_argument("--subsample", type=float, default=0.5)
    parser.add_argument("--colsample-bytree", type=float, default=0.8)
    parser.add_argument("--holdout-tail-dates", type=int, default=12)
    parser.add_argument("--n-jobs", type=int, default=2)
    parser.add_argument("--predict-batch-rows", type=int, default=100_000)
    parser.add_argument("--backtest-workers", type=int, default=2)
    parser.add_argument("--verbose", type=int, default=-1)
    parser.add_argument("--weak-only", action="store_true")
    parser.add_argument("--backtest-only", action="store_true")
    parser.add_argument("--no-backtest", action="store_true")
    parser.add_argument("--no-charts", action="store_true")
    parser.add_argument("--resume-existing", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--v3-score-path", default=None)
    args = parser.parse_args()
    args.xgb_only = True

    years = full.base._parse_years(args.years)
    if args.output_root:
        _set_output_root(Path(args.output_root))
    else:
        _set_output_root(OUT_ROOT)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    score_path = OUT_ROOT / f"{args.run_name}_score.parquet"
    if args.backtest_only:
        score = full._subset_score(score_path, years)
    else:
        target_all = full._load_targets(
            f"{min(years) - 1}-01-01",
            f"{max(years) + 1}-03-31",
            horizon=int(args.target_horizon),
        )
        pieces: list[pd.DataFrame] = []
        year_meta: dict[str, dict] = {}
        for year in years:
            year_score, meta = _train_predict_year(year, target_all, all_years=years, args=args)
            pieces.append(year_score)
            year_meta[str(year)] = meta
        score = pd.concat(pieces).sort_index().sort_index(axis=1)
        score.to_parquet(score_path)
        config = {
            "years": years,
            "run_name": args.run_name,
            "target": f"cs_zscore_clip(adj_close[T+{int(args.target_horizon) + 1}] / adj_close[T+1] - 1)",
            "params": vars(args),
            "year_meta": year_meta,
        }
        (OUT_ROOT / f"{args.run_name}_config.json").write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.no_backtest:
        print(f"score_output {score_path}", flush=True)
        return

    summary = full._run_all_backtests(score, years, args)
    print(summary.to_string(index=False), flush=True)
    print("output", OUT_ROOT, flush=True)


if __name__ == "__main__":
    main()
