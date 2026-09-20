#!/usr/bin/env python3
"""r7/r8/r9 三个新架构的模型定义 —— 逐行对齐 `tmp/DL/_models.py`。

本文件只放**网络结构**, 训练/数据/调度在 train_r7.py。三个类各对应一个新轮次:

| 轮次 | 类 | 源码 | 与现有 ResnetABCMModel 复现的关键差异 |
|---|---|---|---|
| r7 | `ASTGNNModel` | `_models.py:5012` + `:4979` | 无 ResNet / 无块图像 / 只出 alpha / 图层在隐空间且强自环 |
| r8 | `StyleNetNeo6_Conv` | `_models.py:6500` | FactorVAE 骨架 (λ/γ/StyleAttention), 两层头, 4 项损失 |
| r9 | `StyleNetNeo2` | `_models.py:5338` | 无 ResNet, 单层头, 单头缩放点积 γ, 3 项损失 |

★ **忠实照抄原则**: 源码里的已知瑕疵一律保留, 不"顺手修正"——
  1. 双向 GRU 取 `rnn_out[:, -1, :]`, 反向分支实际拿到的是「看完整段后的第 1 步」表征。
     正确取法在 Neo6 源码里写了但**被注释掉**, 说明作者知情且选择保留。
  2. 三个类的 `_init_weights()` 要么不存在 (StyleNet 全族), 要么**被注释掉** (ASTGNN),
     故一律走 PyTorch 默认初始化。这与我们 ResnetABCM 复现的「忠实 init (GRU 正交/
     头 xavier/conv kaiming)」**不适用于这三条线** —— 照搬会偏离源码。
     唯一例外是 ResNet 块内的 Conv1d, 源码里 kaiming 是活的。
  3. ASTGNN 算 MSE 时用 32 头的**裸均值**, 不重新截面标准化 (重标准化两行被明确注释),
     而 ResnetABCM 那行是活的。见 train_r7.py 的损失实现。
"""
from __future__ import annotations

import math

import torch
import torch.nn as nn
import torch.nn.functional as F

# ─────────────────────────────────────────────────────────────────────────────
# 共享组件
# ─────────────────────────────────────────────────────────────────────────────


class ResNet1DBlock(nn.Module):
    """`_models.py:5629 ResNet1DBlock_Unified` 的 use_conv3=False 分支。

    长度 5 → conv1(k3) → 3 → conv2(k3) → 1; shortcut k5: 5 → 1。
    无 BN、无 dropout, 主分支只有一次 ELU (conv2 后不激活)。
    与我们 ResnetABCM 复现里的 ResNet 结构一致 (SPEC: valid k3→k3 + shortcut k5)。
    """

    def __init__(self, in_channels: int, out1: int = 8, out2: int = 16,
                 kernel_size: int = 3):
        super().__init__()
        self.conv1 = nn.Conv1d(in_channels, out1, kernel_size=kernel_size,
                               padding=0, bias=False)
        self.conv2 = nn.Conv1d(out1, out2, kernel_size=kernel_size,
                               padding=0, bias=False)
        self.shortcut = nn.Conv1d(in_channels, out2, kernel_size=5,
                                  padding=0, bias=False)
        for m in self.modules():                      # ★ 源码里这段 kaiming 是活的
            if isinstance(m, nn.Conv1d):
                nn.init.kaiming_normal_(m.weight, mode="fan_out", nonlinearity="relu")

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = F.elu(self.conv1(x))
        out = self.conv2(out)
        out = out + self.shortcut(x)
        return out


class StyleAttention(nn.Module):
    """`_models.py:6019` —— Neo6 专用, 每个风格一套独立 w_k/w_v/query。

    余弦相似度 (有界 ±1) + 温度 0.1 的 softmax, **沿股票维**归一。
    query 初始化是 `randn(1,d) * 0.02` (小尺度), 旁边的 xavier 那行已注释。
    """

    def __init__(self, input_dim: int, hidden_dim: int, temperature: float = 0.1):
        super().__init__()
        self.w_k = nn.Linear(input_dim, hidden_dim, bias=False)
        self.w_v = nn.Linear(input_dim, hidden_dim, bias=False)
        self.query = nn.Parameter(torch.randn(1, hidden_dim) * 0.02)
        self.t = temperature

    def forward(self, h: torch.Tensor) -> torch.Tensor:
        k = self.w_k(h)
        v = self.w_v(h)
        sim = F.cosine_similarity(self.query, k, dim=-1)      # [N]
        adj = F.softmax(sim / self.t, dim=0)                  # [N] 沿股票维
        return adj @ v                                        # [d]


# ─────────────────────────────────────────────────────────────────────────────
# r7: ASTGNNModel
# ─────────────────────────────────────────────────────────────────────────────


class ASTGNNAdditiveGraphLayer(nn.Module):
    """`_models.py:4979`。

    ★ 类名里的 "Additive" 指的是 `I + A` 这个**自环加法**, 不是 Bahdanau 加性打分 ——
      邻接打分是点积 `M·Mᵀ`。
    ★ 与 ResnetABCM 的 `AsymmetricGraphAttention` 正相反: 那个显式 `fill_diagonal(0)`
      去自环, 这个额外加单位阵 → **强自环**。
    ★ `M·Mᵀ` 本身对称, ReLU 保持对称, 但 softmax 按行归一后**不再对称**。
    """

    def __init__(self, input_dim: int, num_risk_factors: int):
        super().__init__()
        # ★ num_risk_factors 不是 risk 头宽, 是**邻接投影的秩上限** (rank ≤ 它)。
        #   模型没有 risk 输出, 但改这个数会改变图结构 —— 不可因"没有 risk 头"就删掉。
        self.risk_proj = nn.Linear(input_dim, num_risk_factors)
        self.feature_proj = nn.Linear(input_dim, input_dim)
        # 源码此处 `self._init_weights()` 已注释 → 走 PyTorch 默认

    def forward(self, X: torch.Tensor) -> torch.Tensor:
        N, _ = X.shape
        M = self.risk_proj(X)                                  # [N, R]
        adj = torch.mm(M, M.transpose(0, 1))                   # [N, N]
        adj = F.relu(adj)
        attn = F.softmax(adj, dim=-1)
        eye = torch.eye(N, device=X.device, dtype=X.dtype)
        Z = eye + attn                                         # Z = I + softmax(ReLU(MMᵀ))
        return torch.mm(Z, self.feature_proj(X))               # ZXW


class ASTGNNModel(nn.Module):
    """`_models.py:5012`。GRU 直吃原始日频序列, 图层在 alpha_fc **之前**。

    weekly 实参 (`train_astgnn_week985_incremental.py:431-439`):
        input_dim=6, num_alpha_factors=32, num_risk_factors=32,
        rnn_hidden_dim=64, rnn_layers=2, bidirectional=True, dropout=0.1
    """

    def __init__(self, input_dim: int, num_alpha_factors: int = 32,
                 num_risk_factors: int = 32, rnn_hidden_dim: int = 64,
                 rnn_layers: int = 2, bidirectional: bool = True,
                 dropout: float = 0.1):
        super().__init__()
        self.num_alpha_factors = num_alpha_factors
        self.rnn_output_dim = rnn_hidden_dim * 2 if bidirectional else rnn_hidden_dim
        self.rnn = nn.GRU(
            input_size=input_dim, hidden_size=rnn_hidden_dim,
            num_layers=rnn_layers, batch_first=True,
            dropout=dropout if rnn_layers > 1 else 0,
            bidirectional=bidirectional,
        )
        self.astgnn_graph = ASTGNNAdditiveGraphLayer(
            input_dim=self.rnn_output_dim, num_risk_factors=num_risk_factors)
        self.alpha_fc = nn.Linear(self.rnn_output_dim, num_alpha_factors)
        # 源码 `self._init_weights()` 已注释 → PyTorch 默认

    def forward(self, x_seq: torch.Tensor) -> torch.Tensor:
        rnn_output, _ = self.rnn(x_seq)                        # [N, T, 128]
        rnn_last = rnn_output[:, -1, :]                        # ★ 双向取末步, 忠实照抄
        graph_out = self.astgnn_graph(rnn_last)
        alpha = self.alpha_fc(graph_out)                       # [N, 32]
        mean = alpha.mean(dim=0, keepdim=True)
        std = alpha.std(dim=0, keepdim=True)
        return (alpha - mean) / (std + 1e-5)                   # eps 1e-5, 非 1e-8


# ─────────────────────────────────────────────────────────────────────────────
# r9: StyleNetNeo2 (生产 checkpoint 的类; 弱因子真的进过树)
# ─────────────────────────────────────────────────────────────────────────────


class StyleNetNeo2(nn.Module):
    """`_models.py:5338`。纯 BiGRU 直吃 150 个日步, **无 ResNet**。

    weekly 实参 (infer 脚本 + 训练脚本残留 dict 双源直证):
        input_dim=6, num_alpha_factors=16, hidden_dim=64,
        num_factors=16, rnn_layers=2, bidirectional=True

    与 Neo6 的三处结构差异: ① 无 ResNet/块图像 ② f_alpha/f_beta 是**单层** Linear
    (Neo6 是两层 MLP+ELU, 参数量翻倍) ③ γ 用**单个共享缩放点积注意力**
    (Neo6 是 16 个独立余弦注意力)。
    """

    def __init__(self, input_dim: int, num_alpha_factors: int = 16,
                 hidden_dim: int = 64, num_factors: int = 16,
                 rnn_layers: int = 2, bidirectional: bool = True):
        super().__init__()
        self.num_factors = num_factors
        self.hidden_dim = hidden_dim
        self.num_alpha_factors = num_alpha_factors
        self.rnn = nn.GRU(
            input_size=input_dim, hidden_size=hidden_dim,
            num_layers=rnn_layers, batch_first=True,
            dropout=0.1 if rnn_layers > 1 else 0,
            bidirectional=bidirectional,
        )
        self.rnn_output_dim = hidden_dim * 2 if bidirectional else hidden_dim
        self.f_alpha = nn.Sequential(nn.Linear(self.rnn_output_dim, num_alpha_factors))
        self.f_beta = nn.Sequential(nn.Linear(self.rnn_output_dim, num_factors))
        self.f_lambda = nn.Sequential(nn.Linear(self.rnn_output_dim, num_factors))
        self.key_proj = nn.Linear(self.rnn_output_dim, hidden_dim)
        self.value_proj = nn.Linear(self.rnn_output_dim, hidden_dim)
        # ★ 单位尺度 randn, 无 ×0.02 缩放 (Neo6 的 StyleAttention 才缩放)
        self.style_queries = nn.Parameter(torch.randn(num_factors, hidden_dim))
        self.f_gamma = nn.Sequential(nn.Linear(hidden_dim, 1))

    def compute_style_returns(self, h: torch.Tensor, returns: torch.Tensor):
        """λ_k = Σ(ReLU(f_λ(h_i)) · r_i) / Σ(ReLU(f_λ(h_i)))"""
        weights = F.relu(self.f_lambda(h))
        returns_expanded = returns.expand(-1, self.num_factors)
        numerator = torch.sum(weights * returns_expanded, dim=0)
        denominator = torch.sum(weights, dim=0) + 1e-8
        return numerator / denominator, weights

    def predict_style_returns(self, h: torch.Tensor) -> torch.Tensor:
        keys = self.key_proj(h)
        values = self.value_proj(h)
        d_k = keys.size(-1)
        scores = torch.matmul(self.style_queries, keys.transpose(0, 1)) / math.sqrt(d_k)
        attn = F.softmax(scores, dim=-1)                      # [K, N] 沿股票维
        attended = torch.matmul(attn, values)                 # [K, d]
        return self.f_gamma(attended).squeeze(-1)             # [K]

    def forward(self, x: torch.Tensor, returns: torch.Tensor | None = None):
        N = x.size(0)
        rnn_out, _ = self.rnn(x)
        h = rnn_out[:, -1, :]
        alpha = self.f_alpha(h)
        beta = self.f_beta(h)

        alpha_factors = (alpha - alpha.mean(0, keepdim=True)) / (
            alpha.std(0, keepdim=True) + 1e-5)
        alpha_scalar = torch.mean(alpha_factors, dim=1, keepdim=True)   # 归一化后再取均值
        beta_factors = (beta - beta.mean(0, keepdim=True)) / (
            beta.std(0, keepdim=True) + 1e-5)
        all_factors = torch.cat([alpha_factors, beta_factors], dim=-1)  # [N,32] 裸暴露

        if self.training and returns is not None:
            lambda_values, _ = self.compute_style_returns(h, returns)
            gamma_values = self.predict_style_returns(h)
            # ★ style_component 用的是**未归一化的 beta**, 不是 beta_factors
            style_component = torch.sum(
                beta * lambda_values.unsqueeze(0).expand(N, -1), dim=1, keepdim=True)
            alpha_pred = alpha_scalar + style_component       # ★ 不再二次归一化
            return (alpha_pred,
                    lambda_values.unsqueeze(0),               # [1,K]
                    gamma_values.unsqueeze(0),                # [1,K]
                    all_factors)
        gamma_values = self.predict_style_returns(h)
        style_component = torch.sum(
            beta * gamma_values.unsqueeze(0).expand(N, -1), dim=1, keepdim=True)
        return alpha_scalar + style_component, all_factors


# ─────────────────────────────────────────────────────────────────────────────
# r8: StyleNetNeo6_Conv (最新代码; 产物从未进过树)
# ─────────────────────────────────────────────────────────────────────────────


class StyleNetNeo6Conv(nn.Module):
    """`_models.py:6500`。ResNet(周内 5 日) + BiGRU(周间 30 步) + FactorVAE 骨架。

    weekly 实参 (`train_stylenet_parallel_v2_2.py`):
        input_dim=6, num_alpha_factors=16, hidden_dim=64, num_factors=16,
        rnn_layers=2, bidirectional=True, resnet_out_channels=16, weekly_steps=5

    ★ 弱因子导出是**裸 alpha⊕beta** (不带 λ/γ 方向), 源码注释: "方向判断交给短周期树"。
      带符号的 `fvs` 只用于算 alpha_pred。Neo5 导的是带符号版, Neo6 改回裸的 —— 与 Neo2 一致。
    """

    def __init__(self, input_dim: int, num_alpha_factors: int = 16,
                 hidden_dim: int = 64, num_factors: int = 16,
                 rnn_layers: int = 2, bidirectional: bool = True,
                 resnet_out_channels: int = 16, weekly_steps: int = 5):
        super().__init__()
        self.num_alpha_factors = num_alpha_factors
        self.num_factors = num_factors
        self.weekly_steps = weekly_steps
        self.resnet_out_channels = resnet_out_channels
        self.resnet = nn.Sequential(
            ResNet1DBlock(input_dim, out1=8, out2=resnet_out_channels, kernel_size=3))
        self.rnn = nn.GRU(
            input_size=resnet_out_channels, hidden_size=hidden_dim,
            num_layers=rnn_layers, batch_first=True,
            dropout=0.1 if rnn_layers > 1 else 0,
            bidirectional=bidirectional,
        )
        self.rnn_output_dim = hidden_dim * 2 if bidirectional else hidden_dim
        half = self.rnn_output_dim // 2
        self.f_alpha = nn.Sequential(                          # ★ 两层 (Neo2 是单层)
            nn.Linear(self.rnn_output_dim, half), nn.ELU(),
            nn.Linear(half, num_alpha_factors))
        self.f_beta = nn.Sequential(
            nn.Linear(self.rnn_output_dim, half), nn.ELU(),
            nn.Linear(half, num_factors))
        self.f_lambda = nn.Sequential(nn.Linear(self.rnn_output_dim, num_factors))
        self.attention_layers = nn.ModuleList([                # ★ 每风格一套独立注意力
            StyleAttention(self.rnn_output_dim, hidden_dim) for _ in range(num_factors)])
        self.f_gamma = nn.Linear(hidden_dim, 1)                # 全风格共享

    def compute_style_returns(self, h: torch.Tensor, returns: torch.Tensor):
        weights = F.relu(self.f_lambda(h))
        returns_expanded = returns.reshape(-1, 1).expand(-1, self.num_factors)
        inner = (weights * returns_expanded) / (torch.sum(weights, dim=0) + 1e-8)
        return torch.sum(inner, dim=0), weights                # 与 Neo2 数学等价

    def predict_style_returns(self, h: torch.Tensor) -> torch.Tensor:
        outs = [self.f_gamma(layer(h)) for layer in self.attention_layers]
        return torch.cat(outs, dim=0).squeeze(-1)              # [K]

    def forward(self, x: torch.Tensor, returns: torch.Tensor | None = None):
        N, T, F_in = x.shape
        num_weeks = T // self.weekly_steps
        x_weekly = x.reshape(N * num_weeks, self.weekly_steps, F_in).transpose(1, 2)
        resnet_out = self.resnet(x_weekly).squeeze(-1)         # [N*num_weeks, 16]
        rnn_input = resnet_out.reshape(N, num_weeks, self.resnet_out_channels)
        rnn_out, _ = self.rnn(rnn_input)
        h = rnn_out[:, -1, :]

        alpha = self.f_alpha(h)                                # 原始 MLP 输出, 不单独归一
        beta = self.f_beta(h)
        gamma_values = self.predict_style_returns(h)

        if returns is not None:
            lambda_values, _ = self.compute_style_returns(h, returns)
            style_ret = lambda_values if self.training else gamma_values
        else:
            lambda_values = None
            style_ret = gamma_values

        beta_style = beta * style_ret.unsqueeze(0)
        fvs = torch.cat([alpha, beta_style], dim=1)            # 带符号, 只用于 mu
        fvs = (fvs - fvs.mean(0)) / (fvs.std(0) + 1e-5)

        raw_factors = torch.cat([alpha, beta], dim=1)          # ★ 裸暴露 → 导出给树
        all_factors = (raw_factors - raw_factors.mean(0)) / (raw_factors.std(0) + 1e-5)

        mu = torch.mean(fvs, dim=1, keepdim=True)
        mu = (mu - mu.mean(0)) / (mu.std(0) + 1e-5)

        if lambda_values is not None:
            return mu, lambda_values, gamma_values, all_factors
        return mu, all_factors


ARCHS = {
    "astgnn": ASTGNNModel,
    "stylenet_neo2": StyleNetNeo2,
    "stylenet_neo6": StyleNetNeo6Conv,
}
