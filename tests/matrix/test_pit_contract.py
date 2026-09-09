"""PIT 契约校验与长表成形 — 合成数据, 不碰真实 raw/matrix。"""
from __future__ import annotations

import pandas as pd
import pytest

from quant_core.matrix.pit_contract import (
    PIT_INDEX, PITContractError, describe_pit, to_pit, validate_pit_frame,
)


def _pit(rows=3, syms=("000001", "000002")):
    ann = pd.date_range("2024-01-01", periods=rows)
    idx = pd.MultiIndex.from_arrays([ann, ann], names=list(PIT_INDEX))
    return pd.DataFrame({s: range(rows) for s in syms}, index=idx)


def _long(n=4):
    return pd.DataFrame({
        "TradingDay": ["2024-01-01", "2024-01-01", "2024-01-02", "2024-01-02"][:n],
        "SecuCode": ["000001", "000002", "000001", "000002"][:n],
        "ClosePrice": [10.0, 20.0, 11.0, 21.0][:n],
    })


class TestValidate:
    def test_合法帧通过(self):
        validate_pit_frame(_pit(), "m")

    def test_非_dataframe(self):
        with pytest.raises(PITContractError, match="必须是 pandas.DataFrame"):
            validate_pit_frame({"a": 1}, "m")

    def test_空帧(self):
        with pytest.raises(PITContractError, match="为空"):
            validate_pit_frame(pd.DataFrame(), "m")

    def test_单index_被拒(self):
        df = _pit().reset_index(level=1, drop=True)
        with pytest.raises(PITContractError, match="2 层 MultiIndex"):
            validate_pit_frame(df, "m")

    def test_层名不对_被拒(self):
        df = _pit()
        df.index.names = ["date", "biz_date"]
        with pytest.raises(PITContractError, match="索引层名必须是"):
            validate_pit_frame(df, "m")

    def test_字符串日期_被拒(self):
        idx = pd.MultiIndex.from_arrays(
            [["2024-01-01", "2024-01-02"], pd.to_datetime(["2024-01-01", "2024-01-02"])],
            names=list(PIT_INDEX))
        with pytest.raises(PITContractError, match="必须是 datetime64"):
            validate_pit_frame(pd.DataFrame({"A": [1, 2]}, index=idx), "m")

    def test_ann_为_NaT_默认被拒_开关可放行(self):
        ann = pd.to_datetime(["2024-01-01", None])
        idx = pd.MultiIndex.from_arrays([ann, pd.to_datetime(["2024-01-01", "2024-01-02"])],
                                        names=list(PIT_INDEX))
        df = pd.DataFrame({"A": [1, 2]}, index=idx)
        with pytest.raises(PITContractError, match="NaT"):
            validate_pit_frame(df, "m")
        validate_pit_frame(df, "m", allow_nat_ann=True, check_ann_ge_biz=False)

    def test_index_重复_被拒(self):
        ann = pd.to_datetime(["2024-01-01", "2024-01-01"])
        idx = pd.MultiIndex.from_arrays([ann, ann], names=list(PIT_INDEX))
        with pytest.raises(PITContractError, match="重复"):
            validate_pit_frame(pd.DataFrame({"A": [1, 2]}, index=idx), "m")

    def test_公告日早于报告期_被拒_开关可放行(self):
        idx = pd.MultiIndex.from_arrays(
            [pd.to_datetime(["2024-01-01"]), pd.to_datetime(["2024-06-30"])],
            names=list(PIT_INDEX))
        df = pd.DataFrame({"A": [1]}, index=idx)
        with pytest.raises(PITContractError, match="ann_date < biz_date"):
            validate_pit_frame(df, "m")
        validate_pit_frame(df, "m", check_ann_ge_biz=False)

    def test_财报形态_ann晚于biz_合法(self):
        idx = pd.MultiIndex.from_arrays(
            [pd.to_datetime(["2024-04-25"]), pd.to_datetime(["2024-03-31"])],
            names=list(PIT_INDEX))
        validate_pit_frame(pd.DataFrame({"A": [1.0]}, index=idx), "m")

    def test_列名占用索引层名_被拒(self):
        df = _pit()
        df["ann_date"] = 1
        with pytest.raises(PITContractError, match="不能占用索引层名"):
            validate_pit_frame(df, "m")


class TestToPit:
    def test_行情长表_ann等于biz(self):
        out = to_pit(_long(), symbol="SecuCode", value="ClosePrice", ann_date="TradingDay")
        validate_pit_frame(out, "m")
        assert list(out.columns) == ["000001", "000002"]
        assert out.shape == (2, 2)
        assert out.loc[(pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-02")), "000001"] == 11.0

    def test_财报长表_ann不等于biz(self):
        df = pd.DataFrame({
            "InfoPublDate": ["2024-04-25", "2024-04-25"],
            "EndDate": ["2024-03-31", "2024-03-31"],
            "SecuCode": ["000001", "000002"],
            "NetProfit": [1.5, 2.5]})
        out = to_pit(df, symbol="SecuCode", value="NetProfit",
                     ann_date="InfoPublDate", biz_date="EndDate")
        validate_pit_frame(out, "m")
        assert out.index.names == list(PIT_INDEX)
        assert out.index[0] == (pd.Timestamp("2024-04-25"), pd.Timestamp("2024-03-31"))

    def test_同键多行_按_agg_归并(self):
        df = pd.DataFrame({
            "d": ["2024-01-01"] * 2, "s": ["000001"] * 2, "v": [1.0, 9.0]})
        last = to_pit(df, symbol="s", value="v", ann_date="d")
        assert last.iloc[0, 0] == 9.0
        first = to_pit(df, symbol="s", value="v", ann_date="d", agg="first")
        assert first.iloc[0, 0] == 1.0

    def test_列不存在_报出缺哪些(self):
        with pytest.raises(PITContractError, match="列不存在"):
            to_pit(_long(), symbol="NoSuchCol", value="ClosePrice", ann_date="TradingDay")


def test_describe_不抛异常():
    assert describe_pit(_pit())["ok"] is True
    assert describe_pit(pd.DataFrame())["ok"] is False
    assert describe_pit("x")["ok"] is False
