"""FMP 复权/未复权价格对直接校准的后复权乘数。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError

_ADJUSTED_CLOSE = "fmp_us_acs_eod_1d_close"
_NOMINAL_CLOSE = "fmp_us_acs_eod_nominal_1d_close"


def _validated_axes(frame: pd.DataFrame, *, name: str) -> tuple[pd.DatetimeIndex, pd.Index]:
    if not isinstance(frame.index, pd.MultiIndex) or frame.index.nlevels != 2:
        raise MatrixBuildError(f"{name} 必须是双 index matrix")
    ann_dates = pd.DatetimeIndex(frame.index.get_level_values("ann_date")).normalize()
    biz_dates = pd.DatetimeIndex(frame.index.get_level_values("biz_date")).normalize()
    if not ann_dates.equals(biz_dates) or biz_dates.has_duplicates or not biz_dates.is_monotonic_increasing:
        raise MatrixBuildError(f"{name} 必须满足 ann_date==biz_date、唯一且单调")
    symbols = pd.Index([str(value).strip().upper() for value in frame.columns], name="symbol")
    if symbols.has_duplicates or (symbols == "").any():
        raise MatrixBuildError(f"{name} 证券轴为空或重复")
    return biz_dates, symbols


def build_price_pair_adjustment_views(
    adjusted_close: pd.DataFrame,
    nominal_close: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """由 adjusted/nominal 比值生成首个可比 bar=1 的后复权乘数。"""
    adjusted_dates, adjusted_symbols = _validated_axes(adjusted_close, name=_ADJUSTED_CLOSE)
    nominal_dates, nominal_symbols = _validated_axes(nominal_close, name=_NOMINAL_CLOSE)
    dates = adjusted_dates.intersection(nominal_dates, sort=False)
    symbols = adjusted_symbols.intersection(nominal_symbols, sort=False)
    if dates.empty or symbols.empty:
        raise MatrixBuildError("FMP adjusted/nominal close 无可比日期或证券")
    adjusted = adjusted_close.copy()
    adjusted.index = adjusted_dates
    adjusted.columns = adjusted_symbols
    nominal = nominal_close.copy()
    nominal.index = nominal_dates
    nominal.columns = nominal_symbols
    adjusted = adjusted.loc[dates, symbols].apply(pd.to_numeric, errors="coerce")
    nominal = nominal.loc[dates, symbols].apply(pd.to_numeric, errors="coerce")
    ratio = adjusted.divide(nominal)
    ratio = ratio.where(np.isfinite(ratio) & adjusted.gt(0) & nominal.gt(0) & ratio.gt(0))
    if not ratio.notna().any(axis=0).any():
        raise MatrixBuildError("FMP adjusted/nominal close 无有限正比值")

    anchors = ratio.bfill().iloc[0]
    price = ratio.divide(anchors, axis="columns")
    price = price.ffill()
    price.loc[:, anchors.isna()] = np.nan
    volume = price.rdiv(1.0)
    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    price.index = index
    volume.index = index
    price.columns = symbols
    volume.columns = symbols
    return {
        "fmp_us_acs_eod_1d_adj_factor_price_implied": price.astype("float32"),
        "fmp_us_acs_eod_1d_volume_adj_factor_price_implied": volume.astype("float32"),
    }


def _output(matrix_name: str, field: str, description: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name,
        fields_spec={
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "symbol",
            "field": field,
        },
        md_overrides={
            "matrix_source": f"{_ADJUSTED_CLOSE} / {_NOMINAL_CLOSE}",
            "transform_desc": description,
            "raw_fields": [],
            "extract_snippet": "adjusted_close / nominal_close; first comparable bar=1; forward-fill only after first comparable bar",
        },
    )


class FmpUsAcsPricePairAdjustmentMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_eod_1d_adj_factor_price_implied"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = f"{_ADJUSTED_CLOSE} / {_NOMINAL_CLOSE}"
    transform_desc = "provider adjusted/nominal close ratio normalized at first comparable bar; reciprocal volume/share scale"
    derivation = "source_normalized"
    scope = "FMP US adjusted and nominal EOD intersection"
    adjusted = "后复权乘数；首个可比 bar=1"
    frequency = "1d"
    known_limitations = (
        "这是 FMP 两条价格产品的直接校准线，不替代 splits-calendar 事件事实；事件审计仍使用 fmp_us_acs_eod_1d_adj_factor。",
        "FMP 报价精度会使比值在公司行动间出现微小日度浮动；模型价格直接消费 adjusted OHLC 时无需重复乘本因子。",
        "ticker 改名/复用仍不是永久证券身份；当前因子只保证同 ticker、同日期的两条 FMP 价格产品一致。",
        "现金分红不进入本因子；现金总收益由分红事件矩阵独立处理。",
    )
    outputs = (
        _output(
            "fmp_us_acs_eod_1d_adj_factor_price_implied",
            "adj_factor_price_implied",
            "FMP adjusted/nominal close 直接校准的后复权价格乘数",
        ),
        _output(
            "fmp_us_acs_eod_1d_volume_adj_factor_price_implied",
            "volume_adj_factor_price_implied",
            "价格对校准乘数的逐点倒数；用于量股尺度对照",
        ),
    )
    dependencies = (
        MatrixDependency(ref=_ADJUSTED_CLOSE, ref_type="matrix", fields=("close",)),
        MatrixDependency(ref=_NOMINAL_CLOSE, ref_type="matrix", fields=("adjClose",)),
    )

    def build(self, ctx):
        adjusted = ctx.load_matrix(_ADJUSTED_CLOSE, keep_ann=True)
        nominal = ctx.load_matrix(_NOMINAL_CLOSE, keep_ann=True)
        return build_price_pair_adjustment_views(adjusted, nominal)


__all__ = ["FmpUsAcsPricePairAdjustmentMatrix", "build_price_pair_adjustment_views"]
