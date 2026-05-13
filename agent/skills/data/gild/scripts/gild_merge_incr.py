#!/usr/bin/env python3
"""聚源增量数据合并脚本 — 本地运行。

将 gild_export.py --incremental 产出的增量包合并到 .data/raw/gild/。
支持两种输入：
  1. gild_import.py 已解包的目录 (含 manifest.json)
  2. 原始 tar.gz 或 bin 分片目录 (自动解包)

工作原理:
  - snapshot 数据: 直接覆盖 .data/raw/gild/ 中对应文件 + 全行去重
  - by_year 增量 (incr.parquet):
    1. 读取增量数据
    2. 按日期列拆分到各年份
    3. 与缓存中对应年份 parquet 合并 (截断重叠区间 + concat)
    4. 基于主键去重 (防止 parquet 无主键约束导致重复)
    5. 写回缓存

用法:
    # 方式一: 先用 gild_import.py 解包，再合并
    .venv/bin/python3 skills/gild/scripts/gild_import.py .source/gild_export --dest /tmp/gild_incr
    .venv/bin/python3 skills/gild/scripts/gild_merge_incr.py /tmp/gild_incr

    # 方式二: 直接传入分片目录 (自动解包到临时目录)
    .venv/bin/python3 skills/gild/scripts/gild_merge_incr.py .source/gild_export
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
from common.cache_path import GILD_CACHE as CACHE_DIR


# =============================================================================
# 列名解析工具 — 处理 end_date ↔ enddate 等不一致
# =============================================================================
def _resolve_col(df: pd.DataFrame, col_name: str) -> str | None:
    """模糊匹配列名: 尝试 exact → 去下划线 → 大小写不敏感。"""
    cols = set(df.columns)
    # 1. 精确匹配
    if col_name in cols:
        return col_name
    # 2. 去下划线匹配 (end_date → enddate)
    flat = col_name.replace("_", "")
    for c in cols:
        if c.replace("_", "") == flat:
            return c
    # 3. 大小写不敏感
    lower = col_name.lower()
    for c in cols:
        if c.lower() == lower:
            return c
    return None


def _detect_pk_cols(df: pd.DataFrame, date_col: str) -> list[str]:
    """自动检测主键列: 实体标识 + 日期 + 调整标志 + 序号 + 分项维度。

    检测逻辑:
    - 实体列: *code (secucode/secu_code/fundcode/indexcode/stockcode 等)
      排除内部编码 (id/innercode/companycode) 和组织编码 (orgcode)
    - 日期列: date_col (已确认存在)
    - 调整标志: ifadjusted/ifmerged/accountingstandards 等
    - 序号列: serialnumber/sequencenumber/shserial/shno 等
    - 复合键: statistype/forecastyear/statisperiod 等
    - 分项维度: classification/project/relationtype/statementtype/itemcode 等
      (主营业务构成 / 供应商客户 / 财报附注按科目分项, 同一 enddate 有几十行不同分项)

    ⚠ Bug 历史 (2026-05-13): 该函数曾遗漏 Classification/Project 等分项维度,
    导致 main_oper_income / fininfo/notes_* 等表 merge 时按 (code,date) 误聚合,
    缓存中同一报告期的多分项行被误删 95%+。修复方式: 扩展关键词 + 安全检查。
    """
    cols = list(df.columns)
    pk = []

    # 内部/辅助编码 — 不作为主键
    _exclude = {"id", "innercode", "companycode", "orgcode", "oid", "jsid"}

    # 实体标识列
    for c in cols:
        cl = c.lower().replace("_", "")
        if cl.endswith("code") and cl not in _exclude:
            pk.append(c)

    # 日期列
    if date_col not in pk:
        pk.append(date_col)

    # 调整标志列
    for c in cols:
        cl = c.lower().replace("_", "")
        if cl in ("ifadjusted", "ifmerged", "accountingstandards",
                   "enterprisetype", "periodmark", "mark"):
            pk.append(c)

    # 序号列 (top10 股东的 shserial, 基金持仓的 serialnumber 等)
    for c in cols:
        cl = c.lower().replace("_", "")
        if cl in ("serialnumber", "sequencenumber", "shserial", "shno",
                   "investtype"):
            pk.append(c)

    # 复合键 (一致预期的 statistype + forecastyear 等)
    for c in cols:
        cl = c.lower().replace("_", "")
        if cl in ("statistype", "forecastyear", "statisperiod",
                   "caldate", "forecastobject", "infotypecode"):
            pk.append(c)

    # 分项维度 (主营业务构成的 Classification/Project, 供应商客户的 RelationType,
    # 财报报表类型的 StatementType, 财报附注的 ItemCode/SubjectCode 等)
    for c in cols:
        cl = c.lower().replace("_", "")
        if cl in ("classification", "project", "relationtype",
                   "statementtype", "itemcode", "subjectcode",
                   "industrycode", "areacode"):
            pk.append(c)

    return pk


# =============================================================================
# 解包工具 (精简版，兼容 gild_import.py 的打包格式)
# =============================================================================
def _reassemble_and_extract(src_dir: Path, dest: Path) -> Path:
    """拼接 bin 分片 → 解压 tar.gz → 返回数据根目录。"""
    src_dir = Path(src_dir)

    # 1. 查找 tar.gz 或 bin 分片
    tarballs = sorted(src_dir.glob("*.tar.gz"))
    parts = sorted(src_dir.glob("*.part*.bin"))

    if parts and not tarballs:
        # 拼接 bin 分片为 tar.gz
        tar_path = dest / "reassembled.tar.gz"
        print(f"  拼接 {len(parts)} 个分片...", end="", flush=True)
        with open(tar_path, "wb") as out:
            for p in parts:
                out.write(p.read_bytes())
        print(f" {tar_path.stat().st_size / 1024 / 1024:.1f} MB")
        tarballs = [tar_path]

    if not tarballs:
        return src_dir  # 可能已经是解压后的目录

    # 2. 解压每个 tar.gz
    for tb in tarballs:
        print(f"  解压 {tb.name}...", end="", flush=True)
        with tarfile.open(tb, "r:gz") as tar:
            tar.extractall(dest)
        print(" OK")

    # 3. 定位 manifest.json
    for candidate in [dest / "manifest.json", dest / "gild" / "manifest.json"]:
        if candidate.exists():
            return candidate.parent

    # 尝试子目录
    for d in dest.iterdir():
        if d.is_dir() and (d / "manifest.json").exists():
            return d

    return dest


# =============================================================================
# 去重工具
# =============================================================================
def _dedup_df(df: pd.DataFrame, pk_cols: list[str], label: str,
              safety_threshold: float = 0.5) -> pd.DataFrame:
    """基于主键去重，保留最后出现的行 (增量数据优先)。

    安全检查: 若 PK 去重移除比例 > 1-safety_threshold (默认 50%),
    认为 PK 推断错误 (漏识分项维度), 抛错停止 merge 避免数据被错误覆盖。
    """
    before = len(df)
    if before == 0:
        return df
    # 只用实际存在的列
    valid_pk = [c for c in pk_cols if c in df.columns]
    if not valid_pk:
        # 无法确定主键，做全行去重
        df = df.drop_duplicates(ignore_index=True)
        removed = before - len(df)
        if removed:
            print(f"    {label} 全行去重: {before:,} → {len(df):,} (移除 {removed:,})")
        return df

    df = df.drop_duplicates(subset=valid_pk, keep="last", ignore_index=True)
    removed = before - len(df)
    keep_ratio = len(df) / before

    if removed:
        print(f"    {label} PK去重({','.join(valid_pk)}): "
              f"{before:,} → {len(df):,} (移除 {removed:,})")

    # 安全检查 (新增 2026-05-13): 防止 PK 推断不全导致大量误聚合
    if keep_ratio < safety_threshold:
        raise RuntimeError(
            f"⚠ PK 推断异常: {label} 按 ({','.join(valid_pk)}) 去重保留率 {keep_ratio:.1%} "
            f"低于阈值 {safety_threshold:.0%}, 疑似漏识分项维度 (如 Classification/Project/ItemCode), "
            f"merge 中止避免覆盖缓存历史数据。请补全 _detect_pk_cols 的关键词列表后重试。"
        )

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

    # 解析实际日期列名 (处理 end_date ↔ enddate 等不一致)
    date_col = _resolve_col(incr_df, raw_date_col)
    if date_col is None:
        print(f"    ERROR: 找不到日期列 '{raw_date_col}', 可用列: {list(incr_df.columns)}")
        return
    if date_col != raw_date_col:
        print(f"    列名适配: '{raw_date_col}' → '{date_col}'")

    # 确保日期列是 datetime
    if not pd.api.types.is_datetime64_any_dtype(incr_df[date_col]):
        incr_df[date_col] = pd.to_datetime(incr_df[date_col])

    # 检测主键列
    pk_cols = _detect_pk_cols(incr_df, date_col)

    # 增量数据自身去重
    incr_df = _dedup_df(incr_df, pk_cols, "增量数据")

    # 按年拆分
    valid_mask = incr_df[date_col].notna()
    years = sorted(incr_df.loc[valid_mask, date_col].dt.year.unique())
    total_merged = 0

    for year in years:
        year_incr = incr_df[incr_df[date_col].dt.year == year].copy()
        cache_file = cache_dir / path_tmpl.format(year=year)

        if cache_file.exists():
            existing = pd.read_parquet(cache_file)
            # 解析 existing 中的日期列 (可能命名不同)
            ex_date_col = _resolve_col(existing, date_col) or date_col
            if ex_date_col != date_col:
                existing = existing.rename(columns={ex_date_col: date_col})
            # 确保 existing 的日期列也是 datetime
            if not pd.api.types.is_datetime64_any_dtype(existing[date_col]):
                existing[date_col] = pd.to_datetime(existing[date_col])
            before = len(existing)
            cutoff = year_incr[date_col].min()
            existing = existing[existing[date_col] < cutoff]
            dropped = before - len(existing)
            merged = pd.concat([existing, year_incr], ignore_index=True)
            # 合并后基于主键去重 (安全网)
            merged = _dedup_df(merged, pk_cols, f"[{year}]合并后")
            print(f"    [{year}] 缓存 {before:,} → 截断重叠 {dropped:,}, "
                  f"新增 {len(year_incr):,} → 合计 {len(merged):,}")
        else:
            merged = year_incr
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            print(f"    [{year}] 新建, {len(merged):,} 行")

        # 排序: 用检测到的主键列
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
        # 非 parquet 文件或读取失败，直接复制
        shutil.copy2(src_path, dst)
        size_mb = dst.stat().st_size / 1024 / 1024
        print(f"    → {rel_path} ({size_mb:.1f} MB) [直接复制: {e}]")


def merge_snapshot_incr(incr_src: Path, meta: dict, cache_dir: Path):
    """将 snapshot 增量 incr.parquet 合并到 all.parquet (全行去重, keep='last')。

    meta["all_path"] 是相对于 cache_dir 的目标文件路径 (如 cn_eq_stock_basicinfo/all.parquet)。
    合并策略: concat(existing, incr).drop_duplicates(keep='last')。
    若 all.parquet 不存在 (首次)，直接写入 incr 内容。
    """
    all_path = meta["all_path"]  # 相对路径，如 cn_eq_stock_basicinfo/all.parquet
    dst = cache_dir / all_path
    dst.parent.mkdir(parents=True, exist_ok=True)

    new_df = pd.read_parquet(incr_src)
    if new_df.empty:
        print(f"    SKIP: incr 文件为空")
        return

    if dst.exists():
        existing = pd.read_parquet(dst)
        combined = pd.concat([existing, new_df], ignore_index=True)
        before = len(combined)
        combined = combined.drop_duplicates(ignore_index=True)
        removed = before - len(combined)
        dup_info = f", 去重 {removed:,}" if removed else ""
        print(f"    +{len(new_df):,} 新行 → {len(combined):,} 合计{dup_info}")
    else:
        combined = new_df
        print(f"    首次写入: {len(combined):,} 行")

    try:
        combined.to_parquet(dst, engine="pyarrow", compression="zstd", index=False)
    except Exception:
        combined.to_parquet(dst, engine="pyarrow", compression="gzip", index=False)
    size_mb = dst.stat().st_size / 1024 / 1024
    print(f"    → {all_path} ({size_mb:.1f} MB)")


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

    # 判断输入类型: 已解包目录 vs 原始分片
    manifest_path = None
    temp_dir = None
    data_root = None

    for candidate in [
        src_input / "manifest.json",
        src_input / "gild" / "manifest.json",
    ]:
        if candidate.exists():
            manifest_path = candidate
            data_root = candidate.parent
            break

    if manifest_path is None:
        # 需要解包
        temp_dir = Path(tempfile.mkdtemp(prefix="gild_incr_"))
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
    print(f"聚源数据合并")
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

        # 判断文件类型: by_year 增量 / snapshot 增量 / 全量 snapshot
        is_byyear_incr = False
        is_snapshot_incr = False
        matched_meta = None
        if rel_path.endswith("/incr.parquet"):
            for ds_name, meta in incr_meta.items():
                if meta.get("snapshot_incr"):
                    # snapshot 增量: all_path 的目录前缀匹配
                    base = meta["all_path"].rsplit("/", 1)[0]
                    if rel_path.startswith(base):
                        is_snapshot_incr = True
                        matched_meta = meta
                        break
                else:
                    # by_year 增量: path_tmpl 前缀匹配
                    base = meta["path_tmpl"].split("{year}")[0].rstrip("/")
                    if rel_path.startswith(base):
                        is_byyear_incr = True
                        matched_meta = meta
                        break

        ds_display = rel_path.split("/")[0]
        if is_byyear_incr and matched_meta:
            print(f"\n[增量合并] {ds_display}")
            try:
                merge_by_year(src_path, matched_meta, CACHE_DIR)
                merged_count += 1
            except Exception as e:
                print(f"    ERROR: {e}")
        elif is_snapshot_incr and matched_meta:
            print(f"\n[snapshot 增量合并] {ds_display}")
            try:
                merge_snapshot_incr(src_path, matched_meta, CACHE_DIR)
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

    # 清理临时目录
    if temp_dir and temp_dir.exists():
        shutil.rmtree(temp_dir, ignore_errors=True)

    print(f"\n{'='*60}")
    print(f"合并完成: {merged_count} 个增量合并, {copied_count} 个直接覆盖")
    print(f"缓存目录: {CACHE_DIR.resolve()}")


if __name__ == "__main__":
    main()
