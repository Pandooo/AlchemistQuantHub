"""US_RNN_WEEKLY — 美股 RNN 截面打分因子 (SPEC 0.1.1)。

★ P5 standalone 铁律: 本文件**不 import** 同目录的 `feature.py` / `train.py`, 也不读
research 产物 (pack)。推理所需的一切 —— 模型结构、位置级 scaler、通道构造 —— 全部在
本文件内自包含; scaler 随 checkpoint 走 (16.8 KB), standard 入库时 checkpoint 落
`v{N}/artifacts/`, 届时本文件在 research 目录不存在的情况下仍可独立 import + 运行。

推理链路 (SPEC §4.0/§4.1/§4.2):

    7 个 matrix → 复权四价 + 成交量 + ohlc4 + 规模通道 → [N,150,7] 窗口
      → 位置级 scaler → [N,30,7,5] → ResNet1D → 双向GRU → out[:,-1] → Linear(128→1)
      → 逐 seed score → 各自截面 z-score → 3 seed 等权平均 (SPEC §3.5 / §4.4 D5)

Artifact commands:
  None. 本因子只推理不训练 (SPEC §7.3 training_mode=inference_only) —— 训练走
  `train.py`, checkpoint 由 `artifact_inputs` 提供; checkpoint 缺失时返回 NaN 并写 warning。
"""
from __future__ import annotations

import os
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.nn.functional as F

from quant_core.factor import BaseFactor, Dependency

# ══════════════════════════════════════════════════════════════════════════
# SPEC 契约 (与 feature.py / train.py 同值; 此处独立声明以满足 P5 standalone)
# ══════════════════════════════════════════════════════════════════════════

VARIANT = "us_rnn_weekly_r1_ohlcv_ohlc4_logcap"
FIELDS = ("open", "high", "low", "close", "volume", "ohlc4", "logcap_z")
PRICE_FIELD_INDICES = (0, 1, 2, 3, 5)
HIGH_FIELD_INDEX = 1
GROUP_SIZE = 5
SEQ_LEN = 30
LOOKBACK = GROUP_SIZE * SEQ_LEN            # 150
DEP_WINDOW = 200                           # lookback + 余量 (见类文档 window 说明)
CAP_WINSOR_MAD = 5.0
MIN_CROSS_SECTION = 30
MIN_WINDOW_DAYS = 2
SEEDS = (990203, 3407, 1729)
CKPT_SCHEMA_VERSION = 1

MX_OPEN = "gild_us_eq_stock_1d_open"
MX_HIGH = "gild_us_eq_stock_1d_high"
MX_LOW = "gild_us_eq_stock_1d_low"
MX_CLOSE = "gild_us_eq_stock_1d_close"
MX_VOLUME = "gild_us_eq_stock_1d_volume"
MX_ADJ_FACTOR = "gild_us_eq_stock_1d_adj_factor"
MX_MARKET_CAP = "gild_us_eq_stock_1d_market_cap"

_HERE = Path(__file__).resolve().parent
_CKPT_ROOTS = (
    Path(os.environ.get("AQH_US_RNN_CKPT_ROOT", "")) if os.environ.get("AQH_US_RNN_CKPT_ROOT") else None,
    _HERE / "artifacts",                                             # standard 包形态
    _HERE.parent / "rounds" / "r1" / "checkpoints" / "stage1" / VARIANT,  # research 形态
)
_WARNED: set[str] = set()
_CACHE: dict[tuple[int, int], dict] = {}


def _warn_once(message: str) -> None:
    if message not in _WARNED:
        _WARNED.add(message)
        warnings.warn(f"[US_RNN_WEEKLY] {message}", RuntimeWarning, stacklevel=2)


# ══════════════════════════════════════════════════════════════════════════
# 模型 (自包含; 与 train.py 逐参数同构)
# ══════════════════════════════════════════════════════════════════════════

class _ResNet1DBlock(nn.Module):
    def __init__(self, in_channels: int, out1: int = 8, out2: int = 16, kernel: int = 3):
        super().__init__()
        self.conv1 = nn.Conv1d(in_channels, out1, kernel, padding=0, bias=False)
        self.conv2 = nn.Conv1d(out1, out2, kernel, padding=0, bias=False)
        self.shortcut = nn.Conv1d(in_channels, out2, kernel_size=5, padding=0, bias=False)

    def forward(self, x):
        out = F.elu(self.conv1(x))
        return self.conv2(out) + self.shortcut(x)


class _ResNetFrontend(nn.Module):
    def __init__(self, in_channels: int):
        super().__init__()
        self.block = _ResNet1DBlock(in_channels)
        self.pool = nn.AdaptiveAvgPool1d(1)

    def forward(self, x):
        return self.pool(self.block(x)).squeeze(-1)


class _GRUEncoder(nn.Module):
    def __init__(self, input_dim: int, hidden_dim: int = 64, num_layers: int = 2,
                 dropout: float = 0.1):
        super().__init__()
        self.gru = nn.GRU(input_dim, hidden_dim, num_layers, batch_first=True,
                          dropout=dropout if num_layers > 1 else 0.0, bidirectional=True)
        self.output_dim = hidden_dim * 2

    def forward(self, x):
        out, _ = self.gru(x)
        return out[:, -1]


class _UsRnnModel(nn.Module):
    """ResNet1D → 双向GRU(2×64) → out[:,-1] → Linear(128→1) 单打分头。"""

    def __init__(self, in_channels: int = len(FIELDS)):
        super().__init__()
        self.resnet = _ResNetFrontend(in_channels)
        self.encoder = _GRUEncoder(16)
        self.head = nn.Linear(self.encoder.output_dim, 1)

    def forward(self, x):
        n, seq, channels, width = x.shape
        feat = self.resnet(x.reshape(n * seq, channels, width)).reshape(n, seq, -1)
        return self.head(self.encoder(feat)).squeeze(-1)


# ══════════════════════════════════════════════════════════════════════════
# checkpoint 加载
# ══════════════════════════════════════════════════════════════════════════

def _checkpoint_path(seed: int, year: int) -> Path | None:
    for root in _CKPT_ROOTS:
        if root is None:
            continue
        candidate = root / f"seed{seed}" / f"year{year}.pt"
        if candidate.exists():
            return candidate
        flat = root / f"seed{seed}_year{year}.pt"          # standard 包扁平布局
        if flat.exists():
            return flat
    return None


def _load_checkpoint(seed: int, year: int) -> dict | None:
    key = (seed, year)
    if key in _CACHE:
        return _CACHE[key]
    path = _checkpoint_path(seed, year)
    if path is None:
        _warn_once(f"缺 checkpoint seed={seed} year={year}; 该 seed 当年返回 NaN")
        _CACHE[key] = None
        return None
    state = torch.load(path, map_location="cpu", weights_only=False)
    if int(state.get("schema_version", -1)) != CKPT_SCHEMA_VERSION:
        _warn_once(f"checkpoint schema 漂移 ({path.name}): {state.get('schema_version')}")
        _CACHE[key] = None
        return None
    if tuple(state.get("feature_names", ())) != FIELDS:
        _warn_once(f"checkpoint 通道契约漂移 ({path.name}): {state.get('feature_names')}")
        _CACHE[key] = None
        return None
    model = _UsRnnModel()
    model.load_state_dict(state["model"])
    model.eval()
    scaler = np.asarray(state["scaler"], dtype=np.float32)
    if scaler.shape != (4, LOOKBACK, len(FIELDS)):
        _warn_once(f"scaler 形状异常 ({path.name}): {scaler.shape}")
        _CACHE[key] = None
        return None
    _CACHE[key] = {"model": model, "scaler": scaler}
    return _CACHE[key]


# ══════════════════════════════════════════════════════════════════════════
# 通道构造 (SPEC §4.0 / §4.1)
# ══════════════════════════════════════════════════════════════════════════

def _cap_channel(cap: np.ndarray) -> np.ndarray:
    """log 市值 → 逐日截面 ±5·MAD 截尾 → 截面 z-score → 缺失填 0 (SPEC §4.1)。

    截面域 = 传入面板的列 (由 execute_factor 按 universe 切好), 与训练期的
    `identity_support` 域同义 —— 二者都是"当日可建模的那批标的"。
    """
    values = np.asarray(cap, dtype="float64").copy()
    values[~np.isfinite(values) | (values <= 0)] = np.nan
    with np.errstate(invalid="ignore", divide="ignore"):
        logged = np.log(values)
    finite = np.isfinite(logged)
    # 整日无市值的截面会让 nanmedian/nanmean 发 RuntimeWarning; 这些行由下面的 `thin`
    # 判定整天置 0, 警告无信息量, 显式静音。
    with warnings.catch_warnings(), np.errstate(invalid="ignore", divide="ignore"):
        warnings.simplefilter("ignore", RuntimeWarning)
        median = np.nanmedian(np.where(finite, logged, np.nan), axis=1, keepdims=True)
        mad = np.nanmedian(
            np.where(finite, np.abs(logged - median), np.nan), axis=1, keepdims=True
        )
        mad = np.where(np.isfinite(mad) & (mad > 1e-8), mad, 1e-8)
        clipped = np.clip(logged, median - CAP_WINSOR_MAD * mad, median + CAP_WINSOR_MAD * mad)
        mean = np.nanmean(np.where(finite, clipped, np.nan), axis=1, keepdims=True)
        std = np.nanstd(np.where(finite, clipped, np.nan), axis=1, keepdims=True)
        zscored = (clipped - mean) / (std + 1e-8)
    thin = (finite.sum(axis=1) < MIN_CROSS_SECTION)[:, None]
    zscored = np.where(thin, 0.0, zscored)
    return np.nan_to_num(zscored, nan=0.0, posinf=0.0, neginf=0.0)


def _build_window(data: dict) -> tuple[np.ndarray, np.ndarray, pd.Index] | None:
    """7 个 matrix 窗口 → (fields [L,N,7], close_adj [L,N], symbol index)。"""
    close_frame = data.get(MX_CLOSE)
    if not isinstance(close_frame, pd.DataFrame) or close_frame.empty:
        return None
    symbols = close_frame.columns
    frames = {name: data.get(name) for name in
              (MX_OPEN, MX_HIGH, MX_LOW, MX_CLOSE, MX_VOLUME, MX_ADJ_FACTOR, MX_MARKET_CAP)}
    if any(not isinstance(f, pd.DataFrame) for f in frames.values()):
        _warn_once("依赖字段缺失, 返回 NaN")
        return None

    def tail(name: str) -> np.ndarray:
        frame = frames[name].reindex(columns=symbols)
        return frame.to_numpy(dtype="float64")[-LOOKBACK:]

    adj = tail(MX_ADJ_FACTOR)
    open_a, high_a = tail(MX_OPEN) * adj, tail(MX_HIGH) * adj
    low_a, close_a = tail(MX_LOW) * adj, tail(MX_CLOSE) * adj
    volume_a = tail(MX_VOLUME)                        # 成交量不复权 (SPEC §3.1)
    cap_a = _cap_channel(tail(MX_MARKET_CAP))         # 市值不复权 (as-traded)
    if close_a.shape[0] < LOOKBACK:
        _warn_once(f"窗口不足 {LOOKBACK} 根 (实得 {close_a.shape[0]}), 返回 NaN")
        return None
    ohlc4 = (open_a + high_a + low_a + close_a) / 4.0
    fields = np.stack(
        [open_a, high_a, low_a, close_a, volume_a, ohlc4, cap_a], axis=2
    ).astype(np.float32)
    return fields, close_a.astype(np.float32), symbols


def _day_sample(fields: np.ndarray, close: np.ndarray, scaler: np.ndarray):
    """窗口 [L,N,7] → (x [N,30,7,5], valid [N])，口径与 feature.build_day_sample 一致。"""
    _, n_symbols, n_fields = fields.shape
    x = np.zeros((n_symbols, SEQ_LEN, n_fields, GROUP_SIZE), dtype=np.float32)
    last_close = close[-1].astype("float64")
    inv_close = 1.0 / np.where(np.abs(last_close) > 1e-8, last_close, 1.0)
    for g in range(SEQ_LEN):
        end = LOOKBACK - g * GROUP_SIZE
        start = end - GROUP_SIZE
        block = fields[start:end].astype("float64").transpose(1, 2, 0)
        block[:, PRICE_FIELD_INDICES, :] *= inv_close[:, None, None]
        x[:, SEQ_LEN - 1 - g, :, :] = block

    valid = np.any(np.nan_to_num(x[:, -1, HIGH_FIELD_INDEX, :]) != 0, axis=1)
    n_valid_close = np.sum(np.isfinite(close) & (close != 0), axis=0)
    valid = valid & (n_valid_close >= MIN_WINDOW_DAYS)

    stats = scaler.reshape(4, SEQ_LEN, GROUP_SIZE, n_fields).transpose(0, 1, 3, 2)
    np.clip(x, stats[0][None], stats[1][None], out=x)
    x -= stats[2][None]
    x /= stats[3][None] + 1e-8
    np.nan_to_num(x, copy=False, nan=0.0)
    return x, valid


class Factor(BaseFactor):
    """美股 RNN 截面打分因子 — 单打分头 + RankIC 主目标 (SPEC 0.1.1)。

    `window=200`: 推理只需 `LOOKBACK=150` 根 (再加少量余量容忍停牌与月初对齐)。
    这与 SPEC §3.1 的 `history_window_bars=3000` 不是一回事 —— 后者是 **pack 构建期**
    的 matrix 拉取窗 (KNN240 同伴门与 scaler 拟合需要更长历史), 而 `Dependency.window`
    决定的是 **逐 bar 推理**每次载入多少历史; 取 3000 会让每次 calc 多载 15 倍数据而不
    改变任何输出。
    """

    factor_code = "US_RNN_WEEKLY"
    factor_name = "美股RNN截面打分因子(周度特征)"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "US_STOCK"
    frequency = "D"
    description = (
        "150日七通道(量价+规模)日线经 ResNet1D+双向GRU 单打分头、"
        "以 RankIC 为主目标训练的美股截面打分因子"
    )
    origin = "self_built"

    dependencies = (
        Dependency(MX_OPEN, window=DEP_WINDOW),
        Dependency(MX_HIGH, window=DEP_WINDOW),
        Dependency(MX_LOW, window=DEP_WINDOW),
        Dependency(MX_CLOSE, window=DEP_WINDOW),
        Dependency(MX_VOLUME, window=DEP_WINDOW),
        Dependency(MX_ADJ_FACTOR, window=DEP_WINDOW),
        Dependency(MX_MARKET_CAP, window=DEP_WINDOW),
    )

    masks = ()

    # score 已在 §3.5 跨 seed 聚合时做过截面 z-score, 不再重复处理;
    # backtest 端对应写 winsorize_sigma=None / standardize=none (SPEC §7.2 显式 no-op)。
    post_processing = ()

    def calc(self, data):
        """逐 bar 推理: 载 checkpoint → 构 150 日 7 通道样本 → 前向 → 跨 seed 聚合。

        checkpoint 缺失时返回 NaN 并写 warning (SPEC §4.3 训练/推理边界)。
        """
        close_frame = data.get(MX_CLOSE) if isinstance(data, dict) else None
        columns = close_frame.columns if isinstance(close_frame, pd.DataFrame) else []
        output = pd.Series(np.nan, index=columns, dtype="float64")

        built = _build_window(data)
        if built is None:
            return output
        fields, close, symbols = built
        year = int(pd.Timestamp(close_frame.index[-1]).year)

        per_seed: list[np.ndarray] = []
        for seed in SEEDS:
            bundle = _load_checkpoint(seed, year)
            if bundle is None:
                continue
            x, valid = _day_sample(fields, close, bundle["scaler"])
            if int(valid.sum()) < MIN_CROSS_SECTION:
                continue
            with torch.no_grad():
                scores = bundle["model"](torch.from_numpy(x[valid])).numpy()
            row = np.full(len(symbols), np.nan, dtype="float64")
            row[valid] = scores
            # SPEC §4.4 D5: 单头输出无归一化约束, 跨 seed 必须先各自截面 z-score
            # 再等权平均 —— 直接平均等于让尺度最大的 seed 支配。
            finite = np.isfinite(row)
            if finite.sum() >= MIN_CROSS_SECTION:
                mean, std = row[finite].mean(), row[finite].std()
                row[finite] = (row[finite] - mean) / (std + 1e-8)
                per_seed.append(row)

        if not per_seed:
            _warn_once(f"year={year} 无可用 seed 输出, 返回 NaN")
            return output
        if len(per_seed) < len(SEEDS):
            _warn_once(f"year={year} 只有 {len(per_seed)}/{len(SEEDS)} 个 seed 可用")
        stacked = np.vstack(per_seed)
        combined = np.nanmean(stacked, axis=0)
        return pd.Series(combined, index=symbols, dtype="float64").reindex(columns)
