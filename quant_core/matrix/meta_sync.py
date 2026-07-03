"""Matrix 类属性 → md_meta / StateIndex 同步 (对齐 quant_core.factor.meta_sync)。

不新写任何 .md 渲染逻辑: ``md_meta_from_matrix_class`` 只把 ``BaseMatrix`` 子类的
类属性映射成 ``md_meta`` dict, 交给现有 ``MatrixBuilder`` (内部 ``_write_matrix_md``
/ ``raw_to_matrix.convert``) 用 ``md_generator.MatrixMd`` 渲染 4 节。

``time_range`` 不在此填 — 由 build frame 实际范围覆盖 (builder ``_frame_time_range``
/ convert 全量铁律自动推断)。

``extract_matrix_meta`` 做 AST 抽类属性 (供审计/回填), 对齐 factor 的 extract_meta。
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from quant_core.matrix.base import BaseMatrix, MatrixOutput

# 抽取的字符串类属性 (AST 回填/审计用)
STR_META_KEYS: tuple[str, ...] = (
    "matrix_name",
    "matrix_class",
    "source",
    "author",
    "version",
    "matrix_source",
    "transform_desc",
    "derivation",
    "owner_code",
    "rebuild_hint",
    "scope",
    "adjusted",
    "frequency",
)


def md_meta_from_matrix_class(
    cls: type[BaseMatrix],
    *,
    output: MatrixOutput | None = None,
) -> dict[str, Any]:
    """把 BaseMatrix 子类属性映射成 MatrixBuilder 消费的 md_meta dict。

    Args:
        cls: BaseMatrix 子类。
        output: 多产出场景下当前产出的 MatrixOutput (应用 md_overrides)。
    """
    meta = cls.metadata()
    defn = cls.definition()
    is_factor = meta.matrix_class == "factor"

    upstream = [dep.ref for dep in defn.dependencies if dep.ref_type == "matrix"]
    if is_factor:
        raw_path = ""
        raw_fields = list(upstream)
    else:
        raw_path = _primary_raw_path(cls, defn)
        raw_fields = _raw_fields(defn)
        if not raw_path and upstream:
            # source_normalized 纯 matrix 派生 (如 adj 价格): §2 用上游 matrix 表达
            # (对齐契约 derived 路径的 md_meta 行为: raw_path=parent parquet, raw_fields=上游名)
            raw_path = f".data/matrix/{upstream[0]}.parquet"
            raw_fields = list(upstream)

    from datetime import UTC, datetime

    today = datetime.now(UTC).date().isoformat()
    md_meta: dict[str, Any] = {
        "initialized_at": today,  # 与契约路径对齐: 每次重建刷新为构建日
        "updated_at": today,
        "matrix_source": meta.matrix_source,
        "transform_desc": meta.transform_desc or "class-based matrix build",
        "matrix_class": meta.matrix_class,
        "derivation": meta.derivation,
        "owner_code": meta.owner_code,
        "rebuild_hint": meta.rebuild_hint or _default_rebuild_hint(meta.matrix_name),
        "initialized_by": meta.author or "agent",
        "raw_path": raw_path,
        "raw_fields": raw_fields,
        "extract_snippet": f"class {cls.__name__}(BaseMatrix) — quant_core.matrix.MatrixRunner",
        "scope": meta.scope,
        "adjusted": meta.adjusted,
        "frequency": meta.frequency,
        "known_limitations": list(meta.known_limitations),
        "same_type_diff_source": list(meta.same_type_diff_source),
        "same_source_other": list(meta.same_source_other),
        "upstream_matrices": upstream,
    }
    if output is not None:
        md_meta.update(dict(output.md_overrides))
    return md_meta


def _primary_raw_path(cls: type[BaseMatrix], defn: Any) -> str:
    """raw 依赖首项渲染为 .data/raw/... 路径 (md_generator §2 wiki-link)。"""
    raw_deps = [dep for dep in defn.dependencies if dep.ref_type == "raw"]
    if raw_deps:
        return _normalize_raw_path(raw_deps[0].ref, cls.source)
    if cls.raw_cache_dir:
        return _normalize_raw_path(cls.raw_cache_dir, cls.source)
    if cls.raw_dataset:
        return _normalize_raw_path(cls.raw_dataset, cls.source)
    return ""


def _normalize_raw_path(ref: str, source: str) -> str:
    ref = ref.strip().rstrip("/")
    if ref.startswith(".data/raw"):
        return ref
    if "/" in ref:
        return f".data/raw/{ref}"
    return f".data/raw/{source}/{ref}" if source else f".data/raw/{ref}"


def _raw_fields(defn: Any) -> list[str]:
    fields: list[str] = []
    for dep in defn.dependencies:
        if dep.ref_type == "raw":
            fields.extend(dep.fields)
    return fields


def _default_rebuild_hint(matrix_name: str) -> str:
    return f".venv/bin/python3 -m quant_core.matrix build {matrix_name}"


def extract_matrix_meta(matrix_py: Path | str) -> list[dict[str, Any]]:
    """从 matrix.py 抽取所有 BaseMatrix 子类的字符串类属性 (AST, 不执行代码)。

    Returns:
        list[dict] — 每个类一条; 缺失字段填空串。跳过下划线开头的中间基类。
        多产出类额外带 ``output_names`` (从 ``outputs=(MatrixOutput(matrix_name="..."),...)``
        的字面量抽取) — AST 分派 (find_matrix_file/resolve_matrix_class) 与契约投影
        据此覆盖非主名产出。
    """
    src = Path(matrix_py).read_text(encoding="utf-8")
    out: list[dict[str, Any]] = []
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return out
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        if node.name.startswith("_"):
            continue
        attrs: dict[str, Any] = {key: "" for key in STR_META_KEYS}
        output_names: list[str] = []
        found = False
        for stmt in node.body:
            if not (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
            ):
                continue
            tgt = stmt.targets[0].id
            if (
                tgt in STR_META_KEYS
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                attrs[tgt] = stmt.value.value
                if tgt == "matrix_name":
                    found = True
            elif tgt == "outputs":
                output_names.extend(_output_names_from_ast(stmt.value))
        if found:
            attrs["output_names"] = output_names
            out.append(attrs)
    return out


def _output_names_from_ast(value: ast.expr) -> list[str]:
    """``outputs = (MatrixOutput(matrix_name="..."), ...)`` → matrix_name 字面量列表。"""
    names: list[str] = []
    elts = value.elts if isinstance(value, (ast.Tuple, ast.List)) else []
    for elt in elts:
        if not isinstance(elt, ast.Call):
            continue
        for kw in elt.keywords:
            if (
                kw.arg == "matrix_name"
                and isinstance(kw.value, ast.Constant)
                and isinstance(kw.value.value, str)
            ):
                names.append(kw.value.value)
        # 位置参数形式 MatrixOutput("name", ...)
        if elt.args and isinstance(elt.args[0], ast.Constant) and isinstance(elt.args[0].value, str):
            names.append(elt.args[0].value)
    return names
