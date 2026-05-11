"""materialization — 热数据 parquet 缓存 (AQH matrix-only)

把 MatrixAdapter 取出的 matrix 缓存到 .data/cache/_system_materialization/<code>.parquet,
加速二次读取。P3: 任何 cache 写盘必须用 parquet, 不再用 pickle。

完整 CQ 风格 manifest + 增量 + pool 物化在 M2 接入数据源后再实现。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.adapter.matrix_query import MatrixAdapter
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
    field_codes: list[str],
    *,
    matrix_root: str | Path = ".data/matrix",
    output_root: str | Path | None = None,
    overwrite: bool = False,
) -> MaterializationResult:
    """把指定字段的 matrix 物化为 parquet, 加速重复读取。

    Args:
        field_codes: 字段 code list (从 field_registry 取 matrix_name)
        matrix_root: matrix 来源
        output_root: 物化落点 (默认 .data/cache/_system_materialization/)
        overwrite: 是否覆盖已存在 parquet
    """
    from quant_core.data.field_registry import get_data_field_spec

    out_root = Path(output_root) if output_root else materialization_cache_dir()
    out_root.mkdir(parents=True, exist_ok=True)
    adapter = MatrixAdapter(matrix_root)

    written: list[str] = []
    for code in field_codes:
        spec = get_data_field_spec(code)
        if spec is None or not spec.matrix_name:
            continue
        target = out_root / f"{code}.parquet"
        if target.exists() and not overwrite:
            written.append(code)
            continue
        try:
            df = adapter.get_matrix(spec.matrix_name, warn_stale=False)
        except FileNotFoundError:
            continue
        df.to_parquet(target)
        written.append(code)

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


def load_materialized(field_code: str, root: str | Path | None = None) -> pd.DataFrame:
    """从物化 parquet 加载字段 (找不到 → 回落 MatrixAdapter)。"""
    out_root = Path(root) if root else materialization_cache_dir()
    parquet_path = out_root / f"{field_code}.parquet"
    if parquet_path.exists():
        return pd.read_parquet(parquet_path)
    # 回落
    from quant_core.data.field_registry import get_data_field_spec

    spec = get_data_field_spec(field_code)
    if spec is None or not spec.matrix_name:
        raise FileNotFoundError(f"未物化字段 {field_code}, 且 field_registry 无 matrix_name 映射")
    return MatrixAdapter().get_matrix(spec.matrix_name)
