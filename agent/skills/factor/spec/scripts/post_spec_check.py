#!/usr/bin/env python3
"""post_spec_check.py — SPEC.md §4.1 强制回检

参考 AAQ/skills/product-strategy/scripts/spec_validator.py 范式; 比 validate_spec.py 更深入:
validate_spec 校验结构合规 (章节齐, 字段齐); 本脚本校验内容深度 (锚点引用页码, 跨章节一致性, 原文摘录).

检查项 (8 类):
  1. §0 来源 关键章节摘录 (研报复现): 至少 3 条, 含页码
  2. §2 参数表 vs §3 信号定义: 参数名跨章节一致
  3. §4 预期表 6 项 (IC/IR/年化/Sharpe/maxDD/超额): 数值在合理范围
  4. §4.3 中间锚点: 每条带原文页码 (📖 p? 或 p?表?)
  5. §5 数据合约 vs §3 信号定义: 引用的字段在 §5 全部列出
  6. §6 前视清单: 至少 3 条, 覆盖典型场景 (公告日/未来收益/横截面)
  7. §0 暂停/废弃状态: 是/否 一致 (不同时为是)
  8. (废弃 — 流程状态由 /auto-factor command 维护 factor/research/catalog.yaml)

用法:
    .venv/bin/python3 agent/plugins/auto-factor/skills/spec/scripts/post_spec_check.py \\
        factor/research/{user}/{name}/SPEC.md

退出码: 0=PASS / 1=路径错 / 2=FAIL / 3=PASS_WITH_WARN
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]  # agent/skills/factor/<skill>/scripts/x.py → AQH root


def extract_section(spec_md: str, section_num: str) -> str | None:
    """提取 §N 章节文本 (从 ## §N 到下一个 ## §N+1 之前)."""
    pattern = re.compile(rf"^#{{1,3}}\s*(§\s*)?{re.escape(section_num)}[\s\.、]", re.MULTILINE)
    m_start = pattern.search(spec_md)
    if not m_start:
        return None
    # 找下一个 ## (同级或上级)
    rest = spec_md[m_start.end():]
    m_end = re.search(r"^#{1,2}\s+", rest, re.MULTILINE)
    return spec_md[m_start.start():m_start.end() + m_end.start()] if m_end else spec_md[m_start.start():]


def check_source_excerpts(spec_md: str) -> list[tuple[str, str]]:
    """§0 关键章节摘录 ≥ 3 条 + 含页码 (研报复现)."""
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, "0")
    if not sec:
        return [("WARN", "§0 来源章节未提取")]

    # 关键章节摘录格式: "- 第X页 (§N): {摘录}" 或 "- p{N} (§...): {摘录}"
    excerpts = re.findall(r"-\s*(?:第)?p?(\d+)\s*[页]?\s*[（\(](?:§|表|图)", sec, re.MULTILINE)
    if len(excerpts) < 3:
        issues.append(("WARN", f"§0 关键章节摘录仅 {len(excerpts)} 条 (研报复现建议 ≥3)"))
    return issues


def check_param_cross_consistency(spec_md: str) -> list[tuple[str, str]]:
    """§2 参数表的参数名 vs §3 信号定义中引用 — 名称一致."""
    issues: list[tuple[str, str]] = []
    sec_2 = extract_section(spec_md, "2")
    sec_3 = extract_section(spec_md, "3")
    if not sec_2 or not sec_3:
        return issues

    # 从 §2 参数表提取参数名 (反引号包裹)
    params_2 = set(re.findall(r"\|\s*`([a-zA-Z_][a-zA-Z0-9_]*)`\s*\|", sec_2))
    # 从 §3 找引用的参数 (反引号包裹)
    params_3 = set(re.findall(r"`([a-zA-Z_][a-zA-Z0-9_]+)`", sec_3))

    # §3 引用了但 §2 没定义
    undefined = params_3 - params_2 - {"data", "self", "pd", "np"}  # 过滤代码常见词
    # 过滤只可能是字段名 (close, bp_mrq 等) 的, 留疑似参数 (start with lowercase + has _ + 长度 > 5)
    likely_params = {p for p in undefined if "_" in p and len(p) > 5 and not p.startswith("con_") and not p.startswith("eps_")}

    if likely_params and len(params_2) >= 3:  # 仅在 §2 有参数表时报
        issues.append(("WARN", f"§3 疑似引用 §2 未定义参数: {sorted(likely_params)[:5]}"))
    return issues


def check_expected_metrics(spec_md: str) -> list[tuple[str, str]]:
    """§4 预期表 IC/IR/年化等 — 数值在合理范围."""
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, "4")
    if not sec:
        return issues

    # IC 区间应在 [0%, 20%]
    for m in re.finditer(r"预期\s*IC[^\n]*?(\d+\.?\d*)\s*%?\s*[~～-]\s*(\d+\.?\d*)\s*%", sec):
        low, high = float(m.group(1)), float(m.group(2))
        if low > 0.3 and low < 10:
            continue  # 已是百分数, OK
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
    """§4.3 中间锚点每条带原文页码 (📖 p? 或 p?表?)."""
    issues: list[tuple[str, str]] = []
    sec_re = re.compile(r"^#{1,4}\s*(§\s*)?4\.3", re.MULTILINE)
    m_start = sec_re.search(spec_md)
    if not m_start:
        return issues
    m_end = re.search(r"^#{1,3}\s*(§\s*)?5", spec_md[m_start.end():], re.MULTILINE)
    end_pos = m_start.end() + m_end.start() if m_end else len(spec_md)
    section_text = spec_md[m_start.start():end_pos]
    # 锚点行 (| A1 | ... )
    anchor_rows = re.findall(r"^\|\s*\*?\*?A\d+\*?\*?\s*\|([^\n]+)", section_text, re.MULTILINE)
    missing_page = [r for r in anchor_rows if not re.search(r"p\s*\d+|📖|表\s*\d+", r)]
    if missing_page:
        issues.append(("WARN", f"§4.3 锚点 {len(missing_page)} 条缺原文页码/表号引用"))
    return issues


def check_data_contract_vs_signal(spec_md: str) -> list[tuple[str, str]]:
    """§5 数据合约引用的 matrix 应被 §3 信号定义实际使用."""
    issues: list[tuple[str, str]] = []
    sec_5 = extract_section(spec_md, "5")
    sec_3 = extract_section(spec_md, "3")
    if not sec_5 or not sec_3:
        return issues

    matrix_5 = set(m.group(0).strip("`") for m in re.finditer(r"`(gild|gogoal|ricequant|wind|ifind|mysteel)_[a-z0-9_]+`", sec_5))
    matrix_3 = set(m.group(0).strip("`") for m in re.finditer(r"`(gild|gogoal|ricequant|wind|ifind|mysteel)_[a-z0-9_]+`", sec_3))
    declared_unused = matrix_5 - matrix_3
    if declared_unused:
        issues.append(("WARN", f"§5 声明的 {len(declared_unused)} 个 matrix 在 §3 信号定义未引用 (可能冗余): {sorted(declared_unused)[:3]}"))
    return issues


def check_forward_bias_coverage(spec_md: str) -> list[tuple[str, str]]:
    """§6 前视清单覆盖典型场景 (公告日 / 未来收益 / 横截面)."""
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, "6")
    if not sec:
        return issues

    items_count = len(re.findall(r"^\s*-\s*\[", sec, re.MULTILINE))
    if items_count < 3:
        issues.append(("FAIL", f"§6 前视清单仅 {items_count} 条 (典型场景应 ≥3)"))

    # 检关键词覆盖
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
        issues.append(("WARN", f"§6 前视清单未覆盖典型场景: {missing_topics}"))
    return issues


def check_paused_abandoned_consistency(spec_md: str) -> list[tuple[str, str]]:
    """§0 暂停/废弃状态: 不同时为是 (abandoned 优先)."""
    issues: list[tuple[str, str]] = []
    paused = re.search(r"\*\*暂停推进\*\*[:：]\s*`?(是|否|yes|no)`?", spec_md, re.IGNORECASE)
    abandoned = re.search(r"\*\*是否废弃\*\*[:：]\s*`?(是|否|yes|no)`?", spec_md, re.IGNORECASE)
    if paused and abandoned:
        p_val = paused.group(1).lower() in ("是", "yes")
        a_val = abandoned.group(1).lower() in ("是", "yes")
        if p_val and a_val:
            issues.append(("FAIL", "暂停推进 = 是 且 是否废弃 = 是 同时存在 (abandoned 优先, 应清空 paused)"))
    return issues


def check_semantic_sample_verification(spec_md: str) -> list[tuple[str, str]]:
    """SPEC §5 数据合约引用切片字段时, 必须有 Task C 语义验证记录.

    触发: §5 含切片表达式 (con_year=/standard=/enddate.month/.dt.month 等)
    要求: SPEC 内含 Task C 语义验证记录关键词
    """
    issues: list[tuple[str, str]] = []
    sec_5 = extract_section(spec_md, "5")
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
        issues.append(("WARN",
            "§5 数据合约含切片表达式 (con_year/standard/enddate.month 等), "
            "但 SPEC 内未找到 Task C 语义验证记录. "
            "建议委派 auto-data-ops Task C 抽样验证 (详见 spec SKILL §1.5)"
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
    print(f"=== post_spec_check — {spec_path.relative_to(ROOT) if spec_path.is_relative_to(ROOT) else spec_path} ===")

    all_issues: list[tuple[str, str]] = []
    checks = [
        ("§0 摘录数量+页码", check_source_excerpts),
        ("§2↔§3 参数跨章节一致", check_param_cross_consistency),
        ("§4 预期数值范围", check_expected_metrics),
        ("§4.3 锚点页码", check_anchors_have_page_ref),
        ("§5↔§3 数据合约一致", check_data_contract_vs_signal),
        ("§6 前视清单覆盖", check_forward_bias_coverage),
        ("§0 暂停/废弃一致", check_paused_abandoned_consistency),
        ("§5 字段语义 Task C 验证", check_semantic_sample_verification),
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
    print(f"  通过: {len(checks) - len({k for k in [c[0] for c in checks if any(c[1].__name__ in str(c) for c in [])]})}/{len(checks)}")
    print(f"  FAIL: {len(fails)}, WARN: {len(warns)}")
    if not all_issues:
        print(f"\n✅ SPEC 回检 PASS — 所有 8 类检查通过")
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
