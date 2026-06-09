import pandas as pd

from quant_core.data.matrix.executor import _apply_derive_field


def test_derive_field_coalesce_prefers_first_non_missing_value():
    raw = pd.DataFrame(
        {
            "ann_dt": ["20180428", "20180430", "20180501"],
            "actual_ann_dt": ["20190424", "", None],
        }
    )

    out = _apply_derive_field(
        raw,
        {
            "name": "coalesce",
            "sources": ["actual_ann_dt", "ann_dt"],
            "field": "pit_ann_dt",
        },
        date_col=None,
    )

    assert out["pit_ann_dt"].tolist() == ["20190424", "20180430", "20180501"]
