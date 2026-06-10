"""rqalpha bridge 事件日期整数编码锚定测试.

背景 (2026-06-10 修复): bridge get_dividend 曾误用 convert_date_to_int (14 位分钟
时间戳 yyyymmddHHMMSS) 填充日期字段, 而 rqalpha DataProxy.get_dividend_by_book_date
用 8 位 yyyymmdd (date.year*10000+month*100+day) 做 searchsorted 匹配 — 永远落空,
导致分红现金全程不入账 (6.5 年回测漏记初始资金 38% 的分红).

rqalpha 内部约定 (本测试锚定, 防止再次混用):
- dividend 消费端 (get_dividend_by_book_date): 8 位 yyyymmdd
- split 消费端 (get_split_by_ex_date):          14 位 convert_date_to_int
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quant_core.data.rqalpha_bridge.constraints import (
    BacktestConstraints,
    DividendConfig,
    SplitConfig,
)
from quant_core.data.rqalpha_bridge.data_source import MatrixDataSource


class _FakeInstrument:
    order_book_id = "601225.XSHG"
    type = "CS"


def _make_ds(dividend_df: pd.DataFrame | None, split_df: pd.DataFrame | None) -> MatrixDataSource:
    ds = MatrixDataSource.__new__(MatrixDataSource)
    ds.constraints = BacktestConstraints(
        dividend=DividendConfig(mode="matrix", matrix_name="synthetic_dividend"),
        split=SplitConfig(mode="matrix", matrix_name="synthetic_split"),
    )
    # 直接注入缓存, 绕过 matrix 文件 IO (单测合成数据)
    ds._dividend_events = dividend_df if dividend_df is not None else pd.DataFrame()
    ds._split_events = split_df if split_df is not None else pd.DataFrame()
    return ds


@pytest.fixture()
def dividend_events() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "order_book_id": ["601225.XSHG", "601225.XSHG"],
            "announcement_date": pd.to_datetime(["2022-06-23", "2023-06-20"]),
            "book_closure_date": pd.to_datetime(["2022-07-07", "2023-07-05"]),
            "ex_dividend_date": pd.to_datetime(["2022-07-08", "2023-07-06"]),
            "payable_date": pd.to_datetime(["2022-07-08", "2023-07-06"]),
            "dividend_cash_before_tax": [13.5, 21.2],
            "round_lot": [10.0, 10.0],
        }
    )


def test_dividend_dates_are_8_digit_yyyymmdd(dividend_events: pd.DataFrame) -> None:
    """get_dividend 输出 8 位 yyyymmdd — 与 DataProxy 的匹配口径一致."""
    ds = _make_ds(dividend_events, None)
    arr = ds.get_dividend(_FakeInstrument())
    assert arr is not None and len(arr) == 2
    # 8 位: 2022-07-07 → 20220707 (绝不能是 20220707000000)
    assert arr["book_closure_date"][0] == 20220707
    assert arr["ex_dividend_date"][0] == 20220708
    assert arr["payable_date"][1] == 20230706
    assert (arr["book_closure_date"] < 10**8).all(), "dividend 日期必须 8 位 yyyymmdd"


def test_dividend_matches_rqalpha_book_date_lookup(dividend_events: pd.DataFrame) -> None:
    """端到端: 复刻 rqalpha get_dividend_by_book_date 的 searchsorted 匹配逻辑必须命中.

    (rqalpha/data/data_proxy.py: dt = y*10000+m*100+d; searchsorted 区间非空才入账)
    """
    ds = _make_ds(dividend_events, None)
    table = ds.get_dividend(_FakeInstrument())
    book_date = pd.Timestamp("2022-07-07").date()  # 股权登记日 = 除息前一交易日
    dt = book_date.year * 10000 + book_date.month * 100 + book_date.day
    dates = table["book_closure_date"]
    left, right = dates.searchsorted(dt), dates.searchsorted(dt, side="right")
    assert left < right, "8 位整数匹配必须命中 (14 位编码会让该断言失败 → 分红不入账)"
    matched = table[left:right]
    per_share = float(matched["dividend_cash_before_tax"][0] / matched["round_lot"][0])
    assert per_share == pytest.approx(1.35)  # 每10股13.5元 → 每股1.35元


def test_split_dates_keep_14_digit_convention() -> None:
    """get_split 输出 14 位 convert_date_to_int — 与 get_split_by_ex_date 口径一致."""
    split_df = pd.DataFrame(
        {
            "order_book_id": ["000001.XSHE"],
            "ex_date": pd.to_datetime(["2013-06-20"]),
            "split_factor": [1.6],
        }
    )

    class _Inst:
        order_book_id = "000001.XSHE"
        type = "CS"

    ds = _make_ds(None, split_df)
    arr = ds.get_split(_Inst())
    assert arr is not None and len(arr) == 1
    from rqalpha.utils.datetime_func import convert_date_to_int

    expected = convert_date_to_int(pd.Timestamp("2013-06-20").to_pydatetime())
    assert arr["ex_date"][0] == expected, "split 消费端用 14 位, 不可改 8 位"
    assert arr["ex_date"][0] >= 10**13
