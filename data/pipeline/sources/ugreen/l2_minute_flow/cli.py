"""cn_eq_stock_l2_minute_flow (L2 分钟流量表) 管线 CLI。

用法::

    M=data.pipeline.sources.ugreen.l2_minute_flow.cli
    .venv/bin/python3 -m $M build 20260316            # 单日 (写本地, 不推 NAS)
    .venv/bin/python3 -m $M range 20210723 20261022 --shard 0/2   # 区间分片 (跳过本地或 NAS 已有), 可起多个进程
    .venv/bin/python3 -m $M update                    # 补到最新: 加工 al2_store 有而 NAS 没有的日期 → 推 NAS → 核对
    .venv/bin/python3 -m $M status                    # 水位: al2_store / NAS / 本地
    .venv/bin/python3 -m $M push                      # 本地 → NAS (rsync daemon) + 逐文件大小核对
    .venv/bin/python3 -m $M pull 20260101 20261022    # 按日期从 NAS 下载到本地
    .venv/bin/python3 -m $M prune [--dry-run]         # 删除已在 NAS 且核对一致的本地副本

存放: 只存 NAS (用户 2026-11-20 裁定), 本地是加工与消费的临时落脚处 —— 日常顺序 update → (下游 matrix update) → prune。
"""

from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

import click

PROJECT_ROOT = Path(__file__).resolve().parents[5]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data.pipeline.sources.ugreen.l2_minute_flow import build as B  # noqa: E402

LOG_DIR = PROJECT_ROOT / "logs" / "runs" / B.DATASET
UGREEN_NAS = PROJECT_ROOT / "agent" / "skills" / "data" / "ugreen" / "scripts" / "ugreen_nas.py"


def _mem_level() -> int:
    try:
        return int(subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True, timeout=5).stdout.strip())
    except Exception:
        return 100


def _build_many(days: list[str], tag: str) -> dict:
    """逐日加工 (失败重试 3 次; 连续 5 天失败或磁盘不足即停)。日志: logs/runs/<数据集>/<tag>.log。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stream = B.STREAM_ROOT / tag
    log = open(LOG_DIR / f"{tag}.log", "a", encoding="utf-8")
    log.write(json.dumps({"event": "start", "todo": len(days), "ts": time.strftime("%F %T")}, ensure_ascii=False) + "\n")
    log.flush()
    ok = fail = streak = 0
    for d in days:
        if shutil.disk_usage(B.LOCAL_DIR.parent).free / 1e9 < B.MIN_FREE_GB:
            log.write(json.dumps({"event": "stop_low_disk", "date": d}) + "\n")
            break
        while _mem_level() < B.MIN_MEM_LEVEL:
            time.sleep(30)
        for attempt in range(3):
            try:
                st = B.build_day(d, stream)
                st["status"] = "ok"
                ok, streak = ok + 1, 0
                break
            except Exception as e:  # NAS 掉线 / 文件被重写: 记下来重试
                st = {"date": d, "status": f"fail: {str(e)[:200]}", "attempt": attempt + 1}
                for p in stream.glob(f"*_{d}.*"):
                    p.unlink(missing_ok=True)
                time.sleep(60 * (attempt + 1))
        else:
            fail, streak = fail + 1, streak + 1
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


def _verify(names: list[str], sample_md5: int = 5) -> dict:
    """本地文件与 NAS 同名文件逐个比大小, 再抽样比 md5。返回 {matched, missing_on_nas, size_mismatch, md5_mismatch}。"""
    nas = B.nas_files()
    res = {"matched": [], "missing_on_nas": [], "size_mismatch": [], "md5_mismatch": []}
    for n in names:
        p = B.LOCAL_DIR / n
        if n not in nas:
            res["missing_on_nas"].append(n)
        elif nas[n] != p.stat().st_size:
            res["size_mismatch"].append(n)
        else:
            res["matched"].append(n)
    pq = [n for n in res["matched"] if n.endswith(".parquet")]
    pick = sorted(set(pq[:1] + pq[-1:] + random.sample(pq, min(sample_md5, len(pq)))))
    remote = B.md5_nas(pick)
    for n in pick:
        if remote.get(n) != B.md5_local(B.LOCAL_DIR / n):
            res["md5_mismatch"].append(n)
    res["md5_checked"] = len(pick)
    return res


def _local_names() -> list[str]:
    return sorted(p.name for p in B.LOCAL_DIR.glob("*") if p.suffix in (".parquet", ".json") and not p.name.endswith(".tmp"))


@click.group()
def cli() -> None:
    """L2 分钟流量表 (cn_eq_stock_l2_minute_flow) 管线。"""


@cli.command()
@click.argument("date")
@click.option("--keep-stream", is_flag=True, help="保留上游临时文件 (排查用)")
def build(date: str, keep_stream: bool) -> None:
    """加工单日到本地 (不推 NAS)。"""
    click.echo(json.dumps(B.build_day(date, B.STREAM_ROOT / f"day_{date}", keep_stream=keep_stream), ensure_ascii=False))


@cli.command("range")
@click.argument("start")
@click.argument("end")
@click.option("--shard", default="0/1", help="i/n: 只做第 i 份 (按交易日序号取模), 多进程并行时用")
def range_(start: str, end: str, shard: str) -> None:
    """区间加工到本地; 本地或 NAS 已有的日期跳过。"""
    i, n = (int(x) for x in shard.split("/"))
    have = set(B.local_days()) | {k[:-8] for k in B.nas_files() if k.endswith(".parquet")}
    days = [d for k, d in enumerate(B.al2_days(start, end)) if k % n == i and d not in have]
    click.echo(json.dumps(_build_many(days, f"range_{start}_{end}_{i}of{n}"), ensure_ascii=False))


@cli.command()
def update() -> None:
    """补到最新: 加工 al2_store 有而 NAS / 本地都没有的日期 → push → 核对。本地副本保留给下游, 用完再 prune。"""
    have = set(B.local_days()) | {k[:-8] for k in B.nas_files() if k.endswith(".parquet")}
    todo = [d for d in B.al2_days() if d not in have]
    click.echo(f"待加工 {len(todo)} 天: {todo[:5]}{' ...' if len(todo) > 5 else ''}")
    if todo:
        r = _build_many(todo, f"update_{time.strftime('%Y%m%d_%H%M%S')}")
        click.echo(json.dumps(r, ensure_ascii=False))
    _push_and_verify()


def _push_and_verify() -> None:
    if not any(B.LOCAL_DIR.glob("*.parquet")):
        click.echo("本地无待推送文件")
        return
    r = subprocess.run([sys.executable, str(UGREEN_NAS), "push", str(B.LOCAL_DIR), B.NAS_POOL_REL], cwd=PROJECT_ROOT)
    if r.returncode != 0:
        raise click.ClickException(f"push 失败 (退出码 {r.returncode})")
    v = _verify(_local_names())
    click.echo(json.dumps({k: (len(x) if isinstance(x, list) else x) for k, x in v.items()}, ensure_ascii=False))
    bad = v["missing_on_nas"] + v["size_mismatch"] + v["md5_mismatch"]
    if bad:
        raise click.ClickException(f"NAS 与本地不一致 {len(bad)} 个: {bad[:5]}")


@cli.command()
def push() -> None:
    """本地 → NAS (rsync daemon, 增量) + 逐文件大小核对 + 抽样 md5。"""
    _push_and_verify()


@cli.command()
@click.argument("start")
@click.argument("end")
def pull(start: str, end: str) -> None:
    """按日期从 NAS 下载到本地 (parquet + qc.json); 本地已有的跳过。"""
    nas = B.nas_files()
    have = set(B.local_days())
    days = sorted(k[:-8] for k in nas if k.endswith(".parquet") and start <= k[:-8] <= end and k[:-8] not in have)
    for d in days:
        for name in (f"{d}.parquet", f"{d}.qc.json"):
            if name in nas:
                B.pull_file(name)
    click.echo(f"下载 {len(days)} 天 ({start} ~ {end})")


@cli.command()
@click.option("--dry-run", is_flag=True)
@click.option("--sample-md5", default=10, help="抽样比 md5 的文件数")
def prune(dry_run: bool, sample_md5: int) -> None:
    """删除已在 NAS 且大小一致的本地副本 (抽样 md5 全过才删; 说明文档 README.md 保留)。"""
    names = _local_names()
    v = _verify(names, sample_md5=sample_md5)
    if v["md5_mismatch"]:
        raise click.ClickException(f"抽样 md5 不一致, 一个都不删: {v['md5_mismatch'][:5]}")
    click.echo(f"可删 {len(v['matched'])} / 本地 {len(names)}; NAS 缺 {len(v['missing_on_nas'])}, 大小不符 {len(v['size_mismatch'])}")
    if dry_run:
        return
    for n in v["matched"]:
        (B.LOCAL_DIR / n).unlink()
    click.echo(f"已删除本地 {len(v['matched'])} 个文件")


@cli.command()
def status() -> None:
    """水位: al2_store 可加工日 / NAS 已有 / 本地已有。"""
    al2 = B.al2_days()
    nas = sorted(k[:-8] for k in B.nas_files() if k.endswith(".parquet"))
    loc = B.local_days()
    pending = sorted(set(al2) - set(nas))
    click.echo(json.dumps({
        "al2_store": {"days": len(al2), "first": al2[0] if al2 else None, "last": al2[-1] if al2 else None},
        "nas": {"days": len(nas), "first": nas[0] if nas else None, "last": nas[-1] if nas else None},
        "local": {"days": len(loc), "first": loc[0] if loc else None, "last": loc[-1] if loc else None},
        "pending_on_nas": {"days": len(pending), "head": pending[:5]},
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    cli()
