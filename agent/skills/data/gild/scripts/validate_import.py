#!/usr/bin/env python3
"""验证聚源数据导入的完整性。

用法:
    # 验证单个数据集
    .venv/bin/python3 skills/gild/scripts/validate_import.py .data/raw/gild/cn_eq_stock_basicinfo/

    # 验证全部数据集
    .venv/bin/python3 skills/gild/scripts/validate_import.py --all

    # Dry-run（仅检查文件存在性）
    .venv/bin/python3 skills/gild/scripts/validate_import.py --all --dry-run
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))
from common.cache_path import GILD_CACHE as CACHE_DIR

# 数据集定义: {dataset_name: {path_pattern, pk_columns, expected_columns_subset}}
DATASETS = {
    "cn_eq_stock_basicinfo": {
        "pattern": "cn_eq_stock_basicinfo/all.parquet",
        "pk": ["secu_code"],
        "expected_cols": ["secu_code", "secu_abbr", "exchange", "listed_date"],
    },
    "cn_fund_basicinfo": {
        "pattern": "cn_fund_basicinfo/all.parquet",
        "pk": ["secu_code"],
        "expected_cols": ["secu_code", "secu_abbr", "fund_type"],
    },
    "cn_eq_index_basicinfo": {
        "pattern": "cn_eq_index_basicinfo/all.parquet",
        "pk": ["index_code"],
        "expected_cols": ["index_code", "index_abbr", "pub_org"],
    },
    "cn_eq_stock_fininfo_bs": {
        "pattern": "cn_eq_stock_fininfo/bs/MRQ/*.parquet",
        "pk": ["secu_code", "end_date"],
        "expected_cols": ["secu_code", "end_date", "info_pub_date"],
    },
    "cn_eq_stock_fininfo_is": {
        "pattern": "cn_eq_stock_fininfo/is/MRQ/*.parquet",
        "pk": ["secu_code", "end_date"],
        "expected_cols": ["secu_code", "end_date", "info_pub_date"],
    },
    "cn_eq_stock_fininfo_cf": {
        "pattern": "cn_eq_stock_fininfo/cf/MRQ/*.parquet",
        "pk": ["secu_code", "end_date"],
        "expected_cols": ["secu_code", "end_date", "info_pub_date"],
    },
    "cn_fund_portfolio": {
        "pattern": "cn_fund_portfolio/*.parquet",
        "pk": ["fundcode", "reportdate", "serialnumber", "investtype", "stockcode", "infopubldate"],
        "expected_cols": [
            "fundcode",
            "reportdate",
            "stockcode",
            "marketvalue",
            "infopubldate",
            "changeofsharesholding",
        ],
        "nullable_cols": ["changeofsharesholding"],
    },
    "cn_eq_index_members": {
        "pattern": "cn_eq_index_members/all.parquet",
        "pk": ["index_code", "stock_code", "in_date"],
        "expected_cols": ["index_code", "stock_code", "in_date", "out_date", "flag"],
    },
    "cn_eq_index_weight": {
        "pattern": "cn_eq_index_weight/*.parquet",
        "pk": ["index_code", "stock_code", "end_date"],
        "expected_cols": ["index_code", "stock_code", "end_date", "weight"],
    },
    "cn_macro_price_cpi": {
        "pattern": "cn_macro_price/cpi.parquet",
        "pk": ["end_date"],
        "expected_cols": ["end_date", "cpi"],
    },
    "cn_macro_price_ppi": {
        "pattern": "cn_macro_price/ppi.parquet",
        "pk": ["end_date", "index_name"],
        "expected_cols": ["end_date", "index_name", "index_value"],
    },
    "cn_fi_rate": {
        "pattern": "cn_fi_rate/*.parquet",
        "pk": ["end_date", "curve_name", "maturity"],
        "expected_cols": ["end_date", "curve_name", "maturity", "yield_rate"],
    },
}


def validate_dataset(name: str, spec: dict, dry_run: bool = False) -> list[str]:
    """验证单个数据集，返回问题列表。"""
    issues = []
    pattern = spec["pattern"]

    # 查找文件
    if "*" in pattern:
        parts = pattern.split("/")
        base_dir = CACHE_DIR / parts[0] if len(parts) > 1 else CACHE_DIR
        for i, part in enumerate(parts[1:-1], 1):
            base_dir = base_dir / part
        files = sorted(base_dir.glob(parts[-1])) if base_dir.exists() else []
    else:
        f = CACHE_DIR / pattern
        files = [f] if f.exists() else []

    if not files:
        issues.append(f"文件不存在: {pattern}")
        return issues

    print(f"  找到 {len(files)} 个文件")

    if dry_run:
        return issues

    # 检查每个文件
    try:
        import pandas as pd
    except ImportError:
        issues.append("需要 pandas 库")
        return issues

    total_rows = 0
    for f in files:
        try:
            df = pd.read_parquet(f)
            total_rows += len(df)

            # 检查必要列
            missing_cols = [c for c in spec["expected_cols"] if c not in df.columns]
            if missing_cols:
                issues.append(f"  {f.name}: 缺少列 {missing_cols}")

            # 检查主键唯一性
            pk_cols = [c for c in spec["pk"] if c in df.columns]
            if pk_cols:
                dup_count = df.duplicated(subset=pk_cols).sum()
                if dup_count > 0:
                    issues.append(f"  {f.name}: 主键重复 {dup_count} 行 (pk={pk_cols})")

            # 检查空值比例
            nullable_cols = set(spec.get("nullable_cols", []))
            null_check_cols = [c for c in spec["expected_cols"] if c not in nullable_cols]
            null_pct = df[null_check_cols].isnull().mean()
            high_null = null_pct[null_pct > 0.5]
            if len(high_null) > 0:
                for col, pct in high_null.items():
                    issues.append(f"  {f.name}: 列 {col} 空值率 {pct:.1%}")

        except Exception as e:
            issues.append(f"  {f.name}: 读取失败 — {e}")

    print(f"  总行数: {total_rows:,}")
    return issues


def main():
    parser = argparse.ArgumentParser(description="验证聚源数据导入")
    parser.add_argument("path", nargs="?", help="数据集目录路径")
    parser.add_argument("--all", action="store_true", help="验证全部数据集")
    parser.add_argument("--dry-run", action="store_true", help="仅检查文件存在性")
    args = parser.parse_args()

    if not args.all and not args.path:
        parser.print_help()
        return

    # 确定要验证的数据集
    if args.all:
        targets = DATASETS
    else:
        # 根据路径匹配数据集
        p = Path(args.path)
        targets = {}
        for name, spec in DATASETS.items():
            if name in str(p) or spec["pattern"].split("/")[0] in str(p):
                targets[name] = spec
        if not targets:
            print(f"未找到匹配的数据集: {args.path}")
            print(f"可用: {', '.join(DATASETS.keys())}")
            return

    # 验证
    all_issues = {}
    for name, spec in targets.items():
        print(f"\n[{name}]")
        issues = validate_dataset(name, spec, dry_run=args.dry_run)
        if issues:
            all_issues[name] = issues
            for issue in issues:
                print(f"  ❌ {issue}")
        else:
            print(f"  ✅ 通过")

    # 汇总
    print(f"\n{'='*50}")
    total = len(targets)
    failed = len(all_issues)
    print(f"验证完成: {total - failed}/{total} 通过, {failed} 有问题")

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
