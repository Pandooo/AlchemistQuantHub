"""_run_cp.py — FSR r1 CP1-3 跑批 (12 类, construct SKILL §4.2 多策略模式).

逐类: CP1 短区间空跑 (optimistic) → CP2 完整区间 (optimistic) → CP3 完整区间
(SPEC §6 约束: dividend/split matrix + 千1.5 + 滑点 5bps). 汇总写
rounds/r1/CONSTRUCT_LOG.md + _metadata.json.

Usage:
  .venv/bin/python3 exploration/_run_cp.py                # 全 12 类
  .venv/bin/python3 exploration/_run_cp.py FSR_300_EXNAV_XS_K15_W20 [...]  # 指定类
  .venv/bin/python3 exploration/_run_cp.py --cp1-only FSR_...
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

STRATEGY_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.strategy import BacktestConstraints, StrategyRunner  # noqa: E402
from quant_core.strategy.registry import load_strategy_classes  # noqa: E402
from quant_core.utils.round_manager import (  # noqa: E402
    save_round_metadata, set_latest_round_dir)

SPEC = STRATEGY_DIR / "SPEC.md"
ROUND_DIR = STRATEGY_DIR / "rounds" / "r1"
START, END = "2020-01-01", "2026-06-12"
SHORT_END = "2020-01-16"  # CP1: 首月末信号前 ~10 交易日空跑 (数据通即可)


def run_cp(runner, cls, label, **kw) -> dict:
    t0 = time.time()
    try:
        res = runner.run(cls, spec_md_path=SPEC, **kw)
        return {"label": label, "status": "PASS", "elapsed": time.time() - t0,
                "portfolio_rows": len(res.portfolio), "trades": len(res.trades),
                "nav_end": float(res.nav.nav.iloc[-1]) if len(res.nav.nav) else float("nan"),
                "error": None}
    except Exception as e:
        return {"label": label, "status": "FAIL", "elapsed": time.time() - t0,
                "portfolio_rows": 0, "trades": 0, "nav_end": float("nan"),
                "error": f"{type(e).__name__}: {e}"}


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    cp1_only = "--cp1-only" in sys.argv

    classes = load_strategy_classes(STRATEGY_DIR / "exploration" / "strategy.py")
    if args:
        classes = [c for c in classes if c.strategy_code in set(args)]
    runner = StrategyRunner()

    results: dict[str, dict] = {}
    for cls in classes:
        code = cls.strategy_code
        print(f"=== {code} ===", flush=True)
        cp1 = run_cp(runner, cls, "CP1", start_date=START, end_date=SHORT_END,
                     constraints=BacktestConstraints.optimistic())
        print(f"  CP1 {cp1['status']} rows={cp1['portfolio_rows']} "
              f"{cp1['elapsed']:.0f}s {cp1['error'] or ''}", flush=True)
        if cp1_only:
            results[code] = {"cp1": cp1}
            continue
        cp2 = run_cp(runner, cls, "CP2", start_date=START, end_date=END,
                     constraints=BacktestConstraints.optimistic())
        print(f"  CP2 {cp2['status']} trades={cp2['trades']} nav={cp2['nav_end']:.3f} "
              f"{cp2['elapsed']:.0f}s {cp2['error'] or ''}", flush=True)
        cp3 = run_cp(runner, cls, "CP3", start_date=START, end_date=END)
        print(f"  CP3 {cp3['status']} trades={cp3['trades']} nav={cp3['nav_end']:.3f} "
              f"{cp3['elapsed']:.0f}s {cp3['error'] or ''}", flush=True)
        results[code] = {"cp1": cp1, "cp2": cp2, "cp3": cp3}

    if cp1_only:
        return 0

    # ── 汇总 CONSTRUCT_LOG.md ──
    all_pass = True
    lines = [
        "# Construct CP Log — factor_swing_reversal r1 (12 类消融矩阵)",
        "",
        f"- 跑时间: {datetime.now().isoformat(timespec='seconds')}",
        f"- 区间: CP1 {START}~{SHORT_END} / CP2-3 {START}~{END}",
        "- CP2 = optimistic 全关约束; CP3 = SPEC §6 (dividend/split matrix, "
        "千1.5 flat cost, slippage 5bps)",
        "",
        "| strategy_code | CP1 | CP2 | CP2 trades | CP2 nav | CP3 | CP3 trades | CP3 nav |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for code, r in results.items():
        c1, c2, c3 = r["cp1"], r["cp2"], r["cp3"]
        ok = (c1["status"] == "PASS" and c1["portfolio_rows"] >= 1
              and c2["status"] == "PASS" and c2["nav_end"] == c2["nav_end"]
              and c2["trades"] >= 1
              and c3["status"] == "PASS" and c3["trades"] <= c2["trades"] * 1.05)
        all_pass &= ok
        lines.append(
            f"| {code} | {c1['status']} | {c2['status']} | {c2['trades']} | "
            f"{c2['nav_end']:.3f} | {c3['status']} | {c3['trades']} | {c3['nav_end']:.3f} |")
    errs = [(c, cp["error"]) for c, r in results.items()
            for cp in r.values() if cp["error"]]
    if errs:
        lines += ["", "## 失败明细"] + [f"- {c}: {e}" for c, e in errs]
    lines += ["", f"- 总体: **{'PASS' if all_pass else 'FAIL'}**",
              "- 备注: CP 仅验结构性 (跑通/区间覆盖/trades>0/约束生效); "
              "数值合理性归 backtest + align (SKILL §4.2 边界)。",
              "- CUMIC 序列摆动稀疏 (累计 IC 强趋势, 283 pivots vs 其他 2000+), "
              "对应 3 类低交易/空仓属预期特征, 非结构失败。"]
    log = ROUND_DIR / "CONSTRUCT_LOG.md"
    log.write_text("\n".join(lines), encoding="utf-8")
    set_latest_round_dir(ROUND_DIR)
    save_round_metadata(
        ROUND_DIR,
        phases={"construct": "done" if all_pass else "failed"},
        strategy_codes=sorted(results.keys()),
        construct_passed=all_pass,
    )
    json.dump(results, open(ROUND_DIR / "results" / "cp_results.json", "w"),
              ensure_ascii=False, indent=1, default=str)
    print(f"\n总体: {'PASS' if all_pass else 'FAIL'} → {log}")
    return 0 if all_pass else 2


if __name__ == "__main__":
    sys.exit(main())
