from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import xgboost as xgb

import run_stage2_xgb_diagnostic as base
from quant_core.factor.backtest import run_score_backtest


ROUND_DIR = base.ROUND_DIR
MODEL_DIR = base.MODEL_DIR
BASELINE_DIR = base.BASELINE_DIR
OUT_ROOT = ROUND_DIR / "results/stage2_xgb_formal_score_validation_2018_2020"
DATASETS = base.DATASETS
ROLLING_WINDOWS = base.ROLLING_WINDOWS


def _make_formal_score_features(seed_scores: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    features: dict[str, pd.DataFrame] = {}
    for dataset in DATASETS:
        for seed in range(5):
            name = f"{dataset}_seed{seed}"
            features[f"{name}_rank"] = base._row_rank(seed_scores[name])
    return {name: base._cs_robust_zscore(frame) for name, frame in features.items()}


def _xgb1_feedback_features(
    formal_features: dict[str, pd.DataFrame],
    xgb1_score: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    features = {name: frame.loc[xgb1_score.index, xgb1_score.columns] for name, frame in formal_features.items()}
    feedback: dict[str, pd.DataFrame] = {"xgb1_score": xgb1_score}
    for window in ROLLING_WINDOWS:
        feedback[f"xgb1_score_avg{window}"] = xgb1_score.rolling(window, min_periods=2).mean()
        feedback[f"xgb1_score_std{window}"] = xgb1_score.rolling(window, min_periods=2).std()
    features.update({name: base._cs_robust_zscore(frame) for name, frame in feedback.items()})
    return features


def _train_predict_xgb2_year(
    year: int,
    dates: pd.DatetimeIndex,
    columns: pd.Index,
    formal_features: dict[str, pd.DataFrame],
    target: pd.DataFrame,
    args: argparse.Namespace,
) -> tuple[pd.DataFrame, dict]:
    pred_dates = dates[dates.year == year]
    train_dates = base._eligible_train_dates(dates, year)
    train_dates = train_dates[train_dates.year < year]
    if len(train_dates) == 0:
        raise ValueError(f"no prior train dates for {year}")

    valid_tail = int(args.valid_tail_dates)
    valid_dates = train_dates[-valid_tail:]
    fit_dates = train_dates[:-valid_tail] if len(train_dates) > valid_tail else train_dates

    x1_train, y1_train, _, _ = base._flatten_for_dates(
        formal_features,
        target,
        fit_dates,
        max_samples=int(args.max_train_samples),
        seed=int(args.seed) + year,
    )
    x1_valid, y1_valid, _, _ = base._flatten_for_dates(
        formal_features,
        target,
        valid_dates,
        max_samples=int(args.max_valid_samples),
        seed=int(args.seed) + year + 1000,
    )
    xgb1 = base._train_booster(x1_train, y1_train, x1_valid, y1_valid, args=args)

    score_dates = valid_dates.append(pred_dates)
    xgb1_score = base._predict_for_dates(
        xgb1,
        formal_features,
        score_dates,
        columns,
        batch_dates=int(args.predict_batch_dates),
    )
    xgb2_features = _xgb1_feedback_features(formal_features, xgb1_score)

    split = max(1, int(len(valid_dates) * float(args.xgb2_fit_fraction)))
    xgb2_fit_dates = valid_dates[:split]
    xgb2_valid_dates = valid_dates[split:] if split < len(valid_dates) else valid_dates[-max(1, len(valid_dates) // 3):]

    x2_train, y2_train, _, _ = base._flatten_for_dates(
        xgb2_features,
        target.loc[xgb1_score.index, xgb1_score.columns],
        xgb2_fit_dates,
        max_samples=int(args.max_train_samples),
        seed=int(args.seed) + year + 2000,
    )
    x2_valid, y2_valid, _, _ = base._flatten_for_dates(
        xgb2_features,
        target.loc[xgb1_score.index, xgb1_score.columns],
        xgb2_valid_dates,
        max_samples=int(args.max_valid_samples),
        seed=int(args.seed) + year + 3000,
    )
    xgb2 = base._train_booster(x2_train, y2_train, x2_valid, y2_valid, args=args)
    score = base._predict_for_dates(
        xgb2,
        xgb2_features,
        pred_dates,
        columns,
        batch_dates=int(args.predict_batch_dates),
    )

    meta = {
        "mode": "two_stage_xgb_formal_score_only",
        "xgb1_features": len(formal_features),
        "xgb2_features": len(xgb2_features),
        "fit_dates": [str(fit_dates.min().date()), str(fit_dates.max().date())],
        "valid_dates": [str(valid_dates.min().date()), str(valid_dates.max().date())],
        "xgb2_fit_dates": [str(xgb2_fit_dates.min().date()), str(xgb2_fit_dates.max().date())],
        "xgb2_valid_dates": [str(xgb2_valid_dates.min().date()), str(xgb2_valid_dates.max().date())],
        "xgb1_best_iteration": int(xgb1.best_iteration),
        "xgb1_best_score": float(xgb1.best_score),
        "xgb2_best_iteration": int(xgb2.best_iteration),
        "xgb2_best_score": float(xgb2.best_score),
        "xgb1_train_samples": int(len(y1_train)),
        "xgb1_valid_samples": int(len(y1_valid)),
        "xgb2_train_samples": int(len(y2_train)),
        "xgb2_valid_samples": int(len(y2_valid)),
    }
    return score, meta


def _run_backtest(name: str, score: pd.DataFrame) -> dict:
    out_dir = OUT_ROOT / name
    out_dir.mkdir(parents=True, exist_ok=True)
    score_path = out_dir / "score.parquet"
    score.to_parquet(score_path)
    params = base._params(str(score.index.min().date()), str(score.index.max().date()))
    run_score_backtest(score_path, out_dir, params, write_legacy=True, write_charts=True)
    summary = pd.read_parquet(out_dir / "summary.parquet").iloc[0].to_dict()
    groups = pd.read_parquet(out_dir / "group_summary.parquet")
    summary["candidate"] = name
    summary["g19_cumulative_return"] = float(groups.loc[groups["group"] == "G19", "cumulative_return"].iloc[0])
    summary["g20_cumulative_return"] = float(groups.loc[groups["group"] == "G20", "cumulative_return"].iloc[0])
    summary["g20_minus_g19"] = summary["g20_cumulative_return"] - summary["g19_cumulative_return"]
    return summary


def _subset_score(path: Path, years: list[int]) -> pd.DataFrame:
    score = pd.read_parquet(path)
    score.index = pd.to_datetime(score.index)
    score = score.loc[score.index.year.isin(years)].sort_index().sort_index(axis=1)
    return score


def _daily_rank_corr(left: pd.DataFrame, right: pd.DataFrame) -> dict:
    idx = left.index.intersection(right.index)
    cols = left.columns.intersection(right.columns)
    left = left.loc[idx, cols]
    right = right.loc[idx, cols]
    values: list[float] = []
    for dt in idx:
        a = left.loc[dt]
        b = right.loc[dt]
        valid = a.notna() & b.notna()
        if valid.sum() > 10:
            values.append(float(a[valid].rank(pct=True).corr(b[valid].rank(pct=True))))
    s = pd.Series(values)
    return {
        "dates": int(s.size),
        "mean_daily_rank_corr": float(s.mean()),
        "median_daily_rank_corr": float(s.median()),
        "p25": float(s.quantile(0.25)),
        "p75": float(s.quantile(0.75)),
    }


def _plot_long_nav(names: list[str]) -> None:
    fig, ax = plt.subplots(figsize=(11, 5), dpi=160)
    for name in names:
        path = OUT_ROOT / name / "long_nav.parquet"
        if not path.exists():
            continue
        nav = pd.read_parquet(path)
        nav.index = pd.to_datetime(nav.index)
        col = "long_nav" if "long_nav" in nav.columns else nav.select_dtypes(include="number").columns[0]
        series = nav[col].astype(float)
        series = series / series.iloc[0]
        ax.plot(series.index, series.values, label=name)
    ax.set_title("Formal-score Stage-2 validation: long nav")
    ax.grid(True, alpha=0.25)
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT_ROOT / "formal_score_xgb2_long_nav_compare.png")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--years", default="2018-2020")
    parser.add_argument("--max-train-samples", type=int, default=300_000)
    parser.add_argument("--max-valid-samples", type=int, default=100_000)
    parser.add_argument("--valid-tail-dates", type=int, default=60)
    parser.add_argument("--xgb2-fit-fraction", type=float, default=0.67)
    parser.add_argument("--num-boost-round", type=int, default=300)
    parser.add_argument("--early-stopping-rounds", type=int, default=40)
    parser.add_argument("--learning-rate", type=float, default=0.1)
    parser.add_argument("--max-depth", type=int, default=6)
    parser.add_argument("--min-child-weight", type=float, default=50.0)
    parser.add_argument("--subsample", type=float, default=0.8)
    parser.add_argument("--colsample-bytree", type=float, default=0.7)
    parser.add_argument("--reg-alpha", type=float, default=0.0)
    parser.add_argument("--reg-lambda", type=float, default=200.0)
    parser.add_argument("--n-jobs", type=int, default=8)
    parser.add_argument("--seed", type=int, default=48)
    parser.add_argument("--predict-batch-dates", type=int, default=20)
    parser.add_argument("--verbose-eval", type=int, default=0)
    args = parser.parse_args()

    years = base._parse_years(args.years)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)

    seed_scores = base._align_frames(base._load_seed_scores(years))
    forward_returns = base._load_forward_returns(years)
    aligned = base._align_frames({**seed_scores, "forward_returns": forward_returns})
    forward_returns = aligned.pop("forward_returns")
    seed_scores = aligned
    formal_features = _make_formal_score_features(seed_scores)
    target = base._cs_zscore_target(forward_returns)
    dates = forward_returns.index
    columns = forward_returns.columns

    pieces: list[pd.DataFrame] = []
    meta: dict[str, object] = {
        "years": years,
        "feature_set": "15 formal Stage-1 seed scores only; no weak factors",
        "xgb2_feedback": "xgb1_score plus rolling mean/std over 5/10/20 days",
        "target": "cross_section_zscore_clipped_fwd_ret20",
        "xgboost_params": vars(args),
        "year_meta": {},
    }
    strict_years: list[int] = []
    for year in years:
        if len(base._eligible_train_dates(dates, year)[base._eligible_train_dates(dates, year).year < year]) == 0:
            meta["year_meta"][str(year)] = {"mode": "skipped_no_prior_train_dates"}
            continue
        score, year_meta = _train_predict_xgb2_year(year, dates, columns, formal_features, target, args)
        pieces.append(score)
        strict_years.append(year)
        meta["year_meta"][str(year)] = year_meta

    if not pieces:
        raise RuntimeError("no strict walk-forward years were produced")

    xgb2_strict = pd.concat(pieces).sort_index()
    fallback = pd.read_parquet(BASELINE_DIR / "intraday_mean" / "score.parquet")
    fallback.index = pd.to_datetime(fallback.index)
    fallback_2018 = fallback.loc[fallback.index.year == min(years)].reindex(columns=xgb2_strict.columns)
    xgb2_with_2018_fallback = pd.concat([fallback_2018, xgb2_strict]).sort_index()

    factorvae_strict = _subset_score(MODEL_DIR / "score.parquet", strict_years).reindex(columns=xgb2_strict.columns)
    factorvae_full = _subset_score(MODEL_DIR / "score.parquet", years).reindex(columns=xgb2_with_2018_fallback.columns)

    candidates = {
        f"factorvae_current_{min(strict_years)}_{max(strict_years)}": factorvae_strict,
        f"xgb2_formal_score_strict_{min(strict_years)}_{max(strict_years)}": xgb2_strict,
        f"factorvae_current_{min(years)}_{max(years)}": factorvae_full,
        f"xgb2_formal_score_with_{min(years)}_intraday_fallback_{min(years)}_{max(years)}": xgb2_with_2018_fallback,
    }

    rows = []
    for name, score in candidates.items():
        print("backtest", name, score.shape, flush=True)
        rows.append(_run_backtest(name, score))
    summary = pd.DataFrame(rows)
    summary.to_csv(OUT_ROOT / "formal_score_xgb2_summary.csv", index=False)

    corr = {
        "strict_factorvae_vs_xgb2": _daily_rank_corr(factorvae_strict, xgb2_strict),
        "full_factorvae_vs_xgb2_with_2018_fallback": _daily_rank_corr(factorvae_full, xgb2_with_2018_fallback),
    }
    meta["score_rank_corr"] = corr
    (OUT_ROOT / "formal_score_xgb2_config.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    _plot_long_nav(list(candidates))
    print(summary.to_string(index=False), flush=True)
    print(json.dumps(corr, ensure_ascii=False, indent=2), flush=True)
    print("output", OUT_ROOT, flush=True)


if __name__ == "__main__":
    main()
