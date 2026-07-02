"""ricequant cn_cs_quote_1m 分钟行情日频聚合 matrix (source_normalized, class-base)。

产出: ricequant_cn_eq_stock_quote_1m_vol30min (xlstm_factorvae_multifreq r4 feat9
开盘后半小时量消费, SPEC §5.1)。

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
from pathlib import Path

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

_RAW_1M = ".data/raw/ricequant/cn_cs_quote_1m"
_READ_COLS = ("secu_code", "datetime", "volume")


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
        agg = (
            df.groupby(["date", "secu_code"], sort=False)["volume"]
            .sum()
            .reset_index(name="vol30")
        )
        parts.append(agg)
        del df
    gc.collect()
    if not parts:
        return pd.DataFrame(columns=["date", "secu_code", "vol30"])
    return pd.concat(parts, ignore_index=True)


class Quote1mVol30minMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_quote_1m_vol30min"
    matrix_class = "source_normalized"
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
