"""Audit GPM against Gild PIT TTM income-statement candidates.

The build stage reads Gild raw only as MatrixBuilder upstream and writes
research-owned temp matrices. The audit stage consumes those temp matrices via
MatrixAdapter before comparing with WHF legacy smoke anchors.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import time
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.symbol_normalize import normalize_symbol
from quant_core.data.matrix import MatrixAdapter, MatrixBuilder


PROJECT_ROOT = Path(__file__).resolve().parents[5]
PROJECT = PROJECT_ROOT / "factor/research/panyue/legacy_whf_factors_daily"
RAW_ROOT = PROJECT_ROOT / ".data/raw/gild/cn_eq_stock_fininfo/is/ttm"
TRANS_ROOT = Path.home() / "Downloads/trans"
FACTOR_CODE = "GPM_SLHTZB"
SCOPE = "n_raw"
THRESHOLD = 0.90

BASE_COLUMNS = [
    "secucode",
    "enddate",
    "infopubldate",
    "ifmerged",
    "ifadjusted",
    "id",
    "operatingrevenue",
    "totaloperatingrevenue",
    "operatingcost",
    "totaloperatingcost",
]

CANDIDATES: dict[str, dict[str, Any]] = {
    "oprev_opcost_formal": {
        "revenue": "operatingrevenue",
        "cost": "operatingcost",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "totalrev_opcost_formal": {
        "revenue": "totaloperatingrevenue",
        "cost": "operatingcost",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "oprev_totalcost_formal": {
        "revenue": "operatingrevenue",
        "cost": "totaloperatingcost",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "totalrev_totalcost_formal": {
        "revenue": "totaloperatingrevenue",
        "cost": "totaloperatingcost",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "oprev_opcost_all_versions": {
        "revenue": "operatingrevenue",
        "cost": "operatingcost",
        "ifmerged": 1,
        "ifadjusted": None,
    },
    "totalrev_opcost_all_versions": {
        "revenue": "totaloperatingrevenue",
        "cost": "operatingcost",
        "ifmerged": 1,
        "ifadjusted": None,
    },
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build/audit Gild GPM candidate temp matrices.")
    parser.add_argument(
        "--dates",
        nargs="*",
        default=None,
        help="Smoke dates YYYYMMDD. Default reads all GPM n_raw anchors.",
    )
    parser.add_argument("--candidate", nargs="*", default=None, help="Optional candidate names.")
    parser.add_argument("--skip-build", action="store_true", help="Only audit existing temp matrices.")
    parser.add_argument("--min-valid", type=int, default=10)
    parser.add_argument(
        "--out-prefix",
        default=str(PROJECT / "exploration/gpm_gild_candidate_audit_n_raw_20dates_20260607"),
    )
    return parser.parse_args()


def _compact_to_iso(compact: str) -> str:
    compact = str(compact).replace("-", "")
    return f"{compact[:4]}-{compact[4:6]}-{compact[6:]}"


def _target_dates() -> list[str]:
    scope_dir = TRANS_ROOT / FACTOR_CODE / SCOPE
    return sorted(path.stem for path in scope_dir.glob("*.csv"))


def _matrix_name(candidate: str) -> str:
    return f"temp_gild_cn_eq_stock_profit_1d_gpm_ttm_{candidate}"


def _read_raw(years: set[int]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in sorted(RAW_ROOT.glob("*.parquet")):
        if not path.stem.isdigit():
            continue
        year = int(path.stem)
        if year not in years:
            continue
        part = pd.read_parquet(path, columns=BASE_COLUMNS)
        if part.empty:
            continue
        frames.append(part)
    if not frames:
        raise FileNotFoundError(f"no Gild TTM raw partitions for years={sorted(years)}")
    raw = pd.concat(frames, ignore_index=True)
    raw["symbol"] = raw["secucode"].map(lambda x: normalize_symbol(str(x).zfill(6), "stock"))
    raw["enddate"] = pd.to_datetime(raw["enddate"], errors="coerce").dt.normalize()
    raw["infopubldate"] = pd.to_datetime(raw["infopubldate"], errors="coerce").dt.normalize()
    raw["ifmerged"] = pd.to_numeric(raw["ifmerged"], errors="coerce")
    raw["ifadjusted"] = pd.to_numeric(raw["ifadjusted"], errors="coerce")
    raw["id"] = pd.to_numeric(raw["id"], errors="coerce")
    for col in [
        "operatingrevenue",
        "totaloperatingrevenue",
        "operatingcost",
        "totaloperatingcost",
    ]:
        raw[col] = pd.to_numeric(raw[col], errors="coerce")
    raw = raw.dropna(subset=["symbol", "enddate", "infopubldate"])
    return raw.sort_values(["symbol", "enddate", "infopubldate", "id"])


def _series_at(raw: pd.DataFrame, iso_date: str, cfg: dict[str, Any]) -> pd.Series:
    signal_date = pd.Timestamp(iso_date)
    frame = raw[(raw["infopubldate"] <= signal_date) & (raw["enddate"] <= signal_date)]
    if cfg.get("ifmerged") is not None:
        frame = frame[frame["ifmerged"] == float(cfg["ifmerged"])]
    if cfg.get("ifadjusted") is not None:
        frame = frame[frame["ifadjusted"] == float(cfg["ifadjusted"])]
    if frame.empty:
        return pd.Series(dtype=float, name=iso_date)

    latest_version = frame.drop_duplicates(["symbol", "enddate"], keep="last")
    latest_report = latest_version.drop_duplicates(["symbol"], keep="last")
    revenue = latest_report[cfg["revenue"]].astype(float)
    cost = latest_report[cfg["cost"]].astype(float)
    value = (revenue - cost) / revenue
    value = value.where(revenue > 0)
    value.index = latest_report["symbol"].astype(str)
    value.name = iso_date
    return value


def build_candidate_matrices(raw: pd.DataFrame, dates: list[str], candidates: list[str]) -> None:
    builder = MatrixBuilder(PROJECT_ROOT / ".data/matrix")
    for candidate in candidates:
        cfg = CANDIDATES[candidate]
        rows = {
            _compact_to_iso(compact): _series_at(raw, _compact_to_iso(compact), cfg)
            for compact in dates
        }
        matrix_df = pd.DataFrame.from_dict(rows, orient="index")
        matrix_df.index = pd.Index(matrix_df.index, name="date")
        matrix_df.columns = pd.Index(matrix_df.columns.astype(str), name="symbol")
        matrix_df = matrix_df.sort_index().sort_index(axis=1)
        matrix_name = _matrix_name(candidate)
        builder.build_temp_frame(
            matrix_df=matrix_df,
            matrix_name=matrix_name,
            md_meta={
                "matrix_source": "gild.cn_eq_stock_fininfo/is/ttm",
                "transform_desc": f"WHF GPM Gild fallback candidate {candidate}",
                "derivation": (
                    f"At each smoke date T, filter infopubldate<=T and enddate<=T, "
                    f"keep latest PIT version per report period and latest report per stock, "
                    f"then compute ({cfg['revenue']} - {cfg['cost']}) / {cfg['revenue']}."
                ),
                "raw_path": ".data/raw/gild/cn_eq_stock_fininfo/is/ttm/{year}.parquet",
                "raw_fields": [
                    "secucode",
                    "enddate",
                    "infopubldate",
                    "ifmerged",
                    "ifadjusted",
                    cfg["revenue"],
                    cfg["cost"],
                ],
                "extract_snippet": "PIT latest visible TTM report per stock, formula GPM=(sales-cost)/sales",
                "scope": "A 股全市场",
                "frequency": "1d",
                "known_limitations": [
                    "Research-owned candidate matrix for WHF GPM smoke only",
                    "Gild finance is fallback/cross-check for this F2 migration; RQ remains primary source",
                    f"currently built smoke dates: {', '.join(dates)}",
                    "standard 入库前若采用该方向，需迁移为稳定 data pipeline 或改为 base field matrix 依赖",
                ],
                "research_project": "factor/research/panyue/legacy_whf_factors_daily",
            },
            owner_code="LEGACY_WHF_FACTORS_DAILY",
            rebuild_hint=(
                ".venv/bin/python3 factor/research/panyue/legacy_whf_factors_daily/"
                "exploration/gpm_gild_candidate_audit.py"
            ),
            upstream_matrices=[],
            user="agent",
            version="v1",
        )
        print(f"built {matrix_name} shape={matrix_df.shape}", flush=True)


def _read_legacy(compact: str) -> pd.Series:
    path = TRANS_ROOT / FACTOR_CODE / SCOPE / f"{compact}.csv"
    if not path.exists():
        raise FileNotFoundError(path)
    df = pd.read_csv(path, header=None, names=["symbol", "legacy"])
    s = pd.to_numeric(df["legacy"], errors="coerce")
    s.index = df["symbol"].astype(str)
    s.index.name = "symbol"
    return s


def _corr(aqh: pd.Series, legacy: pd.Series, min_valid: int) -> tuple[float, int, float]:
    common = aqh.index.intersection(legacy.index)
    x = pd.to_numeric(aqh.reindex(common), errors="coerce").astype(float)
    y = pd.to_numeric(legacy.reindex(common), errors="coerce").astype(float)
    valid = x.notna() & y.notna()
    n_valid = int(valid.sum())
    if n_valid < min_valid:
        return math.nan, n_valid, math.nan
    return float(x[valid].corr(y[valid])), n_valid, float((x[valid] - y[valid]).abs().mean())


def audit_candidate_matrices(dates: list[str], candidates: list[str], min_valid: int) -> list[dict[str, Any]]:
    adapter = MatrixAdapter(code_style="wind", auto_update=False)
    results: list[dict[str, Any]] = []
    for candidate in candidates:
        matrix_name = _matrix_name(candidate)
        frame = adapter.get_matrix(matrix_name, warn_stale=False)
        for compact in dates:
            iso = _compact_to_iso(compact)
            legacy = _read_legacy(compact)
            aqh = pd.to_numeric(frame.loc[iso].reindex(legacy.index), errors="coerce")
            corr, n_valid, mae = _corr(aqh, legacy, min_valid)
            status = "pass" if n_valid >= min_valid and corr > THRESHOLD else "fail"
            if n_valid < min_valid:
                status = "too_few_valid"
            residual = (aqh - legacy).abs().dropna().sort_values(ascending=False)
            top = []
            for symbol in residual.head(10).index:
                top.append(
                    {
                        "symbol": str(symbol),
                        "aqh": float(aqh.loc[symbol]),
                        "legacy": float(legacy.loc[symbol]),
                        "diff": float(aqh.loc[symbol] - legacy.loc[symbol]),
                        "abs_diff": float(residual.loc[symbol]),
                    }
                )
            results.append(
                {
                    "factor_code": FACTOR_CODE,
                    "candidate": candidate,
                    "matrix_name": matrix_name,
                    "date": compact,
                    "scope": SCOPE,
                    "status": status,
                    "threshold": THRESHOLD,
                    "corr": corr,
                    "mae": mae,
                    "n_valid": n_valid,
                    "aqh_nan": int(aqh.isna().sum()),
                    "legacy_nan": int(legacy.isna().sum()),
                    "top_outliers_json": json.dumps(top, ensure_ascii=False),
                }
            )
            print(f"{candidate} {compact} {status} corr={corr} n={n_valid}", flush=True)
    return results


def write_outputs(results: list[dict[str, Any]], out_prefix: str) -> None:
    csv_path = Path(f"{out_prefix}.csv")
    json_path = Path(f"{out_prefix}.json")
    fieldnames = [
        "factor_code",
        "candidate",
        "matrix_name",
        "date",
        "scope",
        "status",
        "threshold",
        "corr",
        "mae",
        "n_valid",
        "aqh_nan",
        "legacy_nan",
        "top_outliers_json",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    json_path.write_bytes(json.dumps(results, ensure_ascii=False, indent=2).encode("utf-8"))
    print(f"results_csv {csv_path}", flush=True)
    print(f"results_json {json_path}", flush=True)


def main() -> int:
    args = parse_args()
    candidates = sorted(args.candidate or CANDIDATES)
    unknown = sorted(set(candidates) - set(CANDIDATES))
    if unknown:
        raise ValueError(f"unknown candidates: {unknown}")
    dates = sorted(args.dates or _target_dates())
    if not dates:
        raise ValueError("no smoke dates")

    started = time.perf_counter()
    if not args.skip_build:
        years = {int(date[:4]) for date in dates}
        years.update(year - 1 for year in list(years))
        raw = _read_raw(years)
        print(f"raw rows={len(raw)} years={sorted(years)}", flush=True)
        build_candidate_matrices(raw, dates, candidates)

    results = audit_candidate_matrices(dates, candidates, args.min_valid)
    write_outputs(results, args.out_prefix)

    by_candidate: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        rows = [r for r in results if r["candidate"] == candidate]
        corrs = [float(r["corr"]) for r in rows if math.isfinite(float(r["corr"]))]
        by_candidate[candidate] = {
            "tested": len(rows),
            "pass": sum(r["status"] == "pass" for r in rows),
            "min_corr": min(corrs) if corrs else math.nan,
            "median_corr": float(pd.Series(corrs).median()) if corrs else math.nan,
        }
    print("summary", json.dumps(by_candidate, ensure_ascii=False, sort_keys=True), flush=True)
    print("elapsed_sec", round(time.perf_counter() - started, 3), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
