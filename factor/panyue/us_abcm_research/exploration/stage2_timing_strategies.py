#!/usr/bin/env python3
"""Stage-2 因子择时策略集 (S&P 500 域)。

每个策略 = 一个把 96 头映射到逐日权重 w (T,96) 的函数; 分数 = Σ_h w[t,h]·expo[t,:,h]。
**严格 OOS**: t 日权重只用 t 日已知信息 —— head_ret[t] 要到 t+2 收盘才可知 (shift 2),
head_ic[t] 要到 t+21 才可知 (shift 21); regime / 状态变量同样只用 ≤ t 的观测。

用法: python stage2_timing_strategies.py [--only 名称前缀] [--top-n 20,10]
"""
from __future__ import annotations
import argparse, json, sys, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, card_table, PHASES   # noqa: E402
import index_domain_backtest as IDB                                  # noqa: E402
from gild_vs_fmp_backtest import _wide                               # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"
OUT = HERE.parent / "rounds/r4/stage2_timing"
LAG_RET, LAG_IC = 2, 21           # 因子收益 / IC 的可知滞后 (交易日)


def norm(w: np.ndarray) -> np.ndarray:
    """逐行 L1 归一 (Σ|w| = 1); 全零行退化为等权。"""
    s = np.abs(w).sum(axis=1, keepdims=True)
    out = np.divide(w, s, out=np.zeros_like(w), where=s > 0)
    bad = (s.ravel() <= 0)
    if bad.any():
        out[bad] = 1.0 / w.shape[1]
    return out


def zs(a: np.ndarray, axis: int = 1) -> np.ndarray:
    m = np.nanmean(a, axis=axis, keepdims=True)
    s = np.nanstd(a, axis=axis, keepdims=True)
    return np.divide(a - m, s, out=np.zeros_like(a), where=s > 0)


# ════════ 状态变量 (regime 用) ════════
def state_vars(dates: pd.DatetimeIndex) -> pd.DataFrame:
    b = _wide(IDB.BENCH_MATRIX)
    px = b.reindex(dates, method="ffill")
    sp = px["^GSPC"]
    out = pd.DataFrame(index=dates)
    out["vix"] = px["^VIX"]
    out["vix_ts"] = px["^VIX3M"] / px["^VIX"]                 # 期限结构 (<1 = 倒挂/恐慌)
    out["slope"] = px["^TNX"] - px["^IRX"]                    # 收益率曲线斜率
    out["tnx_d21"] = px["^TNX"].diff(21)
    r = sp.pct_change()
    out["mkt_vol"] = r.rolling(21).std() * np.sqrt(252)
    out["mkt_mom"] = sp / sp.shift(126) - 1
    out["mkt_dd"] = sp / sp.cummax() - 1
    return out.ffill()


# ════════ 策略定义 ════════
def build(ev: SP500Evaluator) -> dict:
    T = ev.T
    names = ev.names
    kinds = np.array(["alpha" if "_a" in n else "risk" for n in names])
    is_a = (kinds == "alpha").astype(float)
    is_r = (kinds == "risk").astype(float)
    FR = ev.head_ret.to_numpy()                    # (T,96) 因子日收益 (t 日信号口径)
    FI = ev.head_ic.to_numpy()                     # (T,96) 日度 RankIC
    frk = pd.DataFrame(FR).shift(LAG_RET)          # 可知化
    fik = pd.DataFrame(FI).shift(LAG_IC)
    S = {}

    # ── 静态对照 ──────────────────────────────────────────────
    S["S1 alpha等权 (=Stage-1 raw)"] = np.tile(norm(is_a[None]), (T, 1))
    S["S2 risk头反向等权"] = np.tile(norm(-is_r[None]), (T, 1))
    S["S3 alpha − risk"] = np.tile(norm((is_a - is_r)[None]), (T, 1))

    # ── 时序择时: 因子反转 / 动量 ─────────────────────────────
    for K, lbl in ((63, "3M"), (21, "1M"), (252, "12M")):
        past = frk.rolling(K, min_periods=K // 2).sum().to_numpy()
        S[f"T1 因子反转 {lbl}"] = norm(-zs(past))
        S[f"T2 因子动量 {lbl}"] = norm(zs(past))
    past12_1 = (frk.rolling(252, min_periods=126).sum() - frk.rolling(21, min_periods=10).sum()).to_numpy()
    S["T3 因子动量 12−1"] = norm(zs(past12_1))
    S["T4 因子反转 12−1"] = norm(-zs(past12_1))

    # ── 风险管理: 1/σ² 与风险平价 ─────────────────────────────
    vol60 = frk.rolling(60, min_periods=30).std().to_numpy()
    inv_v2 = np.divide(1.0, vol60**2, out=np.zeros_like(vol60), where=np.isfinite(vol60) & (vol60 > 1e-8))
    inv_v = np.divide(1.0, vol60, out=np.zeros_like(vol60), where=np.isfinite(vol60) & (vol60 > 1e-8))
    sgn_a = np.where(np.tile(is_a, (T, 1)) > 0, 1.0, -1.0)          # alpha 多 / risk 空 的先验符号
    S["V1 1/σ² × (alpha−risk)"] = norm(inv_v2 * sgn_a)
    S["V2 风险平价 1/σ × (alpha−risk)"] = norm(inv_v * sgn_a)
    S["V3 1/σ² × 反转3M"] = norm(inv_v2 * -zs(frk.rolling(63, min_periods=30).sum().to_numpy()))

    # ── 滚动 IC 择时 ──────────────────────────────────────────
    for K in (63, 126, 252):
        icm = fik.rolling(K, min_periods=K // 2).mean().to_numpy()
        S[f"I1 滚动IC {K}d"] = norm(zs(icm))
    icm126 = fik.rolling(126, min_periods=63).mean().to_numpy()
    ics126 = fik.rolling(126, min_periods=63).std().to_numpy()
    icir = np.divide(icm126, ics126, out=np.zeros_like(icm126), where=np.isfinite(ics126) & (ics126 > 1e-9))
    S["I2 滚动ICIR 126d"] = norm(zs(icir))

    # ── 滚动 Sharpe (因子收益口径的动量) ───────────────────────
    m126 = frk.rolling(126, min_periods=63).mean().to_numpy()
    s126 = frk.rolling(126, min_periods=63).std().to_numpy()
    shp = np.divide(m126, s126, out=np.zeros_like(m126), where=np.isfinite(s126) & (s126 > 1e-9))
    S["T5 滚动Sharpe 126d"] = norm(zs(shp))
    S["T6 滚动Sharpe 反向"] = norm(-zs(shp))

    return S


def build_regime(ev: SP500Evaluator) -> dict:
    """Regime 条件择时: 用 ≤ t 的状态变量把历史切成态, 用**同态历史**的头表现定权重。"""
    T = ev.T
    sv = state_vars(ev.dates)
    frk = pd.DataFrame(ev.head_ret.to_numpy()).shift(LAG_RET).to_numpy()
    S = {}

    def regime_weights(lab: np.ndarray, n_state: int, min_hist: int = 252) -> np.ndarray:
        """t 日权重 = 过去同态日子里各头的平均因子收益 z-score (扩张窗, 严格 OOS)。"""
        w = np.zeros((T, frk.shape[1]))
        csum = np.zeros((n_state, frk.shape[1])); ccnt = np.zeros(n_state)
        for t in range(T):
            if t >= min_hist:
                s = lab[t]
                if s >= 0 and ccnt[s] >= 60:
                    mu = csum[s] / ccnt[s]
                    w[t] = zs(mu[None])[0]
            # 累积 t 日可知的观测 (frk 已 shift, 故 frk[t] 是 t 日已知的)
            s0 = lab[t]
            if s0 >= 0 and np.isfinite(frk[t]).all():
                csum[s0] += frk[t]; ccnt[s0] += 1
        return norm(w)

    # C1: VIX 分位两态 (用扩张窗分位, 避免前视)
    vix = sv["vix"].to_numpy()
    q = pd.Series(vix).expanding(252).quantile(0.7).to_numpy()
    lab2 = np.where(np.isfinite(q), (vix > q).astype(int), -1)
    S["R1 VIX两态 (扩张分位0.7)"] = regime_weights(lab2, 2)

    # C2: VIX 期限结构两态 (倒挂 = 恐慌)
    ts_ = sv["vix_ts"].to_numpy()
    lab_ts = np.where(np.isfinite(ts_), (ts_ < 1.0).astype(int), -1)
    S["R2 VIX期限结构两态"] = regime_weights(lab_ts, 2)

    # C3: 收益率曲线斜率两态
    sl = sv["slope"].to_numpy()
    qs = pd.Series(sl).expanding(252).quantile(0.5).to_numpy()
    lab_sl = np.where(np.isfinite(qs), (sl > qs).astype(int), -1)
    S["R3 收益率曲线两态"] = regime_weights(lab_sl, 2)

    # C4: 市场回撤两态 (drawdown > 10%)
    dd = sv["mkt_dd"].to_numpy()
    S["R4 市场回撤两态"] = regime_weights(np.where(np.isfinite(dd), (dd < -0.10).astype(int), -1), 2)

    return S


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    ap.add_argument("--top-n", default="20,10")
    ap.add_argument("--tag", default="v1")
    a = ap.parse_args()
    tns = [int(x) for x in a.top_n.split(",")]
    ev = SP500Evaluator(BASE)
    print(f"[strat] 底座 {ev.T} 日 × {ev.N} 标的; 基准 ^SP500TR; 域 S&P500 PIT (日均 {ev.sp_mask.sum(1).mean():.0f})")
    S = {**build(ev), **build_regime(ev)}
    if a.only:
        S = {k: v for k, v in S.items() if k.startswith(a.only)}
    print(f"[strat] 策略 {len(S)} 个 × TopN {tns} × 相位 {PHASES}\n")
    cards = []
    for name, w in S.items():
        sc = ev.score_from_weights(w, BASE)
        for tn in tns:
            cards.append(ev.scorecard(sc, name, tn))
    tab = card_table(cards)
    tab.to_parquet(OUT / f"strategy_cards_{a.tag}.parquet")
    json.dump([{k: v for k, v in c.items() if k != "_phases"} for c in cards],
              open(OUT / f"strategy_cards_{a.tag}.json", "w"), ensure_ascii=False, indent=2, default=float)
    print("\n== 汇总 (按 5 相位均超额降序) ==")
    print(tab.sort_values("超额_5相位均%", ascending=False).round(2).to_string(index=False))
    ok = tab[(tab["相位全正"]) & (tab["正年数_月末"] >= 5)]
    print(f"\n== 通过「稳定跑赢」判据 (5相位全正 ∧ 正年≥5/7): {len(ok)} 个 ==")
    if len(ok):
        print(ok.sort_values("超额_最差相位%", ascending=False).round(2).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
