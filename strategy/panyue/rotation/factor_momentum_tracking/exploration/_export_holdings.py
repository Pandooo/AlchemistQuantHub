"""Export full-history holdings for 4 representative strategies → 2 CSVs.

Replays each strategy's OWN decision methods (select_factors / _build_consensus
/ _buffer_band_swap) on the current factor panel — no backtest needed, reflects
the live 594-factor pool. Mirrors handle_bar's monthly-buffer + weekly-swap flow
to reconstruct the INTENDED target holdings per rebalance date.

Outputs (rounds/r8/results/exports/):
  - holdings_stocks.csv  [index_code, trade_code, dt, weight]  (月末 & 周末)
  - holdings_factors.csv [index_code, factor_code, dt, weight] (月末)

Caveat: target weights at decision time (no intra-period price drift, no
suspension filter) — i.e. the strategy's intended cross-section each rebalance.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[5]
sys.path.insert(0, str(PROJECT))
OUT_DIR = HERE.parents[0] / "rounds" / "r8" / "results" / "exports"

# 4 representative strategies + their params (2 equal-weight WGT, 2 non-equal SW)
STRATS = {
    # 等权 (个股等权 Wi=1/N; ic_weighted 共识)
    "R8_ICIR_WGT_K30_N20": dict(n=20, ic_weighted=True, score_weighted=False,
                                buffer_monthly=False, weekly=False),
    "R8_ICIR_WGT_K30": dict(n=30, ic_weighted=True, score_weighted=False,
                            buffer_monthly=False, weekly=False),
    # 非等权 (得分加权 SW; 月度缓冲 + 周度微调)
    "R8_COMP_SW_K10_EWM2_BM_W10": dict(n=30, ic_weighted=True, score_weighted=True,
                                       buffer_monthly=True, weekly=True, n_pct=0.10,
                                       buffer_mult=1.5),
    "R8_COMP_CSN_SW_K5_EWM2_BM_W10": dict(n=30, ic_weighted=True, score_weighted=True,
                                          buffer_monthly=True, weekly=True, n_pct=0.10,
                                          buffer_mult=1.5),
}


def _load_mod():
    spec = importlib.util.spec_from_file_location("_r8mod", HERE / "strategy.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _factor_weights(selected: dict, ic_weighted: bool) -> dict:
    """Consensus factor weights (ic-weighted by |score|, else equal), normalized."""
    raw = {fk: (abs(s) if ic_weighted else 1.0) for fk, s in selected.items()}
    tot = sum(raw.values())
    return {fk: w / tot for fk, w in raw.items()} if tot > 0 else {}


def _stock_weights(consensus_csi, top_stocks, n, score_weighted) -> dict:
    """Target stock weights: score-weighted (∝ consensus) or equal 1/len."""
    if score_weighted and len(top_stocks) > 1:
        raw = {s: max(float(consensus_csi.get(s, 0.0)), 0.0) for s in top_stocks}
        tot = sum(raw.values())
        if tot > 0:
            return {s: w / tot for s, w in raw.items()}
    return {s: 1.0 / len(top_stocks) for s in top_stocks}


def export_one(code: str, p: dict, inst, stock_rows: list, factor_rows: list):
    me = inst._me
    me_idx = inst._me_idx
    rebal_set = inst._rebal_set
    week_set = getattr(inst, "_week_set", set())
    N = p["n"]
    bmult = p.get("buffer_mult", 1.5)

    cur_target: dict = {}          # obid -> weight (decided portfolio)
    cur_holdings: set = set()
    frozen: dict = {}

    # iterate rebalance dates in order: month-ends ∪ week-ends (weekly only)
    dates = sorted(set(rebal_set) | (set(week_set) if p["weekly"] else set()))
    for d in dates:
        if d in rebal_set:                       # ── month-end full rebalance ──
            T_idx = me_idx.get(d)
            if T_idx is None:
                continue
            selected = inst.select_factors(T_idx)
            if not selected:
                continue
            frozen = selected
            # factor holdings (month-end only)
            fw = _factor_weights(selected, p["ic_weighted"])
            for fk, w in fw.items():
                factor_rows.append([code, fk, str(d.date()), round(w, 6)])
            # consensus → top-N → (buffer_monthly) → weights
            consensus = inst._build_consensus(me[T_idx], selected, mode="monthly")
            if consensus is None:
                continue
            if p["buffer_monthly"] and cur_holdings:
                entry = list(consensus.nlargest(N).index)
                keep = set(consensus.nlargest(int(N * bmult)).index)
                kept = [s for s in entry if s in cur_holdings] \
                    + [s for s in cur_holdings if s in keep and s not in entry]
                fill = [s for s in entry if s not in kept]
                top_stocks = (kept + fill)[:N]
                top_n = consensus.reindex(top_stocks).dropna()
            else:
                top_n = consensus.nlargest(N)
                top_stocks = list(top_n.index)
            sw = _stock_weights(top_n, top_stocks, N, p["score_weighted"])
            cur_target = sw
            cur_holdings = set(sw.keys())
        else:                                    # ── week-end fine-tune ──
            if not frozen:
                continue
            consensus = inst._build_consensus(d, frozen, mode="weekly")
            if consensus is not None:
                swap = inst._buffer_band_swap(consensus, p["n_pct"])
                if swap is not None:
                    sell, buy, w = swap
                    for s in sell:
                        cur_target.pop(s, None)
                        cur_holdings.discard(s)
                    for b in buy:
                        cur_target[b] = w
                        cur_holdings.add(b)
        # record stock cross-section at this rebalance date
        for obid, w in cur_target.items():
            stock_rows.append([code, obid, str(d.date()), round(float(w), 6)])


def main():
    m = _load_mod()
    ctx = {"spec_params": {"start_date": "2015-02-01", "end_date": "2026-06-11"}}
    stock_rows: list = []
    factor_rows: list = []
    for code, p in STRATS.items():
        cls = getattr(m, code)
        inst = cls()
        inst.prepare(ctx)
        export_one(code, p, inst, stock_rows, factor_rows)
        print(f"  {code}: stock_rows={len(stock_rows)} factor_rows={len(factor_rows)}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(stock_rows, columns=["index_code", "trade_code", "dt", "weight"]) \
        .to_csv(OUT_DIR / "holdings_stocks.csv", index=False)
    pd.DataFrame(factor_rows, columns=["index_code", "factor_code", "dt", "weight"]) \
        .to_csv(OUT_DIR / "holdings_factors.csv", index=False)
    print(f"\nSaved: {OUT_DIR}/holdings_stocks.csv ({len(stock_rows)} rows)")
    print(f"Saved: {OUT_DIR}/holdings_factors.csv ({len(factor_rows)} rows)")


if __name__ == "__main__":
    main()
