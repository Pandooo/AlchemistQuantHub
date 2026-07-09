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
import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

PROJECT_ROOT = Path(__file__).resolve().parents[5]
CACHE_ROOT = PROJECT_ROOT / ".data" / "raw" / "ricequant"
# 取数进度属运行态日志, 统一落 logs/ 不污染数据源 (2026-07-08 从 raw/.progress 迁出)
PROGRESS_DIR = PROJECT_ROOT / "logs" / "ricequant" / ".progress"

_rq = None
_current_acct_idx = 0


def _init_rq(account_idx: int = None):
    """初始化米筐连接。支持指定账号索引，或自动选择可用账号。

    account_idx=None 时先读 env ``AQH__RICEQUANT__PINNED_ACCOUNT``
    (rq_parallel 多进程 worker 绑定穿透), 再回退全局活跃账号。
    """
    global _rq, _current_acct_idx
    import os

    import rqdatac
    from rq_quota import load_license_keys, get_active_account_idx, set_active_account_idx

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


def _switch_account() -> bool:
    """当前账号配额耗尽时切换到下一个可用账号。返回是否成功。

    pinned worker (env 绑定) 走 rq_parallel.rebind_account 确定性打散;
    非绑定模式保持 try_switch_account (切到首个可用)。
    """
    import os

    from rq_quota import try_switch_account, get_active_account_idx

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
    import os
    import tempfile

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
    import os
    import tempfile

    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.stem}_", suffix=".parquet.tmp", dir=path.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        pq.write_table(table, str(tmp), compression="snappy")
        os.replace(tmp, path)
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
    import os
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

    import tempfile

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
                # Series 一般 index 含 order_book_id, 把 col[-1] 重命名为 value
                if df.shape[1] == 2:
                    df.columns = ["secu_code", df.columns[-1] if df.columns[-1] != "secu_code" else "value"]
                    df["secu_code"] = df["secu_code"].map(normalize_code)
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
    BUFFER_FLUSH = 500  # 每 500 标的 flush 一次, 避免内存炸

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
        if len(rows_buffer) >= BUFFER_FLUSH or i == len(symbols):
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
    rq = _init_rq()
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
            print(f"\n🔴 配额 STOP，暂停。")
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
        print(f"\n  ✅ 数据集完整，无异常")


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
        print(f"  目录不存在")

    print(f"  已完成批次: {len(progress.get('completed_batches', []))}")
    print(f"  最后更新: {progress.get('last_update', '无')}")
    print(f"  状态: {progress.get('status', 'in_progress')}")


# ─── CLI ──────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="米筐取数引擎")
    sub = parser.add_subparsers(dest="cmd")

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

    p_update = sub.add_parser("update", help="增量更新")
    p_update.add_argument("--dataset", required=True)
    p_update.add_argument("--force", action="store_true")

    p_val = sub.add_parser("validate", help="验证数据集")
    p_val.add_argument("--dataset", required=True)

    p_stat = sub.add_parser("status", help="查看状态")
    p_stat.add_argument("--dataset", required=True)

    args = parser.parse_args()

    if args.cmd == "fetch":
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
