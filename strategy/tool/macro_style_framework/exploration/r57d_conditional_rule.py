"""第五十七轮 (SPEC.4.111 登记的「若某维度通过, 描述按该维度条件收仓」): 只在「只持防守风格」时按波动收倾斜, 含进攻风格时满力度。
对比: 原收力度规则、同平均力度的固定倾斜。毛收益 + 配置换手费 (与第五十五轮同口径)。描述性, 不作为采纳依据。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r57d_conditional_rule.py"""
import json
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

assert os.environ.get("STYLE_LIVE") == "1"
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import eval_lib as EV  # noqa: E402
from vol_slope_lib import COST, EW, OFFENSIVE, core  # noqa: E402

R57 = HERE.parent / "live" / "rounds" / "r57"; DC = HERE.parent / "live" / "rounds" / "r22" / "cache"
SN = ["低波红利", "小微", "价值", "成长", "国家", "大市值"]
DOMS = ["全市场", "沪深300", "中证500", "中证800", "中证1000", "中证2000", "创业板", "科创板", "科技", "医药", "消费", "新能源", "制造", "资源周期", "军工", "金融地产", "新兴产业", "红利"]
S = {nm: pickle.loads((DC / f"domain_{nm}.pkl").read_bytes())["daily"][SN + ["域基准"]] for nm in DOMS}
S.update({"构造 · " + k: v for k, v in pickle.loads((R57 / "cache" / "construction_daily.pkl").read_bytes()).items()})
rows, SER = [], {}
for nm, R in S.items():
    c = core(R); HG, D, KE, IDX, lam, Tsel = c["HG"], c["D"], c["KE"], c["IDX"], c["lam"], c["Tsel"]; D0 = np.nan_to_num(D)
    defo = np.array([t is not None and not any(i in OFFENSIVE for i in t) for t in Tsel])
    lc = np.where(defo, lam, 1.0)

    def run(W):
        Wv = W[KE]; turn = np.r_[0.0, np.abs(np.diff(Wv, axis=0)).sum(1) / 2]
        return pd.Series(np.log1p((Wv * HG[KE, :6]).sum(1) - turn * COST) - np.log1p(HG[KE, 6]), index=IDX)

    def dd(x):
        nv = x.cumsum(); return float((nv - nv.cummax()).min() * 100)

    x_c = run(EW + lc[:, None] * D0); x_o = run(EW + lam[:, None] * D0)
    x_fc = run(EW + float(lc[KE].mean()) * D0); x_fo = run(EW + float(lam[KE].mean()) * D0)
    d_c, d_o, d_co = x_c - x_fc, x_o - x_fo, x_c - x_o
    rows.append({"样本": nm, "条件收 平均λ": float(lc[KE].mean()), "原规则 平均λ": float(lam[KE].mean()),
                 "条件收−固定 年化%": float(d_c.mean() * 1200), "条件收−固定 t": EV.nw_t(d_c.to_numpy()),
                 "原规则−固定 年化%": float(d_o.mean() * 1200), "原规则−固定 t": EV.nw_t(d_o.to_numpy()),
                 "条件收−原规则 年化%": float(d_co.mean() * 1200), "条件收−原规则 t": EV.nw_t(d_co.to_numpy()),
                 "条件收 最大回撤%": dd(x_c), "原规则 最大回撤%": dd(x_o), "条件收对应固定 最大回撤%": dd(x_fc)})
    SER[nm] = pd.DataFrame({"条件收−固定": d_c, "原规则−固定": d_o})
T = pd.DataFrame(rows).set_index("样本")
dom = T.loc[DOMS]; con = T.drop(index=DOMS)
avg_c = pd.DataFrame({k: v["条件收−固定"] for k, v in SER.items() if k in DOMS}).mean(axis=1).dropna()
avg_o = pd.DataFrame({k: v["原规则−固定"] for k, v in SER.items() if k in DOMS}).mean(axis=1).dropna()
SUM = {"18 域 条件收增量为正": int((dom["条件收−固定 年化%"] > 0).sum()), "18 域 条件收 t≥2": int((dom["条件收−固定 t"] >= 2).sum()),
       "18 域 原规则增量为正": int((dom["原规则−固定 年化%"] > 0).sum()),
       "18 域逐月平均 条件收增量%": float(avg_c.mean() * 1200), "t": EV.nw_t(avg_c.to_numpy()),
       "18 域逐月平均 原规则增量%": float(avg_o.mean() * 1200), "原规则 t": EV.nw_t(avg_o.to_numpy()),
       "8 构造 条件收增量为正": int((con["条件收−固定 年化%"] > 0).sum()), "8 构造 原规则增量为正": int((con["原规则−固定 年化%"] > 0).sum())}
T.to_csv(R57 / "results" / "conditional_rule.csv", encoding="utf-8-sig"); pickle.dump(SER, open(R57 / "results" / "conditional_rule_series.pkl", "wb"))
(R57 / "results" / "r57d_summary.json").write_text(json.dumps(SUM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); print(T.round(2).to_string()); print(json.dumps(SUM, ensure_ascii=False, indent=1, default=float))
