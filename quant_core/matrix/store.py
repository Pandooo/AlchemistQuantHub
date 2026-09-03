"""matrix 目录式存储 (年块 + 水位年逐日) — 目录布局的唯一知识层。

物理布局 (2026-07 存储改造; 07-08 粒度修正: 纯单日在宽表形态下 parquet
元数据膨胀 3000+ 倍 — 每个日文件重复存全量 schema 与逐列 stats, 开销
= O(列数 × 文件数), 实测 4MB 稀疏事件宽表拆 6500 日文件后 14.7GB):

    .data/matrix/<matrix_name>/           # 目录 = 一个 matrix
        2010.parquet                      # 年块: 非水位年, 物理不可变
        ...
        2025.parquet
        2026-07-07.parquet                # 水位年逐日, append-only 热区
        2026-07-08.parquet                # 水位 = max(日文件名), O(1)
    .data/matrix/<matrix_name>.md         # 与目录同级

粒度规则:
  - **水位年 (最大数据年) 永远逐日**: 增量 append 只落日文件, 历史零触碰;
    PIT 单日文件隔离保留在最热的当年数据上。
  - **其余年份年块化**: 保留大文件压缩与 schema 规模效应 (膨胀 ~1x)。
  - 跨年后旧水位年由 compact_years() 归并成年块 (寻常在下一次 update 收尾)。
  - 同年"年块 + 日文件"并存仅出现于 compact 中断窗口; 读路径以年块为准
    忽略同年日文件 (compact 保证年块 ⊇ 同年日文件, 自愈安全)。

切分轴规则 (split_by_day):
  - 双 index MultiIndex(ann_date, biz_date) → 按 ann_date (normalize) 切;
    财务类单 ann_date 挂多 biz_date → 一个文件多行, 自洽。
  - 单 DatetimeIndex (OTTV 分钟 / OOTV) → 按 index.normalize() 切。
  - 无日期轴 (OV 单行快照) → 不可切, write_full 以 snapshot_day (默认今日) 落单文件;
    目录保留历史快照, 读取默认取最新。

不变式:
  - 数据文件读回 concat == 旧单文件 sort_index() 位级等价 (float32)。
  - 目录内 `_` / `.` 开头的文件读路径一律忽略 (预留扩展位)。
  - 数据文件名必须是合法 YYYY.parquet (年块) 或 YYYY-MM-DD.parquet (日文件);
    字符串排序天然有序 ("2010" < "2010-01-04" < "2011")。
  - 增量写 schema 单调增长: 新日文件列 = (现水位文件列 ∪ 新段列), 老文件永不改;
    读回以末文件 schema 做 arrow schema-evolution 补 NaN。
  - 年块参与 lo/hi 文件级 pruning 后, 读路径必须对结果做行级 [lo, hi]
    精确过滤 (年块覆盖整年, 文件名不再等于单日)。

本模块之外的代码不允许自行拼 matrix 物理路径或 glob 数据文件;
adapter/builder/handlers/updater/auditor/scanner 一律经此处 (或经 MatrixAdapter)。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

import pandas as pd

DAY_FILE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.parquet$")
YEAR_FILE_RE = re.compile(r"^\d{4}\.parquet$")

#: NaT 哨兵日文件名: index 日期层为 NaT 的行 (上游数据瑕疵) 的保真落位。
#: 排序恒在最前; watermark 忽略它; PIT 精确过滤 (ann_date<=T) 对 NaT 恒 False,
#: 消费语义与旧单文件一致 (sort_index 后 NaT 行在尾部)。
NAT_DAY = "0000-00-00"

#: write_full 的构建暂存目录后缀 (原子替换用); 迁移脚本另用 __migrating__
BUILDING_SUFFIX = ".__building__"

#: 已废弃的目录级合并读缓存 (2026-07-08 被年块取代); 仅供 compact_years
#: 识别并清理历史残留。
_LEGACY_CONSOLIDATED_RE = re.compile(r"^_consolidated_(\d{4}-\d{2}-\d{2})\.parquet$")

#: 增量更新时可覆写的历史交易日数 — 最近 N 个交易日的日文件允许重写,
#: 用于纠错数据商延迟修正; 更早的日文件物理不可变 (PIT 安全)。
OVERLOAD_WINDOW_DAYS = 3


def overload_cutoff(
    matrix_dir: str | Path,
    *,
    window: int = OVERLOAD_WINDOW_DAYS,
) -> pd.Timestamp | None:
    """计算增量更新的 since = 水位前 window 个交易日。

    用 matrix 目录中的日文件名作为交易日参考 (水位年总有日文件)。
    不足 window 个日文件时返回最早的日文件 (或 None = 全量)。
    """
    d = Path(matrix_dir)
    wm = watermark(d)
    if wm is None:
        return None
    day_stems = sorted(p.stem for p in d.iterdir() if DAY_FILE_RE.match(p.name))
    if len(day_stems) <= window:
        return pd.Timestamp(day_stems[0]) if day_stems else None
    return pd.Timestamp(day_stems[-window])


# ---------------------------------------------------------------------------
# 路径与列举
# ---------------------------------------------------------------------------


def matrix_dir(root: str | Path, name: str) -> Path:
    """matrix 名 → 目录路径 (不校验存在性)。"""
    return Path(root) / name


def md_path(dir_or_root: str | Path, name: str | None = None) -> Path:
    """matrix 目录 → 同级 .md; 或 (root, name) → root/<name>.md。"""
    p = Path(dir_or_root)
    if name is None:
        return p.parent / f"{p.name}.md"
    return p / f"{name}.md"


def is_day_file(path: Path) -> bool:
    name = path.name
    if name.startswith("_") or name.startswith("."):
        return False
    return bool(DAY_FILE_RE.match(name))


def is_year_file(path: Path) -> bool:
    name = path.name
    if name.startswith("_") or name.startswith("."):
        return False
    return bool(YEAR_FILE_RE.match(name))


def list_day_files(dir_path: str | Path) -> list[Path]:
    """目录内合法日文件, 按文件名 (即 ann_date) 升序。"""
    d = Path(dir_path)
    if not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if p.is_file() and is_day_file(p))


def list_year_files(dir_path: str | Path) -> list[Path]:
    """目录内合法年块文件, 按年份升序。"""
    d = Path(dir_path)
    if not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if p.is_file() and is_year_file(p))


def list_data_files(dir_path: str | Path) -> list[Path]:
    """目录内全部数据文件 (年块 + 日文件), 按覆盖时间升序。

    同年"年块 + 日文件"并存 (compact 中断窗口) 时忽略该年日文件 —
    compact 保证年块 ⊇ 同年日文件, 以年块为准自愈。
    字符串排序天然正确: "2010" < "2010-01-04" < "2011"; NAT_DAY 恒最前。
    """
    d = Path(dir_path)
    if not d.is_dir():
        return []
    years = {p.stem for p in d.iterdir() if p.is_file() and is_year_file(p)}
    out = []
    for p in d.iterdir():
        if not p.is_file():
            continue
        if is_year_file(p):
            out.append(p)
        elif is_day_file(p):
            if p.stem != NAT_DAY and p.stem[:4] in years:
                continue  # 同年年块优先
            out.append(p)
    return sorted(out, key=lambda p: p.stem)


def exists(dir_path: str | Path) -> bool:
    """目录存在且至少含一个合法数据文件 (年块或日文件)。"""
    return bool(list_data_files(dir_path))


def _index_axis_column(schema) -> str | None:
    """schema 的第一 index 列物理名 (文件名轴 = ann_date / 日期 index)。"""
    cols = _index_columns_from_schema(schema)
    return cols[0] if cols else None


def _year_file_edge_day(path: Path, *, take_max: bool = True) -> pd.Timestamp | None:
    """年块覆盖边界 = 首 index 列 (ann_date / 日期轴) 的 max/min, 只读 metadata stats。

    stats 缺失时 fallback 读该 index 列数据 (单列, 仍远小于全表)。
    """
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(path)
    axis = _index_axis_column(pf.schema_arrow)
    if axis is None:
        return None
    try:
        col_idx = pf.schema_arrow.names.index(axis)
    except ValueError:
        return None
    best = None
    try:
        for rg in range(pf.metadata.num_row_groups):
            stats = pf.metadata.row_group(rg).column(col_idx).statistics
            if stats is None or not stats.has_min_max:
                best = None
                break
            v = pd.Timestamp(stats.max if take_max else stats.min)
            if best is None or (v > best if take_max else v < best):
                best = v
    except Exception:
        best = None
    if best is None:
        col = pf.read(columns=[axis]).to_pandas()[axis]
        col = pd.to_datetime(col)
        if col.dropna().empty:
            return None
        best = col.max() if take_max else col.min()
    return pd.Timestamp(best).normalize()


def _year_file_max_day(path: Path) -> pd.Timestamp | None:
    return _year_file_edge_day(path, take_max=True)


def coverage_start(dir_path: str | Path) -> pd.Timestamp | None:
    """matrix 数据覆盖起点 (对称 watermark)。首数据文件是日文件 → 文件名;
    年块 → footer stats min。NaT 哨兵不计。"""
    files = [f for f in list_data_files(dir_path) if f.stem != NAT_DAY]
    if not files:
        return None
    first = files[0]
    if is_day_file(first):
        return pd.Timestamp(first.stem)
    return _year_file_edge_day(first, take_max=False)


def watermark(dir_path: str | Path) -> pd.Timestamp | None:
    """matrix 水位。末数据文件是日文件 → max(文件名), O(1) 不读数据;
    全年块 (compact 后中间态) → 末年块 footer stats max。NaT 哨兵不计。"""
    files = [f for f in list_data_files(dir_path) if f.stem != NAT_DAY]
    if not files:
        return None
    last = files[-1]
    if is_day_file(last):
        return pd.Timestamp(last.stem)
    return _year_file_max_day(last)


def list_matrices(root: str | Path) -> list[str]:
    """root 下所有目录式 matrix 名 (含至少一个数据文件的子目录)。"""
    r = Path(root)
    if not r.is_dir():
        return []
    out = []
    for child in r.iterdir():
        if not child.is_dir():
            continue
        if child.name.startswith("_") or child.name.startswith("."):
            continue
        if child.name.endswith(BUILDING_SUFFIX) or child.name.endswith(".__migrating__"):
            continue
        if exists(child):
            out.append(child.name)
    return sorted(out)


# ---------------------------------------------------------------------------
# 读
# ---------------------------------------------------------------------------


def _index_columns_from_schema(schema) -> list[str]:
    """从 parquet pandas metadata 解析 index 列名 (物理列名)。"""
    meta = schema.metadata or {}
    raw = meta.get(b"pandas")
    if not raw:
        return []
    try:
        pd_meta = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return []
    cols = []
    for item in pd_meta.get("index_columns", []):
        if isinstance(item, str):
            cols.append(item)
    return cols


def _read_files(
    files: list[Path],
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """按序读数据文件并 concat, 以末文件 schema 做 schema-evolution (老文件缺列补 NaN)。

    返回 DataFrame 保持 pandas index (含 MultiIndex) 恢复, 行 sort_index,
    列 sort_index(axis=1) 确保确定性。
    """
    import pyarrow.dataset as pds
    import pyarrow.parquet as pq

    if not files:
        raise FileNotFoundError("matrix 目录内无数据文件")

    schema = pq.read_schema(files[-1])
    read_columns = None
    if columns is not None:
        index_cols = _index_columns_from_schema(schema)
        available = set(schema.names)
        read_columns = [c for c in list(columns) + index_cols if c in available]

    if len(files) == 1:
        df = pd.read_parquet(files[0], columns=read_columns)
    else:
        dataset = pds.dataset([str(f) for f in files], schema=schema, format="parquet")
        table = dataset.to_table(columns=read_columns)
        df = table.to_pandas()

    df = df.sort_index()
    try:
        if not df.columns.is_monotonic_increasing:
            df = df.sort_index(axis=1)
    except TypeError:
        pass
    return df


def read_all(dir_path: str | Path, columns: list[str] | None = None) -> pd.DataFrame:
    """整 matrix 读回 (年块 + 日文件 concat)。"""
    return _read_range(dir_path, None, None, columns)


def _read_filtered(
    all_files: list[Path],
    files: list[Path],
    columns: list[str] | None,
) -> pd.DataFrame:
    """读过滤后的文件集; 过滤后为空但目录有文件 → 返回同 schema 空 DataFrame。"""
    if not files and all_files:
        return _read_files(all_files[-1:], columns=columns).iloc[0:0]
    return _read_files(files, columns=columns)


def _axis_days(df: pd.DataFrame) -> pd.DatetimeIndex:
    """文件名轴 (ann_date / DatetimeIndex) 的 normalize 视图。"""
    if isinstance(df.index, pd.MultiIndex):
        return df.index.get_level_values(0).normalize()
    return pd.DatetimeIndex(df.index).normalize()


def _file_overlaps(f: Path, lo: str | None, hi: str | None) -> bool:
    """数据文件覆盖区间是否与 [lo, hi] 相交 (文件级 pruning)。"""
    if is_year_file(f):
        y = f.stem
        if lo is not None and f"{y}-12-31" < lo:
            return False
        if hi is not None and f"{y}-01-01" > hi:
            return False
        return True
    if lo is not None and f.stem < lo:
        return False
    if hi is not None and f.stem > hi:
        return False
    return True


def _read_range(
    dir_path: str | Path,
    lo: str | None,
    hi: str | None,
    columns: list[str] | None,
) -> pd.DataFrame:
    """按覆盖区间 [lo, hi] 读 (文件级 pruning + 命中年块时的行级精确过滤)。

    NaT 语义与旧纯日文件路径一致: lo 过滤剔除 NaT (NAT_DAY < lo),
    hi 过滤保留 NaT (NAT_DAY <= hi 恒真)。
    """
    d = Path(dir_path)
    all_files = list_data_files(d)
    files = [f for f in all_files if _file_overlaps(f, lo, hi)]
    df = _read_filtered(all_files, files, columns)
    if df.empty or (lo is None and hi is None):
        return df
    if not any(is_year_file(f) for f in files):
        return df  # 纯日文件: 文件名 pruning 已精确

    days = _axis_days(df)
    mask = None
    if lo is not None:
        mask = days >= pd.Timestamp(lo)
    if hi is not None:
        m2 = (days <= pd.Timestamp(hi)) | days.isna()
        mask = m2 if mask is None else (mask & m2)
    if mask is not None:
        df = df[mask]
    return df


def read_upto(
    dir_path: str | Path,
    day: str | pd.Timestamp,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """读覆盖 <= day 的数据 (PIT 截断; 年块命中时行级精确, 日文件按文件名)。"""
    cutoff = pd.Timestamp(day).normalize().strftime("%Y-%m-%d")
    return _read_range(dir_path, None, cutoff, columns)


def read_between(
    dir_path: str | Path,
    start_day: str | pd.Timestamp | None,
    end_day: str | pd.Timestamp | None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """读覆盖区间在 [start_day, end_day] 内的数据。

    ★ 仅对「文件名轴 == 消费过滤轴」的形态安全 (单 DatetimeIndex / dense 行情
    ann==biz)。双 index matrix 的 start/end 作用于 biz_date, 一致预期类
    biz_date > ann_date, 调用方禁止用本函数做 start/end 预过滤。
    """
    lo = pd.Timestamp(start_day).normalize().strftime("%Y-%m-%d") if start_day is not None else None
    hi = pd.Timestamp(end_day).normalize().strftime("%Y-%m-%d") if end_day is not None else None
    return _read_range(dir_path, lo, hi, columns)


def iter_frame_batches_between(
    dir_path: str | Path,
    start_day: str | pd.Timestamp,
    end_day: str | pd.Timestamp,
    *,
    columns: list[str] | None = None,
    batch_size: int = 100_000,
):
    """按覆盖日剪枝并逐 parquet batch 返回保留 pandas index 的 frame。

    这是大型事件/文本 matrix 的有界内存消费底座；与 ``read_between`` 相同，
    年块命中后仍执行精确行级过滤。
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    if int(batch_size) <= 0:
        raise ValueError("batch_size 必须为正整数")
    lo_ts = pd.Timestamp(start_day)
    hi_ts = pd.Timestamp(end_day)
    lo = lo_ts.normalize().strftime("%Y-%m-%d")
    hi = hi_ts.normalize().strftime("%Y-%m-%d")
    files = [path for path in list_data_files(dir_path) if _file_overlaps(path, lo, hi)]
    for path in files:
        parquet = pq.ParquetFile(path)
        schema = parquet.schema_arrow
        row_groups = _row_groups_overlapping(parquet, lo_ts, hi_ts)
        if row_groups == []:
            continue
        read_columns = None
        if columns is not None:
            index_columns = _index_columns_from_schema(schema)
            available = set(schema.names)
            read_columns = [column for column in list(columns) + index_columns if column in available]
        for batch in parquet.iter_batches(
            batch_size=int(batch_size),
            columns=read_columns,
            row_groups=row_groups,
        ):
            table = pa.Table.from_batches([batch])
            frame = table.to_pandas()
            if frame.empty:
                continue
            if isinstance(frame.index, pd.MultiIndex):
                axis = pd.DatetimeIndex(pd.to_datetime(frame.index.get_level_values(0)))
            elif isinstance(frame.index, pd.DatetimeIndex):
                axis = frame.index
            else:
                raise ValueError(f"{path} 流式日期查询要求日期 index，实际 {type(frame.index).__name__}")
            mask = (axis >= lo_ts) & (axis <= hi_ts)
            if bool(mask.any()):
                yield frame.loc[mask].sort_index(kind="stable")


def _row_groups_overlapping(
    parquet,
    lo_ts: pd.Timestamp,
    hi_ts: pd.Timestamp,
) -> list[int] | None:
    """用首个物理 index 的 footer min/max 剪枝；证据不足时返回 None 全读。

    ``None`` 是保守 fallback，避免统计缺失、时区不一致或异常 footer 造成漏行；
    空列表才表示所有 row group 均有完整证据且与查询区间无交集。
    """

    axis = _index_axis_column(parquet.schema_arrow)
    if axis is None:
        return None
    try:
        column_index = parquet.schema_arrow.names.index(axis)
    except ValueError:
        return None

    lower = pd.Timestamp(lo_ts)
    upper = pd.Timestamp(hi_ts)
    if lower > upper:
        return []
    selected: list[int] = []
    try:
        for row_group in range(parquet.metadata.num_row_groups):
            stats = parquet.metadata.row_group(row_group).column(column_index).statistics
            if stats is None or not stats.has_min_max:
                return None
            minimum = pd.Timestamp(stats.min)
            maximum = pd.Timestamp(stats.max)
            aware = tuple(
                timestamp.tzinfo is not None
                for timestamp in (lower, upper, minimum, maximum)
            )
            if len(set(aware)) != 1:
                return None
            if maximum.value >= lower.value and minimum.value <= upper.value:
                selected.append(row_group)
    except Exception:
        return None
    return selected


def last_file_schema(dir_path: str | Path):
    """末数据文件 parquet schema (列裁剪 / 列漂移合并用)。"""
    import pyarrow.parquet as pq

    files = list_data_files(dir_path)
    if not files:
        return None
    return pq.read_schema(files[-1])


def last_file_columns(dir_path: str | Path) -> list[str]:
    """末数据文件的数据列 (剔除 index 列), 即当前 symbol 宇宙。"""
    schema = last_file_schema(dir_path)
    if schema is None:
        return []
    index_cols = set(_index_columns_from_schema(schema))
    return [c for c in schema.names if c not in index_cols]


def index_nlevels(dir_path: str | Path) -> int | None:
    """从末数据文件 schema 判断 index 层数 (不读数据)。

    2 = 双 index (ann_date, biz_date) → 文件名轴是 ann_date, T 截断可安全
    做文件级预过滤; 1 = 单 DatetimeIndex; None = 无数据文件。
    """
    schema = last_file_schema(dir_path)
    if schema is None:
        return None
    return len(_index_columns_from_schema(schema)) or 1


# ---------------------------------------------------------------------------
# 切分
# ---------------------------------------------------------------------------


def split_by_day(df: pd.DataFrame) -> dict[str, pd.DataFrame] | None:
    """按形态识别日期轴并切分为 {YYYY-MM-DD: 子 DataFrame}。

    - MultiIndex(ann_date, biz_date) → 按 level 0 normalize 分组
    - 单 DatetimeIndex → 按 index.normalize() 分组
    - 无日期轴 (OV 快照等) → 返回 None (由调用方决定 snapshot_day)
    """
    if isinstance(df.index, pd.MultiIndex):
        days = df.index.get_level_values(0).normalize()
    elif isinstance(df.index, pd.DatetimeIndex):
        days = df.index.normalize()
    else:
        return None

    out: dict[str, pd.DataFrame] = {}
    for day, sub in df.groupby(_day_labels(days), sort=True):
        out[str(day)] = sub
    return out


def _day_labels(days: pd.DatetimeIndex):
    """日期层 → 文件名标签; NaT (上游数据瑕疵) → NAT_DAY 哨兵。"""
    import numpy as np

    labels = days.strftime("%Y-%m-%d")
    if days.isna().any():
        labels = np.where(days.isna(), NAT_DAY, labels.to_numpy(dtype=object))
        return labels
    return labels.to_numpy(dtype=object)


# ---------------------------------------------------------------------------
# 写
# ---------------------------------------------------------------------------


def _validate_day(day: str) -> str:
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", day):
        raise ValueError(f"非法日文件名 {day!r}, 必须是 YYYY-MM-DD")
    return day


def _atomic_to_parquet(df: pd.DataFrame, target: Path) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=f"._tmp_{target.stem}_", suffix=".parquet", dir=target.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        df.to_parquet(tmp)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def write_day(
    dir_path: str | Path,
    day: str | pd.Timestamp,
    df: pd.DataFrame,
    *,
    allow_rewrite: bool = False,
) -> Path:
    """写单个日文件 (临时文件 + rename 原子落地)。

    不可变保护: 目标日 < 现有水位且文件已存在 → 拒绝 (历史文件物理不可变);
    目标日 >= 水位 → 允许重写 (当日盘中修正场景)。``allow_rewrite=True``
    仅供 --force 全量重建 / 迁移使用。
    """
    d = Path(dir_path)
    day_str = _validate_day(pd.Timestamp(day).normalize().strftime("%Y-%m-%d"))
    target = d / f"{day_str}.parquet"

    if target.exists() and not allow_rewrite:
        wm = watermark(d)
        if wm is not None and pd.Timestamp(day_str) < wm:
            raise FileExistsError(
                f"拒绝重写历史日文件 {target} (水位 {wm.date()}); "
                "历史 matrix 数据物理不可变, 全量重建请走 build --force"
            )
    d.mkdir(parents=True, exist_ok=True)
    _atomic_to_parquet(df, target)
    return target


def _day_run_lengths(df: pd.DataFrame) -> list[tuple[str, int, int]] | None:
    """已排序 df 的 (day, start_row, n_rows) 连续段; 无日期轴返回 None。"""
    import numpy as np

    if isinstance(df.index, pd.MultiIndex):
        days = df.index.get_level_values(0).normalize()
    elif isinstance(df.index, pd.DatetimeIndex):
        days = df.index.normalize()
    else:
        return None
    labels = np.asarray(_day_labels(days), dtype=object)
    uniq, starts = np.unique(labels, return_index=True)
    order = np.argsort(starts)
    uniq, starts = uniq[order], starts[order]
    ends = list(starts[1:]) + [len(labels)]
    return [(str(u), int(s), int(e - s)) for u, s, e in zip(uniq, starts, ends, strict=True)]


def write_full(
    dir_path: str | Path,
    df: pd.DataFrame,
    *,
    snapshot_day: str | pd.Timestamp | None = None,
) -> Path:
    """全量落盘: 非水位年写年块 + 水位年逐日, 写 <name>.__building__/ → 原子替换。

    一次 pandas→arrow 转换后按行 slice 写各文件 (避免重复转换开销)。
    NaT 哨兵行保持独立 NAT_DAY 日文件。
    无日期轴形态 (OV) 以 snapshot_day (默认今日) 落单文件。
    返回 matrix 目录 Path (stem == matrix 名, 兼容旧调用方取 .stem)。
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    target = Path(dir_path)
    df = df.sort_index()
    runs = _day_run_lengths(df)

    building = target.parent / f"{target.name}{BUILDING_SUFFIX}"
    if building.exists():
        shutil.rmtree(building)
    building.mkdir(parents=True)
    try:
        if runs is None:
            day = pd.Timestamp(snapshot_day) if snapshot_day is not None else pd.Timestamp.now()
            day_str = _validate_day(day.normalize().strftime("%Y-%m-%d"))
            df.to_parquet(building / f"{day_str}.parquet")
        else:
            from concurrent.futures import ThreadPoolExecutor

            table = pa.Table.from_pandas(df)
            for day_str, _, _ in runs:
                if day_str != NAT_DAY:
                    _validate_day(day_str)

            real_years = sorted({r[0][:4] for r in runs if r[0] != NAT_DAY})
            hot_year = real_years[-1] if real_years else None

            # (输出文件名, start, n) 任务列表: 水位年逐日 + 其余按年聚合
            jobs: list[tuple[str, int, int]] = []
            year_acc: dict[str, tuple[int, int]] = {}
            for day_str, start, n in runs:
                y = day_str[:4]
                if day_str == NAT_DAY or y == hot_year:
                    jobs.append((day_str, start, n))
                elif y in year_acc:
                    s0, n0 = year_acc[y]
                    year_acc[y] = (s0, n0 + n)  # runs 升序 → 同年行连续
                else:
                    year_acc[y] = (start, n)
            jobs.extend((y, s, n) for y, (s, n) in year_acc.items())

            def _write_one(job: tuple[str, int, int]) -> None:
                stem, start, n = job
                pq.write_table(table.slice(start, n), building / f"{stem}.parquet")

            # pq.write_table 释放 GIL; 宽 schema 的 footer 序列化是主开销,
            # 线程并行写近线性加速
            with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as pool:
                list(pool.map(_write_one, jobs))
    except Exception:
        shutil.rmtree(building, ignore_errors=True)
        raise

    if target.exists():
        shutil.rmtree(target)
    os.replace(building, target)
    return target


def _merge_parquet_fragments(
    fragments: list[Path],
    target: Path,
) -> None:
    """按 fragment 顺序流式合并为单 parquet，峰值为一个 row group。"""
    import pyarrow as pa
    import pyarrow.parquet as pq

    if not fragments:
        raise ValueError(f"{target} 没有可合并 fragment")
    base_schema = pq.read_schema(fragments[0])
    writer = pq.ParquetWriter(target, base_schema)
    try:
        for fragment in fragments:
            parquet = pq.ParquetFile(fragment)
            schema = parquet.schema_arrow
            if not schema.equals(base_schema, check_metadata=False):
                raise ValueError(f"流式 matrix frame schema 漂移: {fragment}: expected={base_schema}, actual={schema}")
            for row_group in range(parquet.metadata.num_row_groups):
                table = parquet.read_row_group(row_group)
                if not table.schema.equals(base_schema):
                    table = pa.Table.from_arrays(
                        [table[column].cast(base_schema.field(column).type) for column in base_schema.names],
                        schema=base_schema,
                    )
                writer.write_table(table)
    finally:
        writer.close()


def write_full_stream(
    dir_path: str | Path,
    frames: Iterable[pd.DataFrame],
    *,
    manifest_factory: Callable[[], Mapping[str, Any]] | None = None,
) -> Path:
    """有界内存全量落盘大型事件 matrix。

    输入 frame 可跨日且无需全局排序；先按 ann/date 日写入临时 fragments，
    再以 row-group 流式归并为「历史年块 + 水位年逐日」标准布局。整个目标目录
    最后统一替换，不向消费者暴露半成品。
    """
    target = Path(dir_path)
    building = target.parent / f"{target.name}{BUILDING_SUFFIX}"
    if building.exists():
        shutil.rmtree(building)
    fragments_root = building / "_fragments"
    fragments_root.mkdir(parents=True)
    part_number = 0
    row_count = 0
    try:
        for frame in frames:
            if not isinstance(frame, pd.DataFrame):
                raise TypeError(f"MatrixFrameStream 只能产生 pandas.DataFrame，收到 {type(frame).__name__}")
            if frame.empty:
                continue
            ordered = frame.sort_index(kind="stable")
            parts = split_by_day(ordered)
            if parts is None:
                raise ValueError("MatrixFrameStream 要求 DatetimeIndex 或首层为日期的 MultiIndex")
            for day, sub in parts.items():
                day_str = str(day)
                if day_str != NAT_DAY:
                    _validate_day(day_str)
                day_dir = fragments_root / day_str
                day_dir.mkdir(parents=True, exist_ok=True)
                part_path = day_dir / f"part-{part_number:08d}.parquet"
                sub.sort_index(kind="stable").to_parquet(part_path)
                part_number += 1
                row_count += len(sub)
        if row_count == 0:
            raise ValueError("MatrixFrameStream 未产生任何非空记录")

        day_dirs = sorted(path for path in fragments_root.iterdir() if path.is_dir())
        real_years = sorted({path.name[:4] for path in day_dirs if path.name != NAT_DAY})
        hot_year = real_years[-1] if real_years else None
        historical: dict[str, list[Path]] = {}
        hot_days: dict[str, list[Path]] = {}
        nat_fragments: list[Path] = []
        for day_dir in day_dirs:
            fragments = sorted(day_dir.glob("part-*.parquet"))
            if day_dir.name == NAT_DAY:
                nat_fragments.extend(fragments)
            elif day_dir.name[:4] == hot_year:
                hot_days[day_dir.name] = fragments
            else:
                historical.setdefault(day_dir.name[:4], []).extend(fragments)

        for year, fragments in sorted(historical.items()):
            _merge_parquet_fragments(fragments, building / f"{year}.parquet")
        for day, fragments in sorted(hot_days.items()):
            _merge_parquet_fragments(fragments, building / f"{day}.parquet")
        if nat_fragments:
            _merge_parquet_fragments(
                nat_fragments,
                building / f"{NAT_DAY}.parquet",
            )

        shutil.rmtree(fragments_root)
        if manifest_factory is not None:
            manifest = dict(manifest_factory())
            manifest.setdefault("rows", row_count)
            manifest.setdefault("data_files", len(list_data_files(building)))
            (building / "_build_manifest.json").write_text(
                json.dumps(
                    manifest,
                    ensure_ascii=False,
                    sort_keys=True,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
    except Exception:
        shutil.rmtree(building, ignore_errors=True)
        raise

    if target.exists():
        shutil.rmtree(target)
    os.replace(building, target)
    return target


def compact_years(dir_path: str | Path, *, verify: bool = False) -> list[Path]:
    """把非水位年的日文件归并成年块; 顺带清理已废弃的 _consolidated 缓存。

    水位年 (最大数据年) 永远保持逐日 (append-only 热区不动)。
    每年: 读该年日文件 concat → 原子写 YYYY.parquet → 删该年日文件;
    中断窗口的同年并存由读路径"年块优先"自愈, 重跑本函数清掉残留日文件。

    ★ 内存 O(单年): 严禁在外层对整目录 read_all 做校验 — 宽表目录数千文件
    的 dataset 全量读会打爆内存 (2026-07-08 崩机事故)。verify=True 时在
    本函数内逐年位级校验 (写后读回 ↔ 写前 DataFrame), 峰值 = 2×单年。
    返回本次生成/补扫的年块列表。
    """
    d = Path(dir_path)
    day_files = [f for f in list_day_files(d) if f.stem != NAT_DAY]
    if not day_files:
        _cleanup_legacy_consolidated(d)
        return []
    hot_year = day_files[-1].stem[:4]

    by_year: dict[str, list[Path]] = {}
    for f in day_files:
        y = f.stem[:4]
        if y != hot_year:
            by_year.setdefault(y, []).append(f)

    written: list[Path] = []
    for y, files in sorted(by_year.items()):
        year_target = d / f"{y}.parquet"
        if not year_target.exists():
            sub = _read_files(files)
            _atomic_to_parquet(sub, year_target)
            if verify:
                from pandas.testing import assert_frame_equal

                back = pd.read_parquet(year_target)
                assert_frame_equal(back, sub, check_exact=True, check_freq=False)
                del back
            del sub
        elif verify:
            # 中断残留年块: 行数不少于待删日文件合计才允许删 (O(1) metadata)
            import pyarrow.parquet as pq

            n_block = pq.read_metadata(str(year_target)).num_rows
            n_days = sum(pq.read_metadata(str(f)).num_rows for f in files)
            if n_block < n_days:
                raise RuntimeError(
                    f"{year_target} 行数 {n_block} < 同年日文件合计 {n_days}, "
                    f"疑似不完整年块, 拒绝删除日文件 — 请删除该年块后重跑 compact"
                )
        for f in files:
            f.unlink(missing_ok=True)
        written.append(year_target)
    _cleanup_legacy_consolidated(d)
    return written


def _cleanup_legacy_consolidated(d: Path) -> None:
    if not d.is_dir():
        return
    for p in d.iterdir():
        if p.is_file() and _LEGACY_CONSOLIDATED_RE.match(p.name):
            p.unlink(missing_ok=True)


def append_days(
    dir_path: str | Path,
    df: pd.DataFrame,
    *,
    since: str | pd.Timestamp | None = None,
) -> list[Path]:
    """增量落盘: 只写 >= since (默认现有水位) 的日文件, 历史文件零字节变动。

    列漂移规则: 新日文件列 = (现水位文件列 ∪ 新段列) 排序 reindex,
    保证目录内 schema 单调增长。返回实际写入的文件列表。
    """
    d = Path(dir_path)
    parts = split_by_day(df)
    if parts is None:
        raise ValueError("append_days: 无日期轴形态请用 write_day/write_full(snapshot_day=...)")

    wm = watermark(d)
    cutoff = pd.Timestamp(since).normalize() if since is not None else wm
    existing_cols = last_file_columns(d)

    written: list[Path] = []
    for day_str in sorted(parts):
        if day_str == NAT_DAY:
            # 增量段出现 NaT 日期 (上游数据瑕疵): 不追加 — NaT 行永不 PIT 可见,
            # 且哨兵文件重写会触碰"历史"; 留给全量重建处理
            continue
        day_ts = pd.Timestamp(day_str)
        if cutoff is not None and day_ts < cutoff:
            continue
        sub = parts[day_str]
        if existing_cols:
            merged_cols = sorted(set(existing_cols) | set(map(str, sub.columns)))
            if list(sub.columns) != merged_cols:
                sub = sub.reindex(columns=pd.Index(merged_cols, name=sub.columns.name))
        allow = wm is None or day_ts >= cutoff
        written.append(write_day(d, day_str, sub, allow_rewrite=allow))
    return written
