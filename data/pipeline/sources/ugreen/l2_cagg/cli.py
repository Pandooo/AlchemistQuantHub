"""第一层 (c 聚合) CLI。

    .venv/bin/python3 -m data.pipeline.sources.ugreen.l2_cagg.cli day 20240520            # 单日 (快照 + 逐笔)
    .venv/bin/python3 -m data.pipeline.sources.ugreen.l2_cagg.cli range --start 20200101 --end 20260331 --priority truth --tag w0
    .venv/bin/python3 -m data.pipeline.sources.ugreen.l2_cagg.cli prefetch --start 20200101 --end 20260331 --priority truth --ahead 4
    .venv/bin/python3 -m data.pipeline.sources.ugreen.l2_cagg.cli status

并发 = 起多个 range 进程 (不同 --tag) + 一个 prefetch 进程 (同样的日期顺序, 提前把 7z 拷到本地):
每天先在 .data/tmp/l2c_claims/ 原子抢占 (O_EXCL), 抢到才做, 互不重复; 失败释放抢占并记日志, 重跑即补。
"""
from __future__ import annotations

import argparse
import json
import os
import time
import traceback

from data.pipeline.sources.ugreen.l2_cagg.build import ALL_SETS, DERIVED, OUT_SETS, PROJECT_ROOT, SCHEMA_MARK, build_day, done, prefetch, snap_days, stale

CLAIMS = PROJECT_ROOT / ".data" / "tmp" / "l2c_claims"
LOG_DIR = PROJECT_ROOT / "logs" / "runs" / "l2_cagg"
# 通联真值样本月 (2020 年后 10 个月): 优先构建, 供破解公式
TRUTH_MONTHS = ["202001", "202011", "202103", "202205", "202207", "202301", "202405", "202406", "202409", "202503"]


def order(days: list[str], priority: str) -> list[str]:
    if priority == "truth":
        head = [d for d in days if d[:6] in TRUTH_MONTHS]
        return head + [d for d in reversed(days) if d[:6] not in TRUTH_MONTHS]
    return list(reversed(days)) if priority == "recent" else days


def _claim(date: str) -> bool:
    CLAIMS.mkdir(parents=True, exist_ok=True)
    try:
        os.close(os.open(CLAIMS / f"day_{date}", os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except FileExistsError:
        return False


def _nas_ok() -> bool:
    from data.pipeline.sources.ugreen.l2_cagg.snap import RAW7Z

    try:
        return any(RAW7Z.iterdir())
    except OSError:
        return False


def _wait_nas(log: Path) -> None:
    """NAS 掉线时原地等 (每 5 分钟查一次), 不把当天记成失败。2026-11-23 曾因掉线空转 4 小时、541 天全记失败。"""
    if _nas_ok():
        return
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"wait_nas": True, "ts": time.strftime("%m-%d %H:%M:%S")}, ensure_ascii=False) + "\n")
    while not _nas_ok():
        time.sleep(300)


def run_range(start: str, end: str, priority: str, tag: str) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = LOG_DIR / f"day_{tag}.log"
    n, fails = 0, 0
    for d in order(snap_days(start, end), priority):
        if done(d):
            continue
        _wait_nas(log)
        if not _claim(d):
            continue
        try:
            r = build_day(d)
            r["status"] = "ok"
        except Exception as e:  # noqa: BLE001
            r = {"date": d, "status": "error", "err": f"{type(e).__name__}: {e}", "tb": traceback.format_exc()[-1200:]}
            (CLAIMS / f"day_{d}").unlink(missing_ok=True)
        r["ts"] = time.strftime("%m-%d %H:%M:%S")
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        n += 1
        fails = fails + 1 if r["status"] == "error" else 0
        if r["status"] == "error" and "剩余空间" in r.get("err", ""):
            break
        if fails >= 5:   # 连续失败熔断: 系统性问题 (内存 / 格式 / 挂载) 不该靠逐天试错暴露
            with log.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"halt": "连续 5 天失败", "ts": time.strftime("%m-%d %H:%M:%S")}, ensure_ascii=False) + "\n")
            break
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"done": True, "ran": n, "ts": time.strftime("%m-%d %H:%M:%S")}, ensure_ascii=False) + "\n")


def backfill(start: str, end: str, tag: str) -> None:
    """补列: 已有产出但缺后加列 (SCHEMA_MARK) 的日子, 重读 7z 只重跑缺列的阶段。与 range 共用抢占目录 (前缀 bf_)。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = LOG_DIR / f"backfill_{tag}.log"
    for d in snap_days(start, end):
        ph = tuple(p for p in SCHEMA_MARK if stale(d, p))
        if not ph:
            continue
        try:
            os.close(os.open(CLAIMS / f"bf_{d}", os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            continue
        try:
            r = build_day(d, force=ph)
            r["status"] = "ok"
        except Exception as e:  # noqa: BLE001
            r = {"date": d, "status": "error", "err": f"{type(e).__name__}: {e}"}
        (CLAIMS / f"bf_{d}").unlink(missing_ok=True)
        r.update({"phases": list(ph), "ts": time.strftime("%m-%d %H:%M:%S")})
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def der_range(start: str, end: str, overwrite: bool) -> None:
    """第二层: 第一层完整且无待补列的日子 → 通联 DER 逐笔 / 快照 / 竞价类日值 (der.py)。"""
    from data.pipeline.sources.ugreen.l2_cagg import der

    n, skip = 0, 0
    for d in snap_days(start, end):
        if not done(d) or any(stale(d, p) for p in SCHEMA_MARK):
            skip += 1
            continue
        if der.build(d, overwrite=overwrite) is not None:
            n += 1
    print(f"第二层完成 {n} 天, 跳过 (第一层未完成 / 待补列) {skip} 天")


def status() -> None:
    days = snap_days("20200101")
    full = [d for d in days if done(d)]
    gb = sum(p.stat().st_size for k in OUT_SETS.values() for p in (DERIVED / k).glob("*.parquet")) / 1e9
    print(f"第一层: {len(full)}/{len(days)} 天全部完成 (NAS 7z 归档 {days[0]}~{days[-1]}), 本地 {gb:.1f} GB")
    for ph in SCHEMA_MARK:
        print(f"  缺后加列待补 ({ph}): {sum(stale(d, ph) for d in full)} 天")
    for k, v in OUT_SETS.items():
        print(f"  {v}: {len(list((DERIVED / v).glob('*.parquet')))} 天")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("day")
    a.add_argument("date")
    a.add_argument("--keep-arc", action="store_true")
    for nm in ("range", "prefetch", "backfill"):
        b = sub.add_parser(nm)
        b.add_argument("--start", default="20200101")
        b.add_argument("--end", default="20991231")
        b.add_argument("--priority", choices=["truth", "recent", "asc"], default="truth")
        b.add_argument("--tag", default="w0")
        b.add_argument("--ahead", type=int, default=4)
    c = sub.add_parser("der")
    c.add_argument("--start", default="20200101")
    c.add_argument("--end", default="20991231")
    c.add_argument("--overwrite", action="store_true")
    sub.add_parser("status")
    x = ap.parse_args()
    if x.cmd == "day":
        print(build_day(x.date, keep_arc=x.keep_arc))
    elif x.cmd == "range":
        run_range(x.start, x.end, x.priority, x.tag)
    elif x.cmd == "der":
        der_range(x.start, x.end, x.overwrite)
    elif x.cmd == "backfill":
        backfill(x.start, x.end, x.tag)
    elif x.cmd == "prefetch":
        prefetch(order(snap_days(x.start, x.end), x.priority), ahead=x.ahead)
    else:
        status()


if __name__ == "__main__":
    main()
