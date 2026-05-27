"""gateway 命令行入口 — `python -m agent.gateway <subcommand>`.

子命令:
    daemon    — 启动 gateway 调度 daemon (cron + 心跳)
    run-now   — 手动触发一次全部 cron 任务 (不启动 daemon)
    status    — 查询 gateway 状态 (需 daemon 运行中, M3+ 通过 web API)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import signal
import sys
from pathlib import Path

import yaml

from agent.gateway.scheduler import GatewayScheduler

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "settings.yaml"
EXAMPLE_CONFIG = PROJECT_ROOT / "config" / "settings.example.yaml"


def load_gateway_config() -> dict:
    """从 config/settings.yaml 读 agent.gateway 子节; 缺则用 example."""
    for cfg_path in (DEFAULT_CONFIG, EXAMPLE_CONFIG):
        if cfg_path.exists():
            data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
            return data.get("agent", {}).get("gateway", {})
    return {}


def cmd_daemon(args: argparse.Namespace) -> int:
    """启动 daemon — 阻塞主线程, 直到 SIGINT/SIGTERM."""
    config = load_gateway_config()
    scheduler = GatewayScheduler(config=config)

    async def _run():
        scheduler.start()
        # 等待信号
        loop = asyncio.get_running_loop()
        stop_event = asyncio.Event()

        def _handle_signal():
            stop_event.set()

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, _handle_signal)
            except NotImplementedError:
                # Windows 不支持 add_signal_handler
                pass

        await stop_event.wait()
        await scheduler.shutdown()

    try:
        asyncio.run(_run())
        return 0
    except KeyboardInterrupt:
        return 0


def cmd_run_now(args: argparse.Namespace) -> int:
    """手动触发: factor + strategy 增量 + (可选) scaffold audit. 不启动 daemon."""
    from agent.gateway.tasks._increment_base import run_all

    overall_ok = True

    if args.kind in ("factor", "all"):
        print("=== factor 增量跑批 ===")
        summary = run_all("factor", dry_run=args.dry_run, only=args.only)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if summary.get("failed", 0) > 0:
            overall_ok = False

    if args.kind in ("strategy", "all"):
        print("=== strategy 增量跑批 ===")
        summary = run_all("strategy", dry_run=args.dry_run, only=args.only)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if summary.get("failed", 0) > 0:
            overall_ok = False

    return 0 if overall_ok else 1


def cmd_status(args: argparse.Namespace) -> int:
    """查询 gateway 状态 (M3+ 通过 web API; 当前 noop 提示)."""
    print("⚠️ status 子命令需要 daemon 运行 + web API (M3+ 待补)")
    print("   当前 M2: 仅展示 StateIndex 配置摘要")
    print()
    try:
        from quant_core.state_index import query
        for kind in ("factor", "strategy"):
            entity_type = f"{kind}_standard"
            print(f"=== {entity_type} ===")
            try:
                entities = query.list_entities(entity_type)
            except Exception as exc:
                print(f"  (StateIndex 查询失败: {exc})")
                continue
            print(f"  {len(entities)} 个 {kind} 已注册:")
            for e in entities[:10]:
                code = e.get("entity_code", "?")
                schedule = e.get("schedule", "-")
                ready = "✅" if e.get("incremental_ready", True) else "⊘"
                print(f"  {ready} {code} (schedule={schedule})")
            if len(entities) > 10:
                print(f"  ... +{len(entities) - 10} more")
            print()
    except ImportError:
        print("  (quant_core.state_index 不可用)")
    return 0


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    parser = argparse.ArgumentParser(description="AQH gateway — 调度网关 (cron + 心跳)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_daemon = sub.add_parser("daemon", help="启动 daemon (阻塞)")
    p_daemon.set_defaults(fn=cmd_daemon)

    p_run = sub.add_parser("run-now", help="手动触发一次增量跑批 (不起 daemon)")
    p_run.add_argument("--kind", choices=("factor", "strategy", "all"), default="all")
    p_run.add_argument("--only", nargs="*", help="仅跑指定 name / code")
    p_run.add_argument("--dry-run", action="store_true")
    p_run.set_defaults(fn=cmd_run_now)

    p_status = sub.add_parser("status", help="状态查询")
    p_status.set_defaults(fn=cmd_status)

    args = parser.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
