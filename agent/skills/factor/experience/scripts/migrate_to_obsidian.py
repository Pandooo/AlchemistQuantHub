#!/usr/bin/env python3
"""一次性迁移: 为经验条目增加 Obsidian 兼容元数据。

幂等 — 重复执行不会重复添加。

操作:
  1. 为每条 entries/*.md 的 frontmatter 增加 tags + aliases
  2. 扫描 body 中对其他条目的引用, 转为 [[wiki-link]]
  3. 输出迁移报告
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
EXP_ROOT = ROOT / ".data" / "experience"

PIPELINES = ["auto-factor-replicate", "auto-strategy-replicate", "auto-model", "auto-quant-core", "auto-scaffold", "shared"]


def _parse_frontmatter(text: str) -> tuple[dict, str, str]:
    """返回 (fm_dict, fm_raw, body)。"""
    if not text.startswith("---"):
        return {}, "", text
    end = text.find("---", 3)
    if end < 0:
        return {}, "", text
    fm_raw = text[3:end]
    body = text[end + 3:].lstrip("\n")

    import yaml
    fm = yaml.safe_load(fm_raw) or {}
    return fm, fm_raw, body


def _build_tags(fm: dict) -> list[str]:
    """从 keywords + category 派生 Obsidian tags。"""
    tags = set()
    cat = fm.get("category", "")
    if cat:
        tags.add(cat)
    for kw in fm.get("keywords", []):
        tags.add(str(kw))
    return sorted(tags)


def _build_aliases(fm: dict) -> list[str]:
    tag = fm.get("tag", "")
    return [tag] if tag else []


def _inject_frontmatter_field(fm_raw: str, key: str, value: list[str]) -> str:
    """在 frontmatter YAML 末尾追加一个列表字段 (如果不存在)。"""
    if re.search(rf"^{key}:", fm_raw, re.MULTILINE):
        return fm_raw
    yaml_list = ", ".join(value)
    return fm_raw.rstrip() + f"\n{key}: [{yaml_list}]\n"


def migrate_entry(md_path: Path, all_slugs: set[str]) -> bool:
    """迁移单个条目。返回是否有改动。"""
    text = md_path.read_text(encoding="utf-8")
    fm, fm_raw, body = _parse_frontmatter(text)
    if not fm:
        return False

    changed = False
    new_fm_raw = fm_raw

    # 1. 添加 tags
    tags = _build_tags(fm)
    if tags and "tags:" not in fm_raw:
        new_fm_raw = _inject_frontmatter_field(new_fm_raw, "tags", tags)
        changed = True

    # 2. 添加 aliases
    aliases = _build_aliases(fm)
    if aliases and "aliases:" not in fm_raw:
        new_fm_raw = _inject_frontmatter_field(new_fm_raw, "aliases", aliases)
        changed = True

    # 3. body 中对其他条目 slug 的引用 → [[wiki-link]]
    new_body = body
    for slug in all_slugs:
        if slug == md_path.stem:
            continue
        # 匹配 slug 出现 (不在 [[ ]] 内)
        pattern = re.compile(rf"(?<!\[\[){re.escape(slug)}(?!\]\])")
        if pattern.search(new_body):
            display = slug.replace("_", " ")
            new_body = pattern.sub(f"[[{slug}|{display}]]", new_body)
            changed = True

    if changed:
        md_path.write_text(f"---{new_fm_raw}---\n\n{new_body}", encoding="utf-8")

    return changed


def main():
    all_slugs: set[str] = set()
    entry_files: list[Path] = []

    for pipeline in PIPELINES:
        for user_dir in (EXP_ROOT / pipeline).glob("*/entries"):
            if not user_dir.is_dir():
                continue
            for md in user_dir.glob("*.md"):
                all_slugs.add(md.stem)
                entry_files.append(md)

    migrated = 0
    skipped = 0
    for md in entry_files:
        if migrate_entry(md, all_slugs):
            migrated += 1
            print(f"  migrated: {md.relative_to(EXP_ROOT)}")
        else:
            skipped += 1

    print(f"\n迁移完成: {migrated} 条更新, {skipped} 条无需变更 (共 {len(entry_files)} 条)")


if __name__ == "__main__":
    main()
