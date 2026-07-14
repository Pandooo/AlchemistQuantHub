from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix.code_style import translate_columns, translate_index


def test_translate_columns_replaces_labels_without_copying_values() -> None:
    frame = pd.DataFrame(
        np.arange(6, dtype=np.float32).reshape(2, 3),
        columns=["600000.SH", "000001.SZ", "430047.BJ"],
    )

    translated = translate_columns(frame, "ricequant")

    assert translated.columns.tolist() == [
        "600000.XSHG",
        "000001.XSHE",
        "430047.BJSE",
    ]
    assert frame.columns.tolist() == ["600000.SH", "000001.SZ", "430047.BJ"]
    assert np.shares_memory(translated.to_numpy(copy=False), frame.to_numpy(copy=False))


def test_translate_index_replaces_labels_without_copying_values() -> None:
    series = pd.Series(
        np.arange(3, dtype=np.float32),
        index=pd.Index(["600000.SH", "000001.SZ", "430047.BJ"], name="symbol"),
    )

    translated = translate_index(series, "ricequant")

    assert translated.index.tolist() == [
        "600000.XSHG",
        "000001.XSHE",
        "430047.BJSE",
    ]
    assert series.index.tolist() == ["600000.SH", "000001.SZ", "430047.BJ"]
    assert np.shares_memory(translated.to_numpy(copy=False), series.to_numpy(copy=False))
