#!/usr/bin/env python3
"""TMT 板块三因子对比: HQB_NEW vs r6 三 seed 集成 vs 华源 V3。

三列 (只出 TMT 域):
  ① 多头净值走势 (含池内等权基准, 起点归一)
  ② 多头相对基准净值 (long_nav / benchmark_nav) —— 剔掉板块涨跌, 只看选股
  ③ 分组累计收益柱状 (20 组, 同窗口重算)

统计表固定四项 (绝对/相对 × 年化/回撤):
  绝对年化 · 相对年化 · 绝对最大回撤 · 相对最大回撤

★ 窗口: 三条曲线取共同交易日, 再截到**最早的分数终点**。华源 V3 的分数止于
  2026-06-12, 若不截, 它在 TMT 池的净值会一直跑到 2026-08-17 —— 那 45 天是没有
  新信号的旧持仓, 会污染它的年化 (实测 40.21% → 37.89%)。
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

ROUNDS = ROOT / "factor/panyue/abcm_research/rounds"
OUT_DIR = ROUNDS / "r6/plots"

# key → (显示名, 候选目录, 分数文件, 颜色)
CANDS = [
    ("hqb", "HQB_NEW (外部因子)", "r6/factors/HQB_NEW", "#8e44ad"),
    ("r6", "r6 只剥质量+红利 (3 seed 集成)", "r6/factors/ABCM_R6_3SEED_TMT", "#27ae60"),
    ("v3", "华源 V3 (对标目标)", "r5/factors/HY_V3_TMT", "#2980b9"),
]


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


def _score_end(rel: str) -> pd.Timestamp | None:
    f = ROUNDS / rel / "score.parquet"
    if not f.exists():
        return None
    idx = pd.to_datetime(pd.read_parquet(f, columns=[]).index)
    return idx.max() if len(idx) else None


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

    longs, rels, benches = {}, {}, {}
    for key, _, rel, _ in CANDS:
        longs[key] = _nav(rel, "long_nav")
        rels[key] = _nav(rel, "long_relative_nav")
        benches[key] = _nav(rel, "benchmark_nav")
    missing = [k for k, v in longs.items() if v is None]
    if missing:
        print(f"[FAIL] 缺净值: {missing} — 先把对应候选跑完回测")
        return 1

    ends = [e for e in (_score_end(rel) for _, _, rel, _ in CANDS) if e is not None]
    end = min(ends)
    common = None
    for s in longs.values():
        common = s.index if common is None else common.intersection(s.index)
    common = common[common <= end]
    print(f"★ 共同窗口 {common[0].date()} → {common[-1].date()} ({len(common)} 交易日)")
    print(f"  截断日取三者分数终点的最小值: {end.date()}")

    fig, (ax_nav, ax_rel, ax_grp) = plt.subplots(1, 3, figsize=(23, 6.2))
    rows = []

    for key, name, rel_path, color in CANDS:
        st = dict(color=color, lw=2.1, label=name)
        x = longs[key].loc[common]
        x = x / x.iloc[0]
        ax_nav.plot(x.index, x.values, **st)

        r = rels[key]
        rx = None
        if r is not None:
            rx = r.loc[r.index.intersection(common)]
            if len(rx) > 1:
                rx = rx / rx.iloc[0]
                ax_rel.plot(rx.index, rx.values, **st)

        rows.append({
            "因子": name,
            "绝对年化": _ann(x),
            "相对年化": _ann(rx) if rx is not None and len(rx) > 1 else np.nan,
            "绝对最大回撤": _mdd(x),
            "相对最大回撤": _mdd(rx) if rx is not None and len(rx) > 1 else np.nan,
            "期末净值": float(x.iloc[-1]),
            "期末相对净值": float(rx.iloc[-1]) if rx is not None and len(rx) > 1 else np.nan,
        })

    bench = next((b for b in benches.values() if b is not None), None)
    if bench is not None:
        xb = bench.loc[bench.index.intersection(common)]
        if len(xb) > 1:
            xb = xb / xb.iloc[0]
            ax_nav.plot(xb.index, xb.values, color="#95a5a6", lw=1.3, ls="--",
                        label="基准: TMT 池内等权")

    ax_nav.set_title(f"TMT 板块 — ① 多头净值走势\n{common[0].date()} → {common[-1].date()} "
                     f"({len(common)} 交易日, 起点归一)")
    ax_nav.set_ylabel("净值 (NET, 单边千1.5)")
    ax_nav.legend(loc="upper left", fontsize=9)
    ax_nav.grid(alpha=0.3)
    ax_nav.axhline(1.0, color="gray", lw=0.8, ls=":", alpha=0.6)

    ax_rel.axhline(1.0, color="#c0392b", lw=1.0, ls="--", alpha=0.8)
    ax_rel.set_title("TMT 板块 — ② 多头 ÷ 池内等权基准\n剔掉板块涨跌, 只看选股")
    ax_rel.set_ylabel("相对净值 (>1 即跑赢基准)")
    ax_rel.legend(loc="upper left", fontsize=9)
    ax_rel.grid(alpha=0.3)

    # ③ 分组累计收益
    bars, labels = {}, []
    for key, name, rel_path, color in CANDS:
        f = ROUNDS / rel_path / "group_nav.parquet"
        if not f.exists():
            continue
        g = pd.read_parquet(f)
        g.index = pd.to_datetime(g.index)
        gi = g.reindex(common).dropna(how="all")
        if gi.empty:
            continue
        cols = sorted(gi.columns, key=lambda c: int(str(c).lstrip("Gg") or 0))
        vals = []
        for c in cols:
            s = gi[c].dropna()
            vals.append(float(s.iloc[-1] / s.iloc[0] - 1) if len(s) > 1 else np.nan)
        bars[key] = (np.array(vals), color, name)
        labels = [f"G{i+1}" for i in range(len(cols))]
    if bars:
        x = np.arange(len(labels))
        w = 0.8 / max(len(bars), 1)
        for i, (key, (vals, color, name)) in enumerate(bars.items()):
            ax_grp.bar(x + i * w - 0.4 + w / 2, vals * 100, width=w,
                       color=color, alpha=0.85, label=name)
        ax_grp.set_title("TMT 板块 — ③ 分组累计收益 (20 组, 同窗口重算)")
        ax_grp.set_ylabel("累计收益 (%)")
        ax_grp.set_xticks(x)
        ax_grp.set_xticklabels(labels, rotation=90, fontsize=7)
        ax_grp.axhline(0, color="black", lw=0.9)
        ax_grp.legend(loc="upper left", fontsize=9)
        ax_grp.grid(alpha=0.3, axis="y")

    fig.suptitle(
        "TMT 板块 (申万 电子+计算机+传媒+通信) — HQB_NEW vs r6 (3 seed) vs 华源 V3\n"
        "月末信号 · T+1 收盘调仓 · 单边千1.5 NET · 20 组 · 高分做多 · 基准=TMT 池内等权",
        fontsize=15, y=1.0)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    out = OUT_DIR / "tmt_hqb_vs_r6_3seed_vs_v3.png"
    fig.savefig(out, dpi=140, bbox_inches="tight")
    print(f"\n图已保存: {out}")

    df = pd.DataFrame(rows)
    show = df.copy()
    for c in ("绝对年化", "相对年化", "绝对最大回撤", "相对最大回撤"):
        show[c] = show[c].map(lambda v: f"{v:+.2%}" if pd.notna(v) else "—")
    for c in ("期末净值", "期末相对净值"):
        show[c] = show[c].map(lambda v: f"{v:.3f}" if pd.notna(v) else "—")
    print()
    print(show.to_string(index=False))
    df.to_csv(OUT_DIR / "tmt_hqb_vs_r6_3seed_vs_v3.csv", index=False, encoding="utf-8-sig")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
