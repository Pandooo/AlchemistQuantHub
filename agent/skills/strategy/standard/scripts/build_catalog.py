#!/usr/bin/env python3
"""扫描 strategy/standard/<cat>/<name>/v{N}/ 重建 catalog.yaml (派生索引, SKILL §8.2).

用法:
    .venv/bin/python3 agent/skills/strategy/standard/scripts/build_catalog.py [--check]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[5]
STANDARD_ROOT = ROOT / "strategy" / "standard"
CATALOG_PATH = STANDARD_ROOT / "catalog.yaml"


def collect_factors() -> list[dict]:
    factors = []
    for v_dir in STANDARD_ROOT.rglob("v*"):
        if not v_dir.is_dir() or not v_dir.name.startswith("v") or not v_dir.name[1:].isdigit():
            continue
        manifest_path = v_dir / "MANIFEST.json"
        tags_path = v_dir / "tags.yaml"
        metrics_path = v_dir / "metrics.json"
        if not manifest_path.exists():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        tags = yaml.safe_load(tags_path.read_text(encoding="utf-8")) if tags_path.exists() else {}
        metrics = json.loads(metrics_path.read_text(encoding="utf-8")) if metrics_path.exists() else {}

        summary = metrics.get("summary", {}) if isinstance(metrics, dict) else {}
        entry = {
            "factor_code": manifest.get("factor_code", ""),
            "name": v_dir.parent.name,
            "category": tags.get("category", v_dir.parent.parent.name),
            "version": v_dir.name,
            "standard_path": str(v_dir.relative_to(ROOT)),
            "origin": tags.get("origin", "unknown"),
            "user": manifest.get("source_path", "").split("/")[-2] if "research" in manifest.get("source_path", "") else "system",
            "audit_status": manifest.get("audit_status", "pending"),
            "audited_at": manifest.get("migrated_at", "").split("T")[0] if "T" in manifest.get("migrated_at", "") else None,
            "metrics_summary": {
                k: v for k, v in summary.items()
                if k in ("avg_window_ic", "annualized_icir", "long_short_total_return", "sharpe", "max_drawdown")
            },
        }
        factors.append(entry)
    return sorted(factors, key=lambda f: (f["category"], f["name"], f["version"]))


def main() -> int:
    parser = argparse.ArgumentParser(description="重建 strategy/standard/catalog.yaml")
    parser.add_argument("--check", action="store_true", help="仅校验是否需要更新, 不写")
    parser.add_argument("--json", action="store_true", help="额外输出 JSON 摘要")
    args = parser.parse_args()

    factors = collect_factors()
    new_catalog = {
        "schema_version": "1.0.0",
        "generated_at": date.today().isoformat(),
        "factors": factors,
    }

    if args.check:
        if CATALOG_PATH.exists():
            old = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8")) or {}
            if old.get("factors") == factors:
                print(f"✅ catalog.yaml 已最新 ({len(factors)} 因子)")
                return 0
            print(f"⚠️  catalog.yaml 与扫描结果不一致, 跑无 --check 重建")
            return 1
        print(f"⚠️  catalog.yaml 不存在, 跑无 --check 创建")
        return 1

    CATALOG_PATH.write_text(
        yaml.safe_dump(new_catalog, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    print(f"✅ catalog.yaml 已重建 ({len(factors)} 因子)")
    if args.json:
        print(json.dumps(new_catalog, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
