#!/usr/bin/env python3
"""MAC raw 的滚动分区、主键 upsert 与原子重排。

物理目录:

    <table>/history/year=YYYY/data.parquet
    <table>/recent/date=YYYY-MM-DD/data.parquet
    <table>/undated/data.parquet

parquet 只保留 Oracle 原字段的小写投影。分区时间不写入源表列；两张没有
``V_UPDATE_TIME`` 的关系表使用可审计的关联端更新时间。
"""
from __future__ import annotations

import argparse
import json
import shutil
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from agent.skills.data.mkt.scripts.mac_raw_catalog import (
    OPTIONAL_MIGRATION_TABLES,
    REQUIRED_CORE_TABLES,
    TABLE_CONTRACTS,
)

NATIVE_TIME_TABLES = set(TABLE_CONTRACTS) - {
    "article_body",
    "filter_control",
}
TIME_COLUMNS = ("v_create_time", "v_publish_time", "v_update_time")


def parquet_files(directory: Path) -> list[Path]:
    """返回表目录内全部 parquet，兼容旧平铺分片和新递归分区。"""
    if not directory.exists():
        return []
    files: list[Path] = []
    for path in directory.rglob("*.parquet"):
        relative = path.relative_to(directory)
        if path.is_file() and not any(
            part.startswith(".") for part in relative.parts
        ):
            files.append(path)
    return sorted(files)


def parse_mac_time(values: pd.Series) -> pd.Series:
    """兼容 Oracle 紧凑字符串、ISO 字符串与 parquet timestamp。"""
    if pd.api.types.is_datetime64_any_dtype(values):
        return pd.to_datetime(values, errors="coerce")
    raw = values.astype("string").str.strip()
    compact = raw.str.replace(r"[^0-9]", "", regex=True)
    parsed = pd.to_datetime(
        compact.where(compact.str.len().eq(14)),
        format="%Y%m%d%H%M%S",
        errors="coerce",
    )
    parsed = parsed.fillna(
        pd.to_datetime(
            compact.where(compact.str.len().eq(8)),
            format="%Y%m%d",
            errors="coerce",
        )
    )
    return parsed.fillna(pd.to_datetime(raw, format="mixed", errors="coerce"))


def read_table(directory: Path) -> pd.DataFrame:
    files = parquet_files(directory)
    if not files:
        return pd.DataFrame()
    frames = [pd.read_parquet(path) for path in files]
    frame = (
        pd.concat(frames, ignore_index=True, sort=False)
        if len(frames) > 1
        else frames[0]
    )
    frame.columns = [str(column).lower() for column in frame.columns]
    for column in TIME_COLUMNS:
        if column in frame:
            frame[column] = parse_mac_time(frame[column])
    return frame


def merge_table(
    table: str,
    incoming_dir: Path | None,
    base_dir: Path | None,
    *,
    mode: str,
) -> pd.DataFrame:
    """按 full / partial_full / incremental 语义合并单表。"""
    incoming = (
        read_table(incoming_dir)
        if incoming_dir is not None and incoming_dir.exists()
        else pd.DataFrame()
    )
    if mode == "full":
        return incoming
    if mode == "partial_full":
        if incoming_dir is not None and incoming_dir.exists():
            return incoming
        return (
            read_table(base_dir)
            if base_dir is not None and base_dir.exists()
            else pd.DataFrame()
        )
    if mode != "incremental":
        raise ValueError(f"未知 MAC 导入模式: {mode}")
    base = (
        read_table(base_dir)
        if base_dir is not None and base_dir.exists()
        else pd.DataFrame()
    )
    if incoming.empty:
        return base
    if base.empty:
        return incoming

    primary_key = list(TABLE_CONTRACTS[table]["primary_key"])
    missing = sorted(
        set(primary_key) - set(base.columns)
        | set(primary_key) - set(incoming.columns)
    )
    if missing:
        raise ValueError(f"{table}: 增量合并缺少主键列 {missing}")
    combined = pd.concat([base, incoming], ignore_index=True, sort=False)
    return combined.drop_duplicates(primary_key, keep="last").reset_index(
        drop=True
    )


def deduplicate_logical_keys(
    table: str, frame: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, int]]:
    """仅对声明了规则的逻辑键按最新更新时间确定性压实。"""
    primary_key = list(TABLE_CONTRACTS[table]["primary_key"])
    duplicate_mask = frame.duplicated(primary_key, keep=False)
    duplicate_rows = int(duplicate_mask.sum())
    if not duplicate_rows:
        return frame, {
            "source_rows": len(frame),
            "deduplicated_rows": 0,
            "duplicate_groups": 0,
        }
    latest_column = TABLE_CONTRACTS[table].get("deduplicate_latest")
    if not latest_column:
        raise ValueError(
            f"{table}: 主键重复 rows={duplicate_rows}，且未声明压实规则"
        )
    if latest_column not in frame:
        raise ValueError(
            f"{table}: 逻辑键压实缺少排序列 {latest_column}"
        )
    duplicate_groups = int(
        frame.loc[duplicate_mask]
        .groupby(primary_key, dropna=False)
        .ngroups
    )
    working = frame.copy()
    working["_dedupe_time"] = parse_mac_time(working[latest_column])
    working["_dedupe_source_order"] = range(len(working))
    working = working.sort_values(
        primary_key + ["_dedupe_time", "_dedupe_source_order"],
        kind="stable",
        na_position="first",
    )
    deduplicated = (
        working.drop_duplicates(primary_key, keep="last")
        .drop(columns=["_dedupe_time", "_dedupe_source_order"])
        .reset_index(drop=True)
    )
    return deduplicated, {
        "source_rows": len(frame),
        "deduplicated_rows": len(frame) - len(deduplicated),
        "duplicate_groups": duplicate_groups,
    }


def _key_series(frame: pd.DataFrame, column: str) -> pd.Series:
    return frame[column].astype("string").str.strip()


def _time_map(frame: pd.DataFrame, key: str = "v_id") -> pd.Series:
    if frame.empty or key not in frame or "v_update_time" not in frame:
        return pd.Series(dtype="datetime64[ns]")
    mapped = pd.Series(
        parse_mac_time(frame["v_update_time"]).array,
        index=_key_series(frame, key),
    )
    return mapped[~mapped.index.duplicated(keep="last")]


def partition_times(
    table: str,
    frame: pd.DataFrame,
    *,
    article_times: pd.Series,
    filter_times: pd.Series,
    control_times: pd.Series,
) -> tuple[pd.Series, str]:
    """返回不写入 parquet 的分区时间和时间来源说明。"""
    if table in NATIVE_TIME_TABLES:
        if "v_update_time" not in frame:
            return (
                pd.Series(pd.NaT, index=frame.index, dtype="datetime64[ns]"),
                "missing_native_v_update_time",
            )
        return parse_mac_time(frame["v_update_time"]), "native_v_update_time"
    if table == "article_body":
        if "v_article_id" not in frame:
            raise ValueError("article_body 缺少 v_article_id")
        return (
            _key_series(frame, "v_article_id").map(article_times),
            "derived_article_v_update_time",
        )
    if table == "filter_control":
        if not {"v_filter_id", "v_control_id"} <= set(frame.columns):
            raise ValueError("filter_control 缺少关联主键")
        left = _key_series(frame, "v_filter_id").map(filter_times)
        right = _key_series(frame, "v_control_id").map(control_times)
        return (
            pd.concat([left, right], axis=1).max(axis=1),
            "derived_max_filter_control_v_update_time",
        )
    raise KeyError(table)


def _partition_labels(
    timestamps: pd.Series, as_of_date: pd.Timestamp
) -> pd.Series:
    cutoff = as_of_date - pd.DateOffset(years=1)
    labels = pd.Series("undated", index=timestamps.index, dtype="string")
    valid = timestamps.notna()
    history = valid & timestamps.lt(cutoff)
    recent = valid & ~history
    labels.loc[history] = (
        "history/year=" + timestamps.loc[history].dt.strftime("%Y")
    )
    labels.loc[recent] = (
        "recent/date=" + timestamps.loc[recent].dt.strftime("%Y-%m-%d")
    )
    return labels


def _write_table(
    table: str,
    frame: pd.DataFrame,
    timestamps: pd.Series,
    output_dir: Path,
    as_of_date: pd.Timestamp,
) -> dict[str, Any]:
    primary_key = list(TABLE_CONTRACTS[table]["primary_key"])
    missing = sorted(set(primary_key) - set(frame.columns))
    if missing:
        raise ValueError(f"{table}: 缺少主键列 {missing}")
    output_dir.mkdir(parents=True, exist_ok=True)
    labels = _partition_labels(timestamps, as_of_date)
    partitions: dict[str, int] = {}
    for label in sorted(labels.unique()):
        subset = frame.loc[labels.eq(label)].copy()
        subset = subset.sort_values(primary_key, kind="stable")
        target = output_dir / str(label) / "data.parquet"
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".parquet.tmp")
        subset.to_parquet(
            temporary,
            engine="pyarrow",
            compression="zstd",
            index=False,
        )
        temporary.replace(target)
        partitions[str(label)] = len(subset)
    return {
        "rows": len(frame),
        "partitions": partitions,
        "undated_rows": int(labels.eq("undated").sum()),
    }


def partition_mac_source(
    incoming_source: Path,
    output_root: Path,
    *,
    mode: str,
    as_of_date: date | str | pd.Timestamp,
    base_source: Path | None = None,
) -> dict[str, Any]:
    """构造完整的新 MAC source；调用方负责 catalog 校验和原子切换。"""
    as_of = pd.Timestamp(as_of_date).normalize()
    if output_root.exists() and any(output_root.iterdir()):
        raise FileExistsError(f"MAC 分区输出目录必须为空: {output_root}")
    output_root.mkdir(parents=True, exist_ok=True)
    if mode in {"incremental", "partial_full"} and (
        base_source is None or not base_source.is_dir()
    ):
        raise FileNotFoundError(
            f"MAC {mode} 导入需要已有 raw/mac base"
        )

    table_stats: dict[str, dict[str, Any]] = {}
    time_maps: dict[str, pd.Series] = {}
    priority = ["article", "filter", "control"]
    available_tables = {
        table
        for table in TABLE_CONTRACTS
        if (incoming_source / table).is_dir()
        or (
            base_source is not None
            and (base_source / table).is_dir()
        )
    }
    missing_core = sorted(REQUIRED_CORE_TABLES - available_tables)
    if missing_core:
        raise FileNotFoundError(
            f"MAC source 缺少核心表目录: {missing_core}"
        )
    order = [
        table for table in priority if table in available_tables
    ] + [
        table
        for table in TABLE_CONTRACTS
        if table not in priority and table in available_tables
    ]

    for table in order:
        incoming_dir = incoming_source / table
        base_dir = base_source / table if base_source is not None else None
        frame = merge_table(
            table,
            incoming_dir if incoming_dir.exists() else None,
            base_dir,
            mode=mode,
        )
        frame, dedupe_stats = deduplicate_logical_keys(table, frame)
        if frame.empty:
            if table in OPTIONAL_MIGRATION_TABLES:
                continue
            raise ValueError(f"{table}: 合并后为空，拒绝构造 MAC source")
        if table in priority:
            time_maps[table] = _time_map(frame)
        timestamps, time_source = partition_times(
            table,
            frame,
            article_times=time_maps.get(
                "article", pd.Series(dtype="datetime64[ns]")
            ),
            filter_times=time_maps.get(
                "filter", pd.Series(dtype="datetime64[ns]")
            ),
            control_times=time_maps.get(
                "control", pd.Series(dtype="datetime64[ns]")
            ),
        )
        stats = _write_table(
            table, frame, timestamps, output_root / table, as_of
        )
        stats["partition_time_source"] = time_source
        stats.update(dedupe_stats)
        table_stats[table] = stats
        del frame

    manifest = {
        "schema_version": "mac_raw_partition.v1",
        "mode": mode,
        "as_of_date": as_of.date().isoformat(),
        "rolling_cutoff": (
            as_of - pd.DateOffset(years=1)
        ).date().isoformat(),
        "layout": {
            "history": "history/year=YYYY/data.parquet",
            "recent": "recent/date=YYYY-MM-DD/data.parquet",
            "undated": "undated/data.parquet",
        },
        "tables": table_stats,
    }
    (output_root / "partition_manifest_latest.json").write_bytes(
        json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    )
    return manifest


def repartition_existing_atomic(
    raw_root: Path, *, as_of_date: date | str | pd.Timestamp
) -> Path:
    """将已有平铺/分区 source 重新压实，并在全量校验后原子切换。"""
    from agent.skills.data.mkt.scripts.mac_raw_catalog import write_catalog

    raw_root = raw_root.resolve()
    if not raw_root.is_dir():
        raise FileNotFoundError(raw_root)
    parent = raw_root.parent
    incoming = parent / f".mac.repartition-{uuid.uuid4().hex}"
    backup = parent / f".mac.backup-{uuid.uuid4().hex}"
    try:
        partition_mac_source(
            raw_root,
            incoming,
            mode="full",
            as_of_date=as_of_date,
        )
        for name in ("manifest_latest.json",):
            source = raw_root / name
            if source.exists():
                shutil.copy2(source, incoming / name)
        if (raw_root / "manifests").is_dir():
            shutil.copytree(raw_root / "manifests", incoming / "manifests")
        manifest_path = incoming / "manifest_latest.json"
        package_manifest = (
            json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest_path.exists()
            else None
        )
        write_catalog(incoming, package_manifest)

        raw_root.replace(backup)
        try:
            incoming.replace(raw_root)
        except Exception:
            if backup.exists() and not raw_root.exists():
                backup.replace(raw_root)
            raise
        shutil.rmtree(backup, ignore_errors=True)
    finally:
        shutil.rmtree(incoming, ignore_errors=True)
    return raw_root


def main() -> int:
    parser = argparse.ArgumentParser(description="MAC raw 滚动分区与压实")
    parser.add_argument("raw_root", type=Path)
    parser.add_argument(
        "--as-of",
        default=pd.Timestamp.now().date().isoformat(),
        help="滚动一年锚点，格式 YYYY-MM-DD",
    )
    args = parser.parse_args()
    destination = repartition_existing_atomic(
        args.raw_root, as_of_date=args.as_of
    )
    print(f"MAC raw 已分区并原子切换: {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
