#!/usr/bin/env python3
"""retrieve_experience.py — model 域经验检索 (spec/construct/align 三阶段调用).

走 quant_core.experience.ExperienceRetriever(domain='model'), 按 theme + sub_logic +
keywords 模糊匹配返 top-k 经验 entry, 供 agent 决策参考.

用法:
    .venv/bin/python3 agent/skills/model/experience/scripts/retrieve_experience.py \\
        --phase spec \\
        --theme momentum_x_volatility \\
        --sub-logic cross_factor_combo \\
        --keywords "MOM_20,VOL_60,linear" \\
        [--top-k 5] [--user '*']

输出: JSON 到 stdout, 含 [{path, title, keywords, score}] (按 score 降序).
退出码: 0 always (无匹配仍返空 list, 经验缺失非错误)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.experience import ExperienceRetriever  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--phase", choices=("spec", "construct", "align"), required=True)
    p.add_argument("--theme", default=None)
    p.add_argument("--sub-logic", default=None)
    p.add_argument("--keywords", default="", help="逗号分隔关键词")
    p.add_argument("--top-k", type=int, default=5)
    p.add_argument("--user", default="*")
    p.add_argument("--output", default=None, help="JSON 落盘路径; 不给则 print 到 stdout")
    args = p.parse_args()

    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    retriever = ExperienceRetriever(domain="model", user=args.user)
    hits = retriever.retrieve(
        keywords=keywords, theme=args.theme, sub_logic=args.sub_logic,
        phase=args.phase, top_k=args.top_k,
    )

    payload = {
        "phase": args.phase,
        "query": {"theme": args.theme, "sub_logic": args.sub_logic, "keywords": keywords},
        "n_hits": len(hits),
        "hits": [
            {
                "path": str(e.path),
                "title": e.title,
                "keywords": e.keywords,
                "score": round(score, 3),
                "excerpt": e.body_excerpt[:200],
            }
            for e, score in hits
        ],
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
