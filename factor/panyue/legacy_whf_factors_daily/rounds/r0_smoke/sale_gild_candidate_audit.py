"""Audit SALE growth factors against Gild PIT income-statement candidates.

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
RAW_IS_ROOT = PROJECT_ROOT / ".data/raw/gild/cn_eq_stock_fininfo/is"
TRANS_ROOT = Path.home() / "Downloads/trans"
SCOPE = "n_raw"
THRESHOLD = 0.90
OWNER_CODE = "LEGACY_WHF_FACTORS_DAILY"

FACTOR_CODES = (
    "SALE_G_YOY_SLHTZB",
    "SALE_Q_G_YOY_SLHTZB",
)

DATASET_META = {
    "pit": {
        "root": RAW_IS_ROOT / "pit",
        "symbol_col": "secu_code",
        "raw_path": ".data/raw/gild/cn_eq_stock_fininfo/is/pit/{year}.parquet",
        "source": "gild.cn_eq_stock_fininfo/is/pit",
    },
    "q": {
        "root": RAW_IS_ROOT / "q",
        "symbol_col": "secucode",
        "raw_path": ".data/raw/gild/cn_eq_stock_fininfo/is/q/{year}.parquet",
        "source": "gild.cn_eq_stock_fininfo/is/q",
    },
}

BASE_COLUMNS = [
    "enddate",
    "infopubldate",
    "ifmerged",
    "ifadjusted",
    "id",
    "operatingrevenue",
    "totaloperatingrevenue",
]

CANDIDATES: dict[str, dict[str, Any]] = {
    "sale_g_yoy_pit_oprev_cum_formal": {
        "factor_code": "SALE_G_YOY_SLHTZB",
        "dataset": "pit",
        "mode": "cum_yoy",
        "field": "operatingrevenue",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "sale_g_yoy_pit_totalrev_cum_formal": {
        "factor_code": "SALE_G_YOY_SLHTZB",
        "dataset": "pit",
        "mode": "cum_yoy",
        "field": "totaloperatingrevenue",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "sale_g_yoy_pit_oprev_cum_all_versions": {
        "factor_code": "SALE_G_YOY_SLHTZB",
        "dataset": "pit",
        "mode": "cum_yoy",
        "field": "operatingrevenue",
        "ifmerged": 1,
        "ifadjusted": None,
    },
    "sale_g_yoy_pit_totalrev_cum_all_versions": {
        "factor_code": "SALE_G_YOY_SLHTZB",
        "dataset": "pit",
        "mode": "cum_yoy",
        "field": "totaloperatingrevenue",
        "ifmerged": 1,
        "ifadjusted": None,
    },
    "sale_q_g_yoy_q_oprev_formal": {
        "factor_code": "SALE_Q_G_YOY_SLHTZB",
        "dataset": "q",
        "mode": "single_q_yoy",
        "field": "operatingrevenue",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "sale_q_g_yoy_q_totalrev_formal": {
        "factor_code": "SALE_Q_G_YOY_SLHTZB",
        "dataset": "q",
        "mode": "single_q_yoy",
        "field": "totaloperatingrevenue",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "sale_q_g_yoy_q_oprev_all_versions": {
        "factor_code": "SALE_Q_G_YOY_SLHTZB",
        "dataset": "q",
        "mode": "single_q_yoy",
        "field": "operatingrevenue",
        "ifmerged": 1,
        "ifadjusted": None,
    },
    "sale_q_g_yoy_q_totalrev_all_versions": {
        "factor_code": "SALE_Q_G_YOY_SLHTZB",
        "dataset": "q",
        "mode": "single_q_yoy",
        "field": "totaloperatingrevenue",
        "ifmerged": 1,
        "ifadjusted": None,
    },
    "sale_q_g_yoy_pit_oprev_qdiff_formal": {
        "factor_code": "SALE_Q_G_YOY_SLHTZB",
        "dataset": "pit",
        "mode": "qdiff_yoy",
        "field": "operatingrevenue",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "sale_q_g_yoy_pit_totalrev_qdiff_formal": {
        "factor_code": "SALE_Q_G_YOY_SLHTZB",
        "dataset": "pit",
        "mode": "qdiff_yoy",
        "field": "totaloperatingrevenue",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "sale_q_g_yoy_pit_oprev_qdiff_all_versions": {
        "factor_code": "SALE_Q_G_YOY_SLHTZB",
        "dataset": "pit",
        "mode": "qdiff_yoy",
        "field": "operatingrevenue",
        "ifmerged": 1,
        "ifadjusted": None,
    },
    "sale_q_g_yoy_pit_totalrev_qdiff_all_versions": {
        "factor_code": "SALE_Q_G_YOY_SLHTZB",
        "dataset": "pit",
        "mode": "qdiff_yoy",
        "field": "totaloperatingrevenue",
        "ifmerged": 1,
        "ifadjusted": None,
    },
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build/audit Gild SALE growth candidate temp matrices.")
    parser.add_argument("--dates", nargs="*", default=None, help="Smoke dates YYYYMMDD.")
    parser.add_argument("--candidate", nargs="*", default=None, help="Optional candidate names.")
    parser.add_argument("--factor", nargs="*", default=None, help="Optional factor codes.")
    parser.add_argument("--skip-build", action="store_true", help="Only audit existing temp matrices.")
    parser.add_argument("--min-valid", type=int, default=10)
    parser.add_argument(
        "--out-prefix",
        default=str(PROJECT / "exploration/sale_gild_candidate_audit_n_raw_20dates_20260607"),
    )
    return parser.parse_args()


def _compact_to_iso(compact: str) -> str:
    compact = str(compact).replace("-", "")
    return f"{compact[:4]}-{compact[4:6]}-{compact[6:]}"


def _target_dates_for_factor(factor_code: str) -> list[str]:
    scope_dir = TRANS_ROOT / factor_code / SCOPE
    return sorted(path.stem for path in scope_dir.glob("*.csv"))


def _matrix_name(candidate: str) -> str:
    return f"temp_gild_cn_eq_stock_growth_1d_{candidate}"


def _read_raw(dataset: str, years: set[int]) -> pd.DataFrame:
    meta = DATASET_META[dataset]
    symbol_col = str(meta["symbol_col"])
    columns = [symbol_col, *BASE_COLUMNS]
    frames: list[pd.DataFrame] = []
    for path in sorted(Path(meta["root"]).glob("*.parquet")):
        if not path.stem.isdigit():
            continue
        year = int(path.stem)
        if year not in years:
            continue
        part = pd.read_parquet(path, columns=columns)
        if not part.empty:
            frames.append(part)
    if not frames:
        raise FileNotFoundError(f"no Gild {dataset} raw partitions for years={sorted(years)}")

    raw = pd.concat(frames, ignore_index=True)
    raw["symbol"] = raw[symbol_col].map(lambda x: normalize_symbol(str(x).zfill(6), "stock"))
    raw["enddate"] = pd.to_datetime(raw["enddate"], errors="coerce").dt.normalize()
    raw["infopubldate"] = pd.to_datetime(raw["infopubldate"], errors="coerce").dt.normalize()
    raw["ifmerged"] = pd.to_numeric(raw["ifmerged"], errors="coerce")
    raw["ifadjusted"] = pd.to_numeric(raw["ifadjusted"], errors="coerce")
    raw["id"] = pd.to_numeric(raw["id"], errors="coerce")
    for col in ["operatingrevenue", "totaloperatingrevenue"]:
        raw[col] = pd.to_numeric(raw[col], errors="coerce")
    raw = raw.dropna(subset=["symbol", "enddate", "infopubldate"])
    return raw.sort_values(["symbol", "enddate", "infopubldate", "id"])


def _latest_visible_reports(raw: pd.DataFrame, iso_date: str, cfg: dict[str, Any]) -> pd.DataFrame:
    signal_date = pd.Timestamp(iso_date)
    frame = raw[(raw["infopubldate"] <= signal_date) & (raw["enddate"] <= signal_date)]
    if cfg.get("ifmerged") is not None:
        frame = frame[frame["ifmerged"] == float(cfg["ifmerged"])]
    if cfg.get("ifadjusted") is not None:
        frame = frame[frame["ifadjusted"] == float(cfg["ifadjusted"])]
    if frame.empty:
        return frame

    latest = frame.drop_duplicates(["symbol", "enddate"], keep="last")
    return latest.sort_values(["symbol", "enddate"], ascending=[True, False])


def _select_offset(latest: pd.DataFrame, offset: int) -> pd.DataFrame:
    if latest.empty:
        return latest
    ranked = latest.assign(_offset=latest.groupby("symbol", sort=False).cumcount())
    return ranked[ranked["_offset"] == offset].set_index("symbol", drop=False)


def _growth(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    common = numerator.index.intersection(denominator.index)
    current = pd.to_numeric(numerator.reindex(common), errors="coerce").astype(float)
    base = pd.to_numeric(denominator.reindex(common), errors="coerce").astype(float)
    value = (current - base) / base.abs()
    value = value.where(base.abs() > 0)
    return value


def _qdiff_value(latest: pd.DataFrame, field: str, offset: int) -> pd.Series:
    current = _select_offset(latest, offset)
    previous = _select_offset(latest, offset + 1)
    if current.empty:
        return pd.Series(dtype=float)

    value = pd.to_numeric(current[field], errors="coerce").astype(float)
    enddate = pd.to_datetime(current["enddate"], errors="coerce")
    is_q1 = (enddate.dt.month == 3) & (enddate.dt.day == 31)
    if not previous.empty:
        previous_value = pd.to_numeric(previous[field], errors="coerce").astype(float)
        subtract_idx = value.index[~is_q1.to_numpy()]
        value.loc[subtract_idx] = value.loc[subtract_idx] - previous_value.reindex(subtract_idx)
    else:
        value.loc[~is_q1.to_numpy()] = math.nan
    return value


def _series_at(raw: pd.DataFrame, iso_date: str, cfg: dict[str, Any]) -> pd.Series:
    latest = _latest_visible_reports(raw, iso_date, cfg)
    field = str(cfg["field"])
    mode = str(cfg["mode"])
    if mode in {"cum_yoy", "single_q_yoy"}:
        current = _select_offset(latest, 0)
        base = _select_offset(latest, 4)
        if current.empty or base.empty:
            value = pd.Series(dtype=float)
        else:
            value = _growth(current[field], base[field])
    elif mode == "qdiff_yoy":
        value = _growth(_qdiff_value(latest, field, 0), _qdiff_value(latest, field, 4))
    else:
        raise ValueError(f"unknown mode: {mode}")
    value.name = iso_date
    value.index.name = "symbol"
    return value


def build_candidate_matrices(
    raw_by_dataset: dict[str, pd.DataFrame],
    dates_by_factor: dict[str, list[str]],
    candidates: list[str],
) -> None:
    builder = MatrixBuilder(PROJECT_ROOT / ".data/matrix")
    for candidate in candidates:
        cfg = CANDIDATES[candidate]
        dates = dates_by_factor[str(cfg["factor_code"])]
        raw = raw_by_dataset[str(cfg["dataset"])]
        rows = {
            _compact_to_iso(compact): _series_at(raw, _compact_to_iso(compact), cfg)
            for compact in dates
        }
        matrix_df = pd.DataFrame.from_dict(rows, orient="index")
        matrix_df.index = pd.Index(matrix_df.index, name="date")
        matrix_df.columns = pd.Index(matrix_df.columns.astype(str), name="symbol")
        matrix_df = matrix_df.sort_index().sort_index(axis=1)
        matrix_name = _matrix_name(candidate)
        dataset_meta = DATASET_META[str(cfg["dataset"])]
        builder.build_temp_frame(
            matrix_df=matrix_df,
            matrix_name=matrix_name,
            md_meta={
                "matrix_source": dataset_meta["source"],
                "transform_desc": f"WHF SALE growth Gild candidate {candidate}",
                "derivation": (
                    f"At each smoke date T, filter infopubldate<=T and enddate<=T, "
                    f"keep latest PIT version per report period and stock, sort report periods "
                    f"descending, then compute {cfg['mode']} with {cfg['field']}."
                ),
                "raw_path": dataset_meta["raw_path"],
                "raw_fields": [
                    dataset_meta["symbol_col"],
                    "enddate",
                    "infopubldate",
                    "ifmerged",
                    "ifadjusted",
                    cfg["field"],
                ],
                "extract_snippet": "PIT latest visible report sequence per stock, WHF Growth_YOY/Growth_Q_YOY candidate",
                "scope": "A share all market",
                "frequency": "1d",
                "known_limitations": [
                    "Research-owned candidate matrix for WHF SALE smoke only",
                    "Gild finance is fallback/cross-check for this F2 migration; RQ remains primary source",
                    f"currently built smoke dates: {', '.join(dates)}",
                    "standard package must replace this with stable data pipeline or base field matrix dependencies",
                ],
                "research_project": "factor/research/panyue/legacy_whf_factors_daily",
            },
            owner_code=OWNER_CODE,
            rebuild_hint=(
                ".venv/bin/python3 factor/research/panyue/legacy_whf_factors_daily/"
                "exploration/sale_gild_candidate_audit.py"
            ),
            upstream_matrices=[],
            user="agent",
            version="v1",
        )
        print(f"built {matrix_name} shape={matrix_df.shape}", flush=True)


def _read_legacy(factor_code: str, compact: str) -> pd.Series:
    path = TRANS_ROOT / factor_code / SCOPE / f"{compact}.csv"
    if not path.exists():
        raise FileNotFoundError(path)
    df = pd.read_csv(path, header=None, names=["symbol", "legacy"])
    values = pd.to_numeric(df["legacy"], errors="coerce")
    values.index = df["symbol"].astype(str)
    values.index.name = "symbol"
    return values


def _corr(aqh: pd.Series, legacy: pd.Series, min_valid: int) -> tuple[float, int, float]:
    common = aqh.index.intersection(legacy.index)
    x = pd.to_numeric(aqh.reindex(common), errors="coerce").astype(float)
    y = pd.to_numeric(legacy.reindex(common), errors="coerce").astype(float)
    valid = x.notna() & y.notna()
    n_valid = int(valid.sum())
    if n_valid < min_valid:
        return math.nan, n_valid, math.nan
    return float(x[valid].corr(y[valid])), n_valid, float((x[valid] - y[valid]).abs().mean())


def _drop_corrs(aqh: pd.Series, legacy: pd.Series, min_valid: int) -> dict[str, float]:
    common = aqh.index.intersection(legacy.index)
    x = pd.to_numeric(aqh.reindex(common), errors="coerce").astype(float)
    y = pd.to_numeric(legacy.reindex(common), errors="coerce").astype(float)
    valid = x.notna() & y.notna()
    x = x[valid]
    y = y[valid]
    residual = (x - y).abs().sort_values(ascending=False)
    out: dict[str, float] = {}
    for n_drop in (1, 5, 10, 20):
        keep = residual.index[n_drop:]
        out[f"drop{n_drop}_corr"] = (
            float(x.reindex(keep).corr(y.reindex(keep)))
            if len(keep) >= min_valid
            else math.nan
        )
    return out


def audit_candidate_matrices(
    dates_by_factor: dict[str, list[str]],
    candidates: list[str],
    min_valid: int,
) -> list[dict[str, Any]]:
    adapter = MatrixAdapter(code_style="wind", auto_update=False)
    results: list[dict[str, Any]] = []
    for candidate in candidates:
        cfg = CANDIDATES[candidate]
        factor_code = str(cfg["factor_code"])
        matrix_name = _matrix_name(candidate)
        frame = adapter.get_matrix(matrix_name, warn_stale=False)
        for compact in dates_by_factor[factor_code]:
            iso = _compact_to_iso(compact)
            legacy = _read_legacy(factor_code, compact)
            aqh = pd.to_numeric(frame.loc[iso].reindex(legacy.index), errors="coerce")
            corr, n_valid, mae = _corr(aqh, legacy, min_valid)
            status = "pass" if n_valid >= min_valid and corr > THRESHOLD else "fail"
            if n_valid < min_valid:
                status = "too_few_valid"
            drop_corrs = _drop_corrs(aqh, legacy, min_valid)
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
                    "factor_code": factor_code,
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
                    **drop_corrs,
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
        "drop1_corr",
        "drop5_corr",
        "drop10_corr",
        "drop20_corr",
        "top_outliers_json",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    json_path.write_bytes(json.dumps(results, ensure_ascii=False, indent=2).encode("utf-8"))
    print(f"results_csv {csv_path}", flush=True)
    print(f"results_json {json_path}", flush=True)


def _summarize(results: list[dict[str, Any]], candidates: list[str]) -> dict[str, dict[str, Any]]:
    summary: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        rows = [r for r in results if r["candidate"] == candidate]
        corrs = [float(r["corr"]) for r in rows if math.isfinite(float(r["corr"]))]
        summary[candidate] = {
            "factor_code": CANDIDATES[candidate]["factor_code"],
            "tested": len(rows),
            "pass": sum(r["status"] == "pass" for r in rows),
            "min_corr": min(corrs) if corrs else math.nan,
            "median_corr": float(pd.Series(corrs).median()) if corrs else math.nan,
            "best_drop1_min_corr": (
                min(float(r["drop1_corr"]) for r in rows if math.isfinite(float(r["drop1_corr"])))
                if any(math.isfinite(float(r["drop1_corr"])) for r in rows)
                else math.nan
            ),
        }
    return summary


def main() -> int:
    args = parse_args()
    requested_factors = sorted(args.factor or FACTOR_CODES)
    unknown_factors = sorted(set(requested_factors) - set(FACTOR_CODES))
    if unknown_factors:
        raise ValueError(f"unknown factors: {unknown_factors}")

    candidates = sorted(args.candidate or CANDIDATES)
    unknown = sorted(set(candidates) - set(CANDIDATES))
    if unknown:
        raise ValueError(f"unknown candidates: {unknown}")
    candidates = [c for c in candidates if CANDIDATES[c]["factor_code"] in requested_factors]
    if not candidates:
        raise ValueError("no candidates after factor filter")

    dates_by_factor = {
        factor: sorted(str(d).replace("-", "") for d in (args.dates or _target_dates_for_factor(factor)))
        for factor in requested_factors
    }
    for factor, dates in dates_by_factor.items():
        if not dates:
            raise ValueError(f"no smoke dates for {factor}")

    started = time.perf_counter()
    if not args.skip_build:
        years = {int(date[:4]) + delta for dates in dates_by_factor.values() for date in dates for delta in (-2, -1, 0)}
        datasets = sorted({str(CANDIDATES[c]["dataset"]) for c in candidates})
        raw_by_dataset = {dataset: _read_raw(dataset, years) for dataset in datasets}
        for dataset, raw in raw_by_dataset.items():
            print(f"raw {dataset} rows={len(raw)} years={sorted(years)}", flush=True)
        build_candidate_matrices(raw_by_dataset, dates_by_factor, candidates)

    results = audit_candidate_matrices(dates_by_factor, candidates, args.min_valid)
    write_outputs(results, args.out_prefix)
    print("summary", json.dumps(_summarize(results, candidates), ensure_ascii=False, sort_keys=True), flush=True)
    print("elapsed_sec", round(time.perf_counter() - started, 3), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
