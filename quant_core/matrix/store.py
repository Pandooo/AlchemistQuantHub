"""matrix 目录式单日存储 — 目录布局的唯一知识层。

物理布局 (2026-07 存储改造):

    .data/matrix/<matrix_name>/           # 目录 = 一个 matrix
        2010-01-04.parquet                # 一个可见日 (ann_date) 一个文件, 物理不可变
        ...
        2026-07-06.parquet                # 水位 = max(文件名), O(1)
    .data/matrix/<matrix_name>.md         # 与目录同级

切分轴规则 (split_by_day):
  - 双 index MultiIndex(ann_date, biz_date) → 按 ann_date (normalize) 切;
    财务类单 ann_date 挂多 biz_date → 一个文件多行, 自洽。
  - 单 DatetimeIndex (OTTV 分钟 / OOTV) → 按 index.normalize() 切。
  - 无日期轴 (OV 单行快照) → 不可切, write_full 以 snapshot_day (默认今日) 落单文件;
    目录保留历史快照, 读取默认取最新。

不变式:
  - sorted(day_files) 逐文件读回 concat == 旧单文件 sort_index() 位级等价 (float32)。
  - 目录内 `_` / `.` 开头的文件读路径一律忽略 (预留扩展位)。
  - 日文件名必须是合法 YYYY-MM-DD, 写入时强制校验。
  - 增量写 schema 单调增长: 新日文件列 = (现水位文件列 ∪ 新段列), 老文件永不改;
    读回以末文件 schema 做 arrow schema-evolution 补 NaN。

本模块之外的代码不允许自行拼 matrix 物理路径或 glob 日文件;
adapter/builder/handlers/updater/auditor/scanner 一律经此处 (或经 MatrixAdapter)。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

DAY_FILE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.parquet$")

#: NaT 哨兵日文件名: index 日期层为 NaT 的行 (上游数据瑕疵) 的保真落位。
#: 排序恒在最前; watermark 忽略它; PIT 精确过滤 (ann_date<=T) 对 NaT 恒 False,
#: 消费语义与旧单文件一致 (sort_index 后 NaT 行在尾部)。
NAT_DAY = "0000-00-00"

#: write_full 的构建暂存目录后缀 (原子替换用); 迁移脚本另用 __migrating__
BUILDING_SUFFIX = ".__building__"

#: 目录级合并读缓存 (`_` 前缀 → 不参与日文件语义)。事实源永远是日文件;
#: 缓存文件名内嵌覆盖水位, 读路径 = 缓存 + (水位, T] 尾部日文件 concat。
#: 宽表 matrix (数千列 × 数千日文件) 逐文件读有 ~26x 退化, 缓存恢复到单文件量级。
CONSOLIDATED_RE = re.compile(r"^_consolidated_(\d{4}-\d{2}-\d{2})\.parquet$")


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


def list_day_files(dir_path: str | Path) -> list[Path]:
    """目录内合法日文件, 按文件名 (即 ann_date) 升序。"""
    d = Path(dir_path)
    if not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if p.is_file() and is_day_file(p))


def exists(dir_path: str | Path) -> bool:
    """目录存在且至少含一个合法日文件。"""
    return bool(list_day_files(dir_path))


def watermark(dir_path: str | Path) -> pd.Timestamp | None:
    """matrix 水位 = max(日文件名), O(1) 目录扫描, 不读数据。NaT 哨兵文件不计。"""
    files = [f for f in list_day_files(dir_path) if f.stem != NAT_DAY]
    if not files:
        return None
    return pd.Timestamp(files[-1].stem)


def list_matrices(root: str | Path) -> list[str]:
    """root 下所有目录式 matrix 名 (含至少一个日文件的子目录)。"""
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


def consolidated_file(dir_path: str | Path) -> tuple[Path, str] | None:
    """现存合并缓存 (路径, 覆盖水位 YYYY-MM-DD); 多个时取覆盖最新的。"""
    d = Path(dir_path)
    if not d.is_dir():
        return None
    best: tuple[Path, str] | None = None
    for p in d.iterdir():
        m = CONSOLIDATED_RE.match(p.name)
        if m and (best is None or m.group(1) > best[1]):
            best = (p, m.group(1))
    return best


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
    """按序读日文件并 concat, 以末文件 schema 做 schema-evolution (老文件缺列补 NaN)。

    返回 DataFrame 保持 pandas index (含 MultiIndex) 恢复, 行按文件序 (即
    ann_date 升序), 列 sort_index(axis=1) 确保确定性。
    """
    import pyarrow.dataset as pds
    import pyarrow.parquet as pq

    if not files:
        raise FileNotFoundError("matrix 目录内无日文件")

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
    """整 matrix 读回 (合并缓存 + 尾部日文件; 无缓存时全部日文件 concat)。"""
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


def _read_range(
    dir_path: str | Path,
    lo: str | None,
    hi: str | None,
    columns: list[str] | None,
) -> pd.DataFrame:
    """按文件名闭区间 [lo, hi] 读, 优先走合并缓存 + 尾部日文件。

    缓存路径与纯日文件路径结果等价 (缓存由 write_full/compact 从日文件派生);
    缓存损坏/缺失时静默回退纯日文件读。
    """
    d = Path(dir_path)
    all_files = list_day_files(d)
    files = all_files
    if lo is not None:
        files = [f for f in files if f.stem >= lo]
    if hi is not None:
        files = [f for f in files if f.stem <= hi]

    cons = consolidated_file(d)
    if cons is None or not files:
        return _read_filtered(all_files, files, columns)
    cpath, cupto = cons
    if lo is not None and lo > cupto:
        return _read_filtered(all_files, files, columns)

    try:
        base = pd.read_parquet(cpath, columns=columns)
    except Exception:
        return _read_filtered(all_files, files, columns)

    if lo is not None or hi is not None:
        days = _axis_days(base)
        mask = None
        if lo is not None:
            mask = days >= pd.Timestamp(lo)  # NaT → False, 与文件名路径 (NAT_DAY < lo) 一致
        if hi is not None:
            m2 = (days <= pd.Timestamp(hi)) | days.isna()  # NaT 保留, 与 NAT_DAY <= hi 一致
            mask = m2 if mask is None else (mask & m2)
        base = base[mask]

    tail_files = [f for f in files if f.stem > cupto]
    if tail_files:
        tail = _read_files(tail_files, columns=columns)
        if not base.columns.equals(tail.columns):
            # schema 单调增长: 尾部列 ⊇ 缓存列; 新列补 NaN 并保持尾部 dtype
            base = base.reindex(columns=tail.columns).astype(tail.dtypes.to_dict())
        base = pd.concat([base, tail])
    base = base.sort_index()
    try:
        if not base.columns.is_monotonic_increasing:
            base = base.sort_index(axis=1)
    except TypeError:
        pass
    return base


def read_upto(
    dir_path: str | Path,
    day: str | pd.Timestamp,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """读文件名 <= day 的日文件 (PIT 截断预过滤; 精确 ann_date<=T 过滤由调用方保留)。"""
    cutoff = pd.Timestamp(day).normalize().strftime("%Y-%m-%d")
    return _read_range(dir_path, None, cutoff, columns)


def read_between(
    dir_path: str | Path,
    start_day: str | pd.Timestamp | None,
    end_day: str | pd.Timestamp | None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """读文件名在 [start_day, end_day] 内的日文件。

    ★ 仅对「文件名轴 == 消费过滤轴」的形态安全 (单 DatetimeIndex / dense 行情
    ann==biz)。双 index matrix 的 start/end 作用于 biz_date, 一致预期类
    biz_date > ann_date, 调用方禁止用本函数做 start/end 预过滤。
    """
    lo = pd.Timestamp(start_day).normalize().strftime("%Y-%m-%d") if start_day is not None else None
    hi = pd.Timestamp(end_day).normalize().strftime("%Y-%m-%d") if end_day is not None else None
    return _read_range(dir_path, lo, hi, columns)


def last_file_schema(dir_path: str | Path):
    """末日文件 parquet schema (列裁剪 / 列漂移合并用)。"""
    import pyarrow.parquet as pq

    files = list_day_files(dir_path)
    if not files:
        return None
    return pq.read_schema(files[-1])


def last_file_columns(dir_path: str | Path) -> list[str]:
    """末日文件的数据列 (剔除 index 列), 即当前 symbol 宇宙。"""
    schema = last_file_schema(dir_path)
    if schema is None:
        return []
    index_cols = set(_index_columns_from_schema(schema))
    return [c for c in schema.names if c not in index_cols]


def index_nlevels(dir_path: str | Path) -> int | None:
    """从末日文件 schema 判断 index 层数 (不读数据)。

    2 = 双 index (ann_date, biz_date) → 文件名轴是 ann_date, T 截断可安全
    做文件名预过滤; 1 = 单 DatetimeIndex; None = 无日文件。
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
        if df.index.nlevels != 2:
            raise ValueError(f"split_by_day: 仅支持 2-level MultiIndex, 收到 {df.index.nlevels}")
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
    fd, tmp_name = tempfile.mkstemp(
        prefix=f"._tmp_{target.stem}_", suffix=".parquet", dir=target.parent
    )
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
        if df.index.nlevels != 2:
            raise ValueError(f"write_full: 仅支持 2-level MultiIndex, 收到 {df.index.nlevels}")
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
    return [(str(u), int(s), int(e - s)) for u, s, e in zip(uniq, starts, ends)]


def write_full(
    dir_path: str | Path,
    df: pd.DataFrame,
    *,
    snapshot_day: str | pd.Timestamp | None = None,
) -> Path:
    """全量落盘: 按日切文件写 <name>.__building__/ → 原子替换旧目录。

    宽表性能: 一次 pandas→arrow 转换后按行 slice 写各日文件 (避免逐日
    to_parquet 的重复转换开销), 并顺带落 `_consolidated_<水位>.parquet`
    合并读缓存 (事实源仍是日文件)。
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
                _validate_day(day_str)

            def _write_one(run: tuple[str, int, int]) -> None:
                day_str, start, n = run
                pq.write_table(table.slice(start, n), building / f"{day_str}.parquet")

            # pq.write_table 释放 GIL; 宽 schema 的 footer 序列化是主开销,
            # 线程并行写近线性加速 (6400 日文件 ~450s → 分钟级)
            with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as pool:
                list(pool.map(_write_one, runs))
            real_days = [r[0] for r in runs if r[0] != NAT_DAY]
            if len(runs) > 1 and real_days:
                # 缓存水位名 = 非 NaT 最大日 (NAT_DAY 哨兵不能当水位, 否则全部
                # 日文件都被读路径误当"尾部"造成双读)
                pq.write_table(table, building / f"_consolidated_{max(real_days)}.parquet")
    except Exception:
        shutil.rmtree(building, ignore_errors=True)
        raise

    if target.exists():
        shutil.rmtree(target)
    os.replace(building, target)
    return target


def compact(dir_path: str | Path) -> Path | None:
    """重建合并读缓存: read_all → 写 _consolidated_<水位>.parquet → 删旧缓存。

    增量 append 一段时间后调用 (如每周/每次批量更新收尾), 把尾部日文件
    合并进缓存, 恢复单文件级读性能。日文件 (事实源) 零变动。
    """
    d = Path(dir_path)
    wm = watermark(d)
    if wm is None:
        return None
    old = consolidated_file(d)
    wm_str = wm.strftime("%Y-%m-%d")
    if old is not None and old[1] >= wm_str:
        return old[0]
    df = read_all(d)
    target = d / f"_consolidated_{wm_str}.parquet"
    _atomic_to_parquet(df, target)
    if old is not None and old[0] != target:
        old[0].unlink(missing_ok=True)
    return target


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
        allow = wm is None or day_ts >= wm
        written.append(write_day(d, day_str, sub, allow_rewrite=allow))
    return written
