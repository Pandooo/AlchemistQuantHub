#!/usr/bin/env python3
"""build_intraday_30m_matrix.py — r4 intraday 30 分钟 K 序列 matrix 构建器 (CP-5b, 逐月低内存).

从 ricequant 1m raw (cn_cs_quote_1m) 聚合每日 8 根 30 分钟 K, 落 8 slot x 6 字段 = 48 个 OTV matrix:
    ricequant_cn_cs_quote_30m_{open,high,low,close,avgprice,amount}_slot{0..7}

★ 两阶段逐月策略 (避免一次性载入 2-4GB 年文件 / 16GB 全量长表):
    Phase1 (agg)    : 逐 (年,月) predicate-pushdown 读取 (~1 月 ≈ 1.7GB 峰值) -> aggregate_30m
                      -> 写月度中间产物 .data/cache/panyue_xlstm_r4_intraday30m_monthly/{YYYYMM}.parquet (可断点续)
    Phase2 (matrix) : 逐 slot 读回各月中间 -> OTVHandler pivot -> 写 48 matrix + .md
    Phase3 (clean)  : 删除月度中间产物

供 factor_r4.py intraday 240 步组装 (30 天 x 8 slot); 对齐原作者 ABCM_Minute. 价格÷前日close/换手÷市值 在组装端做.
★ provisional: standard 前须迁移到 data/pipeline/sources/internal/.

用法:
    build_intraday_30m_matrix.py all --years 2005-2026     # 全流程 (agg->matrix->clean)
    build_intraday_30m_matrix.py agg --years 2005-2026     # 仅逐月聚合 (可分批/续跑)
    build_intraday_30m_matrix.py matrix                    # 仅拼 matrix (读已有月度中间)
    build_intraday_30m_matrix.py clean                     # 删月度中间
    build_intraday_30m_matrix.py --selftest                # 合成数据单测聚合, 不读 raw
"""
from __future__ import annotations

import argparse
import gc
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

RAW_DIR = ROOT / ".data" / "raw" / "ricequant" / "cn_cs_quote_1m"
MATRIX_DIR = ROOT / ".data" / "matrix"
MONTHLY_DIR = ROOT / ".data" / "cache" / "panyue_xlstm_r4_intraday30m_monthly"

MATRIX_PREFIX = "ricequant_cn_cs_quote_30m_"
SLOT_FIELDS = ("open", "high", "low", "close", "avgprice", "amount")
N_SLOTS = 8
READ_COLS = ["secu_code", "datetime", "open", "high", "low", "close", "volume", "total_turnover"]

# slot 边界: (lo_exclusive, hi_inclusive) of hhmm = hour*100+minute (bar END time)
_SLOT_BOUNDS = [
    (930, 1000), (1000, 1030), (1030, 1100), (1100, 1130),
    (1300, 1330), (1330, 1400), (1400, 1430), (1430, 1500),
]


def _assign_slot(hhmm: pd.Series) -> pd.Series:
    slot = pd.Series(-1, index=hhmm.index, dtype=np.int8)
    for s, (lo, hi) in enumerate(_SLOT_BOUNDS):
        slot = slot.mask((hhmm > lo) & (hhmm <= hi), s)
    return slot


def aggregate_30m(df: pd.DataFrame) -> pd.DataFrame:
    """1m bars -> long-form (secu_code, date, slot, open/high/low/close/avgprice/amount). 可单测."""
    df = df.copy()
    df["date"] = df["datetime"].dt.normalize()
    hhmm = df["datetime"].dt.hour * 100 + df["datetime"].dt.minute
    df["slot"] = _assign_slot(hhmm)
    df = df[df["slot"] >= 0]
    if df.empty:
        return pd.DataFrame(columns=["secu_code", "date", "slot", *SLOT_FIELDS])
    df.sort_values(["secu_code", "date", "slot", "datetime"], inplace=True)
    gk = ["secu_code", "date", "slot"]
    agg = df.groupby(gk, sort=False).agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"),
        close=("close", "last"), _vol=("volume", "sum"), amount=("total_turnover", "sum"),
    ).reset_index()
    with np.errstate(divide="ignore", invalid="ignore"):
        agg["avgprice"] = np.where(agg["_vol"] > 0, agg["amount"] / agg["_vol"], agg["close"])
    return agg[["secu_code", "date", "slot", *SLOT_FIELDS]]


# ── Phase1: 逐月聚合 ────────────────────────────────────────────────────────
def _month_bounds(year: int, month: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    lo = pd.Timestamp(year=year, month=month, day=1)
    hi = pd.Timestamp(year=year + (month == 12), month=(month % 12) + 1, day=1)
    return lo, hi


def _read_month(year: int, month: int) -> pd.DataFrame:
    path = RAW_DIR / f"{year}.parquet"
    if not path.exists():
        return pd.DataFrame()
    lo, hi = _month_bounds(year, month)
    df = pd.read_parquet(path, columns=READ_COLS,
                         filters=[("datetime", ">=", lo), ("datetime", "<", hi)])
    return df[df["volume"] > 0] if not df.empty else df


def cmd_agg(args) -> int:
    MONTHLY_DIR.mkdir(parents=True, exist_ok=True)
    y0, y1 = map(int, args.years.split("-"))
    months = [(y, m) for y in range(y0, y1 + 1) for m in range(1, 13)]
    print(f"=== Phase1 逐月聚合: {y0}-{y1} ({len(months)} 月) -> {MONTHLY_DIR} ===", flush=True)
    t_all = time.time()
    for y, m in months:
        out = MONTHLY_DIR / f"{y}{m:02d}.parquet"
        if out.exists() and not args.force:
            continue
        t0 = time.time()
        df = _read_month(y, m)
        if df.empty:
            continue
        agg = aggregate_30m(df)
        del df; gc.collect()
        if agg.empty:
            continue
        agg.to_parquet(out, index=False)
        print(f"  {y}{m:02d}: {len(agg):,} 行 {agg['secu_code'].nunique()} 只 "
              f"{agg['date'].nunique()} 日 {time.time()-t0:.1f}s", flush=True)
        del agg; gc.collect()
    print(f"=== Phase1 完成 {time.time()-t_all:.0f}s ===", flush=True)
    return 0


# ── Phase2: 逐 slot 拼 matrix ───────────────────────────────────────────────
def cmd_matrix(args) -> int:
    from quant_core.data.adapter.form_handlers.otv_handler import OTVHandler
    from quant_core.data.adapter.md_generator import (
        AlternativeRefs, Limits, MatrixMd, RawUsage, SourceInfo,
    )
    files = sorted(MONTHLY_DIR.glob("*.parquet"))
    if not files:
        print(f"无月度中间产物于 {MONTHLY_DIR}; 先跑 agg", flush=True)
        return 1
    handler = OTVHandler()
    today = datetime.now(UTC).date().isoformat()
    print(f"=== Phase2 拼 matrix: {len(files)} 月 -> {N_SLOTS*len(SLOT_FIELDS)} matrix ===", flush=True)
    t_all = time.time()

    for slot in range(N_SLOTS):
        # 逐 slot 读回所有月该 slot 的长表 (峰值 ~一 slot 全量 ≈ 1.9GB)
        cols = ["date", "secu_code", "slot", *SLOT_FIELDS]
        parts = []
        for f in files:
            d = pd.read_parquet(f, columns=cols)
            d = d[d["slot"] == slot]
            if not d.empty:
                parts.append(d.drop(columns="slot"))
        if not parts:
            continue
        slot_df = pd.concat(parts, ignore_index=True)
        del parts; gc.collect()
        tmin = pd.to_datetime(slot_df["date"]).min().strftime("%Y-%m-%d")
        tmax = pd.to_datetime(slot_df["date"]).max().strftime("%Y-%m-%d")
        lo, hi = _SLOT_BOUNDS[slot]
        for field in SLOT_FIELDS:
            matrix_name = f"{MATRIX_PREFIX}{field}_slot{slot}"
            sub = slot_df[["date", "secu_code", field]].dropna(subset=[field])
            if sub.empty:
                continue
            spec = {"date_col": "date", "ann_date_col": "date", "biz_date_col": "date",
                    "symbol_col": "secu_code", "field": field}
            mx = handler.fit(sub, spec)
            handler.validate(mx)
            handler.write(mx, matrix_name, MATRIX_DIR)
            md = MatrixMd(
                matrix_name=matrix_name,
                source_info=SourceInfo(
                    matrix_source="ricequant.cn_cs_quote_1m (1分钟行情逐月聚合为30分钟K)",
                    transform_desc=f"OTV dual index (ann==biz=date); 1m -> 30min slot{slot} ({lo}-{hi}) -> {field}",
                    matrix_class="factor", owner_code="XLSTM_R4_INTRADAY_30M",
                    rebuild_hint="python factor/panyue/xlstm_factorvae_multifreq/exploration/build_intraday_30m_matrix.py all",
                    derivation={"open": "first(open) of 30min slot", "high": "max(high)", "low": "min(low)",
                                "close": "last(close)", "avgprice": "sum(amount)/sum(volume)",
                                "amount": "sum(total_turnover)"}.get(field, field),
                    initialized_at=today, updated_at=today, initialized_by="agent",
                    version="v1", update_reason="初始化 (r4 intraday 30min 逐月聚合 provisional)"),
                raw_usage=RawUsage(
                    raw_path=".data/raw/ricequant/cn_cs_quote_1m",
                    raw_fields=READ_COLS,
                    extract_snippet=f"groupby(secu_code,date,slot{slot}) -> {field}; r4 CP-5b intraday 240步"),
                limits=Limits(
                    scope="A 股全市场", time_range=f"{tmin} - {tmax}",
                    adjusted="不复权 (组装端 ÷前日close 消量纲)", frequency="1d (每日 1 个 slot 值)",
                    known_limitations=[
                        "provisional_matrix_builder: standard 前须迁移到 data/pipeline/sources/internal/",
                        "8 slot x 6 字段 = 48 matrix; factor_r4 组装 240 步 (30天x8slot)",
                        "停牌日 volume=0 已过滤; 半日/异常交易日 slot 可能缺"]),
                alternatives=AlternativeRefs())
            md.validate_complete()
            (MATRIX_DIR / f"{matrix_name}.md").write_text(md.render(), encoding="utf-8")
            print(f"  slot{slot} {field}: shape={mx.shape}", flush=True)
        del slot_df; gc.collect()

    try:
        from quant_core.data.matrix.sync import post_matrix_operation
        post_matrix_operation(MATRIX_DIR, layer="matrix")
        print("  post_matrix_operation 完成", flush=True)
    except Exception as e:
        print(f"  [WARN] post_matrix_operation 失败: {e}", flush=True)
    print(f"=== Phase2 完成 {time.time()-t_all:.0f}s ===", flush=True)
    return 0


def cmd_clean(args) -> int:
    import shutil
    if MONTHLY_DIR.exists():
        n = len(list(MONTHLY_DIR.glob("*.parquet")))
        shutil.rmtree(MONTHLY_DIR)
        print(f"已删月度中间产物 {n} 个 -> {MONTHLY_DIR}")
    return 0


def cmd_all(args) -> int:
    rc = cmd_agg(args)
    if rc:
        return rc
    rc = cmd_matrix(args)
    if rc:
        return rc
    return cmd_clean(args)


def _selftest() -> int:
    ts = pd.date_range("2026-01-05 09:31:00", "2026-01-05 11:30:00", freq="1min")
    ts = ts.append(pd.date_range("2026-01-05 13:01:00", "2026-01-05 15:00:00", freq="1min"))
    n = len(ts)
    df = pd.DataFrame({
        "secu_code": ["000001.XSHE"] * n, "datetime": ts,
        "open": np.arange(n, dtype=float) + 10, "high": np.arange(n, dtype=float) + 11,
        "low": np.arange(n, dtype=float) + 9, "close": np.arange(n, dtype=float) + 10.5,
        "volume": np.ones(n) * 100, "total_turnover": np.ones(n) * 1000})
    out = aggregate_30m(df)
    assert len(out) == N_SLOTS and set(out["slot"]) == set(range(8)), out["slot"].tolist()
    s0 = out[out.slot == 0].iloc[0]
    assert abs(s0["open"] - 10.0) < 1e-6 and abs(s0["close"] - 39.5) < 1e-6 and abs(s0["high"] - 40.0) < 1e-6
    assert abs(s0["amount"] - 30000) < 1e-6 and abs(s0["avgprice"] - 10.0) < 1e-6
    print(f"[selftest] PASS — 8 slot, slot0 open={s0['open']} close={s0['close']} high={s0['high']} "
          f"amount={s0['amount']} avgprice={s0['avgprice']}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--selftest", action="store_true")
    sub = p.add_subparsers(dest="command")
    for name, fn in (("agg", cmd_agg), ("matrix", cmd_matrix), ("clean", cmd_clean), ("all", cmd_all)):
        sp = sub.add_parser(name)
        sp.add_argument("--years", default="2005-2026")
        sp.add_argument("--force", action="store_true", help="覆盖已存在月度中间")
        sp.set_defaults(func=fn)
    args = p.parse_args()
    if args.selftest:
        return _selftest()
    if not getattr(args, "func", None):
        p.print_help()
        return 1
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
