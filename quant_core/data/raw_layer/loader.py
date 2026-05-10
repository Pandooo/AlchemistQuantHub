"""RawLoader Protocol + 通用 ParquetPartitionLoader (M1 默认实现)。

接口契约:
- load_partition(spec, partition_key) → DataFrame (单分片加载)
- available_partitions(spec) → list[str] (可用分片列表, 排序)
- load_range(spec, start, end) → DataFrame (拼接日期范围)
- schema(spec) → list[str] (字段名)
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

import pandas as pd

from quant_core.data.raw_layer.spec import RawSpec


class RawLoadError(RuntimeError):
    """raw 加载失败 (路径不存在 / 格式错误 / partition 缺失)。"""


@runtime_checkable
class RawLoader(Protocol):
    """raw 数据加载器 Protocol。各 source (parquet/pkl/csv_gz/Oracle/API) 实现此协议。"""

    backend: str

    def load_partition(self, spec: RawSpec, partition_key: str) -> pd.DataFrame: ...

    def available_partitions(self, spec: RawSpec) -> list[str]: ...

    def load_range(
        self, spec: RawSpec, start: str | None = None, end: str | None = None
    ) -> pd.DataFrame: ...

    def schema(self, spec: RawSpec) -> list[str]: ...


class ParquetPartitionLoader:
    """parquet 按年分片加载器 (90% AAQ raw 数据集的形态)。

    约定:
    - cache_dir/<year>.parquet (主分片)
    - cache_dir/incr.parquet (增量分片, 优先级最高)
    - 所有分片字段必须一致
    """

    backend: str = "parquet"

    def __init__(self, raw_root: str | Path = ".data/raw") -> None:
        self.raw_root = Path(raw_root)

    def _dataset_dir(self, spec: RawSpec) -> Path:
        return spec.absolute_cache_dir(self.raw_root)

    def available_partitions(self, spec: RawSpec) -> list[str]:
        d = self._dataset_dir(spec)
        if not d.exists():
            return []
        names = sorted(p.stem for p in d.glob("*.parquet"))
        return names

    def load_partition(self, spec: RawSpec, partition_key: str) -> pd.DataFrame:
        d = self._dataset_dir(spec)
        path = d / f"{partition_key}.parquet"
        if not path.exists():
            raise RawLoadError(f"partition 不存在: {path}")
        return pd.read_parquet(path)

    def load_range(
        self, spec: RawSpec, start: str | None = None, end: str | None = None
    ) -> pd.DataFrame:
        partitions = self.available_partitions(spec)
        if not partitions:
            raise RawLoadError(f"raw 数据集 {spec.dataset} 无可用分片于 {self._dataset_dir(spec)}")
        frames: list[pd.DataFrame] = []
        for key in partitions:
            df = self.load_partition(spec, key)
            frames.append(df)
        df_all = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        # 去重 (按 unique_key)
        if spec.unique_key and not df_all.empty:
            keys = [k for k in spec.unique_key if k in df_all.columns]
            if keys:
                df_all = df_all.drop_duplicates(subset=keys, keep="last")
        # 按日期切片
        if spec.date_col and spec.date_col in df_all.columns and not df_all.empty:
            if start is not None:
                df_all = df_all[df_all[spec.date_col].astype(str) >= str(start)]
            if end is not None:
                df_all = df_all[df_all[spec.date_col].astype(str) <= str(end)]
        return df_all.reset_index(drop=True)

    def schema(self, spec: RawSpec) -> list[str]:
        partitions = self.available_partitions(spec)
        if not partitions:
            return list(spec.fields or ())
        # 读首个 partition 的 schema (parquet 元数据, 不读全数据)
        path = self._dataset_dir(spec) / f"{partitions[0]}.parquet"
        try:
            import pyarrow.parquet as pq

            return list(pq.read_schema(path).names)
        except Exception:
            df = pd.read_parquet(path).head(1)
            return list(df.columns)

    def latest_partition_mtime(self, spec: RawSpec) -> float | None:
        d = self._dataset_dir(spec)
        if not d.exists():
            return None
        files = list(d.glob("*.parquet"))
        if not files:
            return None
        return max(p.stat().st_mtime for p in files)
