#!/usr/bin/env python3
"""初始化经验三级结构骨架 + 单策略经验笔记模板。

三级结构:
  .data/experience/INDEX.md                               — 团队总索引
  .data/experience/auto-strategy-replicate/{user}/SUMMARY.md             — 用户经验概要
  .data/experience/auto-strategy-replicate/{user}/entries/                — 单条经验详情
  .data/experience/auto-strategy-replicate/{user}/strategies/{name}_{ver}.md — 策略版本经验笔记
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from quant_core.experience import ExperienceStore


ROOT = Path(__file__).resolve().parents[5]
STRATEGY_STANDARD_DIR = ROOT / "strategy" / "standard"
CATALOG_PATH = STRATEGY_STANDARD_DIR / "catalog.yaml"
EXP_DIR = ROOT / ".data" / "experience"
DEFAULT_PIPELINE = "auto-strategy-replicate"


NOTE_TEMPLATE = """# EXPERIENCE NOTE — {strategy_name} / {version}

> 本文件记录该策略版本在复现完成后的经验沉淀。
> 由 `/auto-strategy-replicate:experience` 维护，摘要同步到 `SUMMARY.md` 和 `entries/`。

## 成功经验

- 待补充

## 失败经验

- 待补充

## 理论经验

- 待补充
"""


def load_standard_catalog() -> dict:
    """从 strategy/standard/catalog.yaml 加载标准化策略索引."""
    if not CATALOG_PATH.exists():
        return {"strategies": []}
    try:
        import yaml
    except Exception as exc:
        raise RuntimeError("缺少 PyYAML，无法读取 strategy/standard/catalog.yaml") from exc
    data = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8")) or {}
    if isinstance(data, dict):
        return data
    return {"strategies": []}


def find_strategy_entry(strategy_name: str) -> dict:
    """在 catalog 中查找策略条目."""
    data = load_standard_catalog()
    for entry in data.get("strategies", []):
        if entry.get("name") == strategy_name or entry.get("strategy_code") == strategy_name:
            return entry
    raise FileNotFoundError(f"strategy/standard/catalog.yaml 中未找到策略: {strategy_name}")


def detect_latest_version(strategy_name: str) -> str:
    entry = find_strategy_entry(strategy_name)
    version = entry.get("version")
    if version:
        return str(version)
    raise FileNotFoundError(f"策略没有可用版本: {strategy_name}")


VALID_DOMAINS = ("factor", "strategy", "shared")


def ensure_user_structure(user: str, pipeline: str = DEFAULT_PIPELINE) -> None:
    """确保 (pipeline, user) 目录和子目录存在 (委托 ExperienceStore)。"""
    store = ExperienceStore(pipeline=pipeline, artifact_kind="strategies")
    store.ensure_structure(user)
    strategies_dir = store.root / user / "strategies"
    strategies_dir.mkdir(parents=True, exist_ok=True)


def ensure_index() -> bool:
    """确保 INDEX.md 存在。"""
    index_path = EXP_DIR / "INDEX.md"
    if index_path.exists():
        return False
    now = datetime.now().strftime("%Y-%m-%d")
    index_path.write_text(
        f"""# 经验库索引

> 团队共 0 条经验 | 最后更新: {now}

| Pipeline | 用户 | 总数 | 成功 | 失败 | 理论 | 概要 |
|---|---|---|---|---|---|---|
""",
        encoding="utf-8",
    )
    return True


def ensure_note(
    strategy_name: str,
    version: str,
    user: str,
    pipeline: str = DEFAULT_PIPELINE,
) -> tuple[Path, bool]:
    """确保策略经验笔记存在。"""
    find_strategy_entry(strategy_name)

    strategies_dir = EXP_DIR / pipeline / user / "strategies"
    strategies_dir.mkdir(parents=True, exist_ok=True)
    note_path = strategies_dir / f"{strategy_name}_{version}.md"

    if note_path.exists():
        return note_path, False

    note_path.write_text(
        NOTE_TEMPLATE.format(strategy_name=strategy_name, version=version),
        encoding="utf-8",
    )
    return note_path, True


def main() -> int:
    parser = argparse.ArgumentParser(description="初始化经验三级结构骨架与策略经验笔记。")
    parser.add_argument("--strategy", help="策略名")
    parser.add_argument("--version", help="标准化版本，如 v1")
    parser.add_argument("--user", help="用户名（默认从 git config 获取）")
    parser.add_argument(
        "--domain",
        default=None,
        choices=VALID_DOMAINS,
        help="历史兼容参数: strategy/factor/shared; 新代码请用 --pipeline",
    )
    parser.add_argument(
        "--pipeline",
        default=None,
        help="经验管线名 (默认 auto-strategy-replicate; 例如未来 auto-strategy-*)",
    )
    args = parser.parse_args()

    user = args.user
    if not user:
        import subprocess
        try:
            user = subprocess.check_output(
                ["git", "config", "user.name"], text=True, cwd=ROOT
            ).strip()
        except Exception:
            import os
            user = os.environ.get("USER", "unknown")

    EXP_DIR.mkdir(parents=True, exist_ok=True)
    created_index = ensure_index()
    print(f"INDEX: {'created' if created_index else 'exists'} {EXP_DIR / 'INDEX.md'}")

    pipeline = args.pipeline or ExperienceStore.pipeline_for_domain(args.domain or "strategy")
    ensure_user_structure(user, pipeline)
    print(f"USER: {user} (pipeline={pipeline}) — structure ensured")

    if not args.strategy:
        return 0

    version = args.version or detect_latest_version(args.strategy)
    note_path, created_note = ensure_note(args.strategy, version, user, pipeline)
    print(f"NOTE: {'created' if created_note else 'exists'} {note_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
