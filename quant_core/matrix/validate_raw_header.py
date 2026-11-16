"""validate_raw_header — 校验 raw README.md 的 matrix_schema header.

用途:
  1. raw_to_matrix.convert() 自动调用 (缺 header 硬报错 + 修复模板)
  2. 独立运行: .venv/bin/python3 -m quant_core.matrix.validate_raw_header <readme_path>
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
    ann_date_is_year: bool = False
    ann_date_is_quarter: bool = False
    biz_date_is_year: bool = False
    biz_date_is_quarter: bool = False
    # Extended raw-role tags.  These are optional and keep old README headers
    # compatible, but give agents enough structure to map raw fields into
    # raw_to_matrix contracts without guessing.
    object1_col: str | None = None
    object2_col: str | None = None
    indicator_col: str | None = None
    value_col: str | None = None
    start_date_col: str | None = None
    end_date_col: str | None = None
    snapshot_date_col: str | None = None
    missing_semantics: str | None = None
    state_semantics: str | None = None
    vendor_computed: bool = False
    field_roles: dict[str, str] = field(default_factory=dict)
    # ── member / 区间型表 (2026-09-18) ───────────────────────────────
    #: 这张表**当前**的物理形态。interval = 一行一段区间 (指数成分/行业分类/
    #: 板块归属这类), daily = 已经是逐日。区间表的 ann/biz/symbol 是展开之后才有的,
    #: 写在区间表头上只会误导, 所以对 interval 不做那三项校验。
    storage: str = "daily"
    #: 区间 → 逐日 的中间层声明 {to, calendar, grain, persist}; 该层不持久化。
    expand: dict[str, Any] = field(default_factory=dict)
    #: 下游可选结构 (代码 pk 放在 matrix 的哪个位置), 见 matrix_schema_spec.md 2b。
    downstream_layouts: tuple[str, ...] = ()


_REQUIRED_FIELDS_TIME_SERIES = {"ann_date_col", "biz_date_col", "symbol_col", "form"}
_REQUIRED_FIELDS_SNAPSHOT = {"symbol_col", "form"}
_VALID_FORMS = {"OV", "OTV", "OOTV", "OTTV", "OTIV", "INDEX", "PENDING"}
_VALID_STORAGE = {"daily", "interval"}
_VALID_LAYOUTS = {"a_primary_per_matrix", "b_rank_third_index", "c_dual_column_index"}
_VALID_GRAIN = {"change_days", "all_trading_days"}


def _role(schema: dict[str, Any], role_name: str, *legacy_keys: str) -> str:
    roles = schema.get("field_roles") or {}
    if isinstance(roles, dict) and roles.get(role_name):
        return str(roles[role_name])
    for key in legacy_keys:
        if schema.get(key):
            return str(schema[key])
    return ""


def _optional_role(schema: dict[str, Any], role_name: str, *legacy_keys: str) -> str | None:
    value = _role(schema, role_name, *legacy_keys)
    return value or None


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
    field_roles = schema.get("field_roles") if isinstance(schema.get("field_roles"), dict) else {}
    if form == "OV":
        return MatrixSchema(
            ann_date_col="",
            biz_date_col="",
            symbol_col=_role(schema, "symbol", "symbol_col"),
            form="OV",
            object1_col=_optional_role(schema, "object1", "object1_col", "level0"),
            object2_col=_optional_role(schema, "object2", "object2_col", "level1"),
            indicator_col=_optional_role(schema, "indicator", "indicator_col"),
            value_col=_optional_role(schema, "value", "value_col", "field"),
            snapshot_date_col=_optional_role(schema, "snapshot_date", "snapshot_date_col"),
            missing_semantics=schema.get("missing_semantics"),
            state_semantics=schema.get("state_semantics"),
            vendor_computed=bool(schema.get("vendor_computed", False)),
            field_roles={str(k): str(v) for k, v in field_roles.items()},
            storage=str(schema.get("storage") or "daily"),
            expand=dict(schema.get("expand") or {}),
            downstream_layouts=tuple(schema.get("downstream_layouts") or ()),
        )
    return MatrixSchema(
        ann_date_col=_role(schema, "ann_date", "ann_date_col"),
        biz_date_col=_role(schema, "biz_date", "biz_date_col"),
        symbol_col=_role(schema, "symbol", "symbol_col"),
        form=form,
        ann_date_is_year=schema.get("ann_date_is_year", False),
        ann_date_is_quarter=schema.get("ann_date_is_quarter", False),
        biz_date_is_year=schema.get("biz_date_is_year", False),
        biz_date_is_quarter=schema.get("biz_date_is_quarter", False),
        object1_col=_optional_role(schema, "object1", "object1_col", "level0"),
        object2_col=_optional_role(schema, "object2", "object2_col", "level1"),
        indicator_col=_optional_role(schema, "indicator", "indicator_col"),
        value_col=_optional_role(schema, "value", "value_col", "field"),
        start_date_col=_optional_role(schema, "start_date", "start_date_col"),
        end_date_col=_optional_role(schema, "end_date", "end_date_col"),
        snapshot_date_col=_optional_role(schema, "snapshot_date", "snapshot_date_col"),
        missing_semantics=schema.get("missing_semantics"),
        state_semantics=schema.get("state_semantics"),
        vendor_computed=bool(schema.get("vendor_computed", False)),
        field_roles={str(k): str(v) for k, v in field_roles.items()},
        storage=str(schema.get("storage") or "daily"),
        expand=dict(schema.get("expand") or {}),
        downstream_layouts=tuple(schema.get("downstream_layouts") or ()),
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
            f"  ann_date_col: <事件/公告/可见日期列名>\n"
            f"  biz_date_col: <数据截止/归属期列名>\n"
            f"  symbol_col: <资产代码列名>\n"
            f"  form: OTV\n"
            f"---\n"
            f"参考: quant_core/matrix/references/matrix_schema_spec.md"
        )
    errors = []
    if schema.form not in _VALID_FORMS:
        errors.append(f"form={schema.form!r} 不合法, 取值: {_VALID_FORMS}")
    if schema.storage not in _VALID_STORAGE:
        errors.append(f"storage={schema.storage!r} 不合法, 取值: {sorted(_VALID_STORAGE)}")

    if schema.storage == "interval":
        # 区间表: 校验「主代码 / 成分代码 / 区间起」与展开声明, **不**校验
        # ann/biz/symbol —— 那三项是展开之后才有的, 见 matrix_schema_spec.md 2b
        if not schema.object1_col:
            errors.append("storage=interval 需要 field_roles.object1 (主代码)")
        if not schema.start_date_col:
            errors.append("storage=interval 需要 field_roles.start_date (区间起)")
        if not schema.object2_col and schema.state_semantics != "interval_state":
            errors.append("storage=interval 需要 field_roles.object2 (成分代码); "
                          "单代码的区间状态表请显式写 state_semantics: interval_state")
        exp = schema.expand or {}
        if not exp.get("calendar"):
            errors.append("storage=interval 需要 expand.calendar (用哪本交易日历展开)")
        if exp.get("grain") not in _VALID_GRAIN:
            errors.append(f"expand.grain={exp.get('grain')!r} 不合法, "
                          f"取值: {sorted(_VALID_GRAIN)}")
        if not schema.downstream_layouts:
            errors.append("storage=interval 需要 downstream_layouts 至少一项, "
                          f"取值: {sorted(_VALID_LAYOUTS)}")
        bad = [x for x in schema.downstream_layouts if x not in _VALID_LAYOUTS]
        if bad:
            errors.append(f"downstream_layouts 有非法取值 {bad}, "
                          f"取值: {sorted(_VALID_LAYOUTS)}")
        if errors:
            raise ValueError(
                f"[validate_raw_header] {readme_path} header 不合规:\n"
                + "\n".join(f"  - {e}" for e in errors)
            )
        return schema

    if schema.form in {"INDEX", "PENDING"}:
        if errors:
            raise ValueError(
                f"[validate_raw_header] {readme_path} header 不合规:\n"
                + "\n".join(f"  - {e}" for e in errors)
            )
        return schema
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
        print("Usage: python -m quant_core.matrix.validate_raw_header <readme_path>")
        sys.exit(1)
    try:
        schema = validate_header(sys.argv[1])
        print(f"PASS: {schema}")
    except ValueError as e:
        print(f"FAIL:\n{e}")
        sys.exit(2)
