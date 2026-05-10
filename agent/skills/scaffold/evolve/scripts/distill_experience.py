"""distill_experience — 把本轮治理动作沉淀为 .data/experience/scaffold/<topic>__<date>.md."""
from __future__ import annotations

from datetime import date
from pathlib import Path

TEMPLATE = """# 治理经验: {topic}

**日期**: {today}
**触发**: {audit_report}

## 现象
- (待补 — 发现的偏差/异常)

## 根因
- (待补 — 为什么会出现)

## 处置
- (待补 — 执行了什么 evolve 动作)

## 教训
- (待补 — 未来如何避免 / 检查项是否需要加强)

## 关联
- audit 报告: {audit_report}
- 影响范围: (待补 — 涉及的模块/文件清单)
"""


def run(repo_root: Path, topic: str, audit_report: str | None = None) -> int:
    today = date.today().isoformat()
    target_dir = repo_root / ".data" / "experience" / "scaffold"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{topic}__{today}.md"
    i = 2
    while target.exists():
        target = target_dir / f"{topic}__{today}_{i}.md"
        i += 1
    target.write_text(
        TEMPLATE.format(
            topic=topic,
            today=today,
            audit_report=audit_report or "(未指定)",
        ),
        encoding="utf-8",
    )
    print(f"[OK] 经验沉淀: {target}")
    return 0
