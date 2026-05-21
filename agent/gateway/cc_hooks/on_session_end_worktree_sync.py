#!/usr/bin/env python3
"""CC Hook: SessionEnd — worktree 未同步产物提示

session 结束时, 若当前 cwd 位于 git worktree 子目录 (.claude/worktrees/<name>/),
调 quant_core.runtime.worktree_sync 跑 dry-run, 若发现未同步到 main 的 gitignored
产物 (factor/research / strategy/research / log /...), 打印醒目 banner + apply 命令.

仅提示, 不实际写. 用户自行决定是否跑 --apply.

用法 (在 .claude/settings.local.json 中配置):
    .venv/bin/python3 agent/gateway/cc_hooks/on_session_end_worktree_sync.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def _read_stdin_payload() -> dict:
    try:
        if not sys.stdin.isatty():
            return json.load(sys.stdin)
    except Exception:
        pass
    return {}


def _detect_worktree(payload: dict) -> Path | None:
    cwd_str = payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    cwd = Path(cwd_str).resolve()
    for ancestor in [cwd, *cwd.parents]:
        if ancestor.parent.name == "worktrees" and ancestor.parent.parent.name == ".claude":
            return ancestor
    return None


def _emit_banner(report: dict, worktree: Path) -> None:
    line = "═" * 72
    print(f"\n\033[33m{line}\033[0m", file=sys.stderr)
    print(f"\033[33m⚠️  worktree 有未同步到 main 的产物 — session 结束前请确认\033[0m", file=sys.stderr)
    print(f"\033[33m{line}\033[0m", file=sys.stderr)
    print(f"  worktree : {worktree}", file=sys.stderr)
    print(f"  main     : {report['dst']}", file=sys.stderr)
    print(f"  待同步   : copy={report['totals']['copy']}  (skip-dst-newer={report['totals']['skip-dst-newer']})", file=sys.stderr)
    print("", file=sys.stderr)
    for scope, info in report["scopes"].items():
        if info.get("shared_symlink"):
            continue
        if info["copy"] == 0 and info["skip-dst-newer"] == 0:
            continue
        print(f"  [{scope}] copy={info['copy']}  skip-dst-newer={info['skip-dst-newer']}", file=sys.stderr)
        for f in info["files"][:5]:
            print(f"      {f['action']:20s} {f['rel_path']}", file=sys.stderr)
        if len(info["files"]) > 5:
            print(f"      ... 还有 {len(info['files']) - 5} 个文件", file=sys.stderr)
    print("", file=sys.stderr)
    print(f"\033[36m  ▸ 执行同步 (推荐先 dry-run --verbose 看完整 diff):\033[0m", file=sys.stderr)
    print(f"    .venv/bin/python3 -m quant_core.runtime.worktree_sync \\", file=sys.stderr)
    print(f"        --worktree {worktree.relative_to(report['dst']) if str(worktree).startswith(report['dst']) else worktree} \\", file=sys.stderr)
    print(f"        --apply", file=sys.stderr)
    print(f"\033[33m{line}\033[0m\n", file=sys.stderr)


def main() -> int:
    payload = _read_stdin_payload()
    worktree = _detect_worktree(payload)
    if worktree is None:
        return 0

    main_root = Path(payload.get("cwd") or os.getcwd()).resolve()
    main_root = worktree.parent.parent.parent

    try:
        sys.path.insert(0, str(main_root))
        from quant_core.runtime.worktree_sync import sync_worktree
        report = sync_worktree(worktree=worktree, main=main_root, apply=False)
    except Exception as e:
        print(f"[session-end worktree-sync hook] 检查失败: {e}", file=sys.stderr)
        return 0

    if report["totals"]["copy"] > 0:
        _emit_banner(report, worktree)
    return 0


if __name__ == "__main__":
    sys.exit(main())
