"""第五十一轮 (SPEC.4.100, 诊断, 描述性): 六风格等权的信息比率是否被高估, 以及各候选策略单独的风险收益特征。
一、等权是否过度解释
  1 风格指数自身的换手与费用 (此前所有轮次的风格指数都不扣指数内部调仓费)
  2 无观点的朴素对照: 同一引擎、Barra 十个风格因子两端各取 10% (20 条, 不带方向判断) 的等权
  3 教科书方向的朴素六风格: 小市值、低贝塔、动量、低残差波动、高账面市值比、高盈利收益率
  4 随机对照: 每月在可选池里随机取 10% 的六条指数 × 100 次
  5 分段与绝对夏普
二、各策略单独的风险收益 (扣指数内部换手费 + 配置换手费): 六风格等权、单风格、跟踪满仓、跟踪 + 按波动收倾斜、反风格价差倾斜、多策略合成。
输出 live/rounds/r51/results/。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r51_ew_overfit_diag.py"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

assert os.environ.get("STYLE_LIVE") == "1", "须在延伸样本上运行 (STYLE_LIVE=1)"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1] / "style_index_monitor" / "exploration"))
import eval_lib as EV  # noqa: E402
import style_lib as L  # noqa: E402
import style_index_net as SN  # noqa: E402

OUT = HERE.parent / "live" / "rounds" / "r51" / "results"; OUT.mkdir(parents=True, exist_ok=True)
SRC = HERE.parents[1] / "style_index_monitor" / "live" / "rounds" / "r13" / "results"
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]; CN = dict(zip(STY, ["低波红利", "小微", "价值", "成长", "国家", "大市值"]))
C1 = 0.0015                                   # 单边费率 (P13)
P = L.build_cache(); E = L.Engine(P)
NOUT = len(E.out_days)


def index_net(picks, weight="sqrt_mv"):
    """返回 (毛日收益, 净日收益, 每期单边换手); 实现见 style_index_net.build_index。"""
    bk = SN.build_index(E, picks, weight, C1)
    return bk.gross, bk.net, bk.turn


IDXG, IDXN, TURN = {}, {}, {}
for s in STY:
    sc = pd.read_parquet(SRC / f"style_score_{s}.parquet").reindex(index=P["univ"].index, columns=P["univ"].columns)
    IDXG[s], IDXN[s], TURN[s] = index_net(E.picks(sc.rank(axis=1)))
arc = pd.read_csv(SRC / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
assert max(float((IDXG[s] - arc[s].reindex(IDXG[s].index)).abs().max()) for s in STY) < 1e-12
# 朴素对照
BAR = {}
for b in L.BARRA:
    X = P["B"][b].reindex(index=P["univ"].index, columns=P["univ"].columns).where(P["univ"])
    for sgn, tag in ((1, "高"), (-1, "低")):
        _, BAR[f"{b}·{tag}"], _ = index_net(E.picks((sgn * X).rank(axis=1)))
TEXT = {"小市值": "size·低", "低贝塔": "beta·低", "动量": "momentum·高", "低残差波动": "residual_volatility·低", "高账面市值比": "book_to_price·高", "高盈利收益率": "earnings_yield·高"}
rng = np.random.default_rng(20261129); RAND = []
for i in range(100):
    six = []
    for j in range(6):
        Rm = pd.DataFrame(rng.random(P["univ"].shape), index=P["univ"].index, columns=P["univ"].columns).where(P["univ"])
        six.append(index_net(E.picks(Rm))[1])
    RAND.append(six)

# 月度持有期 (同第四十九 / 五十轮)
DAYS = E.out_days; SIG = DAYS.to_series().groupby(DAYS.to_period("M")).max()
SIG = pd.DatetimeIndex(SIG[SIG.dt.to_period("M") < DAYS[-1].to_period("M")].to_numpy()); POS = DAYS.get_indexer(SIG)


def monthly(D: dict) -> pd.DataFrame:
    df = pd.DataFrame(D).reindex(DAYS); A = df.to_numpy(); rows = []
    for k in range(len(SIG) - 1):
        a, b = POS[k] + 1, POS[k + 1] + 1
        rows.append(np.prod(1 + A[a + 1: b + 1], axis=0) - 1)
    return pd.DataFrame(rows, index=SIG[:-1], columns=df.columns).loc["2013-01-01":]


BM = monthly({"bench": E.bench})["bench"]


def ew_monthly(M: pd.DataFrame) -> pd.Series:
    return M.mean(axis=1)


def lx(r):
    return np.log1p(r) - np.log1p(BM)


def stats(x: pd.Series) -> dict:
    nav = x.cumsum(); n5 = int(np.ceil(0.05 * len(x)))
    return {"年化%": x.mean() * 1200, "跟踪误差%": x.std() * np.sqrt(12) * 100, "信息比率": x.mean() / x.std() * np.sqrt(12),
            "NW t": EV.nw_t(x.to_numpy()), "最大回撤%": float((nav - nav.cummax()).min() * 100),
            "最差12月%": float(x.rolling(12).sum().min() * 100), "最差5%月均%": float(np.sort(x.to_numpy())[:n5].mean() * 100),
            "月胜率%": float((x > 0).mean() * 100)}


MG, MN = monthly(IDXG), monthly(IDXN)
ROWS = {"六风格等权 · 不扣指数内费 (此前口径)": stats(lx(ew_monthly(MG[STY]))), "六风格等权 · 扣指数内费": stats(lx(ew_monthly(MN[STY])))}
MB = monthly(BAR)
ROWS["朴素 · Barra 十因子两端 20 条等权 (无方向)"] = stats(lx(ew_monthly(MB)))
ROWS["朴素 · 教科书方向六风格等权"] = stats(lx(ew_monthly(MB[list(TEXT.values())])))
rr = []
for six in RAND:
    rr.append(stats(lx(ew_monthly(monthly(dict(enumerate(six)))))))
RR = pd.DataFrame(rr)
ROWS["随机六条 · 100 次中位数"] = RR.median().to_dict()
ROWS["随机六条 · 100 次 95% 分位"] = RR.quantile(0.95).to_dict()
T1 = pd.DataFrame(ROWS).T
TURN_T = pd.DataFrame({CN[s]: {"月均单边换手%": TURN[s][1:].mean() * 100, "年化费用%": TURN[s][1:].mean() * 2 * C1 * 12 * 100,
                               "年化超额 毛%": lx(MG[s]).mean() * 1200, "年化超额 净%": lx(MN[s]).mean() * 1200} for s in STY}).T
PER = {}
x_ew = lx(ew_monthly(MN[STY]))
for nm, (a, b) in {"2013–2016": ("2013", "2016"), "2017–2020": ("2017", "2020"), "2021–2026": ("2021", "2026")}.items():
    PER[nm] = {k: v for k, v in stats(x_ew.loc[a:b]).items() if k in ("年化%", "信息比率", "最大回撤%")}
# 绝对夏普 (无风险利率记 0, 日收益)
dEW = pd.DataFrame(IDXN)[STY].mean(axis=1)                 # 日度等权近似
ABS = {"六风格等权(扣费) 年化收益%": float(dEW.loc["2013-02":].mean() * 252 * 100), "六风格等权 年化波动%": float(dEW.loc["2013-02":].std() * np.sqrt(252) * 100),
       "中证全指全收益 年化收益%": float(E.bench.loc["2013-02":].mean() * 252 * 100), "中证全指 年化波动%": float(E.bench.loc["2013-02":].std() * np.sqrt(252) * 100)}
ABS["六风格等权 夏普(无风险=0)"] = ABS["六风格等权(扣费) 年化收益%"] / ABS["六风格等权 年化波动%"]
ABS["中证全指 夏普(无风险=0)"] = ABS["中证全指全收益 年化收益%"] / ABS["中证全指 年化波动%"]

# ── 二、各策略单独的风险收益 (扣指数内费 + 配置换手费) ──
src50 = (HERE / "r50_risk_response.py").read_text(encoding="utf-8").split("B = build(RD)")[0]
ns: dict = {"__file__": str(HERE / "r50_risk_response.py")}
exec(compile(src50, "r50_prefix", "exec"), ns)               # 复用第五十轮的信号与规则定义 (只用信号日及之前的毛收益)
B50 = ns["build"](ns["RD"]); SIG50 = ns["SIG"]; EWW = ns["EWW"]
assert (SIG50[:-1] == pd.DatetimeIndex(ns["SIG"][:-1])).all()
HN = MN[STY].reindex(SIG50).to_numpy(); HB = BM.reindex(SIG50).to_numpy()
EVAL = np.isfinite(HB) & np.isfinite(HN).all(1)


def strat(W: np.ndarray) -> pd.Series:
    W = W[EVAL]; turn = np.r_[0.0, np.abs(np.diff(W, axis=0)).sum(1) / 2]
    net = (W * HN[EVAL]).sum(1) - turn * 2 * C1
    return pd.Series(np.log1p(net) - np.log1p(HB[EVAL]), index=SIG50[EVAL])


def alloc_turn(W):
    W = W[EVAL]; return float(np.abs(np.diff(W, axis=0)).sum(1).mean() / 2 * 12 * 100)


D = B50["D"]; SG = {}
SG["六风格等权"] = EWW
for i, s in enumerate(STY):
    w = np.zeros((len(SIG50), 6)); w[:, i] = 1; SG[f"单风格 · {CN[s]}"] = w
for key in ("T3", "T12"):
    SG[f"跟踪 {key[1:]} 个月 · 满仓"] = EWW + np.nan_to_num(D[key])
    SG[f"跟踪 {key[1:]} 个月 · 按波动收倾斜"] = B50["rules"][("1·波动 63 日 (第四十九轮)", key)]["W"]
SG["反风格价差倾斜"] = EWW + np.nan_to_num(D["C"])
SG["多策略合成 (第五十轮)"] = B50["combo"]["W"]
NETS = {k: strat(v) for k, v in SG.items()}
ew = NETS["六风格等权"]
EPI = {"2015 下半年股灾": ("2015-06", "2016-01"), "2021 年春抱团瓦解": ("2021-02", "2021-03"), "2024 年初小微急跌": ("2024-01", "2024-02"), "2017 白马行情": ("2017-01", "2017-12")}
T2 = {}
for k, x in NETS.items():
    row = stats(x); row["年均配置换手%"] = alloc_turn(SG[k]); row["与等权超额相关"] = float(x.corr(ew)) if k != "六风格等权" else 1.0
    d = x - ew; row["对等权 年化%"] = d.mean() * 1200; row["对等权 t"] = EV.nw_t(d.to_numpy()) if k != "六风格等权" else np.nan
    for e, (a, b) in EPI.items():
        row[f"{e}%"] = float(x.loc[a:b].sum() * 100)
    T2[k] = row
T2 = pd.DataFrame(T2).T
YR = pd.DataFrame(NETS).groupby(lambda t: t.year).sum() * 100

T1.to_csv(OUT / "ew_overfit_controls.csv", encoding="utf-8-sig"); TURN_T.to_csv(OUT / "style_index_turnover.csv", encoding="utf-8-sig")
pd.DataFrame(PER).T.to_csv(OUT / "ew_by_period.csv", encoding="utf-8-sig"); RR.to_csv(OUT / "random_six_draws.csv", encoding="utf-8-sig")
T2.to_csv(OUT / "strategy_profiles.csv", encoding="utf-8-sig"); YR.to_csv(OUT / "strategy_yearly.csv", encoding="utf-8-sig")
pd.DataFrame(NETS).to_csv(OUT / "strategy_monthly_excess.csv", encoding="utf-8-sig")
pd.DataFrame({"六风格等权 净": lx(ew_monthly(MN[STY])), "六风格等权 毛": lx(ew_monthly(MG[STY])), "朴素 20 条": lx(ew_monthly(MB)),
              "教科书六风格": lx(ew_monthly(MB[list(TEXT.values())]))}).to_csv(OUT / "ew_controls_monthly.csv", encoding="utf-8-sig")
(OUT / "r51_summary.json").write_text(json.dumps({"绝对夏普": ABS, "样本": [str(ew.index[0].date()), str(ew.index[-1].date()), len(ew)]},
                                                  ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
print(TURN_T.round(2).to_string()); print(T1.round(2).to_string()); print(pd.DataFrame(PER).T.round(2).to_string())
print(json.dumps(ABS, ensure_ascii=False, default=float)); print(T2.round(2).to_string()); print(YR.round(1).to_string())
