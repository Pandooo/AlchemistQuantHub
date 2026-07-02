"""米筐年度分区 parquet 存储。"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

logger = logging.getLogger(__name__)


class RqStorage:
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

    def save(self, df: pd.DataFrame, dataset: str,
             dedup_keys: list[str] | None = None,
             year: int | None = None,
             filename: str | None = None,
             write_mode: str = "merge") -> int:
        """保存 DataFrame 到 parquet。

        Args:
            write_mode: "merge" 与已有数据合并去重; "replace" 原子覆写
        Returns:
            最终行数
        """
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
        """按日期列年度分区存储。"""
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
        """返回已缓存的年份列表。"""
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
        """返回最新 parquet 中的 max(date)。"""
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
        """获取指定年份的 schema 信息 (不读数据，只读元数据)。"""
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
        """删除指定年份的 parquet 文件。"""
        path = self.cache_root / dataset / f"{year}.parquet"
        if path.exists():
            path.unlink()
            return True
        return False

    def merge_fields_by_key(
        self,
        df: pd.DataFrame,
        dataset: str,
        key_cols: list[str],
        fields: list[str],
        *,
        year: int,
        overwrite: bool = False,
    ) -> int:
        """把指定字段按主键并回年度分区。

        用于大表字段扩展: API 只拉新增字段, 再与已有 parquet 做列级合并,
        避免 `--replace` 把已注册字段全部重拉一遍。
        """
        if df is None or df.empty:
            return 0
        path = self.dataset_dir(dataset) / f"{year}.parquet"
        missing = [col for col in key_cols if col not in df.columns]
        if missing:
            raise ValueError(f"{dataset} {year}: fetched data missing key columns: {missing}")
        present_fields = [field for field in fields if field in df.columns]
        if not present_fields:
            raise ValueError(f"{dataset} {year}: fetched data contains none of requested fields: {fields}")

        incoming = df[key_cols + present_fields].copy()
        for key in key_cols:
            if key in incoming.columns and "date" in key:
                incoming[key] = pd.to_datetime(incoming[key], errors="coerce")
        incoming = incoming.drop_duplicates(subset=key_cols, keep="last")

        if not path.exists():
            return self._write_parquet(incoming, path, key_cols, write_mode="replace")

        existing = pd.read_parquet(path)
        for key in key_cols:
            if key in existing.columns and "date" in key:
                existing[key] = pd.to_datetime(existing[key], errors="coerce")

        fields_to_add = [field for field in present_fields if overwrite or field not in existing.columns]
        if not fields_to_add:
            logger.info("%s %s: requested fields already exist, skipped: %s", dataset, year, present_fields)
            return len(existing)

        incoming = incoming[key_cols + fields_to_add]
        merged = existing.merge(incoming, on=key_cols, how="outer", suffixes=("", "__new"))
        for field in fields_to_add:
            new_col = f"{field}__new"
            if new_col not in merged.columns:
                continue
            if field in existing.columns and overwrite:
                merged[field] = merged[new_col].combine_first(merged[field])
                merged = merged.drop(columns=[new_col])
            else:
                merged = merged.rename(columns={new_col: field})
        return self._write_parquet(merged, path, key_cols, write_mode="replace")

    def merge_wide_columns_by_date(
        self,
        df: pd.DataFrame,
        dataset: str,
        columns: list[str],
        *,
        year: int,
        date_col: str = "date",
        overwrite: bool = False,
    ) -> int:
        """把宽表缺失列按日期并回年度分区。

        适用于 RQData 风险模型这类 `date + order_book_id columns` 形态。
        只补请求列；API 未返回的请求列会以 NaN 补齐，使年度 parquet schema 对齐。
        """
        requested = sorted(dict.fromkeys(col for col in columns if col and col != date_col))
        if not requested:
            return 0

        path = self.dataset_dir(dataset) / f"{year}.parquet"
        existing = pd.DataFrame()
        if path.exists():
            existing = pd.read_parquet(path)
            if date_col not in existing.columns:
                raise ValueError(f"{dataset} {year}: existing data missing date column: {date_col}")
            existing[date_col] = pd.to_datetime(existing[date_col], errors="coerce")

        if df is None or df.empty:
            incoming = pd.DataFrame(columns=[date_col, *requested])
        else:
            if date_col not in df.columns:
                raise ValueError(f"{dataset} {year}: fetched data missing date column: {date_col}")
            keep_cols = [date_col, *[col for col in requested if col in df.columns]]
            incoming = df[keep_cols].copy()
            incoming[date_col] = pd.to_datetime(incoming[date_col], errors="coerce")
            incoming = incoming.dropna(subset=[date_col])
            incoming = incoming.drop_duplicates(subset=[date_col], keep="last")
            missing_incoming = [col for col in requested if col not in incoming.columns]
            if missing_incoming:
                incoming = pd.concat(
                    [
                        incoming,
                        pd.DataFrame(float("nan"), index=incoming.index, columns=missing_incoming),
                    ],
                    axis=1,
                )

        existing_cols = set(existing.columns)
        cols_to_merge = [col for col in requested if overwrite or col not in existing_cols]
        if not cols_to_merge:
            logger.info("%s %s: requested wide columns already exist, skipped", dataset, year)
            return len(existing)

        if existing.empty:
            if incoming.empty:
                return 0
            merged = incoming[[date_col, *cols_to_merge]].copy()
        elif incoming.empty:
            merged = existing.copy()
            cols_to_add = [col for col in cols_to_merge if overwrite or col not in merged.columns]
            if cols_to_add:
                merged = pd.concat(
                    [
                        merged,
                        pd.DataFrame(float("nan"), index=merged.index, columns=cols_to_add),
                    ],
                    axis=1,
                )
        else:
            incoming = incoming[[date_col, *cols_to_merge]]
            merged = existing.merge(incoming, on=date_col, how="outer", suffixes=("", "__new"))
            for col in cols_to_merge:
                new_col = f"{col}__new"
                if new_col not in merged.columns:
                    if col not in merged.columns:
                        merged[col] = float("nan")
                    continue
                if col in existing_cols and overwrite:
                    merged[col] = merged[new_col].combine_first(merged[col])
                    merged = merged.drop(columns=[new_col])
                else:
                    merged = merged.rename(columns={new_col: col})

        ordered_cols = [date_col, *sorted(col for col in merged.columns if col != date_col)]
        merged = merged[ordered_cols]
        return self._write_parquet(merged, path, [date_col], write_mode="replace")

    def verify_dataset(self, dataset: str, *, allow_schema_drift: bool = False) -> dict:
        """检查数据集完整性: 文件可读性 + schema 一致性。"""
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
        """返回数据集缓存统计。"""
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
        """写入 parquet。

        merge 模式: 读已有 → concat → dedup → 写回
        replace 模式: 原子写入 (tmp→rename)，不读已有
        """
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
