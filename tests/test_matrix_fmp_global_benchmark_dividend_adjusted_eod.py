"""FMP 两基准分红复权 close class-first matrix 契约回归。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from matrix.fmp.global_benchmark_dividend_adjusted_eod import (
    FmpGlobalBenchmarkDividendAdjustedEod1dCloseMatrix,
)
from quant_core.matrix import resolve_matrix_class
from quant_core.matrix.raw_loader import MatrixBuildError

MATRIX_NAME = "fmp_global_benchmark_dividend_adjusted_eod_1d_close"
MATRIX_ROOT = Path(__file__).resolve().parents[1] / "matrix"


class _FakeContext:
    def __init__(self, frame: pd.DataFrame, *, since: pd.Timestamp | None = None):
        self.frame = frame
        self.since = since
        self.raw_calls: list[tuple[object, dict[str, object]]] = []

    def load_raw(self, dependency, **kwargs):
        self.raw_calls.append((dependency, kwargs))
        return self.frame.copy()


def _row(symbol: str, date: str, base: float) -> dict[str, object]:
    return {
        "symbol": symbol,
        "date": date,
        "adjOpen": base,
        "adjHigh": base + 2.0,
        "adjLow": base - 1.0,
        "adjClose": base + 1.0,
        "volume": base * 100.0,
    }


def _fixture() -> pd.DataFrame:
    return pd.DataFrame(
        [
            _row("^IXIC", "2024-01-02", 10.0),
            _row("SOXX", "2024-01-02", 20.0),
            _row("^IXIC", "2024-01-03", 11.0),
            _row("SOXX", "2024-01-03", 21.0),
        ]
    )


def test_two_benchmark_matrix_resolves_and_builds_complete_formal_axis():
    resolved = resolve_matrix_class(MATRIX_NAME, root=MATRIX_ROOT)
    assert resolved is not None
    assert resolved.__name__ == (
        FmpGlobalBenchmarkDividendAdjustedEod1dCloseMatrix.__name__
    )

    since = pd.Timestamp("2024-01-01")
    ctx = _FakeContext(_fixture(), since=since)
    matrix = FmpGlobalBenchmarkDividendAdjustedEod1dCloseMatrix().build(ctx)

    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    expected_index = pd.MultiIndex.from_arrays(
        [dates, dates],
        names=["ann_date", "biz_date"],
    )
    assert matrix.index.equals(expected_index)
    assert matrix.columns.tolist() == ["^IXIC", "SOXX"]
    assert matrix.dtypes.eq("float32").all()
    assert float(matrix.loc[(dates[0], dates[0]), "^IXIC"]) == pytest.approx(11.0)
    assert float(matrix.loc[(dates[1], dates[1]), "SOXX"]) == pytest.approx(22.0)

    dependency, kwargs = ctx.raw_calls[0]
    assert dependency.ref == ".data/raw/fmp/global_benchmark_dividend_adjusted_eod"
    assert kwargs["date_col"] == "date"
    assert kwargs["unique_key"] == ("symbol", "date")
    assert kwargs["start"] == since
    assert kwargs["loader"]["select_columns"] == [
        "symbol",
        "date",
        "adjOpen",
        "adjHigh",
        "adjLow",
        "adjClose",
        "volume",
    ]


@pytest.mark.parametrize("missing_symbol", ["^IXIC", "SOXX"])
def test_dividend_adjusted_benchmark_rejects_missing_required_symbol(
    missing_symbol: str,
):
    raw = _fixture().loc[lambda frame: frame["symbol"].ne(missing_symbol)]

    with pytest.raises(MatrixBuildError, match="symbol 漂移"):
        FmpGlobalBenchmarkDividendAdjustedEod1dCloseMatrix().build(_FakeContext(raw))


def test_dividend_adjusted_benchmark_rejects_extra_symbol():
    raw = pd.concat(
        [_fixture(), pd.DataFrame([_row("^GSPC", "2024-01-02", 30.0)])],
        ignore_index=True,
    )

    with pytest.raises(MatrixBuildError, match="symbol 漂移"):
        FmpGlobalBenchmarkDividendAdjustedEod1dCloseMatrix().build(_FakeContext(raw))


def test_dividend_adjusted_benchmark_rejects_incomplete_formal_axis():
    raw = _fixture().loc[
        lambda frame: ~(
            frame["symbol"].eq("SOXX") & frame["date"].eq("2024-01-03")
        )
    ]

    with pytest.raises(MatrixBuildError, match="正式轴含缺值"):
        FmpGlobalBenchmarkDividendAdjustedEod1dCloseMatrix().build(_FakeContext(raw))


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda frame: pd.concat([frame, frame.iloc[[0]]], ignore_index=True),
            "重复",
        ),
        (lambda frame: frame.assign(date=["bad", *frame["date"].iloc[1:]]), "无效 date"),
        (
            lambda frame: frame.assign(
                adjHigh=[frame.loc[0, "adjClose"] - 1.0, *frame["adjHigh"].iloc[1:]]
            ),
            "非法 adjusted bar",
        ),
        (
            lambda frame: frame.assign(volume=[-1.0, *frame["volume"].iloc[1:]]),
            "非法 adjusted bar",
        ),
        (
            lambda frame: frame.assign(adjClose=[np.nan, *frame["adjClose"].iloc[1:]]),
            "正式轴含缺值",
        ),
    ],
)
def test_dividend_adjusted_benchmark_fails_closed_on_bad_data(mutate, message: str):
    raw = mutate(_fixture())

    with pytest.raises(MatrixBuildError, match=message):
        FmpGlobalBenchmarkDividendAdjustedEod1dCloseMatrix().build(_FakeContext(raw))
