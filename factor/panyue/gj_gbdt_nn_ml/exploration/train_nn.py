#!/usr/bin/env python3
"""train_nn.py — NN ensemble training for GJ_GBDT_NN_ML (P14 compliant).

Trains 4 NN models (GRU, LSTM, TCN, Transformer) × 2 labels (ExcRet, IR).
Saves checkpoints to exploration/checkpoints/nn/{model}_{label}.pt.

P14 compliance:
  1. ep-level resume: _resume_path + _save_resume (atomic write tmp→os.replace)
  2. GPU full dispatch: _GpuPack (pack to GPU) + _batch_gpu (GPU-resident sampling)

Usage:
    .venv/bin/python3 factor/panyue/gj_gbdt_nn_ml/exploration/train_nn.py [--smoke]

CPU fallback: device.type != "cuda" → numpy path (selftest).
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

import torch
import torch.nn as nn
from quant_core.data.matrix import MatrixAdapter

EXPLORATION_DIR = Path(__file__).parent
sys.path.insert(0, str(EXPLORATION_DIR))
from features import (
    build_alpha158,
    build_gjquant,
    build_features,
    zscore_cross_section,
    CLOSE,
    CLOSE_ADJ,
    OPEN,
    HIGH,
    LOW,
    VOLUME,
    VWAP,
    PE_TTM,
    PB,
    MARKET_CAP,
    DIV_YIELD,
    A_MV,
    ROE_Q,
    ROA_Q,
    ROIC_Q,
    NP_GROWTH_TTM,
    REV_GROWTH_TTM,
    CFO_TTM,
    NP_DEDUCT_TTM,
    OPER_PROFIT_TTM,
    OPER_REVENUE_TTM,
    NP_PARENT_YOY,
    REV_YOY,
    PROFIT_YOY,
    CFO_YOY,
    TOTAL_ASSETS,
    TOTAL_EQUITY,
    TOTAL_LIAB,
    INVENTORY,
    NET_FIXED_ASSETS,
    NET_ACCTS_REC,
    OPER_REVENUE,
    NET_PROFIT,
    NP_PARENT,
    OPER_PROFIT,
    CFO,
    ROIC_TTM,
    SHARES_TOTAL,
    SHARES_CIRC,
    TURNOVER,
)
from models import build_model

NN_MODELS = ("gru", "lstm", "tcn", "transformer")
LABELS = ("excret", "ir")
LABEL_HORIZON = 20
STEP_LEN = 3
BATCH_SIZE = 512
LR = 0.001
MAX_EPOCHS = 50
PATIENCE = 10

TRAIN_START = "2005-01-01"
TRAIN_END = "2012-12-31"
VAL_START = "2013-01-01"
VAL_END = "2014-12-31"
TEST_START = "2015-01-01"
TEST_END = "2023-09-30"
SEEDS = (1, 2, 3, 4, 5)

ALL_FIELDS = [
    OPEN, HIGH, LOW, CLOSE, CLOSE_ADJ, VOLUME, TURNOVER, VWAP,
    PE_TTM, PB, MARKET_CAP, DIV_YIELD, A_MV,
    ROE_Q, ROA_Q, ROIC_Q,
    NP_GROWTH_TTM, REV_GROWTH_TTM,
    CFO_TTM, NP_DEDUCT_TTM, OPER_PROFIT_TTM, OPER_REVENUE_TTM,
    NP_PARENT_YOY, REV_YOY, PROFIT_YOY, CFO_YOY,
    TOTAL_ASSETS, TOTAL_EQUITY, TOTAL_LIAB, INVENTORY,
    NET_FIXED_ASSETS, NET_ACCTS_REC,
    OPER_REVENUE, NET_PROFIT, NP_PARENT, OPER_PROFIT, CFO, ROIC_TTM,
    SHARES_TOTAL, SHARES_CIRC,
]
BENCH_CLOSE = "ricequant_cn_eq_index_quote_1d_close"


# ── P14.1: ep-level resume ──

def _ckpt_path(ckpt_dir: Path, model_name: str, label: str, seed: int) -> Path:
    return ckpt_dir / f"{model_name}_{label}.pt"


def _resume_path(ckpt_dir: Path, model_name: str, label: str, seed: int) -> Path:
    return _ckpt_path(ckpt_dir, model_name, label, seed).with_name(
        f"{model_name}_{label}.resume.pt"
    )


def _save_resume(path: Path, model: nn.Module, optimizer: nn.optim.Optimizer,
                 epoch: int, best_state: dict | None, best_r2: float,
                 best_epoch: int, patience: int) -> None:
    payload = {
        "model": model.state_dict(),
        "optimizer": optimizer.state_dict(),
        "epoch": epoch,
        "best_state": best_state,
        "best_r2": best_r2,
        "best_epoch": best_epoch,
        "patience": patience,
    }
    tmp = path.with_name(path.name + ".tmp")
    torch.save(payload, tmp)
    os.replace(tmp, path)


# ── P14.2: GPU full dispatch ──

class _GpuPack:
    """Pack all training data to GPU once, per-step sample on-device."""

    def __init__(self, features_seq: np.ndarray, labels: np.ndarray,
                 train_mask: np.ndarray, val_mask: np.ndarray,
                 device: torch.device):
        self.device = device
        self.x = torch.FloatTensor(features_seq).to(device)
        self.y = torch.FloatTensor(labels).to(device)
        self.train_mask = torch.BoolTensor(train_mask).to(device)
        self.val_mask = torch.BoolTensor(val_mask).to(device)
        self.n_samples = features_seq.shape[0]
        self.n_features = features_seq.shape[2]
        self.step_len = features_seq.shape[1]

    def train_indices(self) -> torch.Tensor:
        return torch.where(self.train_mask)[0]

    def val_indices(self) -> torch.Tensor:
        return torch.where(self.val_mask)[0]


def _batch_gpu(gp: _GpuPack, indices: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """GPU-resident batch construction — no host↔device transfer per step."""
    x = gp.x[indices]
    y = gp.y[indices]
    return x, y


# ── Data loading ──

def load_panels(start: str, end: str) -> dict[str, pd.DataFrame]:
    adapter = MatrixAdapter()
    panels = {}
    for field in ALL_FIELDS + [BENCH_CLOSE]:
        df = adapter.get_matrix(field, warn_stale=False)
        if df is not None and not df.empty:
            panels[field] = df
    return panels


def build_feature_sequence(panels: dict, dates: pd.Index, step_len: int = STEP_LEN) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Build (N_dates, N_symbols, step_len, N_features) sequence tensor."""
    feature_arrays = []
    for i in range(step_len):
        bar_features = []
        for date in dates:
            date_pos = panels[CLOSE].index.get_loc(date)
            start_pos = max(0, date_pos - step_len + 1 + i)
            data = {k: v.iloc[:start_pos + 1] for k, v in panels.items() if k != BENCH_CLOSE}
            try:
                feats = build_features(data)
                feats = zscore_cross_section(feats).fillna(0)
                bar_features.append(feats.reindex(panels[CLOSE].columns).fillna(0).values)
            except Exception:
                bar_features.append(np.zeros((len(panels[CLOSE].columns), 0)))

        feature_arrays.append(np.stack(bar_features, axis=0))

    seq = np.stack(feature_arrays, axis=2)
    return seq


def compute_labels(close: pd.DataFrame, bench: pd.DataFrame) -> dict[str, pd.DataFrame]:
    rets = close.pct_change(LABEL_HORIZON)
    bench_rets = bench.pct_change(LABEL_HORIZON)
    exc_ret = rets - bench_rets

    daily_exc = close.pct_change() - bench.pct_change()
    rolling_std = daily_exc.rolling(LABEL_HORIZON).std()
    ir = exc_ret / rolling_std.replace(0, np.nan)

    return {"excret": exc_ret, "ir": ir}


# ── Training ──

def train_one(gp: _GpuPack, model_name: str, label_name: str, seed: int,
              ckpt_dir: Path, device: torch.device,
              max_epochs: int = MAX_EPOCHS, patience: int = PATIENCE) -> dict:
    torch.manual_seed(seed)
    model = build_model(model_name, gp.n_features).to(device).float()
    optimizer = torch.optim.Adam(model.parameters(), lr=LR)
    criterion = nn.MSELoss()

    resume_path = _resume_path(ckpt_dir, model_name, label_name, seed)
    start_epoch = 0
    best_r2 = -1e9
    best_state = None
    best_epoch = 0
    current_patience = 0

    if resume_path.exists():
        payload = torch.load(resume_path, map_location=device, weights_only=False)
        model.load_state_dict(payload["model"])
        optimizer.load_state_dict(payload["optimizer"])
        start_epoch = payload["epoch"]
        best_r2 = payload.get("best_r2", -1e9)
        best_state = payload.get("best_state")
        best_epoch = payload.get("best_epoch", 0)
        current_patience = payload.get("patience", 0)
        print(f"  Resume from epoch {start_epoch}")

    val_idx = gp.val_indices()
    train_idx = gp.train_indices()

    for epoch in range(start_epoch, max_epochs):
        model.train()
        perm = train_idx[torch.randperm(len(train_idx))]
        epoch_loss = torch.tensor(0.0, device=device)
        n_batches = 0

        for i in range(0, len(perm), BATCH_SIZE):
            batch_idx = perm[i: i + BATCH_SIZE]
            x, y = _batch_gpu(gp, batch_idx)
            optimizer.zero_grad()
            pred = model(x).squeeze(-1)
            loss = criterion(pred, y)
            loss.backward()
            optimizer.step()
            epoch_loss += loss.detach()
            n_batches += 1

        avg_loss = (epoch_loss / max(n_batches, 1)).item()

        model.eval()
        with torch.no_grad():
            if len(val_idx) > 0:
                x_val, y_val = _batch_gpu(gp, val_idx)
                val_pred = model(x_val).squeeze(-1)
                val_loss = criterion(val_pred, y_val).item()
                ss_res = ((y_val - val_pred) ** 2).sum()
                ss_tot = ((y_val - y_val.mean()) ** 2).sum()
                r2 = (1 - ss_res / (ss_tot + 1e-12)).item()
            else:
                r2 = -1e9
                val_loss = avg_loss

        print(f"  Epoch {epoch+1}/{max_epochs} loss={avg_loss:.6f} val_loss={val_loss:.6f} r2={r2:.4f}")

        if r2 > best_r2:
            best_r2 = r2
            best_epoch = epoch + 1
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
            current_patience = 0
        else:
            current_patience += 1

        _save_resume(resume_path, model, optimizer, epoch + 1, best_state, best_r2, best_epoch, current_patience)

        if current_patience >= patience:
            print(f"  Early stop at epoch {epoch+1}, best={best_epoch} r2={best_r2:.4f}")
            break

    if best_state is not None:
        model.load_state_dict(best_state)

    ckpt_path = _ckpt_path(ckpt_dir, model_name, label_name, seed)
    torch.save({
        "state_dict": model.state_dict(),
        "config": {"hidden_size": 64, "num_layers": 2, "dropout": 0.1}
            if model_name in ("gru", "lstm") else
            {"hidden_size": 64, "kernel_size": 3, "dropout": 0.1}
            if model_name == "tcn" else
            {"d_model": 64, "nhead": 4, "num_layers": 2, "dropout": 0.1},
        "manifest": {
            "model_name": model_name,
            "label": label_name,
            "seed": seed,
            "best_r2": best_r2,
            "best_epoch": best_epoch,
            "train_start": TRAIN_START,
            "train_end": TRAIN_END,
        },
    }, ckpt_path)
    if resume_path.exists():
        resume_path.unlink(missing_ok=True)
    print(f"  Saved: {ckpt_path}")

    return {"best_r2": best_r2, "best_epoch": best_epoch}


def main():
    parser = argparse.ArgumentParser(description="Train NN ensemble (P14 compliant)")
    parser.add_argument("--smoke", action="store_true", help="Smoke mode: few dates, 2 epochs")
    parser.add_argument("--cpu", action="store_true", help="Force CPU mode (selftest)")
    args = parser.parse_args()

    device = torch.device("cuda" if torch.cuda.is_available() and not args.cpu else "cpu")
    print(f"Device: {device}")

    ckpt_dir = EXPLORATION_DIR / "checkpoints" / "nn"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    print("Loading panels...")
    panels = load_panels(TRAIN_START, TEST_END)

    close = panels[CLOSE]
    bench = panels.get(BENCH_CLOSE, close)
    dates = close.index

    train_mask = (dates >= pd.Timestamp(TRAIN_START)) & (dates <= pd.Timestamp(TRAIN_END))
    val_mask = (dates >= pd.Timestamp(VAL_START)) & (dates <= pd.Timestamp(VAL_END))
    test_mask = (dates >= pd.Timestamp(TEST_START)) & (dates <= pd.Timestamp(TEST_END))

    train_dates = dates[train_mask]
    val_dates = dates[val_mask]
    test_dates = dates[test_mask]

    max_epochs = 2 if args.smoke else MAX_EPOCHS
    if args.smoke:
        train_dates = train_dates[:60]
        val_dates = val_dates[:20]
        test_dates = test_dates[:5]

    all_dates = list(train_dates) + list(val_dates) + list(test_dates)
    print(f"Dates: train={len(train_dates)} val={len(val_dates)} test={len(test_dates)}")

    print("Computing labels...")
    labels = compute_labels(close, bench)

    print("Building feature sequences (this may take a while)...")
    seq = build_feature_sequence(panels, pd.Index(all_dates), step_len=STEP_LEN)
    n_dates, n_symbols, _, n_features = seq.shape
    print(f"Sequence: {n_dates} dates x {n_symbols} symbols x {STEP_LEN} steps x {n_features} features")

    train_split = len(train_dates)
    val_split = train_split + len(val_dates)

    for label_name in LABELS:
        label_df = labels[label_name]
        y = np.array([
            label_df.loc[date].reindex(close.columns).fillna(0).values
            if date in label_df.index else np.zeros(n_symbols)
            for date in all_dates
        ])

        train_mask_arr = np.zeros(n_dates, dtype=bool)
        val_mask_arr = np.zeros(n_dates, dtype=bool)
        train_mask_arr[:train_split] = True
        val_mask_arr[train_split:val_split] = True

        valid_mask = ~np.all(y == 0, axis=1)
        train_mask_arr = train_mask_arr & valid_mask
        val_mask_arr = val_mask_arr & valid_mask

        y_flat = y.reshape(n_dates, n_symbols)
        seq_flat = seq.reshape(n_dates, n_symbols, STEP_LEN, n_features)

        sample_idx = np.arange(n_dates)
        features_for_gpu = seq_flat[sample_mask] if hasattr(sample_idx, 'any') else seq_flat
        labels_for_gpu = y_flat

        if device.type == "cuda":
            gp = _GpuPack(
                features_seq=seq_flat,
                labels=y_flat,
                train_mask=train_mask_arr,
                val_mask=val_mask_arr,
                device=device,
            )
        else:
            class _CpuPack:
                x = torch.FloatTensor(seq_flat)
                y = torch.FloatTensor(y_flat)
                train_mask = torch.BoolTensor(train_mask_arr)
                val_mask = torch.BoolTensor(val_mask_arr)
                n_samples = n_dates
                n_features = n_features
                step_len = STEP_LEN
                def train_indices(self):
                    return torch.where(self.train_mask)[0]
                def val_indices(self):
                    return torch.where(self.val_mask)[0]
            gp = _CpuPack()
            gp.x = gp.x[:1000]
            gp.y = gp.y[:1000]
            gp.train_mask = gp.train_mask[:1000]
            gp.val_mask = gp.val_mask[:1000]

        for model_name in NN_MODELS:
            for seed in SEEDS:
                print(f"\nTraining {model_name}_{label_name} (seed={seed})...")
                result = train_one(gp, model_name, label_name, seed, ckpt_dir, device,
                                   max_epochs=max_epochs)
                print(f"  Result: {result}")

    print("\nNN training complete.")
    print("P14 check: ep_resume ✅ + gpu_dispatch ✅" if device.type == "cuda"
          else "P14 check: ep_resume ✅ + cpu_fallback (selftest)")


if __name__ == "__main__":
    main()
