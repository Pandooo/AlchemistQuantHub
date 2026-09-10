#!/usr/bin/env python3
"""us_abcm_research r6 — 模型结构 / 损失 / 评价 (三文件划分之「因子构建」层)。

SPEC 0.8.0 (⑰): r6 三文件划分 —— `feature_r6.py` 整理数据 + dataloader,
`train_r6.py` 托管训练/验证/推理, 本文件负责**因子构建**: 模型结构、损失、评价与
模型状态契约。依赖方向单向: train_r6 → factor_r6 → feature_r6。

模型 / 损失 / 编码器与 r3 **逐位相同** —— r6 的全部改动都在**标签** (见 feature_r6),
损失函数结构一行不动, 使「模型该预测什么」成为唯一变量。
"""
from __future__ import annotations

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

import feature_r6 as FM  # noqa: E402, N812

# 模型超参 (与 r3 一致, 从 feature_r6 转出以便本文件自洽引用)
FIELDS = FM.FIELDS
GROUP_SIZE = FM.GROUP_SIZE
N_ALPHA = FM.N_ALPHA
N_RISK = FM.N_RISK
HIDDEN_DIM = FM.HIDDEN_DIM
RNN_LAYERS = FM.RNN_LAYERS
DROPOUT = FM.DROPOUT
RESNET_OUT1 = FM.RESNET_OUT1
RESNET_OUT2 = FM.RESNET_OUT2
KERNEL_SIZE = FM.KERNEL_SIZE
LAMBDA_ORTH = FM.LAMBDA_ORTH
W_MSE = FM.W_MSE
feature_geometry = FM.feature_geometry
MIN_CROSS_SECTION = FM.MIN_CROSS_SECTION

# ══════════════════════════════════════════════════════════════════════════
# 模型组件（镜像 abcm faithful daily/weekly；仅输入字段保留 FMP 适配）
# ══════════════════════════════════════════════════════════════════════════

class ResNet1DBlock(nn.Module):
    """= abcm r2 ResNet1DBlock: conv1(in→out1, k3, valid) → ELU → conv2(out1→out2, k3, valid)
    + shortcut conv(in→out2, k5, valid) 残差相加. 无 BN, bias=False, kaiming_normal init."""

    def __init__(self, in_channels: int, out1: int = RESNET_OUT1,
                 out2: int = RESNET_OUT2, kernel_size: int = KERNEL_SIZE):
        super().__init__()
        self.conv1 = nn.Conv1d(in_channels, out1, kernel_size, padding=0, bias=False)
        self.conv2 = nn.Conv1d(out1, out2, kernel_size, padding=0, bias=False)
        self.shortcut = nn.Conv1d(in_channels, out2, kernel_size=5, padding=0, bias=False)
        for m in self.modules():
            if isinstance(m, nn.Conv1d):
                nn.init.kaiming_normal_(m.weight, mode="fan_out", nonlinearity="relu")

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = F.elu(self.conv1(x))
        out = self.conv2(out)
        return out + self.shortcut(x)


class ResNetFrontend(nn.Module):
    """= abcm r2 ResNetFrontend: 单块 valid 塌窗 (W=5→1) + AdaptiveAvgPool1d(1)."""

    def __init__(self, in_channels: int):
        super().__init__()
        self.block = ResNet1DBlock(in_channels)
        self.pool = nn.AdaptiveAvgPool1d(1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.pool(self.block(x)).squeeze(-1)


class GRUEncoder(nn.Module):
    """双向 GRU (hidden64, 2层)，池化严格使用 ``out[:, -1]``。"""

    def __init__(self, input_dim: int, hidden_dim: int = HIDDEN_DIM,
                 num_layers: int = RNN_LAYERS, dropout: float = DROPOUT):
        super().__init__()
        self.gru = nn.GRU(input_dim, hidden_dim, num_layers, batch_first=True,
                          dropout=dropout if num_layers > 1 else 0.0,
                          bidirectional=True)
        self.output_dim = hidden_dim * 2   # 128

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.gru(x)             # (N, T, hidden*2)
        return out[:, -1]                # (N, hidden*2)


def _cs_zscore(x: torch.Tensor) -> torch.Tensor:
    """手动截面 z-score: (x − x.mean(0)) / (x.std(0) + 1e-5). N≤1 恒等."""
    if x.size(0) > 1:
        return (x - x.mean(dim=0, keepdim=True)) / (x.std(dim=0, keepdim=True) + 1e-5)
    return x


class AlphaHead(nn.Module):
    """FC → 手动截面 z-score (= abcm r2 AlphaHead)."""

    def __init__(self, hidden_dim: int, alpha_count: int):
        super().__init__()
        self.fc = nn.Linear(hidden_dim, alpha_count)

    def forward(self, h: torch.Tensor) -> torch.Tensor:
        return _cs_zscore(self.fc(h))


class ASTGNNRiskHead(nn.Module):
    """= abcm r2 ASTGNNRiskHead: risk 空间图传播 (非对称 m1·m2ᵀ, 去自环 + 残差).
    在 risk_count 维做图传播 (非 hidden 维)."""

    def __init__(self, hidden_dim: int, risk_count: int):
        super().__init__()
        self.project_X = nn.Linear(hidden_dim, risk_count)
        self.fc_m1 = nn.Linear(risk_count, risk_count)
        self.fc_m2 = nn.Linear(risk_count, risk_count)
        self.fc_m3 = nn.Linear(risk_count, risk_count)
        self.fc_out = nn.Linear(risk_count, risk_count)

    def forward(self, h: torch.Tensor) -> torch.Tensor:
        X_proj = self.project_X(h)
        M1, M2, M3 = self.fc_m1(X_proj), self.fc_m2(X_proj), self.fc_m3(X_proj)
        adj = torch.mm(M1, M2.t())
        n_ = adj.size(0)
        eye = torch.eye(n_, device=adj.device, dtype=adj.dtype)
        adj = adj * (1.0 - eye)
        adj = F.relu(adj)
        adj = F.softmax(adj, dim=-1)
        H = X_proj + torch.mm(adj, M3)
        return self.fc_out(H)


class UsAbcmModel(nn.Module):
    """US ABCM faithful Stage-1；诊断只允许同拓扑宽度/正则/几何参数覆盖。

    全模型与损失均使用 fp32。
    """

    def __init__(
        self,
        in_channels: int = len(FIELDS),
        alpha_count: int = N_ALPHA,
        risk_count: int = N_RISK,
        path: str = "weekly",
        hidden_dim: int = HIDDEN_DIM,
        dropout: float = DROPOUT,
        lookback: int | None = None,
    ):
        super().__init__()
        hidden_dim = int(hidden_dim)
        dropout = float(dropout)
        if hidden_dim <= 0:
            raise ValueError(f"hidden_dim 必须为正整数，实际={hidden_dim}")
        if not 0.0 <= dropout < 1.0:
            raise ValueError(f"dropout 必须位于 [0,1)，实际={dropout}")
        _, self.sequence_steps, _ = feature_geometry(path, lookback=lookback)
        self.path = str(path)
        self.hidden_dim = hidden_dim
        self.dropout = dropout
        self.lookback = lookback
        self.resnet = ResNetFrontend(in_channels)
        self.encoder = GRUEncoder(
            RESNET_OUT2, hidden_dim=hidden_dim, dropout=dropout,
        )
        enc_out = self.encoder.output_dim
        self.alpha_head = AlphaHead(enc_out, alpha_count)
        self.risk_head = ASTGNNRiskHead(enc_out, risk_count)
        self._apply_faithful_init()

    def _apply_faithful_init(self) -> None:
        for name, p in self.encoder.gru.named_parameters():
            if "weight" in name:
                nn.init.orthogonal_(p)
            elif "bias" in name:
                nn.init.zeros_(p)
        for head in (self.alpha_head, self.risk_head):
            for m in head.modules():
                if isinstance(m, nn.Linear):
                    nn.init.xavier_uniform_(m.weight)
                    if m.bias is not None:
                        nn.init.zeros_(m.bias)

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        """x: (N, T, C, W) 块图像序列 → dict."""
        if x.dtype != torch.float32:
            x = x.float()
        if x.ndim != 4:
            raise ValueError(f"expected x shape (N,T,C,W), got {tuple(x.shape)}")
        N, T, C, W = x.shape
        expected = (self.sequence_steps, len(FIELDS), GROUP_SIZE)
        if (T, C, W) != expected:
            raise ValueError(f"expected (T,C,W)={expected}, got {(T, C, W)}")
        feat = self.resnet(x.reshape(N * T, C, W)).reshape(N, T, -1)
        h = self.encoder(feat)                               # (N, 128) out-last
        alpha = self.alpha_head(h)                           # (N, 16) 截面 zscore
        risk = _cs_zscore(self.risk_head(h))                # (N, 16) 截面 zscore
        all_factors = torch.cat([alpha, risk], dim=-1)       # (N, 32)
        alpha_pred = alpha.mean(dim=-1)                     # (N,)
        return {"alpha": alpha, "alpha_pred": alpha_pred, "risk": risk,
                "all_factors": all_factors, "h": h}


# ══════════════════════════════════════════════════════════════════════════
# 损失 (= abcm r3 形式: y_mse=rank_cdf(fwd_short), y_rsq=rank_cdf(fwd_long))
# ══════════════════════════════════════════════════════════════════════════

def _zt(y: torch.Tensor) -> torch.Tensor:
    """逐 batch(=单日截面) z-score；全 tensor 分支避免标量 host sync。"""
    s = y.std()
    normalized = (y - y.mean()) / (s + 1e-8)
    return torch.where(s > 1e-8, normalized, y)


def _rsquare_loss(alpha: torch.Tensor, risk: torch.Tensor, y: torch.Tensor) -> torch.Tensor:
    """训练态 R² 项: 回归子 [1, alpha.mean(1), risk] + pinverse;
    ss_res = Σ|y_z − ŷ| (L1); ss_tot = Σ|y_z| (L1, 不去均值); loss = ss_res/ss_tot."""
    alpha = alpha.float()
    risk = risk.float()
    y = y.float()
    n = alpha.size(0)
    sy = y.std()
    normalized = (y - y.mean()) / (sy + 1e-8)
    ys = torch.where(sy > 1e-8, normalized, y)
    alpha_mean = alpha.mean(dim=1, keepdim=True)
    combined = torch.cat([alpha_mean, risk], dim=1)
    ones = torch.ones(n, 1, device=alpha.device, dtype=alpha.dtype)
    Fb = torch.cat([ones, combined], dim=1)
    try:
        beta = torch.linalg.pinv(Fb) @ ys.unsqueeze(-1)
    except RuntimeError:
        beta = torch.linalg.lstsq(Fb, ys.unsqueeze(-1)).solution
    y_pred = (Fb @ beta).squeeze(-1)
    ss_res = (ys - y_pred).abs().sum()
    ss_tot = ys.abs().sum()
    loss = ss_res / (ss_tot + 1e-8)
    return torch.where(ss_tot < 1e-6, torch.zeros_like(loss), loss)


def _ortho_penalty(factors: torch.Tensor) -> torch.Tensor:
    """正交惩罚: zscore → corr=(fnᵀfn)/N → mean(corr²) 含对角."""
    factors = factors.float()
    n = factors.size(0)
    fn = (factors - factors.mean(dim=0, keepdim=True)) \
        / (factors.std(dim=0, keepdim=True) + 1e-8)
    corr = (fn.t() @ fn) / n
    return (corr * corr).mean()


def abcm_loss(outputs: dict, mask: torch.Tensor,
              y_mse: torch.Tensor, y_rsq: torch.Tensor,
              lambda_orth: float = LAMBDA_ORTH,
              w_mse: float = 1.0) -> dict[str, torch.Tensor]:
    """= abcm r3 ABCMLoss.forward 生效路径。

    ``y_mse=rank_cdf(fwd_short)``，``y_rsq=rank_cdf(fwd_long)``；两者在损失内
    各做逐截面 z-score。
    """
    alpha_pred = outputs["alpha_pred"][mask]
    factors = outputs["all_factors"][mask]
    alpha = outputs["alpha"][mask]
    risk = outputs["risk"][mask]
    yr_mse = y_mse[mask]
    yr_rsq = y_rsq[mask]

    alpha_pred = torch.nan_to_num(alpha_pred, nan=0.0, posinf=0.0, neginf=0.0)
    alpha = torch.nan_to_num(alpha, nan=0.0, posinf=0.0, neginf=0.0)
    risk = torch.nan_to_num(risk, nan=0.0, posinf=0.0, neginf=0.0)
    factors = torch.nan_to_num(factors, nan=0.0, posinf=0.0, neginf=0.0)
    yr_mse = torch.nan_to_num(yr_mse, nan=0.0, posinf=0.0, neginf=0.0)
    yr_rsq = torch.nan_to_num(yr_rsq, nan=0.0, posinf=0.0, neginf=0.0)

    if alpha_pred.size(0) < 2:
        zero = alpha_pred.sum() * 0.0
        return {"total": zero, "mse": zero, "rsq": zero, "orth": zero}

    mse_loss = F.mse_loss(alpha_pred, _zt(yr_mse))
    rsq_loss = _rsquare_loss(alpha, risk, yr_rsq)
    orth_loss = _ortho_penalty(factors)
    # SPEC 0.3.33: w_mse 是 alpha 方向项相对联合解释项的权重, 默认 1.0 = 母版口径。
    total = w_mse * mse_loss + rsq_loss + lambda_orth * orth_loss

    safe_zero = torch.nan_to_num(
        alpha_pred, nan=0.0, posinf=0.0, neginf=0.0
    ).sum() * 0.0
    total = torch.where(torch.isfinite(total), total, safe_zero)

    return {"total": total, "mse": mse_loss.detach(),
            "rsq": rsq_loss.detach(), "orth": orth_loss.detach()}


# ══════════════════════════════════════════════════════════════════════════
# 早停指标 (= abcm r2 形式: L2 平方形 R², y = raw fwd_long)
# ══════════════════════════════════════════════════════════════════════════

def eval_rsquare(alpha: np.ndarray, risk: np.ndarray,
                 y: np.ndarray, mask: np.ndarray) -> float:
    """验证态 R² (L2): 回归子 [1, alpha.mean(1), risk] on 逐截面 zscore(y).
    r2 = 1 − Σ(y_z−ŷ)² / Σy_z². y = raw fwd_long 保留 NaN. m<30 → NaN. 越大越好."""
    m = mask.astype(bool) & np.isfinite(y)
    if m.sum() < MIN_CROSS_SECTION:
        return float("nan")
    try:
        a = alpha[m].astype(np.float64)
        r = risk[m].astype(np.float64)
        yy = y[m].astype(np.float64)
        sy = yy.std()
        yz = (yy - yy.mean()) / (sy + 1e-8) if sy > 1e-8 else yy
        Fb = np.concatenate([np.ones((len(yz), 1)), a.mean(axis=1, keepdims=True), r], axis=1)
        beta, *_ = np.linalg.lstsq(Fb, yz, rcond=None)
        y_pred = Fb @ beta
        ss_res = float(((yz - y_pred) ** 2).sum())
        ss_tot = float((yz ** 2).sum()) + 1e-8
        return 1.0 - ss_res / ss_tot
    except Exception:
        return float("nan")


def _average_tie_rank(values: np.ndarray) -> np.ndarray:
    """One-based average ranks, matching scipy.stats.rankdata(method='average')."""
    raw = np.asarray(values, dtype=np.float64)
    _, inverse, counts = np.unique(
        raw, return_inverse=True, return_counts=True
    )
    stops = np.cumsum(counts, dtype=np.float64)
    starts = stops - counts
    average_ranks = (starts + 1.0 + stops) * 0.5
    return average_ranks[inverse]


def rank_ic(pred: np.ndarray, actual: np.ndarray, mask: np.ndarray) -> float:
    """逐日截面 Spearman RankIC (展示用, 不参与早停)."""
    m = mask.astype(bool) & np.isfinite(actual) & np.isfinite(pred)
    if m.sum() < MIN_CROSS_SECTION:
        return float("nan")
    if np.ptp(pred[m]) <= 1e-12 or np.ptp(actual[m]) <= 1e-12:
        return float("nan")
    pred_rank = _average_tie_rank(pred[m])
    actual_rank = _average_tie_rank(actual[m])
    pred_rank -= pred_rank.mean()
    actual_rank -= actual_rank.mean()
    denominator = float(np.sqrt(
        np.dot(pred_rank, pred_rank) * np.dot(actual_rank, actual_rank)
    ))
    if not np.isfinite(denominator) or denominator <= 1e-12:
        return float("nan")
    value = float(np.dot(pred_rank, actual_rank) / denominator)
    return value if np.isfinite(value) else float("nan")



def _model_state_contract(
    path: str = "weekly",
    alpha_count: int = N_ALPHA,
    risk_count: int = N_RISK,
    hidden_dim: int = HIDDEN_DIM,
    dropout: float = DROPOUT,
    lookback: int | None = None,
) -> dict[str, tuple[tuple[int, ...], torch.dtype]]:
    """Return the exact state contract for one authorized head-width candidate."""
    # Contract discovery must not perturb the canonical training RNG stream.
    with torch.random.fork_rng(devices=[]):
        state = UsAbcmModel(
            path=path,
            alpha_count=int(alpha_count),
            risk_count=int(risk_count),
            hidden_dim=int(hidden_dim),
            dropout=float(dropout),
            lookback=lookback,
        ).state_dict()
    return {
        key: (tuple(value.shape), value.dtype)
        for key, value in state.items()
    }


MODEL_STATE_CONTRACT = _model_state_contract()


def validate_model_state_dict(
    state: dict,
    *,
    context: str,
    path: str = "weekly",
    alpha_count: int = N_ALPHA,
    risk_count: int = N_RISK,
    hidden_dim: int = HIDDEN_DIM,
    dropout: float = DROPOUT,
    lookback: int | None = None,
) -> None:
    """Fail closed on key, tensor shape, FP32 dtype, or finite-value drift."""
    if not isinstance(state, dict) or not state:
        raise ValueError(f"{context} state_dict missing or empty")
    contract = _model_state_contract(
        path=str(path),
        alpha_count=int(alpha_count),
        risk_count=int(risk_count),
        hidden_dim=int(hidden_dim),
        dropout=float(dropout),
        lookback=lookback,
    )
    actual_keys = set(state)
    expected_keys = set(contract)
    if actual_keys != expected_keys:
        missing = sorted(expected_keys - actual_keys)
        extra = sorted(actual_keys - expected_keys)
        raise ValueError(
            f"{context} state_dict keys mismatch: missing={missing[:5]} extra={extra[:5]}"
        )
    for key, value in state.items():
        expected_shape, expected_dtype = contract[key]
        if not isinstance(value, torch.Tensor):
            raise ValueError(f"{context} state_dict[{key}] is not a tensor")
        if tuple(value.shape) != expected_shape:
            raise ValueError(
                f"{context} state_dict[{key}] shape={tuple(value.shape)} "
                f"!= {expected_shape}"
            )
        if value.dtype != expected_dtype or value.dtype != torch.float32:
            raise ValueError(
                f"{context} state_dict[{key}] dtype={value.dtype} != torch.float32"
            )
        if not torch.isfinite(value).all():
            raise ValueError(f"{context} state_dict[{key}] contains non-finite values")


