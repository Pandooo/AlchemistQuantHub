"""artifacts — 管理 artifacts 根目录路由微服务 (start / check / list)。"""
from __future__ import annotations

import argparse
import os
import shutil

from AQH.workspace import ROOT, _bad, _run


def cmd_artifacts(args: argparse.Namespace) -> int:
    router_js = ROOT / "artifacts" / "server.mjs"
    if not router_js.exists():
        _bad(f"未找到路由微服务脚本: {router_js}")
        return 1
    node_bin = shutil.which("node")
    if not node_bin:
        _bad("未检测到 node，请先安装 Node.js")
        return 1

    action = args.action
    if action in ("check", "list"):
        r = _run([node_bin, str(router_js), "--check"])
        return r.returncode

    if action == "start":
        env = os.environ.copy()
        if args.port:
            env["PORT"] = str(args.port)
        if args.host:
            env["HOST"] = args.host
        host = env.get("HOST", "127.0.0.1")
        port = env.get("PORT", "8800")
        print(f"📦 启动 Artifacts 路由微服务 (http://{host}:{port})")
        os.execve(node_bin, [node_bin, str(router_js)], env)

    print("用法: aqh artifacts {start|check|list}")
    return 1
