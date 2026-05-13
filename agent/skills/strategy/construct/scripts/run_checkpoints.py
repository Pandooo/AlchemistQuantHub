#!/usr/bin/env python3
"""run_checkpoints.py — 跑 construct CP1-3, 输出 CONSTRUCT_LOG.md.

CP1: 短区间空跑 (start ~ start+5 trading days, run 跑通 + portfolio rows ≥ 1)
CP2: 完整区间, optimistic 约束 (排除约束误触发掩盖代码 bug)
CP3: 完整区间, SPEC §6 声明的目标模式 (verify 约束按数据可得性生效)

不验数值合理性 (sharpe/cum/单调) — 归 align.

用法:
    .venv/bin/python3 agent/plugins/auto-strategy/skills/construct/scripts/run_checkpoints.py \\
        strategy/research/{user}/{category}/{name}

退出码: 0=PASS / 1=路径错 / 2=策略加载失败 / 3=CP FAIL
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


def load_strategy_class(strategy_py_path: Path):
    """加载 exploration/strategy.py 内 StrategyBase 子类 (主类 Strategy)."""
    from quant_core.strategy import StrategyBase

    spec_loader = importlib.util.spec_from_file_location(
        f"_scaffold_strategy_{strategy_py_path.parent.name}", strategy_py_path
    )
    if spec_loader is None or spec_loader.loader is None:
        raise RuntimeError(f"加载 strategy.py 失败: {strategy_py_path}")
    module = importlib.util.module_from_spec(spec_loader)
    spec_loader.loader.exec_module(module)
    cls = getattr(module, "Strategy", None)
    if cls is None:
        for n in dir(module):
            obj = getattr(module, n)
            if isinstance(obj, type) and issubclass(obj, StrategyBase) and obj is not StrategyBase:
                cls = obj
                break
    if cls is None:
        raise RuntimeError("strategy.py 内未找到 Strategy 类 (StrategyBase 子类)")
    return cls


def load_run_main(run_py_path: Path):
    """加载 exploration/run.py 的 main() 函数. run.py 用相对 import .strategy, 用 __package__ 注入."""
    # 给 strategy.py 一个模块身份, 让 run.py 的 `from .strategy import Strategy` 能解析
    parent_pkg = f"_scaffold_pkg_{run_py_path.parent.name}"
    strategy_py = run_py_path.parent / "strategy.py"

    pkg_spec = importlib.machinery.ModuleSpec(parent_pkg, loader=None, is_package=True)
    pkg_module = importlib.util.module_from_spec(pkg_spec)
    pkg_module.__path__ = [str(run_py_path.parent)]
    sys.modules[parent_pkg] = pkg_module

    s_spec = importlib.util.spec_from_file_location(
        f"{parent_pkg}.strategy", strategy_py
    )
    s_mod = importlib.util.module_from_spec(s_spec)
    sys.modules[f"{parent_pkg}.strategy"] = s_mod
    s_spec.loader.exec_module(s_mod)

    r_spec = importlib.util.spec_from_file_location(
        f"{parent_pkg}.run", run_py_path
    )
    r_mod = importlib.util.module_from_spec(r_spec)
    sys.modules[f"{parent_pkg}.run"] = r_mod
    r_spec.loader.exec_module(r_mod)

    if not hasattr(r_mod, "main"):
        raise RuntimeError("run.py 缺 main() 函数")
    return r_mod.main


def short_window(start: str, days: int = 5) -> str:
    s = datetime.strptime(start, "%Y-%m-%d")
    return (s + timedelta(days=days + 10)).strftime("%Y-%m-%d")


def extract_spec_window(spec_path: Path) -> tuple[str, str]:
    txt = spec_path.read_text(encoding="utf-8")
    m = re.search(r"起止时间[:：\s]*(\d{4}-\d{2}-\d{2})\s*[~～到\-]+\s*(\d{4}-\d{2}-\d{2})", txt)
    return (m.group(1), m.group(2)) if m else ("2020-01-01", "2024-12-31")


def run_cp(label: str, run_main, **overrides) -> dict:
    t0 = time.time()
    try:
        result = run_main(**overrides)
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
            "label": label, "status": "FAIL",
            "elapsed": time.time() - t0,
            "portfolio_rows": 0, "trades": 0,
            "nav_end": float("nan"), "total_returns": None,
            "error": f"{type(e).__name__}: {e}",
        }


def evaluate(cp1: dict, cp2: dict, cp3: dict) -> tuple[bool, list[str]]:
    issues: list[str] = []
    if cp1["status"] != "PASS" or cp1["portfolio_rows"] < 1:
        issues.append(f"CP1: {cp1.get('error') or f'portfolio_rows={cp1[chr(34)+chr(112)+chr(111)+chr(114)+chr(116)+chr(102)+chr(111)+chr(108)+chr(105)+chr(111)+chr(95)+chr(114)+chr(111)+chr(119)+chr(115)+chr(34)]}'}")
    if cp2["status"] != "PASS":
        issues.append(f"CP2: {cp2.get('error')}")
    elif cp2["nav_end"] != cp2["nav_end"]:
        issues.append("CP2: nav 末值 NaN")
    if cp3["status"] != "PASS":
        issues.append(f"CP3: {cp3.get('error')}")
    return (not issues, issues)


def write_log(strategy_dir: Path, cp1: dict, cp2: dict, cp3: dict,
              passed: bool, issues: list[str], strategy_code: str) -> Path:
    rounds = strategy_dir / "rounds"
    rounds.mkdir(exist_ok=True)
    existing = sorted(p.name for p in rounds.glob("r*") if p.is_dir())
    next_n = len(existing) + 1 if existing else 1
    rdir = rounds / f"r{next_n}"
    rdir.mkdir(exist_ok=True)
    log_path = rdir / "CONSTRUCT_LOG.md"
    sections = [
        f"# Construct CP Log — {strategy_code}",
        "",
        f"- 跑时间: {datetime.now().isoformat(timespec='seconds')}",
        f"- 总体: **{'PASS' if passed else 'FAIL'}**",
        "",
    ]
    for cp, label in ((cp1, "CP1 — 短区间空跑 (数据通)"),
                      (cp2, "CP2 — 完整区间, optimistic 约束 (代码通)"),
                      (cp3, "CP3 — 完整区间, SPEC §6 约束 (约束按需启用)")):
        sections.extend([
            f"## {label}",
            f"- status: {cp['status']}",
            f"- portfolio_rows: {cp['portfolio_rows']}",
            f"- trades: {cp['trades']}",
            f"- nav_end: {cp['nav_end']}",
            f"- total_returns: {cp['total_returns']}",
            f"- elapsed: {cp['elapsed']:.2f}s",
            f"- error: {cp['error'] or '—'}",
            "",
        ])
    if issues:
        sections.append("## 失败原因")
        for i in issues:
            sections.append(f"- {i}")
    log_path.write_text("\n".join(sections), encoding="utf-8")
    return log_path


def main() -> int:
    parser = argparse.ArgumentParser(description="跑 construct CP1-3")
    parser.add_argument("strategy_dir", help="strategy/research/{user}/{cat}/{name}")
    args = parser.parse_args()

    sdir = Path(args.strategy_dir)
    if not sdir.is_absolute():
        sdir = ROOT / sdir
    if not sdir.exists():
        print(f"目录不存在: {sdir}", file=sys.stderr)
        return 1
    spec_path = sdir / "SPEC.md"
    strategy_py = sdir / "exploration" / "strategy.py"
    run_py = sdir / "exploration" / "run.py"
    if not spec_path.exists() or not run_py.exists() or not strategy_py.exists():
        print(f"缺 SPEC.md 或 exploration/{{strategy,run}}.py: {sdir}", file=sys.stderr)
        return 1

    try:
        strat_cls = load_strategy_class(strategy_py)
        run_main = load_run_main(run_py)
    except Exception as e:
        print(f"策略加载失败: {e}", file=sys.stderr)
        return 2

    spec_start, spec_end = extract_spec_window(spec_path)
    short_end = short_window(spec_start, days=5)

    print(f"=== construct CP — {strat_cls.strategy_code} ===")
    print(f"SPEC §4 区间: {spec_start} ~ {spec_end}")
    print()

    from quant_core.strategy import BacktestConstraints

    print("CP1: 短区间空跑 ...")
    cp1 = run_cp("CP1", run_main,
                 start_date=spec_start, end_date=short_end,
                 constraints=BacktestConstraints.optimistic())
    print(f"  {cp1['status']}  portfolio_rows={cp1['portfolio_rows']}  trades={cp1['trades']}  {cp1['elapsed']:.2f}s")

    print("CP2: 完整区间 (optimistic) ...")
    cp2 = run_cp("CP2", run_main,
                 start_date=spec_start, end_date=spec_end,
                 constraints=BacktestConstraints.optimistic())
    print(f"  {cp2['status']}  portfolio_rows={cp2['portfolio_rows']}  trades={cp2['trades']}  {cp2['elapsed']:.2f}s")

    print("CP3: 完整区间 (SPEC §6 约束) ...")
    cp3 = run_cp("CP3", run_main, start_date=spec_start, end_date=spec_end)
    print(f"  {cp3['status']}  portfolio_rows={cp3['portfolio_rows']}  trades={cp3['trades']}  {cp3['elapsed']:.2f}s")
    print()

    passed, issues = evaluate(cp1, cp2, cp3)
    log_path = write_log(sdir, cp1, cp2, cp3, passed, issues, strat_cls.strategy_code)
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
