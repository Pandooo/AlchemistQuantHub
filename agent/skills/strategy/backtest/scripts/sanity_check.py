"""strategy backtest 业务嗅探 (写入 BACKTEST_REPORT.md 末段)

新架构下 rqalpha event loop + history_bars 物理切片 + StrategyBase 0 数据耦合
已经把"前视防御"做成铁桶 (见 construct SKILL §3.1 P0 铁律).

但**业务级嗅探**仍有独立价值: "策略好得离谱"是前视偏差最强的间接信号,
即使代码合规, 仍可能因为 quant_core 上游 (rqalpha mod / matrix 数据穿越) 引入偏差.

本模块封装 5 个业务嗅探函数 + 1 个 SUSPECT 总判定, 由 backtest skill 的
run_backtest.py 在生成 BACKTEST_REPORT.md 时调用, 写入"业务嗅探"节.
SUSPECT 触发 → strategy-standard 入库 gate 阻止.

设计参考 (并改造) agent/skills/factor/backtest/scripts/sanity_check.py — 改为策略口径.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


# A 股策略经验阈值 — 任一项超过 → SUSPECT (阻止 standard 入库)
EXTREME_THRESHOLDS = {
    "sharpe":              5.0,   # >5 极少见, A 股选股天花板典型 2-3
    "calmar":              5.0,   # >5 同上
    "annualized_return":   0.50,  # 年化 >50% 非高频几乎不可能
    "long_annual_return":  0.40,  # 多头年化 >40% 警惕
}

# 单日 NAV 跳变阈值 (撮合 bug / 数据穿越的间接信号)
NAV_JUMP_THRESHOLD = 0.20      # 单日 |ret| > 20% → SUSPECT

# 太顺畅 (cum 高 + maxdd 极小) — 经典前视症状
SMOOTH_CUM_THRESHOLD = 0.30    # cum_return > 30%
SMOOTH_MAXDD_ABS_THRESHOLD = 0.02   # 且 |maxdd| < 2%

# Turnover sanity (年化换手率)
TURNOVER_HIGH = 50             # >50 → WARN
TRADE_COUNT_HIGH = 50000       # 总成交笔数 >50k → WARN (高频)


# ---- 5 个嗅探函数 ----------------------------------------------------
def check_extreme_metrics(summary: dict[str, Any], nav_metrics: dict[str, float]) -> dict[str, Any]:
    """sharpe / calmar / 年化收益 / 多头年化 任一超阈值 → SUSPECT."""
    breaches = []
    # sharpe: rqalpha summary 给 nan (无 risk_free); 用 NavFrame 自算的
    sharpe = nav_metrics.get("sharpe", 0.0)
    if sharpe is not None and abs(sharpe) > EXTREME_THRESHOLDS["sharpe"]:
        breaches.append(f"sharpe={sharpe:.2f} > {EXTREME_THRESHOLDS['sharpe']}")
    calmar = nav_metrics.get("calmar", 0.0)
    if calmar is not None and abs(calmar) > EXTREME_THRESHOLDS["calmar"]:
        breaches.append(f"calmar={calmar:.2f} > {EXTREME_THRESHOLDS['calmar']}")
    ann = summary.get("annualized_returns")
    if ann is not None and abs(ann) > EXTREME_THRESHOLDS["annualized_return"]:
        breaches.append(f"annualized_returns={ann:.4f} > {EXTREME_THRESHOLDS['annualized_return']}")
    long_ann = summary.get("long_annualized_returns") or summary.get("long_annual")
    if long_ann is not None and abs(long_ann) > EXTREME_THRESHOLDS["long_annual_return"]:
        breaches.append(f"long_annual={long_ann:.4f} > {EXTREME_THRESHOLDS['long_annual_return']}")
    return {"name": "extreme_metrics", "level": "SUSPECT" if breaches else "OK", "breaches": breaches}


def check_unrealistic_drawdown(nav_metrics: dict[str, float]) -> dict[str, Any]:
    """cum_return 高但 maxdd 极小 (太顺畅) → SUSPECT."""
    cum = nav_metrics.get("cum_return", 0.0)
    maxdd = abs(nav_metrics.get("max_drawdown", 0.0))
    if cum > SMOOTH_CUM_THRESHOLD and maxdd < SMOOTH_MAXDD_ABS_THRESHOLD:
        return {
            "name": "unrealistic_drawdown",
            "level": "SUSPECT",
            "breaches": [f"cum_return={cum:.4f} > {SMOOTH_CUM_THRESHOLD} 但 |maxdd|={maxdd:.4f} < {SMOOTH_MAXDD_ABS_THRESHOLD}"],
        }
    return {"name": "unrealistic_drawdown", "level": "OK", "breaches": []}


def check_nav_jumps(nav: pd.Series) -> dict[str, Any]:
    """单日 NAV 收益率绝对值 > 20% → SUSPECT (撮合 bug / 数据穿越)."""
    if len(nav) < 2:
        return {"name": "nav_jumps", "level": "OK", "breaches": []}
    rets = nav.pct_change().dropna()
    jumps = rets[rets.abs() > NAV_JUMP_THRESHOLD]
    if len(jumps):
        sample = jumps.head(3).to_dict()
        sample_str = ", ".join(f"{pd.Timestamp(d).date()}={r:.4f}" for d, r in sample.items())
        return {
            "name": "nav_jumps",
            "level": "SUSPECT",
            "breaches": [f"{len(jumps)} 天 |日收益率| > {NAV_JUMP_THRESHOLD} (前 3: {sample_str})"],
        }
    return {"name": "nav_jumps", "level": "OK", "breaches": []}


def check_turnover_sanity(summary: dict[str, Any]) -> dict[str, Any]:
    """年化换手率 > 50 → WARN (高频策略需另接 1m frequency)."""
    turnover = summary.get("turnover")
    if turnover is not None and abs(turnover) > TURNOVER_HIGH:
        return {
            "name": "turnover_sanity",
            "level": "WARN",
            "breaches": [f"turnover={turnover:.2f} > {TURNOVER_HIGH} (高频策略需另接 1m frequency)"],
        }
    return {"name": "turnover_sanity", "level": "OK", "breaches": []}


def check_trade_count(trades: pd.DataFrame) -> dict[str, Any]:
    """成交笔数 0 → WARN (策略未生效); > 50k → WARN (高频)."""
    n = len(trades)
    if n == 0:
        return {
            "name": "trade_count",
            "level": "WARN",
            "breaches": ["全程零成交 (handle_bar 可能没下单 / universe 缺数据)"],
        }
    if n > TRADE_COUNT_HIGH:
        return {
            "name": "trade_count",
            "level": "WARN",
            "breaches": [f"trades={n} > {TRADE_COUNT_HIGH} (高频策略需另接 1m frequency)"],
        }
    return {"name": "trade_count", "level": "OK", "breaches": []}


# ---- 总判定 ----------------------------------------------------------
def run_all_checks(result) -> dict[str, Any]:
    """接 BacktestResult, 跑全部 5 个嗅探函数 + 汇总 SUSPECT/WARN."""
    summary = result.summary if hasattr(result, "summary") else {}
    nav_metrics = result.nav.summary() if hasattr(result, "nav") else {}
    nav_series = result.nav.nav if hasattr(result, "nav") else pd.Series(dtype=float)
    trades = result.trades if hasattr(result, "trades") else pd.DataFrame()

    checks = [
        check_extreme_metrics(summary, nav_metrics),
        check_unrealistic_drawdown(nav_metrics),
        check_nav_jumps(nav_series),
        check_turnover_sanity(summary),
        check_trade_count(trades),
    ]
    suspects = [c for c in checks if c["level"] == "SUSPECT"]
    warns = [c for c in checks if c["level"] == "WARN"]
    return {
        "checks": checks,
        "has_suspect": bool(suspects),
        "has_warn": bool(warns),
        "suspect_breaches": [b for c in suspects for b in c["breaches"]],
        "warn_breaches": [b for c in warns for b in c["breaches"]],
    }


# ---- markdown 渲染 ---------------------------------------------------
def render_markdown_section(report: dict[str, Any]) -> str:
    """生成 BACKTEST_REPORT.md 末段的"业务嗅探"小节."""
    lines = ["", "## 业务嗅探", ""]
    if report["has_suspect"]:
        lines.append("**⚠️ SUSPECT 触发 — 阻止 standard 入库, 必须排查上游或显式覆盖**")
        lines.append("")
    elif report["has_warn"]:
        lines.append("ℹ️ WARN — 不阻止 standard, 但建议关注")
        lines.append("")
    else:
        lines.append("✅ 全部嗅探通过")
        lines.append("")
    lines.append("| 检测 | 状态 | 详情 |")
    lines.append("|---|---|---|")
    for c in report["checks"]:
        emoji = {"SUSPECT": "❌", "WARN": "⚠️", "OK": "✅"}.get(c["level"], "?")
        detail = "; ".join(c["breaches"]) if c["breaches"] else "—"
        lines.append(f"| {c['name']} | {emoji} {c['level']} | {detail} |")
    return "\n".join(lines)
