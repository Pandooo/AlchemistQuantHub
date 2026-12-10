"""龙虎榜营业部优选跟随 (SPEC 全文; 研报: 开源证券 CCASS 港股经纪商策略的方法迁移)。

流程:
    1. 营业部「持仓」: 近 W 个交易日估计净买入金额 (强度_买 − 强度_卖) × 成交额, 取正、限沪深300 当期成分、归一化 (SPEC §4.1)
    2. 每个营业部一个组合, 按月末持仓次日收盘建仓, lightbacktest 得日净值 (SPEC §4.2)
    3. 每个月末: 回看 L 自然日的超额夏普 / 月度胜率 → 版本 A (前 10 家等权、前 20 只) / 版本 B (相似度惩罚优化、前 30 只、单股 15%) (SPEC §4.3 / §4.4)
    4. 对照: 不选营业部 (全部有资格营业部等权) / 沪深300 等权
    5. 全部策略组合用同一份行情一次回测, 输出净值与指标

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 strategy/panyue/active/lhb_branch_follow/exploration/branch_strategy.py
产出: strategy/panyue/active/lhb_branch_follow/rounds/r1/{nav.parquet, branch_nav_W*.parquet, picks.parquet, metrics.csv, yearly.csv}
"""
from __future__ import annotations

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")
SRC = ROOT / ".data/factor/result/research/panyue/lhb_l2_fingerprint/branch"
RD = ROOT / "strategy/panyue/active/lhb_branch_follow/rounds/r1"
WS = (1, 20, 60)
LS = (360, 180)
MIN_COVER = 0.8
A_N, A_M = 10, 20
B_LAMBDA, B_CAP, B_M, B_STOCK_CAP = 0.2, 1 / 30, 30, 0.15
BENCH_COL = "000300.XSHG"


def wide(ad, name: str, lo: str, hi: str) -> pd.DataFrame:
    m = ad.get_matrix(name, start=lo, end=hi).copy()
    m.index = pd.to_datetime(m.index.get_level_values(-1) if m.index.nlevels > 1 else m.index)
    return m[~m.index.duplicated(keep="last")]


def normalize(v: np.ndarray) -> np.ndarray:
    s = v.sum()
    return v / s if s > 0 else v


def cap_weights(w: pd.Series, cap: float) -> pd.Series:
    """单股上限: 迭代截断超限部分并按比例分给其余股票。"""
    w = w / w.sum()
    for _ in range(50):
        over = w > cap + 1e-12
        if not over.any():
            break
        excess = (w[over] - cap).sum()
        w[over] = cap
        rest = ~over & (w > 0)
        if not rest.any():
            break
        w[rest] += excess * w[rest] / w[rest].sum()
    return w


def solve_b(r: np.ndarray, S: np.ndarray, cap: float) -> np.ndarray:
    import cvxpy as cp
    n = len(r)
    cap = max(cap, 1.0 / n)
    w = cp.Variable(n)
    Sp = 0.5 * (S + S.T) + 1e-9 * np.eye(n)
    prob = cp.Problem(cp.Maximize(r @ w - B_LAMBDA * cp.quad_form(w, cp.psd_wrap(Sp))), [w >= 0, w <= cap, cp.sum(w) == 1])
    prob.solve(solver=cp.CLARABEL)
    x = np.clip(np.asarray(w.value).ravel(), 0, None)
    return x / x.sum()


def main() -> None:
    from quant_core.lightbacktest.engine import LightBacktestConfig, PortfolioSchedule, run_lightbacktest
    from quant_core.lightbacktest.panels import load_market_panels
    from quant_core.matrix import MatrixAdapter
    t0 = time.time()
    RD.mkdir(parents=True, exist_ok=True)
    ad = MatrixAdapter()
    br = pd.read_parquet(SRC / "branches.parquet").set_index("编号")
    days = pd.to_datetime(pd.read_parquet(SRC / f"strength_{br.index[0]}_buy.parquet", columns=["000001.XSHE"]).index)
    lo, hi = str(days[0].date()), str(days[-1].date())
    mem = wide(ad, "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member", lo, hi).reindex(days).fillna(0)
    cols = mem.columns[(mem > 0).any(axis=0)]
    mem = mem[cols].to_numpy() > 0
    to = wide(ad, "ricequant_cn_eq_stock_quote_1d_total_turnover", lo, hi).reindex(index=days, columns=cols).to_numpy(dtype=float)
    to = np.nan_to_num(to)
    idx = wide(ad, "ricequant_cn_eq_index_quote_1d_close", lo, hi)[BENCH_COL].reindex(days).astype(float)
    yrs = ("2023", "2024", "2025", "2026")
    ids = [i for i in br.index if any(br.loc[i, f"{y}_buy"] and br.loc[i, f"{y}_sell"] for y in yrs)]
    K, D, C = len(ids), len(days), len(cols)
    NB = np.zeros((K, D, C), np.float32)
    for k, i in enumerate(ids):
        b = pd.read_parquet(SRC / f"strength_{i}_buy.parquet").reindex(index=days, columns=cols).to_numpy(dtype=float)
        s = pd.read_parquet(SRC / f"strength_{i}_sell.parquet").reindex(index=days, columns=cols).to_numpy(dtype=float)
        NB[k] = np.nan_to_num((b - s) * to).astype(np.float32)
    elig_year = {y: np.array([bool(br.loc[i, f"{y}_buy"] and br.loc[i, f"{y}_sell"]) for i in ids]) for y in yrs}
    print(f"营业部 {K} 家 (当年两侧都有模型的才参与), 股票 {C} 只 (进过沪深300), 交易日 {D}; {time.time() - t0:.0f}s", flush=True)

    # 月末与次日
    me = pd.Series(np.arange(D), index=days).groupby(days.to_period("M")).last().to_numpy()
    me = me[me < D - 1]
    entry = {int(t): days[t + 1] for t in me}

    # 1 营业部持仓
    hold = {}
    cs = np.cumsum(NB, axis=1, dtype=np.float64)
    for W in WS:
        H = {}
        for t in me:
            if t + 1 < W:
                continue
            x = cs[:, t] - (cs[:, t - W] if t - W >= 0 else 0.0)
            x = np.where(mem[t][None, :] & (x > 0), x, 0.0)
            ok = elig_year[str(days[t].year)] & (x.sum(axis=1) > 0)
            H[int(t)] = {k: normalize(x[k]) for k in np.flatnonzero(ok)}
        hold[W] = H
    del cs
    print(f"持仓构造完成, {time.time() - t0:.0f}s", flush=True)

    panels = load_market_panels(symbols=list(cols), start=lo, end=hi)
    cfg = LightBacktestConfig()

    def events_of(weights_by_t: dict) -> list:
        ev = []
        for t in sorted(weights_by_t):
            w = weights_by_t[t]
            ev.append((entry[t], {cols[j]: float(w[j]) for j in np.flatnonzero(w > 0)} if w is not None else {}))
        return ev

    # 2 营业部组合
    bnav, invested = {}, {}
    for W in WS:
        H = hold[W]
        scheds = []
        inv = np.zeros((K, D), bool)
        for k in range(K):
            wt = {t: H[t].get(k) for t in H}
            scheds.append(PortfolioSchedule(label=ids[k], events=events_of(wt)))
            ts = sorted(H)
            for a, t in enumerate(ts):
                if k in H[t]:
                    end_ = ts[a + 1] + 1 if a + 1 < len(ts) else D - 1
                    inv[k, t + 1:end_ + 1] = True
        res = run_lightbacktest(panels, scheds, cfg)
        nav = res.nav.reindex(days)
        nav.to_parquet(RD / f"branch_nav_W{W}.parquet")
        bnav[W], invested[W] = nav, inv
        print(f"W={W}: {K} 个营业部组合回测完成, {time.time() - t0:.0f}s", flush=True)

    idx_ret = idx.pct_change().to_numpy()

    # 3 每个月末选营业部
    strat, picks = {}, []
    for W in WS:
        H, nav, inv = hold[W], bnav[W], invested[W]
        ret = nav.pct_change().to_numpy().T                                      # [K, D]
        exc = np.where(inv, ret - idx_ret[None, :], np.nan)
        for L in LS:
            A, B, CA, CB = {}, {}, {}, {}
            for t in sorted(H):
                cand = sorted(H[t])
                if not cand:
                    continue
                win = (days > days[t] - pd.Timedelta(days=L)) & (days <= days[t])
                if days[t] - pd.Timedelta(days=L) < days[0]:
                    continue
                need = MIN_COVER * win.sum()
                rows = []
                for k in cand:
                    e = exc[k, win]
                    if np.isfinite(e).sum() < need:
                        continue
                    e = e[np.isfinite(e)]
                    sh = e.mean() / e.std(ddof=1) * np.sqrt(244) if e.std(ddof=1) > 0 else np.nan
                    m = pd.Series(e, index=days[win][np.isfinite(exc[k, win])]).groupby(lambda d: d.to_period("M")).apply(lambda x: np.prod(1 + x) - 1)
                    rows.append((k, sh, float((m > 0).mean())))
                q = pd.DataFrame(rows, columns=["k", "sh", "win"]).dropna()
                if len(q) < A_N:
                    continue
                P = np.stack([H[t][k] for k in q["k"]])
                # 对照: 全部有资格营业部等权
                allw = P.mean(axis=0)
                for M, dst in ((A_M, CA), (B_M, CB)):
                    keep = np.argsort(-allw)[:M]
                    w = np.zeros(C); w[keep] = allw[keep]; dst[t] = normalize(w)
                # 版本 A
                z = (q["sh"] - q["sh"].mean()) / q["sh"].std(ddof=0) + (q["win"] - q["win"].mean()) / (q["win"].std(ddof=0) or 1)
                top = q.assign(z=z.to_numpy()).sort_values("z", ascending=False).head(A_N)
                agg = np.stack([H[t][k] for k in top["k"]]).mean(axis=0)
                keep = np.argsort(-agg)[:A_M]
                w = np.zeros(C); w[keep] = agg[keep]; A[t] = normalize(w)
                # 版本 B
                nrm = P / np.linalg.norm(P, axis=1, keepdims=True)
                wb = solve_b(q["sh"].to_numpy(), nrm @ nrm.T, B_CAP)
                agg = wb @ P
                keep = np.argsort(-agg)[:B_M]
                s = pd.Series(agg[keep], index=keep)
                s = cap_weights(s[s > 0], B_STOCK_CAP)
                w = np.zeros(C); w[s.index] = s.to_numpy(); B[t] = w
                for ver, sel in (("A", list(top["k"])), ("B", [q["k"].iloc[j] for j in np.flatnonzero(wb > 1e-4)])):
                    picks.append({"W": W, "L": L, "版本": ver, "月末": str(days[t].date()), "有资格营业部": len(q), "入选": len(sel),
                                  "入选营业部": ";".join(br.loc[ids[k], "营业部"] for k in sel),
                                  "入选权重": ";".join(f"{x:.3f}" for x in (wb[wb > 1e-4] if ver == "B" else np.full(len(sel), 1 / len(sel))))})
            strat[f"A_W{W}_L{L}"], strat[f"B_W{W}_L{L}"] = A, B
            strat[f"CA_W{W}_L{L}"], strat[f"CB_W{W}_L{L}"] = CA, CB
            print(f"W={W} L={L}: 选营业部 {len(A)} 个月, {time.time() - t0:.0f}s", flush=True)
    pd.DataFrame(picks).to_parquet(RD / "picks.parquet", index=False)
    # 沪深300 等权
    strat["HS300_EW"] = {int(t): normalize(mem[t].astype(float)) for t in me}

    tw = [{"组合": k, "t": int(t), "j": int(j), "w": float(w[j])} for k, v in strat.items() for t, w in v.items() if w is not None for j in np.flatnonzero(w > 0)]
    pd.DataFrame(tw).to_parquet(RD / "target_weights.parquet", index=False)
    scheds = [PortfolioSchedule(label=k, events=events_of(v)) for k, v in strat.items() if v]
    res = run_lightbacktest(panels, scheds, cfg)
    nav = res.nav.reindex(days)
    nav["HS300_INDEX"] = idx / idx.iloc[0]
    nav.to_parquet(RD / "nav.parquet")
    res.turnover.reindex(days).to_parquet(RD / "turnover.parquet")
    start = {k: entry[min(v)] for k, v in strat.items() if v}
    json.dump({k: str(v.date()) for k, v in start.items()}, open(RD / "start.json", "w"))
    metrics(nav, res.turnover.reindex(days), start)
    print(f"完成 {time.time() - t0:.0f}s", flush=True)


def stats(r: pd.Series, b: pd.Series) -> dict:
    e = (r - b).dropna()
    rel = (1 + r).cumprod() / (1 + b).cumprod()
    n = len(e)
    m = e.groupby(e.index.to_period("M")).apply(lambda x: np.prod(1 + x) - 1)
    return {"年化收益": float((1 + r).prod() ** (244 / n) - 1), "基准年化": float((1 + b).prod() ** (244 / n) - 1),
            "年化超额": float(rel.iloc[-1] ** (244 / n) - 1), "超额波动": float(e.std() * np.sqrt(244)),
            "超额夏普": float(e.mean() / e.std() * np.sqrt(244)) if e.std() > 0 else np.nan,
            "超额最大回撤": float((rel / rel.cummax() - 1).min()), "月度胜率": float((m > 0).mean()), "月数": int(len(m))}


def metrics(nav: pd.DataFrame, tov: pd.DataFrame, start: dict) -> None:
    ret = nav.pct_change()
    b = ret["HS300_INDEX"]
    rows, yrows = [], []
    common = max(pd.Timestamp(v) for k, v in start.items() if "_L360" in k)
    for k, s0 in start.items():
        for win, lo in (("各自起点", pd.Timestamp(s0)), ("共同区间", common)):
            r = ret[k][ret.index > lo]
            bb = b[b.index > lo]
            row = {"组合": k, "区间": win, "起点": str(lo.date()), **stats(r, bb), "年化双边换手": float(tov[k][tov.index >= lo].sum() * 244 / max(len(r), 1))}
            ew = ret["HS300_EW"][ret.index > lo]
            rel_ew = (1 + r).cumprod() / (1 + ew).cumprod()
            row["相对沪深300等权年化"] = float(rel_ew.iloc[-1] ** (244 / len(r)) - 1)
            rows.append(row)
        r = ret[k][ret.index > pd.Timestamp(s0)]
        for y, g in r.groupby(r.index.year):
            yrows.append({"组合": k, "年": y, **stats(g, b.reindex(g.index))})
    pd.DataFrame(rows).to_csv(RD / "metrics.csv", index=False)
    pd.DataFrame(yrows).to_csv(RD / "yearly.csv", index=False)


if __name__ == "__main__":
    main()
