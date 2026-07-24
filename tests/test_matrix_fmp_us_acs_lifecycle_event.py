"""FMP/SEC 美股生命周期 PIT matrix 契约回归。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from matrix.fmp.us_acs_lifecycle_event import (
    FmpUsAcsLifecycleMatrix,
    build_lifecycle_views,
)
from quant_core.matrix import (
    MatrixAdapter,
    MatrixBuildContext,
    MatrixRunner,
    resolve_matrix_class,
)
from quant_core.matrix.raw_loader import MatrixBuildError

REPO_ROOT = Path(__file__).resolve().parents[1]
MATRIX_ROOT = REPO_ROOT / "matrix"
CALENDAR_NAME = "fmp_us_all_market_trading_calendar_1d_is_open"
OUTPUT_NAMES = {
    "fmp_us_acs_lifecycle_1d_exit_signal",
    "fmp_us_acs_lifecycle_1d_non_primary",
    "fmp_us_acs_security_1d_non_common",
}


def _calendar(dates: list[str]) -> pd.DataFrame:
    sessions = pd.DatetimeIndex(pd.to_datetime(dates))
    index = pd.MultiIndex.from_arrays([sessions, sessions], names=["ann_date", "biz_date"])
    return pd.DataFrame(1.0, index=index, columns=["us"], dtype="float32")


def _event(
    *,
    symbol: str,
    accession: str,
    event_type: str,
    accepted: str,
    filed: str,
    effective: str | None,
    security_type: str,
    status: str,
) -> dict[str, object]:
    return {
        "symbol": symbol,
        "cik": "0001293310",
        "event_type": event_type,
        "accepted_at_et": accepted,
        "source_filing_date": filed,
        "ann_date": filed,
        "effective_suspend_date": effective,
        "source_accession": accession,
        "source_form_type": "8-K",
        "source_url": f"https://www.sec.gov/Archives/{accession}.txt",
        "source_sha256": "a" * 64,
        "source_exchange": "NASDAQ",
        "successor_symbol": pd.NA,
        "successor_exchange": pd.NA,
        "security_type": security_type,
        "extraction_rule_version": "sec-lifecycle-v1",
        "extraction_status": status,
    }


def _fixture() -> pd.DataFrame:
    return pd.DataFrame(
        [
            _event(
                symbol="HGEN",
                accession="0001214659-23-009927",
                event_type="primary_listing_suspension",
                accepted="2023-07-24 21:25:22",
                filed="2023-07-25",
                effective="2023-07-26",
                security_type="Common Stock",
                status="exit_candidate",
            ),
            _event(
                symbol="EARLY",
                accession="0001214659-23-000001",
                event_type="primary_listing_suspension",
                accepted="2023-07-21 16:00:00",
                filed="2023-07-21",
                effective="2023-07-27",
                security_type="Common Stock",
                status="exit_candidate",
            ),
            _event(
                symbol="GMBLZ",
                accession="0001213900-20-000001",
                event_type="security_classification",
                accepted="2020-07-10 16:00:00",
                filed="2020-07-10",
                effective=None,
                security_type="Common Stock Purchase Warrant",
                status="non_common",
            ),
        ]
    )


def test_all_three_output_names_resolve_to_one_class_first_contract():
    for matrix_name in OUTPUT_NAMES:
        resolved = resolve_matrix_class(matrix_name, root=MATRIX_ROOT)
        assert resolved is not None
        assert resolved.__name__ == FmpUsAcsLifecycleMatrix.__name__
        resolved.validate()

    raw_dependency, calendar_dependency = FmpUsAcsLifecycleMatrix.dependencies
    assert raw_dependency.ref == ".data/raw/fmp/us_acs_lifecycle_event"
    assert raw_dependency.ref_type == "raw"
    assert calendar_dependency.ref == CALENDAR_NAME
    assert calendar_dependency.ref_type == "matrix"
    assert {output.matrix_name for output in FmpUsAcsLifecycleMatrix.outputs} == OUTPUT_NAMES


def test_hgen_late_filing_has_no_legal_t1_exit_but_becomes_non_primary():
    sessions = _calendar(
        [
            "2020-07-10",
            "2020-07-13",
            "2023-07-21",
            "2023-07-24",
            "2023-07-25",
            "2023-07-26",
            "2023-07-27",
        ]
    )

    views = build_lifecycle_views(_fixture(), sessions)
    exit_signal = views["fmp_us_acs_lifecycle_1d_exit_signal"]
    non_primary = views["fmp_us_acs_lifecycle_1d_non_primary"]

    assert exit_signal["HGEN"].isna().all()
    assert exit_signal.loc[(pd.Timestamp("2023-07-24"),) :, "EARLY"].iloc[0] == 1.0
    assert pd.isna(non_primary.loc[(pd.Timestamp("2023-07-25"),) :, "HGEN"].iloc[0])
    assert non_primary.loc[(pd.Timestamp("2023-07-26"),) :, "HGEN"].iloc[0] == 1.0


def test_official_security_title_marks_warrant_without_symbol_suffix_heuristic():
    views = build_lifecycle_views(
        _fixture(),
        _calendar(["2020-07-10", "2020-07-13", "2023-07-21", "2023-07-24"]),
    )
    non_common = views["fmp_us_acs_security_1d_non_common"]

    assert list(non_common.columns) == ["GMBLZ"]
    assert non_common.loc[(pd.Timestamp("2020-07-10"),) :, "GMBLZ"].iloc[0] == 1.0
    assert non_common.loc[(pd.Timestamp("2020-07-13"),) :, "GMBLZ"].iloc[0] == 1.0


def test_non_common_retains_weekend_and_market_holiday_filing_dates():
    raw = pd.DataFrame(
        [
            _event(
                symbol="WEEKEND",
                accession="0001213900-24-000001",
                event_type="security_classification",
                accepted="2024-06-08 10:00:00",
                filed="2024-06-08",
                effective=None,
                security_type="Common Stock Purchase Warrant",
                status="non_common",
            ),
            _event(
                symbol="HOLIDAY",
                accession="0001213900-24-000002",
                event_type="security_classification",
                accepted="2024-07-04 10:00:00",
                filed="2024-07-04",
                effective=None,
                security_type="Unit",
                status="non_common",
            ),
        ]
    )
    sessions = _calendar(["2024-06-07", "2024-06-10", "2024-07-03", "2024-07-05"])

    views = build_lifecycle_views(raw, sessions)
    non_common = views["fmp_us_acs_security_1d_non_common"]
    ann_dates = non_common.index.get_level_values("ann_date")
    biz_dates = non_common.index.get_level_values("biz_date")

    assert ann_dates.equals(biz_dates)
    assert pd.Timestamp("2024-06-08") in ann_dates
    assert pd.Timestamp("2024-07-04") in ann_dates
    assert non_common.loc[(pd.Timestamp("2024-06-08"), pd.Timestamp("2024-06-08")), "WEEKEND"] == 1.0
    assert non_common.loc[(pd.Timestamp("2024-07-04"), pd.Timestamp("2024-07-04")), "HOLIDAY"] == 1.0
    assert non_common.loc[(pd.Timestamp("2024-06-10"), pd.Timestamp("2024-06-10")), "WEEKEND"] == 1.0
    assert non_common.loc[(pd.Timestamp("2024-07-05"), pd.Timestamp("2024-07-05")), "HOLIDAY"] == 1.0


def test_ann_date_cannot_be_backdated_to_accepted_date():
    raw = _fixture()
    raw.loc[raw["symbol"].eq("HGEN"), "ann_date"] = "2023-07-24"

    with pytest.raises(MatrixBuildError, match="filingDate"):
        build_lifecycle_views(raw, _calendar(["2023-07-24", "2023-07-25", "2023-07-26"]))


def test_accepted_at_et_is_nullable_audit_only_and_never_changes_views():
    sessions = _calendar(
        [
            "2020-07-10",
            "2020-07-13",
            "2023-07-21",
            "2023-07-24",
            "2023-07-25",
            "2023-07-26",
            "2023-07-27",
        ]
    )
    complete = build_lifecycle_views(_fixture(), sessions)
    missing_accepted = _fixture()
    missing_accepted["accepted_at_et"] = pd.NA
    nullable = build_lifecycle_views(missing_accepted, sessions)

    for matrix_name in OUTPUT_NAMES:
        pd.testing.assert_frame_equal(nullable[matrix_name], complete[matrix_name])


def test_nonempty_invalid_accepted_at_et_remains_an_audit_gate():
    raw = _fixture()
    raw.loc[raw["symbol"].eq("EARLY"), "accepted_at_et"] = "not-a-timestamp"

    with pytest.raises(MatrixBuildError, match="非空 accepted_at_et"):
        build_lifecycle_views(raw, _calendar(["2023-07-21", "2023-07-24"]))


@pytest.mark.parametrize("status", ["review_required", "error"])
def test_unresolved_or_error_extraction_fails_matrix_gate(status: str):
    raw = _fixture()
    raw.loc[raw["symbol"].eq("EARLY"), "extraction_status"] = status

    with pytest.raises(MatrixBuildError, match="未裁定/错误"):
        build_lifecycle_views(raw, _calendar(["2023-07-21", "2023-07-24", "2023-07-25"]))


def test_build_context_uses_raw_and_official_calendar_dependencies():
    class FakeContext:
        since = None

        def __init__(self):
            self.raw_calls = []
            self.matrix_calls = []

        def load_raw(self, dependency, **kwargs):
            self.raw_calls.append((dependency, kwargs))
            return _fixture()

        def load_matrix(self, name, **kwargs):
            self.matrix_calls.append((name, kwargs))
            return _calendar(
                [
                    "2020-07-10",
                    "2020-07-13",
                    "2023-07-21",
                    "2023-07-24",
                    "2023-07-25",
                    "2023-07-26",
                    "2023-07-27",
                ]
            )

    ctx = FakeContext()
    result = FmpUsAcsLifecycleMatrix().build(ctx)

    assert set(result) == OUTPUT_NAMES
    assert ctx.raw_calls[0][1]["date_col"] == "ann_date"
    assert ctx.raw_calls[0][1]["unique_key"] == (
        "symbol",
        "source_accession",
        "event_type",
    )
    assert ctx.matrix_calls == [(CALENDAR_NAME, {"keep_ann": True})]


def test_real_runner_to_adapter_builds_three_pit_indicator_matrices(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """真实落盘闭环只使用 pytest 临时根，不接触正式 .data/matrix。"""

    raw = _fixture()
    raw.loc[raw["symbol"].eq("HGEN"), "accepted_at_et"] = pd.NA
    calendar = _calendar(
        [
            "2020-07-10",
            "2020-07-13",
            "2023-07-21",
            "2023-07-24",
            "2023-07-25",
            "2023-07-26",
            "2023-07-27",
        ]
    )

    def _load_raw(self, dependency, **kwargs):
        assert dependency.ref == ".data/raw/fmp/us_acs_lifecycle_event"
        assert kwargs["date_col"] == "ann_date"
        return raw.copy()

    def _load_matrix(self, name, **kwargs):
        assert name == CALENDAR_NAME
        assert kwargs == {"keep_ann": True}
        return calendar.copy()

    monkeypatch.setattr(MatrixBuildContext, "load_raw", _load_raw)
    monkeypatch.setattr(MatrixBuildContext, "load_matrix", _load_matrix)

    matrix_root = tmp_path / "matrix"
    result = MatrixRunner(
        matrix_root=matrix_root,
        project_root=tmp_path,
    ).run(FmpUsAcsLifecycleMatrix, force=True)

    assert result.status == "built"
    assert len(result.paths) == 3
    assert all(path.resolve().is_relative_to(matrix_root.resolve()) for path in result.paths)

    adapter = MatrixAdapter(matrix_root=matrix_root, code_style="wind")
    built: dict[str, pd.DataFrame] = {}
    required_md_sections = (
        "## 1. 来源信息",
        "## 2. raw 使用描述",
        "## 3. 使用限制 + 数据局限",
        "## 4. 数据替代方向",
    )
    for matrix_name in OUTPUT_NAMES:
        md_text = (matrix_root / f"{matrix_name}.md").read_text(encoding="utf-8")
        assert all(section in md_text for section in required_md_sections)
        assert "acceptedDate is audit-only" in md_text

        frame = adapter.get_matrix(
            matrix_name,
            keep_ann=True,
            warn_stale=False,
        )
        built[matrix_name] = frame
        assert frame.index.names == ["ann_date", "biz_date"]
        assert frame.index.is_monotonic_increasing
        assert not frame.index.has_duplicates
        assert frame.index.get_level_values("ann_date").equals(
            frame.index.get_level_values("biz_date")
        )
        finite = frame.stack(future_stack=True).dropna()
        assert not finite.empty
        assert finite.eq(1.0).all()

    exit_signal = built["fmp_us_acs_lifecycle_1d_exit_signal"]
    non_primary = built["fmp_us_acs_lifecycle_1d_non_primary"]
    non_common = built["fmp_us_acs_security_1d_non_common"]
    assert exit_signal["HGEN"].isna().all()
    assert exit_signal.loc[(pd.Timestamp("2023-07-24"),) :, "EARLY"].iloc[0] == 1.0
    assert non_primary.loc[
        (pd.Timestamp("2023-07-26"), pd.Timestamp("2023-07-26")), "HGEN"
    ] == 1.0
    assert non_common.loc[
        (pd.Timestamp("2020-07-10"), pd.Timestamp("2020-07-10")), "GMBLZ"
    ] == 1.0
