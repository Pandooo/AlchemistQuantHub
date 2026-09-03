"""FMP 美股日度历史市值 raw 管线。

从 historical-market-capitalization 端点逐标的拉取日度市值时间序列,
按年分区写入 .data/raw/fmp/us_acs_mkt_cap/。

Universe 来源: us_acs_info/snapshot.parquet (与 us_acs_eod 同一 universe)。
端点返回 [symbol, date, marketCap]。**单次响应硬上限 5000 行且静默丢弃最早部分**
—— 不报错、不给游标。旧的"单请求覆盖全区间"写法因此把 1,917 只标的的早期市值削掉了
(其中 1,664 只起点被统一顶到 2006-08-22, 全库无一标的超过 5000 行)。现按 --window-days
分段拉取, 窗内若仍撞上限则直接报错, 不落残缺数据。
支持断点续跑: _state.json 记录已完成标的, 重跑自动跳过。
定向增量: --symbols-file 只处理给定子集 (自动忽略 _state.json 的 done 标记), 配合
--from/--to 只补某段缺失历史, 避免全库重拉。

并发安全: worker 只负责 HTTP 拉取返回 rows, parquet 写盘由主线程统一执行,
避免多线程同时读-改-写同一 year.parquet 导致文件损坏。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import threading
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
from data.pipeline.clients.fmp_client import mask_key, request  # noqa: E402

RAW_DIR = Path(".data/raw/fmp/us_acs_mkt_cap")
INFO_PATH = Path(".data/raw/fmp/us_acs_info/snapshot.parquet")
DEFAULT_FROM = "2005-01-01"
DEFAULT_TO = "2026-07-09"
ROW_CAP = 5000            # provider 单次响应硬上限
# 252 交易日/年 x 8 年 ≈ 2,016 行, 距上限留 60% 余量
DEFAULT_WINDOW_DAYS = 2920


def load_symbols() -> list[str]:
    df = pd.read_parquet(INFO_PATH)
    return sorted(df["symbol"].dropna().str.upper().unique().tolist())


def load_state(state_path: Path) -> set[str]:
    if state_path.exists():
        return set(json.loads(state_path.read_text()).get("done", []))
    return set()


def save_state(state_path: Path, done: set[str]) -> None:
    tmp = state_path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"done": sorted(done)}, ensure_ascii=False))
    tmp.replace(state_path)


def append_year_partitions(rows: list[dict], raw_dir: Path) -> None:
    """主线程调用, 非线程安全。"""
    if not rows:
        return
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])
    for year, chunk in df.groupby(df["date"].dt.year):
        path = raw_dir / f"{year}.parquet"
        if path.exists():
            old = pd.read_parquet(path)
            old["date"] = pd.to_datetime(old["date"], errors="coerce")
            chunk = pd.concat([old, chunk], ignore_index=True)
        chunk = chunk.drop_duplicates(subset=["symbol", "date"], keep="last")
        chunk = chunk.sort_values(["date", "symbol"]).reset_index(drop=True)
        chunk.to_parquet(path, index=False, compression="snappy")


def iter_day_windows(start: str, end: str, *, window_days: int) -> list[tuple[str, str]]:
    """把闭区间切成连续、互不重叠的自然日窗口 (与 fmp fetcher 同语义)。"""
    if window_days <= 0:
        raise ValueError("window_days 必须为正整数")
    start_ts = pd.Timestamp(start).normalize()
    end_ts = pd.Timestamp(end).normalize()
    if start_ts > end_ts:
        raise ValueError(f"开始日期晚于结束日期: {start} > {end}")
    windows: list[tuple[str, str]] = []
    cursor = start_ts
    while cursor <= end_ts:
        window_end = min(cursor + pd.Timedelta(days=window_days - 1), end_ts)
        windows.append((cursor.date().isoformat(), window_end.date().isoformat()))
        cursor = window_end + pd.Timedelta(days=1)
    return windows


def fetch_symbol(
    symbol: str,
    date_from: str,
    date_to: str,
    *,
    window_days: int = 0,
    row_cap: int = ROW_CAP,
) -> list[dict]:
    """Worker 线程调用, 只返回 rows, 不写盘。window_days > 0 时按日期窗分段。"""
    windows = (
        iter_day_windows(date_from, date_to, window_days=window_days)
        if window_days > 0
        else [(date_from, date_to)]
    )
    out: list[dict] = []
    for window_from, window_to in windows:
        resp = request("historical-market-capitalization",
                       {"symbol": symbol, "from": window_from, "to": window_to})
        rows = resp if isinstance(resp, list) else []
        if len(rows) >= row_cap:
            # 窗内撞上限 = 窗口太宽, 早段已被 provider 静默丢弃。宁可失败也不落残缺数据。
            raise RuntimeError(
                f"{symbol} 窗口 {window_from}..{window_to} 返回 {len(rows)} 行 "
                f">= row_cap {row_cap}, 早段已被静默截断; 请调小 --window-days"
            )
        out.extend(rows)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="FMP US daily market cap raw pipeline")
    parser.add_argument("--from", dest="date_from", default=DEFAULT_FROM)
    parser.add_argument("--to", dest="date_to", default=DEFAULT_TO)
    parser.add_argument("--sleep", type=float, default=0.15, help="请求间隔秒数")
    parser.add_argument("--workers", type=int, default=1, help="并发工作线程数")
    parser.add_argument("--log-every", type=int, default=50)
    parser.add_argument("--limit", type=int, default=None, help="仅处理前 N 个标的 (调试用)")
    parser.add_argument("--window-days", type=int, default=DEFAULT_WINDOW_DAYS,
                        help=f"按日期窗分段拉取, 规避 provider {ROW_CAP} 行静默截断; "
                             f"0 = 单请求 (旧行为, 会丢早期历史)")
    parser.add_argument("--row-cap", type=int, default=ROW_CAP,
                        help="provider 单次响应上限; 窗内达到即报错")
    parser.add_argument("--symbols-file", default=None,
                        help="只处理该文件内的标的 (每行一个), 用于定向补缺; "
                             "给了此参数即自动忽略 _state.json 的 done 标记")
    parser.add_argument("--ignore-state", action="store_true",
                        help="忽略 _state.json 断点, 强制重拉 todo 集")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    state_path = RAW_DIR / "_state.json"

    symbols = load_symbols()
    done = load_state(state_path)

    if args.symbols_file:
        wanted = [
            line.strip().upper()
            for line in Path(args.symbols_file).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        universe = set(symbols)
        todo = [s for s in dict.fromkeys(wanted) if s in universe]
        missing = [s for s in dict.fromkeys(wanted) if s not in universe]
        if missing:
            print(f"[mkt_cap] --symbols-file 有 {len(missing)} 个不在 universe, 已跳过: "
                  f"{missing[:10]}{' ...' if len(missing) > 10 else ''}")
        if not todo:
            print(f"[mkt_cap] --symbols-file 与 universe 无交集, 无事可做")
            return 0
    elif args.ignore_state:
        todo = list(symbols)
    else:
        todo = [s for s in symbols if s not in done]
    if args.limit:
        todo = todo[:args.limit]

    total = len(symbols)
    windows = (
        len(iter_day_windows(args.date_from, args.date_to, window_days=args.window_days))
        if args.window_days > 0 else 1
    )
    print(f"[mkt_cap] universe={total} done={len(done)} todo={len(todo)} "
          f"range={args.date_from}..{args.date_to} windows/symbol={windows} "
          f"requests≈{len(todo) * windows:,}")

    if not todo:
        print("[mkt_cap] 全部完成")
        return 0

    if args.workers > 1:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {
                pool.submit(fetch_symbol, sym, args.date_from, args.date_to,
                            window_days=args.window_days, row_cap=args.row_cap): sym
                for sym in todo
            }
            for i, fut in enumerate(as_completed(futures)):
                sym = futures[fut]
                try:
                    rows = fut.result()
                    append_year_partitions(rows, RAW_DIR)  # 主线程写盘
                    done.add(sym)
                    if (i + 1) % args.log_every == 0:
                        save_state(state_path, done)
                        print(f"  [{len(done)}/{total}] {sym}: +{len(rows)} 行", flush=True)
                except Exception as e:
                    print(f"  [ERROR] {sym}: {mask_key(str(e))}", file=sys.stderr)
            save_state(state_path, done)
    else:
        for i, sym in enumerate(todo):
            try:
                rows = fetch_symbol(sym, args.date_from, args.date_to,
                                    window_days=args.window_days,
                                    row_cap=args.row_cap)
                append_year_partitions(rows, RAW_DIR)
                done.add(sym)
                if (i + 1) % args.log_every == 0:
                    save_state(state_path, done)
                    pct = len(done) / total * 100
                    print(f"  [{len(done)}/{total}] {pct:.1f}% — {sym}: +{len(rows)} 行", flush=True)
            except Exception as e:
                print(f"  [ERROR] {sym}: {mask_key(str(e))}", file=sys.stderr)
                continue
            if args.sleep:
                time.sleep(args.sleep)
        save_state(state_path, done)

    print(f"[mkt_cap] 完成: {len(done)}/{total}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print(mask_key(str(e)), file=sys.stderr)
        sys.exit(1)
