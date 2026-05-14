#!/usr/bin/env python3
"""从 factor/standard/catalog.yaml 派生 factor_standard registry.yaml.

CLI 薄壳 — 核心逻辑已上收到 quant_core.factor.standard_register。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[5]
REGISTRY_PATH = ROOT / "data" / "pipeline" / "sources" / "factor_standard" / "registry.yaml"

sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description="从 factor/standard/catalog.yaml 派生 registry.yaml")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--check", action="store_true", help="仅检查现有 registry 是否与派生结果一致")
    args = parser.parse_args()

    from quant_core.factor.standard_register import rebuild_pipeline_registry

    try:
        registry = rebuild_pipeline_registry(dry_run=True)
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

    rebuild_pipeline_registry(dry_run=False)
    print(f"✅ registry.yaml 已由 catalog 派生重建 ({len(registry.get('factors', []))} 因子)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
