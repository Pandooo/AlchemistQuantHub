#!/usr/bin/env python3
"""charts.py — model evaluate 图表 (类比 factor backtest charts).

4 张图 (matplotlib 缺失则 SKIP, 不阻塞):
  1. multi_horizon_peer_delta_bar.png   — 各 horizon peer_delta_ic_top3 柱状
  2. ic_horizon_bar.png                 — model.ic_mean 跨 horizon 柱状
  3. source_factors_ic_comparison.png   — model ic vs top source factors ic 并排 (若有数据)
  4. nav_curve.png                      — Phase B nav 曲线 + 回撤区 (仅 phase_b 跑过)

用法:
    .venv/bin/python3 agent/skills/model/evaluate/scripts/charts.py \\
        --eval-metrics model/research/<user>/<name>/rounds/r{N}/results/eval_metrics.json \\
        [--phase-b-nav model/research/<user>/<name>/rounds/r{N}/results/phase_b_nav.csv] \\
        --output-dir model/research/<user>/<name>/rounds/r{N}/results/charts/

退出码: 0 至少 1 张图成功 / 1 matplotlib 缺失全 SKIP / 2 输入缺失
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--eval-metrics", required=True)
    p.add_argument("--phase-b-nav", default=None, help="可选: phase_b_nav.csv 路径")
    p.add_argument("--output-dir", required=True)
    args = p.parse_args()

    eval_path = Path(args.eval_metrics)
    if not eval_path.exists():
        print(f"[FAIL] eval_metrics 不存在: {eval_path}", file=sys.stderr)
        return 2
    eval_m = json.loads(eval_path.read_text(encoding="utf-8"))

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as e:
        print(f"[SKIP] matplotlib 缺失 ({e}), 全部图表 SKIPPED", file=sys.stderr)
        return 1

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)

    code = eval_m.get("model_code", "model")
    n_ok = 0

    # ── 1. peer_delta_ic_top3 柱状 ──
    try:
        pdic = eval_m.get("peer_delta_ic_top3", {})
        if pdic:
            fig, ax = plt.subplots(figsize=(7, 4))
            horizons = sorted([int(h) for h in pdic.keys()])
            values = [float(pdic.get(str(h)) or float("nan")) for h in horizons]
            colors = ["#3fb950" if v > 0 else "#f85149" for v in values]
            ax.bar([str(h) for h in horizons], values, color=colors)
            ax.axhline(0, color="#8b949e", linewidth=0.8)
            ax.set_title(f"{code} — peer_delta_ic_top3 跨 horizon", fontsize=11)
            ax.set_xlabel("horizon (trade days)")
            ax.set_ylabel("peer_delta_ic_top3")
            ax.grid(axis="y", alpha=0.3)
            fig.tight_layout()
            fig.savefig(output / "multi_horizon_peer_delta_bar.png", dpi=120)
            plt.close(fig)
            n_ok += 1
            print(f"[OK] multi_horizon_peer_delta_bar.png")
    except Exception as e:  # noqa: BLE001
        print(f"[ERR] peer_delta_bar: {e}", file=sys.stderr)

    # ── 2. ic_mean 跨 horizon 柱状 ──
    try:
        ic_mean = eval_m.get("ic_mean", {})
        if ic_mean:
            fig, ax = plt.subplots(figsize=(7, 4))
            horizons = sorted([int(h) for h in ic_mean.keys()])
            values = [float(ic_mean.get(str(h)) or float("nan")) for h in horizons]
            ax.bar([str(h) for h in horizons], values, color="#58a6ff")
            ax.axhline(0, color="#8b949e", linewidth=0.8)
            ax.set_title(f"{code} — IC mean 跨 horizon", fontsize=11)
            ax.set_xlabel("horizon (trade days)")
            ax.set_ylabel("IC mean (spearman)")
            ax.grid(axis="y", alpha=0.3)
            fig.tight_layout()
            fig.savefig(output / "ic_horizon_bar.png", dpi=120)
            plt.close(fig)
            n_ok += 1
            print(f"[OK] ic_horizon_bar.png")
    except Exception as e:  # noqa: BLE001
        print(f"[ERR] ic_horizon_bar: {e}", file=sys.stderr)

    # ── 3. source factors IC 并排对比 (若 metrics 含 source_factor_ic) ──
    # 注: 当前 eval_metrics.json 不存 source_factor_ic, 此图占位 — 由 run_evaluate 后续扩展 dump
    src_ic = eval_m.get("source_factor_ic", {})
    if src_ic:
        try:
            fig, ax = plt.subplots(figsize=(9, 4.5))
            horizons = sorted({int(h) for codes in src_ic.values() for h in codes.keys()})
            model_ic = eval_m.get("ic_mean", {})
            n = len(src_ic) + 1
            width = 0.8 / n
            x_base = list(range(len(horizons)))
            for i, h in enumerate(horizons):
                ax.bar(x_base[i] - 0.4 + 0 * width, float(model_ic.get(str(h)) or 0),
                       width, label="model" if i == 0 else "", color="#58a6ff")
                for j, (fc, payload) in enumerate(src_ic.items(), start=1):
                    v = float(payload.get(str(h)) or 0)
                    ax.bar(x_base[i] - 0.4 + j * width, v, width,
                           label=fc if i == 0 else "")
            ax.set_xticks(x_base)
            ax.set_xticklabels([str(h) for h in horizons])
            ax.set_title(f"{code} — model.ic vs source factors", fontsize=11)
            ax.legend(fontsize=8, loc="best")
            ax.axhline(0, color="#8b949e", linewidth=0.8)
            fig.tight_layout()
            fig.savefig(output / "source_factors_ic_comparison.png", dpi=120)
            plt.close(fig)
            n_ok += 1
            print(f"[OK] source_factors_ic_comparison.png")
        except Exception as e:  # noqa: BLE001
            print(f"[ERR] source_factors_ic_comparison: {e}", file=sys.stderr)
    else:
        print(f"[SKIP] source_factors_ic_comparison (eval_metrics 无 source_factor_ic 字段)")

    # ── 4. nav 曲线 + drawdown (若 phase_b_nav.csv 存在) ──
    if args.phase_b_nav and Path(args.phase_b_nav).exists():
        try:
            import pandas as pd
            nav = pd.read_csv(args.phase_b_nav, index_col=0, parse_dates=True).iloc[:, 0]
            dd = nav / nav.cummax() - 1
            fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 6), sharex=True,
                                            gridspec_kw={"height_ratios": [3, 1]})
            ax1.plot(nav.index, nav.values, color="#58a6ff", linewidth=1.2)
            ax1.set_title(f"{code} — Phase B nav 曲线", fontsize=11)
            ax1.set_ylabel("nav")
            ax1.grid(alpha=0.3)
            ax2.fill_between(dd.index, dd.values, 0, color="#f85149", alpha=0.4)
            ax2.set_ylabel("drawdown")
            ax2.grid(alpha=0.3)
            fig.tight_layout()
            fig.savefig(output / "nav_curve.png", dpi=120)
            plt.close(fig)
            n_ok += 1
            print(f"[OK] nav_curve.png")
        except Exception as e:  # noqa: BLE001
            print(f"[ERR] nav_curve: {e}", file=sys.stderr)
    else:
        print(f"[SKIP] nav_curve (--phase-b-nav 未提供或文件不存在)")

    print(f"\n[OK] charts done — {n_ok} 张图生成 → {output}")
    return 0 if n_ok > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
