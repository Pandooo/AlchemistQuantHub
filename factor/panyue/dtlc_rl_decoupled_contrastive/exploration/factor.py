"""
Factor: DTLC_RL (主) / BETA_TCN / ALPHA_TRANSFORMER / THETA_RESMLP / DTLC_EQUAL / DTLC_LINEAR
SPEC: factor/panyue/dtlc_rl_decoupled_contrastive/SPEC.md (v0.3.8)

DTLC_RL — 强化学习驱动下的解耦时序对比选股模型 (西南证券复现):
  三解耦子空间编码器各自从对应数据模态提取特征 →
    β 空间 Beta_TCN          (TCN, 5 市场量价时序特征 → 32 维)        📖 表1/2
    α 空间 Alpha_Transformer (多尺度 Transformer, 13/14 量价时序特征 → 32 维) 📖 表3/4 + PINN 表1消融
    θ 空间 Theta_ResMLP      (门控残差 MLP/GRN, 8 基本面截面特征 → 32 维)  📖 表6/7
  对比学习 (各子空间内 InfoNCE) + 正交约束 (协方差非对角) + 融合 (Equal/Linear/PPO)。

★ 分阶段复现 (round 级, 非 SPEC 拓扑):
  - r1: 三子空间独立监督训练 (损失 1-IC) + DTLC_EQUAL 三子 score 等权和 (无需训练)
  - r2 (本轮): DTLC_LINEAR 端到端联合训练 (三编码器 + 对比 InfoNCE + 正交约束 + 线性 Softmax 融合)
  - r3 (本轮): DTLC_RL  PPO 强化学习动态融合 (Actor/Critic + market_env_t state, 8 维先行美债#9 待补)

★ r2/r3 融合模型 (本文件新增):
  - _FusionEncoders: 三 r1 encoder 共享容器 (E_β/E_α/E_θ ∈ R^{N×32}); r2/r3 复用同一前向
  - _DTLCLinearModel (r2): _FusionEncoders + concat→Linear→Softmax 融合头 + 预测头;
      联合损失 = (1-IC) + λ_contrast·InfoNCE(各子空间内) + λ_orth·正交 (协方差非对角平方和)
  - _ActorCritic + _DTLCRLModel (r3): _FusionEncoders + Actor(FC3→Dirichlet 三权重) + Critic(V);
      PPO 更新 (GAE γ/λ + L^CLIP ε + L^VF MSE); state=截面聚合 [E_β;E_α;E_θ;market_env_t(8维)]
  - market_env_t: _build_market_env(data) 全市场单值时序 8 维 (SPEC §4.4.1, 美债#9 待补);
      消费指数/宏观 matrix 需 preserve_columns=True (按指数代码切列, 不被个股 universe 裁)
  - fusion checkpoint 复用 r1 serving_period 范式, 落 CHECKPOINT_DIR/{dtlc_linear|dtlc_rl}/year_<Y>.pt

★ 范式复用 (借鉴 [[abcm_alpha_beta_comining]] / [[xlstm_factorvae_multifreq]]):
  - 单文件多 Factor 类, calc 内 load checkpoint + 前向推理 (abcm 范式)
  - PHASE 环境变量驱动训练/推理分阶段 (auto / train_only / infer_only) (abcm 范式)
  - checkpoint 持久化 serving_period + scaler (rnn r1 经验#1/#2 [[ml_checkpoint_serving_lifecycle]])
  - _MODEL_READY_FROM serving 约束防 cache 跨年污染 (SPEC §9 #3)

★ 时点 / 标签 / 前视 (SPEC §4.3 / §9, P0):
  - 标签 ret_future_20d = close_adj.pct_change(20).shift(-20) — 仅训练集可见, calc 推理不计算
  - 年度滚动 serving; 推理日 T 严格不使用 T 之后数据 (Dependency.window 切片 PIT 安全)
  - 时序标准化 = 与序列最后时间步比值 (基准是末端 T, 不含未来); 截面 zscore 用当日截面

★ 数据访问说明 (construct 实测):
  - 行情/基本面 matrix 双 index (ann_date, biz_date), stock 列后缀 `.SZ`/`.SH`
  - 指数 matrix 列后缀 `.SH` (000985.SH 中证全指; SPEC.5 写 000985.XSHG 为研报口径, 实际数据用 .SH)
  - factor.py 只声明 Dependency, FactorRunner 内部按 window 切片到 bar 之前 (PIT 自动)

==============================================================================
Artifact commands (--artifact COMMAND:VALUE) — 手工训练调度
==============================================================================
  本 factor.py 的三子空间因子 (BETA_TCN / ALPHA_TRANSFORMER / THETA_RESMLP) 为模型类因子,
  training_mode=train_and_infer (SPEC §7.4)。construct 阶段不训练 (无 GPU);
  完整训练由 backtest run_factor.py 或 factor_standard.cli 发起:

    --artifact train:<year>     声明 artifact-only 训练请求, 返回 FactorArtifactResponse(skip_score=True);
                                当前不复制 PHASE 训练调度, 真训练仍走 DTLC_PHASE=train_only 兼容路径
    --artifact train:all        同上, 声明 backtest 区间覆盖年份的训练请求

  value 语义: 年份字符串 (如 "2019") 或 "all"; PHASE 训练产物落 CHECKPOINT_DIR/<factor_code>/year_<Y>_seed_<S>.pt
  无 --artifact 时: calc 走 PHASE 控制 (auto 自动训缺+推理 / infer_only 仅推理 / train_only 仅训)
"""
from __future__ import annotations

import json
import os
import random
import time
from copy import deepcopy
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn

from quant_core.factor import BaseFactor, Dependency, FactorArtifactResponse


# ============================================================================
# 顶部常量 (SPEC §3)
# ============================================================================

def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() not in ("0", "false", "no", "off", "")


def _env_int_tuple(name: str, default: tuple[int, ...]) -> tuple[int, ...]:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    return tuple(int(x.strip()) for x in str(raw).split(",") if x.strip())


# 通用训练设置 (SPEC §3.1, 三子空间共享)
SEQ_LEN = 60                       # SPEC §3.1 时序特征长度 (📖 p10)
SAMPLE_STRIDE = 5                  # SPEC §3.1 5 天采样 (📖 p10)
LABEL_HORIZON = 20                # SPEC §3.1 未来 20 日累计收益标签 (📖 p10)
TRAIN_HISTORY_YEARS = 10          # SPEC §3.1 训练历史 10 年 (📖 p10)
VAL_FRACTION = 0.2                # SPEC §3.1 训练:验证 = 80:20 (📖 p10)
LEARNING_RATE = 1e-4              # SPEC §3.1 (📖 p11)

# Beta 空间 TCN (SPEC §3.2)
BETA_N_FEATURES = 5               # SPEC §3.2 (📖 表1; 标题写6实列5, §4.4 取5)
BETA_TCN_BLOCKS = 2              # SPEC §3.2 (📖 p11)
BETA_TCN_DILATIONS = (1, 2)      # SPEC §3.2 (📖 p11)
BETA_TCN_LAYERS_PER_BLOCK = 2    # SPEC §3.2 (📖 p11)
BETA_OUTPUT_DIM = 32             # SPEC §3.2 (📖 p11)
BETA_KERNEL_SIZE = 3             # SPEC §3.2 [假设] TCN 常用值
BETA_CHANNELS = 32              # SPEC §3.2 [假设]

# Alpha 空间多尺度 Transformer (SPEC §3.3)
ALPHA_MODE = os.environ.get("AQH_DTLC_ALPHA_MODE", "dtlc60").strip().lower()
ALPHA_PINN80 = ALPHA_MODE in ("pinn80", "pinn_80", "pinn", "80")
ALPHA_SEQ_LEN = int(os.environ.get("AQH_DTLC_ALPHA_SEQ_LEN", "80" if ALPHA_PINN80 else str(SEQ_LEN)))
ALPHA_SCALES = _env_int_tuple("AQH_DTLC_ALPHA_SCALES", (20, 40, 80) if ALPHA_PINN80 else (20, 40, 60))
ALPHA_UPSAMPLE_BASE = int(os.environ.get("AQH_DTLC_ALPHA_UPSAMPLE_BASE", str(max(ALPHA_SCALES))))
ALPHA_INCLUDE_BREAD = _env_flag("AQH_DTLC_ALPHA_INCLUDE_BREAD", default=ALPHA_PINN80)
ALPHA_N_FEATURES = 14 if ALPHA_INCLUDE_BREAD else 13
ALPHA_MARKET_FEATURE_IDXS = (ALPHA_N_FEATURES - 1,) if ALPHA_INCLUDE_BREAD else ()
ALPHA_CONFIG_TAG = (
    f"{ALPHA_MODE}_seq{ALPHA_SEQ_LEN}_"
    f"scales{'-'.join(str(x) for x in ALPHA_SCALES)}_f{ALPHA_N_FEATURES}"
)
DEFAULT_ALPHA_CONFIG_TAG = "dtlc60_seq60_scales20-40-60_f13"
if max(ALPHA_SCALES) > ALPHA_SEQ_LEN:
    raise ValueError(f"ALPHA_SCALES={ALPHA_SCALES} exceeds ALPHA_SEQ_LEN={ALPHA_SEQ_LEN}")
ALPHA_OUTPUT_DIM = 32           # SPEC §3.3 [假设] 与 Beta/Theta 对齐
ALPHA_D_MODEL = 64              # SPEC §3.3 [假设] 借鉴 xlstm
ALPHA_N_HEADS = 4              # SPEC §3.3 [假设]
ALPHA_N_LAYERS = 2             # SPEC §3.3 [假设] 每尺度 Transformer 层数
ALPHA_POS_ENCODING = True       # SPEC §3.3 / 📖 §1.2: 输入嵌入后加位置编码保留时序顺序

# Theta 空间门控残差 MLP (SPEC §3.4)
THETA_N_FEATURES = 8             # SPEC §3.4 (📖 表6)
THETA_INPUT_PROJ_DIM = 32        # SPEC §3.4 (📖 p16, 8→32)
THETA_GRN_BLOCKS = 2            # SPEC §3.4 [假设]
THETA_OUTPUT_DIM = 32           # SPEC §3.4 (📖 p16)

# 对比学习 + 正交 (SPEC §3.5) — v0.3.4 起子空间独立训练默认接入 InfoNCE, r2 端到端继续启用
CONTRAST_POS_THRESH = 0.80       # SPEC §3.5 (📖 p18)
CONTRAST_NEG_THRESH = 0.00       # SPEC §3.5 (📖 p18)
INFONCE_TAU = 0.1               # SPEC §3.5 (📖 p8)
LAMBDA_CONTRAST = 1.0            # SPEC §3.5 [假设]
LAMBDA_ORTH = 1.0              # SPEC §3.5 [假设]

# 训练超参 (smoke 与生产)
DROPOUT = 0.1                   # [假设] NN 常用值
GRAD_CLIP = 3.0
EARLY_STOP_PATIENCE = 15
MIN_TRAIN_STOCKS = 64           # 单截面最少有效股票数

# 环境变量 (smoke 模式 / 调试) — construct CP smoke 走短窗口
SMOKE = bool(os.environ.get("AQH_SMOKE") or os.environ.get("AQH_DTLC_SMOKE"))
# 生产模式 HISTORY_WINDOW: 10 年训练 + seq_len + 标签前视 buffer + 验证 ~ 2800 交易日
# (严格按 SPEC §3.1 训练 10 年口径; 数据妥协须 AskUser, 不擅自降 — P13 铁律)
HISTORY_WINDOW = 400 if SMOKE else int(os.environ.get("AQH_DTLC_HISTORY", "2800"))
MAX_EPOCHS = 2 if SMOKE else int(os.environ.get("AQH_DTLC_EPOCHS", "100"))
RL_MAX_EPOCHS = 3 if SMOKE else int(os.environ.get("AQH_DTLC_RL_EPOCHS", "200"))   # 上限; 实际由 early-stop 决定 (rollout 复用预计算 encoder → 200 轮可行)
RL_PATIENCE = 2 if SMOKE else int(os.environ.get("AQH_DTLC_RL_PATIENCE", "20"))    # val_ic 连续 N 轮不升则早停 ([假设], 标配 max200/patience20)

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
torch.set_num_threads(int(os.environ.get("AQH_DTLC_TORCH_THREADS", "4")))

# PHASE 控制 calc 行为 (abcm 范式):
#   - "auto"       (默认): 训缺 ckpt + 落盘 + 加载 + 推理 + 写 score
#   - "train_only" (cloud train phase): 兼容训练路径, 仅训练 + 落 ckpt, calc 返 NaN; 产物不得进入 backtest
#   - "infer_only" (cloud infer phase): 跳过训练 + 加载 ckpt + 推理 (PIT 校验)
PHASE = os.environ.get("DTLC_PHASE", "auto")
assert PHASE in ("auto", "train_only", "infer_only"), f"Bad PHASE: {PHASE}"

# Round dir (FactorRunner 通常设置 AQH_FACTOR_ROUND_DIR)
ROUND_DIR = Path(os.environ.get(
    "AQH_FACTOR_ROUND_DIR",
    str(Path(__file__).resolve().parents[1] / "rounds" / "r1"),
))
CHECKPOINT_DIR = ROUND_DIR / "checkpoints"
RUNTIME_DIR = Path(os.environ.get("AQH_DTLC_RUNTIME_DIR", str(ROUND_DIR / "runtime")))
LOG_FILE = Path(os.environ.get("AQH_DTLC_LOG_FILE", str(RUNTIME_DIR / "dtlc_train.log")))

CKPT_VERSION = 4   # beta/theta 子空间结构仍沿用 v0.3.4 ckpt
ALPHA_CKPT_VERSION = 8
# v0.3.8: PINN80 bread 保留市场级状态, Alpha 默认 DTLC60 与 PINN80 均需重训。
TS_RATIO_CAP = 100.0                          # [工程数值稳定] ts_normalize 末端比值限幅 (统一护栏, 非尺度切换)
SEQ_CACHE_GB = float(os.environ.get("AQH_DTLC_SEQ_CACHE_GB", "12"))  # 归一化输入缓存内存上限/空间
# ★ v0.3.4: 子空间独立训练是否施加 InfoNCE 对比损失 (研报 §1.4 对比学习增强表征是核心机制;
#   旧版仅在 DTLC_Linear 联合阶段用, standalone 编码器缺对比塑形 → alpha 提不出信号 [rounds/r2 ALIGN §1.2])
CONTRAST_IN_SUBSPACE = os.environ.get("AQH_DTLC_CONTRAST_SUBSPACE", "1") != "0"


# ============================================================================
# Matrix 字段名 (SPEC §5)
# ============================================================================

# 量价 (前复权)
OPEN = "ricequant_cn_eq_stock_quote_1d_open_adj"
HIGH = "ricequant_cn_eq_stock_quote_1d_high_adj"
LOW = "ricequant_cn_eq_stock_quote_1d_low_adj"
CLOSE = "ricequant_cn_eq_stock_quote_1d_close_adj"
CLOSE_RAW = "ricequant_cn_eq_stock_quote_1d_close"
VOLUME = "ricequant_cn_eq_stock_quote_1d_volume"
TURNOVER = "ricequant_cn_eq_stock_turnover_1d_today"
ADJ = "ricequant_cn_eq_stock_quote_1d_adj_factor"
CIRC_MV = "ricequant_cn_eq_stock_valuation_1d_a_share_market_val"

# 指数 (中证全指 000985; 实际 matrix 列后缀 .SH)
INDEX_CLOSE = "ricequant_cn_indx_quote_1d_close"
INDEX_TURNOVER = "ricequant_cn_indx_turnover_1d_rate"
INDEX_SYMBOL = "000985.SH"        # SPEC.5 写 000985.XSHG 为研报口径, 实际数据列 .SH (construct 实测)

# 基本面 (Theta 8 特征)
PE = "ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm"
PB = "ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr"
ROE_Q = "ricequant_cn_eq_stock_profit_1d_roe_q"
DIV_YIELD = "ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm"
EPS_Q = "ricequant_cn_eq_stock_fin_is_all_basic_earnings_per_share"
OP_PROFIT_Q = "ricequant_cn_eq_stock_fin_is_all_profit_from_operation"
OP_REVENUE_Q = "ricequant_cn_eq_stock_fin_is_all_operating_revenue"
ROIC_Q = "ricequant_cn_eq_stock_profit_1d_roic_q"

# ----------------------------------------------------------------------------
# market_env (RL state, SPEC §4.4.1) — 指数/宏观 matrix (preserve_columns=True 取数)
# 全市场单值时序 8 维 (美债 #9 待补, [基于关联报告证据, 8维先行]); 列名 construct 实测
# ----------------------------------------------------------------------------
MACRO_YIELD = "ricequant_cn_macro_yield_1d_tenor"            # 国债收益率 (列 '10Y')
MACRO_MONEY = "ricequant_cn_macro_money_supply_1d_indicator"  # M2 (列 'm2_growth_yoy', 月频 info_date PIT)
MACRO_SHIBOR = "ricequant_cn_macro_shibor_1d_tenor"         # Shibor (列 'ON' 隔夜)
INDEX_PB = "ricequant_cn_indx_valuation_1d_pb"              # 指数 PB (000990/000991 成长/价值)

YIELD_10Y = "10Y"                 # MACRO_YIELD 列名 (construct 实测)
M2_GROWTH = "m2_growth_yoy"       # MACRO_MONEY 列名
SHIBOR_ON = "ON"                  # MACRO_SHIBOR 列名 (隔夜)
IDX_CSI300 = "000300.SH"          # 沪深300 (大盘)
IDX_CSI1000 = "000852.SH"         # 中证1000 (小盘)
IDX_GROWTH = "000990.SH"          # 全指成长 (风格 PB, 替代国证成长 — SPEC §4.4.1 #6)
IDX_VALUE = "000991.SH"           # 全指价值
MARKET_ENV_DIM = 8                # SPEC §4.4.1 方案B 9维, 美债 #9 待补 → 8 维先行

# ----------------------------------------------------------------------------
# r2/r3 融合 + PPO 超参 (SPEC §3.5 / §3.6)
# ----------------------------------------------------------------------------
FUSION_HIDDEN = 64                # 融合/Actor/Critic 隐藏维 [假设] 与 alpha_d_model 对齐
FUSION_OUTPUT_DIM = BETA_OUTPUT_DIM  # 三空间编码同维 32, fused 同维

# PPO (SPEC §3.6, 均 [假设] — 原文未披露)
PPO_GAMMA = 0.99                  # SPEC §3.6 折扣因子 γ [假设]
PPO_GAE_LAMBDA = 0.95             # SPEC §3.6 GAE λ [假设]
PPO_CLIP_EPS = 0.2               # SPEC §3.6 裁剪 ε [假设]
PPO_VF_COEF = 0.5                # 价值损失系数 [假设] PPO 常用
PPO_ENT_COEF = 0.0               # 熵正则系数 [假设] (R^div 已覆盖分散度, 默认 0)
PPO_EPOCHS = 4                   # 每批 PPO 更新轮数 [假设]
REWARD_LAMBDA_STABLE = 0.1       # SPEC §3.6 λ_s 稳定性奖励 [假设] 原文未给
REWARD_LAMBDA_DIV = 0.1          # SPEC §3.6 λ_d 多样性奖励 [假设] 原文未给

FUSION_CKPT_VERSION = 8
# v0.3.8: Alpha bread 标准化口径变更, 融合模型也必须重训并隔离旧 ckpt。


def _ckpt_version_for_subspace(subspace: str) -> int:
    """Subspace ckpt 版本分流: pvo 只影响 Alpha, 避免无谓废弃 Beta/Theta 长训 ckpt."""
    return ALPHA_CKPT_VERSION if subspace == "alpha" else CKPT_VERSION


def _seq_len_for_subspace(subspace: str) -> int:
    return int(_SUBSPACE_CONFIG[subspace].get("seq_len") or SEQ_LEN)


def _market_feature_idxs_for_subspace(subspace: str) -> tuple[int, ...]:
    return ALPHA_MARKET_FEATURE_IDXS if subspace == "alpha" else ()


# ============================================================================
# 子空间配置 (factor_code → 训练/推理元信息)
# ============================================================================

# 各子空间: (n_features, is_timeseries, output_dim) — 用于模型构建 + ckpt 校验
_SUBSPACE_CONFIG = {
    "beta": {"n_features": BETA_N_FEATURES, "is_ts": True, "output_dim": BETA_OUTPUT_DIM, "seq_len": SEQ_LEN},
    "alpha": {
        "n_features": ALPHA_N_FEATURES,
        "is_ts": True,
        "output_dim": ALPHA_OUTPUT_DIM,
        "seq_len": ALPHA_SEQ_LEN,
        "config_tag": ALPHA_CONFIG_TAG,
    },
    "theta": {"n_features": THETA_N_FEATURES, "is_ts": False, "output_dim": THETA_OUTPUT_DIM},
}


# ============================================================================
# 日志 / json 工具
# ============================================================================

def _log(msg: str) -> None:
    line = f"[DTLC] {time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as fp:
            fp.write(line + "\n")
    except Exception:
        pass


def _json_safe(value):
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, (np.ndarray,)):
        return [_json_safe(v) for v in value.tolist()]
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    if isinstance(value, (Path,)):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


# ============================================================================
# 子空间编码器 — Beta_TCN (SPEC §4.1 ①, 📖 p11)
# ============================================================================

class _TCNBlock(nn.Module):
    """单个 TCN 块: 2 层因果膨胀卷积 + BatchNorm + ReLU + 残差. SPEC §3.2/§4.1 ①."""

    def __init__(self, channels: int, dilation: int, kernel_size: int = BETA_KERNEL_SIZE,
                 layers: int = BETA_TCN_LAYERS_PER_BLOCK, dropout: float = DROPOUT):
        super().__init__()
        self.layers = nn.ModuleList()
        for _ in range(layers):
            pad = (kernel_size - 1) * dilation  # 因果卷积左 padding
            self.layers.append(nn.ModuleDict({
                "conv": nn.Conv1d(channels, channels, kernel_size, padding=pad, dilation=dilation),
                "bn": nn.BatchNorm1d(channels),       # SPEC §3.2 BatchNorm (≠ Theta LayerNorm)
            }))
        self.pad = (kernel_size - 1) * dilation
        self.act = nn.ReLU()
        self.dropout = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (N, C, T)
        residual = x
        out = x
        for layer in self.layers:
            out = layer["conv"](out)
            out = out[:, :, : -self.pad] if self.pad > 0 else out  # 裁掉右侧 padding (因果)
            out = layer["bn"](out)
            out = self.act(out)
            out = self.dropout(out)
        # 📖 §1.1 p3: Block(X) = Activation(X + F(X)) — 残差求和后再过激活 (SPEC §4.1 ①, v0.3.0)
        return self.act(out + residual)


class _BetaTCNEncoder(nn.Module):
    """Beta 空间 TCN 编码器: 投影 → 2 TCN 块 (dilation 1,2) → 全局平均池化 → 32 维. SPEC §4.1 ①."""

    def __init__(self, n_features: int = BETA_N_FEATURES, channels: int = BETA_CHANNELS,
                 output_dim: int = BETA_OUTPUT_DIM):
        super().__init__()
        self.input_proj = nn.Linear(n_features, channels)  # 线性投影统一维度
        self.blocks = nn.ModuleList([
            _TCNBlock(channels, dilation=d) for d in BETA_TCN_DILATIONS
        ])
        self.output_proj = nn.Linear(channels, output_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (N, T, F)
        h = self.input_proj(x)              # (N, T, C)
        h = h.transpose(1, 2)               # (N, C, T) for Conv1d
        for block in self.blocks:
            h = block(h)
        h = h.mean(dim=2)                   # 全局平均池化 (压缩时间维) → (N, C)
        return self.output_proj(h)          # (N, output_dim)


# ============================================================================
# 子空间编码器 — Alpha_Transformer (SPEC §4.1 ②, 📖 p13)
# ============================================================================

class _SinusoidalPositionEncoding(nn.Module):
    """标准 sinusoidal 位置编码. PyTorch TransformerEncoderLayer 不内置该步骤。"""

    def __init__(self, d_model: int, max_len: int):
        super().__init__()
        position = torch.arange(max_len, dtype=torch.float32).unsqueeze(1)
        div_term = torch.exp(
            torch.arange(0, d_model, 2, dtype=torch.float32) * (-np.log(10000.0) / d_model)
        )
        pe = torch.zeros(max_len, d_model, dtype=torch.float32)
        pe[:, 0::2] = torch.sin(position * div_term)
        pe[:, 1::2] = torch.cos(position * div_term[: pe[:, 1::2].shape[1]])
        self.register_buffer("pe", pe.unsqueeze(0), persistent=False)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x + self.pe[:, : x.shape[1], :].to(dtype=x.dtype)


class _PerScaleTransformer(nn.Module):
    """单尺度 Transformer 编码 + 线性时间上采样到基准长度. SPEC §4.1 ②."""

    def __init__(self, n_features: int, d_model: int = ALPHA_D_MODEL,
                 n_heads: int = ALPHA_N_HEADS, n_layers: int = ALPHA_N_LAYERS,
                 upsample_base: int = ALPHA_UPSAMPLE_BASE, dropout: float = DROPOUT):
        super().__init__()
        self.upsample_base = upsample_base
        self.input_proj = nn.Linear(n_features, d_model)
        self.pos_encoding = _SinusoidalPositionEncoding(
            d_model, max_len=max(ALPHA_SEQ_LEN, upsample_base)
        )
        enc_layer = nn.TransformerEncoderLayer(
            d_model=d_model, nhead=n_heads, dim_feedforward=d_model * 2,
            dropout=dropout, batch_first=True,
        )
        self.encoder = nn.TransformerEncoder(enc_layer, num_layers=n_layers)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (N, scale_len, F) — 已截到当前尺度子序列
        h = self.input_proj(x)              # (N, scale_len, d_model)
        if ALPHA_POS_ENCODING:
            h = self.pos_encoding(h)        # 📖 §1.2: 加位置编码保留时序顺序
        h = self.encoder(h)                 # (N, scale_len, d_model)
        # 以 upsample_base 为基准对时间维线性上采样 (interpolate over time)
        h_t = h.transpose(1, 2)             # (N, d_model, scale_len)
        h_up = nn.functional.interpolate(
            h_t, size=self.upsample_base, mode="linear", align_corners=False,
        )                                   # (N, d_model, upsample_base)
        return h_up.transpose(1, 2)         # (N, upsample_base, d_model)


class _AlphaTransformerEncoder(nn.Module):
    """Alpha 空间多尺度 Transformer: 各尺度编码 + 上采样 + 门控融合 → 32 维. SPEC §4.1 ②."""

    def __init__(self, n_features: int = ALPHA_N_FEATURES, d_model: int = ALPHA_D_MODEL,
                 scales: tuple[int, ...] = ALPHA_SCALES, output_dim: int = ALPHA_OUTPUT_DIM):
        super().__init__()
        self.scales = scales
        self.per_scale = nn.ModuleList([
            _PerScaleTransformer(n_features, d_model=d_model, upsample_base=ALPHA_UPSAMPLE_BASE)
            for _ in scales
        ])
        # 可学习门控权重 (每尺度一个标量门, 跨尺度 softmax 归一)
        self.gate = nn.Parameter(torch.zeros(len(scales)))
        self.output_proj = nn.Linear(d_model, output_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (N, T=ALPHA_SEQ_LEN, F) — 全序列; 各尺度截取末端 scale_len 子序列
        zs = []
        for scale, enc in zip(self.scales, self.per_scale):
            sub = x[:, -scale:, :]          # 截取最近 scale 天子序列
            z = enc(sub)                    # (N, upsample_base, d_model)
            zs.append(z)
        stacked = torch.stack(zs, dim=0)    # (S, N, base, d_model)
        g = torch.softmax(self.gate, dim=0).view(-1, 1, 1, 1)
        fused = (g * stacked).sum(dim=0)    # (N, base, d_model) 门控加权和
        pooled = fused.mean(dim=1)          # 时间维平均 → (N, d_model)
        return self.output_proj(pooled)     # (N, output_dim)


# ============================================================================
# 子空间编码器 — Theta_ResMLP (GRN) (SPEC §4.1 ③, 📖 p16)
# ============================================================================

class _GatedResidualBlock(nn.Module):
    """门控残差块 (GRN): 主路径 ELU·ELU + 门控 σ + 残差 + LayerNorm. SPEC §4.1 ③."""

    def __init__(self, dim: int):
        super().__init__()
        self.fc1 = nn.Linear(dim, dim)
        self.fc2 = nn.Linear(dim, dim)
        self.gate = nn.Linear(dim, dim)
        self.norm = nn.LayerNorm(dim)        # SPEC §3.2 备注: Theta GRN 用 LayerNorm (≠ TCN BatchNorm)
        self.act = nn.ELU()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.fc1(x)                      # 主路径 x̃ = W1 x + b1 (📖 §1.3 p6-7 无激活; v0.3.0 修正)
        s = self.act(self.fc2(h))            # s = ELU(W2 x̃ + b2)
        g = torch.sigmoid(self.gate(x))      # 门控 g = σ(Wg x + bg)
        return self.norm(s * g + x)          # 残差 + LayerNorm


class _ThetaResMLPEncoder(nn.Module):
    """Theta 空间门控残差 MLP: 8→32 投影 + 2 GRN 块 + Linear+Tanh → 32 维. SPEC §4.1 ③."""

    def __init__(self, n_features: int = THETA_N_FEATURES, proj_dim: int = THETA_INPUT_PROJ_DIM,
                 n_blocks: int = THETA_GRN_BLOCKS, output_dim: int = THETA_OUTPUT_DIM):
        super().__init__()
        self.input_proj = nn.Linear(n_features, proj_dim)
        self.blocks = nn.ModuleList([_GatedResidualBlock(proj_dim) for _ in range(n_blocks)])
        self.output = nn.Linear(proj_dim, output_dim)
        self.out_act = nn.Tanh()             # SPEC §3.4 输出层 Linear+Tanh

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (N, F) 截面特征, 无时序维
        h = self.input_proj(x)
        for block in self.blocks:
            h = block(h)
        return self.out_act(self.output(h))  # (N, output_dim)


# ============================================================================
# 子空间监督模型 (encoder + 预测头, 损失 1-IC) — r1 独立训练
# ============================================================================

class _SubspaceModel(nn.Module):
    """子空间编码器 + 线性预测头 (encoder → 32 维 → 标量收益预测). r1 独立监督训练.

    r2/r3 融合时, encoder 部分被复用 (联合训练), 此处的 pred_head 仅 r1 独立评估用。
    """

    def __init__(self, subspace: str):
        super().__init__()
        cfg = _SUBSPACE_CONFIG[subspace]
        if subspace == "beta":
            self.encoder = _BetaTCNEncoder()
        elif subspace == "alpha":
            self.encoder = _AlphaTransformerEncoder()
        elif subspace == "theta":
            self.encoder = _ThetaResMLPEncoder()
        else:
            raise ValueError(f"未知子空间: {subspace}")
        self.pred_head = nn.Linear(cfg["output_dim"], 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        emb = self.encoder(x)                # (N, 32)
        return self.pred_head(emb).squeeze(-1)  # (N,)

    def encode(self, x: torch.Tensor) -> torch.Tensor:
        return self.encoder(x)               # (N, 32) — r2/r3 融合复用


# ============================================================================
# 损失函数 (SPEC §3.1 loss_main = 1 - IC)
# ============================================================================

def _soft_ic_loss(pred: torch.Tensor, label: torch.Tensor) -> torch.Tensor:
    """1 - IC 损失 (SPEC §3.1 / §4.5). 用 Pearson IC on standardized (近似 rank IC)."""
    valid = torch.isfinite(pred) & torch.isfinite(label)
    if valid.sum() < 10:
        return pred.sum() * 0.0  # 退化: 0 梯度占位
    p = pred[valid]
    y = label[valid]
    p = (p - p.mean()) / (p.std() + 1e-8)
    y = (y - y.mean()) / (y.std() + 1e-8)
    ic = (p * y).mean()
    return 1.0 - ic


def _eval_rank_ic(pred: np.ndarray, y: np.ndarray) -> float:
    """RankIC 用于早停验证."""
    mask = np.isfinite(pred) & np.isfinite(y)
    if mask.sum() < 30:
        return np.nan
    a = pd.Series(pred[mask]).rank(pct=True).to_numpy()
    b = pd.Series(y[mask]).rank(pct=True).to_numpy()
    if np.nanstd(a) <= 1e-12 or np.nanstd(b) <= 1e-12:
        return np.nan
    return float(np.corrcoef(a, b)[0, 1])


# ============================================================================
# 数据预处理 (SPEC §3.1 标准化口径)
# ============================================================================

def _as_float(frame: pd.DataFrame) -> pd.DataFrame:
    """转 float32 + 确保 DatetimeIndex (matrix 行情/财务字段)."""
    if all(pd.api.types.is_numeric_dtype(dt) for dt in frame.dtypes):
        out = frame.astype("float32", copy=False)
    else:
        out = frame.apply(pd.to_numeric, errors="coerce").astype("float32", copy=False)
    if not isinstance(out.index, pd.DatetimeIndex):
        out = out.copy()
        out.index = pd.to_datetime(out.index)
    return out


def _safe_ratio(a: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:
    return (a / b.replace(0, np.nan)).replace([np.inf, -np.inf], np.nan)


def _common_symbols(frames: list[pd.DataFrame]) -> list[str]:
    if not frames:
        return []
    common = set(frames[0].columns)
    for f in frames[1:]:
        common = common & set(f.columns)
    return sorted(common)


def _ts_normalize(panel: np.ndarray) -> np.ndarray:
    """时序标准化: 与序列最后时间步比值 (SPEC §3.1 ts_norm=last_step_ratio).

    panel: (T, N, F). 基准是末端 T (不含未来, PIT 安全 SPEC §9 P1)。
    末端 ≈0 或比值病态 (|ratio| > TS_RATIO_CAP) 时退化为**差值** (panel - last, 末端锚 0)。
    ★ v0.3.1 修正: 原实现 fallback 误退回原始值 (与 docstring "差值" 不符), 混入特征原生量纲
    (pvo 等量纲可达 1e5, 比值可达 1e30+ 的"有限"值) → float32 截面统计溢出 → r2 alpha
    2009-2018 训练发散 (val_ic=NaN) 的根因之一。
    """
    # ★ v0.3.4: 单一比值口径。去除 v0.3.1 的 diff/ratio 逐元素混尺度 fallback —— 该 fallback 在
    #   同截面内混入 ratio(无量纲)+diff(量纲), 污染下游 zscore 统计 (r2 确认偏差 rounds/r2 ALIGN §1.3#3)。
    #   末端≈0 的数值病态改由对分母 |last| 设下限 eps(保号) 承接: 全特征始终走比值, 不再混 diff。
    last = panel[-1:, :, :]                  # (1, N, F) 末端时间步
    sign = np.sign(last)
    sign = np.where(sign == 0, 1.0, sign)
    denom = np.where(np.abs(last) < 1e-6, sign * 1e-6, last)  # |分母| 下限 eps, 保号
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = panel / denom
    ratio = np.clip(ratio, -TS_RATIO_CAP, TS_RATIO_CAP)       # 统一溢出护栏 (非尺度切换)
    return np.nan_to_num(ratio, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


def _cs_zscore(arr: np.ndarray) -> np.ndarray:
    """截面 zscore (研报 §2 p11: 时序特征截面标准化 = 均值/标准差, **无去极值**). arr: (..., N, F) 在 N 维标准化.

    ★ v0.3.4: 移除 v0.3.1 对时序特征的 ±3σ winsorize —— 研报 p11 "去极值仅限基本面特征",
    时序特征只做纯 zscore; ±3σ 削平 alpha 重尾特征(pvo/rvr/liq)的截面极值、削 transformer
    分辨力 (r2 确认偏差 rounds/r2 ALIGN §1.3#2)。数值稳定改由 float64 统计 + std>1e-8 兜底
    + ±20σ 纯溢出护栏(远超任何真实尾部, 不削信号) 承担。
    """
    a = arr.astype(np.float64)
    mean = np.nanmean(a, axis=-2, keepdims=True)
    std = np.nanstd(a, axis=-2, keepdims=True)
    std = np.where(np.isfinite(std) & (std > 1e-8), std, 1.0)
    mean = np.where(np.isfinite(mean), mean, 0.0)
    out = (a - mean) / std
    out = np.clip(out, -20.0, 20.0)   # 纯溢出护栏 (防 float32 溢出/NaN 发散, 非 winsorize)
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


def _cs_zscore_preserve_features(arr: np.ndarray, preserve_feature_idxs: tuple[int, ...] = ()) -> np.ndarray:
    """截面 zscore, 但保留指定特征列的时序归一化值.

    PINN80 的 bread 是全市场同日常数, 复制到个股截面后没有 N 维差异; 普通 zscore 会把该列抹为 0。
    默认 DTLC60 不含 bread, preserve_feature_idxs 为空时完全等价于 _cs_zscore。
    """
    out = _cs_zscore(arr)
    if not preserve_feature_idxs:
        return out
    out = out.copy()
    for idx in preserve_feature_idxs:
        if -out.shape[-1] <= idx < out.shape[-1]:
            out[..., idx] = np.nan_to_num(arr[..., idx], nan=0.0, posinf=0.0, neginf=0.0)
    return out.astype(np.float32, copy=False)


def _norm_seq_input(panel: np.ndarray, i: int, cache: dict | None, *, seq_len: int = SEQ_LEN,
                    preserve_feature_idxs: tuple[int, ...] = ()) -> np.ndarray:
    """归一化时序输入 → (N, seq_len, F)。

    归一化结果 epoch 不变 → 跨 epoch 查表复用 (v0.3.1 工程优化, 数值与逐步现算完全一致;
    消除每 epoch 重复 CPU 归一化造成的 GPU 空挡)。cache=None 时退化为现算。
    """
    cache_key = (i, preserve_feature_idxs) if preserve_feature_idxs else i
    if cache is not None:
        out = cache.get(cache_key)
        if out is not None:
            return out
    out = np.transpose(
        _cs_zscore_preserve_features(
            _ts_normalize(panel[i - seq_len + 1: i + 1]),
            preserve_feature_idxs,
        ),
        (1, 0, 2),
    )
    if cache is not None:
        cache[cache_key] = out
    return out


def _seq_cache_or_none(panel: np.ndarray, n_idxs: int, tag: str, *, seq_len: int = SEQ_LEN) -> dict | None:
    """按内存预估决定是否启用 seq 输入缓存 (超 SEQ_CACHE_GB 退化现算)。"""
    est_gb = n_idxs * panel.shape[1] * seq_len * panel.shape[2] * 4 / 1e9
    if est_gb <= SEQ_CACHE_GB:
        return {}
    _log(f"{tag}: seq 缓存预估 {est_gb:.1f}GB 超上限 {SEQ_CACHE_GB}GB, 退化为逐步现算")
    return None


def _winsorize_zscore_cs(arr: np.ndarray, n_sigma: float = 3.0) -> np.ndarray:
    """基本面截面 winsorize (3σ) + zscore (SPEC §3.1 fund_norm). arr: (N, F)."""
    mean = np.nanmean(arr, axis=0, keepdims=True)
    std = np.nanstd(arr, axis=0, keepdims=True)
    std = np.where(np.isfinite(std) & (std > 1e-8), std, 1.0)
    lo, hi = mean - n_sigma * std, mean + n_sigma * std
    clipped = np.clip(arr, lo, hi)
    out = (clipped - mean) / std
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


# ============================================================================
# 特征构造 — Beta 空间 5 市场量价特征 (SPEC §4.4.1 / 表1)
# ============================================================================

def _rolling_corr(df: pd.DataFrame, other, window: int, min_periods: int) -> pd.DataFrame:
    """滚动相关系数: df 每列与 other 的 rolling corr。

    other 为 Series 时与每列配对; 为同构 DataFrame 时逐列配对 (pandas pairwise 语义,
    窗口内任一侧 NaN 的样本对被剔除)。
    """
    if isinstance(other, pd.Series):
        other = other.reindex(df.index)
    return df.rolling(window, min_periods=min_periods).corr(other)


def _build_beta_features(data: dict) -> tuple[list[pd.DataFrame], list[str]]:
    """Beta 5 特征 (beta_mkt / beta_vol / beta_liq / beta_size / beta_sent).

    📖 表1 p11 "特征计算方法"列逐项实现 (SPEC §4.1 ⓪, v0.3.0)。市场基准 = 中证全指 000985。
    v0.2.x 按助记符臆测公式 (r1 align 全线 IC 偏低根因), v0.3.0 按原文修正。
    """
    close = _as_float(data[CLOSE])
    turnover = _as_float(data[TURNOVER])
    circ_mv = _as_float(data[CIRC_MV])
    idx_close = _as_float(data[INDEX_CLOSE])
    idx_turn = _as_float(data[INDEX_TURNOVER])

    stock_ret = np.log(_safe_ratio(close, close.shift(1)))
    idx_ret = np.log(_safe_ratio(idx_close, idx_close.shift(1)))
    mkt_ret = (idx_ret[INDEX_SYMBOL] if INDEX_SYMBOL in idx_ret.columns else idx_ret.iloc[:, 0])
    mkt_ret = mkt_ret.reindex(stock_ret.index)
    mkt_turn = (idx_turn[INDEX_SYMBOL] if INDEX_SYMBOL in idx_turn.columns else idx_turn.iloc[:, 0])
    mkt_turn = mkt_turn.reindex(turnover.index)

    # beta_mkt: 个股 60 日收益率与市场收益率相关系数 (📖 表1#1)
    f_mkt = _rolling_corr(stock_ret, mkt_ret, 60, 20)
    # beta_vol: 个股 20 日波动率 / 市场 20 日波动率 (📖 表1#2)
    mkt_vol20 = mkt_ret.rolling(20, min_periods=5).std()
    f_vol = stock_ret.rolling(20, min_periods=5).std().div(mkt_vol20 + 1e-12, axis=0)
    # beta_liq: 个股换手率变化与市场换手率的 60 日相关系数 (📖 表1#3; "变化"施加个股侧, SPEC §4.4 消歧)
    f_liq = _rolling_corr(turnover.diff(1), mkt_turn, 60, 20)
    # beta_size: 截面流通市值分位数 (📖 表1#4)
    f_size = circ_mv.rank(axis=1, pct=True)
    # beta_sent: 个股收益率与市场 20 日波动率的 60 日相关系数 (📖 表1#5)
    f_sent = _rolling_corr(stock_ret, mkt_vol20, 60, 20)

    frames = [f_mkt, f_vol, f_liq, f_size, f_sent]  # 5 特征
    symbols = _common_symbols(frames)
    return frames, symbols


# ============================================================================
# 特征构造 — Alpha 空间 13/14 量价特征 (SPEC §4.4 / 表3, PINN 去 bread; PINN80 消融可加 bread)
# ============================================================================

def _build_alpha_features(data: dict) -> tuple[list[pd.DataFrame], list[str]]:
    """Alpha 13/14 量价特征 (pvo/sse/liq/skew/gap/vts/vcll/rvr/csl/rev/vclb/kurtosis/lip[/bread]).

    📖 表3 p13 "特征计算方法"列逐项实现 (SPEC §4.1 ⓪, v0.3.0)。
    v0.2.x 因未转录表3公式列而按助记符臆测 (r1 align 全线 IC 偏低根因), v0.3.0 按原文修正。
    价格用复权价 (时序标准化取与最后时间步比值, 窗口内复权因子近似常数)。
    v0.3.8: PINN80 消融可通过 AQH_DTLC_ALPHA_INCLUDE_BREAD=1 加入 PINN 第14项 bread,
    且 bread 作为市场级同日常数跳过截面去均值。
    """
    open_ = _as_float(data[OPEN])
    close = _as_float(data[CLOSE])
    volume = _as_float(data[VOLUME])

    ret1 = np.log(_safe_ratio(close, close.shift(1)))
    vol_ma20 = volume.rolling(20, min_periods=5).mean()
    ret_std20 = ret1.rolling(20, min_periods=10).std()

    close_ema5 = close.ewm(span=5, adjust=False).mean()
    f_pvo = (close - close_ema5).div(vol_ma20 + 1e-8)                                # 表3#1: (close_T-EMA5(close)_T)/MA20(vol)
    f_sse = (close.rolling(20, min_periods=5).max()
             - close.rolling(20, min_periods=5).min()).div(vol_ma20 + 1e-8)         # 表3#2: (max20-min20)(close)/MA20(vol)
    f_liq = volume.diff(1).abs().div(volume.rolling(20, min_periods=5).std() + 1e-8)  # 表3#3: |Δvol|/std20(vol)
    f_skew = ret1.rolling(20, min_periods=10).skew()                                 # 表3#4
    f_gap = _safe_ratio(open_ - close.shift(1), close.shift(1))                      # 表3#5: (open_T-close_{T-1})/close_{T-1} (v0.3.0 修正)
    f_vts = ret1.rolling(10, min_periods=5).std().div(
        ret1.rolling(30, min_periods=10).std() + 1e-12)                             # 表3#6: std10(ret)/std30(ret)
    f_vcll = _safe_ratio(volume, vol_ma20)                                           # 表3#7: vol/MA20(vol)
    f_rvr = ret1.div(ret_std20 + 1e-12)                                              # 表3#8: ret_T/std20(ret)
    f_csl = _safe_ratio(close, close.rolling(60, min_periods=20).mean()) - 1.0       # 表3#9: close/MA60-1
    f_rev = _rolling_corr(ret1, ret1.shift(1), 20, 10)                               # 表3#10: 20日 lag-1 自相关
    f_vclb = ret1.rolling(5, min_periods=3).std().div(ret_std20 + 1e-12)             # 表3#11: std5(ret)/std20(ret)
    f_kurt = ret1.rolling(20, min_periods=10).kurt()                                 # 表3#12
    f_lip = f_liq + f_liq.shift(1) + f_liq.shift(2)                                  # 表3#13: 连三日 liq 求和 [假设: 等权]

    frames = [f_pvo, f_sse, f_liq, f_skew, f_gap, f_vts, f_vcll,
              f_rvr, f_csl, f_rev, f_vclb, f_kurt, f_lip]  # 13 特征
    if ALPHA_INCLUDE_BREAD:
        valid = ret1.notna()
        up = (ret1 > 0).where(valid).sum(axis=1)
        down = (ret1 < 0).where(valid).sum(axis=1)
        total = valid.sum(axis=1).replace(0, np.nan)
        breadth = ((up - down) / total).astype("float32")
        f_bread = pd.DataFrame(
            np.repeat(breadth.to_numpy(dtype=np.float32)[:, None], close.shape[1], axis=1),
            index=close.index,
            columns=close.columns,
        )
        frames.append(f_bread)                                                       # PINN 表1#14: bread
    symbols = _common_symbols(frames)
    return frames, symbols


# ============================================================================
# 特征构造 — Theta 空间 8 基本面截面特征 (SPEC §4.4 / 表6)
# ============================================================================

def _build_theta_features(data: dict) -> tuple[list[pd.DataFrame], list[str]]:
    """Theta 8 基本面特征 (pe/pb/roemeantostd/dividendyield/roemom/epsyoy/operatingprofit/roic). 📖 表6.

    截面特征 (无时序卷积), calc 取末端截面。roe/eps 单季统计量用 biz_date 序列 (PIT)。
    """
    pe = _as_float(data[PE])
    pb = _as_float(data[PB])
    roe_q = _as_float(data[ROE_Q])
    div_yield = _as_float(data[DIV_YIELD])
    eps_q = _as_float(data[EPS_Q])
    op_profit = _as_float(data[OP_PROFIT_Q])
    op_revenue = _as_float(data[OP_REVENUE_Q])
    roic_q = _as_float(data[ROIC_Q])

    f_pe = pe
    f_pb = pb
    # roemeantostd: 过去 3 年 (12 单季) roe 均值 / 标准差 (📖 表6, §4.4)
    roe_mean = roe_q.rolling(12, min_periods=4).mean()
    roe_std = roe_q.rolling(12, min_periods=4).std()
    f_roe_meantostd = _safe_ratio(roe_mean, roe_std)
    f_div = div_yield
    # roemom: roe 环比 (单季环比变化)
    f_roe_mom = roe_q - roe_q.shift(1)
    # epsyoy: eps 单季同比 (-4Q)
    f_eps_yoy = _safe_ratio(eps_q - eps_q.shift(4), eps_q.shift(4).abs())
    # operatingprofit: 营业利润率 = 营业利润 / 营业收入
    f_op = _safe_ratio(op_profit, op_revenue)
    f_roic = roic_q

    frames = [f_pe, f_pb, f_roe_meantostd, f_div, f_roe_mom, f_eps_yoy, f_op, f_roic]  # 8 特征
    symbols = _common_symbols(frames)
    return frames, symbols


# ============================================================================
# Panel 构建 (SPEC §4.2 build_ts_panel / build_cs_panel)
# ============================================================================

def _stack_ts_panel(frames: list[pd.DataFrame], symbols: list[str],
                    bar_date: pd.Timestamp) -> tuple[np.ndarray, pd.Index]:
    """时序特征 → (T, N, F) panel + dates, 切到 bar_date 之前 (PIT)."""
    dates = frames[0].index
    for f in frames[1:]:
        dates = dates.intersection(f.index)
    dates = dates[pd.to_datetime(dates) <= pd.Timestamp(bar_date)]
    aligned = [
        f.reindex(index=dates, columns=symbols).to_numpy(dtype=np.float32) for f in frames
    ]
    panel = np.stack(aligned, axis=-1)       # (T, N, F)
    return panel, dates


def _build_ts_input_for_bar(frames: list[pd.DataFrame], symbols: list[str],
                            bar_date: pd.Timestamp, *, seq_len: int = SEQ_LEN,
                            preserve_feature_idxs: tuple[int, ...] = ()) -> np.ndarray | None:
    """构造当前 bar 的时序输入 (N, seq_len, F), 经时序标准化 + 截面 zscore.

    Beta/Alpha 用。返回末端 seq_len 窗口 (PIT 安全, 全 ≤ bar_date)。
    """
    panel, dates = _stack_ts_panel(frames, symbols, bar_date)
    if panel.shape[0] < seq_len:
        return None
    seq = panel[-seq_len:]                    # (seq_len, N, F) 末端窗口
    seq = _ts_normalize(seq)                  # 时序标准化 (与末端比值)
    seq = _cs_zscore_preserve_features(seq, preserve_feature_idxs)  # 截面 zscore; 市场级特征例外保留
    return np.transpose(seq, (1, 0, 2))       # (N, seq_len, F)


def _build_cs_input_for_bar(frames: list[pd.DataFrame], symbols: list[str],
                            bar_date: pd.Timestamp) -> np.ndarray | None:
    """构造当前 bar 的截面输入 (N, F), winsorize + zscore. Theta 用。"""
    dates = frames[0].index
    for f in frames[1:]:
        dates = dates.intersection(f.index)
    dates = dates[pd.to_datetime(dates) <= pd.Timestamp(bar_date)]
    if len(dates) == 0:
        return None
    last_date = dates[-1]
    arr = np.stack([
        f.reindex(index=[last_date], columns=symbols).to_numpy(dtype=np.float32)[0] for f in frames
    ], axis=-1)                               # (N, F)
    return _winsorize_zscore_cs(arr)


def _label_future_ret(close_adj: pd.DataFrame, idx: int, symbols: list[str],
                      horizon: int = LABEL_HORIZON) -> np.ndarray:
    """标签 = T+1 ~ T+horizon 累计收益 (SPEC §4.3). 仅训练集; calc 推理不调用 (P0)."""
    if idx + horizon >= len(close_adj):
        return np.full(len(symbols), np.nan, dtype=np.float32)
    p0 = close_adj.iloc[idx].reindex(symbols)
    p1 = close_adj.iloc[idx + horizon].reindex(symbols)
    y = (p1 / p0.replace(0, np.nan) - 1.0).replace([np.inf, -np.inf], np.nan)
    return y.to_numpy(dtype=np.float32)


def _label_future_ret_series(close_adj: pd.DataFrame, idx: int, symbols: list[str],
                             horizon: int = LABEL_HORIZON) -> np.ndarray:
    """未来 horizon 日逐日对数收益序列 (N, horizon), 供 InfoNCE 按研报本义算两股收益序列相关。

    研报 p18: 正/负样本对基于"两股未来20日收益率相关系数"(有界[-1,1]), 需逐日序列而非单标量累计。
    仅训练集可见 (含未来信息); calc 推理不调用 (P0)。
    """
    if idx + horizon >= len(close_adj):
        return np.full((len(symbols), horizon), np.nan, dtype=np.float32)
    window = close_adj.iloc[idx: idx + horizon + 1].reindex(columns=symbols)  # (H+1, N)
    w = window.to_numpy(dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        logret = np.log(w[1:] / w[:-1])            # (H, N) 逐日对数收益
    logret = np.where(np.isfinite(logret), logret, np.nan)
    return logret.T.astype(np.float32)             # (N, H)


# ============================================================================
# Checkpoint 持久化 (rnn r1 经验: serving_period + scaler 元信息)
# ============================================================================

def _ckpt_path(subspace: str, serving_year: int) -> Path:
    return CHECKPOINT_DIR / subspace / f"year_{serving_year}.pt"


def _serving_period_meta(serving_year: int) -> dict:
    """serving_period 显式元信息 ([[ml_checkpoint_serving_lifecycle]])."""
    train_asof = pd.Timestamp(f"{serving_year - 1}-12-31")
    label_cutoff = train_asof - pd.Timedelta(days=LABEL_HORIZON * 2)
    return {
        "serving_start": f"{serving_year}-01-01",
        "serving_end": f"{serving_year}-12-31",
        "train_asof": train_asof.strftime("%Y-%m-%d"),
        "label_cutoff": label_cutoff.strftime("%Y-%m-%d"),
    }


def _save_ckpt(model: nn.Module, subspace: str, serving_year: int, meta: dict,
               symbols: list[str] | None = None) -> Path:
    path = _ckpt_path(subspace, serving_year)
    path.parent.mkdir(parents=True, exist_ok=True)
    period = _serving_period_meta(serving_year)
    cfg = _SUBSPACE_CONFIG[subspace]
    seq_len = _seq_len_for_subspace(subspace) if cfg["is_ts"] else None
    payload = {
        "ckpt_version": _ckpt_version_for_subspace(subspace),
        "ensemble_seed": ENSEMBLE_SEED if ENSEMBLE_SEED is not None else "legacy0",
        "subspace": subspace,
        "state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
        "serving_year": int(serving_year),
        "n_features": cfg["n_features"],
        "is_ts": cfg["is_ts"],
        "output_dim": cfg["output_dim"],
        "seq_len": seq_len,
        "symbols": list(symbols) if symbols is not None else None,
        "best_val_ic": meta.get("best_val_ic"),
        "epochs_ran": meta.get("epochs_ran"),
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        **period,
    }
    if subspace == "alpha":
        payload.update({
            "alpha_config_tag": ALPHA_CONFIG_TAG,
            "alpha_scales": list(ALPHA_SCALES),
            "alpha_upsample_base": ALPHA_UPSAMPLE_BASE,
            "alpha_include_bread": ALPHA_INCLUDE_BREAD,
            "alpha_market_feature_idxs": list(ALPHA_MARKET_FEATURE_IDXS),
            "alpha_pos_encoding": ALPHA_POS_ENCODING,
        })
    tmp = path.with_suffix(".pt.tmp")
    torch.save(payload, tmp)
    tmp.replace(path)
    return path


def _load_ckpt(subspace: str, serving_year: int, *, current_t: pd.Timestamp | None = None,
               strict_pit: bool = False) -> nn.Module | None:
    """加载子空间 checkpoint. 不存在/PIT 校验失败返 None."""
    path = _ckpt_path(subspace, serving_year)
    if not path.exists():
        return None
    try:
        payload = torch.load(path, map_location="cpu", weights_only=False)
    except TypeError:
        payload = torch.load(path, map_location="cpu")
    # v0.3.0: ckpt 版本校验 — 特征公式/架构变更后旧 ckpt state_dict 键不变会静默加载, 必须按版本拒绝 → 触发重训
    expected_version = _ckpt_version_for_subspace(subspace)
    if payload.get("ckpt_version") != expected_version:
        _log(f"ckpt 版本不符 {subspace}/{serving_year}: {payload.get('ckpt_version')} != {expected_version}, 视为缺失")
        return None
    cfg = _SUBSPACE_CONFIG[subspace]
    if payload.get("n_features") is not None and int(payload.get("n_features")) != int(cfg["n_features"]):
        _log(f"ckpt 特征数不符 {subspace}/{serving_year}: {payload.get('n_features')} != {cfg['n_features']}, 视为缺失")
        return None
    if cfg["is_ts"]:
        expected_seq = _seq_len_for_subspace(subspace)
        if payload.get("seq_len") is not None and int(payload.get("seq_len")) != expected_seq:
            _log(f"ckpt seq_len 不符 {subspace}/{serving_year}: {payload.get('seq_len')} != {expected_seq}, 视为缺失")
            return None
    if strict_pit and current_t is not None:
        ss, se = payload.get("serving_start"), payload.get("serving_end")
        if ss and se:
            ct = pd.Timestamp(current_t)
            if ct < pd.Timestamp(ss) or ct > pd.Timestamp(se):
                _log(f"ckpt bypass {subspace}/{serving_year}: serving={ss}..{se} current={ct.date()}")
                return None
    model = _SubspaceModel(subspace)
    model.load_state_dict(payload["state_dict"])
    model.eval()
    return model


# in-process cache (同 calc round 内复用 + leakage 防护)
_MODEL_CACHE: dict[tuple, nn.Module] = {}
_MODEL_READY_FROM: dict[tuple, pd.Timestamp] = {}  # SPEC §9 #3 防 cache 跨年污染


# ============================================================================
# 训练循环 (SPEC §4.6 walk-forward; r1 子空间独立监督, 损失 1-IC)
# ============================================================================

def _train_window_indices(dates: pd.Index, serving_year: int, *, seq_len: int = SEQ_LEN) -> tuple[list[int], list[int]]:
    """walk-forward: train/val = [serving_year-10, serving_year-1] 内 80:20, 标签前视 ≤ 上年末.

    SPEC §3.1 训练 10 年 + 80:20 划分; 标签 horizon 前视须 ≤ train_asof (PIT, SPEC §9)。
    """
    date_arr = pd.to_datetime(dates)
    years = date_arr.year.to_numpy()
    train_asof = pd.Timestamp(f"{serving_year - 1}-12-31")
    # 有效 idx: 能构成 seq_len + 标签前视 ≤ train_asof; 5 天采样 stride
    valid = []
    for i in range(seq_len - 1, len(dates) - LABEL_HORIZON):
        if i % SAMPLE_STRIDE != 0:
            continue
        if (serving_year - TRAIN_HISTORY_YEARS) <= years[i] <= serving_year - 1:
            # 标签末端 ≤ train_asof (PIT)
            if pd.Timestamp(date_arr[i + LABEL_HORIZON]) <= train_asof:
                valid.append(i)
    if not valid:
        return [], []
    n_val = max(1, int(len(valid) * VAL_FRACTION))
    return valid[:-n_val], valid[-n_val:]


ENSEMBLE_SEED = os.environ.get("AQH_DTLC_SEED")  # v0.3.2: 未设 → legacy 固定 seed(0); 设 n → 多 seed 融合成员


def _seed_training(serving_year: int) -> None:
    """训练 RNG 初始化 (v0.3.2 多 seed 融合, 借鉴华源多 seed 融合经验 [用户决策 2026-07-02]).

    - legacy (AQH_DTLC_SEED 未设): 固定 seed(0) — 与 r2 基线口径逐位一致, 在跑链不受影响
    - ensemble: seed = 42 + n + serving_year*100 — 本项目为分年 walk-forward 模型, 逐年错开
    """
    if ENSEMBLE_SEED is None:
        random.seed(0); np.random.seed(0); torch.manual_seed(0)
        return
    s = 42 + int(ENSEMBLE_SEED) + serving_year * 100
    random.seed(s); np.random.seed(s); torch.manual_seed(s)


def _train_subspace_seed(
    subspace: str, serving_year: int,
    frames: list[pd.DataFrame], symbols: list[str], close_adj: pd.DataFrame,
    dates: pd.Index, train_idxs: list[int], val_idxs: list[int],
) -> tuple[nn.Module, dict]:
    """训练单子空间监督模型 (encoder + pred_head, 损失 1-IC)."""
    _seed_training(serving_year)

    is_ts = _SUBSPACE_CONFIG[subspace]["is_ts"]
    model = _SubspaceModel(subspace).to(DEVICE)
    opt = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)

    # 预构整段 panel (时序) 或保留 frames (截面) — 截面逐 idx 取末端截面
    if is_ts:
        ts_panel, ts_dates = _stack_ts_panel(frames, symbols, dates[-1])
        seq_len = _seq_len_for_subspace(subspace)
        preserve_feature_idxs = _market_feature_idxs_for_subspace(subspace)
    else:
        seq_len = SEQ_LEN
        preserve_feature_idxs = ()

    label_cache: dict[int, np.ndarray] = {}
    series_cache: dict[int, np.ndarray] = {}   # v0.3.4: 未来收益序列缓存 (InfoNCE 真相关用)
    # ★ v0.3.1: 归一化输入 epoch 不变 → 缓存查表, 消除每 epoch CPU 重算的 GPU 空挡
    seq_cache = _seq_cache_or_none(
        ts_panel, len(train_idxs) + min(20, len(val_idxs)), f"{subspace} y={serving_year}", seq_len=seq_len,
    ) if is_ts else None
    # ★ v0.3.3: epoch 级断点缓存 — 中断后从断点年份的断点 epoch 热启动 (同 RL v0.2.1 范式)
    cache_path = _ckpt_path(subspace, serving_year).with_suffix(".epoch_cache.pt")
    start_epoch, best_state, best_ic, patience = _load_epoch_cache(
        cache_path, model, opt,
        expected_version=_ckpt_version_for_subspace(subspace),
        require_version=(subspace == "alpha"),
    )
    epochs_ran = start_epoch

    for epoch in range(start_epoch, MAX_EPOCHS):
        epochs_ran = epoch + 1
        model.train()
        order = list(train_idxs)
        random.shuffle(order)
        for i in order:
            y = label_cache.get(i)
            if y is None:
                y = _label_future_ret(close_adj, i, symbols, LABEL_HORIZON)
                label_cache[i] = y
            valid = np.flatnonzero(np.isfinite(y))
            if len(valid) < MIN_TRAIN_STOCKS:
                continue
            # 构造输入 (batch = 当日截面个股, SPEC §3.1 batch_mode=cross_section)
            if is_ts:
                if i - seq_len + 1 < 0:
                    continue
                x_np = _norm_seq_input(
                    ts_panel, i, seq_cache, seq_len=seq_len,
                    preserve_feature_idxs=preserve_feature_idxs,
                )[valid]  # (n_valid, seq_len, F)
            else:
                last_date = dates[i]
                arr = np.stack([
                    f.reindex(index=[last_date], columns=symbols).to_numpy(dtype=np.float32)[0]
                    for f in frames
                ], axis=-1)
                x_np = _winsorize_zscore_cs(arr)[valid]    # (n_valid, F)
            x = torch.from_numpy(x_np).to(DEVICE)
            y_t = torch.from_numpy(y[valid]).to(DEVICE)
            opt.zero_grad(set_to_none=True)
            emb = model.encode(x)                        # (n, 32) 子空间编码
            pred = model.pred_head(emb).squeeze(-1)      # (n,)
            loss = _soft_ic_loss(pred, y_t)
            # ★ v0.3.4: 各子空间内 InfoNCE (研报 §1.4 对比学习; 修正后按未来收益序列真相关构造正负对)
            if CONTRAST_IN_SUBSPACE:
                ys = series_cache.get(i)
                if ys is None:
                    ys = _label_future_ret_series(close_adj, i, symbols, LABEL_HORIZON)
                    series_cache[i] = ys
                ys_t = torch.from_numpy(ys[valid]).to(DEVICE)
                loss = loss + LAMBDA_CONTRAST * _infonce_loss(emb, ys_t)
            loss.backward()
            nn.utils.clip_grad_value_(model.parameters(), GRAD_CLIP)
            opt.step()

        # 验证 (RankIC)
        val_ic = _eval_subspace_val(model, subspace, frames, symbols, close_adj, dates,
                                    val_idxs, ts_panel if is_ts else None, seq_cache=seq_cache, seq_len=seq_len)
        if (epoch + 1) % 5 == 0 or epoch == 0:
            _log(f"{subspace} y={serving_year} epoch={epoch+1}/{MAX_EPOCHS} val_ic={val_ic:+.4f} best={best_ic:+.4f}")
        if np.isfinite(val_ic) and val_ic > best_ic:
            best_ic = val_ic
            best_state = deepcopy(model.state_dict())
            patience = 0
        else:
            # v0.3.1: NaN 亦计不改善 — 防训练发散后空转跑满 MAX_EPOCHS
            patience += 1
        _save_rl_epoch_cache(
            cache_path, model, opt, best_state, best_ic, patience, epoch + 1,
            ckpt_version=_ckpt_version_for_subspace(subspace),
        )
        if patience >= EARLY_STOP_PATIENCE:
            break

    if best_state is None:
        best_state = model.state_dict()
    model.load_state_dict(best_state)
    model.eval()
    return model.cpu(), {
        "best_val_ic": float(best_ic) if np.isfinite(best_ic) else None,
        "epochs_ran": epochs_ran,
    }


def _eval_subspace_val(model, subspace, frames, symbols, close_adj, dates,
                       val_idxs, ts_panel, *, seq_cache: dict | None = None,
                       seq_len: int = SEQ_LEN) -> float:
    if not val_idxs:
        return np.nan
    is_ts = _SUBSPACE_CONFIG[subspace]["is_ts"]
    preserve_feature_idxs = _market_feature_idxs_for_subspace(subspace) if is_ts else ()
    model.eval()
    ics = []
    with torch.no_grad():
        for i in val_idxs[-20:]:
            y = _label_future_ret(close_adj, i, symbols, LABEL_HORIZON)
            valid = np.flatnonzero(np.isfinite(y))
            if len(valid) < 30:
                continue
            if is_ts:
                if i - seq_len + 1 < 0:
                    continue
                x_np = _norm_seq_input(
                    ts_panel, i, seq_cache, seq_len=seq_len,
                    preserve_feature_idxs=preserve_feature_idxs,
                )[valid]
            else:
                last_date = dates[i]
                arr = np.stack([
                    f.reindex(index=[last_date], columns=symbols).to_numpy(dtype=np.float32)[0]
                    for f in frames
                ], axis=-1)
                x_np = _winsorize_zscore_cs(arr)[valid]
            pred = model(torch.from_numpy(x_np).to(DEVICE)).cpu().numpy()
            ics.append(_eval_rank_ic(pred, y[valid]))
    vals = [v for v in ics if np.isfinite(v)]
    return float(np.mean(vals)) if vals else np.nan


def _ensure_subspace_model(
    subspace: str, serving_year: int,
    frames: list[pd.DataFrame], symbols: list[str], close_adj: pd.DataFrame,
    dates: pd.Index, current_t: pd.Timestamp,
) -> nn.Module | None:
    """SPEC §4.6 + PHASE 控制: 训缺 ckpt → 落盘 → 加载推理 (rnn serving 范式)."""
    key = (subspace, serving_year)
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]

    if PHASE == "infer_only":
        model = _load_ckpt(subspace, serving_year, current_t=current_t, strict_pit=True)
        if model is None:
            _log(f"{subspace} y={serving_year}: PHASE=infer_only 但无可用 ckpt (PIT 校验后), 跳过")
            return None
        _MODEL_CACHE[key] = model
        return model

    # auto / train_only: 训缺 ckpt
    existing = _load_ckpt(subspace, serving_year)
    if existing is not None:
        if PHASE == "auto":
            _MODEL_CACHE[key] = existing
            _MODEL_READY_FROM[key] = pd.Timestamp(f"{serving_year}-01-01")
        return existing if PHASE == "auto" else None

    seq_len = _seq_len_for_subspace(subspace) if _SUBSPACE_CONFIG[subspace]["is_ts"] else SEQ_LEN
    train_idxs, val_idxs = _train_window_indices(dates, serving_year, seq_len=seq_len)
    if not train_idxs:
        _log(f"{subspace} y={serving_year}: 无有效 train_idxs (dates_len={len(dates)}), 跳过训练")
        return None
    _log(f"{subspace} y={serving_year}: 训练开始 train={len(train_idxs)} val={len(val_idxs)} symbols={len(symbols)}")
    model, stats = _train_subspace_seed(
        subspace, serving_year, frames, symbols, close_adj, dates, train_idxs, val_idxs,
    )
    ckpt_path = _save_ckpt(model, subspace, serving_year, stats, symbols=symbols)
    # 年度 ckpt 已落盘 → epoch 断点缓存使命完成, 清理 (v0.3.3)
    _ckpt_path(subspace, serving_year).with_suffix(".epoch_cache.pt").unlink(missing_ok=True)
    _log(f"{subspace} y={serving_year}: ckpt → {ckpt_path.name} best_val_ic={stats['best_val_ic']}")

    if PHASE == "train_only":
        return None
    _MODEL_CACHE[key] = model
    _MODEL_READY_FROM[key] = pd.Timestamp(f"{serving_year}-01-01")
    return model


# ============================================================================
# 推理 (calc 内调用) — 子空间 score
# ============================================================================

def _infer_subspace_score(
    subspace: str, data: dict, build_features, ts: bool,
) -> pd.Series:
    """子空间通用推理: 构特征 → panel → load ckpt → 前向 → 截面 score Series.

    ts=True: Beta/Alpha 时序输入; ts=False: Theta 截面输入。
    模型缺失/数据不足时返回 NaN Series (CP smoke 无 ckpt 时合理降级, 不 crash)。
    """
    out_index = list(data[CLOSE].columns)
    bar_date = pd.Timestamp(_as_float(data[CLOSE]).index[-1])
    serving_year = bar_date.year

    frames, symbols = build_features(data)
    if len(symbols) < MIN_TRAIN_STOCKS:
        return pd.Series(np.nan, index=out_index, dtype=np.float32)

    # close_adj (前复权) 供训练标签 + serving 判断
    close_adj = _as_float(data[CLOSE])
    close_adj = close_adj.loc[pd.to_datetime(close_adj.index) <= bar_date]

    # dates 全集 (训练 window 内, 用于 walk-forward 切分)
    if ts:
        x = _build_ts_input_for_bar(
            frames, symbols, bar_date, seq_len=_seq_len_for_subspace(subspace),
            preserve_feature_idxs=_market_feature_idxs_for_subspace(subspace),
        )
    else:
        x = _build_cs_input_for_bar(frames, symbols, bar_date)
    if x is None:
        return pd.Series(np.nan, index=out_index, dtype=np.float32)

    # dates 用于训练切分 (frames 交集日期)
    train_dates = frames[0].index
    for f in frames[1:]:
        train_dates = train_dates.intersection(f.index)
    train_dates = train_dates[pd.to_datetime(train_dates) <= bar_date]

    model = _ensure_subspace_model(
        subspace, serving_year, frames, symbols, close_adj, train_dates, bar_date,
    )
    if model is None:
        return pd.Series(np.nan, index=out_index, dtype=np.float32)

    model.eval()
    model.to(DEVICE)
    with torch.no_grad():
        pred = model(torch.from_numpy(x).to(DEVICE)).cpu().numpy()
    model.cpu()

    out = pd.Series(np.nan, index=out_index, dtype=np.float32)
    score = pd.Series(pred, index=symbols)
    out.update(score.reindex(out_index))
    return out


# ============================================================================
# handle_artifacts — 训练调度 hook (SPEC §7.4, abcm/rnn 范式)
# ============================================================================

def _handle_train_artifact(subspace: str, request, build_features, ts: bool):
    """通用训练 artifact 调度. --artifact train:<year>|all → 训练 ckpt, skip_score."""
    years_raw = request.commands.get("train", ())
    if not years_raw:
        return None
    loader = request.data_loader
    if loader is None:
        return FactorArtifactResponse(skip_score=True, message="train artifact 缺 data_loader")
    # construct 阶段不执行训练 (无 GPU); 完整训练由 backtest/factor_standard 发起。
    # 此处声明调度契约: 解析 year, 调用 _ensure_subspace_model(PHASE=train_only) 落 ckpt。
    return FactorArtifactResponse(
        skip_score=True,
        message=f"{subspace} train artifact 已声明 (years={list(years_raw)}); 完整训练由 backtest run_factor.py 发起",
        metrics={"subspace": subspace, "years": list(years_raw)},
    )


# ============================================================================
# r2/r3 融合模型 — 三 encoder 共享容器 (SPEC §4.1 ①②③ 复用 r1 encoder)
# ============================================================================

class _FusionEncoders(nn.Module):
    """三子空间编码器共享容器 (E_β/E_α/E_θ ∈ R^{N×32}). r2 联合训练 + r3 PPO 共用.

    forward 返回 (E_β, E_α, E_θ); 各 encoder 与 r1 _SubspaceModel.encoder 结构一致,
    可用 r1 子空间 ckpt 初始化 (warm start) 或端到端从头联合训练。
    """

    def __init__(self):
        super().__init__()
        self.beta = _BetaTCNEncoder()
        self.alpha = _AlphaTransformerEncoder()
        self.theta = _ThetaResMLPEncoder()

    def forward(self, x_beta: torch.Tensor, x_alpha: torch.Tensor,
                x_theta: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        e_beta = self.beta(x_beta)     # (N, 32)
        e_alpha = self.alpha(x_alpha)  # (N, 32)
        e_theta = self.theta(x_theta)  # (N, 32)
        return e_beta, e_alpha, e_theta

    def load_from_subspace_ckpts(self, serving_year: int) -> int:
        """warm start: 用 r1 子空间 ckpt 初始化三 encoder (存在才加载). 返回成功加载数."""
        loaded = 0
        for subspace, enc in (("beta", self.beta), ("alpha", self.alpha), ("theta", self.theta)):
            sub = _load_ckpt(subspace, serving_year)
            if sub is not None:
                try:
                    enc.load_state_dict(sub.encoder.state_dict())
                    loaded += 1
                except Exception as exc:  # 结构不匹配时静默跳过 (从头训)
                    _log(f"warm start {subspace} y={serving_year} 跳过: {exc}")
        return loaded


# ============================================================================
# r2 DTLC_Linear 融合模型 (SPEC §4.1 ⑥) — concat→Linear→Softmax→加权和→预测头
# ============================================================================

class _DTLCLinearModel(nn.Module):
    """端到端监督融合 (SPEC §4.1 ⑥):
        concat[E_β;E_α;E_θ] → Linear → Softmax 三维权重 (w_β,w_α,w_θ)
        fused = w_β·E_β + w_α·E_α + w_θ·E_θ → 预测头 → ŷ
    forward 返回 (ŷ, weights(N,3), (E_β,E_α,E_θ)); 后两者供正交/对比损失。
    """

    def __init__(self, out_dim: int = FUSION_OUTPUT_DIM):
        super().__init__()
        self.encoders = _FusionEncoders()
        self.fusion_gate = nn.Linear(out_dim * 3, 3)   # concat → 3 维 logit
        self.pred_head = nn.Linear(out_dim, 1)

    def forward(self, x_beta, x_alpha, x_theta):
        e_beta, e_alpha, e_theta = self.encoders(x_beta, x_alpha, x_theta)
        concat = torch.cat([e_beta, e_alpha, e_theta], dim=-1)  # (N, 96)
        weights = torch.softmax(self.fusion_gate(concat), dim=-1)  # (N, 3)
        stacked = torch.stack([e_beta, e_alpha, e_theta], dim=1)   # (N, 3, 32)
        fused = (weights.unsqueeze(-1) * stacked).sum(dim=1)       # (N, 32) 加权和
        y_hat = self.pred_head(fused).squeeze(-1)                  # (N,)
        return y_hat, weights, (e_beta, e_alpha, e_theta)


# ============================================================================
# r3 DTLC_RL 融合模型 (SPEC §4.1 ⑦) — Actor/Critic + market_env state
# ============================================================================

class _ActorCritic(nn.Module):
    """PPO Actor (FC3 → Dirichlet policy 三空间权重) + Critic (V(s_t)). SPEC §4.1 ⑦ / §3.6.

    v0.3.5: state s_t 是整个月度截面的全市场聚合状态, Actor 输出一个三维随机动作
    a_t=(w_beta,w_alpha,w_theta), 全截面股票共享该动作; logπ、reward、融合预测使用同一 action。
    """

    def __init__(self, state_dim: int, hidden: int = FUSION_HIDDEN):
        super().__init__()
        # Actor: 三层 FC (SPEC §3.6 三层 FC), 输出 Dirichlet concentration
        self.actor = nn.Sequential(
            nn.Linear(state_dim, hidden), nn.ReLU(),
            nn.Linear(hidden, hidden), nn.ReLU(),
            nn.Linear(hidden, 3),
        )
        # Critic: 状态价值 V(s_t)
        self.critic = nn.Sequential(
            nn.Linear(state_dim, hidden), nn.ReLU(),
            nn.Linear(hidden, 1),
        )

    def forward(self, state: torch.Tensor):
        single = state.dim() == 1
        if single:
            state = state.unsqueeze(0)
        logits = self.actor(state)                                      # (B,3)
        concentration = nn.functional.softplus(logits) + 1e-3           # Dirichlet α > 0
        concentration = torch.clamp(concentration, min=1e-3, max=100.0)
        dist = torch.distributions.Dirichlet(concentration)
        action_mean = concentration / concentration.sum(dim=-1, keepdim=True)
        value = self.critic(state).squeeze(-1)                          # (B,)
        if single:
            return (
                torch.distributions.Dirichlet(concentration.squeeze(0)),
                action_mean.squeeze(0),
                value.squeeze(0),
            )
        return dist, action_mean, value


class _DTLCRLModel(nn.Module):
    """DTLC_RL 完整融合模型 (SPEC §4.1 ⑦):
        三 encoder → E_β/E_α/E_θ; 全市场聚合 state=[mean(E);market_env] → Actor → 权重动作 a_t;
        fused_i = Σ a·E_i → 预测头 → ŷ_t; Critic → V(s_t)。
    PPO 阶段冻结/微调三 encoder (默认冻结, 在 r2 联合模型基础上只训 Actor/Critic + 预测头)。
    """

    def __init__(self, env_dim: int = MARKET_ENV_DIM, out_dim: int = FUSION_OUTPUT_DIM):
        super().__init__()
        self.encoders = _FusionEncoders()
        self.state_dim = out_dim * 3 + env_dim
        self.actor_critic = _ActorCritic(self.state_dim)
        self.pred_head = nn.Linear(out_dim, 1)

    def encode(self, x_beta, x_alpha, x_theta):
        return self.encoders(x_beta, x_alpha, x_theta)

    def build_state(self, e_beta, e_alpha, e_theta, env_vec: torch.Tensor) -> torch.Tensor:
        """全市场状态 s_t = [mean(E_β);mean(E_α);mean(E_θ);market_env_t]."""
        return torch.cat([
            e_beta.mean(dim=0),
            e_alpha.mean(dim=0),
            e_theta.mean(dim=0),
            env_vec.view(-1),
        ], dim=-1)

    def policy_from_encoding(self, e_beta, e_alpha, e_theta, env_vec: torch.Tensor):
        state = self.build_state(e_beta, e_alpha, e_theta, env_vec)
        return self.actor_critic(state)

    def predict_from_encoding(self, e_beta, e_alpha, e_theta, action: torch.Tensor) -> torch.Tensor:
        action = action.to(e_beta.device)
        stacked = torch.stack([e_beta, e_alpha, e_theta], dim=1)   # (N,3,32)
        fused = (action.view(1, 3, 1) * stacked).sum(dim=1)        # (N,32), 全市场同一 action
        return self.pred_head(fused).squeeze(-1)                  # (N,)

    def forward_from_encoding(self, e_beta, e_alpha, e_theta, env_vec: torch.Tensor,
                              action: torch.Tensor | None = None, *, deterministic: bool = True):
        """从预计算 encoder 输出前向; 推理默认用 policy mean, rollout 可传入采样 action."""
        dist, mean_action, value = self.policy_from_encoding(e_beta, e_alpha, e_theta, env_vec)
        if action is None:
            action = mean_action if deterministic else dist.sample()
        y_hat = self.predict_from_encoding(e_beta, e_alpha, e_theta, action)
        return y_hat, action, value

    def forward(self, x_beta, x_alpha, x_theta, env_vec: torch.Tensor):
        e_beta, e_alpha, e_theta = self.encode(x_beta, x_alpha, x_theta)
        return self.forward_from_encoding(e_beta, e_alpha, e_theta, env_vec)


# ============================================================================
# 融合损失 — 对比 InfoNCE (各子空间内) + 正交约束 (SPEC §4.1 ④⑤)
# ============================================================================

def _infonce_loss(emb: torch.Tensor, future_ret_series: torch.Tensor) -> torch.Tensor:
    """各子空间内 InfoNCE (SPEC §4.1 ④, 📖 p8/p18).

    emb: (N, D) 该子空间编码; future_ret_series: (N, H) 未来 H 日逐日收益序列 (训练集可见).
    ★ v0.3.4 (rounds/r2 ALIGN §1.2 修正 #1 头号偏差): 按研报 p18 本义, 正负样本对基于**两股未来
    收益序列的 Pearson 相关系数**(有界[-1,1]): 正样本 corr>0.80, 负样本 corr<0.00。
    (v0.3.x 旧实现误用单期标量收益的 z-score 乘积套 0.80 阈值(无界), 正样本集常空→InfoNCE 静默
    清零→研报核心对比机制失效, 是 r2 alpha 塌陷头号确认偏差。)
    sim = 嵌入余弦; τ=INFONCE_TAU; Σ 仅负样本 (不含锚点/正样本, 标准 InfoNCE)。
    """
    valid = torch.isfinite(future_ret_series).all(dim=1)   # 全窗口有限的股票才参与
    if valid.sum() < 8:
        return emb.sum() * 0.0
    e = emb[valid]
    s = future_ret_series[valid]                           # (n, H) 未来收益序列
    n = e.shape[0]
    # 未来收益序列两两 Pearson corr (有界 [-1,1]): 去均值 + L2 归一化后内积
    s = s - s.mean(dim=1, keepdim=True)
    s = s / (s.norm(dim=1, keepdim=True) + 1e-8)
    corr = s @ s.t()                                       # (n, n) ∈ [-1,1]
    pos_mask = corr > CONTRAST_POS_THRESH                  # 未来收益序列相关 > 0.80 → 正样本
    neg_mask = corr < CONTRAST_NEG_THRESH                  # 相关 < 0.00 → 负样本
    eye = torch.eye(n, dtype=torch.bool, device=e.device)
    pos_mask = pos_mask & ~eye
    neg_mask = neg_mask & ~eye
    # 嵌入余弦相似度矩阵 sim(i,j) = e_i·e_j/(|e_i||e_j|)
    e_norm = e / (e.norm(dim=-1, keepdim=True) + 1e-8)
    sim = (e_norm @ e_norm.t()) / INFONCE_TAU              # (n, n)
    # ★ 全向量化 (避免 O(N²) Python 双层循环在全A截面 ~5000 股上卡死 GPU)
    # 每锚点负样本集合的 logsumexp (无负样本的锚点 → -inf)
    neg_lse = sim.masked_fill(~neg_mask, float("-inf")).logsumexp(dim=1)   # (n,)
    neg_lse_exp = neg_lse.view(-1, 1).expand_as(sim)                       # (n, n)
    # 每个正样本对 (i,j): L = logaddexp(sim_ij, neg_lse_i) - sim_ij
    pair_loss = torch.logaddexp(sim, neg_lse_exp) - sim                    # (n, n)
    valid_pairs = pos_mask & torch.isfinite(neg_lse_exp)                   # 仅"有负样本"锚点的正样本对
    if valid_pairs.sum() == 0:
        return emb.sum() * 0.0
    return pair_loss[valid_pairs].mean()


def _orth_loss(e_beta: torch.Tensor, e_alpha: torch.Tensor,
               e_theta: torch.Tensor) -> torch.Tensor:
    """正交约束 (SPEC §4.1 ⑤, 📖 p18): E=[E_β;E_α;E_θ] 协方差矩阵非对角元素平方和.

    沿特征维拼接 (N, 3D); 截面标准化后算协方差 (3D, 3D); off-diagonal Frobenius²。
    """
    e = torch.cat([e_beta, e_alpha, e_theta], dim=-1)       # (N, 3D)
    n = e.shape[0]
    if n < 2:
        return e.sum() * 0.0
    e_std = (e - e.mean(dim=0, keepdim=True)) / (e.std(dim=0, keepdim=True) + 1e-6)
    cov = (e_std.t() @ e_std) / n                          # (3D, 3D) 协方差
    off = cov - torch.diag(torch.diag(cov))                # 去对角
    return (off ** 2).sum() / (cov.shape[0] ** 2)


# ============================================================================
# market_env_t 8 维构建 (SPEC §4.4.1, 美债 #9 待补 [基于关联报告证据, 8维先行])
# ============================================================================

def _rolling_quantile_last(series: pd.Series, window: int) -> pd.Series:
    """滚动历史分位 (当前值在过去 window 期内的分位, [0,1]). SPEC §4.4.1 #8 分位类指标."""
    return series.rolling(window, min_periods=max(20, window // 4)).apply(
        lambda x: float((x[:-1] <= x[-1]).mean()) if len(x) > 1 else 0.5, raw=True,
    )


def _build_market_env(data: dict) -> pd.DataFrame:
    """全市场单值时序 market_env_t 8 维 (SPEC §4.4.1, 美债 #9 待补).

    返回 DataFrame(index=date, columns=[env0..env7]) — 全市场共享, 推理时所有个股拼同一向量。
    所有窗口 ≤ T (PIT 安全 SPEC §9 #4)。指数/宏观 matrix 经 preserve_columns 取得按指数代码切列。
    分位类 (8) 天然 [0,1]; 其余维度训练/推理统一在此函数内做滚动 zscore 归一 (基准末端 ≤ T)。
    """
    def _col(field: str, symbol: str) -> pd.Series:
        df = data.get(field)
        if df is None or symbol not in df.columns:
            return pd.Series(dtype="float64")
        s = pd.to_numeric(df[symbol], errors="coerce")
        s.index = pd.to_datetime(df.index)
        return s[~s.index.duplicated(keep="last")].sort_index()

    idx_close = data.get(INDEX_CLOSE)
    if idx_close is None:
        return pd.DataFrame()
    cal = pd.to_datetime(idx_close.index)
    cal = pd.DatetimeIndex(pd.Index(cal).drop_duplicates()).sort_values()

    csi_all = _col(INDEX_CLOSE, INDEX_SYMBOL).reindex(cal)        # 中证全指 000985
    csi_ret = np.log(csi_all / csi_all.shift(1))

    # 1. 国内利率: 10年国债当日值 + 减 250 日滚动均值缺口 (r - r*) — PINN §4.1
    y10 = _col(MACRO_YIELD, YIELD_10Y).reindex(cal).ffill()
    env1 = y10 - y10.rolling(250, min_periods=60).mean()
    # 2. 市场动量: 中证全指近20日收益率
    env2 = np.log(csi_all / csi_all.shift(20))
    # 3. 市场风险: 中证全指近20日日收益率波动率
    env3 = csi_ret.rolling(20, min_periods=10).std()
    # 4. 市场活跃度: 中证全指近20日换手率均值
    csi_turn = _col(INDEX_TURNOVER, INDEX_SYMBOL).reindex(cal).ffill()
    env4 = csi_turn.rolling(20, min_periods=10).mean()
    # 5. 大小盘: 中证1000(000852) − 沪深300(000300) 近20日收益差
    csi1000 = _col(INDEX_CLOSE, IDX_CSI1000).reindex(cal)
    csi300 = _col(INDEX_CLOSE, IDX_CSI300).reindex(cal)
    env5 = (np.log(csi1000 / csi1000.shift(20)) - np.log(csi300 / csi300.shift(20)))
    # 6. 风格动量: 全指成长(000990)/价值(000991) PB 之差, 5日均线 vs 240日均线 — 识时通变 §2.2.1
    pb_growth = _col(INDEX_PB, IDX_GROWTH).reindex(cal).ffill()
    pb_value = _col(INDEX_PB, IDX_VALUE).reindex(cal).ffill()
    pb_diff = pb_growth - pb_value
    env6 = pb_diff.rolling(5, min_periods=2).mean() - pb_diff.rolling(240, min_periods=60).mean()
    # 7. 货币缺口: M2 同比增速 − 滚动趋势 (lnM−lnM* 近似 HP 滤波趋势) — PINN §4.1
    m2 = _col(MACRO_MONEY, M2_GROWTH).reindex(cal).ffill()   # 月频 info_date PIT, ffill 到日频
    env7 = m2 - m2.rolling(250, min_periods=60).mean()
    # 8. 国内流动性: Shibor 隔夜 5日均值的过去 3 年(≈750交易日)历史分位 — 识时通变 §2.1.1
    shibor_on = _col(MACRO_SHIBOR, SHIBOR_ON).reindex(cal).ffill()
    env8 = _rolling_quantile_last(shibor_on.rolling(5, min_periods=2).mean(), 750)

    env = pd.DataFrame({
        "env0_yield_gap": env1, "env1_mkt_mom": env2, "env2_mkt_vol": env3,
        "env3_mkt_turn": env4, "env4_size": env5, "env5_style": env6,
        "env6_m2_gap": env7, "env7_shibor_q": env8,
    }, index=cal)
    # 非分位维度滚动 zscore 归一 (env7 分位天然 [0,1]; 其余 750 日滚动 z, 基准末端 ≤ T)
    for c in env.columns[:-1]:
        s = env[c]
        mu = s.rolling(750, min_periods=60).mean()
        sd = s.rolling(750, min_periods=60).std()
        env[c] = ((s - mu) / sd.replace(0, np.nan)).clip(-5, 5)
    return env.replace([np.inf, -np.inf], np.nan)


def _market_env_vec(env: pd.DataFrame, bar_date: pd.Timestamp) -> np.ndarray:
    """取 ≤ bar_date 末端 market_env 向量 (8,); 缺失补 0 (训练样本不足时合理降级)."""
    if env is None or env.empty:
        return np.zeros(MARKET_ENV_DIM, dtype=np.float32)
    sub = env.loc[pd.to_datetime(env.index) <= pd.Timestamp(bar_date)]
    if sub.empty:
        return np.zeros(MARKET_ENV_DIM, dtype=np.float32)
    vec = sub.iloc[-1].to_numpy(dtype=np.float32)
    return np.nan_to_num(vec, nan=0.0, posinf=0.0, neginf=0.0)


# ============================================================================
# 融合训练共享 — 三空间输入构建 + checkpoint (复用 r1 panel/serving 基础设施)
# ============================================================================

def _fusion_ckpt_path(model_code: str, serving_year: int) -> Path:
    return CHECKPOINT_DIR / model_code / f"year_{serving_year}.pt"


def _build_fusion_inputs(data: dict):
    """构建三子空间 frames + 公共 symbols (端到端联合前向需三空间同一 symbol 截面对齐).

    返回 (beta_frames, alpha_frames, theta_frames, symbols, close_adj, dates, market_env)。
    symbols 取三空间交集 (确保 E_β/E_α/E_θ 同股票对齐)。
    """
    beta_frames, beta_syms = _build_beta_features(data)
    alpha_frames, alpha_syms = _build_alpha_features(data)
    theta_frames, theta_syms = _build_theta_features(data)
    symbols = sorted(set(beta_syms) & set(alpha_syms) & set(theta_syms))
    close_adj = _as_float(data[CLOSE])
    # 公共时序日期 (beta/alpha 时序交集)
    dates = beta_frames[0].index
    for f in (beta_frames + alpha_frames):
        dates = dates.intersection(f.index)
    env = _build_market_env(data)
    return beta_frames, alpha_frames, theta_frames, symbols, close_adj, dates, env


def _fusion_bar_inputs(beta_frames, alpha_frames, theta_frames, symbols,
                       bar_date: pd.Timestamp):
    """单 bar 三空间输入 (beta_ts, alpha_ts, theta_cs) — None 表示数据不足."""
    x_beta = _build_ts_input_for_bar(beta_frames, symbols, bar_date, seq_len=SEQ_LEN)
    x_alpha = _build_ts_input_for_bar(
        alpha_frames, symbols, bar_date, seq_len=ALPHA_SEQ_LEN,
        preserve_feature_idxs=ALPHA_MARKET_FEATURE_IDXS,
    )
    x_theta = _build_cs_input_for_bar(theta_frames, symbols, bar_date)
    if x_beta is None or x_alpha is None or x_theta is None:
        return None
    return x_beta, x_alpha, x_theta


def _save_fusion_ckpt(model: nn.Module, model_code: str, serving_year: int,
                      meta: dict, symbols: list[str] | None) -> Path:
    path = _fusion_ckpt_path(model_code, serving_year)
    path.parent.mkdir(parents=True, exist_ok=True)
    period = _serving_period_meta(serving_year)
    payload = {
        "ckpt_version": FUSION_CKPT_VERSION,
        "ensemble_seed": ENSEMBLE_SEED if ENSEMBLE_SEED is not None else "legacy0",
        "model_code": model_code,
        "state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
        "serving_year": int(serving_year),
        "env_dim": MARKET_ENV_DIM,
        "out_dim": FUSION_OUTPUT_DIM,
        "seq_len": SEQ_LEN,
        "alpha_seq_len": ALPHA_SEQ_LEN,
        "alpha_n_features": ALPHA_N_FEATURES,
        "alpha_config_tag": ALPHA_CONFIG_TAG,
        "alpha_scales": list(ALPHA_SCALES),
        "alpha_include_bread": ALPHA_INCLUDE_BREAD,
        "alpha_market_feature_idxs": list(ALPHA_MARKET_FEATURE_IDXS),
        "alpha_pos_encoding": ALPHA_POS_ENCODING,
        "symbols": list(symbols) if symbols is not None else None,
        "best_val_ic": meta.get("best_val_ic"),
        "epochs_ran": meta.get("epochs_ran"),
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        **period,
    }
    tmp = path.with_suffix(".pt.tmp")
    torch.save(payload, tmp)
    tmp.replace(path)
    return path


def _load_fusion_ckpt(model_code: str, serving_year: int, *,
                      current_t: pd.Timestamp | None = None,
                      strict_pit: bool = False) -> nn.Module | None:
    path = _fusion_ckpt_path(model_code, serving_year)
    if not path.exists():
        return None
    try:
        payload = torch.load(path, map_location="cpu", weights_only=False)
    except TypeError:
        payload = torch.load(path, map_location="cpu")
    # v0.3.0: ckpt 版本校验 (同 _load_ckpt) — 版本不符视为缺失, 触发重训
    if payload.get("ckpt_version") != FUSION_CKPT_VERSION:
        _log(f"fusion ckpt 版本不符 {model_code}/{serving_year}: {payload.get('ckpt_version')} != {FUSION_CKPT_VERSION}, 视为缺失")
        return None
    if payload.get("alpha_seq_len") is not None and int(payload.get("alpha_seq_len")) != int(ALPHA_SEQ_LEN):
        _log(f"fusion ckpt alpha_seq_len 不符 {model_code}/{serving_year}: {payload.get('alpha_seq_len')} != {ALPHA_SEQ_LEN}, 视为缺失")
        return None
    if payload.get("alpha_n_features") is not None and int(payload.get("alpha_n_features")) != int(ALPHA_N_FEATURES):
        _log(f"fusion ckpt alpha_n_features 不符 {model_code}/{serving_year}: {payload.get('alpha_n_features')} != {ALPHA_N_FEATURES}, 视为缺失")
        return None
    if strict_pit and current_t is not None:
        ss, se = payload.get("serving_start"), payload.get("serving_end")
        if ss and se:
            ct = pd.Timestamp(current_t)
            if ct < pd.Timestamp(ss) or ct > pd.Timestamp(se):
                _log(f"fusion ckpt bypass {model_code}/{serving_year}: serving={ss}..{se} current={ct.date()}")
                return None
    model = _DTLCLinearModel() if model_code == "dtlc_linear" else _DTLCRLModel()
    model.load_state_dict(payload["state_dict"])
    model.eval()
    return model


# in-process fusion cache (同 r1, serving 防污染)
_FUSION_CACHE: dict[tuple, nn.Module] = {}


# ============================================================================
# r2 DTLC_Linear 联合训练 (端到端: 三 encoder + 融合头, 损失 1-IC + InfoNCE + 正交)
# ============================================================================

def _train_dtlc_linear_seed(serving_year: int, beta_frames, alpha_frames, theta_frames,
                            symbols, close_adj, dates, train_idxs, val_idxs):
    """联合训练 DTLC_Linear (SPEC §4.1 ⑥, abcm 联合损失范式)."""
    _seed_training(serving_year)
    model = _DTLCLinearModel().to(DEVICE)
    model.encoders.load_from_subspace_ckpts(serving_year)  # warm start (有则用 r1 encoder)
    opt = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)

    # 预构三空间整段 panel (时序) + theta frames 逐 idx 取末端截面
    beta_panel, _ = _stack_ts_panel(beta_frames, symbols, dates[-1])
    alpha_panel, _ = _stack_ts_panel(alpha_frames, symbols, dates[-1])

    label_cache: dict[int, np.ndarray] = {}
    series_cache: dict[int, np.ndarray] = {}   # v0.3.4: 未来收益序列 (InfoNCE 真相关)
    # ★ v0.3.1: 三空间归一化输入 epoch 不变 → 缓存查表 (消除每 epoch CPU 重算的 GPU 空挡)
    n_cache_idxs = len(train_idxs) + min(20, len(val_idxs))
    seqb_cache = _seq_cache_or_none(beta_panel, n_cache_idxs, f"dtlc_linear/beta y={serving_year}", seq_len=SEQ_LEN)
    seqa_cache = _seq_cache_or_none(alpha_panel, n_cache_idxs, f"dtlc_linear/alpha y={serving_year}", seq_len=ALPHA_SEQ_LEN)
    alpha_preserve = ALPHA_MARKET_FEATURE_IDXS
    xt_cache: dict[int, np.ndarray] = {}
    # ★ v0.3.3: epoch 级断点缓存 — 中断后从断点年份的断点 epoch 热启动
    cache_path = _fusion_ckpt_path("dtlc_linear", serving_year).with_suffix(".epoch_cache.pt")
    start_epoch, best_state, best_ic, patience = _load_epoch_cache(
        cache_path, model, opt, expected_version=FUSION_CKPT_VERSION, require_version=True,
    )
    epochs_ran = start_epoch

    for epoch in range(start_epoch, MAX_EPOCHS):
        epochs_ran = epoch + 1
        model.train()
        order = list(train_idxs); random.shuffle(order)
        for i in order:
            if i - max(SEQ_LEN, ALPHA_SEQ_LEN) + 1 < 0:
                continue
            y = label_cache.get(i)
            if y is None:
                y = _label_future_ret(close_adj, i, symbols, LABEL_HORIZON)
                label_cache[i] = y
            valid = np.flatnonzero(np.isfinite(y))
            if len(valid) < MIN_TRAIN_STOCKS:
                continue
            xb = _norm_seq_input(beta_panel, i, seqb_cache, seq_len=SEQ_LEN)[valid]
            xa = _norm_seq_input(
                alpha_panel, i, seqa_cache, seq_len=ALPHA_SEQ_LEN,
                preserve_feature_idxs=alpha_preserve,
            )[valid]
            xt_full = xt_cache.get(i)
            if xt_full is None:
                last_date = dates[i]
                theta_arr = np.stack([
                    f.reindex(index=[last_date], columns=symbols).to_numpy(dtype=np.float32)[0]
                    for f in theta_frames], axis=-1)
                xt_full = _winsorize_zscore_cs(theta_arr)
                xt_cache[i] = xt_full
            xt = xt_full[valid]
            y_t = torch.from_numpy(y[valid]).to(DEVICE)
            tb = torch.from_numpy(xb).to(DEVICE)
            ta = torch.from_numpy(xa).to(DEVICE)
            tt = torch.from_numpy(xt).to(DEVICE)

            ys = series_cache.get(i)
            if ys is None:
                ys = _label_future_ret_series(close_adj, i, symbols, LABEL_HORIZON)
                series_cache[i] = ys
            ys_t = torch.from_numpy(ys[valid]).to(DEVICE)
            opt.zero_grad(set_to_none=True)
            y_hat, _w, (e_b, e_a, e_t) = model(tb, ta, tt)
            l_main = _soft_ic_loss(y_hat, y_t)
            # 各子空间内 InfoNCE (SPEC §4.1 ④; v0.3.4 按未来收益序列真相关构造正负对)
            l_infonce = (_infonce_loss(e_b, ys_t) + _infonce_loss(e_a, ys_t)
                         + _infonce_loss(e_t, ys_t)) / 3.0
            l_orth = _orth_loss(e_b, e_a, e_t)
            loss = l_main + LAMBDA_CONTRAST * l_infonce + LAMBDA_ORTH * l_orth
            loss.backward()
            nn.utils.clip_grad_value_(model.parameters(), GRAD_CLIP)
            opt.step()

        val_ic = _eval_fusion_val(model, "dtlc_linear", beta_panel, alpha_panel,
                                  theta_frames, symbols, close_adj, dates, val_idxs, env=None,
                                  seqb_cache=seqb_cache, seqa_cache=seqa_cache)
        if (epoch + 1) % 5 == 0 or epoch == 0:
            _log(f"dtlc_linear y={serving_year} epoch={epoch+1}/{MAX_EPOCHS} val_ic={val_ic:+.4f} best={best_ic:+.4f}")
        if np.isfinite(val_ic) and val_ic > best_ic:
            best_ic, best_state, patience = val_ic, deepcopy(model.state_dict()), 0
        else:
            # v0.3.1: NaN 亦计不改善 — 防训练发散后空转跑满 MAX_EPOCHS
            patience += 1
        _save_rl_epoch_cache(
            cache_path, model, opt, best_state, best_ic, patience, epoch + 1,
            ckpt_version=FUSION_CKPT_VERSION,
        )
        if patience >= EARLY_STOP_PATIENCE:
            break

    if best_state is None:
        best_state = model.state_dict()
    model.load_state_dict(best_state)
    model.eval()
    return model.cpu(), {"best_val_ic": float(best_ic) if np.isfinite(best_ic) else None,
                         "epochs_ran": epochs_ran}


# ============================================================================
# r3 DTLC_RL PPO 训练 (SPEC §4.1 ⑦ / §3.6: GAE + L^CLIP + L^VF)
# ============================================================================

def _compute_gae(rewards: list[float], values: list[float],
                 gamma: float = PPO_GAMMA, lam: float = PPO_GAE_LAMBDA):
    """GAE 优势 (SPEC §3.6, 📖 p10): δ_t=r_t+γV(s_{t+1})−V(s_t); Â=Σ(γλ)^l δ."""
    adv = [0.0] * len(rewards)
    last_gae = 0.0
    for t in reversed(range(len(rewards))):
        next_v = values[t + 1] if t + 1 < len(values) else 0.0
        delta = rewards[t] + gamma * next_v - values[t]
        last_gae = delta + gamma * lam * last_gae
        adv[t] = last_gae
    returns = [a + v for a, v in zip(adv, values)]
    return adv, returns


def _precompute_rl_encodings(model, idxs, beta_panel, alpha_panel, theta_panel,
                             symbols, close_adj, dates, env, min_stocks):
    """预计算冻结 encoder 输出 (E_β/E_α/E_θ) + env 向量 + label, 供 RL rollout/PPO/val 复用.

    encoder 已冻结 → 每个交易日的 E 恒定, 只需算一次, 消除每 epoch 重跑重编码器
    (TCN/Transformer/ResMLP) 的开销 (根治 GPU 波浪 + 使 200 轮 early-stop 可行)。
    返回 list[(e_beta, e_alpha, e_theta, ev, y_valid_np)]; 张量在 DEVICE 上 (detach, 无梯度)。
    """
    recs = []
    model.eval()
    with torch.no_grad():
        for i in idxs:
            if i - max(SEQ_LEN, ALPHA_SEQ_LEN) + 1 < 0:
                continue
            y = _label_future_ret(close_adj, i, symbols, LABEL_HORIZON)
            valid = np.flatnonzero(np.isfinite(y))
            if len(valid) < min_stocks:
                continue
            xb = np.transpose(_cs_zscore(_ts_normalize(beta_panel[i - SEQ_LEN + 1: i + 1])), (1, 0, 2))[valid]
            xa = np.transpose(
                _cs_zscore_preserve_features(
                    _ts_normalize(alpha_panel[i - ALPHA_SEQ_LEN + 1: i + 1]),
                    ALPHA_MARKET_FEATURE_IDXS,
                ),
                (1, 0, 2),
            )[valid]
            xt = _winsorize_zscore_cs(theta_panel[i])[valid]
            tb = torch.from_numpy(xb).to(DEVICE); ta = torch.from_numpy(xa).to(DEVICE)
            tt = torch.from_numpy(xt).to(DEVICE)
            e_beta, e_alpha, e_theta = model.encode(tb, ta, tt)
            ev = torch.from_numpy(_market_env_vec(env, dates[i])).to(DEVICE)
            recs.append((e_beta, e_alpha, e_theta, ev, y[valid]))
    return recs


def _train_dtlc_rl_seed(serving_year: int, beta_frames, alpha_frames, theta_frames,
                        symbols, close_adj, dates, env, train_idxs, val_idxs):
    """PPO 训练 DTLC_RL (SPEC §4.1 ⑦). 三 encoder 用 r2/r1 warm start 后冻结, 只训 Actor/Critic。

    回合 = serving_year 训练窗口内的月度截面序列 (按 train_idxs 时间顺序); 每个 idx 是一步 (state→action→reward)。
    """
    _seed_training(serving_year)
    model = _DTLCRLModel().to(DEVICE)
    # warm start encoders: 优先用 r2 DTLC_Linear encoder, 退回 r1 子空间 ckpt
    linear_ckpt = _load_fusion_ckpt("dtlc_linear", serving_year)
    if linear_ckpt is not None:
        try:
            model.encoders.load_state_dict(linear_ckpt.encoders.state_dict())
            model.pred_head.load_state_dict(linear_ckpt.pred_head.state_dict())
        except Exception as exc:
            _log(f"rl warm start from linear 跳过: {exc}")
            model.encoders.load_from_subspace_ckpts(serving_year)
    else:
        model.encoders.load_from_subspace_ckpts(serving_year)
    # PPO 只训 Actor/Critic (encoders 冻结, pred_head 从 DTLC_Linear warm start 后固定;
    # PPO 的梯度路径来自 logπ/value, 不对不可微的 RankIC reward 反传到 pred_head)。
    for p in model.encoders.parameters():
        p.requires_grad_(False)
    for p in model.pred_head.parameters():
        p.requires_grad_(False)
    train_params = list(model.actor_critic.parameters())
    opt = torch.optim.Adam(train_params, lr=LEARNING_RATE)

    beta_panel, _ = _stack_ts_panel(beta_frames, symbols, dates[-1])
    alpha_panel, _ = _stack_ts_panel(alpha_frames, symbols, dates[-1])
    # ★ 预构建 theta panel (一次性 reindex): 避免 rollout 内每个交易日 × 8帧重复 reindex(5000列) 的性能卡点
    theta_panel = np.stack([f.reindex(index=dates, columns=symbols).to_numpy(dtype=np.float32)
                            for f in theta_frames], axis=-1)  # (n_dates, n_symbols, 8)

    min_seq_len = max(SEQ_LEN, ALPHA_SEQ_LEN)
    seq_idxs = [i for i in train_idxs if i - min_seq_len + 1 >= 0]
    val_eval_idxs = [i for i in val_idxs[-20:] if i - min_seq_len + 1 >= 0]
    # ★ 预计算冻结 encoder 输出 (train + val): encoder 冻结 → E 恒定, 只算一次;
    #   rollout/PPO/val 每 epoch 仅跑 actor_critic + pred_head (轻), 根治每 epoch 重跑重编码器的卡点。
    train_recs = _precompute_rl_encodings(model, seq_idxs, beta_panel, alpha_panel, theta_panel,
                                          symbols, close_adj, dates, env, MIN_TRAIN_STOCKS)
    val_recs = _precompute_rl_encodings(model, val_eval_idxs, beta_panel, alpha_panel, theta_panel,
                                        symbols, close_adj, dates, env, 30)

    best_state, best_ic, epochs_ran, no_improve = None, -np.inf, 0, 0
    if len(train_recs) < 2:
        _log(f"dtlc_rl y={serving_year}: 有效训练样本不足 ({len(train_recs)}), 跳过训练")
        model.eval()
        return model.cpu(), {"best_val_ic": None, "epochs_ran": 0}

    # ★ epoch 级断点缓存 (v0.2.1, v0.3.3 起统一走 _load_epoch_cache): 每 epoch 落
    #   {model/opt/best/patience/RNG}, 中断后从断点 epoch 无缝中继; 年度 ckpt 落盘后由调用方清理。
    cache_path = _fusion_ckpt_path("dtlc_rl", serving_year).with_suffix(".epoch_cache.pt")
    start_epoch, best_state, best_ic, no_improve = _load_epoch_cache(
        cache_path, model, opt, expected_version=FUSION_CKPT_VERSION, require_version=True,
    )
    epochs_ran = start_epoch

    for epoch in range(start_epoch, RL_MAX_EPOCHS):
        epochs_ran = epoch + 1
        # ---- rollout: 采集 (s,a,r,logp,V) 轨迹 (复用预计算 E, 只跑 actor_critic + pred_head) ----
        traj = []
        rewards, values = [], []
        prev_action = None
        model.eval()
        with torch.no_grad():
            for e_beta, e_alpha, e_theta, ev, y_np in train_recs:
                dist, _mean_action, value = model.policy_from_encoding(e_beta, e_alpha, e_theta, ev)
                action = dist.sample()                          # (3,) 全市场单一随机权重动作
                logp = dist.log_prob(action)                    # log π(a_t|s_t), 与融合动作同一对象
                y_hat = model.predict_from_encoding(e_beta, e_alpha, e_theta, action)
                # 奖励 r_t = R^IC + λ_s·R^stable + λ_d·R^div (SPEC §4.1 ⑦)
                r_ic = _ic_reward(y_hat.cpu().numpy(), y_np)
                r_stable = 0.0 if prev_action is None else -float((action - prev_action).abs().sum().cpu())
                r_div = float(-(action * torch.log(action + 1e-8)).sum().cpu())  # 权重熵 (分散度)
                reward = r_ic + REWARD_LAMBDA_STABLE * r_stable + REWARD_LAMBDA_DIV * r_div
                prev_action = action
                traj.append((e_beta, e_alpha, e_theta, ev, action.detach(), logp.detach()))
                rewards.append(reward); values.append(float(value.cpu()))
        if len(traj) < 2:
            _log(f"dtlc_rl y={serving_year} epoch={epoch+1}: 轨迹不足 ({len(traj)}), 跳过")
            continue
        adv, returns = _compute_gae(rewards, values)
        adv_t = torch.tensor(adv, dtype=torch.float32, device=DEVICE)
        ret_t = torch.tensor(returns, dtype=torch.float32, device=DEVICE)
        adv_t = (adv_t - adv_t.mean()) / (adv_t.std() + 1e-8)

        # ---- PPO 更新: L^CLIP + L^VF (SPEC §3.6, 📖 p9-10); encoder/pred_head 冻结, 梯度只到 actor_critic ----
        model.train()
        for _ppo in range(PPO_EPOCHS):
            order = list(range(len(traj)))
            random.shuffle(order)
            for t in order:
                e_beta, e_alpha, e_theta, ev, action, old_logp = traj[t]
                dist, _mean_action, value = model.policy_from_encoding(e_beta, e_alpha, e_theta, ev)
                new_logp = dist.log_prob(action)
                ratio = torch.exp(new_logp - old_logp)          # r(θ)=π_θ/π_θold
                a = adv_t[t]
                l_clip = -torch.min(ratio * a,
                                    torch.clamp(ratio, 1 - PPO_CLIP_EPS, 1 + PPO_CLIP_EPS) * a)
                l_vf = (value - ret_t[t]) ** 2                   # L^VF=MSE(V,V_target)
                ent = dist.entropy()
                loss = l_clip + PPO_VF_COEF * l_vf - PPO_ENT_COEF * ent
                opt.zero_grad(set_to_none=True)
                loss.backward()
                nn.utils.clip_grad_value_(train_params, GRAD_CLIP)
                opt.step()

        # ---- val RankIC (复用预计算 val E) ----
        model.eval()
        val_ics = []
        with torch.no_grad():
            for e_beta, e_alpha, e_theta, ev, y_np in val_recs:
                pred = model.forward_from_encoding(e_beta, e_alpha, e_theta, ev)[0].cpu().numpy()
                val_ics.append(_eval_rank_ic(pred, y_np))
        _vals = [v for v in val_ics if np.isfinite(v)]
        val_ic = float(np.mean(_vals)) if _vals else np.nan
        _log(f"dtlc_rl y={serving_year} epoch={epoch+1}/{RL_MAX_EPOCHS} val_ic={val_ic:+.4f} best={best_ic:+.4f} reward_mean={np.mean(rewards):+.4f}")
        if np.isfinite(val_ic) and val_ic > best_ic:
            best_ic, best_state = val_ic, deepcopy(model.state_dict())
            no_improve = 0
        else:
            no_improve += 1
        _save_rl_epoch_cache(
            cache_path, model, opt, best_state, best_ic, no_improve, epoch + 1,
            ckpt_version=FUSION_CKPT_VERSION,
        )
        if no_improve >= RL_PATIENCE:
            _log(f"dtlc_rl y={serving_year}: early-stop @ epoch={epoch+1} (patience={RL_PATIENCE}, best={best_ic:+.4f})")
            break

    if best_state is None:
        best_state = model.state_dict()
    model.load_state_dict(best_state)
    model.eval()
    return model.cpu(), {"best_val_ic": float(best_ic) if np.isfinite(best_ic) else None,
                         "epochs_ran": epochs_ran}


def _load_epoch_cache(path: Path, model, opt, *, expected_version: int | None = None,
                      require_version: bool = False) -> tuple[int, dict | None, float, int]:
    """epoch 级断点缓存加载 (v0.3.3 全训练器通用): 返回 (start_epoch, best_state, best_ic, no_improve)。

    恢复 model/opt/RNG 状态 → 中断后从断点年份的断点 epoch 无缝热启动, 轨迹与不中断一致。
    缓存缺失/损坏/版本过期时返回 (0, None, -inf, 0) 从头训练。
    """
    if not path.exists():
        return 0, None, -np.inf, 0
    try:
        ec = torch.load(path, map_location=DEVICE, weights_only=False)
        cache_version = ec.get("ckpt_version")
        if expected_version is not None:
            if cache_version is None and require_version:
                _log(f"epoch_cache 版本缺失 ({path.name}), 从头训练")
                return 0, None, -np.inf, 0
            if cache_version is not None and int(cache_version) != int(expected_version):
                _log(f"epoch_cache 版本不符 ({path.name}): {cache_version} != {expected_version}, 从头训练")
                return 0, None, -np.inf, 0
        model.load_state_dict(ec["model"])
        opt.load_state_dict(ec["opt"])
        random.setstate(ec["py_rng"]); np.random.set_state(ec["np_rng"])
        torch.set_rng_state(ec["torch_rng"].cpu())
        if torch.cuda.is_available() and ec.get("cuda_rng") is not None:
            torch.cuda.set_rng_state_all([t.cpu() for t in ec["cuda_rng"]])
        _log(f"断点续训 ← {path.parent.name}/{path.name} (已完成 epoch={int(ec['epoch'])}, best={float(ec['best_ic']):+.4f})")
        return int(ec["epoch"]), ec["best_state"], float(ec["best_ic"]), int(ec["no_improve"])
    except Exception as exc:
        _log(f"epoch_cache 加载失败 ({path.name}), 从头训练: {exc}")
        return 0, None, -np.inf, 0


def _save_rl_epoch_cache(path: Path, model, opt, best_state, best_ic, no_improve, epoch,
                         *, ckpt_version: int | None = None) -> None:
    """epoch 级断点缓存 (原子写: tmp → rename)。含 RNG 状态, 使中断续训与单次训练轨迹一致。"""
    payload = {
        "epoch": int(epoch),
        "ckpt_version": int(ckpt_version) if ckpt_version is not None else None,
        "model": model.state_dict(),
        "opt": opt.state_dict(),
        "best_state": best_state,
        "best_ic": float(best_ic) if np.isfinite(best_ic) else -float("inf"),
        "no_improve": int(no_improve),
        "py_rng": random.getstate(),
        "np_rng": np.random.get_state(),
        "torch_rng": torch.get_rng_state(),
        "cuda_rng": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None,
    }
    path.parent.mkdir(parents=True, exist_ok=True)  # 首次缓存可能早于年度 ckpt 落盘 (目录尚未创建)
    tmp = path.with_suffix(".tmp")
    torch.save(payload, tmp)
    tmp.replace(path)


def _ic_reward(pred: np.ndarray, y: np.ndarray) -> float:
    """R^IC = corr(ŷ_t, y_t) (SPEC §4.1 ⑦ Step4). 退化返 0."""
    ic = _eval_rank_ic(pred, y)
    return float(ic) if np.isfinite(ic) else 0.0


def _eval_fusion_val(model, model_code, beta_panel, alpha_panel, theta_frames,
                     symbols, close_adj, dates, val_idxs, env, *,
                     seqb_cache: dict | None = None, seqa_cache: dict | None = None) -> float:
    """融合模型验证 RankIC (r2/r3 共用)."""
    if not val_idxs:
        return np.nan
    model.eval()
    ics = []
    with torch.no_grad():
        for i in val_idxs[-20:]:
            if i - max(SEQ_LEN, ALPHA_SEQ_LEN) + 1 < 0:
                continue
            y = _label_future_ret(close_adj, i, symbols, LABEL_HORIZON)
            valid = np.flatnonzero(np.isfinite(y))
            if len(valid) < 30:
                continue
            xb = _norm_seq_input(beta_panel, i, seqb_cache, seq_len=SEQ_LEN)[valid]
            xa = _norm_seq_input(
                alpha_panel, i, seqa_cache, seq_len=ALPHA_SEQ_LEN,
                preserve_feature_idxs=ALPHA_MARKET_FEATURE_IDXS,
            )[valid]
            theta_arr = np.stack([
                f.reindex(index=[dates[i]], columns=symbols).to_numpy(dtype=np.float32)[0]
                for f in theta_frames], axis=-1)
            xt = _winsorize_zscore_cs(theta_arr)[valid]
            tb = torch.from_numpy(xb).to(DEVICE); ta = torch.from_numpy(xa).to(DEVICE)
            tt = torch.from_numpy(xt).to(DEVICE)
            if model_code == "dtlc_rl":
                ev = torch.from_numpy(_market_env_vec(env, dates[i])).to(DEVICE)
                pred = model(tb, ta, tt, ev)[0].cpu().numpy()
            else:
                pred = model(tb, ta, tt)[0].cpu().numpy()
            ics.append(_eval_rank_ic(pred, y[valid]))
    vals = [v for v in ics if np.isfinite(v)]
    return float(np.mean(vals)) if vals else np.nan


# ============================================================================
# 融合模型 serving (训缺 ckpt → 落盘 → 加载) + 推理 — r2/r3 calc 调用
# ============================================================================

def _ensure_fusion_model(model_code: str, serving_year: int, data: dict,
                         current_t: pd.Timestamp) -> tuple[nn.Module | None, tuple]:
    """融合模型 serving (SPEC §4.6 + PHASE; 复用 r1 serving 范式). 返回 (model, inputs_bundle)."""
    key = (model_code, serving_year)
    bundle = _build_fusion_inputs(data)
    beta_frames, alpha_frames, theta_frames, symbols, close_adj, dates, env = bundle
    if key in _FUSION_CACHE:
        return _FUSION_CACHE[key], bundle
    min_seq_len = max(SEQ_LEN, ALPHA_SEQ_LEN)
    if len(symbols) < MIN_TRAIN_STOCKS or len(dates) < min_seq_len:
        return None, bundle

    if PHASE == "infer_only":
        model = _load_fusion_ckpt(model_code, serving_year, current_t=current_t, strict_pit=True)
        if model is not None:
            _FUSION_CACHE[key] = model
        return model, bundle

    existing = _load_fusion_ckpt(model_code, serving_year)
    if existing is not None:
        if PHASE == "auto":
            _FUSION_CACHE[key] = existing
        return (existing if PHASE == "auto" else None), bundle

    train_idxs, val_idxs = _train_window_indices(dates, serving_year, seq_len=min_seq_len)
    if not train_idxs:
        _log(f"{model_code} y={serving_year}: 无有效 train_idxs (dates_len={len(dates)}), 跳过")
        return None, bundle
    _log(f"{model_code} y={serving_year}: 联合训练开始 train={len(train_idxs)} val={len(val_idxs)} symbols={len(symbols)}")
    if model_code == "dtlc_linear":
        model, stats = _train_dtlc_linear_seed(serving_year, beta_frames, alpha_frames,
                                               theta_frames, symbols, close_adj, dates, train_idxs, val_idxs)
    else:
        model, stats = _train_dtlc_rl_seed(serving_year, beta_frames, alpha_frames, theta_frames,
                                           symbols, close_adj, dates, env, train_idxs, val_idxs)
    ckpt_path = _save_fusion_ckpt(model, model_code, serving_year, stats, symbols)
    # 年度 ckpt 已落盘 → epoch 断点缓存使命完成, 清理 (v0.3.3: linear/rl 均适用)
    _fusion_ckpt_path(model_code, serving_year).with_suffix(".epoch_cache.pt").unlink(missing_ok=True)
    _log(f"{model_code} y={serving_year}: ckpt → {ckpt_path.name} best_val_ic={stats['best_val_ic']}")
    if PHASE == "train_only":
        return None, bundle
    _FUSION_CACHE[key] = model
    return model, bundle


def _infer_fusion_score(model_code: str, data: dict) -> pd.Series:
    """融合模型推理 (r2 DTLC_Linear / r3 DTLC_RL). 模型缺失/数据不足 → NaN Series (降级不 crash)."""
    out_index = list(data[CLOSE].columns)
    bar_date = pd.Timestamp(_as_float(data[CLOSE]).index[-1])
    serving_year = bar_date.year

    model, bundle = _ensure_fusion_model(model_code, serving_year, data, bar_date)
    beta_frames, alpha_frames, theta_frames, symbols, _close_adj, _dates, env = bundle
    if model is None or len(symbols) < MIN_TRAIN_STOCKS:
        return pd.Series(np.nan, index=out_index, dtype=np.float32)
    inputs = _fusion_bar_inputs(beta_frames, alpha_frames, theta_frames, symbols, bar_date)
    if inputs is None:
        return pd.Series(np.nan, index=out_index, dtype=np.float32)
    x_beta, x_alpha, x_theta = inputs

    model.eval(); model.to(DEVICE)
    with torch.no_grad():
        tb = torch.from_numpy(x_beta).to(DEVICE)
        ta = torch.from_numpy(x_alpha).to(DEVICE)
        tt = torch.from_numpy(x_theta).to(DEVICE)
        if model_code == "dtlc_rl":
            ev = torch.from_numpy(_market_env_vec(env, bar_date)).to(DEVICE)
            pred = model(tb, ta, tt, ev)[0].cpu().numpy()
        else:
            pred = model(tb, ta, tt)[0].cpu().numpy()
    model.cpu()

    out = pd.Series(np.nan, index=out_index, dtype=np.float32)
    out.update(pd.Series(pred, index=symbols).reindex(out_index))
    return out


def _handle_fusion_train_artifact(model_code: str, request):
    """融合模型训练 artifact 调度 (--artifact train:<year>|all → 联合训练 ckpt, skip_score)."""
    years_raw = request.commands.get("train", ())
    if not years_raw:
        return None
    if request.data_loader is None:
        return FactorArtifactResponse(skip_score=True, message=f"{model_code} train artifact 缺 data_loader")
    return FactorArtifactResponse(
        skip_score=True,
        message=f"{model_code} train artifact 已声明 (years={list(years_raw)}); 完整联合训练由 backtest run_factor.py 发起",
        metrics={"model_code": model_code, "years": list(years_raw)},
    )


# ============================================================================
# Factor 类 (6 个: 3 子空间 + DTLC_EQUAL r1; DTLC_LINEAR r2; DTLC_RL r3)
# ============================================================================

# 子空间 Dependency 集合
_BETA_DEPS = (
    Dependency(CLOSE, window=HISTORY_WINDOW),
    Dependency(TURNOVER, window=HISTORY_WINDOW),
    Dependency(CIRC_MV, window=HISTORY_WINDOW),
    # ★ 指数 matrix 列是指数代码 (000985 等), 必须 preserve_columns=True
    #   否则 execute.py reindex(columns=个股ids) 把中证全指基准列裁成全 NaN → beta_mkt/vol/liq/sent 失效 (r1 CP1 FAIL 根因)
    Dependency(INDEX_CLOSE, window=HISTORY_WINDOW, preserve_columns=True),
    Dependency(INDEX_TURNOVER, window=HISTORY_WINDOW, preserve_columns=True),
)

_ALPHA_DEPS = (
    Dependency(OPEN, window=HISTORY_WINDOW),
    Dependency(HIGH, window=HISTORY_WINDOW),
    Dependency(LOW, window=HISTORY_WINDOW),
    Dependency(CLOSE, window=HISTORY_WINDOW),
    Dependency(CLOSE_RAW, window=HISTORY_WINDOW),
    Dependency(VOLUME, window=HISTORY_WINDOW),
    Dependency(TURNOVER, window=HISTORY_WINDOW),
)

_THETA_DEPS = (
    Dependency(CLOSE, window=HISTORY_WINDOW),
    Dependency(PE, window=HISTORY_WINDOW),
    Dependency(PB, window=HISTORY_WINDOW),
    Dependency(ROE_Q, window=HISTORY_WINDOW, sparse_ffill=True),
    Dependency(DIV_YIELD, window=HISTORY_WINDOW),
    Dependency(EPS_Q, window=HISTORY_WINDOW, sparse_ffill=True),
    Dependency(OP_PROFIT_Q, window=HISTORY_WINDOW, sparse_ffill=True),
    Dependency(OP_REVENUE_Q, window=HISTORY_WINDOW, sparse_ffill=True),
    Dependency(ROIC_Q, window=HISTORY_WINDOW, sparse_ffill=True),
)

# ----------------------------------------------------------------------------
# r2/r3 融合 Dependency 集合 (端到端一次前向需三空间全量 + market_env)
# ★ 指数/宏观 matrix 用 preserve_columns=True: 列是指数代码/宏观指标名, 不可按个股 universe 裁
#   (execute.py reindex(columns=ids) 会把 000985.SH/10Y/m2_growth_yoy 裁成 NaN, 见 base.py Dependency 文档)
# ----------------------------------------------------------------------------
# 指数行情/换手率 (beta 市场基准 + market_env #2/3/4/5) — preserve_columns
_INDEX_DEPS = (
    Dependency(INDEX_CLOSE, window=HISTORY_WINDOW, preserve_columns=True),
    Dependency(INDEX_TURNOVER, window=HISTORY_WINDOW, preserve_columns=True),
)
# market_env 专属宏观/指数估值 deps (RL state 用, SPEC §4.4.1) — preserve_columns
_MARKET_ENV_DEPS = (
    Dependency(MACRO_YIELD, window=HISTORY_WINDOW, preserve_columns=True),    # #1 10年国债
    Dependency(INDEX_PB, window=HISTORY_WINDOW, preserve_columns=True),       # #6 成长/价值 PB
    Dependency(MACRO_MONEY, window=HISTORY_WINDOW, sparse_ffill=True, preserve_columns=True),  # #7 M2 (月频 PIT)
    Dependency(MACRO_SHIBOR, window=HISTORY_WINDOW, preserve_columns=True),   # #8 Shibor ON
)
# r2 DTLC_Linear: 三子空间编码全量 (无 market_env, 监督融合)
_LINEAR_DEPS = tuple(dict.fromkeys(
    (Dependency(CLOSE, window=HISTORY_WINDOW),
     Dependency(TURNOVER, window=HISTORY_WINDOW),
     Dependency(CIRC_MV, window=HISTORY_WINDOW),
     Dependency(OPEN, window=HISTORY_WINDOW),
     Dependency(HIGH, window=HISTORY_WINDOW),
     Dependency(LOW, window=HISTORY_WINDOW),
     Dependency(CLOSE_RAW, window=HISTORY_WINDOW),
     Dependency(VOLUME, window=HISTORY_WINDOW),
     Dependency(PE, window=HISTORY_WINDOW),
     Dependency(PB, window=HISTORY_WINDOW),
     Dependency(ROE_Q, window=HISTORY_WINDOW, sparse_ffill=True),
     Dependency(DIV_YIELD, window=HISTORY_WINDOW),
     Dependency(EPS_Q, window=HISTORY_WINDOW, sparse_ffill=True),
     Dependency(OP_PROFIT_Q, window=HISTORY_WINDOW, sparse_ffill=True),
     Dependency(OP_REVENUE_Q, window=HISTORY_WINDOW, sparse_ffill=True),
     Dependency(ROIC_Q, window=HISTORY_WINDOW, sparse_ffill=True))
    + _INDEX_DEPS
))
# r3 DTLC_RL: r2 全量 + market_env 宏观 deps
_RL_DEPS = tuple(dict.fromkeys(_LINEAR_DEPS + _MARKET_ENV_DEPS))


class BetaTCNFactor(BaseFactor):
    """Beta 空间 TCN 市场风险编码 (factor_code=BETA_TCN). SPEC §6 / 表2 锚点 IC 0.0969."""

    factor_code = "BETA_TCN"
    factor_name = "Beta空间TCN市场风险编码"
    author = "panyue"
    version = "0.3.8"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "TCN 编码 5 市场特征 (beta_mkt/vol/liq/size/sent), 独立监督训练 (1-IC) 输出 score"
    origin = "research_replication"

    dependencies = _BETA_DEPS

    def handle_artifacts(self, request):
        return _handle_train_artifact("beta", request, _build_beta_features, ts=True)

    def calc(self, data: dict) -> pd.Series:
        return _infer_subspace_score("beta", data, _build_beta_features, ts=True)


class AlphaTransformerFactor(BaseFactor):
    """Alpha 空间多尺度 Transformer 量价编码 (factor_code=ALPHA_TRANSFORMER). SPEC §6 / 表4 锚点 IC 0.1137."""

    factor_code = "ALPHA_TRANSFORMER"
    factor_name = "Alpha空间多尺度Transformer量价编码"
    author = "panyue"
    version = "0.3.8"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "多尺度 Transformer 编码 13 量价特征, 独立监督训练; PINN80 消融可切换 80日/14特征"
    origin = "research_replication"

    dependencies = _ALPHA_DEPS

    def handle_artifacts(self, request):
        return _handle_train_artifact("alpha", request, _build_alpha_features, ts=True)

    def calc(self, data: dict) -> pd.Series:
        return _infer_subspace_score("alpha", data, _build_alpha_features, ts=True)


class ThetaResMLPFactor(BaseFactor):
    """Theta 空间门控残差 MLP 基本面编码 (factor_code=THETA_RESMLP). SPEC §6 / 表7 锚点 IC 0.0485."""

    factor_code = "THETA_RESMLP"
    factor_name = "Theta空间门控残差MLP基本面编码"
    author = "panyue"
    version = "0.3.8"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "门控残差 MLP 编码 8 基本面特征, 独立监督训练"
    origin = "research_replication"

    dependencies = _THETA_DEPS

    def handle_artifacts(self, request):
        return _handle_train_artifact("theta", request, _build_theta_features, ts=False)

    def calc(self, data: dict) -> pd.Series:
        return _infer_subspace_score("theta", data, _build_theta_features, ts=False)


class DTLCEqualFactor(BaseFactor):
    """DTLC 三空间等权融合对照 (factor_code=DTLC_EQUAL). SPEC §6 / 表8 锚点 IC 0.1202.

    三子 score 直接等权求和 (📖 p18 字面"直接等权求和"; 用户决策 2026-06-29, 不加 zscore)。
    r1 实现 (无需训练融合参数, 直接读三子空间 score)。
    """

    factor_code = "DTLC_EQUAL"
    factor_name = "DTLC三空间等权融合(对照)"
    author = "panyue"
    version = "0.3.8"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "三子 score 直接等权和 (📖 p18 字面 '直接等权求和')"
    origin = "research_replication"

    dependencies = (
        Dependency("BETA_TCN", window=1),
        Dependency("ALPHA_TRANSFORMER", window=1),
        Dependency("THETA_RESMLP", window=1),
    )

    def calc(self, data: dict) -> pd.Series:
        beta = data["BETA_TCN"].iloc[-1]
        alpha = data["ALPHA_TRANSFORMER"].iloc[-1]
        theta = data["THETA_RESMLP"].iloc[-1]
        all_syms = beta.index.union(alpha.index).union(theta.index)
        # 直接等权求和 (📖 p18 字面); NaN 视为 0 贡献
        b = beta.reindex(all_syms).fillna(0.0)
        a = alpha.reindex(all_syms).fillna(0.0)
        t = theta.reindex(all_syms).fillna(0.0)
        return b + a + t


class DTLCLinearFactor(BaseFactor):
    """DTLC 三空间线性 Softmax 监督融合 (factor_code=DTLC_LINEAR). SPEC §6 / 表8 锚点 IC 0.1239.

    ★ r2 实现 (本轮 r1 占位): 端到端联合训练 (三编码器 + 对比 InfoNCE + 正交约束 + 线性 Softmax 融合)。
      公式见 SPEC §4.1 ⑥: concat[E_β;E_α;E_θ] → Linear → Softmax 三维权重 → 加权和 → 预测头 → ŷ;
      总损失 = L_main(1-IC) + λ_contrast·L_InfoNCE + λ_orth·L_orth (各子空间内 InfoNCE)。
    """

    factor_code = "DTLC_LINEAR"
    factor_name = "DTLC三空间线性Softmax监督融合"
    author = "panyue"
    version = "0.3.8"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "端到端联合训练 (三编码器+对比+正交+线性Softmax融合)"
    origin = "research_replication"

    dependencies = _LINEAR_DEPS

    def handle_artifacts(self, request):
        return _handle_fusion_train_artifact("dtlc_linear", request)

    def calc(self, data: dict) -> pd.Series:
        return _infer_fusion_score("dtlc_linear", data)


class Factor(BaseFactor):
    """DTLC 强化学习解耦时序对比融合因子 (主因子, factor_code=DTLC_RL). SPEC §6 / 表10 锚点 IC 0.1250.

    ★ r3 实现 (本轮 r1 占位): PPO 强化学习动态融合三空间权重。
      公式见 SPEC §4.1 ⑦: state s_t=[E_β;E_α;E_θ;market_env_t] → Actor(FC3+Softmax) → 三维权重 a_t;
      Critic V(s_t); 加权融合 → 预测头 → ŷ_t; 奖励 r_t=R^IC+λ_s·R^stable+λ_d·R^div;
      GAE + L^CLIP + L^VF 更新 (SPEC §3.6 PPO 超参)。market_env_t 当前 8 维见 SPEC §4.4.1 (美债#9 待补)。
    """

    factor_code = "DTLC_RL"
    factor_name = "DTLC强化学习解耦时序对比融合因子"
    author = "panyue"
    version = "0.3.8"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "三解耦空间(Beta-TCN/Alpha-多尺度Transformer/Theta-门控残差MLP)+对比学习+正交约束端到端训练, PPO强化学习动态融合空间权重"
    origin = "research_replication"

    # ★ market_env_t 8 维 (SPEC §4.4.1, 美债 #9 待补 [基于关联报告证据, 8维先行]);
    #   指数/宏观 deps 用 preserve_columns=True 取按指数代码切列
    dependencies = _RL_DEPS

    def handle_artifacts(self, request):
        return _handle_fusion_train_artifact("dtlc_rl", request)

    def calc(self, data: dict) -> pd.Series:
        return _infer_fusion_score("dtlc_rl", data)
