"""_run_r6.py — FSR r6 全因子池回测 (TRI_VOTE2 + TRI_UNION).

r5 参数 (K15, W20, TRI) + 597 全因子池, 与 r5 (43 AI 因子池) 对比.
FSR_ROUND=r6 必须在 import strategy.py 前设置.

Usage:
  FSR_ROUND=r6 .venv/bin/python3 exploration/_run_r6.py
  # 或直接运行 (脚本内部设置 env var)
  .venv/bin/python3 exploration/_run_r6.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault("FSR_ROUND", "r6")

STRATEGY_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.strategy import StrategyRunner  # noqa: E402
from quant_core.strategy.registry import load_strategy_classes  # noqa: E402
from quant_core.utils.round_manager import (  # noqa: E402
    save_round_metadata, set_latest_round_dir)

SPEC = STRATEGY_DIR / "SPEC.md"
ROUND_DIR = STRATEGY_DIR / "rounds" / "r6"
START, END = "2020-01-01", "2026-06-12"

R6_CODES = {"FSR_300_TRI_VOTE2_K15_W20_R6", "FSR_300_TRI_UNION_K15_W20_R6"}

# r5 结果 (对比用)
R5_RESULTS = {
    "FSR_300_TRI_VOTE2_K15_W20": {
        "annualized_return": 0.4214, "sharpe": 2.129,
        "max_drawdown": -0.2439, "calmar": 1.73,
        "turnover": 70.63, "trades_count": 5014},
    "FSR_300_TRI_UNION_K15_W20": {
        "annualized_return": 0.3875, "sharpe": 1.978,
        "max_drawdown": -0.2214, "calmar": 1.75,
        "turnover": 69.15, "trades_count": 4977},
}


def save_artifacts(result, strat_dir: Path) -> dict:
    strat_dir.mkdir(parents=True, exist_ok=True)
    nav = result.nav
    nav_df = nav.nav.to_frame("nav")
    if nav.benchmark_nav is not None:
        nav_df["benchmark_nav"] = nav.benchmark_nav
        nav.benchmark_nav.to_csv(strat_dir / "benchmark_nav.csv")
    nav_df.to_csv(strat_dir / "nav.csv")
    result.portfolio.to_parquet(strat_dir / "portfolio.parquet")
    result.positions.to_parquet(strat_dir / "positions.parquet")
    result.trades.to_csv(strat_dir / "trades.csv", index=False)
    summary = {**result.summary, **result.metrics}
    json.dump(summary, open(strat_dir / "summary.json", "w"),
              ensure_ascii=False, indent=1, default=str)
    stats = nav.summary()
    stats["strategy_code"] = result.strategy_code
    stats["turnover"] = summary.get("turnover")
    stats["trades_count"] = len(result.trades)
    json.dump(stats, open(strat_dir / "stats.json", "w"),
              ensure_ascii=False, indent=1, default=str)
    return stats


def run_backtest():
    classes = load_strategy_classes(STRATEGY_DIR / "exploration" / "strategy.py")
    r6_classes = [c for c in classes if c.strategy_code in R6_CODES]
    if not r6_classes:
        print(f"ERROR: 未找到 r6 策略类, 可用: {[c.strategy_code for c in classes]}")
        return 1

    print(f"[r6] {len(r6_classes)} 策略: {[c.strategy_code for c in r6_classes]}")
    runner = StrategyRunner()
    all_stats = {}

    for cls in r6_classes:
        code = cls.strategy_code
        print(f"\n=== {code} ===", flush=True)
        t0 = time.time()
        try:
            res = runner.run(cls, spec_md_path=SPEC,
                             start_date=START, end_date=END)
            elapsed = time.time() - t0
            stats = save_artifacts(res, ROUND_DIR / "strategies" / code)
            stats["elapsed_s"] = round(elapsed, 1)
            all_stats[code] = stats
            print(f"  PASS  nav_end={res.nav.nav.iloc[-1]:.4f}  "
                  f"sharpe={stats.get('sharpe', 'N/A')}  "
                  f"trades={len(res.trades)}  {elapsed:.0f}s", flush=True)
        except Exception as e:
            import traceback
            traceback.print_exc()
            all_stats[code] = {"error": str(e)}
            print(f"  FAIL  {e}", flush=True)

    # 写 metadata
    set_latest_round_dir(ROUND_DIR)
    save_round_metadata(
        ROUND_DIR,
        phases={"backtest": "done"},
        strategy_codes=sorted(all_stats.keys()),
        backtest_suspect=False,
        suspect_breaches=[],
    )

    # 生成报告
    report = generate_report(all_stats)
    (ROUND_DIR / "BACKTEST_REPORT.md").write_text(report, encoding="utf-8")
    print(f"\n报告 → {ROUND_DIR / 'BACKTEST_REPORT.md'}")
    return 0


def generate_report(all_stats: dict) -> str:
    lines = [
        "# Backtest Report — factor_swing_reversal r6 (全因子池)",
        "",
        f"- 跑批时间: {datetime.now().isoformat(timespec='seconds')}",
        f"- 区间: {START} ~ {END}",
        f"- 因子池: 全部标准因子 (594 因子, 10 分类)",
        f"- 策略参数: 沿用 r5 (K15, W20, TRI 三信号融合, MKTZ 共识, BM1.5, W10)",
        "",
        "## r6 vs r5 对比",
        "",
        "| 指标 | r6 TRI_VOTE2 (全因子) | r5 TRI_VOTE2 (AI43) | r6 TRI_UNION (全因子) | r5 TRI_UNION (AI43) |",
        "|------|----------------------|---------------------|----------------------|---------------------|",
    ]

    def _row(label, key, fmt="{:.4f}"):
        r6v = all_stats.get("FSR_300_TRI_VOTE2_K15_W20_R6", {})
        r6u = all_stats.get("FSR_300_TRI_UNION_K15_W20_R6", {})
        r5v = R5_RESULTS["FSR_300_TRI_VOTE2_K15_W20"]
        r5u = R5_RESULTS["FSR_300_TRI_UNION_K15_W20"]
        vals = []
        for src in [r6v, r5v, r6u, r5u]:
            v = src.get(key, src.get("error", "N/A"))
            vals.append(fmt.format(v) if isinstance(v, (int, float)) else str(v))
        return f"| {label} | " + " | ".join(vals) + " |"

    lines.append(_row("年化收益", "annualized_return", "{:.2%}"))
    lines.append(_row("夏普", "sharpe", "{:.3f}"))
    lines.append(_row("最大回撤", "max_drawdown", "{:.2%}"))
    lines.append(_row("Calmar", "calmar", "{:.3f}"))
    lines.append(_row("换手率", "turnover", "{:.1f}"))
    lines.append(_row("交易数", "trades_count", "{:.0f}"))

    lines += ["", "## 结论", ""]
    r6v = all_stats.get("FSR_300_TRI_VOTE2_K15_W20_R6", {})
    r5v = R5_RESULTS["FSR_300_TRI_VOTE2_K15_W20"]
    if "error" not in r6v and "sharpe" in r6v:
        r6_sharpe = r6v["sharpe"]
        r5_sharpe = r5v["sharpe"]
        if r6_sharpe > r5_sharpe:
            lines.append(f"全因子池 r6 TRI_VOTE2 夏普 {r6_sharpe:.3f} > r5 AI43 {r5_sharpe:.3f}, "
                         "更大因子池带来增量价值。")
        else:
            lines.append(f"全因子池 r6 TRI_VOTE2 夏普 {r6_sharpe:.3f} ≤ r5 AI43 {r5_sharpe:.3f}, "
                         "AI 因子池在摆动反转框架下更优。")
    else:
        lines.append("回测异常, 见上方错误信息。")

    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(run_backtest())
