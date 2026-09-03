"""价格湍流因子族（SPEC v0.1.7）。

本模块只做逐 bar 的确定性特征计算和 exact-month 线性模型推理。训练、标签构造与
artifact 写入由显式训练 runner 完成；任何 artifact 命令、缺失月度权重或合同不一致
都 fail closed。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency

VERSION = "0.1.7"
SPEC_HASH = "6b632914b8fe7b12c7342ade96ad20736bb5183ec4bbf62d79d711ec50992792"
CHECKPOINT_VERSION = "price_turbulence_hazard_npz_v2"
ARTIFACT_FORMAT = "aqh_numpy_linear_monthly_v1"

PE_CENTER_WINDOW = 756
PE_CENTER_MIN_OBS = math.ceil(PE_CENTER_WINDOW * 2 / 3)
TURBULENCE_WINDOW = 20
STATE_WINDOW = 756
STATE_MIN_OBS = 504
FLOW_WINDOW = 60
FLOW_MIN_OBS = 40
STYLE_WINDOW = 86
STYLE_COV_WINDOW = 60
STYLE_COV_MIN_OBS = 40
RESIDUAL_WINDOW = 60
RESIDUAL_MIN_OBS = 40
IMPACT_WINDOW = 20
IMPACT_MIN_OBS = 15
EPS_DECAY_LAMBDA = math.log(4.0)

F_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
F_ADJ = "ricequant_cn_eq_stock_quote_1d_adj_factor"
F_PE = "ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm"
F_EPS0 = "gogoal_cn_eq_stock_consensus_fy0_1d_con_eps"
F_EPS1 = "gogoal_cn_eq_stock_consensus_fy1_1d_con_eps"
F_EPS2 = "gogoal_cn_eq_stock_consensus_fy2_1d_con_eps"
F_TYPE0 = "gogoal_cn_eq_stock_consensus_fy0_1d_con_eps_type"
F_TYPE1 = "gogoal_cn_eq_stock_consensus_fy1_1d_con_eps_type"
F_TYPE2 = "gogoal_cn_eq_stock_consensus_fy2_1d_con_eps_type"
F_EPS_ROLL = "gogoal_cn_eq_stock_consensus_roll_raw_1d_con_eps_roll"
F_STYLE_RETURN = "ricequant_cn_eq_market_risk_factor_return_1d"
F_TURNOVER_VALUE = "ricequant_cn_eq_stock_quote_1d_total_turnover"
F_TURNOVER_RATE = "ricequant_cn_eq_stock_turnover_1d_today"
F_CIRCULATION_A = "ricequant_cn_eq_stock_shares_1d_circulation_a"
F_MARGIN = "ricequant_cn_eq_stock_margin_1d_total_balance"
F_CSI800 = "gild_cn_eq_stock_universe_1d_csi800_member"
F_CSI1000 = "gild_cn_eq_stock_universe_1d_csi1000_member"
F_CSI2000 = "gild_cn_eq_stock_universe_1d_csi2000_member"
F_SUSPENDED = "ricequant_cn_eq_stock_quote_1d_suspended"
F_ST = "ricequant_cn_cs_st"
F_LISTED = "ricequant_cn_cs_basicinfo_listed_date"
F_CALENDAR = "ricequant_cn_all_market_trading_calendar_1d_is_open"
F_PAST = "PT_PAST_TURBULENCE"
F_RESIDUAL = "PT_STYLE_RESIDUAL_RETURN"

STYLE_NAMES = (
    "size",
    "non_linear_size",
    "momentum",
    "liquidity",
    "book_to_price",
    "leverage",
    "growth",
    "earnings_yield",
    "beta",
    "residual_volatility",
)
STYLE_FIELDS = tuple(f"ricequant_cn_eq_stock_risk_style_1d_{name}" for name in STYLE_NAMES)

FLOW_FIELDS = {
    "xl": (
        "gild_cn_eq_stock_capflow_1d_buy_value_xl",
        "gild_cn_eq_stock_capflow_1d_sell_value_xl",
    ),
    "l": (
        "gild_cn_eq_stock_capflow_1d_buy_value_l",
        "gild_cn_eq_stock_capflow_1d_sell_value_l",
    ),
    "m": (
        "gild_cn_eq_stock_capflow_1d_buy_value_m",
        "gild_cn_eq_stock_capflow_1d_sell_value_m",
    ),
    "s": (
        "gild_cn_eq_stock_capflow_1d_buy_value_s",
        "gild_cn_eq_stock_capflow_1d_sell_value_s",
    ),
}

UNIVERSE_POLICY = {
    "source": "GILD historical index membership",
    "segments": {
        "2010-03-31/2014-10-16": ["CSI800"],
        "2014-10-17/2023-08-10": ["CSI800", "CSI1000"],
        "2023-08-11/+inf": ["CSI800", "CSI1000", "CSI2000"],
    },
    "excluded_exchanges": ["BSE"],
}
ELIGIBILITY_POLICY = {
    "intersection": [
        "dynamic_GILD_universe",
        "valid_analyst_equilibrium_anchor",
        "listed_at_least_120_trading_days",
        "not_ST",
        "not_suspended",
    ],
    "source_of_truth": "factor.py:_eligibility_mask via PIT state/feature collectors",
}
SCALER_POLICY = {
    "continuous": (
        "training median fill; center by same median; divide by 1.4826*MAD; "
        "nonconstant MAD=0 falls back to population std(ddof=0); clip[-8,8]"
    ),
    "missing_indicators": "fixed 0/1; fill=0; scale=1; unscaled",
    "constant_continuous": "only one finite unique value or all missing; preserve schema and emit zero",
}
EXPECTED_INPUT_MATRIX_FIELDS = frozenset(
    {
        F_CLOSE,
        F_ADJ,
        F_PE,
        F_EPS0,
        F_EPS1,
        F_EPS2,
        F_TYPE0,
        F_TYPE1,
        F_TYPE2,
        F_EPS_ROLL,
        F_STYLE_RETURN,
        *STYLE_FIELDS,
        F_TURNOVER_VALUE,
        F_TURNOVER_RATE,
        F_CIRCULATION_A,
        F_MARGIN,
        F_CSI800,
        F_CSI1000,
        F_CSI2000,
        F_SUSPENDED,
        F_ST,
        F_LISTED,
        F_CALENDAR,
        *(field for pair in FLOW_FIELDS.values() for field in pair),
    }
)

M0_LINEAR = (
    "past_turbulence",
    "log_q",
    "eps_valid_year_ratio",
    "eps_quality_mean",
    "eps_type4_share",
    "eps_revision_20",
    "eps_revision_60",
    "eps_missing_ratio_20",
    "eps_missing_ratio_60",
    "eps_curve_slope",
    "eps_curve_curvature",
    "eps_roll_gap",
)
M0_MISSING_BASE = (
    "eps_revision_20",
    "eps_revision_60",
    "eps_curve_slope",
    "eps_curve_curvature",
    "eps_roll_gap",
)
M1_LINEAR = (
    "style_transmission",
    "style_alignment",
    "wind_speed",
    "wind_rotation",
    "wind_acceleration",
    "flow_z_xl",
    "flow_z_l",
    "flow_z_m",
    "flow_z_s",
)
M2_LINEAR = (
    "style_sync_lmax",
    "style_sync_mean_abs_corr",
    "market_margin_intensity",
    "market_margin_coverage_count",
    "market_margin_coverage_floatcap_ratio",
    "topn_turnover_concentration",
    "market_turnover_crowding",
    "stock_turnover_crowding",
    "stock_margin_intensity",
    "residual_damping",
    "price_impact",
)
M2_SQUARE_BASE = M2_LINEAR[:9]


def _missing_name(name: str) -> str:
    return f"{name}__missing"


def _square_name(name: str) -> str:
    return f"{name}__square"


def _interaction_name(left: str, right: str) -> str:
    return f"{left}__x__{right}"


M3_INTERACTIONS = (
    *(
        _interaction_name("style_transmission", name)
        for name in (
            "style_sync_lmax",
            "topn_turnover_concentration",
            "market_margin_intensity",
            "stock_turnover_crowding",
            "stock_margin_intensity",
        )
    ),
    *(
        _interaction_name(f"flow_z_{bucket}", name)
        for bucket in ("xl", "l", "m", "s")
        for name in ("stock_turnover_crowding", "stock_margin_intensity", "price_impact")
    ),
    _interaction_name("style_transmission", "one_minus_residual_damping"),
    _interaction_name("flow_signed", "one_minus_residual_damping"),
    _interaction_name("style_transmission", "log_q"),
    _interaction_name("flow_signed", "log_q"),
    _interaction_name("style_alignment", "wind_speed"),
    _interaction_name("style_alignment", "wind_rotation"),
)

FEATURE_SCHEMA = (
    *M0_LINEAR,
    *(_missing_name(name) for name in M0_MISSING_BASE),
    *(_square_name(name) for name in M0_LINEAR),
    *M1_LINEAR,
    *(_missing_name(name) for name in M1_LINEAR),
    *M2_LINEAR,
    *(_missing_name(name) for name in M2_LINEAR),
    *(_square_name(name) for name in M2_SQUARE_BASE),
    *M3_INTERACTIONS,
)
STAGE_ENDPOINTS = {"M0": 29, "M1": 47, "M2": 78, "M3": 101}
STAGE_FEATURE_COUNTS = tuple(STAGE_ENDPOINTS.values())
MISSING_INDICATOR_NAMES = frozenset(
    (*(_missing_name(name) for name in M0_MISSING_BASE),)
    + (*(_missing_name(name) for name in M1_LINEAR),)
    + (*(_missing_name(name) for name in M2_LINEAR),)
)
_FEATURE_SCHEMA_PAYLOAD = [
    {
        "name": name,
        "is_missing_indicator": name in MISSING_INDICATOR_NAMES,
    }
    for name in FEATURE_SCHEMA
]
FEATURE_SCHEMA_HASH = hashlib.sha256(
    json.dumps(
        _FEATURE_SCHEMA_PAYLOAD,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
).hexdigest()

if len(FEATURE_SCHEMA) != 101 or len(set(FEATURE_SCHEMA)) != 101:
    raise RuntimeError("SPEC v0.1.7 feature schema 必须恰好包含101个不重复字段")
if STAGE_FEATURE_COUNTS != (29, 47, 78, 101):
    raise RuntimeError("SPEC v0.1.7 stage endpoints 不一致")


def _canonical_symbol(symbol: Any) -> str:
    value = str(symbol).strip().upper()
    replacements = {
        ".XSHG": ".SH",
        ".XSHE": ".SZ",
        ".XBSE": ".BJ",
        ".BJSE": ".BJ",
        ".XBEI": ".BJ",
    }
    for suffix, replacement in replacements.items():
        if value.endswith(suffix):
            return value[: -len(suffix)] + replacement
    return value


def _is_mainland_a(symbol: Any) -> bool:
    canonical = _canonical_symbol(symbol)
    return canonical.endswith((".SH", ".SZ")) and not canonical.endswith(".BJ")


def _dates(frame: pd.DataFrame) -> pd.DatetimeIndex:
    index = frame.index
    if isinstance(index, pd.MultiIndex):
        index = index.get_level_values(-1)
    return pd.DatetimeIndex(pd.to_datetime(index)).normalize()


def _numeric(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.apply(pd.to_numeric, errors="coerce").astype(float)


def _canonical_frame(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    canonical = pd.Index([_canonical_symbol(column) for column in result.columns])
    if canonical.has_duplicates:
        duplicates = canonical[canonical.duplicated()].unique().tolist()
        raise ValueError(f"股票代码规范化后重复: {duplicates[:5]}")
    result.columns = canonical
    result.index = _dates(result)
    return result


def _align_columns(frame: pd.DataFrame, columns: pd.Index) -> pd.DataFrame:
    original = pd.Index(columns)
    canonical = pd.Index([_canonical_symbol(column) for column in original])
    aligned = _canonical_frame(frame).reindex(columns=canonical)
    aligned.columns = original
    return aligned


def _current_date(data: Mapping[str, pd.DataFrame]) -> pd.Timestamp:
    for key in (F_EPS0, F_CLOSE, F_PAST, F_RESIDUAL, F_STYLE_RETURN):
        frame = data.get(key)
        if isinstance(frame, pd.DataFrame) and len(frame.index):
            return _dates(frame)[-1]
    raise ValueError("无法从逐bar输入确定当前交易日")


def _last_series(frame: pd.DataFrame, columns: pd.Index | None = None) -> pd.Series:
    result = frame.iloc[-1]
    if columns is not None:
        result = _align_columns(frame.iloc[[-1]], columns).iloc[-1]
    return pd.to_numeric(result, errors="coerce").astype(float)


def _eps_anchor_features(data: Mapping[str, pd.DataFrame]) -> dict[str, Any]:
    eps_frames = [_numeric(data[key]) for key in (F_EPS0, F_EPS1, F_EPS2)]
    columns = eps_frames[0].columns
    index = eps_frames[0].index
    eps_frames = [frame.reindex(index=index, columns=columns) for frame in eps_frames]
    type_frames = [_numeric(data[key]).reindex(index=index, columns=columns) for key in (F_TYPE0, F_TYPE1, F_TYPE2)]
    dates = _dates(eps_frames[0])
    n_dates = len(dates)
    n_columns = len(columns)
    eps = np.stack([frame.to_numpy(dtype=float) for frame in eps_frames], axis=0)
    eps_type = np.stack([frame.to_numpy(dtype=float) for frame in type_frames], axis=0)

    raw_time_weight = np.empty((3, n_dates, 1), dtype=float)
    for horizon in range(3):
        year_ends = pd.to_datetime([f"{date.year + horizon}-12-31" for date in dates], errors="raise")
        distance = (year_ends - dates).days.to_numpy(dtype=float) / 365.0
        raw_time_weight[horizon, :, 0] = np.exp(-EPS_DECAY_LAMBDA * np.abs(distance - 1.0))

    quality = np.zeros_like(eps_type, dtype=float)
    quality[eps_type == 1.0] = 1.0
    quality[eps_type == 2.0] = 0.5
    quality[eps_type == 4.0] = 0.25
    valid = np.isfinite(eps) & (eps > 0.0) & np.isin(eps_type, (1.0, 2.0, 4.0))
    final_weight = raw_time_weight * quality * valid
    denominator = final_weight.sum(axis=0)
    numerator = np.where(valid, eps, 0.0) * final_weight
    anchor_array = np.divide(
        numerator.sum(axis=0),
        denominator,
        out=np.full((n_dates, n_columns), np.nan, dtype=float),
        where=denominator > 0.0,
    )
    anchor = pd.DataFrame(anchor_array, index=index, columns=columns)

    current_valid = valid[:, -1, :]
    current_time_weight = raw_time_weight[:, -1, :]
    current_quality = quality[:, -1, :]
    quality_denominator = (current_time_weight * current_valid).sum(axis=0)
    quality_mean = np.divide(
        (current_time_weight * current_valid * current_quality).sum(axis=0),
        quality_denominator,
        out=np.full(n_columns, np.nan, dtype=float),
        where=quality_denominator > 0.0,
    )
    type4_share = np.divide(
        (current_time_weight * current_valid * (eps_type[:, -1, :] == 4.0)).sum(axis=0),
        quality_denominator,
        out=np.full(n_columns, np.nan, dtype=float),
        where=quality_denominator > 0.0,
    )

    current_eps = eps[:, -1, :]
    log_eps = np.full_like(current_eps, np.nan, dtype=float)
    np.log(current_eps, out=log_eps, where=current_valid)
    horizon = np.arange(3, dtype=float)[:, None]
    count = current_valid.sum(axis=0).astype(float)
    sum_h = np.where(current_valid, horizon, 0.0).sum(axis=0)
    sum_h2 = np.where(current_valid, horizon * horizon, 0.0).sum(axis=0)
    sum_y = np.nansum(log_eps, axis=0)
    sum_hy = np.nansum(horizon * log_eps, axis=0)
    slope_denominator = count * sum_h2 - sum_h * sum_h
    curve_slope = np.divide(
        count * sum_hy - sum_h * sum_y,
        slope_denominator,
        out=np.full(n_columns, np.nan, dtype=float),
        where=(count >= 2.0) & (slope_denominator > 0.0),
    )
    curve_curvature = np.full(n_columns, np.nan, dtype=float)
    all_three = current_valid.all(axis=0)
    curve_curvature[all_three] = log_eps[2, all_three] - 2.0 * log_eps[1, all_three] + log_eps[0, all_three]

    def revision(lag: int) -> pd.Series:
        if len(anchor) < lag + 1:
            return pd.Series(np.nan, index=columns, dtype=float)
        current = anchor.iloc[-1]
        previous = anchor.iloc[-lag - 1]
        valid_pair = (current > 0.0) & (previous > 0.0)
        return np.log((current / previous).where(valid_pair))

    def missing_ratio(lag: int) -> pd.Series:
        if len(anchor) < lag + 1:
            return pd.Series(np.nan, index=columns, dtype=float)
        return 1.0 - anchor.iloc[-(lag + 1) :].notna().sum(axis=0) / float(lag + 1)

    eps_roll = _last_series(data[F_EPS_ROLL], columns)
    anchor_current = anchor.iloc[-1]
    roll_valid = (anchor_current > 0.0) & (eps_roll > 0.0)
    roll_gap = np.log((anchor_current / eps_roll).where(roll_valid))

    return {
        "eps_anchor": anchor,
        "eps_valid_year_ratio": pd.Series(count / 3.0, index=columns),
        "eps_quality_mean": pd.Series(quality_mean, index=columns),
        "eps_type4_share": pd.Series(type4_share, index=columns),
        "eps_revision_20": revision(20),
        "eps_revision_60": revision(60),
        "eps_missing_ratio_20": missing_ratio(20),
        "eps_missing_ratio_60": missing_ratio(60),
        "eps_curve_slope": pd.Series(curve_slope, index=columns),
        "eps_curve_curvature": pd.Series(curve_curvature, index=columns),
        "eps_roll_gap": roll_gap,
    }


def _pe_center(pe_ttm: pd.DataFrame, columns: pd.Index | None = None) -> pd.Series:
    pe = _numeric(pe_ttm)
    if columns is not None:
        pe = _align_columns(pe, columns)
    history = pe.iloc[:-1].tail(PE_CENTER_WINDOW).where(lambda value: value > 0.0)
    count = history.notna().sum(axis=0)
    center = np.exp(np.log(history).median(axis=0, skipna=True))
    return center.where(count >= PE_CENTER_MIN_OBS)


def _equilibrium_components(
    data: Mapping[str, pd.DataFrame], eps_features: Mapping[str, Any] | None = None
) -> dict[str, pd.Series]:
    eps_features = _eps_anchor_features(data) if eps_features is None else eps_features
    anchor = eps_features["eps_anchor"].iloc[-1]
    columns = anchor.index
    close = _last_series(data[F_CLOSE], columns)
    pe_center = _pe_center(data[F_PE], columns)
    equilibrium = pe_center * anchor
    valid = (close > 0.0) & (equilibrium > 0.0)
    q = (close / equilibrium).where(valid)
    valid_equilibrium = equilibrium.where(valid)
    return {
        "q": q,
        "log_q": np.log(q),
        "log_pe": np.log(valid_equilibrium),
        "pe_center": pe_center,
    }


def _equilibrium_log_q(data: Mapping[str, pd.DataFrame]) -> pd.Series:
    return _equilibrium_components(data)["log_q"]


def _past_turbulence(log_q: pd.DataFrame) -> pd.Series:
    values = _numeric(log_q).tail(TURBULENCE_WINDOW)
    complete = values.notna().sum(axis=0) == TURBULENCE_WINDOW
    q = np.exp(values)
    return q.std(axis=0, ddof=0).where(complete)


def _style_frame(style_return: pd.DataFrame) -> pd.DataFrame:
    missing = sorted(set(STYLE_NAMES).difference(map(str, style_return.columns)))
    if missing:
        raise ValueError(f"十维风格收益缺列: {missing}")
    return _numeric(style_return.loc[:, list(STYLE_NAMES)])


def _speed_at(innovation: pd.DataFrame, smooth: pd.DataFrame, position: int) -> float:
    vector = smooth.iloc[position].to_numpy(dtype=float)
    if not np.isfinite(vector).all():
        return math.nan
    prior = innovation.iloc[:position].tail(STYLE_COV_WINDOW).dropna(how="any")
    if len(prior) < STYLE_COV_MIN_OBS:
        return math.nan
    covariance = np.cov(prior.to_numpy(dtype=float), rowvar=False, ddof=0)
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    lambda_max = float(eigenvalues.max(initial=0.0))
    if not math.isfinite(lambda_max) or lambda_max <= 0.0:
        return math.nan
    threshold = 10.0 * np.finfo(np.float64).eps * lambda_max
    inverse_values = np.zeros_like(eigenvalues)
    retained = eigenvalues > threshold
    inverse_values[retained] = 1.0 / eigenvalues[retained]
    pseudo_inverse = (eigenvectors * inverse_values) @ eigenvectors.T
    quadratic = float(vector @ pseudo_inverse @ vector)
    if not math.isfinite(quadratic):
        return math.nan
    return math.sqrt(max(quadratic, 0.0))


def _wind_state(style_return: pd.DataFrame) -> dict[str, Any]:
    factor_return = _style_frame(style_return)
    complete_rows = factor_return.notna().all(axis=1)
    factor_return = factor_return.where(complete_rows, np.nan)
    expectation = factor_return.ewm(span=20, adjust=False, min_periods=20).mean().shift(1)
    innovation = factor_return - expectation
    smooth = innovation.ewm(span=5, adjust=False, min_periods=5).mean()
    current_vector = smooth.iloc[-1].to_numpy(dtype=float)
    norm = float(np.linalg.norm(current_vector))
    if not np.isfinite(current_vector).all() or not math.isfinite(norm) or norm == 0.0:
        direction = pd.Series(np.nan, index=STYLE_NAMES, dtype=float)
    else:
        direction = pd.Series(current_vector / norm, index=STYLE_NAMES, dtype=float)

    speed = _speed_at(innovation, smooth, -1)
    lag_position = len(smooth) - 6
    lag_speed = math.nan if lag_position < 0 else _speed_at(innovation, smooth, lag_position)
    acceleration = (speed - lag_speed) / 5.0 if math.isfinite(speed) and math.isfinite(lag_speed) else math.nan
    rotation = math.nan
    if lag_position >= 0 and direction.notna().all():
        lag_vector = smooth.iloc[lag_position].to_numpy(dtype=float)
        lag_norm = float(np.linalg.norm(lag_vector))
        if np.isfinite(lag_vector).all() and math.isfinite(lag_norm) and lag_norm > 0.0:
            cosine = float(np.clip(direction.to_numpy() @ (lag_vector / lag_norm), -1.0, 1.0))
            rotation = math.acos(cosine) / 5.0

    sync_sample = factor_return.tail(STYLE_COV_WINDOW).dropna(how="any")
    sync_lmax = math.nan
    sync_mean_abs = math.nan
    if len(sync_sample) >= STYLE_COV_MIN_OBS:
        correlation = sync_sample.corr().to_numpy(dtype=float)
        if np.isfinite(correlation).all():
            sync_lmax = float(np.linalg.eigvalsh(correlation).max()) / len(STYLE_NAMES)
            off_diagonal = correlation[~np.eye(len(STYLE_NAMES), dtype=bool)]
            sync_mean_abs = float(np.mean(np.abs(off_diagonal)))

    return {
        "style_innovation": innovation.iloc[-1].reindex(STYLE_NAMES),
        "style_direction": direction,
        "wind_speed": speed,
        "wind_rotation": rotation,
        "wind_acceleration": acceleration,
        "style_sync_lmax": sync_lmax,
        "style_sync_mean_abs_corr": sync_mean_abs,
    }


def _dynamic_pool_mask(
    data: Mapping[str, pd.DataFrame],
    columns: pd.Index,
    current_date: pd.Timestamp,
) -> pd.Series:
    date = pd.Timestamp(current_date).normalize()
    result = pd.Series(False, index=columns, dtype=bool)

    def membership(field: str) -> pd.Series:
        frame = data[field]
        frame_dates = _dates(frame)
        positions = np.flatnonzero(frame_dates == date)
        if not len(positions):
            return pd.Series(False, index=columns, dtype=bool)
        values = _align_columns(frame.iloc[[int(positions[-1])]], columns).iloc[-1]
        return pd.to_numeric(values, errors="coerce").eq(1.0)

    result |= membership(F_CSI800)
    if date >= pd.Timestamp("2014-10-17"):
        result |= membership(F_CSI1000)
    if date >= pd.Timestamp("2023-08-11"):
        result |= membership(F_CSI2000)
    exchange_ok = pd.Series([_is_mainland_a(symbol) for symbol in columns], index=columns)
    return result & exchange_ok


def _aligned_market_frames(data: Mapping[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    close = _canonical_frame(_numeric(data[F_CLOSE]))
    fields = (
        F_ADJ,
        F_TURNOVER_VALUE,
        F_CIRCULATION_A,
        F_MARGIN,
        F_CSI800,
        F_CSI1000,
        F_CSI2000,
    )
    result = {F_CLOSE: close}
    for field in fields:
        result[field] = _canonical_frame(_numeric(data[field])).reindex(index=close.index, columns=close.columns)
    return result


def _market_return_current(data: Mapping[str, pd.DataFrame], frames: Mapping[str, pd.DataFrame] | None = None) -> float:
    if frames is None:
        close_frame = _canonical_frame(_numeric(data[F_CLOSE]))
        aligned = {F_CLOSE: close_frame}
        for field in (F_ADJ, F_CIRCULATION_A, F_CSI800, F_CSI1000, F_CSI2000):
            aligned[field] = _canonical_frame(_numeric(data[field])).reindex(
                index=close_frame.index, columns=close_frame.columns
            )
    else:
        aligned = dict(frames)
    close = aligned[F_CLOSE]
    adjusted = close * aligned[F_ADJ]
    if len(adjusted) < 2:
        return math.nan
    stock_return = adjusted.iloc[-1] / adjusted.iloc[-2] - 1.0
    weight = aligned[F_CIRCULATION_A].iloc[-2] * close.iloc[-2]
    pool = _dynamic_pool_mask(data, close.columns, close.index[-1])
    valid = pool & stock_return.notna() & weight.notna() & (weight > 0.0)
    denominator = float(weight[valid].sum())
    if not math.isfinite(denominator) or denominator <= 0.0:
        return math.nan
    return float((stock_return[valid] * weight[valid]).sum() / denominator)


def _market_features(data: Mapping[str, pd.DataFrame]) -> dict[str, Any]:
    state = _wind_state(data[F_STYLE_RETURN])
    frames = _aligned_market_frames(data)
    close = frames[F_CLOSE]
    columns = close.columns
    dates = close.index
    allowed_exchange = np.array([_is_mainland_a(symbol) for symbol in columns], dtype=bool)
    m800 = frames[F_CSI800].eq(1.0).to_numpy(dtype=bool)
    m1000 = frames[F_CSI1000].eq(1.0).to_numpy(dtype=bool)
    m2000 = frames[F_CSI2000].eq(1.0).to_numpy(dtype=bool)
    gate1000 = np.asarray(dates >= pd.Timestamp("2014-10-17"), dtype=bool)[:, None]
    gate2000 = np.asarray(dates >= pd.Timestamp("2023-08-11"), dtype=bool)[:, None]
    pool = (m800 | (m1000 & gate1000) | (m2000 & gate2000)) & allowed_exchange[None, :]

    close_array = close.to_numpy(dtype=float)
    turnover = frames[F_TURNOVER_VALUE].to_numpy(dtype=float)
    float_cap = frames[F_CIRCULATION_A].to_numpy(dtype=float) * close_array
    valid_turnover_cap = pool & np.isfinite(turnover) & (turnover > 0.0) & np.isfinite(float_cap) & (float_cap > 0.0)
    turnover_sum = np.where(valid_turnover_cap, turnover, 0.0).sum(axis=1)
    cap_sum = np.where(valid_turnover_cap, float_cap, 0.0).sum(axis=1)
    daily_market_turnover = np.divide(
        turnover_sum,
        cap_sum,
        out=np.full(len(dates), np.nan, dtype=float),
        where=cap_sum > 0.0,
    )
    turnover_5d = pd.Series(daily_market_turnover, index=dates).rolling(5, min_periods=5).mean()
    current_turnover_5d = turnover_5d.iloc[-1]
    turnover_history = turnover_5d.iloc[:-1].tail(756).dropna()
    market_turnover_crowding = math.nan
    if len(turnover_history) >= 504 and math.isfinite(current_turnover_5d):
        market_turnover_crowding = float(np.mean(turnover_history.to_numpy(dtype=float) <= current_turnover_5d))

    current_turnover = turnover[-1]
    current_pool = pool[-1]
    top_valid = current_pool & np.isfinite(current_turnover) & (current_turnover >= 0.0)
    current_total = float(current_turnover[top_valid].sum())
    topn_concentration = math.nan
    if current_total > 0.0:
        values = current_turnover[top_valid]
        top_values = np.sort(values)[-min(50, len(values)) :]
        topn_concentration = float(top_values.sum() / current_total)

    margin = frames[F_MARGIN].to_numpy(dtype=float)[-1]
    current_cap = float_cap[-1]
    cap_valid = current_pool & np.isfinite(current_cap) & (current_cap > 0.0)
    report_valid = cap_valid & np.isfinite(margin)
    report_cap = float(current_cap[report_valid].sum())
    all_cap = float(current_cap[cap_valid].sum())
    market_margin_intensity = math.nan
    coverage_ratio = math.nan
    if report_cap > 0.0:
        market_margin_intensity = float(margin[report_valid].sum() / report_cap)
    if all_cap > 0.0:
        coverage_ratio = report_cap / all_cap

    state.update(
        {
            "market_margin_intensity": market_margin_intensity,
            "market_margin_coverage_count": float(report_valid.sum()),
            "market_margin_coverage_floatcap_ratio": coverage_ratio,
            "topn_turnover_concentration": topn_concentration,
            "market_turnover_crowding": market_turnover_crowding,
            "market_return": _market_return_current(data, frames),
        }
    )
    return state


def _style_exposure(data: Mapping[str, pd.DataFrame], columns: pd.Index) -> pd.DataFrame:
    exposure = pd.DataFrame(index=columns, columns=STYLE_NAMES, dtype=float)
    for name, field in zip(STYLE_NAMES, STYLE_FIELDS, strict=True):
        frame = _align_columns(data[field], columns)
        exposure[name] = pd.to_numeric(frame.iloc[-2], errors="coerce") if len(frame) >= 2 else np.nan
    return exposure


def _flow_features(data: Mapping[str, pd.DataFrame], columns: pd.Index | None = None) -> dict[str, pd.Series]:
    if columns is None:
        columns = data[next(iter(FLOW_FIELDS.values()))[0]].columns
    turnover = _align_columns(data[F_TURNOVER_VALUE], columns)
    turnover = _numeric(turnover).where(lambda value: value > 0.0)
    result: dict[str, pd.Series] = {}
    z_values: list[pd.Series] = []
    for bucket, (buy_field, sell_field) in FLOW_FIELDS.items():
        buy = _numeric(_align_columns(data[buy_field], columns))
        sell = _numeric(_align_columns(data[sell_field], columns))
        ratio = (buy - sell) / turnover
        history = ratio.iloc[:-1].tail(FLOW_WINDOW)
        count = history.notna().sum(axis=0)
        median = history.median(axis=0, skipna=True)
        mad = history.sub(median, axis="columns").abs().median(axis=0, skipna=True)
        scale = 1.4826 * mad
        z_value = ((ratio.iloc[-1] - median) / scale).where((count >= FLOW_MIN_OBS) & (scale > 0.0))
        result[f"flow_z_{bucket}"] = z_value
        z_values.append(z_value)
    z_frame = pd.concat(z_values, axis=1)
    all_valid = z_frame.notna().all(axis=1)
    result["flow_signed"] = z_frame.mean(axis=1).where(all_valid)
    result["flow_shock"] = np.sqrt((z_frame * z_frame).sum(axis=1)).where(all_valid)
    result["large_small_divergence"] = (
        z_frame.iloc[:, 0] + z_frame.iloc[:, 1] - z_frame.iloc[:, 2] - z_frame.iloc[:, 3]
    ).where(all_valid)
    return result


def _ar_damping(residual: pd.DataFrame) -> pd.Series:
    values = _numeric(residual).tail(RESIDUAL_WINDOW)
    lagged = values.shift(1)
    pair_valid = values.notna() & lagged.notna()
    count = pair_valid.sum(axis=0)
    x = lagged.where(pair_valid)
    y = values.where(pair_valid)
    x_mean = x.mean(axis=0)
    y_mean = y.mean(axis=0)
    centered_x = x.sub(x_mean, axis="columns")
    denominator = (centered_x * centered_x).sum(axis=0, min_count=1)
    numerator = (centered_x * y.sub(y_mean, axis="columns")).sum(axis=0, min_count=1)
    phi = (numerator / denominator).where((count >= RESIDUAL_MIN_OBS) & (denominator > 0.0))
    return 1.0 - phi.clip(lower=0.0, upper=0.99)


def _price_impact(residual: pd.DataFrame, turnover_rate: pd.DataFrame) -> pd.Series:
    columns = residual.columns
    residual_aligned = _numeric(_align_columns(residual, columns))
    turnover_aligned = _numeric(_align_columns(turnover_rate, columns))
    common_dates = residual_aligned.index.intersection(turnover_aligned.index)
    residual_values = residual_aligned.reindex(common_dates).tail(IMPACT_WINDOW)
    turnover = turnover_aligned.reindex(common_dates).tail(IMPACT_WINDOW) / 100.0
    turnover = turnover.where(turnover > 0.0)
    ratio = residual_values.abs() / turnover
    count = ratio.notna().sum(axis=0)
    return ratio.median(axis=0, skipna=True).where(count >= IMPACT_MIN_OBS)


def _risk_set(past_turbulence: pd.DataFrame) -> pd.Series:
    values = _numeric(past_turbulence)
    current = values.iloc[-1]
    history = values.iloc[:-1].tail(STATE_WINDOW)
    count = history.notna().sum(axis=0)
    threshold = history.quantile(0.70, axis=0, interpolation="linear")
    return (current <= threshold) & current.notna() & (count >= STATE_MIN_OBS)


def _stock_turnover_crowding(turnover_rate: pd.DataFrame, columns: pd.Index) -> pd.Series:
    values = _numeric(_align_columns(turnover_rate, columns)) / 100.0
    mean_5d = values.rolling(5, min_periods=5).mean()
    current = mean_5d.iloc[-1]
    history = mean_5d.iloc[:-1].tail(252)
    count = history.notna().sum(axis=0)
    cdf = history.le(current, axis="columns").sum(axis=0) / count.where(count > 0)
    return cdf.where(current.notna() & (count >= 126))


def _stock_features(data: Mapping[str, pd.DataFrame], market_state: Mapping[str, Any]) -> pd.DataFrame:
    eps = _eps_anchor_features(data)
    columns = eps["eps_anchor"].columns
    primitive = pd.DataFrame(index=columns, dtype=float)
    primitive["past_turbulence"] = _last_series(data[F_PAST], columns)
    equilibrium = _equilibrium_components(data, eps)
    primitive["log_q"] = equilibrium["log_q"].reindex(columns)
    for name in M0_LINEAR[2:]:
        primitive[name] = pd.Series(eps[name], index=columns)

    exposure = _style_exposure(data, columns)
    innovation = pd.Series(market_state["style_innovation"], index=STYLE_NAMES, dtype=float)
    direction = pd.Series(market_state["style_direction"], index=STYLE_NAMES, dtype=float)
    exposure_valid = exposure.notna().all(axis=1)
    primitive["style_transmission"] = (
        exposure.mul(innovation, axis="columns").sum(axis=1).where(exposure_valid & innovation.notna().all())
    )
    primitive["style_alignment"] = (
        exposure.mul(direction, axis="columns").sum(axis=1).where(exposure_valid & direction.notna().all())
    )
    for name in ("wind_speed", "wind_rotation", "wind_acceleration"):
        primitive[name] = float(market_state[name])

    flow = _flow_features(data, columns)
    for name in ("flow_z_xl", "flow_z_l", "flow_z_m", "flow_z_s", "flow_signed"):
        primitive[name] = flow[name].reindex(columns)

    for name in M2_LINEAR[:7]:
        primitive[name] = float(market_state[name])
    primitive["stock_turnover_crowding"] = _stock_turnover_crowding(data[F_TURNOVER_RATE], columns)
    close = _last_series(data[F_CLOSE], columns)
    circulation = _last_series(data[F_CIRCULATION_A], columns)
    float_cap = close * circulation
    margin = _last_series(data[F_MARGIN], columns)
    primitive["stock_margin_intensity"] = (margin / float_cap).where(margin.notna() & (float_cap > 0.0))
    residual = _numeric(_align_columns(data[F_RESIDUAL], columns))
    primitive["residual_damping"] = _ar_damping(residual)
    primitive["price_impact"] = _price_impact(residual, data[F_TURNOVER_RATE])
    return primitive


def _primitive_features(
    data: Mapping[str, pd.DataFrame], market_state: Mapping[str, Any] | None = None
) -> pd.DataFrame:
    state = _market_features(data) if market_state is None else market_state
    return _stock_features(data, state)


def _assemble_feature_frame(primitive: pd.DataFrame) -> pd.DataFrame:
    feature: dict[str, pd.Series] = {}
    for name in M0_LINEAR:
        feature[name] = primitive[name]
    for name in M0_MISSING_BASE:
        feature[_missing_name(name)] = primitive[name].isna().astype(float)
    for name in M0_LINEAR:
        feature[_square_name(name)] = primitive[name] * primitive[name]
    for name in M1_LINEAR:
        feature[name] = primitive[name]
    for name in M1_LINEAR:
        feature[_missing_name(name)] = primitive[name].isna().astype(float)
    for name in M2_LINEAR:
        feature[name] = primitive[name]
    for name in M2_LINEAR:
        feature[_missing_name(name)] = primitive[name].isna().astype(float)
    for name in M2_SQUARE_BASE:
        feature[_square_name(name)] = primitive[name] * primitive[name]

    for right in (
        "style_sync_lmax",
        "topn_turnover_concentration",
        "market_margin_intensity",
        "stock_turnover_crowding",
        "stock_margin_intensity",
    ):
        feature[_interaction_name("style_transmission", right)] = primitive["style_transmission"] * primitive[right]
    for bucket in ("xl", "l", "m", "s"):
        left = f"flow_z_{bucket}"
        for right in ("stock_turnover_crowding", "stock_margin_intensity", "price_impact"):
            feature[_interaction_name(left, right)] = primitive[left] * primitive[right]
    one_minus_damping = 1.0 - primitive["residual_damping"]
    feature[_interaction_name("style_transmission", "one_minus_residual_damping")] = (
        primitive["style_transmission"] * one_minus_damping
    )
    feature[_interaction_name("flow_signed", "one_minus_residual_damping")] = (
        primitive["flow_signed"] * one_minus_damping
    )
    feature[_interaction_name("style_transmission", "log_q")] = primitive["style_transmission"] * primitive["log_q"]
    feature[_interaction_name("flow_signed", "log_q")] = primitive["flow_signed"] * primitive["log_q"]
    feature[_interaction_name("style_alignment", "wind_speed")] = primitive["style_alignment"] * primitive["wind_speed"]
    feature[_interaction_name("style_alignment", "wind_rotation")] = (
        primitive["style_alignment"] * primitive["wind_rotation"]
    )
    return pd.DataFrame(feature, index=primitive.index, dtype=float).loc[:, list(FEATURE_SCHEMA)]


def _build_feature_frame(
    data: Mapping[str, pd.DataFrame], market_state: Mapping[str, Any] | None = None
) -> pd.DataFrame:
    return _assemble_feature_frame(_primitive_features(data, market_state))


def _eligibility_mask(data: Mapping[str, pd.DataFrame], primitive: pd.DataFrame) -> pd.Series:
    columns = primitive.index
    current_date = _current_date(data)
    eligible = _dynamic_pool_mask(data, columns, current_date)
    eligible &= primitive["log_q"].notna()
    st = _last_series(data[F_ST], columns).fillna(0.0)
    suspended = _last_series(data[F_SUSPENDED], columns).fillna(0.0)
    eligible &= st.eq(0.0) & suspended.eq(0.0)

    calendar_dates = _dates(data[F_CALENDAR])
    if len(calendar_dates) < 121:
        raise ValueError(
            f"上市120交易日资格需要121个交易日历观测；当前仅收到{len(calendar_dates)}个，拒绝静默输出全NaN"
        )
    listing_cutoff = calendar_dates[-121]
    listed_raw = _align_columns(data[F_LISTED].iloc[[-1]], columns).iloc[-1]
    listed = pd.to_datetime(listed_raw, errors="coerce").dt.normalize()
    eligible &= listed.notna() & listed.le(listing_cutoff)
    return eligible


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _current_code_hash() -> str:
    return hashlib.sha256(Path(__file__).resolve().read_bytes()).hexdigest()


def _artifact_root() -> Path:
    parent = Path(__file__).resolve().parent
    project = parent.parent if parent.name == "exploration" else parent
    return project / "artifacts" / "monthly"


def _artifact_array_key(head: str, stage: str, part: str) -> str:
    return f"{head}_{stage.lower()}_{part}"


def _payload_hash(payload: Mapping[str, np.ndarray]) -> str:
    digest = hashlib.sha256()
    for name in sorted(payload):
        array = np.ascontiguousarray(np.asarray(payload[name]))
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(array.dtype.str.encode("ascii"))
        digest.update(b"\0")
        digest.update(_canonical_json(list(array.shape)).encode("ascii"))
        digest.update(b"\0")
        digest.update(array.tobytes(order="C"))
    return digest.hexdigest()


def _decode_manifest(array: np.ndarray) -> dict[str, Any]:
    value = np.asarray(array)
    if value.ndim != 0 or value.dtype.kind not in {"U", "S"}:
        raise ValueError("artifact manifest_json 必须是NPZ内的标量UTF-8字符串")
    raw = value.item()
    text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
    manifest = json.loads(text)
    if not isinstance(manifest, dict):
        raise ValueError("artifact manifest_json 必须解码为object")
    return manifest


def _validate_artifact_manifest(
    manifest: Mapping[str, Any],
    current_date: pd.Timestamp,
    month: str,
    calendar_dates: pd.DatetimeIndex,
) -> None:
    required = {
        "artifact_format",
        "artifact_format_version",
        "checkpoint_version",
        "spec_version",
        "serving_month",
        "train_asof",
        "label_cutoff",
        "max_feature_anchor",
        "serving_start",
        "serving_end",
        "symbol_universe_asof",
        "symbol_count",
        "universe_policy",
        "eligibility_policy",
        "feature_schema",
        "feature_schema_hash",
        "stage_endpoints",
        "scaler",
        "hyperparameters",
        "spec_hash",
        "code_hash",
        "research_source_sha256",
        "training_source_sha256",
        "input_matrix_watermarks",
        "model_inventory",
        "global_stride",
        "validation_days",
        "purge_days",
        "payload_hash",
        "manifest_hash",
    }
    missing = sorted(required.difference(manifest))
    if missing:
        raise ValueError(f"月度artifact manifest缺字段: {missing}")
    without_hash = {key: value for key, value in manifest.items() if key != "manifest_hash"}
    expected_manifest_hash = hashlib.sha256(_canonical_json(without_hash).encode("utf-8")).hexdigest()
    if manifest["manifest_hash"] != expected_manifest_hash:
        raise ValueError("月度artifact manifest_hash不匹配")
    if manifest["checkpoint_version"] != CHECKPOINT_VERSION:
        raise ValueError("月度artifact checkpoint_version不匹配")
    if manifest["spec_version"] != VERSION:
        raise ValueError("月度artifact spec_version不匹配")
    if manifest["artifact_format"] != ARTIFACT_FORMAT or int(manifest["artifact_format_version"]) != 1:
        raise ValueError("月度artifact格式或版本不匹配")
    if manifest["serving_month"] != month:
        raise ValueError(f"月度artifact月份不匹配: expected={month}")
    if manifest["feature_schema"] != list(FEATURE_SCHEMA):
        raise ValueError("月度artifact feature_schema增删或重排")
    if manifest["feature_schema_hash"] != FEATURE_SCHEMA_HASH:
        raise ValueError("月度artifact feature_schema_hash不匹配")
    if manifest["stage_endpoints"] != STAGE_ENDPOINTS:
        raise ValueError("月度artifact stage_endpoints不匹配")
    if manifest["spec_hash"] != SPEC_HASH:
        raise ValueError("月度artifact SPEC hash不匹配")
    if manifest["code_hash"] != _current_code_hash():
        raise ValueError("月度artifact factor.py code hash不匹配")
    if manifest["research_source_sha256"] != manifest["code_hash"]:
        raise ValueError("月度artifact research source hash与factor.py不一致")
    training_hash = str(manifest["training_source_sha256"])
    if len(training_hash) != 64:
        raise ValueError("月度artifact training source hash格式无效")
    try:
        int(training_hash, 16)
    except ValueError as exc:
        raise ValueError("月度artifact training source hash格式无效") from exc
    watermarks = manifest["input_matrix_watermarks"]
    if not isinstance(watermarks, Mapping) or set(watermarks) != EXPECTED_INPUT_MATRIX_FIELDS:
        missing_fields = sorted(EXPECTED_INPUT_MATRIX_FIELDS.difference(watermarks or {}))
        unexpected_fields = sorted(set(watermarks or {}).difference(EXPECTED_INPUT_MATRIX_FIELDS))
        raise ValueError(f"月度artifact matrix水位字段不完整：missing={missing_fields}, unexpected={unexpected_fields}")
    if _canonical_json(manifest["universe_policy"]) != _canonical_json(UNIVERSE_POLICY):
        raise ValueError("月度artifact universe_policy偏离冻结GILD分段口径")
    if _canonical_json(manifest["eligibility_policy"]) != _canonical_json(ELIGIBILITY_POLICY):
        raise ValueError("月度artifact eligibility_policy偏离冻结样本资格")
    if _canonical_json(manifest["scaler"]) != _canonical_json(SCALER_POLICY):
        raise ValueError("月度artifact scaler口径不匹配")
    hyperparameters = manifest["hyperparameters"]
    if not isinstance(hyperparameters, Mapping) or set(hyperparameters) != {
        "severity",
        "hazard",
    }:
        raise ValueError("月度artifact hyperparameters必须包含独立severity/hazard head")
    for head, allowed in (("severity", {0.01, 0.1, 1.0, 10.0, 100.0}), ("hazard", {0.01, 0.1, 1.0, 10.0})):
        details = hyperparameters[head]
        if not isinstance(details, Mapping):
            raise ValueError(f"月度artifact {head} hyperparameters无效")
        selected = details.get("selected_hyperparameters")
        scores = details.get("validation_scores")
        if (
            not isinstance(selected, list)
            or len(selected) != 4
            or any(float(value) not in allowed for value in selected)
        ):
            raise ValueError(f"月度artifact {head}超参数网格或阶段数无效")
        if not isinstance(scores, list) or len(scores) != 4 or not np.isfinite(np.asarray(scores, dtype=float)).all():
            raise ValueError(f"月度artifact {head}验证分数无效")
        if int(details.get("sample_count", 0)) <= 0 or int(details.get("date_count", 0)) <= 0:
            raise ValueError(f"月度artifact {head}训练样本审计无效")
        audits: dict[str, list[str]] = {}
        for audit_name in ("constant_features", "std_fallback_features"):
            audit = details.get(audit_name)
            if not isinstance(audit, list) or any(not isinstance(name, str) for name in audit):
                raise ValueError(f"月度artifact {head} {audit_name}审计无效")
            audit_set = set(audit)
            canonical = [name for name in FEATURE_SCHEMA if name in audit_set]
            if audit != canonical or len(audit_set) != len(audit):
                raise ValueError(f"月度artifact {head} {audit_name}必须按schema有序且不重复")
            if audit_set.intersection(MISSING_INDICATOR_NAMES):
                raise ValueError(f"月度artifact {head} {audit_name}不得包含固定缺失指示")
            audits[audit_name] = audit
        if set(audits["constant_features"]).intersection(audits["std_fallback_features"]):
            raise ValueError(f"月度artifact {head} constant与std fallback特征不得重叠")
    if int(manifest["global_stride"]) != 5 or int(manifest["validation_days"]) != 252:
        raise ValueError("月度artifact训练锚步长或验证窗口不匹配")
    if int(manifest["purge_days"]) != 20:
        raise ValueError("月度artifact purge_days必须为20")
    if int(manifest["symbol_count"]) <= 0:
        raise ValueError("月度artifact symbol_count必须为正")

    train_asof = pd.Timestamp(manifest["train_asof"]).normalize()
    label_cutoff = pd.Timestamp(manifest["label_cutoff"]).normalize()
    max_anchor = pd.Timestamp(manifest["max_feature_anchor"]).normalize()
    serving_start = pd.Timestamp(manifest["serving_start"]).normalize()
    serving_end = pd.Timestamp(manifest["serving_end"]).normalize()
    universe_asof = pd.Timestamp(manifest["symbol_universe_asof"]).normalize()
    for field in sorted(EXPECTED_INPUT_MATRIX_FIELDS):
        audit = watermarks[field]
        if not isinstance(audit, Mapping):
            raise ValueError(f"月度artifact matrix水位记录无效: {field}")
        required_audit = {"rows", "cols", "mtime", "size_bytes", "watermark"}
        if not required_audit.issubset(audit):
            raise ValueError(f"月度artifact matrix水位记录缺字段: {field}")
        if (
            int(audit["rows"]) <= 0
            or int(audit["cols"]) <= 0
            or int(audit["size_bytes"]) <= 0
            or not math.isfinite(float(audit["mtime"]))
        ):
            raise ValueError(f"月度artifact matrix水位统计无效: {field}")
        watermark = pd.Timestamp(audit["watermark"]).normalize()
        if watermark < train_asof:
            raise ValueError(f"月度artifact matrix水位早于train_asof: {field}={watermark.date()}")
    if not (max_anchor <= label_cutoff <= train_asof < serving_start <= serving_end):
        raise ValueError("月度artifact训练/标签/服务时间线不满足PIT顺序")
    calendar = pd.DatetimeIndex(pd.to_datetime(calendar_dates)).normalize().unique().sort_values()
    if max_anchor not in calendar or train_asof not in calendar:
        raise ValueError("月度artifact训练边界不在当前PIT交易日历窗口")
    realised_purge = int(((calendar > max_anchor) & (calendar <= train_asof)).sum())
    if realised_purge < int(manifest["purge_days"]):
        raise ValueError(f"月度artifact最后特征锚与train_asof间隔不足20个交易日：actual={realised_purge}")
    if universe_asof > train_asof:
        raise ValueError("月度artifact symbol_universe_asof晚于train_asof")
    if serving_start.strftime("%Y-%m") != month or serving_end.strftime("%Y-%m") != month:
        raise ValueError("月度artifact服务边界跨月或不属于文件月份")
    if not serving_start <= current_date <= serving_end:
        raise ValueError("当前bar不在exact-month artifact服务边界内")

    expected_inventory = [f"{head}:{stage}" for head in ("hazard", "severity") for stage in STAGE_ENDPOINTS]
    if manifest["model_inventory"] != expected_inventory:
        raise ValueError("月度artifact必须包含2 heads × 4 stages的冻结模型清单")


def _load_monthly_artifact(
    current_date: Any, head: str, calendar_dates: pd.DatetimeIndex | None = None
) -> dict[str, Any]:
    if head not in {"hazard", "severity"}:
        raise ValueError(f"未知模型head: {head!r}")
    date = pd.Timestamp(current_date).normalize()
    month = date.strftime("%Y-%m")
    path = _artifact_root() / f"{month}.pt"
    if not path.is_file():
        raise FileNotFoundError(f"缺少exact-month月度artifact: {path}")

    expected_keys = {"manifest_json"}
    for model_head in ("hazard", "severity"):
        for stage in STAGE_ENDPOINTS:
            for part in ("coef", "intercept", "fill", "scale", "constant"):
                expected_keys.add(_artifact_array_key(model_head, stage, part))
    with np.load(path, allow_pickle=False) as loaded:
        actual_keys = set(loaded.files)
        if actual_keys != expected_keys:
            raise ValueError(
                f"月度artifact NPZ键不匹配: missing={sorted(expected_keys - actual_keys)}, "
                f"unexpected={sorted(actual_keys - expected_keys)}"
            )
        manifest = _decode_manifest(loaded["manifest_json"])
        arrays = {name: np.array(loaded[name], copy=True) for name in expected_keys - {"manifest_json"}}

    if calendar_dates is None:
        raise ValueError("加载月度artifact必须提供当前bar可见的交易日历窗口")
    _validate_artifact_manifest(manifest, date, month, calendar_dates)
    if manifest["payload_hash"] != _payload_hash(arrays):
        raise ValueError("月度artifact payload_hash不匹配")

    missing_positions = np.array([name in MISSING_INDICATOR_NAMES for name in FEATURE_SCHEMA], dtype=bool)
    for model_head in ("hazard", "severity"):
        for stage, endpoint in STAGE_ENDPOINTS.items():
            prefix = f"{model_head}/{stage}"
            coef = np.asarray(arrays[_artifact_array_key(model_head, stage, "coef")], dtype=float)
            intercept = np.asarray(arrays[_artifact_array_key(model_head, stage, "intercept")], dtype=float)
            fill = np.asarray(arrays[_artifact_array_key(model_head, stage, "fill")], dtype=float)
            scale = np.asarray(arrays[_artifact_array_key(model_head, stage, "scale")], dtype=float)
            constant_raw = np.asarray(arrays[_artifact_array_key(model_head, stage, "constant")])
            if coef.shape != (endpoint,) or fill.shape != (endpoint,) or scale.shape != (endpoint,):
                raise ValueError(f"{prefix} coefficient/scaler shape不匹配")
            if intercept.shape not in {(), (1,)} or not np.isfinite(intercept).all():
                raise ValueError(f"{prefix} intercept必须是有限标量")
            if constant_raw.shape != (endpoint,) or not np.isin(constant_raw, (0, 1, False, True)).all():
                raise ValueError(f"{prefix} constant mask无效")
            constant = constant_raw.astype(bool)
            if not np.isfinite(coef).all() or not np.isfinite(fill).all() or not np.isfinite(scale).all():
                raise ValueError(f"{prefix}包含非有限模型参数")
            indicator = missing_positions[:endpoint]
            if not np.all(fill[indicator] == 0.0) or not np.all(scale[indicator] == 1.0):
                raise ValueError(f"{prefix}固定缺失指示不得缩放")
            continuous_nonconstant = ~indicator & ~constant
            if not np.all(scale[continuous_nonconstant] > 0.0):
                raise ValueError(f"{prefix}非常数连续列scale必须为正")
            if not np.all(scale[~indicator & constant] == 0.0):
                raise ValueError(f"{prefix}常数连续列scale必须为0")
            if stage == "M3":
                expected_constant = [
                    name for name, is_constant in zip(FEATURE_SCHEMA, constant, strict=True) if is_constant
                ]
                audit = manifest["hyperparameters"][model_head]
                if audit["constant_features"] != expected_constant:
                    raise ValueError(f"{prefix} constant_features与模型mask不一致")
                fallback_positions = np.array(
                    [name in audit["std_fallback_features"] for name in FEATURE_SCHEMA],
                    dtype=bool,
                )
                if np.any(constant & fallback_positions) or not np.all(scale[fallback_positions] > 0.0):
                    raise ValueError(f"{prefix} std_fallback_features与scale/mask不一致")

    stage = "M3"
    return {
        "path": path,
        "manifest": manifest,
        "coef": np.asarray(arrays[_artifact_array_key(head, stage, "coef")], dtype=float),
        "intercept": float(np.asarray(arrays[_artifact_array_key(head, stage, "intercept")]).reshape(-1)[0]),
        "fill": np.asarray(arrays[_artifact_array_key(head, stage, "fill")], dtype=float),
        "scale": np.asarray(arrays[_artifact_array_key(head, stage, "scale")], dtype=float),
        "constant": np.asarray(arrays[_artifact_array_key(head, stage, "constant")], dtype=bool),
    }


def _transform_features(feature: pd.DataFrame, artifact: Mapping[str, Any]) -> np.ndarray:
    values = feature.loc[:, list(FEATURE_SCHEMA)].to_numpy(dtype=float)
    fill = np.asarray(artifact["fill"], dtype=float)
    scale = np.asarray(artifact["scale"], dtype=float)
    constant = np.asarray(artifact["constant"], dtype=bool)
    indicator = np.array([name in MISSING_INDICATOR_NAMES for name in FEATURE_SCHEMA], dtype=bool)
    transformed = np.empty_like(values)
    transformed[:, indicator] = values[:, indicator]
    continuous = ~indicator
    filled = np.where(np.isfinite(values[:, continuous]), values[:, continuous], fill[continuous])
    continuous_constant = constant[continuous]
    scaled = np.zeros_like(filled)
    nonconstant = ~continuous_constant
    scaled[:, nonconstant] = (filled[:, nonconstant] - fill[continuous][nonconstant]) / scale[continuous][nonconstant]
    transformed[:, continuous] = np.clip(scaled, -8.0, 8.0)
    if not np.isfinite(transformed).all():
        raise ValueError("artifact变换后仍存在非有限特征")
    return transformed


def _predict_head(data: Mapping[str, pd.DataFrame], head: str) -> pd.Series:
    market_state = _market_features(data)
    primitive = _stock_features(data, market_state)
    feature = _assemble_feature_frame(primitive)
    current_date = _current_date(data)
    artifact = _load_monthly_artifact(current_date, head, _dates(data[F_CALENDAR]))
    linear = _transform_features(feature, artifact) @ artifact["coef"] + artifact["intercept"]
    if head == "hazard":
        positive = linear >= 0.0
        probability = np.empty_like(linear)
        probability[positive] = 1.0 / (1.0 + np.exp(-linear[positive]))
        exp_value = np.exp(linear[~positive])
        probability[~positive] = exp_value / (1.0 + exp_value)
        score = pd.Series(probability, index=feature.index, dtype=float)
        eligible = _eligibility_mask(data, primitive) & _risk_set(_align_columns(data[F_PAST], feature.index))
        return score.where(eligible)
    with np.errstate(over="ignore", invalid="ignore"):
        severity = np.expm1(linear)
    severity = np.maximum(severity, 0.0)
    score = pd.Series(severity, index=feature.index, dtype=float).where(np.isfinite(severity))
    return score.where(_eligibility_mask(data, primitive))


def _reject_artifact_commands(request: Any) -> None:
    commands = getattr(request, "commands", {})
    raw = getattr(request, "raw", ())
    if commands or raw:
        raise RuntimeError(
            "price_turbulence_hazard factor.py不接受artifact命令；"
            "必须由显式train_linear.py生成并审计exact-month NPZ artifact"
        )
    return None


_EQ_DEPENDENCIES = (
    Dependency(F_CLOSE, window=1),
    Dependency(F_PE, window=757),
    Dependency(F_EPS0, window=61),
    Dependency(F_EPS1, window=61),
    Dependency(F_EPS2, window=61),
    Dependency(F_TYPE0, window=61),
    Dependency(F_TYPE1, window=61),
    Dependency(F_TYPE2, window=61),
    Dependency(F_EPS_ROLL, window=61),
)
_STYLE_DEPENDENCIES = (
    Dependency(F_STYLE_RETURN, window=STYLE_WINDOW, preserve_columns=True),
    *(Dependency(field, window=2) for field in STYLE_FIELDS),
)
_RESIDUAL_DEPENDENCIES = (
    Dependency(STYLE_FIELDS[0], window=2),
    *(Dependency(field, window=2) for field in STYLE_FIELDS[1:]),
    Dependency(F_CLOSE, window=2, preserve_columns=True),
    Dependency(F_ADJ, window=2, preserve_columns=True),
    Dependency(F_CIRCULATION_A, window=2, preserve_columns=True),
    Dependency(F_CSI800, window=2, preserve_columns=True),
    Dependency(F_CSI1000, window=2, preserve_columns=True),
    Dependency(F_CSI2000, window=2, preserve_columns=True),
    Dependency(F_STYLE_RETURN, window=1, preserve_columns=True),
)
_FLOW_DEPENDENCIES = (
    *(Dependency(field, window=61) for pair in FLOW_FIELDS.values() for field in pair),
    Dependency(F_TURNOVER_VALUE, window=61),
)

TERMINAL_DEPENDENCIES = (
    Dependency(F_EPS0, window=61),
    Dependency(F_EPS1, window=61),
    Dependency(F_EPS2, window=61),
    Dependency(F_TYPE0, window=61),
    Dependency(F_TYPE1, window=61),
    Dependency(F_TYPE2, window=61),
    Dependency(F_EPS_ROLL, window=61),
    Dependency(F_PE, window=757),
    *(Dependency(field, window=2) for field in STYLE_FIELDS),
    *(Dependency(field, window=61) for pair in FLOW_FIELDS.values() for field in pair),
    Dependency(F_TURNOVER_RATE, window=257),
    Dependency(F_PAST, window=757),
    Dependency(F_RESIDUAL, window=60),
    Dependency(F_ST, window=1, calendar_fill_value=0.0),
    Dependency(F_SUSPENDED, window=1, calendar_fill_value=0.0),
    Dependency(F_LISTED, window=1, sparse_ffill=True),
    Dependency(F_CLOSE, window=800, preserve_columns=True),
    Dependency(F_ADJ, window=800, preserve_columns=True),
    Dependency(F_TURNOVER_VALUE, window=800, preserve_columns=True),
    Dependency(F_CIRCULATION_A, window=800, preserve_columns=True),
    Dependency(F_MARGIN, window=800, preserve_columns=True),
    Dependency(F_CSI800, window=800, preserve_columns=True),
    Dependency(F_CSI1000, window=800, preserve_columns=True),
    Dependency(F_CSI2000, window=800, preserve_columns=True),
    Dependency(F_STYLE_RETURN, window=STYLE_WINDOW, preserve_columns=True),
    Dependency(F_CALENDAR, window=121, preserve_columns=True),
)
PRESERVE_COLUMN_FIELDS = frozenset(
    dependency.field for dependency in TERMINAL_DEPENDENCIES if dependency.preserve_columns
)
TRAINING_DEPENDENCIES = TERMINAL_DEPENDENCIES
TRAINING_TERMINAL_FACTOR_CODES = (
    "PRICE_TURBULENCE_HAZARD",
    "PRICE_TURBULENCE_SEVERITY",
)


def build_training_snapshot(data: Mapping[str, pd.DataFrame]) -> dict[str, Any]:
    """返回单个PIT bar的101列训练特征与标签构造所需当期辅助量。"""

    market_state = _market_features(data)
    primitive = _stock_features(data, market_state)
    features = _assemble_feature_frame(primitive)
    equilibrium = _equilibrium_components(data)
    return {
        "features": features,
        "q": equilibrium["q"].reindex(features.index),
        "log_q": primitive["log_q"].reindex(features.index),
        "log_pe": equilibrium["log_pe"].reindex(features.index),
        "past_turbulence": primitive["past_turbulence"].reindex(features.index),
        "eligible": _eligibility_mask(data, primitive).astype(float),
    }


class Factor(BaseFactor):
    factor_code = "PRICE_TURBULENCE_HAZARD"
    factor_name = "价格湍流转捩概率"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "估计平稳相对价格在未来20日进入高湍流状态的条件概率"
    origin = "self_built"
    dependencies = TERMINAL_DEPENDENCIES

    def handle_artifacts(self, request: Any) -> None:
        return _reject_artifact_commands(request)

    def calc(self, data: Mapping[str, pd.DataFrame]) -> pd.Series:
        return _predict_head(data, "hazard")


class PriceTurbulenceSeverityFactor(BaseFactor):
    factor_code = "PRICE_TURBULENCE_SEVERITY"
    factor_name = "价格湍流严重度预测"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "预测未来20日相对价格波动率Std(P/Pe)"
    origin = "self_built"
    dependencies = TERMINAL_DEPENDENCIES

    def handle_artifacts(self, request: Any) -> None:
        return _reject_artifact_commands(request)

    def calc(self, data: Mapping[str, pd.DataFrame]) -> pd.Series:
        return _predict_head(data, "severity")


class EquilibriumLogQFactor(BaseFactor):
    factor_code = "PT_EQ_LOG_Q"
    factor_name = "相对估值坐标"
    author = "panyue"
    version = VERSION
    category = "value"
    market = "CN_STOCK"
    frequency = "D"
    description = "严格滞后历史PE中枢与动态三财年EPS锚下的log(P/Pe)"
    origin = "matrix_derived"
    dependencies = _EQ_DEPENDENCIES

    def handle_artifacts(self, request: Any) -> None:
        return _reject_artifact_commands(request)

    def calc(self, data: Mapping[str, pd.DataFrame]) -> pd.Series:
        return _equilibrium_log_q(data)


class PastTurbulenceFactor(BaseFactor):
    factor_code = "PT_PAST_TURBULENCE"
    factor_name = "历史价格湍流"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "过去20日相对价格P/Pe的总体标准差"
    origin = "matrix_derived"
    dependencies = (Dependency("PT_EQ_LOG_Q", window=20),)

    def handle_artifacts(self, request: Any) -> None:
        return _reject_artifact_commands(request)

    def calc(self, data: Mapping[str, pd.DataFrame]) -> pd.Series:
        return _past_turbulence(data["PT_EQ_LOG_Q"])


class StyleTransmissionFactor(BaseFactor):
    factor_code = "PT_STYLE_TRANSMISSION"
    factor_name = "风格冲击传导"
    author = "panyue"
    version = VERSION
    category = "momentum"
    market = "CN_STOCK"
    frequency = "D"
    description = "T-1十维风格暴露对T日风格创新的有符号传导"
    origin = "matrix_derived"
    dependencies = _STYLE_DEPENDENCIES

    def handle_artifacts(self, request: Any) -> None:
        return _reject_artifact_commands(request)

    def calc(self, data: Mapping[str, pd.DataFrame]) -> pd.Series:
        columns = data[STYLE_FIELDS[0]].columns
        exposure = _style_exposure(data, columns)
        innovation = _wind_state(data[F_STYLE_RETURN])["style_innovation"]
        valid = exposure.notna().all(axis=1) & innovation.notna().all()
        return exposure.mul(innovation, axis="columns").sum(axis=1).where(valid)


class StyleResidualReturnFactor(BaseFactor):
    factor_code = "PT_STYLE_RESIDUAL_RETURN"
    factor_name = "风格残差收益"
    author = "panyue"
    version = VERSION
    category = "momentum"
    market = "CN_STOCK"
    frequency = "D"
    description = "后复权个股收益扣除T-1流通市值市场收益与十维风格解释项"
    origin = "matrix_derived"
    dependencies = _RESIDUAL_DEPENDENCIES

    def handle_artifacts(self, request: Any) -> None:
        return _reject_artifact_commands(request)

    def calc(self, data: Mapping[str, pd.DataFrame]) -> pd.Series:
        columns = data[STYLE_FIELDS[0]].columns
        close = _align_columns(data[F_CLOSE], columns)
        adjusted = close * _align_columns(data[F_ADJ], columns)
        stock_return = adjusted.iloc[-1] / adjusted.iloc[-2] - 1.0
        exposure = _style_exposure(data, columns)
        factor_return = _style_frame(data[F_STYLE_RETURN]).iloc[-1]
        style_explained = (
            exposure.mul(factor_return, axis="columns")
            .sum(axis=1)
            .where(exposure.notna().all(axis=1) & factor_return.notna().all())
        )
        market_return = _market_return_current(data)
        return stock_return - market_return - style_explained


class FlowShockFactor(BaseFactor):
    factor_code = "PT_FLOW_SHOCK"
    factor_name = "分档资金流冲击幅度"
    author = "panyue"
    version = VERSION
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "四档有符号资金流稳健创新的L2幅度"
    origin = "matrix_derived"
    dependencies = _FLOW_DEPENDENCIES

    def handle_artifacts(self, request: Any) -> None:
        return _reject_artifact_commands(request)

    def calc(self, data: Mapping[str, pd.DataFrame]) -> pd.Series:
        return _flow_features(data)["flow_shock"]


class ResidualDampingFactor(BaseFactor):
    factor_code = "PT_RESIDUAL_DAMPING"
    factor_name = "残差耗散速度"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "过去60日风格残差AR(1)的1-clip(phi,0,0.99)"
    origin = "matrix_derived"
    dependencies = (Dependency(F_RESIDUAL, window=60),)

    def handle_artifacts(self, request: Any) -> None:
        return _reject_artifact_commands(request)

    def calc(self, data: Mapping[str, pd.DataFrame]) -> pd.Series:
        return _ar_damping(data[F_RESIDUAL])


class PriceImpactFactor(BaseFactor):
    factor_code = "PT_PRICE_IMPACT"
    factor_name = "单位换手残差价格冲击"
    author = "panyue"
    version = VERSION
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "过去20日abs(风格残差收益)/换手比例的中位数"
    origin = "matrix_derived"
    dependencies = (
        Dependency(F_RESIDUAL, window=20),
        Dependency(F_TURNOVER_RATE, window=20),
    )

    def handle_artifacts(self, request: Any) -> None:
        return _reject_artifact_commands(request)

    def calc(self, data: Mapping[str, pd.DataFrame]) -> pd.Series:
        return _price_impact(data[F_RESIDUAL], data[F_TURNOVER_RATE])
