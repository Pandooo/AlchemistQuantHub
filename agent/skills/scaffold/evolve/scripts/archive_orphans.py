"""archive_orphans — cache / standard 孤儿归档.

默认禁止 rm; 移到 .data/archive/orphans/ 并写 META.json.
"""
from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path


def _archive_one(src: Path, archive_root: Path, kind: str, dry_run: bool) -> Path | None:
    if not src.exists():
        return None
    today = date.today().isoformat()
    dst = archive_root / f"{kind}_{src.name}__{today}"
    if dst.exists():
        i = 2
        while (archive_root / f"{kind}_{src.name}__{today}_{i}").exists():
            i += 1
        dst = archive_root / f"{kind}_{src.name}__{today}_{i}"

    if dry_run:
        print(f"[dry-run] archive: {src} -> {dst}")
        return dst

    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    meta = {
        "source": str(src),
        "archived_at": today,
        "kind": kind,
    }
    (dst / "META.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[OK] archive: {src.name} -> {dst}")
    return dst


def _archive_cache_orphans(repo_root: Path, dry_run: bool, auto_delete_empty: bool) -> int:
    cache_root = repo_root / ".data" / "cache"
    archive_root = repo_root / ".data" / "archive" / "orphans"
    if not cache_root.exists():
        return 0

    # 复用 audit 的逻辑: 复算 known names
    import sys

    audit_scripts = repo_root / "agent" / "skills" / "scaffold" / "audit" / "scripts"
    sys.path.insert(0, str(audit_scripts))
    try:
        from check_cache import _collect_known_names  # type: ignore
    finally:
        sys.path.remove(str(audit_scripts))

    known = _collect_known_names(repo_root)
    archived = 0
    deleted_empty = 0
    for entry in cache_root.iterdir():
        if not entry.is_dir() or entry.name.startswith(("_", ".")):
            continue
        parts = entry.name.split("_", 2)
        if len(parts) < 3:
            _archive_one(entry, archive_root, "cache", dry_run)
            archived += 1
            continue
        _user, module, name = parts
        if (module, name) in known:
            continue
        # 是孤儿
        is_empty = not any(entry.iterdir())
        if is_empty and auto_delete_empty:
            if dry_run:
                print(f"[dry-run] rmdir empty cache: {entry}")
            else:
                entry.rmdir()
                print(f"[OK] rmdir empty cache: {entry.name}")
            deleted_empty += 1
        else:
            _archive_one(entry, archive_root, "cache", dry_run)
            archived += 1

    print(f"[summary] cache 归档: {archived}, 空目录删除: {deleted_empty}")
    return archived


def _archive_standard_orphans(repo_root: Path, dry_run: bool) -> int:
    """暂不实现 — standard 孤儿语义复杂 (引用 research 已删), M2.5 补."""
    print("[TODO] standard 孤儿归档暂不实现")
    return 0


def run(
    repo_root: Path,
    target: str = "cache",
    auto_delete_empty: bool = False,
    dry_run: bool = False,
) -> int:
    if target in ("all", "cache"):
        _archive_cache_orphans(repo_root, dry_run, auto_delete_empty)
    if target in ("all", "standard"):
        _archive_standard_orphans(repo_root, dry_run)
    return 0
