#!/usr/bin/env python3
"""auto-quant-core:archive — quant_core 改动收尾.

详见 ../SKILL.md §1-§5.

主入口顺序执行: bump-version → distill → emit-record (M3+ 才真正接入 RunRecord).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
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


def _latest_align_report(repo_root: Path) -> dict | None:
    reports = sorted(
        (repo_root / ".platform" / "scaffold_reports").glob("core_align__*.json")
    )
    if not reports:
        return None
    try:
        return json.loads(reports[-1].read_text(encoding="utf-8"))
    except Exception:
        return None


def _check_archive_allowed(repo_root: Path, force: bool) -> tuple[bool, str]:
    report = _latest_align_report(repo_root)
    if report is None:
        return (False, "无 align 报告 — 必须先跑 /auto-quant-core:align")
    if not report.get("archive_allowed", False):
        if force:
            return (True, "force=True, 强制 archive (危险)")
        return (False, f"align 报告 archive_allowed=false (FAIL {report.get('fail_count')} 项)")
    return (True, "align 报告 archive_allowed=true")


def cmd_main(args: argparse.Namespace) -> int:
    """主入口: 顺序执行三动作."""
    allowed, reason = _check_archive_allowed(REPO_ROOT, args.force)
    print(f"[INFO] archive_allowed: {allowed} — {reason}")
    if not allowed:
        return 2

    bump_mod = _import("bump_version")
    distill_mod = _import("distill_experience")

    if bump_mod is None or distill_mod is None:
        print("[ERROR] bump_version.py / distill_experience.py 未实现", file=sys.stderr)
        return 2

    align_report = _latest_align_report(REPO_ROOT)

    rc = bump_mod.run(REPO_ROOT, bump=args.bump, status=args.status, dry_run=args.dry_run)
    if rc != 0:
        return rc

    if args.dry_run:
        # 计算 next version 用于打印, 不实写 distill / record
        new_version = bump_mod.compute_next(
            bump_mod.read_version(REPO_ROOT), args.bump or "patch", args.status
        )
        print(f"[dry-run] 将 distill 经验 -> .data/experience/core/{args.topic or f'core-{new_version}'}__<date>.md")
        print(f"[dry-run] 将 emit RunRecord -> .platform/run_records/core_{new_version}__<date>.json")
        return 0

    new_version = bump_mod.read_version(REPO_ROOT)
    topic = args.topic or f"core-{new_version}"
    distill_mod.run(REPO_ROOT, topic=topic, align_report=align_report, new_version=new_version)

    # emit-record (M2: 只写本地 JSON, M3+ gateway 接入)
    if not args.dry_run:
        rec_dir = REPO_ROOT / ".platform" / "run_records"
        rec_dir.mkdir(parents=True, exist_ok=True)
        rec_path = rec_dir / f"core_{new_version}__{date.today().isoformat()}.json"
        rec = {
            "run_id": f"core_{new_version}__{datetime.now().isoformat(timespec='seconds')}",
            "kind": "core_archive",
            "core_version_after": new_version,
            "align_report_id": align_report.get("align_at") if align_report else None,
            "topic": topic,
        }
        rec_path.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[OK] RunRecord (本地, M3+ gateway 启用后接入): {rec_path}")

    return 0


def cmd_bump_only(args: argparse.Namespace) -> int:
    bump_mod = _import("bump_version")
    if bump_mod is None:
        print("[ERROR] bump_version.py 未实现", file=sys.stderr)
        return 2
    return bump_mod.run(REPO_ROOT, bump=args.bump, status=args.status, dry_run=args.dry_run)


def cmd_distill_only(args: argparse.Namespace) -> int:
    distill_mod = _import("distill_experience")
    if distill_mod is None:
        print("[ERROR] distill_experience.py 未实现", file=sys.stderr)
        return 2
    align_report = _latest_align_report(REPO_ROOT)
    return distill_mod.run(
        REPO_ROOT,
        topic=args.topic,
        align_report=align_report,
        new_version=args.version or "?",
    )


def main() -> int:
    p = argparse.ArgumentParser(description="auto-quant-core:archive — bump version + distill")
    sub = p.add_subparsers(dest="action")

    p.add_argument("--bump", choices=["major", "minor", "patch"])
    p.add_argument("--status", choices=["alpha", "beta", "stable"])
    p.add_argument("--topic")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true", help="跳过 align 检查 (慎用)")
    p.set_defaults(func=cmd_main)

    p_bump = sub.add_parser("bump-version", help="仅 bump version")
    p_bump.add_argument("--bump", required=True, choices=["major", "minor", "patch"])
    p_bump.add_argument("--status", choices=["alpha", "beta", "stable"])
    p_bump.add_argument("--dry-run", action="store_true")
    p_bump.set_defaults(func=cmd_bump_only)

    p_dt = sub.add_parser("distill", help="仅经验沉淀")
    p_dt.add_argument("--topic", required=True)
    p_dt.add_argument("--version")
    p_dt.set_defaults(func=cmd_distill_only)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
