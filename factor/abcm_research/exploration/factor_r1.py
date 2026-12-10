"""abcm_research r1 因子定义 — ResNet1D + 双向GRU + ASTGNN (华源/东方 ABCM 生产骨架对齐版)。

血缘: xlstm_factorvae_multifreq/exploration/factor_r6.py 全量迁移 (2026-07-07, 零逻辑改动,
仅 _round_dir 默认 r6→r1); factor_r6 = factor_r5 = factor_r4 (8-bug 修复后干净代码) 同源。
r1 基线 = 旧线 r6 定型变体 `weekly_r6_seq150` (变体名保留, checkpoint/serving 目录血缘一致):

  · 编码器: ResNet1D(out16, stem Conv1d 6->16 + 2 残差块) + 双向 GRU(hidden64, 2层, dropout0.1)
            + proj(128->64); alpha 头 6 (吃原始 emb, 特质) + risk 头 6 (经 ASTGNN 截面交互)
  · 输入: 150 日原始日线 [N,150,6] 不聚合周K (r6 P0 修复, 对齐 ABCM 源码 func985 T=150);
          6 维纯量价 = 复权 OHLC/avgprice ÷ 窗口末日 close + turnover 日频原值
  · scaler: (150,6)=900 维位置级 median±7.5*MAD 截尾 + zscore, anchor 2005-2016 (对齐 stats.py)
  · 损失: L_mse(alpha_mean, zscore(fwd20)) + L_r2(L1 相对残差, [1,alpha_mean,6risk] OLS)
          + L_orth(全12因子 0.5*mean(corr^2) 含对角); 定型口径 rankic_weight=0 / val_r2 / short=long=20
  · 训练: lr1e-4 Adam / clip15 / 9年窗 warm-start / 5seed / batch=1 截面日 / bf16(GRU局部fp32)
  · 终端: alpha_mean 跨 seed 等权 (formal); 树 stage-2 已判负不产线化 (见 ABLATION_MAP C7)

假设条件的报告证据与消融路径见 ../ABLATION_MAP.md; 参数事实源见 ../SPEC.md §3。
"""
from __future__ import annotations

import os
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn
import torch.nn.functional as F

from quant_core.factor import BaseFactor, Dependency, FactorArtifactResponse


# ============================================================================
# 常量 (已核实原作者 tmp/abcm/ABCM_DAY/{func_985.py,train_data_prepare.py})
# ============================================================================
FACTOR_CODE = "ABCM_RGRU_COMBINED"           # abcm_research 项目终端因子身份 (2026-07-07 迁移换码, 避免与旧项目 XLSTM_FVAE_COMBINED 注册冲突)

SEQ_LEN_DAILY = 30                            # 原作者 DAY  T=30   (func_985.py:18)
WEEKLY_LOOKBACK_DAYS = 150                    # 回看 150 个交易日 (原作者 WEEK func985.py:27 T=150)
WEEKLY_BLOCK_DAYS = 5                          # 每 5 日聚合 1 根周K, 非重叠
SEQ_LEN_WEEKLY = 30                            # 模型步数 = 150/5 = 30 根 5日周K (原作者 weekly_steps=5 reshape; 东方"每5日一张6×5图片"30张覆盖150日)
SEQ_LEN_INTRADAY = 240                        # 原作者 Minute 30 天 x 8 根半小时 = 240 步 (train_data_prepare.py:85-89)
INTRADAY_BARS_PER_DAY = 8
INTRADAY_DAYS = 30

D_IN = 6                                       # 原作者三数据集统一 6 维 (5 复权价 + 换手)
N_ALPHA = 16                                   # ResnetABCMModel num_alpha_factors (train_abcm_daily.py:216)
N_RISK = 16                                    # ResnetABCMModel num_risk_factors  (train_abcm_daily.py:217)
N_RISK_GROUPS = 16                             # 隐组瓶颈 risk 头 (weekly_r1_hgraph) 的 latent 组数 K ≈ 系统性维度天花板(~12-16)
D_MODEL = 64                                   # 沿用 xLSTM (= 原作者 rnn_hidden_dim)
N_HEADS = 4
DROPOUT = 0.1
XATTN_DROPOUT = 0.3                             # weekly_r1_xattn 截面层专用 dropout (抗过拟合; 2019曲线证 xattn train-val gap 0.034>linear 0.023, 用户裁决 2026-06-25). encoder 仍 0.1 保持与 linear 可比
BLOCK_PATTERN = ("m", "m", "m", "s")           # 沿用当前 xLSTM 编码器结构 (约束3)

HISTORY_WINDOW_BARS = 3000                     # 不因数据缺口下调 (SPEC 硬约束)
SEEDS = (0, 1, 2, 3, 4)
DATASETS = ("daily", "weekly", "intraday")

# 损失/标签口径 (用户 2026-06-22 裁决: 双 horizon 锚定 20 日)
#   原作者经济学逻辑: 短训练让 alpha 预测短期收益(预测力/纯度), 长训练让 alpha+risk 解释长期收益(解释力).
#   原作者 short:long = 5:10 = 1:2 (train_short_index=5/long_index=10). 锚定 long=20 的忠实镜像 -> short=10.
LAMBDA_ORTH = 0.5                              # 原作者 lambda_orthogonal (train_abcm_daily.py:103)
RANKIC_WEIGHT = 1.0                            # xLSTM 锁定项 (用户强制裁决)
SOFT_RANK_TAU = 0.1
SHORT_HORIZON = 10                             # alpha-MSE 短 horizon (保 1:2 比例; 备选 fwd_ret5)
LONG_HORIZON = 20                              # R² 重构 + RankIC + 早停, T+1->T+21 (rebalance 锁 + v3 gate)
MAD_K = 7.5                                    # 对齐 ABCM stats.py:49 K=7.5 (2026-06-28 审计; 原注释"pickle不可见"有误, K 明写在源码)
PREPROCESS_ANCHOR = "2016-12-31"               # 预处理统计量截止 (不含回测期)

# daily/weekly 上游 matrix (当前已有, 与 factor_r3.py 同源)
OPEN = "ricequant_cn_eq_stock_quote_1d_open"
HIGH = "ricequant_cn_eq_stock_quote_1d_high"
LOW = "ricequant_cn_eq_stock_quote_1d_low"
CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
VWAP = "ricequant_cn_eq_stock_vwap_1d_vwap"
AMOUNT = "ricequant_cn_eq_stock_quote_1d_total_turnover"
MARKET_CAP = "ricequant_cn_eq_stock_valuation_1d_market_cap"
ADJ = "ricequant_cn_eq_stock_quote_1d_adj_factor"
# feat9 特征集实验上游 matrix (2026-06-27, 仅 weekly_r1_rgru_astgnn_feat9 变体消费; 见 SPEC §1 特征集实验)
CIRCULATION_A = "ricequant_cn_eq_stock_shares_1d_circulation_a"   # 流通A股 (流通市值=circulation_a*close; 流通换手率=amount/流通市值)
WEIBI = "ricequant_cn_eq_stock_openauction_1d_weibi"             # 盘前委比 ∈[-1,1] (集合竞价五档; 2015起, pre-2015填0)
VOL30 = "ricequant_cn_eq_stock_quote_1m_vol30min"               # 开盘后半小时(09:31-10:00)成交量 (开盘半小时换手=vol30/circulation_a)
UNIVERSE = "ricequant_cn_eq_stock_universe_1d_all_market_member"
ST_FLAG = "ricequant_cn_cs_st"
SUSPENDED = "ricequant_cn_eq_stock_quote_1d_suspended"
LISTED_DATE = "ricequant_cn_cs_basicinfo_listed_date"

# v3 票池规则 (2026-06-28 用户逆向; 验证 v3 97-100%⊂规则 2018-2025): all_market & ~ST & ~停牌 &
#   非科创上市满 1 年; 科创(688) 2025 前满 2 年、2025 起满 1 年。替换原 listed>=60d 口径, 训练 universe 对齐评测。
KC_SEASON_SWITCH_YEAR = 2025
SEASON_NONKC_DAYS = 365
SEASON_KC_DAYS_BEFORE = 730    # 科创 2025 前需满 2 年

# intraday 30 分钟 K matrix (CP-5b): 由 build_intraday_30m_matrix.py 构建, 8 slot x 6 字段 = 48 matrix.
#   ricequant_cn_cs_quote_30m_{open,high,low,close,avgprice,amount}_slot{0..7}
#   组装: 末 30 日 x 8 slot = 240 步; 价格 ÷ 当日前日raw close, turnover = slot amount / 当日市值.
#   当前 matrix 未构建 (build 重型, 放 Featurize 跑) -> intraday 分支优雅返回空, daily/weekly 先行.
INTRADAY_R4_PREFIX = "ricequant_cn_cs_quote_30m_"
INTRADAY_R4_SLOT_FIELDS = ("open", "high", "low", "close", "avgprice", "amount")
INTRADAY_R4_FIELDS = tuple(
    f"{INTRADAY_R4_PREFIX}{name}_slot{s}"
    for s in range(INTRADAY_BARS_PER_DAY) for name in INTRADAY_R4_SLOT_FIELDS
)   # 48 matrix

# 6 维特征语义 (daily / weekly 同口径; intraday 同 6 维但来自 30 分钟 K)
FEATURE_NAMES = ("p_open", "p_high", "p_low", "p_close", "p_avgprice", "turnover")


def _round_dir() -> Path:
    env = os.environ.get("AQH_XLSTM_ROUND_DIR") or os.environ.get("AQH_FACTOR_ROUND_DIR")
    if env:
        return Path(env)
    base = Path(__file__).resolve().parents[1] / "rounds"
    latest = base / "latest"
    if latest.is_symlink():
        return latest.resolve()
    return base / "r1"


def _checkpoint_dir() -> Path:
    env = os.environ.get("AQH_XLSTM_CHECKPOINT_DIR")
    if env:
        return Path(env)
    return _round_dir() / "checkpoints"


def _log_warning(message: str) -> None:
    warnings.warn(message, RuntimeWarning, stacklevel=2)
    log_dir = _round_dir() / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        with (log_dir / "xlstm_r4_inference_warnings.log").open("a", encoding="utf-8") as f:
            f.write(message + "\n")
    except OSError:
        pass


def _rank_pct(series: pd.Series) -> pd.Series:
    return series.rank(pct=True)


def _common_symbols(frames: list[pd.DataFrame]) -> list[str]:
    symbols: set[str] | None = None
    for frame in frames:
        cols = set(frame.columns)
        symbols = cols if symbols is None else symbols & cols
    return sorted(symbols or [])


# ============================================================================
# xLSTM 编码器单元 (约束3: 与当前 factor_r3.py 逐字一致, 不改)
# ============================================================================
class RMSNorm(nn.Module):
    def __init__(self, dim: int, eps: float = 1e-6):
        super().__init__()
        self.weight = nn.Parameter(torch.ones(dim))
        self.eps = eps

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        scale = torch.rsqrt(x.pow(2).mean(dim=-1, keepdim=True) + self.eps)
        return x * scale * self.weight


class MLSTMBlock(nn.Module):
    """mLSTM-style block: RMSNorm + 多头注意力混合 + sigmoid 门控 + 残差 (矩阵记忆, 高吞吐长程)."""

    def __init__(self, dim: int, n_heads: int, dropout: float):
        super().__init__()
        self.norm = RMSNorm(dim)
        self.gate = nn.Linear(dim, dim)
        self.value = nn.Linear(dim, dim)
        self.mixer = nn.MultiheadAttention(dim, n_heads, dropout=dropout, batch_first=True)
        self.proj = nn.Linear(dim, dim)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y = self.norm(x)
        mixed, _ = self.mixer(y, y, y, need_weights=False)
        gated = torch.sigmoid(self.gate(y)) * self.value(mixed)
        return x + self.dropout(self.proj(gated))


class SLSTMBlock(nn.Module):
    """sLSTM-style block: RMSNorm + 标准 LSTM 循环 + 残差 (逐步状态追踪)."""

    def __init__(self, dim: int, dropout: float):
        super().__init__()
        self.norm = RMSNorm(dim)
        self.cell = nn.LSTM(dim, dim, batch_first=True)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y, _ = self.cell(self.norm(x))
        return x + self.dropout(y)


def _sinusoid_pe(seq_len: int, dim: int, device, dtype) -> torch.Tensor:
    """标准正弦位置编码 [1, seq_len, dim] — 无参数 (不增容量, 干净隔离"位置信息"消解).
    给注意力(m 块)注入时间顺序: 原 MultiheadAttention over 30 步是置换不变(顺序盲)的."""
    pos = torch.arange(seq_len, device=device, dtype=torch.float32).unsqueeze(1)
    i = torch.arange(0, dim, 2, device=device, dtype=torch.float32)
    div = torch.exp(-(torch.log(torch.tensor(10000.0, device=device)) / dim) * i)
    pe = torch.zeros(seq_len, dim, device=device, dtype=torch.float32)
    pe[:, 0::2] = torch.sin(pos * div)
    pe[:, 1::2] = torch.cos(pos * div)
    return pe.to(dtype).unsqueeze(0)


class XLSTMEncoder(nn.Module):
    def __init__(
        self,
        d_in: int,
        d_model: int = D_MODEL,
        n_heads: int = N_HEADS,
        dropout: float = DROPOUT,
        block_pattern: tuple[str, ...] = BLOCK_PATTERN,
        pos_enc: bool = False,
    ):
        super().__init__()
        self.pos_enc = pos_enc
        self.input_proj = nn.Linear(d_in, d_model)
        blocks: list[nn.Module] = []
        for block in block_pattern:
            if block == "s":
                blocks.append(SLSTMBlock(d_model, dropout))
            else:
                blocks.append(MLSTMBlock(d_model, n_heads, dropout))
        self.blocks = nn.ModuleList(blocks)
        self.norm = RMSNorm(d_model)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.input_proj(x)
        if self.pos_enc:                                    # m 块加位置编码 (治注意力顺序盲)
            h = h + _sinusoid_pe(h.shape[1], h.shape[2], h.device, h.dtype)
        for block in self.blocks:
            h = block(h)
        return self.norm(h[:, -1, :])


class _ResBlock1D(nn.Module):
    """1D 残差块 (Conv-BN-ReLU ×2 + 残差) — ResNet1D 基本单元."""

    def __init__(self, ch: int, k: int = 3):
        super().__init__()
        self.c1 = nn.Conv1d(ch, ch, k, padding=k // 2)
        self.b1 = nn.BatchNorm1d(ch)
        self.c2 = nn.Conv1d(ch, ch, k, padding=k // 2)
        self.b2 = nn.BatchNorm1d(ch)

    def forward(self, x: torch.Tensor) -> torch.Tensor:   # [N, ch, L]
        h = torch.relu(self.b1(self.c1(x)))
        h = self.b2(self.c2(h))
        return torch.relu(x + h)


class ResnetBiGRUEncoder(nn.Module):
    """ABCM 原作者主干近似 (ResnetABCMModel): ResNet1D(out16) + 双向 GRU(hidden64, 2层).
    _models.py 未拷入 → ResNet1D 内部按标准 1D-ResNet 近似 (用户 2026-06-26 批准近似);
    biGRU 输出 d_model*2=128 投影回 d_model 保持下游 head Linear(64,16) 不变.
    base 消解决定性档: 测 "xLSTM < GRU?" —— 与 v3 同款编码器, 其余 r4 管线全不动."""

    def __init__(self, d_in: int, d_model: int = D_MODEL, dropout: float = DROPOUT,
                 n_layers: int = 2, resnet_ch: int = 16, bidirectional: bool = True):
        super().__init__()
        self.stem = nn.Conv1d(d_in, resnet_ch, kernel_size=3, padding=1)
        self.resblocks = nn.Sequential(_ResBlock1D(resnet_ch), _ResBlock1D(resnet_ch))
        self.gru = nn.GRU(resnet_ch, d_model, num_layers=n_layers, batch_first=True,
                          dropout=(dropout if n_layers > 1 else 0.0), bidirectional=bidirectional)
        self.proj = nn.Linear(d_model * (2 if bidirectional else 1), d_model)

    def forward(self, x: torch.Tensor) -> torch.Tensor:   # [N, seq, d_in]
        h = self.stem(x.transpose(1, 2))         # [N, resnet_ch, seq]
        h = self.resblocks(h).transpose(1, 2)    # [N, seq, resnet_ch]
        with torch.autocast(device_type=h.device.type, enabled=False):   # GRU cuDNN fused cell 无 bf16 实现 → 局部 fp32
            out, h_n = self.gru(h.float())       # h_n [n_layers*dir, N, d_model]
        # BUGFIX(2026-06-28): 原 out[:,-1,:] 对双向GRU只让 backward 方向见到最后1步(其全序列汇总在 out[:,0,:]).
        # 用 h_n 末层 forward+backward 拼接 → 两方向都携带全序列上下文 (修复半数维度退化).
        if self.gru.bidirectional:
            last = torch.cat([h_n[-2], h_n[-1]], dim=1)   # [N, d_model*2]
        else:
            last = h_n[-1]                                  # [N, d_model]
        return self.proj(last)                   # [N, d_model] (投影)


class ResnetXLSTMEncoder(nn.Module):
    """ResNet1D(out16) 前端 + xLSTM 编码器 — 与 ResnetBiGRUEncoder 严格对照: 隔离循环核心 (xLSTM vs 双向GRU),
    ResNet1D 前端 + 下游 risk 头 (astgnn) held constant, 只换循环主干 (用户 2026-06-26 设计)."""

    def __init__(self, d_in: int, d_model: int = D_MODEL, n_heads: int = N_HEADS,
                 dropout: float = DROPOUT, block_pattern: tuple[str, ...] = BLOCK_PATTERN, resnet_ch: int = 16):
        super().__init__()
        self.stem = nn.Conv1d(d_in, resnet_ch, kernel_size=3, padding=1)
        self.resblocks = nn.Sequential(_ResBlock1D(resnet_ch), _ResBlock1D(resnet_ch))
        self.xlstm = XLSTMEncoder(d_in=resnet_ch, d_model=d_model, n_heads=n_heads,
                                  dropout=dropout, block_pattern=tuple(block_pattern))

    def forward(self, x: torch.Tensor) -> torch.Tensor:   # [N, seq, d_in]
        h = self.stem(x.transpose(1, 2))         # [N, resnet_ch, seq]
        h = self.resblocks(h).transpose(1, 2)    # [N, seq, resnet_ch]
        return self.xlstm(h)                     # [N, d_model]


# ============================================================================
# 截面 (跨股票) 信息层 — 接在 xLSTM 后、risk 头前, 让当日股票互相交换信息.
#   batch = 当日全截面 [N股, ...], N(股票) 即 leading 维 → attention/分组直接在 N 上做.
#   无位置编码 → 置换等变, 对"一篮子股票"正确. alpha 头不经此层 (保持特质).
#   ASTGNN(华源ABCM) = 单层单头非对称 attention; 这两个模块是它的升级泛化.
# ============================================================================
class _CrossStockAttn(nn.Module):
    """截面多头 self-attention (weekly_r1_xattn risk 头) — ASTGNN 的严格泛化.

    多头 + 多层 + 独立 Q/K (天然非对称, 覆盖龙头→跟随). 稠密成对 O(N²),
    假设最少 = "截面信息到底有没有用" 的最干净对照. 预归一化 transformer block.
    """

    def __init__(self, d_model: int, n_heads: int = N_HEADS, dropout: float = DROPOUT,
                 n_layers: int = 1, use_ffn: bool = True):
        super().__init__()
        self.use_ffn = use_ffn
        layers: list[nn.Module] = []
        for _ in range(n_layers):
            blk = nn.ModuleDict({
                "n1": RMSNorm(d_model),
                "attn": nn.MultiheadAttention(d_model, n_heads, dropout=dropout, batch_first=True),
            })
            if use_ffn:                                     # slim 变体去掉 FFN (只测结构)
                blk["n2"] = RMSNorm(d_model)
                blk["ffn"] = nn.Sequential(
                    nn.Linear(d_model, d_model * 2), nn.GELU(),
                    nn.Dropout(dropout), nn.Linear(d_model * 2, d_model),
                )
            layers.append(blk)
        self.layers = nn.ModuleList(layers)

    def forward(self, emb: torch.Tensor) -> torch.Tensor:   # emb [N, d]
        h = emb.unsqueeze(0)                                # [1, N, d]  batch=1, "序列"=N股票
        for layer in self.layers:
            hn = layer["n1"](h)
            attn_out, _ = layer["attn"](hn, hn, hn, need_weights=False)
            h = h + attn_out                                # 残差: 每股聚合其他股票
            if self.use_ffn:
                h = h + layer["ffn"](layer["n2"](h))
        return h.squeeze(0)                                 # [N, d]


class _LatentGroupMix(nn.Module):
    """学习型隐组瓶颈 / latent 超图 (weekly_r1_hgraph risk 头).

    不主观定义行业 — 让模型自发学 K 个"软组"(神经版 Barra), O(N·K):
      H = softmax(emb·We, over K)   每股软归属 (学出来的"行业")
      E = (Hᵀ·emb) / 组规模          组表征 = 加权池化
      out = emb + H·g(E)            每股收回所属组的共同信息 + 残差
    K ≈ 系统性维度天花板. 低秩瓶颈本身=正则; 注意防组坍缩 (后续可加 load-balance aux).
    """

    def __init__(self, d_model: int, n_groups: int = N_RISK_GROUPS, dropout: float = DROPOUT):
        super().__init__()
        self.n_groups = n_groups
        self.norm = RMSNorm(d_model)
        self.to_group = nn.Linear(d_model, n_groups)
        self.group_mlp = nn.Sequential(
            nn.Linear(d_model, d_model), nn.GELU(), nn.Dropout(dropout),
        )

    def forward(self, emb: torch.Tensor) -> torch.Tensor:   # emb [N, d]
        hn = self.norm(emb)
        H = torch.softmax(self.to_group(hn), dim=1)         # [N, K] 软归属
        denom = H.sum(dim=0, keepdim=True).clamp_min(1e-6)  # [1, K] 组规模
        group_repr = (H.t() @ hn) / denom.t()               # [K, d] 加权池化
        back = H @ self.group_mlp(group_repr)               # [N, d] 散回
        return emb + back                                   # 残差


class _ASTGNNMix(nn.Module):
    """ASTGNN (华源 ABCM 原版截面头) — 单层单头非对称图, 接 xLSTM 后做 risk 截面建模.

    严格按 ABCM factor.py: adj=ReLU(fill_diag(m1·m2ᵀ)) 非对称(龙头→跟随); H=X+softmax(adj,dim=1)·m3.
    作为消解基准: 它是 xattn(多头)的"单头单层"特例 → 直接量出多头/多层值不值.
    """

    def __init__(self, d_model: int, m_dim: int = N_RISK):
        super().__init__()
        self.fc1 = nn.Linear(d_model, m_dim)
        self.fc2 = nn.Linear(d_model, m_dim)
        self.fc3 = nn.Linear(d_model, d_model)

    def forward(self, emb: torch.Tensor) -> torch.Tensor:   # emb [N, d]
        m1, m2, m3 = self.fc1(emb), self.fc2(emb), self.fc3(emb)
        n = emb.shape[0]
        adj = m1 @ m2.t()                                   # [N, N] 非对称
        adj = torch.relu(adj * (1.0 - torch.eye(n, device=emb.device)))  # 去自身
        return emb + torch.softmax(adj, dim=1) @ m3         # 残差


class _MAB(nn.Module):
    """Multihead Attention Block (Set Transformer) — Q 注意 K, 预归一化. ISAB 的积木."""

    def __init__(self, d_model: int, n_heads: int = N_HEADS, dropout: float = DROPOUT):
        super().__init__()
        self.nq = RMSNorm(d_model)
        self.nk = RMSNorm(d_model)
        self.attn = nn.MultiheadAttention(d_model, n_heads, dropout=dropout, batch_first=True)
        self.n2 = RMSNorm(d_model)
        self.ffn = nn.Sequential(nn.Linear(d_model, d_model * 2), nn.GELU(),
                                 nn.Dropout(dropout), nn.Linear(d_model * 2, d_model))

    def forward(self, q: torch.Tensor, k: torch.Tensor) -> torch.Tensor:   # q[Nq,d] k[Nk,d]
        kn = self.nk(k).unsqueeze(0)
        a, _ = self.attn(self.nq(q).unsqueeze(0), kn, kn, need_weights=False)
        h = q.unsqueeze(0) + a
        h = h + self.ffn(self.n2(h))
        return h.squeeze(0)


class _ISABMix(nn.Module):
    """ISAB (Set Transformer 诱导点, ICML2019) — stocks→m诱导点→stocks, O(N·m) 低秩瓶颈, 置换不变.

    诱导点 induce 是 m 个可学锚点(固定 param, 数据无关), 与 hgraph 的数据驱动软组互为表亲.
    消解: ISAB(固定锚点) vs hgraph(数据驱动软组) 量出"瓶颈该不该随数据走".
    """

    def __init__(self, d_model: int, num_induce: int = 16, n_heads: int = N_HEADS, dropout: float = DROPOUT):
        super().__init__()
        self.induce = nn.Parameter(torch.randn(num_induce, d_model) * 0.02)
        self.mab_pool = _MAB(d_model, n_heads, dropout)     # 诱导点聚合 stocks -> H[m,d]
        self.mab_read = _MAB(d_model, n_heads, dropout)     # stocks 读 H -> [N,d]

    def forward(self, emb: torch.Tensor) -> torch.Tensor:   # emb [N, d]
        h = self.mab_pool(self.induce, emb)                 # [m, d]
        return self.mab_read(emb, h)                        # [N, d]


class _MASTERMix(nn.Module):
    """MASTER (市场引导股票 Transformer, AAAI2024) 的截面贡献 — 市场引导门控 + inter-stock attention.

    时序(intra-stock)已由 xLSTM 编码; 取其 inter-stock + 市场门控(用市场状态做动态特征选择)接 risk 头.
    消解: 量出"加市场状态条件化"是否优于无条件的纯成对 attention(xattn).
    """

    def __init__(self, d_model: int, n_heads: int = N_HEADS, dropout: float = DROPOUT):
        super().__init__()
        self.market_gate = nn.Sequential(nn.Linear(d_model, d_model), nn.Sigmoid())
        self.n1 = RMSNorm(d_model)
        self.n2 = RMSNorm(d_model)
        self.inter = nn.MultiheadAttention(d_model, n_heads, dropout=dropout, batch_first=True)
        self.ffn = nn.Sequential(nn.Linear(d_model, d_model * 2), nn.GELU(),
                                 nn.Dropout(dropout), nn.Linear(d_model * 2, d_model))

    def forward(self, emb: torch.Tensor) -> torch.Tensor:   # emb [N, d]
        market = emb.mean(dim=0, keepdim=True)              # [1, d] 市场状态 = 截面均值
        gate = self.market_gate(market)                     # [1, d] 市场引导门
        h = emb * gate                                      # 动态特征选择
        hn = self.n1(h).unsqueeze(0)
        a, _ = self.inter(hn, hn, hn, need_weights=False)
        h = h + a.squeeze(0)
        h = h + self.ffn(self.n2(h))
        return h


class _FAGCNMix(nn.Module):
    """FAGCN 频率自适应 (AAAI2021) — 带符号门控 α_ij=tanh(g_l·hᵢ + g_r·hⱼ)∈[-1,1] 的稠密高通.

    直击 hgraph 失败机制(低秩+softmax→低通过度平滑→压扁顶组): 负门=高通=减去邻居=把表征推开=保尖锐.
    非 softmax(用 /√N 缩放保幅度+符号) + ε·X 残差(原始 alpha skip). 参数极少(g_l/g_r 仅 d·h), 防过拟合.
    """

    def __init__(self, d_model: int, n_heads: int = N_HEADS, dropout: float = DROPOUT, eps: float = 0.3):
        super().__init__()
        self.h = n_heads
        self.eps = eps
        self.norm = RMSNorm(d_model)
        self.g_l = nn.Linear(d_model, n_heads)      # source 门控打分
        self.g_r = nn.Linear(d_model, n_heads)      # target 门控打分
        self.v = nn.Linear(d_model, d_model)
        self.drop = nn.Dropout(dropout)

    def forward(self, emb: torch.Tensor) -> torch.Tensor:   # [N, d]
        n = emb.shape[0]
        x = self.norm(emb)
        alpha = torch.tanh(self.g_l(x).unsqueeze(1) + self.g_r(x).unsqueeze(0))   # [N,N,h] 带符号(可负=高通)
        alpha = self.drop(alpha) / (n ** 0.5)                                     # 非softmax: 保幅度+符号
        v = self.v(x).view(n, self.h, -1)
        agg = torch.einsum("ijh,jhd->ihd", alpha, v).reshape(n, -1)
        return self.eps * emb + agg                                              # ε·原始skip + 高通聚合


class _GATv2Mix(nn.Module):
    """GATv2 (Brody 2021) 稠密动态注意力 — e_ij = a·LeakyReLU(Wl·hᵢ + Wr·hⱼ), 动态+天然非对称, 严格强于 GAT/ASTGNN.

    稠密全秩 + 残差不压扁. 精简无 FFN. N×N×dh 中间量大 → 源维分块 + 梯度 checkpoint 控显存(全 N 可跑).
    """

    def __init__(self, d_model: int, n_heads: int = N_HEADS, dropout: float = DROPOUT, chunk: int = 1024):
        super().__init__()
        self.h = n_heads
        self.dh = d_model // n_heads
        self.chunk = chunk
        self.Wl = nn.Linear(d_model, d_model)
        self.Wr = nn.Linear(d_model, d_model)
        self.Wv = nn.Linear(d_model, d_model)
        self.a = nn.Parameter(torch.empty(n_heads, self.dh))
        nn.init.xavier_uniform_(self.a.view(1, n_heads * self.dh))
        self.norm = RMSNorm(d_model)
        self.drop = nn.Dropout(dropout)

    def _block(self, li: torch.Tensor, r: torch.Tensor, v: torch.Tensor) -> torch.Tensor:   # li[c,h,dh]
        e = (F.leaky_relu(li.unsqueeze(1) + r.unsqueeze(0), 0.2) * self.a).sum(-1)           # [c,N,h]
        att = self.drop(torch.softmax(e, dim=1))
        return torch.einsum("cjh,jhd->chd", att, v)

    def forward(self, emb: torch.Tensor) -> torch.Tensor:   # [N, d]
        n = emb.shape[0]
        x = self.norm(emb)
        l = self.Wl(x).view(n, self.h, self.dh)
        r = self.Wr(x).view(n, self.h, self.dh)
        v = self.Wv(x).view(n, self.h, self.dh)
        outs = []
        for i0 in range(0, n, self.chunk):
            li = l[i0:i0 + self.chunk]
            if self.training:
                blk = torch.utils.checkpoint.checkpoint(self._block, li, r, v, use_reentrant=False)
            else:
                blk = self._block(li, r, v)
            outs.append(blk)
        return emb + torch.cat(outs, 0).reshape(n, -1)


def residualize_score(score: torch.Tensor, risk: torch.Tensor, *, lam_scale: float = 0.0) -> torch.Tensor:
    """截面硬剥离 α⊥risk: score_resid = score − R·βhat (单日截面). 返回与 16 risk 列正交的残差.

    score [N], risk R [N, M].
      · lam_scale=0 (默认): βhat = pinv(R)·score → 精确正交投影 (SVD 抗 16 risk 近共线, 不会炸,
        正是 "裸 inverse(RᵀR) 会炸" 的安全替代). 用于 #4 calc() 事后验证.
      · lam_scale>0: βhat = (RᵀR+λI)⁻¹Rᵀ·score, λ=lam_scale·trace(RᵀR)/M 岭稳定/可微 (进 forward 时用).
    """
    R = risk.float()
    s = score.float().reshape(-1, 1)
    m = R.shape[1]
    if lam_scale > 0.0:
        rtr = R.t() @ R
        lam = lam_scale * (torch.diagonal(rtr).sum() / max(m, 1))
        beta = torch.linalg.solve(rtr + lam * torch.eye(m, device=R.device, dtype=R.dtype), R.t() @ s)
    else:
        beta = torch.pinverse(R) @ s                        # 精确正交投影
    return (s - R @ beta).squeeze(-1)                       # [N]


# ============================================================================
# r4 Stage-1 模型: xLSTM 编码器 + 16 alpha + 16 risk 双头 (对齐华源 ResnetABCMModel 的 IO)
# ============================================================================
class Stage1ModelR4(nn.Module):
    """forward -> (all_factors[N,32], alpha_factors[N,16], risk_factors[N,16]).

    alpha_mean = alpha_factors.mean(dim=1)  即对外发布的单因子 score (原作者 train_abcm_daily.py:786).
    无 variance head (r4 损失无 NLL, Stage-2 改树模型不需要逆方差加权).
    """

    def __init__(
        self,
        d_in: int = D_IN,
        d_model: int = D_MODEL,
        n_heads: int = N_HEADS,
        dropout: float = DROPOUT,
        n_alpha: int = N_ALPHA,
        n_risk: int = N_RISK,
        block_pattern: tuple[str, ...] = BLOCK_PATTERN,
        risk_head_type: str = "linear",
        n_risk_groups: int = N_RISK_GROUPS,
        pos_enc: bool = False,
        encoder_type: str = "xlstm",
    ):
        super().__init__()
        self.n_alpha, self.n_risk = n_alpha, n_risk    # 记录实配头数 (n_alpha/n_risk 消解; checkpoint 按实存, infer 正确重建)
        if encoder_type == "gru":
            self.encoder: nn.Module = ResnetBiGRUEncoder(d_in=d_in, d_model=d_model, dropout=dropout)   # ABCM主干近似: ResNet1D+双向GRU
        elif encoder_type == "resnet_xlstm":
            self.encoder = ResnetXLSTMEncoder(d_in=d_in, d_model=d_model, n_heads=n_heads,
                                              dropout=dropout, block_pattern=tuple(block_pattern))       # ResNet1D前端 + xLSTM (对照双向GRU)
        else:
            self.encoder = XLSTMEncoder(
                d_in=d_in, d_model=d_model, n_heads=n_heads,
                dropout=dropout, block_pattern=tuple(block_pattern), pos_enc=pos_enc,
            )
        # 存编码器实配 (base 消解变体改 n_heads/dropout/block_pattern/pos_enc/encoder_type) → checkpoint 按实配存档, infer 正确重建
        self.encoder_cfg = {
            "d_in": d_in, "d_model": d_model, "n_heads": n_heads, "dropout": dropout,
            "block_pattern": list(block_pattern), "pos_enc": pos_enc, "encoder_type": encoder_type,
        }
        self.alpha_head = nn.Linear(d_model, n_alpha)
        # 截面层只进 risk 路径; alpha 头始终吃原始 emb (保持特质, 不注回系统性). 默认 linear = 旧行为.
        self.risk_head_type = risk_head_type
        if risk_head_type == "linear":
            self.risk_mix: nn.Module | None = None
        # --- 稠密候选 (全秩+残差, 保顶组尖锐) ---
        elif risk_head_type == "astgnn":
            self.risk_mix = _ASTGNNMix(d_model, n_risk)                        # 华源ABCM原版单头非对称图
        elif risk_head_type == "xattn":
            self.risk_mix = _CrossStockAttn(d_model, n_heads, XATTN_DROPOUT)   # 现代多头成对 (dropout0.3)
        elif risk_head_type == "xattn_slim":
            self.risk_mix = _CrossStockAttn(d_model, n_heads=1, dropout=dropout, use_ffn=False)  # 消解: 1头+去FFN
        elif risk_head_type == "master":
            self.risk_mix = _MASTERMix(d_model, n_heads, dropout)              # 市场引导+inter-stock
        elif risk_head_type == "gatv2":
            self.risk_mix = _GATv2Mix(d_model, n_heads, dropout)              # GATv2 稠密动态注意力 (强于ASTGNN)
        elif risk_head_type == "fagcn":
            self.risk_mix = _FAGCNMix(d_model, n_heads, dropout)              # FAGCN 带符号高通 (抗压扁, 治本)
        # --- 低秩瓶颈 (已证压扁顶组, 退役; 仅保留分支供旧 checkpoint 载入) ---
        elif risk_head_type == "hgraph":
            self.risk_mix = _LatentGroupMix(d_model, n_risk_groups, dropout)   # [退役] 隐组瓶颈→压扁
        elif risk_head_type == "isab":
            self.risk_mix = _ISABMix(d_model, n_risk_groups, n_heads, dropout) # [退役] 诱导点瓶颈→压扁
        else:
            raise ValueError(f"未知 risk_head_type={risk_head_type!r} (linear/astgnn/xattn/xattn_slim/master/gatv2/fagcn)")
        self.risk_head = nn.Linear(d_model, n_risk)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        emb = self.encoder(x)                       # [N, d_model] — 即弱因子 e_m
        alpha = self.alpha_head(emb)                # [N, 16] — 特质 (不经截面层)
        risk_emb = emb if self.risk_mix is None else self.risk_mix(emb)   # 截面混合 (xattn/hgraph)
        risk = self.risk_head(risk_emb)             # [N, 16] — 系统性 (经截面层)
        all_factors = torch.cat([alpha, risk], dim=1)   # [N, 32]
        return all_factors, alpha, risk

    @staticmethod
    def alpha_score(alpha: torch.Tensor) -> torch.Tensor:
        """16 alpha 取均值 = 单因子打分 (原作者 alpha_factors.mean(dim=1))."""
        return alpha.mean(dim=1)


# ============================================================================
# r4 联合损失 (4 项, 对齐华源 compute_loss train 分支, 换手剔除 + 增 RankIC)
#   L = L_mse + L_r2 + L_orth + L_rankic
# 供 train 脚本 import; calc() 推理不调用.
# ============================================================================
def _torch_soft_rank(x: torch.Tensor, *, tau: float = SOFT_RANK_TAU) -> torch.Tensor:
    x = x.float()
    x = (x - x.mean()) / (x.std(unbiased=False) + 1e-6)
    diff = (x.unsqueeze(1) - x.unsqueeze(0)) / max(float(tau), 1e-4)
    return 0.5 + torch.sigmoid(diff).sum(dim=1)


def _torch_exact_rank(x: torch.Tensor) -> torch.Tensor:
    order = torch.argsort(x)
    ranks = torch.empty_like(x, dtype=torch.float32)
    ranks[order] = torch.arange(1, x.numel() + 1, dtype=torch.float32, device=x.device)
    return ranks


def _torch_corr(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    a, b = a.float(), b.float()
    aa = a - a.mean()
    bb = b - b.mean()
    denom = torch.sqrt((aa.pow(2).sum() + 1e-8) * (bb.pow(2).sum() + 1e-8))
    return (aa * bb).sum() / denom


def soft_rankic(score: torch.Tensor, fwd_ret: torch.Tensor, *, tau: float = SOFT_RANK_TAU) -> torch.Tensor:
    """可微 soft-RankIC = corr(soft_rank(score), rank(fwd_ret)); 返回相关系数 (越大越好)."""
    score, fwd_ret = score.float(), fwd_ret.float()
    mask = torch.isfinite(score) & torch.isfinite(fwd_ret)
    if int(mask.sum().detach().cpu()) < 20:
        return torch.zeros((), dtype=torch.float32, device=score.device)
    soft_rk = _torch_soft_rank(score[mask], tau=tau)
    with torch.no_grad():
        tgt_rk = _torch_exact_rank(fwd_ret[mask])
    return _torch_corr(soft_rk, tgt_rk)


def joint_loss_r4(
    alpha_factors: torch.Tensor,
    risk_factors: torch.Tensor,
    fwd_ret_short: torch.Tensor,
    fwd_ret_long: torch.Tensor,
    *,
    lambda_orth: float = LAMBDA_ORTH,
    rankic_weight: float = RANKIC_WEIGHT,
    soft_rank_tau: float = SOFT_RANK_TAU,
    prefiltered: bool = False,
    mse_weight_k: float = 0.0,              # r5 方案1: alpha 百分位线性倾斜强度 (0=等权=原MSE; ∈[0,1])
    mse_weight_scheme: str = "linear_pct",  # r5 方案1: 加权方式 (linear_pct)
    mse_raw: bool = False,                  # r5 方案2: True=拟合原始收益(不zscore) False=截面zscore
) -> tuple[torch.Tensor, dict]:
    """r5 Stage-1 单日截面联合损失 (基于 r4 joint_loss; L_mse 支持 alpha 加权(方案1) + raw(方案2)).

    经济学解耦 (用户 2026-06-22): alpha 头学短期预测力, alpha+risk 联合学长期解释力.
      · L_mse  : alpha_mean 拟合 *短* horizon 收益 (fwd_ret10) -> alpha 纯特质/预测力
      · L_r2   : [1,alpha_mean,16risk] OLS 重构 *长* horizon 收益 (fwd_ret20) -> 联合解释力
      · L_rankic: alpha_mean 对 *长* horizon (fwd_ret20) 的截面排序 -> 对齐交付物 + v3 gate
    Args:
        alpha_factors:  [N, 16]
        risk_factors:   [N, 16]
        fwd_ret_short:  [N]  连续未来 SHORT_HORIZON(10) 日收益 -> 喂 L_mse
        fwd_ret_long:   [N]  连续未来 LONG_HORIZON(20) 日收益  -> 喂 L_r2 + L_rankic
    Returns:
        total_loss, 分项 dict (mse / r2 / orth / rankic)
    """
    device = alpha_factors.device
    if prefiltered:                                  # gpack 路径已预过滤 valid 股 → 跳过 boolean mask (省 host 同步)
        alpha, risk = alpha_factors, risk_factors
        ret_s, ret_l = fwd_ret_short.float(), fwd_ret_long.float()
    else:
        finite = torch.isfinite(fwd_ret_short) & torch.isfinite(fwd_ret_long)
        alpha = alpha_factors[finite]
        risk = risk_factors[finite]
        ret_s = fwd_ret_short[finite].float()
        ret_l = fwd_ret_long[finite].float()
    n = alpha.shape[0]
    all_factors = torch.cat([alpha, risk], dim=1)        # [n, 32]

    alpha_mean = alpha.mean(dim=1, keepdim=True)         # [n, 1]
    combined = torch.cat([alpha_mean, risk], dim=1)      # [n, 17]

    def _zscore_col(v: torch.Tensor) -> torch.Tensor:    # batch 内截面 zscore (原作者 :795-801)
        col = v.reshape(-1, 1)
        s = col.std()
        return (col - col.mean()) / s.clamp_min(1e-8)    # clamp 替代 if (省 host 同步; s>1e-8 时与原式恒等)

    # L1: alpha_mean 拟合 短horizon 收益. r5: 方案2 控 target 是否 zscore; 方案1 控 alpha 百分位加权.
    target = ret_s.reshape(-1, 1) if mse_raw else _zscore_col(ret_s)   # 方案2: raw 收益 / 原: 截面zscore
    sq = (alpha_mean - target) ** 2                                    # [n,1] 每股平方误差
    if mse_weight_k > 0.0:
        # 方案1: 按"预测 alpha_mean 的截面百分位"线性倾斜加权 (Σw=1, 中位=1/n, 单调增; W 停梯度防退化)
        with torch.no_grad():
            am = alpha_mean.detach().squeeze(-1)
            rank = torch.argsort(torch.argsort(am)).float()           # 0-based 截面 rank
            u = (rank + 0.5) / max(n, 1)                              # 百分位 ∈(0,1), 中位≈0.5
            w = (1.0 / max(n, 1)) * (1.0 + mse_weight_k * (2.0 * u - 1.0))
            w = w.clamp_min(0.0)                                       # k≤1 时本就≥0, 数值保护
        mse = (w * sq.squeeze(-1)).sum()                              # 加权平均误差 (Σw=1, 同量纲)
    else:
        mse = sq.mean()                                               # 等权 = 原 F.mse_loss

    # L2: R^2 重构 — OLS([1, alpha_mean, 16 risk] -> 长 horizon zscore), L1 残差比 (原作者 :808-826)
    long_z = _zscore_col(ret_l)
    bias = torch.ones(n, 1, device=device)
    design = torch.cat([bias, combined], dim=1)          # [n, 18]
    try:
        beta = torch.mm(torch.pinverse(design), long_z)
    except RuntimeError:
        beta = torch.linalg.lstsq(design, long_z).solution
    y_pred = torch.mm(design, beta)
    ss_res = torch.sum(torch.abs(long_z - y_pred))
    ss_tot = torch.sum(torch.abs(long_z)) + 1e-8
    r2_loss = ss_res / ss_tot

    # L3: 正交惩罚 — 全 32 因子 0.5 * mean(corr^2) (原作者 :844-848, 含对角, 对角恒为1是常数项)
    centered = all_factors - all_factors.mean(dim=0, keepdim=True)
    std = all_factors.std(dim=0, unbiased=True, keepdim=True) + 1e-8
    normed = centered / std
    corr = torch.mm(normed.t(), normed) / n
    orth = lambda_orth * (corr * corr).mean()

    # L4: soft-RankIC (xLSTM 锁定项; alpha_mean 对长 horizon; 损失取负相关)
    rankic = soft_rankic(alpha_mean.squeeze(-1), ret_l, tau=soft_rank_tau)
    rank_loss = -rankic_weight * rankic

    total = mse + r2_loss + orth + rank_loss
    parts = {                                        # detach 的 GPU tensor (不 .cpu(); 调用方累积, epoch 末同步一次)
        "mse": mse.detach(),
        "r2": r2_loss.detach(),
        "orth": orth.detach(),
        "rankic": rankic.detach(),
    }
    return total, parts


def val_rankic(alpha_factors: torch.Tensor, fwd_ret: torch.Tensor) -> torch.Tensor:
    """验证早停指标 = alpha_mean 对 fwd_ret 截面 RankIC. 返回 scalar tensor (留输入 device, 调用方累积/同步一次)."""
    with torch.no_grad():
        score = alpha_factors.mean(dim=1)
        return soft_rankic(score, fwd_ret).detach()


def val_r2(alpha_factors: torch.Tensor, risk_factors: torch.Tensor, fwd_ret: torch.Tensor,
           *, prefiltered: bool = False) -> torch.Tensor:
    """验证早停指标 = [1, alpha_mean, 16 risk] OLS 重构 fwd_ret 的 R² 质量 (1 - L1残差比, 越高越好).
    与 joint_loss_r4 的 L_r2 同口径; rankic_weight=0 实验分支专用. 返回 scalar tensor (留输入 device)."""
    with torch.no_grad():
        device = alpha_factors.device
        if prefiltered:                                  # gpack 路径已预过滤 → 跳过 mask (省同步)
            alpha, risk, ret = alpha_factors, risk_factors, fwd_ret.float()
        else:
            finite = torch.isfinite(fwd_ret)
            alpha = alpha_factors[finite]; risk = risk_factors[finite]; ret = fwd_ret[finite].float()
        n = alpha.shape[0]
        alpha_mean = alpha.mean(dim=1, keepdim=True)
        combined = torch.cat([alpha_mean, risk], dim=1)              # [n, 17]
        col = ret.reshape(-1, 1); s = col.std()
        long_z = (col - col.mean()) / s.clamp_min(1e-8)
        design = torch.cat([torch.ones(n, 1, device=device), combined], dim=1)   # [n, 18]
        try:
            beta = torch.mm(torch.pinverse(design), long_z)
        except RuntimeError:
            beta = torch.linalg.lstsq(design, long_z).solution
        y_pred = torch.mm(design, beta)
        ss_res = torch.sum(torch.abs(long_z - y_pred))
        ss_tot = torch.sum(torch.abs(long_z)) + 1e-8
        return (1.0 - ss_res / ss_tot).detach()


# ============================================================================
# 特征工程 (版本B, 原作者纯量价 6 维; 量纲 ÷ 窗口末日复权收盘 -> MAD-clip -> zscore)
# ============================================================================
def _adj(data: dict[str, pd.DataFrame], field: str) -> pd.DataFrame:
    return data[field] * data[ADJ]


def _price_volume_6d(data: dict[str, pd.DataFrame], seq_len: int) -> tuple[np.ndarray, list[str]]:
    """daily/weekly 共用: 取最近 seq_len 个日步, 5 复权价 ÷ 末日复权收盘 + 换手(amount/市值).

    返回 (arr[N_sym, seq_len, 6], symbols). 与原作者 func_985.py:45-50 同口径 (除末日close).
    """
    close = _adj(data, CLOSE)
    open_ = _adj(data, OPEN)
    high = _adj(data, HIGH)
    low = _adj(data, LOW)
    vwap = _adj(data, VWAP)
    amount = data[AMOUNT]
    mktcap = data[MARKET_CAP]
    turnover = amount / mktcap.replace(0, np.nan)        # 原作者 turnove_rate = amount/市值 (常数被 zscore 吸收)

    frames = [open_, high, low, close, vwap, turnover]
    symbols = _common_symbols([f.tail(seq_len) for f in frames] + [data[CLOSE]])
    if len(close) < seq_len or not symbols:
        return np.empty((0, seq_len, D_IN), dtype=np.float32), []

    last_close = close.reindex(columns=symbols).iloc[-1]  # 窗口末日 (T 日) 复权收盘, 每股票一个
    price_cols, turn_col = [open_, high, low, close, vwap], turnover
    feats: list[np.ndarray] = []
    for f in price_cols:
        block = f.reindex(columns=symbols).tail(seq_len)
        feats.append(block.div(last_close, axis=1).to_numpy(dtype=np.float32))   # ÷ 末日close
    feats.append(turn_col.reindex(columns=symbols).tail(seq_len).to_numpy(dtype=np.float32))

    arr = np.stack(feats, axis=-1)                        # [seq_len, N_sym, 6]
    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    return np.transpose(arr, (1, 0, 2)), symbols          # [N_sym, seq_len, 6]


def _daily_tensor_r4(data: dict[str, pd.DataFrame]) -> tuple[np.ndarray, list[str]]:
    return _price_volume_6d(data, SEQ_LEN_DAILY)


def _weekly_tensor_r4(data: dict[str, pd.DataFrame]) -> tuple[np.ndarray, list[str]]:
    """30 步 × 6: 末 150 日聚合为 30 根**非重叠 5 日周K** (原作者 weekly_steps=5 / 东方"每5日一张图片"30张覆盖150日).

    每根周K: open=块首日开, high=块内最高, low=块内最低, close=块末日收, avgprice=5日VWAP均值, turnover=5日成交和.
    价格 ÷ 150窗口末日复权收盘; 与 daily/intraday 统一 6 维. (修正此前 150 个日步的错误口径.)
    """
    close = _adj(data, CLOSE)
    open_ = _adj(data, OPEN)
    high = _adj(data, HIGH)
    low = _adj(data, LOW)
    vwap = _adj(data, VWAP)
    turnover = data[AMOUNT] / data[MARKET_CAP].replace(0, np.nan)
    frames = [open_, high, low, close, vwap, turnover]
    symbols = _common_symbols([f.tail(WEEKLY_LOOKBACK_DAYS) for f in frames] + [data[CLOSE]])
    if len(close) < WEEKLY_LOOKBACK_DAYS or not symbols:
        return np.empty((0, SEQ_LEN_WEEKLY, D_IN), dtype=np.float32), []

    def _arr(f):
        return f.reindex(columns=symbols).tail(WEEKLY_LOOKBACK_DAYS).to_numpy(np.float32)
    o, h, l, c, v, t = _arr(open_), _arr(high), _arr(low), _arr(close), _arr(vwap), _arr(turnover)
    nblk = WEEKLY_LOOKBACK_DAYS // WEEKLY_BLOCK_DAYS          # 30

    def _blk(x):
        return x[:nblk * WEEKLY_BLOCK_DAYS].reshape(nblk, WEEKLY_BLOCK_DAYS, -1)
    with np.errstate(divide="ignore", invalid="ignore"):
        bk_o = _blk(o)[:, 0, :]                                # 块首日开
        bk_h = np.nanmax(_blk(h), axis=1)                      # 块内最高 (全NaN块→NaN)
        bk_l = np.nanmin(_blk(l), axis=1)                      # 块内最低 (全NaN块→NaN)
        bk_c = _blk(c)[:, -1, :]                               # 块末日收
        bk_v = np.nanmean(_blk(v), axis=1)                     # 5日VWAP均值
        blk_t = _blk(t)
        bk_t = np.nansum(blk_t, axis=1)                        # 5日成交和
        bk_t[np.isnan(blk_t).all(axis=1)] = np.nan            # 全NaN块保持NaN (镜像训练 _blockwise_nansum_keepnan, 防 phantom-0 成交)
        last_close = c[-1]                                     # 150窗口末日收
        bk = np.stack([bk_o / last_close, bk_h / last_close, bk_l / last_close,
                       bk_c / last_close, bk_v / last_close, bk_t], axis=-1)   # [30, n_sym, 6]
    # BUGFIX(2026-06-28): 去掉 scaler 前的 nan_to_num, 让 NaN/inf 走 _apply_scaler (clip→标准化→nan_to_num),
    #   与训练 _batch/_batch_gpu 完全一致 (训练侧无 scaler 前 nan_to_num). 否则 phantom/全NaN 换手块被前置成 0.0,
    #   配合 per-position scaler(换手 median>0) 会被标准化成负值 → train/serve 偏移 (尤其次新股早期周块).
    return np.transpose(bk, (1, 0, 2)), symbols               # [n_sym, 30, 6]


def _intraday_tensor_r4(data: dict[str, pd.DataFrame]) -> tuple[np.ndarray, list[str]]:
    """原作者 Minute: 30 天 x 8 根半小时 K = 240 步 x 6 维, 价格 ÷ 前一日收盘.

    [CP-5b 数据依赖] 需 30 分钟 K matrix (INTRADAY_R4_FIELDS); 当前缺失 -> 返回空, calc 优雅降级.
    构建脚本待走 /auto-data:matrix (1min bar -> 30min K -> 8根/日时序).
    """
    if not all(field in data for field in INTRADAY_R4_FIELDS):
        return np.empty((0, SEQ_LEN_INTRADAY, D_IN), dtype=np.float32), []
    # 占位实现: 期望每个 field 为 (date x [symbol x 8 slot]) 展开或专用 3D source.
    # 真正落地需配合 30 分钟 K matrix schema 设计, 此处仅声明接口, 不做臆造聚合.
    _log_warning("intraday r4 30分钟K matrix 接口已声明但构建脚本未就位 (CP-5b); intraday 分支暂空")
    return np.empty((0, SEQ_LEN_INTRADAY, D_IN), dtype=np.float32), []


def _apply_scaler(tensor: np.ndarray, scaler: dict) -> np.ndarray:
    """复用 checkpoint 内嵌 scaler (median±MAD_K*MAD over <=2016)。2026-06-28 起 scaler 为 per-(时间步,特征) 形状 (model_seq, n_feat); 兼容旧 1D per-feature。tensor [n_sym, model_seq, n_feat]。"""
    if not scaler:
        return tensor.astype(np.float32, copy=False)
    median = np.asarray(scaler.get("median", 0.0), dtype=np.float32)
    scale = np.asarray(scaler.get("scale", 1.0), dtype=np.float32)
    lower = np.asarray(scaler.get("lower", median - MAD_K * scale), dtype=np.float32)
    upper = np.asarray(scaler.get("upper", median + MAD_K * scale), dtype=np.float32)
    scale = np.where(np.abs(scale) < 1e-6, 1.0, scale)
    rs = (lambda a: a.reshape(1, 1, -1)) if median.ndim <= 1 else (lambda a: a.reshape((1,) + a.shape))  # 旧per-feature→(1,1,F); 新per-position→(1,seq,F)
    x = tensor.astype(np.float32, copy=True)
    x = np.clip(x, rs(lower), rs(upper))
    x = (x - rs(median)) / rs(scale)
    return np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)


# ============================================================================
# 推理: 加载 checkpoint -> forward -> alpha_mean; 三数据集 x 5 seed 等权 rank 集成
# (Stage-2 树模型由其他 agent 接入, r4 暂以 Stage-1 集成作为终端因子)
# ============================================================================
def _load_stage1_r4(dataset: str, model_year: int, seed: int) -> tuple[Stage1ModelR4, dict] | None:
    path = _checkpoint_dir() / "stage1" / dataset / str(model_year) / f"seed_{seed}.pt"
    if not path.exists():
        return None
    payload = torch.load(path, map_location="cpu", weights_only=False)
    config = payload.get("config", {})
    model = Stage1ModelR4(
        d_in=int(config.get("d_in", D_IN)),
        d_model=int(config.get("d_model", D_MODEL)),
        n_heads=int(config.get("n_heads", N_HEADS)),
        dropout=float(config.get("dropout", DROPOUT)),
        n_alpha=int(config.get("n_alpha", N_ALPHA)),
        n_risk=int(config.get("n_risk", N_RISK)),
        block_pattern=tuple(config.get("block_pattern", BLOCK_PATTERN)),
        risk_head_type=config.get("risk_head_type", "linear"),   # BUGFIX(2026-06-28): calc 路径此前漏传 → gru/astgnn checkpoint load 错配
        pos_enc=config.get("pos_enc", False),
        encoder_type=config.get("encoder_type", "xlstm"),
    )
    model.load_state_dict(payload["state_dict"])
    model.eval()
    return model, dict(payload.get("scaler") or {})


def _predict_dataset_score(dataset: str, tensor: np.ndarray, symbols: list[str], model_year: int) -> pd.Series | None:
    """单数据集 5 seed 集成: 每 seed alpha_mean -> rank_pct, 取均值."""
    if tensor.size == 0 or not symbols:
        return None
    loaded = [_load_stage1_r4(dataset, model_year, s) for s in SEEDS]
    loaded = [m for m in loaded if m is not None]
    if len(loaded) != len(SEEDS):
        return None
    ranks: list[pd.Series] = []
    with torch.no_grad():
        for model, scaler in loaded:
            x = torch.from_numpy(_apply_scaler(tensor, scaler))
            _all, alpha, _risk = model(x)
            score = Stage1ModelR4.alpha_score(alpha).detach().cpu().numpy()
            ranks.append(_rank_pct(pd.Series(score, index=symbols)))
    return pd.concat(ranks, axis=1).mean(axis=1)


def _predict_combined_r4(
    daily: tuple[np.ndarray, list[str]],
    weekly: tuple[np.ndarray, list[str]],
    intraday: tuple[np.ndarray, list[str]],
    model_year: int,
) -> pd.Series | None:
    """三数据集等权 rank 集成 (Stage-1 终端; 缺某数据集时按可用集合降级)."""
    per_dataset: list[pd.Series] = []
    for name, (tensor, syms) in (("daily", daily), ("weekly", weekly), ("intraday", intraday)):
        s = _predict_dataset_score(name, tensor, syms, model_year)
        if s is not None:
            per_dataset.append(s)
    if not per_dataset:
        return None
    common = sorted(set.intersection(*[set(s.index) for s in per_dataset]))
    if not common:
        return None
    stacked = pd.concat([s.reindex(common) for s in per_dataset], axis=1)
    return _rank_pct(stacked.mean(axis=1))


def _tradeable_mask(data: dict[str, pd.DataFrame], symbols: list[str]) -> pd.Series:
    close = data[CLOSE].iloc[-1].reindex(symbols).notna()
    universe = data[UNIVERSE].iloc[-1].reindex(symbols).fillna(False).astype(bool)
    st = data[ST_FLAG].iloc[-1].reindex(symbols).fillna(False).astype(bool)
    suspended = data[SUSPENDED].iloc[-1].reindex(symbols).fillna(False).astype(bool)
    listed = pd.to_datetime(data[LISTED_DATE].iloc[-1].reindex(symbols), errors="coerce")
    current = pd.Timestamp(data[CLOSE].index[-1])
    # v3 票池上市资格 (时变科创规则, #5): 非科创满365; 科创(688) <2025满730 else 365 (替原 >=60d)
    age = (current - listed).dt.days
    is_kc = pd.Index(symbols).str.startswith("688")
    kc_need = SEASON_KC_DAYS_BEFORE if current.year < KC_SEASON_SWITCH_YEAR else SEASON_NONKC_DAYS
    need = np.where(is_kc, kc_need, SEASON_NONKC_DAYS)
    listed_ok = pd.Series(age.to_numpy() >= need, index=symbols) & listed.notna().to_numpy()
    return close & universe & (~st) & (~suspended) & listed_ok.fillna(False)


# ============================================================================
# BaseFactor 入口
# ============================================================================
class Factor(BaseFactor):
    factor_code = "ABCM_RGRU_COMBINED"
    factor_name = "ABCM式GRU深度学习合成因子"
    author = "panyue"
    version = "1.0.0-r1-seq150-baseline"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = (
        "abcm_research r1 基线 (= xlstm r6 定型 weekly_r6_seq150 迁移): "
        "150日原始日线 [N,150,6] 纯量价 6 维 -> ResNet1D+双向GRU+ASTGNN, 6 alpha + 6 risk, "
        "joint loss L_mse+L_r2+L_orth (rankic_weight=0 / val_r2 / short=long=20); "
        "终端 = alpha_mean 跨 5 seed 等权; 研究目标 = 复现并超越华源 v3 (remote_hy_scores_v3)"
    )
    origin = "self_built"

    dependencies = (
        Dependency(OPEN, window=HISTORY_WINDOW_BARS),
        Dependency(HIGH, window=HISTORY_WINDOW_BARS),
        Dependency(LOW, window=HISTORY_WINDOW_BARS),
        Dependency(CLOSE, window=HISTORY_WINDOW_BARS),
        Dependency(VWAP, window=HISTORY_WINDOW_BARS),
        Dependency(AMOUNT, window=HISTORY_WINDOW_BARS),
        Dependency(MARKET_CAP, window=HISTORY_WINDOW_BARS),
        Dependency(ADJ, window=HISTORY_WINDOW_BARS),
        Dependency(UNIVERSE, window=HISTORY_WINDOW_BARS),
        Dependency(ST_FLAG, window=HISTORY_WINDOW_BARS),
        Dependency(SUSPENDED, window=HISTORY_WINDOW_BARS),
        Dependency(LISTED_DATE, window=HISTORY_WINDOW_BARS),
        # intraday 30 分钟 K matrix (CP-5b) 就绪后追加 INTRADAY_R4_FIELDS 依赖
    )
    post_processing = ()

    def handle_artifacts(self, request):
        if "train" in request.commands or "plan" in request.commands:
            return FactorArtifactResponse(
                skip_score=True,
                message=(
                    "r1 训练经 exploration/train_r1.py (指向 factor_r1.py) 在 Featurize 执行; "
                    "calc() 不隐式训练. 定型口径: 早停=val_r2, 损失=L_mse+L_r2+L_orth (rankic_weight=0), 标签=连续fwd_ret20."
                ),
                metrics={
                    "datasets": list(DATASETS),
                    "seeds": list(SEEDS),
                    "tasks": len(DATASETS) * len(SEEDS),
                    "n_alpha": N_ALPHA,
                    "n_risk": N_RISK,
                    "seq_len": {"daily": SEQ_LEN_DAILY, "weekly": SEQ_LEN_WEEKLY, "intraday": SEQ_LEN_INTRADAY},
                    "checkpoint_dir": str(_checkpoint_dir()),
                },
            )
        return None

    def calc(self, data):
        current_t = pd.Timestamp(data[CLOSE].index[-1])
        model_year = int(current_t.year)
        output = pd.Series(np.nan, index=data[CLOSE].columns)

        daily = _daily_tensor_r4(data)
        weekly = _weekly_tensor_r4(data)
        intraday = _intraday_tensor_r4(data)
        combined = _predict_combined_r4(daily, weekly, intraday, model_year)
        if combined is None:
            _log_warning(
                f"{FACTOR_CODE} r4 checkpoint 不可用或特征不完整: "
                f"T={current_t.date()} checkpoint_dir={_checkpoint_dir()}"
            )
            return output

        tradeable = _tradeable_mask(data, list(combined.index))
        output.loc[combined.index] = combined.where(tradeable.reindex(combined.index).fillna(False))
        return output
