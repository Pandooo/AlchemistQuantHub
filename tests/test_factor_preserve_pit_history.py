import pandas as pd

from quant_core.factor import BaseFactor, Dependency, Mask, execute_factor
from quant_core.factor.runner import make_loader


def test_preserve_pit_history_slices_by_visible_ann_date():
    calendar = pd.bdate_range("2020-01-02", periods=6)
    symbols = ["000001.XSHE"]
    pit_index = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2020-01-02"), pd.Timestamp("2019-09-30")),
            (pd.Timestamp("2020-01-06"), pd.Timestamp("2019-12-31")),
            (pd.Timestamp("2020-01-07"), pd.Timestamp("2020-03-31")),
        ],
        names=["ann_date", "biz_date"],
    )
    frames = {
        "ricequant_cn_all_market_trading_calendar_1d_is_open": pd.DataFrame(
            {"is_open": 1.0},
            index=calendar,
        ),
        "financial_pit": pd.DataFrame(
            [1.0, 2.0, 3.0],
            index=pit_index,
            columns=pd.Index(symbols, name="symbol"),
        ),
        "mask": pd.DataFrame(0.0, index=calendar, columns=symbols),
    }

    def loader(name):
        return frames[name]

    class PitHistoryFactor(BaseFactor):
        factor_code = "TEST_PIT_HISTORY"
        factor_name = "test pit history"
        author = "test"
        version = "v1"
        category = "test"
        market = "cn"
        frequency = "D"
        description = "test"
        dependencies = (
            Dependency("financial_pit", window=4, preserve_pit_history=True),
        )
        masks = (Mask("mask", rule="eq", value=1),)

        def calc(self, data, *, data_meta=None):
            frame = data["financial_pit"]
            assert isinstance(frame.index, pd.MultiIndex)
            assert list(frame.index.names) == ["ann_date", "biz_date"]
            assert data_meta["financial_pit"].resample_method == "pit_history"
            latest = frame["000001.XSHE"].dropna()
            if latest.empty:
                return pd.Series(dtype=float)
            return pd.Series({"000001.XSHE": float(latest.iloc[-1])})

    result = execute_factor(
        PitHistoryFactor,
        start="2020-01-06",
        end="2020-01-08",
        data_loader=loader,
    )

    assert result.loc["2020-01-06", "000001.XSHE"] == 2.0
    assert result.loc["2020-01-07", "000001.XSHE"] == 3.0


def test_preserve_pit_history_keeps_older_visible_ann_versions():
    calendar = pd.bdate_range("2020-01-02", periods=8)
    symbols = ["000001.XSHE"]
    pit_index = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2019-01-02"), pd.Timestamp("2018-12-31")),
            (pd.Timestamp("2020-01-06"), pd.Timestamp("2019-03-31")),
            (pd.Timestamp("2020-01-08"), pd.Timestamp("2019-06-30")),
            (pd.Timestamp("2020-01-10"), pd.Timestamp("2019-09-30")),
        ],
        names=["ann_date", "biz_date"],
    )
    frames = {
        "ricequant_cn_all_market_trading_calendar_1d_is_open": pd.DataFrame(
            {"is_open": 1.0},
            index=calendar,
        ),
        "financial_pit": pd.DataFrame(
            [1.0, 2.0, 3.0, 4.0],
            index=pit_index,
            columns=pd.Index(symbols, name="symbol"),
        ),
    }

    def loader(name):
        return frames[name]

    class PitHistoryVisibleHistoryFactor(BaseFactor):
        factor_code = "TEST_PIT_VISIBLE_HISTORY"
        factor_name = "test pit visible history"
        author = "test"
        version = "v1"
        category = "test"
        market = "cn"
        frequency = "D"
        description = "test"
        dependencies = (
            Dependency("financial_pit", window=2, preserve_pit_history=True),
        )

        def calc(self, data):
            frame = data["financial_pit"]["000001.XSHE"].dropna()
            return pd.Series({"000001.XSHE": float(frame.sum())})

    result = execute_factor(
        PitHistoryVisibleHistoryFactor,
        start="2020-01-09",
        end="2020-01-09",
        data_loader=loader,
    )

    assert result.loc["2020-01-09", "000001.XSHE"] == 6.0


def test_preserve_pit_history_does_not_clip_output_by_biz_date():
    calendar = pd.bdate_range("2020-01-02", periods=8)
    symbols = ["000001.XSHE"]
    pit_index = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2020-01-02"), pd.Timestamp("2019-12-31")),
            (pd.Timestamp("2020-01-06"), pd.Timestamp("2020-03-31")),
        ],
        names=["ann_date", "biz_date"],
    )
    frames = {
        "ricequant_cn_all_market_trading_calendar_1d_is_open": pd.DataFrame(
            {"is_open": 1.0},
            index=calendar,
        ),
        "financial_pit": pd.DataFrame(
            [1.0, 2.0],
            index=pit_index,
            columns=pd.Index(symbols, name="symbol"),
        ),
    }

    def loader(name):
        return frames[name]

    class PitHistoryFutureOutputFactor(BaseFactor):
        factor_code = "TEST_PIT_HISTORY_FUTURE_OUTPUT"
        factor_name = "test pit history future output"
        author = "test"
        version = "v1"
        category = "test"
        market = "cn"
        frequency = "D"
        description = "test"
        dependencies = (
            Dependency("financial_pit", window=8, preserve_pit_history=True),
        )

        def calc(self, data):
            frame = data["financial_pit"]
            latest = frame["000001.XSHE"].dropna()
            return pd.Series({"000001.XSHE": float(latest.iloc[-1])})

    result = execute_factor(
        PitHistoryFutureOutputFactor,
        start="2020-01-08",
        end="2020-01-09",
        data_loader=loader,
    )

    assert list(result.index) == ["2020-01-08", "2020-01-09"]
    assert result.loc["2020-01-08", "000001.XSHE"] == 2.0
    assert result.loc["2020-01-09", "000001.XSHE"] == 2.0


def test_make_loader_exposes_matrix_root_for_pit_history_fallback(tmp_path):
    class EmptyRegistry:
        def get(self, field):
            raise KeyError(field)

    loader = make_loader(
        stage="research",
        score_dir=tmp_path,
        registry=EmptyRegistry(),
        local_factor_codes=set(),
    )

    assert getattr(loader, "_aqh_matrix_root")
    assert getattr(loader, "_aqh_code_style")


def test_preserve_pit_history_fallback_translates_symbol_style(tmp_path):
    matrix_root = tmp_path / "matrix"
    matrix_root.mkdir()
    calendar = pd.bdate_range("2020-01-02", periods=3)
    pit_index = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2020-01-02"), pd.Timestamp("2019-12-31")),
            (pd.Timestamp("2020-01-06"), pd.Timestamp("2020-01-06")),
        ],
        names=["ann_date", "biz_date"],
    )
    pd.DataFrame(
        [1.0, 2.0],
        index=pit_index,
        columns=pd.Index(["000001.SZ"], name="symbol"),
    ).to_parquet(matrix_root / "financial_pit.parquet")
    flattened = pd.DataFrame(
        [1.0, 2.0],
        index=pd.DatetimeIndex(["2020-01-02", "2020-01-06"], name="date"),
        columns=pd.Index(["000001.XSHE"], name="symbol"),
    )

    def loader(name):
        if name == "ricequant_cn_all_market_trading_calendar_1d_is_open":
            return pd.DataFrame({"is_open": 1.0}, index=calendar)
        if name == "financial_pit":
            return flattened
        raise KeyError(name)

    setattr(loader, "_aqh_matrix_root", matrix_root)
    setattr(loader, "_aqh_code_style", "ricequant")

    class PitHistoryFallbackFactor(BaseFactor):
        factor_code = "TEST_PIT_HISTORY_FALLBACK"
        factor_name = "test pit history fallback"
        author = "test"
        version = "v1"
        category = "test"
        market = "cn"
        frequency = "D"
        description = "test"
        dependencies = (
            Dependency("financial_pit", window=4, preserve_pit_history=True),
        )

        def calc(self, data):
            frame = data["financial_pit"]
            return pd.Series({"000001.XSHE": float(frame["000001.XSHE"].dropna().iloc[-1])})

    result = execute_factor(
        PitHistoryFallbackFactor,
        start="2020-01-06",
        end="2020-01-06",
        ids=["000001.XSHE"],
        data_loader=loader,
    )

    assert result.loc["2020-01-06", "000001.XSHE"] == 2.0


def test_preserve_pit_history_fallback_pushes_down_id_columns(tmp_path, monkeypatch):
    matrix_root = tmp_path / "matrix"
    matrix_root.mkdir()
    calendar = pd.bdate_range("2020-01-02", periods=3)
    pit_index = pd.MultiIndex.from_tuples(
        [(pd.Timestamp("2020-01-06"), pd.Timestamp("2020-01-06"))],
        names=["ann_date", "biz_date"],
    )
    pd.DataFrame(
        [[2.0, 3.0]],
        index=pit_index,
        columns=pd.Index(["000001.SZ", "000002.SZ"], name="symbol"),
    ).to_parquet(matrix_root / "financial_pit.parquet")
    flattened = pd.DataFrame(
        [1.0],
        index=pd.DatetimeIndex(["2019-12-31"], name="date"),
        columns=pd.Index(["000001.XSHE"], name="symbol"),
    )
    seen = {}
    original_read_parquet = pd.read_parquet

    def fake_read_parquet(path, columns=None):
        if getattr(path, "name", "") == "financial_pit.parquet":
            seen["columns"] = columns
        return original_read_parquet(path, columns=columns)

    def loader(name):
        if name == "ricequant_cn_all_market_trading_calendar_1d_is_open":
            return pd.DataFrame({"is_open": 1.0}, index=calendar)
        if name == "financial_pit":
            return flattened
        raise KeyError(name)

    setattr(loader, "_aqh_matrix_root", matrix_root)
    setattr(loader, "_aqh_code_style", "ricequant")
    monkeypatch.setattr(pd, "read_parquet", fake_read_parquet)

    class PitHistoryColumnPushdownFactor(BaseFactor):
        factor_code = "TEST_PIT_HISTORY_COLUMN_PUSHDOWN"
        factor_name = "test pit history column pushdown"
        author = "test"
        version = "v1"
        category = "test"
        market = "cn"
        frequency = "D"
        description = "test"
        dependencies = (
            Dependency("financial_pit", window=4, preserve_pit_history=True),
        )

        def calc(self, data):
            frame = data["financial_pit"]
            assert list(frame.columns) == ["000001.XSHE"]
            return pd.Series({"000001.XSHE": float(frame["000001.XSHE"].dropna().iloc[-1])})

    result = execute_factor(
        PitHistoryColumnPushdownFactor,
        start="2020-01-06",
        end="2020-01-06",
        ids=["000001.XSHE"],
        data_loader=loader,
    )

    assert seen["columns"] == ["000001.SZ"]
    assert result.loc["2020-01-06", "000001.XSHE"] == 2.0


def test_factor_standard_loader_preserves_matrix_root_attrs(tmp_path, monkeypatch):
    import quant_core.factor.runner as runner
    from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline

    matrix_root = tmp_path / "matrix"
    matrix_root.mkdir()

    def fake_make_loader(*, stage):
        assert stage == "standard"

        def base_loader(field):
            raise FileNotFoundError(field)

        setattr(base_loader, "_aqh_matrix_root", matrix_root)
        setattr(base_loader, "_aqh_code_style", "ricequant")
        return base_loader

    monkeypatch.setattr(runner, "make_loader", fake_make_loader)

    loader = FactorStandardPipeline()._make_standard_data_loader()

    assert getattr(loader, "_aqh_matrix_root") == matrix_root
    assert getattr(loader, "_aqh_code_style") == "ricequant"
