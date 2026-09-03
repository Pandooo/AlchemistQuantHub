from __future__ import annotations

import argparse
import gc
import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from quant_core.factor.backtest import run_score_backtest


ROOT = Path("/Users/panyue/Projects/AlchemistQuantHub")
ROUND = ROOT / "factor/panyue/xlstm_factorvae_multifreq/rounds/r3"
RESULTS = ROUND / "results"
DEBUG_DIR = RESULTS / "stage2_debug_2018_2020"
OUT_ROOT = RESULTS / "stage2_xgb_dataset5_equal3_full_2018_2026"
FORMAL_BT = RESULTS / "stage2_xgb_formal_full_2018_2026/xgb2_formal_score_oos_serving_2018_2026"
EQUAL15_BT = RESULTS / "stage1_equal15_formal_full_2018_2026/equal15_formal_seed_rank_oos_serving_2018_2026"
V3_BT = RESULTS / "v3_standard_backtest_20180102_20260525"
DATASETS = ("daily", "weekly", "intraday")
YEARS = list(range(2018, 2027))


def _load_full_module():
    if str(DEBUG_DIR) not in sys.path:
        sys.path.insert(0, str(DEBUG_DIR))
    return importlib.import_module("run_full_xgb_weak_oos_serving")


def _make_full_args(dataset: str, n_jobs: int, backtest_workers: int) -> SimpleNamespace:
    return SimpleNamespace(
        years="2018-2026",
        num_boost_round=2000,
        early_stopping_rounds=40,
        learning_rate=0.1,
        max_depth=9,
        min_child_weight=93.0,
        subsample=0.8,
        colsample_bytree=0.7,
        reg_alpha=0.0,
        reg_lambda=200.0,
        eval_metric="rmse",
        tree_method="hist",
        valid_tail_dates=60,
        target_horizon=10,
        train_history_years=99,
        xgb1_oof_folds=3,
        max_train_samples=0,
        max_valid_samples=0,
        n_jobs=int(n_jobs),
        seed=48,
        predict_batch_rows=100_000,
        verbose_eval=50,
        backtest_workers=int(backtest_workers),
        backtest_only=False,
        xgb_only=True,
        feature_mode="score_only",
        run_name=f"xgb2_{dataset}_score",
        v3_score_path=None,
        output_root=str(OUT_ROOT / "dataset_models" / dataset),
        no_backtest=True,
        no_charts=True,
        resume_existing=True,
    )


def _train_dataset_xgb(full, dataset: str, target_all: pd.Series, args: SimpleNamespace) -> Path:
    dataset_root = OUT_ROOT / "dataset_models" / dataset
    full.DATASETS = (dataset,)
    full._set_output_root(dataset_root)
    dataset_root.mkdir(parents=True, exist_ok=True)
    score_path = dataset_root / f"{args.run_name}_score.parquet"

    pieces: list[pd.DataFrame] = []
    year_meta: dict[str, dict] = {}
    for year in YEARS:
        score, meta = full._train_predict_year(year, target_all, args, all_years=YEARS)
        pieces.append(score)
        year_meta[str(year)] = meta
        gc.collect()

    score = pd.concat(pieces).sort_index().sort_index(axis=1)
    if score.index.has_duplicates:
        score = score.groupby(level=0).last().sort_index()
    score.to_parquet(score_path)
    config = {
        "dataset": dataset,
        "years": YEARS,
        "feature_mode": "score_only",
        "feature_set": f"{dataset} 5 formal stage1 scores only; XGB-2 adds xgb1_score and rolling mean/std over 5/10/20",
        "target": "cs_zscore_clip(adj_close[T+11] / adj_close[T+1] - 1)",
        "params": vars(args),
        "year_meta": year_meta,
        "score_path": str(score_path),
        "score_shape": [int(score.shape[0]), int(score.shape[1])],
        "score_dates": [str(score.index.min().date()), str(score.index.max().date())],
    }
    (dataset_root / f"{args.run_name}_config.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[dataset-score] {dataset} wrote {score_path} shape={score.shape}", flush=True)
    return score_path


def _row_rank(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.rank(axis=1, pct=True).astype("float32")


def _aggregate_equal3(dataset_score_paths: dict[str, Path]) -> Path:
    sum_df: pd.DataFrame | None = None
    cnt_df: pd.DataFrame | None = None
    meta = {"datasets": [], "score_paths": {}, "aggregation": "row rank_pct per dataset XGB score, nan-aware equal mean across 3 datasets"}
    for dataset, path in dataset_score_paths.items():
        frame = pd.read_parquet(path)
        frame.index = pd.to_datetime(frame.index)
        frame = _row_rank(frame.sort_index().sort_index(axis=1))
        valid = frame.notna().astype("uint8")
        filled = frame.fillna(0.0)
        if sum_df is None:
            sum_df = filled.copy()
            cnt_df = valid.copy()
        else:
            sum_df = sum_df.add(filled, fill_value=0.0)
            cnt_df = cnt_df.add(valid, fill_value=0)
        meta["datasets"].append(dataset)
        meta["score_paths"][dataset] = str(path)
        del frame, valid, filled
        gc.collect()
    if sum_df is None or cnt_df is None:
        raise RuntimeError("no dataset score loaded")
    score = (sum_df / cnt_df.replace(0, np.nan)).astype("float32")
    score = score.sort_index().sort_index(axis=1)
    out_dir = OUT_ROOT / "dataset5_xgb_equal3_oos_serving_2018_2026"
    out_dir.mkdir(parents=True, exist_ok=True)
    score_path = out_dir / "score.parquet"
    score.to_parquet(score_path)
    meta["score_path"] = str(score_path)
    meta["score_shape"] = [int(score.shape[0]), int(score.shape[1])]
    meta["score_dates"] = [str(score.index.min().date()), str(score.index.max().date())]
    meta["non_nan_ratio"] = float(score.notna().to_numpy().mean())
    (OUT_ROOT / "dataset5_xgb_equal3_manifest.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        f"[aggregate] wrote {score_path} shape={score.shape} non_nan_ratio={meta['non_nan_ratio']:.6f}",
        flush=True,
    )
    return score_path


def _run_equal3_backtest(full, score_path: Path, backtest_workers: int) -> Path:
    out_dir = score_path.parent
    params = json.loads((FORMAL_BT / "params.json").read_text(encoding="utf-8"))
    params["start"] = "2018-01-02"
    params["end"] = "2026-05-25"
    params["write_processed_score"] = True
    print("[backtest] start dataset5_xgb_equal3 standard backtest", flush=True)
    with full._limited_group_backtest_workers(int(backtest_workers)):
        run_score_backtest(score_path, out_dir, params, write_legacy=True, write_charts=True)
    print("[backtest] done", flush=True)
    return out_dir


def _write_comparison(equal3_bt: Path) -> None:
    items = [
        ("dataset5_xgb_equal3", equal3_bt),
        ("equal15_seed_rank", EQUAL15_BT),
        ("formal_xgb_score_only", FORMAL_BT),
        ("remote_hy_scores_v3", V3_BT),
    ]
    rows = []
    for label, path in items:
        summ = pd.read_parquet(path / "summary.parquet").iloc[0].to_dict()
        lm = pd.read_parquet(path / "long_method_summary.parquet")
        gs = pd.read_parquet(path / "group_summary.parquet")
        g19 = float(gs.loc[gs["group"] == "G19", "cumulative_return"].iloc[0])
        g20 = float(gs.loc[gs["group"] == "G20", "cumulative_return"].iloc[0])
        for method in ("group_top", "top100"):
            row = lm[lm["long_method"] == method].iloc[0].to_dict()
            rows.append(
                {
                    "factor": label,
                    "long_pool": "G20多头组" if method == "group_top" else "Top100",
                    "ic": summ["ic"],
                    "icir": summ["icir"],
                    "coverage": summ["coverage"],
                    "cumulative_return": row["cumulative_return"],
                    "relative_return": row["relative_return"],
                    "annualized_return": row["annualized_return"],
                    "max_drawdown": row["max_drawdown"],
                    "sharpe": row["sharpe"],
                    "calmar": row["calmar"],
                    "long_short_cumulative_return": row["long_short_cumulative_return"],
                    "g19_cumulative_return": g19,
                    "g20_cumulative_return": g20,
                    "g20_minus_g19": g20 - g19,
                    "rebalance_period": row["rebalance_period"],
                }
            )
    summary = pd.DataFrame(rows)
    summary_path = OUT_ROOT / "dataset5_equal3_vs_equal15_vs_formal_xgb_vs_v3_long_pool_summary_20180102_20260525.csv"
    summary.to_csv(summary_path, index=False)

    yearly = []
    for label, path in items:
        frame = pd.read_parquet(path / "summary_by_year.parquet").copy()
        frame.insert(0, "factor", label)
        yearly.append(frame)
    yearly_path = OUT_ROOT / "dataset5_equal3_vs_equal15_vs_formal_xgb_vs_v3_yearly_summary_20180102_20260525.csv"
    pd.concat(yearly, ignore_index=True).to_csv(yearly_path, index=False)

    plt.rcParams["font.sans-serif"] = [
        "Arial Unicode MS",
        "Heiti TC",
        "STHeiti",
        "SimHei",
        "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False
    colors = {
        "dataset5_xgb_equal3": "#7c3aed",
        "equal15_seed_rank": "#059669",
        "formal_xgb_score_only": "#2563eb",
        "remote_hy_scores_v3": "#dc2626",
    }
    labels = {
        "dataset5_xgb_equal3": "dataset5 XGB equal3",
        "equal15_seed_rank": "equal15 seed rank",
        "formal_xgb_score_only": "formal XGB",
        "remote_hy_scores_v3": "v3",
    }
    navs = {label: pd.read_parquet(path / "long_nav.parquet") for label, path in items}
    common = None
    for nav in navs.values():
        common = nav.index if common is None else common.intersection(nav.index)
    if common is None:
        raise RuntimeError("empty nav set")
    common = common.sort_values()
    navs = {label: nav.loc[common] for label, nav in navs.items()}

    plots = [
        ("group_top_long_nav", "G20多头组绝对净值", "dataset5_equal3_vs_equal15_vs_formal_xgb_vs_v3_group_top_long_nav_20180102_20260525.png", "净值"),
        ("group_top_relative_nav", "G20多头组相对净值", "dataset5_equal3_vs_equal15_vs_formal_xgb_vs_v3_group_top_relative_nav_20180102_20260525.png", "相对净值"),
        ("top100_long_nav", "Top100绝对净值", "dataset5_equal3_vs_equal15_vs_formal_xgb_vs_v3_top100_long_nav_20180102_20260525.png", "净值"),
        ("top100_relative_nav", "Top100相对净值", "dataset5_equal3_vs_equal15_vs_formal_xgb_vs_v3_top100_relative_nav_20180102_20260525.png", "相对净值"),
    ]
    for col, title, fname, ylabel in plots:
        fig, ax = plt.subplots(figsize=(12, 5.8), dpi=150)
        for label, nav in navs.items():
            ax.plot(nav.index, nav[col], label=labels[label], color=colors[label], linewidth=1.35)
        ax.set_title(f"{title} (2018-01-02~2026-05-25)")
        ax.set_ylabel(ylabel)
        ax.grid(True, alpha=0.25)
        ax.legend(loc="best")
        fig.tight_layout()
        fig.savefig(OUT_ROOT / fname)
        plt.close(fig)

    fig, axes = plt.subplots(2, 2, figsize=(15, 9), dpi=150, sharex=True)
    for ax, (col, title, _fname, ylabel) in zip(axes.ravel(), plots, strict=True):
        for label, nav in navs.items():
            ax.plot(nav.index, nav[col], label=labels[label], color=colors[label], linewidth=1.2)
        ax.set_title(title)
        ax.set_ylabel(ylabel)
        ax.grid(True, alpha=0.25)
        ax.legend(loc="best")
    fig.suptitle(
        "集内5seed XGB→3集等权 vs 15seed等权 vs formal XGB vs v3 (2018-01-02~2026-05-25)",
        y=1.01,
    )
    fig.tight_layout()
    panel_path = OUT_ROOT / "dataset5_equal3_vs_equal15_vs_formal_xgb_vs_v3_long_pool_nav_panel_20180102_20260525.png"
    fig.savefig(panel_path)
    plt.close(fig)

    print("[compare] wrote", summary_path, flush=True)
    print("[compare] wrote", yearly_path, flush=True)
    print("[compare] wrote", panel_path, flush=True)
    print("[summary]\n" + summary.to_string(index=False, float_format=lambda x: f"{x:.6f}"), flush=True)


def _dataset_score_paths() -> dict[str, Path]:
    return {
        dataset: OUT_ROOT / "dataset_models" / dataset / f"xgb2_{dataset}_score_score.parquet"
        for dataset in DATASETS
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-train", action="store_true")
    parser.add_argument("--backtest-only", action="store_true")
    parser.add_argument("--compare-only", action="store_true")
    parser.add_argument("--n-jobs", type=int, default=3)
    parser.add_argument("--backtest-workers", type=int, default=3)
    args = parser.parse_args()

    full = _load_full_module()
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    dataset_paths = _dataset_score_paths()

    if not args.skip_train and not args.backtest_only and not args.compare_only:
        target_all = full._load_targets("2017-01-01", "2027-03-31", horizon=10)
        for dataset in DATASETS:
            full_args = _make_full_args(dataset, args.n_jobs, args.backtest_workers)
            dataset_paths[dataset] = _train_dataset_xgb(full, dataset, target_all, full_args)
            gc.collect()

    missing = [str(path) for path in dataset_paths.values() if not path.exists()]
    if missing:
        raise FileNotFoundError("missing dataset XGB scores:\n" + "\n".join(missing))

    score_path = OUT_ROOT / "dataset5_xgb_equal3_oos_serving_2018_2026" / "score.parquet"
    if not args.backtest_only and not args.compare_only:
        score_path = _aggregate_equal3(dataset_paths)
    elif not score_path.exists():
        raise FileNotFoundError(score_path)

    bt_dir = score_path.parent
    if not args.compare_only:
        bt_dir = _run_equal3_backtest(full, score_path, args.backtest_workers)
    _write_comparison(bt_dir)


if __name__ == "__main__":
    main()
