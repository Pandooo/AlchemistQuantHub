#!/usr/bin/env python3
"""A 股分钟级行情 cn_cs_quote_1m 按年滚动 bootstrap 脚本.

数据量极大 (~286 GB wire / ~57 天 5GB/天 配额), 必须多日断续完成. 本脚本:
1. 按年正向 (2005 → 当前年) 滚动 fetch_price_data
2. 每年单独跑, 完成才进下一年
3. bootstrap_progress.json 记录已完成年份, 配额 STOP 自动 break, 次日续传
4. 每年的 fetch batch progress 复用 rq_fetcher 内置机制 (年内重置)

用法:
    # 默认: 从 2005 跑到当前年 (受配额限制)
    .venv/bin/python3 agent/skills/data/ricequant/scripts/bootstrap_cs_quote_1m.py

    # 指定年份范围
    .venv/bin/python3 ... bootstrap_cs_quote_1m.py --start-year 2024 --end-year 2026

    # 跑特定年 (强制重跑)
    .venv/bin/python3 ... bootstrap_cs_quote_1m.py --year 2025 --force

    # 查看进度
    .venv/bin/python3 ... bootstrap_cs_quote_1m.py --status
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from rq_fetcher import (  # noqa: E402
    CACHE_ROOT,
    fetch_price_data,
    _progress_path,
)
from rq_quota import (  # noqa: E402
    check_level,
    get_total_remaining_all,
    find_available_account,
    get_account_count,
)


DATASET = "cn_cs_quote_1m"
BOOTSTRAP_PROGRESS = CACHE_ROOT / DATASET / ".bootstrap_progress.json"
BATCH_SIZE = 50  # 1m 数据量大, batch 必须小


def _load_bootstrap_progress() -> dict:
    if BOOTSTRAP_PROGRESS.exists():
        return json.loads(BOOTSTRAP_PROGRESS.read_text("utf-8"))
    return {"completed_years": [], "last_run": None}


def _save_bootstrap_progress(p: dict):
    p["last_run"] = date.today().isoformat()
    BOOTSTRAP_PROGRESS.parent.mkdir(parents=True, exist_ok=True)
    BOOTSTRAP_PROGRESS.write_bytes(
        json.dumps(p, ensure_ascii=False, indent=2).encode("utf-8"))


def _reset_year_progress():
    """重置 dataset 级 batch progress (因 batch_id 不含日期, 必须每年重置)."""
    p = _progress_path(DATASET)
    if p.exists():
        p.unlink()


def show_status():
    p = _load_bootstrap_progress()
    print(f"\n📊 cn_cs_quote_1m bootstrap 状态")
    print(f"  完成年份: {len(p['completed_years'])} / 22 (2005-2026)")
    print(f"    {sorted(p['completed_years'])}")
    print(f"  最后运行: {p.get('last_run', 'N/A')}")

    # 落库统计
    files = sorted((CACHE_ROOT / DATASET).glob("*.parquet"))
    total_size = sum(f.stat().st_size for f in files)
    print(f"  本地文件: {len(files)} 个, {total_size / 1024 / 1024 / 1024:.2f} GB")

    n_acct = get_account_count()
    if n_acct:
        remain = get_total_remaining_all()
        print(f"  当前剩余配额: {remain // 1024 // 1024} MB / "
              f"{n_acct * 1024} MB")


def bootstrap_year(year: int, force: bool = False):
    """跑单年: fetch_price_data(start={year}-01-01, end={year}-12-31)."""
    progress = _load_bootstrap_progress()
    if str(year) in progress["completed_years"] and not force:
        print(f"  ⏭ {year}: 已完成, 跳过 (--force 强制重跑)")
        return True

    # 配额预检
    if get_account_count() == 0:
        print("❌ 未配置 license_key")
        return False
    if check_level() == "STOP":
        if find_available_account() is None:
            print(f"\n🔴 全部账号已达 STOP, 等待明日续传")
            return False

    print(f"\n{'═' * 60}")
    print(f"  {year}: bootstrap fetch_price_data 1m")
    print(f"{'═' * 60}")

    _reset_year_progress()

    # end_date 不超今日
    today = date.today().isoformat()
    end_date = f"{year}-12-31" if year < int(today[:4]) else today

    try:
        fetch_price_data(
            api_name="get_price",
            dataset=DATASET,
            start_date=f"{year}-01-01",
            end_date=end_date,
            frequency="1m",
            batch_size=BATCH_SIZE,
            asset_type="CS",
            symbols=None,
            adjust_type="none",
            force=force,
        )
    except Exception as e:
        print(f"❌ {year} 异常: {e}")
        return False

    # 检查最终配额状态决定是否标记完成
    if check_level() == "STOP" and find_available_account() is None:
        print(f"\n⚠ {year}: 跑到一半配额耗尽, 不标记完成, 次日续传")
        return False

    progress["completed_years"] = sorted(set(progress["completed_years"] + [str(year)]))
    _save_bootstrap_progress(progress)
    print(f"\n✅ {year} 完成")
    return True


def bootstrap_range(start_year: int, end_year: int, force: bool = False):
    print(f"\n📥 bootstrap cn_cs_quote_1m: {start_year} ~ {end_year}")
    print(f"  batch_size = {BATCH_SIZE}, 配额 STOP 自动暂停\n")

    for y in range(start_year, end_year + 1):
        ok = bootstrap_year(y, force=force)
        if not ok:
            # 配额耗尽 / 异常 → 中断, 次日续
            print(f"\n🛑 在 {y} 中断. 重新跑同命令续传.")
            break

    show_status()


def main():
    ap = argparse.ArgumentParser(description="cn_cs_quote_1m bootstrap")
    ap.add_argument("--start-year", type=int, default=2005)
    ap.add_argument("--end-year", type=int, default=date.today().year)
    ap.add_argument("--year", type=int, default=None,
                    help="只跑指定单年 (覆盖 start/end)")
    ap.add_argument("--force", action="store_true",
                    help="强制重跑已完成年份, 忽略配额 STOP")
    ap.add_argument("--status", action="store_true",
                    help="只显示进度状态")
    args = ap.parse_args()

    if args.status:
        show_status()
        return

    if args.year is not None:
        bootstrap_year(args.year, force=args.force)
        show_status()
    else:
        bootstrap_range(args.start_year, args.end_year, force=args.force)


if __name__ == "__main__":
    main()
