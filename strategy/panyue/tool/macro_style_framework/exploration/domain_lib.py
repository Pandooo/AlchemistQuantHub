"""投资域的公共部件 (总课题 SPEC.4.43), r22 (域内因子增强) 与 r23 (头部基金的域内复现) 共用。
  1. 从基金的业绩基准与投资范围原文拆出投资域 (18 个: 宽基 6、板块 2、主题 10)。
  2. 各域的成分 (月 × 股票)。
  3. 每个域: 因子在域内评估与选择 (最大化信息比率配权), 合成分域内去行业、市值、风格;
     域内风格组合 (风格得分最高的 N 只)、域内风格增强 (风格范围里合成分最高的 N 只)、域内因子组合 (合成分最高的 N 只)、域基准 (流通市值加权)。
     N 按域的规模取 30 / 50 / 100, 等权, 换手缓冲 0.25。结果按域缓存。
用法 (建全部域的缓存): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/domain_lib.py"""
from __future__ import annotations

import pickle
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r17_lib as RL  # noqa: E402
import r17_sel as SEL  # noqa: E402
from r17_lib import CN, EL, PL, STY  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

CACHE = PL.ROUNDS / "r22" / "cache"
CACHE.mkdir(parents=True, exist_ok=True)
BUF, NFAC = 0.25, 40

# ---------------------------------------------------------------- 1. 基金 → 投资域
SW_SETS = {"科技": [801080, 801750, 801770, 801760], "医药": [801150], "消费": [801120, 801110, 801200, 801210, 801980, 801130, 801140, 801010], "新能源": [801730, 801970, 801160],
           "制造": [801890, 801730, 801740, 801880], "资源周期": [801050, 801950, 801960, 801040, 801030, 801710], "军工": [801740], "金融地产": [801780, 801790, 801180]}
SW_SETS["新兴产业"] = SW_SETS["科技"] + SW_SETS["医药"] + [801730, 801890, 801740, 801880]
#: 主题关键词 → 主题域 (按顺序匹配; 「新能源」要排在「资源」之前, 「高端装备 / 制造」排在「科技」之后)
THEME_RULES = [(r"医药|医疗|健康|生物|创新药|卫生", "医药"), (r"新能源|低碳|碳中和|环保|光伏|绿色|清洁能源|环境", "新能源"), (r"军工|国防", "军工"), (r"金融|地产|银行|证券|保险", "金融地产"),
               (r"红利|高股息|股息", "红利"), (r"消费|食品|饮料|品质生活|内需|农业|服务业|白酒|家电|旅游", "消费"),
               (r"科技|科创|TMT|数字|信息|半导体|集成电路|芯片|人工智能|互联网|电子|计算机|通信|传媒|软件|云计算|5G|物联网|智能驾驶", "科技"),
               (r"高端装备|先进制造|高端制造|智能制造|装备|制造|工业|专精特新|机器人|机械", "制造"), (r"资源|周期|有色|煤炭|能源|材料|化工|钢铁|黄金", "资源周期"), (r"战略新兴|新兴产业|新兴", "新兴产业")]
BROAD_RULES = [(r"沪深300|沪深三百", "沪深300"), (r"中证800|中证700|中证A500|A600|中证200", "中证800"), (r"中证500|小盘500", "中证500"), (r"中证1000", "中证1000"), (r"中证2000|国证2000", "中证2000"),
               (r"创业板|创业", "创业板"), (r"科创板|科创", "科创板"), (r"上证50|上证180|中证100|深证100|巨潮100", "沪深300")]
_BOND = re.compile(r"债|存款|利率|货币|票据|同业存单|回购|通胀|CPI|年化|绝对|/年|^$")
_HK = re.compile(r"恒生|港股|香港|HK|标普|纳斯达克|MSCI|明晟(?!中国A)|富时(?!中国A)")
_TH = re.compile(r"投资于([^，。；,;]{2,40}?)(?:主题|相关|产业|行业|领域)[^。；]{0,60}?不低于[^。；]{0,30}?80%")


def parse_benchmark(text) -> list[tuple[str, float | None, str]]:
    """业绩基准原文 → [(成分名称, 权重%, 类别 eq / hk / bond)]。"""
    t = str(text).replace("＋", "+").replace("×", "*").replace("＊", "*").replace("％", "%").replace(" ", "").replace("　", "")
    out = []
    for term in re.split(r"\+", t):
        m = re.search(r"(\d+(?:\.\d+)?)%", term)
        nm = re.sub(r"\d+(?:\.\d+)?%", "", term)
        nm = re.sub(r"[\*（）\(\)]|收益率|同期|税后|人民币|使用估值汇率折算|经汇率调整后?的?|全收益", "", nm).strip(" 。;；,，")
        out.append((nm, float(m.group(1)) if m else None, "bond" if _BOND.search(nm) else ("hk" if _HK.search(nm) else "eq")))
    return out


def _match(rules, text):
    for pat, dom in rules:
        if re.search(pat, text):
            return dom
    return None


def fund_domain(benchmark, investfield) -> dict:
    """返回 {域, 依据, 主指数, 主指数权重, 港股权重, 主题句}。先主题、后宽基、都没有则全市场。"""
    ps = parse_benchmark(benchmark)
    eq = [x for x in ps if x[2] == "eq"]
    main = max(eq, key=lambda x: (x[1] if x[1] is not None else (100.0 if len(ps) == 1 else 0.0))) if eq else None
    mname = main[0] if main else ""
    m = _TH.search(str(investfield).replace(" ", "").replace("\n", ""))
    phrase = m.group(1) if m else ""
    rec = {"主指数": mname, "主指数权重": main[1] if main else None, "港股权重": float(sum((x[1] or 0) for x in ps if x[2] == "hk")), "主题句": phrase}
    th = _match(THEME_RULES, phrase) if phrase else None
    if th:
        return rec | {"域": th, "依据": "投资范围里的主题句"}
    broad = _match(BROAD_RULES, mname)
    th2 = _match(THEME_RULES, mname) if mname and not broad else None
    if th2:
        return rec | {"域": th2, "依据": "基准的主指数是主题指数"}
    if broad:
        return rec | {"域": broad, "依据": "基准的主指数"}
    return rec | {"域": "全市场", "依据": "基准里没有可对应的 A 股指数" if not mname else "基准的主指数归不到已有的域"}


# ---------------------------------------------------------------- 2. 上下文与各域的成分
C = PL.Ctx(); a = MatrixAdapter()
_FA = None


def factors():
    """因子月末排序分位缓存, 用到时再装载。"""
    global _FA
    if _FA is None:
        _FA = EL.Factors()
    return _FA

TS, TR = RL.cut_index(C.sig)
T0, sig, cols, n, T, U, MV, RET, E = RL.T0, C.sig, C.cols, C.n, C.T, C.U, C.MV, C.RET, C.E
ind = np.nan_to_num(C.P["ind"].values, nan=-1).astype(int)
SV = {s: C.S5[s].values.astype(float) for s in STY}
SZ = np.stack([np.nan_to_num(SV[s]) for s in STY], axis=2)
IC_ALL = np.load(PL.ROUNDS / "r17" / "results" / "factor_monthly.npz")["IC"]


def _member(gild, rq=None):
    m = a.get_matrix(f"gild_cn_eq_stock_universe_1d_{gild}_member")
    if m.index.nlevels > 1:
        m = m.droplevel([x for x in m.index.names if x != m.index.names[-1]])
    if rq:
        try:
            e = a.get_matrix(f"ricequant_cn_eq_stock_universe_1d_index_{rq}_xshg_member")
            if e.index.nlevels > 1:
                e = e.droplevel([x for x in e.index.names if x != e.index.names[-1]])
            m = pd.concat([m, e.loc[e.index > m.index.max()]]).sort_index()
        except Exception:  # noqa: BLE001
            pass
    return (PL.L._at(m.reindex(columns=cols), sig, cols, 5).fillna(0).values > 0) & U


def build_domains() -> dict[str, np.ndarray]:
    f = CACHE / "domains.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    D = {"沪深300": _member("hs300", "000300"), "中证500": _member("csi500", "000905"), "中证1000": _member("csi1000", "000852")}
    D["中证800"] = D["沪深300"] | D["中证500"]
    real = _member("csi2000")
    rest = U & ~D["中证800"] & ~D["中证1000"]; proxy = np.zeros_like(U)
    for t in range(T):
        idx = np.flatnonzero(rest[t]); proxy[t, idx[np.argsort(-MV[t, idx], kind="stable")[:2000]]] = True
    D["中证2000"] = np.where((real.sum(axis=1) >= 1500)[:, None], real, proxy)      # 指数发布以前用近似
    D["全市场"] = U.copy()
    code = np.array([str(c) for c in cols])
    D["创业板"] = U & np.array([c.startswith(("300", "301")) for c in code])[None, :]
    D["科创板"] = U & np.array([c.startswith(("688", "689")) for c in code])[None, :]
    for k, v in SW_SETS.items():
        D[k] = U & np.isin(ind, v)
    dy = C.P["D"]["L1"].where(C.P["univ"])
    D["红利"] = (dy.ge(dy.quantile(0.80, axis=1), axis=0) & C.P["univ"]).values
    f.write_bytes(pickle.dumps(D, protocol=4))
    return D


def n_hold(mask) -> tuple[int, float]:
    sz = mask[T0:TR].sum(axis=1); m = float(sz[sz > 0].mean()) if (sz > 0).any() else 0.0
    return (30 if m <= 350 else 50 if m <= 900 else 100), m


# ---------------------------------------------------------------- 3. 一个域的全部组合
def _buffered(score, cand, N, held):
    """cand 里按 score 取 N 只; 已持有且名次仍在 N × (1 + 缓冲) 以内的继续持有。score / held 都对齐到 cand。"""
    ok = ~np.isnan(score)
    c, sc, h = cand[ok], score[ok], held[ok]
    if len(c) <= N:
        return c
    rk = np.empty(len(c)); rk[np.argsort(-sc, kind="stable")] = np.arange(1, len(c) + 1)
    stay = h & (rk <= N * (1 + BUF))
    pri = np.where(stay, -1.0, rk)
    return c[np.argsort(pri, kind="stable")[:N]]


def build_domain(name: str, mask: np.ndarray) -> dict:
    f = CACHE / f"domain_{name}.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    N, msize = n_hold(mask)
    FA = factors()
    ICD = IC_ALL if name == "全市场" else FA.domain_ic(mask, RET, min_n=60)
    Wb = {s: np.zeros((T, n), dtype=np.float32) for s in STY}; We = {s: np.zeros((T, n), dtype=np.float32) for s in STY}
    Wa, Wm = np.zeros((T, n), dtype=np.float32), np.zeros((T, n), dtype=np.float32)
    base_picks = {s: [] for s in STY}; held_e = {s: np.zeros(n, dtype=bool) for s in STY}; held_a = np.zeros(n, dtype=bool)
    ic, fb, nsel = {}, {}, {}
    for t in range(T):
        idx = np.flatnonzero(mask[t])
        valid = len(idx) >= 2 * N
        if valid:
            mv = MV[t, idx]; Wm[t, idx] = mv / mv.sum()
        for s in STY:                                                                # 域内风格组合: 风格得分最高的 N 只 (全程都有, 供日收益)
            sc = SV[s][t, idx] if valid else np.array([])
            p = idx[np.argsort(np.where(np.isnan(sc), -np.inf, sc), kind="stable")[-N:]] if valid and (~np.isnan(sc)).sum() >= N else np.array([], dtype=int)
            base_picks[s].append(p)
            if len(p):
                Wb[s][t, p] = 1 / len(p)
        if not valid or t < T0 or t >= TS:
            continue
        fsel, w = SEL.a7_pure(ICD, t); fb[t] = False
        if len(fsel) < NFAC:                                                         # 域内历史不足 → 退回全市场的评估
            fsel, w = SEL.a7_pure(IC_ALL, t); fb[t] = True
        nsel[t] = len(fsel)
        if len(fsel) == 0:
            continue
        R = FA.R[fsel, t][:, idx].astype(np.float32); okf = ~np.isnan(R)
        raw = (np.where(okf, R - 0.5, 0.0) * w[:, None]).sum(axis=0) / np.abs(w).sum()
        X = np.column_stack([np.ones(len(idx)), np.log(MV[t, idx]), SZ[t, idx]] + [(ind[t, idx] == c).astype(float) for c in np.unique(ind[t, idx])[1:]])
        comp = raw - X @ (np.linalg.pinv(X) @ raw)
        if t < TR:
            y = RET[t, idx]; m = ~np.isnan(y)
            ic[t] = float(np.corrcoef(pd.Series(comp[m]).rank().values, pd.Series(y[m]).rank().values)[0, 1]) if m.sum() >= 30 else np.nan
        pa = _buffered(comp, idx, N, held_a[idx]); Wa[t, pa] = 1 / len(pa); held_a[:] = False; held_a[pa] = True
        msc = min(len(idx), max(int(np.ceil(len(idx) / 3)), 2 * N))
        for s in STY:
            sc = SV[s][t, idx]; o = np.argsort(np.where(np.isnan(sc), -np.inf, sc), kind="stable")[-msc:]
            o = o[~np.isnan(sc[o])]
            if len(o) < N:
                continue
            pe = _buffered(comp[o], idx[o], N, held_e[s][idx[o]]); We[s][t, pe] = 1 / len(pe); held_e[s][:] = False; held_e[s][pe] = True
    per = sig[T0:TR]

    def run(W):
        W = W.copy(); W[TR:] = 0
        r = C.run(W, T0).iloc[:TR - T0]
        return r["net"].values, float(r["turn"].iloc[1:].mean()) if r["turn"].notna().sum() > 2 else np.nan

    base_net, enh_net, turn = {}, {}, {}
    for s in STY:
        base_net[CN[s]], turn[f"风格组合_{CN[s]}"] = run(Wb[s]); enh_net[CN[s]], turn[f"风格增强_{CN[s]}"] = run(We[s])
    alpha_net, turn["因子组合"] = run(Wa); bench_net, turn["域基准"] = run(Wm)
    daily = pd.DataFrame({CN[s]: E.index(base_picks[s], "equal") for s in STY})
    daily["域基准"] = E.index_from_mask(mask, "mv")
    out = {"name": name, "N": N, "size_mean": msize, "size_last": int(mask[TR - 1].sum()), "base_net": pd.DataFrame(base_net, index=per), "enh_net": pd.DataFrame(enh_net, index=per),
           "alpha_net": pd.Series(alpha_net, index=per), "bench_net": pd.Series(bench_net, index=per), "daily": daily.loc[:C.exit[TR - 1]], "ic": pd.Series(ic).rename(index=lambda k: sig[k]),
           "fallback_share": float(np.mean(list(fb.values()))) if fb else np.nan, "first_enh": str(sig[min(nsel)].date()) if nsel else None, "turn": turn,
           "latest_enh": {CN[s]: [str(cols[j]) for j in np.flatnonzero(We[s][TS - 1] > 0)] for s in STY}, "latest_alpha": [str(cols[j]) for j in np.flatnonzero(Wa[TS - 1] > 0)]}
    f.write_bytes(pickle.dumps(out, protocol=4))
    return out


VARIANTS = ("全A选", "域内选", "域内分风格选")


def build_domain_styles(name: str, mask: np.ndarray) -> dict:
    """三种选因子口径下的域内风格增强 (SPEC.4.45): 全 A 选 / 域内选 / 域内分风格选。规则相同, 只是秩相关在哪里算不同。
    返回各口径的风格增强与因子组合的持有期净收益、合成分在风格范围内的秩相关、每月入选因子集的重合个数与入选名单。"""
    f = CACHE / f"domain_styles_{name}.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    base = build_domain(name, mask); N = base["N"]; FA = factors()
    ICD = IC_ALL if name == "全市场" else FA.domain_ic(mask, RET, min_n=60)
    SCOPE = {s: np.zeros((T, n), dtype=bool) for s in STY}; scope_idx = {}
    for t in range(T):
        idx = np.flatnonzero(mask[t])
        if len(idx) < 2 * N:
            continue
        msc = min(len(idx), max(int(np.ceil(len(idx) / 3)), 2 * N))
        for s in STY:
            sc = SV[s][t, idx]; o = np.argsort(np.where(np.isnan(sc), -np.inf, sc), kind="stable")[-msc:]; o = o[~np.isnan(sc[o])]
            SCOPE[s][t, idx[o]] = True; scope_idx[(s, t)] = o
    ICS = {s: FA.domain_ic(SCOPE[s], RET, min_n=40) for s in STY}
    We = {(v, s): np.zeros((T, n), dtype=np.float32) for v in VARIANTS for s in STY}; Wa = {v: np.zeros((T, n), dtype=np.float32) for v in VARIANTS[:2]}
    held_e = {k: np.zeros(n, dtype=bool) for k in We}; held_a = {v: np.zeros(n, dtype=bool) for v in Wa}
    ic = {(v, s): {} for v in VARIANTS for s in STY}; ov, sets, fb = [], {}, {"域内选": [], "域内分风格选": []}
    for t in range(T0, TS):
        idx = np.flatnonzero(mask[t])
        if len(idx) < 2 * N:
            continue
        X = np.column_stack([np.ones(len(idx)), np.log(MV[t, idx]), SZ[t, idx]] + [(ind[t, idx] == c).astype(float) for c in np.unique(ind[t, idx])[1:]])
        Xp = np.linalg.pinv(X)

        def comp(fw):
            fsel, w = fw
            R = FA.R[fsel, t][:, idx].astype(np.float32); okf = ~np.isnan(R)
            raw = (np.where(okf, R - 0.5, 0.0) * w[:, None]).sum(axis=0) / np.abs(w).sum()
            return raw - X @ (Xp @ raw)

        fA = SEL.a7_pure(IC_ALL, t); fD = SEL.a7_pure(ICD, t); fbD = len(fD[0]) < NFAC
        if fbD:
            fD = fA
        fb["域内选"].append(fbD)
        if len(fA[0]) == 0:
            continue
        cA, cD = comp(fA), comp(fD)
        for v, c in (("全A选", cA), ("域内选", cD)):
            pa = _buffered(c, idx, N, held_a[v][idx]); Wa[v][t, pa] = 1 / len(pa); held_a[v][:] = False; held_a[v][pa] = True
        y = RET[t, idx] if t < TR else None
        sets[t] = {"全A选": fA[0], "域内选": fD[0]}
        for s in STY:
            o = scope_idx.get((s, t))
            if o is None or len(o) < N:
                continue
            fS = SEL.a7_pure(ICS[s], t); fbS = len(fS[0]) < NFAC
            if fbS:
                fS = fD
            fb["域内分风格选"].append(fbS); sets[t][s] = fS[0]
            cS = comp(fS)
            ov.append({"t": t, "风格": CN[s], "丙与甲": len(np.intersect1d(fS[0], fA[0])), "丙与乙": len(np.intersect1d(fS[0], fD[0])), "乙与甲": len(np.intersect1d(fD[0], fA[0]))})
            for v, c in (("全A选", cA), ("域内选", cD), ("域内分风格选", cS)):
                pe = _buffered(c[o], idx[o], N, held_e[(v, s)][idx[o]]); We[(v, s)][t, pe] = 1 / len(pe); held_e[(v, s)][:] = False; held_e[(v, s)][pe] = True
                if y is not None:
                    m = ~np.isnan(y[o])
                    ic[(v, s)][t] = float(np.corrcoef(pd.Series(c[o][m]).rank().values, pd.Series(y[o][m]).rank().values)[0, 1]) if m.sum() >= 20 else np.nan
    per = sig[T0:TR]

    def run(W):
        W = W.copy(); W[TR:] = 0
        return C.run(W, T0).iloc[:TR - T0]["net"].values

    enh = {v: pd.DataFrame({CN[s]: run(We[(v, s)]) for s in STY}, index=per) for v in VARIANTS}
    alpha = {v: pd.Series(run(Wa[v]), index=per) for v in Wa}
    out = {"name": name, "N": N, "size_mean": base["size_mean"], "enh_net": enh, "alpha_net": alpha, "base_net": base["base_net"], "bench_net": base["bench_net"],
           "ic": {v: pd.DataFrame({CN[s]: pd.Series(ic[(v, s)]) for s in STY}).rename(index=lambda k: sig[k]) for v in VARIANTS}, "overlap": pd.DataFrame(ov),
           "fallback": {k: float(np.mean(v)) if v else np.nan for k, v in fb.items()}, "sets": sets, "scope_size": float(np.mean([len(o) for o in scope_idx.values()])) if scope_idx else np.nan}
    f.write_bytes(pickle.dumps(out, protocol=4))
    return out


# ---------------------------------------------------------------- 4. 小域全 A 选因子 + 偏科域只做保留的风格 (SPEC.4.47)
CACHE2 = PL.ROUNDS / "r26" / "cache"
CACHE2.mkdir(parents=True, exist_ok=True)
SKEW = ("创业板", "科创板", "科技", "医药", "消费", "新能源", "制造", "资源周期", "军工", "金融地产", "新兴产业", "红利")       # 12 个偏科域
THETAS = (0.1, 0.2, 0.3)
SEL_KINDS = ("全A选", "域内选")
RESID_KINDS = ("全A选", "域内选", "域内选·残差收益")                                 # 残差部分的三种选因子口径 (SPEC.4.51)
AI_PAT = re.compile(r"internal_ai|scores|gru|rnn|abcm|factorvae|_hist|_tra$|_dl_|mamba|diversify|lstm|transformer|deep|vae|alstm|tcn|gat|xgb|lgb|mlp|_nn|master|tabnet|ensemble|model")


def ai_mask() -> np.ndarray:
    """AI 类因子 (SPEC.4.51): 因子库标为模型类的, 加上代码名表明是神经网络 / 机器学习打分的。"""
    FA = factors()
    return FA.model | np.array([bool(AI_PAT.search(str(c))) for c in FA.codes])
TILT_WIN, TILT_MIN = 36, 3


def style_tilt(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """域对五个风格的偏向。返回 (当月偏向, 月末可用的滚动偏向): 当月 = 域内股票风格得分 (全市场标准分) 的平均;
    滚动 = 第 t−36 至 t−1 个月的平均 (至少 3 个月, 否则缺失)。两者都是 月 × 风格。"""
    e = np.full((T, len(STY)), np.nan)
    for t in range(T):
        idx = np.flatnonzero(mask[t])
        if len(idx) >= 20:
            e[t] = [np.nanmean(SV[s][t, idx]) for s in STY]
    roll = np.full_like(e, np.nan)
    for t in range(T):
        w = e[max(0, t - TILT_WIN):t]
        if (~np.isnan(w[:, 0])).sum() >= TILT_MIN:
            roll[t] = np.nanmean(w, axis=0)
    return e, roll


def keep_styles(roll_t: np.ndarray, theta: float) -> np.ndarray:
    """保留偏向不低于 theta 的风格; 一个都不达标时保留偏向最高的一个; 偏向缺失 (历史不足) 时全部保留。"""
    if np.isnan(roll_t).any():
        return np.ones(len(STY), dtype=bool)
    k = roll_t >= theta
    if not k.any():
        k[int(np.argmax(roll_t))] = True
    return k


def build_domain_v2(name: str, mask: np.ndarray, theta: float | None = None, no_ai: bool = False) -> dict:
    """SPEC.4.47 的域内模型。宽基域五个风格都保留 (theta 不起作用); 偏科域按滚动偏向只保留达到 theta 的风格。
    选因子: 风格部分一律全 A 选 (SPEC.4.49, out["sel"]); 残差部分域内选 (SPEC.4.51, out["sel_resid"]; 不足 40 个回退全 A)。
    其余口径同时算出作对照: 风格部分的域内选; 残差部分的全 A 选、域内按残差收益选。no_ai = 从候选里剔除 AI 类因子 (对照)。
    合成分只对保留的风格 (及市值、行业) 去暴露; 每个保留的风格在其范围里取合成分最高的 N 只; 残差部分 = 域内全体里合成分最高的 N 只。"""
    skew = name in SKEW
    theta = float(theta) if skew else None
    f = CACHE2 / f"v4_{name}_{'all' if theta is None else theta}{'_noai' if no_ai else ''}.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    base = build_domain(name, mask); N = base["N"]; FA = factors()
    sel, sel_resid = "全A选", "域内选"                                                # SPEC.4.49 / 4.51
    cand = ~ai_mask() if no_ai else None
    ICD = IC_ALL if name == "全市场" else FA.domain_ic(mask, RET, min_n=60)
    tilt, roll = style_tilt(mask)
    RES = np.full((T, n), np.nan, dtype=np.float32)                                  # 域内的残差收益: 对市值、行业、保留的风格回归后的残差
    for t in range(TR):
        idx = np.flatnonzero(mask[t] & ~np.isnan(RET[t]) & (MV[t] > 0))
        if len(idx) < 60:
            continue
        kp_ = keep_styles(roll[t], theta) if skew else np.ones(len(STY), dtype=bool)
        X = np.column_stack([np.ones(len(idx)), np.log(MV[t, idx]), SZ[t, idx][:, kp_]] + [(ind[t, idx] == c).astype(float) for c in np.unique(ind[t, idx])[1:]])
        y = RET[t, idx]; RES[t, idx] = y - X @ (np.linalg.pinv(X) @ y)
    ICR = FA.domain_ic(mask, RES, min_n=60)
    We = {(v, s): np.zeros((T, n), dtype=np.float32) for v in SEL_KINDS for s in STY}; Wa = {v: np.zeros((T, n), dtype=np.float32) for v in RESID_KINDS}
    held_e = {k: np.zeros(n, dtype=bool) for k in We}; held_a = {v: np.zeros(n, dtype=bool) for v in Wa}
    KEEP = np.zeros((T, len(STY)), dtype=bool); built = np.zeros(T, dtype=bool); ic, sets, fb = {}, {}, []
    PKA, PKS, PK5 = {}, {s: {} for s in STY}, {s: {} for s in STY}                   # 各增强组合的持仓 (SPEC.4.53): 残差增强 / 保留风格的增强 / 五个风格都做的增强
    held5 = {s: np.zeros(n, dtype=bool) for s in STY}
    for t in range(T0, TS):
        idx = np.flatnonzero(mask[t])
        if len(idx) < 2 * N:
            continue
        keep = keep_styles(roll[t], theta) if skew else np.ones(len(STY), dtype=bool)
        X = np.column_stack([np.ones(len(idx)), np.log(MV[t, idx]), SZ[t, idx][:, keep]] + [(ind[t, idx] == c).astype(float) for c in np.unique(ind[t, idx])[1:]])
        Xp = np.linalg.pinv(X)
        fA = SEL.a7_pure(IC_ALL, t, cand); fD = SEL.a7_pure(ICD, t, cand); fbD = len(fD[0]) < NFAC
        if fbD:
            fD = fA
        fR = SEL.a7_pure(ICR, t, cand)
        if len(fR[0]) < NFAC:
            fR = fD
        fb.append(fbD)
        if len(fA[0]) == 0:
            continue
        KEEP[t] = keep; built[t] = True; sets[t] = {"全A选": fA, "域内选": fD, "域内选·残差收益": fR}
        msc = min(len(idx), max(int(np.ceil(len(idx) / 3)), 2 * N))
        for v, (fsel, w) in (("全A选", fA), ("域内选", fD), ("域内选·残差收益", fR)):
            R = FA.R[fsel, t][:, idx].astype(np.float32); okf = ~np.isnan(R)
            raw = (np.where(okf, R - 0.5, 0.0) * w[:, None]).sum(axis=0) / np.abs(w).sum()
            comp = raw - X @ (Xp @ raw)
            if v == sel and t < TR:
                y = RET[t, idx]; m = ~np.isnan(y)
                ic[t] = float(np.corrcoef(pd.Series(comp[m]).rank().values, pd.Series(y[m]).rank().values)[0, 1]) if m.sum() >= 30 else np.nan
            pa = _buffered(comp, idx, N, held_a[v][idx]); Wa[v][t, pa] = 1 / len(pa); held_a[v][:] = False; held_a[v][pa] = True
            if v == sel_resid:
                PKA[t] = pa
            if v not in SEL_KINDS:
                continue
            if v == sel:                                                             # 五个风格都做 (不丢弃), 同一套合成分; 持有的连续性各自独立
                for s in STY:
                    sc = SV[s][t, idx]; o = np.argsort(np.where(np.isnan(sc), -np.inf, sc), kind="stable")[-msc:]; o = o[~np.isnan(sc[o])]
                    if len(o) >= N:
                        p5 = _buffered(comp[o], idx[o], N, held5[s][idx[o]]); held5[s][:] = False; held5[s][p5] = True; PK5[s][t] = p5
            for i, s in enumerate(STY):
                if not keep[i]:
                    held_e[(v, s)][:] = False
                    continue
                sc = SV[s][t, idx]; o = np.argsort(np.where(np.isnan(sc), -np.inf, sc), kind="stable")[-msc:]; o = o[~np.isnan(sc[o])]
                if len(o) < N:
                    if v == sel:
                        KEEP[t, i] = False
                    continue
                pe = _buffered(comp[o], idx[o], N, held_e[(v, s)][idx[o]]); We[(v, s)][t, pe] = 1 / len(pe); held_e[(v, s)][:] = False; held_e[(v, s)][pe] = True
                if v == sel:
                    PKS[s][t] = pe
    per = sig[T0:TR]; kp = KEEP[T0:TR]

    def run(W):
        W = W.copy(); W[TR:] = 0
        return C.run(W, T0).iloc[:TR - T0]["net"].values

    enh = {v: pd.DataFrame({CN[s]: np.where(kp[:, i], run(We[(v, s)]), np.nan) for i, s in enumerate(STY)}, index=per) for v in SEL_KINDS}
    alpha = {v: pd.Series(np.where(built[T0:TR], run(Wa[v]), np.nan), index=per) for v in RESID_KINDS}
    SNc = [CN[s] for s in STY]
    out = {"name": name, "skew": skew, "theta": theta, "sel": sel, "sel_resid": sel_resid, "no_ai": no_ai, "N": N,
           "picks": {"残差增强": PKA, "保留": {CN[s]: PKS[s] for s in STY}, "五个都做": {CN[s]: PK5[s] for s in STY}}, "size_mean": base["size_mean"], "enh_net": enh, "alpha_net": alpha, "base_net": base["base_net"], "bench_net": base["bench_net"],
           "keep": pd.DataFrame(KEEP[T0:TS], index=sig[T0:TS], columns=SNc), "built": pd.Series(built[T0:TS], index=sig[T0:TS]),
           "tilt": pd.DataFrame(tilt[:TS], index=sig[:TS], columns=SNc), "roll": pd.DataFrame(roll[:TS], index=sig[:TS], columns=SNc),
           "ic": pd.Series(ic).rename(index=lambda k: sig[k]), "sets": sets, "fallback": float(np.mean(fb)) if fb else np.nan,
           "latest_enh": {CN[s]: [str(cols[j]) for j in np.flatnonzero(We[(sel, s)][TS - 1] > 0)] for s in STY}, "latest_alpha": [str(cols[j]) for j in np.flatnonzero(Wa[sel_resid][TS - 1] > 0)]}
    f.write_bytes(pickle.dumps(out, protocol=4))
    return out


def holding_coverage_table() -> dict:
    """各基金各报告期 (半年报、年报的全部 A 股持仓) 的持仓记录, 按基金分组; 配合 coverage() 使用。"""
    H = a.load_frame("gild_cn_fund_portfolio_detail_ootv_long").reset_index()
    H = H[(H["biz_date"] >= "2016-06-30")].copy()
    H["sym"] = H["stockcode"].astype(str).str.zfill(6) + H["stockexchange"].map({"SH": ".XSHG", "SZ": ".XSHE", "BJ": ".BJSE"}).fillna("")
    pos = {c: i for i, c in enumerate(cols)}; H["j"] = H["sym"].map(pos); H["t"] = np.searchsorted(sig, H["biz_date"].values, side="right") - 1
    H = H[(H["t"] >= 0)]; H = H[(H["biz_date"] - sig[H["t"].values]).dt.days.abs() <= 5]
    return {k: g for k, g in H.groupby("fundcode")}


DOMAINS = build_domains()

NAMES = list(DOMAINS); MSTACK = np.stack([DOMAINS[k] for k in NAMES]); SIZE = {k: n_hold(DOMAINS[k])[1] for k in NAMES}


def coverage(g: pd.DataFrame | None, w0) -> pd.Series:
    """一只基金窗口内各期持仓落在 18 个域里的比例 (按市值, 各期平均)。g = holding_coverage_table()[基金]。"""
    if g is None:
        return pd.Series(np.nan, index=NAMES)
    out = []
    for _, r in g[g["biz_date"] >= w0].groupby("biz_date"):
        ok = r["j"].notna(); w = r["marketvalue"].values / r["marketvalue"].sum(); t = int(r["t"].iloc[0])
        out.append((MSTACK[:, t, :][:, r["j"][ok].astype(int).values] * w[ok.values][None, :]).sum(axis=1))
    return pd.Series(np.mean(out, axis=0), index=NAMES) if out else pd.Series(np.nan, index=NAMES)


def holding_domain(cov: pd.Series) -> str:
    """持仓域: 按域的规模从小到大, 第一个能装下八成以上持仓的域; 找不到就是全市场。"""
    for nm in sorted(NAMES, key=lambda k: SIZE[k]):
        if nm != "全市场" and cov.get(nm, 0) >= 0.80:
            return nm
    return "全市场"


if __name__ == "__main__":
    import time
    for nm, mk in DOMAINS.items():
        t0 = time.time(); d = build_domain(nm, mk); d2 = build_domain_styles(nm, mk)
        print(f"{nm}: 域内月均 {d['size_mean']:.0f} 只, 持有 {d['N']} 只, 风格范围约 {d2['scope_size']:.0f} 只, 回退: 域内选 {d2['fallback']['域内选']:.0%} / 域内分风格选 {d2['fallback']['域内分风格选']:.0%}, 用时 {time.time() - t0:.0f} 秒", flush=True)
    print("ALLDONE")
