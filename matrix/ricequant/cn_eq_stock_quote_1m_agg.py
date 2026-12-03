"""ricequant cn_cs_quote_1m 分钟行情日频聚合 matrix (source_normalized, class-base)。

产出:
- ricequant_cn_eq_stock_quote_1m_vol30min (xlstm_factorvae_multifreq r4 feat9
  开盘后半小时量消费, SPEC §5.1);
- ricequant_cn_cs_quote_30m_{high,open,low,close,amount,avgprice}_slot{0..7}
  (ABCM intraday 30m 路, 6 字段 × 8 固定交易时钟槽)。

考证源: 研究期一次性建库 (2026-06-27, xlstm r4 数据合约), 源脚本未留存; 本类按
``.data/matrix/ricequant_cn_eq_stock_quote_1m_vol30min.md`` §1/§2 + 状态库
matrix_contract 草稿 ``auto_ricequant_cn_eq_stock_quote_1m_vol30min`` (fields_spec:
date/secu_code/vol30, ann==biz=date) 记载配方重建:

- vol30 = sum(volume) over 开盘后半小时 bar (datetime.time in (09:30, 10:00],
  即 09:31-10:00 首 30 根, RQ 1m bar 打点为区间末) per (date, secu_code);
- volume>0 过滤 (停牌/无成交 bar; 与现存产物一致 — 全零窗口日不落 0 值 cell);
- OTVHandler.fit (ann==biz=date, float32) + normalize_columns (raw secu_code 已是
  Wind 格式, 幂等)。

装载决策 (与通用 ``ctx.load_raw`` 全目录 concat 的显式偏差, 参照 derived/
mamba_factorvae.py 先例): 1m raw ~51GB 年分块, 单帧 concat 不可行 — build 内按
年文件逐月 predicate-pushdown 读 3 列 (secu_code/datetime/volume), 月内聚合后仅
保留日级长表 (聚合无跨日依赖, 分块不改值)。dependencies 声明 raw 目录整体依赖。
ABCM 48 路构建可用 ``AQH_MATRIX_BUILD_WORKERS`` 在 Linux/ECS 按年度开进程；缺省
为 1，worker 只返回年度内存 frame，父进程统一汇总并由 MatrixRunner 单点落盘。

parity 结论 (2026-07-02, 同当前 raw): 全量重建需扫全部 1m raw (小时级) 未做全量,
parity 级别 SAMPLED — 抽样窗口 2009 / 2010 / 2024 三个全年按本类逻辑重建, 与现存
生产 matrix 同窗口切片逐字节一致 (assert_frame_equal check_exact; 索引/列集完全
一致, 列取窗口内有值符号)。
注意: 现存产物为 2009-2026 年窗一次性构建 (raw 2005-2008 分区 2026-06-19 已回补,
建库时未纳入); 本类按全量铁律扫 raw 全水位, 重建将把起点前移至 2005-01-04,
2009+ 重叠段数值不变 (聚合无跨日依赖)。
"""

from __future__ import annotations

import gc
import multiprocessing as mp
import os
from collections.abc import Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

_RAW_1M = ".data/raw/ricequant/cn_cs_quote_1m"
_READ_COLS = ("secu_code", "datetime", "volume")
_QUOTE_30M_READ_COLS = (
    "secu_code",
    "datetime",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "total_turnover",
)
_QUOTE_30M_FIELDS = ("high", "open", "low", "close", "amount", "avgprice")
_MATRIX_BUILD_WORKERS_ENV = "AQH_MATRIX_BUILD_WORKERS"


def _month_bounds(year: int, month: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    lo = pd.Timestamp(year=year, month=month, day=1)
    hi = pd.Timestamp(year=year + (month == 12), month=(month % 12) + 1, day=1)
    return lo, hi


def _vol30_from_year_file(path: Path) -> pd.DataFrame:
    """一个年度 1m 分区 → (date, secu_code, vol30) 日级长表 (逐月读控内存)。

    口径: volume>0 过滤后取 bar 末时刻 hhmm ∈ (930, 1000] 的 30 根 bar,
    groupby (date, secu_code) sum(volume)。月分块仅为内存控制, 聚合以日为粒度,
    不跨月/跨日, 分块不改值。
    """
    year = int(path.stem)
    parts: list[pd.DataFrame] = []
    for month in range(1, 13):
        lo, hi = _month_bounds(year, month)
        df = pd.read_parquet(
            path,
            columns=list(_READ_COLS),
            filters=[("datetime", ">=", lo), ("datetime", "<", hi)],
        )
        if df.empty:
            continue
        df = df[df["volume"] > 0]
        hhmm = df["datetime"].dt.hour * 100 + df["datetime"].dt.minute
        df = df[(hhmm > 930) & (hhmm <= 1000)]
        if df.empty:
            continue
        df["date"] = df["datetime"].dt.normalize()
        agg = df.groupby(["date", "secu_code"], sort=False)["volume"].sum().reset_index(name="vol30")
        parts.append(agg)
        del df
    gc.collect()
    if not parts:
        return pd.DataFrame(columns=["date", "secu_code", "vol30"])
    return pd.concat(parts, ignore_index=True)


class Quote1mVol30minMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_quote_1m_vol30min"
    source = "ricequant"
    author = "panyue"
    matrix_source = "RiceQuant cn_cs_quote_1m 分钟行情"
    transform_desc = "每日开盘后半小时(09:31-10:00 首30bar) sum(volume); ann==biz=date"
    derivation = "vol30 = sum(volume) for datetime.time in (09:30,10:00] per (date,secu_code)"
    scope = "A股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "停牌日/窗口内无成交 bar 的 (date, symbol) 为 NaN (volume>0 过滤, 不落 0 值)",
        "现存产物为 2009-2026 年窗一次性构建; class 全量重建按 raw 全水位覆盖 "
        "(2005 起, 2026-06-19 回补后), 2009+ 重叠段数值不变",
        "半日/异常交易日窗口 bar 可能不足 30 根 (按实际 bar 求和)",
    )
    dependencies = (
        MatrixDependency(
            ref=_RAW_1M,
            ref_type="raw",
            fields=_READ_COLS,
        ),
    )

    def build(self, ctx):
        raw_dir = ctx.project_root / self.dependencies[0].ref
        year_files = sorted(p for p in raw_dir.glob("*.parquet") if p.stem.isdigit())
        if not year_files:
            raise FileNotFoundError(f"1m raw 目录无年度 parquet: {raw_dir}")
        parts = [part for path in year_files if not (part := _vol30_from_year_file(path)).empty]
        if not parts:
            raise ValueError(f"1m raw 全部年份为空: {raw_dir}")
        long = pd.concat(parts, ignore_index=True)
        del parts
        gc.collect()
        fitted = OTVHandler().fit(
            long,
            {
                "date_col": "date",
                "ann_date_col": "date",
                "biz_date_col": "date",
                "symbol_col": "secu_code",
                "field": "vol30",
            },
        )
        return normalize_columns(fitted, parse_asset_cat(self.matrix_name))


def _aggregate_quote_30m(df: pd.DataFrame) -> pd.DataFrame:
    """1m bar 长表 -> 固定时钟 8 slot 的 OHLC/amount/avgprice 长表。

    RiceQuant 1m bar 以区间末时刻打点，所以 slot 严格使用右闭区间:
    ``(09:30,10:00]`` ... ``(14:30,15:00]``。不预过滤 ``volume=0``，
    以保留停牌/零成交 bar 中仍有定义的 OHLC；仅 avgprice 在 slot
    成交量为 0 时为 NaN。
    """
    columns = ["date", "secu_code", "slot", *_QUOTE_30M_FIELDS]
    if df.empty:
        return pd.DataFrame(columns=columns)

    missing = sorted(set(_QUOTE_30M_READ_COLS) - set(df.columns))
    if missing:
        raise ValueError(f"cn_cs_quote_1m 缺 30m 聚合字段: {missing}")

    work = df.loc[:, list(_QUOTE_30M_READ_COLS)].copy()
    work["datetime"] = pd.to_datetime(work["datetime"])
    hour = work["datetime"].dt.hour.to_numpy()
    minute = work["datetime"].dt.minute.to_numpy()
    minute_of_day = hour * 60 + minute

    # 上午盘分别从 09:30 / 13:00 起算，与午间时段完全隔离。
    morning = (minute_of_day > 9 * 60 + 30) & (minute_of_day <= 11 * 60 + 30)
    afternoon = (minute_of_day > 13 * 60) & (minute_of_day <= 15 * 60)
    valid = morning | afternoon
    if not valid.any():
        return pd.DataFrame(columns=columns)

    work = work.loc[valid].copy()
    minute_valid = minute_of_day[valid]
    slots = np.empty(len(work), dtype=np.int8)
    morning_valid = minute_valid <= 11 * 60 + 30
    slots[morning_valid] = ((minute_valid[morning_valid] - (9 * 60 + 30) - 1) // 30).astype(np.int8)
    slots[~morning_valid] = (4 + (minute_valid[~morning_valid] - 13 * 60 - 1) // 30).astype(np.int8)
    work["slot"] = slots
    work["date"] = work["datetime"].dt.normalize()
    work.sort_values(["date", "secu_code", "datetime"], inplace=True)

    keys = ["date", "secu_code", "slot"]
    grouped = work.groupby(keys, sort=False, observed=True)
    ohlc = grouped.agg(
        high=("high", "max"),
        open=("open", "first"),
        low=("low", "min"),
        close=("close", "last"),
    )
    sums = grouped[["total_turnover", "volume"]].sum(min_count=1).rename(
        columns={"total_turnover": "amount", "volume": "_volume"}
    )
    out = ohlc.join(sums).reset_index()
    amount = out["amount"].to_numpy(dtype=np.float64, copy=False)
    volume = out["_volume"].to_numpy(dtype=np.float64, copy=False)
    avgprice = np.full(len(out), np.nan, dtype=np.float64)
    np.divide(amount, volume, out=avgprice, where=volume != 0)
    out["avgprice"] = avgprice
    return out.loc[:, columns]


def _quote30m_from_year_file(path: Path, since: pd.Timestamp | None = None) -> pd.DataFrame:
    """1 个年度分区 -> 8 slot 日频长表，逐月 predicate-pushdown 控内存。

    ``since`` (增量水位): 只读水位所在月及之后的月份。聚合以日为粒度、无跨日依赖,
    跳过更早的月份不改变 >= since 各日的值; 落盘阶段本就只写 >= since 的日文件。
    """
    year = int(path.stem)
    parts: list[pd.DataFrame] = []
    for month in range(1, 13):
        if since is not None and (year, month) < (since.year, since.month):
            continue
        lo, hi = _month_bounds(year, month)
        raw = pd.read_parquet(
            path,
            columns=list(_QUOTE_30M_READ_COLS),
            filters=[("datetime", ">=", lo), ("datetime", "<", hi)],
        )
        if raw.empty:
            continue
        part = _aggregate_quote_30m(raw)
        if not part.empty:
            parts.append(part)
        del raw
    gc.collect()
    if not parts:
        return pd.DataFrame(columns=["date", "secu_code", "slot", *_QUOTE_30M_FIELDS])
    return pd.concat(parts, ignore_index=True)


def _matrix_build_workers() -> int:
    """读取年度构建进程数；缺省串行，非法值直接失败而不静默降级。"""
    raw = os.environ.get(_MATRIX_BUILD_WORKERS_ENV, "1").strip()
    try:
        workers = int(raw)
    except ValueError as exc:
        raise ValueError(f"{_MATRIX_BUILD_WORKERS_ENV} 必须是正整数，收到 {raw!r}") from exc
    if workers < 1:
        raise ValueError(f"{_MATRIX_BUILD_WORKERS_ENV} 必须是正整数，收到 {raw!r}")
    return workers


def _quote30m_year_frames(
    path: Path,
    output_specs: tuple[tuple[str, str, int], ...],
    since: pd.Timestamp | None = None,
) -> dict[str, pd.DataFrame]:
    """单年度 raw 聚合并转为年度宽表；只返回内存对象，不写 matrix。"""
    long = _quote30m_from_year_file(path, since)
    if long.empty:
        return {}

    handler = OTVHandler()
    frames: dict[str, pd.DataFrame] = {}
    for matrix_name, field, slot in output_specs:
        sub = long.loc[
            long["slot"].eq(slot),
            ["date", "secu_code", field],
        ].dropna(subset=[field])
        if sub.empty:
            continue
        fitted = handler.fit(
            sub,
            {
                "date_col": "date",
                "ann_date_col": "date",
                "biz_date_col": "date",
                "symbol_col": "secu_code",
                "field": field,
            },
        )
        frames[matrix_name] = normalize_columns(fitted, parse_asset_cat(matrix_name))
    del long
    gc.collect()
    return frames


def _iter_quote30m_year_frames(
    paths: Sequence[Path],
    output_specs: tuple[tuple[str, str, int], ...],
    workers: int,
    since: pd.Timestamp | None = None,
) -> Iterator[tuple[Path, dict[str, pd.DataFrame]]]:
    """有界年度并行聚合；父进程逐年接收，最终仍是唯一汇总/写入者。"""
    if workers == 1:
        for path in paths:
            yield path, _quote30m_year_frames(path, output_specs, since)
        return

    try:
        process_context = mp.get_context("fork")
    except ValueError as exc:  # pragma: no cover - ECS/Linux 必有 fork
        raise RuntimeError(
            f"{_MATRIX_BUILD_WORKERS_ENV}>1 需要支持 fork 的 Linux/Unix 运行时"
        ) from exc

    max_workers = min(workers, len(paths))
    path_iter = iter(paths)
    with ProcessPoolExecutor(max_workers=max_workers, mp_context=process_context) as executor:
        pending: dict[Future[dict[str, pd.DataFrame]], Path] = {}
        for _ in range(max_workers):
            path = next(path_iter, None)
            if path is None:
                break
            pending[executor.submit(_quote30m_year_frames, path, output_specs, since)] = path

        while pending:
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in sorted(done, key=lambda item: pending[item].name):
                path = pending.pop(future)
                try:
                    frames = future.result()
                except Exception as exc:
                    for remaining in pending:
                        remaining.cancel()
                    raise RuntimeError(f"30m 年度聚合失败: {path}") from exc
                yield path, frames

                next_path = next(path_iter, None)
                if next_path is not None:
                    pending[executor.submit(_quote30m_year_frames, next_path, output_specs, since)] = next_path


def _quote30m_output(
    matrix_name: str,
    field: str,
    slot: int,
    derivation: str,
) -> MatrixOutput:
    """ABCM 30m 单字段/单 slot 的声明式产出。"""
    return MatrixOutput(
        matrix_name=matrix_name,
        fields_spec={"field": field, "slot": slot},
        md_overrides={
            "transform_desc": (
                f"cn_cs_quote_1m 按固定交易时钟聚合 30m slot{slot} -> {field}; OTV dual index (ann==biz=date)"
            ),
            "derivation": derivation,
            "raw_path": _RAW_1M,
            "extract_snippet": f"fixed-clock 30m slot{slot}; field={field}",
        },
    )


class Quote1m30mSlotsMatrix(BaseMatrix):
    """ABCM intraday 的 6 字段 × 8 固定 30m slot，一次扫描多产出。"""

    matrix_name = "ricequant_cn_cs_quote_30m_high_slot0"
    source = "ricequant"
    author = "panyue"
    matrix_source = "RiceQuant cn_cs_quote_1m 分钟行情"
    transform_desc = "1m bar 按 A 股固定交易时钟聚合为 8 个右闭 30m slot"
    derivation = "slot0 high = max(high) for datetime in (09:30,10:00]"
    scope = "A股全市场"
    adjusted = "不复权"
    frequency = "1d (8×30m fixed-clock slots)"
    known_limitations = (
        "2010-2025 为历史 1m 包转译段，存在分钟 bar 边界分钱级残差",
        "2005/2006/2008 存在少量 RiceQuant 供应商 1m 空返回，对应 slot 为缺失",
        "半日/异常交易日按实际落在固定时钟区间的 bar 聚合，不用行号重分桶",
        "不预过滤 volume=0：OHLC 保留 raw bar 语义，amount 可为 0，avgprice 仅在 slot sum(volume)=0 时为 NaN",
    )
    dependencies = (
        MatrixDependency(
            ref=_RAW_1M,
            ref_type="raw",
            fields=_QUOTE_30M_READ_COLS,
        ),
    )

    # 必须显式内联 48 个字面量产出：AST 分派/契约投影依赖产出名。
    outputs = (
        _quote30m_output("ricequant_cn_cs_quote_30m_high_slot0", "high", 0, "max(high) in (09:30,10:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_high_slot1", "high", 1, "max(high) in (10:00,10:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_high_slot2", "high", 2, "max(high) in (10:30,11:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_high_slot3", "high", 3, "max(high) in (11:00,11:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_high_slot4", "high", 4, "max(high) in (13:00,13:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_high_slot5", "high", 5, "max(high) in (13:30,14:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_high_slot6", "high", 6, "max(high) in (14:00,14:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_high_slot7", "high", 7, "max(high) in (14:30,15:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_open_slot0", "open", 0, "first(open) in (09:30,10:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_open_slot1", "open", 1, "first(open) in (10:00,10:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_open_slot2", "open", 2, "first(open) in (10:30,11:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_open_slot3", "open", 3, "first(open) in (11:00,11:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_open_slot4", "open", 4, "first(open) in (13:00,13:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_open_slot5", "open", 5, "first(open) in (13:30,14:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_open_slot6", "open", 6, "first(open) in (14:00,14:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_open_slot7", "open", 7, "first(open) in (14:30,15:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_low_slot0", "low", 0, "min(low) in (09:30,10:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_low_slot1", "low", 1, "min(low) in (10:00,10:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_low_slot2", "low", 2, "min(low) in (10:30,11:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_low_slot3", "low", 3, "min(low) in (11:00,11:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_low_slot4", "low", 4, "min(low) in (13:00,13:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_low_slot5", "low", 5, "min(low) in (13:30,14:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_low_slot6", "low", 6, "min(low) in (14:00,14:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_low_slot7", "low", 7, "min(low) in (14:30,15:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_close_slot0", "close", 0, "last(close) in (09:30,10:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_close_slot1", "close", 1, "last(close) in (10:00,10:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_close_slot2", "close", 2, "last(close) in (10:30,11:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_close_slot3", "close", 3, "last(close) in (11:00,11:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_close_slot4", "close", 4, "last(close) in (13:00,13:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_close_slot5", "close", 5, "last(close) in (13:30,14:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_close_slot6", "close", 6, "last(close) in (14:00,14:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_close_slot7", "close", 7, "last(close) in (14:30,15:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_amount_slot0", "amount", 0, "sum(total_turnover) in (09:30,10:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_amount_slot1", "amount", 1, "sum(total_turnover) in (10:00,10:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_amount_slot2", "amount", 2, "sum(total_turnover) in (10:30,11:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_amount_slot3", "amount", 3, "sum(total_turnover) in (11:00,11:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_amount_slot4", "amount", 4, "sum(total_turnover) in (13:00,13:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_amount_slot5", "amount", 5, "sum(total_turnover) in (13:30,14:00]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_amount_slot6", "amount", 6, "sum(total_turnover) in (14:00,14:30]"),
        _quote30m_output("ricequant_cn_cs_quote_30m_amount_slot7", "amount", 7, "sum(total_turnover) in (14:30,15:00]"),
        _quote30m_output(
            "ricequant_cn_cs_quote_30m_avgprice_slot0",
            "avgprice",
            0,
            "sum(total_turnover)/sum(volume) in (09:30,10:00]",
        ),
        _quote30m_output(
            "ricequant_cn_cs_quote_30m_avgprice_slot1",
            "avgprice",
            1,
            "sum(total_turnover)/sum(volume) in (10:00,10:30]",
        ),
        _quote30m_output(
            "ricequant_cn_cs_quote_30m_avgprice_slot2",
            "avgprice",
            2,
            "sum(total_turnover)/sum(volume) in (10:30,11:00]",
        ),
        _quote30m_output(
            "ricequant_cn_cs_quote_30m_avgprice_slot3",
            "avgprice",
            3,
            "sum(total_turnover)/sum(volume) in (11:00,11:30]",
        ),
        _quote30m_output(
            "ricequant_cn_cs_quote_30m_avgprice_slot4",
            "avgprice",
            4,
            "sum(total_turnover)/sum(volume) in (13:00,13:30]",
        ),
        _quote30m_output(
            "ricequant_cn_cs_quote_30m_avgprice_slot5",
            "avgprice",
            5,
            "sum(total_turnover)/sum(volume) in (13:30,14:00]",
        ),
        _quote30m_output(
            "ricequant_cn_cs_quote_30m_avgprice_slot6",
            "avgprice",
            6,
            "sum(total_turnover)/sum(volume) in (14:00,14:30]",
        ),
        _quote30m_output(
            "ricequant_cn_cs_quote_30m_avgprice_slot7",
            "avgprice",
            7,
            "sum(total_turnover)/sum(volume) in (14:30,15:00]",
        ),
    )

    def build(self, ctx):
        raw_dir = ctx.project_root / self.dependencies[0].ref
        year_files = sorted(p for p in raw_dir.glob("*.parquet") if p.stem.isdigit())
        if not year_files:
            raise FileNotFoundError(f"1m raw 目录无年度 parquet: {raw_dir}")

        # 增量 (ctx.since 非 None): 只扫水位所在年份及之后的年度分区、年内只读水位所在月起的月份。
        # 聚合无跨日依赖, 与全量扫描后只落 >= since 日文件的结果逐值相同, 省掉对历史 20 余年 raw 的重扫。
        since = pd.Timestamp(ctx.since) if getattr(ctx, "since", None) is not None else None
        if since is not None:
            year_files = [p for p in year_files if int(p.stem) >= since.year]
            if not year_files:
                raise FileNotFoundError(f"1m raw 无 {since.year} 年及之后的年度 parquet: {raw_dir}")

        workers = _matrix_build_workers()
        output_specs = tuple(
            (
                output.matrix_name,
                str(output.fields_spec["field"]),
                int(output.fields_spec["slot"]),
            )
            for output in self.outputs
        )

        # 每个 worker 同时只持有一个年度 raw/聚合结果；父进程逐年接收年度宽表，
        # 并作为唯一汇总者返回 48 个 frame。MatrixRunner 落盘仍只有父进程一处。
        handler = OTVHandler()
        yearly: dict[str, list[pd.DataFrame]] = {output.matrix_name: [] for output in self.outputs}
        for _, year_frames in _iter_quote30m_year_frames(year_files, output_specs, workers, since):
            for name, frame in year_frames.items():
                yearly[name].append(frame)
            del year_frames

        missing_outputs = [name for name, parts in yearly.items() if not parts]
        if missing_outputs:
            raise ValueError(f"30m 聚合存在全水位空产出: {missing_outputs}")

        frames: dict[str, pd.DataFrame] = {}
        output_names = [output.matrix_name for output in self.outputs]
        for name in output_names:
            parts = yearly.pop(name)
            frame = pd.concat(parts, axis=0).sort_index()
            handler.validate(frame)
            frames[name] = frame

        # 48 个槽/字段使用共同 date×symbol 轴。仅 reindex 暴露真实缺失为 NaN，
        # 绝不前填/补零；逐 frame 原地替换，避免同时保留两套完整值面板。
        common_index = frames[output_names[0]].index
        common_columns = frames[output_names[0]].columns
        for name in output_names[1:]:
            common_index = common_index.union(frames[name].index, sort=False)
            common_columns = common_columns.union(frames[name].columns, sort=False)
        common_index = common_index.sort_values()
        common_columns = common_columns.sort_values()

        for name in output_names:
            frame = frames[name]
            if not frame.index.equals(common_index) or not frame.columns.equals(common_columns):
                frame = frame.reindex(index=common_index, columns=common_columns)
            handler.validate(frame)
            frames[name] = frame
        return frames
