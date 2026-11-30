"""第五十轮之一 (SPEC.4.97, 描述性诊断): 六风格等权为什么跑赢中证全指 —— 把超额拆成 加权方式 / 风格选股 / 等权再平衡。
对照组合用风格指数的同一引擎 (style_lib.Engine, 同一可选池、同一换仓日、同样不扣费):
  ① 全池·市值加权   ② 全池·平方根市值加权 (= 风格指数的加权方式, 不选股)   ③ 全池·等权
  ④ 六条风格指数 (从得分重建, 与存档逐日核对)   ⑤ 六风格等权 (月度再平衡)
拆解 (月度对数超额, 相对中证全指全收益): ⑤ = [② − 基准] + [六风格平均 − ②] + [⑤ − 六风格平均]
                                            加权方式      风格选股          等权再平衡
输出 live/rounds/r50/results/ew_excess_decomp.csv / .json。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r50_ew_excess_decomp.py"""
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

OUT = HERE.parent / "live" / "rounds" / "r50" / "results"; OUT.mkdir(parents=True, exist_ok=True)
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]; CN = dict(zip(STY, ["低波红利", "小微", "价值", "成长", "国家", "大市值"]))
SRC = HERE.parents[1] / "style_index_monitor" / "live" / "rounds" / "r13" / "results"

P = L.build_cache(); E = L.Engine(P)
D = {}
for s in STY:
    sc = pd.read_parquet(SRC / f"style_score_{s}.parquet").reindex(index=P["univ"].index, columns=P["univ"].columns)
    D[s] = E.index(E.picks(sc.rank(axis=1)))
arc = pd.read_csv(SRC / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
gap = {s: float((D[s] - arc[s].reindex(D[s].index)).abs().max()) for s in STY}
print("与存档逐日最大差:", gap)
D["pool_mv"] = E.index_from_mask(E.pool, "mv")
D["pool_sqrt"] = E.index_from_mask(E.pool, "sqrt_mv")
D["pool_eq"] = E.index_from_mask(E.pool, "equal")
D["bench"] = E.bench
R = pd.DataFrame(D).dropna()

# 月度持有期 (与第四十九轮同一日历: 月末信号, 次月首个交易日收盘换仓; 信号 2013-01 起)
DAYS = R.index; SIG = DAYS.to_series().groupby(DAYS.to_period("M")).max()
SIG = pd.DatetimeIndex(SIG[SIG.dt.to_period("M") < DAYS[-1].to_period("M")].to_numpy()); POS = DAYS.get_indexer(SIG)
A = R.to_numpy(); rows = []
for k in range(len(SIG) - 1):
    if SIG[k] < pd.Timestamp("2013-01-01"):
        continue
    a, b = POS[k] + 1, POS[k + 1] + 1
    rows.append(pd.Series(np.prod(1 + A[a + 1: b + 1], axis=0) - 1, index=R.columns, name=SIG[k]))
M = pd.DataFrame(rows)
LX = np.log1p(M.drop(columns="bench")).sub(np.log1p(M["bench"]), axis=0)      # 对数超额
LX["ew6"] = np.log1p(M[STY].mean(axis=1)) - np.log1p(M["bench"])
LX["avg6"] = LX[STY].mean(axis=1)


def stat(x):
    x = x.to_numpy(); h1 = LX.index < EV.H2
    return {"年化%": x.mean() * 1200, "NW t": EV.nw_t(x), "前段%": x[h1].mean() * 1200, "后段%": x[~h1].mean() * 1200,
            "跟踪误差%": x.std(ddof=1) * np.sqrt(12) * 100}


parts = {"全池·市值加权 − 基准": LX["pool_mv"], "全池·等权 − 基准": LX["pool_eq"],
         "① 加权方式 (全池·平方根市值 − 基准)": LX["pool_sqrt"],
         "② 风格选股 (六风格平均 − 全池·平方根市值)": LX["avg6"] - LX["pool_sqrt"],
         "③ 等权再平衡 (六风格等权 − 六风格平均)": LX["ew6"] - LX["avg6"],
         "合计 = 六风格等权 − 基准": LX["ew6"]}
parts.update({f"选股·{CN[s]} (指数 − 全池·平方根市值)": LX[s] - LX["pool_sqrt"] for s in STY})
T = pd.DataFrame({k: stat(v) for k, v in parts.items()}).T
# 六风格等权的超额对「平方根加权的规模倾斜」回归: 去掉规模倾斜后还剩多少
y = LX["ew6"].to_numpy(); x = LX["pool_sqrt"].to_numpy(); X = np.c_[np.ones_like(x), x]
beta = np.linalg.lstsq(X, y, rcond=None)[0]; res = y - X @ beta
reg = {"截距 年化%": beta[0] * 1200, "截距 NW t": EV.nw_t(res + beta[0]), "对规模倾斜的斜率": beta[1],
       "R2": 1 - res.var() / y.var(), "月数": len(y), "起止": [str(LX.index[0].date()), str(LX.index[-1].date())]}
T.to_csv(OUT / "ew_excess_decomp.csv", encoding="utf-8-sig")
yr = (LX[["pool_sqrt", "avg6", "ew6"]].assign(选股=LX["avg6"] - LX["pool_sqrt"], 再平衡=LX["ew6"] - LX["avg6"])
      .groupby(LX.index.year).sum() * 100)
yr.to_csv(OUT / "ew_excess_decomp_yearly.csv", encoding="utf-8-sig")
(OUT / "ew_excess_decomp.json").write_text(json.dumps({"重建与存档最大差": gap, "回归": reg}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print(T.round(2).to_string()); print(json.dumps(reg, ensure_ascii=False, default=float)); print(yr.round(1).to_string())
