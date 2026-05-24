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


# A股因子策略经验阈值
# 分两档: SOFT 软提示 (high-IC/sentiment/technical 因子常态超阈值, 可 audit_status=suspect_overridden)
#         HARD 硬异常 (绝大多数情况下是 bug, 必须修代码或证伪后才能 overridde)
# 经验: SOFT ≈ 3-4x 典型好因子上界; HARD ≈ 3x SOFT (即 ~10x 典型上界)
SOFT_THRESHOLDS = {
    "rank_ic_mean":   0.10,   # >10% 极少见, 典型好因子 3-8% (high-IC sentiment/technical 类常态)
    "rank_icir":      2.5,    # >2.5 除高频外几乎不可能 (high-IC 因子常 4-6)
    "ls_annual":      0.25,   # 多空年化 >25% 需警惕 (high-IC 反转因子常 30-40%)
    "ls_sharpe":      3.0,    # 多空 Sharpe >3.0
    "ls_calmar":      3.0,    # 多空 Calmar >3.0
    "long_annual":    0.30,   # 多头年化 >30%
    "ic_cumulative_slope": 0.50,  # 累计IC年化斜率 >0.50
}
HARD_THRESHOLDS = {
    "rank_ic_mean":   0.30,   # >30% 几乎一定 bug
    "rank_icir":      7.0,    # >7 即便 high-IC 复合也罕见
    "ls_annual":      0.80,   # 多空年化 80% 极少见
    "ls_sharpe":      6.0,    # Sharpe >6 几乎一定 bug
    "ls_calmar":      8.0,    # Calmar >8
    "long_annual":    0.60,   # 多头年化 >60%
    "ic_cumulative_slope": 2.0,  # 累计IC年化斜率 >2.0
}
# backward-compat alias (旧 import 路径)
EXTREME_THRESHOLDS = SOFT_THRESHOLDS


def check_group_monotonicity(group_nav: pd.DataFrame, ascending: bool = False) -> dict:
    """分组净值单调性: 检测中间组紊乱 + 相邻组跳跃异常。

    `group_nav` 的列顺序来自 `pd.qcut(..., labels=False)`: 第 0 列是低因子组,
    最后一列是高因子组。`ascending=False` 表示高因子组应更优。
    """
    n_groups = len(group_nav.columns)
    if n_groups < 3:
        return {"check": "分组单调性", "passed": True, "message": "分组数<3, 跳过"}

    terminal_vals = [float(group_nav.iloc[-1, i]) for i in range(n_groups)]
    if ascending:
        is_correct_pair = lambda i: terminal_vals[i] >= terminal_vals[i + 1]
    else:
        is_correct_pair = lambda i: terminal_vals[i] <= terminal_vals[i + 1]
    pairwise_correct = sum(1 for i in range(n_groups - 1) if is_correct_pair(i))
    pairwise_ratio = pairwise_correct / (n_groups - 1)

    if n_groups >= 5:
        middle = terminal_vals[1:-1]
        if ascending:
            mid_correct = sum(1 for i in range(len(middle) - 1) if middle[i] >= middle[i + 1])
        else:
            mid_correct = sum(1 for i in range(len(middle) - 1) if middle[i] <= middle[i + 1])
        middle_ratio = mid_correct / (len(middle) - 1) if len(middle) > 1 else 1.0
    else:
        middle_ratio = pairwise_ratio

    if ascending:
        gaps = [terminal_vals[i] - terminal_vals[i + 1] for i in range(n_groups - 1)]
    else:
        gaps = [terminal_vals[i + 1] - terminal_vals[i] for i in range(n_groups - 1)]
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
    """分组方向: 校验预期最优组是否跑赢另一端。"""
    g1 = float(group_nav.iloc[-1, 0])
    g_last = float(group_nav.iloc[-1, -1])
    correct = (g1 >= g_last) if ascending else (g1 <= g_last)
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
    """极端指标 SUSPECT: 分硬异常 (HARD, 实质 bug) 和软提示 (SOFT, high-IC 常态超出)。

    - 任一项超 HARD → severity=HARD, 必须修代码或证伪
    - 仅超 SOFT 未超 HARD → severity=SOFT, 可 audit_status=suspect_overridden 显式覆盖
    """
    hard_breaches = []
    soft_breaches = []
    for key, soft_thr in SOFT_THRESHOLDS.items():
        val = metrics.get(key)
        if val is None:
            continue
        val = abs(float(val))
        hard_thr = HARD_THRESHOLDS.get(key, soft_thr * 3)
        if val > hard_thr:
            hard_breaches.append(f"{key}={val:.4f} 超过硬阈值 {hard_thr} (超出 {(val/hard_thr - 1)*100:.0f}%)")
        elif val > soft_thr:
            soft_breaches.append(f"{key}={val:.4f} 超过软阈值 {soft_thr} (超出 {(val/soft_thr - 1)*100:.0f}%)")
    # 总 breaches 保 backward-compat
    breaches = hard_breaches + soft_breaches
    has_hard = bool(hard_breaches)
    has_soft = bool(soft_breaches)
    if has_hard:
        severity = "HARD"
        msg = f"发现 {len(hard_breaches)} 项硬异常 (实质 bug 信号):\n" + "\n".join(f"  - {b}" for b in hard_breaches)
        if soft_breaches:
            msg += f"\n另含 {len(soft_breaches)} 项软提示."
    elif has_soft:
        severity = "SOFT"
        msg = f"发现 {len(soft_breaches)} 项软提示 (high-IC 常态超阈值, 可覆盖):\n" + "\n".join(f"  - {b}" for b in soft_breaches)
    else:
        severity = "OK"
        msg = "所有指标在合理范围内"
    return {
        "check": "极端指标回检",
        "passed": not has_hard,  # SOFT 不算 failed
        "severity": severity,
        "n_breaches": len(breaches),
        "breaches": breaches,
        "hard_breaches": hard_breaches,
        "soft_breaches": soft_breaches,
        "message": msg,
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
        {
          "results": [...],
          "has_suspect": bool,              # has_hard OR has_soft (back-compat)
          "has_hard_suspect": bool,         # 实质 bug 信号 (单调反向/紊乱/极端硬阈值)
          "has_soft_suspect": bool,         # 软提示 (high-IC 因子常态)
          "suspect_breaches": [...],        # 全部 (back-compat)
          "hard_breaches": [...],
          "soft_breaches": [...],
        }
    """
    results = []
    if group_nav is not None and not group_nav.empty:
        # 单调性 / 方向 → 硬异常 (任一失败 = 实质 bug 信号)
        mono = check_group_monotonicity(group_nav, ascending=ascending)
        if not mono["passed"]:
            mono["severity"] = "HARD"
        results.append(mono)
        direction = check_group_direction(group_nav, ascending=ascending)
        if not direction["passed"]:
            direction["severity"] = "HARD"
        results.append(direction)
    if ic_series is not None and len(ic_series) > 0:
        slope_check = check_ic_cumulative_slope(ic_series)
        # 累计 IC 斜率 → 软提示 (high-IC 因子常态超阈值)
        if not slope_check["passed"]:
            slope_check["severity"] = "SOFT"
        results.append(slope_check)
        # 补 ic_cumulative_slope 到 metrics 供极端检查
        if metrics is not None and slope_check.get("value") is not None:
            metrics = dict(metrics, ic_cumulative_slope=slope_check["value"])
    if metrics:
        # check_extreme_metrics 内部已分 HARD/SOFT
        results.append(check_extreme_metrics(metrics))

    has_hard = any(r.get("severity") == "HARD" for r in results)
    has_soft = any(r.get("severity") == "SOFT" for r in results)
    hard_breaches = []
    soft_breaches = []
    for r in results:
        sev = r.get("severity")
        if sev == "HARD":
            hard_breaches.extend(r.get("hard_breaches") or r.get("breaches", []))
        elif sev == "SOFT":
            soft_breaches.extend(r.get("soft_breaches") or r.get("breaches", []) or ([r["message"]] if r.get("message") else []))

    suspect_breaches = hard_breaches + soft_breaches  # back-compat 统一列

    return {
        "results": results,
        "has_suspect": has_hard,  # SOFT 不再标 SUSPECT, 仅 HARD 阻止 standard 入库
        "has_hard_suspect": has_hard,
        "has_soft_suspect": has_soft,
        "suspect_breaches": suspect_breaches,
        "hard_breaches": hard_breaches,
        "soft_breaches": soft_breaches,
    }


def render_markdown_section(report: dict) -> str:
    """把 run_all_checks 的结果渲染为 BACKTEST_REPORT.md 的"业务嗅探"节。

    输出拆两栏:
    - ## 硬异常 (HARD) — 实质 bug 信号: 单调反向 / 分组紊乱 / 指标极端 (3x soft 阈值)
    - ## 软提示 (SOFT) — high-IC 因子常态超出: 可 audit_status=suspect_overridden 覆盖
    """
    has_hard = report.get("has_hard_suspect", False)
    has_soft = report.get("has_soft_suspect", False)
    lines = ["## 业务嗅探 (post_backtest 自动)", ""]

    # 顶层判定
    if has_hard:
        lines.append(f"❌ **硬异常触发** — {len(report.get('hard_breaches', []))} 项实质 bug 信号, **必须**修代码或证伪后才能 override.")
    elif has_soft:
        lines.append(f"ℹ️ **参考信息** — {len(report.get('soft_breaches', []))} 项 high-IC 因子常态超阈值, 不影响 standard 入库 gate.")
    else:
        lines.append("✅ 全部检查通过, 无异常.")
    lines.append("")

    # 硬异常栏
    hard_results = [r for r in report["results"] if r.get("severity") == "HARD"]
    if hard_results:
        lines.append("### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)")
        lines.append("")
        for r in hard_results:
            lines.append(f"- **{r['check']}**: {r['message']}")
        lines.append("")

    # 软提示栏
    soft_results = [r for r in report["results"] if r.get("severity") == "SOFT"]
    if soft_results:
        lines.append("### 参考信息 (SOFT — high-IC 因子常态, 不影响 gate)")
        lines.append("")
        for r in soft_results:
            lines.append(f"- **{r['check']}**: {r['message']}")
        lines.append("")

    # 通过的检查 (折叠展示)
    ok_results = [r for r in report["results"] if r["passed"] and not r.get("severity") in ("HARD", "SOFT")]
    if ok_results:
        lines.append("### 通过检查")
        lines.append("")
        for r in ok_results:
            lines.append(f"- ✅ **{r['check']}**: {r['message']}")
        lines.append("")

    # gate 说明
    if has_hard:
        lines.append("> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.")
    elif has_soft:
        lines.append("> **gate**: 仅含软提示 (参考信息), 不阻止 standard 入库.")
    lines.append("")
    return "\n".join(lines)
