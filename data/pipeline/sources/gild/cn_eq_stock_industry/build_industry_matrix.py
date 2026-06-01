"""Build gild industry event-state snapshot matrices from raw intervals."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.adapter import raw_to_matrix
from quant_core.data.adapter.event_state import (
    build_event_state_snapshots,
    event_state_snapshots_to_otv,
)


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "gild" / "cn_eq_stock_industry"
MATRIX_ROOT = ROOT / ".data" / "matrix"

SCHEMES = {
    "sw1": {
        "matrix_name": "gild_cn_eq_stock_industry_sw1_firstindustrycode",
        "standards": ("9", "24", "38", "41"),
        "classification_standards": ("9", "24", "38"),
        "change_standards": ("41",),
        "standard_name_keyword": "申万",
        "priority": {"9": 1, "24": 2, "38": 3, "41": 4},
        "source": "gild LC_ExgIndustry + LC_ExgIndChange PIT stitched SW1/SW2021",
        "limitation": "PIT 拼接申万行业: standard=41 新版发布前沿用 9/24/38, 发布后由 41 接管",
    },
    "zx1": {
        "matrix_name": "gild_cn_eq_stock_industry_zx1_firstindustrycode",
        "standards": ("37",),
        "standard_name_keyword": "中信",
        "priority": {"37": 1},
        "source": "gild LC_ExgIndustry classification ZX1 standard=37",
        "limitation": "沿用既有 zx1 matrix 的中信 standard=37 一级行业口径",
    },
}


def _normalize_classification(raw: pd.DataFrame, standards: tuple[str, ...], path: Path) -> pd.DataFrame:
    required = {
        "secucode",
        "infopubldate",
        "canceldate",
        "standard",
        "standard_name",
        "firstindustrycode",
    }
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"{path} missing columns: {sorted(missing)}")

    df = raw.loc[
        raw["standard"].astype(str).isin(standards),
        [
            "secucode",
            "infopubldate",
            "canceldate",
            "standard",
            "standard_name",
            "firstindustrycode",
        ],
    ].copy()
    df["standard"] = df["standard"].astype(str)
    df["secucode"] = df["secucode"].astype(str).str.zfill(6)
    df["infopubldate"] = pd.to_datetime(df["infopubldate"]).dt.normalize()
    df["canceldate"] = pd.to_datetime(df["canceldate"], errors="coerce").dt.normalize()
    df["firstindustrycode"] = pd.to_numeric(df["firstindustrycode"], errors="coerce")
    df = df.dropna(subset=["infopubldate", "secucode", "firstindustrycode"])
    return df


def _load_classification(scheme: str, raw_dir: Path = RAW_DIR) -> pd.DataFrame:
    path = raw_dir / "classification.parquet"
    if not path.exists():
        raise FileNotFoundError(f"missing raw file: {path}")
    raw = pd.read_parquet(path)

    cfg = SCHEMES[scheme]
    classification_standards = tuple(
        str(v) for v in cfg.get("classification_standards", cfg["standards"])
    )
    frames = [_normalize_classification(raw, classification_standards, path)]

    change_standards = tuple(str(v) for v in cfg.get("change_standards", ()))
    if change_standards:
        change_path = raw_dir / "change.parquet"
        if not change_path.exists():
            raise FileNotFoundError(f"missing raw file: {change_path}")
        change_raw = pd.read_parquet(change_path)
        frames.append(_normalize_classification(change_raw, change_standards, change_path))

    df = pd.concat(frames, ignore_index=True)
    return df.sort_values(["infopubldate", "secucode", "standard"])


def build_matrix(scheme: str, *, dry_run: bool = False) -> dict[str, object]:
    cfg = SCHEMES[scheme]
    raw_df = _load_classification(scheme)
    snapshots = build_event_state_snapshots(
        raw_df,
        symbol_col="secucode",
        start_col="infopubldate",
        end_col="canceldate",
        value_col="firstindustrycode",
        priority_col="standard",
        priority_map=cfg["priority"],
        dtype="float32",
    )
    long_df = event_state_snapshots_to_otv(
        snapshots,
        date_col="infopubldate",
        symbol_col="secucode",
        value_col="firstindustrycode",
    )
    nonnull = snapshots.notna().sum(axis=1)
    summary = {
        "scheme": scheme,
        "matrix_name": cfg["matrix_name"],
        "raw_rows": int(len(raw_df)),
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
    raw_to_matrix(
        raw_df=long_df,
        matrix_name=str(cfg["matrix_name"]),
        form="OTV",
        fields_spec={
            "date_col": "infopubldate",
            "ann_date_col": "infopubldate",
            "biz_date_col": "infopubldate",
            "symbol_col": "secucode",
            "field": "firstindustrycode",
            "symbols": list(snapshots.columns),
        },
        md_meta={
            "matrix_source": cfg["source"],
            "transform_desc": (
                "event_state_snapshot: raw intervals -> event-date complete "
                "symbol industry state"
            ),
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "修复稀疏事件 matrix 覆盖断点",
            "raw_path": ".data/raw/gild/cn_eq_stock_industry/",
            "raw_fields": [
                "secucode",
                "infopubldate",
                "canceldate",
                "standard",
                "standard_name",
                "firstindustrycode",
            ],
            "extract_snippet": (
                f"classification/change standard in {tuple(cfg['standards'])}; "
                "intervals [infopubldate,canceldate) -> event-date full state snapshots"
            ),
            "scope": "A 股全市场",
            "time_range": f"{summary['start']} - {summary['end']}",
            "adjusted": "不复权",
            "frequency": "event_state_snapshot",
            "known_limitations": [
                cfg["limitation"],
                "index 为行业事件发生日期, 不是日频交易日",
                "NaN 表示该事件日无 active 行业状态, 消费端不得列级 ffill 覆盖",
            ],
        },
        matrix_root=MATRIX_ROOT,
        user="agent",
        version="v3" if scheme == "sw1" else "v2",
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--scheme",
        choices=[*SCHEMES.keys(), "all"],
        default="all",
        help="industry classification scheme to build",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    schemes = list(SCHEMES) if args.scheme == "all" else [args.scheme]
    for scheme in schemes:
        summary = build_matrix(scheme, dry_run=args.dry_run)
        for key, value in summary.items():
            print(f"{key}: {value}")
        if scheme != schemes[-1]:
            print("")


if __name__ == "__main__":
    main()
