#!/usr/bin/env python3
"""FactorGCL r1 模型结构与损失函数 (SPEC v0.2.0 §3 / §4.1)。

职责边界 (construct/SKILL.md §4.8):
- 仅包含纯 PyTorch 模型定义、结合律超图卷积、安全掩码逆与掩码损失函数；
- 严禁包含文件 I/O、训练循环、matrix 装载或 quant_core 导入。

核心数学契约 (全部对齐 SPEC.md v0.2.0):
1. 历史分支 feature_hist 与未来分支 feature_fut 各自持有物理独立的 BatchNorm1d(6) 与 2 层 GRU (H=32)；
2. 先验/隐因子超图卷积均使用单层无偏置 HGNN，采用从右向左结合律乘法与零度安全掩码逆；
3. 未来残差严格遵循原文 p5 式 (10) (用户裁定 Audit-A2):
   e'_alpha = e'_s - phi_prior(e'_s, beta_t) - phi_hidden(e'_s - e'_p, beta_h)，
   且复用历史软超边 beta_h 时不做 detach()；
4. 推理接口 forward_infer(x_hist, beta_prior) 物理上不接受未来序列 x_fut。
"""

from __future__ import annotations

from dataclasses import dataclass

import torch
import torch.nn as nn
import torch.nn.functional as F


@dataclass(frozen=True)
class FactorGCLConfig:
    """FactorGCL 模型结构超参 (严格对齐 SPEC.3)。"""

    in_dim: int = 6
    hidden_dim: int = 32
    rnn_layers: int = 2
    num_hidden_factors: int = 32
    num_horizons: int = 4
    leaky_relu_slope: float = 0.01
    rnn_dropout: float = 0.0
    contrastive_tau: float = 0.1
    contrastive_gamma: float = 0.1


def hypergcn_conv(
    x: torch.Tensor,
    H: torch.Tensor,
    weight: torch.Tensor,
    slope: float = 0.01,
) -> torch.Tensor:
    """单层无偏置 HGNN 卷积 (从右向左结合律 + 零度安全掩码逆)。

    数学等价式:
        LeakyReLU(D_n^{-1/2} H D_e^{-1} H^T D_n^{-1/2} x W)

    Args:
        x: [N, C_in] 节点特征
        H: [N, K] 超图关联矩阵 (先验 0/1 或隐因子软暴露 (0, 1))
        weight: [C_in, C_out] 线性变换权重
        slope: LeakyReLU 负斜率

    Returns:
        [N, C_out] 聚合后节点表示 (零度节点严格输出 0)
    """
    if H.shape[1] == 0:
        return torch.zeros(
            (x.shape[0], weight.shape[1]), device=x.device, dtype=x.dtype
        )

    d_n = H.sum(dim=1)  # [N]
    d_e = H.sum(dim=0)  # [K]

    # 安全掩码逆: 严禁 (d + 1e-12)^-0.5 导致零度节点爆出 1e6;
    # 同时先将零度位置换为 1.0 再求幂, 保证反向传播导数亦温和有限
    zeros_n = torch.zeros_like(d_n)
    zeros_e = torch.zeros_like(d_e)
    safe_dn = torch.where(d_n > 0, d_n.clamp_min(1e-12), torch.ones_like(d_n))
    safe_de = torch.where(d_e > 0, d_e.clamp_min(1e-12), torch.ones_like(d_e))
    inv_sqrt_dn = torch.where(d_n > 0, safe_dn.pow(-0.5), zeros_n)
    inv_de = torch.where(d_e > 0, safe_de.pow(-1.0), zeros_e)

    # 强制从右向左结合律: O(N * K * H), 避免构造 N x N 稠密矩阵
    xw = x @ weight                              # [N, C_out]
    t1 = xw * inv_sqrt_dn.unsqueeze(-1)          # [N, C_out]
    t2 = H.transpose(0, 1) @ t1                  # [K, C_out]
    t3 = t2 * inv_de.unsqueeze(-1)               # [K, C_out]
    t4 = H @ t3                                  # [N, C_out]
    out = t4 * inv_sqrt_dn.unsqueeze(-1)         # [N, C_out]
    return F.leaky_relu(out, negative_slope=slope)


class TemporalFeatureExtractor(nn.Module):
    """带独立输入通道 BatchNorm1d(6) 的多层 GRU 时序特征提取器。"""

    def __init__(
        self,
        in_dim: int = 6,
        hidden_dim: int = 32,
        rnn_layers: int = 2,
        rnn_dropout: float = 0.0,
    ) -> None:
        super().__init__()
        self.bn = nn.BatchNorm1d(in_dim)
        self.gru = nn.GRU(
            input_size=in_dim,
            hidden_size=hidden_dim,
            num_layers=rnn_layers,
            batch_first=True,
            dropout=rnn_dropout if rnn_layers > 1 else 0.0,
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """x: [N, T, F] -> [N, H] (取末时间步隐状态)。"""
        # BatchNorm1d 期望 [N, F, T]
        x_bn = self.bn(x.transpose(1, 2)).transpose(1, 2)
        out, _ = self.gru(x_bn)
        return out[:, -1, :]


class FactorGCL(nn.Module):
    """FactorGCL 级联残差超图网络 (SPEC v0.2.0 §4.1)。"""

    def __init__(self, cfg: FactorGCLConfig | None = None) -> None:
        super().__init__()
        self.cfg = cfg or FactorGCLConfig()
        h = self.cfg.hidden_dim
        m = self.cfg.num_hidden_factors
        l_out = self.cfg.num_horizons
        slope = self.cfg.leaky_relu_slope

        # 历史与未来特征提取器完全物理独立 (含独立 BatchNorm1d 统计量)
        self.feat_hist = TemporalFeatureExtractor(
            in_dim=self.cfg.in_dim,
            hidden_dim=h,
            rnn_layers=self.cfg.rnn_layers,
            rnn_dropout=self.cfg.rnn_dropout,
        )
        self.feat_fut = TemporalFeatureExtractor(
            in_dim=self.cfg.in_dim,
            hidden_dim=h,
            rnn_layers=self.cfg.rnn_layers,
            rnn_dropout=self.cfg.rnn_dropout,
        )

        # 先验与隐因子超图卷积共享权重 (历史与未来分支共享)
        self.w_prior = nn.Parameter(torch.empty(h, h))
        self.prototypes = nn.Parameter(torch.empty(m, h))
        self.w_hidden = nn.Parameter(torch.empty(h, h))

        # 个股 Alpha 模块 (历史分支式 7)
        self.alpha_fc = nn.Linear(h, h, bias=True)

        # 多周期联合预测头 (式 8: e_p w_o1 + e_h w_o2 + e_alpha w_o3 + b_o)
        self.head_prior = nn.Linear(h, l_out, bias=False)
        self.head_hidden = nn.Linear(h, l_out, bias=False)
        self.head_alpha = nn.Linear(h, l_out, bias=True)

        # 共享 2 层对比学习投影头 (末层无激活)
        self.proj_head = nn.Sequential(
            nn.Linear(h, h, bias=True),
            nn.LeakyReLU(negative_slope=slope),
            nn.Linear(h, h, bias=True),
        )

        self._init_parameters()

    def _init_parameters(self) -> None:
        """按 SPEC.3 prototype_init=xavier_uniform 初始化参数。"""
        nn.init.xavier_uniform_(self.w_prior)
        nn.init.xavier_uniform_(self.prototypes)
        nn.init.xavier_uniform_(self.w_hidden)

        for mod in (
            self.alpha_fc,
            self.head_prior,
            self.head_hidden,
            self.head_alpha,
            self.proj_head[0],
            self.proj_head[2],
        ):
            nn.init.xavier_uniform_(mod.weight)
            if mod.bias is not None:
                nn.init.zeros_(mod.bias)

        for ext in (self.feat_hist, self.feat_fut):
            for name, param in ext.gru.named_parameters():
                if "weight" in name:
                    nn.init.xavier_uniform_(param)
                elif "bias" in name:
                    nn.init.zeros_(param)

    def _forward_history(
        self, x_hist: torch.Tensor, beta_prior: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """仅运行历史分支，返回 (y_hat [N, 4], e_alpha [N, H], beta_h [N, M])。"""
        slope = self.cfg.leaky_relu_slope
        e_s = self.feat_hist(x_hist)                                 # [N, H]
        e_p = hypergcn_conv(e_s, beta_prior, self.w_prior, slope)    # [N, H]
        e_r = e_s - e_p                                              # [N, H]
        beta_h = torch.sigmoid(e_r @ self.prototypes.transpose(0, 1))  # [N, M]
        e_h = hypergcn_conv(e_r, beta_h, self.w_hidden, slope)       # [N, H]
        e_alpha = F.leaky_relu(
            self.alpha_fc(e_s - e_p - e_h), negative_slope=slope
        )                                                            # [N, H]
        y_hat = (
            self.head_prior(e_p)
            + self.head_hidden(e_h)
            + self.head_alpha(e_alpha)
        )                                                            # [N, 4]
        return y_hat, e_alpha, beta_h

    def forward_infer(
        self, x_hist: torch.Tensor, beta_prior: torch.Tensor
    ) -> torch.Tensor:
        """验证与测试专用推理入口 — 物理上不接受未来序列 x_fut。"""
        y_hat, _, _ = self._forward_history(x_hist, beta_prior)
        return y_hat

    def forward_train(
        self,
        x_hist: torch.Tensor,
        beta_prior: torch.Tensor,
        x_fut: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """训练专用前向 (含未来 20 日对比分支，严格遵循原文式 10)。

        Returns:
            y_hat: [N, 4] 四周期预测
            z_hist: [N, H] 历史 Alpha 投影嵌入 p(e_alpha)
            z_fut: [N, H] 未来二重线性残差投影嵌入 p(e'_alpha)
        """
        slope = self.cfg.leaky_relu_slope
        y_hat, e_alpha, beta_h = self._forward_history(x_hist, beta_prior)

        # 未来分支: 独立 feat_fut + 共享 phi_prior / phi_hidden + 复用 beta_prior / beta_h (不 detach!)
        e_s_f = self.feat_fut(x_fut)
        e_p_f = hypergcn_conv(e_s_f, beta_prior, self.w_prior, slope)
        e_r_f = e_s_f - e_p_f
        e_h_f = hypergcn_conv(e_r_f, beta_h, self.w_hidden, slope)
        # 严格遵循原文 p5 式 (10) (Audit-A2): 线性二重残差, 不经 alpha_fc + LeakyReLU
        e_alpha_f = e_s_f - e_p_f - e_h_f

        z_hist = self.proj_head(e_alpha)
        z_fut = self.proj_head(e_alpha_f)
        return y_hat, z_hist, z_fut

    def forward(
        self, x_hist: torch.Tensor, beta_prior: torch.Tensor
    ) -> torch.Tensor:
        """默认 forward 等价于安全推理接口 forward_infer。"""
        return self.forward_infer(x_hist, beta_prior)


def masked_mse_loss(
    y_hat: torch.Tensor, y_true: torch.Tensor, y_mask: torch.Tensor
) -> torch.Tensor:
    """元素级 masked MSE (y_mask 为 bool 或 0/1 float, 缺失位置不参与梯度)。"""
    mask_f = y_mask.to(dtype=y_hat.dtype)
    safe_true = torch.where(y_mask.bool(), y_true, torch.zeros_like(y_true))
    diff_sq = (y_hat - safe_true).pow(2) * mask_f
    denom = mask_f.sum().clamp_min(1e-12)
    return diff_sq.sum() / denom


def masked_infonce_loss(
    z_hist: torch.Tensor,
    z_fut: torch.Tensor,
    fut_valid: torch.Tensor,
    tau: float = 0.1,
) -> torch.Tensor:
    """未来窗有效子集上的单向 (历史 -> 未来) 全截面 InfoNCE 损失。"""
    valid_idx = torch.nonzero(fut_valid.bool(), as_tuple=False).squeeze(-1)
    n_valid = int(valid_idx.numel())
    if n_valid < 2:
        return z_hist.new_zeros(())
    q = F.normalize(z_hist.index_select(0, valid_idx), dim=-1, eps=1e-8)
    k = F.normalize(z_fut.index_select(0, valid_idx), dim=-1, eps=1e-8)
    logits = (q @ k.transpose(0, 1)) / tau
    targets = torch.arange(n_valid, device=z_hist.device, dtype=torch.long)
    return F.cross_entropy(logits, targets)


def compute_factorgcl_loss(
    y_hat: torch.Tensor,
    y_true: torch.Tensor,
    y_mask: torch.Tensor,
    z_hist: torch.Tensor,
    z_fut: torch.Tensor,
    fut_valid: torch.Tensor,
    tau: float = 0.1,
    gamma: float = 0.1,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """计算总损失 L = L_mse + gamma * L_CL, 返回 (total, mse, cl)。"""
    l_mse = masked_mse_loss(y_hat, y_true, y_mask)
    if gamma > 0.0:
        l_cl = masked_infonce_loss(z_hist, z_fut, fut_valid, tau=tau)
        total = l_mse + gamma * l_cl
    else:
        l_cl = y_hat.new_zeros(())
        total = l_mse
    return total, l_mse, l_cl
