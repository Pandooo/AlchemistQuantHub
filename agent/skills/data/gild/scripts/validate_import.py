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
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
from data.pipeline.base.cache_path import GILD_CACHE as CACHE_DIR
import yaml

# 旧兼容 fallback。正常验证清单来自 raw_registry / registry-export 快照。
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


def _load_raw_registry() -> dict:
    try:
        from quant_core.state_index.registry_sync import load_raw_registry_from_db

        return load_raw_registry_from_db()
    except Exception:
        snapshot = PROJECT_ROOT / ".data" / "_registry" / "export" / "raw_registry.yaml"
        if not snapshot.exists():
            return {}
        payload = yaml.safe_load(snapshot.read_text(encoding="utf-8")) or {}
        if isinstance(payload.get("datasets"), dict):
            return payload["datasets"]
        if isinstance(payload, dict):
            return {
                str(key): value
                for key, value in payload.items()
                if isinstance(value, dict) and "cache_dir" in value
            }
        return {}


def _normalize_col_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def _doc_column_candidates(spec: dict, column: str) -> list[str]:
    candidates: list[str] = []
    target = _normalize_col_name(column)
    docs: list[Path] = []
    cache_dir = spec.get("cache_dir")
    if cache_dir:
        cache_path = Path(cache_dir)
        docs.extend([cache_path / "README.md", cache_path.parent / "FIELD_INDEX.md"])
    elif spec.get("pattern"):
        first = str(spec["pattern"]).split("/", 1)[0]
        docs.extend([CACHE_DIR / first / "README.md", CACHE_DIR / "FIELD_INDEX.md"])
    for doc in docs:
        if not doc.exists():
            continue
        try:
            text = doc.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line in text.splitlines():
            if not line.lstrip().startswith("|"):
                continue
            cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
            if not any(_normalize_col_name(cell) == target for cell in cells):
                continue
            for cell in cells:
                if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", cell):
                    candidates.append(cell)
    return candidates


def _resolve_column(column: str | None, columns: list[str], spec: dict) -> str | None:
    if not column:
        return column
    if column in columns:
        return column
    norm_map = {_normalize_col_name(col): col for col in columns}
    normalized = _normalize_col_name(column)
    if normalized in norm_map:
        return norm_map[normalized]
    for candidate in _doc_column_candidates(spec, column):
        if candidate in columns:
            return candidate
        normalized_candidate = _normalize_col_name(candidate)
        if normalized_candidate in norm_map:
            return norm_map[normalized_candidate]
    return column


def _registry_specs() -> dict[str, dict]:
    specs: dict[str, dict] = {}
    for key, meta in _load_raw_registry().items():
        if meta.get("source") != "gild" or meta.get("backend") != "parquet":
            continue
        cache_dir = str(meta.get("cache_dir") or "")
        prefix = "gild/"
        if not cache_dir.startswith(prefix):
            continue
        rel = cache_dir.removeprefix(prefix)
        expected = []
        for col in [meta.get("date_col"), meta.get("asset_col"), *(meta.get("unique_key") or [])]:
            if col and col not in expected:
                expected.append(col)
        fields = meta.get("fields")
        if isinstance(fields, dict):
            expected.extend(col for col in fields if col not in expected)
        elif isinstance(fields, list):
            expected.extend(col for col in fields if col not in expected)
        specs[str(key)] = {
            "cache_dir": CACHE_DIR / rel,
            "pk": list(meta.get("unique_key") or []),
            "expected_cols": expected,
        }
    return specs


def _target_specs() -> dict[str, dict]:
    return _registry_specs() or DATASETS


def _matches_requested_path(name: str, spec: dict, requested: Path) -> bool:
    requested_text = str(requested)
    requested_abs = str((PROJECT_ROOT / requested).resolve()) if not requested.is_absolute() else str(requested)
    spec_path = str(spec.get("cache_dir") or spec.get("pattern") or "")
    leaf = str(Path(spec_path).name) if spec_path else ""
    candidates = {
        name,
        name.removeprefix("gild_"),
        spec_path,
        leaf if len(leaf) >= 4 else "",
    }
    if spec.get("cache_dir"):
        try:
            rel_cache = str(Path(spec["cache_dir"]).relative_to(CACHE_DIR))
            candidates.add(rel_cache)
            candidates.add(rel_cache.split("/", 1)[0])
        except ValueError:
            pass
    return any(
        candidate and len(candidate) >= 4
        and (candidate in requested_text or candidate in requested_abs or requested_abs in candidate)
        for candidate in candidates
    )


def _files_for_spec(spec: dict) -> list[Path]:
    if spec.get("cache_dir"):
        cache_dir = Path(spec["cache_dir"])
        if not cache_dir.exists():
            return []
        return sorted(p for p in cache_dir.rglob("*.parquet") if not p.name.startswith("incr"))
    pattern = spec["pattern"]
    if "*" in pattern:
        parts = pattern.split("/")
        base_dir = CACHE_DIR / parts[0] if len(parts) > 1 else CACHE_DIR
        for part in parts[1:-1]:
            base_dir = base_dir / part
        return sorted(base_dir.glob(parts[-1])) if base_dir.exists() else []
    f = CACHE_DIR / pattern
    return [f] if f.exists() else []


def validate_dataset(name: str, spec: dict, dry_run: bool = False) -> list[str]:
    """验证单个数据集，返回问题列表。"""
    issues = []
    files = _files_for_spec(spec)

    if not files:
        issues.append(f"文件不存在: {spec.get('cache_dir') or spec.get('pattern')}")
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
            columns = list(df.columns)
            expected_cols = [
                resolved for resolved in (_resolve_column(c, columns, spec) for c in spec.get("expected_cols", []))
                if resolved
            ]
            pk = [
                resolved for resolved in (_resolve_column(c, columns, spec) for c in spec.get("pk", []))
                if resolved
            ]

            # 检查必要列
            missing_cols = [c for c in expected_cols if c not in df.columns]
            if missing_cols:
                issues.append(f"  {f.name}: 缺少列 {missing_cols}")

            # 检查主键唯一性
            pk_cols = [c for c in pk if c in df.columns]
            if pk_cols:
                dup_count = df.duplicated(subset=pk_cols).sum()
                if dup_count > 0:
                    issues.append(f"  {f.name}: 主键重复 {dup_count} 行 (pk={pk_cols})")

            # 检查空值比例
            nullable_cols = set(spec.get("nullable_cols", []))
            null_check_cols = [c for c in expected_cols if c in df.columns and c not in nullable_cols]
            if null_check_cols:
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
        targets = _target_specs()
    else:
        # 根据路径匹配数据集
        p = Path(args.path)
        targets = {}
        for name, spec in _target_specs().items():
            if _matches_requested_path(name, spec, p):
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
