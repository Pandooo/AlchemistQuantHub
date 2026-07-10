"""time_consistency — raw vs matrix 时间一致性。

校验项:
- raw mtime ≤ matrix mtime
- (TODO) 抽样数值一致 (M2 接 raw 实际加载逻辑后启用)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pandas as pd


@dataclass
class ConsistencyReport:
    matrix_name: str
    is_consistent: bool
    issues: list[str]


def check(
    matrix_name: str,
    matrix_root: str | Path = ".data/matrix",
    raw_paths: Iterable[str | Path] | None = None,
) -> ConsistencyReport:
    """对单个 matrix 做 raw vs matrix 一致性检查.

    当前检查两层:
    - raw 最新 parquet mtime 不应晚于 matrix mtime
    - raw 分区/日期水位不应晚于 matrix index 水位
    """
    from quant_core.matrix import store

    matrix_dir = store.matrix_dir(matrix_root, matrix_name)
    legacy_path = Path(matrix_root) / f"{matrix_name}.parquet"  # 迁移窗口旧单文件
    issues: list[str] = []
    if store.exists(matrix_dir):
        data_files = store.list_data_files(matrix_dir)
        matrix_mtime = max(f.stat().st_mtime for f in data_files)
        matrix_watermark = store.watermark(matrix_dir)  # 日文件 max 文件名 / 年块 footer, O(1)
    elif legacy_path.exists():
        matrix_mtime = legacy_path.stat().st_mtime
        matrix_watermark = _matrix_watermark(legacy_path)
    else:
        return ConsistencyReport(
            matrix_name=matrix_name,
            is_consistent=False,
            issues=[f"matrix {matrix_dir} 不存在"],
        )
    if raw_paths:
        for rp in raw_paths:
            rp_path = Path(rp)
            if not rp_path.exists():
                issues.append(f"raw {rp_path} 不存在")
                continue
            raw_mtime = _latest_mtime(rp_path)
            if raw_mtime is not None and raw_mtime > matrix_mtime:
                issues.append(
                    f"raw {rp_path} mtime > matrix mtime, 需要 update_matrix({matrix_name})"
                )
            raw_watermark = _raw_watermark(rp_path)
            if raw_watermark is not None and matrix_watermark is not None and raw_watermark > matrix_watermark:
                issues.append(
                    f"raw {rp_path} watermark {raw_watermark.date()} > matrix watermark {matrix_watermark.date()}, "
                    f"需要 update_matrix({matrix_name})"
                )
    return ConsistencyReport(
        matrix_name=matrix_name,
        is_consistent=len(issues) == 0,
        issues=issues,
    )


def _latest_mtime(path: Path) -> float | None:
    if path.is_file():
        return path.stat().st_mtime
    files = [p for p in path.rglob("*.parquet") if p.is_file()]
    if not files:
        return path.stat().st_mtime if path.exists() else None
    return max(p.stat().st_mtime for p in files)


def _matrix_watermark(path: Path) -> pd.Timestamp | None:
    try:
        df = pd.read_parquet(path)
    except Exception:  # noqa: BLE001
        return None
    if df.empty:
        return None
    idx = df.index
    if isinstance(idx, pd.MultiIndex):
        # For PIT matrices the freshness watermark is the observable event
        # date, stored as ann_date. biz_date is the data attribution/report
        # period and may intentionally point to a future forecast period.
        level = "ann_date" if "ann_date" in idx.names else ("biz_date" if "biz_date" in idx.names else idx.names[-1])
        idx = idx.get_level_values(level)
    dates = pd.to_datetime(idx, errors="coerce")
    dates = dates[~pd.isna(dates)]
    if len(dates) == 0:
        return None
    return pd.Timestamp(dates.max()).normalize()


def _raw_watermark(path: Path) -> pd.Timestamp | None:
    files = [path] if path.is_file() else sorted(path.rglob("*.parquet"))
    best: pd.Timestamp | None = None
    for file in files:
        candidate = _date_from_partition_name(file)
        if candidate is None:
            candidate = _date_from_parquet_columns(file)
        if candidate is not None and (best is None or candidate > best):
            best = candidate
    return best


def _date_from_partition_name(path: Path) -> pd.Timestamp | None:
    text = path.stem
    if len(text) == 4 and text.isdigit():
        # Bare year partitions (for example 2026.parquet) only identify the
        # storage bucket, not the latest observable trading date in that file.
        # Reading the date columns below avoids false "YYYY-12-31" watermarks.
        return None
    try:
        ts = pd.Timestamp(text)
    except Exception:  # noqa: BLE001
        return None
    return ts.normalize()


def _date_from_parquet_columns(path: Path) -> pd.Timestamp | None:
    try:
        import pyarrow.parquet as pq

        columns = set(pq.read_schema(path).names)
    except Exception:  # noqa: BLE001
        return None
    for col in ("date", "trading_date", "trade_dt", "tradedate", "biz_date", "ann_date", "info_date"):
        if col not in columns:
            continue
        try:
            series = pd.read_parquet(path, columns=[col])[col]
        except Exception:  # noqa: BLE001
            continue
        dates = pd.to_datetime(series, errors="coerce")
        dates = dates[~pd.isna(dates)]
        if len(dates):
            return pd.Timestamp(dates.max()).normalize()
    return None
