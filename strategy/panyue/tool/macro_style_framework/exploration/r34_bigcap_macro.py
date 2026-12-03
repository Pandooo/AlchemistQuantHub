"""SPEC.4.66: 大市值风格的宏观映射 (口径同 SPEC.4.17 / 第九轮; 冻结样本, 风格月度对数超额止于 2026-06)。
假设事前写在 SPEC.4.66 (已在第三十三轮作为事后补充看过一遍, 不是独立确认)。另报小微作对照, 以及倒序对照。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r34_bigcap_macro.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import macro_lib as ML  # noqa: E402

SIM = HERE.parents[2] / "style_index_monitor"
OUT = HERE.parents[1] / "live" / "rounds" / "r34" / "results"
OUT.mkdir(parents=True, exist_ok=True)
d = pd.read_csv(SIM / "rounds" / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True).loc["2010-01-01":"2026-06-30"]
mret = (1 + d).groupby(pd.Grouper(freq="ME")).prod() - 1
LX = np.log1p(mret[["big", "micro"]]).sub(np.log1p(mret["bench"]), axis=0)
mm, short = ML.macro_monthly()
KEYS = [("m1_yoy", -1), ("m1_m2", -1), ("idle_share", -1), ("excess_liq", -1), ("excess_liq2", -1), ("pmi", 1), ("shibor3m", 1)]
HYP = [("big", "货币活化的反面", k, s) for k, s in KEYS] + [("micro", "货币活化 (对照)", k, -s) for k, s in KEYS]
RES = ML.test_pairs(HYP, LX, mm, short)
RES["倒序对照"] = ML.test_pairs(HYP, pd.DataFrame(LX.values[::-1], index=LX.index, columns=LX.columns), mm, short)["verdict"].values
RES["风格"] = RES["style"].map({"big": "大市值", "micro": "小微"})
RES.round(4).to_csv(OUT / "bigcap_macro_pairs.csv", index=False, encoding="utf-8")
show = ["风格", "macro_name", "expect", "best_k", "best_r", "best_t", "verdict", "倒序对照"]
print(RES[show].round(2).to_string(), flush=True)
hit = RES[(RES["style"] == "big") & (RES["verdict"] == "成立")].copy(); hit["abs_t"] = hit["best_t"].abs()
TRACK = hit.sort_values("abs_t", ascending=False).head(3)[["macro", "macro_name", "expect", "best_k", "best_r", "best_t"]]
summ = {"样本": "信号月末 2010-01 至 2026-06 (自然月)", "大市值年化超额%": float(LX["big"].mean() * 1200), "与小微月超额相关": float(LX["big"].corr(LX["micro"])),
        "成立": int((RES[RES["style"] == "big"]["verdict"] == "成立").sum()), "倒序对照成立": int((RES[RES["style"] == "big"]["倒序对照"] == "成立").sum()), "假设数": len(KEYS),
        "跟踪量": json.loads(TRACK.to_json(orient="records", force_ascii=False))}
(OUT / "r34_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print(json.dumps(summ, ensure_ascii=False, indent=1, default=float))
