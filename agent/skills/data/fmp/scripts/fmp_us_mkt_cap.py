"""FMP 美股日度历史市值 raw 管线。

从 historical-market-capitalization 端点逐标的拉取日度市值时间序列,
按年分区写入 .data/raw/fmp/us_acs_mkt_cap/。

Universe 来源: us_acs_info/snapshot.parquet (与 us_acs_eod 同一 universe)。
端点返回 [symbol, date, marketCap], 单次响应上限 5000 行 (约 20 年日线)。
支持断点续跑: _state.json 记录已完成标的, 重跑自动跳过。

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


def fetch_symbol(symbol: str, date_from: str, date_to: str) -> list[dict]:
    """Worker 线程调用, 只返回 rows, 不写盘。"""
    resp = request("historical-market-capitalization",
                   {"symbol": symbol, "from": date_from, "to": date_to})
    return resp if isinstance(resp, list) else []


def main() -> int:
    parser = argparse.ArgumentParser(description="FMP US daily market cap raw pipeline")
    parser.add_argument("--from", dest="date_from", default=DEFAULT_FROM)
    parser.add_argument("--to", dest="date_to", default=DEFAULT_TO)
    parser.add_argument("--sleep", type=float, default=0.15, help="请求间隔秒数")
    parser.add_argument("--workers", type=int, default=1, help="并发工作线程数")
    parser.add_argument("--log-every", type=int, default=50)
    parser.add_argument("--limit", type=int, default=None, help="仅处理前 N 个标的 (调试用)")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    state_path = RAW_DIR / "_state.json"

    symbols = load_symbols()
    done = load_state(state_path)
    todo = [s for s in symbols if s not in done]
    if args.limit:
        todo = todo[:args.limit]

    total = len(symbols)
    print(f"[mkt_cap] universe={total} done={len(done)} todo={len(todo)}")

    if not todo:
        print("[mkt_cap] 全部完成")
        return 0

    if args.workers > 1:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(fetch_symbol, sym, args.date_from, args.date_to): sym
                       for sym in todo}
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
                rows = fetch_symbol(sym, args.date_from, args.date_to)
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
