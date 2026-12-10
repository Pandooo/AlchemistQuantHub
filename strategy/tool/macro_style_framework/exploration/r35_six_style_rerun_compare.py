"""第三十五轮 (SPEC.4.67): 六风格 (加大市值、高波低流改名小微) 接入下游之后, 与接入前 (五风格) 的对照。只读两份产物, 不重算:
  新 = live/rounds/... 当前产物; 旧 = logs/runs/backup_five_style_20261125/results_before.tar (重跑前打的包)。
图: ① 三组头部基金的现行模型净值, 新旧对照 (持仓域); ② 每月被各风格主导的因子个数 (新); ③ 偏科域门槛三档的前段中位数, 新旧对照。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r35_six_style_rerun_compare.py"""
from __future__ import annotations

import io
import json
import tarfile
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

HERE = Path(__file__).resolve()
PROJ = HERE.parents[1]; ROOT = HERE.parents[4]
sys.path.insert(0, str(HERE.parent))
from port_lib import COL  # noqa: E402

TAR = ROOT / "logs" / "runs" / "backup_five_style_20261125" / "results_before.tar"
OUT = PROJ / "live" / "rounds" / "r35" / "results"; OUT.mkdir(parents=True, exist_ok=True)
plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
tf = tarfile.open(TAR)


def old(rel: str) -> bytes:
    for m in tf.getmembers():
        if m.name.lstrip("./").endswith(rel):
            return tf.extractfile(m).read()
    raise FileNotFoundError(rel)


gn_new = pd.read_json(PROJ / "rounds" / "fund_dashboard" / "data" / "fd_group_nav.json")
gn_old = pd.read_json(io.BytesIO(old("rounds/fund_dashboard/data/fd_group_nav.json")))
lab = pd.read_csv(PROJ / "live" / "rounds" / "r17" / "results" / "label_counts_by_month.csv", index_col=0, parse_dates=True)
th_new = pd.DataFrame(json.loads((PROJ / "rounds" / "fund_dashboard" / "data" / "fd_theta.json").read_text(encoding="utf-8")))
th_old = pd.DataFrame(json.loads(old("rounds/fund_dashboard/data/fd_theta.json")))

fig = plt.figure(figsize=(16, 10.5)); gs = fig.add_gridspec(2, 3, height_ratios=[1, 1])
summ = {}
for j, (g, nm) in enumerate((("10y", "近 10 年前 5%"), ("5y", "近 5 年前 5%"), ("3y", "近 3 年前 5%"))):
    ax = fig.add_subplot(gs[0, j]); a, b = gn_old[gn_old["group"] == g], gn_new[gn_new["group"] == g]
    da, db = pd.to_datetime(a["date"]), pd.to_datetime(b["date"])
    yrs = len(b) / 12
    ann = lambda v: (float(v.iloc[-1]) ** (1 / yrs) - 1) * 100  # noqa: E731
    ax.plot(db, b["fund"], color="#2b2b2b", lw=1.6, label=f"基金等权  年化 {ann(b['fund']):.1f}%")
    ax.plot(da, a["model"], color="#9aa3ad", lw=1.8, ls="--", label=f"模型 · 五风格 (旧)  年化 {ann(a['model']):.1f}%")
    ax.plot(db, b["model"], color="#d1495b", lw=2.2, label=f"模型 · 六风格 (新)  年化 {ann(b['model']):.1f}%")
    loc = mdates.AutoDateLocator(maxticks=6); ax.xaxis.set_major_locator(loc); ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc))
    ax.set_yscale("log"); ax.set_title(f"{nm}: 头部基金 对 现行模型 (持仓域)", loc="left", fontsize=12); ax.legend(fontsize=9, loc="upper left"); ax.grid(alpha=0.25)
    summ[nm] = {"基金年化%": ann(b["fund"]), "旧模型年化%": ann(a["model"]), "新模型年化%": ann(b["model"])}
ax = fig.add_subplot(gs[1, :2])
cols = ["低波红利", "小微", "价值", "成长", "国家", "大市值", "残差型"]
keys = ["lvd", "micro", "valq", "growth", "nation", "big"]
ax.stackplot(lab.index, [lab[c].values for c in cols], labels=cols, colors=[COL[k] for k in keys] + ["#c9cdd2"], alpha=0.9)
ax.set_title("每月被各风格主导的因子个数 (六风格; 「数据不足」未画)", loc="left", fontsize=12); ax.legend(ncol=7, fontsize=9, loc="upper left"); ax.grid(alpha=0.25)
ax = fig.add_subplot(gs[1, 2])
x = range(len(th_new))
ax.plot(x, th_old["h1"], "o--", color="#9aa3ad", lw=1.8, label="五风格 (旧): 单调升 → 取 0.3")
ax.plot(x, th_new["h1"], "o-", color="#d1495b", lw=2.2, label="六风格 (新): 不单调 → 取 0.2")
ax.set_xticks(list(x)); ax.set_xticklabels([f"{t:.1f}" for t in th_new["theta"]]); ax.set_xlabel("偏科域保留风格的门槛 (滚动偏向)")
ax.set_ylabel("保留风格的增强比域基准每年多 (%, 2020 年及以前, 中位数)"); ax.set_title("偏科域门槛的事前定档", loc="left", fontsize=12); ax.legend(fontsize=9); ax.grid(alpha=0.25)
fig.suptitle("六风格接入下游前后的对照 (数据截止 2026-07 月末信号)", fontsize=14, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.96)); fig.savefig(OUT / "six_style_rerun_compare.png", dpi=110)
summ["每月主导因子个数_最新"] = {c: int(lab[c].iloc[-1]) for c in cols}
summ["大市值主导因子个数_全期均值"] = float(lab["大市值"].mean())
(OUT / "r35_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(summ, ensure_ascii=False, indent=1))
