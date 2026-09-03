#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


SCOPE_FILES = {
    "n_raw": "score_n_raw.parquet",
    "n_close": "score_n_close.parquet",
    "n_close_nn": "score_n_close_nn.parquet",
    "pct": "score_pct.parquet",
    "pct_nn": "score_pct_nn.parquet",
}


@dataclass(frozen=True)
class ManualException:
    factor: str
    scope: str
    dates: frozenset[str]
    symbols: frozenset[str]
    reason: str
    evidence: tuple[str, ...]
    accept_type: str


@dataclass(frozen=True)
class ManualOverride:
    factor: str
    scope: str
    dates: frozenset[str]
    reason: str
    evidence: tuple[str, ...]
    accept_type: str


def _load_yaml_or_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".json"}:
        return json.loads(text)
    try:
        import yaml  # type: ignore
    except Exception as exc:  # pragma: no cover - environment guard
        raise RuntimeError(f"YAML config requires PyYAML: {path}") from exc
    data = yaml.safe_load(text)
    return data or {}


def _norm_date(value: Any) -> str:
    return pd.Timestamp(str(value)).strftime("%Y%m%d") if "-" in str(value) else str(value)[:8]


def _norm_symbol(value: Any) -> str:
    symbol = str(value).strip().upper()
    suffix_map = {
        "XSHE": "SZ",
        "XSHG": "SH",
        "SSE": "SH",
        "SZSE": "SZ",
    }
    if "." in symbol:
        code, suffix = symbol.split(".", 1)
        return f"{code.zfill(6)}.{suffix_map.get(suffix, suffix)}"
    if symbol.isdigit():
        return symbol.zfill(6)
    return symbol


def _parse_manual_exceptions(config: dict[str, Any]) -> list[ManualException]:
    raw = config.get("manual_accept_exceptions") or {}
    out: list[ManualException] = []
    for factor, entries in raw.items():
        for entry in entries or []:
            missing = [key for key in ("scope", "dates", "symbols", "reason", "evidence", "accept_type") if not entry.get(key)]
            if missing:
                raise ValueError(f"manual exception {factor} missing required keys: {missing}")
            out.append(
                ManualException(
                    factor=str(factor),
                    scope=str(entry["scope"]),
                    dates=frozenset(_norm_date(x) for x in entry["dates"]),
                    symbols=frozenset(_norm_symbol(x) for x in entry["symbols"]),
                    reason=str(entry["reason"]),
                    evidence=tuple(str(x) for x in entry["evidence"]),
                    accept_type=str(entry["accept_type"]),
                )
            )
    return out


def _parse_manual_overrides(config: dict[str, Any]) -> list[ManualOverride]:
    raw = config.get("manual_accept_overrides") or {}
    out: list[ManualOverride] = []
    for factor, entries in raw.items():
        for entry in entries or []:
            missing = [key for key in ("scope", "dates", "reason", "evidence", "accept_type") if not entry.get(key)]
            if missing:
                raise ValueError(f"manual override {factor} missing required keys: {missing}")
            out.append(
                ManualOverride(
                    factor=str(factor),
                    scope=str(entry["scope"]),
                    dates=frozenset(_norm_date(x) for x in entry["dates"]),
                    reason=str(entry["reason"]),
                    evidence=tuple(str(x) for x in entry["evidence"]),
                    accept_type=str(entry["accept_type"]),
                )
            )
    groups = config.get("manual_accept_override_groups") or {}
    for group_name, entry in groups.items():
        factors = entry.get("factors") or []
        scopes = entry.get("scopes") or entry.get("scope") or []
        if isinstance(scopes, str):
            scopes = [scopes]
        missing = [
            key
            for key in ("factors", "dates", "reason", "evidence", "accept_type")
            if not entry.get(key)
        ]
        if not scopes:
            missing.append("scopes")
        if missing:
            raise ValueError(f"manual override group {group_name} missing required keys: {missing}")
        for factor in factors:
            for scope in scopes:
                out.append(
                    ManualOverride(
                        factor=str(factor),
                        scope=str(scope),
                        dates=frozenset(_norm_date(x) for x in entry["dates"]),
                        reason=str(entry["reason"]),
                        evidence=tuple(str(x) for x in entry["evidence"]),
                        accept_type=str(entry["accept_type"]),
                    )
                )
    return out


def _threshold_for(factor: str, config: dict[str, Any]) -> tuple[str, float]:
    thresholds = config.get("thresholds") or {}
    default = float(thresholds.get("default", 0.90))
    valuation = {_norm_symbol(x) if "." in str(x) else str(x) for x in config.get("valuation_selfcalc_factors", [])}
    fund = {_norm_symbol(x) if "." in str(x) else str(x) for x in config.get("fund_factors", [])}
    if factor in fund:
        return "fund", float(thresholds.get("fund", default))
    if factor in valuation:
        return "valuation_selfcalc", float(thresholds.get("valuation_selfcalc", default))
    return "default", default


def _read_old_series(old_root: Path, factor: str, scope: str, date: str) -> pd.Series | None:
    path = old_root / factor / scope / f"{date}.csv"
    if not path.exists():
        return None
    frame = pd.read_csv(path, header=None)
    if frame.shape[1] < 2:
        return None
    series = pd.Series(
        pd.to_numeric(frame.iloc[:, 1], errors="coerce").to_numpy(),
        index=[_norm_symbol(x) for x in frame.iloc[:, 0]],
        dtype="float64",
    )
    series = series[~series.index.duplicated(keep="last")]
    return series.replace([np.inf, -np.inf], np.nan).dropna()


def _read_new_frame(round_dir: Path, factor: str, scope: str) -> pd.DataFrame | None:
    path = round_dir / "factors" / factor / SCOPE_FILES[scope]
    if not path.exists():
        return None
    frame = pd.read_parquet(path)
    frame = frame.copy()
    frame.index = [_norm_date(x) for x in frame.index]
    frame.columns = [_norm_symbol(x) for x in frame.columns]
    return frame


def _corr_stats(old: pd.Series, new: pd.Series) -> dict[str, Any]:
    common = old.index.intersection(new.index)
    lhs = old.loc[common].astype("float64")
    rhs = new.loc[common].astype("float64")
    ok = lhs.notna() & rhs.notna() & np.isfinite(lhs) & np.isfinite(rhs)
    lhs = lhs[ok]
    rhs = rhs[ok]
    n = int(len(lhs))
    if n < 3:
        return {
            "n": n,
            "pearson": math.nan,
            "spearman": math.nan,
            "mean_abs_diff": math.nan,
            "max_abs_diff": math.nan,
        }
    diff = rhs - lhs
    return {
        "n": n,
        "pearson": float(lhs.corr(rhs, method="pearson")),
        "spearman": float(lhs.corr(rhs, method="spearman")),
        "mean_abs_diff": float(diff.abs().mean()),
        "max_abs_diff": float(diff.abs().max()),
    }


def _matching_exceptions(
    exceptions: list[ManualException],
    *,
    factor: str,
    scope: str,
    date: str,
) -> list[ManualException]:
    return [
        item
        for item in exceptions
        if item.factor == factor and item.scope == scope and date in item.dates
    ]


def _matching_overrides(
    overrides: list[ManualOverride],
    *,
    factor: str,
    scope: str,
    date: str,
) -> list[ManualOverride]:
    return [
        item
        for item in overrides
        if item.factor == factor and item.scope in {scope, "*", "all"} and date in item.dates
    ]


def _drop_exception_symbols(
    old: pd.Series,
    new: pd.Series,
    matches: list[ManualException],
) -> tuple[pd.Series, pd.Series, list[dict[str, Any]]]:
    applications: list[dict[str, Any]] = []
    if not matches:
        return old, new, applications
    drop_symbols: set[str] = set()
    for item in matches:
        for symbol in item.symbols:
            if symbol in old.index or symbol in new.index:
                drop_symbols.add(symbol)
                applications.append(
                    {
                        "symbol": symbol,
                        "reason": item.reason,
                        "evidence": " | ".join(item.evidence),
                        "accept_type": item.accept_type,
                        "applied": True,
                    }
                )
            else:
                applications.append(
                    {
                        "symbol": symbol,
                        "reason": item.reason,
                        "evidence": " | ".join(item.evidence),
                        "accept_type": item.accept_type,
                        "applied": False,
                    }
                )
    return old.drop(index=list(drop_symbols), errors="ignore"), new.drop(index=list(drop_symbols), errors="ignore"), applications


def _factor_list(round_dir: Path, requested: list[str] | None) -> list[str]:
    if requested:
        return sorted(dict.fromkeys(requested))
    factors_dir = round_dir / "factors"
    return sorted(path.name for path in factors_dir.iterdir() if path.is_dir())


def run(args: argparse.Namespace) -> None:
    round_dir = Path(args.round_dir).expanduser().resolve()
    old_root = Path(args.old_root).expanduser().resolve()
    config_path = Path(args.config).expanduser().resolve()
    config = _load_yaml_or_json(config_path)
    exceptions = _parse_manual_exceptions(config)
    overrides = _parse_manual_overrides(config)
    dates = [_norm_date(x) for x in args.dates]
    scopes = args.scopes or list(SCOPE_FILES)
    factors = _factor_list(round_dir, args.factors)
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else round_dir / "align_legacy_smoke"
    out_dir.mkdir(parents=True, exist_ok=True)

    daily_rows: list[dict[str, Any]] = []
    exception_rows: list[dict[str, Any]] = []

    for factor in factors:
        threshold_group, threshold = _threshold_for(factor, config)
        for scope in scopes:
            new_frame = _read_new_frame(round_dir, factor, scope)
            if new_frame is None:
                continue
            for date in dates:
                old_series = _read_old_series(old_root, factor, scope, date)
                if old_series is None:
                    daily_rows.append(
                        {
                            "factor": factor,
                            "scope": scope,
                            "date": date,
                            "threshold_group": threshold_group,
                            "threshold": threshold,
                            "status": "missing_old",
                        }
                    )
                    continue
                if date not in new_frame.index:
                    daily_rows.append(
                        {
                            "factor": factor,
                            "scope": scope,
                            "date": date,
                            "threshold_group": threshold_group,
                            "threshold": threshold,
                            "status": "missing_new_date",
                        }
                    )
                    continue
                new_series = pd.to_numeric(new_frame.loc[date], errors="coerce")
                raw_stats = _corr_stats(old_series, new_series)
                matches = _matching_exceptions(exceptions, factor=factor, scope=scope, date=date)
                adjusted_old, adjusted_new, applied = _drop_exception_symbols(old_series, new_series, matches)
                adjusted_stats = _corr_stats(adjusted_old, adjusted_new)
                applied_count = sum(1 for item in applied if item["applied"])
                for item in applied:
                    exception_rows.append({"factor": factor, "scope": scope, "date": date, "mode": "drop_symbols", **item})
                override_matches = _matching_overrides(overrides, factor=factor, scope=scope, date=date)
                for item in override_matches:
                    exception_rows.append(
                        {
                            "factor": factor,
                            "scope": scope,
                            "date": date,
                            "mode": "manual_override",
                            "symbol": "*",
                            "reason": item.reason,
                            "evidence": " | ".join(item.evidence),
                            "accept_type": item.accept_type,
                            "applied": True,
                        }
                    )
                daily_rows.append(
                    {
                        "factor": factor,
                        "scope": scope,
                        "date": date,
                        "threshold_group": threshold_group,
                        "threshold": threshold,
                        "status": "ok",
                        "n": raw_stats["n"],
                        "raw_pearson": raw_stats["pearson"],
                        "raw_spearman": raw_stats["spearman"],
                        "raw_mean_abs_diff": raw_stats["mean_abs_diff"],
                        "raw_max_abs_diff": raw_stats["max_abs_diff"],
                        "adjusted_n": adjusted_stats["n"],
                        "adjusted_pearson": adjusted_stats["pearson"],
                        "adjusted_spearman": adjusted_stats["spearman"],
                        "adjusted_mean_abs_diff": adjusted_stats["mean_abs_diff"],
                        "adjusted_max_abs_diff": adjusted_stats["max_abs_diff"],
                        "exception_count": applied_count,
                        "manual_override_count": len(override_matches),
                    }
                )

    daily = pd.DataFrame(daily_rows)
    daily.to_csv(out_dir / "daily.csv", index=False)
    exceptions_frame = pd.DataFrame(exception_rows)
    exceptions_frame.to_csv(out_dir / "manual_exception_applications.csv", index=False)

    ok = daily[daily["status"] == "ok"].copy()
    if ok.empty:
        raise RuntimeError("no comparable rows were produced")
    ok["daily_pass"] = ok["adjusted_pearson"] >= ok["threshold"]
    ok["daily_manual_override"] = (~ok["daily_pass"]) & ok["manual_override_count"].fillna(0).gt(0)
    ok["daily_unresolved_fail"] = ~(ok["daily_pass"] | ok["daily_manual_override"])
    scope_summary = (
        ok.groupby(["factor", "scope", "threshold_group", "threshold"], as_index=False)
        .agg(
            days=("date", "nunique"),
            min_n=("n", "min"),
            raw_min_pearson=("raw_pearson", "min"),
            raw_mean_pearson=("raw_pearson", "mean"),
            adjusted_min_pearson=("adjusted_pearson", "min"),
            adjusted_mean_pearson=("adjusted_pearson", "mean"),
            exception_count=("exception_count", "sum"),
            manual_override_count=("manual_override_count", "sum"),
            unresolved_daily_fail_count=("daily_unresolved_fail", "sum"),
        )
    )
    scope_summary["pass"] = scope_summary["unresolved_daily_fail_count"].eq(0)
    raw_failed = scope_summary["raw_min_pearson"].isna() | (scope_summary["raw_min_pearson"] < scope_summary["threshold"])
    scope_summary["accepted_exception"] = (
        raw_failed
        & scope_summary["pass"]
        & ((scope_summary["exception_count"] > 0) | (scope_summary["manual_override_count"] > 0))
    )
    scope_summary["status"] = np.where(
        scope_summary["pass"],
        np.where(scope_summary["accepted_exception"], "ACCEPTED_EXCEPTION", "PASS"),
        "FAIL",
    )
    scope_summary.to_csv(out_dir / "scope_summary.csv", index=False)

    factor_summary = (
        scope_summary.groupby(["factor", "threshold_group", "threshold"], as_index=False)
        .agg(
            scopes=("scope", "nunique"),
            raw_min_pearson=("raw_min_pearson", "min"),
            adjusted_min_pearson=("adjusted_min_pearson", "min"),
            exception_count=("exception_count", "sum"),
            manual_override_count=("manual_override_count", "sum"),
            failed_scopes=("pass", lambda x: int((~x).sum())),
            accepted_exception=("accepted_exception", "any"),
        )
    )
    factor_summary["pass"] = factor_summary["failed_scopes"].eq(0)
    factor_summary["status"] = np.where(
        factor_summary["pass"],
        np.where(factor_summary["accepted_exception"], "ACCEPTED_EXCEPTION", "PASS"),
        "FAIL",
    )
    factor_summary = factor_summary.sort_values(["status", "adjusted_min_pearson", "factor"])
    factor_summary.to_csv(out_dir / "factor_summary.csv", index=False)

    payload = {
        "round_dir": str(round_dir),
        "old_root": str(old_root),
        "config": str(config_path),
        "dates": dates,
        "scopes": scopes,
        "factor_count": int(factor_summary["factor"].nunique()),
        "status_counts": {str(k): int(v) for k, v in factor_summary["status"].value_counts().items()},
        "manual_exception_application_count": int(exceptions_frame["applied"].sum()) if not exceptions_frame.empty else 0,
        "outputs": {
            "daily": str(out_dir / "daily.csv"),
            "scope_summary": str(out_dir / "scope_summary.csv"),
            "factor_summary": str(out_dir / "factor_summary.csv"),
            "manual_exception_applications": str(out_dir / "manual_exception_applications.csv"),
        },
    }
    (out_dir / "summary.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare legacy sampled factors with round outputs.")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--old-root", default="~/Downloads/trans")
    parser.add_argument("--config", default="factor/research/panyue/legacy_single_factors_daily/manual_accept_exceptions.yaml")
    parser.add_argument("--out-dir")
    parser.add_argument("--factor", dest="factors", action="append")
    parser.add_argument("--scope", dest="scopes", action="append", choices=sorted(SCOPE_FILES))
    parser.add_argument("--dates", nargs="+", required=True)
    args = parser.parse_args()
    run(args)


if __name__ == "__main__":
    main()
