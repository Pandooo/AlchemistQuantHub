#!/usr/bin/env python3
"""validate_spec.py — SPEC.md 合规校验

参考 AAQ/skills/product-strategy/scripts/spec_validator.py 范式; 迁移到 AQH spec skill.

校验项:
  1. 必填章节存在 (§0 来源 / §1 经济逻辑 / §2 参数 / §3 信号定义 / §4 预期 / §5 数据合约 / §6 前视清单)
  2. BaseFactor 8 字段 header 完整 (factor_code/factor_name/author/version/category/market/frequency/description)
  3. 📖 标注完整性 (研报复现模式: 参数表每行需 📖 页码 或 [假设])
  4. §4.3 中间锚点 (研报复现必填, 至少 3 条 锚点 with 原文页码)
  5. §5 数据合约引用的 matrix 名能在 MatrixCatalog 找到 (matrix-build 已跑) — 软警告
  6. §6 前视清单非空, 至少 3 条
  7. 来源类型 / 文献ID 一致性 (research_replication 必须有文献ID)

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

# 复用 scaffold 的 header 提取与校验逻辑 (symlink: agent/plugins/.../construct/scripts → agent/skills/factor/construct/scripts)
sys.path.insert(0, str(ROOT / "agent/skills/factor/construct/scripts"))
from scaffold import REQUIRED_FIELDS, extract_header_fields, validate_fields  # noqa: E402

# 必填章节 (markdown 标题正则, 不区分 #/##/### 级别)
REQUIRED_SECTIONS = [
    (r"^#{1,3}\s*(§\s*)?0\s*[\.、]?\s*来源", "§0 来源"),
    (r"^#{1,3}\s*(§\s*)?1\s*[\.、]?\s*经济逻辑", "§1 经济逻辑"),
    (r"^#{1,3}\s*(§\s*)?2\s*[\.、]?\s*参数", "§2 参数词汇表"),
    (r"^#{1,3}\s*(§\s*)?3\s*[\.、]?\s*信号定义", "§3 信号定义"),
    (r"^#{1,3}\s*(§\s*)?4\s*[\.、]?\s*回测", "§4 回测预期"),
    (r"^#{1,3}\s*(§\s*)?5\s*[\.、]?\s*数据合约", "§5 数据合约"),
    (r"^#{1,3}\s*(§\s*)?6\s*[\.、]?\s*前视", "§6 前视偏差清单"),
]

ANCHOR_SECTION = r"^#{1,4}\s*(§\s*)?4\.3\s*"  # §4.3 中间验证锚点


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
    """参数表 + 公式必须有 📖 页码 或 [假设] 标注 (研报复现模式)."""
    issues: list[tuple[str, str]] = []
    # 提取 §2 参数表所在 section
    sec_re = re.compile(r"^#{1,3}\s*(§\s*)?2\s*[\.、]?\s*参数", re.MULTILINE)
    m_start = sec_re.search(spec_md)
    if not m_start:
        return issues
    # 截到 §3 之前
    sec_end_re = re.compile(r"^#{1,3}\s*(§\s*)?3", re.MULTILINE)
    m_end = sec_end_re.search(spec_md, m_start.end())
    section_text = spec_md[m_start.start():m_end.start() if m_end else len(spec_md)]
    # ★ 排除 §2.7+ 子节 (多因子声明 / matrix-derived 声明, 不需要 📖)
    m27 = re.search(r"^#{1,4}\s*(§\s*)?2\.7", section_text, re.MULTILINE)
    param_section = section_text[:m27.start()] if m27 else section_text
    # 找参数表 (| ... | ... |) 行
    table_rows = re.findall(r"^\|\s*`[^`]+`\s*\|[^\n]+\|[^\n]*$", param_section, re.MULTILINE)
    rows_without_cite = [r for r in table_rows if "📖" not in r and "[假设]" not in r]
    if rows_without_cite:
        issues.append(("WARN", f"§2 参数表 {len(rows_without_cite)} 行缺 📖/[假设] 标注 (研报复现模式应每行标)"))
    return issues


def check_anchors_43(spec_md: str) -> list[tuple[str, str]]:
    """§4.3 中间锚点至少 3 条 with 原文页码."""
    issues: list[tuple[str, str]] = []
    sec_re = re.compile(ANCHOR_SECTION, re.MULTILINE)
    m_start = sec_re.search(spec_md)
    if not m_start:
        issues.append(("WARN", "缺 §4.3 中间验证锚点 (研报复现建议补)"))
        return issues
    # 截到 §5 之前
    m_end = re.search(r"^#{1,3}\s*(§\s*)?5", spec_md[m_start.end():], re.MULTILINE)
    end_pos = m_start.end() + m_end.start() if m_end else len(spec_md)
    section_text = spec_md[m_start.start():end_pos]
    # 找锚点行 (|A1|...|p3...| or similar)
    anchors = re.findall(r"^\|\s*\*?\*?A\d+\*?\*?", section_text, re.MULTILINE)
    if len(anchors) < 3:
        issues.append(("WARN", f"§4.3 锚点仅 {len(anchors)} 条 (建议 ≥3)"))
    return issues


def check_forward_bias_list(spec_md: str) -> list[tuple[str, str]]:
    """§6 前视清单至少 3 条."""
    issues: list[tuple[str, str]] = []
    sec_re = re.compile(r"^#{1,3}\s*(§\s*)?6\s*[\.、]?\s*前视", re.MULTILINE)
    m_start = sec_re.search(spec_md)
    if not m_start:
        return issues  # check_sections 已记
    m_end = re.search(r"^#{1,3}\s*(§\s*)?7", spec_md[m_start.end():], re.MULTILINE)
    end_pos = m_start.end() + m_end.start() if m_end else len(spec_md)
    section_text = spec_md[m_start.start():end_pos]
    items = re.findall(r"^\s*-\s*\[", section_text, re.MULTILINE)
    if len(items) < 3:
        issues.append(("FAIL", f"§6 前视清单仅 {len(items)} 条 (必填 ≥3)"))
    return issues


def check_architecture_decision(spec_md: str) -> list[tuple[str, str]]:
    """§1.3 框架选择: 验证 SPEC header 包含架构路径决策."""
    issues: list[tuple[str, str]] = []
    m = re.search(
        r"\*\*架构路径\*\*\s*[:：]\s*`?(multi_stage|single_stage)`?",
        spec_md,
    )
    if not m:
        issues.append((
            "WARN",
            "SPEC header 缺 '架构路径' 字段 (应由 §1.3 框架选择填写: single_stage / multi_stage)"
        ))
        return issues

    arch = m.group(1)
    if arch == "multi_stage":
        if not re.search(r"^#{1,3}\s*(§\s*)?2\.7", spec_md, flags=re.MULTILINE):
            issues.append(("FAIL", "架构路径 = multi_stage 但缺 §2.7 多因子声明"))
        if not re.search(r"^#{1,3}\s*(§\s*)?2\.8", spec_md, flags=re.MULTILINE):
            issues.append(("FAIL", "架构路径 = multi_stage 但缺 §2.8 matrix-derived 因子声明"))
    return issues


def check_matrix_derived_declaration(spec_md: str, spec_path: Path) -> list[tuple[str, str]]:
    """v2: §2.8 matrix-derived 因子声明条件触发校验.

    触发: factor.py 中存在 origin='matrix_derived' 的 Factor 类 →
    强制 SPEC 必须有 §2.8 + 每个 matrix_derived 因子在 §2.8 中列出.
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
    # AST 扫 matrix_derived 类
    try:
        import ast
        tree = ast.parse(factor_src)
    except SyntaxError:
        issues.append(("WARN", f"factor.py 解析失败, 跳过 §2.8 校验"))
        return issues

    matrix_derived_codes: list[str] = []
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
        if origin_val == "matrix_derived" and factor_code_val:
            matrix_derived_codes.append(factor_code_val)

    if not matrix_derived_codes:
        return []  # 无 matrix_derived 类, 不触发

    # 触发: 检查 SPEC §2.8 存在
    has_section_28 = bool(re.search(r"^#{1,3}\s*(§\s*)?2\.8", spec_md, flags=re.MULTILINE))
    if not has_section_28:
        issues.append((
            "FAIL",
            f"factor.py 含 {len(matrix_derived_codes)} 个 origin='matrix_derived' 类 "
            f"({matrix_derived_codes[:3]}{'...' if len(matrix_derived_codes) > 3 else ''}), "
            f"必须在 SPEC §2.8 声明 (参 templates/matrix_derived_declaration.md)"
        ))
        return issues

    # 检查每个 matrix_derived factor_code 是否在 §2.8 中列出
    # 简化: 在 SPEC 全文中查 factor_code (大写)
    missing = [c for c in matrix_derived_codes if c not in spec_md]
    if missing:
        issues.append((
            "FAIL",
            f"§2.8 中缺以下 matrix_derived 因子声明: {missing[:5]}"
            f"{'...' if len(missing) > 5 else ''}"
        ))
    return issues


def check_spec_dates(spec_md: str) -> list[tuple[str, str]]:
    """SPEC §2 存在时, 检查 start/end 日期能否被机器解析 (FAIL if both missing)."""
    issues: list[tuple[str, str]] = []
    if not re.search(r"^#{1,3}\s*(§\s*)?2\s*[\.、]?\s*参数", spec_md, re.MULTILINE):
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
    """§5 数据合约引用的 matrix 名能在 MatrixCatalog 找到 (软警告)."""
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

    # 提取 §5 中所有 matrix 名 (形如 `gogoal_cn_eq_...` 等)
    matrix_pattern = re.compile(r"`(gild|gogoal|ricequant|wind|ifind|mysteel|manual)_[a-z0-9_]+`")
    refs = set(m.group(0).strip("`") for m in matrix_pattern.finditer(spec_md))
    missing = refs - existing
    if missing:
        issues.append(("WARN", f"§5 引用 {len(missing)} 个 matrix 不在 catalog (matrix-build 未跑): {sorted(missing)[:3]}{'...' if len(missing) > 3 else ''}"))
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
    print(f"=== validate_spec — {spec_path.relative_to(ROOT) if spec_path.is_relative_to(ROOT) else spec_path} ===")

    all_issues: list[tuple[str, str]] = []
    all_issues.extend(check_sections(spec_md))
    all_issues.extend(check_header(spec_md))
    all_issues.extend(check_source_type_consistency(spec_md))
    all_issues.extend(check_anchor_citations(spec_md))
    all_issues.extend(check_anchors_43(spec_md))
    all_issues.extend(check_forward_bias_list(spec_md))
    all_issues.extend(check_spec_dates(spec_md))
    all_issues.extend(check_matrix_references(spec_md))
    all_issues.extend(check_architecture_decision(spec_md))
    all_issues.extend(check_matrix_derived_declaration(spec_md, spec_path))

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
