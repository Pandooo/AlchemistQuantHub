"""
Factor: ABCM_ALPHA_COMBINED (主) / ABCM_ALPHA_D1 / ABCM_ALPHA_D2 / ABCM_RISK
SPEC: factor/research/panyue/abcm_alpha_beta_comining/SPEC.md (v1.0.1)

ABCM (Alpha-Beta Co-mining) 端到端神经网络:
  GRU(2 层, hidden=64) → Alpha Head (FC, K=1) + Risk Head (ASTGNN, M=12 or 8)
  联合损失: MSE(F_K, y_1) + Rsquare(F, y_2) + λ_corr·‖corr(F,F)‖_F + λ_TO·TO(F_K.)

★ 与 [[rnn_multifreq_factor]] 的根本区别:
  - 标签 y_1/y_2 = 原始收益率, 不做行业市值中性化 (SPEC §4.4, 见原文 p7-8)
  - 双头网络 + 4 项联合损失 (vs RNN 单头 MSE + λ正交)
  - 4 Factor 类拓扑: D1/D2 平行训练 + COMBINED 合成 + RISK 拼接 (跨进程读 risk_cache)

★ 8 项硬约束 (align spec-only ALIGN_REPORT §8):
  1. 不做 y_neu 标签中性化
  2. 行业 matrix 用 gild_zx1 + sparse_ffill (仅评估, 不用于训练标签)
  3. _MODEL_READY_FROM 字典防 cache 乱序
  4. ASTGNN: adj = ReLU(fill_diagonal(M1·M2^T)), M3 用 N×D
  5. 损失函数 alpha 头 MSE 拟合原始 y_1
  6. GRU h_0 显式 zeros (不依赖默认)
  7. 训练集股票池按当年实际 (本地走 Dependency 切片, 由 quant_core 保证 PIT)
  8. 训练超参严格按 SPEC §3.2 固定值, 无任何 grid search
"""
from __future__ import annotations

import json
import os
import random
import tempfile
import time
from copy import deepcopy
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn

from quant_core.factor import BaseFactor, Dependency


# ============================================================================
# 顶部常量 (SPEC §3)
# ============================================================================

# ABCM 核心
# SEQ_LEN: SPEC §3.2 默认 30; smoke 模式临时 5 加速验证
SEQ_LEN = 5 if os.environ.get("AQH_ABCM_SMOKE") else 30                       # SPEC §3.2 (依赖报告 2022-03 p6)
HIDDEN_DIM = 64                    # SPEC §3.2 (依赖报告 p7 "Two-layers M×64→64×64")
N_ALPHA = 1                        # SPEC §3.1 K=1 (图 13 推断)
N_RISK_D1 = 12                     # SPEC §3.1 (主报告 p8)
N_RISK_D2 = 8                      # SPEC §3.1 (主报告 p8)
PRED_HORIZON_ALPHA = 11            # SPEC §3.1 (T+1~T+11)
PRED_HORIZON_RISK = 21             # SPEC §3.1 (T+1~T+21)
LAMBDA_CORR = 1.0                  # SPEC §3.1 (借鉴 rnn λ_orth=1)
LAMBDA_TO = 0.01                   # SPEC §3.1 (借鉴 abcm C4 经验)
LOSS_RATIO_MSE = 1.0               # SPEC §3.1 (主报告 p8 "一比一")
LOSS_RATIO_RSQ = 1.0

# 训练超参 (SPEC §3.2 继承依赖报告)
LEARNING_RATE = 1e-3
DROPOUT = 0.1
GRAD_CLIP = 3.0
EARLY_STOP_PATIENCE = 20
N_PARALLEL_SEEDS = 3
TRAIN_START_YEAR = 2006
TRAIN_WINDOW_YEARS = 10
VAL_WINDOW_YEARS = 1
WINSORIZE_THRESHOLD = 7.0
PREPROCESS_ANCHOR_DATE = pd.Timestamp("2016-12-31")
FILLNA_VALUE = 0.0

# 环境变量 (smoke 模式 / 调试)
SMOKE = bool(os.environ.get("AQH_ABCM_SMOKE"))
# smoke 用 400d 历史 + seq_len=5 短窗口, 保证有 ~370 train_idx 可用
# 生产模式 3000 (~12 年): 严格按 SPEC §3.2 + 依赖报告 p8 训练 10 年 + 验证 1 年 + 冷启动 + 标签前视
# 2026-05-25 数据修复 (adj_factor + vwap pipeline 起点改 1990) 后恢复
HISTORY_WINDOW = 400 if SMOKE else int(os.environ.get("AQH_ABCM_HISTORY", "3000"))
MAX_EPOCHS = 2 if SMOKE else int(os.environ.get("AQH_ABCM_EPOCHS", "200"))
# 进程级并行: 环境变量控制本进程跑哪些 seed (参考 abcm_nn_multi_seed_parallel 经验)
_SEED_START = int(os.environ.get("ABCM_SEED_START", "0"))
_SEED_END = int(os.environ.get("ABCM_SEED_END", str(N_PARALLEL_SEEDS)))
_PROC_ID = os.environ.get("ABCM_PROC_ID", "all")
ACTIVE_SEEDS = (0,) if SMOKE else tuple(range(_SEED_START, _SEED_END))
MAX_DATES_PER_EPOCH = 8 if SMOKE else int(os.environ.get("AQH_ABCM_DATES_PER_EPOCH", "0"))
MAX_TRAIN_STOCKS = 200 if SMOKE else int(os.environ.get("AQH_ABCM_TRAIN_STOCKS", "0"))

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
torch.set_num_threads(int(os.environ.get("AQH_ABCM_TORCH_THREADS", "4")))

# ============================================================================
# Train/Infer 分阶段 + Round dir (2026-05-26 架构修复)
# ============================================================================

# PHASE 控制 calc 行为:
#   - "auto"        (默认): 训缺 seed + 落 ckpt + 加载所有 seed + ensemble + 写 score
#   - "train_only"  (cloud train phase, 3 进程并发): 仅训练 + 落 ckpt, 不算 score (返 NaN)
#   - "infer_only"  (cloud infer phase, 1 进程): 跳过训练 + 加载所有 seed + ensemble + 写 score
PHASE = os.environ.get("ABCM_PHASE", "auto")
assert PHASE in ("auto", "train_only", "infer_only"), f"Bad PHASE: {PHASE}"

# Round dir (FactorRunner 通常设置 AQH_FACTOR_ROUND_DIR)
ROUND_DIR = Path(os.environ.get(
    "AQH_FACTOR_ROUND_DIR",
    str(Path(__file__).resolve().parents[1] / "rounds" / "r1"),
))
CHECKPOINT_DIR = ROUND_DIR / "checkpoints"

# ★ v3 jsonl 监控 (vs rnn_multifreq_factor) — cloud 长跑 tee buffer 易丢, jsonl 直写更稳
RUNTIME_DIR = Path(os.environ.get("AQH_ABCM_RUNTIME_DIR", str(ROUND_DIR / "runtime")))
LOG_FILE = Path(os.environ.get("AQH_ABCM_LOG_FILE", str(RUNTIME_DIR / "abcm_train.log")))
STATUS_FILE = Path(os.environ.get("AQH_ABCM_STATUS_FILE", str(RUNTIME_DIR / "abcm_train_status.json")))
METRICS_FILE = Path(os.environ.get("AQH_ABCM_METRICS_FILE", str(RUNTIME_DIR / "abcm_train_metrics.jsonl")))

# ckpt schema 版本:
#   v1 (2026-05-26): state_dict + (dataset_id, bar_year, seed, n_risk, input_dim, seq_len,
#                    hidden_dim, best_val_ic, epochs_ran, nan_val_count, saved_at)
#                    ★ scaler 不持久化 → 推理时每 bar 重 fit, 同权重不同 bar 口径漂移
#                    (rnn_multifreq_factor_r1 失败经验#2)
#   v2 (2026-05-26): v1 + scaler (med/mad/mean/std/feature_count) + serving_period 元信息
#                    (serving_start/serving_end/train_asof/label_cutoff_alpha/label_cutoff_risk)
#                    推理时直接用 ckpt scaler, 不再重 fit
#   v3 (2026-05-26): v2 + ckpt 加 4 字段 (symbols / trained_at_bar / train_span / val_span)
#                    + _load_ckpt 加 PIT 校验 (current_t ∈ [serving_start, serving_end])
#                    + feature_dim 校验 + manifest.json 汇总 + jsonl 监控
#                    (vs rnn_multifreq_factor `_save_model_checkpoint` 对齐)
CKPT_VERSION = 3


# ============================================================================
# Matrix 字段名 (SPEC §5)
# ============================================================================

# D1 rawbar + 辅助
OPEN = "ricequant_cn_eq_stock_quote_1d_open"
HIGH = "ricequant_cn_eq_stock_quote_1d_high"
LOW = "ricequant_cn_eq_stock_quote_1d_low"
CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
VOLUME = "ricequant_cn_eq_stock_quote_1d_volume"
VWAP = "ricequant_cn_eq_stock_vwap_1d_vwap"
TURNOVER = "ricequant_cn_eq_stock_turnover_1d_today"
ADJ = "ricequant_cn_eq_stock_quote_1d_adj_factor"
MARKET_CAP = "ricequant_cn_eq_stock_valuation_1d_market_cap"
AMOUNT = "ricequant_cn_eq_stock_quote_1d_total_turnover"
INDUSTRY = "gild_cn_eq_stock_industry_zx1_firstindustrycode"

# D2 基本面 (注: ricequant 命名 bs_all/cf_all 表累计快照, 不是 mrq)
NP_TTM = "ricequant_cn_eq_stock_fin_is_ttm_np_parent_company_owners"
REVENUE_TTM = "ricequant_cn_eq_stock_fin_is_ttm_operating_revenue"
TOTAL_PROFIT_TTM = "ricequant_cn_eq_stock_fin_is_ttm_total_profit"
TOTAL_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_total_assets"
TOTAL_EQUITY = "ricequant_cn_eq_stock_fin_bs_all_total_equity"
TOTAL_LIAB = "ricequant_cn_eq_stock_fin_bs_all_total_liabilities"
OCF = "ricequant_cn_eq_stock_fin_cf_all_cash_flow_from_operating"


# ============================================================================
# 跨进程 cache 目录 (SPEC §4.8 + abcm C6 经验)
# ============================================================================

_RISK_CACHE_DIR = Path(tempfile.gettempdir()) / "aqh_abcm_risk_cache"


def _risk_cache_path(bar_date: pd.Timestamp, dataset_id: str, proc_id: str = None) -> Path:
    """per-process 文件名 (含 proc_id 避免多进程冲突). 读取时聚合所有 proc_id."""
    d = pd.Timestamp(bar_date).strftime("%Y%m%d")
    pid = proc_id if proc_id is not None else _PROC_ID
    return _RISK_CACHE_DIR / f"{dataset_id}_{d}_p{pid}.npz"


def _save_risk_to_disk(
    bar_date: pd.Timestamp, dataset_id: str, risk: np.ndarray, symbols: list[str]
) -> None:
    _RISK_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _risk_cache_path(bar_date, dataset_id)
    np.savez(path, risk=risk.astype(np.float32), symbols=np.array(symbols, dtype=object))


def _load_risk_from_disk(
    bar_date: pd.Timestamp, dataset_id: str
) -> tuple[np.ndarray | None, list[str] | None]:
    """读所有 proc 的 per-seed risk, nanmean 聚合."""
    d = pd.Timestamp(bar_date).strftime("%Y%m%d")
    candidates = sorted(_RISK_CACHE_DIR.glob(f"{dataset_id}_{d}_p*.npz")) if _RISK_CACHE_DIR.exists() else []
    if not candidates:
        return None, None
    risks, symset = [], None
    for path in candidates:
        try:
            arr = np.load(path, allow_pickle=True)
            r = arr["risk"]
            s = list(arr["symbols"])
            if symset is None:
                symset = s
                risks.append(r)
            elif s == symset:
                risks.append(r)
            # 不同 proc 间 symbols 不同的话, 跳过 (理论上同年同 dataset 应该一致)
        except Exception:
            continue
    if not risks:
        return None, None
    avg = np.nanmean(np.stack(risks), axis=0) if len(risks) > 1 else risks[0]
    return avg, symset


# ============================================================================
# Checkpoint 持久化 (2026-05-26 架构修复 — SPEC §4.8 落地)
# ============================================================================

def _ckpt_path(dataset_id: str, bar_year: int, seed: int) -> Path:
    """统一 ckpt 路径: rounds/r{N}/checkpoints/{d1|d2}/year_{Y}_seed_{S}.pt"""
    return CHECKPOINT_DIR / dataset_id / f"year_{bar_year}_seed_{seed}.pt"


def _serving_period_meta(serving_year: int) -> dict:
    """SPEC §9 leakage 防护 — ckpt serving_period 显式元信息.

    学习自 [[rnn_multifreq_factor_r1]] 成功经验#1:
        "把模型服务区间从调仓频率中拆出来. 模型生命周期由 serving_start/serving_end 表达,
         与双周频 rebal_date 无关. 通过 train_asof 和 label_cutoff 证明没有使用 serving_year 标签."

    serving_year: ckpt 对应服务年份 (含)
    train_asof: 训练数据最后日期 (本 SPEC §4.6 = serving_year-1 年末 anchor val 截止)
    label_cutoff_alpha: y_1 = T+11 收益率标签的最末日期 (≤ serving_year - 1 年末 - 11d buffer)
    label_cutoff_risk:  y_2 = T+21 收益率标签的最末日期 (≤ serving_year - 1 年末 - 21d buffer)
    """
    train_asof = pd.Timestamp(f"{serving_year - 1}-12-31")
    # label_cutoff = train_asof - horizon buffer (标签计算需要前视 horizon 日数据)
    label_cutoff_alpha = train_asof - pd.Timedelta(days=PRED_HORIZON_ALPHA)
    label_cutoff_risk = train_asof - pd.Timedelta(days=PRED_HORIZON_RISK)
    return {
        "serving_start": f"{serving_year}-01-01",
        "serving_end": f"{serving_year}-12-31",
        "train_asof": train_asof.strftime("%Y-%m-%d"),
        "label_cutoff_alpha": label_cutoff_alpha.strftime("%Y-%m-%d"),
        "label_cutoff_risk": label_cutoff_risk.strftime("%Y-%m-%d"),
    }


def _save_ckpt(
    model: nn.Module, dataset_id: str, bar_year: int, seed: int,
    n_risk: int, input_dim: int, meta: dict,
    scaler: dict[str, np.ndarray] | None = None,
    *,
    # ★ v3 新增 4 字段 (vs rnn `_save_model_checkpoint`)
    symbols: list[str] | None = None,
    trained_at_bar: pd.Timestamp | None = None,
    dates: pd.Index | None = None,
    train_idxs: list[int] | None = None,
    val_idxs: list[int] | None = None,
    train_asof_override: pd.Timestamp | None = None,
) -> Path:
    """落盘 single seed checkpoint (state_dict + 元信息 + scaler + serving_period + ★ v3 审计字段).

    ★ v2 (2026-05-26): 新增 scaler 持久化 (rnn r1 失败经验#2 — 不重 fit) + serving_period 元信息.
    ★ v3 (2026-05-26): 新增 4 字段 audit 元信息 (vs rnn `_save_model_checkpoint`):
        - symbols: 训练时股票池快照 (跨进程一致性审计)
        - trained_at_bar: 训练实际触发的 bar_date
        - train_span: train_idxs 对应日期范围 + count
        - val_span: val_idxs 对应日期范围 + count
    """
    path = _ckpt_path(dataset_id, bar_year, seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    period = _serving_period_meta(int(bar_year))
    # ★ v3: train_asof 优先用 caller 算的 (从 dates 中真实落到的最后日期), fallback 用 period 字面值
    train_asof_str = (
        pd.Timestamp(train_asof_override).strftime("%Y-%m-%d")
        if train_asof_override is not None else period["train_asof"]
    )
    payload = {
        "ckpt_version": CKPT_VERSION,
        "state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
        "dataset_id": dataset_id,
        "bar_year": int(bar_year),  # 向后兼容, v2 后语义 = serving_year
        "serving_year": int(bar_year),
        # ★ v2 新增: serving_period (rnn 成功经验#1)
        "serving_start": period["serving_start"],
        "serving_end": period["serving_end"],
        "train_asof": train_asof_str,
        "label_cutoff_alpha": period["label_cutoff_alpha"],
        "label_cutoff_risk": period["label_cutoff_risk"],
        # ★ v2 新增: scaler 持久化 (rnn 失败经验#2)
        "scaler": (
            {k: v.astype(np.float32) for k, v in scaler.items()}
            if scaler is not None else None
        ),
        # ★ v3 新增: audit 字段
        "symbols": list(symbols) if symbols is not None else None,
        "trained_at_bar": (
            pd.Timestamp(trained_at_bar).isoformat() if trained_at_bar is not None else None
        ),
        "train_span": (
            _date_span(dates, train_idxs) if dates is not None and train_idxs is not None else None
        ),
        "val_span": (
            _date_span(dates, val_idxs) if dates is not None and val_idxs is not None else None
        ),
        # 训练超参 (审计用, 复现时对比当前值)
        "seed": int(seed),
        "n_risk": int(n_risk),
        "input_dim": int(input_dim),
        "feature_dim": int(input_dim),  # ★ v3 别名, 与 rnn 一致
        "seq_len": SEQ_LEN,
        "hidden_dim": HIDDEN_DIM,
        "dropout": DROPOUT,
        "learning_rate": LEARNING_RATE,
        "max_epochs": MAX_EPOCHS,
        "early_stop_patience": EARLY_STOP_PATIENCE,
        "best_val_ic": meta.get("best_val_ic"),
        "epochs_ran": meta.get("epochs_ran"),
        "nan_val_count": meta.get("nan_val_count", 0),
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "created_at": datetime.now().isoformat(timespec="seconds"),  # rnn 一致
    }
    tmp = path.with_suffix(".pt.tmp")
    torch.save(payload, tmp)
    tmp.replace(path)
    return path


def _checkpoint_manifest_path(dataset_id: str, bar_year: int) -> Path:
    """★ v3 (vs rnn `_checkpoint_manifest_path`): 同 (dataset, year) 所有 seed 的汇总."""
    return CHECKPOINT_DIR / dataset_id / f"year_{bar_year}_manifest.json"


def _write_checkpoint_manifest(
    *,
    dataset_id: str,
    bar_year: int,
    feature_dim: int,
    serving_start: str,
    serving_end: str,
    train_asof: str,
    label_cutoff_alpha: str,
    label_cutoff_risk: str,
    trained_at_bar: pd.Timestamp,
    dates: pd.Index,
    train_idxs: list[int],
    val_idxs: list[int],
    symbols: list[str],
    seed_stats: list[dict],
) -> Path:
    """★ v3 (vs rnn `_write_checkpoint_manifest`): 写同 (dataset, year) 所有 seed 汇总 manifest.

    供 align 阶段一站式审计, 不必遍历 ckpt 反序列化.
    """
    path = _checkpoint_manifest_path(dataset_id, bar_year)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "ckpt_version": CKPT_VERSION,
        "dataset_id": dataset_id,
        "bar_year": int(bar_year),
        "serving_year": int(bar_year),
        "feature_dim": int(feature_dim),
        "serving_start": serving_start,
        "serving_end": serving_end,
        "train_asof": train_asof,
        "label_cutoff_alpha": label_cutoff_alpha,
        "label_cutoff_risk": label_cutoff_risk,
        "trained_at_bar": pd.Timestamp(trained_at_bar).isoformat(),
        "seeds": list(range(N_PARALLEL_SEEDS)),
        "files": [str(_ckpt_path(dataset_id, bar_year, s)) for s in range(N_PARALLEL_SEEDS)],
        "train_span": _date_span(dates, train_idxs),
        "val_span": _date_span(dates, val_idxs),
        "symbol_count": len(symbols),
        "seed_stats": seed_stats,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    path.write_text(
        json.dumps(_json_safe(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def _extract_scaler_from_payload(payload: dict) -> dict[str, np.ndarray] | None:
    """v2 ckpt 提取 scaler; v1 ckpt 返回 None (caller 需 fallback fit)."""
    raw = payload.get("scaler")
    if raw is None:
        return None
    return {k: np.asarray(v, dtype=np.float32) for k, v in raw.items()}


def _load_ckpt(
    dataset_id: str, bar_year: int, seed: int, n_risk: int,
    *,
    current_t: pd.Timestamp | None = None,
    expected_feature_dim: int | None = None,
    strict_pit: bool = False,
) -> tuple[nn.Module, dict, dict[str, np.ndarray] | None] | None:
    """加载单 seed checkpoint, 返回 (model, payload, scaler). 不存在/校验失败返 None.

    ★ v2 (2026-05-26): 第三项 scaler — v2 ckpt 内置, v1 ckpt 为 None (caller fallback fit).
    ★ v3 (2026-05-26): 新增 PIT 校验 (vs rnn `_load_models_from_checkpoints`):
        - feature_dim: ckpt feature_dim ≠ expected_feature_dim → return None (维度不一致 bypass)
        - serving_period: current_t 必须 ∈ [serving_start, serving_end] (strict_pit=True 时)
        训练路径不传 current_t (因为 train 时按 bar_year 命名匹配即可);
        推理路径传 current_t + strict_pit=True 启用严格校验.
    """
    path = _ckpt_path(dataset_id, bar_year, seed)
    if not path.exists():
        return None
    try:
        payload = torch.load(path, map_location="cpu", weights_only=False)
    except TypeError:
        payload = torch.load(path, map_location="cpu")

    # ★ v3: feature_dim 校验
    if expected_feature_dim is not None:
        ckpt_fd = int(payload.get("feature_dim", payload.get("input_dim", -1)))
        if ckpt_fd != int(expected_feature_dim):
            _log(
                f"ckpt bypass {dataset_id}/{bar_year}/seed={seed}: "
                f"feature_dim={ckpt_fd} ≠ expected={expected_feature_dim}"
            )
            return None

    # ★ v3: PIT 校验 (推理时强制, 训练时跳过)
    if strict_pit and current_t is not None:
        ss = payload.get("serving_start")
        se = payload.get("serving_end")
        if ss and se:
            serving_start = pd.Timestamp(ss)
            serving_end = pd.Timestamp(se)
            ct = pd.Timestamp(current_t)
            if ct < serving_start or ct > serving_end:
                _log(
                    f"ckpt bypass {dataset_id}/{bar_year}/seed={seed}: "
                    f"serving={serving_start.date()}..{serving_end.date()} current={ct.date()}"
                )
                return None

    model = _ABCMNet(payload["input_dim"], n_risk)
    model.load_state_dict(payload["state_dict"])
    model.eval()
    scaler = _extract_scaler_from_payload(payload)
    return model, payload, scaler


def _load_all_seed_ckpts(
    dataset_id: str, bar_year: int, n_risk: int,
    *,
    current_t: pd.Timestamp | None = None,
    expected_feature_dim: int | None = None,
    strict_pit: bool = False,
) -> list[tuple[int, nn.Module, dict, dict[str, np.ndarray] | None]]:
    """加载磁盘所有 seed checkpoint (含 ACTIVE_SEEDS 外的). 返 list of (seed, model, payload, scaler).

    ★ v2: 第四项 scaler — 同一 (dataset_id, bar_year) 所有 seed 的 scaler 应该一致
       (训练时同一 panel fit). caller 取第 0 个 seed 的 scaler 用于 apply.
    ★ v3: 新增 PIT/feature_dim 校验 (转发给 _load_ckpt).
    """
    results = []
    for seed in range(N_PARALLEL_SEEDS):
        out = _load_ckpt(
            dataset_id, bar_year, seed, n_risk,
            current_t=current_t,
            expected_feature_dim=expected_feature_dim,
            strict_pit=strict_pit,
        )
        if out is not None:
            model, payload, scaler = out
            results.append((seed, model, payload, scaler))
    return results


# ============================================================================
# 模型 cache (in-process, 同 bar_year 内复用 + leakage 防护)
# ============================================================================

_MODEL_CACHE: dict[tuple, list[nn.Module]] = {}
_SCALER_CACHE: dict[tuple, dict[str, np.ndarray]] = {}
_MODEL_READY_FROM: dict[tuple, pd.Timestamp] = {}  # SPEC §9 leakage 防护
_LABEL_CACHE: dict[tuple, dict[int, np.ndarray]] = {}  # 同年同数据集跨 seed 共享标签


def _model_key(dataset_id: str, bar_year: int) -> tuple:
    return (dataset_id, bar_year)


def _log(msg: str) -> None:
    line = f"[ABCM] {time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    # ★ v3: 同步写入 LOG_FILE (cloud 长跑监控)
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as fp:
            fp.write(line + "\n")
    except Exception:
        pass


def _json_safe(value):
    """递归把 numpy / pandas / Path → 普通 Python 类型, 供 json.dumps."""
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        if not np.isfinite(value):
            return None
        return float(value)
    if isinstance(value, (np.ndarray,)):
        return [_json_safe(v) for v in value.tolist()]
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    if isinstance(value, (Path,)):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def _write_status(event: str, **payload) -> None:
    """★ v3 (vs rnn_multifreq_factor `_write_status`): 关键事件落 STATUS_FILE (覆盖式)."""
    try:
        STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
        body = {"event": event, "ts": datetime.now().isoformat(timespec="seconds"), **payload}
        STATUS_FILE.write_text(
            json.dumps(_json_safe(body), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


def _write_metrics(event: str, **payload) -> None:
    """★ v3 (vs rnn_multifreq_factor `_write_metrics`): 训练指标 jsonl append."""
    try:
        METRICS_FILE.parent.mkdir(parents=True, exist_ok=True)
        body = {"event": event, "ts": datetime.now().isoformat(timespec="seconds"), **payload}
        with METRICS_FILE.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(_json_safe(body), ensure_ascii=False) + "\n")
    except Exception:
        pass


def _date_span(dates: pd.Index, idxs: list[int]) -> dict:
    """★ v3: 计算 idxs 对应日期范围 + count (用于 ckpt train_span / val_span)."""
    if not idxs:
        return {"start": None, "end": None, "count": 0}
    return {
        "start": pd.Timestamp(dates[idxs[0]]).strftime("%Y-%m-%d"),
        "end": pd.Timestamp(dates[idxs[-1]]).strftime("%Y-%m-%d"),
        "count": len(idxs),
    }


# ============================================================================
# ABCMNet (核心: GRU + Alpha Head + ASTGNN Risk Head)
# ============================================================================

class _GRUEncoder(nn.Module):
    """2 层 GRU, hidden=64, dropout=0.1. SPEC §4.2.A."""

    def __init__(self, input_dim: int, hidden_dim: int = HIDDEN_DIM, dropout: float = DROPOUT):
        super().__init__()
        self.num_layers = 2
        self.hidden_dim = hidden_dim
        self.gru = nn.GRU(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=self.num_layers,
            batch_first=True,
            dropout=dropout,
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # ★ 硬约束 6: 显式 h_0 = zeros, 不依赖 PyTorch 默认
        h0 = torch.zeros(self.num_layers, x.size(0), self.hidden_dim, device=x.device)
        out, _ = self.gru(x, h0)
        return out[:, -1, :]  # (N, hidden)


class _AlphaHead(nn.Module):
    """简单 FC: hidden → K. SPEC §4.2.B (原文 p7 "简单的全连接层")."""

    def __init__(self, hidden_dim: int = HIDDEN_DIM, n_alpha: int = N_ALPHA):
        super().__init__()
        self.fc = nn.Linear(hidden_dim, n_alpha)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.fc(x)  # (N, K)


class _RiskHeadASTGNN(nn.Module):
    """ASTGNN 非对称图. SPEC §4.2.C-D.

    严格按 SPEC §4.2.D (align 审计修正后):
      M1 = fc1(X)  ∈ N×M
      M2 = fc2(X)  ∈ N×M
      M3 = fc3(X)  ∈ N×D  (★ 数学约束: 必须 N×D 与 X 维度匹配, 原文 N×M 是 typo)
      adj = ReLU(fill_diagonal(M1·M2^T))  ← 非对称, 与原文字面 + 文字一致
      H = X + softmax(adj, dim=1) @ M3
      F_K. = W2 @ H
    """

    def __init__(self, hidden_dim: int = HIDDEN_DIM, n_risk: int = N_RISK_D1):
        super().__init__()
        self.fc1 = nn.Linear(hidden_dim, n_risk)
        self.fc2 = nn.Linear(hidden_dim, n_risk)
        self.fc3 = nn.Linear(hidden_dim, hidden_dim)  # N×D (★ 不是 N×M)
        self.out = nn.Linear(hidden_dim, n_risk)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        m1 = self.fc1(x)        # (N, M)
        m2 = self.fc2(x)        # (N, M)
        m3 = self.fc3(x)        # (N, D)
        adj_raw = m1 @ m2.T     # (N, N), 非对称
        # fill_diagonal: 消除自身影响
        n = x.shape[0]
        mask = 1.0 - torch.eye(n, device=x.device)
        adj = torch.relu(adj_raw * mask)
        h = x + torch.softmax(adj, dim=1) @ m3  # (N, D)
        return self.out(h)  # (N, M)


class _ABCMNet(nn.Module):
    """ABCM 端到端双头网络. SPEC §4.1-4.2.

    ★ Mi2 修复 (2026-05-26): encoder 后加 BatchNorm(HIDDEN_DIM), 符合 SPEC §4.2.A
       "Two-layers (M×64)→(64×64) + Batch-Norm". BN 稳定训练, 缓解 D2 不收敛.
    """

    def __init__(self, input_dim: int, n_risk: int):
        super().__init__()
        self.encoder = _GRUEncoder(input_dim, HIDDEN_DIM, DROPOUT)
        self.bn_h = nn.BatchNorm1d(HIDDEN_DIM)  # ★ Mi2: encoder 输出后稳定数值
        self.alpha_head = _AlphaHead(HIDDEN_DIM, N_ALPHA)
        self.risk_head = _RiskHeadASTGNN(HIDDEN_DIM, n_risk)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        h = self.encoder(x)                # (N, hidden)
        # BN 在 batch_size=1 时会 NaN (running variance 计算), 加保护
        if h.shape[0] > 1:
            h = self.bn_h(h)
        alpha = self.alpha_head(h)         # (N, K)
        risk = self.risk_head(h)           # (N, M)
        return alpha, risk


# ============================================================================
# 联合损失函数 (SPEC §4.3, 4 项)
# ============================================================================

def _joint_loss(
    alpha: torch.Tensor,       # (N, K=1) F_K
    risk: torch.Tensor,        # (N, M)   F_K.
    y_1: torch.Tensor,         # (N,)    原始 T+1~T+11 收益率
    y_2: torch.Tensor,         # (N,)    原始 T+1~T+21 收益率
    risk_prev: torch.Tensor | None = None,  # 上一 epoch risk 输出 (TO 项, 可为 None)
) -> tuple[torch.Tensor, dict]:
    """
    Loss = MSE(F_K, y_1) + Rsquare(F, y_2) + λ_corr·‖corr(F,F)‖_F + λ_TO·TO(F_K.)
    """
    # F = [F_K | F_K.] (N, K+M)
    F = torch.cat([alpha, risk], dim=1)

    # 1. MSE(F_K, y_1) — alpha 头拟合原始 y_1 方向 + 大小 (SPEC §4.4: 不中性化)
    valid_1 = torch.isfinite(y_1)
    if valid_1.sum() < 2:
        L_mse = torch.tensor(0.0, device=alpha.device)
    else:
        L_mse = ((alpha[:, 0] - y_1)[valid_1] ** 2).mean()

    # 2. Rsquare(F, y_2) — 全因子解释 y_2 方差
    valid_2 = torch.isfinite(y_2)
    if valid_2.sum() < F.shape[1] + 2:
        L_rsq = torch.tensor(0.0, device=alpha.device)
    else:
        F_v = F[valid_2]
        y_v = y_2[valid_2].unsqueeze(-1)
        # Rsquare = 1 - SSE / SST
        # ★ M4 修复 (2026-05-26): SST 用 centered ((y - y.mean())²).sum() 而非 uncentered (y²).sum()
        # 原始收益率 mean 非 0, uncentered SST 在 y 接近 0 时极小, L_rsq 爆炸
        FtF = F_v.T @ F_v + 1e-4 * torch.eye(F.shape[1], device=alpha.device)
        try:
            inv = torch.linalg.pinv(FtF)
            beta = inv @ F_v.T @ y_v
            proj = F_v @ beta
            sse = ((y_v - proj) ** 2).sum()
            y_centered = y_v - y_v.mean()
            sst = (y_centered ** 2).sum() + 1e-8
            L_rsq = sse / sst
        except Exception:
            L_rsq = torch.tensor(0.0, device=alpha.device)

    # 3. 正交惩罚 ‖corr(F,F)‖_F (off-diagonal Frobenius)
    n = F.shape[0]
    if n < 2:
        L_corr = torch.tensor(0.0, device=alpha.device)
    else:
        # 截面标准化后算 cross-correlation
        F_std = (F - F.mean(dim=0, keepdim=True)) / (F.std(dim=0, keepdim=True) + 1e-6)
        corr = F_std.T @ F_std / n   # (K+M, K+M)
        # 仅保留 off-diagonal
        k_m = F.shape[1]
        off = corr - torch.diag(torch.diag(corr))
        L_corr = (off ** 2).sum() / (k_m * k_m)

    # 4. TO(F_K.) — risk 头换手惩罚 (与上一 epoch risk 差的均方)
    if risk_prev is not None and risk_prev.shape == risk.shape:
        L_to = ((risk - risk_prev.detach()) ** 2).mean()
    else:
        L_to = torch.tensor(0.0, device=alpha.device)

    loss = LOSS_RATIO_MSE * L_mse + LOSS_RATIO_RSQ * L_rsq \
         + LAMBDA_CORR * L_corr + LAMBDA_TO * L_to
    parts = {
        "mse": float(L_mse.detach().cpu()),
        "rsq": float(L_rsq.detach().cpu()),
        "corr": float(L_corr.detach().cpu()),
        "to": float(L_to.detach().cpu()),
    }
    return loss, parts


# ============================================================================
# 数据预处理工具 (SPEC §4.5)
# ============================================================================

def _as_float(frame: pd.DataFrame) -> pd.DataFrame:
    """转 float32 + 确保 index 是 DatetimeIndex (matrix raw 用 str 索引)."""
    if all(pd.api.types.is_numeric_dtype(dtype) for dtype in frame.dtypes):
        out = frame.astype("float32", copy=False)
    else:
        out = frame.apply(pd.to_numeric, errors="coerce").astype("float32", copy=False)
    if not isinstance(out.index, pd.DatetimeIndex):
        out = out.copy()
        out.index = pd.to_datetime(out.index)
    return out


def _ensure_dt_index(frame: pd.DataFrame) -> pd.DataFrame:
    """非数值类 frame (如 industry str) 单独转 index, 不转 dtype."""
    if not isinstance(frame.index, pd.DatetimeIndex):
        frame = frame.copy()
        frame.index = pd.to_datetime(frame.index)
    return frame


def _safe_ratio(a: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:
    out = a / b.replace(0, np.nan)
    return out.replace([np.inf, -np.inf], np.nan)


def _common_symbols(frames: list[pd.DataFrame]) -> list[str]:
    if not frames:
        return []
    common = set(frames[0].columns)
    for frame in frames[1:]:
        common = common.intersection(frame.columns)
    return sorted(common)


def _fit_scaler(panel: np.ndarray, dates: pd.Index) -> dict[str, np.ndarray]:
    """winsorize MAD±7 + zscore + fillna(0), 参数用 2016-12-31 之前数据估计.

    ★ C5 修复 (2026-05-26): med/mean 在某列全 NaN 时也兜底为 0/1, 防止 NaN 传播.
    """
    anchor = pd.to_datetime(dates) <= PREPROCESS_ANCHOR_DATE
    if anchor.sum() < SEQ_LEN:
        anchor = np.arange(len(dates)) < max(SEQ_LEN, len(dates) // 2)
    flat = panel[anchor].reshape(-1, panel.shape[-1])
    med = np.nanmedian(flat, axis=0)
    med = np.where(np.isfinite(med), med, 0.0)  # ★ C5: NaN → 0
    mad = np.nanmedian(np.abs(flat - med), axis=0)
    mad = np.where(np.isfinite(mad) & (mad > 1e-6), mad, 1.0)
    clipped = np.clip(
        panel,
        (med - WINSORIZE_THRESHOLD * mad).reshape(1, 1, -1),
        (med + WINSORIZE_THRESHOLD * mad).reshape(1, 1, -1),
    )
    flat2 = clipped[anchor].reshape(-1, panel.shape[-1])
    mean = np.nanmean(flat2, axis=0)
    mean = np.where(np.isfinite(mean), mean, 0.0)  # ★ C5: NaN → 0
    std = np.nanstd(flat2, axis=0)
    std = np.where(np.isfinite(std) & (std > 1e-6), std, 1.0)
    return {
        "med": med.astype(np.float32),
        "mad": mad.astype(np.float32),
        "mean": mean.astype(np.float32),
        "std": std.astype(np.float32),
    }


def _apply_scaler(panel: np.ndarray, scaler: dict[str, np.ndarray]) -> np.ndarray:
    arr = panel.astype(np.float32, copy=True)
    med = scaler["med"].reshape(1, 1, -1)
    mad = scaler["mad"].reshape(1, 1, -1)
    mean = scaler["mean"].reshape(1, 1, -1)
    std = scaler["std"].reshape(1, 1, -1)
    arr = np.clip(arr, med - WINSORIZE_THRESHOLD * mad, med + WINSORIZE_THRESHOLD * mad)
    arr = (arr - mean) / std
    return np.nan_to_num(arr, nan=FILLNA_VALUE, posinf=FILLNA_VALUE, neginf=FILLNA_VALUE).astype(np.float32)


# ============================================================================
# D1 特征构造 (13 字段: 7 量价 + 6 DFQ-Risk 衍生)
# ============================================================================

def _build_d1_features(data: dict) -> tuple[list[pd.DataFrame], pd.DataFrame, list[str]]:
    """D1 13 字段构造. SPEC §5.1.

    Returns:
        feature_frames: list of (T, N) DataFrame, 长度 13
        close_adj: 前复权 close (用于标签计算)
        symbols: 公共 symbol 列表
    """
    adj = _as_float(data[ADJ])
    open_adj = _as_float(data[OPEN]) * adj
    high_adj = _as_float(data[HIGH]) * adj
    low_adj = _as_float(data[LOW]) * adj
    close_adj = _as_float(data[CLOSE]) * adj
    volume = _as_float(data[VOLUME])
    vwap_adj = _as_float(data[VWAP]) * adj
    turnover = _as_float(data[TURNOVER])
    amount = _as_float(data[AMOUNT])
    mv = _as_float(data[MARKET_CAP])

    # rawbar 6 字段 (相对 close 的比率, 与 rnn 一致)
    one_day_ret = np.log(_safe_ratio(close_adj, close_adj.shift(1)))
    f1 = _safe_ratio(open_adj, close_adj) - 1.0
    f2 = _safe_ratio(high_adj, close_adj) - 1.0
    f3 = _safe_ratio(low_adj, close_adj) - 1.0
    f4 = one_day_ret                                  # 日收益率
    f5 = _safe_ratio(vwap_adj, close_adj) - 1.0
    f6 = np.log1p(volume.clip(lower=0.0))

    # 换手率
    f7 = turnover

    # 6 DFQ-Risk 衍生
    f8 = np.log(_safe_ratio(close_adj, close_adj.shift(5)))           # ret5 (5日动量)
    f9 = np.log(_safe_ratio(close_adj, close_adj.shift(10)))          # ret10 (10日动量)
    f10 = one_day_ret.rolling(window=20, min_periods=5).std()         # vol20 (20日波动率)
    # trend: 简单 EMA12 - EMA26 (MACD 风格)
    ema12 = close_adj.ewm(span=12, adjust=False).mean()
    ema26 = close_adj.ewm(span=26, adjust=False).mean()
    f11 = _safe_ratio(ema12 - ema26, close_adj)
    # amt_ratio: amount / mv (流动性代理)
    f12 = _safe_ratio(amount, mv)
    # csz: cubic standardized log(mv)
    log_mv = np.log(mv.replace(0, np.nan))
    f13 = log_mv ** 3 / 1e6   # 防溢出, 简单缩放

    frames = [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11, f12, f13]
    symbols = _common_symbols(frames + [close_adj])
    return frames, close_adj, symbols


# ============================================================================
# D2 特征构造 (14 字段: 6 月频K线 + 8 基本面)
# ============================================================================

def _build_d2_features(data: dict) -> tuple[list[pd.DataFrame], pd.DataFrame, list[str]]:
    """D2 14 字段构造. SPEC §5.2.

    月频特征 (从日频聚合); calc 内做月→日映射用于推理.
    本函数返回**月频** index 的 features + 日频 close_adj (供标签计算).
    """
    adj = _as_float(data[ADJ])
    open_adj = _as_float(data[OPEN]) * adj
    high_adj = _as_float(data[HIGH]) * adj
    low_adj = _as_float(data[LOW]) * adj
    close_adj = _as_float(data[CLOSE]) * adj
    volume = _as_float(data[VOLUME])
    amount = _as_float(data[AMOUNT])
    turnover = _as_float(data[TURNOVER])
    mv = _as_float(data[MARKET_CAP])

    # 月频聚合 (resample 'ME' = month-end)
    open_m = open_adj.resample("ME").first()
    high_m = high_adj.resample("ME").max()
    low_m = low_adj.resample("ME").min()
    close_m = close_adj.resample("ME").last()
    vol_m = volume.resample("ME").sum()
    amt_m = amount.resample("ME").sum()
    vwap_m = _safe_ratio(amt_m, vol_m)
    turn_m = turnover.resample("ME").sum()
    mv_m = mv.resample("ME").last()

    # 6 月频K线衍生 (相对 close_m 的比率)
    f1 = _safe_ratio(open_m, close_m) - 1.0
    f2 = _safe_ratio(high_m, close_m) - 1.0
    f3 = _safe_ratio(low_m, close_m) - 1.0
    f4 = np.log(_safe_ratio(close_m, close_m.shift(1)))
    f5 = _safe_ratio(vwap_m, close_m) - 1.0
    f6 = np.log1p(turn_m.clip(lower=0.0))

    # 8 基本面 (月末取最新可见值, ricequant matrix 已 PIT)
    np_ttm = _as_float(data[NP_TTM]).resample("ME").last()
    rev_ttm = _as_float(data[REVENUE_TTM]).resample("ME").last()
    profit_ttm = _as_float(data[TOTAL_PROFIT_TTM]).resample("ME").last()
    assets = _as_float(data[TOTAL_ASSETS]).resample("ME").last()
    equity = _as_float(data[TOTAL_EQUITY]).resample("ME").last()
    liab = _as_float(data[TOTAL_LIAB]).resample("ME").last()
    ocf = _as_float(data[OCF]).resample("ME").last()

    f7 = _safe_ratio(np_ttm, mv_m)              # EP (earnings yield)
    f8 = _safe_ratio(rev_ttm, mv_m)             # SP (sales yield)
    f9 = _safe_ratio(profit_ttm, mv_m)          # 利润 yield
    f10 = _safe_ratio(np_ttm, assets)           # ROA
    f11 = _safe_ratio(np_ttm, equity)           # ROE
    f12 = _safe_ratio(liab, equity)             # 杠杆
    f13 = _safe_ratio(ocf, mv_m)                # OCF/MV
    f14 = _safe_ratio(equity, mv_m)             # BP

    frames = [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11, f12, f13, f14]
    symbols = _common_symbols(frames + [close_m])
    return frames, close_adj, symbols


# ============================================================================
# Panel + 标签 (SPEC §4.4 - ★ 不做中性化, 原始收益率)
# ============================================================================

def _stack_raw_panel(
    frames: list[pd.DataFrame],
    symbols: list[str],
) -> tuple[np.ndarray, pd.Index]:
    """Stack frames → (T, N, F) raw panel + dates. 不 fit scaler (与 _make_panel 不同).

    ★ v2 (2026-05-26): 推理快路径用此函数 + ckpt scaler, 避免重 fit (rnn r1 失败经验#2).
    """
    dates = frames[0].index
    for f in frames[1:]:
        dates = dates.intersection(f.index)
    aligned = [f.reindex(index=dates, columns=symbols).to_numpy(dtype=np.float32) for f in frames]
    raw_panel = np.stack(aligned, axis=-1)   # (T, N, F)
    return raw_panel, dates


def _make_panel(
    frames: list[pd.DataFrame],
    symbols: list[str],
) -> tuple[np.ndarray, pd.Index, dict[str, np.ndarray]]:
    """Stack frames → (T, N, F) panel + fit scaler (向后兼容, 训练路径用).

    ★ v2: 此函数仍 fit scaler — 训练时用 (落 ckpt 时 scaler 被 _save_ckpt 持久化).
       推理路径请改用 _stack_raw_panel + _apply_scaler(ckpt_scaler).
    """
    raw_panel, dates = _stack_raw_panel(frames, symbols)
    scaler = _fit_scaler(raw_panel, dates)
    panel = _apply_scaler(raw_panel, scaler)
    return panel, dates, scaler


def _label_y1(close_adj: pd.DataFrame, idx: int, symbols: list[str], horizon: int = PRED_HORIZON_ALPHA) -> np.ndarray:
    """y_1 = T+1~T+horizon 原始 close return (★ 不做中性化, SPEC §4.4)."""
    # close_adj 是日频; idx 是日频 index 位置
    if idx + horizon >= len(close_adj):
        return np.full(len(symbols), np.nan, dtype=np.float32)
    p0 = close_adj.iloc[idx + 1].reindex(symbols)
    p1 = close_adj.iloc[idx + horizon].reindex(symbols)
    y = (p1 / p0.replace(0, np.nan) - 1.0).replace([np.inf, -np.inf], np.nan)
    return y.to_numpy(dtype=np.float32)


def _label_y2(close_adj: pd.DataFrame, idx: int, symbols: list[str], horizon: int = PRED_HORIZON_RISK) -> np.ndarray:
    """y_2 = T+1~T+horizon 原始 close return (risk Rsquare 标签, 不中性化)."""
    return _label_y1(close_adj, idx, symbols, horizon=horizon)


def _eval_rank_ic(pred: np.ndarray, y: np.ndarray) -> float:
    """RankIC 用于早停 (alpha 头预测 vs y_1)."""
    mask = np.isfinite(pred) & np.isfinite(y)
    if mask.sum() < 30:
        return np.nan
    a = pd.Series(pred[mask]).rank(pct=True).to_numpy()
    b = pd.Series(y[mask]).rank(pct=True).to_numpy()
    if np.nanstd(a) <= 1e-12 or np.nanstd(b) <= 1e-12:
        return np.nan
    return float(np.corrcoef(a, b)[0, 1])


# ============================================================================
# 训练循环 (SPEC §4.6)
# ============================================================================

def _train_asof_for_year(dates: pd.Index, bar_year: int) -> pd.Timestamp:
    """学习自 rnn_multifreq_factor `_train_asof_for_year`:
       train_asof = dates 中 ≤ bar_year-1 年末的最后日期 (PIT 锚点).
       比字面 f"{bar_year-1}-12-31" 更稳 (dates 缺该日期时也能找到上一个交易日).
    """
    cutoff = pd.Timestamp(f"{int(bar_year) - 1}-12-31")
    date_index = pd.to_datetime(dates)
    eligible = date_index[date_index <= cutoff]
    if len(eligible) == 0:
        return cutoff   # 兜底, caller 自己处理 train_idxs 可能为空
    return pd.Timestamp(eligible[-1])


def _train_window_indices(
    dates: pd.Index,
    bar_year: int,
    seq_len: int,
    is_monthly: bool = False,
    train_asof: pd.Timestamp | None = None,
) -> tuple[list[int], list[int]]:
    """SPEC §4.6 walk-forward: train=[year-11, year-2], val=[year-1].

    ★ C6 修复 (2026-05-26): is_monthly=True 时 PRED_HORIZON_RISK 是日频天数,
       月频 dates 上仅需减 1 个月 buffer (标签实际由 monthly_to_daily 转日频计算).
       原 bug: D2 月频 dates 错误地减 21 个月, 砍掉 val_idxs 导致 D2 NaN val_ic.

    ★★ 差距 ① 修复 (2026-05-26, vs rnn_multifreq_factor `_date_indices_for_year`):
       新增 train_asof 参数, 校验 dates[i + PRED_HORIZON_ALPHA] <= train_asof.
       原 abcm v2 bug: val 集 i 在 2016 末时, dates[i+11] 落入 2017 (serving_year),
       val_ic 计算时偷看了服务年标签, val_ic 虚高 → 早停过早 → 欠拟合.
       (可能是 r2 IC=9.32% vs 原报告 12.69% 差距 -3.37pp 的主要来源.)
    """
    years = pd.to_datetime(dates).year.to_numpy()
    # 有效 idx: 能构成 seq_len 输入 + 能算前视标签
    if is_monthly:
        # 月频 dates: 标签由 monthly_to_daily[mi] → di → close.iloc[di+21] 算, 月频维度只需 1 月 buffer
        max_idx = len(dates) - 1
    else:
        # 日频 dates: 减 PRED_HORIZON_RISK=21 天前视
        max_idx = len(dates) - PRED_HORIZON_RISK - 1
    valid = [i for i in range(seq_len - 1, max_idx)]
    # ★★ 差距 ① 修复: 标签前视 ≤ train_asof (rnn 同款校验)
    # 月频路径下 dates[i] 是月末, dates[i + ...] 也是月末, 比较仍可用;
    # 但 D2 标签实际通过 monthly_to_daily 转日频算, 此处校验 monthly date <= train_asof 也足够保守.
    if train_asof is not None:
        date_arr = pd.to_datetime(dates)
        valid = [
            i for i in valid
            if i + PRED_HORIZON_ALPHA < len(dates)
            and pd.Timestamp(date_arr[i + PRED_HORIZON_ALPHA]) <= pd.Timestamp(train_asof)
        ]
    train = [i for i in valid if (bar_year - TRAIN_WINDOW_YEARS - 1) <= years[i] <= bar_year - 2]
    val = [i for i in valid if years[i] == bar_year - 1]
    if not train:
        train = valid[: int(len(valid) * 0.85)]
        val = valid[int(len(valid) * 0.85):]
    return train, val


def _train_one_seed(
    seed: int,
    dataset_id: str,
    bar_year: int,
    panel: np.ndarray,
    dates: pd.Index,
    close_adj: pd.DataFrame,
    symbols: list[str],
    train_idxs: list[int],
    val_idxs: list[int],
    n_risk: int,
    label_cache: dict[int, tuple[np.ndarray, np.ndarray]],
    monthly_to_daily: dict[int, int] | None = None,
) -> tuple[nn.Module, dict]:
    """训练单 seed ABCM 模型 (alpha+risk 双头, 联合损失)."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)

    input_dim = panel.shape[-1]
    model = _ABCMNet(input_dim, n_risk).to(DEVICE)
    opt = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)
    rng = np.random.default_rng(seed)

    # ★ C7 修复: best_state=None 初始化, 仅在 finite val_ic 时存; 训练全程 NaN 时保留最后 epoch (而非 random init)
    best_state: dict | None = None
    best_ic = -np.inf
    patience = 0
    nan_val_count = 0  # ★ C8 修复: 区分 "NaN val_ic" 与 "val_ic 不达标"
    epochs_ran = 0
    risk_prev: torch.Tensor | None = None

    panel_t = torch.from_numpy(panel).to(DEVICE)
    _log(
        f"d={dataset_id} y={bar_year} seed={seed} panel={tuple(panel.shape)} "
        f"train_idx={len(train_idxs)} val_idx={len(val_idxs)}"
    )

    for epoch in range(MAX_EPOCHS):
        epochs_ran = epoch + 1
        model.train()
        if MAX_DATES_PER_EPOCH > 0 and len(train_idxs) > MAX_DATES_PER_EPOCH:
            epoch_idxs = rng.choice(train_idxs, size=MAX_DATES_PER_EPOCH, replace=False)
        else:
            epoch_idxs = np.asarray(train_idxs)
        rng.shuffle(epoch_idxs)

        last_risk_for_to: torch.Tensor | None = None
        for idx in epoch_idxs:
            i = int(idx)
            # 标签
            if i in label_cache:
                y1, y2 = label_cache[i]
            else:
                if monthly_to_daily is not None and i in monthly_to_daily:
                    # D2: 月频 idx → 日频 idx 算标签
                    di = monthly_to_daily[i]
                    y1 = _label_y1(close_adj, di, symbols, horizon=PRED_HORIZON_ALPHA)
                    y2 = _label_y2(close_adj, di, symbols, horizon=PRED_HORIZON_RISK)
                else:
                    # D1: idx 本身就是日频
                    y1 = _label_y1(close_adj, i, symbols, horizon=PRED_HORIZON_ALPHA)
                    y2 = _label_y2(close_adj, i, symbols, horizon=PRED_HORIZON_RISK)
                label_cache[i] = (y1, y2)

            # 找有效股票
            valid = np.flatnonzero(np.isfinite(y1) & np.isfinite(y2))
            if len(valid) < 64:
                continue
            if MAX_TRAIN_STOCKS > 0 and len(valid) > MAX_TRAIN_STOCKS:
                valid = rng.choice(valid, size=MAX_TRAIN_STOCKS, replace=False)

            # 取序列
            seq = panel_t[i - SEQ_LEN + 1: i + 1].permute(1, 0, 2)  # (N, T, F)
            valid_t = torch.as_tensor(valid, dtype=torch.long, device=DEVICE)
            x = seq.index_select(0, valid_t).contiguous()

            y1_t = torch.as_tensor(y1[valid], dtype=torch.float32, device=DEVICE)
            y2_t = torch.as_tensor(y2[valid], dtype=torch.float32, device=DEVICE)

            opt.zero_grad(set_to_none=True)
            alpha, risk = model(x)

            loss, _parts = _joint_loss(alpha, risk, y1_t, y2_t, risk_prev=last_risk_for_to)
            loss.backward()
            nn.utils.clip_grad_value_(model.parameters(), GRAD_CLIP)
            opt.step()

            last_risk_for_to = risk.detach()

        # 验证 (alpha RankIC)
        val_ic = _eval_val(model, panel_t, close_adj, symbols, val_idxs, label_cache, monthly_to_daily)
        if (epoch + 1) % 5 == 0 or epoch == 0:
            _log(f"  epoch={epoch+1}/{MAX_EPOCHS} val_ic={val_ic:+.4f} best={best_ic:+.4f} nan_count={nan_val_count}")
        if np.isfinite(val_ic) and val_ic > best_ic:
            # 真改善: 更新 best, 重置 patience
            best_ic = val_ic
            best_state = deepcopy(model.state_dict())
            patience = 0
            nan_val_count = 0
        elif np.isfinite(val_ic):
            # finite 但未改善: 加 patience (正常 early stop 触发)
            patience += 1
        else:
            # ★ C8 修复: NaN val_ic 不增 patience (区分 "val 集失效" vs "未提升")
            # 但加 nan_val_count 防护防止无限训练
            nan_val_count += 1
            if nan_val_count >= EARLY_STOP_PATIENCE * 2:
                _log(f"  ⚠️ val_ic 连续 {nan_val_count} epoch NaN, 提前停止 (val 集失效, 模型继续训练无意义)")
                break
        if patience >= EARLY_STOP_PATIENCE:
            break

    # ★ C7 修复: best_state 在全程 NaN val_ic 时为 None, 保留最后 epoch 权重 (而非 random init)
    if best_state is None:
        best_state = model.state_dict()
        _log(f"  ⚠️ 训练 {epochs_ran} epoch val_ic 全程 NaN, 保留最后 epoch 权重 (best_val_ic=None) — 可能 val 集失效或 alpha 推理输出 NaN, 见 audit C6-C8")
    model.load_state_dict(best_state)
    model.eval()
    del panel_t
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    return model.cpu(), {
        "seed": seed,
        "best_val_ic": float(best_ic) if np.isfinite(best_ic) else None,
        "epochs_ran": epochs_ran,
        "nan_val_count": nan_val_count,
    }


def _eval_val(
    model: nn.Module,
    panel_t: torch.Tensor,
    close_adj: pd.DataFrame,
    symbols: list[str],
    val_idxs: list[int],
    label_cache: dict[int, tuple[np.ndarray, np.ndarray]],
    monthly_to_daily: dict[int, int] | None = None,
) -> float:
    if not val_idxs:
        return np.nan
    model.eval()
    ics = []
    with torch.no_grad():
        for idx in val_idxs[-30:]:   # 仅评估最后 30 个验证点 (省时间)
            i = int(idx)
            if i in label_cache:
                y1, _ = label_cache[i]
            else:
                # ★ C1 (Bug A) 修复: D2 路径 y2 也必须用 di (日频 idx), 不是 i (月频 idx)
                if monthly_to_daily is not None and i in monthly_to_daily:
                    di = monthly_to_daily[i]
                    y1 = _label_y1(close_adj, di, symbols, horizon=PRED_HORIZON_ALPHA)
                    y2 = _label_y2(close_adj, di, symbols, horizon=PRED_HORIZON_RISK)
                else:
                    y1 = _label_y1(close_adj, i, symbols, horizon=PRED_HORIZON_ALPHA)
                    y2 = _label_y2(close_adj, i, symbols, horizon=PRED_HORIZON_RISK)
                label_cache[i] = (y1, y2)
            valid = np.flatnonzero(np.isfinite(y1))
            if len(valid) < 30:
                continue
            seq = panel_t[i - SEQ_LEN + 1: i + 1].permute(1, 0, 2)
            valid_t = torch.as_tensor(valid, dtype=torch.long, device=DEVICE)
            x = seq.index_select(0, valid_t).contiguous()
            alpha, _ = model(x)
            ics.append(_eval_rank_ic(alpha[:, 0].cpu().numpy(), y1[valid]))
    vals = [v for v in ics if np.isfinite(v)]
    return float(np.mean(vals)) if vals else np.nan


# ============================================================================
# 推理 (calc 内部调用)
# ============================================================================

def _infer_abcm(
    models: list[nn.Module],
    panel: np.ndarray,
    symbols: list[str],
    n_risk: int,
) -> tuple[np.ndarray, np.ndarray]:
    """multi-seed 推理 + nanmean 聚合. 推理 model.eval() 关闭 dropout."""
    seq = panel[-SEQ_LEN:]            # (T, N, F)
    if seq.shape[0] < SEQ_LEN:
        return (
            np.full(len(symbols), np.nan, dtype=np.float32),
            np.full((len(symbols), n_risk), np.nan, dtype=np.float32),
        )
    x = torch.from_numpy(seq).permute(1, 0, 2).contiguous().to(DEVICE)  # (N, T, F)

    alpha_preds, risk_preds = [], []
    for m in models:
        m.eval()
        m.to(DEVICE)
        with torch.no_grad():
            a, r = m(x)
            alpha_preds.append(a[:, 0].cpu().numpy())
            risk_preds.append(r.cpu().numpy())
        m.cpu()

    alpha_avg = np.nanmean(np.stack(alpha_preds), axis=0)
    risk_avg = np.nanmean(np.stack(risk_preds), axis=0)
    return alpha_avg, risk_avg


# ============================================================================
# 训练入口 (calc 触发, 同年内复用 cache)
# ============================================================================

def _ensure_models(
    dataset_id: str,
    bar_year: int,
    raw_panel: np.ndarray,
    dates: pd.Index,
    close_adj: pd.DataFrame,
    symbols: list[str],
    n_risk: int,
    monthly_to_daily: dict[int, int] | None = None,
) -> tuple[list[nn.Module], np.ndarray]:
    """SPEC §4.6/4.8 + 2026-05-26 v2 重构: 训缺 seed → 落 ckpt (含 scaler); 推理加载磁盘所有 seed.

    ★ v2 (rnn_multifreq_factor_r1 经验):
       - 失败#2: 推理时不再重 fit scaler — 直接用 v2 ckpt 内置 scaler 做 apply.
                 v1 ckpt fallback 为本次 fit_scaler (会触发 warn).
       - 成功#1: 训练时 scaler 用 _fit_scaler (anchor ≤ 2016-12-31 数据) fit, 落 ckpt 持久化.

    Args:
        raw_panel: 未 scaled 的原始 panel (T, N, F). v2 路径区分推理/训练 scaler.

    Returns:
        (models, scaled_panel) — scaled_panel 已用对应 scaler apply, 直接喂 _infer_abcm.

    PHASE 行为:
    - "auto": 训缺 + 落 ckpt(含 scaler) + 加载所有 seed 返 ensemble
    - "train_only": 仅训缺 + 落 ckpt, 返 ([], raw_panel) (calc 上层会返 NaN)
    - "infer_only": 不训, 加载磁盘所有 seed; ckpt scaler 做 apply
    """
    key = _model_key(dataset_id, bar_year)
    current_t = pd.Timestamp(dates[-1]) if len(dates) > 0 else None
    feature_dim = int(raw_panel.shape[-1])

    if key in _MODEL_CACHE and key in _SCALER_CACHE:
        # in-process cache (同一 calc round 内的 bar 复用)
        cached_scaler = _SCALER_CACHE[key]
        return _MODEL_CACHE[key], _apply_scaler(raw_panel, cached_scaler)

    # ★ C6 修复传参: D2 (monthly_to_daily 非空) 走 is_monthly=True, dates 月频减 1 月 buffer
    is_monthly = monthly_to_daily is not None

    if PHASE == "infer_only":
        # 推理阶段: 加载磁盘所有 seed ckpt, ★ v3 PIT 校验 (current_t ∈ serving_period + feature_dim 一致)
        seed_models = _load_all_seed_ckpts(
            dataset_id, bar_year, n_risk,
            current_t=current_t,
            expected_feature_dim=feature_dim,
            strict_pit=True,
        )
        if not seed_models:
            _log(f"d={dataset_id} y={bar_year}: ⚠️ PHASE=infer_only 但 PIT 校验后无可用 ckpt, 跳过")
            _write_status("infer_skip_no_ckpt", dataset_id=dataset_id, bar_year=bar_year, current_t=str(current_t))
            return [], raw_panel
        models = [m for _, m, _, _ in seed_models]
        # ★ v2: 用 ckpt 内 scaler (各 seed 同 panel fit, 取第一个)
        ckpt_scalers = [sc for _, _, _, sc in seed_models if sc is not None]
        v1_count = len(seed_models) - len(ckpt_scalers)
        if ckpt_scalers:
            scaler_used = ckpt_scalers[0]
            if v1_count > 0:
                _log(f"d={dataset_id} y={bar_year}: ⚠️ {v1_count}/{len(seed_models)} ckpt 是 v1 (无 scaler), 用 v2 ckpt scaler 推理")
        else:
            # 全是 v1 ckpt, fallback 为本次 fit (与 r2 行为一致, 但 warn)
            _log(f"d={dataset_id} y={bar_year}: ⚠️ 所有 ckpt 都是 v1 (无 scaler), fallback 为推理时 fit_scaler (rnn r1 失败经验#2 风险)")
            scaler_used = _fit_scaler(raw_panel, dates)
        _SCALER_CACHE[key] = scaler_used
        scaled_panel = _apply_scaler(raw_panel, scaler_used)
        _log(
            f"d={dataset_id} y={bar_year}: 加载 {len(seed_models)} seed ckpt "
            f"(seeds={[s for s,_,_,_ in seed_models]}, scaler={'v2/v3 ckpt' if ckpt_scalers else 'v1 fallback fit'}, pit=OK)"
        )
        _MODEL_CACHE[key] = models
        return models, scaled_panel

    # PHASE in ("auto", "train_only"): 训缺 seed (ACTIVE_SEEDS 内) + 落 ckpt
    # ★ v3 差距 ①: 用 train_asof 校验标签前视 (从 dates 中找 ≤ bar_year-1 年末的最后日期)
    train_asof = _train_asof_for_year(dates, bar_year)
    train_idxs, val_idxs = _train_window_indices(
        dates, bar_year, SEQ_LEN, is_monthly=is_monthly, train_asof=train_asof,
    )
    if not train_idxs:
        _log(f"d={dataset_id} y={bar_year}: 无有效 train_idxs, 跳过训练 (dates_len={len(dates)} is_monthly={is_monthly} train_asof={train_asof.date()})")
        _write_status("train_skip_no_idx", dataset_id=dataset_id, bar_year=bar_year, train_asof=str(train_asof))
        return [], raw_panel
    if not val_idxs:
        _log(f"d={dataset_id} y={bar_year}: ⚠️ 无有效 val_idxs, 训练时 val_ic 全程 NaN (best_state 保留最后 epoch)")

    # ★ v2: 训练前 fit_scaler 一次 (anchor ≤ 2016-12-31), 训练用 scaled_panel + 落 ckpt 持久化 scaler
    scaler_used = _fit_scaler(raw_panel, dates)
    scaled_panel = _apply_scaler(raw_panel, scaler_used)
    _SCALER_CACHE[key] = scaler_used

    # ★ v3: 训练启动事件
    _write_status(
        "train_year_start", dataset_id=dataset_id, bar_year=bar_year,
        train_asof=str(train_asof.date()),
        train_dates=len(train_idxs), val_dates=len(val_idxs),
        symbols=len(symbols), feature_dim=feature_dim,
        device=str(DEVICE), max_epochs=MAX_EPOCHS,
        active_seeds=list(ACTIVE_SEEDS),
    )

    label_cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    input_dim = scaled_panel.shape[-1]
    seed_stats_collected: list[dict] = []
    for seed in ACTIVE_SEEDS:
        # 若 ckpt 已存在, 跳过训练
        existing = _load_ckpt(dataset_id, bar_year, seed, n_risk)
        if existing is not None:
            _log(f"d={dataset_id} y={bar_year} seed={seed}: ckpt 已存在, 跳过训练 (best_val_ic={existing[1].get('best_val_ic')})")
            seed_stats_collected.append({"seed": seed, "best_val_ic": existing[1].get("best_val_ic"), "skipped": True})
            continue
        model, stats = _train_one_seed(
            seed, dataset_id, bar_year, scaled_panel, dates, close_adj, symbols,
            train_idxs, val_idxs, n_risk, label_cache, monthly_to_daily,
        )
        # ★ v3: 落盘 ckpt 时传 scaler + audit 4 字段 + train_asof_override
        ckpt_path = _save_ckpt(
            model, dataset_id, bar_year, seed, n_risk, input_dim, stats,
            scaler=scaler_used,
            symbols=symbols,
            trained_at_bar=current_t,
            dates=dates,
            train_idxs=train_idxs,
            val_idxs=val_idxs,
            train_asof_override=train_asof,
        )
        seed_stats_collected.append(stats)
        _write_metrics(
            "ckpt_saved", dataset_id=dataset_id, bar_year=bar_year, seed=seed,
            best_val_ic=stats.get("best_val_ic"),
            epochs_ran=stats.get("epochs_ran"),
            ckpt_path=str(ckpt_path),
        )
        _log(f"d={dataset_id} y={bar_year} seed={seed} 完成 best_val_ic={stats['best_val_ic']} → {ckpt_path.relative_to(ROUND_DIR.parent.parent) if ROUND_DIR.parent.parent in ckpt_path.parents else ckpt_path}")

    # ★ v3 差距 ④: 写 manifest (同 dataset/year 所有 seed 汇总, 供 align 一站式审计)
    try:
        period = _serving_period_meta(int(bar_year))
        manifest_path = _write_checkpoint_manifest(
            dataset_id=dataset_id, bar_year=bar_year, feature_dim=feature_dim,
            serving_start=period["serving_start"], serving_end=period["serving_end"],
            train_asof=train_asof.strftime("%Y-%m-%d"),
            label_cutoff_alpha=period["label_cutoff_alpha"],
            label_cutoff_risk=period["label_cutoff_risk"],
            trained_at_bar=current_t,
            dates=dates, train_idxs=train_idxs, val_idxs=val_idxs,
            symbols=symbols, seed_stats=seed_stats_collected,
        )
        _log(f"d={dataset_id} y={bar_year}: manifest → {manifest_path.name}")
    except Exception as exc:
        _log(f"d={dataset_id} y={bar_year}: ⚠️ manifest 写入失败 {exc!r}")

    _write_status(
        "train_year_done", dataset_id=dataset_id, bar_year=bar_year,
        seed_count=len(seed_stats_collected),
    )

    if PHASE == "train_only":
        # train_only: 不返模型, calc 上层会返 NaN (后续 infer_only 阶段加载推理)
        return [], scaled_panel

    # PHASE=auto: 加载磁盘所有 seed (含 ACTIVE_SEEDS 外可能由其他进程跑的) 做 ensemble
    seed_models = _load_all_seed_ckpts(dataset_id, bar_year, n_risk, expected_feature_dim=feature_dim)
    if not seed_models:
        _log(f"d={dataset_id} y={bar_year}: ⚠️ PHASE=auto 训完后磁盘无 ckpt, 训练可能失败")
        return [], scaled_panel
    models = [m for _, m, _, _ in seed_models]
    _MODEL_CACHE[key] = models
    ready_from = pd.Timestamp(f"{bar_year}-01-01")
    _MODEL_READY_FROM[key] = ready_from
    _LABEL_CACHE[key] = label_cache
    return models, scaled_panel


# ============================================================================
# 共用 calc 工具
# ============================================================================

def _build_d1_panel_for_bar(
    data: dict, bar_date: pd.Timestamp
) -> tuple[np.ndarray, pd.Index, list[str], pd.DataFrame]:
    """构造 D1 **raw** panel (未 scaled) 直至 bar_date.

    ★ v2 (2026-05-26): 不再返回 scaler — scaler 由 _ensure_models 处理:
       推理路径用 ckpt 内 scaler, 训练路径 fit_scaler + 落 ckpt.
    """
    bar_date = pd.Timestamp(bar_date)
    frames, close_adj, symbols = _build_d1_features(data)
    # _build_d1_features 内部已用 _as_float 转 DatetimeIndex; 这里安全比较
    valid_dates = [d for d in frames[0].index if pd.Timestamp(d) <= bar_date]
    frames = [f.loc[valid_dates] for f in frames]
    close_adj = close_adj.loc[[d for d in close_adj.index if pd.Timestamp(d) <= bar_date]]
    raw_panel, dates = _stack_raw_panel(frames, symbols)
    return raw_panel, dates, symbols, close_adj


def _build_d2_panel_for_bar(
    data: dict, bar_date: pd.Timestamp
) -> tuple[np.ndarray, pd.Index, list[str], pd.DataFrame, dict[int, int]]:
    """构造 D2 **raw** panel (月频, 未 scaled) + 月→日映射.

    ★ v2 (2026-05-26): 同 D1, scaler 由 _ensure_models 处理.
    """
    bar_date = pd.Timestamp(bar_date)
    frames, close_adj, symbols = _build_d2_features(data)
    valid_m_dates = [d for d in frames[0].index if pd.Timestamp(d) <= bar_date]
    frames = [f.loc[valid_m_dates] for f in frames]
    close_adj = close_adj.loc[[d for d in close_adj.index if pd.Timestamp(d) <= bar_date]]
    raw_panel, dates = _stack_raw_panel(frames, symbols)
    # 月→日映射: 每个月末日期 → 日频 close_adj 中对应行号 (月末或之前最后一日)
    daily_dates = list(close_adj.index)
    monthly_to_daily = {}
    for mi, m_ts in enumerate(dates):
        # 找 daily_dates 中 <= m_ts 的最大行号
        for di in range(len(daily_dates) - 1, -1, -1):
            if daily_dates[di] <= m_ts:
                monthly_to_daily[mi] = di
                break
    return raw_panel, dates, symbols, close_adj, monthly_to_daily


# ============================================================================
# Factor 类 (4 个: D1 / D2 / COMBINED / RISK)
# ============================================================================

# 共享 dependencies 列表 (D1 + D2 全字段, 4 个 Factor 都用相同 deps 简化)
_ALL_DEPS = (
    Dependency(OPEN, window=HISTORY_WINDOW),
    Dependency(HIGH, window=HISTORY_WINDOW),
    Dependency(LOW, window=HISTORY_WINDOW),
    Dependency(CLOSE, window=HISTORY_WINDOW),
    Dependency(VOLUME, window=HISTORY_WINDOW),
    Dependency(VWAP, window=HISTORY_WINDOW),
    Dependency(TURNOVER, window=HISTORY_WINDOW),
    Dependency(ADJ, window=HISTORY_WINDOW),
    Dependency(MARKET_CAP, window=HISTORY_WINDOW),
    Dependency(AMOUNT, window=HISTORY_WINDOW),
    Dependency(INDUSTRY, window=HISTORY_WINDOW, sparse_ffill=True),
    Dependency(NP_TTM, window=HISTORY_WINDOW),
    Dependency(REVENUE_TTM, window=HISTORY_WINDOW),
    Dependency(TOTAL_PROFIT_TTM, window=HISTORY_WINDOW),
    Dependency(TOTAL_ASSETS, window=HISTORY_WINDOW),
    Dependency(TOTAL_EQUITY, window=HISTORY_WINDOW),
    Dependency(TOTAL_LIAB, window=HISTORY_WINDOW),
    Dependency(OCF, window=HISTORY_WINDOW),
)


class ABCMAlphaD1Factor(BaseFactor):
    """ABCM 数据集 1 (日频) Alpha 因子. K=1."""

    factor_code = "ABCM_ALPHA_D1"
    factor_name = "ABCM数据集1 Alpha"
    author = "panyue"
    version = "1.0.1"
    category = "other"
    market = "CN_STOCK"
    frequency = "2W"
    description = "ABCM 日频端到端 GRU+ASTGNN, 输出 K=1 alpha (D1 13 字段输入)"
    origin = "research_replication"

    dependencies = _ALL_DEPS

    def calc(self, data: dict) -> pd.Series:
        bar_date = pd.Timestamp(data[CLOSE].index[-1])
        bar_year = bar_date.year

        # ★ v2: _build_d1_panel_for_bar 返 raw_panel (未 scaled); _ensure_models 内部根据 PHASE
        #       决定 scaler 来源 (推理→ckpt scaler, 训练→fit + 落 ckpt). rnn r1 失败经验#2.
        raw_panel, dates, symbols, close_adj = _build_d1_panel_for_bar(data, bar_date)
        if raw_panel.shape[0] < SEQ_LEN + 1 or raw_panel.shape[1] < 64:
            return pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)

        models, scaled_panel = _ensure_models(
            "d1", bar_year, raw_panel, dates, close_adj, symbols, N_RISK_D1
        )
        if not models:
            return pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)

        alpha, risk = _infer_abcm(models, scaled_panel, symbols, N_RISK_D1)
        _save_risk_to_disk(bar_date, "d1", risk, symbols)

        out = pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)
        for i, sym in enumerate(symbols):
            if sym in out.index:
                out[sym] = alpha[i]
        return out


class ABCMAlphaD2Factor(BaseFactor):
    """ABCM 数据集 2 (月频) Alpha 因子. K=1."""

    factor_code = "ABCM_ALPHA_D2"
    factor_name = "ABCM数据集2 Alpha"
    author = "panyue"
    version = "1.0.1"
    category = "other"
    market = "CN_STOCK"
    frequency = "2W"
    description = "ABCM 月频端到端 GRU+ASTGNN, 输出 K=1 alpha (D2 14 字段输入)"
    origin = "research_replication"

    dependencies = _ALL_DEPS

    def calc(self, data: dict) -> pd.Series:
        bar_date = pd.Timestamp(data[CLOSE].index[-1])
        bar_year = bar_date.year

        # ★ Bug 4 修复 (2026-05-26): D2 calc 不再 silent fallback
        # 原 bug: SMOKE 直接走 mock zscore, production 模式跳过 D2 真训练 (smoke cheating)
        # 修复: D2 也走真训练, 数据不足时 raise (而非 silent zscore)
        # ★ v2 (2026-05-26): 返 raw_panel (未 scaled), scaler 由 _ensure_models 处理.
        raw_panel, dates, symbols, close_adj, m2d = _build_d2_panel_for_bar(data, bar_date)

        # 数据不足 production assertion (而非 silent fallback)
        if raw_panel.shape[0] < SEQ_LEN + 1:
            raise RuntimeError(
                f"D2 raw_panel.shape[0]={raw_panel.shape[0]} < SEQ_LEN+1={SEQ_LEN+1} "
                f"(bar_date={bar_date}). 月频数据不足. 检查 HISTORY_WINDOW 是否够覆盖 SEQ_LEN 个月. "
                f"SMOKE 模式应该用 mini smoke 跑真训练而非 silent zscore."
            )
        if raw_panel.shape[1] < 64:
            raise RuntimeError(
                f"D2 raw_panel.shape[1]={raw_panel.shape[1]} < 64 stocks (bar_date={bar_date}). "
                f"股票池不足. 检查 _common_symbols 在月频特征 intersection 后是否过严."
            )

        models, scaled_panel = _ensure_models(
            "d2", bar_year, raw_panel, dates, close_adj, symbols, N_RISK_D2,
            monthly_to_daily=m2d,
        )
        if not models:
            return pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)

        alpha, risk = _infer_abcm(models, scaled_panel, symbols, N_RISK_D2)
        _save_risk_to_disk(bar_date, "d2", risk, symbols)

        out = pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)
        for i, sym in enumerate(symbols):
            if sym in out.index:
                out[sym] = alpha[i]
        return out


class Factor(BaseFactor):
    """ABCM 合成 Alpha (主因子, factor_code=ABCM_ALPHA_COMBINED). SPEC §4.7."""

    factor_code = "ABCM_ALPHA_COMBINED"
    factor_name = "ABCM协同挖掘合成Alpha"
    author = "panyue"
    version = "1.0.1"
    category = "other"
    market = "CN_STOCK"
    frequency = "2W"
    description = "RNN+ASTGNN双头网络, alpha与risk联合训练后合成 (D1+D2 数据集 alpha 等权)"
    origin = "research_replication"

    dependencies = (
        Dependency("ABCM_ALPHA_D1", window=1),
        Dependency("ABCM_ALPHA_D2", window=1),
    )

    def calc(self, data: dict) -> pd.Series:
        d1 = data["ABCM_ALPHA_D1"].iloc[-1]
        d2 = data["ABCM_ALPHA_D2"].iloc[-1]
        # 截面 zscore 后等权合成
        def cs_z(s: pd.Series) -> pd.Series:
            v = s.dropna()
            if len(v) < 10 or v.std() < 1e-9:
                return s * 0.0
            return (s - v.mean()) / v.std()
        d1_z = cs_z(d1)
        d2_z = cs_z(d2)
        # 用所有 symbols 的并集
        all_syms = d1_z.index.union(d2_z.index)
        d1_z = d1_z.reindex(all_syms).fillna(0.0)
        d2_z = d2_z.reindex(all_syms).fillna(0.0)
        return (d1_z + d2_z) / 2.0


class ABCMRiskFactor(BaseFactor):
    """ABCM 联合 Risk Factors (20 = 12 D1 + 8 D2). 从 risk_cache 读, 不重训."""

    factor_code = "ABCM_RISK"
    factor_name = "ABCM联合 Risk Factors"
    author = "panyue"
    version = "1.0.1"
    category = "other"
    market = "CN_STOCK"
    frequency = "2W"
    description = "ABCM 双数据集 risk head 输出拼接 (D1=12 + D2=8 = 20 个 risk factor)"
    origin = "research_replication"

    # 必须依赖 D1/D2 触发它们先跑 (保证 risk_cache 已写)
    dependencies = (
        Dependency("ABCM_ALPHA_D1", window=1),
        Dependency("ABCM_ALPHA_D2", window=1),
    )

    def calc(self, data: dict) -> pd.Series:
        bar_date = pd.Timestamp(data["ABCM_ALPHA_D1"].index[-1])

        risk_d1, sym_d1 = _load_risk_from_disk(bar_date, "d1")
        risk_d2, sym_d2 = _load_risk_from_disk(bar_date, "d2")

        if risk_d1 is None or risk_d2 is None:
            _log(f"risk cache miss bar_date={bar_date}: d1={risk_d1 is None}, d2={risk_d2 is None}")
            return pd.Series(np.nan, index=list(data["ABCM_ALPHA_D1"].columns), dtype=np.float32)

        # 简化版本: 把 20 维 risk 折叠成单值标量 (第一主成分 / 等权平均都不太对)
        # 但 BaseFactor.calc 应返回 Series (单值/symbol)
        # 这里取 20 维 norm 作为代表 (后续 standard 阶段可能需拆 20 个独立 factor_code)
        # ★ 注: SPEC §7 中 ABCM_RISK 是 "20 risk factor 拼接", 但 BaseFactor 单输出限制
        #    此处先返回 risk_d1+risk_d2 norm 作为 placeholder; align(full) 阶段可调整
        all_syms = list(set(sym_d1) | set(sym_d2))
        out = pd.Series(np.nan, index=list(data["ABCM_ALPHA_D1"].columns), dtype=np.float32)
        d1_norm = pd.Series(np.linalg.norm(risk_d1, axis=1), index=sym_d1)
        d2_norm = pd.Series(np.linalg.norm(risk_d2, axis=1), index=sym_d2)
        combined = (d1_norm.reindex(all_syms).fillna(0) + d2_norm.reindex(all_syms).fillna(0)) / 2.0
        for sym, val in combined.items():
            if sym in out.index:
                out[sym] = val
        return out
