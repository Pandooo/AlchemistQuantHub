"""PRISM-VQ 网络结构 — 官方代码 (github.com/finxlab/PRISM-VQ, MIT License,
Copyright (c) 2025 Financial Innovation & Decision Analytics Lab) 的纯 PyTorch 移植。

移植原则 (SPEC.4.4): 结构、默认值与前向数值逐模块照搬官方代码, 只去掉 Lightning /
wandb / einops 依赖。与官方代码的行为差异只有一处并已显式声明:
专家混合的 SparseDispatcher 改为稠密加权和 (门控为 0 的专家贡献为 0, 数值与梯度等价)。

依赖: torch (Pod 公共环境 torch 2.9.1)。不 import quant_core / 研究目录 / ops。

注意 (官方代码运行行为, 照搬):
- 跨资产 Transformer 用 nn.TransformerEncoderLayer 并把 norm1/norm2 换成 RMSNorm。
  eval + 无梯度时 PyTorch 会走 C++ 快速路径, 按 LayerNorm(weight, bias) 计算
  (RMSNorm 的 bias 恒为 0); 训练时走 Python 路径按 RMSNorm 计算。本移植沿用同一构造,
  两种模式下的数值与官方一致。
"""

from __future__ import annotations

import copy
import math

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.distributions.normal import Normal


# ---------------------------------------------------------------------------
# RevIN (module/layers/src/RevIN.py)
# ---------------------------------------------------------------------------
class RevIN(nn.Module):
    def __init__(self, num_features: int, eps: float = 1e-5, affine: bool = True):
        super().__init__()
        self.num_features = num_features
        self.eps = eps
        self.affine = affine
        if affine:
            self.affine_weight = nn.Parameter(torch.ones(num_features))
            self.affine_bias = nn.Parameter(torch.zeros(num_features))

    def forward(self, x: torch.Tensor, mode: str) -> torch.Tensor:
        if mode == "norm":
            dims = tuple(range(1, x.ndim - 1))
            self.mean = torch.mean(x, dim=dims, keepdim=True).detach()
            self.stdev = torch.sqrt(torch.var(x, dim=dims, keepdim=True, unbiased=False) + self.eps).detach()
            x = (x - self.mean) / self.stdev
            if self.affine:
                x = x * self.affine_weight + self.affine_bias
            return x
        if mode == "denorm":
            if self.affine:
                x = (x - self.affine_bias) / (self.affine_weight + self.eps * self.eps)
            return x * self.stdev + self.mean
        raise NotImplementedError(mode)


# ---------------------------------------------------------------------------
# Stage-1 encoder (module/layers/encoder.py)
# ---------------------------------------------------------------------------
class FeatureExtractor(nn.Module):
    def __init__(self, n_feature: int, hidden_dim: int):
        super().__init__()
        self.normalize = nn.LayerNorm(n_feature)
        self.linear = nn.Linear(n_feature, n_feature)
        self.leakyrelu = nn.LeakyReLU()
        self.get_h = nn.GRU(n_feature, hidden_dim, batch_first=True)

    def forward(self, x):
        x = self.leakyrelu(self.normalize(self.linear(x)))
        _, h_n = self.get_h(x)
        return h_n.squeeze(0)


class _RMSNorm(nn.Module):
    def __init__(self, dim: int, eps: float = 1e-6):
        super().__init__()
        self.eps = eps
        self.weight = nn.Parameter(torch.ones(dim))
        self.bias = nn.Parameter(torch.zeros(dim))  # 官方: 只为 state-dict 兼容, 训练前向不用

    def forward(self, x):
        rms = torch.sqrt(torch.mean(x ** 2, dim=-1, keepdim=True) + self.eps)
        return x / rms * self.weight


class CrossAssetTransformerEncoder(nn.Module):
    def __init__(self, embed_dim: int, num_heads: int, num_layers: int, d_out: int, dim_feedforward: int | None = None):
        super().__init__()
        dim_feedforward = dim_feedforward or 4 * embed_dim
        layer = nn.TransformerEncoderLayer(
            d_model=embed_dim, nhead=num_heads, dim_feedforward=dim_feedforward,
            activation="gelu", batch_first=True, dropout=0.1, norm_first=True,
        )
        layer.norm1 = _RMSNorm(embed_dim)
        layer.norm2 = _RMSNorm(embed_dim)
        self.transformer_encoder = nn.TransformerEncoder(layer, num_layers=num_layers, enable_nested_tensor=False)
        self.out_layer = nn.Sequential(
            nn.Linear(embed_dim, embed_dim * 4), nn.GELU(), nn.Linear(embed_dim * 4, d_out),
        )

    def forward(self, s):
        if s.dim() == 2:
            s = s.unsqueeze(0)
        r = self.transformer_encoder(s)
        if r.shape[0] == 1:
            r = r.squeeze(0)
        return self.out_layer(r)


class SpatialEncoder(nn.Module):
    def __init__(self, n_feature: int, gru_hidden: int, heads: int, layers: int, d_out: int):
        super().__init__()
        self.temporal_extractor = FeatureExtractor(n_feature, gru_hidden)
        self.cross_asset_transformer = CrossAssetTransformerEncoder(gru_hidden, heads, layers, d_out)

    def forward(self, x):
        return self.cross_asset_transformer(self.temporal_extractor(x))


# ---------------------------------------------------------------------------
# Vector quantiser (module/quantise.py), distance='l2', anchor='probrandom'
# ---------------------------------------------------------------------------
class VectorQuantiser(nn.Module):
    def __init__(self, num_embed: int, embed_dim: int, beta: float, contras_loss: bool = True,
                 first_batch: bool = False, decay: float = 0.99, tau: float = 0.07):
        super().__init__()
        self.num_embed = num_embed
        self.embed_dim = embed_dim
        self.beta = beta
        self.contras_loss = contras_loss
        self.first_batch = first_batch
        self.decay = decay          # 官方硬编码 0.99 (配置 decay 未传入)
        self.tau = tau              # 官方硬编码 0.07
        self.init = False
        self.embedding = nn.Embedding(num_embed, embed_dim)
        self.embedding.weight.data.uniform_(-1.0 / num_embed, 1.0 / num_embed)
        self.register_buffer("embed_prob", torch.zeros(num_embed))

    def forward(self, h):
        w = self.embedding.weight
        hd = h.detach()
        d = -torch.sum(hd ** 2, dim=1, keepdim=True) - torch.sum(w ** 2, dim=1) + 2 * hd @ w.t()
        _, indices = d.sort(dim=1)
        idx = indices[:, -1]
        enc = torch.zeros(idx.shape[0], self.num_embed, device=h.device)
        enc.scatter_(1, idx.unsqueeze(1), 1)
        zq = enc @ w
        loss = self.beta * torch.mean((zq.detach() - h) ** 2) + torch.mean((zq - hd) ** 2)
        z_out = h + (zq - h).detach()
        avg_probs = enc.mean(dim=0)
        perplexity = torch.exp(-torch.sum(avg_probs * torch.log(avg_probs + 1e-10)))
        if self.training:
            self.embed_prob.mul_(self.decay).add_(avg_probs, alpha=1 - self.decay)
            if not self.init:
                norm_distance = F.softmax(d.t(), dim=1)
                prob = torch.multinomial(norm_distance, num_samples=1).view(-1)
                random_feat = hd[prob]
                decay = torch.exp(-(self.embed_prob * self.num_embed * 10) / (1 - self.decay) - 1e-3)
                decay = decay.unsqueeze(1).repeat(1, self.embed_dim)
                self.embedding.weight.data = self.embedding.weight.data * (1 - decay) + random_feat * decay
                if self.first_batch:
                    self.init = True
            if self.contras_loss:
                sd, _ = d.sort(dim=0)
                n = sd.size(0)
                dis_pos = sd[-max(1, int(n / self.num_embed)):, :].mean(dim=0, keepdim=True)
                dis_neg = sd[: int(n * 1 / 2), :]
                dis = torch.cat([dis_pos, dis_neg], dim=0).t() / self.tau
                loss = loss + F.cross_entropy(dis, torch.zeros((dis.size(0),), dtype=torch.long, device=dis.device))
        return z_out, loss, (perplexity, enc, idx)


# ---------------------------------------------------------------------------
# Stage-1 decoder / predictor (module/layers/decoder.py)
# ---------------------------------------------------------------------------
class PixelShuffle1D(nn.Module):
    def __init__(self, r: int):
        super().__init__()
        self.r = r

    def forward(self, x):
        n, cr, t = x.shape
        c = cr // self.r
        return x.view(n, c, self.r, t).permute(0, 1, 3, 2).reshape(n, c, t * self.r)


class FiLM1D(nn.Module):
    def __init__(self, cond_dim: int, n_channels: int):
        super().__init__()
        h = max(32, cond_dim * 2)
        self.to_gb = nn.Sequential(nn.Linear(cond_dim, h), nn.GELU(), nn.Linear(h, n_channels * 2))

    def forward(self, x, cond):
        gamma, beta = self.to_gb(cond).chunk(2, dim=-1)
        return x * (1 + gamma.unsqueeze(-1)) + beta.unsqueeze(-1)


class ReconstructionDecoder(nn.Module):
    def __init__(self, latent_dim: int, prior_dim: int, output_T: int, output_C: int,
                 hidden_channels: int = 128, initial_T: int = 5):
        super().__init__()
        ratio = output_T / initial_T
        if not (ratio.is_integer() and math.log2(ratio).is_integer()):
            raise ValueError("initial_T * 2^k must equal output_T")
        self.K = int(math.log2(ratio))
        self.H, self.T0 = hidden_channels, initial_T
        self.fc_in = nn.Sequential(nn.Linear(latent_dim, hidden_channels * initial_T), nn.GELU())
        self.conv_expand_layers = nn.ModuleList()
        self.shuffle_layers = nn.ModuleList()
        self.conv_rest_layers = nn.ModuleList()
        self.film_layers = nn.ModuleList()
        self.skip_layers = nn.ModuleList()
        for _ in range(self.K):
            self.conv_expand_layers.append(nn.Conv1d(hidden_channels, hidden_channels * 2, 3, padding=1))
            self.shuffle_layers.append(PixelShuffle1D(2))
            self.conv_rest_layers.append(nn.Conv1d(hidden_channels, hidden_channels, 3, padding=1))
            self.film_layers.append(FiLM1D(prior_dim, hidden_channels))
            self.skip_layers.append(nn.ConvTranspose1d(hidden_channels, hidden_channels, 4, stride=2, padding=1))
        self.conv_out = nn.Conv1d(hidden_channels, output_C, 1)

    def forward(self, zq, prior):
        x = self.fc_in(zq).view(zq.size(0), self.H, self.T0)
        for k in range(self.K):          # norm_type='none' → Identity
            res = x
            x = F.gelu(self.conv_expand_layers[k](x))
            x = self.shuffle_layers[k](x)
            x = F.gelu(self.conv_rest_layers[k](x))
            x = self.film_layers[k](x, prior)
            x = x + self.skip_layers[k](res)
        return self.conv_out(x).permute(0, 2, 1)


class SequencePredictorGRU(nn.Module):
    def __init__(self, latent_dim: int, prior_dim: int, hidden_dim: int, output_seq_len: int = 10,
                 num_gru_layers: int = 1, dropout: float = 0.1):
        super().__init__()
        self.output_seq_len, self.hidden_dim, self.num_gru_layers = output_seq_len, hidden_dim, num_gru_layers
        self.init_mlp = nn.Sequential(
            nn.Linear(latent_dim + prior_dim, hidden_dim * 2), nn.LayerNorm(hidden_dim * 2), nn.GELU(),
            nn.Dropout(dropout), nn.Linear(hidden_dim * 2, hidden_dim * num_gru_layers), nn.Tanh(),
        )
        self.gru = nn.GRU(1, hidden_dim, num_layers=num_gru_layers,
                          dropout=dropout if num_gru_layers > 1 else 0.0, batch_first=True)
        self.output_mlp = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2), nn.LayerNorm(hidden_dim // 2), nn.GELU(),
            nn.Dropout(dropout), nn.Linear(hidden_dim // 2, 1),
        )
        self.start_token = nn.Parameter(torch.randn(1, 1, 1) * 0.1)

    def forward(self, zq, prior):
        n = zq.shape[0]
        h = self.init_mlp(torch.cat((zq, prior), dim=1))
        h = h.view(n, self.num_gru_layers, self.hidden_dim).transpose(0, 1).contiguous()
        cur = self.start_token.expand(n, 1, 1)
        outs = []
        for _ in range(self.output_seq_len):
            g, h = self.gru(cur, h)
            o = self.output_mlp(g.squeeze(1))
            outs.append(o)
            cur = o.unsqueeze(1)
        return torch.stack(outs, dim=1).squeeze(-1)


def _masked_mse(pred, label):
    mask = ~torch.isnan(label)
    return F.mse_loss(pred[mask], label[mask])


class Stage1VQVAE(nn.Module):
    """module/autoencoder.py VQVAE."""

    def __init__(self, n_feature: int, n_prior: int, seq_len: int = 20, hidden: int = 128, num_embed: int = 512,
                 enc_heads: int = 2, enc_layers: int = 1, commit_weight: float = 0.25, initial_T: int = 5,
                 hidden_channels: int = 128, pred_len: int = 10, pred_weight: float = 1e-4, dropout: float = 0.1):
        super().__init__()
        self.pred_weight = pred_weight
        self.spatial_encoder = SpatialEncoder(n_feature, hidden, enc_heads, enc_layers, hidden)
        self.quantizer = VectorQuantiser(num_embed, hidden, commit_weight)
        self.decoder = ReconstructionDecoder(hidden, n_prior, seq_len, n_feature, hidden_channels, initial_T)
        self.revin = RevIN(n_feature)
        self.predictor = SequencePredictorGRU(hidden, n_prior, hidden, pred_len, 1, dropout)
        self.layer_norm = nn.LayerNorm(n_prior)

    def forward(self, feature, prior, future_returns):
        p = self.layer_norm(prior)
        fn = self.revin(feature, "norm")
        h = self.spatial_encoder(fn)
        zq, vq_loss, (perp, _, idx) = self.quantizer(h)
        rec = self.revin(self.decoder(zq, p), "denorm")
        recon_loss = _masked_mse(rec, feature)
        pred_loss = _masked_mse(self.predictor(zq, p), future_returns)
        total = recon_loss + vq_loss + self.pred_weight * pred_loss
        return {"total": total, "recon": recon_loss, "vq": vq_loss, "pred": pred_loss, "perplexity": perp, "codes": idx}


# ---------------------------------------------------------------------------
# Stage-2 modules (module/layers/src/DLinear.py, encoding.py, temporal.py, moe.py, fusion.py, bidirectional.py)
# ---------------------------------------------------------------------------
class DLinear(nn.Module):
    def __init__(self, seq_len: int, pred_len: int, kernel_size: int):
        super().__init__()
        self.kernel_size = kernel_size
        self.avg = nn.AvgPool1d(kernel_size=kernel_size, stride=1, padding=0)
        self.Linear_Seasonal = nn.Linear(seq_len, pred_len)
        self.Linear_Trend = nn.Linear(seq_len, pred_len)
        self.Linear_Seasonal.weight = nn.Parameter((1 / seq_len) * torch.ones([pred_len, seq_len]))
        self.Linear_Trend.weight = nn.Parameter((1 / seq_len) * torch.ones([pred_len, seq_len]))

    def forward(self, x):
        pad = (self.kernel_size - 1) // 2
        xp = torch.cat([x[:, 0:1, :].repeat(1, pad, 1), x, x[:, -1:, :].repeat(1, pad, 1)], dim=1)
        trend = self.avg(xp.permute(0, 2, 1)).permute(0, 2, 1)
        seasonal = x - trend
        out = self.Linear_Seasonal(seasonal.permute(0, 2, 1)) + self.Linear_Trend(trend.permute(0, 2, 1))
        return out.permute(0, 2, 1)


class RotaryPE(nn.Module):
    def __init__(self, d_model: int):
        super().__init__()
        self.register_buffer("freqs", 1.0 / (10000 ** (torch.arange(0, d_model, 2).float() / d_model)))

    def apply_rotary(self, x, seq_len):
        pos = torch.arange(seq_len, device=x.device).float()
        ang = pos.unsqueeze(1) * self.freqs.to(x.device).unsqueeze(0)
        xr, xi = x[..., 0::2], x[..., 1::2]
        c, s = torch.cos(ang).unsqueeze(0), torch.sin(ang).unsqueeze(0)
        out = torch.zeros_like(x)
        out[..., 0::2] = xr * c - xi * s
        out[..., 1::2] = xr * s + xi * c
        return out


class RotaryTransformerEncoderLayer(nn.Module):
    """官方层默认 norm_first=False (post-norm), activation='relu'。"""

    def __init__(self, d_model: int, nhead: int, dim_feedforward: int, dropout: float, rotary_pe: RotaryPE):
        super().__init__()
        self.d_model, self.num_heads = d_model, nhead
        self.head_dim = d_model // nhead
        self.scale = self.head_dim ** -0.5
        self.rotary_pe = rotary_pe
        self.q_proj = nn.Linear(d_model, d_model)
        self.k_proj = nn.Linear(d_model, d_model)
        self.v_proj = nn.Linear(d_model, d_model)
        self.out_proj = nn.Linear(d_model, d_model)
        self.attn_dropout = nn.Dropout(dropout)
        self.dropout1 = nn.Dropout(dropout)
        self.dropout2 = nn.Dropout(dropout)
        self.dropout_ff = nn.Dropout(dropout)
        self.linear1 = nn.Linear(d_model, dim_feedforward)
        self.linear2 = nn.Linear(dim_feedforward, d_model)
        self.norm1 = nn.LayerNorm(d_model, eps=1e-5)
        self.norm2 = nn.LayerNorm(d_model, eps=1e-5)

    def _rope(self, t, n):
        b, h, _, hd = t.shape
        t = t.transpose(1, 2).contiguous().view(b, n, self.d_model)
        t = self.rotary_pe.apply_rotary(t, n)
        return t.view(b, n, h, hd).transpose(1, 2)

    def _attn(self, x):
        b, n, _ = x.shape
        q = self.q_proj(x).view(b, n, self.num_heads, self.head_dim).transpose(1, 2)
        k = self.k_proj(x).view(b, n, self.num_heads, self.head_dim).transpose(1, 2)
        v = self.v_proj(x).view(b, n, self.num_heads, self.head_dim).transpose(1, 2)
        q, k = self._rope(q, n), self._rope(k, n)
        w = self.attn_dropout(torch.softmax((q * self.scale) @ k.transpose(-2, -1), dim=-1))
        o = (w @ v).transpose(1, 2).contiguous().view(b, n, self.d_model)
        return self.dropout1(self.out_proj(o))

    def forward(self, src):
        src = self.norm1(src + self._attn(src))
        ff = self.dropout2(self.linear2(self.dropout_ff(F.relu(self.linear1(src)))))
        return self.norm2(src + ff)


class TemporalTransformerEncoder(nn.Module):
    def __init__(self, d_model: int, heads: int, ffn: int, dropout: float, layers: int, zq_dim: int):
        super().__init__()
        self.rotary_pe = RotaryPE(d_model)
        layer = RotaryTransformerEncoderLayer(d_model, heads, ffn, dropout, self.rotary_pe)
        self.layers = nn.ModuleList([copy.deepcopy(layer) for _ in range(layers)])
        self.z_q_proj = nn.Linear(zq_dim, d_model)

    def forward(self, x, zq):
        x = torch.cat((self.z_q_proj(zq).to(x.dtype).unsqueeze(1), x), dim=1)
        for layer in self.layers:
            x = layer(x)
        return x[:, 0]


class FactorGatedMoE(nn.Module):
    """moe.py FactorGatedMoE; SparseDispatcher 换成稠密加权和 (数值/梯度等价)。"""

    def __init__(self, gate_input_size: int, expert_input_size: int, hidden_size: int, num_experts: int, k: int):
        super().__init__()
        self.num_experts, self.k = num_experts, k
        self.experts = nn.ModuleList([
            nn.Sequential(nn.Linear(expert_input_size, expert_input_size), nn.GELU(),
                          nn.Linear(expert_input_size, hidden_size))
            for _ in range(num_experts)
        ])
        self.W_h = nn.Parameter(torch.eye(num_experts))
        self.gate = nn.Sequential(nn.Linear(gate_input_size, hidden_size), nn.GELU(), nn.Linear(hidden_size, num_experts))
        self.noise = nn.Sequential(nn.Linear(gate_input_size, hidden_size), nn.GELU(), nn.Linear(hidden_size, num_experts))
        self.register_buffer("mean", torch.tensor([0.0]))
        self.register_buffer("std", torch.tensor([1.0]))

    @staticmethod
    def cv_squared(x):
        if x.shape[0] == 1:
            return torch.tensor([0], device=x.device, dtype=x.dtype)
        x = x.float()
        return x.var() / (x.mean() ** 2 + 1e-10)

    def _prob_in_top_k(self, clean, noisy, noise_std, noisy_top_values):
        batch, m = clean.size(0), noisy_top_values.size(1)
        flat = noisy_top_values.flatten()
        pos_in = torch.arange(batch, device=clean.device) * m + self.k
        thr_in = torch.unsqueeze(torch.gather(flat, 0, pos_in), 1)
        is_in = torch.gt(noisy, thr_in)
        thr_out = torch.unsqueeze(torch.gather(flat, 0, pos_in - 1), 1)
        normal = Normal(self.mean, self.std)
        return torch.where(is_in, normal.cdf((clean - thr_in) / noise_std), normal.cdf((clean - thr_out) / noise_std))

    def forward(self, x, z):
        clean = self.gate(z)
        train = self.training
        if train:
            noise_std = F.softplus(self.noise(z)) + 1e-2
            noisy = clean + torch.randn_like(clean) * noise_std
            logits = noisy @ self.W_h
        else:
            logits = clean
        logits = torch.softmax(logits, dim=1)
        top_logits, top_idx = logits.topk(min(self.k + 1, self.num_experts), dim=1)
        top_k_gates = top_logits[:, : self.k] / (top_logits[:, : self.k].sum(1, keepdim=True) + 1e-6)
        gates = torch.zeros_like(logits).scatter(1, top_idx[:, : self.k], top_k_gates)
        if train and self.k < self.num_experts:
            load = self._prob_in_top_k(clean, noisy, noise_std, top_logits).sum(0)
        else:
            load = (gates > 0).sum(0)
        aux = self.cv_squared(gates.sum(0)) + self.cv_squared(load)
        y = sum(gates[:, e:e + 1] * self.experts[e](x) for e in range(self.num_experts))
        return y, aux


class _GEGLU(nn.Module):
    def __init__(self, dim_in: int, dim_out: int):
        super().__init__()
        self.proj = nn.Linear(dim_in, dim_out * 2)

    def forward(self, x):
        a, b = self.proj(x).chunk(2, dim=-1)
        return a * F.gelu(b)


class _ResBlock(nn.Module):
    def __init__(self, dim: int, hidden: int, drop: float):
        super().__init__()
        self.norm = nn.LayerNorm(dim)
        self.ff = _GEGLU(dim, hidden)
        self.proj = nn.Linear(hidden, dim)
        self.drop = nn.Dropout(drop)

    def forward(self, x):
        return x + self.drop(self.proj(self.ff(self.norm(x))))


class FeatureCompressor(nn.Module):
    """SPEC.4.26 阶段零 (本项目新增, 非官方代码): 逐 (股票, 日) 把 F 个因子压成 d 维 (ABCM ResNet 前端思路)。
    Linear(F→hidden) → n_blocks 个门控残差块 (同 HyperFusion 内的 _ResBlock) → LayerNorm → Linear(hidden→d)。
    mode='sup': z → n_target 个周期标签的截面秩; mode='ae': 由 z 重建完整输入。训练时随机遮 mask_rate 的输入因子 (两种目标通用)。"""

    def __init__(self, n_feature: int, d_out: int = 64, hidden: int = 256, n_blocks: int = 2, drop: float = 0.1,
                 mode: str = "sup", n_target: int = 4, mask_rate: float = 0.0):
        super().__init__()
        assert mode in ("sup", "ae"), mode
        self.mode, self.mask_rate = mode, mask_rate
        self.encoder = nn.Sequential(nn.Linear(n_feature, hidden),
                                     *[_ResBlock(hidden, hidden * 2, drop) for _ in range(n_blocks)],
                                     nn.LayerNorm(hidden), nn.Linear(hidden, d_out))
        self.head = (nn.Linear(d_out, n_target) if mode == "sup" else
                     nn.Sequential(nn.Linear(d_out, hidden), nn.GELU(), nn.Linear(hidden, n_feature)))

    def encode(self, x):
        return self.encoder(x)

    def forward(self, x):
        xin = x
        if self.training and self.mask_rate > 0:
            xin = x * (torch.rand_like(x) >= self.mask_rate).to(x.dtype)
        z = self.encoder(xin)
        return z, self.head(z)


class HyperFusion(nn.Module):
    def __init__(self, d_h: int, d_z: int, k_prior: int, k_latent: int, drop: float, num_experts: int,
                 moe_k: int, hidden_size: int):
        super().__init__()
        self.input_proj = nn.Sequential(nn.Linear(d_h + d_z, d_h), _ResBlock(d_h, d_h * 2, drop), nn.Linear(d_h, d_h))
        self.norm_h = nn.LayerNorm(d_h)
        self.norm_z = nn.LayerNorm(d_z)
        self.moe = FactorGatedMoE(d_z, d_h, hidden_size, num_experts, moe_k)
        self.base_beta_prior_head = nn.Linear(d_h, k_prior)
        self.base_beta_latent_head = nn.Linear(d_h, k_latent)
        self.film_prior_head = nn.Linear(hidden_size, k_prior * 2)
        self.film_latent_head = nn.Linear(hidden_size, k_latent * 2)
        self.alpha_head = nn.Linear(hidden_size, 1)

    def forward(self, h, z):
        zn = self.norm_z(z)
        u = self.input_proj(torch.cat([self.norm_h(h), zn], dim=-1))
        m, moe_loss = self.moe(u, zn)
        gp, dp = self.film_prior_head(m).chunk(2, dim=-1)
        gl, dl = self.film_latent_head(m).chunk(2, dim=-1)
        beta_p = gp * self.base_beta_prior_head(h) + dp
        beta_l = gl * self.base_beta_latent_head(h) + dl
        alpha = self.alpha_head(m).squeeze(-1)
        reg = torch.norm(beta_p, p=2) + torch.norm(beta_l, p=2)
        return alpha, beta_p, beta_l, moe_loss + reg


class Stage2Predictor(nn.Module):
    """trainer/train_ypred.py GenerateReturn (阶段一模块冻结 + LoadingGenerator + 收益预测)。"""

    def __init__(self, n_feature: int, n_prior: int, seq_len: int = 20, hidden: int = 128, num_embed: int = 512,
                 enc_heads: int = 2, enc_layers: int = 1, commit_weight: float = 0.25, d_model: int = 64,
                 t_heads: int = 2, t_ffn: int = 128, t_layers: int = 1, dropout: float = 0.1, kernel_size: int = 3,
                 pred_len: int = 20, n_expert: int = 2, top_k: int = 1, moe_hidden: int = 64,
                 aux_weight: float = 0.01, aux_imp: float = 3.0, use_prior: bool = True, feature_dropout: float = 0.0):
        super().__init__()
        self.aux_weight, self.aux_imp, self.use_prior = aux_weight, aux_imp, use_prior
        self.feature_dropout = feature_dropout   # SPEC.4.22: 训练时阶段二特征通道按 (样本, 特征) 整列随机置零, 20 日一致
        self.encoder = SpatialEncoder(n_feature, hidden, enc_heads, enc_layers, hidden)
        self.quantizer = VectorQuantiser(num_embed, hidden, commit_weight)
        self.revin = RevIN(n_feature)
        self.z_prior_norm = nn.LayerNorm(n_prior)
        self.dliner = DLinear(seq_len, pred_len, kernel_size)
        self.dim_projection = nn.Sequential(nn.Linear(n_feature, d_model), nn.GELU())
        self.temporal_transformer = TemporalTransformerEncoder(d_model, t_heads, t_ffn, dropout, t_layers, hidden)
        self.fusion = HyperFusion(d_model, hidden, n_prior, hidden, dropout, n_expert, top_k, moe_hidden)
        self.latent_value_head = nn.Sequential(nn.Linear(hidden, hidden), nn.LayerNorm(hidden), nn.GELU(),
                                               nn.Linear(hidden, hidden))

    def frozen_modules(self):
        return (self.encoder, self.quantizer, self.revin)

    def load_stage1(self, stage1_state: dict) -> None:
        def sub(prefix):
            return {k[len(prefix):]: v for k, v in stage1_state.items() if k.startswith(prefix)}
        self.encoder.load_state_dict(sub("spatial_encoder."), strict=True)
        self.quantizer.load_state_dict(sub("quantizer."), strict=True)
        self.revin.load_state_dict(sub("revin."), strict=True)
        for mod in self.frozen_modules():
            for p in mod.parameters():
                p.requires_grad = False

    def components(self, feature, prior):
        """预测的三项 (SPEC.4.13): α、先验项 Σβ_p·LN(f_p)、隐因子项 Σβ_l·f_l; 不用先验时先验项为 None。"""
        h = self.encoder(self.revin(feature, "norm"))
        zq, _, (_, _, idx) = self.quantizer(h)
        zq = zq.detach()
        xf = feature
        if self.training and self.feature_dropout > 0:
            keep = (torch.rand(feature.shape[0], 1, feature.shape[2], device=feature.device) >= self.feature_dropout)
            xf = feature * keep.to(feature.dtype) / (1.0 - self.feature_dropout)
        t = self.dim_projection(self.dliner(xf))
        h_temp = self.temporal_transformer(t, zq)
        alpha, beta_p, beta_l, loss_imp = self.fusion(h_temp, zq)
        pn = self.z_prior_norm(prior)
        f_l = self.latent_value_head(zq)
        latent = (beta_l * f_l).sum(dim=1)
        prior_part = (beta_p * pn).sum(dim=1) if self.use_prior else None
        c = self.aux_imp
        aux = c * torch.log1p(F.relu(loss_imp) / c)
        return alpha, prior_part, latent, aux.reshape(()), idx

    def forward(self, feature, prior):
        alpha, prior_part, latent, aux, idx = self.components(feature, prior)
        y = alpha + prior_part + latent if self.use_prior else alpha + latent   # 加法顺序同原式, 逐位一致
        return y, aux, idx

    def loss(self, y_pred, label, aux):
        mse = F.mse_loss(y_pred.float(), label.float(), reduction="mean")   # RankLoss(alpha=0)
        return mse + self.aux_weight * aux, mse
