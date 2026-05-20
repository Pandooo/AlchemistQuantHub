#!/usr/bin/env python3
"""spec_diff.py — §3.1 终态指标锚点对账 (strategy 版).

★ 边界 (sync /auto-strategy:align SKILL §3.1.1):
  优先读 backtest 产物 (rounds/r{N}/strategies/{STRATEGY_CODE}/{summary.json, statistic_all.csv}),
  **不 re-run RQAlphaPlusRunner** (策略 NAV 由 backtest 一次性算清).
  fallback: 产物不存在时 re-run (调 exploration/run.py 的 main).

对比维度:
  - SPEC §4 预期区间 (sharpe / max_drawdown / turnover / cum_return / annualized_return / calmar)
  - SPEC §4.3 中间锚点 markdown 表 (能映射到标准 metric 的自动对账, 其他 unmatched)

输出:
  - stdout: per-anchor 对账表 + 聚合统计
  - rounds/r{N}/ALIGN_DIFF_{STRATEGY_CODE}.md  ← markdown 对账段 (可直接拼入 ALIGN_REPORT.md)
  - rounds/r{N}/spec_diff_report.json          ← 结构化 JSON

判定枚举: ✅ within / ⬆️ above / ⬇️ below / ❌ flag (方向相反/严重偏差) / ⚠️ unmatched

用法:
    .venv/bin/python3 agent/skills/strategy/align/scripts/spec_diff.py \\
        strategy/research/{user}/{cat}/{name} \\
        --round r1 \\
        [--re-run]                # 强制 re-run RQAlphaPlusRunner

退出码: 0=全部 within / 1=路径错 / 2=load 产物失败 / 3=核心指标 below 下界 / 4=任一 flag
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


# SPEC §4 预期表关键词 → metric 名映射
EXPECT_PATTERNS = [
    # (label_pattern, metric_key, value_extractor, is_percent)
    (r"预期\s*(?:Sharpe|夏普)", "sharpe",
     r"([+-]?\d+\.?\d*)\s*[~～\-到]+\s*([+-]?\d+\.?\d*)", False),
    (r"预期\s*(?:Calmar|卡玛)", "calmar",
     r"([+-]?\d+\.?\d*)\s*[~～\-到]+\s*([+-]?\d+\.?\d*)", False),
    (r"预期\s*(?:max\s*drawdown|最大回撤|maxdd)", "max_drawdown",
     r"([+-]?\d+\.?\d*)\s*%?\s*[~～\-到]+\s*([+-]?\d+\.?\d*)\s*%?", True),
    (r"预期\s*(?:turnover|换手率?)", "turnover",
     r"([+-]?\d+\.?\d*)\s*[~～\-到]+\s*([+-]?\d+\.?\d*)", False),
    (r"预期\s*(?:annualized|年化收益|年化回报)", "annualized_return",
     r"([+-]?\d+\.?\d*)\s*%?\s*[~～\-到]+\s*([+-]?\d+\.?\d*)\s*%?", True),
    (r"预期\s*(?:cum_return|累计收益)", "cum_return",
     r"([+-]?\d+\.?\d*)\s*%?\s*[~～\-到]+\s*([+-]?\d+\.?\d*)\s*%?", True),
]

# SPEC §4.3 锚点中文关键词 → 标准 metric key
ANCHOR_LABEL_MAP = {
    "sharpe": "sharpe", "Sharpe": "sharpe", "夏普": "sharpe", "夏普比率": "sharpe",
    "calmar": "calmar", "Calmar": "calmar", "卡玛": "calmar",
    "max_drawdown": "max_drawdown", "Max DD": "max_drawdown",
    "最大回撤": "max_drawdown", "maxdd": "max_drawdown",
    "turnover": "turnover", "换手率": "turnover", "换手": "turnover",
    "annualized_return": "annualized_return", "年化收益": "annualized_return",
    "年化回报": "annualized_return",
    "cum_return": "cum_return", "累计收益": "cum_return", "总收益": "cum_return",
}

# 百分比 metric (实际值 = 0.xx, 区间通常以 % 给, 转 0.xx 比较)
PERCENT_METRICS = {"max_drawdown", "annualized_return", "cum_return"}


def _to_decimal(val: float, is_percent: bool) -> float:
    """SPEC 区间值若以 % 形式给 (e.g. "15% ~ 25%"), 转 0.15 ~ 0.25."""
    if not is_percent:
        return val
    # 启发式: 大于 1.5 视作 % 形式 (典型 maxdd 15% / annualized 18%)
    return val / 100.0 if abs(val) > 1.5 else val


def extract_spec_expectations(spec_md: str) -> dict[str, tuple[float, float]]:
    """从 SPEC §4 预期表提取 metric 区间, 返回 {metric_key: (low, high)}."""
    expects: dict[str, tuple[float, float]] = {}
    sec_m = re.search(r"^#{1,3}\s*(§\s*)?4\s*[\.、]?\s*回测", spec_md, re.MULTILINE)
    if not sec_m:
        return expects
    rest = spec_md[sec_m.end():]
    next_m = re.search(r"^#{1,3}\s*(§\s*)?5", rest, re.MULTILINE)
    sec = rest[:next_m.start()] if next_m else rest

    for label_re, key, val_re, is_pct in EXPECT_PATTERNS:
        for line in sec.splitlines():
            if re.search(label_re, line, re.IGNORECASE):
                m = re.search(val_re, line, re.IGNORECASE)
                if m:
                    low = _to_decimal(float(m.group(1)), is_pct)
                    high = _to_decimal(float(m.group(2)), is_pct)
                    if low > high:
                        low, high = high, low
                    expects[key] = (low, high)
                    break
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
    """从 SPEC §4.3 中间锚点 markdown 表提取锚点 list.

    优先匹配标准汇总表 (固定列序 | 锚点ID | 指标 | 池 | 日期 | 值 | 单位 | 出处 |),
    按位置确定性提取. 未匹配时 fallback 到关键词启发式解析 (兼容旧 SPEC).
    """
    anchors: list[dict] = []
    lines = spec_md.splitlines()
    in_sec = False
    sec_start_re = re.compile(r"^#{2,4}\s*(§\s*)?4\.3", re.IGNORECASE)
    sec_end_re = re.compile(r"^#{2,4}\s*(§\s*)?(5|4\.\d|6)")
    pool_col_idx: int | None = None
    header_parsed = False
    use_standard = False
    for ln in lines:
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
        if re.match(r"^\s*\|[\s|:\-]+\|\s*$", ln):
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
            anchor_id = None
            pool = cells[pool_col_idx] if pool_col_idx is not None and pool_col_idx < len(cells) else None
            date_str = None
            label = cells[0]
            value_str = cells[1] if len(cells) > 1 else ""
            unit = cells[2] if len(cells) > 2 else ""
            source = cells[3] if len(cells) > 3 else ""
        matched = None
        for kw, m_key in ANCHOR_LABEL_MAP.items():
            if kw in label:
                matched = m_key
                break
        anchors.append({
            "label": label, "value_str": value_str, "unit": unit, "source": source,
            "matched_metric": matched, "pool": pool, "date": date_str, "anchor_id": anchor_id,
        })
    return anchors


def parse_anchor_value(value_str: str) -> tuple[float, float] | None:
    """从 '0.15 ~ 0.25' / '12%' 等字符串解析区间或单值. 返回 (low, high) 或 None."""
    s = value_str.replace(",", "").strip()
    # 区间
    m = re.search(r"([+-]?\d+\.?\d*)\s*[~～\-到]+\s*([+-]?\d+\.?\d*)\s*(%?)", s)
    if m:
        low, high = float(m.group(1)), float(m.group(2))
        is_pct = bool(m.group(3))
        return (_to_decimal(low, is_pct), _to_decimal(high, is_pct))
    # 单值 → 区间设为 ±10% 包络
    m = re.search(r"([+-]?\d+\.?\d*)\s*(%?)", s)
    if m:
        v = _to_decimal(float(m.group(1)), bool(m.group(2)))
        return (v * 0.9, v * 1.1) if v > 0 else (v * 1.1, v * 0.9)
    return None


# ---- 读 backtest 产物 -----------------------------------------------
def load_backtest_metrics(strategy_dir: Path) -> dict[str, float]:
    """合并 statistic_all.csv (NavFrame 派生) + summary.json (rqalpha 原生) → metric dict."""
    import pandas as pd
    out: dict[str, float] = {}

    stat_csv = strategy_dir / "statistic_all.csv"
    if stat_csv.exists():
        df = pd.read_csv(stat_csv)
        if len(df):
            row = df.iloc[0].to_dict()
            # NavFrame 派生 (preferred)
            for k_src, k_dst in [
                ("sharpe", "sharpe"),
                ("calmar", "calmar"),
                ("max_drawdown", "max_drawdown"),
                ("cum_return", "cum_return"),
                ("annualized_return", "annualized_return"),
            ]:
                if k_src in row and row[k_src] == row[k_src]:  # not NaN
                    out[k_dst] = float(row[k_src])
            # rqalpha summary 字段 (兜底)
            if "turnover" in row and row["turnover"] == row["turnover"]:
                out["turnover"] = float(row["turnover"])

    summary_json = strategy_dir / "summary.json"
    if summary_json.exists():
        try:
            data = json.loads(summary_json.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        # rqalpha 命名兜底 (statistic_all 没有的字段用)
        if "annualized_returns" in data and "annualized_return" not in out:
            v = data["annualized_returns"]
            if isinstance(v, (int, float)) and v == v:
                out["annualized_return"] = float(v)
        if "total_returns" in data and "cum_return" not in out:
            v = data["total_returns"]
            if isinstance(v, (int, float)) and v == v:
                out["cum_return"] = float(v)
        if "turnover" in data and "turnover" not in out:
            v = data["turnover"]
            if isinstance(v, (int, float)) and v == v:
                out["turnover"] = float(v)
    return out


# ---- 对账判定 -------------------------------------------------------
def verdict_one(actual: float, low: float, high: float) -> tuple[str, float]:
    """判定单项: ✅ within / ⬆️ above / ⬇️ below / ❌ flag (方向反). 返回 (verdict, deviation_pct)."""
    if actual != actual:
        return ("unmatched", float("nan"))
    mid = (low + high) / 2
    if low <= actual <= high:
        return ("within", 0.0)
    if actual > high:
        # 偏差 (实际 - 上界) / 上界
        dev = (actual - high) / abs(high) if high != 0 else float("inf")
        return ("above", dev * 100)
    # actual < low
    # 方向反: 区间正 + actual 负 (或反之), 跨 0
    if (low > 0 and actual < 0) or (low < 0 < actual and high < 0):
        return ("flag", abs(actual - low) / abs(low) * 100 if low != 0 else float("inf"))
    dev = (actual - low) / abs(low) if low != 0 else float("inf")
    return ("below", abs(dev) * 100)


VERDICT_EMOJI = {
    "within": "✅", "above": "⬆️", "below": "⬇️", "flag": "❌", "unmatched": "⚠️",
}


def fmt_val(v) -> str:
    if v is None: return "—"
    if isinstance(v, float):
        if v != v: return "NaN"
        return f"{v:.4f}"
    return str(v)


# ---- 主流程 ---------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description="strategy.align spec_diff — 锚点自动对账")
    parser.add_argument("strategy_dir", help="strategy/research/{user}/{cat}/{name}")
    parser.add_argument("--round", dest="round_name", required=True, help="r1 / r2 / ...")
    parser.add_argument("--re-run", action="store_true", help="强制 re-run RQAlphaPlusRunner")
    parser.add_argument("--anchor-pool", default=None,
                        help="仅对账指定池的锚点 (e.g. 全市场); 其他池标 pool_skip")
    args = parser.parse_args()

    sdir = Path(args.strategy_dir)
    if not sdir.is_absolute():
        sdir = ROOT / sdir
    if not sdir.exists():
        print(f"策略目录不存在: {sdir}", file=sys.stderr); return 1
    spec_path = sdir / "SPEC.md"
    if not spec_path.exists():
        print(f"SPEC.md 不存在: {spec_path}", file=sys.stderr); return 1
    round_dir = sdir / "rounds" / args.round_name
    strategies_dir = round_dir / "strategies"
    if not strategies_dir.exists():
        print(f"strategies/ 不存在 (先跑 backtest): {strategies_dir}", file=sys.stderr); return 1

    spec_md = spec_path.read_text(encoding="utf-8")
    expects = extract_spec_expectations(spec_md)
    anchors = extract_intermediate_anchors(spec_md)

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

    print(f"=== spec_diff — {sdir.name} / {args.round_name} ===")
    print(f"SPEC §4 预期区间: {len(expects)} 项")
    print(f"SPEC §4.3 中间锚点: {len(active_anchors)} 项活跃 (其中 {sum(1 for a in active_anchors if a['matched_metric'])} 项可自动对账), {len(pool_skipped)} 项池不匹配")
    print()

    # 遍历每个 strategy 子目录
    all_results: dict[str, dict] = {}
    for strat_subdir in sorted(strategies_dir.iterdir()):
        if not strat_subdir.is_dir() or strat_subdir.name.startswith("_"):
            continue
        strategy_code = strat_subdir.name
        actual = load_backtest_metrics(strat_subdir)
        if not actual:
            print(f"[{strategy_code}] ⚠️ 无 statistic_all.csv / summary.json, 跳过"); continue

        # §3.1.1 终态指标对账
        terminal_rows = []
        for metric, (low, high) in expects.items():
            act = actual.get(metric, float("nan"))
            verdict, dev = verdict_one(act, low, high)
            terminal_rows.append({
                "anchor": f"§4 预期 {metric}", "low": low, "high": high,
                "actual": act, "verdict": verdict, "dev_pct": dev,
            })

        # §3.1.2 中间锚点 (自动对账 + 未匹配)
        intermediate_rows = []
        for a in active_anchors:
            if a["matched_metric"]:
                key = a["matched_metric"]
                interval = parse_anchor_value(a["value_str"])
                if interval is None:
                    intermediate_rows.append({
                        "anchor": a["label"], "low": None, "high": None,
                        "actual": actual.get(key, float("nan")),
                        "verdict": "unmatched", "dev_pct": float("nan"),
                        "source": a["source"],
                    })
                    continue
                low, high = interval
                act = actual.get(key, float("nan"))
                verdict, dev = verdict_one(act, low, high)
                intermediate_rows.append({
                    "anchor": a["label"], "low": low, "high": high,
                    "actual": act, "verdict": verdict, "dev_pct": dev,
                    "source": a["source"],
                })
            else:
                intermediate_rows.append({
                    "anchor": a["label"], "low": None, "high": None,
                    "actual": None, "verdict": "unmatched", "dev_pct": float("nan"),
                    "source": a["source"],
                })

        # 聚合
        all_rows = terminal_rows + intermediate_rows
        agg = {
            "total": len(all_rows),
            "within": sum(1 for r in all_rows if r["verdict"] == "within"),
            "above": sum(1 for r in all_rows if r["verdict"] == "above"),
            "below": sum(1 for r in all_rows if r["verdict"] == "below"),
            "flag": sum(1 for r in all_rows if r["verdict"] == "flag"),
            "unmatched": sum(1 for r in all_rows if r["verdict"] == "unmatched"),
        }
        all_results[strategy_code] = {
            "terminal": terminal_rows,
            "intermediate": intermediate_rows,
            "agg": agg,
        }

        # 打印 + 落 ALIGN_DIFF_*.md
        print(f"--- {strategy_code} ---")
        for r in terminal_rows + intermediate_rows:
            emoji = VERDICT_EMOJI.get(r["verdict"], "?")
            low_str = fmt_val(r.get("low"))
            high_str = fmt_val(r.get("high"))
            act_str = fmt_val(r.get("actual"))
            dev_str = f"{r['dev_pct']:.1f}%" if r["dev_pct"] == r["dev_pct"] else "—"
            print(f"  {emoji} {r['anchor']:25s}  [{low_str}, {high_str}]  实际={act_str}  偏差={dev_str}")
        print(f"  聚合: within={agg['within']} / above={agg['above']} / below={agg['below']} / flag={agg['flag']} / unmatched={agg['unmatched']}")
        print()

        # 写 ALIGN_DIFF_{STRATEGY_CODE}.md
        lines = [
            f"# ALIGN DIFF — {strategy_code}",
            "",
            f"## §3.1.1 终态指标锚点 (SPEC §4 vs 实际)",
            "",
            "| 锚点 | 区间 | 实际 | 偏差 | 判定 |",
            "|---|---|---|---|---|",
        ]
        for r in terminal_rows:
            emoji = VERDICT_EMOJI.get(r["verdict"], "?")
            lines.append(
                f"| {r['anchor']} | [{fmt_val(r['low'])}, {fmt_val(r['high'])}] | "
                f"{fmt_val(r['actual'])} | "
                f"{(str(round(r['dev_pct'], 1)) + '%') if r['dev_pct'] == r['dev_pct'] else '—'} | "
                f"{emoji} {r['verdict']} |"
            )
        lines.extend(["", f"## §3.1.2 中间产物锚点 (SPEC §4.3 vs 实际)", "",
                      "| 锚点 | 原文值 | 实际 | 偏差 | 判定 | 来源 |",
                      "|---|---|---|---|---|---|"])
        for r in intermediate_rows:
            emoji = VERDICT_EMOJI.get(r["verdict"], "?")
            range_str = (f"[{fmt_val(r['low'])}, {fmt_val(r['high'])}]"
                         if r.get("low") is not None else "(未解析)")
            act_str = fmt_val(r.get("actual"))
            dev_str = (str(round(r['dev_pct'], 1)) + '%') if r['dev_pct'] == r['dev_pct'] else "—"
            lines.append(
                f"| {r['anchor']} | {range_str} | {act_str} | {dev_str} | {emoji} {r['verdict']} | {r.get('source', '—')} |"
            )
        lines.extend(["", f"## 聚合",
                      f"- total: {agg['total']}",
                      f"- ✅ within: {agg['within']}",
                      f"- ⬆️ above: {agg['above']}",
                      f"- ⬇️ below: {agg['below']}",
                      f"- ❌ flag: {agg['flag']}",
                      f"- ⚠️ unmatched: {agg['unmatched']}"])
        md_content = "\n".join(lines)
        if pool_skipped:
            md_content += (
                f"\n\n> ℹ️ {len(pool_skipped)} 个锚点属于其他样本池 ("
                + ", ".join(sorted({a.get('pool', '?') for a in pool_skipped}))
                + "), 未参与本次对账. 需分池 re-run (`--anchor-pool`) 以覆盖."
            )
        (round_dir / f"ALIGN_DIFF_{strategy_code}.md").write_text(md_content, encoding="utf-8")

    # 顶层 JSON
    (round_dir / "spec_diff_report.json").write_text(
        json.dumps(all_results, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    print(f"产物落: {round_dir}/ALIGN_DIFF_*.md + spec_diff_report.json")

    # 退出码: 任一 flag → 4; 任一 below → 3 (对 sharpe / annualized_return 等正向指标)
    any_flag = any(r["agg"]["flag"] > 0 for r in all_results.values())
    if any_flag: return 4
    any_below = any(r["agg"]["below"] > 0 for r in all_results.values())
    if any_below: return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
