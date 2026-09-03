from __future__ import annotations

import argparse
import gc
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import xgboost as xgb

import run_stage2_xgb_diagnostic as base
from quant_core.data.matrix import MatrixAdapter
from quant_core.factor.backtest import run_score_backtest


ROUND_DIR = base.ROUND_DIR
MODEL_DIR = base.MODEL_DIR
BASELINE_DIR = base.BASELINE_DIR
STAGE1_OOS_DIR = ROUND_DIR / "results/stage1_oos"
STAGE1_SERVING_DIR = ROUND_DIR / "results/stage1_serving"
V3_DIR = ROUND_DIR / "results/v3_standard_backtest_2018_2020"
OUT_ROOT = ROUND_DIR / "results/stage2_xgb_full_oos_serving_2018_2020"
CHECKPOINT_ROOT = OUT_ROOT / "checkpoints"
YEARLY_ROOT = OUT_ROOT / "yearly"
DATASETS = base.DATASETS
ROLLING_WINDOWS = base.ROLLING_WINDOWS
ADJ_CLOSE = "ricequant_cn_eq_stock_quote_1d_close_adj"


def _load_stage1_feature_frames(scope_dir: Path, year: int) -> dict[str, pd.DataFrame]:
    raw: dict[str, pd.DataFrame] = {}
    missing: list[str] = []
    for dataset in DATASETS:
        for seed in range(5):
            stem = f"{dataset}_seed{seed}"
            score_path = scope_dir / dataset / str(year) / f"seed_{seed}_score.parquet"
            variance_path = scope_dir / dataset / str(year) / f"seed_{seed}_variance.parquet"
            if not score_path.exists():
                missing.append(str(score_path))
                continue
            if not variance_path.exists():
                missing.append(str(variance_path))
                continue
            score = pd.read_parquet(score_path).sort_index().sort_index(axis=1)
            variance = pd.read_parquet(variance_path).sort_index().sort_index(axis=1)
            score.index = pd.to_datetime(score.index)
            variance.index = pd.to_datetime(variance.index)
            raw[f"{stem}_score_rank"] = base._row_rank(score)
            variance_log = np.log1p(variance.clip(lower=0.0))
            raw[f"{stem}_variance_log"] = variance_log
    if missing:
        raise FileNotFoundError("missing stage1 score/variance files:\n" + "\n".join(missing[:40]))
    aligned = base._align_frames(raw)
    return {name: base._cs_robust_zscore(frame) for name, frame in aligned.items()}


def _load_targets(start: str, end: str) -> pd.DataFrame:
    adapter = MatrixAdapter(code_style="ricequant")
    close = adapter.get_matrix(ADJ_CLOSE, start=start, end=end, warn_stale=False)
    close.index = pd.to_datetime(close.index)
    close = close.sort_index().sort_index(axis=1)
    forward_returns = close.shift(-21) / close.shift(-1) - 1.0
    return base._cs_zscore_target(forward_returns)


def _align_feature_target(
    features: dict[str, pd.DataFrame],
    target: pd.DataFrame,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    all_frames = base._align_frames({**features, "target": target})
    target_aligned = all_frames.pop("target")
    return all_frames, target_aligned


def _split_fit_valid(dates: pd.DatetimeIndex, valid_tail_dates: int) -> tuple[pd.DatetimeIndex, pd.DatetimeIndex]:
    if len(dates) <= max(2, valid_tail_dates):
        split = max(1, int(len(dates) * 0.67))
        fit_dates = dates[:split]
        valid_dates = dates[split:] if split < len(dates) else dates[-1:]
        return fit_dates, valid_dates
    return dates[:-valid_tail_dates], dates[-valid_tail_dates:]


def _feature_names(features: dict[str, pd.DataFrame]) -> list[str]:
    return list(features.keys())


def _train_booster_named(
    features: dict[str, pd.DataFrame],
    target: pd.DataFrame,
    fit_dates: pd.DatetimeIndex,
    valid_dates: pd.DatetimeIndex,
    args: argparse.Namespace,
    seed_offset: int,
) -> tuple[xgb.Booster, dict[str, int]]:
    x_train, y_train, _, _ = base._flatten_for_dates(
        features,
        target,
        fit_dates,
        max_samples=int(args.max_train_samples),
        seed=int(args.seed) + seed_offset,
    )
    x_valid, y_valid, _, _ = base._flatten_for_dates(
        features,
        target,
        valid_dates,
        max_samples=int(args.max_valid_samples),
        seed=int(args.seed) + seed_offset + 1000,
    )
    names = _feature_names(features)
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
    }
    dtrain = xgb.DMatrix(x_train, label=y_train, feature_names=names)
    dvalid = xgb.DMatrix(x_valid, label=y_valid, feature_names=names)
    booster = xgb.train(
        params,
        dtrain,
        num_boost_round=int(args.num_boost_round),
        evals=[(dtrain, "train"), (dvalid, "valid")],
        early_stopping_rounds=int(args.early_stopping_rounds),
        verbose_eval=int(args.verbose_eval) if int(args.verbose_eval) > 0 else False,
    )
    meta = {
        "train_samples": int(len(y_train)),
        "valid_samples": int(len(y_valid)),
        "best_iteration": int(booster.best_iteration),
    }
    if getattr(booster, "best_score", None) is not None:
        meta["best_score"] = float(booster.best_score)
    return booster, meta


def _predict_rank(
    booster: xgb.Booster,
    features: dict[str, pd.DataFrame],
    dates: pd.DatetimeIndex,
    columns: pd.Index,
    batch_dates: int,
) -> pd.DataFrame:
    names = _feature_names(features)
    rows: list[pd.DataFrame] = []
    best_iteration = int(getattr(booster, "best_iteration", 0))
    for start in range(0, len(dates), batch_dates):
        chunk_dates = dates[start:start + batch_dates]
        arrays = [features[name].loc[chunk_dates, columns].to_numpy(dtype=np.float32) for name in names]
        x3 = np.stack(arrays, axis=-1)
        flat = x3.reshape(-1, x3.shape[-1])
        pred = booster.predict(
            xgb.DMatrix(flat, feature_names=names),
            iteration_range=(0, best_iteration + 1),
        )
        rows.append(pd.DataFrame(pred.reshape(len(chunk_dates), len(columns)), index=chunk_dates, columns=columns))
    score = pd.concat(rows).sort_index()
    return score.rank(axis=1, pct=True)


def _date_folds(dates: pd.DatetimeIndex, n_folds: int) -> list[pd.DatetimeIndex]:
    chunks = np.array_split(np.arange(len(dates)), n_folds)
    return [dates[chunk] for chunk in chunks if len(chunk)]


def _train_xgb1_oof(
    year: int,
    features: dict[str, pd.DataFrame],
    target: pd.DataFrame,
    args: argparse.Namespace,
) -> tuple[pd.DataFrame, xgb.Booster, dict]:
    dates = target.index
    columns = target.columns
    folds = _date_folds(dates, int(args.xgb1_oof_folds))
    oof_parts: list[pd.DataFrame] = []
    fold_meta: list[dict] = []
    for fold_id, fold_dates in enumerate(folds):
        train_dates = pd.DatetimeIndex([dt for dt in dates if dt not in set(fold_dates)])
        fit_dates, valid_dates = _split_fit_valid(train_dates, int(args.valid_tail_dates))
        booster, meta = _train_booster_named(
            features,
            target,
            fit_dates,
            valid_dates,
            args,
            seed_offset=year * 10 + fold_id,
        )
        pred = _predict_rank(booster, features, fold_dates, columns, int(args.predict_batch_dates))
        oof_parts.append(pred)
        meta.update(
            {
                "fold": fold_id,
                "predict_dates": [str(fold_dates.min().date()), str(fold_dates.max().date())],
                "fit_dates": [str(fit_dates.min().date()), str(fit_dates.max().date())],
                "valid_dates": [str(valid_dates.min().date()), str(valid_dates.max().date())],
            }
        )
        fold_meta.append(meta)
        del booster
        gc.collect()
    fit_dates, valid_dates = _split_fit_valid(dates, int(args.valid_tail_dates))
    final_booster, final_meta = _train_booster_named(
        features,
        target,
        fit_dates,
        valid_dates,
        args,
        seed_offset=year * 10 + 99,
    )
    oof_score = pd.concat(oof_parts).sort_index().loc[dates, columns]
    return oof_score, final_booster, {"folds": fold_meta, "final": final_meta}


def _add_xgb1_feedback(
    features: dict[str, pd.DataFrame],
    xgb1_score: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    out = {name: frame.loc[xgb1_score.index, xgb1_score.columns] for name, frame in features.items()}
    feedback: dict[str, pd.DataFrame] = {"xgb1_score": xgb1_score}
    for window in ROLLING_WINDOWS:
        feedback[f"xgb1_score_avg{window}"] = xgb1_score.rolling(window, min_periods=2).mean()
        feedback[f"xgb1_score_std{window}"] = xgb1_score.rolling(window, min_periods=2).std()
    out.update({name: base._cs_robust_zscore(frame) for name, frame in feedback.items()})
    return out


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


def _train_predict_year(year: int, target_all: pd.DataFrame, args: argparse.Namespace) -> tuple[pd.DataFrame, dict]:
    print(f"year {year}: load stage1 oos/serving", flush=True)
    oos_features = _load_stage1_feature_frames(STAGE1_OOS_DIR, year)
    serving_features = _load_stage1_feature_frames(STAGE1_SERVING_DIR, year)
    oos_features, oos_target = _align_feature_target(oos_features, target_all)
    serving_features = base._align_frames(serving_features)
    print(
        f"year {year}: oos {oos_target.shape}, serving "
        f"{next(iter(serving_features.values())).shape}, features {len(oos_features)}",
        flush=True,
    )

    oof_xgb1_score, xgb1_final, xgb1_meta = _train_xgb1_oof(year, oos_features, oos_target, args)
    xgb1_serving_score = _predict_rank(
        xgb1_final,
        serving_features,
        next(iter(serving_features.values())).index,
        next(iter(serving_features.values())).columns,
        int(args.predict_batch_dates),
    )
    xgb2_oos_features = _add_xgb1_feedback(oos_features, oof_xgb1_score)
    xgb2_serving_features = _add_xgb1_feedback(serving_features, xgb1_serving_score)
    fit_dates, valid_dates = _split_fit_valid(oos_target.index, int(args.valid_tail_dates))
    xgb2, xgb2_meta = _train_booster_named(
        xgb2_oos_features,
        oos_target,
        fit_dates,
        valid_dates,
        args,
        seed_offset=year * 10 + 199,
    )
    serving_dates = next(iter(xgb2_serving_features.values())).index
    serving_columns = next(iter(xgb2_serving_features.values())).columns
    score = _predict_rank(xgb2, xgb2_serving_features, serving_dates, serving_columns, int(args.predict_batch_dates))

    ckpt_dir = CHECKPOINT_ROOT / str(year)
    out_dir = YEARLY_ROOT / str(year)
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    xgb1_final.save_model(str(ckpt_dir / "xgb_stage1.json"))
    xgb2.save_model(str(ckpt_dir / "xgb_stage2.json"))
    score.to_parquet(out_dir / "score.parquet")
    _importance_frame(xgb1_final, _feature_names(oos_features)).to_parquet(out_dir / "feature_importance_stage1.parquet")
    _importance_frame(xgb2, _feature_names(xgb2_oos_features)).to_parquet(out_dir / "feature_importance_stage2.parquet")
    meta = {
        "year": year,
        "mode": "score_variance_oos_to_serving",
        "oos_dates": [str(oos_target.index.min().date()), str(oos_target.index.max().date())],
        "serving_dates": [str(score.index.min().date()), str(score.index.max().date())],
        "feature_count_xgb1": len(oos_features),
        "feature_count_xgb2": len(xgb2_oos_features),
        "xgb1": xgb1_meta,
        "xgb2": xgb2_meta,
    }
    (out_dir / "manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    del xgb1_final, xgb2
    gc.collect()
    return score, meta


def _params(start: str, end: str) -> dict:
    params_path = BASELINE_DIR / "intraday_mean" / "params.json"
    params = json.loads(params_path.read_text(encoding="utf-8"))
    params["start"] = start
    params["end"] = end
    params["write_processed_score"] = True
    return params


def _run_backtest(name: str, score: pd.DataFrame, *, write_charts: bool) -> dict:
    out_dir = OUT_ROOT / name
    out_dir.mkdir(parents=True, exist_ok=True)
    score_path = out_dir / "score.parquet"
    score.to_parquet(score_path)
    params = _params(str(score.index.min().date()), str(score.index.max().date()))
    run_score_backtest(score_path, out_dir, params, write_legacy=True, write_charts=write_charts)
    summary = pd.read_parquet(out_dir / "summary.parquet").iloc[0].to_dict()
    groups = pd.read_parquet(out_dir / "group_summary.parquet")
    summary["candidate"] = name
    for group in ("G1", "G19", "G20"):
        hit = groups.loc[groups["group"] == group, "cumulative_return"]
        summary[f"{group.lower()}_cumulative_return"] = float(hit.iloc[0]) if len(hit) else np.nan
    summary["g20_minus_g19"] = summary["g20_cumulative_return"] - summary["g19_cumulative_return"]
    return summary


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
    summary = pd.read_parquet(summary_path).iloc[0].to_dict()
    groups_path = out_dir / "group_summary.parquet"
    if groups_path.exists():
        groups = pd.read_parquet(groups_path)
        for group in ("G1", "G19", "G20"):
            hit = groups.loc[groups["group"] == group, "cumulative_return"]
            summary[f"{group.lower()}_cumulative_return"] = float(hit.iloc[0]) if len(hit) else np.nan
        summary["g20_minus_g19"] = summary.get("g20_cumulative_return", np.nan) - summary.get("g19_cumulative_return", np.nan)
    summary["candidate"] = name
    rows.append(summary)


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
    parser.add_argument("--xgb1-oof-folds", type=int, default=3)
    parser.add_argument("--max-train-samples", type=int, default=0)
    parser.add_argument("--max-valid-samples", type=int, default=0)
    parser.add_argument("--n-jobs", type=int, default=10)
    parser.add_argument("--seed", type=int, default=48)
    parser.add_argument("--predict-batch-dates", type=int, default=20)
    parser.add_argument("--verbose-eval", type=int, default=50)
    parser.add_argument("--no-charts", action="store_true")
    args = parser.parse_args()

    years = base._parse_years(args.years)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    target_start = f"{min(years) - 1}-01-01"
    target_end = f"{max(years) + 1}-03-31"
    target_all = _load_targets(target_start, target_end)

    pieces: list[pd.DataFrame] = []
    year_meta: dict[str, dict] = {}
    for year in years:
        score, meta = _train_predict_year(year, target_all, args)
        pieces.append(score)
        year_meta[str(year)] = meta

    xgb_score = pd.concat(pieces).sort_index()
    xgb_score_path = OUT_ROOT / "xgb2_score_variance_score.parquet"
    xgb_score.to_parquet(xgb_score_path)
    config = {
        "years": years,
        "feature_set": "15 score rank features + 15 log variance robust zscore features; weak cache incomplete",
        "target": "cs_zscore_clip(adj_close[T+21] / adj_close[T+1] - 1)",
        "params": vars(args),
        "year_meta": year_meta,
    }
    (OUT_ROOT / "xgb2_score_variance_config.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    rows: list[dict] = []
    candidates_for_charts: dict[str, Path] = {}
    xgb_name = f"xgb2_score_variance_oos_serving_{min(years)}_{max(years)}"
    rows.append(_run_backtest(xgb_name, xgb_score, write_charts=not args.no_charts))
    candidates_for_charts[xgb_name] = OUT_ROOT / xgb_name

    factorvae_path = MODEL_DIR / "score.parquet"
    if factorvae_path.exists():
        factorvae = _subset_score(factorvae_path, years, xgb_score.columns)
        fv_name = f"factorvae_current_fixed20_{min(years)}_{max(years)}"
        rows.append(_run_backtest(fv_name, factorvae, write_charts=not args.no_charts))
        candidates_for_charts[fv_name] = OUT_ROOT / fv_name

    stage1_path = BASELINE_DIR / "equal_rank3" / "score.parquet"
    if stage1_path.exists():
        stage1 = _subset_score(stage1_path, years, xgb_score.columns)
        st_name = f"stage1_equal_rank3_fixed20_{min(years)}_{max(years)}"
        rows.append(_run_backtest(st_name, stage1, write_charts=not args.no_charts))
        candidates_for_charts[st_name] = OUT_ROOT / st_name

    _append_existing_summary(rows, "remote_hy_scores_v3_existing", V3_DIR)
    if (V3_DIR / "long_nav.parquet").exists():
        candidates_for_charts["remote_hy_scores_v3_existing"] = V3_DIR

    summary = pd.DataFrame(rows)
    summary.to_csv(OUT_ROOT / "xgb2_score_variance_backtest_summary.csv", index=False)
    if not args.no_charts:
        _plot_compare(candidates_for_charts)
    print(summary.to_string(index=False), flush=True)
    print("output", OUT_ROOT, flush=True)


if __name__ == "__main__":
    main()
