"""
agent/skills/strategy/debug/scripts/sanity_check.py

L5: 经济合理性检查。
用法: python agent/skills/strategy/debug/scripts/sanity_check.py --signal signal.csv --equity equity.csv
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd


def check_turnover(signal_df: pd.DataFrame, strategy_type: str = "factor") -> dict:
    """检查换手率是否合理。"""
    changes = signal_df.diff().abs().sum(axis=1)
    avg_turnover = float(changes.mean())

    thresholds = {
        "factor": (0.01, 0.5),
        "trend": (0.001, 0.3),
        "mean_reversion": (0.05, 0.8),
    }
    lo, hi = thresholds.get(strategy_type, (0.01, 0.5))

    return {
        "check": "换手率",
        "value": avg_turnover,
        "range": f"[{lo}, {hi}]",
        "passed": lo <= avg_turnover <= hi,
        "message": f"平均换手率 {avg_turnover:.4f}" + (
            " (过低, 可能信号不更新)" if avg_turnover < lo
            else " (过高, 可能过度交易)" if avg_turnover > hi
            else ""
        ),
    }


def check_autocorrelation(signal_df: pd.DataFrame) -> dict:
    """检查信号自相关。"""
    autocorrs = []
    for col in signal_df.columns:
        s = signal_df[col].dropna()
        if len(s) > 10:
            autocorrs.append(float(s.autocorr(lag=1)))

    if not autocorrs:
        return {"check": "信号自相关", "passed": True, "message": "数据不足, 跳过"}

    mean_ac = float(np.nanmean(autocorrs))
    return {
        "check": "信号自相关",
        "value": mean_ac,
        "passed": 0.0 < mean_ac < 0.99,
        "message": f"平均1阶自相关 {mean_ac:.3f}" + (
            " (过低, 信号可能是噪声)" if mean_ac <= 0
            else " (接近1.0, 信号几乎不变)" if mean_ac >= 0.99
            else ""
        ),
    }


def check_equity_volatility(equity: pd.Series) -> dict:
    """检查净值波动率。"""
    rets = equity.pct_change().dropna()
    ann_vol = float(rets.std()) * np.sqrt(252)

    return {
        "check": "年化波动率",
        "value": ann_vol,
        "passed": 0.01 < ann_vol < 1.0,
        "message": f"年化波动率 {ann_vol:.2%}" + (
            " (过低, 可能仓位极小或数据问题)" if ann_vol <= 0.01
            else " (过高, 可能杠杆过大)" if ann_vol >= 1.0
            else ""
        ),
    }


def check_group_monotonicity(group_nav: pd.DataFrame) -> dict:
    """
    检查分组净值的单调性质量。

    超越简单的 Spearman 头尾排序, 检测两类异常:
    1. 中间组紊乱: 头尾正确但中间组无序 (前视偏差的典型特征)
    2. G1-G2 跳跃异常: 头组终值远超第二组, 与中间组差异不成比例

    Args:
        group_nav: 分组净值 DataFrame, 列名 G1..GN

    Returns:
        检查结果 dict
    """
    n_groups = len(group_nav.columns)
    if n_groups < 3:
        return {"check": "分组单调性", "passed": True, "message": "分组数<3, 跳过"}

    terminal_vals = [float(group_nav.iloc[-1, i]) for i in range(n_groups)]

    # 1. 逐对单调性: 相邻组之间的排序正确率
    pairwise_correct = 0
    for i in range(n_groups - 1):
        if terminal_vals[i] >= terminal_vals[i + 1]:
            pairwise_correct += 1
    pairwise_ratio = pairwise_correct / (n_groups - 1)

    # 2. 中间组紊乱检测 (去掉头尾两组)
    if n_groups >= 5:
        middle = terminal_vals[1:-1]
        middle_pairs_correct = 0
        for i in range(len(middle) - 1):
            if middle[i] >= middle[i + 1]:
                middle_pairs_correct += 1
        middle_ratio = middle_pairs_correct / (len(middle) - 1) if len(middle) > 1 else 1.0
    else:
        middle_ratio = pairwise_ratio

    # 3. G1-G2 跳跃异常检测
    # 计算相邻组间距的变异系数: 如果 G1-G2 的间距远大于其他组间距, 说明头组被人为放大
    gaps = [terminal_vals[i] - terminal_vals[i + 1] for i in range(n_groups - 1)]
    g1_g2_gap = gaps[0]
    other_gaps = gaps[1:] if len(gaps) > 1 else [0]
    mean_other_gap = float(np.mean(other_gaps)) if other_gaps else 0

    # G1-G2 跳跃倍数: 头组间距 / 其他组平均间距
    jump_ratio = g1_g2_gap / mean_other_gap if abs(mean_other_gap) > 1e-6 else 0

    # 判断
    issues = []
    passed = True

    if pairwise_ratio < 0.6:
        issues.append(f"整体单调性差 ({pairwise_ratio:.0%})")
        passed = False

    if middle_ratio < 0.4 and pairwise_ratio > 0.5:
        issues.append(f"中间组紊乱 (中间单调{middle_ratio:.0%} vs 整体{pairwise_ratio:.0%})")
        passed = False

    if abs(jump_ratio) > 3.0:
        issues.append(
            f"G1-G2跳跃异常 (间距={g1_g2_gap:.2f}, 其他组均距={mean_other_gap:.2f}, "
            f"倍数={jump_ratio:.1f}x)"
        )
        passed = False

    if passed:
        message = f"分组单调性良好 (逐对正确率{pairwise_ratio:.0%}, 中间组{middle_ratio:.0%})"
    else:
        message = "; ".join(issues)

    return {
        "check": "分组单调性",
        "value": {
            "pairwise_ratio": pairwise_ratio,
            "middle_ratio": middle_ratio,
            "jump_ratio": jump_ratio,
            "terminal_values": terminal_vals,
        },
        "passed": passed,
        "message": message,
    }


# ── 极端阈值强制回检 ───────────────────────────────────────────────────
# 背景: compute_layered_nav 前视偏差事件中, IC年化累计0.7 vs 正常0.3,
# 多空年化33% + Sharpe 2.83, 但直到人工交叉比对才发现。
# 这些指标"好到不正常"本身就是最强的前视偏差信号。

# A股因子策略经验阈值 (超过任一项 → SUSPECT, 强制 L4+L7 回检)
_EXTREME_THRESHOLDS = {
    "rank_ic_mean":   0.10,   # >10% 极少见, 典型好因子 3-8%
    "rank_icir":      2.5,    # >2.5 除高频外几乎不可能
    "ls_annual":      0.25,   # 多空年化 >25% 需警惕
    "ls_sharpe":      3.0,    # 多空 Sharpe >3.0
    "ls_calmar":      3.0,    # 多空 Calmar >3.0
    "long_annual":    0.30,   # 多头年化 >30%
    "ic_cumulative_slope": 0.50,  # 累计IC年化斜率 >0.50
}


def check_extreme_metrics(metrics: dict) -> dict:
    """
    极端指标回检: 结果"好到不正常"是前视偏差的最强信号。

    任一关键指标超过经验阈值 → SUSPECT, 强制触发 L4 (分层基准) + L7 (组合审计)。
    即使 L1-L3/L6 全部 PASS, 极端指标仍可能暴露共享库层面的偏差。

    Args:
        metrics: 回测指标 dict, key 取自 _EXTREME_THRESHOLDS

    Returns:
        检查结果, passed=False 时 severity="SUSPECT" (高于 WARN, 低于 FAIL)
    """
    breaches = []

    for key, threshold in _EXTREME_THRESHOLDS.items():
        val = metrics.get(key)
        if val is None:
            continue
        val = abs(float(val))
        if val > threshold:
            breaches.append(
                f"{key}={val:.4f} 超过阈值 {threshold} "
                f"(超出 {(val / threshold - 1) * 100:.0f}%)"
            )

    passed = len(breaches) == 0

    if not passed:
        message = (
            f"发现 {len(breaches)} 项极端指标, 强制回检!\n"
            + "\n".join(f"    - {b}" for b in breaches)
            + "\n    → 必须通过 L4 (分层基准对比) + L7 (组合构建审计) 排除前视偏差"
        )
    else:
        message = "所有指标在合理范围内"

    return {
        "check": "极端指标回检",
        "passed": passed,
        "severity": "SUSPECT" if not passed else "OK",
        "n_breaches": len(breaches),
        "breaches": breaches,
        "message": message,
    }


def check_ic_cumulative_slope(ic_series: pd.Series) -> dict:
    """
    检查累计IC的年化斜率。

    累计IC的增长速度如果异常快, 可能是前视偏差导致的虚高。
    正常因子的累计IC斜率通常 < 0.50/年。

    Args:
        ic_series: IC 时间序列 (月度)

    Returns:
        检查结果 dict, 包含 ic_cumulative_slope 值可供 check_extreme_metrics 使用
    """
    if ic_series is None or len(ic_series) < 12:
        return {"check": "累计IC斜率", "passed": True, "message": "数据不足, 跳过", "value": None}

    cumulative_ic = ic_series.cumsum()
    n_years = len(ic_series) / 12.0
    slope = float(cumulative_ic.iloc[-1]) / n_years if n_years > 0 else 0

    threshold = _EXTREME_THRESHOLDS["ic_cumulative_slope"]
    passed = abs(slope) <= threshold

    return {
        "check": "累计IC斜率",
        "value": slope,
        "passed": passed,
        "message": (
            f"累计IC年化斜率={slope:.3f}"
            + ("" if passed else f" — 超过阈值 {threshold}, 疑似前视偏差!")
        ),
    }


def check_group_direction(group_nav: pd.DataFrame, ascending: bool = False) -> dict:
    """
    检查分组方向是否正确 (G1是否确实是最优组)。

    当 ascending=False (默认, G1=因子最大组), G1终值应 > G_last。
    如果 G_last > G1, 说明分组方向倒转, 可能是前视偏差导致的伪信号。

    Args:
        group_nav: 分组净值 DataFrame
        ascending: 因子排序方向

    Returns:
        检查结果 dict
    """
    g1_terminal = float(group_nav.iloc[-1, 0])
    g_last_terminal = float(group_nav.iloc[-1, -1])

    if ascending:
        direction_correct = g1_terminal <= g_last_terminal
    else:
        direction_correct = g1_terminal >= g_last_terminal

    return {
        "check": "分组方向",
        "passed": direction_correct,
        "message": (
            f"G1终值={g1_terminal:.2f}, G{len(group_nav.columns)}终值={g_last_terminal:.2f}"
            + ("" if direction_correct else " — 方向倒转! 最优组反而最差, 检查因子方向或前视偏差")
        ),
    }


def main():
    parser = argparse.ArgumentParser(description="L5: 经济合理性检查")
    parser.add_argument("--signal", help="信号 CSV 路径")
    parser.add_argument("--equity", help="净值 CSV 路径")
    parser.add_argument("--groups", help="分组净值 CSV 路径 (因子策略)")
    parser.add_argument("--ic-series", help="IC 时间序列 CSV 路径 (因子策略)")
    parser.add_argument("--metrics-json", help="回测指标 JSON 路径 (极端阈值检查)")
    parser.add_argument("--type", default="factor", help="策略类型 (factor/trend/mean_reversion)")
    parser.add_argument("--ascending", action="store_true", help="因子排序方向: 升序(最小为G1)")
    args = parser.parse_args()

    results = []

    if args.signal:
        signal_df = pd.read_csv(args.signal, index_col=0, parse_dates=True)
        results.append(check_turnover(signal_df, args.type))
        results.append(check_autocorrelation(signal_df))

    if args.equity:
        equity = pd.read_csv(args.equity, index_col=0, parse_dates=True).squeeze()
        results.append(check_equity_volatility(equity))

    if args.groups:
        group_nav = pd.read_csv(args.groups, index_col=0, parse_dates=True)
        results.append(check_group_monotonicity(group_nav))
        results.append(check_group_direction(group_nav, ascending=args.ascending))

    # IC 累计斜率检查
    if args.ic_series:
        ic = pd.read_csv(args.ic_series, index_col=0, parse_dates=True).squeeze()
        results.append(check_ic_cumulative_slope(ic))

    # 极端指标强制回检
    if args.metrics_json:
        import json
        with open(args.metrics_json, "r") as f:
            metrics = json.load(f)
        # 补入 IC 斜率 (如果刚才算过)
        if args.ic_series:
            ic = pd.read_csv(args.ic_series, index_col=0, parse_dates=True).squeeze()
            n_years = len(ic) / 12.0
            if n_years > 0:
                metrics["ic_cumulative_slope"] = float(ic.cumsum().iloc[-1]) / n_years
        results.append(check_extreme_metrics(metrics))

    print("L5: 经济合理性检查")
    has_suspect = False
    for r in results:
        severity = r.get("severity", "")
        if severity == "SUSPECT":
            status = "SUSPECT"
            has_suspect = True
        elif r["passed"]:
            status = "PASS"
        else:
            status = "WARN"
        print(f"  [{status}] {r['check']}: {r['message']}")

    if has_suspect:
        print("\n  *** SUSPECT: 检测到极端指标, L4 + L7 回检为强制项, 不可跳过 ***")
        sys.exit(2)  # 退出码 2 = SUSPECT (区别于 0=PASS, 1=FAIL)


if __name__ == "__main__":
    main()
