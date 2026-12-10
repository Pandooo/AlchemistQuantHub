"""r2 (SPEC §4.7): 营业部强度改用按月滚动的模型 (上游 lhb_l2_fingerprint §4.29), 只跑 持仓窗口 20 日 · 回看 360 日 · 版本 A。

与 r1 (branch_strategy.py) 的差别只在强度来源与营业部资格:
- 强度: research 结果域 branch_monthly/strength_<侧>.npz (每月末训练、只用于下个月)
- 月末 t 有资格的营业部: t 所在月份的强度来自上一个月末训练的模型, 该模型里买卖两侧都有的营业部
对照: 不选营业部 (同一批营业部等权) / 沪深300 等权; 另把 r1 的同配置 (按年模型) 读进来比较。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 strategy/panyue/active/lhb_branch_follow/exploration/branch_strategy_r2.py
产出: rounds/r2/{nav.parquet, picks.parquet, target_weights.parquet, metrics.csv, yearly.csv, start.json}

r3 变种 (SPEC §4.8): 命令行 `<持仓窗口> <上游变种后缀> <产出子目录>`, 例如
    ... branch_strategy_r2.py 60 "" W60          # 持仓窗口 60 日, 上游同 r2
    ... branch_strategy_r2.py 20 _n50 n50       # 上游营业部门槛 50 次
    ... branch_strategy_r2.py 20 _all all       # 上游全历史训练窗口
产出落 rounds/r3/<产出子目录>/

r4 新基准 (SPEC §4.9): 第 4 个参数为轮次目录, 例如
    ... branch_strategy_r2.py 120 _all base r4          # 全历史训练 · 持仓 120 日
同时把「入选营业部持仓等权累加」写成因子值 (LHBBF_A_W<窗口>; 对照: 全部够格营业部累加 LHBBF_CA_W<窗口>)
→ rounds/<轮次>/factors/<代码>/score.parquet, 供 factor 线的 sweep_bt.py 分组回测。
"""
from __future__ import annotations

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import branch_strategy as BS  # noqa: E402

ROOT = BS.ROOT
SRC0 = ROOT / ".data/factor/result/research/panyue/lhb_l2_fingerprint"
L = 360
warnings.filterwarnings("ignore")


def main(W: int = 20, src_tag: str = "", out: str = "", rnd: str = "r3") -> None:
    SRC = SRC0 / f"branch_monthly{src_tag}"
    RD = ROOT / "strategy/panyue/active/lhb_branch_follow/rounds" / (f"{rnd}/{out}" if out else "r2")
    tag = "月度模型" + (f"_{out}" if out else "")
    from quant_core.lightbacktest.engine import LightBacktestConfig, PortfolioSchedule, run_lightbacktest
    from quant_core.lightbacktest.panels import load_market_panels
    from quant_core.matrix import MatrixAdapter
    t0 = time.time()
    RD.mkdir(parents=True, exist_ok=True)
    ad = MatrixAdapter()
    zb, zs = np.load(SRC / "strength_buy.npz", allow_pickle=True), np.load(SRC / "strength_sell.npz", allow_pickle=True)
    days = pd.to_datetime(zb["days"])
    cols = pd.Index(zb["cols"])
    assert (zs["days"] == zb["days"]).all() and (zs["cols"] == zb["cols"]).all()
    ids = sorted(set(zb["branches"]) & set(zs["branches"]))
    bi, si = {b: k for k, b in enumerate(zb["branches"])}, {b: k for k, b in enumerate(zs["branches"])}
    lo, hi = str(days[0].date()), str(days[-1].date())
    mem = BS.wide(ad, "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member", lo, hi).reindex(index=days, columns=cols).fillna(0).to_numpy() > 0
    to = np.nan_to_num(BS.wide(ad, "ricequant_cn_eq_stock_quote_1d_total_turnover", lo, hi).reindex(index=days, columns=cols).to_numpy(dtype=float))
    idx = BS.wide(ad, "ricequant_cn_eq_index_quote_1d_close", lo, hi)[BS.BENCH_COL].reindex(days).astype(float)
    K, D, C = len(ids), len(days), len(cols)
    NB = np.zeros((K, D, C), np.float32)
    for k, b in enumerate(ids):
        NB[k] = np.nan_to_num((zb["strength"][bi[b]].astype(float) - zs["strength"][si[b]].astype(float)) * to).astype(np.float32)
    # 资格: 月末 t 所在月份的模型 (上一个月末训练) 里买卖两侧都有
    mdl = pd.read_parquet(SRC / "models.parquet")
    mdl["应用月"] = (pd.to_datetime(mdl["月末"]) + pd.offsets.MonthBegin(1)).dt.to_period("M")
    both = mdl.groupby(["应用月", "营业部"])["侧"].nunique()
    elig_month = {per: set(g.index.get_level_values("营业部")[g.to_numpy() == 2]) for per, g in both.groupby(level=0)}
    print(f"营业部 {K} 家出现过两侧模型, 股票 {C} 只, 交易日 {D}; {time.time() - t0:.0f}s", flush=True)

    me = pd.Series(np.arange(D), index=days).groupby(days.to_period("M")).last().to_numpy()
    me = me[me < D - 1]
    entry = {int(t): days[t + 1] for t in me}
    cs = np.cumsum(NB, axis=1, dtype=np.float64)
    H, n_elig = {}, {}
    for t in me:
        if t + 1 < W:
            continue
        x = cs[:, t] - (cs[:, t - W] if t - W >= 0 else 0.0)
        x = np.where(mem[t][None, :] & (x > 0), x, 0.0)
        el = elig_month.get(days[t].to_period("M"), set())
        ok = np.array([b in el for b in ids]) & (x.sum(axis=1) > 0)
        H[int(t)] = {k: BS.normalize(x[k]) for k in np.flatnonzero(ok)}
        n_elig[int(t)] = int(ok.sum())
    del cs
    panels = load_market_panels(symbols=list(cols), start=lo, end=hi)
    cfg = LightBacktestConfig()

    def events_of(weights_by_t: dict) -> list:
        return [(entry[t], {cols[j]: float(w[j]) for j in np.flatnonzero(w > 0)} if w is not None else {}) for t, w in sorted(weights_by_t.items())]

    scheds, inv = [], np.zeros((K, D), bool)
    ts = sorted(H)
    for k in range(K):
        scheds.append(PortfolioSchedule(label=ids[k], events=events_of({t: H[t].get(k) for t in H})))
        for a, t in enumerate(ts):
            if k in H[t]:
                end_ = ts[a + 1] + 1 if a + 1 < len(ts) else D - 1
                inv[k, t + 1:end_ + 1] = True
    nav = run_lightbacktest(panels, scheds, cfg).nav.reindex(days)
    nav.to_parquet(RD / f"branch_nav_W{W}.parquet")
    exc = np.where(inv, nav.pct_change().to_numpy().T - idx.pct_change().to_numpy()[None, :], np.nan)
    print(f"营业部组合回测完成, {time.time() - t0:.0f}s", flush=True)

    A, CA, picks, FA, FC = {}, {}, [], {}, {}
    for t in ts:
        cand = sorted(H[t])
        if days[t] - pd.Timedelta(days=L) < days[0] or not cand:
            continue
        win = (days > days[t] - pd.Timedelta(days=L)) & (days <= days[t])
        rows = []
        for k in cand:
            e = exc[k, win]
            if np.isfinite(e).sum() < BS.MIN_COVER * win.sum():
                continue
            dd = days[win][np.isfinite(e)]
            e = e[np.isfinite(e)]
            sh = e.mean() / e.std(ddof=1) * np.sqrt(244) if e.std(ddof=1) > 0 else np.nan
            m = pd.Series(e, index=dd).groupby(dd.to_period("M")).apply(lambda x: np.prod(1 + x) - 1)
            rows.append((k, sh, float((m > 0).mean())))
        q = pd.DataFrame(rows, columns=["k", "sh", "win"]).dropna()
        if len(q) < BS.A_N:
            picks.append({"月末": str(days[t].date()), "有持仓的营业部": n_elig[t], "回看期够长的": len(q), "入选": 0, "入选营业部": ""})
            continue
        P = np.stack([H[t][k] for k in q["k"]])
        allw = P.mean(axis=0)
        FC[t] = P.sum(axis=0)
        keep = np.argsort(-allw)[:BS.A_M]
        w = np.zeros(C); w[keep] = allw[keep]; CA[t] = BS.normalize(w)
        z = (q["sh"] - q["sh"].mean()) / q["sh"].std(ddof=0) + (q["win"] - q["win"].mean()) / (q["win"].std(ddof=0) or 1)
        top = q.assign(z=z.to_numpy()).sort_values("z", ascending=False).head(BS.A_N)
        agg = np.stack([H[t][k] for k in top["k"]]).mean(axis=0)
        FA[t] = agg * len(top)
        keep = np.argsort(-agg)[:BS.A_M]
        w = np.zeros(C); w[keep] = agg[keep]; A[t] = BS.normalize(w)
        picks.append({"月末": str(days[t].date()), "有持仓的营业部": n_elig[t], "回看期够长的": len(q), "入选": len(top), "入选营业部": ";".join(ids[k] for k in top["k"])})
    pd.DataFrame(picks).to_parquet(RD / "picks.parquet", index=False)
    # 因子值: 月末 t 计算, 持有到下一个月末 (之间的交易日沿用); 非沪深300 成分 → 空, 成分但无营业部持有 → 0
    for code, F in ((f"LHBBF_A_W{W}", FA), (f"LHBBF_CA_W{W}", FC)):
        sc = pd.DataFrame(np.nan, index=days, columns=cols, dtype=np.float32)
        for t, v in F.items():
            sc.iloc[t] = np.where(mem[t], v, np.nan)
        sc = sc.ffill(limit=25).where(mem)
        sc.index.name = "date"
        fd = RD / "factors" / code
        fd.mkdir(parents=True, exist_ok=True)
        sc.loc[days[min(F)]:].to_parquet(fd / "score.parquet")
        nz = np.mean([float((v[mem[t]] > 0).mean()) for t, v in F.items()])
        print(f"因子 {code}: {len(F)} 个月末, 沪深300 成分中有正值的平均占比 {nz:.1%}", flush=True)
    strat = {f"A_W{W}_L360_{tag}": A, f"CA_W{W}_L360_{tag}": CA, "HS300_EW": {int(t): BS.normalize(mem[t].astype(float)) for t in me}}
    tw = [{"组合": k, "t": int(t), "j": int(j), "w": float(w[j])} for k, v in strat.items() for t, w in v.items() for j in np.flatnonzero(w > 0)]
    pd.DataFrame(tw).to_parquet(RD / "target_weights.parquet", index=False)
    res = run_lightbacktest(panels, [PortfolioSchedule(label=k, events=events_of(v)) for k, v in strat.items() if v], cfg)
    navs = res.nav.reindex(days)
    navs["HS300_INDEX"] = idx / idx.iloc[0]
    r1 = pd.read_parquet(BS.RD / "nav.parquet")
    for k in ("A_W20_L360", "CA_W20_L360"):
        navs[f"{k}_按年模型"] = r1[k].reindex(days)
    navs.to_parquet(RD / "nav.parquet")
    start = {k: str(entry[min(v)].date()) for k, v in strat.items() if v}
    r1s = json.load(open(BS.RD / "start.json"))
    start.update({f"{k}_按年模型": r1s[k] for k in ("A_W20_L360", "CA_W20_L360")})
    json.dump(start, open(RD / "start.json", "w"), ensure_ascii=False)
    tov = res.turnover.reindex(days)
    for k in ("A_W20_L360", "CA_W20_L360"):
        tov[f"{k}_按年模型"] = pd.read_parquet(BS.RD / "turnover.parquet")[k].reindex(days)
    BS.RD, keep_rd = RD, BS.RD
    try:
        BS.metrics(navs, tov, start)
    finally:
        BS.RD = keep_rd
    print(f"完成 {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    a_ = sys.argv[1:] + ["", "", "", ""]
    main(int(a_[0]) if a_[0] else 20, a_[1], a_[2], a_[3] or "r3")
