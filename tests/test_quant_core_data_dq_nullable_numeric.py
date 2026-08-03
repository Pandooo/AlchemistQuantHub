from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.data.dq import full_check
from quant_core.matrix import store


def test_full_check_supports_nullable_numeric_and_counts_inf(
    tmp_path,
) -> None:
    matrix_name = "nullable_numeric"
    frame = pd.DataFrame(
        {
            "nullable_int": pd.array([1, pd.NA, 3], dtype="Int16"),
            "nullable_flag": pd.array([0, 1, pd.NA], dtype="Int8"),
            "value": [1.0, np.inf, 3.0],
        },
        index=pd.date_range("2024-01-01", periods=3, name="date"),
    )
    store.write_full(store.matrix_dir(tmp_path, matrix_name), frame)

    report = full_check(matrix_name, matrix_root=tmp_path)

    assert report.inf_count == 1
    assert any(issue.code == "inf_present" for issue in report.issues)
    assert report.passed is False
