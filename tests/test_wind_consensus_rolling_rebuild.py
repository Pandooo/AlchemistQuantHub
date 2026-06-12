"""wind consensus rolling 复刻 builder 纯逻辑单测 (合成数据, 不触达真实 matrix/raw)。

口径背景见 data/pipeline/sources/wind/cn_eq_stock_consensus/build_rolling_yoy_matrix.py:
YOY=(FY1-FY0)/|FY0|x100 (负基数分母取绝对值, 对齐旧表 688515 实证), FY0 事件流 =
业绩快报 ∪ 年报 PIT 按 (symbol, 目标年-1) merge_asof。
"""

from __future__ import annotations

import pandas as pd
import pytest

from data.pipeline.sources.wind.cn_eq_stock_consensus.build_rolling_yoy_matrix import (
    FFILL_LIMIT_DAYS,
    OUTPUTS,
    _attach_fy0,
    _to_daily_grid,
)


def test_outputs_cover_four_legacy_fields():
    legacy = {spec["legacy"] for spec in OUTPUTS.values()}
    assert legacy == {
        "wind_cn_eq_stock_consensus_rolling_net_profit_yoy",
        "wind_cn_eq_stock_consensus_rolling_net_profit_yoy2",
        "wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy",
        "wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy2",
    }
    assert all(spec["owner"].startswith("FORECAST_") for spec in OUTPUTS.values())


def test_negative_base_yoy_matches_legacy_convention():
    # 688515 2024-02-06 实证: FY0=-401800, FY1=-127938750 → 旧表 YOY=-31741.4
    fy0, fy1 = -401800.0, -127938750.0
    yoy = (fy1 - fy0) / abs(fy0) * 100.0
    assert yoy == pytest.approx(-31741.4, abs=0.1)
    # 正基数下与 FY1/FY0-1 等价 (茅台 2024-06-14: 747.34亿 → 876.57亿 = +17.29%)
    fy0p, fy1p = 7.473407e10, 8.765748e10
    assert (fy1p - fy0p) / abs(fy0p) * 100.0 == pytest.approx((fy1p / fy0p - 1) * 100.0)


def test_attach_fy0_pit_and_express_first():
    # 年报 4-28 披露 747; 业绩快报 2-24 先行披露 750 (同 biz_year)
    annual = pd.DataFrame(
        {
            "wind_code": ["A.SH"] * 2,
            "biz_year": [2023, 2023],
            "ann": pd.to_datetime(["2024-02-24", "2024-04-28"]),
            "actual": [750.0, 747.0],
        }
    ).sort_values("ann")
    events = pd.DataFrame(
        {
            "wind_code": ["A.SH"] * 3,
            "est_dt": pd.to_datetime(["2024-02-01", "2024-03-01", "2024-05-01"]),
            "fy1_target_year": [2024, 2024, 2024],
        }
    )
    fy0 = _attach_fy0(events, annual)
    assert pd.isna(fy0.iloc[0])  # 快报未出 → 无 2023 基准
    assert fy0.iloc[1] == 750.0  # 快报先行
    assert fy0.iloc[2] == 747.0  # 年报披露后覆盖
    # 目标年不匹配 → 不取值 (防错位基准)
    events_wrong_year = events.assign(fy1_target_year=[2026, 2026, 2026])
    assert _attach_fy0(events_wrong_year, annual).isna().all()


def test_daily_grid_ffill_limit():
    events = pd.DataFrame(
        {
            "wind_code": ["A.SH", "A.SH"],
            "est_dt": pd.to_datetime(["2024-01-01", "2024-01-03"]),
            "v": [1.0, 2.0],
        }
    )
    grid = _to_daily_grid(events, "v")
    assert grid.loc[pd.Timestamp("2024-01-02"), "A.SH"] == 1.0  # 事件间 ffill
    # limit 之外断供 (僵尸值防护)
    events2 = pd.DataFrame(
        {
            "wind_code": ["A.SH", "A.SH"],
            "est_dt": pd.to_datetime(["2024-01-01", "2025-06-01"]),
            "v": [1.0, 2.0],
        }
    )
    grid2 = _to_daily_grid(events2, "v")
    beyond = pd.Timestamp("2024-01-01") + pd.Timedelta(days=FFILL_LIMIT_DAYS + 1)
    assert pd.isna(grid2.loc[beyond, "A.SH"])
