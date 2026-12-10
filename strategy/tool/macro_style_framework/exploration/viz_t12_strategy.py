"""「跟踪 12 个月 + 按波动收倾斜」(风格动量候选策略) 的结果图 (描述性, 数字与第五十二轮逐月一致, 不改规则)。
规则: 每月末持有过去 12 个月相对表现最强的 2 个风格 (各半仓) 相对六风格等权的倾斜, 倾斜力度 λ = min(1, 倾斜波动历史中位数 ÷ 当前 63 日倾斜波动);
组合 = 六风格等权 + λ × 倾斜。收益为个股层面合并计费后的净收益 (单边千 1.5), 相对中证全指全收益。
输入: live/rounds/r52/results/{monthly_excess,lambda_path,yearly,profile}.csv + live/rounds/r52/cache/bench_monthly.csv (viz_t12_bench_dump.py 生成)。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/viz_t12_strategy.py"""
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import FuncFormatter

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
BASE = Path(__file__).resolve().parent.parent / "live" / "rounds" / "r52"
R = BASE / "results"
X = pd.read_csv(R / "monthly_excess.csv", index_col=0, parse_dates=True)          # 对中证全指全收益的月度对数超额 (净)
LAM = pd.read_csv(R / "lambda_path.csv", index_col=0, parse_dates=True)
YR = pd.read_csv(R / "yearly.csv", index_col=0)
PROF = pd.read_csv(R / "profile.csv", index_col=0)
B = pd.read_csv(BASE / "cache" / "bench_monthly.csv", index_col=0, parse_dates=True).iloc[:, 0].reindex(X.index)
assert B.notna().all()
EWc, FULL, RULE = "六风格等权", "跟踪12个月·满仓", "跟踪12个月·按波动收倾斜"
FIX = [c for c in X.columns if c.startswith("跟踪12个月·固定力度")][0]
INK, STRAT, EWCOL, BCH, FULLC, FIXC = "#33393f", "#1f3b73", "#8a96a3", "#b9c2cc", "#e0a030", "#9b7bc9"
SCOL = {"低波红利": "#3a9a5b", "价值": "#b8952a", "国家": "#6f7c88", "大市值": "#2a78d6", "小微": "#e07b39", "成长": "#c03c8a"}
ORDER = ["小微", "成长", "价值", "低波红利", "国家", "大市值"]

# 信号日 → 持有期月份 (次月)
t0 = X.index[0]; PER = X.index + pd.offsets.MonthEnd(1)
idx = pd.DatetimeIndex([t0]).append(PER)
nav_b = np.r_[1, np.cumprod(1 + B.to_numpy())]
NAV = {c: np.r_[1, np.cumprod(np.exp(X[c].to_numpy()) * (1 + B.to_numpy()))] for c in X.columns}

fig = plt.figure(figsize=(14, 22))
gs = fig.add_gridspec(5, 2, height_ratios=[1.15, 1.0, 0.75, 0.9, 0.9], hspace=0.55, wspace=0.22, top=0.925, bottom=0.04)
fig.suptitle("风格轮动候选策略: 跟踪过去 12 个月最强的 2 个风格 + 波动一大就收倾斜", fontsize=16, x=0.06, ha="left", y=0.995)
fig.text(0.06, 0.975, "每月末: 底仓 = 六个风格各 1/6; 再向过去 12 个月最强的两个风格倾斜; 倾斜最近 3 个月的波动超过它的历史中位数时, 按比例把倾斜收小。\n"
         "2013-01 至 2026-10, 扣交易费后 (单边千 1.5, 个股层面合并计费)。", fontsize=10.5, color="#5b636b", va="top")


def style(ax, title, sub=None):
    ax.set_title(title, loc="left", fontsize=12.5, fontweight="bold", color=INK, pad=22 if sub else 8)
    if sub:
        ax.text(0, 1.015, sub, transform=ax.transAxes, fontsize=9.5, color="#5b636b", va="bottom")
    ax.grid(alpha=0.25); ax.spines[["top", "right"]].set_visible(False)


def ann(c):
    return (NAV[c][-1] ** (12 / len(X)) - 1) * 100


# 1 绝对净值
ax = fig.add_subplot(gs[0, :])
ax.plot(idx, nav_b, color=BCH, lw=1.8, ls="--", label=f"中证全指全收益 (年化 {(nav_b[-1] ** (12 / len(X)) - 1) * 100:.1f}%)")
ax.plot(idx, NAV[EWc], color=EWCOL, lw=1.8, label=f"六风格等权 (年化 {ann(EWc):.1f}%)")
ax.plot(idx, NAV[FULL], color=FULLC, lw=1.4, alpha=0.9, label=f"只跟踪、不收倾斜 (年化 {ann(FULL):.1f}%)")
ax.plot(idx, NAV[RULE], color=STRAT, lw=2.6, label=f"策略: 跟踪 + 按波动收倾斜 (年化 {ann(RULE):.1f}%)")
ax.set_yscale("log"); ax.set_yticks([0.8, 1, 1.5, 2, 3, 4, 5]); ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.1f}")); ax.yaxis.set_minor_formatter(FuncFormatter(lambda v, _: ""))
ax.set_ylabel("净值 (2013-01 = 1, 对数刻度)"); ax.legend(frameon=False, fontsize=10, loc="upper left")
style(ax, "净值: 六风格等权本身已比中证全指每年多约 3.4 个点, 策略在等权之上再多约 3 个点", "四条线的涨跌节奏一样 (都是满仓 A 股), 区别只在「超额」—— 下面都看相对六风格等权多赚了多少")

# 2 相对等权的累计超额
ax = fig.add_subplot(gs[1, :])
for c, col, lw, name in ((FULL, FULLC, 1.4, "只跟踪、不收倾斜"), (FIX, FIXC, 1.4, f"跟踪 + 固定收到 {FIX.split()[-1]} (与策略平均力度相同)"), (RULE, STRAT, 2.6, "策略: 跟踪 + 按波动收倾斜")):
    d = (X[c] - X[EWc]).cumsum() * 100
    ax.plot(PER, d, color=col, lw=lw, label=f"{name}: 每年 {(X[c] - X[EWc]).mean() * 1200:+.1f}, 最深回撤 {(d - d.cummax()).min():.1f}")
ax.axhline(0, color="#888", lw=0.8); ax.set_ylabel("相对六风格等权的累计超额, 个点"); ax.legend(frameon=False, fontsize=10, loc="upper left")
d = (X[RULE] - X[EWc]).cumsum() * 100; peak = d.idxmax()
ax.text(0.99, 0.04, f"最近: {peak:%Y-%m} 以来相对等权回撤 {d.iloc[-1] - d.max():.1f} 个点, 尚未收复", transform=ax.transAxes, ha="right", fontsize=10, color=STRAT)
style(ax, "相对等权: 多赚来自「波动大时收倾斜」—— 同样跟踪, 不收的那条线回撤深得多", "紫线是「平均力度相同但不看波动」, 它与蓝线的差 = 按时点收倾斜的价值 (第五十二轮: 每年 +1.9, t 2.76)")

# 3 每月持有哪两个风格 + 力度
ax = fig.add_subplot(gs[2, :])
held = LAM["持有"].str.split(" \\+ ")
for i, s in enumerate(ORDER):
    on = held.apply(lambda h: s in h).to_numpy()
    rgba = [matplotlib.colors.to_rgba(SCOL[s], a) for a in np.clip(LAM["λ"].to_numpy()[on], 0.15, 1)]
    ax.bar(PER[on], 0.8, bottom=len(ORDER) - 1 - i - 0.4, width=28, color=rgba)
ax.set_yticks(range(len(ORDER))); ax.set_yticklabels(ORDER[::-1], fontsize=10.5); ax.set_ylim(-0.6, len(ORDER) - 0.4)
ax.grid(alpha=0.2, axis="x"); ax.spines[["top", "right", "left"]].set_visible(False)
ax.set_title("每个月倾向哪两个风格 (颜色越淡 = 那个月倾斜被收得越多)", loc="left", fontsize=12.5, fontweight="bold", color=INK, pad=8)

# 4 力度时序 + 年度
ax = fig.add_subplot(gs[3, 0])
ax.fill_between(PER, LAM["λ"], step="post", color=STRAT, alpha=0.25); ax.plot(PER, LAM["λ"], drawstyle="steps-post", color=STRAT, lw=1.2)
ax.set_ylim(0, 1.05); ax.set_ylabel("倾斜力度 (1 = 满仓倾斜)")
style(ax, "倾斜力度: 平静时满仓倾斜, 波动一大就自动收小", f"平均 {LAM['λ'].mean():.2f}; 收到 0.5 以下的月份 {(LAM['λ'] < 0.5).mean() * 100:.0f}%")
ax = fig.add_subplot(gs[3, 1])
y = YR["规则−等权"]
ax.bar(y.index.astype(str).str[2:], y, color=[STRAT if v >= 0 else "#d6452a" for v in y])
for i, v in enumerate(y):
    ax.text(i, v + (0.3 if v >= 0 else -0.3), f"{v:+.1f}", ha="center", va="bottom" if v >= 0 else "top", fontsize=8.5)
ax.axhline(0, color="#888", lw=0.8); ax.set_ylim(y.min() - 2.5, y.max() + 2.5); ax.set_ylabel("策略 减 六风格等权, 个点"); ax.set_xlabel("年份 (26 = 截至 10 月)")
style(ax, "逐年: 相对等权并不年年赢", f"{(y > 0).sum()} / {len(y)} 年为正; 赚最多 {y.idxmax()} ({y.max():+.1f}), 亏最多 {y.idxmin()} ({y.min():+.1f})")

# 5 相对中证全指的超额回撤 + 档案
ax = fig.add_subplot(gs[4, 0])
for c, col, lw, name in ((EWc, EWCOL, 1.8, "六风格等权"), (FULL, FULLC, 1.3, "只跟踪、不收倾斜"), (RULE, STRAT, 2.4, "策略")):
    n = X[c].cumsum() * 100
    ax.plot(PER, n - n.cummax(), color=col, lw=lw, label=f"{name} (最深 {(n - n.cummax()).min():.1f})")
ax.set_ylabel("相对中证全指的超额回撤, 个点"); ax.legend(frameon=False, fontsize=9.5, loc="lower left")
style(ax, "超额回撤: 收倾斜把「只跟踪」的 -24 压到 -10", "但仍比六风格等权 (-6) 深")
ax = fig.add_subplot(gs[4, 1]); ax.axis("off")
rows = [("", "六风格等权", "只跟踪", "策略")]
for k, f in (("年化%", "{:.1f}"), ("跟踪误差%", "{:.1f}"), ("信息比率", "{:.2f}"), ("最大回撤%", "{:.1f}"), ("最差12月%", "{:.1f}"), ("月胜率%", "{:.0f}"), ("个股层面年换手%", "{:.0f}")):
    rows.append((k.replace("%", " (%)"), *(f.format(PROF.loc[c, k]) for c in (EWc, FULL, RULE))))
tb = ax.table(cellText=[r[1:] for r in rows[1:]], rowLabels=[r[0] for r in rows[1:]], colLabels=rows[0][1:], cellLoc="center", bbox=[0.28, 0.36, 0.72, 0.6])
tb.auto_set_font_size(False); tb.set_fontsize(10.5)
for (r, c), cell in tb.get_celld().items():
    cell.set_edgecolor("#d5dbe1")
    if c == 2 and r > 0:
        cell.set_text_props(color=STRAT, fontweight="bold")
ax.set_title("相对中证全指全收益 (扣费后)", loc="left", fontsize=12.5, fontweight="bold", color=INK, pad=8)
ax.text(0, 0.0, "定位: 候选, 未采纳。\n· 对六风格等权每年多 3.0 个点, t 只有 1.67; 2021 年以后 t 0.6。\n· 只在主线风格指数的构造上成立, 换到 18 个投资域里 6/18 为正 (第五十五、五十六轮)。\n· 要用须另行登记、做样本外跟踪。",
        transform=ax.transAxes, fontsize=10, color=INK, va="bottom", linespacing=1.6)

out = R / "t12_strategy_overview.png"; fig.savefig(out, dpi=130, bbox_inches="tight"); print(out)
