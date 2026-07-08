"""store 层四形态 write_full → read_all 位级 roundtrip 契约测试 (合成数据)。"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quant_core.matrix import store

from matrix_synthetic import make_otv, make_ottv, make_ov


@pytest.mark.parametrize("ann_eq_biz", [True, False])
def test_otv_roundtrip_bitwise(tmp_path, ann_eq_biz):
    df = make_otv(ann_eq_biz=ann_eq_biz)
    d = store.matrix_dir(tmp_path, "syn_otv")
    store.write_full(d, df)

    n_ann_days = df.index.get_level_values(0).normalize().nunique()
    assert len(store.list_day_files(d)) == n_ann_days

    back = store.read_all(d)
    pd.testing.assert_frame_equal(back, df.sort_index(), check_exact=True)


def test_ottv_roundtrip_bitwise(tmp_path):
    df = make_ottv()
    d = store.matrix_dir(tmp_path, "syn_ottv")
    store.write_full(d, df)
    assert len(store.list_day_files(d)) == 3
    back = store.read_all(d)
    pd.testing.assert_frame_equal(back, df.sort_index(), check_exact=True)
    # 分钟级 index 完整保留 (文件按日切但行内保留分钟)
    assert back.index.equals(df.index)


def test_ov_snapshot_roundtrip(tmp_path):
    df = make_ov()
    d = store.matrix_dir(tmp_path, "syn_ov")
    store.write_full(d, df, snapshot_day="2026-07-07")
    files = store.list_day_files(d)
    assert [f.stem for f in files] == ["2026-07-07"]
    back = store.read_all(d)
    pd.testing.assert_frame_equal(back, df, check_exact=True)


def test_underscore_and_hidden_files_ignored(tmp_path):
    df = make_otv()
    d = store.matrix_dir(tmp_path, "syn_otv")
    store.write_full(d, df)
    (d / "_consolidated.parquet").write_bytes(b"junk")
    (d / ".DS_Store").write_bytes(b"junk")
    (d / "notes.txt").write_text("x")
    back = store.read_all(d)
    pd.testing.assert_frame_equal(back, df.sort_index(), check_exact=True)


def test_building_residue_not_polluting(tmp_path):
    df = make_otv()
    d = store.matrix_dir(tmp_path, "syn_otv")
    store.write_full(d, df)
    residue = tmp_path / f"syn_otv{store.BUILDING_SUFFIX}"
    residue.mkdir()
    (residue / "2026-01-05.parquet").write_bytes(b"junk")
    # list_matrices 不把 __building__ 残留当 matrix
    assert store.list_matrices(tmp_path) == ["syn_otv"]
    # 再次 write_full 自动清残留并成功
    store.write_full(d, df)
    assert not residue.exists()


def test_read_upto_and_between(tmp_path):
    df = make_otv(n_days=5)
    d = store.matrix_dir(tmp_path, "syn_otv")
    store.write_full(d, df)
    days = sorted({ts.strftime("%Y-%m-%d") for ts in df.index.get_level_values(0)})

    upto = store.read_upto(d, days[2])
    assert upto.index.get_level_values(0).max() == pd.Timestamp(days[2])

    mid = store.read_between(d, days[1], days[3])
    got_days = sorted({ts.strftime("%Y-%m-%d") for ts in mid.index.get_level_values(0)})
    assert got_days == days[1:4]


def test_columns_pruning_keeps_index(tmp_path):
    df = make_otv()
    d = store.matrix_dir(tmp_path, "syn_otv")
    store.write_full(d, df)
    sub = store.read_all(d, columns=[str(df.columns[0])])
    assert isinstance(sub.index, pd.MultiIndex)
    assert list(sub.columns) == [str(df.columns[0])]
    pd.testing.assert_frame_equal(sub, df.sort_index()[[df.columns[0]]], check_exact=True)


def test_write_full_atomic_replace(tmp_path):
    d = store.matrix_dir(tmp_path, "syn_otv")
    df1 = make_otv(n_days=3)
    store.write_full(d, df1)
    df2 = make_otv(n_days=6)
    store.write_full(d, df2)
    back = store.read_all(d)
    pd.testing.assert_frame_equal(back, df2.sort_index(), check_exact=True)
    # 旧日文件不残留 (整目录替换)
    assert len(store.list_day_files(d)) == df2.index.get_level_values(0).normalize().nunique()


def test_nat_index_rows_sentinel_file(tmp_path):
    """index 日期层含 NaT (上游数据瑕疵): 落 NAT_DAY 哨兵文件, 读回位级等价,
    水位不受影响, PIT 截断 (read_upto + 精确 ann<=T) 语义与旧单文件一致。"""
    df = make_otv(n_days=4)
    nat_row = df.iloc[[0]].copy()
    nat_row.index = pd.MultiIndex.from_tuples(
        [(pd.NaT, pd.NaT)], names=["ann_date", "biz_date"]
    )
    full = pd.concat([df, nat_row])

    d = store.matrix_dir(tmp_path, "syn_nat")
    store.write_full(d, full)
    stems = [f.stem for f in store.list_day_files(d)]
    assert store.NAT_DAY in stems
    assert store.watermark(d) == df.index.get_level_values(0).max()

    back = store.read_all(d)
    pd.testing.assert_frame_equal(back, full.sort_index(), check_exact=True)

    # read_upto 保留 NaT 文件 (与旧单文件读全表一致); 精确 ann<=T 过滤自然剔除 NaT 行
    T = df.index.get_level_values(0)[2]
    up = store.read_upto(d, T)
    ann = up.index.get_level_values("ann_date")
    visible = up[ann <= T]
    expected = full[full.index.get_level_values("ann_date") <= T]
    pd.testing.assert_frame_equal(visible, expected.sort_index(), check_exact=True)

    # append 幂等: NaT 组被跳过, 不触碰哨兵文件
    states = {f.name: f.stat().st_mtime_ns for f in store.list_day_files(d)}
    store.append_days(d, full)
    assert (d / f"{store.NAT_DAY}.parquet").stat().st_mtime_ns == states[f"{store.NAT_DAY}.parquet"]
