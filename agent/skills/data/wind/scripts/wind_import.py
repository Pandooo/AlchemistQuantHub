#!/usr/bin/env python3
"""Wind 数据导入脚本 — 本地运行。

将邮件收到的 wind_export 分片文件拼接、解压、归档到 .data/raw/wind/。

用法:
    # 将所有分片放在同一目录下，然后运行:
    .venv/bin/python3 skills/wind/scripts/wind_import.py /path/to/received/

    # 如果是单个 tar.gz (未分片):
    .venv/bin/python3 skills/wind/scripts/wind_import.py /path/to/wind_export.tar.gz

    # 指定输出目录:
    .venv/bin/python3 skills/wind/scripts/wind_import.py /path/to/received/ --cache-dir .data/raw/wind

    # 仅验证不导入:
    .venv/bin/python3 skills/wind/scripts/wind_import.py /path/to/received/ --verify-only
"""
from __future__ import annotations

import argparse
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
# parents[1] = skill 根 (agent/skills/data/wind); 同级脚本不从 PROJECT_ROOT 重拼
# "skills/wind/..." —— 那是 data/ 域层插入前的旧布局。
SKILL_ROOT = Path(__file__).resolve().parents[1]
from data.pipeline.base.cache_path import WIND_CACHE as DEFAULT_CACHE_DIR


_PART_RE = re.compile(r"^(?P<pkg>.+)\.part\d+\.bin$")


def _select_one_package(parts: list[Path], want: str | None) -> list[Path]:
    """同一目录里可能躺着**两轮**导出的分片。

    分片是裸字节流, 拼接时只按序号排序 —— 两轮混在一起拼出来的 tar 必然坏,
    而且坏在解压才报错, 这时已经浪费了一次完整的导出 + 搬运。包名带时间戳
    (wind_export_YYYYmmdd_HHMMSS.partNNN.bin) 就是为了让这里能区分开。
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


def find_parts(input_path: Path, package: str | None = None) -> tuple[list[Path], str]:
    """查找分片或 tar.gz 文件，返回 (有序文件列表, 模式)。"""
    if input_path.is_file():
        if input_path.name.endswith(".tar.gz"):
            return [input_path], "single"
        if ".part" in input_path.name:
            input_path = input_path.parent

    if not input_path.is_dir():
        print(f"ERROR: {input_path} 不是有效的目录或文件")
        sys.exit(1)

    # 包名带时间戳后就不该再按固定前缀 glob —— 只按 *.partNNN.bin 收, 再按包分组
    parts = sorted(input_path.glob("*.part*.bin"))
    if parts:
        return _select_one_package(parts, package), "parts"

    tgz = sorted(input_path.glob("*.tar.gz"))
    if tgz:
        return tgz[:1], "single"

    print(f"ERROR: 在 {input_path} 中未找到 wind 导出文件")
    print(f"  期望: *.partNNN.bin 分片 或 *.tar.gz")
    sys.exit(1)


def validate_part_sequence(parts: list[Path]) -> list[Path]:
    """校验分片序列连续，并按 part number 返回。"""
    numbered: dict[int, Path] = {}
    unnumbered: list[Path] = []

    for part in parts:
        match = re.search(r"\.part(\d+)\.bin$", part.name)
        if not match:
            unnumbered.append(part)
            continue

        number = int(match.group(1))
        if number in numbered:
            print(f"ERROR: 分片序号重复: part{number:03d}")
            print(f"  {numbered[number]}")
            print(f"  {part}")
            sys.exit(1)
        numbered[number] = part

    if unnumbered or not numbered:
        print("ERROR: 分片文件名不符合 *.partNNN.bin 约定，无法校验顺序")
        for part in unnumbered:
            print(f"  {part.name}")
        sys.exit(1)

    max_number = max(numbered)
    missing = [number for number in range(1, max_number + 1) if number not in numbered]
    if missing:
        missing_names = ", ".join(f"part{number:03d}" for number in missing)
        print("ERROR: Wind 导出分片不连续，已停止导入")
        print(f"  缺失分片: {missing_names}")
        print("  请补齐缺失文件后重新运行 wind_import.py。")
        sys.exit(1)

    return [numbered[number] for number in range(1, max_number + 1)]


def reassemble(parts: list[Path], mode: str, work_dir: Path) -> Path:
    """拼接分片 → tar.gz。"""
    if mode == "single":
        return parts[0]

    print(f"[拼接] {len(parts)} 个分片...", end="", flush=True)
    tar_gz = work_dir / "reassembled.tar.gz"
    total = 0
    with open(tar_gz, "wb") as out:
        for part in parts:
            data = part.read_bytes()
            out.write(data)
            total += len(data)
    print(f" {total / 1024 / 1024:.1f} MB")
    return tar_gz


def extract(tar_gz: Path, work_dir: Path) -> Path:
    """解压 tar.gz → 返回 staging 目录。"""
    print(f"[解压] {tar_gz.name}...", end="", flush=True)
    with tarfile.open(tar_gz, "r:gz") as tar:
        tar.extractall(work_dir)
    for candidate in ["wind", "wind_staging"]:
        extracted = work_dir / candidate
        if extracted.exists():
            print(f" → {extracted}")
            return extracted
    print(f" → {work_dir}")
    return work_dir


def _staged(staging: Path, rel: str) -> Path:
    """按 manifest 里的相对路径定位落地文件。

    ★ manifest 的 path 可能是**反斜杠**的 —— 导出脚本跑在 Windows 上时
      `str(Path.relative_to())` 产出 `AShareCashFlow\\2018.parquet`, 而 tar 里
      始终是正斜杠。不归一化的话每个文件都判 MISSING (2026-09-17 wind 那轮 1696/1696
      全挂)。
    """
    return staging / rel.replace("\\", "/")


def verify_manifest(staging: Path) -> dict | None:
    """读取并验证 manifest.json。"""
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
    for fi in manifest.get("files", []):
        fpath = _staged(staging, fi["path"])
        if not fpath.exists():
            print(f"  MISSING: {fi['path']}")
            errors += 1
            continue
        md5 = hashlib.md5(fpath.read_bytes()).hexdigest()
        if md5 != fi.get("md5", ""):
            print(f"  MD5 MISMATCH: {fi['path']} (expected {fi['md5']}, got {md5})")
            errors += 1

    if errors:
        print(f"  ⚠ {errors} 个文件校验失败")
        sys.exit(1)
    else:
        print(f"  ✓ 所有文件校验通过")

    return manifest


def install(staging: Path, cache_dir: Path, manifest: dict | None):
    """将 parquet 文件复制到 .data/raw/wind/。"""
    cache_dir.mkdir(parents=True, exist_ok=True)

    parquet_files = sorted(staging.rglob("*.parquet"))
    if not parquet_files:
        print("ERROR: 未找到 parquet 文件")
        return

    print(f"\n[安装] {len(parquet_files)} 个 parquet → {cache_dir}")

    installed = 0
    for pf in parquet_files:
        rel = pf.relative_to(staging)
        dest = cache_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)

        if dest.exists():
            bak = dest.with_suffix(".parquet.bak")
            dest.rename(bak)

        shutil.copy2(pf, dest)
        size_mb = dest.stat().st_size / 1024 / 1024
        print(f"  {rel} ({size_mb:.1f} MB)")
        installed += 1

    print(f"\n[安装] 完成: {installed} 个文件 → {cache_dir}")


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
      新披露的 2015 年报, 它的 REPORT_PERIOD 在 2015。按报告期截窗口既截不到它,
      还会把当年分片里本轮没返回的行误删。按主键 upsert 才是对的。
    """
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    inc_dir = staging / INCR_DIR
    files = sorted(inc_dir.glob("*.parquet"))
    pk = (manifest.get("primary_key") or "object_id").lower()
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
    merge_script = Path(__file__).with_name("wind_merge_incr.py")
    print("\n[增量合并] 上一代 incr.parquet 包, 交给 wind_merge_incr.py")
    subprocess.run([sys.executable, str(merge_script), str(staging)], check=True)


def main():
    parser = argparse.ArgumentParser(description="Wind 数据导入 (本地)")
    parser.add_argument("input", help="分片目录或 tar.gz 文件路径")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR,
                        help=f"缓存目录 (默认 {DEFAULT_CACHE_DIR})")
    parser.add_argument("--verify-only", action="store_true",
                        help="仅验证不安装")
    parser.add_argument("--keep-temp", action="store_true",
                        help="保留临时解压目录")
    parser.add_argument("--package",
                        help="目录里有多批导出包时, 指定装哪一批 (包名片段, 如时间戳 20260916)")
    parser.add_argument("--no-merge-incremental", action="store_true",
                        help="增量包仅解压/安装 incr.parquet，不自动合并 (调试用)")
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    parts, mode = find_parts(input_path, args.package)
    if mode == "parts":
        parts = validate_part_sequence(parts)
    print(f"[输入] 找到 {len(parts)} 个文件 (模式: {mode})")

    work_dir = Path(tempfile.mkdtemp(prefix="wind_import_"))
    print(f"[临时] {work_dir}")

    try:
        tar_gz = reassemble(parts, mode, work_dir)
        staging = extract(tar_gz, work_dir)
        manifest = verify_manifest(staging)

        if args.verify_only:
            print("\n[VERIFY-ONLY] 校验完成，未安装。")
            return

        if is_incremental_package(staging, manifest) and not args.no_merge_incremental:
            merge_incremental(staging, args.cache_dir, manifest)
        else:
            install(staging, args.cache_dir, manifest)

        validate_script = SKILL_ROOT / "scripts" / "validate_import.py"
        if validate_script.exists():
            print(f"\n提示: 运行验证脚本确认数据完整性:")
            print(f"  .venv/bin/python3 {validate_script} --all")

    finally:
        if not args.keep_temp:
            shutil.rmtree(work_dir, ignore_errors=True)
        else:
            print(f"\n临时目录保留: {work_dir}")


if __name__ == "__main__":
    main()
