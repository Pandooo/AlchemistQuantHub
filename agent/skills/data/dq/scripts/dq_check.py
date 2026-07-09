#!/usr/bin/env python3
"""数据质量检测脚本 — 通用框架，支持 parquet 和数据库数据源。

Usage:
    python dq_check.py full [--source SOURCE] [--stale]
    python dq_check.py incremental [--source SOURCE] [--stale]
"""

from __future__ import annotations

import sys
from pathlib import Path
import re

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

import click
import pandas as pd
import pyarrow.parquet as pq
import yaml
from dataclasses import dataclass
from datetime import date, datetime, timedelta

# ── Constants ────────────────────────────────────────────────────────────────

from data.pipeline.base.cache_path import CACHE_ROOT, DQ_REPORTS_DIR as REPORT_DIR
# 注册源已收口统一状态库 raw_registry 表 (2026-06-10, data/pipeline/registry.yaml 退役)

# ── Data classes ─────────────────────────────────────────────────────────────


@dataclass
class CheckResult:
    name: str       # 检查项 ID
    source: str     # 数据源名
    status: str     # PASS / WARN / FAIL
    summary: str    # 一句话结论
    details: str = ""  # Markdown 详情


# ── Source Registry ──────────────────────────────────────────────────────────
# 从统一状态库 raw_registry 加载; 新数据源经 `state_index registry-import raw <yaml>` 入库即接入质检。


def _load_registry() -> dict[str, dict]:
    """从统一状态库 raw_registry 加载数据源注册表，将 cache_dir 转为绝对路径。"""
    import sys as _sys
    if str(PROJECT_ROOT) not in _sys.path:
        _sys.path.insert(0, str(PROJECT_ROOT))
    try:
        from quant_core.state_index.registry_sync import load_raw_registry_from_db
        raw = load_raw_registry_from_db()
    except Exception as exc:  # noqa: BLE001
        snapshot = PROJECT_ROOT / ".data" / "_registry" / "export" / "raw_registry.yaml"
        if not snapshot.exists():
            click.echo(f"统一状态库不可达: {exc} — 先跑 bin/init_state_db.sh", err=True)
            sys.exit(1)
        payload = yaml.safe_load(snapshot.read_text(encoding="utf-8")) or {}
        if isinstance(payload.get("datasets"), dict):
            raw = payload["datasets"]
        else:
            raw = {
                str(key): value
                for key, value in payload.items()
                if isinstance(value, dict) and "cache_dir" in value
            }
    if not raw:
        click.echo("raw_registry 为空 — 先跑 bin/init_state_db.sh 或 registry-import", err=True)
        sys.exit(1)
    registry: dict[str, dict] = {}
    for key, meta in raw.items():
        meta = dict(meta)
        if meta.get("backend") == "parquet" and "cache_dir" in meta:
            meta["cache_dir"] = CACHE_ROOT / meta["cache_dir"]
        registry[key] = meta
    return registry


SOURCE_REGISTRY = _load_registry()

# ── Utilities ────────────────────────────────────────────────────────────────


def _int_to_date(d: int) -> date:
    s = str(int(d))
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def _date_to_int(d: date) -> int:
    return d.year * 10000 + d.month * 100 + d.day


def _normalize_dates(series: pd.Series) -> list[int]:
    """将日期列统一转为 int 列表 (YYYYMMDD)。"""
    nums = pd.to_numeric(series, errors="coerce").dropna()
    return sorted(nums.astype(int).unique().tolist())


def _date_int_series(series: pd.Series) -> pd.Series:
    """将日期/时间列统一转为 YYYYMMDD int Series。"""
    dt = pd.to_datetime(series, errors="coerce")
    if dt.notna().any():
        return pd.to_numeric(dt.dt.strftime("%Y%m%d"), errors="coerce")
    return pd.to_numeric(series.astype(str).str.replace("-", "", regex=False), errors="coerce")


def _nearest_date(target: int, available: list[int]) -> int | None:
    """在 available 中找最接近 target 的日期。"""
    if not available:
        return None
    try:
        td = _int_to_date(target)
    except (ValueError, IndexError):
        return None
    best = min(available, key=lambda d: abs((_int_to_date(d) - td).days))
    # 偏差超过 30 天则认为无对应期
    if abs((_int_to_date(best) - td).days) > 30:
        return None
    return best


def _list_parquet_files(meta: dict) -> list[Path]:
    """列出数据源的 parquet 文件（按名称排序）。

    排除 incr.parquet / incr_*.parquet — 临时增量包, 数据已合并到年度文件,
    若一起统计会产生虚假重复 (incr 行 × 2 文件 → dq 报告假重复)。
    若同一目录已存在 YYYY.parquet 年度分区, 则年度文件是事实源; 遗留
    data.parquet 等单文件快照不参与 DQ, 避免与年度分区重复计数。
    """
    cache_dir = Path(meta["cache_dir"])
    if not cache_dir.exists():
        return []
    pattern = "**/*.parquet" if meta.get("nested") else "*.parquet"
    files = []
    for f in sorted(cache_dir.glob(pattern)):
        name = f.name
        # 排除 incr.parquet (合并前临时增量, 数据已在年度文件中)
        if name == "incr.parquet" or name.startswith("incr_") or name.endswith(".incr.parquet"):
            continue
        files.append(f)
    if not meta.get("nested"):
        year_files = [f for f in files if re.fullmatch(r"\d{4}\.parquet", f.name)]
        if year_files:
            return year_files
    return files


def _normalize_col_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def _available_parquet_columns(meta: dict) -> list[str]:
    files = _list_parquet_files(meta)
    if not files:
        return []
    try:
        return list(pq.ParquetFile(files[0]).schema.names)
    except Exception:
        try:
            return list(pd.read_parquet(files[0]).columns)
        except Exception:
            return []


def _doc_column_candidates(meta: dict, requested: str) -> list[str]:
    cache_dir = Path(meta.get("cache_dir", ""))
    candidates: list[str] = []
    target = _normalize_col_name(requested)
    for doc in (cache_dir / "README.md", cache_dir.parent / "FIELD_INDEX.md"):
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


def _resolve_column(meta: dict, column: str | None, available_cols: list[str]) -> str | None:
    if not column:
        return column
    if column in available_cols:
        return column
    norm_map = {_normalize_col_name(col): col for col in available_cols}
    normalized = _normalize_col_name(column)
    if normalized in norm_map:
        return norm_map[normalized]
    for candidate in _doc_column_candidates(meta, column):
        if candidate in available_cols:
            return candidate
        normalized_candidate = _normalize_col_name(candidate)
        if normalized_candidate in norm_map:
            return norm_map[normalized_candidate]
    return column


def _resolved_meta(meta: dict) -> dict:
    if meta.get("backend") != "parquet":
        return meta
    available = _available_parquet_columns(meta)
    if not available:
        return meta
    resolved = dict(meta)
    for key in ("date_col", "asset_col"):
        resolved[key] = _resolve_column(meta, meta.get(key), available)
    unique_key = meta.get("unique_key") or []
    if isinstance(unique_key, str):
        unique_key = [unique_key]
    resolved["unique_key"] = [
        col for col in (_resolve_column(meta, col, available) for col in unique_key) if col
    ]
    return resolved


def _get_db_engine():
    """获取数据库引擎，不可用时返回 None。"""
    try:
        from data.pipeline.base.db_connection import get_engine, ping
        if not ping():
            return None
        return get_engine()
    except Exception:
        return None


def _load_db_table(meta: dict, columns: list[str] | None = None) -> pd.DataFrame:
    """从数据库加载表数据。"""
    engine = _get_db_engine()
    if engine is None:
        return pd.DataFrame()
    table = meta["table"]
    cols = ", ".join(columns) if columns else "*"
    try:
        return pd.read_sql(f"SELECT {cols} FROM {table}", engine)
    except Exception as e:
        click.echo(f"  [SKIP] 数据库表 {table} 读取失败: {e}", err=True)
        return pd.DataFrame()


# ── Check [a]: 交易日历交叉检验 ──────────────────────────────────────────────


def _calendar_market_for_exchange(exchange: str) -> str | None:
    """将 registry exchange 映射到 ricequant calendar market。"""
    ex = str(exchange).upper()
    if ex == "HKEX":
        return "hk"
    if ex in {"SSE", "SZSE", "BSE", "CFFEX", "SHFE", "DCE", "CZCE", "INE", "GFEX"}:
        return "cn"
    return None


def check_calendar(key: str, meta: dict) -> CheckResult | None:
    """[a] 与交易日历交叉检验，检测系统性日期缺失。"""
    meta = _resolved_meta(meta)
    exchange = meta.get("exchange")
    if not exchange:
        return None  # 无日历映射，跳过

    # 加载日历 — 优先 ricequant 全市场 calendar，fallback cn legacy / tushare。
    market = _calendar_market_for_exchange(exchange)
    rq_cal_path = CACHE_ROOT / "ricequant" / "trading_calendar" / "calendar.parquet"
    rq_legacy_cal_path = CACHE_ROOT / "ricequant" / "cn_trading_calendar" / "calendar.parquet"
    ts_cal_path = CACHE_ROOT / "tushare" / "calendar" / f"{exchange}.parquet"

    if rq_cal_path.exists():
        cal_df = pd.read_parquet(rq_cal_path)
        if "market" in cal_df.columns and market:
            cal_df = cal_df[cal_df["market"].astype(str).str.lower() == market]
        # trading_date 可能是 object (str) 或 datetime, 统一转 datetime 再格式化
        td = pd.to_datetime(cal_df["trading_date"], errors="coerce").dropna()
        trading_days = set(
            td.dt.strftime("%Y%m%d").astype(int).tolist()
        )
    elif market == "cn" and rq_legacy_cal_path.exists():
        cal_df = pd.read_parquet(rq_legacy_cal_path)
        td = pd.to_datetime(cal_df["trading_date"], errors="coerce").dropna()
        trading_days = set(
            td.dt.strftime("%Y%m%d").astype(int).tolist()
        )
    elif ts_cal_path.exists():
        cal_df = pd.read_parquet(ts_cal_path)
        trading_days = set(cal_df[cal_df["is_open"] == 1]["cal_date"].astype(int).tolist())
    else:
        return CheckResult(
            "calendar", key, "WARN",
            f"日历文件不存在: 尝试 {rq_cal_path}, {rq_legacy_cal_path}, {ts_cal_path}",
        )

    # 收集数据中的所有日期
    date_col = meta.get("date_col")
    if not date_col:
        return CheckResult("calendar", key, "PASS", "快照型或无日期列数据，跳过日历检查")
    data_dates: set[int] = set()

    if meta["backend"] == "parquet":
        for fp in _list_parquet_files(meta):
            try:
                df = pd.read_parquet(fp, columns=[date_col])
                data_dates.update(_normalize_dates(df[date_col]))
            except Exception:
                continue
    else:
        df = _load_db_table(meta, [date_col])
        if df.empty:
            return CheckResult("calendar", key, "WARN", "无法加载数据")
        for _, row in df.iterrows():
            val = row[date_col]
            if val is not None:
                try:
                    if isinstance(val, date):
                        data_dates.add(_date_to_int(val))
                    else:
                        data_dates.add(int(str(val).replace("-", "")))
                except (ValueError, TypeError):
                    continue

    if not data_dates:
        return CheckResult("calendar", key, "WARN", "数据为空")

    # 仅检查数据覆盖范围内的日历
    d_min, d_max = min(data_dates), max(data_dates)
    cal_in_range = {d for d in trading_days if d_min <= d <= d_max}

    missing = sorted(cal_in_range - data_dates)
    extra = sorted(data_dates - trading_days)

    # 构建详情
    details_lines = []
    if missing:
        details_lines.append(f"缺失交易日 ({len(missing)} 个):")
        shown = missing[:20]
        details_lines.append(", ".join(str(d) for d in shown))
        if len(missing) > 20:
            details_lines.append(f"... 共 {len(missing)} 个")
        # 按年分布
        by_year: dict[int, int] = {}
        for d in missing:
            y = d // 10000
            by_year[y] = by_year.get(y, 0) + 1
        details_lines.append("\n按年分布:")
        details_lines.append("| 年份 | 缺失数 |")
        details_lines.append("|------|--------|")
        for y in sorted(by_year):
            details_lines.append(f"| {y} | {by_year[y]} |")
    if extra:
        details_lines.append(f"\n数据中有但日历中无的日期: {len(extra)} 个 (可能是日历不完整)")

    if len(missing) == 0:
        status = "PASS"
        summary = f"无缺失交易日 (范围 {d_min}~{d_max})"
    elif len(missing) <= 5:
        status = "WARN"
        summary = f"缺失 {len(missing)} 个交易日"
    else:
        status = "FAIL"
        summary = f"缺失 {len(missing)} 个交易日"

    return CheckResult("calendar", key, status, summary, "\n".join(details_lines))


# ── Check [b]: 年度数据量趋势 ────────────────────────────────────────────────


def check_volume_trend(key: str, meta: dict) -> CheckResult:
    """[b] 按年度聚合数据量，检测递减趋势。"""
    meta = _resolved_meta(meta)
    yearly: dict[int, int] = {}

    if meta["backend"] == "parquet":
        date_col = meta.get("date_col")
        for fp in _list_parquet_files(meta):
            try:
                year_str = fp.stem
                if year_str.isdigit() and len(year_str) == 4:
                    year = int(year_str)
                    pf = pq.ParquetFile(fp)
                    yearly[year] = yearly.get(year, 0) + pf.metadata.num_rows
                elif year_str.isdigit():
                    # 嵌套目录：从文件名提取年份
                    year = int(year_str[:4])
                    pf = pq.ParquetFile(fp)
                    yearly[year] = yearly.get(year, 0) + pf.metadata.num_rows
                elif date_col:
                    # 非年度分区（如按交易所命名）：读取 date_col 列聚合年份
                    df = pd.read_parquet(fp, columns=[date_col])
                    for val in df[date_col]:
                        try:
                            year = int(str(val)[:4])
                            if 1990 <= year <= 2100:
                                yearly[year] = yearly.get(year, 0) + 1
                        except (ValueError, TypeError):
                            continue
            except Exception:
                continue
    else:
        df = _load_db_table(meta, [meta["date_col"]])
        if df.empty:
            return CheckResult("volume_trend", key, "WARN", "无法加载数据")
        date_col = meta["date_col"]
        for _, row in df.iterrows():
            val = row[date_col]
            try:
                if isinstance(val, date):
                    year = val.year
                else:
                    year = int(str(val).replace("-", "")[:4])
                yearly[year] = yearly.get(year, 0) + 1
            except (ValueError, TypeError):
                continue

    if not yearly:
        return CheckResult("volume_trend", key, "WARN", "无数据")

    # 分析趋势
    years = sorted(yearly.keys())
    lines = ["| 年份 | 记录数 | YOY变化 | 状态 |", "|------|--------|---------|------|"]
    decreases = []
    for i, y in enumerate(years):
        cnt = yearly[y]
        if i == 0:
            yoy = "-"
            st = "-"
        else:
            prev = yearly[years[i - 1]]
            if prev > 0:
                pct = (cnt - prev) / prev * 100
                yoy = f"{pct:+.1f}%"
                if pct < -5:
                    st = "FAIL"
                    decreases.append((y, pct))
                elif pct < 0:
                    st = "WARN"
                    decreases.append((y, pct))
                else:
                    st = "PASS"
            else:
                yoy = "N/A"
                st = "-"
        lines.append(f"| {y} | {cnt:,} | {yoy} | {st} |")

    if not decreases:
        status, summary = "PASS", f"数据量逐年递增 ({years[0]}~{years[-1]})"
    elif any(pct < -5 for _, pct in decreases):
        status = "FAIL"
        yrs = ", ".join(f"{y}({pct:+.1f}%)" for y, pct in decreases)
        summary = f"年度数据量显著递减: {yrs}"
    else:
        status = "WARN"
        yrs = ", ".join(f"{y}({pct:+.1f}%)" for y, pct in decreases)
        summary = f"年度数据量轻微递减: {yrs}"

    return CheckResult("volume_trend", key, status, summary, "\n".join(lines))


# ── Check [c]: 资产数量口径变化 ──────────────────────────────────────────────


def check_asset_count(key: str, meta: dict) -> CheckResult:
    """[c] 最近 5 期的资产数量 + MOM + YOY。"""
    meta = _resolved_meta(meta)
    date_col = meta.get("date_col")
    asset_col = meta.get("asset_col")
    if not date_col or not asset_col:
        return CheckResult("asset_count", key, "PASS", "快照型或无资产列数据，跳过资产趋势检查")

    # 加载数据（最近 2 年的文件或全表）
    if meta["backend"] == "parquet":
        files = _list_parquet_files(meta)
        recent_files = files[-2:] if len(files) >= 2 else files
        frames = []
        for fp in recent_files:
            try:
                frames.append(pd.read_parquet(fp, columns=[date_col, asset_col]))
            except Exception:
                continue
        if not frames:
            return CheckResult("asset_count", key, "WARN", "无法加载数据")
        df = pd.concat(frames, ignore_index=True)
    else:
        df = _load_db_table(meta, [date_col, asset_col])
        if df.empty:
            return CheckResult("asset_count", key, "WARN", "无法加载数据")

    # 标准化日期
    df["_date_int"] = _date_int_series(df[date_col])
    df = df.dropna(subset=["_date_int"])
    df["_date_int"] = df["_date_int"].astype(int)

    # 按日期聚合资产数
    per_date = df.groupby("_date_int")[asset_col].nunique().sort_index()
    all_dates = per_date.index.tolist()
    if len(all_dates) < 2:
        return CheckResult("asset_count", key, "WARN", f"日期数不足 ({len(all_dates)})")

    # 取最近 5 期
    latest_dates = all_dates[-5:]
    latest_counts = [per_date[d] for d in latest_dates]

    # MOM: 约 30 天前
    mom_counts = []
    for d in latest_dates:
        try:
            target = _date_to_int(_int_to_date(d) - timedelta(days=30))
        except (ValueError, IndexError):
            mom_counts.append(None)
            continue
        nd = _nearest_date(target, all_dates)
        mom_counts.append(per_date.get(nd) if nd else None)

    # YOY: 约 365 天前
    yoy_counts = []
    for d in latest_dates:
        try:
            target = _date_to_int(_int_to_date(d) - timedelta(days=365))
        except (ValueError, IndexError):
            yoy_counts.append(None)
            continue
        nd = _nearest_date(target, all_dates)
        yoy_counts.append(per_date.get(nd) if nd else None)

    # 构建表格
    lines = [
        "| 期 | " + " | ".join(str(d) for d in latest_dates) + " |",
        "|---|" + "|".join("---" for _ in latest_dates) + "|",
        "| Latest | " + " | ".join(f"{c:,}" for c in latest_counts) + " |",
        "| MOM | " + " | ".join(f"{c:,}" if c else "-" for c in mom_counts) + " |",
        "| YOY | " + " | ".join(f"{c:,}" if c else "-" for c in yoy_counts) + " |",
    ]

    # 判定：检查 latest 是否有下降趋势
    status = "PASS"
    summary_parts = []

    # 检查 latest 连续下降
    for i in range(1, len(latest_counts)):
        if latest_counts[i] < latest_counts[i - 1]:
            drop_pct = (latest_counts[i - 1] - latest_counts[i]) / latest_counts[i - 1] * 100
            if drop_pct > 1:
                status = "FAIL"
                summary_parts.append(f"最近期资产数下降 {drop_pct:.1f}%")
            elif status != "FAIL":
                status = "WARN"
                summary_parts.append(f"最近期资产数轻微下降")
            break

    # 检查 MOM 趋势
    for i, (lc, mc) in enumerate(zip(latest_counts, mom_counts)):
        if mc and lc < mc:
            drop_pct = (mc - lc) / mc * 100
            if drop_pct > 1 and status != "FAIL":
                status = "WARN"
                summary_parts.append(f"环比下降 {drop_pct:.1f}%")
            break

    if not summary_parts:
        summary = f"资产数量稳定 (最新 {latest_counts[-1]:,})"
    else:
        summary = "; ".join(summary_parts)

    return CheckResult("asset_count", key, status, summary, "\n".join(lines))


# ── Check [d]: 指标数量口径变化 ──────────────────────────────────────────────


def check_column_coverage(key: str, meta: dict) -> CheckResult:
    """[d] 最近 5 期的完全非空列数变化。"""
    meta = _resolved_meta(meta)
    date_col = meta.get("date_col")
    if not date_col:
        return CheckResult("column_coverage", key, "PASS", "快照型数据无日期列，跳过指标趋势检查")

    # 加载最近 1 个文件的全部列
    if meta["backend"] == "parquet":
        files = _list_parquet_files(meta)
        if not files:
            return CheckResult("column_coverage", key, "WARN", "无文件")
        try:
            df = pd.read_parquet(files[-1])
        except Exception as e:
            return CheckResult("column_coverage", key, "WARN", f"读取失败: {e}")
    else:
        df = _load_db_table(meta)
        if df.empty:
            return CheckResult("column_coverage", key, "WARN", "无法加载数据")

    # 标准化日期
    df["_date_int"] = _date_int_series(df[date_col])
    df = df.dropna(subset=["_date_int"])
    df["_date_int"] = df["_date_int"].astype(int)

    all_dates = sorted(df["_date_int"].unique())
    if len(all_dates) < 2:
        return CheckResult("column_coverage", key, "WARN", f"日期数不足 ({len(all_dates)})")

    latest_dates = all_dates[-5:]
    data_cols = [c for c in df.columns if c not in (date_col, "_date_int")]

    # 统计每期的"有数据列数"（至少有 1 个非空值的列）
    coverage_per_date: dict[int, tuple[int, list[str]]] = {}
    for d in latest_dates:
        subset = df[df["_date_int"] == d]
        non_empty_cols = [c for c in data_cols if subset[c].notna().any()]
        empty_cols = [c for c in data_cols if not subset[c].notna().any()]
        coverage_per_date[d] = (len(non_empty_cols), empty_cols)

    counts = [coverage_per_date[d][0] for d in latest_dates]

    # 构建表格
    lines = [
        "| 日期 | 非空列数 | 变化 | 空列 |",
        "|------|---------|------|------|",
    ]
    for i, d in enumerate(latest_dates):
        cnt, empty = coverage_per_date[d]
        diff = f"{cnt - counts[i-1]:+d}" if i > 0 else "-"
        empty_str = ", ".join(empty[:3]) if empty else "-"
        if len(empty) > 3:
            empty_str += f" (+{len(empty)-3})"
        lines.append(f"| {d} | {cnt} | {diff} | {empty_str} |")

    # 判定
    if len(set(counts)) == 1:
        status, summary = "PASS", f"指标数量稳定 ({counts[-1]} 列)"
    elif counts[-1] < max(counts):
        dropped = max(counts) - counts[-1]
        _, empty_cols = coverage_per_date[latest_dates[-1]]
        status = "WARN" if dropped <= 2 else "FAIL"
        summary = f"最新期减少 {dropped} 个指标: {', '.join(empty_cols[:5])}"
    else:
        status, summary = "PASS", f"指标数量稳定或增加 ({counts[-1]} 列)"

    return CheckResult("column_coverage", key, status, summary, "\n".join(lines))


# ── Check [e]: 重复记录检测 ──────────────────────────────────────────────────


def check_duplicates(key: str, meta: dict) -> CheckResult:
    """[e] 按唯一键检查重复记录。"""
    meta = _resolved_meta(meta)
    unique_key = meta.get("unique_key") or []
    if not unique_key:
        return CheckResult("duplicates", key, "PASS", "未配置唯一键，跳过重复检查")

    if meta["backend"] == "parquet":
        # 只检查最近 2 个文件（重复最可能出现在文件边界）
        files = _list_parquet_files(meta)
        recent = files[-2:] if len(files) >= 2 else files
        frames = []
        for fp in recent:
            try:
                frames.append(pd.read_parquet(fp, columns=unique_key))
            except Exception:
                continue
        if not frames:
            return CheckResult("duplicates", key, "WARN", "无法加载数据")
        df = pd.concat(frames, ignore_index=True)
    else:
        df = _load_db_table(meta, unique_key)
        if df.empty:
            return CheckResult("duplicates", key, "WARN", "无法加载数据")

    # 检查重复
    dup_mask = df.duplicated(subset=unique_key, keep=False)
    dup_count = dup_mask.sum()

    if dup_count == 0:
        return CheckResult("duplicates", key, "PASS", "无重复记录")

    # 统计重复详情
    dup_df = df[dup_mask]
    dup_groups = dup_df.groupby(unique_key, dropna=False).size()
    num_groups = len(dup_groups)

    lines = [
        f"重复记录: {dup_count} 条 ({num_groups} 组)",
        "",
        "示例 (前 5 组):",
        "| " + " | ".join(unique_key) + " | 重复次数 |",
        "|" + "|".join("---" for _ in unique_key) + "|------|",
    ]
    for keys, cnt in list(dup_groups.items())[:5]:
        if not isinstance(keys, tuple):
            keys = (keys,)
        lines.append("| " + " | ".join(str(k) for k in keys) + f" | {cnt} |")

    return CheckResult(
        "duplicates", key, "FAIL",
        f"检测到 {dup_count} 条重复记录 ({num_groups} 组)",
        "\n".join(lines),
    )


# ── Check [f]: 多日数值静默不变 ──────────────────────────────────────────────


def check_stale_values(key: str, meta: dict) -> CheckResult:
    """[f] 同一资产连续 3+ 期数值完全一致（假更新检测）。"""
    meta = _resolved_meta(meta)
    date_col = meta.get("date_col")
    asset_col = meta.get("asset_col")
    if not date_col or not asset_col:
        return CheckResult("stale_values", key, "PASS", "快照型或无资产列数据，跳过静默不变检查")

    # 加载最近 1 个文件
    if meta["backend"] == "parquet":
        files = _list_parquet_files(meta)
        if not files:
            return CheckResult("stale_values", key, "WARN", "无文件")
        try:
            df = pd.read_parquet(files[-1])
        except Exception as e:
            return CheckResult("stale_values", key, "WARN", f"读取失败: {e}")
    else:
        df = _load_db_table(meta)
        if df.empty:
            return CheckResult("stale_values", key, "WARN", "无法加载数据")

    # 标准化日期并取最近 30 期
    df["_date_int"] = _date_int_series(df[date_col])
    df = df.dropna(subset=["_date_int"])
    df["_date_int"] = df["_date_int"].astype(int)
    all_dates = sorted(df["_date_int"].unique())
    recent_dates = all_dates[-30:]
    df = df[df["_date_int"].isin(recent_dates)]

    if len(recent_dates) < 3:
        return CheckResult("stale_values", key, "WARN", f"日期数不足 ({len(recent_dates)})")

    # 选择数值列进行比较
    num_cols = df.select_dtypes(include=["number"]).columns.tolist()
    num_cols = [c for c in num_cols if c not in ("_date_int",)]
    if not num_cols:
        return CheckResult("stale_values", key, "PASS", "无数值列可检查")

    # 按资产分组检查
    stale_assets = []
    grouped = df.groupby(asset_col)
    sample_size = min(500, len(grouped))  # 限制检查数量
    for asset_id, group in list(grouped)[:sample_size]:
        if len(group) < 3:
            continue
        group = group.sort_values("_date_int")
        vals = group[num_cols].values
        # 检查连续相同行
        max_streak = 1
        streak = 1
        for i in range(1, len(vals)):
            if (vals[i] == vals[i - 1]).all() or (
                pd.isna(vals[i]).all() and pd.isna(vals[i - 1]).all()
            ):
                streak += 1
                max_streak = max(max_streak, streak)
            else:
                streak = 1
        if max_streak >= 3:
            stale_assets.append((asset_id, max_streak))

    if not stale_assets:
        return CheckResult("stale_values", key, "PASS", f"无静默不变资产 (检查 {sample_size} 个)")

    stale_assets.sort(key=lambda x: -x[1])
    lines = [
        f"静默不变资产: {len(stale_assets)} 个",
        "",
        "| 资产 | 连续不变期数 |",
        "|------|-------------|",
    ]
    for asset_id, streak in stale_assets[:10]:
        lines.append(f"| {asset_id} | {streak} |")
    if len(stale_assets) > 10:
        lines.append(f"| ... | 共 {len(stale_assets)} 个 |")

    status = "WARN" if len(stale_assets) <= 10 else "FAIL"
    return CheckResult(
        "stale_values", key, status,
        f"{len(stale_assets)} 个资产连续 3+ 期数值不变",
        "\n".join(lines),
    )


# ── Report Formatter ─────────────────────────────────────────────────────────


def format_report(results: list[CheckResult], mode: str, scope: str) -> str:
    """将 CheckResult 列表格式化为 Markdown 报告。"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "# 数据质量检测报告",
        "",
        f"> 时间: {now} | 模式: {mode} | 范围: {scope}",
        "",
    ]

    # 总评
    pass_cnt = sum(1 for r in results if r.status == "PASS")
    warn_cnt = sum(1 for r in results if r.status == "WARN")
    fail_cnt = sum(1 for r in results if r.status == "FAIL")
    total = len(results)

    status_icon = {"PASS": "PASS", "WARN": "WARN", "FAIL": "FAIL"}

    lines.extend([
        "## 总评",
        "",
        "| 数据源 | 检查项 | 状态 | 说明 |",
        "|--------|--------|------|------|",
    ])
    for r in results:
        check_names = {
            "calendar": "日历交叉检验",
            "volume_trend": "数据量趋势",
            "asset_count": "资产数量变化",
            "column_coverage": "指标数量变化",
            "duplicates": "重复记录",
            "stale_values": "静默不变",
        }
        cname = check_names.get(r.name, r.name)
        lines.append(f"| {r.source} | {cname} | {status_icon[r.status]} | {r.summary} |")

    lines.extend([
        "",
        f"**通过: {pass_cnt}/{total} | 警告: {warn_cnt}/{total} | 失败: {fail_cnt}/{total}**",
        "",
    ])

    # 详情（仅展示 WARN 和 FAIL）
    non_pass = [r for r in results if r.status != "PASS" and r.details]
    if non_pass:
        lines.append("---")
        lines.append("")
        lines.append("## 详情")
        lines.append("")
        for r in non_pass:
            check_names = {
                "calendar": "[a] 日历交叉检验",
                "volume_trend": "[b] 数据量趋势",
                "asset_count": "[c] 资产数量变化",
                "column_coverage": "[d] 指标数量变化",
                "duplicates": "[e] 重复记录",
                "stale_values": "[f] 静默不变",
            }
            cname = check_names.get(r.name, r.name)
            lines.extend([
                f"### {r.source} — {cname}",
                "",
                r.details,
                "",
            ])

    return "\n".join(lines)


def save_report(report: str, mode: str, scope: str) -> Path:
    """保存报告到 logs/dq_reports/dq/ (不落 .data, 避免污染数据源)。"""
    out_dir = REPORT_DIR / "dq"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{mode}_{scope}_{ts}.md"
    path = out_dir / filename
    path.write_text(report, encoding="utf-8")
    return path


# ── Run Logic ────────────────────────────────────────────────────────────────


def run_checks(mode: str, source: str | None, stale: bool) -> None:
    """执行质检并输出报告。"""
    # 确定检查范围
    if source:
        if source not in SOURCE_REGISTRY:
            click.echo(f"未知数据源: {source}", err=True)
            click.echo(f"可用数据源: {', '.join(SOURCE_REGISTRY.keys())}", err=True)
            sys.exit(1)
        sources = {source: SOURCE_REGISTRY[source]}
    else:
        sources = SOURCE_REGISTRY

    scope = source or "all"
    results: list[CheckResult] = []

    for key, meta in sources.items():
        click.echo(f"检查 {key} ...", err=True)

        # 检查数据源是否存在
        if meta["backend"] == "parquet":
            if not Path(meta["cache_dir"]).exists():
                click.echo(f"  [SKIP] 目录不存在: {meta['cache_dir']}", err=True)
                continue
        elif meta["backend"] == "database":
            if _get_db_engine() is None:
                click.echo(f"  [SKIP] 数据库不可用", err=True)
                continue

        if mode == "full":
            # [a] 日历交叉检验
            r = check_calendar(key, meta)
            if r:
                results.append(r)
            # [b] 年度数据量趋势
            results.append(check_volume_trend(key, meta))
            # [e] 重复记录
            results.append(check_duplicates(key, meta))

        elif mode == "incremental":
            # [c] 资产数量变化
            results.append(check_asset_count(key, meta))
            # [d] 指标数量变化
            results.append(check_column_coverage(key, meta))
            # [e] 重复记录
            results.append(check_duplicates(key, meta))

        # [f] 静默不变（可选）
        if stale:
            results.append(check_stale_values(key, meta))

    if not results:
        click.echo("无可检查的数据源", err=True)
        sys.exit(1)

    # 生成报告
    report = format_report(results, mode, scope)
    click.echo(report)

    # 持久化
    path = save_report(report, mode, scope)
    click.echo(f"\n报告已保存: {path}", err=True)

    # 退出码
    if any(r.status == "FAIL" for r in results):
        sys.exit(2)
    elif any(r.status == "WARN" for r in results):
        sys.exit(1)


# ── CLI ──────────────────────────────────────────────────────────────────────


@click.group()
def cli():
    """数据质量检测工具。"""
    pass


@cli.command()
@click.option("--source", default=None, help="指定数据源名称")
@click.option("--stale", is_flag=True, help="开启多日静默不变检测")
def full(source: str | None, stale: bool):
    """全量模式：日历检验 + 数据量趋势 + 重复检测。"""
    run_checks("full", source, stale)


@cli.command()
@click.option("--source", default=None, help="指定数据源名称")
@click.option("--stale", is_flag=True, help="开启多日静默不变检测")
def incremental(source: str | None, stale: bool):
    """增量模式：资产数量变化 + 指标数量变化 + 重复检测。"""
    run_checks("incremental", source, stale)


if __name__ == "__main__":
    cli()
