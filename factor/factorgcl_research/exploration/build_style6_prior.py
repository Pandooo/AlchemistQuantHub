#!/usr/bin/env python3
"""构建严格因果、零缺口至 2026-12-02 的六维内生资产定价风格先验超图 (style6_terciles.npy)。

六维经典 Fama-French / Carhart / Barra 风格因子 (全部仅用 <= T 日可得数据):
  0: Size        - log(流通市值) (ricequant_cn_eq_stock_valuation_1d_circulating_market_cap)
  1: Momentum    - 100日动量剔除近10日 (close_adj[t-10] / close_adj[t-110] - 1)
  2: Reversal    - 20日短期收益 (close_adj[t] / close_adj[t-20] - 1)
  3: Volatility  - 20日对数收益率标准差
  4: Liquidity   - 20日日均换手率代理 log(mean(vwap_adj * vol_adj / circ_mv))
  5: MarketBeta  - 60日滚动个股对全市场等权收益回归贝塔

逐日在当日活跃股 (member[t]) 内离散化为三分位超边 (0=低, 1=中, 2=高, -1=缺失), 输出 int8 [D, S, 6] (~132 MiB)。
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

ROOT = Path(__file__).resolve().parents[3]
BASE_PACK = ROOT / "factor/panyue/factorgcl_research/rounds/r1/cache/pack"
OUT_DIR = ROOT / "factor/panyue/factorgcl_research/rounds/r4_multiprior/cache"


def _drop_ann(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex):
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df.copy()
    df.index = pd.to_datetime(df.index)
    return df


def _to_terciles(arr: np.ndarray, member: np.ndarray) -> np.ndarray:
    """将 [D, S] 连续暴露逐日在活跃股内离散化为 int8 三分位 (0/1/2, 缺失 -1)。"""
    d_len, s_len = arr.shape
    out = np.full((d_len, s_len), -1, dtype=np.int8)
    for d in range(d_len):
        ok = member[d] & np.isfinite(arr[d])
        idx = np.flatnonzero(ok)
        n = idx.size
        if n < 15:
            continue
        vals = arr[d, idx]
        q1, q2 = np.quantile(vals, [1.0 / 3.0, 2.0 / 3.0])
        bins = np.where(vals <= q1, 0, np.where(vals <= q2, 1, 2)).astype(np.int8)
        out[d, idx] = bins
    return out


def main() -> None:
    t0 = time.time()
    meta = json.loads((BASE_PACK / "meta.json").read_text(encoding="utf-8"))
    dates = meta["dates"]
    syms = meta["symbols"]
    cal = pd.DatetimeIndex(pd.to_datetime(dates))
    member = np.load(BASE_PACK / "member.npy")  # [D, S] bool

    adapter = MatrixAdapter()
    # 多取 2008-12 起预热 120 个交易日确保 2009-09-01 起即有完整 110d 动量与 60d Beta
    close = _drop_ann(adapter.get_matrix("ricequant_cn_eq_stock_quote_1d_close", start="2008-12-01", end="2026-12-05", warn_stale=False))
    adj = _drop_ann(adapter.get_matrix("ricequant_cn_eq_stock_quote_1d_adj_factor", start="2008-12-01", end="2026-12-05", warn_stale=False)).ffill()
    vol = _drop_ann(adapter.get_matrix("ricequant_cn_eq_stock_quote_1d_volume", start="2008-12-01", end="2026-12-05", warn_stale=False))
    turnover = _drop_ann(adapter.get_matrix("ricequant_cn_eq_stock_quote_1d_total_turnover", start="2008-12-01", end="2026-12-05", warn_stale=False))
    circ = _drop_ann(adapter.get_matrix("ricequant_cn_eq_stock_valuation_1d_a_share_market_val_in_circulation", start="2008-12-01", end="2026-12-05", warn_stale=False))

    # 统一对齐到扩展交易日历 (close.index) 与 syms
    ext_idx = close.index.sort_values()
    close = close.reindex(index=ext_idx, columns=syms)
    adj = adj.reindex(index=ext_idx, columns=syms).ffill()
    vol = vol.reindex(index=ext_idx, columns=syms)
    turnover = turnover.reindex(index=ext_idx, columns=syms)
    circ = circ.reindex(index=ext_idx, columns=syms)

    px = close * adj
    log_ret = np.log(px / px.shift(1)).replace([np.inf, -np.inf], np.nan)
    ret_1d = (px / px.shift(1) - 1.0).replace([np.inf, -np.inf], np.nan).clip(-0.25, 0.25)

    # 0) Size: log(circ_mv)
    f_size = np.log(circ.where(circ > 0)).reindex(index=cal).to_numpy(dtype=np.float64)

    # 1) Momentum: 100d excluding recent 10d
    f_mom = (px.shift(10) / px.shift(110) - 1.0).replace([np.inf, -np.inf], np.nan).reindex(index=cal).to_numpy(dtype=np.float64)

    # 2) Reversal: 20d return
    f_rev = (px / px.shift(20) - 1.0).replace([np.inf, -np.inf], np.nan).reindex(index=cal).to_numpy(dtype=np.float64)

    # 3) Volatility: 20d rolling std of daily log returns
    f_vol = log_ret.rolling(20, min_periods=10).std().reindex(index=cal).to_numpy(dtype=np.float64)

    # 4) Liquidity: 20d mean turnover = total_turnover / circ_mv
    amt = turnover.where((turnover > 0) & (circ > 0))
    to_ratio = (amt / circ).replace([np.inf, -np.inf], np.nan)
    f_liq = np.log(to_ratio.rolling(20, min_periods=10).mean().where(lambda x: x > 0)).reindex(index=cal).to_numpy(dtype=np.float64)

    # 5) MarketBeta: 60d rolling beta vs equal-weight market return
    mkt_ret = ret_1d.mean(axis=1)
    mkt_var = mkt_ret.rolling(60, min_periods=30).var()
    cov_rm = ret_1d.rolling(60, min_periods=30).cov(mkt_ret)
    f_beta = cov_rm.div(mkt_var.replace(0.0, np.nan), axis=0).replace([np.inf, -np.inf], np.nan).reindex(index=cal).to_numpy(dtype=np.float64)

    names = ["size", "momentum", "reversal", "volatility", "liquidity", "beta"]
    feats = [f_size, f_mom, f_rev, f_vol, f_liq, f_beta]

    terc = np.empty((len(cal), len(syms), len(names)), dtype=np.int8)
    cov_report = {}
    for i, (nm, arr) in enumerate(zip(names, feats)):
        t_arr = _to_terciles(arr, member)
        terc[:, :, i] = t_arr
        cov_all = float((t_arr >= 0)[member].mean())
        cov_2026 = float((t_arr >= 0)[member & (cal.year.values[:, None] == 2026)].mean())
        cov_report[nm] = {"cov_all": round(cov_all, 4), "cov_2026": round(cov_2026, 4)}
        print(f"  [{nm:12s}] cov_all={cov_all:.4f}, cov_2026={cov_2026:.4f}", flush=True)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_npy = OUT_DIR / "style6_terciles.npy"
    np.save(out_npy, terc)
    sha = hashlib.sha256(out_npy.read_bytes()).hexdigest()
    meta_out = {
        "names": names,
        "shape": list(terc.shape),
        "dtype": "int8",
        "n_bins": 3,
        "n_hyperedges": len(names) * 3,
        "date_range": [dates[0], dates[-1]],
        "coverage": cov_report,
        "base_pack_meta_sha256": hashlib.sha256((BASE_PACK / "meta.json").read_bytes()).hexdigest(),
        "sha256": sha,
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    (OUT_DIR / "style6_terciles.json").write_text(json.dumps(meta_out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] style6_terciles.npy ({out_npy.stat().st_size/1024/1024:.1f} MiB, {time.time()-t0:.1f}s) sha={sha[:16]}...", flush=True)


if __name__ == "__main__":
    main()
