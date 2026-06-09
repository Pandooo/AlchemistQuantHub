from __future__ import annotations

import asyncio
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder
from web.backend.routers import data as data_router


def test_web_matrix_preview_uses_matrix_adapter(monkeypatch, tmp_path: Path) -> None:
    matrix_root = tmp_path / "matrix"
    temp_root = tmp_path / "temp_matrix"
    raw_df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2024-01-02"]),
            "symbol": ["000001.SZ", "000001.SZ"],
            "value": [1.0, 2.0],
        }
    )
    MatrixBuilder(matrix_root=matrix_root, temp_matrix_root=temp_root).build_base_matrix(
        raw_df=raw_df,
        matrix_name="ricequant_cn_eq_stock_quote_1d_close",
        form="OTV",
        fields_spec={"date_col": "date", "symbol_col": "symbol", "field": "value"},
        md_meta={
            "matrix_source": "unit test",
            "transform_desc": "OTV test",
            "raw_path": ".data/raw/unit/test",
            "raw_fields": ["date", "symbol", "value"],
            "scope": "A 股",
            "frequency": "1d",
        },
    )

    monkeypatch.setattr(data_router, "MATRIX_DIR", matrix_root)
    monkeypatch.setattr(data_router, "TEMP_MATRIX_DIR", temp_root)

    columns = asyncio.run(
        data_router.matrix_columns(
            "ricequant_cn_eq_stock_quote_1d_close",
            limit=10,
        )
    )
    assert columns["items"][0]["code"] == "000001.SZ"

    series = asyncio.run(
        data_router.matrix_series(
            "ricequant_cn_eq_stock_quote_1d_close",
            col="000001.SZ",
            max_points=100,
        )
    )
    assert series["count"] == 2
    assert series["points"][-1][1] == 2.0


def test_web_backend_has_no_old_matrix_adapter_or_direct_matrix_preview_read() -> None:
    data_text = (Path(data_router.__file__)).read_text(encoding="utf-8")
    strategy_text = (
        Path(data_router.__file__).parents[0] / "strategy.py"
    ).read_text(encoding="utf-8")

    combined = data_text + "\n" + strategy_text
    assert "from quant_core.data.adapter import MatrixAdapter" not in combined
    assert "pd.read_parquet(str(pq_path)" not in data_text
    assert "pqlib.read_schema(str(pq_path)" not in data_text
    assert "pqlib.read_metadata(str(pq_path)" not in data_text
