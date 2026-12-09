#!/usr/bin/env python3
"""FactorGCL 60 日 30 分钟线日内卷积压缩模型 (原版 r2 底座单一变量回看窗口消融)。

严格保持原版 FactorGCL (factor_r1.py) 的级联残差超图、申万二级先验、32 隐因子、式 (10) 未来二重残差
与 4 周期 [1d, 5d, 10d, 20d] MSE + InfoNCE 损失完全不变；仅将时序特征提取器扩展为：
  1) 独立 BatchNorm1d(6) 跨全序列 6 通道归一化；
  2) 轻量日内 1D 卷积汇聚 (贴合 A 股上下午盘结构):
     - Conv1d(6 -> 16, k=3, pad=1) + LeakyReLU(0.01) 捕捉日内相邻 30m 动量/量价节奏；
     - Conv1d(16 -> 16, k=4, stride=4) + LeakyReLU(0.01) 精确对齐上午盘 (slots 0..3) 与下午盘 (slots 4..7)，
       拼接为每日 32 维日内微结构表征 -> [N, D_days, 32] (历史 D=60 步 / 未来 D=20 步)；
  3) 原版 2 层 GRU (hidden_dim=32) 读取 60 步日频压缩序列，防止 480 步超长 RNN 梯度衰减。
"""

from __future__ import annotations

from dataclasses import dataclass

import torch
import torch.nn as nn
import torch.nn.functional as F

from factor_r1 import (
    compute_factorgcl_loss,
    hypergcn_conv,
    masked_infonce_loss,
    masked_mse_loss,
)


@dataclass(frozen=True)
class FactorGCLM30L60Config:
    """60 日 30 分钟压缩版 FactorGCL 超参 (严格对齐原版 r2 底座)。"""

    in_dim: int = 6
    bars_per_day: int = 8           # 每日 8 根 30 分钟 K 线 (上午 4 + 下午 4)
    conv_channels: int = 16         # 上午 16 + 下午 16 = 32 维日表征
    hidden_dim: int = 32
    rnn_layers: int = 2
    num_hidden_factors: int = 32
    num_horizons: int = 4           # 严格对齐原版 r2: [1d, 5d, 10d, 20d]
    leaky_relu_slope: float = 0.01
    rnn_dropout: float = 0.0
    contrastive_tau: float = 0.1
    contrastive_gamma: float = 0.1


class IntradayPatchGRU(nn.Module):
    """独立 BN + 日内卷积汇聚 (上午4根/下午4根 -> 32维日表征) + 2 层 GRU。"""

    def __init__(
        self,
        in_dim: int = 6,
        bars_per_day: int = 8,
        conv_channels: int = 16,
        hidden_dim: int = 32,
        rnn_layers: int = 2,
        leaky_relu_slope: float = 0.01,
        rnn_dropout: float = 0.0,
    ) -> None:
        super().__init__()
        assert bars_per_day == 8, "仅支持每日 8 根 30 分钟 K 线 (上下午各 4 根)"
        self.bars_per_day = bars_per_day
        self.slope = leaky_relu_slope
        self.bn = nn.BatchNorm1d(in_dim)
        # 在每日 8 根内部做局部卷积 (绝不跨日混合, 严格保持每日因果独立)
        self.conv1 = nn.Conv1d(in_dim, conv_channels, kernel_size=3, padding=1, bias=True)
        self.conv2 = nn.Conv1d(conv_channels, conv_channels, kernel_size=4, stride=4, bias=True)
        day_dim = conv_channels * 2  # 上午盘 16 维 + 下午盘 16 维 = 32 维
        self.gru = nn.GRU(
            input_size=day_dim,
            hidden_size=hidden_dim,
            num_layers=rnn_layers,
            batch_first=True,
            dropout=rnn_dropout if rnn_layers > 1 else 0.0,
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """x: [N, D * 8, 6] -> [N, H]。"""
        n, total_bars, f_in = x.shape
        assert total_bars % self.bars_per_day == 0, f"序列长度 {total_bars} 不能被 {self.bars_per_day} 整除"
        d_days = total_bars // self.bars_per_day

        # 1) 全窗口通道 BN (对齐原版 TemporalFeatureExtractor)
        x_bn = self.bn(x.transpose(1, 2)).transpose(1, 2)               # [N, D*8, 6]
        # 2) 按日切分做日内卷积汇聚 (上午4根 & 下午4根分别聚合, 不跨日)
        x_day = x_bn.reshape(n * d_days, self.bars_per_day, f_in).transpose(1, 2)  # [N*D, 6, 8]
        h1 = F.leaky_relu(self.conv1(x_day), negative_slope=self.slope)            # [N*D, 16, 8]
        h2 = F.leaky_relu(self.conv2(h1), negative_slope=self.slope)               # [N*D, 16, 2]
        day_seq = h2.reshape(n, d_days, -1)                                        # [N, D, 32]
        # 3) 2 层 GRU 读取 D=60 (历史) / D=20 (未来) 步日频微结构序列
        out, _ = self.gru(day_seq)
        return out[:, -1, :]


class FactorGCLM30L60(nn.Module):
    """原版 FactorGCL 底座 + 60 日 30 分钟日内卷积压缩前端。"""

    def __init__(self, cfg: FactorGCLM30L60Config | None = None) -> None:
        super().__init__()
        self.cfg = cfg or FactorGCLM30L60Config()
        h = self.cfg.hidden_dim
        m = self.cfg.num_hidden_factors
        l_out = self.cfg.num_horizons
        slope = self.cfg.leaky_relu_slope

        self.feat_hist = IntradayPatchGRU(
            in_dim=self.cfg.in_dim,
            bars_per_day=self.cfg.bars_per_day,
            conv_channels=self.cfg.conv_channels,
            hidden_dim=h,
            rnn_layers=self.cfg.rnn_layers,
            leaky_relu_slope=slope,
            rnn_dropout=self.cfg.rnn_dropout,
        )
        self.feat_fut = IntradayPatchGRU(
            in_dim=self.cfg.in_dim,
            bars_per_day=self.cfg.bars_per_day,
            conv_channels=self.cfg.conv_channels,
            hidden_dim=h,
            rnn_layers=self.cfg.rnn_layers,
            leaky_relu_slope=slope,
            rnn_dropout=self.cfg.rnn_dropout,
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
            for conv in (ext.conv1, ext.conv2):
                nn.init.xavier_uniform_(conv.weight)
                if conv.bias is not None:
                    nn.init.zeros_(conv.bias)
            for name, param in ext.gru.named_parameters():
                if "weight" in name:
                    nn.init.xavier_uniform_(param)
                elif "bias" in name:
                    nn.init.zeros_(param)

    def _forward_history(
        self, x_hist: torch.Tensor, beta_prior: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        slope = self.cfg.leaky_relu_slope
        e_s = self.feat_hist(x_hist)
        e_p = hypergcn_conv(e_s, beta_prior, self.w_prior, slope)
        e_r = e_s - e_p
        beta_h = torch.sigmoid(e_r @ self.prototypes.transpose(0, 1))
        e_h = hypergcn_conv(e_r, beta_h, self.w_hidden, slope)
        e_alpha = F.leaky_relu(self.alpha_fc(e_s - e_p - e_h), negative_slope=slope)
        y_hat = self.head_prior(e_p) + self.head_hidden(e_h) + self.head_alpha(e_alpha)
        return y_hat, e_alpha, beta_h

    def forward_infer(self, x_hist: torch.Tensor, beta_prior: torch.Tensor) -> torch.Tensor:
        y_hat, _, _ = self._forward_history(x_hist, beta_prior)
        return y_hat

    def forward_train(
        self,
        x_hist: torch.Tensor,
        beta_prior: torch.Tensor,
        x_fut: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        slope = self.cfg.leaky_relu_slope
        y_hat, e_alpha, beta_h = self._forward_history(x_hist, beta_prior)
        e_s_f = self.feat_fut(x_fut)
        e_p_f = hypergcn_conv(e_s_f, beta_prior, self.w_prior, slope)
        e_r_f = e_s_f - e_p_f
        e_h_f = hypergcn_conv(e_r_f, beta_h, self.w_hidden, slope)
        e_alpha_f = e_s_f - e_p_f - e_h_f
        return y_hat, self.proj_head(e_alpha), self.proj_head(e_alpha_f)

    def forward(self, x_hist: torch.Tensor, beta_prior: torch.Tensor) -> torch.Tensor:
        return self.forward_infer(x_hist, beta_prior)


__all__ = [
    "FactorGCLM30L60Config",
    "IntradayPatchGRU",
    "FactorGCLM30L60",
    "compute_factorgcl_loss",
    "masked_mse_loss",
    "masked_infonce_loss",
]
