from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixAdapter
from quant_core.data.universe import (
    index_membership_matrix_name,
    normalize_index_order_book_id,
    ricequant_index_membership_matrix_name,
)
from quant_core.data.universe_membership import index_component_events
from quant_core.factor.runner import universe_matrix_name


def test_ricequant_index_code_is_the_universe_key() -> None:
    assert normalize_index_order_book_id("hs300") == "000300.XSHG"
    assert normalize_index_order_book_id("000300.SH") == "000300.XSHG"
    assert index_membership_matrix_name("000300.XSHG") == (
        "gild_cn_eq_stock_universe_1d_hs300_member"
    )
    assert ricequant_index_membership_matrix_name("000300.XSHG") == (
        "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member"
    )
    assert universe_matrix_name("hs300") == "gild_cn_eq_stock_universe_1d_hs300_member"


def test_index_component_snapshots_emit_enter_and_exit_events() -> None:
    raw = pd.DataFrame(
        [
            {"index_id": "000300.SH", "secu_code": "000001.SZ", "date": "2024-01-31"},
            {"index_id": "000300.SH", "secu_code": "000002.SZ", "date": "2024-01-31"},
            {"index_id": "000300.SH", "secu_code": "000002.SZ", "date": "2024-02-29"},
            {"index_id": "000300.SH", "secu_code": "000003.SZ", "date": "2024-02-29"},
        ]
    )
    instruments = pd.DataFrame(
        [{"order_book_id": "000300.XSHG", "symbol": "沪深300", "status": "Active", "exchange": "XSHG"}]
    )

    events = index_component_events(raw, "000300.XSHG", instruments=instruments)

    rows = {
        (str(row.date)[:10], row.secu_code, row.member)
        for row in events.itertuples(index=False)
    }
    assert ("2024-01-31", "000001.SZ", 1.0) in rows
    assert ("2024-02-29", "000001.SZ", 0.0) in rows
    assert ("2024-02-29", "000003.SZ", 1.0) in rows


def test_matrix_adapter_auto_updates_known_universe_matrix(tmp_path: Path, monkeypatch) -> None:
    matrix_name = "gild_cn_eq_stock_universe_1d_hs300_member"

    def fake_build(name, *, project_root=None, matrix_root=None, force=True):
        assert name == matrix_name
        idx = pd.MultiIndex.from_arrays(
            [pd.to_datetime(["2024-01-02"]), pd.to_datetime(["2024-01-02"])],
            names=["ann_date", "biz_date"],
        )
        df = pd.DataFrame({"000001.SZ": [1.0]}, index=idx)
        out = Path(matrix_root) / f"{name}.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(out)
        return [out]

    import quant_core.data.universe_membership as universe_membership

    monkeypatch.setattr(universe_membership, "build_membership_matrix_by_name", fake_build)

    loaded = MatrixAdapter(tmp_path, code_style="wind", auto_update=True).get_matrix(
        matrix_name,
        warn_stale=False,
    )

    assert loaded.iloc[0, 0] == 1.0
    assert list(loaded.columns) == ["000001.SZ"]
