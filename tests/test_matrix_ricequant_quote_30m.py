"""RiceQuant 1m -> ABCM 48 个固定 30m slot matrix 契约测试。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import matrix.ricequant.cn_eq_stock_quote_1m_agg as quote_1m_agg
from matrix.ricequant.cn_eq_stock_quote_1m_agg import (
    Quote1m30mSlotsMatrix,
    _aggregate_quote_30m,
    _matrix_build_workers,
)
from quant_core.matrix import resolve_matrix_class

SLOT_TIMES = (
    ("09:31", "10:00"),
    ("10:01", "10:30"),
    ("10:31", "11:00"),
    ("11:01", "11:30"),
    ("13:01", "13:30"),
    ("13:31", "14:00"),
    ("14:01", "14:30"),
    ("14:31", "15:00"),
)


def _bar(
    ts: str,
    value: float,
    *,
    date: str = "2024-01-02",
    symbol: str = "000001.SZ",
    volume: float = 10.0,
    turnover: float = 100.0,
) -> dict:
    return {
        "secu_code": symbol,
        "datetime": pd.Timestamp(f"{date} {ts}"),
        "open": value,
        "high": value + 2.0,
        "low": value - 2.0,
        "close": value + 1.0,
        "volume": volume,
        "total_turnover": turnover,
    }


def _full_day_rows(
    date: str,
    symbol: str,
    *,
    value_offset: float = 0.0,
) -> list[dict]:
    rows = []
    for slot, (first_ts, last_ts) in enumerate(SLOT_TIMES):
        base = 10.0 + value_offset + slot
        rows.extend(
            [
                _bar(first_ts, base, date=date, symbol=symbol, turnover=1_000.0),
                _bar(last_ts, base + 1.0, date=date, symbol=symbol, turnover=3_600.0),
            ]
        )
    return rows


def _write_year(raw_dir: Path, year: int, rows: list[dict]) -> None:
    pd.DataFrame(rows).to_parquet(raw_dir / f"{year}.parquet", index=False)


class _Ctx:
    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root


def test_fixed_clock_boundaries_and_ohlc_amount_avgprice():
    rows = []
    for slot, (first_ts, last_ts) in enumerate(SLOT_TIMES):
        base = 10.0 + slot * 10.0
        rows.extend(
            [
                _bar(first_ts, base, volume=100.0, turnover=1_000.0),
                _bar(last_ts, base + 1.0, volume=300.0, turnover=3_600.0),
            ]
        )
    # 左边界不属于 slot0/slot4，午间也不应被分到任意 slot。
    rows.extend(
        [
            _bar("09:30", 9_000.0, turnover=9_000.0),
            _bar("12:00", 9_000.0, turnover=9_000.0),
            _bar("13:00", 9_000.0, turnover=9_000.0),
        ]
    )
    # 打乱 raw 行序，first/last 仍必须按 datetime 而不是输入顺序。
    raw = pd.DataFrame(rows).sample(frac=1.0, random_state=7).reset_index(drop=True)
    out = _aggregate_quote_30m(raw).sort_values("slot").reset_index(drop=True)

    assert out["slot"].tolist() == list(range(8))
    for slot in range(8):
        row = out.iloc[slot]
        base = 10.0 + slot * 10.0
        assert row["open"] == base
        assert row["high"] == base + 3.0
        assert row["low"] == base - 2.0
        assert row["close"] == base + 2.0
        assert row["amount"] == 4_600.0
        assert row["avgprice"] == 11.5


def test_zero_volume_bar_is_not_filtered():
    raw = pd.DataFrame(
        [
            _bar("09:31", 10.0, volume=0.0, turnover=0.0),
            _bar("10:00", 11.0, volume=0.0, turnover=0.0),
        ]
    )
    out = _aggregate_quote_30m(raw)

    assert len(out) == 1
    assert out.iloc[0]["slot"] == 0
    assert out.iloc[0]["open"] == 10.0
    assert out.iloc[0]["close"] == 12.0
    assert out.iloc[0]["amount"] == 0.0
    assert np.isnan(out.iloc[0]["avgprice"])


def test_output_contract_is_exactly_six_fields_times_eight_slots():
    names = [output.matrix_name for output in Quote1m30mSlotsMatrix.outputs]
    expected = {
        f"ricequant_cn_cs_quote_30m_{field}_slot{slot}"
        for field in ("high", "open", "low", "close", "amount", "avgprice")
        for slot in range(8)
    }

    assert len(names) == 48
    assert len(set(names)) == 48
    assert set(names) == expected
    assert Quote1m30mSlotsMatrix.matrix_name in expected
    for output in Quote1m30mSlotsMatrix.outputs:
        assert output.fields_spec == {
            "field": output.matrix_name.rsplit("_", 2)[-2],
            "slot": int(output.matrix_name.rsplit("slot", 1)[1]),
        }

    resolved = resolve_matrix_class(
        "ricequant_cn_cs_quote_30m_avgprice_slot7",
        root=Path(__file__).parents[1] / "matrix",
    )
    assert resolved is not None
    assert resolved.__name__ == Quote1m30mSlotsMatrix.__name__
    assert {output.matrix_name for output in resolved.outputs} == expected


def test_small_parquet_build_returns_all_48_outputs(tmp_path: Path):
    raw_dir = tmp_path / ".data/raw/ricequant/cn_cs_quote_1m"
    raw_dir.mkdir(parents=True)
    rows = _full_day_rows("2024-01-02", "000001.SZ")
    for row_index in range(0, len(rows), 2):
        rows[row_index]["volume"] = 100.0
        rows[row_index + 1]["volume"] = 300.0
    _write_year(raw_dir, 2024, rows)

    frames = Quote1m30mSlotsMatrix().build(_Ctx(tmp_path))

    assert set(frames) == {output.matrix_name for output in Quote1m30mSlotsMatrix.outputs}
    assert len(frames) == 48
    high0 = frames["ricequant_cn_cs_quote_30m_high_slot0"]
    amount0 = frames["ricequant_cn_cs_quote_30m_amount_slot0"]
    avg0 = frames["ricequant_cn_cs_quote_30m_avgprice_slot0"]
    assert high0.iloc[0, 0] == 13.0
    assert amount0.iloc[0, 0] == 4_600.0
    assert avg0.iloc[0, 0] == 11.5


def test_build_reindexes_all_outputs_to_union_axes_without_filling(tmp_path: Path):
    raw_dir = tmp_path / ".data/raw/ricequant/cn_cs_quote_1m"
    raw_dir.mkdir(parents=True)
    rows = _full_day_rows("2024-01-02", "000001.SZ")
    second_day = _bar(
        "09:31",
        30.0,
        date="2024-01-03",
        symbol="000002.SZ",
        volume=100.0,
        turnover=1_000.0,
    )
    second_day["high"] = np.nan
    rows.append(second_day)
    _write_year(raw_dir, 2024, rows)

    frames = Quote1m30mSlotsMatrix().build(_Ctx(tmp_path))
    first = next(iter(frames.values()))
    expected_index = first.index
    expected_columns = first.columns

    assert len(expected_index) == 2
    assert expected_columns.tolist() == ["000001.SZ", "000002.SZ"]
    for frame in frames.values():
        assert frame.index.equals(expected_index)
        assert frame.columns.equals(expected_columns)

    second_index = (pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-03"))
    open0 = frames["ricequant_cn_cs_quote_30m_open_slot0"]
    high0 = frames["ricequant_cn_cs_quote_30m_high_slot0"]
    open1 = frames["ricequant_cn_cs_quote_30m_open_slot1"]
    assert open0.loc[second_index, "000002.SZ"] == 30.0
    assert np.isnan(high0.loc[second_index, "000002.SZ"])
    assert np.isnan(open1.loc[second_index, "000002.SZ"])


def test_parallel_year_build_matches_default_serial(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    raw_dir = tmp_path / ".data/raw/ricequant/cn_cs_quote_1m"
    raw_dir.mkdir(parents=True)
    _write_year(raw_dir, 2023, _full_day_rows("2023-12-29", "000001.SZ"))
    _write_year(
        raw_dir,
        2024,
        _full_day_rows("2024-01-02", "000002.SZ", value_offset=100.0),
    )

    monkeypatch.delenv("AQH_MATRIX_BUILD_WORKERS", raising=False)
    assert _matrix_build_workers() == 1
    serial = Quote1m30mSlotsMatrix().build(_Ctx(tmp_path))

    pool_config = {}

    class _TestExecutor(ThreadPoolExecutor):
        def __init__(self, max_workers=None, *, mp_context=None):
            pool_config["max_workers"] = max_workers
            pool_config["start_method"] = mp_context.get_start_method()
            super().__init__(max_workers=max_workers)

    # Codex macOS sandbox 禁止读取系统 semaphore 限额；线程替身只替换测试
    # executor，生产代码仍固定使用有界 ProcessPoolExecutor(fork)。
    monkeypatch.setattr(quote_1m_agg, "ProcessPoolExecutor", _TestExecutor)
    monkeypatch.setenv("AQH_MATRIX_BUILD_WORKERS", "2")
    parallel = Quote1m30mSlotsMatrix().build(_Ctx(tmp_path))

    assert pool_config == {"max_workers": 2, "start_method": "fork"}
    assert serial.keys() == parallel.keys()
    for name in serial:
        pd.testing.assert_frame_equal(serial[name], parallel[name], check_exact=True)


@pytest.mark.parametrize("value", ["", "0", "-1", "1.5", "many"])
def test_invalid_matrix_build_worker_count(
    monkeypatch: pytest.MonkeyPatch,
    value: str,
):
    monkeypatch.setenv("AQH_MATRIX_BUILD_WORKERS", value)
    with pytest.raises(ValueError, match="AQH_MATRIX_BUILD_WORKERS 必须是正整数"):
        _matrix_build_workers()
