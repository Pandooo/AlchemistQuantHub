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
  8. ★ D1 业务语义块 (semantics yaml frontmatter) 受控枚举一致性 — schema 1.0.0 为 WARN, 1.1.0+ 升 FAIL

用法:
    .venv/bin/python3 agent/plugins/auto-factor/skills/spec/scripts/validate_spec.py \\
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
    # 找参数表 (| ... | ... |) 行
    table_rows = re.findall(r"^\|\s*`[^`]+`\s*\|[^\n]+\|[^\n]*$", section_text, re.MULTILINE)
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


def _load_semantics_vocab(vocab_path: Path) -> dict:
    """从 references/semantics_vocab.md 解析受控枚举.

    解析规则: §1 / §2 / §3 各小节下的 markdown 表格首列 (反引号包裹的 snake_case 标识).
    """
    if not vocab_path.exists():
        return {"themes": set(), "variable_classes": set(),
                "factor_structures": set(), "schema_version": ""}
    text = vocab_path.read_text(encoding="utf-8")

    def _enum_in_section(start_pat: str, end_pat: str) -> set[str]:
        m_start = re.search(start_pat, text, re.MULTILINE)
        if not m_start:
            return set()
        m_end = re.search(end_pat, text[m_start.end():], re.MULTILINE)
        end_pos = m_start.end() + m_end.start() if m_end else len(text)
        section = text[m_start.start():end_pos]
        return {m.group(1) for m in re.finditer(r"^\|\s*`([a-z_]+)`\s*\|", section, re.MULTILINE)}

    themes = _enum_in_section(r"^##\s*1\.\s*theme", r"^##\s*2\.\s")
    variable_classes = _enum_in_section(r"^##\s*2\.\s*variable_classes", r"^##\s*3\.\s")
    factor_structures = _enum_in_section(r"^##\s*3\.\s*factor_structure", r"^##\s*4\.\s")

    schema_version = ""
    m = re.search(r"-\s*\*\*当前\*\*\s*:\s*`([\d.]+)`", text)
    if m:
        schema_version = m.group(1)

    return {
        "themes": themes,
        "variable_classes": variable_classes,
        "factor_structures": factor_structures,
        "schema_version": schema_version,
    }


def _extract_semantics_dict(spec_md: str) -> dict | None:
    """提取 SPEC.md 内 ```yaml ... ``` 代码块中的 semantics 顶层节.

    用 yaml.safe_load_all 兼容 frontmatter 风格 `---` 分隔的 yaml block.
    返回第一个含 `semantics:` 顶层 key 的 dict; 否则 None.
    """
    try:
        import yaml
    except ImportError:
        return None
    blocks = re.findall(r"```yaml\s*\n(.*?)\n```", spec_md, re.DOTALL)
    for block in blocks:
        try:
            docs = list(yaml.safe_load_all(block))
        except yaml.YAMLError:
            continue
        for doc in docs:
            if isinstance(doc, dict) and "semantics" in doc:
                return doc["semantics"] if isinstance(doc["semantics"], dict) else None
    return None


def check_semantics_block(spec_md: str) -> list[tuple[str, str]]:
    """D1 业务语义块校验 (schema 1.0.0 为 WARN, 1.1.0+ 升 FAIL).

    校验项 (全部 WARN, 待 schema 1.1.0 升 FAIL):
      - yaml frontmatter 存在 + 含 `semantics:` 顶层节
      - theme 在受控枚举内
      - variable_classes 至少 1 项 + 每项在受控枚举内
      - factor_structure 在受控枚举内
      - schema_version 与 semantics_vocab 当前版本一致

    matrix_derived 因子可豁免 (中间产物非终态, 不强制语义声明).
    """
    issues: list[tuple[str, str]] = []

    # matrix_derived 豁免
    m_src = re.search(r"\*\*来源类型\*\*\s*[:：]\s*`?([a-z_]+)", spec_md)
    if m_src and m_src.group(1).strip() == "matrix_derived":
        return []

    vocab_path = Path(__file__).resolve().parents[1] / "references" / "semantics_vocab.md"
    vocab = _load_semantics_vocab(vocab_path)

    sem = _extract_semantics_dict(spec_md)
    if sem is None:
        issues.append((
            "WARN",
            "缺 D1 业务语义块 (semantics yaml frontmatter), 见 templates/semantics_block.md "
            "(schema 1.0.0 软警告, 1.1.0+ 升 FAIL)"
        ))
        return issues

    # theme 单选
    theme = sem.get("theme") or ""
    if not theme:
        issues.append(("WARN", "semantics.theme 字段缺失或为空"))
    elif vocab["themes"] and theme not in vocab["themes"]:
        issues.append((
            "WARN",
            f"semantics.theme '{theme}' 不在受控枚举: {sorted(vocab['themes'])}"
        ))

    # variable_classes 多选 ≥ 1
    var_classes = sem.get("variable_classes") or []
    if not isinstance(var_classes, list) or not var_classes:
        issues.append(("WARN", "semantics.variable_classes 必须至少 1 项"))
    elif vocab["variable_classes"]:
        invalid = [v for v in var_classes if v not in vocab["variable_classes"]]
        if invalid:
            issues.append((
                "WARN",
                f"semantics.variable_classes 含非法枚举: {invalid}"
            ))

    # factor_structure 单选
    fs = sem.get("factor_structure") or ""
    if not fs:
        issues.append(("WARN", "semantics.factor_structure 字段缺失或为空"))
    elif vocab["factor_structures"] and fs not in vocab["factor_structures"]:
        issues.append((
            "WARN",
            f"semantics.factor_structure '{fs}' 不在受控枚举: {sorted(vocab['factor_structures'])}"
        ))

    # schema_version 一致性
    schema_ver = str(sem.get("schema_version") or "")
    if vocab["schema_version"] and schema_ver != vocab["schema_version"]:
        issues.append((
            "WARN",
            f"semantics.schema_version='{schema_ver}' 与 semantics_vocab 当前版本 "
            f"'{vocab['schema_version']}' 不一致"
        ))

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
    all_issues.extend(check_matrix_references(spec_md))
    all_issues.extend(check_matrix_derived_declaration(spec_md, spec_path))
    all_issues.extend(check_semantics_block(spec_md))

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
