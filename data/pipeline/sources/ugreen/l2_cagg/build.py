"""第一层 (c 聚合) 单日构建: 产出落本地 `.data/raw/derived/<数据集>/<yyyymmdd>.parquet` (用户 2026-11-22 裁定: 第一层放本地)。

每天的 7z 只从 NAS 读一次: 预取进程先整包拷到本地 (.data/tmp/l2c_stream/), 工作进程从本地副本依次解出 行情 / 逐笔委托 / 逐笔成交, 做完即删。

数据集:
- cn_eq_stock_l2c_snap_min / snap_auc / snap_day   快照类 (snap.py)
- cn_eq_stock_l2c_flow_min    股票 × 分钟 × 方向: 新增委托 / 撤单 / 主动成交 (flow.py)
- cn_eq_stock_l2c_ord_size    股票 × 粗时段 × 方向 × 委托金额档: 新增委托笔数 / 量 / 额 / 市价笔数
- cn_eq_stock_l2c_trd_pair    股票 × 粗时段 × 主动方 × 买方委托档 × 卖方委托档: 成交笔数 / 量 / 额
- cn_eq_stock_l2c_flow_day    股票 × 日: 开盘 (含 09:30 第一秒) / 收盘竞价量额、委托成交额分布、委托孤岛游程、全天委托 / 市价 / 撤单合计、委托金额矩;
                              第 3 版起加 前 1000 大 / 委托方向 1~10 阶滞后积 / 主动委托孤立跟随计数
- cn_eq_stock_l2c_trd_big     股票 × 粗时段 × 主动方 × 买方是否大单 × 卖方是否大单: 成交笔数 / 量 / 额 (第 3 版起; 大单 = 委托全天成交额 ≥ 同方向均值 + 1σ)
  ★ 不计入「是否已建完」(done) 的判定: 已建的旧天靠补列标记 (SCHEMA_MARK) 识别为待补, 由 `cli backfill` 重跑逐笔阶段补齐
"""
from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[5]
DERIVED = PROJECT_ROOT / ".data" / "raw" / "derived"
STREAM = PROJECT_ROOT / ".data" / "tmp" / "l2c_stream"
SNAP_SETS = {"snap_min": "cn_eq_stock_l2c_snap_min", "snap_auc": "cn_eq_stock_l2c_snap_auc", "snap_day": "cn_eq_stock_l2c_snap_day"}
FLOW_SETS = {"flow_min": "cn_eq_stock_l2c_flow_min", "ord_size": "cn_eq_stock_l2c_ord_size", "trd_pair": "cn_eq_stock_l2c_trd_pair",
             "flow_day": "cn_eq_stock_l2c_flow_day"}
ALL_SETS = {**SNAP_SETS, **FLOW_SETS}            # 判定「已建完」用
EXTRA_SETS = {"trd_big": "cn_eq_stock_l2c_trd_big",   # 逐笔阶段第 3 版起新增的表, 不参与已建完判定
              "snap_seg": "cn_eq_stock_l2c_snap_seg", "snap_px": "cn_eq_stock_l2c_snap_px",   # 快照阶段第 4 版起新增的表, 同上
              "snap_fft": "cn_eq_stock_l2c_snap_fft"}
OUT_SETS = {**ALL_SETS, **EXTRA_SETS}            # 全部产出 (落盘路径 / 状态统计)
AGG_SLOTS = 2          # 逐笔聚合 (峰值约 6 GB) 同时最多几个进程
MIN_MEM_LEVEL = 25     # kern.memorystatus_level 低于此值先等
MIN_FREE_GB = 80       # 本地剩余空间低于此值停


def out_path(key: str, date: str) -> Path:
    return DERIVED / OUT_SETS[key] / f"{date}.parquet"


def done(date: str, sets: dict = ALL_SETS) -> bool:
    return all(out_path(k, date).exists() for k in sets)


def snap_done(date: str) -> bool:
    return done(date, SNAP_SETS)


def snap_days(start: str = "20200101", end: str = "20991231") -> list[str]:
    """NAS 上存在 7z 归档的交易日 (文件名即日期)。"""
    from data.pipeline.sources.ugreen.l2_cagg.snap import roots

    out = set()
    for root in roots():   # 主归档 + 2026 续存归档 (重叠日去重)
        for y in sorted(root.glob("20[0-9][0-9]")):
            if not (start[:4] <= y.name <= end[:4]):
                continue
            for m in sorted(x for x in y.iterdir() if x.is_dir()):   # 月目录: 2022 起 yyyymm, 之前 mm
                # 只认 8 位日期名: 续存归档有重复拷贝 (20260701(1).7z / 20260707(1).7z), 同一天选哪份由 snap.archive 决定
                out |= {f.stem for f in m.glob("*.7z") if len(f.stem) == 8 and f.stem.isdigit() and start <= f.stem <= end}
    return sorted(out)


def local_arc(date: str) -> Path:
    return STREAM / f"{date}.7z"


def fetch(date: str) -> Path:
    """NAS 7z → 本地副本 (先写 .part 再改名); 已在 / 正被预取则等待。"""
    from data.pipeline.sources.ugreen.l2_cagg.snap import archive

    STREAM.mkdir(parents=True, exist_ok=True)
    dst, part = local_arc(date), STREAM / f"{date}.7z.part"
    t0 = time.time()
    while part.exists() and not dst.exists() and time.time() - t0 < 3600:
        time.sleep(5)
    if dst.exists():
        return dst
    src = archive(date)
    for attempt in range(3):
        try:
            subprocess.run(["cp", str(src), str(part)], check=True, timeout=3600)
            if part.stat().st_size != src.stat().st_size:
                raise OSError(f"拷贝不完整 {part.stat().st_size} != {src.stat().st_size}")
            part.replace(dst)
            return dst
        except Exception:  # noqa: BLE001
            part.unlink(missing_ok=True)
            if attempt == 2:
                raise
            time.sleep(30 * (attempt + 1))
    return dst


def mem_level() -> int:
    try:
        return int(subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True).stdout.strip())
    except Exception:  # noqa: BLE001
        return 100


@contextmanager
def agg_slot():
    """全机最多 AGG_SLOTS 个逐笔聚合同时跑 (文件锁)。"""
    STREAM.mkdir(parents=True, exist_ok=True)
    while True:
        for i in range(AGG_SLOTS):
            fh = open(STREAM / f".agg_slot_{i}", "w")
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                fh.close()
                continue
            try:
                while mem_level() < MIN_MEM_LEVEL:
                    time.sleep(15)
                yield i
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
                fh.close()
            return
        time.sleep(5)


def _snap_phase(date: str, arc: str) -> dict:
    from data.pipeline.sources.ugreen.l2_cagg import snap

    t = time.time()
    out = snap.build(date, arc=Path(arc))
    fix = out.pop("_fix", {})   # 快照累计量修复的股票数 (正常日为空)
    for k, df in out.items():
        p = out_path(k, date)
        p.parent.mkdir(parents=True, exist_ok=True)
        snap.write(df, p)
    return {"snap_s": round(time.time() - t, 1), **fix}


def _flow_phase(date: str, arc: str) -> dict:
    from data.pipeline.sources.ugreen.l2_cagg import flow, snap

    t = time.time()
    out = flow.build(Path(arc), date, STREAM / f"work_{date}", slot=agg_slot)
    rows = out.pop("_rows")
    for k, df in out.items():
        p = out_path(k, date)
        p.parent.mkdir(parents=True, exist_ok=True)
        snap.write(snap._f32(df, keep64=("v", "amt", "a", "a_tk", "a_oa", "a_open1s", "a_ca", "a_add_B", "a_add_S", "a_cxl_B", "a_cxl_S",
                                          "s1_B", "s1_S", "s2_B", "s2_S", "s3_B", "s3_S", "top500_B", "top500_S", "s1all_B", "s1all_S", "w2_B", "w2_S",
                                          "top1000_B", "top1000_S", "a_tk_bb", "a_tk_sb",
                                          "sec_av_l1", "sec_av_l2", "sec_av_l3", "sec_av_l4")), p)   # 对数矩算峰度要扣均值, 留双精度
    r = {"flow_s": round(time.time() - t, 1)}
    r.update({k: (int(v) if float(v).is_integer() else float(v)) for k, v in rows.iloc[0].items()})
    return r


def _in_child(fn, *args) -> dict:
    """在独立子进程里跑一个阶段 (阶段结束内存全部还给系统; 同进程连跑两阶段实测峰值 8.6 GB)。"""
    import multiprocessing as mp

    ctx = mp.get_context("spawn")
    with ctx.Pool(1) as pool:
        return pool.apply(fn, args)


# 列 append 标记: 第一层表后来加的列; 缺这些列的旧产出由 `cli backfill` 重跑对应阶段补齐 (只重写该阶段的表)。
# ★ 判定看「列在不在」不看值, 所以每次逐笔阶段加列都要把标记换成本次新增的某一列 (第 3 版: 委托方向一阶滞后积 osgn_p1)
# 快照阶段第 4 版 (2026-11-23, 通联 A 组字段): 日表版本列 snap_v (新字段都在新表里, 新表缺失不算待补, 故以日表列为标记)
# 逐笔阶段第 4 版 (2026-11-23 13:44, 大单分档表加长短两键 + 秒级平均单笔额对数矩) → 第 5 版 (同日, 孤立且单笔成交的主动委托数): 标记 aggr_iso1_B
SCHEMA_MARK = {"snap": ("snap_day", "snap_v"), "flow": ("flow_day", "aggr_iso1_B")}


def stale(date: str, phase: str) -> bool:
    import pyarrow.parquet as pq

    key, col = SCHEMA_MARK[phase]
    p = out_path(key, date)
    return p.exists() and col not in pq.ParquetFile(p).schema_arrow.names


def build_day(date: str, keep_arc: bool = False, force: tuple = ()) -> dict:
    if shutil.disk_usage(PROJECT_ROOT).free / 1e9 < MIN_FREE_GB:
        raise RuntimeError(f"本地剩余空间不足 {MIN_FREE_GB} GB")
    r = {"date": date}
    t0 = time.time()
    arc = fetch(date)
    r["fetch_s"] = round(time.time() - t0, 1)
    try:
        if not snap_done(date) or "snap" in force:
            r.update(_in_child(_snap_phase, date, str(arc)))
        if not done(date, FLOW_SETS) or "flow" in force:
            r.update(_in_child(_flow_phase, date, str(arc)))
    finally:
        if not keep_arc:
            arc.unlink(missing_ok=True)
    r["mb"] = round(sum(out_path(k, date).stat().st_size for k in OUT_SETS if out_path(k, date).exists()) / 1e6, 1)
    r["sec"] = round(time.time() - t0, 1)
    return r


def prefetch(days: list[str], ahead: int = 4) -> None:
    """按给定顺序提前把 7z 拷到本地, 本地最多囤 ahead 个; 已完成 / 已在本地 / 已被工作进程抢占的跳过。"""
    claims = PROJECT_ROOT / ".data" / "tmp" / "l2c_claims"
    for d in days:
        if done(d) or local_arc(d).exists() or (claims / f"day_{d}").exists():
            continue
        while len(list(STREAM.glob("*.7z"))) + len(list(STREAM.glob("*.7z.part"))) >= ahead:
            time.sleep(10)
        if done(d) or (claims / f"day_{d}").exists():
            continue
        from data.pipeline.sources.ugreen.l2_cagg.snap import RAW7Z

        while True:   # NAS 掉线时等它回来再拷, 不跳过当天 (否则整段日子都被跳过)
            try:
                if any(RAW7Z.iterdir()):
                    break
            except OSError:
                pass
            time.sleep(300)
        try:
            fetch(d)
        except Exception:  # noqa: BLE001
            continue
