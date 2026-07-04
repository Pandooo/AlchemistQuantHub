"""Raw 数据源增量合并公共工具。

核心约束:
- partition_col 只负责把 incr.parquet 路由到年度文件。
- pit_col / watermark_col 负责 PIT 版本与增量水位语义。
- merge_key 负责业务去重；未声明时只做保守推断，且大比例去重会回退到全行去重。
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import pandas as pd


COMMON_ALIASES: dict[str, tuple[str, ...]] = {
    "v_date": ("trade_date",),
    "dt": ("trade_date",),
    "trading_date": ("trading_day", "trade_date"),
    "tradingday": ("trading_day", "trade_date"),
    "trade_dt": ("trade_date",),
    "changedt": ("change_dt",),
    "changedate": ("change_date",),
    "end_date": ("enddate",),
    "report_date": ("reportdate",),
    "info_publ_date": ("infopubldate",),
    "info_pub_date": ("infopubldate",),
    "infopubdate": ("infopubldate",),
    "ann_date": ("ann_dt", "infopubldate"),
    "ann_dt": ("ann_dt", "infopubldate"),
    "s_profitnotice_date": ("s_profitnotice_date",),
}

DATE_CANDIDATES = (
    "infopubldate",
    "ann_dt",
    "con_date",
    "create_date",
    "current_create_date",
    "trade_date",
    "trading_day",
    "nav_date",
    "declare_date",
    "report_date",
    "reportdate",
    "report_period",
    "enddate",
    "end_date",
    "change_date",
    "change_dt",
)

PIT_CANDIDATES = (
    "infopubldate",
    "info_pub_date",
    "info_publ_date",
    "ann_dt",
    "s_profitnotice_date",
    "est_dt",
    "declare_date",
    "create_date",
    "current_create_date",
    "appraisal_date",
    "trade_date",
    "trading_day",
)

PK_EXCLUDE = {
    "id",
    "innercode",
    "companycode",
    "orgcode",
    "oid",
    "jsid",
    "objectid",
    "object_id",
    "entrytime",
    "updatetime",
    "tmstamp",
    "secname",
    "sec_name",
    "stockname",
    "stock_name",
    "organname",
    "organ_name",
    "authorname",
    "author_name",
    "indexname",
    "index_name",
    "crncy",
    "crncycode",
    "currency",
    "currencycode",
    "currcode",
    "title",
}

DIMENSION_COLS = {
    "ifadjusted",
    "ifmerged",
    "accountingstandards",
    "enterprisetype",
    "periodmark",
    "mark",
    "statementtype",
    "statement_type",
    "reporttype",
    "report_type",
    "serialnumber",
    "sequence_number",
    "sequencenumber",
    "shserial",
    "shno",
    "rank",
    "investtype",
    "statistype",
    "forecastyear",
    "forecast_year",
    "statisperiod",
    "caldate",
    "forecastobject",
    "infotypecode",
    "standardterm",
    "term",
    "maturity",
    "duration",
    "classification",
    "project",
    "relationtype",
    "relation_type",
    "itemcategory",
    "item_category",
    "itemtype",
    "item_type",
    "itemcode",
    "item_code",
    "subjectcode",
    "subject_code",
    "industrycode",
    "industry_code",
    "areacode",
    "area_code",
    "conyear",
    "con_year",
    "reportyear",
    "report_year",
    "reportquarter",
    "report_quarter",
    "fiscalyear",
    "fiscal_year",
    "isprediction",
    "is_prediction",
}


def to_snake_case(name: str | None) -> str | None:
    """把 SQL 表达式/Oracle 列名尽量转成落地 parquet 的 snake/lower 名。"""
    if not name:
        return None
    name = name.strip().strip('"')
    name = name.split(".")[-1].strip().strip('"')
    if not name:
        return None
    if "_" in name and name == name.lower():
        return name
    if name.isupper() or not any(c.islower() for c in name):
        return name.lower()
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    s = re.sub(r"([a-z\d])([A-Z])", r"\1_\2", s)
    return s.lower()


def _flat(name: str) -> str:
    return name.lower().replace("_", "")


def resolve_col(df: pd.DataFrame, col_name: str | None) -> str | None:
    """在 df 中解析列名，兼容大小写、下划线与历史别名。"""
    if not col_name:
        return None
    cols = list(df.columns)
    candidates = [col_name]
    snake = to_snake_case(col_name)
    if snake and snake not in candidates:
        candidates.append(snake)
    for cand in list(candidates):
        candidates.extend(COMMON_ALIASES.get(cand.lower(), ()))
        candidates.extend(COMMON_ALIASES.get(_flat(cand), ()))

    seen: set[str] = set()
    ordered = []
    for cand in candidates:
        if cand and cand not in seen:
            seen.add(cand)
            ordered.append(cand)

    for cand in ordered:
        if cand in cols:
            return cand
    for cand in ordered:
        flat = cand.replace("_", "")
        for col in cols:
            if col.replace("_", "") == flat:
                return col
    for cand in ordered:
        lower = cand.lower()
        for col in cols:
            if col.lower() == lower:
                return col
    return None


def detect_date_col(df: pd.DataFrame) -> str | None:
    for col in DATE_CANDIDATES:
        resolved = resolve_col(df, col)
        if resolved:
            return resolved
    for col in df.columns:
        if "date" in col.lower() or col.lower().endswith("dt"):
            return col
    return None


def detect_pit_col(df: pd.DataFrame, partition_col: str | None) -> str | None:
    for col in PIT_CANDIDATES:
        resolved = resolve_col(df, col)
        if resolved and resolved != partition_col:
            return resolved
    return partition_col


def normalize_meta(meta: dict[str, Any] | None, df: pd.DataFrame) -> dict[str, Any]:
    """把 v1/v2 manifest 归一到 partition/pit/watermark/merge_key。"""
    meta = dict(meta or {})
    partition_col = (
        meta.get("partition_col")
        or meta.get("biz_date_col")
        or meta.get("date_col")
        or meta.get("ann_date_col")
    )
    partition_col = resolve_col(df, partition_col) or detect_date_col(df)

    if meta.get("preserve_pit_versions") is False or (
        meta.get("snapshot_incr") and not (meta.get("pit_col") or meta.get("ann_date_col"))
    ):
        pit_col = None
    else:
        pit_col = (
            meta.get("pit_col")
            or meta.get("ann_date_col")
            or meta.get("watermark_col")
        )
        pit_col = resolve_col(df, pit_col) or detect_pit_col(df, partition_col)

    watermark_col = meta.get("watermark_col") or pit_col or partition_col
    watermark_col = resolve_col(df, watermark_col) or pit_col or partition_col

    merge_key = (
        meta.get("merge_key")
        or meta.get("dedup_keys")
        or meta.get("primary_key")
        or meta.get("primary_keys")
        or []
    )
    if isinstance(merge_key, str):
        merge_key = [merge_key]

    normalized = dict(meta)
    normalized["partition_col"] = partition_col
    normalized["pit_col"] = pit_col
    normalized["watermark_col"] = watermark_col
    normalized["merge_key"] = merge_key
    return normalized


def ensure_datetime(df: pd.DataFrame, col: str | None) -> None:
    if col and col in df.columns and not pd.api.types.is_datetime64_any_dtype(df[col]):
        df[col] = pd.to_datetime(df[col], errors="coerce")


def _append_unique(target: list[str], value: str | None) -> None:
    if value and value not in target:
        target.append(value)


def resolve_merge_key(df: pd.DataFrame, meta: dict[str, Any], source: str) -> list[str]:
    explicit = []
    for col in meta.get("merge_key", []):
        resolved = resolve_col(df, col)
        if resolved:
            explicit.append(resolved)
    if explicit:
        return list(dict.fromkeys(explicit))

    partition_col = meta.get("partition_col")
    pit_col = meta.get("pit_col")
    pk: list[str] = []
    cols = list(df.columns)

    # 明确业务 ID 优先，但不使用纯内部流水 ID。
    for col in cols:
        cl = _flat(col)
        if cl in {"reportid", "report_id"}:
            _append_unique(pk, col)

    for col in cols:
        cl = _flat(col)
        if cl in PK_EXCLUDE:
            continue
        if (
            cl.endswith("windcode")
            or cl.endswith("code")
            or cl in {"windcode", "stockcode", "stock_code", "secucode", "secu_code",
                      "tradecode", "trade_code", "v_zqdm", "barrid", "locid"}
        ):
            _append_unique(pk, col)

    _append_unique(pk, partition_col)
    if pit_col != partition_col:
        _append_unique(pk, pit_col)

    for col in cols:
        cl = _flat(col)
        if cl in DIMENSION_COLS:
            _append_unique(pk, col)

    if not pk:
        return list(cols)
    return pk


def dedup_df(
    df: pd.DataFrame,
    pk_cols: list[str],
    label: str,
    safety_threshold: float = 0.5,
) -> pd.DataFrame:
    """按主键去重；异常大比例删除时回退全行去重。"""
    original = df
    before = len(df)
    if before == 0:
        return df
    valid_pk = [c for c in pk_cols if c in df.columns]
    if not valid_pk:
        result = df.drop_duplicates(ignore_index=True)
        removed = before - len(result)
        if removed:
            print(f"    {label} 全行去重: {before:,} → {len(result):,} (移除 {removed:,})")
        return result

    result = df.drop_duplicates(subset=valid_pk, keep="last", ignore_index=True)
    removed = before - len(result)
    keep_ratio = len(result) / before
    if removed:
        print(
            f"    {label} PK去重({','.join(valid_pk)}): "
            f"{before:,} → {len(result):,} (移除 {removed:,})"
        )
    if keep_ratio < safety_threshold:
        print(
            f"    ⚠ PK 推断异常: {label} 保留率 {keep_ratio:.1%} "
            f"低于阈值 {safety_threshold:.0%}, 改用全行去重避免误删"
        )
        return original.drop_duplicates(ignore_index=True)
    return result


def _align_existing_columns(existing: pd.DataFrame, meta: dict[str, Any]) -> pd.DataFrame:
    rename: dict[str, str] = {}
    for target in (meta.get("partition_col"), meta.get("pit_col"), meta.get("watermark_col")):
        if not target or target in existing.columns:
            continue
        resolved = resolve_col(existing, target)
        if resolved and resolved != target:
            rename[resolved] = target
    if rename:
        existing = existing.rename(columns=rename)
    return existing


def write_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        df.to_parquet(path, engine="pyarrow", compression="zstd", index=False)
    except Exception:
        normalized = normalize_object_columns_for_parquet(df)
        try:
            normalized.to_parquet(path, engine="pyarrow", compression="zstd", index=False)
        except Exception:
            normalized.to_parquet(path, engine="pyarrow", compression="gzip", index=False)


TEXT_COL_HINTS = (
    "code",
    "abbr",
    "name",
    "type",
    "mark",
    "project",
    "classification",
    "category",
    "source",
    "currency",
    "exchange",
    "market",
    "sector",
    "industry",
    "area",
    "province",
    "city",
    "address",
    "email",
    "website",
    "text",
    "desc",
    "reason",
    "title",
)


def normalize_object_columns_for_parquet(df: pd.DataFrame) -> pd.DataFrame:
    """修复 concat 后 object 列的 pyarrow 类型漂移。

    纯数字字符串转数值；代码、名称、分类等文本列保持 string，避免证券代码被转成整数。
    """
    normalized = df.copy()
    for col in normalized.columns:
        if normalized[col].dtype != object:
            continue
        lower = col.lower()
        if any(hint in lower for hint in TEXT_COL_HINTS):
            normalized[col] = normalized[col].astype("string")
            continue
        non_null = normalized[col].dropna()
        if non_null.empty:
            continue
        converted = pd.to_numeric(normalized[col], errors="coerce")
        if int(converted.notna().sum()) == int(normalized[col].notna().sum()):
            normalized[col] = converted
        else:
            normalized[col] = normalized[col].astype("string")
    return normalized


def merge_by_year(
    incr_path: Path,
    meta: dict[str, Any] | None,
    cache_dir: Path,
    *,
    source: str,
) -> None:
    """按 partition_col 年份把 incr.parquet 合并进 raw 年度文件。"""
    incr_df = pd.read_parquet(incr_path)
    if incr_df.empty:
        print("    空数据, 跳过")
        return

    normalized = normalize_meta(meta, incr_df)
    partition_col = normalized.get("partition_col")
    if not partition_col:
        print(f"    ERROR: 无法识别分区日期列, 可用列: {list(incr_df.columns)}")
        return
    pit_col = normalized.get("pit_col")
    watermark_col = normalized.get("watermark_col")
    path_tmpl = normalized.get("path_tmpl")
    if not path_tmpl:
        print("    ERROR: manifest 缺少 path_tmpl, 无法定位年度文件")
        return

    for col in (partition_col, pit_col, watermark_col):
        ensure_datetime(incr_df, col)

    pk_cols = resolve_merge_key(incr_df, normalized, source)
    print(
        f"    分区列: {partition_col}; PIT列: {pit_col or '-'}; "
        f"水位列: {watermark_col or '-'}; 主键: {pk_cols}"
    )

    incr_df = dedup_df(incr_df, pk_cols, "增量数据")

    valid_mask = incr_df[partition_col].notna()
    invalid_rows = len(incr_df) - int(valid_mask.sum())
    if invalid_rows:
        print(f"    WARNING: {invalid_rows:,} 行分区日期为空, 跳过")
    years = sorted(incr_df.loc[valid_mask, partition_col].dt.year.unique())
    total_written = 0

    for year in years:
        year_incr = incr_df[incr_df[partition_col].dt.year == year].copy()
        cache_file = cache_dir / path_tmpl.format(year=int(year))

        if cache_file.exists():
            existing = pd.read_parquet(cache_file)
            existing = _align_existing_columns(existing, normalized)
            for col in (partition_col, pit_col, watermark_col):
                ensure_datetime(existing, col)
            before = len(existing)
            merged = pd.concat([existing, year_incr], ignore_index=True)
            merged = dedup_df(merged, pk_cols, f"[{int(year)}]合并后")
            removed = before + len(year_incr) - len(merged)
            print(
                f"    [{int(year)}] 缓存 {before:,}, 新增 {len(year_incr):,}, "
                f"去重 {removed:,} → 合计 {len(merged):,}"
            )
        else:
            merged = year_incr
            print(f"    [{int(year)}] 新建, {len(merged):,} 行")

        sort_cols = [c for c in pk_cols if c in merged.columns]
        if sort_cols:
            merged = merged.sort_values(sort_cols).reset_index(drop=True)
        write_parquet(merged, cache_file)
        total_written += len(merged)

    print(f"    合并完成: {len(years)} 个年份, 写入后合计 {total_written:,} 行")


def copy_snapshot(src_path: Path, cache_dir: Path, rel_path: str) -> None:
    dst = cache_dir / rel_path
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        df = pd.read_parquet(src_path)
        before = len(df)
        df = df.drop_duplicates(ignore_index=True)
        removed = before - len(df)
        write_parquet(df, dst)
        size_mb = dst.stat().st_size / 1024 / 1024
        dup_info = f", 去重 {removed:,}" if removed else ""
        print(f"    → {rel_path} ({len(df):,} 行{dup_info}, {size_mb:.1f} MB)")
    except Exception as exc:
        shutil.copy2(src_path, dst)
        size_mb = dst.stat().st_size / 1024 / 1024
        print(f"    → {rel_path} ({size_mb:.1f} MB) [直接复制: {exc}]")


def merge_snapshot_incremental(
    incr_src: Path,
    meta: dict[str, Any],
    cache_dir: Path,
    *,
    source: str,
) -> None:
    all_path = meta["all_path"]
    dst = cache_dir / all_path
    dst.parent.mkdir(parents=True, exist_ok=True)

    new_df = pd.read_parquet(incr_src)
    if new_df.empty:
        print("    SKIP: incr 文件为空")
        return
    normalized = normalize_meta(meta, new_df)
    for col in (normalized.get("partition_col"), normalized.get("pit_col"), normalized.get("watermark_col")):
        ensure_datetime(new_df, col)
    pk_cols = resolve_merge_key(new_df, normalized, source)

    if dst.exists():
        existing = pd.read_parquet(dst)
        existing = _align_existing_columns(existing, normalized)
        for col in (normalized.get("partition_col"), normalized.get("pit_col"), normalized.get("watermark_col")):
            ensure_datetime(existing, col)
        combined = pd.concat([existing, new_df], ignore_index=True)
        before = len(combined)
        combined = dedup_df(combined, pk_cols, "snapshot合并后")
        removed = before - len(combined)
        dup_info = f", 去重 {removed:,}" if removed else ""
        print(f"    +{len(new_df):,} 新行 → {len(combined):,} 合计{dup_info}")
    else:
        combined = dedup_df(new_df, pk_cols, "snapshot增量")
        print(f"    首次写入: {len(combined):,} 行")

    sort_cols = [c for c in pk_cols if c in combined.columns]
    if sort_cols:
        combined = combined.sort_values(sort_cols).reset_index(drop=True)
    write_parquet(combined, dst)
    size_mb = dst.stat().st_size / 1024 / 1024
    print(f"    → {all_path} ({size_mb:.1f} MB)")
