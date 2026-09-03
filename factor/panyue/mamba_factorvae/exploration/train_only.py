"""
Standalone training script — walk-forward train all years, save checkpoints only.
Bypasses FactorRunner; loads data once, iterates years directly.
Usage:
    python train_only.py [--dataset daily] [--years 2018-2019] [--seeds 0-5] [--seq-len 60]
"""
from __future__ import annotations

import argparse
import os
import sys
import time

os.environ.setdefault("MFVAE_PHASE", "train_only")
os.environ.setdefault("PYTHONUNBUFFERED", "1")


def _parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--dataset", default="daily", choices=["daily", "weekly", "intraday"])
    p.add_argument("--years", default="2018-2025", help="e.g. 2018-2019 or 2020")
    p.add_argument("--seeds", default=None, help="e.g. 0-5 or 0,1,2")
    p.add_argument("--seq-len", type=int, default=None, help="override SEQ_LEN (default: 30)")
    p.add_argument("--tag", default=None, help="experiment tag for ckpt isolation")
    return p.parse_args()


def main():
    args = _parse_args()

    if args.seq_len:
        os.environ["MFVAE_SEQ_LEN"] = str(args.seq_len)

    import numpy as np
    import pandas as pd
    import torch

    _AQH_ROOT = os.environ.get("AQH_ROOT", os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")))
    sys.path.insert(0, _AQH_ROOT)

    import importlib.util
    _FACTOR_PY = os.path.join(os.path.dirname(__file__), "factor.py")
    _spec = importlib.util.spec_from_file_location("_mfvae_factor", _FACTOR_PY)
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)

    _build_daily_features = _mod._build_daily_features
    _build_weekly_features = _mod._build_weekly_features
    _build_intraday_features = _mod._build_intraday_features
    _stack_panel = _mod._stack_panel
    _fit_scaler = _mod._fit_scaler
    _apply_scaler = _mod._apply_scaler
    _train_window_indices = _mod._train_window_indices
    _train_one_seed = _mod._train_one_seed
    _save_ckpt = _mod._save_ckpt
    _load_all_seed_ckpts = _mod._load_all_seed_ckpts
    _ckpt_path = _mod._ckpt_path
    _log = _mod._log

    SEQ_LEN = _mod.SEQ_LEN
    TRAIN_START_YEAR = _mod.TRAIN_START_YEAR
    R_COLD = _mod.R_COLD
    DEVICE = _mod.DEVICE
    CHECKPOINT_DIR = _mod.CHECKPOINT_DIR
    ACTIVE_SEEDS = _mod.ACTIVE_SEEDS

    BUILD_FN = {
        "daily": (_build_daily_features,
                  [_mod.OPEN, _mod.HIGH, _mod.LOW, _mod.CLOSE, _mod.VOLUME,
                   _mod.VWAP, _mod.TURNOVER, _mod.ADJ, _mod.MARKET_CAP, _mod.AMOUNT]),
        "weekly": (_build_weekly_features,
                   [_mod.OPEN, _mod.HIGH, _mod.LOW, _mod.CLOSE, _mod.VOLUME,
                    _mod.VWAP, _mod.TURNOVER, _mod.ADJ, _mod.MARKET_CAP, _mod.AMOUNT]),
        "intraday": (_build_intraday_features,
                     list(_mod._INTRADAY_FIELDS) + [_mod.CLOSE, _mod.ADJ]),
    }

    # --- resolve args ---
    tag = args.tag or (f"seq{args.seq_len}" if args.seq_len else "")

    if "-" in args.years and not args.years.startswith("-"):
        ys, ye = args.years.split("-", 1)
        year_start, year_end = int(ys), int(ye)
    else:
        year_start = year_end = int(args.years)

    if args.seeds:
        if "," in args.seeds:
            seeds = [int(x) for x in args.seeds.split(",")]
        elif "-" in args.seeds:
            a, b = args.seeds.split("-", 1)
            seeds = list(range(int(a), int(b)))
        else:
            seeds = [int(args.seeds)]
    else:
        seeds = list(ACTIVE_SEEDS)

    # --- load data ---
    base_dataset = args.dataset
    build_fn, fields = BUILD_FN[base_dataset]
    ckpt_dataset = f"{base_dataset}_{tag}" if tag else base_dataset

    _log(f"=== train_only: {ckpt_dataset} years={year_start}-{year_end} "
         f"seeds={seeds} SEQ_LEN={SEQ_LEN} device={DEVICE} ===")

    from quant_core.data.adapter import MatrixAdapter
    adapter = MatrixAdapter()

    t0 = time.time()
    data = {}
    for name in fields:
        _log(f"loading {name}")
        df = adapter.get_matrix(name)
        if isinstance(df.index, pd.MultiIndex):
            df = df.droplevel(0)
            df = df[~df.index.duplicated(keep="last")]
        df.index = pd.to_datetime(df.index)
        data[name] = df.sort_index()
        _log(f"  shape={df.shape}")
    _log(f"matrices loaded in {time.time() - t0:.1f}s")

    frames, close_adj, symbols = build_fn(data)
    if frames is None:
        _log("ERROR: build_fn returned None")
        return
    _log(f"features built: {len(frames)} dims, {len(symbols)} symbols")

    raw_panel, dates = _stack_panel(frames, symbols)
    _log(f"panel: {raw_panel.shape}, dates: {len(dates)} "
         f"({dates[0].date()} → {dates[-1].date()})")

    scaler = _fit_scaler(raw_panel, dates)
    scaled = _apply_scaler(raw_panel, scaler)
    _log(f"scaler fitted + applied, total load time {time.time() - t0:.1f}s")

    input_dim = raw_panel.shape[-1]

    # --- train loop ---
    for year in range(year_start, year_end + 1):
        yt0 = time.time()
        _log(f"\n--- year={year} ---")

        all_done = all(_ckpt_path(ckpt_dataset, year, s).exists() for s in seeds)
        if all_done:
            _log(f"  all seeds already done, skip")
            continue

        train_idxs, val_idxs = _train_window_indices(dates, year, SEQ_LEN)
        if not train_idxs:
            _log(f"  train window empty, skip")
            continue
        _log(f"  train={len(train_idxs)} val={len(val_idxs)}")

        prev_ckpts = _load_all_seed_ckpts(ckpt_dataset, year - 1, input_dim)
        prev_map = {s: m for s, m, _, _ in prev_ckpts}
        cold_restart = ((year - TRAIN_START_YEAR) % R_COLD == 0)
        if cold_restart:
            _log(f"  cold restart (R_COLD={R_COLD})")

        for seed in seeds:
            if _ckpt_path(ckpt_dataset, year, seed).exists():
                _log(f"  seed={seed} already done")
                continue
            prev_m = prev_map.get(seed)
            model, meta = _train_one_seed(
                seed, ckpt_dataset, year, scaled, dates, close_adj, symbols,
                train_idxs, val_idxs, prev_model=prev_m, cold_restart=cold_restart,
            )
            _save_ckpt(model, ckpt_dataset, year, seed, input_dim, meta, scaler)
            vic = meta.get("best_val_ic", float("nan"))
            ep = meta.get("epochs_ran", "?")
            _log(f"  seed={seed} done: val_ic={vic:.4f} epochs={ep}")
            del model
            torch.cuda.empty_cache()

        _log(f"  year={year} elapsed {time.time() - yt0:.1f}s")

    _log(f"\n=== all done, total {time.time() - t0:.1f}s ===")
    ckpt_dir = CHECKPOINT_DIR / ckpt_dataset
    n = len(list(ckpt_dir.glob("year_*.pt"))) if ckpt_dir.exists() else 0
    _log(f"checkpoints in {ckpt_dir}: {n} files")


if __name__ == "__main__":
    main()
