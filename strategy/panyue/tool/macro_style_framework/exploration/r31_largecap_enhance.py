"""r31 (SPEC.4.60): 大盘域指数增强 —— 按草案顺序逐步加改动, 每步按事前写定的剖面取值规则与采纳规则取舍。
起点 = 第三十轮「约束优化 · 换手 ≤ 30%」。判定指数: 沪深300 / 中证800; 最终配置另报中证500 / 中证1000。
步骤: ① 市值偏离 ② 大盘专用打分 (与现行合成分各半) ③ 动态风格控制 ④ 自适应个股偏离 ⑤ AI 类打分的三种处理。
不做: 成分外仓位 (用户 2026-11-25 不采用); 双周调仓 (须按 P13 另行征询)。验收口径仍对全收益指数。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r31_largecap_enhance.py"""
from __future__ import annotations

import hashlib
import json
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse
from scipy.optimize import linprog

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_lib as DL  # noqa: E402
import r17_lib as RL  # noqa: E402
import r17_sel as SEL  # noqa: E402
from port_lib import L  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r31" / "results"; OUT.mkdir(parents=True, exist_ok=True)
CACHE = PL.ROUNDS / "r31" / "cache"; (CACHE / "paths").mkdir(parents=True, exist_ok=True)
IDX = {"沪深300": "H00300.INDX", "中证800": "H00906.INDX", "中证500": "H00905.INDX", "中证1000": "H00852.INDX"}
WMAT = {"沪深300": "gild_cn_eq_stock_universe_1d_hs300_weight", "中证500": "gild_cn_eq_stock_universe_1d_csi500_weight",
        "中证1000": "gild_cn_eq_stock_universe_1d_csi1000_weight", "中证800": "gild_cn_eq_stock_universe_1d_csi800_weight"}
JUDGE, EXTRA = ["沪深300", "中证800"], ["中证500", "中证1000"]
SN = [CN[s] for s in STY]; DIMS = SN + ["对数市值"]
T0, TR, T, n, sig, E, RET, MV, C = DL.T0, DL.TR, DL.T, DL.n, DL.sig, DL.E, DL.RET, DL.MV, DL.C
H2 = RL.H2; per = sig[T0:TR]
DEV_STK, DEV_IND, DEV_STY, TURN_CAP = 0.01, 0.03, 0.3, 0.30           # 第三十轮的约束
LEVELS = [0.003, 0.004, 0.005, 0.006, 0.007, 0.008, 0.009, 0.010]      # 自适应个股偏离档
TOL, SPIKE = 0.3, 0.6                                                  # 剖面取值规则的容差与尖峰门槛 (t 值)

# ── 暴露: 五风格得分 (缺失按 0) + 对数流通市值 (全市场截面标准化); 同第三十轮 ──
lmv = np.log(np.where(MV > 0, MV, np.nan))
Z = np.zeros((T, n))
for _t in range(T):
    _u = DL.U[_t] & ~np.isnan(lmv[_t])
    if _u.sum() > 50:
        Z[_t] = np.nan_to_num((lmv[_t] - lmv[_t, _u].mean()) / lmv[_t, _u].std())
F = np.concatenate([DL.SZ, Z[:, :, None]], axis=2).astype(np.float64)       # T × n × 6

# ── 全收益指数的持有期收益 ──
_px = L._mat(DL.a, "ricequant_cn_eq_index_quote_1d_close")[list(IDX.values())].ffill()
IRET = {nm: pd.Series(_px[c].reindex(C.P["exit"]).values / _px[c].reindex(C.P["entry"]).values - 1, index=sig) for nm, c in IDX.items()}

# ── 指数官方成份权重 (月末, 信号日及以前最近一期) ──
IW = {}
for _nm, _mn in WMAT.items():
    _wm = DL.a.get_matrix(_mn); _wm.index = _wm.index.get_level_values(0)
    _pos = np.searchsorted(_wm.index.values, sig.values, side="right") - 1
    _sub = _wm.reindex(columns=DL.cols).fillna(0.0).values / 100.0
    IW[_nm] = np.stack([_sub[p] if p >= 0 else np.zeros(n) for p in _pos])

# ── 日收益 (自适应个股偏离回算跟踪误差用) ──
DAYS = E.days
DRET = np.vstack([np.full((1, n), np.nan), E.px[1:] / E.px[:-1] - 1])
SIGPOS = np.searchsorted(DAYS.values, sig.values)


def bench_w(t: int, nm: str):
    idx = np.flatnonzero(IW[nm][t] > 0)
    w = IW[nm][t, idx]
    return idx, w / w.sum()


# ─────────────────────────────────────────────────────────── 打分
AI = DL.ai_mask()
CLS = {"profit": "盈利", "growth": "成长", "value": "估值", "sentiment": "预期", "momentum": "动量"}
SHORT_MOM = {"momentum_1m", "momentum_2m", "umr_1m", "umr_2m"}
LC_CAPS = {"30%": 0.30, "50%": 0.50, "不设": None}


def _raw(FA, fsel, fw, t, idx):
    if len(fsel) == 0:
        return np.zeros(len(idx))
    R = FA.R[fsel, t][:, idx].astype(np.float32); ok = ~np.isnan(R)
    return (np.where(ok, R - 0.5, 0.0) * fw[:, None]).sum(axis=0) / np.abs(fw).sum()


def _ai_cap(fsel, fw, cap=0.5):
    a = AI[fsel]; A, N = np.abs(fw[a]).sum(), np.abs(fw[~a]).sum()
    if A + N == 0 or A / (A + N) <= cap or N == 0:
        return fw, (A / (A + N) if A + N > 0 else np.nan)
    w = fw.copy(); w[a] *= N / A * cap / (1 - cap)
    return w, A / (A + N)


def _cap_classes(w, cls, cap):
    """同类合计权重上限; 放不下 (类数 × 上限 < 1) 时各类等分。w ≥ 0。"""
    w = w / w.sum()
    if cap is None:
        return w
    u = np.unique(cls[w > 0])
    if len(u) * cap < 1:
        cap = 1.0 / len(u)
    fixed = np.zeros(len(w), dtype=bool)
    for _ in range(20):
        s = pd.Series(w).groupby(cls).sum()
        over = [k for k in s.index if s[k] > cap + 1e-12]
        if not over:
            break
        for k in over:
            m = cls == k; w[m] *= cap / s[k]; fixed |= m
        free = ~fixed
        rest = 1 - w[fixed].sum()
        if w[free].sum() > 0:
            w[free] *= rest / w[free].sum()
    return w / w.sum()


def scores(nm: str) -> dict:
    """各月成分股上的原始打分 (未去暴露): 现行 / AI 上限 50% / 不用 AI / 大盘专用 (三种类别上限)。"""
    f = CACHE / f"scores_{nm}.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    t0 = time.time(); mask = DL.DOMAINS[nm]
    d = DL.build_domain_v2(nm, mask); FA = DL.factors()
    ICD = FA.domain_ic(mask, RET, min_n=60)
    cat = FA.meta["category"].values
    lc_cand = ~AI & np.isin(cat, list(CLS)) & ~np.isin(FA.codes, list(SHORT_MOM))
    cls = np.array([CLS.get(c, "") for c in cat])
    raw = {k: {} for k in ["现行", "AI上限50%", "不用AI"] + [f"大盘·{c}" for c in LC_CAPS]}
    info = []
    for t in range(T0, TR):
        if t not in d["sets"]:
            continue
        idx, _ = bench_w(t, nm)
        fsel, fw = d["sets"][t]["域内选"]
        raw["现行"][t] = _raw(FA, fsel, fw, t, idx)
        fw2, ai_share = _ai_cap(fsel, fw)
        raw["AI上限50%"][t] = _raw(FA, fsel, fw2, t, idx)
        fD = SEL.a7_pure(ICD, t, ~AI)
        if len(fD[0]) < DL.NFAC:                                   # 同 build_domain_v2: 域内不足 40 个回退全 A
            fD = SEL.a7_pure(DL.IC_ALL, t, ~AI)
        raw["不用AI"][t] = _raw(FA, fD[0], fD[1], t, idx)
        # 大盘专用打分
        ts = SEL.tstat(ICD, t); dirn = np.sign(np.nan_to_num(ts))
        x12 = SEL.win(ICD, t, 12); cnt = (~np.isnan(x12)).sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            ir = dirn * np.nanmean(x12, axis=1) / np.nanstd(x12, axis=1, ddof=1)
        ok = lc_cand & (np.abs(np.nan_to_num(ts)) >= 2) & (cnt >= 10) & (np.nan_to_num(ir) > 0)
        fl = np.flatnonzero(ok)
        rec = {"t": t, "现行·AI类权重占比": ai_share, "大盘专用·因子数": len(fl), "不用AI·因子数": len(fD[0])}
        for c, cap in LC_CAPS.items():
            if len(fl) == 0:
                raw[f"大盘·{c}"][t] = np.zeros(len(idx)); continue
            w = _cap_classes(ir[fl].copy(), cls[fl], cap)
            raw[f"大盘·{c}"][t] = _raw(FA, fl, w * dirn[fl], t, idx)
            if c == "30%":
                rec |= {f"类别占比·{k}": float(w[cls[fl] == k].sum()) for k in CLS.values()}
        info.append(rec)
        if (t - T0) % 36 == 0:
            print(f"  [打分 {nm}] {sig[t].date()}  {time.time() - t0:.0f}s", flush=True)
    out = {"raw": raw, "info": pd.DataFrame(info).set_index("t")}
    f.write_bytes(pickle.dumps(out, protocol=4))
    print(f"[打分 {nm}] 完成 {time.time() - t0:.0f}s", flush=True)
    return out


def _neutral(x, t, idx):
    ic_ = DL.ind[t, idx]; u = np.unique(ic_)
    X = np.column_stack([np.ones(len(idx)), np.log(MV[t, idx]), DL.SZ[t, idx]] + [(ic_ == c).astype(float) for c in u[1:]])
    r = x - X @ (np.linalg.pinv(X) @ x)
    return r / r.std() if r.std() > 0 else r


def _z(x):
    s = x.std()
    return (x - x.mean()) / s if s > 0 else x - x.mean()


def compose(S: dict, comp: str, lc: str | None, neutral: bool, t: int, idx) -> np.ndarray:
    """comp: 现行 / AI上限50% / 不用AI; lc: 大盘专用的类别上限 (None = 不用); neutral: 是否事后去暴露。"""
    f = (lambda x: _neutral(x, t, idx)) if neutral else _z
    a = f(np.nan_to_num(S["raw"][comp][t]))
    if lc is None:
        return a
    b = f(np.nan_to_num(S["raw"][f"大盘·{lc}"][t]))
    return _z(0.5 * a + 0.5 * b)


# ─────────────────────────────────────────────────────────── 动态风格控制
def style_hot() -> dict:
    """六个暴露维度的日度多空收益 → 每月末「近 63 日波动名次」与「近 21 日波动突增」。"""
    f = CACHE / "style_hot.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    LS = {}
    for k, dn in enumerate(DIMS):
        top, bot = [], []
        for t in range(T):
            raw = DL.SV[STY[k]][t] if k < 5 else np.where(np.isnan(lmv[t]), np.nan, Z[t])
            ok = np.flatnonzero(DL.U[t] & ~np.isnan(raw))
            if len(ok) < 100:
                top.append(ok[:0]); bot.append(ok[:0]); continue
            o = ok[np.argsort(raw[ok], kind="stable")]; q = int(len(o) * 0.3)
            top.append(o[-q:]); bot.append(o[:q])
        with np.errstate(all="ignore"):
            LS[dn] = E.index(top, "equal") - E.index(bot, "equal")
    LS = pd.DataFrame(LS)
    v63 = LS.rolling(63, min_periods=50).std() * np.sqrt(252)
    v21 = LS.rolling(21, min_periods=18).std() * np.sqrt(252)
    mu, sd = v21.shift(1).rolling(63, min_periods=50).mean(), v21.shift(1).rolling(63, min_periods=50).std()
    pos = np.searchsorted(LS.index.values, sig.values, side="right") - 1             # 信号日及以前最近一天
    ok = (pos >= 0)[:, None]
    V63 = np.where(ok, v63.values[pos], np.nan); SURGE = np.where(ok, (v21.values > mu.values + sd.values)[pos], False)
    RANK = pd.DataFrame(V63).rank(axis=1, ascending=False).values
    out = {"ls": LS, "v63": pd.DataFrame(V63, index=sig, columns=DIMS), "surge": pd.DataFrame(SURGE, index=sig, columns=DIMS),
           "rank": pd.DataFrame(RANK, index=sig, columns=DIMS)}
    f.write_bytes(pickle.dumps(out, protocol=4))
    return out


def hot_mask(H: dict, K: int) -> np.ndarray:
    return (H["surge"].values | (H["rank"].values <= K))


# ─────────────────────────────────────────────────────────── 优化器
def solve(score, bw, G, Fm, dv, dev_stk, prev=None, out_w=0.0, cap=None):
    """max score·w; 个股 |w − bw| ≤ dev_stk、w ≥ 0、Σw = 1、行业 |G'(w − bw)| ≤ 3 点、暴露 |F'(w − bw)| ≤ dv (逐维)、换手 Σ|w − prev| + out_w ≤ 2 × cap。"""
    m = len(score)
    lo, hi = np.maximum(0.0, bw - dev_stk), bw + dev_stk
    gb, fb = G.T @ bw, Fm.T @ bw
    A = np.vstack([G.T, -G.T, Fm.T, -Fm.T]); b = np.concatenate([DEV_IND + gb, DEV_IND - gb, dv + fb, dv - fb])
    if cap is None:
        r = linprog(-score, A_ub=A, b_ub=b, A_eq=np.ones((1, m)), b_eq=[1.0], bounds=np.column_stack([lo, hi]), method="highs")
        return (r.x if r.status == 0 else None)
    I = sparse.identity(m, format="csr"); Zm = sparse.csr_matrix((A.shape[0], m))
    A2 = sparse.vstack([sparse.hstack([sparse.csr_matrix(A), Zm]), sparse.hstack([I, -I]), sparse.hstack([-I, -I]),
                        sparse.hstack([sparse.csr_matrix((1, m)), sparse.csr_matrix(np.ones((1, m)))])], format="csr")
    b2 = np.concatenate([b, prev, -prev, [2 * cap - out_w]])
    Aeq = sparse.hstack([sparse.csr_matrix(np.ones((1, m))), sparse.csr_matrix((1, m))], format="csr")
    bnd = np.vstack([np.column_stack([lo, hi]), np.column_stack([np.zeros(m), np.full(m, np.inf)])])
    r = linprog(np.concatenate([-score, np.zeros(m)]), A_ub=A2, b_ub=b2, A_eq=Aeq, b_eq=[1.0], bounds=bnd, method="highs")
    return (r.x[:m] if r.status == 0 else None)


def _te(w, bw, idx, t) -> float:
    p = SIGPOS[t]; R = np.nan_to_num(DRET[p - 62:p + 1][:, idx])
    return float((R @ (w - bw)).std() * np.sqrt(252))


def run_net(W: np.ndarray) -> pd.DataFrame:
    W = W.copy(); W[:T0] = 0; W[TR:] = 0
    return C.run(W, T0).iloc[:TR - T0]


def path(nm: str, cfg: dict) -> dict:
    """cfg: comp (现行 / AI上限50% / 不用AI), lc (None / 类别上限), neutral, size_dev, dynK (None = 不用), te (None = 不用)。"""
    key = json.dumps({"nm": nm} | cfg, ensure_ascii=False, sort_keys=True)
    f = CACHE / "paths" / (hashlib.md5(key.encode()).hexdigest()[:16] + ".pkl")
    if f.exists():
        return pickle.loads(f.read_bytes())
    t0 = time.time(); S = scores(nm); Hm = hot_mask(style_hot(), cfg["dynK"]) if cfg["dynK"] is not None else None
    W = np.zeros((T, n)); fallback, lv, nhot = 0, {}, {}
    for t in range(T0, TR):
        if t not in S["raw"]["现行"]:
            continue
        idx, bw = bench_w(t, nm)
        sc = compose(S, cfg["comp"], cfg["lc"], cfg["neutral"], t, idx)
        ic_ = DL.ind[t, idx]; G = np.column_stack([(ic_ == c).astype(float) for c in np.unique(ic_)]); Fm = F[t, idx]
        dv = np.array([DEV_STY] * 5 + [cfg["size_dev"]])
        if Hm is not None:
            dv = np.where(Hm[t], 0.0, dv); nhot[sig[t]] = [DIMS[i] for i in np.flatnonzero(Hm[t])]
        prev, out_w = None, 0.0
        if t > T0 and W[t - 1].sum() > 0:
            dft = W[t - 1] * (1 + np.nan_to_num(RET[t - 1])); dft = dft / dft.sum()
            prev, out_w = dft[idx], float(dft.sum() - dft[idx].sum())
        levels = [DEV_STK] if cfg["te"] is None else LEVELS[::-1]
        w = None
        for L_ in levels:                                          # 自适应: 从大档往小档, 第一个不超过目标的档
            x = solve(sc, bw, G, Fm, dv, L_, prev, out_w, TURN_CAP) if prev is not None else None
            if x is None:
                if prev is not None:
                    fallback += 1
                x = solve(sc, bw, G, Fm, dv, L_)
            if x is None:
                continue
            w = x
            if cfg["te"] is None or _te(x, bw, idx, t) <= cfg["te"]:
                lv[sig[t]] = L_; break
        else:
            lv[sig[t]] = levels[-1]
        if w is None:
            w = bw.copy(); fallback += 1
        w = np.clip(w, 0, None); W[t, idx] = w / w.sum()
    res = run_net(W)
    out = {"cfg": cfg, "net": res["net"], "turn": res["turn"], "W": W[T0:TR].astype(np.float32), "fallback": fallback,
           "level": pd.Series(lv), "hot": nhot, "secs": time.time() - t0}
    f.write_bytes(pickle.dumps(out, protocol=4))
    print(f"    [{nm}] {key}  {out['secs']:.0f}s  回退 {fallback}", flush=True)
    return out


# ─────────────────────────────────────────────────────────── 评价与取舍
def metrics(nm: str, net: pd.Series) -> dict:
    bm = IRET[nm].reindex(per)
    m, _ = RL.rel_metrics(net, bm)
    h1, _ = RL.rel_metrics(net[net.index < H2], bm); h2, _ = RL.rel_metrics(net[net.index >= H2], bm)
    return {"年化超额%": m["年化相对%"], "跟踪误差%": m["跟踪误差%"], "信息比率": m["信息比率"], "t值": m["信息比率"] * np.sqrt(m["月数"] / 12),
            "相对最大回撤%": m["相对最大回撤%"], "月胜率%": m["月度跑赢%"], "直线拟合优度": m["直线拟合优度"], "跑输的年份": m["跑输的年份"],
            "通过验收": bool(m["相对最大回撤%"] >= -10 and m["月度跑赢%"] >= 70 and m["直线拟合优度"] >= 0.90 and m["跑输的年份"] == 0),
            "前段信息比率": h1["信息比率"], "后段信息比率": h2["信息比率"], "前段年化超额%": h1["年化相对%"], "后段年化超额%": h2["年化相对%"]}


ROWS: list = []


def evaluate(step: str, label: str, cfg: dict, names=JUDGE) -> dict:
    out = {}
    for nm in names:
        p = path(nm, cfg); m = metrics(nm, p["net"])
        m["月均单边换手%"] = float(p["turn"].iloc[1:].mean() * 100); m["换手回退次数"] = p["fallback"]
        ROWS.append({"步骤": step, "方案": label, "指数": nm} | m | {"配置": json.dumps(cfg, ensure_ascii=False)})
        out[nm] = m
    return out


def avg(r: dict, k: str) -> float:
    return float(np.mean([r[nm][k] for nm in JUDGE]))


def profile_pick(values: list, res: list, loosest) -> tuple:
    """剖面取值规则 (SPEC.4.60)。res[i] = evaluate 结果; 看两个指数平均 t 值。"""
    tv = np.array([avg(r, "t值") for r in res]); best = tv.max(); ins = tv >= best - TOL
    segs, cur = [], []
    for i, x in enumerate(ins):
        if x:
            cur.append(i)
        elif cur:
            segs.append(cur); cur = []
    if cur:
        segs.append(cur)
    if ins.all():
        return loosest, "平", tv
    if len(segs) > 1:
        return loosest, "零散", tv
    sg = segs[0]
    if len(sg) == 1 and 0 < sg[0] < len(tv) - 1 and all(best - tv[j] >= SPIKE for j in (sg[0] - 1, sg[0] + 1)):
        return loosest, "尖峰", tv
    if sg[0] == 0 or sg[-1] == len(tv) - 1:
        return values[0 if sg[0] == 0 else len(tv) - 1], "单调取端", tv
    return values[sg[int(np.argmax(tv[sg]))]], "单峰或平台, 取段内最高", tv


def adopt(new: dict, cur: dict) -> tuple[bool, str]:
    a = all(new[nm]["信息比率"] >= cur[nm]["信息比率"] for nm in JUDGE) and avg(new, "信息比率") > avg(cur, "信息比率")
    b = avg(new, "前段信息比率") >= avg(cur, "前段信息比率") and avg(new, "后段信息比率") >= avg(cur, "后段信息比率")
    why = (f"信息比率 沪深300 {cur['沪深300']['信息比率']:.2f}→{new['沪深300']['信息比率']:.2f}, 中证800 {cur['中证800']['信息比率']:.2f}→{new['中证800']['信息比率']:.2f}; "
           f"前段平均 {avg(cur, '前段信息比率'):.2f}→{avg(new, '前段信息比率'):.2f}, 后段平均 {avg(cur, '后段信息比率'):.2f}→{avg(new, '后段信息比率'):.2f}")
    return a and b, why


def main():
    LOG = {}
    for nm in JUDGE + EXTRA:
        scores(nm)
    style_hot()
    state = {"comp": "现行", "lc": None, "neutral": True, "size_dev": DEV_STY, "dynK": None, "te": None}
    cur = evaluate("起点", "第三十轮约束优化·换手≤30%", state)
    # 与第三十轮的一致性
    chk = {}
    for nm in JUDGE + EXTRA:
        o = pickle.loads((PL.ROUNDS / "r30" / "cache" / f"v3_{nm}.pkl").read_bytes())["net"]["约束优化·换手≤30%"]
        p = path(nm, state)["net"]
        chk[nm] = {"逐月净收益最大差 (百分点)": float((p - o).abs().max() * 100), "相关系数": float(np.corrcoef(p.values, o.values)[0, 1]),
                   "年化超额差 (百分点)": metrics(nm, p)["年化超额%"] - metrics(nm, o)["年化超额%"]}
    LOG["与第三十轮的一致性"] = chk; print(json.dumps(chk, ensure_ascii=False, indent=1))

    def step(name, param, values, make, loosest):
        nonlocal state, cur
        res = [evaluate(name, f"{param}={v}", make(v)) for v in values]
        pick, kind, tv = profile_pick(values, res, loosest)
        rec = {"剖面": dict(zip([str(v) for v in values], np.round(tv, 2).tolist())), "剖面判定": kind, "取值": pick}
        cand = make(pick)
        if cand == state:
            rec |= {"采纳": False, "理由": "取值即现状"}
        else:
            new = res[values.index(pick)]
            ok, why = adopt(new, cur); rec |= {"采纳": ok, "理由": why}
            if ok:
                state, cur = cand, new
        LOG[name] = rec; print(f"== {name}: {json.dumps(rec, ensure_ascii=False, default=str)}", flush=True)

    step("① 市值偏离", "市值偏离上限", [0.05, 0.1, 0.2, 0.3], lambda v: state | {"size_dev": v}, 0.3)
    step("② 大盘专用打分", "类别上限", list(LC_CAPS), lambda v: state | {"lc": v}, "不设")
    step("③ 动态风格控制", "排名前K", [0, 1, 2, 3], lambda v: state | {"dynK": v}, 0)
    step("④ 自适应个股偏离", "目标跟踪误差", [0.025, 0.03, 0.035, 0.04, 0.05], lambda v: state | {"te": v}, 0.05)
    # ⑤ AI 类打分
    opts = {"(a) 不做事后去暴露": state | {"neutral": False}, "(b) AI类上限50%": state | {"comp": "AI上限50%"}, "(c) 不用AI类": state | {"comp": "不用AI"}}
    rr = {k: evaluate("⑤ AI 类打分", k, v) for k, v in opts.items()}
    ok = {k: adopt(rr[k], cur) for k in opts}
    LOG["⑤ AI 类打分"] = {k: {"通过": ok[k][0], "理由": ok[k][1], "平均t值": avg(rr[k], "t值")} for k in opts}
    bc = [k for k in ("(b) AI类上限50%", "(c) 不用AI类") if ok[k][0]]
    bc = max(bc, key=lambda k: avg(rr[k], "t值")) if bc else None
    a_ok = ok["(a) 不做事后去暴露"][0]
    if a_ok and bc:
        combo = opts[bc] | {"neutral": False}; rc = evaluate("⑤ AI 类打分", f"(a)+{bc[:3]}", combo); okc = adopt(rc, cur)
        LOG["⑤ AI 类打分"]["组合"] = {"通过": okc[0], "理由": okc[1]}
        if okc[0]:
            state, cur = combo, rc
        else:
            k = max(["(a) 不做事后去暴露", bc], key=lambda x: avg(rr[x], "t值")); state, cur = opts[k], rr[k]
    elif a_ok or bc:
        k = "(a) 不做事后去暴露" if a_ok else bc; state, cur = opts[k], rr[k]
    LOG["⑤ AI 类打分"]["采纳后的配置"] = state; print("== ⑤", json.dumps(LOG["⑤ AI 类打分"], ensure_ascii=False, default=str), flush=True)
    LOG["最终配置"] = state
    base = {"comp": "现行", "lc": None, "neutral": True, "size_dev": DEV_STY, "dynK": None, "te": None}
    evaluate("最终 · 其他指数", "起点", base, EXTRA); evaluate("最终 · 其他指数", "最终配置", state, EXTRA)
    for c in LC_CAPS:                                                   # 诊断: 只用大盘专用打分 (不参与取舍)
        evaluate("诊断", f"只用大盘专用打分·上限{c}", state | {"comp": f"大盘·{c}", "lc": None})
    S_ = pd.DataFrame(ROWS); S_.round(4).to_csv(OUT / "steps.csv", index=False, encoding="utf-8")
    (OUT / "r31_decisions.json").write_text(json.dumps(LOG, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
    print(S_[["步骤", "方案", "指数", "年化超额%", "跟踪误差%", "信息比率", "t值", "相对最大回撤%", "月胜率%", "直线拟合优度", "跑输的年份", "通过验收", "前段信息比率", "后段信息比率", "月均单边换手%"]].round(2).to_string())
    print("DONE")


if __name__ == "__main__":
    main()
