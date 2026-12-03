"""第四十轮 (SPEC.4.75): 主导风格池轮动, 与内部实现的差异逐项消融。
维度 (我 → 内部): 一 主导风格 贡献法→单风格解释度; 二 池子 加权合成→各风格并集; 三 单调性 60月平均→单月;
四 因子加权 IR→最大化信息比率; 五 缺值 剔除→记中性; 六 持股数 规模规则→20; 附 窗口 t−2→t−1。
每个配置同时跑「池内选」与「不加池 (域内直接选)」, 主指标 = 池子增量。
用法: STYLE_LIVE=1 PYTHONPATH=.:strategy/panyue/tool/style_index_monitor/exploration .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r40_internal_diff_ablation.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_lib as DL  # noqa: E402
import r17_lib as RL  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r40" / "results"; OUT.mkdir(parents=True, exist_ok=True)
C = DL.C; FA = DL.factors(); sig, T, U, RET, MV = C.sig, C.T, C.U, C.RET, C.MV
TR, T0 = DL.TR, 62; H2 = pd.Timestamp("2021-01-01")
assert sig[TR - 1] == pd.Timestamp("2026-06-30")
PER = sig[T0:TR]

# ── 主导风格: 两种口径 ──
d = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)


def r2(X, y):
    Z = np.column_stack([np.ones(len(y)), X]); b = np.linalg.lstsq(Z, y, rcond=None)[0]; e = y - Z @ b
    return 1 - e.var() / y.var()


DOM = {"贡献": {}, "单风格": {}}
for t in range(T0, TR):
    w = (1 + d.loc[:sig[t]]).groupby(pd.Grouper(freq="W-FRI")).prod().sub(1).tail(156)
    y, X = w["bench"].values, w[STY].values
    b = np.linalg.lstsq(np.column_stack([np.ones(len(y)), X]), y, rcond=None)[0][1:]
    c = b * np.array([np.cov(X[:, i], y)[0, 1] for i in range(len(STY))]) / np.var(y, ddof=1)
    sel, acc = [], 0.0
    for i in np.argsort(-c):
        sel.append(i); acc += c[i]
        if acc >= 0.5:
            break
    wt = np.array([max(c[i], 0) for i in sel]); wt = wt / wt.sum()
    DOM["贡献"][t] = dict(zip([STY[i] for i in sel], wt))
    sg = sorted(range(len(STY)), key=lambda i: -r2(X[:, [i]], y)); ch = []
    for i in sg:
        ch.append(i)
        if r2(X[:, ch], y) >= 0.5:
            break
    DOM["单风格"][t] = {STY[i]: 1 / len(ch) for i in ch}
for k, v in DOM.items():
    print(k, pd.Series(["、".join(CN[s] for s in v[t]) for t in v]).value_counts().head(6).to_dict(), flush=True)

# ── 因子月度秩相关与五分组 (全 A) ──
IC, _, _ = RL.factor_monthly(C, FA, TR)
G = np.full((FA.F, T, 5), np.nan, dtype=np.float32)
for t in range(TR):
    idx = np.flatnonzero(U[t] & ~np.isnan(RET[t]))
    if len(idx) < 500:
        continue
    X = FA.R[:, t, idx].astype(np.float32); y = RET[t, idx]; q = np.clip(np.floor(X * 5), 0, 4)
    for g in range(5):
        m = (q == g); cnt = m.sum(axis=1)
        G[:, t, g] = np.where(cnt >= 20, (m * y[None, :]).sum(axis=1) / np.maximum(cnt, 1), np.nan)
k5 = np.arange(5) - 2.0


def mono_of(gm):
    gc = gm - np.nanmean(gm, axis=-1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        return (gc * k5).sum(axis=-1) / np.sqrt((gc ** 2).sum(axis=-1) * (k5 ** 2).sum())


M1 = mono_of(G)                                        # F × T 单月单调性
print("秩相关与五分组完成", flush=True)


def gate(t, mono, lag, mincnt):
    lo, hi = t - 60 - lag + 1, t - lag + 1
    w = IC[:, lo:hi]; cnt = (~np.isnan(w)).sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        mu, sd = np.nanmean(w, axis=1), np.nanstd(w, axis=1, ddof=1)
        ts = mu / sd * np.sqrt(cnt)
        mo = mono_of(np.nanmean(G[:, lo:hi, :], axis=1)) if mono == "平均" else M1[:, hi - 1]
    ok = (cnt >= mincnt) & (np.abs(np.nan_to_num(ts)) >= 2) & (np.abs(np.nan_to_num(mo)) >= 0.3)
    f = np.flatnonzero(ok)
    return f, (mu / sd)[f], ts[f], lo, hi


def weights(f, ir, ts, lo, hi, kind):
    if kind == "IR":
        return ir
    sg = np.sign(ts); Sc = np.nan_to_num(IC[f, lo:hi] * sg[:, None])
    mu = Sc.mean(axis=1); S = np.cov(Sc); S = 0.5 * S + 0.5 * np.diag(np.diag(S))
    try:
        w = np.linalg.solve(S, mu)
    except np.linalg.LinAlgError:
        w = np.linalg.pinv(S) @ mu
    w = np.maximum(w, 0)
    if (w <= 0).all():
        w = np.abs(ts)
    return w * sg


COMP = {}


def composites(fk):
    """fk = (单调性, 加权, 缺值, 窗口滞后, 最少期数) → T × n 综合分 (只在可投股票上有值)。"""
    if fk in COMP:
        return COMP[fk]
    mono, wk, miss, lag, mincnt = fk
    S = np.full((T, C.n), np.nan, dtype=np.float32); nf = {}
    for t in range(T0, TR):
        f, ir, ts, lo, hi = gate(t, mono, lag, mincnt); nf[t] = len(f)
        if len(f) < 5:
            continue
        w = weights(f, ir, ts, lo, hi, wk); ua = np.flatnonzero(U[t])
        Xf = FA.R[f, t][:, ua].astype(np.float32); ok = ~np.isnan(Xf)
        s = np.where(ok, (Xf - 0.5) * w[:, None], 0.0).sum(axis=0) / max(np.abs(w).sum(), 1e-12)
        if miss == "剔除":
            s[ok.sum(axis=0) < len(f) / 2] = np.nan
        S[t, ua] = s
    COMP[fk] = (S, nf); print("  综合分", fk, f"因子数均值 {np.mean(list(nf.values())):.0f}", flush=True)
    return COMP[fk]


def n_rule(size, kind):
    return 20 if kind == "20" else (30 if size < 500 else (50 if size < 1000 else 100))


def top(idx, score, n):
    ok = ~np.isnan(score)
    return idx[ok][np.argsort(-score[ok], kind="stable")[:n]]


def pool_of(t, dom_idx, dk, pk):
    styles = DOM[dk][t]
    if pk == "加权":
        sc = sum(wt * np.nan_to_num(C.S5[s].values[t, dom_idx]) for s, wt in styles.items())
        return dom_idx[np.argsort(-sc, kind="stable")[:int(len(dom_idx) * 0.40)]]
    keep = np.zeros(len(dom_idx), dtype=bool)
    for s in styles:
        v = C.S5[s].values[t, dom_idx]; ok = np.isfinite(v)
        if ok.sum() < 10:
            continue
        keep |= ok & (v >= np.nanquantile(v[ok], 0.60))
    return dom_idx[keep] if keep.any() else dom_idx


def run(Wk):
    Wk = Wk.copy(); Wk[TR:] = 0
    return C.run(Wk, T0).iloc[:TR - T0]["net"]


def backtest(cfg, dom):
    """cfg: dict(主导, 池, 单调, 加权, 缺值, 持股, 滞后, 最少期数) → (池内净收益, 不加池净收益)。"""
    S, _ = composites((cfg["单调"], cfg["加权"], cfg["缺值"], cfg["滞后"], cfg["最少期数"]))
    mask = DL.DOMAINS[dom]; Wp = np.zeros((T, C.n), np.float32); Wb = np.zeros((T, C.n), np.float32)
    for t in range(T0, TR):
        di = np.flatnonzero(mask[t])
        if len(di) < 20 or np.isnan(S[t, di]).all():
            continue
        pl = pool_of(t, di, cfg["主导"], cfg["池"])
        pa = top(pl, S[t, pl], n_rule(len(pl), cfg["持股"])); pb = top(di, S[t, di], n_rule(len(di), cfg["持股"]))
        if len(pa) >= 5:
            Wp[t, pa] = 1 / len(pa)
        if len(pb) >= 5:
            Wb[t, pb] = 1 / len(pb)
    return run(Wp), run(Wb)


def bench_of(dom):
    if dom == "全市场·中证全指":
        return C.bench.iloc[T0:TR]
    mask = DL.DOMAINS[dom]; W = np.zeros((T, C.n), np.float32)
    for t in range(T0, TR):
        di = np.flatnonzero(mask[t])
        if len(di) >= 20:
            W[t, di] = MV[t, di] / np.nansum(MV[t, di])
    W = np.nan_to_num(W); W[TR:] = 0
    return C.run(W, T0).iloc[:TR - T0]["gross"]


def stats(r, b):
    r = r.dropna()
    if len(r) < 24:
        return {"月数": len(r)}
    x = np.log1p(r) - np.log1p(b.reindex(r.index)); nav = (1 + r).cumprod(); ann = float(nav.iloc[-1] ** (12 / len(r)) - 1)
    rel = np.exp(x.cumsum())
    return {"月数": len(r), "年化%": ann * 100, "绝对夏普": ann / (r.std() * np.sqrt(12)), "年化超额%": float(x.mean() * 1200), "信息比率": float(x.mean() / x.std() * np.sqrt(12)),
            "超额最大回撤%": float((rel / rel.cummax() - 1).min() * 100)}


MINE = {"主导": "贡献", "池": "加权", "单调": "平均", "加权": "IR", "缺值": "剔除", "持股": "规则", "滞后": 2, "最少期数": 48}
SW = {"一": ("主导", "单风格"), "二": ("池", "并集"), "三": ("单调", "单月"), "四": ("加权", "最大IR"), "五": ("缺值", "中性"), "六": ("持股", "20")}
DIMNAME = {"一": "主导风格→单风格解释度", "二": "池子→各风格并集", "三": "单调性→单月", "四": "因子加权→最大化信息比率", "五": "缺值→记中性", "六": "持股数→20"}
CFGS = {"我的口径": MINE}
for k, (a, v) in SW.items():
    CFGS[f"单项·{k} {DIMNAME[k]}"] = MINE | {a: v}
cum = dict(MINE)
for k in ("一", "三", "四", "五", "六", "二"):
    a, v = SW[k]; cum = cum | {a: v}; CFGS[f"累计·+{k}"] = dict(cum)
INTERNAL = cum | {"滞后": 1, "最少期数": 0}
CFGS["内部原样 (窗口 t−1)"] = INTERNAL


def main():
    global TAB1, TAB2
    # ── 第一步: 全市场 ──
    B0 = bench_of("全市场·中证全指"); ROWS, NETS = [], {}
    for nm, cfg in CFGS.items():
        a, b = backtest(cfg, "全市场"); NETS[nm] = (a, b)
        dv, dt = PL.diff_t(a, b)
        h = {lab: PL.diff_t(a[msk], b[msk])[0] for lab, msk in (("前段", a.index < H2), ("后段", a.index >= H2))}
        sa, sb = stats(a, B0), stats(b, B0)
        ROWS.append({"配置": nm, "池子增量%": dv, "池子增量t": dt, "前段增量%": h["前段"], "后段增量%": h["后段"],
                     "池内超额%": sa["年化超额%"], "池内信息比率": sa["信息比率"], "池内绝对夏普": sa["绝对夏普"], "不加池超额%": sb["年化超额%"], "不加池信息比率": sb["信息比率"], "不加池绝对夏普": sb["绝对夏普"]})
        print(f"{nm:28s} 池子增量 {dv:+6.2f} (t {dt:+.2f})  池内 {sa['年化超额%']:+6.2f}/{sa['信息比率']:.2f}  不加池 {sb['年化超额%']:+6.2f}/{sb['信息比率']:.2f}", flush=True)
    TAB1 = pd.DataFrame(ROWS).set_index("配置"); TAB1.round(3).to_csv(OUT / "step1_all_market.csv", encoding="utf-8")
    base = TAB1.loc["我的口径", "池子增量%"]
    MAIN = [k for k in SW if abs(TAB1.loc[f"单项·{k} {DIMNAME[k]}", "池子增量%"] - base) >= 5]
    REPL = bool(TAB1.loc["内部原样 (窗口 t−1)", "池子增量%"] > 0)
    print("主要原因:", [DIMNAME[k] for k in MAIN], "| 复刻成功:", REPL, flush=True)

    # ── 第二步: 18 个域 ──
    STEP2 = {"我的口径": MINE, "内部口径·窗口 t−2": INTERNAL | {"滞后": 2}, "内部原样 (窗口 t−1)": INTERNAL}
    INT = pd.read_csv(PL.ROUNDS / "r40" / "inputs" / "internal_rot6_all19_summary.csv")
    INT["ex"] = pd.to_numeric(INT["ex_pp"], errors="coerce")
    INTD = INT.pivot(index="domain", columns="ver", values="ex"); INTD["内部池子增量"] = INTD["风格池增强"] - INTD["无风格筛选"]
    R2, NET2 = [], {}
    for dom in DL.DOMAINS:
        bd = bench_of(dom)
        for nm, cfg in STEP2.items():
            a, b = backtest(cfg, dom); NET2[(dom, nm)] = (a, b)
            ok = a.notna() & b.notna()
            dv, dt = PL.diff_t(a[ok], b[ok]) if ok.sum() >= 24 else (np.nan, np.nan)
            sa, sb = stats(a, bd), stats(b, bd)
            R2.append({"域": dom, "配置": nm, "月数": int(ok.sum()), "池子增量%": dv, "池子增量t": dt, "池内超额%": sa.get("年化超额%"), "池内信息比率": sa.get("信息比率"), "池内绝对夏普": sa.get("绝对夏普"),
                       "不加池超额%": sb.get("年化超额%"), "不加池绝对夏普": sb.get("绝对夏普"), "内部池子增量(对数)": INTD["内部池子增量"].get(dom, np.nan)})
        print("域", dom, flush=True)
    TAB2 = pd.DataFrame(R2); TAB2.round(3).to_csv(OUT / "step2_domains.csv", index=False, encoding="utf-8")
    agree = {}
    for nm in STEP2:
        s = TAB2[TAB2["配置"] == nm].dropna(subset=["池子增量%", "内部池子增量(对数)"])
        agree[nm] = {"同号域数": int((np.sign(s["池子增量%"]) == np.sign(s["内部池子增量(对数)"])).sum()), "可比域数": len(s), "池子增量为正的域数": int((s["池子增量%"] > 0).sum()),
                     "与内部增量的秩相关": float(s["池子增量%"].rank().corr(s["内部池子增量(对数)"].rank()))}
    SUMM = {"第一步": TAB1.round(3).reset_index().to_dict("records"), "主要原因": [DIMNAME[k] for k in MAIN], "复刻成功": REPL, "第二步方向一致": agree}
    (OUT / "r40_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 20)
    print(TAB1.round(2).to_string()); print(json.dumps(agree, ensure_ascii=False, indent=1))
    print(TAB2.pivot(index="域", columns="配置", values="池子增量%").round(2).join(INTD["内部池子增量"].round(2)).to_string())
    pd.to_pickle({"NETS": NETS, "NET2": NET2, "B0": B0, "TAB1": TAB1, "TAB2": TAB2, "INTD": INTD, "MAIN": MAIN, "DIMNAME": DIMNAME}, OUT / "r40_nets.pkl")
    print("DONE")


if __name__ == "__main__":
    main()
