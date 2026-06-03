#!/usr/bin/env python3
"""验证 Wind 数据导入的完整性。

用法:
    # 验证全部数据集
    .venv/bin/python3 skills/wind/scripts/validate_import.py --all

    # 验证单个数据集
    .venv/bin/python3 skills/wind/scripts/validate_import.py .data/raw/wind/cn_eq_stock_basicinfo/

    # Dry-run（仅检查文件存在性）
    .venv/bin/python3 skills/wind/scripts/validate_import.py --all --dry-run
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
from common.cache_path import WIND_CACHE as CACHE_DIR

DATASETS = {
    "cn_eq_stock_basicinfo": {
        "pattern": "cn_eq_stock_basicinfo/all.parquet",
        "pk": ["wind_code"],
        "expected_cols": ["wind_code", "s_info_name", "s_info_listdate"],
    },
    "cn_eq_stock_mktinfo_1d": {
        "pattern": "cn_eq_stock_mktinfo_1d/*.parquet",
        "pk": ["wind_code", "trade_dt"],
        "expected_cols": ["wind_code", "trade_dt", "s_dq_close", "s_dq_volume"],
    },
    "cn_eq_stock_fininfo_bs": {
        "pattern": "cn_eq_stock_fininfo/bs/MRQ/*.parquet",
        "pk": ["wind_code", "report_period", "statement_type"],
        "expected_cols": ["wind_code", "report_period", "ann_dt"],
    },
    "cn_eq_stock_fininfo_is": {
        "pattern": "cn_eq_stock_fininfo/is/MRQ/*.parquet",
        "pk": ["wind_code", "report_period", "statement_type"],
        "expected_cols": ["wind_code", "report_period", "ann_dt"],
    },
    "cn_eq_stock_fininfo_cf": {
        "pattern": "cn_eq_stock_fininfo/cf/MRQ/*.parquet",
        "pk": ["wind_code", "report_period", "statement_type"],
        "expected_cols": ["wind_code", "report_period", "ann_dt"],
    },
    "cn_eq_stock_finind": {
        "pattern": "cn_eq_stock_finind/*.parquet",
        "pk": ["wind_code", "report_period", "statement_type"],
        "expected_cols": ["wind_code", "report_period"],
    },
    "cn_eq_stock_valinfo": {
        "pattern": "cn_eq_stock_valinfo/*.parquet",
        "pk": ["wind_code", "trade_dt"],
        "expected_cols": ["wind_code", "trade_dt"],
    },
    "cn_eq_stock_capitalization": {
        "pattern": "cn_eq_stock_capitalization/all.parquet",
        "pk": ["wind_code", "change_dt"],
        "expected_cols": ["wind_code"],
    },
    "cn_eq_stock_freefloat": {
        "pattern": "cn_eq_stock_freefloat/all.parquet",
        "pk": ["wind_code"],
        "expected_cols": ["wind_code"],
    },
    "cn_eq_stock_dividinfo": {
        "pattern": "cn_eq_stock_dividinfo/all.parquet",
        "pk": ["wind_code"],
        "expected_cols": ["wind_code"],
    },
    "cn_eq_stock_industries": {
        "pattern": "cn_eq_stock_industries/all.parquet",
        "pk": ["wind_code"],
        "expected_cols": ["wind_code"],
    },
    "cn_eq_stock_consensus": {
        "pattern": "cn_eq_stock_consensus/*.parquet",
        "pk": ["wind_code", "est_dt", "est_report_dt", "consen_data_cycle_typ"],
        "expected_cols": ["wind_code", "est_dt", "est_report_dt"],
    },
    "cn_eq_stock_consensus_rolling": {
        "pattern": "cn_eq_stock_consensus_rolling/*.parquet",
        "pk": ["wind_code", "est_dt", "rolling_type"],
        "expected_cols": ["wind_code", "est_dt", "rolling_type"],
    },
    "cn_eq_stock_profitexpress": {
        "pattern": "cn_eq_stock_profitexpress/*.parquet",
        "pk": ["wind_code", "report_period"],
        "expected_cols": ["wind_code", "report_period", "ann_dt"],
    },
    "cn_eq_stock_profitnotice": {
        "pattern": "cn_eq_stock_profitnotice/*.parquet",
        "pk": ["wind_code", "s_profitnotice_date", "s_profitnotice_period"],
        "expected_cols": ["wind_code"],
    },
    "cn_eq_index_basicinfo": {
        "pattern": "cn_eq_index_basicinfo/all.parquet",
        "pk": ["wind_code"],
        "expected_cols": ["wind_code"],
    },
    "cn_eq_index_mktinfo_1d": {
        "pattern": "cn_eq_index_mktinfo_1d/*.parquet",
        "pk": ["wind_code", "trade_dt"],
        "expected_cols": ["wind_code", "trade_dt", "s_dq_close"],
    },
    "cn_eq_index_members": {
        "pattern": "cn_eq_index_members/all.parquet",
        "pk": ["wind_code", "s_con_windcode", "s_con_indate"],
        "expected_cols": ["wind_code", "s_con_windcode", "s_con_indate"],
    },
    "cn_eq_index_valinfo": {
        "pattern": "cn_eq_index_valinfo/*.parquet",
        "pk": ["wind_code", "trade_dt"],
        "expected_cols": ["wind_code", "trade_dt"],
    },
    "cn_eq_index_wind_industries_mktinfo_1d": {
        "pattern": "cn_eq_index_wind_industries_mktinfo_1d/*.parquet",
        "pk": ["wind_code", "trade_dt"],
        "expected_cols": ["wind_code", "trade_dt", "s_dq_close"],
    },
    "cn_eq_index_wind_members": {
        "pattern": "cn_eq_index_wind_members/all.parquet",
        "pk": ["wind_code", "s_con_windcode", "s_con_indate"],
        "expected_cols": ["wind_code", "s_con_windcode", "s_con_indate"],
    },
    "cn_fund_basicinfo": {
        "pattern": "cn_fund_basicinfo/all.parquet",
        "pk": ["wind_code"],
        "expected_cols": ["wind_code"],
    },
    "cn_fund_nav": {
        "pattern": "cn_fund_nav/*.parquet",
        "pk": ["wind_code", "price_date"],
        "expected_cols": ["wind_code", "price_date", "f_nav_unit"],
    },
    "cn_fund_stock_portfolio": {
        "pattern": "cn_fund_stock_portfolio/*.parquet",
        "pk": ["wind_code", "f_prt_enddate", "s_info_stockwindcode"],
        "expected_cols": ["wind_code", "f_prt_enddate"],
    },
    "cn_fund_asset_portfolio": {
        "pattern": "cn_fund_asset_portfolio/*.parquet",
        "pk": ["wind_code", "f_prt_enddate"],
        "expected_cols": ["wind_code", "f_prt_enddate"],
    },
}


def validate_dataset(name: str, spec: dict, dry_run: bool = False) -> list[str]:
    """验证单个数据集，返回问题列表。"""
    issues = []
    pattern = spec["pattern"]

    if "*" in pattern:
        parts = pattern.split("/")
        base_dir = CACHE_DIR
        for part in parts[:-1]:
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

            missing_cols = [c for c in spec["expected_cols"] if c not in df.columns]
            if missing_cols:
                issues.append(f"  {f.name}: 缺少列 {missing_cols}")

            pk_cols = [c for c in spec["pk"] if c in df.columns]
            if pk_cols:
                dup_count = df.duplicated(subset=pk_cols).sum()
                if dup_count > 0:
                    issues.append(f"  {f.name}: 主键重复 {dup_count} 行 (pk={pk_cols})")

            for col in spec["expected_cols"]:
                if col in df.columns:
                    null_pct = df[col].isnull().mean()
                    if null_pct > 0.5:
                        issues.append(f"  {f.name}: 列 {col} 空值率 {null_pct:.1%}")

        except Exception as e:
            issues.append(f"  {f.name}: 读取失败 — {e}")

    print(f"  总行数: {total_rows:,}")
    return issues


def main():
    parser = argparse.ArgumentParser(description="验证 Wind 数据导入")
    parser.add_argument("path", nargs="?", help="数据集目录路径")
    parser.add_argument("--all", action="store_true", help="验证全部数据集")
    parser.add_argument("--dry-run", action="store_true", help="仅检查文件存在性")
    args = parser.parse_args()

    if not args.all and not args.path:
        parser.print_help()
        return

    if args.all:
        targets = DATASETS
    else:
        p = Path(args.path)
        targets = {}
        for name, spec in DATASETS.items():
            if name in str(p) or spec["pattern"].split("/")[0] in str(p):
                targets[name] = spec
        if not targets:
            print(f"未找到匹配的数据集: {args.path}")
            print(f"可用: {', '.join(DATASETS.keys())}")
            return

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

    print(f"\n{'='*50}")
    total = len(targets)
    failed = len(all_issues)
    print(f"验证完成: {total - failed}/{total} 通过, {failed} 有问题")

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
