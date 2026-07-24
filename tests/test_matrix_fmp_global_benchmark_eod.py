"""FMP 全球 benchmark EOD 八字段 class-first matrix 契约回归。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from matrix.fmp.global_benchmark_eod import FmpGlobalBenchmarkEodMatrix
from quant_core.matrix import resolve_matrix_class
from quant_core.matrix.meta_sync import extract_matrix_meta
from quant_core.matrix.raw_loader import MatrixBuildError

REPO_ROOT = Path(__file__).resolve().parents[1]
MATRIX_ROOT = REPO_ROOT / "matrix"
SOURCE_PATH = MATRIX_ROOT / "fmp" / "global_benchmark_eod.py"
OUTPUT_NAMES = {
    "fmp_global_benchmark_eod_1d_open",
    "fmp_global_benchmark_eod_1d_high",
    "fmp_global_benchmark_eod_1d_low",
    "fmp_global_benchmark_eod_1d_close",
    "fmp_global_benchmark_eod_1d_volume",
    "fmp_global_benchmark_eod_1d_change",
    "fmp_global_benchmark_eod_1d_change_percent",
    "fmp_global_benchmark_eod_1d_vwap",
}


class _FakeContext:
    def __init__(self, frame: pd.DataFrame, *, since: pd.Timestamp | None = None):
        self.frame = frame
        self.since = since
        self.raw_calls: list[tuple[object, dict[str, object]]] = []
        self.matrix_calls: list[tuple[object, dict[str, object]]] = []

    def load_raw(self, dependency, **kwargs):
        self.raw_calls.append((dependency, kwargs))
        return self.frame.copy()

    def load_matrix(self, name, **kwargs):
        self.matrix_calls.append((name, kwargs))
        raise AssertionError("全球 benchmark matrix 不得加载单一市场 calendar")


def _row(symbol: str, date: str, base: float) -> dict[str, object]:
    return {
        "symbol": symbol,
        "date": date,
        "open": base,
        "high": base + 2.0,
        "low": base - 1.0,
        "close": base + 1.0,
        "volume": base * 100.0,
        "change": 0.5,
        "changePercent": base / 10.0,
        "vwap": base + 0.25,
    }


def _fixture() -> pd.DataFrame:
    return pd.DataFrame(
        [
            _row("^IXIC", "2024-01-02", 10.0),
            _row("^IXIC", "2024-01-03", 11.0),
            _row("SOXX", "2024-01-03", 20.0),
            _row("SOXX", "2024-01-06", 21.0),
            _row("^GSPC", "2024-01-02", 30.0),
        ]
    )


def _value(frame: pd.DataFrame, date: str, symbol: str) -> float:
    timestamp = pd.Timestamp(date)
    return float(frame.loc[(timestamp, timestamp), symbol])


def test_all_eight_output_names_resolve_to_one_class_and_ast_projects_them():
    assert FmpGlobalBenchmarkEodMatrix.matrix_name in OUTPUT_NAMES
    assert {output.matrix_name for output in FmpGlobalBenchmarkEodMatrix.outputs} == OUTPUT_NAMES
    assert len(FmpGlobalBenchmarkEodMatrix.outputs) == len(OUTPUT_NAMES)

    for matrix_name in OUTPUT_NAMES:
        resolved = resolve_matrix_class(matrix_name, root=MATRIX_ROOT)
        assert resolved is not None
        assert resolved.__name__ == FmpGlobalBenchmarkEodMatrix.__name__
        resolved.validate()

    extracted = [
        meta
        for meta in extract_matrix_meta(SOURCE_PATH)
        if meta["matrix_name"] == FmpGlobalBenchmarkEodMatrix.matrix_name
    ]
    assert len(extracted) == 1
    assert set(extracted[0]["output_names"]) == OUTPUT_NAMES


def test_build_uses_provider_date_union_without_fill_and_keeps_all_symbols():
    since = pd.Timestamp("2024-01-01")
    ctx = _FakeContext(_fixture(), since=since)

    frames = FmpGlobalBenchmarkEodMatrix().build(ctx)

    assert set(frames) == OUTPUT_NAMES
    expected_dates = pd.DatetimeIndex(
        pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-06"])
    )
    expected_index = pd.MultiIndex.from_arrays(
        [expected_dates, expected_dates],
        names=["ann_date", "biz_date"],
    )
    first = frames["fmp_global_benchmark_eod_1d_close"]
    assert first.index.equals(expected_index)
    assert first.columns.tolist() == ["SOXX", "^GSPC", "^IXIC"]
    assert all(frame.index.equals(expected_index) for frame in frames.values())
    assert all(frame.columns.equals(first.columns) for frame in frames.values())
    assert all(frame.dtypes.eq("float32").all() for frame in frames.values())
    assert np.isnan(_value(first, "2024-01-06", "^IXIC"))
    assert np.isnan(_value(first, "2024-01-02", "SOXX"))
    assert _value(
        frames["fmp_global_benchmark_eod_1d_change_percent"],
        "2024-01-03",
        "SOXX",
    ) == pytest.approx(2.0)
    assert ctx.matrix_calls == []

    dependency, kwargs = ctx.raw_calls[0]
    assert dependency.ref == ".data/raw/fmp/global_benchmark_eod"
    assert kwargs["date_col"] == "date"
    assert kwargs["unique_key"] == ("date", "symbol")
    assert kwargs["start"] == since
    assert kwargs["loader"]["select_columns"] == [
        "symbol",
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "change",
        "changePercent",
        "vwap",
    ]


def test_invalid_bar_quarantines_all_fields_but_zero_volume_is_kept():
    raw = _fixture()
    bad_index = raw.index[raw["symbol"].eq("^GSPC")][0]
    raw.loc[bad_index, "high"] = raw.loc[bad_index, "close"] - 1.0
    soxx_index = raw.index[
        raw["symbol"].eq("SOXX") & raw["date"].eq("2024-01-03")
    ][0]
    raw.loc[soxx_index, "volume"] = 0.0

    frames = FmpGlobalBenchmarkEodMatrix().build(_FakeContext(raw))

    assert all(
        np.isnan(_value(frame, "2024-01-02", "^GSPC"))
        for frame in frames.values()
    )
    assert _value(
        frames["fmp_global_benchmark_eod_1d_volume"],
        "2024-01-03",
        "SOXX",
    ) == 0.0


@pytest.mark.parametrize("missing_symbol", ["^IXIC", "SOXX"])
def test_required_benchmark_missing_is_hard_failure(missing_symbol: str):
    raw = _fixture().loc[lambda frame: frame["symbol"].ne(missing_symbol)]
    with pytest.raises(MatrixBuildError, match="required benchmark"):
        FmpGlobalBenchmarkEodMatrix().build(_FakeContext(raw))


def test_invalid_raw_contracts_fail_closed():
    missing_field = _fixture().drop(columns=["vwap"])
    with pytest.raises(MatrixBuildError, match="缺字段"):
        FmpGlobalBenchmarkEodMatrix().build(_FakeContext(missing_field))

    invalid_date = _fixture()
    invalid_date.loc[0, "date"] = "not-a-date"
    with pytest.raises(MatrixBuildError, match="无效 date"):
        FmpGlobalBenchmarkEodMatrix().build(_FakeContext(invalid_date))

    empty_symbol = _fixture()
    empty_symbol.loc[0, "symbol"] = ""
    with pytest.raises(MatrixBuildError, match="空 symbol"):
        FmpGlobalBenchmarkEodMatrix().build(_FakeContext(empty_symbol))

    duplicate = pd.concat([_fixture(), _fixture().iloc[[0]]], ignore_index=True)
    with pytest.raises(MatrixBuildError, match="重复"):
        FmpGlobalBenchmarkEodMatrix().build(_FakeContext(duplicate))

    empty_volume = _fixture()
    empty_volume["volume"] = np.nan
    with pytest.raises(MatrixBuildError, match="字段 volume 全无有限值"):
        FmpGlobalBenchmarkEodMatrix().build(_FakeContext(empty_volume))
