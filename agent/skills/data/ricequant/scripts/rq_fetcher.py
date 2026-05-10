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

CACHE_ROOT = Path(__file__).resolve().parents[3] / ".cache" / "ricequant"
PROGRESS_DIR = CACHE_ROOT / ".progress"

_rq = None
_current_acct_idx = 0


def _init_rq(account_idx: int = None):
    """初始化米筐连接。支持指定账号索引，或自动选择可用账号。"""
    global _rq, _current_acct_idx
    import rqdatac
    from rq_quota import load_license_keys, get_active_account_idx, set_active_account_idx

    keys = load_license_keys()
    if not keys:
        if _rq is None:
            rqdatac.init()
            _rq = rqdatac
        return _rq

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
    """当前账号配额耗尽时切换到下一个可用账号。返回是否成功。"""
    from rq_quota import try_switch_account, get_active_account_idx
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


def normalize_codes_in_df(df: pd.DataFrame, code_col: str = "order_book_id") -> pd.DataFrame:
    """将 DataFrame 中的米筐代码列转为项目标准代码。"""
    if code_col in df.columns:
        df[code_col] = df[code_col].map(normalize_code)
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
    """写入 parquet，自动去重和合并已有数据。"""
    if df.empty:
        return

    if path.exists():
        existing = pd.read_parquet(path)
        df = pd.concat([existing, df], ignore_index=True)

    if dedup_keys and all(k in df.columns for k in dedup_keys):
        df = df.drop_duplicates(subset=dedup_keys, keep="last")

    df = df.sort_values(by=dedup_keys or df.columns[:2].tolist())

    table = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(table, str(path), compression="snappy")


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


def fetch_price_data(api_name: str, dataset: str, start_date: str, end_date: str,
                     frequency: str = "1d", batch_size: int = 100,
                     asset_type: str = "CS", symbols: list = None,
                     adjust_type: str = "none", force: bool = False,
                     fields: list = None):
    """通用行情取数，按标的分批。"""
    rq = _init_rq()
    dataset_dir = _ensure_dataset_dir(dataset)
    progress = _load_progress(dataset)
    completed = set(progress["completed_batches"])

    level, remaining = _check_quota_before()
    if level == "STOP" and not force:
        print(f"🔴 配额已达 STOP 阈值，剩余 {remaining // 1024 // 1024} MB。")
        print("使用 --force 强制继续。")
        return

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

    date_col = "trading_date" if frequency in ("1d", "1w") else "datetime"
    dedup_keys = ["secu_code", date_col] if date_col else None

    for i, batch_symbols in enumerate(batches, 1):
        batch_id = f"batch_{i}_{batch_symbols[0]}_{batch_symbols[-1]}"
        if batch_id in completed:
            print(f"  [{i}/{total_batches}] 已完成，跳过")
            continue

        level, remaining = _check_quota_before()
        if level == "STOP" and not force:
            print(f"\n🔴 配额达到 STOP 阈值 (剩余 {remaining // 1024 // 1024} MB)，自动暂停。")
            print(f"  已完成 {i - 1}/{total_batches} 批次，下次运行自动续传。")
            return

        if level == "WARN":
            print(f"  ⚠️ 配额警告 (剩余 {remaining // 1024 // 1024} MB)")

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

            rows = len(df)
            mb = round(df_bytes / 1024 / 1024, 1)
            print(f"  [{i}/{total_batches}] ✅ {len(batch_symbols)} 标的, "
                  f"{rows:,} 行, {mb} MB → {dataset_dir}")

        except Exception as e:
            print(f"  [{i}/{total_batches}] ❌ 错误: {e}")
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)
            if "quota" in str(e).lower() or "flow" in str(e).lower():
                print("  🔴 疑似配额超限，自动暂停。")
                return

    print(f"\n✅ 取数完成! 共 {len(completed)}/{total_batches} 批次")
    progress["status"] = "completed"
    _save_progress(dataset, progress)


def fetch_by_date(api_func, dataset: str, start_date: str, end_date: str,
                  date_col: str = "date", dedup_keys: list = None,
                  force: bool = False, **api_kwargs):
    """按日期逐日取数（适用于 index_weights 等按日期查询的 API）。"""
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
            continue

        level, remaining = _check_quota_before()
        if level == "STOP" and not force:
            print(f"\n🔴 配额 STOP (剩余 {remaining // 1024 // 1024} MB)，暂停。")
            return

        try:
            df = api_func(date=day_str, **api_kwargs)
            if df is None or (hasattr(df, "empty") and df.empty):
                completed.add(day_str)
                progress["completed_batches"] = list(completed)
                _save_progress(dataset, progress)
                continue

            if isinstance(df, pd.Series):
                df = df.reset_index()
                df.columns = ["secu_code", "weight"]
                df["date"] = day_str

            if isinstance(df, pd.DataFrame):
                df = df.reset_index() if df.index.names != [None] else df
                df = normalize_codes_in_df(df)
                if date_col not in df.columns:
                    df[date_col] = day_str

                df_bytes = df.memory_usage(deep=True).sum()
                _partition_by_year(df, date_col, dataset_dir, dedup_keys)
                _record_quota("by_date", dataset, len(df), len(df), int(df_bytes))

            completed.add(day_str)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

            if i % 50 == 0 or i == total_days:
                print(f"  [{i}/{total_days}] 完成至 {day_str}")

        except Exception as e:
            print(f"  [{i}/{total_days}] {day_str} 错误: {e}")
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

    print(f"\n✅ 完成! {len(completed)}/{total_days} 天")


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
                      asset_type: str = "CS", force: bool = False):
    """因子数据取数，按标的分批。"""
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
            continue

        level, remaining = _check_quota_before()
        if level == "STOP" and not force:
            print(f"\n🔴 配额 STOP，暂停。已完成 {i - 1}/{total_batches}")
            return

        try:
            df = rq.get_factor(batch_symbols, factors,
                               start_date=start_date, end_date=end_date,
                               expect_df=True)
            if df is None or df.empty:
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

            completed.add(batch_id)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

            if i % 10 == 0 or i == total_batches:
                print(f"  [{i}/{total_batches}] ✅ {len(df):,} 行")

        except Exception as e:
            print(f"  [{i}/{total_batches}] 报错 {e}")
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

    print(f"\n✅ 因子取数完成!")


def fetch_financial_data(dataset: str, fields: list, start_quarter: str,
                         end_quarter: str, batch_size: int = 100,
                         symbols: list = None, asset_type: str = "CS",
                         force: bool = False):
    """PIT 财务数据取数，按标的分批。"""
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
            continue

        level, remaining = _check_quota_before()
        if level == "STOP" and not force:
            print(f"\n🔴 配额 STOP，暂停。")
            return

        try:
            df = rq.get_pit_financials_ex(
                batch_symbols, fields,
                start_quarter=start_quarter, end_quarter=end_quarter)

            if df is None or df.empty:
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

            completed.add(batch_id)
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

            if i % 10 == 0 or i == total_batches:
                print(f"  [{i}/{total_batches}] ✅ {len(df):,} 行")

        except Exception as e:
            print(f"  [{i}/{total_batches}] ❌ {e}")
            progress["completed_batches"] = list(completed)
            _save_progress(dataset, progress)

    print(f"\n✅ 财务数据取数完成!")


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
