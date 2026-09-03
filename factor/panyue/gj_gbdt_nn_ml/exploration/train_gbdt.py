#!/usr/bin/env python3
"""train_gbdt.py — GBDT ensemble training for GJ_GBDT_NN_ML.

Trains 4 GBDT models (CatBoost, DEnsemble, LightGBM, XGBoost) × 2 labels (ExcRet, IR).
Saves checkpoints to exploration/checkpoints/gbdt/{model}_{label}.pkl.

Usage:
    .venv/bin/python3 factor/panyue/gj_gbdt_nn_ml/exploration/train_gbdt.py [--smoke]

P14: GBDT training is CPU-only, no ep resume needed. GPU dispatch not applicable.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from quant_core.data.matrix import MatrixAdapter

EXPLORATION_DIR = Path(__file__).parent
sys.path.insert(0, str(EXPLORATION_DIR))
from features import (
    build_alpha158,
    build_gjquant,
    build_features,
    impute_then_zscore,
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

GBDT_MODELS = ("catboost", "densemble", "lightgbm", "xgboost")
LABELS = ("excret", "ir")
LABEL_HORIZON = 20

TRAIN_START = "2005-01-01"
TRAIN_END = "2012-12-31"
VAL_START = "2013-01-01"
VAL_END = "2014-12-31"
TEST_START = "2015-01-01"
TEST_END = "2023-09-30"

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
UNIVERSE = "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member"


def load_panels(start: str, end: str) -> dict[str, pd.DataFrame]:
    adapter = MatrixAdapter()
    panels = {}
    for field in ALL_FIELDS + [BENCH_CLOSE, UNIVERSE]:
        df = adapter.get_matrix(field, warn_stale=False)
        if df is not None and not df.empty:
            idx = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in df.index]
            mask = [(d >= start and d <= end) for d in idx]
            panels[field] = df.loc[mask] if any(mask) else df
    return panels


def compute_labels(close: pd.DataFrame, bench: pd.DataFrame) -> dict[str, pd.Series]:
    rets = close.pct_change(LABEL_HORIZON)
    bench_rets = bench.pct_change(LABEL_HORIZON)
    exc_ret = rets - bench_rets

    daily_exc = close.pct_change() - bench.pct_change()
    rolling_std = daily_exc.rolling(LABEL_HORIZON).std()
    ir = exc_ret / rolling_std.replace(0, np.nan)

    return {"excret": exc_ret, "ir": ir}


def build_features_for_date(panels: dict, date_idx: int) -> pd.DataFrame:
    data = {}
    for field, df in panels.items():
        if field in (BENCH_CLOSE, UNIVERSE):
            continue
        data[field] = df.iloc[:date_idx + 1]
    return build_features(data)


def train_model(model_name: str, X_train, y_train, X_val, y_val):
    if model_name == "lightgbm":
        import lightgbm as lgb
        model = lgb.LGBMRegressor(
            n_estimators=500, max_depth=6, learning_rate=0.05,
            subsample=0.8, colsample_bytree=0.8, random_state=42,
            verbose=-1,
        )
        model.fit(X_train, y_train, eval_set=[(X_val, y_val)],
                  callbacks=[lgb.early_stopping(50)])
    elif model_name == "xgboost":
        import xgboost as xgb
        model = xgb.XGBRegressor(
            n_estimators=500, max_depth=6, learning_rate=0.05,
            subsample=0.8, colsample_bytree=0.8, random_state=42,
        )
        model.fit(X_train, y_train, eval_set=[(X_val, y_val)], verbose=False)
    elif model_name == "catboost":
        from catboost import CatBoostRegressor
        model = CatBoostRegressor(
            iterations=500, depth=6, learning_rate=0.05,
            random_seed=42, verbose=0,
        )
        model.fit(X_train, y_train, eval_set=(X_val, y_val), early_stopping_rounds=50)
    elif model_name == "densemble":
        from sklearn.ensemble import GradientBoostingRegressor
        model = GradientBoostingRegressor(
            n_estimators=200, max_depth=4, learning_rate=0.05,
            subsample=0.8, random_state=42,
        )
        model.fit(X_train, y_train)
    else:
        raise ValueError(f"Unknown model: {model_name}")
    return model


def main():
    parser = argparse.ArgumentParser(description="Train GBDT ensemble")
    parser.add_argument("--smoke", action="store_true", help="Smoke mode: few dates")
    args = parser.parse_args()

    import joblib

    ckpt_dir = EXPLORATION_DIR / "checkpoints" / "gbdt"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    print("Loading panels...")
    panels = load_panels(TRAIN_START, TEST_END)

    close = panels[CLOSE]
    bench = panels.get(BENCH_CLOSE, panels[CLOSE])
    dates = close.index

    train_mask = (dates >= pd.Timestamp(TRAIN_START)) & (dates <= pd.Timestamp(TRAIN_END))
    val_mask = (dates >= pd.Timestamp(VAL_START)) & (dates <= pd.Timestamp(VAL_END))
    test_mask = (dates >= pd.Timestamp(TEST_START)) & (dates <= pd.Timestamp(TEST_END))

    train_dates = dates[train_mask]
    val_dates = dates[val_mask]
    test_dates = dates[test_mask]

    if args.smoke:
        train_dates = train_dates[:60]
        val_dates = val_dates[:20]
        test_dates = test_dates[:5]

    print(f"Train: {len(train_dates)} dates, Val: {len(val_dates)} dates, Test: {len(test_dates)} dates")

    print("Computing labels...")
    labels = compute_labels(close, bench)

    print("Building features...")
    all_dates = list(train_dates) + list(val_dates) + list(test_dates)
    feature_list = []
    label_list = {label: [] for label in LABELS}

    for date in all_dates:
        date_pos = dates.get_loc(date)
        try:
            feats = build_features_for_date(panels, date_pos)
            if feats.empty or feats.shape[0] < 10:
                continue
            feats = impute_then_zscore(feats).fillna(0)
            feature_list.append((date, feats))

            for label_name in LABELS:
                if date in labels[label_name].index:
                    y = labels[label_name].loc[date]
                    y = y.reindex(feats.index)
                    label_list[label_name].append((date, y))
        except Exception as e:
            print(f"  Skip {date}: {e}")
            continue

    if len(feature_list) < 10:
        print("Not enough data for training")
        return

    train_cutoff = len(train_dates)
    val_cutoff = train_cutoff + len(val_dates)

    X_train = pd.concat([f for _, f in feature_list[:train_cutoff]])
    X_val = pd.concat([f for _, f in feature_list[train_cutoff:val_cutoff]])
    X_test = pd.concat([f for _, f in feature_list[val_cutoff:]])

    print(f"Features: {X_train.shape[1]} columns, {len(X_train)} train rows, {len(X_val)} val rows")

    for label_name in LABELS:
        y_data = label_list[label_name]
        y_train = pd.concat([y for _, y in y_data[:train_cutoff] if len(y) > 0])
        y_val = pd.concat([y for _, y in y_data[train_cutoff:val_cutoff] if len(y) > 0])

        y_train = y_train.dropna()
        y_val = y_val.dropna()
        X_train_aligned = X_train.loc[y_train.index]
        X_val_aligned = X_val.loc[y_val.index]

        for model_name in GBDT_MODELS:
            print(f"Training {model_name}_{label_name}...")
            try:
                model = train_model(model_name, X_train_aligned.values, y_train.values,
                                    X_val_aligned.values, y_val.values)
                ckpt_path = ckpt_dir / f"{model_name}_{label_name}.pkl"
                joblib.dump(model, ckpt_path)
                print(f"  Saved: {ckpt_path}")
            except Exception as e:
                print(f"  FAILED: {e}")

    print("GBDT training complete.")


if __name__ == "__main__":
    main()
