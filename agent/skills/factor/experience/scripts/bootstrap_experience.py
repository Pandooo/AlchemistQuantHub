#!/usr/bin/env python3
"""初始化经验三级结构骨架 + 单因子经验笔记模板。

三级结构:
  .data/experience/INDEX.md                              — 团队总索引
  .data/experience/factor/{user}/SUMMARY.md              — 用户经验概要
  .data/experience/factor/{user}/entries/                 — 单条经验详情
  .data/experience/factor/{user}/strategies/{name}_{ver}.md — 因子版本经验笔记
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[5]
FACTOR_STANDARD_DIR = ROOT / "factor" / "standard"
CATALOG_PATH = FACTOR_STANDARD_DIR / "catalog.yaml"
EXP_DIR = ROOT / ".data" / "experience"


NOTE_TEMPLATE = """# EXPERIENCE NOTE — {strategy_name} / {version}

> 本文件记录该因子版本在复现完成后的经验沉淀。
> 由 `/auto-factor:experience` 维护，摘要同步到 `SUMMARY.md` 和 `entries/`。

## 成功经验

- 待补充

## 失败经验

- 待补充

## 理论经验

- 待补充
"""


def load_standard_catalog() -> dict:
    """从 factor/standard/catalog.yaml 加载标准化因子索引."""
    if not CATALOG_PATH.exists():
        return {"factors": []}
    try:
        import yaml
    except Exception as exc:
        raise RuntimeError("缺少 PyYAML，无法读取 factor/standard/catalog.yaml") from exc
    data = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8")) or {}
    if isinstance(data, dict):
        return data
    return {"factors": []}


def find_factor_entry(factor_name: str) -> dict:
    """在 catalog 中查找因子条目."""
    data = load_standard_catalog()
    for entry in data.get("factors", []):
        if entry.get("name") == factor_name or entry.get("factor_code") == factor_name:
            return entry
    raise FileNotFoundError(f"factor/standard/catalog.yaml 中未找到因子: {factor_name}")


def detect_latest_version(factor_name: str) -> str:
    entry = find_factor_entry(factor_name)
    version = entry.get("version")
    if version:
        return str(version)
    raise FileNotFoundError(f"因子没有可用版本: {factor_name}")


VALID_DOMAINS = ("factor", "strategy", "shared")


def _domain_dir(domain: str) -> Path:
    if domain not in VALID_DOMAINS:
        raise ValueError(f"无效 domain: {domain} (允许: {VALID_DOMAINS})")
    return EXP_DIR / domain


def ensure_user_structure(user: str, domain: str = "factor") -> None:
    """确保 (domain, user) 目录和子目录存在。"""
    user_dir = _domain_dir(domain) / user
    (user_dir / "entries").mkdir(parents=True, exist_ok=True)
    (user_dir / "strategies").mkdir(parents=True, exist_ok=True)

    summary_path = user_dir / "SUMMARY.md"
    if not summary_path.exists():
        now = datetime.now().strftime("%Y-%m-%d")
        summary_path.write_text(
            f"""---
user: {user}
total: 0
success: 0
failure: 0
theory: 0
last_updated: {now}
---

# {user} — 经验概要

> 共 0 条经验 | 成功 0 | 失败 0 | 理论 0

## 条目索引

| 标签 | 类别 | 来源因子 | 文件 |
|------|------|---------|------|
""",
            encoding="utf-8",
        )


def ensure_index() -> bool:
    """确保 INDEX.md 存在。"""
    index_path = EXP_DIR / "INDEX.md"
    if index_path.exists():
        return False
    now = datetime.now().strftime("%Y-%m-%d")
    index_path.write_text(
        f"""# 经验库索引

> 团队共 0 条经验 | 最后更新: {now}

| 用户 | 总数 | 成功 | 失败 | 理论 | 概要 |
|------|------|------|------|------|------|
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
    # 全用户扫描
    for user_dir in research_root.iterdir():
        if user_dir.is_dir() and (user_dir / factor_name / "SPEC.md").exists():
            return True
    return False


def ensure_note(factor_name: str, version: str, user: str, domain: str = "factor") -> tuple[Path, bool]:
    """确保因子经验笔记存在。

    查找顺序:
    1. factor/standard/catalog.yaml (standard 已入库)
    2. factor/research/<user>/<factor_name>/SPEC.md (research 阶段)
    任一存在则允许创建; 均不存在则报错.
    """
    try:
        find_factor_entry(factor_name)
    except FileNotFoundError:
        if not _has_research_dir(factor_name, user):
            raise FileNotFoundError(
                f"未在 factor/standard/catalog.yaml 找到 {factor_name}, "
                f"且 factor/research/{user}/{factor_name}/SPEC.md 也不存在; "
                f"请先 spec 或确认 factor_name 拼写"
            )
        # research 阶段, 静默通过, 走 research 路径创建 note

    # 兼容老目录名: 优先 factors/ (新), 回退 strategies/ (老)
    base_dir = _domain_dir(domain) / user
    factors_dir = base_dir / "factors"
    strategies_dir = base_dir / "strategies"
    target_dir = factors_dir if factors_dir.exists() else strategies_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    note_path = target_dir / f"{factor_name}_{version}.md"

    if note_path.exists():
        return note_path, False

    note_path.write_text(
        NOTE_TEMPLATE.format(strategy_name=factor_name, version=version),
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
        default="factor",
        choices=VALID_DOMAINS,
        help="经验域 (factor=auto-factor 类, strategy=auto-strategy 类, shared=跨域共享; 默认 factor)",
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

    ensure_user_structure(user, args.domain)
    print(f"USER: {user} (domain={args.domain}) — structure ensured")

    if not args.factor_name:
        return 0

    version = args.version or detect_latest_version(args.factor_name)
    note_path, created_note = ensure_note(args.factor_name, version, user, args.domain)
    print(f"NOTE: {'created' if created_note else 'exists'} {note_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
