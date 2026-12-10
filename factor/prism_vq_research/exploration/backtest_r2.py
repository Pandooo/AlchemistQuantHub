"""r2 平台口径回测 (SPEC.7.5): 逐年滚动样本外打分 2016–2026 → run_score_backtest。

读 rounds/r2/preds/<config>/<variant>/oos_ensemble.parquet (train_r2.py stitch 产出),
按周期选调仓: 周度 week_end/5, 双周 fixed_interval/10 (多起点平均), 月度 month_end/21; 其余参数同 SPEC.7.2。
产物 rounds/r2/factors/<config>/<variant>/g{10,20}/。
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from quant_core.factor import FactorRunner
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest

R2 = Path(__file__).resolve().parents[1] / "rounds" / "r2"
CONFIGS = {"h05_l20": ("week_end", 5), "h10_l20": ("fixed_interval", 10), "h20_l20": ("month_end", 21),
           "h20_l60": ("month_end", 21)}
VARIANTS = ("jkp13", "rq10", "style6")
BARRA = [f"mkt_cn_eq_stock_barra_cne5_1d_{x}" for x in (
    "beta", "momentum", "size", "earnings_yield", "residual_volatility", "growth", "book_to_price",
    "leverage", "liquidity", "non_linear_size")]
START = "2016-01-04"


def params(mode: str, period: int, end: str, n_groups: int) -> FactorScoreBacktestParams:
    return FactorScoreBacktestParams(
        rebalance_mode=mode, rebalance_period=period, entry_lag=1, n_groups=n_groups, direction="high",
        fuzzy_rebalance_start=True, universe="hs300", benchmark="000300.XSHG",
        benchmark_field="ricequant_cn_eq_index_quote_1d_close", start=START, end=end, winsorize_sigma=None,
        standardize="rank_pct", neutralize_industry=False, exclude_st=True, exclude_suspended=True,
        exclude_untradeable=True, min_listing_days=None, constraints="optimistic", engine="lightbacktest",
        barra_fields=",".join(BARRA), close_field="ricequant_cn_eq_stock_quote_1d_close",
        adj_factor_field="ricequant_cn_eq_stock_quote_1d_adj_factor",
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", nargs="+", default=list(CONFIGS))
    ap.add_argument("--variants", nargs="+", default=list(VARIANTS))
    ap.add_argument("--n-groups", type=int, nargs="+", default=[10, 20])
    args = ap.parse_args(argv)
    runner = FactorRunner(user="panyue", factor_name="prism_vq_research")
    for c in args.configs:
        mode, period = CONFIGS[c]
        for v in args.variants:
            src = R2 / "preds" / c / v / "oos_ensemble.parquet"
            if not src.exists():
                print(f"[bt2] 缺 {src}, 跳过", flush=True)
                continue
            score = pd.read_parquet(src).pivot(index="date", columns="symbol", values="pred").sort_index()
            ctx = runner.resolve_universe_context(factor_code=f"PRISM_VQ_{v.upper()}", universe="hs300")
            uni = runner.load_target_universe_frame(ctx, score.index, columns=score.columns, strict=True)
            end = str(score.index.max().date())
            for g in args.n_groups:
                out = R2 / "factors" / c / v / f"g{g}"
                out.mkdir(parents=True, exist_ok=True)
                score.to_parquet(out / "score.parquet")
                print(f"[bt2] {c} {v} g{g}: {mode}/{period} {START} ~ {end}", flush=True)
                run_score_backtest(out / "score.parquet", out, params(mode, period, end, g), target_universe=uni)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
