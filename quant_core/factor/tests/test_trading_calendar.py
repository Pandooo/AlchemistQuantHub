import pandas as pd

from quant_core.factor import BaseFactor, Dependency, execute_factor
from quant_core.factor.execute import TRADING_CALENDAR_MATRIX_BY_REGION


def test_execute_factor_uses_standard_calendar_instead_of_dependency_intersection() -> None:
    field = "ricequant_cn_eq_stock_quote_1d_close"
    calendar = pd.DataFrame(
        {"cn": [1.0, 1.0, 1.0, 1.0]},
        index=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
    )
    close = pd.DataFrame(
        {"000001.XSHE": [1.0, 2.0, 3.0]},
        index=pd.to_datetime(["2024-01-02", "2024-01-04", "2024-01-05"]),
    )

    class CalendarFactor(BaseFactor):
        dependencies = (Dependency(field, window=1),)

        def calc(self, data):
            return data[field].iloc[-1]

    def loader(name: str) -> pd.DataFrame:
        if name == TRADING_CALENDAR_MATRIX_BY_REGION["cn"]:
            return calendar
        if name == field:
            return close
        raise FileNotFoundError(name)

    result = execute_factor(
        CalendarFactor,
        start="2024-01-02",
        end="2024-01-05",
        data_loader=loader,
    )

    assert result.index.tolist() == [
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
        "2024-01-05",
    ]
    assert pd.isna(result.loc["2024-01-03", "000001.XSHE"])
    assert result.loc["2024-01-04", "000001.XSHE"] == 2.0


def test_execute_factor_infers_hk_calendar_from_dependency_name() -> None:
    field = "ricequant_hk_eq_stock_quote_1d_close"
    cn_calendar = pd.DataFrame(
        {"cn": [1.0]},
        index=pd.to_datetime(["2024-01-02"]),
    )
    hk_calendar = pd.DataFrame(
        {"hk": [1.0, 1.0]},
        index=pd.to_datetime(["2024-01-01", "2024-01-02"]),
    )
    close = pd.DataFrame(
        {"00001.XHKG": [10.0, 11.0]},
        index=pd.to_datetime(["2024-01-01", "2024-01-02"]),
    )

    class HkCalendarFactor(BaseFactor):
        dependencies = (Dependency(field, window=1),)

        def calc(self, data):
            return data[field].iloc[-1]

    def loader(name: str) -> pd.DataFrame:
        if name == TRADING_CALENDAR_MATRIX_BY_REGION["cn"]:
            return cn_calendar
        if name == TRADING_CALENDAR_MATRIX_BY_REGION["hk"]:
            return hk_calendar
        if name == field:
            return close
        raise FileNotFoundError(name)

    result = execute_factor(
        HkCalendarFactor,
        start="2024-01-01",
        end="2024-01-02",
        data_loader=loader,
    )

    assert result.index.tolist() == ["2024-01-01", "2024-01-02"]
    assert result.loc["2024-01-01", "00001.XHKG"] == 10.0
