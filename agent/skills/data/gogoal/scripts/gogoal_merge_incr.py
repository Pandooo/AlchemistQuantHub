"""GoGoal 增量数据合并工具。

将 incr.parquet 合并到 .data/raw/gogoal/ 的年度文件中。

算法 (truncate-overlap-window):
  1. 读取 incr.parquet
  2. 自动检测日期列和主键列
  3. 按年份拆分增量数据
  4. 每年: 截断重叠窗口 → concat → 去重 → 排序 → 写回

用法:
  .venv/bin/python3 skills/gogoal/scripts/gogoal_merge_incr.py /path/to/staged/
  .venv/bin/python3 skills/gogoal/scripts/gogoal_merge_incr.py .data/raw/gogoal/cn_eq_consensus_roll/
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from common.cache_path import GOGOAL_CACHE  # noqa: E402

# 可能的日期列名 (优先级从高到低)
DATE_COL_CANDIDATES = ["con_date", "create_date", "trade_date", "nav_date", "report_date"]

# 应排除在 PK 检测之外的列
PK_EXCLUDE = {"id", "entrytime", "updatetime", "tmstamp", "stock_name", "sec_name",
              "organ_name", "author_name", "index_name", "title"}


def _detect_date_col(df: pd.DataFrame) -> str | None:
    """自动检测日期列。"""
    for col in DATE_COL_CANDIDATES:
        if col in df.columns:
            return col
    # 兜底: 找第一个含 'date' 的列
    for col in df.columns:
        if "date" in col.lower():
            return col
    return None


def _detect_pk_cols(df: pd.DataFrame, date_col: str) -> list[str]:
    """自动检测主键列 = 实体标识 + 日期 + 可选维度 + 报表/分项类型。"""
    pk = []
    # 实体列: 含 'code' 但不是内部 ID
    for col in df.columns:
        if "code" in col.lower() and col.lower() not in PK_EXCLUDE:
            pk.append(col)
    # 日期列
    if date_col and date_col in df.columns:
        pk.append(date_col)
    # 可选维度列 (如 con_year, report_year, report_quarter, report_type 区分合并/母公司报表)
    for col in df.columns:
        cl = col.lower()
        if cl in ("con_year", "report_year", "report_quarter", "report_type",
                   "statement_type", "is_prediction", "fiscal_year"):
            pk.append(col)
    return pk if pk else list(df.columns[:3])


def _sizeof_fmt(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(num) < 1024:
            return f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} TB"


def merge_dataset(dataset_dir: Path, incr_path: Path | None = None):
    """合并单个数据集的增量数据。"""
    # 查找 incr.parquet
    if incr_path is None:
        incr_path = dataset_dir / "incr.parquet"
    if not incr_path.exists():
        print(f"  跳过 (无 incr.parquet): {dataset_dir.name}")
        return

    print(f"\n─── {dataset_dir.name} ───")
    incr = pd.read_parquet(incr_path)
    if incr.empty:
        print("  增量数据为空，跳过。")
        return

    print(f"  增量: {len(incr)} rows")

    # 检测日期列和主键
    date_col = _detect_date_col(incr)
    if not date_col:
        print("  ✗ 无法检测日期列，跳过。")
        return
    pk_cols = _detect_pk_cols(incr, date_col)
    print(f"  日期列: {date_col}, 主键: {pk_cols}")

    # 确保日期列是 datetime
    if not pd.api.types.is_datetime64_any_dtype(incr[date_col]):
        incr[date_col] = pd.to_datetime(incr[date_col])

    # 增量自身去重
    before = len(incr)
    incr = incr.drop_duplicates(subset=pk_cols, keep="last")
    if len(incr) < before:
        keep_ratio = len(incr) / before if before else 1
        print(f"  增量自身去重: {before} → {len(incr)} (保留 {keep_ratio:.1%})")
        # 安全检查 (新增 2026-05-13, 同 gild_merge_incr): 防 PK 推断不全导致大量误聚合
        if keep_ratio < 0.5:
            raise RuntimeError(
                f"⚠ PK 推断异常: 按 ({','.join(pk_cols)}) 去重保留率 {keep_ratio:.1%} 低于 50%, "
                f"疑似漏识分项维度. merge 中止避免覆盖缓存历史数据。"
                f"请补全 _detect_pk_cols 关键词后重试。"
            )

    # 按年份拆分
    incr["_year"] = incr[date_col].dt.year
    years = sorted(incr["_year"].unique())

    # 确定缓存目录 (如果 dataset_dir 不在 .data/raw/gogoal/ 下，用其相对关系)
    if str(GOGOAL_CACHE) in str(dataset_dir):
        cache_dir = dataset_dir
    else:
        # dataset_dir 可能是 staging 目录，需要映射到 cache
        rel = dataset_dir.name
        cache_dir = GOGOAL_CACHE / rel
        cache_dir.mkdir(parents=True, exist_ok=True)

    merged_total = 0
    for year in years:
        year_incr = incr[incr["_year"] == year].drop(columns=["_year"])
        year_file = cache_dir / f"{year}.parquet"
        min_date = year_incr[date_col].min()

        if year_file.exists():
            existing = pd.read_parquet(year_file)
            if not pd.api.types.is_datetime64_any_dtype(existing[date_col]):
                existing[date_col] = pd.to_datetime(existing[date_col])

            # 截断重叠窗口
            before_len = len(existing)
            existing = existing[existing[date_col] < min_date]
            truncated = before_len - len(existing)

            # 合并
            result = pd.concat([existing, year_incr], ignore_index=True)
        else:
            result = year_incr
            truncated = 0

        # 安全网: PK 去重
        valid_pk = [c for c in pk_cols if c in result.columns]
        if valid_pk:
            result = result.drop_duplicates(subset=valid_pk, keep="last")

        # 排序
        sort_cols = [c for c in pk_cols if c in result.columns]
        if sort_cols:
            result = result.sort_values(sort_cols).reset_index(drop=True)

        # 写回
        result.to_parquet(year_file, compression="zstd", index=False)
        merged_total += len(year_incr)
        print(f"  ✓ {year}: +{len(year_incr)} rows (截断{truncated}), "
              f"合计 {len(result)} rows ({_sizeof_fmt(year_file.stat().st_size)})")

    # 删除 incr.parquet
    if incr_path.parent == cache_dir:
        incr_path.unlink()
        print(f"  已删除 incr.parquet")

    print(f"  合计合并: {merged_total} rows")


def main():
    parser = argparse.ArgumentParser(description="GoGoal 增量数据合并")
    parser.add_argument("path", type=Path, help="数据集目录 (含 incr.parquet) 或顶级目录")
    args = parser.parse_args()

    target = args.path.resolve()
    if not target.exists():
        print(f"错误: 路径不存在 {target}")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  GoGoal Incremental Merge")
    print(f"  输入: {target}")
    print(f"{'='*60}")

    # 如果目标目录直接包含 incr.parquet → 单数据集
    if (target / "incr.parquet").exists():
        merge_dataset(target)
    else:
        # 扫描子目录
        merged_any = False
        for subdir in sorted(target.iterdir()):
            if subdir.is_dir() and (subdir / "incr.parquet").exists():
                merge_dataset(subdir)
                merged_any = True
        if not merged_any:
            print("\n  未发现 incr.parquet 文件。")

    print("\n✅ 合并完成")


if __name__ == "__main__":
    main()
