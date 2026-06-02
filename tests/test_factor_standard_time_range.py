import pandas as pd

from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
from quant_core.factor import BaseFactor, Dependency


def test_resolve_time_range_expands_low_frequency_financial_dependency(monkeypatch, tmp_path):
    calendar = pd.bdate_range("2020-01-01", periods=10)
    symbols = ["000001.XSHE", "000002.XSHE"]
    frames = {
        "ricequant_cn_all_market_trading_calendar_1d_is_open": pd.DataFrame(
            {"is_open": 1.0},
            index=calendar,
        ),
        "financial_q": pd.DataFrame(
            [[1.0, 2.0], [1.2, 2.3]],
            index=pd.DatetimeIndex([calendar[0], calendar[7]], name="biz_date"),
            columns=symbols,
        ),
        "close": pd.DataFrame(
            10.0,
            index=pd.DatetimeIndex(calendar, name="biz_date"),
            columns=symbols,
        ),
    }

    class FakeAdapter:
        def get_matrix(self, name, **_kwargs):
            return frames[name]

    class FakeCatalog:
        def get_by_field(self, _field):
            return []

    import quant_core.data.adapter as adapter_mod

    monkeypatch.setattr(adapter_mod, "MatrixAdapter", FakeAdapter)
    monkeypatch.setattr(adapter_mod, "MatrixCatalog", FakeCatalog)

    class TestFactor(BaseFactor):
        factor_code = "TEST_CQ_RANGE"
        market = "CN_STOCK"
        frequency = "D"
        dependencies = (
            Dependency("financial_q", window=3),
            Dependency("close", window=1),
        )

        def calc(self, data):
            return data["financial_q"].iloc[-1]

    pipeline = FactorStandardPipeline(cache_root=tmp_path)
    monkeypatch.setattr(pipeline, "list_factors", lambda: [])

    start, end = pipeline._resolve_matrix_time_range(TestFactor)

    assert start == calendar[0].strftime("%Y-%m-%d")
    assert end == calendar[7].strftime("%Y-%m-%d")


def test_load_cache_score_frame_reads_latest_conflict_score(tmp_path):
    pipeline = FactorStandardPipeline(cache_root=tmp_path)
    cache_dir = tmp_path / "value" / "upstream_factor"
    cache_dir.mkdir(parents=True)

    older = pd.DataFrame({"a": [1.0]}, index=pd.to_datetime(["2020-01-01"]))
    newer = pd.DataFrame({"a": [2.0]}, index=pd.to_datetime(["2020-01-02"]))
    older_path = cache_dir / "score.parquet.conflict2"
    newer_path = cache_dir / "score.parquet.conflict1"
    older.to_parquet(older_path)
    newer.to_parquet(newer_path)
    older_time = pd.Timestamp("2020-01-01").timestamp()
    newer_time = pd.Timestamp("2020-01-02").timestamp()
    older_path.touch()
    newer_path.touch()
    import os

    os.utime(older_path, (older_time, older_time))
    os.utime(newer_path, (newer_time, newer_time))

    loaded = pipeline._load_cache_score_frame(
        {"style": "value", "factor_code": "UPSTREAM_FACTOR"},
        allow_synthetic_range=False,
    )

    assert loaded is not None
    assert loaded.index[-1].strftime("%Y-%m-%d") == "2020-01-02"
    assert float(loaded.iloc[-1, 0]) == 2.0


def test_write_frame_normalizes_mixed_dates_and_symbol_styles(tmp_path):
    path = tmp_path / "score.parquet"
    old = pd.DataFrame(
        {
            "000001.SZ": [1.0, 2.0],
            "600000.SH": [3.0, 4.0],
        },
        index=pd.Index(["2024-01-02 00:00:00", "2024-01-03"], name="date"),
    )
    FactorStandardPipeline._write_frame(path, old, merge=False)

    delta = pd.DataFrame(
        {
            "000001.XSHE": [5.0],
            "600000.XSHG": [6.0],
        },
        index=pd.DatetimeIndex(["2024-01-04"], name="date"),
    )
    FactorStandardPipeline._write_frame(path, delta, merge=True)

    loaded = pd.read_parquet(path)
    assert isinstance(loaded.index, pd.DatetimeIndex)
    assert loaded.index[-1].strftime("%Y-%m-%d") == "2024-01-04"
    assert list(loaded.columns) == ["000001.XSHE", "600000.XSHG"]
    assert float(loaded.loc[pd.Timestamp("2024-01-04"), "000001.XSHE"]) == 5.0


def test_resolve_time_range_uses_factor_cache_dependency_conflict(monkeypatch, tmp_path):
    calendar = pd.bdate_range("2020-01-01", periods=8)
    cache_dir = tmp_path / "value" / "upstream_factor"
    cache_dir.mkdir(parents=True)
    score = pd.DataFrame(
        {"000001.XSHE": range(len(calendar))},
        index=pd.DatetimeIndex(calendar, name="date"),
    )
    score.to_parquet(cache_dir / "score.parquet.conflict1")

    frames = {
        "ricequant_cn_all_market_trading_calendar_1d_is_open": pd.DataFrame(
            {"is_open": 1.0},
            index=calendar,
        ),
    }

    class FakeAdapter:
        def get_matrix(self, name, **_kwargs):
            return frames[name]

    class FakeCatalog:
        def get_by_field(self, _field):
            return []

    import quant_core.data.adapter as adapter_mod

    monkeypatch.setattr(adapter_mod, "MatrixAdapter", FakeAdapter)
    monkeypatch.setattr(adapter_mod, "MatrixCatalog", FakeCatalog)

    class DownstreamFactor(BaseFactor):
        factor_code = "DOWNSTREAM_FACTOR"
        market = "CN_STOCK"
        frequency = "D"
        dependencies = (Dependency("UPSTREAM_FACTOR", window=3),)

        def calc(self, data):
            return data["UPSTREAM_FACTOR"].iloc[-1]

    pipeline = FactorStandardPipeline(cache_root=tmp_path)
    monkeypatch.setattr(
        pipeline,
        "list_factors",
        lambda: [
            {"style": "value", "factor_code": "UPSTREAM_FACTOR"},
            {"style": "value", "factor_code": "DOWNSTREAM_FACTOR"},
        ],
    )

    start, end = pipeline._resolve_matrix_time_range(DownstreamFactor)

    assert start == calendar[0].strftime("%Y-%m-%d")
    assert end == calendar[-1].strftime("%Y-%m-%d")
