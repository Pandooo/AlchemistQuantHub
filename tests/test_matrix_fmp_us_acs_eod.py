"""FMP 美股 EOD matrix 的 class-first 字面量契约回归。"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from matrix.fmp.us_acs_eod import (
    FmpUsAcsEod1dCloseMatrix,
    FmpUsAcsEod1dHighMatrix,
    FmpUsAcsEod1dLowMatrix,
    FmpUsAcsEod1dOpenMatrix,
    FmpUsAcsEod1dVolumeMatrix,
    FmpUsAcsEod1dVwapMatrix,
)
from matrix.fmp.us_acs_mkt_cap import FmpUsAcsMktCap1dMarketCapMatrix
from matrix.fmp.us_exchange_calendar import FmpUsAllMarketTradingCalendar1dIsOpenMatrix
from quant_core.matrix import matrix_topological_layers, resolve_matrix_class
from quant_core.matrix.cli import main as matrix_cli_main
from quant_core.matrix.meta_sync import extract_matrix_meta

REPO_ROOT = Path(__file__).resolve().parents[1]
MATRIX_ROOT = REPO_ROOT / "matrix"
SOURCE_PATH = MATRIX_ROOT / "fmp" / "us_acs_eod.py"
CALENDAR_NAME = "fmp_us_all_market_trading_calendar_1d_is_open"
CLOSE_NAME = "fmp_us_acs_eod_1d_close"
MARKET_CAP_NAME = "fmp_us_acs_mkt_cap_1d_market_cap"

EOD_CLASSES = {
    "open": FmpUsAcsEod1dOpenMatrix,
    "high": FmpUsAcsEod1dHighMatrix,
    "low": FmpUsAcsEod1dLowMatrix,
    "close": FmpUsAcsEod1dCloseMatrix,
    "vwap": FmpUsAcsEod1dVwapMatrix,
    "volume": FmpUsAcsEod1dVolumeMatrix,
}
EOD_NAMES = {f"fmp_us_acs_eod_1d_{field}" for field in EOD_CLASSES}


@pytest.mark.parametrize(("field", "expected_cls"), EOD_CLASSES.items())
def test_each_eod_name_resolves_class_first_with_unchanged_contract(field, expected_cls):
    matrix_name = f"fmp_us_acs_eod_1d_{field}"

    resolved = resolve_matrix_class(matrix_name, root=MATRIX_ROOT)

    assert resolved is not None
    assert resolved.__name__ == expected_cls.__name__
    resolved.validate()
    assert resolved.source == "fmp"
    assert resolved.author == "panyue"
    assert resolved.form == "OTV"
    assert resolved.raw_cache_dir == "fmp/us_acs_eod"
    assert resolved.matrix_source == f"fmp.us_acs_eod - {field}"
    assert resolved.derivation == "source_normalized"
    assert resolved.fields_spec == {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": field,
    }
    assert resolved.loader == {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "symbol", "open", "high", "low", "close", "vwap", "volume"],
    }
    assert len(resolved.dependencies) == 2
    raw_dependency, calendar_dependency = resolved.dependencies
    assert raw_dependency.ref == ".data/raw/fmp/us_acs_eod"
    assert raw_dependency.ref_type == "raw"
    assert raw_dependency.fields == (
        "symbol",
        "date",
        "open",
        "high",
        "low",
        "close",
        "vwap",
        "volume",
    )
    assert calendar_dependency.ref == CALENDAR_NAME
    assert calendar_dependency.ref_type == "matrix"
    assert calendar_dependency.fields == ("us",)


def test_eod_class_contracts_are_inline_ast_literals():
    tree = ast.parse(SOURCE_PATH.read_text(encoding="utf-8"))
    class_nodes = {
        node.name: node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name.startswith("FmpUsAcsEod1d")
    }

    assert set(class_nodes) == {cls.__name__ for cls in EOD_CLASSES.values()}
    for cls in EOD_CLASSES.values():
        assignments = {
            stmt.targets[0].id: stmt.value
            for stmt in class_nodes[cls.__name__].body
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name)
        }
        for key in (
            "matrix_name",
            "source",
            "author",
            "form",
            "raw_cache_dir",
            "matrix_source",
        ):
            assert isinstance(assignments[key], ast.Constant)
            assert isinstance(assignments[key].value, str)
        assert isinstance(assignments["fields_spec"], ast.Dict)
        assert isinstance(assignments["loader"], ast.Dict)
        dependencies = assignments["dependencies"]
        assert isinstance(dependencies, ast.Tuple)
        assert len(dependencies.elts) == 2
        assert all(isinstance(dependency, ast.Call) for dependency in dependencies.elts)

    extracted = extract_matrix_meta(SOURCE_PATH)
    assert {meta["matrix_name"] for meta in extracted} == EOD_NAMES
    assert all(meta["source"] == "fmp" for meta in extracted)


def test_matrix_classes_cli_lists_all_six_eod_names(capsys):
    assert matrix_cli_main(["classes", "--source", "fmp", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    eod_entries = {
        entry["matrix_name"]: entry
        for entry in payload["classes"]
        if entry["matrix_name"].startswith("fmp_us_acs_eod_1d_")
    }

    assert set(eod_entries) == EOD_NAMES
    assert all(Path(entry["path"]) == SOURCE_PATH for entry in eod_entries.values())


def test_calendar_name_resolves_class_first():
    resolved = resolve_matrix_class(CALENDAR_NAME, root=MATRIX_ROOT)

    assert resolved is not None
    assert resolved.__name__ == FmpUsAllMarketTradingCalendar1dIsOpenMatrix.__name__
    resolved.validate()
    assert resolved.source == "fmp"
    assert len(resolved.dependencies) == 1
    dependency = resolved.dependencies[0]
    assert dependency.ref == ".data/raw/fmp/us_exchange_calendar"
    assert dependency.ref_type == "raw"


def test_market_cap_contract_depends_on_raw_and_close_matrix():
    resolved = resolve_matrix_class(MARKET_CAP_NAME, root=MATRIX_ROOT)

    assert resolved is not None
    assert resolved.__name__ == FmpUsAcsMktCap1dMarketCapMatrix.__name__
    raw_dependency, close_dependency = resolved.dependencies
    assert raw_dependency.ref == ".data/raw/fmp/us_acs_mkt_cap"
    assert raw_dependency.ref_type == "raw"
    assert close_dependency.ref == CLOSE_NAME
    assert close_dependency.ref_type == "matrix"


class _FakeBuildContext:
    def __init__(
        self,
        frame: pd.DataFrame,
        *,
        matrices: dict[str, pd.DataFrame] | None = None,
        since: pd.Timestamp | None = None,
    ):
        self.frame = frame
        self.matrices = matrices or {}
        self.since = since
        self.calls = []
        self.matrix_calls = []

    def load_raw(self, dependency, **kwargs):
        self.calls.append((dependency, kwargs))
        return self.frame.copy()

    def load_matrix(self, name, **kwargs):
        self.matrix_calls.append((name, kwargs))
        return self.matrices[name].copy()


def _session_matrix(dates: list[str] | pd.DatetimeIndex, *, column: str = "us") -> pd.DataFrame:
    sessions = pd.DatetimeIndex(pd.to_datetime(dates))
    index = pd.MultiIndex.from_arrays([sessions, sessions], names=["ann_date", "biz_date"])
    return pd.DataFrame(
        1.0,
        index=index,
        columns=pd.Index([column], name="symbol"),
        dtype="float32",
    )


def _calendar_raw_fixture() -> pd.DataFrame:
    rows = []
    for exchange in ("NASDAQ", "NYSE", "AMEX"):
        rows.extend(
            [
                {
                    "exchange": exchange,
                    "date": "2024-07-03",
                    "name": "Independence Day Early Close",
                    "isClosed": pd.NA,
                    "adjOpenTime": pd.NA,
                    "adjCloseTime": "13:00",
                    "isFullyClosed": False,
                    "queryExchange": exchange,
                    "queryFrom": "2024-07-01",
                    "queryTo": "2024-07-08",
                },
                {
                    "exchange": exchange,
                    "date": "2024-07-04",
                    "name": "Independence Day",
                    "isClosed": True,
                    "adjOpenTime": pd.NA,
                    "adjCloseTime": pd.NA,
                    "isFullyClosed": pd.NA,
                    "queryExchange": exchange,
                    "queryFrom": "2024-07-01",
                    "queryTo": "2024-07-08",
                },
            ]
        )
    rows.append(
        {
            "exchange": "NASDAQ",
            "date": "2024-07-02",
            "name": "NASDAQ-only closure fixture",
            "isClosed": True,
            "adjOpenTime": pd.NA,
            "adjCloseTime": pd.NA,
            "isFullyClosed": pd.NA,
            "queryExchange": "NASDAQ",
            "queryFrom": "2024-07-01",
            "queryTo": "2024-07-08",
        }
    )
    frame = pd.DataFrame(rows)
    frame["date"] = pd.to_datetime(frame["date"])
    frame["queryFrom"] = pd.to_datetime(frame["queryFrom"])
    frame["queryTo"] = pd.to_datetime(frame["queryTo"])
    frame["isClosed"] = pd.array(frame["isClosed"], dtype="boolean")
    frame["isFullyClosed"] = pd.array(frame["isFullyClosed"], dtype="boolean")
    return frame


def test_calendar_build_excludes_weekends_and_all_exchange_closures():
    ctx = _FakeBuildContext(_calendar_raw_fixture())

    result = FmpUsAllMarketTradingCalendar1dIsOpenMatrix().build(ctx)

    expected = pd.DatetimeIndex(pd.to_datetime(["2024-07-01", "2024-07-02", "2024-07-03", "2024-07-05", "2024-07-08"]))
    actual = pd.DatetimeIndex(result.index.get_level_values("biz_date"))
    assert actual.equals(expected)
    assert result.index.names == ["ann_date", "biz_date"]
    assert result.columns.tolist() == ["us"]
    assert result["us"].eq(1.0).all()
    assert pd.Timestamp("2024-07-03") in actual  # early close remains a session
    assert pd.Timestamp("2024-07-02") in actual  # one exchange closed, two remain open
    assert pd.Timestamp("2024-07-04") not in actual  # all three exchanges closed
    assert not (actual.weekday >= 5).any()


def test_fmp_matrix_dependency_dag_is_calendar_then_eod_then_market_cap():
    classes = [
        FmpUsAcsMktCap1dMarketCapMatrix,
        *reversed(list(EOD_CLASSES.values())),
        FmpUsAllMarketTradingCalendar1dIsOpenMatrix,
    ]

    layers = matrix_topological_layers(classes)
    names_by_layer = [[cls.matrix_name for cls in layer] for layer in layers]

    assert names_by_layer == [
        [CALENDAR_NAME],
        sorted(EOD_NAMES),
        [MARKET_CAP_NAME],
    ]


def test_eod_uses_official_sessions_without_moving_or_filling_values():
    sessions = ["2024-07-01", "2024-07-02", "2024-07-03", "2024-07-05", "2024-07-08"]
    raw = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-07-01", "2024-07-03", "2024-07-04", "2024-07-07", "2024-07-08"]),
            "symbol": ["REGULAR", "EARLY", "CLOSED_ONLY", "SUNDAY_ONLY", "END"],
            "open": [10.0, 20.0, 30.0, 40.0, 50.0],
            "high": [12.0, 22.0, 32.0, 42.0, 52.0],
            "low": [9.0, 19.0, 29.0, 39.0, 49.0],
            "close": [11.0, 21.0, 31.0, 41.0, 51.0],
            "vwap": [10.5, 20.5, 30.5, 40.5, 50.5],
            "volume": [100.0, 200.0, 300.0, 400.0, 500.0],
        }
    )
    expected_symbols = set(raw["symbol"])
    calendar = _session_matrix(sessions)
    expected_index = calendar.index

    for cls in EOD_CLASSES.values():
        ctx = _FakeBuildContext(raw, matrices={CALENDAR_NAME: calendar})
        result = cls().build(ctx)

        assert result.index.equals(expected_index)
        assert set(result.columns) == expected_symbols
        assert result.loc[(pd.Timestamp("2024-07-05"), pd.Timestamp("2024-07-05"))].isna().all()
        assert result["CLOSED_ONLY"].isna().all()
        assert result["SUNDAY_ONLY"].isna().all()
        assert np.isfinite(_wide_value(result, "2024-07-03", "EARLY"))
        assert ctx.matrix_calls == [(CALENDAR_NAME, {"keep_ann": True})]


def test_market_cap_reindexes_only_rows_to_close_and_keeps_own_symbols():
    sessions = ["2024-07-01", "2024-07-02", "2024-07-03", "2024-07-05", "2024-07-08"]
    close = _session_matrix(sessions, column="CLOSE_ONLY")
    raw = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-07-01", "2024-07-04", "2024-07-08"]),
            "symbol": ["OWN", "CLOSED_ONLY", "END"],
            "marketCap": [100.0, 400.0, 800.0],
        }
    )
    ctx = _FakeBuildContext(raw, matrices={CLOSE_NAME: close})

    result = FmpUsAcsMktCap1dMarketCapMatrix().build(ctx)

    assert result.index.equals(close.index)
    assert set(result.columns) == {"OWN", "CLOSED_ONLY", "END"}
    assert "CLOSE_ONLY" not in result.columns
    assert result["CLOSED_ONLY"].isna().all()
    assert result.loc[(pd.Timestamp("2024-07-05"), pd.Timestamp("2024-07-05"))].isna().all()
    assert _wide_value(result, "2024-07-01", "OWN") == 100.0
    assert _wide_value(result, "2024-07-08", "END") == 800.0
    assert ctx.matrix_calls == [(CLOSE_NAME, {"keep_ann": True})]


def _eod_fixture() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.to_datetime(
                [
                    "2020-01-02",
                    "2020-01-03",
                    "2020-01-06",
                    "2020-01-07",
                    "2020-01-08",
                    "2020-01-09",
                    "2020-01-10",
                    "2020-01-13",
                ]
            ),
            "symbol": ["OK", "ZERO", "BADHI", "BADLO", "VWAP0", "NEGVOL", "ZEROVOL", "MISSING"],
            "open": [10.0, 0.0, 10.0, 10.0, 10.0, 10.0, 10.0, np.nan],
            "high": [12.0, 12.0, 10.5, 12.0, 12.0, 12.0, 12.0, 12.0],
            "low": [9.0, 9.0, 9.0, 10.5, 9.0, 9.0, 9.0, 9.0],
            "close": [11.0, 11.0, 11.0, 10.0, 11.0, 11.0, 11.0, 11.0],
            "vwap": [10.5, 10.5, 10.5, 10.5, 0.0, 10.5, 10.5, 10.5],
            "volume": [100.0, 100.0, 100.0, 100.0, 100.0, -1.0, 0.0, 100.0],
        }
    )


def _wide_value(frame: pd.DataFrame, date: str, symbol: str) -> float:
    timestamp = pd.Timestamp(date)
    return float(frame.loc[(timestamp, timestamp), symbol])


def test_eod_normalization_quarantines_invalid_bars_but_preserves_axes():
    outputs = {}
    since = pd.Timestamp("2020-01-01")
    calendar = _session_matrix(pd.DatetimeIndex(_eod_fixture()["date"]))
    for field, cls in EOD_CLASSES.items():
        ctx = _FakeBuildContext(
            _eod_fixture(),
            matrices={CALENDAR_NAME: calendar},
            since=since,
        )
        outputs[field] = cls().build(ctx)
        assert ctx.calls[0][1]["date_col"] == "date"
        assert ctx.calls[0][1]["unique_key"] == ("date", "symbol")
        assert ctx.calls[0][1]["start"] == since
        assert ctx.calls[0][1]["loader"]["select_columns"] == [
            "symbol",
            "date",
            "open",
            "high",
            "low",
            "close",
            "vwap",
            "volume",
        ]
        assert outputs[field].index.names == ["ann_date", "biz_date"]
        assert outputs[field].dtypes.eq("float32").all()

    for symbol, date in (
        ("ZERO", "2020-01-03"),
        ("BADHI", "2020-01-06"),
        ("BADLO", "2020-01-07"),
        ("NEGVOL", "2020-01-09"),
    ):
        assert all(np.isnan(_wide_value(outputs[field], date, symbol)) for field in EOD_CLASSES)

    assert np.isnan(_wide_value(outputs["vwap"], "2020-01-08", "VWAP0"))
    for field in ("open", "high", "low", "close", "volume"):
        assert np.isfinite(_wide_value(outputs[field], "2020-01-08", "VWAP0"))
    assert _wide_value(outputs["volume"], "2020-01-10", "ZEROVOL") == 0.0
    assert np.isnan(_wide_value(outputs["open"], "2020-01-13", "MISSING"))
    assert np.isfinite(_wide_value(outputs["close"], "2020-01-13", "MISSING"))


def test_market_cap_nonpositive_values_become_nan_without_dropping_axes():
    raw = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-01-02", "2020-01-03", "2020-01-06"]),
            "symbol": ["POS", "ZERO", "NEG"],
            "marketCap": [100.0, 0.0, -1.0],
        }
    )
    close = _session_matrix(pd.DatetimeIndex(raw["date"]), column="CLOSE")
    ctx = _FakeBuildContext(raw, matrices={CLOSE_NAME: close})
    result = FmpUsAcsMktCap1dMarketCapMatrix().build(ctx)
    assert set(result.columns) == {"POS", "ZERO", "NEG"}
    assert _wide_value(result, "2020-01-02", "POS") == 100.0
    assert np.isnan(_wide_value(result, "2020-01-03", "ZERO"))
    assert np.isnan(_wide_value(result, "2020-01-06", "NEG"))
