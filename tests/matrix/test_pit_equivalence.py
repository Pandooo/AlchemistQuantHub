"""PIT 语义等价契约: 目录式读 + PIT 展开 == 旧单表逻辑 (合成数据)。

get_matrix 的 PIT 展开逻辑 (matrix_query.py): ann_date <= T 截断 →
reset ann_date → groupby(biz_date).last()。本测试在 store 读回结果上
复算该逻辑, 与直接在原 df 上复算比对 — 覆盖:
  - 行情形 (ann==biz)
  - 财务/一致预期形 (biz != ann; 含 biz_date > ann_date 的未来预测期)
  - read_upto 文件名预过滤不改变 PIT 结果 (T 截断轴 == 文件名轴)
  - 双 index matrix 的 start/end 不允许文件名预过滤 (证伪测试)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import store

from matrix_synthetic import make_otv


def pit_view(df: pd.DataFrame, T: pd.Timestamp) -> pd.DataFrame:
    """复刻 MatrixAdapter.get_matrix 的 PIT 展开 (ann<=T → groupby biz last)。"""
    ann = df.index.get_level_values("ann_date")
    cut = df[ann <= T]
    flat = cut.reset_index(level="ann_date", drop=True)
    return flat.groupby(level=0).last()


def make_consensus(n_days: int = 6, n_symbols: int = 3) -> pd.DataFrame:
    """一致预期形: biz_date (预测年度末) > ann_date, 且同 biz_date 多次修正。"""
    rng = np.random.default_rng(11)
    days = pd.date_range("2026-03-02", periods=n_days, freq="B")
    ann, biz = [], []
    for d in days:
        for year_end in ("2026-12-31", "2027-12-31"):
            ann.append(d)
            biz.append(pd.Timestamp(year_end))
    idx = pd.MultiIndex.from_arrays([ann, biz], names=["ann_date", "biz_date"])
    symbols = pd.Index([f"{i:06d}.SZ" for i in range(1, n_symbols + 1)], name="symbol")
    values = rng.normal(size=(len(idx), n_symbols)).astype("float32")
    return pd.DataFrame(values, index=idx, columns=symbols).sort_index()


def test_pit_equivalence_quote_form(tmp_path):
    df = make_otv(n_days=6, ann_eq_biz=True)
    d = store.matrix_dir(tmp_path, "syn_quote")
    store.write_full(d, df)
    days = sorted({ts for ts in df.index.get_level_values(0)})
    for T in (days[0], days[2], days[-1], days[-1] + pd.Timedelta(days=30)):
        expected = pit_view(df, T)
        got = pit_view(store.read_upto(d, T), T)
        pd.testing.assert_frame_equal(got, expected, check_exact=True, check_freq=False)


def test_pit_equivalence_financial_form(tmp_path):
    df = make_otv(n_days=6, ann_eq_biz=False)
    d = store.matrix_dir(tmp_path, "syn_fin")
    store.write_full(d, df)
    T = df.index.get_level_values(0).unique().sort_values()[3]
    expected = pit_view(df, T)
    got = pit_view(store.read_upto(d, T), T)
    pd.testing.assert_frame_equal(got, expected, check_exact=True, check_freq=False)


def test_pit_equivalence_consensus_future_biz(tmp_path):
    """biz_date > ann_date (预测期): T 截断按 ann_date 预过滤仍等价。"""
    df = make_consensus()
    d = store.matrix_dir(tmp_path, "syn_consensus")
    store.write_full(d, df)
    ann_days = df.index.get_level_values(0).unique().sort_values()
    for T in (ann_days[1], ann_days[-1]):
        expected = pit_view(df, T)
        got = pit_view(store.read_upto(d, T), T)
        pd.testing.assert_frame_equal(got, expected, check_exact=True, check_freq=False)


def test_consensus_start_end_must_not_prefilter_filenames(tmp_path):
    """证伪: 对双 index matrix 用文件名 (ann_date) 预过滤 start/end 会丢未来预测期行。

    正确口径: start/end 作用于展开后的 biz_date, 必须全量读回后再切。
    本测试固化「文件名预过滤是错的」这一事实, 防止 adapter 接线时误用
    read_between 处理双 index matrix。
    """
    df = make_consensus()
    d = store.matrix_dir(tmp_path, "syn_consensus")
    store.write_full(d, df)

    T = df.index.get_level_values(0).max()
    start, end = pd.Timestamp("2027-01-01"), pd.Timestamp("2027-12-31")

    # 正确: 全量 PIT 展开后按 biz_date 切
    full_pit = pit_view(store.read_upto(d, T), T)
    correct = full_pit[(full_pit.index >= start) & (full_pit.index <= end)]
    assert len(correct) > 0  # 2027 预测期存在

    # 错误: 文件名 (ann_date ∈ 2026-03) 预过滤 start=2027 → 全部丢失
    wrong_files = store.read_between(d, start, end)
    assert len(wrong_files) == 0 or wrong_files.empty
