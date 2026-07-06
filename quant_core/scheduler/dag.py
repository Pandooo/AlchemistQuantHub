"""dag — 拓扑装配与水位判定 (v1: matrix 层 stale 扫描; manifest 事件模式 M3 接入)。

raw→matrix 血缘事实源是状态库 matrix_contract (P12); factor 层的受影响判定
下放给 data/pipeline factor_standard CLI (affected-by-matrix / update-all 内部水位),
保持 quant_core 不反向依赖 data/pipeline 的分层约束。
"""
from __future__ import annotations

import json
from pathlib import Path

from quant_core.scheduler.config import PROJECT_ROOT


def matrix_names(matrix_root: Path | None = None) -> list[str]:
    """现存 base matrix 名单 (以池内 parquet 为准 — 只调度已物化的矩阵)。"""
    root = matrix_root or (PROJECT_ROOT / ".data" / "matrix")
    if not root.exists():
        return []
    return sorted(p.stem for p in root.glob("*.parquet"))


def stale_matrices(names: list[str] | None = None, matrix_root: Path | None = None) -> list[str]:
    """raw 水位一致性扫描: 返回过期 (需重建) 的 matrix 名单。

    检测异常的 matrix 一并视为 stale (重建即自愈注册/元数据类问题)。
    """
    from quant_core.matrix.matrix_updater import MatrixUpdater

    root = matrix_root or (PROJECT_ROOT / ".data" / "matrix")
    updater = MatrixUpdater(matrix_root=root)
    stale: list[str] = []
    for name in names or matrix_names(root):
        try:
            if updater.detect_stale(name):
                stale.append(name)
        except Exception:
            stale.append(name)
    return stale


def raw_to_matrices(raw_datasets: list[str]) -> list[str]:
    """manifest 事件模式: raw 数据集 → 受影响 matrix (契约 payload 反查)。"""
    from quant_core.state_index.db import get_session
    from quant_core.state_index.models import MatrixContract

    needles = [f"raw/{d}".rstrip("/") for d in raw_datasets]
    hits: set[str] = set()
    with get_session() as s:
        for contract in s.query(MatrixContract).all():
            payload = contract.payload_json or ""
            if any(n in payload for n in needles):
                try:
                    names = json.loads(contract.matrix_regex_json or "[]")
                except json.JSONDecodeError:
                    names = []
                hits.update(str(n) for n in names)
    return sorted(hits)
