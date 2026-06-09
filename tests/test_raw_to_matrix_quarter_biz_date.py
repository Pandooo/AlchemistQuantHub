import pandas as pd

from quant_core.data.adapter.raw_to_matrix import convert


def test_raw_to_matrix_converts_quarter_biz_date_to_quarter_end(tmp_path):
    raw = pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000001.SZ"],
            "visible_date": ["2020-04-30", "2020-08-31"],
            "quarter": ["2020q1", "2020q2"],
            "value": [1.0, 2.0],
        }
    )

    paths = convert(
        raw_df=raw,
        matrix_name="ricequant_cn_eq_stock_fininfo_is_demo_eps",
        form="OTV",
        fields_spec={
            "ann_date_col": "visible_date",
            "biz_date_col": "quarter",
            "symbol_col": "symbol",
            "field": "value",
            "biz_date_is_quarter": True,
        },
        md_meta={
            "matrix_source": "unit-test",
            "transform_desc": "OTV quarter conversion",
            "raw_path": ".data/raw/ricequant/unit",
            "raw_fields": ["symbol", "visible_date", "quarter", "value"],
            "scope": "unit",
            "frequency": "1q",
            "adjusted": "N/A",
        },
        matrix_root=tmp_path,
    )

    matrix = pd.read_parquet(paths[0])
    assert matrix.index.get_level_values("ann_date").tolist() == [
        pd.Timestamp("2020-04-30"),
        pd.Timestamp("2020-08-31"),
    ]
    assert matrix.index.get_level_values("biz_date").tolist() == [
        pd.Timestamp("2020-03-31"),
        pd.Timestamp("2020-06-30"),
    ]
