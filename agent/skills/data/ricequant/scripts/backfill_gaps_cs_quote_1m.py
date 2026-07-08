#!/usr/bin/env python3
"""Backfill cn_cs_quote_1m structural gaps from gap_inventory.parquet.

Input inventory columns:
  secu_code, gap_start, gap_end, n_days

The script splits intervals by calendar year, groups identical windows, fetches
RiceQuant 1m bars in code batches, then appends/deduplicates through the same
rq_fetcher parquet writer used by bootstrap_cs_quote_1m.py.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from datetime import date
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[4]
DATA_PIPELINE_RQ = PROJECT_ROOT / "data" / "pipeline" / "sources" / "ricequant"
for p in (SCRIPT_DIR, DATA_PIPELINE_RQ):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

from quota import QuotaManager  # noqa: E402
from rq_fetcher import (  # noqa: E402
    CACHE_ROOT,
    normalize_codes_in_df,
    to_rq_code,
)


DATASET = "cn_cs_quote_1m"
TARGET = CACHE_ROOT / DATASET
SHARD_ROOT = TARGET / ".gap_backfill_shards"
DEFAULT_INVENTORY = (
    PROJECT_ROOT
    / ".data"
    / "cache"
    / "panyue_data_rq1m_ablation"
    / "gap_inventory.parquet"
)
# 进度属运行态日志, 落 logs/ 不污染数据目录 (2026-07-08 从 TARGET 下迁出)
PROGRESS_PATH = PROJECT_ROOT / "logs" / "ricequant" / ".progress" / "gap_backfill_cs_quote_1m.json"
DEDUP_KEYS = ["secu_code", "datetime"]
EMPTY_PLAN_COLUMNS = ["year", "secu_code", "start", "end"]


def _load_progress() -> dict:
    if PROGRESS_PATH.exists():
        return json.loads(PROGRESS_PATH.read_text("utf-8"))
    return {"completed_years": [], "last_run": None, "year_stats": {}}


def _save_progress(progress: dict) -> None:
    progress["last_run"] = date.today().isoformat()
    PROGRESS_PATH.write_bytes(
        json.dumps(progress, ensure_ascii=False, indent=2).encode("utf-8")
    )


def _split_inventory_by_year(inventory: pd.DataFrame, start_year: int, end_year: int) -> pd.DataFrame:
    rows = []
    inv = inventory.copy()
    inv["gap_start"] = pd.to_datetime(inv["gap_start"]).dt.normalize()
    inv["gap_end"] = pd.to_datetime(inv["gap_end"]).dt.normalize()
    for row in inv.itertuples(index=False):
        first_year = max(int(row.gap_start.year), start_year)
        last_year = min(int(row.gap_end.year), end_year)
        for year in range(first_year, last_year + 1):
            start = max(row.gap_start, pd.Timestamp(year=year, month=1, day=1))
            end = min(row.gap_end, pd.Timestamp(year=year, month=12, day=31))
            if start <= end:
                rows.append(
                    {
                        "year": year,
                        "secu_code": row.secu_code,
                        "start": start,
                        "end": end,
                    }
                )
    if not rows:
        return pd.DataFrame(columns=EMPTY_PLAN_COLUMNS)
    return pd.DataFrame(rows).sort_values(["year", "start", "end", "secu_code"]).reset_index(drop=True)


def _empty_plan() -> pd.DataFrame:
    return pd.DataFrame(columns=EMPTY_PLAN_COLUMNS)


def _chunk(values: list[str], size: int):
    for i in range(0, len(values), size):
        yield values[i : i + size]


def _fetch_with_retry(
    qm: QuotaManager,
    codes: list[str],
    start: pd.Timestamp,
    end: pd.Timestamp,
    retries: int,
    sleep_seconds: float,
) -> pd.DataFrame | None:
    rq_codes = [to_rq_code(code) for code in codes]
    start_s = start.date().isoformat()
    end_s = end.date().isoformat()

    for attempt in range(1, retries + 1):
        qm.check_and_switch()
        try:
            df = qm.rq.get_price(
                rq_codes,
                start_date=start_s,
                end_date=end_s,
                frequency="1m",
                adjust_type="none",
                expect_df=True,
            )
            if df is None or df.empty:
                return None
            df = df.reset_index()
            df = normalize_codes_in_df(df)
            mem = int(df.memory_usage(deep=True).sum())
            qm.record("get_price", f"{DATASET}_gap_backfill", len(codes), len(df), mem)
            return df
        except Exception as exc:  # noqa: BLE001
            if qm.is_quota_error(exc):
                if not qm.handle_api_quota_error():
                    raise RuntimeError("全部账号配额耗尽") from exc
                qm.reinit()
                continue
            if qm.check_network_error(exc):
                time.sleep(sleep_seconds)
                continue
            if attempt >= retries:
                raise
            time.sleep(sleep_seconds)
    raise RuntimeError(f"批次重试耗尽: {start_s}~{end_s}, codes={len(codes)}")


def _year_summary(plan: pd.DataFrame) -> pd.DataFrame:
    if plan.empty:
        return pd.DataFrame(columns=["year", "intervals", "symbols"])
    return (
        plan.groupby("year")
        .agg(intervals=("secu_code", "size"), symbols=("secu_code", "nunique"))
        .reset_index()
    )


def _expected_gap_pairs(year: int, plan_y: pd.DataFrame) -> tuple[pd.DataFrame, list[pd.Timestamp]]:
    daily_path = PROJECT_ROOT / ".data" / "raw" / "ricequant" / "cn_cs_quote_1d" / f"{year}.parquet"
    if not daily_path.exists():
        raise FileNotFoundError(daily_path)

    codes = set(plan_y["secu_code"].astype(str))
    daily = pd.read_parquet(daily_path, columns=["date", "secu_code", "volume"])
    daily = daily[(daily["volume"] > 0) & daily["secu_code"].isin(codes)].copy()
    daily["date"] = pd.to_datetime(daily["date"]).dt.normalize()
    trade_days = sorted(pd.to_datetime(daily["date"].unique()))

    dates_by_code = {
        code: pd.to_datetime(group["date"].unique())
        for code, group in daily.groupby("secu_code", sort=False)
    }
    records: list[tuple[pd.Timestamp, str]] = []
    for code, rows in plan_y.groupby("secu_code", sort=False):
        dates = dates_by_code.get(code)
        if dates is None or len(dates) == 0:
            continue
        for row in rows.itertuples(index=False):
            mask = (dates >= row.start) & (dates <= row.end)
            records.extend((pd.Timestamp(d).normalize(), code) for d in dates[mask])

    if not records:
        return pd.DataFrame(columns=["date", "secu_code"]), trade_days
    return (
        pd.DataFrame(records, columns=["date", "secu_code"])
        .drop_duplicates(["date", "secu_code"])
        .sort_values(["secu_code", "date"])
        .reset_index(drop=True)
    ), trade_days


def _have_gap_pairs(
    year: int,
    codes: set[str],
    start: pd.Timestamp,
    end: pd.Timestamp,
    batch_rows: int,
) -> pd.DataFrame:
    path = TARGET / f"{year}.parquet"
    if not path.exists():
        return pd.DataFrame(columns=["date", "secu_code"])

    frames: list[pd.DataFrame] = []
    parquet_file = pq.ParquetFile(path)
    for batch in parquet_file.iter_batches(
        columns=["secu_code", "datetime"],
        batch_size=batch_rows,
    ):
        df = batch.to_pandas()
        mask = df["secu_code"].isin(codes)
        if not mask.any():
            continue
        sub = df.loc[mask, ["secu_code", "datetime"]].copy()
        sub["date"] = pd.to_datetime(sub["datetime"]).dt.normalize()
        sub = sub[(sub["date"] >= start) & (sub["date"] <= end)]
        if not sub.empty:
            frames.append(sub[["date", "secu_code"]].drop_duplicates())

    if not frames:
        return pd.DataFrame(columns=["date", "secu_code"])
    return pd.concat(frames, ignore_index=True).drop_duplicates(["date", "secu_code"])


def _compress_pairs_to_plan(
    year: int,
    pairs: pd.DataFrame,
    trade_days: list[pd.Timestamp],
) -> pd.DataFrame:
    if pairs.empty:
        return _empty_plan()
    day_idx = {pd.Timestamp(day).normalize(): i for i, day in enumerate(trade_days)}
    out = pairs.copy()
    out["date"] = pd.to_datetime(out["date"]).dt.normalize()
    out["idx"] = out["date"].map(day_idx)
    out = out.dropna(subset=["idx"]).sort_values(["secu_code", "idx"])
    out["seg"] = out.groupby("secu_code")["idx"].diff().ne(1).cumsum()
    intervals = (
        out.groupby(["secu_code", "seg"])
        .agg(start=("date", "min"), end=("date", "max"))
        .reset_index()
        .drop(columns=["seg"])
    )
    intervals.insert(0, "year", int(year))
    return intervals[EMPTY_PLAN_COLUMNS].sort_values(["start", "end", "secu_code"]).reset_index(drop=True)


def refresh_remaining_plan(
    year: int,
    plan_y: pd.DataFrame,
    batch_rows: int,
) -> pd.DataFrame:
    if plan_y.empty:
        return _empty_plan()

    expected, trade_days = _expected_gap_pairs(year, plan_y)
    if expected.empty:
        print(f"{year}: refresh-current-gaps found no expected stock-days")
        return _empty_plan()

    codes = set(expected["secu_code"].astype(str))
    have = _have_gap_pairs(
        year,
        codes,
        expected["date"].min(),
        expected["date"].max(),
        batch_rows,
    )
    if have.empty:
        remaining = expected
    else:
        remaining = expected.merge(
            have.assign(_have=1),
            on=["date", "secu_code"],
            how="left",
        )
        remaining = remaining[remaining["_have"].isna()][["date", "secu_code"]]

    refreshed = _compress_pairs_to_plan(year, remaining, trade_days)
    print(
        f"{year}: refresh-current-gaps expected={len(expected):,} "
        f"have={len(have):,} remaining={len(remaining):,} "
        f"interval_rows={len(refreshed):,}",
        flush=True,
    )
    return refreshed


def _year_shard_dir(year: int) -> Path:
    return SHARD_ROOT / str(year)


def _target_tmp_path(year: int) -> Path:
    return TARGET / f"{year}.parquet.tmp"


def _reset_year_workspace(year: int) -> None:
    shard_dir = _year_shard_dir(year)
    if shard_dir.exists():
        shutil.rmtree(shard_dir)
    tmp = _target_tmp_path(year)
    if tmp.exists():
        tmp.unlink()


def _write_shard(df: pd.DataFrame, year: int, shard_no: int) -> Path:
    shard_dir = _year_shard_dir(year)
    shard_dir.mkdir(parents=True, exist_ok=True)
    out = shard_dir / f"part-{shard_no:04d}.parquet"
    data = df.drop_duplicates(subset=DEDUP_KEYS, keep="last").sort_values(DEDUP_KEYS)
    table = pa.Table.from_pandas(data, preserve_index=False)
    pq.write_table(table, out, compression="snappy")
    return out


def _align_table_to_schema(table: pa.Table, schema: pa.Schema) -> pa.Table:
    arrays = []
    for field in schema:
        if field.name in table.column_names:
            col = table[field.name]
            if not col.type.equals(field.type):
                col = col.cast(field.type)
            arrays.append(col)
        else:
            arrays.append(pa.nulls(table.num_rows, type=field.type))
    return pa.Table.from_arrays(arrays, schema=schema)


def _stream_merge_year(
    year: int,
    shard_paths: list[Path],
    batch_rows: int,
    keep_shards: bool,
) -> None:
    target = TARGET / f"{year}.parquet"
    tmp = _target_tmp_path(year)
    if tmp.exists():
        tmp.unlink()

    source_paths = [p for p in shard_paths if p.exists()]
    if not source_paths:
        return

    if target.exists():
        schema = pq.ParquetFile(target).schema_arrow
    else:
        schema = pq.ParquetFile(source_paths[0]).schema_arrow

    writer = pq.ParquetWriter(tmp, schema=schema, compression="snappy")
    try:
        if target.exists():
            existing = pq.ParquetFile(target)
            for batch in existing.iter_batches(batch_size=batch_rows):
                writer.write_table(_align_table_to_schema(pa.Table.from_batches([batch]), schema))

        for path in source_paths:
            part = pq.ParquetFile(path)
            for batch in part.iter_batches(batch_size=batch_rows):
                writer.write_table(_align_table_to_schema(pa.Table.from_batches([batch]), schema))
    finally:
        writer.close()

    tmp.replace(target)
    if not keep_shards:
        shutil.rmtree(_year_shard_dir(year), ignore_errors=True)


def backfill_year(
    year: int,
    plan_y: pd.DataFrame,
    qm: QuotaManager,
    batch_size: int,
    retries: int,
    sleep_seconds: float,
    flush_rows: int,
    merge_batch_rows: int,
    keep_shards: bool,
    max_groups: int | None = None,
) -> dict:
    if plan_y.empty:
        return {
            "year": int(year),
            "groups": 0,
            "interval_rows": 0,
            "api_batches": 0,
            "empty_batches": 0,
            "fetched_rows": 0,
            "flushes": 0,
            "shards": 0,
            "written": False,
        }

    _reset_year_workspace(year)
    groups = list(plan_y.groupby(["start", "end"], sort=True)["secu_code"].agg(list).items())
    if max_groups is not None:
        groups = groups[:max_groups]

    frames: list[pd.DataFrame] = []
    shard_paths: list[Path] = []
    buffered_rows = 0
    flushes = 0
    fetched_rows = 0
    empty_batches = 0
    api_batches = 0

    print(f"\n{'=' * 60}")
    print(f"{year}: gap backfill groups={len(groups)}, interval_rows={len(plan_y)}")
    print(f"{'=' * 60}", flush=True)

    for idx, ((start, end), codes) in enumerate(groups, 1):
        codes = sorted(set(codes))
        for batch_codes in _chunk(codes, batch_size):
            df = _fetch_with_retry(qm, batch_codes, start, end, retries, sleep_seconds)
            api_batches += 1
            if df is None or df.empty:
                empty_batches += 1
                continue
            frames.append(df)
            buffered_rows += len(df)
            fetched_rows += len(df)
            if buffered_rows >= flush_rows:
                merged = pd.concat(frames, ignore_index=True)
                flushes += 1
                shard_path = _write_shard(merged, year, flushes)
                shard_paths.append(shard_path)
                print(
                    f"    shard {flushes}: rows={len(merged):,}, "
                    f"total_fetched={fetched_rows:,}",
                    flush=True,
                )
                frames.clear()
                buffered_rows = 0
        if idx % 25 == 0 or idx == len(groups):
            print(
                f"  [{idx}/{len(groups)}] groups, frames={len(frames)}, "
                f"fetched_rows={fetched_rows:,}",
                flush=True,
            )

    if frames:
        merged = pd.concat(frames, ignore_index=True)
        flushes += 1
        shard_path = _write_shard(merged, year, flushes)
        shard_paths.append(shard_path)
        print(
            f"    shard {flushes}: rows={len(merged):,}, total_fetched={fetched_rows:,}",
            flush=True,
        )
    else:
        merged = pd.DataFrame()

    if shard_paths:
        print(f"{year}: stream merging {len(shard_paths)} shard(s) into annual parquet", flush=True)
        _stream_merge_year(year, shard_paths, merge_batch_rows, keep_shards)

    return {
        "year": int(year),
        "groups": len(groups),
        "interval_rows": int(len(plan_y)),
        "api_batches": api_batches,
        "empty_batches": empty_batches,
        "fetched_rows": int(fetched_rows),
        "flushes": int(flushes),
        "shards": int(len(shard_paths)),
        "written": bool(shard_paths),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Backfill cn_cs_quote_1m gap inventory")
    ap.add_argument("--inventory", type=Path, default=DEFAULT_INVENTORY)
    ap.add_argument("--start-year", type=int, default=2010)
    ap.add_argument("--end-year", type=int, default=2026)
    ap.add_argument("--batch-size", type=int, default=50)
    ap.add_argument("--flush-rows", type=int, default=500_000)
    ap.add_argument("--merge-batch-rows", type=int, default=2_000_000)
    ap.add_argument("--refresh-current-gaps", action="store_true")
    ap.add_argument("--keep-shards", action="store_true")
    ap.add_argument("--retries", type=int, default=6)
    ap.add_argument("--sleep", type=float, default=5.0)
    ap.add_argument("--force", action="store_true", help="rerun completed years")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-groups", type=int, default=None, help="debug/smoke: cap groups per year")
    args = ap.parse_args()

    if not args.inventory.exists():
        raise FileNotFoundError(args.inventory)

    inventory = pd.read_parquet(args.inventory)
    required = {"secu_code", "gap_start", "gap_end"}
    missing = required - set(inventory.columns)
    if missing:
        raise ValueError(f"inventory missing columns: {sorted(missing)}")

    plan = _split_inventory_by_year(inventory, args.start_year, args.end_year)
    summary = _year_summary(plan)
    print("gap backfill plan:")
    if summary.empty:
        print("  empty plan")
    else:
        print(summary.to_string(index=False))
    if args.dry_run:
        return

    progress = _load_progress()
    completed = set(progress.get("completed_years", []))
    qm = QuotaManager()

    for year in sorted(plan["year"].unique()):
        year_s = str(year)
        if year_s in completed and not args.force:
            print(f"\n{year}: already completed, skip (--force rerun)")
            continue

        plan_y = plan[plan["year"] == year].copy()
        if args.refresh_current_gaps:
            plan_y = refresh_remaining_plan(year, plan_y, args.merge_batch_rows)

        stats = backfill_year(
            year,
            plan_y,
            qm,
            args.batch_size,
            args.retries,
            args.sleep,
            args.flush_rows,
            args.merge_batch_rows,
            args.keep_shards,
            args.max_groups,
        )
        if args.max_groups is None:
            completed.add(year_s)
            progress["completed_years"] = sorted(completed)
        progress.setdefault("year_stats", {})[year_s] = stats
        _save_progress(progress)
        print(f"{year}: done {stats}", flush=True)

    print("\ncompleted_years:", sorted(completed))
    print("progress:", PROGRESS_PATH)


if __name__ == "__main__":
    main()
