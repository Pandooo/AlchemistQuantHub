"""第三十七轮 (SPEC.4.70–4.71): 风格指数加规模下限、重跑下游之后, 与加限前 (六风格, 无下限) 的对照。只读两份产物, 不重算:
  新 = 当前产物; 旧 = logs/runs/backup_before_size_floor_20261125/results_before.tar。
图: ① 三组头部基金的现行模型净值 (持仓域) 新旧; ② 每月被小微主导的因子个数新旧; ③ 偏科域门槛三档新旧; ④ 轮动「过去 12 个月最强 2 个」与六风格等权相对中证全指 新旧。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r37_size_floor_rerun_compare.py"""
from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

HERE = Path(__file__).resolve()
PROJ = HERE.parents[1]; ROOT = HERE.parents[5]
TAR = ROOT / "logs" / "runs" / "backup_before_size_floor_20261125" / "results_before.tar"
OUT = PROJ / "live" / "rounds" / "r37" / "results"; OUT.mkdir(parents=True, exist_ok=True)
plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
tf = tarfile.open(TAR); NAMES = tf.getnames()


def old(rel: str) -> bytes:
    hit = [n for n in NAMES if n.endswith(rel)]
    assert len(hit) == 1, (rel, hit)
    return tf.extractfile(hit[0]).read()


def new(rel: str) -> Path:
    return PROJ / rel


def flat(o, p=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from flat(v, f"{p}/{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from flat(v, f"{p}[{i}]")
    else:
        yield p, o


SUMM = {}
# ── 关键数字的新旧 ──
def pick(rel: str, keys: list[str]) -> dict:
    o = dict(flat(json.loads(old(rel)))); n = dict(flat(json.loads(new(rel).read_text(encoding="utf-8"))))
    return {k: [o.get(k), n.get(k)] for k in keys}


G = ["近 10 年前 5%", "近 5 年前 5%", "近 3 年前 5%"]
SUMM["头部基金·现行模型(持仓域)"] = pick("live/rounds/r27/results/r27_summary.json", [f"/各组/{g}/对比/新模型·持仓域/{k}" for g in G for k in ("模型年化 (组内等权)%", "被模型跑赢的基金%", "回归解释比例中位", "选股 (每年%)")])
SUMM["偏科域门槛"] = pick("live/rounds/r26/results/r26_summary.json", ["/采用的门槛", "/采用的理由"])
SUMM["第三十二轮"] = pick("live/rounds/r32/results/r32_summary.json", ["/解释能力/结论", "/E1/我们较高的月份%", "/E3/我们更高的基金%", "/E4/我们更高的因子%", "/C2/我们/最强风格下月仍居上半区%"])
SUMM["因子标签"] = pick("live/rounds/r17/results/r17a_summary.json", ["/latest_counts/小微正向", "/latest_counts/小微反向", "/latest_counts/大市值正向", "/latest_counts/残差型", "/agree/12 个月后/一致率"])
r36o = pd.DataFrame(json.loads(old("live/rounds/r36/results/r36_summary.json"))["表"]); r36n = pd.DataFrame(json.loads(new("live/rounds/r36/results/r36_summary.json").read_text(encoding="utf-8"))["表"])
k6 = ["规则", "年化超额%", "信息比率", "超额最大回撤%", "对等权%", "对等权t", "对静态%", "对静态t", "成立"]
R36 = r36o[r36o["风格范围"] == "六风格"][k6].merge(r36n[r36n["风格范围"] == "六风格"][k6], on="规则", suffixes=("_旧", "_新"))
R36.round(3).to_csv(OUT / "rotation_old_vs_new.csv", index=False, encoding="utf-8")
SUMM["轮动(六风格)"] = R36.round(2).to_dict("records")
t26o = pd.read_csv(io.BytesIO(old("live/rounds/r26/results/domain_table.csv"))); t26n = pd.read_csv(new("live/rounds/r26/results/domain_table.csv"))
c = ["残差部分比域基准每年多%", "保留风格的增强比域基准每年多%(平均)"]
D26 = t26o[["域", "类型", "最新保留"] + c].merge(t26n[["域", "最新保留"] + c], on="域", suffixes=("_旧", "_新"))
D26.round(2).to_csv(OUT / "domain_old_vs_new.csv", index=False, encoding="utf-8")
SUMM["域内模型"] = D26.round(2).to_dict("records")
(OUT / "r37_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(json.dumps({k: v for k, v in SUMM.items() if k not in ("域内模型", "轮动(六风格)")}, ensure_ascii=False, indent=1))
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 30)
print(R36.round(2).to_string(index=False)); print(D26.round(2).to_string(index=False))

# ── 图 ──
gn_new = pd.read_json(new("rounds/fund_dashboard/data/fd_group_nav.json")); gn_old = pd.read_json(io.BytesIO(old("rounds/fund_dashboard/data/fd_group_nav.json")))
lab_o = pd.read_csv(io.BytesIO(old("live/rounds/r17/results/label_counts_by_month.csv")), index_col=0, parse_dates=True)
lab_n = pd.read_csv(new("live/rounds/r17/results/label_counts_by_month.csv"), index_col=0, parse_dates=True)
th_o = pd.DataFrame(json.loads(old("rounds/fund_dashboard/data/fd_theta.json"))); th_n = pd.DataFrame(json.loads(new("rounds/fund_dashboard/data/fd_theta.json").read_text(encoding="utf-8")))
fig = plt.figure(figsize=(16, 10.5)); gs = fig.add_gridspec(2, 3)
for j, (g, nm) in enumerate((("10y", G[0]), ("5y", G[1]), ("3y", G[2]))):
    ax = fig.add_subplot(gs[0, j]); a, b = gn_old[gn_old["group"] == g], gn_new[gn_new["group"] == g]
    yrs = len(b) / 12; ann = lambda v: (float(v.iloc[-1]) ** (1 / yrs) - 1) * 100  # noqa: E731
    ax.plot(pd.to_datetime(b["date"]), b["fund"], color="#2b2b2b", lw=1.6, label=f"基金等权  年化 {ann(b['fund']):.1f}%")
    ax.plot(pd.to_datetime(a["date"]), a["model"], color="#9aa3ad", lw=1.8, ls="--", label=f"模型 · 加限前  年化 {ann(a['model']):.1f}%")
    ax.plot(pd.to_datetime(b["date"]), b["model"], color="#d1495b", lw=2.2, label=f"模型 · 加规模下限  年化 {ann(b['model']):.1f}%")
    loc = mdates.AutoDateLocator(maxticks=6); ax.xaxis.set_major_locator(loc); ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc))
    ax.set_yscale("log"); ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:g}")); ax.yaxis.set_minor_formatter(plt.NullFormatter())
    ax.set_title(f"{nm}: 头部基金 对 现行模型 (持仓域)", loc="left", fontsize=12); ax.legend(fontsize=9, loc="upper left"); ax.grid(alpha=0.25)
ax = fig.add_subplot(gs[1, :2])
for col, cl in (("小微", "#eb6834"), ("大市值", "#5b6b7f")):
    ax.plot(lab_o.index, lab_o[col], color=cl, lw=1.6, ls="--", label=f"{col}主导 · 加限前 (最新 {int(lab_o[col].iloc[-1])})")
    ax.plot(lab_n.index, lab_n[col], color=cl, lw=2.2, label=f"{col}主导 · 加规模下限 (最新 {int(lab_n[col].iloc[-1])})")
ax.set_title("每月被小微 / 大市值主导的因子个数", loc="left", fontsize=12); ax.legend(ncol=2, fontsize=9, loc="upper left"); ax.grid(alpha=0.25)
ax = fig.add_subplot(gs[1, 2]); x = range(len(th_n))
ax.plot(x, th_o["h1"], "o--", color="#9aa3ad", lw=1.8, label=f"加限前 → 取 {th_o.loc[th_o['picked'], 'theta'].iloc[0]:.1f}")
ax.plot(x, th_n["h1"], "o-", color="#d1495b", lw=2.2, label=f"加规模下限 → 取 {th_n.loc[th_n['picked'], 'theta'].iloc[0]:.1f}")
ax.set_xticks(list(x)); ax.set_xticklabels([f"{t:.1f}" for t in th_n["theta"]]); ax.set_xlabel("偏科域保留风格的门槛 (滚动偏向)")
ax.set_ylabel("保留风格的增强比域基准每年多 (%, 2020 年及以前, 中位数)"); ax.set_title("偏科域门槛的事前定档", loc="left", fontsize=12); ax.legend(fontsize=9); ax.grid(alpha=0.25)
fig.suptitle("风格指数加规模下限、重跑下游前后的对照", fontsize=14, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.96)); fig.savefig(OUT / "size_floor_rerun_compare.png", dpi=110)
print("DONE")
