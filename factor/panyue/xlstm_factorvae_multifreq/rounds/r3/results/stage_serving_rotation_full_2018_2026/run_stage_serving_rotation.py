from __future__ import annotations

import argparse
import gc
import json
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


ROOT = Path("/Users/panyue/Projects/AlchemistQuantHub")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quant_core.data.adapter import MatrixAdapter
from quant_core.data.rqalpha_bridge.field_mapping import to_obid
from quant_core.factor.backtest import run_score_backtest


ROUND = ROOT / "factor/panyue/xlstm_factorvae_multifreq/rounds/r3"
RESULTS = ROUND / "results"
SERVING = RESULTS / "stage1_serving"
WEAK_SERVING = RESULTS / "stage1_serving_weak"
OUT_ROOT = RESULTS / "stage_serving_rotation_full_2018_2026"

FORMAL_BT = RESULTS / "stage2_xgb_formal_full_2018_2026/xgb2_formal_score_oos_serving_2018_2026"
WEAK_XGB_BT = RESULTS / "stage2_xgb_weak_full_2018_2026/xgb2_weak_full_oos_serving_2018_2026"
EQUAL15_BT = RESULTS / "stage1_equal15_formal_full_2018_2026/equal15_formal_seed_rank_oos_serving_2018_2026"
WEAK_EQUAL960_BT = RESULTS / "stage1_weak_equal960_full_2018_2026/weak_equal960_rank_oos_serving_2018_2026"
DATASET5_BT = RESULTS / "stage2_xgb_dataset5_equal3_full_2018_2026/dataset5_xgb_equal3_oos_serving_2018_2026"
V3_BT = RESULTS / "v3_standard_backtest_20180102_20260525"

DATASETS = ("daily", "weekly", "intraday")
YEARS = tuple(range(2018, 2027))
SEEDS = tuple(range(5))
WEAK_COLS = tuple(f"weak_{idx:03d}" for idx in range(64))

START = "2018-01-02"
END = "2026-05-25"
MONTHLY_RETURN_MIN_STOCKS = 200


def _to_symbol_columns(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    frame.columns = [to_obid(str(col)) or str(col) for col in frame.columns]
    frame = frame.T.groupby(level=0, sort=False).last().T
    return frame


def _load_close() -> pd.DataFrame:
    ma = MatrixAdapter(str(ROOT / ".data/matrix"))
    close = ma.load_panel("ricequant_cn_eq_stock_quote_1d_close_adj", start="2017-12-01", end="2026-06-30")
    if isinstance(close.index, pd.MultiIndex):
        close.index = close.index.get_level_values(0)
    close.index = pd.to_datetime(close.index)
    close = _to_symbol_columns(close)
    close = close.sort_index().sort_index(axis=1)
    return close.loc[(close.index >= pd.Timestamp("2017-12-01")) & (close.index <= pd.Timestamp("2026-06-30"))]


def _month_ends(calendar: pd.DatetimeIndex) -> pd.DatetimeIndex:
    month_ends = pd.DatetimeIndex(calendar.to_series().groupby([calendar.year, calendar.month]).last().values)
    return month_ends[(month_ends >= pd.Timestamp(START)) & (month_ends <= pd.Timestamp(END))]


def _monthly_forward_returns(close: pd.DataFrame, month_ends: pd.DatetimeIndex) -> tuple[pd.DataFrame, pd.Series]:
    rows: list[pd.Series] = []
    idx: list[pd.Timestamp] = []
    return_end: dict[pd.Timestamp, pd.Timestamp] = {}
    for left, right in zip(month_ends[:-1], month_ends[1:], strict=False):
        if left not in close.index or right not in close.index:
            continue
        ret = close.loc[right] / close.loc[left] - 1.0
        ret = ret.replace([np.inf, -np.inf], np.nan).astype("float32")
        rows.append(ret)
        idx.append(pd.Timestamp(left))
        return_end[pd.Timestamp(left)] = pd.Timestamp(right)
    if not rows:
        raise RuntimeError("no monthly forward return rows")
    return pd.DataFrame(rows, index=pd.DatetimeIndex(idx)).sort_index(), pd.Series(return_end).sort_index()


def _row_rank(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.rank(axis=1, pct=True).astype("float32")


def _rank_ic(score: pd.Series, fwd_ret: pd.Series) -> float:
    joined = pd.concat([score, fwd_ret], axis=1, join="inner").dropna()
    if len(joined) < MONTHLY_RETURN_MIN_STOCKS:
        return np.nan
    return float(joined.iloc[:, 0].rank(pct=True).corr(joined.iloc[:, 1].rank(pct=True)))


def _formal_candidates() -> list[dict]:
    candidates = []
    for dataset in DATASETS:
        for seed in SEEDS:
            candidates.append(
                {
                    "name": f"formal__{dataset}__seed{seed}",
                    "dataset": dataset,
                    "seed": seed,
                    "path_by_year": {
                        year: SERVING / dataset / str(year) / f"seed_{seed}_score.parquet" for year in YEARS
                    },
                }
            )
    return candidates


def _weak_candidates() -> list[dict]:
    candidates = []
    for dataset in DATASETS:
        for seed in SEEDS:
            for weak_col in WEAK_COLS:
                candidates.append(
                    {
                        "name": f"weak__{dataset}__seed{seed}__{weak_col}",
                        "dataset": dataset,
                        "seed": seed,
                        "weak_col": weak_col,
                        "path_by_year": {
                            year: WEAK_SERVING / dataset / str(year) / f"seed_{seed}_weak.parquet" for year in YEARS
                        },
                    }
                )
    return candidates


def _check_formal_inputs() -> None:
    missing = []
    for dataset in DATASETS:
        for year in YEARS:
            for seed in SEEDS:
                path = SERVING / dataset / str(year) / f"seed_{seed}_score.parquet"
                if not path.exists():
                    missing.append(path)
    if missing:
        raise FileNotFoundError("missing formal serving files:\n" + "\n".join(str(path) for path in missing[:50]))


def _check_weak_inputs() -> None:
    missing = []
    for dataset in DATASETS:
        for year in YEARS:
            for seed in SEEDS:
                path = WEAK_SERVING / dataset / str(year) / f"seed_{seed}_weak.parquet"
                if not path.exists():
                    missing.append(path)
    if missing:
        raise FileNotFoundError("missing weak serving files:\n" + "\n".join(str(path) for path in missing[:50]))


def _compute_formal_monthly_ic(fwd: pd.DataFrame, force: bool = False) -> pd.DataFrame:
    out_path = OUT_ROOT / "monthly_ic_formal.parquet"
    if out_path.exists() and not force:
        return pd.read_parquet(out_path)
    _check_formal_inputs()
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    candidates = _formal_candidates()
    month_dates = pd.DatetimeIndex(fwd.index)
    ic = pd.DataFrame(index=month_dates, columns=[c["name"] for c in candidates], dtype="float32")
    for cand in candidates:
        name = cand["name"]
        print(f"[formal-ic] {name}", flush=True)
        by_year = []
        for year in YEARS:
            path = cand["path_by_year"][year]
            frame = pd.read_parquet(path)
            frame.index = pd.to_datetime(frame.index)
            frame = frame.sort_index().sort_index(axis=1)
            frame = frame.loc[frame.index.intersection(month_dates)]
            by_year.append(frame)
        score = pd.concat(by_year).sort_index()
        if score.index.has_duplicates:
            score = score.groupby(level=0).last().sort_index()
        for dt in score.index.intersection(month_dates):
            ic.loc[dt, name] = _rank_ic(score.loc[dt], fwd.loc[dt])
        del by_year, score
        gc.collect()
    ic = ic.astype("float32")
    ic.to_parquet(out_path)
    return ic


def _read_weak_month_end(path: Path, month_dates: pd.DatetimeIndex) -> pd.DataFrame:
    return pd.read_parquet(
        path,
        columns=["date", "order_book_id", *WEAK_COLS],
        filters=[("date", "in", list(pd.to_datetime(month_dates)))],
    )


def _compute_weak_monthly_ic(fwd: pd.DataFrame, force: bool = False) -> pd.DataFrame:
    out_path = OUT_ROOT / "monthly_ic_weak.parquet"
    if out_path.exists() and not force:
        return pd.read_parquet(out_path)
    _check_weak_inputs()
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    month_dates = pd.DatetimeIndex(fwd.index)
    columns = [cand["name"] for cand in _weak_candidates()]
    ic = pd.DataFrame(index=month_dates, columns=columns, dtype="float32")
    for dataset in DATASETS:
        for seed in SEEDS:
            print(f"[weak-ic] {dataset} seed={seed}", flush=True)
            pieces = []
            for year in YEARS:
                path = WEAK_SERVING / dataset / str(year) / f"seed_{seed}_weak.parquet"
                frame = _read_weak_month_end(path, month_dates)
                if frame.empty:
                    continue
                frame["date"] = pd.to_datetime(frame["date"])
                pieces.append(frame)
            if not pieces:
                continue
            all_month_rows = pd.concat(pieces, ignore_index=True)
            all_month_rows = all_month_rows[all_month_rows["date"].isin(month_dates)]
            for dt, grp in all_month_rows.groupby("date", sort=True):
                ret_rank = fwd.loc[pd.Timestamp(dt)].dropna().rank(pct=True)
                grp = grp.set_index("order_book_id")
                common = grp.index.intersection(ret_rank.index)
                if len(common) < MONTHLY_RETURN_MIN_STOCKS:
                    continue
                weak_values = grp.loc[common, list(WEAK_COLS)]
                weak_ranks = weak_values.rank(pct=True)
                vals = weak_ranks.corrwith(ret_rank.loc[common]).astype("float32")
                for weak_col, value in vals.items():
                    ic.loc[pd.Timestamp(dt), f"weak__{dataset}__seed{seed}__{weak_col}"] = value
            del pieces, all_month_rows
            gc.collect()
    ic = ic.astype("float32")
    ic.to_parquet(out_path)
    return ic


def _score_history(hist: pd.DataFrame, min_history: int) -> pd.Series:
    count = hist.notna().sum(axis=0)
    mean = hist.mean(axis=0, skipna=True)
    std = hist.std(axis=0, skipna=True, ddof=0)
    score = mean / std.replace(0.0, np.nan)
    score = score.where(std > 0.0, mean)
    score[count < int(min_history)] = np.nan
    return score.replace([np.inf, -np.inf], np.nan).dropna()


def _build_weight_schedule(
    ic: pd.DataFrame,
    return_end: pd.Series,
    daily_dates: pd.DatetimeIndex,
    *,
    top_k: int,
    lookback_months: int,
    min_history: int,
    positive_only: bool,
    warmup_mode: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    ic = ic.sort_index()
    return_end = pd.to_datetime(return_end).sort_index()
    daily_dates = pd.DatetimeIndex(daily_dates).sort_values()
    columns = list(ic.columns)
    weights = pd.DataFrame(0.0, index=daily_dates, columns=columns, dtype="float32")
    log_rows: list[dict] = []

    cached_by_signature: dict[tuple[pd.Timestamp | None, ...], pd.Series] = {}
    for dt in daily_dates:
        eligible_months = return_end.index[return_end < dt]
        signature = tuple(pd.Timestamp(x) for x in eligible_months[-lookback_months:])
        if signature in cached_by_signature:
            w = cached_by_signature[signature]
        else:
            if len(signature) == 0:
                selected = pd.Series(dtype="float64")
            else:
                hist = ic.loc[list(signature)]
                scores = _score_history(hist, min_history=min_history)
                if positive_only:
                    scores = scores[scores > 0.0]
                selected = scores.nlargest(int(top_k))
            if selected.empty:
                if warmup_mode == "equal_all":
                    w = pd.Series(1.0 / len(columns), index=columns, dtype="float64")
                elif warmup_mode == "equal_topk_by_name":
                    names = columns[: int(top_k)]
                    w = pd.Series(1.0 / len(names), index=names, dtype="float64")
                else:
                    w = pd.Series(dtype="float64")
            else:
                raw = selected.clip(lower=0.0)
                if raw.sum() <= 0.0:
                    w = pd.Series(1.0 / len(selected), index=selected.index, dtype="float64")
                else:
                    w = (raw / raw.sum()).astype("float64")
            cached_by_signature[signature] = w
        if not w.empty:
            weights.loc[dt, w.index] = w.astype("float32")

    month_keys = pd.DatetimeIndex(daily_dates.to_series().groupby([daily_dates.year, daily_dates.month]).last().values)
    for dt in month_keys:
        if dt not in weights.index:
            continue
        row = weights.loc[dt]
        selected = row[row > 0.0].sort_values(ascending=False)
        log_rows.append(
            {
                "asof_date": dt,
                "n_selected": int(len(selected)),
                "top_k": int(top_k),
                "weight_sum": float(selected.sum()),
                "selected": json.dumps(list(selected.index), ensure_ascii=False),
                "weights": json.dumps({k: float(v) for k, v in selected.items()}, ensure_ascii=False),
            }
        )
    return weights, pd.DataFrame(log_rows)


def _save_weight_outputs(kind: str, weights: pd.DataFrame, selected_log: pd.DataFrame) -> None:
    (OUT_ROOT / f"{kind}_weight_schedule.parquet").parent.mkdir(parents=True, exist_ok=True)
    weights.to_parquet(OUT_ROOT / f"{kind}_weight_schedule.parquet")
    selected_log.to_csv(OUT_ROOT / f"{kind}_selected_factors_monthly.csv", index=False)


def _accumulate_weighted_wide(
    num: pd.DataFrame | None,
    den: pd.DataFrame | None,
    ranked: pd.DataFrame,
    date_weight: pd.Series,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    w = pd.Series(date_weight, index=ranked.index).fillna(0.0).astype("float32")
    active = w > 0.0
    if not bool(active.any()):
        empty = ranked.iloc[0:0]
        if num is None:
            return empty.copy(), empty.copy()
        return num, den
    ranked = ranked.loc[active]
    w = w.loc[active]
    valid = ranked.notna()
    add_num = ranked.fillna(0.0).mul(w, axis=0).astype("float32")
    add_den = valid.astype("float32").mul(w, axis=0).astype("float32")
    if num is None:
        return add_num, add_den
    return num.add(add_num, fill_value=0.0), den.add(add_den, fill_value=0.0)


def _aggregate_formal(weights: pd.DataFrame, *, force: bool = False) -> Path:
    out_dir = OUT_ROOT / "rotation_formal_top5_oos_serving_2018_2026"
    score_path = out_dir / "score.parquet"
    if score_path.exists() and not force:
        return score_path
    out_dir.mkdir(parents=True, exist_ok=True)
    pieces = []
    for year in YEARS:
        print(f"[formal-aggregate] year={year}", flush=True)
        year_dates = weights.index[weights.index.year == year]
        num: pd.DataFrame | None = None
        den: pd.DataFrame | None = None
        for dataset in DATASETS:
            for seed in SEEDS:
                name = f"formal__{dataset}__seed{seed}"
                w = weights.loc[year_dates, name]
                if not bool((w > 0.0).any()):
                    continue
                path = SERVING / dataset / str(year) / f"seed_{seed}_score.parquet"
                frame = pd.read_parquet(path)
                frame.index = pd.to_datetime(frame.index)
                frame = frame.sort_index().sort_index(axis=1)
                frame = frame.loc[frame.index.intersection(year_dates)]
                ranked = _row_rank(frame)
                num, den = _accumulate_weighted_wide(num, den, ranked, w.reindex(ranked.index))
                print(f"  loaded {name}", flush=True)
                del frame, ranked
                gc.collect()
        if num is None or den is None:
            raise RuntimeError(f"no formal weights for {year}")
        score = (num / den.replace(0.0, np.nan)).astype("float32")
        score = score.sort_index().sort_index(axis=1)
        pieces.append(score)
        print(f"[formal-aggregate] year={year} shape={score.shape}", flush=True)
        del num, den, score
        gc.collect()
    all_score = pd.concat(pieces).sort_index().sort_index(axis=1)
    if all_score.index.has_duplicates:
        all_score = all_score.groupby(level=0).last().sort_index()
    all_score.to_parquet(score_path)
    return score_path


def _weak_file_selected_cols(weights: pd.DataFrame, year: int, dataset: str, seed: int) -> list[str]:
    year_dates = weights.index[weights.index.year == year]
    cols = []
    for weak_col in WEAK_COLS:
        name = f"weak__{dataset}__seed{seed}__{weak_col}"
        if name in weights.columns and bool((weights.loc[year_dates, name] > 0.0).any()):
            cols.append(weak_col)
    return cols


def _aggregate_weak(weights: pd.DataFrame, *, force: bool = False) -> Path:
    out_dir = OUT_ROOT / "rotation_weak_top30_oos_serving_2018_2026"
    score_path = out_dir / "score.parquet"
    if score_path.exists() and not force:
        return score_path
    out_dir.mkdir(parents=True, exist_ok=True)
    pieces = []
    for year in YEARS:
        print(f"[weak-aggregate] year={year}", flush=True)
        year_dates = weights.index[weights.index.year == year]
        num: pd.DataFrame | None = None
        den: pd.DataFrame | None = None
        for dataset in DATASETS:
            for seed in SEEDS:
                use_cols = _weak_file_selected_cols(weights, year, dataset, seed)
                if not use_cols:
                    continue
                path = WEAK_SERVING / dataset / str(year) / f"seed_{seed}_weak.parquet"
                frame = pd.read_parquet(path, columns=["date", "order_book_id", *use_cols])
                frame["date"] = pd.to_datetime(frame["date"])
                frame = frame[frame["date"].isin(year_dates)].sort_values(["date", "order_book_id"], kind="mergesort")
                if frame.empty:
                    continue
                ranked = frame.groupby("date", sort=False)[use_cols].rank(pct=True).astype("float32")
                add_num = np.zeros(len(frame), dtype="float32")
                add_den = np.zeros(len(frame), dtype="float32")
                date_values = pd.to_datetime(frame["date"])
                for weak_col in use_cols:
                    name = f"weak__{dataset}__seed{seed}__{weak_col}"
                    w_by_date = weights.loc[year_dates, name]
                    w = date_values.map(w_by_date).fillna(0.0).to_numpy(dtype="float32")
                    vals = ranked[weak_col].to_numpy(dtype="float32")
                    valid = ~np.isnan(vals)
                    if valid.any():
                        add_num[valid] += vals[valid] * w[valid]
                        add_den[valid] += w[valid]
                key = pd.DataFrame(
                    {
                        "date": frame["date"].to_numpy(),
                        "order_book_id": frame["order_book_id"].to_numpy(),
                        "num": add_num,
                        "den": add_den,
                    }
                )
                file_num = key.pivot(index="date", columns="order_book_id", values="num").sort_index().sort_index(axis=1)
                file_den = key.pivot(index="date", columns="order_book_id", values="den").sort_index().sort_index(axis=1)
                file_num = file_num.fillna(0.0).astype("float32")
                file_den = file_den.fillna(0.0).astype("float32")
                if num is None:
                    num, den = file_num, file_den
                else:
                    num = num.add(file_num, fill_value=0.0)
                    den = den.add(file_den, fill_value=0.0)
                print(f"  loaded {dataset} seed={seed} cols={len(use_cols)}", flush=True)
                del frame, ranked, key, file_num, file_den, add_num, add_den
                gc.collect()
        if num is None or den is None:
            raise RuntimeError(f"no weak weights for {year}")
        score = (num / den.replace(0.0, np.nan)).astype("float32")
        score = score.sort_index().sort_index(axis=1)
        pieces.append(score)
        print(f"[weak-aggregate] year={year} shape={score.shape}", flush=True)
        del num, den, score
        gc.collect()
    all_score = pd.concat(pieces).sort_index().sort_index(axis=1)
    if all_score.index.has_duplicates:
        all_score = all_score.groupby(level=0).last().sort_index()
    all_score.to_parquet(score_path)
    return score_path


@contextmanager
def _limited_group_backtest_workers(max_workers: int):
    import concurrent.futures.process as cf_process
    import quant_core.factor.rqalpha_group_backtest as group_backtest

    original = group_backtest.run_factor_group_backtests
    original_sysconf = cf_process.os.sysconf

    def patched_sysconf(name):
        if name == "SC_SEM_NSEMS_MAX":
            try:
                return original_sysconf(name)
            except PermissionError:
                return -1
        return original_sysconf(name)

    def wrapped(*args, **kwargs):
        kwargs.setdefault("max_workers", int(max_workers))
        return original(*args, **kwargs)

    cf_process.os.sysconf = patched_sysconf
    group_backtest.run_factor_group_backtests = wrapped
    try:
        yield
    finally:
        cf_process.os.sysconf = original_sysconf
        group_backtest.run_factor_group_backtests = original


def _run_backtest(score_path: Path, out_dir: Path, backtest_workers: int) -> None:
    params = json.loads((FORMAL_BT / "params.json").read_text(encoding="utf-8"))
    params["start"] = START
    params["end"] = END
    params["universe"] = "all_market"
    params["benchmark"] = "中证全指"
    params["write_processed_score"] = True
    with _limited_group_backtest_workers(int(backtest_workers)):
        run_score_backtest(score_path, out_dir, params, write_legacy=True, write_charts=True)


def _summary_row(label: str, path: Path, method: str) -> dict:
    summ = pd.read_parquet(path / "summary.parquet").iloc[0].to_dict()
    lm = pd.read_parquet(path / "long_method_summary.parquet")
    gs = pd.read_parquet(path / "group_summary.parquet")
    g19 = float(gs.loc[gs["group"] == "G19", "cumulative_return"].iloc[0])
    g20 = float(gs.loc[gs["group"] == "G20", "cumulative_return"].iloc[0])
    row = lm[lm["long_method"] == method].iloc[0].to_dict()
    return {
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


def _collect_summary(items: list[tuple[str, Path]]) -> pd.DataFrame:
    rows = []
    for label, path in items:
        if not (path / "summary.parquet").exists():
            raise FileNotFoundError(f"missing summary for {label}: {path}")
        for method in ("group_top", "top100"):
            rows.append(_summary_row(label, path, method))
    return pd.DataFrame(rows)


def _write_comparison(*, include_weak_rotation: bool) -> None:
    items = [
        ("rotation_formal_top5", OUT_ROOT / "rotation_formal_top5_oos_serving_2018_2026"),
        ("equal15_seed_rank", EQUAL15_BT),
        ("dataset5_xgb_equal3", DATASET5_BT),
        ("formal_xgb_score_only", FORMAL_BT),
        ("remote_hy_scores_v3", V3_BT),
    ]
    if include_weak_rotation:
        items.insert(1, ("rotation_weak_top30", OUT_ROOT / "rotation_weak_top30_oos_serving_2018_2026"))
        items.insert(2, ("weak_equal960_rank", WEAK_EQUAL960_BT))
        items.insert(-1, ("weak_xgb_full", WEAK_XGB_BT))
    summary = _collect_summary(items)
    summary_path = OUT_ROOT / "stage_serving_rotation_vs_prior_long_pool_summary_20180102_20260525.csv"
    summary.to_csv(summary_path, index=False)

    yearly = []
    for label, path in items:
        frame = pd.read_parquet(path / "summary_by_year.parquet").copy()
        frame.insert(0, "factor", label)
        yearly.append(frame)
    yearly_path = OUT_ROOT / "stage_serving_rotation_vs_prior_yearly_summary_20180102_20260525.csv"
    pd.concat(yearly, ignore_index=True).to_csv(yearly_path, index=False)

    plt.rcParams["font.sans-serif"] = ["Arial Unicode MS", "Heiti TC", "STHeiti", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    colors = {
        "rotation_formal_top5": "#0284c7",
        "rotation_weak_top30": "#ea580c",
        "weak_equal960_rank": "#f59e0b",
        "equal15_seed_rank": "#059669",
        "dataset5_xgb_equal3": "#7c3aed",
        "formal_xgb_score_only": "#2563eb",
        "weak_xgb_full": "#9333ea",
        "remote_hy_scores_v3": "#dc2626",
    }
    labels = {
        "rotation_formal_top5": "rotation formal top5",
        "rotation_weak_top30": "rotation weak top30",
        "weak_equal960_rank": "weak960 equal",
        "equal15_seed_rank": "equal15 seed",
        "dataset5_xgb_equal3": "dataset5 XGB eq3",
        "formal_xgb_score_only": "formal XGB",
        "weak_xgb_full": "weak XGB",
        "remote_hy_scores_v3": "v3",
    }
    navs = {label: pd.read_parquet(path / "long_nav.parquet") for label, path in items}
    common = None
    for nav in navs.values():
        common = nav.index if common is None else common.intersection(nav.index)
    if common is None or len(common) == 0:
        raise RuntimeError("empty common nav dates")
    common = common.sort_values()
    navs = {label: nav.loc[common] for label, nav in navs.items()}

    plots = [
        ("group_top_long_nav", "G20 long absolute NAV", "stage_serving_rotation_group_top_long_nav_20180102_20260525.png", "NAV"),
        ("group_top_relative_nav", "G20 long relative NAV", "stage_serving_rotation_group_top_relative_nav_20180102_20260525.png", "Relative NAV"),
        ("top100_long_nav", "Top100 absolute NAV", "stage_serving_rotation_top100_long_nav_20180102_20260525.png", "NAV"),
        ("top100_relative_nav", "Top100 relative NAV", "stage_serving_rotation_top100_relative_nav_20180102_20260525.png", "Relative NAV"),
    ]
    for col, title, filename, ylabel in plots:
        fig, ax = plt.subplots(figsize=(12, 5.8), dpi=150)
        for label, nav in navs.items():
            ax.plot(nav.index, nav[col], label=labels[label], color=colors[label], linewidth=1.15)
        ax.set_title(f"{title} (2018-01-02~2026-05-25)")
        ax.set_ylabel(ylabel)
        ax.grid(True, alpha=0.25)
        ax.legend(loc="best", fontsize=8)
        fig.tight_layout()
        fig.savefig(OUT_ROOT / filename)
        plt.close(fig)

    fig, axes = plt.subplots(2, 2, figsize=(15, 9), dpi=150, sharex=True)
    for ax, (col, title, _filename, ylabel) in zip(axes.ravel(), plots, strict=True):
        for label, nav in navs.items():
            ax.plot(nav.index, nav[col], label=labels[label], color=colors[label], linewidth=1.05)
        ax.set_title(title)
        ax.set_ylabel(ylabel)
        ax.grid(True, alpha=0.25)
        ax.legend(loc="best", fontsize=7)
    fig.suptitle("Stage serving monthly factor rotation vs prior aggregation strategies", y=1.01)
    fig.tight_layout()
    fig.savefig(OUT_ROOT / "stage_serving_rotation_long_pool_nav_panel_20180102_20260525.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 5.5), dpi=150)
    for label, path in items:
        groups = pd.read_parquet(path / "group_summary.parquet")
        ax.plot(
            np.arange(1, len(groups) + 1),
            groups["cumulative_return"].astype(float),
            marker="o",
            linewidth=1.05,
            markersize=3,
            label=labels[label],
            color=colors[label],
        )
    ax.set_title("Group cumulative return")
    ax.set_xlabel("Group")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best", fontsize=7)
    fig.tight_layout()
    fig.savefig(OUT_ROOT / "stage_serving_rotation_group_cumulative_return_20180102_20260525.png")
    plt.close(fig)

    print("[compare] wrote", summary_path, flush=True)
    print("[compare] wrote", yearly_path, flush=True)
    print("[summary]\n" + summary.to_string(index=False, float_format=lambda x: f"{x:.6f}"), flush=True)


def _write_manifest(args: argparse.Namespace, score_paths: dict[str, Path]) -> None:
    manifest = {
        "created_at": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
        "start": START,
        "end": END,
        "universe_for_factor_selection": "all available stocks in stage serving score files",
        "selection_metric": "rolling monthly all-stock rankIC IR, computed from month-end score vs next month-end returns",
        "pit_rule": "daily weights only use monthly IC observations whose return_end is strictly earlier than the score date",
        "lookback_months": int(args.lookback_months),
        "min_history": int(args.min_history),
        "positive_only": bool(args.positive_only),
        "warmup_mode": args.warmup_mode,
        "formal": {"top_k": int(args.formal_top_k), "candidate_count": 15},
        "weak": {"top_k": int(args.weak_top_k), "candidate_count": 960},
        "score_paths": {key: str(path) for key, path in score_paths.items()},
    }
    (OUT_ROOT / "stage_serving_rotation_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--formal-top-k", type=int, default=5)
    parser.add_argument("--weak-top-k", type=int, default=30)
    parser.add_argument("--lookback-months", type=int, default=12)
    parser.add_argument("--min-history", type=int, default=3)
    parser.add_argument("--positive-only", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--warmup-mode", choices=["equal_all", "equal_topk_by_name", "none"], default="equal_all")
    parser.add_argument("--backtest-workers", type=int, default=2)
    parser.add_argument("--force-ic", action="store_true")
    parser.add_argument("--force-score", action="store_true")
    parser.add_argument("--aggregate-only", action="store_true")
    parser.add_argument("--backtest-only", action="store_true")
    parser.add_argument("--compare-only", action="store_true")
    parser.add_argument("--formal-only", action="store_true")
    args = parser.parse_args()

    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    formal_score_path = OUT_ROOT / "rotation_formal_top5_oos_serving_2018_2026/score.parquet"
    weak_score_path = OUT_ROOT / "rotation_weak_top30_oos_serving_2018_2026/score.parquet"

    if not args.compare_only and not args.backtest_only:
        close = _load_close()
        trade_dates = pd.DatetimeIndex(close.index)
        month_ends = _month_ends(trade_dates)
        fwd, return_end = _monthly_forward_returns(close, month_ends)
        daily_dates = trade_dates[(trade_dates >= pd.Timestamp(START)) & (trade_dates <= pd.Timestamp(END))]

        formal_ic = _compute_formal_monthly_ic(fwd, force=args.force_ic)
        formal_weights, formal_log = _build_weight_schedule(
            formal_ic,
            return_end,
            daily_dates,
            top_k=args.formal_top_k,
            lookback_months=args.lookback_months,
            min_history=args.min_history,
            positive_only=args.positive_only,
            warmup_mode=args.warmup_mode,
        )
        _save_weight_outputs("formal", formal_weights, formal_log)
        formal_score_path = _aggregate_formal(formal_weights, force=args.force_score)

        score_paths = {"formal": formal_score_path}
        if not args.formal_only:
            weak_ic = _compute_weak_monthly_ic(fwd, force=args.force_ic)
            weak_weights, weak_log = _build_weight_schedule(
                weak_ic,
                return_end,
                daily_dates,
                top_k=args.weak_top_k,
                lookback_months=args.lookback_months,
                min_history=args.min_history,
                positive_only=args.positive_only,
                warmup_mode=args.warmup_mode,
            )
            _save_weight_outputs("weak", weak_weights, weak_log)
            weak_score_path = _aggregate_weak(weak_weights, force=args.force_score)
            score_paths["weak"] = weak_score_path
        _write_manifest(args, score_paths)
        print(f"[aggregate] done in {time.time() - t0:.1f}s", flush=True)

    if args.aggregate_only:
        return

    if not args.compare_only:
        if not formal_score_path.exists():
            raise FileNotFoundError(formal_score_path)
        print("[backtest] formal rotation", flush=True)
        _run_backtest(formal_score_path, OUT_ROOT / "rotation_formal_top5_oos_serving_2018_2026", args.backtest_workers)
        if not args.formal_only:
            if not weak_score_path.exists():
                raise FileNotFoundError(weak_score_path)
            print("[backtest] weak rotation", flush=True)
            _run_backtest(weak_score_path, OUT_ROOT / "rotation_weak_top30_oos_serving_2018_2026", args.backtest_workers)

    _write_comparison(include_weak_rotation=not args.formal_only)
    print(f"[all done] {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
