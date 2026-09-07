#!/usr/bin/env python3
"""Stage-2 择时候选 · 风格归因 (决定性检验)。

平台扫描给出 201/351 个"通过"单元, 但两处红旗指向同一个替代解释:
  ① 只有平滑窗 84–189 日大赢 (1–63 与 252 都不行) —— 长平滑把头暴露变成了慢变量;
  ② alpha 头与 risk 头一致性**都**赢 —— 赢的若是 alpha 信息, risk 头不该赢。
替代假设 H_style: 长平滑后的头暴露 ≈ 过去半年的动量/低波/大盘暴露, 策略只是变相风格因子,
在 2020–2026 的大盘动量行情里自然跑赢, 与 Stage-1 模型无关。

检验:
  (A) 裸风格基线 —— 用同一口径 (S&P 域 / 月末 / Top-N / 千1.5) 直接按 126 日动量、低波、市值选股;
  (B) 相关性 —— 候选分数与各风格暴露的截面秩相关;
  (C) 风格中性化 —— 分数对 [mom126, vol60, size, beta, price] 截面残差化后重跑, 看超额是否幸存;
  (D) 超额收益时序回归 —— 策略超额对 (动量基线超额, 市场) 回归, 看 alpha 是否显著。
"""
from __future__ import annotations
import sys, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from scipy.stats import spearmanr

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, PHASES     # noqa: E402
import ensemble_group_backtest as E                        # noqa: E402
import index_domain_backtest as IDB                        # noqa: E402
import multi_universe_backtest as MU                       # noqa: E402
from gild_vs_fmp_backtest import _wide                     # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"
OUT = HERE.parent / "rounds/r4/stage2_timing"


def smooth(sc, k, elig):
    if k <= 1: return sc
    o = pd.DataFrame(sc).rolling(k, min_periods=max(1, k // 3)).mean().to_numpy()
    o[~elig] = np.nan; return o


def main() -> int:
    ev = SP500Evaluator(BASE)
    X = ev.load_expo(BASE)
    kinds = np.array(["alpha" if "_a" in n else "risk" for n in ev.names])
    A = ev.close                                    # (T,N) 复权价
    R = pd.DataFrame(A, index=ev.dates).pct_change(fill_method=None)   # ★ index 必须是 dates, 否则与市场序列对不齐

    # ── 风格暴露 (S&P 域内, 逐日) ──
    dfA = pd.DataFrame(A, index=ev.dates)
    mom126 = dfA.pct_change(126, fill_method=None).to_numpy()
    mom252_21 = (dfA.shift(21) / dfA.shift(252) - 1).to_numpy()
    vol60 = R.rolling(60, min_periods=30).std().to_numpy()
    rev21 = dfA.pct_change(21, fill_method=None).to_numpy()
    mc = pd.read_parquet(MU.SC / "panel_marketcap.parquet").reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    size = np.log(np.where(mc > 0, mc, np.nan))
    sp = _wide(IDB.BENCH_MATRIX)["^GSPC"].reindex(ev.dates, method="ffill")
    mr = sp.pct_change().to_numpy()
    mser = pd.Series(mr, index=ev.dates)
    cov = R.rolling(252, min_periods=120).cov(mser).to_numpy()
    mvar = mser.rolling(252, min_periods=120).var().to_numpy()[:, None]
    beta = np.divide(cov, mvar, out=np.full_like(cov, np.nan), where=np.isfinite(mvar) & (mvar > 0))
    assert np.isfinite(beta).any(), "beta 全 NaN — 索引对齐失败"
    print(f"[attrib] beta 有效格 {np.isfinite(beta).mean():.1%}, 中位 {np.nanmedian(beta):.2f}")
    STY = {"mom126": mom126, "mom12_1": mom252_21, "vol60": vol60, "rev21": rev21, "size": size, "beta": beta}
    for k in STY: STY[k] = np.where(ev.elig, STY[k], np.nan)

    # ── 候选分数 ──
    root = HERE.parent / "rounds/r3/results/stage1_serving/us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
    raw, _ = E.load_ensemble_scores(serving_root=root)
    raw.index = pd.DatetimeIndex(pd.to_datetime(raw.index)).normalize()
    raw = raw.reindex(index=ev.dates, columns=ev.symbols).to_numpy(); raw[~ev.elig] = np.nan
    cons_a = np.nansum(X[:, :, kinds == "alpha"] > 1.0, axis=2).astype("float64"); cons_a[~ev.elig] = np.nan
    cons_r = np.nansum(X[:, :, kinds == "risk"] > 1.0, axis=2).astype("float64"); cons_r[~ev.elig] = np.nan
    CAND = {"候选1 一致性alpha>1 平滑63": smooth(cons_a, 63, ev.elig),
            "候选2 一致性alpha>1 平滑126": smooth(cons_a, 126, ev.elig),
            "候选3 raw 平滑126": smooth(raw, 126, ev.elig),
            "候选4 raw 平滑147": smooth(raw, 147, ev.elig),
            "候选5 一致性risk>1 平滑126": smooth(cons_r, 126, ev.elig),
            "对照 raw 无平滑": raw}

    def card(sc, tn=20):
        ex = np.array([ev.run_phase(sc, p, tn)["超额%"] for p in PHASES])
        me = ev.run_phase(sc, "me", tn)
        return ex[0], ex[1:].mean(), ex.min(), me["正年数"], me["最差年%"], me["IR"], me["年换手"]

    # ── (A) 裸风格基线 ──
    print("== (A) 裸风格基线 (同口径: S&P域 / 月末+4相位 / Top20 / 千1.5) ==")
    print(f"{'信号':<28s}{'月末':>8s}{'4相位均':>9s}{'最差相位':>9s}{'正年':>5s}{'最差年':>8s}{'IR':>7s}")
    style_scores = {"纯动量 mom126": mom126, "纯动量 12-1": mom252_21, "低波动 −vol60": -vol60,
                    "反转 −rev21": -rev21, "大市值 size": size, "低beta −beta": -beta}
    style_cards = {}
    for lbl, s in style_scores.items():
        for k in (1, 126):
            sc = smooth(np.where(ev.elig, s, np.nan), k, ev.elig)
            c = card(sc); style_cards[f"{lbl}|{k}"] = c
            print(f"{lbl + (' 平滑126' if k > 1 else ''):<28s}{c[0]:+8.2f}{c[1]:+9.2f}{c[2]:+9.2f}{c[3]:>5d}{c[4]:+8.2f}{c[5]:+7.2f}")

    print("\n== 候选 ==")
    for lbl, sc in CAND.items():
        c = card(sc)
        print(f"{lbl:<28s}{c[0]:+8.2f}{c[1]:+9.2f}{c[2]:+9.2f}{c[3]:>5d}{c[4]:+8.2f}{c[5]:+7.2f}")

    # ── (B) 候选分数与风格的截面秩相关 ──
    print("\n== (B) 候选分数 vs 风格暴露 的截面秩相关 (全期均值) ==")
    hdr = f"{'候选':<28s}" + "".join(f"{k:>10s}" for k in STY)
    print(hdr)
    for lbl, sc in CAND.items():
        cs = []
        for k, v in STY.items():
            rs = []
            for t in range(0, ev.T, 5):
                m = ev.elig[t] & np.isfinite(sc[t]) & np.isfinite(v[t])
                if m.sum() >= 100:
                    rs.append(spearmanr(sc[t][m], v[t][m]).correlation)
            cs.append(np.nanmean(rs))
        print(f"{lbl:<28s}" + "".join(f"{c:>+10.3f}" for c in cs))

    # ── (C) 风格中性化后重跑 (逐风格拆解 + 组合) ──
    print("\n== (C) 风格中性化后重跑 (逐日截面残差化, Top20 月末+4相位) ==")
    for k, v in STY.items():
        cov_ = np.isfinite(v)[ev.elig].mean()
        if cov_ < 0.5:
            print(f"  ⚠ 风格 {k} 有效覆盖仅 {cov_:.1%}, 中性化会大量丢样本")

    def neutralize(sc, keys):
        res = np.full_like(sc, np.nan)
        for t in range(ev.T):
            m = ev.elig[t] & np.isfinite(sc[t])
            for k in keys: m &= np.isfinite(STY[k][t])
            if m.sum() < 100: continue
            Z = np.column_stack([np.ones(m.sum())] + [STY[k][t][m] for k in keys])
            Z[:, 1:] = (Z[:, 1:] - Z[:, 1:].mean(0)) / np.where(Z[:, 1:].std(0) > 0, Z[:, 1:].std(0), 1)
            b, *_ = np.linalg.lstsq(Z, sc[t][m], rcond=None)
            res[t, m] = sc[t][m] - Z @ b
        return res

    combos = [(["vol60"], "−vol60"), (["mom126", "mom12_1"], "−动量"), (["size"], "−size"),
              (["beta"], "−beta"), (["vol60", "size", "beta"], "−vol/size/beta"),
              (["mom126", "mom12_1", "vol60", "size", "beta"], "−全部5风格")]
    hdr = f"{'候选':<26s}{'原始':>8s}" + "".join(f"{lbl:>16s}" for _, lbl in combos)
    print(hdr)
    for lbl, sc in CAND.items():
        base_c = card(sc)
        cells = [f"{base_c[0]:+8.2f}"]
        for keys, _ in combos:
            r = neutralize(sc, keys)
            n_ok = np.isfinite(r).sum(1).mean()
            c = card(r)
            cells.append(f"{c[0]:+8.2f}/{c[2]:+6.2f}")
        print(f"{lbl:<26s}" + "".join(f"{x:>16s}" for x in cells))
    print("  (每格 = 月末超额% / 最差相位超额%)")

    # ── (D) 超额时序回归 ──
    print("\n== (D) 策略日超额 对 (纯动量126策略超额, 市场) 的回归 ==")
    momnav = ev.run_phase(smooth(np.where(ev.elig, mom126, np.nan), 1, ev.elig), "me", 20)["nav"]
    bm = ev.bench.reindex(momnav.index, method="ffill"); bm = bm / bm.iloc[0]
    mom_ex = (momnav.pct_change() - bm.pct_change()).dropna()
    print(f"{'候选':<28s}{'alpha年化%':>11s}{'t(alpha)':>10s}{'β_mom':>8s}{'R²':>7s}")
    for lbl, sc in CAND.items():
        nav = ev.run_phase(sc, "me", 20)["nav"]
        ex = (nav.pct_change() - bm.reindex(nav.index).pct_change()).dropna()
        idx = ex.index.intersection(mom_ex.index)
        y = ex.reindex(idx).to_numpy(); x = mom_ex.reindex(idx).to_numpy()
        m = np.isfinite(y) & np.isfinite(x); y, x = y[m], x[m]
        Z = np.column_stack([np.ones(len(x)), x])
        b, *_ = np.linalg.lstsq(Z, y, rcond=None)
        resid = y - Z @ b
        se = np.sqrt((resid @ resid) / (len(y) - 2) * np.linalg.inv(Z.T @ Z)[0, 0])
        r2 = 1 - resid.var() / y.var()
        print(f"{lbl:<28s}{b[0]*252*100:>+11.2f}{b[0]/se:>+10.2f}{b[1]:>+8.2f}{r2:>7.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
