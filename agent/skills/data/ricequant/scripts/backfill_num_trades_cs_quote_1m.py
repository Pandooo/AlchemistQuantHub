#!/usr/bin/env python3
"""cn_cs_quote_1m 的 num_trades 列原地回填 (列级修复, 其余列逐字节不动)。

背景: 2010~2025 年分区是历史 manual 1min 包转译段, num_trades 一律为 0.0;
米筐官方自 2021-06-25 起提供分钟成交笔数。本脚本把单独拉取的 num_trades
parts 回填进现有年分区, 不重拉、不改 OHLCV / 成交额。

上游 parts 由 fetch-daily 只拉单列生成 (不合并):

    rq_fetcher.py fetch-daily --dataset cn_cs_quote_1m/.num_trades_staging \
        --start-date 2021-06-25 --end-date 2025-12-31 --frequency 1m \
        --fields num_trades --no-merge

做法 (增量优先第 2 档「原地扩列」): 逐年 → 逐 row-group 读现有表 →
按 (secu_code, datetime) 左连接当日 parts → 仅替换 num_trades → 写 tmp →
逐 row-group 复核「非 num_trades 列与原表完全相等 + 行数相等」→ 原子替换。

- 只替换 parts 中有值 (非 NaN) 的分钟; parts 未覆盖的分钟保留原值 (转译段为 0.0)
- 幂等可续跑: 已回填的年份重跑只是写回相同值; 每年单独原子替换, 中断不留半成品
- 默认保留原文件备份到 <dataset>/.num_trades_backup/, 复核通过且用户确认后再删

用法:
    backfill_num_trades_cs_quote_1m.py --years 2021 2022 --dry-run
    backfill_num_trades_cs_quote_1m.py --years 2021 2022 2023 2024 2025
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


def _project_root() -> Path:
    p = Path.cwd().resolve()
    for cand in (p, *p.parents):
        if (cand / "CLAUDE.md").exists() and (cand / ".data").exists():
            return cand
    raise SystemExit("请在 AQH 项目根目录运行")


ROOT = _project_root()
DATASET_DIR = ROOT / ".data" / "raw" / "ricequant" / "cn_cs_quote_1m"
PARTS_DIR = DATASET_DIR / ".num_trades_staging" / ".daily_parts"
BACKUP_DIR = DATASET_DIR / ".num_trades_backup"
KEY = ["secu_code", "datetime"]


def _load_part(path: Path) -> pd.DataFrame:
    df = pq.read_table(path, columns=["secu_code", "datetime", "num_trades"]).to_pandas()
    df["datetime"] = pd.to_datetime(df["datetime"]).astype("datetime64[ns]")
    dup = df.duplicated(KEY)
    if dup.any():
        raise RuntimeError(f"{path.name}: (secu_code, datetime) 重复 {int(dup.sum())} 行, 拒绝回填")
    return df


def _rg_days(src: pq.ParquetFile) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    ci = src.schema_arrow.get_field_index("datetime")
    out = []
    for i in range(src.num_row_groups):
        st = src.metadata.row_group(i).column(ci).statistics
        out.append((pd.Timestamp(st.min).normalize(), pd.Timestamp(st.max).normalize()))
    return out


def _fill(keys: pd.DataFrame, part: pd.DataFrame) -> np.ndarray:
    m = keys.merge(part, on=KEY, how="left", validate="many_to_one")
    return m["num_trades"].to_numpy()


def backfill_year(year: int, parts: dict[str, Path], dry_run: bool, keep_backup: bool,
                  max_span_days: int = 7) -> dict:
    """两遍回填, 内存峰值 ≈ 单个行组 + 单日 parts:
    ① 横跨多日的行组 (年内回补追加块, 每块覆盖全年) 先收集键, 按天逐个读 parts 匹配, 结果按行组暂存;
    ② 逐行组写出: 按日成块的行组直接合并当日 parts, 跨期行组用 ① 的结果。"""
    year_file = DATASET_DIR / f"{year}.parquet"
    src = pq.ParquetFile(year_file)
    schema = src.schema_arrow
    nt_idx = schema.get_field_index("num_trades")
    nt_type = schema.field("num_trades").type
    other_cols = [c for c in schema.names if c != "num_trades"]
    spans = _rg_days(src)
    cross = [i for i, (lo, hi) in enumerate(spans) if (hi - lo).days > max_span_days]
    stats = {"year": year, "rows": 0, "rows_in_part_days": 0, "matched": 0, "changed": 0,
             "unmatched_local": 0, "cross_rowgroups": len(cross), "days_filled": len(parts)}

    # ① 跨期行组
    cross_new: dict[int, np.ndarray] = {}
    if cross:
        keys = []
        for i in cross:
            k = src.read_row_group(i, columns=KEY).to_pandas()
            k["datetime"] = k["datetime"].astype("datetime64[ns]")
            k["_rg"], k["_pos"] = i, np.arange(len(k))
            keys.append(k)
        kk = pd.concat(keys, ignore_index=True)
        del keys
        kk["_day"] = kk["datetime"].dt.strftime("%Y-%m-%d")
        filled = np.full(len(kk), np.nan)
        for d, idx in kk.groupby("_day").indices.items():
            if d in parts:
                filled[idx] = _fill(kk.iloc[idx][KEY], _load_part(parts[d]))
        for i in cross:
            sel = (kk["_rg"] == i).to_numpy()
            pos = kk.loc[sel, "_pos"].to_numpy()
            arr = np.full(src.metadata.row_group(i).num_rows, np.nan)
            arr[pos] = filled[sel]
            cross_new[i] = arr
        del kk, filled

    tmp, writer = None, None
    if not dry_run:
        fd, tmp_name = tempfile.mkstemp(prefix=f".{year}_numtrades_", suffix=".parquet.tmp", dir=DATASET_DIR)
        os.close(fd)
        tmp = Path(tmp_name)
        writer = pq.ParquetWriter(str(tmp), schema, compression="snappy")
    cache: dict[str, pd.DataFrame] = {}
    try:
        # ② 逐行组
        for rg in range(src.num_row_groups):
            t = src.read_row_group(rg)
            stats["rows"] += len(t)
            days = pc.strftime(pc.floor_temporal(t["datetime"], unit="day"), format="%Y-%m-%d")
            day_np = days.to_numpy(zero_copy_only=False)
            in_days = pd.Series(day_np).isin(parts.keys()).to_numpy()
            if in_days.any():
                if rg in cross_new:
                    new_nt = cross_new[rg]
                else:
                    uniq = [d for d in pc.unique(days).to_pylist() if d in parts]
                    for d in list(cache):
                        if d not in uniq:
                            del cache[d]
                    for d in uniq:
                        if d not in cache:
                            cache[d] = _load_part(parts[d])
                    keys = t.select(KEY).to_pandas()
                    keys["datetime"] = keys["datetime"].astype("datetime64[ns]")
                    new_nt = _fill(keys, pd.concat([cache[d] for d in uniq], ignore_index=True))
                old_nt = t["num_trades"].to_numpy(zero_copy_only=False)
                has = ~pd.isna(new_nt)
                out = np.where(has, new_nt, old_nt)
                stats["rows_in_part_days"] += int(in_days.sum())
                stats["matched"] += int(has.sum())
                stats["unmatched_local"] += int((in_days & ~has).sum())
                stats["changed"] += int((out != old_nt).sum())
                t = t.set_column(nt_idx, "num_trades", pa.array(out, type=nt_type))
            if writer is not None:
                writer.write_table(t)
        if writer is None:
            return stats
        writer.close()
        writer = None

        # 复核: 行数 + schema + 非 num_trades 列逐批完全相等
        new = pq.ParquetFile(tmp)
        if new.metadata.num_rows != src.metadata.num_rows:
            raise RuntimeError(f"{year}: 行数不等 {new.metadata.num_rows} vs {src.metadata.num_rows}")
        if new.schema_arrow != schema:
            raise RuntimeError(f"{year}: schema 漂移")
        n_rows = 0
        for ba, bb in zip(src.iter_batches(columns=other_cols, batch_size=1 << 20),
                          new.iter_batches(columns=other_cols, batch_size=1 << 20)):
            if not pa.Table.from_batches([ba]).equals(pa.Table.from_batches([bb])):
                raise RuntimeError(f"{year}: 非 num_trades 列在第 {n_rows} 行附近不一致, 拒绝替换")
            n_rows += ba.num_rows
        if n_rows != src.metadata.num_rows:
            raise RuntimeError(f"{year}: 复核行数不一致")
        if keep_backup:
            BACKUP_DIR.mkdir(exist_ok=True)
            bak = BACKUP_DIR / f"{year}.parquet"
            if not bak.exists():
                os.link(year_file, bak)   # 硬链接保留旧 inode, 替换后旧内容仍可回退
        os.replace(tmp, year_file)
        tmp = None
        return stats
    finally:
        if writer is not None:
            writer.close()
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--years", type=int, nargs="+", required=True)
    ap.add_argument("--dry-run", action="store_true", help="只统计匹配率, 不写文件")
    ap.add_argument("--no-backup", action="store_true", help="不保留原文件硬链接备份")
    args = ap.parse_args()

    parts = {p.stem: p for p in sorted(PARTS_DIR.glob("*.parquet"))}
    if not parts:
        raise SystemExit(f"未找到 parts: {PARTS_DIR}")
    log = []
    for y in args.years:
        yp = {d: p for d, p in parts.items() if d.startswith(str(y))}
        if not yp:
            print(f"{y}: 无 parts, 跳过")
            continue
        t0 = time.time()
        s = backfill_year(y, yp, args.dry_run, keep_backup=not args.no_backup)
        s["seconds"] = round(time.time() - t0, 1)
        s["match_rate"] = round(s["matched"] / max(s["rows_in_part_days"], 1), 6)
        print(json.dumps(s, ensure_ascii=False), flush=True)
        log.append(s)
    out = DATASET_DIR / ".num_trades_staging" / ("backfill_dryrun.json" if args.dry_run else "backfill_log.json")
    out.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
