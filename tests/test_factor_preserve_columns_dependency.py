import pandas as pd

from quant_core.factor import BaseFactor, Dependency, execute_factor


def test_preserve_columns_dependency_keeps_benchmark_columns_with_ids():
    calendar = pd.bdate_range("2020-01-02", periods=3)
    close = pd.DataFrame(
        [
            [10.0, 20.0],
            [11.0, 21.0],
            [12.0, 22.0],
        ],
        index=calendar,
        columns=pd.Index(["000001.XSHE", "000002.XSHE"], name="symbol"),
    )
    benchmark = pd.DataFrame(
        [1.0, 1.5, 2.0],
        index=calendar,
        columns=pd.Index(["000300.SH"], name="symbol"),
    )
    frames = {
        "ricequant_cn_all_market_trading_calendar_1d_is_open": pd.DataFrame(
            {"is_open": 1.0},
            index=calendar,
        ),
        "close": close,
        "benchmark": benchmark,
    }

    def loader(name):
        return frames[name]

    class BenchmarkSpreadFactor(BaseFactor):
        factor_code = "TEST_BENCHMARK_SPREAD"
        factor_name = "test benchmark spread"
        author = "test"
        version = "v1"
        category = "test"
        market = "cn"
        frequency = "D"
        description = "demo"
        dependencies = (
            Dependency("benchmark", window=2, preserve_columns=True),
            Dependency("close", window=2),
        )

        def calc(self, data):
            assert list(data["benchmark"].columns) == ["000300.SH"]
            assert list(data["close"].columns) == ["000001.XSHE"]
            return data["close"].iloc[-1] - float(data["benchmark"]["000300.SH"].iloc[-1])

    result = execute_factor(
        BenchmarkSpreadFactor,
        start="2020-01-03",
        end="2020-01-06",
        ids=["000001.XSHE"],
        data_loader=loader,
    )

    assert list(result.columns) == ["000001.XSHE"]
    assert result.loc["2020-01-06", "000001.XSHE"] == 10.0
