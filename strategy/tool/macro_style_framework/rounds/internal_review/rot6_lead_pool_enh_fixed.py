# -*- coding: utf-8 -*-
"""主导风格轮动 + 风格池内增强 (用户 2026-11-27 修正口径)。
每月:
1. 主导风格 st (156 周真实基准归因)
2. 风格池 = st 风格得分 top30% 成分 (全A)
3. 增强因子 = 全池质量因子 (IC|t|>=2 & mono>=0.3) 60月 IR 加权合成 (不分风格, 与对照同)
4. 风格池内选 top30
对照: 同一增强因子, 沪深300域内 top30 (无风格限制)
参照: 主导风格指数 (rot4)
"""
import sys, time
from pathlib import Path
import numpy as np
import pandas as pd

C = Path(r"D:\Project\AlchemistQuantHub\.data\cache\panyue_style_repro")
L0D, L2D, L3D, L5D = C / "l0", C / "l2", C / "l3", C / "l5"
OUT = C / "l4_style_nodedup"
STYLES = ["低波红利", "小微", "价值", "成长", "国家", "大市值"]
FIRST = "20150227"
WIN_WEEKS = 156
N_STOCK = 30
POOL_Q_LIST = [0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.60]
t0 = time.time()

U = pd.read_parquet(L0D / "univ.parquet")
U.index = U.index.astype(str)
sigs = [s for s in U.index if s >= "20091231"]
sig_eval = [s for s in sigs if s >= FIRST]
pos = {s: k for k, s in enumerate(sigs)}
codes = list(U.columns); nS = len(codes)

z = np.load(str(OUT / "_precalc_nodedup_v2.npz"))
stack = z["stack"]; ic_mat = z["ic_mat"]; mono_mat = z["mono_mat"]
print("缓存", f"{time.time()-t0:.0f}s")

# 风格得分 (风格池用)
SS = {}
for st in STYLES:
    p = pd.read_parquet(L2D / f"score_{st}.parquet")
    p.index = p.index.astype(str)
    SS[st] = p.reindex(index=sigs, columns=codes).to_numpy(dtype="float32")

# 主导风格
ix = pd.read_csv(L3D / "index_daily.csv", index_col=0)
ix.index = ix.index.astype(str)
ixw = pd.read_csv(L3D / "index_daily.csv", index_col=0, parse_dates=True)
ix_w = (1 + ixw[STYLES].fillna(0)).cumprod().resample("W-FRI").last()
ix_w.index = ix_w.index.strftime("%Y%m%d")
ix_w_ret = ix_w.pct_change()
bench_w = (1 + ixw["bench_000985"].fillna(0)).cumprod().resample("W-FRI").last()
bench_w.index = bench_w.index.strftime("%Y%m%d")
bench_w_ret = bench_w.pct_change()
sr = ix[STYLES].copy()
lead_map = {}
for s in sig_eval:
    win_w = bench_w_ret.reindex(ix_w.index[ix_w.index <= s]).tail(WIN_WEEKS).dropna()
    X = ix_w_ret.reindex(win_w.index).dropna()
    y = win_w.reindex(X.index)
    Xv = X[STYLES].to_numpy(); yv = y.to_numpy()
    m = np.all(np.isfinite(Xv), axis=1) & np.isfinite(yv)
    if m.sum() < WIN_WEEKS // 2:
        continue
    Xv, yv = Xv[m], yv[m]
    def r2_of(cols):
        b = np.linalg.lstsq(np.column_stack([np.ones(len(yv))] + [Xv[:, k] for k in cols]), yv, rcond=None)[0]
        pred = np.column_stack([np.ones(len(yv))] + [Xv[:, k] for k in cols]) @ b
        ss_res = ((yv - pred) ** 2).sum(); ss_tot = ((yv - yv.mean()) ** 2).sum()
        return 1 - ss_res / ss_tot if ss_tot > 0 else 0
    singles = sorted([(r2_of([k]), st) for k, st in enumerate(STYLES)], key=lambda x: -x[0])
    # 贪心: 按 R2 降序逐个纳入主导组合, 累计 R2>=0.5 即停 (1->2->3 个)
    chosen, cum_r2 = [], -1.0
    for rr, st in singles:
        chosen.append(st)
        cum_r2 = r2_of([STYLES.index(s2) for s2 in chosen])
        if cum_r2 >= 0.5:
            break
    lead_map[s] = (chosen[0], list(chosen))
print("主导风格", f"{time.time()-t0:.0f}s")

dom = pd.read_parquet(L5D / "domains.parquet")
mv = pd.read_parquet(L0D / "mv_sig.parquet")
d = "沪深300"
cal = pd.read_csv(L0D / "calendar.csv").dropna(subset=["exit"])
ent = {str(int(r["sig"])): str(int(r["entry"])) for _, r in cal.iterrows()}
exi = {str(int(r["sig"])): str(int(r["exit"])) for _, r in cal.iterrows()}
sys.path.insert(0, str(Path(r"D:\Project\AlchemistQuantHub\strategy\panyue\enhancement\style_repro\exploration")))
from data_lib import load_mktinfo, a_share_mask
df = load_mktinfo(cols=("TRADE_CODE", "DT", "N_CLOSE", "ADJFACTOR"))
df = df[a_share_mask(df["TRADE_CODE"])]
df["DT"] = df["DT"].astype(str)
df["HFQ"] = df["N_CLOSE"] * df["ADJFACTOR"]
cidx = {c: k for k, c in enumerate(codes)}
need = set(ent.values()) | set(exi.values())
df = df[df["DT"].isin(need) & df["TRADE_CODE"].isin(set(codes))]
P = {}
for dt, g in df.groupby("DT"):
    v = np.full(nS, np.nan)
    ci = g["TRADE_CODE"].map(cidx).to_numpy()
    ok = ~np.isnan(ci)
    v[ci[ok].astype(int)] = g["HFQ"].to_numpy()[ok]
    P[dt] = v
print("价格", f"{time.time()-t0:.0f}s")

def seg_ret_hold(wv, s):
    pe, px = P[ent[s]], P[exi[s]]
    r = np.where(np.isnan(pe) | np.isnan(px) | (pe <= 0), 0.0, px / np.where(pe > 0, pe, 1) - 1.0)
    return float((wv * r).sum())

rows_a_byq = {q: [] for q in POOL_Q_LIST}
rows_eq = {q: [] for q in POOL_Q_LIST}
rows_b = []
prev = {"B": None}
for q in POOL_Q_LIST:
    prev[f"A_{q}"] = None
    prev[f"EQ_{q}"] = None
for s in sig_eval:
    if s not in lead_map or s not in ent or s not in exi:
        continue
    i = pos[s]
    # [修复前视] 前提: ic_mat[k] / mono_mat[k] = 第 k 个月末因子值对其后持有期的秩相关 / 单调性。
    # 第 t−1 期持有期在月末 t 之后 1 个交易日才了结 → 窗口止于 t−2 (t−61..t−2), 单调性取 t−2 期。
    if i < 62:
        for q in POOL_Q_LIST:
            rows_a_byq[q].append({"sig": s, "net": np.nan, "bench": np.nan}); rows_eq[q].append({"sig": s, "net": np.nan, "bench": np.nan})
        rows_b.append({"sig": s, "net": np.nan, "bench": np.nan}); continue
    lo, hi = i - 61, i - 1
    ic_win = ic_mat[lo:hi, :]
    mono_prev = mono_mat[i - 2]
    with np.errstate(all="ignore"):
        ic_t = np.nanmean(ic_win, axis=0) / (np.nanstd(ic_win, axis=0) / np.sqrt(np.maximum(np.isfinite(ic_win).sum(axis=0), 1)))
    qual = np.isfinite(ic_t) & (np.abs(ic_t) >= 2) & np.isfinite(mono_prev) & (np.abs(mono_prev) >= 0.3)
    sel = [j for j in range(ic_mat.shape[1]) if qual[j]]
    if len(sel) < 5:
        for q in POOL_Q_LIST:
            rows_a_byq[q].append({"sig": s, "net": np.nan, "bench": np.nan})
            rows_eq[q].append({"sig": s, "net": np.nan, "bench": np.nan})
        rows_b.append({"sig": s, "net": np.nan, "bench": np.nan}); continue
    # [修复前视] 原版 ic_mat[lo:i+1] 含第 t 期 (信号之后整个持有期的秩相关), 权重用了未来信息; 改为与选因子同一窗口
    Sc = ic_mat[lo:hi, sel].T * np.sign(ic_t[sel])[:, None]
    Sc = np.where(np.isnan(Sc), 0.0, Sc)
    mu = Sc.mean(axis=1)
    Sig = np.cov(Sc, rowvar=True)
    Sig = 0.5 * Sig + 0.5 * np.diag(np.diag(Sig))
    try:
        w = np.linalg.solve(Sig, mu)
    except np.linalg.LinAlgError:
        w = np.linalg.pinv(Sig) @ mu
    w = np.maximum(w, 0.0)
    if (w <= 0).all():
        w = np.abs(ic_t[sel])
    w = w * np.sign(ic_t[sel])
    comp = np.zeros(nS)
    for j, ww in zip(sel, w):
        p = stack[i, j]
        comp += np.where(np.isnan(p), 0.0, (p - 0.5)) * ww
    comp /= max(np.sum(np.abs(w)), 1e-9)
    # A: 主导风格池 (入选主导风格并集, 各分位) 内 top30
    st, lead_list = lead_map[s]
    # B: 沪深300域 (无风格限制)
    dm = dom.loc[(d, s)].to_numpy()
    # 参照: 主导风格指数 (主风格)
    e, x = ent[s], exi[s]
    ie, ix_ = ix.index.get_loc(e), ix.index.get_loc(x)
    seg = sr.iloc[ie+1:ix_+1]
    for tag, univ, store in (("B", dm, rows_b),):
        cand = np.where(univ)[0]
        cs = comp[cand]
        ok2 = np.isfinite(cs)
        cand = cand[ok2]; cs = cs[ok2]
        if len(cand) < N_STOCK:
            store.append({"sig": s, "net": np.nan, "bench": np.nan}); continue
        order = cand[np.argsort(-cs, kind="stable")]
        picks = [int(c) for c in order[:N_STOCK]]
        wv = np.zeros(nS); wv[picks] = 1.0 / len(picks)
        pv = prev[tag]
        if pv is None:
            turn = 1.0
        else:
            p0s, p0w = pv
            p0 = P[ent[p0s]]; p1 = P[ent[s]]
            grown = p0w * np.where(np.isnan(p1) | np.isnan(p0) | (p0 <= 0), 1.0, p1 / np.where(p0 > 0, p0, 1.0))
            tot = grown.sum()
            turn = 0.5 * np.abs(wv - grown / tot).sum() if tot > 0 else 1.0
        prev[tag] = (s, wv)
        store.append({"sig": s, "net": seg_ret_hold(wv, s) - 2 * 0.0015 * turn, "bench": np.nan})
    # A: 各池分位 (沪深300域内, 主导风格域内 topX%)
    for q in POOL_Q_LIST:
        p_q = np.zeros(nS, bool)
        for st2 in lead_list:
            scv2 = SS[st2][i]
            valid2 = np.isfinite(scv2) & dm
            thr2 = np.nanquantile(scv2[valid2], 1 - q) if valid2.sum() > 30 else np.nan
            if not np.isnan(thr2):
                p_q |= valid2 & (scv2 >= thr2)
        cand = np.where(p_q)[0]
        cs = comp[cand]
        ok2 = np.isfinite(cs)
        cand = cand[ok2]; cs = cs[ok2]
        store = rows_a_byq[q]
        if len(cand) < N_STOCK:
            store.append({"sig": s, "net": np.nan, "bench": np.nan})
            rows_eq[q].append({"sig": s, "net": np.nan, "bench": np.nan})
            continue
        order = cand[np.argsort(-cs, kind="stable")]
        picks = [int(c) for c in order[:N_STOCK]]
        wv = np.zeros(nS); wv[picks] = 1.0 / len(picks)
        pv = prev.get(f"A_{q}")
        if pv is None:
            turn = 1.0
        else:
            p0s, p0w = pv
            p0 = P[ent[p0s]]; p1 = P[ent[s]]
            grown = p0w * np.where(np.isnan(p1) | np.isnan(p0) | (p0 <= 0), 1.0, p1 / np.where(p0 > 0, p0, 1.0))
            tot = grown.sum()
            turn = 0.5 * np.abs(wv - grown / tot).sum() if tot > 0 else 1.0
        prev[f"A_{q}"] = (s, wv)
        store.append({"sig": s, "net": seg_ret_hold(wv, s) - 2 * 0.0015 * turn, "bench": np.nan})
        # 同域等权参照 (不选股, 池内等权, 扣成本)
        w_eq = np.zeros(nS); w_eq[cand] = 1.0 / len(cand)
        peq = prev.get(f"EQ_{q}")
        if peq is None:
            turn_eq = 1.0
        else:
            p0s, p0w = peq
            p0 = P[ent[p0s]]; p1 = P[ent[s]]
            grown = p0w * np.where(np.isnan(p1) | np.isnan(p0) | (p0 <= 0), 1.0, p1 / np.where(p0 > 0, p0, 1.0))
            tot = grown.sum()
            turn_eq = 0.5 * np.abs(w_eq - grown / tot).sum() if tot > 0 else 1.0
        prev[f"EQ_{q}"] = (s, w_eq)
        rows_eq[q].append({"sig": s, "net": seg_ret_hold(w_eq, s) - 2 * 0.0015 * turn_eq, "bench": np.nan})
    if (sig_eval.index(s) + 1) % 20 == 0:
        print(f"{sig_eval.index(s)+1}/{len(sig_eval)} {time.time()-t0:.0f}s", flush=True)

# 沪深300域基准 (对照 B 的 bench)
bret = {}
for s in sig_eval:
    if s not in ent or s not in exi:
        continue
    m = dom.loc[(d, s)].to_numpy()
    w = np.where(m, mv.loc[s].reindex(codes).to_numpy(), 0.0)
    w = np.nan_to_num(w, nan=0.0)
    if w.sum() <= 0:
        continue
    pe, px = P[ent[s]], P[exi[s]]
    r = np.where(np.isnan(pe) | np.isnan(px) | (pe <= 0), 0.0, px / np.where(pe > 0, pe, 1) - 1.0)
    bret[s] = float((w / w.sum() * r).sum())

def report(name, rows):
    m = pd.DataFrame(rows)
    m["bench"] = m["sig"].map(bret)
    m = m.dropna(subset=["net"])
    both = m.dropna(subset=["bench"])
    nav = (1 + m["net"]).cumprod()
    yrs = len(m) / 12
    ann = nav.iloc[-1] ** (1 / yrs) - 1
    vol = m["net"].std() * np.sqrt(12)
    dd = (nav / nav.cummax() - 1).min()
    logex = float(np.sum(np.log1p(both["net"]) - np.log1p(both["bench"])))
    print(f"{name}: 月数{len(m)} 年化{ann:+.2%} 超额(vs沪深300){logex/yrs*100:+.2f}pp 夏普{ann/vol:.2f} 回撤{dd:.1%}")
    return m

report("主导风格池内增强 top20%", rows_a_byq[0.20])
report("主导风格池等权参照 top20%", rows_eq[0.20])
report("主导风格池内增强 top25%", rows_a_byq[0.25])
report("主导风格池等权参照 top25%", rows_eq[0.25])
report("主导风格池内增强 top30%", rows_a_byq[0.30])
report("主导风格池等权参照 top30%", rows_eq[0.30])
report("主导风格池内增强 top35%", rows_a_byq[0.35])
report("主导风格池等权参照 top35%", rows_eq[0.35])
report("主导风格池内增强 top40%", rows_a_byq[0.40])
report("主导风格池等权参照 top40%", rows_eq[0.40])
report("主导风格池内增强 top45%", rows_a_byq[0.45])
report("主导风格池等权参照 top45%", rows_eq[0.45])
report("主导风格池内增强 top50%", rows_a_byq[0.50])
report("主导风格池等权参照 top50%", rows_eq[0.50])
report("主导风格池内增强 top60%", rows_a_byq[0.60])
report("主导风格池等权参照 top60%", rows_eq[0.60])
report("无风格筛选(沪深300域)", rows_b)
print(f"DONE {time.time()-t0:.0f}s")
