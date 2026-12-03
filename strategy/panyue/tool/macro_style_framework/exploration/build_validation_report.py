"""汇总 r1–r3 结果 → 网页版验证报告 (rounds/report/validation_report.html)。

只做读取与排版, 不做新的统计计算; 所有数字来自各轮 results/ 下的 json / csv。
用法: .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/build_validation_report.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[1] / "rounds"
R1, R2, R3 = BASE / "r1" / "results", BASE / "r2" / "results", BASE / "r3" / "results"
OUT = BASE / "report"
OUT.mkdir(parents=True, exist_ok=True)
STYLES = ["lvd", "micro", "valq", "growth"]
CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长"}
SW = {801010: "农林牧渔", 801030: "基础化工", 801040: "钢铁", 801050: "有色金属", 801080: "电子", 801110: "家用电器", 801120: "食品饮料",
      801130: "纺织服饰", 801140: "轻工制造", 801150: "医药生物", 801160: "公用事业", 801170: "交通运输", 801180: "房地产", 801200: "商贸零售",
      801210: "社会服务", 801230: "综合", 801710: "建筑材料", 801720: "建筑装饰", 801730: "电力设备", 801740: "国防军工", 801750: "计算机",
      801760: "传媒", 801770: "通信", 801780: "银行", 801790: "非银金融", 801880: "汽车", 801890: "机械设备", 801950: "煤炭", 801960: "石油石化",
      801970: "环保", 801980: "美容护理"}
J = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))  # noqa: E731
r1, r2, r2b, r2c, r2d, r3 = J(R1 / "r1_summary.json"), J(R2 / "r2_summary.json"), J(R2 / "r2b_summary.json"), J(R2 / "r2c_summary.json"), J(R2 / "r2d_summary.json"), J(R3 / "r3_summary.json")
r3b = J(R3 / "r3b_summary.json") if (R3 / "r3b_summary.json").exists() else None
rnd = lambda s, k=2: [None if pd.isna(v) else round(float(v), k) for v in s]  # noqa: E731
D: dict = {}

q = pd.read_csv(R1 / "r1_series_quarterly.csv", index_col=0, parse_dates=True).loc["2005":"2026-06-30"]
D["macro"] = {"x": [d.strftime("%Y-%m") for d in q.index], "gdp": rnd(q["nominal_gdp_yoy"]), "odc": rnd(q["odc_assets_yoy"]), "large": rnd(q["large_banks_yoy"])}
mix = pd.read_csv(R1 / "r1_odc_asset_mix.csv", index_col=0, parse_dates=True)
mix = mix[(mix.index.month == 12) | (mix.index == mix.index[-1])].loc["2006":]
D["mix"] = {"x": [d.strftime("%Y-%m") for d in mix.index], "gov": rnd(mix["gov"], 1), "corp": rnd(mix["corp"], 1), "household": rnd(mix["household"], 1)}

nav = pd.read_csv(R2 / "style_index_nav_daily.csv", index_col=0, parse_dates=True).resample("ME").last()
rel = nav[STYLES].div(nav["bench"], axis=0)
rel = rel / rel.iloc[0]
D["rel"] = {"x": [d.strftime("%Y-%m") for d in rel.index], **{s: rnd(rel[s], 3) for s in STYLES}}
xs = pd.read_csv(R2 / "xs_r2_monthly.csv", index_col=0, parse_dates=True).rolling(12).mean().dropna()
D["xs"] = {"x": [d.strftime("%Y-%m") for d in xs.index], "four": rnd(xs["M4_four_style"] * 100, 1), "barra": rnd(xs["MB_barra10"] * 100, 1), "two": rnd(xs["M2_size_bp"] * 100, 1)}
ts = pd.read_csv(R2 / "ts_r2_weekly.csv")
sw = ts[ts.group == "sw1"].copy()
sw["nm"] = sw["name"].astype(int).map(SW)
sw = sw.dropna(subset=["nm"]).sort_values("r2")
D["ts_sw"] = {"y": sw["nm"].tolist(), "v": rnd(sw["r2"] * 100, 0)}
br = ts[ts.group == "broad"].sort_values("r2")
D["ts_broad"] = {"y": br["name"].tolist(), "v": rnd(br["r2"] * 100, 0)}
D["stages"] = pd.read_csv(R2 / "stage_table.csv").to_dict("records")
dec = r2b["return_decomposition"]
D["dec"] = {"y": list(dec.keys()), "val": [dec[k]["valuation_change_pct"] for k in dec], "acc": [dec[k]["fundamental_accrual_pct"] for k in dec],
            "ret": [dec[k]["ann_log_ret_pct"] for k in dec], "dy": [dec[k]["avg_dividend_yield_pct"] for k in dec]}
link = pd.read_csv(R2 / "macro_style_link.csv")
D["link"] = {"rows": [{"macro": m, **{s: round(float(link[(link.macro == m) & (link["style"] == s)]["t"].iloc[0]), 2) for s in STYLES}} for m in link.macro.unique()]}
lab = pd.read_csv(R3 / "factor_style_labels.csv", index_col=0)
hist, edges = np.histogram(lab["r2"].astype(float), bins=np.linspace(0, 1, 11))
D["r2hist"] = {"x": [f"{int(a * 100)}–{int(b * 100)}%" for a, b in zip(edges[:-1], edges[1:])], "v": hist.tolist()}
D["dom"] = r3["explain"]["dominant_signed_counts"]
rot = pd.read_csv(R3 / "rotation_oos_monthly.csv", index_col=0, parse_dates=True)
cum = lambda s: rnd(((1 + s.fillna(0)).cumprod() - 1) * 100, 1)  # noqa: E731
D["rot"] = {"x": [d.strftime("%Y-%m") for d in rot.index], "all": cum(rot["all_ew"]), "oracle": cum(rot["oracle"]), "mom1": cum(rot["mom1"]), "mom3": cum(rot["mom3"])}
if r3b:
    t20 = pd.read_csv(R3 / "domain_top20_oos_excess_monthly.csv", index_col=0, parse_dates=True)
    D["dom20"] = {"x": [d.strftime("%Y-%m") for d in t20.index], **{c: cum(t20[c]) for c in t20.columns}}
D["r1"], D["r2"], D["r2b"], D["r2c"], D["r2d"], D["r3"], D["r3b"] = r1, r2, r2b, r2c, r2d, r3, r3b
D["r2e"] = J(R2 / "r2e_summary.json") if (R2 / "r2e_summary.json").exists() else None

html = (Path(__file__).parent / "validation_report_template.html").read_text(encoding="utf-8")
html = html.replace("__DATA__", json.dumps(D, ensure_ascii=False, separators=(",", ":")))
(OUT / "validation_report.html").write_text(html, encoding="utf-8")
# 本地预览用的完整文档壳 (发布版由平台补壳, 不含 doctype/head)
(OUT / "preview.html").write_text('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                                  '<style>body{margin:0;font-size:14px}</style></head><body>' + html + "</body></html>", encoding="utf-8")
print("written", OUT / "validation_report.html", f"{len(html) / 1024:.0f} KB")
