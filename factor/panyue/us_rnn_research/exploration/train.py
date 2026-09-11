#!/usr/bin/env python3
"""us_rnn_research 训练层 — 模型 / 目标函数 / 年链训练 / 推理。

SPEC 0.1.1 §4.7 三文件划分的第二层。数据一律走 `feature.py`, 不重复实现加载;
因子评价走 backtest skill 的标准产物, 不在本文件自写。

## 与 us_abcm_research 的唯一两处差异 (SPEC 定位表)

1. **输出头**: `Linear(128 → 1)` 单标量打分头, 取代 16α/16risk 双头 + ASTGNN + orth 惩罚
2. **目标函数**: `L = (1 − RankIC) + λ·MSE(raw)`, 取代 `MSE(rank) + L_r2 + 0.5·orth`

编码器 (ResNet1D 单 valid 块 → 双向 GRU 2×64 → `out[:,-1]`)、初始化、优化器、
clip、epochs、patience、min_epochs、训练窗、warm-start 规则与 seed 集**逐参数同构**,
使 A/B 差异可归因。

## 早停 (SPEC §3.3, 用户 2026-09-07 明确裁定)

**对称口径** —— 早停指标就是验证集上的同一个 `L`, 不设第二个口径。abcm 的
"训练联合损失 / 早停 faithful R²" 非对称模式**不沿用**。

## P14 工程标准

1. **ep 级中继保护**: 每 epoch 末原子写 `.resume.pt` (model + optimizer + 早停状态 + RNG),
   新 ep 覆盖旧文件; 进程中断重启自动续训 (**优先于 warm-start**), 正式 checkpoint 落盘后删除。
2. **GPU 全调度**: 数据由 `feature.GpuPack` 常驻显存, per-step 采样全 torch 算子;
   epoch 内 loss/metric 累积为 GPU tensor, epoch 末 `.cpu()` 同步一次。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

RESEARCH_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[4]
for path in (str(ROOT), str(Path(__file__).resolve().parent)):
    if path not in sys.path:
        sys.path.insert(0, path)

import feature as FE  # noqa: E402

# ══════════════════════════════════════════════════════════════════════════
# SPEC 契约常量
# ══════════════════════════════════════════════════════════════════════════

# §3.2 编码器 (逐参数同构 abcm r3)
RESNET_OUT1 = 8
RESNET_OUT2 = 16
KERNEL_SIZE = 3
HIDDEN_DIM = 64
RNN_LAYERS = 2
DROPOUT = 0.1

# §3.3 目标函数
LAMBDA_MSE = 1.0                 # 本轮唯一待调权重 (SPEC.8 A8 扫 0 / 0.5 / 1.0 / 2.0)
MSE_WINSOR_MAD = 5.0             # raw 标签的截面截尾倍数 [假设]

# §3.4 训练
LEARNING_RATE = 1e-4
GRAD_CLIP = 15.0
MAX_EPOCHS = 200
EARLY_STOP_PATIENCE = 20
EARLY_STOP_MIN_EPOCHS = 10       # ep < 10 时 no_improve 不累积
TRAIN_WINDOW_YEARS = 10
VAL_WINDOW_YEARS = 1
SEEDS = (990203, 3407, 1729)
PREROLL_YEAR = 2019              # cold-start, 只产 2020 warm-start 的 checkpoint
FORMAL_YEARS = tuple(range(2020, 2027))
MIN_CROSS_SECTION = FE.MIN_CROSS_SECTION
CKPT_SCHEMA_VERSION = 1

ROUND_DIR = FE.ROUND_DIR
CKPT_ROOT = ROUND_DIR / "checkpoints" / "stage1" / FE.VARIANT
SERVING_ROOT = ROUND_DIR / "results" / "stage1_serving" / FE.VARIANT
LOG_DIR = ROUND_DIR / "logs"


def _log(message: str) -> None:
    print(f"[train] {message}", flush=True)


# ══════════════════════════════════════════════════════════════════════════
# 模型 (SPEC §4.2)
# ══════════════════════════════════════════════════════════════════════════

class ResNet1DBlock(nn.Module):
    """conv1(in→8, k3, valid) → ELU → conv2(8→16, k3, valid) + shortcut(in→16, k5, valid)。

    无 BN, bias=False, Kaiming normal(fan_out/relu) 初始化 —— 逐参数同构 abcm r3。
    """

    def __init__(self, in_channels: int, out1: int = RESNET_OUT1,
                 out2: int = RESNET_OUT2, kernel_size: int = KERNEL_SIZE):
        super().__init__()
        self.conv1 = nn.Conv1d(in_channels, out1, kernel_size, padding=0, bias=False)
        self.conv2 = nn.Conv1d(out1, out2, kernel_size, padding=0, bias=False)
        self.shortcut = nn.Conv1d(in_channels, out2, kernel_size=5, padding=0, bias=False)
        for module in self.modules():
            if isinstance(module, nn.Conv1d):
                nn.init.kaiming_normal_(module.weight, mode="fan_out", nonlinearity="relu")

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = F.elu(self.conv1(x))
        out = self.conv2(out)
        return out + self.shortcut(x)


class ResNetFrontend(nn.Module):
    """单块 valid 塌窗 (W=5 → 1) + AdaptiveAvgPool1d(1)。"""

    def __init__(self, in_channels: int):
        super().__init__()
        self.block = ResNet1DBlock(in_channels)
        self.pool = nn.AdaptiveAvgPool1d(1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.pool(self.block(x)).squeeze(-1)


class GRUEncoder(nn.Module):
    """双向 GRU (hidden=64, 2 层, dropout=0.1); 池化严格用 `out[:, -1]`, 不用 `h_n`。"""

    def __init__(self, input_dim: int, hidden_dim: int = HIDDEN_DIM,
                 num_layers: int = RNN_LAYERS, dropout: float = DROPOUT):
        super().__init__()
        self.gru = nn.GRU(
            input_dim, hidden_dim, num_layers, batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0, bidirectional=True,
        )
        self.output_dim = hidden_dim * 2      # 128

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.gru(x)
        return out[:, -1]


class UsRnnModel(nn.Module):
    """★ 与 abcm 的结构差异全部在这里: 128 维隐状态 → `Linear(128 → 1)` 单打分头。

    没有 alpha/risk 双头、没有 ASTGNN 截面交互、没有正交惩罚 —— 截面信息只通过
    目标函数 (RankIC 在整个截面上算) 进入梯度, 不通过网络结构。
    """

    def __init__(
        self,
        in_channels: int = len(FE.FIELDS),
        hidden_dim: int = HIDDEN_DIM,
        dropout: float = DROPOUT,
        seq_len: int = FE.SEQ_LEN,
        group_size: int = FE.GROUP_SIZE,
    ):
        super().__init__()
        if hidden_dim <= 0:
            raise ValueError(f"hidden_dim 必须为正整数, 实际={hidden_dim}")
        if not 0.0 <= dropout < 1.0:
            raise ValueError(f"dropout 必须位于 [0,1), 实际={dropout}")
        self.in_channels = int(in_channels)
        self.seq_len = int(seq_len)
        self.group_size = int(group_size)
        self.hidden_dim = int(hidden_dim)
        self.dropout = float(dropout)
        self.resnet = ResNetFrontend(in_channels)
        self.encoder = GRUEncoder(RESNET_OUT2, hidden_dim=hidden_dim, dropout=dropout)
        self.head = nn.Linear(self.encoder.output_dim, 1)
        self._apply_init()

    def _apply_init(self) -> None:
        """GRU weight=orthogonal / bias=0; head Linear=Xavier uniform / bias=0。"""
        for name, param in self.encoder.gru.named_parameters():
            if "weight" in name:
                nn.init.orthogonal_(param)
            elif "bias" in name:
                nn.init.zeros_(param)
        nn.init.xavier_uniform_(self.head.weight)
        nn.init.zeros_(self.head.bias)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """x: (N, S, C, G) 块图像序列 → score (N,) 未归一化的头输出 (SPEC §3.2)。"""
        if x.dtype != torch.float32:
            x = x.float()
        if x.ndim != 4:
            raise ValueError(f"expected x shape (N,S,C,G), got {tuple(x.shape)}")
        n, seq, channels, width = x.shape
        expected = (self.seq_len, self.in_channels, self.group_size)
        if (seq, channels, width) != expected:
            raise ValueError(f"expected (S,C,G)={expected}, got {(seq, channels, width)}")
        feat = self.resnet(x.reshape(n * seq, channels, width)).reshape(n, seq, -1)
        hidden = self.encoder(feat)                 # (N, 128) out-last
        return self.head(hidden).squeeze(-1)        # (N,)


# ══════════════════════════════════════════════════════════════════════════
# 目标函数 (SPEC §4.3) ★ 本项目核心
# ══════════════════════════════════════════════════════════════════════════

def _cs_zscore(x: torch.Tensor) -> torch.Tensor:
    """截面 z-score (无偏 std, 与 abcm `_zt` 同口径); std 退化时只去均值。

    全 tensor 分支, 不做 host 同步 (P14)。
    """
    std = x.std()
    normalized = (x - x.mean()) / (std + 1e-8)
    return torch.where(std > 1e-8, normalized, x - x.mean())


def _pearson(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    """显式 Pearson 相关 —— 用去均值向量的余弦, **不经过 std 的自由度约定**。

    ★ 不写成 `(z(a) * z(b)).mean()`: torch 的 `std()` 默认无偏 (除以 n−1), 那样算出来的
    上界是 `(n−1)/n` 而不是 1, 且**随截面大小逐日漂移** —— 美股截面从早年 2 千只到近年
    5 千只, 损失的可达下界会跟着变, 让不同日期的 loss 不可比、早停选点被截面大小干扰。
    selftest 的"完美排序 L_rankic→0"就是这条的回归测试。
    """
    ac = a - a.mean()
    bc = b - b.mean()
    denom = ac.norm() * bc.norm()
    return torch.where(denom > 1e-12, (ac * bc).sum() / (denom + 1e-12),
                       torch.zeros_like(denom))


def _winsorize_mad(x: torch.Tensor, mult: float = MSE_WINSOR_MAD) -> torch.Tensor:
    """截面 median ± mult·MAD 截尾 —— raw 收益有单日 +300% 级别的真实极端值,
    不截尾会让后续 z-score 被少数点决定 (SPEC §4.4 D2)。"""
    median = x.median()
    mad = (x - median).abs().median()
    mad = torch.where(mad > 1e-12, mad, torch.full_like(mad, 1e-12))
    return torch.clamp(x, median - mult * mad, median + mult * mad)


def rnn_loss(
    score: torch.Tensor,
    y_rank: torch.Tensor,
    y_raw: torch.Tensor,
    *,
    lambda_mse: float = LAMBDA_MSE,
) -> dict[str, torch.Tensor]:
    """`L = (1 − RankIC) + λ·MSE(raw)` (SPEC §4.3), 单日截面。

    · `y_rank` = `rank_cdf(fwd_long=20)` —— 秩变换后的标签, 故
      `Pearson(z(score), z(y_rank))` 就是 Spearman 相关 (RankIC) 的可微代理。
    · `y_raw` = raw `fwd_short=10` —— 先 winsorize 再 z-score, 保留分布形状 (厚尾/偏度,
      这正是秩变换丢掉而 MSE 项要补回的信息), 只归一化尺度。
    """
    score = torch.nan_to_num(score, nan=0.0, posinf=0.0, neginf=0.0)
    y_rank = torch.nan_to_num(y_rank, nan=0.0, posinf=0.0, neginf=0.0)
    y_raw = torch.nan_to_num(y_raw, nan=0.0, posinf=0.0, neginf=0.0)

    if score.numel() < 2:
        zero = score.sum() * 0.0
        return {"total": zero, "rankic": zero, "mse": zero, "ic": zero.detach()}

    s = _cs_zscore(score.float())
    ym = _cs_zscore(_winsorize_mad(y_raw.float()))

    # RankIC 项: y_rank 已是秩变换后的标签, 故 Pearson(score, y_rank) 即 Spearman (RankIC)
    rank_ic = _pearson(score.float(), y_rank.float())
    loss_rankic = 1.0 - rank_ic
    loss_mse = F.mse_loss(s, ym)
    total = loss_rankic + lambda_mse * loss_mse

    safe_zero = s.sum() * 0.0
    total = torch.where(torch.isfinite(total), total, safe_zero)
    return {
        "total": total,
        "rankic": loss_rankic.detach(),
        "mse": loss_mse.detach(),
        "ic": rank_ic.detach(),
    }


# ══════════════════════════════════════════════════════════════════════════
# 年链切分 (SPEC §3.4)
# ══════════════════════════════════════════════════════════════════════════

def year_windows(model_year: int) -> dict[str, tuple[int, int]]:
    """模型年 Y → 训练窗 [Y-11, Y-2] (10 年) / 验证年 Y-1 / serving 年 Y。

    实例: Y=2020 → 训练 2009-2018, val 2019, serving 2020 (与 SPEC §3.4 一致)。
    """
    return {
        "train": (model_year - TRAIN_WINDOW_YEARS - 1, model_year - 2),
        "val": (model_year - 1, model_year - 1),
        "serving": (model_year, model_year),
    }


def _year_indices(pack: FE.GpuPack, lo: int, hi: int) -> np.ndarray:
    idx = pack.eligible_dates()
    years = np.asarray(pack.dates[idx], dtype="datetime64[Y]").astype(int) + 1970
    return idx[(years >= lo) & (years <= hi)]


def _val_indices(pack: FE.GpuPack, val_year: int) -> np.ndarray:
    """验证年索引, 末尾裁掉 `LONG_HORIZON + 1` 天。

    `forward_returns` 定义 `out[t] = close[t+h+1]/close[t+1] − 1`, 标签完全落在验证年内
    需 `t + h + 1 <= 年末`, 故末尾恰好 `h + 1` 天不可用 (SPEC §3.3 val_tail_trim, 派生式)。
    """
    idx = _year_indices(pack, val_year, val_year)
    trim = pack.long_horizon + 1
    return idx[:-trim] if len(idx) > trim else idx[:0]


# ══════════════════════════════════════════════════════════════════════════
# P14 ep 级中继保护
# ══════════════════════════════════════════════════════════════════════════

def _pack_scaler(pack: FE.GpuPack) -> np.ndarray:
    """从 GpuPack 的四个 device 张量还原 (4, lookback, F) scaler。"""
    stats = torch.stack([pack.lo, pack.hi, pack.mu, pack.std]).squeeze(1)  # (4,S,F,G)
    stats = stats.permute(0, 1, 3, 2).reshape(4, pack.lookback, len(FE.FIELDS))
    return stats.detach().cpu().numpy().astype(np.float32)


def _atomic_save(payload: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    torch.save(payload, tmp)
    os.replace(tmp, path)


def _resume_path(seed: int, year: int) -> Path:
    return CKPT_ROOT / f"seed{seed}" / f"year{year}.resume.pt"


def _checkpoint_path(seed: int, year: int) -> Path:
    return CKPT_ROOT / f"seed{seed}" / f"year{year}.pt"


# ══════════════════════════════════════════════════════════════════════════
# 单 epoch (P14 GPU 全调度: 累积为 GPU tensor, epoch 末同步一次)
# ══════════════════════════════════════════════════════════════════════════

def _run_epoch(
    model: UsRnnModel,
    pack: FE.GpuPack,
    indices: np.ndarray,
    *,
    optimizer: torch.optim.Optimizer | None,
    lambda_mse: float,
    rng: np.random.Generator | None = None,
) -> dict[str, float]:
    """一个 epoch。`optimizer=None` 即验证/评价路径 (no_grad)。

    batch = 1 个交易日的全截面 (SPEC §3.4 batch_size_dates=1) —— 截面损失必须在
    完整截面上算, 否则 RankIC 的"截面"就不是真实截面。
    """
    training = optimizer is not None
    model.train(training)
    device = pack.device
    order = rng.permutation(indices) if rng is not None else indices

    acc = {k: torch.zeros((), device=device) for k in
           ("total", "rankic", "mse", "ic", "grad_norm", "clipped")}
    days = torch.zeros((), device=device)

    for t in order:
        t = int(t)
        with torch.set_grad_enabled(training):
            x, mask = pack.sample(t, labelled=True)
            n_valid = int(mask.sum())
            if n_valid < MIN_CROSS_SECTION:
                continue
            score = model(x[mask])
            parts = rnn_loss(
                score, pack.y_rank[t][mask], pack.y_raw_short[t][mask],
                lambda_mse=lambda_mse,
            )
        if training:
            optimizer.zero_grad(set_to_none=True)
            parts["total"].backward()
            grad_norm = torch.nn.utils.clip_grad_norm_(model.parameters(), GRAD_CLIP)
            optimizer.step()
            acc["grad_norm"] += grad_norm.detach()
            acc["clipped"] += (grad_norm.detach() > GRAD_CLIP).float()
        acc["total"] += parts["total"].detach()
        acc["rankic"] += parts["rankic"]
        acc["mse"] += parts["mse"]
        acc["ic"] += parts["ic"]
        days += 1.0

    n = float(days.item())                       # epoch 末唯一一次同步
    if n == 0:
        raise ValueError("epoch 内无有效截面日 —— 检查 mask 与 MIN_CROSS_SECTION")
    out = {k: float(v.item()) / n for k, v in acc.items()}
    out["effective_days"] = n
    out["grad_clip_rate"] = out.pop("clipped")
    return out


# ══════════════════════════════════════════════════════════════════════════
# 年度训练 (SPEC §3.4: warm-start / 早停对称 / P14 resume)
# ══════════════════════════════════════════════════════════════════════════

def train_year(
    pack: FE.GpuPack,
    model_year: int,
    seed: int,
    *,
    lambda_mse: float = LAMBDA_MSE,
    max_epochs: int = MAX_EPOCHS,
    device: str = "cuda",
    max_days_per_epoch: int | None = None,
) -> dict:
    """`max_days_per_epoch` 仅供上云前的本地链路 smoke —— 均匀抽稀训练/验证日期,
    让一个 epoch 在 CPU 上几分钟内跑完。**正式训练必须为 None**, 产物带 `smoke=True`
    标记且不写入正式 checkpoint 路径。"""
    windows = year_windows(model_year)
    train_idx = _year_indices(pack, *windows["train"])
    val_idx = _val_indices(pack, windows["val"][0])
    if max_days_per_epoch:
        def _thin(idx: np.ndarray) -> np.ndarray:
            if len(idx) <= max_days_per_epoch:
                return idx
            return idx[np.linspace(0, len(idx) - 1, max_days_per_epoch).astype(int)]
        train_idx, val_idx = _thin(train_idx), _thin(val_idx)
        _log(f"  ⚠️ smoke 模式: 抽稀到 train={len(train_idx)} / val={len(val_idx)} 日")
    if len(train_idx) == 0 or len(val_idx) == 0:
        raise ValueError(
            f"year={model_year} 样本为空: train={len(train_idx)} val={len(val_idx)}"
        )
    _log(
        f"year={model_year} seed={seed} 训练 {windows['train'][0]}-{windows['train'][1]} "
        f"({len(train_idx)} 日) / 验证 {windows['val'][0]} ({len(val_idx)} 日, "
        f"已裁尾 {pack.long_horizon + 1})"
    )

    torch.manual_seed(seed)
    model = UsRnnModel(in_channels=len(FE.FIELDS)).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)
    rng = np.random.default_rng(seed)
    start_epoch, best_loss, best_epoch, no_improve = 1, float("inf"), 0, 0
    best_state = None
    history: list[dict] = []

    resume_path = _resume_path(seed, model_year)
    if resume_path.exists():
        # P14: resume 优先于 warm-start
        state = torch.load(resume_path, map_location=device, weights_only=False)
        if int(state.get("schema_version", -1)) != CKPT_SCHEMA_VERSION:
            raise ValueError(f"resume schema 漂移: {state.get('schema_version')}")
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        rng = np.random.default_rng()
        rng.bit_generator.state = state["rng_state"]
        start_epoch = int(state["epoch"]) + 1
        best_loss = float(state["best_loss"])
        best_epoch = int(state["best_epoch"])
        no_improve = int(state["no_improve"])
        best_state = state.get("best_state")
        history = list(state.get("history", []))
        _log(f"  P14 resume: 从 ep {start_epoch} 续训 (best@{best_epoch} {best_loss:.6f})")
    elif model_year != PREROLL_YEAR:
        # warm-start: 同 seed 前一年 checkpoint; 缺失即响亮失败 (SPEC §3.4 / §9 R6)
        previous = _checkpoint_path(seed, model_year - 1)
        if not previous.exists():
            raise FileNotFoundError(
                f"year={model_year} 缺同 seed 前一年 checkpoint: {previous}\n"
                "SPEC §3.4 train_schedule: 年链连续, 缺前一年即 fail; 不得静默降级为冷启"
            )
        state = torch.load(previous, map_location=device, weights_only=False)
        model.load_state_dict(state["model"])
        _log(f"  warm-start ← {previous.name}")
    else:
        _log("  cold-start (2019 pre-roll, 只产 2020 warm-start 用的 checkpoint)")

    for epoch in range(start_epoch, max_epochs + 1):
        started = time.time()
        train_metrics = _run_epoch(
            model, pack, train_idx, optimizer=optimizer, lambda_mse=lambda_mse, rng=rng,
        )
        val_metrics = _run_epoch(
            model, pack, val_idx, optimizer=None, lambda_mse=lambda_mse,
        )
        # ★ 早停 = 验证集上的同一个 L (SPEC §3.3 对称口径, 用户 2026-09-07 裁定)
        val_loss = val_metrics["total"]
        improved = val_loss < best_loss - 1e-12
        if improved:
            best_loss, best_epoch, no_improve = val_loss, epoch, 0
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        elif epoch >= EARLY_STOP_MIN_EPOCHS:
            # SPEC §3.4: patience 从 ep 10 起算; 只推迟"停"的判定, 不改"选"的逻辑
            no_improve += 1

        record = {
            "epoch": epoch,
            "train_total": train_metrics["total"],
            "train_rankic": train_metrics["rankic"],
            "train_mse": train_metrics["mse"],
            "train_ic": train_metrics["ic"],
            "val_total": val_loss,
            "val_rankic": val_metrics["rankic"],
            "val_mse": val_metrics["mse"],
            "val_ic": val_metrics["ic"],
            "grad_norm_mean": train_metrics["grad_norm"],
            "grad_clip_rate": train_metrics["grad_clip_rate"],
            "effective_days": val_metrics["effective_days"],
            "seconds": round(time.time() - started, 1),
        }
        history.append(record)
        _log(
            f"  ep{epoch:3d} train {train_metrics['total']:.6f} "
            f"(ic {train_metrics['ic']:+.4f}) | val {val_loss:.6f} "
            f"(ic {val_metrics['ic']:+.4f}) | best@{best_epoch} {best_loss:.6f} "
            f"| no_improve {no_improve} | {record['seconds']}s"
        )
        # P14 ep 级中继: 原子写, 新 ep 覆盖旧文件
        _atomic_save(
            {
                "schema_version": CKPT_SCHEMA_VERSION,
                "epoch": epoch,
                "model": model.state_dict(),
                "optimizer": optimizer.state_dict(),
                "rng_state": rng.bit_generator.state,
                "best_loss": best_loss,
                "best_epoch": best_epoch,
                "no_improve": no_improve,
                "best_state": best_state,
                "history": history,
            },
            resume_path,
        )
        if no_improve >= EARLY_STOP_PATIENCE and epoch >= EARLY_STOP_MIN_EPOCHS:
            _log(f"  早停于 ep{epoch} (patience {EARLY_STOP_PATIENCE}, best@{best_epoch})")
            break

    if best_state is None or not np.isfinite(best_loss):
        raise ValueError(f"year={model_year} seed={seed} 无有限的最佳 epoch, fail-closed")

    checkpoint_path = _checkpoint_path(seed, model_year)
    if max_days_per_epoch:
        checkpoint_path = checkpoint_path.with_name(f"{checkpoint_path.stem}.smoke.pt")
    _atomic_save(
        {
            "schema_version": CKPT_SCHEMA_VERSION,
            "variant": FE.VARIANT,
            "model_year": model_year,
            "seed": seed,
            "model": best_state,
            # ★ scaler 随 checkpoint 走: factor.py 因 P5 standalone 读不到 pack (1.8 GB
            # research 产物), 推理所需的位置级统计量必须自带 (standard 入库时随
            # checkpoint 落 v{N}/artifacts/)。仅 4×150×7 float32 = 16.8 KB。
            "scaler": _pack_scaler(pack),
            "feature_names": list(FE.FIELDS),
            "lookback": pack.lookback,
            "sequence_steps": pack.seq_len,
            "group_size": pack.group_size,
            "best_epoch": best_epoch,
            "best_val_loss": best_loss,
            "lambda_mse": lambda_mse,
            "history": history,
            # manifest (SPEC §7.3): label_end <= train_asof 由年链切分保证
            "train_asof": f"{windows['train'][1]}-12-31",
            "label_cutoff": f"{windows['val'][0]}-12-31",
            "serving_start": f"{model_year}-01-01",
            "serving_end": f"{model_year}-12-31",
            "symbol_universe_asof": str(pack.dates[-1])[:10],
            "eligibility_policy": "abcm_r3_wide_domain_matrix_pool_projection",
            "pack_variant": pack.variant,
            "spec_version": "0.1.3",
            "smoke": bool(max_days_per_epoch),
        },
        checkpoint_path,
    )
    resume_path.unlink(missing_ok=True)          # P14: 正式 checkpoint 落盘后删 resume
    metrics_path = LOG_DIR / f"epoch_metrics_seed{seed}_year{model_year}.json"
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(
        json.dumps({"seed": seed, "year": model_year, "best_epoch": best_epoch,
                    "best_val_loss": best_loss, "history": history},
                   ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    _log(f"  checkpoint → {checkpoint_path.name} (best@{best_epoch} val {best_loss:.6f})")
    return {"year": model_year, "seed": seed, "best_epoch": best_epoch,
            "best_val_loss": best_loss, "epochs_run": len(history)}


# ══════════════════════════════════════════════════════════════════════════
# 推理 (SPEC §4.5 / §3.5)
# ══════════════════════════════════════════════════════════════════════════

@torch.no_grad()
def infer_year(
    pack: FE.GpuPack, model_year: int, seed: int, *, device: str = "cuda",
) -> "pd.DataFrame":
    """用 `checkpoint(model_year)` 对该年每个交易日推理 → 落盘 score。

    serving 只消费 `feature_eligibility`, **不读任何标签** (SPEC §4.5 / §9 R5)。
    """
    import pandas as pd

    path = _checkpoint_path(seed, model_year)
    if not path.exists():
        raise FileNotFoundError(f"缺 checkpoint: {path}")
    state = torch.load(path, map_location=device, weights_only=False)
    if int(state.get("schema_version", -1)) != CKPT_SCHEMA_VERSION:
        raise ValueError(f"checkpoint schema 漂移: {state.get('schema_version')}")
    if str(state.get("pack_variant")) != pack.variant:
        raise ValueError(
            f"pack 身份不匹配: checkpoint={state.get('pack_variant')} vs pack={pack.variant}"
        )
    model = UsRnnModel(in_channels=len(FE.FIELDS)).to(device)
    model.load_state_dict(state["model"])
    model.eval()

    indices = _year_indices(pack, model_year, model_year)
    if len(indices) == 0:
        raise ValueError(f"year={model_year} 无可推理交易日")
    rows, dates = [], []
    for t in indices:
        t = int(t)
        x, _ = pack.sample(t, labelled=False)     # labelled=False: 不读标签
        eligible = pack.eligibility[t]
        scores = torch.full((pack.n_symbols,), float("nan"), device=pack.device)
        if int(eligible.sum()) >= MIN_CROSS_SECTION:
            scores[eligible] = model(x[eligible]).float()
        rows.append(scores.cpu().numpy())
        dates.append(pack.dates[t])

    frame = pd.DataFrame(np.stack(rows), index=pd.DatetimeIndex(dates), columns=pack.symbols)
    frame.index.name = "date"
    out = SERVING_ROOT / f"seed{seed}" / f"score_{model_year}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out)
    _log(
        f"infer year={model_year} seed={seed} → {out.name} "
        f"({len(frame)} 日, 逐日有分中位 {int(np.median(np.isfinite(frame.to_numpy()).sum(1)))})"
    )
    return frame


def aggregate_seeds(years: list[int], seeds: tuple[int, ...] = SEEDS) -> "pd.DataFrame":
    """跨 seed 聚合 (SPEC §3.5 / §4.4 D5): **各自截面 z-score 后再等权平均**。

    不能直接平均 —— 单头 `Linear` 输出无任何归一化约束, 不同 seed 的尺度可能相差数倍,
    直接平均等于让尺度最大的 seed 支配 (abcm 的 `alpha.mean` 来自已 cs_zscore 的 16 个头,
    量级天然可比, 本项目没有这个前提)。
    """
    import pandas as pd

    stacked: list[pd.DataFrame] = []
    for seed in seeds:
        parts = []
        for year in years:
            path = SERVING_ROOT / f"seed{seed}" / f"score_{year}.parquet"
            if not path.exists():
                raise FileNotFoundError(f"缺 seed={seed} year={year} 的 score: {path}")
            parts.append(pd.read_parquet(path))
        frame = pd.concat(parts).sort_index()
        values = frame.to_numpy(dtype="float64")
        mean = np.nanmean(values, axis=1, keepdims=True)
        std = np.nanstd(values, axis=1, keepdims=True)
        stacked.append(pd.DataFrame((values - mean) / (std + 1e-8),
                                    index=frame.index, columns=frame.columns))
    combined = sum(stacked) / len(stacked)
    out = SERVING_ROOT / "formal" / f"score_{min(years)}_{max(years)}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    combined.to_parquet(out)
    _log(f"formal 聚合 {len(seeds)} seed × {len(years)} 年 → {out}")
    return combined


# ══════════════════════════════════════════════════════════════════════════
# selftest (P14 契约自检; 合成数据, 不碰真实 pack)
# ══════════════════════════════════════════════════════════════════════════

def cmd_selftest(args) -> int:
    checks: list[tuple[str, bool, str]] = []
    torch.manual_seed(0)
    device = "cpu"

    model = UsRnnModel(in_channels=len(FE.FIELDS)).to(device)
    n = 64
    x = torch.randn(n, FE.SEQ_LEN, len(FE.FIELDS), FE.GROUP_SIZE)
    score = model(x)
    checks.append(("前向输出形状", tuple(score.shape) == (n,), str(tuple(score.shape))))
    n_params = sum(p.numel() for p in model.parameters())
    checks.append(("单打分头", model.head.out_features == 1, f"params={n_params:,}"))
    checks.append(("无 alpha/risk 头",
                   not any(k.startswith(("alpha_head", "risk_head"))
                           for k in model.state_dict()), ""))

    # 目标函数: 完美排序 → RankIC 项 ≈ 0; 反排序 → ≈ 2
    y_rank = torch.linspace(0.001, 0.999, n)
    perfect = rnn_loss(y_rank.clone(), y_rank, y_rank, lambda_mse=0.0)
    reversed_ = rnn_loss(-y_rank.clone(), y_rank, y_rank, lambda_mse=0.0)
    checks.append(("完美排序 L_rankic→0", abs(float(perfect["rankic"])) < 1e-4,
                   f"{float(perfect['rankic']):.6f}"))
    checks.append(("反向排序 L_rankic→2", abs(float(reversed_["rankic"]) - 2.0) < 1e-4,
                   f"{float(reversed_['rankic']):.6f}"))

    # MSE 项对极端值的稳健性: 注入一个 +300% 的真实极端收益, 损失不应爆炸
    y_raw = torch.randn(n) * 0.05
    y_raw[0] = 3.0
    with_outlier = rnn_loss(y_rank.clone(), y_rank, y_raw, lambda_mse=1.0)
    checks.append(("winsorize 生效 (极端值不爆炸)",
                   float(with_outlier["mse"]) < 10.0, f"mse={float(with_outlier['mse']):.4f}"))

    # 梯度可回传
    score = model(x)
    loss = rnn_loss(score, y_rank, y_raw)["total"]
    loss.backward()
    grads = [p.grad for p in model.parameters() if p.grad is not None]
    finite = all(bool(torch.isfinite(g).all()) for g in grads)
    checks.append(("梯度有限且全参数可训", finite and len(grads) == len(list(model.parameters())),
                   f"{len(grads)} 组"))

    # 年链切分
    windows = year_windows(2020)
    checks.append(("年链切分 2020", windows["train"] == (2009, 2018) and windows["val"] == (2019, 2019),
                   str(windows)))

    failed = 0
    print("\n=== train.py selftest ===")
    for name, ok, detail in checks:
        print(f"  {'✅' if ok else '❌'} {name}: {detail}")
        failed += 0 if ok else 1
    print(f"\n{'PASS' if not failed else f'FAIL ({failed} 项)'}")
    return 0 if not failed else 2


# ══════════════════════════════════════════════════════════════════════════
# CLI
# ══════════════════════════════════════════════════════════════════════════

def _resolve_device(name: str) -> str:
    if name != "auto":
        return name
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


def cmd_train(args) -> int:
    device = _resolve_device(args.device)
    pack = FE.load_pack(Path(args.pack) if args.pack else FE.PACK_PATH, device=device)
    _log(f"pack={pack.variant} device={device} λ={args.lambda_mse}")
    years = [int(y) for y in args.years.split(",")] if args.years else \
        [PREROLL_YEAR, *FORMAL_YEARS]
    results = []
    for year in years:
        results.append(train_year(
            pack, year, args.seed, lambda_mse=args.lambda_mse,
            max_epochs=args.max_epochs, device=device,
            max_days_per_epoch=args.max_days_per_epoch,
        ))
    print(json.dumps(results, ensure_ascii=False, indent=1))
    return 0


def cmd_infer(args) -> int:
    device = _resolve_device(args.device)
    pack = FE.load_pack(Path(args.pack) if args.pack else FE.PACK_PATH, device=device)
    years = [int(y) for y in args.years.split(",")] if args.years else list(FORMAL_YEARS)
    for year in years:
        if year == PREROLL_YEAR:
            raise ValueError("2019 是 pre-roll, 不产 serving/formal (SPEC §3.4 formal_years)")
        infer_year(pack, year, args.seed, device=device)
    return 0


def cmd_aggregate(args) -> int:
    years = [int(y) for y in args.years.split(",")] if args.years else list(FORMAL_YEARS)
    aggregate_seeds(years)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="us_rnn_research 训练层")
    sub = parser.add_subparsers(dest="command", required=True)

    train = sub.add_parser("train", help="年链训练 (warm-start + 早停 + P14 resume)")
    train.add_argument("--seed", type=int, default=SEEDS[0])
    train.add_argument("--years", default=None, help="逗号分隔; 默认 2019(pre-roll)+2020-2026")
    train.add_argument("--lambda-mse", type=float, default=LAMBDA_MSE, dest="lambda_mse")
    train.add_argument("--max-epochs", type=int, default=MAX_EPOCHS)
    train.add_argument("--pack", default=None)
    train.add_argument("--device", default="auto")
    train.add_argument("--max-days-per-epoch", type=int, default=None,
                       dest="max_days_per_epoch",
                       help="仅供本地链路 smoke: 抽稀每 epoch 的交易日; 正式训练不要传")
    train.set_defaults(func=cmd_train)

    infer = sub.add_parser("infer", help="按年推理出分 (不读标签)")
    infer.add_argument("--seed", type=int, default=SEEDS[0])
    infer.add_argument("--years", default=None)
    infer.add_argument("--pack", default=None)
    infer.add_argument("--device", default="auto")
    infer.set_defaults(func=cmd_infer)

    aggregate = sub.add_parser("aggregate", help="跨 seed 聚合 formal score")
    aggregate.add_argument("--years", default=None)
    aggregate.set_defaults(func=cmd_aggregate)

    selftest = sub.add_parser("selftest", help="模型/损失/年链契约自检 (合成数据)")
    selftest.set_defaults(func=cmd_selftest)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
