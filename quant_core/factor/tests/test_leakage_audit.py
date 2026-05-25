from pathlib import Path

import pandas as pd

from quant_core.factor.leakage_audit import audit_factor_artifacts, audit_factor_timing


def test_leakage_audit_fails_when_entry_lag_is_same_day() -> None:
    idx = pd.to_datetime(["2020-01-03", "2020-01-17"])
    scores = pd.DataFrame({"A": [1.0, 2.0], "B": [2.0, 1.0]}, index=idx)
    forward = {10: pd.DataFrame({"A": [0.01, 0.02], "B": [0.02, 0.01]}, index=idx)}

    report = audit_factor_timing(scores, forward, entry_lag=0)

    assert report.status == "FAIL"
    assert any(f.check == "entry_lag" for f in report.findings)


def test_leakage_audit_reads_standard_artifacts(tmp_path: Path) -> None:
    idx = pd.to_datetime(["2020-01-03", "2020-01-17"])
    scores = pd.DataFrame({"A": [1.0, 2.0], "B": [2.0, 1.0], "C": [3.0, 4.0]}, index=idx)
    forward = pd.DataFrame({"A": [0.01, 0.02], "B": [0.02, 0.01], "C": [0.03, 0.04]}, index=idx)
    scores.to_parquet(tmp_path / "score.parquet")
    forward.to_parquet(tmp_path / "forward_returns_10d.parquet")

    report = audit_factor_artifacts(tmp_path, horizons=(10,), entry_lag=1)

    assert report.status == "PASS"
    assert report.metadata["horizons"] == [10]
