#!/usr/bin/env python3
"""聚源数据导入脚本 — 本地运行。

将 .source/gild_export 中的分片+tar.gz 全部解压、合并碎片、安装到 .data/raw/gild/。
支持同一目录下混合存放 bin 分片和多个 tar.gz 文件，自动合并 H1/H2/chunk 碎片为完整年份。

用法:
    # 标准用法 — 目录下有 bin 分片 + 多个 tar.gz:
    .venv/bin/python3 skills/gild/scripts/gild_import.py .source/gild_export

    # 单个 tar.gz:
    .venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/gild_export.tar.gz

    # 仅验证不导入:
    .venv/bin/python3 skills/gild/scripts/gild_import.py .source/gild_export --verify-only

    # 保留临时目录 (调试用):
    .venv/bin/python3 skills/gild/scripts/gild_import.py .source/gild_export --keep-temp
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
from data.pipeline.base.cache_path import GILD_CACHE as DEFAULT_CACHE_DIR


# =============================================================================
# 1. 发现输入文件
# =============================================================================
def discover_sources(input_path: Path, package: str | None = None) -> tuple[list[Path], list[Path]]:
    """扫描目录，返回 (bin分片列表, tar.gz列表)。"""
    if input_path.is_file():
        if input_path.name.endswith(".tar.gz"):
            return [], [input_path]
        if ".part" in input_path.name:
            input_path = input_path.parent

    if not input_path.is_dir():
        print(f"ERROR: {input_path} 不是有效的目录或文件")
        sys.exit(1)

    parts = sorted(input_path.glob("*.part*.bin"))
    tarballs = sorted(input_path.glob("*.tar.gz"))
    if not parts and not tarballs:
        print(f"ERROR: 在 {input_path} 中未找到 bin 分片或 tar.gz 文件")
        sys.exit(1)
    parts = _select_one_package(parts, package)
    return parts, tarballs


_PART_RE = re.compile(r"^(?P<pkg>.+)\.part\d+\.bin$")


def _select_one_package(parts: list[Path], want: str | None) -> list[Path]:
    """同一目录里可能躺着**两轮**导出的分片。

    分片是裸字节流, 拼接时只按序号排序 —— 两轮混在一起拼出来的 tar 必然坏,
    而且坏在解压才报错, 这时已经浪费了一次完整的导出 + 搬运。包名带时间戳
    (gild_export_YYYYmmdd_HHMMSS.partNNN.bin) 就是为了让这里能区分开。
    """
    groups: dict[str, list[Path]] = {}
    for f in parts:
        m = _PART_RE.match(f.name)
        groups.setdefault(m.group("pkg") if m else "?", []).append(f)
    if want:
        hit = [k for k in groups if want in k]
        if len(hit) != 1:
            print(f"ERROR: --package {want!r} 匹配到 {len(hit)} 个包: {hit or list(groups)}")
            sys.exit(2)
        return sorted(groups[hit[0]])
    if len(groups) <= 1:
        return parts
    print(f"ERROR: 目录里有 {len(groups)} 批不同的导出包, 混在一起拼接必然拼坏:")
    for k, v in sorted(groups.items()):
        mb = sum(f.stat().st_size for f in v) / 1024 / 1024
        print(f"    {k}  —— {len(v)} 片 / {mb:,.0f} MB")
    print("  用 --package <包名片段> 指定装哪一批, 或把另一批移出这个目录。")
    sys.exit(2)


# =============================================================================
# 2. 拼接 + 解压
# =============================================================================
def reassemble_and_extract(parts: list[Path], work_dir: Path) -> Path:
    """拼接 bin 分片 → tar.gz → 解压到 work_dir。"""
    print(f"[拼接] {len(parts)} 个分片...", end="", flush=True)
    tar_gz = work_dir / "reassembled.tar.gz"
    total = 0
    with open(tar_gz, "wb") as out:
        for part in parts:
            data = part.read_bytes()
            out.write(data)
            total += len(data)
    print(f" {total / 1024 / 1024:.1f} MB")
    _extract_tar(tar_gz, work_dir)
    tar_gz.unlink()  # 释放空间


def _extract_tar(tar_gz: Path, dest: Path):
    """解压 tar.gz，自动处理 gild/ 前缀。"""
    print(f"[解压] {tar_gz.name}...", end="", flush=True)
    with tarfile.open(tar_gz, "r:gz") as tar:
        tar.extractall(dest)
    print(" done")


def extract_all(parts: list[Path], tarballs: list[Path], work_dir: Path) -> Path:
    """解压所有来源到统一的 staging 目录。"""
    if parts:
        reassemble_and_extract(parts, work_dir)
    for tb in tarballs:
        _extract_tar(tb, work_dir)

    # 查找 gild/ staging 目录
    for candidate in ["gild", "gild_staging"]:
        staging = work_dir / candidate
        if staging.exists():
            return staging
    return work_dir


# =============================================================================
# 3. 合并碎片 (H1/H2/chunk → 完整年份)
# =============================================================================
_FRAG_RE = re.compile(r"^(\d{4})(H[12](?:_chunk\d+)?)$")


def merge_fragments(staging: Path):
    """扫描所有子目录，将 H1/H2/chunk 碎片合并为完整年份 parquet。"""
    import pyarrow.parquet as pq
    import pyarrow as pa

    dirs_with_frags = set()
    # 第一遍: 发现哪些目录有碎片
    for pf in staging.rglob("*.parquet"):
        if _FRAG_RE.match(pf.stem):
            dirs_with_frags.add(pf.parent)

    if not dirs_with_frags:
        print("[合并] 无碎片需要合并")
        return

    total_merged = 0
    for d in sorted(dirs_with_frags):
        rel_dir = d.relative_to(staging)
        # 按年份分组
        year_files: dict[str, list[Path]] = collections.defaultdict(list)
        for pf in sorted(d.glob("*.parquet")):
            m = _FRAG_RE.match(pf.stem)
            if m:
                year_files[m.group(1)].append(pf)

        for year, files in sorted(year_files.items()):
            target = d / f"{year}.parquet"
            # 如果已有完整年份文件，跳过
            if target.exists() and target not in files:
                print(f"  {rel_dir}/{year}: 已有完整文件，跳过 {len(files)} 个碎片")
                for f in files:
                    f.unlink()
                continue

            print(f"  {rel_dir}/{year}: 合并 {len(files)} 个碎片...", end="", flush=True)
            # 用 pyarrow 流式合并
            tables = []
            for f in sorted(files, key=_fragment_sort_key):
                tables.append(pq.read_table(f))
            merged = pa.concat_tables(tables)
            pq.write_table(merged, target, compression="zstd")
            rows = len(merged)
            size_mb = target.stat().st_size / 1024 / 1024
            print(f" {rows:,} 行, {size_mb:.1f} MB")

            # 删除碎片
            for f in files:
                if f != target:
                    f.unlink()
            total_merged += 1

    print(f"[合并] 完成: {total_merged} 个年份文件")


def _fragment_sort_key(p: Path) -> tuple:
    """排序 key: H1 < H2, chunk01 < chunk02 < ... < chunk10。"""
    stem = p.stem
    m = _FRAG_RE.match(stem)
    if not m:
        return (stem,)
    year = m.group(1)
    suffix = m.group(2)  # e.g. "H1", "H2", "H1_chunk01"
    half = 1 if "H1" in suffix else 2
    chunk_m = re.search(r"chunk(\d+)", suffix)
    chunk_n = int(chunk_m.group(1)) if chunk_m else 0
    return (year, half, chunk_n)


# =============================================================================
# 4. 校验
# =============================================================================
def _staged(staging: Path, rel: str) -> Path:
    """按 manifest 里的相对路径定位落地文件。

    ★ manifest 的 path 可能是**反斜杠**的 —— 导出脚本跑在 Windows 上时
      `str(Path.relative_to())` 产出 `AShareCashFlow\\2018.parquet`, 而 tar 里
      始终是正斜杠。不归一化的话每个文件都判 MISSING (2026-09-17 wind 那轮 1696/1696
      全挂)。
    """
    return staging / rel.replace("\\", "/")


def verify_manifest(staging: Path) -> dict | None:
    """读取并验证 manifest.json (如存在)。"""
    manifest_path = staging / "manifest.json"
    if not manifest_path.exists():
        print("[清单] manifest.json 未找到，跳过完整性校验")
        return None

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    print(f"\n[清单] 导出时间: {manifest.get('export_time', '未知')}")
    print(f"  数据集: {len(manifest.get('datasets', {}))} 个")
    print(f"  文件数: {len(manifest.get('files', []))}")
    print(f"  总行数: {manifest.get('total_rows', 0):,}")

    errors = 0
    absent = []
    checked = 0
    for fi in manifest.get("files", []):
        fpath = _staged(staging, fi["path"])
        if not fpath.exists():
            # 碎片会被 merge_fragments 合并成年份文件, 原分片名就不在了 —— 这是正常的。
            # 但**不能静默跳过**: 之前这里直接 continue, 于是 manifest 路径带反斜杠时
            # 每个文件都"不存在"→一个 MD5 都没校验, 却照样打印"✓ 校验通过" (2026-09-17
            # 发现)。现在把它们计数报出来, 一个都没校到时直接说清楚。
            absent.append(fi["path"])
            continue
        md5 = hashlib.md5(fpath.read_bytes()).hexdigest()
        checked += 1
        if md5 != fi.get("md5", ""):
            print(f"  MD5 MISMATCH: {fi['path']}")
            errors += 1

    total = len(manifest.get("files", []))
    if absent:
        print(f"  · {len(absent)} 个文件未按 manifest 原名落地 (碎片合并后属正常), "
              f"例: {absent[:3]}")
    if errors:
        print(f"  ⚠ {errors} 个文件校验失败")
    elif checked == 0 and total:
        print(f"  ⚠ 一个 MD5 都没校到 (manifest {total} 条全部对不上落地文件) —— "
              f"**这不是校验通过**, 先查 manifest 的 path 写法与实际目录是否一致")
    else:
        print(f"  ✓ 校验通过 ({checked}/{total} 个文件比对了 MD5)")
    return manifest


# =============================================================================
# 5. 安装
# =============================================================================
def _detect_pk_cols(df, date_col: str | None = None) -> list[str]:
    """主键推断 — 与 gild_merge_incr._detect_pk_cols 保持一致 (修复 main_oper_income 类 bug)。

    实体码 + 日期 + 调整标志 + 序号 + 分项维度 (Classification/Project/StatementType 等).
    """
    import re
    cols = list(df.columns)
    pk = []
    _exclude = {"id", "innercode", "companycode", "orgcode", "oid", "jsid"}
    for c in cols:
        cl = c.lower().replace("_", "")
        if cl.endswith("code") and cl not in _exclude:
            pk.append(c)
    if date_col and date_col in cols and date_col not in pk:
        pk.append(date_col)
    for c in cols:
        cl = c.lower().replace("_", "")
        if cl in ("ifadjusted", "ifmerged", "accountingstandards",
                   "enterprisetype", "periodmark", "mark"):
            pk.append(c)
    for c in cols:
        cl = c.lower().replace("_", "")
        if cl in ("serialnumber", "sequencenumber", "shserial", "shno",
                   "investtype"):
            pk.append(c)
    for c in cols:
        cl = c.lower().replace("_", "")
        if cl in ("statistype", "forecastyear", "statisperiod",
                   "caldate", "forecastobject", "infotypecode"):
            pk.append(c)
    for c in cols:
        cl = c.lower().replace("_", "")
        if cl in ("classification", "project", "relationtype",
                   "statementtype", "itemcode", "subjectcode",
                   "industrycode", "areacode"):
            pk.append(c)
    return pk


def _dedup_parquet_safe(pf: Path, safety_threshold: float = 0.5) -> tuple[int, int]:
    """对单个 parquet 做基于 PK 的去重 (写回原文件), 50% 安全阈值。

    返回 (before_rows, after_rows). 若去重后保留率 < safety_threshold, 跳过 (不修改原文件)。
    """
    import pyarrow.parquet as pq
    import pandas as pd

    df = pd.read_parquet(pf)
    before = len(df)
    if before == 0:
        return 0, 0

    # 自动猜 date_col (找以 date/enddate/conditondate 等结尾的列)
    date_col = None
    for c in df.columns:
        cl = c.lower().replace("_", "")
        if cl in ("enddate", "infopubldate", "tradingday", "tradedate",
                   "date", "publishdate", "condate", "createdate"):
            date_col = c
            break

    pk = _detect_pk_cols(df, date_col)
    valid_pk = [c for c in pk if c in df.columns]
    if not valid_pk:
        return before, before  # 无 PK 跳过

    deduped = df.drop_duplicates(subset=valid_pk, keep="last")
    after = len(deduped)
    if after == before:
        return before, after  # 无重复

    keep_ratio = after / before
    if keep_ratio < safety_threshold:
        # 安全检查: 异常去重 → 跳过, 不修改文件, 打印警告
        print(f"    ⚠ {pf.name}: PK({','.join(valid_pk)}) 去重保留率 {keep_ratio:.1%} < {safety_threshold:.0%}, 疑似漏识分项, 跳过去重")
        return before, before

    # 安全, 写回
    import pyarrow as pa
    pq.write_table(pa.Table.from_pandas(deduped, preserve_index=False), pf, compression="zstd")
    return before, after


def install(staging: Path, cache_dir: Path, dedup: bool = False):
    """将合并后的 parquet 文件安装到 .data/raw/gild/。

    Args:
        dedup: 启用 install 后基于 PK 的去重 pass (50% 安全阈值)。
               默认 False 以兼容历史行为; 推荐 True 以清除源端 JOIN 残留重复。
    """
    cache_dir.mkdir(parents=True, exist_ok=True)

    # 远端导出失败时抓的表结构 (_failures/) 随包带回, 供本机改 SQL 用
    fail_src = next((p for p in staging.rglob("_failures") if p.is_dir()), None)
    if fail_src:
        fail_dst = cache_dir / "_failures"
        if fail_dst.exists():
            shutil.rmtree(fail_dst)
        shutil.copytree(fail_src, fail_dst)
        n_f = len(list(fail_dst.glob("*.json")))
        print(f"[失败结构] {n_f} 个 → {fail_dst}")

    parquet_files = sorted(staging.rglob("*.parquet"))
    if not parquet_files:
        print("ERROR: 未找到 parquet 文件")
        return

    print(f"\n[安装] {len(parquet_files)} 个 parquet → {cache_dir}" + (" (含 PK 去重)" if dedup else ""))

    installed = 0
    dedup_stats = []
    for pf in parquet_files:
        rel = pf.relative_to(staging)
        dest = cache_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)

        # 已存在则覆盖
        if dest.exists():
            dest.unlink()

        shutil.copy2(pf, dest)
        size_mb = dest.stat().st_size / 1024 / 1024
        print(f"  {rel} ({size_mb:.1f} MB)")
        installed += 1

        # 可选: install 后 PK 去重 pass (含安全阈值)
        if dedup and dest.suffix == ".parquet" and dest.name != "manifest.json":
            before, after = _dedup_parquet_safe(dest)
            if before != after:
                dedup_stats.append((rel, before, after))

    # 清理 manifest.json
    manifest_dest = cache_dir / "manifest.json"
    if manifest_dest.exists():
        manifest_dest.unlink()

    print(f"\n[完成] {installed} 个文件 → {cache_dir}")
    if dedup_stats:
        print(f"[去重] 处理了 {len(dedup_stats)} 个含重复文件:")
        for rel, b, a in dedup_stats:
            print(f"  {rel}: {b:,} → {a:,} (-{b-a:,})")


# =============================================================================
# 增量合并 (原表镜像, -i N 的包)
# =============================================================================
INCR_DIR = "_incremental"
_WRITING = ".__writing__"


def _year_array(col):
    """分片列 → 年份整数数组。两种真身都要认: 聚源是 Oracle DATE (timestamp),
    万得是 VARCHAR2 的 'YYYYMMDD' 字符串。"""
    import pyarrow as pa
    import pyarrow.compute as pc
    if pa.types.is_temporal(col.type):
        return pc.year(col)
    s = pc.utf8_slice_codeunits(pc.cast(col, pa.string()), 0, 4)
    return pc.cast(s, pa.int32(), safe=False)


def _align_to(tbl, schema):
    """把增量表对齐到本地分片的 schema —— 列顺序、列类型都以本地为准。

    增量与全量走的是同一套「按库类型定 schema」, 正常就该逐列同型; 真对不上时
    **宁可整张表跳过也不落盘**, 否则会把跨年类型漂移 (验收第④道门) 引进来。
    """
    import pyarrow as pa
    cols = []
    for f in schema:
        if f.name in tbl.column_names:
            c = tbl.column(f.name)
            cols.append(c if c.type == f.type else c.cast(f.type))
        else:
            cols.append(pa.nulls(tbl.num_rows, f.type))
    extra = [c for c in tbl.column_names if c not in schema.names]
    if extra:
        raise ValueError(f"增量比本地分片多出列 {extra} —— 库结构变了, 该走全量重导")
    return pa.Table.from_arrays(cols, schema=schema)


def _upsert_shard(path: Path, new_tbl, pk: str) -> tuple[int, int, int]:
    """把 new_tbl 按主键 upsert 进 path。返回 (原有保留行, 被顶替行, 新写入行)。

    流式读旧分片 + 流式写新文件, 内存只占一个 row group —— 单个分片可以有几百万行
    上百列, 整表读进内存会把本机 24G 打满。写 .__writing__ 再 rename, 中途被杀
    不会留半截分片 (半截分片会被下一轮当成完整数据)。
    """
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + _WRITING)
        pq.write_table(new_tbl, tmp, compression="zstd")
        tmp.replace(path)
        return 0, 0, new_tbl.num_rows

    pf = pq.ParquetFile(path)
    schema = pf.schema_arrow
    new_tbl = _align_to(new_tbl, schema)
    drop = pa.array(new_tbl.column(pk).to_pylist())
    tmp = path.with_name(path.name + _WRITING)
    kept = replaced = 0
    w = pq.ParquetWriter(tmp, schema, compression="zstd")
    try:
        for batch in pf.iter_batches(batch_size=200_000):
            t = pa.Table.from_batches([batch], schema=schema)
            hit = pc.fill_null(pc.is_in(t.column(pk), value_set=drop), False)
            keep = t.filter(pc.invert(hit))
            replaced += t.num_rows - keep.num_rows
            if keep.num_rows:
                w.write_table(keep)
                kept += keep.num_rows
        w.write_table(new_tbl)
    except BaseException:
        w.close()
        tmp.unlink(missing_ok=True)
        raise
    w.close()
    tmp.replace(path)
    return kept, replaced, new_tbl.num_rows


def merge_incremental_mirror(staging: Path, cache_dir: Path, manifest: dict) -> None:
    """原表镜像布局下的增量合并: 按主键 upsert 回各年份分片。

    ★ 为什么不能"截掉窗口再追加": 增量条件是**更新时间**, 不是分片列 —— 今天
      新披露的 2015 年报, 它的 enddate 在 2015。按 enddate 截窗口既截不到它,
      还会把 2026 分片里本轮没返回的行误删。按主键 upsert 才是对的。
    """
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    inc_dir = staging / INCR_DIR
    files = sorted(inc_dir.glob("*.parquet"))
    pk = (manifest.get("primary_key") or "id").lower()
    ycols = {k: (v or None) for k, v in (manifest.get("year_cols") or {}).items()}
    since = manifest.get("since")
    print(f"\n[增量合并] {len(files)} 张表 · 窗口 {since} 起 "
          f"({manifest.get('lookback_trading_days')} 个交易日) · 主键 {pk} → {cache_dir}")

    skipped, failed, tot_new, tot_rep = [], [], 0, 0
    for f in files:
        table = f.stem
        dst = cache_dir / table
        if not dst.is_dir():
            skipped.append((table, "本地没有这张表 —— 增量只能更新已有的表, 先全量导一次"))
            continue
        tbl = pq.read_table(f)
        if pk not in tbl.column_names:
            skipped.append((table, f"增量文件里没有主键列 {pk}, 无法判断哪行该顶替"))
            continue
        ycol = ycols.get(table)
        single = dst / "all.parquet"
        groups: list[tuple[Path, object]] = []
        if single.exists() or not ycol or ycol not in tbl.column_names:
            if not single.exists() and (ycol and ycol not in tbl.column_names):
                skipped.append((table, f"分片列 {ycol} 不在增量文件里, 无法分回年份"))
                continue
            groups.append((single if single.exists() else dst / "all.parquet", tbl))
        else:
            years = _year_array(tbl.column(ycol))
            known = sorted(int(p.stem) for p in dst.glob("*.parquet") if p.stem.isdigit())
            newest = known[-1] if known else None
            null_mask = pc.is_null(years)
            if pc.any(null_mask).as_py():
                groups.append((dst / f"_null_{ycol}.parquet", tbl.filter(null_mask)))
            for y in sorted({v for v in years.to_pylist() if v is not None}):
                part = tbl.filter(pc.equal(years, y))
                p = dst / f"{y}.parquet"
                if not p.exists() and newest is not None and y < newest:
                    print(f"  ⚠ {table}: {y} 分片本地不存在而本地已有更晚的 {newest} —— "
                          f"这一年当初就没导全, 现在只会落进本轮这 {part.num_rows} 行, "
                          f"不等于完整的 {y} 年。要补全得单独重导这一年。")
                groups.append((p, part))
        try:
            n_new = n_rep = 0
            for path, part in groups:
                if not part.num_rows:
                    continue
                _, rep, wrote = _upsert_shard(path, part, pk)
                n_rep += rep
                n_new += wrote - rep
            tot_new += n_new
            tot_rep += n_rep
            print(f"  ✓ {table:32s} {len(groups)} 个分片 · 新增 {n_new:,} / 顶替 {n_rep:,}")
        except Exception as e:               # noqa: BLE001
            failed.append((table, f"{type(e).__name__}: {str(e)[:160]}"))
            print(f"  ✗ {table}: {type(e).__name__}: {str(e)[:160]}")

    print(f"\n[增量合并完成] 新增 {tot_new:,} 行 / 顶替 {tot_rep:,} 行")
    if skipped:
        print(f"[跳过] {len(skipped)} 张:")
        for t, why in skipped:
            print(f"    · {t}: {why}")
    if failed:
        print(f"[失败] {len(failed)} 张 —— 这些表的本地数据**没有被改动**:")
        for t, why in failed:
            print(f"    ✗ {t}: {why}")
        raise SystemExit(1)


def is_incremental_package(staging: Path, manifest: dict | None) -> bool:
    return bool(manifest and manifest.get("incremental")) or (staging / INCR_DIR).is_dir() or any(
        p.name == "incr.parquet" for p in staging.rglob("*.parquet")
    )


def merge_incremental(staging: Path, cache_dir: Path, manifest: dict | None):
    """两种增量包: 原表镜像的 _incremental/<表>.parquet (现行) 与
    上一代按数据集的 incr.parquet (旧包, 仍能装)。"""
    if (staging / INCR_DIR).is_dir():
        merge_incremental_mirror(staging, cache_dir, manifest or {})
        return
    merge_script = Path(__file__).with_name("gild_merge_incr.py")
    print("\n[增量合并] 上一代 incr.parquet 包, 交给 gild_merge_incr.py")
    subprocess.run([sys.executable, str(merge_script), str(staging)], check=True)


# =============================================================================
# main
# =============================================================================
def main():
    parser = argparse.ArgumentParser(description="聚源数据导入 (本地)")
    parser.add_argument("input", help="包含 bin 分片和/或 tar.gz 的目录")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR,
                        help=f"缓存目录 (默认 {DEFAULT_CACHE_DIR})")
    parser.add_argument("--verify-only", action="store_true",
                        help="仅验证不安装")
    parser.add_argument("--keep-temp", action="store_true",
                        help="保留临时解压目录")
    parser.add_argument("--dedup", action="store_true",
                        help="install 后基于推断 PK 去重 (50%% 安全阈值保护)")
    parser.add_argument("--package",
                        help="目录里有多批导出包时, 指定装哪一批 (包名片段, 如时间戳 20260916)")
    parser.add_argument("--no-merge-incremental", action="store_true",
                        help="增量包仅解压/安装 incr.parquet，不自动合并 (调试用)")
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    parts, tarballs = discover_sources(input_path, args.package)
    print(f"[输入] {len(parts)} 个 bin 分片, {len(tarballs)} 个 tar.gz")

    work_dir = Path(tempfile.mkdtemp(prefix="gild_import_"))
    print(f"[临时] {work_dir}")

    try:
        # 解压所有来源
        staging = extract_all(parts, tarballs, work_dir)

        # 合并碎片
        print(f"\n[合并] 扫描碎片...")
        merge_fragments(staging)

        # 校验
        manifest = verify_manifest(staging)

        if args.verify_only:
            print("\n[VERIFY-ONLY] 校验完成，未安装。")
            return

        if is_incremental_package(staging, manifest) and not args.no_merge_incremental:
            merge_incremental(staging, args.cache_dir, manifest)
        else:
            # 安装
            install(staging, args.cache_dir, dedup=args.dedup)

    finally:
        if not args.keep_temp:
            shutil.rmtree(work_dir, ignore_errors=True)
        else:
            print(f"\n临时目录保留: {work_dir}")


if __name__ == "__main__":
    main()
