"""Phase 3 — 回测 daily/weekly/merged 树因子 + 华源 v3, 对比 G20 多头组。

本地 .venv 跑 (run_score_backtest 依赖 rqalpha + 本地 matrix)。canonical P13 口径:
  n_groups=20 (→G20 顶组多头), rebalance_mode=month_end (月末信号 T+1 建仓), direction=high, 千1.5 费率。
v3 (.data/matrix/remote_hy_scores_v3) 双索引 ann/biz + .SZ/.SH symbol → 归一成 wide [Timestamp x order_book_id]。

用法: python backtest_r4.py            # 回测全部 4 个 + 输出对比表
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]   # exploration→multifreq→panyue→factor→AlchemistQuantHub
sys.path.insert(0, str(ROOT))
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest   # noqa: E402

ROUND = ROOT / "factor/panyue/xlstm_factorvae_multifreq/rounds/r5"
TREE = ROUND / "results/stage2_tree_subset"
OUT = ROUND / "results/stage2_tree_backtest"
V3 = ROOT / ".data/matrix/remote_hy_scores_v3.parquet"
START, END = "2018-01-01", "2026-06-30"


def _rq_symbol(s: str) -> str:
    if s.endswith(".SZ"):
        return s[:-3] + ".XSHE"
    if s.endswith(".SH"):
        return s[:-3] + ".XSHG"
    return s


def _load_v3_wide() -> Path:
    """v3 matrix → wide [Timestamp x order_book_id] 临时 parquet。"""
    df = pd.read_parquet(V3)
    ann = pd.to_datetime(df.index.get_level_values("ann_date"), format="%Y%m%d")
    df = df.copy()
    df.index = ann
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


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    # r5 对比 (2026-07-02): base(=a6) / sh10(双horizon) / sh20lg30(长短分离) / daily_a6(日频30日窗) vs 华源 v3。缺的 SKIP。
    targets = {
        "base": TREE / "formal_weekly_r5_base_factor.parquet",           # r5 基线 = a6 (weekly, 6α6risk, 单horizon 20/20)
        "sh10": TREE / "formal_weekly_r5_sh10_factor.parquet",           # 双horizon L_mse←10d / L_r2←20d
        "sh20lg30": TREE / "formal_weekly_r5_sh20lg30_factor.parquet",   # 长短分离 L_mse←20d / L_r2←30d (月度调仓专用)
        "daily_a6": TREE / "formal_daily_gru_a6_factor.parquet",         # 日频 a6: 同架构, 数据集daily + 回看30交易日(非30周)
        "v3": _load_v3_wide(),                                           # 华源 v3 / 目标
    }
    rows = []
    navs = {}
    for name, sp in targets.items():
        if not sp.exists():
            print(f"SKIP {name}: {sp} 不存在"); continue
        od = OUT / name
        od.mkdir(parents=True, exist_ok=True)
        # 每集只在自己真实日期范围内回测: run_score_backtest 会把因子最后分数前向填充到 end,
        # 短窗口因子 (daily60/weekly60/intraday 仅覆盖早期年份) 若用全局 END=2025 会被 stale 分数污染。
        fdf = pd.read_parquet(sp)
        fidx = fdf.index.get_level_values(0) if isinstance(fdf.index, pd.MultiIndex) else fdf.index
        fidx = pd.to_datetime(fidx)
        f_start = max(pd.Timestamp(START), fidx.min()).strftime("%Y-%m-%d")
        f_end = min(pd.Timestamp(END), fidx.max()).strftime("%Y-%m-%d")
        params = FactorScoreBacktestParams(
            n_groups=20, start=f_start, end=f_end, rebalance_mode="month_end",
            direction="high", standardize="rank_pct",
        )
        run_score_backtest(sp, od, params, write_legacy=True, write_charts=False)
        summary = pd.read_parquet(od / "summary.parquet").iloc[0].to_dict()
        row = {"factor": name}
        row.update(_g20(od))
        for k in ("rank_ic_mean", "rank_icir", "long_short_cumulative_return", "long_excess_annual"):
            if k in summary:
                row[k] = summary[k]
        rows.append(row)
        gn = od / "group_nav.parquet"
        if gn.exists():
            navs[name] = pd.read_parquet(gn)
        print(f"[{name}] G20 累计={row.get('g20_cumulative_return')}")
    res = pd.DataFrame(rows)
    res.to_parquet(OUT / "comparison.parquet")
    print("\n===== G20 多头组对比 (各集真实范围) =====")
    print(res.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
