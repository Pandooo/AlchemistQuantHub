"""FMP 日度历史市值隐含总股本 source-normalized matrix。

FMP ``historical-market-capitalization`` 声明 ``marketCap = price × shares
outstanding``。本矩阵在与 FMP full split-adjusted close 完全相同的日期/证券位置上做
代数反推；它不是独立供应商股本字段，也不提供历史自由流通股本。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError

_MARKET_CAP_MATRIX = "fmp_us_acs_mkt_cap_1d_market_cap"
_CLOSE_MATRIX = "fmp_us_acs_eod_1d_close"


def build_implied_outstanding_shares_view(
    market_cap: pd.DataFrame,
    close: pd.DataFrame,
) -> pd.DataFrame:
    """按 ``marketCap / close`` 反推 split-adjusted 总股本。"""

    if not isinstance(market_cap.index, pd.MultiIndex) or market_cap.index.nlevels != 2:
        raise MatrixBuildError(f"{_MARKET_CAP_MATRIX} 必须是双 index matrix")
    if not isinstance(close.index, pd.MultiIndex) or close.index.nlevels != 2:
        raise MatrixBuildError(f"{_CLOSE_MATRIX} 必须是双 index matrix")
    if not market_cap.index.equals(close.index):
        raise MatrixBuildError("FMP marketCap 与 close 日期轴不一致")
    if market_cap.columns.has_duplicates or close.columns.has_duplicates:
        raise MatrixBuildError("FMP marketCap/close 含重复 symbol 列")

    close_aligned = close.reindex(columns=market_cap.columns)
    market_cap_values = market_cap.astype("float64")
    close_values = close_aligned.astype("float64")
    valid = (
        np.isfinite(market_cap_values)
        & market_cap_values.gt(0)
        & np.isfinite(close_values)
        & close_values.gt(0)
    )
    shares = market_cap_values.div(close_values).where(valid)
    if np.isinf(shares.to_numpy(dtype="float64", na_value=np.nan)).any():
        raise MatrixBuildError("FMP implied outstanding shares 含 Inf")
    return shares


class FmpUsAcsShares1dOutstandingImpliedMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_shares_1d_outstanding_implied"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "FMP historical marketCap / FMP full split-adjusted close"
    transform_desc = "source-normalized algebraic identity: positive finite marketCap / positive finite close"
    derivation = "marketCap_t / close_t"
    owner_code = "matrix/fmp/us_acs_shares.py"
    rebuild_hint = (
        ".venv/bin/python3 -m quant_core.matrix build "
        "fmp_us_acs_shares_1d_outstanding_implied --force"
    )
    scope = "FMP 美股候选中同时有历史总市值与 full close 的证券"
    adjusted = "split/share-adjusted outstanding-shares scale"
    frequency = "1d"
    known_limitations = (
        "这是 FMP marketCap/close 的代数反推，不是独立 provider shares 字段。",
        "只代表总股本，不代表自由流通股本；缺任一上游时保持 NaN。",
        "FMP marketCap 单次 5000 行上限会使部分证券的最旧历史缺失。",
        "ticker 仍非永久证券 ID；ticker 复用需由后续 security master 隔离。",
    )
    dependencies = (
        MatrixDependency(
            ref="fmp_us_acs_mkt_cap_1d_market_cap",
            ref_type="matrix",
            fields=(),
        ),
        MatrixDependency(
            ref="fmp_us_acs_eod_1d_close",
            ref_type="matrix",
            fields=(),
        ),
    )

    def build(self, ctx):
        market_cap = ctx.load_matrix(_MARKET_CAP_MATRIX, keep_ann=True)
        close = ctx.load_matrix(_CLOSE_MATRIX, keep_ann=True)
        return build_implied_outstanding_shares_view(market_cap, close)
