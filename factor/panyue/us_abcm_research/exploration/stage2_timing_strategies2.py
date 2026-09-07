#!/usr/bin/env python3
"""Stage-2 因子择时 · 第二批 (S&P 500 域): 降噪 / 换手控制 / 仓位管理 / 稀疏头选择。

第一批 (stage2_timing_strategies.py) 的 22 个"头加权择时"全部跑输基线, 诊断指向两个真实抓手:
  ① 分数 21 日截面自相关仅 0.323 → 高频抖动, 平滑可同时降噪与降换手
  ② 月末 Top20 年换手 21.7 → 费用约 3.2%/年, 缓冲带可直接省下

本批把择时的作用点从"头权重"移到"组合构造与仓位", 与文献口径一致 (因子择时本质是给 beta 暴露择时)。
"""
from __future__ import annotations
import argparse, json, sys, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, card_table, PHASES   # noqa: E402
from stage2_timing_strategies import state_vars, norm, zs           # noqa: E402
import ensemble_group_backtest as E                                  # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"
OUT = HERE.parent / "rounds/r4/stage2_timing"
LAG_RET, LAG_IC = 2, 21


def smooth(sc: np.ndarray, k: int, elig: np.ndarray) -> np.ndarray:
    if k <= 1:
        return sc
    out = pd.DataFrame(sc).rolling(k, min_periods=max(1, k // 3)).mean().to_numpy()
    out[~elig] = np.nan
    return out


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--tag", default="v2"); a = ap.parse_args()
    ev = SP500Evaluator(BASE)
    root = HERE.parent / "rounds/r3/results/stage1_serving/us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
    raw, _ = E.load_ensemble_scores(serving_root=root)
    raw.index = pd.DatetimeIndex(pd.to_datetime(raw.index)).normalize()
    raw = raw.reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    raw[~ev.elig] = np.nan
    X = ev.load_expo(BASE)
    names = ev.names
    kinds = np.array(["alpha" if "_a" in n else "risk" for n in names])
    frk = pd.DataFrame(ev.head_ret.to_numpy()).shift(LAG_RET)
    fik = pd.DataFrame(ev.head_ic.to_numpy()).shift(LAG_IC)
    cards = []

    def add(sc, name, tns=(20, 10), **kw):
        for tn in tns:
            cards.append(ev.scorecard(sc, name, tn, **kw))

    print(f"[v2] 底座 {ev.T}日 × {ev.N}标的; 判据 = 5相位全正 ∧ 正年≥5/7\n")
    print("── P0 基线 ──")
    add(raw, "P0 Stage-1 raw (基线)")

    print("\n── P1 分数时序平滑 ──")
    sm = {}
    for k in (10, 21, 42, 63, 126):
        sm[k] = smooth(raw, k, ev.elig)
        add(sm[k], f"P1 平滑{k}d")

    print("\n── P2 换手缓冲带 (raw) ──")
    for bf in (1.5, 2.0, 3.0):
        add(raw, f"P2 缓冲带{bf:g}×", buffer=bf)

    print("\n── P3 平滑 + 缓冲带 ──")
    for k in (21, 63):
        for bf in (2.0, 3.0):
            add(sm[k], f"P3 平滑{k}d+缓冲{bf:g}×", buffer=bf)

    print("\n── P4 稀疏头选择 (只用滚动表现最好的 K 头, 严格 OOS) ──")
    for K in (8, 16, 32):
        for stat, lbl, src in (("ic", "IC", fik), ("shp", "Sharpe", None)):
            if src is None:
                m = frk.rolling(126, min_periods=63).mean().to_numpy()
                s = frk.rolling(126, min_periods=63).std().to_numpy()
                val = np.divide(m, s, out=np.full_like(m, np.nan), where=np.isfinite(s) & (s > 1e-9))
            else:
                val = src.rolling(126, min_periods=63).mean().to_numpy()
            w = np.zeros_like(val)
            for t in range(ev.T):
                v = val[t]
                if np.isfinite(v).sum() < K:
                    w[t] = (kinds == "alpha").astype(float)      # 冷启动退回 alpha 等权
                    continue
                top = np.argsort(np.where(np.isfinite(v), v, -np.inf))[::-1][:K]
                w[t, top] = 1.0
            sc = ev.score_from_weights(norm(w), BASE)
            sc63 = smooth(sc, 63, ev.elig)
            add(sc63, f"P4 Top{K}头({lbl})+平滑63d", tns=(20,))

    print("\n── P5 仓位择时 (选股不变, 只管仓位) ──")
    sv = state_vars(ev.dates)
    base_sc = sm[63]
    # 5a 波动率管理: 仓位 ∝ σ_target/σ_realized(组合代理用市场波动), 上限 1
    mv = sv["mkt_vol"].to_numpy()
    for tgt in (0.15, 0.20):
        expo_ = np.clip(tgt / np.where(np.isfinite(mv) & (mv > 1e-6), mv, np.nan), 0.0, 1.0)
        expo_ = pd.Series(expo_).ffill().fillna(1.0).to_numpy()
        add(base_sc, f"P5 波动率管理 σ*={tgt:.0%}", tns=(20,), exposure=expo_)
    # 5b VIX 阈值降仓
    vix = sv["vix"].to_numpy()
    qv = pd.Series(vix).expanding(252).quantile(0.8).to_numpy()
    expo_v = np.where(np.isfinite(qv) & (vix > qv), 0.5, 1.0)
    add(base_sc, "P5 VIX>P80 半仓", tns=(20,), exposure=expo_v)
    # 5c 市场趋势 (200日均线下方降仓)
    gspc = sv.index.to_series().index  # noqa
    from gild_vs_fmp_backtest import _wide
    import index_domain_backtest as IDB
    sp = _wide(IDB.BENCH_MATRIX)["^GSPC"].reindex(ev.dates, method="ffill")
    ma200 = sp.rolling(200, min_periods=100).mean()
    expo_t = np.where((sp > ma200).to_numpy(), 1.0, 0.5)
    add(base_sc, "P5 趋势(200MA)半仓", tns=(20,), exposure=expo_t)

    print("\n── P6 头一致性 (多少头同时看好, 而非加权平均) ──")
    Xa = X[:, :, kinds == "alpha"]
    for th in (0.5, 1.0):
        cons = np.nansum(Xa > th, axis=2).astype("float64")
        cons[~ev.elig] = np.nan
        add(smooth(cons, 63, ev.elig), f"P6 alpha头一致性>{th:g}+平滑63d", tns=(20,))
    # 分位一致性: 各头截面 rank_pct 的中位数 (稳健于均值)
    med = np.nanmedian(Xa, axis=2); med[~ev.elig] = np.nan
    add(smooth(med, 63, ev.elig), "P6 alpha头中位数+平滑63d", tns=(20,))

    tab = card_table(cards)
    tab.to_parquet(OUT / f"strategy_cards_{a.tag}.parquet")
    json.dump([{k: v for k, v in c.items() if k != "_phases"} for c in cards],
              open(OUT / f"strategy_cards_{a.tag}.json", "w"), ensure_ascii=False, indent=2, default=float)
    print("\n== 汇总 (按 最差相位超额 降序 — 稳定性优先) ==")
    print(tab.sort_values("超额_最差相位%", ascending=False).round(2).to_string(index=False))
    ok = tab[(tab["相位全正"]) & (tab["正年数_月末"] >= 5)]
    print(f"\n== 通过判据 (5相位全正 ∧ 正年≥5/7): {len(ok)} 个 ==")
    if len(ok):
        print(ok.sort_values("超额_最差相位%", ascending=False).round(2).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
