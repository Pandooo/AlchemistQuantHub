#!/usr/bin/env python3
"""spec_diff.py — Layer 4.0a 终态指标锚点对账

★ 新边界 (sync /auto-factor-replicate:align SKILL §Layer 4.0a):
  优先读 backtest score+analysis 产物 (rounds/r{N}/factors/{FACTOR_CODE}/factor_quick_check.json),
  **不 re-run FactorRunner** (因子值由 backtest score 计算阶段一次性算清).
  fallback: 产物不存在时 re-run (兼容老流程).

对比维度:
  - SPEC.8 预期区间 (IC mean / ICIR / 多空年化 / Sharpe / max_dd / 多头超额)
  - SPEC.8.3 中间锚点 markdown 表 (能映射到标准 metric 的自动对账, 其他 unmatched)

输出:
  - stdout: per-anchor 对账表 + 聚合统计
  - factor_dir/rounds/r{N}/ALIGN_DIFF_{FACTOR_CODE}.md  ← markdown 对账段 (可直接拼入 ALIGN_REPORT.md)
  - factor_dir/rounds/r{N}/spec_diff_report.json        ← 结构化 JSON

判定枚举: ✅ within / ⬆️ above / ⬇️ below / ❌ flag (方向相反/严重偏差) / ⚠️ unmatched

用法:
    .venv/bin/python3 agent/skills/factor/align/scripts/spec_diff.py \\
        factor/research/{user}/{name} \\
        --round r1 \\
        [--re-run]                # 强制 re-run FactorRunner (即使标准产物已存在)

退出码: 0=全部 within / 1=路径错 / 2=load 产物/Factor 失败 / 3=核心指标 below 下界 / 4=任一 flag
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from tempfile import TemporaryDirectory
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[5]  # agent/skills/factor/<skill>/scripts/x.py → AQH root
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "agent/skills/factor/backtest/scripts"))

# ★ 全部用 quant_core.factor 顶层 API
from quant_core.factor import (
    BaseFactor,
    FactorRunner,
    load_factor_classes,
    run_score_backtest,
    validate_factor,
)
from run_params_from_spec import build_factor_run_params_from_spec  # noqa: E402


# SPEC.8 预期表关键词 → metric 名映射 + 单位
EXPECT_PATTERNS = [
    # (label_pattern, metric_key, value_extractor)
    (r"预期\s*IC(?![_\s]*IR)", "ic_mean_pct", r"([+-]?\d+\.?\d*)\s*%?\s*[~～-]\s*([+-]?\d+\.?\d*)\s*%"),
    (r"预期\s*IC[_\s]*IR", "ic_ir", r"([+-]?\d+\.?\d*)\s*[~～-]\s*([+-]?\d+\.?\d*)"),
    (r"多空\s*年化", "ls_ann_pct", r"([+-]?\d+\.?\d*)\s*%?\s*[~～-]\s*([+-]?\d+\.?\d*)\s*%"),
    (r"Sharpe|夏普", "ls_sharpe", r"([+-]?\d+\.?\d*)\s*[~～-]\s*([+-]?\d+\.?\d*)"),
    (r"最大回撤", "max_dd_pct", r"([+-]?\d+\.?\d*)\s*%?\s*[~～-]\s*([+-]?\d+\.?\d*)\s*%"),
    (r"多头\s*超额", "long_excess_pct", r"([+-]?\d+\.?\d*)\s*%?\s*[~～-]\s*([+-]?\d+\.?\d*)\s*%"),
]

# SPEC.8.3 锚点中文关键词 → 标准 metric key (用于自动对账)
ANCHOR_LABEL_MAP = {
    "IC 均值": "ic_mean_pct", "IC均值": "ic_mean_pct", "IC mean": "ic_mean_pct",
    "ICIR": "ic_ir", "IC_IR": "ic_ir", "IC IR": "ic_ir",
    "多空年化": "ls_ann_pct", "多空 年化": "ls_ann_pct",
    "年化多空收益": "ls_ann_pct",
    "多空 Sharpe": "ls_sharpe", "多空Sharpe": "ls_sharpe",
    "最大回撤": "max_dd_pct", "Max DD": "max_dd_pct",
    "多头超额": "long_excess_pct", "多头年化超额": "long_excess_pct",
}


def extract_spec_expectations(spec_md: str) -> dict[str, tuple[float, float]]:
    """从 SPEC.8 预期表提取 metric 区间, 返回 {metric_key: (low, high)}."""
    expects: dict[str, tuple[float, float]] = {}
    for label_re, key, val_re in EXPECT_PATTERNS:
        for line in spec_md.splitlines():
            if re.search(label_re, line):
                m = re.search(val_re, line)
                if m:
                    low, high = float(m.group(1)), float(m.group(2))
                    if low > high:
                        low, high = high, low
                    expects[key] = (low, high)
                    break
    for line in spec_md.splitlines():
        if "最大回撤" in line and "max_dd_pct" not in expects:
            m = re.search(r"<\s*([+-]?\d+\.?\d*)\s*%", line)
            if m:
                expects["max_dd_pct"] = (-float(m.group(1)), 0.0)
    return expects


_POOL_HEADER_KEYWORDS = {"池", "pool", "universe", "样本池", "股票池"}

# 标准汇总表表头 (align/templates/intermediate_anchors.md 定义)
_STD_HEADER = ("锚点id", "指标", "池", "日期", "值", "单位", "出处")


def _is_standard_header(cells: list[str]) -> bool:
    """检测表头是否匹配标准列序 (大小写不敏感, 容忍空格)."""
    if len(cells) < len(_STD_HEADER):
        return False
    normalized = [c.strip().lower().replace(" ", "") for c in cells[:len(_STD_HEADER)]]
    return tuple(normalized) == _STD_HEADER


def extract_intermediate_anchors(spec_md: str) -> list[dict]:
    """从 SPEC.8.3 中间锚点 markdown 表提取锚点 list.

    优先匹配标准汇总表 (固定列序 | 锚点ID | 指标 | 池 | 日期 | 值 | 单位 | 出处 |),
    按位置确定性提取. 未匹配时 fallback 到关键词启发式解析 (兼容旧 SPEC).

    Returns: [{"label": ..., "value_str": ..., "unit": ..., "source": ...,
               "matched_metric": ...|None, "pool": ...|None, "date": ...|None, "anchor_id": ...|None}]
    """
    anchors: list[dict] = []
    lines = spec_md.splitlines()
    in_sec = False
    sec_start_re = re.compile(r"^#{2,4}\s*8\.3\s*(中间.*锚点|锚点)", re.IGNORECASE)
    sec_end_re = re.compile(r"^#{2,4}\s*[89]\.\d+\s")
    pool_col_idx: int | None = None
    header_parsed = False
    use_standard = False
    for i, ln in enumerate(lines):
        if sec_start_re.search(ln):
            in_sec = True
            continue
        if in_sec and sec_end_re.search(ln):
            break
        if not in_sec:
            continue
        if not ln.strip().startswith("|"):
            header_parsed = False
            use_standard = False
            pool_col_idx = None
            continue
        if re.match(r"^\s*\|[\s|:-]+\|\s*$", ln):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) < 2:
            continue
        # 表头行检测
        if not header_parsed:
            if _is_standard_header(cells):
                use_standard = True
                header_parsed = True
                continue
            if cells[0].lower() in ("锚点", "anchor", "metric", "指标", "锚点id"):
                for idx, cell in enumerate(cells):
                    if cell.lower() in _POOL_HEADER_KEYWORDS:
                        pool_col_idx = idx
                        break
                header_parsed = True
                continue
        # 数据行
        if use_standard:
            # 标准列序: 锚点ID(0) | 指标(1) | 池(2) | 日期(3) | 值(4) | 单位(5) | 出处(6)
            anchor_id = cells[0] if len(cells) > 0 else ""
            label = cells[1] if len(cells) > 1 else ""
            pool = cells[2] if len(cells) > 2 else None
            date_str = cells[3] if len(cells) > 3 else None
            value_str = cells[4] if len(cells) > 4 else ""
            unit = cells[5] if len(cells) > 5 else ""
            source = cells[6] if len(cells) > 6 else ""
            if pool == "—" or pool == "-":
                pool = None
            if date_str == "—" or date_str == "-":
                date_str = None
        else:
            # fallback: 启发式解析
            anchor_id = None
            pool = cells[pool_col_idx] if pool_col_idx is not None and pool_col_idx < len(cells) else None
            date_str = None
            if len(cells) >= 5 and cells[0].startswith("A"):
                label = cells[2]
                value_str = cells[3]
                unit = cells[4]
                source = cells[1]
                anchor_id = cells[0]
            else:
                label = cells[0]
                value_str = cells[1] if len(cells) > 1 else ""
                unit = cells[2] if len(cells) > 2 else ""
                source = cells[3] if len(cells) > 3 else ""
        matched = None
        for kw, mk in ANCHOR_LABEL_MAP.items():
            if kw in label:
                matched = mk
                break
        anchors.append({
            "label": label, "value_str": value_str,
            "unit": unit, "source": source, "matched_metric": matched,
            "pool": pool, "date": date_str, "anchor_id": anchor_id,
        })
    return anchors


def parse_anchor_value(value_str: str) -> float | None:
    """从 '0.045' / '4.5%' / '[3.5%, 5%]' / '-0.080' 提取单值或区间中值."""
    s = value_str.strip().strip("[]()")
    # 区间 → 取中值
    m = re.match(r"^([+-]?\d+\.?\d*)\s*%?\s*[~～-]\s*([+-]?\d+\.?\d*)\s*%?$", s)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        return (lo + hi) / 2
    # 单值
    m = re.match(r"^([+-]?\d+\.?\d*)\s*%?$", s)
    if m:
        return float(m.group(1))
    return None


def load_standard_artifact_metrics(round_dir: Path, factor_code: str) -> dict[str, float] | None:
    """从 backtest 标准产物 factor_quick_check.json 抽 metrics (优先于 re-run).

    Returns: {metric_key: actual_value} 或 None (标准产物未产出).
    """
    qc_path = round_dir / "factors" / factor_code / "factor_quick_check.json"
    if not qc_path.exists():
        return None
    qc = json.loads(qc_path.read_text(encoding="utf-8"))
    metrics: dict[str, float] = {}
    summary = qc.get("summary", {}) or {}
    perf = qc.get("performance", {}) or {}

    def _first_metric(value, keys=("21d", "20d", "1d")) -> float:
        if isinstance(value, dict):
            for key in keys:
                if key in value:
                    return float(value[key])
            if value:
                return float(next(iter(value.values())))
            return float("nan")
        return float(value)

    if "avg_window_ic" in summary:
        metrics["ic_mean_pct"] = _first_metric(summary["avg_window_ic"]) * 100
    if "annualized_icir" in summary:
        metrics["ic_ir"] = _first_metric(summary["annualized_icir"])
    elif "icir_window" in summary:
        metrics["ic_ir"] = _first_metric(summary["icir_window"])
    if "long_short_annualized_return" in summary:
        metrics["ls_ann_pct"] = float(summary["long_short_annualized_return"]) * 100
    if "long_short_sharpe" in summary:
        metrics["ls_sharpe"] = float(summary["long_short_sharpe"])
    if "long_short_max_drawdown" in summary:
        metrics["max_dd_pct"] = float(summary["long_short_max_drawdown"]) * 100
    if "long_annualized_excess" in summary and summary["long_annualized_excess"] is not None:
        metrics["long_excess_pct"] = float(summary["long_annualized_excess"]) * 100
    if not np.isfinite(metrics.get("long_excess_pct", np.nan)):
        gr_path = round_dir / "factors" / factor_code / "groups_21d_group_returns.parquet"
        if gr_path.exists():
            gr = pd.read_parquet(gr_path)
            if 9 in gr.columns:
                top = gr[9].dropna()
            else:
                top = gr.iloc[:, -1].dropna()
            avg = gr.mean(axis=1).dropna()
            excess = (top - avg).dropna()
            if len(excess):
                metrics["long_excess_pct"] = (
                    (1 + excess).prod() ** ((252 / 21) / len(excess)) - 1
                ) * 100

    # 从 performance.group_5 抽 top/bot 推 多空 年化 / Sharpe / max_dd
    g5 = perf.get("group_5") or []
    if g5 and len(g5) >= 2:
        top = g5[0]  # 假设 col 0 = factor 最大 (descending)
        bot = g5[-1]
        # 多空年化 ≈ top.ann_return - bot.ann_return (粗略, 单位 %)
        ann_top = float(top.get("ann_return", 0))
        ann_bot = float(bot.get("ann_return", 0))
        metrics["ls_ann_pct"] = (ann_top - ann_bot) * 100
        # 多空 Sharpe 用 top - bot 简化 (精确值应从 long_short_nav 时序重算; 此处粗)
        sh_top = float(top.get("sharpe", 0))
        sh_bot = float(bot.get("sharpe", 0))
        metrics["ls_sharpe"] = sh_top - sh_bot
        # max_dd: 取 top 组的回撤
        metrics["max_dd_pct"] = float(top.get("max_dd", 0)) * 100
        # 多头年化超额: top.ann_return - mean(g5).ann_return
        bench_ann = sum(float(g.get("ann_return", 0)) for g in g5) / len(g5)
        metrics["long_excess_pct"] = (ann_top - bench_ann) * 100

    return metrics


def compute_metrics_from_result(result, n_groups: int = 10) -> dict[str, float]:
    """从 FactorResult 抽核心 metrics → 与 SPEC 单位对齐 (% / 比值)."""
    metrics: dict[str, float] = {}
    # IC mean / IR (取最长评价周期, 通常 20d)
    if result.ic:
        periods = sorted(result.ic.keys())
        h = periods[-1]
        ic_series = pd.Series(result.ic[h].get("ic_series", []))
        if not ic_series.empty and not ic_series.isna().all():
            metrics["ic_mean_pct"] = float(ic_series.mean() * 100)
        metrics["ic_ir"] = float(result.ir.get(h, np.nan))

    # 分组 spread → 多空年化 / Sharpe
    if result.groups:
        periods = sorted(result.groups.keys())
        h = periods[-1]
        navs = result.groups[h].get("group_navs")
        if navs is not None:
            navs_df = pd.DataFrame(navs) if not isinstance(navs, pd.DataFrame) else navs
            if not navs_df.empty:
                # 假设 col 0 是组0 (因子最大), col -1 是组9 (因子最小)
                top_nav = navs_df.iloc[:, 0]
                bot_nav = navs_df.iloc[:, -1]
                # 多空净值 (相对)
                ls_nav = top_nav / bot_nav
                # 收益序列
                if len(ls_nav) > 1:
                    ls_ret = ls_nav.pct_change().dropna()
                    n_days = len(ls_ret)
                    cum = ls_nav.iloc[-1] / ls_nav.iloc[0] - 1
                    ann = (1 + cum) ** (252 / max(n_days, 1)) - 1
                    metrics["ls_ann_pct"] = float(ann * 100)
                    if ls_ret.std() > 0:
                        metrics["ls_sharpe"] = float(ls_ret.mean() / ls_ret.std() * np.sqrt(252))
                    # max_dd
                    dd = ls_nav / ls_nav.cummax() - 1
                    metrics["max_dd_pct"] = float(dd.min() * 100)

                # 多头超额 (top - benchmark; 简化为 top - 等权全组)
                bench_nav = navs_df.mean(axis=1)
                if len(top_nav) > 1 and len(bench_nav) > 1:
                    top_ret = top_nav.pct_change().dropna()
                    bench_ret = bench_nav.pct_change().dropna()
                    excess = (top_ret - bench_ret).dropna()
                    if len(excess) > 0:
                        ann_exc = (1 + excess).prod() ** (252 / len(excess)) - 1
                        metrics["long_excess_pct"] = float(ann_exc * 100)

    return metrics


def compute_metrics_from_score_backtest(output) -> dict[str, float]:
    """从标准 score backtest 输出抽核心 metrics → 与 SPEC 单位对齐."""
    metrics: dict[str, float] = {}
    if not output.summary.empty:
        row = output.summary.iloc[0]
        if "ic" in row:
            metrics["ic_mean_pct"] = float(row["ic"]) * 100
        if "icir" in row:
            metrics["ic_ir"] = float(row["icir"])
        if "relative_max_drawdown" in row and pd.notna(row["relative_max_drawdown"]):
            metrics["max_dd_pct"] = float(row["relative_max_drawdown"]) * 100
        if "long_relative_annualized_return" in row and pd.notna(row["long_relative_annualized_return"]):
            metrics["long_excess_pct"] = float(row["long_relative_annualized_return"]) * 100

    ls_ret = output.long_short_returns.get("long_short_return", pd.Series(dtype=float)).dropna()
    if len(ls_ret):
        ls_nav = (1.0 + ls_ret.fillna(0.0)).cumprod()
        if len(ls_nav) >= 2 and ls_nav.iloc[0] != 0:
            total = float(ls_nav.iloc[-1] / ls_nav.iloc[0] - 1.0)
            metrics["ls_ann_pct"] = float(((1.0 + total) ** (252.0 / max(len(ls_ret), 1)) - 1.0) * 100)
            dd = ls_nav / ls_nav.cummax() - 1.0
            metrics["max_dd_pct"] = float(dd.min() * 100)
        std = float(ls_ret.std(ddof=1))
        if std and np.isfinite(std):
            metrics["ls_sharpe"] = float(ls_ret.mean() / std * np.sqrt(252.0))
    return metrics


def judge_metric(actual: float, low: float, high: float) -> str:
    """判定 actual 在 [low, high] 范围内: within / below / above / flag (方向反/严重)."""
    if pd.isna(actual):
        return "N/A"
    # 方向相反 → flag (e.g. low=0.03, high=0.05, actual=-0.02)
    if (low > 0 and actual < 0) or (high < 0 and actual > 0):
        return "flag"
    if actual < low:
        # 严重偏差 (相对低界 < -50%) → flag
        if low != 0 and (actual - low) / abs(low) < -0.5:
            return "flag"
        return "below"
    if actual > high:
        if high != 0 and (actual - high) / abs(high) > 0.5:
            return "flag"
        return "above"
    return "within"


def deviation_pct(actual: float, low: float, high: float) -> float:
    """偏差幅度 (%) — 相对区间中值或就近边界."""
    if pd.isna(actual):
        return float("nan")
    mid = (low + high) / 2
    if abs(mid) < 1e-9:
        return float("nan")
    return (actual - mid) / abs(mid) * 100


def render_markdown_anchor_table(rows: list[dict], anchors: list[dict]) -> str:
    """渲染 markdown 对账表 (Layer 4.0a 终态 + 4.0b 中间未匹配占位).

    rows: per-anchor 标准对账 (来自 SPEC.8 区间 + SPEC.8.3 已匹配)
    anchors: 完整 SPEC.8.3 锚点 list (含 unmatched)
    """
    md = ["### Layer 4.0a — 终态指标锚点对账",
          "",
          "| 锚点 | 原文/SPEC 区间 | 实际 (标准产物) | 偏差 | 判定 |",
          "|---|---|---|---|---|"]
    flag_emoji = {"within": "✅", "above": "⬆️", "below": "⬇️", "flag": "❌", "N/A": "—"}
    for r in rows:
        verdict = r["verdict"]
        flag = flag_emoji.get(verdict, "?")
        dev = r.get("deviation_pct", float("nan"))
        dev_str = f"{dev:+.1f}%" if not pd.isna(dev) else "—"
        spec_str = f"[{r['spec_low']}, {r['spec_high']}]"
        act_str = f"{r['actual']:.3f}" if not pd.isna(r['actual']) else "N/A"
        md.append(f"| {r['metric']} | {spec_str} | {act_str} | {dev_str} | {flag} {verdict} |")

    # 4.0b 中间产物锚点 (unmatched, 需手工)
    unmatched = [a for a in anchors if a["matched_metric"] is None]
    if unmatched:
        md += ["", "### Layer 4.0b — 中间产物锚点对账 (★ 需 agent 手工填实际值)",
               "",
               "| 锚点 | 原文值 (来源) | 实际值 | 偏差 | 判定 |",
               "|---|---|---|---|---|"]
        for a in unmatched:
            md.append(f"| {a['label']} | {a['value_str']} ({a['source']}) | [TODO 手工] | — | ⚠️ unmatched |")
        md += ["", "> ⚠️ unmatched 锚点 = SPEC.8.3 列出但无标准 metric 对应. "
               "agent 需从 factor.py 内部中间产物或单跑 debug 脚本补全实际值, 再回填本表."]
    return "\n".join(md)


def main() -> None:
    parser = argparse.ArgumentParser(description="Layer 4.0a 终态指标锚点对账 (读标准产物 / fallback re-run)")
    parser.add_argument("factor_dir", help="因子目录 (含 SPEC.md + exploration/factor.py)")
    parser.add_argument("--round", default=None, help="round 名 (e.g. r1); 默认取最新 r{max}")
    parser.add_argument("--re-run", action="store_true",
                        help="强制 re-run FactorRunner (即使标准产物已存在)")
    parser.add_argument("--start", default=None, help="re-run 模式: 区间起 (默认 SPEC.8)")
    parser.add_argument("--end", default=None, help="re-run 模式: 区间止")
    parser.add_argument("--rebalance-period", type=int, default=None,
                        help="re-run 模式: 收益评价窗口; 默认从 SPEC.7 解析")
    parser.add_argument("--n-groups", type=int, default=0)
    parser.add_argument("--universe", default=None)
    parser.add_argument("--anchor-pool", default=None,
                        help="仅对账指定池的锚点 (e.g. 全市场); 其他池标 pool_skip")
    args = parser.parse_args()

    factor_dir = Path(args.factor_dir)
    if not factor_dir.is_absolute():
        factor_dir = ROOT / factor_dir
    spec_path = factor_dir / "SPEC.md"
    factor_py = factor_dir / "exploration" / "factor.py"

    if not spec_path.exists() or not factor_py.exists():
        print(f"❌ 缺文件: SPEC={spec_path.exists()} factor.py={factor_py.exists()}", file=sys.stderr)
        sys.exit(1)

    spec_md = spec_path.read_text(encoding="utf-8")
    run_params = build_factor_run_params_from_spec(
        spec_path,
        start=args.start,
        end=args.end,
        rebalance_period=args.rebalance_period,
        n_groups=args.n_groups if args.n_groups > 0 else None,
        universe=args.universe,
    )
    expects = extract_spec_expectations(spec_md)
    anchors = extract_intermediate_anchors(spec_md)
    print(f"=== SPEC.8 预期区间 ({len(expects)} 项) ===")
    for k, (lo, hi) in expects.items():
        print(f"  {k}: [{lo}, {hi}]")
    # ★ pool 过滤: --anchor-pool 指定时, 非目标池锚点标 pool_skip
    pool_filter = args.anchor_pool
    pool_skipped: list[dict] = []
    if pool_filter:
        active_anchors = []
        for a in anchors:
            if a.get("pool") and a["pool"] != pool_filter:
                pool_skipped.append(a)
            else:
                active_anchors.append(a)
    else:
        active_anchors = anchors

    print(f"\n=== SPEC.8.3 中间锚点 ({len(active_anchors)} 项活跃, {len(pool_skipped)} 项池不匹配) ===")
    for a in active_anchors:
        matched_str = f"→ {a['matched_metric']}" if a["matched_metric"] else "→ unmatched (手工)"
        pool_str = f" [{a['pool']}]" if a.get("pool") else ""
        print(f"  {a['label']:<30} {a['value_str']:<15} {matched_str}{pool_str}")
    for a in pool_skipped:
        print(f"  {a['label']:<30} {a['value_str']:<15} → pool_skip [{a.get('pool')}]")

    # 把 SPEC.8.3 已匹配锚点也注入 expects (作为单值, 区间 = (val*0.9, val*1.1) 容差)
    for a in active_anchors:
        if not a["matched_metric"]:
            continue
        val = parse_anchor_value(a["value_str"])
        if val is None:
            continue
        if a["matched_metric"] not in expects:
            tol = abs(val) * 0.15 if val != 0 else 0.05  # ±15% 容差
            expects[a["matched_metric"]] = (val - tol, val + tol)

    # 选 round
    rounds_dir = factor_dir / "rounds"
    if args.round:
        round_dir = rounds_dir / args.round
    else:
        existing = sorted([d for d in rounds_dir.iterdir() if d.is_dir() and d.name.startswith("r")],
                          key=lambda p: int(re.sub(r"\D", "", p.name) or 0))
        round_dir = existing[-1] if existing else rounds_dir / "r1"
    print(f"\n=== round: {round_dir.relative_to(ROOT) if round_dir.is_relative_to(ROOT) else round_dir} ===")

    # ★ 多因子模式: load_factor_classes 取所有 BaseFactor 子类
    try:
        factor_classes = load_factor_classes(factor_py)
    except Exception as e:
        print(f"❌ load Factor 失败: {e}", file=sys.stderr)
        sys.exit(2)

    source_code = factor_py.read_text(encoding="utf-8")
    all_errs: list[str] = []
    for cls in factor_classes:
        errs = validate_factor(source_code, cls)
        if errs:
            all_errs.extend([f"[{cls.__name__}] {e}" for e in errs])
    if all_errs:
        print(f"❌ validate_factor FAIL ({len(all_errs)} 项):", file=sys.stderr)
        for e in all_errs:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(2)

    print(f"\n=== 多因子 spec_diff ({len(factor_classes)} 类) ===")
    per_factor_diff: dict[str, dict] = {}
    n_below_total = 0
    n_flag_total = 0
    runner = None  # 延迟初始化 (re-run 时才需)

    for cls in factor_classes:
        print(f"\n--- {cls.factor_code} ({cls.__name__}) ---")

        # ★ 优先读 backtest 标准产物
        actual = None
        source = ""
        if not args.re_run:
            actual = load_standard_artifact_metrics(round_dir, cls.factor_code)
            if actual is not None:
                source = f"standard backtest artifacts (factors/{cls.factor_code}/factor_quick_check.json)"
                print(f"  ✅ 读标准产物: {source}")

        if actual is None:
            if not args.re_run:
                print(
                    f"  ❌ backtest 标准产物缺失: factors/{cls.factor_code}/factor_quick_check.json 不存在.\n"
                    f"     请先跑: /auto-factor-replicate:backtest --round {round_dir.name}\n"
                    f"     (显式 --re-run 可强制重算, 但不会写入 cache)",
                    file=sys.stderr,
                )
                sys.exit(2)
            print(f"  ⚠️  --re-run 显式指定 → re-run FactorRunner (不写 cache)")
            if runner is None:
                runner = FactorRunner()
            try:
                score_result = runner.run(
                    factor=cls,
                    start=str(run_params.score.start or ""),
                    end=str(run_params.score.end or ""),
                    universe=run_params.score.universe,
                    save_cache=False,
                    caller="spec_diff_rerun",
                )
            except Exception as e:
                print(f"  ❌ FactorRunner.run() 失败: {type(e).__name__}: {e}", file=sys.stderr)
                per_factor_diff[cls.factor_code] = {"error": f"{type(e).__name__}: {e}"}
                continue
            close = runner.load_close(
                ids=list(score_result.factor_values.columns),
                start=str(run_params.score.start or ""),
                end="",
            )
            target_universe = runner.load_target_universe_frame(
                score_result.universe_context,
                score_result.factor_values.index,
                columns=score_result.factor_values.columns,
            )
            with TemporaryDirectory(prefix="spec_diff_backtest_") as tmp_dir:
                output = run_score_backtest(
                    score_result.factor_values,
                    Path(tmp_dir),
                    run_params.backtest,
                    close=close,
                    target_universe=target_universe,
                    write_charts=False,
                )
                actual = compute_metrics_from_score_backtest(output)
            source = "re-run FactorRunner"

        rows = []
        n_below = 0
        n_flag = 0
        for key, (lo, hi) in expects.items():
            act = actual.get(key, np.nan)
            verdict = judge_metric(act, lo, hi)
            dev = deviation_pct(act, lo, hi)
            if verdict == "below":
                n_below += 1
            if verdict == "flag":
                n_flag += 1
            spec_str = f"[{lo}, {hi}]"
            act_str = f"{act:.3f}" if not pd.isna(act) else "N/A"
            dev_str = f"{dev:+.1f}%" if not pd.isna(dev) else "—"
            flag_em = {"within": "✅", "above": "⬆️", "below": "⬇️", "flag": "❌", "N/A": "—"}.get(verdict, "?")
            print(f"  {key:<18} {spec_str:<20} {act_str:<10} {dev_str:<8} {flag_em} {verdict}")
            rows.append({
                "metric": key, "spec_low": lo, "spec_high": hi,
                "actual": act, "verdict": verdict, "deviation_pct": dev,
            })
        n_below_total += n_below
        n_flag_total += n_flag

        # 写 markdown 对账段 (Layer 4.0a + 4.0b)
        md_section = render_markdown_anchor_table(rows, active_anchors)
        if pool_skipped:
            md_section += (
                f"\n\n> ℹ️ {len(pool_skipped)} 个锚点属于其他样本池 ("
                + ", ".join(sorted({a.get('pool', '?') for a in pool_skipped}))
                + "), 未参与本次对账. 需分池 re-run (`--anchor-pool`) 以覆盖."
            )
        md_path = round_dir / f"ALIGN_DIFF_{cls.factor_code}.md"
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(md_section, encoding="utf-8")
        print(f"  📋 markdown 对账段: {md_path.relative_to(ROOT) if md_path.is_relative_to(ROOT) else md_path}")

        per_factor_diff[cls.factor_code] = {
            "factor_class": cls.__name__,
            "frequency": cls.frequency,
            "source": source,
            "actual_metrics": actual,
            "comparison": rows,
            "intermediate_anchors": active_anchors,
            "pool_skipped_anchors": pool_skipped,
            "n_within": sum(1 for r in rows if r['verdict'] == 'within'),
            "n_below": n_below,
            "n_flag": n_flag,
            "n_unmatched_intermediate": sum(1 for a in active_anchors if a["matched_metric"] is None),
            "n_pool_skipped": len(pool_skipped),
        }

    # 汇总
    print(f"\n=== 多因子汇总 ({len(factor_classes)} 类) ===")
    for code, d in per_factor_diff.items():
        if "error" in d:
            print(f"  {code}: ❌ {d['error']}")
        else:
            pool_info = f", {d['n_pool_skipped']} pool_skip" if d.get('n_pool_skipped') else ""
            print(f"  {code}: {d['n_within']}/{len(d['comparison'])} within, "
                  f"{d['n_below']} below, {d['n_flag']} flag, "
                  f"{d['n_unmatched_intermediate']} unmatched (手工){pool_info}")

    out_path = round_dir / "spec_diff_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({
        "n_factor_classes": len(factor_classes),
        "round": round_dir.name,
        "spec_expectations": {k: list(v) for k, v in expects.items()},
        "intermediate_anchors": anchors,
        "per_factor": per_factor_diff,
        "summary": f"{n_below_total} below / {n_flag_total} flag 跨 {len(factor_classes)} 类",
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n📋 已落 {out_path}")

    # 退出码: flag > 0 → 4 (优先); below > 0 → 3; 全 within → 0
    if n_flag_total > 0:
        sys.exit(4)
    if n_below_total > 0:
        sys.exit(3)
    sys.exit(0)


if __name__ == "__main__":
    main()
