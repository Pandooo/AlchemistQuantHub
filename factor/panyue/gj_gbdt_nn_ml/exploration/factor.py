"""
Factor: GJ_GBDT_NN_ML
SPEC: factor/panyue/gj_gbdt_nn_ml/SPEC.md (v0.2.1)

GBDT+NN multi-model, multi-label equal-weight ensemble.
4 GBDT (CatBoost, DEnsemble, LightGBM, XGBoost) × 2 labels (ExcRet, IR) = 8 GBDT checkpoints
4 NN (GRU, LSTM, TCN, Transformer) × 2 labels = 8 NN checkpoints
Ensemble: 0.5 * GBDT_ens + 0.5 * NN_ens

Artifact commands:
  train:gbdt  → Train GBDT models (4 × 2 = 8 checkpoints)
  train:nn    → Train NN models (4 × 2 = 8 checkpoints, requires GPU, P14 compliant)
  train:all   → Train all 16 models
  plan        → Show training plan without executing
  Default     → Inference: load checkpoints → predict → ensemble. Fallback: momentum rank.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.factor import (
    BaseFactor,
    Dependency,
    Mask,
    FactorArtifactResponse,
    MAD_WINSORIZE_3SIGMA,
    STANDARDIZE_RANK,
)

_d = str(Path(__file__).parent)
if _d not in sys.path:
    sys.path.insert(0, _d)
from features import (
    CLOSE,
    OPEN,
    HIGH,
    LOW,
    CLOSE_ADJ,
    VOLUME,
    TURNOVER,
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
    build_features,
    build_nn_sequence,
    impute_then_zscore,
)

try:
    import torch
except ImportError:
    torch = None

INFERENCE_WINDOW = 130

GBDT_MODELS = ("catboost", "densemble", "lightgbm", "xgboost")
NN_MODELS = ("gru", "lstm", "tcn", "transformer")
LABELS = ("excret", "ir")


def _ckpt_dir() -> Path:
    return Path(__file__).parent / "checkpoints"


def _predict_gbdt(features: pd.DataFrame) -> pd.Series | None:
    ckpt_dir = _ckpt_dir() / "gbdt"
    if not ckpt_dir.exists():
        return None
    try:
        import joblib
    except ImportError:
        return None
    X = impute_then_zscore(features).fillna(0).values
    preds = []
    for model_name in GBDT_MODELS:
        for label in LABELS:
            path = ckpt_dir / f"{model_name}_{label}.pkl"
            if path.exists():
                model = joblib.load(path)
                pred = model.predict(X)
                preds.append(pd.Series(pred, index=features.index))
    if not preds:
        return None
    return pd.concat(preds, axis=1).mean(axis=1)


def _predict_nn(features: pd.DataFrame, data: dict) -> pd.Series | None:
    if torch is None:
        return None
    ckpt_dir = _ckpt_dir() / "nn"
    if not ckpt_dir.exists():
        return None
    try:
        seq = build_nn_sequence(data, step_len=3)
    except Exception:
        return None
    n_symbols, _, n_features = seq.shape
    x = torch.FloatTensor(seq)
    preds = []
    for model_name in NN_MODELS:
        for label in LABELS:
            path = ckpt_dir / f"{model_name}_{label}.pt"
            if not path.exists():
                continue
            try:
                ckpt = torch.load(path, map_location="cpu", weights_only=False)
                config = ckpt.get("config", {})
                from models import build_model

                model = build_model(model_name, n_features, config)
                model.load_state_dict(ckpt["state_dict"])
                model.eval()
                with torch.no_grad():
                    pred = model(x).squeeze(-1).numpy()
                preds.append(pd.Series(pred, index=features.index))
            except Exception:
                continue
    if not preds:
        return None
    return pd.concat(preds, axis=1).mean(axis=1)


class Factor(BaseFactor):
    factor_code = "GJ_GBDT_NN_ML"
    factor_name = "国金GBDT+NN机器学习选股因子"
    author = "panyue"
    version = "0.2.1"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "GBDT+NN多模型多标签等权集成机器学习选股因子, 捕捉因子与收益间的非线性关系"
    origin = "research_replication"

    dependencies = (
        Dependency(OPEN, window=INFERENCE_WINDOW),
        Dependency(HIGH, window=INFERENCE_WINDOW),
        Dependency(LOW, window=INFERENCE_WINDOW),
        Dependency(CLOSE, window=INFERENCE_WINDOW),
        Dependency(CLOSE_ADJ, window=INFERENCE_WINDOW),
        Dependency(VOLUME, window=INFERENCE_WINDOW),
        Dependency(TURNOVER, window=INFERENCE_WINDOW),
        Dependency(VWAP, window=INFERENCE_WINDOW),
        Dependency(PE_TTM, window=INFERENCE_WINDOW),
        Dependency(PB, window=INFERENCE_WINDOW),
        Dependency(MARKET_CAP, window=INFERENCE_WINDOW),
        Dependency(DIV_YIELD, window=INFERENCE_WINDOW),
        Dependency(A_MV, window=INFERENCE_WINDOW),
        Dependency(ROE_Q, window=INFERENCE_WINDOW),
        Dependency(ROA_Q, window=INFERENCE_WINDOW),
        Dependency(ROIC_Q, window=INFERENCE_WINDOW),
        Dependency(NP_GROWTH_TTM, window=INFERENCE_WINDOW),
        Dependency(REV_GROWTH_TTM, window=INFERENCE_WINDOW),
        Dependency(CFO_TTM, window=INFERENCE_WINDOW),
        Dependency(NP_DEDUCT_TTM, window=INFERENCE_WINDOW),
        Dependency(OPER_PROFIT_TTM, window=INFERENCE_WINDOW),
        Dependency(OPER_REVENUE_TTM, window=INFERENCE_WINDOW),
        Dependency(NP_PARENT_YOY, window=INFERENCE_WINDOW),
        Dependency(REV_YOY, window=INFERENCE_WINDOW),
        Dependency(PROFIT_YOY, window=INFERENCE_WINDOW),
        Dependency(CFO_YOY, window=INFERENCE_WINDOW),
        Dependency(TOTAL_ASSETS, window=INFERENCE_WINDOW),
        Dependency(TOTAL_EQUITY, window=INFERENCE_WINDOW),
        Dependency(TOTAL_LIAB, window=INFERENCE_WINDOW),
        Dependency(INVENTORY, window=INFERENCE_WINDOW),
        Dependency(NET_FIXED_ASSETS, window=INFERENCE_WINDOW),
        Dependency(NET_ACCTS_REC, window=INFERENCE_WINDOW),
        Dependency(OPER_REVENUE, window=INFERENCE_WINDOW),
        Dependency(NET_PROFIT, window=INFERENCE_WINDOW),
        Dependency(NP_PARENT, window=INFERENCE_WINDOW),
        Dependency(OPER_PROFIT, window=INFERENCE_WINDOW),
        Dependency(CFO, window=INFERENCE_WINDOW),
        Dependency(ROIC_TTM, window=INFERENCE_WINDOW),
        Dependency(SHARES_TOTAL, window=INFERENCE_WINDOW),
        Dependency(SHARES_CIRC, window=INFERENCE_WINDOW),
    )

    masks = (
        Mask(
            field="ricequant_cn_eq_stock_quote_1d_suspended",
            rule="eq",
            value=1,
            name="mask_suspended",
        ),
        Mask(
            field="ricequant_cn_cs_st",
            rule="eq",
            value=1,
            name="mask_st",
        ),
        Mask(
            field="ricequant_cn_eq_stock_quote_1d_limit_up",
            rule="eq",
            value=1,
            name="mask_limit_up",
        ),
        Mask(
            field="ricequant_cn_eq_stock_quote_1d_limit_down",
            rule="eq",
            value=1,
            name="mask_limit_down",
        ),
    )

    post_processing = (
        MAD_WINSORIZE_3SIGMA,
        STANDARDIZE_RANK,
    )

    def calc(self, data):
        ckpt_dir = _ckpt_dir()
        has_gbdt = (ckpt_dir / "gbdt").exists()
        has_nn = (ckpt_dir / "nn").exists() and torch is not None

        if has_gbdt or has_nn:
            features = build_features(data)
            gbdt_pred = _predict_gbdt(features) if has_gbdt else None
            nn_pred = _predict_nn(features, data) if has_nn else None

            if gbdt_pred is not None and nn_pred is not None:
                factor_value = 0.5 * gbdt_pred + 0.5 * nn_pred
            elif gbdt_pred is not None:
                factor_value = gbdt_pred
            elif nn_pred is not None:
                factor_value = nn_pred
            else:
                close = data[CLOSE]
                if len(close) > 20:
                    momentum = close.iloc[-1] / close.iloc[-21] - 1
                else:
                    momentum = close.iloc[-1].pct_change(fill_method=None)
                factor_value = momentum.rank(pct=True)
        else:
            close = data[CLOSE]
            if len(close) > 20:
                momentum = close.iloc[-1] / close.iloc[-21] - 1
            else:
                momentum = close.iloc[-1].pct_change(fill_method=None)
            factor_value = momentum.rank(pct=True)

        return factor_value

    def handle_artifacts(self, request):
        if "train" in request.commands:
            what = request.commands["train"]
            targets = list(what) if what else ["all"]
            scripts = []
            if "gbdt" in targets or "all" in targets:
                scripts.append("exploration/train_gbdt.py")
            if "nn" in targets or "all" in targets:
                scripts.append("exploration/train_nn.py")
            return FactorArtifactResponse(
                skip_score=True,
                message=f"Training dispatch: {', '.join(scripts)}",
                metrics={
                    "gbdt_checkpoints": len(GBDT_MODELS) * len(LABELS),
                    "nn_checkpoints": len(NN_MODELS) * len(LABELS),
                    "total": (len(GBDT_MODELS) + len(NN_MODELS)) * len(LABELS),
                    "scripts": scripts,
                    "p14": "ep_resume + gpu_dispatch (train_nn.py)",
                },
            )
        if "plan" in request.commands:
            return FactorArtifactResponse(
                skip_score=True,
                message="Plan: 1) train_gbdt.py 2) train_nn.py (GPU) 3) inference via calc()",
                metrics={
                    "gbdt": f"{len(GBDT_MODELS)} models x {len(LABELS)} labels",
                    "nn": f"{len(NN_MODELS)} models x {len(LABELS)} labels",
                    "ensemble": "0.5 * GBDT_ens + 0.5 * NN_ens",
                    "features": "~271 (Alpha158 + GJQuantFactors)",
                },
            )
        return None
