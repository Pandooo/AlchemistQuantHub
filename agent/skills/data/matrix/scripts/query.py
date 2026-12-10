"""source-agnostic MatrixAdapter — 标准 PIT 矩阵只读查询接口。

特点:
- 零数据源假设、零外部项目依赖，支持任意本地/共享目录作为矩阵根（单根或优先级多根）；
- 兼容目录分区存储（年块 + 水位年逐日）、目录内 ``data.parquet`` 与单文件 ``<name>.parquet``；
- 严格 PIT 切片: ``ann_date <= T`` 后按 ``biz_date`` 逐列取最后非空观测（或 ``keep_ann=True`` 保留完整双轴历史）；
- 物理列默认 Wind 风格，出口按 ``code_style``（默认 ``'wind'``）统一翻译并缓存。
"""

from __future__ import annotations

import fnmatch
import json
import os
from collections import OrderedDict
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from . import store
from .manifest import MANIFEST_FILENAME, load_asset_manifest
from .pit import (
    asof_resample_to_daily,
    event_state_asof_to_calendar,
    event_state_at,
    is_pit_index,
    sparse_observation_asof_to_calendar,
)
from .symbols import (
    CodeStyle,
    normalize_symbol,
    parse_asset_cat,
    resolve_code_style,
    translate,
    translate_columns,
    translate_index,
)


def _single_file_path(matrix_dir_path: Path) -> Path:
    return matrix_dir_path.parent / f"{matrix_dir_path.name}.parquet"


def _dir_single_parquet(matrix_dir_path: Path) -> Path:
    return matrix_dir_path / "data.parquet"


def _storage_layout(matrix_dir_path: Path) -> str | None:
    if store.exists(matrix_dir_path):
        return "dir"
    if _dir_single_parquet(matrix_dir_path).is_file():
        return "dir_single"
    if _single_file_path(matrix_dir_path).is_file():
        return "single_file"
    return None


def _ann_equals_biz(index: pd.MultiIndex) -> bool:
    if index.nlevels != 2:
        return False
    ann = pd.DatetimeIndex(pd.to_datetime(index.get_level_values(0)))
    biz = pd.DatetimeIndex(pd.to_datetime(index.get_level_values(1)))
    return ann.equals(biz) and not biz.has_duplicates


def _slice_monotonic_dates(
    df: pd.DataFrame,
    *,
    start: str | pd.Timestamp | None = None,
    end: str | pd.Timestamp | None = None,
) -> pd.DataFrame:
    if not isinstance(df.index, pd.DatetimeIndex) or not df.index.is_monotonic_increasing:
        if start is not None:
            df = df.loc[df.index >= pd.Timestamp(start)]
        if end is not None:
            df = df.loc[df.index <= pd.Timestamp(end)]
        return df
    left = 0 if start is None else int(df.index.searchsorted(pd.Timestamp(start), side="left"))
    right = len(df) if end is None else int(df.index.searchsorted(pd.Timestamp(end), side="right"))
    return df.iloc[left:right]


def _event_state_snapshot_frame(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
        flat = df.sort_index().reset_index(level="biz_date", drop=True)
        flat.index = pd.DatetimeIndex(pd.to_datetime(flat.index), name="date")
        return flat[~flat.index.duplicated(keep="last")]
    if not isinstance(df.index, pd.DatetimeIndex):
        df = df.copy()
        df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")
    return df.sort_index()


def _is_event_state_snapshot(path: Path) -> bool:
    mp = path / MANIFEST_FILENAME
    if mp.is_file():
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
            if data.get("extra", {}).get("event_state_snapshot"):
                return True
        except Exception:
            pass
    md = path.with_suffix(".md")
    if md.is_file():
        try:
            for line in md.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("- 频率:") and "event_state_snapshot" in line:
                    return True
        except OSError:
            pass
    return False


def _otv_to_industry_dummy(
    df: pd.DataFrame,
    target_calendar: list[str] | pd.DatetimeIndex,
    *,
    event_state_snapshot: bool = False,
) -> pd.DataFrame:
    cal_idx = pd.DatetimeIndex(pd.to_datetime(target_calendar), name="date")
    if event_state_snapshot:
        df_daily = event_state_asof_to_calendar(_event_state_snapshot_frame(df), cal_idx)
    else:
        if not isinstance(df.index, pd.DatetimeIndex):
            df = df.copy()
            df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")
        df_daily = sparse_observation_asof_to_calendar(df, cal_idx)

    long = df_daily.stack(future_stack=True).rename("industry").reset_index()
    long.columns = ["date", "stock", "industry"]
    long = long.dropna(subset=["industry"])
    if long.empty:
        return pd.DataFrame(index=cal_idx)
    long["dummy"] = 1.0
    ootv = long.pivot_table(
        index="date",
        columns=["industry", "stock"],
        values="dummy",
        aggfunc="first",
    )
    ootv.index.name = "date"
    ootv = ootv.reindex(cal_idx)
    ootv.columns.names = ["industry", "stock"]
    return ootv


def _read_parquet_file(pq_path: Path, columns: list[str] | None = None) -> pd.DataFrame:
    read_cols = columns
    if read_cols is not None:
        try:
            import pyarrow.parquet as pq

            schema = pq.read_schema(pq_path)
            index_cols = store._index_columns_from_schema(schema)
            available = set(schema.names)
            read_cols = [c for c in list(read_cols) + index_cols if c in available]
        except Exception:
            pass
    return pd.read_parquet(pq_path, columns=read_cols)


def _load_matrix_frame(
    path: Path,
    *,
    upto: pd.Timestamp | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    layout = _storage_layout(path)
    if layout == "dir":
        if upto is not None:
            return store.read_upto(path, upto, columns=columns)
        return store.read_all(path, columns=columns)
    if layout == "dir_single":
        return _read_parquet_file(_dir_single_parquet(path), columns=columns)
    if layout == "single_file":
        return _read_parquet_file(_single_file_path(path), columns=columns)
    raise FileNotFoundError(f"matrix {path} 不存在（未找到目录分区、data.parquet 或同名 .parquet）")


class MatrixAdapter:
    """源无关的标准矩阵查询适配器（支持单根或优先级多根）。"""

    def __init__(
        self,
        matrix_root: str | Path | Sequence[str | Path] | None = None,
        *,
        extra_roots: Sequence[str | Path] | None = None,
        code_style: CodeStyle | None = None,
        preload_bundle: Any | None = None,
        strict_preload: bool = False,
    ) -> None:
        roots: list[Path] = []
        if matrix_root is None:
            roots.append(Path(os.environ.get("MATRIX_ROOT") or "./matrix_store"))
        elif isinstance(matrix_root, (str, Path)):
            roots.append(Path(matrix_root))
        else:
            roots.extend(Path(r) for r in matrix_root)
        if extra_roots:
            roots.extend(Path(r) for r in extra_roots)
        if not roots:
            roots.append(Path("./matrix_store"))

        dedup: list[Path] = []
        seen: set[Path] = set()
        for r in roots:
            if r not in seen:
                dedup.append(r)
                seen.add(r)

        self.matrix_roots: tuple[Path, ...] = tuple(dedup)
        self.matrix_root: Path = self.matrix_roots[0]
        self.code_style: CodeStyle = resolve_code_style(code_style)
        self._preload_bundle = preload_bundle
        self.strict_preload = bool(strict_preload)
        if self.strict_preload and preload_bundle is None:
            raise ValueError("strict_preload=True requires preload_bundle")
        self._translated_columns_cache: OrderedDict[int, tuple[pd.Index, pd.Index]] = OrderedDict()

    @property
    def is_preloaded(self) -> bool:
        return self._preload_bundle is not None

    def close(self) -> None:
        self._translated_columns_cache.clear()
        if self._preload_bundle is not None and hasattr(self._preload_bundle, "close"):
            self._preload_bundle.close()

    def _has_preloaded(self, name: str) -> bool:
        return self._preload_bundle is not None and name in self._preload_bundle.names

    def _translate_frame_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        if df is None or df.empty or not len(df.columns):
            return df
        source = df.columns
        key = id(source)
        cached = self._translated_columns_cache.get(key)
        if cached is not None and cached[0] is source:
            self._translated_columns_cache.move_to_end(key)
            translated = cached[1]
            if translated is source:
                return df
            out = df.copy(deep=False)
            out.columns = translated
            return out

        translated_frame = translate_columns(df, self.code_style)
        self._translated_columns_cache[key] = (source, translated_frame.columns)
        self._translated_columns_cache.move_to_end(key)
        while len(self._translated_columns_cache) > 256:
            self._translated_columns_cache.popitem(last=False)
        return translated_frame

    def _matrix_path(self, name: str) -> Path:
        for root in self.matrix_roots:
            cand = store.matrix_dir(root, name)
            if _storage_layout(cand) is not None:
                return cand
        return store.matrix_dir(self.matrix_root, name)

    def _require_path(self, name: str) -> Path:
        path = self._matrix_path(name)
        if self._has_preloaded(name):
            return path
        if self.strict_preload:
            raise FileNotFoundError(f"matrix {name!r} is not present in strict preload bundle")
        if _storage_layout(path) is None:
            searched = ", ".join(str(r) for r in self.matrix_roots)
            raise FileNotFoundError(f"matrix {name!r} 不存在（已搜索根目录: {searched}）")
        return path

    def exists(self, name: str) -> bool:
        if self._has_preloaded(name):
            return True
        if self.strict_preload:
            return False
        return any(
            _storage_layout(store.matrix_dir(root, name)) is not None
            for root in self.matrix_roots
        )

    def resolve_source(self, name: str) -> dict[str, Any] | None:
        """溯源：报告 matrix 在多根列表中的命中路径、存储布局与被遮盖根。"""
        hits: list[tuple[Path, Path, str]] = []
        for root in self.matrix_roots:
            cand = store.matrix_dir(root, name)
            layout = _storage_layout(cand)
            if layout == "dir":
                hits.append((root, cand, "dir"))
            elif layout == "dir_single":
                hits.append((root, _dir_single_parquet(cand), "dir_single"))
            elif layout == "single_file":
                hits.append((root, _single_file_path(cand), "single_file"))
        if not hits:
            return None
        win_root, win_path, layout = hits[0]
        manifest_path = (win_root / name / MANIFEST_FILENAME) if layout != "single_file" else (win_root / f"{name}.manifest.json")
        return {
            "name": name,
            "root": str(win_root),
            "path": str(win_path),
            "layout": layout,
            "has_manifest": manifest_path.is_file(),
            "shadowed_roots": [str(r) for r, _, _ in hits[1:]],
        }

    # 兼容别名
    resolve_matrix_source = resolve_source

    def list(self, *, prefix: str | None = None) -> list[str]:
        """列举所有配置根目录下的矩阵名称。"""
        names: set[str] = (
            set(self._preload_bundle.names) if self._preload_bundle is not None else set()
        )
        if not self.strict_preload:
            for root in self.matrix_roots:
                if not root.is_dir():
                    continue
                names.update(store.list_matrices(root))
                for child in root.iterdir():
                    if child.name.startswith((".", "_")):
                        continue
                    if child.is_dir() and (child / "data.parquet").is_file():
                        names.add(child.name)
                    elif child.is_file() and child.suffix == ".parquet":
                        names.add(child.stem)
        out = sorted(names)
        if prefix:
            out = [n for n in out if n.startswith(prefix)]
        return out

    def list_matching(self, pattern: str) -> list[str]:
        return [n for n in self.list() if fnmatch.fnmatch(n, pattern)]

    def list_columns(self, name: str, *, include_index: bool = False) -> dict[str, Any]:
        """只读 Parquet 元数据列举数据列与索引列。"""
        import pyarrow.parquet as pq

        path = self._require_path(name)
        layout = _storage_layout(path)
        if layout == "dir":
            schema = store.last_file_schema(path)
        elif layout == "dir_single":
            schema = pq.read_schema(_dir_single_parquet(path))
        else:
            schema = pq.read_schema(_single_file_path(path))
        assert schema is not None
        all_columns = [str(c) for c in schema.names]
        index_cols = set(store._index_columns_from_schema(schema))
        data_cols = [
            c
            for c in all_columns
            if (include_index or c not in index_cols) and not c.startswith("__")
        ]
        return {
            "matrix_name": name,
            "path": str(path),
            "columns": data_cols,
            "data_columns": data_cols,
            "index_columns": sorted(index_cols),
            "all_columns": all_columns,
        }

    def inspect(self, name: str) -> dict[str, Any]:
        """返回矩阵轻量元数据（形状、文件数、水位、可选 ``_manifest.json``）。"""
        import pyarrow.parquet as pq

        path = self._require_path(name)
        layout = _storage_layout(path)
        rows = 0
        size_bytes = 0
        n_files = 0
        watermark_str: str | None = None
        idx_levels: int | None = None
        cols = 0

        if layout == "dir":
            data_files = store.list_data_files(path)
            n_files = len(data_files)
            for f in data_files:
                rows += int(pq.read_metadata(str(f)).num_rows)
                size_bytes += int(f.stat().st_size)
            cols = len(store.last_file_columns(path))
            wm = store.watermark(path)
            watermark_str = wm.strftime("%Y-%m-%d") if wm is not None else None
            idx_levels = store.index_nlevels(path)
        else:
            pq_file = _dir_single_parquet(path) if layout == "dir_single" else _single_file_path(path)
            meta = pq.read_metadata(str(pq_file))
            schema = pq.read_schema(pq_file)
            index_cols = set(store._index_columns_from_schema(schema))
            rows = int(meta.num_rows)
            cols = len([c for c in schema.names if c not in index_cols and not c.startswith("__")])
            size_bytes = int(pq_file.stat().st_size)
            n_files = 1
            idx_levels = len(index_cols) or 1

        manifest_dict: dict[str, Any] | None = None
        for cand in (path, _single_file_path(path)):
            try:
                manifest_dict = load_asset_manifest(cand).to_dict()
                break
            except Exception:
                continue

        return {
            "matrix_name": name,
            "path": str(path),
            "layout": layout,
            "rows": rows,
            "cols": cols,
            "size_bytes": size_bytes,
            "n_data_files": n_files,
            "index_nlevels": idx_levels,
            "watermark": watermark_str or (manifest_dict or {}).get("state", {}).get("date_max"),
            "manifest": manifest_dict,
        }

    def _read_frame(
        self,
        name: str,
        path: Path,
        *,
        upto: pd.Timestamp | None = None,
        columns: list[str] | None = None,
    ) -> pd.DataFrame:
        if self._has_preloaded(name):
            frame = self._preload_bundle.frame(name)
            if upto is not None and len(frame.index):
                if isinstance(frame.index, pd.MultiIndex):
                    axis = pd.DatetimeIndex(pd.to_datetime(frame.index.get_level_values(0)))
                else:
                    axis = pd.DatetimeIndex(pd.to_datetime(frame.index))
                if axis.is_monotonic_increasing:
                    stop = int(axis.searchsorted(pd.Timestamp(upto), side="right"))
                    frame = frame.iloc[:stop]
                else:
                    frame = frame.loc[axis <= pd.Timestamp(upto)]
            if columns is not None:
                avail = [c for c in columns if c in frame.columns]
                frame = frame.loc[:, avail]
            return frame
        return _load_matrix_frame(path, upto=upto, columns=columns)

    def _index_nlevels(self, name: str, path: Path) -> int:
        if self._has_preloaded(name):
            return int(self._preload_bundle.frame(name).index.nlevels)
        n = store.index_nlevels(path)
        if n is not None:
            return int(n)
        return int(self.inspect(name).get("index_nlevels") or 1)

    def load_frame(
        self,
        name: str,
        *,
        columns: list[str] | None = None,
        translate_output: bool = True,
    ) -> pd.DataFrame:
        """读取保留原始物理索引的完整矩阵。"""
        path = self._require_path(name)
        parquet_columns = None
        if columns is not None:
            requested = [translate(str(col), "wind") for col in columns]
            schema = store.last_file_schema(path)
            if schema is not None:
                available = set(schema.names)
                parquet_columns = [c for c in requested if c in available] or None
            else:
                parquet_columns = requested
        df = self._read_frame(name, path, columns=parquet_columns)
        return self._translate_frame_columns(df) if translate_output else df

    def iter_frame_batches(
        self,
        name: str,
        *,
        start: str | pd.Timestamp,
        end: str | pd.Timestamp,
        columns: list[str] | None = None,
        batch_size: int = 100_000,
        translate_output: bool = False,
    ) -> Iterator[pd.DataFrame]:
        """有界内存流式扫描分区矩阵指定日期区间。"""
        path = self._require_path(name)
        for frame in store.iter_frame_batches_between(
            path, start, end, columns=columns, batch_size=batch_size
        ):
            yield self._translate_frame_columns(frame) if translate_output else frame

    def get_matrix(
        self,
        name: str,
        *,
        T: str | pd.Timestamp | None = None,
        start: str | None = None,
        end: str | None = None,
        universe: list[str] | None = None,
        columns: list[str] | None = None,
        keep_ann: bool = False,
        pit_anchor_matrix: str | None = None,
        target_calendar: list[str] | pd.DatetimeIndex | None = None,
        as_industry_dummy: bool = False,
    ) -> pd.DataFrame:
        """按需加载并执行严格 PIT 切片。

        - ``T``: PIT 可见性截止日，仅保留 ``ann_date <= T``；
        - ``keep_ann=False``（默认）: 将双轴 ``(ann_date, biz_date)`` 投影为 ``biz_date × symbol``
          （同一 ``biz_date`` 按列取最新非空可见观测）；
        - ``keep_ann=True``: 保留完整 ``MultiIndex(ann_date, biz_date)`` 历史，与 ``start/end`` 互斥；
        - ``start/end``: 对投影后的时间轴切片；
        - ``columns/universe``: 标的列裁剪与对齐（自动匹配 Wind 物理列再按出口 ``code_style`` 翻译）。
        """
        if keep_ann:
            if pit_anchor_matrix is not None or as_industry_dummy:
                raise ValueError(f"get_matrix({name!r}) keep_ann=True 与 pit_anchor_matrix / as_industry_dummy 互斥")
            if start is not None or end is not None:
                raise ValueError(f"get_matrix({name!r}) keep_ann=True 不支持 start/end，请用 T 限定可见性上界")

        path = self._require_path(name)
        upto = pd.Timestamp(T) if (T is not None and self._index_nlevels(name, path) >= 2) else None

        pushdown_columns: list[str] | None = None
        requested = columns or universe
        if requested and pit_anchor_matrix is None and not as_industry_dummy:
            cat = parse_asset_cat(name)
            pushdown_columns = [normalize_symbol(str(c), cat) for c in requested]
            try:
                phys = set(store.last_file_columns(path))
            except Exception:
                phys = set()
            if phys and not phys.intersection(pushdown_columns):
                pushdown_columns = None

        try:
            df = self._read_frame(name, path, upto=upto, columns=pushdown_columns)
            if pushdown_columns and len(df.columns) == 0:
                df = self._read_frame(name, path, upto=upto)
        except Exception:
            if pushdown_columns is None:
                raise
            df = self._read_frame(name, path, upto=upto)

        event_state_snapshot = _is_event_state_snapshot(path)

        if is_pit_index(df.index):
            version_free_daily = _ann_equals_biz(df.index)
            if T is not None:
                T_ts = pd.Timestamp(T)
                ann_dates = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values("ann_date")))
                if ann_dates.is_monotonic_increasing:
                    stop = int(ann_dates.searchsorted(T_ts, side="right"))
                    df = df.iloc[:stop]
                else:
                    df = df.loc[ann_dates <= T_ts]
            if keep_ann:
                df = df.sort_index()
            elif df.index.nlevels > 2:
                raise ValueError(
                    f"get_matrix({name!r}) 含额外行身份层 {df.index.names!r}，请显式传 keep_ann=True"
                )
            elif version_free_daily:
                biz_dates = pd.DatetimeIndex(
                    pd.to_datetime(df.index.get_level_values("biz_date")),
                    name="biz_date",
                )
                projected = df.copy(deep=False)
                projected.index = biz_dates
                df = projected
            elif not df.empty:
                df = df.reset_index(level="ann_date", drop=True).groupby(level=0).last()
        elif keep_ann:
            raise ValueError(
                f"get_matrix({name!r}) keep_ann=True 要求 MultiIndex(ann_date, biz_date)，实际 {type(df.index).__name__}"
            )

        if pit_anchor_matrix is not None:
            if target_calendar is None:
                raise ValueError(f"get_matrix({name!r}) 启用 pit_anchor_matrix 需要传 target_calendar")
            anchor_path = self._require_path(pit_anchor_matrix)
            anchor_df = self._read_frame(pit_anchor_matrix, anchor_path)
            df = asof_resample_to_daily(df, anchor_df, target_calendar)

        if as_industry_dummy:
            if pit_anchor_matrix is not None:
                raise ValueError(f"get_matrix({name!r}) as_industry_dummy 与 pit_anchor_matrix 互斥")
            if target_calendar is None:
                raise ValueError(f"get_matrix({name!r}) 启用 as_industry_dummy 需要传 target_calendar")
            df = _otv_to_industry_dummy(df, target_calendar, event_state_snapshot=event_state_snapshot)

        if not keep_ann:
            df = _slice_monotonic_dates(df, start=start, end=end)

        cols = columns or universe
        if cols:
            cat = parse_asset_cat(name)
            norm_cols = [normalize_symbol(str(c), cat) for c in cols]
            df = df.reindex(columns=norm_cols)

        return self._translate_frame_columns(df)

    def load_panel(
        self,
        name: str,
        *,
        start: str | None = None,
        end: str | None = None,
        calendar: list[str] | pd.DatetimeIndex | None = None,
        universe: list[str] | None = None,
    ) -> pd.DataFrame:
        """加载日频稠密矩阵 (``ann_date == biz_date``) 为 ``date × symbol``。"""
        path = self._require_path(name)
        df = self._read_frame(name, path)
        if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
            df = df.droplevel("ann_date")
            df = df[~df.index.duplicated(keep="last")]
        if not isinstance(df.index, pd.DatetimeIndex):
            df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")
        df = df.sort_index()
        df = _slice_monotonic_dates(df, start=start, end=end)
        if calendar is not None:
            df = df.reindex(pd.DatetimeIndex(pd.to_datetime(calendar), name="date"))
        if universe:
            cat = parse_asset_cat(name)
            df = df.reindex(columns=[normalize_symbol(str(c), cat) for c in universe])
        return self._translate_frame_columns(df)

    def load_state_panel(
        self,
        name: str,
        *,
        start: str | None = None,
        end: str | None = None,
        calendar: list[str] | pd.DatetimeIndex,
        universe: list[str] | None = None,
    ) -> pd.DataFrame:
        """稀疏 PIT 矩阵 -> 按目标日历 backward as-of 展开的日频面板。"""
        path = self._require_path(name)
        df = self._read_frame(name, path)
        cal = pd.DatetimeIndex(pd.to_datetime(calendar), name="date")
        is_snap = _is_event_state_snapshot(path)

        if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
            if is_snap:
                panel = event_state_asof_to_calendar(_event_state_snapshot_frame(df), cal)
            else:
                panel = sparse_observation_asof_to_calendar(df.sort_index().droplevel("biz_date"), cal)
        else:
            if is_snap:
                panel = event_state_asof_to_calendar(_event_state_snapshot_frame(df), cal)
            else:
                panel = sparse_observation_asof_to_calendar(df, cal)

        panel = _slice_monotonic_dates(panel, start=start, end=end)
        if universe:
            cat = parse_asset_cat(name)
            panel = panel.reindex(columns=[normalize_symbol(str(c), cat) for c in universe])
        return self._translate_frame_columns(panel)

    def state_at(
        self,
        name: str,
        T: str | pd.Timestamp,
        *,
        universe: list[str] | None = None,
    ) -> pd.Series:
        """单截面 PIT 查询：截至 ``T`` 每个标的的最新可见值。"""
        path = self._require_path(name)
        T_ts = pd.Timestamp(T)
        df = self._read_frame(name, path, upto=T_ts)
        is_snap = _is_event_state_snapshot(path)

        if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
            df = df[df.index.get_level_values("ann_date") <= T_ts]
            if df.empty:
                return pd.Series(dtype=float, name=str(T)[:10])
            if is_snap:
                result = event_state_at(_event_state_snapshot_frame(df), T_ts)
            else:
                result = sparse_observation_asof_to_calendar(
                    df.sort_index().droplevel("biz_date"), [T_ts]
                ).iloc[-1]
        else:
            if not isinstance(df.index, pd.DatetimeIndex):
                df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")
            if is_snap:
                result = event_state_at(df, T_ts)
                if result.empty:
                    return result
            else:
                panel = sparse_observation_asof_to_calendar(df, [T_ts])
                if panel.empty:
                    return pd.Series(dtype=float, name=str(T)[:10])
                result = panel.iloc[-1]

        result.name = str(T)[:10]
        if universe:
            cat = parse_asset_cat(name)
            result = result.reindex([normalize_symbol(str(c), cat) for c in universe])
        return translate_index(result, self.code_style)
