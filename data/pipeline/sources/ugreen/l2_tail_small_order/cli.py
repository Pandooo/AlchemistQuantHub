"""cn_eq_stock_l2_tail_small_order (L2 尾盘成交格子表) 管线 CLI。

用法::

    M=data.pipeline.sources.ugreen.l2_tail_small_order.cli
    .venv/bin/python3 -m $M build 20250605 [--aggr]          # 单日 (写本地)
    .venv/bin/python3 -m $M monthend 20200101 20261022 --aggr  # 只加工每月最后一个交易日 (快速验证 / 月度调仓所需)
    .venv/bin/python3 -m $M range 20200102 20261022 [--shard 0/2]   # 区间 (跳过本地已有)
    .venv/bin/python3 -m $M status                           # 水位: al2_store / 本地
    .venv/bin/python3 -m $M push                             # 本地 → NAS (rsync daemon)

--aggr: 另写研究用格子表 .data/tmp/l2tail_aggr/ (按主动 / 被动方拆分, 多读两列委托时刻, 单日慢约 40%), 正式表不变。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import click

PROJECT_ROOT = Path(__file__).resolve().parents[5]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data.pipeline.sources.ugreen.l2_tail_small_order import build as B  # noqa: E402

LOG_DIR = PROJECT_ROOT / "logs" / "runs" / B.DATASET
UGREEN_NAS = PROJECT_ROOT / "agent" / "skills" / "data" / "ugreen" / "scripts" / "ugreen_nas.py"


def _mem_level() -> int:
    try:
        return int(subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True, timeout=5).stdout.strip())
    except Exception:
        return 100


def _build_many(days: list[str], tag: str, with_aggr: bool, taker: bool = False, via: str = "smb") -> dict:
    """逐日加工 (失败重试 3 次; 连续 5 天失败或磁盘不足即停)。日志: logs/runs/<数据集>/<tag>.log。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stream = (B.TAKER_STREAM_ROOT if taker else B.STREAM_ROOT) / tag
    log = open(LOG_DIR / f"{tag}.log", "a", encoding="utf-8")
    log.write(json.dumps({"event": "start", "todo": len(days), "aggr": with_aggr, "ts": time.strftime("%F %T")}, ensure_ascii=False) + "\n")
    log.flush()
    ok = fail = streak = 0
    claims = B.TAKER_STREAM_ROOT / "_claims"
    claims.mkdir(parents=True, exist_ok=True)
    for d in days:
        if taker:
            # 多进程并行: 开工前确认没人做过 / 正在做 (认领文件原子创建), 做完或失败都撤销认领
            if (B.TAKER_DIR / f"{d}.parquet").exists():
                continue
            try:
                (claims / d).touch(exist_ok=False)
            except FileExistsError:
                continue
        if shutil.disk_usage(B.LOCAL_DIR.parent).free / 1e9 < B.MIN_FREE_GB:
            log.write(json.dumps({"event": "stop_low_disk", "date": d}) + "\n")
            break
        while _mem_level() < B.MIN_MEM_LEVEL:
            time.sleep(30)
        for attempt in range(3):
            try:
                st = B.build_day_taker(d, stream, via=via) if taker else B.build_day(d, stream, with_aggr=with_aggr)
                st["status"] = "ok"
                ok, streak = ok + 1, 0
                break
            except Exception as e:  # NAS 掉线 / SMB 断链: 记下来重试
                st = {"date": d, "status": f"fail: {str(e)[:200]}", "attempt": attempt + 1}
                for p in stream.glob(f"*_{d}.*"):
                    p.unlink(missing_ok=True)
                time.sleep(60 * (attempt + 1))
        else:
            fail, streak = fail + 1, streak + 1
        if taker:
            (claims / d).unlink(missing_ok=True)
        log.write(json.dumps(st, ensure_ascii=False) + "\n")
        log.flush()
        click.echo(json.dumps(st, ensure_ascii=False))
        if streak >= 5:
            log.write(json.dumps({"event": "stop_consecutive_fail", "date": d}) + "\n")
            break
    log.write(json.dumps({"event": "end", "ok": ok, "fail": fail, "ts": time.strftime("%F %T")}) + "\n")
    log.close()
    shutil.rmtree(stream, ignore_errors=True)
    return {"ok": ok, "fail": fail}


def _month_ends(days: list[str]) -> list[str]:
    """完整交易日历 (米筐日线收盘价 matrix 的日期轴) 的每月最后一个交易日, 且上游有该日文件。"""
    import pandas as pd

    from quant_core.matrix import MatrixAdapter
    cal = MatrixAdapter().get_matrix("ricequant_cn_eq_stock_quote_1d_close", start=f"{days[0][:4]}-01-01").index
    cal = pd.DatetimeIndex(cal.get_level_values(-1) if isinstance(cal, pd.MultiIndex) else cal)
    me = pd.Series(cal, index=cal).groupby(cal.to_period("M")).max()
    have = set(days)
    return [d for d in (x.strftime("%Y%m%d") for x in me) if d in have]


@click.group()
def cli() -> None:
    """L2 尾盘成交格子表 (cn_eq_stock_l2_tail_small_order) 管线。"""


@cli.command()
@click.argument("date")
@click.option("--aggr", is_flag=True, help="另写按主动 / 被动方拆分的研究格子表")
@click.option("--keep-stream", is_flag=True, help="保留上游临时文件 (排查用)")
def build(date: str, aggr: bool, keep_stream: bool) -> None:
    """加工单日到本地。"""
    click.echo(json.dumps(B.build_day(date, B.STREAM_ROOT / f"day_{date}", with_aggr=aggr, keep_stream=keep_stream), ensure_ascii=False))


@cli.command()
@click.argument("start")
@click.argument("end")
@click.option("--aggr", is_flag=True)
def monthend(start: str, end: str, aggr: bool) -> None:
    """只加工区间内每月最后一个交易日 (本地已有跳过)。"""
    have = set(B.local_days())
    days = [d for d in _month_ends(B.al2_days(start, end)) if d not in have]
    click.echo(f"月末 {len(days)} 天待加工: {days[:3]} ... {days[-3:]}")
    click.echo(json.dumps(_build_many(days, f"monthend_{start}_{end}", aggr), ensure_ascii=False))


@cli.command("range")
@click.argument("start")
@click.argument("end")
@click.option("--shard", default="0/1", help="i/n: 只做第 i 份 (按交易日序号取模)")
@click.option("--aggr", is_flag=True)
def range_(start: str, end: str, shard: str, aggr: bool) -> None:
    """区间加工到本地; 本地已有的日期跳过。"""
    i, n = (int(x) for x in shard.split("/"))
    have = set(B.local_days())
    days = [d for k, d in enumerate(B.al2_days(start, end)) if k % n == i and d not in have]
    click.echo(json.dumps(_build_many(days, f"range_{start}_{end}_{i}of{n}", aggr), ensure_ascii=False))


# ─────────── 0.3.0 新口径第一层 cn_eq_stock_l2_tail_taker (SPEC §4.1 / §4.6) ───────────

@cli.command("taker-build")
@click.argument("date")
@click.option("--keep-stream", is_flag=True)
def taker_build(date: str, keep_stream: bool) -> None:
    """新口径单日。"""
    click.echo(json.dumps(B.build_day_taker(date, B.TAKER_STREAM_ROOT / f"day_{date}", keep_stream=keep_stream), ensure_ascii=False))


@cli.command("taker-monthend")
@click.argument("start")
@click.argument("end")
def taker_monthend(start: str, end: str) -> None:
    """新口径: 只加工每月最后一个交易日 (本地已有跳过)。"""
    have = set(B.taker_days())
    days = [d for d in _month_ends(B.al2_days(start, end)) if d not in have]
    click.echo(f"月末 {len(days)} 天待加工")
    click.echo(json.dumps(_build_many(days, f"taker_monthend_{start}_{end}", False, taker=True), ensure_ascii=False))


@cli.command("taker-range")
@click.argument("start")
@click.argument("end")
@click.option("--shard", default="0/1", help="i/n: 只做第 i 份 (按交易日序号取模); 多进程并行时各开一份, 另有认领文件防重复")
@click.option("--via", type=click.Choice(["smb", "ssh"]), default="smb", help="取数方式: smb 按列读 (单会话, 多进程不叠加) / ssh 整文件 (每进程独立连接)")
def taker_range(start: str, end: str, shard: str, via: str) -> None:
    """新口径: 区间加工 (本地已有 / 他人已认领的日期跳过)。瓶颈是单路 SMB 读取延迟, 2–3 个进程并行可提高总吞吐。"""
    i, n = (int(x) for x in shard.split("/"))
    have = set(B.taker_days())
    days = [d for k, d in enumerate(B.al2_days(start, end)) if k % n == i and d not in have]
    days = days[::-1] if via == "ssh" else days       # ssh 进程从后往前做, 与 smb 进程错开, 减少认领碰撞
    click.echo(json.dumps(_build_many(days, f"taker_range_{start}_{end}_{i}of{n}_{via}", False, taker=True, via=via), ensure_ascii=False))


@cli.command()
def push() -> None:
    """本地 → NAS derived/<数据集>/ (rsync daemon, 增量)。"""
    r = subprocess.run([sys.executable, str(UGREEN_NAS), "push", str(B.LOCAL_DIR), B.NAS_POOL_REL], cwd=PROJECT_ROOT)
    if r.returncode != 0:
        raise click.ClickException(f"push 失败 (退出码 {r.returncode})")


@cli.command()
def status() -> None:
    """水位: al2_store 可加工日 / 本地已有。"""
    al2 = B.al2_days()
    loc = B.local_days()
    click.echo(json.dumps({
        "al2_store": {"days": len(al2), "first": al2[0] if al2 else None, "last": al2[-1] if al2 else None},
        "local": {"days": len(loc), "first": loc[0] if loc else None, "last": loc[-1] if loc else None},
        "pending": len(set(al2) - set(loc)),
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    cli()
