"""materialization — 热数据 parquet 缓存 (AQH matrix-only)

把 MatrixAdapter 取出的 matrix 缓存到 .data/cache/_system_materialization/<code>.parquet,
加速二次读取。P3: 任何 cache 写盘必须用 parquet, 不再用 pickle。

完整 manifest + 增量 + pool 物化在 M2 接入数据源后再实现。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone

# Python 3.10 兼容: datetime.UTC 是 3.11+ 别名, 远端 GPU Pod 仍是 3.10。
UTC = timezone.utc
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixAdapter
from quant_core.runtime.cache_dir import materialization_cache_dir


@dataclass(frozen=True)
class MaterializationResult:
    output_root: str
    fields_written: list[str]
    field_count: int
    timestamp: str

    def to_dict(self) -> dict:
        return {
            "output_root": self.output_root,
            "fields_written": list(self.fields_written),
            "field_count": self.field_count,
            "timestamp": self.timestamp,
        }


def materialize(
    matrix_names: list[str],
    *,
    matrix_root: str | Path = ".data/matrix",
    output_root: str | Path | None = None,
    overwrite: bool = False,
) -> MaterializationResult:
    """把指定 matrix 物化为 parquet, 加速重复读取.

    Args:
        matrix_names: matrix 全名 list (field_registry 已弃用, 直接传 matrix 名)
        matrix_root: matrix 来源
        output_root: 物化落点 (默认 .data/cache/_system_materialization/)
        overwrite: 是否覆盖已存在 parquet
    """
    out_root = Path(output_root) if output_root else materialization_cache_dir()
    out_root.mkdir(parents=True, exist_ok=True)
    adapter = MatrixAdapter(matrix_root)

    written: list[str] = []
    for name in matrix_names:
        target = out_root / f"{name}.parquet"
        if target.exists() and not overwrite:
            written.append(name)
            continue
        try:
            df = adapter.get_matrix(name, warn_stale=False)
        except FileNotFoundError:
            continue
        df.to_parquet(target)
        written.append(name)

    manifest = {
        "format": "aqh_materialized_v2",
        "fields": sorted(written),
        "field_count": len(written),
        "timestamp": datetime.now(UTC).isoformat() + "Z",
    }
    (out_root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return MaterializationResult(
        output_root=str(out_root),
        fields_written=written,
        field_count=len(written),
        timestamp=manifest["timestamp"],
    )


def load_materialized(matrix_name: str, root: str | Path | None = None) -> pd.DataFrame:
    """从物化 parquet 加载 matrix (找不到 → 回落 MatrixAdapter).

    Args:
        matrix_name: matrix 全名 (field_registry 已弃用, 直接传 matrix 名)
    """
    out_root = Path(root) if root else materialization_cache_dir()
    parquet_path = out_root / f"{matrix_name}.parquet"
    if parquet_path.exists():
        return pd.read_parquet(parquet_path)
    # 回落
    return MatrixAdapter().get_matrix(matrix_name)
