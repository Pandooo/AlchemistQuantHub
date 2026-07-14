"""FMP 年度分区 parquet 存储。"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

logger = logging.getLogger(__name__)


class FmpStorage:
    """年度分区 parquet 存储。

    存储结构:
      {cache_root}/{dataset}/{year}.parquet      — 按年分区
      {cache_root}/{dataset}/snapshot.parquet     — 快照型
      {cache_root}/{dataset}/data.parquet         — 无日期列

    write_mode:
      "merge"   — 读已有 → concat → dedup → 写回 (增量安全)
      "replace" — 原子写入 (tmp→rename)，不读已有 (字段扩展/schema 修正)
    """

    def __init__(self, cache_root: Path):
        self.cache_root = cache_root

    def dataset_dir(self, dataset: str) -> Path:
        d = self.cache_root / dataset
        d.mkdir(parents=True, exist_ok=True)
        return d

    def save_json(self, payload: object, dataset: str, filename: str) -> Path:
        """以 UTF-8 原子写入数据集 sidecar JSON。"""
        if Path(filename).name != filename or not filename.endswith(".json"):
            raise ValueError(f"非法 JSON sidecar 文件名: {filename!r}")
        path = self.dataset_dir(dataset) / filename
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        tmp.replace(path)
        return path

    def save(self, df: pd.DataFrame, dataset: str,
             dedup_keys: list[str] | None = None,
             year: int | None = None,
             filename: str | None = None,
             write_mode: str = "merge") -> int:
        if df is None or df.empty:
            return 0

        if filename:
            path = self.dataset_dir(dataset) / filename
        elif year is not None:
            path = self.dataset_dir(dataset) / f"{year}.parquet"
        else:
            path = self.dataset_dir(dataset) / "data.parquet"

        return self._write_parquet(df, path, dedup_keys, write_mode)

    def save_by_year(self, df: pd.DataFrame, dataset: str,
                     date_col: str, dedup_keys: list[str] | None = None,
                     write_mode: str = "merge") -> int:
        if df is None or df.empty:
            return 0

        if date_col not in df.columns:
            return self.save(df, dataset, dedup_keys, write_mode=write_mode)

        df[date_col] = pd.to_datetime(df[date_col])
        total = 0
        for year, group in df.groupby(df[date_col].dt.year):
            total += self.save(group, dataset, dedup_keys, year=int(year), write_mode=write_mode)
        return total

    def get_cached_years(self, dataset: str) -> list[int]:
        d = self.cache_root / dataset
        if not d.exists():
            return []
        years = []
        for f in d.glob("*.parquet"):
            try:
                y = int(f.stem)
                years.append(y)
            except ValueError:
                pass
        return sorted(years)

    def get_last_date(self, dataset: str, date_col: str) -> str | None:
        years = self.get_cached_years(dataset)
        if years:
            latest_file = self.cache_root / dataset / f"{years[-1]}.parquet"
        else:
            latest_file = self.cache_root / dataset / "data.parquet"
        if not latest_file.exists():
            return None
        try:
            df = pd.read_parquet(latest_file, columns=[date_col])
            if df.empty:
                return None
            return str(pd.to_datetime(df[date_col]).max().date())
        except Exception:
            return None

    def get_schema_info(self, dataset: str, year: int) -> dict | None:
        path = self.cache_root / dataset / f"{year}.parquet"
        if not path.exists():
            return None
        try:
            schema = pq.read_schema(str(path))
            cols = sorted(schema.names)
            col_hash = hashlib.sha256(",".join(cols).encode()).hexdigest()[:8]
            return {"col_count": len(cols), "col_hash": col_hash, "columns": cols}
        except Exception:
            return None

    def delete_year(self, dataset: str, year: int) -> bool:
        path = self.cache_root / dataset / f"{year}.parquet"
        if path.exists():
            path.unlink()
            return True
        return False

    def verify_dataset(self, dataset: str, *, allow_schema_drift: bool = False) -> dict:
        d = self.cache_root / dataset
        if not d.exists():
            return {"exists": False}

        files = sorted(d.glob("*.parquet"))
        corrupt = []
        schemas = {}

        for f in files:
            try:
                schema = pq.read_schema(str(f))
                year_key = f.stem
                schemas[year_key] = len(schema.names)
            except Exception as e:
                corrupt.append({"file": f.name, "error": str(e)})

        col_counts = set(schemas.values())
        inconsistent = (not allow_schema_drift) and len(col_counts) > 1

        return {
            "exists": True,
            "files": len(files),
            "corrupt": corrupt,
            "schemas": schemas,
            "inconsistent": inconsistent,
            "schema_drift_allowed": allow_schema_drift,
            "col_counts": dict(sorted(schemas.items())) if inconsistent else None,
        }

    def status(self, dataset: str) -> dict:
        d = self.cache_root / dataset
        if not d.exists():
            return {"exists": False}

        files = list(d.glob("*.parquet"))
        if not files:
            return {"exists": True, "files": 0, "rows": 0, "size_mb": 0}

        total_rows = 0
        total_size = 0
        for f in files:
            try:
                meta = pq.read_metadata(str(f))
                total_rows += meta.num_rows
            except Exception:
                pass
            total_size += f.stat().st_size

        years = self.get_cached_years(dataset)
        return {
            "exists": True,
            "files": len(files),
            "rows": total_rows,
            "size_mb": round(total_size / 1024 / 1024, 2),
            "years": years if years else None,
        }

    def _write_parquet(self, df: pd.DataFrame, path: Path,
                       dedup_keys: list[str] | None = None,
                       write_mode: str = "merge") -> int:
        if df.empty:
            return 0

        if path.exists() and write_mode == "merge":
            try:
                existing = pd.read_parquet(path)
                if set(existing.columns) != set(df.columns):
                    logger.warning(
                        "Schema 变化 %s: %d→%d 列, merge 取并集",
                        path.name, len(existing.columns), len(df.columns))
                df = pd.concat([existing, df], ignore_index=True)
            except Exception as e:
                backup = path.with_suffix(".corrupt")
                logger.error("损坏文件 %s: %s → 备份为 %s", path, e, backup.name)
                try:
                    path.rename(backup)
                except OSError:
                    pass

        if dedup_keys and all(k in df.columns for k in dedup_keys):
            df = df.drop_duplicates(subset=dedup_keys, keep="last")

        sort_cols = [c for c in (dedup_keys or df.columns[:2].tolist()) if c in df.columns]
        if sort_cols:
            df = df.sort_values(by=sort_cols)

        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        table = pa.Table.from_pandas(df, preserve_index=False)
        pq.write_table(table, str(tmp), compression="snappy")
        tmp.replace(path)
        return len(df)
