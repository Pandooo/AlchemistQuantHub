"""abcm_research faithful image family — week/day/minute 纯计算层 (无 I/O)。

可信源: tmp/abcm_server (内部已验证严格复现华源, 各分项 ≈ 原始策略; 2026-07-07 用户批准立项)。
本文件每个类/函数注释标注对应可信源位置; 差异终审见 ../rounds/r1/ABCM_SERVER_DIFF.md。

结构 (= abcm_server faithful image 路 = ABCMResNetFrontend(ABCMStage) 单分支退化):
  week:   x (N, 30, 6, 5) 块图像 → ResNet1DBlock(k3,k3;shortcut k5)
  day:    x (N,  6, 6, 5) 块图像 → ResNet1DBlock(k3,k3;shortcut k5)
  minute: x (N, 30, 6, 8) 块图像 → Conv334(k3,k3,k4;shortcut k8)
  → (N, T, 16) → 双向 GRU (hidden64, 2层) → out[:, -1] (128, 无 proj)
  → AlphaHead FC(128→16)+截面zscore  /  ASTGNNRiskHead (risk 空间 16 维图) + 截面zscore
  → alpha_pred = alpha.mean(-1)
损失 = MSE(alpha_pred, zscore(rank_cdf10)) + R²(L1相对残差, [1,alpha_mean,16risk] on zscore(rank_cdf20))
     + 0.5·mean(corr²) 全 32 因子含对角  (λ_to=0 无 TO 项, 无 RankNet, 无 AC)
早停 = val 平均 L2 平方形 R² on raw fwd20 (逐截面 zscore), 最大化。
全程 fp32 (可信源 use_amp=false)。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

# ── 口径常量 (= abcm_server config.yaml 生效值) ──────────────────────────────
DAILY_FIELDS = ("high", "open", "low", "close", "vwap", "turnover")
INTRADAY_FIELDS = ("high", "open", "low", "close", "amount", "vwap")


@dataclass(frozen=True, slots=True)
class PathRecipe:
    """faithful 输入路径的几何合约。

    ``kind`` 指原始数据形态: week/day 均由日线构图, 因此为 ``daily_blocks``;
    30m 图像为 ``intraday``。``group_size`` 是每个序列步消耗的交易日数,
    ``width`` 是每张图的 bar 宽度。
    """

    path: str
    variant: str
    kind: str
    group_size: int
    sequence_steps: int
    lookback: int
    in_channels: int
    width: int

    def __post_init__(self) -> None:
        if self.kind not in {"daily_blocks", "intraday"}:
            raise ValueError(f"unknown recipe kind: {self.kind!r}")
        if min(self.group_size, self.sequence_steps, self.lookback,
               self.in_channels, self.width) <= 0:
            raise ValueError(f"recipe geometry must be positive: {self}")
        if self.lookback != self.group_size * self.sequence_steps:
            raise ValueError(
                "lookback must equal group_size * sequence_steps: "
                f"{self.lookback} != {self.group_size} * {self.sequence_steps}")


WEEKLY_RECIPE = PathRecipe(
    path="weekly", variant="weekly_r2_faithful", kind="daily_blocks",
    group_size=5, sequence_steps=30, lookback=150, in_channels=6, width=5)
DAILY_RECIPE = PathRecipe(
    path="daily", variant="daily_r2_faithful", kind="daily_blocks",
    group_size=5, sequence_steps=6, lookback=30, in_channels=6, width=5)
INTRADAY_RECIPE = PathRecipe(
    path="intraday", variant="intraday30m_r2_faithful", kind="intraday",
    group_size=1, sequence_steps=30, lookback=30, in_channels=6, width=8)

PATH_RECIPES: dict[str, PathRecipe] = {
    recipe.path: recipe
    for recipe in (WEEKLY_RECIPE, DAILY_RECIPE, INTRADAY_RECIPE)
}
_RECIPE_ALIASES = {
    "week": "weekly",
    "weekly_r2_faithful": "weekly",
    "day": "daily",
    "daily_r2_faithful": "daily",
    "minute": "intraday",
    "ms": "intraday",
    "intraday30m": "intraday",
    "intraday30m_r2_faithful": "intraday",
}


def get_recipe(path: str | PathRecipe) -> PathRecipe:
    """返回 canonical ``PathRecipe``; 同时接受 path 与 variant 别名。"""
    if isinstance(path, PathRecipe):
        return path
    key = str(path).strip().lower()
    key = _RECIPE_ALIASES.get(key, key)
    try:
        return PATH_RECIPES[key]
    except KeyError as exc:
        choices = ", ".join(PATH_RECIPES)
        raise ValueError(f"unknown faithful path {path!r}; expected one of: {choices}") from exc


# 旧 weekly API 常量保持不变。
VARIANT = WEEKLY_RECIPE.variant
FIELDS = DAILY_FIELDS
GROUP_SIZE = WEEKLY_RECIPE.group_size
SEQ_LEN = WEEKLY_RECIPE.sequence_steps
LOOKBACK = WEEKLY_RECIPE.lookback
N_ALPHA = 16                      # abcm.alpha_count
N_RISK = 16                       # abcm.risk_count_ds1
HIDDEN_DIM = 64                   # model.hidden_dim (双向 → 输出 128)
RNN_LAYERS = 2                    # model.rnn_layers
DROPOUT = 0.1                     # model.dropout
RESNET_OUT1 = 8                   # resnet.hidden_channels
RESNET_OUT2 = 16                  # resnet.feat_dim (= GRU input_dim)
KERNEL_SIZE = 3                   # resnet.kernel_size
LAMBDA_ORTH = 0.5                 # abcm.ortho_lambda
LEARNING_RATE = 1e-4              # train.lr_abcm
GRAD_CLIP = 15.0                  # train.grad_clip
MAX_EPOCHS = 200                  # train.epochs_abcm
EARLY_STOP_PATIENCE = 20          # train.early_stop (无 min-epoch warmup, 忠实)
TRAIN_WINDOW_YEARS = 10           # data.train_window (v2.15 考证; 推翻旧线 9 年)
VAL_TAIL_TRIM_DAYS = 12           # train.val_tail_trim_days (= ABCM valid[:-12])
SHORT_HORIZON = 10                # data.pred_horizon=11 → T+1~T+11 = 10 日收益
LONG_HORIZON = 20                 # data.pred_horizon_long=21 → T+1~T+21 = 20 日收益
MAD_MULT = 7.5                    # data.winsorize_mad (均值中心 MeanAD, 非 median-MAD)
REF_END = "2017-01-01"            # data.ref_end=20170101 (dates < ref_end, 含 2016 整年)
MIN_LIST_DAYS = 2                 # data.min_list_days (宽留存)
MIN_WINDOW_DAYS = 2               # data.week_min_window_days
MIN_CROSS_SECTION = 30            # trainer: mask.sum()<30 跳日 / eval m.sum()<30 → NaN
SEEDS = (990203, 3407, 1729, 1447, 42)   # train.seeds (可信源固定值)


# ══════════════════════════════════════════════════════════════════════════
# 模型组件 (每个类镜像 abcm_server modules/*)
# ══════════════════════════════════════════════════════════════════════════

class ResNet1DBlock(nn.Module):
    """= abcm_server modules/resnet.py::ResNet1DBlock (镜像 models.txt:4480 ResnetABCMModel 块)。

    conv1(in→out1, k3, valid) → ELU → conv2(out1→out2, k3, valid, 后无激活);
    shortcut = conv(in→out2, k5, valid) 残差相加 (k5 抵消两层 k3 的 −4 宽度)。
    无 BatchNorm / 无末激活 / bias=False; 全 Conv1d kaiming_normal(fan_out, relu)
    (可信源 conv1 后是 ELU 但 kaiming 仍写 relu → 照搬不改)。W=5 → 1。
    """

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
        """(B, C, W) → (B, out2, W-4)。"""
        out = F.elu(self.conv1(x))       # (B, out1, W-2)
        out = self.conv2(out)            # (B, out2, W-4), conv2 后无激活
        return out + self.shortcut(x)    # (B, out2, W-4)


class ResNet1DBlockConv334(nn.Module):
    """= abcm_server ``ResNet1DBlockConv334`` (Minute faithful 块)。

    valid k3 → ELU → k3 → ELU → k4 与 shortcut k8 相加;
    W=8 精确塌到 1。无 BN / 无末激活 / bias=False, 并与 week 块使用
    同一 kaiming_normal(fan_out, relu) 初始化。
    """

    def __init__(self, in_channels: int, out1: int = RESNET_OUT1,
                 out2: int = RESNET_OUT2, kernel_size: int = KERNEL_SIZE):
        super().__init__()
        self.conv1 = nn.Conv1d(in_channels, out1, kernel_size, padding=0, bias=False)
        self.conv2 = nn.Conv1d(out1, out2, kernel_size, padding=0, bias=False)
        self.conv3 = nn.Conv1d(out2, out2, kernel_size + 1, padding=0, bias=False)
        self.shortcut = nn.Conv1d(
            in_channels, out2, kernel_size=kernel_size + 5, padding=0, bias=False)
        for m in self.modules():
            if isinstance(m, nn.Conv1d):
                nn.init.kaiming_normal_(m.weight, mode="fan_out", nonlinearity="relu")

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """(B, C, 8) → (B, out2, 1)。"""
        out = F.elu(self.conv1(x))
        out = F.elu(self.conv2(out))
        out = self.conv3(out)
        return out + self.shortcut(x)


class ResNetFrontend(nn.Module):
    """= abcm_server modules/resnet.py::ResNet1DFeatureExtractor (week 路, conv334=False)。

    单块 valid 塌窗 (week W=5→1) + AdaptiveAvgPool1d(1) (W=1 时恒等, 防御保留)。
    """

    def __init__(self, in_channels: int):
        super().__init__()
        self.block = ResNet1DBlock(in_channels)
        self.pool = nn.AdaptiveAvgPool1d(1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """(B, C, W) → (B, out2)。"""
        return self.pool(self.block(x)).squeeze(-1)


class Conv334Frontend(nn.Module):
    """Minute faithful 前端: Conv334 学习型塌窗 8→1。"""

    def __init__(self, in_channels: int):
        super().__init__()
        self.block = ResNet1DBlockConv334(in_channels)
        self.pool = nn.AdaptiveAvgPool1d(1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """(B, C, 8) → (B, out2)。"""
        return self.pool(self.block(x)).squeeze(-1)


class GRUEncoder(nn.Module):
    """= abcm_server modules/backbone.py::GRUEncoder (bidirectional=True)。

    池化 = `out[:, -1]` 双向拼接 (= ABCM gru_out[:,-1]; **非** h_n 拼接 —
    r1 的 h_n"修复"是对源码的偏离, r2 忠实回退, 见 DIFF §2.1-S3)。
    """

    def __init__(self, input_dim: int, hidden_dim: int = HIDDEN_DIM,
                 num_layers: int = RNN_LAYERS, dropout: float = DROPOUT):
        super().__init__()
        self.gru = nn.GRU(input_dim, hidden_dim, num_layers, batch_first=True,
                          dropout=dropout if num_layers > 1 else 0.0,
                          bidirectional=True)
        self.output_dim = hidden_dim * 2

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.gru(x)             # (N, T, hidden*2)
        return out[:, -1]                # (N, hidden*2) 末时刻双向拼接


def _cs_zscore(x: torch.Tensor) -> torch.Tensor:
    """= abcm_server ABCMStage._zscore / AlphaHead 内嵌: 手动截面 z-score
    `(x − x.mean(0)) / (x.std(0) + 1e-5)` (std 为 torch 默认 unbiased), 无 BN。N≤1 恒等。"""
    if x.size(0) > 1:
        return (x - x.mean(dim=0, keepdim=True)) / (x.std(dim=0, keepdim=True) + 1e-5)
    return x


class AlphaHead(nn.Module):
    """= abcm_server modules/heads.py::AlphaHead: FC → 手动截面 z-score。"""

    def __init__(self, hidden_dim: int, alpha_count: int):
        super().__init__()
        self.fc = nn.Linear(hidden_dim, alpha_count)

    def forward(self, h: torch.Tensor) -> torch.Tensor:
        return _cs_zscore(self.fc(h))


class ASTGNNRiskHead(nn.Module):
    """= abcm_server modules/graph.py::ASTGNNRiskHead (对齐 _models.py::AsymmetricGraphAttention)。

    在**风险空间 (risk_count 维)** 做图传播 (r1 在 64 隐空间 = 偏离, DIFF §2.1-S6):
        X_proj = project_X(h)                        # (N, risk)
        adj = softmax(ReLU(zero_diag(M1·M2ᵀ)))       # M1/M2/M3 = FC(X_proj), risk→risk
        H = X_proj + adj·M3;  risk = fc_out(H)
    截面 z-score 由外层 forward 统一做 (与可信源一致, 本头不做)。无滚动平滑。
    """

    def __init__(self, hidden_dim: int, risk_count: int):
        super().__init__()
        self.project_X = nn.Linear(hidden_dim, risk_count)
        self.fc_m1 = nn.Linear(risk_count, risk_count)
        self.fc_m2 = nn.Linear(risk_count, risk_count)
        self.fc_m3 = nn.Linear(risk_count, risk_count)
        self.fc_out = nn.Linear(risk_count, risk_count)

    def forward(self, h: torch.Tensor) -> torch.Tensor:
        X_proj = self.project_X(h)                     # (N, risk)
        M1, M2, M3 = self.fc_m1(X_proj), self.fc_m2(X_proj), self.fc_m3(X_proj)
        adj = torch.mm(M1, M2.t())                     # (N, N) 非对称
        n_ = adj.size(0)
        eye = torch.eye(n_, device=adj.device, dtype=adj.dtype)
        adj = adj * (1.0 - eye)                        # 去对角 (= fill_diagonal(adj, 0))
        adj = F.relu(adj)
        adj = F.softmax(adj, dim=-1)
        H = X_proj + torch.mm(adj, M3)                 # 残差在 risk 空间, 无滚动平滑
        return self.fc_out(H)


class FaithfulImageModel(nn.Module):
    """abcm_server faithful 图像路全模型。

    week/day 复用 k3+k3/k5 块; intraday 使用 Conv334。ResNet 之后的
    GRU / alpha head / risk head 在三条路径上完全同义。输出 dict
    (alpha/alpha_pred/risk/all_factors/h)。
    忠实 init (= models.txt:4793-4807 + :4681-4684): GRU orthogonal_+zeros_,
    alpha 头与 risk 图头所有 Linear xavier_uniform_+zeros_ (ResNet kaiming 在块内)。
    全程 fp32。
    """

    def __init__(self, recipe: str | PathRecipe = WEEKLY_RECIPE,
                 in_channels: int | None = None,
                 alpha_count: int = N_ALPHA, risk_count: int = N_RISK):
        super().__init__()
        self.recipe = get_recipe(recipe)
        channels = self.recipe.in_channels if in_channels is None else int(in_channels)
        if channels != self.recipe.in_channels:
            raise ValueError(
                f"{self.recipe.path} expects {self.recipe.in_channels} channels, got {channels}")
        frontend = Conv334Frontend if self.recipe.kind == "intraday" else ResNetFrontend
        self.resnet = frontend(channels)
        self.encoder = GRUEncoder(RESNET_OUT2)
        enc_out = self.encoder.output_dim              # 128 (无 proj, 头直接吃)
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
        """x: (N, T, C, W) 块图像序列 → dict。"""
        if x.ndim != 4:
            raise ValueError(f"expected x shape (N,T,C,W), got {tuple(x.shape)}")
        if x.dtype != torch.float32:
            x = x.float()
        N, T, C, W = x.shape
        expected = (self.recipe.sequence_steps, self.recipe.in_channels,
                    self.recipe.width)
        if (T, C, W) != expected:
            raise ValueError(
                f"{self.recipe.path} expects (T,C,W)={expected}, got {(T, C, W)}")
        feat = self.resnet(x.reshape(N * T, C, W)).reshape(N, T, -1)   # (N, T, 16)
        h = self.encoder(feat)                                          # (N, 128)
        alpha = self.alpha_head(h)                                      # (N, 16) 已截面 zscore
        risk = _cs_zscore(self.risk_head(h))                            # (N, 16) 截面 zscore
        all_factors = torch.cat([alpha, risk], dim=-1)                  # (N, 32)
        alpha_pred = alpha.mean(dim=-1)                                 # (N,) 裸 mean (无 pred_bn)
        return {"alpha": alpha, "alpha_pred": alpha_pred, "risk": risk,
                "all_factors": all_factors, "h": h}


class WeekFaithfulModel(FaithfulImageModel):
    """旧 weekly 类名/构造签名的兼容包装; state_dict key 保持不变。"""

    def __init__(self, in_channels: int = len(FIELDS),
                 alpha_count: int = N_ALPHA, risk_count: int = N_RISK):
        super().__init__(WEEKLY_RECIPE, in_channels, alpha_count, risk_count)


class DailyFaithfulModel(FaithfulImageModel):
    """daily r2 faithful (30 日 → 6 张 6×5 图)。"""

    def __init__(self, in_channels: int = len(DAILY_FIELDS),
                 alpha_count: int = N_ALPHA, risk_count: int = N_RISK):
        super().__init__(DAILY_RECIPE, in_channels, alpha_count, risk_count)


class IntradayFaithfulModel(FaithfulImageModel):
    """intraday30m r2 faithful (30 日 × 每日 6×8 图, Conv334)。"""

    def __init__(self, in_channels: int = len(INTRADAY_FIELDS),
                 alpha_count: int = N_ALPHA, risk_count: int = N_RISK):
        super().__init__(INTRADAY_RECIPE, in_channels, alpha_count, risk_count)


def build_model(recipe: str | PathRecipe = WEEKLY_RECIPE,
                *, alpha_count: int = N_ALPHA,
                risk_count: int = N_RISK) -> FaithfulImageModel:
    """按 recipe 构建模型; 统一入口不改变 heads/loss 语义。"""
    return FaithfulImageModel(recipe, alpha_count=alpha_count, risk_count=risk_count)


# ══════════════════════════════════════════════════════════════════════════
# 损失 (= abcm_server modules/losses.py::ABCMLoss, v3.6 生效路径:
#   mse_on_raw=True / use_ranking=False / lambda_ac=0 / turnover_lambda=0)
# ══════════════════════════════════════════════════════════════════════════

def _zt(y: torch.Tensor) -> torch.Tensor:
    """逐 batch(=单日截面) z-score (= ABCM return_targets 归一化)。std 为 torch 默认 unbiased。"""
    s = y.std()
    return (y - y.mean()) / (s + 1e-8) if s > 1e-8 else y


def _rsquare_loss(alpha: torch.Tensor, risk: torch.Tensor, y: torch.Tensor) -> torch.Tensor:
    """训练态 R² 项 (= ABCMLoss._rsquare_loss): 回归子 [1, alpha.mean(1), risk] + pinverse;
    ss_res = Σ|y_z − ŷ| (L1); ss_tot = Σ|y_z| (L1, 不去均值); loss = ss_res/ss_tot。fp32。"""
    alpha = alpha.float()
    risk = risk.float()
    y = y.float()
    n = alpha.size(0)
    sy = y.std()
    ys = (y - y.mean()) / (sy + 1e-8) if sy > 1e-8 else y
    alpha_mean = alpha.mean(dim=1, keepdim=True)          # (N, 1)
    combined = torch.cat([alpha_mean, risk], dim=1)       # (N, 1+M)
    ones = torch.ones(n, 1, device=alpha.device, dtype=alpha.dtype)
    Fb = torch.cat([ones, combined], dim=1)               # (N, 2+M) 含 bias
    try:
        beta = torch.linalg.pinv(Fb) @ ys.unsqueeze(-1)
    except RuntimeError:
        beta = torch.linalg.lstsq(Fb, ys.unsqueeze(-1)).solution
    y_pred = (Fb @ beta).squeeze(-1)
    ss_res = (ys - y_pred).abs().sum()
    ss_tot = ys.abs().sum() + 1e-8
    if ss_tot < 1e-6:                                     # 退化批护栏
        return torch.zeros((), device=alpha.device, dtype=alpha.dtype)
    return ss_res / ss_tot


def _ortho_penalty(factors: torch.Tensor) -> torch.Tensor:
    """正交惩罚 (= ABCMLoss._ortho_penalty): zscore → corr=(fnᵀfn)/N → mean(corr²) 含对角。fp32。"""
    factors = factors.float()
    n = factors.size(0)
    fn = (factors - factors.mean(dim=0, keepdim=True)) \
        / (factors.std(dim=0, keepdim=True) + 1e-8)
    corr = (fn.t() @ fn) / n
    return (corr * corr).mean()


def abcm_loss(outputs: dict, mask: torch.Tensor,
              y_mse: torch.Tensor, y_rsq: torch.Tensor,
              lambda_orth: float = LAMBDA_ORTH) -> dict[str, torch.Tensor]:
    """= ABCMLoss.forward 生效路径。y_mse = rank_cdf(fwd10); y_rsq = rank_cdf(fwd20);
    两者在损失内各做逐截面 zscore (zscore(均匀分布) — 形状即口径, 勿换 raw)。"""
    alpha_pred = outputs["alpha_pred"][mask]
    factors = outputs["all_factors"][mask]
    alpha = outputs["alpha"][mask]
    risk = outputs["risk"][mask]
    yr_mse = y_mse[mask]
    yr_rsq = y_rsq[mask]

    # 数值鲁棒: 清 NaN/Inf 防 pinverse 崩 (= 可信源 nan_to_num 段)
    alpha_pred = torch.nan_to_num(alpha_pred, nan=0.0, posinf=0.0, neginf=0.0)
    alpha = torch.nan_to_num(alpha, nan=0.0, posinf=0.0, neginf=0.0)
    risk = torch.nan_to_num(risk, nan=0.0, posinf=0.0, neginf=0.0)
    factors = torch.nan_to_num(factors, nan=0.0, posinf=0.0, neginf=0.0)
    yr_mse = torch.nan_to_num(yr_mse, nan=0.0, posinf=0.0, neginf=0.0)
    yr_rsq = torch.nan_to_num(yr_rsq, nan=0.0, posinf=0.0, neginf=0.0)

    if alpha_pred.size(0) < 2:
        zero = torch.tensor(0.0, device=alpha_pred.device)
        return {"total": zero, "mse": zero, "rsq": zero, "orth": zero}

    mse_loss = F.mse_loss(alpha_pred, _zt(yr_mse))
    rsq_loss = _rsquare_loss(alpha, risk, yr_rsq)
    orth_loss = _ortho_penalty(factors)
    total = mse_loss + rsq_loss + lambda_orth * orth_loss

    # 非有限护栏 (= 可信源): total 含 nan/inf → 零梯度空步
    if not torch.isfinite(total):
        total = torch.nan_to_num(alpha_pred, nan=0.0, posinf=0.0, neginf=0.0).sum() * 0.0

    return {"total": total, "mse": mse_loss.detach(),
            "rsq": rsq_loss.detach(), "orth": orth_loss.detach()}


# ══════════════════════════════════════════════════════════════════════════
# 早停指标 (= abcm_server trainer._eval_rsquare: L2 平方形, y = raw fwd20)
# ══════════════════════════════════════════════════════════════════════════

def eval_rsquare(alpha: np.ndarray, risk: np.ndarray,
                 y: np.ndarray, mask: np.ndarray) -> float:
    """验证态 R² (L2): 回归子 [1, alpha.mean(1), risk] on 逐截面 zscore(y);
    r2 = 1 − Σ(y_z−ŷ)² / Σy_z² (不去均值)。y = **raw fwd20 保留 NaN**,
    mask 上排除非有限 y (= 可信源 v3.20 修复语义)。m<30 → NaN。越大越好。"""
    m = mask.astype(bool) & np.isfinite(y)
    if m.sum() < MIN_CROSS_SECTION:
        return float("nan")
    try:
        # try/except = 可信源同型兜底 (trainer:474-483): 模型发散时 alpha/risk 可能含
        # inf/NaN → lstsq 抛 LinAlgError; 裸崩会中断整条 seed 训练链, 返 NaN 让该 epoch 落选即可。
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


def rank_ic(pred: np.ndarray, actual: np.ndarray, mask: np.ndarray) -> float:
    """逐日截面 Spearman RankIC (展示用, 不参与早停)。"""
    m = mask.astype(bool) & np.isfinite(actual) & np.isfinite(pred)
    if m.sum() < MIN_CROSS_SECTION:
        return float("nan")
    from scipy.stats import spearmanr
    v = spearmanr(pred[m], actual[m]).statistic
    return float(v) if np.isfinite(v) else float("nan")


# ══════════════════════════════════════════════════════════════════════════
# 标签 (= abcm_server data/panels.py::rank_cdf)
# ══════════════════════════════════════════════════════════════════════════

def rank_cdf(returns: np.ndarray) -> np.ndarray:
    """逐日截面 秩→经验 CDF `(rank + 0.5) / n` ∈ (0,1) 均匀分布 (= panels.py:669-695;
    **非 probit** — 可信源 v2.13 订正过此坑, 勿改 norm.ppf)。n<10 整日 NaN。
    returns: (T, N) → (T, N) float32。"""
    vals = returns.astype(np.float64)
    out = np.full_like(vals, np.nan)
    for t in range(vals.shape[0]):
        row = vals[t]
        valid = ~np.isnan(row)
        n = int(valid.sum())
        if n < 10:
            continue
        ranks = np.argsort(np.argsort(row[valid]))
        out[t, valid] = (ranks + 0.5) / n
    return out.astype(np.float32)


# ══════════════════════════════════════════════════════════════════════════
# 全局标准化统计量 (= abcm_server data/panels.py::_week_norm_stats_full:
#   全 pre-2017 候选日 × 全股, 整窗 nan-row-drop, 均值中心 MeanAD winsorize + zscore)
# ══════════════════════════════════════════════════════════════════════════

def image_norm_stats_full(fields_arr: np.ndarray, close_arr: np.ndarray,
                          dates: np.ndarray,
                          recipe: str | PathRecipe = WEEKLY_RECIPE,
                          ref_end: str = REF_END,
                          mad_mult: float = MAD_MULT,
                          lookback: int | None = None,
                          log_every: int = 0) -> np.ndarray:
    """week/day 日线图像的流式三遍 per-position 统计。

    返回 ``(4, lookback, F) = [lo; hi; mu; std]``。recipe 默认 weekly;
    daily recipe 生成 ``(4,30,6)``，weekly 生成 ``(4,150,6)``。
    ``lookback`` 仅作为旧 weekly 调用/小型对拍的显式覆盖。

    fields_arr: (T, N, F) 日频原始字段 (价格后复权原值, turnover 原值), NaN=缺失。
    close_arr: (T, N) 后复权收盘价 (归一分母)。
    候选日 = dates[t] < ref_end 且 t ≥ lookback; 价格列 (fi<5) ÷ 窗口末日 close;
    仅 (lookback×F) 全 finite 且末日 close finite 的 (股,窗) 入池 (nan-row-drop);
    Pass1 mean → Pass2 MeanAD=mean(|x−mean|) → lo/hi=mean±K·MAD → Pass3 clip 后 mu/std。
    位置 p=0 最旧 … p=lookback−1=样本日, 与 dataset 的 (组*gs+组内日) 升序一致。
    """
    rec = get_recipe(recipe)
    if rec.kind != "daily_blocks":
        raise ValueError(f"image_norm_stats_full requires a daily recipe, got {rec.path}")
    lb = rec.lookback if lookback is None else int(lookback)
    if lb <= 0:
        raise ValueError(f"lookback must be positive, got {lb}")
    if fields_arr.ndim != 3 or close_arr.ndim != 2:
        raise ValueError(
            f"expected fields (T,N,F) and close (T,N), got "
            f"{fields_arr.shape} and {close_arr.shape}")
    T, N, Fn = fields_arr.shape
    if close_arr.shape != (T, N):
        raise ValueError(f"close shape {close_arr.shape} != {(T, N)}")
    if Fn != rec.in_channels:
        raise ValueError(f"{rec.path} expects {rec.in_channels} fields, got {Fn}")
    dates = np.asarray(dates)
    if dates.shape != (T,):
        raise ValueError(f"dates shape {dates.shape} != {(T,)}")
    ref_cut = np.datetime64(ref_end)
    cand = [t for t in range(lb, T) if dates[t] < ref_cut]
    if not cand:
        raise ValueError(
            f"scaler 无候选日: T={T}, lookback={lb}, ref_end={ref_end}")

    def _blocks():
        for k, t in enumerate(cand):
            win = fields_arr[t - lb + 1: t + 1].astype(np.float64)  # (lookback, N, F)
            c = close_arr[t].astype(np.float64)
            c = np.where(np.abs(c) > 1e-8, c, np.nan)                     # (N,)
            block = win.transpose(0, 2, 1).copy()                          # (lookback, F, N)
            block[:, :5, :] /= c[None, None, :]                            # 价格列 ÷ 末日 close
            ok = np.isfinite(block).all(axis=(0, 1)) & np.isfinite(c)      # (N,)
            if log_every and k % log_every == 0:
                print(f"    scaler pass day {k}/{len(cand)} ok={int(ok.sum())}", flush=True)
            if ok.any():
                yield block[:, :, ok]

    s1 = np.zeros((lb, Fn), dtype=np.float64)
    cnt = np.zeros((lb, Fn), dtype=np.float64)
    for blk in _blocks():
        s1 += blk.sum(axis=2)
        cnt += blk.shape[2]
    if cnt.max() < 50:
        raise ValueError(f"scaler 完整窗样本不足: max cnt={cnt.max()}")
    mean = np.where(cnt > 0, s1 / np.maximum(cnt, 1.0), 0.0)

    sad = np.zeros((lb, Fn), dtype=np.float64)
    for blk in _blocks():
        sad += np.abs(blk - mean[:, :, None]).sum(axis=2)
    mad = np.maximum(np.where(cnt > 0, sad / np.maximum(cnt, 1.0), 0.0), 1e-8)
    lo, hi = mean - mad_mult * mad, mean + mad_mult * mad

    sc = np.zeros((lb, Fn), dtype=np.float64)
    scsq = np.zeros((lb, Fn), dtype=np.float64)
    for blk in _blocks():
        cl = np.clip(blk, lo[:, :, None], hi[:, :, None])
        sc += cl.sum(axis=2)
        scsq += (cl * cl).sum(axis=2)
    mu = np.where(cnt > 0, sc / np.maximum(cnt, 1.0), 0.0)
    var = np.maximum(np.where(cnt > 0, scsq / np.maximum(cnt, 1.0), 1.0) - mu * mu, 0.0)
    std = np.maximum(np.sqrt(var), 1e-8)

    return np.stack([lo, hi, mu, std]).astype(np.float32)   # (4, lookback, F)


def week_norm_stats_full(fields_arr: np.ndarray, close_arr: np.ndarray,
                         dates: np.ndarray, ref_end: str = REF_END,
                         mad_mult: float = MAD_MULT,
                         lookback: int = LOOKBACK,
                         log_every: int = 0) -> np.ndarray:
    """旧 weekly scaler API 兼容包装。"""
    return image_norm_stats_full(
        fields_arr, close_arr, dates, WEEKLY_RECIPE,
        ref_end=ref_end, mad_mult=mad_mult, lookback=lookback,
        log_every=log_every)


# ══════════════════════════════════════════════════════════════════════════
# 单日截面样本构造 (= abcm_server data/datasets.py::WeekCrossSectionDataset.__getitem__)
# ══════════════════════════════════════════════════════════════════════════

def build_image_sample(fields_arr: np.ndarray, close_arr: np.ndarray, t: int,
                       norm_stats: np.ndarray,
                       y_mask_label: np.ndarray,
                       recipe: str | PathRecipe = WEEKLY_RECIPE,
                       extra_valid: np.ndarray | None = None,
                       gs: int | None = None,
                       sl: int | None = None,
                       ) -> tuple[np.ndarray, np.ndarray]:
    """week/day 交易日 ``t`` → ``(x, mask)``。

    ``x`` 形状是 ``(N, sequence_steps, F, group_size)``。daily 与 weekly
    唯一差异是 30 日窗口组成 6 步，150 日窗口组成 30 步。

    镜像可信源 __getitem__ 逐步:
      ① x 起始 zeros; 组 g (0=最近), out_idx=sl−1−g 使时序升序; 块内列 = 5 日正序;
      ② 价格列 × (1/窗口末日 close) (0→1 防除零), turnover 原值;
      ③ valid = 末组 high 行非全零 (标准化前判) & 窗口有效 close 日 ≥ MIN_WINDOW_DAYS;
      ④ norm_stats (4, sl*gs, F) reshape→(4,sl,gs,F)→transpose(0,1,3,2) 对齐 x;
         clip(lo,hi) → −mean → /(std+1e-8) → NaN→0;
      ⑤ mask = ~isnan(y_mask_label[t]) & valid (& extra_valid 上市≥2日)。
    """
    rec = get_recipe(recipe)
    if rec.kind != "daily_blocks":
        raise ValueError(f"build_image_sample requires a daily recipe, got {rec.path}")
    gs = rec.group_size if gs is None else int(gs)
    sl = rec.sequence_steps if sl is None else int(sl)
    if fields_arr.ndim != 3 or close_arr.ndim != 2:
        raise ValueError(
            f"expected fields (T,N,F) and close (T,N), got "
            f"{fields_arr.shape} and {close_arr.shape}")
    T, N, Fn = fields_arr.shape
    if close_arr.shape != (T, N):
        raise ValueError(f"close shape {close_arr.shape} != {(T, N)}")
    if Fn != rec.in_channels:
        raise ValueError(f"{rec.path} expects {rec.in_channels} fields, got {Fn}")
    if not 0 <= t < T:
        raise IndexError(f"sample day {t} outside [0, {T})")
    x = np.zeros((N, sl, Fn, gs), dtype=np.float32)

    wlc = close_arr[t].astype(np.float64)
    wlc = np.where(np.abs(wlc) > 1e-8, wlc, 1.0)
    inv_close = (1.0 / wlc).astype(np.float64)                # (N,)

    for g in range(sl):
        g_end = t - g * gs + 1
        g_start = g_end - gs
        if g_start < 0:
            continue
        out_idx = sl - 1 - g
        data = fields_arr[g_start:g_end].astype(np.float64)   # (gs, N, F)
        data = data.transpose(1, 2, 0)                        # (N, F, gs)
        data[:, :5, :] = data[:, :5, :] * inv_close[:, None, None]
        x[:, out_idx, :, :] = data

    # 有效股判定 (标准化前; NaN→0 视为无效) — 末组 high 行 (通道 0)
    valid = np.any(np.nan_to_num(x[:, -1, 0, :]) != 0, axis=1)
    w0 = max(0, t - gs * sl + 1)
    cw = close_arr[w0:t + 1]
    n_valid = np.sum(np.isfinite(cw) & (cw != 0), axis=0)
    valid = valid & (n_valid >= MIN_WINDOW_DAYS)
    if extra_valid is not None:
        valid = valid & extra_valid

    expected_stats = (4, sl * gs, Fn)
    if tuple(norm_stats.shape) != expected_stats:
        raise ValueError(f"norm_stats shape {norm_stats.shape} != {expected_stats}")
    ni = norm_stats.reshape(4, sl, gs, Fn).transpose(0, 1, 3, 2)   # (4, sl, F, gs)
    lo, hi = ni[0][None], ni[1][None]
    mean, std = ni[2][None], ni[3][None]
    np.clip(x, lo, hi, out=x)
    x -= mean
    x /= (std + 1e-8)
    np.nan_to_num(x, copy=False, nan=0.0)

    mask = (~np.isnan(y_mask_label[t])) & valid
    return x, mask


def build_day_sample(fields_arr: np.ndarray, close_arr: np.ndarray, t: int,
                     norm_stats: np.ndarray,
                     y_mask_label: np.ndarray,
                     extra_valid: np.ndarray | None = None,
                     gs: int = GROUP_SIZE, sl: int = SEQ_LEN,
                     ) -> tuple[np.ndarray, np.ndarray]:
    """旧 weekly sample API 兼容包装。"""
    return build_image_sample(
        fields_arr, close_arr, t, norm_stats, y_mask_label,
        WEEKLY_RECIPE, extra_valid=extra_valid, gs=gs, sl=sl)


# ══════════════════════════════════════════════════════════════════════════
# Intraday 30m 纯函数层 (= abcm_server minute_prev_close /
# normalize_msnew / compute_msnew_norm_stats / MsnewCrossSectionDataset)
# ══════════════════════════════════════════════════════════════════════════

def minute_prev_close(intraday_raw: np.ndarray, close_ch: int = 3) -> np.ndarray:
    """从分钟图自身派生 raw 前一交易日收盘。

    ``intraday_raw`` 为 ``(T,N,C,8)``。当日收盘取 close 通道最后一个
    finite bar，再 roll 一日; ``t=0`` 回填自身。分子/分母因此处于
    同一 raw 复权基准。
    """
    raw = np.asarray(intraday_raw)
    if raw.ndim != 4:
        raise ValueError(f"expected intraday_raw (T,N,C,B), got {raw.shape}")
    if not 0 <= close_ch < raw.shape[2]:
        raise ValueError(f"close_ch {close_ch} outside C={raw.shape[2]}")
    dc = raw[:, :, close_ch, :]
    last = np.full(dc.shape[:2], np.nan, dtype=np.float32)
    for b in range(dc.shape[2]):
        values = dc[:, :, b]
        finite = np.isfinite(values)
        last[finite] = values[finite]
    previous = np.roll(last, 1, axis=0)
    if len(previous):
        previous[0] = last[0]
    return previous


def normalize_intraday(intraday_raw: np.ndarray,
                       prev_close: np.ndarray,
                       circulating_market_value: np.ndarray) -> np.ndarray:
    """intraday faithful 相对归一，保留 NaN 供后续 scaler 与 mask 使用。

    通道顺序固定为 ``[high,open,low,close,amount,vwap]``: OHLC/vwap
    除 raw 前收，amount 除日频流通市值。本函数不 clip、不填缺，
    也不修改输入。
    """
    raw = np.asarray(intraday_raw)
    if raw.ndim != 4:
        raise ValueError(f"expected intraday_raw (T,N,C,B), got {raw.shape}")
    T, N, C, B = raw.shape
    rec = INTRADAY_RECIPE
    if (C, B) != (rec.in_channels, rec.width):
        raise ValueError(
            f"intraday expects (C,B)={(rec.in_channels, rec.width)}, got {(C, B)}")
    pc = np.asarray(prev_close)
    mv = np.asarray(circulating_market_value)
    if pc.shape != (T, N) or mv.shape != (T, N):
        raise ValueError(
            f"prev_close/market_value shapes must both be {(T, N)}, "
            f"got {pc.shape}/{mv.shape}")

    result = np.array(raw, dtype=np.float32, copy=True)
    pc_valid = np.where(np.isfinite(pc) & (pc > 0), pc, np.nan)[..., None, None]
    mv_valid = np.where(np.isfinite(mv) & (mv > 0), mv, np.nan)[..., None, None]
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        result[:, :, :4, :] /= pc_valid
        result[:, :, 4:5, :] /= mv_valid
        result[:, :, 5:, :] /= pc_valid
    return result


# 同义名显式标注「相对归一」，便于 trainer 可读性。
intraday_relative_normalize = normalize_intraday


def intraday_norm_stats_full(intraday_rel: np.ndarray,
                             dates: np.ndarray,
                             recipe: str | PathRecipe = INTRADAY_RECIPE,
                             ref_end: str = REF_END,
                             mad_mult: float = MAD_MULT,
                             max_windows: int | None = 8_000_000,
                             log_every: int = 0,
                             ) -> np.ndarray:
    """intraday per-position 混合式 scaler → ``(4,30,6,8)``。

    完整 30 日窗全 finite 才入池。每个 day/channel/bar 位置使用
    ``median(x) ± K * median(abs(x - mean(x)))`` 定界，clip 后重算
    mean/std。这是 Minute 独有的混合式，不可替换为 week/day MeanAD。
    """
    rec = get_recipe(recipe)
    # 兼容训练器的统一 scaler 签名; 本纯函数不打印。
    _ = log_every
    if rec.kind != "intraday":
        raise ValueError(f"intraday_norm_stats_full requires intraday recipe, got {rec.path}")
    rel = np.asarray(intraday_rel)
    if rel.ndim != 4:
        raise ValueError(f"expected intraday_rel (T,N,C,B), got {rel.shape}")
    T, N, C, B = rel.shape
    expected_cb = (rec.in_channels, rec.width)
    if (C, B) != expected_cb:
        raise ValueError(f"{rec.path} expects (C,B)={expected_cb}, got {(C, B)}")
    dates = np.asarray(dates)
    if dates.shape != (T,):
        raise ValueError(f"dates shape {dates.shape} != {(T,)}")
    sl = rec.sequence_steps
    if T < sl:
        raise ValueError(f"intraday scaler needs at least {sl} days, got {T}")

    finite_day = np.isfinite(rel).all(axis=(2, 3))
    cs = np.zeros((T + 1, N), dtype=np.int32)
    np.cumsum(finite_day, axis=0, out=cs[1:])
    valid = np.zeros((T, N), dtype=bool)
    ends = np.arange(sl - 1, T)
    valid[ends] = (cs[ends + 1] - cs[ends + 1 - sl]) == sl
    valid &= (dates < np.datetime64(ref_end))[:, None]

    n_windows = int(valid.sum())
    if n_windows == 0:
        raise ValueError(
            f"intraday scaler 无完整候选窗: T={T}, seq={sl}, ref_end={ref_end}")
    if max_windows is not None:
        if max_windows <= 0:
            raise ValueError(f"max_windows must be positive or None, got {max_windows}")
        if n_windows > max_windows:
            stride = int(np.ceil(n_windows / max_windows))
            keep = np.zeros(T, dtype=bool)
            keep[sl - 1::stride] = True
            valid &= keep[:, None]

    stats = np.empty((4, sl, C, B), dtype=np.float32)
    for d in range(sl):
        offset = sl - 1 - d
        if offset == 0:
            src_valid = valid
        else:
            src_valid = np.zeros_like(valid)
            src_valid[:-offset] = valid[offset:]
        vals = rel[src_valid]
        if vals.size == 0:
            raise ValueError(f"intraday scaler position {d} has no samples")
        med = np.median(vals, axis=0)
        mean = vals.mean(axis=0, dtype=np.float64).astype(np.float32)
        mixed_ad = np.median(np.abs(vals - mean[None]), axis=0)
        lo = med - mad_mult * mixed_ad
        hi = med + mad_mult * mixed_ad
        clipped = np.clip(vals, lo[None], hi[None])
        mu = clipped.mean(axis=0, dtype=np.float64).astype(np.float32)
        std = clipped.std(axis=0, dtype=np.float64).astype(np.float32)
        stats[0, d] = lo
        stats[1, d] = hi
        stats[2, d] = mu
        stats[3, d] = np.maximum(std, 1e-8)
    return stats


def build_intraday_sample(intraday_rel: np.ndarray, t: int,
                          norm_stats: np.ndarray,
                          y_mask_label: np.ndarray | None,
                          recipe: str | PathRecipe = INTRADAY_RECIPE,
                          extra_valid: np.ndarray | None = None,
                          ) -> tuple[np.ndarray, np.ndarray]:
    """构造单日 intraday 截面样本，不修改底层数组。

    ``x`` 为 ``(N,30,6,8)``。mask 在标准化/填 0 前检查样本日
    8 个 minute close 全 finite 且非 0，再与 label availability 及
    ``extra_valid`` 相与。``y_mask_label=None`` 用于 serving，避免接触未来标签。
    """
    rec = get_recipe(recipe)
    if rec.kind != "intraday":
        raise ValueError(f"build_intraday_sample requires intraday recipe, got {rec.path}")
    rel = np.asarray(intraday_rel)
    if rel.ndim != 4:
        raise ValueError(f"expected intraday_rel (T,N,C,B), got {rel.shape}")
    T, N, C, B = rel.shape
    if (C, B) != (rec.in_channels, rec.width):
        raise ValueError(
            f"{rec.path} expects (C,B)={(rec.in_channels, rec.width)}, got {(C, B)}")
    if not 0 <= t < T:
        raise IndexError(f"sample day {t} outside [0, {T})")
    expected_stats = (4, rec.sequence_steps, C, B)
    if tuple(norm_stats.shape) != expected_stats:
        raise ValueError(f"norm_stats shape {norm_stats.shape} != {expected_stats}")

    start = max(0, t - rec.sequence_steps + 1)
    seq = rel[start:t + 1]
    if seq.shape[0] < rec.sequence_steps:
        pad = np.zeros(
            (rec.sequence_steps - seq.shape[0],) + seq.shape[1:],
            dtype=np.float32)
        seq = np.concatenate([pad, seq], axis=0)
    x = np.array(seq.transpose(1, 0, 2, 3), dtype=np.float32, copy=True)

    close = x[:, -1, 3, :]
    valid = np.all(np.isfinite(close) & (close != 0), axis=1)
    if extra_valid is not None:
        ev = np.asarray(extra_valid, dtype=bool)
        if ev.shape != (N,):
            raise ValueError(f"extra_valid shape {ev.shape} != {(N,)}")
        valid &= ev

    np.clip(x, norm_stats[0][None], norm_stats[1][None], out=x)
    x -= norm_stats[2][None]
    x /= norm_stats[3][None] + 1e-8
    np.nan_to_num(x, copy=False, nan=0.0)

    if y_mask_label is not None:
        labels = np.asarray(y_mask_label)
        if labels.shape != (T, N):
            raise ValueError(f"y_mask_label shape {labels.shape} != {(T, N)}")
        valid &= ~np.isnan(labels[t])
    return x, valid
