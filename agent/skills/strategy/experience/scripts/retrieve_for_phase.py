#!/usr/bin/env python3
"""程序化经验检索 — 封装 ExperienceRetriever, 供 agent 在 spec/construct/align 阶段调用。

Usage:
  .venv/bin/python3 agent/skills/strategy/experience/scripts/retrieve_for_phase.py \
    --phase spec --concern "PIT 前视偏差 财务数据" \
    --user panyue --max-results 5

  .venv/bin/python3 agent/skills/strategy/experience/scripts/retrieve_for_phase.py \
    --phase construct --concern "prepare hook 数据预加载" \
    --user panyue --json
"""

from __future__ import annotations

import argparse
import json

from quant_core.experience import ExperienceRetriever, ExperienceStore


def main() -> int:
    parser = argparse.ArgumentParser(description="按阶段和关注点检索相关经验")
    parser.add_argument("--phase", required=True, choices=["spec", "construct", "align"],
                        help="调用阶段")
    parser.add_argument("--concern", required=True,
                        help="关注点描述 (空格分隔的关键词)")
    parser.add_argument("--user", help="用户名 (默认从 git config 获取)")
    parser.add_argument("--domain", default="strategy",
                        choices=("factor", "strategy", "shared"),
                        help="历史兼容参数: 经验域 (默认 strategy)")
    parser.add_argument("--pipeline", default=None,
                        help="经验管线名 (默认 auto-strategy-replicate)")
    parser.add_argument("--max-results", type=int, default=5,
                        help="最大返回条数 (默认 5)")
    parser.add_argument("--no-cross-user", action="store_true",
                        help="禁用跨用户检索")
    parser.add_argument("--json", action="store_true",
                        help="输出 JSON 格式 (供程序消费)")
    args = parser.parse_args()

    user = args.user
    if not user:
        import subprocess
        from pathlib import Path
        root = Path(__file__).resolve().parents[5]
        try:
            user = subprocess.check_output(
                ["git", "config", "user.name"], text=True, cwd=root
            ).strip()
        except Exception:
            import os
            user = os.environ.get("USER", "unknown")

    pipeline = args.pipeline or ExperienceStore.pipeline_for_domain(args.domain)
    store = ExperienceStore(pipeline=pipeline)
    retriever = ExperienceRetriever(store=store)
    results = retriever.retrieve(
        user=user,
        phase=args.phase,
        concern=args.concern,
        max_results=args.max_results,
        cross_user=not args.no_cross_user,
    )

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    elif not results:
        print(f"未找到与 phase={args.phase} concern=\"{args.concern}\" 相关的经验。")
    else:
        print(f"=== 经验检索: phase={args.phase} concern=\"{args.concern}\" ({len(results)} 条) ===\n")
        for i, r in enumerate(results, 1):
            title = r.get("title", r.get("entry_file", "?"))
            tag = r.get("tag", "")
            category = r.get("category", "")
            relevance = r.get("relevance", "")
            print(f"  {i}. [{tag}] {title}")
            if category:
                print(f"     类别: {category}")
            if relevance:
                print(f"     相关度: {relevance}")
            print(f"     文件: {r.get('entry_file', '?')}")
            print()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
