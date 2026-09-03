from __future__ import annotations

import argparse
import gc
import json
from contextlib import contextmanager
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from quant_core.factor.backtest import run_score_backtest


ROOT = Path("/Users/panyue/Projects/AlchemistQuantHub")
ROUND = ROOT / "factor/panyue/xlstm_factorvae_multifreq/rounds/r3"
RESULTS = ROUND / "results"
WEAK = RESULTS / "stage1_serving_weak"
OUT_ROOT = RESULTS / "stage1_weak_equal960_full_2018_2026"
BT_DIR = OUT_ROOT / "weak_equal960_rank_oos_serving_2018_2026"

FORMAL_BT = RESULTS / "stage2_xgb_formal_full_2018_2026/xgb2_formal_score_oos_serving_2018_2026"
EQUAL15_BT = RESULTS / "stage1_equal15_formal_full_2018_2026/equal15_formal_seed_rank_oos_serving_2018_2026"
DATASET5_BT = RESULTS / "stage2_xgb_dataset5_equal3_full_2018_2026/dataset5_xgb_equal3_oos_serving_2018_2026"
V3_BT = RESULTS / "v3_standard_backtest_20180102_20260525"

DATASETS = ("daily", "weekly", "intraday")
YEARS = range(2018, 2027)
SEEDS = range(5)
WEAK_COLS = tuple(f"weak_{i:03d}" for i in range(64))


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


def _weak_path(dataset: str, year: int, seed: int) -> Path:
    return WEAK / dataset / str(year) / f"seed_{seed}_weak.parquet"


def _check_inputs() -> list[Path]:
    missing: list[Path] = []
    paths: list[Path] = []
    for dataset in DATASETS:
        for year in YEARS:
            for seed in SEEDS:
                path = _weak_path(dataset, year, seed)
                if path.exists():
                    paths.append(path)
                else:
                    missing.append(path)
    if missing:
        raise FileNotFoundError("missing weak files:\n" + "\n".join(str(p) for p in missing[:50]))
    return paths


def _add_file_rank_sum(path: Path, sum_df: pd.DataFrame | None, cnt_df: pd.DataFrame | None):
    cols = ["date", "order_book_id", *WEAK_COLS]
    frame = pd.read_parquet(path, columns=cols)
    missing_cols = [col for col in WEAK_COLS if col not in frame.columns]
    if missing_cols:
        raise ValueError(f"{path} missing weak cols: {missing_cols[:5]}")
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.sort_values(["date", "order_book_id"], kind="mergesort")

    ranks = frame.groupby("date", sort=False)[list(WEAK_COLS)].rank(pct=True).astype("float32")
    rank_sum = ranks.sum(axis=1, skipna=True).astype("float32")
    rank_cnt = ranks.notna().sum(axis=1).astype("uint16")
    key = pd.DataFrame(
        {
            "date": frame["date"].to_numpy(),
            "order_book_id": frame["order_book_id"].to_numpy(),
            "rank_sum": rank_sum.to_numpy(),
            "rank_cnt": rank_cnt.to_numpy(),
        }
    )
    file_sum = key.pivot(index="date", columns="order_book_id", values="rank_sum").sort_index().sort_index(axis=1)
    file_cnt = key.pivot(index="date", columns="order_book_id", values="rank_cnt").sort_index().sort_index(axis=1)
    file_sum = file_sum.fillna(0.0).astype("float32")
    file_cnt = file_cnt.fillna(0).astype("uint16")

    if sum_df is None:
        sum_df = file_sum
        cnt_df = file_cnt
    else:
        sum_df = sum_df.add(file_sum, fill_value=0.0)
        cnt_df = cnt_df.add(file_cnt, fill_value=0)

    del frame, ranks, rank_sum, rank_cnt, key, file_sum, file_cnt
    gc.collect()
    return sum_df, cnt_df


def aggregate_weak_equal960_score() -> Path:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    BT_DIR.mkdir(parents=True, exist_ok=True)
    paths = _check_inputs()
    manifest = {
        "name": "weak_equal960_rank",
        "description": "3 datasets x 5 seeds x 64 weak factors. Each weak dimension is cross-sectional rank_pct per date, then nan-aware equal-weight averaged.",
        "datasets": list(DATASETS),
        "seeds": list(SEEDS),
        "weak_dim": len(WEAK_COLS),
        "years": list(YEARS),
        "source_root": str(WEAK),
        "aggregation": "per weak dimension row rank_pct, nan-aware equal mean across 960 weak factors",
        "weak_files": [str(path.relative_to(ROOT)) for path in paths],
    }

    pieces: list[pd.DataFrame] = []
    count_pieces: list[pd.DataFrame] = []
    for year in YEARS:
        print(f"[aggregate] year={year}", flush=True)
        sum_df: pd.DataFrame | None = None
        cnt_df: pd.DataFrame | None = None
        loaded = 0
        for dataset in DATASETS:
            for seed in SEEDS:
                path = _weak_path(dataset, year, seed)
                sum_df, cnt_df = _add_file_rank_sum(path, sum_df, cnt_df)
                loaded += 1
                print(f"  loaded {dataset} seed={seed}", flush=True)
        if sum_df is None or cnt_df is None:
            raise RuntimeError(f"no weak files loaded for {year}")
        score = (sum_df / cnt_df.replace(0, np.nan)).astype("float32")
        score = score.sort_index().sort_index(axis=1)
        cnt_df = cnt_df.sort_index().sort_index(axis=1)
        pieces.append(score)
        count_pieces.append(cnt_df.astype("uint16"))
        print(
            f"[aggregate] year={year} files={loaded} score_shape={score.shape} "
            f"avg_dim_count={float(cnt_df.replace(0, np.nan).mean().mean()):.2f}",
            flush=True,
        )
        del sum_df, cnt_df, score
        gc.collect()

    score_all = pd.concat(pieces).sort_index().sort_index(axis=1)
    cnt_all = pd.concat(count_pieces).sort_index().sort_index(axis=1)
    if score_all.index.has_duplicates:
        score_all = score_all.groupby(level=0).last().sort_index()
        cnt_all = cnt_all.groupby(level=0).last().sort_index()
    score_path = BT_DIR / "score.parquet"
    count_path = OUT_ROOT / "weak_equal960_valid_dim_count.parquet"
    score_all.to_parquet(score_path)
    cnt_all.to_parquet(count_path)

    manifest["score_path"] = str(score_path)
    manifest["valid_dim_count_path"] = str(count_path)
    manifest["shape"] = [int(score_all.shape[0]), int(score_all.shape[1])]
    manifest["date_range"] = [str(score_all.index.min().date()), str(score_all.index.max().date())]
    manifest["non_nan_ratio"] = float(score_all.notna().to_numpy().mean())
    manifest["mean_valid_dim_count"] = float(cnt_all.replace(0, np.nan).mean().mean())
    (OUT_ROOT / "weak_equal960_rank_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        f"[aggregate] wrote {score_path} shape={score_all.shape} "
        f"non_nan_ratio={manifest['non_nan_ratio']:.6f} "
        f"mean_valid_dim_count={manifest['mean_valid_dim_count']:.2f}",
        flush=True,
    )
    return score_path


def run_weak_backtest(score_path: Path, backtest_workers: int) -> None:
    params = json.loads((FORMAL_BT / "params.json").read_text(encoding="utf-8"))
    params["start"] = "2018-01-02"
    params["end"] = "2026-05-25"
    params["write_processed_score"] = True
    print("[backtest] start weak_equal960 standard backtest", flush=True)
    with _limited_group_backtest_workers(int(backtest_workers)):
        run_score_backtest(score_path, BT_DIR, params, write_legacy=True, write_charts=True)
    print("[backtest] done", flush=True)


def _collect_long_pool_summary(items: list[tuple[str, Path]]) -> pd.DataFrame:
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
    return pd.DataFrame(rows)


def write_comparison() -> None:
    items = [
        ("weak_equal960_rank", BT_DIR),
        ("equal15_seed_rank", EQUAL15_BT),
        ("dataset5_xgb_equal3", DATASET5_BT),
        ("formal_xgb_score_only", FORMAL_BT),
        ("remote_hy_scores_v3", V3_BT),
    ]
    for label, path in items:
        if not (path / "summary.parquet").exists():
            raise FileNotFoundError(f"missing backtest summary for {label}: {path}")

    summary = _collect_long_pool_summary(items)
    summary_path = OUT_ROOT / "weak_equal960_vs_equal15_vs_dataset5_xgb_vs_formal_xgb_vs_v3_long_pool_summary_20180102_20260525.csv"
    summary.to_csv(summary_path, index=False)

    yearly = []
    for label, path in items:
        frame = pd.read_parquet(path / "summary_by_year.parquet").copy()
        frame.insert(0, "factor", label)
        yearly.append(frame)
    yearly_path = OUT_ROOT / "weak_equal960_vs_equal15_vs_dataset5_xgb_vs_formal_xgb_vs_v3_yearly_summary_20180102_20260525.csv"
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
        "weak_equal960_rank": "#f97316",
        "equal15_seed_rank": "#059669",
        "dataset5_xgb_equal3": "#7c3aed",
        "formal_xgb_score_only": "#2563eb",
        "remote_hy_scores_v3": "#dc2626",
    }
    labels = {
        "weak_equal960_rank": "weak960 equal rank",
        "equal15_seed_rank": "equal15 seed rank",
        "dataset5_xgb_equal3": "dataset5 XGB equal3",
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
        ("group_top_long_nav", "G20 long absolute NAV", "weak_equal960_vs_equal15_vs_dataset5_xgb_vs_formal_xgb_vs_v3_group_top_long_nav_20180102_20260525.png", "NAV"),
        ("group_top_relative_nav", "G20 long relative NAV", "weak_equal960_vs_equal15_vs_dataset5_xgb_vs_formal_xgb_vs_v3_group_top_relative_nav_20180102_20260525.png", "Relative NAV"),
        ("top100_long_nav", "Top100 absolute NAV", "weak_equal960_vs_equal15_vs_dataset5_xgb_vs_formal_xgb_vs_v3_top100_long_nav_20180102_20260525.png", "NAV"),
        ("top100_relative_nav", "Top100 relative NAV", "weak_equal960_vs_equal15_vs_dataset5_xgb_vs_formal_xgb_vs_v3_top100_relative_nav_20180102_20260525.png", "Relative NAV"),
    ]
    for col, title, fname, ylabel in plots:
        fig, ax = plt.subplots(figsize=(12, 5.8), dpi=150)
        for label, nav in navs.items():
            ax.plot(nav.index, nav[col], label=labels[label], color=colors[label], linewidth=1.25)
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
            ax.plot(nav.index, nav[col], label=labels[label], color=colors[label], linewidth=1.15)
        ax.set_title(title)
        ax.set_ylabel(ylabel)
        ax.grid(True, alpha=0.25)
        ax.legend(loc="best")
    fig.suptitle("Weak960 equal vs equal15 vs dataset5-XGB equal3 vs formal-XGB vs v3", y=1.01)
    fig.tight_layout()
    panel_path = OUT_ROOT / "weak_equal960_vs_equal15_vs_dataset5_xgb_vs_formal_xgb_vs_v3_long_pool_nav_panel_20180102_20260525.png"
    fig.savefig(panel_path)
    plt.close(fig)

    print("[compare] wrote", summary_path, flush=True)
    print("[compare] wrote", yearly_path, flush=True)
    print("[compare] wrote", panel_path, flush=True)
    print("[summary]\n" + summary.to_string(index=False, float_format=lambda x: f"{x:.6f}"), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backtest-only", action="store_true")
    parser.add_argument("--compare-only", action="store_true")
    parser.add_argument("--backtest-workers", type=int, default=3)
    args = parser.parse_args()

    score_path = BT_DIR / "score.parquet"
    if not args.backtest_only and not args.compare_only:
        score_path = aggregate_weak_equal960_score()
    elif not score_path.exists():
        raise FileNotFoundError(score_path)

    if not args.compare_only:
        run_weak_backtest(score_path, args.backtest_workers)
    write_comparison()


if __name__ == "__main__":
    main()
