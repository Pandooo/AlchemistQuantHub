"""r30 (SPEC.4.56): 按指数风格暴露配置域内风格增强 —— 指数增强。
四个指数 (沪深300 / 中证500 / 中证1000 / 中证800) × 七种做法:
  持仓法配比 (主方案) / 收益法配比 (交叉核对) / 个股约束优化 不限换手、换手 ≤ 30% (对照) / 等权 / 单持残差增强 / 按指数权重持有成分 (数据校验) / 成分流通市值加权 (旧近似, 对照)。
基准权重 = 聚源指数成份股权重 (月末), 用户 2026-11-24 同意替换流通市值近似。
各做法合成为个股权重后在个股层面统一回测 (单边千分之 1.5), 对同期全收益指数评估; 验收按 SPEC.4.25。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r30_index_enhance.py"""
from __future__ import annotations

import json
import pickle
import sys
import time
from pathlib import Path

import cvxpy as cp
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_lib as DL  # noqa: E402
import r17_lib as RL  # noqa: E402
from port_lib import L  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r30" / "results"; OUT.mkdir(parents=True, exist_ok=True)
CACHE = PL.ROUNDS / "r30" / "cache"; CACHE.mkdir(parents=True, exist_ok=True)
IDX = {"沪深300": "H00300.INDX", "中证500": "H00905.INDX", "中证1000": "H00852.INDX", "中证800": "H00906.INDX"}
SN = [CN[s] for s in STY]; RES = "残差增强"; ASSETS = SN + [RES]; DIMS = SN + ["对数市值"]
T0, TR, T, n, sig, E, RET, MV, C = DL.T0, DL.TR, DL.T, DL.n, DL.sig, DL.E, DL.RET, DL.MV, DL.C
H2 = RL.H2; per = sig[T0:TR]
LAM, WIN = 0.01, 250                                       # 配比的收缩项 (只为打破并列); 收益法窗口
DEV_STK, DEV_IND, DEV_STY, TURN_CAP = 0.01, 0.03, 0.3, 0.30
SCHEMES = ["持仓法配比", "收益法配比", "约束优化·不限换手", "约束优化·换手≤30%", "等权", "单持残差增强", "按指数权重持有成分", "成分流通市值加权"]

# ── 暴露: 五风格得分 (缺失按 0) + 对数流通市值 (全市场截面标准化) ──
lmv = np.log(np.where(MV > 0, MV, np.nan))
Z = np.zeros((T, n))
for t in range(T):
    u = DL.U[t] & ~np.isnan(lmv[t])
    if u.sum() > 50:
        Z[t] = np.nan_to_num((lmv[t] - lmv[t, u].mean()) / lmv[t, u].std())
F = np.concatenate([DL.SZ, Z[:, :, None]], axis=2).astype(np.float64)       # T × n × 6

# ── 全收益指数: 持有期收益与日收益 ──
px = L._mat(DL.a, "ricequant_cn_eq_index_quote_1d_close")[list(IDX.values())].ffill()
entry, exit_ = C.P["entry"], C.P["exit"]
IRET = {nm: pd.Series(px[c].reindex(exit_).values / px[c].reindex(entry).values - 1, index=sig) for nm, c in IDX.items()}
IDAY = {nm: px[c].pct_change() for nm, c in IDX.items()}

# ── 指数官方权重 (聚源 LC_IndexComponentsWeight, 月末; 用户 2026-11-24 同意替换流通市值近似) ──
WMAT = {"沪深300": "gild_cn_eq_stock_universe_1d_hs300_weight", "中证500": "gild_cn_eq_stock_universe_1d_csi500_weight",
        "中证1000": "gild_cn_eq_stock_universe_1d_csi1000_weight", "中证800": "gild_cn_eq_stock_universe_1d_csi800_weight"}
IW, IW_COVER = {}, {}
for nm, mname in WMAT.items():
    wm = DL.a.get_matrix(mname)
    wm.index = wm.index.get_level_values(0)
    pos_ = np.searchsorted(wm.index.values, sig.values, side="right") - 1                 # 信号日及以前最近的截止日
    arr = np.zeros((T, n))
    sub = wm.reindex(columns=DL.cols).fillna(0.0).values / 100.0
    for t in range(T):
        if pos_[t] >= 0:
            arr[t] = sub[pos_[t]]
    IW[nm] = arr
    IW_COVER[nm] = float(np.nanmedian([arr[t].sum() for t in range(T0, TR)]))      # 落在面板股票范围里的权重占比


def run(W: np.ndarray) -> pd.DataFrame:
    W = W.copy(); W[:T0] = 0; W[TR:] = 0
    return C.run(W, T0).iloc[:TR - T0]


def bench_w(t: int, nm: str):
    """指数官方权重 (月末); 归一到面板里有的成分。"""
    idx = np.flatnonzero(IW[nm][t] > 0)
    w = IW[nm][t, idx]
    return idx, w / w.sum()


def mv_proxy_w(t: int, mask: np.ndarray):
    idx = np.flatnonzero(mask[t] & (MV[t] > 0))
    return idx, MV[t, idx] / MV[t, idx].sum()


def combine(alloc: dict, picks: dict) -> np.ndarray:
    W = np.zeros((T, n))
    for t, wa in alloc.items():
        for a, x in wa.items():
            p = picks[a].get(t)
            if p is not None and len(p) and x > 1e-9:
                W[t, p] += x / len(p)
        s = W[t].sum()
        if s > 0:
            W[t] /= s
    return W


def simplex_fit(A: np.ndarray, y: np.ndarray, lam: float, K: int) -> np.ndarray:
    """min ‖A w − y‖² + lam ‖w − 1/K‖², w ≥ 0, Σw = 1。"""
    w = cp.Variable(K)
    cp.Problem(cp.Minimize(cp.sum_squares(A @ w - y) + lam * cp.sum_squares(w - 1 / K)), [w >= 0, cp.sum(w) == 1]).solve(solver="CLARABEL")
    v = np.clip(np.asarray(w.value, dtype=float), 0, None)
    return v / v.sum()


def domain_run(nm: str) -> dict:
    f = CACHE / f"v3_{nm}.pkl"                                 # v3: 另存约束优化持仓、基准权重、合成分月度秩相关 (供大盘诊断)
    if f.exists():
        return pickle.loads(f.read_bytes())
    t_start = time.time(); mask = DL.DOMAINS[nm]
    d = DL.build_domain_v2(nm, mask); b = DL.build_domain(nm, mask)
    picks = {s: d["picks"]["保留"][s] for s in SN} | {RES: d["picks"]["残差增强"]}
    FA = DL.factors()
    # 子组合的日收益 (收益法用; 历史不足处按 r28 接法用域内风格组合 / 域基准接上)
    base = b["daily"]; days = base.index
    with np.errstate(all="ignore"):
        dl = {a: E.index([picks[a].get(k, np.array([], dtype=int)) for k in range(T)], "equal").reindex(days) for a in ASSETS}
    R = np.column_stack([dl[a].fillna(base[a if a != RES else "域基准"]).values for a in ASSETS])
    ridx = IDAY[nm].reindex(days).values
    alloc = {k: {} for k in ("持仓法配比", "收益法配比", "等权", "单持残差增强")}
    e_idx, Wopt = {}, {"约束优化·不限换手": np.zeros((T, n)), "约束优化·换手≤30%": np.zeros((T, n))}
    fallback = 0
    comp_ic = {}
    for t in range(T0, TR):
        act = [a for a in ASSETS if len(picks[a].get(t, ())) > 0]
        if not act:
            continue
        idx, bw = bench_w(t, nm); e = bw @ F[t, idx]; e_idx[t] = e
        A = np.column_stack([F[t, picks[a][t]].mean(axis=0) for a in act])
        alloc["持仓法配比"][t] = dict(zip(act, simplex_fit(A, e, LAM, len(act))))
        pos = int(np.searchsorted(days.values, np.datetime64(sig[t]), side="right"))
        cols_ = [ASSETS.index(a) for a in act]
        X = R[max(0, pos - WIN):pos][:, cols_]; y = ridx[max(0, pos - WIN):pos]; ok = ~np.isnan(X).any(axis=1) & ~np.isnan(y)
        alloc["收益法配比"][t] = dict(zip(act, simplex_fit(X[ok] * 100, y[ok] * 100, 0.0, len(act)) if ok.sum() >= 120 else np.ones(len(act)) / len(act)))
        alloc["等权"][t] = {a: 1 / len(act) for a in act}
        if RES in act:
            alloc["单持残差增强"][t] = {RES: 1.0}
        # 个股约束优化: 成分股内最大化残差增强的合成分 (现行模型: 域内选因子, 对市值、行业、五风格去暴露)
        if t not in d["sets"]:
            continue
        fsel, fw = d["sets"][t]["域内选"]
        Rf = FA.R[fsel, t][:, idx].astype(np.float32); okf = ~np.isnan(Rf)
        raw = (np.where(okf, Rf - 0.5, 0.0) * fw[:, None]).sum(axis=0) / np.abs(fw).sum()
        ic_ = DL.ind[t, idx]; ucode = np.unique(ic_)
        Xd = np.column_stack([np.ones(len(idx)), np.log(MV[t, idx]), DL.SZ[t, idx]] + [(ic_ == c).astype(float) for c in ucode[1:]])
        comp = raw - Xd @ (np.linalg.pinv(Xd) @ raw); comp = comp / comp.std()
        y_ = RET[t, idx]; m_ = ~np.isnan(y_)
        if m_.sum() >= 30:
            comp_ic[sig[t]] = float(pd.Series(comp[m_]).rank().corr(pd.Series(y_[m_]).rank()))
        G = np.column_stack([(ic_ == c).astype(float) for c in ucode]); Fm = F[t, idx]
        for key, cap in (("约束优化·不限换手", None), ("约束优化·换手≤30%", TURN_CAP)):
            Wk = Wopt[key]; w = cp.Variable(len(idx))
            cons = [w >= 0, cp.sum(w) == 1, cp.abs(w - bw) <= DEV_STK, cp.abs(G.T @ (w - bw)) <= DEV_IND, cp.abs(Fm.T @ (w - bw)) <= DEV_STY]
            prev = Wk[t - 1] if t > T0 else None
            if cap is not None and prev is not None and prev.sum() > 0:
                dft = prev * (1 + np.nan_to_num(RET[t - 1])); dft = dft / dft.sum()
                out_w = float(dft.sum() - dft[idx].sum())
                prob = cp.Problem(cp.Maximize(comp @ w), cons + [cp.sum(cp.abs(w - dft[idx])) + out_w <= 2 * cap])
                prob.solve(solver="HIGHS")
                if prob.status not in ("optimal", "optimal_inaccurate"):
                    fallback += 1; prob = cp.Problem(cp.Maximize(comp @ w), cons); prob.solve(solver="HIGHS")
            else:
                prob = cp.Problem(cp.Maximize(comp @ w), cons); prob.solve(solver="HIGHS")
            v = np.clip(np.asarray(w.value, dtype=float), 0, None); Wk[t, idx] = v / v.sum()
        if (t - T0) % 24 == 0:
            print(f"  [{nm}] {sig[t].date()}  {time.time() - t_start:.0f}s", flush=True)
    W = {k: combine(alloc[k], picks) for k in alloc} | Wopt
    W["按指数权重持有成分"] = np.zeros((T, n)); W["成分流通市值加权"] = np.zeros((T, n))
    for t in range(T0, TR):
        idx, bw = bench_w(t, nm); W["按指数权重持有成分"][t, idx] = bw
        idx, bw = mv_proxy_w(t, mask); W["成分流通市值加权"][t, idx] = bw
    res = {k: run(W[k]) for k in SCHEMES}
    gap = {k: pd.DataFrame([np.abs(W[k][t] @ F[t] - e_idx[t]) if W[k][t].sum() > 0 else np.full(len(DIMS), np.nan) for t in range(T0, TR) if t in e_idx], columns=DIMS).mean() for k in SCHEMES}
    al = {k: pd.DataFrame({sig[t]: alloc[k][t] for t in alloc[k]}).T.reindex(columns=ASSETS).fillna(0.0) for k in ("持仓法配比", "收益法配比")}
    expo = pd.DataFrame({sig[t]: e_idx[t] for t in e_idx}).T; expo.columns = DIMS
    out = {"net": pd.DataFrame({k: res[k]["net"] for k in SCHEMES}), "turn": pd.DataFrame({k: res[k]["turn"] for k in SCHEMES}), "gap": pd.DataFrame(gap).T,
           "alloc": al, "expo": expo, "fallback": fallback, "N": d["N"], "comp_ic": pd.Series(comp_ic),
           "W_keep": {k: W[k][T0:TR].astype(np.float32) for k in ("约束优化·换手≤30%", "约束优化·不限换手", "持仓法配比", "按指数权重持有成分")}}
    f.write_bytes(pickle.dumps(out, protocol=4))
    print(f"[{nm}] 完成 {time.time() - t_start:.0f}s, 换手上限不可行回退 {fallback} 次", flush=True)
    return out


def verdict(m: dict) -> bool:
    return m["相对最大回撤%"] >= -10 and m["月度跑赢%"] >= 70 and m["直线拟合优度"] >= 0.90 and m["跑输的年份"] == 0


rows, NET, ALLOC, EXPO = [], {}, {}, {}
for nm in IDX:
    o = domain_run(nm); NET[nm] = o["net"]; ALLOC[nm] = o["alloc"]; EXPO[nm] = o["expo"]
    bm = IRET[nm].reindex(per)
    for k in SCHEMES:
        net = o["net"][k]
        m, _ = RL.rel_metrics(net, bm)
        h1, _ = RL.rel_metrics(net[net.index < H2], bm); h2, _ = RL.rel_metrics(net[net.index >= H2], bm)
        nav = (1 + net.dropna()).cumprod()
        rows.append({"指数": nm, "做法": k, "年化%": float(nav.iloc[-1] ** (12 / len(nav)) - 1) * 100, "年化超额%": m["年化相对%"], "跟踪误差%": m["跟踪误差%"], "信息比率": m["信息比率"],
                     "相对最大回撤%": m["相对最大回撤%"], "月胜率%": m["月度跑赢%"], "直线拟合优度": m["直线拟合优度"], "跑输的年份": m["跑输的年份"], "最长水下月数": m["最长水下月数"],
                     "通过验收": verdict(m), "前段年化超额%": h1["年化相对%"], "后段年化超额%": h2["年化相对%"], "前段跟踪误差%": h1["跟踪误差%"], "后段跟踪误差%": h2["跟踪误差%"],
                     "前段信息比率": h1["信息比率"], "后段信息比率": h2["信息比率"], "月均单边换手%": float(o["turn"][k].iloc[1:].mean() * 100),
                     **{f"暴露偏离·{c}": float(o["gap"].loc[k, c]) for c in DIMS}})
S = pd.DataFrame(rows)
S.round(3).to_csv(OUT / "summary.csv", index=False, encoding="utf-8")
for nm in IDX:
    NET[nm].to_csv(OUT / f"net_{nm}.csv", encoding="utf-8")
    for k, al in ALLOC[nm].items():
        al.round(4).to_csv(OUT / f"alloc_{k}_{nm}.csv", encoding="utf-8")
    EXPO[nm].round(3).to_csv(OUT / f"index_exposure_{nm}.csv", encoding="utf-8")

# ── 事前判定: 配比 (持仓法) 是否优于等权 ──
def better(k: str) -> dict:
    out = {}
    for seg, (te, ir) in {"全期": ("跟踪误差%", "信息比率"), "前段": ("前段跟踪误差%", "前段信息比率"), "后段": ("后段跟踪误差%", "后段信息比率")}.items():
        c = 0
        for nm in IDX:
            a, e = S[(S["指数"] == nm) & (S["做法"] == k)].iloc[0], S[(S["指数"] == nm) & (S["做法"] == "等权")].iloc[0]
            c += int(a[te] < e[te] and a[ir] >= e[ir])
        out[seg] = c
    out["成立"] = all(v >= 3 for v in out.values())
    return out


summ = {"判定_持仓法配比优于等权": better("持仓法配比"), "判定_收益法配比优于等权": better("收益法配比"),
        "通过验收": S[S["通过验收"]][["指数", "做法"]].to_dict("records"),
        "数据校验_按指数权重持有成分对全收益指数": S[S["做法"] == "按指数权重持有成分"][["指数", "年化超额%", "跟踪误差%", "相对最大回撤%"]].round(2).to_dict("records"),
        "旧近似_成分流通市值加权对全收益指数": S[S["做法"] == "成分流通市值加权"][["指数", "年化超额%", "跟踪误差%", "相对最大回撤%"]].round(2).to_dict("records"),
        "权重落在面板股票范围的占比": IW_COVER}
(OUT / "r30_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
print(S[["指数", "做法", "年化%", "年化超额%", "跟踪误差%", "信息比率", "相对最大回撤%", "月胜率%", "直线拟合优度", "跑输的年份", "通过验收", "前段年化超额%", "后段年化超额%", "月均单边换手%"]].round(2).to_string())
print(json.dumps(summ, ensure_ascii=False, indent=1, default=str))

# ── 图 ──
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402
plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
COLS = {"持仓法配比": "#2a78d6", "收益法配比": "#8a5cd6", "约束优化·不限换手": "#1baf7a", "约束优化·换手≤30%": "#0b6e4f", "等权": "#eda100", "单持残差增强": "#eb6834", "按指数权重持有成分": "#555555", "成分流通市值加权": "#bbbbbb"}
xd = exit_[T0:TR]
fig, axes = plt.subplots(2, 2, figsize=(18, 11), sharex=True)
for ax, nm in zip(axes.ravel(), IDX):
    bm = IRET[nm].reindex(per)
    for k in SCHEMES:
        _, v = RL.rel_metrics(NET[nm][k], bm)
        ax.plot(xd[:len(v)], v.values, color=COLS[k], lw=2.2 if k in ("持仓法配比", "约束优化·换手≤30%") else 1.3, label=k)
    ax.axhline(1, color="k", lw=0.6); ax.set_yscale("log")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y:.2f}")); ax.yaxis.set_minor_formatter(FuncFormatter(lambda y, _: f"{y:.1f}"))
    s = S[(S["指数"] == nm)].set_index("做法")
    ax.set_title(f"{nm} (对全收益指数)  持仓法配比: 每年 {s.loc['持仓法配比', '年化超额%']:+.1f}% 回撤 {s.loc['持仓法配比', '相对最大回撤%']:.0f}% 胜率 {s.loc['持仓法配比', '月胜率%']:.0f}%"
                 f"  |  约束优化≤30%: {s.loc['约束优化·换手≤30%', '年化超额%']:+.1f}% / {s.loc['约束优化·换手≤30%', '相对最大回撤%']:.0f}% / {s.loc['约束优化·换手≤30%', '月胜率%']:.0f}%", loc="left", fontsize=10.5)
    ax.grid(alpha=0.25)
axes[0, 0].legend(fontsize=10, frameon=False, loc="upper left")
fig.suptitle(f"指数增强: 相对全收益指数的净值 (扣费后; 对数坐标; 信号 {per[0].date()} 至 {per[-1].date()})", fontsize=16, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(OUT / "relative_nav.png", dpi=90); plt.close(fig)

PALC = {"低波红利": "#2a78d6", "高波低流": "#eb6834", "价值": "#1baf7a", "成长": "#eda100", "国家": "#8a5cd6", RES: "#999999"}
fig, axes = plt.subplots(2, 2, figsize=(18, 10), sharex=True)
for ax, nm in zip(axes.ravel(), IDX):
    al = ALLOC[nm]["持仓法配比"] * 100
    ax.stackplot(al.index, [al[c].values for c in al.columns], labels=list(al.columns), colors=[PALC[c] for c in al.columns], step="post", alpha=0.9)
    ax.set_ylim(0, 100); ax.set_title(f"{nm}: 持仓法配比的权重 %", loc="left", fontsize=12.5); ax.grid(alpha=0.2)
axes[0, 0].legend(fontsize=10, frameon=False, loc="lower left", ncol=3)
fig.suptitle("按指数风格暴露配比: 六个子组合的权重随时间的变化", fontsize=16, x=0.01, ha="left"); fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(OUT / "alloc_weights.png", dpi=90); plt.close(fig)

fig, axes = plt.subplots(1, 4, figsize=(20, 6), sharey=True)
for ax, nm in zip(axes, IDX):
    g = S[S["指数"] == nm].set_index("做法")[[f"暴露偏离·{c}" for c in DIMS]]; g.columns = DIMS
    g = g.loc[[k for k in SCHEMES if k not in ("成分流通市值加权", "按指数权重持有成分")]]
    yy = np.arange(len(DIMS)); h = 0.13
    for j, k in enumerate(g.index):
        ax.barh(yy + (j - 2.5) * h, g.loc[k].values, height=h, color=COLS[k], label=k)
    ax.set_yticks(yy); ax.set_yticklabels(DIMS, fontsize=11); ax.invert_yaxis(); ax.set_title(f"{nm}: 暴露偏离的绝对值 (月均)", loc="left", fontsize=12); ax.grid(alpha=0.25, axis="x")
axes[0].legend(fontsize=9, frameon=False, loc="lower right")
fig.suptitle("组合对指数的暴露偏离 (五风格得分与对数市值, 单位 = 全市场标准差)", fontsize=15, x=0.01, ha="left"); fig.tight_layout(rect=(0, 0, 1, 0.93)); fig.savefig(OUT / "exposure_gap.png", dpi=90); plt.close(fig)
print("DONE")
