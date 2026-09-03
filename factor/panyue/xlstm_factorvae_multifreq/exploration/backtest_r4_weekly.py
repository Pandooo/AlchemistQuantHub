"""Phase 3 周度补充回测 — a6 + 华源 v3, 周度调仓多头走势 (P13: 5交易日/T+1收盘/千1.5)。
月度版见 backtest_r4.py; 本脚本只测 a6/v3, fixed_interval period=5, 输出到独立 _weekly 目录, 不覆盖月度产物。
用法: python backtest_r4_weekly.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest  # noqa: E402
import backtest_r4 as BT          # noqa: E402  复用 _load_v3_wide / _g20 / TREE

ROUND = ROOT / "factor/panyue/xlstm_factorvae_multifreq/rounds/r4"
TREE = ROUND / "results/stage2_tree_subset"
OUT = ROUND / "results/stage2_weekly_backtest"
START, END = "2018-01-01", "2026-06-30"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    targets = {
        "a6": TREE / "formal_weekly_r1_rgru_astgnn_a6_factor.parquet",   # a6 (6α+6risk 等权)
        "v3": BT._load_v3_wide(),                                        # 华源 v3
    }
    rows, navs = [], {}
    for name, sp in targets.items():
        if not sp.exists():
            print(f"SKIP {name}: {sp} 不存在"); continue
        od = OUT / name
        od.mkdir(parents=True, exist_ok=True)
        fdf = pd.read_parquet(sp)
        fidx = fdf.index.get_level_values(0) if isinstance(fdf.index, pd.MultiIndex) else fdf.index
        fidx = pd.to_datetime(fidx)
        f_start = max(pd.Timestamp(START), fidx.min()).strftime("%Y-%m-%d")
        f_end = min(pd.Timestamp(END), fidx.max()).strftime("%Y-%m-%d")
        params = FactorScoreBacktestParams(
            n_groups=20, start=f_start, end=f_end,
            rebalance_mode="fixed_interval", rebalance_period=5,   # 周度 = 5 交易日
            entry_lag=1, direction="high", standardize="rank_pct",
            fuzzy_rebalance_start=False,                           # 单一调仓时点 (不跑多起点平均, 用户 2026-06-30)
        )
        run_score_backtest(sp, od, params, write_legacy=True, write_charts=False)
        summary = pd.read_parquet(od / "summary.parquet").iloc[0].to_dict()
        row = {"factor": name}
        row.update(BT._g20(od))
        for k in ("rank_ic_mean", "rank_icir", "long_short_cumulative_return", "long_excess_annual"):
            if k in summary:
                row[k] = summary[k]
        rows.append(row)
        gn = od / "long_nav.parquet"
        if gn.exists():
            navs[name] = pd.read_parquet(gn)
        print(f"[{name}] 周度 G20 累计={row.get('g20_cumulative_return')}")
    res = pd.DataFrame(rows)
    res.to_parquet(OUT / "comparison_weekly.parquet")
    print("\n===== 周度 G20 多头组对比 (a6 vs v3) =====")
    print(res.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
