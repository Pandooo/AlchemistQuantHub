#!/usr/bin/env python3
"""FactorGCL r5: BiGRU + 标准时序直入 + 多周期定价解释力损失 (MSE + R² + corr + InfoNCE)。

核心升级 (相对 r1/r2 原版 SW2 行业先验底座):
1. 时序编码器升级为 2 层双向 GRU (BiGRU): 正反向末隐状态拼接再线性映回 hidden_dim,
   同时适用于周线 (20 根=100 日 / 30 根=150 日)、日线 (60 根) 与 30 分钟线 (NB=60*8=480 根直接 [N, NB, 6] 进 BN->BiGRU);
2. 保留原版 r2 申万二级行业软级联残差超图 (仅申万二级先验 + 32 隐超边 + 式 10 未来二重线性残差);
3. 参考 PRISM_VQ_MIX 资产定价损失, 升级为全 4 周期 [1d, 5d, 10d, 20d] 联合损失:
   - y_common = y_prior + y_hidden (系统/共性收益项), y_alpha (个股特质收益 α 项);
   - L_R2   = 多周期平均 (1 - R²(y_common, r)), 强化先验+隐因子对截面收益方差的定价解释力;
   - L_MSE  = 多周期平均 MSE(y_alpha, r), 直接监督多周期特质收益 α;
   - L_corr = 多周期平均 mean_{a!=b} |corr([y_alpha, y_prior, y_hidden])|, 强制 α 与系统项及两系统项间去相关;
   - L_cl   = 原生历史/未来特质残差 InfoNCE 对比损失;
   - L_total = 1.0 * L_R2 + 1.0 * L_MSE + 0.5 * L_corr + 0.1 * L_cl;
4. 推理与因子输出以特质收益 α (y_alpha) 为主输出, 同时提供 y_total = y_common + y_alpha 供归因对照。

职责边界: 纯 PyTorch 模型与损失定义, 零文件 I/O、零 quant_core 导入。
"""

from __future__ import annotations

from dataclasses import dataclass

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.checkpoint import checkpoint as _grad_ckpt

from factor_r1 import hypergcn_conv, masked_infonce_loss


@dataclass(frozen=True)
class FactorGCLPricingConfig:
    """FactorGCL r5 模型结构与损失超参。"""

    in_dim: int = 6
    hidden_dim: int = 32
    rnn_layers: int = 2
    num_hidden_factors: int = 32
    num_horizons: int = 4          # [1d, 5d, 10d, 20d]
    leaky_relu_slope: float = 0.01
    rnn_dropout: float = 0.0
    feat_drop: float = 0.0         # 6 通道为 0.0; Alpha158 为 0.20
    use_input_bn: bool = True      # 6 通道用 BatchNorm1d; Alpha158 用 LayerNorm
    contrastive_tau: float = 0.1
    contrastive_gamma: float = 0.1
    w_r2: float = 1.0
    w_mse: float = 1.0
    w_corr: float = 0.5


class BiGRUTemporalEncoder(nn.Module):
    """标准时序 [N, NB, F] -> (通道丢弃) -> BN/LN -> 2 层双向 GRU -> 线性合并至 [N, H]。"""

    def __init__(
        self,
        in_dim: int = 6,
        hidden_dim: int = 32,
        rnn_layers: int = 2,
        rnn_dropout: float = 0.0,
        feat_drop: float = 0.0,
        use_input_bn: bool = True,
    ) -> None:
        super().__init__()
        self.feat_drop = float(feat_drop)
        self.use_input_bn = bool(use_input_bn)
        if self.use_input_bn:
            self.bn: nn.Module | None = nn.BatchNorm1d(in_dim)
            self.ln: nn.Module | None = None
        else:
            self.bn = None
            self.ln = nn.LayerNorm(in_dim)

        self.gru = nn.GRU(
            input_size=in_dim,
            hidden_size=hidden_dim,
            num_layers=rnn_layers,
            batch_first=True,
            dropout=rnn_dropout if rnn_layers > 1 else 0.0,
            bidirectional=True,
        )
        self.merge = nn.Linear(2 * hidden_dim, hidden_dim, bias=True)

    def _gru_merge(self, x_norm: torch.Tensor) -> torch.Tensor:
        _, h_n = self.gru(x_norm)  # [2 * rnn_layers, N, H]
        h_bi = torch.cat([h_n[-2], h_n[-1]], dim=-1)  # [N, 2H]
        return self.merge(h_bi)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """x: [N, NB, F] -> [N, H] (末层前向与反向末隐状态拼接再线性融合)。"""
        if self.training and self.feat_drop > 0.0:
            keep_p = 1.0 - self.feat_drop
            mask = (
                torch.rand((x.shape[0], 1, x.shape[2]), device=x.device, dtype=x.dtype) < keep_p
            ).to(x.dtype)
            x = x * mask / keep_p

        if self.use_input_bn and self.bn is not None:
            x_norm = self.bn(x.transpose(1, 2)).transpose(1, 2)
        elif self.ln is not None:
            x_norm = self.ln(x)
        else:
            x_norm = x

        # 超长序列高维特征 (如 m30 480×158, N≈5000) 按股票轴分块+梯度检查点:
        # 股票间完全独立 (无 BN), 前/反向梯度与整批严格数学等价, 将 cuDNN GRU 峰值工作区从 21 GiB 降至 ~4 GiB
        if (not self.use_input_bn) and x_norm.shape[1] >= 120 and x_norm.shape[0] > 1024:
            outs = []
            for i0 in range(0, x_norm.shape[0], 1024):
                xc = x_norm[i0 : i0 + 1024]
                if self.training and torch.is_grad_enabled():
                    outs.append(_grad_ckpt(self._gru_merge, xc, use_reentrant=False))
                else:
                    outs.append(self._gru_merge(xc))
            return torch.cat(outs, dim=0)

        return self._gru_merge(x_norm)


class FactorGCLPricing(nn.Module):
    """BiGRU + SW2 先验软级联超图 + 三项收益分解多周期定价网络。"""

    def __init__(self, cfg: FactorGCLPricingConfig | None = None) -> None:
        super().__init__()
        self.cfg = cfg or FactorGCLPricingConfig()
        h = self.cfg.hidden_dim
        m = self.cfg.num_hidden_factors
        l_out = self.cfg.num_horizons
        slope = self.cfg.leaky_relu_slope

        self.feat_hist = BiGRUTemporalEncoder(
            in_dim=self.cfg.in_dim,
            hidden_dim=h,
            rnn_layers=self.cfg.rnn_layers,
            rnn_dropout=self.cfg.rnn_dropout,
            feat_drop=self.cfg.feat_drop,
            use_input_bn=self.cfg.use_input_bn,
        )
        self.feat_fut = BiGRUTemporalEncoder(
            in_dim=self.cfg.in_dim,
            hidden_dim=h,
            rnn_layers=self.cfg.rnn_layers,
            rnn_dropout=self.cfg.rnn_dropout,
            feat_drop=0.0,
            use_input_bn=self.cfg.use_input_bn,
        )

        self.w_prior = nn.Parameter(torch.empty(h, h))
        self.prototypes = nn.Parameter(torch.empty(m, h))
        self.w_hidden = nn.Parameter(torch.empty(h, h))
        self.alpha_fc = nn.Linear(h, h, bias=True)

        # 三项收益分解预测头 (全 4 周期: 1d / 5d / 10d / 20d)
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
            self.feat_hist.merge,
            self.feat_fut.merge,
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
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        slope = self.cfg.leaky_relu_slope
        e_s = self.feat_hist(x_hist)                                         # [N, H]
        e_p = hypergcn_conv(e_s, beta_prior, self.w_prior, slope)            # [N, H]
        e_r = e_s - e_p                                                      # [N, H]
        beta_h = torch.sigmoid(e_r @ self.prototypes.transpose(0, 1))        # [N, M]
        e_h = hypergcn_conv(e_r, beta_h, self.w_hidden, slope)               # [N, H]
        e_alpha = F.leaky_relu(self.alpha_fc(e_s - e_p - e_h), negative_slope=slope)

        y_prior = self.head_prior(e_p)                                       # [N, 4]
        y_hidden = self.head_hidden(e_h)                                     # [N, 4]
        y_alpha = self.head_alpha(e_alpha)                                   # [N, 4]
        y_total = y_prior + y_hidden + y_alpha                               # [N, 4]
        return y_alpha, y_total, y_prior, y_hidden, e_alpha, beta_h

    def forward_infer_decomp(
        self, x_hist: torch.Tensor, beta_prior: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        """安全推理分解接口 (物理上不接受未来序列), 返回 (y_alpha, y_total, y_prior, y_hidden)。"""
        y_alpha, y_total, y_prior, y_hidden, _, _ = self._forward_history(x_hist, beta_prior)
        return y_alpha, y_total, y_prior, y_hidden

    def forward_infer(
        self, x_hist: torch.Tensor, beta_prior: torch.Tensor
    ) -> torch.Tensor:
        """默认安全推理接口: 输出四周期特质收益 α [N, 4]。"""
        y_alpha, _, _, _ = self.forward_infer_decomp(x_hist, beta_prior)
        return y_alpha

    def forward_train(
        self,
        x_hist: torch.Tensor,
        beta_prior: torch.Tensor,
        x_fut: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        """训练前向: 返回 (y_alpha, y_prior, y_hidden, z_hist, z_fut)。"""
        slope = self.cfg.leaky_relu_slope
        y_alpha, _, y_prior, y_hidden, e_alpha, beta_h = self._forward_history(x_hist, beta_prior)

        e_s_f = self.feat_fut(x_fut)
        e_p_f = hypergcn_conv(e_s_f, beta_prior, self.w_prior, slope)
        e_r_f = e_s_f - e_p_f
        e_h_f = hypergcn_conv(e_r_f, beta_h, self.w_hidden, slope)
        e_alpha_f = e_s_f - e_p_f - e_h_f

        z_hist = self.proj_head(e_alpha)
        z_fut = self.proj_head(e_alpha_f)
        return y_alpha, y_prior, y_hidden, z_hist, z_fut

    def forward(
        self, x_hist: torch.Tensor, beta_prior: torch.Tensor
    ) -> torch.Tensor:
        return self.forward_infer(x_hist, beta_prior)


def compute_pricing_loss(
    y_alpha: torch.Tensor,
    y_prior: torch.Tensor,
    y_hidden: torch.Tensor,
    y_true: torch.Tensor,
    y_mask: torch.Tensor,
    z_hist: torch.Tensor,
    z_fut: torch.Tensor,
    fut_valid: torch.Tensor,
    *,
    w_r2: float = 1.0,
    w_mse: float = 1.0,
    w_corr: float = 0.5,
    tau: float = 0.1,
    gamma: float = 0.1,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    """多周期联合定价损失 (全向量化零主机同步):
        L = w_r2 * L_R2(y_common, r) + w_mse * L_MSE(y_alpha, r)
          + w_corr * L_corr([y_alpha, y_prior, y_hidden]) + gamma * L_cl(z_hist, z_fut)

    Returns:
        (total, l_r2, l_mse, l_corr, l_cl)
    """
    dtype = y_alpha.dtype
    m = y_mask.to(dtype=dtype)                                               # [N, H]
    cnt_raw = m.sum(dim=0)                                                   # [H]
    cnt = cnt_raw.clamp_min(1.0)                                             # [H]
    valid_h = (cnt_raw >= 20.0).to(dtype=dtype)                              # [H]
    n_valid_h = valid_h.sum().clamp_min(1.0)

    r = torch.where(y_mask.bool(), y_true, torch.zeros_like(y_true))         # [N, H]
    y_common = y_prior + y_hidden                                            # [N, H]

    # 1) 多周期共性定价解释力损失 1 - R²(y_common, r)
    r_mean = (r * m).sum(dim=0, keepdim=True) / cnt.unsqueeze(0)
    sst = (((r - r_mean) ** 2) * m).sum(dim=0).clamp_min(1e-12)              # [H]
    sse_c = (((r - y_common) ** 2) * m).sum(dim=0)                           # [H]
    l_r2 = ((sse_c / sst) * valid_h).sum() / n_valid_h

    # 2) 多周期特质收益 α 均方误差
    mse_h = (((y_alpha - r) ** 2) * m).sum(dim=0) / cnt                      # [H]
    l_mse = (mse_h * valid_h).sum() / n_valid_h

    # 3) 多周期三项截面去相关惩罚 mean_{a!=b} |corr([y_alpha, y_prior, y_hidden])|
    comps = torch.stack([y_alpha, y_prior, y_hidden], dim=-1)                # [N, H, 3]
    m3 = m.unsqueeze(-1)                                                     # [N, H, 1]
    c_mean = (comps * m3).sum(dim=0, keepdim=True) / cnt.view(1, -1, 1)
    c_cent = (comps - c_mean) * m3
    c_std = ((c_cent ** 2).sum(dim=0, keepdim=True) / cnt.view(1, -1, 1)).sqrt() + 1e-6
    c_z = c_cent / c_std                                                     # [N, H, 3]
    corr_mat = torch.einsum("nhi,nhj->hij", c_z, c_z) / cnt.view(-1, 1, 1)   # [H, 3, 3]
    off_mask = 1.0 - torch.eye(3, device=y_alpha.device, dtype=dtype).unsqueeze(0)
    l_corr_h = (corr_mat * off_mask).abs().sum(dim=(1, 2)) / 6.0             # [H]
    l_corr = (l_corr_h * valid_h).sum() / n_valid_h

    # 4) FactorGCL 原生历史/未来特质残差对比学习
    l_cl = masked_infonce_loss(z_hist, z_fut, fut_valid, tau=tau) if gamma > 0.0 else y_alpha.new_zeros(())

    total = w_r2 * l_r2 + w_mse * l_mse + w_corr * l_corr + gamma * l_cl
    return total, l_r2, l_mse, l_corr, l_cl
