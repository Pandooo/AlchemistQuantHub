"""Factor artifact timing / leakage audit helpers."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Sequence

import pandas as pd


@dataclass(frozen=True)
class LeakageFinding:
    check: str
    severity: str
    message: str


@dataclass(frozen=True)
class LeakageAuditReport:
    status: str
    factor_dir: str
    findings: list[LeakageFinding] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "factor_dir": self.factor_dir,
            "findings": [asdict(x) for x in self.findings],
            "metadata": self.metadata,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)


def _load_parquet(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(path)
    frame = pd.read_parquet(path)
    frame.index = pd.to_datetime(frame.index)
    return frame.sort_index()


def audit_factor_timing(
    factor_values: pd.DataFrame,
    forward_returns: dict[int, pd.DataFrame],
    *,
    entry_lag: int,
    factor_dir: str = "",
) -> LeakageAuditReport:
    findings: list[LeakageFinding] = []
    factor_values = factor_values.copy()
    factor_values.index = pd.to_datetime(factor_values.index)

    if not factor_values.index.is_monotonic_increasing:
        findings.append(LeakageFinding("factor_index_order", "ERROR", "factor index is not sorted ascending"))
    if factor_values.index.has_duplicates:
        findings.append(LeakageFinding("factor_index_duplicates", "ERROR", "factor index contains duplicate dates"))
    if entry_lag < 1:
        findings.append(
            LeakageFinding(
                "entry_lag",
                "ERROR",
                "entry_lag < 1 uses same-day close information for tradable return attribution.",
            )
        )
    if factor_values.notna().sum(axis=1).eq(0).any():
        findings.append(LeakageFinding("empty_cross_section", "WARN", "some factor dates have no valid scores"))

    for horizon, returns in forward_returns.items():
        returns = returns.copy()
        returns.index = pd.to_datetime(returns.index)
        if not returns.index.is_monotonic_increasing:
            findings.append(LeakageFinding(f"forward_returns_{horizon}d_order", "ERROR", "forward returns index is not sorted"))
        if returns.index.has_duplicates:
            findings.append(LeakageFinding(f"forward_returns_{horizon}d_duplicates", "ERROR", "forward returns index has duplicates"))
        missing = factor_values.index.difference(returns.index)
        if len(missing):
            findings.append(
                LeakageFinding(
                    f"forward_returns_{horizon}d_index",
                    "WARN",
                    f"{len(missing)} factor dates are absent from forward_returns_{horizon}d index; scorer may backfill.",
                )
            )
        if returns.index.max() < factor_values.index.max():
            findings.append(
                LeakageFinding(
                    f"forward_returns_{horizon}d_tail",
                    "ERROR",
                    "forward returns end before the last factor date; tail IC/group metrics can be invalid.",
                )
            )
        overlap_cols = factor_values.columns.intersection(returns.columns)
        if len(overlap_cols) < max(3, int(0.5 * factor_values.shape[1])):
            findings.append(
                LeakageFinding(
                    f"forward_returns_{horizon}d_symbols",
                    "WARN",
                    "low overlap between factor symbols and forward-return symbols.",
                )
            )

    status = "PASS"
    if any(x.severity == "ERROR" for x in findings):
        status = "FAIL"
    elif findings:
        status = "WARN"
    metadata = {
        "entry_lag": int(entry_lag),
        "factor_shape": [int(factor_values.shape[0]), int(factor_values.shape[1])],
        "horizons": sorted(int(h) for h in forward_returns),
    }
    return LeakageAuditReport(status=status, factor_dir=factor_dir, findings=findings, metadata=metadata)


def audit_factor_artifacts(
    factor_dir: str | Path,
    *,
    horizons: Sequence[int],
    entry_lag: int,
) -> LeakageAuditReport:
    path = Path(factor_dir)
    factor_values = _load_parquet(path / "score.parquet")
    forward_returns = {
        int(h): _load_parquet(path / f"forward_returns_{int(h)}d.parquet")
        for h in horizons
    }
    return audit_factor_timing(factor_values, forward_returns, entry_lag=entry_lag, factor_dir=str(path))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit factor artifact timing / leakage risks.")
    parser.add_argument("factor_dir")
    parser.add_argument("--horizons", required=True, help="Comma-separated horizons, e.g. 10")
    parser.add_argument("--entry-lag", type=int, required=True)
    parser.add_argument("--output", default="", help="Optional JSON output path.")
    args = parser.parse_args(argv)
    horizons = [int(x.strip()) for x in args.horizons.split(",") if x.strip()]
    report = audit_factor_artifacts(args.factor_dir, horizons=horizons, entry_lag=args.entry_lag)
    text = report.to_json()
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    print(text)
    return 1 if report.status == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
