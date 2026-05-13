#!/usr/bin/env python3
"""run_backtest.py — strategy.backtest 主入口.

加载 exploration/strategy.py 所有 Strategy 类 → 调 RQAlphaPlusRunner →
落 rounds/r{N}/strategies/{STRATEGY_CODE}/ 标准产物 + sanity_check + 单策略 BACKTEST_REPORT.md.

设计:
- ★ **不在 rounds 内写 pre/post_backtest.py 中间脚本** — strategy.py + run.py 是 construct
  阶段交付物, 这里直接调 RQAlphaPlusRunner 即可
- 多 Strategy 类逐个跑 (run.main 是 dynamic-loaded module 内函数, pickle 困难; 单 Strategy
  内部 rqalpha event loop 已是 deterministic, 跨 Strategy 并行收益小)
- 单 Phase: 策略本身就是输出, 无 factor.backtest 那种 Phase B 策略复现层

用法:
    .venv/bin/python3 agent/plugins/auto-strategy/skills/backtest/scripts/run_backtest.py \\
        strategy/research/{user}/{cat}/{name} \\
        [--round rN]   # 默认用最新 r{N}; 显式指定时覆盖

退出码: 0=PASS / 1=路径错 / 2=策略加载失败 / 3=回测失败 / 4=SUSPECT 触发
"""

from __future__ import annotations

import argparse
import importlib.machinery
import importlib.util
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


# ---- 加载策略 + run.main ---------------------------------------------
def load_strategy_classes(strategy_py_path: Path) -> list:
    from quant_core.strategy import StrategyBase

    parent_pkg = f"_backtest_pkg_{strategy_py_path.parent.parent.name}"
    pkg_spec = importlib.machinery.ModuleSpec(parent_pkg, loader=None, is_package=True)
    pkg_module = importlib.util.module_from_spec(pkg_spec)
    pkg_module.__path__ = [str(strategy_py_path.parent)]
    sys.modules[parent_pkg] = pkg_module

    s_spec = importlib.util.spec_from_file_location(f"{parent_pkg}.strategy", strategy_py_path)
    s_mod = importlib.util.module_from_spec(s_spec)
    sys.modules[f"{parent_pkg}.strategy"] = s_mod
    s_spec.loader.exec_module(s_mod)

    classes: list = []
    main_cls = getattr(s_mod, "Strategy", None)
    if main_cls is not None and issubclass(main_cls, StrategyBase):
        classes.append(main_cls)
    for n in dir(s_mod):
        obj = getattr(s_mod, n)
        if (
            isinstance(obj, type)
            and issubclass(obj, StrategyBase)
            and obj is not StrategyBase
            and obj not in classes
        ):
            classes.append(obj)
    if not classes:
        raise RuntimeError(f"strategy.py 未找到 StrategyBase 子类: {strategy_py_path}")
    return classes


def load_run_main(run_py_path: Path):
    parent_pkg = f"_backtest_pkg_{run_py_path.parent.parent.name}"
    r_spec = importlib.util.spec_from_file_location(f"{parent_pkg}.run", run_py_path)
    r_mod = importlib.util.module_from_spec(r_spec)
    sys.modules[f"{parent_pkg}.run"] = r_mod
    r_spec.loader.exec_module(r_mod)
    if not hasattr(r_mod, "main"):
        raise RuntimeError("run.py 缺 main() 函数")
    return r_mod.main


def extract_spec_window(spec_path: Path) -> dict[str, Any]:
    txt = spec_path.read_text(encoding="utf-8")
    out: dict[str, Any] = {"start_date": "2020-01-01", "end_date": "2024-12-31"}
    sec_m = re.search(r"^#{1,3}\s*(§\s*)?4\s*[\.、]?\s*回测", txt, re.MULTILINE)
    if not sec_m:
        return out
    rest = txt[sec_m.end():]
    next_m = re.search(r"^#{1,3}\s*(§\s*)?5", rest, re.MULTILINE)
    sec = rest[:next_m.start()] if next_m else rest
    m = re.search(r"起止时间[:：\s]*(\d{4}-\d{2}-\d{2})\s*[~～到\-]+\s*(\d{4}-\d{2}-\d{2})", sec)
    if m:
        out["start_date"], out["end_date"] = m.group(1), m.group(2)
    return out


def save_strategy_artifacts(result, strat_dir: Path) -> dict[str, Any]:
    """落 nav.csv / portfolio.parquet / trades.csv / positions.parquet / summary.json / benchmark_nav.csv / statistic_*."""
    import math
    import pandas as pd

    strat_dir.mkdir(parents=True, exist_ok=True)

    nav = result.nav.nav
    if len(nav):
        nav_df = pd.DataFrame({
            "date": nav.index,
            "unit_net_value": nav.values,
            "daily_return": nav.pct_change().fillna(0.0).values,
            "drawdown": (nav / nav.cummax() - 1).values,
        })
        nav_df.to_csv(strat_dir / "nav.csv", index=False)

    if len(result.portfolio):
        result.portfolio.to_parquet(strat_dir / "portfolio.parquet")
    if len(result.trades):
        result.trades.to_csv(strat_dir / "trades.csv", index=False)
    if len(result.positions):
        result.positions.to_parquet(strat_dir / "positions.parquet")

    def _safe(v):
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return None
        if hasattr(v, "isoformat"):
            return v.isoformat()
        return v

    safe_summary = {k: _safe(v) for k, v in result.summary.items()
                    if isinstance(v, (str, int, float, bool, type(None))) or hasattr(v, "isoformat")}
    (strat_dir / "summary.json").write_text(
        json.dumps(safe_summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    if result.nav.benchmark_nav is not None and len(result.nav.benchmark_nav):
        bnav = result.nav.benchmark_nav
        pd.DataFrame({"date": bnav.index, "benchmark_nav": bnav.values}).to_csv(
            strat_dir / "benchmark_nav.csv", index=False
        )

    nav_summary = result.nav.summary()
    stat_all = {**nav_summary,
                "annualized_returns": safe_summary.get("annualized_returns"),
                "total_returns": safe_summary.get("total_returns"),
                "turnover": safe_summary.get("turnover"),
                "trades": len(result.trades),
                "portfolio_rows": len(result.portfolio)}
    pd.DataFrame([stat_all]).to_csv(strat_dir / "statistic_all.csv", index=False)

    if len(nav) >= 2:
        yearly = nav.groupby(nav.index.year).agg(["first", "last"])
        yearly.columns = ["start_nav", "end_nav"]
        yearly["annual_return"] = yearly["end_nav"] / yearly["start_nav"] - 1
        rets = nav.pct_change().fillna(0.0)
        yearly["volatility"] = rets.groupby(rets.index.year).std() * (252 ** 0.5)
        yearly["sharpe"] = yearly["annual_return"] / yearly["volatility"].replace(0, float("nan"))
        dd = nav / nav.cummax() - 1
        yearly["max_drawdown"] = dd.groupby(dd.index.year).min()
        yearly.to_csv(strat_dir / "statistic_by_year.csv")

    return stat_all


def render_charts(result, strat_dir: Path) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    charts = strat_dir / "charts"
    charts.mkdir(exist_ok=True)
    nav = result.nav.nav
    if not len(nav):
        return

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(nav.index, nav.values, label="strategy", color="C0")
    if result.nav.benchmark_nav is not None and len(result.nav.benchmark_nav):
        bnav = result.nav.benchmark_nav
        ax.plot(bnav.index, bnav.values, label="benchmark", color="gray", alpha=0.7)
    ax.set_title("NAV"); ax.legend(); ax.grid(alpha=0.3)
    fig.savefig(charts / "nav.png", dpi=100, bbox_inches="tight")
    plt.close(fig)

    dd = nav / nav.cummax() - 1
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.fill_between(dd.index, dd.values, 0, color="red", alpha=0.4)
    ax.set_title("Drawdown"); ax.grid(alpha=0.3)
    fig.savefig(charts / "drawdown.png", dpi=100, bbox_inches="tight")
    plt.close(fig)

    if len(nav) >= 30:
        try:
            monthly = nav.resample("ME").last().pct_change().fillna(0.0)
            heat = monthly.groupby([monthly.index.year, monthly.index.month]).first().unstack()
            fig, ax = plt.subplots(figsize=(10, max(2, len(heat) * 0.4)))
            im = ax.imshow(heat.values, cmap="RdYlGn", aspect="auto", vmin=-0.1, vmax=0.1)
            ax.set_xticks(range(12)); ax.set_xticklabels(range(1, 13))
            ax.set_yticks(range(len(heat))); ax.set_yticklabels(heat.index)
            ax.set_title("Monthly Returns Heatmap"); fig.colorbar(im, ax=ax)
            fig.savefig(charts / "annual_heatmap.png", dpi=100, bbox_inches="tight")
            plt.close(fig)
        except Exception:
            pass


def write_single_report(strategy_code: str, stat_all: dict, sanity_report: dict, strat_dir: Path) -> None:
    from agent.skills.strategy.backtest.scripts.sanity_check import render_markdown_section

    def _fmt(v, default="—"):
        if v is None:
            return default
        if isinstance(v, float):
            return f"{v:.4f}"
        return str(v)

    lines = [
        f"# Backtest Report — {strategy_code}",
        "",
        f"- 生成时间: {datetime.now().isoformat(timespec='seconds')}",
        "",
        "## 核心指标",
        "",
        "| 指标 | 值 |",
        "|---|---|",
        f"| 累计收益 cum_return | {_fmt(stat_all.get('cum_return'))} |",
        f"| 年化收益 annualized_return | {_fmt(stat_all.get('annualized_return'))} |",
        f"| 年化波动 annualized_vol | {_fmt(stat_all.get('annualized_vol'))} |",
        f"| Sharpe (NavFrame) | {_fmt(stat_all.get('sharpe'))} |",
        f"| Calmar | {_fmt(stat_all.get('calmar'))} |",
        f"| 最大回撤 max_drawdown | {_fmt(stat_all.get('max_drawdown'))} |",
        f"| Turnover | {_fmt(stat_all.get('turnover'))} |",
        f"| 成交笔数 | {_fmt(stat_all.get('trades'))} |",
        f"| Portfolio 行数 | {_fmt(stat_all.get('portfolio_rows'))} |",
        "",
        "## 图表",
        "",
        "![NAV](charts/nav.png)",
        "",
        "![Drawdown](charts/drawdown.png)",
        "",
        "![Annual Heatmap](charts/annual_heatmap.png)",
        "",
    ]
    lines.append(render_markdown_section(sanity_report))
    (strat_dir / "BACKTEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def run_single_strategy(strategy_cls, round_dir: Path, run_main, run_kwargs: dict) -> dict:
    from agent.skills.strategy.backtest.scripts.sanity_check import run_all_checks

    strat_dir = round_dir / "strategies" / strategy_cls.strategy_code
    strat_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    try:
        result = run_main(**run_kwargs)
        stat_all = save_strategy_artifacts(result, strat_dir)
        render_charts(result, strat_dir)
        sanity_report = run_all_checks(result)
        write_single_report(strategy_cls.strategy_code, stat_all, sanity_report, strat_dir)
        return {
            "strategy_code": strategy_cls.strategy_code,
            "status": "PASS", "elapsed": time.time() - t0,
            "stat_all": stat_all,
            "has_suspect": sanity_report["has_suspect"],
            "has_warn": sanity_report["has_warn"],
            "suspect_breaches": sanity_report["suspect_breaches"],
            "warn_breaches": sanity_report["warn_breaches"],
            "error": None,
        }
    except Exception as e:
        return {
            "strategy_code": strategy_cls.strategy_code,
            "status": "FAIL", "elapsed": time.time() - t0,
            "stat_all": {}, "has_suspect": False, "has_warn": False,
            "suspect_breaches": [], "warn_breaches": [],
            "error": f"{type(e).__name__}: {e}",
        }


def write_summary_csv(results: list[dict], round_dir: Path) -> None:
    import pandas as pd
    rows = []
    for r in results:
        s = r.get("stat_all") or {}
        rows.append({
            "strategy_code": r["strategy_code"],
            "status": r["status"],
            "annualized_return": s.get("annualized_return"),
            "sharpe": s.get("sharpe"),
            "max_drawdown": s.get("max_drawdown"),
            "calmar": s.get("calmar"),
            "turnover": s.get("turnover"),
            "trades": s.get("trades"),
            "suspect": r["has_suspect"],
            "elapsed_sec": round(r["elapsed"], 2),
        })
    (round_dir / "strategies").mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(round_dir / "strategies" / "_summary.csv", index=False)


def write_round_report(results: list[dict], round_dir: Path, spec_path: Path) -> None:
    any_suspect = any(r["has_suspect"] for r in results)
    any_fail = any(r["status"] == "FAIL" for r in results)
    lines = [
        f"# Backtest Report — round {round_dir.name}",
        "",
        f"- 生成时间: {datetime.now().isoformat(timespec='seconds')}",
        f"- SPEC: `{spec_path.name}`",
        f"- 总体: **{'❌ FAIL' if any_fail else ('⚠️ SUSPECT' if any_suspect else '✅ PASS')}**",
        "",
        "## §1 策略列表 (横向汇总)",
        "",
        "| strategy_code | status | annual_return | sharpe | max_drawdown | calmar | turnover | trades | suspect |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        s = r.get("stat_all") or {}
        def _f(v):
            if v is None: return "—"
            if isinstance(v, float): return f"{v:.4f}"
            return str(v)
        sus = "⚠️ SUSPECT" if r["has_suspect"] else "—"
        lines.append(
            f"| {r['strategy_code']} | {r['status']} | "
            f"{_f(s.get('annualized_return'))} | {_f(s.get('sharpe'))} | "
            f"{_f(s.get('max_drawdown'))} | {_f(s.get('calmar'))} | "
            f"{_f(s.get('turnover'))} | {_f(s.get('trades'))} | {sus} |"
        )
    lines.extend(["", "## §2 各策略详细结果", ""])
    for r in results:
        link = f"strategies/{r['strategy_code']}/BACKTEST_REPORT.md"
        flag = "❌" if r["status"] == "FAIL" else ("⚠️" if r["has_suspect"] else "✅")
        err = f" — error: `{r['error']}`" if r["error"] else ""
        lines.append(f"### {flag} {r['strategy_code']}")
        lines.append("")
        lines.append(f"详见 [{link}]({link}){err}")
        lines.append("")
    lines.extend([
        "## §3 下一步",
        "",
        ("- ❌ SUSPECT 触发 — 阻止 standard 入库, 路由排查 / 显式覆盖"
         if any_suspect else
         "- ✅ 无 SUSPECT — 可询问用户进入 `/auto-strategy:align` (有研报) 或 `/auto-strategy:standard`"),
    ])
    (round_dir / "BACKTEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def update_round_metadata(round_dir: Path, results: list[dict]) -> None:
    meta_path = round_dir / "_metadata.json"
    meta: dict = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    phases = meta.get("phases", {})
    phases["backtest"] = "done" if all(r["status"] == "PASS" for r in results) else "failed"
    meta["phases"] = phases
    meta["strategy_codes"] = [r["strategy_code"] for r in results]
    meta["backtest_suspect"] = any(r["has_suspect"] for r in results)
    meta["suspect_breaches"] = [b for r in results for b in r["suspect_breaches"]]
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="strategy.backtest 主入口")
    parser.add_argument("strategy_dir", help="strategy/research/{user}/{cat}/{name}")
    parser.add_argument("--round", dest="round_name", help="复用指定 r{N}, 默认用最新")
    args = parser.parse_args()

    sdir = Path(args.strategy_dir)
    if not sdir.is_absolute():
        sdir = ROOT / sdir
    if not sdir.exists():
        print(f"目录不存在: {sdir}", file=sys.stderr); return 1
    spec_path = sdir / "SPEC.md"
    strategy_py = sdir / "exploration" / "strategy.py"
    run_py = sdir / "exploration" / "run.py"
    if not spec_path.exists() or not strategy_py.exists() or not run_py.exists():
        print(f"缺 SPEC.md 或 exploration/{{strategy,run}}.py: {sdir}", file=sys.stderr); return 1

    rounds_dir = sdir / "rounds"
    if args.round_name:
        round_dir = rounds_dir / args.round_name
    else:
        existing = sorted((p for p in rounds_dir.glob("r*") if p.is_dir()),
                          key=lambda p: int(re.sub(r"\D", "", p.name) or 0))
        if not existing:
            print(f"无 rounds/r*: 先跑 /auto-strategy:construct 建立 r1", file=sys.stderr); return 1
        round_dir = existing[-1]
    if not round_dir.exists():
        print(f"round 目录不存在: {round_dir}", file=sys.stderr); return 1

    try:
        strategy_classes = load_strategy_classes(strategy_py)
        run_main = load_run_main(run_py)
    except Exception as e:
        print(f"策略加载失败: {e}", file=sys.stderr); return 2

    spec_cfg = extract_spec_window(spec_path)
    run_kwargs = dict(start_date=spec_cfg["start_date"], end_date=spec_cfg["end_date"])

    print(f"=== strategy.backtest — {round_dir.name} ===")
    print(f"SPEC §4: {spec_cfg['start_date']} ~ {spec_cfg['end_date']}")
    print(f"strategies: {[c.strategy_code for c in strategy_classes]}")
    print()

    results = []
    for cls in strategy_classes:
        print(f"[{cls.strategy_code}] running ...")
        r = run_single_strategy(cls, round_dir, run_main, run_kwargs)
        print(f"  {r['status']}  elapsed={r['elapsed']:.2f}s  suspect={r['has_suspect']}  warn={r['has_warn']}")
        if r["status"] == "FAIL":
            print(f"  error: {r['error']}")
        results.append(r)

    write_summary_csv(results, round_dir)
    write_round_report(results, round_dir, spec_path)
    update_round_metadata(round_dir, results)

    print()
    try:
        rel = round_dir.relative_to(ROOT)
        print(f"strategies/_summary.csv: {rel}/strategies/_summary.csv")
        print(f"BACKTEST_REPORT.md     : {rel}/BACKTEST_REPORT.md")
    except ValueError:
        print(f"output: {round_dir}")

    if any(r["status"] == "FAIL" for r in results):
        print("\n❌ 部分策略 FAIL"); return 3
    if any(r["has_suspect"] for r in results):
        print("\n⚠️ 业务嗅探 SUSPECT — 阻止 standard"); return 4
    print("\n✅ All PASS, no SUSPECT")
    return 0


if __name__ == "__main__":
    sys.exit(main())
