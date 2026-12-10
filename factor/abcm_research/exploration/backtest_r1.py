"""abcm_research — G20 对比回测: r1 基线 (seq150) vs r2 忠实复刻 vs 华源 v3。

代码源: xlstm_factorvae_multifreq/exploration/backtest_r5.py (2026-07-07 迁移, 仅改路径/因子清单)。
本地 .venv 跑 (run_score_backtest 依赖 rqalpha + 本地 matrix)。canonical P13 口径:
  n_groups=20 (→G20 顶组多头), rebalance_mode=month_end/week_end, direction=high。
  ⚠️ run_score_backtest 因子分层为零费率毛收益 (GROSS), 报数须注明 (见记忆 run-score-backtest-gross-nofee)。
v3 (.data/matrix/remote_hy_scores_v3) 双索引 ann/biz + .SZ/.SH symbol → 归一成 wide [Timestamp x order_book_id]。
滚动相关性: 三因子两两逐日截面 Spearman rank IC + 60 日滚动均值。

用法: python backtest_r1.py            # 月度+周度 G20 + 滚动相关性
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]   # exploration→multifreq→panyue→factor→AlchemistQuantHub
sys.path.insert(0, str(ROOT))
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest   # noqa: E402

ROUND = ROOT / "factor/panyue/abcm_research/rounds/r1"
TREE = ROUND / "results/stage2_tree_subset"
R2_TREE = ROOT / "factor/panyue/abcm_research/rounds/r2/results/stage2_tree_subset"
R2_ROUND = ROOT / "factor/panyue/abcm_research/rounds/r2"
OUT = R2_ROUND / "results/stage2_tree_backtest"
V3 = ROOT / ".data/raw/remote_factor/hy/scores_v3/score.parquet"
START, END = "2018-01-01", "2026-06-30"
ROLL_WINDOW = 60  # 滚动相关性窗口 (交易日)


def _rq_symbol(s: str) -> str:
    if s.endswith(".SZ"):
        return s[:-3] + ".XSHE"
    if s.endswith(".SH"):
        return s[:-3] + ".XSHG"
    return s


def _load_v3_wide() -> Path:
    """v3 raw score → wide [Timestamp x order_book_id] 临时 parquet。"""
    df = pd.read_parquet(V3)
    if isinstance(df.index, pd.MultiIndex):
        dates = pd.to_datetime(df.index.get_level_values("ann_date"), format="%Y%m%d")
    else:
        dates = pd.to_datetime(df.index.astype(str), format="%Y%m%d")
    df = df.copy()
    df.index = dates
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df.columns = [_rq_symbol(c) for c in df.columns]
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / "v3_score.parquet"
    df.to_parquet(p)
    return p


def _g20(out_dir: Path) -> dict:
    g = pd.read_parquet(out_dir / "group_summary.parquet")
    row = g.loc[g["group"] == "G20"].iloc[0].to_dict()
    return {f"g20_{k}": v for k, v in row.items() if k != "group"}


def _run_one(name: str, sp: Path, mode: str, rebalance_mode: str,
             rebalance_period: int | None = None) -> dict | None:
    """跑单个 factor × rebalance_mode 的 G20 回测, 返回指标行。"""
    od = OUT / f"{name}_{mode}"
    od.mkdir(parents=True, exist_ok=True)
    fdf = pd.read_parquet(sp)
    fidx = fdf.index.get_level_values(0) if isinstance(fdf.index, pd.MultiIndex) else fdf.index
    fidx = pd.to_datetime(fidx)
    f_start = max(pd.Timestamp(START), fidx.min()).strftime("%Y-%m-%d")
    f_end = min(pd.Timestamp(END), fidx.max()).strftime("%Y-%m-%d")
    params = FactorScoreBacktestParams(
        n_groups=20, start=f_start, end=f_end, rebalance_mode=rebalance_mode,
        rebalance_period=rebalance_period,
        direction="high", standardize="rank_pct",
        fuzzy_rebalance_start=False,
    )
    run_score_backtest(sp, od, params, write_legacy=True, write_charts=True, max_workers=4)
    summary = pd.read_parquet(od / "summary.parquet").iloc[0].to_dict()
    row = {"factor": name, "rebalance": mode}
    row.update(_g20(od))
    for k in ("rank_ic_mean", "rank_icir", "long_short_cumulative_return", "long_excess_annual"):
        if k in summary:
            row[k] = summary[k]
    print(f"[{name}/{mode}] G20 累计={row.get('g20_cumulative_return')}")
    return row


def _load_wide(sp: Path) -> pd.DataFrame:
    """加载因子 score parquet → wide [Timestamp x order_book_id]。"""
    df = pd.read_parquet(sp)
    if isinstance(df.index, pd.MultiIndex):
        level_names = list(df.index.names)
        date_level = next((n for n in level_names if n and "date" in n.lower()), level_names[0])
        df = df.reset_index()
        df = df.set_index(date_level)
        df = df.drop(columns=[c for c in df.columns if "date" in c.lower() and c != date_level], errors="ignore")
    df.index = pd.to_datetime(df.index)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df


def _rolling_corr(scores: dict[str, pd.DataFrame], window: int = ROLL_WINDOW) -> pd.DataFrame:
    """三因子两两逐日截面 Spearman rank IC + 滚动均值。"""
    dates = None
    for df in scores.values():
        d = set(df.index)
        dates = d if dates is None else dates & d
    dates = sorted(dates)

    pairs = [("r2_faithful", "seq150"), ("r2_faithful", "v3"), ("seq150", "v3")]
    cols = {}
    for a, b in pairs:
        if a not in scores or b not in scores:
            continue
        da = scores[a].loc[dates]
        db = scores[b].loc[dates]
        daily_ic = {}
        for dt in dates:
            common = da.columns.intersection(db.columns)
            if len(common) < 10:
                continue
            ra = da.loc[dt, common].rank()
            rb = db.loc[dt, common].rank()
            ic = ra.corr(rb)
            if np.isfinite(ic):
                daily_ic[dt] = ic
        s = pd.Series(daily_ic, name=f"{a}_vs_{b}")
        cols[s.name] = s.rolling(window, min_periods=20).mean()
    result = pd.DataFrame(cols)
    result.index.name = "date"
    return result


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    v3_path = _load_v3_wide()
    targets = {
        "seq150": TREE / "formal_weekly_r6_seq150_factor.parquet",       # r1 基线
        "r2_faithful": R2_TREE / "formal_weekly_r2_faithful_factor.parquet",  # r2 忠实 week 路复刻
        "v3": v3_path,                                                    # 华源 v3 / 目标
    }

    # 1. G20 回测 (月度 + 周度)
    modes = [
        ("monthly", "month_end", None),
        ("weekly", "fixed_interval", 5),
    ]
    rows = []
    for name, sp in targets.items():
        if not sp.exists():
            print(f"SKIP {name}: {sp} 不存在"); continue
        for mode_label, rb_mode, rb_period in modes:
            row = _run_one(name, sp, mode_label, rb_mode, rb_period)
            if row:
                rows.append(row)

    res = pd.DataFrame(rows)
    res.to_parquet(OUT / "comparison.parquet")
    print("\n===== G20 多头组对比 (各集真实范围, GROSS 零费率) =====")
    print(res.to_string(index=False))

    # 2. 滚动相关性
    scores = {}
    for name, sp in targets.items():
        if sp.exists():
            scores[name] = _load_wide(sp)
    if len(scores) >= 2:
        rc = _rolling_corr(scores)
        rc.to_parquet(OUT / "rolling_corr.parquet")
        print(f"\n===== 滚动相关性 ({ROLL_WINDOW}日窗口, 逐日截面 Spearman rank IC) =====")
        for col in rc.columns:
            print(f"  {col}: 均值={rc[col].mean():.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
