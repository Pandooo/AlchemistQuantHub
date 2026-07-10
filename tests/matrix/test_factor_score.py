"""get_factor_score() 契约测试 — PIT 切片 / 截面提取 / keep_ann / 错误处理。

合成因子 score 数据写入临时目录, monkeypatch factor_result_root() 指向它,
验证 MatrixAdapter.get_factor_score() 的各项行为。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quant_core.matrix import MatrixAdapter


def _make_score(
    n_days: int = 10,
    n_symbols: int = 5,
    start: str = "2026-01-05",
    multiindex: bool = False,
) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    days = pd.date_range(start, periods=n_days, freq="B")
    symbols = pd.Index(
        [f"{i:06d}.XSHE" for i in range(1, n_symbols + 1)], name="symbol"
    )
    values = rng.normal(size=(n_days, n_symbols)).astype("float32")
    df = pd.DataFrame(values, index=days, columns=symbols)
    df.index.name = "date"
    if multiindex:
        df.index = pd.MultiIndex.from_arrays(
            [days, days], names=["ann_date", "biz_date"]
        )
    return df


@pytest.fixture
def factor_root(tmp_path, monkeypatch):
    root = tmp_path / "factor_result"
    root.mkdir()
    cat_dir = root / "profit"
    factor_dir = cat_dir / "gpm_ttm"
    factor_dir.mkdir(parents=True)
    _make_score().to_parquet(factor_dir / "score.parquet")

    cat_dir2 = root / "other"
    factor_dir2 = cat_dir2 / "internal_ai_gru_beta"
    factor_dir2.mkdir(parents=True)
    _make_score(n_days=8, n_symbols=3, start="2026-02-02", multiindex=True).to_parquet(
        factor_dir2 / "score.parquet"
    )

    monkeypatch.setattr(
        "quant_core.runtime.paths.factor_result_root",
        lambda: root,
    )
    return root


def test_basic_load(factor_root):
    adapter = MatrixAdapter()
    df = adapter.get_factor_score("profit/gpm_ttm")
    assert isinstance(df.index, pd.DatetimeIndex)
    assert df.index.name == "date"
    assert df.shape == (10, 5)
    assert list(df.columns) == [f"{i:06d}.XSHE" for i in range(1, 6)]


def test_pit_cutoff(factor_root):
    adapter = MatrixAdapter()
    full = adapter.get_factor_score("profit/gpm_ttm")
    mid = full.index[5]
    cut = adapter.get_factor_score("profit/gpm_ttm", T=mid)
    assert len(cut) == 6
    assert cut.index[-1] == mid
    assert (cut.index <= mid).all()


def test_dates_filter(factor_root):
    adapter = MatrixAdapter()
    full = adapter.get_factor_score("profit/gpm_ttm")
    target = pd.DatetimeIndex([full.index[1], full.index[5], full.index[8]])
    sliced = adapter.get_factor_score("profit/gpm_ttm", dates=target)
    assert len(sliced) == 3
    assert list(sliced.index) == list(target)


def test_universe_filter(factor_root):
    adapter = MatrixAdapter()
    cols = ["000001.XSHE", "000003.XSHE"]
    df = adapter.get_factor_score("profit/gpm_ttm", universe=cols)
    assert list(df.columns) == cols
    assert df.shape == (10, 2)


def test_keep_ann(factor_root):
    adapter = MatrixAdapter()
    df = adapter.get_factor_score("profit/gpm_ttm", keep_ann=True)
    assert isinstance(df.index, pd.MultiIndex)
    assert df.index.names == ["ann_date", "biz_date"]
    ann = df.index.get_level_values("ann_date")
    biz = df.index.get_level_values("biz_date")
    assert np.array_equal(ann.values, biz.values)


def test_multiindex_score_input(factor_root):
    adapter = MatrixAdapter()
    df = adapter.get_factor_score("other/internal_ai_gru_beta")
    assert isinstance(df.index, pd.DatetimeIndex)
    assert df.index.name == "date"
    assert df.shape == (8, 3)


def test_keep_ann_pit_consistency(factor_root):
    adapter = MatrixAdapter()
    full = adapter.get_factor_score("profit/gpm_ttm", keep_ann=True)
    mid = full.index.get_level_values("ann_date")[5]
    cut = adapter.get_factor_score(
        "profit/gpm_ttm", T=mid, keep_ann=True
    )
    ann_cut = cut.index.get_level_values("ann_date")
    assert (ann_cut <= mid).all()
    assert len(cut) == 6


def test_invalid_key_format(factor_root):
    adapter = MatrixAdapter()
    with pytest.raises(ValueError, match="factor_key"):
        adapter.get_factor_score("invalid_no_slash")


def test_missing_score(factor_root):
    adapter = MatrixAdapter()
    with pytest.raises(FileNotFoundError, match="因子 score 不存在"):
        adapter.get_factor_score("profit/nonexistent")


def test_case_insensitive_name(factor_root):
    adapter = MatrixAdapter()
    df_lower = adapter.get_factor_score("profit/gpm_ttm")
    df_upper = adapter.get_factor_score("profit/GPM_TTM")
    pd.testing.assert_frame_equal(df_lower, df_upper)
