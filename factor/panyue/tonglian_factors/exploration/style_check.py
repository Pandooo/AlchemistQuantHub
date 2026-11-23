"""H2L 因子 (r2) 的风格暴露与两两重复度: 月末截面秩相关的均值 (2020-02 ~ 2026-07, Barra CNE5 只到 2026-08-17)。

    .venv/bin/python3 factor/panyue/tonglian_factors/exploration/style_check.py --round r2
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))
BARRA = ["residual_volatility", "liquidity", "size", "beta", "momentum", "book_to_price"]


def main() -> None:
    from quant_core.matrix import MatrixAdapter
    ap = argparse.ArgumentParser()
    ap.add_argument("--round", default="r2")
    a = ap.parse_args()
    rd = HERE.parent / "rounds" / a.round
    specs = json.loads((HERE / "_h2l_specs.json").read_text(encoding="utf-8"))
    M = MatrixAdapter()
    cal = M.get_matrix("ricequant_cn_eq_stock_quote_1d_close", start="2020-01-01").index
    cal = pd.DatetimeIndex(cal.get_level_values(-1) if isinstance(cal, pd.MultiIndex) else cal)
    me = sorted(d for d in pd.Series(cal, index=cal).groupby(cal.to_period("M")).max() if pd.Timestamp("2020-02-01") <= d <= pd.Timestamp("2026-07-31"))
    sc = {}
    for c, *_ in specs:
        s = pd.read_parquet(rd / "factors" / c / "score.parquet")
        s.index = pd.to_datetime(s.index)
        sc[c] = s.reindex(me).rank(axis=1, pct=True)
    bar = {}
    for b in BARRA:
        m = M.get_matrix(f"mkt_cn_eq_stock_barra_cne5_1d_{b}", start="2020-01-01", end="2026-08-17")
        if isinstance(m.index, pd.MultiIndex):
            m = m.groupby(level=-1).last()
        m.index = pd.to_datetime(m.index)
        cols = pd.Index(m.columns.astype(str))
        m.columns = cols.str.replace(r"\.SZ$", ".XSHE", regex=True).str.replace(r"\.SH$", ".XSHG", regex=True)
        bar[b] = m.reindex(me).rank(axis=1, pct=True)

    def mcorr(x, y):
        v = [x.loc[d].corr(y.loc[d].reindex(x.columns)) for d in me if x.loc[d].notna().sum() > 100 and y.loc[d].notna().sum() > 100]
        return float(np.nanmean(v)) if v else np.nan

    sty = pd.DataFrame({c: {b: mcorr(sc[c], bar[b]) for b in BARRA} for c in sc}).T
    sty.to_csv(rd / "charts" / "h2l_style_corr.csv")
    pd.set_option("display.width", 220)
    print("风格暴露 (月末截面秩相关均值, 因子原始方向):")
    print(sty.round(2).to_string())
    codes = list(sc)
    pair = pd.DataFrame(index=codes, columns=codes, dtype=float)
    for i, x in enumerate(codes):
        for y in codes[i:]:
            pair.loc[x, y] = pair.loc[y, x] = mcorr(sc[x], sc[y]) if x != y else 1.0
    pair.to_csv(rd / "charts" / "h2l_pair_corr.csv")
    hi = [(x, y, round(pair.loc[x, y], 3)) for i, x in enumerate(codes) for y in codes[i + 1:] if abs(pair.loc[x, y]) >= 0.9]
    print("\n|秩相关| ≥ 0.9 的因子对:")
    for t in sorted(hi, key=lambda t: -abs(t[2])):
        print("  ", t)


if __name__ == "__main__":
    main()
