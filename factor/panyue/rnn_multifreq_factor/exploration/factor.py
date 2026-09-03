from __future__ import annotations

import os
import random
import time
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
import json

import numpy as np
import pandas as pd
import torch
from torch import nn

from quant_core.factor import BaseFactor, Dependency, MODEL_UNIVERSE_FIELD


SEQ_LEN = 30
HISTORY_WINDOW = 60 if os.environ.get("AQH_RNN_SMOKE") else int(os.environ.get("AQH_RNN_HISTORY_WINDOW", "1700"))
HIDDEN_DIM = 64
MULTI_K = 64
LAMBDA_ORTH = 1.0
LEARNING_RATE = 1e-3
DROPOUT = 0.1
MAX_EPOCHS = int(os.environ.get("AQH_RNN_EPOCHS", "200"))
EARLY_STOP = int(os.environ.get("AQH_RNN_EARLY_STOP", "20"))
MAX_DATES_PER_EPOCH = int(os.environ.get("AQH_RNN_DATES_PER_EPOCH", "0"))
MAX_VAL_DATES = int(os.environ.get("AQH_RNN_VAL_DATES", "0"))
MAX_TRAIN_STOCKS = int(os.environ.get("AQH_RNN_TRAIN_STOCKS", "0"))
PRED_BATCH = int(os.environ.get("AQH_RNN_PRED_BATCH", "8192"))
SEED_PARALLEL = max(1, int(os.environ.get("AQH_RNN_SEED_PARALLEL", "1")))
SEEDS = (0, 1, 2)
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
SMOKE = bool(os.environ.get("AQH_RNN_SMOKE"))
torch.set_num_threads(int(os.environ.get("AQH_RNN_TORCH_THREADS", "4")))
if torch.cuda.is_available():
    torch.backends.cudnn.benchmark = True


def _standard_cache_artifact_dir() -> Path | None:
    path = Path(__file__).resolve()
    version_dir = path.parent
    factor_dir = version_dir.parent
    style_dir = factor_dir.parent
    standard_dir = style_dir.parent
    if standard_dir.name == "standard" and standard_dir.parent.name == "factor":
        project_root = standard_dir.parent.parent
        return project_root / ".data" / "cache" / "factor" / style_dir.name / factor_dir.name / "artifacts"
    return None


def _default_round_dir() -> Path:
    env_round = os.environ.get("AQH_FACTOR_ROUND_DIR")
    if env_round:
        return Path(env_round)
    return Path(__file__).resolve().parents[1] / "rounds" / "r1"


def _default_checkpoint_dir() -> Path:
    cache_artifacts = _standard_cache_artifact_dir()
    if cache_artifacts is not None:
        cache_checkpoints = cache_artifacts / "checkpoints"
        if cache_checkpoints.exists():
            return cache_checkpoints
    return _default_round_dir() / "checkpoints"


def _default_runtime_dir() -> Path:
    env_runtime = os.environ.get("AQH_RNN_RUNTIME_DIR")
    if env_runtime:
        return Path(env_runtime)
    cache_artifacts = _standard_cache_artifact_dir()
    if cache_artifacts is not None:
        return cache_artifacts / "logs"
    return _default_round_dir() / "logs"


ROUND_DIR = _default_round_dir()
CHECKPOINT_DIR = Path(os.environ.get("AQH_RNN_CHECKPOINT_DIR", str(_default_checkpoint_dir())))
RUNTIME_DIR = _default_runtime_dir()
LOG_FILE = Path(os.environ.get("AQH_RNN_LOG_FILE", str(RUNTIME_DIR / "rnn_train.log")))
STATUS_FILE = Path(os.environ.get("AQH_RNN_STATUS_FILE", str(RUNTIME_DIR / "rnn_train_status.json")))
METRICS_FILE = Path(os.environ.get("AQH_RNN_METRICS_FILE", str(RUNTIME_DIR / "rnn_train_metrics.jsonl")))
CHECKPOINT_VERSION = 3
_CACHE_ARTIFACT_DIR = _standard_cache_artifact_dir()
ALLOW_TRAINING = bool(os.environ.get("AQH_RNN_ALLOW_TRAINING"))
REQUIRE_CHECKPOINTS = (not ALLOW_TRAINING) or bool(os.environ.get("AQH_RNN_REQUIRE_CHECKPOINTS")) or (
    (not ALLOW_TRAINING)
    and _CACHE_ARTIFACT_DIR is not None
    and (_CACHE_ARTIFACT_DIR / "checkpoints").exists()
)

OPEN = "ricequant_cn_eq_stock_quote_1d_open"
HIGH = "ricequant_cn_eq_stock_quote_1d_high"
LOW = "ricequant_cn_eq_stock_quote_1d_low"
CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
VOLUME = "ricequant_cn_eq_stock_quote_1d_volume"
VWAP = "ricequant_cn_eq_stock_vwap_1d_vwap"
ADJ = "ricequant_cn_eq_stock_quote_1d_adj_factor"
MARKET_CAP = "ricequant_cn_eq_stock_valuation_1d_market_cap"
INDUSTRY = "gild_cn_eq_stock_industry_zx1_firstindustrycode"
ST_FLAG = "ricequant_cn_cs_st"
SUSPENDED = "ricequant_cn_eq_stock_quote_1d_suspended"
LISTED_DATE = "ricequant_cn_cs_basicinfo_listed_date"
MIN_LISTED_DAYS = int(os.environ.get("AQH_RNN_MIN_LISTED_DAYS", "60"))
ELIGIBILITY_POLICY = {
    "close_adj_available": True,
    "exclude_st": ST_FLAG,
    "exclude_suspended": SUSPENDED,
    "listed_date": LISTED_DATE,
    "min_listed_days": MIN_LISTED_DAYS,
}
MODEL_UNIVERSE_CODE = os.environ.get("AQH_RNN_UNIVERSE", "csi_all")
UNIVERSE_POLICY = {
    "universe": MODEL_UNIVERSE_CODE,
    "source": "gild_cn_eq_index_members",
    "resolver": "quant_core.data.Universe interval view",
    "interval_rule": "indate <= T and (outdate is null or outdate > T)",
    "no_stock_embedding": True,
    "dense_matrix": False,
}

MS_FEATURES = (
    "ret_mean",
    "ret_std",
    "ret_skew",
    "ret_kurt",
    "intraday_ret",
    "overnight_ret",
    "high_low_range",
    "upper_shadow",
    "lower_shadow",
    "body_pct",
    "volume_mean",
    "volume_std",
    "volume_morning_pct",
    "volume_close_pct",
    "vwap_close_ratio",
    "corr_ret_vol",
    "corr_ret_dvol",
    "up_vol_ratio",
    "extreme_ret_sum",
    "jump_count",
    "sdvhhi",
    "sdvvol",
)
MS_FIELDS = tuple(f"manual_cn_eq_stock_ms_1d_{name}" for name in MS_FEATURES)

DAY_DEPS = (
    Dependency("ricequant_cn_eq_stock_quote_1d_open", window=HISTORY_WINDOW),
    Dependency("ricequant_cn_eq_stock_quote_1d_high", window=HISTORY_WINDOW),
    Dependency("ricequant_cn_eq_stock_quote_1d_low", window=HISTORY_WINDOW),
    Dependency("ricequant_cn_eq_stock_quote_1d_close", window=HISTORY_WINDOW),
    Dependency("ricequant_cn_eq_stock_quote_1d_volume", window=HISTORY_WINDOW),
    Dependency("ricequant_cn_eq_stock_vwap_1d_vwap", window=HISTORY_WINDOW),
    Dependency("ricequant_cn_eq_stock_quote_1d_adj_factor", window=HISTORY_WINDOW),
    Dependency("ricequant_cn_eq_stock_valuation_1d_market_cap", window=HISTORY_WINDOW),
    Dependency(INDUSTRY, window=HISTORY_WINDOW, sparse_ffill=True),
    Dependency(ST_FLAG, window=HISTORY_WINDOW, calendar_fill_value=0.0),
    Dependency(SUSPENDED, window=HISTORY_WINDOW, calendar_fill_value=0.0),
    Dependency(LISTED_DATE, window=HISTORY_WINDOW, sparse_ffill=True),
)
MS_DEPS = (
    Dependency("manual_cn_eq_stock_ms_1d_ret_mean", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_ret_std", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_ret_skew", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_ret_kurt", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_intraday_ret", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_overnight_ret", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_high_low_range", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_upper_shadow", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_lower_shadow", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_body_pct", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_volume_mean", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_volume_std", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_volume_morning_pct", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_volume_close_pct", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_vwap_close_ratio", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_corr_ret_vol", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_corr_ret_dvol", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_up_vol_ratio", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_extreme_ret_sum", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_jump_count", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_sdvhhi", window=HISTORY_WINDOW),
    Dependency("manual_cn_eq_stock_ms_1d_sdvvol", window=HISTORY_WINDOW),
    Dependency("ricequant_cn_eq_stock_quote_1d_close", window=HISTORY_WINDOW),
    Dependency("ricequant_cn_eq_stock_quote_1d_adj_factor", window=HISTORY_WINDOW),
    Dependency("ricequant_cn_eq_stock_valuation_1d_market_cap", window=HISTORY_WINDOW),
    Dependency(INDUSTRY, window=HISTORY_WINDOW, sparse_ffill=True),
    Dependency(ST_FLAG, window=HISTORY_WINDOW, calendar_fill_value=0.0),
    Dependency(SUSPENDED, window=HISTORY_WINDOW, calendar_fill_value=0.0),
    Dependency(LISTED_DATE, window=HISTORY_WINDOW, sparse_ffill=True),
)
AVG_DEPS = (
    Dependency("RNN_DAY_UNI", window=1),
    Dependency("RNN_DAY_MULTI", window=1),
    Dependency("RNN_MS_UNI", window=1),
    Dependency("RNN_MS_MULTI", window=1),
)

_MODEL_CACHE: dict[tuple[str, str, int, int], list[nn.Module]] = {}
_MODEL_READY_FROM: dict[tuple[str, str, int, int], pd.Timestamp] = {}
_MODEL_SERVING_END: dict[tuple[str, str, int, int], pd.Timestamp] = {}
_SCALER_CACHE: dict[tuple[str, int, int], tuple[dict[str, np.ndarray], list[str]]] = {}
_PANEL_CACHE: dict[
    tuple[str, int, str, str, str, int],
    tuple[
        np.ndarray,
        pd.Index,
        list[str],
        pd.DataFrame,
        pd.DataFrame,
        pd.DataFrame,
        pd.DataFrame,
        dict[str, np.ndarray],
        dict[int, np.ndarray],
    ],
] = {}


def _log(msg: str) -> None:
    line = f"[RNN] {time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _json_safe(value):
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    if isinstance(value, float):
        return None if not np.isfinite(value) else value
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        f = float(value)
        return None if not np.isfinite(f) else f
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return str(value)


def _write_status(event: str, **payload) -> None:
    status = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "event": event,
        **payload,
    }
    try:
        STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATUS_FILE.write_text(
            json.dumps(_json_safe(status), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


def _write_metrics(event: str, **payload) -> None:
    row = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "event": event,
        **payload,
    }
    try:
        METRICS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with METRICS_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(_json_safe(row), ensure_ascii=False) + "\n")
    except OSError:
        pass


def _cs_zscore(values: pd.Series) -> pd.Series:
    values = values.astype("float64").replace([np.inf, -np.inf], np.nan)
    std = values.std(skipna=True)
    if not np.isfinite(std) or std <= 1e-12:
        return values * np.nan
    return (values - values.mean(skipna=True)) / std


def _as_float(frame: pd.DataFrame) -> pd.DataFrame:
    if all(pd.api.types.is_numeric_dtype(dtype) for dtype in frame.dtypes):
        return frame.astype("float32", copy=False)
    return frame.apply(pd.to_numeric, errors="coerce").astype("float32", copy=False)


def _with_datetime_index(frame: pd.DataFrame) -> pd.DataFrame:
    if isinstance(frame.index, pd.DatetimeIndex):
        return frame
    out = frame.copy(deep=False)
    out.index = pd.DatetimeIndex(out.index)
    return out.sort_index()


def _common_symbols(frames: list[pd.DataFrame]) -> list[str]:
    common = frames[0].columns
    for frame in frames[1:]:
        common = common.intersection(frame.columns)
    return list(common)


def _frame_values(frame: pd.DataFrame, columns: list[str]) -> np.ndarray:
    frame = frame.reindex(columns=columns)
    if not all(pd.api.types.is_numeric_dtype(dtype) for dtype in frame.dtypes):
        frame = frame.apply(pd.to_numeric, errors="coerce")
    return frame.to_numpy(dtype=np.float32, copy=False)


def _safe_ratio(a: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:
    out = a / b.replace(0, np.nan)
    return out.replace([np.inf, -np.inf], np.nan)


def _build_day_frames(data: dict[str, pd.DataFrame]) -> tuple[list[pd.DataFrame], pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    adj = _as_float(data[ADJ])
    close_adj = _as_float(data[CLOSE]) * adj
    open_adj = _as_float(data[OPEN]) * adj
    high_adj = _as_float(data[HIGH]) * adj
    low_adj = _as_float(data[LOW]) * adj
    vwap_adj = _as_float(data[VWAP]) * adj
    volume = _as_float(data[VOLUME])
    frames = [
        open_adj,
        high_adj,
        low_adj,
        close_adj,
        volume,
        vwap_adj,
    ]
    return (
        [_with_datetime_index(frame) for frame in frames],
        _with_datetime_index(close_adj),
        _with_datetime_index(_as_float(data[MARKET_CAP])),
        _with_datetime_index(data[INDUSTRY]),
    )


def _build_ms_frames(data: dict[str, pd.DataFrame]) -> tuple[list[pd.DataFrame], pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    frames = [_as_float(data[field]) for field in MS_FIELDS]
    close_adj = _as_float(data[CLOSE]) * _as_float(data[ADJ])
    return (
        [_with_datetime_index(frame) for frame in frames],
        _with_datetime_index(close_adj),
        _with_datetime_index(_as_float(data[MARKET_CAP])),
        _with_datetime_index(data[INDUSTRY]),
    )


def _tradeable_frame(data: dict[str, pd.DataFrame], close_adj: pd.DataFrame) -> pd.DataFrame:
    close_adj = _with_datetime_index(close_adj)
    symbols = close_adj.columns
    dates = pd.DatetimeIndex(close_adj.index)
    mask = close_adj.notna()

    if ST_FLAG in data:
        st = _as_float(_with_datetime_index(data[ST_FLAG])).reindex(index=dates, columns=symbols).fillna(0.0)
        mask &= ~st.ne(0.0)
    if SUSPENDED in data:
        suspended = _as_float(_with_datetime_index(data[SUSPENDED])).reindex(index=dates, columns=symbols).fillna(0.0)
        mask &= ~suspended.ne(0.0)
    if LISTED_DATE in data:
        listed = _with_datetime_index(data[LISTED_DATE]).reindex(index=dates, columns=symbols)
        if not listed.empty:
            listed_row = listed.iloc[-1]
            listed_dates = pd.to_datetime(listed_row, errors="coerce").to_numpy(dtype="datetime64[D]")
            date_values = dates.to_numpy(dtype="datetime64[D]")
            days = (date_values[:, None] - listed_dates[None, :]).astype("timedelta64[D]").astype("float64")
            listed_ok = np.isnat(listed_dates)[None, :] | (days >= float(MIN_LISTED_DAYS))
            mask &= pd.DataFrame(listed_ok, index=dates, columns=symbols)

    return mask.fillna(False).astype(bool)


def _model_universe_frame(data: dict[str, pd.DataFrame], close_adj: pd.DataFrame) -> pd.DataFrame:
    """Broad PIT candidate universe; daily tradeability is handled separately."""

    close_adj = _with_datetime_index(close_adj)
    symbols = close_adj.columns
    dates = pd.DatetimeIndex(close_adj.index)
    if MODEL_UNIVERSE_FIELD in data:
        context = data[MODEL_UNIVERSE_FIELD].copy()
        context.index = pd.DatetimeIndex(context.index)
        context.columns = pd.Index([str(col) for col in context.columns], name="symbol")
        universe = context.reindex(index=dates, columns=symbols).fillna(False).astype(bool)
    else:
        _log(
            f"model universe context {MODEL_UNIVERSE_FIELD!r} missing; "
            "fallback to listed/had-price universe. Standard runs should inject Universe.csi_all()."
        )
        universe = close_adj.notna().cummax().fillna(False).astype(bool)
    if LISTED_DATE not in data:
        return universe.fillna(False).astype(bool)

    listed = _with_datetime_index(data[LISTED_DATE]).reindex(index=dates, columns=symbols)
    if listed.empty:
        return universe.fillna(False).astype(bool)
    listed_row = listed.iloc[-1]
    listed_dates = pd.to_datetime(listed_row, errors="coerce").to_numpy(dtype="datetime64[D]")
    date_values = dates.to_numpy(dtype="datetime64[D]")
    listed_ok = np.isnat(listed_dates)[None, :] | (date_values[:, None] >= listed_dates[None, :])
    listed_universe = pd.DataFrame(listed_ok, index=dates, columns=symbols)
    return (universe & listed_universe).fillna(False).astype(bool)


def _select_universe_symbols(
    symbols: list[str],
    universe: pd.DataFrame,
    dates: pd.Index,
    universe_asof: pd.Timestamp | None,
) -> list[str]:
    if universe.empty:
        return []
    date_index = pd.DatetimeIndex(dates)
    cutoff = pd.Timestamp(universe_asof) if universe_asof is not None else pd.Timestamp(date_index[-1])
    asof_dates = date_index[date_index <= cutoff]
    if len(asof_dates) == 0:
        return []
    asof_row = universe.loc[asof_dates[-1]].reindex(symbols).fillna(False).astype(bool)
    return asof_row[asof_row].index.tolist()


def _fit_panel_scaler(
    panel: np.ndarray,
    dates: pd.Index,
    *,
    fit_asof: pd.Timestamp | None = None,
) -> dict[str, np.ndarray]:
    arr = panel.astype(np.float32, copy=False)
    date_index = pd.to_datetime(dates)
    anchor_cutoff = pd.Timestamp("2016-12-31")
    if fit_asof is not None:
        anchor_cutoff = min(anchor_cutoff, pd.Timestamp(fit_asof))
    anchor = date_index <= anchor_cutoff
    if anchor.sum() < SEQ_LEN:
        eligible = date_index <= pd.Timestamp(fit_asof) if fit_asof is not None else np.ones(len(dates), dtype=bool)
        eligible_pos = np.flatnonzero(eligible)
        anchor = np.zeros(len(dates), dtype=bool)
        if len(eligible_pos):
            keep = max(SEQ_LEN, len(eligible_pos) // 2)
            anchor[eligible_pos[:keep]] = True
        else:
            anchor = np.arange(len(dates)) < max(SEQ_LEN, len(dates) // 2)
    flat = arr[anchor].reshape(-1, arr.shape[-1])
    med = np.nanmedian(flat, axis=0)
    mad = np.nanmedian(np.abs(flat - med), axis=0)
    mad = np.where(np.isfinite(mad) & (mad > 1e-6), mad, 1.0)
    clipped = np.clip(
        arr,
        (med - 7.0 * mad).reshape(1, 1, -1),
        (med + 7.0 * mad).reshape(1, 1, -1),
    )
    flat2 = clipped[anchor].reshape(-1, arr.shape[-1])
    mean = np.nanmean(flat2, axis=0)
    std = np.nanstd(flat2, axis=0)
    std = np.where(np.isfinite(std) & (std > 1e-6), std, 1.0)
    return {
        "med": med.astype(np.float32),
        "mad": mad.astype(np.float32),
        "mean": mean.astype(np.float32),
        "std": std.astype(np.float32),
    }


def _apply_panel_scaler(panel: np.ndarray, scaler: dict[str, np.ndarray]) -> np.ndarray:
    arr = panel.astype(np.float32, copy=True)
    med = scaler["med"].reshape(1, 1, -1)
    mad = scaler["mad"].reshape(1, 1, -1)
    mean = scaler["mean"].reshape(1, 1, -1)
    std = scaler["std"].reshape(1, 1, -1)
    arr = np.clip(arr, med - 7.0 * mad, med + 7.0 * mad)
    arr = (arr - mean) / std
    return np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


def _standardize_panel(
    panel: np.ndarray,
    dates: pd.Index,
    *,
    fit_asof: pd.Timestamp | None = None,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    scaler = _fit_panel_scaler(panel, dates, fit_asof=fit_asof)
    return _apply_panel_scaler(panel, scaler), scaler


def _make_panel(
    feature_frames: list[pd.DataFrame],
    close_adj: pd.DataFrame,
    market_cap: pd.DataFrame,
    industry: pd.DataFrame,
    *,
    eligibility: pd.DataFrame | None = None,
    universe: pd.DataFrame | None = None,
    scaler_fit_asof: pd.Timestamp | None = None,
) -> tuple[np.ndarray, pd.Index, list[str], pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, np.ndarray]]:
    feature_frames = [_with_datetime_index(frame) for frame in feature_frames]
    close_adj = _with_datetime_index(close_adj)
    market_cap = _with_datetime_index(market_cap)
    industry = _with_datetime_index(industry)
    eligibility = _with_datetime_index(eligibility) if eligibility is not None else None
    universe = _with_datetime_index(universe) if universe is not None else None
    symbol_frames = feature_frames + [close_adj, market_cap, industry]
    if eligibility is not None:
        symbol_frames.append(eligibility)
    if universe is not None:
        symbol_frames.append(universe)
    symbols = _common_symbols(symbol_frames)
    dates = feature_frames[0].index
    date_frames = feature_frames[1:] + [close_adj, market_cap, industry]
    if eligibility is not None:
        date_frames.append(eligibility)
    if universe is not None:
        date_frames.append(universe)
    for frame in date_frames:
        dates = dates.intersection(frame.index)
    eligibility_aligned = (
        eligibility.loc[dates, symbols].fillna(False).astype(bool)
        if eligibility is not None
        else pd.DataFrame(True, index=dates, columns=symbols)
    )
    universe_aligned = (
        universe.loc[dates, symbols].fillna(False).astype(bool)
        if universe is not None
        else eligibility_aligned
    )
    symbols = _select_universe_symbols(symbols, universe_aligned, dates, scaler_fit_asof)
    if not symbols:
        empty = np.empty((len(dates), 0, len(feature_frames)), dtype=np.float32)
        scaler = {
            "med": np.ones(len(feature_frames), dtype=np.float32),
            "mad": np.ones(len(feature_frames), dtype=np.float32),
            "mean": np.zeros(len(feature_frames), dtype=np.float32),
            "std": np.ones(len(feature_frames), dtype=np.float32),
        }
        empty_frame = pd.DataFrame(index=dates)
        return empty, dates, [], empty_frame, empty_frame, empty_frame, empty_frame.astype(bool), scaler
    feature_frames = [frame.loc[dates, symbols] for frame in feature_frames]
    close_adj = _as_float(close_adj.loc[dates, symbols])
    market_cap = _as_float(market_cap.loc[dates, symbols])
    industry = industry.loc[dates, symbols]
    eligibility_aligned = eligibility_aligned.loc[dates, symbols]
    raw_panel = np.stack([_frame_values(frame, symbols) for frame in feature_frames], axis=-1)
    panel, scaler = _standardize_panel(raw_panel, dates, fit_asof=scaler_fit_asof)
    return panel, dates, symbols, close_adj, market_cap, industry, eligibility_aligned, scaler


def _make_recent_panel(
    feature_frames: list[pd.DataFrame],
    symbols: list[str],
    scaler: dict[str, np.ndarray],
) -> np.ndarray:
    feature_frames = [_with_datetime_index(frame) for frame in feature_frames]
    dates = feature_frames[0].index
    for frame in feature_frames[1:]:
        dates = dates.intersection(frame.index)
    dates = dates[-SEQ_LEN:]
    frames = [frame.loc[dates].reindex(columns=symbols) for frame in feature_frames]
    raw_panel = np.stack([_frame_values(frame, symbols) for frame in frames], axis=-1)
    return _apply_panel_scaler(raw_panel, scaler)


def _labels_for_idx(
    idx: int,
    close_adj: pd.DataFrame,
    market_cap: pd.DataFrame,
    industry: pd.DataFrame,
    eligibility: pd.DataFrame,
) -> np.ndarray:
    if idx + 11 >= len(close_adj):
        return np.full(close_adj.shape[1], np.nan, dtype=np.float32)
    y = close_adj.iloc[idx + 11] / close_adj.iloc[idx + 1].replace(0, np.nan) - 1.0
    y = y.replace([np.inf, -np.inf], np.nan).astype(float)
    ind = industry.iloc[idx]
    mv = np.log(market_cap.iloc[idx].replace(0, np.nan)).replace([np.inf, -np.inf], np.nan)
    tradable = eligibility.iloc[idx].reindex(y.index).fillna(False).astype(bool)
    valid = y.notna() & mv.notna() & tradable
    if ind.notna().any():
        valid = valid & ind.notna()
    if valid.sum() > 20:
        x_parts: list[pd.DataFrame] = []
        if ind[valid].nunique(dropna=True) > 1:
            industry_dummies = pd.get_dummies(ind[valid].astype(str), dtype=float)
            if industry_dummies.shape[1] > 1:
                industry_dummies = industry_dummies.iloc[:, 1:]
            x_parts.append(industry_dummies)
        x_mv = mv[valid].astype(float)
        x_mv = x_mv - x_mv.mean()
        x_parts.append(pd.DataFrame({"log_mv": x_mv}, index=x_mv.index))
        x = pd.concat(x_parts, axis=1)
        x.insert(0, "const", 1.0)
        yy = y[valid].astype(float)
        try:
            beta = np.linalg.lstsq(x.to_numpy(dtype=float), yy.to_numpy(dtype=float), rcond=None)[0]
            fitted = pd.Series(x.to_numpy(dtype=float) @ beta, index=yy.index)
            y.loc[valid] = yy - fitted
        except np.linalg.LinAlgError:
            pass
    return _cs_zscore(y).to_numpy(dtype=np.float32)


def _labels_for_idx_cached(
    idx: int,
    close_adj: pd.DataFrame,
    market_cap: pd.DataFrame,
    industry: pd.DataFrame,
    eligibility: pd.DataFrame,
    label_cache: dict[int, np.ndarray],
) -> np.ndarray:
    if idx not in label_cache:
        label_cache[idx] = _labels_for_idx(idx, close_adj, market_cap, industry, eligibility)
    return label_cache[idx]


def _serving_start_for_year(model_year: int) -> pd.Timestamp:
    return pd.Timestamp(f"{int(model_year)}-01-01")


def _serving_end_for_year(model_year: int) -> pd.Timestamp:
    return pd.Timestamp(f"{int(model_year)}-12-31")


def _train_asof_for_year(dates: pd.Index, model_year: int) -> pd.Timestamp | None:
    cutoff = pd.Timestamp(f"{int(model_year) - 1}-12-31")
    eligible = pd.to_datetime(dates)
    eligible = eligible[eligible <= cutoff]
    if len(eligible) == 0:
        return None
    return pd.Timestamp(eligible[-1])


def _date_indices_for_year(
    dates: pd.Index,
    model_year: int,
    *,
    train_asof: pd.Timestamp,
) -> tuple[list[int], list[int]]:
    date_index = pd.to_datetime(dates)
    years = date_index.year.to_numpy()
    max_label_idx = len(dates) - 12
    valid = [
        i
        for i in range(SEQ_LEN - 1, max_label_idx)
        if i + 11 < len(dates) and pd.Timestamp(date_index[i + 11]) <= pd.Timestamp(train_asof)
    ]
    train_start_year = int(model_year) - 11
    train_end_year = int(model_year) - 2
    val_year = int(model_year) - 1
    train = [i for i in valid if train_start_year <= years[i] <= train_end_year]
    val = [i for i in valid if years[i] == val_year]
    if len(val) < 10:
        split = int(len(train) * 0.85)
        val = train[split:]
        train = train[:split]
    return train, val


def _sequence(panel: np.ndarray, idx: int, symbols_idx: np.ndarray | None = None) -> np.ndarray:
    seq = panel[idx - SEQ_LEN + 1: idx + 1]
    seq = np.transpose(seq, (1, 0, 2))
    if symbols_idx is not None:
        seq = seq[symbols_idx]
    return seq.astype(np.float32, copy=False)


def _sequence_tensor(panel_t: torch.Tensor, idx: int, symbols_idx: torch.Tensor | None = None) -> torch.Tensor:
    seq = panel_t[idx - SEQ_LEN + 1: idx + 1].permute(1, 0, 2)
    if symbols_idx is not None:
        seq = seq.index_select(0, symbols_idx)
    return seq.contiguous()


def _rank_ic(pred: np.ndarray, y: np.ndarray) -> float:
    mask = np.isfinite(pred) & np.isfinite(y)
    if mask.sum() < 30:
        return np.nan
    a = pd.Series(pred[mask]).rank(pct=True).to_numpy()
    b = pd.Series(y[mask]).rank(pct=True).to_numpy()
    if np.nanstd(a) <= 1e-12 or np.nanstd(b) <= 1e-12:
        return np.nan
    return float(np.corrcoef(a, b)[0, 1])


class _RnnAlphaNet(nn.Module):
    def __init__(self, input_dim: int, output_dim: int):
        super().__init__()
        self.output_dim = output_dim
        self.gru = nn.GRU(
            input_size=input_dim,
            hidden_size=HIDDEN_DIM,
            num_layers=2,
            batch_first=True,
            dropout=DROPOUT,
        )
        self.fc = nn.Linear(HIDDEN_DIM, output_dim)
        self.bn = nn.BatchNorm1d(output_dim)
        self.c_bn = nn.BatchNorm1d(1) if output_dim > 1 else None

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        out, _ = self.gru(x)
        z = self.bn(self.fc(out[:, -1, :]))
        if self.output_dim == 1:
            return z[:, 0], z
        c = z.mean(dim=1, keepdim=True)
        assert self.c_bn is not None
        return self.c_bn(c)[:, 0], z


def _train_one_model(
    seed: int,
    dataset: str,
    mode: str,
    model_year: int,
    output_dim: int,
    panel: np.ndarray,
    dates: pd.Index,
    close_adj: pd.DataFrame,
    market_cap: pd.DataFrame,
    industry: pd.DataFrame,
    eligibility: pd.DataFrame,
    train_idxs: list[int],
    val_idxs: list[int],
    label_cache: dict[int, np.ndarray],
) -> tuple[nn.Module, dict[str, float | int]]:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)

    model = _RnnAlphaNet(panel.shape[-1], output_dim).to(DEVICE)
    opt = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)
    rng = np.random.default_rng(seed)
    best_state = deepcopy(model.state_dict())
    best_ic = -np.inf
    patience = 0
    epochs_ran = 0
    prev_train_loss: float | None = None
    last_epoch_metrics: dict[str, float | int] = {}
    panel_t = torch.from_numpy(panel).to(DEVICE)
    _log(
        f"{dataset}/{mode}/{model_year} seed={seed} panel_on_device shape={tuple(panel.shape)} "
        f"mb={panel.nbytes / (1024 * 1024):.1f}"
    )
    _write_status(
        "seed_start",
        dataset=dataset,
        mode=mode,
        model_year=model_year,
        seed=seed,
        panel_shape=tuple(panel.shape),
        panel_mb=round(panel.nbytes / (1024 * 1024), 1),
        device=str(DEVICE),
    )

    for _epoch in range(MAX_EPOCHS):
        epochs_ran = _epoch + 1
        model.train()
        loss_sum = torch.zeros((), dtype=torch.float32, device=DEVICE)
        mse_sum = torch.zeros((), dtype=torch.float32, device=DEVICE)
        orth_sum = torch.zeros((), dtype=torch.float32, device=DEVICE)
        train_batches = 0
        train_obs = 0
        if MAX_DATES_PER_EPOCH > 0 and len(train_idxs) > MAX_DATES_PER_EPOCH:
            epoch_idxs = rng.choice(train_idxs, size=MAX_DATES_PER_EPOCH, replace=False)
        else:
            epoch_idxs = np.asarray(train_idxs)
        rng.shuffle(epoch_idxs)
        for idx in epoch_idxs:
            y = _labels_for_idx_cached(int(idx), close_adj, market_cap, industry, eligibility, label_cache)
            valid = np.flatnonzero(np.isfinite(y))
            if len(valid) < 64:
                continue
            if MAX_TRAIN_STOCKS > 0 and len(valid) > MAX_TRAIN_STOCKS:
                valid = rng.choice(valid, size=MAX_TRAIN_STOCKS, replace=False)
            valid_t = torch.as_tensor(valid, dtype=torch.long, device=DEVICE)
            x = _sequence_tensor(panel_t, int(idx), valid_t)
            target = torch.as_tensor(y[valid], dtype=torch.float32, device=DEVICE)
            opt.zero_grad(set_to_none=True)
            pred, z = model(x)
            mse_loss = torch.mean((pred - target) ** 2)
            orth_loss = torch.zeros((), dtype=torch.float32, device=DEVICE)
            loss = mse_loss
            if output_dim > 1 and z.shape[0] > 1:
                gram = z.T @ z
                orth_loss = LAMBDA_ORTH * torch.linalg.matrix_norm(gram, ord="fro") / (
                    max(int(z.shape[0]), 1) * output_dim * output_dim
                )
                loss = loss + orth_loss
            loss.backward()
            nn.utils.clip_grad_value_(model.parameters(), 3.0)
            opt.step()
            with torch.no_grad():
                loss_sum += loss.detach()
                mse_sum += mse_loss.detach()
                orth_sum += orth_loss.detach()
            train_batches += 1
            train_obs += int(len(valid))

        val_ic = _eval_model(
            model,
            panel,
            close_adj,
            market_cap,
            industry,
            eligibility,
            val_idxs,
            label_cache,
            panel_t=panel_t,
        )
        denom = max(train_batches, 1)
        train_loss_mean = float((loss_sum / denom).detach().cpu())
        mse_mean = float((mse_sum / denom).detach().cpu())
        orth_mean = float((orth_sum / denom).detach().cpu())
        loss_delta = np.nan if prev_train_loss is None else train_loss_mean - prev_train_loss
        prev_train_loss = train_loss_mean
        improved = bool(np.isfinite(val_ic) and val_ic > best_ic)
        last_epoch_metrics = {
            "last_train_loss": train_loss_mean,
            "last_mse_loss": mse_mean,
            "last_orth_loss": orth_mean,
            "last_val_ic": float(val_ic) if np.isfinite(val_ic) else float("nan"),
        }
        if _epoch == 0 or (_epoch + 1) % 10 == 0 or patience + 1 >= EARLY_STOP:
            _log(
                f"{dataset}/{mode}/{model_year} seed={seed} epoch={_epoch + 1}/{MAX_EPOCHS} "
                f"train_loss={train_loss_mean:.6f} "
                f"delta={loss_delta:+.6f} mse={mse_mean:.6f} orth={orth_mean:.6f} "
                f"val_ic={val_ic:+.4f} best={best_ic:+.4f} patience={patience}"
            )
            _write_status(
                "epoch",
                dataset=dataset,
                mode=mode,
                model_year=model_year,
                seed=seed,
                epoch=_epoch + 1,
                max_epochs=MAX_EPOCHS,
                train_loss_mean=train_loss_mean,
                mse_mean=mse_mean,
                orth_mean=orth_mean,
                loss_delta=loss_delta,
                train_batches=train_batches,
                train_obs=train_obs,
                val_ic=val_ic,
                best_ic=best_ic,
                patience=patience,
                lr=LEARNING_RATE,
                improved=improved,
            )
        _write_metrics(
            "epoch",
            dataset=dataset,
            mode=mode,
            model_year=model_year,
            seed=seed,
            epoch=_epoch + 1,
            max_epochs=MAX_EPOCHS,
            train_loss_mean=train_loss_mean,
            mse_mean=mse_mean,
            orth_mean=orth_mean,
            loss_delta=loss_delta,
            train_batches=train_batches,
            train_obs=train_obs,
            val_ic=val_ic,
            best_ic=best_ic,
            patience=patience,
            lr=LEARNING_RATE,
            improved=improved,
        )
        if improved:
            best_ic = val_ic
            best_state = deepcopy(model.state_dict())
            patience = 0
        else:
            patience += 1
        if patience >= EARLY_STOP:
            break

    model.load_state_dict(best_state)
    model.eval()
    del panel_t
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    stats = {
        "seed": int(seed),
        "best_val_ic": float(best_ic) if np.isfinite(best_ic) else float("nan"),
        "epochs_ran": int(epochs_ran),
        **last_epoch_metrics,
    }
    _write_status(
        "seed_done",
        dataset=dataset,
        mode=mode,
        model_year=model_year,
        **stats,
    )
    return model.cpu(), stats


def _eval_model(
    model: nn.Module,
    panel: np.ndarray,
    close_adj: pd.DataFrame,
    market_cap: pd.DataFrame,
    industry: pd.DataFrame,
    eligibility: pd.DataFrame,
    val_idxs: list[int],
    label_cache: dict[int, np.ndarray],
    *,
    panel_t: torch.Tensor | None = None,
) -> float:
    if not val_idxs:
        return np.nan
    model.eval()
    picks = val_idxs[-MAX_VAL_DATES:] if MAX_VAL_DATES > 0 else val_idxs
    ics: list[float] = []
    with torch.no_grad():
        for idx in picks:
            y = _labels_for_idx_cached(int(idx), close_adj, market_cap, industry, eligibility, label_cache)
            valid = np.flatnonzero(np.isfinite(y))
            if len(valid) < 64:
                continue
            if panel_t is None:
                x = torch.from_numpy(_sequence(panel, int(idx), valid)).to(DEVICE)
            else:
                valid_t = torch.as_tensor(valid, dtype=torch.long, device=DEVICE)
                x = _sequence_tensor(panel_t, int(idx), valid_t)
            pred, _ = model(x)
            ics.append(_rank_ic(pred.detach().cpu().numpy(), y[valid]))
    vals = [v for v in ics if np.isfinite(v)]
    return float(np.mean(vals)) if vals else np.nan


def _checkpoint_path(dataset: str, mode: str, model_year: int, seed: int) -> Path:
    return CHECKPOINT_DIR / dataset / mode / f"year_{model_year}_seed_{seed}.pt"


def _checkpoint_manifest_path(dataset: str, mode: str, model_year: int) -> Path:
    return CHECKPOINT_DIR / dataset / mode / f"year_{model_year}_manifest.json"


def _date_span(dates: pd.Index, idxs: list[int]) -> dict[str, str | int | None]:
    if not idxs:
        return {"count": 0, "start": None, "end": None}
    return {
        "count": int(len(idxs)),
        "start": str(pd.Timestamp(dates[idxs[0]]).date()),
        "end": str(pd.Timestamp(dates[idxs[-1]]).date()),
    }


def _save_model_checkpoint(
    *,
    dataset: str,
    mode: str,
    model_year: int,
    seed: int,
    model: nn.Module,
    feature_dim: int,
    symbols: list[str],
    scaler: dict[str, np.ndarray],
    train_asof: pd.Timestamp,
    symbol_universe_asof: pd.Timestamp,
    label_cutoff: pd.Timestamp,
    serving_start: pd.Timestamp,
    serving_end: pd.Timestamp,
    trained_at_bar: pd.Timestamp,
    dates: pd.Index,
    train_idxs: list[int],
    val_idxs: list[int],
    train_stats: dict[str, float | int],
) -> None:
    path = _checkpoint_path(dataset, mode, model_year, seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "checkpoint_version": CHECKPOINT_VERSION,
        "dataset": dataset,
        "mode": mode,
        "model_year": int(model_year),
        "seed": int(seed),
        "feature_dim": int(feature_dim),
        "output_dim": 1 if mode == "uni" else MULTI_K,
        "seq_len": SEQ_LEN,
        "hidden_dim": HIDDEN_DIM,
        "dropout": DROPOUT,
        "lambda_orth": LAMBDA_ORTH,
        "learning_rate": LEARNING_RATE,
        "early_stop": EARLY_STOP,
        "max_epochs": MAX_EPOCHS,
        "ready_from": serving_start.isoformat(),
        "train_asof": train_asof.isoformat(),
        "symbol_universe_asof": symbol_universe_asof.isoformat(),
        "eligibility_policy": dict(ELIGIBILITY_POLICY),
        "universe_policy": dict(UNIVERSE_POLICY),
        "symbol_count": int(len(symbols)),
        "label_cutoff": label_cutoff.isoformat(),
        "serving_start": serving_start.isoformat(),
        "serving_end": serving_end.isoformat(),
        "trained_at_bar": trained_at_bar.isoformat(),
        "symbols": list(symbols),
        "scaler": {k: np.asarray(v, dtype=np.float32) for k, v in scaler.items()},
        "state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
        "train_span": _date_span(dates, train_idxs),
        "val_span": _date_span(dates, val_idxs),
        "train_stats": dict(train_stats),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    tmp_path = path.with_name(path.name + ".tmp")
    torch.save(payload, tmp_path)
    tmp_path.replace(path)
    _log(
        f"checkpoint saved {dataset}/{mode}/{model_year} seed={seed}: "
        f"{path} ({path.stat().st_size / (1024 * 1024):.1f} MB)"
    )


def _write_checkpoint_manifest(
    *,
    dataset: str,
    mode: str,
    model_year: int,
    feature_dim: int,
    train_asof: pd.Timestamp,
    symbol_universe_asof: pd.Timestamp,
    label_cutoff: pd.Timestamp,
    serving_start: pd.Timestamp,
    serving_end: pd.Timestamp,
    trained_at_bar: pd.Timestamp,
    symbol_count: int,
    train_idxs: list[int],
    val_idxs: list[int],
    dates: pd.Index,
    seed_stats: list[dict[str, float | int]],
) -> None:
    path = _checkpoint_manifest_path(dataset, mode, model_year)
    payload = {
        "checkpoint_version": CHECKPOINT_VERSION,
        "dataset": dataset,
        "mode": mode,
        "model_year": int(model_year),
        "feature_dim": int(feature_dim),
        "ready_from": serving_start.isoformat(),
        "train_asof": train_asof.isoformat(),
        "symbol_universe_asof": symbol_universe_asof.isoformat(),
        "eligibility_policy": dict(ELIGIBILITY_POLICY),
        "universe_policy": dict(UNIVERSE_POLICY),
        "symbol_count": int(symbol_count),
        "label_cutoff": label_cutoff.isoformat(),
        "serving_start": serving_start.isoformat(),
        "serving_end": serving_end.isoformat(),
        "trained_at_bar": trained_at_bar.isoformat(),
        "seeds": list(SEEDS),
        "files": [str(_checkpoint_path(dataset, mode, model_year, seed)) for seed in SEEDS],
        "train_span": _date_span(dates, train_idxs),
        "val_span": _date_span(dates, val_idxs),
        "seed_stats": seed_stats,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_json_safe(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def _torch_load(path: Path) -> dict:
    try:
        return torch.load(path, map_location="cpu", weights_only=False)
    except TypeError:
        return torch.load(path, map_location="cpu")


def _load_models_from_checkpoints(
    dataset: str,
    mode: str,
    model_year: int,
    feature_dim: int,
    current_t: pd.Timestamp,
) -> list[nn.Module] | None:
    paths = [_checkpoint_path(dataset, mode, model_year, seed) for seed in SEEDS]
    if not all(path.exists() for path in paths):
        return None
    output_dim = 1 if mode == "uni" else MULTI_K
    models: list[nn.Module] = []
    serving_starts: list[pd.Timestamp] = []
    serving_ends: list[pd.Timestamp] = []
    scaler: dict[str, np.ndarray] | None = None
    symbols: list[str] | None = None
    for seed, path in zip(SEEDS, paths):
        try:
            payload = _torch_load(path)
        except Exception as exc:  # noqa: BLE001
            _log(f"checkpoint load failed {path}: {exc}")
            return None
        payload_version = int(payload.get("checkpoint_version", -1))
        if payload_version != CHECKPOINT_VERSION:
            _log(
                f"checkpoint bypass {dataset}/{mode}/{model_year} seed={seed}: "
                f"checkpoint_version={payload_version} required={CHECKPOINT_VERSION}"
            )
            return None
        if (
            not payload.get("symbol_universe_asof")
            or not payload.get("eligibility_policy")
            or not payload.get("universe_policy")
        ):
            _log(
                f"checkpoint bypass {dataset}/{mode}/{model_year} seed={seed}: "
                "missing symbol_universe_asof/eligibility_policy/universe_policy"
            )
            return None
        if int(payload.get("feature_dim", -1)) != int(feature_dim):
            _log(
                f"checkpoint bypass {dataset}/{mode}/{model_year} seed={seed}: "
                f"feature_dim={payload.get('feature_dim')} current={feature_dim}"
            )
            return None
        serving_start = pd.Timestamp(payload.get("serving_start") or payload.get("ready_from"))
        serving_end = pd.Timestamp(payload.get("serving_end") or f"{int(model_year)}-12-31")
        if serving_start > current_t or serving_end < current_t:
            _log(
                f"checkpoint bypass {dataset}/{mode}/{model_year} seed={seed}: "
                f"serving={serving_start.date()}..{serving_end.date()} current={current_t.date()}"
            )
            return None
        model = _RnnAlphaNet(feature_dim, output_dim)
        model.load_state_dict(payload["state_dict"])
        model.eval()
        models.append(model.cpu())
        serving_starts.append(serving_start)
        serving_ends.append(serving_end)
        if scaler is None:
            scaler = {k: np.asarray(v, dtype=np.float32) for k, v in payload["scaler"].items()}
        if symbols is None:
            symbols = list(payload["symbols"])
    if scaler is None or symbols is None:
        return None
    model_key = (dataset, mode, model_year, feature_dim)
    scaler_key = (dataset, model_year, feature_dim)
    _MODEL_CACHE[model_key] = models
    _MODEL_READY_FROM[model_key] = max(serving_starts)
    _MODEL_SERVING_END[model_key] = min(serving_ends)
    _SCALER_CACHE[scaler_key] = (scaler, symbols)
    _log(f"checkpoint loaded {dataset}/{mode}/{model_year}: {len(models)} seeds")
    _write_status(
        "checkpoint_loaded",
        dataset=dataset,
        mode=mode,
        model_year=model_year,
        feature_dim=feature_dim,
        serving_start=str(max(serving_starts).date()),
        serving_end=str(min(serving_ends).date()),
        n_models=len(models),
    )
    return models


def _models_for_year(
    dataset: str,
    mode: str,
    model_year: int,
    panel: np.ndarray,
    dates: pd.Index,
    symbols: list[str],
    close_adj: pd.DataFrame,
    market_cap: pd.DataFrame,
    industry: pd.DataFrame,
    eligibility: pd.DataFrame,
    scaler: dict[str, np.ndarray],
    label_cache: dict[int, np.ndarray],
) -> list[nn.Module] | None:
    output_dim = 1 if mode == "uni" else MULTI_K
    key = (dataset, mode, model_year, panel.shape[-1])
    current_t = pd.Timestamp(dates[-1])
    serving_start = _MODEL_READY_FROM.get(key)
    serving_end = _MODEL_SERVING_END.get(key)
    if key in _MODEL_CACHE and (
        (serving_start is None or serving_start <= current_t)
        and (serving_end is None or serving_end >= current_t)
    ):
        return _MODEL_CACHE[key]
    if key in _MODEL_CACHE:
        _log(
            f"model cache bypass {dataset}/{mode}/{model_year}: "
            f"serving={serving_start}..{serving_end} current={current_t}"
        )

    checkpoint_models = _load_models_from_checkpoints(dataset, mode, model_year, panel.shape[-1], current_t)
    if checkpoint_models is not None:
        return checkpoint_models
    if not ALLOW_TRAINING:
        _log(
            f"training disabled {dataset}/{mode}/{model_year}: "
            f"current={current_t.date()} dir={CHECKPOINT_DIR}"
        )
        return None
    if REQUIRE_CHECKPOINTS:
        _log(
            f"checkpoint required but unavailable {dataset}/{mode}/{model_year}: "
            f"current={current_t.date()} dir={CHECKPOINT_DIR}"
        )
        return None

    train_asof = _train_asof_for_year(dates, model_year)
    if train_asof is None:
        _log(f"train_asof unavailable {dataset}/{mode}/{model_year}: current={current_t.date()}")
        return None
    label_cutoff = train_asof
    serving_start = _serving_start_for_year(model_year)
    serving_end = _serving_end_for_year(model_year)
    train_idxs, val_idxs = _date_indices_for_year(dates, model_year, train_asof=train_asof)
    if SMOKE or len(train_idxs) < 60 or len(val_idxs) < 10:
        return None
    started = time.perf_counter()
    _log(
        f"train {dataset}/{mode}/{model_year}: "
        f"train_dates={len(train_idxs)} val_dates={len(val_idxs)} "
        f"symbols={panel.shape[1]} dim={panel.shape[2]} device={DEVICE} "
        f"epochs={MAX_EPOCHS} early_stop={EARLY_STOP} "
        f"date_cap={'all' if MAX_DATES_PER_EPOCH <= 0 else MAX_DATES_PER_EPOCH} "
        f"stock_cap={'all' if MAX_TRAIN_STOCKS <= 0 else MAX_TRAIN_STOCKS}"
    )
    _write_status(
        "train_year_start",
        dataset=dataset,
        mode=mode,
        model_year=model_year,
        train_dates=len(train_idxs),
        val_dates=len(val_idxs),
        symbols=panel.shape[1],
        symbol_universe_asof=str(train_asof.date()),
        eligibility_policy=ELIGIBILITY_POLICY,
        universe_policy=UNIVERSE_POLICY,
        feature_dim=panel.shape[2],
        device=str(DEVICE),
        max_epochs=MAX_EPOCHS,
        early_stop=EARLY_STOP,
        seed_parallel=SEED_PARALLEL,
        train_asof=str(train_asof.date()),
        serving_start=str(serving_start.date()),
        serving_end=str(serving_end.date()),
    )

    label_started = time.perf_counter()
    label_idxs = sorted(set(train_idxs) | set(val_idxs))
    for idx in label_idxs:
        _labels_for_idx_cached(int(idx), close_adj, market_cap, industry, eligibility, label_cache)
    _log(
        f"labels ready {dataset}/{mode}/{model_year}: "
        f"n={len(label_cache)} elapsed={time.perf_counter() - label_started:.1f}s"
    )

    def train_seed(seed: int) -> tuple[int, nn.Module, dict[str, float | int]]:
        model, stats = _train_one_model(
            seed,
            dataset,
            mode,
            model_year,
            output_dim,
            panel,
            dates,
            close_adj,
            market_cap,
            industry,
            eligibility,
            train_idxs,
            val_idxs,
            label_cache,
        )
        return seed, model, stats

    trained: dict[int, tuple[nn.Module, dict[str, float | int]]] = {}
    if SEED_PARALLEL > 1 and len(SEEDS) > 1 and DEVICE.type == "cuda":
        max_workers = min(SEED_PARALLEL, len(SEEDS))
        _log(f"seed parallel {dataset}/{mode}/{model_year}: workers={max_workers} seeds={SEEDS}")
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(train_seed, seed): seed for seed in SEEDS}
            for future in as_completed(futures):
                seed, model, stats = future.result()
                trained[seed] = (model, stats)
    else:
        for seed in SEEDS:
            seed_done, model, stats = train_seed(seed)
            trained[seed_done] = (model, stats)

    models: list[nn.Module] = []
    seed_stats: list[dict[str, float | int]] = []
    for seed in SEEDS:
        model, stats = trained[seed]
        models.append(model)
        seed_stats.append(stats)
        _save_model_checkpoint(
            dataset=dataset,
            mode=mode,
            model_year=model_year,
            seed=seed,
            model=model,
            feature_dim=panel.shape[-1],
            symbols=symbols,
            scaler=scaler,
            train_asof=train_asof,
            symbol_universe_asof=train_asof,
            label_cutoff=label_cutoff,
            serving_start=serving_start,
            serving_end=serving_end,
            trained_at_bar=current_t,
            dates=dates,
            train_idxs=train_idxs,
            val_idxs=val_idxs,
            train_stats=stats,
        )
    _write_checkpoint_manifest(
        dataset=dataset,
        mode=mode,
        model_year=model_year,
        feature_dim=panel.shape[-1],
        train_asof=train_asof,
        symbol_universe_asof=train_asof,
        label_cutoff=label_cutoff,
        serving_start=serving_start,
        serving_end=serving_end,
        trained_at_bar=current_t,
        symbol_count=len(symbols),
        train_idxs=train_idxs,
        val_idxs=val_idxs,
        dates=dates,
        seed_stats=seed_stats,
    )
    _MODEL_CACHE[key] = models
    _MODEL_READY_FROM[key] = serving_start
    _MODEL_SERVING_END[key] = serving_end
    _log(f"done {dataset}/{mode}/{model_year}: {time.perf_counter() - started:.1f}s")
    _write_status(
        "train_year_done",
        dataset=dataset,
        mode=mode,
        model_year=model_year,
        elapsed_sec=round(time.perf_counter() - started, 1),
        checkpoints=[str(_checkpoint_path(dataset, mode, model_year, seed)) for seed in SEEDS],
    )
    return models


def _predict(models: list[nn.Module], panel: np.ndarray, symbols: list[str]) -> pd.Series:
    x_np = _sequence(panel, panel.shape[0] - 1)
    preds: list[np.ndarray] = []
    for model in models:
        model = model.to(DEVICE)
        model.eval()
        chunks: list[np.ndarray] = []
        with torch.no_grad():
            for start in range(0, len(x_np), PRED_BATCH):
                x = torch.from_numpy(x_np[start: start + PRED_BATCH]).to(DEVICE)
                pred, _ = model(x)
                chunks.append(pred.detach().cpu().numpy())
        preds.append(np.concatenate(chunks))
        model.cpu()
    return _cs_zscore(pd.Series(np.mean(preds, axis=0), index=symbols))


def _dataset_feature_dim(dataset: str) -> int:
    return 6 if dataset == "day" else len(MS_FIELDS)


def _model_year_from_data(data: dict[str, pd.DataFrame]) -> int:
    idx = data[next(iter(data))].index
    return int(pd.Timestamp(idx[-1]).year)


def _build_feature_bundle(
    data: dict[str, pd.DataFrame],
    dataset: str,
) -> tuple[list[pd.DataFrame], pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    if dataset == "day":
        return _build_day_frames(data)
    return _build_ms_frames(data)


def _current_tradeable_symbols(
    data: dict[str, pd.DataFrame],
    dataset: str,
    symbols: list[str],
) -> pd.Series:
    _, close_adj, _, _ = _build_feature_bundle(data, dataset)
    eligibility = _tradeable_frame(data, close_adj)
    if eligibility.empty:
        return pd.Series(False, index=symbols)
    return eligibility.iloc[-1].reindex(symbols).fillna(False).astype(bool)


def _inference_symbols(
    data: dict[str, pd.DataFrame],
    dataset: str,
    fallback_symbols: list[str],
) -> list[str]:
    feature_frames, close_adj, _, _ = _build_feature_bundle(data, dataset)
    eligibility = _tradeable_frame(data, close_adj)
    universe = _model_universe_frame(data, close_adj)
    symbol_frames = feature_frames + [close_adj, eligibility, universe]
    symbols = _common_symbols(symbol_frames)
    if not symbols:
        symbols = list(fallback_symbols)
    dates = feature_frames[0].index
    for frame in feature_frames[1:] + [close_adj, eligibility, universe]:
        dates = dates.intersection(frame.index)
    if len(dates) == 0:
        return []
    selected = _select_universe_symbols(symbols, universe, dates, pd.Timestamp(dates[-1]))
    if not selected:
        selected = [symbol for symbol in fallback_symbols if symbol in close_adj.columns]
    if not selected or eligibility.empty:
        return []
    current_tradeable = eligibility.iloc[-1].reindex(selected).fillna(False).astype(bool)
    return current_tradeable[current_tradeable].index.tolist()


def _panel_for_training(
    data: dict[str, pd.DataFrame],
    dataset: str,
    model_year: int,
    *,
    scaler_fit_asof: pd.Timestamp | None = None,
) -> tuple[
    np.ndarray,
    pd.Index,
    list[str],
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
    dict[str, np.ndarray],
    dict[int, np.ndarray],
]:
    first = data[next(iter(data))]
    start_key = str(first.index[0])[:10]
    end_key = str(first.index[-1])[:10]
    fit_key = str(pd.Timestamp(scaler_fit_asof).date()) if scaler_fit_asof is not None else ""
    feature_dim = _dataset_feature_dim(dataset)
    cache_key = (
        dataset,
        model_year,
        start_key,
        end_key,
        fit_key,
        feature_dim,
        CHECKPOINT_VERSION,
        MODEL_UNIVERSE_CODE,
    )
    if cache_key in _PANEL_CACHE:
        _log(f"panel cache hit {dataset}/{model_year}: {start_key}..{end_key}")
        return _PANEL_CACHE[cache_key]

    started = time.perf_counter()
    _log(f"panel build {dataset}/{model_year}: {start_key}..{end_key}")
    feature_frames, close_adj, market_cap, industry = _build_feature_bundle(data, dataset)
    eligibility = _tradeable_frame(data, close_adj)
    universe = _model_universe_frame(data, close_adj)
    panel, dates, symbols, close_adj, market_cap, industry, eligibility, scaler = _make_panel(
        feature_frames,
        close_adj,
        market_cap,
        industry,
        eligibility=eligibility,
        universe=universe,
        scaler_fit_asof=scaler_fit_asof,
    )
    label_cache: dict[int, np.ndarray] = {}
    payload = (panel, dates, symbols, close_adj, market_cap, industry, eligibility, scaler, label_cache)
    _PANEL_CACHE[cache_key] = payload
    _SCALER_CACHE[(dataset, model_year, feature_dim)] = (scaler, symbols)
    _log(
        f"panel ready {dataset}/{model_year}: dates={len(dates)} symbols={len(symbols)} "
        f"universe_asof={fit_key or 'latest'} dim={panel.shape[-1]} "
        f"elapsed={time.perf_counter() - started:.1f}s"
    )
    return payload


def _predict_cached(
    data: dict[str, pd.DataFrame],
    dataset: str,
    mode: str,
    model_year: int,
) -> pd.Series | None:
    feature_dim = _dataset_feature_dim(dataset)
    model_key = (dataset, mode, model_year, feature_dim)
    scaler_key = (dataset, model_year, feature_dim)
    if model_key not in _MODEL_CACHE or scaler_key not in _SCALER_CACHE:
        return None
    current_t = pd.Timestamp(data[next(iter(data))].index[-1])
    serving_start = _MODEL_READY_FROM.get(model_key)
    serving_end = _MODEL_SERVING_END.get(model_key)
    if serving_start is not None and serving_start > current_t:
        return None
    if serving_end is not None and serving_end < current_t:
        return None
    scaler, symbols = _SCALER_CACHE[scaler_key]
    started = time.perf_counter()
    tail_rows = SEQ_LEN + 1 if dataset == "day" else SEQ_LEN
    recent_data = {field: frame.tail(tail_rows) for field, frame in data.items()}
    feature_frames, _, _, _ = _build_feature_bundle(recent_data, dataset)
    infer_symbols = _inference_symbols(data, dataset, symbols)
    if not infer_symbols:
        return None
    recent_panel = _make_recent_panel(feature_frames, infer_symbols, scaler)
    if recent_panel.shape[0] < SEQ_LEN:
        return None
    out = _predict(_MODEL_CACHE[model_key], recent_panel, infer_symbols)
    _log(f"predict cache {dataset}/{mode}/{model_year}: elapsed={time.perf_counter() - started:.2f}s")
    return out


def _calc_rnn(data: dict[str, pd.DataFrame], dataset: str, mode: str) -> pd.Series:
    model_year = _model_year_from_data(data)
    current_t = pd.Timestamp(data[next(iter(data))].index[-1])
    cached = _predict_cached(data, dataset, mode, model_year)
    if cached is not None:
        return cached

    feature_dim = _dataset_feature_dim(dataset)
    if _load_models_from_checkpoints(dataset, mode, model_year, feature_dim, current_t) is not None:
        loaded = _predict_cached(data, dataset, mode, model_year)
        if loaded is not None:
            return loaded

    if not ALLOW_TRAINING:
        _log(f"checkpoint unavailable for pure inference {dataset}/{mode}/{model_year}: current={current_t.date()}")
        return pd.Series(np.nan, index=data[next(iter(data))].columns)

    train_asof = _train_asof_for_year(data[next(iter(data))].index, model_year)
    panel, dates, symbols, close_adj, market_cap, industry, eligibility, scaler, label_cache = _panel_for_training(
        data,
        dataset,
        model_year,
        scaler_fit_asof=train_asof,
    )
    if len(dates) < SEQ_LEN + 12 or not symbols:
        return pd.Series(np.nan, index=data[next(iter(data))].columns)
    models = _models_for_year(
        dataset,
        mode,
        model_year,
        panel,
        dates,
        symbols,
        close_adj,
        market_cap,
        industry,
        eligibility,
        scaler,
        label_cache,
    )
    if models is None:
        return pd.Series(np.nan, index=data[next(iter(data))].columns)
    trained = _predict_cached(data, dataset, mode, model_year)
    if trained is not None:
        return trained
    return pd.Series(np.nan, index=data[next(iter(data))].columns)


class Factor(BaseFactor):
    factor_code = "RNN_MULTIFREQ_AVG"
    factor_name = "RNN多频率等权合成"
    author = "panyue"
    version = "0.2.0"
    category = "other"
    market = "CN_STOCK"
    # Component scores are daily; biweekly usage is handled by analysis/backtest.
    frequency = "D"
    description = "4子因子截面zscore后等权平均的RNN多频率alpha"
    origin = "research_replication"
    dependencies = AVG_DEPS
    post_processing = ()

    def calc(self, data):
        rows = [
            _cs_zscore(data["RNN_DAY_UNI"].iloc[-1]),
            _cs_zscore(data["RNN_DAY_MULTI"].iloc[-1]),
            _cs_zscore(data["RNN_MS_UNI"].iloc[-1]),
            _cs_zscore(data["RNN_MS_MULTI"].iloc[-1]),
        ]
        return _cs_zscore(pd.concat(rows, axis=1).mean(axis=1, skipna=True))


class RnnDayUniFactor(BaseFactor):
    factor_code = "RNN_DAY_UNI"
    factor_name = "RNN日线一元"
    author = "panyue"
    version = "0.2.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "day 6特征 + 一元GRU"
    origin = "research_replication"
    dependencies = DAY_DEPS
    post_processing = ()
    inject_universe = True
    universe = MODEL_UNIVERSE_CODE

    def calc(self, data):
        return _calc_rnn(data, "day", "uni")


class RnnDayMultiFactor(BaseFactor):
    factor_code = "RNN_DAY_MULTI"
    factor_name = "RNN日线多元"
    author = "panyue"
    version = "0.2.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "day 6特征 + 多元GRU(K=64, lambda=1)"
    origin = "research_replication"
    dependencies = DAY_DEPS
    post_processing = ()
    inject_universe = True
    universe = MODEL_UNIVERSE_CODE

    def calc(self, data):
        return _calc_rnn(data, "day", "multi")


class RnnMsUniFactor(BaseFactor):
    factor_code = "RNN_MS_UNI"
    factor_name = "RNN分钟一元"
    author = "panyue"
    version = "0.2.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "manual 1min 派生22个ms特征 + 一元GRU"
    origin = "research_replication"
    dependencies = MS_DEPS
    post_processing = ()
    inject_universe = True
    universe = MODEL_UNIVERSE_CODE

    def calc(self, data):
        return _calc_rnn(data, "ms", "uni")


class RnnMsMultiFactor(BaseFactor):
    factor_code = "RNN_MS_MULTI"
    factor_name = "RNN分钟多元"
    author = "panyue"
    version = "0.2.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "manual 1min 派生22个ms特征 + 多元GRU(K=64, lambda=1)"
    origin = "research_replication"
    dependencies = MS_DEPS
    post_processing = ()
    inject_universe = True
    universe = MODEL_UNIVERSE_CODE

    def calc(self, data):
        return _calc_rnn(data, "ms", "multi")
