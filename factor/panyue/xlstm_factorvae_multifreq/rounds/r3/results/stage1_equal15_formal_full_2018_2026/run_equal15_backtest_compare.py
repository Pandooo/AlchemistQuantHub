from __future__ import annotations

import argparse
import gc
import json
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
SERVING = RESULTS / "stage1_serving"
FORMAL_ROOT = RESULTS / "stage2_xgb_formal_full_2018_2026"
FORMAL_BT = FORMAL_ROOT / "xgb2_formal_score_oos_serving_2018_2026"
V3_BT = RESULTS / "v3_standard_backtest_20180102_20260525"
OUT_ROOT = RESULTS / "stage1_equal15_formal_full_2018_2026"
BT_DIR = OUT_ROOT / "equal15_formal_seed_rank_oos_serving_2018_2026"
DATASETS = ("daily", "weekly", "intraday")
YEARS = range(2018, 2027)
SEEDS = range(5)


def _row_rank(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.rank(axis=1, pct=True).astype("float32")


def aggregate_equal15_score() -> Path:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    BT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {
        "name": "equal15_formal_seed_rank",
        "description": "3 datasets x 5 seeds formal stage1 serving score, cross-sectional rank_pct per seed then equal-weight averaged.",
        "datasets": list(DATASETS),
        "seeds": list(SEEDS),
        "years": list(YEARS),
        "source_root": str(SERVING),
        "aggregation": "per seed row rank_pct, nan-aware equal weighted mean across 15 formal scores",
        "score_files": [],
    }

    pieces: list[pd.DataFrame] = []
    for year in YEARS:
        print(f"[aggregate] year={year}", flush=True)
        sum_df: pd.DataFrame | None = None
        cnt_df: pd.DataFrame | None = None
        loaded = 0
        for dataset in DATASETS:
            for seed in SEEDS:
                path = SERVING / dataset / str(year) / f"seed_{seed}_score.parquet"
                if not path.exists():
                    raise FileNotFoundError(path)
                frame = pd.read_parquet(path)
                frame.index = pd.to_datetime(frame.index)
                frame = frame.sort_index().sort_index(axis=1)
                ranked = _row_rank(frame)
                valid = ranked.notna().astype("uint8")
                ranked_filled = ranked.fillna(0.0)
                if sum_df is None:
                    sum_df = ranked_filled.copy()
                    cnt_df = valid.copy()
                else:
                    sum_df = sum_df.add(ranked_filled, fill_value=0.0)
                    cnt_df = cnt_df.add(valid, fill_value=0)
                loaded += 1
                manifest["score_files"].append(str(path.relative_to(ROOT)))
                del frame, ranked, valid, ranked_filled
                gc.collect()
        if sum_df is None or cnt_df is None:
            raise RuntimeError(f"no score loaded for {year}")
        avg = (sum_df / cnt_df.replace(0, np.nan)).astype("float32")
        avg = avg.sort_index().sort_index(axis=1)
        pieces.append(avg)
        print(
            f"[aggregate] year={year} files={loaded} shape={avg.shape} "
            f"dates={avg.index.min().date()}..{avg.index.max().date()}",
            flush=True,
        )
        del sum_df, cnt_df, avg
        gc.collect()

    score = pd.concat(pieces).sort_index().sort_index(axis=1)
    if score.index.has_duplicates:
        score = score.groupby(level=0).last().sort_index()
    score_path = BT_DIR / "score.parquet"
    score.to_parquet(score_path)
    manifest["score_path"] = str(score_path)
    manifest["shape"] = [int(score.shape[0]), int(score.shape[1])]
    manifest["date_range"] = [str(score.index.min().date()), str(score.index.max().date())]
    manifest["non_nan_ratio"] = float(score.notna().to_numpy().mean())
    (OUT_ROOT / "equal15_formal_seed_rank_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        f"[aggregate] wrote {score_path} shape={score.shape} "
        f"non_nan_ratio={manifest['non_nan_ratio']:.6f}",
        flush=True,
    )
    return score_path


def run_equal15_backtest(score_path: Path) -> None:
    params = json.loads((FORMAL_BT / "params.json").read_text(encoding="utf-8"))
    params["start"] = "2018-01-02"
    params["end"] = "2026-05-25"
    params["write_processed_score"] = True
    print("[backtest] start equal15 standard backtest", flush=True)
    run_score_backtest(score_path, BT_DIR, params, write_legacy=True, write_charts=True)
    print("[backtest] done", flush=True)


def write_comparison() -> None:
    items = [
        ("equal15_seed_rank", BT_DIR),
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
        for method in ["group_top", "top100"]:
            m = lm[lm["long_method"] == method].iloc[0].to_dict()
            rows.append(
                {
                    "factor": label,
                    "long_pool": "G20多头组" if method == "group_top" else "Top100",
                    "ic": summ["ic"],
                    "icir": summ["icir"],
                    "coverage": summ["coverage"],
                    "cumulative_return": m["cumulative_return"],
                    "relative_return": m["relative_return"],
                    "annualized_return": m["annualized_return"],
                    "max_drawdown": m["max_drawdown"],
                    "sharpe": m["sharpe"],
                    "calmar": m["calmar"],
                    "long_short_cumulative_return": m["long_short_cumulative_return"],
                    "g19_cumulative_return": g19,
                    "g20_cumulative_return": g20,
                    "g20_minus_g19": g20 - g19,
                    "rebalance_period": m["rebalance_period"],
                }
            )
    summary = pd.DataFrame(rows)
    summary_path = OUT_ROOT / "equal15_vs_formal_xgb_vs_v3_long_pool_summary_20180102_20260525.csv"
    summary.to_csv(summary_path, index=False)

    yearly = []
    for label, path in items:
        y = pd.read_parquet(path / "summary_by_year.parquet").copy()
        y.insert(0, "factor", label)
        yearly.append(y)
    yearly_path = OUT_ROOT / "equal15_vs_formal_xgb_vs_v3_yearly_summary_20180102_20260525.csv"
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
        "equal15_seed_rank": "#059669",
        "formal_xgb_score_only": "#2563eb",
        "remote_hy_scores_v3": "#dc2626",
    }
    labels = {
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
        ("group_top_long_nav", "G20多头组绝对净值", "equal15_vs_formal_xgb_vs_v3_group_top_long_nav_20180102_20260525.png", "净值"),
        ("group_top_relative_nav", "G20多头组相对净值", "equal15_vs_formal_xgb_vs_v3_group_top_relative_nav_20180102_20260525.png", "相对净值"),
        ("top100_long_nav", "Top100绝对净值", "equal15_vs_formal_xgb_vs_v3_top100_long_nav_20180102_20260525.png", "净值"),
        ("top100_relative_nav", "Top100相对净值", "equal15_vs_formal_xgb_vs_v3_top100_relative_nav_20180102_20260525.png", "相对净值"),
    ]
    for col, title, fname, ylabel in plots:
        fig, ax = plt.subplots(figsize=(12, 5.8), dpi=150)
        for label, nav in navs.items():
            ax.plot(nav.index, nav[col], label=labels[label], color=colors[label], linewidth=1.45)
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
            ax.plot(nav.index, nav[col], label=labels[label], color=colors[label], linewidth=1.35)
        ax.set_title(title)
        ax.set_ylabel(ylabel)
        ax.grid(True, alpha=0.25)
        ax.legend(loc="best")
    fig.suptitle(
        "15 seed 等权聚合 vs formal XGB vs 华源远端因子 v3：G20 / Top100 多头对比 (2018-01-02~2026-05-25)",
        y=1.01,
    )
    fig.tight_layout()
    panel_path = OUT_ROOT / "equal15_vs_formal_xgb_vs_v3_long_pool_nav_panel_20180102_20260525.png"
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
    args = parser.parse_args()

    score_path = BT_DIR / "score.parquet"
    if not args.backtest_only and not args.compare_only:
        score_path = aggregate_equal15_score()
    elif not score_path.exists():
        raise FileNotFoundError(score_path)

    if not args.compare_only:
        run_equal15_backtest(score_path)
    write_comparison()


if __name__ == "__main__":
    main()
