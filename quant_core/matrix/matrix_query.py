"""MatrixAdapter — 按需查询接口 (主入口)。

任何模块取数都走这里。内部:
1. 找 .data/matrix/<name>.parquet
2. 调 time_consistency.check (传入 raw_paths 时)
3. 不一致 → 抛警告并提示显式 build/update
4. 返回 matrix DataFrame (按 start/end/universe/columns 切片)

★ 出口代码风格 (code_style)
- matrix 物理列名永远 Wind (``.SH/.SZ/.BJ``), 由 raw_to_matrix + symbol_normalize 归一化
- adapter 在数据出口按 ``code_style`` 翻译列名 / Series.index, 让下游消费者拿到的代码格式一致
- 默认从 ``config/settings.yaml`` 的 ``data.code_style`` 读, 缺省 ``'wind'`` (标准层 matrix / pools / features 全局统一; ``rqalpha_bridge`` 在桥接边界显式切 ``'ricequant'``)
- 同一 adapter 实例的所有出口都是一种格式; 跨格式 join 应构造多个 adapter 实例
"""

from __future__ import annotations

import re
import warnings
from collections import OrderedDict
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.matrix import store
from quant_core.matrix.code_style import (
    CodeStyle,
    resolve_code_style,
    translate,
    translate_columns,
    translate_index,
)
from quant_core.matrix.event_state import (
    event_state_asof_to_calendar,
    event_state_at,
    sparse_observation_asof_to_calendar,
)
from quant_core.matrix.matrix_updater import MatrixUpdater
from quant_core.matrix.preload import (
    MatrixPreloadBundle,
    MatrixPreloadFrameSemantics,
    MatrixPreloadIntegrityError,
)
from quant_core.matrix.raw_to_matrix import FormType, convert
from quant_core.matrix.symbol_normalize import normalize_symbol, parse_asset_cat
from quant_core.matrix.time_consistency import check


def _legacy_single_file(path: Path) -> Path:
    """迁移窗口 fallback: 旧单文件 <name>.parquet (A-PR3 全量迁移后删除)。"""
    return path.parent / f"{path.name}.parquet"


def _matrix_storage_exists(path: Path) -> bool:
    """目录式 (新) 或旧单文件 (迁移窗口) 任一存在。"""
    return store.exists(path) or _legacy_single_file(path).exists()


def _ann_equals_biz(index: pd.MultiIndex) -> bool:
    """Return whether a dual-index frame is a version-free daily panel."""
    if index.nlevels != 2:
        return False
    ann = pd.DatetimeIndex(pd.to_datetime(index.get_level_values(0)))
    biz = pd.DatetimeIndex(pd.to_datetime(index.get_level_values(1)))
    return ann.equals(biz) and not biz.has_duplicates


def _is_pit_multiindex(index: pd.Index) -> bool:
    """Return whether the first two named levels form the platform PIT axes."""
    return isinstance(index, pd.MultiIndex) and index.nlevels >= 2 and index.names[:2] == ["ann_date", "biz_date"]


def _slice_monotonic_dates(
    df: pd.DataFrame,
    *,
    start: str | pd.Timestamp | None = None,
    end: str | pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Slice a monotonic DatetimeIndex through positional views when possible."""
    if not isinstance(df.index, pd.DatetimeIndex) or not df.index.is_monotonic_increasing:
        if start is not None:
            df = df.loc[df.index >= pd.Timestamp(start)]
        if end is not None:
            df = df.loc[df.index <= pd.Timestamp(end)]
        return df
    left = 0 if start is None else int(df.index.searchsorted(pd.Timestamp(start), side="left"))
    right = len(df) if end is None else int(df.index.searchsorted(pd.Timestamp(end), side="right"))
    return df.iloc[left:right]


def _load_matrix_frame(
    path: Path,
    *,
    upto: pd.Timestamp | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """统一读入口: 目录式优先, 旧单文件 fallback (带 DeprecationWarning)。

    upto: PIT 截断预过滤 (文件名轴)。仅当目录式且 PIT MultiIndex
    (文件名轴 == ann_date == T 截断轴) 时用于减少读文件数; 精确
    ann_date<=T 过滤仍由调用方保留。单 index matrix 的 upto 语义由调用方决定是否传入
    (state_at 的 as-of ≤ T 与文件名轴一致, 可传)。
    """
    if store.exists(path):
        if upto is not None:
            return store.read_upto(path, upto, columns=columns)
        return store.read_all(path, columns=columns)
    legacy = _legacy_single_file(path)
    if legacy.exists():
        warnings.warn(
            f"[matrix_query] {path.name} 仍是旧单文件布局; 请运行 "
            "bin/migrate_matrix_to_daily_dirs.py 迁移到目录式单日存储",
            DeprecationWarning,
            stacklevel=3,
        )
        read_columns = columns
        if read_columns is not None:
            try:
                import pyarrow.parquet as pq

                available = set(pq.ParquetFile(legacy).schema.names)
                read_columns = [c for c in read_columns if c in available]
            except Exception:
                pass
        return pd.read_parquet(legacy, columns=read_columns)
    raise FileNotFoundError(f"matrix {path} 不存在 (目录式与旧单文件均未找到)")


def _otv_sparse_ffill_to_calendar(df: pd.DataFrame, target_calendar: list[str] | pd.DatetimeIndex) -> pd.DataFrame:
    """Backward-compatible alias: sparse OTV → calendar dense as-of.

    Args:
        df: 稀疏 OTV matrix, index=DatetimeIndex 或 int (OV 快照), columns=stock, value=numeric
        target_calendar: 目标日历

    Returns:
        dense OTV: index=DatetimeIndex (日频), columns 与原 df 一致.
    """
    return sparse_observation_asof_to_calendar(df, target_calendar)


def _otv_to_industry_dummy(
    df: pd.DataFrame,
    target_calendar: list[str] | pd.DatetimeIndex,
    *,
    event_state_snapshot: bool = False,
) -> pd.DataFrame:
    """OTV industry membership → OOTV one-hot dummy.

    Args:
        df: OTV matrix, index=DatetimeIndex (调整日), columns=stock_code,
            value=industry_code. 普通稀疏 OTV 中 NaN 表示该 stock 当日无变更;
            event_state_snapshot 中 NaN 表示该 stock 当日显式无行业状态.
        target_calendar: 目标交易日历
        event_state_snapshot: True 时按完整事件快照 row-level merge-asof
            到日历, 不做列级 ffill.

    Returns:
        OOTV DataFrame, index=DatetimeIndex, columns=MultiIndex(industry, stock),
        value=1.0 表示 t 时刻 stock 属于 industry, NaN 表示不属于.
    """
    cal_idx = pd.DatetimeIndex(pd.to_datetime(target_calendar), name="date")

    if event_state_snapshot:
        df_daily = event_state_asof_to_calendar(_event_state_snapshot_frame(df), cal_idx)
    else:
        if not isinstance(df.index, pd.DatetimeIndex):
            df = df.copy()
            df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")

        df_daily = _otv_sparse_ffill_to_calendar(df, cal_idx)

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


def _event_state_snapshot_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Flatten an event_state_snapshot matrix without column-level filling."""
    if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
        flat = df.sort_index().reset_index(level="biz_date", drop=True)
        flat.index = pd.DatetimeIndex(pd.to_datetime(flat.index), name="date")
        return flat[~flat.index.duplicated(keep="last")]
    if not isinstance(df.index, pd.DatetimeIndex):
        df = df.copy()
        df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")
    return df.sort_index()


def _matrix_metadata_text(path: Path) -> str | None:
    """Read optional matrix documentation once for semantic inspection."""

    md_path = path.with_suffix(".md")
    if not md_path.exists():
        return None
    try:
        return md_path.read_text(encoding="utf-8")
    except OSError:
        return None


def _is_event_state_snapshot(path: Path, *, metadata_text: str | None = None) -> bool:
    """Return True when matrix metadata declares complete event-state rows."""

    text = metadata_text if metadata_text is not None else _matrix_metadata_text(path)
    if text is None:
        return False
    for line in text.splitlines():
        if line.strip().startswith("- 频率:"):
            return "event_state_snapshot" in line
    return False


_NON_PIT_KEYWORDS = ("追溯修正快照", "非严格 PIT", "不得作为正式财务因子")


def _non_pit_warning(
    path: Path,
    name: str,
    *,
    metadata_text: str | None = None,
) -> str | None:
    """Return the warning message encoded by matrix documentation, if any."""

    text = metadata_text if metadata_text is not None else _matrix_metadata_text(path)
    if text is None:
        return None
    for kw in _NON_PIT_KEYWORDS:
        if kw in text:
            return (
                f"matrix '{name}' 元数据含非 PIT 标记 ('{kw}')。"
                f"该 matrix 不适合作为正式 PIT 因子输入，请改用 RiceQuant/Gild PIT 源。"
            )
    return None


def _disk_frame_semantics(name: str, path: Path) -> MatrixPreloadFrameSemantics:
    """Capture disk-backed query semantics for preload transport."""

    metadata_text = _matrix_metadata_text(path)
    index_nlevels = store.index_nlevels(path)
    if index_nlevels is None:
        legacy = _legacy_single_file(path)
        if not legacy.exists():
            raise MatrixPreloadIntegrityError(f"matrix {name!r} has no readable index-level metadata")
        index_nlevels = pd.read_parquet(legacy).index.nlevels
    watermark = store.watermark(path)
    legacy = _legacy_single_file(path)
    if watermark is None and legacy.exists():
        watermark = pd.Timestamp.fromtimestamp(legacy.stat().st_mtime).normalize()
    warning = _non_pit_warning(path, name, metadata_text=metadata_text)
    return MatrixPreloadFrameSemantics(
        index_nlevels=int(index_nlevels),
        watermark=watermark.strftime("%Y-%m-%d") if watermark is not None else None,
        event_state_snapshot=_is_event_state_snapshot(
            path,
            metadata_text=metadata_text,
        ),
        non_pit=warning is not None,
        non_pit_warning=warning,
    )


class MatrixAdapter:
    """统一查询接口。

    Parameters
    ----------
    matrix_root : str | Path
        matrix 物理根目录, 默认 ``.data/matrix``.
    code_style : {'wind', 'ricequant', 'secucode'} | None
        出口代码风格. None 时读 ``config/settings.yaml`` 的 ``data.code_style``,
        缺省 ``'ricequant'`` (与 rqalpha order_book_id + 策略主场景对齐).
    """

    def __init__(
        self,
        matrix_root: str | Path | Sequence[str | Path] = ".data/matrix",
        *,
        extra_roots: Sequence[str | Path] | None = None,
        code_style: CodeStyle | None = None,
        auto_update: bool = False,
        preload_bundle: MatrixPreloadBundle | None = None,
        strict_preload: bool = False,
    ) -> None:
        roots: list[Path] = []
        if isinstance(matrix_root, (str, Path)):
            roots.append(Path(matrix_root))
        else:
            roots.extend(Path(r) for r in matrix_root)
        if extra_roots:
            roots.extend(Path(r) for r in extra_roots)
        if not roots:
            roots.append(Path(".data/matrix"))
        dedup_roots: list[Path] = []
        seen_roots: set[Path] = set()
        for r in roots:
            if r not in seen_roots:
                dedup_roots.append(r)
                seen_roots.add(r)
        self.matrix_roots: tuple[Path, ...] = tuple(dedup_roots)
        self.matrix_root = self.matrix_roots[0]
        self.updater = MatrixUpdater(self.matrix_root)
        self.code_style: CodeStyle = resolve_code_style(code_style)
        self.auto_update = bool(auto_update)
        self._preload_bundle = preload_bundle
        self.strict_preload = bool(strict_preload)
        if self.strict_preload and preload_bundle is None:
            raise ValueError("strict_preload=True requires preload_bundle")
        self._preload_semantics: dict[str, MatrixPreloadFrameSemantics] = {}
        if preload_bundle is not None:
            self._preload_semantics = {name: preload_bundle.frame_semantics(name) for name in preload_bundle.names}
        # A strict RQAlpha worker asks for the same six wide axes on every bar.
        # Cache translated labels by Index identity so that ~5000 symbols are
        # not translated again for every daily slice.  Each entry retains the
        # source Index itself, preventing CPython id reuse from colliding with
        # a different axis; the bound limits retention of transient subsets.
        self._translated_columns_cache: OrderedDict[int, tuple[pd.Index, pd.Index]] = OrderedDict()

    @classmethod
    def for_lakebase(
        cls,
        *,
        include_public: bool = True,
        include_private: bool = True,
        public_release: str | None = None,
        user: str | None = None,
        code_style: CodeStyle | None = None,
    ) -> "MatrixAdapter":
        """构造云上 Lakebase 多根只读 MatrixAdapter (默认 public@release 优先 → private).

        严格锁定 public/current 指向的具体 releases/<ver>/matrix 防止运行中混读软链切换。
        """
        from quant_core.runtime.paths import lakebase_layout

        layout = lakebase_layout(user=user)
        roots: list[Path] = []
        if include_public:
            if public_release:
                pub_root = Path(layout["public"]["releases"]) / public_release / "matrix"
            else:
                cur = Path(layout["public"]["current"])
                resolved_cur = cur.resolve() if cur.exists() else cur
                pub_root = resolved_cur / "matrix"
            roots.append(pub_root)
        if include_private:
            roots.append(Path(layout["private"]["matrix"]))
        if not roots:
            raise ValueError("include_public 与 include_private 不能同时为 False")
        return cls(matrix_root=roots, code_style=code_style, auto_update=False)

    @property
    def is_preloaded(self) -> bool:
        """Whether physical frames come from a local read-only mmap bundle."""
        return self._preload_bundle is not None

    def close(self) -> None:
        """Release this adapter's local mmap attachments, if any."""
        self._translated_columns_cache.clear()
        if self._preload_bundle is not None:
            self._preload_bundle.close()

    def _translate_frame_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Translate a frame axis, memoising persistent column identities."""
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

    def _has_preloaded(self, name: str) -> bool:
        return self._preload_bundle is not None and name in self._preload_bundle.names

    def _read_frame(
        self,
        name: str,
        path: Path,
        *,
        upto: pd.Timestamp | None = None,
        columns: list[str] | None = None,
    ) -> pd.DataFrame:
        """Read one physical frame from mmap or the ordinary matrix store."""
        if self._has_preloaded(name):
            assert self._preload_bundle is not None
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
                available = [column for column in columns if column in frame.columns]
                if len(available) != len(frame.columns) or available != list(frame.columns):
                    frame = frame.loc[:, available]
            return frame
        if self.strict_preload:
            raise FileNotFoundError(f"matrix {name!r} is not present in strict preload bundle")
        return _load_matrix_frame(path, upto=upto, columns=columns)

    def _index_nlevels(self, name: str, path: Path) -> int:
        if self._has_preloaded(name):
            return self._preload_semantics[name].index_nlevels
        value = store.index_nlevels(path)
        if value is None:
            return _disk_frame_semantics(name, path).index_nlevels
        return int(value)

    def _event_state_snapshot(self, name: str, path: Path) -> bool:
        if self._has_preloaded(name):
            return self._preload_semantics[name].event_state_snapshot
        return _is_event_state_snapshot(path)

    def _watermark(self, name: str, path: Path) -> pd.Timestamp | None:
        if self._has_preloaded(name):
            raw = self._preload_semantics[name].watermark
            return pd.Timestamp(raw) if raw else None
        raw = _disk_frame_semantics(name, path).watermark
        return pd.Timestamp(raw) if raw else None

    def semantic_metadata(
        self,
        name: str,
        *,
        warn_stale: bool = False,
    ) -> MatrixPreloadFrameSemantics:
        """Return transport-safe query semantics for a physical matrix frame.

        Disk and preload paths return the same validated object.  Coordinators
        should capture this alongside (but separate from) source identity when
        building a :class:`MatrixPreloadBundle`.
        """

        path = self._ensure_matrix_ready(name, warn_stale=warn_stale)
        if self._has_preloaded(name):
            return self._preload_semantics[name]
        return _disk_frame_semantics(name, path)

    def _warn_non_pit(self, name: str, path: Path) -> None:
        if self._has_preloaded(name):
            semantics = self._preload_semantics[name]
            # Validation guarantees a non-empty warning when non_pit=True.
            warning = semantics.non_pit_warning if semantics.non_pit else None
        else:
            # Preserve the ordinary-disk path's lightweight behaviour: warning
            # detection only needs the matrix documentation, not parquet index
            # metadata or the storage watermark.
            warning = _non_pit_warning(path, name)
        if warning is not None:
            warnings.warn(
                warning,
                RuntimeWarning,
                stacklevel=4,
            )

    def _project_root(self) -> Path:
        root = self.matrix_root.resolve()
        if root.name == "matrix" and root.parent.name == ".data":
            return root.parent.parent
        return Path.cwd()

    def _matrix_path(self, name: str) -> Path:
        """matrix 名 → 按 matrix_roots 优先级定位首个存在目录或单文件的存储路径。"""
        for root in self.matrix_roots:
            cand = store.matrix_dir(root, name)
            if _matrix_storage_exists(cand):
                return cand
        return store.matrix_dir(self.matrix_root, name)

    def resolve_matrix_source(self, name: str) -> dict[str, Any] | None:
        """显式溯源：报告 matrix 在多根列表中的实际命中位置、存储形态与被遮盖根。"""
        hits: list[tuple[Path, Path, str]] = []
        for root in self.matrix_roots:
            cand = store.matrix_dir(root, name)
            if store.exists(cand):
                hits.append((root, cand, "dir"))
            elif _legacy_single_file(cand).exists():
                hits.append((root, _legacy_single_file(cand), "single_file"))
        if not hits:
            return None
        win_root, win_path, layout = hits[0]
        md = store.md_path(win_root, name)
        return {
            "name": name,
            "root": str(win_root),
            "path": str(win_path),
            "layout": layout,
            "md_path": str(md),
            "has_md": md.is_file(),
            "shadowed_roots": [str(r) for r, _, _ in hits[1:]],
        }

    def matrix_path(self, name: str, *, warn_stale: bool = False) -> Path:
        """Return the routed matrix directory after normal readiness checks."""
        return self._ensure_matrix_ready(name, warn_stale=warn_stale)

    def exists(self, name: str) -> bool:
        """Return whether a base/temp matrix exists on any configured root."""
        if self._has_preloaded(name):
            return True
        if self.strict_preload:
            return False
        return any(_matrix_storage_exists(store.matrix_dir(root, name)) for root in self.matrix_roots)

    def list_matching(self, pattern: str) -> list[str]:
        """List matrix names matching a stem glob pattern across all configured roots."""
        import fnmatch

        names = set(self._preload_bundle.names) if self._preload_bundle is not None else set()
        if not self.strict_preload:
            for root in self.matrix_roots:
                if not root.exists():
                    continue
                names.update(store.list_matrices(root))
                names.update(p.stem for p in root.glob(f"{pattern}.parquet"))
        return sorted(n for n in names if fnmatch.fnmatch(n, pattern))

    def load_frame(
        self,
        name: str,
        *,
        columns: list[str] | None = None,
        raw_paths: Iterable[str | Path] | None = None,
        warn_stale: bool = True,
        translate_output: bool = True,
    ) -> pd.DataFrame:
        """Load the routed parquet while preserving its physical index.

        Unlike ``get_matrix()``, this does not flatten ``MultiIndex(ann_date,
        biz_date)`` into a PIT view and does not resample state panels. It is
        intended for internal engines that need the full matrix history but
        still must pass through MatrixAdapter routing, temp readiness and stale
        checks.
        """
        path = self._ensure_matrix_ready(name, raw_paths=raw_paths, warn_stale=warn_stale)
        parquet_columns = None
        if columns is not None:
            requested = [translate(str(col), "wind") for col in columns]
            if self._has_preloaded(name):
                assert self._preload_bundle is not None
                available = set(self._preload_bundle.frame(name).columns)
                parquet_columns = [col for col in requested if col in available]
            else:
                schema = store.last_file_schema(path)
                if schema is not None:
                    available = set(schema.names)
                    parquet_columns = [col for col in requested if col in available]
                else:
                    parquet_columns = requested
        try:
            df = self._read_frame(name, path, columns=parquet_columns)
        except (KeyError, ValueError):
            if not parquet_columns:
                raise
            df = self._read_frame(name, path)
        if translate_output:
            df = self._translate_frame_columns(df)
        return df

    def iter_frame_batches(
        self,
        name: str,
        *,
        start: str | pd.Timestamp,
        end: str | pd.Timestamp,
        columns: list[str] | None = None,
        batch_size: int = 100_000,
        warn_stale: bool = False,
        translate_output: bool = False,
    ) -> Iterator[pd.DataFrame]:
        """有界内存扫描 matrix 日期区间，同时保留物理 PIT index。"""
        path = self._ensure_matrix_ready(name, warn_stale=warn_stale)
        if self._has_preloaded(name):
            assert self._preload_bundle is not None
            frame = self._preload_bundle.frame(name)
            if isinstance(frame.index, pd.MultiIndex):
                axis = pd.DatetimeIndex(pd.to_datetime(frame.index.get_level_values(0)))
            elif isinstance(frame.index, pd.DatetimeIndex):
                axis = frame.index
            else:
                raise ValueError(f"{name!r} 无日期 index，不能做 iter_frame_batches")
            mask = (axis >= pd.Timestamp(start)) & (axis <= pd.Timestamp(end))
            selected = frame.loc[mask]
            if columns is not None:
                selected = selected.loc[
                    :,
                    [column for column in columns if column in selected.columns],
                ]
            for offset in range(0, len(selected), int(batch_size)):
                out = selected.iloc[offset : offset + int(batch_size)]
                yield (self._translate_frame_columns(out) if translate_output else out)
            return
        if self.strict_preload:
            raise FileNotFoundError(f"matrix {name!r} is not present in strict preload bundle")
        for frame in store.iter_frame_batches_between(
            path,
            start,
            end,
            columns=columns,
            batch_size=batch_size,
        ):
            yield (self._translate_frame_columns(frame) if translate_output else frame)

    def list_columns(
        self,
        name: str,
        *,
        warn_stale: bool = False,
        include_index: bool = False,
    ) -> dict[str, Any]:
        """List matrix data columns through the sanctioned adapter gate.

        This reads only parquet schema/metadata. Callers should still use
        ``get_matrix`` / ``load_panel`` / ``state_at`` for actual values.
        """
        if self._has_preloaded(name):
            assert self._preload_bundle is not None
            frame = self._preload_bundle.frame(name)
            index_columns = [
                str(level_name) if level_name is not None else f"__index_level_{position}__"
                for position, level_name in enumerate(frame.index.names)
            ]
            value_columns = [str(column) for column in frame.columns]
            all_columns = value_columns + index_columns
            index_column_set = set(index_columns)
            data_columns = [
                column
                for column in all_columns
                if (include_index or column not in index_column_set) and not column.startswith("__")
            ]
            return {
                "matrix_name": name,
                "parquet_path": str(self._matrix_path(name)),
                "columns": data_columns,
                "data_columns": data_columns,
                "index_columns": sorted(index_columns),
                "all_columns": all_columns,
            }

        import pyarrow.parquet as pq

        path = self._ensure_matrix_ready(name, warn_stale=warn_stale)
        schema = store.last_file_schema(path)
        if schema is None:  # 迁移窗口 legacy 单文件
            schema = pq.read_schema(str(_legacy_single_file(path)))
        all_columns = [str(col) for col in schema.names]
        index_columns: set[str] = set(store._index_columns_from_schema(schema))

        data_columns = [
            col for col in all_columns if (include_index or col not in index_columns) and not col.startswith("__")
        ]
        return {
            "matrix_name": name,
            "parquet_path": str(path),
            "columns": data_columns,
            "data_columns": data_columns,
            "index_columns": sorted(index_columns),
            "all_columns": all_columns,
        }

    def inspect(self, name: str, *, warn_stale: bool = False) -> dict[str, Any]:
        """Return lightweight matrix metadata through the sanctioned adapter gate."""
        if self._has_preloaded(name):
            assert self._preload_bundle is not None
            frame = self._preload_bundle.frame(name)
            metadata = self._preload_bundle.frame_source_identity(name)
            semantics = self._preload_semantics[name]
            n_files = int(metadata.get("n_data_files", metadata.get("n_day_files", 0)) or 0)
            return {
                "matrix_name": name,
                "parquet_path": str(metadata.get("parquet_path") or self._matrix_path(name)),
                "md_path": None,
                "rows": int(frame.shape[0]),
                "cols": int(frame.shape[1]),
                "size_bytes": int(metadata.get("size_bytes", 0) or 0),
                "mtime": float(metadata.get("mtime", 0.0) or 0.0),
                "n_data_files": n_files,
                "n_day_files": n_files,
                **semantics.to_dict(),
            }

        import pyarrow.parquet as pq

        path = self._ensure_matrix_ready(name, warn_stale=warn_stale)
        md_path = path.with_suffix(".md")
        data_files = store.list_data_files(path)
        if data_files:
            rows = 0
            size = 0
            mtime = 0.0
            for f in data_files:
                rows += int(pq.read_metadata(str(f)).num_rows)
                st = f.stat()
                size += int(st.st_size)
                mtime = max(mtime, st.st_mtime)
            cols = int(len(store.last_file_columns(path)))
            semantics = _disk_frame_semantics(name, path)
            return {
                "matrix_name": name,
                "parquet_path": str(path),
                "md_path": str(md_path) if md_path.exists() else None,
                "rows": rows,
                "cols": cols,
                "size_bytes": size,
                "mtime": mtime,
                "n_data_files": len(data_files),
                "n_day_files": len(data_files),  # 兼容旧键 (2026-07-08 年块化后 = 数据文件总数)
                **semantics.to_dict(),
            }
        legacy = _legacy_single_file(path)  # 迁移窗口 fallback
        meta = pq.read_metadata(str(legacy))
        semantics = _disk_frame_semantics(name, path)
        return {
            "matrix_name": name,
            "parquet_path": str(legacy),
            "md_path": str(md_path) if md_path.exists() else None,
            "rows": int(meta.num_rows),
            "cols": int(meta.num_columns),
            "size_bytes": int(legacy.stat().st_size),
            "mtime": legacy.stat().st_mtime,
            "n_data_files": 1,
            "n_day_files": 1,
            **semantics.to_dict(),
        }

    def _raw_paths_from_md(self, matrix_path: Path) -> list[Path]:
        md_path = matrix_path.with_suffix(".md")
        if not md_path.exists():
            return []
        try:
            text = md_path.read_text(encoding="utf-8")
        except OSError:
            return []
        root = self._project_root()
        paths: list[Path] = []
        for line in text.splitlines():
            if not line.strip().startswith("- 来源 raw:"):
                continue
            payload = line.split(":", 1)[1].strip()
            wiki = re.search(r"\[\[raw/([^|\]]+)", payload)
            if wiki:
                raw_rel = wiki.group(1).removesuffix("/README").strip("/")
                paths.append(root / ".data/raw" / raw_rel)
                continue
            plain = re.search(r"(\.data/raw/[^\s,;，；]+)", payload)
            if plain:
                paths.append(root / plain.group(1).strip().strip("/"))
        return list(dict.fromkeys(paths))

    def _try_auto_update(self, name: str) -> bool:
        try:
            from quant_core.matrix.executor import MatrixBuildExecutor

            warnings.warn(
                "MatrixAdapter(auto_update=True) is deprecated; use explicit "
                "`python -m quant_core.matrix build --from-registry <name>`.",
                DeprecationWarning,
                stacklevel=3,
            )
            result = MatrixBuildExecutor(
                matrix_root=self.matrix_root,
                project_root=self._project_root(),
            ).build(name, force=True)
            return bool(result.paths)
        except Exception as exc:  # noqa: BLE001
            warnings.warn(
                f"[matrix_query] {name} 自动更新失败: {type(exc).__name__}: {exc}",
                stacklevel=3,
            )
            return False

    def _ensure_matrix_ready(
        self,
        name: str,
        *,
        raw_paths: Iterable[str | Path] | None = None,
        warn_stale: bool = True,
    ) -> Path:
        path = self._matrix_path(name)

        if self._has_preloaded(name):
            return path
        if self.strict_preload:
            raise FileNotFoundError(f"matrix {name!r} is not present in strict preload bundle")

        if not _matrix_storage_exists(path) and self.auto_update:
            self._try_auto_update(name)
        if not _matrix_storage_exists(path):
            raise FileNotFoundError(
                f"matrix {path} 不存在; 请显式运行 "
                f"`python -m quant_core.matrix build --from-registry {name}` "
                "或 data-pipeline-update"
            )

        lineage_paths = list(raw_paths or ()) or self._raw_paths_from_md(path)
        if lineage_paths and warn_stale:
            report = check(name, self.matrix_root, lineage_paths)
            if not report.is_consistent:
                updated = self.auto_update and self._try_auto_update(name)
                if updated:
                    report = check(name, self.matrix_root, lineage_paths)
                if not report.is_consistent:
                    warnings.warn(
                        f"[matrix_query] {name} 时间一致性警告: {report.issues}; "
                        f"请显式运行 `python -m quant_core.matrix build --from-registry {name} --force` "
                        "或 data-pipeline-update 修复",
                        stacklevel=3,
                    )
        return path

    def get_matrix(
        self,
        name: str,
        *,
        T: str | pd.Timestamp | None = None,
        start: str | None = None,
        end: str | None = None,
        universe: list[str] | None = None,
        columns: list[str] | None = None,
        raw_paths: Iterable[str | Path] | None = None,
        warn_stale: bool = True,
        # ★ PIT 历史保留 (PIT MultiIndex 多截面消费: 一次 IO, 消费端自行切片)
        keep_ann: bool = False,
        # ★ PIT 重采样 (季度/年度 → 日频) — deprecated, 双 index 架构下用 T 参数替代
        pit_anchor_matrix: str | None = None,
        target_calendar: list[str] | pd.DatetimeIndex | None = None,
        # ★ industry membership 转换 (sparse OTV → dense OOTV one-hot dummy)
        as_industry_dummy: bool = False,
    ) -> pd.DataFrame:
        """加载 matrix; PIT 重采样 / industry dummy 转换可选.

        Args:
            name: matrix 名 (无 .parquet 后缀)
            start/end: ★ **消费端切片**时间窗 (按 index 字符串比较, e.g. '2018-01-01').
                **使用限制 (硬约束)**:
                - 仅用于日频/小时频/分钟频/tick 级数据的消费切片 (短期回测需要少加载数据加速)
                - 季度/年度 matrix (财报类) 不要用 start/end — 全量加载, 用 PIT 重采样按需切到日频
                - matrix 自身已经是全量存储 (build 时不切, 见 raw_to_matrix.convert), 此参数只是
                  让消费方按需读子区间, 不影响 matrix 文件本身
                - **禁止**用 start/end 模拟"build 一个短区间 matrix" — matrix 必须全量, 短区间走切片读
            universe/columns: 列筛选
            raw_paths: 时间一致性检查 (可选)
            warn_stale: 是否在 raw 不一致时 warn
            keep_ann: True 时 PIT matrix 保留
                ``MultiIndex(ann_date, biz_date[, row_identity...])`` 完整 PIT
                历史返回 (sort_index 后), 不展开为单截面 biz_date 宽表。
                **适用场景**: "任意截面 S 回看 K 个历史报告期" 类多截面消费
                (e.g. 每个月末判断"最近 3 个已披露财年 CFO 为正") — 一次 IO 加载,
                消费端对每个截面 S 自行做 ``ann_date <= S`` 过滤 + 按 biz_date 取
                最新可见版本, 避免逐截面调 ``get_matrix(T=S)`` 重复全表 IO。
                与 factor 域 ``Dependency(preserve_pit_history=True)`` 语义对齐。
                **约束**:
                - 仅包含 ann_date/biz_date 的 PIT MultiIndex matrix 可用；
                  可以有 document_id 等额外行身份层；单 index matrix 抛 ValueError
                - 与 start/end 互斥 (切 ann_date 轴会丢早年公告的历史报告期, PIT 陷阱;
                  可见性上界用 T, biz_date 业务期窗口在消费端切片时处理)
                - 与 pit_anchor_matrix / as_industry_dummy 互斥
                - T 仍生效: 只保留 ``ann_date <= T`` 的行 (e.g. T=回测终点)
                - event_state_snapshot matrix 的 NaN 是显式状态, 消费端不得列级 ffill
            pit_anchor_matrix: 配套 PIT matrix 名 (e.g. infopubldate_days_q).
                非空时把本 matrix (enddate 索引) 按 anchor 重采样到 target_calendar 日频.
                走 quant_core.matrix.pit_resampler.asof_resample_to_daily.
            target_calendar: PIT 重采样 / industry dummy 转换的目标交易日历;
                pit_anchor_matrix 或 as_industry_dummy 非空时必填.
            as_industry_dummy: True 时把 industry membership OTV (index=调整日,
                columns=stock, value=industry_code) 转 OOTV one-hot dummy
                (index=日历日, columns=MultiIndex(industry, stock), value=1.0).
                普通稀疏 OTV 走列级 as-of; metadata 标记为 event_state_snapshot
                的 matrix 走完整事件行 row-level merge-asof, 不覆盖显式 NaN.
                适用: gild zx1/sw1 行业状态快照, gild HS300/ZZ500 成分股 OTV 等
                "调整事件 + 状态在调整间稳定" 的 membership 类数据.

        PIT 行为: backward merge_asof — 每个 target_date t 只取 ann_date <= t 的可见数据,
        不引入 t+1 之后信息.
        keep_ann 消费端切片配方 (与默认 PIT 视图等价, 单测保证):
            ``visible = full[full.index.get_level_values("ann_date") <= S]`` 之后
            按 biz_date 分组、每列取最后非空观测 → 即 ``get_matrix(T=S)`` 的截面;
            再沿报告期轴取尾部 K 期 → "截面 S 已披露的最近 K 个报告期"。
        Industry dummy 行为: backward as-of — t 时刻 industry 取 ≤ t 的最近一次有效状态,
        不引入 t+1 调整; event_state_snapshot 的显式 NaN 不会被列级填充覆盖.
        """
        if keep_ann:
            if pit_anchor_matrix is not None or as_industry_dummy:
                raise ValueError(
                    f"get_matrix({name!r}) keep_ann=True 与 pit_anchor_matrix / "
                    "as_industry_dummy 互斥 — keep_ann 返回未展开的 PIT 历史, "
                    "重采样/转换应在消费端切片后自行处理"
                )
            if start is not None or end is not None:
                raise ValueError(
                    f"get_matrix({name!r}) keep_ann=True 不支持 start/end: "
                    "按 ann_date 轴截断会丢失早年公告的历史报告期 (PIT 陷阱)。"
                    "可见性上界用 T=回测终点; biz_date 业务期窗口请在消费端切片时处理"
                )
        path = self._ensure_matrix_ready(name, raw_paths=raw_paths, warn_stale=warn_stale)
        # T 截断预过滤: 仅 PIT MultiIndex (文件名轴 == ann_date == T 截断轴) 时下推,
        # 少读 (T, 水位] 的日文件; 单 index matrix 的 T 在 get_matrix 语义中
        # 不参与过滤, 不预过滤。精确 ann_date<=T 过滤在下方仍保留。
        upto = None
        if T is not None and self._index_nlevels(name, path) >= 2:
            upto = pd.Timestamp(T)
        # ★ 列裁剪下推 (2026-09-18): 调用方指定了列时, 把列集下推到 parquet 读取层,
        # 不再"整块读进来再 reindex"。宽矩阵上是数量级差别 —— 全指数收盘矩阵
        # (21118 × 12716) 取单列实测 85.7s → 24.4s。
        # 安全网: 下推结果缺列 (物理列名与对外列名不一致 / 该列本就不存在 / 存储层
        # 不支持裁剪) 一律退回整块读, 交给下方原有的 reindex 兜底 —— 缺失列仍是全 NaN
        # 列, 行为与改前逐格一致。
        # 互斥: as_industry_dummy / pit_anchor_matrix 会重构列轴, 不下推。
        pushdown_columns: list[str] | None = None
        _requested = columns or universe
        if _requested and pit_anchor_matrix is None and not as_industry_dummy:
            _cat = parse_asset_cat(name)
            pushdown_columns = [normalize_symbol(c, _cat) for c in _requested]
            # 先用末日文件的 schema (只读元数据, 不读数据) 判一次交集: 一列都不沾就别试,
            # 直接整块读 —— 省掉"下推白读一次再整块重读"的双倍代价。
            # 末日文件的列集是启发式 (只在早年出现过的退市票可能不在其中), 判错的代价
            # 只是没加速: 走的仍是整块读这条现行路径, 结果不受影响。
            # 物理列名与对外列名不是一套 (出口翻译) 时交集也为空, 同样直接整块读。
            try:
                _physical = set(store.last_file_columns(path))
            except Exception:
                _physical = None
            if _physical is not None and not _physical.intersection(pushdown_columns):
                pushdown_columns = None
        try:
            df = self._read_frame(name, path, upto=upto, columns=pushdown_columns)
            # 只要命中了任意一列就走下推结果: 下方的 reindex 会把没命中的列补成全 NaN 列,
            # 与整块读再 reindex 逐格等价 (回测常把整份 score 的股票列表传进来, 其中总有
            # 若干退市票不在行情矩阵里 —— 这是常态, 不该因此退回整块读)。
            # 一列都没命中才退回: 说明物理列名与对外列名不是一套 (出口翻译), 下推无从匹配。
            if pushdown_columns and len(df.columns) == 0:
                df = self._read_frame(name, path, upto=upto)
        except Exception:
            if pushdown_columns is None:
                raise
            df = self._read_frame(name, path, upto=upto)
        event_state_snapshot = self._event_state_snapshot(name, path)
        self._warn_non_pit(name, path)

        # ★ PIT 架构: MultiIndex(ann_date, biz_date[, row_identity...]) → PIT 视图.
        # ann_date 是事件/公告/可见日, 是 PIT 截断轴；biz_date 是数据
        # 归属日/报告期/预测年度, 是消费侧的业务时间轴；额外层保留事件/实体身份。
        if _is_pit_multiindex(df.index):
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
                # 保留 (ann_date, biz_date[, row_identity...]) 完整 PIT 历史 —
                # 多截面消费的一次 IO 入口; 排序后消费端可对任意截面 S 做
                # ann_date<=S 二分切片。
                df = df.sort_index()
            elif df.index.nlevels > 2:
                raise ValueError(
                    f"get_matrix({name!r}) 是带额外行身份层的长表 PIT matrix "
                    f"{df.index.names!r}；默认 PIT 宽表投影会丢失实体身份。"
                    "请显式传 keep_ann=True，并在消费端按 ann_date 截面处理"
                )
            elif version_free_daily:
                # 行情/逐日状态常见 ann_date == biz_date 且业务日唯一。
                # 此时 PIT 投影只是替换 index 标签；跳过 reset_index +
                # groupby.last，保留只读 mmap 的数值 owner，不复制宽表。
                biz_dates = pd.DatetimeIndex(
                    pd.to_datetime(df.index.get_level_values("biz_date")),
                    name="biz_date",
                )
                projected = df.copy(deep=False)
                projected.index = biz_dates
                df = projected
            elif not df.empty:
                df = df.reset_index(level="ann_date", drop=True)
                # 每个 biz_date 可能有多行 (同一业务期有多次可见版本)。
                # groupby(biz).last() 按列取最新非空观测 (skipna=True): 每列独立
                # 取同一 biz_date 内最后可见的公告版本, 不会把其他股票在该公告日
                # "无记录" 的 NaN 误当成当前版本 —— 与逐列 dropna().iloc[-1] 数值
                # 完全等价 (347k 非空格子 0 差异实测), 但走 pandas C 实现而非纯
                # Python 逐列循环 (原 _last_non_null_by_column 在宽表上是
                # O(groups×cols): 8000 列财务 matrix 实测 27s → last() 0.4s, 65x)。
                # event_state_snapshot 的显式 NaN 是单快照行, 无跨行填充, 同由
                # last() 承载 (行为不变)。
                df = df.groupby(level=0).last()
            # df 现在: keep_ann=False → index=biz_date; keep_ann=True → PIT MultiIndex 原样
        elif keep_ann:
            raise ValueError(
                f"get_matrix({name!r}) keep_ann=True 要求 matrix index 为 "
                "MultiIndex(ann_date, biz_date[, row_identity...])，"
                f"实际 {type(df.index).__name__} / {getattr(df.index, 'names', None)!r}。"
                "单 index matrix 请走默认 get_matrix / load_panel"
            )

        # OV 快照: index=[0] → 快照日 = 目录式取最新日文件名 (修复旧 mtime
        # 冒充快照日的脆弱点); 迁移窗口 legacy 单文件仍用 mtime。
        if len(df) == 1 and not isinstance(df.index, (pd.DatetimeIndex, pd.MultiIndex)):
            snap = self._watermark(name, path)
            if snap is None:
                if self._has_preloaded(name):
                    raise MatrixPreloadIntegrityError(
                        f"preloaded snapshot matrix {name!r} is missing watermark identity"
                    )
                snap = pd.Timestamp.fromtimestamp(_legacy_single_file(path).stat().st_mtime).normalize()
            df.index = pd.DatetimeIndex([snap], name="date")

        # ★ PIT 重采样分支 (deprecated — 双 index 下用 T 参数; 保留兼容旧单 index matrix)
        if pit_anchor_matrix is not None:
            if target_calendar is None:
                raise ValueError(f"get_matrix({name!r}) 启用 pit_anchor_matrix 需要传 target_calendar")
            anchor_path = self._matrix_path(pit_anchor_matrix)
            if not self._has_preloaded(pit_anchor_matrix) and (
                self.strict_preload or not _matrix_storage_exists(anchor_path)
            ):
                raise FileNotFoundError(f"PIT anchor matrix {anchor_path} 不存在; 无法重采样")
            from quant_core.matrix.pit_resampler import asof_resample_to_daily

            anchor_df = self._read_frame(pit_anchor_matrix, anchor_path)
            df = asof_resample_to_daily(df, anchor_df, target_calendar)

        # ★ industry dummy 转换分支 (在 start/end 切之前做, 与 PIT 分支互斥)
        if as_industry_dummy:
            if pit_anchor_matrix is not None:
                raise ValueError(f"get_matrix({name!r}) as_industry_dummy 与 pit_anchor_matrix 互斥")
            if target_calendar is None:
                raise ValueError(f"get_matrix({name!r}) 启用 as_industry_dummy 需要传 target_calendar")
            df = _otv_to_industry_dummy(
                df,
                target_calendar,
                event_state_snapshot=event_state_snapshot,
            )

        df = _slice_monotonic_dates(df, start=start, end=end)
        cols = columns or universe
        if cols:
            asset_cat = parse_asset_cat(name)
            cols = [normalize_symbol(c, asset_cat) for c in cols]
            df = df.reindex(columns=cols)
        # ★ 出口翻译: matrix 物理列 Wind → 配置的 code_style
        return self._translate_frame_columns(df)

    # ────────────────────────────────────────────────────────────────
    # ★ 公共消费 API (load_panel / load_state_panel / state_at / load_raw_view)
    #   与 get_matrix 并列为 public API, 提供安全的 matrix 消费路径.
    # ────────────────────────────────────────────────────────────────

    def load_panel(
        self,
        name: str,
        *,
        start: str | None = None,
        end: str | None = None,
        calendar: list[str] | pd.DatetimeIndex | None = None,
        universe: list[str] | None = None,
    ) -> pd.DataFrame:
        """加载 dense 日频 matrix (行情类, ann==biz).

        返回 date × symbol DataFrame, index=DatetimeIndex.
        双 index matrix 直接保留 biz_date (行情数据 ann==biz 无 PIT 问题).
        """
        path = self._ensure_matrix_ready(name)
        df = self._read_frame(name, path)
        if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
            df = df.droplevel("ann_date")
            df = df[~df.index.duplicated(keep="last")]
        if not isinstance(df.index, pd.DatetimeIndex):
            df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")
        df = df.sort_index()
        if start is not None:
            df = df.loc[df.index >= pd.Timestamp(start)]
        if end is not None:
            df = df.loc[df.index <= pd.Timestamp(end)]
        if calendar is not None:
            cal = pd.DatetimeIndex(pd.to_datetime(calendar), name="date")
            df = df.reindex(cal)
        if universe:
            asset_cat = parse_asset_cat(name)
            cols = [normalize_symbol(c, asset_cat) for c in universe]
            df = df.reindex(columns=cols)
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
        """稀疏 PIT matrix → dense 日频 panel (财务/事件/一致预期).

        对双 index (ann_date, biz_date) 数据做 PIT 安全展开:
        每个日历日 T 只看 ann_date <= T 的数据, 取每个 symbol 的最新可见值.

        算法:
        - 普通 PIT/稀疏观测: sort → 按列保留最新非空观测 → as-of 到日历。
        - event_state_snapshot: sort → 取完整事件快照行 → row-level merge_asof
          到日历，显式 NaN 状态不被列级填充覆盖。

        返回 date × symbol DataFrame, index=DatetimeIndex.
        """
        path = self._ensure_matrix_ready(name)
        df = self._read_frame(name, path)
        cal = pd.DatetimeIndex(pd.to_datetime(calendar), name="date")
        event_state_snapshot = self._event_state_snapshot(name, path)

        if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
            if event_state_snapshot:
                state_at_visible = _event_state_snapshot_frame(df)
                panel = event_state_asof_to_calendar(state_at_visible, cal)
            else:
                df = df.sort_index()
                flat = df.droplevel("biz_date")
                panel = _otv_sparse_ffill_to_calendar(flat, cal)
        else:
            if event_state_snapshot:
                panel = event_state_asof_to_calendar(_event_state_snapshot_frame(df), cal)
            else:
                panel = _otv_sparse_ffill_to_calendar(df, cal)

        if start is not None:
            panel = panel.loc[panel.index >= pd.Timestamp(start)]
        if end is not None:
            panel = panel.loc[panel.index <= pd.Timestamp(end)]
        if universe:
            asset_cat = parse_asset_cat(name)
            cols = [normalize_symbol(c, asset_cat) for c in universe]
            panel = panel.reindex(columns=cols)
        return self._translate_frame_columns(panel)

    def state_at(
        self,
        name: str,
        T: str | pd.Timestamp,
        *,
        universe: list[str] | None = None,
    ) -> pd.Series:
        """单截面 PIT 查询: 截至 T 每个 symbol 的最新可见值.

        返回 symbol → value 的 Series.
        """
        path = self._ensure_matrix_ready(name)
        # as-of ≤ T 语义与文件名轴一致 (双 index=ann_date, 单 index=观测日),
        # 两种形态都可安全做文件名预过滤
        df = self._read_frame(name, path, upto=pd.Timestamp(T))
        T_ts = pd.Timestamp(T)
        event_state_snapshot = self._event_state_snapshot(name, path)

        if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
            ann_dates = df.index.get_level_values("ann_date")
            df = df[ann_dates <= T_ts]
            if df.empty:
                return pd.Series(dtype=float, name=str(T)[:10])
            if event_state_snapshot:
                result = event_state_at(_event_state_snapshot_frame(df), T_ts)
            else:
                df = df.sort_index()
                df = df.droplevel("biz_date")
                result = _otv_sparse_ffill_to_calendar(df, [T_ts]).iloc[-1]
        else:
            if not isinstance(df.index, pd.DatetimeIndex):
                df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")
            if event_state_snapshot:
                result = event_state_at(df, T_ts)
                if result.empty:
                    return result
            else:
                result_panel = _otv_sparse_ffill_to_calendar(df, [T_ts])
                if result_panel.empty:
                    return pd.Series(dtype=float, name=str(T)[:10])
                result = result_panel.iloc[-1]

        result.name = str(T)[:10]
        if universe:
            asset_cat = parse_asset_cat(name)
            cols = [normalize_symbol(c, asset_cat) for c in universe]
            result = result.reindex(cols)
        # state_at 出口: Series.index 是 symbol, 翻译 index
        return translate_index(result, self.code_style)

    def load_raw_view(
        self,
        raw_source: str,
        dataset: str,
        form: FormType,
        fields_spec: dict[str, Any],
        *,
        raw_root: str | Path = ".data/raw",
        start: str | None = None,
        end: str | None = None,
    ) -> pd.DataFrame:
        """Raw OOTV/OTV 非持久化 view — 与 matrix 同结构, 不落盘.

        用于 raw 表过宽无法持久化为 matrix 的场景 (如一致预期全字段).
        内部: load raw parquets → form_handler.fit() → DataFrame (不 write).
        """
        from quant_core.matrix.form_handlers import HANDLERS

        raw_dir = Path(raw_root) / raw_source / dataset
        if not raw_dir.exists():
            raise FileNotFoundError(f"raw 目录 {raw_dir} 不存在")
        pq_files = sorted(raw_dir.glob("*.parquet"))
        if not pq_files:
            raise FileNotFoundError(f"raw 目录 {raw_dir} 下无 .parquet 文件")
        frames = [pd.read_parquet(f) for f in pq_files]
        raw_df = pd.concat(frames, ignore_index=True)

        handler_cls = HANDLERS.get(form)
        if handler_cls is None:
            raise ValueError(f"未知 form: {form}, 应为 {list(HANDLERS)}")
        handler = handler_cls()
        result = handler.fit(raw_df, fields_spec)

        if isinstance(result, pd.DataFrame):
            if start is not None:
                result = result.loc[result.index >= start]
            if end is not None:
                result = result.loc[result.index <= end]
            result = self._translate_frame_columns(result)
        return result

    def raw_to_matrix(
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
        paths = convert(
            raw_df=raw_df,
            matrix_name=matrix_name,
            form=form,
            fields_spec=fields_spec,
            md_meta=md_meta,
            matrix_root=self.matrix_root,
            user=user,
            version=version,
        )
        from quant_core.matrix.sync import post_matrix_operation

        post_matrix_operation(self.matrix_root)
        return paths

    def update_matrix(self, name: str, *, rebuild_callback=None):
        return self.updater.update(name, mode="rebuild", rebuild_callback=rebuild_callback)

    def list(self, *, source_prefix: str | None = None) -> list[str]:
        names = set(self._preload_bundle.names) if self._preload_bundle is not None else set()
        if not self.strict_preload:
            names.update(store.list_matrices(self.matrix_root))
            names.update(p.stem for p in self.matrix_root.glob("*.parquet"))  # 迁移窗口 legacy
        names = sorted(names)
        if source_prefix:
            names = [n for n in names if n.startswith(f"{source_prefix}_")]
        return names

    # ────────────────────────────────────────────────────────────────
    # ★ Factor score 加载 (PIT 安全)
    #   因子 score 存于 .data/factor/result/<factor_code>/score.parquet,
    #   列=股票代码 (ricequant 格式), 行=日期 (DatetimeIndex)。
    #   ann_date = biz_date = score_date (因子分数无公告延迟)。
    # ────────────────────────────────────────────────────────────────

    def get_factor_score(
        self,
        factor_key: str,
        *,
        T: str | pd.Timestamp | None = None,
        dates: pd.DatetimeIndex | list[str] | None = None,
        universe: list[str] | None = None,
        keep_ann: bool = False,
    ) -> pd.DataFrame:
        """Load factor score from ``.data/factor/result/`` with PIT-safe slicing.

        Factor scores have ``ann_date = biz_date = score_date`` (no look-ahead
        delay). At time *T*, only scores with ``date <= T`` are visible.

        Parameters
        ----------
        factor_key : str
            ``"<factor_code>"`` e.g. ``"gpm_ttm"``. A legacy
            ``"<category>/<factor_code>"`` form still resolves (the category
            segment is dropped) — result paths are flat since 2026-09-18.
        T : str or pd.Timestamp, optional
            PIT cutoff — only rows with ``date <= T`` are returned.
        dates : pd.DatetimeIndex or list[str], optional
            Specific dates to extract (e.g. month-ends). More efficient than
            loading all data when only a cross-section is needed.
        universe : list[str], optional
            Stock codes for column filtering (reindex). Factor score columns
            are in ricequant format (``.XSHE/.XSHG``); no code-style
            translation is applied (unlike ``get_matrix``).
        keep_ann : bool, default False
            If *True*, return ``MultiIndex(ann_date, biz_date)`` where both
            levels equal the score date. If *False*, return ``DatetimeIndex``.
        """
        from quant_core.runtime.paths import factor_result_root

        name = factor_key.strip().strip("/").rsplit("/", 1)[-1]
        if not name:
            raise ValueError(f"factor_key 不能为空, 收到: {factor_key!r}")
        score_path = factor_result_root() / name.lower() / "score.parquet"
        if not score_path.exists():
            raise FileNotFoundError(f"因子 score 不存在: {score_path}")

        df = pd.read_parquet(score_path)
        if isinstance(df.index, pd.MultiIndex):
            df = df.droplevel(0)
        df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")
        df = df.sort_index()

        if T is not None:
            df = df.loc[df.index <= pd.Timestamp(T)]
        if dates is not None:
            target = pd.DatetimeIndex(pd.to_datetime(dates))
            df = df.loc[df.index.intersection(target)]
        if universe is not None:
            df = df.reindex(columns=list(universe))
        if keep_ann:
            idx = df.index
            df.index = pd.MultiIndex.from_arrays([idx, idx], names=["ann_date", "biz_date"])
        return df
