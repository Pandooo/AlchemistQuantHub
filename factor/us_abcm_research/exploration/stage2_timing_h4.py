#!/usr/bin/env python3
"""H4 前置门 + 基线 (S&P 500 域)。

H4 (SPEC 0.5.0 ⑧ 提出的前置门): 因子择时是否有可乘之机, 取决于 96 个头的因子收益是否**可预测**。
  ① 自相关: 头暴露的持续性 (换手代价) 与因子收益的 AR(1)
  ② TS 动量可预测性: 过去 K 个月因子收益 → 未来 1 个月, 逐头 pooled 回归 t / 命中率
  ③ PC 集中度: 96 条因子收益的主成分方差解释 (若 PC1 独大 → 96 头只是一个因子的复本, 择时无空间)
  ④ 对 S&P 个股收益的解释力: risk 头 vs CAPM + 本地风格代理 的滚动 R²

基线 (同一记分卡): raw Stage-1 分数 / 96 头等权 / alpha 头等权 / risk 头等权。
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, card_table   # noqa: E402
import ensemble_group_backtest as E                          # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"
OUT = HERE.parent / "rounds/r4/stage2_timing"


def main() -> int:
    ev = SP500Evaluator(BASE)
    fr = ev.head_ret; names = ev.names
    print(f"[h4] 底座 {ev.T} 日 × {ev.N} 标的 × 96 头  {ev.dates[0].date()} → {ev.dates[-1].date()}")

    # ── ① 自相关 ────────────────────────────────────────────────
    X = ev.load_expo(BASE)
    ac_expo = []
    for h in range(96):
        a = X[:-1, :, h].astype("float64"); b = X[1:, :, h].astype("float64")
        m = np.isfinite(a) & np.isfinite(b) & ev.elig[:-1] & ev.elig[1:]
        ac_expo.append(np.corrcoef(a[m], b[m])[0, 1])
    ac_expo = np.array(ac_expo)
    ar1 = np.array([fr[n].autocorr(1) for n in names])
    print(f"\n① 自相关: 头暴露 lag1 截面相关 均值 {ac_expo.mean():.3f} (min {ac_expo.min():.3f} max {ac_expo.max():.3f})"
          f"\n   因子日收益 AR(1) 均值 {np.nanmean(ar1):+.4f} (|AR1|>0.05 的头 {int((np.abs(ar1)>0.05).sum())}/96)")

    # ── ② TS 动量可预测性 (月频 pooled) ─────────────────────────
    mret = fr.resample("ME").apply(lambda s: (1 + s.fillna(0)).prod() - 1)
    print("\n② TS 动量 pooled 回归 (月频, 96 头堆叠; 预测变量=过去K月累计, 目标=下月)")
    rows = []
    for K in (1, 3, 6, 12):
        px = mret.rolling(K).sum().shift(1)   # 用到上月末为止的过去 K 月
        y = mret
        a = px.to_numpy().ravel(); b = y.to_numpy().ravel()
        m = np.isfinite(a) & np.isfinite(b)
        a, b = a[m], b[m]
        beta = np.polyfit(a, b, 1)[0]
        r = np.corrcoef(a, b)[0, 1]
        t = r * np.sqrt(len(a) - 2) / np.sqrt(max(1 - r**2, 1e-12))
        hit = float(((a > 0) == (b > 0)).mean())
        rows.append({"K月": K, "beta": beta, "corr": r, "t": t, "同号率": hit, "N": len(a)})
    ts = pd.DataFrame(rows); print(ts.round(4).to_string(index=False))
    # 12-1 (跳过最近一月, Ehsani-Linnainmaa 口径)
    px = (mret.rolling(12).sum() - mret).shift(1); y = mret
    a = px.to_numpy().ravel(); b = y.to_numpy().ravel(); m = np.isfinite(a) & np.isfinite(b)
    r = np.corrcoef(a[m], b[m])[0, 1]; t = r * np.sqrt(m.sum() - 2) / np.sqrt(max(1 - r**2, 1e-12))
    print(f"   12−1 (跳最近月): corr {r:+.4f}  t {t:+.2f}  同号率 {((a[m]>0)==(b[m]>0)).mean():.3f}")

    # ── ③ PC 集中度 ─────────────────────────────────────────────
    Z = fr.fillna(0.0).to_numpy()
    Z = (Z - Z.mean(0)) / np.where(Z.std(0) > 0, Z.std(0), 1)
    ev_, _ = np.linalg.eigh(np.cov(Z.T))
    ev_ = ev_[::-1]; ratio = ev_ / ev_.sum()
    print(f"\n③ PC 集中度 (96 条因子收益): PC1 {ratio[0]*100:.1f}%  PC1-3 {ratio[:3].sum()*100:.1f}%  "
          f"PC1-10 {ratio[:10].sum()*100:.1f}%  达 90% 需 {int(np.searchsorted(np.cumsum(ratio), 0.9))+1} 个 PC")
    print(f"   头间平均两两相关 {np.corrcoef(fr.fillna(0).T.to_numpy()).mean():.3f}")

    # ── ④ 基线 ──────────────────────────────────────────────────
    print("\n④ 基线记分卡 (S&P 500 域, 含千1.5, 对 ^SP500TR)")
    cards = []
    root = HERE.parent / "rounds/r3/results/stage1_serving/us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
    raw, _ = E.load_ensemble_scores(serving_root=root)
    raw.index = pd.DatetimeIndex(pd.to_datetime(raw.index)).normalize()
    raw = raw.reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    raw[~ev.elig] = np.nan
    for tn in (20, 10):
        cards.append(ev.scorecard(raw, "B0 Stage-1 raw (r3 weekly)", tn))
    kinds = np.array(["alpha" if "_a" in n else "risk" for n in names])
    for lbl, sel in (("B1 96头等权", np.ones(96)), ("B2 alpha头等权", (kinds == "alpha").astype(float)),
                     ("B3 risk头等权", (kinds == "risk").astype(float))):
        w = np.tile(sel / np.abs(sel).sum(), (ev.T, 1))
        sc = ev.score_from_weights(w, BASE)
        for tn in (20, 10):
            cards.append(ev.scorecard(sc, lbl, tn))
    tab = card_table(cards)
    OUT.mkdir(parents=True, exist_ok=True)
    tab.to_parquet(OUT / "baseline_cards.parquet")
    json.dump({"ac_expo_mean": float(ac_expo.mean()), "ar1_mean": float(np.nanmean(ar1)),
               "pc1": float(ratio[0]), "pc10": float(ratio[:10].sum()), "ts_table": ts.to_dict("records")},
              open(OUT / "h4_diag.json", "w"), ensure_ascii=False, indent=2)
    print("\n" + tab.round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
