#!/usr/bin/env python3
"""r6 (只剥质量+红利) vs 华源 V3 —— 四池三视角对比。

每个池子一行, 三列:
  ① 多头净值走势 (含各自基准, 起点归一)
  ② **多头相对基准净值** (long_nav / benchmark_nav) —— 剔掉池子本身的涨跌,
     只看选股赚不赚; 曲线向上=在跑赢基准, 走平=只吃了池子的 beta
  ③ 分组累计收益柱状 (20 组, 同窗口重算)

★ 窗口: 四池统一截到**华源 V3 的分数终点** (2026-06-12), 而非「两条净值的交集」。
  TMT 池的 V3 净值因 target-universe-file 撑到 2026-08-17, 最后 45 天是无新信号的
  旧持仓 —— 算进去会把 V3 的 TMT 年化从 40.21% 压到 37.89%, 白送 r6 两个百分点。

★ 基准口径: 各池 equal_weight 均为**池内等权** (quant_core 的
  _build_equal_weight_schedule 内 eligible &= target_mask), 沪深300/中证500
  两池用的是偏股混合基金指数 —— 故第②列跨池不可横向比较, 只在池内看 r6 vs V3。
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quant_core.factor.charts import _setup_plot_style  # noqa: E402

ROUNDS = ROOT / "factor/panyue/abcm_research/rounds"
OUT_DIR = ROUNDS / "r6/plots"

# (池名, r6 候选路径, V3 候选路径, 基准名)
POOLS = [
    ("TMT 板块 (申万 电子+计算机+传媒+通信)",
     "r6/factors/ABCM_R6_TMT", "r5/factors/HY_V3_TMT", "池内等权"),
    ("全域 (all_market)",
     "r6/factors/ABCM_R6_GROWTH_TILT", "r5/factors/HY_V3_BASELINE", "全市场等权"),
    ("沪深300",
     "r6/factors/ABCM_R6_HS300", "r5/factors/HY_V3_HS300", "偏股混合基金指数"),
    ("中证500",
     "r6/factors/ABCM_R6_CSI500", "r5/factors/HY_V3_CSI500", "偏股混合基金指数"),
]
STYLE = {
    "r6": dict(color="#27ae60", lw=2.1, label="r6  只剥质量+红利 (单 seed)"),
    "v3": dict(color="#2980b9", lw=2.1, label="华源 V3 (对标目标)"),
}
BENCH_STYLE = dict(color="#95a5a6", lw=1.3, ls="--", label="基准")


def _v3_signal_end() -> pd.Timestamp:
    """华源 V3 的分数终点 —— 全局截断日。

    ★ 不能只取「两条净值的交集」: TMT 池的 V3 回测因为 target-universe-file 把日期轴
    撑到了 2026-08-17, 净值一直跑到该日, 但它的分数 2026-06-12 就没了 —— 最后 45 天是
    在没有新信号的情况下沿用旧持仓。把这段算进年化会污染 V3 (TMT 池实测 40.21% → 37.89%)。
    故以分数终点为准, 四池统一截断。
    """
    ends = []
    for rel in (p3 for _, _, p3, _ in POOLS):
        f = ROUNDS / rel / "score.parquet"
        if f.exists():
            idx = pd.to_datetime(pd.read_parquet(f, columns=[]).index)
            if len(idx):
                ends.append(idx.max())
    if not ends:
        raise SystemExit("[FAIL] 找不到任何 V3 分数文件, 无法确定截断日")
    return min(ends)


def _nav(rel: str, col: str) -> pd.Series | None:
    f = ROUNDS / rel / "long_nav.parquet"
    if not f.exists():
        return None
    d = pd.read_parquet(f)
    if col not in d.columns:
        return None
    s = d[col].dropna()
    s.index = pd.to_datetime(s.index)
    return s


def _group(rel: str) -> pd.DataFrame | None:
    f = ROUNDS / rel / "group_nav.parquet"
    if not f.exists():
        return None
    d = pd.read_parquet(f)
    d.index = pd.to_datetime(d.index)
    return d


def _ann(s: pd.Series) -> float:
    s = s.dropna()
    if len(s) < 2:
        return float("nan")
    s = s / s.iloc[0]
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    return s.iloc[-1] ** (1 / yrs) - 1 if yrs > 0 else float("nan")


def _mdd(s: pd.Series) -> float:
    s = s.dropna()
    return float((s / s.cummax() - 1).min()) if len(s) else float("nan")


def main() -> int:
    _setup_plot_style()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    fig, axes = plt.subplots(len(POOLS), 3, figsize=(23, 5.0 * len(POOLS)))
    rows: list[dict] = []
    end = _v3_signal_end()
    print(f"★ 全局截断日 (华源 V3 分数终点): {end.date()}")

    for r, (pool, r6_rel, v3_rel, bench_name) in enumerate(POOLS):
        ax_nav, ax_rel, ax_grp = axes[r]

        long6, long3 = _nav(r6_rel, "long_nav"), _nav(v3_rel, "long_nav")
        rel6, rel3 = _nav(r6_rel, "long_relative_nav"), _nav(v3_rel, "long_relative_nav")
        b6, b3 = _nav(r6_rel, "benchmark_nav"), _nav(v3_rel, "benchmark_nav")

        if long6 is None or long3 is None:
            for ax in (ax_nav, ax_rel, ax_grp):
                ax.text(0.5, 0.5, f"{pool}\n数据缺失", ha="center", va="center",
                        transform=ax.transAxes, fontsize=13, color="#888")
                ax.set_axis_off()
            continue

        common = long6.index.intersection(long3.index)
        common = common[common <= end]

        # ── ① 多头净值 ──
        for key, s in (("r6", long6), ("v3", long3)):
            x = s.loc[common]
            x = x / x.iloc[0]
            ax_nav.plot(x.index, x.values, **STYLE[key])
            rows.append({"池": pool, "候选": STYLE[key]["label"].split()[0],
                         "视角": "多头绝对", "年化": _ann(x), "最大回撤": _mdd(x),
                         "期末": float(x.iloc[-1])})
        bench = b6 if b6 is not None else b3
        if bench is not None:
            xb = bench.loc[bench.index.intersection(common)]
            if len(xb) > 1:
                xb = xb / xb.iloc[0]
                ax_nav.plot(xb.index, xb.values, **{**BENCH_STYLE,
                                                    "label": f"基准: {bench_name}"})
        ax_nav.set_title(f"{pool}\n① 多头净值走势 ({common[0].date()} → {common[-1].date()}, "
                         f"{len(common)} 交易日, 起点归一)")
        ax_nav.set_ylabel("净值 (NET, 单边千1.5)")
        ax_nav.legend(loc="upper left", fontsize=9)
        ax_nav.grid(alpha=0.3)
        ax_nav.axhline(1.0, color="gray", lw=0.8, ls=":", alpha=0.6)

        # ── ② 相对基准净值 ──
        if rel6 is not None and rel3 is not None:
            for key, s in (("r6", rel6), ("v3", rel3)):
                x = s.loc[s.index.intersection(common)]
                if len(x) < 2:
                    continue
                x = x / x.iloc[0]
                ax_rel.plot(x.index, x.values, **STYLE[key])
                rows.append({"池": pool, "候选": STYLE[key]["label"].split()[0],
                             "视角": "相对基准", "年化": _ann(x), "最大回撤": _mdd(x),
                             "期末": float(x.iloc[-1])})
            ax_rel.axhline(1.0, color="#c0392b", lw=1.0, ls="--", alpha=0.8)
            ax_rel.set_title(f"{pool}\n② 多头 ÷ 基准 ({bench_name}) — 只看选股, 剔掉池子涨跌")
            ax_rel.set_ylabel("相对净值 (>1 即跑赢基准)")
            ax_rel.legend(loc="upper left", fontsize=9)
            ax_rel.grid(alpha=0.3)
        else:
            ax_rel.text(0.5, 0.5, "相对净值缺失", ha="center", va="center",
                        transform=ax_rel.transAxes, color="#888")
            ax_rel.set_axis_off()

        # ── ③ 分组累计收益 ──
        bars: dict[str, np.ndarray] = {}
        labels: list[str] = []
        for key, rel in (("r6", r6_rel), ("v3", v3_rel)):
            g = _group(rel)
            if g is None:
                continue
            gi = g.reindex(common).dropna(how="all")
            if gi.empty:
                continue
            cols = sorted(gi.columns, key=lambda c: int(str(c).lstrip("Gg") or 0))
            vals = []
            for c in cols:
                s = gi[c].dropna()
                vals.append(float(s.iloc[-1] / s.iloc[0] - 1) if len(s) > 1 else np.nan)
            bars[key] = np.array(vals)
            labels = [f"G{i+1}" for i in range(len(cols))]
        if bars:
            x = np.arange(len(labels))
            w = 0.8 / max(len(bars), 1)
            for i, (key, vals) in enumerate(bars.items()):
                ax_grp.bar(x + i * w - 0.4 + w / 2, vals * 100, width=w,
                           color=STYLE[key]["color"], alpha=0.85,
                           label=STYLE[key]["label"])
            ax_grp.set_title(f"{pool}\n③ 分组累计收益 (20 组, 同窗口重算)")
            ax_grp.set_ylabel("累计收益 (%)")
            ax_grp.set_xticks(x)
            ax_grp.set_xticklabels(labels, rotation=90, fontsize=7)
            ax_grp.axhline(0, color="black", lw=0.9)
            ax_grp.legend(loc="upper left", fontsize=9)
            ax_grp.grid(alpha=0.3, axis="y")
        else:
            ax_grp.text(0.5, 0.5, "分组数据缺失", ha="center", va="center",
                        transform=ax_grp.transAxes, color="#888")
            ax_grp.set_axis_off()

    fig.suptitle(
        "abcm_research r6 (只剥质量+红利, 成长倾斜) vs 华源 V3 —— 四池对比\n"
        "月末信号 · T+1 收盘调仓 · 单边千1.5 NET · 20 组 · 高分做多 | "
        "窗口逐池取二者共同交易日 (V3 分数止于 2026-06-12)",
        fontsize=15, y=0.998)
    fig.tight_layout(rect=(0, 0, 1, 0.988))
    out = OUT_DIR / "r6_vs_v3_four_pools.png"
    fig.savefig(out, dpi=135, bbox_inches="tight")
    print(f"图已保存: {out}")

    if rows:
        df = pd.DataFrame(rows)
        show = df.copy()
        for c in ("年化", "最大回撤"):
            show[c] = show[c].map(lambda v: f"{v:+.2%}")
        show["期末"] = show["期末"].map(lambda v: f"{v:.3f}")
        print()
        print(show.to_string(index=False))
        df.to_csv(OUT_DIR / "r6_vs_v3_summary.csv", index=False, encoding="utf-8-sig")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
