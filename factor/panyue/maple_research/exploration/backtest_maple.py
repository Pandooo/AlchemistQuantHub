"""MAPLE 平台口径回测 (SPEC.7.2): 综合打分在沪深300 域内, 周度 (主) 与月度 (补充) 调仓, 10 与 20 组, 基准 = 域内等权。

输入 rounds/<轮次>/preds/score.parquet (paper_caliber.py stitch 产出), 沪深300 成分取训练包 member.npy (聚源, 按生效日);
输出 rounds/<轮次>/backtest/<week|month>/g<N>/ (run_score_backtest 标准产物)。
用法 (AQH 根目录): .venv/bin/python3 factor/panyue/maple_research/exploration/backtest_maple.py [--round r1] [--workers 4]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parents[2]
sys.path.insert(0, str(ROOT))

CLOSE, ADJ = "ricequant_cn_eq_stock_quote_1d_close", "ricequant_cn_eq_stock_quote_1d_adj_factor"
BARRA = [f"mkt_cn_eq_stock_barra_cne5_1d_{x}" for x in ("beta", "momentum", "size", "earnings_yield",
         "residual_volatility", "growth", "book_to_price", "leverage", "liquidity", "non_linear_size")]
MODES = {"week": ("week_end", 5), "month": ("month_end", 21)}
_CACHE: dict[str, pd.DataFrame] = {}


def _loader(name: str) -> pd.DataFrame:
    """每个进程内缓存 matrix (逐位一致, 经验 batch-score-backtest-data-loader-cache)。"""
    if name not in _CACHE:
        from quant_core.matrix import MatrixAdapter
        _CACHE[name] = MatrixAdapter(str(ROOT / ".data" / "matrix")).get_matrix(name, start="2015-06-01", end="2026-12-31",
                                                                               warn_stale=False)
    return _CACHE[name]


def hs300_member(rnd: str) -> pd.DataFrame:
    pack = PROJECT / "rounds" / rnd / "cache" / "pack"
    meta = json.loads((pack / "meta.json").read_text(encoding="utf-8"))
    return pd.DataFrame(np.load(pack / "member.npy"), index=pd.to_datetime(meta["dates"]), columns=meta["symbols"])


def params(mode: str, n_groups: int, start: str, end: str):
    from quant_core.factor.backtest import FactorScoreBacktestParams
    rm, rp = MODES[mode]
    return FactorScoreBacktestParams(
        rebalance_mode=rm, rebalance_period=rp, entry_lag=1, n_groups=n_groups, direction="high",
        fuzzy_rebalance_start=False, universe="hs300", benchmark="equal_weight", start=start, end=end,
        winsorize_sigma=None, standardize="rank_pct", neutralize_industry=False, exclude_st=True,
        exclude_suspended=True, exclude_untradeable=True, min_listing_days=None, constraints="optimistic",
        engine="lightbacktest", barra_fields=BARRA, close_field=CLOSE, adj_factor_field=ADJ)


def _one(rnd: str, mode: str, g: int) -> str:
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    from quant_core.factor.backtest import run_score_backtest
    sc = pd.read_parquet(PROJECT / "rounds" / rnd / "preds" / "score.parquet")
    score = sc.pivot(index="date", columns="symbol", values="score").sort_index()
    uni = hs300_member(rnd).reindex(index=score.index, columns=score.columns, fill_value=False) & score.notna()
    out = PROJECT / "rounds" / rnd / "backtest" / mode / f"g{g}"
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    run_score_backtest(score, out, params(mode, g, str(score.index.min().date()), str(score.index.max().date())),
                       target_universe=uni, data_loader=_loader, write_charts=False)
    return f"{mode} g{g} {time.time() - t0:.0f}s"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--round", default="r1")
    ap.add_argument("--modes", nargs="+", default=list(MODES))
    ap.add_argument("--n-groups", type=int, nargs="+", default=[10, 20])
    ap.add_argument("--workers", type=int, default=2)   # 本机内存上限 (经验 local-backtest-oom-limits)
    a = ap.parse_args(argv)
    jobs = [(m, g) for m in a.modes for g in a.n_groups]
    with ProcessPoolExecutor(max_workers=min(a.workers, len(jobs))) as ex:
        for f in as_completed([ex.submit(_one, a.round, m, g) for m, g in jobs]):
            print(f"[backtest] {f.result()}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
