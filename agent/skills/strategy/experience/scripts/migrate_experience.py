#!/usr/bin/env python3
"""一次性迁移: EXPERIENCE.md → 三级用户隔离结构。

将现有扁平的 EXPERIENCE.md 拆分为:
  .experience/{user}/entries/{tag_slug}.md     — 单条经验详情
  .experience/{user}/SUMMARY.md                — 用户经验概要 + 条目索引
  .experience/INDEX.md                         — 团队总索引

同时将旧版笔记目录迁移:
  .experience/experience_notes/{strategy}/  → .experience/{user}/strategies/{strategy}_
  .experience/notes/{user}/{strategy}/      → .experience/{user}/strategies/{strategy}_

迁移完成后保留原文件为 EXPERIENCE.md.legacy。
"""

from __future__ import annotations

import argparse
import re
import shutil
from collections import defaultdict
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[5]
EXP_DIR = ROOT / ".data" / "experience"
MASTER_PATH = EXP_DIR / "EXPERIENCE.md"
OLD_NOTES_1 = EXP_DIR / "experience_notes"  # bootstrap 脚本旧路径
OLD_NOTES_2 = EXP_DIR / "notes"  # SKILL.md 文档路径

DEFAULT_USER = "panyue"

# ---------- 解析 ----------

CATEGORY_HEADERS = {"成功经验", "失败经验", "理论经验"}
ENTRY_RE = re.compile(r"^### \[(.+?)\]\s+(.+)$")


def slugify(tag: str) -> str:
    """将中文标签转为文件名安全的 slug。"""
    # 保留字母数字和中文，其余替换为下划线
    slug = re.sub(r"[^\w\u4e00-\u9fff]", "_", tag)
    return slug.strip("_").lower()


def parse_experience_md(path: Path) -> list[dict]:
    """解析 EXPERIENCE.md，返回条目列表。"""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    entries: list[dict] = []
    current_category: str | None = None
    current_entry: dict | None = None

    for line in lines:
        stripped = line.strip()

        # 检测类别标题 (## 成功经验 / ## 失败经验 / ## 理论经验)
        if stripped.startswith("## ") and stripped[3:] in CATEGORY_HEADERS:
            current_category = stripped[3:]
            if current_entry:
                entries.append(current_entry)
                current_entry = None
            continue

        # 跳过维护原则等非经验内容
        if current_category is None:
            continue

        # 检测条目标题 (### [标签] 结论)
        m = ENTRY_RE.match(stripped)
        if m:
            if current_entry:
                entries.append(current_entry)
            tag = m.group(1)
            title = m.group(2)
            current_entry = {
                "tag": tag,
                "title": title,
                "category": current_category,
                "contributor": DEFAULT_USER,
                "source_strategies": [],
                "body_lines": [],
            }
            continue

        # 积累条目正文
        if current_entry is not None:
            current_entry["body_lines"].append(line)

            # 提取贡献者
            if stripped.startswith("- 贡献者:") or stripped.startswith("- 贡献者："):
                contributor = stripped.split(":", 1)[-1].split("：", 1)[-1].strip()
                if contributor:
                    current_entry["contributor"] = contributor

            # 提取来源策略
            if stripped.startswith("- 来源策略:") or stripped.startswith("- 来源策略："):
                src = stripped.split(":", 1)[-1].split("：", 1)[-1].strip()
                current_entry["source_strategies"].append(src)

    if current_entry:
        entries.append(current_entry)

    return entries


# ---------- 生成 ----------

def build_entry_md(entry: dict) -> str:
    """生成单条经验的 markdown 内容。"""
    body = "\n".join(entry["body_lines"]).strip()
    keywords = entry["tag"]
    sources = ", ".join(entry["source_strategies"]) if entry["source_strategies"] else "未知"

    return f"""---
tag: "{entry['tag']}"
category: {entry['category']}
contributor: {entry['contributor']}
sources: "{sources}"
keywords: [{keywords}]
---

# [{entry['tag']}] {entry['title']}

{body}
"""


def build_summary_md(user: str, entries: list[dict]) -> str:
    """生成用户 SUMMARY.md。"""
    now = datetime.now().strftime("%Y-%m-%d")
    success = [e for e in entries if e["category"] == "成功经验"]
    failure = [e for e in entries if e["category"] == "失败经验"]
    theory = [e for e in entries if e["category"] == "理论经验"]

    lines = [
        "---",
        f"user: {user}",
        f"total: {len(entries)}",
        f"success: {len(success)}",
        f"failure: {len(failure)}",
        f"theory: {len(theory)}",
        f"last_updated: {now}",
        "---",
        "",
        f"# {user} — 经验概要",
        "",
        f"> 共 {len(entries)} 条经验 | 成功 {len(success)} | 失败 {len(failure)} | 理论 {len(theory)}",
        "",
        "## 条目索引",
        "",
        "| 标签 | 类别 | 来源策略 | 文件 |",
        "|------|------|---------|------|",
    ]

    for e in entries:
        slug = slugify(e["tag"])
        sources = ", ".join(e["source_strategies"])[:40] if e["source_strategies"] else "—"
        lines.append(f"| [{e['tag']}] {e['title'][:30]} | {e['category']} | {sources} | [entries/{slug}.md](entries/{slug}.md) |")

    lines.append("")
    return "\n".join(lines)


def build_index_md(user_stats: dict[str, dict]) -> str:
    """生成团队 INDEX.md。"""
    now = datetime.now().strftime("%Y-%m-%d")
    total = sum(s["total"] for s in user_stats.values())

    lines = [
        "# 经验库索引",
        "",
        f"> 团队共 {total} 条经验 | 最后更新: {now}",
        "",
        "| 用户 | 总数 | 成功 | 失败 | 理论 | 概要 |",
        "|------|------|------|------|------|------|",
    ]

    for user, stats in sorted(user_stats.items()):
        lines.append(
            f"| {user} | {stats['total']} | {stats['success']} | {stats['failure']} | {stats['theory']} | [{user}/SUMMARY.md]({user}/SUMMARY.md) |"
        )

    lines.append("")
    return "\n".join(lines)


# ---------- 笔记迁移 ----------

def migrate_notes(user: str, dry_run: bool) -> list[str]:
    """迁移旧版笔记到新结构。"""
    target_dir = EXP_DIR / user / "strategies"
    moved: list[str] = []

    for old_root in [OLD_NOTES_1, OLD_NOTES_2]:
        if not old_root.exists():
            continue

        if old_root == OLD_NOTES_2:
            # notes/{user}/{strategy}/{version}.md → {user}/strategies/{strategy}_{version}.md
            user_dir = old_root / user
            if not user_dir.exists():
                continue
            for strategy_dir in sorted(user_dir.iterdir()):
                if not strategy_dir.is_dir():
                    continue
                for note in sorted(strategy_dir.glob("*.md")):
                    version = note.stem
                    new_name = f"{strategy_dir.name}_{version}.md"
                    new_path = target_dir / new_name
                    if dry_run:
                        print(f"  [DRY] {note} → {new_path}")
                    else:
                        target_dir.mkdir(parents=True, exist_ok=True)
                        if not new_path.exists():
                            shutil.copy2(note, new_path)
                    moved.append(str(new_path))
        else:
            # experience_notes/{strategy}/{version}.md → {user}/strategies/{strategy}_{version}.md
            for strategy_dir in sorted(old_root.iterdir()):
                if not strategy_dir.is_dir():
                    continue
                for note in sorted(strategy_dir.glob("*.md")):
                    version = note.stem
                    new_name = f"{strategy_dir.name}_{version}.md"
                    new_path = target_dir / new_name
                    if dry_run:
                        print(f"  [DRY] {note} → {new_path}")
                    else:
                        target_dir.mkdir(parents=True, exist_ok=True)
                        if not new_path.exists():
                            shutil.copy2(note, new_path)
                    moved.append(str(new_path))

    return moved


# ---------- 主流程 ----------

def main() -> int:
    parser = argparse.ArgumentParser(description="迁移 EXPERIENCE.md → 三级用户隔离结构")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不执行")
    parser.add_argument("--default-user", default=DEFAULT_USER, help="无贡献者标注时的默认用户")
    args = parser.parse_args()

    dry_run = args.dry_run
    default_user = args.default_user

    # 1. 解析 EXPERIENCE.md
    if not MASTER_PATH.exists():
        print(f"ERROR: {MASTER_PATH} 不存在")
        return 1

    entries = parse_experience_md(MASTER_PATH)
    print(f"解析完成: {len(entries)} 条经验")

    # 2. 按用户分组
    user_entries: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        user = e.get("contributor", default_user) or default_user
        user_entries[user].append(e)

    # 3. 为每个用户生成 entries/ 和 SUMMARY.md
    user_stats: dict[str, dict] = {}
    for user, ents in user_entries.items():
        entries_dir = EXP_DIR / user / "entries"
        stats = {
            "total": len(ents),
            "success": len([e for e in ents if e["category"] == "成功经验"]),
            "failure": len([e for e in ents if e["category"] == "失败经验"]),
            "theory": len([e for e in ents if e["category"] == "理论经验"]),
        }
        user_stats[user] = stats

        if dry_run:
            print(f"\n[DRY] 用户 {user}: {stats}")
            for e in ents:
                slug = slugify(e["tag"])
                print(f"  [DRY] entries/{slug}.md — [{e['tag']}] {e['title'][:40]}")
            continue

        entries_dir.mkdir(parents=True, exist_ok=True)

        # 写入 entries
        slug_counter: dict[str, int] = defaultdict(int)
        for e in ents:
            slug = slugify(e["tag"])
            slug_counter[slug] += 1
            if slug_counter[slug] > 1:
                slug = f"{slug}_{slug_counter[slug]}"
            entry_path = entries_dir / f"{slug}.md"
            entry_path.write_text(build_entry_md(e), encoding="utf-8")

        # 写入 SUMMARY.md
        summary_path = EXP_DIR / user / "SUMMARY.md"
        summary_path.write_text(build_summary_md(user, ents), encoding="utf-8")
        print(f"用户 {user}: {stats['total']} 条 → {entries_dir}")

    # 4. 生成 INDEX.md
    index_content = build_index_md(user_stats)
    if dry_run:
        print(f"\n[DRY] INDEX.md 包含 {len(user_stats)} 个用户")
    else:
        (EXP_DIR / "INDEX.md").write_text(index_content, encoding="utf-8")
        print(f"INDEX.md 已生成 ({len(user_stats)} 个用户)")

    # 5. 迁移笔记
    for user in user_entries:
        moved = migrate_notes(user, dry_run)
        if moved:
            print(f"笔记迁移 ({user}): {len(moved)} 个文件")

    # 6. 重命名原文件
    if not dry_run:
        legacy_path = MASTER_PATH.with_suffix(".md.legacy")
        if not legacy_path.exists():
            MASTER_PATH.rename(legacy_path)
            print(f"EXPERIENCE.md → EXPERIENCE.md.legacy")
        else:
            print("EXPERIENCE.md.legacy 已存在，保留原文件")

    # 7. 初始化 citations.jsonl
    citations_path = EXP_DIR / "citations.jsonl"
    if not citations_path.exists() and not dry_run:
        citations_path.touch()
        print("citations.jsonl 已创建")

    print("\n迁移完成！")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())