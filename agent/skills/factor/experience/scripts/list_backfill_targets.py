#!/usr/bin/env python3
"""列出 factor/standard 中需要补录 experience 的版本。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[5]
FACTOR_STANDARD_DIR = ROOT / "factor" / "standard"
CATALOG_PATH = FACTOR_STANDARD_DIR / "catalog.yaml"
EXP_DIR = ROOT / ".data" / "experience"


def load_catalog() -> dict:
    try:
        import yaml
    except Exception as exc:
        raise RuntimeError("缺少 PyYAML，无法读取 factor/standard/catalog.yaml") from exc

    if not CATALOG_PATH.exists():
        return {"factors": []}

    data = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8")) or {}
    if isinstance(data, dict):
        return data
    return {"factors": []}


def note_exists(
    factor_name: str,
    version: str,
    user: str,
    pipeline: str = "auto-factor-replicate",
) -> bool:
    """检查经验笔记是否存在。"""
    return (EXP_DIR / pipeline / user / "factors" / f"{factor_name}_{version}.md").exists()


def collect_targets(
    factor_name: str | None,
    version: str | None,
    include_existing: bool,
    user: str = "panyue",
    pipeline: str = "auto-factor-replicate",
) -> list[dict]:
    data = load_catalog()
    items: list[dict] = []
    for entry in data.get("factors", []):
        name = str(entry.get("name", ""))
        if factor_name and name != factor_name:
            continue
        ver = str(entry.get("version", ""))
        if not ver:
            continue
        if version and ver != version:
            continue
        exists = note_exists(name, ver, user, pipeline)
        if exists and not include_existing:
            continue
        items.append(
            {
                "factor": name,
                "version": ver,
                "status": "existing" if exists else "missing",
                "factor_code": entry.get("factor_code", ""),
                "category": entry.get("category", ""),
                "standard_path": entry.get("standard_path", ""),
            }
        )
    return items


def main() -> int:
    parser = argparse.ArgumentParser(description="列出需要补录 experience 的标准化因子版本。")
    parser.add_argument("--all", action="store_true", help="包含已有经验笔记的版本")
    parser.add_argument("--strategy", dest="factor_name", help="只查看指定因子")
    parser.add_argument("--version", help="只查看指定版本")
    parser.add_argument("--user", default="panyue", help="用户名")
    parser.add_argument("--pipeline", default="auto-factor-replicate", help="经验管线名")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    targets = collect_targets(
        args.factor_name,
        args.version,
        include_existing=args.all,
        user=args.user,
        pipeline=args.pipeline,
    )

    if args.json:
        print(json.dumps(targets, ensure_ascii=False, indent=2))
        return 0

    if not targets:
        print("未找到待补录目标。")
        return 0

    print("=== experience 批量补录目标 ===\n")
    for item in targets:
        print(f"[{item['status']}] {item['factor']} / {item['version']}")
        if item["factor_code"]:
            print(f"  factor_code: {item['factor_code']}")
        if item["standard_path"]:
            print(f"  standard_path: {item['standard_path']}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
