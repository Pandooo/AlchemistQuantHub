"""FMP EOD 可撮合行情事实，不把缺 bar 猜成停牌。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError

_INPUTS = (
    "fmp_us_acs_eod_1d_open",
    "fmp_us_acs_eod_1d_high",
    "fmp_us_acs_eod_1d_low",
    "fmp_us_acs_eod_1d_close",
    "fmp_us_acs_eod_1d_volume",
)


def build_legal_bar_view(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """输出 1=当日存在合法 OHLCV；未知/缺失保持 NaN。"""

    missing = sorted(set(_INPUTS) - set(frames))
    if missing:
        raise MatrixBuildError(f"FMP legal-bar 缺上游: {missing}")
    reference = frames[_INPUTS[0]]
    if not isinstance(reference.index, pd.MultiIndex) or reference.index.nlevels != 2:
        raise MatrixBuildError(f"{_INPUTS[0]} 必须是双 index matrix")
    if reference.columns.has_duplicates:
        raise MatrixBuildError(f"{_INPUTS[0]} 含重复 symbol 列")
    for name in _INPUTS[1:]:
        frame = frames[name]
        if not frame.index.equals(reference.index) or not frame.columns.equals(reference.columns):
            raise MatrixBuildError(f"FMP legal-bar 上游轴不一致: {_INPUTS[0]} vs {name}")

    open_, high, low, close, volume = (frames[name].astype("float64") for name in _INPUTS)
    valid = (
        np.isfinite(open_)
        & np.isfinite(high)
        & np.isfinite(low)
        & np.isfinite(close)
        & np.isfinite(volume)
        & open_.gt(0)
        & high.gt(0)
        & low.gt(0)
        & close.gt(0)
        & volume.ge(0)
        & high.ge(open_)
        & high.ge(low)
        & high.ge(close)
        & low.le(open_)
        & low.le(close)
    )
    return pd.DataFrame(
        np.where(valid, np.float32(1.0), np.float32(np.nan)),
        index=reference.index,
        columns=reference.columns,
        dtype="float32",
    )


class FmpUsAcsTrade1dLegalBarMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_trade_1d_legal_bar"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "FMP source-normalized full OHLCV matrices"
    transform_desc = "1 when positive ordered OHLC and finite nonnegative volume exist; otherwise NaN"
    derivation = "source_normalized legal-bar fact"
    owner_code = "matrix/fmp/us_acs_trade_state.py"
    rebuild_hint = (
        ".venv/bin/python3 -m quant_core.matrix build "
        "fmp_us_acs_trade_1d_legal_bar --force"
    )
    scope = "FMP 美股候选的官方 US session 日行情"
    adjusted = "not applicable"
    frequency = "1d"
    known_limitations = (
        "1 仅表示 FMP 当日存在合法 OHLCV，可用于判断能否按该 bar 撮合。",
        "NaN 是未知/无合法 bar，绝不等价于交易所停牌、退市或 OTC。",
        "长期停牌阈值属于下游参数，不在本 matrix 计算。",
    )
    dependencies = (
        MatrixDependency(ref="fmp_us_acs_eod_1d_open", ref_type="matrix", fields=()),
        MatrixDependency(ref="fmp_us_acs_eod_1d_high", ref_type="matrix", fields=()),
        MatrixDependency(ref="fmp_us_acs_eod_1d_low", ref_type="matrix", fields=()),
        MatrixDependency(ref="fmp_us_acs_eod_1d_close", ref_type="matrix", fields=()),
        MatrixDependency(ref="fmp_us_acs_eod_1d_volume", ref_type="matrix", fields=()),
    )

    def build(self, ctx):
        frames = {name: ctx.load_matrix(name, keep_ann=True) for name in _INPUTS}
        return build_legal_bar_view(frames)


def build_sessions_since_legal_bar_view(
    legal_bar: pd.DataFrame,
    *,
    column_chunk_size: int = 512,
) -> pd.DataFrame:
    """0=当日有合法 bar；缺 bar 后按官方 session 递增；首次 bar 前保持 NaN。"""
    if not isinstance(legal_bar.index, pd.MultiIndex) or legal_bar.index.nlevels != 2:
        raise MatrixBuildError("FMP sessions-since-legal-bar 上游必须是双 index matrix")
    if legal_bar.columns.has_duplicates:
        raise MatrixBuildError("FMP sessions-since-legal-bar 上游含重复 symbol")
    if column_chunk_size <= 0:
        raise ValueError("column_chunk_size 必须为正整数")
    row_count, column_count = legal_bar.shape
    result = np.full((row_count, column_count), np.nan, dtype="float32")
    rows = np.arange(row_count, dtype="int32")[:, None]
    for start in range(0, column_count, column_chunk_size):
        end = min(start + column_chunk_size, column_count)
        valid = legal_bar.iloc[:, start:end].notna().to_numpy(dtype=bool)
        last = np.where(valid, rows, -1).astype("int32", copy=False)
        np.maximum.accumulate(last, axis=0, out=last)
        age = (rows - last).astype("float32")
        age[last < 0] = np.nan
        result[:, start:end] = age
    return pd.DataFrame(
        result,
        index=legal_bar.index,
        columns=legal_bar.columns,
        dtype="float32",
    )


class FmpUsAcsTrade1dSessionsSinceLegalBarMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_trade_1d_sessions_since_legal_bar"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "fmp_us_acs_trade_1d_legal_bar"
    transform_desc = "official-session count since last finite legal OHLCV bar; pre-first-bar remains NaN"
    derivation = "parameter-free state variable"
    owner_code = "matrix/fmp/us_acs_trade_state.py"
    rebuild_hint = (
        ".venv/bin/python3 -m quant_core.matrix build "
        "fmp_us_acs_trade_1d_sessions_since_legal_bar --force"
    )
    scope = "FMP 美股候选的官方 US session 日行情"
    adjusted = "not applicable"
    frequency = "1d"
    known_limitations = (
        "数值只表示 FMP 距最近合法 bar 的官方交易日数，不证明交易所正式停牌。",
        "首次合法 bar 前保持 NaN，避免把上市前日期误计为长期停牌。",
        "长期无交易阈值属于下游 universe 参数，本 matrix 不内置阈值。",
    )
    dependencies = (
        MatrixDependency(
            ref="fmp_us_acs_trade_1d_legal_bar",
            ref_type="matrix",
            fields=(),
        ),
    )

    def build(self, ctx):
        legal_bar = ctx.load_matrix(
            "fmp_us_acs_trade_1d_legal_bar",
            keep_ann=True,
        )
        return build_sessions_since_legal_bar_view(legal_bar)
