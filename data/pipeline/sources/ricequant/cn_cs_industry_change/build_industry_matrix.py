"""Build RiceQuant industry-change event-state matrix."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.adapter.event_state import (
    build_event_state_snapshots,
    event_state_snapshots_to_otv,
)
from quant_core.data.matrix import MatrixBuilder


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "ricequant" / "cn_cs_industry_change"
RAW_PATH = RAW_DIR / "snapshot.parquet"
MATRIX_ROOT = ROOT / ".data" / "matrix"
MATRIX_NAME = "ricequant_cn_eq_stock_industry_change_industry_code"

# Stable codes for the current RiceQuant industry-name universe. Keep explicit
# so a future new industry name cannot silently shift historical codes.
INDUSTRY_CODE_MAP = {
    "交通运输": 1,
    "传媒": 2,
    "公用事业": 3,
    "农林牧渔": 4,
    "医药生物": 5,
    "商贸零售": 6,
    "国防军工": 7,
    "基础化工": 8,
    "家用电器": 9,
    "建筑材料": 10,
    "建筑装饰": 11,
    "房地产": 12,
    "有色金属": 13,
    "机械设备": 14,
    "汽车": 15,
    "煤炭": 16,
    "环保": 17,
    "电力设备": 18,
    "电子": 19,
    "石油石化": 20,
    "社会服务": 21,
    "纺织服饰": 22,
    "综合": 23,
    "美容护理": 24,
    "计算机": 25,
    "轻工制造": 26,
    "通信": 27,
    "钢铁": 28,
    "银行": 29,
    "非银金融": 30,
    "食品饮料": 31,
}


def _load_raw(raw_path: Path = RAW_PATH) -> tuple[pd.DataFrame, int]:
    if not raw_path.exists():
        raise FileNotFoundError(f"missing raw file: {raw_path}")
    raw = pd.read_parquet(raw_path)
    required = {"secu_code", "start_date", "cancel_date", "industry"}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"{raw_path} missing columns: {sorted(missing)}")

    before = len(raw)
    df = raw[list(required)].drop_duplicates().copy()
    dropped_duplicates = before - len(df)

    df["secu_code"] = df["secu_code"].astype(str)
    df["start_date"] = pd.to_datetime(df["start_date"], errors="coerce").dt.normalize()
    df["cancel_date"] = pd.to_datetime(df["cancel_date"], errors="coerce").dt.normalize()
    df["industry"] = df["industry"].astype(str)
    df = df.dropna(subset=["secu_code", "start_date", "industry"])

    unknown = sorted(set(df["industry"]) - set(INDUSTRY_CODE_MAP))
    if unknown:
        raise ValueError(
            "unknown RiceQuant industry names; audit and extend INDUSTRY_CODE_MAP: "
            f"{unknown}"
        )
    df["industry_code"] = df["industry"].map(INDUSTRY_CODE_MAP).astype("float32")

    # 2200-12-31 is the RiceQuant open-ended sentinel. Treat it as no exit
    # event, otherwise the shared matrix would misleadingly extend to year 2200.
    df.loc[df["cancel_date"] >= pd.Timestamp("2100-01-01"), "cancel_date"] = pd.NaT
    df = df.sort_values(["start_date", "secu_code", "industry_code"])
    return df, int(dropped_duplicates)


def build_matrix(*, dry_run: bool = False, matrix_root: Path = MATRIX_ROOT) -> dict[str, object]:
    raw_df, dropped_duplicates = _load_raw()
    snapshots = build_event_state_snapshots(
        raw_df,
        symbol_col="secu_code",
        start_col="start_date",
        end_col="cancel_date",
        value_col="industry_code",
        dtype="float32",
    )
    long_df = event_state_snapshots_to_otv(
        snapshots,
        date_col="start_date",
        symbol_col="secu_code",
        value_col="industry_code",
    )
    nonnull = snapshots.notna().sum(axis=1)
    summary = {
        "matrix_name": MATRIX_NAME,
        "raw_rows_deduped": int(len(raw_df)),
        "raw_duplicate_rows_dropped": dropped_duplicates,
        "industry_count": int(raw_df["industry"].nunique()),
        "snapshot_shape": [int(snapshots.shape[0]), int(snapshots.shape[1])],
        "snapshot_nonnull_median": float(nonnull.median()) if len(nonnull) else 0.0,
        "snapshot_nonnull_min": int(nonnull.min()) if len(nonnull) else 0,
        "snapshot_nonnull_max": int(nonnull.max()) if len(nonnull) else 0,
        "long_rows": int(len(long_df)),
        "start": str(snapshots.index.min().date()) if len(snapshots) else None,
        "end": str(snapshots.index.max().date()) if len(snapshots) else None,
    }
    if dry_run:
        return summary

    today = datetime.now(UTC).date().isoformat()
    MatrixBuilder(matrix_root).build_from_raw(
        raw_df=long_df,
        matrix_name=MATRIX_NAME,
        form="OTV",
        fields_spec={
            "date_col": "start_date",
            "ann_date_col": "start_date",
            "biz_date_col": "start_date",
            "symbol_col": "secu_code",
            "field": "industry_code",
            "symbols": list(snapshots.columns),
        },
        md_meta={
            "matrix_source": "ricequant.get_industry_change()",
            "transform_desc": (
                "event_state_snapshot: RiceQuant industry intervals -> "
                "event-date complete industry-code state"
            ),
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "COMPOSITE_CSP r3 research source switch to RiceQuant",
            "raw_path": ".data/raw/ricequant/cn_cs_industry_change/",
            "raw_fields": [
                "secu_code",
                "start_date",
                "cancel_date",
                "industry",
                "industry_code",
            ],
            "extract_snippet": (
                "drop exact duplicates; map industry name through "
                "INDUSTRY_CODE_MAP; intervals [start_date,cancel_date) -> "
                "event-date full state snapshots"
            ),
            "scope": "A 股全市场",
            "time_range": f"{summary['start']} - {summary['end']}",
            "adjusted": "不复权",
            "frequency": "event_state_snapshot",
            "known_limitations": [
                "RiceQuant raw 未声明申万/中信标准, 行业名称与申万一级基本吻合但不保证完全一致",
                "matrix 值为 build_industry_matrix.py 内 INDUSTRY_CODE_MAP 的稳定数值 code",
                "index 为行业事件发生日期, 不是日频交易日",
                "NaN 表示该事件日无 active 行业状态, 消费端不得列级 ffill 覆盖",
                "cancel_date>=2100-01-01 视为 open-ended, 不生成 2200 年退出事件",
            ],
        },
        user="agent",
        version="v1",
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    summary = build_matrix(dry_run=args.dry_run)
    for key, value in summary.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
