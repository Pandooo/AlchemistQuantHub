"""增量写契约: 只新增文件、历史文件字节不变、幂等、不可变保护 (合成数据)。"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quant_core.matrix import store

from matrix_synthetic import make_otv


def _file_states(d) -> dict[str, tuple[int, float]]:
    return {f.name: (f.stat().st_size, f.stat().st_mtime_ns) for f in store.list_day_files(d)}


def test_append_days_only_writes_new_files(tmp_path):
    full = make_otv(n_days=8)
    days = sorted({ts.strftime("%Y-%m-%d") for ts in full.index.get_level_values(0)})
    ann = full.index.get_level_values(0)

    d = store.matrix_dir(tmp_path, "syn_otv")
    initial = full[ann <= pd.Timestamp(days[4])]
    store.write_full(d, initial)
    before = _file_states(d)

    written = store.append_days(d, full)
    after = _file_states(d)

    # 只新增 (含水位当日重写), 历史文件字节/时间戳不变
    new_names = {p.name for p in written}
    assert new_names == {f"{x}.parquet" for x in days[4:]}
    for name, state in before.items():
        if name != f"{days[4]}.parquet":  # 水位当日允许重写
            assert after[name] == state, f"历史文件 {name} 被改动"

    back = store.read_all(d)
    pd.testing.assert_frame_equal(back, full.sort_index(), check_exact=True)


def test_append_days_idempotent(tmp_path):
    full = make_otv(n_days=6)
    d = store.matrix_dir(tmp_path, "syn_otv")
    store.write_full(d, full)
    store.append_days(d, full)
    before = _file_states(d)
    # 除水位当日外, 重复 append 不触碰任何历史文件
    wm = store.watermark(d).strftime("%Y-%m-%d")
    store.append_days(d, full)
    after = _file_states(d)
    for name, state in before.items():
        if name != f"{wm}.parquet":
            assert after[name] == state


def test_write_day_immutability_guard(tmp_path):
    full = make_otv(n_days=5)
    d = store.matrix_dir(tmp_path, "syn_otv")
    store.write_full(d, full)
    days = sorted(f.stem for f in store.list_day_files(d))

    hist_day = days[1]
    sub = full[full.index.get_level_values(0) == pd.Timestamp(hist_day)]
    with pytest.raises(FileExistsError):
        store.write_day(d, hist_day, sub)
    # allow_rewrite 逃生口 (--force / 迁移) 可写
    store.write_day(d, hist_day, sub, allow_rewrite=True)

    # 水位当日重写允许 (盘中修正)
    wm_day = days[-1]
    sub_wm = full[full.index.get_level_values(0) == pd.Timestamp(wm_day)]
    store.write_day(d, wm_day, sub_wm)


def test_append_days_column_drift_monotonic_schema(tmp_path):
    """列漂移: 新 symbol 上市 → 新文件列 = 并集; 读回老日期该列为 NaN。"""
    base = make_otv(n_days=4, n_symbols=3)
    d = store.matrix_dir(tmp_path, "syn_otv")
    days = sorted({ts.strftime("%Y-%m-%d") for ts in base.index.get_level_values(0)})
    ann = base.index.get_level_values(0)
    store.write_full(d, base[ann <= pd.Timestamp(days[1])])

    # 新段多一个 symbol
    tail = base[ann > pd.Timestamp(days[1])].copy()
    tail["999999.SZ"] = np.float32(1.5)
    tail = tail.sort_index(axis=1)
    store.append_days(d, tail)

    assert "999999.SZ" in store.last_file_columns(d)
    back = store.read_all(d)
    assert list(back.columns) == sorted(set(base.columns) | {"999999.SZ"})
    # 老日期新列补 NaN, dtype 保持 float32
    old_rows = back[back.index.get_level_values(0) <= pd.Timestamp(days[1])]
    assert old_rows["999999.SZ"].isna().all()
    assert back["999999.SZ"].dtype == np.float32


def test_append_days_rejects_ov(tmp_path):
    ov = pd.DataFrame([[1.0]], index=pd.Index(["snap"]), columns=["a"])
    d = store.matrix_dir(tmp_path, "syn_ov")
    store.write_full(d, ov, snapshot_day="2026-07-01")
    with pytest.raises(ValueError):
        store.append_days(d, ov)
    # OV 增量 = 写当日新快照
    store.write_day(d, "2026-07-07", ov)
    assert store.watermark(d) == pd.Timestamp("2026-07-07")
