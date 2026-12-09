"""MC-JEPA (arXiv:2611.13572) 纯 PyTorch 全规格模型定义。

逐行对齐官方源码 `OpenFinMind/MC-JEPA/mc_jepa/models/qtsmfjepa/modeling_qtsmfjepa.py`
与论文 Table 4 / Table 5 正式 MC-JEPA 配置 (零外部仓库依赖, 不依赖 transformers):

  - 骨干编码器 `MCJepaStockEncoder`: 12 层 Pre-LN 双向 Transformer, D=256, 8 头, MLP=1024,
    patch_len=10, max_patches=96 (lookback=960, in_features=5), 读出 [CLS] (9.52M 参数)
  - EMA 目标编码器: 结构相同, 动量 tau 从 0.996 线性退火至 1.0, 预测 horizons=(1, 60, 240)
    起始的长度 target_block_len=30 目标块
  - 留一法市场条件 `loo_mean`: 同决策时点条件池 |M_t|=32 其余股票未来目标嵌入均值,
    经滑动一/二阶矩按总方差尺度标准化; 支持 `condition_placebo` 错位日期安慰剂对照
  - 因子结构预测器 (`condition_predictor="factor"`):
      u_hat_0 = a_phi(z_i, h)
      u_hat_c = a_phi(z_i, h) + B_psi(z_i, h) @ g(c_tilde_{-i,h})
    默认单市场因子 K=1, 损失 L = (1 - lambda) * L_0 + lambda * L_c (lambda=0.75)
  - 合成单因子面板模型 `SyntheticMCJepaModel`: 对齐论文 Section 4.5 / Appendix B (2 层 MLP)
"""

from __future__ import annotations

import copy
import math
from contextlib import nullcontext
from dataclasses import dataclass

import torch
import torch.nn as nn
import torch.nn.functional as F


def _no_autocast(device: torch.device):
    if device.type in ("cuda", "cpu"):
        return torch.autocast(device_type=device.type, enabled=False)
    return nullcontext()


@dataclass
class MCJepaConfig:
    """论文 Table 4 & Table 5 正式全规格配置。"""

    in_features: int = 5
    patch_len: int = 10
    max_patches: int = 96
    input_clip: float = 10.0
    readout: str = "cls"  # "cls" | "mean"
    hidden_size: int = 256
    num_hidden_layers: int = 12
    num_attention_heads: int = 8
    intermediate_size: int = 1024
    hidden_dropout_prob: float = 0.0
    attention_probs_dropout_prob: float = 0.0
    layer_norm_eps: float = 1e-6
    initializer_range: float = 0.02
    predictor_layers: int = 2
    horizons: tuple[int, ...] = (1, 60, 240)
    target_block_len: int = 30
    loss_stats_momentum: float = 0.99
    ema_momentum: float = 0.996
    ema_momentum_end: float = 1.0
    # 正式 MC-JEPA 关键开关 (源码 modeling_qtsmfjepa.py L12-20)
    market_condition: str = "loo_mean"  # "none" | "loo_mean"
    condition_predictor: str = "factor"  # "factor" | "shared"
    condition_dim: int = 1  # K=1 单市场因子
    condition_weight: float = 0.75  # lambda=0.75
    factor_stop_base: bool = False
    factor_loadings: str = "mlp"  # "mlp" | "linear"
    condition_placebo: bool = False
    context_symbols: int = 8  # |S_t|=8 (0 表示全池计分)

    @property
    def lookahead(self) -> int:
        return max(self.horizons) + self.target_block_len - 1


class MCJepaMLPBlock(nn.Module):
    """Pre-LN 残差 MLP 块 (对齐 QTSMFJepaMLPBlock)。"""

    def __init__(self, hidden_size: int, intermediate_size: int, layer_norm_eps: float = 1e-6, dropout: float = 0.0):
        super().__init__()
        self.norm = nn.LayerNorm(hidden_size, eps=layer_norm_eps)
        self.fc1 = nn.Linear(hidden_size, intermediate_size)
        self.act = nn.GELU()
        self.fc2 = nn.Linear(intermediate_size, hidden_size)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x + self.dropout(self.fc2(self.act(self.fc1(self.norm(x)))))


class MCJepaEncoderLayer(nn.Module):
    """Pre-LN 双向 Transformer 层 (对齐 QTSMFJepaEncoderLayer)。"""

    def __init__(self, config: MCJepaConfig):
        super().__init__()
        self.num_heads = config.num_attention_heads
        self.attn_norm = nn.LayerNorm(config.hidden_size, eps=config.layer_norm_eps)
        self.qkv = nn.Linear(config.hidden_size, 3 * config.hidden_size)
        self.proj = nn.Linear(config.hidden_size, config.hidden_size)
        self.attn_dropout = config.attention_probs_dropout_prob
        self.dropout = nn.Dropout(config.hidden_dropout_prob)
        self.mlp = MCJepaMLPBlock(
            config.hidden_size,
            config.intermediate_size,
            config.layer_norm_eps,
            config.hidden_dropout_prob,
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        S, T, D = x.shape
        q, k, v = self.qkv(self.attn_norm(x)).view(S, T, 3, self.num_heads, D // self.num_heads).unbind(2)
        attn = F.scaled_dot_product_attention(
            q.transpose(1, 2),
            k.transpose(1, 2),
            v.transpose(1, 2),
            dropout_p=self.attn_dropout if self.training else 0.0,
        )
        x = x + self.dropout(self.proj(attn.transpose(1, 2).reshape(S, T, D)))
        return self.mlp(x)


class MCJepaStockEncoder(nn.Module):
    """单股 Patch Transformer 编码器 E: [S, L, F] -> [S, D] (9.52M 参数)。"""

    def __init__(self, config: MCJepaConfig):
        super().__init__()
        self.patch_len = config.patch_len
        self.max_patches = config.max_patches
        self.input_clip = config.input_clip
        self.patch_embed = nn.Linear(config.patch_len * config.in_features, config.hidden_size)
        self.cls_token = nn.Parameter(torch.zeros(1, 1, config.hidden_size))
        self.position_embeddings = nn.Parameter(torch.zeros(1, config.max_patches + 1, config.hidden_size))
        self.dropout = nn.Dropout(config.hidden_dropout_prob)
        self.layers = nn.ModuleList([MCJepaEncoderLayer(config) for _ in range(config.num_hidden_layers)])
        self.norm = nn.LayerNorm(config.hidden_size, eps=config.layer_norm_eps)

    def forward(self, x: torch.Tensor, readout: str = "cls") -> torch.Tensor:
        S, L, F_ = x.shape
        if L % self.patch_len != 0:
            raise ValueError(f"序列长度 {L} 不是 patch_len={self.patch_len} 的整数倍")
        num_patches = L // self.patch_len
        if num_patches > self.max_patches:
            raise ValueError(f"patch 数 {num_patches} 超出 max_patches={self.max_patches}")

        clip = self.input_clip
        x = torch.nan_to_num(x, nan=0.0, posinf=clip, neginf=-clip).clamp(-clip, clip)
        tokens = self.patch_embed(x.reshape(S, num_patches, self.patch_len * F_).to(self.patch_embed.weight.dtype))
        h = torch.cat([self.cls_token.expand(S, -1, -1), tokens], dim=1)
        h = h + self.position_embeddings[:, : num_patches + 1]
        h = self.dropout(h)
        for layer in self.layers:
            h = layer(h)
        if readout == "mean":
            return self.norm(h[:, 1:]).mean(dim=1)
        return self.norm(h[:, 0])


class MCJepaPredictor(nn.Module):
    """两层残差 MLP 预测头 (对齐 QTSMFJepaPredictor)。"""

    def __init__(self, config: MCJepaConfig, num_inputs: int):
        super().__init__()
        D = config.hidden_size
        self.inp = nn.Linear(num_inputs * D, D)
        self.blocks = nn.ModuleList(
            [
                MCJepaMLPBlock(D, config.intermediate_size, config.layer_norm_eps, config.hidden_dropout_prob)
                for _ in range(config.predictor_layers)
            ]
        )
        self.norm = nn.LayerNorm(D, eps=config.layer_norm_eps)
        self.out = nn.Linear(D, D)

    def forward(self, *inputs: torch.Tensor) -> torch.Tensor:
        x = self.inp(torch.cat(inputs, dim=-1))
        for block in self.blocks:
            x = block(x)
        return self.out(self.norm(x))


@torch.no_grad()
def spectrum_diagnostics(x: torch.Tensor) -> tuple[float, float]:
    """表征有效秩 (exp entropy of covariance eigenvalues) 与各维均值标准差。"""
    x = x.detach().float().reshape(-1, x.shape[-1])
    if x.shape[0] < 2:
        return float("nan"), float("nan")
    x = x - x.mean(dim=0)
    cov = (x.T @ x) / (x.shape[0] - 1)
    # MPS 上 eigvalsh 回退 CPU float64 更稳
    eig = torch.linalg.eigvalsh(cov.cpu().double()).clamp_min(0.0)
    p = eig / eig.sum().clamp_min(1e-12)
    erank = torch.exp(-(p * torch.log(p.clamp_min(1e-12))).sum()).item()
    std = cov.diagonal().clamp_min(0.0).sqrt().mean().item()
    return erank, std


class MCJepaModel(nn.Module):
    """完整 MC-JEPA 模型 (单股编码器 + EMA 目标编码器 + 留一法单因子条件预测器)。"""

    def __init__(self, config: MCJepaConfig):
        super().__init__()
        self.config = config
        D = config.hidden_size
        H = len(config.horizons)

        self.encoder = MCJepaStockEncoder(config)
        self.target_encoder = copy.deepcopy(self.encoder)
        self.target_encoder.requires_grad_(False)

        self.horizon_embeddings = nn.Embedding(H, D)
        self.condition_proj = None
        self.factor_loadings = None
        self.loadings_out = None

        if config.market_condition != "none":
            if config.condition_predictor == "factor":
                self.condition_proj = nn.Linear(D, config.condition_dim, bias=False)
                if config.factor_loadings == "linear":
                    self.loadings_out = nn.ModuleList([nn.Linear(D, D * config.condition_dim) for _ in range(H)])
                else:
                    self.factor_loadings = MCJepaPredictor(config, num_inputs=2)
                    self.loadings_out = nn.Linear(D, D * config.condition_dim)
            else:
                self.condition_proj = nn.Sequential(
                    nn.Linear(D, config.condition_dim),
                    nn.Linear(config.condition_dim, D),
                )

        shared_cond = self.condition_proj is not None and config.condition_predictor == "shared"
        self.stock_predictor = MCJepaPredictor(config, num_inputs=2 + int(shared_cond))

        for name in ("market", "stock"):
            self.register_buffer(f"{name}_target_mean", torch.zeros(H, D, dtype=torch.float32))
            self.register_buffer(f"{name}_target_sq", torch.ones(H, D, dtype=torch.float32))
        self.register_buffer("target_stats_initialized", torch.zeros((), dtype=torch.bool))

        self._init_all_weights()
        self.target_encoder.load_state_dict(self.encoder.state_dict())

    def _init_all_weights(self) -> None:
        std = self.config.initializer_range
        for m in self.modules():
            if isinstance(m, nn.Linear):
                m.weight.data.normal_(mean=0.0, std=std)
                if m.bias is not None:
                    m.bias.data.zero_()
            elif isinstance(m, nn.Embedding):
                m.weight.data.normal_(mean=0.0, std=std)
            elif isinstance(m, nn.LayerNorm):
                m.weight.data.fill_(1.0)
                m.bias.data.zero_()
            elif isinstance(m, MCJepaStockEncoder):
                m.cls_token.data.normal_(mean=0.0, std=std)
                m.position_embeddings.data.normal_(mean=0.0, std=std)

    @torch.no_grad()
    def update_target_encoder(self, momentum: float) -> None:
        for target, online in zip(self.target_encoder.parameters(), self.encoder.parameters()):
            target.lerp_(online.detach().to(target.dtype), 1.0 - momentum)

    def _encode_panel(self, encoder: nn.Module, x: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        """只编码有效股票: x [B, N, *extra, T, F] -> [B, N, *extra, D]。"""
        flat = x[mask]
        extra = flat.shape[1:-2]
        states = encoder(flat.reshape(-1, *flat.shape[-2:]), readout=self.config.readout)
        states = states.reshape(flat.shape[0], *extra, -1)
        out = states.new_zeros(*mask.shape, *states.shape[1:])
        out[mask] = states
        return out

    def _future_blocks(self, future: torch.Tensor) -> torch.Tensor:
        """future [B, N, lookahead, F] -> [B, N, H, Delta, F]。"""
        delta = self.config.target_block_len
        if future.shape[2] < self.config.lookahead:
            raise ValueError(f"future 长度 {future.shape[2]} < 所需 {self.config.lookahead}")
        return torch.stack([future[:, :, h - 1 : h - 1 + delta] for h in self.config.horizons], dim=2)

    @torch.no_grad()
    def _target_stats(self, name: str, target: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        count = max(float(target.shape[0]), 1.0)
        mean = target.sum(dim=0) / count
        sq = target.square().sum(dim=0) / count
        running_mean = getattr(self, f"{name}_target_mean")
        running_sq = getattr(self, f"{name}_target_sq")
        if self.training:
            if bool(self.target_stats_initialized.item()):
                running_mean.lerp_(mean, 1.0 - self.config.loss_stats_momentum)
                running_sq.lerp_(sq, 1.0 - self.config.loss_stats_momentum)
            else:
                running_mean.copy_(mean)
                running_sq.copy_(sq)
        elif not bool(self.target_stats_initialized.item()):
            return mean, (sq - mean.square()).clamp_min(0.0)
        return running_mean, (running_sq - running_mean.square()).clamp_min(0.0)

    def _normalized_mse(
        self, name: str, pred: torch.Tensor, target: torch.Tensor, stats: tuple[torch.Tensor, torch.Tensor] | None = None
    ) -> torch.Tensor:
        mean, var = self._target_stats(name, target) if stats is None else stats
        scale = (var.sum(dim=-1).clamp_min(1e-6) / target.shape[-1]).sqrt()[:, None]
        return (pred - (target - mean) / scale).square().mean(dim=-1).mean(dim=0)

    def _context_subset(self, mask: torch.Tensor) -> torch.Tensor:
        k = self.config.context_symbols
        if k <= 0:
            return mask
        if self.training:
            score = torch.rand(mask.shape, device=mask.device)
        else:
            score = torch.linspace(0.0, 1.0, mask.shape[1], device=mask.device).expand(mask.shape)
        score = score.masked_fill(~mask, 2.0)
        rank = score.argsort(dim=1).argsort(dim=1)
        return mask & (rank < k)

    @staticmethod
    def _placebo_source(timestamp: torch.Tensor | None, B: int, device: torch.device) -> torch.Tensor:
        perm = torch.randperm(B, device=device)
        source = torch.empty_like(perm)
        source[perm] = perm.roll(1)
        if timestamp is None or B < 2:
            return source
        date = timestamp.to(device) // 1_000_000
        for _ in range(8):
            same = date[source] == date
            if not same.any():
                break
            source[same] = torch.randint(B, (int(same.sum()),), device=device)
        return source

    def _market_condition(
        self,
        u: torch.Tensor,
        u_valid: torch.Tensor,
        common: torch.Tensor,
        counts: torch.Tensor,
        batch_idx: torch.Tensor,
        source: torch.Tensor | None = None,
    ) -> torch.Tensor:
        n = counts[batch_idx]  # [S, 1, 1]
        loo = (u.sum(dim=1)[batch_idx] - u_valid) / (n - 1).clamp_min(1)
        if source is not None:
            loo = common[source][batch_idx]
        mean, var = self._target_stats("market", common)
        scale = (var.sum(dim=-1).clamp_min(1e-6) / u.shape[-1]).sqrt()[:, None]
        return ((loo - mean) / scale) * (n > 1)

    @torch.no_grad()
    def encode_single(self, context: torch.Tensor) -> torch.Tensor:
        """推理接口 (纯单股独立, 不需任何截面同伴): context [S, L, F] -> z [S, D]。"""
        return self.encoder(context, readout=self.config.readout)

    @torch.no_grad()
    def extract_loadings(self, z: torch.Tensor, horizon_idx: int = -1) -> torch.Tensor:
        """提取指定周期的因子载荷向量 B_psi(z, h) -> [S, D, K] (用于无标签 Beta 诊断)。"""
        if self.loadings_out is None:
            raise RuntimeError("当前模型未启用 condition_predictor='factor'")
        S = z.shape[0]
        h_idx = horizon_idx % len(self.config.horizons)
        if self.factor_loadings is None:
            raw = self.loadings_out[h_idx](z)
        else:
            h_emb = self.horizon_embeddings.weight[h_idx][None].expand(S, -1)
            raw = self.loadings_out(self.factor_loadings(z, h_emb))
        return raw.view(S, self.config.hidden_size, self.config.condition_dim)

    def forward(
        self,
        context: torch.Tensor,
        future: torch.Tensor | None = None,
        symbol_mask: torch.Tensor | None = None,
        timestamp: torch.Tensor | None = None,
        return_diagnostics: bool = False,
    ) -> dict[str, torch.Tensor | dict[str, float]]:
        config = self.config
        B, N = context.shape[:2]
        mask = torch.ones(B, N, dtype=torch.bool, device=context.device) if symbol_mask is None else symbol_mask.bool()
        enc_mask = mask if future is None else self._context_subset(mask)
        z = self._encode_panel(self.encoder, context, enc_mask)

        if future is None:
            return {"stock_states": z}

        with torch.no_grad():
            self.target_encoder.eval()
            blocks = self._future_blocks(future)  # [B, N, H, Delta, F]
            u = self._encode_panel(self.target_encoder, blocks, mask).float()  # [B, N, H, D]
            counts = mask.sum(dim=1).clamp_min(1)[:, None, None]
            common = u.sum(dim=1) / counts
            batch_idx = enc_mask.nonzero(as_tuple=True)[0]
            u_valid = u[enc_mask]  # [S, H, D]
            stock_stats = self._target_stats("stock", u_valid)
            condition = None
            if config.market_condition == "loo_mean":
                source = self._placebo_source(timestamp, B, u.device) if config.condition_placebo else None
                condition = self._market_condition(u, u_valid, common, counts, batch_idx, source)

        H = len(config.horizons)
        S = u_valid.shape[0]
        horizon = self.horizon_embeddings.weight[None].expand(S, -1, -1)  # [S, H, D]
        z_valid = z[enc_mask][:, None].expand(S, H, -1)  # [S, H, D]

        is_factor = condition is not None and config.condition_predictor == "factor"
        stock_pred_cond = None
        if is_factor:
            factors = self.condition_proj(condition.to(z_valid.dtype))  # [S, H, K]
            if self.factor_loadings is None:
                loadings = torch.stack([out(z[enc_mask]) for out in self.loadings_out], dim=1)
            else:
                loadings = self.loadings_out(self.factor_loadings(z_valid, horizon))
            exposure = (loadings.view(S, H, -1, factors.shape[-1]) @ factors[..., None]).squeeze(-1)
            stock_pred = self.stock_predictor(z_valid, horizon)
            base = stock_pred.detach() if config.factor_stop_base else stock_pred
            stock_pred_cond = base + exposure
        elif condition is not None:
            projected = self.condition_proj(condition.to(z_valid.dtype))
            stock_pred_cond = self.stock_predictor(z_valid, projected, horizon)
            stock_pred = self.stock_predictor(z_valid, torch.zeros_like(projected), horizon)
        else:
            stock_pred = self.stock_predictor(z_valid, horizon)

        with _no_autocast(context.device):
            uncond_loss = self._normalized_mse("stock", stock_pred.float(), u_valid, stock_stats)
            metrics: dict[str, float] = {
                "loss/uncond": float(uncond_loss.mean().item()),
            }
            if stock_pred_cond is not None:
                cond_loss = self._normalized_mse("stock", stock_pred_cond.float(), u_valid, stock_stats)
                w = config.condition_weight
                stock_loss = (1.0 - w) * uncond_loss + w * cond_loss
                explained = (1.0 - cond_loss / uncond_loss.clamp_min(1e-6)).detach()
                metrics["loss/cond"] = float(cond_loss.mean().item())
                metrics["cond/explained_mean"] = float(explained.mean().item())
                for h_val, exp_v in zip(config.horizons, explained):
                    metrics[f"cond/explained_h{h_val}"] = float(exp_v.item())
            else:
                stock_loss = uncond_loss
            if self.training:
                self.target_stats_initialized.fill_(True)
            loss = stock_loss.mean()
            metrics["loss/total"] = float(loss.item())
            if return_diagnostics:
                erank, std = spectrum_diagnostics(z[enc_mask])
                metrics["erank/stock_state"] = erank
                metrics["std/stock_state"] = std

        return {"loss": loss, "stock_states": z, "metrics": metrics}


class SyntheticMCJepaModel(nn.Module):
    """论文 Section 4.5 / Appendix B 合成单因子面板模型 (2 层 MLP 编码器 + 单因子条件预测器)。"""

    def __init__(self, in_dim: int, hidden_dim: int = 64, cond_weight: float = 0.75, placebo: bool = False):
        super().__init__()
        self.cond_weight = cond_weight
        self.placebo = placebo
        self.encoder = nn.Sequential(
            nn.Linear(in_dim, hidden_dim),
            nn.GELU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.GELU(),
        )
        self.base_head = nn.Linear(hidden_dim, 1)
        self.loading_head = nn.Linear(hidden_dim, 1)
        self.cond_scale = nn.Linear(1, 1, bias=False)

    def encode(self, x: torch.Tensor) -> torch.Tensor:
        return self.encoder(x)

    def forward(self, x: torch.Tensor, y: torch.Tensor) -> dict[str, torch.Tensor | float]:
        """x: [B, N, in_dim], y: [B, N] 下期观测收益 r_{i,t+1}。"""
        B, N, _ = x.shape
        z = self.encoder(x)  # [B, N, D]
        pred_uncond = self.base_head(z).squeeze(-1)  # [B, N]
        loss_uncond = (pred_uncond - y).square().mean()

        if self.cond_weight <= 0.0:
            return {
                "loss": loss_uncond,
                "loss_uncond": float(loss_uncond.item()),
                "loss_cond": float(loss_uncond.item()),
                "explained": 0.0,
            }

        # 留一法截面目标均值: c_{-i,t} = (sum_j y_j - y_i) / (N - 1)
        if self.placebo:
            perm = torch.randperm(B, device=x.device)
            src = torch.empty_like(perm)
            src[perm] = perm.roll(1)
            c_loo = y.mean(dim=1, keepdim=True)[src].expand(B, N)
        else:
            c_loo = (y.sum(dim=1, keepdim=True) - y) / max(N - 1, 1)

        loading = self.loading_head(z).squeeze(-1)  # [B, N]
        factor = self.cond_scale(c_loo.unsqueeze(-1)).squeeze(-1)  # [B, N]
        pred_cond = pred_uncond + loading * factor
        loss_cond = (pred_cond - y).square().mean()
        loss = (1.0 - self.cond_weight) * loss_uncond + self.cond_weight * loss_cond
        explained = float((1.0 - loss_cond.detach() / loss_uncond.detach().clamp_min(1e-8)).item())
        return {
            "loss": loss,
            "loss_uncond": float(loss_uncond.item()),
            "loss_cond": float(loss_cond.item()),
            "explained": explained,
        }


def count_parameters(module: nn.Module) -> int:
    return sum(p.numel() for p in module.parameters())
