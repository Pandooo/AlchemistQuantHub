"""Outlier diagnostics for WHF growth formula candidates.

These audited factors stay in ``needs_migration`` under the updated ordinary
0.90 gate. The script temporarily builds the known candidate BaseFactor class
in memory, compares it with legacy F2 smoke anchors, and writes only
research-local CSV/JSON audit artifacts.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency, execute_factor
from smoke_audit import (
    SMOKE_GATE_DEFAULT,
    make_loader,
    outlier_diagnostics,
    parse_outlier_drops,
    read_legacy_series,
)


PROJECT_ROOT = Path(__file__).resolve().parents[5]
PROJECT = PROJECT_ROOT / "factor/research/panyue/legacy_whf_factors_daily"
FACTOR_PY = PROJECT / "exploration/factor.py"
TRANS_ROOT = Path.home() / "Downloads/trans"

FACTOR_FORMULAS = {
    "NP_TTM_ACCL_SLHTZB": "np_ttm_accl",
    "NP_EX_TTM_G_ZSCORE_SLHTZB": "np_ex_ttm_g_zscore",
    "NP_EX_TTM_ACCL_SLHTZB": "np_ex_ttm_accl",
}
_M_NON_RECURRING_PNL = "ricequant_cn_eq_stock_fin_is_all_non_recurring_pnl"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit WHF growth formula candidate outlier sensitivity.",
    )
    parser.add_argument(
        "--factors",
        nargs="*",
        default=["NP_TTM_ACCL_SLHTZB", "NP_EX_TTM_G_ZSCORE_SLHTZB"],
        help="Factor codes to audit.",
    )
    parser.add_argument("--dates", nargs="*", default=None, help="Target dates YYYYMMDD.")
    parser.add_argument("--scope", default="n_raw", choices=["n_raw"], help="Legacy smoke scope.")
    parser.add_argument("--min-valid", type=int, default=10, help="Minimum paired observations.")
    parser.add_argument(
        "--outlier-drops",
        default="1,5,10,20,50,100",
        help="Comma-separated outlier counts for ablation diagnostics.",
    )
    parser.add_argument(
        "--outlier-modes",
        nargs="+",
        default=["resid", "legacy_abs", "aqh_abs"],
        choices=["resid", "legacy_abs", "aqh_abs"],
        help="Outlier ranking modes.",
    )
    parser.add_argument(
        "--np-deduct-field",
        default="",
        help=(
            "Override module._M_NP_DEDUCT for research-local NP_EX candidate audits. "
            "The generated factor class still runs through execute_factor."
        ),
    )
    parser.add_argument(
        "--np-ex-composite",
        default="",
        choices=["", "parent_minus_nonrec", "direct_parent_ttm_minus_nonrec"],
        help=(
            "Use a research-local composite NP_EX candidate for supported NP_EX formulas. "
            "parent_minus_nonrec = net_profit_parent_company - non_recurring_pnl; "
            "direct_parent_ttm_minus_nonrec = RQ supplier parent TTM - rebuilt non-recurring pnl TTM."
        ),
    )
    parser.add_argument("--outlier-top", type=int, default=20, help="Top residual outliers to store.")
    parser.add_argument("--out-prefix", default="", help="Output prefix without extension.")
    parser.add_argument("--progress-every", type=int, default=1, help="Print progress every N jobs.")
    return parser.parse_args()


def _load_whf_factor_module() -> Any:
    spec = importlib.util.spec_from_file_location("whf_legacy_factor_for_growth_audit", FACTOR_PY)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load factor module from {FACTOR_PY}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _target_dates(factors: list[str], scope: str) -> list[str]:
    dates: set[str] = set()
    for factor_code in factors:
        scope_dir = TRANS_ROOT / factor_code / scope
        if scope_dir.is_dir():
            dates.update(path.stem for path in scope_dir.glob("*.csv"))
    return sorted(dates)


def _normalize_dates(date_texts: list[str]) -> list[str]:
    out: list[str] = []
    for text in date_texts:
        compact = text.replace("-", "")
        if len(compact) != 8 or not compact.isdigit():
            raise ValueError(f"date must be YYYYMMDD or YYYY-MM-DD, got {text!r}")
        out.append(compact)
    return sorted(set(out))


def _date_groups(dates: list[str]) -> list[list[str]]:
    groups: list[list[str]] = []
    current: list[str] = []
    previous: pd.Timestamp | None = None
    for compact in dates:
        ts = pd.Timestamp(f"{compact[:4]}-{compact[4:6]}-{compact[6:]}")
        if previous is None or (ts - previous).days <= 7:
            current.append(compact)
        else:
            groups.append(current)
            current = [compact]
        previous = ts
    if current:
        groups.append(current)
    return groups


def _formula_for_factor(factor_code: str) -> str:
    try:
        return FACTOR_FORMULAS[factor_code]
    except KeyError as exc:
        raise ValueError(
            f"unsupported factor {factor_code!r}; supported {sorted(FACTOR_FORMULAS)}"
        ) from exc


def _calc_np_ex_parent_minus_nonrec_ttm_growth_zscore(module: Any, data: dict[str, pd.DataFrame]) -> pd.Series:
    ttms = []
    for offset in range(9):
        parent_ttm = module._calc_ttm_from_cumulative_at(data, module._M_NP_PARENT_Q, offset)
        nonrec_ttm = module._calc_ttm_from_cumulative_at(data, _M_NON_RECURRING_PNL, offset)
        ttms.append(module._finite(parent_ttm - nonrec_ttm))
    growths = [
        module._finite((ttms[idx] - ttms[idx + 1]) / ttms[idx + 1].abs())
        for idx in range(8)
    ]
    frame = pd.concat(growths, axis=1)
    mean = frame.mean(axis=1, skipna=True)
    std = frame.std(axis=1, ddof=1, skipna=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        return module._finite((frame.iloc[:, 0] - mean) / std)


def _calc_np_ex_parent_minus_nonrec_ttm_accl(module: Any, data: dict[str, pd.DataFrame]) -> pd.Series:
    ttms = []
    for offset in (3, 2, 1, 0):
        parent_ttm = module._calc_ttm_from_cumulative_at(data, module._M_NP_PARENT_Q, offset)
        nonrec_ttm = module._calc_ttm_from_cumulative_at(data, _M_NON_RECURRING_PNL, offset)
        ttms.append(module._finite(parent_ttm - nonrec_ttm))
    return module._calc_accl_from_series(ttms)


def _calc_np_ex_direct_parent_ttm_minus_nonrec_ttm_accl(module: Any, data: dict[str, pd.DataFrame]) -> pd.Series:
    ttms = []
    for offset in (3, 2, 1, 0):
        parent_ttm, _ = module._nth_latest_by_column(data[module._M_NP_PARENT_TTM_Q], offset)
        nonrec_ttm = module._calc_ttm_from_cumulative_at(data, _M_NON_RECURRING_PNL, offset)
        ttms.append(module._finite(parent_ttm - nonrec_ttm))
    return module._calc_accl_from_series(ttms)


def _candidate_class(
    module: Any,
    factor_code: str,
    *,
    np_ex_composite: str = "",
) -> type[BaseFactor]:
    formula = _formula_for_factor(factor_code)
    composite = factor_code in {"NP_EX_TTM_G_ZSCORE_SLHTZB", "NP_EX_TTM_ACCL_SLHTZB"} and np_ex_composite
    spec = {
        "factor_code": factor_code,
        "factor_name": factor_code,
        "category": "growth",
        "origin": "self_built",
        "classification": "self_built_zipline",
        "replication_status": "candidate_audit_only",
        "reason": "research-local candidate audit for updated 0.90 gate",
        "legacy_version": "WorkSpace/BKT",
        "source_family": factor_code.removesuffix("_SLHTZB"),
        "source_module": "growth.py",
        "migration_formula": {"formula": formula if not composite else f"{formula}_{np_ex_composite}"},
    }
    if composite and np_ex_composite == "parent_minus_nonrec":
        dependencies = (
            Dependency(module._M_NP_PARENT_Q, window=15, preserve_pit_history=True),
            Dependency(_M_NON_RECURRING_PNL, window=15, preserve_pit_history=True),
        )
        if factor_code == "NP_EX_TTM_ACCL_SLHTZB":
            calc = lambda self, data: _calc_np_ex_parent_minus_nonrec_ttm_accl(module, data)
        else:
            calc = lambda self, data: _calc_np_ex_parent_minus_nonrec_ttm_growth_zscore(module, data)
    elif composite and np_ex_composite == "direct_parent_ttm_minus_nonrec":
        if factor_code != "NP_EX_TTM_ACCL_SLHTZB":
            raise ValueError("direct_parent_ttm_minus_nonrec currently supports NP_EX_TTM_ACCL only")
        dependencies = (
            Dependency(module._M_NP_PARENT_TTM_Q, window=4, preserve_pit_history=True),
            Dependency(_M_NON_RECURRING_PNL, window=10, preserve_pit_history=True),
        )
        calc = lambda self, data: _calc_np_ex_direct_parent_ttm_minus_nonrec_ttm_accl(module, data)
    else:
        dependencies = module._dependencies_for_spec(spec)
        calc = module._make_calc(spec)
    attrs = {
        "__module__": __name__,
        "__doc__": f"Candidate audit class for {factor_code}",
        "factor_code": factor_code,
        "factor_name": factor_code,
        "author": "panyue",
        "version": "0.1.0-audit",
        "category": "growth",
        "market": "CN_STOCK",
        "frequency": "D",
        "origin": "self_built",
        "description": "research-local candidate audit; not a migrated registration",
        "legacy_source": "tmp/to_whf",
        "legacy_smoke_root": "/Users/panyue/Downloads/trans",
        "legacy_version": "WorkSpace/BKT",
        "legacy_classification": "self_built_zipline",
        "legacy_source_family": factor_code.removesuffix("_SLHTZB"),
        "legacy_source_module": "growth.py",
        "replication_status": "candidate_audit_only",
        "unreplicable_reason": "research-local candidate audit; not a migrated registration",
        "dependencies": dependencies,
        "post_processing": (),
        "calc": calc,
    }
    return type(f"{factor_code}_Candidate", (BaseFactor,), attrs)


def audit_values(
    *,
    factor_code: str,
    compact_date: str,
    candidate: pd.Series,
    legacy: pd.Series,
    scope: str,
    min_valid: int,
    outlier_drops: list[int],
    outlier_modes: list[str],
    outlier_top: int,
    candidate_field: str,
    elapsed_sec: float,
) -> dict[str, Any]:
    common = candidate.index.intersection(legacy.index)
    x = pd.to_numeric(candidate.reindex(common), errors="coerce").astype(float)
    y = pd.to_numeric(legacy.reindex(common), errors="coerce").astype(float)
    valid = x.notna() & y.notna()
    n_valid = int(valid.sum())
    corr = float(x[valid].corr(y[valid])) if n_valid >= min_valid else math.nan
    mae = float((x[valid] - y[valid]).abs().mean()) if n_valid else math.nan
    status = "pass" if n_valid >= min_valid and corr > SMOKE_GATE_DEFAULT else "fail"
    if n_valid < min_valid:
        status = "too_few_valid"
    diagnostics = outlier_diagnostics(
        candidate,
        legacy,
        min_valid=min_valid,
        drops=outlier_drops,
        modes=outlier_modes,
        top_n=outlier_top,
    )
    return {
        "factor_code": factor_code,
        "candidate_formula": _formula_for_factor(factor_code),
        "candidate_field": candidate_field,
        "date": compact_date,
        "scope": scope,
        "status": status,
        "threshold": SMOKE_GATE_DEFAULT,
        "corr": corr,
        "mae": mae,
        "n_common": int(len(common)),
        "n_valid": n_valid,
        "aqh_nan": int(x.isna().sum()),
        "legacy_nan": int(y.isna().sum()),
        "elapsed_sec": round(elapsed_sec, 3),
        **diagnostics,
    }


def audit_group(
    *,
    factor_cls: type[BaseFactor],
    factor_code: str,
    compact_dates: list[str],
    scope: str,
    min_valid: int,
    outlier_drops: list[int],
    outlier_modes: list[str],
    outlier_top: int,
) -> list[dict[str, Any]]:
    started = time.perf_counter()
    legacy_by_date = {
        compact: read_legacy_series(factor_code, scope, compact)
        for compact in compact_dates
    }
    ids = sorted({
        symbol
        for legacy in legacy_by_date.values()
        for symbol in legacy.index.astype(str)
    })
    start_iso = f"{compact_dates[0][:4]}-{compact_dates[0][4:6]}-{compact_dates[0][6:]}"
    end_iso = f"{compact_dates[-1][:4]}-{compact_dates[-1][4:6]}-{compact_dates[-1][6:]}"
    loader = make_loader(ids, factor_cls)
    candidate_field = ";".join(
        str(getattr(dep, "field", ""))
        for dep in getattr(factor_cls, "dependencies", ())
    )
    frame = execute_factor(
        factor_cls,
        ids=ids,
        start=start_iso,
        end=end_iso,
        data_loader=loader,
    )
    elapsed = time.perf_counter() - started
    out: list[dict[str, Any]] = []
    for compact in compact_dates:
        iso = f"{compact[:4]}-{compact[4:6]}-{compact[6:]}"
        if iso not in frame.index:
            raise KeyError(f"{factor_code} candidate frame missing date {iso}")
        out.append(
            audit_values(
                factor_code=factor_code,
                compact_date=compact,
                candidate=pd.to_numeric(frame.loc[iso], errors="coerce"),
                legacy=legacy_by_date[compact],
                scope=scope,
                min_valid=min_valid,
                outlier_drops=outlier_drops,
                outlier_modes=outlier_modes,
                outlier_top=outlier_top,
                candidate_field=candidate_field,
                elapsed_sec=elapsed,
            )
        )
    return out


def write_outputs(results: list[dict[str, Any]], out_prefix: str) -> None:
    csv_path = Path(f"{out_prefix}.csv")
    json_path = Path(f"{out_prefix}.json")
    fieldnames = [
        "factor_code",
        "candidate_formula",
        "candidate_field",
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
        "elapsed_sec",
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
    factors = list(dict.fromkeys(args.factors))
    dates = _normalize_dates(args.dates or _target_dates(factors, args.scope))
    if not dates:
        raise ValueError("no target dates")
    outlier_drops = parse_outlier_drops(args.outlier_drops)
    module = _load_whf_factor_module()
    if args.np_deduct_field:
        module._M_NP_DEDUCT = str(args.np_deduct_field)
    classes = {
        factor_code: _candidate_class(
            module,
            factor_code,
            np_ex_composite=args.np_ex_composite,
        )
        for factor_code in factors
    }

    total = len(factors) * len(dates)
    results: list[dict[str, Any]] = []
    started = time.perf_counter()
    done = 0
    for factor_code in factors:
        factor_cls = classes[factor_code]
        for group in _date_groups(dates):
            group_results = audit_group(
                factor_cls=factor_cls,
                factor_code=factor_code,
                compact_dates=group,
                scope=args.scope,
                min_valid=args.min_valid,
                outlier_drops=outlier_drops,
                outlier_modes=list(args.outlier_modes),
                outlier_top=args.outlier_top,
            )
            for result in group_results:
                done += 1
                results.append(result)
                if args.progress_every and (
                    done == 1 or done == total or done % args.progress_every == 0
                ):
                    print(
                        f"[{done}/{total}] {factor_code} {result['date']} "
                        f"{result['status']} corr={result['corr']} "
                        f"best_drop={result['best_drop_mode']}:{result['best_drop_n']} "
                        f"best_corr={result['best_drop_corr']}",
                        flush=True,
                    )

    default_prefix = PROJECT / "exploration/growth_formula_outlier_audit_n_raw"
    out_prefix = args.out_prefix or str(default_prefix)
    write_outputs(results, out_prefix)

    counts = Counter(result["status"] for result in results)
    by_factor: dict[str, list[float]] = defaultdict(list)
    for result in results:
        corr = result.get("corr")
        if isinstance(corr, float) and math.isfinite(corr):
            by_factor[str(result["factor_code"])].append(corr)
    print("summary", dict(counts))
    for factor_code, corrs in sorted(by_factor.items()):
        print(
            "factor_summary",
            factor_code,
            "min",
            min(corrs),
            "median",
            float(pd.Series(corrs).median()),
            "pass",
            sum(c > SMOKE_GATE_DEFAULT for c in corrs),
            "total",
            len(corrs),
        )
    print("results_csv", f"{out_prefix}.csv")
    print("results_json", f"{out_prefix}.json")
    print("elapsed_sec", round(time.perf_counter() - started, 3))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
