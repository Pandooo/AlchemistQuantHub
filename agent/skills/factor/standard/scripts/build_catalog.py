#!/usr/bin/env python3
"""扫描 factor/standard/<cat>/<name>/v{N}/ 重建 catalog.yaml (派生索引, SKILL §8.2).

用法:
    .venv/bin/python3 agent/skills/factor/standard/scripts/build_catalog.py [--check]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[5]
STANDARD_ROOT = ROOT / "factor" / "standard"
CATALOG_PATH = STANDARD_ROOT / "catalog.yaml"


def version_sort_key(raw: str) -> tuple[int, int, int, str]:
    import re
    nums = [int(n) for n in re.findall(r"\d+", str(raw))]
    nums = (nums + [0, 0, 0])[:3]
    # 与 FactorRegistry 保持一致: 数字越大越靠前。
    return (-nums[0], -nums[1], -nums[2], str(raw))


def infer_user_from_manifest(manifest: dict) -> str:
    source_path = manifest.get("source_path") or manifest.get("source_research_path") or ""
    parts = str(source_path).split("/")
    if "research" in parts:
        idx = parts.index("research")
        if idx + 1 < len(parts):
            return parts[idx + 1]
    return "system"


def iter_standard_packages() -> list[tuple[Path, list[str]]]:
    """返回每个 standard 包的活跃版本目录与可用历史版本列表。"""
    packages: list[tuple[Path, list[str]]] = []
    for style_dir in sorted(STANDARD_ROOT.iterdir()):
        if not style_dir.is_dir() or style_dir.name.startswith("_"):
            continue
        for package_dir in sorted(style_dir.iterdir()):
            if not package_dir.is_dir() or package_dir.name.startswith("_"):
                continue

            legacy_factor = package_dir / "factor.py"
            if legacy_factor.exists() and (package_dir / "MANIFEST.json").exists():
                packages.append((package_dir, ["v1"]))
                continue

            version_dirs = sorted(
                [
                    p for p in package_dir.iterdir()
                    if p.is_dir()
                    and p.name.startswith("v")
                    and (p / "factor.py").exists()
                    and (p / "MANIFEST.json").exists()
                ],
                key=lambda p: version_sort_key(p.name),
            )
            if not version_dirs:
                continue
            latest = package_dir / "latest"
            if latest.is_symlink() or latest.exists():
                active_dir = latest.resolve()
                if not (active_dir / "factor.py").exists() or not (active_dir / "MANIFEST.json").exists():
                    active_dir = version_dirs[0]
            else:
                active_dir = version_dirs[0]
            packages.append((active_dir, [p.name for p in version_dirs]))
    return packages


def collect_factors() -> list[dict]:
    factors = []
    for v_dir, available_versions in iter_standard_packages():
        manifest_path = v_dir / "MANIFEST.json"
        v_dir = manifest_path.parent
        rel_parts = v_dir.relative_to(STANDARD_ROOT).parts
        if len(rel_parts) < 2:
            continue
        style = rel_parts[0]
        version = v_dir.name if v_dir.name.startswith("v") else manifest_path.parent.name
        if not manifest_path.exists():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        entry = {
            "factor_code": manifest.get("factor_code", ""),
            "name": manifest.get("factor_code", v_dir.parent.name).lower(),
            "category": manifest.get("category", style),
            "style": manifest.get("style", style),
            "version": manifest.get("version", version),
            "package_version": version,
            "standard_path": str(v_dir.relative_to(ROOT)),
            "origin": manifest.get("origin", "unknown"),
            "user": manifest.get("user") or infer_user_from_manifest(manifest),
            "audit_status": manifest.get("audit_status", "pending"),
            "validation_status": manifest.get("validation_status", "pending"),
            "has_model_artifacts": bool(manifest.get("model_artifacts")),
            "has_model_update_policy": bool(manifest.get("model_update_policy")),
            "available_versions": available_versions,
            "audited_at": manifest.get("migrated_at", "").split("T")[0] if "T" in manifest.get("migrated_at", "") else None,
        }
        factors.append(entry)
    return sorted(factors, key=lambda f: (f["category"], f["name"], f["version"]))


def main() -> int:
    parser = argparse.ArgumentParser(description="重建 factor/standard/catalog.yaml")
    parser.add_argument("--check", action="store_true", help="仅校验是否需要更新, 不写")
    parser.add_argument("--json", action="store_true", help="额外输出 JSON 摘要")
    args = parser.parse_args()

    factors = collect_factors()
    new_catalog = {
        "schema_version": "1.0.0",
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
