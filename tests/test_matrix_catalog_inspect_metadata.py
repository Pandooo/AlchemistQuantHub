from __future__ import annotations

from pathlib import Path

import pandas as pd

from quant_core.matrix import MatrixCatalog, store


def test_matrix_catalog_inspect_uses_parquet_metadata_without_materializing(
    tmp_path: Path,
    monkeypatch,
) -> None:
    matrix_name = "fixture_cn_doc_event_search"
    matrix_dir = tmp_path / matrix_name
    matrix_dir.mkdir()
    index = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2024-01-01"), pd.Timestamp("2023-12-31"), "doc-1"),
            (pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-01"), "doc-2"),
        ],
        names=["ann_date", "biz_date", "document_id"],
    )
    frame = pd.DataFrame(
        {"title": ["alpha", "beta"], "summary": ["one", "two"]},
        index=index,
    )
    frame.iloc[:1].to_parquet(matrix_dir / "2024-01-01.parquet")
    frame.iloc[1:].to_parquet(matrix_dir / "2024-01-02.parquet")

    def fail_if_materialized(*args, **kwargs):
        raise AssertionError("inspect 不得调用 store.read_all")

    monkeypatch.setattr(store, "read_all", fail_if_materialized)
    result = MatrixCatalog(tmp_path).inspect(matrix_name)

    assert result["shape"] == [2, 2]
    assert result["rows"] == 2
    assert result["cols"] == 2
    assert result["index_type"] == "MultiIndex"
    assert result["index_levels"] == 3
    assert result["n_data_files"] == 2
    assert result["watermark"] == "2024-01-02"
    assert result["dtypes"] == {}
