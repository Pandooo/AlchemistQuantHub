"""raw_to_matrix — 主入口: load_raw → 路由 form_handler → 落 matrix + .md。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from quant_core.data.adapter.form_handlers import HANDLERS
from quant_core.data.adapter.md_generator import (
    AlternativeRefs,
    Limits,
    MatrixMd,
    RawUsage,
    SourceInfo,
    auto_alternatives_4_1,
    auto_alternatives_4_2,
)

FormType = Literal["OV", "OTV", "OOTV", "OTTV", "OTIV"]


def convert(
    *,
    raw_df: pd.DataFrame,
    matrix_name: str,
    form: FormType,
    fields_spec: dict[str, Any],
    md_meta: dict[str, Any],
    matrix_root: str | Path = ".data/matrix",
    user: str = "agent",
    version: str = "v1",
) -> list[Path]:
    """raw → matrix 转换 + .md 4 节落地。

    Args:
        raw_df: 原始 DataFrame (来自 raw 层 load)
        matrix_name: 目标 matrix 名 (规范: source_region_asset_cat_type_indicator)
                     OTIV 可含 <indicator> 占位符
        form: 5 形态之一
        fields_spec: 转换参数 — handler.fit(spec) 接收
        md_meta: matrix .md 的 4 节信息 (字段对应 md_generator.MatrixMd)
        matrix_root: matrix 落地根
        user / version: 元数据
    Returns:
        落地 .parquet 文件路径 list (OTIV 多个, 其他单个)
    """
    handler_cls = HANDLERS.get(form)
    if handler_cls is None:
        raise ValueError(f"未知 form: {form}, 应为 {list(HANDLERS)}")
    handler = handler_cls()
    if len(raw_df) == 0:
        raise ValueError(f"raw_df 为空, 无法转换为 matrix={matrix_name}")
    fitted = handler.fit(raw_df, fields_spec)
    handler.validate(fitted)

    parquet_paths = handler.write(fitted, matrix_name, matrix_root)
    if isinstance(parquet_paths, Path):
        parquet_paths = [parquet_paths]

    md_root = Path(matrix_root)
    md_root.mkdir(parents=True, exist_ok=True)
    for parquet_path in parquet_paths:
        actual_name = parquet_path.stem
        si = SourceInfo(
            matrix_source=md_meta.get("matrix_source", ""),
            transform_desc=md_meta.get("transform_desc", f"{form} form fit"),
            initialized_at=md_meta.get("initialized_at") or datetime.now(UTC).date().isoformat(),
            updated_at=md_meta.get("updated_at") or datetime.now(UTC).date().isoformat(),
            initialized_by=md_meta.get("initialized_by", user),
            version=version,
            update_reason=md_meta.get("update_reason", "初始化"),
        )
        ru = RawUsage(
            raw_path=md_meta.get("raw_path", ""),
            raw_fields=list(md_meta.get("raw_fields", [])),
            extract_snippet=md_meta.get("extract_snippet", ""),
        )
        lm = Limits(
            scope=md_meta.get("scope", "A 股"),
            time_range=md_meta.get("time_range", "2010-01-01 - present"),
            adjusted=md_meta.get("adjusted", "不复权"),
            frequency=md_meta.get("frequency", "1d"),
            known_limitations=list(md_meta.get("known_limitations", [])),
        )
        alt = AlternativeRefs(
            same_type_diff_source=md_meta.get("same_type_diff_source")
            or auto_alternatives_4_1(actual_name, matrix_root),
            same_source_other=md_meta.get("same_source_other")
            or auto_alternatives_4_2(actual_name, matrix_root),
        )
        md = MatrixMd(
            matrix_name=actual_name,
            source_info=si,
            raw_usage=ru,
            limits=lm,
            alternatives=alt,
        )
        md.write(matrix_root)
    return parquet_paths
