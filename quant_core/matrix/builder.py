"""MatrixBuilder wraps all sanctioned matrix writes."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import yaml

from quant_core.matrix import store
from quant_core.matrix.matrix_governance import (
    TEMP_MATRIX_NAME_HINT,
    default_temp_matrix_root,
    is_temp_matrix_name,
    validate_matrix_admission,
)
from quant_core.matrix.matrix_updater import MatrixUpdater
from quant_core.matrix.md_generator import (
    AlternativeRefs,
    Limits,
    MatrixMd,
    RawUsage,
    SourceInfo,
    auto_alternatives_4_1,
    auto_alternatives_4_2,
)
from quant_core.matrix.raw_to_matrix import FormType, convert
from quant_core.matrix.sync import post_matrix_operation


class MatrixBuilder:
    """Sanctioned construction facade for base and temp matrices.

    The builder owns routing and admission.  It delegates actual form handling
    to ``raw_to_matrix.convert`` so existing OTV/OOTV/OTTV/OTIV/OV behavior is
    preserved.
    """

    def __init__(
        self,
        matrix_root: str | Path = ".data/matrix",
        *,
        temp_matrix_root: str | Path | None = None,
    ) -> None:
        self.matrix_root = Path(matrix_root)
        self.temp_matrix_root = (
            Path(temp_matrix_root)
            if temp_matrix_root is not None
            else default_temp_matrix_root(self.matrix_root)
        )
        self.updater = MatrixUpdater(self.matrix_root)

    def route(self, matrix_name: str) -> dict[str, str]:
        """Return physical route info for a matrix name.

        目录式布局 (2026-07): ``dir_path`` 是存储目录 (日文件在其下);
        ``parquet_path`` 保留同值作为过渡别名 (存量消费方取该键), 迁移
        收尾后统一到 ``dir_path``。
        """
        layer = "temp_matrix" if is_temp_matrix_name(matrix_name) else "matrix"
        root = self.temp_matrix_root if layer == "temp_matrix" else self.matrix_root
        dir_path = str(root / matrix_name)
        return {
            "name": matrix_name,
            "layer": layer,
            "root": str(root),
            "dir_path": dir_path,
            "parquet_path": dir_path,
            "md_path": str(root / f"{matrix_name}.md"),
        }

    def build_from_raw(
        self,
        *,
        raw_df: pd.DataFrame,
        matrix_name: str,
        form: FormType,
        fields_spec: dict[str, Any],
        md_meta: dict[str, Any],
        user: str = "agent",
        version: str = "v1",
    ) -> list[Path]:
        """Build either base matrix or temp matrix based on name routing."""
        root = self.temp_matrix_root if is_temp_matrix_name(matrix_name) else self.matrix_root
        paths = convert(
            raw_df=raw_df,
            matrix_name=matrix_name,
            form=form,
            fields_spec=fields_spec,
            md_meta=md_meta,
            matrix_root=root,
            user=user,
            version=version,
        )
        if is_temp_matrix_name(matrix_name):
            self._ensure_temp_frontmatter(paths, matrix_name, md_meta)
            post_matrix_operation(self.temp_matrix_root, layer="temp_matrix")
        else:
            post_matrix_operation(self.matrix_root, layer="matrix")
        return paths

    def build_base_matrix(
        self,
        *,
        raw_df: pd.DataFrame,
        matrix_name: str,
        form: FormType,
        fields_spec: dict[str, Any],
        md_meta: dict[str, Any],
        user: str = "agent",
        version: str = "v1",
    ) -> list[Path]:
        """Build a base matrix under ``.data/matrix``."""
        if is_temp_matrix_name(matrix_name):
            raise ValueError(f"{matrix_name!r} 是 temp matrix 名称; 请调用 build_temp_matrix")
        return self.build_from_raw(
            raw_df=raw_df,
            matrix_name=matrix_name,
            form=form,
            fields_spec=fields_spec,
            md_meta=md_meta,
            user=user,
            version=version,
        )

    def build_temp_matrix(
        self,
        *,
        raw_df: pd.DataFrame,
        matrix_name: str,
        form: FormType,
        fields_spec: dict[str, Any],
        md_meta: dict[str, Any],
        owner_code: str | None = None,
        rebuild_hint: str | None = None,
        upstream_matrices: Iterable[str] | None = None,
        user: str = "agent",
        version: str = "v1",
    ) -> list[Path]:
        """Build an owner-rebuildable temp matrix under ``.data/temp_matrix``."""
        if not is_temp_matrix_name(matrix_name):
            raise ValueError(f"temp matrix 必须命名为 {TEMP_MATRIX_NAME_HINT}, 收到 {matrix_name!r}")
        meta = {
            **md_meta,
            "owner_code": owner_code or md_meta.get("owner_code"),
            "research_project": md_meta.get("research_project") or md_meta.get("project"),
            "rebuild_hint": rebuild_hint or md_meta.get("rebuild_hint"),
            "upstream_matrices": list(upstream_matrices or md_meta.get("upstream_matrices") or []),
        }
        paths = convert(
            raw_df=raw_df,
            matrix_name=matrix_name,
            form=form,
            fields_spec=fields_spec,
            md_meta=meta,
            matrix_root=self.temp_matrix_root,
            user=user,
            version=version,
        )
        self._ensure_temp_frontmatter(paths, matrix_name, meta)
        post_matrix_operation(self.temp_matrix_root, layer="temp_matrix")
        return paths

    def build_class_frame(
        self,
        *,
        matrix_df: pd.DataFrame,
        matrix_name: str,
        md_meta: dict[str, Any],
        owner_code: str | None = None,
        rebuild_hint: str | None = None,
        upstream_matrices: Iterable[str] | None = None,
        user: str = "agent",
        version: str = "v1",
        rebuild_catalog_after: bool = True,
    ) -> Path:
        """统一 class-base frame 落盘 (matrix 无类型区分)。

        temp 名按前缀路由到 ``temp_matrix_root`` 并写 temp frontmatter; base 名写
        ``matrix_root``。``owner_code`` / ``rebuild_hint`` / ``upstream_matrices`` 均可选
        (有则带入 .md; 纯 matrix 派生用 upstream 作 §2 raw_fields)。
        """
        upstream_list = list(upstream_matrices or md_meta.get("upstream_matrices") or [])
        meta: dict[str, Any] = {
            **md_meta,
            "owner_code": owner_code or md_meta.get("owner_code") or "",
            "rebuild_hint": rebuild_hint or md_meta.get("rebuild_hint") or "",
            "upstream_matrices": upstream_list,
        }
        if upstream_list and not meta.get("raw_fields"):
            meta["raw_fields"] = upstream_list
        is_temp = is_temp_matrix_name(matrix_name)
        if is_temp:
            meta.setdefault(
                "research_project", md_meta.get("research_project") or md_meta.get("project")
            )
        root = self.temp_matrix_root if is_temp else self.matrix_root
        path = self._build_frame(
            matrix_df=matrix_df,
            matrix_name=matrix_name,
            matrix_root=root,
            md_meta=meta,
            user=user,
            version=version,
            rebuild_catalog_after=rebuild_catalog_after,
        )
        if is_temp:
            self._ensure_temp_frontmatter([path], matrix_name, meta)
        return path

    def append_frame(
        self,
        *,
        matrix_df: pd.DataFrame,
        matrix_name: str,
        md_meta: dict[str, Any],
        since: pd.Timestamp | None = None,
        user: str = "agent",
        version: str = "v1",
        rebuild_catalog_after: bool = True,
    ) -> list[Path]:
        """增量落盘: 只写 >= since (默认现有水位) 的日文件, 历史文件零变动。

        与 ``_build_frame`` (全量原子替换) 相对。matrix_df 可以是全量重算结果
        (不感知 since 的类) 或增量段 — ``store.append_days`` 只落新日文件。
        .md 每次刷新 (文档非数据, time_range 更新到新水位)。
        返回本次写入的日文件列表 (空 = 无新增, 不刷 md/catalog)。
        """
        if matrix_df is None or matrix_df.empty:
            return []
        root = self.temp_matrix_root if is_temp_matrix_name(matrix_name) else self.matrix_root
        matrix_dir = store.matrix_dir(root, matrix_name)
        if not store.exists(matrix_dir):
            raise ValueError(
                f"matrix {matrix_name!r} 尚无目录式存储 (未迁移或未 build), "
                "增量前请先 build (或迁移脚本落位)"
            )
        written = store.append_days(matrix_dir, matrix_df, since=since)
        if not written:
            return []
        meta = dict(md_meta)
        start = store.coverage_start(matrix_dir)
        wm = store.watermark(matrix_dir)
        if start is not None and wm is not None:
            meta["time_range"] = f"{start.date()} - {wm.date()}"
        else:
            meta["time_range"] = meta.get("time_range", "")
        meta.setdefault("update_reason", "增量更新 (append_days)")
        validate_matrix_admission(matrix_name, matrix_root=root, md_meta=meta)
        _write_matrix_md(
            matrix_name=matrix_name,
            matrix_root=root,
            md_meta=meta,
            user=user,
            version=version,
        )
        if rebuild_catalog_after:
            layer = "temp_matrix" if is_temp_matrix_name(matrix_name) else "matrix"
            post_matrix_operation(root, layer=layer)
        return written

    def build_base_frame(
        self,
        *,
        matrix_df: pd.DataFrame,
        matrix_name: str,
        md_meta: dict[str, Any],
        user: str = "agent",
        version: str = "v1",
        rebuild_catalog_after: bool = True,
    ) -> Path:
        """Write a pre-shaped base matrix frame through the sanctioned gate.

        This is for raw-state forms that are intentionally not a simple wide
        pivot, for example OOTV-long assets with multiple object levels in the
        index. Ordinary raw stack→pivot conversions should still use
        ``build_base_matrix`` / ``build_from_raw``.
        """
        if is_temp_matrix_name(matrix_name):
            raise ValueError(f"{matrix_name!r} 是 temp matrix 名称; 请调用 build_temp_frame")
        return self._build_frame(
            matrix_df=matrix_df,
            matrix_name=matrix_name,
            matrix_root=self.matrix_root,
            md_meta=md_meta,
            user=user,
            version=version,
            rebuild_catalog_after=rebuild_catalog_after,
        )

    def build_temp_frame(
        self,
        *,
        matrix_df: pd.DataFrame,
        matrix_name: str,
        md_meta: dict[str, Any],
        owner_code: str | None = None,
        rebuild_hint: str | None = None,
        upstream_matrices: Iterable[str] | None = None,
        user: str = "agent",
        version: str = "v1",
        rebuild_catalog_after: bool = True,
    ) -> Path:
        """Write a pre-shaped temp matrix frame through the sanctioned gate."""
        if not is_temp_matrix_name(matrix_name):
            raise ValueError(f"temp matrix 必须命名为 {TEMP_MATRIX_NAME_HINT}, 收到 {matrix_name!r}")
        meta = {
            **md_meta,
            "owner_code": owner_code or md_meta.get("owner_code"),
            "research_project": md_meta.get("research_project") or md_meta.get("project"),
            "rebuild_hint": rebuild_hint or md_meta.get("rebuild_hint"),
            "upstream_matrices": list(upstream_matrices or md_meta.get("upstream_matrices") or []),
        }
        path = self._build_frame(
            matrix_df=matrix_df,
            matrix_name=matrix_name,
            matrix_root=self.temp_matrix_root,
            md_meta=meta,
            user=user,
            version=version,
            rebuild_catalog_after=rebuild_catalog_after,
        )
        self._ensure_temp_frontmatter([path], matrix_name, meta)
        return path

    def build_factor_frame(
        self,
        *,
        matrix_df: pd.DataFrame,
        matrix_name: str,
        md_meta: dict[str, Any],
        owner_code: str,
        rebuild_hint: str = "",
        upstream_matrices: Iterable[str] | None = None,
        user: str = "agent",
        version: str = "v1",
        rebuild_catalog_after: bool = True,
    ) -> Path:
        """Write a factor-derived matrix through the sanctioned gate.

        Factor matrices are pre-computed base indicators (e.g. ROE_TTM, GPM_TTM)
        stored as first-class matrices in ``.data/matrix/``.  They are maintained
        by a factor owner (``owner_code``) rather than a raw data pipeline.

        Parameters
        ----------
        matrix_df : pd.DataFrame
            Pre-shaped matrix frame, typically with ``MultiIndex(ann_date, biz_date)``.
        matrix_name : str
            Standard matrix name (no ``temp_`` prefix).
        md_meta : dict
            Metadata for .md generation.  ``matrix_class`` is force-set to
            ``"factor"``; ``owner_code`` and ``rebuild_hint`` are injected.
        owner_code : str
            Factor/pipeline code that maintains this matrix.  Required.
        rebuild_hint : str
            Human-readable command to rebuild this matrix.
        upstream_matrices : Iterable[str] | None
            Names of upstream matrices consumed during build.
        """
        if is_temp_matrix_name(matrix_name):
            raise ValueError(f"{matrix_name!r} 是 temp matrix 名称; factor matrix 必须写入 .data/matrix")
        if not owner_code:
            raise ValueError("factor matrix 必须指定 owner_code (维护者因子/管线代码)")

        upstream_list = list(upstream_matrices or md_meta.get("upstream_matrices") or [])
        meta = {
            **md_meta,
            "owner_code": owner_code,
            "rebuild_hint": rebuild_hint or md_meta.get("rebuild_hint", ""),
            "upstream_matrices": upstream_list,
            # factor matrix 的 raw_fields 存放上游 matrix 名 (供 md_generator §2 渲染)
            "raw_fields": upstream_list or md_meta.get("raw_fields", []),
        }
        return self._build_frame(
            matrix_df=matrix_df,
            matrix_name=matrix_name,
            matrix_root=self.matrix_root,
            md_meta=meta,
            user=user,
            version=version,
            rebuild_catalog_after=rebuild_catalog_after,
        )

    def update(self, matrix_name: str, *args: Any, **kwargs: Any) -> list[Path]:
        """Delegate base matrix update to MatrixUpdater."""
        if is_temp_matrix_name(matrix_name):
            raise ValueError("temp_matrix 更新必须由 owner 管线重建, 不走 MatrixUpdater")
        return self.updater.update(matrix_name, *args, **kwargs)

    def ensure(
        self,
        matrix_name: str,
        *,
        registry_path: str | Path | None = None,
        project_root: str | Path | None = None,
        force: bool = False,
    ):
        """Deprecated alias for explicit registry-backed matrix build."""
        from quant_core.matrix.ensure import ensure_matrix

        return ensure_matrix(
            matrix_name,
            matrix_root=self.matrix_root,
            temp_matrix_root=self.temp_matrix_root,
            registry_path=registry_path,
            project_root=project_root,
            force=force,
        )

    def detect_stale(self, matrix_name: str, raw_paths: Iterable[str | Path] | None = None) -> bool:
        """Check whether a base matrix is stale against raw paths."""
        if is_temp_matrix_name(matrix_name):
            raise ValueError("temp_matrix stale 判断依赖 owner metadata, 不走 raw watermark")
        return self.updater.detect_stale(matrix_name, raw_paths)

    def _build_frame(
        self,
        *,
        matrix_df: pd.DataFrame,
        matrix_name: str,
        matrix_root: Path,
        md_meta: dict[str, Any],
        user: str,
        version: str,
        rebuild_catalog_after: bool,
    ) -> Path:
        if matrix_df.empty:
            raise ValueError(f"matrix_df 为空, 无法写入 matrix={matrix_name}")
        # 仅强制 temp 命名↔根 一致 (matrix 无类型区分, 返回值不再用于 matrix_class)
        validate_matrix_admission(matrix_name, matrix_root=matrix_root, md_meta=md_meta)
        meta = dict(md_meta)
        inferred_range = _frame_time_range(matrix_df)
        if inferred_range:
            meta["time_range"] = inferred_range

        matrix_root.mkdir(parents=True, exist_ok=True)
        path = store.write_full(store.matrix_dir(matrix_root, matrix_name), matrix_df)
        _write_matrix_md(
            matrix_name=matrix_name,
            matrix_root=matrix_root,
            md_meta=meta,
            user=user,
            version=version,
        )
        if rebuild_catalog_after:
            layer = "temp_matrix" if is_temp_matrix_name(matrix_name) else "matrix"
            post_matrix_operation(matrix_root, layer=layer)
        return path

    @staticmethod
    def _ensure_temp_frontmatter(
        parquet_paths: Iterable[Path],
        matrix_name: str,
        md_meta: dict[str, Any],
    ) -> None:
        temp_payload = {
            "owner_code": md_meta.get("owner_code") or _owner_from_temp_name(matrix_name),
            "rebuild_hint": md_meta.get("rebuild_hint") or f"运行 owner pipeline 重建 {matrix_name}",
            "upstream_matrices": list(md_meta.get("upstream_matrices") or []),
            "stale": bool(md_meta.get("stale", False)),
        }
        research_project = md_meta.get("research_project") or md_meta.get("project")
        if research_project:
            temp_payload["research_project"] = research_project
        payload = {"temp_matrix": temp_payload}
        frontmatter = "---\n" + yaml.safe_dump(
            payload,
            allow_unicode=True,
            sort_keys=False,
        ) + "---\n"
        for path in parquet_paths:
            md_path = path.with_suffix(".md")
            if not md_path.exists():
                continue
            text = md_path.read_text(encoding="utf-8")
            if text.startswith("---"):
                continue
            md_path.write_text(frontmatter + text, encoding="utf-8")


def _owner_from_temp_name(matrix_name: str) -> str:
    stem = matrix_name.removeprefix("temp_")
    parts = [part for part in stem.split("_") if part]
    if len(parts) == 3:
        return parts[0]
    return "unknown"


def _frame_time_range(matrix_df: pd.DataFrame) -> str | None:
    idx = matrix_df.index
    if isinstance(idx, pd.MultiIndex):
        if "biz_date" in idx.names:
            values = idx.get_level_values("biz_date")
        elif "date" in idx.names:
            values = idx.get_level_values("date")
        elif "datetime" in idx.names:
            values = idx.get_level_values("datetime")
        else:
            values = idx.get_level_values(idx.names[-1])
    else:
        # 非日期索引 (RangeIndex / 整数位置索引, 如事件长表) 不推断时间范围 —
        # 否则 pd.to_datetime 会把 0,1,2... 误当纳秒推出 1970 的伪范围。
        if isinstance(idx, pd.RangeIndex) or pd.api.types.is_integer_dtype(idx):
            return None
        values = idx
    try:
        dates = pd.DatetimeIndex(pd.to_datetime(values)).dropna()
    except Exception:
        return None
    if dates.empty:
        return None
    return f"{dates.min().date()} - {dates.max().date()}"


def _write_matrix_md(
    *,
    matrix_name: str,
    matrix_root: Path,
    md_meta: dict[str, Any],
    user: str,
    version: str,
) -> Path:
    md = MatrixMd(
        matrix_name=matrix_name,
        source_info=SourceInfo(
            matrix_source=md_meta.get("matrix_source", ""),
            transform_desc=md_meta.get("transform_desc", "pre-shaped matrix frame write"),
            derivation=md_meta.get("derivation", ""),
            owner_code=md_meta.get("owner_code", ""),
            rebuild_hint=md_meta.get("rebuild_hint", ""),
            initialized_at=md_meta.get("initialized_at", ""),
            updated_at=md_meta.get("updated_at", ""),
            initialized_by=md_meta.get("initialized_by", user),
            version=version,
            update_reason=md_meta.get("update_reason", "初始化"),
        ),
        raw_usage=RawUsage(
            raw_path=md_meta.get("raw_path", ""),
            raw_fields=list(md_meta.get("raw_fields", [])),
            extract_snippet=md_meta.get("extract_snippet", ""),
        ),
        limits=Limits(
            scope=md_meta.get("scope", "A 股"),
            time_range=md_meta.get("time_range", ""),
            adjusted=md_meta.get("adjusted", "不复权"),
            frequency=md_meta.get("frequency", "1d"),
            known_limitations=list(md_meta.get("known_limitations", [])),
        ),
        alternatives=AlternativeRefs(
            same_type_diff_source=md_meta.get("same_type_diff_source")
            or auto_alternatives_4_1(matrix_name, matrix_root),
            same_source_other=md_meta.get("same_source_other")
            or auto_alternatives_4_2(matrix_name, matrix_root),
        ),
    )
    return md.write(matrix_root)
