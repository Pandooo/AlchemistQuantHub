"""第五十七轮 (SPEC.4.111, 描述性): 换观测维度, 统一各域「倾斜波动大之后往哪走」。
样本: 18 个域的域内风格组合 (第二十二轮缓存) + 第五十六轮 8 种构造 (一种即主线), 共 26 个。
候选维度 (信号日事前, 过去 63 个交易日):
  市场暴露   = 倾斜日收益对本样本基准日收益的回归斜率 (负 = 多防守空进攻)
  市场部分占比 = 暴露² × 基准方差 ÷ 倾斜方差 (倾斜波动里有多少是市场带来的)
  进攻风格个数 = 倾斜多头两个风格里小微、成长的个数
  下行占比   = 倾斜下跌日的半方差 ÷ 总方差
高波动 = 倾斜 63 日波动高于它自己此前历史中位数 (与收力度规则同口径, 事前)。
输出 live/rounds/r57/。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r57_unified_dimension.py"""
from __future__ import annotations

import itertools
import json
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

assert os.environ.get("STYLE_LIVE") == "1", "须在延伸样本上运行 (STYLE_LIVE=1)"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1] / "style_index_monitor" / "exploration"))
from vol_slope_lib import analyse, panel  # noqa: E402

ROOT = HERE.parent / "live" / "rounds" / "r57"; OUT = ROOT / "results"; CC = ROOT / "cache"
OUT.mkdir(parents=True, exist_ok=True); CC.mkdir(parents=True, exist_ok=True)
DCACHE = HERE.parent / "live" / "rounds" / "r22" / "cache"
SN = ["低波红利", "小微", "价值", "成长", "国家", "大市值"]
DOMS = ["全市场", "沪深300", "中证500", "中证800", "中证1000", "中证2000", "创业板", "科创板", "科技", "医药", "消费", "新能源", "制造", "资源周期", "军工", "金融地产", "新兴产业", "红利"]
MAIN = "有下限 · 前10% · 平方根市值"
SPLIT = pd.Timestamp("2021-01-01")


# ---------- 8 种构造的日收益 (与第五十六轮同一构造, 缓存) ----------
def construction_daily() -> dict[str, pd.DataFrame]:
    f = CC / "construction_daily.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    import style_lib as L
    SRC = HERE.parents[1] / "style_index_monitor" / "live" / "rounds" / "r13" / "results"
    STY = ["lvd", "micro", "valq", "growth", "nation", "big"]
    P = L.build_cache(); ENG = {"有下限": L.Engine(P), "无下限": L.Engine(P, cover=None)}
    SC = {s: pd.read_parquet(SRC / f"style_score_{s}.parquet").reindex(index=P["univ"].index, columns=P["univ"].columns) for s in STY}

    def picks_top(E, score, n):
        Rv = score.values; out = []
        for k in range(len(E.e)):
            r = Rv[k]; ok = np.flatnonzero(~np.isnan(r) & E.pool[k])
            out.append(ok[np.argsort(r[ok], kind="stable")[-min(n, len(ok)):]] if len(ok) >= 2 * n else np.array([], dtype=int))
        return out

    res = {}
    for scope, cnt, wt in itertools.product(("有下限", "无下限"), ("前10%", "前100只"), ("平方根市值", "等权")):
        E = ENG[scope]; D = {}
        for s in STY:
            pk = E.picks(SC[s].rank(axis=1)) if cnt == "前10%" else picks_top(E, SC[s], 100)
            D[s] = E.index(pk, "sqrt_mv" if wt == "平方根市值" else "equal")
        R = pd.DataFrame(D); R["bench"] = E.bench.reindex(R.index)
        res[f"{scope} · {cnt} · {wt}"] = R.replace([np.inf, -np.inf], np.nan); print("构造", scope, cnt, wt, "完成", flush=True)
    f.write_bytes(pickle.dumps(res)); return res


SAMPLES: dict[str, pd.DataFrame] = {}
for nm in DOMS:
    SAMPLES[nm] = pickle.loads((DCACHE / f"domain_{nm}.pkl").read_bytes())["daily"][SN + ["域基准"]]
CON = construction_daily()
SAMPLES.update({("构造 · " + k): v for k, v in CON.items()})
# 核对: 主线构造与第五十六轮逐位一致
r56 = pd.read_csv(HERE.parent / "live" / "rounds" / "r56" / "results" / "construction_grid.csv").set_index("域")
chk = analyse(CON[MAIN], MAIN)[0]["收力度−固定 年化%"]; CHK = {"主线构造 本轮重建": chk, "第五十六轮": float(r56.loc[MAIN, "收力度−固定 年化%"])}
assert abs(chk - CHK["第五十六轮"]) < 1e-9, CHK

PAN = pd.concat([panel(R, nm) for nm, R in SAMPLES.items()], ignore_index=True)
PAN = PAN[PAN["高波动"].notna()].copy(); PAN["高波动"] = PAN["高波动"].astype(bool)
PAN["y_z"] = PAN.groupby("样本")["次月倾斜%"].transform(lambda x: x / x.std())
NAMES = list(SAMPLES)

# ---------- 维度定义 ----------
DIMS = {"市场暴露": ("市场暴露", lambda g: g["市场暴露"] < 0, "暴露为负 (多防守)", "暴露为正 (多进攻)"),
        "市场部分占比": ("市场部分占比", lambda g: g["市场部分占比"] >= g["市场部分占比"].median(), "市场部分占比高", "市场部分占比低"),
        "进攻风格个数": ("进攻风格个数", lambda g: g["进攻风格个数"] == 0, "不含进攻风格", "含进攻风格"),
        "下行占比": ("下行占比", lambda g: g["下行占比"] >= g["下行占比"].median(), "下行占比高", "下行占比低")}


def cluster_ols(df: pd.DataFrame, xcols: list[str], ycol="y_z") -> tuple[np.ndarray, np.ndarray]:
    """样本固定效应 (组内去均值) + 按月份聚类标准误。"""
    d = df.copy(); cols = xcols + [ycol]
    d[cols] = d[cols] - d.groupby("样本")[cols].transform("mean")
    X = d[xcols].to_numpy(float); y = d[ycol].to_numpy(float)
    XtX = np.linalg.inv(X.T @ X); b = XtX @ X.T @ y; e = y - X @ b
    S = np.zeros((len(xcols), len(xcols)))
    for _, idx in d.groupby("信号日").indices.items():
        u = X[idx].T @ e[idx]; S += np.outer(u, u)
    G = d["信号日"].nunique(); n, k = X.shape; adj = G / (G - 1) * (n - 1) / (n - k - len(NAMES))
    se = np.sqrt(np.diag(XtX @ S @ XtX) * adj); return b, b / se


def zs(s):
    return (s - s.mean()) / s.std()


RES, SPLITS, PANEL_REG = {}, {}, {}
for dim, (col, badf, lab_a, lab_b) in DIMS.items():
    rows = []
    for nm in NAMES:
        g = PAN[(PAN["样本"] == nm) & PAN["高波动"]]
        a = badf(g); ga, gb = g[a], g[~a]
        rows.append({"样本": nm, "高波动月数": len(g), "A组月数": len(ga), "B组月数": len(gb),
                     "A组次月倾斜%": ga["次月倾斜%"].mean(), "B组次月倾斜%": gb["次月倾斜%"].mean(),
                     "A减B%": ga["次月倾斜%"].mean() - gb["次月倾斜%"].mean(),
                     "A组大跌%": ga["大跌"].mean() * 100, "A组大涨%": ga["大涨"].mean() * 100, "B组大跌%": gb["大跌"].mean() * 100, "B组大涨%": gb["大涨"].mean() * 100,
                     "A组维度均值": ga[col].mean(), "B组维度均值": gb[col].mean()})
    T = pd.DataFrame(rows).set_index("样本"); SPLITS[dim] = T
    # 面板: 高波动 + 维度 (样本内标准化) + 交互
    d = PAN.copy(); d["X"] = d.groupby("样本")[col].transform(zs); d["H"] = d["高波动"].astype(float); d["HX"] = d["H"] * d["X"]
    b, t = cluster_ols(d, ["H", "X", "HX"]); bh, th = {}, {}
    for half, m in (("前段", d["信号日"] < SPLIT), ("后段", d["信号日"] >= SPLIT)):
        bb, tt = cluster_ols(d[m], ["H", "X", "HX"]); bh[half] = bb; th[half] = tt
    # 高波动月里该维度的总效应 = X + HX
    eff = b[1] + b[2]
    # 留一样本外推: 用其余样本估 X+HX, 预测被留样本 A减B 的符号
    hit = []
    for nm in NAMES:
        bb, _ = cluster_ols(d[d["样本"] != nm], ["H", "X", "HX"]); r = T.loc[nm]
        if r["A组月数"] >= 3 and r["B组月数"] >= 3:
            g = d[(d["样本"] == nm) & d["高波动"]]; a = badf(PAN.loc[g.index])
            pred = np.sign((bb[1] + bb[2]) * (g.loc[a, "X"].mean() - g.loc[~a, "X"].mean())); hit.append(pred == np.sign(r["A减B%"]))
    sgn = np.sign(T["A减B%"]); expect = np.sign(eff * (T["A组维度均值"] - T["B组维度均值"]).mean())
    PANEL_REG[dim] = {"高波动 系数": b[0], "高波动 t": t[0], "维度 系数": b[1], "维度 t": t[1], "交互 系数": b[2], "交互 t": t[2],
                      "高波动月里维度总效应": eff, "前段 交互 t": th["前段"][2], "后段 交互 t": th["后段"][2],
                      "前段 维度 t": th["前段"][1], "后段 维度 t": th["后段"][1],
                      "前段 总效应": bh["前段"][1] + bh["前段"][2], "后段 总效应": bh["后段"][1] + bh["后段"][2],
                      "两组差同向个数": int((sgn == expect).sum()), "有效样本数": int(sgn.ne(0).sum()),
                      "留一符号正确": int(np.sum(hit)), "留一可判样本数": len(hit)}
    print(dim, "完成", flush=True)
REG = pd.DataFrame(PANEL_REG).T

# 判据 (SPEC.4.111): |t| ≥ 2 (交互或维度主项) ∧ 同向 ≥ 20 ∧ 前后段同号 ∧ 留一 ≥ 2/3
def verdict(r):
    key = "交互" if abs(r["交互 t"]) >= abs(r["维度 t"]) else "维度"
    c1 = abs(r[f"{key} t"]) >= 2; c2 = r["两组差同向个数"] >= 20
    c3 = np.sign(r[f"前段 {key} t"]) == np.sign(r[f"后段 {key} t"]); c4 = r["留一符号正确"] >= 2 / 3 * r["留一可判样本数"]
    return pd.Series({"主看项": key, "t≥2": c1, "同向≥20": c2, "前后段同号": c3, "留一≥2/3": c4, "通过": bool(c1 and c2 and c3 and c4)})


VER = REG.apply(verdict, axis=1)

# ---------- 横截面: 维度能否解释域差异 ----------
XS = []
for nm in NAMES:
    g = PAN[PAN["样本"] == nm]; h = g[g["高波动"]]
    XS.append({"样本": nm, "高波动减其余 次月倾斜%": h["次月倾斜%"].mean() - g.loc[~g["高波动"], "次月倾斜%"].mean(),
               "高波动 大跌%": h["大跌"].mean() * 100, "高波动 大涨%": h["大涨"].mean() * 100,
               **{f"高波动月 {c}": h[c].mean() for c in ("市场暴露", "市场部分占比", "进攻风格个数", "下行占比")},
               "高波动月 暴露为负占比%": (h["市场暴露"] < 0).mean() * 100,
               "高波动月 基准次月%": h["基准次月%"].mean(), "其余月 基准次月%": g.loc[~g["高波动"], "基准次月%"].mean(),
               "高波动月 基准次月偏度": h["基准次月%"].skew()})
XS = pd.DataFrame(XS).set_index("样本")
XS["大跌减大涨"] = XS["高波动 大跌%"] - XS["高波动 大涨%"]
XCORR = {c: {"对 高波动减其余 秩相关": float(XS[f"高波动月 {c}"].rank().corr(XS["高波动减其余 次月倾斜%"].rank())),
             "对 大跌减大涨 秩相关": float(XS[f"高波动月 {c}"].rank().corr(XS["大跌减大涨"].rank()))} for c in ("市场暴露", "市场部分占比", "进攻风格个数", "下行占比")}

# ---------- 机制核对: 次月倾斜 ≈ 事前暴露 × 基准次月 ----------
MECH = []
for nm in NAMES:
    for lab, m in (("高波动月", True), ("其余月", False)):
        g = PAN[(PAN["样本"] == nm) & (PAN["高波动"] == m)]
        pr = g["市场暴露"] * g["基准次月%"]; y = g["次月倾斜%"]
        MECH.append({"样本": nm, "月份": lab, "月数": len(g), "解释比例%": float((1 - (y - pr).var() / y.var()) * 100),
                     "暴露×基准 与次月倾斜 相关": float(pr.corr(y))})
MECH = pd.DataFrame(MECH)
# 合并: 高波动月里基准次月收益的分布 (按信号日去重, 用中证全指口径的构造基准)
mb = PAN[(PAN["样本"] == "构造 · " + MAIN)]
BENCH = {lab: {"月数": int(len(g)), "均值%": float(g["基准次月%"].mean()), "偏度": float(g["基准次月%"].skew()),
               "上涨占比%": float((g["基准次月%"] > 0).mean() * 100)} for lab, g in (("高波动月", mb[mb["高波动"]]), ("其余月", mb[~mb["高波动"]]))}
# 合并的四格: 高波动 × 暴露符号 × 基准次月涨跌
Q4 = PAN[PAN["高波动"]].assign(暴露=np.where(PAN.loc[PAN["高波动"], "市场暴露"] < 0, "负", "正"),
                               市场=np.where(PAN.loc[PAN["高波动"], "基准次月%"] > 0, "涨", "跌")).groupby(["暴露", "市场"])["次月倾斜%"].agg(["count", "mean"])

# ---------- 合并时序: 高波动月按暴露符号分组, 次月倾斜收益 (各样本同月平均) ----------
hv = PAN[PAN["高波动"]].copy(); hv["暴露组"] = np.where(hv["市场暴露"] < 0, "暴露为负", "暴露为正")
TS = hv.groupby(["信号日", "暴露组"])["次月倾斜%"].mean().unstack()
TSN = hv.groupby(["信号日", "暴露组"]).size().unstack().fillna(0)

PAN.to_parquet(OUT / "panel.parquet"); REG.to_csv(OUT / "panel_regression.csv", encoding="utf-8-sig"); VER.to_csv(OUT / "verdict.csv", encoding="utf-8-sig")
for dim, T in SPLITS.items():
    T.to_csv(OUT / f"split_{dim}.csv", encoding="utf-8-sig")
XS.to_csv(OUT / "cross_section.csv", encoding="utf-8-sig"); MECH.to_csv(OUT / "mechanism.csv", index=False, encoding="utf-8-sig")
pickle.dump({"TS": TS, "TSN": TSN, "Q4": Q4}, open(OUT / "series.pkl", "wb"))
(OUT / "r57_summary.json").write_text(json.dumps({"核对": CHK, "横截面秩相关": XCORR, "基准次月分布": BENCH,
                                                  "解释比例中位数": MECH.groupby("月份")["解释比例%"].median().to_dict()}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 40)
print(REG.round(2).to_string()); print(VER.to_string())
for dim, T in SPLITS.items():
    print("\n==", dim); print(T[["高波动月数", "A组月数", "B组月数", "A组次月倾斜%", "B组次月倾斜%", "A减B%", "A组大跌%", "A组大涨%", "B组大跌%", "B组大涨%"]].round(2).to_string())
print(XS.round(2).to_string()); print(json.dumps(XCORR, ensure_ascii=False, indent=1))
print(MECH.pivot(index="样本", columns="月份", values="解释比例%").round(1).to_string()); print(json.dumps(BENCH, ensure_ascii=False, indent=1)); print(Q4.round(2))
