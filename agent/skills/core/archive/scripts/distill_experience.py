"""distill_experience — 沉淀 quant_core 改动经验到 .data/experience/core/."""
from __future__ import annotations

from datetime import date
from pathlib import Path

TEMPLATE = """# quant_core 改动经验: {topic}

**版本**: {old_version} → {new_version}
**日期**: {today}
**align 报告**: {align_report_path}

## 动机
- (待补 — 为什么要改 / 用户痛点 / 上游 bug 反馈)

## 改动
- (待补 — 改了哪些子模块 + 哪些 Public Interfaces + 哪些算法)

## 兼容性影响
- (待补 — 是否破坏向后兼容, 如何写兼容层)

## 验证
- 单测: {tests_passed} passed
- standard 契约: {standard_count} 个包
- cache 复算: {cache_summary}
- interfaces: +{interfaces_added} / -{interfaces_removed}

## 教训
- (待补 — 未来如何避免 / 流程是否需要加强)

## 关联
- align 报告: {align_report_path}
- breaking_changes: {has_breaking}
"""


def run(
    repo_root: Path,
    topic: str,
    align_report: dict | None,
    new_version: str,
) -> int:
    today = date.today().isoformat()
    target_dir = repo_root / ".data" / "experience" / "core"
    target_dir.mkdir(parents=True, exist_ok=True)

    target = target_dir / f"{topic}__{today}.md"
    i = 2
    while target.exists():
        target = target_dir / f"{topic}__{today}_{i}.md"
        i += 1

    checks = (align_report or {}).get("checks", {})
    interfaces = checks.get("interfaces", {})
    target.write_text(
        TEMPLATE.format(
            topic=topic,
            today=today,
            old_version=(align_report or {}).get("core_version_before", "?"),
            new_version=new_version,
            align_report_path=(align_report or {}).get("align_at", "(无)"),
            tests_passed=checks.get("tests", {}).get("passed", "?"),
            standard_count=checks.get("standard", {}).get("tested", "?"),
            cache_summary=checks.get("cache", {}).get("summary", "?"),
            interfaces_added=len(interfaces.get("added", [])),
            interfaces_removed=len(interfaces.get("removed", [])),
            has_breaking=bool(interfaces.get("removed")),
        ),
        encoding="utf-8",
    )
    print(f"[OK] 经验沉淀: {target}")
    return 0
