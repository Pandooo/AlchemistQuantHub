"""abcm_research r1 周度补充回测 — seq150 基线 / 华源 v3, 周度调仓多头 (5交易日/T+1/单起点)。

代码源: xlstm_factorvae_multifreq/exploration/backtest_r5_weekly.py (2026-07-07 迁移)。
输出到 rounds/r1/results/stage2_weekly_backtest, 复用 backtest_r1 的 _load_v3_wide/_g20/TREE。
⚠️ run_score_backtest 因子分层为零费率毛收益 (GROSS), 报数须注明。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest  # noqa: E402
import backtest_r1 as BT          # noqa: E402  复用 _load_v3_wide / _g20 / TREE (rounds/r1)

ROUND = ROOT / "factor/panyue/abcm_research/rounds/r1"
TREE = ROUND / "results/stage2_tree_subset"
OUT = ROUND / "results/stage2_weekly_backtest"
START, END = "2018-01-01", "2026-06-30"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    targets = {
        "seq150": TREE / "formal_weekly_r6_seq150_factor.parquet",       # r1 基线 (变体名保留 weekly_r6_seq150, checkpoint 血缘)
        "r2_faithful": ROOT / "factor/panyue/abcm_research/rounds/r2/results/stage2_tree_subset"
                            / "formal_weekly_r2_faithful_factor.parquet",  # r2 忠实 week 路复刻
        "v3": BT._load_v3_wide(),                                        # 华源 v3 / 目标
    }
    rows = []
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
            rebalance_mode="fixed_interval", rebalance_period=5,   # 周度
            entry_lag=1, direction="high", standardize="rank_pct",
            fuzzy_rebalance_start=False,                           # 单一调仓时点
        )
        run_score_backtest(sp, od, params, write_legacy=True, write_charts=False)
        summary = pd.read_parquet(od / "summary.parquet").iloc[0].to_dict()
        row = {"factor": name}
        row.update(BT._g20(od))
        rows.append(row)
        print(f"[{name}] 周度 G20 累计={row.get('g20_cumulative_return')}")
    res = pd.DataFrame(rows)
    res.to_parquet(OUT / "comparison_weekly.parquet")
    print("\n===== r1 周度 G20 多头 (seq150/v3) =====")
    print(res.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
