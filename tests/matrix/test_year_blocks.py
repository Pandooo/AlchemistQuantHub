"""年块 + 水位年逐日混合布局契约 (2026-07-08 粒度修正)。

覆盖: write_full 跨年切分 / roundtrip 位级等价 / 年块行级精确过滤 /
watermark-coverage_start footer 路径 / compact_years 归并+幂等+水位年保护 /
同年并存自愈 / legacy _consolidated 清理 / append_days 增量兼容。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from quant_core.matrix import store

from matrix_synthetic import make_otv


def make_multi_year_otv(years=("2024", "2025", "2026"), days_per_year=4, n_symbols=3):
    """跨年双 index (ann==biz) 合成数据。"""
    rng = np.random.default_rng(3)
    days = []
    for y in years:
        days.extend(pd.date_range(f"{y}-03-01", periods=days_per_year, freq="B"))
    days = pd.DatetimeIndex(days)
    idx = pd.MultiIndex.from_arrays([days, days], names=["ann_date", "biz_date"])
    symbols = pd.Index([f"{i:06d}.SZ" for i in range(1, n_symbols + 1)], name="symbol")
    values = rng.normal(size=(len(idx), n_symbols)).astype("float32")
    return pd.DataFrame(values, index=idx, columns=symbols).sort_index()


def test_write_full_year_blocks_plus_hot_days(tmp_path):
    df = make_multi_year_otv()
    d = store.matrix_dir(tmp_path, "syn")
    store.write_full(d, df)

    year_files = sorted(f.name for f in store.list_year_files(d))
    day_files = sorted(f.name for f in store.list_day_files(d))
    assert year_files == ["2024.parquet", "2025.parquet"], "非水位年应年块化"
    assert len(day_files) == 4 and all(n.startswith("2026-") for n in day_files), "水位年应逐日"

    back = store.read_all(d)
    assert_frame_equal(back, df.sort_index(), check_freq=False)


def test_read_upto_row_precise_inside_year_block(tmp_path):
    df = make_multi_year_otv()
    d = store.matrix_dir(tmp_path, "syn")
    store.write_full(d, df)

    # 截断点落在 2024 年块内部 → 必须行级精确, 不能把整年读进来
    cutoff = pd.Timestamp("2024-03-04")
    got = store.read_upto(d, cutoff)
    expect = df[df.index.get_level_values(0) <= cutoff]
    assert_frame_equal(got, expect, check_freq=False)


def test_read_between_spanning_blocks(tmp_path):
    df = make_multi_year_otv()
    d = store.matrix_dir(tmp_path, "syn")
    store.write_full(d, df)

    lo, hi = pd.Timestamp("2024-03-05"), pd.Timestamp("2026-03-02")
    got = store.read_between(d, lo, hi)
    days = df.index.get_level_values(0)
    expect = df[(days >= lo) & (days <= hi)]
    assert_frame_equal(got, expect, check_freq=False)


def test_watermark_and_coverage_start(tmp_path):
    df = make_multi_year_otv()
    d = store.matrix_dir(tmp_path, "syn")
    store.write_full(d, df)

    days = df.index.get_level_values(0)
    # 水位年有日文件 → 文件名路径
    assert store.watermark(d) == days.max().normalize()
    # 起点在 2024 年块 → footer stats 路径
    assert store.coverage_start(d) == days.min().normalize()

    # 全年块中间态 (手工归并水位年) → watermark footer 路径
    for f in store.list_day_files(d):
        f.unlink()
    sub = df[days >= "2026-01-01"]
    store._atomic_to_parquet(sub, d / "2026.parquet")
    assert store.watermark(d) == days.max().normalize()


def test_compact_years_merges_and_protects_hot_year(tmp_path):
    df = make_multi_year_otv()
    d = store.matrix_dir(tmp_path, "syn")
    # 全逐日写入 (模拟旧纯单日布局)
    for day, sub in store.split_by_day(df).items():
        store.write_day(d, day, sub, allow_rewrite=True)
    assert len(store.list_day_files(d)) == 12
    # 塞一个 legacy consolidated 残留
    (d / "_consolidated_2026-03-04.parquet").write_bytes(b"stale")

    written = store.compact_years(d)
    assert sorted(p.name for p in written) == ["2024.parquet", "2025.parquet"]
    day_left = store.list_day_files(d)
    assert len(day_left) == 4 and all(f.stem.startswith("2026-") for f in day_left), "水位年日文件不动"
    assert not (d / "_consolidated_2026-03-04.parquet").exists(), "legacy 缓存应清理"

    back = store.read_all(d)
    assert_frame_equal(back, df.sort_index(), check_freq=False)

    # 幂等: 再跑无新增
    assert store.compact_years(d) == []


def test_same_year_coexist_self_heals(tmp_path):
    """compact 中断窗口: 年块已落、同年日文件未删完 → 读以年块为准, 重跑清残留。"""
    df = make_multi_year_otv(years=("2024", "2026"))
    d = store.matrix_dir(tmp_path, "syn")
    for day, sub in store.split_by_day(df).items():
        store.write_day(d, day, sub, allow_rewrite=True)
    # 手工造中断态: 写 2024 年块但不删日文件
    days = df.index.get_level_values(0)
    sub_2024 = df[days < "2025-01-01"]
    store._atomic_to_parquet(sub_2024, d / "2024.parquet")

    assert len(store.list_day_files(d)) == 8  # 日文件还在
    files = store.list_data_files(d)
    assert (d / "2024.parquet") in files
    assert not any(f.stem.startswith("2024-") for f in files), "同年日文件应被忽略"
    assert_frame_equal(store.read_all(d), df.sort_index(), check_freq=False)

    store.compact_years(d)
    assert not any(f.stem.startswith("2024-") for f in store.list_day_files(d)), "残留日文件应清掉"
    assert_frame_equal(store.read_all(d), df.sort_index(), check_freq=False)


def test_append_days_on_year_block_layout(tmp_path):
    df = make_multi_year_otv()
    d = store.matrix_dir(tmp_path, "syn")
    store.write_full(d, df)
    before = {f.name: f.stat().st_mtime_ns for f in store.list_data_files(d)}

    new_days = pd.date_range("2026-03-09", periods=2, freq="B")
    idx = pd.MultiIndex.from_arrays([new_days, new_days], names=["ann_date", "biz_date"])
    inc = pd.DataFrame(
        np.ones((2, 3), dtype="float32"),
        index=idx,
        columns=pd.Index([f"{i:06d}.SZ" for i in range(1, 4)], name="symbol"),
    )
    written = store.append_days(d, inc)
    assert len(written) == 2 and all(f.stem.startswith("2026-") for f in written)
    # 历史文件 (含年块) 零字节变动
    for f in store.list_data_files(d):
        if f.name in before:
            assert f.stat().st_mtime_ns == before[f.name], f"{f.name} 被触碰"

    back = store.read_all(d)
    assert_frame_equal(back, pd.concat([df, inc]).sort_index(), check_freq=False)


def test_single_year_stays_daily(tmp_path):
    """单年数据 (现状大多数增量场景) 布局与纯单日时代一致。"""
    df = make_otv(n_days=5)
    d = store.matrix_dir(tmp_path, "syn")
    store.write_full(d, df)
    assert store.list_year_files(d) == []
    assert len(store.list_day_files(d)) == 5
