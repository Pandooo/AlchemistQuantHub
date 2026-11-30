"""第四十七轮 (SPEC.4.90): 截面法主导风格能否预测下一期。
截面法: 每日个股收益对风格得分回归 (联合 / 单独), 日风格收益按周加总, 月末取最近 N 周的 Newey–West t 排名。
检验: ① 过去 t 与下一持有期风格指数超额 (及截面风格收益) 的秩相关; ② 持有第 1 / 前 2 / 倾斜 的轮动对六风格等权、同平均持仓静态组合、随机主导风格。
防前视: 检验月末之后的日价格换成随机游走重算, 该月末及之前的排名必须逐位相同。输出 live/rounds/r47/results/。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r47_xs_dominant_predict.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1] / "style_index_monitor" / "exploration"))
import eval_lib as EV  # noqa: E402
import nation_lib as N  # noqa: E402
import style_lib as L  # noqa: E402

assert L.LIVE, "须 STYLE_LIVE=1"
OUT = HERE.parent / "live" / "rounds" / "r47" / "results"; OUT.mkdir(parents=True, exist_ok=True)
R46 = HERE.parent / "live" / "rounds" / "r46" / "results"
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]; CN = dict(zip(STY, ["低波红利", "小微", "价值", "成长", "国家", "大市值"]))
WINS, MAIN = (156, 104, 52), 156
COST = 0.0015 * 2                                                       # 整体换出一次 = 卖 + 买
START = pd.Timestamp("2013-01-01")

P = L.build_cache(); sig, cols = P["sig"], P["cols"]
S, _ = N.five_style(P)
S["big"] = pd.read_parquet(N.R13 / "style_score_big.parquet").reindex(index=sig, columns=cols)
E = L.Engine(P); NK = len(E.e)
Z = np.stack([np.column_stack([S[s].values[k] for s in STY]) for k in range(NK)])       # k × 股票 × 风格
CUR = pd.read_csv(N.R13 / "style_index_ret_daily.csv", index_col=0, parse_dates=True).reindex(E.out_days)
for s in STY:
    assert float((E.index(E.picks(S[s])) - CUR[s]).abs().max()) < 1e-12              # 现行指数逐位复现
DAYS = E.days
SIGK = pd.DatetimeIndex(sig[:NK])
assert all(DAYS[E.e[k]] > SIGK[k] for k in range(NK))                                     # 换仓日在信号月末之后 (P13)


# ── 截面风格日收益 ──
def factor_returns(px: np.ndarray, mode: str) -> pd.DataFrame:
    out = []
    for k in range(NK):
        e, x = E.e[k], E.x[k]; blk = px[e: x + 1]; R = blk[1:] / blk[:-1] - 1; Zk = Z[k]
        if mode == "联合":
            m = E.univ[k] & np.all(np.isfinite(Zk), 1) & np.all(np.isfinite(R), 0)
            if m.sum() < 200:
                out.append(np.full((len(R), len(STY)), np.nan)); continue
            A = np.column_stack([np.ones(m.sum()), Zk[m]])
            out.append(np.linalg.lstsq(A, R[:, m].T, rcond=None)[0][1:].T)
        else:
            row = []
            for j in range(len(STY)):
                z = Zk[:, j]; m = E.univ[k] & np.isfinite(z) & np.all(np.isfinite(R), 0)
                if m.sum() < 200:
                    row.append(np.full(len(R), np.nan)); continue
                zc = z[m] - z[m].mean(); Rm = R[:, m]
                row.append((Rm - Rm.mean(1, keepdims=True)) @ zc / (zc @ zc))
            out.append(np.column_stack(row))
    return pd.DataFrame(np.vstack(out), index=E.out_days, columns=STY)


def nw_t(v, lag=4):
    v = v[np.isfinite(v)]; n = len(v)
    if n < 26:                                                          # 春节等无交易周为空, 52 周窗口有效周常不足 52
        return np.nan
    e = v - v.mean(); g = (e @ e) / n + 2 * sum((1 - j / (lag + 1)) * (e[j:] @ e[:-j]) / n for j in range(1, lag + 1))
    return v.mean() / np.sqrt(g / n)


def signals(FR: pd.DataFrame, win: int) -> pd.DataFrame:
    """第 k 个月末: 周 (周五) 标签 ≤ 月末 的最近 win 周 → 各风格 t。"""
    W = FR.groupby(pd.Grouper(freq="W-FRI")).sum(min_count=1)
    rows = {}
    for k in range(NK):
        w = W[W.index <= SIGK[k]].tail(win)
        if len(w) == win:
            rows[SIGK[k]] = [nw_t(w[s].to_numpy()) for s in STY]
    return pd.DataFrame(rows, index=STY).T


PX = E.px
FR = {m: factor_returns(PX, m) for m in ("联合", "单独")}
TS = {(m, w): signals(FR[m], w) for m in FR for w in WINS}

# ── 防前视 ──
LA = {}
rng = np.random.default_rng(20261128)
for c in (60, 120, NK - 30):
    cut = SIGK[c]; px2 = PX.copy(); after = np.flatnonzero(DAYS > cut)
    steps = np.exp(rng.normal(0, 0.03, size=(len(after), px2.shape[1])))
    px2[after] = px2[after[0] - 1] * np.cumprod(steps, axis=0)
    for m in FR:
        t2 = signals(factor_returns(px2, m), MAIN); t1 = TS[(m, MAIN)]
        a, b = t1[t1.index <= cut], t2[t2.index <= cut]
        same = a.index.equals(b.index) and np.allclose(a.to_numpy(), b.to_numpy(), equal_nan=True, rtol=0, atol=0)
        later = not np.allclose(t1[t1.index > cut].to_numpy(), t2[t2.index > cut].reindex(t1[t1.index > cut].index).to_numpy(), equal_nan=True)
        LA[f"{m}·{cut.date()}"] = {"截止前逐位相同": bool(same), "截止后确有变化(检验有效)": bool(later)}
        assert same, ("前视", m, cut)

# ── 持有期收益 ──
def hold(r: pd.Series) -> np.ndarray:
    return np.array([np.prod(1 + r.iloc[E.e[k] - E.e[0]: E.x[k] - E.e[0]].to_numpy()) - 1 for k in range(NK)])


assert CUR.index[E.x[0] - E.e[0] - 1] == DAYS[E.x[0]]
HR = pd.DataFrame({s: hold(CUR[s]) for s in STY}, index=SIGK)
HB = pd.Series(hold(CUR["bench"]), index=SIGK)
HX = np.log1p(HR).sub(np.log1p(HB), axis=0)                             # 下一持有期 对中证全指全收益 对数超额
HF = {m: pd.DataFrame([FR[m].iloc[E.e[k] - E.e[0]: E.x[k] - E.e[0]].sum().to_numpy() for k in range(NK)], index=SIGK, columns=STY) for m in FR}
# 持有期了结 = 下一个信号月末之后才卖出; 最后一个信号的持有期止于数据末日, 未了结, 不计入
DONE = pd.Series([k + 1 < len(sig) and DAYS[E.x[k]] > sig[k + 1] for k in range(NK)], index=SIGK)
OK = HR.notna().all(1) & (SIGK >= START) & DONE

TILT = np.array([6, 5, 4, 3, 2, 1], float); TILT /= TILT.sum()


def weights(T: pd.DataFrame, rule: str) -> pd.DataFrame:
    rk = T.rank(axis=1, ascending=False, method="first")
    if rule == "持有第1":
        w = (rk == 1).astype(float)
    elif rule == "前2等权":
        w = (rk <= 2).astype(float) / 2
    else:
        w = rk.apply(lambda r: pd.Series(TILT[(r.to_numpy() - 1).astype(int)], index=r.index), axis=1)
    return w


def run(w: pd.DataFrame) -> pd.Series:
    w = w[OK.reindex(w.index).fillna(False)]
    turn = w.diff().abs().sum(1).fillna(0) / 2
    return (w * HR.reindex(w.index)).sum(1) - turn * COST


def stats(net: pd.Series, base: pd.Series) -> dict:
    x = np.log1p(net) - np.log1p(base.reindex(net.index))
    h1, h2 = x[x.index < EV.H2], x[x.index >= EV.H2]
    nav = x.cumsum(); dd = float((nav - nav.cummax()).min())
    return {"年化": float(x.mean() * 12), "t": EV.nw_t(x.to_numpy()), "信息比率": float(x.mean() / x.std() * np.sqrt(12)),
            "前段年化": float(h1.mean() * 12), "后段年化": float(h2.mean() * 12), "超额最大回撤": dd, "月数": int(len(x))}


def spearman_ic(T: pd.DataFrame, Y: pd.DataFrame) -> pd.Series:
    idx = T.index[OK.reindex(T.index).fillna(False)]
    return pd.Series([T.loc[i].rank().corr(Y.loc[i].rank()) for i in idx], index=idx)


EW = HR[OK].mean(1)
RES, NETS, IC = [], {}, {}
for (m, win), T in TS.items():
    ic_x = spearman_ic(T, HX); ic_f = spearman_ic(T, HF[m]); IC[f"{m}·{win}"] = ic_x
    base = {"排名预测·指数超额秩相关": float(ic_x.mean()), "排名预测·指数超额t": EV.nw_t(ic_x.to_numpy()),
            "排名预测·截面收益秩相关": float(ic_f.mean()), "排名预测·截面收益t": EV.nw_t(ic_f.to_numpy())}
    for rule in ("持有第1", "前2等权", "倾斜"):
        w = weights(T, rule); net = run(w); NETS[f"{m}·{win}·{rule}"] = net
        ww = w.loc[net.index]; static = (ww * 0 + ww.mean()).pipe(run)
        RES.append({"写法": m, "窗口": win, "规则": rule, **base,
                    **{f"对等权·{k}": v for k, v in stats(net, EW).items()},
                    **{f"对静态·{k}": v for k, v in stats(net, static).items()},
                    "持有比例": {CN[s]: round(float(ww[s].mean()), 3) for s in STY}})

# 补充 (登记之外): 截面收益的排名预测力里有多少是「长期溢价持续」—— 用信号日之前全部历史周的 t 排名作对照
for m in FR:
    Wk = FR[m].groupby(pd.Grouper(freq="W-FRI")).sum(min_count=1)
    TL = pd.DataFrame({SIGK[k]: [nw_t(Wk[Wk.index <= SIGK[k]][s].to_numpy()) for s in STY] for k in range(NK)}, index=STY).T.reindex(TS[(m, MAIN)].index)
    icl = spearman_ic(TL, HF[m]); IC[f"{m}·全历史"] = icl
    RES.append({"写法": m, "窗口": "全历史(补充)", "规则": "仅排名预测", "排名预测·截面收益秩相关": float(icl.mean()), "排名预测·截面收益t": EV.nw_t(icl.to_numpy()),
                "排名预测·指数超额秩相关": float(spearman_ic(TL, HX).mean()), "排名预测·指数超额t": EV.nw_t(spearman_ic(TL, HX).to_numpy())})

# 旧定法对照 (第四十六轮序列)
OLD = pd.read_csv(R46 / "dominant_by_method.csv", index_col=0, parse_dates=True)
for col in ("单风格解释度法·中证全指全收益", "线性贡献法·中证全指全收益"):
    inv = {v: k for k, v in CN.items()}
    w = pd.get_dummies(OLD[col].map(inv)).reindex(columns=STY, fill_value=0).astype(float).reindex(SIGK).dropna()
    net = run(w); NETS[f"旧·{col}"] = net
    RES.append({"写法": "旧定法", "窗口": 156, "规则": col, **{f"对等权·{k}": v for k, v in stats(net, EW).items()},
                "持有比例": {CN[s]: round(float(w.loc[net.index, s].mean()), 3) for s in STY}})

# 随机主导风格
idx = EW.index; HRv = HR.loc[idx].to_numpy(); RND = []
for _ in range(2000):
    pick = rng.integers(0, 6, len(idx)); r = HRv[np.arange(len(idx)), pick] - np.r_[0, (pick[1:] != pick[:-1])] * COST
    RND.append(float((np.log1p(r) - np.log1p(EW.to_numpy())).mean() * 12))
RND = np.array(RND)
R = pd.DataFrame(RES)
R["高于随机分位"] = [float((RND < v).mean()) if r["规则"] in ("持有第1",) or r["写法"] == "旧定法" else np.nan for v, (_, r) in zip(R["对等权·年化"], R.iterrows())]
R.to_csv(OUT / "predict_results.csv", index=False, encoding="utf-8-sig")
pd.DataFrame(NETS).to_csv(OUT / "rotation_monthly_net.csv", encoding="utf-8-sig")
EW.rename("六风格等权").to_csv(OUT / "ew_monthly_net.csv", encoding="utf-8-sig")
HB.rename("中证全指全收益").to_csv(OUT / "bench_monthly.csv", encoding="utf-8-sig")
pd.DataFrame(IC).to_csv(OUT / "rank_ic_monthly.csv", encoding="utf-8-sig")
for (m, win), T in TS.items():
    T.rename(columns=CN).to_csv(OUT / f"xs_t_{m}_{win}.csv", encoding="utf-8-sig")

# ── 判定 ──
V = {}
for m in ("联合", "单独"):
    r = R[(R["写法"] == m) & (R["窗口"] == MAIN) & (R["规则"] == "持有第1")].iloc[0]
    c1 = r["对等权·年化"] > 0 and r["对等权·t"] >= 2 and r["对等权·前段年化"] > 0 and r["对等权·后段年化"] > 0
    c2 = r["对静态·t"] >= 2 and r["对静态·前段年化"] > 0 and r["对静态·后段年化"] > 0
    c3 = r["高于随机分位"] >= 0.95
    c4 = r["排名预测·指数超额t"] >= 2
    info = r["排名预测·截面收益t"] >= 2
    V[m] = {"对等权": bool(c1), "对静态": bool(c2), "高于随机95%": bool(c3), "指数超额秩相关t≥2": bool(c4), "截面收益秩相关t≥2": bool(info)}
allok = all(all(v[k] for k in ("对等权", "对静态", "高于随机95%", "指数超额秩相关t≥2")) for v in V.values())
info_ok = all(v["截面收益秩相关t≥2"] for v in V.values())
VERD = "成立" if allok else ("有信息但不可交易" if info_ok else "不成立")
latest = {m: TS[(m, MAIN)].iloc[-1].rename(CN).round(2).to_dict() for m in FR}
SUMM = {"判定": VERD, "逐项": V, "防前视": LA, "随机主导风格年化": {"均值": float(RND.mean()), "95%分位": float(np.quantile(RND, 0.95))},
        "样本": [str(EW.index[0].date()), str(EW.index[-1].date()), int(len(EW))], "最新月末": str(TS[("联合", MAIN)].index[-1].date()), "最新t": latest}
(OUT / "r47_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
print(R.drop(columns=["持有比例"]).round(3).to_string())
print(R[["写法", "窗口", "规则", "持有比例"]].to_string())
print(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float))
