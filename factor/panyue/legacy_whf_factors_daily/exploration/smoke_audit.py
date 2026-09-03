"""F2 smoke anchor audit for migrated WHF factors.

This script compares AQH BaseFactor output against the legacy smoke files in
~/Downloads/trans. It is intentionally research-local: it does not write cache
or matrix files, and only consumes matrix data through MatrixAdapter.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import time
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.matrix import MatrixAdapter
from quant_core.factor import Dependency, execute_factor
from quant_core.factor.factor_class_registry import load_factor_classes


PROJECT_ROOT = Path(__file__).resolve().parents[5]
PROJECT = PROJECT_ROOT / "factor/research/panyue/legacy_whf_factors_daily"
FACTOR_PY = PROJECT / "exploration/factor.py"
INVENTORY_CSV = PROJECT / "exploration/factor_inventory.csv"
TRANS_ROOT = Path.home() / "Downloads/trans"

SMOKE_GATE_DEFAULT = 0.90
SMOKE_GATE_VALUE = 0.80
SMOKE_GATE_FUND = 0.70
FUNDAMENTAL_STYLES = {"fund"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit F2 migrated factors against legacy smoke anchors.")
    parser.add_argument("--dates", nargs="+", default=["20150626"], help="Smoke dates, e.g. 20150626 20180626.")
    parser.add_argument("--scope", default="n_raw", choices=["n_raw"], help="Legacy smoke scope. Currently n_raw only.")
    parser.add_argument("--filter", nargs="*", default=None, help="Optional factor_code filter list.")
    parser.add_argument("--limit", type=int, default=0, help="Limit audited factors after filtering.")
    parser.add_argument("--min-valid", type=int, default=10, help="Minimum paired non-NaN observations for corr gate.")
    parser.add_argument(
        "--outlier-drops",
        default="1,5,10,20",
        help="Comma-separated outlier counts to drop for exception diagnostics; empty disables.",
    )
    parser.add_argument(
        "--outlier-modes",
        nargs="+",
        default=["resid", "legacy_abs", "aqh_abs"],
        choices=["resid", "legacy_abs", "aqh_abs"],
        help="Outlier ranking modes for ablation diagnostics.",
    )
    parser.add_argument("--outlier-top", type=int, default=10, help="Top residual outliers stored in JSON output.")
    parser.add_argument("--out-prefix", default="", help="Optional output prefix. Default derives from scope/dates.")
    parser.add_argument("--progress-every", type=int, default=1, help="Print progress every N factor-date jobs.")
    return parser.parse_args()


def parse_outlier_drops(text: str) -> list[int]:
    drops: list[int] = []
    for item in (text or "").split(","):
        item = item.strip()
        if not item:
            continue
        value = int(item)
        if value < 0:
            raise ValueError(f"outlier drop count must be non-negative, got {value}")
        drops.append(value)
    return sorted(set(drops))


def read_inventory() -> dict[str, dict[str, str]]:
    rows: dict[str, dict[str, str]] = {}
    with INVENTORY_CSV.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            rows[row["factor_code"]] = row
    return rows


def normalize_date(date_text: str) -> tuple[str, str]:
    compact = date_text.replace("-", "")
    if len(compact) != 8 or not compact.isdigit():
        raise ValueError(f"date must be YYYYMMDD or YYYY-MM-DD, got {date_text!r}")
    return compact, f"{compact[:4]}-{compact[4:6]}-{compact[6:]}"


def read_legacy_series(factor_code: str, scope: str, compact_date: str) -> pd.Series:
    path = TRANS_ROOT / factor_code / scope / f"{compact_date}.csv"
    if not path.exists():
        raise FileNotFoundError(path)
    df = pd.read_csv(path, header=None, names=["symbol", "legacy"])
    series = pd.to_numeric(df["legacy"], errors="coerce")
    series.index = df["symbol"].astype(str)
    series.index.name = "symbol"
    return series


def threshold_for(row: dict[str, str]) -> float:
    code = row["factor_code"]
    style = row.get("style", "")
    reason = row.get("reason", "")
    if style in FUNDAMENTAL_STYLES or code.startswith("FUND_"):
        return SMOKE_GATE_FUND
    if "mkt.cn_eq_stock_val" in reason:
        return SMOKE_GATE_VALUE
    return SMOKE_GATE_DEFAULT


def make_loader(ids: list[str], factor_cls: type) -> Any:
    adapter = MatrixAdapter(code_style="wind", auto_update=False)
    preserve_fields = {
        dep.field
        for dep in getattr(factor_cls.definition(), "dependencies", ())
        if isinstance(dep, Dependency) and getattr(dep, "preserve_columns", False)
    }
    cache: dict[str, pd.DataFrame] = {}

    def loader(field: str) -> pd.DataFrame:
        cached = cache.get(field)
        if cached is not None:
            return cached
        keep_all_columns = (
            field in preserve_fields
            or "trading_calendar" in field
            or field.startswith("wind_cn_eq_index_")
        )
        columns = None if keep_all_columns else ids
        frame = adapter.get_matrix(field, columns=columns, warn_stale=False)
        cache[field] = frame
        return frame

    setattr(loader, "_aqh_matrix_root", adapter.matrix_root)
    setattr(loader, "_aqh_code_style", adapter.code_style)
    setattr(loader, "_aqh_matrix_adapter", adapter)
    return loader


def _corr_pair(x: pd.Series, y: pd.Series, min_valid: int) -> tuple[float, int]:
    valid = x.notna() & y.notna()
    n_valid = int(valid.sum())
    if n_valid < min_valid:
        return math.nan, n_valid
    return float(x[valid].corr(y[valid])), n_valid


def _rank_outliers(x: pd.Series, y: pd.Series, mode: str) -> pd.Series:
    if mode == "resid":
        return (x - y).abs()
    if mode == "legacy_abs":
        return y.abs()
    if mode == "aqh_abs":
        return x.abs()
    raise ValueError(f"unsupported outlier mode: {mode}")


def outlier_diagnostics(
    aqh: pd.Series,
    legacy: pd.Series,
    *,
    min_valid: int,
    drops: list[int],
    modes: list[str],
    top_n: int,
) -> dict[str, Any]:
    common = aqh.index.intersection(legacy.index)
    x = pd.to_numeric(aqh.reindex(common), errors="coerce").astype(float)
    y = pd.to_numeric(legacy.reindex(common), errors="coerce").astype(float)
    valid = x.notna() & y.notna()
    x = x[valid]
    y = y[valid]
    base_corr, n_valid = _corr_pair(x, y, min_valid)

    drop_corrs: dict[str, dict[str, Any]] = {}
    best_mode = ""
    best_drop = 0
    best_corr = math.nan
    best_delta = math.nan
    for mode in modes:
        scores = _rank_outliers(x, y, mode).sort_values(ascending=False)
        for drop in drops:
            if drop <= 0:
                corr, n_after = base_corr, n_valid
            elif len(scores) <= max(min_valid, drop):
                corr, n_after = math.nan, max(0, len(scores) - drop)
            else:
                keep = scores.index[drop:]
                corr, n_after = _corr_pair(x.reindex(keep), y.reindex(keep), min_valid)
            key = f"{mode}_drop{drop}"
            delta = corr - base_corr if math.isfinite(corr) and math.isfinite(base_corr) else math.nan
            drop_corrs[key] = {"corr": corr, "delta": delta, "n_valid": int(n_after)}
            if math.isfinite(delta) and (not math.isfinite(best_delta) or delta > best_delta):
                best_mode = mode
                best_drop = drop
                best_corr = corr
                best_delta = delta

    residual = (x - y).abs().sort_values(ascending=False)
    top_outliers: list[dict[str, Any]] = []
    for symbol in residual.head(max(top_n, 0)).index:
        aqh_value = float(x.loc[symbol])
        legacy_value = float(y.loc[symbol])
        top_outliers.append(
            {
                "symbol": str(symbol),
                "aqh": aqh_value,
                "legacy": legacy_value,
                "diff": aqh_value - legacy_value,
                "abs_diff": float(residual.loc[symbol]),
                "aqh_abs": abs(aqh_value),
                "legacy_abs": abs(legacy_value),
            }
        )

    return {
        "best_drop_mode": best_mode,
        "best_drop_n": int(best_drop),
        "best_drop_corr": best_corr,
        "best_drop_delta": best_delta,
        "drop_corrs_json": json.dumps(drop_corrs, ensure_ascii=False, sort_keys=True),
        "top_outliers_json": json.dumps(top_outliers, ensure_ascii=False),
    }


def audit_one(
    factor_cls: type,
    row: dict[str, str],
    *,
    scope: str,
    compact_date: str,
    iso_date: str,
    min_valid: int,
    outlier_drops: list[int],
    outlier_modes: list[str],
    outlier_top: int,
) -> dict[str, Any]:
    factor_code = row["factor_code"]
    threshold = threshold_for(row)
    started = time.perf_counter()
    try:
        legacy = read_legacy_series(factor_code, scope, compact_date)
        ids = list(legacy.index.astype(str))
        loader = make_loader(ids, factor_cls)
        aqh_frame = execute_factor(
            factor_cls,
            ids=ids,
            start=iso_date,
            end=iso_date,
            data_loader=loader,
        )
        if aqh_frame.empty:
            raise ValueError("execute_factor returned empty frame")
        aqh = pd.to_numeric(aqh_frame.iloc[-1], errors="coerce")
        common = aqh.index.intersection(legacy.index)
        x = aqh.reindex(common).astype(float)
        y = legacy.reindex(common).astype(float)
        valid = x.notna() & y.notna()
        n_valid = int(valid.sum())
        corr = float(x[valid].corr(y[valid])) if n_valid >= min_valid else math.nan
        mae = float((x[valid] - y[valid]).abs().mean()) if n_valid else math.nan
        status = "pass" if n_valid >= min_valid and corr > threshold else "fail"
        if n_valid < min_valid:
            status = "too_few_valid"
        diagnostics = outlier_diagnostics(
            aqh,
            legacy,
            min_valid=min_valid,
            drops=outlier_drops,
            modes=outlier_modes,
            top_n=outlier_top,
        )
        return {
            "factor_code": factor_code,
            "date": compact_date,
            "scope": scope,
            "status": status,
            "threshold": threshold,
            "corr": corr,
            "mae": mae,
            "n_common": int(len(common)),
            "n_valid": n_valid,
            "aqh_nan": int(x.isna().sum()),
            "legacy_nan": int(y.isna().sum()),
            "style": row.get("style", ""),
            "elapsed_sec": round(time.perf_counter() - started, 3),
            "error": "",
            **diagnostics,
        }
    except FileNotFoundError as exc:
        return {
            "factor_code": factor_code,
            "date": compact_date,
            "scope": scope,
            "status": "missing_legacy",
            "threshold": threshold,
            "corr": math.nan,
            "mae": math.nan,
            "n_common": 0,
            "n_valid": 0,
            "aqh_nan": 0,
            "legacy_nan": 0,
            "style": row.get("style", ""),
            "elapsed_sec": round(time.perf_counter() - started, 3),
            "error": f"{type(exc).__name__}: {exc}",
            "best_drop_mode": "",
            "best_drop_n": 0,
            "best_drop_corr": math.nan,
            "best_drop_delta": math.nan,
            "drop_corrs_json": "{}",
            "top_outliers_json": "[]",
        }
    except Exception as exc:  # noqa: BLE001 - audit rows should keep going.
        return {
            "factor_code": factor_code,
            "date": compact_date,
            "scope": scope,
            "status": "error",
            "threshold": threshold,
            "corr": math.nan,
            "mae": math.nan,
            "n_common": 0,
            "n_valid": 0,
            "aqh_nan": 0,
            "legacy_nan": 0,
            "style": row.get("style", ""),
            "elapsed_sec": round(time.perf_counter() - started, 3),
            "error": f"{type(exc).__name__}: {exc}",
            "best_drop_mode": "",
            "best_drop_n": 0,
            "best_drop_corr": math.nan,
            "best_drop_delta": math.nan,
            "drop_corrs_json": "{}",
            "top_outliers_json": "[]",
        }


def write_outputs(results: list[dict[str, Any]], out_prefix: str) -> None:
    csv_path = Path(f"{out_prefix}.csv")
    json_path = Path(f"{out_prefix}.json")
    fieldnames = [
        "factor_code",
        "date",
        "scope",
        "status",
        "threshold",
        "corr",
        "mae",
        "n_common",
        "n_valid",
        "aqh_nan",
        "legacy_nan",
        "style",
        "elapsed_sec",
        "error",
        "best_drop_mode",
        "best_drop_n",
        "best_drop_corr",
        "best_drop_delta",
        "drop_corrs_json",
        "top_outliers_json",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    json_path.write_bytes(json.dumps(results, ensure_ascii=False, indent=2).encode("utf-8"))


def main() -> int:
    args = parse_args()
    outlier_drops = parse_outlier_drops(args.outlier_drops)
    inventory = read_inventory()
    classes = {
        getattr(cls, "factor_code", cls.__name__): cls
        for cls in load_factor_classes(FACTOR_PY)
    }
    selected_codes = [
        code
        for code, row in inventory.items()
        if row.get("replication_status") == "formula_migrated_pending_align"
    ]
    if args.filter:
        wanted = set(args.filter)
        selected_codes = [code for code in selected_codes if code in wanted]
    if args.limit and args.limit > 0:
        selected_codes = selected_codes[: args.limit]

    dates = [normalize_date(date_text) for date_text in args.dates]
    total_jobs = len(selected_codes) * len(dates)
    results: list[dict[str, Any]] = []
    started = time.perf_counter()
    done = 0
    for code in selected_codes:
        factor_cls = classes.get(code)
        if factor_cls is None:
            continue
        row = inventory[code]
        for compact_date, iso_date in dates:
            done += 1
            result = audit_one(
                factor_cls,
                row,
                scope=args.scope,
                compact_date=compact_date,
                iso_date=iso_date,
                min_valid=args.min_valid,
                outlier_drops=outlier_drops,
                outlier_modes=list(args.outlier_modes),
                outlier_top=args.outlier_top,
            )
            results.append(result)
            if args.progress_every and (
                done == 1 or done == total_jobs or done % args.progress_every == 0
            ):
                print(
                    f"[{done}/{total_jobs}] {code} {compact_date} "
                    f"{result['status']} corr={result['corr']} n={result['n_valid']}",
                    flush=True,
                )

    date_part = "_".join(compact for compact, _ in dates)
    selection_part = "all" if not args.filter and not args.limit else f"subset{len(selected_codes)}"
    out_prefix = args.out_prefix or str(
        PROJECT / "exploration" / f"smoke_audit_{args.scope}_{date_part}_{selection_part}"
    )
    write_outputs(results, out_prefix)

    counts = Counter(result["status"] for result in results)
    threshold_counts = Counter(result["threshold"] for result in results)
    print("summary", dict(counts))
    print("threshold_counts", dict(threshold_counts))
    print("results_csv", f"{out_prefix}.csv")
    print("results_json", f"{out_prefix}.json")
    print("elapsed_sec", round(time.perf_counter() - started, 3))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
