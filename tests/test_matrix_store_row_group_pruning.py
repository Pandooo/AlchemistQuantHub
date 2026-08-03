from __future__ import annotations

from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from quant_core.matrix import store


def _write_year_fixture(root: Path) -> Path:
    matrix_dir = root / "fixture_cn_doc_event_search"
    matrix_dir.mkdir()
    index = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2024-01-01", tz="Asia/Shanghai"), pd.Timestamp("2023-12-31", tz="Asia/Shanghai"), "doc-1"),
            (pd.Timestamp("2024-06-01", tz="Asia/Shanghai"), pd.Timestamp("2024-05-31", tz="Asia/Shanghai"), "doc-2"),
            (pd.Timestamp("2024-12-01", tz="Asia/Shanghai"), pd.Timestamp("2024-11-30", tz="Asia/Shanghai"), "doc-3"),
        ],
        names=["ann_date", "biz_date", "document_id"],
    )
    frame = pd.DataFrame({"title": ["one", "two", "three"]}, index=index)
    frame.to_parquet(matrix_dir / "2024.parquet", row_group_size=1)
    return matrix_dir


def test_row_group_footer_pruning_selects_only_overlapping_groups(
    tmp_path: Path,
) -> None:
    matrix_dir = _write_year_fixture(tmp_path)
    parquet = pq.ParquetFile(matrix_dir / "2024.parquet")

    selected = store._row_groups_overlapping(
        parquet,
        pd.Timestamp("2024-05-31", tz="Asia/Shanghai"),
        pd.Timestamp("2024-06-02", tz="Asia/Shanghai"),
    )

    assert selected == [1]


def test_iter_frame_batches_between_keeps_exact_row_filter_after_pruning(
    tmp_path: Path,
) -> None:
    matrix_dir = _write_year_fixture(tmp_path)

    frames = list(
        store.iter_frame_batches_between(
            matrix_dir,
            pd.Timestamp("2024-05-31", tz="Asia/Shanghai"),
            pd.Timestamp("2024-06-02", tz="Asia/Shanghai"),
            columns=["title"],
            batch_size=1,
        )
    )

    assert len(frames) == 1
    assert frames[0]["title"].tolist() == ["two"]
    assert frames[0].index.get_level_values("document_id").tolist() == ["doc-2"]
