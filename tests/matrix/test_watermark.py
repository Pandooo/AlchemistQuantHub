"""store.watermark O(1) 水位契约: 与旧读整表取 ann_date max 一致 (合成数据)。"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import store

from matrix_synthetic import make_otv, make_ottv


def test_watermark_equals_full_scan_otv(tmp_path):
    df = make_otv(n_days=7)
    d = store.matrix_dir(tmp_path, "syn_otv")
    store.write_full(d, df)
    legacy = df.index.get_level_values("ann_date").max().normalize()
    assert store.watermark(d) == legacy


def test_watermark_equals_full_scan_ottv(tmp_path):
    df = make_ottv(n_days=4)
    d = store.matrix_dir(tmp_path, "syn_ottv")
    store.write_full(d, df)
    legacy = df.index.max().normalize()
    assert store.watermark(d) == legacy


def test_watermark_empty_and_missing(tmp_path):
    assert store.watermark(tmp_path / "nope") is None
    empty = tmp_path / "empty"
    empty.mkdir()
    assert store.watermark(empty) is None
    assert not store.exists(empty)


def test_list_matrices(tmp_path):
    for name in ("b_matrix", "a_matrix"):
        store.write_full(store.matrix_dir(tmp_path, name), make_otv(n_days=2))
    (tmp_path / "loose_file.parquet").write_bytes(b"junk")
    (tmp_path / "_hidden_dir").mkdir()
    assert store.list_matrices(tmp_path) == ["a_matrix", "b_matrix"]
