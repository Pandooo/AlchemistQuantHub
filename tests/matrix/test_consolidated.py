"""合并读缓存契约: 缓存路径与纯日文件路径结果等价; 事实源仍是日文件 (合成数据)。"""

from __future__ import annotations

import pandas as pd
import pytest

from quant_core.matrix import store

from matrix_synthetic import make_otv


def test_write_full_creates_consolidated(tmp_path):
    df = make_otv(n_days=5)
    d = store.matrix_dir(tmp_path, "syn")
    store.write_full(d, df)
    cons = store.consolidated_file(d)
    assert cons is not None
    wm = store.watermark(d).strftime("%Y-%m-%d")
    assert cons[1] == wm


def test_read_with_and_without_cache_equal(tmp_path):
    df = make_otv(n_days=6)
    d = store.matrix_dir(tmp_path, "syn")
    store.write_full(d, df)
    with_cache = store.read_all(d)

    cons = store.consolidated_file(d)
    cons[0].unlink()
    without_cache = store.read_all(d)
    pd.testing.assert_frame_equal(with_cache, without_cache, check_exact=True)


def test_read_after_append_includes_tail(tmp_path):
    full = make_otv(n_days=8)
    ann = full.index.get_level_values(0)
    days = sorted({ts.strftime("%Y-%m-%d") for ts in ann})
    d = store.matrix_dir(tmp_path, "syn")
    store.write_full(d, full[ann <= pd.Timestamp(days[4])])
    store.append_days(d, full)  # 尾部日文件在缓存水位之后

    back = store.read_all(d)
    pd.testing.assert_frame_equal(back, full.sort_index(), check_exact=True)

    T = pd.Timestamp(days[6])
    upto = store.read_upto(d, T)
    expected = full[ann <= T].sort_index()
    pd.testing.assert_frame_equal(upto, expected, check_exact=True)


def test_compact_refreshes_cache_without_touching_day_files(tmp_path):
    full = make_otv(n_days=8)
    ann = full.index.get_level_values(0)
    days = sorted({ts.strftime("%Y-%m-%d") for ts in ann})
    d = store.matrix_dir(tmp_path, "syn")
    store.write_full(d, full[ann <= pd.Timestamp(days[3])])
    store.append_days(d, full)

    states = {f.name: f.stat().st_mtime_ns for f in store.list_day_files(d)}
    target = store.compact(d)
    assert target is not None
    cons = store.consolidated_file(d)
    assert cons[1] == days[-1]
    # 日文件 (事实源) 零变动
    for f in store.list_day_files(d):
        assert f.stat().st_mtime_ns == states[f.name]
    # compact 幂等
    assert store.compact(d) == target

    back = store.read_all(d)
    pd.testing.assert_frame_equal(back, full.sort_index(), check_exact=True)


def test_corrupted_cache_falls_back_to_day_files(tmp_path):
    df = make_otv(n_days=4)
    d = store.matrix_dir(tmp_path, "syn")
    store.write_full(d, df)
    cons = store.consolidated_file(d)
    cons[0].write_bytes(b"corrupted-junk")
    back = store.read_all(d)
    pd.testing.assert_frame_equal(back, df.sort_index(), check_exact=True)


def test_cache_ignored_when_lo_beyond_upto(tmp_path):
    """lo > 缓存水位时直接走尾部日文件, 不读缓存。"""
    full = make_otv(n_days=8)
    ann = full.index.get_level_values(0)
    days = sorted({ts.strftime("%Y-%m-%d") for ts in ann})
    d = store.matrix_dir(tmp_path, "syn")
    store.write_full(d, full[ann <= pd.Timestamp(days[4])])
    store.append_days(d, full)

    mid = store.read_between(d, days[5], days[7])
    expected = full[(ann >= pd.Timestamp(days[5])) & (ann <= pd.Timestamp(days[7]))].sort_index()
    pd.testing.assert_frame_equal(mid, expected, check_exact=True)
