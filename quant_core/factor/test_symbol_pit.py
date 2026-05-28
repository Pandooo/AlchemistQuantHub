from __future__ import annotations

import pandas as pd

from quant_core.data import Universe
from quant_core.factor import BaseFactor, Dependency, FactorRunner, MODEL_UNIVERSE_FIELD
from quant_core.factor.execute import ALL_MARKET_MEMBERSHIP_FIELD, execute_factor


class _ChangingUniverse:
    pool = "test_index"

    def members_for_dates(self, targets, *, strict=False):
        result = {}
        for target in targets:
            date = str(target)[:10]
            result[date] = ["000001.SZ", "000002.SZ"]
            if date >= "2024-01-05":
                result[date].append("000003.SZ")
        return result


class _ShapeRecorderFactor(BaseFactor):
    factor_code = "SHAPE_RECORDER"
    factor_name = "Shape Recorder"
    author = "test"
    version = "v1"
    category = "TEST"
    market = "CN_STOCK"
    frequency = "D"
    description = "Records per-bar symbols."
    dependencies = (Dependency("feature", window=2),)
    inject_universe = True
    seen_symbols: dict[str, list[str]] = {}
    seen_universe_symbols: dict[str, list[str]] = {}

    def calc(self, data):
        current_date = str(data["feature"].index[-1])[:10]
        symbols = list(data["feature"].columns)
        type(self).seen_symbols[current_date] = symbols
        type(self).seen_universe_symbols[current_date] = list(data[MODEL_UNIVERSE_FIELD].columns)
        return pd.Series(float(len(symbols)), index=symbols)


class _EchoFactor(BaseFactor):
    factor_code = "ECHO"
    factor_name = "Echo"
    author = "test"
    version = "v1"
    category = "TEST"
    market = "CN_STOCK"
    frequency = "D"
    description = "Returns the current feature row."
    dependencies = (Dependency("feature", window=1),)

    def calc(self, data):
        return data["feature"].iloc[-1]


def _base_frames() -> dict[str, pd.DataFrame]:
    dates = pd.bdate_range("2024-01-02", periods=7).strftime("%Y-%m-%d")
    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    feature = pd.DataFrame(
        [[row + col for col in range(len(symbols))] for row in range(len(dates))],
        index=dates,
        columns=symbols,
        dtype=float,
    )
    close = pd.DataFrame(
        [[10.0 + row + col for col in range(len(symbols))] for row in range(len(dates))],
        index=dates,
        columns=symbols,
        dtype=float,
    )
    listed = pd.DataFrame(
        [["2023-01-01", "2023-01-01", "2024-01-05"]],
        index=["snapshot"],
        columns=symbols,
    )
    return {
        "feature": feature,
        "close": close,
        "ricequant_cn_cs_basicinfo_listed_date": listed,
    }


def test_execute_factor_clips_calc_window_to_t_day_universe():
    frames = _base_frames()

    def loader(field: str) -> pd.DataFrame:
        return frames[field].copy()

    _ShapeRecorderFactor.seen_symbols = {}
    _ShapeRecorderFactor.seen_universe_symbols = {}
    out = execute_factor(
        _ShapeRecorderFactor,
        start="2024-01-02",
        end="2024-01-10",
        universe=_ChangingUniverse(),
        data_loader=loader,
    )

    assert _ShapeRecorderFactor.seen_symbols["2024-01-02"] == ["000001.SZ", "000002.SZ"]
    assert _ShapeRecorderFactor.seen_symbols["2024-01-04"] == ["000001.SZ", "000002.SZ"]
    assert _ShapeRecorderFactor.seen_symbols["2024-01-05"] == [
        "000001.SZ",
        "000002.SZ",
        "000003.SZ",
    ]
    assert _ShapeRecorderFactor.seen_universe_symbols == _ShapeRecorderFactor.seen_symbols
    assert pd.isna(out.loc["2024-01-04", "000003.SZ"])
    assert out.loc["2024-01-05", "000003.SZ"] == 3.0


def test_universe_members_for_dates_prefers_per_universe_matrix(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    matrix_root = tmp_path / ".data/matrix"
    matrix_root.mkdir(parents=True)
    idx = pd.MultiIndex.from_arrays(
        [
            pd.to_datetime(["2024-01-02", "2024-01-03"]),
            pd.to_datetime(["2024-01-02", "2024-01-03"]),
        ],
        names=["ann_date", "biz_date"],
    )
    membership = pd.DataFrame(
        [[1.0, 0.0], [1.0, 1.0]],
        index=idx,
        columns=pd.Index(["000001.SZ", "000002.SZ"], name="symbol"),
    )
    membership.to_parquet(matrix_root / "gild_cn_eq_stock_universe_1d_csi_all_member.parquet")

    members = Universe.csi_all().members_for_dates(
        ["2024-01-02", "2024-01-03"],
        strict=True,
    )

    assert members["2024-01-02"] == ["000001.XSHE"]
    assert members["2024-01-03"] == ["000001.XSHE", "000002.XSHE"]


def test_execute_factor_all_market_prefers_membership_matrix_over_listed_date():
    frames = _base_frames()
    frames["ricequant_cn_cs_basicinfo_listed_date"] = pd.DataFrame(
        [["2023-01-01", "2023-01-01", "2023-01-01"]],
        index=["snapshot"],
        columns=["000001.SZ", "000002.SZ", "000003.SZ"],
    )
    frames[ALL_MARKET_MEMBERSHIP_FIELD] = pd.DataFrame(
        [
            [1.0, 1.0, 0.0],
            [1.0, 1.0, 0.0],
            [1.0, 1.0, 0.0],
            [1.0, 1.0, 1.0],
            [1.0, 1.0, 1.0],
            [1.0, 1.0, 1.0],
            [1.0, 1.0, 1.0],
        ],
        index=frames["feature"].index,
        columns=frames["feature"].columns,
    )

    def loader(field: str) -> pd.DataFrame:
        return frames[field].copy()

    out = execute_factor(
        _EchoFactor,
        start="2024-01-02",
        end="2024-01-10",
        universe=Universe.all_market(),
        data_loader=loader,
    )

    assert pd.isna(out.loc["2024-01-04", "000003.SZ"])
    assert out.loc["2024-01-05", "000003.SZ"] == frames["feature"].loc["2024-01-05", "000003.SZ"]


def test_factor_runner_all_market_uses_listed_date_for_symbol_pit_coverage(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    frames = _base_frames()

    def loader(field: str) -> pd.DataFrame:
        return frames[field].copy()

    runner = FactorRunner(user="test", factor_name="echo", close_field="close")
    result = runner.run(
        factor=_EchoFactor,
        start="2024-01-02",
        end="2024-01-10",
        universe=Universe.all_market(),
        horizons=(1,),
        n_groups=2,
        data_loader=loader,
    )

    assert pd.isna(result.factor_values.loc["2024-01-04", "000003.SZ"])
    assert result.factor_values.loc["2024-01-05", "000003.SZ"] == frames["feature"].loc["2024-01-05", "000003.SZ"]
    assert result.coverage_series.loc["2024-01-04"] == 1.0
    assert result.coverage_series.loc["2024-01-05"] == 1.0
    assert result.metrics["symbol_pit_mask"] is True
