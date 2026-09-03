from __future__ import annotations

import json
import os
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn

from quant_core.factor import BaseFactor, Dependency, FactorArtifactResponse


FACTOR_CODE = "XLSTM_FVAE_COMBINED"
SEQ_LEN = 30
WEEKLY_BLOCK_DAYS = 5
WEEKLY_LOOKBACK_DAYS = SEQ_LEN * WEEKLY_BLOCK_DAYS
HISTORY_WINDOW_BARS = 3000
BATCH_SIZE_DATES = 1
SEEDS = (0, 1, 2, 3, 4)
DATASETS = ("daily", "weekly", "intraday")

OPEN = "ricequant_cn_eq_stock_quote_1d_open"
HIGH = "ricequant_cn_eq_stock_quote_1d_high"
LOW = "ricequant_cn_eq_stock_quote_1d_low"
CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
VOLUME = "ricequant_cn_eq_stock_quote_1d_volume"
VWAP = "ricequant_cn_eq_stock_vwap_1d_vwap"
TURNOVER = "ricequant_cn_eq_stock_turnover_1d_today"
AMOUNT = "ricequant_cn_eq_stock_quote_1d_total_turnover"
ADJ = "ricequant_cn_eq_stock_quote_1d_adj_factor"
MARKET_CAP = "ricequant_cn_eq_stock_valuation_1d_market_cap"
UNIVERSE = "ricequant_cn_eq_stock_universe_1d_all_market_member"
ST_FLAG = "ricequant_cn_cs_st"
SUSPENDED = "ricequant_cn_eq_stock_quote_1d_suspended"
LISTED_DATE = "ricequant_cn_cs_basicinfo_listed_date"

INTRADAY_FEATURES = (
    "ret_mean",
    "ret_std",
    "ret_skew",
    "ret_kurt",
    "rvol",
    "rskew",
    "vol_mean",
    "vol_std",
    "vol_morning_pct",
    "vol_close_pct",
    "sdvhhi",
    "sdvvol",
    "up_vol_ratio",
    "intraday_ret",
    "overnight_ret",
    "high_low_range",
    "body_pct",
    "upper_shadow",
    "lower_shadow",
    "extreme_ret_sum",
    "jump_count",
    "vwap_close_ratio",
)
INTRADAY_FIELDS = tuple(f"mamba_fvae_intraday_{name}" for name in INTRADAY_FEATURES)


def _round_dir() -> Path:
    env = os.environ.get("AQH_XLSTM_ROUND_DIR") or os.environ.get("AQH_FACTOR_ROUND_DIR")
    if env:
        return Path(env)
    base = Path(__file__).resolve().parents[1] / "rounds"
    latest = base / "latest"
    if latest.is_symlink():
        return latest.resolve()
    return base / "r1"


def _checkpoint_dir() -> Path:
    env = os.environ.get("AQH_XLSTM_CHECKPOINT_DIR")
    if env:
        return Path(env)
    return _round_dir() / "checkpoints"


def _log_warning(message: str) -> None:
    warnings.warn(message, RuntimeWarning, stacklevel=2)
    log_dir = _round_dir() / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        with (log_dir / "xlstm_inference_warnings.log").open("a", encoding="utf-8") as f:
            f.write(message + "\n")
    except OSError:
        pass


def _cs_zscore(frame: pd.DataFrame | pd.Series) -> pd.DataFrame | pd.Series:
    mean = frame.mean(axis=1, skipna=True) if isinstance(frame, pd.DataFrame) else frame.mean(skipna=True)
    std = frame.std(axis=1, skipna=True).replace(0, np.nan) if isinstance(frame, pd.DataFrame) else frame.std(skipna=True)
    if isinstance(frame, pd.DataFrame):
        return frame.sub(mean, axis=0).div(std, axis=0)
    return (frame - mean) / (std if std and not np.isnan(std) else np.nan)


def _rank_pct(series: pd.Series) -> pd.Series:
    return series.rank(pct=True)


def _safe_log1p(frame: pd.DataFrame) -> pd.DataFrame:
    return np.log1p(frame.where(frame >= 0))


def _adj_price(data: dict[str, pd.DataFrame], field: str) -> pd.DataFrame:
    return data[field] * data[ADJ]


def _common_symbols(frames: list[pd.DataFrame]) -> list[str]:
    symbols: set[str] | None = None
    for frame in frames:
        cols = set(frame.columns)
        symbols = cols if symbols is None else symbols & cols
    return sorted(symbols or [])


def _tradeable_mask(data: dict[str, pd.DataFrame], symbols: list[str]) -> pd.Series:
    close = data[CLOSE].iloc[-1].reindex(symbols).notna()
    universe = data[UNIVERSE].iloc[-1].reindex(symbols).fillna(False).astype(bool)
    st = data[ST_FLAG].iloc[-1].reindex(symbols).fillna(False).astype(bool)
    suspended = data[SUSPENDED].iloc[-1].reindex(symbols).fillna(False).astype(bool)
    listed = pd.to_datetime(data[LISTED_DATE].iloc[-1].reindex(symbols), errors="coerce")
    current = pd.Timestamp(data[CLOSE].index[-1])
    listed_ok = (current - listed).dt.days >= 60
    return close & universe & (~st) & (~suspended) & listed_ok.fillna(False)


def _daily_feature_frames(data: dict[str, pd.DataFrame]) -> list[pd.DataFrame]:
    close = _adj_price(data, CLOSE)
    open_ = _adj_price(data, OPEN)
    high = _adj_price(data, HIGH)
    low = _adj_price(data, LOW)
    vwap = data[VWAP] * data[ADJ]
    amount = data[AMOUNT]
    market_cap = data[MARKET_CAP]
    trend_fast = close.ewm(span=12, adjust=False, min_periods=1).mean()
    trend_slow = close.ewm(span=26, adjust=False, min_periods=1).mean()
    amount_ma20 = amount.rolling(20, min_periods=5).mean()
    csz = _cs_zscore(np.log(market_cap.where(market_cap > 0)) ** 3)
    return [
        open_ / close - 1.0,
        high / close - 1.0,
        low / close - 1.0,
        np.log(close / close.shift(1)),
        vwap / close - 1.0,
        _safe_log1p(data[VOLUME]),
        data[TURNOVER],
        close.pct_change(5),
        close.pct_change(10),
        close.pct_change(20),
        np.log(close / close.shift(1)).rolling(20, min_periods=5).std(),
        (trend_fast - trend_slow) / close,
        amount / market_cap.replace(0, np.nan),
        csz,
        close.pct_change(1).abs() / amount.replace(0, np.nan),
        ((high - low) / close).rolling(20, min_periods=5).mean(),
        open_ / close.shift(1) - 1.0,
        (close - low) / (high - low).replace(0, np.nan),
    ]


def _daily_tensor(data: dict[str, pd.DataFrame]) -> tuple[np.ndarray, list[str]]:
    frames = [frame.tail(SEQ_LEN) for frame in _daily_feature_frames(data)]
    symbols = _common_symbols(frames)
    if len(frames[0]) < SEQ_LEN or not symbols:
        return np.empty((0, SEQ_LEN, 18), dtype=np.float32), []
    arr = np.stack([frame.reindex(columns=symbols).to_numpy(dtype=np.float32) for frame in frames], axis=-1)
    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    return np.transpose(arr, (1, 0, 2)), symbols


def _weekly_tensor(data: dict[str, pd.DataFrame]) -> tuple[np.ndarray, list[str]]:
    close = _adj_price(data, CLOSE)
    open_ = _adj_price(data, OPEN)
    high = _adj_price(data, HIGH)
    low = _adj_price(data, LOW)
    vwap = data[VWAP] * data[ADJ]
    amount = data[AMOUNT]
    volume = data[VOLUME]
    market_cap = data[MARKET_CAP]
    turnover = data[TURNOVER]
    base_frames = [close, open_, high, low, vwap, amount, volume, market_cap, turnover]
    symbols = _common_symbols([frame.tail(WEEKLY_LOOKBACK_DAYS) for frame in base_frames])
    if len(close) < WEEKLY_LOOKBACK_DAYS or not symbols:
        return np.empty((0, SEQ_LEN, 18), dtype=np.float32), []
    blocks: list[np.ndarray] = []
    close_full = close.reindex(columns=symbols)
    ret_1d = np.log(close_full / close_full.shift(1))
    for step in range(SEQ_LEN):
        start = -WEEKLY_LOOKBACK_DAYS + step * WEEKLY_BLOCK_DAYS
        end = start + WEEKLY_BLOCK_DAYS
        end_slice = None if end == 0 else end
        block_close = close_full.iloc[start:end_slice]
        block_open = open_.reindex(columns=symbols).iloc[start:end_slice]
        block_high = high.reindex(columns=symbols).iloc[start:end_slice]
        block_low = low.reindex(columns=symbols).iloc[start:end_slice]
        block_amount = amount.reindex(columns=symbols).iloc[start:end_slice]
        block_volume = volume.reindex(columns=symbols).iloc[start:end_slice]
        block_turnover = turnover.reindex(columns=symbols).iloc[start:end_slice]
        if block_close.empty:
            return np.empty((0, SEQ_LEN, 18), dtype=np.float32), []
        end_close = block_close.iloc[-1]
        end_pos = len(close_full) - 1 if end == 0 else (len(close_full) + end - 1 if end < 0 else end - 1)
        hist_close = close_full.iloc[: end_pos + 1]
        hist_ret = ret_1d.iloc[: end_pos + 1]
        mv = market_cap.reindex(columns=symbols).iloc[end_pos]
        features = [
            block_open.iloc[0] / end_close - 1.0,
            block_high.max() / end_close - 1.0,
            block_low.min() / end_close - 1.0,
            np.log(end_close / close_full.iloc[end_pos - 5]),
            (block_amount.sum() / block_volume.sum().replace(0, np.nan)) / end_close - 1.0,
            np.log1p(block_volume.sum()),
            block_turnover.sum(),
            hist_close.iloc[-1] / hist_close.iloc[-25] - 1.0 if len(hist_close) > 25 else pd.Series(np.nan, index=symbols),
            hist_close.iloc[-1] / hist_close.iloc[-50] - 1.0 if len(hist_close) > 50 else pd.Series(np.nan, index=symbols),
            hist_close.iloc[-1] / hist_close.iloc[-100] - 1.0 if len(hist_close) > 100 else pd.Series(np.nan, index=symbols),
            hist_ret.tail(100).groupby(np.arange(len(hist_ret.tail(100))) // 5).sum().tail(20).std(),
            (hist_close.ewm(span=12, adjust=False, min_periods=1).mean().iloc[-1]
             - hist_close.ewm(span=26, adjust=False, min_periods=1).mean().iloc[-1]) / hist_close.iloc[-1],
            block_amount.sum() / mv.replace(0, np.nan),
            _cs_zscore(np.log(mv.where(mv > 0)) ** 3),
            hist_ret.tail(5).abs().sum() / block_amount.sum().replace(0, np.nan),
            ((block_high.max() - block_low.min()) / end_close),
            block_open.iloc[0] / close_full.iloc[end_pos - 5] - 1.0 if end_pos >= 5 else pd.Series(np.nan, index=symbols),
            (end_close - block_low.min()) / (block_high.max() - block_low.min()).replace(0, np.nan),
        ]
        blocks.append(pd.concat(features, axis=1).reindex(symbols).to_numpy(dtype=np.float32))
    arr = np.stack(blocks, axis=1)
    return np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0), symbols


def _intraday_tensor(data: dict[str, pd.DataFrame]) -> tuple[np.ndarray, list[str]]:
    frames = [data[field].tail(SEQ_LEN) for field in INTRADAY_FIELDS]
    symbols = _common_symbols(frames)
    if len(frames[0]) < SEQ_LEN or not symbols:
        return np.empty((0, SEQ_LEN, len(INTRADAY_FIELDS)), dtype=np.float32), []
    arr = np.stack([frame.reindex(columns=symbols).to_numpy(dtype=np.float32) for frame in frames], axis=-1)
    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    return np.transpose(arr, (1, 0, 2)), symbols


class RMSNorm(nn.Module):
    def __init__(self, dim: int, eps: float = 1e-6):
        super().__init__()
        self.weight = nn.Parameter(torch.ones(dim))
        self.eps = eps

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        scale = torch.rsqrt(x.pow(2).mean(dim=-1, keepdim=True) + self.eps)
        return x * scale * self.weight


class MLSTMBlock(nn.Module):
    """Compact mLSTM-style block for inference.

    The training implementation owns the exact numerical experiment; this class
    keeps the deployed checkpoint architecture explicit and auditable.
    """

    def __init__(self, dim: int, n_heads: int, dropout: float):
        super().__init__()
        self.norm = RMSNorm(dim)
        self.gate = nn.Linear(dim, dim)
        self.value = nn.Linear(dim, dim)
        self.mixer = nn.MultiheadAttention(dim, n_heads, dropout=dropout, batch_first=True)
        self.proj = nn.Linear(dim, dim)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y = self.norm(x)
        mixed, _ = self.mixer(y, y, y, need_weights=False)
        gated = torch.sigmoid(self.gate(y)) * self.value(mixed)
        return x + self.dropout(self.proj(gated))


class SLSTMBlock(nn.Module):
    def __init__(self, dim: int, dropout: float):
        super().__init__()
        self.norm = RMSNorm(dim)
        self.cell = nn.LSTM(dim, dim, batch_first=True)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y, _ = self.cell(self.norm(x))
        return x + self.dropout(y)


class XLSTMEncoder(nn.Module):
    def __init__(
        self,
        d_in: int,
        d_model: int = 64,
        n_heads: int = 4,
        dropout: float = 0.1,
        block_pattern: tuple[str, ...] = ("m", "m", "m", "s"),
    ):
        super().__init__()
        self.input_proj = nn.Linear(d_in, d_model)
        blocks: list[nn.Module] = []
        for block in block_pattern:
            if block == "s":
                blocks.append(SLSTMBlock(d_model, dropout))
            else:
                blocks.append(MLSTMBlock(d_model, n_heads, dropout))
        self.blocks = nn.ModuleList(blocks)
        self.norm = RMSNorm(d_model)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.input_proj(x)
        for block in self.blocks:
            h = block(h)
        return self.norm(h[:, -1, :])


class Stage1Model(nn.Module):
    def __init__(
        self,
        d_in: int,
        d_model: int = 64,
        n_heads: int = 4,
        dropout: float = 0.1,
        block_pattern: tuple[str, ...] = ("m", "m", "m", "s"),
    ):
        super().__init__()
        self.encoder = XLSTMEncoder(
            d_in=d_in,
            d_model=d_model,
            n_heads=n_heads,
            dropout=dropout,
            block_pattern=tuple(block_pattern),
        )
        self.score_head = nn.Linear(d_model, 1)
        self.var_head = nn.Linear(d_model, 1)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        emb = self.encoder(x)
        score = self.score_head(emb).squeeze(-1)
        variance = torch.nn.functional.softplus(self.var_head(emb).squeeze(-1)) + 1e-4
        return score, variance


class FactorVAEAggregator(nn.Module):
    def __init__(self, n_inputs: int = 3, latent_dim: int = 4, hidden_dim: int = 32):
        super().__init__()
        self.prior = nn.Sequential(
            nn.Linear(n_inputs * 2, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, latent_dim),
        )
        self.loadings = nn.Sequential(
            nn.Linear(n_inputs * 2, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, latent_dim),
        )
        self.bias = nn.Linear(n_inputs * 2, 1)

    def forward(
        self,
        scores: torch.Tensor,
        variances: torch.Tensor,
        *,
        return_components: bool = False,
    ) -> torch.Tensor | tuple[torch.Tensor, torch.Tensor]:
        features = torch.cat([scores, variances], dim=-1)
        z = self.prior(features)
        beta = self.loadings(features)
        bias = self.bias(features).squeeze(-1)
        components = beta * z
        pred = components.sum(dim=-1) + bias
        if return_components:
            return pred, components
        return pred


def _load_stage1(dataset: str, model_year: int, seed: int, d_in: int) -> tuple[Stage1Model, dict] | None:
    path = _checkpoint_dir() / "stage1" / dataset / str(model_year) / f"seed_{seed}.pt"
    if not path.exists():
        return None
    payload = torch.load(path, map_location="cpu", weights_only=False)
    config = payload.get("config", {})
    model = Stage1Model(
        d_in=int(config.get("d_in", d_in)),
        d_model=int(config.get("d_model", 64)),
        n_heads=int(config.get("n_heads", 4)),
        dropout=float(config.get("dropout", 0.1)),
        block_pattern=tuple(config.get("block_pattern", ("m", "m", "m", "s"))),
    )
    model.load_state_dict(payload["state_dict"])
    model.eval()
    return model, dict(payload.get("scaler") or {})


def _apply_scaler(tensor: np.ndarray, scaler: dict) -> np.ndarray:
    if not scaler:
        return tensor.astype(np.float32, copy=False)
    median = np.asarray(scaler.get("median", 0.0), dtype=np.float32)
    scale = np.asarray(scaler.get("scale", 1.0), dtype=np.float32)
    lower = np.asarray(scaler.get("lower", median - 7.0 * scale), dtype=np.float32)
    upper = np.asarray(scaler.get("upper", median + 7.0 * scale), dtype=np.float32)
    scale = np.where(np.abs(scale) < 1e-6, 1.0, scale)
    x = tensor.astype(np.float32, copy=True)
    x = np.clip(x, lower.reshape(1, 1, -1), upper.reshape(1, 1, -1))
    x = (x - median.reshape(1, 1, -1)) / scale.reshape(1, 1, -1)
    return np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)


def _load_stage2(model_year: int) -> FactorVAEAggregator | None:
    path = _checkpoint_dir() / "stage2" / str(model_year) / "factorvae.pt"
    if not path.exists():
        return None
    payload = torch.load(path, map_location="cpu", weights_only=False)
    config = payload.get("config", {})
    model = FactorVAEAggregator(
        n_inputs=int(config.get("n_inputs", 3)),
        latent_dim=int(config.get("latent_dim", 4)),
        hidden_dim=int(config.get("hidden_dim", 32)),
    )
    model.load_state_dict(payload["state_dict"])
    model.eval()
    return model


def _predict_stage1(dataset: str, tensor: np.ndarray, model_year: int) -> tuple[np.ndarray, np.ndarray] | None:
    if tensor.size == 0:
        return None
    d_in = tensor.shape[-1]
    loaded = [_load_stage1(dataset, model_year, seed, d_in) for seed in SEEDS]
    loaded = [item for item in loaded if item is not None]
    if len(loaded) != len(SEEDS):
        return None
    scores: list[np.ndarray] = []
    variances: list[np.ndarray] = []
    with torch.no_grad():
        for model, scaler in loaded:
            x = torch.from_numpy(_apply_scaler(tensor, scaler))
            score, variance = model(x)
            scores.append(score.detach().cpu().numpy())
            variances.append(variance.detach().cpu().numpy())
    score_arr = np.vstack(scores)
    var_arr = np.vstack(variances)
    return score_arr.mean(axis=0), var_arr.mean(axis=0) + score_arr.var(axis=0)


def _predict_combined(
    daily: tuple[np.ndarray, list[str]],
    weekly: tuple[np.ndarray, list[str]],
    intraday: tuple[np.ndarray, list[str]],
    model_year: int,
) -> pd.Series | None:
    stage2 = _load_stage2(model_year)
    if stage2 is None:
        return None
    tensors = {"daily": daily, "weekly": weekly, "intraday": intraday}
    symbols = sorted(set(daily[1]) & set(weekly[1]) & set(intraday[1]))
    if not symbols:
        return None
    score_cols: list[pd.Series] = []
    var_cols: list[pd.Series] = []
    for dataset, (tensor, tensor_symbols) in tensors.items():
        pred = _predict_stage1(dataset, tensor, model_year)
        if pred is None:
            return None
        score, variance = pred
        score_s = pd.Series(score, index=tensor_symbols).reindex(symbols)
        var_s = pd.Series(variance, index=tensor_symbols).reindex(symbols)
        score_cols.append(_rank_pct(score_s))
        var_cols.append(var_s.clip(lower=1e-4))
    score_df = pd.concat(score_cols, axis=1)
    var_df = pd.concat(var_cols, axis=1)
    with torch.no_grad():
        out = stage2(
            torch.from_numpy(score_df.to_numpy(dtype=np.float32)),
            torch.from_numpy(var_df.to_numpy(dtype=np.float32)),
        )
    return _rank_pct(pd.Series(out.detach().cpu().numpy(), index=symbols))


class Factor(BaseFactor):
    factor_code = "XLSTM_FVAE_COMBINED"
    factor_name = "xLSTM-FactorVAE多频率合成因子"
    author = "panyue"
    version = "0.1.0-draft"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "周度、日度、分时三特征集由 xLSTM 打分后经 FactorVAE 方差感知聚合的日频深度学习 alpha 因子"
    origin = "self_built"

    dependencies = (
        Dependency(OPEN, window=HISTORY_WINDOW_BARS),
        Dependency(HIGH, window=HISTORY_WINDOW_BARS),
        Dependency(LOW, window=HISTORY_WINDOW_BARS),
        Dependency(CLOSE, window=HISTORY_WINDOW_BARS),
        Dependency(VOLUME, window=HISTORY_WINDOW_BARS),
        Dependency(VWAP, window=HISTORY_WINDOW_BARS),
        Dependency(TURNOVER, window=HISTORY_WINDOW_BARS),
        Dependency(AMOUNT, window=HISTORY_WINDOW_BARS),
        Dependency(MARKET_CAP, window=HISTORY_WINDOW_BARS),
        Dependency(ADJ, window=HISTORY_WINDOW_BARS),
        Dependency(UNIVERSE, window=HISTORY_WINDOW_BARS),
        Dependency(ST_FLAG, window=HISTORY_WINDOW_BARS),
        Dependency(SUSPENDED, window=HISTORY_WINDOW_BARS),
        Dependency(LISTED_DATE, window=HISTORY_WINDOW_BARS),
        *(Dependency(field, window=SEQ_LEN) for field in INTRADAY_FIELDS),
    )
    post_processing = ()

    def handle_artifacts(self, request):
        if "train" in request.commands or "plan" in request.commands:
            return FactorArtifactResponse(
                skip_score=True,
                message=(
                    "训练必须通过 exploration/train_xlstm_factorvae.py 显式触发，并在 "
                    "Featurize 上执行；calc() 不会隐式训练。"
                ),
                metrics={
                    "datasets": list(DATASETS),
                    "seeds": list(SEEDS),
                    "tasks": len(DATASETS) * len(SEEDS),
                    "batch_size_dates": BATCH_SIZE_DATES,
                    "checkpoint_dir": str(_checkpoint_dir()),
                },
            )
        return None

    def calc(self, data):
        current_t = pd.Timestamp(data[CLOSE].index[-1])
        model_year = int(current_t.year)
        output = pd.Series(np.nan, index=data[CLOSE].columns)

        daily = _daily_tensor(data)
        weekly = _weekly_tensor(data)
        intraday = _intraday_tensor(data)
        combined = _predict_combined(daily, weekly, intraday, model_year)
        if combined is None:
            _log_warning(
                f"{FACTOR_CODE} checkpoint unavailable or feature tensors incomplete: "
                f"T={current_t.date()} checkpoint_dir={_checkpoint_dir()}"
            )
            return output

        tradeable = _tradeable_mask(data, list(combined.index))
        output.loc[combined.index] = combined.where(tradeable.reindex(combined.index).fillna(False))
        return output
