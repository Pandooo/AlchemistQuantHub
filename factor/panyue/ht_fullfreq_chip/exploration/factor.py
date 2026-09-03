"""ht_fullfreq_chip v0.2 — checkpoint-only factor definitions.

The calculation path is deliberately single-source:

    Dependency data -> shared feature builders -> exact-period checkpoints -> Series

This module never reads raw data, matrix files, cache packs, or precomputed
factor scores.  Missing research data or model artifacts is a hard error.
"""

from __future__ import annotations

import hashlib
import json
import os
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
import torch
from torch import Tensor, nn

from quant_core.factor import (
    BaseFactor,
    Dependency,
    FactorArtifactResponse,
)


VERSION = "0.2.2"
CHECKPOINT_VERSION = 2
MODEL_RECIPE_VERSION = "ht_fullfreq_chip.recipe.v0.2.2"
AB_SEEDS = (0, 1, 2)
C_SEEDS = (0, 1, 2, 3, 4)
FULLFREQ_WEIGHTS = (1.0, 1.0, 1.0, 3.0)
CHIP_HISTORY_WINDOW = 6000
CHIP_INPUT_WINDOW = 30
PRICE_BINS = 32
PRICE_GRID = np.linspace(-0.7, 0.7, PRICE_BINS, dtype=np.float64)
PRICE_BIN_EDGES = np.concatenate(
    (
        np.asarray([-np.inf]),
        (PRICE_GRID[:-1] + PRICE_GRID[1:]) / 2.0,
        np.asarray([np.inf]),
    )
)

MINUTE_OPEN = "ricequant_cn_eq_stock_quote_1m_*_open"
MINUTE_HIGH = "ricequant_cn_eq_stock_quote_1m_*_high"
MINUTE_LOW = "ricequant_cn_eq_stock_quote_1m_*_low"
MINUTE_CLOSE = "ricequant_cn_eq_stock_quote_1m_*_close"
MINUTE_VOLUME = "ricequant_cn_eq_stock_quote_1m_*_volume"
MINUTE_AMOUNT = "ricequant_cn_eq_stock_quote_1m_*_total_turnover"

OPEN_1D = "ricequant_cn_eq_stock_quote_1d_open"
HIGH_1D = "ricequant_cn_eq_stock_quote_1d_high"
LOW_1D = "ricequant_cn_eq_stock_quote_1d_low"
CLOSE_1D = "ricequant_cn_eq_stock_quote_1d_close"
VOLUME_1D = "ricequant_cn_eq_stock_quote_1d_volume"
AMOUNT_1D = "ricequant_cn_eq_stock_quote_1d_total_turnover"
VWAP_1D = "ricequant_cn_eq_stock_vwap_1d_vwap"
TURNOVER_1D = "ricequant_cn_eq_stock_turnover_1d_today"
ADJ_1D = "ricequant_cn_eq_stock_quote_1d_adj_factor"
SUSPENDED_1D = "ricequant_cn_eq_stock_quote_1d_suspended"
CHIP_EXACT_REBIN_BLOCKER = "CHIP_EXACT_REBIN_PENDING"
CHIP_INFERENCE_BLOCKER = "CHIP_INCREMENTAL_INFERENCE_PENDING"
CHIP_GENESIS_BLOCKER = "CHIP_GENESIS_STATE_PENDING"
CHIP_GOLDEN_MAX_DATES = 150
CHIP_GOLDEN_MAX_SYMBOLS = 8

HF_FEATURE_NAMES = (
    "late_skew_ret", "down_vol_perc", "corr_ret_lastret", "corr_close_nextopen",
    "volume_perc2", "volume_perc3", "volume_perc4", "volume_perc5",
    "volume_perc6", "volume_perc7", "corr_volume_item", "early_corr_volume_ret",
    "bigorder_ret", "down_single_amt_perc", "corr_volume_amplitude",
    "bigorder_amt_perc", "early_bigorder_buy_perc", "bigorder_ret2",
    "early_active_bigorder_ret", "concentration_diff", "early_active_buy_perc",
    "corr_netactivebuy_lastret", "corr_netactivebuy_nextret", "skew_order_diff",
    "kurt_order_diff", "early_kurt_order", "corr_buyorder_volume_price",
)


SCHEMA_DESCRIPTORS: dict[str, Mapping[str, Any]] = {
    "HT_FULLFREQ_15M": {
        "shape": ["symbol", 20, 16, 6],
        "features": ["open", "high", "low", "close", "vwap", "volume"],
        "preprocess": "time_series_mean_then_cross_sectional_zscore",
    },
    "HT_FULLFREQ_30M": {
        "shape": ["symbol", 40, 8, 22],
        "status": "blocked_feature_definitions",
    },
    "HT_FULLFREQ_HF_DL": {
        "shape": ["symbol", 40, 27],
        "features": list(HF_FEATURE_NAMES),
        "status": "blocked_l2_source",
    },
    "HT_FULLFREQ_LF_MT": {
        "daily": ["symbol", 40, 6],
        "weekly": ["symbol", 20, 6],
        "monthly": ["symbol", 12, 6],
    },
    "HT_CHIP_LAYER": {
        "shape": ["symbol", 30, 4, 32],
        "age_groups": [[1, 2], [3, 10], [11, 100], [101, "inf"]],
        "price_bins": {
            "centers": PRICE_GRID.tolist(),
            "edge_policy": "physical_triangle_cdf_to_log_bins_with_tail_mass",
        },
    },
    "HT_CHIP_INVESTOR": {
        "shape": ["symbol", 30, 4, 32],
        "status": "blocked_source_selection",
    },
    "HT_CHIP_DYNAMIC_FLOW": {
        "shape": ["symbol", 30, 20],
        "status": "blocked_threshold_definitions",
    },
}


EXPECTED_UNIVERSE_POLICY = {
    "HT_FULLFREQ_15M": "all_market",
    "HT_FULLFREQ_30M": "all_market",
    "HT_FULLFREQ_HF_DL": "all_market",
    "HT_FULLFREQ_LF_MT": "all_market",
    "HT_CHIP_LAYER": "csi_all",
    "HT_CHIP_INVESTOR": "csi_all",
    "HT_CHIP_DYNAMIC_FLOW": "csi_all",
}

EXPECTED_MEMBERSHIP_DATASET = {
    "all_market": "ricequant_cn_eq_stock_universe_1d_all_market_member",
    "csi_all": "gild_cn_eq_stock_universe_1d_csi_all_member",
}

EXPECTED_LINEAGE_CONTRACT = {
    "HT_FULLFREQ_15M": {
        "exact": {CLOSE_1D, ADJ_1D, EXPECTED_MEMBERSHIP_DATASET["all_market"]},
        "patterns": {
            MINUTE_OPEN,
            MINUTE_HIGH,
            MINUTE_LOW,
            MINUTE_CLOSE,
            MINUTE_VOLUME,
            MINUTE_AMOUNT,
        },
    },
    "HT_FULLFREQ_LF_MT": {
        "exact": {
            OPEN_1D,
            HIGH_1D,
            LOW_1D,
            CLOSE_1D,
            VWAP_1D,
            VOLUME_1D,
            AMOUNT_1D,
            ADJ_1D,
            EXPECTED_MEMBERSHIP_DATASET["all_market"],
        },
        "patterns": set(),
    },
    "HT_CHIP_LAYER": {
        "exact": {
            LOW_1D,
            HIGH_1D,
            CLOSE_1D,
            VWAP_1D,
            TURNOVER_1D,
            ADJ_1D,
            SUSPENDED_1D,
            EXPECTED_MEMBERSHIP_DATASET["csi_all"],
        },
        "patterns": set(),
    },
}


def frozen_model_recipe(factor_code: str, model_variant: str) -> dict[str, Any]:
    """Return the code-side recipe subset every checkpoint must contain."""

    common_ab = {
        "recipe_version": MODEL_RECIPE_VERSION,
        "spec_version": VERSION,
        "optimizer": "Adam",
        "learning_rate": 0.005,
        "loss": "negative_cross_sectional_ic",
        "max_epochs": 100,
        "early_stop_patience": 10,
        "nominal_batch_size": 5000,
        "sample_start": "2013-01-01",
        "sample_step_trading_days": 5,
        "train_validation_split": "time_ordered_4_to_1",
        "schedule_kind": "half_year",
        "expected_seeds": list(AB_SEEDS),
        "label": "adjusted_return_T+1_to_T+11_cs_zscore",
    }
    if factor_code == "HT_FULLFREQ_15M" and model_variant in {"gru", "patch1", "patch2"}:
        return {
            **common_ab,
            "architecture": model_variant,
            "input_dim": 6,
            "bars_per_day": 16,
            "lookback_days": 20,
            "hidden_dim": 30,
            "layers": 1,
            "preprocess": "own_time_mean_then_membership_cs_zscore",
        }
    if factor_code == "HT_FULLFREQ_30M" and model_variant in {"gru", "patch1", "patch2"}:
        return {
            **common_ab,
            "architecture": model_variant,
            "input_dim": 22,
            "bars_per_day": 8,
            "lookback_days": 40,
            "hidden_dim": 30,
            "layers": 1,
            "status": "blocked_feature_definitions",
        }
    if factor_code == "HT_FULLFREQ_HF_DL" and model_variant == "gru":
        return {
            **common_ab,
            "architecture": "gru_sigmoid",
            "input_dim": 27,
            "lookback_days": 40,
            "hidden_dim": 30,
            "layers": 1,
            "status": "blocked_l2_source",
        }
    if factor_code == "HT_FULLFREQ_LF_MT" and model_variant == "multitask":
        return {
            **common_ab,
            "architecture": "shared_gru_three_heads",
            "input_dim": 6,
            "hidden_dim": 30,
            "layers": 1,
            "windows": {"daily": 40, "weekly": 20, "monthly": 12},
            "partial_period": "asof_T",
            "lambda_corr": 0.01,
            "preprocess": "divide_last_then_membership_cs_zscore",
        }
    if factor_code == "HT_CHIP_LAYER" and model_variant == "chip":
        return {
            "recipe_version": MODEL_RECIPE_VERSION,
            "spec_version": VERSION,
            "architecture": "ChipCNNGRU",
            "channels": 4,
            "price_bins": 32,
            "price_bin_policy": "physical_triangle_cdf_to_log_bins_with_tail_mass",
            "cnn_channels": 32,
            "kernels": [5, 3],
            "gru_hidden": 64,
            "gru_layers": 2,
            "dropout": 0.1,
            "optimizer": "AdamW",
            "learning_rate": 1e-3,
            "weight_decay": 1e-4,
            "loss": "negative_cross_sectional_ic",
            "label": "adjusted_return_T+1_to_T+11_cs_zscore",
            "split": "rolling_10y_train_1y_validation_1y_serving",
            "schedule_kind": "annual",
            "expected_seeds": list(C_SEEDS),
            "input_window": 30,
            "epochs_policy": "explicit_because_source_undisclosed",
            "patience_policy": "explicit_because_source_undisclosed",
        }
    if factor_code == "HT_CHIP_INVESTOR" and model_variant == "chip":
        return {
            "recipe_version": MODEL_RECIPE_VERSION,
            "spec_version": VERSION,
            "status": "blocked_source_selection",
        }
    if factor_code == "HT_CHIP_DYNAMIC_FLOW" and model_variant == "gru":
        return {
            "recipe_version": MODEL_RECIPE_VERSION,
            "spec_version": VERSION,
            "status": "blocked_threshold_definitions",
        }
    raise ValueError(
        f"no frozen recipe: factor_code={factor_code}, model_variant={model_variant}"
    )


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def schema_hash(factor_code: str) -> str:
    try:
        descriptor = SCHEMA_DESCRIPTORS[factor_code]
    except KeyError as exc:
        raise KeyError(f"no schema descriptor for {factor_code}") from exc
    return hashlib.sha256(_canonical_json(descriptor).encode("utf-8")).hexdigest()


def config_hash(config: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(dict(config)).encode("utf-8")).hexdigest()


def symbol_inventory_hash(symbols: Sequence[str]) -> str:
    normalized = sorted({str(symbol) for symbol in symbols})
    return config_hash({"symbols": normalized})


def _checkpoint_root() -> Path:
    packaged = Path(__file__).resolve().parent / "artifacts" / "checkpoints"
    if packaged.exists():
        return packaged
    explicit = os.environ.get("AQH_HT_FULLFREQ_CHIP_CHECKPOINT_DIR")
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if root.exists():
            return root
        raise FileNotFoundError(f"research checkpoint root does not exist: {root}")
    raise FileNotFoundError(
        "checkpoint root unavailable: standard packages require sibling "
        "artifacts/checkpoints; research runs must set "
        "AQH_HT_FULLFREQ_CHIP_CHECKPOINT_DIR"
    )


class SequenceGRU(nn.Module):
    def __init__(
        self,
        input_dim: int,
        hidden_dim: int = 30,
        layers: int = 1,
        dropout: float = 0.0,
        sigmoid: bool = False,
    ) -> None:
        super().__init__()
        self.gru = nn.GRU(
            input_dim,
            hidden_dim,
            num_layers=layers,
            batch_first=True,
            dropout=dropout if layers > 1 else 0.0,
        )
        self.bn = nn.BatchNorm1d(hidden_dim)
        self.fc = nn.Linear(hidden_dim, 1)
        self.sigmoid = sigmoid

    def forward(self, x: Tensor) -> Tensor:
        if x.ndim == 4:
            x = x.reshape(x.shape[0], x.shape[1] * x.shape[2], x.shape[3])
        output, _ = self.gru(x)
        value = self.fc(self.bn(output[:, -1, :]))
        return torch.sigmoid(value) if self.sigmoid else value


class PatchModel1(nn.Module):
    """Shared intraday GRU per daily patch, then attention across days."""

    def __init__(self, input_dim: int, hidden_dim: int = 30, layers: int = 1) -> None:
        super().__init__()
        self.gru = nn.GRU(input_dim, hidden_dim, layers, batch_first=True)
        self.attention = nn.Linear(hidden_dim, 1)
        self.bn = nn.BatchNorm1d(hidden_dim)
        self.fc = nn.Linear(hidden_dim, 1)

    def forward(self, x: Tensor) -> Tensor:
        if x.ndim != 4:
            raise ValueError(f"PatchModel1 expects N,D,B,F; got {tuple(x.shape)}")
        n_symbols, n_days, n_bars, n_features = x.shape
        patches = x.reshape(n_symbols * n_days, n_bars, n_features)
        output, _ = self.gru(patches)
        hidden = output[:, -1, :].reshape(n_symbols, n_days, -1)
        weights = torch.softmax(torch.tanh(self.attention(hidden)).squeeze(-1), dim=1)
        context = (hidden * weights.unsqueeze(-1)).sum(dim=1)
        return self.fc(self.bn(context))


class PatchModel2(nn.Module):
    """One GRU per feature over daily patches, followed by concat + BN + FC."""

    def __init__(
        self,
        bars_per_day: int,
        n_features: int,
        hidden_dim: int = 30,
        layers: int = 1,
    ) -> None:
        super().__init__()
        self.n_features = n_features
        self.grus = nn.ModuleList(
            nn.GRU(bars_per_day, hidden_dim, layers, batch_first=True)
            for _ in range(n_features)
        )
        self.bn = nn.BatchNorm1d(hidden_dim * n_features)
        self.fc = nn.Linear(hidden_dim * n_features, 1)

    def forward(self, x: Tensor) -> Tensor:
        if x.ndim != 4 or x.shape[-1] != self.n_features:
            raise ValueError(f"PatchModel2 expects N,D,B,{self.n_features}; got {tuple(x.shape)}")
        by_feature = x.permute(0, 3, 1, 2)
        hidden: list[Tensor] = []
        for feature_index, gru in enumerate(self.grus):
            output, _ = gru(by_feature[:, feature_index, :, :])
            hidden.append(output[:, -1, :])
        merged = torch.cat(hidden, dim=1)
        return self.fc(self.bn(merged))


class LowFrequencyMultiTask(nn.Module):
    def __init__(self, input_dim: int = 6, hidden_dim: int = 30) -> None:
        super().__init__()
        self.shared_gru = nn.GRU(input_dim, hidden_dim, 1, batch_first=True)
        self.batch_norms = nn.ModuleList(nn.BatchNorm1d(hidden_dim) for _ in range(3))
        self.heads = nn.ModuleList(nn.Linear(hidden_dim, 1) for _ in range(3))

    def _task(self, x: Tensor, task: int) -> Tensor:
        output, _ = self.shared_gru(x)
        return self.heads[task](self.batch_norms[task](output[:, -1, :]))

    def forward(self, daily: Tensor, weekly: Tensor, monthly: Tensor) -> tuple[Tensor, ...]:
        tasks = (
            self._task(daily, 0),
            self._task(weekly, 1),
            self._task(monthly, 2),
        )
        return (*tasks, torch.stack(tasks, dim=0).mean(dim=0))


class ChipCNNGRU(nn.Module):
    def __init__(
        self,
        channels: int = 4,
        price_bins: int = PRICE_BINS,
        cnn_channels: int = 32,
        hidden_dim: int = 64,
        layers: int = 2,
        dropout: float = 0.1,
    ) -> None:
        super().__init__()
        self.conv1 = nn.Conv1d(channels, cnn_channels, kernel_size=5, padding=2)
        self.conv2 = nn.Conv1d(cnn_channels, cnn_channels, kernel_size=3, padding=1)
        self.gru = nn.GRU(
            cnn_channels * price_bins,
            hidden_dim,
            layers,
            batch_first=True,
            dropout=dropout if layers > 1 else 0.0,
        )
        self.fc = nn.Linear(hidden_dim, 1)
        self.bn = nn.BatchNorm1d(1)

    def forward(self, x: Tensor) -> Tensor:
        if x.ndim != 4:
            raise ValueError(f"ChipCNNGRU expects N,T,C,P; got {tuple(x.shape)}")
        n_symbols, n_steps, n_channels, n_bins = x.shape
        value = x.reshape(n_symbols * n_steps, n_channels, n_bins)
        value = torch.relu(self.conv1(value))
        value = torch.relu(self.conv2(value))
        value = value.reshape(n_symbols, n_steps, -1)
        output, _ = self.gru(value)
        return self.bn(self.fc(output[:, -1, :]))


def build_model(
    factor_code: str,
    model_variant: str,
    model_config: Mapping[str, Any] | None = None,
) -> nn.Module:
    config = dict(model_config or {})
    if factor_code in {"HT_FULLFREQ_15M", "HT_FULLFREQ_30M"}:
        input_dim = int(config.get("input_dim", 6 if factor_code.endswith("15M") else 22))
        bars = int(config.get("bars_per_day", 16 if factor_code.endswith("15M") else 8))
        if model_variant == "gru":
            return SequenceGRU(input_dim=input_dim, hidden_dim=30, layers=1)
        if model_variant == "patch1":
            return PatchModel1(input_dim=input_dim, hidden_dim=30, layers=1)
        if model_variant == "patch2":
            return PatchModel2(bars_per_day=bars, n_features=input_dim, hidden_dim=30, layers=1)
    if factor_code == "HT_FULLFREQ_HF_DL" and model_variant == "gru":
        return SequenceGRU(input_dim=27, hidden_dim=30, layers=1, sigmoid=True)
    if factor_code == "HT_FULLFREQ_LF_MT" and model_variant == "multitask":
        return LowFrequencyMultiTask(input_dim=6, hidden_dim=30)
    if factor_code in {"HT_CHIP_LAYER", "HT_CHIP_INVESTOR"} and model_variant == "chip":
        return ChipCNNGRU(channels=4)
    if factor_code == "HT_CHIP_DYNAMIC_FLOW" and model_variant == "gru":
        return SequenceGRU(input_dim=20, hidden_dim=64, layers=2, dropout=0.1)
    raise ValueError(f"unsupported model: factor_code={factor_code}, variant={model_variant}")


def _torch_load(path: Path) -> Mapping[str, Any]:
    try:
        payload = torch.load(path, map_location="cpu", weights_only=False)
    except TypeError:
        payload = torch.load(path, map_location="cpu")
    if not isinstance(payload, Mapping):
        raise TypeError(f"checkpoint payload must be mapping: {path}")
    return payload


_MODEL_CACHE: dict[tuple[str, str, str, str], tuple[nn.Module, ...]] = {}


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_mapping_subset(
    expected: Mapping[str, Any],
    actual: Mapping[str, Any],
    *,
    label: str,
) -> None:
    for key, expected_value in expected.items():
        if key not in actual:
            raise ValueError(f"{label} missing code-frozen key {key!r}")
        actual_value = actual[key]
        if isinstance(expected_value, Mapping):
            if not isinstance(actual_value, Mapping):
                raise ValueError(f"{label}.{key} must be a mapping")
            _require_mapping_subset(
                expected_value,
                actual_value,
                label=f"{label}.{key}",
            )
        elif actual_value != expected_value:
            raise ValueError(
                f"{label}.{key} differs from code-frozen recipe: "
                f"{actual_value!r} != {expected_value!r}"
            )


def _policy_code(policy: Mapping[str, Any]) -> str:
    value = policy.get("code", policy.get("name", policy.get("universe")))
    return str(value or "").strip().lower()


def _validate_timeline(
    factor_code: str,
    manifest: Mapping[str, Any],
    current_date: pd.Timestamp,
    manifest_path: Path,
) -> None:
    train_asof = pd.Timestamp(str(manifest["train_asof"])).normalize()
    label_cutoff = pd.Timestamp(str(manifest["label_cutoff"])).normalize()
    universe_asof = pd.Timestamp(str(manifest["symbol_universe_asof"])).normalize()
    serving_start = pd.Timestamp(str(manifest["serving_start"])).normalize()
    serving_end = pd.Timestamp(str(manifest["serving_end"])).normalize()
    current = pd.Timestamp(current_date).normalize()
    if not label_cutoff <= train_asof < serving_start <= current <= serving_end:
        raise ValueError(
            "checkpoint timeline violates "
            "label_cutoff<=train_asof<serving_start<=current_date<=serving_end: "
            f"{manifest_path}"
        )
    if universe_asof > train_asof:
        raise ValueError(f"universe asof after train_asof: {manifest_path}")

    timeline = manifest.get("timeline")
    if not isinstance(timeline, Mapping):
        raise ValueError(f"manifest timeline must be a mapping: {manifest_path}")
    required = {
        "train_start", "train_end", "validation_start", "validation_end",
        "label_start", "label_end", "test_start", "test_end",
    }
    missing = sorted(required.difference(timeline))
    if missing:
        raise ValueError(f"manifest timeline missing {missing}: {manifest_path}")
    parsed = {
        key: pd.Timestamp(str(timeline[key])).normalize()
        for key in required
    }
    if not (
        parsed["train_start"] <= parsed["train_end"]
        < parsed["validation_start"] <= parsed["validation_end"] <= train_asof
    ):
        raise ValueError(f"train/validation timeline is not chronological: {manifest_path}")
    if not parsed["label_start"] <= parsed["label_end"] == label_cutoff:
        raise ValueError(f"label timeline does not end at label_cutoff: {manifest_path}")
    if parsed["test_start"] != serving_start or parsed["test_end"] != serving_end:
        raise ValueError(f"test timeline must equal the serving interval: {manifest_path}")

    expected_schedule = "annual" if factor_code.startswith("HT_CHIP_") else "half_year"
    if manifest.get("schedule_kind") != expected_schedule:
        raise ValueError(
            f"schedule_kind must be {expected_schedule} for {factor_code}: {manifest_path}"
        )
    if expected_schedule == "half_year":
        year = serving_start.year
        expected_intervals = {
            (pd.Timestamp(year=year, month=1, day=1), pd.Timestamp(year=year, month=6, day=30)),
            (pd.Timestamp(year=year, month=7, day=1), pd.Timestamp(year=year, month=12, day=31)),
        }
        if (serving_start, serving_end) not in expected_intervals:
            raise ValueError(f"A/B serving interval is not a calendar half-year: {manifest_path}")
    else:
        serving_year = serving_start.year
        if serving_end.year != serving_year:
            raise ValueError(f"C serving interval crosses years: {manifest_path}")
        if (
            parsed["train_start"].year != serving_year - 11
            or parsed["train_end"].year != serving_year - 2
            or parsed["validation_start"].year != serving_year - 1
            or parsed["validation_end"].year != serving_year - 1
        ):
            raise ValueError(f"C timeline is not rolling 10y+1y+1y: {manifest_path}")


def _validate_lineage_against_code(
    factor_code: str,
    matrix_names: Sequence[str],
    manifest_path: Path,
) -> None:
    contract = EXPECTED_LINEAGE_CONTRACT.get(factor_code)
    if contract is None:
        raise ValueError(f"no code-frozen lineage contract for {factor_code}: {manifest_path}")
    names = {str(value) for value in matrix_names}
    exact = set(contract["exact"])
    patterns = set(contract["patterns"])
    missing_exact = sorted(exact.difference(names))
    missing_patterns = sorted(
        pattern for pattern in patterns if not any(fnmatchcase(name, pattern) for name in names)
    )
    unexpected = sorted(
        name
        for name in names
        if name not in exact and not any(fnmatchcase(name, pattern) for pattern in patterns)
    )
    if missing_exact or missing_patterns or unexpected:
        raise ValueError(
            "lineage differs from code-frozen dependencies: "
            f"missing_exact={missing_exact}, missing_patterns={missing_patterns}, "
            f"unexpected={unexpected}: {manifest_path}"
        )


def _validate_manifest_semantics(
    factor_code: str,
    variant: str,
    manifest: Mapping[str, Any],
    manifest_path: Path,
    *,
    allow_synthetic: bool,
) -> None:
    model_config = manifest["model_config"]
    if not isinstance(model_config, Mapping):
        raise ValueError(f"model_config must be a mapping: {manifest_path}")
    if manifest["config_hash"] != config_hash(model_config):
        raise ValueError(f"config_hash mismatch: {manifest_path}")
    _require_mapping_subset(
        frozen_model_recipe(factor_code, variant),
        model_config,
        label=f"{factor_code}/{variant}.model_config",
    )
    if factor_code == "HT_CHIP_LAYER":
        resolved = model_config.get("resolved_training")
        if not isinstance(resolved, Mapping):
            raise ValueError(f"ChipAge resolved_training recipe missing: {manifest_path}")
        _require_mapping_subset(
            {
                "seed_independent": True,
                "expected_seeds": list(C_SEEDS),
                "optimizer": {
                    "name": "AdamW",
                    "learning_rate": 1e-3,
                    "weight_decay": 1e-4,
                },
                "loss": "negative_cross_sectional_ic",
                "split": {
                    "train_years": 10,
                    "validation_years": 1,
                    "test_years": 1,
                    "schedule_kind": "annual",
                },
            },
            resolved,
            label="HT_CHIP_LAYER/chip.resolved_training",
        )
        for key in ("epochs", "patience", "batch_dates"):
            if int(resolved.get(key, 0)) <= 0:
                raise ValueError(f"ChipAge resolved_training.{key} must be positive: {manifest_path}")

    universe_policy = manifest["universe_policy"]
    if not isinstance(universe_policy, Mapping):
        raise ValueError(f"universe_policy must be a mapping: {manifest_path}")
    expected_universe = EXPECTED_UNIVERSE_POLICY[factor_code]
    if _policy_code(universe_policy) != expected_universe:
        raise ValueError(
            f"universe policy must be {expected_universe} for {factor_code}: {manifest_path}"
        )
    if universe_policy.get("pit") is not True:
        raise ValueError(f"universe policy is not PIT: {manifest_path}")
    expected_membership = EXPECTED_MEMBERSHIP_DATASET[expected_universe]
    if universe_policy.get("membership_dataset") != expected_membership:
        raise ValueError(
            f"membership dataset must be {expected_membership} for {factor_code}: "
            f"{manifest_path}"
        )
    for key in (
        "membership_dataset",
        "membership_version",
        "membership_sha256",
        "membership_cutoff",
        "symbol_hash",
    ):
        if not universe_policy.get(key):
            raise ValueError(f"universe_policy missing {key}: {manifest_path}")
    for key in ("membership_sha256", "symbol_hash"):
        if len(str(universe_policy[key])) != 64:
            raise ValueError(f"invalid universe_policy.{key}: {manifest_path}")
    membership_cutoff = pd.Timestamp(str(universe_policy["membership_cutoff"])).normalize()
    universe_asof = pd.Timestamp(str(manifest["symbol_universe_asof"])).normalize()
    if membership_cutoff != universe_asof:
        raise ValueError(f"membership cutoff differs from symbol_universe_asof: {manifest_path}")
    if membership_cutoff > pd.Timestamp(str(manifest["train_asof"])).normalize():
        raise ValueError(f"membership cutoff after train_asof: {manifest_path}")

    eligibility_policy = manifest["eligibility_policy"]
    if not isinstance(eligibility_policy, Mapping) or not eligibility_policy:
        raise ValueError(f"eligibility_policy must be a non-empty mapping: {manifest_path}")
    if "artifact_purpose" not in eligibility_policy:
        raise ValueError(f"eligibility_policy.artifact_purpose missing: {manifest_path}")
    artifact_purpose = str(eligibility_policy["artifact_purpose"])
    if artifact_purpose != "formal" and not allow_synthetic:
        raise ValueError(
            f"non-formal checkpoint purpose {artifact_purpose!r} rejected: {manifest_path}"
        )

    symbol_inventory = universe_policy.get("symbol_inventory")
    if (
        not isinstance(symbol_inventory, Sequence)
        or isinstance(symbol_inventory, (str, bytes))
        or not symbol_inventory
    ):
        raise ValueError(f"symbol_inventory must be a non-empty sequence: {manifest_path}")
    normalized_symbols = [str(value) for value in symbol_inventory]
    if normalized_symbols != sorted(set(normalized_symbols)):
        raise ValueError(f"symbol_inventory must be sorted and unique: {manifest_path}")
    if len(normalized_symbols) != int(manifest["symbol_count"]):
        raise ValueError(f"symbol inventory/count mismatch: {manifest_path}")
    if universe_policy["symbol_hash"] != symbol_inventory_hash(normalized_symbols):
        raise ValueError(f"symbol inventory hash mismatch: {manifest_path}")

    scaler = manifest["scaler"]
    if not isinstance(scaler, Mapping) or not scaler.get("kind"):
        raise ValueError(f"scaler contract missing: {manifest_path}")
    scaler_without_hash = {key: value for key, value in scaler.items() if key != "content_hash"}
    if scaler.get("content_hash") != config_hash(scaler_without_hash):
        raise ValueError(f"scaler content_hash mismatch: {manifest_path}")
    if scaler.get("fit_cutoff") and pd.Timestamp(str(scaler["fit_cutoff"])) > pd.Timestamp(
        str(manifest["train_asof"])
    ):
        raise ValueError(f"scaler fit cutoff after train_asof: {manifest_path}")

    lineage = manifest.get("lineage")
    if not isinstance(lineage, Mapping):
        raise ValueError(f"lineage must be a mapping: {manifest_path}")
    lineage_required = {
        "matrix_names", "matrix_versions", "matrix_schema_hashes", "coverage_cutoff",
        "feature_order_hash", "preprocess_hash", "units", "adjustment",
    }
    missing = sorted(lineage_required.difference(lineage))
    if missing:
        raise ValueError(f"lineage missing {missing}: {manifest_path}")
    if lineage["feature_order_hash"] != schema_hash(factor_code):
        raise ValueError(f"feature order hash mismatch: {manifest_path}")
    if lineage["preprocess_hash"] != scaler["content_hash"]:
        raise ValueError(f"preprocess/scaler hash mismatch: {manifest_path}")
    if pd.Timestamp(str(lineage["coverage_cutoff"])) > pd.Timestamp(
        str(manifest["train_asof"])
    ):
        raise ValueError(f"lineage coverage cutoff after train_asof: {manifest_path}")
    matrix_names = lineage["matrix_names"]
    if (
        not isinstance(matrix_names, Sequence)
        or isinstance(matrix_names, (str, bytes))
        or not matrix_names
    ):
        raise ValueError(f"lineage matrix_names must be a non-empty sequence: {manifest_path}")
    matrix_name_set = {str(value) for value in matrix_names}
    matrix_versions = lineage["matrix_versions"]
    if not isinstance(matrix_versions, Mapping) or set(matrix_versions) != matrix_name_set:
        raise ValueError(f"matrix version inventory mismatch: {manifest_path}")
    if not all(str(value) for value in matrix_versions.values()):
        raise ValueError(f"empty matrix version: {manifest_path}")
    schema_hashes = lineage["matrix_schema_hashes"]
    if not isinstance(schema_hashes, Mapping) or set(schema_hashes) != matrix_name_set:
        raise ValueError(f"matrix schema hash inventory mismatch: {manifest_path}")
    if any(len(str(value)) != 64 for value in schema_hashes.values()):
        raise ValueError(f"invalid matrix schema hash: {manifest_path}")
    if lineage["units"] in (None, "", {}) or lineage["adjustment"] in (None, "", {}):
        raise ValueError(f"lineage units/adjustment missing: {manifest_path}")
    if artifact_purpose == "formal":
        _validate_lineage_against_code(factor_code, matrix_names, manifest_path)


def _exact_models(
    factor_code: str,
    variants: Sequence[str],
    current_date: pd.Timestamp,
    expected_seeds: Sequence[int],
    *,
    allow_synthetic: bool = False,
) -> dict[str, tuple[nn.Module, ...]]:
    root = _checkpoint_root()
    result: dict[str, tuple[nn.Module, ...]] = {}
    required = {
        "checkpoint_version", "code_version", "spec_version", "recipe_version",
        "factor_code", "model_variant", "mode", "year",
        "expected_seeds", "schedule_kind",
        "schema_hash", "config_hash", "train_asof", "symbol_universe_asof",
        "label_cutoff", "serving_start", "serving_end", "symbol_count",
        "universe_policy", "eligibility_policy", "scaler", "model_config",
        "timeline", "lineage", "checkpoints", "complete",
    }
    for variant in variants:
        candidates: list[tuple[Path, Mapping[str, Any]]] = []
        for path in sorted((root / factor_code).glob("*/year_*_manifest.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, Mapping):
                continue
            if payload.get("factor_code") != factor_code or payload.get("model_variant") != variant:
                continue
            start = pd.Timestamp(str(payload.get("serving_start")))
            end = pd.Timestamp(str(payload.get("serving_end")))
            if start <= current_date <= end:
                candidates.append((path, payload))
        if len(candidates) != 1:
            raise FileNotFoundError(
                f"{factor_code}/{variant}: expected exactly one manifest serving "
                f"{current_date.date()}, found {len(candidates)} under {root}"
            )
        manifest_path, manifest = candidates[0]
        missing = sorted(required.difference(manifest))
        if missing:
            raise ValueError(f"manifest missing {missing}: {manifest_path}")
        if int(manifest["checkpoint_version"]) != CHECKPOINT_VERSION:
            raise ValueError(f"checkpoint_version mismatch: {manifest_path}")
        identity_versions = {
            "code_version": VERSION,
            "spec_version": VERSION,
            "recipe_version": MODEL_RECIPE_VERSION,
        }
        for key, expected in identity_versions.items():
            if manifest[key] != expected:
                raise ValueError(f"{key} mismatch: {manifest_path}")
        if int(manifest["year"]) != pd.Timestamp(str(manifest["serving_start"])).year:
            raise ValueError(f"manifest year differs from serving_start: {manifest_path}")
        if int(manifest["symbol_count"]) <= 0:
            raise ValueError(f"manifest symbol_count must be positive: {manifest_path}")
        seeds = tuple(int(seed) for seed in manifest["expected_seeds"])
        if seeds != tuple(expected_seeds):
            raise ValueError(f"expected_seeds mismatch: {manifest_path}")
        if not bool(manifest["complete"]):
            raise ValueError(f"incomplete seed ensemble: {manifest_path}")
        if manifest["schema_hash"] != schema_hash(factor_code):
            raise ValueError(f"schema_hash mismatch: {manifest_path}")
        _validate_timeline(factor_code, manifest, current_date, manifest_path)
        _validate_manifest_semantics(
            factor_code,
            variant,
            manifest,
            manifest_path,
            allow_synthetic=allow_synthetic,
        )
        checkpoints = manifest["checkpoints"]
        if not isinstance(checkpoints, Mapping):
            raise ValueError(f"checkpoints must be a mapping: {manifest_path}")
        if set(checkpoints) != {str(seed) for seed in seeds}:
            raise ValueError(f"checkpoint seed inventory mismatch: {manifest_path}")
        manifest_fingerprint = hashlib.sha256(
            _canonical_json(manifest).encode("utf-8")
        ).hexdigest()
        cache_key = (
            factor_code,
            variant,
            str(manifest_path.resolve()),
            manifest_fingerprint,
        )
        cached = _MODEL_CACHE.get(cache_key)
        if cached is not None:
            result[variant] = cached
            continue
        # A chronological backtest crosses many half-year/year manifests.  At
        # most one immutable ensemble per factor/variant is useful at a time;
        # retaining every expired serving period would still grow without
        # bound even though the per-day duplicate bug is fixed.
        for old_key in tuple(_MODEL_CACHE):
            if old_key[:2] == cache_key[:2]:
                _MODEL_CACHE.pop(old_key, None)
        models: list[nn.Module] = []
        for seed in seeds:
            item = checkpoints[str(seed)]
            if not isinstance(item, Mapping):
                raise ValueError(f"checkpoint inventory item must be mapping: {manifest_path}")
            relative = Path(str(item.get("path", "")))
            if relative.is_absolute() or len(relative.parts) != 1 or relative.name in {"", ".", ".."}:
                raise ValueError(f"unsafe checkpoint path {relative!s}: {manifest_path}")
            checkpoint_path = manifest_path.parent / relative
            if not checkpoint_path.is_file():
                raise FileNotFoundError(checkpoint_path)
            if int(item.get("size_bytes", -1)) != checkpoint_path.stat().st_size:
                raise ValueError(f"checkpoint size mismatch: {checkpoint_path}")
            if item.get("sha256") != _file_sha256(checkpoint_path):
                raise ValueError(f"checkpoint SHA256 mismatch: {checkpoint_path}")
            payload = _torch_load(checkpoint_path)
            shared_keys = (
                "checkpoint_version", "code_version", "spec_version", "recipe_version",
                "factor_code", "model_variant", "mode", "year",
                "expected_seeds", "schema_hash", "config_hash", "train_asof",
                "symbol_universe_asof", "label_cutoff", "serving_start", "serving_end",
                "symbol_count", "universe_policy", "eligibility_policy", "scaler",
                "model_config", "schedule_kind", "timeline", "lineage",
            )
            for key in (*shared_keys, "seed", "state_dict"):
                if key not in payload:
                    raise ValueError(f"checkpoint missing {key}: {checkpoint_path}")
            if int(payload["seed"]) != seed:
                raise ValueError(f"checkpoint identity mismatch: {checkpoint_path}")
            for key in shared_keys:
                if payload[key] != manifest[key]:
                    raise ValueError(f"checkpoint/manifest {key} mismatch: {checkpoint_path}")
            model = build_model(factor_code, variant, manifest["model_config"])
            model.load_state_dict(payload["state_dict"], strict=True)
            model.eval()
            models.append(model)
        cached = tuple(models)
        _MODEL_CACHE[cache_key] = cached
        result[variant] = cached
    return result


def _current_date(data: Mapping[str, pd.DataFrame]) -> pd.Timestamp:
    if not data:
        raise ValueError("factor data is empty")
    last_dates = [pd.Timestamp(frame.index[-1]).normalize() for frame in data.values() if len(frame)]
    if not last_dates:
        raise ValueError("factor data frames are empty")
    return max(last_dates)


def _column_intersection(frames: Sequence[pd.DataFrame]) -> pd.Index:
    if not frames:
        return pd.Index([])
    result = pd.Index([str(value) for value in frames[0].columns])
    for frame in frames[1:]:
        result = result.intersection(pd.Index([str(value) for value in frame.columns]), sort=False)
    if result.empty:
        raise ValueError("dependencies have no common symbols")
    return result


def _cs_zscore(series: pd.Series) -> pd.Series:
    value = pd.to_numeric(series, errors="coerce").astype(float)
    valid = value.notna()
    result = pd.Series(np.nan, index=value.index, dtype=float)
    if int(valid.sum()) < 2:
        return result
    std = float(value[valid].std(ddof=0))
    if not np.isfinite(std) or std <= 0:
        return result
    result.loc[valid] = (value.loc[valid] - float(value.loc[valid].mean())) / std
    return result


def _strict_weighted_zscore(items: Sequence[pd.Series], weights: Sequence[float]) -> pd.Series:
    if len(items) != len(weights) or not items:
        raise ValueError("items and weights must have equal non-zero length")
    columns = items[0].index
    standardized = [_cs_zscore(item.reindex(columns)) for item in items]
    valid = pd.concat(standardized, axis=1).notna().all(axis=1)
    result = pd.Series(np.nan, index=columns, dtype=float)
    if valid.any():
        matrix = np.column_stack([item.loc[valid].to_numpy(dtype=float) for item in standardized])
        result.loc[valid] = matrix @ np.asarray(weights, dtype=float) / float(sum(weights))
    return result


def _run_models(
    models: Mapping[str, tuple[nn.Module, ...]],
    inputs: Tensor | Mapping[str, Tensor],
    columns: pd.Index,
) -> pd.Series:
    if isinstance(inputs, Mapping):
        tensors = tuple(inputs.values())
    else:
        tensors = (inputs,)
    valid = torch.ones(len(columns), dtype=torch.bool)
    for tensor in tensors:
        reduce_dims = tuple(range(1, tensor.ndim))
        valid &= torch.isfinite(tensor).all(dim=reduce_dims)
    predictions: list[Tensor] = []
    with torch.no_grad():
        for variant_models in models.values():
            seed_predictions: list[Tensor] = []
            for model in variant_models:
                if isinstance(inputs, Mapping):
                    output = model(inputs["daily"], inputs["weekly"], inputs["monthly"])
                    if isinstance(output, tuple):
                        output = output[-1]
                else:
                    output = model(inputs)
                seed_predictions.append(output.reshape(-1).cpu())
            predictions.append(torch.stack(seed_predictions, dim=0).mean(dim=0))
    combined = torch.stack(predictions, dim=0).mean(dim=0)
    result = pd.Series(np.nan, index=columns, dtype=float)
    valid_np = valid.cpu().numpy()
    result.iloc[np.flatnonzero(valid_np)] = combined.numpy()[valid_np]
    return result


def _minute_tensor(data: Mapping[str, pd.DataFrame], k_minutes: int, lookback_days: int) -> tuple[Tensor, pd.Index]:
    field_map = {
        "open": data[MINUTE_OPEN], "high": data[MINUTE_HIGH], "low": data[MINUTE_LOW],
        "close": data[MINUTE_CLOSE], "volume": data[MINUTE_VOLUME], "amount": data[MINUTE_AMOUNT],
    }
    columns = _column_intersection(list(field_map.values()))
    common_index = field_map["close"].index
    for frame in field_map.values():
        common_index = common_index.intersection(frame.index, sort=False)
    index = pd.DatetimeIndex(pd.to_datetime(common_index)).sort_values()
    unique_days = pd.Index(index.normalize().unique()).sort_values()
    if len(unique_days) < lookback_days:
        raise ValueError(f"need {lookback_days} intraday days, got {len(unique_days)}")
    selected_days = unique_days[-lookback_days:]
    index = index[index.normalize().isin(selected_days)]
    minute = index.hour * 60 + index.minute
    morning = (minute >= 9 * 60 + 31) & (minute <= 11 * 60 + 30)
    afternoon = (minute >= 13 * 60 + 1) & (minute <= 15 * 60)
    session_offset = np.full(len(index), -1, dtype=int)
    session_offset[morning] = minute[morning] - (9 * 60 + 31)
    session_offset[afternoon] = 120 + minute[afternoon] - (13 * 60 + 1)
    keep = session_offset >= 0
    index = index[keep]
    session_offset = session_offset[keep]
    day_values = index.normalize()
    slot_values = session_offset // k_minutes
    expected_slots = 240 // k_minutes
    aggregated: dict[str, list[np.ndarray]] = {name: [] for name in field_map}
    valid_counts: list[np.ndarray] = []
    for day in selected_days:
        day_mask = day_values == day
        slots = slot_values[day_mask]
        day_index = index[day_mask]
        if set(np.unique(slots)) != set(range(expected_slots)):
            raise ValueError(f"{day.date()}: incomplete {k_minutes}m slot layout")
        for slot in range(expected_slots):
            slot_index = day_index[slots == slot]
            close_frame = field_map["close"].reindex(index=slot_index, columns=columns)
            valid_counts.append((close_frame.notna().sum(axis=0).to_numpy() == k_minutes))
            for name, frame in field_map.items():
                values = frame.reindex(index=slot_index, columns=columns)
                if name == "open":
                    row = values.iloc[0].to_numpy(dtype=float)
                elif name == "high":
                    row = values.max(axis=0, skipna=False).to_numpy(dtype=float)
                elif name == "low":
                    row = values.min(axis=0, skipna=False).to_numpy(dtype=float)
                elif name == "close":
                    row = values.iloc[-1].to_numpy(dtype=float)
                else:
                    row = values.sum(axis=0, min_count=k_minutes).to_numpy(dtype=float)
                aggregated[name].append(row)
    shape = (lookback_days, expected_slots, len(columns))
    arrays = {name: np.stack(rows).reshape(shape) for name, rows in aggregated.items()}
    vwap = arrays["amount"] / np.where(arrays["volume"] != 0.0, arrays["volume"], np.nan)
    tensor = np.stack(
        [arrays["open"], arrays["high"], arrays["low"], arrays["close"], vwap, arrays["volume"]],
        axis=-1,
    ).transpose(2, 0, 1, 3)
    complete = np.stack(valid_counts).reshape(shape).transpose(2, 0, 1)
    tensor[~complete] = np.nan
    return torch.from_numpy(tensor.astype(np.float32)), columns


def preprocess_15m_torch(
    tensor: Tensor,
    active: Tensor | None = None,
) -> tuple[Tensor, Tensor]:
    """Pure-torch 15m preprocessing with sample completeness before CS stats.

    Input is ``[batch,date_symbol,20,16,6]``; the legacy inference shape
    ``[date_symbol,20,16,6]`` is accepted as a one-date batch.  A symbol enters
    cross-sectional statistics only when its entire window is finite, it is in
    the supplied PIT mask, and every own-series normalization denominator is
    usable.  This prevents an ultimately rejected partial sample from changing
    other symbols' features.
    """

    squeeze_batch = tensor.ndim == 4
    values = tensor.unsqueeze(0) if squeeze_batch else tensor
    if values.ndim != 5:
        raise ValueError(
            "15m tensor must be symbol x 20 x 16 x 6 or "
            f"batch x symbol x 20 x 16 x 6, got {tuple(tensor.shape)}"
        )
    if active is None:
        active_mask = torch.ones(
            values.shape[:2],
            dtype=torch.bool,
            device=values.device,
        )
    else:
        active_mask = active.unsqueeze(0) if active.ndim == 1 else active
        if tuple(active_mask.shape) != tuple(values.shape[:2]):
            raise ValueError("15m active mask must match batch x symbol")
        active_mask = active_mask.to(device=values.device, dtype=torch.bool)

    complete = active_mask & torch.isfinite(values).flatten(start_dim=2).all(dim=2)
    clean = torch.where(
        complete[:, :, None, None, None],
        values,
        torch.zeros_like(values),
    )
    own_mean = clean.mean(dim=(2, 3), keepdim=True)
    usable_mean = torch.isfinite(own_mean) & (own_mean.abs() > 1e-12)
    eligible = complete & usable_mean.flatten(start_dim=2).all(dim=2)
    normalized = clean / torch.where(
        usable_mean,
        own_mean,
        torch.ones_like(own_mean),
    )

    include = eligible[:, :, None, None, None]
    count = eligible.sum(dim=1, keepdim=True).to(dtype=values.dtype)
    cs_sum = torch.where(include, normalized, torch.zeros_like(normalized)).sum(
        dim=1,
        keepdim=True,
    )
    cs_mean = cs_sum / count[:, :, None, None, None].clamp_min(1.0)
    centered = normalized - cs_mean
    variance = torch.where(include, centered.square(), torch.zeros_like(centered)).sum(
        dim=1,
        keepdim=True,
    ) / count[:, :, None, None, None].clamp_min(1.0)
    cs_std = torch.sqrt(variance)
    valid_scale = torch.isfinite(cs_std) & (cs_std > 1e-12)
    output = centered / torch.where(valid_scale, cs_std, torch.ones_like(cs_std))
    output = torch.where(include & valid_scale, output, torch.full_like(output, torch.nan))
    final_eligible = eligible & torch.isfinite(output).flatten(start_dim=2).all(dim=2)
    output = torch.where(
        final_eligible[:, :, None, None, None],
        output,
        torch.full_like(output, torch.nan),
    )
    if squeeze_batch:
        return output[0], final_eligible[0]
    return output, final_eligible


def _preprocess_15m(tensor: Tensor) -> Tensor:
    values, _ = preprocess_15m_torch(tensor)
    return values


def _daily_frame(data: Mapping[str, pd.DataFrame], field: str, columns: pd.Index) -> pd.DataFrame:
    frame = data[field].copy()
    frame.columns = pd.Index([str(value) for value in frame.columns])
    return frame.reindex(columns=columns)


def _ohlcv_tensor(frames: Mapping[str, pd.DataFrame], length: int) -> Tensor:
    arrays = [frames[name].iloc[-length:].to_numpy(dtype=float).T for name in ("open", "high", "low", "close", "vwap", "volume")]
    return torch.from_numpy(np.stack(arrays, axis=-1).astype(np.float32))


def _period_aggregate(frames: Mapping[str, pd.DataFrame], frequency: str, length: int) -> Tensor:
    period = pd.to_datetime(frames["close"].index).to_period(frequency)
    groups = {
        "open": frames["open"].groupby(period).first(),
        "high": frames["high"].groupby(period).max(),
        "low": frames["low"].groupby(period).min(),
        "close": frames["close"].groupby(period).last(),
        "volume": frames["volume"].groupby(period).sum(min_count=1),
        "amount": frames["amount"].groupby(period).sum(min_count=1),
    }
    groups["vwap"] = groups["amount"] / groups["volume"].where(groups["volume"] != 0.0)
    if len(groups["close"]) < length:
        raise ValueError(
            f"LF model needs {length} visible {frequency} periods, "
            f"got {len(groups['close'])}"
        )
    return _ohlcv_tensor(groups, length)


def aggregate_lf_period_torch(base: Tensor, period_index: Tensor) -> Tensor:
    """Aggregate PIT-visible daily raw fields into OHLC/VWAP/volume periods.

    ``base`` is ``[base_date,symbol,7]`` ordered as
    open/high/low/close/daily_vwap/volume/amount. ``period_index`` is a
    right-padded ``[batch,period,day]`` long tensor with ``-1`` padding.  Every
    operation stays on the input device; complete natural weeks/months are not
    assumed, so the final period may end at the current signal date.
    """

    if base.ndim != 3 or base.shape[-1] != 7:
        raise ValueError(f"LF base must be base_date x symbol x 7, got {tuple(base.shape)}")
    if period_index.ndim != 3 or period_index.dtype != torch.long:
        raise ValueError("LF period_index must be batch x period x padded_day long tensor")
    if period_index.device != base.device:
        raise ValueError("LF base and period_index must share one device")
    batch, periods, width = period_index.shape
    safe_index = period_index.clamp_min(0)
    selected = base.index_select(0, safe_index.reshape(-1)).reshape(
        batch,
        periods,
        width,
        base.shape[1],
        7,
    ).permute(0, 3, 1, 2, 4)
    index_valid = period_index[:, None, :, :] >= 0

    def first_or_last(values: Tensor, *, last: bool) -> Tensor:
        valid = index_valid & torch.isfinite(values)
        order = torch.arange(width, device=base.device).reshape(1, 1, 1, width)
        sentinel = torch.full_like(order, width)
        if last:
            positions = torch.where(valid, order, torch.full_like(order, -1)).amax(dim=3)
            usable = positions >= 0
        else:
            positions = torch.where(valid, order, sentinel).amin(dim=3)
            usable = positions < width
        gathered = torch.gather(values, 3, positions.clamp(0, width - 1)[..., None])[..., 0]
        return torch.where(usable, gathered, torch.full_like(gathered, torch.nan))

    def extreme(values: Tensor, *, high_value: bool) -> Tensor:
        valid = index_valid & torch.isfinite(values)
        fill = -torch.inf if high_value else torch.inf
        reduced = torch.where(valid, values, torch.full_like(values, fill))
        reduced = reduced.amax(dim=3) if high_value else reduced.amin(dim=3)
        return torch.where(
            valid.any(dim=3),
            reduced,
            torch.full_like(reduced, torch.nan),
        )

    def finite_sum(values: Tensor) -> Tensor:
        valid = index_valid & torch.isfinite(values)
        total = torch.where(valid, values, torch.zeros_like(values)).sum(dim=3)
        return torch.where(
            valid.any(dim=3),
            total,
            torch.full_like(total, torch.nan),
        )

    open_value = first_or_last(selected[..., 0], last=False)
    high_value = extreme(selected[..., 1], high_value=True)
    low_value = extreme(selected[..., 2], high_value=False)
    close_value = first_or_last(selected[..., 3], last=True)
    volume = finite_sum(selected[..., 5])
    amount = finite_sum(selected[..., 6])
    vwap = amount / torch.where(
        torch.isfinite(volume) & (volume.abs() > 1e-12),
        volume,
        torch.full_like(volume, torch.nan),
    )
    return torch.stack(
        (open_value, high_value, low_value, close_value, vwap, volume),
        dim=-1,
    )


def _normalize_lf_with_eligible(tensor: Tensor, eligible: Tensor) -> Tensor:
    denominator = tensor[:, :, -1:, :]
    normalized = tensor / torch.where(
        torch.isfinite(denominator) & (denominator.abs() > 1e-12),
        denominator,
        torch.ones_like(denominator),
    )
    include = eligible[:, :, None, None]
    count = eligible.sum(dim=1, keepdim=True).to(dtype=tensor.dtype)
    cs_sum = torch.where(include, normalized, torch.zeros_like(normalized)).sum(
        dim=1,
        keepdim=True,
    )
    cs_mean = cs_sum / count[:, :, None, None].clamp_min(1.0)
    centered = normalized - cs_mean
    variance = torch.where(include, centered.square(), torch.zeros_like(centered)).sum(
        dim=1,
        keepdim=True,
    ) / count[:, :, None, None].clamp_min(1.0)
    cs_std = torch.sqrt(variance)
    valid_scale = torch.isfinite(cs_std) & (cs_std > 1e-12)
    output = centered / torch.where(valid_scale, cs_std, torch.ones_like(cs_std))
    return torch.where(include & valid_scale, output, torch.full_like(output, torch.nan))


def preprocess_lf_torch(
    inputs: Mapping[str, Tensor],
    active: Tensor | None = None,
) -> tuple[dict[str, Tensor], Tensor]:
    """Normalize daily/weekly/monthly tensors with one common sample mask."""

    required = ("daily", "weekly", "monthly")
    if set(inputs) != set(required):
        raise ValueError(f"LF inputs must contain exactly {required}")
    squeeze_batch = inputs["daily"].ndim == 3
    tensors = {
        name: value.unsqueeze(0) if squeeze_batch else value
        for name, value in inputs.items()
    }
    if any(value.ndim != 4 or value.shape[-1] != 6 for value in tensors.values()):
        raise ValueError("LF tensors must be symbol x period x 6 or batch x symbol x period x 6")
    batch_symbols = tuple(tensors["daily"].shape[:2])
    if any(tuple(value.shape[:2]) != batch_symbols for value in tensors.values()):
        raise ValueError("LF daily/weekly/monthly tensors must share batch x symbol")
    if active is None:
        eligible = torch.ones(
            batch_symbols,
            dtype=torch.bool,
            device=tensors["daily"].device,
        )
    else:
        eligible = active.unsqueeze(0) if active.ndim == 1 else active
        if tuple(eligible.shape) != batch_symbols:
            raise ValueError("LF active mask must match batch x symbol")
        eligible = eligible.to(
            device=tensors["daily"].device,
            dtype=torch.bool,
        ).clone()
    for value in tensors.values():
        if value.device != tensors["daily"].device:
            raise ValueError("LF tensors must share one device")
        denominator = value[:, :, -1, :]
        eligible &= torch.isfinite(value).flatten(start_dim=2).all(dim=2)
        eligible &= (
            torch.isfinite(denominator) & (denominator.abs() > 1e-12)
        ).all(dim=2)

    normalized = {
        name: _normalize_lf_with_eligible(value, eligible)
        for name, value in tensors.items()
    }
    final_eligible = eligible.clone()
    for value in normalized.values():
        final_eligible &= torch.isfinite(value).flatten(start_dim=2).all(dim=2)
    normalized = {
        name: torch.where(
            final_eligible[:, :, None, None],
            value,
            torch.full_like(value, torch.nan),
        )
        for name, value in normalized.items()
    }
    if squeeze_batch:
        return {name: value[0] for name, value in normalized.items()}, final_eligible[0]
    return normalized, final_eligible


def _normalize_lf(tensor: Tensor) -> Tensor:
    squeeze_batch = tensor.ndim == 3
    values = tensor.unsqueeze(0) if squeeze_batch else tensor
    eligible = torch.isfinite(values).flatten(start_dim=2).all(dim=2)
    denominator = values[:, :, -1, :]
    eligible &= (torch.isfinite(denominator) & (denominator.abs() > 1e-12)).all(dim=2)
    output = _normalize_lf_with_eligible(values, eligible)
    return output[0] if squeeze_batch else output


def build_low_frequency_inputs(data: Mapping[str, pd.DataFrame]) -> tuple[dict[str, Tensor], pd.Index]:
    raw_frames = [data[name] for name in (OPEN_1D, HIGH_1D, LOW_1D, CLOSE_1D, VWAP_1D, VOLUME_1D, AMOUNT_1D)]
    columns = _column_intersection(raw_frames)
    frames = {
        "open": _daily_frame(data, OPEN_1D, columns),
        "high": _daily_frame(data, HIGH_1D, columns),
        "low": _daily_frame(data, LOW_1D, columns),
        "close": _daily_frame(data, CLOSE_1D, columns),
        "vwap": _daily_frame(data, VWAP_1D, columns),
        "volume": _daily_frame(data, VOLUME_1D, columns),
        "amount": _daily_frame(data, AMOUNT_1D, columns),
    }
    if len(frames["close"]) < 40:
        raise ValueError(f"LF model needs 40 visible daily rows, got {len(frames['close'])}")
    raw_inputs = {
        "daily": _ohlcv_tensor(frames, 40),
        "weekly": _period_aggregate(frames, "W", 20),
        "monthly": _period_aggregate(frames, "M", 12),
    }
    inputs, _ = preprocess_lf_torch(raw_inputs)
    return inputs, columns


def _triangle_distribution(low: np.ndarray, high: np.ndarray, mode: np.ndarray) -> np.ndarray:
    """Integrate a physical-price triangle into the fixed log-price bins.

    ``low/high/mode`` are positive physical-price ratios relative to the
    target-day close.  The triangle is therefore constructed before the log
    transform.  Bin edges are converted back to ratio thresholds and the
    physical CDF is differenced; the two infinite edges retain all tail mass.
    """

    low = np.asarray(low, dtype=np.float64)
    high = np.asarray(high, dtype=np.float64)
    mode = np.asarray(mode, dtype=np.float64)
    n_symbols = len(low)
    result = np.zeros((n_symbols, PRICE_BINS), dtype=np.float64)
    valid = (
        np.isfinite(low)
        & np.isfinite(high)
        & np.isfinite(mode)
        & (low > 0.0)
        & (high > 0.0)
        & (mode > 0.0)
    )
    if not valid.any():
        return result

    lo = np.minimum(low, high)
    hi = np.maximum(low, high)
    md = np.clip(mode, lo, hi)
    width = hi - lo
    regular = valid & (width > 1e-12)

    thresholds = np.empty(PRICE_BINS + 1, dtype=np.float64)
    thresholds[0] = 0.0
    thresholds[-1] = np.inf
    thresholds[1:-1] = np.exp(PRICE_BIN_EDGES[1:-1])
    cdf = np.zeros((n_symbols, PRICE_BINS + 1), dtype=np.float64)

    for edge_index, threshold in enumerate(thresholds):
        if edge_index == 0:
            continue
        if edge_index == PRICE_BINS:
            cdf[regular, edge_index] = 1.0
            continue
        x = float(threshold)
        below = regular & (x <= lo)
        above = regular & (x >= hi)
        interior = regular & ~below & ~above
        cdf[above, edge_index] = 1.0
        left = interior & (x <= md) & ((md - lo) > 1e-12)
        right = interior & ~left
        cdf[left, edge_index] = (
            (x - lo[left]) ** 2
            / ((hi[left] - lo[left]) * (md[left] - lo[left]))
        )
        cdf[right, edge_index] = 1.0 - (
            (hi[right] - x) ** 2
            / ((hi[right] - lo[right]) * (hi[right] - md[right]))
        )

    result[regular] = np.diff(cdf[regular], axis=1)
    result[regular] = np.clip(result[regular], 0.0, 1.0)
    totals = result[regular].sum(axis=1, keepdims=True)
    result[regular] /= np.where(totals > 0.0, totals, 1.0)

    degenerate = valid & ~regular
    if degenerate.any():
        log_mode = np.log(md[degenerate])
        bins = np.searchsorted(PRICE_BIN_EDGES, log_mode, side="right") - 1
        bins = np.clip(bins, 0, PRICE_BINS - 1)
        result[np.flatnonzero(degenerate), bins] = 1.0
    return result


def _triangle_bin_mass_golden(
    low: np.longdouble,
    high: np.longdouble,
    mode: np.longdouble,
) -> np.ndarray:
    """Independent scalar physical-triangle integration for golden tests."""

    lo = np.longdouble(min(low, high))
    hi = np.longdouble(max(low, high))
    md = np.longdouble(np.clip(mode, lo, hi))
    if not bool(np.isfinite(lo) and np.isfinite(hi) and np.isfinite(md)):
        raise ValueError("golden triangle endpoints must be finite")
    if not bool(lo > 0 and hi > 0 and md > 0):
        raise ValueError("golden triangle endpoints must be positive")

    result = np.zeros(PRICE_BINS, dtype=np.longdouble)
    width = hi - lo
    if width <= np.longdouble("1e-18"):
        edge_values = np.asarray(PRICE_BIN_EDGES, dtype=np.longdouble)
        index = int(np.searchsorted(edge_values, np.log(md), side="right") - 1)
        result[int(np.clip(index, 0, PRICE_BINS - 1))] = np.longdouble(1)
        return result

    thresholds = np.empty(PRICE_BINS + 1, dtype=np.longdouble)
    thresholds[0] = np.longdouble(0)
    thresholds[-1] = np.longdouble(np.inf)
    thresholds[1:-1] = np.exp(
        np.asarray(PRICE_BIN_EDGES[1:-1], dtype=np.longdouble)
    )
    cdf = np.zeros(PRICE_BINS + 1, dtype=np.longdouble)
    for index, threshold in enumerate(thresholds[1:-1], start=1):
        if threshold <= lo:
            value = np.longdouble(0)
        elif threshold >= hi:
            value = np.longdouble(1)
        elif threshold <= md and md - lo > np.longdouble("1e-18"):
            value = (threshold - lo) ** 2 / ((hi - lo) * (md - lo))
        else:
            value = np.longdouble(1) - (hi - threshold) ** 2 / (
                (hi - lo) * (hi - md)
            )
        cdf[index] = value
    cdf[-1] = np.longdouble(1)
    raw_mass = np.diff(cdf)
    tolerance = np.longdouble("1e-15")
    if bool((raw_mass < -tolerance).any() or (raw_mass > 1 + tolerance).any()):
        raise ArithmeticError("golden triangle integration produced substantive invalid mass")
    result = np.clip(raw_mass, np.longdouble(0), np.longdouble(1))
    total = result.sum(dtype=np.longdouble)
    if not bool(total > 0):
        raise ArithmeticError("golden triangle integration produced zero mass")
    return result / total


def build_chip_age_history_golden(
    data: Mapping[str, pd.DataFrame],
    *,
    tail: int | None = None,
) -> tuple[Tensor, pd.Index]:
    """Exact, deliberately bounded chip-age oracle as ``[date,symbol,4,32]``.

    Each source-day triangle stays on the absolute adjusted-price axis until
    the target-day query.  No relative 32-bin state is shifted recursively, so
    mass that once lies outside the grid can later return without information
    loss.  The direct source-by-target scan is intentionally capped: it is a
    correctness oracle for synthetic/golden tests, not a production engine.

    This oracle mirrors the current local pre-listing/suspension/gap rules but
    does not resolve the still-blocked production membership/listed-date and
    price-anomaly contracts.
    """

    fields = (
        LOW_1D,
        HIGH_1D,
        CLOSE_1D,
        VWAP_1D,
        TURNOVER_1D,
        ADJ_1D,
        SUSPENDED_1D,
    )
    source_frames = [data[name] for name in fields]
    columns = _column_intersection(source_frames)
    frames = {name: _daily_frame(data, name, columns) for name in fields}
    n_dates = len(frames[CLOSE_1D])
    n_symbols = len(columns)
    if n_dates < CHIP_INPUT_WINDOW + 100:
        raise ValueError(f"chip age recursion needs at least 130 visible days, got {n_dates}")
    if n_dates > CHIP_GOLDEN_MAX_DATES or n_symbols > CHIP_GOLDEN_MAX_SYMBOLS:
        raise RuntimeError(
            f"{CHIP_INFERENCE_BLOCKER}: exact golden oracle is capped at "
            f"{CHIP_GOLDEN_MAX_DATES} dates x {CHIP_GOLDEN_MAX_SYMBOLS} symbols; "
            f"received {n_dates} x {n_symbols}"
        )
    if tail is not None and tail <= 0:
        raise ValueError("tail must be positive or None")

    low = frames[LOW_1D].to_numpy(dtype=np.longdouble)
    high = frames[HIGH_1D].to_numpy(dtype=np.longdouble)
    close = frames[CLOSE_1D].to_numpy(dtype=np.longdouble)
    vwap = frames[VWAP_1D].to_numpy(dtype=np.longdouble)
    adj = frames[ADJ_1D].to_numpy(dtype=np.longdouble)
    raw_turnover = (
        frames[TURNOVER_1D].to_numpy(dtype=np.longdouble) / np.longdouble(100)
    )
    suspended = frames[SUSPENDED_1D].to_numpy(dtype=float) == 1.0

    history_length = n_dates if tail is None else min(int(tail), n_dates)
    history_start = n_dates - history_length
    history = np.full(
        (history_length, n_symbols, 4, PRICE_BINS),
        np.nan,
        dtype=np.float32,
    )
    initialized = np.zeros(n_symbols, dtype=bool)
    listed_seen = np.zeros(n_symbols, dtype=bool)
    broken = np.zeros(n_symbols, dtype=bool)
    reference_close = np.full(n_symbols, np.nan, dtype=np.longdouble)
    reference_adj = np.full(n_symbols, np.nan, dtype=np.longdouble)
    cohort_weight = np.zeros((n_dates, n_symbols), dtype=np.longdouble)

    for target in range(n_dates):
        required_valid = (
            np.isfinite(low[target])
            & np.isfinite(high[target])
            & np.isfinite(close[target])
            & np.isfinite(vwap[target])
            & np.isfinite(raw_turnover[target])
            & np.isfinite(adj[target])
            & (low[target] > 0)
            & (high[target] > 0)
            & (close[target] > 0)
            & (vwap[target] > 0)
            & (adj[target] > 0)
        )
        quote_seen = (
            np.isfinite(close[target])
            & (close[target] > 0)
            & np.isfinite(adj[target])
            & (adj[target] > 0)
        )
        listed_seen |= quote_seen
        broken |= listed_seen & ~suspended[target] & ~required_valid & ~broken
        active_trade = required_valid & ~suspended[target] & ~broken
        initialized |= active_trade
        state_valid = initialized & ~broken
        reference_close[active_trade] = close[target, active_trade]
        reference_adj[active_trade] = adj[target, active_trade]

        effective_turnover = np.zeros(n_symbols, dtype=np.longdouble)
        effective_turnover[active_trade] = np.clip(
            raw_turnover[target, active_trade],
            np.longdouble(0),
            np.longdouble(1),
        )
        if target > 0:
            cohort_weight[:target] *= (np.longdouble(1) - effective_turnover)[None, :]
        cohort_weight[target] = effective_turnover
        cohort_weight[:, broken] = np.longdouble(0)

        if target < history_start:
            continue
        for symbol in np.flatnonzero(state_valid):
            denominator = reference_close[symbol] * reference_adj[symbol]
            groups = np.zeros((4, PRICE_BINS), dtype=np.longdouble)
            for source in range(target + 1):
                weight = cohort_weight[source, symbol]
                if not bool(weight > 0):
                    continue
                age = target - source + 1
                group = 0 if age <= 2 else 1 if age <= 10 else 2 if age <= 100 else 3
                groups[group] += weight * _triangle_bin_mass_golden(
                    low[source, symbol] * adj[source, symbol] / denominator,
                    high[source, symbol] * adj[source, symbol] / denominator,
                    vwap[source, symbol] * adj[source, symbol] / denominator,
                )
            total = groups.sum(dtype=np.longdouble)
            if bool(total > 0):
                normalized = np.clip(
                    groups / total,
                    np.longdouble(0),
                    None,
                )
                history[target - history_start, symbol] = np.sqrt(normalized).astype(
                    np.float32
                )
    return torch.from_numpy(history), columns


def build_chip_age_history(
    data: Mapping[str, pd.DataFrame],
    *,
    tail: int | None = None,
) -> tuple[Tensor, pd.Index]:
    """Compatibility entry point; currently only the bounded exact oracle."""

    return build_chip_age_history_golden(data, tail=tail)


def build_chip_age_input(data: Mapping[str, pd.DataFrame]) -> tuple[Tensor, pd.Index]:
    """Return the latest 30-day inference window as ``[symbol,day,4,32]``."""

    history, columns = build_chip_age_history(data, tail=CHIP_INPUT_WINDOW)
    return history.permute(1, 0, 2, 3), columns


def _blocked(reason: str) -> None:
    raise RuntimeError(f"SPEC v0.2 data contract BLOCK: {reason}")


class _ArtifactPolicy:
    _ARTIFACT_COMMANDS = {"plan", "status"}

    def handle_artifacts(self, request: Any) -> FactorArtifactResponse | None:
        if not request.commands:
            return None
        unsupported = sorted(set(request.commands).difference(self._ARTIFACT_COMMANDS))
        if unsupported:
            raise RuntimeError(
                f"artifact commands {unsupported} cannot be validated by factor.py; "
                "use train_fullfreq.py/train_chip.py and complete the outstanding "
                "data/P14 gates before claiming validation or selftest"
            )
        return FactorArtifactResponse(
            skip_score=True,
            message="status only; no training, score, selftest, or validation was performed",
            metrics={
                "checkpoint_version": CHECKPOINT_VERSION,
                "commands": sorted(request.commands),
                "status_only": True,
            },
        )


class FactorFullfreq15m(_ArtifactPolicy, BaseFactor):
    factor_code = "HT_FULLFREQ_15M"
    factor_name = "15分钟三模型合成因子"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "20日15分钟OHLCVWAPV经GRU、Patch1、Patch2与三种子等权"
    origin = "research_replication"
    universe = "all_market"
    dependencies = (
        Dependency("ricequant_cn_eq_stock_quote_1m_*_open", window=20, intraday_1min=True),
        Dependency("ricequant_cn_eq_stock_quote_1m_*_high", window=20, intraday_1min=True),
        Dependency("ricequant_cn_eq_stock_quote_1m_*_low", window=20, intraday_1min=True),
        Dependency("ricequant_cn_eq_stock_quote_1m_*_close", window=20, intraday_1min=True),
        Dependency("ricequant_cn_eq_stock_quote_1m_*_volume", window=20, intraday_1min=True),
        Dependency("ricequant_cn_eq_stock_quote_1m_*_total_turnover", window=20, intraday_1min=True),
    )
    post_processing = ()

    def calc(self, data: Mapping[str, pd.DataFrame], *, data_meta: Any = None) -> pd.Series:
        current = _current_date(data)
        models = _exact_models(self.factor_code, ("gru", "patch1", "patch2"), current, AB_SEEDS)
        tensor, columns = _minute_tensor(data, 15, 20)
        return _run_models(models, _preprocess_15m(tensor), columns)


class FactorFullfreq30m(_ArtifactPolicy, BaseFactor):
    factor_code = "HT_FULLFREQ_30M"
    factor_name = "30分钟三模型合成因子"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "40日30分钟22特征经GRU、Patch1、Patch2与三种子等权；特征定义待原始资料"
    origin = "research_replication"
    universe = "all_market"
    dependencies = (
        Dependency("ricequant_cn_eq_stock_quote_1m_*_open", window=40, intraday_1min=True),
        Dependency("ricequant_cn_eq_stock_quote_1m_*_high", window=40, intraday_1min=True),
        Dependency("ricequant_cn_eq_stock_quote_1m_*_low", window=40, intraday_1min=True),
        Dependency("ricequant_cn_eq_stock_quote_1m_*_close", window=40, intraday_1min=True),
        Dependency("ricequant_cn_eq_stock_quote_1m_*_volume", window=40, intraday_1min=True),
        Dependency("ricequant_cn_eq_stock_quote_1m_*_total_turnover", window=40, intraday_1min=True),
    )
    post_processing = ()

    def calc(self, data: Mapping[str, pd.DataFrame], *, data_meta: Any = None) -> pd.Series:
        _blocked("A报告未披露30m的22项特征名称/公式；禁止以自创22项替代")


class FactorFullfreqHfDl(_ArtifactPolicy, BaseFactor):
    factor_code = "HT_FULLFREQ_HF_DL"
    factor_name = "高频27因子GRU合成"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "27个分钟/逐笔成交/逐笔委托因子过去40日输入GRU"
    origin = "research_replication"
    universe = "all_market"
    dependencies = (
        Dependency("PENDING_L2_HT_HF_1D_late_skew_ret", window=40),
        Dependency("PENDING_L2_HT_HF_1D_down_vol_perc", window=40),
        Dependency("PENDING_L2_HT_HF_1D_corr_ret_lastret", window=40),
        Dependency("PENDING_L2_HT_HF_1D_corr_close_nextopen", window=40),
        Dependency("PENDING_L2_HT_HF_1D_volume_perc2", window=40),
        Dependency("PENDING_L2_HT_HF_1D_volume_perc3", window=40),
        Dependency("PENDING_L2_HT_HF_1D_volume_perc4", window=40),
        Dependency("PENDING_L2_HT_HF_1D_volume_perc5", window=40),
        Dependency("PENDING_L2_HT_HF_1D_volume_perc6", window=40),
        Dependency("PENDING_L2_HT_HF_1D_volume_perc7", window=40),
        Dependency("PENDING_L2_HT_HF_1D_corr_volume_item", window=40),
        Dependency("PENDING_L2_HT_HF_1D_early_corr_volume_ret", window=40),
        Dependency("PENDING_L2_HT_HF_1D_bigorder_ret", window=40),
        Dependency("PENDING_L2_HT_HF_1D_down_single_amt_perc", window=40),
        Dependency("PENDING_L2_HT_HF_1D_corr_volume_amplitude", window=40),
        Dependency("PENDING_L2_HT_HF_1D_bigorder_amt_perc", window=40),
        Dependency("PENDING_L2_HT_HF_1D_early_bigorder_buy_perc", window=40),
        Dependency("PENDING_L2_HT_HF_1D_bigorder_ret2", window=40),
        Dependency("PENDING_L2_HT_HF_1D_early_active_bigorder_ret", window=40),
        Dependency("PENDING_L2_HT_HF_1D_concentration_diff", window=40),
        Dependency("PENDING_L2_HT_HF_1D_early_active_buy_perc", window=40),
        Dependency("PENDING_L2_HT_HF_1D_corr_netactivebuy_lastret", window=40),
        Dependency("PENDING_L2_HT_HF_1D_corr_netactivebuy_nextret", window=40),
        Dependency("PENDING_L2_HT_HF_1D_skew_order_diff", window=40),
        Dependency("PENDING_L2_HT_HF_1D_kurt_order_diff", window=40),
        Dependency("PENDING_L2_HT_HF_1D_early_kurt_order", window=40),
        Dependency("PENDING_L2_HT_HF_1D_corr_buyorder_volume_price", window=40),
        Dependency("ricequant_cn_eq_stock_valuation_1d_market_cap", window=40),
        Dependency("ricequant_cn_eq_stock_industry_sw1_firstindustrycode", window=40, sparse_ffill=True),
    )
    post_processing = ()

    def calc(self, data: Mapping[str, pd.DataFrame], *, data_meta: Any = None) -> pd.Series:
        _blocked("B报告的Level2聚合matrix尚未由用户专有环境交付")


class FactorFullfreqLfMt(_ArtifactPolicy, BaseFactor):
    factor_code = "HT_FULLFREQ_LF_MT"
    factor_name = "低频日周月多任务因子"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "日40/周20/月12共享GRU，多任务IC与相关性惩罚训练"
    origin = "research_replication"
    universe = "all_market"
    dependencies = (
        Dependency("ricequant_cn_eq_stock_quote_1d_open", window=252),
        Dependency("ricequant_cn_eq_stock_quote_1d_high", window=252),
        Dependency("ricequant_cn_eq_stock_quote_1d_low", window=252),
        Dependency("ricequant_cn_eq_stock_quote_1d_close", window=252),
        Dependency("ricequant_cn_eq_stock_vwap_1d_vwap", window=252),
        Dependency("ricequant_cn_eq_stock_quote_1d_volume", window=252),
        Dependency("ricequant_cn_eq_stock_quote_1d_total_turnover", window=252),
    )
    post_processing = ()

    def calc(self, data: Mapping[str, pd.DataFrame], *, data_meta: Any = None) -> pd.Series:
        current = _current_date(data)
        models = _exact_models(self.factor_code, ("multitask",), current, AB_SEEDS)
        inputs, columns = build_low_frequency_inputs(data)
        return _run_models(models, inputs, columns)


class FactorFullfreqFusion(_ArtifactPolicy, BaseFactor):
    factor_code = "HT_FULLFREQ_FUSION"
    factor_name = "全频段融合因子2.0"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "四个全频段叶子截面zscore后按1:1:1:3严格交集合成"
    origin = "research_replication"
    universe = "all_market"
    dependencies = (
        Dependency("HT_FULLFREQ_15M", window=1),
        Dependency("HT_FULLFREQ_30M", window=1),
        Dependency("HT_FULLFREQ_HF_DL", window=1),
        Dependency("HT_FULLFREQ_LF_MT", window=1),
    )
    post_processing = ()

    def calc(self, data: Mapping[str, pd.DataFrame], *, data_meta: Any = None) -> pd.Series:
        items = [
            data["HT_FULLFREQ_15M"].iloc[-1],
            data["HT_FULLFREQ_30M"].iloc[-1],
            data["HT_FULLFREQ_HF_DL"].iloc[-1],
            data["HT_FULLFREQ_LF_MT"].iloc[-1],
        ]
        return _strict_weighted_zscore(items, FULLFREQ_WEIGHTS)


class FactorChipLayer(_ArtifactPolicy, BaseFactor):
    factor_code = "HT_CHIP_LAYER"
    factor_name = "筹码龄分层端到端因子"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "四组筹码龄分布经32价格格CNN与两层GRU端到端预测"
    origin = "research_replication"
    universe = "csi_all"
    inject_universe = True
    dependencies = (
        Dependency("ricequant_cn_eq_stock_quote_1d_low", window=6000),
        Dependency("ricequant_cn_eq_stock_quote_1d_high", window=6000),
        Dependency("ricequant_cn_eq_stock_quote_1d_close", window=6000),
        Dependency("ricequant_cn_eq_stock_vwap_1d_vwap", window=6000),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=6000),
        Dependency("ricequant_cn_eq_stock_quote_1d_adj_factor", window=6000),
        Dependency(
            "ricequant_cn_eq_stock_quote_1d_suspended",
            window=6000,
            calendar_fill_value=0.0,
        ),
    )
    post_processing = ()

    def calc(self, data: Mapping[str, pd.DataFrame], *, data_meta: Any = None) -> pd.Series:
        del data, data_meta
        _blocked(
            f"{CHIP_EXACT_REBIN_BLOCKER} + {CHIP_INFERENCE_BLOCKER} + "
            f"{CHIP_GENESIS_BLOCKER}: the "
            "current reference builder loses physical tail location after "
            "32-bin projection, a production exact engine is not yet available, "
            "and 101+ state must start from a fixed observable genesis rather "
            "than a run-dependent 6000-row window; resolve all three before "
            "CP2/backtest"
        )


class FactorChipInvestor(_ArtifactPolicy, BaseFactor):
    factor_code = "HT_CHIP_INVESTOR"
    factor_name = "投资者类型分层端到端因子"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "四档投资者买卖流递推的独立CNN-GRU对照；数据源待用户选择"
    origin = "research_replication"
    universe = "csi_all"
    dependencies = (
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_buy_value_retail", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_sell_value_retail", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_buy_volume_retail", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_sell_volume_retail", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_buy_value_medium", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_sell_value_medium", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_buy_volume_medium", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_sell_volume_medium", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_buy_value_large", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_sell_value_large", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_buy_volume_large", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_sell_volume_large", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_buy_value_institution", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_sell_value_institution", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_buy_volume_institution", window=6000),
        Dependency("PENDING_INVESTOR_SOURCE_SELECTION_1D_sell_volume_institution", window=6000),
        Dependency("ricequant_cn_eq_stock_quote_1d_close", window=6000),
        Dependency("ricequant_cn_eq_stock_quote_1d_volume", window=6000),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=6000),
        Dependency("ricequant_cn_eq_stock_quote_1d_adj_factor", window=6000),
        Dependency(
            "ricequant_cn_eq_stock_quote_1d_suspended",
            window=6000,
            calendar_fill_value=0.0,
        ),
    )
    post_processing = ()

    def calc(self, data: Mapping[str, pd.DataFrame], *, data_meta: Any = None) -> pd.Series:
        _blocked("C投资者分层需用户选择Gild proxy或精确Level2数据版本")


class FactorChipDynamicFlow(_ArtifactPolicy, BaseFactor):
    factor_code = "HT_CHIP_DYNAMIC_FLOW"
    factor_name = "动态筹码流GRU因子"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "报告C图表13的20个动态筹码流特征输入独立GRU"
    origin = "research_replication"
    universe = "csi_all"
    dependencies = (
        Dependency("PENDING_HT_CHIP_DYNAMIC_THRESHOLD_CONTRACT", window=1),
        Dependency("ricequant_cn_eq_stock_quote_1d_low", window=6000),
        Dependency("ricequant_cn_eq_stock_quote_1d_high", window=6000),
        Dependency("ricequant_cn_eq_stock_quote_1d_close", window=6000),
        Dependency("ricequant_cn_eq_stock_vwap_1d_vwap", window=6000),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=6000),
        Dependency("ricequant_cn_eq_stock_quote_1d_adj_factor", window=6000),
        Dependency(
            "ricequant_cn_eq_stock_quote_1d_suspended",
            window=6000,
            calendar_fill_value=0.0,
        ),
    )
    post_processing = ()

    def calc(self, data: Mapping[str, pd.DataFrame], *, data_meta: Any = None) -> pd.Series:
        _blocked("C报告未披露主峰区域及低/近/高成本区间阈值")


class Factor(_ArtifactPolicy, BaseFactor):
    factor_code = "HT_FULLFREQ_CHIP"
    factor_name = "华泰全频段融合与筹码龄端到端合成因子"
    author = "panyue"
    version = VERSION
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "FullfreqFusion与ChipAge截面zscore后1:1严格交集的自研终端因子"
    origin = "self_built"
    universe = "csi_all"
    dependencies = (
        Dependency("HT_FULLFREQ_FUSION", window=1),
        Dependency("HT_CHIP_LAYER", window=1),
    )
    post_processing = ()

    def calc(self, data: Mapping[str, pd.DataFrame], *, data_meta: Any = None) -> pd.Series:
        return _strict_weighted_zscore(
            [data["HT_FULLFREQ_FUSION"].iloc[-1], data["HT_CHIP_LAYER"].iloc[-1]],
            (1.0, 1.0),
        )
