"""distill_experience — 把本轮治理动作沉淀为 .data/experience/auto-scaffold/<user>/entries/<topic>__<date>.md."""
from __future__ import annotations

import os
import subprocess
from datetime import date
from pathlib import Path

TEMPLATE = """# 治理经验: {topic}

> 导航: [[../SUMMARY|← auto-scaffold / {user} 摘要]] · [[../../../INDEX|经验总索引]]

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


def _detect_user(repo_root: Path) -> str:
    try:
        return subprocess.check_output(
            ["git", "config", "user.name"], text=True, cwd=repo_root
        ).strip()
    except Exception:
        return os.environ.get("USER", "unknown")


def run(repo_root: Path, topic: str, audit_report: str | None = None, user: str | None = None) -> int:
    today = date.today().isoformat()
    user = user or _detect_user(repo_root)
    base_dir = repo_root / ".data" / "experience" / "auto-scaffold" / user
    target_dir = base_dir / "entries"
    target_dir.mkdir(parents=True, exist_ok=True)
    (base_dir / "events").mkdir(parents=True, exist_ok=True)
    summary = base_dir / "SUMMARY.md"
    if not summary.exists():
        summary.write_text(
            f"---\npipeline: auto-scaffold\ndomain: scaffold\nuser: {user}\n"
            "total: 0\nsuccess: 0\nfailure: 0\ntheory: 0\nlast_updated: null\n---\n\n"
            f"# {user} / auto-scaffold 经验池 — 摘要\n\n"
            "> 导航: [[../../INDEX|← 经验总索引]]\n\n"
            "| # | tag | category | 来源 | 文件 |\n|---|---|---|---|---|\n",
            encoding="utf-8",
        )
    target = target_dir / f"{topic}__{today}.md"
    i = 2
    while target.exists():
        target = target_dir / f"{topic}__{today}_{i}.md"
        i += 1
    target.write_text(
        TEMPLATE.format(
            topic=topic,
            user=user,
            today=today,
            audit_report=audit_report or "(未指定)",
        ),
        encoding="utf-8",
    )
    print(f"[OK] 经验沉淀: {target}")
    return 0
