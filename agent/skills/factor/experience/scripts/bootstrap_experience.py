#!/usr/bin/env python3
"""初始化经验三级结构骨架 + 单因子经验笔记模板。

三级结构:
  .data/experience/INDEX.md                              — 团队总索引
  .data/experience/auto-factor-replicate/{user}/SUMMARY.md              — 用户经验概要
  .data/experience/auto-factor-replicate/{user}/entries/                 — 单条经验详情
  .data/experience/auto-factor-replicate/{user}/factors/{name}_{ver}.md  — 因子版本经验笔记
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from quant_core.experience import ExperienceStore


ROOT = Path(__file__).resolve().parents[5]
EXP_DIR = ROOT / ".data" / "experience"
DEFAULT_PIPELINE = "auto-factor-replicate"


NOTE_TEMPLATE = """# EXPERIENCE NOTE — {factor_name} / {version}

> 本文件记录该因子版本在复现完成后的经验沉淀。
> 由 `/auto-factor-replicate:experience` 维护，摘要同步到 `SUMMARY.md` 和 `entries/`。

## 成功经验

- 待补充

## 失败经验

- 待补充

## 理论经验

- 待补充
"""


def load_standard_catalog() -> dict:
    """从 StateIndex 加载标准化因子索引."""
    from quant_core.state_index import query
    entities = query.list_entities("factor_standard", active_only=True)
    factors = [
        {
            "factor_code": e.get("entity_code", ""),
            "name": e.get("entity_code", "").lower(),
            "category": e.get("category", ""),
            "version": e.get("version", ""),
            "standard_path": e.get("source_path", ""),
            "origin": e.get("origin", ""),
        }
        for e in entities
    ]
    return {"factors": factors}


def find_factor_entry(factor_name: str) -> dict:
    """在 StateIndex / catalog 中查找因子条目."""
    data = load_standard_catalog()
    for entry in data.get("factors", []):
        if entry.get("name") == factor_name or entry.get("factor_code") == factor_name:
            return entry
    raise FileNotFoundError(f"StateIndex 中未找到因子: {factor_name}")


def detect_latest_version(factor_name: str) -> str:
    entry = find_factor_entry(factor_name)
    version = entry.get("version")
    if version:
        return str(version)
    raise FileNotFoundError(f"因子没有可用版本: {factor_name}")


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


def _has_research_dir(factor_name: str, user: str | None = None) -> bool:
    """探测 factor/research/<user?>/<factor_name>/SPEC.md 是否存在."""
    research_root = Path("factor/research")
    if not research_root.exists():
        return False
    if user:
        return (research_root / user / factor_name / "SPEC.md").exists()
    for user_dir in research_root.iterdir():
        if user_dir.is_dir() and (user_dir / factor_name / "SPEC.md").exists():
            return True
    return False


def ensure_note(
    factor_name: str,
    version: str,
    user: str,
    pipeline: str = DEFAULT_PIPELINE,
) -> tuple[Path, bool]:
    """确保因子经验笔记存在。"""
    try:
        find_factor_entry(factor_name)
    except FileNotFoundError:
        if not _has_research_dir(factor_name, user):
            raise FileNotFoundError(
                f"未在 StateIndex 找到 {factor_name}, "
                f"且 factor/research/{user}/{factor_name}/SPEC.md 也不存在; "
                f"请先 spec 或确认 factor_name 拼写"
            )

    base_dir = EXP_DIR / pipeline / user
    target_dir = base_dir / "factors"
    target_dir.mkdir(parents=True, exist_ok=True)
    note_path = target_dir / f"{factor_name}_{version}.md"

    if note_path.exists():
        return note_path, False

    note_path.write_text(
        NOTE_TEMPLATE.format(factor_name=factor_name, version=version),
        encoding="utf-8",
    )
    return note_path, True


def main() -> int:
    parser = argparse.ArgumentParser(description="初始化经验三级结构骨架与因子经验笔记。")
    parser.add_argument("--strategy", dest="factor_name", help="因子名 (历史命名, 建议用 --factor)")
    parser.add_argument("--factor", dest="factor_name", help="因子名 (推荐, 与 --strategy 等价 alias)")
    parser.add_argument("--version", help="标准化版本，如 v1; research 阶段可任填 (如 v0.3.0_draft)")
    parser.add_argument("--user", help="用户名（默认从 git config 获取）")
    parser.add_argument(
        "--domain",
        default=None,
        choices=("factor", "strategy", "shared"),
        help="历史兼容参数: factor/strategy/shared; 新代码请用 --pipeline",
    )
    parser.add_argument(
        "--pipeline",
        default=None,
        help="经验管线名 (默认 auto-factor-replicate; 例如未来 auto-factor-by-artirx)",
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

    pipeline = args.pipeline or ExperienceStore.pipeline_for_domain(args.domain)
    store = ExperienceStore(pipeline=pipeline, artifact_kind="factors")
    store.ensure_structure(user)
    print(f"USER: {user} (pipeline={pipeline}, domain={store.domain}) — structure ensured")

    if not args.factor_name:
        return 0

    version = args.version or detect_latest_version(args.factor_name)
    note_path, created_note = ensure_note(args.factor_name, version, user, pipeline)
    print(f"NOTE: {'created' if created_note else 'exists'} {note_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
