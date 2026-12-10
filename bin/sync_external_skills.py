#!/usr/bin/env python3
"""统一管理外部独立维护的原子化 Skills（声明于 config/external_skills.yaml）。

这些 skill 目录已从主仓 Git 追踪移除并写入 .gitignore，各自作为独立 Git 仓库链接到远端源。

用法：
  .venv/bin/python3 bin/sync_external_skills.py status
  .venv/bin/python3 bin/sync_external_skills.py sync [--branch main]
  .venv/bin/python3 bin/sync_external_skills.py fetch [--ff-main]
  .venv/bin/python3 bin/sync_external_skills.py diff-main
  .venv/bin/python3 bin/sync_external_skills.py push --branch <user>/develop [--dry-run]
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "config" / "external_skills.yaml"


def _load_manifest() -> dict[str, Any]:
    if not MANIFEST.is_file():
        raise SystemExit(f"清单不存在: {MANIFEST}")
    try:
        import yaml  # type: ignore[import-not-found]
    except ImportError as exc:
        raise SystemExit("缺少 PyYAML，请使用 .venv/bin/python3 执行本脚本") from exc
    data = yaml.safe_load(MANIFEST.read_text(encoding="utf-8")) or {}
    if not isinstance(data.get("skills"), list):
        raise SystemExit(f"清单格式错误（缺少 skills 列表）: {MANIFEST}")
    return data


def _git(repo_dir: Path, *args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed in {repo_dir}:\n{proc.stdout}\n{proc.stderr}")
    return proc


def _short_sha(repo_dir: Path, ref: str) -> str:
    proc = _git(repo_dir, "rev-parse", "--short", ref)
    return proc.stdout.strip() if proc.returncode == 0 else "-"


def _ahead_behind(repo_dir: Path, left: str, right: str) -> tuple[int, int] | None:
    proc = _git(repo_dir, "rev-list", "--left-right", "--count", f"{left}...{right}")
    if proc.returncode != 0:
        return None
    parts = proc.stdout.strip().split()
    if len(parts) != 2:
        return None
    return int(parts[0]), int(parts[1])


def cmd_status(skills: list[dict[str, Any]]) -> int:
    print(f"{'Skill':20s} {'Branch':18s} {'HEAD':9s} {'main':9s} {'origin/main':11s} {'vs main':10s} {'Tree':8s} Path")
    print("-" * 118)
    missing = 0
    for item in skills:
        name = str(item["name"])
        rel = str(item["path"])
        remote_branch = str(item.get("remote_branch") or "main")
        repo_dir = ROOT / rel
        if not (repo_dir / ".git").exists():
            missing += 1
            state = "MISSING" if not repo_dir.exists() else "NON_GIT"
            print(f"{name:20s} {'-':18s} {'-':9s} {'-':9s} {'-':11s} {'-':10s} {state:8s} {rel}")
            continue
        branch = _git(repo_dir, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or "-"
        head_sha = _short_sha(repo_dir, "HEAD")
        main_sha = _short_sha(repo_dir, remote_branch)
        om_sha = _short_sha(repo_dir, f"origin/{remote_branch}")
        ab = _ahead_behind(repo_dir, remote_branch, "HEAD")
        vs_main = f"+{ab[1]}/-{ab[0]}" if ab is not None else "-"
        dirty = bool(_git(repo_dir, "status", "--porcelain").stdout.strip())
        tree = "DIRTY" if dirty else "clean"
        print(f"{name:20s} {branch:18s} {head_sha:9s} {main_sha:9s} {om_sha:11s} {vs_main:10s} {tree:8s} {rel}")
    return 1 if missing else 0


def cmd_sync(skills: list[dict[str, Any]], *, branch: str) -> int:
    use_gh = shutil.which("gh") is not None
    failures = 0
    for item in skills:
        name = str(item["name"])
        rel = str(item["path"])
        repo = str(item["repo"])
        url = str(item["url"])
        remote_branch = str(item.get("remote_branch") or "main")
        repo_dir = ROOT / rel

        if (repo_dir / ".git").exists():
            r = _git(repo_dir, "fetch", "origin")
            if r.returncode != 0:
                print(f"[FAIL] fetch {name}: {r.stderr.strip()}")
                failures += 1
            else:
                print(f"[FETCH] {name:20s} ({rel})")
            continue

        if repo_dir.exists() and any(repo_dir.iterdir()):
            print(f"[SKIP] {name}: 目录已存在但不是 Git 仓库，请先人工备份/确认: {rel}")
            failures += 1
            continue

        repo_dir.parent.mkdir(parents=True, exist_ok=True)
        clone_cmd = (
            ["gh", "repo", "clone", repo, str(repo_dir)]
            if use_gh
            else ["git", "clone", url, str(repo_dir)]
        )
        r = subprocess.run(clone_cmd, capture_output=True, text=True)
        if r.returncode != 0:
            print(f"[FAIL] clone {name}: {r.stderr.strip()}")
            failures += 1
            continue
        if branch and branch != remote_branch:
            _git(repo_dir, "checkout", "-B", branch, f"origin/{remote_branch}")
        print(f"[CLONE] {name:20s} -> {rel}")
    return 1 if failures else 0


def cmd_fetch(skills: list[dict[str, Any]], *, ff_main: bool) -> int:
    failures = 0
    for item in skills:
        name = str(item["name"])
        rel = str(item["path"])
        remote_branch = str(item.get("remote_branch") or "main")
        repo_dir = ROOT / rel
        if not (repo_dir / ".git").exists():
            print(f"[MISSING] {name}: {rel}")
            failures += 1
            continue
        r = _git(repo_dir, "fetch", "origin")
        if r.returncode != 0:
            print(f"[FAIL] {name}: {r.stderr.strip()}")
            failures += 1
            continue
        if ff_main:
            cur = _git(repo_dir, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
            if cur == remote_branch:
                m = _git(repo_dir, "merge", "--ff-only", f"origin/{remote_branch}")
                if m.returncode != 0:
                    print(f"[WARN] {name}: 无法 fast-forward 当前 {remote_branch}: {m.stderr.strip()}")
            else:
                _git(repo_dir, "fetch", "origin", f"{remote_branch}:{remote_branch}")
        ab = _ahead_behind(repo_dir, f"origin/{remote_branch}", "HEAD")
        info = f"HEAD vs origin/{remote_branch}: +{ab[1]}/-{ab[0]}" if ab else ""
        print(f"[OK] {name:20s} {info}")
    return 1 if failures else 0


def cmd_diff_main(skills: list[dict[str, Any]]) -> int:
    for item in skills:
        name = str(item["name"])
        rel = str(item["path"])
        remote_branch = str(item.get("remote_branch") or "main")
        repo_dir = ROOT / rel
        if not (repo_dir / ".git").exists():
            print(f"=== {name} (MISSING) ===")
            continue
        branch = _git(repo_dir, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        stat = _git(repo_dir, "diff", "--stat", f"{remote_branch}..HEAD").stdout.strip()
        print(f"=== {name} ({branch} vs {remote_branch}) ===")
        print(stat or "  (no diff)")
    return 0


def cmd_push(skills: list[dict[str, Any]], *, branch: str, dry_run: bool) -> int:
    failures = 0
    for item in skills:
        name = str(item["name"])
        rel = str(item["path"])
        repo_dir = ROOT / rel
        if not (repo_dir / ".git").exists():
            print(f"[MISSING] {name}: {rel}")
            failures += 1
            continue
        check_ref = _git(repo_dir, "show-ref", "--verify", f"refs/heads/{branch}")
        if check_ref.returncode != 0:
            print(f"[SKIP] {name}: 本地不存在分支 {branch}")
            continue
        args = ["push", "-u", "origin", branch]
        if dry_run:
            args.insert(1, "--dry-run")
        r = _git(repo_dir, *args)
        if r.returncode != 0:
            print(f"[FAIL] {name}: {(r.stderr or r.stdout).strip()}")
            failures += 1
        else:
            tag = "DRY-RUN OK" if dry_run else "PUSHED"
            print(f"[{tag}] {name:20s} -> origin/{branch}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="管理外部独立维护的原子化 Skills")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="查看全部外部 skill 仓库分支、commit 与工作区状态")

    p_sync = sub.add_parser("sync", help="缺失则 clone、已存在则 fetch")
    p_sync.add_argument("--branch", default="main", help="新 clone 后检出的分支名（默认 main）")

    p_fetch = sub.add_parser("fetch", help="拉取全部外部 skill 仓库的最新 origin 变更")
    p_fetch.add_argument("--ff-main", action="store_true", help="顺便 fast-forward 本地 main 至 origin/main")

    sub.add_parser("diff-main", help="对比各外部 skill 当前分支相对 main 的变更摘要")

    p_push = sub.add_parser("push", help="推送指定本地分支至各外部 skill 远端仓库")
    p_push.add_argument("--branch", required=True, help="待推送的本地分支名（如 <user>/develop）")
    p_push.add_argument("--dry-run", action="store_true", help="仅预演推送，不实际写入远端")

    args = parser.parse_args()
    manifest = _load_manifest()
    skills: list[dict[str, Any]] = manifest["skills"]

    if args.cmd == "status":
        return cmd_status(skills)
    if args.cmd == "sync":
        return cmd_sync(skills, branch=args.branch)
    if args.cmd == "fetch":
        return cmd_fetch(skills, ff_main=args.ff_main)
    if args.cmd == "diff-main":
        return cmd_diff_main(skills)
    if args.cmd == "push":
        return cmd_push(skills, branch=args.branch, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
