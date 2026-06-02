"""validate_raw_header — 校验 raw README.md 的 matrix_schema header.

用途:
  1. raw_to_matrix.convert() 自动调用 (缺 header 硬报错 + 修复模板)
  2. 独立运行: .venv/bin/python3 -m quant_core.data.adapter.validate_raw_header <readme_path>
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class MatrixSchema:
    ann_date_col: str
    biz_date_col: str
    symbol_col: str
    form: str
    biz_date_is_year: bool = False
    biz_date_is_quarter: bool = False


_REQUIRED_FIELDS_TIME_SERIES = {"ann_date_col", "biz_date_col", "symbol_col", "form"}
_REQUIRED_FIELDS_SNAPSHOT = {"symbol_col", "form"}
_VALID_FORMS = {"OV", "OTV", "OOTV", "OTTV", "OTIV"}


def parse_header(readme_path: str | Path) -> MatrixSchema | None:
    """解析 README.md 的 YAML frontmatter, 返回 MatrixSchema 或 None (无 header)."""
    readme_path = Path(readme_path)
    if not readme_path.exists():
        return None
    text = readme_path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return None
    try:
        end = text.index("---", 3)
    except ValueError:
        return None
    header = yaml.safe_load(text[3:end])
    if not isinstance(header, dict):
        return None
    schema = header.get("matrix_schema")
    if not schema or not isinstance(schema, dict):
        return None
    form = schema.get("form", "OTV")
    if form == "OV":
        return MatrixSchema(
            ann_date_col="",
            biz_date_col="",
            symbol_col=schema.get("symbol_col", ""),
            form="OV",
        )
    return MatrixSchema(
        ann_date_col=schema.get("ann_date_col", ""),
        biz_date_col=schema.get("biz_date_col", ""),
        symbol_col=schema.get("symbol_col", ""),
        form=form,
        biz_date_is_year=schema.get("biz_date_is_year", False),
        biz_date_is_quarter=schema.get("biz_date_is_quarter", False),
    )


def validate_header(readme_path: str | Path) -> MatrixSchema:
    """校验 header 完整性, 缺失时抛出带修复模板的错误."""
    schema = parse_header(readme_path)
    if schema is None:
        raise ValueError(
            f"[validate_raw_header] {readme_path} 无 matrix_schema header.\n"
            f"请在 README.md 顶部添加 YAML frontmatter:\n"
            f"---\n"
            f"matrix_schema:\n"
            f"  ann_date_col: <公告/可见日期列名>\n"
            f"  biz_date_col: <业务/报告期列名>\n"
            f"  symbol_col: <资产代码列名>\n"
            f"  form: OTV\n"
            f"---\n"
            f"参考: quant_core/data/adapter/references/matrix_schema_spec.md"
        )
    errors = []
    if schema.form not in _VALID_FORMS:
        errors.append(f"form={schema.form!r} 不合法, 取值: {_VALID_FORMS}")
    if schema.form != "OV":
        for f in ("ann_date_col", "biz_date_col", "symbol_col"):
            if not getattr(schema, f):
                errors.append(f"{f} 不能为空")
    else:
        if not schema.symbol_col:
            errors.append("OV 形态需要 symbol_col")
    if errors:
        raise ValueError(
            f"[validate_raw_header] {readme_path} header 不合规:\n"
            + "\n".join(f"  - {e}" for e in errors)
        )
    return schema


def find_readme(raw_path: str | Path) -> Path | None:
    """在 raw_path 及其父目录中查找 README.md (在 .data/raw/ 范围内)."""
    raw_path = Path(raw_path)
    if raw_path.is_file():
        raw_path = raw_path.parent
    for d in [raw_path] + list(raw_path.parents):
        candidate = d / "README.md"
        if candidate.exists() and ".data/raw" in str(candidate):
            return candidate
        if d.name == "raw":
            break
    return None


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python -m quant_core.data.adapter.validate_raw_header <readme_path>")
        sys.exit(1)
    try:
        schema = validate_header(sys.argv[1])
        print(f"PASS: {schema}")
    except ValueError as e:
        print(f"FAIL:\n{e}")
        sys.exit(2)
