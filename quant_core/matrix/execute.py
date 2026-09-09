"""execute_matrix — BaseMatrix 子类 → 落库 (对齐 quant_core.factor.execute)。

只做"实例化类 → 取 frame → 选对 builder 方法"; pivot / 落盘 / catalog / StateIndex
同步全部复用 ``MatrixBuilder`` (内部已触发)。

- ``build()`` 返回 None: 声明式 raw_direct — ``load_raw_frame`` 装 raw →
  ``MatrixBuilder.build_from_raw`` (走 form handler pivot, OTIV 多产出天然支持)。
- 返回 DataFrame / dict: raw_state / source_normalized / factor — 逐个走
  ``build_base_frame`` / ``build_factor_frame``。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.matrix.base import BaseMatrix, MatrixDependency, MatrixFrameStream
from quant_core.matrix.builder import MatrixBuilder
from quant_core.matrix.matrix_query import MatrixAdapter
from quant_core.matrix.meta_sync import md_meta_from_matrix_class
from quant_core.matrix.pit_contract import validate_pit_frame
from quant_core.matrix.raw_loader import load_raw_frame


@dataclass
class MatrixBuildContext:
    """build() 执行上下文 — 装 raw / 读上游 matrix。

    ``since``: 增量更新水位 (None=全量 build)。预成形类可感知它只算增量段
    (不感知也正确 — 全量计算后落盘阶段只写 >= since 的日文件)。
    """

    matrix_root: Path
    project_root: Path
    code_style: str = "wind"
    since: pd.Timestamp | None = None

    def load_raw(
        self,
        dep: MatrixDependency,
        *,
        loader: dict[str, Any] | None = None,
        date_col: str = "",
        unique_key: tuple[str, ...] | list[str] = (),
        start: pd.Timestamp | None = None,
        require_files: bool = True,
    ) -> pd.DataFrame:
        """按 raw 依赖装载全量 raw DataFrame (全量铁律: 不切时间窗)。"""
        if dep.ref_type != "raw":
            raise ValueError(f"load_raw 只接受 ref_type='raw' 依赖, 收到 {dep!r}")
        build_spec = _raw_dep_to_build_spec(dep, loader=loader, date_col=date_col, unique_key=unique_key)
        return load_raw_frame(
            build_spec,
            project_root=self.project_root,
            start=start,
            require_files=require_files,
        )

    def load_matrix(self, name: str, **kwargs: Any) -> pd.DataFrame:
        """读上游 matrix (source_normalized / factor 派生用)。"""
        return MatrixAdapter(matrix_root=self.matrix_root, code_style=self.code_style).get_matrix(name, **kwargs)

    def iter_raw_batches(
        self,
        dep: MatrixDependency,
        *,
        loader: dict[str, Any] | None = None,
        file_stems: tuple[str, ...] | list[str] | None = None,
        batch_size: int = 100_000,
    ):
        """按 raw parquet batch 迭代，供大型事件 matrix 有界内存构建。"""
        if dep.ref_type != "raw":
            raise ValueError(f"iter_raw_batches 只接受 ref_type='raw' 依赖, 收到 {dep!r}")
        from quant_core.matrix.raw_loader import iter_raw_frame_batches

        build_spec = _raw_dep_to_build_spec(
            dep,
            loader=loader,
            date_col="",
            unique_key=(),
        )
        return iter_raw_frame_batches(
            build_spec,
            project_root=self.project_root,
            file_stems=file_stems,
            batch_size=batch_size,
        )


    # ── DuckDB: 直接对 raw parquet 写 SQL ────────────────────────────────
    def sql(self, query: str, /, **tables: str) -> pd.DataFrame:
        """用 DuckDB 查 raw parquet, 返回 DataFrame。

            df = ctx.sql('''
                    SELECT s.SecuCode, q.TradingDay, q.ClosePrice
                    FROM quote q
                    JOIN secu  s ON q.InnerCode = s.InnerCode
                    WHERE q.ClosePrice IS NOT NULL
                 ''',
                 quote="gild/QT_DailyQuote", secu="gild/SecuMain")

        每个关键字参数注册成一个可查的表名, 值是 ``.data/raw`` 下的相对路径:
        目录 → 该目录所有 parquet (``union_by_name=true``, 跨年列不一致也能读);
        单文件 → 那个文件。

        **为什么要有这个**: raw 层 2026-09-09 改成聚源原表镜像后, 一张业务宽表往往要
        JOIN 好几张原表才能拼出来 (行情 + SecuMain 拿证券代码 + CT_SystemConst 解码)。
        用 pandas 先 load_raw 再 merge, 要把几张全表读进内存; DuckDB 直接对 parquet
        做谓词下推和 hash join, 内存占用和代码量都小一个量级。

        注意 DuckDB 只是**取数手段**, 返回的仍是长表 —— 落盘前必须用 ``to_pit()``
        成形, 否则过不了 PIT 契约校验。
        """
        try:
            import duckdb
        except ImportError as e:
            raise RuntimeError(
                "ctx.sql() 需要 duckdb: uv add duckdb") from e
        if not tables:
            raise ValueError("ctx.sql() 至少要注册一张表, 如 quote='gild/QT_DailyQuote'")

        raw_root = self.project_root / ".data/raw"
        con = duckdb.connect()
        try:
            for alias, rel in tables.items():
                path = raw_root / rel
                if path.is_dir():
                    pattern = str(path / "*.parquet")
                    if not any(path.glob("*.parquet")):
                        raise FileNotFoundError(f"raw 目录无 parquet: {path}")
                    src = f"read_parquet('{pattern}', union_by_name=true)"
                else:
                    f = path if path.suffix == ".parquet" else path.with_suffix(".parquet")
                    if not f.exists():
                        raise FileNotFoundError(f"raw 文件不存在: {f}")
                    src = f"read_parquet('{f}')"
                con.execute(f'CREATE VIEW "{alias}" AS SELECT * FROM {src}')
            return con.execute(query).df()
        finally:
            con.close()

    def to_pit(self, df: pd.DataFrame, **kwargs: Any) -> pd.DataFrame:
        """长表 → PIT matrix (MultiIndex(ann_date, biz_date) × symbol)。

            ctx.to_pit(df, symbol="SecuCode", value="ClosePrice", ann_date="TradingDay")

        biz_date 省略即等于 ann_date。详见 ``pit_contract.to_pit``。
        """
        from quant_core.matrix.pit_contract import to_pit as _to_pit

        return _to_pit(df, **kwargs)


def execute_matrix(
    matrix_cls: type[BaseMatrix],
    *,
    ctx: MatrixBuildContext,
    builder: MatrixBuilder | None = None,
) -> list[Path]:
    """构建单个 BaseMatrix 子类, 返回落地路径列表。

    ``ctx.since`` 非 None = 增量模式: 计算结果只落 >= since 的日文件
    (builder.append_frame), 历史日文件零变动。声明式类在「增量过滤列 ==
    date_col」时下推 raw 装载过滤; 财务类 (ann_date_col != date_col) 全量
    装载保证不漏「老报告期的新公告」。
    """
    matrix_cls.validate()
    instance = matrix_cls()
    frame = instance.build(ctx)
    builder = builder or MatrixBuilder(ctx.matrix_root)
    incremental = ctx.since is not None

    if isinstance(frame, MatrixFrameStream):
        if incremental:
            raise ValueError(f"{matrix_cls.__name__} 返回 MatrixFrameStream，当前只支持全量原子构建")
        md_meta = md_meta_from_matrix_class(matrix_cls)
        upstream = [dep.ref for dep in matrix_cls.definition().dependencies if dep.ref_type == "matrix"]
        return [
            Path(
                builder.build_class_stream(
                    frame_stream=frame,
                    matrix_name=matrix_cls.matrix_name,
                    md_meta=md_meta,
                    owner_code=matrix_cls.owner_code or None,
                    rebuild_hint=matrix_cls.rebuild_hint or None,
                    upstream_matrices=upstream,
                )
            )
        ]

    if frame is None:
        # 声明式 raw_direct: load raw → convert (form handler)
        build_spec = _raw_direct_build_spec(matrix_cls)
        fields_spec = _resolve_fields_spec_refs(dict(matrix_cls.fields_spec), ctx)
        raw_start = None
        if incremental:
            # 下推安全性: 增量语义按"新可见" (ann_date); load_raw_frame 的
            # start 按 date_col 过滤 (含分区名预过滤)。仅当 ann 轴与 date_col
            # 一致 (行情等 ann==biz) 时可下推; 财务类全量装载 + 落盘增量。
            date_col = str(build_spec.get("date_col") or "")
            ann_col = str(fields_spec.get("ann_date_col") or date_col)
            if date_col and ann_col == date_col:
                raw_start = ctx.since
        raw_df = load_raw_frame(build_spec, project_root=ctx.project_root, start=raw_start, require_files=True)
        if incremental:
            from quant_core.matrix.form_handlers import HANDLERS

            handler = HANDLERS[str(matrix_cls.form)]()
            fitted = handler.fit(raw_df, fields_spec)
            md_meta = md_meta_from_matrix_class(matrix_cls)
            frames = fitted if isinstance(fitted, dict) else {matrix_cls.matrix_name: fitted}
            written: list[Path] = []
            for name, df in frames.items():
                written.extend(builder.append_frame(matrix_df=df, matrix_name=name, md_meta=md_meta, since=ctx.since))
            return written
        paths = builder.build_from_raw(
            raw_df=raw_df,
            matrix_name=matrix_cls.matrix_name,
            form=matrix_cls.form,
            fields_spec=fields_spec,
            md_meta=md_meta_from_matrix_class(matrix_cls),
        )
        return [Path(p) for p in paths]

    if isinstance(frame, dict):
        frames = frame
    elif isinstance(frame, pd.DataFrame):
        frames = {matrix_cls.matrix_name: frame}
    else:
        raise TypeError(f"{matrix_cls.__name__}.build() 必须返回 None / DataFrame / dict, 收到 {type(frame)}")

    defn = matrix_cls.definition()
    outputs_by_name = {out.matrix_name: out for out in defn.outputs}
    upstream = [dep.ref for dep in defn.dependencies if dep.ref_type == "matrix"]

    paths: list[Path] = []
    for name, df in frames.items():
        if df is None or df.empty:
            if incremental:
                continue  # 增量段无新数据是正常态
            raise ValueError(f"{matrix_cls.__name__}.build() 产出 {name!r} 为空 frame")
        # ★ PIT 契约: builder 拿到什么就写什么, 不做任何成形 —— 所以这里是
        #   自由实现路径上唯一能拦住坏 frame 的地方。不拦, 坏 matrix 要到消费端
        #   get_matrix(T=...) 切出空结果才暴露, 中间隔了好几层。
        if getattr(matrix_cls, "pit_strict", True):
            validate_pit_frame(
                df, f"{matrix_cls.__name__}→{name}",
                allow_nat_ann=getattr(matrix_cls, "pit_allow_nat_ann", False),
                check_ann_ge_biz=getattr(matrix_cls, "pit_check_ann_ge_biz", True),
            )
        md_meta = md_meta_from_matrix_class(matrix_cls, output=outputs_by_name.get(name))
        time_range = _time_range_from_col(df, matrix_cls.time_range_col)
        if time_range:
            md_meta["time_range"] = time_range
        if incremental:
            md_meta["owner_code"] = matrix_cls.owner_code or md_meta.get("owner_code") or ""
            md_meta["rebuild_hint"] = matrix_cls.rebuild_hint or md_meta.get("rebuild_hint") or ""
            md_meta["upstream_matrices"] = upstream
            paths.extend(builder.append_frame(matrix_df=df, matrix_name=name, md_meta=md_meta, since=ctx.since))
            continue
        # matrix 无类型区分: 统一落盘 (temp 名按前缀路由; owner_code/rebuild_hint/upstream 有则带)
        path = builder.build_class_frame(
            matrix_df=df,
            matrix_name=name,
            md_meta=md_meta,
            owner_code=matrix_cls.owner_code or None,
            rebuild_hint=matrix_cls.rebuild_hint or None,
            upstream_matrices=upstream,
        )
        paths.append(Path(path))
    return paths


def _raw_direct_build_spec(matrix_cls: type[BaseMatrix]) -> dict[str, Any]:
    """raw_direct 类属性 → load_raw_frame build_spec (走 registry 同一装载实现)。"""
    defn = matrix_cls.definition()
    raw_deps = [dep for dep in defn.dependencies if dep.ref_type == "raw"]
    loader = dict(matrix_cls.loader)
    spec: dict[str, Any] = {
        "raw_dataset": matrix_cls.raw_dataset,
        "raw_cache_dir": matrix_cls.raw_cache_dir,
        "date_col": matrix_cls.date_col,
        "unique_key": list(matrix_cls.unique_key),
        "loader": loader,
        "form": matrix_cls.form,
    }
    if raw_deps:
        primary = raw_deps[0]
        if primary.row_filter and not loader.get("row_filter"):
            spec["row_filter"] = primary.row_filter
        if not spec["raw_dataset"] and not spec["raw_cache_dir"]:
            spec["raw_cache_dir"] = _ref_to_cache_dir(primary.ref, matrix_cls.source)
    return spec


def _raw_dep_to_build_spec(
    dep: MatrixDependency,
    *,
    loader: dict[str, Any] | None,
    date_col: str,
    unique_key: tuple[str, ...] | list[str],
) -> dict[str, Any]:
    # dep.fields 仅作 md §2 文档 (raw_fields), 不限制读列 —— 全量读保证与散落脚本
    # _load_raw_all 的 parity (列裁剪会改 dtype/对齐)。需裁列时 caller 显式传 loader。
    merged_loader = dict(loader or {})
    if dep.row_filter and not merged_loader.get("row_filter"):
        merged_loader["row_filter"] = dep.row_filter
    ref = dep.ref.strip()
    spec: dict[str, Any] = {
        "date_col": date_col,
        "unique_key": list(unique_key),
        "loader": merged_loader,
    }
    if "/" in ref or ref.startswith(".data/raw"):
        spec["raw_cache_dir"] = _ref_to_cache_dir(ref, "")
    else:
        spec["raw_dataset"] = ref
    return spec


def _resolve_fields_spec_refs(fields_spec: dict[str, Any], ctx: MatrixBuildContext) -> dict[str, Any]:
    """解析 fields_spec 的上游 matrix 引用键 (executor._prepare_fields_spec 等价语义)。

    - ``calendar_dates_from_matrix``: 读该 matrix 的 biz 日期列表 → ``calendar_dates``
    - ``symbols_from_matrix``: 读该 matrix 的 columns → ``symbols``
    class 路径不递归 build 上游 (拓扑/data-pipeline-update 保证); 上游缺失时
    MatrixAdapter 抛带 rebuild_hint 的错误, 语义清晰。
    """
    calendar_from = fields_spec.pop("calendar_dates_from_matrix", None)
    if calendar_from:
        cal_df = ctx.load_matrix(str(calendar_from))
        fields_spec["calendar_dates"] = list(pd.DatetimeIndex(pd.to_datetime(cal_df.index)).unique().sort_values())
    symbols_from = fields_spec.pop("symbols_from_matrix", None)
    if symbols_from:
        sym_df = ctx.load_matrix(str(symbols_from))
        fields_spec["symbols"] = [str(col) for col in sym_df.columns]
    return fields_spec


def _time_range_from_col(df: pd.DataFrame, col: str) -> str:
    """从事件长表指定日期列推断 time_range (RangeIndex frame 用)。"""
    if not col or col not in df.columns:
        return ""
    dates = pd.to_datetime(df[col], errors="coerce").dropna()
    if dates.empty:
        return ""
    return f"{dates.min().date()} - {dates.max().date()}"


def _ref_to_cache_dir(ref: str, source: str) -> str:
    ref = ref.strip().rstrip("/")
    if ref.startswith(".data/raw/"):
        return ref[len(".data/raw/") :]
    if "/" in ref:
        return ref
    return f"{source}/{ref}" if source else ref
