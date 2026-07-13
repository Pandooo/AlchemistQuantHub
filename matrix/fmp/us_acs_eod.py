"""FMP us_acs_eod dataset — 美股日度行情 raw-direct matrix (class-base)。

每个字段一个 BaseMatrix 子类, 声明式装载 (form=OTV, ann==biz==date)。
raw 来源: .data/raw/fmp/us_acs_eod/{year}.parquet
产出: fmp_us_acs_eod_1d_{open,high,low,close,vwap,volume}
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW_DIR = ".data/raw/fmp/us_acs_eod"
_SYMBOL_COL = "symbol"
_DATE_COL = "date"

_EOD_FIELDS = ("open", "high", "low", "close", "vwap", "volume")


def _make_eod_class(field: str) -> type[BaseMatrix]:
    name = f"FmpUsAcsEod1d{field.replace('_', '').title()}Matrix"
    matrix_name = f"fmp_us_acs_eod_1d_{field}"
    return type(name, (BaseMatrix,), {
        "matrix_name": matrix_name,
        "source": "fmp",
        "author": "panyue",
        "form": "OTV",
        "raw_cache_dir": "fmp/us_acs_eod",
        "matrix_source": f"fmp.us_acs_eod - {field}",
        "transform_desc": "OTV dual index (ann==biz=date); direct raw field pivot",
        "scope": "美股全市场 (NYSE/NASDAQ/AMEX common stocks)",
        "adjusted": "split-adjusted",
        "frequency": "1d",
        "known_limitations": (
            "FMP prices are split-adjusted, not dividend-adjusted.",
            "停牌/无交易日无记录。",
        ),
        "fields_spec": {
            "date_col": _DATE_COL,
            "ann_date_col": _DATE_COL,
            "biz_date_col": _DATE_COL,
            "symbol_col": _SYMBOL_COL,
            "field": field,
        },
        "loader": {
            "type": "ParquetPartitionLoader",
            "mode": "incremental_with_overlap",
            "overlap_days": 10,
            "merge_policy": "keep_last",
            "select_columns": [_DATE_COL, _SYMBOL_COL, field],
            "dropna_subset": [field],
        },
        "dependencies": (
            MatrixDependency(
                ref=_RAW_DIR,
                ref_type="raw",
                fields=(_SYMBOL_COL, _DATE_COL, field),
            ),
        ),
    })


for _f in _EOD_FIELDS:
    _cls = _make_eod_class(_f)
    globals()[_cls.__name__] = _cls
