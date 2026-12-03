# -*- coding: utf-8 -*-
"""18 域 + 上证50 = 19 域, 风格池内增强策略回测 (N=20)。
每域: 主导风格(贪心 R2>=0.5) -> 域内风格得分 top45% 池 -> 池内增强 top20。
对照: 域内无风格筛选 top20。IC 窗口 60 月 [t-61, t-2]; 单调性取 t-2 期 (原版 [t-60, t-1] 与 t-1 期含信号后 1 个交易日的收益, 已修复)。
输出: rot6_all19/{domain}.csv + summary.csv
"""
import sys, time
from pathlib import Path
import numpy as np
import pandas as pd

C = Path(r"D:\Project\AlchemistQuantHub\.data\cache\panyue_style_repro")
L0D, L2D, L3D, L5D = C / "l0", C / "l2", C / "l3", C / "l5"
OUT = C / "l4_style_nodedup"
RAW = C / "raw"
OUTD = Path(r"D:\Project\AlchemistQuantHub\strategy\panyue\enhancement\style_repro") / "rot6_all19_q40_fixed"
OUTD.mkdir(exist_ok=True)
STYLES = ["低波红利", "小微", "价值", "成长", "国家", "大市值"]
FIRST = "20150227"
WIN_WEEKS = 156
N_STOCK = 20
POOL_Q = 0.40
t0 = time.time()

U = pd.read_parquet(L0D / "univ.parquet"); U.index = U.index.astype(str)
sigs = [s for s in U.index if s >= "20091231"]
sig_eval = [s for s in sigs if s >= FIRST]
pos = {s: k for k, s in enumerate(sigs)}
codes = list(U.columns); nS = len(codes)
z = np.load(str(OUT / "_precalc_nodedup_v2.npz"))
stack, ic_mat, mono_mat = z["stack"], z["ic_mat"], z["mono_mat"]
SS = {}
for st in STYLES:
    p = pd.read_parquet(L2D / f"score_{st}.parquet")
    p.index = p.index.astype(str)
    SS[st] = p.reindex(index=sigs, columns=codes).to_numpy(dtype="float32")

# 域
dom = pd.read_parquet(L5D / "domains.parquet")
doms = sorted(set(dom.index.get_level_values(0)))
sys.path.insert(0, str(Path(r"D:\Project\AlchemistQuantHub\strategy\panyue\enhancement\style_repro\exploration")))
from data_lib import load_mktinfo, a_share_mask
# 上证50 (000016): 无成分数据源, 按 L5 口径 (成分缺失则全剔) -> 空域
im = pd.read_parquet(RAW / "index_members.parquet")
cons50 = im[im["INDEX_CODE"] == "000016"]
idx50 = {}
for s in sigs:
    c50 = cons50[cons50["DT"] <= s]
    if len(c50) == 0:
        idx50[s] = set()
    else:
        c50 = c50[c50["DT"] == c50["DT"].max()]
        idx50[s] = {str(x) for x in c50["TRADE_CODE"]}
u50 = {}
for s in sigs:
    cset = idx50[s]
    norm = {x.split(".")[0] for x in cset}
    u50[s] = [c for c in codes if str(c).split(".")[0] in norm or c in cset] if cset else []
# 构造 domains50 (sig x codes) 布尔
D50 = np.zeros((len(sigs), nS), bool)
cidx = {c: k for k, c in enumerate(codes)}
for t, s in enumerate(sigs):
    for c in u50[s]:
        if c in cidx:
            D50[t, cidx[c]] = True
dom_arr = {}
for d in doms:
    da = np.zeros((len(sig_eval), nS), bool)
    for i, s in enumerate(sig_eval):
        da[i] = dom.loc[(d, s)].to_numpy()
    dom_arr[d] = da
da50 = np.zeros((len(sig_eval), nS), bool)
for i, s in enumerate(sig_eval):
    da50[i] = D50[pos[s]]
dom_arr["上证50"] = da50
print("域构造", len(dom_arr), f"{time.time()-t0:.0f}s")
open(OUTD / "domains_list.txt", "w", encoding="utf-8").write("\n".join(sorted(dom_arr)))

# 主导风格 (全市场归因, 各域共用)
ix = pd.read_csv(L3D / "index_daily.csv", index_col=0); ix.index = ix.index.astype(str)
ixw = pd.read_csv(L3D / "index_daily.csv", index_col=0, parse_dates=True)
ix_w = (1 + ixw[STYLES].fillna(0)).cumprod().resample("W-FRI").last()
ix_w.index = ix_w.index.strftime("%Y%m%d"); ix_w_ret = ix_w.pct_change()
bench_w = (1 + ixw["bench_000985"].fillna(0)).cumprod().resample("W-FRI").last()
bench_w.index = bench_w.index.strftime("%Y%m%d"); bench_w_ret = bench_w.pct_change()
lead_map = {}
for s in sig_eval:
    win_w = bench_w_ret.reindex(ix_w.index[ix_w.index <= s]).tail(WIN_WEEKS).dropna()
    X = ix_w_ret.reindex(win_w.index).dropna(); y = win_w.reindex(X.index)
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
    chosen = []
    for rr, st2 in singles:
        chosen.append(st2)
        if r2_of([STYLES.index(s3) for s3 in chosen]) >= 0.5:
            break
    lead_map[s] = list(chosen)
print("主导风格", f"{time.time()-t0:.0f}s")

# 价格
mv = pd.read_parquet(L0D / "mv_sig.parquet")
cal = pd.read_csv(L0D / "calendar.csv").dropna(subset=["exit"])
ent = {str(int(r["sig"])): str(int(r["entry"])) for _, r in cal.iterrows()}
exi = {str(int(r["sig"])): str(int(r["exit"])) for _, r in cal.iterrows()}
df = load_mktinfo(cols=("TRADE_CODE", "DT", "N_CLOSE", "ADJFACTOR"))
df = df[a_share_mask(df["TRADE_CODE"])]
df["DT"] = df["DT"].astype(str); df["HFQ"] = df["N_CLOSE"] * df["ADJFACTOR"]
need = set(ent.values()) | set(exi.values())
df = df[df["DT"].isin(need) & df["TRADE_CODE"].isin(set(codes))]
P = {}
for dt, g in df.groupby("DT"):
    v = np.full(nS, np.nan); ci = g["TRADE_CODE"].map(cidx).to_numpy(); ok = ~np.isnan(ci)
    v[ci[ok].astype(int)] = g["HFQ"].to_numpy()[ok]; P[dt] = v
print("价格", f"{time.time()-t0:.0f}s")

def seg_ret_hold(wv, s):
    pe, px = P[ent[s]], P[exi[s]]
    r = np.where(np.isnan(pe) | np.isnan(px) | (pe <= 0), 0.0, px / np.where(pe > 0, pe, 1) - 1.0)
    return float((wv * r).sum())

summary = []
for d in sorted(dom_arr):
    dm_arr = dom_arr[d]
    prev = {"A": None, "B": None}
    rows = []
    for i, s in enumerate(sig_eval):
        if s not in lead_map or s not in ent or s not in exi:
            continue
        ti = pos[s]
        # [修复前视] 前提: ic_mat[k] / mono_mat[k] = 第 k 个月末的因子值 对 其后持有期 (次月首日收盘 → 再下月首日收盘) 的秩相关 / 五分组单调性。
        # 第 t−1 期的持有期要到第 t 个月末之后的首个交易日才了结, 月末 t 时还看不到 → 窗口只能止于 t−2 (共 60 期: t−61..t−2)。
        if ti < 62:
            rows.append({"sig": s, "netA": np.nan, "netB": np.nan}); continue
        lo, hi = ti - 61, ti - 1
        ic_win = ic_mat[lo:hi, :]
        mono_prev = mono_mat[ti - 2]
        with np.errstate(all="ignore"):
            ic_t = np.nanmean(ic_win, axis=0) / (np.nanstd(ic_win, axis=0) / np.sqrt(np.maximum(np.isfinite(ic_win).sum(axis=0), 1)))
        qual = np.isfinite(ic_t) & (np.abs(ic_t) >= 2) & np.isfinite(mono_prev) & (np.abs(mono_prev) >= 0.3)
        sel = [j for j in range(ic_mat.shape[1]) if qual[j]]
        if len(sel) < 5:
            rows.append({"sig": s, "netA": np.nan, "netB": np.nan}); continue
        Sc = ic_mat[lo:hi, sel].T * np.sign(ic_t[sel])[:, None]
        Sc = np.where(np.isnan(Sc), 0.0, Sc)
        mu = Sc.mean(axis=1); Sig = np.cov(Sc, rowvar=True)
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
            p = stack[ti, j]
            comp += np.where(np.isnan(p), 0.0, (p - 0.5)) * ww
        comp /= max(np.sum(np.abs(w)), 1e-9)
        dm = dm_arr[i]
        if dm.sum() < N_STOCK:
            rows.append({"sig": s, "netA": np.nan, "netB": np.nan}); continue
        # 风格池 (域内 top45%)
        p_q = np.zeros(nS, bool)
        for st2 in lead_map[s]:
            scv2 = SS[st2][ti]; valid2 = np.isfinite(scv2) & dm
            if valid2.sum() < 10:
                continue
            thr2 = np.nanquantile(scv2[valid2], 1 - POOL_Q)
            p_q |= valid2 & (scv2 >= thr2)
        if p_q.sum() == 0:
            p_q = dm
        def pick(univ):
            if univ.dtype == bool:
                univ = np.where(univ)[0]
            cs = comp[univ]; ok = np.isfinite(cs); univ = univ[ok]; cs = cs[ok]
            if len(univ) < N_STOCK:
                return None
            order = univ[np.argsort(-cs, kind="stable")]
            wv = np.zeros(nS); wv[order[:N_STOCK]] = 1.0 / N_STOCK
            return wv
        row = {"sig": s}
        for tag, univ in (("A", p_q), ("B", dm)):
            wv = pick(univ)
            if wv is None:
                row[f"net{tag}"] = np.nan; continue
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
            row[f"net{tag}"] = seg_ret_hold(wv, s) - 2 * 0.0015 * turn
        rows.append(row)
    bt = pd.DataFrame(rows).set_index("sig")
    bt.to_csv(OUTD / f"{d}.csv", encoding="utf-8-sig")
    # 域基准 (市值加权)
    bret = {}
    for i, s in enumerate(sig_eval):
        if s not in ent or s not in exi:
            continue
        dm = dm_arr[i]
        w = np.where(dm, mv.loc[s].reindex(codes).to_numpy(), 0.0)
        w = np.nan_to_num(w, nan=0.0)
        if w.sum() <= 0:
            continue
        pe, px = P[ent[s]], P[exi[s]]
        r = np.where(np.isnan(pe) | np.isnan(px) | (pe <= 0), 0.0, px / np.where(pe > 0, pe, 1) - 1.0)
        bret[s] = float((w / w.sum() * r).sum())
    bt["bench"] = bt.index.map(bret)
    out = []
    for name, col in (("风格池增强", "netA"), ("无风格筛选", "netB")):
        m = bt[col].dropna()
        if len(m) < 24:
            out.append({"domain": d, "ver": name, "months": len(m), "ann": np.nan, "ex_pp": np.nan, "sharpe": np.nan, "dd": np.nan}); continue
        both2 = bt[[col, "bench"]].dropna()
        nav = (1 + m).cumprod()
        yrs = len(m) / 12
        ann = nav.iloc[-1] ** (1 / yrs) - 1
        vol = m.std() * np.sqrt(12)
        dd = (nav / nav.cummax() - 1).min()
        logex = float(np.sum(np.log1p(both2[col]) - np.log1p(both2["bench"])))
        out.append({"domain": d, "ver": name, "months": len(m), "ann": f"{ann:+.2%}", "ex_pp": f"{logex/yrs*100:+.2f}", "sharpe": f"{ann/vol:.2f}", "dd": f"{dd:.1%}"})
    summary.extend(out)
    print(f"done {d} {time.time()-t0:.0f}s", flush=True)

pd.DataFrame(summary).to_csv(OUTD / "summary.csv", index=False, encoding="utf-8-sig")
print(pd.DataFrame(summary).to_string(index=False))
print(f"DONE {time.time()-t0:.0f}s")
