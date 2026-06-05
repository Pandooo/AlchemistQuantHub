"""Build Wind matrix inputs required by legacy_single_factors_daily.

The script only converts already-landed Wind raw tables through MatrixBuilder.
It does not fetch raw data and does not combine supplier tables into factor
features. Factor-specific aggregation stays in the consumer layer.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterable

import pandas as pd

from quant_core.data.adapter.event_state import (
    build_event_state_snapshots,
    event_state_snapshots_to_otv,
)
from quant_core.data.matrix import MatrixBuilder


ROOT = Path(__file__).resolve().parents[4]
RAW_ROOT = ROOT / ".data" / "raw" / "wind"
MATRIX_ROOT = ROOT / ".data" / "matrix"

QUOTE_FIELDS = [
    "s_dq_preclose",
    "s_dq_open",
    "s_dq_high",
    "s_dq_low",
    "s_dq_close",
    "s_dq_change",
    "s_dq_pctchange",
    "s_dq_volume",
    "s_dq_amount",
]
WIND_INDUSTRY_QUOTE_FIELDS = [*QUOTE_FIELDS, "mv_total"]
WANDA_QUOTE_FIELDS = [*QUOTE_FIELDS, "mv_total"]
ALL_INDEX_CLOSE_MATRIX = "wind_cn_eq_index_1d_s_dq_close"
ALL_INDEX_CLOSE_SOURCES = [
    "cn_eq_index_mktinfo_1d",
    "cn_eq_index_wind_industries_mktinfo_1d",
]
STOCK_VALINFO_FIELDS = [
    "s_val_mv",
    "s_dq_mv",
    "s_val_pe_ttm",
    "s_val_pb_new",
    "s_price_div_dps",
    "net_incr_cash_cash_equ_ttm",
    "net_profit_parent_comp_ttm",
    "oper_rev_ttm",
    "tot_shr_today",
]
CONSENSUS_ROLLING_FIELDS = [
    "net_profit",
    "est_oper_revenue",
]
CONSENSUS_ROLLING_TYPES = [
    "YOY",
    "YOY2",
]
FININFO_IS_Q_FIELDS = [
    "net_profit_after_ded_nr_lp",
]
FININD_Q_FIELDS = [
    "s_qfa_deductedprofit",
]


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def _matrix_path(matrix_name: str) -> Path:
    return Path(MatrixBuilder(MATRIX_ROOT).route(matrix_name)["parquet_path"])


def _yearly_paths(raw_dir: Path) -> list[Path]:
    paths = [
        path
        for path in sorted(raw_dir.glob("*.parquet"))
        if path.stem.isdigit() and int(path.stem) <= datetime.now(UTC).year
    ]
    if not paths:
        raise FileNotFoundError(f"missing yearly parquet files: {raw_dir}")
    return paths


def _read_yearly(raw_dir: Path, columns: list[str]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in _yearly_paths(raw_dir):
        part = pd.read_parquet(path, columns=columns)
        if not part.empty:
            frames.append(part)
    if not frames:
        return pd.DataFrame(columns=columns)
    return pd.concat(frames, ignore_index=True)


def _normalize_quote(raw: pd.DataFrame, fields: Iterable[str]) -> pd.DataFrame:
    df = raw.copy()
    df["wind_code"] = df["wind_code"].astype(str).str.strip().str.upper()
    df["trade_dt"] = pd.to_datetime(df["trade_dt"], errors="coerce").dt.normalize()
    for field in fields:
        df[field] = pd.to_numeric(df[field], errors="coerce")
    return df.dropna(subset=["wind_code", "trade_dt"])


def _quote_meta(
    *,
    source_dataset: str,
    field: str,
    today: str,
    scope: str,
    reason: str,
    limitations: list[str],
) -> dict[str, object]:
    return {
        "matrix_source": f"wind.{source_dataset} — {field}",
        "transform_desc": f"OTV dual-index pivot trade_dt x wind_code -> {field}",
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": reason,
        "raw_path": f".data/raw/wind/{source_dataset}/",
        "raw_fields": ["wind_code", "trade_dt", field],
        "extract_snippet": f"read all yearly partitions <= current year; pivot field={field}",
        "scope": scope,
        "time_range": "",
        "adjusted": "不复权",
        "frequency": "1d",
        "known_limitations": limitations,
    }


def build_quote_matrices(
    *,
    source_dataset: str,
    matrix_prefix: str,
    fields: list[str],
    scope: str,
    reason: str,
    limitations: list[str],
    overwrite: bool,
    dry_run: bool,
) -> list[Path]:
    raw_dir = RAW_ROOT / source_dataset
    columns = ["wind_code", "trade_dt", *fields]
    raw = _normalize_quote(_read_yearly(raw_dir, columns), fields)
    summary = {
        "dataset": source_dataset,
        "rows": int(len(raw)),
        "codes": int(raw["wind_code"].nunique()) if len(raw) else 0,
        "start": str(raw["trade_dt"].min().date()) if len(raw) else None,
        "end": str(raw["trade_dt"].max().date()) if len(raw) else None,
        "fields": fields,
    }
    print(summary)
    if dry_run:
        return []

    today = _today()
    symbols = sorted(raw["wind_code"].drop_duplicates())
    written: list[Path] = []
    for field in fields:
        matrix_name = f"{matrix_prefix}_{field}"
        out_path = _matrix_path(matrix_name)
        if out_path.exists() and not overwrite:
            print(f"skip existing: {out_path}")
            continue
        written.extend(
            MatrixBuilder(MATRIX_ROOT).build_from_raw(
                raw_df=raw[["wind_code", "trade_dt", field]],
                matrix_name=matrix_name,
                form="OTV",
                fields_spec={
                    "date_col": "trade_dt",
                    "ann_date_col": "trade_dt",
                    "biz_date_col": "trade_dt",
                    "symbol_col": "wind_code",
                    "field": field,
                    "symbols": symbols,
                },
                md_meta=_quote_meta(
                    source_dataset=source_dataset,
                    field=field,
                    today=today,
                    scope=scope,
                    reason=reason,
                    limitations=limitations,
                ),
                user="agent",
                version="v1",
            )
        )
        print(f"wrote: {out_path}")
    return written


def build_all_index_close_matrix(*, overwrite: bool, dry_run: bool) -> list[Path]:
    frames: list[pd.DataFrame] = []
    source_rows: dict[str, int] = {}
    for source_dataset in ALL_INDEX_CLOSE_SOURCES:
        raw_dir = RAW_ROOT / source_dataset
        raw = _normalize_quote(
            _read_yearly(raw_dir, ["wind_code", "trade_dt", "s_dq_close"]),
            ["s_dq_close"],
        )[["wind_code", "trade_dt", "s_dq_close"]].dropna(subset=["s_dq_close"])
        raw["source_dataset"] = source_dataset
        source_rows[source_dataset] = int(len(raw))
        frames.append(raw)
    raw = pd.concat(frames, ignore_index=True)
    before_dedup = len(raw)
    raw = (
        raw.sort_values(["trade_dt", "wind_code", "source_dataset"])
        .drop_duplicates(subset=["trade_dt", "wind_code"], keep="last")
        .copy()
    )
    summary = {
        "matrix_name": ALL_INDEX_CLOSE_MATRIX,
        "source_rows": source_rows,
        "rows_before_dedup": int(before_dedup),
        "rows": int(len(raw)),
        "duplicate_keys_removed": int(before_dedup - len(raw)),
        "codes": int(raw["wind_code"].nunique()) if len(raw) else 0,
        "start": str(raw["trade_dt"].min().date()) if len(raw) else None,
        "end": str(raw["trade_dt"].max().date()) if len(raw) else None,
        "has_881001": bool(raw["wind_code"].eq("881001.WI").any()) if len(raw) else False,
    }
    print(summary)
    if dry_run:
        return []

    out_path = _matrix_path(ALL_INDEX_CLOSE_MATRIX)
    if out_path.exists() and not overwrite:
        print(f"skip existing: {out_path}")
        return []

    today = _today()
    symbols = sorted(raw["wind_code"].drop_duplicates())
    written = MatrixBuilder(MATRIX_ROOT).build_from_raw(
        raw_df=raw[["wind_code", "trade_dt", "s_dq_close"]],
        matrix_name=ALL_INDEX_CLOSE_MATRIX,
        form="OTV",
        fields_spec={
            "date_col": "trade_dt",
            "ann_date_col": "trade_dt",
            "biz_date_col": "trade_dt",
            "symbol_col": "wind_code",
            "field": "s_dq_close",
            "symbols": symbols,
        },
        md_meta={
            "matrix_source": "wind.cn_eq_index_mktinfo_1d + wind.cn_eq_index_wind_industries_mktinfo_1d — s_dq_close",
            "matrix_class": "source_normalized",
            "derivation": (
                "同一 Wind 数据源内将普通指数 AIndexEODPrices 与 Wind 行业/自编指数 "
                "AIndexWindIndustriesEOD 的同结构字段 (trade_dt, wind_code, s_dq_close) 合并为统一指数收盘价矩阵；"
                "不做收益、筛选、滚动或因子层业务处理。重复 (trade_dt, wind_code) 按源顺序保留最后一条。"
            ),
            "transform_desc": "OTV source-normalized union of Wind ordinary and Wind self/industry index closes",
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "generic Wind index close matrix replacing legacy 881001-only close input",
            "raw_path": ".data/raw/wind/cn_eq_index_mktinfo_1d/",
            "raw_fields": ["wind_code", "trade_dt", "s_dq_close"],
            "extract_snippet": (
                "read cn_eq_index_mktinfo_1d and cn_eq_index_wind_industries_mktinfo_1d yearly partitions; "
                "concat same-schema close rows; drop duplicate (trade_dt, wind_code); pivot field=s_dq_close"
            ),
            "scope": "Wind 普通指数 + Wind 行业/自编指数全量",
            "time_range": "",
            "adjusted": "不复权",
            "frequency": "1d",
            "known_limitations": [
                "该矩阵合并同一 Wind 源内两张指数行情表的收盘价字段；raw 原始表结构仍分别保留。",
                "第二个上游 raw 为 [[raw/wind/cn_eq_index_wind_industries_mktinfo_1d/README|cn_eq_index_wind_industries_mktinfo_1d]]。",
                "需要特定指数时由消费侧按 wind_code 切列，例如 UMR 因子使用 881001.WI。",
            ],
        },
        user="agent",
        version="v1",
    )
    print(f"wrote: {out_path}")
    return written


def _normalize_consensus_rolling(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df["wind_code"] = df["wind_code"].astype(str).str.strip().str.upper()
    df["est_dt"] = pd.to_datetime(df["est_dt"], errors="coerce").dt.normalize()
    df["rolling_type"] = df["rolling_type"].astype(str).str.strip().str.upper()
    for field in CONSENSUS_ROLLING_FIELDS:
        df[field] = pd.to_numeric(df[field], errors="coerce")
    return df.dropna(subset=["wind_code", "est_dt", "rolling_type"])


def _consensus_rolling_meta(
    *,
    field: str,
    rolling_type: str,
    today: str,
) -> dict[str, object]:
    return {
        "matrix_source": f"wind.cn_eq_stock_consensus_rolling — {field} rolling_type={rolling_type}",
        "transform_desc": (
            "OTV dual-index pivot est_dt x wind_code -> field; "
            f"filter rolling_type={rolling_type} in matrix build"
        ),
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "legacy_single_factors_daily Wind rolling consensus forecast inputs",
        "raw_path": ".data/raw/wind/cn_eq_stock_consensus_rolling/",
        "raw_fields": ["wind_code", "est_dt", "rolling_type", field],
        "extract_snippet": (
            f"read all yearly partitions <= current year; "
            f"filter rolling_type={rolling_type}; pivot field={field}"
        ),
        "scope": "Wind A 股滚动一致预测全市场",
        "time_range": "",
        "adjusted": "不复权",
        "frequency": "sparse_daily_observation",
        "known_limitations": [
            "raw 层保留 AShareConsensusRollingData 全表; 本 matrix 仅拆出 legacy 因子需要的 rolling_type/field 输入",
            "旧脚本 FY1 Wind forecast SQL 使用 YOY 选每月最新日期后 JOIN YOY2 值; factor.py 消费层负责复刻该旧口径",
            "该 matrix 为稀疏观察值, 因子依赖应使用 sparse_ffill 或在消费侧处理可见日",
        ],
    }


def build_consensus_rolling_matrices(*, overwrite: bool, dry_run: bool) -> list[Path]:
    source_dataset = "cn_eq_stock_consensus_rolling"
    raw_dir = RAW_ROOT / source_dataset
    columns = ["wind_code", "est_dt", "rolling_type", *CONSENSUS_ROLLING_FIELDS]
    raw = _normalize_consensus_rolling(_read_yearly(raw_dir, columns))
    raw = raw[raw["rolling_type"].isin(CONSENSUS_ROLLING_TYPES)]
    summary = {
        "dataset": source_dataset,
        "rows": int(len(raw)),
        "codes": int(raw["wind_code"].nunique()) if len(raw) else 0,
        "start": str(raw["est_dt"].min().date()) if len(raw) else None,
        "end": str(raw["est_dt"].max().date()) if len(raw) else None,
        "rolling_type_counts": raw["rolling_type"].value_counts(dropna=False).to_dict() if len(raw) else {},
        "fields": CONSENSUS_ROLLING_FIELDS,
    }
    print(summary)
    if dry_run:
        return []

    today = _today()
    symbols = sorted(raw["wind_code"].drop_duplicates())
    written: list[Path] = []
    for rolling_type in CONSENSUS_ROLLING_TYPES:
        typed = raw.loc[raw["rolling_type"].eq(rolling_type)].copy()
        for field in CONSENSUS_ROLLING_FIELDS:
            matrix_name = f"wind_cn_eq_stock_consensus_rolling_{field}_{rolling_type.lower()}"
            out_path = _matrix_path(matrix_name)
            if out_path.exists() and not overwrite:
                print(f"skip existing: {out_path}")
                continue
            matrix_raw = typed[["wind_code", "est_dt", field]].dropna(subset=[field])
            print({
                "matrix_name": matrix_name,
                "rows": int(len(matrix_raw)),
                "codes": int(matrix_raw["wind_code"].nunique()) if len(matrix_raw) else 0,
            })
            if matrix_raw.empty:
                print(f"skip empty: {matrix_name}")
                continue
            written.extend(
                MatrixBuilder(MATRIX_ROOT).build_from_raw(
                    raw_df=matrix_raw,
                    matrix_name=matrix_name,
                    form="OTV",
                    fields_spec={
                        "date_col": "est_dt",
                        "ann_date_col": "est_dt",
                        "biz_date_col": "est_dt",
                        "symbol_col": "wind_code",
                        "field": field,
                        "symbols": symbols,
                    },
                    md_meta=_consensus_rolling_meta(
                        field=field,
                        rolling_type=rolling_type,
                        today=today,
                    ),
                    user="agent",
                    version="v1",
                )
            )
            print(f"wrote: {out_path}")
    return written


def _normalize_fininfo(raw: pd.DataFrame, fields: Iterable[str]) -> pd.DataFrame:
    df = raw.copy()
    df["wind_code"] = df["wind_code"].astype(str).str.strip().str.upper()
    df["ann_dt"] = pd.to_datetime(df["ann_dt"], errors="coerce").dt.normalize()
    df["report_period"] = pd.to_datetime(df["report_period"], errors="coerce").dt.normalize()
    if "statement_type" in df.columns:
        df["statement_type"] = df["statement_type"].astype(str).str.strip()
        df = df[df["statement_type"].eq("408001000")]
    for field in fields:
        df[field] = pd.to_numeric(df[field], errors="coerce")
    return df.dropna(subset=["wind_code", "ann_dt", "report_period"])


def _fininfo_meta(
    *,
    source_dataset: str,
    field: str,
    today: str,
    include_statement_type: bool = True,
) -> dict[str, object]:
    raw_fields = ["wind_code", "ann_dt", "report_period", field]
    if include_statement_type:
        raw_fields.insert(3, "statement_type")
    return {
        "matrix_source": f"wind.{source_dataset} — {field}",
        "transform_desc": (
            "OTV dual-index pivot ann_dt/report_period x wind_code -> field; "
            "filter statement_type=408001000 when available"
        ),
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "legacy_single_factors_daily strict Wind financial PIT inputs",
        "raw_path": f".data/raw/wind/{source_dataset}/",
        "raw_fields": raw_fields,
        "extract_snippet": (
            "read all yearly partitions <= current year; "
            "filter statement_type=408001000; pivot field by ann_dt/report_period"
        ),
        "scope": "Wind A 股全市场财务 PIT",
        "time_range": "",
        "adjusted": "不复权",
        "frequency": "quarterly_report_pit",
        "known_limitations": [
            "matrix 仅机械透视已落地 Wind 财务 raw 分区字段, 不做因子层同比/环比/TTM 等业务处理",
            "财务矩阵 index 为 MultiIndex(ann_date, biz_date); 因子消费必须通过 preserve_pit_history 保留公告日截断",
            "Wind 财务 raw 的 Q 目录已经按源内单季口径落地; 本 matrix 不再二次做季度差分",
        ],
    }


def build_fininfo_is_q_matrices(*, overwrite: bool, dry_run: bool) -> list[Path]:
    source_dataset = "cn_eq_stock_fininfo/is/Q"
    raw_dir = RAW_ROOT / "cn_eq_stock_fininfo" / "is" / "Q"
    columns = ["wind_code", "ann_dt", "report_period", "statement_type", *FININFO_IS_Q_FIELDS]
    raw = _normalize_fininfo(_read_yearly(raw_dir, columns), FININFO_IS_Q_FIELDS)
    summary = {
        "dataset": source_dataset,
        "rows": int(len(raw)),
        "codes": int(raw["wind_code"].nunique()) if len(raw) else 0,
        "ann_start": str(raw["ann_dt"].min().date()) if len(raw) else None,
        "ann_end": str(raw["ann_dt"].max().date()) if len(raw) else None,
        "report_start": str(raw["report_period"].min().date()) if len(raw) else None,
        "report_end": str(raw["report_period"].max().date()) if len(raw) else None,
        "fields": FININFO_IS_Q_FIELDS,
    }
    print(summary)
    if dry_run:
        return []

    today = _today()
    symbols = sorted(raw["wind_code"].drop_duplicates())
    written: list[Path] = []
    for field in FININFO_IS_Q_FIELDS:
        matrix_name = f"wind_cn_eq_stock_fininfo_is_q_{field}"
        out_path = _matrix_path(matrix_name)
        if out_path.exists() and not overwrite:
            print(f"skip existing: {out_path}")
            continue
        matrix_raw = raw[["wind_code", "ann_dt", "report_period", field]].dropna(subset=[field])
        if matrix_raw.empty:
            print(f"skip empty: {matrix_name}")
            continue
        written.extend(
            MatrixBuilder(MATRIX_ROOT).build_from_raw(
                raw_df=matrix_raw,
                matrix_name=matrix_name,
                form="OTV",
                fields_spec={
                    "date_col": "ann_dt",
                    "ann_date_col": "ann_dt",
                    "biz_date_col": "report_period",
                    "symbol_col": "wind_code",
                    "field": field,
                    "symbols": symbols,
                },
                md_meta=_fininfo_meta(
                    source_dataset=source_dataset,
                    field=field,
                    today=today,
                ),
                user="agent",
                version="v1",
            )
        )
        print(f"wrote: {out_path}")
    return written


def build_finind_q_matrices(*, overwrite: bool, dry_run: bool) -> list[Path]:
    source_dataset = "cn_eq_stock_finind"
    raw_dir = RAW_ROOT / source_dataset
    columns = ["wind_code", "ann_dt", "report_period", *FININD_Q_FIELDS]
    raw = _normalize_fininfo(_read_yearly(raw_dir, columns), FININD_Q_FIELDS)
    summary = {
        "dataset": source_dataset,
        "rows": int(len(raw)),
        "codes": int(raw["wind_code"].nunique()) if len(raw) else 0,
        "ann_start": str(raw["ann_dt"].min().date()) if len(raw) else None,
        "ann_end": str(raw["ann_dt"].max().date()) if len(raw) else None,
        "report_start": str(raw["report_period"].min().date()) if len(raw) else None,
        "report_end": str(raw["report_period"].max().date()) if len(raw) else None,
        "fields": FININD_Q_FIELDS,
    }
    print(summary)
    if dry_run:
        return []

    today = _today()
    symbols = sorted(raw["wind_code"].drop_duplicates())
    written: list[Path] = []
    for field in FININD_Q_FIELDS:
        matrix_name = f"wind_cn_eq_stock_finind_q_{field}"
        out_path = _matrix_path(matrix_name)
        if out_path.exists() and not overwrite:
            print(f"skip existing: {out_path}")
            continue
        matrix_raw = raw[["wind_code", "ann_dt", "report_period", field]].dropna(subset=[field])
        if matrix_raw.empty:
            print(f"skip empty: {matrix_name}")
            continue
        written.extend(
            MatrixBuilder(MATRIX_ROOT).build_from_raw(
                raw_df=matrix_raw,
                matrix_name=matrix_name,
                form="OTV",
                fields_spec={
                    "date_col": "ann_dt",
                    "ann_date_col": "ann_dt",
                    "biz_date_col": "report_period",
                    "symbol_col": "wind_code",
                    "field": field,
                    "symbols": symbols,
                },
                md_meta=_fininfo_meta(
                    source_dataset=source_dataset,
                    field=field,
                    today=today,
                    include_statement_type=False,
                ),
                user="agent",
                version="v1",
            )
        )
        print(f"wrote: {out_path}")
    return written


def _event_meta(
    *,
    source_dataset: str,
    source_table: str,
    date_col: str,
    today: str,
    limitations: list[str],
) -> dict[str, object]:
    return {
        "matrix_source": f"wind.{source_dataset} — {source_table} announcement event",
        "transform_desc": f"OTV sparse announcement event: {date_col} x wind_code -> 1",
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "legacy_single_factors_daily AOG strict Wind event source",
        "raw_path": f".data/raw/wind/{source_dataset}/",
        "raw_fields": ["wind_code", date_col],
        "extract_snippet": f"drop duplicate wind_code/{date_col}; set event=1.0",
        "scope": "A 股全市场",
        "time_range": "",
        "adjusted": "不复权",
        "frequency": "sparse_event",
        "known_limitations": limitations,
    }


def _write_event_matrix(
    raw: pd.DataFrame,
    *,
    matrix_name: str,
    source_dataset: str,
    source_table: str,
    date_col: str,
    overwrite: bool,
    dry_run: bool,
    limitations: list[str],
) -> list[Path]:
    required = {"wind_code", date_col}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"{source_dataset} missing columns: {sorted(missing)}")
    df = raw[["wind_code", date_col]].copy()
    df["wind_code"] = df["wind_code"].astype(str).str.strip().str.upper()
    df[date_col] = pd.to_datetime(df[date_col], errors="coerce").dt.normalize()
    df = df.dropna(subset=["wind_code", date_col]).drop_duplicates()
    df["event"] = 1.0
    summary = {
        "matrix_name": matrix_name,
        "rows": int(len(df)),
        "stocks": int(df["wind_code"].nunique()) if len(df) else 0,
        "start": str(df[date_col].min().date()) if len(df) else None,
        "end": str(df[date_col].max().date()) if len(df) else None,
    }
    print(summary)
    if dry_run:
        return []
    out_path = _matrix_path(matrix_name)
    if out_path.exists() and not overwrite:
        print(f"skip existing: {out_path}")
        return []
    symbols = sorted(df["wind_code"].drop_duplicates())
    return MatrixBuilder(MATRIX_ROOT).build_from_raw(
        raw_df=df,
        matrix_name=matrix_name,
        form="OTV",
        fields_spec={
            "date_col": date_col,
            "ann_date_col": date_col,
            "biz_date_col": date_col,
            "symbol_col": "wind_code",
            "field": "event",
            "symbols": symbols,
        },
        md_meta=_event_meta(
            source_dataset=source_dataset,
            source_table=source_table,
            date_col=date_col,
            today=_today(),
            limitations=limitations,
        ),
        user="agent",
        version="v1",
    )


def build_aog_event_matrices(*, overwrite: bool, dry_run: bool) -> list[Path]:
    written: list[Path] = []
    is_dir = RAW_ROOT / "cn_eq_stock_fininfo" / "is" / "MRQ"
    income = _read_yearly(is_dir, ["wind_code", "ann_dt", "statement_type"])
    income = income[income["statement_type"].astype(str) == "408001000"]
    written.extend(
        _write_event_matrix(
            income,
            matrix_name="wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event",
            source_dataset="cn_eq_stock_fininfo/is/MRQ",
            source_table="AShareIncome",
            date_col="ann_dt",
            overwrite=overwrite,
            dry_run=dry_run,
            limitations=[
                "仅使用 statement_type=408001000 合并本期",
                "Wind 财务 raw 会将修正报告合入历史版本; 本 matrix 仅作为 legacy AOG 公告事件口径输入",
            ],
        )
    )

    express = _read_yearly(RAW_ROOT / "cn_eq_stock_profitexpress", ["wind_code", "ann_dt"])
    written.extend(
        _write_event_matrix(
            express,
            matrix_name="wind_cn_eq_stock_profitexpress_ann_event",
            source_dataset="cn_eq_stock_profitexpress",
            source_table="AShareProfitExpress",
            date_col="ann_dt",
            overwrite=overwrite,
            dry_run=dry_run,
            limitations=[
                "当前本地 raw 只含已落地年度分区; 消费侧负责处理覆盖水位",
            ],
        )
    )

    notice = _read_yearly(
        RAW_ROOT / "cn_eq_stock_profitnotice",
        ["wind_code", "s_profitnotice_firstanndate"],
    )
    written.extend(
        _write_event_matrix(
            notice,
            matrix_name="wind_cn_eq_stock_profitnotice_firstann_event",
            source_dataset="cn_eq_stock_profitnotice",
            source_table="AShareProfitNotice",
            date_col="s_profitnotice_firstanndate",
            overwrite=overwrite,
            dry_run=dry_run,
            limitations=[
                "使用 S_PROFITNOTICE_FIRSTANNDATE 作为旧版 AOG 业绩预告事件日",
                "当前本地 raw 只含已落地年度分区; 消费侧负责处理覆盖水位",
            ],
        )
    )
    return written


def _wind_l1_codes() -> pd.DataFrame:
    basic = pd.read_parquet(RAW_ROOT / "cn_eq_index_basicinfo" / "all.parquet")
    index_code = pd.to_numeric(basic["s_info_indexcode"], errors="coerce")
    mask = (
        basic["s_info_publisher"].astype(str).eq("万得信息技术股份有限公司")
        & basic["s_info_indexstyle"].astype(str).eq("Wind行业指数")
        & index_code.eq(647002001.0)
    )
    cols = ["wind_code", "s_info_name", "s_info_compname", "s_info_listdate"]
    out = basic.loc[mask, cols].copy().sort_values("wind_code")
    out["industry_code_id"] = range(1, len(out) + 1)
    return out


def build_wind_l1_member_matrix(*, overwrite: bool, dry_run: bool) -> list[Path]:
    matrix_name = "wind_cn_eq_stock_industry_wind_l1_index_code_id"
    out_path = _matrix_path(matrix_name)
    codes = _wind_l1_codes()
    members = pd.read_parquet(
        RAW_ROOT / "cn_eq_index_wind_members" / "all.parquet",
        columns=["wind_code", "s_con_windcode", "s_con_indate", "s_con_outdate", "cur_sign"],
    )
    raw = members.merge(
        codes[["wind_code", "industry_code_id"]],
        on="wind_code",
        how="inner",
    )
    raw["s_con_windcode"] = raw["s_con_windcode"].astype(str).str.strip().str.upper()
    raw["industry_code_id"] = pd.to_numeric(raw["industry_code_id"], errors="coerce")
    raw = raw.dropna(subset=["s_con_windcode", "s_con_indate", "industry_code_id"])
    snapshots = build_event_state_snapshots(
        raw,
        symbol_col="s_con_windcode",
        start_col="s_con_indate",
        end_col="s_con_outdate",
        value_col="industry_code_id",
        priority_col="cur_sign",
        sort_cols=["s_con_indate"],
        dtype="float32",
    )
    long_df = event_state_snapshots_to_otv(
        snapshots,
        date_col="s_con_indate",
        symbol_col="s_con_windcode",
        value_col="industry_code_id",
    )
    summary = {
        "matrix_name": matrix_name,
        "industry_count": int(len(codes)),
        "raw_rows": int(len(raw)),
        "snapshot_shape": [int(snapshots.shape[0]), int(snapshots.shape[1])],
        "long_rows": int(len(long_df)),
        "start": str(snapshots.index.min().date()) if len(snapshots) else None,
        "end": str(snapshots.index.max().date()) if len(snapshots) else None,
        "mapping": dict(zip(codes["industry_code_id"].astype(int), codes["wind_code"])),
    }
    print(summary)
    if dry_run:
        return []
    if out_path.exists() and not overwrite:
        print(f"skip existing: {out_path}")
        return []
    return MatrixBuilder(MATRIX_ROOT).build_from_raw(
        raw_df=long_df,
        matrix_name=matrix_name,
        form="OTV",
        fields_spec={
            "date_col": "s_con_indate",
            "ann_date_col": "s_con_indate",
            "biz_date_col": "s_con_indate",
            "symbol_col": "s_con_windcode",
            "field": "industry_code_id",
            "symbols": list(snapshots.columns),
        },
        md_meta={
            "matrix_source": "wind.cn_eq_index_wind_members + cn_eq_index_basicinfo — Wind L1 membership",
            "transform_desc": (
                "event_state_snapshot: Wind L1 index membership intervals -> "
                "event-date complete stock industry code-id state"
            ),
            "initialized_at": _today(),
            "updated_at": _today(),
            "initialized_by": "agent",
            "update_reason": "legacy_single_factors_daily Wind industry return input",
            "raw_path": ".data/raw/wind/cn_eq_index_wind_members/",
            "raw_fields": [
                "wind_code",
                "s_con_windcode",
                "s_con_indate",
                "s_con_outdate",
                "cur_sign",
                "cn_eq_index_basicinfo.s_info_indexcode",
            ],
            "extract_snippet": (
                "filter cn_eq_index_basicinfo publisher=万得信息技术股份有限公司, "
                "s_info_indexstyle=Wind行业指数, s_info_indexcode=647002001; "
                "members intervals [s_con_indate,s_con_outdate) -> state snapshots"
            ),
            "scope": "A 股全市场",
            "time_range": f"{summary['start']} - {summary['end']}",
            "adjusted": "不复权",
            "frequency": "event_state_snapshot",
            "known_limitations": [
                "该 matrix 是 Wind 一级行业 882xxx.WI 体系, 不是 801xxx.SI 申万一级体系",
                "matrix 值为 stable code id; id 到 Wind 指数代码映射见脚本 build_legacy_single_factor_matrices.py 的 dry-run 输出",
                "index 为成员变更事件日, 不是日频交易日",
            ],
        },
        user="agent",
        version="v1",
    )


def build_dataset(name: str, *, overwrite: bool, dry_run: bool) -> list[Path]:
    if name == "index_mkt":
        return build_quote_matrices(
            source_dataset="cn_eq_index_mktinfo_1d",
            matrix_prefix="wind_cn_eq_index_mktinfo_1d",
            fields=QUOTE_FIELDS,
            scope="Wind A 股普通指数全量",
            reason="legacy_single_factors_daily AOG 000905.SH benchmark plus full index quote field group",
            limitations=[
                "按 Wind 普通指数行情原始字段逐字段透视, 不筛单一指数",
                "行情类双 index 为 ann_date == biz_date == trade_dt",
            ],
            overwrite=overwrite,
            dry_run=dry_run,
        )
    if name == "wanda":
        return build_quote_matrices(
            source_dataset="cn_eq_index_wanda",
            matrix_prefix="wind_cn_eq_index_wanda_1d",
            fields=WANDA_QUOTE_FIELDS,
            scope="Wind 881001.WI 全 A 指数",
            reason="legacy_single_factors_daily UMR 881001.WI benchmark full quote field group",
            limitations=[
                "当前 raw 仅包含 881001.WI",
                "行情类双 index 为 ann_date == biz_date == trade_dt",
            ],
            overwrite=overwrite,
            dry_run=dry_run,
        )
    if name == "wind_industry_mkt":
        return build_quote_matrices(
            source_dataset="cn_eq_index_wind_industries_mktinfo_1d",
            matrix_prefix="wind_cn_eq_index_wind_industries_mktinfo_1d",
            fields=WIND_INDUSTRY_QUOTE_FIELDS,
            scope="Wind 自编行业/主题/宽基等指数全量",
            reason="legacy_single_factors_daily Wind industry return quote field group",
            limitations=[
                "该 raw 是 Wind 自编行业/主题等指数行情, 不含 801xxx.SI 申万一级代码",
                "行情类双 index 为 ann_date == biz_date == trade_dt",
            ],
            overwrite=overwrite,
            dry_run=dry_run,
        )
    if name == "index_close_all":
        return build_all_index_close_matrix(overwrite=overwrite, dry_run=dry_run)
    if name == "stock_valinfo":
        return build_quote_matrices(
            source_dataset="cn_eq_stock_valinfo",
            matrix_prefix="wind_cn_eq_stock_valinfo_1d",
            fields=STOCK_VALINFO_FIELDS,
            scope="Wind A 股全市场日频估值衍生指标",
            reason="legacy_single_factors_daily S-level strict Wind valuation/cash-flow inputs",
            limitations=[
                "Wind 供应商估值衍生字段直落, 不做跨源融合或业务筛选",
                "行情估值类双 index 为 ann_date == biz_date == trade_dt",
                "Wind 个股估值不是新研究默认主源, 主要用于严格复现和供应商口径对齐",
            ],
            overwrite=overwrite,
            dry_run=dry_run,
        )
    if name == "consensus_rolling":
        return build_consensus_rolling_matrices(overwrite=overwrite, dry_run=dry_run)
    if name == "fininfo_is_q":
        return build_fininfo_is_q_matrices(overwrite=overwrite, dry_run=dry_run)
    if name == "finind_q":
        return build_finind_q_matrices(overwrite=overwrite, dry_run=dry_run)
    if name == "aog_events":
        return build_aog_event_matrices(overwrite=overwrite, dry_run=dry_run)
    if name == "wind_l1_members":
        return build_wind_l1_member_matrix(overwrite=overwrite, dry_run=dry_run)
    raise ValueError(f"unknown dataset: {name}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset",
        action="append",
        choices=[
            "index_mkt",
            "wanda",
            "wind_industry_mkt",
            "index_close_all",
            "stock_valinfo",
            "consensus_rolling",
            "fininfo_is_q",
            "finind_q",
            "aog_events",
            "wind_l1_members",
            "all",
        ],
        default=[],
    )
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    selected = args.dataset or ["all"]
    if "all" in selected:
        selected = [
            "index_mkt",
            "wanda",
            "wind_industry_mkt",
            "index_close_all",
            "stock_valinfo",
            "consensus_rolling",
            "fininfo_is_q",
            "finind_q",
            "aog_events",
            "wind_l1_members",
        ]
    written: list[Path] = []
    for dataset in selected:
        written.extend(build_dataset(dataset, overwrite=args.overwrite, dry_run=args.dry_run))
    print({"written": [str(path) for path in written], "count": len(written)})


if __name__ == "__main__":
    main()
