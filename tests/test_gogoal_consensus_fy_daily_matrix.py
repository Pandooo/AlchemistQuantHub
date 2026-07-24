from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import pytest

from matrix.gogoal.consensus import GogoalCnEqStockConsensusFyDailyMatrix
from quant_core.matrix.raw_loader import MatrixBuildError


@dataclass
class _Context:
    raw: pd.DataFrame
    calendar: pd.DataFrame
    since: pd.Timestamp | None = None

    def load_raw(self, _dep, **_kwargs) -> pd.DataFrame:
        return self.raw.copy()

    def load_matrix(self, _name: str, **_kwargs) -> pd.DataFrame:
        return self.calendar.copy()


def _calendar() -> pd.DataFrame:
    dates = pd.DatetimeIndex(
        ["2023-12-29", "2024-01-02", "2024-04-30", "2024-05-06", "2024-05-07"],
        name="biz_date",
    )
    return pd.DataFrame({"cn": 1.0}, index=dates)


def _raw() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    snapshots = {
        "2023-12-29": ((2023, 1.00, 1), (2024, 2.00, 1), (2025, 3.00, 4)),
        "2024-01-01": ((2024, 99.0, 3), (2025, 99.0, 3), (2026, 99.0, 3)),
        "2024-01-02": ((2024, 2.10, 1), (2025, 3.10, 2), (2026, 4.10, 4)),
        "2024-04-30": ((2024, 2.4396, 1), (2025, 2.5274, 1)),
        "2024-05-06": ((2024, 2.4277, 1), (2025, 2.5460, 1), (2026, 2.6881, 1)),
        "2024-05-07": ((2024, 8.00, 3), (2025, 9.00, 4), (2026, 10.00, 2)),
    }
    for con_date, values in snapshots.items():
        for con_year, con_eps, con_eps_type in values:
            rows.append(
                {
                    "stock_code": "000001",
                    "con_date": con_date,
                    "con_year": con_year,
                    "con_eps": con_eps,
                    "con_eps_type": con_eps_type,
                }
            )
    return pd.DataFrame(rows)


def test_consensus_fy_daily_uses_absolute_year_and_same_day_snapshot() -> None:
    frames = GogoalCnEqStockConsensusFyDailyMatrix().build(_Context(_raw(), _calendar()))

    expected_names = {
        f"gogoal_cn_eq_stock_consensus_fy{h}_1d_con_eps{suffix}"
        for h in range(3)
        for suffix in ("", "_type")
    }
    assert set(frames) == expected_names
    reference = frames["gogoal_cn_eq_stock_consensus_fy0_1d_con_eps"]
    assert all(frame.index.equals(reference.index) for frame in frames.values())
    assert all(frame.columns.equals(reference.columns) for frame in frames.values())
    assert "2024-01-01" not in reference.index.get_level_values("biz_date").astype(str)

    symbol = "000001.SZ"
    fy1_2023 = frames["gogoal_cn_eq_stock_consensus_fy1_1d_con_eps"]
    fy0_2024 = frames["gogoal_cn_eq_stock_consensus_fy0_1d_con_eps"]
    assert fy1_2023.loc[(pd.Timestamp("2023-12-29"),) * 2, symbol] == pytest.approx(2.00)
    assert fy0_2024.loc[(pd.Timestamp("2024-01-02"),) * 2, symbol] == pytest.approx(2.10)
    assert fy0_2024.loc[(pd.Timestamp("2024-04-30"),) * 2, symbol] == pytest.approx(2.4396)
    assert fy0_2024.loc[(pd.Timestamp("2024-05-06"),) * 2, symbol] == pytest.approx(2.4277)
    assert fy0_2024.loc[(pd.Timestamp("2024-05-06"),) * 2, symbol] != pytest.approx(8.00)

    fy0_type = frames["gogoal_cn_eq_stock_consensus_fy0_1d_con_eps_type"]
    assert fy0_type.loc[(pd.Timestamp("2024-05-07"),) * 2, symbol] == pytest.approx(3.0)


def test_consensus_fy_daily_rejects_normalized_duplicate_key() -> None:
    raw = _raw()
    raw = pd.concat([raw, raw.iloc[[0]]], ignore_index=True)
    with pytest.raises(MatrixBuildError, match="重复键"):
        GogoalCnEqStockConsensusFyDailyMatrix().build(_Context(raw, _calendar()))
