from __future__ import annotations

import pandas as pd

from quant_core.data.adapter.time_consistency import _matrix_watermark


def test_matrix_watermark_prefers_ann_date_for_pit_multiindex(tmp_path):
    path = tmp_path / "pit.parquet"
    index = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2026-06-03"), pd.Timestamp("2026-12-31")),
            (pd.Timestamp("2026-06-04"), pd.Timestamp("2027-12-31")),
        ],
        names=["ann_date", "biz_date"],
    )
    pd.DataFrame({"000001.SZ": [1.0, 2.0]}, index=index).to_parquet(path)

    assert _matrix_watermark(path) == pd.Timestamp("2026-06-04")


def test_matrix_watermark_uses_biz_date_when_ann_date_missing(tmp_path):
    path = tmp_path / "biz.parquet"
    index = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2026-03-30"),),
            (pd.Timestamp("2026-03-31"),),
        ],
        names=["biz_date"],
    )
    pd.DataFrame({"000001.SZ": [1.0, 2.0]}, index=index).to_parquet(path)

    assert _matrix_watermark(path) == pd.Timestamp("2026-03-31")
