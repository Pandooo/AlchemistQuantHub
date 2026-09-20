#!/usr/bin/env python3
"""天软 Level-1 数据集批量增量更新编排 — NAS 无人值守入口。

与 ricequant 的 update_all.py 同构: 扫已落地水位 → 算缺口 → 逐日补 → 写进度。

用法:
    # 看计划不实拉 (含每个数据集的水位与缺口)
    .venv/bin/python3 update_all.py --dry-run

    # 每日增量 (NAS timer 调这个; 默认补齐到最近交易日)
    .venv/bin/python3 update_all.py

    # 历史回填 (指定范围 + 数据集)
    .venv/bin/python3 update_all.py --datasets cn_eq_stock_snap_3s --start 20200101 --end 20201231

    # 只跑优先级 1 的数据集 (A 股快照 + 日线)
    .venv/bin/python3 update_all.py --priority 1

★ 天软每日盘后 22:00 更新, T+1 可提 T 日 —— timer 排在 22:30 之后。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import pandas as pd  # noqa: E402

from ts_fetcher import (  # noqa: E402
    DATASETS,
    WORKER_LIMIT,
    PROJECT_ROOT,
    board_members,
    daily_path,
    data_root,
    fetch_daily,
    fetch_snapshot_day,
    members_asof,
    session,
    snapshot_path,
    tsl_value,
    write_parquet,
)

LOG_DIR = PROJECT_ROOT / "logs" / "tinysoft"
PROGRESS = LOG_DIR / ".progress.json"
DEFAULT_LOOKBACK_DAYS = 10        # 每日增量默认只回看 10 个自然日 (补节假日/断电造成的小缺口)
DEFAULT_DAILY_START = "19910101"  # 日线回填起点 (仅 --datasets 点名日线时用)

# ★ 不设"默认回填起点" —— 不给 --start 时只回看 DEFAULT_LOOKBACK_DAYS 天。
#   否则 timer 每晚一跑就会把 2020 至今的全部缺口当成待办, 自动变成 180 天长跑。
#   历史回填必须显式传 --start, 属于人工发起的一次性作业。


# ───────────────────────────────────────────────────── 交易日历

def trading_days(cli, beg: str, end: str) -> list[str]:
    """用上证指数日线当交易日历 (天软无独立日历函数可用)。"""
    r = cli.query(stock=["SH000001"], cycle="日线",
                  begin_time=int(beg), end_time=int(end), fields="date", timeout=300_000)
    if r.error():
        raise RuntimeError(f"取交易日历失败: {r.message()[:150]}")
    out = []
    for row in r.value() or []:
        d = row["date"]
        out.append(d.strftime("%Y%m%d") if hasattr(d, "strftime") else str(int(d)))
    return sorted(set(out))


# ───────────────────────────────────────────────────── 水位

def snapshot_watermark(dataset: str) -> str | None:
    """已落地的最后一个交易日 (按文件名, 不读内容 —— 单日文件可达 1.4 GB)。"""
    root = data_root() / dataset
    if not root.is_dir():
        return None
    days = sorted(p.stem for y in root.iterdir() if y.is_dir()
                  for p in y.glob("*.parquet"))
    return days[-1] if days else None


def daily_watermark(dataset: str) -> str | None:
    root = data_root() / dataset
    if not root.is_dir():
        return None
    files = sorted(root.glob("*.parquet"))
    if not files:
        return None
    try:
        import pyarrow.parquet as pq
        # 只读 date 单列, 不全量载入 (ricequant 曾因全量 read_parquet 被 NAS 的 OOM killer 杀)
        col = pq.ParquetFile(files[-1]).read(columns=["date"]).column("date").to_pandas()
        return pd.to_datetime(col).max().strftime("%Y%m%d")
    except Exception:
        return None


def existing_days(dataset: str) -> set[str]:
    root = data_root() / dataset
    if not root.is_dir():
        return set()
    return {p.stem for y in root.iterdir() if y.is_dir() for p in y.glob("*.parquet")}


# ───────────────────────────────────────────────────── 进度

def load_progress() -> dict:
    if PROGRESS.exists():
        try:
            return json.loads(PROGRESS.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_progress(p: dict) -> None:
    PROGRESS.parent.mkdir(parents=True, exist_ok=True)
    tmp = PROGRESS.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(PROGRESS)


# ───────────────────────────────────────────────────── 单数据集更新

def update_daily_dataset(cli, name: str, spec: dict, beg: str, end: str, dry: bool) -> dict:
    """日线增量/回填 —— ★ 必须按年分批。

    一次 query 全市场 × 全历史 (5,565 标的 × 35 年 ≈ 4,450 万行) 会把 NAS 的 7.2 GB
    内存撑爆; 按年切成 ~135 万行一批既稳又能边跑边落盘 (中断了已完成的年份不用重来)。
    """
    codes = board_members(cli, spec.get("board"), spec.get("codes"))
    if dry:
        return {"dataset": name, "kind": "daily", "codes": len(codes),
                "range": f"{beg}~{end}", "action": "would fetch"}
    y0, y1 = int(beg[:4]), int(end[:4])
    total = 0
    for year in range(y0, y1 + 1):
        yb = max(beg, f"{year}0101")
        ye = min(end, f"{year}1231")
        try:
            df = fetch_daily(cli, codes, yb, ye)
        except Exception as exc:
            print(f"    {name} {year}: ✗ {str(exc)[:80]}", file=sys.stderr)
            continue
        if df.empty:
            continue
        total += write_parquet(df, daily_path(name, str(year)),
                               dedup_keys=["secu_code", "date"], mode="merge")
    return {"dataset": name, "kind": "daily", "rows": total, "codes": len(codes)}


def update_snapshot_dataset(cli, name: str, spec: dict, days: list[str],
                            workers: int, dry: bool, use_asof: bool) -> dict:
    done = existing_days(name)
    todo = [d for d in days if d not in done]
    if dry:
        return {"dataset": name, "kind": "snapshot", "days_total": len(days),
                "days_done": len(days) - len(todo), "days_todo": len(todo),
                "next": todo[:3], "action": "would fetch"}
    rows = fails = 0
    board = spec.get("board")
    board_single = board if isinstance(board, str) else None
    for day in todo:
        # ★ 逐日用时点成分防幸存者偏差; 多板块组合 (如沪深 ETF) 无时点接口, 退回当前成分
        if use_asof and board_single:
            try:
                codes = members_asof(cli, board_single, day) or board_members(cli, board, spec.get("codes"))
                if spec.get("codes"):
                    codes = list(dict.fromkeys(list(codes) + list(spec["codes"])))
            except Exception:
                codes = board_members(cli, board, spec.get("codes"))
        else:
            codes = board_members(cli, board, spec.get("codes"))
        n, bad = fetch_snapshot_day(name, day, codes, workers=workers)
        rows += n
        fails += bad
    return {"dataset": name, "kind": "snapshot", "days": len(todo), "rows": rows, "failed": fails}


# ───────────────────────────────────────────────────── main

def main() -> int:
    ap = argparse.ArgumentParser(description="天软 Level-1 批量增量更新")
    ap.add_argument("--dry-run", action="store_true", help="只列计划与水位, 不实拉")
    ap.add_argument("--datasets", help="逗号分隔, 只跑这些数据集")
    ap.add_argument("--priority", type=int, help="只跑 <= 此优先级的数据集 (1 最高)")
    ap.add_argument("--start", help=f"回填起点 YYYYMMDD; 不给则只回看 {DEFAULT_LOOKBACK_DAYS} 天")
    ap.add_argument("--lookback", type=int, default=DEFAULT_LOOKBACK_DAYS,
                    help=f"不给 --start 时的回看天数 (默认 {DEFAULT_LOOKBACK_DAYS})")
    ap.add_argument("--end", help="终点 YYYYMMDD (默认最近交易日)")
    ap.add_argument("--workers", type=int, default=WORKER_LIMIT,
                    help=f"并发取数连接数 (默认 {WORKER_LIMIT}: 账号总上限 4 条, 编排层自占 1 条)")
    ap.add_argument("--max-days", type=int, help="本轮最多补多少个交易日 (长跑分批用)")
    ap.add_argument("--only-snapshot", action="store_true",
                    help="只跑 3 秒快照 (日线已有其他源覆盖, 默认的每日增量就是这个)")
    ap.add_argument("--no-asof", action="store_true",
                    help="用当前板块成分而非时点成分 (快但有幸存者偏差)")
    args = ap.parse_args()

    explicit = set(args.datasets.split(",")) if args.datasets else None
    picked = {k: v for k, v in DATASETS.items()
              if (explicit is None or k in explicit)
              # enabled=False 只有被 --datasets 点名时才跑
              and (v.get("enabled", True) or explicit is not None)
              and (args.priority is None or v.get("priority", 9) <= args.priority)
              and (not args.only_snapshot or v["kind"] == "snapshot")}
    if not picked:
        print("没有匹配的数据集"); return 1

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    prog = load_progress()
    t0 = time.time()
    results = []

    with session() as cli:
        end = args.end or (date.today() - timedelta(days=1)).strftime("%Y%m%d")
        if args.start:
            cal_beg = args.start
        else:
            cal_beg = (date.today() - timedelta(days=args.lookback)).strftime("%Y%m%d")
        cal = trading_days(cli, cal_beg, end)
        if not cal:
            print(f"区间内无交易日: {cal_beg}~{end}"); return 1
        print(f"天软 Level-1 更新 | 区间 {cal[0]}~{cal[-1]} ({len(cal)} 个交易日) | "
              f"落点 {data_root()} | 并发 {args.workers}")
        print(f"{'数据集':<24}{'类型':<10}{'水位':<12}{'状态'}")
        print("─" * 76)

        for name, spec in sorted(picked.items(), key=lambda kv: (kv[1].get("priority", 9), kv[0])):
            kind = spec["kind"]
            wm = snapshot_watermark(name) if kind == "snapshot" else daily_watermark(name)
            try:
                if kind == "daily":
                    beg = args.start or (wm or DEFAULT_DAILY_START)
                    r = update_daily_dataset(cli, name, spec, beg, end, args.dry_run)
                else:
                    days = cal
                    if args.max_days:
                        done = existing_days(name)
                        days = [d for d in cal if d not in done][: args.max_days]
                    r = update_snapshot_dataset(cli, name, spec, days, args.workers,
                                                args.dry_run, not args.no_asof)
                results.append(r)
                if args.dry_run:
                    detail = (f"todo {r.get('days_todo')} 日 / 共 {r.get('days_total')}"
                              if kind == "snapshot" else
                              f"{r.get('codes')} 标的, {r.get('range')}")
                else:
                    detail = f"{r.get('rows', 0):,} 行"
                print(f"{name:<24}{kind:<10}{str(wm or '—'):<12}{detail}")
            except Exception as exc:
                print(f"{name:<24}{kind:<10}{str(wm or '—'):<12}✗ {str(exc)[:60]}")
                results.append({"dataset": name, "error": str(exc)[:200]})

    prog[datetime.now().strftime("%Y-%m-%dT%H:%M:%S")] = {
        "elapsed_s": round(time.time() - t0, 1),
        "dry_run": args.dry_run,
        "results": results,
    }
    save_progress(prog)
    print("─" * 76)
    print(f"用时 {time.time()-t0:.0f}s | 进度写入 {PROGRESS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
