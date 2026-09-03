"""r5 周度补充回测 — base(=a6) / w05(方案1) / 华源 v3, 周度调仓多头 (5交易日/T+1/千1.5/单起点)。
输出到 rounds/r5/results/stage2_weekly_backtest, 复用 backtest_r5 的 _load_v3_wide/_g20/TREE。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest  # noqa: E402
import backtest_r5 as BT          # noqa: E402  复用 _load_v3_wide / _g20 / TREE (rounds/r5)

ROUND = ROOT / "factor/panyue/xlstm_factorvae_multifreq/rounds/r5"
TREE = ROUND / "results/stage2_tree_subset"
OUT = ROUND / "results/stage2_weekly_backtest"
START, END = "2018-01-01", "2026-06-30"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    targets = {
        "base": TREE / "formal_weekly_r5_base_factor.parquet",           # r5 基线 = a6 (weekly, 单horizon 20/20)
        "sh10": TREE / "formal_weekly_r5_sh10_factor.parquet",           # 双horizon L_mse←10d
        "sh20lg30": TREE / "formal_weekly_r5_sh20lg30_factor.parquet",   # 长短分离 L_mse←20d / L_r2←30d
        "daily_a6": TREE / "formal_daily_gru_a6_factor.parquet",         # 日频 a6: daily + 回看30交易日
        "v3": BT._load_v3_wide(),                                        # 华源 v3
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
    print("\n===== r5 周度 G20 多头 (base/w05/v3) =====")
    print(res.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
