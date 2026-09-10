#!/usr/bin/env python3
"""r6(只剥质量+红利) vs r5(全剥 CNE5) vs r3(原始标签) vs 华源 V3 —— 三池对比图。

产出两类图 × 三个池子 (全域 / 沪深300 / 中证500):
  · 多头历史净值走势对比
  · 分组年化收益柱状图对比

★ 口径与可比性 (画进图注, 不藏):
  - 三者调仓时点/费率/组数/方向/标准化完全一致: 月末信号、T+1 收盘、单边 0.0015 NET、
    20 组、高分做多、rank_pct。
  - **窗口对齐**: 三条序列各自终点不同 (r5→2026-08-17, V3→2026-06-12, r3→2026-06-01),
    故每张图取该池所有候选的共同交易日, 净值在窗口起点重新归一, 分组年化由 group_nav
    在同一窗口内重算 —— 不直接引用各自 group_summary (那是各自完整区间的结果, 不可比)。
  - **r3 只有多头净值、没有 score**: 它的 score 在阿里云 (本地仅 r4 净值面板留存了对照臂),
    因此 r3 只能出现在「全域净值走势」一张图里; 分组柱状与换池子都需要 score 重新分组,
    r3 一律缺席, 图上显式标注而不是静默省略。
  - **股票池掩码差异**: r3 用 R4/R3 两候选共同有效值交集; r5/V3 用全市场(或指数成分)
    ∩ 上市≥365 日 ∩ 非 ST ∩ 非停牌。这一项无法从净值反推抹平, 属残余不可比。
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quant_core.factor.charts import _setup_plot_style  # noqa: E402

R5_ROUND = ROOT / "factor/panyue/abcm_research/rounds/r5"
R6_ROUND = ROOT / "factor/panyue/abcm_research/rounds/r6"
# 各轮产物各归各的 round; 按候选前缀分派, 不把 r6 借放进 r5
FACTOR_ROOTS = (R5_ROUND / "factors", R6_ROUND / "factors")
R4_PANEL = ROOT / "factor/panyue/abcm_research/rounds/r4/plots/nav_panels_combined.parquet"
OUT_DIR = R6_ROUND / "plots"

R3_COL = "weekly_recut|fair_r4_r3|monthly|r3_weekly_16x16|long_nav"

# 池子 → (r5 目录, v3 目录, 是否有 r3)
# (池子名, r5 目录, v3 目录, 是否有 r3, r6 目录)
POOLS = [
    ("全域 (all_market)", "ABCM_R5_BARRA_NEUTRAL", "HY_V3_BASELINE", True, "ABCM_R6_GROWTH_TILT"),
    ("沪深300", "ABCM_R5_HS300", "HY_V3_HS300", False, "ABCM_R6_HS300"),
    ("中证500", "ABCM_R5_CSI500", "HY_V3_CSI500", False, "ABCM_R6_CSI500"),
]
STYLE = {
    "r6":  dict(color="#27ae60", lw=2.2, label="r6  成长倾斜: 只剥质量+红利 (单 seed)"),
    "r5":  dict(color="#c0392b", lw=2.0, label="r5  全剥十风格+行业 (单 seed)"),
    "r3":  dict(color="#2c3e50", lw=1.7, label="r3  原始标签 (5 seed 集成)"),
    "v3":  dict(color="#2980b9", lw=1.7, label="华源 V3 (对标目标)"),
}


def _factor_dir(code: str) -> Path | None:
    """按候选名在各 round 的 factors/ 下定位 (r5/V3 在 r5, r6 在 r6)。"""
    for root in FACTOR_ROOTS:
        if (root / code).is_dir():
            return root / code
    return None


def _long_nav(code: str) -> pd.Series | None:
    d = _factor_dir(code)
    if d is None:
        return None
    f = d / "long_nav.parquet"
    if not f.exists():
        return None
    d = pd.read_parquet(f)
    s = d["long_nav"].dropna()
    s.index = pd.to_datetime(s.index)
    return s


def _group_nav(code: str) -> pd.DataFrame | None:
    d = _factor_dir(code)
    if d is None:
        return None
    f = d / "group_nav.parquet"
    if not f.exists():
        return None
    d = pd.read_parquet(f)
    d.index = pd.to_datetime(d.index)
    return d


def _r3_nav() -> pd.Series | None:
    if not R4_PANEL.exists():
        return None
    d = pd.read_parquet(R4_PANEL)
    if R3_COL not in d.columns:
        return None
    s = d[R3_COL].dropna()
    s.index = pd.to_datetime(s.index)
    return s


def _ann(nav: pd.Series) -> float:
    """窗口内年化 (几何)。"""
    nav = nav.dropna()
    if len(nav) < 2:
        return float("nan")
    nav = nav / nav.iloc[0]
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    return nav.iloc[-1] ** (1 / yrs) - 1 if yrs > 0 else float("nan")


def _cum(nav: pd.Series) -> float:
    """窗口内累计收益 (末值/首值 - 1)。"""
    nav = nav.dropna()
    if len(nav) < 2:
        return float("nan")
    return float(nav.iloc[-1] / nav.iloc[0] - 1.0)


def _mdd(nav: pd.Series) -> float:
    nav = nav.dropna()
    return float((nav / nav.cummax() - 1).min()) if len(nav) else float("nan")


def main() -> int:
    _setup_plot_style()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    fig, axes = plt.subplots(len(POOLS), 2, figsize=(19, 5.2 * len(POOLS)))
    if len(POOLS) == 1:
        axes = axes.reshape(1, -1)

    summary_rows: list[dict] = []

    for row, (pool_name, r5_code, v3_code, want_r3, r6_code) in enumerate(POOLS):
        ax_nav, ax_grp = axes[row, 0], axes[row, 1]

        navs: dict[str, pd.Series] = {}
        s = _long_nav(r6_code)
        if s is not None:
            navs["r6"] = s
        s = _long_nav(r5_code)
        if s is not None:
            navs["r5"] = s
        s = _long_nav(v3_code)
        if s is not None:
            navs["v3"] = s
        if want_r3:
            s = _r3_nav()
            if s is not None:
                navs["r3"] = s

        missing = [k for k in ("r6", "r5", "v3") if k not in navs]

        # ---- 共同窗口 ----
        if navs:
            common = None
            for s in navs.values():
                common = s.index if common is None else common.intersection(s.index)
        else:
            common = pd.DatetimeIndex([])

        # ---- 左: 多头净值走势 ----
        if len(common) > 1:
            for key in ("r6", "r5", "r3", "v3"):
                if key not in navs:
                    continue
                s = navs[key].loc[common]
                s = s / s.iloc[0]
                ax_nav.plot(s.index, s.values, **STYLE[key])
                summary_rows.append({
                    "池子": pool_name, "候选": STYLE[key]["label"],
                    "年化": _ann(s), "最大回撤": _mdd(s), "期末净值": float(s.iloc[-1]),
                })
            ax_nav.set_title(f"{pool_name} — 多头净值走势\n"
                             f"共同窗口 {common[0].date()} → {common[-1].date()}"
                             f" ({len(common)} 交易日, 起点归一)")
            ax_nav.set_ylabel("净值 (NET, 单边千1.5)")
            ax_nav.legend(loc="upper left")
            ax_nav.grid(alpha=0.3)
            ax_nav.axhline(1.0, color="gray", lw=0.8, ls="--", alpha=0.6)
        else:
            ax_nav.text(0.5, 0.5, f"{pool_name}\n回测尚未完成", ha="center", va="center",
                        transform=ax_nav.transAxes, fontsize=13, color="#888")
            ax_nav.set_axis_off()

        if want_r3:
            ax_nav.text(0.02, 0.02,
                        "注: r3 掩码为 R4/R3 共同有效值交集, 与 r5/V3 的\n"
                        "全市场∩上市≥365∩非ST∩非停牌不同 (残余不可比)",
                        transform=ax_nav.transAxes, fontsize=8.5, color="#666",
                        va="bottom", bbox=dict(fc="#f7f7f7", ec="#ddd", alpha=0.9))

        # ---- 右: 分组年化柱状 (同窗口重算) ----
        bars: dict[str, np.ndarray] = {}
        for key, code in (("r6", r6_code), ("r5", r5_code), ("v3", v3_code)):
            g = _group_nav(code)
            if g is None or len(common) < 2:
                continue
            gi = g.reindex(common).dropna(how="all")
            if gi.empty:
                continue
            # group_nav 的列是整数 0..n-1 (不是 "G1".."G20"), 按数值排序后再贴标签
            cols = sorted(gi.columns, key=lambda c: int(str(c).lstrip("Gg") or 0))
            bars[key] = np.array([_cum(gi[c].dropna()) for c in cols])
            bars.setdefault("_labels", [f"G{i+1}" for i in range(len(cols))])

        if bars and "_labels" in bars:
            labels = bars.pop("_labels")
            x = np.arange(len(labels))
            n = len(bars)
            w = 0.8 / max(n, 1)
            for i, (key, vals) in enumerate(bars.items()):
                ax_grp.bar(x + i * w - 0.4 + w / 2, vals * 100, width=w,
                           color=STYLE[key]["color"], alpha=0.85,
                           label=STYLE[key]["label"])
            ax_grp.set_title(f"{pool_name} — 分组累计收益 (同窗口重算, 20 组)")
            ax_grp.set_ylabel("累计收益 (%)")
            ax_grp.set_xticks(x)
            ax_grp.set_xticklabels(labels, rotation=90, fontsize=7)
            ax_grp.axhline(0, color="black", lw=0.9)
            ax_grp.legend(loc="upper left")
            ax_grp.grid(alpha=0.3, axis="y")
            ax_grp.text(0.99, 0.02, "r3 无 score, 无法分组" if want_r3 else "",
                        transform=ax_grp.transAxes, fontsize=8.5, color="#666",
                        ha="right", va="bottom")
        else:
            ax_grp.text(0.5, 0.5, f"{pool_name}\n分组数据尚未就绪", ha="center", va="center",
                        transform=ax_grp.transAxes, fontsize=13, color="#888")
            ax_grp.set_axis_off()

        if missing:
            print(f"[warn] {pool_name} 缺少: {missing}")

    fig.suptitle("abcm_research r6 (只剥质量+红利, 成长倾斜) vs r5 (全剥 CNE5) vs r3 (原始标签) vs 华源 V3\n"
                 "月末信号 · T+1 收盘调仓 · 单边千1.5 NET · 20 组 · 高分做多",
                 fontsize=15, y=0.997)
    fig.tight_layout(rect=(0, 0, 1, 0.985))
    out = OUT_DIR / "r6_vs_r5_r3_v3_three_pools.png"
    fig.savefig(out, dpi=140, bbox_inches="tight")
    print(f"图已保存: {out}")

    if summary_rows:
        df = pd.DataFrame(summary_rows)
        df["年化"] = df["年化"].map(lambda v: f"{v:.2%}")
        df["最大回撤"] = df["最大回撤"].map(lambda v: f"{v:.2%}")
        df["期末净值"] = df["期末净值"].map(lambda v: f"{v:.3f}")
        print("\n" + df.to_string(index=False))
        df.to_csv(OUT_DIR / "r6_vs_r5_r3_v3_summary.csv", index=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
