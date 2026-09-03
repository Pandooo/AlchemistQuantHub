#!/usr/bin/env python3
"""run_checkpoints.py — 跑 construct CP1-3, 输出 CONSTRUCT_LOG.md.

CP1: 短区间空跑 (start ~ start+5 trading days, run 跑通 + portfolio rows ≥ 1)
CP2: 完整区间, optimistic 约束 (排除约束误触发掩盖代码 bug)
CP3: 完整区间, SPEC §6 声明的目标模式 (verify 约束按数据可得性生效)

不验数值合理性 (sharpe/cum/单调) — 归 align.

用法:
    .venv/bin/python3 agent/skills/strategy/construct/scripts/run_checkpoints.py \\
        strategy/{user}/{category}/{name} \\
        [--round rN]   # 复用已存在的 r{N} 写 CONSTRUCT_LOG (预计算面板等已占轮场景); 默认开新轮

退出码: 0=PASS / 1=路径错 / 2=策略加载失败 / 3=CP FAIL
"""

from __future__ import annotations

import argparse
import math
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.utils.round_manager import (  # noqa: E402
    next_round_dir,
    save_round_metadata,
    set_latest_round_dir,
)


def short_window(start: str, days: int = 5) -> str:
    s = datetime.strptime(start, "%Y-%m-%d")
    return (s + timedelta(days=days + 10)).strftime("%Y-%m-%d")


def extract_spec_window(spec_path: Path) -> tuple[str, str]:
    txt = spec_path.read_text(encoding="utf-8")
    m = re.search(r"起止时间[*]*[:：\s]*(\d{4}-\d{2}-\d{2})\s*[~～到\-]+\s*(\d{4}-\d{2}-\d{2})", txt)
    return (m.group(1), m.group(2)) if m else ("2020-01-01", "2024-12-31")


def run_cp(label: str, runner, strategy_cls, **run_kwargs) -> dict:
    t0 = time.time()
    try:
        result = runner.run(strategy_cls, **run_kwargs)
        return {
            "label": label,
            "status": "PASS",
            "elapsed": time.time() - t0,
            "portfolio_rows": len(result.portfolio),
            "trades": len(result.trades),
            "nav_end": float(result.nav.nav.iloc[-1]) if len(result.nav.nav) else float("nan"),
            "total_returns": result.summary.get("total_returns"),
            "error": None,
        }
    except Exception as e:
        return {
            "label": label,
            "status": "FAIL",
            "elapsed": time.time() - t0,
            "portfolio_rows": 0,
            "trades": 0,
            "nav_end": float("nan"),
            "total_returns": None,
            "error": f"{type(e).__name__}: {e}",
        }


def evaluate(
    cp1: dict,
    cp2: dict,
    cp3: dict,
    *,
    allow_constraint_trade_expansion: bool = False,
) -> tuple[bool, list[str]]:
    issues: list[str] = []

    def structural_issue(checkpoint: dict) -> str | None:
        if checkpoint["status"] != "PASS":
            return checkpoint.get("error") or f"status={checkpoint['status']}"
        if checkpoint["portfolio_rows"] < 1:
            return f"portfolio_rows={checkpoint['portfolio_rows']}"
        if not math.isfinite(checkpoint["nav_end"]):
            return f"nav_end={checkpoint['nav_end']}"
        return None

    cp1_issue = structural_issue(cp1)
    if cp1_issue:
        issues.append(f"CP1: {cp1_issue}")

    cp2_issue = structural_issue(cp2)
    if cp2_issue:
        issues.append(f"CP2: {cp2_issue}")
    elif cp2["trades"] < 1:
        issues.append(f"CP2: trades={cp2['trades']}")

    cp3_issue = structural_issue(cp3)
    if cp3_issue:
        issues.append(f"CP3: {cp3_issue}")
    elif cp3["trades"] < 1:
        issues.append(f"CP3: trades={cp3['trades']}")
    elif not allow_constraint_trade_expansion and cp2["status"] == "PASS" and cp3["trades"] > cp2["trades"]:
        issues.append(f"CP3: trades={cp3['trades']} > CP2 trades={cp2['trades']}")
    return (not issues, issues)


def write_log(
    strategy_dir: Path,
    cp1: dict,
    cp2: dict,
    cp3: dict,
    passed: bool,
    issues: list[str],
    strategy_code: str,
    round_dir: Path | None = None,
) -> Path:
    if round_dir is not None:
        rdir = round_dir
        set_latest_round_dir(rdir)
    else:
        rdir = next_round_dir(strategy_dir)
    log_path = rdir / "CONSTRUCT_LOG.md"
    sections = [
        f"# Construct CP Log — {strategy_code}",
        "",
        f"- 跑时间: {datetime.now().isoformat(timespec='seconds')}",
        f"- 总体: **{'PASS' if passed else 'FAIL'}**",
        "",
    ]
    for cp, label in (
        (cp1, "CP1 — 短区间空跑 (数据通)"),
        (cp2, "CP2 — 完整区间, optimistic 约束 (代码通)"),
        (cp3, "CP3 — 完整区间, SPEC §6 约束 (约束按需启用)"),
    ):
        sections.extend(
            [
                f"## {label}",
                f"- status: {cp['status']}",
                f"- portfolio_rows: {cp['portfolio_rows']}",
                f"- trades: {cp['trades']}",
                f"- nav_end: {cp['nav_end']}",
                f"- total_returns: {cp['total_returns']}",
                f"- elapsed: {cp['elapsed']:.2f}s",
                f"- error: {cp['error'] or '—'}",
                "",
            ]
        )
    if issues:
        sections.append("## 失败原因")
        for i in issues:
            sections.append(f"- {i}")
    log_path.write_text("\n".join(sections), encoding="utf-8")
    save_round_metadata(
        rdir,
        phases={"construct": "done" if passed else "failed"},
        strategy_codes=[strategy_code],
        construct_passed=passed,
        construct_issues=issues,
    )
    return log_path


def main() -> int:
    parser = argparse.ArgumentParser(description="跑 construct CP1-3")
    parser.add_argument("strategy_dir", help="strategy/{user}/{cat}/{name}")
    parser.add_argument(
        "--round", dest="round_name", help="复用已存在的 r{N} 写 CONSTRUCT_LOG (预计算面板等已占轮场景); 默认开新轮"
    )
    args = parser.parse_args()

    sdir = Path(args.strategy_dir)
    if not sdir.is_absolute():
        sdir = ROOT / sdir
    if not sdir.exists():
        print(f"目录不存在: {sdir}", file=sys.stderr)
        return 1
    spec_path = sdir / "SPEC.md"
    strategy_py = sdir / "exploration" / "strategy.py"
    if not spec_path.exists() or not strategy_py.exists():
        print(f"缺 SPEC.md 或 exploration/strategy.py: {sdir}", file=sys.stderr)
        return 1

    round_dir: Path | None = None
    if args.round_name:
        if not re.match(r"^r\d+$", args.round_name):
            print(f"--round 须为 r{{N}} 格式: {args.round_name}", file=sys.stderr)
            return 1
        round_dir = sdir / "rounds" / args.round_name
        if not round_dir.is_dir():
            print(f"round 目录不存在: {round_dir}", file=sys.stderr)
            return 1

    from quant_core.strategy import BacktestConstraints, StrategyRunner
    from quant_core.strategy.registry import load_strategy_class

    try:
        strat_cls = load_strategy_class(strategy_py)
    except Exception as e:
        print(f"策略加载失败: {e}", file=sys.stderr)
        return 2

    spec_start, spec_end = extract_spec_window(spec_path)
    module = sys.modules.get(strat_cls.__module__)
    window_hook = getattr(module, "resolve_strategy_backtest_windows", None) if module else None
    if callable(window_hook):
        try:
            windows = window_hook(
                strategy_classes=[strat_cls],
                spec_path=spec_path,
            )
            resolved_window = windows[strat_cls.strategy_code]
            spec_start = str(resolved_window.get("start_date") or spec_start)
            spec_end = str(resolved_window["end_date"])
            strat_cls._resolved_backtest_window = dict(resolved_window)
        except Exception as exc:
            print(
                f"动态回测窗口解析失败: {type(exc).__name__}: {exc}",
                file=sys.stderr,
            )
            return 2
    short_end = short_window(spec_start, days=5)

    print(f"=== construct CP — {strat_cls.strategy_code} ===")
    print(f"SPEC §4 区间: {spec_start} ~ {spec_end}")
    print()

    runner = StrategyRunner()

    print("CP1: 短区间空跑 ...")
    cp1 = run_cp(
        "CP1",
        runner,
        strat_cls,
        spec_md_path=spec_path,
        start_date=spec_start,
        end_date=short_end,
        constraints=BacktestConstraints.optimistic(),
    )
    print(f"  {cp1['status']}  portfolio_rows={cp1['portfolio_rows']}  trades={cp1['trades']}  {cp1['elapsed']:.2f}s")

    print("CP2: 完整区间 (optimistic) ...")
    cp2 = run_cp(
        "CP2",
        runner,
        strat_cls,
        spec_md_path=spec_path,
        start_date=spec_start,
        end_date=spec_end,
        constraints=BacktestConstraints.optimistic(),
    )
    print(f"  {cp2['status']}  portfolio_rows={cp2['portfolio_rows']}  trades={cp2['trades']}  {cp2['elapsed']:.2f}s")

    print("CP3: 完整区间 (SPEC §6 约束) ...")
    cp3 = run_cp("CP3", runner, strat_cls, spec_md_path=spec_path, start_date=spec_start, end_date=spec_end)
    print(f"  {cp3['status']}  portfolio_rows={cp3['portfolio_rows']}  trades={cp3['trades']}  {cp3['elapsed']:.2f}s")
    print()

    passed, issues = evaluate(
        cp1,
        cp2,
        cp3,
        allow_constraint_trade_expansion=bool(getattr(strat_cls, "allow_constraint_trade_expansion", False)),
    )
    log_path = write_log(sdir, cp1, cp2, cp3, passed, issues, strat_cls.strategy_code, round_dir=round_dir)
    try:
        print(f"log: {log_path.relative_to(ROOT)}")
    except ValueError:
        print(f"log: {log_path}")

    if passed:
        print("\n✅ Construct CP1-3 全部 PASS")
        return 0
    print("\n❌ Construct CP FAIL:")
    for i in issues:
        print(f"  - {i}")
    return 3


if __name__ == "__main__":
    sys.exit(main())
