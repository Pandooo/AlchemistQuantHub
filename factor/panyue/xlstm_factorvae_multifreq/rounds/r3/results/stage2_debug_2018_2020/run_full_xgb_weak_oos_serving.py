from __future__ import annotations

import argparse
import gc
import json
from contextlib import contextmanager
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import xgboost as xgb

import run_stage2_xgb_diagnostic as base
from quant_core.data.matrix import MatrixAdapter
from quant_core.factor.backtest import run_score_backtest


ROOT = base.ROOT
ROUND_DIR = base.ROUND_DIR
MODEL_DIR = base.MODEL_DIR
BASELINE_DIR = base.BASELINE_DIR
STAGE1_OOS_DIR = ROUND_DIR / "results/stage1_oos"
STAGE1_SERVING_DIR = ROUND_DIR / "results/stage1_serving"
STAGE1_OOS_WEAK_DIR = ROUND_DIR / "results/stage1_oos_weak"
STAGE1_SERVING_WEAK_DIR = ROUND_DIR / "results/stage1_serving_weak"
V3_SCORE_PATH = ROOT / ".data/factor/result/other/remote_hy_scores_v3/score.parquet"
V3_MATRIX_PATH = ROOT / ".data/matrix/remote_hy_scores_v3.parquet"
OUT_ROOT = ROUND_DIR / "results/stage2_xgb_weak_full_2018_2020"
CHECKPOINT_ROOT = OUT_ROOT / "checkpoints"
YEARLY_ROOT = OUT_ROOT / "yearly"
DATASETS = base.DATASETS
NUM_SEEDS = 5
ROLLING_WINDOWS = base.ROLLING_WINDOWS
ADJ_CLOSE = "ricequant_cn_eq_stock_quote_1d_close_adj"
WEAK_COLS = [f"weak_{i:03d}" for i in range(64)]
FEATURE_MODES = {"score_only", "score_variance", "score_weak", "score_variance_weak"}


def _to_rq_symbol(symbol: str) -> str:
    if symbol.endswith(".SZ"):
        return symbol[:-3] + ".XSHE"
    if symbol.endswith(".SH"):
        return symbol[:-3] + ".XSHG"
    return symbol


def _set_output_root(path: Path) -> None:
    global OUT_ROOT, CHECKPOINT_ROOT, YEARLY_ROOT
    OUT_ROOT = path
    CHECKPOINT_ROOT = OUT_ROOT / "checkpoints"
    YEARLY_ROOT = OUT_ROOT / "yearly"


def _read_wide_feature(path: Path, feature_name: str, *, mode: str) -> pd.Series:
    frame = pd.read_parquet(path).sort_index().sort_index(axis=1)
    frame.index = pd.to_datetime(frame.index)
    if mode == "score":
        frame = base._cs_robust_zscore(base._row_rank(frame))
    elif mode == "variance":
        frame = base._cs_robust_zscore(np.log1p(frame.clip(lower=0.0)))
    else:
        raise ValueError(mode)
    series = frame.stack(dropna=True).astype(np.float32)
    series.index = series.index.set_names(["date", "order_book_id"])
    series.name = feature_name
    return series


def _read_weak_features(path: Path, prefix: str) -> pd.DataFrame:
    columns = ["date", "order_book_id", *WEAK_COLS]
    frame = pd.read_parquet(path, columns=columns)
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.set_index(["date", "order_book_id"]).sort_index()
    if frame.index.has_duplicates:
        frame = frame.groupby(level=[0, 1]).last()
    frame = frame[WEAK_COLS].astype(np.float32, copy=False)
    frame.columns = [f"{prefix}_{col}" for col in WEAK_COLS]
    return frame


def _load_stage1_long_features(year: int, *, scope: str, feature_mode: str) -> pd.DataFrame:
    if feature_mode not in FEATURE_MODES:
        raise ValueError(f"unsupported feature_mode={feature_mode!r}; use {sorted(FEATURE_MODES)}")
    if scope == "oos":
        wide_dir = STAGE1_OOS_DIR
        weak_dir = STAGE1_OOS_WEAK_DIR
    elif scope == "serving":
        wide_dir = STAGE1_SERVING_DIR
        weak_dir = STAGE1_SERVING_WEAK_DIR
    else:
        raise ValueError(scope)

    parts: list[pd.Series | pd.DataFrame] = []
    missing: list[str] = []
    include_variance = feature_mode in {"score_variance", "score_variance_weak"}
    include_weak = feature_mode in {"score_weak", "score_variance_weak"}
    for dataset in DATASETS:
        for seed in range(5):
            stem = f"{dataset}_seed{seed}"
            score_path = wide_dir / dataset / str(year) / f"seed_{seed}_score.parquet"
            variance_path = wide_dir / dataset / str(year) / f"seed_{seed}_variance.parquet"
            weak_path = weak_dir / dataset / str(year) / f"seed_{seed}_weak.parquet"
            required_paths = [score_path]
            if include_variance:
                required_paths.append(variance_path)
            if include_weak:
                required_paths.append(weak_path)
            for path in required_paths:
                if not path.exists():
                    missing.append(str(path))
            if missing:
                continue
            parts.append(_read_wide_feature(score_path, f"{stem}_score_rank", mode="score"))
            if include_variance:
                parts.append(_read_wide_feature(variance_path, f"{stem}_variance_log", mode="variance"))
            if include_weak:
                parts.append(_read_weak_features(weak_path, f"{stem}"))
            print(f"  loaded {scope} {year} {stem}", flush=True)
    if missing:
        raise FileNotFoundError("missing stage1 XGB feature files:\n" + "\n".join(missing[:60]))
    features = pd.concat(parts, axis=1, join="inner", copy=False).sort_index()
    features = features.astype(np.float32, copy=False)
    if features.empty:
        raise ValueError(f"{scope} {year} features are empty")
    return features


def _load_targets(start: str, end: str, *, horizon: int) -> pd.Series:
    adapter = MatrixAdapter(code_style="ricequant")
    close = adapter.get_matrix(ADJ_CLOSE, start=start, end=end, warn_stale=False)
    close.index = pd.to_datetime(close.index)
    close = close.sort_index().sort_index(axis=1)
    forward_returns = close.shift(-(horizon + 1)) / close.shift(-1) - 1.0
    target = base._cs_zscore_target(forward_returns)
    series = target.stack(dropna=True).astype(np.float32)
    series.index = series.index.set_names(["date", "order_book_id"])
    series.name = "target"
    return series


def _align_features_target(features: pd.DataFrame, target_all: pd.Series) -> tuple[pd.DataFrame, pd.Series]:
    target = target_all.reindex(features.index)
    valid = target.notna()
    features = features.loc[valid]
    target = target.loc[valid]
    finite = np.isfinite(features.to_numpy(dtype=np.float32, copy=False)).all(axis=1)
    if not bool(finite.all()):
        features = features.iloc[finite]
        target = target.iloc[finite]
    return features, target.astype(np.float32, copy=False)


def _unique_dates(index: pd.MultiIndex) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(index.get_level_values("date").unique()).sort_values()


def _split_fit_valid(dates: pd.DatetimeIndex, valid_tail_dates: int) -> tuple[pd.DatetimeIndex, pd.DatetimeIndex]:
    if len(dates) <= max(2, valid_tail_dates):
        split = max(1, int(len(dates) * 0.67))
        fit_dates = dates[:split]
        valid_dates = dates[split:] if split < len(dates) else dates[-1:]
        return fit_dates, valid_dates
    return dates[:-valid_tail_dates], dates[-valid_tail_dates:]


def _row_positions_for_dates(index: pd.MultiIndex, dates: pd.DatetimeIndex) -> np.ndarray:
    date_values = index.get_level_values("date")
    return np.flatnonzero(date_values.isin(dates))


def _maybe_sample(pos: np.ndarray, max_samples: int, seed: int) -> np.ndarray:
    if max_samples > 0 and len(pos) > max_samples:
        rng = np.random.default_rng(seed)
        return np.sort(rng.choice(pos, size=max_samples, replace=False))
    return pos


def _make_dmatrix(
    features: pd.DataFrame,
    target: pd.Series | None,
    pos: np.ndarray,
    feature_names: list[str],
    *,
    ref: xgb.QuantileDMatrix | None = None,
) -> xgb.QuantileDMatrix:
    x_arr = np.ascontiguousarray(features.iloc[pos].to_numpy(dtype=np.float32, copy=False))
    if target is None:
        return xgb.QuantileDMatrix(x_arr, feature_names=feature_names, ref=ref)
    y_arr = np.ascontiguousarray(target.iloc[pos].to_numpy(dtype=np.float32, copy=False))
    return xgb.QuantileDMatrix(x_arr, label=y_arr, feature_names=feature_names, ref=ref)


def _train_booster(
    features: pd.DataFrame,
    target: pd.Series,
    fit_dates: pd.DatetimeIndex,
    valid_dates: pd.DatetimeIndex,
    args: argparse.Namespace,
    *,
    seed_offset: int,
) -> tuple[xgb.Booster, dict]:
    feature_names = [str(c) for c in features.columns]
    fit_pos = _maybe_sample(
        _row_positions_for_dates(features.index, fit_dates),
        int(args.max_train_samples),
        int(args.seed) + seed_offset,
    )
    valid_pos = _maybe_sample(
        _row_positions_for_dates(features.index, valid_dates),
        int(args.max_valid_samples),
        int(args.seed) + seed_offset + 1000,
    )
    dtrain = _make_dmatrix(features, target, fit_pos, feature_names)
    dvalid = _make_dmatrix(features, target, valid_pos, feature_names, ref=dtrain)
    params = {
        "objective": "reg:squarederror",
        "tree_method": str(args.tree_method),
        "eta": float(args.learning_rate),
        "max_depth": int(args.max_depth),
        "min_child_weight": float(args.min_child_weight),
        "subsample": float(args.subsample),
        "colsample_bytree": float(args.colsample_bytree),
        "alpha": float(args.reg_alpha),
        "lambda": float(args.reg_lambda),
        "eval_metric": str(args.eval_metric),
        "nthread": int(args.n_jobs),
        "seed": int(args.seed) + seed_offset,
        "verbosity": 1,
    }
    booster = xgb.train(
        params,
        dtrain,
        num_boost_round=int(args.num_boost_round),
        evals=[(dtrain, "train"), (dvalid, "valid")],
        early_stopping_rounds=int(args.early_stopping_rounds),
        verbose_eval=int(args.verbose_eval) if int(args.verbose_eval) > 0 else False,
    )
    meta = {
        "train_samples": int(len(fit_pos)),
        "valid_samples": int(len(valid_pos)),
        "best_iteration": int(booster.best_iteration),
    }
    if getattr(booster, "best_score", None) is not None:
        meta["best_score"] = float(booster.best_score)
    del dtrain, dvalid
    gc.collect()
    return booster, meta


def _predict_series(
    booster: xgb.Booster,
    features: pd.DataFrame,
    *,
    batch_rows: int,
) -> pd.Series:
    feature_names = [str(c) for c in features.columns]
    best_iteration = int(getattr(booster, "best_iteration", 0))
    pieces: list[pd.Series] = []
    for start in range(0, len(features), batch_rows):
        stop = min(start + batch_rows, len(features))
        pos = np.arange(start, stop)
        dmat = _make_dmatrix(features, None, pos, feature_names)
        pred = booster.predict(dmat, iteration_range=(0, best_iteration + 1))
        pieces.append(pd.Series(pred.astype(np.float32), index=features.index[start:stop]))
        del dmat
    return pd.concat(pieces).sort_index()


def _date_folds(dates: pd.DatetimeIndex, n_folds: int) -> list[pd.DatetimeIndex]:
    chunks = np.array_split(np.arange(len(dates)), n_folds)
    return [dates[chunk] for chunk in chunks if len(chunk)]


def _train_xgb1_oof(
    year: int,
    features: pd.DataFrame,
    target: pd.Series,
    args: argparse.Namespace,
) -> tuple[pd.Series, xgb.Booster, dict]:
    dates = _unique_dates(features.index)
    oof = pd.Series(index=features.index, dtype=np.float32)
    fold_meta: list[dict] = []
    for fold_id, fold_dates in enumerate(_date_folds(dates, int(args.xgb1_oof_folds))):
        train_dates = pd.DatetimeIndex([dt for dt in dates if dt not in set(fold_dates)])
        fit_dates, valid_dates = _split_fit_valid(train_dates, int(args.valid_tail_dates))
        print(f"year {year}: train xgb1 fold {fold_id + 1}/{args.xgb1_oof_folds}", flush=True)
        booster, meta = _train_booster(
            features,
            target,
            fit_dates,
            valid_dates,
            args,
            seed_offset=year * 10 + fold_id,
        )
        fold_pos = _row_positions_for_dates(features.index, fold_dates)
        pred = _predict_series(booster, features.iloc[fold_pos], batch_rows=int(args.predict_batch_rows))
        oof.loc[pred.index] = pred
        meta.update(
            {
                "fold": fold_id,
                "predict_dates": [str(fold_dates.min().date()), str(fold_dates.max().date())],
                "fit_dates": [str(fit_dates.min().date()), str(fit_dates.max().date())],
                "valid_dates": [str(valid_dates.min().date()), str(valid_dates.max().date())],
            }
        )
        fold_meta.append(meta)
        del booster, pred
        gc.collect()
    fit_dates, valid_dates = _split_fit_valid(dates, int(args.valid_tail_dates))
    print(f"year {year}: train xgb1 final", flush=True)
    final_booster, final_meta = _train_booster(
        features,
        target,
        fit_dates,
        valid_dates,
        args,
        seed_offset=year * 10 + 99,
    )
    if oof.isna().any():
        raise ValueError(f"year {year}: xgb1 OOF score has missing rows")
    return oof.astype(np.float32), final_booster, {"folds": fold_meta, "final": final_meta}


def _feedback_features(xgb1_score: pd.Series, index: pd.MultiIndex) -> pd.DataFrame:
    wide = xgb1_score.unstack("order_book_id").sort_index()
    feedback_frames: dict[str, pd.DataFrame] = {"xgb1_score": wide}
    for window in ROLLING_WINDOWS:
        feedback_frames[f"xgb1_score_avg{window}"] = wide.rolling(window, min_periods=2).mean()
        feedback_frames[f"xgb1_score_std{window}"] = wide.rolling(window, min_periods=2).std()
    parts: list[pd.Series] = []
    for name, frame in feedback_frames.items():
        z = base._cs_robust_zscore(frame)
        series = z.stack(dropna=False).astype(np.float32)
        series.index = series.index.set_names(["date", "order_book_id"])
        parts.append(series.reindex(index).rename(name))
    out = pd.concat(parts, axis=1)
    return out.fillna(0.0).astype(np.float32, copy=False)


def _importance_frame(booster: xgb.Booster, feature_names: list[str]) -> pd.DataFrame:
    rows: list[dict] = []
    for kind in ("gain", "weight", "cover"):
        scores = booster.get_score(importance_type=kind)
        for feature, value in scores.items():
            rows.append({"feature": feature, "importance_type": kind, "importance": float(value)})
    if not rows:
        return pd.DataFrame(columns=["feature", "importance_type", "importance"])
    order = {name: i for i, name in enumerate(feature_names)}
    frame = pd.DataFrame(rows)
    frame["feature_order"] = frame["feature"].map(order).fillna(10**9).astype(int)
    return frame.sort_values(["importance_type", "importance"], ascending=[True, False]).drop(columns=["feature_order"])


def _oos_train_years(year: int, all_years: list[int], history_years: int) -> list[int]:
    candidates = [candidate for candidate in all_years if candidate <= year]
    if history_years > 0:
        candidates = [candidate for candidate in candidates if candidate >= year - history_years + 1]
    if not candidates:
        return [year]
    return candidates


def _load_oos_training_features(year: int, all_years: list[int], args: argparse.Namespace) -> tuple[pd.DataFrame, list[int]]:
    train_years = _oos_train_years(year, all_years, int(args.train_history_years))
    frames = []
    for train_year in train_years:
        frames.append(_load_stage1_long_features(train_year, scope="oos", feature_mode=str(args.feature_mode)))
    features = pd.concat(frames, axis=0, copy=False).sort_index()
    if features.index.has_duplicates:
        features = features.groupby(level=[0, 1]).last()
    return features.astype(np.float32, copy=False), train_years


def _expected_xgb1_feature_count(feature_mode: str) -> int:
    if feature_mode == "score_only":
        return len(DATASETS) * NUM_SEEDS
    if feature_mode == "score_variance":
        return len(DATASETS) * NUM_SEEDS * 2
    if feature_mode == "score_weak":
        return len(DATASETS) * NUM_SEEDS * (1 + len(WEAK_COLS))
    if feature_mode == "score_variance_weak":
        return len(DATASETS) * NUM_SEEDS * (2 + len(WEAK_COLS))
    raise ValueError(f"unknown feature_mode: {feature_mode}")


def _existing_year_matches(meta: dict, year: int, train_years: list[int], args: argparse.Namespace) -> bool:
    expected = {
        "year": int(year),
        "feature_mode": str(args.feature_mode),
        "target_horizon": int(args.target_horizon),
        "train_years": [int(y) for y in train_years],
        "feature_count_xgb1": _expected_xgb1_feature_count(str(args.feature_mode)),
    }
    for key, value in expected.items():
        if meta.get(key) != value:
            print(
                f"year {year}: existing artifact stale for {key}: "
                f"got={meta.get(key)!r}, expected={value!r}",
                flush=True,
            )
            return False
    return True


def _train_predict_year(
    year: int,
    target_all: pd.Series,
    args: argparse.Namespace,
    *,
    all_years: list[int],
) -> tuple[pd.DataFrame, dict]:
    ckpt_dir = CHECKPOINT_ROOT / str(year)
    out_dir = YEARLY_ROOT / str(year)
    score_path = out_dir / "score.parquet"
    manifest_path = out_dir / "manifest.json"
    required_existing = (
        score_path,
        manifest_path,
        out_dir / "feature_importance_stage1.parquet",
        out_dir / "feature_importance_stage2.parquet",
        ckpt_dir / "xgb_stage1.json",
        ckpt_dir / "xgb_stage2.json",
    )
    if bool(getattr(args, "resume_existing", False)) and all(path.exists() for path in required_existing):
        expected_train_years = _oos_train_years(year, all_years, int(args.train_history_years))
        meta = json.loads(manifest_path.read_text(encoding="utf-8"))
        if _existing_year_matches(meta, year, expected_train_years, args):
            print(f"year {year}: resume existing yearly score/checkpoints", flush=True)
            score = pd.read_parquet(score_path)
            score.index = pd.to_datetime(score.index)
            return score.sort_index().sort_index(axis=1), meta

    print(f"year {year}: load OOS weak feature table", flush=True)
    oos_features, train_years = _load_oos_training_features(year, all_years, args)
    oos_features, oos_target = _align_features_target(oos_features, target_all)
    print(
        f"year {year}: OOS train_years={train_years}, rows={len(oos_features):,}, features={oos_features.shape[1]}",
        flush=True,
    )

    oof_xgb1_score, xgb1_final, xgb1_meta = _train_xgb1_oof(year, oos_features, oos_target, args)
    feedback = _feedback_features(oof_xgb1_score, oos_features.index)
    xgb2_features = pd.concat([oos_features, feedback], axis=1, copy=False).astype(np.float32, copy=False)
    del oof_xgb1_score, feedback, oos_features
    gc.collect()

    dates = _unique_dates(xgb2_features.index)
    fit_dates, valid_dates = _split_fit_valid(dates, int(args.valid_tail_dates))
    print(f"year {year}: train xgb2", flush=True)
    xgb2, xgb2_meta = _train_booster(
        xgb2_features,
        oos_target.reindex(xgb2_features.index),
        fit_dates,
        valid_dates,
        args,
        seed_offset=year * 10 + 199,
    )
    xgb2_feature_names = [str(c) for c in xgb2_features.columns]
    del xgb2_features, oos_target
    gc.collect()

    print(f"year {year}: load serving weak feature table", flush=True)
    serving_features = _load_stage1_long_features(year, scope="serving", feature_mode=str(args.feature_mode))
    print(f"year {year}: serving rows={len(serving_features):,}, features={serving_features.shape[1]}", flush=True)
    xgb1_serving_score = _predict_series(xgb1_final, serving_features, batch_rows=int(args.predict_batch_rows))
    serving_feedback = _feedback_features(xgb1_serving_score, serving_features.index)
    xgb2_serving_features = pd.concat([serving_features, serving_feedback], axis=1, copy=False).astype(np.float32, copy=False)
    del serving_features, serving_feedback, xgb1_serving_score
    gc.collect()

    xgb2_pred = _predict_series(xgb2, xgb2_serving_features, batch_rows=int(args.predict_batch_rows))
    score = xgb2_pred.unstack("order_book_id").sort_index().rank(axis=1, pct=True)
    score.index = pd.to_datetime(score.index)

    ckpt_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    xgb1_final.save_model(str(ckpt_dir / "xgb_stage1.json"))
    xgb2.save_model(str(ckpt_dir / "xgb_stage2.json"))
    score.to_parquet(out_dir / "score.parquet")
    _importance_frame(xgb1_final, [str(c) for c in xgb2_serving_features.columns if not str(c).startswith("xgb1_score")]).to_parquet(
        out_dir / "feature_importance_stage1.parquet"
    )
    _importance_frame(xgb2, xgb2_feature_names).to_parquet(out_dir / "feature_importance_stage2.parquet")
    meta = {
        "year": year,
        "mode": f"{args.feature_mode}_oos_to_serving",
        "feature_mode": str(args.feature_mode),
        "feature_count_xgb1": int(xgb2_feature_names.index("xgb1_score")) if "xgb1_score" in xgb2_feature_names else len(xgb2_feature_names),
        "feature_count_xgb2": len(xgb2_feature_names),
        "target_horizon": int(args.target_horizon),
        "train_years": train_years,
        "serving_dates": [str(score.index.min().date()), str(score.index.max().date())],
        "xgb1": xgb1_meta,
        "xgb2": xgb2_meta,
    }
    (out_dir / "manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    del xgb1_final, xgb2, xgb2_serving_features, xgb2_pred
    gc.collect()
    return score, meta


def _params(start: str, end: str) -> dict:
    params_path = BASELINE_DIR / "intraday_mean" / "params.json"
    params = json.loads(params_path.read_text(encoding="utf-8"))
    params["start"] = start
    params["end"] = end
    params["write_processed_score"] = True
    return params


@contextmanager
def _limited_group_backtest_workers(max_workers: int):
    import quant_core.factor.rqalpha_group_backtest as group_backtest

    original = group_backtest.run_factor_group_backtests

    def wrapped(*args, **kwargs):
        kwargs.setdefault("max_workers", int(max_workers))
        return original(*args, **kwargs)

    group_backtest.run_factor_group_backtests = wrapped
    try:
        yield
    finally:
        group_backtest.run_factor_group_backtests = original


def _summarize_backtest(name: str, out_dir: Path) -> dict:
    summary = pd.read_parquet(out_dir / "summary.parquet").iloc[0].to_dict()
    groups = pd.read_parquet(out_dir / "group_summary.parquet")
    summary["candidate"] = name
    for group in ("G1", "G19", "G20"):
        hit = groups.loc[groups["group"] == group, "cumulative_return"]
        summary[f"{group.lower()}_cumulative_return"] = float(hit.iloc[0]) if len(hit) else np.nan
    summary["g20_minus_g19"] = summary["g20_cumulative_return"] - summary["g19_cumulative_return"]
    return summary


def _run_backtest_at(
    name: str,
    score: pd.DataFrame,
    out_dir: Path,
    *,
    write_charts: bool,
    backtest_workers: int,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    score_path = out_dir / "score.parquet"
    score.to_parquet(score_path)
    params = _params(str(score.index.min().date()), str(score.index.max().date()))
    with _limited_group_backtest_workers(backtest_workers):
        run_score_backtest(score_path, out_dir, params, write_legacy=True, write_charts=write_charts)
    return _summarize_backtest(name, out_dir)


def _run_backtest(name: str, score: pd.DataFrame, *, write_charts: bool, backtest_workers: int) -> dict:
    return _run_backtest_at(
        name,
        score,
        OUT_ROOT / name,
        write_charts=write_charts,
        backtest_workers=backtest_workers,
    )


def _subset_score(path: Path, years: list[int], columns: pd.Index | None = None) -> pd.DataFrame:
    score = pd.read_parquet(path)
    score.index = pd.to_datetime(score.index)
    score = score.loc[score.index.year.isin(years)].sort_index().sort_index(axis=1)
    if columns is not None:
        score = score.reindex(columns=columns)
    return score


def _append_existing_summary(rows: list[dict], name: str, out_dir: Path) -> None:
    summary_path = out_dir / "summary.parquet"
    if not summary_path.exists():
        return
    rows.append(_summarize_backtest(name, out_dir))


def _resolve_v3_score_path(path_arg: str | None) -> Path:
    candidates = [Path(path_arg)] if path_arg else [V3_SCORE_PATH, V3_MATRIX_PATH]
    for path in candidates:
        if path.exists():
            return path
    raise FileNotFoundError("remote_hy_scores_v3 score not found in " + ", ".join(str(path) for path in candidates))


def _load_v3_score(dates: pd.DatetimeIndex, columns: pd.Index, path_arg: str | None) -> tuple[pd.DataFrame, Path]:
    path = _resolve_v3_score_path(path_arg)
    score = pd.read_parquet(path)
    if isinstance(score.index, pd.MultiIndex):
        if "ann_date" in score.index.names:
            score = score.reset_index(level="ann_date", drop=True)
        else:
            score = score.reset_index(level=0, drop=True)
        score = score[~score.index.duplicated(keep="last")]
    score.index = pd.to_datetime(score.index)
    score = score.sort_index()
    score.columns = [_to_rq_symbol(str(col)) for col in score.columns]
    score = score.loc[:, ~pd.Index(score.columns).duplicated(keep="last")]
    common_dates = pd.DatetimeIndex(dates).intersection(score.index).sort_values()
    score = score.reindex(index=common_dates, columns=columns).sort_index()
    if score.empty or int(score.notna().sum().sum()) == 0:
        raise ValueError(f"remote_hy_scores_v3 has no overlap with XGB score dates/columns: {path}")
    return score, path


def _ensure_v3_backtest(
    v3_score: pd.DataFrame,
    years: list[int],
    args: argparse.Namespace,
    *,
    source_path: Path,
) -> tuple[str, Path, dict]:
    start = str(v3_score.index.min().date()).replace("-", "")
    end = str(v3_score.index.max().date()).replace("-", "")
    name = f"remote_hy_scores_v3_{min(years)}_{max(years)}"
    out_dir = ROUND_DIR / "results" / f"v3_standard_backtest_{start}_{end}"
    required = [out_dir / "summary.parquet", out_dir / "group_summary.parquet", out_dir / "long_nav.parquet"]
    if all(path.exists() for path in required):
        return name, out_dir, _summarize_backtest(name, out_dir)
    summary = _run_backtest_at(
        name,
        v3_score,
        out_dir,
        write_charts=not args.no_charts,
        backtest_workers=int(args.backtest_workers),
    )
    meta = {
        "candidate": name,
        "source_path": str(source_path),
        "start": str(v3_score.index.min().date()),
        "end": str(v3_score.index.max().date()),
        "dates": int(len(v3_score.index)),
        "symbols": int(v3_score.shape[1]),
    }
    (out_dir / "v3_source_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return name, out_dir, summary


def _plot_compare(candidates: dict[str, Path]) -> None:
    for col, filename, title in [
        ("long_nav", "compare_long_nav.png", "Long absolute NAV"),
        ("long_relative_nav", "compare_long_relative_nav.png", "Long relative NAV"),
    ]:
        fig, ax = plt.subplots(figsize=(11, 5), dpi=160)
        for name, path in candidates.items():
            nav_path = path / "long_nav.parquet"
            if not nav_path.exists():
                continue
            nav = pd.read_parquet(nav_path)
            nav.index = pd.to_datetime(nav.index)
            if col not in nav.columns:
                continue
            series = nav[col].dropna().astype(float)
            if series.empty:
                continue
            ax.plot(series.index, series / series.iloc[0], label=name)
        ax.set_title(title)
        ax.grid(True, alpha=0.25)
        ax.legend()
        fig.tight_layout()
        fig.savefig(OUT_ROOT / filename)
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 5), dpi=160)
    for name, path in candidates.items():
        group_path = path / "group_summary.parquet"
        if not group_path.exists():
            continue
        groups = pd.read_parquet(group_path)
        x = np.arange(len(groups))
        ax.plot(x + 1, groups["cumulative_return"].astype(float), marker="o", linewidth=1.2, label=name)
    ax.set_title("Group cumulative return")
    ax.set_xlabel("Group")
    ax.grid(True, alpha=0.25)
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT_ROOT / "compare_group_cumulative_return.png")
    plt.close(fig)


def _run_all_backtests(xgb_score: pd.DataFrame, years: list[int], args: argparse.Namespace) -> pd.DataFrame:
    rows: list[dict] = []
    candidates_for_charts: dict[str, Path] = {}
    xgb_score = xgb_score.sort_index().sort_index(axis=1)
    v3_score, v3_source_path = _load_v3_score(
        pd.DatetimeIndex(xgb_score.index),
        xgb_score.columns,
        args.v3_score_path,
    )
    common_dates = pd.DatetimeIndex(xgb_score.index).intersection(v3_score.index).sort_values()
    if len(common_dates) == 0:
        raise ValueError("XGB score and remote_hy_scores_v3 have no common dates")
    if len(common_dates) < len(xgb_score.index):
        print(
            f"restrict backtest dates to XGB/v3 intersection: {len(common_dates)}/{len(xgb_score.index)} dates",
            flush=True,
        )
    xgb_score = xgb_score.loc[common_dates]
    v3_score = v3_score.loc[common_dates]

    xgb_name = f"{args.run_name}_oos_serving_{min(years)}_{max(years)}"
    rows.append(
        _run_backtest(
            xgb_name,
            xgb_score,
            write_charts=not args.no_charts,
            backtest_workers=int(args.backtest_workers),
        )
    )
    candidates_for_charts[xgb_name] = OUT_ROOT / xgb_name

    v3_name, v3_dir, v3_summary = _ensure_v3_backtest(
        v3_score,
        years,
        args,
        source_path=v3_source_path,
    )
    rows.append(v3_summary)
    candidates_for_charts[v3_name] = v3_dir

    factorvae_path = MODEL_DIR / "score.parquet"
    if not args.xgb_only and factorvae_path.exists():
        factorvae = _subset_score(factorvae_path, years, xgb_score.columns).reindex(index=common_dates)
        fv_name = f"factorvae_current_fixed20_{min(years)}_{max(years)}"
        rows.append(
            _run_backtest(
                fv_name,
                factorvae,
                write_charts=not args.no_charts,
                backtest_workers=int(args.backtest_workers),
            )
        )
        candidates_for_charts[fv_name] = OUT_ROOT / fv_name

    stage1_path = BASELINE_DIR / "equal_rank3" / "score.parquet"
    if not args.xgb_only and stage1_path.exists():
        stage1 = _subset_score(stage1_path, years, xgb_score.columns).reindex(index=common_dates)
        st_name = f"stage1_equal_rank3_fixed20_{min(years)}_{max(years)}"
        rows.append(
            _run_backtest(
                st_name,
                stage1,
                write_charts=not args.no_charts,
                backtest_workers=int(args.backtest_workers),
            )
        )
        candidates_for_charts[st_name] = OUT_ROOT / st_name

    summary = pd.DataFrame(rows)
    summary.to_csv(OUT_ROOT / f"{args.run_name}_backtest_summary.csv", index=False)
    if not args.no_charts:
        _plot_compare(candidates_for_charts)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--years", default="2018-2020")
    parser.add_argument("--num-boost-round", type=int, default=2000)
    parser.add_argument("--early-stopping-rounds", type=int, default=40)
    parser.add_argument("--learning-rate", type=float, default=0.1)
    parser.add_argument("--max-depth", type=int, default=9)
    parser.add_argument("--min-child-weight", type=float, default=93.0)
    parser.add_argument("--subsample", type=float, default=0.8)
    parser.add_argument("--colsample-bytree", type=float, default=0.7)
    parser.add_argument("--reg-alpha", type=float, default=0.0)
    parser.add_argument("--reg-lambda", type=float, default=200.0)
    parser.add_argument("--eval-metric", default="rmse")
    parser.add_argument("--tree-method", default="hist")
    parser.add_argument("--valid-tail-dates", type=int, default=60)
    parser.add_argument("--target-horizon", type=int, default=20)
    parser.add_argument("--train-history-years", type=int, default=1)
    parser.add_argument("--xgb1-oof-folds", type=int, default=3)
    parser.add_argument("--max-train-samples", type=int, default=0)
    parser.add_argument("--max-valid-samples", type=int, default=0)
    parser.add_argument("--n-jobs", type=int, default=4)
    parser.add_argument("--seed", type=int, default=48)
    parser.add_argument("--predict-batch-rows", type=int, default=200_000)
    parser.add_argument("--verbose-eval", type=int, default=50)
    parser.add_argument("--backtest-workers", type=int, default=3)
    parser.add_argument("--backtest-only", action="store_true")
    parser.add_argument("--xgb-only", action="store_true")
    parser.add_argument("--feature-mode", choices=sorted(FEATURE_MODES), default="score_variance_weak")
    parser.add_argument("--run-name", default=None)
    parser.add_argument("--v3-score-path", default=None)
    parser.add_argument("--output-root", default=None)
    parser.add_argument("--no-backtest", action="store_true")
    parser.add_argument("--no-charts", action="store_true")
    parser.add_argument("--resume-existing", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()
    if args.run_name is None:
        args.run_name = "xgb2_weak" if args.feature_mode == "score_variance_weak" else f"xgb2_{args.feature_mode}"

    years = base._parse_years(args.years)
    if args.output_root:
        _set_output_root(Path(args.output_root))
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    xgb_score_path = OUT_ROOT / f"{args.run_name}_score.parquet"
    if args.backtest_only:
        if not xgb_score_path.exists():
            raise FileNotFoundError(xgb_score_path)
        xgb_score = _subset_score(xgb_score_path, years)
    else:
        target_all = _load_targets(
            f"{min(years) - 1}-01-01",
            f"{max(years) + 1}-03-31",
            horizon=int(args.target_horizon),
        )

        pieces: list[pd.DataFrame] = []
        year_meta: dict[str, dict] = {}
        for year in years:
            score, meta = _train_predict_year(year, target_all, args, all_years=years)
            pieces.append(score)
            year_meta[str(year)] = meta

        xgb_score = pd.concat(pieces).sort_index()
        xgb_score.to_parquet(xgb_score_path)
        config = {
            "years": years,
            "feature_mode": str(args.feature_mode),
            "feature_set": "feature_mode controls score/variance/weak inputs; XGB-2 adds xgb1_score and rolling mean/std over 5/10/20",
            "target": f"cs_zscore_clip(adj_close[T+{int(args.target_horizon) + 1}] / adj_close[T+1] - 1)",
            "params": vars(args),
            "year_meta": year_meta,
        }
        (OUT_ROOT / f"{args.run_name}_config.json").write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.no_backtest:
        print(f"score_output {xgb_score_path}", flush=True)
        return

    summary = _run_all_backtests(xgb_score, years, args)
    print(summary.to_string(index=False), flush=True)
    print("output", OUT_ROOT, flush=True)


if __name__ == "__main__":
    main()
