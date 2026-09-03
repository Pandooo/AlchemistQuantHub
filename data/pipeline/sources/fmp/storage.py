"""FMP 年度分区 parquet 存储。"""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import os
from collections.abc import Collection
from pathlib import Path

import numpy as np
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

    def append_jsonl(
        self,
        payload: object,
        dataset: str,
        filename: str,
        *,
        expected_existing_sha256: str | None = None,
    ) -> Path:
        """以单次 O_APPEND 写入追加一条规范 JSONL，绝不覆盖既有账本。"""
        if Path(filename).name != filename or not filename.endswith(".jsonl"):
            raise ValueError(f"非法 JSONL sidecar 文件名: {filename!r}")
        path = self.dataset_dir(dataset) / filename
        encoded = (
            json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            + b"\n"
        )
        flags = os.O_APPEND | os.O_CREAT | os.O_RDWR
        descriptor = os.open(path, flags, 0o640)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            size = os.fstat(descriptor).st_size
            os.lseek(descriptor, 0, os.SEEK_SET)
            existing_bytes = b""
            while len(existing_bytes) < size:
                chunk = os.read(descriptor, min(1024 * 1024, size - len(existing_bytes)))
                if not chunk:
                    break
                existing_bytes += chunk
            if len(existing_bytes) != size:
                raise RuntimeError(
                    f"既有 JSONL 读取长度不一致: expected={size} actual={len(existing_bytes)}"
                )
            if expected_existing_sha256 is not None:
                actual_existing_sha = hashlib.sha256(existing_bytes).hexdigest()
                if actual_existing_sha != expected_existing_sha256:
                    raise RuntimeError(
                        "JSONL 在校验与追加之间发生变化，拒绝并发 last-write-wins: "
                        f"expected={expected_existing_sha256} actual={actual_existing_sha}"
                    )
            if size:
                if existing_bytes[-1:] != b"\n":
                    raise RuntimeError(
                        f"既有 JSONL 末尾缺换行，拒绝向疑似部分写入文件追加: {path}"
                    )
            written = os.write(descriptor, encoded)
            if written != len(encoded):
                raise RuntimeError(
                    f"JSONL 追加发生短写: expected={len(encoded)} actual={written}"
                )
            os.fsync(descriptor)
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)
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

    def get_symbol_last_dates(
        self,
        dataset: str,
        date_col: str,
        symbol_col: str = "symbol",
    ) -> dict[str, str]:
        """一次扫描年度分区，返回逐 symbol 的最新已提交日期。"""
        latest: dict[str, pd.Timestamp] = {}
        for year in self.get_cached_years(dataset):
            path = self.cache_root / dataset / f"{year}.parquet"
            frame = pd.read_parquet(path, columns=[symbol_col, date_col])
            if frame.empty:
                continue
            frame[symbol_col] = frame[symbol_col].astype("string").str.strip().str.upper()
            frame[date_col] = pd.to_datetime(frame[date_col], errors="coerce").dt.normalize()
            frame = frame.dropna(subset=[symbol_col, date_col])
            frame = frame.loc[frame[symbol_col].ne("")]
            for symbol, value in frame.groupby(symbol_col, sort=False)[date_col].max().items():
                key = str(symbol)
                timestamp = pd.Timestamp(value)
                if key not in latest or timestamp > latest[key]:
                    latest[key] = timestamp
        return {
            symbol: timestamp.date().isoformat()
            for symbol, timestamp in sorted(latest.items())
        }

    def get_symbol_stats(
        self,
        dataset: str,
        date_col: str,
        symbol_col: str = "symbol",
        finite_fields: Collection[str] = (),
    ) -> dict[str, dict[str, object]]:
        """从已原子提交的年度分区汇总逐 symbol 行数与有限值日期覆盖。"""
        normalized_finite_fields = tuple(
            dict.fromkeys(
                str(field).strip()
                for field in finite_fields
                if str(field).strip()
            )
        )

        def finite_keys(field: str) -> tuple[str, str, str]:
            suffix = field[:1].upper() + field[1:]
            return (
                f"finite{suffix}Rows",
                f"finite{suffix}MinDate",
                f"finite{suffix}MaxDate",
            )

        stats: dict[str, dict[str, object]] = {}
        for year in self.get_cached_years(dataset):
            path = self.cache_root / dataset / f"{year}.parquet"
            available_columns = set(pq.read_schema(str(path)).names)
            read_columns = list(
                dict.fromkeys(
                    [
                        symbol_col,
                        date_col,
                        *(
                            field
                            for field in normalized_finite_fields
                            if field in available_columns
                        ),
                    ]
                )
            )
            frame = pd.read_parquet(path, columns=read_columns)
            for field in normalized_finite_fields:
                if field not in frame.columns:
                    frame[field] = np.nan
            if frame.empty:
                continue
            frame[symbol_col] = frame[symbol_col].astype("string").str.strip().str.upper()
            frame[date_col] = pd.to_datetime(frame[date_col], errors="coerce").dt.normalize()
            frame = frame.dropna(subset=[symbol_col, date_col])
            frame = frame.loc[frame[symbol_col].ne("")]
            grouped = frame.groupby(symbol_col, sort=False)[date_col].agg(["size", "min", "max"])
            for symbol, row in grouped.iterrows():
                key = str(symbol)
                current = stats.setdefault(
                    key,
                    {"rows": 0, "minDate": None, "maxDate": None},
                )
                for field in normalized_finite_fields:
                    rows_key, min_key, max_key = finite_keys(field)
                    current.setdefault(rows_key, 0)
                    current.setdefault(min_key, None)
                    current.setdefault(max_key, None)
                current["rows"] = int(current["rows"]) + int(row["size"])
                min_date = pd.Timestamp(row["min"])
                max_date = pd.Timestamp(row["max"])
                previous_min = current["minDate"]
                previous_max = current["maxDate"]
                if previous_min is None or min_date < pd.Timestamp(previous_min):
                    current["minDate"] = min_date.date().isoformat()
                if previous_max is None or max_date > pd.Timestamp(previous_max):
                    current["maxDate"] = max_date.date().isoformat()

            for symbol, group in frame.groupby(symbol_col, sort=False):
                current = stats[str(symbol)]
                for field in normalized_finite_fields:
                    rows_key, min_key, max_key = finite_keys(field)
                    numeric = pd.to_numeric(group[field], errors="coerce").astype("float64")
                    finite_dates = group.loc[
                        np.isfinite(numeric.to_numpy()),
                        date_col,
                    ]
                    if finite_dates.empty:
                        continue
                    current[rows_key] = int(current[rows_key]) + int(len(finite_dates))
                    min_date = pd.Timestamp(finite_dates.min())
                    max_date = pd.Timestamp(finite_dates.max())
                    previous_min = current[min_key]
                    previous_max = current[max_key]
                    if previous_min is None or min_date < pd.Timestamp(previous_min):
                        current[min_key] = min_date.date().isoformat()
                    if previous_max is None or max_date > pd.Timestamp(previous_max):
                        current[max_key] = max_date.date().isoformat()
        return dict(sorted(stats.items()))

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
