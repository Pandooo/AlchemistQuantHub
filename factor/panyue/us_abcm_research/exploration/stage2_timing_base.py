#!/usr/bin/env python3
"""Stage-2 因子择时 · 数据底座 (S&P 500 域)。

把 Stage-1 的 3 seed × 32 头 (16 alpha + 16 risk) 在 S&P 500 PIT 域内压缩成择时所需的三件事实:

  1. `expo.npy`        (T, N_sp, 96) float32 — 逐日头暴露 (Stage-1 输出已是全池截面 zscore, 此处不重排)
  2. `head_ret.parquet` (T, 96)      — 每个头在 S&P 域内的 **可执行因子日收益**
                                       f_h[t] = Σ_i w_h[t,i] · (adj[t+2]/adj[t+1] − 1), w = 域内 rank_pct − 0.5 归一 dollar-neutral
                                       (T0 出信号 / T+1 收盘建仓, P13; f_h[t] 要到 t+2 收盘才可知 → 择时端须 shift(2))
  3. `head_ic.parquet`  (T, 96)      — 域内日度 RankIC vs fwd20 = adj[t+21]/adj[t+1] − 1 (t+21 才可知 → 择时端须 shift(21))

★ 跨 seed 不做同头平均: 16α/16risk 头跨 seed 无规范顺序 (经验 abcm-heads-unaligned-across-seeds),
  故 3 × 32 = 96 视作 96 个独立弱因子, 与 SPEC 0.4.2 pooled 判定一致。

用法: python stage2_timing_base.py [--round r3] [--path weekly]
"""
from __future__ import annotations
import argparse, json, sys, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from scipy.stats import rankdata

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
REPO = HERE.parents[3]
import ensemble_group_backtest as E          # noqa: E402
import index_domain_backtest as IDB          # noqa: E402
from gild_vs_fmp_backtest import _wide       # noqa: E402

RR = HERE.parent / "rounds"
OUT = RR / "r4/stage2_timing"
SEEDS = (990203, 1729, 3407)
YEARS = tuple(range(2020, 2027))
VARIANTS = {("r3", "weekly"): "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri",
            ("r3", "daily"): "us_abcm_daily_r3_ohlcv_ohlc4_ex_atri",
            ("r4", "weekly"): "us_abcm_weekly_r4_ohlcv_ohlc4_liq1m",
            ("r4", "daily"): "us_abcm_daily_r4_ohlcv_ohlc4_liq1m"}


def cs_rank_dn(x: np.ndarray, m: np.ndarray) -> np.ndarray:
    """域内 rank_pct − 0.5 → dollar-neutral 归一 (Σ|w| = 2, 多空各 1)。"""
    w = np.zeros_like(x, dtype="float64")
    ok = m & np.isfinite(x)
    n = ok.sum()
    if n < 20:
        return w
    r = rankdata(x[ok]) / (n + 1.0) - 0.5
    r -= r.mean()
    s = np.abs(r).sum()
    if s <= 0:
        return w
    w[ok] = r * (2.0 / s)
    return w


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--round", dest="rnd", default="r3")
    ap.add_argument("--path", default="weekly")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    variant = VARIANTS[(a.rnd, a.path)]
    root = RR / a.rnd / "results/stage1_serving" / variant
    out = Path(a.out) if a.out else OUT / f"{a.rnd}_{a.path}"
    out.mkdir(parents=True, exist_ok=True)
    print(f"[base] 变体 {variant}\n[base] 输出 {out}")

    # ── 轴: 用 serving score 的日期/标的轴 (与 weak.npz 同轴) ──
    scores, _ = E.load_ensemble_scores(years=YEARS, seeds=SEEDS, serving_root=root)
    scores.index = pd.DatetimeIndex(pd.to_datetime(scores.index)).normalize()
    symbols = np.asarray(scores.columns).astype(str)
    sdates = scores.index
    print(f"[base] serving 轴 {len(sdates)} 日 × {len(symbols)} 标的  {sdates[0].date()} → {sdates[-1].date()}")

    # ── 价格 (复权) 与 S&P PIT mask, 用全 pack 日期轴以便取 t+21 ──
    nom_full = _wide(E.MDL_CLOSE)
    dates = nom_full.index[nom_full.index >= pd.Timestamp("2019-01-01")]
    nom = nom_full.reindex(index=dates, columns=symbols)
    fac = _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols)
    adj = (nom * fac).to_numpy(dtype="float64")
    sp_mask_full, audit = IDB.membership_mask(IDB.sp500_snapshots(), dates, symbols)
    print(f"[base] S&P PIT: 快照 {audit['snapshots']} 份, 未匹配 ticker {len(audit.get('unmatched', []))}")

    pos = dates.get_indexer(sdates)
    assert (pos >= 0).all(), "serving 日期不在价格轴上"
    # 尾部需要 t+2 才能算可执行日收益 → 截断到价格轴够用的部分
    n_all_ = len(dates)
    keep_t = pos + 2 < n_all_
    if not keep_t.all():
        print(f"[base] 尾部截断 {int((~keep_t).sum())} 日 (价格轴不足 t+2): {sdates[~keep_t].date.tolist()}")
        sdates = sdates[keep_t]; pos = pos[keep_t]; scores = scores.loc[sdates]
    sp_mask = sp_mask_full[pos]                       # (T, N_all)
    print(f"[base] S&P 日均成员 {sp_mask.sum(1).mean():.0f} (min {sp_mask.sum(1).min()}, max {sp_mask.sum(1).max()})")

    # 域内并集列 → 压缩标的轴
    keep = np.flatnonzero(sp_mask.any(axis=0))
    sym_sp = symbols[keep]
    sp_m = sp_mask[:, keep]
    print(f"[base] S&P 并集标的 {len(sym_sp)}")

    T = len(sdates)
    # 可执行日收益 r1x[t] = adj[t+2]/adj[t+1] − 1; fwd20[t] = adj[t+21]/adj[t+1] − 1
    A = adj[:, keep]
    n_all = len(dates)
    r1x = np.full((T, len(sym_sp)), np.nan)
    fwd20 = np.full((T, len(sym_sp)), np.nan)
    for i, p in enumerate(pos):
        if p + 2 < n_all:
            with np.errstate(invalid="ignore", divide="ignore"):
                r1x[i] = A[p + 2] / A[p + 1] - 1.0
        if p + 21 < n_all:
            with np.errstate(invalid="ignore", divide="ignore"):
                fwd20[i] = A[p + 21] / A[p + 1] - 1.0
    priced = np.isfinite(A[pos + 1]) & (A[pos + 1] > 0)
    elig = sp_m & priced
    print(f"[base] 域内可交易日均 {elig.sum(1).mean():.0f}")

    # ── 逐年读 weak, 裁到域并集列 ──
    expo = np.full((T, len(sym_sp), 96), np.nan, dtype="float32")
    names, alpha_dim = [], None
    col = 0
    for seed in SEEDS:
        for year in YEARS:
            p = root / str(year) / f"seed_{seed}_weak.npz"
            z = np.load(p, allow_pickle=True)
            w = z["weak"]                                       # (D, N_y, 32)
            ad = int(z["alpha_dim"]); rd = int(z["risk_dim"])
            alpha_dim = ad if alpha_dim is None else alpha_dim
            assert ad == alpha_dim and ad + rd == w.shape[2]
            yd = pd.DatetimeIndex(pd.to_datetime(z["dates"])).normalize()
            ys = np.asarray(z["symbols"]).astype(str)
            ri = sdates.get_indexer(yd)
            ci = pd.Index(ys).get_indexer(sym_sp)                # 域列在该年 weak 中的位置
            ok_r = ri >= 0
            ok_c = ci >= 0
            blk = np.full((ok_r.sum(), len(sym_sp), w.shape[2]), np.nan, dtype="float32")
            blk[:, ok_c, :] = w[np.flatnonzero(ok_r)][:, ci[ok_c], :]
            expo[ri[ok_r], :, col:col + w.shape[2]] = blk
            del z, w, blk
        names += [f"s{seed}_a{i:02d}" for i in range(alpha_dim)] + [f"s{seed}_r{i:02d}" for i in range(32 - alpha_dim)]
        col += 32
        print(f"[base] seed {seed} 头装载完成 → 列 {col-32}:{col}")
    assert col == 96 and len(names) == 96

    # ── 因子日收益 + 日度 IC ──
    fret = np.full((T, 96), np.nan)
    fic = np.full((T, 96), np.nan)
    for t in range(T):
        m = elig[t]
        if m.sum() < 30:
            continue
        rx = r1x[t]; fw = fwd20[t]
        okr = m & np.isfinite(rx)
        okf = m & np.isfinite(fw)
        for h in range(96):
            x = expo[t, :, h].astype("float64")
            if okr.sum() >= 30:
                w = cs_rank_dn(x, okr)
                fret[t, h] = float(np.nansum(w * np.where(np.isfinite(rx), rx, 0.0)))
            if okf.sum() >= 30:
                mm = okf & np.isfinite(x)
                if mm.sum() >= 30:
                    xr = rankdata(x[mm]); yr = rankdata(fw[mm])
                    fic[t, h] = float(np.corrcoef(xr, yr)[0, 1])
        if t % 250 == 0:
            print(f"[base]   因子收益/IC 进度 {t}/{T}")

    fr = pd.DataFrame(fret, index=sdates, columns=names)
    fi = pd.DataFrame(fic, index=sdates, columns=names)
    fr.to_parquet(out / "head_ret.parquet")
    fi.to_parquet(out / "head_ic.parquet")
    np.save(out / "expo.npy", expo)
    np.savez_compressed(out / "axis.npz", dates=sdates.astype("datetime64[ns]").astype("int64"),
                        symbols=sym_sp, sp_mask=sp_m, elig=elig, adj_sp=A[pos].astype("float32"),
                        pos=pos, all_dates=dates.astype("datetime64[ns]").astype("int64"))
    meta = {"variant": variant, "round": a.rnd, "path": a.path, "seeds": list(SEEDS), "years": list(YEARS),
            "alpha_dim": alpha_dim, "n_heads": 96, "names": names,
            "T": T, "n_symbols_sp": int(len(sym_sp)),
            "date_range": [str(sdates[0].date()), str(sdates[-1].date())],
            "sp_members_mean": float(sp_m.sum(1).mean()), "elig_mean": float(elig.sum(1).mean())}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n== 96 头 S&P 域因子收益 (年化 %, 全期) ==")
    ann = ((1 + fr.fillna(0)).prod() ** (252 / fr.notna().sum()) - 1) * 100
    shp = fr.mean() / fr.std() * np.sqrt(252)
    tab = pd.DataFrame({"年化%": ann, "Sharpe": shp, "IC均值": fi.mean(), "IC胜率": (fi > 0).mean()})
    tab["kind"] = ["alpha" if "_a" in n else "risk" for n in names]
    print(tab.groupby("kind").agg(["mean", "std", "min", "max"]).round(3).to_string())
    print("\n-- 前 10 (按 Sharpe) --"); print(tab.sort_values("Sharpe", ascending=False).head(10).round(3).to_string())
    print("-- 后 5 --"); print(tab.sort_values("Sharpe").head(5).round(3).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
