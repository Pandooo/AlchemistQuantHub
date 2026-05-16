#!/usr/bin/env python3
"""retrieve_experience.py — model 域经验检索 (spec/construct/align 三阶段调用).

走 quant_core.experience.ExperienceRetriever(store).retrieve(user, phase, concern,
max_results, cross_user). 按 theme + sub_logic + keywords 模糊匹配返 top-k 经验 entry.

用法:
    .venv/bin/python3 agent/skills/model/experience/scripts/retrieve_experience.py \\
        --phase spec \\
        --user panyue \\
        --theme momentum_x_volatility \\
        --sub-logic cross_factor_combo \\
        --keywords "MOM_20,VOL_60,linear" \\
        [--max-results 5] [--no-cross-user]

输出: JSON 到 stdout, 含 [{entry_file, tag, category, title, relevance}].
退出码: 0 always (无匹配仍返空 list, 经验缺失非错误)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.experience import ExperienceRetriever, ExperienceStore  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--phase", choices=("spec", "construct", "align"), required=True)
    p.add_argument("--user", required=True, help="当前 model 作者 (cross-user 检索时作为起点)")
    p.add_argument("--theme", default=None)
    p.add_argument("--sub-logic", default=None)
    p.add_argument("--keywords", default="", help="逗号分隔关键词")
    p.add_argument("--max-results", type=int, default=5)
    p.add_argument("--no-cross-user", action="store_true",
                   help="仅在 --user 用户内检索, 不扩展其他 user")
    p.add_argument("--output", default=None, help="JSON 落盘路径; 不给则 print 到 stdout")
    args = p.parse_args()

    # 组装 concern: keywords + theme + sub_logic + phase 关键词聚合 (main 接 concern 字符串)
    tokens: list[str] = []
    if args.keywords:
        tokens.extend(k.strip() for k in args.keywords.split(",") if k.strip())
    if args.theme:
        tokens.append(args.theme)
    if args.sub_logic:
        tokens.append(args.sub_logic)
    concern = " ".join(tokens)

    store = ExperienceStore(domain="model")
    retriever = ExperienceRetriever(store=store)
    hits = retriever.retrieve(
        user=args.user,
        phase=args.phase,
        concern=concern,
        max_results=args.max_results,
        cross_user=not args.no_cross_user,
    )

    payload = {
        "phase": args.phase,
        "user": args.user,
        "query": {
            "theme": args.theme, "sub_logic": args.sub_logic,
            "keywords": tokens, "concern": concern,
        },
        "n_hits": len(hits),
        "hits": hits,
    }

    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"[OK] {args.output} (n_hits={len(hits)})")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
