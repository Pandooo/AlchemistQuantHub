#!/usr/bin/env python3
"""scaffold/evolve — 治理后处置 (rebuild-index / archive-orphans / distill).

详见 ../SKILL.md §1-§4.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[5]
SCRIPT_DIR = Path(__file__).resolve().parent


def _import(name: str):
    import importlib.util

    path = SCRIPT_DIR / f"{name}.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def cmd_rebuild_index(args: argparse.Namespace) -> int:
    mod = _import("rebuild_index")
    if mod is None:
        print("[ERROR] rebuild_index.py 未实现", file=sys.stderr)
        return 2
    return mod.run(REPO_ROOT, target=args.target)


def cmd_archive_orphans(args: argparse.Namespace) -> int:
    mod = _import("archive_orphans")
    if mod is None:
        print("[ERROR] archive_orphans.py 未实现", file=sys.stderr)
        return 2
    return mod.run(
        REPO_ROOT,
        target=args.target,
        auto_delete_empty=args.auto_delete_empty_cache,
        dry_run=args.dry_run,
    )


def cmd_distill(args: argparse.Namespace) -> int:
    mod = _import("distill_experience")
    if mod is None:
        print("[ERROR] distill_experience.py 未实现", file=sys.stderr)
        return 2
    return mod.run(REPO_ROOT, topic=args.topic, audit_report=args.audit_report, user=args.user)


def main() -> int:
    p = argparse.ArgumentParser(description="auto-scaffold:evolve — 三 action")
    sub = p.add_subparsers(dest="action", required=True)

    p_rb = sub.add_parser("rebuild-index", help="重建派生索引")
    p_rb.add_argument(
        "--target",
        default="all",
        choices=["all", "factor", "strategy", "matrix", "factor-standard", "strategy-standard"],
    )
    p_rb.set_defaults(func=cmd_rebuild_index)

    p_ar = sub.add_parser("archive-orphans", help="孤儿数据归档")
    p_ar.add_argument("--target", default="cache", choices=["cache", "standard", "all"])
    p_ar.add_argument("--auto-delete-empty-cache", action="store_true")
    p_ar.add_argument("--dry-run", action="store_true")
    p_ar.set_defaults(func=cmd_archive_orphans)

    p_dt = sub.add_parser("distill", help="经验沉淀")
    p_dt.add_argument("--topic", required=True)
    p_dt.add_argument("--audit-report", help="audit 报告 ID 或路径")
    p_dt.add_argument("--user", help="用户名; 默认 git config user.name")
    p_dt.set_defaults(func=cmd_distill)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
