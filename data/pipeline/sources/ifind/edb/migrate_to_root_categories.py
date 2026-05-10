#!/usr/bin/env python3
"""一次性迁移: 将 EDB 策略碎片 parquet 合并为根分类 parquet。

迁移前:
  edb_data/
  ├── cm_methanol_spot.parquet       (策略专属)
  ├── residual_momentum_global_*.parquet
  ├── adaboost_short_term_timing.parquet
  └── ... (共 27 个文件)

迁移后:
  edb_data/
  ├── china_macro.parquet            M-prefix
  ├── interest_rate.parquet          L-prefix
  ├── global_macro.parquet           G-prefix
  ├── industry_economy.parquet       S-prefix
  └── _migrated_YYYYMMDD/           旧文件备份

用法:
    .venv/bin/python3 data_pipeline/sources/ifind/edb/migrate_to_root_categories.py --dry-run
    .venv/bin/python3 data_pipeline/sources/ifind/edb/migrate_to_root_categories.py
"""
from __future__ import annotations

import argparse
import shutil
from datetime import datetime
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[4]
EDB_DIR = PROJECT_ROOT / ".cache" / "ifind" / "edb_data"

PREFIX_TO_CATEGORY = {
    "M": "china_macro",
    "L": "interest_rate",
    "G": "global_macro",
    "S": "industry_economy",
    "W": "world_economy",
    "Q": "regional_macro",
}

ROOT_CATEGORIES = set(PREFIX_TO_CATEGORY.values())


def scan_existing() -> dict[str, pd.DataFrame]:
    """读取所有现存 parquet 文件，返回 {filename: DataFrame}。"""
    result = {}
    for f in sorted(EDB_DIR.glob("*.parquet")):
        try:
            df = pd.read_parquet(f)
            result[f.name] = df
            print(f"  读取 {f.name}: {len(df)} 行, {df['code'].nunique()} 指标")
        except Exception as e:
            print(f"  ⚠️ 跳过 {f.name}: {e}")
    return result


def merge_and_split(
    file_dfs: dict[str, pd.DataFrame],
) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """合并所有 DataFrame，按 code 前缀拆分到根分类。"""
    all_dfs = list(file_dfs.values())
    if not all_dfs:
        raise RuntimeError("edb_data/ 下无 parquet 文件")

    combined = pd.concat(all_dfs, ignore_index=True)
    before_dedup = len(combined)
    combined = combined.drop_duplicates(subset=["code", "date"], keep="last")
    after_dedup = len(combined)
    dup_count = before_dedup - after_dedup
    if dup_count > 0:
        print(f"\n  去重: {before_dedup} → {after_dedup} ({dup_count} 重复行)")

    combined["date"] = pd.to_datetime(combined["date"], errors="coerce")
    combined["value"] = pd.to_numeric(combined["value"], errors="coerce")

    combined["_prefix"] = combined["code"].str[0]
    combined["_category"] = combined["_prefix"].map(PREFIX_TO_CATEGORY)

    unknown = combined[combined["_category"].isna()]
    warnings = []
    if len(unknown) > 0:
        bad_prefixes = unknown["_prefix"].unique().tolist()
        warnings.append(f"⚠️ {len(unknown)} 行 code 前缀无法映射: {bad_prefixes}")
        combined = combined[combined["_category"].notna()]

    result = {}
    for cat, grp in combined.groupby("_category"):
        df = grp.drop(columns=["_prefix", "_category"]).sort_values(["code", "date"])
        result[cat] = df

    return result, warnings


def validate(
    before: dict[str, pd.DataFrame],
    after: dict[str, pd.DataFrame],
) -> bool:
    """验证迁移后是否数据丢失（全局去重后比较）。"""
    combined_before = pd.concat(before.values(), ignore_index=True)
    combined_before = combined_before.drop_duplicates(subset=["code", "date"], keep="last")
    before_codes = set(combined_before["code"].unique())
    before_pairs = len(combined_before)

    after_codes = set()
    after_pairs = 0
    for df in after.values():
        after_codes.update(df["code"].unique())
        after_pairs += len(df)

    missing_codes = before_codes - after_codes
    ok = True

    if missing_codes:
        print(f"  ❌ 丢失 {len(missing_codes)} 个指标: {sorted(missing_codes)[:10]}")
        ok = False
    else:
        print(f"  ✅ 指标完整: {len(after_codes)} 个")

    if after_pairs < before_pairs:
        print(f"  ❌ 数据行缩水: {before_pairs} → {after_pairs}")
        ok = False
    else:
        print(f"  ✅ 数据行: {before_pairs} (全局去重) = {after_pairs}")

    return ok


def migrate(dry_run: bool = False) -> None:
    print("=" * 60)
    print("EDB 数据迁移: 策略碎片 → 根分类")
    print("=" * 60)

    if not EDB_DIR.exists():
        print(f"❌ 目录不存在: {EDB_DIR}")
        return

    print("\n📂 扫描现有文件...")
    file_dfs = scan_existing()
    if not file_dfs:
        print("无文件需要迁移")
        return

    already_migrated = all(
        f in ROOT_CATEGORIES or f.startswith("_")
        for f in (n.replace(".parquet", "") for n in file_dfs)
    )
    if already_migrated:
        print("\n✅ 已经是根分类结构，无需迁移")
        return

    print("\n🔀 合并 & 按前缀拆分...")
    category_dfs, warnings = merge_and_split(file_dfs)
    for w in warnings:
        print(f"  {w}")

    print("\n📊 迁移后分布:")
    for cat in sorted(category_dfs):
        df = category_dfs[cat]
        print(f"  {cat:20s}: {df['code'].nunique():3d} 指标, {len(df):>8,} 行")

    print("\n🔍 验证数据完整性...")
    ok = validate(file_dfs, category_dfs)
    if not ok:
        print("\n❌ 验证失败，中止迁移")
        return

    if dry_run:
        print("\n🏁 [DRY-RUN] 预览完成，未写入任何文件")
        return

    backup_name = f"_migrated_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    backup_dir = EDB_DIR / backup_name
    backup_dir.mkdir(exist_ok=True)

    print(f"\n📦 备份所有旧文件到 {backup_name}/...")
    for fname in file_dfs:
        src = EDB_DIR / fname
        shutil.move(str(src), str(backup_dir / fname))
        print(f"  {fname} → {backup_name}/{fname}")

    print("\n💾 写入根分类 parquet...")
    for cat, df in category_dfs.items():
        out_path = EDB_DIR / f"{cat}.parquet"
        df.to_parquet(out_path, index=False)
        print(f"  {cat}.parquet: {df['code'].nunique()} 指标, {len(df):,} 行")

    print(f"\n✅ 迁移完成! 旧文件备份在 edb_data/{backup_name}/")


def main():
    parser = argparse.ArgumentParser(description="EDB parquet 迁移: 策略碎片 → 根分类")
    parser.add_argument("--dry-run", action="store_true", help="仅预览不写入")
    args = parser.parse_args()
    migrate(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
