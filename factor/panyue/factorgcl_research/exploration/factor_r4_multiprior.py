#!/usr/bin/env python3
"""FactorGCL r4 双先验多因子软级联超图 (Barra-APT Multi-Prior + 隐因子正交化)。

基于 r3 受控实验得出的两点硬机制结论进行外科手术式精准改进:
  - 保留原版 FactorGCL 可学习软先验残差 (e_r = e_s - hypergcn_conv(e_s, beta_prior, w_prior)),
    取消 r3 证实过严的双重硬行业投影与行业内标签强惩罚 (还原因子原生跨行业+特质软剥离能力);
  - 扩展 Block 1 先验超图 beta_prior: 从「仅申万二级行业」升级为「申万二级行业 + 六维经典风格三分位超边
    (Size / Momentum / Reversal / Volatility / Liquidity / MarketBeta, 18 条风格超边)」,
    在先验超图内统一刻画完整的 Barra/APT 行业+风格公共风险子空间 (风格不进入时序 GRU, 避免小盘容量陷阱);
  - 保留轻度 APT 隐因子载荷正交化惩罚 (L_orth = 0.05) 与剔除 1 日噪声 ([5d, 10d, 20d] 三周期等权),
    推理时同时输出 (y_total, y_ex_prior, y_alpha) 三路分解。
"""

from __future__ import annotations

from dataclasses import dataclass

import torch
import torch.nn as nn
import torch.nn.functional as F

from factor_r1 import hypergcn_conv, masked_infonce_loss, masked_mse_loss
from factor_r3_apt import APTTemporalEncoder, latent_orthogonality_loss


@dataclass(frozen=True)
class FactorGCLMPConfig:
    """FactorGCL-MultiPrior 模型结构与正则超参。"""

    in_dim: int = 6
    hidden_dim: int = 32
    rnn_layers: int = 2
    num_hidden_factors: int = 32
    num_horizons: int = 3           # [5d, 10d, 20d]
    leaky_relu_slope: float = 0.01
    rnn_dropout: float = 0.0
    feat_drop: float = 0.0          # 6维原量价 0.0; 158维 Alpha158 0.20
    contrastive_tau: float = 0.1
    contrastive_gamma: float = 0.1
    orth_lambda: float = 0.05       # 轻度隐因子正交惩罚
    use_input_bn: bool = True


class FactorGCLMultiPrior(nn.Module):
    """行业 + 六维风格双先验软级联残差超图网络。"""

    def __init__(self, cfg: FactorGCLMPConfig | None = None) -> None:
        super().__init__()
        self.cfg = cfg or FactorGCLMPConfig()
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
            feat_drop=0.0,
            use_input_bn=self.cfg.use_input_bn,
        )

        self.w_prior = nn.Parameter(torch.empty(h, h))
        self.prototypes = nn.Parameter(torch.empty(m, h))
        self.w_hidden = nn.Parameter(torch.empty(h, h))
        self.alpha_fc = nn.Linear(h, h, bias=True)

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
        slope = self.cfg.leaky_relu_slope
        e_s = self.feat_hist(x_hist)                                         # [N, H]
        # 1) 双先验软超图卷积 (beta_prior = [SW2 行业超边 | 六风格三分位超边])
        e_p = hypergcn_conv(e_s, beta_prior, self.w_prior, slope)            # [N, H]
        e_r = e_s - e_p                                                      # [N, H]
        # 2) 正交隐因子超图卷积
        beta_h = torch.sigmoid(e_r @ self.prototypes.transpose(0, 1))        # [N, M]
        e_h = hypergcn_conv(e_r, beta_h, self.w_hidden, slope)               # [N, H]
        # 3) 个股特质残差 Alpha (遵循原文式 7)
        e_alpha = F.leaky_relu(self.alpha_fc(e_s - e_p - e_h), negative_slope=slope)

        y_prior = self.head_prior(e_p)
        y_hidden = self.head_hidden(e_h)
        y_alpha = self.head_alpha(e_alpha)
        y_ex_prior = y_hidden + y_alpha
        y_total = y_prior + y_ex_prior
        return y_total, y_ex_prior, y_alpha, e_alpha, beta_h

    def forward_infer_decomp(
        self, x_hist: torch.Tensor, beta_prior: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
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
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        slope = self.cfg.leaky_relu_slope
        y_total, _, _, e_alpha, beta_h = self._forward_history(x_hist, beta_prior)
        e_s_f = self.feat_fut(x_fut)
        e_p_f = hypergcn_conv(e_s_f, beta_prior, self.w_prior, slope)
        e_r_f = e_s_f - e_p_f
        e_h_f = hypergcn_conv(e_r_f, beta_h, self.w_hidden, slope)
        e_alpha_f = e_s_f - e_p_f - e_h_f
        return y_total, self.proj_head(e_alpha), self.proj_head(e_alpha_f), beta_h

    def forward(self, x_hist: torch.Tensor, beta_prior: torch.Tensor) -> torch.Tensor:
        return self.forward_infer(x_hist, beta_prior)


def compute_mp_loss(
    y_total: torch.Tensor,
    y_raw_true: torch.Tensor,
    y_mask: torch.Tensor,
    z_hist: torch.Tensor,
    z_fut: torch.Tensor,
    fut_valid: torch.Tensor,
    beta_h: torch.Tensor,
    *,
    tau: float = 0.1,
    gamma: float = 0.1,
    orth_lambda: float = 0.05,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    l_mse = masked_mse_loss(y_total, y_raw_true, y_mask)
    l_cl = masked_infonce_loss(z_hist, z_fut, fut_valid, tau=tau) if gamma > 0.0 else y_total.new_zeros(())
    l_orth = latent_orthogonality_loss(beta_h) if orth_lambda > 0.0 else y_total.new_zeros(())
    total = l_mse + gamma * l_cl + orth_lambda * l_orth
    return total, l_mse, l_cl, l_orth
