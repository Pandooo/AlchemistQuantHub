"""迁移核心不变式: 旧单文件 → split_by_day → 目录式 → 读回位级等价 (合成数据)。

迁移脚本 (bin/migrate_matrix_to_daily_dirs.py, A-PR3) 的三态断点续传逻辑
建立在本文件固化的 store 层不变式上。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import store

from matrix_synthetic import make_otv, make_ottv
from matrix_synthetic import make_consensus


def _legacy_single_file(tmp_path, name: str, df: pd.DataFrame):
    """模拟旧布局: root/<name>.parquet 单文件。"""
    p = tmp_path / f"{name}.parquet"
    df.to_parquet(p)
    return p


def _migrate_one(root, name: str) -> None:
    """迁移脚本核心流程的最小复刻 (与 bin 脚本共用 store 原语)。"""
    legacy = root / f"{name}.parquet"
    df = pd.read_parquet(legacy)

    migrating = root / f"{name}.__migrating__"
    parts = store.split_by_day(df)
    assert parts is not None
    migrating.mkdir()
    for day, sub in parts.items():
        sub.to_parquet(migrating / f"{day}.parquet")

    back = store._read_files(sorted(migrating.glob("*.parquet")))
    pd.testing.assert_frame_equal(back, df.sort_index(), check_exact=True)

    import os

    os.replace(migrating, root / name)
    legacy.unlink()


def test_migrate_roundtrip_otv(tmp_path):
    df = make_otv(n_days=7)
    _legacy_single_file(tmp_path, "m1", df)
    _migrate_one(tmp_path, "m1")

    assert not (tmp_path / "m1.parquet").exists()
    back = store.read_all(store.matrix_dir(tmp_path, "m1"))
    pd.testing.assert_frame_equal(back, df.sort_index(), check_exact=True)


def test_migrate_roundtrip_consensus_and_ottv(tmp_path):
    for name, df in (("mc", make_consensus()), ("mt", make_ottv())):
        _legacy_single_file(tmp_path, name, df)
        _migrate_one(tmp_path, name)
        back = store.read_all(store.matrix_dir(tmp_path, name))
        pd.testing.assert_frame_equal(back, df.sort_index(), check_exact=True)


def test_migration_interrupt_states(tmp_path):
    """三态断点续传: done / 双存在 / __migrating__ 残留。"""
    df = make_otv(n_days=4)

    # 态 1: 已迁移完成 (有目录无单文件) → skip 判定
    _legacy_single_file(tmp_path, "s1", df)
    _migrate_one(tmp_path, "s1")
    assert store.exists(store.matrix_dir(tmp_path, "s1"))
    assert not (tmp_path / "s1.parquet").exists()

    # 态 2: 目录与单文件并存 (删除前中断) → 目录内容与单文件等价, 可安全删单文件
    _legacy_single_file(tmp_path, "s2", df)
    parts = store.split_by_day(df)
    d2 = store.matrix_dir(tmp_path, "s2")
    d2.mkdir()
    for day, sub in parts.items():
        sub.to_parquet(d2 / f"{day}.parquet")
    back = store.read_all(d2)
    pd.testing.assert_frame_equal(back, df.sort_index(), check_exact=True)

    # 态 3: __migrating__ 残留 (写入中中断) → 删掉重来
    _legacy_single_file(tmp_path, "s3", df)
    stale = tmp_path / "s3.__migrating__"
    stale.mkdir()
    (stale / "2026-01-05.parquet").write_bytes(b"partial-junk")
    import shutil

    shutil.rmtree(stale)
    _migrate_one(tmp_path, "s3")
    back = store.read_all(store.matrix_dir(tmp_path, "s3"))
    pd.testing.assert_frame_equal(back, df.sort_index(), check_exact=True)
