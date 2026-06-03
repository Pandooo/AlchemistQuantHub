"""quant_core.utils.round_manager — 因子/策略 research 流程的迭代轮次目录管理.

约定:
- 每次 construct / backtest / align 在 `<research_dir>/rounds/r{N+1}/` 创建新轮次, 不覆盖历史
- `rounds/latest` symlink 永远指向最新轮次
- `_metadata.json` 累积记录各 phase 状态 (construct/backtest_factors/backtest_strategies/align_full ...)

用法:
    from quant_core.utils.round_manager import (
        next_round_dir, get_current_round_dir, save_round_metadata,
    )

    round_dir = next_round_dir(f"factor/research/{user}/{name}")
    save_round_metadata(
        round_dir,
        spec_version="v0.1.0",
        phases={"construct": "done"},
        factor_codes=["MAIN_FACTOR", "SUB_A"],
    )

注: 本工具仅管理 rounds/r{N}/ 目录骨架; 不读不写 .data/* (P3 数据三层与本工具解耦).
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path


def next_round_dir(base_dir: str | Path) -> Path:
    """在 `base_dir/rounds/` 下创建下一轮 r{N+1} 目录, 更新 `latest` symlink.

    Args:
        base_dir: 研究根目录, e.g. `factor/research/{user}/{name}/`

    Returns:
        新轮次目录绝对路径, e.g. `factor/research/{user}/{name}/rounds/r3/`
    """
    rounds_dir = Path(base_dir) / "rounds"
    rounds_dir.mkdir(parents=True, exist_ok=True)
    existing = [
        int(m.group(1))
        for d in rounds_dir.iterdir()
        if d.is_dir() and (m := re.match(r"^r(\d+)$", d.name))
    ]
    next_n = max(existing, default=0) + 1
    round_dir = rounds_dir / f"r{next_n}"
    round_dir.mkdir(parents=True, exist_ok=True)
    set_latest_round_dir(round_dir)
    return round_dir


def set_latest_round_dir(round_dir: str | Path) -> Path:
    """Set `rounds/latest` to an existing `rounds/r{N}` directory.

    This is used by phases that reuse an already-created round (for example
    backtest or manual align checkpoints) so the research directory keeps the
    same latest-round contract as `next_round_dir()`.
    """
    round_dir = Path(round_dir)
    if not round_dir.is_dir():
        raise FileNotFoundError(f"round directory does not exist: {round_dir}")
    if not re.match(r"^r\d+$", round_dir.name):
        raise ValueError(f"round directory name must be r{{N}}: {round_dir.name}")
    if round_dir.parent.name != "rounds":
        raise ValueError(f"round directory must be under rounds/: {round_dir}")

    latest = round_dir.parent / "latest"
    if latest.is_dir() and not latest.is_symlink():
        raise IsADirectoryError(f"latest path is a directory: {latest}")
    if latest.is_symlink() or latest.exists():
        latest.unlink()
    latest.symlink_to(round_dir.name)
    return latest


def repair_latest_round(base_dir: str | Path) -> Path | None:
    """Point `rounds/latest` to the highest numeric round, if any exists."""
    rounds_dir = Path(base_dir) / "rounds"
    if not rounds_dir.exists():
        return None
    existing = sorted(
        [d for d in rounds_dir.iterdir() if d.is_dir() and re.match(r"^r\d+$", d.name)],
        key=lambda d: int(d.name[1:]),
    )
    if not existing:
        return None
    return set_latest_round_dir(existing[-1])


def get_current_round_dir(base_dir: str | Path) -> Path | None:
    """获取当前 (最新) 轮次目录; 不存在返回 None.

    优先读 `rounds/latest` symlink; 不存在时扫最大 N.
    """
    rounds_dir = Path(base_dir) / "rounds"
    if not rounds_dir.exists():
        return None
    latest = rounds_dir / "latest"
    if latest.is_symlink():
        return latest.resolve()
    existing = sorted(
        [d for d in rounds_dir.iterdir() if d.is_dir() and re.match(r"^r\d+$", d.name)],
        key=lambda d: int(d.name[1:]),
    )
    return existing[-1] if existing else None


def save_round_metadata(
    round_dir: str | Path,
    *,
    spec_version: str | None = None,
    phases: dict[str, str] | None = None,
    factor_codes: list[str] | None = None,
    strategy_codes: list[str] | None = None,
    backtest_suspect: bool | None = None,
    suspect_breaches: list[dict] | None = None,
    **extras,
) -> Path:
    """读 `<round_dir>/_metadata.json`, 增量 merge 入参字段, 原子写回, 返回 json 路径.

    Args:
        round_dir: 轮次目录路径 (e.g. `rounds/r1/`)
        spec_version: SPEC 版本号 (None 不动)
        phases: 各阶段状态 {phase_key → done/pending/skipped/in_progress}
                **浅 merge** (旧 key 未传则保留)
        factor_codes: 因子代码列表 (None 不动, 非 None 整体替换)
        strategy_codes: 策略代码列表 (同上)
        backtest_suspect: 业务嗅探 SUSPECT 标记 (None 不动)
        suspect_breaches: SUSPECT 违规明细列表
        **extras: 任意额外字段透传写入根

    Returns:
        _metadata.json 文件路径

    行为:
        - phases 字段做浅 merge
        - 列表/bool 字段 None 不覆盖, 非 None 整体替换
        - 自动维护 created_at (首次) 与 last_updated_at
        - 文件不存在自动新建; 含原子写 (tmp + rename)
    """
    round_dir = Path(round_dir)
    meta_path = round_dir / "_metadata.json"
    round_num = int(round_dir.name[1:]) if re.match(r"^r\d+$", round_dir.name) else 0
    now_iso = datetime.now().isoformat(timespec="seconds")

    if meta_path.exists():
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
    else:
        meta = {
            "round": round_num,
            "created_at": now_iso,
        }

    if spec_version is not None:
        meta["spec_version"] = spec_version
    if phases:
        meta.setdefault("phases", {}).update(phases)
    if factor_codes is not None:
        meta["factor_codes"] = list(factor_codes)
    if strategy_codes is not None:
        meta["strategy_codes"] = list(strategy_codes)
    if backtest_suspect is not None:
        meta["backtest_suspect"] = bool(backtest_suspect)
    if suspect_breaches is not None:
        meta["suspect_breaches"] = list(suspect_breaches)
    for k, v in extras.items():
        meta[k] = v
    meta["last_updated_at"] = now_iso

    tmp_path = meta_path.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, default=str)
    tmp_path.replace(meta_path)
    return meta_path
