#!/usr/bin/env python3
"""把标准化因子注册到 data/pipeline/sources/strategy_standard/registry.yaml (SKILL §6.1).

调用方: standardize.py 内部 Step 10.

用法:
    .venv/bin/python3 agent/skills/strategy/standard/scripts/register_pipeline.py \\
        strategy/standard/value/bp_mrq/v1/ \\
        --user lty \\
        --schedule "0 21 * * *"
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[5]
REGISTRY_PATH = ROOT / "data" / "pipeline" / "sources" / "strategy_standard" / "registry.yaml"


def load_registry() -> dict:
    if not REGISTRY_PATH.exists():
        return {"factors": []}
    return yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8")) or {"factors": []}


def save_registry(reg: dict) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(yaml.safe_dump(reg, allow_unicode=True, sort_keys=False), encoding="utf-8")


def check_incremental_ready(factor_py_path: Path) -> bool:
    """检查 strategy.py 是否含 4 个时间环境变量 (incremental_ready 判据)."""
    text = factor_py_path.read_text(encoding="utf-8")
    return all(v in text for v in (
        "AQH_STRATEGY_START_YEAR", "AQH_STRATEGY_END_YEAR",
        "AQH_STRATEGY_EVAL_START", "AQH_STRATEGY_EVAL_END",
    ))


def parse_dependencies(factor_py_path: Path) -> list[dict]:
    """从 strategy.py 解析 dependencies = (Dependency('field', window=N), ...) 元组."""
    import re
    text = factor_py_path.read_text(encoding="utf-8")
    pattern = re.compile(r"Dependency\(\s*[\"']([^\"']+)[\"']\s*,\s*window\s*=\s*(\d+)\s*\)")
    return [{"field": m.group(1), "window": int(m.group(2))} for m in pattern.finditer(text)]


def parse_cache_inputs(factor_py_path: Path) -> list[dict]:
    """从 strategy.py 解析 cache_inputs = (CacheRef(...), ...) 元组."""
    import re
    text = factor_py_path.read_text(encoding="utf-8")
    # 简化匹配: 抓 user= / factor_name= / indicator= 三键值
    pattern = re.compile(
        r"CacheRef\(\s*user\s*=\s*[\"']([^\"']+)[\"']\s*,"
        r"\s*factor_name\s*=\s*[\"']([^\"']+)[\"']\s*,"
        r"\s*indicator\s*=\s*[\"']([^\"']+)[\"']\s*\)"
    )
    return [{"user": m.group(1), "factor_name": m.group(2), "indicator": m.group(3)}
            for m in pattern.finditer(text)]


def register(standard_path: Path, user: str, schedule: str = "0 21 * * *", *, dry_run: bool = False) -> dict:
    factor_py = standard_path / "strategy.py"
    tags_path = standard_path / "tags.yaml"
    manifest_path = standard_path / "MANIFEST.json"
    if not all(p.exists() for p in (factor_py, tags_path, manifest_path)):
        raise FileNotFoundError(f"标准包不完整 (缺 strategy.py / tags.yaml / MANIFEST.json): {standard_path}")

    tags = yaml.safe_load(tags_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    factor_code = manifest.get("factor_code") or tags.get("factor_code")
    if not factor_code:
        raise ValueError("无法从 MANIFEST / tags 确定 factor_code")

    dependencies = parse_dependencies(factor_py)
    cache_inputs = parse_cache_inputs(factor_py)
    incremental_ready = check_incremental_ready(factor_py)

    factor_name = standard_path.parent.name  # <name>/v{N}/ → name
    cache_dir = f".data/cache/{user}_factor_{factor_name}/"

    entry = {
        "factor_code": factor_code,
        "name": factor_name,
        "standard_path": str(standard_path.relative_to(ROOT)),
        "user": user,
        "cache_dir": cache_dir,
        "indicators": ["score", "ic", "groups"],
        "matrix_inputs": [
            {"field": d["field"], "window": d["window"]} for d in dependencies
        ],
        "cache_inputs": cache_inputs,
        "incremental_ready": incremental_ready,
        "schedule": schedule if incremental_ready else None,
        "origin": tags.get("origin"),
        "category": tags.get("category"),
        "registered_at": date.today().isoformat(),
    }

    if dry_run:
        return entry

    reg = load_registry()
    factors = reg.setdefault("factors", [])
    # 去重: 同 factor_code 替换 (升级场景)
    factors[:] = [f for f in factors if f.get("factor_code") != factor_code]
    factors.append(entry)
    save_registry(reg)
    return entry


def main() -> int:
    parser = argparse.ArgumentParser(description="注册标准化因子到数据管线")
    parser.add_argument("standard_path", type=Path)
    parser.add_argument("--user", required=True)
    parser.add_argument("--schedule", default="0 21 * * *", help="cron 表达式 (默认每日 21:00)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        entry = register(args.standard_path, args.user, args.schedule, dry_run=args.dry_run)
    except (FileNotFoundError, ValueError) as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1
    if args.dry_run:
        print(json.dumps(entry, ensure_ascii=False, indent=2))
    else:
        print(f"✅ 已注册 {entry['factor_code']} → {REGISTRY_PATH}")
        if not entry["incremental_ready"]:
            print("⚠️  incremental_ready=false (strategy.py 未参数化时间), schedule 字段已跳过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
