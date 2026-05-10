#!/usr/bin/env python3
"""Wind 增量数据合并脚本 — 本地运行。

将 wind_export.py --incremental 产出的增量包合并到 .data/raw/wind/。
支持两种输入：
  1. wind_import.py 已解包的目录 (含 manifest.json)
  2. 原始 tar.gz 或 bin 分片目录 (自动解包)

工作原理:
  - snapshot 数据: 直接覆盖 .data/raw/wind/ 中对应文件 + 全行去重
  - by_year 增量 (incr.parquet):
    1. 读取增量数据
    2. 按日期列拆分到各年份
    3. 与缓存中对应年份 parquet 合并 (截断重叠区间 + concat)
    4. 基于主键去重 (防止 parquet 无主键约束导致重复)
    5. 写回缓存

用法:
    # 方式一: 先用 wind_import.py 解包，再合并
    .venv/bin/python3 skills/wind/scripts/wind_import.py logs/wind_export --dest /tmp/wind_incr
    .venv/bin/python3 skills/wind/scripts/wind_merge_incr.py /tmp/wind_incr

    # 方式二: 直接传入分片目录 (自动解包到临时目录)
    .venv/bin/python3 skills/wind/scripts/wind_merge_incr.py logs/wind_export
"""
from __future__ import annotations

import json
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))
from common.cache_path import WIND_CACHE as CACHE_DIR


# =============================================================================
# 列名解析工具
# =============================================================================
def _resolve_col(df: pd.DataFrame, col_name: str) -> str | None:
    """模糊匹配列名: 尝试 exact → 去下划线 → 大小写不敏感。"""
    cols = set(df.columns)
    if col_name in cols:
        return col_name
    flat = col_name.replace("_", "")
    for c in cols:
        if c.replace("_", "") == flat:
            return c
    lower = col_name.lower()
    for c in cols:
        if c.lower() == lower:
            return c
    return None


def _detect_pk_cols(df: pd.DataFrame, date_col: str) -> list[str]:
    """自动检测主键列: 实体标识 + 日期 + 调整标志。"""
    cols = list(df.columns)
    pk = []
    _exclude = {"id", "innercode", "companycode", "orgcode", "oid"}

    # Wind 实体列: s_info_windcode / wind_code / windcode 等
    for c in cols:
        cl = c.lower().replace("_", "")
        if (cl.endswith("windcode") or cl == "windcode" or cl.endswith("code")) and cl not in _exclude:
            pk.append(c)

    if date_col not in pk:
        pk.append(date_col)

    # 调整标志列
    for c in cols:
        cl = c.lower().replace("_", "")
        if cl in ("ifadjusted", "statementtype", "reporttype",
                   "periodmark", "mark", "ifmerged"):
            pk.append(c)

    # 序号列
    for c in cols:
        cl = c.lower().replace("_", "")
        if cl in ("serialnumber", "sequencenumber", "rank"):
            pk.append(c)

    return pk


# =============================================================================
# 解包工具
# =============================================================================
def _reassemble_and_extract(src_dir: Path, dest: Path) -> Path:
    """拼接 bin 分片 → 解压 tar.gz → 返回数据根目录。"""
    src_dir = Path(src_dir)
    tarballs = sorted(src_dir.glob("*.tar.gz"))
    parts = sorted(src_dir.glob("*.part*.bin"))

    if parts and not tarballs:
        tar_path = dest / "reassembled.tar.gz"
        print(f"  拼接 {len(parts)} 个分片...", end="", flush=True)
        with open(tar_path, "wb") as out:
            for p in parts:
                out.write(p.read_bytes())
        print(f" {tar_path.stat().st_size / 1024 / 1024:.1f} MB")
        tarballs = [tar_path]

    if not tarballs:
        return src_dir

    for tb in tarballs:
        print(f"  解压 {tb.name}...", end="", flush=True)
        with tarfile.open(tb, "r:gz") as tar:
            tar.extractall(dest)
        print(" OK")

    for candidate in [dest / "manifest.json", dest / "wind" / "manifest.json"]:
        if candidate.exists():
            return candidate.parent

    for d in dest.iterdir():
        if d.is_dir() and (d / "manifest.json").exists():
            return d

    return dest


# =============================================================================
# 去重工具
# =============================================================================
def _dedup_df(df: pd.DataFrame, pk_cols: list[str], label: str) -> pd.DataFrame:
    before = len(df)
    valid_pk = [c for c in pk_cols if c in df.columns]
    if not valid_pk:
        df = df.drop_duplicates(ignore_index=True)
        removed = before - len(df)
        if removed:
            print(f"    {label} 全行去重: {before:,} → {len(df):,} (移除 {removed:,})")
        return df
    df = df.drop_duplicates(subset=valid_pk, keep="last", ignore_index=True)
    removed = before - len(df)
    if removed:
        print(f"    {label} PK去重({','.join(valid_pk)}): "
              f"{before:,} → {len(df):,} (移除 {removed:,})")
    return df


# =============================================================================
# 合并逻辑
# =============================================================================
def merge_by_year(incr_path: Path, meta: dict, cache_dir: Path):
    """将增量 incr.parquet 按年合并到缓存的年份文件中。"""
    raw_date_col = meta["date_col"]
    path_tmpl = meta["path_tmpl"]

    incr_df = pd.read_parquet(incr_path)
    if len(incr_df) == 0:
        print(f"    空数据, 跳过")
        return

    date_col = _resolve_col(incr_df, raw_date_col)
    if date_col is None:
        print(f"    ERROR: 找不到日期列 '{raw_date_col}', 可用列: {list(incr_df.columns)}")
        return
    if date_col != raw_date_col:
        print(f"    列名适配: '{raw_date_col}' → '{date_col}'")

    if not pd.api.types.is_datetime64_any_dtype(incr_df[date_col]):
        incr_df[date_col] = pd.to_datetime(incr_df[date_col])

    pk_cols = _detect_pk_cols(incr_df, date_col)
    incr_df = _dedup_df(incr_df, pk_cols, "增量数据")

    valid_mask = incr_df[date_col].notna()
    years = sorted(incr_df.loc[valid_mask, date_col].dt.year.unique())
    total_merged = 0

    for year in years:
        year_incr = incr_df[incr_df[date_col].dt.year == year].copy()
        cache_file = cache_dir / path_tmpl.format(year=year)

        if cache_file.exists():
            existing = pd.read_parquet(cache_file)
            ex_date_col = _resolve_col(existing, date_col) or date_col
            if ex_date_col != date_col:
                existing = existing.rename(columns={ex_date_col: date_col})
            if not pd.api.types.is_datetime64_any_dtype(existing[date_col]):
                existing[date_col] = pd.to_datetime(existing[date_col])
            before = len(existing)
            cutoff = year_incr[date_col].min()
            existing = existing[existing[date_col] < cutoff]
            dropped = before - len(existing)
            merged = pd.concat([existing, year_incr], ignore_index=True)
            merged = _dedup_df(merged, pk_cols, f"[{year}]合并后")
            print(f"    [{year}] 缓存 {before:,} → 截断重叠 {dropped:,}, "
                  f"新增 {len(year_incr):,} → 合计 {len(merged):,}")
        else:
            merged = year_incr
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            print(f"    [{year}] 新建, {len(merged):,} 行")

        sort_cols = [c for c in pk_cols if c in merged.columns]
        if sort_cols:
            merged = merged.sort_values(sort_cols).reset_index(drop=True)

        try:
            merged.to_parquet(cache_file, engine="pyarrow",
                              compression="zstd", index=False)
        except Exception:
            merged.to_parquet(cache_file, engine="pyarrow",
                              compression="gzip", index=False)
        total_merged += len(merged)

    print(f"    合并完成: {len(years)} 个年份, {total_merged:,} 行")


def copy_snapshot(src_path: Path, cache_dir: Path, rel_path: str):
    """复制 snapshot 文件到缓存 (覆盖)，写入前做全行去重。"""
    dst = cache_dir / rel_path
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        df = pd.read_parquet(src_path)
        before = len(df)
        df = df.drop_duplicates(ignore_index=True)
        removed = before - len(df)
        try:
            df.to_parquet(dst, engine="pyarrow", compression="zstd", index=False)
        except Exception:
            df.to_parquet(dst, engine="pyarrow", compression="gzip", index=False)
        size_mb = dst.stat().st_size / 1024 / 1024
        dup_info = f", 去重 {removed:,}" if removed else ""
        print(f"    → {rel_path} ({len(df):,} 行{dup_info}, {size_mb:.1f} MB)")
    except Exception as e:
        shutil.copy2(src_path, dst)
        size_mb = dst.stat().st_size / 1024 / 1024
        print(f"    → {rel_path} ({size_mb:.1f} MB) [直接复制: {e}]")


# =============================================================================
# 主流程
# =============================================================================
def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    src_input = Path(sys.argv[1])
    if not src_input.exists():
        print(f"ERROR: 路径不存在: {src_input}")
        sys.exit(1)

    manifest_path = None
    temp_dir = None
    data_root = None

    for candidate in [
        src_input / "manifest.json",
        src_input / "wind" / "manifest.json",
    ]:
        if candidate.exists():
            manifest_path = candidate
            data_root = candidate.parent
            break

    if manifest_path is None:
        temp_dir = Path(tempfile.mkdtemp(prefix="wind_incr_"))
        print(f"[解包] {src_input} → {temp_dir}")
        data_root = _reassemble_and_extract(src_input, temp_dir)
        manifest_path = data_root / "manifest.json"

    if not manifest_path or not manifest_path.exists():
        print(f"ERROR: 未找到 manifest.json")
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)
        sys.exit(1)

    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    is_incr = manifest.get("incremental", False)
    lookback = manifest.get("lookback_days")
    incr_meta = manifest.get("incr_meta", {})

    print(f"\n{'='*60}")
    print(f"Wind 数据合并")
    print(f"  来源: {data_root}")
    print(f"  模式: {'增量' if is_incr else '全量'} "
          f"{'(最近 ' + str(lookback) + ' 天)' if lookback else ''}")
    print(f"  缓存: {CACHE_DIR.resolve()}")
    print(f"  数据集: {len(manifest.get('files', []))} 文件, "
          f"{manifest.get('total_rows', 0):,} 行")
    print(f"{'='*60}")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    merged_count = 0
    copied_count = 0

    for file_info in manifest.get("files", []):
        rel_path = file_info["path"]
        src_path = data_root / rel_path

        if not src_path.exists():
            print(f"\n[SKIP] {rel_path} — 文件不存在")
            continue

        is_incr_file = False
        matched_meta = None
        if rel_path.endswith("/incr.parquet"):
            for ds_name, meta in incr_meta.items():
                base = meta["path_tmpl"].split("{year}")[0].rstrip("/")
                if rel_path.startswith(base):
                    is_incr_file = True
                    matched_meta = meta
                    break

        ds_display = rel_path.split("/")[0]
        if is_incr_file and matched_meta:
            print(f"\n[增量合并] {ds_display}")
            try:
                merge_by_year(src_path, matched_meta, CACHE_DIR)
                merged_count += 1
            except Exception as e:
                print(f"    ERROR: {e}")
        else:
            print(f"\n[覆盖] {ds_display}")
            try:
                copy_snapshot(src_path, CACHE_DIR, rel_path)
                copied_count += 1
            except Exception as e:
                print(f"    ERROR: {e}")

    if temp_dir and temp_dir.exists():
        shutil.rmtree(temp_dir, ignore_errors=True)

    print(f"\n{'='*60}")
    print(f"合并完成: {merged_count} 个增量合并, {copied_count} 个直接覆盖")
    print(f"缓存目录: {CACHE_DIR.resolve()}")


if __name__ == "__main__":
    main()
