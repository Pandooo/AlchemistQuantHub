"""check_skills — agent/skills/ 下每个 skill 都有 SKILL.md + frontmatter 必填字段."""
from __future__ import annotations

from pathlib import Path

REQUIRED_FIELDS = {"name", "description", "argument-hint", "allowed-tools"}
RECOMMENDED_FIELDS = {"phase", "depends-on", "produces"}

VALID_DOMAINS = {"core", "data", "factor", "strategy", "model", "compute", "web", "scaffold", "literature", "handoff"}


def _parse_frontmatter(text: str) -> dict | None:
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    if end < 0:
        return None
    fm_text = text[4:end]
    fm: dict = {}
    for line in fm_text.splitlines():
        if ":" in line and not line.startswith(("#", "  ", "-")):
            key = line.split(":", 1)[0].strip()
            if key:
                fm[key] = True
    return fm


def run(repo_root: Path) -> dict:
    skills_root = repo_root / "agent" / "skills"
    if not skills_root.exists():
        return {"status": "FAIL", "reason": "agent/skills/ 不存在"}

    violations: list[str] = []
    warnings: list[str] = []
    skill_count = 0

    for domain_dir in sorted(skills_root.iterdir()):
        if not domain_dir.is_dir() or domain_dir.name.startswith("."):
            continue
        if domain_dir.name not in VALID_DOMAINS:
            violations.append(f"非法 domain: {domain_dir.name}")
            continue
        for skill_dir in sorted(domain_dir.iterdir()):
            if not skill_dir.is_dir():
                continue
            if skill_dir.name.startswith(".") or skill_dir.name.startswith("__"):
                continue
            # 含 __init__.py 视为 Python 共享 lib, 不是 skill (常见于 shared/)
            if (skill_dir / "__init__.py").exists():
                continue
            skill_count += 1
            skill_md = skill_dir / "SKILL.md"
            if not skill_md.exists():
                violations.append(f"{skill_dir.relative_to(repo_root)}/SKILL.md 缺失")
                continue
            text = skill_md.read_text(encoding="utf-8", errors="ignore")
            fm = _parse_frontmatter(text)
            if fm is None:
                violations.append(f"{skill_md.relative_to(repo_root)} 无 frontmatter")
                continue
            missing_required = REQUIRED_FIELDS - fm.keys()
            if missing_required:
                violations.append(
                    f"{skill_md.relative_to(repo_root)} 缺必填字段: {sorted(missing_required)}"
                )
            missing_recommended = RECOMMENDED_FIELDS - fm.keys()
            if missing_recommended:
                warnings.append(
                    f"{skill_md.relative_to(repo_root)} 缺建议字段: {sorted(missing_recommended)}"
                )

    return {
        "status": "PASS" if not violations else "FAIL",
        "violations": violations,
        "warnings": warnings,
        "skill_count": skill_count,
    }
