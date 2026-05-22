#!/usr/bin/env python3
"""post_spec_check.py — SPEC.md §4.1 强制回检

参考 AAQ/skills/product-strategy/scripts/spec_validator.py 范式; 比 validate_spec.py 更深入:
validate_spec 校验结构合规 (章节齐, 字段齐); 本脚本校验内容深度 (锚点引用页码, 跨章节一致性, 原文摘录).

★ 编号体系 (2026-05-21 重构):
  SPEC 模板章节使用**纯整数顶级编号** (无 § 前缀, 无 .X 子嵌套), 引用时写 `SPEC.N`.
  本脚本同时兼容旧格式 (## §N) 和新格式 (## N. 标题 / ## SPEC.N 标题).

检查项 (8 类):
  1. SPEC.1 来源 关键章节摘录 (研报复现): 至少 3 条, 含页码
  2. SPEC.3 参数表 vs SPEC.4 信号定义: 参数名跨章节一致
  3. SPEC.8 预期表 6 项 (IC/IR/年化/Sharpe/maxDD/超额): 数值在合理范围
  4. SPEC.8 中间锚点: 每条带原文页码 (📖 p? 或 p?表?)
  5. SPEC.5 数据合约 vs SPEC.4 信号定义: 引用的字段在 SPEC.5 全部列出
  6. SPEC.9 前视清单: 至少 3 条, 覆盖典型场景 (公告日/未来收益/横截面)
  7. SPEC.1 暂停/废弃状态: 是/否 一致 (不同时为是)
  8. SPEC.5 字段语义 Task C 验证 (切片字段需 Task C 记录)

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


# 新 SPEC 编号 (1-9) ↔ 旧 §N 编号 (0-6) 映射:
# 新 SPEC.1 = 旧 §0, 新 SPEC.2 = 旧 §1, 新 SPEC.3 = 旧 §2,
# 新 SPEC.4 = 旧 §3, 新 SPEC.5 = 旧 §5, 新 SPEC.6 = 旧 §2.10,
# 新 SPEC.7 = 旧 §2.7+§2.8 合并, 新 SPEC.8 = 旧 §4 (+§4.3 锚点),
# 新 SPEC.9 = 旧 §6
_OLD_NUM_FOR_NEW = {
    1: "0",   # 来源
    2: "1",   # 经济逻辑
    3: "2",   # 参数词汇表
    4: "3",   # 信号定义
    5: "5",   # 数据合约
    8: "4",   # 回测预期 (旧 §4)
    9: "6",   # 前视清单
}


def extract_section(spec_md: str, section_num: int, title_keywords: str) -> str | None:
    """提取章节文本 (兼容新旧编号).

    新格式: ## 1. 来源 / ### SPEC.1 来源 / ## SPEC.1. 来源
    旧格式: ## §0 来源 (用 _OLD_NUM_FOR_NEW 映射)
    """
    old_num = _OLD_NUM_FOR_NEW.get(section_num, str(section_num))
    pattern = re.compile(
        rf"^#{{1,3}}\s*"
        rf"(?:"
        rf"(?:SPEC\.)?{section_num}\s*[\.、]?\s*{title_keywords}"  # 新格式
        rf"|"
        rf"§\s*{old_num}\s*[\.、]?\s*{title_keywords}"              # 旧格式
        rf")",
        re.MULTILINE,
    )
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
    """SPEC.3 参数表 vs SPEC.4 信号定义 — 参数名跨章节一致."""
    issues: list[tuple[str, str]] = []
    sec_3 = extract_section(spec_md, 3, "参数")      # 参数词汇表
    sec_4 = extract_section(spec_md, 4, "信号定义")  # 信号定义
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
            f"SPEC.4 疑似引用 SPEC.3 未定义参数: {sorted(likely_params)[:5]}",
        ))
    return issues


def check_expected_metrics(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.8 预期表 IC/IR/年化等 — 数值在合理范围."""
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, 8, "回测")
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
    sec = extract_section(spec_md, 8, "回测")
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
    """SPEC.5 数据合约引用的 matrix 应被 SPEC.4 信号定义实际使用."""
    issues: list[tuple[str, str]] = []
    sec_5 = extract_section(spec_md, 5, "数据合约")
    sec_4 = extract_section(spec_md, 4, "信号定义")
    if not sec_5 or not sec_4:
        return issues

    matrix_re = re.compile(r"`(gild|gogoal|ricequant|wind|ifind|mysteel)_[a-z0-9_]+`")
    matrix_5 = set(m.group(0).strip("`") for m in matrix_re.finditer(sec_5))
    matrix_4 = set(m.group(0).strip("`") for m in matrix_re.finditer(sec_4))
    declared_unused = matrix_5 - matrix_4
    if declared_unused:
        issues.append((
            "WARN",
            f"SPEC.5 声明的 {len(declared_unused)} 个 matrix 在 SPEC.4 信号定义未引用 (可能冗余): "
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
