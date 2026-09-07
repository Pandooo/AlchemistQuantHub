#!/usr/bin/env python3
"""Stage-2 因子择时 · 第三批: 跳跃模型 regime / LightGBM 域内专训 / 组合优化 / 行业中性。

覆盖 SPEC 0.5.0 ⑧ 建议路线的第二层 (Shu–Mulvey 稀疏跳跃模型, 本地 ^VIX/^TNX/^FVX 2010 起)
与 §10.1 登记的 Stage-2 树 (改为**只在 S&P 域内**训练与预测)。

严格 OOS: 跳跃模型逐月用 ≤ t 数据重拟合; 树逐年重训且训练窗末尾裁 embargo (21 日) 防 fwd20 前视。
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, card_table, PHASES   # noqa: E402
from stage2_timing_styleref import smooth, csrank                    # noqa: E402
from stage2_timing_strategies import state_vars                      # noqa: E402
import ensemble_group_backtest as E                                  # noqa: E402
import index_domain_backtest as IDB                                  # noqa: E402
import multi_universe_backtest as MU                                 # noqa: E402
from gild_vs_fmp_backtest import _wide                               # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"
OUT = HERE.parent / "rounds/r4/stage2_timing"
EMBARGO = 21


# ════════ 稀疏跳跃模型 (Shu–Mulvey) ════════
def fit_jump(Xs: np.ndarray, K: int, lam: float, n_iter: int = 15, seed: int = 0):
    """min Σ_t ||x_t − μ_{s_t}||² + λ Σ_t 1[s_t ≠ s_{t−1}]; 交替 (DP 求 s | μ) 与 (更新 μ | s)。"""
    T, d = Xs.shape
    rng = np.random.default_rng(seed)
    mu = Xs[rng.choice(T, K, replace=False)].copy()
    s = np.zeros(T, dtype=int)
    for _ in range(n_iter):
        cost = ((Xs[:, None, :] - mu[None, :, :]) ** 2).sum(2)        # (T,K)
        V = np.full((T, K), np.inf); B = np.zeros((T, K), dtype=int)
        V[0] = cost[0]
        for t in range(1, T):
            prev = V[t - 1]
            for k in range(K):
                c = prev + lam * (np.arange(K) != k)
                j = int(np.argmin(c)); B[t, k] = j; V[t, k] = cost[t, k] + c[j]
        s_new = np.zeros(T, dtype=int); s_new[-1] = int(np.argmin(V[-1]))
        for t in range(T - 1, 0, -1):
            s_new[t - 1] = B[t, s_new[t]]
        mu_new = np.array([Xs[s_new == k].mean(0) if (s_new == k).any() else mu[k] for k in range(K)])
        if (s_new == s).all():
            s, mu = s_new, mu_new; break
        s, mu = s_new, mu_new
    return s, mu


def oos_regime(sv: pd.DataFrame, cols: list[str], K: int, lam: float, min_hist: int = 504) -> np.ndarray:
    """逐月末用 ≤ t 的数据重拟合跳跃模型, 取 s_t 作为该月末起的状态 (严格 OOS)。

    标签在月末 e 日确定 (当日收盘可知), 沿用到下个月末被覆盖。
    """
    T = len(sv)
    lab = np.full(T, -1, dtype=int)
    Z = sv[cols].to_numpy(dtype="float64")
    months = sv.index.to_period("M")
    ends = pd.Series(np.arange(T), index=sv.index).groupby(months).max().to_numpy()
    n_fit = 0
    for e in ends:
        if e < min_hist:
            continue
        W = Z[:e + 1]
        ok = np.isfinite(W).all(1)
        if ok.sum() < min_hist:
            continue
        Wo = W[ok]
        mu_, sd_ = Wo.mean(0), Wo.std(0)
        Xs = (Wo - mu_) / np.where(sd_ > 0, sd_, 1)
        s_, _ = fit_jump(Xs, K, lam)
        lab[e:] = int(s_[-1])       # 本月末定状态, 沿用至下月末被覆盖
        n_fit += 1
    if n_fit == 0:
        raise SystemExit(f"oos_regime: 一次都没拟合成功 (min_hist={min_hist}, 有效行 {np.isfinite(Z).all(1).sum()}/{T})")
    return lab


def main() -> int:
    ev = SP500Evaluator(BASE)
    X = ev.load_expo(BASE)
    kinds = np.array(["alpha" if "_a" in n else "risk" for n in ev.names])
    A = ev.close; dfA = pd.DataFrame(A, index=ev.dates); R = dfA.pct_change(fill_method=None)
    vol60 = R.rolling(60, min_periods=30).std().to_numpy()
    sp = _wide(IDB.BENCH_MATRIX)["^GSPC"].reindex(ev.dates, method="ffill"); mser = sp.pct_change()
    cov = R.rolling(252, min_periods=120).cov(mser).to_numpy()
    mvar = mser.rolling(252, min_periods=120).var().to_numpy()[:, None]
    beta = np.divide(cov, mvar, out=np.full_like(cov, np.nan), where=np.isfinite(mvar) & (mvar > 0))
    mc = pd.read_parquet(MU.SC / "panel_marketcap.parquet").reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    size = np.log(np.where(mc > 0, mc, np.nan))
    for v in (vol60, beta, size): v[~ev.elig] = np.nan
    rk = {k: csrank(v, ev.elig) for k, v in (("vol", vol60), ("beta", beta), ("size", size))}
    style_sc = smooth(rk["vol"] + rk["beta"] + rk["size"], 126, ev.elig)

    cons_a = np.nansum(X[:, :, kinds == "alpha"] > 1.0, axis=2).astype("float64"); cons_a[~ev.elig] = np.nan
    cand_a = smooth(cons_a, 126, ev.elig)
    root = HERE.parent / "rounds/r3/results/stage1_serving/us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
    raw, _ = E.load_ensemble_scores(serving_root=root)
    raw.index = pd.DatetimeIndex(pd.to_datetime(raw.index)).normalize()
    raw = raw.reindex(index=ev.dates, columns=ev.symbols).to_numpy(); raw[~ev.elig] = np.nan
    cards = []

    def add(sc, name, tns=(20,), **kw):
        for tn in tns:
            cards.append(ev.scorecard(sc, name, tn, **kw))

    # ── J: 跳跃模型 regime ──────────────────────────────────
    print("── J 稀疏跳跃模型 (Shu–Mulvey; ^VIX/^VIX3M/^TNX/^FVX + 市场波动/动量) ──")
    bfull = _wide(IDB.BENCH_MATRIX)
    full_dates = bfull.index[(bfull.index >= pd.Timestamp("2010-01-01")) & (bfull.index <= ev.dates[-1])]
    svf = state_vars(full_dates)
    bf = bfull.reindex(full_dates, method="ffill")
    svf["fvx"] = bf["^FVX"]; svf["tnx"] = bf["^TNX"]
    cols = ["vix", "vix_ts", "tnx", "fvx", "mkt_vol", "mkt_mom"]
    covr = np.isfinite(svf[cols].to_numpy()).all(1)
    print(f"  状态变量轴 {len(full_dates)} 日 ({full_dates[0].date()}→{full_dates[-1].date()}), 六列齐全 {covr.sum()} 日")
    # 基准轴末端可能早于 serving 轴几日 → ffill 式映射 (取 ≤ 该日的最后一个基准日)
    pos_in_full = np.searchsorted(full_dates.to_numpy(), ev.dates.to_numpy(), side="right") - 1
    assert (pos_in_full >= 0).all(), "serving 起点早于基准轴"
    n_ff = int((full_dates.to_numpy()[pos_in_full] != ev.dates.to_numpy()).sum())
    if n_ff:
        print(f"  ffill 映射 {n_ff} 日 (基准轴末端 {full_dates[-1].date()} < serving 末端 {ev.dates[-1].date()})")
    for K, lam in ((2, 20.0), (3, 20.0), (2, 50.0)):
        lab_full = oos_regime(svf, cols, K, lam)      # 2010 起拟合 → 2020 时已有 10 年历史
        lab = lab_full[pos_in_full]
        nz = lab[lab >= 0]
        share = {int(k): float((nz == k).mean()) for k in range(K)} if len(nz) else {}
        print(f"  K={K} λ={lam:g}: 有效 {len(nz)}/{ev.T} 日, 状态占比 {share}, 切换 {int((np.diff(lab[lab>=0])!=0).sum())} 次")
        # J1 regime 选信号: 每态用该态历史表现最好的信号 (扩张窗, OOS)
        sigs = {"cand": cand_a, "style": style_sc, "raw": raw}
        navs = {k: ev.run_phase(v, "me", 20)["nav"] for k, v in sigs.items()}
        pick = np.full(ev.T, "cand", dtype=object)
        rets = {k: v.pct_change().reindex(ev.dates).fillna(0).to_numpy() for k, v in navs.items()}
        cum = {k: np.zeros(K) for k in sigs}; cnt = np.zeros(K)
        for t in range(ev.T):
            s = lab[t]
            if s >= 0 and cnt[s] >= 60:
                best = max(sigs, key=lambda k: cum[k][s] / max(cnt[s], 1))
                pick[t] = best
            if s >= 0:
                for k in sigs: cum[k][s] += rets[k][t]
                cnt[s] += 1
        sc_j = np.where(np.array([pick == "cand"]).T, cand_a,
                        np.where(np.array([pick == "style"]).T, style_sc, raw))
        add(sc_j, f"J1 跳跃K{K}λ{lam:g} 择信号")
        # J2 regime 降仓 (高波动态半仓)
        if K == 2 and len(nz):
            vmean = [svf["mkt_vol"].to_numpy()[pos_in_full][lab == k].mean() for k in range(K)]
            risky = int(np.argmax(vmean))
            expo_ = np.where(lab == risky, 0.5, 1.0)
            add(cand_a, f"J2 跳跃K2λ{lam:g} 危险态半仓", exposure=expo_)
            add(style_sc, f"J3 跳跃K2λ{lam:g} 风格+危险态半仓", exposure=expo_)

    # ── L: LightGBM S&P 域内专训 (SPEC §10.1 设计, 改域内) ──
    print("\n── L LightGBM Stage-2 (只在 S&P 域内训练/预测, 逐年重训, embargo 21d) ──")
    import lightgbm as lgb
    fwd = np.full_like(A, np.nan)
    with np.errstate(invalid="ignore"):
        fwd[:-21] = A[21:] / A[1:-20] - 1.0
    fwd[~ev.elig] = np.nan
    # 特征: 96 头逐日截面 rank_pct − 0.5
    FEAT = np.full(X.shape, np.nan, dtype="float32")
    for h in range(X.shape[2]):
        FEAT[:, :, h] = csrank(X[:, :, h].astype("float64"), ev.elig)
    ylab = np.full_like(fwd, np.nan)
    for t in range(ev.T):
        m = ev.elig[t] & np.isfinite(fwd[t])
        if m.sum() >= 50:
            v = fwd[t][m]; ylab[t, m] = (v - v.mean()) / (v.std() if v.std() > 0 else 1)
    years = sorted({d.year for d in ev.dates})
    params = dict(objective="regression", num_leaves=31, min_data_in_leaf=500, learning_rate=0.05,
                  feature_fraction=0.8, bagging_fraction=0.7, bagging_freq=1, lambda_l2=10.0,
                  verbose=-1, num_threads=4, seed=7)
    STY_EXTRA = np.stack([rk["vol"], rk["beta"], rk["size"]], axis=2).astype("float32")
    for use_style in (False, True):
        pred = np.full((ev.T, ev.N), np.nan)
        F = np.concatenate([FEAT, STY_EXTRA], axis=2) if use_style else FEAT
        for y in years[1:]:
            tr = (ev.dates.year == y - 1)
            te = (ev.dates.year == y)
            ti = np.flatnonzero(tr)
            if len(ti) < 100: continue
            ti = ti[:-EMBARGO]                                  # embargo 防 fwd20 前视
            Ftr = F[ti].reshape(-1, F.shape[2]); Ytr = ylab[ti].ravel()
            m = np.isfinite(Ytr) & np.isfinite(Ftr).all(1)
            if m.sum() < 5000: continue
            ds = lgb.Dataset(Ftr[m], label=Ytr[m])
            mdl = lgb.train(params, ds, num_boost_round=200)
            ei = np.flatnonzero(te)
            Fte = F[ei].reshape(-1, F.shape[2])
            ok = np.isfinite(Fte).all(1)
            p = np.full(len(Fte), np.nan); p[ok] = mdl.predict(Fte[ok])
            pred[ei] = p.reshape(len(ei), ev.N)
        pred[~ev.elig] = np.nan
        lbl = "L2 LGB域内+风格特征" if use_style else "L1 LGB域内 96头"
        print(f"  {lbl}: 有分数日 {int((np.isfinite(pred).sum(1) > 0).sum())}/{ev.T}")
        add(pred, lbl)
        add(smooth(pred, 63, ev.elig), lbl + "+平滑63d")

    # ── O: 组合构造 (等权 Top-N 之外) ───────────────────────
    print("\n── O 组合构造: 低波动加权 / 行业中性 ──")
    # O1 分数不变, 但 Top-N 内按 1/vol 加权 → 用分数微调近似 (在 Top-N 选择前对分数做波动惩罚)
    for pen in (0.3, 0.6):
        sc_o = csrank(cand_a, ev.elig) - pen * rk["vol"]
        add(smooth(sc_o, 21, ev.elig), f"O1 候选A − {pen:g}×波动惩罚")
    # O2 行业中性: 分数在行业内做截面 demean
    sec = pd.read_parquet(MU.SC / "chain_sector.parquet")
    scol = [c for c in sec.columns if sec[c].dtype == object][0]
    smap = dict(zip(sec.index.astype(str), sec[scol].astype(str))) if sec.index.name else \
           dict(zip(sec.iloc[:, 0].astype(str), sec[scol].astype(str)))
    codes = pd.Series([smap.get(s, "NA") for s in ev.symbols]).astype("category").cat.codes.to_numpy()
    print(f"  行业覆盖 {(codes >= 0).sum()}/{ev.N}, 行业数 {len(set(codes))}")
    def sector_neutral(sc):
        out = np.full_like(sc, np.nan)
        for t in range(ev.T):
            m = ev.elig[t] & np.isfinite(sc[t])
            if m.sum() < 50: continue
            v = sc[t].copy()
            for c in np.unique(codes[m]):
                mm = m & (codes == c)
                if mm.sum() >= 5: out[t, mm] = v[mm] - v[mm].mean()
        return out
    add(sector_neutral(cand_a), "O2 候选A 行业中性")
    add(sector_neutral(style_sc), "O3 风格组合 行业中性")

    tab = card_table(cards)
    tab.to_parquet(OUT / "strategy_cards_v3.parquet")
    json.dump([{k: v for k, v in c.items() if k != "_phases"} for c in cards],
              open(OUT / "strategy_cards_v3.json", "w"), ensure_ascii=False, indent=2, default=float)
    print("\n== 第三批汇总 (按最差相位降序) ==")
    print(tab.sort_values("超额_最差相位%", ascending=False).round(2).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
