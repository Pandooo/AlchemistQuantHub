"""Audit ROA_Q_DELTA factors against Gild PIT financial candidates."""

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
RAW_FIN_ROOT = PROJECT_ROOT / ".data/raw/gild/cn_eq_stock_fininfo"
TRANS_ROOT = Path.home() / "Downloads/trans"
SCOPE = "n_raw"
THRESHOLD = 0.90
OWNER_CODE = "LEGACY_WHF_FACTORS_DAILY"

FACTOR_CODES = (
    "ROA_Q_DELTA_SLHTZB",
    "ROA_EX_Q_DELTA_SLHTZB",
)

DATASET_META = {
    "bs_pit": {
        "root": RAW_FIN_ROOT / "bs/pit",
        "symbol_col": "secu_code",
        "source": "gild.cn_eq_stock_fininfo/bs/pit",
        "raw_path": ".data/raw/gild/cn_eq_stock_fininfo/bs/pit/{year}.parquet",
        "filter_ifmerged": True,
    },
    "is_pit": {
        "root": RAW_FIN_ROOT / "is/pit",
        "symbol_col": "secu_code",
        "source": "gild.cn_eq_stock_fininfo/is/pit",
        "raw_path": ".data/raw/gild/cn_eq_stock_fininfo/is/pit/{year}.parquet",
        "filter_ifmerged": True,
    },
    "is_q": {
        "root": RAW_FIN_ROOT / "is/q",
        "symbol_col": "secucode",
        "source": "gild.cn_eq_stock_fininfo/is/q",
        "raw_path": ".data/raw/gild/cn_eq_stock_fininfo/is/q/{year}.parquet",
        "filter_ifmerged": True,
    },
    "derived_pit": {
        "root": RAW_FIN_ROOT / "derived/pit",
        "symbol_col": "secu_code",
        "source": "gild.cn_eq_stock_fininfo/derived/pit",
        "raw_path": ".data/raw/gild/cn_eq_stock_fininfo/derived/pit/{year}.parquet",
        "filter_ifmerged": False,
    },
}

BASE_COLUMNS = [
    "enddate",
    "infopubldate",
    "ifadjusted",
    "id",
]

CANDIDATES: dict[str, dict[str, Any]] = {
    "roa_q_delta_isq_parent_bs_direct": {
        "factor_code": "ROA_Q_DELTA_SLHTZB",
        "num_dataset": "is_q",
        "num_field": "npparentcompanyowners",
        "num_mode": "single_q",
        "den_dataset": "bs_pit",
        "den_field": "totalassets",
        "den_mode": "direct",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "roa_q_delta_ispit_parent_bs_direct": {
        "factor_code": "ROA_Q_DELTA_SLHTZB",
        "num_dataset": "is_pit",
        "num_field": "npparentcompanyowners",
        "num_mode": "qdiff",
        "den_dataset": "bs_pit",
        "den_field": "totalassets",
        "den_mode": "direct",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "roa_q_delta_isq_parent_bs_avg": {
        "factor_code": "ROA_Q_DELTA_SLHTZB",
        "num_dataset": "is_q",
        "num_field": "npparentcompanyowners",
        "num_mode": "single_q",
        "den_dataset": "bs_pit",
        "den_field": "totalassets",
        "den_mode": "avg_prev",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "roa_q_delta_isq_netprofit_bs_direct": {
        "factor_code": "ROA_Q_DELTA_SLHTZB",
        "num_dataset": "is_q",
        "num_field": "netprofit",
        "num_mode": "single_q",
        "den_dataset": "bs_pit",
        "den_field": "totalassets",
        "den_mode": "direct",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "roa_ex_q_delta_derived_deduct_bs_direct": {
        "factor_code": "ROA_EX_Q_DELTA_SLHTZB",
        "num_dataset": "derived_pit",
        "num_field": "npdeductnonrecurringpl",
        "num_mode": "qdiff",
        "den_dataset": "bs_pit",
        "den_field": "totalassets",
        "den_mode": "direct",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
    "roa_ex_q_delta_derived_deduct_bs_avg": {
        "factor_code": "ROA_EX_Q_DELTA_SLHTZB",
        "num_dataset": "derived_pit",
        "num_field": "npdeductnonrecurringpl",
        "num_mode": "qdiff",
        "den_dataset": "bs_pit",
        "den_field": "totalassets",
        "den_mode": "avg_prev",
        "ifmerged": 1,
        "ifadjusted": 2,
    },
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build/audit Gild ROA delta candidate temp matrices.")
    parser.add_argument("--dates", nargs="*", default=None, help="Smoke dates YYYYMMDD.")
    parser.add_argument("--candidate", nargs="*", default=None, help="Optional candidate names.")
    parser.add_argument("--factor", nargs="*", default=None, help="Optional factor codes.")
    parser.add_argument("--skip-build", action="store_true", help="Only audit existing temp matrices.")
    parser.add_argument("--min-valid", type=int, default=10)
    parser.add_argument(
        "--out-prefix",
        default=str(PROJECT / "exploration/roa_delta_gild_candidate_audit_n_raw_20dates_20260607"),
    )
    return parser.parse_args()


def _compact_to_iso(compact: str) -> str:
    compact = str(compact).replace("-", "")
    return f"{compact[:4]}-{compact[4:6]}-{compact[6:]}"


def _target_dates_for_factor(factor_code: str) -> list[str]:
    scope_dir = TRANS_ROOT / factor_code / SCOPE
    return sorted(path.stem for path in scope_dir.glob("*.csv"))


def _matrix_name(candidate: str) -> str:
    return f"temp_gild_cn_eq_stock_profit_1d_{candidate}"


def _read_raw(dataset: str, years: set[int], fields: set[str]) -> pd.DataFrame:
    meta = DATASET_META[dataset]
    symbol_col = str(meta["symbol_col"])
    columns = [symbol_col, *BASE_COLUMNS, *sorted(fields)]
    if meta.get("filter_ifmerged", False):
        columns.append("ifmerged")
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
    raw["ifadjusted"] = pd.to_numeric(raw["ifadjusted"], errors="coerce")
    raw["id"] = pd.to_numeric(raw["id"], errors="coerce")
    if "ifmerged" in raw.columns:
        raw["ifmerged"] = pd.to_numeric(raw["ifmerged"], errors="coerce")
    for col in fields:
        raw[col] = pd.to_numeric(raw[col], errors="coerce")
    raw = raw.dropna(subset=["symbol", "enddate", "infopubldate"])
    return raw.sort_values(["symbol", "enddate", "infopubldate", "id"])


def _latest_visible_reports(raw: pd.DataFrame, iso_date: str, cfg: dict[str, Any], *, dataset: str) -> pd.DataFrame:
    signal_date = pd.Timestamp(iso_date)
    frame = raw[(raw["infopubldate"] <= signal_date) & (raw["enddate"] <= signal_date)]
    if DATASET_META[dataset].get("filter_ifmerged", False) and cfg.get("ifmerged") is not None:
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


def _num_value(latest: pd.DataFrame, field: str, mode: str, offset: int) -> pd.Series:
    if mode == "single_q":
        selected = _select_offset(latest, offset)
        return pd.to_numeric(selected[field], errors="coerce").astype(float) if not selected.empty else pd.Series(dtype=float)
    if mode == "qdiff":
        return _qdiff_value(latest, field, offset)
    raise ValueError(f"unknown numerator mode: {mode}")


def _den_value(latest: pd.DataFrame, field: str, mode: str, offset: int) -> pd.Series:
    selected = _select_offset(latest, offset)
    if selected.empty:
        return pd.Series(dtype=float)
    value = pd.to_numeric(selected[field], errors="coerce").astype(float)
    if mode == "direct":
        return value
    if mode == "avg_prev":
        previous = _select_offset(latest, offset + 1)
        if previous.empty:
            return value
        previous_value = pd.to_numeric(previous[field], errors="coerce").astype(float)
        return pd.concat([value, previous_value.reindex(value.index)], axis=1).mean(axis=1, skipna=True)
    raise ValueError(f"unknown denominator mode: {mode}")


def _ratio(num: pd.Series, den: pd.Series) -> pd.Series:
    common = num.index.intersection(den.index)
    numerator = pd.to_numeric(num.reindex(common), errors="coerce").astype(float)
    denominator = pd.to_numeric(den.reindex(common), errors="coerce").astype(float)
    value = numerator / denominator
    value = value.where(denominator.abs() > 0)
    return value


def _series_at(raw_by_dataset: dict[str, pd.DataFrame], iso_date: str, cfg: dict[str, Any]) -> pd.Series:
    num_dataset = str(cfg["num_dataset"])
    den_dataset = str(cfg["den_dataset"])
    num_latest = _latest_visible_reports(raw_by_dataset[num_dataset], iso_date, cfg, dataset=num_dataset)
    den_latest = _latest_visible_reports(raw_by_dataset[den_dataset], iso_date, cfg, dataset=den_dataset)
    ratio0 = _ratio(
        _num_value(num_latest, str(cfg["num_field"]), str(cfg["num_mode"]), 0),
        _den_value(den_latest, str(cfg["den_field"]), str(cfg["den_mode"]), 0),
    )
    ratio4 = _ratio(
        _num_value(num_latest, str(cfg["num_field"]), str(cfg["num_mode"]), 4),
        _den_value(den_latest, str(cfg["den_field"]), str(cfg["den_mode"]), 4),
    )
    common = ratio0.index.intersection(ratio4.index)
    value = ratio0.reindex(common) - ratio4.reindex(common)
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
        rows = {
            _compact_to_iso(compact): _series_at(raw_by_dataset, _compact_to_iso(compact), cfg)
            for compact in dates
        }
        matrix_df = pd.DataFrame.from_dict(rows, orient="index")
        matrix_df.index = pd.Index(matrix_df.index, name="date")
        matrix_df.columns = pd.Index(matrix_df.columns.astype(str), name="symbol")
        matrix_df = matrix_df.sort_index().sort_index(axis=1)
        matrix_name = _matrix_name(candidate)
        num_meta = DATASET_META[str(cfg["num_dataset"])]
        den_meta = DATASET_META[str(cfg["den_dataset"])]
        builder.build_temp_frame(
            matrix_df=matrix_df,
            matrix_name=matrix_name,
            md_meta={
                "matrix_source": f"{num_meta['source']} + {den_meta['source']}",
                "transform_desc": f"WHF ROA delta Gild candidate {candidate}",
                "derivation": (
                    f"At each smoke date T, filter infopubldate<=T and enddate<=T, "
                    f"keep latest PIT version per report period and stock; compute "
                    f"{cfg['num_mode']}({cfg['num_field']}) / {cfg['den_mode']}({cfg['den_field']}) "
                    f"at offsets Q0 and Q4, then Q0_ratio - Q4_ratio."
                ),
                "raw_path": f"{num_meta['raw_path']} + {den_meta['raw_path']}",
                "raw_fields": [cfg["num_field"], cfg["den_field"], "enddate", "infopubldate"],
                "extract_snippet": "PIT latest visible report sequence per stock, WHF Growth_Ratio_Q_DELTA candidate",
                "scope": "A share all market",
                "frequency": "1d",
                "known_limitations": [
                    "Research-owned candidate matrix for WHF ROA delta smoke only",
                    "Gild finance is fallback/cross-check for this F2 migration; RQ remains primary source",
                    f"currently built smoke dates: {', '.join(dates)}",
                    "standard package must replace this with stable data pipeline or base field matrix dependencies",
                ],
                "research_project": "factor/research/panyue/legacy_whf_factors_daily",
            },
            owner_code=OWNER_CODE,
            rebuild_hint=(
                ".venv/bin/python3 factor/research/panyue/legacy_whf_factors_daily/"
                "exploration/roa_delta_gild_candidate_audit.py"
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
        fields_by_dataset: dict[str, set[str]] = {}
        for candidate in candidates:
            cfg = CANDIDATES[candidate]
            fields_by_dataset.setdefault(str(cfg["num_dataset"]), set()).add(str(cfg["num_field"]))
            fields_by_dataset.setdefault(str(cfg["den_dataset"]), set()).add(str(cfg["den_field"]))
        raw_by_dataset = {
            dataset: _read_raw(dataset, years, fields)
            for dataset, fields in sorted(fields_by_dataset.items())
        }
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
