"""通联 DER 复现管线 CLI (研究项目 factor/panyue/tonglian_factors §13)。

用法::

    M=data.pipeline.sources.ugreen.tonglian_der.cli
    .venv/bin/python3 -m $M min-month 2024 5 [--overwrite]          # 分钟线类单月
    .venv/bin/python3 -m $M min-range 2020-01 2026-11 --workers 3   # 分钟线类区间 (本地已有的日期跳过)
    .venv/bin/python3 -m $M l2-day 20240520                        # 逐笔类单日 (NAS 拉数)
    .venv/bin/python3 -m $M l2-range 20200102 20261022 --workers 3  # 逐笔类区间 (本地已有跳过, 认领文件防重复)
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

from data.pipeline.sources.ugreen.tonglian_der import build_l2 as BL  # noqa: E402
from data.pipeline.sources.ugreen.tonglian_der import build_min as BM  # noqa: E402

LOG_DIR = PROJECT_ROOT / "logs" / "runs" / "tonglian_der"


def _month(ym: tuple[int, int], overwrite: bool) -> dict:
    try:
        return {**BM.build_month(*ym, overwrite=overwrite), "status": "ok"}
    except Exception as e:  # noqa: BLE001
        return {"month": f"{ym[0]}-{ym[1]:02d}", "status": f"fail: {str(e)[:300]}"}


@click.group()
def cli() -> None:
    """通联 DER 复现管线。"""


@cli.command("min-month")
@click.argument("year", type=int)
@click.argument("month", type=int)
@click.option("--overwrite", is_flag=True)
def min_month(year: int, month: int, overwrite: bool) -> None:
    """分钟线类: 单月。"""
    click.echo(json.dumps(BM.build_month(year, month, overwrite=overwrite), ensure_ascii=False))


@cli.command("min-range")
@click.argument("start")
@click.argument("end")
@click.option("--workers", default=3, help="并行进程数 (每个约 4~6 GB 内存)")
@click.option("--overwrite", is_flag=True)
def min_range(start: str, end: str, workers: int, overwrite: bool) -> None:
    """分钟线类: 区间 (YYYY-MM YYYY-MM)。日志 logs/runs/tonglian_der/min_<起>_<止>.log"""
    a, b = [tuple(int(x) for x in s.split("-")) for s in (start, end)]
    months = []
    y, m = a
    while (y, m) <= b:
        months.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    ok = fail = 0
    with open(LOG_DIR / f"min_{start}_{end}.log", "a", encoding="utf-8") as log:
        log.write(json.dumps({"event": "start", "months": len(months), "ts": time.strftime("%F %T")}) + "\n")
        import multiprocessing as mp

        with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn")) as ex:
            for f in as_completed([ex.submit(_month, ym, overwrite) for ym in months]):
                st = f.result()
                ok += st["status"] == "ok"
                fail += st["status"] != "ok"
                log.write(json.dumps({**st, "ts": time.strftime("%T")}, ensure_ascii=False) + "\n")
                log.flush()
        log.write(json.dumps({"event": "end", "ok": ok, "fail": fail, "ts": time.strftime("%F %T")}) + "\n")
    click.echo(json.dumps({"ok": ok, "fail": fail}, ensure_ascii=False))


@cli.command("min-extend")
@click.argument("start")
@click.argument("end")
def min_extend(start: str, end: str) -> None:
    """分钟线类: 已有产出原地扩列 (只算 formulas_min.C_GROUP_NEW, 单进程, 已扩的天跳过可续跑)。
    日志 logs/runs/tonglian_der/extend_<起>_<止>.log; 内存水位 < 25 时等待 (与第一层构建共用机器)。"""
    import subprocess

    a, b = [tuple(int(x) for x in s.split("-")) for s in (start, end)]
    months, (y, m) = [], a
    while (y, m) <= b:
        months.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_DIR / f"extend_{start}_{end}.log", "a", encoding="utf-8") as log:
        log.write(json.dumps({"event": "start", "months": len(months), "ts": time.strftime("%F %T")}) + "\n")
        for ym in months:
            while int(subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True).stdout or 100) < 25:
                time.sleep(60)
            try:
                st = {**BM.extend_month(*ym), "status": "ok"}
            except Exception as e:  # noqa: BLE001
                st = {"month": f"{ym[0]}-{ym[1]:02d}", "status": f"fail: {str(e)[:300]}"}
            log.write(json.dumps({**st, "ts": time.strftime("%T")}, ensure_ascii=False) + "\n")
            log.flush()
        log.write(json.dumps({"event": "end", "ts": time.strftime("%F %T")}) + "\n")


def _l2(d: str) -> dict:
    claim = BL.STREAM / "_claims" / d
    claim.parent.mkdir(parents=True, exist_ok=True)
    try:
        claim.touch(exist_ok=False)
    except FileExistsError:
        return {"date": d, "status": "claimed"}
    for attempt in range(3):
        try:
            return {**BL.build_day(d), "status": "ok"}
        except Exception as e:  # noqa: BLE001  NAS 断链 / 内存: 重试
            err = str(e)[:300]
            time.sleep(30 * (attempt + 1))
    claim.unlink(missing_ok=True)
    return {"date": d, "status": f"fail: {err}"}


@cli.command("l2-day")
@click.argument("date")
def l2_day(date: str) -> None:
    """逐笔类: 单日。"""
    click.echo(json.dumps(BL.build_day(date), ensure_ascii=False))


@cli.command("l2-range")
@click.argument("start")
@click.argument("end")
@click.option("--workers", default=3, help="并行进程数 (每个 DuckDB 内存上限 4 GB)")
def l2_range(start: str, end: str, workers: int) -> None:
    """逐笔类: 区间 (YYYYMMDD YYYYMMDD), 按日期倒序 (先补近年)。日志 logs/runs/tonglian_der/l2_<起>_<止>.log"""
    have = BL.local_days()
    days = [f"{d:%Y%m%d}" for d in BM.trading_days(f"{start[:4]}-{start[4:6]}-{start[6:]}", f"{end[:4]}-{end[4:6]}-{end[6:]}")]
    days = sorted((d for d in days if d not in have), reverse=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    ok = fail = 0
    with open(LOG_DIR / f"l2_{start}_{end}.log", "a", encoding="utf-8") as log:
        log.write(json.dumps({"event": "start", "todo": len(days), "ts": time.strftime("%F %T")}) + "\n")
        import multiprocessing as mp

        with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn")) as ex:
            for f in as_completed([ex.submit(_l2, d) for d in days]):
                st = f.result()
                ok += st["status"] == "ok"
                fail += st["status"].startswith("fail")
                log.write(json.dumps({**st, "ts": time.strftime("%T")}, ensure_ascii=False) + "\n")
                log.flush()
        log.write(json.dumps({"event": "end", "ok": ok, "fail": fail, "ts": time.strftime("%F %T")}) + "\n")
    click.echo(json.dumps({"ok": ok, "fail": fail}, ensure_ascii=False))


@cli.command("l2-prefetch")
@click.argument("start")
@click.argument("end")
@click.option("--ahead", default=6, help="本地最多暂存几天的原始表 (约 2.3 GB/天)")
def l2_prefetch(start: str, end: str, ahead: int) -> None:
    """逐笔类: 按 l2-range 同样的顺序 (日期倒序) 提前拉数, 与计算进程并行 (网络与计算错开)。"""
    have = BL.local_days()
    days = [f"{d:%Y%m%d}" for d in BM.trading_days(f"{start[:4]}-{start[4:6]}-{start[6:]}", f"{end[:4]}-{end[4:6]}-{end[6:]}")]
    BL.prefetch(sorted((d for d in days if d not in have), reverse=True), ahead=ahead)


@cli.command()
def status() -> None:
    for mod in (BM, BL):
        days = sorted(mod.local_days())
        click.echo(json.dumps({"dataset": mod.DATASET, "days": len(days), "first": days[:1], "last": days[-1:]}, ensure_ascii=False))


if __name__ == "__main__":
    cli()
