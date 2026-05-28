#!/usr/bin/env python3
"""post_spec_check.py — SPEC.md §4.1 强制回检

参考 AAQ/skills/product-strategy/scripts/spec_validator.py 范式; 比 validate_spec.py 更深入:
validate_spec 校验结构合规 (章节齐, 字段齐); 本脚本校验内容深度 (锚点引用页码, 跨章节一致性, 原文摘录).

★ 编号体系 (2026-05-24 严格化):
  SPEC.md 章节使用**纯整数顶级编号** (`## N` 或 `## N. <标题>`, N 从 1 起),
  **无任何前缀** (无 `§`, 无 `SPEC.` 前缀). 引用时在 SKILL.md / 其他文档中写 `SPEC.N`,
  但 SPEC.md 自身章节标题就是纯整数. 本脚本**只**认这种格式.

检查项 (9 类):
  1. SPEC.1 来源 关键章节摘录 (研报复现): 至少 3 条, 含页码
  2. SPEC.3 参数表 vs SPEC.4 因子定义: 参数名跨章节一致
  3. SPEC.7 Backtest 参数表: rebalance_period、复权/预处理/runtime 口径显式, legacy horizons 不作为主参数
  4. SPEC.8 预期表 6 项 (IC/IR/年化/Sharpe/maxDD/超额): 数值在合理范围
  5. SPEC.8 中间锚点: 每条带原文页码 (📖 p? 或 p?表?)
  6. SPEC.5 数据合约 vs SPEC.4 因子定义: 引用的字段在 SPEC.5 全部列出
  7. SPEC.9 前视清单: 至少 3 条, 覆盖典型场景 (公告日/未来收益/横截面)
  8. SPEC.1 暂停/废弃状态: 是/否 一致 (不同时为是)
  9. SPEC.5 字段语义 Task C 验证 (切片字段需 Task C 记录)

用法:
    .venv/bin/python3 agent/skills/factor/spec/scripts/post_spec_check.py \\
        factor/research/{user}/{name}/SPEC.md

退出码: 0=PASS / 1=路径错 / 2=FAIL / 3=PASS_WITH_WARN
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]  # agent/skills/factor/<skill>/scripts/x.py → AQH root
sys.path.insert(0, str(ROOT / "agent/skills/factor/backtest/scripts"))
from run_params_from_spec import parse_spec7_backtest_params  # noqa: E402
from quant_core.factor.backtest import FactorScoreBacktestParams  # noqa: E402


def section_pattern(section_num: int, title_re: str) -> str:
    """章节标题正则 — 只认 SPEC.md 实际格式: `## N` 或 `## N. <title>` (纯整数顶级)."""
    return rf"^#{{1,3}}\s*{section_num}\s*[\.、]?\s+{title_re}"


FACTOR_DEFINITION_TITLE_RE = r"(?:因子定义|信号定义)"
BACKTEST_PARAM_TITLE_RE = r"(?:Backtest\s*参数|Backtest参数|回测参数)"
BACKTEST_EXPECT_TITLE_RE = r"(?:Backtest\s*预期|Backtest预期|回测预期|回测区间与预期|回测)"


def _spec7_backtest_values(spec_md: str) -> dict[str, object]:
    parsed = parse_spec7_backtest_params(spec_md).get("backtest", {})
    return {name: item.get("value") for name, item in parsed.items()}


def _spec7_has_explicit_backtest_value(spec_md: str, name: str) -> bool:
    parsed = parse_spec7_backtest_params(spec_md).get("backtest", {})
    if name not in parsed:
        return False
    raw = str(parsed[name].get("raw_value", parsed[name].get("value", ""))).strip().strip("`").lower()
    if " / " in raw or "..." in raw or "yyyy" in raw:
        return False
    return raw not in {"", "-", "—", "null", "nan", "未设置", "n/a"}


def _spec7_has_explicit_value(spec_md: str, group: str, name: str) -> bool:
    parsed = parse_spec7_backtest_params(spec_md).get(group, {})
    if name not in parsed:
        return False
    raw = str(parsed[name].get("raw_value", parsed[name].get("value", ""))).strip().strip("`").lower()
    if " / " in raw or "..." in raw or "yyyy" in raw:
        return False
    return raw not in {"", "-", "—", "null", "nan", "未设置", "n/a"}


def extract_section(spec_md: str, section_num: int, title_re: str) -> str | None:
    """提取章节文本 [start, end) — 到下一个同级 / 上级 markdown 标题之前."""
    pattern = re.compile(section_pattern(section_num, title_re), re.MULTILINE)
    m_start = pattern.search(spec_md)
    if not m_start:
        return None
    rest = spec_md[m_start.end():]
    m_end = re.search(r"^#{1,2}\s+", rest, re.MULTILINE)
    return spec_md[m_start.start():m_start.end() + m_end.start()] if m_end else spec_md[m_start.start():]


def check_source_excerpts(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.1 关键章节摘录 ≥ 3 条 + 含页码 (研报复现)."""
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, 1, "来源")
    if not sec:
        return [("WARN", "SPEC.1 来源章节未提取")]

    # 关键章节摘录格式: "- 第X页 (§N): {摘录}" 或 "- p{N} (§...): {摘录}"
    excerpts = re.findall(r"-\s*(?:第)?p?(\d+)\s*[页]?\s*[（\(](?:§|表|图)", sec, re.MULTILINE)
    if len(excerpts) < 3:
        issues.append(("WARN", f"SPEC.1 关键章节摘录仅 {len(excerpts)} 条 (研报复现建议 ≥3)"))
    return issues


def check_param_cross_consistency(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.3 参数表 vs SPEC.4 因子定义 — 参数名跨章节一致."""
    issues: list[tuple[str, str]] = []
    sec_3 = extract_section(spec_md, 3, "参数")      # 参数词汇表
    sec_4 = extract_section(spec_md, 4, FACTOR_DEFINITION_TITLE_RE)
    if not sec_3 or not sec_4:
        return issues

    params_3 = set(re.findall(r"\|\s*`([a-zA-Z_][a-zA-Z0-9_]*)`\s*\|", sec_3))
    params_4 = set(re.findall(r"`([a-zA-Z_][a-zA-Z0-9_]+)`", sec_4))

    undefined = params_4 - params_3 - {"data", "self", "pd", "np"}
    # 过滤只可能是字段名 (close, bp_mrq 等) 的, 留疑似参数
    likely_params = {p for p in undefined if "_" in p and len(p) > 5
                     and not p.startswith("con_") and not p.startswith("eps_")}

    if likely_params and len(params_3) >= 3:
        issues.append((
            "WARN",
            f"SPEC.4 因子定义疑似引用 SPEC.3 未定义参数: {sorted(likely_params)[:5]}",
        ))
    return issues


def check_backtest_param_table(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.7 Backtest 参数表必须结构化声明核心参数."""
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, 7, BACKTEST_PARAM_TITLE_RE)
    if not sec:
        return [("FAIL", "SPEC.7 Backtest参数表未提取")]
    if not re.search(r"^\|.+\|$", sec, re.MULTILINE):
        issues.append(("FAIL", "SPEC.7 Backtest参数表必须用 markdown 表格声明"))
    if not re.search(r"`?rebalance_period`?", sec):
        issues.append(("FAIL", "SPEC.7 缺 `rebalance_period`; backtest.py 不再接受 horizons 作为主参数"))
    for group, name in (("score", "adj_factor_field"), ("backtest", "adj_factor_field")):
        if not _spec7_has_explicit_value(spec_md, group, name):
            issues.append((
                "FAIL",
                f"SPEC.7 缺 `{group}.{name}` 显式当前值; 按原文写 matrix 名或 None, 禁止静默默认复权",
            ))
    for name in ("winsorize_sigma", "standardize"):
        if not _spec7_has_explicit_backtest_value(spec_md, name):
            issues.append((
                "FAIL",
                f"SPEC.7 缺 `{name}` 显式当前值; 若 factor post_process 已处理, backtest 端写 None/none 作为显式 no-op",
            ))
    runtime = parse_spec7_backtest_params(spec_md).get("runtime", {})
    mode = str(runtime.get("training_mode", {}).get("value") or "").lower()
    if mode:
        if mode not in {"none", "inference_only", "train_and_infer", "train_only"}:
            issues.append(("FAIL", f"SPEC.7 runtime.training_mode 非法: {mode}"))
        if mode == "inference_only" and not _spec7_has_explicit_value(spec_md, "runtime", "artifact_inputs"):
            issues.append(("FAIL", "SPEC.7 runtime.training_mode=inference_only 时必须声明 artifact_inputs"))
    if re.search(r"`?horizons`?", sec, re.IGNORECASE) and not re.search(r"legacy|兼容|换算|替代|来源", sec, re.IGNORECASE):
        issues.append(("WARN", "SPEC.7 出现 `horizons` 但未说明 legacy/换算关系; 应改为 rebalance_period"))
    recommended = ["n_groups", "entry_lag", "direction"]
    missing_recommended = [p for p in recommended if not re.search(rf"`?{p}`?", sec)]
    if missing_recommended:
        issues.append(("WARN", f"SPEC.7 建议显式声明常用口径参数: {missing_recommended}"))
    params = _spec7_backtest_values(spec_md)
    bt_param_names = set(FactorScoreBacktestParams.__dataclass_fields__)
    bt_params = {k: v for k, v in params.items() if k in bt_param_names}
    if "rebalance_period" in bt_params:
        try:
            FactorScoreBacktestParams(**bt_params).validate()
        except Exception as exc:  # noqa: BLE001
            issues.append(("FAIL", f"SPEC.7 FactorScoreBacktestParams 校验失败: {exc}"))
    return issues


def check_expected_metrics(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.8 预期表 IC/IR/年化等 — 数值在合理范围."""
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, 8, BACKTEST_EXPECT_TITLE_RE)
    if not sec:
        return issues

    # IC 区间应在 [0%, 20%]
    for m in re.finditer(r"预期\s*IC[^\n]*?(\d+\.?\d*)\s*%?\s*[~～-]\s*(\d+\.?\d*)\s*%", sec):
        low, high = float(m.group(1)), float(m.group(2))
        if low > 0.3 and low < 10:
            continue
        if high > 20:
            issues.append(("WARN", f"IC 区间 [{low}, {high}]% 上界 >20% 偏高 (典型 3-8%)"))

    # 多空年化 [0%, 50%]
    for m in re.finditer(r"多空\s*年化[^\n]*?(\d+\.?\d*)\s*%?\s*[~～-]\s*(\d+\.?\d*)\s*%", sec):
        low, high = float(m.group(1)), float(m.group(2))
        if high > 50:
            issues.append(("WARN", f"多空年化 [{low}, {high}]% 上界 >50% 偏高 (典型 10-25%)"))

    # Sharpe [0, 5]
    for m in re.finditer(r"Sharpe[^\n]*?(\d+\.?\d*)\s*[~～-]\s*(\d+\.?\d*)", sec):
        low, high = float(m.group(1)), float(m.group(2))
        if low > 5 or high > 5:
            issues.append(("WARN", f"Sharpe 区间 [{low}, {high}] 上界 >5 异常高"))
    return issues


def check_anchors_have_page_ref(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.8 中间锚点每条带原文页码 (📖 p? 或 p?表?)."""
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, 8, BACKTEST_EXPECT_TITLE_RE)
    if sec is None:
        return issues
    # 锚点行 (| A1 | ... )
    anchor_rows = re.findall(r"^\|\s*\*?\*?A\d+\*?\*?\s*\|([^\n]+)", sec, re.MULTILINE)
    missing_page = [r for r in anchor_rows if not re.search(r"p\s*\d+|📖|表\s*\d+", r)]
    if missing_page:
        issues.append((
            "WARN",
            f"SPEC.8 中间锚点 {len(missing_page)} 条缺原文页码/表号引用",
        ))
    return issues


def check_data_contract_vs_signal(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.5 数据合约引用的 matrix 应被 SPEC.4 因子定义实际使用."""
    issues: list[tuple[str, str]] = []
    sec_5 = extract_section(spec_md, 5, "数据合约")
    sec_4 = extract_section(spec_md, 4, FACTOR_DEFINITION_TITLE_RE)
    if not sec_5 or not sec_4:
        return issues

    matrix_re = re.compile(r"`(gild|gogoal|ricequant|wind|ifind|mysteel)_[a-z0-9_]+`")
    matrix_5 = set(m.group(0).strip("`") for m in matrix_re.finditer(sec_5))
    matrix_4 = set(m.group(0).strip("`") for m in matrix_re.finditer(sec_4))
    declared_unused = matrix_5 - matrix_4
    if declared_unused:
        issues.append((
            "WARN",
            f"SPEC.5 声明的 {len(declared_unused)} 个 matrix 在 SPEC.4 因子定义未引用 (可能冗余): "
            f"{sorted(declared_unused)[:3]}",
        ))
    return issues


def check_forward_bias_coverage(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.9 前视清单覆盖典型场景 (公告日 / 未来收益 / 横截面)."""
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, 9, "前视")
    if not sec:
        return issues

    items_count = len(re.findall(r"^\s*-\s*\[", sec, re.MULTILINE))
    if items_count < 3:
        issues.append(("FAIL", f"SPEC.9 前视清单仅 {items_count} 条 (典型场景应 ≥3)"))

    expected_topics = {
        "公告日|announce|f_ann_date": "公告日 PIT",
        "未来|future|next|t\\+1|T\\+1": "未来收益对齐",
        "截面|cross.section|横截面": "横截面时序",
    }
    missing_topics = []
    for pat, topic in expected_topics.items():
        if not re.search(pat, sec, re.IGNORECASE):
            missing_topics.append(topic)
    if missing_topics:
        issues.append(("WARN", f"SPEC.9 前视清单未覆盖典型场景: {missing_topics}"))
    return issues


def check_paused_abandoned_consistency(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.1 暂停/废弃状态: 不同时为是 (abandoned 优先)."""
    issues: list[tuple[str, str]] = []
    paused = re.search(r"\*\*暂停推进\*\*[:：]\s*`?(是|否|yes|no)`?", spec_md, re.IGNORECASE)
    abandoned = re.search(r"\*\*是否废弃\*\*[:：]\s*`?(是|否|yes|no)`?", spec_md, re.IGNORECASE)
    if paused and abandoned:
        p_val = paused.group(1).lower() in ("是", "yes")
        a_val = abandoned.group(1).lower() in ("是", "yes")
        if p_val and a_val:
            issues.append((
                "FAIL",
                "暂停推进 = 是 且 是否废弃 = 是 同时存在 (abandoned 优先, 应清空 paused)",
            ))
    return issues


def check_semantic_sample_verification(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.5 数据合约引用切片字段时, 必须有 Task C 语义验证记录.

    触发: SPEC.5 含切片表达式 (con_year=/standard=/enddate.month/.dt.month 等)
    要求: SPEC 内含 Task C 语义验证记录关键词
    """
    issues: list[tuple[str, str]] = []
    sec_5 = extract_section(spec_md, 5, "数据合约")
    if not sec_5:
        return issues
    slice_patterns = [
        r"con_year\s*[=∈]\s*[\w.]+",
        r"standard\s*=\s*\d+",
        r"enddate\.\s*month",
        r"\.dt\.month\s*=",
        r"ifperformed\s*[=∈]",
        r"s_est_yeartype\s*=",
    ]
    has_slice = any(re.search(p, sec_5, re.IGNORECASE) for p in slice_patterns)
    if not has_slice:
        return issues
    verification_keywords = ["Task C", "语义验证", "sample 验证", "字段语义验证", "切片逻辑推断"]
    has_verification = any(kw in spec_md for kw in verification_keywords)
    if not has_verification:
        issues.append((
            "WARN",
            "SPEC.5 数据合约含切片表达式 (con_year/standard/enddate.month 等), "
            "但 SPEC 内未找到 Task C 语义验证记录. "
            "建议委派 auto-data-ops Task C 抽样验证 (详见 spec SKILL §1.6)",
        ))
    return issues


def main() -> None:
    parser = argparse.ArgumentParser(description="SPEC.md §4.1 强制回检")
    parser.add_argument("spec", help="SPEC.md 路径")
    parser.add_argument("--strict", action="store_true", help="WARN 也算失败")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    if not spec_path.is_absolute():
        spec_path = ROOT / spec_path
    if not spec_path.exists():
        print(f"❌ SPEC 不存在: {spec_path}", file=sys.stderr)
        sys.exit(1)

    spec_md = spec_path.read_text(encoding="utf-8")
    rel_path = spec_path.relative_to(ROOT) if spec_path.is_relative_to(ROOT) else spec_path
    print(f"=== post_spec_check — {rel_path} ===")

    all_issues: list[tuple[str, str]] = []
    checks = [
        ("SPEC.1 摘录数量+页码", check_source_excerpts),
        ("SPEC.3↔SPEC.4 参数跨章节一致", check_param_cross_consistency),
        ("SPEC.7 Backtest参数表", check_backtest_param_table),
        ("SPEC.8 预期数值范围", check_expected_metrics),
        ("SPEC.8 中间锚点页码", check_anchors_have_page_ref),
        ("SPEC.5↔SPEC.4 数据合约一致", check_data_contract_vs_signal),
        ("SPEC.9 前视清单覆盖", check_forward_bias_coverage),
        ("SPEC.1 暂停/废弃一致", check_paused_abandoned_consistency),
        ("SPEC.5 字段语义 Task C 验证", check_semantic_sample_verification),
    ]
    print(f"\n=== 检查项 ({len(checks)} 类) ===")
    for name, fn in checks:
        issues = fn(spec_md)
        if not issues:
            print(f"  ✅ {name}")
        else:
            for sev, msg in issues:
                flag = "❌" if sev == "FAIL" else "⚠️"
                print(f"  {flag} {name}: {msg}")
            all_issues.extend(issues)

    fails = [i for i in all_issues if i[0] == "FAIL"]
    warns = [i for i in all_issues if i[0] == "WARN"]

    print(f"\n=== 回检报告 ===")
    print(f"  FAIL: {len(fails)}, WARN: {len(warns)}")
    if not all_issues:
        print(f"\n✅ SPEC 回检 PASS — 所有 {len(checks)} 类检查通过")
    elif not fails:
        print(f"\n⚠️  SPEC 回检 PASS_WITH_WARN — {len(warns)} 条 WARN 不阻塞")

    if fails:
        sys.exit(2)
    if warns and args.strict:
        sys.exit(2)
    if warns:
        sys.exit(3)
    sys.exit(0)


if __name__ == "__main__":
    main()
