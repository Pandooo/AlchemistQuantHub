import pandas as pd

from quant_core.factor import BaseFactor, Dependency, Mask, execute_factor


def test_preserve_pit_history_slices_by_announcement_date():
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
