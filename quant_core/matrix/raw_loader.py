"""raw → build 输入装载 (executor 与 class-base MatrixRunner 共用)。

从 ``MatrixBuildExecutor._load_raw`` 抽出的纯装载逻辑, 使 registry 契约路径与
class-base ``MatrixRunner`` 走同一份 raw 读取 / loader ops / 去重实现 (避免双份)。

``load_raw_frame(build_spec, project_root=...)`` 是唯一入口, 消费 ``build_spec`` 里的
``raw_dataset`` (RawCatalog 名) 或 ``raw_cache_dir`` (.data/raw 相对路径) + ``loader``
(recursive / melt / derive / rename / unit_scale / dropna / dedup 等) + ``date_col`` +
``unique_key``。

全量铁律: 不预切时间窗 (start 仅测试/增量用), 消费端 get_matrix 切片。
"""

from __future__ import annotations

import logging
import warnings
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd


logger = logging.getLogger(__name__)

class MatrixBuildError(RuntimeError):
    """Raised when a registry-backed or class-based matrix build cannot be executed."""


@dataclass(frozen=True)
class RawFrameBatch:
    """一个 raw parquet 文件中的有界 pandas batch。"""

    source_path: Path
    frame: pd.DataFrame


def load_raw_frame(
    build_spec: dict[str, Any],
    *,
    project_root: Path,
    start: pd.Timestamp | None = None,
    require_files: bool = True,
) -> pd.DataFrame:
    """按 build_spec 装载 raw 全量 DataFrame (executor._load_raw 抽出)。"""
    raw_spec = None
    if build_spec.get("raw_dataset"):
        # 可选惰性 hook：仅当提供 raw_dataset 且 quant_core.data.raw_layer 可用时查询目录
        try:
            from quant_core.data.raw_layer import RawCatalog

            raw_spec = RawCatalog(raw_root=project_root / ".data" / "raw").get(str(build_spec["raw_dataset"]))
        except ImportError:
            raw_spec = None

    loader = dict(build_spec.get("loader") or {})
    if build_spec.get("row_filter") and not loader.get("row_filter"):
        loader["row_filter"] = build_spec["row_filter"]
    columns = loader.get("select_columns")
    if isinstance(columns, tuple):
        columns = list(columns)  # df[tuple] 是单键索引; 类属性 tuple 声明容错为多列选择
    raw_cache_dir = str(raw_spec.cache_dir) if raw_spec is not None else str(build_spec["raw_cache_dir"])
    dataset_dir = project_root / ".data" / "raw" / raw_cache_dir
    df = read_raw_files(
        dataset_dir,
        columns=columns,
        start=start,
        row_filters=loader_row_filters(loader),
        require_files=require_files,
        recursive=bool(loader.get("recursive", False)),
    )
    date_col = str(raw_spec.date_col) if raw_spec is not None else str(build_spec.get("date_col") or "")
    if start is not None and date_col and date_col in df.columns and not df.empty:
        dates = pd.to_datetime(df[date_col], errors="coerce")
        df = df[dates >= start]
    unique_key = raw_spec.unique_key if raw_spec is not None else build_spec.get("unique_key", [])
    present = [key for key in unique_key if key in df.columns]
    missing = [key for key in unique_key if key not in df.columns]
    if present and not df.empty:
        if missing:
            # ★ 截断键去重防塌缩: 配置的 unique_key 引用了 (按列裁剪后的) df 中不存在的列。
            # 跳过这次冗余去重, 交由 form handler 按其权威 grain (ann/biz + symbol_col) 去重。
            warnings.warn(
                f"[_load_raw] unique_key {list(unique_key)} 含 df 不存在的列 {missing} "
                f"(df 列: {list(df.columns)}); 跳过截断键去重以免塌缩维度, "
                f"交由 form handler 按 (date, symbol) grain 去重。",
                stacklevel=2,
            )
        else:
            df = df.drop_duplicates(subset=present, keep="last")
    return apply_loader_ops(df, loader, date_col=date_col)


def iter_raw_frame_batches(
    build_spec: dict[str, Any],
    *,
    project_root: Path,
    file_stems: tuple[str, ...] | list[str] | None = None,
    batch_size: int = 100_000,
) -> Iterator[RawFrameBatch]:
    """按文件/row-group 流式装载 raw，避免大型事件表一次进入 pandas。

    流式接口故意不支持跨 batch ``unique_key`` 去重；需要该语义的 matrix 应先
    在源端建立稳定分区，或使用普通 ``load_raw_frame`` 全量路径。
    """
    if int(batch_size) <= 0:
        raise MatrixBuildError("batch_size 必须为正整数")
    raw_spec = None
    if build_spec.get("raw_dataset"):
        try:
            from quant_core.data.raw_layer import RawCatalog

            raw_spec = RawCatalog(raw_root=project_root / ".data" / "raw").get(str(build_spec["raw_dataset"]))
        except ImportError:
            raw_spec = None
    loader = dict(build_spec.get("loader") or {})
    if build_spec.get("row_filter") and not loader.get("row_filter"):
        loader["row_filter"] = build_spec["row_filter"]
    columns = loader.get("select_columns")
    if isinstance(columns, tuple):
        columns = list(columns)
    unique_key = tuple(raw_spec.unique_key) if raw_spec is not None else tuple(build_spec.get("unique_key") or ())
    if unique_key:
        raise MatrixBuildError("iter_raw_frame_batches 不支持跨 batch unique_key 去重")
    raw_cache_dir = str(raw_spec.cache_dir) if raw_spec is not None else str(build_spec["raw_cache_dir"])
    dataset_dir = project_root / ".data" / "raw" / raw_cache_dir
    selected_stems = set(map(str, file_stems or ()))
    files = sorted(path for path in dataset_dir.glob("*.parquet") if path.is_file())
    if selected_stems:
        files = [path for path in files if path.stem in selected_stems]
    if not files:
        raise MatrixBuildError(f"raw 目录无匹配 parquet: {dataset_dir}")

    import pyarrow as pa
    import pyarrow.parquet as pq

    date_col = str(raw_spec.date_col) if raw_spec is not None else str(build_spec.get("date_col") or "")
    row_filters = loader_row_filters(loader)
    for path in files:
        parquet = pq.ParquetFile(path)
        available = set(parquet.schema_arrow.names)
        read_columns = None if columns is None else [column for column in columns if column in available]
        for batch in parquet.iter_batches(
            batch_size=int(batch_size),
            columns=read_columns,
        ):
            table = pa.Table.from_batches([batch])
            frame = table.to_pandas()
            if columns is not None:
                for column in columns:
                    if column not in frame.columns:
                        frame[column] = pd.NA
                frame = frame.loc[:, columns]
            if row_filters:
                frame = apply_row_filters(frame, row_filters)
            frame = apply_loader_ops(frame, loader, date_col=date_col)
            if not frame.empty:
                yield RawFrameBatch(source_path=path, frame=frame)


def _report_never_seen_columns(dataset_dir: Path, missing: list[str],
                               available: set[str]) -> None:
    """请求的列在**所有**分区里都不存在时报出来。

    缺列原来是静默补 pd.NA 的 —— 跨年 schema 变化 (某字段后期才有) 时这是对的,
    但列名写错/大小写不对时就变成"一整列空值 + 零提示"。2026-09-15 实测代价:
    matrix 类按数据字典的 `PE`/`PB` 取, 而 LC_DIndicesForValuation 落地的是小写
    `pe`/`pb`, 两列全空, 一万多行数据凭空消失, 只有逐点对账才发现。

    大小写能对上的按 bug 处理直接抛错 (几乎必然是写错了); 其余只警告,
    因为"这个源还没有这个字段"是合法场景。
    """
    lower = {name.lower(): name for name in available}
    case_typos = {col: lower[col.lower()] for col in missing if col.lower() in lower}
    if case_typos:
        pairs = ", ".join(f"{k} → 实际是 {v}" for k, v in sorted(case_typos.items()))
        raise MatrixBuildError(
            f"{dataset_dir} 里没有这些列, 但大小写不同的同名列存在: {pairs}。"
            f"select_columns 请用 parquet 里的真实列名 (数据字典的写法不一定一致)"
        )
    logger.warning(
        "[raw_loader] %s: 请求的列在所有分区里都不存在, 已整列填空 —— %s; "
        "若不是「该字段尚未落地」, 请检查列名", dataset_dir, missing,
    )


def read_raw_files(
    dataset_dir: Path,
    *,
    columns: list[str] | None,
    start: pd.Timestamp | None,
    row_filters: list[dict[str, Any]] | None,
    require_files: bool,
    recursive: bool = False,
) -> pd.DataFrame:
    """读取 raw parquet 分区。

    ``recursive=False`` 保持既有的单层年度分区契约；只有显式声明
    ``loader.recursive=true`` 的数据源才递归读取类似
    ``history/year=YYYY``、``recent/date=YYYY-MM-DD`` 的嵌套分区。
    """
    candidates = dataset_dir.rglob("*.parquet") if recursive else dataset_dir.glob("*.parquet")
    files = sorted(path for path in candidates if path.is_file())
    if start is not None:
        selected: list[Path] = []
        for path in files:
            if path.stem.isdigit():
                if int(path.stem) >= int(start.year):
                    selected.append(path)
            else:
                selected.append(path)
        files = selected
    if not files:
        if require_files:
            raise MatrixBuildError(f"raw 目录无 parquet: {dataset_dir}")
        return pd.DataFrame(columns=columns or [])
    frames: list[pd.DataFrame] = []
    #: 从**所有**分区里都没找到的请求列 —— 用来区分"某几年才有的字段"(正常)
    #: 与"列名写错了"(bug)。前者按年补 NA 是对的, 后者会得到一整列空值且毫无提示。
    never_seen: set[str] = set(columns or ())
    seen_names: set[str] = set()
    for path in files:
        if columns is None:
            part = pd.read_parquet(path)
        else:
            import pyarrow.parquet as pq

            names = set(pq.read_schema(path).names)
            seen_names |= names
            never_seen -= names
            available = [col for col in columns if col in names]
            part = pd.read_parquet(path, columns=available) if available else pd.DataFrame()
            for col in columns:
                if col not in part.columns:
                    part[col] = pd.NA
            part = part[columns]
        if row_filters:
            part = apply_row_filters(part, row_filters)
        frames.append(part)
    if never_seen:
        _report_never_seen_columns(dataset_dir, sorted(never_seen), seen_names)
    if len(frames) == 1:
        return frames[0].copy()
    return pd.concat(_align_all_na_column_dtypes(frames), ignore_index=True)


def _align_all_na_column_dtypes(frames: list[pd.DataFrame]) -> list[pd.DataFrame]:
    """全 NA 列 dtype 显式对齐 — 锁定 pandas<3 的 concat 现行为并消除 FutureWarning。

    年度分区 raw 常见"字段后期才有"→ 早期分区该列全 NA (object dtype)。pandas<3 的
    concat 把 all-NA 列排除出 dtype 推断 (结果 dtype 由有值分区决定), pandas 3 将改变
    此行为并现在发 FutureWarning。本函数把全 NA 列显式 astype 到有值分区的等价 dtype
    (numpy int → float64, 与 concat 后含 NaN 的自然 upcast 一致), 值级零改动。
    """
    target: dict[Any, Any] = {}
    for frame in frames:
        if not len(frame):
            continue
        for col in frame.columns:
            if col not in target and not frame[col].isna().all():
                target[col] = frame[col].dtype
    out: list[pd.DataFrame] = []
    for frame in frames:
        if len(frame):
            casts: dict[Any, Any] = {}
            for col in frame.columns:
                dtype = target.get(col)
                if dtype is None or frame[col].dtype == dtype or not frame[col].isna().all():
                    continue
                if pd.api.types.is_bool_dtype(dtype):
                    continue  # bool 无 NaN 表示, concat 后本就退化 object — 保持原样
                if pd.api.types.is_integer_dtype(dtype) and not pd.api.types.is_extension_array_dtype(dtype):
                    casts[col] = "float64"  # numpy int 帧 concat NaN 行本就 upcast float64
                else:
                    casts[col] = dtype  # float / datetime / nullable 扩展 dtype 均容纳 NA
            if casts:
                frame = frame.astype(casts)
        out.append(frame)
    return out


def loader_row_filters(loader: dict[str, Any]) -> list[dict[str, Any]]:
    row_filters: list[dict[str, Any]] = []
    row_filter = loader.get("row_filter")
    if row_filter:
        row_filters.append(row_filter)
    row_filters.extend(loader.get("row_filters") or [])
    return row_filters


def apply_row_filters(df: pd.DataFrame, row_filters: list[dict[str, Any]]) -> pd.DataFrame:
    for row_filter in row_filters:
        column = row_filter.get("column")
        if column in df.columns:
            series = df[column].astype(str)
            if "contains" in row_filter:
                df = df[series.str.contains(str(row_filter["contains"]), na=False)]
            if "equals" in row_filter:
                df = df[series == str(row_filter["equals"])]
            if "regex" in row_filter:
                df = df[series.str.match(str(row_filter["regex"]), na=False)]
    return df


def apply_loader_ops(
    df: pd.DataFrame,
    loader: dict[str, Any],
    *,
    date_col: str | None,
) -> pd.DataFrame:
    df = apply_row_filters(df, loader_row_filters(loader))

    # melt: 宽表 (id_col + N 指标列) → 长表 (id_col, var_col, value_col)。
    melt_spec = loader.get("melt")
    if melt_spec:
        id_col = str(melt_spec["id_col"])
        var_col = str(melt_spec.get("var_col", "indicator"))
        value_col = str(melt_spec.get("value_col", "value"))
        value_columns = melt_spec.get("value_columns")  # 省略 = id_col 外全部列
        cols = [c for c in (value_columns or [c for c in df.columns if c != id_col]) if c in df.columns]
        df = df.melt(id_vars=[id_col], value_vars=cols, var_name=var_col, value_name=value_col)

    add_constant = loader.get("add_constant_field")
    if add_constant:
        df = df.copy()
        df[str(add_constant["field"])] = add_constant.get("value", 1.0)

    derive_fields = []
    derive_field = loader.get("derive_field")
    if derive_field:
        derive_fields.append(derive_field)
    derive_fields.extend(loader.get("derive_fields") or [])
    for derive_field in derive_fields:
        df = apply_derive_field(df, derive_field, date_col=date_col)

    rename_field = loader.get("rename_field")
    if rename_field:
        col_from = str(rename_field["from"])
        col_to = str(rename_field["to"])
        if col_from in df.columns and col_from != col_to:
            df = df.rename(columns={col_from: col_to})

    unit_scale_spec = loader.get("unit_scale")
    if unit_scale_spec:
        scale_field = str(unit_scale_spec["field"])
        scale_factor = float(unit_scale_spec.get("factor", 1.0))
        if scale_field in df.columns and scale_factor != 1.0:
            df[scale_field] = pd.to_numeric(df[scale_field], errors="coerce") * scale_factor

    dropna_subset = [col for col in loader.get("dropna_subset") or [] if col in df.columns]
    if dropna_subset:
        preserve_latest = pd.DataFrame()
        if loader.get("preserve_watermark_rows") and date_col and date_col in df.columns and not df.empty:
            dates = pd.to_datetime(df[date_col], errors="coerce")
            latest = dates.max()
            if pd.notna(latest):
                preserve_latest = df.loc[dates == latest].copy()
        df = df.dropna(subset=dropna_subset)
        if not preserve_latest.empty:
            remaining_dates = (
                pd.to_datetime(df[date_col], errors="coerce")
                if date_col in df.columns and not df.empty
                else pd.Series(dtype="datetime64[ns]")
            )
            latest = pd.to_datetime(preserve_latest[date_col], errors="coerce").max()
            if pd.notna(latest) and (remaining_dates.empty or not bool((remaining_dates == latest).any())):
                df = pd.concat([df, preserve_latest], ignore_index=True)

    dedupe_subset = [col for col in loader.get("drop_duplicates_subset") or [] if col in df.columns]
    if dedupe_subset:
        df = df.drop_duplicates(subset=dedupe_subset, keep="last")

    complete = loader.get("complete_snapshot_symbols")
    if complete:
        df = complete_snapshot_symbols(df, complete, date_col=date_col)

    return df.reset_index(drop=True)


def apply_derive_field(
    df: pd.DataFrame,
    derive_field: dict[str, Any],
    *,
    date_col: str | None,
) -> pd.DataFrame:
    name = str(derive_field.get("name") or "")
    if name == "coalesce":
        sources = [str(col) for col in derive_field.get("sources") or []]
        if not sources:
            raise MatrixBuildError(f"{name} requires non-empty sources")
        missing = [col for col in sources if col not in df.columns]
        if missing:
            raise MatrixBuildError(f"{name} missing raw columns: {missing}")
        target = str(derive_field.get("field") or sources[0])
        out = df.copy()
        result = pd.Series(pd.NA, index=out.index, dtype="object")
        for source in sources:
            values = out[source].astype("object")
            if pd.api.types.is_string_dtype(out[source].dtype) or out[source].dtype == object:
                text = out[source].astype("string").str.strip()
                values = values.mask(text.isin(["", "nan", "NaT", "None", "<NA>"]))
            result = result.combine_first(values)
        out[target] = result
        return out
    if name == "date_days_since_epoch":
        source = str(derive_field.get("source") or date_col or "")
        if source not in df.columns:
            raise MatrixBuildError(f"{name} missing raw column: {source}")
        target = str(derive_field.get("field") or f"{source}_days")
        dates = pd.to_datetime(df[source], errors="coerce")
        out = df.copy()
        out[target] = (dates - pd.Timestamp("1970-01-01")).dt.days
        return out
    if name == "year_end_date_from_year":
        source = str(derive_field.get("source") or "")
        if source not in df.columns:
            raise MatrixBuildError(f"{name} missing raw column: {source}")
        target = str(derive_field.get("field") or f"{source}_date")
        years = pd.to_numeric(df[source], errors="coerce").astype("Int64")
        out = df.copy()
        out[target] = pd.to_datetime(years.astype("string") + "-12-31", errors="coerce")
        return out
    if name == "symbol_from_code_exchange":
        code_col = str(derive_field.get("code") or "")
        exchange_col = str(derive_field.get("exchange") or "")
        if code_col not in df.columns or exchange_col not in df.columns:
            raise MatrixBuildError(f"{name} missing raw columns: {[code_col, exchange_col]}")
        target = str(derive_field.get("field") or "symbol")
        codes = df[code_col].astype(str).str.strip().str.zfill(6)
        exchanges = df[exchange_col].astype(str).str.strip().str.upper()
        out = df.copy()
        out[target] = codes + "." + exchanges
        return out
    if name == "report_key_from_year_id":
        year_col = str(derive_field.get("year") or "")
        id_col = str(derive_field.get("id") or "")
        if year_col not in df.columns or id_col not in df.columns:
            raise MatrixBuildError(f"{name} missing raw columns: {[year_col, id_col]}")
        target = str(derive_field.get("field") or "report_key")
        years_num = pd.to_numeric(df[year_col], errors="coerce").astype("Int64")
        ids_num = pd.to_numeric(df[id_col], errors="coerce").astype("Int64")
        valid = years_num.notna() & ids_num.notna()
        keys = pd.Series(pd.NA, index=df.index, dtype="string")
        keys.loc[valid] = years_num.astype("string").loc[valid] + ":" + ids_num.astype("string").loc[valid]
        out = df.copy()
        out[target] = keys
        return out
    if name == "curve_key_from_curve_term":
        required = {"curve_code", "yield_type_code", "years_to_maturity"}
        missing = sorted(required.difference(df.columns))
        if missing:
            raise MatrixBuildError(f"{name} missing raw columns: {missing}")
        out = df.copy()
        target = str(derive_field.get("field") or "curve_key")
        curve = pd.to_numeric(out["curve_code"], errors="coerce").astype("Int64").astype(str)
        ytype = pd.to_numeric(out["yield_type_code"], errors="coerce").astype("Int64").astype(str)
        term = out["years_to_maturity"].map(_format_term)
        out[target] = "curve" + curve + "_yt" + ytype + "_" + term + "y"
        return out
    raise MatrixBuildError(f"unsupported derive_field: {name}")


def complete_snapshot_symbols(
    df: pd.DataFrame,
    complete: dict[str, Any],
    *,
    date_col: str | None,
) -> pd.DataFrame:
    snapshot_date_col = str(complete.get("date_col") or date_col or "")
    symbol_col = str(complete.get("symbol_col") or "")
    field = str(complete.get("field") or "")
    required = {snapshot_date_col, symbol_col, field}
    missing = sorted(col for col in required if col not in df.columns)
    if missing:
        raise MatrixBuildError(f"complete_snapshot_symbols missing raw columns: {missing}")
    fill_value = complete.get("fill_value", 0.0)
    dates = pd.DatetimeIndex(pd.to_datetime(df[snapshot_date_col], errors="coerce").dropna().unique()).sort_values()
    symbols = pd.Index(df[symbol_col].dropna().astype(str).drop_duplicates().sort_values())
    base = pd.MultiIndex.from_product([dates, symbols], names=[snapshot_date_col, symbol_col]).to_frame(index=False)
    current = df.copy()
    current[snapshot_date_col] = pd.to_datetime(current[snapshot_date_col], errors="coerce")
    current[symbol_col] = current[symbol_col].astype(str)
    current = current.drop_duplicates([snapshot_date_col, symbol_col], keep="last")
    out = base.merge(current, on=[snapshot_date_col, symbol_col], how="left")
    out[field] = out[field].fillna(fill_value)
    return out


def _format_term(value: object) -> str:
    number = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    if pd.isna(number):
        return str(value)
    number = float(number)
    return str(int(number)) if number.is_integer() else f"{number:g}"
