"""第五十五轮 (SPEC.4.107, 描述性): 倾斜波动的崩盘斜率与按波动收倾斜在 18 个投资域中是否都成立。
数据: 第二十二轮缓存的域内风格组合日收益 (六风格 + 域基准, 毛收益)。每个域内: 风格动量倾斜 (过去 12 个月相对域基准最强 2 个 − 等权)、
倾斜 63 日波动分组的崩盘频率与次月收益、按波动收倾斜对同平均力度固定的增量、熊市里对域基准的上行 / 下行斜率。
另以主线六风格指数 (全市场, 相对中证全指) 作参照行。输出 live/rounds/r55/results/。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r55_domain_vol_slope.py"""
from __future__ import annotations

import json
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

assert os.environ.get("STYLE_LIVE") == "1", "须在延伸样本上运行 (STYLE_LIVE=1)"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_lib as EV  # noqa: E402
from vol_slope_lib import analyse  # noqa: E402

OUT = HERE.parent / "live" / "rounds" / "r55" / "results"; OUT.mkdir(parents=True, exist_ok=True)
CACHE = HERE.parent / "live" / "rounds" / "r22" / "cache"
SN = ["低波红利", "小微", "价值", "成长", "国家", "大市值"]
DOMS = ["全市场", "沪深300", "中证500", "中证800", "中证1000", "中证2000", "创业板", "科创板", "科技", "医药", "消费", "新能源", "制造", "资源周期", "军工", "金融地产", "新兴产业", "红利"]


ROWS, SER = [], {}
main = pd.read_csv(HERE.parents[1] / "style_index_monitor" / "live" / "rounds" / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
row, ser = analyse(main[["lvd", "micro", "valq", "growth", "nation", "big", "bench"]], "主线 · 六风格指数 (相对中证全指)"); ROWS.append(row); SER[row["域"]] = ser
for nm in DOMS:
    o = pickle.loads((CACHE / f"domain_{nm}.pkl").read_bytes())
    Rd = o["daily"][SN + ["域基准"]]
    row, ser = analyse(Rd, nm); row["域内组合持股数"] = o["N"]; ROWS.append(row); SER[nm] = ser
RES = pd.DataFrame(ROWS)
dom = RES.iloc[1:]
SUMM = {"域数": len(dom), "崩盘斜率为负(高减低<0)": int((dom["高减低 t"] < 0).sum()), "高减低 t ≤ −2": int((dom["高减低 t"] <= -2).sum()),
        "高组崩盘频率 > 低组": int((dom["崩盘频率 高组%"] > dom["崩盘频率 低组%"]).sum()), "秩相关为负": int((dom["波动与次月倾斜 秩相关"] < 0).sum()),
        "收力度增量为正": int((dom["收力度−固定 年化%"] > 0).sum()), "收力度增量 t ≥ 2": int((dom["收力度−固定 t"] >= 2).sum()),
        "三项风险都变好": int(dom["三项风险都变好"].sum()), "熊市上行斜率为负": int((dom["熊市 上行斜率"] < 0).sum()),
        "18 域平均 高减低 t": float(dom["高减低 t"].mean()), "18 域平均 收力度增量%": float(dom["收力度−固定 年化%"].mean())}
# 合并检验: 18 域的「收力度 − 固定」逐月平均 (域高度重叠, 只作描述)
P = pd.DataFrame({k: v["收力度−固定"] for k, v in SER.items() if k in DOMS})
avg = P.mean(axis=1).dropna(); SUMM["18 域逐月平均 收力度增量%"] = float(avg.mean() * 1200); SUMM["18 域逐月平均 t"] = EV.nw_t(avg.to_numpy())
SUMM["18 域收力度增量的平均两两相关"] = float(P.corr().where(~np.eye(len(P.columns), dtype=bool)).stack().mean())
RES.to_csv(OUT / "domain_vol_slope.csv", index=False, encoding="utf-8-sig")
pd.DataFrame({k: v["收力度−固定"] for k, v in SER.items()}).to_csv(OUT / "timing_increment_monthly.csv", encoding="utf-8-sig")
pickle.dump(SER, open(OUT / "series.pkl", "wb"))
(OUT / "r55_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 50)
print(RES[["域", "起", "月数", "崩盘频率 低组%", "崩盘频率 高组%", "次月倾斜 低组%", "次月倾斜 高组%", "高减低 t", "波动与次月倾斜 秩相关", "收力度−固定 年化%", "收力度−固定 t",
           "规则 最大回撤%", "固定 最大回撤%", "三项风险都变好", "规则 对等权 年化%", "熊市 上行斜率", "熊市 下行斜率", "熊市 上行 t"]].round(2).to_string())
print(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float))
