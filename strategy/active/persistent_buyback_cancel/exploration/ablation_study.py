"""硬筛选漏斗逐层消融 (用户指令 2026-06-10).

固定 W12N1 (12月窗口≥1次注销坐实), 对四硬指标做 leave-one-group-out 消融:
  baseline  — 原版 (全部硬指标)
  no_val    — 只去掉低估值 (F1 PE<20 + F2 PB<2)
  no_debt   — 只去掉低负债 (F5 资产负债率<60%)
  no_cash   — 只去掉高现金流 (F3 CFO三时点>0 + F4 CFO_TTM/市值>3%)
  only_bb   — 只保留回购 (去掉全部 F1-F5; Step0 universe 工程过滤保留)

产物 (rounds/r{N}/results/ablation/{pool}/):
  ablation_nav.csv          5 场景 NAV + 基准
  ablation_stats.csv        5 场景 全区间指标
  ablation_nav_compare.png  4+1 净值对比时序图

用法:
    .venv/bin/python3 strategy/panyue/active/persistent_buyback_cancel/exploration/ablation_study.py \
        [--pools CSI800 CSI300] [--round r3]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.strategy import StrategyRunner  # noqa: E402
from quant_core.strategy.registry import load_strategy_classes  # noqa: E402

STRAT_DIR = PROJECT_ROOT / "strategy/panyue/active/persistent_buyback_cancel"
SPEC_PATH = STRAT_DIR / "SPEC.md"

SCENARIOS = [
    # (key, label, skip 集, 额外 params 覆盖)
    ("baseline", "原版(全硬指标)", frozenset(), {}),
    ("no_val", "去掉低估值(F1F2)", frozenset({"valuation"}), {}),
    ("no_debt", "去掉低负债(F5)", frozenset({"debt"}), {}),
    ("no_cash", "去掉高现金流(F3F4)", frozenset({"cfo", "fcf"}), {}),
    ("only_bb", "只保留回购(去F1-F5)", frozenset({"valuation", "cfo", "fcf", "debt"}), {}),
    # 关键对照: 不含回购条件的纯因子组合 — 同 universe/top30/等权/月调,
    # 排序键 CFO_TTM/市值 (回购强度不可用), 回答 "alpha 来自回购还是纯低估值+现金流"
    ("val_cash_only", "纯低估值+高现金流(无回购)", frozenset({"debt"}),
     {"skip_buyback": True, "rank_by": "fcf_mv"}),
]

BASE_BY_POOL = {  # W12N1 × pool 的正式子策略类名
    "CSI800": "PBC_W12N1_CSI800_V1",
    "CSI300": "PBC_W12N1_CSI300_V1",
    "ALLA": "PBC_W12N1_ALLA_V1",
}


def _full_stats(nav: pd.Series, bench: pd.Series | None) -> dict:
    nav = nav.dropna().astype(float)
    cum = nav.iloc[-1] / nav.iloc[0] - 1
    ar = (1 + cum) ** (252 / max(len(nav) - 1, 1)) - 1
    dd = float((nav / nav.cummax() - 1).min())
    ret = nav.pct_change().dropna()
    sharpe = float(ret.mean() / ret.std() * np.sqrt(252)) if ret.std() > 0 else np.nan
    exc = np.nan
    if bench is not None and len(bench.dropna()) >= 2:
        b = bench.dropna().astype(float)
        bar_ = (1 + (b.iloc[-1] / b.iloc[0] - 1)) ** (252 / max(len(b) - 1, 1)) - 1
        exc = ar - bar_
    return {"cum_return": cum, "annual_return": ar, "excess_annual": exc,
            "max_drawdown": dd, "sharpe": sharpe,
            "calmar": ar / abs(dd) if dd < 0 else np.nan}


def run_pool(pool: str, round_name: str) -> None:
    classes = {c.strategy_code: c for c in load_strategy_classes(STRAT_DIR / "exploration/strategy.py")}
    base_cls = classes[BASE_BY_POOL[pool]]
    out_dir = STRAT_DIR / "rounds" / round_name / "results" / "ablation" / pool
    out_dir.mkdir(parents=True, exist_ok=True)

    # 增量模式: 已有 ablation_nav.csv 的场景直接复用, 只跑新场景
    prev_nav: pd.DataFrame | None = None
    prev_path = out_dir / "ablation_nav.csv"
    if prev_path.exists():
        prev_nav = pd.read_csv(prev_path, parse_dates=["date"]).set_index("date")

    runner = StrategyRunner()
    navs: dict[str, pd.Series] = {}
    bench_nav: pd.Series | None = None
    stats_rows = []
    for key, label, skip, extra in SCENARIOS:
        if prev_nav is not None and key in prev_nav.columns:
            navs[key] = prev_nav[key].dropna().rename(key)
            print(f"[{pool}] {key} ({label}) 复用已有 NAV", flush=True)
            continue
        cls = type(
            f"Ablation_{pool}_{key}",
            (base_cls,),
            {
                "strategy_code": f"{base_cls.strategy_code}_ABL_{key.upper()}",
                "strategy_name": f"{base_cls.strategy_name}-{label}",
                "PARAMS": {**base_cls.PARAMS, "skip": skip, **extra},
            },
        )
        print(f"[{pool}] {key} ({label}) running ...", flush=True)
        result = runner.run(cls, spec_md_path=SPEC_PATH)
        nav = result.nav.nav.rename(key)
        navs[key] = nav

    # 基准: 优先复用已有 csv 的 benchmark 列, 否则读类声明的 benchmark matrix
    if prev_nav is not None and "benchmark" in prev_nav.columns:
        bench_nav = prev_nav["benchmark"].dropna().rename("benchmark")
    if bench_nav is None:
        from quant_core.data.matrix import MatrixAdapter
        ma = MatrixAdapter()
        any_nav = next(iter(navs.values()))
        idx = ma.load_panel(base_cls.benchmark_field, start=str(any_nav.index[0].date()), end=str(any_nav.index[-1].date()))
        col = base_cls.benchmark_code
        if col in idx.columns:
            b = idx[col].dropna()
            bench_nav = (b / b.iloc[0]).rename("benchmark")

    for key, label, _skip, _extra in SCENARIOS:
        if key in navs:
            stats_rows.append({"scenario": key, "label": label, **_full_stats(navs[key], bench_nav)})

    # 落 CSV
    nav_df = pd.DataFrame(navs)
    if bench_nav is not None:
        nav_df["benchmark"] = bench_nav.reindex(nav_df.index)
    nav_df.to_csv(out_dir / "ablation_nav.csv", index_label="date")
    stats = pd.DataFrame(stats_rows)
    stats.to_csv(out_dir / "ablation_stats.csv", index=False)
    print(stats.round(3).to_string(index=False))

    # 对比时序图 (5 消融 + 纯因子对照 + 基准)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from quant_core.strategy.charts import _setup_plot_style
    _setup_plot_style()
    fig, ax = plt.subplots(figsize=(13.5, 6.4))
    colors = {"baseline": "#1f4e9c", "no_val": "#d62728", "no_debt": "#2ca02c",
              "no_cash": "#ff7f0e", "only_bb": "#9467bd", "val_cash_only": "#111111"}
    labels = {k: lb for k, lb, _s, _e in SCENARIOS}
    for key in navs:
        lw = 1.9 if key in ("baseline", "val_cash_only") else 1.4
        ls = "-." if key == "val_cash_only" else "-"
        ax.plot(nav_df.index, nav_df[key], label=f"{labels[key]} ({key})",
                color=colors[key], linewidth=lw, linestyle=ls)
    if "benchmark" in nav_df:
        ax.plot(nav_df.index, nav_df["benchmark"], label=f"基准 {base_cls.benchmark_name}",
                color="#888888", linewidth=1.2, linestyle="--")
    ax.set_title(f"W12N1_{pool} 硬筛选漏斗逐层消融 + 纯因子对照 — NAV 对比 (2020-01 ~ 2026-06)", pad=12)
    ax.set_ylabel("NAV")
    ax.legend(loc="upper left", frameon=False, fontsize=10)
    ax.grid(alpha=0.25)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    fig.tight_layout()
    fig.savefig(out_dir / "ablation_nav_compare.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"[{pool}] 产物 → {out_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pools", nargs="+", default=["CSI800", "CSI300"], choices=list(BASE_BY_POOL))
    parser.add_argument("--round", dest="round_name", default="r3")
    args = parser.parse_args()
    for pool in args.pools:
        run_pool(pool, args.round_name)


if __name__ == "__main__":
    main()
