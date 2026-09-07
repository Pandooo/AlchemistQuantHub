#!/usr/bin/env python3
"""全池 alpha 头均值底座 (为泛化试验)。

现有底座只存 S&P 域 607 列的 expo; 泛化试验需要**全池 7,335 列**。
但泛化只需要 `mu(t,i) = mean over 96 alpha heads`, 不需要保留 96 层张量 —— 逐年逐 seed 流式累加即可
(全量 expo 会是 4.5GB × 2 路径; mu 只有 ~49MB)。

产物 `full_universe/`:
  mu.npy        (T, 7335) float32  —— 96 个 alpha 头 (daily 48 + weekly 48) 的逐股逐日均值
  axis.npz      dates / symbols / adj / elig / mask_sp500 / mask_ndx100
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ensemble_group_backtest as E          # noqa: E402
import index_domain_backtest as IDB          # noqa: E402
from gild_vs_fmp_backtest import _wide       # noqa: E402

RR = HERE.parent / "rounds"
OUT = RR / "r4/stage2_timing/full_universe"
SEEDS = (990203, 1729, 3407)
YEARS = tuple(range(2020, 2027))
VARIANTS = {"weekly": "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri",
            "daily": "us_abcm_daily_r3_ohlcv_ohlc4_ex_atri"}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    scores, _ = E.load_ensemble_scores(years=YEARS, seeds=SEEDS,
                                       serving_root=RR / "r3/results/stage1_serving" / VARIANTS["weekly"])
    scores.index = pd.DatetimeIndex(pd.to_datetime(scores.index)).normalize()
    symbols = np.asarray(scores.columns).astype(str)
    sdates = scores.index
    print(f"[full] serving 轴 {len(sdates)} 日 × {len(symbols)} 标的")

    nom_full = _wide(E.MDL_CLOSE)
    dates = nom_full.index[nom_full.index >= pd.Timestamp("2019-01-01")]
    pos = dates.get_indexer(sdates)
    assert (pos >= 0).all()
    keep = pos + 2 < len(dates)
    if not keep.all():
        print(f"[full] 尾部截断 {int((~keep).sum())} 日"); sdates = sdates[keep]; pos = pos[keep]
    T = len(sdates)

    nom = nom_full.reindex(index=dates, columns=symbols)
    fac = _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols)
    adj_all = (nom * fac).to_numpy(dtype="float64")
    adj = adj_all[pos].astype("float32")
    priced = np.isfinite(adj_all[pos + 1]) & (adj_all[pos + 1] > 0)
    has_score = np.isfinite(scores.loc[sdates].to_numpy())
    elig = priced & has_score
    print(f"[full] 全池可交易日均 {elig.sum(1).mean():.0f} 只 (max {elig.sum(1).max()})")

    m_sp, a_sp = IDB.membership_mask(IDB.sp500_snapshots(), dates, symbols)
    m_ndx, a_ndx = IDB.membership_mask(IDB.ndx100_snapshots(), dates, symbols)
    m_sp, m_ndx = m_sp[pos], m_ndx[pos]
    print(f"[full] S&P 日均 {m_sp.sum(1).mean():.0f} · NDX100 日均 {m_ndx.sum(1).mean():.0f} "
          f"(快照 {a_sp['snapshots']}/{a_ndx['snapshots']})")

    # ── 逐年逐 seed 逐路径累加 alpha 头 ──
    S = np.zeros((T, len(symbols)), dtype="float64")
    C = np.zeros((T, len(symbols)), dtype="float64")
    sidx = pd.Index(symbols)
    for path, variant in VARIANTS.items():
        root = RR / "r3/results/stage1_serving" / variant
        for seed in SEEDS:
            for year in YEARS:
                z = np.load(root / str(year) / f"seed_{seed}_weak.npz", allow_pickle=True)
                ad = int(z["alpha_dim"])
                w = z["weak"][:, :, :ad]                      # 只取 alpha 头
                yd = pd.DatetimeIndex(pd.to_datetime(z["dates"])).normalize()
                ys = np.asarray(z["symbols"]).astype(str)
                ri = sdates.get_indexer(yd); ci = sidx.get_indexer(ys)
                okr = ri >= 0; okc = ci >= 0
                blk = w[np.flatnonzero(okr)][:, okc, :]
                fin = np.isfinite(blk)
                np.add.at(S, (ri[okr][:, None], ci[okc][None, :]), np.where(fin, blk, 0.0).sum(axis=2))
                np.add.at(C, (ri[okr][:, None], ci[okc][None, :]), fin.sum(axis=2))
                del z, w, blk, fin
            print(f"[full] {path} seed {seed} 累加完成")
    mu = np.where(C > 0, S / np.where(C > 0, C, 1), np.nan).astype("float32")
    mu[~elig] = np.nan
    nh = C.astype("int16")
    print(f"[full] mu 有效格 {np.isfinite(mu).mean():.1%}; 每格头数中位 {int(np.median(nh[np.isfinite(mu)]))}")

    np.save(OUT / "mu.npy", mu)
    np.savez_compressed(OUT / "axis.npz",
                        dates=sdates.astype("datetime64[ns]").astype("int64"), symbols=symbols,
                        adj=adj, elig=elig, mask_sp500=m_sp, mask_ndx100=m_ndx, n_heads=nh)
    json.dump({"T": T, "n_symbols": int(len(symbols)), "heads": 96,
               "date_range": [str(sdates[0].date()), str(sdates[-1].date())],
               "elig_mean": float(elig.sum(1).mean()), "sp_mean": float(m_sp.sum(1).mean()),
               "ndx_mean": float(m_ndx.sum(1).mean())},
              open(OUT / "meta.json", "w"), ensure_ascii=False, indent=2)
    print(f"[full] 落盘 {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
