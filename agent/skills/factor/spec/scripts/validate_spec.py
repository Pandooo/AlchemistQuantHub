#!/usr/bin/env python3
"""validate_spec.py — SPEC.md 合规校验

参考 AAQ/skills/product-strategy/scripts/spec_validator.py 范式; 迁移到 AQH spec skill.

★ 编号体系 (2026-05-21 重构):
  SPEC 模板章节使用**纯整数顶级编号** (无 § 前缀, 无 .X 子嵌套), 引用时写 `SPEC.N`.
  本脚本同时兼容旧格式 (## §N) 和新格式 (## N. 标题 / ## SPEC.N 标题), 过渡期共存.

校验项 (9 项):
  1. 必填章节存在 (SPEC.1 来源 / SPEC.2 经济逻辑 / SPEC.3 参数 / SPEC.4 信号 /
     SPEC.5 数据合约 / SPEC.8 回测预期 / SPEC.9 前视清单)
  2. BaseFactor 8 字段 header 完整 (factor_code/factor_name/author/version/category/market/frequency/description)
  3. 📖 标注完整性 (研报复现模式: 参数表每行需 📖 页码 或 [假设])
  4. SPEC.8 中间锚点 (研报复现必填, 至少 3 条 锚点 with 原文页码)
  5. SPEC.5 数据合约引用的 matrix 名能在 MatrixCatalog 找到 — 软警告
  6. SPEC.9 前视清单非空, 至少 3 条
  7. 来源类型 / 文献ID 一致性 (research_replication 必须有文献ID)
  8. 架构路径决策 (header 必含 architecture_path; multi_stage 触发 SPEC.7 因子集声明)
  9. SPEC.7 因子集声明 (factor.py 多 Factor 类 OR origin=matrix_derived → SPEC.7 必填)

用法:
    .venv/bin/python3 agent/skills/factor/spec/scripts/validate_spec.py \\
        factor/research/{user}/{name}/SPEC.md \\
        [--strict]  # strict 模式: WARN 也算失败

退出码: 0=PASS / 1=SPEC 路径错 / 2=FAIL / 3=PASS_WITH_WARN
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]  # agent/skills/factor/<skill>/scripts/x.py → AQH root
sys.path.insert(0, str(ROOT))

# 复用 scaffold 的 header 提取与校验逻辑
sys.path.insert(0, str(ROOT / "agent/skills/factor/construct/scripts"))
from scaffold import REQUIRED_FIELDS, extract_header_fields, validate_fields  # noqa: E402


# 新 SPEC 编号 (1-9) ↔ 旧 §N 编号映射 (因合并 + 重排, 非简单偏移):
# 旧 SPEC 顺序: §0 来源 / §1 经济 / §2 参数 / §3 信号 / §4 回测 / §5 数据合约 / §6 前视
# 新 SPEC 顺序: 1 来源 / 2 经济 / 3 参数 / 4 信号 / 5 数据合约 / 8 回测 / 9 前视
_NEW_TO_OLD_NUM = {
    1: "0",   # 来源
    2: "1",   # 经济逻辑
    3: "2",   # 参数词汇表
    4: "3",   # 信号定义
    5: "5",   # 数据合约 (编号巧合一致)
    6: "2.10",  # 数据过滤 mask (旧为 §2 子节)
    7: "2.7",   # 因子集声明 (旧 §2.7+§2.8 合并)
    8: "4",   # 回测预期
    9: "6",   # 前视清单
}


def section_pattern(num: int, title_keywords: str) -> str:
    """构造兼容新旧编号的章节标题正则.

    匹配:
      - 新格式: ## 1. 来源 / ### SPEC.1 来源 / ## SPEC.1. 来源
      - 旧格式: ## §N 来源 (按 _NEW_TO_OLD_NUM 映射, 因合并 + 重排非简单偏移)
    """
    old_num = _NEW_TO_OLD_NUM.get(num, str(num))
    title_re = title_keywords
    return (
        rf"^#{{1,3}}\s*"
        rf"(?:"
        rf"(?:SPEC\.)?{num}\s*[\.、]?\s*{title_re}"            # 新: SPEC.N 或 N.
        rf"|"
        rf"§\s*{re.escape(old_num)}\s*[\.、]?\s*{title_re}"    # 旧: §N (按映射)
        rf")"
    )


# 必填章节 — 新整数编号 (SPEC.1 ~ SPEC.9, 跳过条件触发的 SPEC.6/7)
REQUIRED_SECTIONS = [
    (section_pattern(1, "来源"), "SPEC.1 来源"),
    (section_pattern(2, "经济逻辑"), "SPEC.2 经济逻辑"),
    (section_pattern(3, "参数"), "SPEC.3 参数词汇表"),
    (section_pattern(4, "信号定义"), "SPEC.4 信号定义"),
    (section_pattern(5, "数据合约"), "SPEC.5 数据合约"),
    (section_pattern(8, "回测"), "SPEC.8 回测区间与预期"),
    (section_pattern(9, "前视"), "SPEC.9 前视偏差清单"),
]

# 中间验证锚点: 新 SPEC.8 子段 (旧 §4.3); 不强制写为独立 markdown 标题
ANCHOR_SECTION_PATTERNS = [
    r"^#{1,4}\s*(?:SPEC\.)?8\s*[\.、]\s*\d+\s*",   # 新: SPEC.8.X 或 8.X (若用户用嵌套)
    r"^#{1,4}\s*§\s*4\.3\s*",                       # 旧: §4.3
    r"中间(?:验证)?锚点",                            # 关键词兜底 — 锚点表可能在 SPEC.8 内部
]


def find_section_text(spec_md: str, section_num: int, title_keywords: str) -> tuple[int, int] | None:
    """定位章节起止位置 [start, end). 返回 None 表示章节不存在."""
    pat = re.compile(section_pattern(section_num, title_keywords), re.MULTILINE)
    m_start = pat.search(spec_md)
    if not m_start:
        return None
    # 找下一个同级或上级 markdown 标题 (## 或 #)
    rest_start = m_start.end()
    m_end = re.search(r"^#{1,2}\s+", spec_md[rest_start:], re.MULTILINE)
    end = rest_start + m_end.start() if m_end else len(spec_md)
    return (m_start.start(), end)


def check_sections(spec_md: str) -> list[tuple[str, str]]:
    """返回缺失 section 列表 [(severity, msg)]."""
    issues: list[tuple[str, str]] = []
    for pattern, name in REQUIRED_SECTIONS:
        if not re.search(pattern, spec_md, re.MULTILINE):
            issues.append(("FAIL", f"缺章节: {name}"))
    return issues


def check_header(spec_md: str) -> list[tuple[str, str]]:
    """复用 scaffold 校验逻辑."""
    fields = extract_header_fields(spec_md)
    errs = validate_fields(fields)
    return [("FAIL", e) for e in errs]


def check_source_type_consistency(spec_md: str) -> list[tuple[str, str]]:
    """research_replication 必须有 文献ID 和 来源报告; matrix_derived 不需要."""
    issues: list[tuple[str, str]] = []
    m = re.search(r"\*\*来源类型\*\*\s*[:：]\s*`?([a-z_]+)", spec_md)
    if not m:
        issues.append(("WARN", "未声明 '来源类型' (research_replication / matrix_derived)"))
        return issues
    src_type = m.group(1).strip()
    if src_type == "research_replication":
        if not re.search(r"\*\*文献ID\*\*\s*[:：]\s*`?(?!`)([^\s`{]+)", spec_md):
            issues.append(("FAIL", "research_replication 必须有 '文献ID' 字段"))
        if not re.search(r"\*\*来源报告\*\*\s*[:：]\s*`?(?!`)([^\s`{][^\n]+)", spec_md):
            issues.append(("FAIL", "research_replication 必须有 '来源报告' 字段"))
    return issues


def check_anchor_citations(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.3 参数表每行必须有 📖 页码 或 [假设] 标注 (研报复现模式)."""
    issues: list[tuple[str, str]] = []
    span = find_section_text(spec_md, 3, "参数")
    if span is None:
        return issues
    section_text = spec_md[span[0]:span[1]]
    # 找参数表 (| `param` | ... | ... |) 行
    table_rows = re.findall(r"^\|\s*`[^`]+`\s*\|[^\n]+\|[^\n]*$", section_text, re.MULTILINE)
    rows_without_cite = [r for r in table_rows if "📖" not in r and "[假设]" not in r]
    if rows_without_cite:
        issues.append((
            "WARN",
            f"SPEC.3 参数表 {len(rows_without_cite)} 行缺 📖/[假设] 标注 (研报复现模式应每行标)",
        ))
    return issues


def check_anchors_in_spec_8(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.8 中间锚点至少 3 条 with 原文页码 (find_section_text 已兼容旧 §4)."""
    issues: list[tuple[str, str]] = []
    span = find_section_text(spec_md, 8, "回测")
    if span is None:
        return issues  # 章节不存在, check_sections 已记
    section_text = spec_md[span[0]:span[1]]
    anchors = re.findall(r"^\|\s*\*?\*?A\d+\*?\*?", section_text, re.MULTILINE)
    if len(anchors) == 0:
        issues.append(("WARN", "SPEC.8 缺中间验证锚点表 (研报复现建议补)"))
    elif len(anchors) < 3:
        issues.append(("WARN", f"SPEC.8 中间锚点仅 {len(anchors)} 条 (建议 ≥3)"))
    return issues


def check_forward_bias_list(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.9 前视清单至少 3 条."""
    issues: list[tuple[str, str]] = []
    span = find_section_text(spec_md, 9, "前视")
    if span is None:
        return issues  # check_sections 已记
    section_text = spec_md[span[0]:span[1]]
    items = re.findall(r"^\s*-\s*\[", section_text, re.MULTILINE)
    if len(items) < 3:
        issues.append(("FAIL", f"SPEC.9 前视清单仅 {len(items)} 条 (必填 ≥3)"))
    return issues


def check_architecture_decision(spec_md: str) -> list[tuple[str, str]]:
    """§1.3 框架选择: 验证 SPEC header 包含架构路径决策.

    multi_stage 触发 SPEC.7 因子集声明 (含 matrix_derived 子段).
    """
    issues: list[tuple[str, str]] = []
    m = re.search(
        r"\*\*架构路径\*\*\s*[:：]\s*`?(multi_stage|single_stage)`?",
        spec_md,
    )
    if not m:
        issues.append((
            "WARN",
            "SPEC header 缺 '架构路径' 字段 (应由 §1.3 框架选择填写: single_stage / multi_stage)",
        ))
        return issues

    arch = m.group(1)
    if arch == "multi_stage":
        if find_section_text(spec_md, 7, "因子集") is None and \
           not re.search(r"^#{1,3}\s*§\s*2\.[78]", spec_md, flags=re.MULTILINE):
            issues.append(("FAIL", "架构路径 = multi_stage 但缺 SPEC.7 因子集声明 (含 matrix_derived 子段)"))
    return issues


def check_factor_set_declaration(spec_md: str, spec_path: Path) -> list[tuple[str, str]]:
    """SPEC.7 因子集声明 (合并旧 §2.7 多因子 + §2.8 matrix_derived) 条件触发校验.

    触发: factor.py 内 ≥ 2 个 Factor 类 OR 存在 origin='matrix_derived' 类
    要求: SPEC.7 必填 + 每个 Factor 类在 SPEC.7 列出 + matrix_derived 类必须声明
    """
    issues: list[tuple[str, str]] = []
    # 找 factor.py (same dir / exploration/)
    factor_py_candidates = [
        spec_path.parent / "factor.py",
        spec_path.parent / "exploration" / "factor.py",
    ]
    factor_py = next((p for p in factor_py_candidates if p.exists()), None)
    if factor_py is None:
        return []  # 无 factor.py, 不触发

    factor_src = factor_py.read_text(encoding="utf-8")
    try:
        import ast
        tree = ast.parse(factor_src)
    except SyntaxError:
        issues.append(("WARN", "factor.py 解析失败, 跳过 SPEC.7 校验"))
        return issues

    factor_classes: list[tuple[str, str]] = []  # [(factor_code, origin)]
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        origin_val: str | None = None
        factor_code_val: str | None = None
        for stmt in node.body:
            if (isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)
                    and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, str)):
                if stmt.targets[0].id == "origin":
                    origin_val = stmt.value.value
                elif stmt.targets[0].id == "factor_code":
                    factor_code_val = stmt.value.value
        if factor_code_val:
            factor_classes.append((factor_code_val, origin_val or ""))

    multi_factor = len(factor_classes) >= 2
    matrix_derived_codes = [fc for fc, ori in factor_classes if ori == "matrix_derived"]

    if not (multi_factor or matrix_derived_codes):
        return []  # 单 Factor 类且非 matrix_derived, 不触发

    # 触发: 检查 SPEC.7 存在
    has_spec_7 = (find_section_text(spec_md, 7, "因子集") is not None) or \
                 bool(re.search(r"^#{1,3}\s*§\s*2\.[78]", spec_md, flags=re.MULTILINE))
    if not has_spec_7:
        trigger_reason = []
        if multi_factor:
            trigger_reason.append(f"{len(factor_classes)} 个 Factor 类")
        if matrix_derived_codes:
            trigger_reason.append(f"{len(matrix_derived_codes)} 个 matrix_derived")
        issues.append((
            "FAIL",
            f"factor.py 触发 SPEC.7 因子集声明 ({', '.join(trigger_reason)}), 但 SPEC 未声明 SPEC.7. "
            f"参 templates/multi_factor_declaration.md + templates/matrix_derived_declaration.md",
        ))
        return issues

    # 检查每个 factor_code 是否在 SPEC.7 中列出
    missing = [fc for fc, _ in factor_classes if fc not in spec_md]
    if missing:
        issues.append((
            "FAIL",
            f"SPEC.7 中缺以下 factor_code 声明: {missing[:5]}{'...' if len(missing) > 5 else ''}",
        ))
    return issues


def check_spec_dates(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.3 / SPEC.8 存在时, 检查 start/end 日期能否被机器解析 (FAIL if both missing)."""
    issues: list[tuple[str, str]] = []
    if find_section_text(spec_md, 3, "参数") is None and \
       find_section_text(spec_md, 8, "回测") is None:
        return issues

    def _find(keys: list[str]) -> str | None:
        for key in keys:
            pat = rf"`{re.escape(key)}`[^\n]*?(\d{{4}}-\d{{2}}-\d{{2}})"
            m = re.search(pat, spec_md)
            if m:
                return m.group(1)
            pat2 = rf"{re.escape(key)}\s*[:：]\s*(\d{{4}}-\d{{2}}-\d{{2}})"
            m = re.search(pat2, spec_md)
            if m:
                return m.group(1)
            pat3 = rf"\*\*{re.escape(key)}\*\*\s*[:：]\s*(\d{{4}}-\d{{2}}-\d{{2}})"
            m = re.search(pat3, spec_md)
            if m:
                return m.group(1)
        return None

    start = _find(["start_date_repro", "复现起始", "复现开始", "回测起始"])
    end = _find(["end_date_repro", "复现截止", "复现结束", "回测截止"])
    if start is None and end is None:
        issues.append(("FAIL", "SPEC 无法解析 start/end 日期 — 需 `start_date_repro`/`回测起始` 等机器可读字段"))
    elif start is None:
        issues.append(("FAIL", f"SPEC 无法解析 start 日期 (end={end})"))
    elif end is None:
        issues.append(("FAIL", f"SPEC 无法解析 end 日期 (start={start})"))
    return issues


def check_matrix_references(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.5 数据合约引用的 matrix 名能在 MatrixCatalog 找到 (软警告)."""
    issues: list[tuple[str, str]] = []
    try:
        from quant_core.data.adapter import MatrixCatalog
        cat = MatrixCatalog()
        existing = set(cat.list_by_source("gild")) | set(cat.list_by_source("gogoal")) | \
                   set(cat.list_by_source("ricequant")) | set(cat.list_by_source("wind")) | \
                   set(cat.list_by_source("ifind")) | set(cat.list_by_source("mysteel"))
    except Exception as e:
        issues.append(("WARN", f"MatrixCatalog 不可用, 跳过 matrix 引用校验: {e}"))
        return issues

    matrix_pattern = re.compile(r"`(gild|gogoal|ricequant|wind|ifind|mysteel|manual)_[a-z0-9_]+`")
    refs = set(m.group(0).strip("`") for m in matrix_pattern.finditer(spec_md))
    missing = refs - existing
    if missing:
        issues.append((
            "WARN",
            f"SPEC.5 引用 {len(missing)} 个 matrix 不在 catalog (matrix-build 未跑): "
            f"{sorted(missing)[:3]}{'...' if len(missing) > 3 else ''}",
        ))
    return issues


def main() -> None:
    parser = argparse.ArgumentParser(description="SPEC.md 合规校验")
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
    print(f"=== validate_spec — {rel_path} ===")

    all_issues: list[tuple[str, str]] = []
    all_issues.extend(check_sections(spec_md))
    all_issues.extend(check_header(spec_md))
    all_issues.extend(check_source_type_consistency(spec_md))
    all_issues.extend(check_anchor_citations(spec_md))
    all_issues.extend(check_anchors_in_spec_8(spec_md))
    all_issues.extend(check_forward_bias_list(spec_md))
    all_issues.extend(check_spec_dates(spec_md))
    all_issues.extend(check_matrix_references(spec_md))
    all_issues.extend(check_architecture_decision(spec_md))
    all_issues.extend(check_factor_set_declaration(spec_md, spec_path))

    fails = [i for i in all_issues if i[0] == "FAIL"]
    warns = [i for i in all_issues if i[0] == "WARN"]

    print(f"\n=== 校验结果 ===")
    if fails:
        print(f"❌ FAIL ({len(fails)}):")
        for _, msg in fails:
            print(f"  - {msg}")
    if warns:
        print(f"⚠️  WARN ({len(warns)}):")
        for _, msg in warns:
            print(f"  - {msg}")
    if not all_issues:
        print(f"✅ PASS — 所有校验通过")

    if fails:
        sys.exit(2)
    if warns and args.strict:
        sys.exit(2)
    if warns:
        sys.exit(3)
    sys.exit(0)


if __name__ == "__main__":
    main()
