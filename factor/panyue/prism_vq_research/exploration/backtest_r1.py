"""r1 平台口径回测 (SPEC.7.2): 集成打分 → run_score_backtest (周度、T+1 收盘、单边千 1.5)。

在本地运行 (云端产物回拉后): 读 rounds/r1/preds/<variant>/{valid,test}_ensemble.parquet,
转成 date × symbol 宽表, 按三个窗口出标准产物到 rounds/r1/factors/<FACTOR_CODE>/<window>/:
- common_2022_2025: 三变体统一对比窗 (主结论)
- paper_2022_2024: 与原文测试段对齐
- full: 测试段到该变体数据末端 (米筐10 / 六风格才比 common 长)
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from quant_core.factor import FactorRunner
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest

PROJECT = Path(__file__).resolve().parents[1]
CODES = {"jkp13": "PRISM_VQ_JKP13", "rq10": "PRISM_VQ_RQ10", "style6": "PRISM_VQ_STYLE6"}
BARRA = [f"mkt_cn_eq_stock_barra_cne5_1d_{x}" for x in (
    "beta", "momentum", "size", "earnings_yield", "residual_volatility", "growth", "book_to_price",
    "leverage", "liquidity", "non_linear_size")]
WINDOWS = {"common_2022_2025": ("2022-01-04", "2025-12-31"), "paper_2022_2024": ("2022-01-04", "2024-12-31"),
           "full": ("2022-01-04", None)}


def params(start: str, end: str | None, n_groups: int = 10) -> FactorScoreBacktestParams:
    return FactorScoreBacktestParams(
        rebalance_mode="week_end", rebalance_period=5, entry_lag=1, n_groups=n_groups, direction="high",
        universe="hs300", benchmark="000300.XSHG", benchmark_field="ricequant_cn_eq_index_quote_1d_close",
        start=start, end=end, winsorize_sigma=None, standardize="rank_pct", neutralize_industry=False,
        exclude_st=True, exclude_suspended=True, exclude_untradeable=True, min_listing_days=None,
        constraints="optimistic", engine="lightbacktest", barra_fields=",".join(BARRA),
        close_field="ricequant_cn_eq_stock_quote_1d_close", adj_factor_field="ricequant_cn_eq_stock_quote_1d_adj_factor",
    )


def score_frame(variant: str, round_name: str) -> pd.DataFrame:
    d = PROJECT / "rounds" / round_name / "preds" / variant
    df = pd.concat([pd.read_parquet(d / f"{s}_ensemble.parquet") for s in ("valid", "test")])
    return df.pivot(index="date", columns="symbol", values="pred").sort_index()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--round", default="r1")
    ap.add_argument("--variants", nargs="+", default=list(CODES))
    ap.add_argument("--windows", nargs="+", default=list(WINDOWS))
    ap.add_argument("--n-groups", type=int, nargs="+", default=[10, 20])
    args = ap.parse_args(argv)
    for v in args.variants:
        score = score_frame(v, args.round)
        last = str(score.index.max().date())
        # 与 backtest skill run_backtest.py 同一路径: 显式加载目标池成分; strict 防止静默退回全域
        runner = FactorRunner(user="panyue", factor_name="prism_vq_research")
        ctx = runner.resolve_universe_context(factor_code=CODES[v], universe="hs300")
        universe = runner.load_target_universe_frame(ctx, score.index, columns=score.columns, strict=True)
        print(f"[bt] {v}: 目标池 {ctx.matrix_name}, 每日成分中位数 {int(universe.sum(axis=1).median())}", flush=True)
        for w in args.windows:
            s, e = WINDOWS[w]
            e = e or last
            if w == "full" and v == "jkp13":
                continue                                   # JKP 止于 2025-12-31, 与 common 相同
            for g in args.n_groups:
                out = PROJECT / "rounds" / args.round / "factors" / CODES[v] / f"{w}_g{g}"
                out.mkdir(parents=True, exist_ok=True)
                score.to_parquet(out / "score.parquet")
                print(f"[bt] {v} {w} g{g}: {s} ~ {e} → {out}", flush=True)
                run_score_backtest(out / "score.parquet", out, params(s, e, g), target_universe=universe)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
