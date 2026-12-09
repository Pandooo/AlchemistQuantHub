#!/usr/bin/env python3
"""FactorGCL r3 资产定价理论 (APT) 升级模型与损失函数。

严格基于资产定价理论 (APT / Barra 多因子残差分解 / IPCA 条件特征) 对原版 FactorGCL 进行四项结构化升级:
1. Block 1 精确先验行业正交投影: 用申万二级行业截面均值投影 e_p_proj = P_sw2(e_s) 生成严格行业正交残差
   e_r = e_s - e_p_proj, 杜绝可学习矩阵退化导致行业公共波动漏入隐因子与特质项; 同时保留可学习超图特征 e_p
   供先验收益头单独建模中期行业轮动。
2. APT 隐因子载荷正交化 (L_orth): 对 M 个隐含超边暴露 beta_h 的列间截面相关性施加非对角平方惩罚,
   强制隐因子张成相互正交的系统性风险子空间 (防止隐因子塌缩)。
3. 剔除 1 日微观噪声 + 三项 APT 分解解耦监督:
   - 预测目标聚焦 [5d, 10d, 20d] 三周期等权 (对齐月度/中频定价);
   - y_total = y_prior + y_hidden + y_alpha 拟合市场原始标准化收益;
   - y_alpha 额外接受申万二级行业内截面排序收益 (y_ind_rank) 的显式监督, 迫使 e_alpha 专注纯行业内选股 Alpha;
   - 推理接口 forward_infer_decomp 同时输出 (y_total, y_ex_prior, y_alpha) 三路打分用于严格归因对比。
4. 通道级特征随机置零 (feat_drop): 跨时间步整通道置零, 防止时序编码器死记单通道噪声。

职责边界: 仅含纯 PyTorch 模型与损失定义, 不含 I/O / 训练循环 / quant_core。
"""

from __future__ import annotations

from dataclasses import dataclass

import torch
import torch.nn as nn
import torch.nn.functional as F

from factor_r1 import hypergcn_conv, masked_infonce_loss, masked_mse_loss


@dataclass(frozen=True)
class FactorGCLAPTConfig:
    """FactorGCL-APT 模型结构与正则超参。"""

    in_dim: int = 6
    hidden_dim: int = 32
    rnn_layers: int = 2
    num_hidden_factors: int = 32
    num_horizons: int = 3           # [5d, 10d, 20d], 剔除 1d 微观噪声
    leaky_relu_slope: float = 0.01
    rnn_dropout: float = 0.0
    feat_drop: float = 0.10         # 通道级特征随机置零比例
    contrastive_tau: float = 0.1
    contrastive_gamma: float = 0.1
    orth_lambda: float = 0.10       # 隐因子载荷正交惩罚权重
    alpha_ind_lambda: float = 0.50  # 行业内特质 Alpha 监督权重
    use_input_bn: bool = True       # 6维原量价用 BN; 截面秩标准化多特征可选 LayerNorm


def exact_industry_projection(x: torch.Tensor, beta_prior: torch.Tensor) -> torch.Tensor:
    """精确申万二级行业截面均值投影: P_p x = B_p (B_p^T B_p)^{-1} B_p^T x (零度行严格为 0)。"""
    if beta_prior.shape[1] == 0:
        return torch.zeros_like(x)
    counts = beta_prior.sum(dim=0)                                   # [K]
    safe_counts = torch.where(counts > 0, counts.clamp_min(1.0), torch.ones_like(counts))
    ind_sum = beta_prior.transpose(0, 1) @ x                         # [K, H]
    ind_mean = ind_sum / safe_counts.unsqueeze(-1)                   # [K, H]
    ind_mean = torch.where(counts.unsqueeze(-1) > 0, ind_mean, torch.zeros_like(ind_mean))
    row_deg = beta_prior.sum(dim=1)                                  # [N]
    safe_r = torch.where(row_deg > 0, row_deg.clamp_min(1.0), torch.ones_like(row_deg))
    proj = (beta_prior @ ind_mean) / safe_r.unsqueeze(-1)            # [N, H]
    return torch.where(row_deg.unsqueeze(-1) > 0, proj, torch.zeros_like(proj))


def latent_orthogonality_loss(beta_h: torch.Tensor) -> torch.Tensor:
    """隐因子暴露矩阵 beta_h [N, M] 的列间截面去相关惩罚 (非对角相关系数平方均值)。"""
    n, m = beta_h.shape
    if n < 4 or m < 2:
        return beta_h.new_zeros(())
    centered = beta_h - beta_h.mean(dim=0, keepdim=True)
    std = (centered.pow(2).mean(dim=0, keepdim=True) + 1e-6).sqrt()
    normed = centered / std
    corr = (normed.transpose(0, 1) @ normed) / float(n)              # [M, M]
    off_diag = 1.0 - torch.eye(m, device=beta_h.device, dtype=beta_h.dtype)
    return (corr * off_diag).pow(2).sum() / float(m * (m - 1))


class APTTemporalEncoder(nn.Module):
    """支持通道级随机置零 + 独立归一化 (BN 或 LN) 的多层 GRU 时序特征提取器。"""

    def __init__(
        self,
        in_dim: int = 6,
        hidden_dim: int = 32,
        rnn_layers: int = 2,
        rnn_dropout: float = 0.0,
        feat_drop: float = 0.10,
        use_input_bn: bool = True,
    ) -> None:
        super().__init__()
        self.feat_drop = float(feat_drop)
        self.use_input_bn = bool(use_input_bn)
        if self.use_input_bn:
            self.bn = nn.BatchNorm1d(in_dim)
            self.ln = None
        else:
            self.bn = None
            self.ln = nn.LayerNorm(in_dim)
        self.gru = nn.GRU(
            input_size=in_dim,
            hidden_size=hidden_dim,
            num_layers=rnn_layers,
            batch_first=True,
            dropout=rnn_dropout if rnn_layers > 1 else 0.0,
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """x: [N, T, F] -> [N, H] (末时间步隐状态)。"""
        if self.training and self.feat_drop > 0.0:
            # 整通道跨时间步一致置零 (对齐 PRISM-VQ r5b 通道级正则)
            keep_p = 1.0 - self.feat_drop
            mask = (torch.rand((x.shape[0], 1, x.shape[2]), device=x.device, dtype=x.dtype) < keep_p).to(x.dtype)
            x = x * mask / keep_p
        if self.use_input_bn and self.bn is not None:
            x_norm = self.bn(x.transpose(1, 2)).transpose(1, 2)
        elif self.ln is not None:
            x_norm = self.ln(x)
        else:
            x_norm = x
        out, _ = self.gru(x_norm)
        return out[:, -1, :]


class FactorGCLAPT(nn.Module):
    """基于严谨 APT 分解与隐因子正交化的 FactorGCL v2。"""

    def __init__(self, cfg: FactorGCLAPTConfig | None = None) -> None:
        super().__init__()
        self.cfg = cfg or FactorGCLAPTConfig()
        h = self.cfg.hidden_dim
        m = self.cfg.num_hidden_factors
        l_out = self.cfg.num_horizons
        slope = self.cfg.leaky_relu_slope

        self.feat_hist = APTTemporalEncoder(
            in_dim=self.cfg.in_dim,
            hidden_dim=h,
            rnn_layers=self.cfg.rnn_layers,
            rnn_dropout=self.cfg.rnn_dropout,
            feat_drop=self.cfg.feat_drop,
            use_input_bn=self.cfg.use_input_bn,
        )
        self.feat_fut = APTTemporalEncoder(
            in_dim=self.cfg.in_dim,
            hidden_dim=h,
            rnn_layers=self.cfg.rnn_layers,
            rnn_dropout=self.cfg.rnn_dropout,
            feat_drop=0.0,  # 未来对比分支不做特征丢弃以保证正样本锚定稳定
            use_input_bn=self.cfg.use_input_bn,
        )

        self.w_prior = nn.Parameter(torch.empty(h, h))
        self.prototypes = nn.Parameter(torch.empty(m, h))
        self.w_hidden = nn.Parameter(torch.empty(h, h))

        self.alpha_fc = nn.Linear(h, h, bias=True)

        # 三项 APT 收益分解头
        self.head_prior = nn.Linear(h, l_out, bias=False)
        self.head_hidden = nn.Linear(h, l_out, bias=False)
        self.head_alpha = nn.Linear(h, l_out, bias=True)

        self.proj_head = nn.Sequential(
            nn.Linear(h, h, bias=True),
            nn.LeakyReLU(negative_slope=slope),
            nn.Linear(h, h, bias=True),
        )
        self._init_parameters()

    def _init_parameters(self) -> None:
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
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        """运行历史分支, 返回 (y_total, y_ex_prior, y_alpha, e_alpha, beta_h)。"""
        slope = self.cfg.leaky_relu_slope
        e_s = self.feat_hist(x_hist)                                         # [N, H]
        # 1) 精确先验行业正交剥离 (保证 e_r 严格与 SW2 行业正交)
        e_p_proj = exact_industry_projection(e_s, beta_prior)                # [N, H]
        e_r = e_s - e_p_proj                                                 # [N, H]
        # 同时保留可学习先验超图表示供 y_prior 预测头使用
        e_p = hypergcn_conv(e_s, beta_prior, self.w_prior, slope)            # [N, H]

        # 2) 隐含系统性风险因子 (受 L_orth 列间正交约束)
        beta_h = torch.sigmoid(e_r @ self.prototypes.transpose(0, 1))        # [N, M]
        e_h = hypergcn_conv(e_r, beta_h, self.w_hidden, slope)               # [N, H]

        # 3) 个股特质残差 Alpha (再次对行业正交投影以确保纯行业内特质性)
        e_alpha_raw = e_r - e_h
        e_alpha_orth = e_alpha_raw - exact_industry_projection(e_alpha_raw, beta_prior)
        e_alpha = F.leaky_relu(self.alpha_fc(e_alpha_orth), negative_slope=slope)

        y_prior = self.head_prior(e_p)                                       # [N, 3]
        y_hidden = self.head_hidden(e_h)                                     # [N, 3]
        y_alpha = self.head_alpha(e_alpha)                                   # [N, 3]
        y_ex_prior = y_hidden + y_alpha                                      # [N, 3]
        y_total = y_prior + y_ex_prior                                       # [N, 3]
        return y_total, y_ex_prior, y_alpha, e_alpha, beta_h

    def forward_infer_decomp(
        self, x_hist: torch.Tensor, beta_prior: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """安全推理入口: 返回 (y_total, y_ex_prior, y_alpha), 均不接触未来序列。"""
        y_total, y_ex_prior, y_alpha, _, _ = self._forward_history(x_hist, beta_prior)
        return y_total, y_ex_prior, y_alpha

    def forward_infer(self, x_hist: torch.Tensor, beta_prior: torch.Tensor) -> torch.Tensor:
        y_total, _, _ = self.forward_infer_decomp(x_hist, beta_prior)
        return y_total

    def forward_train(
        self,
        x_hist: torch.Tensor,
        beta_prior: torch.Tensor,
        x_fut: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        """训练前向: 返回 (y_total, y_alpha, z_hist, z_fut, beta_h)。"""
        slope = self.cfg.leaky_relu_slope
        y_total, _, y_alpha, e_alpha, beta_h = self._forward_history(x_hist, beta_prior)

        # 未来对比分支: 精确行业剥离 + 共享隐因子剥离 (线性二重残差)
        e_s_f = self.feat_fut(x_fut)
        e_r_f = e_s_f - exact_industry_projection(e_s_f, beta_prior)
        e_h_f = hypergcn_conv(e_r_f, beta_h, self.w_hidden, slope)
        e_alpha_f = e_r_f - e_h_f
        e_alpha_f = e_alpha_f - exact_industry_projection(e_alpha_f, beta_prior)

        z_hist = self.proj_head(e_alpha)
        z_fut = self.proj_head(e_alpha_f)
        return y_total, y_alpha, z_hist, z_fut, beta_h

    def forward(self, x_hist: torch.Tensor, beta_prior: torch.Tensor) -> torch.Tensor:
        return self.forward_infer(x_hist, beta_prior)


def compute_apt_loss(
    y_total: torch.Tensor,
    y_alpha: torch.Tensor,
    y_raw_true: torch.Tensor,
    y_ind_true: torch.Tensor,
    y_mask: torch.Tensor,
    z_hist: torch.Tensor,
    z_fut: torch.Tensor,
    fut_valid: torch.Tensor,
    beta_h: torch.Tensor,
    *,
    tau: float = 0.1,
    gamma: float = 0.1,
    orth_lambda: float = 0.10,
    alpha_ind_lambda: float = 0.50,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    """APT 联合损失: L = L_total + alpha_ind_lambda * L_alpha_ind + gamma * L_CL + orth_lambda * L_orth。"""
    l_tot = masked_mse_loss(y_total, y_raw_true, y_mask)
    l_alp = masked_mse_loss(y_alpha, y_ind_true, y_mask) if alpha_ind_lambda > 0.0 else y_total.new_zeros(())
    l_cl = masked_infonce_loss(z_hist, z_fut, fut_valid, tau=tau) if gamma > 0.0 else y_total.new_zeros(())
    l_orth = latent_orthogonality_loss(beta_h) if orth_lambda > 0.0 else y_total.new_zeros(())
    total = l_tot + alpha_ind_lambda * l_alp + gamma * l_cl + orth_lambda * l_orth
    return total, l_tot, l_alp, l_cl, l_orth
