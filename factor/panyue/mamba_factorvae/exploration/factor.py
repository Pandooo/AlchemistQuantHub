"""
Factor: MAMBA_FVAE_COMBINED (主) / MAMBA_FVAE_DAILY / MAMBA_FVAE_WEEKLY / MAMBA_FVAE_INTRADAY
SPEC: factor/panyue/mamba_factorvae/SPEC.md (v0.1.0)

Mamba-FactorVAE 两阶段架构:
  Stage-1: 3 个独立 Mamba+FactorVAE 模型 (Daily 13维 / Weekly 13维 / Intraday 22维)
           各输出因子值 f + 方差 v (multi-seed ensemble)
  Stage-2: 方差感知 VAE 合成器 — 精度加权先验 + 变分细化 → 最终合成因子

Artifact commands:
  train:YEAR_START-YEAR_END   — 训练指定年份范围的 ckpt (skip_score=True)
  infer:all                   — 跳过训练, 加载所有 ckpt 推理
"""
from __future__ import annotations

import json
import math
import os
import random
import time
from copy import deepcopy
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.utils.checkpoint as _torch_ckpt
from torch import nn
import torch.nn.functional as F_torch

from quant_core.factor import (
    BaseFactor, Dependency, FactorArtifactRequest, FactorArtifactResponse,
)


# ============================================================================
# 常量 (SPEC §3)
# ============================================================================

# 公共训练超参 (ABCM / 系列 91 基准)
_SMOKE_FLAG = os.environ.get("AQH_MFVAE_SMOKE") or os.environ.get("AQH_SMOKE")
SEQ_LEN = 5 if _SMOKE_FLAG else int(os.environ.get("MFVAE_SEQ_LEN", "30"))
LEARNING_RATE = 1e-3
DROPOUT = 0.1
GRAD_CLIP = 3.0
EARLY_STOP_PATIENCE = 2 if _SMOKE_FLAG else int(os.environ.get("AQH_MFVAE_PATIENCE", "20"))
N_SEEDS = 5
TRAIN_WINDOW_YEARS = 10
VAL_WINDOW_YEARS = 1
# r2 华源研报挖掘(系列104): 训练锚点月度 stride 去重叠标签采样, 降标签自相关过拟合 (1=每日, 21=月度)
TRAIN_STRIDE = int(os.environ.get("MFVAE_TRAIN_STRIDE", "1"))
WINSORIZE_THRESHOLD = 7.0
PREPROCESS_ANCHOR_DATE = pd.Timestamp("2016-12-31")
FILLNA_VALUE = 0.0

# Mamba 编码器 (SPEC §3.2)
D_MODEL = int(os.environ.get("MFVAE_D_MODEL", "64"))
N_ENC = int(os.environ.get("MFVAE_N_ENC", "2"))
D_STATE = 16
D_CONV = 4
EXPAND = 2

# FactorVAE 头 (SPEC §3.3)
K_LATENT = int(os.environ.get("MFVAE_K_LATENT", "8"))
D_LOAD = K_LATENT
BETA_KL = float(os.environ.get("MFVAE_BETA_KL", "0.005"))
# 训练目标对齐 IC (r2 华源研报挖掘: soft-RankIC + decorr + 轻 NLL 配比, 借鉴同族 xLSTM-FactorVAE
# 用户 2026-06-20 强制裁决 "RankIC 与 decorrelation 必须进入训练目标函数")
GAMMA_IC = float(os.environ.get("MFVAE_GAMMA_IC", "0.0"))          # soft-RankIC 辅助损失权重 (xLSTM=1.0)
DELTA_DECORR = float(os.environ.get("MFVAE_DELTA_DECORR", "0.0"))  # score 对当日输入暴露去相关 (xLSTM=1.0)
W_NLL = float(os.environ.get("MFVAE_W_NLL", "1.0"))               # NLL 主损失权重 (xLSTM 把生成项压到 0.1)
SOFT_RANK_TAU = float(os.environ.get("MFVAE_SOFT_RANK_TAU", "0.1"))
NLL_XS_STANDARDIZE = os.environ.get("MFVAE_NLL_XS_STD", "0") == "1"  # rank1a: NLL 内对 mu/y 做截面 zscore (默认关)

# 性能 (2026-06-21 架构改造): 支持 all-stock × D96 大规模训练
CKPT_CHUNK = int(os.environ.get("MFVAE_CKPT_CHUNK", "0"))    # >0: 编码器按股票分块梯度检查点 (峰值显存 O(N×d_model + 块×seq×d_model), 解锁更大 D/全股/截面层)
USE_AMP_BF16 = os.environ.get("MFVAE_AMP", "0") == "1"       # bf16 autocast 提速~1.5-2x (selective_scan 内部已 custom_fwd 保 fp32, 无需 GradScaler)

# 热启动 (SPEC §3.4)
RHO_WARM = 0.8
ETA_WARM = 3e-4
R_COLD = 3

# Stage-2 合成 (SPEC §3.5)
M_MODELS = 3
K_SYN = 4
BETA_SYN = 0.01

# 标签 / 回测 (SPEC §3.6)
PRED_HORIZON = 21
TRAIN_START_YEAR = 2007

# 环境变量
SMOKE = bool(_SMOKE_FLAG)
HISTORY_WINDOW = 400 if SMOKE else int(os.environ.get("AQH_MFVAE_HISTORY", "3000"))
MAX_EPOCHS = 2 if SMOKE else int(os.environ.get("AQH_MFVAE_EPOCHS", "200"))
_SEED_START = int(os.environ.get("MFVAE_SEED_START", "0"))
_SEED_END = int(os.environ.get("MFVAE_SEED_END", str(N_SEEDS)))
ACTIVE_SEEDS = (0,) if SMOKE else tuple(range(_SEED_START, _SEED_END))
MAX_DATES_PER_EPOCH = 8 if SMOKE else int(os.environ.get("AQH_MFVAE_DATES_PER_EPOCH", "0"))
MAX_TRAIN_STOCKS = 200 if SMOKE else int(os.environ.get("AQH_MFVAE_TRAIN_STOCKS", "0"))
EVAL_CHUNK_SIZE = 200 if SMOKE else int(os.environ.get("AQH_MFVAE_EVAL_CHUNK", "512"))
PHASE = os.environ.get("MFVAE_PHASE", "auto")

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
torch.set_num_threads(int(os.environ.get("AQH_MFVAE_TORCH_THREADS", "4")))


# ============================================================================
# Matrix 字段名 (SPEC §5)
# ============================================================================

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

# Intraday 22 维 matrix (construct 阶段构建, provisional)
_INTRADAY_FIELDS = [
    "mamba_fvae_intraday_ret_mean", "mamba_fvae_intraday_ret_std",
    "mamba_fvae_intraday_ret_skew", "mamba_fvae_intraday_ret_kurt",
    "mamba_fvae_intraday_rvol", "mamba_fvae_intraday_rskew",
    "mamba_fvae_intraday_vol_mean", "mamba_fvae_intraday_vol_std",
    "mamba_fvae_intraday_vol_morning_pct", "mamba_fvae_intraday_vol_close_pct",
    "mamba_fvae_intraday_sdvhhi", "mamba_fvae_intraday_sdvvol",
    "mamba_fvae_intraday_up_vol_ratio", "mamba_fvae_intraday_intraday_ret",
    "mamba_fvae_intraday_overnight_ret", "mamba_fvae_intraday_high_low_range",
    "mamba_fvae_intraday_body_pct", "mamba_fvae_intraday_upper_shadow",
    "mamba_fvae_intraday_lower_shadow", "mamba_fvae_intraday_extreme_ret_sum",
    "mamba_fvae_intraday_jump_count", "mamba_fvae_intraday_vwap_close_ratio",
]


# ============================================================================
# Checkpoint 路径 + Runtime
# ============================================================================

ROUND_DIR = Path(os.environ.get(
    "AQH_FACTOR_ROUND_DIR",
    str(Path(__file__).resolve().parents[1] / "rounds" / "r1"),
))
CHECKPOINT_DIR = ROUND_DIR / "checkpoints"
RUNTIME_DIR = Path(os.environ.get("AQH_MFVAE_RUNTIME_DIR", str(ROUND_DIR / "runtime")))
LOG_FILE = Path(os.environ.get("AQH_MFVAE_LOG_FILE", str(RUNTIME_DIR / "mfvae_train.log")))
CKPT_VERSION = 1


def _log(msg: str) -> None:
    line = f"[MFVAE] {time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as fp:
            fp.write(line + "\n")
    except Exception:
        pass


def _ckpt_path(dataset_id: str, bar_year: int, seed: int) -> Path:
    return CHECKPOINT_DIR / dataset_id / f"year_{bar_year}_seed_{seed}.pt"


def _save_ckpt(
    model: nn.Module, dataset_id: str, bar_year: int, seed: int,
    input_dim: int, meta: dict, scaler: dict[str, np.ndarray] | None = None,
) -> Path:
    path = _ckpt_path(dataset_id, bar_year, seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "ckpt_version": CKPT_VERSION,
        "state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
        "dataset_id": dataset_id, "bar_year": int(bar_year), "seed": int(seed),
        "input_dim": int(input_dim), "seq_len": SEQ_LEN,
        "serving_start": f"{bar_year}-01-01", "serving_end": f"{bar_year}-12-31",
        "scaler": ({k: v.astype(np.float32) for k, v in scaler.items()} if scaler else None),
        "best_val_ic": meta.get("best_val_ic"),
        "epochs_ran": meta.get("epochs_ran"),
        "saved_at": datetime.now().isoformat(timespec="seconds"),
    }
    tmp = path.with_suffix(".pt.tmp")
    torch.save(payload, tmp)
    tmp.replace(path)
    return path


def _load_ckpt(
    dataset_id: str, bar_year: int, seed: int, input_dim: int,
) -> tuple[nn.Module, dict, dict[str, np.ndarray] | None] | None:
    path = _ckpt_path(dataset_id, bar_year, seed)
    if not path.exists():
        return None
    try:
        payload = torch.load(path, map_location="cpu", weights_only=False)
    except TypeError:
        payload = torch.load(path, map_location="cpu")
    ckpt_dim = payload.get("input_dim", -1)
    if int(ckpt_dim) != int(input_dim):
        return None
    model = _MambaFactorVAENet(input_dim)
    model.load_state_dict(payload["state_dict"])
    model.eval()
    scaler = (
        {k: np.asarray(v, dtype=np.float32) for k, v in payload["scaler"].items()}
        if payload.get("scaler") else None
    )
    return model, payload, scaler


def _load_all_seed_ckpts(
    dataset_id: str, bar_year: int, input_dim: int,
) -> list[tuple[int, nn.Module, dict, dict[str, np.ndarray] | None]]:
    results = []
    ckpt_dir = CHECKPOINT_DIR / dataset_id
    if ckpt_dir.exists():
        import re
        pat = re.compile(rf"year_{bar_year}_seed_(\d+)\.pt")
        seeds_found = sorted(
            int(m.group(1)) for f in ckpt_dir.iterdir()
            if (m := pat.match(f.name))
        )
    else:
        seeds_found = list(range(N_SEEDS))
    for seed in seeds_found:
        out = _load_ckpt(dataset_id, bar_year, seed, input_dim)
        if out is not None:
            model, payload, scaler = out
            results.append((seed, model, payload, scaler))
    return results


# ============================================================================
# 方差磁盘缓存 (Stage-1 → Stage-2 传递, 类似 ABCM risk cache)
# ============================================================================

_VARIANCE_CACHE_DIR = ROUND_DIR / "variance_cache"


def _save_variance(bar_date: pd.Timestamp, ds_id: str, var: np.ndarray, syms: list[str]):
    _VARIANCE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    d = pd.Timestamp(bar_date).strftime("%Y%m%d")
    np.savez(_VARIANCE_CACHE_DIR / f"{ds_id}_{d}.npz",
             variance=var.astype(np.float32), symbols=np.array(syms, dtype=object))


def _load_variance(bar_date: pd.Timestamp, ds_id: str):
    d = pd.Timestamp(bar_date).strftime("%Y%m%d")
    path = _VARIANCE_CACHE_DIR / f"{ds_id}_{d}.npz"
    if not path.exists():
        return None, None
    arr = np.load(path, allow_pickle=True)
    return arr["variance"], list(arr["symbols"])


# ============================================================================
# 内存缓存
# ============================================================================

_MODEL_CACHE: dict[tuple, list[nn.Module]] = {}
_SCALER_CACHE: dict[tuple, dict[str, np.ndarray]] = {}
_MODEL_READY_FROM: dict[tuple, pd.Timestamp] = {}


# ============================================================================
# Mamba Block (SPEC §4.2.A — CUDA kernel 优先, 纯 PyTorch fallback)
# ============================================================================

try:
    from mamba_ssm.ops.selective_scan_interface import selective_scan_fn as _cuda_scan_fn
    _HAS_MAMBA_CUDA = True
except ImportError:
    _HAS_MAMBA_CUDA = False

if _HAS_MAMBA_CUDA:
    _log(f"mamba-ssm CUDA kernel available — using fused selective_scan")
else:
    _log(f"mamba-ssm not found — falling back to pure PyTorch scan (slow for long sequences)")


class _RMSNorm(nn.Module):
    def __init__(self, d: int, eps: float = 1e-5):
        super().__init__()
        self.eps = eps
        self.weight = nn.Parameter(torch.ones(d))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x * torch.rsqrt(x.pow(2).mean(-1, keepdim=True) + self.eps) * self.weight


@torch.cuda.amp.custom_fwd(cast_inputs=torch.float32)
def _selective_scan_fallback(u, A_log, B, C, delta):
    """顺序选择性扫描 (纯 PyTorch fallback). 强制 FP32 防 AMP 溢出."""
    batch, L, D_inner = u.shape
    N = A_log.shape[1]

    A = -torch.exp(A_log)
    dA = torch.exp(delta.unsqueeze(-1) * A)
    dB_u = delta.unsqueeze(-1) * B.unsqueeze(2) * u.unsqueeze(-1)

    h = torch.zeros(batch, D_inner, N, device=u.device, dtype=u.dtype)
    ys = []
    for t in range(L):
        h = dA[:, t] * h + dB_u[:, t]
        y_t = (h * C[:, t].unsqueeze(1)).sum(-1)
        ys.append(y_t)
    return torch.stack(ys, dim=1)


def _selective_scan(u, A_log, B, C, delta):
    """u: (B,L,D), A_log: (D,N), B: (B,L,N), C: (B,L,N), delta: (B,L,D)"""
    if _HAS_MAMBA_CUDA:
        # selective_scan CUDA 核要求所有输入同 dtype, 不支持 bf16 autocast 混合精度
        # → 显式禁用 autocast + 全部 fp32 (scan 保 fp32 正确), 输出转回 caller dtype 让线性层继续 bf16
        out_dtype = u.dtype
        with torch.autocast(device_type="cuda", enabled=False):
            A = -torch.exp(A_log.float())  # (D, N)
            # CUDA kernel expects: u/delta=(B,D,L), B/C=(B,N,L)
            out = _cuda_scan_fn(
                u.transpose(1, 2).contiguous().float(),
                delta.transpose(1, 2).contiguous().float(),
                A.contiguous(),
                B.transpose(1, 2).contiguous().float(),
                C.transpose(1, 2).contiguous().float(),
                D=None, z=None, delta_bias=None, delta_softplus=False,
            )
        return out.transpose(1, 2).to(out_dtype)  # back to (B, L, D), 还原 caller dtype
    return _selective_scan_fallback(u, A_log, B, C, delta)


class _MambaBlock(nn.Module):
    """单个 Mamba block: RMSNorm → (SSM 分支 ⊗ 门控分支) → 输出投影 → 残差."""

    def __init__(self, d_model: int = D_MODEL, d_state: int = D_STATE,
                 d_conv: int = D_CONV, expand: int = EXPAND, dropout: float = DROPOUT):
        super().__init__()
        d_inner = d_model * expand
        self.norm = _RMSNorm(d_model)
        self.in_proj = nn.Linear(d_model, 2 * d_inner, bias=False)
        self.conv1d = nn.Conv1d(d_inner, d_inner, d_conv, padding=d_conv - 1, groups=d_inner)
        self.x_proj = nn.Linear(d_inner, d_state * 2 + d_inner, bias=False)
        self.dt_proj = nn.Linear(d_inner, d_inner)
        self.A_log = nn.Parameter(
            torch.log(torch.arange(1, d_state + 1, dtype=torch.float32)).unsqueeze(0).expand(d_inner, -1).clone()
        )
        self.D = nn.Parameter(torch.ones(d_inner))
        self.out_proj = nn.Linear(d_inner, d_model, bias=False)
        self.drop = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (B, L, d_model)
        residual = x
        x = self.norm(x)
        xz = self.in_proj(x)  # (B, L, 2*d_inner)
        d_inner = xz.shape[-1] // 2
        x_ssm, z = xz.split(d_inner, dim=-1)

        # Conv1d 分支
        x_conv = self.conv1d(x_ssm.transpose(1, 2))[:, :, :x_ssm.shape[1]].transpose(1, 2)
        x_conv = F_torch.silu(x_conv)

        # 选择性参数
        x_dbc = self.x_proj(x_conv)
        N = self.A_log.shape[1]
        delta_pre, B, C = x_dbc.split([d_inner, N, N], dim=-1)
        delta = F_torch.softplus(self.dt_proj(delta_pre))  # (B, L, d_inner)

        # 选择性扫描
        y = _selective_scan(x_conv, self.A_log, B, C, delta)
        y = y + x_conv * self.D  # skip connection with D

        # 门控
        y = y * F_torch.silu(z)
        y = self.out_proj(y)
        return self.drop(residual + y)


class _MambaEncoder(nn.Module):
    """SPEC §4.2.A: 输入投影 → N_enc Mamba blocks → 取末时刻."""

    def __init__(self, input_dim: int, d_model: int = D_MODEL, n_layers: int = N_ENC):
        super().__init__()
        self.input_proj = nn.Linear(input_dim, d_model)
        self.blocks = nn.ModuleList([_MambaBlock(d_model) for _ in range(n_layers)])
        self.norm_f = _RMSNorm(d_model)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (N_stocks, seq_len, d_in)
        x = self.input_proj(x)
        for block in self.blocks:
            x = block(x)
        x = self.norm_f(x)
        return x[:, -1, :]  # (N, d_model)


# ============================================================================
# FactorVAE Head (SPEC §4.2.B — prior / posterior / decoder)
# ============================================================================

class _FactorVAEHead(nn.Module):
    """FactorVAE: 截面潜因子模型.

    prior p(z|{e_i}): 从 stock embeddings 推断 K 维因子分布
    posterior q(z|{e_i},y): 训练期加入未来收益 (仅训练)
    decoder: ŷ_i = β_i · z, v_i = softplus(h(e_i))
    """

    def __init__(self, d_model: int = D_MODEL, k: int = K_LATENT, d_load: int = D_LOAD):
        super().__init__()
        # Prior: 截面聚合 → μ_prior, log_σ_prior
        self.prior_fc = nn.Sequential(nn.Linear(d_model, d_model), nn.ReLU(), nn.Linear(d_model, 2 * k))
        # Posterior (训练): 截面聚合 + y → μ_post, log_σ_post
        self.post_fc = nn.Sequential(nn.Linear(d_model + 1, d_model), nn.ReLU(), nn.Linear(d_model, 2 * k))
        # 个股载荷 β_i = g(e_i)
        self.loading = nn.Sequential(nn.Linear(d_model, d_load), nn.ReLU(), nn.Linear(d_load, k))
        # 个股方差 v_i = softplus(h(e_i))
        self.var_head = nn.Sequential(nn.Linear(d_model, d_load), nn.ReLU(), nn.Linear(d_load, 1))

    def _aggregate(self, embeddings: torch.Tensor) -> torch.Tensor:
        return embeddings.mean(dim=0, keepdim=True)  # (1, d_model)

    def encode_prior(self, embeddings: torch.Tensor):
        agg = self._aggregate(embeddings)  # (1, d_model)
        out = self.prior_fc(agg)  # (1, 2K)
        mu, log_sigma = out.chunk(2, dim=-1)
        return mu.squeeze(0), log_sigma.squeeze(0)  # (K,) each

    def encode_posterior(self, embeddings: torch.Tensor, y: torch.Tensor):
        agg_e = self._aggregate(embeddings)  # (1, d_model)
        y_mean = y[torch.isfinite(y)].mean().unsqueeze(0).unsqueeze(0) if torch.isfinite(y).any() else torch.zeros(1, 1, device=embeddings.device)
        inp = torch.cat([agg_e, y_mean], dim=-1)  # (1, d_model+1)
        out = self.post_fc(inp)
        mu, log_sigma = out.chunk(2, dim=-1)
        return mu.squeeze(0), log_sigma.squeeze(0)

    def reparameterize(self, mu: torch.Tensor, log_sigma: torch.Tensor) -> torch.Tensor:
        sigma = torch.exp(log_sigma).clamp(min=1e-6)
        return mu + sigma * torch.randn_like(sigma)

    def decode(self, embeddings: torch.Tensor, z: torch.Tensor):
        beta = self.loading(embeddings)  # (N, K)
        mu_y = (beta * z.unsqueeze(0)).sum(-1)  # (N,)
        v = F_torch.softplus(self.var_head(embeddings)).squeeze(-1) + 1e-6  # (N,)
        return mu_y, v, beta

    def forward(self, embeddings: torch.Tensor, y: torch.Tensor | None = None):
        mu_prior, log_sigma_prior = self.encode_prior(embeddings)
        if y is not None:
            mu_post, log_sigma_post = self.encode_posterior(embeddings, y)
            z = self.reparameterize(mu_post, log_sigma_post)
            mu_y, v, beta = self.decode(embeddings, z)
            return mu_y, v, mu_prior, log_sigma_prior, mu_post, log_sigma_post, beta
        else:
            z = mu_prior  # 推理用先验均值
            mu_y, v, beta = self.decode(embeddings, z)
            return mu_y, v


# ============================================================================
# Stage-1 完整模型 (Mamba + FactorVAE)
# ============================================================================

class _MambaFactorVAENet(nn.Module):
    def __init__(self, input_dim: int, d_model: int = D_MODEL,
                 n_layers: int = N_ENC, k: int = K_LATENT):
        super().__init__()
        self.encoder = _MambaEncoder(input_dim, d_model, n_layers)
        self.bn = nn.BatchNorm1d(d_model)
        self.fvae = _FactorVAEHead(d_model, k)

    def forward(self, x: torch.Tensor, y: torch.Tensor | None = None):
        # x: (N, seq_len, d_in)
        if self.training and CKPT_CHUNK > 0 and x.shape[0] > CKPT_CHUNK:
            # 梯度检查点: 编码器逐股独立 → 按股票分块前向, 只存输出 embedding, 丢弃中间大激活;
            # 反向逐块重算还原激活再反传 (端到端梯度完整). 头/loss 仍在全截面 e 上算.
            parts = [
                _torch_ckpt.checkpoint(self.encoder, x[i:i + CKPT_CHUNK], use_reentrant=False)
                for i in range(0, x.shape[0], CKPT_CHUNK)
            ]
            e = torch.cat(parts, dim=0)  # (N, d_model)
        else:
            e = self.encoder(x)  # (N, d_model)
        if e.shape[0] > 1:
            e = self.bn(e)
        return self.fvae(e, y)


# ============================================================================
# Stage-2 合成器 (SPEC §4.4)
# ============================================================================

class _Stage2Synthesizer(nn.Module):
    """方差感知 VAE 合成: 精度加权先验 + 变分细化."""

    def __init__(self, m: int = M_MODELS, k_syn: int = K_SYN):
        super().__init__()
        self.prior_net = nn.Sequential(nn.Linear(m * 2, 32), nn.ReLU(), nn.Linear(32, 2 * k_syn))
        self.post_net = nn.Sequential(nn.Linear(m * 2 + 1, 32), nn.ReLU(), nn.Linear(32, 2 * k_syn))
        self.decoder = nn.Sequential(nn.Linear(k_syn + m, 32), nn.ReLU(), nn.Linear(32, 1))

    def forward(self, factors: torch.Tensor, variances: torch.Tensor,
                y: torch.Tensor | None = None):
        # factors: (N, M), variances: (N, M)
        inp = torch.cat([factors, variances], dim=-1)  # (N, 2M)

        # Prior
        agg = inp.mean(dim=0, keepdim=True)
        prior_out = self.prior_net(agg)
        mu_p, log_s_p = prior_out.chunk(2, dim=-1)

        if y is not None:
            y_mean = y[torch.isfinite(y)].mean().unsqueeze(0).unsqueeze(0) if torch.isfinite(y).any() else torch.zeros(1, 1, device=inp.device)
            post_inp = torch.cat([agg, y_mean], dim=-1)
            post_out = self.post_net(post_inp)
            mu_q, log_s_q = post_out.chunk(2, dim=-1)
            z = mu_q + torch.exp(log_s_q).clamp(min=1e-6) * torch.randn_like(log_s_q)
            dec_inp = torch.cat([z.expand(factors.shape[0], -1), factors], dim=-1)
            f_combined = self.decoder(dec_inp).squeeze(-1)
            return f_combined, mu_p.squeeze(0), log_s_p.squeeze(0), mu_q.squeeze(0), log_s_q.squeeze(0)
        else:
            z = mu_p
            dec_inp = torch.cat([z.expand(factors.shape[0], -1), factors], dim=-1)
            f_combined = self.decoder(dec_inp).squeeze(-1)
            return f_combined


# ============================================================================
# 损失函数 (SPEC §4.2.C)
# ============================================================================

def _kl_divergence(mu_q, log_s_q, mu_p, log_s_p):
    s_q = torch.exp(log_s_q).clamp(min=1e-6)
    s_p = torch.exp(log_s_p).clamp(min=1e-6)
    return 0.5 * (((mu_q - mu_p) / s_p).pow(2) + (s_q / s_p).pow(2) - 1 + 2 * (log_s_p - log_s_q)).sum()


# ---- 训练目标对齐 IC 的可微辅助损失 (移植自同族 xlstm_factorvae_multifreq) ----

def _torch_corr(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    a = a.float()
    b = b.float()
    mask = torch.isfinite(a) & torch.isfinite(b)
    if int(mask.sum().detach()) < 3:
        return torch.zeros((), dtype=a.dtype, device=a.device)
    aa = a[mask] - a[mask].mean()
    bb = b[mask] - b[mask].mean()
    denom = torch.sqrt((aa.pow(2).sum() + 1e-8) * (bb.pow(2).sum() + 1e-8))
    return (aa * bb).sum() / denom


def _torch_exact_rank(x: torch.Tensor) -> torch.Tensor:
    order = torch.argsort(x)
    ranks = torch.empty_like(x, dtype=torch.float32)
    ranks[order] = torch.arange(1, x.numel() + 1, dtype=torch.float32, device=x.device)
    return ranks


def _torch_soft_rank(x: torch.Tensor, *, tau: float = 0.1) -> torch.Tensor:
    x = x.float()
    x = (x - x.mean()) / (x.std(unbiased=False) + 1e-6)
    diff = (x.unsqueeze(1) - x.unsqueeze(0)) / max(float(tau), 1e-4)
    return 0.5 + torch.sigmoid(diff).sum(dim=1)


def _torch_soft_rankic(score: torch.Tensor, target_ret: torch.Tensor, *, tau: float = 0.1) -> torch.Tensor:
    score = score.float()
    target_ret = target_ret.float()
    mask = torch.isfinite(score) & torch.isfinite(target_ret)
    if int(mask.sum().detach()) < 20:
        return torch.zeros((), dtype=torch.float32, device=score.device)
    soft_score_rank = _torch_soft_rank(score[mask], tau=tau)
    with torch.no_grad():
        target_rank = _torch_exact_rank(target_ret[mask])
    return _torch_corr(soft_score_rank, target_rank)


def _decorrelation_penalty(score: torch.Tensor, exposures: torch.Tensor) -> torch.Tensor:
    score = score.float()
    exposures = exposures.float()
    if exposures.ndim == 1:
        exposures = exposures.unsqueeze(-1)
    valid = torch.isfinite(score) & torch.isfinite(exposures).all(dim=1)
    if int(valid.sum().detach()) < 20:
        return torch.zeros((), dtype=torch.float32, device=score.device)
    s = score[valid]
    x = exposures[valid]
    s = (s - s.mean()) / (s.std(unbiased=False) + 1e-6)
    x = x - x.mean(dim=0, keepdim=True)
    x_std = x.std(dim=0, unbiased=False, keepdim=True)
    keep = x_std.squeeze(0) > 1e-6
    if int(keep.sum().detach()) == 0:
        return torch.zeros((), dtype=torch.float32, device=score.device)
    x = x[:, keep] / x_std[:, keep]
    corr = (x * s.unsqueeze(1)).mean(dim=0)
    return corr.pow(2).mean()


def _factor_orthogonality_penalty(beta: torch.Tensor) -> torch.Tensor:
    """K 个潜因子之间的正交性惩罚 (华源系列91 因子正交惩罚 λ·‖corr(F,F)‖).

    beta: (N, K) 个股对 K 个潜因子的载荷. 截面上对 K 列做相关矩阵, 惩罚 off-diagonal
    平方均值 → 推动 K 个潜因子捕获互不相关 (正交) 的截面模式 = 内部权重集低相关性 (对齐华源 v3).
    """
    beta = beta.float()
    valid = torch.isfinite(beta).all(dim=1)
    if int(valid.sum().detach()) < 20:
        return torch.zeros((), dtype=torch.float32, device=beta.device)
    b = beta[valid]
    if b.shape[1] < 2:
        return torch.zeros((), dtype=torch.float32, device=beta.device)
    b = b - b.mean(dim=0, keepdim=True)
    std = b.std(dim=0, unbiased=False, keepdim=True)
    keep = std.squeeze(0) > 1e-6
    if int(keep.sum().detach()) < 2:
        return torch.zeros((), dtype=torch.float32, device=beta.device)
    b = b[:, keep] / std[:, keep]
    kk = b.shape[1]
    corr = (b.t() @ b) / b.shape[0]                       # (K, K) 截面相关矩阵
    off = corr - torch.diag(torch.diag(corr))             # 去对角
    return off.pow(2).sum() / (kk * (kk - 1))             # off-diagonal 平方均值


def _stage1_loss(mu_y, v, y, mu_prior, log_s_prior, mu_post, log_s_post, beta_kl_cur, beta=None):
    valid = torch.isfinite(y)
    if valid.sum() < 1:
        return torch.tensor(0.0, device=y.device, requires_grad=True), {}
    mu_v, v_v, y_v = mu_y[valid], v[valid], y[valid]
    # rank1a (可选): NLL 内对 mu/y 做截面 zscore, 让目标从拟合收益幅度转为拟合截面形状
    if NLL_XS_STANDARDIZE:
        mu_n = (mu_v - mu_v.mean()) / (mu_v.std(unbiased=False) + 1e-6)
        y_n = (y_v - y_v.mean()) / (y_v.std(unbiased=False) + 1e-6)
        nll = 0.5 * (torch.log(v_v) + (y_n - mu_n).pow(2) / v_v).mean()
    else:
        nll = 0.5 * (torch.log(v_v) + (y_v - mu_v).pow(2) / v_v).mean()
    kl = _kl_divergence(mu_post, log_s_post, mu_prior, log_s_prior)
    loss = W_NLL * nll + beta_kl_cur * kl
    parts = {"nll": float(nll.detach()), "kl": float(kl.detach())}
    # rank1b: soft-RankIC 辅助损失 (主判别信号, 直接对齐 RankIC 评价口径)
    if GAMMA_IC > 0:
        rankic = _torch_soft_rankic(mu_v, y_v, tau=SOFT_RANK_TAU)
        loss = loss + GAMMA_IC * (-rankic)
        parts["rankic"] = float(rankic.detach())
    # 🔒 锁定: K 个潜因子正交惩罚 (华源系列91 因子正交 = 内部权重集低相关性, 对齐 v3 核心成功因素)
    if DELTA_DECORR > 0 and beta is not None:
        ortho = _factor_orthogonality_penalty(beta)
        loss = loss + DELTA_DECORR * ortho
        parts["ortho"] = float(ortho.detach())
    return loss, parts


# ============================================================================
# 数据预处理 (SPEC §4.6, 沿用 ABCM)
# ============================================================================

def _as_float(frame: pd.DataFrame) -> pd.DataFrame:
    if all(pd.api.types.is_numeric_dtype(d) for d in frame.dtypes):
        out = frame.astype("float32", copy=False)
    else:
        out = frame.apply(pd.to_numeric, errors="coerce").astype("float32", copy=False)
    if not isinstance(out.index, pd.DatetimeIndex):
        out = out.copy()
        out.index = pd.to_datetime(out.index)
    return out


def _safe_ratio(a, b):
    return (a / b.replace(0, np.nan)).replace([np.inf, -np.inf], np.nan)


def _common_symbols(frames: list[pd.DataFrame]) -> list[str]:
    if not frames:
        return []
    common = set(frames[0].columns)
    for f in frames[1:]:
        common &= set(f.columns)
    return sorted(common)


def _fit_scaler(panel: np.ndarray, dates: pd.Index) -> dict[str, np.ndarray]:
    anchor = pd.to_datetime(dates) <= PREPROCESS_ANCHOR_DATE
    if anchor.sum() < SEQ_LEN:
        anchor = np.arange(len(dates)) < max(SEQ_LEN, len(dates) // 2)
    flat = panel[anchor].reshape(-1, panel.shape[-1])
    med = np.nanmedian(flat, axis=0)
    med = np.where(np.isfinite(med), med, 0.0)
    mad = np.nanmedian(np.abs(flat - med), axis=0)
    mad = np.where(np.isfinite(mad) & (mad > 1e-6), mad, 1.0)
    clipped = np.clip(panel, (med - WINSORIZE_THRESHOLD * mad).reshape(1, 1, -1),
                       (med + WINSORIZE_THRESHOLD * mad).reshape(1, 1, -1))
    flat2 = clipped[anchor].reshape(-1, panel.shape[-1])
    mean = np.nanmean(flat2, axis=0)
    mean = np.where(np.isfinite(mean), mean, 0.0)
    std = np.nanstd(flat2, axis=0)
    std = np.where(np.isfinite(std) & (std > 1e-6), std, 1.0)
    return {"med": med.astype(np.float32), "mad": mad.astype(np.float32),
            "mean": mean.astype(np.float32), "std": std.astype(np.float32)}


def _apply_scaler(panel: np.ndarray, scaler: dict[str, np.ndarray]) -> np.ndarray:
    arr = panel.astype(np.float32, copy=True)
    med, mad = scaler["med"].reshape(1, 1, -1), scaler["mad"].reshape(1, 1, -1)
    mean, std = scaler["mean"].reshape(1, 1, -1), scaler["std"].reshape(1, 1, -1)
    arr = np.clip(arr, med - WINSORIZE_THRESHOLD * mad, med + WINSORIZE_THRESHOLD * mad)
    arr = (arr - mean) / std
    return np.nan_to_num(arr, nan=FILLNA_VALUE, posinf=FILLNA_VALUE, neginf=FILLNA_VALUE).astype(np.float32)


# ============================================================================
# 特征构造 (SPEC §5.1)
# ============================================================================

def _build_daily_features(data: dict):
    """Daily 13 维: rawbar 6 + turnover + 6 衍生风险."""
    adj = _as_float(data[ADJ])
    o_adj = _as_float(data[OPEN]) * adj
    h_adj = _as_float(data[HIGH]) * adj
    l_adj = _as_float(data[LOW]) * adj
    c_adj = _as_float(data[CLOSE]) * adj
    vol = _as_float(data[VOLUME])
    vwap_adj = _as_float(data[VWAP]) * adj
    turn = _as_float(data[TURNOVER])
    amount = _as_float(data[AMOUNT])
    mv = _as_float(data[MARKET_CAP])

    ret1 = np.log(_safe_ratio(c_adj, c_adj.shift(1)))
    f1 = _safe_ratio(o_adj, c_adj) - 1
    f2 = _safe_ratio(h_adj, c_adj) - 1
    f3 = _safe_ratio(l_adj, c_adj) - 1
    f4 = ret1
    f5 = _safe_ratio(vwap_adj, c_adj) - 1
    f6 = np.log1p(vol.clip(lower=0.0))
    f7 = turn
    f8 = np.log(_safe_ratio(c_adj, c_adj.shift(5)))
    f9 = np.log(_safe_ratio(c_adj, c_adj.shift(10)))
    f10 = ret1.rolling(20, min_periods=5).std()
    ema12 = c_adj.ewm(span=12, adjust=False).mean()
    ema26 = c_adj.ewm(span=26, adjust=False).mean()
    f11 = _safe_ratio(ema12 - ema26, c_adj)
    f12 = _safe_ratio(amount, mv)
    f13 = np.log(mv.replace(0, np.nan)) ** 3 / 1e6

    frames = [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11, f12, f13]
    syms = _common_symbols(frames + [c_adj])
    return frames, c_adj, syms


def _build_weekly_features(data: dict):
    """Weekly 13 维: 与 Daily 同 schema, 底层为 5 日滚动聚合. 每日计算."""
    adj = _as_float(data[ADJ])
    o_adj = _as_float(data[OPEN]) * adj
    h_adj = _as_float(data[HIGH]) * adj
    l_adj = _as_float(data[LOW]) * adj
    c_adj = _as_float(data[CLOSE]) * adj
    vol = _as_float(data[VOLUME])
    vwap_adj = _as_float(data[VWAP]) * adj
    turn = _as_float(data[TURNOVER])
    amount = _as_float(data[AMOUNT])
    mv = _as_float(data[MARKET_CAP])

    # 5 日滚动聚合 K 线
    o_w = o_adj.shift(4)  # 5 日前开盘
    h_w = h_adj.rolling(5, min_periods=1).max()
    l_w = l_adj.rolling(5, min_periods=1).min()
    c_w = c_adj  # 当日收盘
    vol_w = vol.rolling(5, min_periods=1).sum()
    amt_w = amount.rolling(5, min_periods=1).sum()
    vwap_w = _safe_ratio(amt_w, vol_w)
    turn_w = turn.rolling(5, min_periods=1).sum()

    # 6 rawbar (Alpha360: ÷ close_w)
    f1 = _safe_ratio(o_w, c_w) - 1
    f2 = _safe_ratio(h_w, c_w) - 1
    f3 = _safe_ratio(l_w, c_w) - 1
    f4 = np.log(_safe_ratio(c_w, c_w.shift(5)))  # 周收益
    f5 = _safe_ratio(vwap_w, c_w) - 1
    f6 = np.log1p(vol_w.clip(lower=0.0))
    f7 = turn_w

    # 6 衍生 (用周频窗口)
    f8 = np.log(_safe_ratio(c_adj, c_adj.shift(25)))  # 5 周动量
    f9 = np.log(_safe_ratio(c_adj, c_adj.shift(50)))  # 10 周动量
    weekly_ret = np.log(_safe_ratio(c_w, c_w.shift(5)))
    f10 = weekly_ret.rolling(20, min_periods=5).std()
    ema12w = c_w.ewm(span=60, adjust=False).mean()  # 12 周 ≈ 60 日
    ema26w = c_w.ewm(span=130, adjust=False).mean()  # 26 周 ≈ 130 日
    f11 = _safe_ratio(ema12w - ema26w, c_w)
    f12 = _safe_ratio(amt_w, mv)
    f13 = np.log(mv.replace(0, np.nan)) ** 3 / 1e6

    frames = [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11, f12, f13]
    syms = _common_symbols(frames + [c_adj])
    return frames, c_adj, syms


def _build_intraday_features(data: dict):
    """Intraday 22 维: 从已构建的 matrix 读取. 如 matrix 缺失返回 None."""
    first_key = _INTRADAY_FIELDS[0]
    if first_key not in data:
        return None, None, None
    frames = []
    for f in _INTRADAY_FIELDS:
        if f not in data:
            return None, None, None
        frames.append(_as_float(data[f]))
    c_adj = _as_float(data[CLOSE]) * _as_float(data[ADJ])
    syms = _common_symbols(frames + [c_adj])
    return frames, c_adj, syms


# ============================================================================
# Panel 构造 + 标签 (SPEC §4.5)
# ============================================================================

def _stack_panel(frames, symbols):
    dates = frames[0].index
    for f in frames[1:]:
        dates = dates.intersection(f.index)
    aligned = [f.reindex(index=dates, columns=symbols).to_numpy(dtype=np.float32) for f in frames]
    return np.stack(aligned, axis=-1), dates


def _label_y(close_adj, idx, symbols, horizon=PRED_HORIZON):
    if idx + horizon >= len(close_adj):
        return np.full(len(symbols), np.nan, dtype=np.float32)
    p0 = close_adj.iloc[idx + 1].reindex(symbols)
    p1 = close_adj.iloc[idx + horizon].reindex(symbols)
    y = (p1 / p0.replace(0, np.nan) - 1).replace([np.inf, -np.inf], np.nan)
    return y.to_numpy(dtype=np.float32)


def _eval_rank_ic(pred, y):
    mask = np.isfinite(pred) & np.isfinite(y)
    if mask.sum() < 30:
        return np.nan
    a = pd.Series(pred[mask]).rank(pct=True).to_numpy()
    b = pd.Series(y[mask]).rank(pct=True).to_numpy()
    if np.nanstd(a) <= 1e-12 or np.nanstd(b) <= 1e-12:
        return np.nan
    return float(np.corrcoef(a, b)[0, 1])


# ============================================================================
# 训练循环 (SPEC §4.3 + §4.6 热启动)
# ============================================================================

def _train_window_indices(dates, bar_year, seq_len):
    years = pd.to_datetime(dates).year.to_numpy()
    max_idx = len(dates) - PRED_HORIZON - 1
    valid = [i for i in range(seq_len - 1, max_idx)]
    train_asof = pd.Timestamp(f"{int(bar_year) - 1}-12-31")
    date_arr = pd.to_datetime(dates)
    valid = [i for i in valid
             if i + PRED_HORIZON < len(dates)
             and pd.Timestamp(date_arr[i + PRED_HORIZON]) <= train_asof]
    train = [i for i in valid if (bar_year - TRAIN_WINDOW_YEARS - 1) <= years[i] <= bar_year - 2]
    val = [i for i in valid if years[i] == bar_year - 1]
    if not train:
        train = valid[:int(len(valid) * 0.85)]
        val = valid[int(len(valid) * 0.85):]
    # r2: 训练锚点月度 stride 去重叠标签 (val 口径不变以保 val_ic 可比)
    if TRAIN_STRIDE > 1 and len(train) > 0:
        train = train[::TRAIN_STRIDE]
    return train, val


def _precompute_labels(close_adj, indices, symbols) -> dict[int, np.ndarray]:
    """预计算全部标签, 避免训练循环中重复 CPU 计算."""
    cache = {}
    for i in indices:
        cache[int(i)] = _label_y(close_adj, int(i), symbols)
    return cache


def _train_one_seed(
    seed: int, dataset_id: str, bar_year: int,
    panel: np.ndarray, dates: pd.Index, close_adj: pd.DataFrame,
    symbols: list[str], train_idxs: list[int], val_idxs: list[int],
    prev_model: nn.Module | None = None, cold_restart: bool = False,
) -> tuple[nn.Module, dict]:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)

    input_dim = panel.shape[-1]
    model = _MambaFactorVAENet(input_dim).to(DEVICE)

    # 热启动 (SPEC §3.4)
    if prev_model is not None and not cold_restart:
        new_sd = model.state_dict()
        prev_sd = prev_model.state_dict()
        for k in new_sd:
            if k in prev_sd and new_sd[k].shape == prev_sd[k].shape:
                new_sd[k] = RHO_WARM * prev_sd[k].to(new_sd[k].device) + (1 - RHO_WARM) * new_sd[k]
        model.load_state_dict(new_sd)
        lr = ETA_WARM
        _log(f"  warm-start ρ={RHO_WARM} lr={lr}")
    else:
        lr = LEARNING_RATE

    opt = torch.optim.Adam(model.parameters(), lr=lr)
    use_amp = USE_AMP_BF16 and DEVICE.type == "cuda"   # bf16 autocast (无需 GradScaler)
    if use_amp:
        _log(f"  bf16 AMP 启用")
    rng = np.random.default_rng(seed)

    # panel 一次性传 GPU, pin_memory 加速 (CUDA 可用时)
    panel_t = torch.from_numpy(panel)
    if DEVICE.type == "cuda":
        panel_t = panel_t.pin_memory().to(DEVICE, non_blocking=True)
    else:
        panel_t = panel_t.to(DEVICE)

    # 预计算全部标签 (CPU 端一次性完成, 避免训练循环中逐个计算)
    all_idxs = sorted(set(train_idxs) | set(val_idxs))
    label_cache = _precompute_labels(close_adj, all_idxs, symbols)

    # 预转标签为 GPU tensor, 含 valid mask (减少训练循环中 CPU→GPU 传输)
    label_gpu: dict[int, tuple[torch.Tensor, torch.Tensor]] = {}
    for i, y_np in label_cache.items():
        valid = np.flatnonzero(np.isfinite(y_np))
        if len(valid) >= 64:
            y_t = torch.as_tensor(y_np[valid], dtype=torch.float32)
            v_t = torch.as_tensor(valid, dtype=torch.long)
            if DEVICE.type == "cuda":
                y_t = y_t.pin_memory().to(DEVICE, non_blocking=True)
                v_t = v_t.pin_memory().to(DEVICE, non_blocking=True)
            else:
                y_t = y_t.to(DEVICE)
                v_t = v_t.to(DEVICE)
            label_gpu[i] = (y_t, v_t)

    best_state = None
    best_ic = -np.inf
    patience = 0
    epochs_ran = 0

    _log(f"d={dataset_id} y={bar_year} seed={seed} panel={tuple(panel.shape)} "
         f"train={len(train_idxs)} val={len(val_idxs)}")

    for epoch in range(MAX_EPOCHS):
        epochs_ran = epoch + 1
        model.train()
        if MAX_DATES_PER_EPOCH > 0 and len(train_idxs) > MAX_DATES_PER_EPOCH:
            epoch_idxs = rng.choice(train_idxs, size=MAX_DATES_PER_EPOCH, replace=False)
        else:
            epoch_idxs = np.asarray(train_idxs)
        rng.shuffle(epoch_idxs)

        beta_kl_cur = BETA_KL * min(1.0, (epoch + 1) / max(MAX_EPOCHS // 4, 1))

        epoch_loss = 0.0
        epoch_nll = 0.0
        epoch_kl = 0.0
        epoch_rankic = 0.0
        epoch_ortho = 0.0
        n_steps = 0

        for idx in epoch_idxs:
            i = int(idx)
            if i not in label_gpu:
                continue
            y_t, valid_t = label_gpu[i]

            # 下采样 (GPU 端)
            if MAX_TRAIN_STOCKS > 0 and valid_t.shape[0] > MAX_TRAIN_STOCKS:
                perm = torch.randperm(valid_t.shape[0], device=DEVICE)[:MAX_TRAIN_STOCKS]
                valid_t = valid_t[perm]
                y_t = y_t[perm]

            seq = panel_t[i - SEQ_LEN + 1: i + 1].permute(1, 0, 2)
            x = seq.index_select(0, valid_t).contiguous()

            opt.zero_grad(set_to_none=True)
            with torch.autocast(device_type="cuda", dtype=torch.bfloat16, enabled=use_amp):
                mu_y, v, mu_prior, log_s_prior, mu_post, log_s_post, beta = model(x, y_t)
                loss, parts = _stage1_loss(mu_y, v, y_t, mu_prior, log_s_prior, mu_post, log_s_post, beta_kl_cur, beta=beta)
            if torch.isfinite(loss):
                loss.backward()
                nn.utils.clip_grad_value_(model.parameters(), GRAD_CLIP)
                opt.step()
                epoch_loss += float(loss.detach())
                epoch_nll += parts.get("nll", 0.0)
                epoch_kl += parts.get("kl", 0.0)
                epoch_rankic += parts.get("rankic", 0.0)
                epoch_ortho += parts.get("ortho", 0.0)
                n_steps += 1

        # 验证
        val_ic = _eval_val(model, panel_t, close_adj, symbols, val_idxs, label_cache)

        # 每 epoch 输出 loss + val_ic
        avg_loss = epoch_loss / max(n_steps, 1)
        avg_nll = epoch_nll / max(n_steps, 1)
        avg_kl = epoch_kl / max(n_steps, 1)
        avg_rankic = epoch_rankic / max(n_steps, 1)
        avg_ortho = epoch_ortho / max(n_steps, 1)
        _log(f"  ep={epoch+1}/{MAX_EPOCHS} loss={avg_loss:.4f} nll={avg_nll:.4f} kl={avg_kl:.4f} "
             f"rankic={avg_rankic:+.4f} ortho={avg_ortho:.4f} "
             f"β_kl={beta_kl_cur:.4f} val_ic={val_ic:+.4f} best={best_ic:+.4f} pat={patience}")

        if np.isfinite(val_ic) and val_ic > best_ic:
            best_ic = val_ic
            best_state = deepcopy(model.state_dict())
            patience = 0
        elif np.isfinite(val_ic):
            patience += 1
        min_epochs = max(MAX_EPOCHS // 4, 30)
        if patience >= EARLY_STOP_PATIENCE and epochs_ran >= min_epochs:
            _log(f"  early stop at ep={epoch+1} (patience={EARLY_STOP_PATIENCE})")
            break

    if best_state is None:
        best_state = model.state_dict()
    model.load_state_dict(best_state)
    model.eval()

    # 清理 GPU 缓存
    del panel_t, label_gpu
    if DEVICE.type == "cuda":
        torch.cuda.empty_cache()

    return model.cpu(), {
        "seed": seed,
        "best_val_ic": float(best_ic) if np.isfinite(best_ic) else None,
        "epochs_ran": epochs_ran,
        "final_loss": float(avg_loss),
        "final_nll": float(avg_nll),
        "final_kl": float(avg_kl),
    }


def _eval_val(model, panel_t, close_adj, symbols, val_idxs, label_cache):
    if not val_idxs:
        return np.nan
    model.eval()
    ics = []
    with torch.no_grad():
        # 等距采样覆盖整个验证期，降低 IC 估计噪声
        n_eval = min(75, len(val_idxs))
        step = max(1, len(val_idxs) // n_eval)
        eval_subset = val_idxs[::step][:n_eval]
        for idx in eval_subset:
            i = int(idx)
            y = label_cache.get(i)
            if y is None:
                y = _label_y(close_adj, i, symbols)
                label_cache[i] = y
            valid = np.flatnonzero(np.isfinite(y))
            if len(valid) < 30:
                continue
            seq = panel_t[i - SEQ_LEN + 1: i + 1].permute(1, 0, 2)
            all_mu = []
            for cs in range(0, len(valid), EVAL_CHUNK_SIZE):
                chunk = valid[cs: cs + EVAL_CHUNK_SIZE]
                vt = torch.as_tensor(chunk, dtype=torch.long, device=DEVICE)
                x = seq.index_select(0, vt).contiguous()
                mu_y, v = model(x)
                all_mu.append(mu_y.float().cpu().numpy())
            mu_all = np.concatenate(all_mu)
            ics.append(_eval_rank_ic(mu_all, y[valid]))
    valid_ics = [ic for ic in ics if np.isfinite(ic)]
    return float(np.mean(valid_ics)) if valid_ics else np.nan


# ============================================================================
# 推理 + _ensure_models
# ============================================================================

def _infer(models: list[nn.Module], panel: np.ndarray, symbols: list[str]):
    """多 seed 推理. 返回 (alpha_avg, variance_total) — SPEC §4.3.B."""
    seq = panel[-SEQ_LEN:]
    if seq.shape[0] < SEQ_LEN:
        n = len(symbols)
        return np.full(n, np.nan, np.float32), np.full(n, np.nan, np.float32)

    n_stocks = seq.shape[1]
    all_alpha_chunks, all_var_chunks = [], []
    with torch.no_grad():
        for cs in range(0, n_stocks, EVAL_CHUNK_SIZE):
            chunk_seq = seq[:, cs: cs + EVAL_CHUNK_SIZE, :]
            x = torch.from_numpy(chunk_seq).permute(1, 0, 2).contiguous().to(DEVICE)
            alphas_t, vars_t = [], []
            for m in models:
                m.eval().to(DEVICE)
                mu_y, v = m(x)
                alphas_t.append(mu_y.float().cpu().numpy())
                vars_t.append(v.float().cpu().numpy())
            all_alpha_chunks.append(np.stack(alphas_t))
            all_var_chunks.append(np.stack(vars_t))

    for m in models:
        m.cpu()

    alpha_stack = np.concatenate(all_alpha_chunks, axis=1)
    var_stack = np.concatenate(all_var_chunks, axis=1)
    alpha_avg = np.nanmean(alpha_stack, axis=0)
    var_internal = np.nanmean(var_stack, axis=0)
    var_disagreement = np.nanvar(alpha_stack, axis=0)
    var_total = var_internal + var_disagreement
    return alpha_avg, var_total


def _ensure_models(
    dataset_id: str, bar_year: int, raw_panel: np.ndarray,
    dates: pd.Index, close_adj: pd.DataFrame, symbols: list[str],
) -> tuple[list[nn.Module], np.ndarray]:
    key = (dataset_id, bar_year)
    input_dim = raw_panel.shape[-1]

    # 缓存命中
    if key in _MODEL_CACHE and key in _SCALER_CACHE:
        scaled = _apply_scaler(raw_panel, _SCALER_CACHE[key])
        return _MODEL_CACHE[key], scaled

    # 推理模式: 只加载
    if PHASE == "infer_only":
        ckpts = _load_all_seed_ckpts(dataset_id, bar_year, input_dim)
        if not ckpts:
            scaler = _fit_scaler(raw_panel, dates)
            return [], _apply_scaler(raw_panel, scaler)
        models = [m for _, m, _, _ in ckpts]
        scaler_ckpt = next((sc for _, _, _, sc in ckpts if sc is not None), None)
        scaler = scaler_ckpt if scaler_ckpt else _fit_scaler(raw_panel, dates)
        scaled = _apply_scaler(raw_panel, scaler)
        _MODEL_CACHE[key] = models
        _SCALER_CACHE[key] = scaler
        return models, scaled

    # 训练模式: fit scaler → 训练缺失 seed → 落 ckpt
    scaler = _fit_scaler(raw_panel, dates)
    scaled = _apply_scaler(raw_panel, scaler)
    train_idxs, val_idxs = _train_window_indices(dates, bar_year, SEQ_LEN)
    if not train_idxs:
        _log(f"d={dataset_id} y={bar_year}: 训练窗口为空, 跳过")
        return [], scaled

    # 加载上一年 ckpt (热启动)
    prev_ckpts = _load_all_seed_ckpts(dataset_id, bar_year - 1, input_dim)
    prev_map = {s: m for s, m, _, _ in prev_ckpts}
    cold_restart = ((bar_year - TRAIN_START_YEAR) % R_COLD == 0)

    for seed in ACTIVE_SEEDS:
        if _ckpt_path(dataset_id, bar_year, seed).exists():
            continue
        prev_m = prev_map.get(seed)
        model, meta = _train_one_seed(
            seed, dataset_id, bar_year, scaled, dates, close_adj, symbols,
            train_idxs, val_idxs, prev_model=prev_m, cold_restart=cold_restart,
        )
        _save_ckpt(model, dataset_id, bar_year, seed, input_dim, meta, scaler)

    if PHASE == "train_only":
        return [], scaled

    ckpts = _load_all_seed_ckpts(dataset_id, bar_year, input_dim)
    if not ckpts:
        return [], scaled
    models = [m for _, m, _, _ in ckpts]
    _MODEL_CACHE[key] = models
    _SCALER_CACHE[key] = scaler
    return models, scaled


def _build_panel_for_bar(data, bar_date, build_fn):
    bar_date = pd.Timestamp(bar_date)
    frames, close_adj, symbols = build_fn(data)
    if frames is None:
        return None, None, None, None
    valid_dates = [d for d in frames[0].index if pd.Timestamp(d) <= bar_date]
    frames = [f.loc[valid_dates] for f in frames]
    close_adj = close_adj.loc[[d for d in close_adj.index if pd.Timestamp(d) <= bar_date]]
    raw_panel, dates = _stack_panel(frames, symbols)
    return raw_panel, dates, symbols, close_adj


# ============================================================================
# Factor 类 (4 个: Daily / Weekly / Intraday / Combined)
# ============================================================================

# 共享 dependencies (Daily / Weekly 用相同的日频 matrix)
_DAILY_DEPS = (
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
)

_INTRADAY_DEPS = tuple(Dependency(f, window=HISTORY_WINDOW) for f in _INTRADAY_FIELDS) + (
    Dependency(CLOSE, window=HISTORY_WINDOW),
    Dependency(ADJ, window=HISTORY_WINDOW),
)


class DailyFactor(BaseFactor):
    factor_code = "MAMBA_FVAE_DAILY"
    factor_name = "Mamba-FactorVAE日度因子"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "1D"
    description = "Stage-1 Daily 特征集 Mamba+FactorVAE 模型"
    origin = "self_built"

    dependencies = _DAILY_DEPS

    def calc(self, data: dict) -> pd.Series:
        bar_date = pd.Timestamp(data[CLOSE].index[-1])
        bar_year = bar_date.year

        raw_panel, dates, symbols, close_adj = _build_panel_for_bar(data, bar_date, _build_daily_features)
        if raw_panel is None or raw_panel.shape[0] < SEQ_LEN + 1 or raw_panel.shape[1] < 64:
            return pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)

        models, scaled = _ensure_models("daily", bar_year, raw_panel, dates, close_adj, symbols)
        if not models:
            return pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)

        alpha, var = _infer(models, scaled, symbols)
        _save_variance(bar_date, "daily", var, symbols)

        out = pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)
        for i, sym in enumerate(symbols):
            if sym in out.index:
                out[sym] = alpha[i]
        return out


class WeeklyFactor(BaseFactor):
    factor_code = "MAMBA_FVAE_WEEKLY"
    factor_name = "Mamba-FactorVAE周度因子"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "1D"
    description = "Stage-1 Weekly 特征集 (5日滚动聚合) Mamba+FactorVAE 模型"
    origin = "self_built"

    dependencies = _DAILY_DEPS

    def calc(self, data: dict) -> pd.Series:
        bar_date = pd.Timestamp(data[CLOSE].index[-1])
        bar_year = bar_date.year

        raw_panel, dates, symbols, close_adj = _build_panel_for_bar(data, bar_date, _build_weekly_features)
        if raw_panel is None or raw_panel.shape[0] < SEQ_LEN + 1 or raw_panel.shape[1] < 64:
            return pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)

        models, scaled = _ensure_models("weekly", bar_year, raw_panel, dates, close_adj, symbols)
        if not models:
            return pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)

        alpha, var = _infer(models, scaled, symbols)
        _save_variance(bar_date, "weekly", var, symbols)

        out = pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)
        for i, sym in enumerate(symbols):
            if sym in out.index:
                out[sym] = alpha[i]
        return out


class IntradayFactor(BaseFactor):
    factor_code = "MAMBA_FVAE_INTRADAY"
    factor_name = "Mamba-FactorVAE分时因子"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "1D"
    description = "Stage-1 Intraday 22维 Mamba+FactorVAE 模型"
    origin = "self_built"

    dependencies = _INTRADAY_DEPS

    def calc(self, data: dict) -> pd.Series:
        bar_date = pd.Timestamp(data[CLOSE].index[-1])
        bar_year = bar_date.year

        raw_panel, dates, symbols, close_adj = _build_panel_for_bar(data, bar_date, _build_intraday_features)
        if raw_panel is None or raw_panel.shape[0] < SEQ_LEN + 1 or raw_panel.shape[1] < 64:
            return pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)

        models, scaled = _ensure_models("intraday", bar_year, raw_panel, dates, close_adj, symbols)
        if not models:
            return pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)

        alpha, var = _infer(models, scaled, symbols)
        _save_variance(bar_date, "intraday", var, symbols)

        out = pd.Series(np.nan, index=list(data[CLOSE].columns), dtype=np.float32)
        for i, sym in enumerate(symbols):
            if sym in out.index:
                out[sym] = alpha[i]
        return out


class Factor(BaseFactor):
    """主因子: Stage-2 方差感知 VAE 合成. SPEC §4.4."""

    factor_code = "MAMBA_FVAE_COMBINED"
    factor_name = "Mamba-FactorVAE合成因子"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "1D"
    description = "Mamba编码+纯FactorVAE双阶段, 日度/周度/分时三频率独立训练后方差感知VAE合成"
    origin = "self_built"

    dependencies = (
        Dependency("MAMBA_FVAE_DAILY", window=1),
        Dependency("MAMBA_FVAE_WEEKLY", window=1),
        Dependency("MAMBA_FVAE_INTRADAY", window=1),
    )

    def calc(self, data: dict) -> pd.Series:
        d = data["MAMBA_FVAE_DAILY"].iloc[-1]
        w = data["MAMBA_FVAE_WEEKLY"].iloc[-1]
        ms = data["MAMBA_FVAE_INTRADAY"].iloc[-1]
        bar_date = pd.Timestamp(data["MAMBA_FVAE_DAILY"].index[-1])

        # 读方差缓存
        var_d, sym_d = _load_variance(bar_date, "daily")
        var_w, sym_w = _load_variance(bar_date, "weekly")
        var_ms, sym_ms = _load_variance(bar_date, "intraday")

        # 公共 symbols
        all_syms = sorted(set(d.dropna().index) & set(w.dropna().index) & set(ms.dropna().index))
        if not all_syms:
            return pd.Series(np.nan, index=d.index, dtype=np.float32)

        # 截面 z-score 标准化 (SPEC §4.3.B: 各 seed zscore 后取均值, 这里对子因子 zscore)
        def cs_z(s):
            v = s.dropna()
            if len(v) < 10 or v.std() < 1e-9:
                return s * 0
            return (s - v.mean()) / v.std()

        d_z = cs_z(d).reindex(all_syms).fillna(0)
        w_z = cs_z(w).reindex(all_syms).fillna(0)
        ms_z = cs_z(ms).reindex(all_syms).fillna(0)

        # 方差 (缺失时用 1.0 等权)
        def _get_var(var_arr, sym_list, target_syms):
            if var_arr is None:
                return np.ones(len(target_syms), dtype=np.float32)
            var_s = pd.Series(var_arr, index=sym_list)
            return var_s.reindex(target_syms).fillna(1.0).clip(lower=1e-6).to_numpy(dtype=np.float32)

        v_d = _get_var(var_d, sym_d, all_syms)
        v_w = _get_var(var_w, sym_w, all_syms)
        v_ms = _get_var(var_ms, sym_ms, all_syms)

        # 精度加权合成 (SPEC §4.4 ①: 逆方差加权)
        f_vals = np.stack([d_z.to_numpy(), w_z.to_numpy(), ms_z.to_numpy()], axis=-1)  # (N, 3)
        v_vals = np.stack([v_d, v_w, v_ms], axis=-1)  # (N, 3)
        weights = (1.0 / v_vals) / (1.0 / v_vals).sum(axis=-1, keepdims=True)
        combined = (f_vals * weights).sum(axis=-1)

        combined = combined.astype(np.float32)
        out = pd.Series(np.nan, index=d.index, dtype=np.float32)
        for i, sym in enumerate(all_syms):
            if sym in out.index:
                out[sym] = combined[i]
        return out
