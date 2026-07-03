"""misc — submit (P2 准入门占位) / upgrade (拉取 dist 最新版)。"""
from __future__ import annotations

import argparse

from AQH.workspace import _run


def cmd_submit(args: argparse.Namespace) -> int:
    print("📮 aqh submit — P2 准入门 (inbox + ingest) 尚未启用; 当前请联系管理员代收。")
    print(f"   待投稿: kind={args.kind} path={args.path}")
    return 2


def cmd_upgrade(args: argparse.Namespace) -> int:
    print("⬆️  aqh upgrade — 拉取 dist 最新版")
    r = _run(["git", "status", "--porcelain"], capture_output=True, text=True)
    dirty = [ln for ln in r.stdout.splitlines() if ln.strip()]
    if dirty:
        print(f"  ⚠️ 工作区有 {len(dirty)} 处未提交改动 (托管区私改会被准入门拦截):")
        for ln in dirty[:10]:
            print(f"    {ln}")
        if not args.yes and input("  继续 pull? [y/N] ").strip().lower() != "y":
            return 1
    r = _run(["git", "pull", "--ff-only"])
    if r.returncode != 0:
        print("  ✗ pull 失败 (本地提交与 dist 分叉?)")
        return 1
    _run(["uv", "sync"])
    print("  → 完成; 建议跑 aqh doctor")
    return 0
