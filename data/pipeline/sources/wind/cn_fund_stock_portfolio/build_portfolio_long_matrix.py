"""Build full long-form matrix for Wind mutual fund stock portfolio raw."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.adapter.catalog_builder import rebuild as rebuild_catalog
from quant_core.data.adapter.md_generator import (
    AlternativeRefs,
    Limits,
    MatrixMd,
    RawUsage,
    SourceInfo,
)


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "wind" / "cn_fund_stock_portfolio"
MATRIX_ROOT = ROOT / ".data" / "matrix"
MATRIX_NAME = "wind_cn_fund_stock_portfolio_ootv_long"

RAW_FIELDS = [
    "wind_code",
    "f_prt_enddate",
    "crncy_code",
    "s_info_stockwindcode",
    "f_prt_stkvalue",
    "f_prt_stkquantity",
    "f_prt_stkvaluetonav",
    "f_prt_posstkvalue",
    "f_prt_posstkquantity",
    "f_prt_posstktonav",
    "f_prt_passtkevalue",
    "f_prt_passtkquantity",
    "f_prt_passtktonav",
    "ann_date",
    "stock_per",
    "float_shr_per",
    "numb_np_os",
    "avrg_clsprice_npos",
]

NUMERIC_FIELDS = [
    "f_prt_stkvalue",
    "f_prt_stkquantity",
    "f_prt_stkvaluetonav",
    "f_prt_posstkvalue",
    "f_prt_posstkquantity",
    "f_prt_posstktonav",
    "f_prt_passtkevalue",
    "f_prt_passtkquantity",
    "f_prt_passtktonav",
    "stock_per",
    "float_shr_per",
    "numb_np_os",
    "avrg_clsprice_npos",
]


def _raw_paths() -> list[Path]:
    paths = [path for path in sorted(RAW_DIR.glob("*.parquet")) if path.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing parquet files: {RAW_DIR}")
    return paths


def _load_raw() -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in _raw_paths():
        part = pd.read_parquet(path, columns=RAW_FIELDS)
        if not part.empty:
            frames.append(part)
    if not frames:
        return pd.DataFrame(columns=RAW_FIELDS)

    df = pd.concat(frames, ignore_index=True)
    df["ann_date"] = pd.to_datetime(df["ann_date"], errors="coerce").dt.normalize()
    df["f_prt_enddate"] = pd.to_datetime(df["f_prt_enddate"], errors="coerce").dt.normalize()
    df["wind_code"] = df["wind_code"].astype(str).str.upper()
    df["s_info_stockwindcode"] = df["s_info_stockwindcode"].astype(str).str.upper()
    for field in NUMERIC_FIELDS:
        df[field] = pd.to_numeric(df[field], errors="coerce")
    df = df.dropna(subset=["ann_date", "f_prt_enddate", "wind_code", "s_info_stockwindcode"])
    return df.sort_values(["ann_date", "f_prt_enddate", "wind_code", "s_info_stockwindcode"])


def build_summary(raw: pd.DataFrame) -> dict[str, object]:
    if raw.empty:
        return {"rows": 0, "funds": 0, "stocks": 0, "ann_start": None, "ann_end": None}
    return {
        "rows": int(len(raw)),
        "funds": int(raw["wind_code"].nunique()),
        "stocks": int(raw["s_info_stockwindcode"].nunique()),
        "ann_start": str(raw["ann_date"].min().date()),
        "ann_end": str(raw["ann_date"].max().date()),
        "biz_start": str(raw["f_prt_enddate"].min().date()),
        "biz_end": str(raw["f_prt_enddate"].max().date()),
        "fields": list(RAW_FIELDS),
    }


def _matrix_md(today: str, summary: dict[str, object]) -> MatrixMd:
    return MatrixMd(
        matrix_name=MATRIX_NAME,
        source_info=SourceInfo(
            matrix_source="wind.cn_fund_stock_portfolio — ChinaMutualFundStockPortfolio",
            transform_desc=(
                "OOTV-long: all raw rows retained; index=MultiIndex("
                "ann_date=ann_date, biz_date=f_prt_enddate, fund_code=wind_code, "
                "stock_code=s_info_stockwindcode); columns keep Wind raw value fields"
            ),
            initialized_at=today,
            updated_at=today,
            initialized_by="agent",
            version="v1",
            update_reason="TEAM strict Wind fund holding raw-state matrix",
        ),
        raw_usage=RawUsage(
            raw_path=".data/raw/wind/cn_fund_stock_portfolio/",
            raw_fields=RAW_FIELDS,
            extract_snippet=(
                "read all yearly partitions; normalize ann_date/f_prt_enddate; "
                "set MultiIndex(ann_date,biz_date,fund_code,stock_code); no fund-type, "
                "duplicate-share, topN, threshold, or industry filtering"
            ),
        ),
        limits=Limits(
            scope="Wind 公募基金 x A 股股票全量持仓披露",
            time_range=f"{summary.get('biz_start')} - {summary.get('biz_end')}",
            adjusted="不复权",
            frequency="quarterly/semiannual disclosure OOTV-long",
            known_limitations=[
                "长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径",
                "ann_date 是 PIT 可见日, biz_date 是持仓报告期",
                "未披露股票不能在 matrix 层解释为 0；消费侧自行处理持仓缺失语义",
                "主动权益基金池、重复基金治理和显著调仓阈值均不在本基础 matrix 中实现",
            ],
        ),
        alternatives=AlternativeRefs(
            same_type_diff_source=[
                {
                    "path": ".data/matrix/gild_cn_fund_portfolio_detail_ootv_long.parquet",
                    "diff_desc": "Gild 基金持仓明细长表, 供应商口径和季度覆盖不同",
                },
            ],
            same_source_other=[
                {
                    "path": ".data/matrix/wind_cn_eq_stock_valinfo_1d_s_dq_mv.parquet",
                    "diff_desc": "Wind 股票估值总市值字段, 可用于 TEAM stock hotness 市值占比",
                },
            ],
        ),
    )


def write_matrix(raw: pd.DataFrame) -> Path:
    today = datetime.now(UTC).date().isoformat()
    summary = build_summary(raw)
    out = raw.copy()
    out = out.rename(
        columns={
            "f_prt_enddate": "biz_date",
            "wind_code": "fund_code",
            "s_info_stockwindcode": "stock_code",
        }
    )
    out.index = pd.MultiIndex.from_arrays(
        [
            out.pop("ann_date"),
            out.pop("biz_date"),
            out.pop("fund_code"),
            out.pop("stock_code"),
        ],
        names=["ann_date", "biz_date", "fund_code", "stock_code"],
    )
    out = out.sort_index()
    MATRIX_ROOT.mkdir(parents=True, exist_ok=True)
    path = MATRIX_ROOT / f"{MATRIX_NAME}.parquet"
    out.to_parquet(path)
    _matrix_md(today, summary).write(MATRIX_ROOT)
    rebuild_catalog(MATRIX_ROOT)
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    raw = _load_raw()
    for key, value in build_summary(raw).items():
        print(f"{key}: {value}")
    if args.dry_run:
        return
    print(f"wrote: {write_matrix(raw)}")


if __name__ == "__main__":
    main()
