"""python -m quant_core.scheduler — 调度 CLI (plan/run/daemon/status/trigger)。"""
from __future__ import annotations

import argparse
import json
import sys


def cmd_plan(args: argparse.Namespace) -> int:
    from quant_core.scheduler.config import load_config
    from quant_core.scheduler.planner import build_plan

    cfg = load_config()
    line = cfg.line(args.line) if args.line else None
    plan = build_plan(line, raw_datasets=args.raw or None)
    print(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from quant_core.scheduler.config import load_config
    from quant_core.scheduler.engine import execute_plan
    from quant_core.scheduler.planner import build_plan

    cfg = load_config()
    line = cfg.line(args.line) if args.line else None
    plan = build_plan(line, raw_datasets=args.raw or None)
    if args.no_factor:
        plan.factor_stage = False
    if args.no_backtest:
        plan.backtest_stage = False
    if args.backtest:
        plan.backtest_stage = True
    stats = execute_plan(plan, cfg)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0 if stats.get("status") in ("success", "partial") else 1


def cmd_daemon(_: argparse.Namespace) -> int:
    from quant_core.scheduler.daemon import Daemon

    Daemon().loop_forever()
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    from quant_core.scheduler import journal

    if args.run_id:
        print(json.dumps(journal.get_run(args.run_id), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(journal.list_runs(args.limit), ensure_ascii=False, indent=2))
    return 0


def cmd_trigger(args: argparse.Namespace) -> int:
    from quant_core.scheduler import journal

    tid = journal.request_trigger(args.by, args.line)
    print(f"✅ trigger #{tid} 已入队 (daemon 下一轮消费)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m quant_core.scheduler", description="AQH 池侧任务调度")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("plan", help="干跑: 打印当前批次执行计划")
    p.add_argument("--line", help="按线配置生成 (默认 manual sweep)")
    p.add_argument("--raw", nargs="*", help="manifest 模式: 指定到货 raw 数据集")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("run", help="立即执行一个批次 (前台)")
    p.add_argument("--line")
    p.add_argument("--raw", nargs="*")
    p.add_argument("--no-factor", action="store_true", help="跳过 Wave2")
    p.add_argument("--no-backtest", action="store_true", help="跳过 Wave3")
    p.add_argument("--backtest", action="store_true", help="强制开 Wave3")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("daemon", help="常驻调度循环 (systemd 托管)")
    p.set_defaults(func=cmd_daemon)

    p = sub.add_parser("status", help="最近运行记录")
    p.add_argument("--run-id", type=int)
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("trigger", help="向 daemon 投递手动触发")
    p.add_argument("--line")
    p.add_argument("--by", default="cli")
    p.set_defaults(func=cmd_trigger)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
