#!/usr/bin/env python3
"""导出所有 A6 (keywords 缺失/过短) 候选条目的紧凑信息, 供 AI 批量生成 keywords。

输出: .data/experience/{pipeline}/{user}/kw_candidates.jsonl
每行: {"file": ..., "tag": ..., "category": ..., "title": ..., "conclusion": ...}
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from quant_core.experience import ExperienceStore


ROOT = Path(__file__).resolve().parents[5]


def parse_fm(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    raw = text[3:end].strip()
    body = text[end + 4 :].lstrip("\n")
    meta: dict = {}
    for line in raw.splitlines():
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key == "keywords":
            inner = val.strip("[]").strip()
            meta[key] = [s.strip().strip('"').strip("'") for s in inner.split(",") if s.strip()] if inner else []
        else:
            meta[key] = val
    return meta, body


def extract_title(body: str) -> str:
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def extract_conclusion(body: str) -> str:
    for line in body.splitlines():
        l = line.strip()
        if l.startswith("- 结论") or l.startswith("- 贡献") or l.startswith("- 适用") or l.startswith("- 复用"):
            return l
    # fallback: 第一个非空非 # 行
    for line in body.splitlines():
        l = line.strip()
        if l and not l.startswith("#"):
            return l[:200]
    return ""


def needs_patch(meta: dict) -> str | None:
    kws = meta.get("keywords") or []
    tag = meta.get("tag", "")
    if not kws:
        return "empty"
    if len(kws) == 1 and (kws[0] == tag or kws[0].lower() == tag.lower()):
        return "tag-only"
    if len(kws) < 2:
        return "too-few"
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", help="用户名")
    parser.add_argument("--domain", default="strategy", choices=("factor", "strategy", "shared"),
                        help="历史兼容参数: 经验域 (默认 strategy)")
    parser.add_argument("--pipeline", default=None, help="经验管线名 (默认 auto-strategy-replicate)")
    args = parser.parse_args()

    user = args.user
    if not user:
        try:
            user = subprocess.check_output(
                ["git", "config", "user.name"], text=True, cwd=ROOT
            ).strip()
        except Exception:
            import os
            user = os.environ.get("USER", "unknown")

    pipeline = args.pipeline or ExperienceStore.pipeline_for_domain(args.domain)
    store = ExperienceStore(pipeline=pipeline)
    entries_dir = store.root / user / "entries"
    out_path = store.root / user / "kw_candidates.jsonl"

    count = 0
    with open(out_path, "w", encoding="utf-8") as f:
        for path in sorted(entries_dir.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            meta, body = parse_fm(text)
            reason = needs_patch(meta)
            if reason is None:
                continue
            rec = {
                "file": path.name,
                "tag": meta.get("tag", ""),
                "category": meta.get("category", ""),
                "title": extract_title(body),
                "conclusion": extract_conclusion(body),
                "reason": reason,
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            count += 1

    print(f"导出 {count} 条至 {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
