from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter, store


def test_version_free_daily_matrix_uses_same_pit_semantics(tmp_path) -> None:
    dates = pd.date_range("2024-01-02", periods=4, freq="B")
    index = pd.MultiIndex.from_arrays(
        [dates, dates], names=["ann_date", "biz_date"]
    )
    source = pd.DataFrame(
        np.arange(8, dtype=np.float32).reshape(4, 2),
        index=index,
        columns=["000001.SZ", "600000.SH"],
    )
    store.write_full(store.matrix_dir(tmp_path, "daily"), source)
    adapter = MatrixAdapter(tmp_path, code_style="wind")

    actual = adapter.get_matrix(
        "daily",
        T=dates[2],
        start=dates[1].strftime("%Y-%m-%d"),
        end=dates[2].strftime("%Y-%m-%d"),
        warn_stale=False,
    )
    expected = source.droplevel("ann_date").iloc[1:3]

    pd.testing.assert_frame_equal(actual, expected, check_freq=False)
    assert actual.index.max() <= dates[2]


def test_future_revision_is_not_taken_by_daily_fast_path(tmp_path) -> None:
    index = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2024-01-02"), pd.Timestamp("2023-12-31")),
            (pd.Timestamp("2024-01-05"), pd.Timestamp("2023-12-31")),
        ],
        names=["ann_date", "biz_date"],
    )
    source = pd.DataFrame(
        {"000001.SZ": np.array([1.0, 9.0], dtype=np.float32)},
        index=index,
    )
    store.write_full(store.matrix_dir(tmp_path, "revised"), source)
    adapter = MatrixAdapter(tmp_path, code_style="wind")

    before_revision = adapter.get_matrix(
        "revised", T="2024-01-03", warn_stale=False
    )
    after_revision = adapter.get_matrix(
        "revised", T="2024-01-05", warn_stale=False
    )

    assert before_revision.loc[pd.Timestamp("2023-12-31"), "000001.SZ"] == 1.0
    assert after_revision.loc[pd.Timestamp("2023-12-31"), "000001.SZ"] == 9.0
