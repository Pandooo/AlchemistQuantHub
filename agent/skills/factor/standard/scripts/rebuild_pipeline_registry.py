#!/usr/bin/env python3
"""从 factor/standard/catalog.yaml 派生 factor_standard registry.yaml.

catalog.yaml 是标准因子的聚合注册源; registry.yaml 只是管线投影。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[5]
SCRIPTS_DIR = Path(__file__).parent
CATALOG_PATH = ROOT / "factor" / "standard" / "catalog.yaml"
REGISTRY_PATH = ROOT / "data" / "pipeline" / "sources" / "factor_standard" / "registry.yaml"

sys.path.insert(0, str(SCRIPTS_DIR))
from register_pipeline import register  # noqa: E402


def rebuild(*, dry_run: bool = False) -> dict:
    if not CATALOG_PATH.exists():
        raise FileNotFoundError(f"catalog.yaml 不存在: {CATALOG_PATH}")
    catalog = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8")) or {}
    entries = []
    for item in catalog.get("factors", []):
        standard_path = item.get("standard_path") or item.get("path")
        if not standard_path:
            continue
        path = Path(standard_path)
        if not path.is_absolute():
            path = ROOT / path
        if path.name == "factor.py":
            path = path.parent
        user = item.get("user") or "system"
        entries.append(register(path, user=user, dry_run=True))

    registry = {
        "schema_version": "1.0.0",
        "source_catalog": "factor/standard/catalog.yaml",
        "factors": entries,
    }
    if not dry_run:
        REGISTRY_PATH.write_text(
            yaml.safe_dump(registry, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
    return registry


def main() -> int:
    parser = argparse.ArgumentParser(description="从 factor/standard/catalog.yaml 派生 registry.yaml")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--check", action="store_true", help="仅检查现有 registry 是否与派生结果一致")
    args = parser.parse_args()
    try:
        registry = rebuild(dry_run=True)
    except Exception as exc:  # noqa: BLE001
        print(f"❌ rebuild_pipeline_registry 失败: {exc}", file=sys.stderr)
        return 1

    if args.check:
        current = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8")) if REGISTRY_PATH.exists() else {}
        if current == registry:
            print(f"✅ registry.yaml 已最新 ({len(registry.get('factors', []))} 因子)")
            return 0
        print("⚠️ registry.yaml 与 catalog 派生结果不一致, 请重建")
        return 1

    if args.dry_run:
        print(yaml.safe_dump(registry, allow_unicode=True, sort_keys=False))
        return 0

    REGISTRY_PATH.write_text(
        yaml.safe_dump(registry, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    print(f"✅ registry.yaml 已由 catalog 派生重建 ({len(registry.get('factors', []))} 因子)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
