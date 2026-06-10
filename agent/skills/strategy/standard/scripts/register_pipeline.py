#!/usr/bin/env python3
"""把标准化策略注册到 StateIndex (SKILL §6.1).

调用方: standardize.py 内部 Step 10.

用法:
    .venv/bin/python3 agent/skills/strategy/standard/scripts/register_pipeline.py \\
        .data/strategy/code/momentum/momentum_hs300/v1/ \\
        --user panyue \\
        --schedule "30 21 * * *"
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[5]


def check_incremental_ready(strategy_py_path: Path) -> bool:
    """检查 strategy.py 是否含 4 个时间环境变量 (incremental_ready 判据)."""
    text = strategy_py_path.read_text(encoding="utf-8")
    return all(v in text for v in (
        "AQH_STRATEGY_START_YEAR", "AQH_STRATEGY_END_YEAR",
        "AQH_STRATEGY_EVAL_START", "AQH_STRATEGY_EVAL_END",
    ))


def parse_matrix_inputs(strategy_py_path: Path) -> list[dict]:
    """从 strategy.py 解析 Dependency('field', ...) 引用的 matrix 字段."""
    import re
    text = strategy_py_path.read_text(encoding="utf-8")
    pattern = re.compile(r"Dependency\(\s*[\"']([^\"']+)[\"']")
    fields = pattern.findall(text)
    return [{"field": f} for f in fields]


def parse_cache_inputs(strategy_py_path: Path) -> list[dict]:
    """从 strategy.py 解析 cache_inputs = (CacheRef(...), ...) 元组."""
    import re
    text = strategy_py_path.read_text(encoding="utf-8")
    pattern = re.compile(
        r"CacheRef\(\s*user\s*=\s*[\"']([^\"']+)[\"']\s*,"
        r"\s*factor_name\s*=\s*[\"']([^\"']+)[\"']\s*,"
        r"\s*indicator\s*=\s*[\"']([^\"']+)[\"']\s*\)"
    )
    return [{"user": m.group(1), "factor_name": m.group(2), "indicator": m.group(3)}
            for m in pattern.finditer(text)]


def _parse_strategy_code_from_py(strategy_py: Path) -> str | None:
    """从 strategy.py AST 提取 Strategy.strategy_code 属性值."""
    text = strategy_py.read_text(encoding="utf-8")
    m = re.search(r"strategy_code\s*=\s*[\"']([^\"']+)[\"']", text)
    return m.group(1) if m else None


def register(standard_path: Path, user: str, schedule: str = "30 21 * * *", *, dry_run: bool = False) -> dict:
    strategy_py = standard_path / "strategy.py"
    tags_path = standard_path / "tags.yaml"
    if not all(p.exists() for p in (strategy_py, tags_path)):
        raise FileNotFoundError(f"标准包不完整 (缺 strategy.py / tags.yaml): {standard_path}")

    tags = yaml.safe_load(tags_path.read_text(encoding="utf-8"))

    strategy_code = tags.get("strategy_code") or _parse_strategy_code_from_py(strategy_py)
    if not strategy_code:
        raise ValueError("无法从 tags.yaml / strategy.py 确定 strategy_code")

    matrix_inputs = parse_matrix_inputs(strategy_py)
    cache_inputs = parse_cache_inputs(strategy_py)
    incremental_ready = check_incremental_ready(strategy_py)

    strategy_name = standard_path.parent.name  # <name>/v{N}/ -> name
    category = tags.get("category", standard_path.parent.parent.name)
    cache_root = ".data/strategy/result/"

    entry = {
        "strategy_code": strategy_code,
        "name": strategy_name,
        "standard_path": str(standard_path.relative_to(ROOT)),
        "user": user,
        "cache_root": cache_root,
        "indicators": ["nav", "returns", "positions"],
        "matrix_inputs": matrix_inputs,
        "cache_inputs": cache_inputs,
        "incremental_ready": incremental_ready,
        "schedule": schedule if incremental_ready else None,
        "origin": tags.get("origin"),
        "category": category,
        "registered_at": date.today().isoformat(),
    }

    if dry_run:
        return entry

    from quant_core.state_index.scanner import scan_strategy_standard
    scan_strategy_standard()
    return entry


def main() -> int:
    parser = argparse.ArgumentParser(description="注册标准化策略到数据管线")
    parser.add_argument("standard_path", type=Path)
    parser.add_argument("--user", required=True)
    parser.add_argument("--schedule", default="30 21 * * *", help="cron 表达式 (默认每日 21:30, 在因子 21:00 后)")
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
        print(f"✅ 已注册 {entry['strategy_code']} → StateIndex")
        if not entry["incremental_ready"]:
            print("⚠️  incremental_ready=false (strategy.py 未参数化时间), schedule 字段已跳过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
