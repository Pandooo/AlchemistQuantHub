#!/usr/bin/env python3
"""validate_physics_spec.py — 物理因子 SPEC.md 合规校验

扩展 spec/scripts/validate_spec.py, 增加物理因子特有的校验项:
  1. 物理因子 header 扩展字段 (来源类型/物理分支/模型假设/频率退化预检/arXiv ID)
  2. THEORY.md 伴生文件存在性
  3. 来源类型 ↔ arXiv ID 一致性
  4. FDP 结论合法性
  5. 物理分支合法枚举
  6. SPEC 金融映射表 (§1.2) 存在性

用法:
    .venv/bin/python3 agent/skills/factor/physics-extract/scripts/validate_physics_spec.py \\
        factor/research/{user}/{name}/SPEC.md \\
        [--strict]

退出码: 0=PASS / 1=SPEC 路径错 / 2=FAIL / 3=PASS_WITH_WARN
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

# ── 物理因子扩展 header 字段 ──────────────────────────────
PHYSICS_HEADER_FIELDS = (
    "来源类型",
    "物理分支",
    "模型假设",
    "频率退化预检",
)
VALID_ORIGIN_TYPES = {"physics_paper", "physics_theory"}
VALID_PHYSICS_BRANCHES = {
    "stochastic_process",
    "thermodynamics",
    "wave_equation",
    "fractal",
    "information_theory",
    "other",
}
VALID_FDP_VERDICTS = {"PASS", "WARN", "FAIL"}


def extract_physics_header(spec_md: str) -> dict[str, str]:
    """从 SPEC header 提取物理因子扩展字段."""
    fields: dict[str, str] = {}
    pat = re.compile(
        r"^\s*>?\s*-\s*\*\*(?P<field>[^*]+)\*\*\s*:\s*`?(?P<value>[^`\n]+?)`?\s*(?:←.*)?$",
        re.MULTILINE,
    )
    for m in pat.finditer(spec_md):
        field = m.group("field").strip()
        value = m.group("value").strip().strip("`")
        if field in PHYSICS_HEADER_FIELDS or field == "arXiv ID":
            fields[field] = value
    return fields


def check_physics_header(spec_md: str) -> list[tuple[str, str]]:
    """校验物理因子扩展 header 字段完整性与合法性."""
    issues: list[tuple[str, str]] = []
    ph = extract_physics_header(spec_md)

    for f in PHYSICS_HEADER_FIELDS:
        if f not in ph or not ph[f]:
            issues.append(("FAIL", f"物理因子 header 缺失必填字段: **{f}**"))

    origin = ph.get("来源类型", "")
    if origin and origin not in VALID_ORIGIN_TYPES:
        issues.append(("FAIL", f"来源类型 `{origin}` 不在合法枚举 {VALID_ORIGIN_TYPES}"))

    branch = ph.get("物理分支", "")
    if branch and branch not in VALID_PHYSICS_BRANCHES:
        issues.append(("WARN", f"物理分支 `{branch}` 不在标准枚举 {VALID_PHYSICS_BRANCHES}, 已用 other?"))

    fdp = ph.get("频率退化预检", "")
    if fdp:
        verdict = fdp.split()[0].upper() if fdp else ""
        if verdict not in VALID_FDP_VERDICTS:
            issues.append(("FAIL", f"频率退化预检结论 `{fdp}` 不含合法判定 (PASS/WARN/FAIL)"))
    return issues


def check_origin_arxiv_consistency(spec_md: str) -> list[tuple[str, str]]:
    """来源类型 = physics_paper 时必须有 arXiv ID; physics_theory 时可选."""
    issues: list[tuple[str, str]] = []
    ph = extract_physics_header(spec_md)
    origin = ph.get("来源类型", "")
    arxiv = ph.get("arXiv ID", "")

    if origin == "physics_paper" and not arxiv:
        issues.append(("FAIL", "来源类型 = physics_paper 但缺少 arXiv ID"))
    if origin == "physics_theory" and arxiv:
        issues.append(("WARN", "来源类型 = physics_theory 但声明了 arXiv ID — 确认是否应改为 physics_paper"))
    return issues


def check_theory_md(spec_path: Path) -> list[tuple[str, str]]:
    """THEORY.md 必须与 SPEC.md 同目录存在."""
    issues: list[tuple[str, str]] = []
    theory_path = spec_path.parent / "THEORY.md"
    if not theory_path.exists():
        issues.append(("FAIL", f"THEORY.md 不存在 ({theory_path.relative_to(ROOT)})"))
    else:
        content = theory_path.read_text(encoding="utf-8")
        if len(content.strip()) < 100:
            issues.append(("WARN", "THEORY.md 内容过短 (< 100 字符), 可能只是占位符"))
        sections = ["物理推导", "参数映射", "模型局限"]
        for s in sections:
            if s not in content:
                issues.append(("WARN", f"THEORY.md 缺少建议章节: {s}"))
    return issues


def check_financial_mapping(spec_md: str) -> list[tuple[str, str]]:
    """检查 SPEC 中是否有金融映射表 (物理量→金融时序)."""
    issues: list[tuple[str, str]] = []
    mapping_patterns = [
        r"[物理量|映射|mapping].*[金融|matrix|数据源]",
        r"\|\s*物理量\s*\|",
        r"\|\s*粒子|温度|熵|分形|波动\s*\|",
    ]
    found = any(re.search(p, spec_md, re.IGNORECASE) for p in mapping_patterns)
    if not found:
        issues.append(("WARN", "SPEC 中未发现物理量→金融时序映射表 (建议在 §4 或附录添加)"))
    return issues


def run_base_validation(spec_path: Path, strict: bool) -> int:
    """调用基线 validate_spec.py 做基础结构校验."""
    base_script = ROOT / "agent/skills/factor/spec/scripts/validate_spec.py"
    if not base_script.exists():
        print("⚠️  基线 validate_spec.py 不存在, 跳过基础校验", file=sys.stderr)
        return 0
    cmd = [str(ROOT / ".venv/bin/python3"), str(base_script), str(spec_path)]
    if strict:
        cmd.append("--strict")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="物理因子 SPEC.md 合规校验")
    parser.add_argument("spec_path", type=Path, help="SPEC.md 路径")
    parser.add_argument("--strict", action="store_true", help="WARN 也算失败")
    parser.add_argument("--skip-base", action="store_true", help="跳过基线校验")
    args = parser.parse_args()

    spec_path = (ROOT / args.spec_path) if not args.spec_path.is_absolute() else args.spec_path
    if not spec_path.exists():
        print(f"❌ SPEC 不存在: {spec_path}", file=sys.stderr)
        return 1

    spec_md = spec_path.read_text(encoding="utf-8")

    # ── 基线校验 ──
    if not args.skip_base:
        base_rc = run_base_validation(spec_path, args.strict)
        if base_rc == 2:
            print("\n❌ 基线校验 FAIL, 物理扩展校验中止", file=sys.stderr)
            return 2

    # ── 物理扩展校验 ──
    all_issues: list[tuple[str, str]] = []
    all_issues.extend(check_physics_header(spec_md))
    all_issues.extend(check_origin_arxiv_consistency(spec_md))
    all_issues.extend(check_theory_md(spec_path))
    all_issues.extend(check_financial_mapping(spec_md))

    fails = [msg for level, msg in all_issues if level == "FAIL"]
    warns = [msg for level, msg in all_issues if level == "WARN"]

    print("\n── 物理因子扩展校验 ──")
    if not all_issues:
        print("✅ 全部通过")
        return 0

    for level, msg in all_issues:
        icon = "❌" if level == "FAIL" else "⚠️"
        print(f"  {icon} [{level}] {msg}")

    if fails:
        print(f"\n❌ FAIL ({len(fails)} 项)")
        return 2
    if warns and args.strict:
        print(f"\n❌ STRICT 模式: {len(warns)} 个 WARN 视为 FAIL")
        return 2
    print(f"\n⚠️ PASS_WITH_WARN ({len(warns)} 个警告)")
    return 3


if __name__ == "__main__":
    sys.exit(main())
