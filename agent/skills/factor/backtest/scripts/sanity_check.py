"""factor backtest 业务嗅探 (post_backtest 自动调用)

新架构下 calc 物理切片 + validators AST + FactorRunner 严格逐 bar
已经把"前视防御"做成铁桶 (见 quant_core.factor.execute._build_window_data 注释)。

但**业务级嗅探**仍有独立价值: "因子好得离谱"是前视偏差最强的间接信号,
即使逐 bar 物理切片通过, 仍可能因为 quant_core 上游 (scorer/strategy 内核) 引入偏差导致。

本模块封装 4 个业务嗅探函数 + 1 个 SUSPECT 总判定, 由 backtest skill 的
post_backtest.py 在 BACKTEST_REPORT.md 末段调用, 写入"业务嗅探"节。
SUSPECT 触发 → factor-standard 入库 gate 阻止。

迁自 (并精简) 旧 agent/skills/factor/debug/scripts/sanity_check.py 的 L5 关键检查;
保留 4 个核心函数, 删 CLI / turnover / autocorrelation / equity_volatility (低价值或难自动接入)。
"""

from __future__ import annotations

import numpy as np
import pandas as pd


# A股因子策略经验阈值 — 任一项超过 → SUSPECT (阻止 standard 入库)
EXTREME_THRESHOLDS = {
    "rank_ic_mean":   0.10,   # >10% 极少见, 典型好因子 3-8%
    "rank_icir":      2.5,    # >2.5 除高频外几乎不可能
    "ls_annual":      0.25,   # 多空年化 >25% 需警惕
    "ls_sharpe":      3.0,    # 多空 Sharpe >3.0
    "ls_calmar":      3.0,    # 多空 Calmar >3.0
    "long_annual":    0.30,   # 多头年化 >30%
    "ic_cumulative_slope": 0.50,  # 累计IC年化斜率 >0.50
}


def check_group_monotonicity(group_nav: pd.DataFrame) -> dict:
    """分组净值单调性: 检测中间组紊乱 + G1-G2 跳跃异常。"""
    n_groups = len(group_nav.columns)
    if n_groups < 3:
        return {"check": "分组单调性", "passed": True, "message": "分组数<3, 跳过"}

    terminal_vals = [float(group_nav.iloc[-1, i]) for i in range(n_groups)]
    pairwise_correct = sum(1 for i in range(n_groups - 1) if terminal_vals[i] >= terminal_vals[i + 1])
    pairwise_ratio = pairwise_correct / (n_groups - 1)

    if n_groups >= 5:
        middle = terminal_vals[1:-1]
        mid_correct = sum(1 for i in range(len(middle) - 1) if middle[i] >= middle[i + 1])
        middle_ratio = mid_correct / (len(middle) - 1) if len(middle) > 1 else 1.0
    else:
        middle_ratio = pairwise_ratio

    gaps = [terminal_vals[i] - terminal_vals[i + 1] for i in range(n_groups - 1)]
    g1_g2_gap = gaps[0]
    other_gaps = gaps[1:] if len(gaps) > 1 else [0]
    mean_other_gap = float(np.mean(other_gaps)) if other_gaps else 0
    jump_ratio = g1_g2_gap / mean_other_gap if abs(mean_other_gap) > 1e-6 else 0

    issues = []
    passed = True
    if pairwise_ratio < 0.6:
        issues.append(f"整体单调性差 ({pairwise_ratio:.0%})")
        passed = False
    if middle_ratio < 0.4 and pairwise_ratio > 0.5:
        issues.append(f"中间组紊乱 (中间{middle_ratio:.0%} vs 整体{pairwise_ratio:.0%})")
        passed = False
    if abs(jump_ratio) > 3.0:
        issues.append(f"G1-G2跳跃异常 (倍数={jump_ratio:.1f}x)")
        passed = False

    return {
        "check": "分组单调性",
        "value": {"pairwise_ratio": pairwise_ratio, "middle_ratio": middle_ratio, "jump_ratio": jump_ratio},
        "passed": passed,
        "message": "; ".join(issues) if issues else f"分组单调性良好 (逐对{pairwise_ratio:.0%}, 中间{middle_ratio:.0%})",
    }


def check_group_direction(group_nav: pd.DataFrame, ascending: bool = False) -> dict:
    """分组方向: G1 应该是最优组; 倒转可能是因子方向写反或前视。"""
    g1 = float(group_nav.iloc[-1, 0])
    g_last = float(group_nav.iloc[-1, -1])
    correct = (g1 <= g_last) if ascending else (g1 >= g_last)
    return {
        "check": "分组方向",
        "passed": correct,
        "message": f"G1={g1:.2f}, G{len(group_nav.columns)}={g_last:.2f}"
                   + ("" if correct else " — 方向倒转, 检查因子方向或前视偏差"),
    }


def check_ic_cumulative_slope(ic_series: pd.Series, freq_per_year: int = 12) -> dict:
    """累计 IC 年化斜率: 正常 <0.50/年, 超过疑似前视虚高。"""
    if ic_series is None or len(ic_series) < freq_per_year:
        return {"check": "累计IC斜率", "passed": True, "message": "数据不足, 跳过", "value": None}
    n_years = len(ic_series) / freq_per_year
    slope = float(ic_series.cumsum().iloc[-1]) / n_years if n_years > 0 else 0
    threshold = EXTREME_THRESHOLDS["ic_cumulative_slope"]
    passed = abs(slope) <= threshold
    return {
        "check": "累计IC斜率",
        "value": slope,
        "passed": passed,
        "message": f"累计IC年化斜率={slope:.3f}" + ("" if passed else f" — 超过阈值 {threshold}, 疑似前视虚高"),
    }


def check_extreme_metrics(metrics: dict) -> dict:
    """极端指标 SUSPECT: 任一关键指标超阈值 → 触发, 阻止 standard 入库。"""
    breaches = []
    for key, threshold in EXTREME_THRESHOLDS.items():
        val = metrics.get(key)
        if val is None:
            continue
        val = abs(float(val))
        if val > threshold:
            breaches.append(f"{key}={val:.4f} 超过阈值 {threshold} (超出 {(val/threshold - 1)*100:.0f}%)")
    passed = not breaches
    return {
        "check": "极端指标回检",
        "passed": passed,
        "severity": "OK" if passed else "SUSPECT",
        "n_breaches": len(breaches),
        "breaches": breaches,
        "message": "所有指标在合理范围内" if passed
                   else f"发现 {len(breaches)} 项极端指标:\n"
                        + "\n".join(f"  - {b}" for b in breaches),
    }


def run_all_checks(
    group_nav: pd.DataFrame | None = None,
    ic_series: pd.Series | None = None,
    metrics: dict | None = None,
    ascending: bool = False,
) -> dict:
    """一次跑完 4 个嗅探, 返回汇总结果。

    Args:
        group_nav: 分组净值 DataFrame (列 G1..GN); None 则跳过单调性/方向
        ic_series: IC 时序 Series; None 则跳过累计斜率
        metrics: 指标 dict (含 rank_ic_mean/rank_icir/ls_*/long_annual/...); None 则跳过极端检查
        ascending: 因子排序方向

    Returns:
        {"results": [...], "has_suspect": bool, "suspect_breaches": [...]}
    """
    results = []
    if group_nav is not None and not group_nav.empty:
        results.append(check_group_monotonicity(group_nav))
        results.append(check_group_direction(group_nav, ascending=ascending))
    if ic_series is not None and len(ic_series) > 0:
        slope_check = check_ic_cumulative_slope(ic_series)
        results.append(slope_check)
        # 补 ic_cumulative_slope 到 metrics 供极端检查
        if metrics is not None and slope_check.get("value") is not None:
            metrics = dict(metrics, ic_cumulative_slope=slope_check["value"])
    if metrics:
        results.append(check_extreme_metrics(metrics))

    has_suspect = any(r.get("severity") == "SUSPECT" for r in results)
    suspect_breaches = []
    for r in results:
        if r.get("severity") == "SUSPECT":
            suspect_breaches.extend(r.get("breaches", []))

    return {"results": results, "has_suspect": has_suspect, "suspect_breaches": suspect_breaches}


def render_markdown_section(report: dict) -> str:
    """把 run_all_checks 的结果渲染为 BACKTEST_REPORT.md 的"业务嗅探"节。"""
    lines = ["## 业务嗅探 (post_backtest 自动)", ""]
    if report["has_suspect"]:
        lines.append(f"⚠️ **SUSPECT 触发** — {len(report['suspect_breaches'])} 项极端指标超阈值, 阻止 standard 入库.")
        lines.append("")
    for r in report["results"]:
        status = "✅ PASS" if r["passed"] else ("⚠️ SUSPECT" if r.get("severity") == "SUSPECT" else "❌ WARN")
        lines.append(f"- **{r['check']}** [{status}]: {r['message']}")
    lines.append("")
    if report["has_suspect"]:
        lines.append("> **gate**: BACKTEST_REPORT 含 SUSPECT 时 `factor-standard` skill 拒绝入库; 必须先排查上游 (quant_core.scorer / quant_core.strategy 实现) 是否引入偏差.")
        lines.append("")
    return "\n".join(lines)
