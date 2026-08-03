"""Smartag 新闻舆情 CSV → RiceQuant raw 事件日志。

供应商文件中的 A/U/D 是历史事件，不在 raw 层折叠为终态。重复文件通过
``source_file_sha256 + source_row_number`` 幂等去重；业务主键仅作为后续
PIT 状态回放依据。
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import re
import shutil
import tarfile
import tempfile
import zipfile
from collections.abc import Iterable
from io import TextIOWrapper
from pathlib import Path, PurePosixPath
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import yaml

from data.pipeline.sources.ricequant.storage import RqStorage

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
_CONFIG_PATH = Path(__file__).resolve().with_name("config.yaml")
_DEFAULT_RAW_ROOT = _PROJECT_ROOT / ".data" / "raw" / "ricequant"
_PROVENANCE_FIELDS = (
    "capture_ts",
    "source_file_name",
    "source_path_rel",
    "source_file_sha256",
    "source_row_number",
)
_CATALOG_START = "<!-- SMARTAG_CATALOG_START -->"
_CATALOG_END = "<!-- SMARTAG_CATALOG_END -->"
_FIELD_START = "<!-- SMARTAG_FIELDS_START -->"
_FIELD_END = "<!-- SMARTAG_FIELDS_END -->"


def load_smartag_config(path: Path = _CONFIG_PATH) -> dict[str, Any]:
    """读取 RiceQuant 配置中的 Smartag 独立文件交付合同。"""
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    config = payload.get("smartag")
    if not isinstance(config, dict) or not config.get("tables"):
        raise ValueError(f"{path}: 缺少 smartag.tables 配置")
    return config


def normalize_column(name: str) -> str:
    """camelCase/PascalCase/空格字段统一为 snake_case。"""
    value = str(name).strip().replace("\ufeff", "")
    value = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", value)
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", value)
    value = re.sub(r"[^0-9A-Za-z_]+", "_", value)
    return re.sub(r"_+", "_", value).strip("_").lower()


def _sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _is_tar_archive(path: Path) -> bool:
    name = path.name.lower()
    return name.endswith((".tar", ".tar.gz", ".tgz"))


def _open_text(path: Path):
    if path.name.lower().endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8-sig", newline="")
    return path.open("r", encoding="utf-8-sig", newline="")


def _detect_delimiter(path: Path, allowed: Iterable[str]) -> str:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            members = [
                info
                for info in archive.infolist()
                if not info.is_dir()
                and info.filename.lower().endswith((".csv", ".txt"))
            ]
            if len(members) != 1:
                raise ValueError(
                    f"Smartag ZIP 必须且只能含一个 CSV/TXT: {path}"
                )
            with archive.open(members[0]) as binary:
                with TextIOWrapper(binary, encoding="utf-8-sig", newline="") as handle:
                    header = handle.readline()
    else:
        with _open_text(path) as handle:
            header = handle.readline()
    candidates = list(allowed)
    if not candidates:
        raise ValueError("Smartag delimiters 配置不能为空")
    return max(candidates, key=header.count)


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def _align_arrow_table(
    table: pa.Table,
    schema: pa.Schema,
) -> pa.Table:
    """把 row-group 对齐到统一 schema，允许后续交付增加可选字段。"""

    arrays = []
    for field in schema:
        if field.name not in table.column_names:
            arrays.append(pa.nulls(table.num_rows, type=field.type))
            continue
        column = table[field.name]
        if not column.type.equals(field.type):
            column = pc.cast(column, field.type, safe=False)
        arrays.append(column)
    return pa.Table.from_arrays(arrays, schema=schema)


def _merge_event_parquet(
    incoming: Path,
    target: Path,
    *,
    source_file_sha256: str,
    batch_size: int,
) -> None:
    """row-group 流式替换同源文件事件并原子提交年度 parquet。"""

    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        os.replace(incoming, target)
        return

    existing_file = pq.ParquetFile(target)
    incoming_file = pq.ParquetFile(incoming)
    existing_hashes: set[str] = set()
    for batch in existing_file.iter_batches(
        columns=["source_file_sha256"],
        batch_size=batch_size,
    ):
        existing_hashes.update(
            value
            for value in batch.column(0).to_pylist()
            if value is not None
        )
        if existing_hashes - {source_file_sha256}:
            break
    if existing_hashes == {source_file_sha256}:
        os.replace(incoming, target)
        return

    schema = pa.unify_schemas(
        [existing_file.schema_arrow, incoming_file.schema_arrow],
        promote_options="permissive",
    ).remove_metadata()
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.unlink(missing_ok=True)
    writer = pq.ParquetWriter(
        tmp,
        schema,
        compression="snappy",
    )
    try:
        for batch in existing_file.iter_batches(batch_size=batch_size):
            table = pa.Table.from_batches([batch])
            if "source_file_sha256" not in table.column_names:
                raise ValueError(f"{target}: 缺 source_file_sha256")
            keep = pc.not_equal(
                table["source_file_sha256"],
                pa.scalar(source_file_sha256),
            )
            table = table.filter(keep)
            if table.num_rows:
                writer.write_table(_align_arrow_table(table, schema))
        for batch in incoming_file.iter_batches(batch_size=batch_size):
            table = pa.Table.from_batches([batch])
            writer.write_table(_align_arrow_table(table, schema))
    except BaseException:
        writer.close()
        tmp.unlink(missing_ok=True)
        raise
    else:
        writer.close()
        os.replace(tmp, target)
        incoming.unlink(missing_ok=True)


def _replace_marked_section(text: str, start: str, end: str, body: str) -> str:
    section = f"{start}\n{body.rstrip()}\n{end}"
    if start in text and end in text:
        prefix, remainder = text.split(start, 1)
        _, suffix = remainder.split(end, 1)
        return f"{prefix.rstrip()}\n\n{section}{suffix}"
    return f"{text.rstrip()}\n\n{section}\n"


class SmartagImporter:
    """config-first Smartag raw 导入器。"""

    def __init__(
        self,
        config: dict[str, Any],
        *,
        raw_root: Path = _DEFAULT_RAW_ROOT,
        chunk_size: int = 100_000,
    ) -> None:
        self.config = config
        self.raw_root = Path(raw_root)
        self.dataset_root = str(config["dataset_root"])
        self.tables: dict[str, dict[str, Any]] = dict(config["tables"])
        self.chunk_size = int(chunk_size)
        if self.chunk_size <= 0:
            raise ValueError("chunk_size 必须为正整数")
        self.storage = RqStorage(self.raw_root)

    @property
    def group_root(self) -> Path:
        return self.raw_root / self.dataset_root

    @property
    def manifest_root(self) -> Path:
        return self.group_root / "_manifests"

    def discover(self, input_dir: Path) -> tuple[list[tuple[str, Path]], list[Path]]:
        """按文件名前缀识别表；返回已识别文件和未知 CSV。"""
        input_dir = Path(input_dir).resolve()
        if not input_dir.is_dir():
            raise FileNotFoundError(f"Smartag 输入目录不存在: {input_dir}")
        recognized: list[tuple[str, Path]] = []
        unknown: list[Path] = []
        suffixes = (".csv", ".csv.gz", ".txt", ".txt.gz", ".zip")
        for path in sorted(p for p in input_dir.rglob("*") if p.is_file()):
            lower_name = path.name.lower()
            if not lower_name.endswith(suffixes):
                continue
            table = self._table_from_name(lower_name)
            if table is None:
                unknown.append(path)
            else:
                recognized.append((table, path))
        return recognized, unknown

    def _table_from_name(self, file_name: str) -> str | None:
        for table in sorted(self.tables, key=len, reverse=True):
            if re.match(rf"^{re.escape(table)}(?:[_.-]|$)", file_name):
                return table
        return None

    def initialize_structure(self) -> None:
        """创建全部表目录、Obsidian 文档和 raw_registry 声明。"""
        self.group_root.mkdir(parents=True, exist_ok=True)
        self.manifest_root.mkdir(parents=True, exist_ok=True)
        self._write_catalog_docs()
        for table, spec in sorted(self.tables.items()):
            (self.group_root / table).mkdir(parents=True, exist_ok=True)
            self._write_table_readme(table, spec)
            self._register_table(table, spec)

    def import_directory(
        self,
        input_dir: Path,
        *,
        tables: set[str] | None = None,
        capture_ts: str | None = None,
        dry_run: bool = False,
        force: bool = False,
        strict_unknown: bool = False,
    ) -> dict[str, Any]:
        """校验并导入目录中的 Smartag CSV。"""
        input_dir = Path(input_dir).resolve()
        recognized, unknown = self.discover(input_dir)
        if tables:
            invalid = sorted(tables - set(self.tables))
            if invalid:
                raise ValueError(f"未知 Smartag table: {invalid}")
            recognized = [item for item in recognized if item[0] in tables]
        if strict_unknown and unknown:
            rel = [str(path.relative_to(input_dir)) for path in unknown]
            raise ValueError(f"存在未识别 CSV: {rel}")
        if not dry_run:
            self.initialize_structure()

        run_capture_ts = (
            pd.Timestamp(capture_ts).tz_convert("UTC")
            if capture_ts and pd.Timestamp(capture_ts).tzinfo
            else pd.Timestamp(capture_ts, tz="UTC")
            if capture_ts
            else pd.Timestamp.now(tz="UTC")
        )
        results = []
        for table, path in recognized:
            results.append(
                self.import_file(
                    table,
                    path,
                    input_root=input_dir,
                    capture_ts=run_capture_ts,
                    dry_run=dry_run,
                    force=force,
                )
            )
        rows_by_table: dict[str, int] = {}
        files_by_table: dict[str, int] = {}
        for item in results:
            table = str(item["table"])
            rows_by_table[table] = rows_by_table.get(table, 0) + int(item["rows"])
            files_by_table[table] = files_by_table.get(table, 0) + 1
        main_table = str(self.config.get("main_table", "news_info"))
        label_tables = set(self.config.get("label_tables", ()))
        dictionary_tables = set(self.config.get("dictionary_tables", ()))
        data_counts = {
            "news_info_files": files_by_table.get(main_table, 0),
            "news_info_rows": rows_by_table.get(main_table, 0),
            "label_files": sum(files_by_table.get(table, 0) for table in label_tables),
            "label_rows": sum(rows_by_table.get(table, 0) for table in label_tables),
            "dictionary_files": sum(
                files_by_table.get(table, 0) for table in dictionary_tables
            ),
            "dictionary_rows": sum(rows_by_table.get(table, 0) for table in dictionary_tables),
        }
        data_counts["news_payload_ready"] = data_counts["news_info_files"] > 0
        if not dry_run:
            self._write_catalog_docs()
        return {
            "dataset_root": self.dataset_root,
            "dry_run": dry_run,
            "recognized_files": len(recognized),
            "unknown_files": [str(path.relative_to(input_dir)) for path in unknown],
            "data_counts": data_counts,
            "results": results,
        }

    def import_tar_directory(
        self,
        input_dir: Path,
        *,
        tables: set[str] | None = None,
        capture_ts: str | None = None,
        dry_run: bool = False,
        force: bool = False,
        strict_unknown: bool = False,
    ) -> dict[str, Any]:
        """逐月解包 TAR 内嵌 ZIP，并复用事件日志导入合同。

        每次只在临时目录落一个月的内嵌 ZIP，导入完成即删除，避免把整批
        Smartag 交付同时解压造成磁盘和内存膨胀。raw 血缘保存为
        ``outer.tar/inner/path.zip``，不会记录临时目录绝对路径。
        """

        input_dir = Path(input_dir).resolve()
        if not input_dir.is_dir():
            raise FileNotFoundError(f"Smartag TAR 输入目录不存在: {input_dir}")
        if tables:
            invalid = sorted(tables - set(self.tables))
            if invalid:
                raise ValueError(f"未知 Smartag table: {invalid}")
        archives = sorted(
            path
            for path in input_dir.rglob("*")
            if path.is_file() and _is_tar_archive(path)
        )
        if not archives:
            raise FileNotFoundError(f"未发现 Smartag TAR 月包: {input_dir}")

        run_capture_ts = (
            pd.Timestamp(capture_ts).tz_convert("UTC")
            if capture_ts and pd.Timestamp(capture_ts).tzinfo
            else pd.Timestamp(capture_ts, tz="UTC")
            if capture_ts
            else pd.Timestamp.now(tz="UTC")
        )
        results: list[dict[str, Any]] = []
        unknown_files: list[str] = []
        recognized_archives = 0

        for archive_path in archives:
            archive_rel = archive_path.relative_to(input_dir)
            with tempfile.TemporaryDirectory(prefix="aqh-smartag-") as temp_name:
                temp_root = Path(temp_name)
                archive_extract_root = temp_root.joinpath(*archive_rel.parts)
                extracted_tables: set[str] = set()
                archive_unknown: list[str] = []
                with tarfile.open(archive_path, mode="r:*") as archive:
                    for member in archive.getmembers():
                        if not member.isfile() or not member.name.lower().endswith(
                            ".zip"
                        ):
                            continue
                        member_path = PurePosixPath(member.name)
                        if member_path.is_absolute() or ".." in member_path.parts:
                            raise ValueError(
                                f"Smartag TAR 含不安全成员路径: "
                                f"{archive_rel}!{member.name}"
                            )
                        table = self._table_from_name(member_path.name.lower())
                        source_ref = f"{archive_rel.as_posix()}!{member.name}"
                        if table is None:
                            archive_unknown.append(source_ref)
                            continue
                        if tables and table not in tables:
                            continue
                        if table in extracted_tables:
                            raise ValueError(
                                f"Smartag TAR 同一表出现多个 ZIP: "
                                f"{archive_rel} table={table}"
                            )
                        extracted_tables.add(table)
                        target = archive_extract_root.joinpath(*member_path.parts)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        source = archive.extractfile(member)
                        if source is None:
                            raise ValueError(
                                f"Smartag TAR 成员不可读: {source_ref}"
                            )
                        with source, target.open("wb") as output:
                            shutil.copyfileobj(
                                source,
                                output,
                                length=8 * 1024 * 1024,
                            )

                if archive_unknown:
                    unknown_files.extend(archive_unknown)
                    if strict_unknown:
                        raise ValueError(
                            "Smartag TAR 存在未识别 ZIP: "
                            + ", ".join(archive_unknown)
                        )
                if not extracted_tables:
                    continue
                recognized_archives += 1
                month_result = self.import_directory(
                    temp_root,
                    tables=tables,
                    capture_ts=run_capture_ts.isoformat(),
                    dry_run=dry_run,
                    force=force,
                    strict_unknown=True,
                )
                results.extend(month_result["results"])

        rows_by_table: dict[str, int] = {}
        files_by_table: dict[str, int] = {}
        for item in results:
            table = str(item["table"])
            rows_by_table[table] = rows_by_table.get(table, 0) + int(item["rows"])
            files_by_table[table] = files_by_table.get(table, 0) + 1
        main_table = str(self.config.get("main_table", "news_info"))
        label_tables = set(self.config.get("label_tables", ()))
        dictionary_tables = set(self.config.get("dictionary_tables", ()))
        data_counts = {
            "news_info_files": files_by_table.get(main_table, 0),
            "news_info_rows": rows_by_table.get(main_table, 0),
            "label_files": sum(
                files_by_table.get(table, 0) for table in label_tables
            ),
            "label_rows": sum(rows_by_table.get(table, 0) for table in label_tables),
            "dictionary_files": sum(
                files_by_table.get(table, 0) for table in dictionary_tables
            ),
            "dictionary_rows": sum(
                rows_by_table.get(table, 0) for table in dictionary_tables
            ),
        }
        data_counts["news_payload_ready"] = data_counts["news_info_files"] > 0
        return {
            "dataset_root": self.dataset_root,
            "dry_run": dry_run,
            "archives": [str(path.relative_to(input_dir)) for path in archives],
            "recognized_archives": recognized_archives,
            "recognized_files": len(results),
            "unknown_files": unknown_files,
            "data_counts": data_counts,
            "results": results,
        }

    def _persisted_data_counts(self) -> dict[str, int | bool]:
        rows_by_table: dict[str, int] = {}
        files_by_table: dict[str, int] = {}
        if self.manifest_root.exists():
            for path in sorted(self.manifest_root.glob("*.json")):
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if payload.get("status") != "success":
                    continue
                table = str(payload.get("table") or "")
                if table not in self.tables:
                    continue
                rows_by_table[table] = rows_by_table.get(table, 0) + int(
                    payload.get("rows", 0)
                )
                files_by_table[table] = files_by_table.get(table, 0) + 1
        main_table = str(self.config.get("main_table", "news_info"))
        label_tables = set(self.config.get("label_tables", ()))
        dictionary_tables = set(self.config.get("dictionary_tables", ()))
        counts: dict[str, int | bool] = {
            "news_info_files": files_by_table.get(main_table, 0),
            "news_info_rows": rows_by_table.get(main_table, 0),
            "label_files": sum(files_by_table.get(table, 0) for table in label_tables),
            "label_rows": sum(rows_by_table.get(table, 0) for table in label_tables),
            "dictionary_files": sum(
                files_by_table.get(table, 0) for table in dictionary_tables
            ),
            "dictionary_rows": sum(rows_by_table.get(table, 0) for table in dictionary_tables),
        }
        counts["news_payload_ready"] = bool(counts["news_info_files"])
        return counts

    def import_file(
        self,
        table: str,
        path: Path,
        *,
        input_root: Path,
        capture_ts: pd.Timestamp,
        dry_run: bool,
        force: bool,
    ) -> dict[str, Any]:
        spec = self.tables[table]
        file_sha = _sha256(path)
        manifest_path = self.manifest_root / f"{table}--{file_sha}.json"
        if not dry_run and manifest_path.exists() and not force:
            previous = json.loads(manifest_path.read_text(encoding="utf-8"))
            if previous.get("status") == "success":
                replay = dict(previous)
                replay.update(
                    {
                        "table": table,
                        "file": str(path.relative_to(input_root)),
                        "sha256": file_sha,
                        "status": "skipped_already_imported",
                        "rows": int(previous.get("rows", 0)),
                    }
                )
                return replay

        delimiter = _detect_delimiter(path, self.config.get("delimiters", (";", ",")))
        rows = 0
        partitions: set[int] = set()
        operation_counts = {"A": 0, "U": 0, "D": 0}
        pit_violation_count = 0
        partition_min: pd.Timestamp | None = None
        partition_max: pd.Timestamp | None = None
        table_dir = self.group_root / table
        staged_paths: dict[int, Path] = {}
        staged_writers: dict[int, pq.ParquetWriter] = {}
        if not dry_run:
            table_dir.mkdir(parents=True, exist_ok=True)
            for stale in table_dir.glob(f".incoming.{file_sha}.*.parquet"):
                stale.unlink()
        read_kwargs = {
            "sep": delimiter,
            "encoding": "utf-8-sig",
            "compression": "infer",
            "dtype": "string",
            "chunksize": self.chunk_size,
            # raw 层必须保留供应商原值。公司标签中确实存在字面量
            # ``None`` 的 company_id；若沿用 pandas 默认 NA 词表，会把它
            # 错当成缺失值并拒绝整份交付。真正的空字段仍由 required 校验
            # 和数值/日期解析器分别处理。
            "keep_default_na": False,
        }
        try:
            for chunk in pd.read_csv(path, **read_kwargs):
                source_row_start = rows + 1
                normalized = self._normalize_chunk(
                    table,
                    spec,
                    chunk,
                    file_name=path.name,
                    relative_path=str(path.relative_to(input_root)),
                    file_sha=file_sha,
                    source_row_start=source_row_start,
                    capture_ts=capture_ts,
                )
                rows += len(normalized)
                counts = normalized["operation"].value_counts()
                for op in operation_counts:
                    operation_counts[op] += int(counts.get(op, 0))
                partition_values = normalized[spec["partition_col"]].dt.year
                partitions.update(int(year) for year in partition_values.unique())
                chunk_dates = normalized[spec["partition_col"]].dropna()
                if not chunk_dates.empty:
                    chunk_min = pd.Timestamp(chunk_dates.min())
                    chunk_max = pd.Timestamp(chunk_dates.max())
                    partition_min = (
                        chunk_min
                        if partition_min is None
                        else min(partition_min, chunk_min)
                    )
                    partition_max = (
                        chunk_max
                        if partition_max is None
                        else max(partition_max, chunk_max)
                    )
                if table == "news_info" and "news_original_ts" in normalized:
                    mask = (
                        normalized["news_original_ts"].notna()
                        & (normalized["news_ts"] < normalized["news_original_ts"])
                    )
                    pit_violation_count += int(mask.sum())
                if not dry_run:
                    for year, group in normalized.groupby(
                        partition_values,
                        sort=True,
                    ):
                        year_int = int(year)
                        arrow_table = pa.Table.from_pandas(
                            group,
                            preserve_index=False,
                        )
                        writer = staged_writers.get(year_int)
                        if writer is None:
                            staged = (
                                table_dir
                                / f".incoming.{file_sha}.{year_int}.parquet"
                            )
                            staged.unlink(missing_ok=True)
                            writer = pq.ParquetWriter(
                                staged,
                                arrow_table.schema.remove_metadata(),
                                compression="snappy",
                            )
                            staged_paths[year_int] = staged
                            staged_writers[year_int] = writer
                        writer.write_table(
                            _align_arrow_table(
                                arrow_table,
                                writer.schema,
                            )
                        )
        except BaseException:
            for writer in staged_writers.values():
                writer.close()
            raise
        else:
            for writer in staged_writers.values():
                writer.close()

        if not dry_run:
            for year in sorted(staged_paths):
                _merge_event_parquet(
                    staged_paths[year],
                    table_dir / f"{year}.parquet",
                    source_file_sha256=file_sha,
                    batch_size=self.chunk_size,
                )

        result = {
            "table": table,
            "file": str(path.relative_to(input_root)),
            "sha256": file_sha,
            "status": "validated" if dry_run else "success",
            "rows": rows,
            "delimiter": delimiter,
            "partitions": sorted(partitions),
            "partition_min": partition_min.isoformat() if partition_min else None,
            "partition_max": partition_max.isoformat() if partition_max else None,
            "operation_counts": operation_counts,
            "pit_violation_count": pit_violation_count,
            "capture_ts": capture_ts.isoformat(),
        }
        if not dry_run:
            _atomic_json(manifest_path, result)
            self._register_table(table, spec)
        return result

    def _normalize_chunk(
        self,
        table: str,
        spec: dict[str, Any],
        chunk: pd.DataFrame,
        *,
        file_name: str,
        relative_path: str,
        file_sha: str,
        source_row_start: int,
        capture_ts: pd.Timestamp,
    ) -> pd.DataFrame:
        normalized_names = [normalize_column(col) for col in chunk.columns]
        declared_fields = {
            *spec.get("fields", ()),
            *spec.get("required_fields", ()),
            *spec.get("date_fields", ()),
            *spec.get("integer_fields", ()),
            *spec.get("float_fields", ()),
            *spec.get("natural_key", ()),
        }
        collapsed_lookup: dict[str, str] = {}
        ambiguous: set[str] = set()
        for field in declared_fields:
            collapsed = str(field).replace("_", "")
            previous = collapsed_lookup.get(collapsed)
            if previous is not None and previous != field:
                ambiguous.add(collapsed)
            else:
                collapsed_lookup[collapsed] = str(field)
        for collapsed in ambiguous:
            collapsed_lookup.pop(collapsed, None)
        normalized_names = [
            collapsed_lookup.get(name.replace("_", ""), name)
            for name in normalized_names
        ]
        if len(normalized_names) != len(set(normalized_names)):
            raise ValueError(f"{table}: 字段标准化后重名: {normalized_names}")
        chunk = chunk.copy()
        chunk.columns = normalized_names

        required = list(spec.get("required_fields", ()))
        missing = [field for field in required if field not in chunk.columns]
        if missing:
            raise ValueError(f"{table}: 缺少必填字段 {missing}")
        for field in required:
            empty = chunk[field].isna() | chunk[field].str.strip().eq("")
            if bool(empty.any()):
                source_rows = [
                    source_row_start + offset
                    for offset, is_empty in enumerate(empty.to_numpy())
                    if is_empty
                ][:5]
                raise ValueError(f"{table}: 必填字段 {field} 为空，源行示例 {source_rows}")

        operation_field = str(self.config.get("operation_field", "operation"))
        chunk[operation_field] = chunk[operation_field].str.strip().str.upper()
        allowed = set(self.config.get("allowed_operations", ("A", "U", "D")))
        bad_ops = sorted(set(chunk[operation_field].dropna()) - allowed)
        if bad_ops:
            raise ValueError(f"{table}: 非法 operation {bad_ops}")

        for field in spec.get("date_fields", ()):
            if field not in chunk.columns:
                continue
            original = chunk[field]
            nonempty = original.notna() & original.str.strip().ne("")
            parsed = pd.to_datetime(original, errors="coerce")
            if bool((nonempty & parsed.isna()).any()):
                raise ValueError(f"{table}: {field} 含不可解析日期")
            chunk[field] = parsed
        for field in spec.get("integer_fields", ()):
            if field not in chunk.columns:
                continue
            chunk[field] = self._numeric_series(table, field, chunk[field], "Int64")
        for field in spec.get("float_fields", ()):
            if field not in chunk.columns:
                continue
            chunk[field] = self._numeric_series(table, field, chunk[field], "Float64")

        for field in chunk.columns:
            if (
                field not in set(spec.get("date_fields", ()))
                and field not in set(spec.get("integer_fields", ()))
                and field not in set(spec.get("float_fields", ()))
            ):
                chunk[field] = chunk[field].astype("string")

        chunk["capture_ts"] = capture_ts
        chunk["source_file_name"] = file_name
        chunk["source_path_rel"] = relative_path
        chunk["source_file_sha256"] = file_sha
        chunk["source_row_number"] = pd.Series(
            range(source_row_start, source_row_start + len(chunk)),
            index=chunk.index,
            dtype="int64",
        )
        return chunk

    @staticmethod
    def _numeric_series(
        table: str,
        field: str,
        series: pd.Series,
        dtype: str,
    ) -> pd.Series:
        nonempty = series.notna() & series.str.strip().ne("")
        parsed = pd.to_numeric(series, errors="coerce")
        if bool((nonempty & parsed.isna()).any()):
            raise ValueError(f"{table}: {field} 含不可解析数值")
        return parsed.astype(dtype)

    def _register_table(self, table: str, spec: dict[str, Any]) -> None:
        try:
            from quant_core.state_index.registry_sync import upsert_raw_dataset

            schema = spec["matrix_schema"]
            registry_id = f"rq_{self.dataset_root}_{table}".replace("/", "_").lower()
            payload = {
                "source": "ricequant",
                "backend": "parquet",
                "cache_dir": f"ricequant/{self.dataset_root}/{table}",
                "date_col": spec["partition_col"],
                "asset_col": schema["symbol_col"],
                "unique_key": ["source_file_sha256", "source_row_number"],
                "natural_key": list(spec.get("natural_key", ())),
                "table": registry_id,
                "partition_pattern": "{year}.parquet",
                "description": spec["description"],
                "event_log": True,
                "operation_field": self.config.get("operation_field", "operation"),
            }
            action = upsert_raw_dataset(registry_id, payload)
            logger.info("%s: raw_registry %s", registry_id, action)
        except Exception as exc:  # noqa: BLE001 - 注册失败不阻塞 raw 落盘
            logger.warning("%s: raw_registry 注册失败: %s", table, exc)

    def _write_catalog_docs(self) -> None:
        counts = self._persisted_data_counts()
        index_lines = [
            "# Smartag 新闻舆情 raw",
            "",
            "> 导航: [[raw/ricequant/README|← 米筐数据源]] · "
            "[[raw/ricequant/FIELD_INDEX|字段索引]] · "
            "[[raw/ricequant/cn_news_smartag/news_info/README|新闻主体 →]]",
            "",
            "## 数据合同",
            "",
            "- 来源：米筐交付的 Smartag 新闻分析数据，产品手册版本 4.2 中文版。",
            "- 交付：UTF-8 CSV；实际样例以分号分隔，导入器同时接受逗号。",
            "- 语义：每张表保留 `A/U/D` 事件；raw 不折叠终态、不删除历史版本。",
            "- 分区：新闻与标签按 `news_ts` 年；字典按 `update_time` 年。",
            "- 幂等：`(source_file_sha256, source_row_number)`；业务主键仅供 PIT 回放。",
            "- 血缘：仅保存输入目录内相对路径，不把外部绝对路径写入项目。",
            "",
            "## 当前落盘 readiness",
            "",
            f"- 新闻主体：{counts['news_info_files']} 个文件 / "
            f"{counts['news_info_rows']:,} 行。",
            f"- 新闻标签：{counts['label_files']} 个文件 / "
            f"{counts['label_rows']:,} 行。",
            f"- 辅助字典：{counts['dictionary_files']} 个文件 / "
            f"{counts['dictionary_rows']:,} 行；不计入新闻量。",
            f"- `news_payload_ready={str(counts['news_payload_ready']).lower()}`。",
            "",
            "## 表",
            "",
        ]
        for table, spec in sorted(self.tables.items()):
            index_lines.append(
                f"- [[raw/ricequant/{self.dataset_root}/{table}/README|{table}]]："
                f"{spec['description']}"
            )
        index_lines.extend(
            [
                "",
                "## 已知限制",
                "",
                "- `news_info` 只有标题、中文标题与摘要，没有新闻正文。",
                "- TAR/ZIP 文件名是交付批次标识，不等同于业务月份；覆盖只认表内 `news_ts`。",
                "- 供应商可能重复交付同一业务月份；raw 保留全部文件血缘，下游 matrix 区分整包语义完全重复与真实同刻冲突。",
                "- 产品手册提到国标/中信/申万行业扩展表，但未给出字段页；文件到达前不猜表结构。",
                "- Smartag 情绪字段只作供应商元数据，不直接作为训练标签、loss 或样本权重。",
                "",
                "## 下游",
                "",
                "由 `BaseMatrix` 构建无 Topic 的工具侧 PIT 检索语料 "
                "`ricequant_cn_market_news_pit_search`；当前 raw 不可被训练代码直接消费。",
            ]
        )
        (self.group_root / "INDEX.md").write_text(
            "\n".join(index_lines) + "\n",
            encoding="utf-8",
        )

        source_readme = self.raw_root / "README.md"
        if source_readme.exists():
            body = (
                "### Smartag 新闻舆情\n\n"
                f"- [[raw/ricequant/{self.dataset_root}/INDEX|Smartag 新闻舆情 raw]]："
                "保留 A/U/D 的标题、摘要及事件/实体标签交付；新闻正文不在当前产品字段中。"
            )
            source_readme.write_text(
                _replace_marked_section(
                    source_readme.read_text(encoding="utf-8"),
                    _CATALOG_START,
                    _CATALOG_END,
                    body,
                ),
                encoding="utf-8",
            )

        field_index = self.raw_root / "FIELD_INDEX.md"
        if field_index.exists():
            lines = ["# Smartag 新闻舆情字段", ""]
            for table, spec in sorted(self.tables.items()):
                lines.extend(
                    [
                        f"## [[raw/ricequant/{self.dataset_root}/{table}/README|"
                        f"{self.dataset_root}/{table}]]",
                        "",
                        "| 字段 | 说明 |",
                        "|---|---|",
                    ]
                )
                for field, description in spec.get("fields", {}).items():
                    lines.append(f"| `{field}` | {description} |")
                lines.extend(
                    [
                        "| `capture_ts` | 本地接收时间（UTC） |",
                        "| `source_file_name` | 源文件名 |",
                        "| `source_path_rel` | 输入目录内相对路径 |",
                        "| `source_file_sha256` | 源文件 SHA256 |",
                        "| `source_row_number` | 源数据行号（不含表头） |",
                        "",
                    ]
                )
            field_index.write_text(
                _replace_marked_section(
                    field_index.read_text(encoding="utf-8"),
                    _FIELD_START,
                    _FIELD_END,
                    "\n".join(lines),
                ),
                encoding="utf-8",
            )

    def _write_table_readme(self, table: str, spec: dict[str, Any]) -> None:
        schema = spec["matrix_schema"]
        downstream = (
            f"[[raw/ricequant/{self.dataset_root}/news_event_label/README|事件标签]]"
            if table == "news_info"
            else f"[[raw/ricequant/{self.dataset_root}/news_info/README|新闻主体]]"
        )
        field_rows = [
            f"| `{field}` | {description} |"
            for field, description in spec.get("fields", {}).items()
        ]
        field_rows.extend(
            [
                "| `capture_ts` | 本地接收时间（UTC） |",
                "| `source_file_name` | 源文件名 |",
                "| `source_path_rel` | 输入目录内相对路径 |",
                "| `source_file_sha256` | 源文件 SHA256 |",
                "| `source_row_number` | 源数据行号（不含表头） |",
            ]
        )
        content = f"""---
matrix_schema:
  ann_date_col: {schema['ann_date_col']}
  biz_date_col: {schema['biz_date_col']}
  symbol_col: {schema['symbol_col']}
  form: {schema['form']}
  field_roles:
    ann_date: {schema['ann_date_col']}
    biz_date: {schema['biz_date_col']}
    symbol: {schema['symbol_col']}
  missing_semantics: unknown
  state_semantics: observation
  vendor_computed: true
---

# {table}

> 导航: [[raw/ricequant/cn_news_smartag/INDEX|← Smartag]] · \
[[raw/ricequant/FIELD_INDEX|字段索引]] · {downstream}

## 数据来源

- **提供商**：米筐交付 / Smartag 新闻分析
- **内容**：{spec['description']}
- **更新方式**：事件式 CSV，保留 `A/U/D`
- **分区字段**：`{spec['partition_col']}`
- **业务主键**：`{', '.join(spec.get('natural_key', ())) or '—'}`
- **raw 幂等键**：`source_file_sha256, source_row_number`

## 字段定义

| 字段 | 说明 |
|---|---|
{chr(10).join(field_rows)}

## 消费限制

- raw 是供应商事件日志，不代表最新有效状态；消费前必须按 PIT 顺序应用 A/U/D。
- raw 不可被因子、训练或 Web 直接消费，必须先经 class-base matrix。
- 情绪、相关度和标签字段是供应商元数据，不自动等价于项目 Topic 或训练标签。

## 关联

- 上游：[[raw/ricequant/cn_news_smartag/INDEX|Smartag 数据合同]]
- 下游：{downstream}
"""
        (self.group_root / table / "README.md").write_text(content, encoding="utf-8")


def import_smartag(
    config: dict[str, Any],
    *,
    input_dir: Path,
    raw_root: Path = _DEFAULT_RAW_ROOT,
    chunk_size: int = 100_000,
    tables: set[str] | None = None,
    capture_ts: str | None = None,
    dry_run: bool = False,
    force: bool = False,
    strict_unknown: bool = False,
) -> dict[str, Any]:
    """函数入口，便于 CLI 和测试复用。"""
    return SmartagImporter(
        config,
        raw_root=raw_root,
        chunk_size=chunk_size,
    ).import_directory(
        input_dir,
        tables=tables,
        capture_ts=capture_ts,
        dry_run=dry_run,
        force=force,
        strict_unknown=strict_unknown,
    )


def import_smartag_tars(
    config: dict[str, Any],
    *,
    input_dir: Path,
    raw_root: Path = _DEFAULT_RAW_ROOT,
    chunk_size: int = 100_000,
    tables: set[str] | None = None,
    capture_ts: str | None = None,
    dry_run: bool = False,
    force: bool = False,
    strict_unknown: bool = False,
) -> dict[str, Any]:
    """月度 TAR 入口；每月临时解出内嵌 ZIP 后立即回收。"""
    return SmartagImporter(
        config,
        raw_root=raw_root,
        chunk_size=chunk_size,
    ).import_tar_directory(
        input_dir,
        tables=tables,
        capture_ts=capture_ts,
        dry_run=dry_run,
        force=force,
        strict_unknown=strict_unknown,
    )
