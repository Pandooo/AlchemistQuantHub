"""level2 撤单对管线 CLI。

用法::

    python -m data.pipeline.sources.ugreen.l2_cancel_pair.cli build 20220104
    python -m data.pipeline.sources.ugreen.l2_cancel_pair.cli build 20220104 --dry-run
    python -m data.pipeline.sources.ugreen.l2_cancel_pair.cli range 20220104 20221230
    python -m data.pipeline.sources.ugreen.l2_cancel_pair.cli status
    python -m data.pipeline.sources.ugreen.l2_cancel_pair.cli verify 20260302 --symbol 000001.SZ

`build` / `range` 会先确认绿联 NAS 在线 (断链时明确失败, 而不是静默读到空目录)。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import click

PROJECT_ROOT = Path(__file__).resolve().parents[5]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

RAW_UGREEN = PROJECT_ROOT / ".data" / "raw" / "ugreen"
RAW_LEVEL2 = PROJECT_ROOT / ".data" / "raw" / "level2_xianyu"


def _ensure_nas() -> None:
    sys.path.insert(0, str(PROJECT_ROOT / "agent" / "skills" / "data" / "ugreen" / "scripts"))
    from ugreen_nas import ensure_connected

    ok, msg = ensure_connected()
    if not ok:
        raise click.ClickException(f"绿联 NAS 不可用: {msg}")


def archive_path(date: str) -> Path:
    """定位某交易日的 level2 归档 (兼容两套月目录命名)。"""
    y, m = date[:4], date[4:6]
    for md in (m, y + m):
        p = RAW_LEVEL2 / y / md / f"{date}.7z"
        if p.exists():
            return p
    # 错名目录兜底 (如 2026/260202)
    ydir = RAW_LEVEL2 / y
    if ydir.is_dir():
        for sub in ydir.iterdir():
            p = sub / f"{date}.7z"
            if p.exists():
                return p
    raise click.ClickException(f"未找到 {date} 的 level2 归档 (查过 {RAW_LEVEL2/y})")


def trading_days(start: str, end: str) -> list[str]:
    """归档里 [start, end] 之间实际存在的交易日。"""
    days: list[str] = []
    for y in range(int(start[:4]), int(end[:4]) + 1):
        ydir = RAW_LEVEL2 / str(y)
        if not ydir.is_dir():
            continue
        for sub in sorted(ydir.iterdir()):
            if not sub.is_dir():
                continue
            for f in sorted(sub.glob("*.7z")):
                d = f.stem
                if len(d) == 8 and d.isdigit() and start <= d <= end:
                    days.append(d)
    return sorted(set(days))


@click.group()
def cli() -> None:
    """level2 逐笔撤单对加工管线"""


@cli.command()
@click.argument("date")
@click.option("--workers", default=6, show_default=True, help="解析 worker 进程数")
@click.option("--local-dir", default=None, help="归档本地暂存目录")
@click.option("--universe", default="a_share_etf", show_default=True,
              type=click.Choice(["a_share", "a_share_etf", "all"]))
@click.option("--dry-run", is_flag=True, help="只算不落盘")
@click.option("--force", is_flag=True, help="已存在也重算")
@click.option("--orders", is_flag=True,
              help="产出订单对 (每笔委托一行) 而非撤单对, 落 order_pair 数据集")
def build(date: str, workers: int, local_dir: str | None, universe: str,
          dry_run: bool, force: bool, orders: bool) -> None:
    """加工单个交易日。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.daily import build_day
    from data.pipeline.sources.ugreen.l2_cancel_pair.writer import DATASET_ORDER, DATASET_PAIR

    _ensure_nas()
    out = RAW_UGREEN / (DATASET_ORDER if orders else DATASET_PAIR) / f"{date}.parquet"
    if out.exists() and not force and not dry_run:
        click.echo(f"{date} 已存在, 跳过 (--force 可重算)")
        return
    ldir = Path(local_dir) if local_dir else (PROJECT_ROOT / ".data" / "tmp" / "l2_archive")
    qc = build_day(date, archive_path(date), RAW_UGREEN, workers=workers,
                   universe=universe, dry_run=dry_run, local_dir=ldir,
                   full_orders=orders)
    click.echo(json.dumps(qc, ensure_ascii=False, indent=2))


@cli.command(name="range")
@click.argument("start")
@click.argument("end")
@click.option("--workers", default=6, show_default=True)
@click.option("--universe", default="a_share_etf", show_default=True,
              type=click.Choice(["a_share", "a_share_etf", "all"]))
@click.option("--force", is_flag=True)
@click.option("--local-dir", default=None, help="归档本地暂存目录 (默认 .data/tmp/l2_archive)")
@click.option("--max-consecutive-failures", default=3, show_default=True,
              help="连续失败达到此数即中止 (掉线时继续跑没有意义)")
@click.option("--orders", is_flag=True,
              help="产出订单对 (每笔委托一行) 而非撤单对, 落 order_pair 数据集")
def range_cmd(start: str, end: str, workers: int, universe: str, force: bool,
              local_dir: str | None, max_consecutive_failures: int,
              orders: bool = False) -> None:
    """按交易日区间批量加工。

    读 NAS 只发生在「把归档顺序拷到本地」这一步 —— 同一时刻只有一条拷贝流,
    下一天的拷贝与当天的本地计算重叠 (预取)。解析并行全部发生在本地。

    长跑保护: 每天开跑前复检 NAS 在线; 单日失败进汇总而不是只打一行 stderr;
    连续失败达阈值即中止 (掉线后继续跑只会静默刷完剩余几百天); 结束时有失败则非零退出。
    """
    from data.pipeline.sources.ugreen.l2_cancel_pair.daily import Prefetcher, build_day
    from data.pipeline.sources.ugreen.l2_cancel_pair.writer import (DATASET_ORDER,
                                                                     DATASET_PAIR, sweep_tmp)

    _ensure_nas()
    swept = sweep_tmp(RAW_UGREEN)
    if swept:
        click.echo(f"清理上次残留的 .tmp: {swept} 个")

    ldir = Path(local_dir) if local_dir else (PROJECT_ROOT / ".data" / "tmp" / "l2_archive")
    days = trading_days(start, end)
    ds = DATASET_ORDER if orders else DATASET_PAIR
    todo = [d for d in days
            if force or not (RAW_UGREEN / ds / f"{d}.parquet").exists()]
    click.echo(f"区间内交易日 {len(days)}, 待加工 {len(todo)}, 本地暂存 {ldir}")
    if not todo:
        return

    run_log = PROJECT_ROOT / "logs" / "runs" / (
        f"l2_{'order' if orders else 'cancel'}_pair_{start}_{end}.jsonl")
    run_log.parent.mkdir(parents=True, exist_ok=True)

    pf = Prefetcher(ldir)
    ok, failed, consecutive = [], [], 0
    t0 = time.time()
    for i, d in enumerate(todo, 1):
        try:
            _ensure_nas()          # 在线时 0.09s; 掉线时立刻暴露, 不再静默跳过
            src = archive_path(d)
            local = pf.take(d)
            if i < len(todo):      # 预取下一天, 与本日计算重叠
                try:
                    pf.start(todo[i], archive_path(todo[i]))
                except Exception:  # noqa: BLE001
                    pass
            qc = build_day(d, src, RAW_UGREEN, workers=workers, universe=universe,
                           local_dir=ldir, local_archive=local, full_orders=orders)
            ok.append(d)
            consecutive = 0
            warn = ""
            if qc.get("data_quality_warning"):
                tags = ",".join(qc["data_quality_warning"])
                warn = f"  ⚠ {tags}"
                if "order_stream_gap" in tags:
                    warn += f" 缺口{qc['cancel_unmatched_ratio']:.2%}"
                if qc.get("error_symbols"):
                    warn += f" 错误标的{qc['error_symbols']}"
            eta = (time.time() - t0) / i * (len(todo) - i)
            # 逐笔表的行数键随模式变 (order_pairs / cancel_pairs) —— 固定读一个会在
            # 另一模式下抛 KeyError, 而异常发生在 build_day 之后, parquet 早已落盘:
            # 结果是数据好好的却被整天记成 failed, 还会触发连续失败熔断。
            rk = "order_pairs" if orders else "cancel_pairs"
            click.echo(f"[{i}/{len(todo)}] {d} {'订单对' if orders else '撤单对'}={qc[rk]:,} "
                       f"标的={qc['symbols']} 拷贝={qc['fetch_s']}s 总={qc['elapsed_s']}s"
                       f"  ETA {eta/3600:.1f}h{warn}")
            _append_jsonl(run_log, {"date": d, "status": "ok",
                                    rk: qc[rk],
                                    "symbols": qc["symbols"],
                                    "elapsed_s": qc["elapsed_s"],
                                    "fetch_s": qc["fetch_s"],
                                    "warning": qc.get("data_quality_warning")})
        except Exception as exc:                              # noqa: BLE001
            failed.append((d, f"{type(exc).__name__}: {exc}"))
            consecutive += 1
            click.echo(f"[{i}/{len(todo)}] {d} 失败: {type(exc).__name__}: {exc}", err=True)
            _append_jsonl(run_log, {"date": d, "status": "failed",
                                    "error": f"{type(exc).__name__}: {exc}"})
            if consecutive >= max_consecutive_failures:
                click.echo(f"\n连续 {consecutive} 天失败, 中止 (剩余 {len(todo)-i} 天未跑)。"
                           f"\n多半是 NAS 掉线或磁盘写满 —— 修好后重跑同一条命令即可续。", err=True)
                break

    click.echo(f"\n=== 汇总 === 成功 {len(ok)} / 失败 {len(failed)} / "
               f"未跑 {len(todo)-len(ok)-len(failed)}  用时 {(time.time()-t0)/3600:.1f}h")
    if failed:
        click.echo("失败日期:", err=True)
        for d, e in failed[:20]:
            click.echo(f"  {d}  {e}", err=True)
        click.echo(f"完整记录: {run_log}", err=True)
        sys.exit(1)
    click.echo(f"运行记录: {run_log}")


def _append_jsonl(path: Path, row: dict) -> None:
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


@cli.command()
@click.argument("date")
@click.option("--n", default=40, show_default=True, help="分层抽样标的数")
@click.option("--universe", default="a_share_etf", show_default=True,
              type=click.Choice(["a_share", "a_share_etf", "all"]))
def verify(date: str, n: int, universe: str) -> None:
    """用十档行情快照校验重建盘口的最优价 (分层抽样)。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.verify import (
        sample_symbols, summarize, verify_symbols)

    _ensure_nas()
    arc = archive_path(date)
    syms = sample_symbols(arc, n, universe)
    click.echo(f"抽样 {len(syms)} 只, 开始校验 …")
    rows = verify_symbols(arc, date, syms)
    click.echo(json.dumps(summarize(rows), ensure_ascii=False, indent=2))


@cli.command()
@click.argument("start")
@click.argument("end")
@click.option("--out-root", default=None, help="输出根目录 (默认与 raw 同根, 即 NAS derived/)")
def intsec(start: str, end: str, out_root: str | None) -> None:
    """从撤单配对明细聚合整数秒计数表 (全部 + 买/卖方向拆分), 逐日覆盖写。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.intsec import build_intsec_range

    _ensure_nas()
    days = trading_days(start, end)
    click.echo(f"整数秒计数聚合: {start}~{end}, 候选 {len(days)} 天 (以撤单配对文件存在为准)")
    rows = build_intsec_range(days, raw_root=RAW_UGREEN, out_root=Path(out_root) if out_root else None, log=click.echo)
    done = [r for r in rows if r["order_count_missing"] == 0]
    click.echo(f"完成 {len(rows)} 天; 分母缺失的天数 {len(rows) - len(done)}")


@cli.command()
@click.argument("start")
@click.argument("end")
@click.option("--out-root", default=None, help="输出根目录 (默认与 raw 同根, 即 NAS derived/)")
def sessrhythm(start: str, end: str, out_root: str | None) -> None:
    """时段 × 节拍交叉表: 集合竞价明细 + 开盘/盘中/尾盘各节拍族计数, 逐日覆盖写。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.sessrhythm import build_range

    _ensure_nas()
    days = trading_days(start, end)
    click.echo(f"时段×节拍聚合: {start}~{end}, 候选 {len(days)} 天 (以撤单配对文件存在为准)")
    rows = build_range(days, raw_root=RAW_UGREEN, out_root=Path(out_root) if out_root else None, log=click.echo)
    click.echo(f"完成 {len(rows)} 天")


@cli.command()
@click.argument("start")
@click.argument("end")
@click.option("--out-root", default=None, help="输出根目录 (默认与 raw 同根, 即 NAS derived/)")
@click.option("--force", is_flag=True, help="已存在也重算 (默认跳过已有日期, 便于断点续跑)")
@click.option("--raw-root", default=None, help="配对表所在根目录 (默认 .data/raw/ugreen 即 NAS; 本机 rsync 副本用 .data/raw/derived)")
def sessband(start: str, end: str, out_root: str | None, force: bool, raw_root: str | None) -> None:
    """时段 × 体量 × 节拍 三维交叉表 (4 时段 × 5 体量档 × 16 指标 + 集合竞价价内), 逐日写。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.sessband import build_range

    rr = Path(raw_root) if raw_root else RAW_UGREEN
    if rr == RAW_UGREEN:
        _ensure_nas()
    days = trading_days(start, end)
    click.echo(f"时段×体量×节拍聚合: {start}~{end}, 候选 {len(days)} 天 (以撤单配对文件存在为准), 读 {rr}")
    rows = build_range(days, raw_root=rr, out_root=Path(out_root) if out_root else None,
                       skip_existing=not force, log=click.echo)
    click.echo(f"完成 {len(rows)} 天")


@cli.command(name="sessband-money")
@click.argument("start")
@click.argument("end")
@click.option("--out-root", default=None, help="输出根目录 (默认与 raw 同根, 即 NAS derived/)")
@click.option("--force", is_flag=True, help="已存在也重算")
@click.option("--raw-root", default=None, help="配对表所在根目录 (默认 .data/raw/ugreen 即 NAS; 本机 rsync 副本用 .data/raw/derived)")
def sessband_money(start: str, end: str, out_root: str | None, force: bool, raw_root: str | None) -> None:
    """时段 × 体量 × 节拍 的金额口径 (被撤订单的委托金额 / 撤单前已成交金额 / 已成交笔数), 逐日写。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.sessband import build_money_range

    rr = Path(raw_root) if raw_root else RAW_UGREEN
    if rr == RAW_UGREEN:
        _ensure_nas()
    days = trading_days(start, end)
    click.echo(f"时段×体量×节拍 金额口径: {start}~{end}, 候选 {len(days)} 天, 读 {rr}")
    rows = build_money_range(days, raw_root=rr, out_root=Path(out_root) if out_root else None,
                             skip_existing=not force, log=click.echo)
    click.echo(f"完成 {len(rows)} 天")


@cli.command()
@click.argument("start")
@click.argument("end")
@click.option("--out-root", default=None, help="输出根目录 (默认与 raw 同根)")
@click.option("--force", is_flag=True, help="已存在也重算")
@click.option("--raw-root", default=None, help="配对表所在根目录 (本机 rsync 副本用 .data/raw/derived)")
def vwdir(start: str, end: str, out_root: str | None, force: bool, raw_root: str | None) -> None:
    """撤单 方向 x 时段 x 体量(4/50/100万) x |VWAP距离| 交叉表, 逐日写 (依赖 cn_eq_stock_vwap_1m)。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.vwdir import build_range as build_vd
    from data.pipeline.sources.ugreen.l2_cancel_pair.intsec import PAIR_DATASET

    rr = Path(raw_root) if raw_root else RAW_UGREEN
    if rr == RAW_UGREEN:
        _ensure_nas()
    lo, hi = start.replace("-", ""), end.replace("-", "")
    days = sorted(f.stem for f in (rr / PAIR_DATASET).glob("*.parquet")
                  if len(f.stem) == 8 and f.stem.isdigit() and lo <= f.stem <= hi)
    click.echo(f"方向 x 时段 x 体量 x VWAP距离: {start}~{end}, 配对表里有 {len(days)} 天, 读 {rr}")
    rows = build_vd(days, raw_root=rr, out_root=Path(out_root) if out_root else None,
                    skip_existing=not force, log=click.echo)
    click.echo(f"完成 {len(rows)} 天")


@cli.command("vwdir-roll")
@click.argument("start")
@click.argument("end")
@click.option("--out-root", default=None, help="vwdir / vwap_1m 所在根目录 (默认与 raw 同根)")
@click.option("--raw-root", default=None, help="配对表所在根目录 (本机 rsync 副本用 .data/raw/derived)")
@click.option("--shard", default="0/1", help="按日期轮转分片 i/n, 多进程各跑一片 (单进程峰值内存约 7.4 GB, 24 GB 机器开 2 片)")
def vwdir_roll(start: str, end: str, out_root: str | None, raw_root: str | None, shard: str) -> None:
    """vwdir 原地扩列: 追加滚动 15 分钟 VWAP 距离族 (1920 列), 原列不动, 已扩的日子跳过。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.vwdir import extend_rolling_range
    from data.pipeline.sources.ugreen.l2_cancel_pair.intsec import PAIR_DATASET

    rr = Path(raw_root) if raw_root else RAW_UGREEN
    if rr == RAW_UGREEN:
        _ensure_nas()
    i, n = (int(x) for x in shard.split("/"))
    lo, hi = start.replace("-", ""), end.replace("-", "")
    days = sorted(f.stem for f in (rr / PAIR_DATASET).glob("*.parquet")
                  if len(f.stem) == 8 and f.stem.isdigit() and lo <= f.stem <= hi)[i::n]
    click.echo(f"vwdir 扩列 (滚动 15 分钟 VWAP): {start}~{end}, 分片 {shard} 共 {len(days)} 天, 读 {rr}")
    rows = extend_rolling_range(days, raw_root=rr, out_root=Path(out_root) if out_root else None, log=click.echo)
    click.echo(f"完成 {len(rows)} 天")


@cli.command("vwdir-mkvx")
@click.argument("start")
@click.argument("end")
@click.option("--out-root", default=None, help="vwdir / vwap_1m 所在根目录 (默认与 raw 同根)")
@click.option("--raw-root", default=None, help="配对表所在根目录 (本机 rsync 副本用 .data/raw/derived)")
@click.option("--shard", default="0/1", help="按日期轮转分片 i/n, 多进程各跑一片")
def vwdir_mkvx(start: str, end: str, out_root: str | None, raw_root: str | None, shard: str) -> None:
    """vwdir 原地扩列: 追加大单 (≥100 万) 贴市 × 近 5 分钟涨跌族 (128 列, 研究 SPEC E26), 原列不动, 已扩的日子跳过。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.vwdir import extend_mkvx_range
    from data.pipeline.sources.ugreen.l2_cancel_pair.intsec import PAIR_DATASET

    rr = Path(raw_root) if raw_root else RAW_UGREEN
    if rr == RAW_UGREEN:
        _ensure_nas()
    i, n = (int(x) for x in shard.split("/"))
    lo, hi = start.replace("-", ""), end.replace("-", "")
    days = sorted(f.stem for f in (rr / PAIR_DATASET).glob("*.parquet")
                  if len(f.stem) == 8 and f.stem.isdigit() and lo <= f.stem <= hi)[i::n]
    click.echo(f"vwdir 扩列 (大单 贴市 × 近 5 分钟涨跌): {start}~{end}, 分片 {shard} 共 {len(days)} 天, 读 {rr}")
    rows = extend_mkvx_range(days, raw_root=rr, out_root=Path(out_root) if out_root else None, log=click.echo)
    click.echo(f"完成 {len(rows)} 天")


@cli.command("vwdir-mk")
@click.argument("start")
@click.argument("end")
@click.option("--out-root", default=None, help="vwdir / vwap_1m 所在根目录 (默认与 raw 同根)")
@click.option("--raw-root", default=None, help="配对表所在根目录 (本机 rsync 副本用 .data/raw/derived)")
@click.option("--shard", default="0/1", help="按日期轮转分片 i/n, 多进程各跑一片")
def vwdir_mk(start: str, end: str, out_root: str | None, raw_root: str | None, shard: str) -> None:
    """vwdir 原地扩列: 追加小单 贴市 × 近 5 分钟涨跌族 (128 列, 研究 SPEC E25), 原列不动, 已扩的日子跳过。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.vwdir import extend_mk_range
    from data.pipeline.sources.ugreen.l2_cancel_pair.intsec import PAIR_DATASET

    rr = Path(raw_root) if raw_root else RAW_UGREEN
    if rr == RAW_UGREEN:
        _ensure_nas()
    i, n = (int(x) for x in shard.split("/"))
    lo, hi = start.replace("-", ""), end.replace("-", "")
    days = sorted(f.stem for f in (rr / PAIR_DATASET).glob("*.parquet")
                  if len(f.stem) == 8 and f.stem.isdigit() and lo <= f.stem <= hi)[i::n]
    click.echo(f"vwdir 扩列 (贴市 × 近 5 分钟涨跌): {start}~{end}, 分片 {shard} 共 {len(days)} 天, 读 {rr}")
    rows = extend_mk_range(days, raw_root=rr, out_root=Path(out_root) if out_root else None, log=click.echo)
    click.echo(f"完成 {len(rows)} 天")


@cli.command()
@click.argument("start")
@click.argument("end")
@click.option("--out-root", default=None, help="输出根目录 (默认与 raw 同根)")
@click.option("--force", is_flag=True, help="已存在也重算")
@click.option("--raw-root", default=None, help="配对表所在根目录 (本机 rsync 副本用 .data/raw/derived)")
def vwapband(start: str, end: str, out_root: str | None, force: bool, raw_root: str | None) -> None:
    """撤单价相对日内 VWAP 的偏离分档 x 时段 x 体量, 逐日写 (依赖 cn_eq_stock_vwap_1m 已建)。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.vwapband import build_range as build_vb
    from data.pipeline.sources.ugreen.l2_cancel_pair.intsec import PAIR_DATASET

    rr = Path(raw_root) if raw_root else RAW_UGREEN
    if rr == RAW_UGREEN:
        _ensure_nas()
    lo, hi = start.replace("-", ""), end.replace("-", "")
    days = sorted(f.stem for f in (rr / PAIR_DATASET).glob("*.parquet")
                  if len(f.stem) == 8 and f.stem.isdigit() and lo <= f.stem <= hi)
    click.echo(f"撤单 x VWAP 偏离分档: {start}~{end}, 配对表里有 {len(days)} 天, 读 {rr}")
    rows = build_vb(days, raw_root=rr, out_root=Path(out_root) if out_root else None,
                    skip_existing=not force, log=click.echo)
    click.echo(f"完成 {len(rows)} 天")


@cli.command()
@click.argument("start")
@click.argument("end")
@click.option("--out-root", default=None, help="输出根目录 (默认与 raw 同根, 即 NAS derived/)")
@click.option("--force", is_flag=True, help="已存在也重算 (默认跳过已有日期, 便于断点续跑)")
@click.option("--raw-root", default=None, help="配对表所在根目录 (默认 .data/raw/ugreen 即 NAS; 本机 rsync 副本用 .data/raw/derived)")
def survival(start: str, end: str, out_root: str | None, force: bool, raw_root: str | None) -> None:
    """撤单存活时长分档 (<1s / 1-10s / 10-30s / 30-60s / 1-10min / 10-30min / >=30min) x 时段 x 体量, 逐日写。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.survival import build_range as build_survival
    from data.pipeline.sources.ugreen.l2_cancel_pair.intsec import PAIR_DATASET

    rr = Path(raw_root) if raw_root else RAW_UGREEN
    if rr == RAW_UGREEN:
        _ensure_nas()
    lo, hi = start.replace("-", ""), end.replace("-", "")
    days = sorted(f.stem for f in (rr / PAIR_DATASET).glob("*.parquet")
                  if len(f.stem) == 8 and f.stem.isdigit() and lo <= f.stem <= hi)
    click.echo(f"存活时长分档聚合: {start}~{end}, 配对表里有 {len(days)} 天, 读 {rr}")
    rows = build_survival(days, raw_root=rr, out_root=Path(out_root) if out_root else None,
                          skip_existing=not force, log=click.echo)
    click.echo(f"完成 {len(rows)} 天")


@cli.command()
@click.argument("start")
@click.argument("end")
@click.option("--out-root", default=None, help="输出根目录 (默认与 raw 同根, 即 NAS derived/)")
@click.option("--force", is_flag=True, help="已存在也重算 (默认跳过已有日期, 便于断点续跑)")
@click.option("--raw-root", default=None, help="配对表所在根目录 (默认 .data/raw/ugreen 即 NAS; 本机 rsync 副本用 .data/raw/derived)")
def norhythm(start: str, end: str, out_root: str | None, force: bool, raw_root: str | None) -> None:
    """节拍 vs 非节拍 (10 秒内, 节拍点 ±10 ms) x 时段 x 体量 的笔数与委托金额, 逐日写。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.norhythm import build_range as build_norhythm

    rr = Path(raw_root) if raw_root else RAW_UGREEN
    if rr == RAW_UGREEN:
        _ensure_nas()
    from data.pipeline.sources.ugreen.l2_cancel_pair.intsec import PAIR_DATASET
    lo, hi = start.replace("-", ""), end.replace("-", "")
    days = sorted(f.stem for f in (rr / PAIR_DATASET).glob("*.parquet")
                  if len(f.stem) == 8 and f.stem.isdigit() and lo <= f.stem <= hi)
    click.echo(f"节拍/非节拍聚合: {start}~{end}, 配对表里有 {len(days)} 天, 读 {rr}")
    rows = build_norhythm(days, raw_root=rr, out_root=Path(out_root) if out_root else None,
                          skip_existing=not force, log=click.echo)
    click.echo(f"完成 {len(rows)} 天")


@cli.command()
@click.argument("start")
@click.argument("end")
@click.option("--out-root", default=None, help="输出根目录 (默认与 raw 同根, 即 NAS derived/)")
@click.option("--force", is_flag=True, help="已存在也重算 (默认跳过已有日期, 便于断点续跑)")
@click.option("--raw-root", default=None, help="配对表所在根目录 (默认 .data/raw/ugreen 即 NAS; 本机 rsync 副本用 .data/raw/derived)")
def algomin(start: str, end: str, out_root: str | None, force: bool, raw_root: str | None) -> None:
    """撤单的算法节拍 (带容差整数秒) 与时间覆盖 (活跃分钟数), 逐日写。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.algomin import build_algomin_range

    rr = Path(raw_root) if raw_root else RAW_UGREEN
    if rr == RAW_UGREEN:
        _ensure_nas()
    days = trading_days(start, end)
    click.echo(f"算法节拍/时间覆盖聚合: {start}~{end}, 候选 {len(days)} 天 (以撤单配对文件存在为准), 读 {rr}")
    rows = build_algomin_range(days, raw_root=rr, out_root=Path(out_root) if out_root else None,
                               skip_existing=not force, log=click.echo)
    bad = [r for r in rows if r["zero_minutes_with_cancels"]]
    click.echo(f"完成 {len(rows)} 天" + (f"; ★ {len(bad)} 天有「有撤单却零活跃分钟」异常" if bad else ""))


@cli.command()
def status() -> None:
    """已加工日数与水位。"""
    from data.pipeline.sources.ugreen.l2_cancel_pair.writer import DATASET_DAILY, DATASET_PAIR

    for ds in (DATASET_PAIR, DATASET_DAILY):
        d = RAW_UGREEN / ds
        if not d.is_dir():
            click.echo(f"{ds}: 未建立")
            continue
        fs = sorted(f.stem for f in d.glob("*.parquet"))
        size = sum(f.stat().st_size for f in d.glob("*.parquet"))
        click.echo(f"{ds}: {len(fs)} 日  {size/1e9:.2f} GB"
                   + (f"  {fs[0]} ~ {fs[-1]}" if fs else ""))


if __name__ == "__main__":
    cli()
