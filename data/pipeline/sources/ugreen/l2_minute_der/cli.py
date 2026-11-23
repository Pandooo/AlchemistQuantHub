"""cn_eq_stock_l2_minute_der (通联 H2L 分钟派生指标) 管线 CLI。

用法::

    M=data.pipeline.sources.ugreen.l2_minute_der.cli
    .venv/bin/python3 -m $M build 20250605                     # 单日
    .venv/bin/python3 -m $M range 20200102 20261022 [--workers 2]   # 区间 (本地已有跳过)
    .venv/bin/python3 -m $M status
"""

from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import click

PROJECT_ROOT = Path(__file__).resolve().parents[5]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data.pipeline.sources.ugreen.l2_minute_der import build as B  # noqa: E402

LOG_DIR = PROJECT_ROOT / "logs" / "runs" / B.DATASET


def _one(d: str) -> dict:
    for attempt in range(3):
        try:
            return {**B.build_day(d), "status": "ok"}
        except Exception as e:  # SMB 断链: 重试
            err = str(e)[:200]
            time.sleep(30 * (attempt + 1))
    return {"date": d, "status": f"fail: {err}"}


@click.group()
def cli() -> None:
    """通联 H2L 分钟派生指标 (cn_eq_stock_l2_minute_der) 管线。"""


@cli.command()
@click.argument("date")
def build(date: str) -> None:
    """加工单日到本地。"""
    click.echo(json.dumps(B.build_day(date), ensure_ascii=False))


@cli.command("range")
@click.argument("start")
@click.argument("end")
@click.option("--workers", default=1, help="并行进程数 (瓶颈是 SMB 读取, 2 即可)")
def range_(start: str, end: str, workers: int) -> None:
    """区间加工到本地; 本地已有的日期跳过。日志: logs/runs/<数据集>/range_<起>_<止>.log"""
    have = set(B.local_days())
    days = [d for d in B.al2_days(start, end) if d not in have]
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    ok = fail = 0
    with open(LOG_DIR / f"range_{start}_{end}.log", "a", encoding="utf-8") as log:
        log.write(json.dumps({"event": "start", "todo": len(days), "ts": time.strftime("%F %T")}) + "\n")
        if workers <= 1:
            results = (_one(d) for d in days)
        else:
            import multiprocessing as mp
            ex = ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn"))
            results = (f.result() for f in as_completed([ex.submit(_one, d) for d in days]))
        for st in results:
            ok += st["status"] == "ok"
            fail += st["status"] != "ok"
            log.write(json.dumps(st, ensure_ascii=False) + "\n")
            log.flush()
        log.write(json.dumps({"event": "end", "ok": ok, "fail": fail, "ts": time.strftime("%F %T")}) + "\n")
    click.echo(json.dumps({"ok": ok, "fail": fail}, ensure_ascii=False))


@cli.command()
def status() -> None:
    """水位: al2_store 分钟线可加工日 / 本地已有。"""
    al2, loc = B.al2_days(), B.local_days()
    click.echo(json.dumps({"al2_minute_bar": {"days": len(al2), "first": al2[0], "last": al2[-1]},
                           "local": {"days": len(loc), "first": loc[0] if loc else None, "last": loc[-1] if loc else None},
                           "pending": len(set(al2) - set(loc))}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    cli()
