"""r28 (SPEC.4.53): 风格的风险配权 —— 每个域里, 在「保留风格的增强组合 + 残差增强组合」之间按风险分配权重。
十种配权方案; 各部分的持仓按权重合成一个股票组合后在个股层面统一回测 (换手与费用同口径)。结果不入看板。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r28_style_risk_allocation.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alloc_lib as AL  # noqa: E402
import domain_lib as DL  # noqa: E402
import r17_lib as RL  # noqa: E402
from port_lib import COST  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r28" / "results"
OUT.mkdir(parents=True, exist_ok=True)
THETA = json.loads((PL.ROUNDS / "r26" / "results" / "r26_summary.json").read_text(encoding="utf-8"))["采用的门槛"]
SN = [CN[s] for s in STY]; RES = "残差增强"; H2 = RL.H2
T0, TR, T, n, sig, E, RET = DL.T0, DL.TR, DL.T, DL.n, DL.sig, DL.E, DL.RET
WINS, MAS, TARGETS = (125, 250, 500), (3, 6, 12), (12, 16, 20)
per = sig[T0:TR]
RETX = np.hstack([np.nan_to_num(RET), np.zeros((T, 1))])                             # 末列 = 现金


def run_ext(W: np.ndarray) -> pd.DataFrame:
    """与 PL.Ctx.run 相同的算法 (毛收益、单边换手、净收益), 只是多了一列现金。W: T × (n+1), 行和为 1。"""
    rows, prev = [], None
    for k in range(T0, TR):
        w = W[k].astype(float); r = RETX[k]
        gross = float((w * r).sum()); turn = 1.0 if prev is None else float(np.abs(w - prev).sum() / 2)
        rows.append((gross, turn, gross - 2 * COST * turn))
        dft = w * (1 + r); prev = dft / dft.sum()
    return pd.DataFrame(rows, columns=["gross", "turn", "net"], index=per)


def daily_of(pk: dict) -> pd.Series:
    with np.errstate(all="ignore"):
        return E.index([pk.get(k, np.array([], dtype=int)) for k in range(T)], "equal")


def stats(net: pd.Series, bench: pd.Series) -> dict:
    net = net.dropna()

    def part(x):
        if len(x) < 12:
            return np.nan, np.nan, np.nan, np.nan
        nav = (1 + x).cumprod(); ann = float(nav.iloc[-1] ** (12 / len(x)) - 1) * 100; vol = float(x.std() * np.sqrt(12)) * 100
        return ann, vol, float(x.mean() * 1200 / vol) if vol > 0 else np.nan, float((nav / nav.cummax() - 1).min()) * 100
    ann, vol, sh, mdd = part(net); a1, v1, s1, m1 = part(net[net.index < H2]); a2, v2, s2, m2 = part(net[net.index >= H2])
    rm, _ = RL.rel_metrics(net, bench); r1, r2 = (RL.rel_metrics(net[q], bench)[0] if q.sum() >= 12 else {"信息比率": np.nan, "相对最大回撤%": np.nan} for q in (net.index < H2, net.index >= H2))
    return {"前段信息比率": r1["信息比率"], "后段信息比率": r2["信息比率"], "前段相对最大回撤%": r1["相对最大回撤%"], "后段相对最大回撤%": r2["相对最大回撤%"],
            "年化%": ann, "波动%": vol, "夏普": sh, "最大回撤%": mdd, "卡玛": ann / abs(mdd) if mdd < 0 else np.nan, "比域基准每年多%": rm["年化相对%"], "信息比率": rm["信息比率"], "相对最大回撤%": rm["相对最大回撤%"],
            "月度跑赢%": rm["月度跑赢%"], "前段夏普": s1, "后段夏普": s2, "前段最大回撤%": m1, "后段最大回撤%": m2, "前段年化%": a1, "后段年化%": a2}


class Domain:
    """一个域的资产 (各增强组合): 持仓、接好的日收益、月末净值。universe: '保留' (登记) / '五个都做' (对照)。"""

    def __init__(self, nm: str, universe: str):
        self.nm = nm; d = DL.build_domain_v2(nm, DL.DOMAINS[nm], THETA); b = DL.build_domain(nm, DL.DOMAINS[nm])
        self.bench = b["bench_net"]; self.names = SN + [RES]; self.roll = d["roll"]
        self.picks = {s: d["picks"][universe][s] for s in SN} | {RES: d["picks"][RES]}
        base = b["daily"]; self.days = base.index
        dl = {a: daily_of(self.picks[a]).reindex(self.days) for a in self.names}
        self.R = np.column_stack([dl[a].fillna(base[a if a != RES else "域基准"]).values for a in self.names])      # 自身历史不够处用域内风格组合 / 域基准接上
        self.nav = np.cumprod(1 + np.nan_to_num(self.R), axis=0)
        self.RA = self.R - base["域基准"].values[:, None]                              # 相对域基准的超额 (SPEC.4.53 之六)
        self.pos = {t: int(np.searchsorted(self.days.values, np.datetime64(sig[t]), side="right")) for t in range(T0, TR)}
        self.mpos = np.array([int(np.searchsorted(self.days.values, np.datetime64(sig[t]), side="right")) for t in range(T)])
        self.res_net = d["alpha_net"][d["sel_resid"]]

    def active(self, t: int) -> list[int]:
        return [i for i, a in enumerate(self.names) if len(self.picks[a].get(t, ())) > 0]

    def cov(self, t: int, act: list[int], win: int, rel: bool = False):
        X = (self.RA if rel else self.R)[max(0, self.pos[t] - win):self.pos[t]][:, act]; X = X[~np.isnan(X).any(axis=1)]
        return np.cov(X, rowvar=False).reshape(len(act), len(act)) if len(X) >= 60 else None

    def below_ma(self, t: int, act: list[int], m: int) -> np.ndarray:
        ps = self.mpos[max(0, t - m + 1):t + 1] - 1; ps = ps[ps >= 0]
        return self.nav[ps[-1], act] < self.nav[ps][:, act].mean(axis=0)

    def weights(self, scheme: str, win: int, arg=None) -> tuple[np.ndarray, pd.DataFrame]:
        """返回 (T × (n+1) 的个股权重, 月 × 资产 的配权)。"""
        W = np.zeros((T, n + 1), dtype=np.float64); alloc = {}
        for t in range(T0, TR):
            act = self.active(t)
            if not act:
                W[t, n] = 1.0; continue
            rel = scheme.startswith("相对·"); S = self.cov(t, act, win, rel); cash = 0.0
            if S is None or len(act) == 1:
                w = np.ones(len(act)) / len(act)
            elif rel:
                w = {"逆跟踪误差": AL.inv_vol, "风险平价": AL.risk_budget, "最小跟踪误差": AL.min_var, "最大分散度": AL.max_div}[scheme[3:]](S)
            elif scheme == "等权":
                w = AL.equal(S)
            elif scheme == "逆波动率":
                w = AL.inv_vol(S)
            elif scheme in ("风险平价", "风险平价+趋势过滤", "风险平价+波动率目标"):
                w = AL.risk_budget(S)
            elif scheme == "最小方差":
                w = AL.min_var(S)
            elif scheme == "最小方差·限集中度":
                w = AL.min_var(S, neff=len(act) / 2)
            elif scheme == "最大分散度":
                w = AL.max_div(S)
            elif scheme == "层次风险平价":
                w = AL.hrp(S)
            elif scheme == "风险预算·按偏向":
                tl = self.roll.iloc[t].values; bs = np.array([max(tl[i], 0.05) if (i < len(SN) and not np.isnan(tl[i])) else np.nan for i in act])
                bs = np.where(np.isnan(bs), np.nanmean(bs) if (~np.isnan(bs)).any() else 1.0, bs); w = AL.risk_budget(S, bs)
            else:
                raise ValueError(scheme)
            if scheme == "风险平价+趋势过滤":
                dn = self.below_ma(t, act, arg); cut = np.where(dn, w / 2, 0.0); w = w - cut
                if (~dn).any():
                    w = w + np.where(~dn, cut.sum() / (~dn).sum(), 0.0)
                else:
                    cash = float(cut.sum())
            if scheme == "风险平价+波动率目标" and S is not None:
                pv = float(np.sqrt(w @ S @ w * 250)) * 100; k = min(1.0, arg / pv) if pv > 0 else 1.0; cash = 1 - k; w = w * k
            for i, wi in zip(act, w):
                p = self.picks[self.names[i]][t]; W[t, p] += wi / len(p)
            W[t, n] += cash
            alloc[sig[t]] = {self.names[i]: float(wi) for i, wi in zip(act, w)} | {"现金": cash}
        return W, pd.DataFrame(alloc).T.reindex(columns=self.names + ["现金"]).fillna(0.0)

    def evaluate(self, scheme: str, win: int, arg=None) -> tuple[dict, pd.Series, pd.DataFrame]:
        W, al = self.weights(scheme, win, arg); r = run_ext(W)
        r.loc[~r.index.isin(al.index), ["net", "turn"]] = np.nan                     # 该域还没有可配的部分 (如科创板早期): 不计入
        m = stats(r["net"], self.bench) | {"月均换手%": float(r["turn"].dropna().iloc[1:].mean() * 100), "平均现金%": float(al["现金"].mean() * 100), "平均资产数": float((al[self.names] > 1e-9).sum(axis=1).mean())}
        return m, r["net"], al


SCHEMES = ["等权", "逆波动率", "风险平价", "最小方差", "最小方差·限集中度", "最大分散度", "层次风险平价", "风险预算·按偏向"]
REL = ["相对·逆跟踪误差", "相对·风险平价", "相对·最小跟踪误差", "相对·最大分散度"]
ROWS, NAV, ALLOC = [], {}, {}
DOMS = {nm: Domain(nm, "保留") for nm in DL.DOMAINS}
print("各域的资产准备好", flush=True)

# ---------- 1. 窗口定档: 风险平价, 三档, 只看前段
for nm, D in DOMS.items():
    for w_ in WINS:
        m, net, al = D.evaluate("风险平价", w_)
        ROWS.append({"域": nm, "资产集合": "保留", "方案": "风险平价", "窗口": w_, "参数": ""} | m); NAV[(nm, "保留", "风险平价", w_, "")] = net; ALLOC[(nm, w_)] = al
TAB = pd.DataFrame(ROWS)
wt = TAB.groupby("窗口")[["前段夏普", "后段夏普", "夏普", "最大回撤%", "比域基准每年多%"]].median()
f = wt["前段夏普"].values; up, dn = bool(np.all(np.diff(f) > 0)), bool(np.all(np.diff(f) < 0))
WIN = (WINS[-1] if up else WINS[0]) if ((up or dn) and abs(f[-1] - f[0]) >= 0.03) else 250
win_why = f"前段夏普中位数 {' / '.join(f'{x:.3f}' for x in f)} (窗口 125 / 250 / 500), " + ("单调, 取端点" if ((up or dn) and abs(f[-1] - f[0]) >= 0.03) else "不单调或首尾相差不足 0.03, 取中间档")
print("窗口三档:\n", wt.round(3).to_string(), "\n采用", WIN, "—", win_why, flush=True)

# ---------- 2. 其余方案 (采用的窗口), 趋势过滤三档, 波动率目标三档, 对照
for nm, D in DOMS.items():
    for sc in SCHEMES + REL:
        if sc == "风险平价":
            continue
        m, net, al_ = D.evaluate(sc, WIN); ROWS.append({"域": nm, "资产集合": "保留", "方案": sc, "窗口": WIN, "参数": ""} | m); NAV[(nm, "保留", sc, WIN, "")] = net
        if sc == "相对·风险平价":
            ALLOC[(nm, "rel")] = al_
    for ma in MAS:
        m, net, _ = D.evaluate("风险平价+趋势过滤", WIN, ma); ROWS.append({"域": nm, "资产集合": "保留", "方案": "风险平价+趋势过滤", "窗口": WIN, "参数": f"{ma}个月"} | m); NAV[(nm, "保留", "风险平价+趋势过滤", WIN, f"{ma}个月")] = net
    for tg in TARGETS:
        m, net, _ = D.evaluate("风险平价+波动率目标", WIN, tg); ROWS.append({"域": nm, "资产集合": "保留", "方案": "风险平价+波动率目标", "窗口": WIN, "参数": f"{tg}%"} | m); NAV[(nm, "保留", "风险平价+波动率目标", WIN, f"{tg}%")] = net
    for ref, net in (("域基准", D.bench), ("单持残差增强", D.res_net)):
        net = net.reindex(per); ROWS.append({"域": nm, "资产集合": "对照", "方案": ref, "窗口": 0, "参数": ""} | stats(net.dropna(), D.bench)); NAV[(nm, "对照", ref, 0, "")] = net
    print(nm, "完成", flush=True)
for nm in DL.SKEW:                                                                   # 对照的资产集合: 五个风格都做 (宽基域两套相同, 不重算)
    D5 = Domain(nm, "五个都做")
    for sc in ("等权", "风险平价", "最小方差"):
        m, net, _ = D5.evaluate(sc, WIN); ROWS.append({"域": nm, "资产集合": "五个都做", "方案": sc, "窗口": WIN, "参数": ""} | m); NAV[(nm, "五个都做", sc, WIN, "")] = net
TAB = pd.DataFrame(ROWS)
TAB.round(4).to_csv(OUT / "alloc_metrics.csv", index=False, encoding="utf-8")

# 趋势过滤定档
tr = TAB[TAB["方案"] == "风险平价+趋势过滤"].groupby("参数", sort=False)[["前段夏普", "后段夏普", "夏普", "最大回撤%", "年化%"]].median()
f = tr["前段夏普"].values; up, dn = bool(np.all(np.diff(f) > 0)), bool(np.all(np.diff(f) < 0))
MA = (MAS[-1] if up else MAS[0]) if ((up or dn) and abs(f[-1] - f[0]) >= 0.03) else 6
ma_why = f"前段夏普中位数 {' / '.join(f'{x:.3f}' for x in f)} (均线 3 / 6 / 12 个月), " + ("单调, 取端点" if ((up or dn) and abs(f[-1] - f[0]) >= 0.03) else "不单调或首尾相差不足 0.03, 取中间档")
print("趋势过滤三档:\n", tr.round(3).to_string(), "\n采用", MA, "个月 —", ma_why, flush=True)

# ---------- 3. 汇总与判定
main = TAB[((TAB["资产集合"] == "保留") & (TAB["窗口"] == WIN) & ((TAB["参数"] == "") | (TAB["参数"] == f"{MA}个月") | TAB["方案"].eq("风险平价+波动率目标"))) | (TAB["资产集合"] == "对照")].copy()
main["名称"] = np.where(main["方案"] == "风险平价+波动率目标", main["方案"] + " " + main["参数"], main["方案"])
ORDER = ["域基准", "单持残差增强"] + SCHEMES + REL + ["风险平价+趋势过滤"] + [f"风险平价+波动率目标 {t}%" for t in TARGETS]
cols = ["年化%", "波动%", "夏普", "最大回撤%", "卡玛", "比域基准每年多%", "信息比率", "相对最大回撤%", "月均换手%", "平均现金%", "前段夏普", "后段夏普", "前段信息比率", "后段信息比率"]
MED = main.groupby("名称")[cols].median().reindex(ORDER)
MED.round(3).to_csv(OUT / "scheme_median.csv", encoding="utf-8")
print("各方案在 18 个域的中位数:\n", MED.round(2).to_string(), flush=True)
PV = {c: main.pivot_table(index="域", columns="名称", values=c, sort=False, dropna=False).reindex(columns=ORDER) for c in ("夏普", "前段夏普", "后段夏普", "最大回撤%", "前段最大回撤%", "后段最大回撤%", "年化%", "比域基准每年多%", "相对最大回撤%", "波动%",
                                                                                                         "信息比率", "前段信息比率", "后段信息比率", "前段相对最大回撤%", "后段相对最大回撤%")}
for c in ("夏普", "最大回撤%", "年化%", "比域基准每年多%", "波动%", "信息比率", "相对最大回撤%"):
    PV[c].round(3).to_csv(OUT / f"by_domain_{c.replace('%', '')}.csv", encoding="utf-8")


def judge(a_: str, b_: str) -> dict:
    r = {}
    for tag, cs, cm in (("全样本", "夏普", "最大回撤%"), ("前段", "前段夏普", "前段最大回撤%"), ("后段", "后段夏普", "后段最大回撤%")):
        ds, dm = (PV[cs][a_] - PV[cs][b_]).dropna(), (PV[cm][a_] - PV[cm][b_]).dropna()
        r[tag] = {"夏普更高的域%": float((ds > 0).mean() * 100), "夏普差的中位数": float(ds.median()), "回撤更浅的域%": float((dm > 0).mean() * 100), "回撤差的中位数(点)": float(dm.median())}
    r["夏普成立"] = bool(all(r[t]["夏普更高的域%"] > 60 and r[t]["夏普差的中位数"] > 0 for t in ("全样本", "前段", "后段")))
    r["回撤成立"] = bool(all(r[t]["回撤更浅的域%"] > 60 and r[t]["回撤差的中位数(点)"] > 0 for t in ("全样本", "前段", "后段")))
    return r


def judge_rel(a_: str, b_: str) -> dict:                                              # 相对口径: 信息比率与相对最大回撤
    r = {}
    for tag, cs, cm in (("全样本", "信息比率", "相对最大回撤%"), ("前段", "前段信息比率", "前段相对最大回撤%"), ("后段", "后段信息比率", "后段相对最大回撤%")):
        ds, dm = (PV[cs][a_] - PV[cs][b_]).dropna(), (PV[cm][a_] - PV[cm][b_]).dropna()
        r[tag] = {"信息比率更高的域%": float((ds > 0).mean() * 100), "信息比率差的中位数": float(ds.median()), "相对回撤更浅的域%": float((dm > 0).mean() * 100), "相对回撤差的中位数(点)": float(dm.median())}
    r["信息比率成立"] = bool(all(r[t]["信息比率更高的域%"] > 60 and r[t]["信息比率差的中位数"] > 0 for t in ("全样本", "前段", "后段")))
    r["相对回撤成立"] = bool(all(r[t]["相对回撤更浅的域%"] > 60 and r[t]["相对回撤差的中位数(点)"] > 0 for t in ("全样本", "前段", "后段")))
    return r


JREL = {f"{a_} 对 等权": judge_rel(a_, "等权") for a_ in REL + ["风险平价", "最小方差"]} | {f"{a_} 对 单持残差增强": judge_rel(a_, "单持残差增强") for a_ in ["等权", "相对·风险平价", "相对·最小跟踪误差"]}
jr = pd.DataFrame({k: {"信息比率更高的域%": v["全样本"]["信息比率更高的域%"], "信息比率差(中位)": v["全样本"]["信息比率差的中位数"], "相对回撤更浅的域%": v["全样本"]["相对回撤更浅的域%"], "相对回撤差(中位,点)": v["全样本"]["相对回撤差的中位数(点)"],
                       "前段信息比率更高%": v["前段"]["信息比率更高的域%"], "后段信息比率更高%": v["后段"]["信息比率更高的域%"], "前段相对回撤更浅%": v["前段"]["相对回撤更浅的域%"], "后段相对回撤更浅%": v["后段"]["相对回撤更浅的域%"],
                       "信息比率成立": v["信息比率成立"], "相对回撤成立": v["相对回撤成立"]} for k, v in JREL.items()}).T
jr.to_csv(OUT / "judge_relative.csv", encoding="utf-8"); print("相对口径的判定:\n", jr.round(2).to_string(), flush=True)

# 诊断: 各域里增强组合之间的相关与波动 (绝对 / 相对)
dg = []
for nm, D in DOMS.items():
    lo, hi = D.pos[T0], D.pos[TR - 1]; act = sorted({i for t in range(T0, TR) for i in D.active(t)})
    rec = {"域": nm, "资产数": len(act)}
    for tag, X in (("绝对", D.R[lo:hi][:, act]), ("相对", D.RA[lo:hi][:, act])):
        X = X[~np.isnan(X).any(axis=1)]; Cc = np.corrcoef(X, rowvar=False).reshape(len(act), len(act)); v = X.std(axis=0) * np.sqrt(250) * 100
        rec |= {f"{tag}·平均相关": float(Cc[np.triu_indices(len(act), 1)].mean()) if len(act) > 1 else np.nan, f"{tag}·波动最低%": float(v.min()), f"{tag}·波动最高%": float(v.max())}
    dg.append(rec)
DIAG = pd.DataFrame(dg); DIAG.round(3).to_csv(OUT / "sleeve_corr_vol.csv", index=False, encoding="utf-8")
print("增强组合之间的相关与波动:\n", DIAG.round(2).to_string(), "\n中位数:", DIAG.drop(columns="域").median().round(2).to_dict(), flush=True)

JUDGE = {f"{a_} 对 等权": judge(a_, "等权") for a_ in ORDER[3:]} | {f"{a_} 对 单持残差增强": judge(a_, "单持残差增强") for a_ in ["等权", "风险平价", "最小方差", "风险平价+趋势过滤"]}
jt = pd.DataFrame({k: {"夏普更高的域%": v["全样本"]["夏普更高的域%"], "夏普差(中位)": v["全样本"]["夏普差的中位数"], "回撤更浅的域%": v["全样本"]["回撤更浅的域%"], "回撤差(中位,点)": v["全样本"]["回撤差的中位数(点)"],
                       "前段夏普更高%": v["前段"]["夏普更高的域%"], "后段夏普更高%": v["后段"]["夏普更高的域%"], "夏普成立": v["夏普成立"], "回撤成立": v["回撤成立"]} for k, v in JUDGE.items()}).T
jt.to_csv(OUT / "judge.csv", encoding="utf-8"); print("判定:\n", jt.round(2).to_string(), flush=True)

# 两套资产集合 (偏科域): 保留 对 五个都做
u = TAB[(TAB["域"].isin(DL.SKEW)) & (TAB["窗口"] == WIN) & (TAB["参数"] == "") & TAB["方案"].isin(["等权", "风险平价", "最小方差"]) & TAB["资产集合"].isin(["保留", "五个都做"])]
UNI = u.groupby(["方案", "资产集合"])[["年化%", "波动%", "夏普", "最大回撤%", "比域基准每年多%", "相对最大回撤%", "平均资产数"]].median()
print("偏科域: 保留的风格 对 五个都做 (12 个域的中位数):\n", UNI.round(2).to_string(), flush=True)
UNI.round(3).to_csv(OUT / "universe_compare.csv", encoding="utf-8")

# 风险平价的平均权重与逐月权重、各方案的月度净收益
AW = pd.DataFrame({nm: ALLOC[(nm, WIN)].replace(0, np.nan).mean() * 100 for nm in DOMS}).T.reindex(columns=SN + [RES]); AW["平均资产数"] = [float((ALLOC[(nm, WIN)][SN + [RES]] > 1e-9).sum(axis=1).mean()) for nm in DOMS]
AWR = pd.DataFrame({nm: ALLOC[(nm, "rel")].replace(0, np.nan).mean() * 100 for nm in DOMS}).T.reindex(columns=SN + [RES])
AWR.round(1).to_csv(OUT / "relative_risk_parity_avg_weights.csv", encoding="utf-8"); print("相对·风险平价的平均权重 (有该部分的月份里, %):\n", AWR.round(1).to_string(), flush=True)
AW.round(1).to_csv(OUT / "risk_parity_avg_weights.csv", encoding="utf-8"); print("风险平价的平均权重 (有该部分的月份里, %):\n", AW.round(1).to_string(), flush=True)
pd.concat({nm: ALLOC[(nm, WIN)] for nm in DOMS}).round(4).to_csv(OUT / "risk_parity_weights_monthly.csv", encoding="utf-8")
NV = pd.DataFrame({f"{k[0]}|{k[2]}{(' ' + k[4]) if k[4] else ''}": v for k, v in NAV.items() if (k[1] in ("保留", "对照") and (k[3] in (WIN, 0)) and (k[4] in ("", f"{MA}个月") or k[2] == "风险平价+波动率目标"))})
NV.round(6).to_csv(OUT / "alloc_monthly_net.csv", encoding="utf-8")
SUMM = {"门槛": THETA, "窗口三档": json.loads(wt.round(4).reset_index().to_json(orient="records", force_ascii=False)), "采用的窗口": WIN, "窗口的理由": win_why,
        "趋势过滤三档": json.loads(tr.round(4).reset_index().to_json(orient="records", force_ascii=False)), "采用的均线月数": MA, "均线的理由": ma_why,
        "各方案中位数": json.loads(MED.round(4).reset_index().to_json(orient="records", force_ascii=False)), "判定": JUDGE, "相对口径的判定": JREL,
        "相关与波动的中位数": DIAG.drop(columns="域").median().round(4).to_dict(),
        "两套资产集合": json.loads(UNI.round(4).reset_index().to_json(orient="records", force_ascii=False))}
(OUT / "r28_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

# ---------- 4. 图
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
ext = DL.C.P["exit"]; xd = ext[T0:TR]; fmt = FuncFormatter(lambda v, _: f"{v:g}")
LINES = [("域基准", "#9aa1a9", 1.4, "--"), ("单持残差增强", "#2a78d6", 1.5, "-"), ("等权", "#7fb685", 1.5, "-"), ("最小方差", "#8e5bd0", 1.5, "-"), ("风险平价", "#eb6834", 2.4, "-"), (f"风险平价+趋势过滤 {MA}个月", "#14181d", 1.5, ":")]
fig, axes = plt.subplots(6, 3, figsize=(24, 34))
for ax, nm in zip(axes.ravel(), DOMS):
    for key, col, lw, ls in LINES:
        x = NV[f"{nm}|{key}"]; ok = x.notna()
        ax.plot(xd[ok.values], (1 + x[ok]).cumprod(), color=col, lw=lw, ls=ls, label=key)
    rp = main[(main["域"] == nm) & (main["名称"] == "风险平价")].iloc[0]; rs = main[(main["域"] == nm) & (main["名称"] == "单持残差增强")].iloc[0]
    ax.set_yscale("log"); ax.yaxis.set_major_formatter(fmt); ax.yaxis.set_minor_formatter(fmt); ax.tick_params(axis="y", which="minor", labelsize=8); ax.grid(alpha=0.25, which="both")
    ax.set_title(f"{nm}  风险平价: 年化 {rp['年化%']:.1f}% 夏普 {rp['夏普']:.2f} 回撤 {rp['最大回撤%']:.0f}%  |  单持残差增强: {rs['年化%']:.1f}% / {rs['夏普']:.2f} / {rs['最大回撤%']:.0f}%", loc="left", fontsize=11)
axes[0, 0].legend(fontsize=10, frameon=False, loc="upper left")
fig.suptitle(f"各域的风格风险配权: 净值 (扣费后; 对数坐标; 至 {ext[TR - 1].date()}; 估计窗口 {WIN} 个交易日)", fontsize=17, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.975)); fig.savefig(OUT / "alloc_nav_by_domain.png", dpi=80); plt.close(fig)

fig, axes = plt.subplots(1, 4, figsize=(26, 8.5)); od = ORDER[::-1]
for ax, (c, ttl) in zip(axes, (("夏普", "夏普比率"), ("最大回撤%", "最大回撤 %"), ("年化%", "年化收益 %"), ("波动%", "年化波动 %"))):
    v = PV[c][od]; med = v.median()
    ax.barh(range(len(od)), med.values, color=["#eb6834" if k == "风险平价" else ("#9aa1a9" if k in ("域基准", "单持残差增强") else "#2a78d6") for k in od], height=0.62)
    for i, k in enumerate(od):
        ax.plot(v[k].values, np.full(len(v), i), "|", color="#14181d", ms=9, alpha=0.45)
        ax.text(med[k], i + 0.38, f"{med[k]:.2f}" if c == "夏普" else f"{med[k]:.1f}", fontsize=9, va="bottom", ha="center")
    ax.set_yticks(range(len(od))); ax.set_yticklabels(od if ax is axes[0] else [""] * len(od), fontsize=11); ax.set_title(f"{ttl} (柱 = 18 个域的中位数, 竖线 = 各域)", loc="left", fontsize=12); ax.grid(alpha=0.25, axis="x")
fig.suptitle("各配权方案在 18 个域上的表现", fontsize=16, x=0.01, ha="left"); fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(OUT / "alloc_scheme_summary.png", dpi=90); plt.close(fig)

LREL = [("单持残差增强", "#2a78d6", 1.5, "-"), ("等权", "#7fb685", 1.6, "-"), ("风险平价", "#9aa1a9", 1.4, "--"), ("相对·最小跟踪误差", "#8e5bd0", 1.5, "-"), ("相对·风险平价", "#eb6834", 2.4, "-")]
fig, axes = plt.subplots(6, 3, figsize=(24, 34))
for ax, nm in zip(axes.ravel(), DOMS):
    b_ = NV[f"{nm}|域基准"]
    for key, col, lw, ls in LREL:
        x = (np.log1p(NV[f"{nm}|{key}"]) - np.log1p(b_)).dropna()
        ax.plot(xd[[list(per).index(d) for d in x.index]], np.exp(x.cumsum()), color=col, lw=lw, ls=ls, label=key)
    rp = main[(main["域"] == nm) & (main["名称"] == "相对·风险平价")].iloc[0]; eq = main[(main["域"] == nm) & (main["名称"] == "等权")].iloc[0]
    ax.set_yscale("log"); ax.yaxis.set_major_formatter(fmt); ax.yaxis.set_minor_formatter(fmt); ax.tick_params(axis="y", which="minor", labelsize=8); ax.grid(alpha=0.25, which="both")
    ax.set_title(f"{nm}  相对·风险平价: 每年多 {rp['比域基准每年多%']:.1f}% 信息比率 {rp['信息比率']:.2f} 相对回撤 {rp['相对最大回撤%']:.0f}%  |  等权: {eq['比域基准每年多%']:.1f}% / {eq['信息比率']:.2f} / {eq['相对最大回撤%']:.0f}%", loc="left", fontsize=10.5)
axes[0, 0].legend(fontsize=10, frameon=False, loc="upper left")
fig.suptitle(f"各域的风格配权: 相对域基准的净值 (组合 ÷ 域基准; 扣费后; 对数坐标; 至 {ext[TR - 1].date()})", fontsize=17, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.975)); fig.savefig(OUT / "alloc_relative_nav_by_domain.png", dpi=80); plt.close(fig)

fig, axes = plt.subplots(1, 3, figsize=(24, 8.5)); od2 = (["单持残差增强"] + SCHEMES + REL)[::-1]
for ax, (c, ttl) in zip(axes, (("信息比率", "信息比率"), ("相对最大回撤%", "相对域基准的最大回撤 %"), ("比域基准每年多%", "比域基准每年多 %"))):
    v = PV[c][od2]; med = v.median()
    ax.barh(range(len(od2)), med.values, color=["#eb6834" if k.startswith("相对·") else ("#9aa1a9" if k == "单持残差增强" else "#2a78d6") for k in od2], height=0.62)
    for i, k in enumerate(od2):
        ax.plot(v[k].values, np.full(len(v), i), "|", color="#14181d", ms=9, alpha=0.45); ax.text(med[k], i + 0.38, f"{med[k]:.2f}" if c == "信息比率" else f"{med[k]:.1f}", fontsize=9, va="bottom", ha="center")
    ax.set_yticks(range(len(od2))); ax.set_yticklabels(od2 if ax is axes[0] else [""] * len(od2), fontsize=11); ax.set_title(f"{ttl} (柱 = 18 个域的中位数, 竖线 = 各域)", loc="left", fontsize=12); ax.grid(alpha=0.25, axis="x")
fig.suptitle("相对域基准的表现: 按绝对风险配权 (蓝) 对 按相对风险配权 (橙)", fontsize=16, x=0.01, ha="left"); fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(OUT / "alloc_scheme_summary_relative.png", dpi=90); plt.close(fig)

SEL = ["沪深300", "中证1000", "全市场", "创业板", "医药", "红利"]; PALC = {"大市值": "#5b6b7f", "低波红利": "#2a78d6", "小微": "#eb6834", "价值": "#54a24b", "成长": "#e45756", "国家": "#72b7b2", RES: "#8e5bd0"}
fig, axes = plt.subplots(2, 3, figsize=(24, 11))
for ax, nm in zip(axes.ravel(), SEL):
    al = ALLOC[(nm, "rel")][SN + [RES]] * 100
    ax.stackplot(xd[:len(al)], [al[c].values for c in al.columns], labels=list(al.columns), colors=[PALC[c] for c in al.columns], step="post", alpha=0.9)
    ax.set_ylim(0, 100); ax.set_title(f"{nm}: 相对·风险平价的权重 %", loc="left", fontsize=12.5); ax.grid(alpha=0.2)
axes[0, 0].legend(fontsize=10, frameon=False, loc="lower left", ncol=3)
fig.suptitle("按相对风险做风险平价: 权重随时间的变化 (六个域; 按绝对风险时各部分接近等权)", fontsize=16, x=0.01, ha="left"); fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(OUT / "risk_parity_weights.png", dpi=90); plt.close(fig)
print("DONE")
