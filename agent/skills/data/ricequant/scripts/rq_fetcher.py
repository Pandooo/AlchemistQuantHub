#!/usr/bin/env python3
"""米筐 RQData 通用取数引擎。

核心设计原则：
1. 一取一落 — 每个 batch 取到后立即写入 parquet，不在内存中积累
2. 配额实时追踪 — 每批写入后更新配额日志
3. 断点续传 — 自动检测已有数据，跳过已取批次
4. 超限自动暂停 — 接近配额上限时自动停止

用法:
    # 取数
    .venv/bin/python3 skills/ricequant/scripts/rq_fetcher.py fetch \\
        --api get_price --dataset cn_eq_stock_quote_1d \\
        --start-date 2010-01-01 --end-date 2024-12-31 --batch-size 100

    # 增量更新
    .venv/bin/python3 skills/ricequant/scripts/rq_fetcher.py update \\
        --dataset cn_eq_stock_quote_1d

    # 验证
    .venv/bin/python3 skills/ricequant/scripts/rq_fetcher.py validate \\
        --dataset cn_eq_stock_quote_1d

    # 状态
    .venv/bin/python3 skills/ricequant/scripts/rq_fetcher.py status \\
        --dataset cn_eq_stock_quote_1d
"""

import argparse
import bisect
import contextlib
import fcntl
import hashlib
import json
import os
import re
import socket
import stat
import sys
import tempfile
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

PROJECT_ROOT = Path(__file__).resolve().parents[5]
CACHE_ROOT = PROJECT_ROOT / ".data" / "raw" / "ricequant"
# 取数进度属运行态日志, 统一落 logs/ 不污染数据源 (2026-07-08 从 raw/.progress 迁出)
PROGRESS_DIR = PROJECT_ROOT / "logs" / "ricequant" / ".progress"

_REPAIR_PRICE_DATASET = "cn_cs_quote_1m"
_REPAIR_PRICE_CORE_FIELDS = (
    "open",
    "high",
    "low",
    "close",
    "volume",
    "total_turnover",
)
_REPAIR_PRICE_FIELDS = (
    *_REPAIR_PRICE_CORE_FIELDS,
    "num_trades",
)
_REPAIR_PRICE_KEYS = ("secu_code", "datetime")
_REPAIR_PRICE_CODE_RE = re.compile(r"^\d{6}\.(?:SH|SZ)$")
_REPAIR_PATCH_FORMAT = "aqh.ricequant.price-repair-patch"
_REPAIR_PATCH_VERSION = 1
_REPAIR_TRANSACTION_FORMAT = "aqh.ricequant.price-repair-transaction"
_REPAIR_TRANSACTION_VERSION = 1

_rq = None
_current_acct_idx = 0


def _init_rq(account_idx: int = None):
    """初始化米筐连接。支持指定账号索引，或自动选择可用账号。

    account_idx=None 时先读 env ``AQH__RICEQUANT__PINNED_ACCOUNT``
    (rq_parallel 多进程 worker 绑定穿透), 再回退全局活跃账号。
    """
    global _rq, _current_acct_idx
    import rqdatac
    from rq_quota import get_active_account_idx, load_license_keys, set_active_account_idx

    keys = load_license_keys()
    if not keys:
        if _rq is None:
            rqdatac.init()
            _rq = rqdatac
        return _rq

    if account_idx is None:
        raw = os.environ.get("AQH__RICEQUANT__PINNED_ACCOUNT", "")
        if raw.isdigit():
            account_idx = int(raw)

    if account_idx is not None:
        idx = account_idx
    else:
        idx = get_active_account_idx()

    if idx >= len(keys):
        idx = 0

    if _rq is None or idx != _current_acct_idx:
        rqdatac.init("license", keys[idx])
        _rq = rqdatac
        _current_acct_idx = idx
        set_active_account_idx(idx)

    return _rq


def safe_connection_check() -> dict[str, str]:
    """初始化 RQData，但只输出连接状态和 SDK 版本，绝不调用 ``info()``。

    ``rqdatac.info()`` 的字符串包含完整 license，不能进入终端/agent 日志。
    """
    rq = _init_rq()
    version = str(getattr(rq, "__version__", "unknown"))
    result = {"status": "CONNECTED", "rqdatac_version": version}
    print(f"CONNECTED rqdatac_version={version}")
    return result


def _switch_account() -> bool:
    """当前账号配额耗尽时切换到下一个可用账号。返回是否成功。

    pinned worker (env 绑定) 走 rq_parallel.rebind_account 确定性打散;
    非绑定模式保持 try_switch_account (切到首个可用)。
    """
    from rq_quota import get_active_account_idx, try_switch_account

    if os.environ.get("AQH__RICEQUANT__PINNED_ACCOUNT", "").isdigit():
        import rq_parallel

        new_idx = rq_parallel.rebind_account()
        if new_idx is None:
            return False
        _init_rq(new_idx)
        return True

    if try_switch_account():
        _init_rq(get_active_account_idx())
        return True
    return False


# ─── 合约代码标准化 ────────────────────────────────────────────────

EXCHANGE_MAP = {
    "XSHG": "SH",
    "XSHE": "SZ",
}

EXCHANGE_MAP_REVERSE = {v: k for k, v in EXCHANGE_MAP.items()}


def normalize_code(rq_code: str) -> str:
    """米筐代码 → 项目标准代码。000001.XSHE → 000001.SZ"""
    if pd.isna(rq_code):
        return rq_code
    rq_code = str(rq_code)
    if "." not in rq_code:
        return rq_code
    code, exchange = rq_code.rsplit(".", 1)
    return f"{code}.{EXCHANGE_MAP.get(exchange, exchange)}"


def to_rq_code(std_code: str) -> str:
    """项目标准代码 → 米筐代码。000001.SZ → 000001.XSHE"""
    if "." not in std_code:
        return std_code
    code, exchange = std_code.rsplit(".", 1)
    return f"{code}.{EXCHANGE_MAP_REVERSE.get(exchange, exchange)}"


_DATE_COL_ALIASES = [
    "date", "trading_date", "trade_date", "tradedate", "datetime",
    "ex_date", "ex_dividend_date", "effective_date", "announce_date",
    "announcement_date", "declaration_announcement_date",
    "info_date", "report_date", "end_date", "publish_date",
    "change_date",
    # 定向增发 get_private_placement 的日期列; 放在末尾, 只在前面的别名都不存在时才生效
    "initial_info_date",
]


def align_to_expected_schema(df: pd.DataFrame, expected_date_col: str = None,
                              expected_dedup_keys: list = None) -> pd.DataFrame:
    """对齐米筐 API 返回的 columns 到历史 schema 期望的列名.

    很多米筐 API 返回的日期列名不一致 (date / ex_date / trading_date 等),
    但历史 raw parquet 已统一成 date_col 形式. 这里自动 rename 兜底.
    """
    if expected_date_col and expected_date_col not in df.columns:
        for cand in _DATE_COL_ALIASES:
            if cand in df.columns and cand != expected_date_col:
                df = df.rename(columns={cand: expected_date_col})
                break
    return df


def normalize_codes_in_df(df: pd.DataFrame, code_col: str = "order_book_id") -> pd.DataFrame:
    """将 DataFrame 中的米筐代码列转为项目标准代码。"""
    if code_col in df.columns:
        normalized = df[code_col].map(normalize_code)
        if "secu_code" in df.columns:
            df["secu_code"] = df["secu_code"].where(df["secu_code"].notna(), normalized)
            df["secu_code"] = df["secu_code"].map(normalize_code)
            df = df.drop(columns=[code_col])
        else:
            df[code_col] = normalized
            df = df.rename(columns={code_col: "secu_code"})
    elif code_col in df.index.names:
        idx = df.index.get_level_values(code_col).map(normalize_code)
        df.index = df.index.set_levels(idx, level=code_col)
        df.index = df.index.rename({code_col: "secu_code"})
    return df


# ─── 配额集成 ──────────────────────────────────────────────────────

def _record_quota(api: str, dataset: str, symbols_count: int,
                  rows_fetched: int, df_bytes: int):
    from rq_quota import record_batch
    wire_bytes = max(df_bytes // 3, 1024)
    level = record_batch(api, dataset, symbols_count, rows_fetched, wire_bytes)
    return level


def _check_quota_before():
    from rq_quota import check_level, get_remaining_bytes
    level = check_level()
    if level == "STOP":
        if _switch_account():
            level = check_level()
    remaining = get_remaining_bytes()
    return level, remaining


# ─── Parquet 写入 ─────────────────────────────────────────────────

def _ensure_dataset_dir(dataset: str) -> Path:
    d = CACHE_ROOT / dataset
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_parquet(df: pd.DataFrame, path: Path, dedup_keys: list = None):
    """写入 parquet，自动去重和合并已有数据。

    ★ 原子性 (2026-07-07 事故修复): 直接 pq.write_table 覆盖目标, 进程被杀
    会留下截断文件; 下次合并读 existing 失败又静默当"无旧数据"从零重建 →
    cn_cs_quote_1m/2026.parquet 1.3 亿行被 4.8MB 覆盖 (靠 OSS 副本恢复)。
    现在: ① existing 损坏 → 显式抛错, 指引人工从 OSS/池侧恢复, 绝不静默重建;
    ② 写入走 tmp + os.replace, kill 任意时刻旧文件完好。
    """
    if df.empty:
        return

    if path.exists():
        try:
            existing = pd.read_parquet(path)
        except Exception as exc:
            raise RuntimeError(
                f"{path} 已存在但读取失败 ({exc}); 疑似上次写入中断留下的损坏文件。"
                f"拒绝静默覆盖 — 请先从 OSS/池侧恢复该文件 "
                f"(rclone copyto oss:.../{path.name}) 或人工确认后删除再重跑"
            ) from exc
        df = pd.concat([existing, df], ignore_index=True)

    if dedup_keys and all(k in df.columns for k in dedup_keys):
        df = df.drop_duplicates(subset=dedup_keys, keep="last")

    df = df.sort_values(by=dedup_keys or df.columns[:2].tolist())

    _atomic_write_table(pa.Table.from_pandas(df, preserve_index=False), path)


def _atomic_write_table(table: "pa.Table", path: Path):
    """tmp + os.replace 原子落盘 (kill 任意时刻目标文件完好)。"""
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.stem}_", suffix=".parquet.tmp", dir=path.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        pq.write_table(table, str(tmp), compression="snappy")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _fsync_directory(path: Path) -> None:
    """持久化目录项更新，支撑 transaction journal 的主机崩溃恢复语义。"""
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _atomic_write_json(data: dict, path: Path) -> None:
    """原子写运行态 JSON；失败时不破坏上一版 progress。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.stem}_", suffix=".json.tmp", dir=path.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with tmp.open("wb") as handle:
            handle.write(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        _fsync_directory(path.parent)
    finally:
        tmp.unlink(missing_ok=True)


def _partition_by_year(df: pd.DataFrame, date_col: str, dataset_dir: Path,
                       dedup_keys: list = None):
    """按年分区写入 parquet。"""
    if date_col not in df.columns:
        _write_parquet(df, dataset_dir / "data.parquet", dedup_keys)
        return

    df[date_col] = pd.to_datetime(df[date_col])
    for year, group in df.groupby(df[date_col].dt.year):
        path = dataset_dir / f"{year}.parquet"
        _write_parquet(group, path, dedup_keys)


# ─── 进度管理 ──────────────────────────────────────────────────────

def _progress_path(dataset: str) -> Path:
    PROGRESS_DIR.mkdir(parents=True, exist_ok=True)
    return PROGRESS_DIR / f"{dataset}.json"


def _load_progress(dataset: str) -> dict:
    p = _progress_path(dataset)
    if p.exists():
        return json.loads(p.read_text("utf-8"))
    return {"dataset": dataset, "completed_batches": [], "last_update": None}


def _save_progress(dataset: str, progress: dict):
    progress["last_update"] = datetime.now().isoformat(timespec="seconds")
    p = _progress_path(dataset)
    p.write_bytes(json.dumps(progress, ensure_ascii=False, indent=2).encode("utf-8"))


def _batch_key(batch_params: dict) -> str:
    """生成批次唯一标识。"""
    return json.dumps(batch_params, sort_keys=True)


# ─── 取数策略 ──────────────────────────────────────────────────────

def _get_all_stock_codes(rq, asset_type: str = "CS", trade_date: str = None) -> list:
    """获取全市场合约列表。"""
    df = rq.all_instruments(type=asset_type, date=trade_date)
    if df is None or df.empty:
        return []
    return df["order_book_id"].tolist()


def _chunk_list(lst: list, size: int):
    for i in range(0, len(lst), size):
        yield lst[i:i + size]


def _new_stats() -> dict:
    """fetcher 统一 stats schema. total 只统计实际尝试执行 (非 skip 已完成) 的 batch."""
    return {"total": 0, "ok": 0, "failed": 0, "empty": 0,
            "skipped": 0, "fail_examples": [], "rows_written": 0}


def _record_fail(stats: dict, err: Exception):
    stats["failed"] += 1
    if len(stats["fail_examples"]) < 3:
        stats["fail_examples"].append(f"{type(err).__name__}: {str(err)[:200]}")


def fetch_price_data(api_name: str, dataset: str, start_date: str, end_date: str,
                     frequency: str = "1d", batch_size: int = 100,
                     asset_type: str = "CS", symbols: list = None,
                     adjust_type: str = "none", force: bool = False,
                     fields: list = None) -> dict:
    """通用行情取数，按标的分批。返回 batch stats."""
    stats = _new_stats()
    rq = _init_rq()
    dataset_dir = _ensure_dataset_dir(dataset)
    progress = _load_progress(dataset)
    completed = set(progress["completed_batches"])

    level, remaining = _check_quota_before()
    if level == "STOP" and not force:
        print(f"🔴 配额已达 STOP 阈值，剩余 {remaining // 1024 // 1024} MB。")
        print("使用 --force 强制继续。")
        return stats

    if symbols is None:
        symbols = _get_all_stock_codes(rq, asset_type, end_date)

    total_symbols = len(symbols)
    batches = list(_chunk_list(symbols, batch_size))
    total_batches = len(batches)

    print(f"\n📥 取数计划: {api_name}")
    print(f"  数据集: {dataset}")
    print(f"  标的数: {total_symbols}, 批次: {total_batches} × {batch_size}")
    print(f"  日期: {start_date} ~ {end_date}, 频率: {frequency}")
    print(f"  配额: {level}, 剩余 {remaining // 1024 // 1024} MB\n")

    # 米筐 v3.5 get_price 返回的日期列是 'date' (1d/1w) 或 'datetime' (分钟级).
    # 旧版写死 'trading_date' 在新 rqdatac 中不存在, 会导致 sort_values KeyError.
    date_col = "datetime" if frequency in ("1m", "5m", "15m", "30m", "60m", "tick") else "date"
    dedup_keys = ["secu_code", date_col]

    for i, batch_symbols in enumerate(batches, 1):
        batch_id = f"batch_{i}_{batch_symbols[0]}_{batch_symbols[-1]}"
        if batch_id in completed:
            print(f"  [{i}/{total_batches}] 已完成，跳过")
            stats["skipped"] += 1
            continue

        level, remaining = _check_quota_before()
        if level == "STOP" and not force:
            print(f"\n🔴 配额达到 STOP 阈值 (剩余 {remaining // 1024 // 1024} MB)，自动暂停。")
            print(f"  已完成 {i - 1}/{total_batches} 批次，下次运行自动续传。")
            return stats

        if level == "WARN":
            print(f"  ⚠️ 配额警告 (剩余 {remaining // 1024 // 1024} MB)")

        stats["total"] += 1
        try:
            kwargs = {
                "order_book_ids": batch_symbols,
                "start_date": start_date,
                "end_date": end_date,
                "frequency": frequency,
                "adjust_type": adjust_type,
                "expect_df": True,
            }
            if fields:
                kwargs["fields"] = fields

            df = rq.get_price(**kwargs)

            if df is None or df.empty:
                print(f"  [{i}/{total_batches}] 空结果，跳过")
                stats["empty"] += 1
                completed.add(batch_id)
                progress["completed_batches"] = list(completed)
                _save_progress(dataset, progress)
                continue

            df = df.reset_index()
            df = normalize_codes_in_df(df)

            df_bytes = df.memory_usage(deep=True).sum()
            _partition_by_year(df, date_col if date_col in df.columns else "date",
                               dataset_dir, dedup_keys)

            _record_quota(api_name, dataset, len(batch_symbols),
                          len(df), int(df_bytes))

            completed.add(batch_id)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

            stats["ok"] += 1
            stats["rows_written"] += len(df)
            rows = len(df)
            mb = round(df_bytes / 1024 / 1024, 1)
            print(f"  [{i}/{total_batches}] ✅ {len(batch_symbols)} 标的, "
                  f"{rows:,} 行, {mb} MB → {dataset_dir}")

        except Exception as e:
            print(f"  [{i}/{total_batches}] ❌ 错误: {e}")
            _record_fail(stats, e)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)
            if "quota" in str(e).lower() or "flow" in str(e).lower():
                print("  🔴 疑似配额超限，自动暂停。")
                return stats

    print(f"\n✅ 取数完成! 共 {len(completed)}/{total_batches} 批次 "
          f"(stats: ok={stats['ok']}, failed={stats['failed']}, empty={stats['empty']})")
    progress["status"] = "completed"
    _save_progress(dataset, progress)
    return stats


# ─── fetch-daily: 按交易日切任务的多账号并行取数 ──────────────────

def _daily_parts_dir(dataset: str) -> Path:
    return _ensure_dataset_dir(dataset) / ".daily_parts"


def _fetch_one_day_task(task: dict) -> dict:
    """daily pool worker: 拉单个交易日全市场行情 → 原子写 part 文件。

    整日全部批次成功才写 part (part 存在 = 该日完整), 任一批次重试 3 次仍
    失败则整日不落盘下次重拉 — 保证 merge 时按日整体替换的 unique 语义。
    账号绑定经 rq_parallel.pool_initializer 的 env 穿透 (_init_rq 自动读)。
    单日全市场 1m 约 130 万行 / ~200MB, worker 内存峰值不随日期范围增长。
    """
    day = task["date"]
    part_path = Path(task["part_path"])
    date_col = task["date_col"]
    try:
        rq = _init_rq()
        symbols = task.get("symbols") or _get_all_stock_codes(rq, task["asset_type"], day)
        if not symbols:
            return {"date": day, "status": "empty"}

        frames = []
        for batch_symbols in _chunk_list(symbols, task["batch_size"]):
            level, _ = _check_quota_before()
            if level == "STOP" and not task.get("force"):
                return {"date": day, "status": "quota_stopped"}

            df, last_err = None, None
            for attempt in range(3):
                try:
                    kwargs = {
                        "order_book_ids": batch_symbols,
                        "start_date": day,
                        "end_date": day,
                        "frequency": task["frequency"],
                        "adjust_type": task["adjust_type"],
                        "expect_df": True,
                    }
                    if task.get("fields"):
                        kwargs["fields"] = task["fields"]
                    df = getattr(_rq, task["api_name"])(**kwargs)
                    last_err = None
                    break
                except Exception as e:
                    last_err = e
                    if "quota" in str(e).lower() or "flow" in str(e).lower():
                        if not _switch_account():
                            return {"date": day, "status": "quota_stopped"}
                    time.sleep(1 + attempt)
            if last_err is not None:
                return {"date": day, "status": "failed",
                        "error": f"{type(last_err).__name__}: {str(last_err)[:200]}"}
            if df is not None and not df.empty:
                frames.append(df.reset_index())

        if not frames:
            return {"date": day, "status": "empty"}

        day_df = pd.concat(frames, ignore_index=True)
        day_df = normalize_codes_in_df(day_df)
        sort_keys = [k for k in ("secu_code", date_col) if k in day_df.columns]
        if sort_keys:
            day_df = day_df.sort_values(sort_keys)

        df_bytes = int(day_df.memory_usage(deep=True).sum())
        part_path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_table(pa.Table.from_pandas(day_df, preserve_index=False), part_path)
        _record_quota(task["api_name"], task["dataset"], len(symbols), len(day_df), df_bytes)
        return {"date": day, "status": "ok", "rows": len(day_df), "bytes": df_bytes}
    except Exception as e:
        return {"date": day, "status": "failed",
                "error": f"{type(e).__name__}: {str(e)[:200]}"}


def _merge_daily_parts(dataset: str, date_col: str) -> dict:
    """把 .daily_parts/ 下单日 part 流式 unique merge 进按年 parquet。

    unique 语义 = 按日整体替换: 旧年文件中属于 part 日期集的行全部剔除,
    再按日期序追加 part 数据 (worker 保证 part = 该日完整数据)。
    逐 row-group 流式处理, 内存 O(row_group + 单 part) — 1.3 亿行年文件
    merge 峰值从整表加载的 ~10GB 降到 <1GB。

    ★ 继承 _write_parquet 事故语义 (2026-07-07): 旧年文件读取失败显式抛错,
    绝不静默重建; 写 tmp + os.replace 原子换, kill 任意时刻旧文件完好。
    注: merge 后年文件不再保证全局行序 (旧序 + 按日追加), 下游自行排序。
    """
    import pyarrow.compute as pc

    parts_dir = _daily_parts_dir(dataset)
    dataset_dir = parts_dir.parent
    part_files = sorted(p for p in parts_dir.glob("*.parquet") if not p.name.startswith("."))
    result = {"merged_parts": 0, "rows_added": 0, "rows_replaced": 0}
    if not part_files:
        return result

    by_year: dict[int, list[Path]] = {}
    for p in part_files:
        by_year.setdefault(int(p.stem[:4]), []).append(p)

    for year, parts in sorted(by_year.items()):
        year_file = dataset_dir / f"{year}.parquet"
        merge_days = pd.to_datetime(sorted(p.stem for p in parts))

        fd, tmp_name = tempfile.mkstemp(prefix=f".{year}_merge_", suffix=".parquet.tmp",
                                        dir=dataset_dir)
        os.close(fd)
        tmp = Path(tmp_name)
        writer = None
        try:
            if year_file.exists():
                try:
                    old = pq.ParquetFile(year_file)
                    schema = old.schema_arrow.remove_metadata()
                except Exception as exc:
                    raise RuntimeError(
                        f"{year_file} 已存在但读取失败 ({exc}); 疑似上次写入中断留下的损坏文件。"
                        f"拒绝静默覆盖 — 请先从 OSS/池侧恢复该文件后再重跑 merge"
                    ) from exc
                writer = pq.ParquetWriter(str(tmp), schema, compression="snappy")
                day_set = pa.array(merge_days, type=pa.timestamp("ns"))
                for rg in range(old.num_row_groups):
                    t = old.read_row_group(rg).replace_schema_metadata(None)
                    col = t[date_col]
                    if pa.types.is_timestamp(col.type):
                        days = pc.floor_temporal(col.cast(pa.timestamp("ns")), unit="day")
                    elif pa.types.is_date(col.type):
                        days = col.cast(pa.timestamp("ns"))
                    else:
                        raise RuntimeError(
                            f"{year_file.name} 的 {date_col} 列类型 {col.type} 不支持按日替换 "
                            f"(需 timestamp/date); 拒绝 merge 以免旧行残留产生重复")
                    keep = pc.invert(pc.is_in(days, value_set=day_set))
                    kept = t.filter(keep)
                    result["rows_replaced"] += len(t) - len(kept)
                    t = kept
                    if len(t):
                        writer.write_table(t)
            for p in parts:
                t = pq.read_table(p).replace_schema_metadata(None)
                if writer is None:
                    schema = t.schema
                    writer = pq.ParquetWriter(str(tmp), schema, compression="snappy")
                if set(t.schema.names) != set(schema.names):
                    missing = set(schema.names) ^ set(t.schema.names)
                    raise RuntimeError(
                        f"part {p.name} 列集与 {year_file.name} 不一致 (差异: {sorted(missing)}); "
                        f"拒绝 merge — 请人工核对 schema 漂移")
                t = t.select(schema.names).cast(schema)
                writer.write_table(t)
                result["rows_added"] += len(t)
            writer.close()
            writer = None
            os.replace(tmp, year_file)
        finally:
            if writer is not None:
                writer.close()
            tmp.unlink(missing_ok=True)

        for p in parts:
            p.unlink(missing_ok=True)
        result["merged_parts"] += len(parts)
        print(f"  📦 {year_file.name}: +{len(parts)} 日 part 合并完成")

    try:
        parts_dir.rmdir()
    except OSError:
        pass
    return result


def fetch_price_daily_pool(api_name: str, dataset: str, start_date: str, end_date: str,
                           frequency: str = "1m", batch_size: int = 500,
                           workers: int = 0, asset_type: str = "CS",
                           adjust_type: str = "none", fields: list = None,
                           force: bool = False, merge: bool = True) -> dict:
    """fetch-daily 模式: 预期日期范围 → 单交易日任务池 → 多账号并行 → unique merge。

    与 fetch_price_data (按标的×整段范围) 的区别:
    - 任务粒度 = 单交易日全市场, 单 worker 内存峰值 ~ 单日数据量, 不随范围增长
    - workers=0 默认每账号 1 进程 (5 账号 = 5 并行), 规避连接数超限与内存叠加
    - worker 只写 .daily_parts/<date>.parquet, 父进程收尾统一流式 merge 进
      按年文件 — 单写者, 无并发写冲突, 年文件全程原子
    - 断点续传: part 已存在 = 该日完成, 跳过; merge 失败 parts 留盘可单独重跑
    """
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor, as_completed

    from rq_parallel import build_account_slots, pool_initializer
    from rq_quota import get_account_count

    stats = _new_stats()
    rq = _init_rq()

    level, remaining = _check_quota_before()
    if level == "STOP" and not force:
        print(f"🔴 配额已达 STOP 阈值，剩余 {remaining // 1024 // 1024} MB。使用 --force 强制继续。")
        return stats

    trading_days = [pd.Timestamp(d).strftime("%Y-%m-%d")
                    for d in rq.get_trading_dates(start_date, end_date)]
    date_col = "datetime" if frequency in ("1m", "5m", "15m", "30m", "60m", "tick") else "date"

    parts_dir = _daily_parts_dir(dataset)
    parts_dir.mkdir(parents=True, exist_ok=True)
    pending = []
    for day in trading_days:
        if (parts_dir / f"{day}.parquet").exists():
            stats["skipped"] += 1
            continue
        pending.append({
            "api_name": api_name, "dataset": dataset, "date": day,
            "date_col": date_col, "frequency": frequency,
            "batch_size": batch_size, "asset_type": asset_type,
            "adjust_type": adjust_type, "fields": fields, "force": force,
            "part_path": str(parts_dir / f"{day}.parquet"),
        })

    if workers <= 0:
        workers = max(1, get_account_count() or 1)  # 每账号 1 进程
    workers = max(1, min(workers, len(pending) or 1))

    print(f"\n📥 fetch-daily 计划: {api_name} / {dataset}")
    print(f"  日期: {start_date} ~ {end_date} → 交易日 {len(trading_days)} 天 "
          f"(待拉 {len(pending)}, 已有 part {stats['skipped']})")
    print(f"  并行: {workers} workers (每账号 1 进程), 单日批次 {batch_size} 标的")
    print(f"  配额: {level}, 剩余 {remaining // 1024 // 1024} MB\n")

    quota_stopped = False
    if pending:
        ctx = mp.get_context("spawn")
        manager = ctx.Manager()
        slot_q = manager.Queue()
        for i, acct in enumerate(build_account_slots(workers)):
            slot_q.put((i, acct))
        with ProcessPoolExecutor(max_workers=workers, mp_context=ctx,
                                 initializer=pool_initializer,
                                 initargs=(slot_q,)) as ex:
            futs = {ex.submit(_fetch_one_day_task, t): t["date"] for t in pending}
            done_n = 0
            for fut in as_completed(futs):
                r = fut.result()
                done_n += 1
                stats["total"] += 1
                st = r["status"]
                if st == "ok":
                    stats["ok"] += 1
                    stats["rows_written"] += r["rows"]
                    print(f"  [{done_n}/{len(pending)}] ✅ {r['date']}: {r['rows']:,} 行, "
                          f"{r['bytes'] // 1024 // 1024} MB", flush=True)
                elif st == "empty":
                    stats["empty"] += 1
                    print(f"  [{done_n}/{len(pending)}] ⬜ {r['date']}: 空结果", flush=True)
                elif st == "quota_stopped":
                    quota_stopped = True
                    print(f"  [{done_n}/{len(pending)}] 🔴 {r['date']}: 配额耗尽", flush=True)
                else:
                    _record_fail(stats, RuntimeError(r.get("error", "unknown")))
                    print(f"  [{done_n}/{len(pending)}] ❌ {r['date']}: {r.get('error')}", flush=True)

    if merge:
        m = _merge_daily_parts(dataset, date_col)
        print(f"\n📦 merge: {m['merged_parts']} 日 part → 按年文件 "
              f"(+{m['rows_added']:,} 行, 替换旧行 {m['rows_replaced']:,})")
    else:
        n_parts = len(list(parts_dir.glob("*.parquet")))
        print(f"\n⏸ --no-merge: {n_parts} 个 part 留在 {parts_dir}, "
              f"后续用 fetch-daily --merge-only 合并")

    if quota_stopped:
        print("🔴 部分任务因配额耗尽未完成, 下次运行自动续传 (part 断点)")
    print(f"\n✅ fetch-daily 完成: ok={stats['ok']}, failed={stats['failed']}, "
          f"empty={stats['empty']}, skipped={stats['skipped']}, "
          f"rows={stats['rows_written']:,}")
    return stats


def _repair_price_progress_path() -> Path:
    """repair-price 使用独立进度，避免复用不含日期的通用 batch progress。"""
    return PROGRESS_DIR / f"{_REPAIR_PRICE_DATASET}.repair_price.json"


def _lexical_absolute_path(path: Path) -> Path:
    """返回不跟随 symlink 的绝对规范路径，供 overlay 拓扑检查。"""
    return Path(os.path.abspath(os.path.expanduser(os.fspath(path))))


def _require_real_directory(path: Path, *, label: str, allow_missing: bool) -> str:
    """规划一个必须为真实目录的节点；symlink 一律 fail-closed。"""
    if os.path.lexists(path):
        if path.is_symlink() or not path.is_dir():
            raise RuntimeError(f"{label} 必须是真目录，发现冲突节点: {path}")
        return "noop"
    if not allow_missing:
        raise FileNotFoundError(f"{label} 不存在: {path}")
    return "mkdir"


def _relative_link_target(source: Path, link: Path) -> str:
    target = os.path.relpath(source, start=link.parent)
    if os.path.isabs(target):  # pragma: no cover - POSIX 单根下 relpath 恒为相对路径
        raise RuntimeError(f"无法为 {link} 生成相对 symlink: {source}")
    return target


def _plan_relative_link(source: Path, link: Path, *, scope: str) -> dict:
    """规划单个相对链接，并在任何既有节点不吻合时拒绝继续。"""
    target = _relative_link_target(source, link)
    action = "symlink"
    if os.path.lexists(link):
        if not link.is_symlink():
            raise RuntimeError(f"overlay 链接位置存在非 symlink 冲突: {link}")
        existing = os.readlink(link)
        if os.path.isabs(existing):
            raise RuntimeError(f"overlay 禁止绝对 symlink: {link} -> {existing}")
        if existing != target:
            raise RuntimeError(
                f"overlay symlink 目标冲突: {link} -> {existing}，期望 {target}"
            )
        action = "noop"
    return {
        "scope": scope,
        "path": str(link),
        "source": str(source),
        "target": target,
        "action": action,
    }


def _assert_disjoint_overlay_roots(shared_raw_root: Path, personal_raw_root: Path) -> None:
    """拒绝相同/嵌套根，避免递归枚举或把共享源纳入写路径。"""
    try:
        common = Path(os.path.commonpath([shared_raw_root, personal_raw_root]))
    except ValueError as exc:  # pragma: no cover - POSIX 上只有一个 drive
        raise ValueError("shared/personal raw root 无法比较") from exc
    if common in {shared_raw_root, personal_raw_root}:
        raise ValueError(
            "shared/personal raw root 必须互不包含: "
            f"shared={shared_raw_root}, personal={personal_raw_root}"
        )


def prepare_repair_price_overlay(
    shared_raw_root: Path,
    personal_raw_root: Path,
    *,
    dry_run: bool = False,
) -> dict:
    """准备个人 raw COW overlay（默认共享根 /lakebase/public/raw、个人区 /lakebase/<user>/workspace/...）。

    写边界只包含个人 raw root：raw/ricequant/cn_cs_quote_1m 三层保持真实
    目录；其余 source/dataset 节点用相对 symlink。所有冲突在首个 mkdir/link
    之前完成检查，因此失败不会留下半套 overlay。
    """
    shared_raw_root = _lexical_absolute_path(Path(shared_raw_root))
    personal_raw_root = _lexical_absolute_path(Path(personal_raw_root))
    _assert_disjoint_overlay_roots(shared_raw_root, personal_raw_root)
    # relpath 必须使用字面挂载路径；安全边界另用解析后路径检查，防止 personal
    # 父目录 symlink 回 shared 树导致“看似个人、实际共享”的写逃逸。
    _assert_disjoint_overlay_roots(
        shared_raw_root.resolve(strict=False),
        personal_raw_root.resolve(strict=False),
    )

    _require_real_directory(
        shared_raw_root,
        label="shared raw root",
        allow_missing=False,
    )
    shared_ricequant = shared_raw_root / "ricequant"
    shared_dataset = shared_ricequant / _REPAIR_PRICE_DATASET
    _require_real_directory(
        shared_ricequant,
        label="shared ricequant",
        allow_missing=False,
    )
    _require_real_directory(
        shared_dataset,
        label=f"shared {_REPAIR_PRICE_DATASET}",
        allow_missing=False,
    )
    if not personal_raw_root.parent.is_dir():
        raise FileNotFoundError(
            f"personal raw root 的父目录必须已存在: {personal_raw_root.parent}"
        )

    personal_ricequant = personal_raw_root / "ricequant"
    personal_dataset = personal_ricequant / _REPAIR_PRICE_DATASET
    directory_specs = (
        (personal_raw_root, "personal raw root"),
        (personal_ricequant, "personal ricequant"),
        (personal_dataset, f"personal {_REPAIR_PRICE_DATASET}"),
    )
    directories = [
        {
            "path": str(path),
            "action": _require_real_directory(
                path,
                label=label,
                allow_missing=True,
            ),
        }
        for path, label in directory_specs
    ]

    dataset_sources = sorted(shared_dataset.glob("[0-9][0-9][0-9][0-9].parquet"))
    readme = shared_dataset / "README.md"
    if not readme.is_file():
        raise FileNotFoundError(f"shared dataset README 不存在: {readme}")
    if not dataset_sources:
        raise FileNotFoundError(f"shared dataset 无年度 parquet: {shared_dataset}")
    invalid_year_sources = [path for path in dataset_sources if not path.is_file()]
    if invalid_year_sources:
        raise RuntimeError(f"shared dataset 年度节点不是文件: {invalid_year_sources}")

    link_specs: list[tuple[Path, Path, str]] = []
    for source in sorted(shared_raw_root.iterdir(), key=lambda path: path.name):
        if source.name != "ricequant":
            link_specs.append((source, personal_raw_root / source.name, "raw"))
    for source in sorted(shared_ricequant.iterdir(), key=lambda path: path.name):
        if source.name != _REPAIR_PRICE_DATASET:
            link_specs.append((source, personal_ricequant / source.name, "ricequant"))
    for source in [readme, *dataset_sources]:
        link_specs.append((source, personal_dataset / source.name, "dataset_file"))

    # 完整 preflight：此循环结束前不执行任何写操作。
    links = [
        _plan_relative_link(source, link, scope=scope)
        for source, link, scope in link_specs
    ]
    plan = {
        "shared_raw_root": str(shared_raw_root),
        "personal_raw_root": str(personal_raw_root),
        "dataset": _REPAIR_PRICE_DATASET,
        "dry_run": bool(dry_run),
        "directories": directories,
        "links": links,
        "summary": {
            "mkdir": sum(item["action"] == "mkdir" for item in directories),
            "symlink": sum(item["action"] == "symlink" for item in links),
            "noop": sum(item["action"] == "noop" for item in [*directories, *links]),
        },
    }
    print("prepare-repair-overlay plan:", json.dumps(plan, ensure_ascii=False, sort_keys=True))
    if dry_run:
        return {**plan, "applied": {"mkdir": 0, "symlink": 0}}

    applied_mkdir = 0
    for item in directories:
        if item["action"] != "mkdir":
            continue
        path = Path(item["path"])
        try:
            path.mkdir()
        except FileExistsError:
            _require_real_directory(
                path,
                label="并发创建的 personal overlay 节点",
                allow_missing=False,
            )
        else:
            applied_mkdir += 1

    applied_symlink = 0
    for item in links:
        if item["action"] != "symlink":
            continue
        link = Path(item["path"])
        try:
            link.symlink_to(item["target"])
        except FileExistsError:
            # TOCTOU 防护：只接受并发创建出的完全相同相对链接。
            _plan_relative_link(Path(item["source"]), link, scope=item["scope"])
        else:
            applied_symlink += 1

    return {
        **plan,
        "applied": {"mkdir": applied_mkdir, "symlink": applied_symlink},
    }


def _load_repair_price_progress() -> dict:
    path = _repair_price_progress_path()
    if not path.exists():
        return {
            "dataset": _REPAIR_PRICE_DATASET,
            "completed_stock_days": [],
            "year_stats": {},
            "last_update": None,
        }
    progress = json.loads(path.read_text("utf-8"))
    if progress.get("dataset") != _REPAIR_PRICE_DATASET:
        raise ValueError(f"repair-price progress dataset 异常: {path}")
    return progress


def _save_repair_price_progress(progress: dict) -> None:
    progress["last_update"] = datetime.now().isoformat(timespec="seconds")
    _atomic_write_json(progress, _repair_price_progress_path())


def _repair_stock_day_key(day: pd.Timestamp, secu_code: str) -> str:
    return f"{pd.Timestamp(day).strftime('%Y-%m-%d')}|{secu_code}"


def _parse_allow_empty(value) -> bool:
    """严格解析 inventory 的 ``allow_empty``，避免非空字符串被当成 True。"""
    if pd.api.types.is_bool(value):
        return bool(value)
    if isinstance(value, (int, float)) and not pd.isna(value) and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1"}:
            return True
        if normalized in {"false", "0"}:
            return False
    raise ValueError(f"repair-price inventory allow_empty 非布尔值: {value!r}")


def _load_repair_price_inventory(path: Path) -> pd.DataFrame:
    """读取并严格校验 ``date,secu_code[,allow_empty]`` inventory。"""
    if not path.exists():
        raise FileNotFoundError(path)
    if path.suffix.lower() in {".parquet", ".pq"}:
        inventory = pd.read_parquet(path)
    elif path.suffix.lower() == ".csv":
        inventory = pd.read_csv(path, dtype={"secu_code": "string"})
    else:
        raise ValueError("repair-price inventory 仅支持 .parquet/.pq/.csv")

    required = {"date", "secu_code"}
    missing = required - set(inventory.columns)
    if missing:
        raise ValueError(f"repair-price inventory 缺字段: {sorted(missing)}")
    unexpected = set(inventory.columns) - {*required, "allow_empty"}
    if unexpected:
        raise ValueError(f"repair-price inventory 含未声明字段: {sorted(unexpected)}")
    if inventory.empty:
        raise ValueError("repair-price inventory 为空")

    out = inventory.loc[:, ["date", "secu_code"]].copy()
    if "allow_empty" in inventory.columns:
        out["allow_empty"] = inventory["allow_empty"].map(_parse_allow_empty)
    else:
        out["allow_empty"] = False
    out["date"] = pd.to_datetime(out["date"], errors="coerce")
    if out["date"].isna().any():
        raise ValueError("repair-price inventory 含非法 date")
    out["date"] = out["date"].dt.normalize()
    out["secu_code"] = out["secu_code"].astype(str).str.strip().map(normalize_code)
    invalid_codes = sorted(set(out.loc[~out["secu_code"].str.match(_REPAIR_PRICE_CODE_RE), "secu_code"]))
    if invalid_codes:
        raise ValueError(f"repair-price inventory 含非法 A股代码: {invalid_codes[:10]}")
    if out.duplicated(["date", "secu_code"]).any():
        dup = out.loc[out.duplicated(["date", "secu_code"], keep=False)].head(10)
        raise ValueError(f"repair-price inventory 主键重复:\n{dup.to_string(index=False)}")
    return out.sort_values(["date", "secu_code"]).reset_index(drop=True)


def _assert_repair_price_overlay(dataset_dir: Path) -> None:
    """拒绝目录级共享 raw symlink；年度文件级 symlink 可由原子 replace 安全 COW。"""
    dataset_dir = Path(dataset_dir)
    for path in (dataset_dir.parent.parent, dataset_dir.parent, dataset_dir):
        if path.is_symlink():
            raise RuntimeError(
                f"repair-price 拒绝写目录级 symlink: {path}。"
                "请先建立个人 raw/ricequant/cn_cs_quote_1m 实目录，"
                "仅把年度 parquet 逐文件链接到共享 raw；首次写入会原子替换个人链接。"
            )
    if not dataset_dir.is_dir():
        raise FileNotFoundError(f"repair-price 数据集目录不存在: {dataset_dir}")


def _validate_repair_price_response(
    response: pd.DataFrame | None,
    day: pd.Timestamp,
    requested_codes: list[str],
) -> pd.DataFrame:
    """校验单批返回严格属于请求股日，且主键唯一、每个请求标的至少有一根 bar。"""
    day = pd.Timestamp(day).normalize()
    requested = set(requested_codes)
    if response is None or response.empty:
        raise RuntimeError(f"repair-price {day.date()} 返回空，缺少请求标的 {sorted(requested)}")

    frame = response.reset_index()
    frame = normalize_codes_in_df(frame)
    expected_columns = [*_REPAIR_PRICE_KEYS, *_REPAIR_PRICE_FIELDS]
    missing = set(expected_columns) - set(frame.columns)
    if missing:
        raise RuntimeError(f"repair-price {day.date()} API 返回缺字段: {sorted(missing)}")
    frame = frame.loc[:, expected_columns].copy()
    frame["datetime"] = pd.to_datetime(frame["datetime"], errors="coerce")
    if frame["datetime"].isna().any():
        raise RuntimeError(f"repair-price {day.date()} API 返回非法 datetime")
    returned_days = set(frame["datetime"].dt.normalize())
    if returned_days != {day}:
        got = sorted(pd.Timestamp(value).strftime("%Y-%m-%d") for value in returned_days)
        raise RuntimeError(f"repair-price 请求 {day.date()} 却返回日期 {got}")

    returned_codes = set(frame["secu_code"].astype(str))
    unexpected = sorted(returned_codes - requested)
    missing_codes = sorted(requested - returned_codes)
    if unexpected:
        raise RuntimeError(f"repair-price {day.date()} 返回未请求标的: {unexpected}")
    if missing_codes:
        raise RuntimeError(f"repair-price {day.date()} 请求股日无任何 bar: {missing_codes}")
    if frame.duplicated(list(_REPAIR_PRICE_KEYS)).any():
        dup = frame.loc[frame.duplicated(list(_REPAIR_PRICE_KEYS), keep=False), list(_REPAIR_PRICE_KEYS)].head(10)
        raise RuntimeError(f"repair-price {day.date()} API 返回主键重复:\n{dup.to_string(index=False)}")
    return frame.sort_values(list(_REPAIR_PRICE_KEYS)).reset_index(drop=True)


def _fetch_repair_price_day(
    rq,
    day: pd.Timestamp,
    codes: list[str],
    batch_size: int,
    force: bool,
) -> pd.DataFrame:
    """按代码批拉取一个交易日；所有批次校验完成后才返回。"""
    frames: list[pd.DataFrame] = []
    day_s = pd.Timestamp(day).strftime("%Y-%m-%d")
    for batch_codes in _chunk_list(codes, batch_size):
        level, remaining = _check_quota_before()
        if level == "STOP" and not force:
            raise RuntimeError(f"repair-price 配额 STOP，剩余 {remaining // 1024 // 1024} MB")
        rq_codes = [to_rq_code(code) for code in batch_codes]
        response = rq.get_price(
            order_book_ids=rq_codes,
            start_date=day_s,
            end_date=day_s,
            frequency="1m",
            adjust_type="none",
            skip_suspended=False,
            fields=list(_REPAIR_PRICE_CORE_FIELDS),
            expect_df=True,
        )
        frame, _, _ = _validate_repair_patch_response(
            response,
            day,
            dict.fromkeys(batch_codes, False),
        )
        _record_quota(
            "get_price",
            f"{_REPAIR_PRICE_DATASET}_repair_price",
            len(batch_codes),
            len(frame),
            int(frame.memory_usage(deep=True).sum()),
        )
        frames.append(frame)

    result = pd.concat(frames, ignore_index=True)
    if result.duplicated(list(_REPAIR_PRICE_KEYS)).any():
        raise RuntimeError(f"repair-price {day_s} 跨 batch 主键重复")
    return result.sort_values(list(_REPAIR_PRICE_KEYS)).reset_index(drop=True)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _repair_patch_manifest_path(patch_path: Path) -> Path:
    patch_path = Path(patch_path)
    return patch_path.with_name(f"{patch_path.stem}.manifest.json")


def _repair_patch_api_contract() -> dict:
    return {
        "name": "get_price",
        "frequency": "1m",
        "adjust_type": "none",
        "skip_suspended": False,
        "requested_fields": list(_REPAIR_PRICE_CORE_FIELDS),
        "core_fields": list(_REPAIR_PRICE_CORE_FIELDS),
        "output_fields": list(_REPAIR_PRICE_FIELDS),
        "synthetic_fields": {"num_trades": 0.0},
        "expect_df": True,
    }


def _arrow_schema_contract(schema: pa.Schema) -> list[dict]:
    return [
        {"name": field.name, "type": str(field.type), "nullable": field.nullable}
        for field in schema
    ]


def _canonical_repair_scope(inventory: pd.DataFrame) -> list[dict]:
    return [
        {
            "date": pd.Timestamp(row.date).strftime("%Y-%m-%d"),
            "secu_code": str(row.secu_code),
            "allow_empty": bool(row.allow_empty),
        }
        for row in inventory.itertuples(index=False)
    ]


def _repair_scope_sha256(scope: list[dict]) -> str:
    payload = json.dumps(
        scope,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _empty_repair_patch_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "secu_code": pd.Series(dtype="string"),
        "datetime": pd.Series(dtype="datetime64[ns]"),
        **{
            field: pd.Series(dtype="float64")
            for field in _REPAIR_PRICE_FIELDS
        },
    })


def _normalize_repair_patch_output_schema(frame: pd.DataFrame) -> pd.DataFrame:
    """锁定补丁输出为 dataset README 的 string/timestamp[ns]/float64 schema。"""
    frame = frame.loc[:, [*_REPAIR_PRICE_KEYS, *_REPAIR_PRICE_FIELDS]].copy()
    frame["secu_code"] = frame["secu_code"].astype("string")
    frame["datetime"] = pd.to_datetime(frame["datetime"], errors="raise").astype("datetime64[ns]")
    for field in _REPAIR_PRICE_FIELDS:
        frame[field] = pd.to_numeric(frame[field], errors="raise").astype("float64")
    return frame


def _validate_repair_patch_response(
    response: pd.DataFrame | None,
    day: pd.Timestamp,
    requested: dict[str, bool],
) -> tuple[pd.DataFrame, set[str], set[str]]:
    """校验一个 API batch，并返回 frame/空返回代码/合成 num_trades 代码。"""
    day = pd.Timestamp(day).normalize()
    requested_codes = set(requested)
    if response is None or response.empty:
        forbidden = sorted(code for code, allow in requested.items() if not allow)
        if forbidden:
            raise RuntimeError(
                f"fetch-repair-patch {day.date()} 返回空，非 allow_empty 股日: {forbidden}"
            )
        return _empty_repair_patch_frame(), requested_codes, set()

    frame = normalize_codes_in_df(response.reset_index())
    expected_base = [*_REPAIR_PRICE_KEYS, *_REPAIR_PRICE_CORE_FIELDS]
    missing_core = set(expected_base) - set(frame.columns)
    if missing_core:
        raise RuntimeError(
            f"fetch-repair-patch {day.date()} API 返回缺核心字段: {sorted(missing_core)}"
        )
    synthetic_codes: set[str] = set()
    if "num_trades" not in frame.columns:
        frame["num_trades"] = 0.0
        synthetic_codes = set(frame["secu_code"].astype(str))

    frame = frame.loc[:, [*_REPAIR_PRICE_KEYS, *_REPAIR_PRICE_FIELDS]].copy()
    frame["datetime"] = pd.to_datetime(frame["datetime"], errors="coerce")
    if frame["datetime"].isna().any():
        raise RuntimeError(f"fetch-repair-patch {day.date()} API 返回非法 datetime")
    returned_days = set(frame["datetime"].dt.normalize())
    if returned_days != {day}:
        got = sorted(pd.Timestamp(value).strftime("%Y-%m-%d") for value in returned_days)
        raise RuntimeError(f"fetch-repair-patch 请求 {day.date()} 却返回日期 {got}")

    frame["secu_code"] = frame["secu_code"].astype(str)
    returned_codes = set(frame["secu_code"])
    unexpected = sorted(returned_codes - requested_codes)
    if unexpected:
        raise RuntimeError(f"fetch-repair-patch {day.date()} 返回未请求标的: {unexpected}")
    empty_codes = requested_codes - returned_codes
    forbidden_empty = sorted(code for code in empty_codes if not requested[code])
    if forbidden_empty:
        raise RuntimeError(
            f"fetch-repair-patch {day.date()} 请求股日无任何 bar: {forbidden_empty}"
        )
    if frame.duplicated(list(_REPAIR_PRICE_KEYS)).any():
        duplicate = frame.loc[
            frame.duplicated(list(_REPAIR_PRICE_KEYS), keep=False),
            list(_REPAIR_PRICE_KEYS),
        ].head(10)
        raise RuntimeError(
            f"fetch-repair-patch {day.date()} API 返回主键重复:\n"
            f"{duplicate.to_string(index=False)}"
        )
    return (
        frame.sort_values(list(_REPAIR_PRICE_KEYS)).reset_index(drop=True),
        empty_codes,
        synthetic_codes,
    )


def _fetch_repair_patch_day(
    rq,
    day: pd.Timestamp,
    requests: pd.DataFrame,
    *,
    batch_size: int,
    force: bool,
) -> tuple[pd.DataFrame, set[str], set[str]]:
    frames: list[pd.DataFrame] = []
    empty_codes: set[str] = set()
    synthetic_codes: set[str] = set()
    day_s = pd.Timestamp(day).strftime("%Y-%m-%d")
    allow_by_code = dict(zip(requests["secu_code"], requests["allow_empty"], strict=True))
    for batch_codes in _chunk_list(sorted(allow_by_code), batch_size):
        level, remaining = _check_quota_before()
        if level == "STOP" and not force:
            raise RuntimeError(
                f"fetch-repair-patch 配额 STOP，剩余 {remaining // 1024 // 1024} MB"
            )
        response = rq.get_price(
            order_book_ids=[to_rq_code(code) for code in batch_codes],
            start_date=day_s,
            end_date=day_s,
            frequency="1m",
            adjust_type="none",
            skip_suspended=False,
            fields=list(_REPAIR_PRICE_CORE_FIELDS),
            expect_df=True,
        )
        frame, batch_empty, batch_synthetic = _validate_repair_patch_response(
            response,
            day,
            {code: allow_by_code[code] for code in batch_codes},
        )
        _record_quota(
            "get_price",
            f"{_REPAIR_PRICE_DATASET}_repair_patch",
            len(batch_codes),
            len(frame),
            int(frame.memory_usage(deep=True).sum()),
        )
        if not frame.empty:
            frames.append(frame)
        empty_codes.update(batch_empty)
        synthetic_codes.update(batch_synthetic)

    result = (
        pd.concat(frames, ignore_index=True)
        if frames
        else _empty_repair_patch_frame()
    )
    if result.duplicated(list(_REPAIR_PRICE_KEYS)).any():
        raise RuntimeError(f"fetch-repair-patch {day_s} 跨 batch 主键重复")
    return (
        result.sort_values(list(_REPAIR_PRICE_KEYS)).reset_index(drop=True),
        empty_codes,
        synthetic_codes,
    )


def _stage_repair_patch_table(frame: pd.DataFrame, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{destination.stem}_",
        suffix=".repair-patch.parquet.tmp",
        dir=destination.parent,
    )
    os.close(fd)
    staged = Path(tmp_name)
    pq.write_table(
        pa.Table.from_pandas(frame, preserve_index=False),
        staged,
        compression="snappy",
    )
    return staged


def _stage_repair_patch_manifest(manifest: dict, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{destination.stem}_",
        suffix=".repair-patch.json.tmp",
        dir=destination.parent,
    )
    os.close(fd)
    staged = Path(tmp_name)
    staged.write_bytes(json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
    return staged


def _backup_regular_output(path: Path) -> Path | None:
    if not os.path.lexists(path):
        return None
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"repair patch 输出必须是普通文件: {path}")
    fd, backup_name = tempfile.mkstemp(
        prefix=f".{path.stem}_",
        suffix=".repair-patch-backup",
        dir=path.parent,
    )
    os.close(fd)
    backup = Path(backup_name)
    backup.unlink()
    os.link(path, backup)
    return backup


def _commit_repair_patch_bundle(
    staged_patch: Path,
    patch_path: Path,
    staged_manifest: Path,
    manifest_path: Path,
) -> None:
    destinations = ((patch_path, staged_patch), (manifest_path, staged_manifest))
    backups = {path: _backup_regular_output(path) for path, _ in destinations}
    committed: list[Path] = []
    try:
        for destination, staged in destinations:
            os.replace(staged, destination)
            committed.append(destination)
    except Exception:
        for destination in reversed(committed):
            backup = backups[destination]
            if backup is None:
                destination.unlink(missing_ok=True)
            else:
                os.replace(backup, destination)
                backups[destination] = None
        raise
    finally:
        staged_patch.unlink(missing_ok=True)
        staged_manifest.unlink(missing_ok=True)
        for backup in backups.values():
            if backup is not None:
                backup.unlink(missing_ok=True)


def fetch_repair_patch(
    inventory_path: Path,
    patch_path: Path,
    *,
    manifest_path: Path | None = None,
    batch_size: int = 100,
    force: bool = False,
) -> dict:
    """联网只拉 inventory 点状股日，生成可离线复用的小 parquet+manifest。"""
    if batch_size < 1:
        raise ValueError("fetch-repair-patch --batch-size 必须为正整数")
    inventory_path = Path(inventory_path)
    patch_path = _lexical_absolute_path(Path(patch_path))
    manifest_path = _lexical_absolute_path(
        Path(manifest_path) if manifest_path else _repair_patch_manifest_path(patch_path)
    )
    if patch_path == manifest_path:
        raise ValueError("patch 与 manifest 不能是同一文件")
    if not force:
        conflicts = [
            str(path)
            for path in (patch_path, manifest_path)
            if os.path.lexists(path)
        ]
        if conflicts:
            raise FileExistsError(f"repair patch 输出已存在，使用 --force 才可替换: {conflicts}")
    else:
        invalid_outputs = [
            str(path)
            for path in (patch_path, manifest_path)
            if os.path.lexists(path) and (path.is_symlink() or not path.is_file())
        ]
        if invalid_outputs:
            raise RuntimeError(f"repair patch --force 拒绝替换非普通文件: {invalid_outputs}")
    inventory = _load_repair_price_inventory(inventory_path)

    rq = _init_rq()
    frames: list[pd.DataFrame] = []
    empty_stock_days: list[dict] = []
    synthetic_stock_days: set[str] = set()
    for day, requests in inventory.groupby("date", sort=True):
        frame, empty_codes, synthetic_codes = _fetch_repair_patch_day(
            rq,
            day,
            requests,
            batch_size=batch_size,
            force=force,
        )
        if not frame.empty:
            frames.append(frame)
        day_s = pd.Timestamp(day).strftime("%Y-%m-%d")
        empty_stock_days.extend(
            {"date": day_s, "secu_code": code}
            for code in sorted(empty_codes)
        )
        synthetic_stock_days.update(
            f"{day_s}|{code}"
            for code in synthetic_codes
        )

    patch = (
        pd.concat(frames, ignore_index=True)
        if frames
        else _empty_repair_patch_frame()
    )
    patch = _normalize_repair_patch_output_schema(patch)
    patch = patch.sort_values(list(_REPAIR_PRICE_KEYS)).reset_index(drop=True)
    _assert_repair_price_frame_unique(patch, label="repair patch")
    requested_scope = _canonical_repair_scope(inventory)

    staged_patch = _stage_repair_patch_table(patch, patch_path)
    staged_manifest = None
    try:
        patch_sha256 = _sha256_file(staged_patch)
        patch_schema = _arrow_schema_contract(pq.read_schema(staged_patch))
        synthetic_fields = {}
        if synthetic_stock_days:
            synthetic_fields["num_trades"] = {
                "fill_value": 0.0,
                "reason": "RQData 2021-06-25 前不提供 num_trades；按 dataset README 口径填 0.0",
                "stock_days": sorted(synthetic_stock_days),
            }
        manifest = {
            "format": _REPAIR_PATCH_FORMAT,
            "version": _REPAIR_PATCH_VERSION,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "dataset": _REPAIR_PRICE_DATASET,
            "api_contract": _repair_patch_api_contract(),
            "primary_key": list(_REPAIR_PRICE_KEYS),
            "inventory": {
                "file": inventory_path.name,
                "sha256": _sha256_file(inventory_path),
                "rows": int(len(inventory)),
            },
            "requested_stock_days": requested_scope,
            "scope_sha256": _repair_scope_sha256(requested_scope),
            "empty_stock_days": sorted(
                empty_stock_days,
                key=lambda item: (item["date"], item["secu_code"]),
            ),
            "synthetic_fields": synthetic_fields,
            "patch": {
                "file": patch_path.name,
                "sha256": patch_sha256,
                "rows": int(len(patch)),
                "schema": patch_schema,
            },
        }
        staged_manifest = _stage_repair_patch_manifest(manifest, manifest_path)
        _commit_repair_patch_bundle(
            staged_patch,
            patch_path,
            staged_manifest,
            manifest_path,
        )
    finally:
        staged_patch.unlink(missing_ok=True)
        if staged_manifest is not None:
            staged_manifest.unlink(missing_ok=True)

    result = {
        "inventory": str(inventory_path.resolve()),
        "inventory_sha256": manifest["inventory"]["sha256"],
        "patch": str(patch_path),
        "manifest": str(manifest_path),
        "patch_sha256": manifest["patch"]["sha256"],
        "requested_stock_days": len(requested_scope),
        "empty_stock_days": len(empty_stock_days),
        "rows": int(len(patch)),
    }
    print("fetch-repair-patch COMPLETE:", json.dumps(result, ensure_ascii=False, sort_keys=True))
    return result


def _read_existing_repair_rows(path: Path, requests: pd.DataFrame) -> pd.DataFrame:
    """用 DNF predicate 只读待修股日，用于写前 changed-value 摘要。"""
    filters = []
    for row in requests.itertuples(index=False):
        start = pd.Timestamp(row.date).to_pydatetime()
        end = (pd.Timestamp(row.date) + pd.Timedelta(days=1)).to_pydatetime()
        filters.append([
            ("secu_code", "=", row.secu_code),
            ("datetime", ">=", start),
            ("datetime", "<", end),
        ])
    return pd.read_parquet(
        path,
        columns=[*_REPAIR_PRICE_KEYS, *_REPAIR_PRICE_FIELDS],
        filters=filters,
    )


def _repair_price_change_summary(existing: pd.DataFrame, fresh: pd.DataFrame) -> dict:
    """生成精炼 changed-key/value 摘要；样本上限 20 个 cell。"""
    old_duplicate_rows = int(existing.duplicated(list(_REPAIR_PRICE_KEYS), keep=False).sum())
    old = existing.drop_duplicates(list(_REPAIR_PRICE_KEYS), keep="last")
    merged = fresh.merge(old, on=list(_REPAIR_PRICE_KEYS), how="left", suffixes=("_new", "_old"), indicator=True)
    changed_key_mask = pd.Series(False, index=merged.index)
    changed_cells: dict[str, int] = {}
    samples: list[dict] = []
    for field in _REPAIR_PRICE_FIELDS:
        new = merged[f"{field}_new"]
        old_value = merged[f"{field}_old"]
        different = ~(new.eq(old_value) | (new.isna() & old_value.isna()))
        different &= merged["_merge"].eq("both")
        changed_cells[field] = int(different.sum())
        changed_key_mask |= different
        for idx in merged.index[different]:
            if len(samples) >= 20:
                break
            samples.append({
                "secu_code": str(merged.at[idx, "secu_code"]),
                "datetime": pd.Timestamp(merged.at[idx, "datetime"]).isoformat(),
                "field": field,
                "old": None if pd.isna(old_value.at[idx]) else old_value.at[idx].item()
                if hasattr(old_value.at[idx], "item") else old_value.at[idx],
                "new": None if pd.isna(new.at[idx]) else new.at[idx].item()
                if hasattr(new.at[idx], "item") else new.at[idx],
            })
    new_keys = merged["_merge"].eq("left_only")
    return {
        "fresh_rows": int(len(fresh)),
        "existing_rows": int(len(existing)),
        "old_duplicate_rows": old_duplicate_rows,
        "changed_keys": int(changed_key_mask.sum()),
        "unchanged_keys": int((merged["_merge"].eq("both") & ~changed_key_mask).sum()),
        "new_keys": int(new_keys.sum()),
        "changed_cells_by_field": changed_cells,
        "sample_changed_values": samples,
    }


def _assert_repair_price_frame_unique(frame: pd.DataFrame, *, label: str) -> None:
    """全表 ``(secu_code, datetime)`` 唯一性硬门。"""
    missing = set(_REPAIR_PRICE_KEYS) - set(frame.columns)
    if missing:
        raise RuntimeError(f"repair-price {label} 缺主键列: {sorted(missing)}")
    duplicated = frame.duplicated(list(_REPAIR_PRICE_KEYS), keep=False)
    if duplicated.any():
        sample = frame.loc[duplicated, list(_REPAIR_PRICE_KEYS)].head(10)
        raise RuntimeError(
            f"repair-price {label} 全年度主键重复 {int(duplicated.sum()):,} 行，拒绝静默修复无关数据:\n"
            f"{sample.to_string(index=False)}"
        )


def _assert_repair_price_fresh_coverage(
    actual: pd.DataFrame,
    fresh: pd.DataFrame,
    *,
    label: str,
) -> None:
    """证明 fresh 的每个分钟键在候选/写后文件中存在且字段值精确一致。"""
    _assert_repair_price_frame_unique(fresh, label="fresh")
    _assert_repair_price_frame_unique(actual, label=label)
    value_columns = [column for column in fresh.columns if column not in _REPAIR_PRICE_KEYS]
    merged = fresh.merge(
        actual,
        on=list(_REPAIR_PRICE_KEYS),
        how="left",
        suffixes=("_fresh", "_actual"),
        indicator=True,
        validate="one_to_one",
    )
    missing = merged["_merge"].ne("both")
    if missing.any():
        sample = merged.loc[missing, list(_REPAIR_PRICE_KEYS)].head(10)
        raise RuntimeError(
            f"repair-price {label} 缺 fresh 请求键 {int(missing.sum()):,} 个:\n"
            f"{sample.to_string(index=False)}"
        )
    for field in value_columns:
        expected = merged[f"{field}_fresh"]
        observed = merged[f"{field}_actual"]
        mismatch = ~(expected.eq(observed) | (expected.isna() & observed.isna()))
        if mismatch.any():
            idx = mismatch[mismatch].index[0]
            raise RuntimeError(
                f"repair-price {label} fresh 值未精确覆盖: "
                f"{merged.at[idx, 'secu_code']} {merged.at[idx, 'datetime']} {field} "
                f"expected={expected.at[idx]!r} actual={observed.at[idx]!r}"
            )


def _strict_arrow_key_order(
    table: pa.Table,
    previous_key: tuple[str, pd.Timestamp] | None,
    *,
    label: str,
) -> tuple[str, pd.Timestamp] | None:
    """以一个 row-group 为内存上限证明主键严格递增（因此全局唯一）。"""
    if not len(table):
        return previous_key
    keys = table.select(list(_REPAIR_PRICE_KEYS)).to_pandas()
    if keys.isna().any(axis=None):
        raise RuntimeError(f"repair-price {label} 主键含空值")
    keys["secu_code"] = keys["secu_code"].astype(str)
    keys["datetime"] = pd.to_datetime(keys["datetime"], errors="raise")
    index = pd.MultiIndex.from_frame(keys.loc[:, list(_REPAIR_PRICE_KEYS)])
    if index.has_duplicates:
        duplicate = keys.loc[index.duplicated(keep=False)].head(10)
        raise RuntimeError(
            f"repair-price {label} 全年度主键重复（row-group 内）:\n"
            f"{duplicate.to_string(index=False)}"
        )
    if not index.is_monotonic_increasing:
        raise RuntimeError(
            f"repair-price {label} 主键未按 (secu_code,datetime) 排序，"
            "无法用流式严格唯一门安全修复"
        )
    first = (str(keys.iloc[0]["secu_code"]), pd.Timestamp(keys.iloc[0]["datetime"]))
    last = (str(keys.iloc[-1]["secu_code"]), pd.Timestamp(keys.iloc[-1]["datetime"]))
    if previous_key is not None and first <= previous_key:
        raise RuntimeError(
            f"repair-price {label} 全年度主键重复或逆序（跨 row-group）: "
            f"previous={previous_key}, current={first}"
        )
    return last


def _assert_repair_price_year_file_unique(path: Path, *, label: str) -> int:
    """流式扫描 key row-group，证明年度全局严格有序且唯一。"""
    parquet = pq.ParquetFile(path)
    previous = None
    rows = 0
    for row_group in range(parquet.num_row_groups):
        table = parquet.read_row_group(row_group, columns=list(_REPAIR_PRICE_KEYS))
        previous = _strict_arrow_key_order(
            table,
            previous,
            label=f"{label} row_group={row_group}",
        )
        rows += len(table)
    if rows != parquet.metadata.num_rows:
        raise RuntimeError(
            f"repair-price {label} row count 漂移: scan={rows}, metadata={parquet.metadata.num_rows}"
        )
    return rows


def _repair_scope_mask_and_counts(
    table: pa.Table,
    requests: pd.DataFrame,
) -> tuple[pa.Array | pa.ChunkedArray | None, dict[str, int]]:
    """构造股日 delete scope mask；只在当前 row-group 内分配布尔数组。"""
    import pyarrow.compute as pc

    combined = None
    counts: dict[str, int] = {}
    datetime_type = table.schema.field("datetime").type
    for row in requests.itertuples(index=False):
        day = pd.Timestamp(row.date).normalize()
        start = pa.scalar(day.to_pydatetime(), type=datetime_type)
        end = pa.scalar((day + pd.Timedelta(days=1)).to_pydatetime(), type=datetime_type)
        mask = pc.and_(
            pc.equal(table["secu_code"], pa.scalar(str(row.secu_code))),
            pc.and_(
                pc.greater_equal(table["datetime"], start),
                pc.less(table["datetime"], end),
            ),
        )
        key = _repair_stock_day_key(day, str(row.secu_code))
        count = pc.sum(pc.cast(mask, pa.int64())).as_py()
        counts[key] = int(count or 0)
        combined = mask if combined is None else pc.or_(combined, mask)
    return combined, counts


def _sort_arrow_repair_keys(table: pa.Table) -> pa.Table:
    if len(table) < 2:
        return table
    import pyarrow.compute as pc

    indices = pc.sort_indices(
        table,
        sort_keys=[(key, "ascending") for key in _REPAIR_PRICE_KEYS],
    )
    return table.take(indices)


def _repair_patch_table_for_schema(fresh: pd.DataFrame, schema: pa.Schema) -> pa.Table:
    expected = set([*_REPAIR_PRICE_KEYS, *_REPAIR_PRICE_FIELDS])
    if set(schema.names) != expected:
        diff = sorted(set(schema.names) ^ expected)
        raise RuntimeError(f"repair-price 年度 raw schema 列集异常: {diff}")
    if set(fresh.columns) != expected:
        diff = sorted(set(fresh.columns) ^ expected)
        raise RuntimeError(f"repair-price patch schema 列集异常: {diff}")
    table = pa.Table.from_pandas(fresh.loc[:, schema.names], preserve_index=False)
    try:
        return table.cast(schema, safe=True)
    except (pa.ArrowInvalid, pa.ArrowNotImplementedError) as exc:
        raise RuntimeError(f"repair-price patch 无法安全 cast 到年度 raw schema: {exc}") from exc


def _stream_repair_year_candidate(
    source_path: Path,
    destination_tmp: Path,
    fresh: pd.DataFrame,
    requests: pd.DataFrame,
) -> dict:
    """流式 delete 股日 scope + 有序 merge 小 patch，内存 O(row-group + patch)。"""
    source = pq.ParquetFile(source_path)
    schema = source.schema_arrow
    patch_table = _sort_arrow_repair_keys(_repair_patch_table_for_schema(fresh, schema))
    patch_keys_frame = patch_table.select(list(_REPAIR_PRICE_KEYS)).to_pandas()
    patch_keys = [
        (str(row.secu_code), pd.Timestamp(row.datetime))
        for row in patch_keys_frame.itertuples(index=False)
    ]
    if patch_keys != sorted(patch_keys) or len(set(patch_keys)) != len(patch_keys):
        raise RuntimeError("repair-price patch 主键未严格有序唯一")

    requested_keys = [
        _repair_stock_day_key(row.date, row.secu_code)
        for row in requests.itertuples(index=False)
    ]
    request_allow_empty = {
        _repair_stock_day_key(row.date, row.secu_code): bool(row.allow_empty)
        for row in requests.itertuples(index=False)
    }
    patch_rows_by_scope = dict.fromkeys(requested_keys, 0)
    for row in fresh.itertuples(index=False):
        key = _repair_stock_day_key(pd.Timestamp(row.datetime).normalize(), row.secu_code)
        patch_rows_by_scope[key] += 1
    deleted_by_scope = dict.fromkeys(requested_keys, 0)
    input_previous = None
    output_previous = None
    input_rows = 0
    output_rows = 0
    patch_cursor = 0
    writer = pq.ParquetWriter(destination_tmp, schema, compression="snappy")
    try:
        for row_group in range(source.num_row_groups):
            table = source.read_row_group(row_group)
            input_previous = _strict_arrow_key_order(
                table,
                input_previous,
                label=f"{source_path.name} 写前 row_group={row_group}",
            )
            input_rows += len(table)
            delete_mask, counts = _repair_scope_mask_and_counts(table, requests)
            for key, count in counts.items():
                deleted_by_scope[key] += count
            if delete_mask is not None:
                import pyarrow.compute as pc

                retained = table.filter(pc.invert(delete_mask))
            else:  # pragma: no cover - requests 非空硬门
                retained = table

            patch_end = bisect.bisect_right(patch_keys, input_previous)
            addition = patch_table.slice(patch_cursor, patch_end - patch_cursor)
            patch_cursor = patch_end
            if len(addition):
                candidate = _sort_arrow_repair_keys(
                    pa.concat_tables([retained, addition], promote_options="none")
                )
            else:
                candidate = retained
            if len(candidate):
                output_previous = _strict_arrow_key_order(
                    candidate,
                    output_previous,
                    label=f"{source_path.name} 候选 row_group={row_group}",
                )
                writer.write_table(candidate)
                output_rows += len(candidate)

        remainder = patch_table.slice(patch_cursor)
        if len(remainder):
            output_previous = _strict_arrow_key_order(
                remainder,
                output_previous,
                label=f"{source_path.name} 候选 patch tail",
            )
            writer.write_table(remainder)
            output_rows += len(remainder)
    finally:
        writer.close()

    if input_rows != source.metadata.num_rows:
        raise RuntimeError(
            f"repair-price {source_path.name} 输入行数漂移: "
            f"scan={input_rows}, metadata={source.metadata.num_rows}"
        )
    missing_existing = sorted(
        key
        for key, count in deleted_by_scope.items()
        if count == 0
        and not (request_allow_empty[key] and patch_rows_by_scope[key] == 0)
    )
    if missing_existing:
        raise RuntimeError(
            f"repair-price {source_path.name} 待修股日在现有 raw 无任何行: {missing_existing}"
        )
    deleted_rows = sum(deleted_by_scope.values())
    expected_output = input_rows - deleted_rows + len(patch_table)
    if output_rows != expected_output:
        raise RuntimeError(
            f"repair-price {source_path.name} row-count 恒等式失败: "
            f"output={output_rows}, input={input_rows}, deleted={deleted_rows}, "
            f"patch={len(patch_table)}"
        )
    return {
        "input_rows": input_rows,
        "deleted_rows": deleted_rows,
        "inserted_rows": len(patch_table),
        "output_rows": output_rows,
        "deleted_by_stock_day": deleted_by_scope,
    }


def _scan_repair_year_scope(
    path: Path,
    requests: pd.DataFrame,
    *,
    label: str,
) -> tuple[int, pd.DataFrame, dict[str, int]]:
    """写后流式唯一门，并只收集请求股日的小 scope。"""
    parquet = pq.ParquetFile(path)
    previous = None
    rows = 0
    scope_tables: list[pa.Table] = []
    scope_counts = {
        _repair_stock_day_key(row.date, row.secu_code): 0
        for row in requests.itertuples(index=False)
    }
    for row_group in range(parquet.num_row_groups):
        table = parquet.read_row_group(row_group)
        previous = _strict_arrow_key_order(
            table,
            previous,
            label=f"{label} row_group={row_group}",
        )
        rows += len(table)
        mask, counts = _repair_scope_mask_and_counts(table, requests)
        for key, count in counts.items():
            scope_counts[key] += count
        if mask is not None and any(counts.values()):
            scoped = table.filter(mask)
            if len(scoped):
                scope_tables.append(scoped)
    if rows != parquet.metadata.num_rows:
        raise RuntimeError(
            f"repair-price {label} row count 漂移: scan={rows}, metadata={parquet.metadata.num_rows}"
        )
    if scope_tables:
        scope = _sort_arrow_repair_keys(pa.concat_tables(scope_tables)).to_pandas()
    else:
        scope = _empty_repair_patch_frame().loc[:, parquet.schema_arrow.names]
    return rows, scope, scope_counts


def _validate_repair_price_year_file(
    path: Path,
    fresh: pd.DataFrame,
    *,
    label: str,
    requests: pd.DataFrame | None = None,
    expected_rows: int | None = None,
) -> None:
    """写后全年度流式唯一门 + 请求 scope 与 patch 精确相等。"""
    if requests is None:
        requests = fresh.loc[:, ["secu_code", "datetime"]].copy()
        requests["date"] = pd.to_datetime(requests["datetime"]).dt.normalize()
        requests = requests.loc[:, ["date", "secu_code"]].drop_duplicates()
        requests["allow_empty"] = False
    rows, actual, scope_counts = _scan_repair_year_scope(path, requests, label=label)
    if expected_rows is not None and rows != expected_rows:
        raise RuntimeError(
            f"repair-price {label} 写后总行数不符: expected={expected_rows}, actual={rows}"
        )
    schema_names = pq.ParquetFile(path).schema_arrow.names
    actual = actual.loc[:, schema_names]
    fresh = fresh.loc[:, schema_names]
    _assert_repair_price_frame_unique(actual, label=f"{label} scope")
    _assert_repair_price_frame_unique(fresh, label="fresh")
    if len(actual) != len(fresh):
        raise RuntimeError(
            f"repair-price {label} scope 行数不等于 patch: actual={len(actual)}, patch={len(fresh)}"
        )
    _assert_repair_price_fresh_coverage(actual, fresh, label=f"{label} scope")
    expected_counts = (
        fresh.assign(date=pd.to_datetime(fresh["datetime"]).dt.normalize())
        .groupby(["date", "secu_code"], sort=False)
        .size()
        .to_dict()
    )
    for row in requests.itertuples(index=False):
        key = _repair_stock_day_key(row.date, row.secu_code)
        expected = int(expected_counts.get((pd.Timestamp(row.date), row.secu_code), 0))
        if scope_counts[key] != expected:
            raise RuntimeError(
                f"repair-price {label} 股日 scope 覆盖不符: {key}, "
                f"expected={expected}, actual={scope_counts[key]}"
            )


def _backup_repair_price_year(path: Path) -> Path:
    """同目录零拷贝备份：年度软链保留软链，普通文件建立硬链。"""
    fd, backup_name = tempfile.mkstemp(prefix=f".{path.stem}_", suffix=".repair-backup", dir=path.parent)
    os.close(fd)
    backup = Path(backup_name)
    backup.unlink()
    if path.is_symlink():
        backup.symlink_to(os.readlink(path))
    else:
        os.link(path, backup)
    return backup


def _write_repair_price_year(
    path: Path,
    fresh: pd.DataFrame,
    requests: pd.DataFrame | None = None,
) -> dict:
    """row-group 流式候选 + 原子提交；兼容旧 ``repair-price`` 调用。"""
    if requests is None:
        requests = fresh.loc[:, ["secu_code", "datetime"]].copy()
        requests["date"] = pd.to_datetime(requests["datetime"]).dt.normalize()
        requests = requests.loc[:, ["date", "secu_code"]].drop_duplicates()
        requests["allow_empty"] = False
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.stem}_", suffix=".repair.parquet.tmp", dir=path.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    backup = None
    try:
        stats = _stream_repair_year_candidate(path, tmp, fresh, requests)
        backup = _backup_repair_price_year(path)
        os.replace(tmp, path)
        try:
            _validate_repair_price_year_file(
                path,
                fresh,
                label=f"{path.name} 写后",
                requests=requests,
                expected_rows=stats["output_rows"],
            )
        except Exception as exc:
            try:
                os.replace(backup, path)
                backup = None
            except Exception as rollback_exc:
                raise RuntimeError(
                    f"repair-price {path.name} 写后验证失败且回滚失败: {rollback_exc}"
                ) from exc
            raise RuntimeError(f"repair-price {path.name} 写后验证失败，已原子回滚") from exc
    finally:
        tmp.unlink(missing_ok=True)
        if backup is not None:
            backup.unlink(missing_ok=True)
    return stats


def _load_manifest_requested_scope(manifest: dict) -> pd.DataFrame:
    items = manifest.get("requested_stock_days")
    if not isinstance(items, list) or not items:
        raise ValueError("repair patch manifest requested_stock_days 必须为非空列表")
    rows = []
    for item in items:
        if not isinstance(item, dict) or set(item) != {"date", "secu_code", "allow_empty"}:
            raise ValueError("repair patch requested_stock_days item schema 异常")
        if type(item["allow_empty"]) is not bool:
            raise ValueError("repair patch requested_stock_days.allow_empty 必须为 bool")
        day = pd.to_datetime(item["date"], errors="coerce")
        if pd.isna(day) or pd.Timestamp(day).strftime("%Y-%m-%d") != item["date"]:
            raise ValueError(f"repair patch manifest 日期非法: {item['date']!r}")
        code = str(item["secu_code"])
        if not _REPAIR_PRICE_CODE_RE.fullmatch(code):
            raise ValueError(f"repair patch manifest A股代码非法: {code!r}")
        rows.append({
            "date": pd.Timestamp(day).normalize(),
            "secu_code": code,
            "allow_empty": item["allow_empty"],
        })
    scope = pd.DataFrame(rows)
    if scope.duplicated(["date", "secu_code"]).any():
        raise ValueError("repair patch manifest requested_stock_days 重复")
    scope = scope.sort_values(["date", "secu_code"]).reset_index(drop=True)
    if _canonical_repair_scope(scope) != items:
        raise ValueError("repair patch manifest requested_stock_days 必须规范排序")
    if manifest.get("scope_sha256") != _repair_scope_sha256(items):
        raise ValueError("repair patch manifest scope_sha256 不匹配")
    return scope


def _load_manifest_empty_scope(manifest: dict) -> set[str]:
    items = manifest.get("empty_stock_days")
    if not isinstance(items, list):
        raise ValueError("repair patch manifest empty_stock_days 必须为列表")
    keys: list[str] = []
    canonical = []
    for item in items:
        if not isinstance(item, dict) or set(item) != {"date", "secu_code"}:
            raise ValueError("repair patch empty_stock_days item schema 异常")
        day = pd.to_datetime(item["date"], errors="coerce")
        code = str(item["secu_code"])
        if pd.isna(day) or pd.Timestamp(day).strftime("%Y-%m-%d") != item["date"]:
            raise ValueError(f"repair patch empty 日期非法: {item['date']!r}")
        if not _REPAIR_PRICE_CODE_RE.fullmatch(code):
            raise ValueError(f"repair patch empty A股代码非法: {code!r}")
        key = _repair_stock_day_key(pd.Timestamp(day), code)
        keys.append(key)
        canonical.append({"date": item["date"], "secu_code": code})
    if len(keys) != len(set(keys)):
        raise ValueError("repair patch manifest empty_stock_days 重复")
    if canonical != sorted(canonical, key=lambda item: (item["date"], item["secu_code"])):
        raise ValueError("repair patch manifest empty_stock_days 必须规范排序")
    return set(keys)


def _validate_repair_patch_synthetic_fields(
    manifest: dict,
    patch: pd.DataFrame,
    requested_keys: set[str],
    empty_keys: set[str],
) -> None:
    synthetic = manifest.get("synthetic_fields")
    if not isinstance(synthetic, dict) or set(synthetic) - {"num_trades"}:
        raise ValueError("repair patch manifest synthetic_fields 异常")
    if "num_trades" not in synthetic:
        return
    spec = synthetic["num_trades"]
    if not isinstance(spec, dict) or set(spec) != {"fill_value", "reason", "stock_days"}:
        raise ValueError("repair patch manifest synthetic num_trades schema 异常")
    if spec["fill_value"] != 0.0 or not isinstance(spec["reason"], str):
        raise ValueError("repair patch synthetic num_trades 口径异常")
    stock_days = spec["stock_days"]
    if not isinstance(stock_days, list) or stock_days != sorted(set(stock_days)):
        raise ValueError("repair patch synthetic num_trades stock_days 必须唯一排序")
    synthetic_keys = set(stock_days)
    if not synthetic_keys <= requested_keys or synthetic_keys & empty_keys:
        raise ValueError("repair patch synthetic num_trades scope 越界")
    patch_keys = pd.Series([
        _repair_stock_day_key(day, code)
        for day, code in zip(
            pd.to_datetime(patch["datetime"]).dt.normalize(),
            patch["secu_code"],
            strict=True,
        )
    ], index=patch.index)
    selected = patch_keys.isin(synthetic_keys)
    if synthetic_keys - set(patch_keys[selected]):
        raise ValueError("repair patch synthetic num_trades 声明股日无 patch 行")
    if not patch.loc[selected, "num_trades"].eq(0.0).all():
        raise ValueError("repair patch synthetic num_trades 值不是 0.0")


def _load_and_validate_repair_patch(
    patch_path: Path,
    inventory_path: Path,
    manifest_path: Path | None = None,
) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """离线校验 manifest/sha/schema/scope；不 import、不初始化 rqdatac。"""
    patch_path = _lexical_absolute_path(Path(patch_path))
    inventory_path = _lexical_absolute_path(Path(inventory_path))
    manifest_path = _lexical_absolute_path(
        Path(manifest_path) if manifest_path else _repair_patch_manifest_path(patch_path)
    )
    if not patch_path.is_file() or patch_path.is_symlink():
        raise FileNotFoundError(f"repair patch parquet 不存在或不是普通文件: {patch_path}")
    if not inventory_path.is_file() or inventory_path.is_symlink():
        raise FileNotFoundError(
            f"repair patch inventory 不存在或不是普通文件: {inventory_path}"
        )
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise FileNotFoundError(f"repair patch manifest 不存在或不是普通文件: {manifest_path}")
    manifest = json.loads(manifest_path.read_text("utf-8"))
    expected_manifest_keys = {
        "format",
        "version",
        "created_at",
        "dataset",
        "api_contract",
        "primary_key",
        "inventory",
        "requested_stock_days",
        "scope_sha256",
        "empty_stock_days",
        "synthetic_fields",
        "patch",
    }
    if not isinstance(manifest, dict) or set(manifest) != expected_manifest_keys:
        raise ValueError("repair patch manifest 顶层 schema 异常")
    if manifest.get("format") != _REPAIR_PATCH_FORMAT:
        raise ValueError("repair patch manifest format 不匹配")
    if manifest.get("version") != _REPAIR_PATCH_VERSION:
        raise ValueError("repair patch manifest version 不支持")
    if manifest.get("dataset") != _REPAIR_PRICE_DATASET:
        raise ValueError("repair patch manifest dataset 不匹配")
    if manifest.get("api_contract") != _repair_patch_api_contract():
        raise ValueError("repair patch manifest API 口径不匹配")
    if manifest.get("primary_key") != list(_REPAIR_PRICE_KEYS):
        raise ValueError("repair patch manifest primary_key 不匹配")
    if not isinstance(manifest.get("created_at"), str):
        raise ValueError("repair patch manifest created_at 异常")
    inventory_spec = manifest.get("inventory")
    if not isinstance(inventory_spec, dict) or set(inventory_spec) != {"file", "sha256", "rows"}:
        raise ValueError("repair patch manifest inventory schema 异常")
    if (
        not isinstance(inventory_spec["file"], str)
        or not isinstance(inventory_spec["rows"], int)
        or inventory_spec["rows"] < 1
        or not isinstance(inventory_spec["sha256"], str)
        or not re.fullmatch(r"[0-9a-f]{64}", inventory_spec["sha256"])
    ):
        raise ValueError("repair patch manifest inventory 元数据异常")
    if inventory_spec["file"] != inventory_path.name:
        raise ValueError("repair patch manifest inventory file 与外部 inventory 文件名不匹配")
    if inventory_spec["sha256"] != _sha256_file(inventory_path):
        raise ValueError("repair patch inventory sha256 不匹配（scope 外部锚损坏）")

    patch_spec = manifest.get("patch")
    if not isinstance(patch_spec, dict) or set(patch_spec) != {"file", "sha256", "rows", "schema"}:
        raise ValueError("repair patch manifest patch schema 异常")
    if patch_spec["file"] != patch_path.name:
        raise ValueError("repair patch manifest file 与 parquet 文件名不匹配")
    actual_sha = _sha256_file(patch_path)
    if patch_spec["sha256"] != actual_sha:
        raise ValueError("repair patch parquet sha256 不匹配（文件被篡改或传输损坏）")
    actual_schema = _arrow_schema_contract(pq.read_schema(patch_path))
    if patch_spec["schema"] != actual_schema:
        raise ValueError("repair patch parquet schema 与 manifest 不匹配")
    expected_columns = [*_REPAIR_PRICE_KEYS, *_REPAIR_PRICE_FIELDS]
    if [field["name"] for field in actual_schema] != expected_columns:
        raise ValueError("repair patch parquet 字段顺序/集合不符合固定契约")
    expected_schema = _arrow_schema_contract(
        pa.Table.from_pandas(_empty_repair_patch_frame(), preserve_index=False).schema
    )
    if actual_schema != expected_schema:
        raise ValueError("repair patch parquet dtype 不符合固定 string/timestamp[ns]/float64 契约")

    patch = pd.read_parquet(patch_path)
    if len(patch) != patch_spec["rows"]:
        raise ValueError("repair patch parquet 行数与 manifest 不匹配")
    patch["datetime"] = pd.to_datetime(patch["datetime"], errors="coerce")
    if patch["datetime"].isna().any() or patch["secu_code"].isna().any():
        raise ValueError("repair patch 主键含非法值")
    patch["secu_code"] = patch["secu_code"].astype(str)
    invalid_codes = sorted(set(patch.loc[
        ~patch["secu_code"].str.fullmatch(_REPAIR_PRICE_CODE_RE),
        "secu_code",
    ]))
    if invalid_codes:
        raise ValueError(f"repair patch 含非法代码: {invalid_codes[:10]}")
    patch = patch.sort_values(list(_REPAIR_PRICE_KEYS)).reset_index(drop=True)
    _assert_repair_price_frame_unique(patch, label="repair patch apply preflight")

    manifest_requests = _load_manifest_requested_scope(manifest)
    requests = _load_repair_price_inventory(inventory_path)
    if inventory_spec["rows"] != len(requests):
        raise ValueError("repair patch manifest inventory rows 与 requested scope 不一致")
    if _canonical_repair_scope(requests) != _canonical_repair_scope(manifest_requests):
        raise ValueError("repair patch manifest requested scope 与外部 inventory 不一致")
    requested_allow = {
        _repair_stock_day_key(row.date, row.secu_code): bool(row.allow_empty)
        for row in requests.itertuples(index=False)
    }
    requested_keys = set(requested_allow)
    patch_stock_days = {
        _repair_stock_day_key(day, code)
        for day, code in zip(
            patch["datetime"].dt.normalize(),
            patch["secu_code"],
            strict=True,
        )
    }
    extra = sorted(patch_stock_days - requested_keys)
    if extra:
        raise ValueError(f"repair patch 含 manifest scope 外额外股日: {extra}")
    actual_empty = requested_keys - patch_stock_days
    forbidden_empty = sorted(key for key in actual_empty if not requested_allow[key])
    if forbidden_empty:
        raise ValueError(f"repair patch 缺非 allow_empty 请求股日: {forbidden_empty}")
    manifest_empty = _load_manifest_empty_scope(manifest)
    if manifest_empty != actual_empty:
        raise ValueError(
            "repair patch empty_stock_days 与 parquet 实际空股日不一致: "
            f"manifest={sorted(manifest_empty)}, actual={sorted(actual_empty)}"
        )
    if any(not requested_allow[key] for key in manifest_empty):
        raise ValueError("repair patch delete-only 股日未显式 allow_empty")
    _validate_repair_patch_synthetic_fields(
        manifest,
        patch,
        requested_keys,
        manifest_empty,
    )
    return manifest, patch, requests


def _repair_patch_progress_path(dataset_dir: Path, patch_sha256: str) -> Path:
    target = str(_lexical_absolute_path(dataset_dir))
    target_id = hashlib.sha256(target.encode("utf-8")).hexdigest()[:12]
    return PROGRESS_DIR / (
        f"{_REPAIR_PRICE_DATASET}.apply_repair_patch.{target_id}.{patch_sha256[:12]}.json"
    )


def _repair_transaction_journal_path(dataset_dir: Path) -> Path:
    return Path(dataset_dir) / ".repair_patch_transaction.json"


@contextlib.contextmanager
def _repair_patch_single_writer_lock(dataset_dir: Path):
    """持有覆盖 recovery→preflight→transaction→progress 的 crash-safe flock。"""
    dataset_dir = _lexical_absolute_path(dataset_dir)
    lock_path = dataset_dir / ".repair_patch_writer.lock"
    try:
        descriptor = os.open(
            lock_path,
            os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        )
    except OSError as exc:
        raise RuntimeError(f"apply-repair-patch lock 节点不安全或不可用: {exc}") from exc
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
        os.close(descriptor)
        raise RuntimeError(f"apply-repair-patch lock 必须是普通文件: {lock_path}")
    locked = False
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except BlockingIOError as exc:
            try:
                holder = lock_path.read_text("utf-8").strip()
            except OSError:
                holder = "unavailable"
            raise RuntimeError(
                f"apply-repair-patch 已有活跃单写者: {holder or 'unknown'}"
            ) from exc
        except OSError as exc:
            raise RuntimeError(
                f"apply-repair-patch 文件系统不支持可靠 flock，fail-closed: {exc}"
            ) from exc

        metadata = {
            "pid": os.getpid(),
            "host": socket.gethostname(),
            "acquired_at": datetime.now().isoformat(timespec="seconds"),
        }
        payload = json.dumps(metadata, ensure_ascii=False, sort_keys=True).encode("utf-8")
        os.ftruncate(descriptor, 0)
        os.lseek(descriptor, 0, os.SEEK_SET)
        os.write(descriptor, payload)
        os.fsync(descriptor)
        yield metadata
    finally:
        try:
            if locked:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)


def _validate_repair_transaction_journal(
    journal: dict,
    dataset_dir: Path,
) -> list[dict]:
    expected_keys = {
        "format",
        "version",
        "transaction_id",
        "state",
        "created_at",
        "dataset_dir",
        "patch_sha256",
        "entries",
    }
    if not isinstance(journal, dict) or set(journal) != expected_keys:
        raise RuntimeError("repair transaction journal schema 异常")
    if journal["format"] != _REPAIR_TRANSACTION_FORMAT:
        raise RuntimeError("repair transaction journal format 异常")
    if journal["version"] != _REPAIR_TRANSACTION_VERSION:
        raise RuntimeError("repair transaction journal version 不支持")
    if journal["state"] not in {"staging", "prepared"}:
        raise RuntimeError("repair transaction journal state 异常")
    transaction_id = journal["transaction_id"]
    if not isinstance(transaction_id, str) or not re.fullmatch(r"[0-9a-f]{32}", transaction_id):
        raise RuntimeError("repair transaction journal transaction_id 异常")
    if not isinstance(journal["created_at"], str):
        raise RuntimeError("repair transaction journal created_at 异常")
    if journal["dataset_dir"] != str(_lexical_absolute_path(dataset_dir)):
        raise RuntimeError("repair transaction journal dataset_dir 越界")
    if not re.fullmatch(r"[0-9a-f]{64}", str(journal["patch_sha256"])):
        raise RuntimeError("repair transaction journal patch_sha256 异常")
    entries = journal["entries"]
    if not isinstance(entries, list) or not entries:
        raise RuntimeError("repair transaction journal entries 为空")
    expected_entry_keys = {"year", "target", "backup", "staged"}
    years = []
    root = _lexical_absolute_path(dataset_dir)
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != expected_entry_keys:
            raise RuntimeError("repair transaction journal entry schema 异常")
        year = entry["year"]
        if not isinstance(year, int):
            raise RuntimeError("repair transaction journal year 异常")
        years.append(year)
        target = _lexical_absolute_path(Path(entry["target"]))
        backup = _lexical_absolute_path(Path(entry["backup"]))
        staged = _lexical_absolute_path(Path(entry["staged"]))
        if any(path.parent != root for path in (target, backup, staged)):
            raise RuntimeError("repair transaction journal path 越出 dataset_dir")
        if target != root / f"{year}.parquet":
            raise RuntimeError("repair transaction journal target/year 不匹配")
        if backup != root / f".repair-txn-{transaction_id}-{year}.backup":
            raise RuntimeError("repair transaction journal backup 路径不匹配")
        if staged != root / f".repair-txn-{transaction_id}-{year}.staged.parquet":
            raise RuntimeError("repair transaction journal staged 路径不匹配")
    if years != sorted(set(years)):
        raise RuntimeError("repair transaction journal years 必须唯一排序")
    return entries


def _clone_repair_backup_to_target(backup: Path, target: Path) -> None:
    """保留唯一 backup，用临时 hardlink/symlink 原子恢复 target，可重复执行。"""
    if not os.path.lexists(backup):
        raise RuntimeError(f"repair transaction backup 缺失: {backup}")
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.stem}_",
        suffix=".repair-restore.tmp",
        dir=target.parent,
    )
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.unlink()
    try:
        if backup.is_symlink():
            tmp.symlink_to(os.readlink(backup))
        elif backup.is_file():
            os.link(backup, tmp)
        else:
            raise RuntimeError(f"repair transaction backup 类型异常: {backup}")
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def _repair_target_matches_backup(target: Path, backup: Path) -> bool:
    if backup.is_symlink():
        return target.is_symlink() and os.readlink(target) == os.readlink(backup)
    return (
        not target.is_symlink()
        and target.is_file()
        and os.path.samefile(target, backup)
    )


def _cleanup_repair_transaction_artifacts(entries: list[dict]) -> None:
    for entry in entries:
        Path(entry["staged"]).unlink(missing_ok=True)
        Path(entry["backup"]).unlink(missing_ok=True)


def _recover_repair_patch_transaction(dataset_dir: Path) -> dict:
    """幂等恢复未完成事务；journal 始终先于唯一 backup 删除。"""
    dataset_dir = _lexical_absolute_path(dataset_dir)
    journal_path = _repair_transaction_journal_path(dataset_dir)
    if not os.path.lexists(journal_path):
        return {"recovered": False}
    if journal_path.is_symlink() or not journal_path.is_file():
        raise RuntimeError(f"repair transaction journal 不是普通文件: {journal_path}")
    journal = json.loads(journal_path.read_text("utf-8"))
    entries = _validate_repair_transaction_journal(journal, dataset_dir)

    if journal["state"] == "prepared":
        # backup 不被 os.replace 消费；任意一步再中断，下次仍可完整重放。
        for entry in entries:
            _clone_repair_backup_to_target(
                Path(entry["backup"]),
                Path(entry["target"]),
            )
        _fsync_directory(dataset_dir)
        mismatched = [
            entry["year"]
            for entry in entries
            if not _repair_target_matches_backup(
                Path(entry["target"]),
                Path(entry["backup"]),
            )
        ]
        if mismatched:
            raise RuntimeError(f"repair transaction 恢复验证失败: {mismatched}")

    # staging 状态从未允许 commit；prepared 已恢复且验证。先删除/持久化 journal，
    # 再清理 artifacts，崩溃最多留下孤儿备份，绝不留下 journal 指向缺失备份。
    journal_path.unlink()
    _fsync_directory(dataset_dir)
    _cleanup_repair_transaction_artifacts(entries)
    _fsync_directory(dataset_dir)
    result = {
        "recovered": True,
        "transaction_id": journal["transaction_id"],
        "state": journal["state"],
        "years": [entry["year"] for entry in entries],
        "patch_sha256": journal["patch_sha256"],
    }
    print("apply-repair-patch RECOVERED:", json.dumps(result, ensure_ascii=False, sort_keys=True))
    return result


def _finish_repair_patch_transaction(dataset_dir: Path, entries: list[dict]) -> None:
    """提交点：journal 删除持久化后，backup 才从可恢复状态转为可清理。"""
    journal_path = _repair_transaction_journal_path(dataset_dir)
    journal_path.unlink()
    _fsync_directory(dataset_dir)
    _cleanup_repair_transaction_artifacts(entries)
    _fsync_directory(dataset_dir)


def _apply_repair_patch_years_transaction(
    dataset_dir: Path,
    patch: pd.DataFrame,
    requests: pd.DataFrame,
    years: list[int],
    patch_sha256: str,
) -> dict[str, dict]:
    """journal 驱动的全年度 staging/commit/validate，崩溃后可自动回滚。"""
    dataset_dir = _lexical_absolute_path(dataset_dir)
    journal_path = _repair_transaction_journal_path(dataset_dir)
    if os.path.lexists(journal_path):
        raise RuntimeError("repair transaction journal 未恢复，拒绝启动新事务")
    transaction_id = uuid.uuid4().hex
    entries = [
        {
            "year": year,
            "target": str(dataset_dir / f"{year}.parquet"),
            "backup": str(dataset_dir / f".repair-txn-{transaction_id}-{year}.backup"),
            "staged": str(dataset_dir / f".repair-txn-{transaction_id}-{year}.staged.parquet"),
        }
        for year in years
    ]
    journal = {
        "format": _REPAIR_TRANSACTION_FORMAT,
        "version": _REPAIR_TRANSACTION_VERSION,
        "transaction_id": transaction_id,
        "state": "staging",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "dataset_dir": str(dataset_dir),
        "patch_sha256": patch_sha256,
        "entries": entries,
    }
    _atomic_write_json(journal, journal_path)
    stats_by_year: dict[str, dict] = {}
    try:
        # 阶段一：所有年度候选与输入唯一/行数恒等式必须先全部通过，raw 零修改。
        for entry in entries:
            year = entry["year"]
            year_path = Path(entry["target"])
            year_requests = requests.loc[
                requests["year"].eq(year),
                ["date", "secu_code", "allow_empty"],
            ].copy()
            year_patch = patch.loc[
                patch["year"].eq(year),
                [*_REPAIR_PRICE_KEYS, *_REPAIR_PRICE_FIELDS],
            ].copy()
            stats_by_year[str(year)] = _stream_repair_year_candidate(
                year_path,
                Path(entry["staged"]),
                year_patch,
                year_requests,
            )

        # 阶段二：建立不消费的零拷贝备份，持久化 prepared journal 后才允许 commit。
        for entry in entries:
            target = Path(entry["target"])
            backup = Path(entry["backup"])
            if target.is_symlink():
                backup.symlink_to(os.readlink(target))
            else:
                os.link(target, backup)
        _fsync_directory(dataset_dir)
        journal["state"] = "prepared"
        _atomic_write_json(journal, journal_path)
        for entry in entries:
            os.replace(entry["staged"], entry["target"])
        _fsync_directory(dataset_dir)

        # 阶段三：全部年度写后唯一/scope/row-count 验证；任一失败回滚四年整体。
        for year in years:
            year_requests = requests.loc[
                requests["year"].eq(year),
                ["date", "secu_code", "allow_empty"],
            ].copy()
            year_patch = patch.loc[
                patch["year"].eq(year),
                [*_REPAIR_PRICE_KEYS, *_REPAIR_PRICE_FIELDS],
            ].copy()
            _validate_repair_price_year_file(
                dataset_dir / f"{year}.parquet",
                year_patch,
                label=f"{year}.parquet 写后",
                requests=year_requests,
                expected_rows=stats_by_year[str(year)]["output_rows"],
            )
        _finish_repair_patch_transaction(dataset_dir, entries)
    except BaseException as exc:
        try:
            _recover_repair_patch_transaction(dataset_dir)
        except BaseException as recovery_exc:
            raise RuntimeError(
                "apply-repair-patch 事务失败且自动恢复失败；journal/backup 已保留"
            ) from recovery_exc
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        raise RuntimeError("apply-repair-patch 跨年度事务失败，已全部原子回滚") from exc
    return stats_by_year


def apply_repair_patch(
    patch_path: Path,
    inventory_path: Path,
    *,
    manifest_path: Path | None = None,
    dataset_dir: Path | None = None,
    dry_run: bool = False,
) -> dict:
    """持有 dataset 单写锁，完全离线应用同一 patch 到本地/云端 raw。"""
    dataset_dir = _lexical_absolute_path(
        Path(dataset_dir) if dataset_dir else CACHE_ROOT / _REPAIR_PRICE_DATASET
    )
    _assert_repair_price_overlay(dataset_dir)
    with _repair_patch_single_writer_lock(dataset_dir):
        return _apply_repair_patch_locked(
            patch_path,
            inventory_path,
            manifest_path=manifest_path,
            dataset_dir=dataset_dir,
            dry_run=dry_run,
        )


def _apply_repair_patch_locked(
    patch_path: Path,
    inventory_path: Path,
    *,
    manifest_path: Path | None,
    dataset_dir: Path,
    dry_run: bool,
) -> dict:
    """锁内执行 recovery→bundle/preflight→transaction→progress。"""
    patch_path = _lexical_absolute_path(Path(patch_path))
    inventory_path = _lexical_absolute_path(Path(inventory_path))
    manifest_path = _lexical_absolute_path(
        Path(manifest_path) if manifest_path else _repair_patch_manifest_path(patch_path)
    )
    dataset_dir = _lexical_absolute_path(Path(dataset_dir))
    _assert_repair_price_overlay(dataset_dir)
    recovery = _recover_repair_patch_transaction(dataset_dir)
    manifest, patch, requests = _load_and_validate_repair_patch(
        patch_path,
        inventory_path,
        manifest_path,
    )
    requests = requests.copy()
    requests["year"] = requests["date"].dt.year
    patch = patch.copy()
    patch["year"] = patch["datetime"].dt.year
    years = sorted(int(year) for year in requests["year"].unique())
    missing_years = [year for year in years if not (dataset_dir / f"{year}.parquet").exists()]
    if missing_years:
        raise FileNotFoundError(f"apply-repair-patch 缺现有年度 raw: {missing_years}")

    # 所有年度先流式通过输入唯一门，避免后续年度失败时产生可预见的部分提交。
    input_rows = {
        str(year): _assert_repair_price_year_file_unique(
            dataset_dir / f"{year}.parquet",
            label=f"{year}.parquet apply preflight",
        )
        for year in years
    }
    plan = {
        "dataset": _REPAIR_PRICE_DATASET,
        "dataset_dir": str(dataset_dir),
        "inventory": str(inventory_path),
        "inventory_sha256": manifest["inventory"]["sha256"],
        "patch": str(patch_path),
        "manifest": str(manifest_path),
        "patch_sha256": manifest["patch"]["sha256"],
        "requested_stock_days": int(len(requests)),
        "empty_stock_days": int(len(manifest["empty_stock_days"])),
        "patch_rows": int(len(patch)),
        "years": years,
        "input_rows": input_rows,
        "recovery": recovery,
        "dry_run": bool(dry_run),
    }
    print("apply-repair-patch plan:", json.dumps(plan, ensure_ascii=False, sort_keys=True))
    if dry_run:
        return {**plan, "year_stats": {}}

    progress_path = _repair_patch_progress_path(dataset_dir, manifest["patch"]["sha256"])
    progress = {
        "dataset": _REPAIR_PRICE_DATASET,
        "dataset_dir": str(dataset_dir),
        "patch_sha256": manifest["patch"]["sha256"],
        "manifest_sha256": _sha256_file(manifest_path),
        "completed_years": [],
        "year_stats": {},
        "last_update": None,
    }
    run_stats = _apply_repair_patch_years_transaction(
        dataset_dir,
        patch,
        requests,
        years,
        manifest["patch"]["sha256"],
    )
    progress["completed_years"] = years
    progress["year_stats"] = run_stats
    progress["last_update"] = datetime.now().isoformat(timespec="seconds")
    _atomic_write_json(progress, progress_path)
    for year in years:
        print(
            f"apply-repair-patch {year} COMPLETE: "
            f"{json.dumps(run_stats[str(year)], ensure_ascii=False, sort_keys=True)}"
        )
    return {**plan, "year_stats": run_stats, "progress": str(progress_path)}


def repair_price_from_inventory(
    inventory_path: Path,
    *,
    batch_size: int = 100,
    force: bool = False,
    dry_run: bool = False,
) -> dict:
    """定向修复 cn_cs_quote_1m；按年验证、单写、再提交独立 progress。"""
    if batch_size < 1:
        raise ValueError("repair-price --batch-size 必须为正整数")
    inventory = _load_repair_price_inventory(Path(inventory_path))
    if inventory["allow_empty"].any():
        raise ValueError(
            "repair-price 兼容入口不支持 delete-only；请使用 "
            "fetch-repair-patch + apply-repair-patch"
        )
    dataset_dir = CACHE_ROOT / _REPAIR_PRICE_DATASET
    _assert_repair_price_overlay(dataset_dir)

    progress = _load_repair_price_progress()
    completed = set(progress.get("completed_stock_days", []))
    inventory["_progress_key"] = [
        _repair_stock_day_key(day, code)
        for day, code in zip(inventory["date"], inventory["secu_code"], strict=True)
    ]
    pending = inventory if force else inventory.loc[~inventory["_progress_key"].isin(completed)]
    pending = pending.copy()
    years = sorted(int(year) for year in pending["date"].dt.year.unique())
    missing_years = [year for year in years if not (dataset_dir / f"{year}.parquet").exists()]
    if missing_years:
        raise FileNotFoundError(f"repair-price 缺现有年度 raw，拒绝从局部数据新建: {missing_years}")
    year_rows = {
        str(year): _assert_repair_price_year_file_unique(
            dataset_dir / f"{year}.parquet",
            label=f"{year}.parquet 写前 preflight",
        )
        for year in years
    }

    plan = {
        "dataset": _REPAIR_PRICE_DATASET,
        "api": "get_price",
        "frequency": "1m",
        "adjust_type": "none",
        "inventory_stock_days": int(len(inventory)),
        "pending_stock_days": int(len(pending)),
        "skipped_completed": int(len(inventory) - len(pending)),
        "years": years,
        "year_rows": year_rows,
        "dry_run": bool(dry_run),
    }
    print("repair-price plan:", json.dumps(plan, ensure_ascii=False, sort_keys=True))
    if dry_run or pending.empty:
        return {**plan, "year_stats": {}}

    rq = _init_rq()
    run_stats: dict[str, dict] = {}
    for year in years:
        requests = pending.loc[pending["date"].dt.year.eq(year), ["date", "secu_code", "_progress_key"]]
        frames: list[pd.DataFrame] = []
        for day, group in requests.groupby("date", sort=True):
            codes = sorted(group["secu_code"].tolist())
            frames.append(_fetch_repair_price_day(rq, day, codes, batch_size, force))
        fresh = pd.concat(frames, ignore_index=True)
        if fresh.duplicated(list(_REPAIR_PRICE_KEYS)).any():
            raise RuntimeError(f"repair-price {year} 聚合后主键重复，年度 raw 未写入")

        year_path = dataset_dir / f"{year}.parquet"
        existing = _read_existing_repair_rows(year_path, requests)
        summary = _repair_price_change_summary(existing, fresh)

        # 事务边界: 先原子写成功，再把本年 stock-day 标 completed。
        _write_repair_price_year(year_path, fresh)
        completed.update(requests["_progress_key"].tolist())
        progress["completed_stock_days"] = sorted(completed)
        progress.setdefault("year_stats", {})[str(year)] = summary
        _save_repair_price_progress(progress)
        run_stats[str(year)] = summary
        print(f"repair-price {year} changed summary: {json.dumps(summary, ensure_ascii=False, sort_keys=True)}")

    return {**plan, "year_stats": run_stats}


def fetch_by_date(api_func, dataset: str, start_date: str, end_date: str,
                  date_col: str = "date", dedup_keys: list = None,
                  force: bool = False, **api_kwargs) -> dict:
    """按日期逐日取数（适用于 index_weights 等按日期查询的 API）。返回 batch stats."""
    stats = _new_stats()
    rq = _init_rq()
    dataset_dir = _ensure_dataset_dir(dataset)
    progress = _load_progress(dataset)
    completed = set(progress["completed_batches"])

    trading_dates = rq.get_trading_dates(start_date, end_date)
    total_days = len(trading_dates)

    print(f"\n📥 按日取数: {dataset}")
    print(f"  交易日: {total_days} 天 ({start_date} ~ {end_date})\n")

    for i, td in enumerate(trading_dates, 1):
        day_str = td.strftime("%Y-%m-%d") if hasattr(td, "strftime") else str(td)
        if day_str in completed:
            stats["skipped"] += 1
            continue

        level, remaining = _check_quota_before()
        if level == "STOP" and not force:
            print(f"\n🔴 配额 STOP (剩余 {remaining // 1024 // 1024} MB)，暂停。")
            return stats

        stats["total"] += 1
        try:
            df = api_func(date=day_str, **api_kwargs)
            if df is None or (hasattr(df, "empty") and df.empty):
                stats["empty"] += 1
                completed.add(day_str)
                progress["completed_batches"] = list(completed)
                _save_progress(dataset, progress)
                continue

            if isinstance(df, pd.Series):
                df = df.reset_index()
                df.columns = ["secu_code", "weight"]
                # ★ Series 分支没走 normalize_codes_in_df (它找 order_book_id 列),
                # 必须手动 normalize 米筐 .XSHG/.XSHE → 项目标准 .SH/.SZ
                df["secu_code"] = df["secu_code"].map(normalize_code)
                df["date"] = day_str

            if isinstance(df, pd.DataFrame):
                df = df.reset_index() if df.index.names != [None] else df
                df = normalize_codes_in_df(df)
                if date_col not in df.columns:
                    df[date_col] = day_str

                df_bytes = df.memory_usage(deep=True).sum()
                _partition_by_year(df, date_col, dataset_dir, dedup_keys)
                _record_quota("by_date", dataset, len(df), len(df), int(df_bytes))
                stats["rows_written"] += len(df)

            stats["ok"] += 1
            completed.add(day_str)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

            if i % 50 == 0 or i == total_days:
                print(f"  [{i}/{total_days}] 完成至 {day_str}")

        except Exception as e:
            print(f"  [{i}/{total_days}] {day_str} 错误: {e}")
            _record_fail(stats, e)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

    print(f"\n✅ 完成! {len(completed)}/{total_days} 天 "
          f"(stats: ok={stats['ok']}, failed={stats['failed']}, empty={stats['empty']})")
    return stats


def generic_fetch_by_symbols(api_name: str, dataset: str, start_date: str,
                              end_date: str, batch_size: int = 200,
                              symbols: list = None, asset_type: str = "CS",
                              dedup_keys: list = None, date_col: str = "date",
                              force: bool = False,
                              codes_param: str = "order_book_ids",
                              extra_kwargs: dict = None,
                              partition: str = "year") -> dict:
    """通用按标的批量 fetcher — 覆盖大量米筐 (codes, start, end) 类 API.

    适用 API: get_ex_factor / get_dividend / get_shares / get_turnover_rate /
    is_suspended / get_capital_flow / get_securities_margin / get_buy_back / ...

    参数:
        api_name: 米筐 API 名 (rqdatac.<api_name>)
        codes_param: API 中标的列表参数名 (多数 'order_book_ids', 部分 'codes')
        extra_kwargs: API 额外参数 (如 industry_source='sws')
        partition: 'year' 按年分区, 'flat' 单 data.parquet
        dedup_keys / date_col: 自动 fallback 到 schema 推断

    返回: batch stats dict (含 total/ok/failed/empty/skipped/fail_examples/rows_written).
    """
    stats = _new_stats()
    rq = _init_rq()
    api_func = getattr(rq, api_name, None)
    if api_func is None:
        print(f"❌ 米筐无 API: {api_name}")
        _record_fail(stats, RuntimeError(f"米筐无 API: {api_name}"))
        return stats
    dataset_dir = _ensure_dataset_dir(dataset)
    progress = _load_progress(dataset)
    completed = set(progress["completed_batches"])
    extra = extra_kwargs or {}

    level, remaining = _check_quota_before()
    if level == "STOP" and not force:
        print(f"🔴 配额 STOP, 剩余 {remaining // 1024 // 1024} MB")
        return stats

    if symbols is None:
        symbols = _get_all_stock_codes(rq, asset_type, end_date)

    batches = list(_chunk_list(symbols, batch_size))
    total = len(batches)
    print(f"\n📥 generic 取数 [{api_name}]: {dataset}")
    print(f"  标的 {len(symbols)}, 批次 {total} × {batch_size}, "
          f"日期 {start_date} ~ {end_date}, 配额 {level}")

    for i, batch_symbols in enumerate(batches, 1):
        batch_id = f"gen_{i}_{batch_symbols[0]}_{batch_symbols[-1]}"
        if batch_id in completed:
            stats["skipped"] += 1
            continue

        level, remaining = _check_quota_before()
        if level == "STOP" and not force:
            print(f"\n🔴 配额 STOP, 暂停于 {i - 1}/{total}")
            return stats

        stats["total"] += 1
        try:
            kw = {codes_param: batch_symbols,
                  "start_date": start_date,
                  "end_date": end_date,
                  **extra}
            df = api_func(**kw)

            if df is None or (hasattr(df, "empty") and df.empty):
                stats["empty"] += 1
                completed.add(batch_id)
                progress["completed_batches"] = list(completed)
                _save_progress(dataset, progress)
                continue

            if isinstance(df, pd.Series):
                df = df.reset_index()
                # Series 一般 index 含 order_book_id: 2 列直接重命名; MultiIndex (>=3 列, 如 get_vwap) 须走 normalize_codes_in_df
                if df.shape[1] == 2:
                    df.columns = ["secu_code", df.columns[-1] if df.columns[-1] != "secu_code" else "value"]
                    df["secu_code"] = df["secu_code"].map(normalize_code)
                else:
                    df = normalize_codes_in_df(df)
            else:
                # DataFrame
                df = df.reset_index() if df.index.names != [None] else df
                df = normalize_codes_in_df(df)

            # 对齐米筐返回 column 到历史 schema 期望的 date_col
            df = align_to_expected_schema(df, expected_date_col=date_col,
                                           expected_dedup_keys=dedup_keys)

            df_bytes = df.memory_usage(deep=True).sum()
            if date_col in df.columns:
                nat_before = len(df)
                df = df.dropna(subset=[date_col])
                if len(df) < nat_before:
                    print(f"  ⚠️ dropped {nat_before - len(df)} rows with NaT in {date_col}")

            if partition == "year" and date_col in df.columns:
                _partition_by_year(df, date_col, dataset_dir, dedup_keys)
            else:
                _write_parquet(df, dataset_dir / "data.parquet", dedup_keys)

            _record_quota(api_name, dataset, len(batch_symbols),
                          len(df), int(df_bytes))
            stats["ok"] += 1
            stats["rows_written"] += len(df)
            completed.add(batch_id)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

            if i % 5 == 0 or i == total:
                rows = len(df)
                mb = round(df_bytes / 1024 / 1024, 2)
                print(f"  [{i}/{total}] ✅ {len(batch_symbols)} 标的, "
                      f"{rows:,} 行, {mb} MB")

        except Exception as e:
            print(f"  [{i}/{total}] ❌ {e}")
            _record_fail(stats, e)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)
            if "quota" in str(e).lower() or "flow" in str(e).lower():
                print("  🔴 疑似配额超限, 暂停.")
                return stats

    print(f"\n✅ {api_name} 完成! {len(completed)}/{total} 批次 "
          f"(stats: ok={stats['ok']}, failed={stats['failed']}, empty={stats['empty']})")
    return stats


def generic_fetch_market_wide(api_name: str, dataset: str, start_date: str,
                               end_date: str, dedup_keys: list = None,
                               date_col: str = "date", force: bool = False,
                               extra_kwargs: dict = None,
                               partition: str = "year") -> dict:
    """全市场单 API 取数 (无 codes 参数)。返回 batch stats (单 batch).

    适用 API: get_stock_connect_quota / get_industry_change / st_warning /
    get_abnormal_stocks / get_symbol_change_info ...
    """
    stats = _new_stats()
    rq = _init_rq()
    api_func = getattr(rq, api_name, None)
    if api_func is None:
        print(f"❌ 米筐无 API: {api_name}")
        _record_fail(stats, RuntimeError(f"米筐无 API: {api_name}"))
        return stats
    dataset_dir = _ensure_dataset_dir(dataset)
    extra = extra_kwargs or {}

    level, remaining = _check_quota_before()
    if level == "STOP" and not force:
        print(f"🔴 配额 STOP, 剩余 {remaining // 1024 // 1024} MB")
        return stats

    print(f"\n📥 generic 全市场 [{api_name}]: {dataset}")
    print(f"  日期 {start_date} ~ {end_date}, 配额 {level}")

    stats["total"] += 1
    try:
        df = api_func(start_date=start_date, end_date=end_date, **extra)
        if df is None or (hasattr(df, "empty") and df.empty):
            print("  空结果")
            stats["empty"] += 1
            return stats

        if isinstance(df, pd.Series):
            df = df.reset_index()
        else:
            df = df.reset_index() if df.index.names != [None] else df
            df = normalize_codes_in_df(df)

        df = align_to_expected_schema(df, expected_date_col=date_col,
                                       expected_dedup_keys=dedup_keys)

        df_bytes = df.memory_usage(deep=True).sum()
        if partition == "year" and date_col in df.columns:
            _partition_by_year(df, date_col, dataset_dir, dedup_keys)
        else:
            _write_parquet(df, dataset_dir / "data.parquet", dedup_keys)

        _record_quota(api_name, dataset, 0, len(df), int(df_bytes))
        stats["ok"] += 1
        stats["rows_written"] += len(df)
        print(f"  ✅ {len(df):,} 行, {df_bytes / 1024 / 1024:.2f} MB")
    except Exception as e:
        print(f"  ❌ {e}")
        _record_fail(stats, e)
    return stats


def generic_fetch_per_symbol(api_name: str, dataset: str,
                              symbols: list = None, asset_type: str = "CS",
                              dedup_keys: list = None, date_col: str = "date",
                              force: bool = False,
                              code_param: str = "order_book_id",
                              extra_kwargs: dict = None,
                              partition: str = "year") -> dict:
    """逐标的单 API 取数 (no start/end, 单 codes 入参)。返回 batch stats (按标的计).

    适用: performance_forecast(order_book_id), current_performance(order_book_id)
    这类 API 一次只能传一个标的, 逐个调用 + concat.
    """
    stats = _new_stats()
    rq = _init_rq()
    api_func = getattr(rq, api_name, None)
    if api_func is None:
        print(f"❌ 米筐无 API: {api_name}")
        _record_fail(stats, RuntimeError(f"米筐无 API: {api_name}"))
        return stats
    dataset_dir = _ensure_dataset_dir(dataset)
    progress = _load_progress(dataset)
    completed = set(progress["completed_batches"])
    extra = extra_kwargs or {}

    if symbols is None:
        symbols = _get_all_stock_codes(rq, asset_type)

    print(f"\n📥 generic 逐标的 [{api_name}]: {dataset}, {len(symbols)} 标的")

    rows_buffer = []
    buffer_flush = 500  # 每 500 标的 flush 一次, 避免内存炸

    for i, sym in enumerate(symbols, 1):
        if sym in completed:
            stats["skipped"] += 1
            continue
        level, _ = _check_quota_before()
        if level == "STOP" and not force:
            print(f"\n🔴 配额 STOP, 暂停于 {i - 1}/{len(symbols)}")
            break
        stats["total"] += 1
        try:
            kw = {code_param: sym, **extra}
            df = api_func(**kw)
            if df is None or (hasattr(df, "empty") and df.empty):
                stats["empty"] += 1
                completed.add(sym)
                continue
            if isinstance(df, pd.DataFrame):
                df = df.reset_index() if df.index.names != [None] else df
                df = normalize_codes_in_df(df)
                if "secu_code" not in df.columns:
                    df["secu_code"] = normalize_code(sym)
                df = align_to_expected_schema(df, expected_date_col=date_col,
                                               expected_dedup_keys=dedup_keys)
                rows_buffer.append(df)
            stats["ok"] += 1
            completed.add(sym)
        except Exception as e:
            _record_fail(stats, e)
            if "quota" in str(e).lower() or "flow" in str(e).lower():
                print(f"  🔴 配额超限于 {sym}")
                break

        # 周期性 flush
        if len(rows_buffer) >= buffer_flush or i == len(symbols):
            if rows_buffer:
                merged = pd.concat(rows_buffer, ignore_index=True)
                df_bytes = merged.memory_usage(deep=True).sum()
                if partition == "year" and date_col in merged.columns:
                    _partition_by_year(merged, date_col, dataset_dir, dedup_keys)
                else:
                    _write_parquet(merged, dataset_dir / "data.parquet", dedup_keys)
                _record_quota(api_name, dataset, len(rows_buffer),
                              len(merged), int(df_bytes))
                stats["rows_written"] += len(merged)
                rows_buffer = []
                progress["completed_batches"] = list(completed)
                _save_progress(dataset, progress)
                print(f"  [{i}/{len(symbols)}] flush {len(merged):,} 行")

    print(f"\n✅ {api_name} 完成! {len(completed)}/{len(symbols)} 标的 "
          f"(stats: ok={stats['ok']}, failed={stats['failed']}, empty={stats['empty']})")
    return stats


def fetch_snapshot(api_func, dataset: str, dedup_keys: list = None, **api_kwargs):
    """快照型取数（合约信息等一次性数据）。"""
    _init_rq()
    dataset_dir = _ensure_dataset_dir(dataset)

    print(f"\n📥 快照型取数: {dataset}")

    try:
        df = api_func(**api_kwargs)
        if df is None or (hasattr(df, "empty") and df.empty):
            print("  空结果")
            return

        if isinstance(df, pd.DataFrame):
            df = df.reset_index() if df.index.names != [None] else df
            df = normalize_codes_in_df(df)
            path = dataset_dir / "snapshot.parquet"
            _write_parquet(df, path, dedup_keys)
            print(f"  ✅ {len(df)} 行 → {path}")
        else:
            print(f"  返回类型: {type(df).__name__}, 无法直接存储")

    except Exception as e:
        print(f"  ❌ 错误: {e}")


def fetch_factor_data(dataset: str, factors: list, start_date: str, end_date: str,
                      batch_size: int = 100, symbols: list = None,
                      asset_type: str = "CS", force: bool = False) -> dict:
    """因子数据取数，按标的分批。返回 batch stats."""
    stats = _new_stats()
    rq = _init_rq()
    dataset_dir = _ensure_dataset_dir(dataset)
    progress = _load_progress(dataset)
    completed = set(progress["completed_batches"])

    if symbols is None:
        symbols = _get_all_stock_codes(rq, asset_type, end_date)

    batches = list(_chunk_list(symbols, batch_size))
    total_batches = len(batches)
    dedup_keys = ["secu_code", "date"]

    print(f"\n📥 因子取数: {dataset}")
    print(f"  因子: {factors}")
    print(f"  标的: {len(symbols)}, 批次: {total_batches}\n")

    for i, batch_symbols in enumerate(batches, 1):
        batch_id = f"fac_{i}_{batch_symbols[0]}"
        if batch_id in completed:
            stats["skipped"] += 1
            continue

        level, remaining = _check_quota_before()
        if level == "STOP" and not force:
            print(f"\n🔴 配额 STOP，暂停。已完成 {i - 1}/{total_batches}")
            return stats

        stats["total"] += 1
        try:
            df = rq.get_factor(batch_symbols, factors,
                               start_date=start_date, end_date=end_date,
                               expect_df=True)
            if df is None or df.empty:
                stats["empty"] += 1
                completed.add(batch_id)
                progress["completed_batches"] = list(completed)
                _save_progress(dataset, progress)
                continue

            df = df.reset_index()
            df = normalize_codes_in_df(df)
            if "date" not in df.columns:
                for col in df.columns:
                    if "date" in col.lower():
                        df = df.rename(columns={col: "date"})
                        break

            df_bytes = df.memory_usage(deep=True).sum()
            _partition_by_year(df, "date", dataset_dir, dedup_keys)
            _record_quota("get_factor", dataset, len(batch_symbols),
                          len(df), int(df_bytes))

            stats["ok"] += 1
            stats["rows_written"] += len(df)
            completed.add(batch_id)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

            if i % 10 == 0 or i == total_batches:
                print(f"  [{i}/{total_batches}] ✅ {len(df):,} 行")

        except Exception as e:
            print(f"  [{i}/{total_batches}] 报错 {e}")
            _record_fail(stats, e)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

    print(f"\n✅ 因子取数完成! (stats: ok={stats['ok']}, failed={stats['failed']}, empty={stats['empty']})")
    return stats


def fetch_financial_data(dataset: str, fields: list, start_quarter: str,
                         end_quarter: str, batch_size: int = 100,
                         symbols: list = None, asset_type: str = "CS",
                         force: bool = False) -> dict:
    """PIT 财务数据取数，按标的分批。返回 batch stats."""
    stats = _new_stats()
    rq = _init_rq()
    dataset_dir = _ensure_dataset_dir(dataset)
    progress = _load_progress(dataset)
    completed = set(progress["completed_batches"])

    if symbols is None:
        symbols = _get_all_stock_codes(rq, asset_type)

    batches = list(_chunk_list(symbols, batch_size))
    total_batches = len(batches)

    print(f"\n📥 财务数据取数: {dataset}")
    print(f"  字段: {fields[:5]}{'...' if len(fields) > 5 else ''}")
    print(f"  期间: {start_quarter} ~ {end_quarter}")
    print(f"  标的: {len(symbols)}, 批次: {total_batches}\n")

    for i, batch_symbols in enumerate(batches, 1):
        batch_id = f"fin_{i}_{batch_symbols[0]}"
        if batch_id in completed:
            stats["skipped"] += 1
            continue

        level, remaining = _check_quota_before()
        if level == "STOP" and not force:
            print("\n🔴 配额 STOP，暂停。")
            return stats

        stats["total"] += 1
        try:
            df = rq.get_pit_financials_ex(
                batch_symbols, fields,
                start_quarter=start_quarter, end_quarter=end_quarter)

            if df is None or df.empty:
                stats["empty"] += 1
                completed.add(batch_id)
                progress["completed_batches"] = list(completed)
                _save_progress(dataset, progress)
                continue

            df = df.reset_index()
            df = normalize_codes_in_df(df)

            date_col = None
            for col in ("end_date", "report_quarter", "date"):
                if col in df.columns:
                    date_col = col
                    break

            df_bytes = df.memory_usage(deep=True).sum()
            if date_col:
                _partition_by_year(df, date_col, dataset_dir,
                                   ["secu_code", date_col])
            else:
                _write_parquet(df, dataset_dir / "data.parquet",
                               ["secu_code"] if "secu_code" in df.columns else None)

            _record_quota("get_pit_financials_ex", dataset,
                          len(batch_symbols), len(df), int(df_bytes))

            stats["ok"] += 1
            stats["rows_written"] += len(df)
            completed.add(batch_id)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

            if i % 10 == 0 or i == total_batches:
                print(f"  [{i}/{total_batches}] ✅ {len(df):,} 行")

        except Exception as e:
            print(f"  [{i}/{total_batches}] ❌ {e}")
            _record_fail(stats, e)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

    print(f"\n✅ 财务数据取数完成! (stats: ok={stats['ok']}, failed={stats['failed']}, empty={stats['empty']})")
    return stats


# ─── 验证与状态 ────────────────────────────────────────────────────

def validate_dataset(dataset: str):
    """验证数据集完整性。"""
    dataset_dir = CACHE_ROOT / dataset
    if not dataset_dir.exists():
        print(f"❌ 数据集不存在: {dataset}")
        return

    parquet_files = sorted(dataset_dir.glob("*.parquet"))
    if not parquet_files:
        print(f"❌ 无 parquet 文件: {dataset}")
        return

    print(f"\n🔍 验证数据集: {dataset}\n")

    total_rows = 0
    total_size = 0
    issues = []

    for pf in parquet_files:
        try:
            table = pq.read_table(str(pf))
            rows = table.num_rows
            size = pf.stat().st_size
            total_rows += rows
            total_size += size

            df = table.to_pandas()
            null_pct = df.isnull().mean()
            high_null = null_pct[null_pct > 0.5]

            status = "✅"
            notes = []
            if rows == 0:
                status = "⚠️"
                issues.append(f"{pf.name}: 空文件")
                notes.append("空")
            if len(high_null) > 0:
                notes.append(f"高空值列: {list(high_null.index)}")

            note_str = f" ({'; '.join(notes)})" if notes else ""
            print(f"  {status} {pf.name:<25} {rows:>10,} 行  "
                  f"{size / 1024 / 1024:>8.1f} MB{note_str}")

        except Exception as e:
            issues.append(f"{pf.name}: {e}")
            print(f"  ❌ {pf.name:<25} 读取失败: {e}")

    print(f"\n  总计: {total_rows:,} 行, {total_size / 1024 / 1024:.1f} MB, "
          f"{len(parquet_files)} 文件")

    if issues:
        print(f"\n  ⚠️ 发现 {len(issues)} 个问题:")
        for issue in issues:
            print(f"    - {issue}")
    else:
        print("\n  ✅ 数据集完整，无异常")


def show_status(dataset: str):
    """显示取数进度。"""
    dataset_dir = CACHE_ROOT / dataset
    progress = _load_progress(dataset)

    print(f"\n📊 数据集状态: {dataset}\n")

    if dataset_dir.exists():
        parquet_files = sorted(dataset_dir.glob("*.parquet"))
        total_rows = 0
        total_size = 0
        for pf in parquet_files:
            try:
                table = pq.read_table(str(pf))
                total_rows += table.num_rows
                total_size += pf.stat().st_size
            except Exception:
                pass
        print(f"  文件数: {len(parquet_files)}")
        print(f"  总行数: {total_rows:,}")
        print(f"  总大小: {total_size / 1024 / 1024:.1f} MB")
    else:
        print("  目录不存在")

    print(f"  已完成批次: {len(progress.get('completed_batches', []))}")
    print(f"  最后更新: {progress.get('last_update', '无')}")
    print(f"  状态: {progress.get('status', 'in_progress')}")


# ─── CLI ──────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="米筐取数引擎")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser(
        "check-connection",
        help="安全检查 RQData 连接（只输出版本/CONNECTED，不调用 info、不回显 license）",
    )

    p_fetch = sub.add_parser("fetch", help="取数")
    p_fetch.add_argument("--api", required=True,
                         help="API 名称: get_price, get_factor, get_pit_financials_ex, etc.")
    p_fetch.add_argument("--dataset", required=True, help="数据集名称")
    p_fetch.add_argument("--start-date", required=True)
    p_fetch.add_argument("--end-date", required=True)
    p_fetch.add_argument("--batch-size", type=int, default=100)
    p_fetch.add_argument("--frequency", default="1d")
    p_fetch.add_argument("--asset-type", default="CS")
    p_fetch.add_argument("--adjust-type", default="none")
    p_fetch.add_argument("--symbols", nargs="*", help="指定标的列表")
    p_fetch.add_argument("--fields", nargs="*", help="指定字段列表")
    p_fetch.add_argument("--force", action="store_true")

    p_fd = sub.add_parser(
        "fetch-daily",
        help="按交易日切任务的多账号并行取数 (行情类; 单日粒度 part + 流式 unique merge)")
    p_fd.add_argument("--api", default="get_price")
    p_fd.add_argument("--dataset", required=True)
    p_fd.add_argument("--start-date", required=True)
    p_fd.add_argument("--end-date", required=True)
    p_fd.add_argument("--frequency", default="1m")
    p_fd.add_argument("--batch-size", type=int, default=500,
                      help="单日内按标的分批的批大小 (单日数据小, 可比 fetch 大)")
    p_fd.add_argument("--workers", type=int, default=0,
                      help="并行进程数; 0=账号数 (每账号 1 进程)")
    p_fd.add_argument("--asset-type", default="CS")
    p_fd.add_argument("--adjust-type", default="none")
    p_fd.add_argument("--fields", nargs="*")
    p_fd.add_argument("--force", action="store_true")
    p_fd.add_argument("--no-merge", action="store_true",
                      help="只拉 parts 不合并进按年文件")
    p_fd.add_argument("--merge-only", action="store_true",
                      help="只合并 .daily_parts/ 已有 parts, 不拉取")

    p_fetch_patch = sub.add_parser(
        "fetch-repair-patch",
        help="本地 RQData 点状取数，只生成可离线复用的 repair parquet+manifest",
        description=(
            "读取 date,secu_code[,allow_empty] inventory，只请求固定 get_price 1m 未复权、"
            "skip_suspended=false "
            "核心价量字段；不读取、不修改 raw。输出小 parquet 与含 API/schema/scope/sha256/"
            "empty/synthetic_fields 的 manifest。"
        ),
    )
    p_fetch_patch.add_argument("--inventory", type=Path, required=True)
    p_fetch_patch.add_argument("--patch", type=Path, required=True)
    p_fetch_patch.add_argument(
        "--manifest",
        type=Path,
        help="默认 <patch stem>.manifest.json",
    )
    p_fetch_patch.add_argument("--batch-size", type=int, default=100)
    p_fetch_patch.add_argument(
        "--force",
        action="store_true",
        help="替换既有 patch bundle，并允许越过本地 quota STOP 观测阈值",
    )

    p_apply_patch = sub.add_parser(
        "apply-repair-patch",
        help="完全离线校验并事务应用 repair patch；云端不需要 rqdatac",
        description=(
            "完全离线（云端不需要 rqdatac）：先校验 manifest+sha256+schema+精确股日 "
            "scope，再逐年度 row-group 流式 "
            "delete-then-insert；全年度严格唯一、row-count 恒等式和写后 scope 精确覆盖"
            "通过后才保留原子替换，否则回滚。"
        ),
    )
    p_apply_patch.add_argument("--patch", type=Path, required=True)
    p_apply_patch.add_argument(
        "--inventory",
        type=Path,
        required=True,
        help="fetch 时使用的原 inventory CSV/parquet；作为 manifest scope 外部 SHA 锚",
    )
    p_apply_patch.add_argument("--manifest", type=Path)
    p_apply_patch.add_argument(
        "--dataset-dir",
        type=Path,
        help="目标 cn_cs_quote_1m 目录；默认项目 .data/raw/ricequant/cn_cs_quote_1m",
    )
    p_apply_patch.add_argument(
        "--dry-run",
        action="store_true",
        help="完全离线校验 bundle/overlay/年度唯一性并打印计划；不写 raw/progress",
    )

    p_overlay = sub.add_parser(
        "prepare-repair-overlay",
        help="为 cn_cs_quote_1m 定向修复准备个人 raw COW overlay",
        description=(
            "创建 raw/ricequant/cn_cs_quote_1m 三层真实目录；其余 raw/ricequant 节点"
            "以及目标 dataset 的 README/年度 parquet 逐节点建立相对 symlink。"
            "完整 preflight 后才写个人根，共享 raw 永不写入。"
        ),
    )
    p_overlay.add_argument(
        "--shared-raw-root",
        type=Path,
        required=True,
        help="只读共享 raw 根，例如 /lakebase/public/raw",
    )
    p_overlay.add_argument(
        "--personal-raw-root",
        type=Path,
        required=True,
        help="个人 raw 根，例如 /lakebase/<user>/workspace/aqh-data/raw",
    )
    p_overlay.add_argument(
        "--dry-run",
        action="store_true",
        help="输出完整 JSON 计划并校验冲突；零写入",
    )

    p_repair = sub.add_parser(
        "repair-price",
        help="兼容的一步式本地修复；跨机器请用 fetch/apply-repair-patch 两阶段",
        description=(
            "兼容旧调用的一步式 cn_cs_quote_1m 修复。API 口径固定为 "
            "get_price(frequency='1m', adjust_type='none', skip_suspended=False)；"
            "逐日期只拉 inventory 标的，"
            "底层年度写入已改为 row-group 流式 delete-then-insert。需要把同一小补丁应用到"
            "本地和云端时，必须改用 fetch-repair-patch + apply-repair-patch。"
        ),
    )
    p_repair.add_argument(
        "--inventory",
        type=Path,
        required=True,
        help=".parquet/.pq/.csv；date,secu_code 两列（allow_empty 仅两阶段命令支持）",
    )
    p_repair.add_argument("--batch-size", type=int, default=100, help="单日标的批大小，默认 100")
    p_repair.add_argument(
        "--force",
        action="store_true",
        help="重拉独立 progress 已完成的股日，并允许越过本地 quota STOP 观测阈值",
    )
    p_repair.add_argument(
        "--dry-run",
        action="store_true",
        help="仅校验 inventory/个人 overlay 并打印计划；不初始化 API、不写 raw/progress",
    )

    p_update = sub.add_parser("update", help="增量更新")
    p_update.add_argument("--dataset", required=True)
    p_update.add_argument("--force", action="store_true")

    p_val = sub.add_parser("validate", help="验证数据集")
    p_val.add_argument("--dataset", required=True)

    p_stat = sub.add_parser("status", help="查看状态")
    p_stat.add_argument("--dataset", required=True)

    args = parser.parse_args()

    if args.cmd == "check-connection":
        safe_connection_check()

    elif args.cmd == "fetch":
        if args.api in ("get_price", "get_dominant_price"):
            fetch_price_data(
                api_name=args.api, dataset=args.dataset,
                start_date=args.start_date, end_date=args.end_date,
                frequency=args.frequency, batch_size=args.batch_size,
                asset_type=args.asset_type, symbols=args.symbols,
                adjust_type=args.adjust_type, force=args.force,
                fields=args.fields)
        elif args.api == "get_factor":
            if not args.fields:
                print("❌ get_factor 需要 --fields 指定因子列表")
                sys.exit(1)
            fetch_factor_data(
                dataset=args.dataset, factors=args.fields,
                start_date=args.start_date, end_date=args.end_date,
                batch_size=args.batch_size, symbols=args.symbols,
                asset_type=args.asset_type, force=args.force)
        elif args.api == "get_pit_financials_ex":
            if not args.fields:
                print("❌ get_pit_financials_ex 需要 --fields 指定财务字段")
                sys.exit(1)
            fetch_financial_data(
                dataset=args.dataset, fields=args.fields,
                start_quarter=args.start_date, end_quarter=args.end_date,
                batch_size=args.batch_size, symbols=args.symbols,
                asset_type=args.asset_type, force=args.force)
        else:
            print(f"❌ 未支持的 API: {args.api}")
            print("已支持: get_price, get_factor, get_pit_financials_ex")
            print("其他 API 请通过 Python 脚本直接调用 fetch_by_date/fetch_snapshot")
            sys.exit(1)

    elif args.cmd == "fetch-daily":
        if args.merge_only:
            date_col = "datetime" if args.frequency in (
                "1m", "5m", "15m", "30m", "60m", "tick") else "date"
            m = _merge_daily_parts(args.dataset, date_col)
            print(f"📦 merge-only: {m['merged_parts']} 日 part 合并 "
                  f"(+{m['rows_added']:,} 行, 替换旧行 {m['rows_replaced']:,})")
        else:
            fetch_price_daily_pool(
                api_name=args.api, dataset=args.dataset,
                start_date=args.start_date, end_date=args.end_date,
                frequency=args.frequency, batch_size=args.batch_size,
                workers=args.workers, asset_type=args.asset_type,
                adjust_type=args.adjust_type, fields=args.fields,
                force=args.force, merge=not args.no_merge)

    elif args.cmd == "prepare-repair-overlay":
        prepare_repair_price_overlay(
            args.shared_raw_root,
            args.personal_raw_root,
            dry_run=args.dry_run,
        )

    elif args.cmd == "fetch-repair-patch":
        fetch_repair_patch(
            args.inventory,
            args.patch,
            manifest_path=args.manifest,
            batch_size=args.batch_size,
            force=args.force,
        )

    elif args.cmd == "apply-repair-patch":
        apply_repair_patch(
            args.patch,
            args.inventory,
            manifest_path=args.manifest,
            dataset_dir=args.dataset_dir,
            dry_run=args.dry_run,
        )

    elif args.cmd == "repair-price":
        repair_price_from_inventory(
            args.inventory,
            batch_size=args.batch_size,
            force=args.force,
            dry_run=args.dry_run,
        )

    elif args.cmd == "update":
        dataset_dir = CACHE_ROOT / args.dataset
        if not dataset_dir.exists():
            print(f"❌ 数据集不存在: {args.dataset}")
            sys.exit(1)

        parquet_files = sorted(dataset_dir.glob("*.parquet"))
        if not parquet_files:
            print("❌ 无已有数据文件")
            sys.exit(1)

        last_file = parquet_files[-1]
        try:
            df = pd.read_parquet(last_file)
            date_cols = [c for c in df.columns if "date" in c.lower() or "trading" in c.lower()]
            if date_cols:
                last_date = pd.to_datetime(df[date_cols[0]]).max()
                start = (last_date + timedelta(days=1)).strftime("%Y-%m-%d")
                end = date.today().strftime("%Y-%m-%d")
                print(f"增量更新: {start} ~ {end}")
                print("请使用 fetch 命令指定完整参数执行增量取数")
            else:
                print("无法确定最后日期，请手动指定增量范围")
        except Exception as e:
            print(f"❌ 读取失败: {e}")

    elif args.cmd == "validate":
        validate_dataset(args.dataset)

    elif args.cmd == "status":
        show_status(args.dataset)

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
