"""MatrixAdapter — 按需查询接口 (主入口)。

任何模块取数都走这里。内部:
1. 找 .data/matrix/<name>.parquet
2. 调 time_consistency.check (传入 raw_paths 时)
3. 不一致 → 抛警告并提示显式 build/update
4. 返回 matrix DataFrame (按 start/end/universe/columns 切片)

★ 出口代码风格 (code_style)
- matrix 物理列名永远 Wind (``.SH/.SZ/.BJ``), 由 raw_to_matrix + symbol_normalize 归一化
- adapter 在数据出口按 ``code_style`` 翻译列名 / Series.index, 让下游消费者拿到的代码格式一致
- 默认从 ``config/settings.yaml`` 的 ``data.code_style`` 读, 缺省 ``'ricequant'`` (对齐 rqalpha)
- 同一 adapter 实例的所有出口都是一种格式; 跨格式 join 应构造多个 adapter 实例
"""

from __future__ import annotations

import re
import warnings
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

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
from quant_core.matrix import store
from quant_core.matrix.matrix_updater import MatrixUpdater
from quant_core.matrix.raw_to_matrix import FormType, convert
from quant_core.matrix.symbol_normalize import normalize_symbol, parse_asset_cat
from quant_core.matrix.time_consistency import check


def _legacy_single_file(path: Path) -> Path:
    """迁移窗口 fallback: 旧单文件 <name>.parquet (A-PR3 全量迁移后删除)。"""
    return path.parent / f"{path.name}.parquet"


def _matrix_storage_exists(path: Path) -> bool:
    """目录式 (新) 或旧单文件 (迁移窗口) 任一存在。"""
    return store.exists(path) or _legacy_single_file(path).exists()


def _load_matrix_frame(
    path: Path,
    *,
    upto: pd.Timestamp | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """统一读入口: 目录式优先, 旧单文件 fallback (带 DeprecationWarning)。

    upto: PIT 截断预过滤 (文件名轴)。仅当目录式且双 index (文件名轴 ==
    ann_date == T 截断轴) 时用于减少读文件数; 精确 ann_date<=T 过滤仍由
    调用方保留。单 index matrix 的 upto 语义由调用方决定是否传入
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


def _otv_sparse_ffill_to_calendar(
    df: pd.DataFrame, target_calendar: list[str] | pd.DatetimeIndex
) -> pd.DataFrame:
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


def _is_event_state_snapshot(path: Path) -> bool:
    """Return True when matrix metadata declares complete event-state rows."""
    md_path = path.with_suffix(".md")
    if not md_path.exists():
        return False
    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError:
        return False
    for line in text.splitlines():
        if line.strip().startswith("- 频率:"):
            return "event_state_snapshot" in line
    return False


_NON_PIT_KEYWORDS = ("追溯修正快照", "非严格 PIT", "不得作为正式财务因子")


def _check_non_pit_warning(path: Path, name: str) -> None:
    """Emit a RuntimeWarning when matrix metadata signals non-PIT data."""
    md_path = path.with_suffix(".md")
    if not md_path.exists():
        return
    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError:
        return
    for kw in _NON_PIT_KEYWORDS:
        if kw in text:
            warnings.warn(
                f"matrix '{name}' 元数据含非 PIT 标记 ('{kw}')。"
                f"该 matrix 不适合作为正式 PIT 因子输入，请改用 RiceQuant/Gild PIT 源。",
                RuntimeWarning,
                stacklevel=4,
            )
            return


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
        matrix_root: str | Path = ".data/matrix",
        *,
        code_style: CodeStyle | None = None,
        auto_update: bool = False,
    ) -> None:
        self.matrix_root = Path(matrix_root)
        self.updater = MatrixUpdater(self.matrix_root)
        self.code_style: CodeStyle = resolve_code_style(code_style)
        self.auto_update = bool(auto_update)

    def _project_root(self) -> Path:
        root = self.matrix_root.resolve()
        if root.name == "matrix" and root.parent.name == ".data":
            return root.parent.parent
        return Path.cwd()

    def _matrix_path(self, name: str) -> Path:
        """matrix 名 → 目录式存储路径 (root/<name>/, 日文件在其下)。"""
        return store.matrix_dir(self.matrix_root, name)

    def matrix_path(self, name: str, *, warn_stale: bool = False) -> Path:
        """Return the routed matrix directory after normal readiness checks."""
        return self._ensure_matrix_ready(name, warn_stale=warn_stale)

    def exists(self, name: str) -> bool:
        """Return whether a base/temp matrix exists on its routed path."""
        return _matrix_storage_exists(self._matrix_path(name))

    def list_matching(self, pattern: str) -> list[str]:
        """List matrix names matching a stem glob pattern."""
        import fnmatch

        names = set(store.list_matrices(self.matrix_root))
        names.update(p.stem for p in self.matrix_root.glob(f"{pattern}.parquet"))  # 迁移窗口 legacy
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
            schema = store.last_file_schema(path)
            if schema is not None:
                available = set(schema.names)
                parquet_columns = [col for col in requested if col in available]
            else:
                parquet_columns = requested
        try:
            df = _load_matrix_frame(path, columns=parquet_columns)
        except (KeyError, ValueError):
            if not parquet_columns:
                raise
            df = _load_matrix_frame(path)
        if translate_output:
            df = translate_columns(df, self.code_style)
        return df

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
        import pyarrow.parquet as pq

        path = self._ensure_matrix_ready(name, warn_stale=warn_stale)
        schema = store.last_file_schema(path)
        if schema is None:  # 迁移窗口 legacy 单文件
            schema = pq.read_schema(str(_legacy_single_file(path)))
        all_columns = [str(col) for col in schema.names]
        index_columns: set[str] = set(store._index_columns_from_schema(schema))

        data_columns = [
            col
            for col in all_columns
            if (include_index or col not in index_columns) and not col.startswith("__")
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
            wm = store.watermark(path)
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
                "watermark": wm.strftime("%Y-%m-%d") if wm is not None else None,
            }
        legacy = _legacy_single_file(path)  # 迁移窗口 fallback
        meta = pq.read_metadata(str(legacy))
        return {
            "matrix_name": name,
            "parquet_path": str(legacy),
            "md_path": str(md_path) if md_path.exists() else None,
            "rows": int(meta.num_rows),
            "cols": int(meta.num_columns),
            "size_bytes": int(legacy.stat().st_size),
            "mtime": legacy.stat().st_mtime,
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
        # ★ PIT 历史保留 (双 index matrix 多截面消费: 一次 IO, 消费端自行切片)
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
            keep_ann: True 时双 index matrix 保留 ``MultiIndex(ann_date, biz_date)``
                完整 PIT 历史返回 (sort_index 后), 不展开为单截面 biz_date 宽表。
                **适用场景**: "任意截面 S 回看 K 个历史报告期" 类多截面消费
                (e.g. 每个月末判断"最近 3 个已披露财年 CFO 为正") — 一次 IO 加载,
                消费端对每个截面 S 自行做 ``ann_date <= S`` 过滤 + 按 biz_date 取
                最新可见版本, 避免逐截面调 ``get_matrix(T=S)`` 重复全表 IO。
                与 factor 域 ``Dependency(preserve_pit_history=True)`` 语义对齐。
                **约束**:
                - 仅双 index matrix 可用; 单 index matrix 传 keep_ann=True 抛 ValueError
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
        # T 截断预过滤: 仅双 index (文件名轴 == ann_date == T 截断轴) 时下推,
        # 少读 (T, 水位] 的日文件; 单 index matrix 的 T 在 get_matrix 语义中
        # 不参与过滤, 不预过滤。精确 ann_date<=T 过滤在下方仍保留。
        upto = None
        if T is not None and store.index_nlevels(path) == 2:
            upto = pd.Timestamp(T)
        df = _load_matrix_frame(path, upto=upto)
        event_state_snapshot = _is_event_state_snapshot(path)
        _check_non_pit_warning(path, name)

        # ★ 双 index 架构: MultiIndex(ann_date, biz_date) → PIT 视图.
        # ann_date 是事件/公告/可见日, 是 PIT 截断轴；biz_date 是数据
        # 归属日/报告期/预测年度, 是消费侧的业务时间轴。
        if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
            if T is not None:
                T_ts = pd.Timestamp(T)
                ann_dates = df.index.get_level_values("ann_date")
                df = df[ann_dates <= T_ts]
            if keep_ann:
                # 保留 (ann_date, biz_date) 完整 PIT 历史 — 多截面消费的一次 IO
                # 入口; 排序后消费端可对任意截面 S 做 ann_date<=S 二分切片。
                df = df.sort_index()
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
            # df 现在: keep_ann=False → index=biz_date; keep_ann=True → 双 index 原样
        elif keep_ann:
            raise ValueError(
                f"get_matrix({name!r}) keep_ann=True 要求 matrix index 为 "
                f"MultiIndex(ann_date, biz_date), 实际 {type(df.index).__name__}。"
                "单 index matrix 请走默认 get_matrix / load_panel"
            )

        # OV 快照: index=[0] → 快照日 = 目录式取最新日文件名 (修复旧 mtime
        # 冒充快照日的脆弱点); 迁移窗口 legacy 单文件仍用 mtime。
        if len(df) == 1 and not isinstance(df.index, (pd.DatetimeIndex, pd.MultiIndex)):
            snap = store.watermark(path)
            if snap is None:
                snap = pd.Timestamp.fromtimestamp(
                    _legacy_single_file(path).stat().st_mtime
                ).normalize()
            df.index = pd.DatetimeIndex([snap], name="date")

        # ★ PIT 重采样分支 (deprecated — 双 index 下用 T 参数; 保留兼容旧单 index matrix)
        if pit_anchor_matrix is not None:
            if target_calendar is None:
                raise ValueError(
                    f"get_matrix({name!r}) 启用 pit_anchor_matrix 需要传 target_calendar"
                )
            anchor_path = self._matrix_path(pit_anchor_matrix)
            if not _matrix_storage_exists(anchor_path):
                raise FileNotFoundError(
                    f"PIT anchor matrix {anchor_path} 不存在; 无法重采样"
                )
            from quant_core.matrix.pit_resampler import asof_resample_to_daily
            anchor_df = _load_matrix_frame(anchor_path)
            df = asof_resample_to_daily(df, anchor_df, target_calendar)

        # ★ industry dummy 转换分支 (在 start/end 切之前做, 与 PIT 分支互斥)
        if as_industry_dummy:
            if pit_anchor_matrix is not None:
                raise ValueError(
                    f"get_matrix({name!r}) as_industry_dummy 与 pit_anchor_matrix 互斥"
                )
            if target_calendar is None:
                raise ValueError(
                    f"get_matrix({name!r}) 启用 as_industry_dummy 需要传 target_calendar"
                )
            df = _otv_to_industry_dummy(
                df,
                target_calendar,
                event_state_snapshot=event_state_snapshot,
            )

        if start is not None:
            df = df.loc[df.index >= start]
        if end is not None:
            df = df.loc[df.index <= end]
        cols = columns or universe
        if cols:
            asset_cat = parse_asset_cat(name)
            cols = [normalize_symbol(c, asset_cat) for c in cols]
            df = df.reindex(columns=cols)
        # ★ 出口翻译: matrix 物理列 Wind → 配置的 code_style
        return translate_columns(df, self.code_style)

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
        df = _load_matrix_frame(path)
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
        return translate_columns(df, self.code_style)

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
        df = _load_matrix_frame(path)
        cal = pd.DatetimeIndex(pd.to_datetime(calendar), name="date")
        event_state_snapshot = _is_event_state_snapshot(path)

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
        return translate_columns(panel, self.code_style)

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
        df = _load_matrix_frame(path, upto=pd.Timestamp(T))
        T_ts = pd.Timestamp(T)
        event_state_snapshot = _is_event_state_snapshot(path)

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
            result = translate_columns(result, self.code_style)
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
        names = set(store.list_matrices(self.matrix_root))
        names.update(p.stem for p in self.matrix_root.glob("*.parquet"))  # 迁移窗口 legacy
        names = sorted(names)
        if source_prefix:
            names = [n for n in names if n.startswith(f"{source_prefix}_")]
        return names

    # ────────────────────────────────────────────────────────────────
    # ★ Factor score 加载 (PIT 安全)
    #   因子 score 存于 .data/factor/result/<cat>/<name>/score.parquet,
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
            ``"<category>/<factor_code>"`` e.g. ``"profit/gpm_ttm"``.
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

        parts = factor_key.split("/", 1)
        if len(parts) != 2:
            raise ValueError(
                f"factor_key 必须为 '<category>/<factor_code>' 格式, "
                f"收到: {factor_key!r}"
            )
        cat, name = parts
        score_path = factor_result_root() / cat / name.lower() / "score.parquet"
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
            df.index = pd.MultiIndex.from_arrays(
                [idx, idx], names=["ann_date", "biz_date"]
            )
        return df
