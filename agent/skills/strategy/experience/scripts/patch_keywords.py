#!/usr/bin/env python3
"""按 JSON 映射批量更新 entry frontmatter 的 keywords 字段。

输入:
  --user <name>  用户名 (默认 git config user.name)
  --patch <path> JSON 映射文件, 形如 {"filename.md": [kw1, kw2, ...]}
  --dry-run      仅打印将要修改的内容, 不写回

用法:
  .venv/bin/python3 agent/skills/strategy/experience/scripts/patch_keywords.py \\
      --user panyue \\
      --patch .data/experience/auto-strategy-replicate/panyue/kw_patch.json
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from quant_core.experience import ExperienceStore


ROOT = Path(__file__).resolve().parents[5]


def render_keywords(kws: list[str]) -> str:
    inner = ", ".join(kws)
    return f"keywords: [{inner}]"


def apply_patch(entries_dir: Path, mapping: dict[str, list[str]], dry_run: bool) -> tuple[int, int, list[str]]:
    changed = 0
    skipped = 0
    missing: list[str] = []

    for fname, kws in mapping.items():
        path = entries_dir / fname
        if not path.exists():
            missing.append(fname)
            continue
        text = path.read_text(encoding="utf-8")
        if not text.startswith("---"):
            skipped += 1
            continue
        end = text.find("\n---", 3)
        if end < 0:
            skipped += 1
            continue
        fm_raw = text[3:end]
        body = text[end:]

        # 找并替换 keywords 行 (可能跨多行 — 只处理单行数组的情形)
        new_line = render_keywords(kws)
        if re.search(r"^keywords:\s*.*$", fm_raw, flags=re.M):
            new_fm = re.sub(r"^keywords:\s*.*$", new_line, fm_raw, flags=re.M, count=1)
        else:
            # frontmatter 无 keywords, 追加一行到末尾
            new_fm = fm_raw.rstrip() + "\n" + new_line + "\n"

        if new_fm == fm_raw:
            skipped += 1
            continue

        if dry_run:
            print(f"[DRY] {fname}: {kws}")
        else:
            path.write_text("---" + new_fm + body, encoding="utf-8")
        changed += 1

    return changed, skipped, missing


def main() -> int:
    parser = argparse.ArgumentParser(description="批量更新 entry keywords 字段")
    parser.add_argument("--user", help="用户名")
    parser.add_argument("--domain", default="strategy", choices=("factor", "strategy", "shared"),
                        help="历史兼容参数: 经验域 (默认 strategy)")
    parser.add_argument("--pipeline", default=None, help="经验管线名 (默认 auto-strategy-replicate)")
    parser.add_argument("--patch", required=True, help="JSON 映射文件路径")
    parser.add_argument("--dry-run", action="store_true")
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
    patch_path = Path(args.patch)
    if not patch_path.is_absolute():
        patch_path = ROOT / patch_path

    mapping = json.loads(patch_path.read_text(encoding="utf-8"))
    if not isinstance(mapping, dict):
        print("patch 文件必须是 JSON 对象 {filename: [keywords]}")
        return 1

    changed, skipped, missing = apply_patch(entries_dir, mapping, args.dry_run)
    print(f"已处理: {changed} 条 / 跳过: {skipped} 条 / 文件缺失: {len(missing)} 条")
    if missing:
        print("  缺失文件:")
        for f in missing:
            print(f"    - {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
