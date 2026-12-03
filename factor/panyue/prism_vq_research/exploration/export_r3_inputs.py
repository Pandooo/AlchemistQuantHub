"""r3 输入导出 (本地运行; 产物随代码上云, 落 rounds/r3/inputs/)。

  investable_daily.parquet   全 A 每日可投股票 (bool, 日期 × 股票), 全 A 重训的股票池。
                             口径同宏观风格研究 REPRO_MANUAL 第 2 节: 上市满 120 个交易日 (后复权收盘自 2000 年起有值的天数)、
                             当日非 ST、非停牌、成交额 > 0、流通市值有值且 > 0 (聚源流通市值, 停更后米筐 A 股流通市值接替)。
  domains_month_end.parquet  18 个研究域的月末成分 (长表 date / symbol / domain),
                             直接取宏观风格研究延伸样本的域缓存 (live/rounds/r22/cache/domains.pkl), 保证与该研究完全同口径。

云端无聚源新版成分与流通市值 raw, 这两份只能本地导出。
"""

from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parents[1] / "rounds" / "r3" / "inputs"
MACRO_DOMAINS = ROOT / "strategy/panyue/tool/macro_style_framework/live/rounds/r22/cache/domains.pkl"
STYLE_PANEL = ROOT / "strategy/panyue/tool/style_index_monitor/live/rounds/cache/panel.pkl"
START = "2008-01-01"
MV, MV_NEXT = "gild_cn_eq_stock_valuation_1d_negotiablemv", "ricequant_cn_eq_stock_valuation_1d_a_share_market_val_in_circulation"


def _daily(a: MatrixAdapter, name: str, start: str = "2000-01-01") -> pd.DataFrame:
    df = a.get_matrix(name, start=start, warn_stale=False)
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    return df[df.index.notna()].sort_index()


def investable_daily() -> pd.DataFrame:
    a = MatrixAdapter()
    px = _daily(a, "ricequant_cn_eq_stock_quote_1d_close_adj")
    listed = px.notna().cumsum().loc[START:]
    cols, days = listed.columns, listed.index
    amt = _daily(a, "ricequant_cn_eq_stock_quote_1d_total_turnover", START).reindex(index=days, columns=cols)
    st = _daily(a, "ricequant_cn_cs_st", START).reindex(index=days, columns=cols)
    susp = _daily(a, "ricequant_cn_eq_stock_quote_1d_suspended", START).reindex(index=days, columns=cols)
    mv = _daily(a, MV, START)
    ext = _daily(a, MV_NEXT, START)
    mv = pd.concat([mv, ext.loc[ext.index > mv.index.max()]]).sort_index().reindex(index=days, columns=cols)
    uni = (listed >= 120) & st.isna() & susp.isna() & (amt > 0) & mv.notna() & (mv > 0)
    uni = uni.loc[:, uni.any(axis=0)]
    print(f"[inputs] 可投: {uni.index.min().date()} ~ {uni.index.max().date()} {uni.shape}, "
          f"日均 {uni.sum(axis=1).mean():.0f} 只, 流通市值换源日 {ext.index[ext.index > _daily(a, MV, START).index.max()].min()}",
          flush=True)
    return uni


def domains_month_end() -> pd.DataFrame:
    D = pickle.loads(MACRO_DOMAINS.read_bytes())
    P = pickle.loads(STYLE_PANEL.read_bytes())
    sig, cols = pd.DatetimeIndex(P["sig"]), pd.Index(P["cols"])
    rows = []
    for name, mask in D.items():
        assert mask.shape == (len(sig), len(cols)), (name, mask.shape)
        t, j = np.nonzero(mask)
        rows.append(pd.DataFrame({"date": sig[t], "symbol": cols[j], "domain": name}))
    df = pd.concat(rows, ignore_index=True)
    n = df.groupby("domain").size() / len(sig)
    print(f"[inputs] 域: {len(D)} 个, 月末 {sig.min().date()} ~ {sig.max().date()} ({len(sig)} 期); 月均只数 "
          + ", ".join(f"{k} {v:.0f}" for k, v in n.items()), flush=True)
    return df


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    investable_daily().to_parquet(OUT / "investable_daily.parquet")
    domains_month_end().to_parquet(OUT / "domains_month_end.parquet", index=False)
    print(f"[inputs] → {OUT}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
