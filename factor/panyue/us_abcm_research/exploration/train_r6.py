#!/usr/bin/env python3
"""us_abcm_research 0.3.30 daily/weekly faithful 训练器。

对齐 abcm_research r3 生效路径；模型/损失在 factor_r6.py, 数据/标签在 feature_r6.py。
口径要点:
  · 数据: 精确 6 通道 [open,high,low,close,volume,ohlc4]
    - OHLC: FMP full split-adjusted OHLC × cash-total-return adjfactor
    - volume: non-split-adjusted actual volume
    - ohlc4=(open+high+low+close)/4，直接派生且与 volume 是否为 0 无关
    - 五个价格通道 ÷ 窗口末日 close；volume 不做价格缩放
    - path-specific per-position MeanAD±7.5 winsorize + zscore (anchor < 2019)
    - 默认股票轴显式排除 ATRI；v0.3.29 隔离诊断进一步只保留当前明确普通股非 ADR
    - 修复市值不进六维特征或训练 loss，只用于 v0.3.29 验证集加权 R²
  · 标签: y_mse=rank_cdf(fwd_short) / y_rsq=rank_cdf(fwd_long) / y_eval=raw fwd_long (早停)
  · mask: train=finite(y_neu_knn240)&feat_day_available;
    serving=feat_day_available，serving 不读未来标签
  · 训练: 10年窗+1年val / warm-start同seed跨年 / Adam 1e-4 每年新建 / clip15 /
    epochs200 / patience20 (从 ep1 起算，无 warmup) / batch=1 截面日 / 逐 epoch shuffle
  · 早停: 默认等权 faithful R²；v0.3.29 隔离诊断用 T 日 log-relative 市值加权 R²
  · 年链: 2019 clean cold-start pre-roll; 2020–2026 正式发布
  · 正式 seeds = (990203, 3407, 1729, 1447, 42)
  · 2019 诊断只允许 daily/S1=990203；v0.3.30 追加月/周 20 组经济排序诊断

P14 工程标准:
  · ep 级中继保护: .resume.pt (model+opt+早停状态), 原子写入, 中断后自动续训
  · GPU 全调度: _GpuPack (fields/close/labels/scaler 常驻 GPU), _batch_gpu (全 torch 算子)

用法 (远端, 项目根为 cwd):
  data-preflight / knn-parity / build-pack / smoke / dag / verify /
  infer / diagnostic-infer / verify-serving / formal / selftest
所有命令显式选择 ``--path daily|weekly --round r3``；两路 variant/pack/checkpoint/formal 完全隔离。
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import random
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd
import torch

RESEARCH_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if "feature_r6" not in sys.modules:
    module_dir = str(Path(__file__).resolve().parent)
    if module_dir not in sys.path:
        sys.path.insert(0, module_dir)

import feature_r6 as FM      # noqa: E402, N812  数据/标签层
import factor_r6 as MODEL    # noqa: E402, N812  模型/损失层

PATH_NAME = "weekly"
ROUND_NAME = "r4"   # SPEC 0.5.0: 流动性域新 round; r3 (0.4.x 宽域) 冻结只读
VARIANT = FM.PATH_VARIANTS[PATH_NAME]
LOOKBACK, SEQUENCE_STEPS, GROUP_SIZE = FM.feature_geometry(PATH_NAME)
ROUND_DIR = Path(os.environ.get("AQH_FACTOR_ROUND_DIR") or (RESEARCH_DIR / "rounds" / ROUND_NAME))
PACK_PATH = ROUND_DIR / "cache" / f"pack_{VARIANT}.pt"
CKPT_ROOT = ROUND_DIR / "checkpoints" / "stage1" / VARIANT
SERVING_ROOT = ROUND_DIR / "results" / "stage1_serving" / VARIANT
DIAGNOSTIC_ROOT = ROUND_DIR / "results" / "stage1_diagnostic" / VARIANT
LOG_DIR = ROUND_DIR / "logs"

CANONICAL_DIAGNOSTIC_SEED = FM.SEEDS[0]
HEAD_ABLATION_SUITE = "hyperparam_v0325"
HEAD_ABLATION_EXPERIMENT_KIND = "daily_hyperparam_ablation_v0325"
FROZEN_BASELINE_REPORT_ID = "baseline_16x16_v0321"
FROZEN_BASELINE_SUITE = "head_width_v0321"
FROZEN_BASELINE_ABLATION_ID = "heads_a16_r16"
FROZEN_BASELINE_EXPERIMENT_KIND = "head_width_ablation_v0321"
BASELINE_ABLATION_CONFIG = {
    "alpha_count": FM.N_ALPHA,
    "risk_count": FM.N_RISK,
    "hidden_dim": FM.HIDDEN_DIM,
    "dropout": FM.DROPOUT,
    "lookback": FM.DAILY_LOOKBACK,
    "learning_rate": FM.LEARNING_RATE,
    "axis": "baseline",
}
HEAD_ABLATION_CONFIGS = {
    "heads_n8": {
        **BASELINE_ABLATION_CONFIG,
        "alpha_count": 8,
        "risk_count": 8,
        "axis": "head_count",
    },
    "hidden_h32": {
        **BASELINE_ABLATION_CONFIG,
        "hidden_dim": 32,
        "axis": "hidden",
    },
    "hidden_h128": {
        **BASELINE_ABLATION_CONFIG,
        "hidden_dim": 128,
        "axis": "hidden",
    },
    "dropout_d000": {
        **BASELINE_ABLATION_CONFIG,
        "dropout": 0.0,
        "axis": "dropout",
    },
    "dropout_d020": {
        **BASELINE_ABLATION_CONFIG,
        "dropout": 0.2,
        "axis": "dropout",
    },
    "lookback_lb20": {
        **BASELINE_ABLATION_CONFIG,
        "lookback": 20,
        "axis": "lookback",
    },
    "lookback_lb60": {
        **BASELINE_ABLATION_CONFIG,
        "lookback": 60,
        "axis": "lookback",
    },
    "lr_5e5": {
        **BASELINE_ABLATION_CONFIG,
        "learning_rate": 5e-5,
        "axis": "learning_rate",
    },
    "lr_2e4": {
        **BASELINE_ABLATION_CONFIG,
        "learning_rate": 2e-4,
        "axis": "learning_rate",
    },
}
MARKET_CAP_EARLY_STOP_ID = "common_logcap_r2"
MARKET_CAP_EARLY_STOP_SUITE = "common_stock_logcap_r2_v0329"
MARKET_CAP_EARLY_STOP_EXPERIMENT_KIND = (
    "daily_common_stock_logcap_early_stop_v0329"
)
MARKET_CAP_EARLY_STOP_CONFIGS = {
    MARKET_CAP_EARLY_STOP_ID: {
        **BASELINE_ABLATION_CONFIG,
        "axis": "universe_and_early_stop_weighting",
    },
}
# SPEC 0.3.32: short/long=5/10 下的早停口径 A/B。两变体除早停指标外完全一致,
# 都使用普通股轴 + 市值 pack (加权 R2 作为旁路指标必须可算), 只有 logcap 变体用加权 R2 早停。
H10_EQUAL_R2_ID = "h10_equal_r2"
H10_LOGCAP_R2_ID = "h10_logcap_r2"
H10_EARLY_STOP_SUITE = "h10_early_stop_ab_v0332"
H10_EARLY_STOP_EXPERIMENT_KIND = "daily_h10_early_stop_ab_v0332"
H10_EARLY_STOP_CONFIGS = {
    H10_EQUAL_R2_ID: {
        **BASELINE_ABLATION_CONFIG,
        "axis": "early_stop_weighting_ab",
    },
    H10_LOGCAP_R2_ID: {
        **BASELINE_ABLATION_CONFIG,
        "axis": "early_stop_weighting_ab",
    },
}
# 使用普通股轴 + 市值 pack 的候选 (决定 universe/pack/schema/preflight)
MARKET_CAP_PACK_IDS = frozenset({
    MARKET_CAP_EARLY_STOP_ID, H10_EQUAL_R2_ID, H10_LOGCAP_R2_ID,
})
# 早停指标真正使用市值加权 WLS 的候选 (只决定 metric, 不决定 pack)
# SPEC 0.3.35: 市值加权早停已删除; 该集合保留为空仅供历史 manifest 解读, 无活跃消费。
CAP_WEIGHTED_EARLY_STOP_IDS = frozenset({
    MARKET_CAP_EARLY_STOP_ID, H10_LOGCAP_R2_ID,
})
# SPEC 0.3.33 消融集 (v0333): 预测窗口冻结 5/10, 早停统一用等权 raw R2
# (0.3.32 A/B 已判定等权在分组单调性上优于 logcap)。三层:
#   T1 alpha/risk 平衡 —— 直接对准"risk 解释力 vs alpha 收益能力", 共享 lookback-30 pack
#   T2 时间几何     —— 5 日档远好于 10 日档, 说明有效信息在更短周期; 各自独立 pack
#   T3 头容量       —— alpha_count 必须 == risk_count (0.3.24 裁定)
V0333_SUITE = "h10_ablation_v0333"
V0333_EXPERIMENT_KIND = "daily_h10_ablation_v0333"
_B = BASELINE_ABLATION_CONFIG
V0333_CONFIGS = {
    "ab_wmse_p5":  {**_B, "axis": "alpha_risk_balance", "w_mse": 0.5},
    "ab_wmse_2":   {**_B, "axis": "alpha_risk_balance", "w_mse": 2.0},
    "ab_orth_p1":  {**_B, "axis": "alpha_risk_balance", "lambda_orth": 0.1},
    "ab_orth_2":   {**_B, "axis": "alpha_risk_balance", "lambda_orth": 2.0},
    "ab_lb10":     {**_B, "axis": "time_geometry", "lookback": 10},
    "ab_lb20":     {**_B, "axis": "time_geometry", "lookback": 20},
    # v0334: 中盘 rho 在 10<20<30 上单调递增且 30 是已测最大值, 向上探边界。
    # lookback 必须是 GROUP_SIZE=5 的整数倍, sequence_steps = lookback/5。
    "ab_lb45":     {**_B, "axis": "time_geometry", "lookback": 45},
    "ab_lb60":     {**_B, "axis": "time_geometry", "lookback": 60},
    "ab_heads8":   {**_B, "axis": "head_capacity", "alpha_count": 8, "risk_count": 8},
    "ab_heads24":  {**_B, "axis": "head_capacity", "alpha_count": 24, "risk_count": 24},
}
# v0333 候选同样使用普通股轴 + 市值 pack (加权 R2 需作旁路读数), 早停统一等权。
MARKET_CAP_PACK_IDS = MARKET_CAP_PACK_IDS | frozenset(V0333_CONFIGS)
# SPEC 0.3.34: 单候选。abcm 模板 + 253 排除 + rank_cdf(fwd_long) 早停 + 等权
# + 标签窗 10/20 + 分组 5/10 双持有档。logcap 早停变体撤销 (不再注册为候选)。
V0334_SUITE = "h1020_rank_equal_v0334"
V0334_EXPERIMENT_KIND = "daily_h1020_rank_equal_v0334"
V0334_ID = "rank_equal"
V0334_CONFIGS = {V0334_ID: {**BASELINE_ABLATION_CONFIG, "axis": "rank_label_no_gate"}}
DIAGNOSTIC_EXPERIMENT_CONFIGS = {
    **HEAD_ABLATION_CONFIGS,
    **MARKET_CAP_EARLY_STOP_CONFIGS,
    **H10_EARLY_STOP_CONFIGS,
    **V0333_CONFIGS,
    **V0334_CONFIGS,
}
MARKET_CAP_PACK_IDS = MARKET_CAP_PACK_IDS | frozenset(V0334_CONFIGS)
if any(
    int(config["alpha_count"]) != int(config["risk_count"])
    for config in DIAGNOSTIC_EXPERIMENT_CONFIGS.values()
):
    raise RuntimeError("SPEC 0.3.25: 所有可训练候选必须满足 alpha_count == risk_count")
HEAD_ABLATION_ID: str | None = None
ACTIVE_EXPERIMENT_SUITE = HEAD_ABLATION_SUITE
ACTIVE_EXPERIMENT_KIND = HEAD_ABLATION_EXPERIMENT_KIND
ALPHA_COUNT = FM.N_ALPHA
RISK_COUNT = FM.N_RISK
HIDDEN_DIM = FM.HIDDEN_DIM
W_MSE = FM.W_MSE
LAMBDA_ORTH = FM.LAMBDA_ORTH
DROPOUT = FM.DROPOUT
LEARNING_RATE = FM.LEARNING_RATE

FIRST_MODEL_YEAR = 2019
LAST_MODEL_YEAR = 2026
FIRST_FORMAL_YEAR = 2020
LAST_FORMAL_YEAR = 2026
PREFLIGHT_START = pd.Timestamp("2006-01-04")
PREFLIGHT_THROUGH = pd.Timestamp("2026-08-25")
# SPEC 0.3.32: short/long 由 10/20 改为 5/10 且字段名去数字化 ->
# pack/checkpoint 全量升 7, 旧产物即使 shape 兼容也必须被拒绝加载。
# SPEC 0.3.36: 基线 universe 由"清洗价格全集"收窄为可建模池 (身份轴无条件生效),
# pack 内容与 provenance 结构随之改变 -> 升 10, 拒绝旧口径 pack/checkpoint 被静默复用。
# MARKET_CAP_* 维持 9: 该分支本就走身份轴, universe 与 payload 结构均未变。
# SPEC 0.8.0 (r6): 13 -> 14。特征回到 r3 的 6 通道, 但**标签按变体改造**,
# 且 pack 内含五套标签; 与任何历史 pack 都不可互换。
BASE_PACK_SCHEMA_VERSION = 14        # 0.8.0: r6 标签改造, pack 内含五套标签
BASE_CHECKPOINT_SCHEMA_VERSION = 14  # 0.8.0: 同上
MARKET_CAP_PACK_SCHEMA_VERSION = 9
MARKET_CAP_CHECKPOINT_SCHEMA_VERSION = 9
LABEL_VARIANT = "baseline"   # SPEC 0.8.0: r6 标签变体, 由 configure_runtime 设定
PACK_VARIANT = "us_abcm_weekly_r6_label_shared"   # 共享 pack 身份 (五变体共有)
PACK_SCHEMA_VERSION = BASE_PACK_SCHEMA_VERSION
CHECKPOINT_SCHEMA_VERSION = BASE_CHECKPOINT_SCHEMA_VERSION
SERVING_SCHEMA_VERSION = 6  # 0.3.35: 数据合约迁移到自建清洗链
DIAGNOSTIC_SCHEMA_VERSION = 1
DIAGNOSTIC_SUMMARY_SCHEMA_VERSION = 5  # 0.3.35: 清洗链 + 等权
MARKET_CAP_DIAGNOSTIC_SCHEMA_VERSION = 2
MARKET_CAP_DIAGNOSTIC_SUMMARY_SCHEMA_VERSION = 6  # 0.3.35: 清洗链 + 等权
DIAGNOSTIC_GROUP_SCHEMA_VERSION = 4  # 0.3.35: 分组权重改等权 (raw_weight 恒 1)
DIAGNOSTIC_GROUP_COUNT = 20
DIAGNOSTIC_SINGLE_SIDE_COST = 0.0015
# SPEC 0.3.32: 退役 month_end (≈21 日, 不再对应任何标签窗);
# 两档分别对齐 SHORT_HORIZON 与 LONG_HORIZON (= 早停口径), 名称不含数字。
DIAGNOSTIC_GROUP_MODES = ("hold_short", "hold_long")
# SPEC 0.3.34: 与标签窗**解耦**为独立常量。早停指标是 20 日排序, 回测持有期是 5/10 日,
# 两者为不同口径, 报告时不得混用。
DIAGNOSTIC_GROUP_MODE_STEPS = {
    "hold_short": 5,
    "hold_long": 10,
}
ELIGIBILITY_POLICY = (
    "train=finite(y_neu_knn240)&feat_day_available; "
    "serving=feat_day_available only"
)
# SPEC 0.3.36: 全局唯一 universe —— 用户 2026-09-03 裁定"全局的 universe 有且只有
# 可建模池的规模"。对所有候选 (含无 ablation 的基线完整链) 无条件生效。
UNIVERSE_POLICY = {
    # SPEC 0.4.0: gild chain 轴。普通股判据 (secucategory==74 普通股 ∩
    # secumarket∈{76 AMEX, 77 NASDAQ, 78 NYSE}) 已内化进 matrix 构建, 无独立身份轴表;
    # OTC(460) 与其余美国交易所(Arca/BZX/BATS/IEX) 均在域外。
    # SPEC 0.5.0: 在可建模池 ∩ 活跃区间之上再施加**逐日 PIT 流动性域**
    #   domain(t,i) = identity_support(t,i) ∧ [ADV252(t,i) ≥ adv_min_usd ∨ pct_desc(t,i) ≤ adv_top_fraction]
    "id": "gild_chain_common_main_board_adv252_1m_or_top80_pit_v0500",
    "primary_common_rule": "gild.secucategory==74 & secumarket in {76,77,78}",
    "modelable_matrix": FM.MX_IS_MODELABLE,
    "liquidity_matrix": FM.MX_ADV,
    "liquidity_rule": "adv252 >= adv_min_usd OR pct_desc(adv252 | identity_support) <= adv_top_fraction",
    "adv_window_sessions": FM.ADV_WINDOW_SESSIONS,
    "adv_min_periods": FM.ADV_MIN_PERIODS,
    "adv_min_usd": FM.ADV_MIN_USD,
    "adv_top_fraction": FM.ADV_TOP_FRACTION,
    "liquidity_point_in_time": True,
    "liquidity_applies_to": "label_rank, knn_gate, scaler_fit, feature_eligibility, base_train_mask",
    "price_fields_masked_by_liquidity": False,
    "listed_matrix": FM.MX_SECURITY_LISTED,
    "delisted_matrix": FM.MX_SECURITY_DELISTED,
    "unknown_identity": "exclude",
    "listed_date_required": True,
    "applies_to": "all_candidates_including_baseline",
    "point_in_time": False,
    "research_only": True,
}
MARKET_CAP_UNIVERSE_POLICY = {
    # (0.4.0: 市值候选自 0.3.35 起已退役, 本 policy 仅为兼容旧产物 provenance 保留)
    "id": "current_common_non_adr_with_identity_interval_non_pit_v0329",
    "primary_common_rule": "RETIRED_FMP_IDENTITY_AXIS",
    "listed_matrix": FM.MX_SECURITY_LISTED,
    "delisted_matrix": FM.MX_SECURITY_DELISTED,
    "unknown_identity": "exclude",
    "listed_date_required": True,
    "point_in_time": False,
    "research_only": True,
}
MARKET_CAP_WEIGHTING_POLICY = {
    "id": "log_relative_market_cap_weighted_faithful_r2_v0329",
    "market_cap_matrix": FM.MX_MARKET_CAP_REPAIRED,
    "market_cap_asof": "signal_date_T",
    "raw_weight": "equal_within_group",
    "normalization": "cross_section_mean_1",
    "regression": "weighted_least_squares_[1,alpha_mean,risk]",
    "r2": "1-weighted_sse/weighted_sst",
    "training_loss_changed": False,
}


def _runtime_config_identity() -> dict[str, object]:
    return {
        "alpha_count": int(ALPHA_COUNT),
        "risk_count": int(RISK_COUNT),
        "hidden_dim": int(HIDDEN_DIM),
        "dropout": float(DROPOUT),
        "lookback": int(LOOKBACK),
        "sequence_steps": int(SEQUENCE_STEPS),
        "learning_rate": float(LEARNING_RATE),
        "w_mse": float(W_MSE),
        "lambda_orth": float(LAMBDA_ORTH),
    }


def configure_runtime(
    path: str = "weekly",
    round_name: str = "r6",
    head_ablation: str | None = None,
    label_variant: str = "baseline",
) -> None:
    """Select a faithful path or one isolated daily/2019/S1 candidate."""
    global PATH_NAME, ROUND_NAME, VARIANT, LOOKBACK, SEQUENCE_STEPS, GROUP_SIZE
    global ROUND_DIR, PACK_PATH, CKPT_ROOT, SERVING_ROOT, DIAGNOSTIC_ROOT, LOG_DIR
    global HEAD_ABLATION_ID, ALPHA_COUNT, RISK_COUNT
    global HIDDEN_DIM, DROPOUT, LEARNING_RATE, W_MSE, LAMBDA_ORTH
    global ACTIVE_EXPERIMENT_SUITE, ACTIVE_EXPERIMENT_KIND
    global PACK_SCHEMA_VERSION, CHECKPOINT_SCHEMA_VERSION
    global LABEL_VARIANT, PACK_VARIANT
    if path not in FM.PATH_VARIANTS:
        raise ValueError(f"US r3 path must be daily/weekly, got {path!r}")
    if round_name != "r6":
        raise ValueError(
            f"US 0.8.0 (r6 标签改造) requires rounds/r6, got {round_name!r}; "
            "r3/r4/r5 各轮的 pack/checkpoint 由各自的代码文件加载 "
            "(三文件带轮次号, 指纹天然隔离), 本代码只服务 r6。"
            "r3/r4/r5 各自的三件套/两件套保持原样, 其产物仍可用各自的代码加载 (construct skill §4.8 指纹隔离)。"
        )
    if (
        head_ablation is not None
        and head_ablation not in DIAGNOSTIC_EXPERIMENT_CONFIGS
    ):
        raise ValueError(
            f"未知 ablation/diagnostic experiment={head_ablation!r}; "
            f"只允许 {tuple(DIAGNOSTIC_EXPERIMENT_CONFIGS)}"
        )
    if head_ablation is not None and path != "daily":
        raise ValueError("SPEC 0.3.25 超参消融只允许 daily")
    PATH_NAME = str(path)
    ROUND_NAME = str(round_name)
    if label_variant not in FM.LABEL_VARIANTS:
        raise ValueError(f"未知标签变体 {label_variant!r}; 允许 {FM.LABEL_VARIANTS}")
    LABEL_VARIANT = str(label_variant)
    # variant 名带标签变体 —— 五个变体的 checkpoint / serving / 日志物理隔离,
    # 但**共用同一个 pack** (特征相同, pack 内含五套标签)。
    VARIANT = FM.PATH_VARIANTS[PATH_NAME].format(variant=LABEL_VARIANT)
    HEAD_ABLATION_ID = head_ablation
    if head_ablation in V0334_CONFIGS:
        ACTIVE_EXPERIMENT_SUITE = V0334_SUITE
        ACTIVE_EXPERIMENT_KIND = V0334_EXPERIMENT_KIND
        PACK_SCHEMA_VERSION = MARKET_CAP_PACK_SCHEMA_VERSION
        CHECKPOINT_SCHEMA_VERSION = MARKET_CAP_CHECKPOINT_SCHEMA_VERSION
    elif head_ablation in V0333_CONFIGS:
        ACTIVE_EXPERIMENT_SUITE = V0333_SUITE
        ACTIVE_EXPERIMENT_KIND = V0333_EXPERIMENT_KIND
        PACK_SCHEMA_VERSION = MARKET_CAP_PACK_SCHEMA_VERSION
        CHECKPOINT_SCHEMA_VERSION = MARKET_CAP_CHECKPOINT_SCHEMA_VERSION
    elif head_ablation in (H10_EQUAL_R2_ID, H10_LOGCAP_R2_ID):
        ACTIVE_EXPERIMENT_SUITE = H10_EARLY_STOP_SUITE
        ACTIVE_EXPERIMENT_KIND = H10_EARLY_STOP_EXPERIMENT_KIND
        PACK_SCHEMA_VERSION = MARKET_CAP_PACK_SCHEMA_VERSION
        CHECKPOINT_SCHEMA_VERSION = MARKET_CAP_CHECKPOINT_SCHEMA_VERSION
    elif head_ablation == MARKET_CAP_EARLY_STOP_ID:
        ACTIVE_EXPERIMENT_SUITE = MARKET_CAP_EARLY_STOP_SUITE
        ACTIVE_EXPERIMENT_KIND = MARKET_CAP_EARLY_STOP_EXPERIMENT_KIND
        PACK_SCHEMA_VERSION = MARKET_CAP_PACK_SCHEMA_VERSION
        CHECKPOINT_SCHEMA_VERSION = MARKET_CAP_CHECKPOINT_SCHEMA_VERSION
    else:
        ACTIVE_EXPERIMENT_SUITE = HEAD_ABLATION_SUITE
        ACTIVE_EXPERIMENT_KIND = HEAD_ABLATION_EXPERIMENT_KIND
        PACK_SCHEMA_VERSION = BASE_PACK_SCHEMA_VERSION
        CHECKPOINT_SCHEMA_VERSION = BASE_CHECKPOINT_SCHEMA_VERSION
    config = (
        DIAGNOSTIC_EXPERIMENT_CONFIGS[head_ablation]
        if head_ablation is not None
        else {
            **BASELINE_ABLATION_CONFIG,
            "lookback": FM.feature_geometry(PATH_NAME)[0],
        }
    )
    ALPHA_COUNT = int(config["alpha_count"])
    RISK_COUNT = int(config["risk_count"])
    if head_ablation is not None and ALPHA_COUNT != RISK_COUNT:
        raise RuntimeError(
            "SPEC 0.3.25 拒绝不对称头：alpha_count 必须等于 risk_count"
        )
    HIDDEN_DIM = int(config["hidden_dim"])
    DROPOUT = float(config["dropout"])
    LEARNING_RATE = float(config["learning_rate"])
    # SPEC 0.3.33: alpha/risk 平衡两个旋钮, 缺省即母版口径。
    W_MSE = float(config.get("w_mse", FM.W_MSE))
    LAMBDA_ORTH = float(config.get("lambda_orth", FM.LAMBDA_ORTH))
    diagnostic_lookback = int(config["lookback"]) if head_ablation is not None else None
    LOOKBACK, SEQUENCE_STEPS, GROUP_SIZE = FM.feature_geometry(
        PATH_NAME, lookback=diagnostic_lookback,
    )
    env_round = os.environ.get("AQH_FACTOR_ROUND_DIR")
    ROUND_DIR = Path(env_round) if env_round else RESEARCH_DIR / "rounds" / ROUND_NAME
    if HEAD_ABLATION_ID is None:
        # ★ SPEC 0.8.0: pack **不带标签变体** —— 五变体特征相同、只有标签不同, 故共用
        # 一个 pack (内含五套标签); 经 NFS 云盘还可跨机共享 (featurize SKILL §3.6)。
        # PACK_VARIANT = **pack 身份** (五变体共有); VARIANT = **训练身份** (带标签变体,
        # 决定 checkpoint / serving / 日志落点)。两者分开, 否则 identity 校验会把共享
        # pack 判成不匹配。
        PACK_VARIANT = FM.PATH_VARIANTS[PATH_NAME].format(variant="shared")
        PACK_PATH = ROUND_DIR / "cache" / f"pack_{PACK_VARIANT}.pt"
        CKPT_ROOT = ROUND_DIR / "checkpoints" / "stage1" / VARIANT
        DIAGNOSTIC_ROOT = ROUND_DIR / "results" / "stage1_diagnostic" / VARIANT
        LOG_DIR = ROUND_DIR / "logs"
    else:
        pack_group = f"lookback_{LOOKBACK}"
        PACK_VARIANT = VARIANT
        PACK_PATH = (
            ROUND_DIR / "cache" / ACTIVE_EXPERIMENT_SUITE
            / pack_group / f"pack_{VARIANT}.pt"
        )
        CKPT_ROOT = (
            ROUND_DIR / "checkpoints" / "stage1_diagnostic"
            / ACTIVE_EXPERIMENT_SUITE / HEAD_ABLATION_ID / VARIANT
        )
        DIAGNOSTIC_ROOT = (
            ROUND_DIR / "results" / "stage1_diagnostic"
            / ACTIVE_EXPERIMENT_SUITE / HEAD_ABLATION_ID / VARIANT
        )
        LOG_DIR = ROUND_DIR / "logs" / ACTIVE_EXPERIMENT_SUITE / HEAD_ABLATION_ID
    SERVING_ROOT = ROUND_DIR / "results" / "stage1_serving" / VARIANT


def _is_market_cap_early_stop_experiment() -> bool:
    """候选是否使用普通股轴 + 市值 pack (universe / pack / schema / preflight)。"""
    return HEAD_ABLATION_ID in MARKET_CAP_PACK_IDS


def _diagnostic_schema_version() -> int:
    return (
        MARKET_CAP_DIAGNOSTIC_SCHEMA_VERSION
        if _is_market_cap_early_stop_experiment()
        else DIAGNOSTIC_SCHEMA_VERSION
    )


def _diagnostic_summary_schema_version() -> int:
    return (
        MARKET_CAP_DIAGNOSTIC_SUMMARY_SCHEMA_VERSION
        if _is_market_cap_early_stop_experiment()
        else DIAGNOSTIC_SUMMARY_SCHEMA_VERSION
    )


def _diagnostic_metric_keys() -> set[str]:
    keys = {"oos_r2", "ic_long"}
    return keys | (
        {"oos_r2_equal_weight"}
        if _is_market_cap_early_stop_experiment()
        else set()
    )


def _early_stop_policy() -> str:
    # SPEC 0.3.35: 市值加权早停已删除, 恒为逐日等权。
    return "equal_weight_faithful_r2"


def _market_cap_manifest_fields() -> dict[str, object]:
    """SPEC 0.3.36: universe 与早停口径是所有候选 (含基线) 的必备溯源。

    旧版基线返回空 dict, checkpoint/summary 无从自证跑的是哪个 universe;
    现在恒记录, 市值候选另附加权策略。
    """
    fields: dict[str, object] = {
        "early_stop_policy": _early_stop_policy(),
        "universe_policy": (
            MARKET_CAP_UNIVERSE_POLICY
            if _is_market_cap_early_stop_experiment()
            else UNIVERSE_POLICY
        ),
    }
    if _is_market_cap_early_stop_experiment():
        fields["market_cap_weighting"] = MARKET_CAP_WEIGHTING_POLICY
    return fields


def _experiment_manifest_fields() -> dict[str, object]:
    if HEAD_ABLATION_ID is None:
        return {}
    return {
        "experiment_kind": ACTIVE_EXPERIMENT_KIND,
        "ablation_id": HEAD_ABLATION_ID,
        "ablation_axis": DIAGNOSTIC_EXPERIMENT_CONFIGS[HEAD_ABLATION_ID]["axis"],
        "ablation_config": _runtime_config_identity(),
    }


def _assert_head_ablation_scope(model_year: int, seed: int) -> None:
    if HEAD_ABLATION_ID is None:
        return
    if (
        PATH_NAME != "daily"
        or model_year != FIRST_MODEL_YEAR
        or seed != CANONICAL_DIAGNOSTIC_SEED
    ):
        raise ValueError(
            "超参消融只允许 daily/2019/S1=990203，"
            f"收到 path={PATH_NAME}, year={model_year}, seed={seed}"
        )


def _reject_head_ablation(command: str) -> None:
    if HEAD_ABLATION_ID is not None:
        raise ValueError(
            f"{command} 不接受超参消融产物；候选只能用于 2019 research diagnostic"
        )

def _log(msg: str) -> None:
    print(f"[{time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_sha256(value: object, *, field: str) -> str:
    """Fail closed unless *value* is one canonical lowercase SHA-256 digest."""
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(char not in "0123456789abcdef" for char in value)
    ):
        raise RuntimeError(f"{field} 不是规范 lowercase SHA-256")
    return value


def _code_sha256() -> dict[str, str]:
    # SPEC 0.8.0: r6 的指纹 = 三文件 (train_r6 + feature_r6 + factor_r6)。
    # ★ 带轮次号后, 改 r6 不再影响 r3/r4/r5 的既有 pack 与 checkpoint (construct skill §4.8)。
    paths = [
        Path(__file__).resolve(),
        Path(FM.__file__).resolve(),
        Path(MODEL.__file__).resolve(),
    ]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"代码指纹文件缺失: {missing}")
    return {path.name: _sha256_file(path) for path in paths}


def _pack_code_sha256() -> dict[str, str]:
    """**pack 专用**代码指纹 —— 只覆盖真正决定 pack 内容的代码 (SPEC 0.8.0, 用户 2026-09-08)。

    ★ 为什么要与 `_code_sha256()` 分开: 后者对**三个整文件**取指纹, 于是任何与 pack 内容
    无关的改动 (训练循环、dag 传参、推理逻辑…) 都会让既有 pack 失效。2026-09-08 实测代价:
    修一个 dag 往子进程传 `--label-variant` 的 bug —— 与 pack 内容毫无关系 —— 却让刚建好的
    2.42 GiB pack 作废, 要重跑 25 分钟。用户原话: 「你的指纹变化要调整, 不要啥都抛弃」。

    **pack 的内容只由两处代码决定**:
      · `feature_r6.py` 整个模块 —— matrix 装载口径、特征面板、标签构造、scaler、掩码
      · `train_r6.py::cmd_build_pack` 函数本身 —— universe 判定与 pack 组装
    训练/推理逻辑不在此列, 改它们**不应**使 pack 失效 (但仍会使 checkpoint 失效, 见下)。

    **checkpoint 仍用 `_code_sha256()` 的三文件全量指纹** —— 训练逻辑变了, 权重语义就变了,
    那是必须失效的。两级指纹各司其职。
    """
    import inspect
    fm = Path(FM.__file__).resolve()
    if not fm.is_file():
        raise FileNotFoundError(f"代码指纹文件缺失: {fm}")
    build_src = inspect.getsource(cmd_build_pack).encode("utf-8")
    return {
        fm.name: _sha256_file(fm),
        "cmd_build_pack": hashlib.sha256(build_src).hexdigest(),
    }


def _stable_pack_reference() -> str:
    """checkpoint 内只写项目根相对路径，避免机器绝对路径污染产物。"""
    research_rel = RESEARCH_DIR.resolve().relative_to(ROOT.resolve())
    cache_rel = Path("cache")
    if HEAD_ABLATION_ID is not None:
        cache_rel = cache_rel / ACTIVE_EXPERIMENT_SUITE / f"lookback_{LOOKBACK}"
    return (
        research_rel / "rounds" / ROUND_NAME / cache_rel / f"pack_{VARIANT}.pt"
    ).as_posix()


def _scaler_sha256(pack: dict) -> str:
    contiguous = np.ascontiguousarray(pack["scaler"])
    return hashlib.sha256(contiguous.view(np.uint8).reshape(-1)).hexdigest()


def _atomic_torch_save(payload: dict, path: Path, *, pickle_protocol: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        kwargs = {"pickle_protocol": pickle_protocol} if pickle_protocol is not None else {}
        torch.save(payload, tmp, **kwargs)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _atomic_json_dump(payload: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _atomic_parquet(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.parquet")
    try:
        frame.to_parquet(tmp)
        pd.testing.assert_frame_equal(pd.read_parquet(tmp), frame, check_exact=True)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _atomic_npz(output_path: Path, **arrays) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_path.with_name(f"{output_path.name}.tmp.{os.getpid()}")
    try:
        with tmp.open("wb") as handle:
            np.savez_compressed(handle, **arrays)
        os.replace(tmp, output_path)
    finally:
        tmp.unlink(missing_ok=True)


def _digest_array(digest: hashlib._Hash, key: str, value: np.ndarray) -> None:
    arr = np.asarray(value)
    digest.update(key.encode("utf-8"))
    digest.update(str(arr.dtype).encode("ascii"))
    digest.update(json.dumps(list(arr.shape)).encode("ascii"))
    if arr.dtype.kind in "OUS":
        for item in arr.reshape(-1):
            raw = str(item).encode("utf-8")
            digest.update(len(raw).to_bytes(8, "little"))
            digest.update(raw)
        return
    contiguous = np.ascontiguousarray(arr)
    raw = memoryview(contiguous.view(np.uint8).reshape(-1))
    step = 64 * 1024 * 1024
    for offset in range(0, len(raw), step):
        digest.update(raw[offset:offset + step])


def _pack_content_sha256(payload: dict) -> str:
    """构建期一次性计算 pack 事实内容摘要；避免每个年度子进程重哈希大数组。"""
    digest = hashlib.sha256()
    digest.update(str(payload["schema_version"]).encode("ascii"))
    digest.update(payload["path"].encode("utf-8"))
    digest.update(payload["variant"].encode("utf-8"))
    digest.update(json.dumps({
        "lookback": int(payload["lookback"]),
        "sequence_steps": int(payload["sequence_steps"]),
        "group_size": int(payload["group_size"]),
    }, sort_keys=True).encode("utf-8"))
    digest.update(json.dumps(payload["code_sha256"], sort_keys=True).encode("utf-8"))
    digest.update(json.dumps(
        payload["feature_contract"], sort_keys=True, separators=(",", ":")
    ).encode("utf-8"))
    keys = [
        "feature_names", "price_field_indices", "research_excluded_symbols",
        "dates", "symbols", "fields", "close_adj", "y_mse", "y_rsq",
        "y_eval", "y_eval_raw", "base_train_mask", "feature_eligibility", "scaler",
    ]
    # SPEC 0.3.36: universe 口径与身份掩码进入所有 pack 的内容 hash ——
    # 换 universe 必然换 pack_sha256, 旧口径 pack 不可能被当成同一份复用。
    digest.update(json.dumps(
        payload["universe_policy"], sort_keys=True, separators=(",", ":")
    ).encode("utf-8"))
    keys.append("identity_support")
    keys.append("liquidity_support")   # SPEC 0.5.0: 流动性域掩码进内容摘要
    if _is_market_cap_early_stop_experiment():
        digest.update(json.dumps(
            payload["market_cap_weighting"], sort_keys=True, separators=(",", ":")
        ).encode("utf-8"))
        keys.append("market_cap")
    for key in keys:
        _digest_array(digest, key, payload[key])
    return digest.hexdigest()


# SPEC 0.3.37: 四价是清洗**名义**价, 复权因子单列 —— 两者都是物理输入, 都进数据门。
DYNAMIC_MATRIX_NAMES = (
    FM.MX_OPEN, FM.MX_HIGH, FM.MX_LOW, FM.MX_CLOSE, FM.MX_VOLUME,
    FM.MX_TOTAL_RETURN_ADJ_FACTOR,
)


def _total_return_adjusted(
    name: str, adj_factor: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """清洗名义价 x 全收益复权因子 (SPEC 0.3.37 起复权在消费层做)。

    与退役的预复权 matrix `..._{o,h,l,c}_total_return_adj` 数值等价 —— 因子本身已含
    幅度上限置空, 乘出来自带同一掩码。任何要算收益的地方 (KNN parity / pack / 标签)
    都必须走本函数, 直接用名义价会把拆股跳变当成真实收益。
    """
    nominal = _load_wide(name)
    factor = adj_factor if adj_factor is not None else _load_wide(
        FM.MX_TOTAL_RETURN_ADJ_FACTOR
    )
    return nominal * factor.reindex(index=nominal.index, columns=nominal.columns)


def _legacy_matrix_bounds(path: Path) -> tuple[pd.Timestamp | None, pd.Timestamp | None]:
    frame = pd.read_parquet(path, columns=[])
    if isinstance(frame.index, pd.MultiIndex):
        level = "ann_date" if "ann_date" in frame.index.names else frame.index.names[0]
        dates = frame.index.get_level_values(level)
    else:
        dates = frame.index
    dates = pd.to_datetime(dates, errors="coerce")
    dates = dates[~pd.isna(dates)]
    if len(dates) == 0:
        return None, None
    return pd.Timestamp(dates.min()).normalize(), pd.Timestamp(dates.max()).normalize()


def _matrix_storage_bounds(matrix_root: Path, name: str) -> tuple[
        str, pd.Timestamp | None, pd.Timestamp | None, int]:
    import pyarrow.parquet as pq

    from quant_core.matrix import store

    partition_dir = store.matrix_dir(matrix_root, name)
    files = store.list_data_files(partition_dir)
    if files:
        for path in files:
            pq.read_schema(path)
        return (
            "partitioned", store.coverage_start(partition_dir),
            store.watermark(partition_dir), len(files),
        )
    legacy = matrix_root / f"{name}.parquet"
    if legacy.is_file():
        pq.read_schema(legacy)
        start, end = _legacy_matrix_bounds(legacy)
        return "legacy", start, end, 1
    raise FileNotFoundError(name)


def _preflight_matrix_names() -> tuple[tuple[str, ...], tuple[str, ...]]:
    # SPEC 0.3.36: 身份矩阵是全局 universe 的事实源, 对所有候选生效 -> 无条件进数据门。
    # SPEC 0.4.0: gild 的 ipo/delist 是**逐日 OTV**(链级端点投影到每个 bar), 不再是
    # FMP 时代的静态快照表, 故移入 dynamic 一并做覆盖期检查; 身份轴 matrix
    # (MX_PRIMARY_COMMON_NON_ADR) 已无对应 gild 产出 —— 普通股判据
    # (secucategory==74 ∩ secumarket∈{76,77,78}) 内化进 matrix 构建, 不再单独出表。
    dynamic = list(DYNAMIC_MATRIX_NAMES) + [FM.MX_IS_ACTIVE, FM.MX_ADV]   # 0.5.0: ADV252 进数据门
    # SPEC 0.6.0 (r5): 风格通道的两个新数据源同样进数据门 —— 它们现在是模型输入,
    # 覆盖期不足会直接污染第 12/14 通道, 必须与量价同等对待。
    dynamic += [FM.MX_STYLE_MARKET_CAP, FM.MX_NOMINAL_CLOSE]
    static: list[str] = [
        FM.MX_IS_MODELABLE,
        FM.MX_SECURITY_LISTED,
        FM.MX_SECURITY_DELISTED,
    ]
    if _is_market_cap_early_stop_experiment():
        dynamic.append(FM.MX_MARKET_CAP_REPAIRED)
    dynamic = list(dict.fromkeys(dynamic))   # 0.6.0: 去重 (nominal_close 两处都要)
    if any(name is None for name in dynamic + static):
        raise ValueError(
            "preflight 清单含 None —— 说明引用了 0.4.0 已退役的 FMP 常量; "
            "身份轴与市值在 gild 下无对应产出, 不得放进数据门"
        )
    return tuple(dynamic), tuple(static)


def cmd_data_preflight(args) -> int:
    """物理 matrix metadata/footer 门；动态矩阵另检查训练覆盖期。"""
    matrix_root = ROOT / ".data" / "matrix"
    require_start = pd.Timestamp(
        getattr(args, "require_start", None) or PREFLIGHT_START
    ).normalize()
    require_through = pd.Timestamp(
        getattr(args, "require_through", None) or PREFLIGHT_THROUGH
    ).normalize()
    dynamic_names, static_names = _preflight_matrix_names()
    all_names = dynamic_names + static_names
    missing_md: list[str] = []
    invalid_md: list[str] = []
    missing_data: list[str] = []
    corrupt: list[str] = []
    short: list[str] = []
    modes: dict[str, int] = {}
    for name in all_names:
        md = matrix_root / f"{name}.md"
        if not md.is_file():
            missing_md.append(name)
        else:
            text = md.read_text(encoding="utf-8")
            if not text.strip() or any(
                f"## {section}." not in text for section in range(1, 5)
            ):
                invalid_md.append(name)
        try:
            mode, start, end, _ = _matrix_storage_bounds(matrix_root, name)
        except FileNotFoundError:
            missing_data.append(name)
            continue
        except Exception as exc:
            corrupt.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        modes[mode] = modes.get(mode, 0) + 1
        if (
            name in dynamic_names
            and (
                start is None
                or end is None
                or start > require_start
                or end < require_through
            )
        ):
            short.append(
                f"{name}[{start.date() if start is not None else 'None'}→"
                f"{end.date() if end is not None else 'None'}]"
            )
    if missing_md or invalid_md or missing_data or corrupt or short:
        detail = []
        if missing_md:
            detail.append(f"缺 metadata={missing_md}")
        if invalid_md:
            detail.append(f"metadata 非四节={invalid_md}")
        if missing_data:
            detail.append(f"缺 parquet={missing_data}")
        if corrupt:
            detail.append(f"footer/schema 损坏={corrupt[:3]}")
        if short:
            detail.append(
                f"覆盖不足(要求<={require_start.date()}且>={require_through.date()})="
                f"{short}"
            )
        raise FileNotFoundError(
            "US ABCM data-preflight 失败: " + "; ".join(detail)
            + "。禁止换字段、直读 raw 或缩窗口绕过。"
        )
    _log(
        f"data-preflight: dynamic={len(dynamic_names)} static={len(static_names)} "
        f"metadata+footer PASS, coverage={require_start.date()}→"
        f"{require_through.date()} modes={modes}"
    )
    return 0


# ══════════════════════════════════════════════════════════════════════════
# Pack 构建 (matrix → 原始字段面板 + 标签 + scaler)
# ══════════════════════════════════════════════════════════════════════════

def _load_wide(name: str) -> pd.DataFrame:
    """MatrixAdapter 读全历史 → wide [date × symbol] (双索引取 ann_date 层去重)。"""
    from quant_core.data.adapter import MatrixAdapter
    df = MatrixAdapter(ROOT / ".data" / "matrix").get_matrix(name)
    if isinstance(df.index, pd.MultiIndex):
        idx = pd.to_datetime(df.index.get_level_values(0))
        df = df.copy()
        df.index = idx
        df = df[~df.index.duplicated(keep="last")]
    df.index = pd.to_datetime(df.index)
    return df.sort_index()


def _latest_static_series(frame: pd.DataFrame, *, label: str) -> pd.Series:
    if frame.empty:
        raise ValueError(f"{label} static matrix 为空")
    return frame.iloc[-1].copy()


def _common_stock_symbol_axis(
    source_symbols: list[str],
) -> tuple[list[str], dict[str, object]]:
    """SPEC 0.3.38: 股票轴 = matrix 池成员轴, factor 侧不再自行判定身份。

    universe 职能已整体下沉 matrix 层 (`fmp_us_security_static_is_modelable`, 池 =
    身份轴==1 ∩ 有 listedDate ∩ 支持区间内至少一根清洗价格 bar)。本函数只做「取池 ∩
    数据列」并留下审计, 不再复算 SPAC/ADR/流动性/listedDate 判据 —— 复算既会与 matrix
    层漂移, 也违反 P2「一个事实一个源」。

    0.3.36 曾把这里的判定从 market-cap 谓词解耦使其对基线生效; 0.3.38 让判定本身退出。
    """
    modelable = _load_wide(FM.MX_IS_MODELABLE)
    flag = pd.to_numeric(
        _latest_static_series(modelable, label="is_modelable"), errors="coerce"
    )
    pool = set(flag.index[flag.eq(1.0)].astype(str))
    selected = [symbol for symbol in source_symbols if str(symbol) in pool]
    off_pool = [symbol for symbol in source_symbols if str(symbol) not in pool]
    audit = {
        "source_symbols": int(len(source_symbols)),
        "pool_symbols_total": int(flag.eq(1.0).sum()),
        "selected_symbols": int(len(selected)),
        "off_pool_dropped": int(len(off_pool)),
        "off_pool_sample": [str(x) for x in off_pool[:10]],
        "universe_source_matrix": FM.MX_IS_MODELABLE,
        "universe_policy": "spec_0338_matrix_pool_projection",
        # 0.3.35 起 research 层 538 清单已退役, 此处恒空; 保留键以兼容既有 provenance 读取
        "research_excluded_observed": [],
        "identity_snapshot_date": str(
            pd.Timestamp(modelable.index[-1]).date()
        ),
        "point_in_time": False,
    }
    if len(selected) < FM.MIN_CROSS_SECTION:
        raise ValueError(f"池内股票轴过小: {audit}")
    if off_pool:
        # 数据列本应已是池层产出 (columns == 池), 出现池外列说明消费了中间层 matrix
        _log(
            f"SPEC 0.4.0: 输入含 {len(off_pool)} 个池外 chain (预期约 2,239) —— "
            f"gild 价格 matrix 覆盖全部 9,574 条链, 池 (7,335) 在此处投影, "
            f"差额是无 adj_factor 覆盖的链 (多为 2019 年前退市) 加 100 条缺陷链; "
            f"样例={off_pool[:10]}"
        )
    return selected, audit


def _current_identity_support(
    dates: pd.DatetimeIndex, symbols: list[str],
) -> tuple[np.ndarray, dict[str, object]]:
    """SPEC 0.3.38: 支持区间直接读 matrix 池层掩码, 不再由 factor 侧现算。

    `fmp_us_acs_eod_mdl_1d_is_active` 是 `[max(listedDate, 轴起点), delistedDate]` 的
    物化载体, 与池层四价/成交量的 NaN 边界同源 —— 这正是「每只标的有效期一致」这条
    契约的事实源。原先在此处用 listed/delisted 静态轴现算, 与 matrix 层是两套实现,
    任何一侧改动都会静默漂移。

    SPEC 0.9.0 ⑱: 在池层支持区间之上再加两道 PIT 门 —— 上市满 365 自然日、未公告退市。
    两者都只用当时可知的信息 (上市日 / 退市公告日), 故 point_in_time 由 False 转 True。

    SPEC 0.3.34: S2 门 (nominal>$5 & cap>$2亿) 已撤销 —— 压制微盘的职能移交 rank 早停
    标签, 且原门是与收益相关的内生筛选、逐日进出致"残缺语义"。此处只留支持区间。
    """
    active = _load_wide(FM.MX_IS_ACTIVE).reindex(index=dates, columns=symbols)
    values = active.to_numpy(dtype="float64")
    support = np.isfinite(values) & (values > 0.5)
    missing_cols = [s for s in symbols if s not in active.columns]
    base_days = int(support.sum())

    # ── SPEC 0.9.0 ⑱ universe_v090: 两道 PIT 剔除门 (用户 2026-09-09) ──────────
    # 静态表存「距 1970-01-01 的天数」(float32), 与 build_universe_views 的写法对齐。
    epoch = np.datetime64("1970-01-01", "D")
    day_index = (dates.to_numpy().astype("datetime64[D]") - epoch).astype("int64")

    # ① 上市年限门: t − ipo_date ≥ MIN_LISTED_DAYS 自然日。ipo 缺失 (NaN) 视为不合格 ——
    #    宁可少一只, 不可把身份不明的标的放进训练域。
    ipo = _load_wide(FM.MX_SECURITY_LISTED).reindex(columns=symbols).iloc[0].to_numpy("float64")
    age = day_index[:, None] - ipo[None, :]
    seasoned = np.isfinite(age) & (age >= FM.MIN_LISTED_DAYS)
    support &= seasoned
    seasoned_days = int(support.sum())

    # ② 退市公告门: t < delist_announce 才保留; NaN (无退市记录) 恒保留。
    #    ★ 公告中位提前 0 天 —— 这是「公告日起剔除」, 不是提前预警 (SPEC ⑱③)。
    delist_days_left = -1
    if FM.APPLY_DELIST_ANNOUNCE_CUT:
        ann = _load_wide(FM.MX_DELIST_ANNOUNCE).reindex(columns=symbols).iloc[0].to_numpy("float64")
        not_delisting = ~np.isfinite(ann)[None, :] | (day_index[:, None] < ann[None, :])
        support &= not_delisting
        delist_days_left = int(support.sum())

    audit = {
        "support_source_matrix": FM.MX_IS_ACTIVE,
        "supported_stock_days": int(support.sum()),
        "total_stock_days": int(support.size),
        "identity_only_stock_days": base_days,
        "symbols_missing_in_support_matrix": int(len(missing_cols)),
        "universe_screen": {
            "policy": "spec_0900_seasoned_and_delist_announce",
            "reason": "在 matrix 池层支持区间之上再加两道 PIT 门: "
                      "上市满 MIN_LISTED_DAYS 自然日 + 未公告退市",
            "min_listed_days": int(FM.MIN_LISTED_DAYS),
            "delist_announce_cut": bool(FM.APPLY_DELIST_ANNOUNCE_CUT),
            "delist_announce_matrix": FM.MX_DELIST_ANNOUNCE,
            "stock_days_after_is_active": base_days,
            "stock_days_after_seasoned": seasoned_days,
            "stock_days_after_delist_cut": delist_days_left,
            "dropped_by_seasoned": base_days - seasoned_days,
            "dropped_by_delist": (seasoned_days - delist_days_left) if delist_days_left >= 0 else 0,
        },
        "point_in_time": True,
    }
    if missing_cols:
        raise ValueError(
            f"{FM.MX_IS_ACTIVE} 缺 {len(missing_cols)} 个 symbol 列 "
            f"(样例 {missing_cols[:10]}); 股票轴与池层不一致"
        )
    return support.astype(bool), audit


def _liquidity_domain_support(
    dates: pd.DatetimeIndex, symbols: list[str], identity_support: np.ndarray,
) -> tuple[np.ndarray, dict[str, object]]:
    """SPEC 0.5.0 流动性域 (用户 2026-09-06 两次裁定), 逐日 PIT:

        domain(t,i) = identity_support(t,i) ∧ [ADV252(t,i) ≥ ADV_MIN_USD ∨ pct_desc(t,i) ≤ ADV_TOP_FRACTION]

    ADV252 来自 matrix `gild_us_eq_stock_1d_adv252` (过去 252 日名义 close × volume 均值, ≥63 有效日);
    分位在**当日 identity_support 内**按 ADV252 降序计算 (1/n 为最流动)。绝对子句与相对子句取并 ——
    绝对门槛跨年代不等价 (2005 年 ≥$1M 只有 1,657 只), 相对子句让早年不被过度收窄。
    返回的 support 已与 identity_support 取交。
    """
    frame = _load_wide(FM.MX_ADV)
    missing_cols = [s for s in symbols if s not in frame.columns]
    if missing_cols:
        raise ValueError(
            f"{FM.MX_ADV} 缺 {len(missing_cols)} 个 symbol 列 (样例 {missing_cols[:10]}); "
            "股票轴与流动性 matrix 不一致"
        )
    adv = frame.reindex(index=dates, columns=symbols).to_numpy(dtype=np.float64)
    identity_support = np.asarray(identity_support, dtype=bool)
    valid = identity_support & np.isfinite(adv) & (adv > 0)
    adv = np.where(valid, adv, np.nan)
    total, count = adv.shape
    abs_ok = valid & (adv >= FM.ADV_MIN_USD)
    # 降序名次: NaN 用 -inf 沉底, 名次 1 = 当日最流动
    order = np.argsort(-np.nan_to_num(adv, nan=-np.inf), axis=1, kind="stable")
    ranks = np.empty((total, count), dtype=np.int64)
    ranks[np.arange(total)[:, None], order] = np.arange(1, count + 1)[None, :]
    n_valid = valid.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        pct = ranks / np.maximum(n_valid, 1)[:, None]
    rel_ok = valid & (pct <= FM.ADV_TOP_FRACTION)
    support = abs_ok | rel_ok
    members = support.sum(axis=1)
    years = pd.DatetimeIndex(dates).year
    per_year = {
        int(y): int(np.median(members[years == y])) for y in np.unique(years)
    }
    audit = {
        "liquidity_matrix": FM.MX_ADV,
        "rule": "adv252 >= adv_min_usd OR pct_desc <= adv_top_fraction (within identity_support)",
        "adv_min_usd": FM.ADV_MIN_USD,
        "adv_top_fraction": FM.ADV_TOP_FRACTION,
        "identity_stock_days": int(identity_support.sum()),
        "adv_finite_stock_days": int(valid.sum()),
        "domain_stock_days": int(support.sum()),
        "abs_clause_stock_days": int(abs_ok.sum()),
        "rel_clause_stock_days": int(rel_ok.sum()),
        "abs_only_stock_days": int((abs_ok & ~rel_ok).sum()),
        "rel_only_stock_days": int((rel_ok & ~abs_ok).sum()),
        "members_per_day_median_by_year": per_year,
        "members_per_day_min": int(members[LOOKBACK:].min()) if total > LOOKBACK else int(members.min()),
        "point_in_time": True,
    }
    return support.astype(bool), audit


def _forward_returns(close: np.ndarray, horizon: int) -> np.ndarray:
    """T+1 到 T+1+horizon 的 forward return。"""
    total, symbols = close.shape
    out = np.full((total, symbols), np.nan, dtype=np.float64)
    if total <= horizon + 1:
        return out
    with np.errstate(invalid="ignore", divide="ignore"):
        out[:total - horizon - 1] = close[horizon + 1:] / close[1:total - horizon] - 1.0
    return out


def _server_daily_returns(close: np.ndarray) -> np.ndarray:
    """显式复刻 pandas close.pct_change() 的历史 pad 语义。"""
    return pd.DataFrame(close).ffill().pct_change(fill_method=None).to_numpy(dtype=np.float64)


def _server_feat_day_availability(
        daily_raw: np.ndarray, dates: np.ndarray,
        ref_end: str = FM.REF_END) -> np.ndarray:
    """Final six fields, ffill(limit=5), fixed pre-2019 server feat-day gate."""
    if daily_raw.ndim != 3:
        raise ValueError(f"daily_raw 应为 (T,N,F)，收到 {daily_raw.shape}")
    total, symbols, features = daily_raw.shape
    dates = np.asarray(dates)
    if dates.shape != (total,):
        raise ValueError(f"dates shape={dates.shape} != {(total,)}")
    ref = dates < np.datetime64(ref_end)
    if not ref.any():
        raise ValueError(f"feat_day scaler 无 {ref_end} 前样本")
    available = np.zeros((total, symbols), dtype=bool)
    for feature in range(features):
        slab = pd.DataFrame(daily_raw[:, :, feature]).ffill(limit=5).to_numpy(dtype=np.float64)
        slab[~np.isfinite(slab)] = np.nan
        slab[np.abs(slab) > 3.0e38] = np.nan
        values = slab[ref]
        values = values[np.isfinite(values)]
        if len(values) >= 100:
            center = float(np.mean(values))
            mean_ad = max(float(np.mean(np.abs(values - center))), 1e-8)
            lo, hi = center - FM.MAD_MULT * mean_ad, center + FM.MAD_MULT * mean_ad
            kept = values[(values >= lo) & (values <= hi)]
            mu = float(np.mean(kept)) if len(kept) else 0.0
            std = max(float(np.std(kept)), 1e-8) if len(kept) else 1.0
            slab = (np.clip(slab, lo, hi) - mu) / std
        available |= np.nan_to_num(
            slab, nan=0.0, posinf=0.0, neginf=0.0) != 0.0
    return available


def _server_knn240_availability(
        close: np.ndarray, fwd_short: np.ndarray,
        feat_day_available: np.ndarray, device_name: str = "auto",
        allow_cpu_large: bool = False, corr_window: int = 240,
        top_k: int = 30) -> np.ndarray:
    """精确复刻 finite(y_neu_knn240)，只输出 Stage-1 消费的 availability。"""
    total, symbols = close.shape
    if fwd_short.shape != (total, symbols) or feat_day_available.shape != (total, symbols):
        raise ValueError("KNN 输入 shape 不一致")
    daily_ret = _server_daily_returns(close)
    out = np.zeros((total, symbols), dtype=bool)
    if device_name == "auto":
        device_name = "cuda" if torch.cuda.is_available() else "cpu"
    device = torch.device(device_name)
    if device.type == "cpu" and symbols > 1000 and not allow_cpu_large:
        raise RuntimeError(
            f"KNN240 exact mask 为 {total}×{symbols} 全市场任务，CPU 路被围栏阻止；"
            "请在 CUDA 机器 build-pack，或仅小样本显式 --allow-cpu-knn"
        )
    _log(f"计算 KNN240 availability: T={total} N={symbols} device={device}")
    if device.type == "cuda":
        returns_t = torch.from_numpy(
            np.ascontiguousarray(daily_ret, dtype=np.float32)).to(device)
        fwd_t = torch.from_numpy(np.ascontiguousarray(fwd_short, dtype=np.float32)).to(device)
        result = torch.zeros((total, symbols), dtype=torch.bool, device=device)
        for t in range(corr_window, total):
            window = returns_t[t - corr_window:t]
            column_valid = torch.isfinite(window).all(dim=0)
            indices = torch.nonzero(column_valid, as_tuple=False).squeeze(1)
            if indices.numel() < top_k + 1:
                continue
            values = window[:, indices]
            centered = values - values.mean(dim=0, keepdim=True)
            normalized = centered / torch.clamp(
                centered.std(dim=0, unbiased=False, keepdim=True), min=1e-12)
            corr = (normalized.transpose(0, 1) @ normalized) / float(corr_window)
            corr.fill_diagonal_(float("-inf"))
            neighbours = torch.topk(
                corr, k=top_k, dim=1, largest=True, sorted=False).indices
            future = fwd_t[t, indices]
            peer = future[neighbours]
            finite = torch.isfinite(peer)
            count = finite.sum(dim=1)
            safe = torch.where(finite, peer, torch.zeros_like(peer))
            mean = safe.sum(dim=1) / torch.clamp(count, min=1)
            variance = torch.where(
                finite, (peer - mean[:, None]) ** 2, torch.zeros_like(peer)
            ).sum(dim=1) / torch.clamp(count, min=1)
            valid = torch.isfinite(future) & (torch.sqrt(variance) > 1e-12)
            result[t, indices[valid]] = True
            if t % 100 == 0:
                _log(f"KNN240 {t}/{total}: history_ok={indices.numel()}")
        out = result.cpu().numpy()
    else:
        for t in range(corr_window, total):
            window = daily_ret[t - corr_window:t].astype(np.float64)
            indices = np.where(np.isfinite(window).all(axis=0))[0]
            if len(indices) < top_k + 1:
                continue
            values = window[:, indices]
            centered = values - values.mean(axis=0, keepdims=True)
            normalized = centered / np.maximum(
                centered.std(axis=0, keepdims=True), 1e-12)
            corr = (normalized.T @ normalized) / corr_window
            np.fill_diagonal(corr, -np.inf)
            neighbours = np.argpartition(-corr, top_k, axis=1)[:, :top_k]
            future = fwd_short[t, indices]
            peer = future[neighbours]
            with np.errstate(invalid="ignore"):
                peer_std = np.nanstd(peer, axis=1)
            valid = np.isfinite(future) & (peer_std > 1e-12)
            out[t, indices[valid]] = True
    out &= feat_day_available.astype(bool)
    _log(f"KNN240 availability 完成: {int(out.sum())} 个 stock-day")
    return out


def cmd_knn_parity(args) -> int:
    cmd_data_preflight(args)
    if not torch.cuda.is_available():
        raise RuntimeError("knn-parity 必须在 CUDA 机器运行")
    close = _total_return_adjusted(FM.MX_CLOSE)   # SPEC 0.3.37: parity 必须用复权价
    source_symbols = [str(value) for value in close.columns]
    # SPEC 0.3.36: universe 全局统一为可建模池, 基线不再走恒等的
    # filter_research_symbols (538 清单退役后它不剔任何 symbol)。
    symbols, _ = _common_stock_symbol_axis(source_symbols)
    FM.validate_research_symbol_axis(symbols)
    close = close.reindex(columns=symbols)
    end = pd.Timestamp(args.end)
    dates = close.index[close.index <= end][-args.days:]
    columns = np.argsort(
        -np.isfinite(close.reindex(index=dates).to_numpy()).sum(axis=0)
    )[:args.max_symbols]
    selected_symbols = [symbols[int(index)] for index in columns]
    values = close.reindex(
        index=dates, columns=selected_symbols
    ).to_numpy(dtype=np.float64)
    # SPEC 0.3.36: 与 build-pack 同口径无条件施加身份支持区间 —— parity 校验的输入
    # 必须与 pack 实际使用的数据一致, 否则验的不是同一份面板。
    support, _ = _current_identity_support(dates, selected_symbols)
    values[~support] = np.nan
    fwd_short = _forward_returns(values, FM.SHORT_HORIZON)
    gate = np.ones_like(values, dtype=bool)
    kwargs = {"corr_window": args.corr_window, "top_k": args.top_k}
    cpu = _server_knn240_availability(
        values, fwd_short, gate, "cpu", True, **kwargs
    )
    gpu = _server_knn240_availability(
        values, fwd_short, gate, "cuda", True, **kwargs
    )
    mismatch = int(np.count_nonzero(cpu != gpu))
    _log(f"KNN parity: shape={cpu.shape} mismatch={mismatch}/{cpu.size}")
    if mismatch:
        raise AssertionError(
            f"CUDA KNN availability 与 float64 CPU 路不一致: {mismatch}"
        )
    return 0


def cmd_build_pack(args) -> int:
    """Build a fresh path-specific pack; v0.3.29 adds NON_PIT identity/cap arrays."""
    cmd_data_preflight(args)
    _log(f"build-pack path={PATH_NAME} -> {PACK_PATH}")
    # SPEC 0.3.37: matrix 只出清洗名义价与复权因子两个事实, 复权在此处做。
    adj_factor_frame = _load_wide(FM.MX_TOTAL_RETURN_ADJ_FACTOR)
    open_frame = _total_return_adjusted(FM.MX_OPEN, adj_factor_frame)
    high_frame = _total_return_adjusted(FM.MX_HIGH, adj_factor_frame)
    low_frame = _total_return_adjusted(FM.MX_LOW, adj_factor_frame)
    close_frame = _total_return_adjusted(FM.MX_CLOSE, adj_factor_frame)
    volume_frame = _load_wide(FM.MX_VOLUME)   # 成交量不复权 (SPEC §3 volume_repr)

    dates = close_frame.index[close_frame.index >= pd.Timestamp("2006-01-01")]
    if args.end:
        dates = dates[dates <= pd.Timestamp(args.end)]
    source_symbols = [str(value) for value in close_frame.columns]
    # SPEC 0.3.36: universe 全局统一为可建模池 —— 身份轴对所有候选无条件生效。
    symbols, universe_audit = _common_stock_symbol_axis(source_symbols)
    excluded_observed = tuple(universe_audit["research_excluded_observed"])
    FM.validate_research_symbol_axis(symbols)
    if excluded_observed:
        _log(
            "research exclusion applied before pack/scaler: "
            f"{list(excluded_observed)}"
        )
    if args.max_symbols:
        symbols = symbols[: args.max_symbols]
        universe_audit["selected_symbols_after_max_symbols"] = len(symbols)
    if len(dates) <= LOOKBACK or len(symbols) < FM.MIN_CROSS_SECTION:
        raise ValueError(
            f"pack axes too small: dates={len(dates)} symbols={len(symbols)}"
        )
    _log(
        f"panel: {len(dates)} days x {len(symbols)} symbols "
        f"({dates[0].date()} -> {dates[-1].date()})"
    )

    def aligned(frame: pd.DataFrame) -> np.ndarray:
        return frame.reindex(
            index=dates, columns=symbols
        ).to_numpy(dtype=np.float64)

    open_arr = aligned(open_frame)
    high_arr = aligned(high_frame)
    low_arr = aligned(low_frame)
    close_arr = aligned(close_frame)
    volume_arr = aligned(volume_frame)
    # SPEC 0.3.36: listed/delisted 支持区间同样无条件施加 —— 旧版基线把
    # identity_support 恒置 True, 等于身份轴完全不生效。
    identity_support, identity_interval_audit = _current_identity_support(
        dates, symbols
    )
    for array in (open_arr, high_arr, low_arr, close_arr, volume_arr):
        array[~identity_support] = np.nan
    _log(
        f"SPEC 0.3.38 universe (matrix 池投影): {universe_audit}; "
        f"interval={identity_interval_audit}"
    )
    # SPEC 0.5.0: 逐日 PIT 流动性域。**不置空价格字段** (刚进域的标的特征窗仍完整),
    # 只收窄标签排名 / KNN 门 / scaler 样本 / eligibility / train mask。
    # ★ SPEC 0.8.0 (r6, 用户 2026-09-08 裁定): universe **回到 r3 全域** ——
    # 不施加 r4 的流动性截断。用户理由: 「r4 为了 universe 更靠近头部做了截断,
    # 结果也没什么效果; r6 实际解决的问题和 r4 一样, 所以基准应该是 r3」。
    # 仍计算 liquidity_support 并随 pack 落盘, 但**只作只读诊断维度**, 不参与域判定。
    liquidity_support, liquidity_audit = _liquidity_domain_support(
        dates, symbols, identity_support
    )
    liquidity_audit["applies_to_domain"] = False   # r6: 只读诊断, 不收窄域
    domain_support = identity_support
    if int(domain_support[LOOKBACK:].sum(axis=1).min()) < FM.MIN_CROSS_SECTION:
        raise ValueError(f"流动性域逐日截面过小: {liquidity_audit}")
    _log(f"SPEC 0.5.0 liquidity domain: {liquidity_audit}")
    market_cap_arr: np.ndarray | None = None
    if _is_market_cap_early_stop_experiment():
        market_cap_arr = aligned(_load_wide(FM.MX_MARKET_CAP_REPAIRED))
        market_cap_arr[~identity_support] = np.nan
        market_cap_arr[
            ~np.isfinite(market_cap_arr) | (market_cap_arr <= 0)
        ] = np.nan
        _log(
            "v0.3.29 NON_PIT universe: "
            f"{universe_audit}; interval={identity_interval_audit}; "
            f"finite_cap={int(np.isfinite(market_cap_arr).sum())}"
        )

    ohlc4_arr = (open_arr + high_arr + low_arr + close_arr) / 4.0
    # SPEC 0.8.0 (r6): 特征回到 r3 的 6 通道纯量价。r5 的 8 个风格通道已判负 (⑯) 不再引入;
    # r6 的全部改动都在标签侧 (见下方 build_labels)。**d_in 恒为 6**。
    fields = np.stack(
        [open_arr, high_arr, low_arr, close_arr, volume_arr, ohlc4_arr],
        axis=2,
    ).astype(np.float32)
    if fields.shape[2] != len(FM.FIELDS) or fields.shape[2] != 6:
        raise RuntimeError(
            f"r6 特征通道数必须为 6, 实际 {fields.shape[2]} —— "
            "市值/波动率只能作标签中间量, 不得进 fields (SPEC 0.8.0 ⑰)"
        )
    FM.validate_feature_panel_contract(fields)

    fwd_short = _forward_returns(close_arr, FM.SHORT_HORIZON)
    fwd_long = _forward_returns(close_arr, FM.LONG_HORIZON)
    # SPEC 0.5.0: 标签只在域内截面排名 —— 域外 fwd 置 NaN, rank_cdf 的 n 即域内名数
    fwd_short[~domain_support] = np.nan
    fwd_long[~domain_support] = np.nan
    # ══════════════════════════════════════════════════════════════════
    # SPEC 0.8.0 (r6): 五套标签一次性构造并全部随 pack 落盘
    # ══════════════════════════════════════════════════════════════════
    # 五个变体的**特征完全相同**, 差异只在标签 —— 故只建一个 pack, 训练时按
    # LABEL_VARIANT 选用对应的一套。这样 (a) 只需一次 build-pack, (b) 经 NFS
    # 云盘可跨机共享 (卡 B 直接读卡 A 建的 pack)。
    # ★ 市值与波动率**只作标签构造的中间量**, 不进 fields (上面已硬校验 d_in==6)。
    _log("SPEC 0.8.0 (r6): 构造五套标签 (baseline/A/B/C/D/E)")
    label_mktcap = aligned(_load_wide(FM.MX_STYLE_MARKET_CAP))
    label_mktcap[~identity_support] = np.nan
    with np.errstate(invalid="ignore", divide="ignore"):
        log_market_cap = np.log(
            np.where(np.isfinite(label_mktcap) & (label_mktcap > 0), label_mktcap, np.nan)
        )
    vol_past = FM.realized_vol_past(close_arr)
    vol_fut_short = FM.realized_vol_future(close_arr, FM.SHORT_HORIZON)
    vol_fut_long = FM.realized_vol_future(close_arr, FM.LONG_HORIZON)
    # ★★ 只存**构造标签所需的中间量**, 不存六套成品标签 (2026-09-08 故障修复)。
    # 原因: 六套标签 = 6 变体 x 4 数组 x (5199x7335 float32 = 152 MB) = **3.66 GB**,
    # 使 pack 总体积达约 4.9 GB, 越过 4 GiB 边界 —— torch.save 的 zip 容器在此处被
    # **静默截断** (磁盘尚有 52 GB 空闲), 落盘 3.5-3.9 GiB 后中央目录缺失,
    # torch.load 报 "failed finding central directory"。两次构建两次同型失败。
    # 改存 5 个中间量 (760 MB) 后 pack 约 2.0 GB, 远离该边界。
    # 标签由 load_pack 按 LABEL_VARIANT **现场构造** —— build_labels 是纯函数, 幂等,
    # 每个训练进程只构造自己需要的那一套 (全量约 1-3 min, 相对 5+ 小时训练可忽略)。
    # ★ 关键: 先把标签输入**固化为 float32**, 再用它们算 baseline。
    # 因为 label_inputs 以 float32 落盘, load_pack 时现场构造读到的就是 float32;
    # 若 build-pack 这里用 float64 原值算, 两条路径的 rank_cdf 会在极接近的值上
    # 翻转排序 —— 实测差 2.33e-03, 恰好是排序量化步长 1/n。固化后两路完全一致。
    _fwd_s32 = np.where(domain_support, fwd_short, np.nan).astype(np.float32)
    _fwd_l32 = np.where(domain_support, fwd_long, np.nan).astype(np.float32)
    _lcap32 = log_market_cap.astype(np.float32)
    _vp32 = vol_past.astype(np.float32)
    _vfs32 = vol_fut_short.astype(np.float32)
    _vfl32 = vol_fut_long.astype(np.float32)
    _built_baseline = FM.build_labels(
        "baseline",
        _fwd_s32.astype(np.float64), _fwd_l32.astype(np.float64),
        domain_support, log=_log,
    )
    label_audit = {"baseline": _built_baseline.pop("audit"),
                    "note": "其余变体的标签在 load_pack 时按 label_inputs 现场构造"}
    # 顶层 y_* 存 baseline (= r3 口径), 供既有校验路径与只读诊断使用
    y_mse = _built_baseline["y_mse"]
    y_rsq = _built_baseline["y_rsq"]
    # SPEC 0.3.34: 早停标签改 rank_cdf(fwd_long), 与训练损失同口径; 单点对 SST 的贡献
    # 由无界压到有界, 市值-波动率差异自然消失, 故不再需要样本池门或市值加权保护指标。
    y_eval = _built_baseline["y_eval"]
    # raw fwd_long 仅留作 IC 旁路: 若 IC 也用 rank 标签, alpha_ic_long 会退化成 RankIC,
    # 丢失"对 raw 收益预测力"这一独立读数。
    y_eval_raw = _built_baseline["y_eval_raw"]   # = domain 掩码后的原始 fwd_long

    dates_np = dates.to_numpy(dtype="datetime64[ns]")
    feature_eligibility = _server_feat_day_availability(fields, dates_np)
    feature_eligibility &= domain_support   # 0.5.0: serving 只给域内出分; KNN 同伴也只在域内找
    base_train_mask = _server_knn240_availability(
        close_arr,
        fwd_short,
        feature_eligibility,
        device_name=args.knn_device,
        allow_cpu_large=args.allow_cpu_knn,
    )
    base_train_mask &= domain_support

    _log(
        f"fit {PATH_NAME} scaler: lookback={LOOKBACK}, "
        f"anchor<{FM.REF_END}, three streaming passes (0.5.0: 只用域内 stock-day)"
    )
    # 0.5.0: scaler 样本 = 域内 stock-day。week_norm_stats_full 以候选日 close 有限为准入
    # (ok &= isfinite(c)), 故只需把域外 close 置 NaN, 特征窗本身不动。
    scaler_close = close_arr.astype(np.float32).copy()
    scaler_close[~domain_support] = np.nan
    scaler = FM.feature_norm_stats_full(
        fields,
        scaler_close,
        dates_np,
        path=PATH_NAME,
        lookback=LOOKBACK,
        log_every=200,
    )

    # ══════════════════════════════════════════════════════════════════════
    # SPEC 0.6.0 (r5) G1 — scaler 退化位置扫描门 (fail-closed)
    # ══════════════════════════════════════════════════════════════════════
    # ⑭ 的根因是「位置级 scaler 在某个位置退化 (std -> 0), 被 1e-8 兜底后放大
    # 5e7 倍, 把浮点舍入误差变成一个伪特征通道」。旧代码对此**静默兜底**, 缺陷
    # 潜伏了 4 个 round。本门把它变成硬错误。
    #
    # ★ 但有**一个已知的结构性常数位置**必须区别对待: 窗口末日的 close 要除以
    #   窗口末日的 close, 恒等于 1.0 —— 该位置零方差是特征几何的必然结果, 不是
    #   缺陷。实测 r4 weekly pack 正是 (149, close, std=1.0e-8), 与 ⑭ 记载一致。
    #   处理方式是**规范化而非兜底**: 把该位置的 std 显式置 1.0。修复后该位置的
    #   值恒为 1.0 且 mu = 1.0, 故标准化输出恒为 0 (携带零信息, 无害);
    #   std=1.0 使其不再放大任何数值, 从根上消除 ⑭ 型放大通道。
    #
    # 判据 1e-7 的来源: ⑭ 实测 weekly 900 / daily 180 个位置中 std 的 1% 分位是
    # 0.018-0.039, 与退化位置的 1e-8 差 6 个数量级 —— 阈值落在中间任何位置都等价。
    # r5 尤其需要本门: 8 个新通道各引入 lookback 个新 scaler 位置 (weekly 共
    # 1,200 个), 必须证明其中没有第二个退化位置。
    scaler = np.asarray(scaler)
    scaler_std = scaler[3]
    scaler_mu = scaler[2]
    structural_const = (LOOKBACK - 1, FM.CLOSE_FIELD_INDEX)
    degenerate = {tuple(int(v) for v in pos) for pos in np.argwhere(scaler_std <= 1e-7)}
    unexpected = sorted(degenerate - {structural_const})
    if unexpected:
        detail = [
            f"(pos={i}, field={FM.FIELDS[j]}, std={float(scaler_std[i, j]):.3e}, "
            f"mu={float(scaler_mu[i, j]):.6f})"
            for i, j in unexpected[:20]
        ]
        raise RuntimeError(
            f"G1 scaler 退化位置扫描 FAIL: {len(unexpected)} 个**未预期**位置 "
            f"std <= 1e-7 (标准化放大 >= 1e7 倍, 会把浮点舍入误差放大成伪特征通道 "
            f"—— 见 SPEC ⑭)。前 20 个: {detail}。"
            "唯一允许的结构性常数位置是窗口末日 close (除以自己恒为 1)。"
            "禁止调高兜底值或把新位置加进白名单绕过本门; "
            "应先查该位置为何退化 (典型: 某通道在该位置恒为常数, 说明构造有误)。"
        )
    if structural_const in degenerate:
        i, j = structural_const
        mu_value = float(scaler_mu[i, j])
        if abs(mu_value - 1.0) > 1e-6:
            raise RuntimeError(
                f"G1 结构性常数位置语义校验 FAIL: (pos={i}, field={FM.FIELDS[j]}) "
                f"零方差但 mu={mu_value:.9f} != 1.0 —— 末日 close 除以自己应恒为 1.0, "
                "偏离说明归一化口径已漂移"
            )
        scaler[3][i, j] = 1.0
        _log(
            f"G1 结构性常数位置已规范化: pos={i} field={FM.FIELDS[j]} "
            f"std 1e-8 兜底 -> 1.0 (值恒为 1.0, mu=1.0, 标准化输出恒 0; "
            "从根上消除 ⑭ 型 5e7 倍放大通道)"
        )
    _log(
        f"G1 scaler 退化扫描 PASS: {scaler_std.size} 个位置 "
        f"(结构性常数 {1 if structural_const in degenerate else 0} 个已规范化为 std=1.0), "
        f"规范化后 min_std={float(scaler_std.min()):.4e}, "
        f"p01={float(np.percentile(scaler_std, 1)):.4e}"
    )

    physical_matrices = list(DYNAMIC_MATRIX_NAMES)
    payload = {
        "schema_version": PACK_SCHEMA_VERSION,
        "path": PATH_NAME,
        # ★ 写**共享 pack 身份**而非训练身份 —— 五个标签变体共用本 pack
        "variant": PACK_VARIANT,
        "trained_variants": [
            FM.PATH_VARIANTS[PATH_NAME].format(variant=_v) for _v in FM.LABEL_VARIANTS
        ],
        "feature_contract": FM.FEATURE_CONTRACT,
        "lookback": LOOKBACK,
        "sequence_steps": SEQUENCE_STEPS,
        "group_size": GROUP_SIZE,
        "feature_names": np.asarray(FM.FIELDS, dtype=str),
        "price_field_indices": np.asarray(
            FM.PRICE_FIELD_INDICES, dtype=np.int16
        ),
        "research_excluded_symbols": np.asarray(
            FM.RESEARCH_EXCLUDED_SYMBOLS, dtype=str
        ),
        "dates": dates_np,
        "symbols": np.asarray(symbols, dtype=str),
        "fields": fields,
        "close_adj": close_arr.astype(np.float32),
        "y_mse": y_mse,
        "y_rsq": y_rsq,
        "y_eval": y_eval,
        "y_eval_raw": y_eval_raw,
        "base_train_mask": base_train_mask.astype(bool),
        "feature_eligibility": feature_eligibility.astype(bool),
        "scaler": scaler,
        # SPEC 0.8.0 (r6): 存**标签构造的中间量**而非成品标签 (见上方体积说明)。
        # fwd_long 复用顶层 y_eval_raw, 故这里只需再存 fwd_short 与四个调整量。
        "label_inputs": {
            "fwd_short": _fwd_s32,
            "log_market_cap": _lcap32,
            "vol_past": _vp32,
            "vol_fut_short": _vfs32,
            "vol_fut_long": _vfl32,
        },
        "label_audit": label_audit,
        "label_variants": list(FM.LABEL_VARIANTS),
        # pack 校验用的指纹 (窄): 只覆盖决定 pack 内容的代码
        "pack_code_sha256": _pack_code_sha256(),
        # 全量三文件指纹: 仅作溯源记录, **不参与 pack 复用校验**
        "code_sha256": _code_sha256(),
        "provenance": {
            "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "recipe": (
                f"US ABCM 0.8.0 (r6 label variants) {PATH_NAME} lookback={LOOKBACK}: "
                "[open,high,low,close,volume,direct_ohlc4] (d_in=6, 回到 r3); "
                "universe = identity_support 全域 (不施加 r4 流动性截断); "
                "五套标签 baseline/A/B/C/D/E 见 label_audit; "
                "GPU/CPU 采样均用除法 (承 SPEC 0.6.0 修 ⑭ 缺陷); "
                "liquidity domain adv252>=1e6 OR top80% (PIT) on labels/knn/scaler/eligibility; "
                "rank_cdf(10/20); KNN240 train gate; label-free serving gate; "
                f"scaler_anchor<{FM.REF_END}; "
                f"research_excluded_symbols={list(FM.RESEARCH_EXCLUDED_SYMBOLS)}; "
                f"early_stop={_early_stop_policy()}"
            ),
            "matrices": physical_matrices,
            "research_universe_policy_id": FM.RESEARCH_UNIVERSE_POLICY_ID,
            "source_excluded_symbols_observed": list(excluded_observed),
            "universe_audit": universe_audit,
            "identity_interval_audit": identity_interval_audit,
            "liquidity_audit": liquidity_audit,
            "derived_fields": {
                "ohlc4": "(open+high+low+close)/4",
            },
            "label_audit": label_audit,                   # SPEC 0.8.0 (r6)
            "label_side_inputs": {
                "matrices": [FM.MX_STYLE_MARKET_CAP],
                "derived": ["vol60_past", "vol_fut10", "vol_fut20"],
                "usage": "label_construction_only",
                "note": "不进 fields; d_in 恒为 6",
            },
            "domain_policy": "identity_support_full (r3 口径, 不施加流动性截断)",
            "scaler_min_std": float(scaler_std.min()),    # G1 实测值
            "coverage_start": str(pd.Timestamp(dates[0]).date()),
            "coverage_end": str(pd.Timestamp(dates[-1]).date()),
        },
    }
    # SPEC 0.3.36: 身份三矩阵与 universe 口径进入**所有** pack 的溯源, 使 pack 能自证
    # 其 universe; 旧版只有市值候选写这些字段, 基线 pack 无从判断跑的是哪个 universe。
    # SPEC 0.4.0: 身份轴 matrix 已无对应 gild 产出 (普通股判据内化进 matrix 构建),
    # 改写入池标志与逐日掩码 —— pack 仍能自证其 universe。
    physical_matrices.extend((
        FM.MX_STYLE_MARKET_CAP,   # SPEC 0.8.0 (r6): 标签侧输入 (变体 A), 不进 fields
        FM.MX_IS_MODELABLE,
        FM.MX_IS_ACTIVE,
        FM.MX_SECURITY_LISTED,
        FM.MX_SECURITY_DELISTED,
        FM.MX_ADV,
    ))
    payload["provenance"]["matrices"] = physical_matrices
    payload.update({
        "identity_support": identity_support.astype(bool),
        "liquidity_support": liquidity_support.astype(bool),   # 0.5.0
        "universe_policy": UNIVERSE_POLICY,
    })
    if _is_market_cap_early_stop_experiment():
        if market_cap_arr is None:
            raise RuntimeError("v0.3.29 market cap array missing")
        physical_matrices.append(FM.MX_MARKET_CAP_REPAIRED)
        payload["provenance"]["matrices"] = physical_matrices
        payload.update({
            "market_cap": market_cap_arr.astype(np.float32),
            "universe_policy": MARKET_CAP_UNIVERSE_POLICY,
            "market_cap_weighting": MARKET_CAP_WEIGHTING_POLICY,
        })
    payload["pack_sha256"] = _pack_content_sha256(payload)
    _atomic_torch_save(payload, PACK_PATH, pickle_protocol=4)
    reloaded = torch.load(PACK_PATH, map_location="cpu", weights_only=False)
    if reloaded.get("pack_sha256") != payload["pack_sha256"]:
        raise RuntimeError("pack atomic readback identity mismatch")
    _log(
        f"pack complete: fields={fields.shape} scaler={scaler.shape} -> {PACK_PATH}"
    )
    return 0


def load_pack() -> dict:
    # SPEC 0.8.0 (r6): pack 内含五套标签, 按当前 LABEL_VARIANT 覆盖顶层 y_*,
    # 使训练/推理代码完全不必感知变体 —— 它们仍只读 pack["y_mse"] 等既有键。
    def _apply_label_variant(pack: dict) -> dict:
        if LABEL_VARIANT == "baseline":
            # 顶层 y_* 本就是 baseline, 无需重算
            pack["active_label_variant"] = "baseline"
            return pack
        li = pack.get("label_inputs")
        if not isinstance(li, dict):
            raise ValueError("r6 pack 缺 label_inputs —— 该 pack 不是 r6 构建的")
        # ★ 必须用**精确的 domain**, 不能用 isfinite(y_eval_raw) 近似 ——
        # 后者会漏掉"域内但 fwd 标签为 NaN"的格 (末尾 h+1 天、停牌等), 使截面参与者
        # 与 build-pack 时不一致。实测该近似令 baseline 重算与落盘值差 1.88e-2。
        # r6 的 domain_support == identity_support (全域, 不施加流动性截断), 直接取用。
        domain = np.asarray(pack["identity_support"], dtype=bool)
        built = FM.build_labels(
            LABEL_VARIANT,
            np.asarray(li["fwd_short"], dtype=np.float64),
            np.asarray(pack["y_eval_raw"], dtype=np.float64),
            domain,
            log_market_cap=np.asarray(li["log_market_cap"], dtype=np.float64),
            vol_past=np.asarray(li["vol_past"], dtype=np.float64),
            vol_fut_short=np.asarray(li["vol_fut_short"], dtype=np.float64),
            vol_fut_long=np.asarray(li["vol_fut_long"], dtype=np.float64),
            log=_log,
        )
        built.pop("audit", None)
        for _k in ("y_mse", "y_rsq", "y_eval", "y_eval_raw"):
            pack[_k] = built[_k]
        pack["active_label_variant"] = LABEL_VARIANT
        return pack

    if not PACK_PATH.exists():
        raise FileNotFoundError(f"pack 不存在, 先跑 build-pack: {PACK_PATH}")
    pack = torch.load(PACK_PATH, map_location="cpu", weights_only=False)
    required = {
        "schema_version", "path", "variant", "feature_contract",
        "feature_names", "price_field_indices", "research_excluded_symbols", "dates", "symbols", "fields",
        "lookback", "sequence_steps", "group_size",
        "close_adj", "y_mse", "y_rsq", "y_eval", "y_eval_raw", "base_train_mask",
        "feature_eligibility", "scaler", "code_sha256", "pack_sha256",
    }
    required.update({"identity_support", "universe_policy"})  # SPEC 0.3.36 全局 universe
    required.add("liquidity_support")   # SPEC 0.5.0 流动性域
    if _is_market_cap_early_stop_experiment():
        required.update({"market_cap", "market_cap_weighting"})
    missing = required - set(pack)
    if missing:
        raise ValueError(f"pack 缺字段 {sorted(missing)}，必须重新 build-pack")
    identity = (
        pack["schema_version"],
        pack["path"],
        pack["variant"],
        pack["lookback"],
        pack["sequence_steps"],
        pack["group_size"],
    )
    expected = (
        # 用 PACK_VARIANT (共享身份) 而非 VARIANT (训练身份): 五变体共用同一 pack
        PACK_SCHEMA_VERSION, PATH_NAME, PACK_VARIANT,
        LOOKBACK, SEQUENCE_STEPS, GROUP_SIZE,
    )
    if identity != expected:
        raise ValueError(f"pack identity={identity} != {expected}")
    # ★ 只比对**决定 pack 内容的代码** (feature_r6 + cmd_build_pack), 不比对训练/推理逻辑。
    # 旧 pack 没有 pack_code_sha256 键时, 退回比对全量指纹中的 feature 文件那一项 ——
    # 使 2026-09-08 之前建的 pack 在只改了训练逻辑的情况下仍可复用。
    _want = _pack_code_sha256()
    _got = pack.get("pack_code_sha256")
    if _got is None:
        _fm_name = Path(FM.__file__).resolve().name
        _legacy = pack.get("code_sha256") or {}
        if _legacy.get(_fm_name) != _want[_fm_name]:
            raise ValueError(
                f"pack 特征层代码指纹漂移 ({_fm_name})，拒绝复用: {PACK_PATH}"
            )
        _log(f"pack 无 pack_code_sha256 (旧格式)，已按 {_fm_name} 指纹校验通过")
    elif _got != _want:
        _diff = [k for k in set(_want) | set(_got) if _want.get(k) != _got.get(k)]
        raise ValueError(
            f"pack 代码指纹漂移于 {_diff}，拒绝复用: {PACK_PATH}。"
            "注意本校验只覆盖 feature 模块与 cmd_build_pack —— 若你只改了训练/推理逻辑, "
            "不应触发本错误。"
        )
    if not isinstance(pack["pack_sha256"], str) or len(pack["pack_sha256"]) != 64:
        raise ValueError("pack_sha256 非法")
    if pack["feature_contract"] != FM.FEATURE_CONTRACT:
        raise ValueError("pack feature_contract mismatch")
    if tuple(np.asarray(pack["feature_names"]).astype(str)) != FM.FIELDS:
        raise ValueError("pack feature_names/order mismatch")
    if tuple(np.asarray(pack["price_field_indices"]).astype(int)) != (
        FM.PRICE_FIELD_INDICES
    ):
        raise ValueError("pack price_field_indices mismatch")
    if tuple(np.asarray(pack["research_excluded_symbols"]).astype(str)) != (
        FM.RESEARCH_EXCLUDED_SYMBOLS
    ):
        raise ValueError("pack research_excluded_symbols mismatch")
    shape = (len(pack["dates"]), len(pack["symbols"]))
    for key in ("close_adj", "y_mse", "y_rsq", "y_eval", "y_eval_raw", "base_train_mask", "feature_eligibility"):
        if np.asarray(pack[key]).shape != shape:
            raise ValueError(f"pack {key} shape={np.asarray(pack[key]).shape} != {shape}")
    if np.asarray(pack["fields"]).shape != shape + (len(FM.FIELDS),):
        raise ValueError("pack fields shape 不匹配")
    expected_scaler = (4, LOOKBACK, len(FM.FIELDS))
    scaler = np.asarray(pack["scaler"])
    if scaler.shape != expected_scaler or not np.isfinite(scaler).all():
        raise ValueError(
            f"pack scaler shape/finite mismatch: {scaler.shape} != {expected_scaler}"
        )
    actual = _pack_content_sha256({k: v for k, v in pack.items() if k != "pack_sha256"})
    if actual != pack["pack_sha256"]:
        raise ValueError("pack canonical 内容摘要不匹配")
    raw_dates = np.asarray(pack["dates"])
    raw_symbols = np.asarray(pack["symbols"])
    if raw_dates.ndim != 1 or raw_symbols.ndim != 1 or not len(raw_dates) or not len(raw_symbols):
        raise ValueError(
            f"pack axes invalid: dates={raw_dates.shape} symbols={raw_symbols.shape}"
        )
    dates_day = raw_dates.astype("datetime64[D]")
    if np.isnat(dates_day).any() or (
        len(dates_day) > 1 and np.any(dates_day[1:] <= dates_day[:-1])
    ):
        raise ValueError("pack dates contain NaT, duplicates, or non-increasing values")
    symbols_text = np.asarray([str(value) for value in raw_symbols.tolist()])
    if any(not value for value in symbols_text) or len(set(symbols_text.tolist())) != len(symbols_text):
        raise ValueError("pack symbols contain empty or duplicate values")
    FM.validate_research_symbol_axis(raw_symbols)
    FM.validate_feature_panel_contract(pack["fields"])
    for key in ("close_adj", "y_mse", "y_rsq", "y_eval", "y_eval_raw"):
        if np.isinf(np.asarray(pack[key])).any():
            raise ValueError(f"pack {key} contains +/-inf")
    if np.asarray(pack["base_train_mask"]).dtype != np.bool_:
        raise ValueError("pack base_train_mask must be bool")
    if np.asarray(pack["feature_eligibility"]).dtype != np.bool_:
        raise ValueError("pack feature_eligibility must be bool")
    # SPEC 0.3.36: 身份掩码与 universe 口径对所有 pack 无条件校验。
    support = np.asarray(pack["identity_support"])
    if support.shape != shape or support.dtype != np.bool_:
        raise ValueError("pack identity_support shape/dtype mismatch")
    expected_universe = (
        MARKET_CAP_UNIVERSE_POLICY
        if _is_market_cap_early_stop_experiment()
        else UNIVERSE_POLICY
    )
    if pack["universe_policy"] != expected_universe:
        raise ValueError("pack universe_policy mismatch")
    if np.any(np.asarray(pack["feature_eligibility"]) & ~support):
        raise ValueError("feature_eligibility escapes identity_support")
    if np.any(np.asarray(pack["base_train_mask"]) & ~support):
        raise ValueError("base_train_mask escapes identity_support")
    # SPEC 0.5.0: 流动性域掩码同样无条件校验
    liquidity = np.asarray(pack["liquidity_support"])
    if liquidity.shape != shape or liquidity.dtype != np.bool_:
        raise ValueError("pack liquidity_support shape/dtype mismatch")
    if np.any(liquidity & ~support):
        raise ValueError("liquidity_support escapes identity_support")
    # ★ SPEC 0.8.0 (r6): universe 回到 r3 全域, 流动性掩码降为**只读诊断维度**,
    # 不再约束 eligibility / train mask —— 故 r4 时代的这两条包含关系校验不再适用。
    # 保留 liquidity_support 与 identity 的包含关系校验 (上面那条), 它仍然成立。
    if np.any(liquidity & ~support):
        raise ValueError("liquidity_support escapes identity_support")
    if _is_market_cap_early_stop_experiment():
        cap = np.asarray(pack["market_cap"])
        if cap.shape != shape or np.isinf(cap).any():
            raise ValueError("pack market_cap shape/finite contract mismatch")
        if np.any(np.isfinite(cap) & (cap <= 0)):
            raise ValueError("pack market_cap finite values must be positive")
        if pack["market_cap_weighting"] != MARKET_CAP_WEIGHTING_POLICY:
            raise ValueError("pack market_cap_weighting mismatch")
    # SPEC 0.8.0 (r6): 最后按当前标签变体覆盖顶层 y_*
    return _apply_label_variant(pack)


def cmd_verify_pack(args) -> int:
    """Read-only verification gate for one path-specific physical pack."""
    pack = load_pack()
    result = {
        "schema": "aqh.us_abcm.pack_verification.v1",
        "round": ROUND_NAME,
        "path": PATH_NAME,
        "variant": VARIANT,
        "pack_path": str(PACK_PATH.resolve()),
        "pack_sha256": pack["pack_sha256"],
        "feature_contract": pack["feature_contract"],
        "date_count": int(len(pack["dates"])),
        "symbol_count": int(len(pack["symbols"])),
        "feature_count": int(np.asarray(pack["fields"]).shape[2]),
        "scaler_shape": list(np.asarray(pack["scaler"]).shape),
    }
    # SPEC 0.3.36: universe 读数是所有 pack 的必备验收项。
    support = np.asarray(pack["identity_support"], dtype=bool)
    result.update({
        "universe_policy": pack["universe_policy"],
        "universe_audit": pack["provenance"].get("universe_audit", {}),
        "identity_interval_audit": pack["provenance"].get(
            "identity_interval_audit", {}
        ),
        "identity_supported_stock_days": int(support.sum()),
        # SPEC 0.5.0
        "liquidity_audit": pack["provenance"].get("liquidity_audit", {}),
        "liquidity_supported_stock_days": int(
            np.asarray(pack["liquidity_support"], dtype=bool).sum()
        ),
    })
    if _is_market_cap_early_stop_experiment():
        cap = np.asarray(pack["market_cap"], dtype=np.float32)
        result.update({
            "market_cap_weighting": pack["market_cap_weighting"],
            "finite_positive_market_cap_stock_days": int(
                np.count_nonzero(np.isfinite(cap) & (cap > 0))
            ),
        })
    output = getattr(args, "output", None)
    if output:
        _atomic_json_dump(result, Path(output))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


# ══════════════════════════════════════════════════════════════════════════
# 窗口划分 + 训练
# ══════════════════════════════════════════════════════════════════════════

def _year_of(dates: np.ndarray) -> np.ndarray:
    return dates.astype("datetime64[Y]").astype(int) + 1970


def window_indices(pack: dict, model_year: int) -> tuple[list[int], list[int], np.ndarray]:
    """train = 自然年 [Y−11, Y−2] (10 年); val = Y−1 裁尾 12; 均要求 t ≥ LOOKBACK。
    label_end 越过 val 年末的样本置 NaN (前视纪律)."""
    years = _year_of(pack["dates"])
    tr_lo, tr_hi = model_year - 1 - FM.TRAIN_WINDOW_YEARS, model_year - 2
    train_idx = [t for t in range(LOOKBACK, len(years))
                 if tr_lo <= years[t] <= tr_hi]
    val_all = [t for t in range(LOOKBACK, len(years)) if years[t] == model_year - 1]
    if len(val_all) <= FM.VAL_TAIL_TRIM_DAYS:
        raise ValueError(f"val 年 {model_year-1} 截面不足: {len(val_all)}")
    val_idx = val_all[: -FM.VAL_TAIL_TRIM_DAYS]
    if not train_idx:
        raise ValueError(f"train 窗 [{tr_lo},{tr_hi}] 无样本 (数据起点不足)")

    y_eval = pack["y_eval"].copy()
    val_year_last_t = val_all[-1]
    for t in val_idx:
        if t + FM.LONG_HORIZON + 1 > val_year_last_t:
            y_eval[t, :] = np.nan
    return train_idx, val_idx, y_eval


def _ckpt_path(year: int, seed: int) -> Path:
    return CKPT_ROOT / str(year) / f"seed_{seed}.pt"


def _resume_path(year: int, seed: int) -> Path:
    ckpt = _ckpt_path(year, seed)
    return ckpt.with_name(ckpt.stem + ".resume.pt")


def _epoch_metrics_path(year: int, seed: int) -> Path:
    ckpt = _ckpt_path(year, seed)
    return ckpt.with_name(ckpt.stem + ".epoch_metrics.jsonl")


def _owner_path(year: int, seed: int) -> Path:
    return _ckpt_path(year, seed).with_suffix(".owner.lock")


@contextmanager
def _checkpoint_ownership(year: int, seed: int):
    """OS advisory lock：进程退出自动释放，跨 DAG/终端互斥同一 year/seed。"""
    path = _owner_path(year, seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            handle.seek(0)
            owner = handle.read().strip() or "unknown"
            raise RuntimeError(f"checkpoint ownership 已被占用: {path}; owner={owner}") from exc
        owner = {
            "pid": os.getpid(), "host": socket.gethostname(),
            "year": year, "seed": seed, "variant": VARIANT,
            "acquired_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "alpha_count": ALPHA_COUNT, "risk_count": RISK_COUNT,
            **_experiment_manifest_fields(),
        }
        handle.seek(0)
        handle.truncate()
        handle.write(json.dumps(owner, ensure_ascii=False))
        handle.flush()
        os.fsync(handle.fileno())
        yield owner
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def _required_checkpoint_manifest() -> set[str]:
    required = {
        "schema_version", "path", "variant", "model_year", "seed",
        "alpha_count", "risk_count", "code_sha256", "pack_sha256",
        "best_val_r2", "best_epoch",
        "initial_warm_start", "resume_epoch", "previous_checkpoint",
        "previous_checkpoint_sha256", "train_asof", "label_cutoff",
        "serving_start", "serving_end", "symbol_universe_asof",
        "eligibility_policy", "scaler_path", "scaler_sha256", "recipe",
    }
    if HEAD_ABLATION_ID is not None:
        required.update({
            "experiment_kind", "ablation_id", "ablation_axis", "ablation_config",
            "epoch_metrics_path", "epoch_metrics_sha256",
        })
    required.update({"early_stop_policy", "universe_policy"})  # SPEC 0.3.36
    if _is_market_cap_early_stop_experiment():
        required.add("market_cap_weighting")
    return required


def _validate_checkpoint(
        path: Path, year: int, seed: int, pack: dict,
        *, require_state: bool = True) -> dict:
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"checkpoint 缺失/为空: {path}")
    try:
        payload = torch.load(path, map_location="cpu", weights_only=False)
    except Exception as exc:
        raise ValueError(f"checkpoint 不可读: {path} ({exc})") from exc
    if not isinstance(payload, dict):
        raise TypeError(f"checkpoint payload 非 dict: {path}")
    manifest = payload.get("manifest")
    if not isinstance(manifest, dict):
        raise ValueError(f"checkpoint 缺 manifest: {path}")
    missing = _required_checkpoint_manifest() - set(manifest)
    if missing:
        raise ValueError(f"checkpoint manifest 缺字段 {sorted(missing)}: {path}")
    identity = (
        manifest.get("schema_version"), manifest.get("path"),
        manifest.get("variant"), manifest.get("model_year"), manifest.get("seed"),
        manifest.get("alpha_count"), manifest.get("risk_count"),
        manifest.get("code_sha256"), manifest.get("pack_sha256"),
    )
    expected = (
        CHECKPOINT_SCHEMA_VERSION, PATH_NAME, VARIANT, year, seed,
        ALPHA_COUNT, RISK_COUNT, _code_sha256(), pack["pack_sha256"],
    )
    if identity != expected:
        raise ValueError(f"checkpoint identity 不匹配: {identity} != {expected}")
    for key, value in {
        **_experiment_manifest_fields(),
        **_market_cap_manifest_fields(),
    }.items():
        if manifest.get(key) != value:
            raise ValueError(
                f"checkpoint {key}={manifest.get(key)!r} != {value!r}"
            )
    best_r2 = float(manifest["best_val_r2"])
    best_epoch = int(manifest["best_epoch"])
    if not np.isfinite(best_r2) or best_epoch < 1:
        raise ValueError(f"checkpoint best 无效: R2={best_r2}, epoch={best_epoch}")
    if year == FIRST_MODEL_YEAR:
        if manifest["initial_warm_start"] != f"cold-start@{FIRST_MODEL_YEAR}":
            raise ValueError(f"{year} 非 clean cold-start: {manifest['initial_warm_start']}")
        if manifest["previous_checkpoint"] is not None:
            raise ValueError(f"{year} 不应有 previous_checkpoint")
    else:
        previous = _ckpt_path(year - 1, seed)
        expected_previous = str(previous.relative_to(CKPT_ROOT))
        expected_name = f"seed_{seed}.pt"
        if not str(manifest["initial_warm_start"]).startswith(
                f"warm-start←{expected_name}("):
            raise ValueError(f"{year} 未保留上一年 warm-start 血缘")
        if manifest["previous_checkpoint"] != expected_previous:
            raise ValueError(
                f"{year} previous_checkpoint={manifest['previous_checkpoint']!r} "
                f"!= {expected_previous!r}"
            )
        if not previous.is_file():
            raise FileNotFoundError(f"{year} 上一年 checkpoint 缺失: {previous}")
        actual_previous_sha = _sha256_file(previous)
        if manifest["previous_checkpoint_sha256"] != actual_previous_sha:
            raise ValueError(
                f"{year} previous_checkpoint_sha256 与实际上一年文件不一致"
            )
    if require_state:
        MODEL.validate_model_state_dict(
            payload.get("state_dict"), context=f"checkpoint {path}",
            path=PATH_NAME, alpha_count=ALPHA_COUNT, risk_count=RISK_COUNT,
            hidden_dim=HIDDEN_DIM, dropout=DROPOUT,
            lookback=LOOKBACK if HEAD_ABLATION_ID is not None else None,
        )
    train_asof = pd.Timestamp(manifest["train_asof"])
    label_cutoff = pd.Timestamp(manifest["label_cutoff"])
    serving_start = pd.Timestamp(manifest["serving_start"])
    serving_end = pd.Timestamp(manifest["serving_end"])
    universe_asof = pd.Timestamp(manifest["symbol_universe_asof"])
    if label_cutoff > train_asof:
        raise ValueError(f"label_cutoff={label_cutoff} > train_asof={train_asof}")
    if not (train_asof < serving_start <= serving_end <= universe_asof):
        raise ValueError(
            "checkpoint 时间边界非法: "
            f"train={train_asof}, serving={serving_start}→{serving_end}, "
            f"universe={universe_asof}"
        )
    if serving_start.year != year or serving_end.year != year:
        raise ValueError(f"checkpoint serving 年份不属于 model_year={year}")
    expected_universe_asof = pd.Timestamp(np.asarray(pack["dates"])[-1]).normalize()
    if universe_asof != expected_universe_asof:
        raise ValueError(
            f"symbol_universe_asof={universe_asof} != pack={expected_universe_asof}"
        )
    if manifest["eligibility_policy"] != ELIGIBILITY_POLICY:
        raise ValueError("checkpoint eligibility_policy 漂移")
    if manifest["scaler_path"] != _stable_pack_reference():
        raise ValueError(f"checkpoint scaler_path 漂移: {manifest['scaler_path']}")
    if manifest["scaler_sha256"] != _scaler_sha256(pack):
        raise ValueError("checkpoint scaler_sha256 与 pack 实际 scaler 不一致")
    if HEAD_ABLATION_ID is not None:
        expected_metrics_path = _epoch_metrics_path(year, seed)
        expected_metrics_ref = expected_metrics_path.relative_to(CKPT_ROOT).as_posix()
        if manifest["epoch_metrics_path"] != expected_metrics_ref:
            raise ValueError("checkpoint epoch_metrics_path 漂移")
        if not expected_metrics_path.is_file():
            raise FileNotFoundError(
                f"checkpoint epoch metrics 缺失: {expected_metrics_path}"
            )
        if manifest["epoch_metrics_sha256"] != _sha256_file(expected_metrics_path):
            raise ValueError("checkpoint epoch_metrics_sha256 漂移")
    return payload


def _save_resume(
        path: Path, model, optimizer, epoch: int, best_state,
        best_r2: float, best_epoch: int, patience: int, *,
        model_year: int, seed: int, pack: dict, initial_warm_start: str,
        previous_checkpoint: str | None, previous_checkpoint_sha256: str | None,
        rng: np.random.RandomState, epoch_metrics: dict) -> None:
    payload = {
        "schema_version": CHECKPOINT_SCHEMA_VERSION,
        "path": PATH_NAME, "variant": VARIANT,
        "model_year": model_year, "seed": seed,
        "alpha_count": ALPHA_COUNT, "risk_count": RISK_COUNT,
        "code_sha256": _code_sha256(), "pack_sha256": pack["pack_sha256"],
        "model": model.state_dict(), "optimizer": optimizer.state_dict(),
        "epoch": int(epoch), "best_state": best_state,
        "best_r2": float(best_r2), "best_epoch": int(best_epoch),
        "patience": int(patience), "initial_warm_start": initial_warm_start,
        "previous_checkpoint": previous_checkpoint,
        "previous_checkpoint_sha256": previous_checkpoint_sha256,
        "epoch_metrics": epoch_metrics,
        "numpy_rng_state": rng.get_state(),
        "torch_rng_state": torch.get_rng_state(),
        "cuda_rng_state_all": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else [],
        **_experiment_manifest_fields(),
        **_market_cap_manifest_fields(),
    }
    _atomic_torch_save(payload, path)


def _load_resume(
        path: Path, model, optimizer, *, model_year: int, seed: int,
        pack: dict, expected_initial_warm_start: str,
        expected_previous_checkpoint: str | None,
        expected_previous_sha256: str | None,
        rng: np.random.RandomState) -> tuple[int, object, float, int, int, int]:
    """严格恢复 resume；任一身份/内容错误都保留文件并 fail-closed。"""
    try:
        payload = torch.load(path, map_location="cpu", weights_only=False)
    except Exception as exc:
        raise RuntimeError(f"resume 不可读，保留待审计: {path} ({exc})") from exc
    identity = (
        payload.get("schema_version"), payload.get("path"), payload.get("variant"),
        payload.get("model_year"), payload.get("seed"),
        payload.get("alpha_count"), payload.get("risk_count"), payload.get("code_sha256"),
        payload.get("pack_sha256"), payload.get("initial_warm_start"),
        payload.get("previous_checkpoint"), payload.get("previous_checkpoint_sha256"),
    )
    expected = (
        CHECKPOINT_SCHEMA_VERSION, PATH_NAME, VARIANT, model_year, seed,
        ALPHA_COUNT, RISK_COUNT, _code_sha256(), pack["pack_sha256"], expected_initial_warm_start,
        expected_previous_checkpoint, expected_previous_sha256,
    )
    if identity != expected:
        raise RuntimeError(f"resume identity 漂移，保留待审计: {identity} != {expected}")
    for key, value in {
        **_experiment_manifest_fields(),
        **_market_cap_manifest_fields(),
    }.items():
        if payload.get(key) != value:
            raise RuntimeError(
                f"resume {key} 漂移，保留待审计: "
                f"{payload.get(key)!r} != {value!r}"
            )
    required = {
        "model", "optimizer", "epoch", "best_state", "best_r2", "best_epoch",
        "patience", "epoch_metrics", "numpy_rng_state", "torch_rng_state",
        "cuda_rng_state_all",
    }
    missing = required - set(payload)
    if missing:
        raise RuntimeError(f"resume 缺字段 {sorted(missing)}，保留待审计: {path}")
    epoch_metrics = payload["epoch_metrics"]
    if (
        not isinstance(epoch_metrics, dict)
        or int(epoch_metrics.get("epoch", -1)) != int(payload["epoch"])
    ):
        raise RuntimeError(f"resume epoch_metrics 与 epoch 不一致，保留待审计: {path}")
    _record_epoch_metrics(_metrics_path_from_resume(path), epoch_metrics)
    model.load_state_dict(payload["model"])
    optimizer.load_state_dict(payload["optimizer"])
    device = next(model.parameters()).device
    for state in optimizer.state.values():
        for key, value in list(state.items()):
            if isinstance(value, torch.Tensor):
                state[key] = value.to(device)
    rng.set_state(payload["numpy_rng_state"])
    torch.set_rng_state(payload["torch_rng_state"].cpu())
    if torch.cuda.is_available() and payload["cuda_rng_state_all"]:
        torch.cuda.set_rng_state_all([state.cpu() for state in payload["cuda_rng_state_all"]])
    epoch = int(payload["epoch"])
    return (
        epoch + 1, payload["best_state"], float(payload["best_r2"]),
        int(payload["best_epoch"]), int(payload["patience"]), epoch,
    )


class _GpuPack:
    """fields/close/labels/masks/scaler 常驻 device；训练循环无 host 取数。"""

    def __init__(self, pack: dict, device: torch.device,
                 y_eval_override: np.ndarray | None = None):
        self.device = device
        self.fields = torch.from_numpy(np.ascontiguousarray(pack["fields"], dtype=np.float32)).to(device)
        self.close = torch.from_numpy(np.ascontiguousarray(pack["close_adj"], dtype=np.float32)).to(device)
        self.y_mse = torch.from_numpy(np.ascontiguousarray(pack["y_mse"], dtype=np.float32)).to(device)
        self.y_rsq = torch.from_numpy(np.ascontiguousarray(pack["y_rsq"], dtype=np.float32)).to(device)
        y_eval = y_eval_override if y_eval_override is not None else pack["y_eval"]
        self.y_eval = torch.from_numpy(np.ascontiguousarray(y_eval, dtype=np.float32)).to(device)
        # SPEC 0.3.34: raw fwd_long 旁路, 仅供 IC —— 早停用 rank, IC 保持对 raw 收益的预测力
        y_eval_raw = pack.get("y_eval_raw")
        if y_eval_raw is None:
            y_eval_raw = y_eval
        self.y_eval_raw = torch.from_numpy(
            np.ascontiguousarray(y_eval_raw, dtype=np.float32)).to(device)
        market_cap = pack.get("market_cap")
        if market_cap is None:
            market_cap = np.ones_like(y_eval, dtype=np.float32)
        self.market_cap = torch.from_numpy(
            np.ascontiguousarray(market_cap, dtype=np.float32)
        ).to(device)
        self.base_train_mask = torch.from_numpy(
            np.ascontiguousarray(pack["base_train_mask"], dtype=bool)).to(device)
        self.feature_eligibility = torch.from_numpy(
            np.ascontiguousarray(pack["feature_eligibility"], dtype=bool)).to(device)
        sc = torch.from_numpy(np.ascontiguousarray(pack["scaler"], dtype=np.float32)) \
            .reshape(4, SEQUENCE_STEPS, FM.GROUP_SIZE, len(FM.FIELDS)).permute(0, 1, 3, 2)
        self.lo = sc[0][None].to(device)
        self.hi = sc[1][None].to(device)
        self.mean = sc[2][None].to(device)
        self.std = sc[3][None].to(device)


def _batch_gpu(gp: _GpuPack, t: int) -> tuple | None:
    """Return the path-specific batch while keeping all tensors on device."""
    gs, sl = GROUP_SIZE, SEQUENCE_STEPS
    n_symbols = gp.fields.shape[1]
    win = gp.fields[t - gs * sl + 1: t + 1]
    if win.shape[0] < gs * sl:
        return None
    win_base = t - gs * sl + 1
    wlc = gp.close[t]
    # ══════════════════════════════════════════════════════════════════════
    # SPEC 0.6.0 (r5) — ⑭ 缺陷修复 (硬约束② 的兑现)
    # ══════════════════════════════════════════════════════════════════════
    # 旧实现是 float32 **乘倒数** `x * (1/x)`, 在窗口末日 close 除以自己的位置
    # 上得 1.0 或 0.99999994 (差半个 ULP); 而该位置的位置级 scaler 恒退化为
    # mu=1, std=1e-8 (兜底), 放大 5.00e7 倍 —— 半个 ULP 的差被放大成 -2.98023,
    # 形成一个命中率约 13% 的二值噪声通道。
    # 改用**除法**: IEEE 754 保证 `x / x` 对任意有限非零 x 精确返回 1.0。
    # 详见 SPEC ⑭ 与 [[us_rnn_research]] SPEC §9 R13 (该项目已验证改后两路
    # 采样 max_diff = 0)。
    # ★ 不得改回乘倒数 —— 即使出于性能考虑。除法在这里是正确性要求, 不是风格。
    safe_close = torch.where(wlc.abs() > 1e-8, wlc, torch.ones_like(wlc))
    x = torch.zeros(
        n_symbols, sl, len(FM.FIELDS), gs,
        device=gp.device, dtype=torch.float32,
    )
    for g in range(sl):
        g_end = t - g * gs + 1
        g_start = g_end - gs
        if g_start < 0:
            continue
        out_idx = sl - 1 - g
        data = win[g_start - win_base: g_end - win_base]
        data = data.permute(1, 2, 0)
        data = data.clone()
        # ⑭ 修复: 除法而非乘倒数。风格通道 (STYLE_FIELD_INDICES) 非价格型,
        # 不参与此归一化 —— PRICE_FIELD_INDICES 仍是 (0,1,2,3,5)。
        data[:, FM.PRICE_FIELD_INDICES, :] = (
            data[:, FM.PRICE_FIELD_INDICES, :] / safe_close[:, None, None]
        )
        x[:, out_idx, :, :] = data
    x = torch.clamp(x, gp.lo, gp.hi)
    x = (x - gp.mean) / (gp.std + 1e-8)
    x = torch.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
    ym_t = torch.nan_to_num(gp.y_mse[t], nan=0.0)
    yr_t = torch.nan_to_num(gp.y_rsq[t], nan=0.0)
    return (
        x, gp.base_train_mask[t], gp.feature_eligibility[t],
        ym_t, yr_t, gp.y_eval[t], gp.y_eval_raw[t],
    )


def _rsquare_decomposition_gpu(
    alpha: torch.Tensor,
    risk: torch.Tensor,
    y: torch.Tensor,
    mask: torch.Tensor,
    market_cap: torch.Tensor | None = None,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """SPEC 0.3.33 旁路读数: 把联合 R² 拆成 alpha 侧与 risk 侧。

    返回 (joint, alpha_only, risk_only)，三者共用同一样本、同一权重、同一 y 标准化，
    因此可直接相减得到增量贡献:
        alpha 增量 = joint - risk_only   (risk 已解释之外, alpha 还能解释多少)
        risk  增量 = joint - alpha_only
    列不正交, 所以增量才是有意义的归因量, 不能直接比 alpha_only 与 risk_only。
    **不改早停指标, 不改损失, 不改回归结构**, 只是多解两次最小二乘。
    """
    m = mask & torch.isfinite(y)
    if market_cap is not None:
        m = m & torch.isfinite(market_cap) & (market_cap > 0)
    nan = torch.full((), float("nan"), device=alpha.device, dtype=torch.float64)
    if int(m.sum()) < FM.MIN_CROSS_SECTION:
        return nan, nan, nan
    a = alpha[m].to(torch.float64)
    r = risk[m].to(torch.float64)
    yy = y[m].to(torch.float64)
    ones = torch.ones(len(yy), 1, device=alpha.device, dtype=torch.float64)
    a_col = a.mean(dim=1, keepdim=True)
    if market_cap is None:
        w = torch.ones(len(yy), dtype=torch.float64, device=alpha.device)
    else:
        w = w / torch.clamp(w.mean(), min=1e-12)
    w_sum = torch.clamp(w.sum(), min=1e-12)
    y_mean = (w * yy).sum() / w_sum
    centered = yy - y_mean
    scale = torch.sqrt(
        torch.clamp((w * centered.square()).sum() / w_sum, min=1e-16)
    )
    yz = centered / scale
    sqrt_w = torch.sqrt(w).unsqueeze(1)
    sst = (w * yz.square()).sum() + 1e-8

    def _fit(design: torch.Tensor) -> torch.Tensor:
        beta = torch.linalg.lstsq(design * sqrt_w, yz.unsqueeze(1) * sqrt_w).solution
        resid = yz.unsqueeze(1) - design @ beta
        return 1.0 - (w.unsqueeze(1) * resid.square()).sum() / sst

    joint = _fit(torch.cat([ones, a_col, r], dim=1))
    alpha_only = _fit(torch.cat([ones, a_col], dim=1))
    risk_only = _fit(torch.cat([ones, r], dim=1))
    return joint, alpha_only, risk_only


def _eval_rsquare_gpu(
    alpha: torch.Tensor,
    risk: torch.Tensor,
    y: torch.Tensor,
    mask: torch.Tensor,
    market_cap: torch.Tensor | None = None,
) -> torch.Tensor:
    """Faithful L2 R² (逐日等权)；结果留 device。

    SPEC 0.3.35: log1p 市值加权 WLS 分支已删除。加权在交易层没有可执行对应物
    (既不是等权也不是市值权), 其压制微盘对 SST 支配的动机已由 0.3.34 的
    rank_cdf 标签承担 —— 实测 raw 标签下最小市值档独占 SST 58.74%, 换 rank 后
    降至 14.77%。market_cap 参数保留仅用于样本过滤, 不再参与加权。
    """
    m = mask & torch.isfinite(y)
    if market_cap is not None:
        m = m & torch.isfinite(market_cap) & (market_cap > 0)
    a = alpha[m].to(torch.float64)
    r = risk[m].to(torch.float64)
    yy = y[m].to(torch.float64)
    design_matrix = torch.cat(
        [
            torch.ones(len(yy), 1, device=alpha.device, dtype=torch.float64),
            a.mean(dim=1, keepdim=True),
            r,
        ],
        dim=1,
    )
    if True:   # SPEC 0.3.35: 恒等权
        sy = yy.std()
        yz = torch.where(sy > 1e-8, (yy - yy.mean()) / (sy + 1e-8), yy)
        beta = torch.linalg.lstsq(design_matrix, yz.unsqueeze(1)).solution
        y_pred = design_matrix @ beta
        ss_res = ((yz.unsqueeze(1) - y_pred) ** 2).sum()
        ss_tot = (yz ** 2).sum() + 1e-8
        return 1.0 - ss_res / ss_tot



def _pearson_ic_gpu(
    score: torch.Tensor, target: torch.Tensor, mask: torch.Tensor,
) -> torch.Tensor:
    """Cross-sectional Pearson IC as one device-resident scalar."""
    valid = mask & torch.isfinite(score) & torch.isfinite(target)
    x = score[valid].to(torch.float64)
    y = target[valid].to(torch.float64)
    x = x - x.mean()
    y = y - y.mean()
    denominator = torch.sqrt((x * x).sum() * (y * y).sum())
    value = (x * y).sum() / torch.clamp(denominator, min=1e-12)
    usable = (valid.sum() >= FM.MIN_CROSS_SECTION) & (denominator > 1e-12)
    return torch.where(usable, value, torch.full_like(value, float("nan")))


def _rankdata_gpu(values: torch.Tensor) -> torch.Tensor:
    """Average-tie ranks equivalent to scipy rankdata, entirely on device."""
    sorted_values, order = torch.sort(values.to(torch.float64))
    _, counts = torch.unique_consecutive(sorted_values, return_counts=True)
    ends = torch.cumsum(counts, dim=0).to(torch.float64)
    starts = ends - counts.to(torch.float64)
    average_ranks = (starts + ends - 1.0) / 2.0
    sorted_ranks = torch.repeat_interleave(average_ranks, counts)
    ranks = torch.empty_like(sorted_ranks)
    ranks.scatter_(0, order, sorted_ranks)
    return ranks


def _rank_ic_gpu(
    score: torch.Tensor, target: torch.Tensor, mask: torch.Tensor,
) -> torch.Tensor:
    """Cross-sectional Spearman RankIC as one device-resident scalar."""
    valid = mask & torch.isfinite(score) & torch.isfinite(target)
    x = score[valid]
    y = target[valid]
    x_rank = _rankdata_gpu(x)
    y_rank = _rankdata_gpu(y)
    rank_mask = torch.ones_like(x_rank, dtype=torch.bool)
    value = _pearson_ic_gpu(x_rank, y_rank, rank_mask)
    return torch.where(
        valid.sum() >= FM.MIN_CROSS_SECTION,
        value,
        torch.full_like(value, float("nan")),
    )


def _metrics_path_from_resume(path: Path) -> Path:
    suffix = ".resume.pt"
    if not path.name.endswith(suffix):
        return path.with_name(path.stem + ".epoch_metrics.jsonl")
    return path.with_name(path.name[:-len(suffix)] + ".epoch_metrics.jsonl")


def _json_metric(value: object) -> float | int | None:
    numeric = float(value)
    if not np.isfinite(numeric):
        return None
    return int(numeric) if numeric.is_integer() else numeric


def _record_epoch_metrics(path: Path, row: dict) -> None:
    """Atomically append one strictly ordered epoch row; identical replay is idempotent."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    if path.exists():
        for line_number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            try:
                parsed = json.loads(line)
            except Exception as exc:
                raise RuntimeError(
                    f"epoch metrics JSONL 损坏: {path}:{line_number}"
                ) from exc
            if not isinstance(parsed, dict) or "epoch" not in parsed:
                raise RuntimeError(
                    f"epoch metrics 行缺 epoch: {path}:{line_number}"
                )
            rows.append(parsed)
    epoch = int(row["epoch"])
    if rows:
        last_epoch = int(rows[-1]["epoch"])
        if last_epoch == epoch:
            if rows[-1] != row:
                raise RuntimeError(
                    f"epoch metrics ep={epoch} 重放内容不一致: {path}"
                )
            return
        if epoch != last_epoch + 1:
            raise RuntimeError(
                f"epoch metrics 非连续: last={last_epoch}, new={epoch}: {path}"
            )
    elif epoch != 1:
        raise RuntimeError(f"epoch metrics 必须从 ep1 开始，收到 ep={epoch}: {path}")
    rows.append(row)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_text(
            "".join(
                json.dumps(
                    item, ensure_ascii=False, sort_keys=True, allow_nan=False
                ) + "\n"
                for item in rows
            ),
            encoding="utf-8",
        )
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _read_epoch_metrics(path: Path) -> list[dict]:
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"epoch metrics 缺失/为空: {path}")
    rows: list[dict] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        try:
            row = json.loads(line)
        except Exception as exc:
            raise RuntimeError(
                f"epoch metrics JSONL 损坏: {path}:{line_number}"
            ) from exc
        if not isinstance(row, dict) or int(row.get("epoch", -1)) != line_number:
            raise RuntimeError(
                f"epoch metrics 必须从 1 连续递增: {path}:{line_number}"
            )
        rows.append(row)
    return rows


def train_one(pack: dict, model_year: int, seed: int, device: torch.device,
              max_epochs: int = FM.MAX_EPOCHS, max_train_days: int = 0,
              log_prefix: str = "", allow_cpu_fallback: bool = False) -> dict:
    """单一 year/seed 所有权下训练；resume、血缘与正式 checkpoint 全 fail-closed。"""
    if model_year < FIRST_MODEL_YEAR or model_year > LAST_MODEL_YEAR:
        raise ValueError(f"model_year 必须在 {FIRST_MODEL_YEAR}-{LAST_MODEL_YEAR}")
    if seed not in FM.SEEDS:
        raise ValueError(f"seed={seed} 不在固定 seeds={FM.SEEDS}")
    _assert_head_ablation_scope(model_year, seed)
    if device.type != "cuda" and not allow_cpu_fallback:
        raise RuntimeError("正式训练必须 CUDA；CPU 仅允许 selftest fallback")

    out_path = _ckpt_path(model_year, seed)
    resume_path = _resume_path(model_year, seed)
    epoch_metrics_path = _epoch_metrics_path(model_year, seed)
    with _checkpoint_ownership(model_year, seed):
        if out_path.exists():
            if resume_path.exists():
                raise RuntimeError(f"正式 checkpoint 与 resume 同时存在，需人工审计: {out_path}")
            _validate_checkpoint(out_path, model_year, seed, pack)
            _log(f"{log_prefix}verified checkpoint 已存在，跳过: {out_path}")
            return {"skipped": True}
        if epoch_metrics_path.exists() and not resume_path.exists():
            raise RuntimeError(
                f"epoch metrics 孤儿文件存在且无 resume/checkpoint，需人工审计: "
                f"{epoch_metrics_path}"
            )

        torch.manual_seed(seed)
        np.random.seed(seed % (2 ** 31))
        random.seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False
        rng = np.random.RandomState(seed % (2 ** 31))

        train_idx, val_idx, y_eval = window_indices(pack, model_year)
        if max_train_days:
            train_idx = train_idx[-max_train_days:]
        # Preserve the full A-share permutation domain; skip in-batch without GPU sync.
        base_mask = np.asarray(pack["base_train_mask"], dtype=bool)
        train_eligible = np.count_nonzero(base_mask, axis=1) >= FM.MIN_CROSS_SECTION
        y_eval_raw_arr = np.asarray(
            pack.get("y_eval_raw", y_eval), dtype=np.float32)
        val_metric_mask = base_mask & np.isfinite(y_eval)
        market_cap_np = np.asarray(
            pack.get("market_cap", np.ones_like(y_eval)), dtype=np.float32
        )
        if _is_market_cap_early_stop_experiment():
            val_metric_mask &= np.isfinite(market_cap_np) & (market_cap_np > 0)
        val_eligible = (
            np.count_nonzero(val_metric_mask, axis=1) >= FM.MIN_CROSS_SECTION
        )
        if not any(train_eligible[t] for t in train_idx) or not any(
            val_eligible[t] for t in val_idx
        ):
            raise RuntimeError(
                f"Y={model_year} has no eligible train/validation dates"
            )
        _log(
            f"{log_prefix}Y={model_year} seed={seed}: train={len(train_idx)}日 "
            f"val={len(val_idx)}日 (裁尾{FM.VAL_TAIL_TRIM_DAYS})"
        )

        model = MODEL.UsAbcmModel(
            path=PATH_NAME,
            alpha_count=ALPHA_COUNT,
            risk_count=RISK_COUNT,
            hidden_dim=HIDDEN_DIM,
            dropout=DROPOUT,
            lookback=LOOKBACK if HEAD_ABLATION_ID is not None else None,
        ).to(device).float()
        optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)

        previous_checkpoint: str | None = None
        previous_sha256: str | None = None
        previous = _ckpt_path(model_year - 1, seed)
        if model_year == FIRST_MODEL_YEAR:
            initial_warm_start = f"cold-start@{FIRST_MODEL_YEAR}"
        else:
            previous_checkpoint = str(previous.relative_to(CKPT_ROOT))
            initial_warm_start = (
                f"warm-start←{previous.name}({len(model.state_dict())}t)"
            )

        start_epoch, best_r2, best_epoch, patience = 1, -float("inf"), 0, 0
        best_state = None
        resume_epoch: int | None = None
        if resume_path.exists():
            # P14: 完整 resume 已含 warm-start 后的模型/优化器/RNG，优先于前序文件。
            if model_year > FIRST_MODEL_YEAR:
                resume_header = torch.load(
                    resume_path, map_location="cpu", weights_only=False
                )
                previous_sha256 = _require_sha256(
                    resume_header.get("previous_checkpoint_sha256"),
                    field="resume.previous_checkpoint_sha256",
                )
            (
                start_epoch, best_state, best_r2, best_epoch,
                patience, resume_epoch,
            ) = _load_resume(
                resume_path, model, optimizer, model_year=model_year, seed=seed,
                pack=pack, expected_initial_warm_start=initial_warm_start,
                expected_previous_checkpoint=previous_checkpoint,
                expected_previous_sha256=previous_sha256, rng=rng,
            )
            _log(
                f"{log_prefix}resume ← {resume_path.name} ep={resume_epoch}; "
                f"best_R2={best_r2:.4f}@ep{best_epoch} patience={patience}"
            )
        elif model_year == FIRST_MODEL_YEAR:
            if previous.exists():
                raise RuntimeError(
                    f"{FIRST_MODEL_YEAR} 必须 clean cold-start，发现 2018 checkpoint"
                )
            _log(f"{log_prefix}{initial_warm_start}")
        else:
            previous_payload = _validate_checkpoint(
                previous, model_year - 1, seed, pack
            )
            previous_sha256 = _sha256_file(previous)
            tensor_count = len(previous_payload["state_dict"])
            if tensor_count != len(model.state_dict()):
                raise ValueError(
                    f"上一年 checkpoint tensor 数漂移: {tensor_count} "
                    f"!= {len(model.state_dict())}"
                )
            model.load_state_dict(previous_payload["state_dict"], strict=True)
            _log(f"{log_prefix}{initial_warm_start}")

        use_gpu = device.type == "cuda"
        gpu_pack = _GpuPack(pack, device, y_eval_override=y_eval) if use_gpu else None
        fields, close, scaler = pack["fields"], pack["close_adj"], pack["scaler"]
        y_mse, y_rsq = pack["y_mse"], pack["y_rsq"]

        def _run_epoch(indices: list[int], train: bool) -> dict[str, object]:
            model.train() if train else model.eval()
            if use_gpu:
                zero = torch.zeros((), device=device)
                loss_sums = {
                    key: torch.zeros((), device=device)
                    for key in ("total", "mse", "rsq", "orth")
                }
                eval_sums = {
                    key: torch.zeros((), device=device, dtype=torch.float64)
                    for key in (
                        "faithful_r2", "faithful_r2_equal",
                    "r2_alpha_only", "r2_risk_only",
                    "r2_alpha_incr", "r2_risk_incr",
                        "alpha_ic_short", "alpha_rankic_short",
                        "alpha_ic_long", "alpha_rankic_long",
                    )
                }
                eval_counts = {key: zero.clone() for key in eval_sums}
                grad_sum = torch.zeros((), device=device)
                grad_max = torch.zeros((), device=device)
                grad_clipped = torch.zeros((), device=device)
                grad_count = torch.zeros((), device=device)
                n_days = 0
                for t in indices:
                    if not (train_eligible[t] if train else val_eligible[t]):
                        continue
                    batch = _batch_gpu(gpu_pack, t)
                    if batch is None:
                        raise RuntimeError(f"GPU batch unexpectedly None at t={t}")
                    x, train_mask, _, ym, yr, ye, ye_raw = batch
                    mask = train_mask if train else (train_mask & torch.isfinite(ye))
                    if train:
                        outputs = model(x)
                        losses = MODEL.abcm_loss(outputs, mask, ym, yr, lambda_orth=LAMBDA_ORTH, w_mse=W_MSE)
                        losses["total"].backward()
                        grad_norm = torch.nn.utils.clip_grad_norm_(
                            model.parameters(), FM.GRAD_CLIP)
                        if hasattr(torch, "_assert_async"):
                            torch._assert_async(torch.isfinite(grad_norm), "non-finite gradient")
                        else:
                            torch._assert(torch.isfinite(grad_norm), "non-finite gradient")
                        grad_value = grad_norm.detach()
                        grad_sum = grad_sum + grad_value
                        grad_max = torch.maximum(grad_max, grad_value)
                        grad_clipped = grad_clipped + (
                            grad_value > FM.GRAD_CLIP
                        ).to(grad_clipped.dtype)
                        grad_count = grad_count + 1
                        optimizer.step()
                        optimizer.zero_grad(set_to_none=True)
                    else:
                        with torch.no_grad():
                            outputs = model(x)
                            losses = MODEL.abcm_loss(outputs, mask, ym, yr, lambda_orth=LAMBDA_ORTH, w_mse=W_MSE)
                            # SPEC 0.3.35: 早停 R² 恒为逐日等权, 市值加权变体已删除。
                            faithful_r2_equal = _eval_rsquare_gpu(
                                outputs["alpha"], outputs["risk"], ye, mask
                            )
                            faithful_r2 = faithful_r2_equal
                            # SPEC 0.3.33 旁路: alpha / risk 解释力拆分, 不参与早停。
                            _j, _ao, _ro = _rsquare_decomposition_gpu(
                                outputs["alpha"], outputs["risk"], ye, mask,
                            )
                            r2_alpha_only = _ao
                            r2_risk_only = _ro
                            r2_alpha_incr = _j - _ro
                            r2_risk_incr = _j - _ao
                            raw_short = (
                                gpu_pack.close[t + FM.SHORT_HORIZON + 1]
                                / gpu_pack.close[t + 1]
                                - 1.0
                            )
                            alpha_pred = outputs["alpha_pred"]
                            ic_short_mask = train_mask & torch.isfinite(raw_short)
                            ic_long_mask = train_mask & torch.isfinite(ye_raw)
                            eval_values = {
                                "faithful_r2": faithful_r2,
                                "faithful_r2_equal": faithful_r2_equal,
                                "r2_alpha_only": r2_alpha_only,
                                "r2_risk_only": r2_risk_only,
                                "r2_alpha_incr": r2_alpha_incr,
                                "r2_risk_incr": r2_risk_incr,
                                "alpha_ic_short": _pearson_ic_gpu(
                                    alpha_pred, raw_short, ic_short_mask
                                ),
                                "alpha_rankic_short": _rank_ic_gpu(
                                    alpha_pred, raw_short, ic_short_mask
                                ),
                                "alpha_ic_long": _pearson_ic_gpu(
                                    alpha_pred, ye_raw, ic_long_mask
                                ),
                                "alpha_rankic_long": _rank_ic_gpu(
                                    alpha_pred, ye_raw, ic_long_mask
                                ),
                            }
                        for key, value in eval_values.items():
                            finite = torch.isfinite(value)
                            eval_sums[key] = eval_sums[key] + torch.where(
                                finite, value, torch.zeros_like(value)
                            )
                            eval_counts[key] = eval_counts[key] + finite.to(
                                eval_counts[key].dtype
                            )
                    for key in loss_sums:
                        loss_sums[key] = loss_sums[key] + losses[key].detach()
                    n_days += 1
                loss_means = {
                    key: value / max(n_days, 1)
                    for key, value in loss_sums.items()
                }
                nan_metric = torch.full_like(loss_means["total"], float("nan"))
                if train:
                    count = torch.clamp(grad_count, min=1)
                    return {
                        **loss_means,
                        "effective_days": torch.as_tensor(
                            float(n_days), device=device
                        ),
                        "grad_mean": grad_sum / count,
                        "grad_max": grad_max,
                        "grad_clip_rate": grad_clipped / count,
                    }
                eval_means = {
                    key: torch.where(
                        eval_counts[key] > 0,
                        eval_sums[key] / torch.clamp(eval_counts[key], min=1),
                        torch.full_like(eval_sums[key], float("nan")),
                    )
                    for key in eval_sums
                }
                return {
                    **loss_means,
                    **eval_means,
                    "effective_days": torch.as_tensor(float(n_days), device=device),
                    "grad_mean": nan_metric,
                    "grad_max": nan_metric,
                    "grad_clip_rate": nan_metric,
                }

            # 仅 selftest 可达的 CPU fallback。
            loss_sums = {key: 0.0 for key in ("total", "mse", "rsq", "orth")}
            eval_values = {
                key: [] for key in (
                    "faithful_r2", "faithful_r2_equal",
                    "r2_alpha_only", "r2_risk_only",
                    "r2_alpha_incr", "r2_risk_incr",
                    "alpha_ic_short", "alpha_rankic_short",
                    "alpha_ic_long", "alpha_rankic_long",
                )
            }
            grad_values: list[float] = []
            n_days = 0
            for t in indices:
                if not (train_eligible[t] if train else val_eligible[t]):
                    continue
                x_np, _ = FM.build_feature_path_sample(
                    fields, close, t, scaler, path=PATH_NAME,
                    lookback=LOOKBACK if HEAD_ABLATION_ID is not None else None,
                )
                mask_np = base_mask[t] if train else (base_mask[t] & np.isfinite(y_eval[t]))
                x = torch.from_numpy(x_np).to(device)
                mask = torch.from_numpy(mask_np).to(device)
                ym = torch.from_numpy(np.nan_to_num(y_mse[t], nan=0.0)).to(device)
                yr = torch.from_numpy(np.nan_to_num(y_rsq[t], nan=0.0)).to(device)
                if train:
                    outputs = model(x)
                    losses = MODEL.abcm_loss(outputs, mask, ym, yr, lambda_orth=LAMBDA_ORTH, w_mse=W_MSE)
                    losses["total"].backward()
                    grad_norm = torch.nn.utils.clip_grad_norm_(
                        model.parameters(), FM.GRAD_CLIP
                    )
                    grad_values.append(float(grad_norm.detach()))
                    optimizer.step()
                    optimizer.zero_grad(set_to_none=True)
                else:
                    with torch.no_grad():
                        outputs = model(x)
                        losses = MODEL.abcm_loss(outputs, mask, ym, yr, lambda_orth=LAMBDA_ORTH, w_mse=W_MSE)
                    alpha_pred = outputs["alpha_pred"].detach().numpy()
                    with np.errstate(invalid="ignore", divide="ignore"):
                        raw_short = (
                            close[t + FM.SHORT_HORIZON + 1] / close[t + 1] - 1.0
                        )
                    ic_short_mask = base_mask[t] & np.isfinite(raw_short)
                    ic_long_mask = base_mask[t] & np.isfinite(y_eval_raw_arr[t])
                    alpha_np = outputs["alpha"].detach().numpy()
                    risk_np = outputs["risk"].detach().numpy()
                    # SPEC 0.3.35: 早停 R² 恒为逐日等权。
                    equal_r2 = MODEL.eval_rsquare(
                        alpha_np, risk_np, y_eval[t], mask_np
                    )
                    # SPEC 0.3.33 旁路: alpha / risk 解释力拆分 (CPU fallback 路径)
                    _ja, _aa, _ra = _rsquare_decomposition_gpu(
                        torch.from_numpy(np.ascontiguousarray(alpha_np)),
                        torch.from_numpy(np.ascontiguousarray(risk_np)),
                        torch.from_numpy(np.ascontiguousarray(y_eval[t])),
                        torch.from_numpy(np.ascontiguousarray(mask_np)),
                    )
                    eval_values["r2_alpha_only"].append(float(_aa))
                    eval_values["r2_risk_only"].append(float(_ra))
                    eval_values["r2_alpha_incr"].append(float(_ja - _ra))
                    eval_values["r2_risk_incr"].append(float(_ja - _aa))
                    eval_values["faithful_r2_equal"].append(equal_r2)
                    eval_values["faithful_r2"].append(equal_r2)
                    eval_values["alpha_ic_short"].append(
                        _cross_sectional_ic(alpha_pred, raw_short, ic_short_mask)
                    )
                    eval_values["alpha_rankic_short"].append(
                        MODEL.rank_ic(alpha_pred, raw_short, ic_short_mask)
                    )
                    eval_values["alpha_ic_long"].append(
                        _cross_sectional_ic(alpha_pred, y_eval_raw_arr[t], ic_long_mask)
                    )
                    eval_values["alpha_rankic_long"].append(
                        MODEL.rank_ic(alpha_pred, y_eval_raw_arr[t], ic_long_mask)
                    )
                for key in loss_sums:
                    loss_sums[key] += float(losses[key].detach())
                n_days += 1
            grad_mean = float(np.mean(grad_values)) if grad_values else float("nan")
            grad_maximum = float(np.max(grad_values)) if grad_values else float("nan")
            grad_clip_rate = (
                float(np.mean(np.asarray(grad_values) > FM.GRAD_CLIP))
                if grad_values else float("nan")
            )
            result: dict[str, object] = {
                key: value / max(n_days, 1) for key, value in loss_sums.items()
            }
            result.update({
                "effective_days": float(n_days),
                "grad_mean": grad_mean,
                "grad_max": grad_maximum,
                "grad_clip_rate": grad_clip_rate,
            })
            if not train:
                for key, values in eval_values.items():
                    finite = [value for value in values if np.isfinite(value)]
                    result[key] = (
                        float(np.mean(finite)) if finite else float("nan")
                    )
            return result

        for epoch in range(start_epoch, max_epochs + 1):
            epoch_indices = rng.permutation(train_idx).tolist()
            train_stats = _run_epoch(epoch_indices, train=True)
            val_stats = _run_epoch(val_idx, train=False)
            if use_gpu:
                # P14: 全部 epoch 指标在 GPU 累积，这里统一同步一次。
                train_keys = (
                    "total", "mse", "rsq", "orth", "effective_days",
                    "grad_mean", "grad_max", "grad_clip_rate",
                )
                val_keys = (
                    "total", "mse", "rsq", "orth", "effective_days",
                    "faithful_r2", "faithful_r2_equal",
                    "r2_alpha_only", "r2_risk_only",
                    "r2_alpha_incr", "r2_risk_incr",
                    "alpha_ic_short", "alpha_rankic_short",
                    "alpha_ic_long", "alpha_rankic_long",
                )
                values = torch.stack(
                    [train_stats[key] for key in train_keys]
                    + [val_stats[key] for key in val_keys]
                ).detach().cpu().numpy()
                train_stats = {
                    key: float(value) for key, value in zip(train_keys, values)
                }
                val_stats = {
                    key: float(value)
                    for key, value in zip(val_keys, values[len(train_keys):])
                }
            else:
                train_stats = {
                    key: float(value) for key, value in train_stats.items()
                }
                val_stats = {
                    key: float(value) for key, value in val_stats.items()
                }
            train_loss = float(train_stats["total"])
            val_r2 = float(val_stats["faithful_r2"])
            grad_mean = float(train_stats["grad_mean"])
            grad_maximum = float(train_stats["grad_max"])
            grad_clip_rate = float(train_stats["grad_clip_rate"])
            if np.isfinite(val_r2) and val_r2 > best_r2:
                best_r2, best_epoch, patience = val_r2, epoch, 0
                best_state = {
                    key: value.detach().cpu().clone()
                    for key, value in model.state_dict().items()
                }
            elif epoch >= FM.EARLY_STOP_MIN_EPOCHS:
                # SPEC 0.4.0: patience **从第 EARLY_STOP_MIN_EPOCHS 个 epoch 起算**。
                # ep < min 时不累积, 故任何模型年最少跑满 min 个 ep。best_epoch 的记录
                # 与 best_state 的选择不受影响 (仍从 ep1 起正常进行) —— 本门只推迟
                # "停"的判定, 不改"选"的逻辑。
                # 动机: 热启动年实测 best@2-3、ep22 即触发 patience, 只学 2-3 个 ep 就定型。
                patience += 1
            epoch_metrics = {
                # SPEC 0.3.32: short/long 窗口与字段名变更 -> 统一升 v3。
                "schema": "aqh.us_abcm.epoch_metrics.v5",
                "round": ROUND_NAME,
                "path": PATH_NAME,
                "variant": VARIANT,
                "model_year": model_year,
                "seed": seed,
                "epoch": epoch,
                "alpha_count": ALPHA_COUNT,
                "risk_count": RISK_COUNT,
                "train": {
                    key: _json_metric(train_stats[key])
                    for key in ("total", "mse", "rsq", "orth", "effective_days")
                },
                "validation": {
                    key: _json_metric(val_stats[key])
                    for key in (
                        "total", "mse", "rsq", "orth", "effective_days",
                        "faithful_r2", "faithful_r2_equal",
                    "r2_alpha_only", "r2_risk_only",
                    "r2_alpha_incr", "r2_risk_incr",
                        "alpha_ic_short", "alpha_rankic_short",
                        "alpha_ic_long", "alpha_rankic_long",
                    )
                },
                "gradient": {
                    "preclip_mean": _json_metric(grad_mean),
                    "preclip_max": _json_metric(grad_maximum),
                    "clip_rate": _json_metric(grad_clip_rate),
                },
                "early_stop": {
                    "metric": _early_stop_policy(),
                    "best_epoch": best_epoch,
                    "best_faithful_r2": _json_metric(best_r2),
                    "current_equal_weight_r2": _json_metric(
                        val_stats["faithful_r2_equal"]
                    ),
                    "patience": patience,
                    "patience_limit": FM.EARLY_STOP_PATIENCE,
                },
                **_experiment_manifest_fields(),
            }
            _log(
                f"{log_prefix}Y={model_year} s={seed} ep={epoch}/{max_epochs} "
                f"train={train_loss:.4f}"
                f"[{train_stats['mse']:.4f}/{train_stats['rsq']:.4f}/"
                f"{train_stats['orth']:.4f}] "
                f"val={val_stats['total']:.4f} val_R2={val_r2:.4f} "
                f"equal_R2={val_stats['faithful_r2_equal']:.4f} "
                f"aR2i={val_stats['r2_alpha_incr']:.4f} "
                f"rR2i={val_stats['r2_risk_incr']:.4f} "
                f"alpha_IC_short/long={val_stats['alpha_ic_short']:.4f}/"
                f"{val_stats['alpha_ic_long']:.4f} "
                f"grad_preclip_mean={grad_mean:.4f} "
                f"grad_preclip_max={grad_maximum:.4f} "
                f"grad_clip_rate={grad_clip_rate:.4f} "
                f"best@{best_epoch}({best_r2:.4f}) patience={patience}"
            )
            _save_resume(
                resume_path, model, optimizer, epoch, best_state,
                best_r2, best_epoch, patience, model_year=model_year,
                seed=seed, pack=pack, initial_warm_start=initial_warm_start,
                previous_checkpoint=previous_checkpoint,
                previous_checkpoint_sha256=previous_sha256, rng=rng,
                epoch_metrics=epoch_metrics,
            )
            _record_epoch_metrics(epoch_metrics_path, epoch_metrics)
            if patience >= FM.EARLY_STOP_PATIENCE:
                _log(f"{log_prefix}早停 @ep{epoch}")
                break

        if best_state is None or not np.isfinite(best_r2) or best_epoch < 1:
            raise RuntimeError(
                f"Y={model_year} seed={seed} 无有效 best；保留 resume，拒绝正式 checkpoint"
            )
        model.load_state_dict(best_state)
        dates = np.asarray(pack["dates"])
        years = _year_of(dates)
        validation_dates = dates[years == model_year - 1]
        scaler_digest = _scaler_sha256(pack)
        metrics_manifest: dict[str, str] = {}
        if HEAD_ABLATION_ID is not None:
            if not epoch_metrics_path.is_file():
                raise FileNotFoundError(
                    f"超参消融 epoch metrics 缺失: {epoch_metrics_path}"
                )
            metrics_manifest = {
                "epoch_metrics_path": epoch_metrics_path.relative_to(
                    CKPT_ROOT
                ).as_posix(),
                "epoch_metrics_sha256": _sha256_file(epoch_metrics_path),
            }
        checkpoint_payload = {
            "state_dict": {
                key: value.detach().cpu() for key, value in model.state_dict().items()
            },
            "manifest": {
                "schema_version": CHECKPOINT_SCHEMA_VERSION,
                "path": PATH_NAME, "variant": VARIANT,
                "model_year": model_year, "seed": seed,
                "alpha_count": ALPHA_COUNT, "risk_count": RISK_COUNT,
                "code_sha256": _code_sha256(),
                "pack_sha256": pack["pack_sha256"],
                "best_val_r2": float(best_r2), "best_epoch": int(best_epoch),
                "initial_warm_start": initial_warm_start,
                "resume_epoch": resume_epoch,
                "previous_checkpoint": previous_checkpoint,
                "previous_checkpoint_sha256": previous_sha256,
                "train_asof": str(pd.Timestamp(validation_dates[-1]).date()),
                "label_cutoff": str(pd.Timestamp(validation_dates[-1]).date()),
                "serving_start": f"{model_year}-01-01",
                "serving_end": str(pd.Timestamp(dates[years == model_year][-1]).date()),
                "symbol_universe_asof": str(pd.Timestamp(dates[-1]).date()),
                "eligibility_policy": ELIGIBILITY_POLICY,
                "scaler_path": _stable_pack_reference(),
                "scaler_sha256": scaler_digest,
                "recipe": (
                    f"US ABCM 0.3.29 {PATH_NAME}; direct OHLC4; exclude ATRI; "
                    "rank_cdf10/20; raw20 val; 10y train+1y val; "
                    f"early_stop={_early_stop_policy()}; "
                    f"config={json.dumps(_runtime_config_identity(), sort_keys=True)}; "
                    "2019 pre-roll; "
                    "fp32; no warmup"
                ),
                **_experiment_manifest_fields(),
                **_market_cap_manifest_fields(),
                **metrics_manifest,
            },
        }
        _atomic_torch_save(checkpoint_payload, out_path)
        _validate_checkpoint(out_path, model_year, seed, pack)
        resume_path.unlink(missing_ok=True)
        _log(
            f"{log_prefix}保存 {out_path} "
            f"(best_val_R2={best_r2:.4f} @ep{best_epoch})"
        )
        return {"best_val_r2": best_r2, "best_epoch": best_epoch}


def _verify_checkpoints(
        years: list[int], seeds: list[int], pack: dict,
        require_no_resume: bool = True) -> int:
    errors: list[str] = []
    valid = 0
    for year in years:
        for seed in seeds:
            if require_no_resume and _resume_path(year, seed).exists():
                errors.append(f"残留 resume: {_resume_path(year, seed)}")
            try:
                payload = _validate_checkpoint(_ckpt_path(year, seed), year, seed, pack)
                if year > FIRST_MODEL_YEAR:
                    previous = _ckpt_path(year - 1, seed)
                    if payload["manifest"]["previous_checkpoint_sha256"] != _sha256_file(previous):
                        raise ValueError("previous_checkpoint_sha256 与实际上一年文件不一致")
            except Exception as exc:
                errors.append(f"{year}/seed={seed}: {exc}")
                continue
            valid += 1
    if errors:
        preview = "\n".join(f"  - {item}" for item in errors[:30])
        extra = f"\n  ... 另有 {len(errors) - 30} 项" if len(errors) > 30 else ""
        raise RuntimeError(f"checkpoint 验证失败 ({len(errors)} 项):\n{preview}{extra}")
    return valid


def cmd_verify(args) -> int:
    years = _parse_years(args.years)
    _validate_model_years(years, allow_partial=True)
    seeds = _parse_seeds(args.seeds)
    if HEAD_ABLATION_ID is not None:
        if years != [FIRST_MODEL_YEAR] or seeds != [CANONICAL_DIAGNOSTIC_SEED]:
            raise ValueError("head 消融 verify 只允许 2019/S1=990203")
    pack = load_pack()
    valid = _verify_checkpoints(
        years, seeds, pack, require_no_resume=not args.allow_resume)
    _log(f"verify: {valid}/{len(years) * len(seeds)} checkpoint PASS")
    return 0


# ══════════════════════════════════════════════════════════════════════════
# serving 推理 + formal 等权
# ══════════════════════════════════════════════════════════════════════════

def _expected_inference_axes(
        pack: dict, year: int, *, allow_preroll_diagnostic: bool,
) -> tuple[list[int], pd.DatetimeIndex, pd.Index]:
    dates = np.asarray(pack["dates"])
    symbols = pd.Index(np.asarray(pack["symbols"]).astype(str))
    feature = np.asarray(pack["feature_eligibility"], dtype=bool)
    if dates.ndim != 1 or symbols.empty or symbols.has_duplicates:
        raise ValueError("inference pack 日期/股票轴非法")
    if feature.shape != (len(dates), len(symbols)):
        raise ValueError("inference feature_eligibility shape 非法")
    years = _year_of(dates)
    if year < FIRST_FORMAL_YEAR and not (
            allow_preroll_diagnostic and year == FIRST_MODEL_YEAR):
        raise ValueError(f"pre-roll year {year} cannot produce serving artifacts")
    positions = [
        t for t in range(LOOKBACK, len(dates))
        if years[t] == year and np.count_nonzero(feature[t]) >= FM.MIN_CROSS_SECTION
    ]
    index = pd.DatetimeIndex(dates[positions])
    if index.empty or index.has_duplicates or not index.is_monotonic_increasing:
        raise RuntimeError(f"inference {year} 日期轴为空/重复/乱序")
    return positions, index, symbols


def _expected_serving_axes(
        pack: dict, year: int) -> tuple[list[int], pd.DatetimeIndex, pd.Index]:
    return _expected_inference_axes(
        pack, year, allow_preroll_diagnostic=False
    )


def _serving_paths(year: int, seed: int) -> tuple[Path, Path, Path]:
    root = SERVING_ROOT / str(year)
    return (
        root / f"seed_{seed}_score.parquet",
        root / f"seed_{seed}_weak.npz",
        root / f"seed_{seed}_meta.json",
    )


def _read_validate_serving_score(
        path: Path, expected_index: pd.DatetimeIndex,
        expected_columns: pd.Index, expected_finite: np.ndarray) -> pd.DataFrame:
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"score 缺失/为空: {path}")
    score = pd.read_parquet(path)
    if not isinstance(score.index, pd.DatetimeIndex):
        raise ValueError(f"score index 非 DatetimeIndex: {path}")
    if not score.index.equals(expected_index) or not score.columns.equals(expected_columns):
        raise ValueError(f"score 轴与 pack exact axes 不一致: {path}")
    values = score.to_numpy()
    if np.isinf(values).any():
        raise ValueError(f"score 含 inf: {path}")
    if not np.array_equal(np.isfinite(values), expected_finite):
        raise ValueError(f"score finite mask 与 feature_eligibility 不一致: {path}")
    return score


def _read_validate_serving_pair(
        year: int, seed: int, pack: dict,
        expected_index: pd.DatetimeIndex, expected_columns: pd.Index,
        expected_finite: np.ndarray) -> pd.DataFrame:
    score_path, weak_path, meta_path = _serving_paths(year, seed)
    score = _read_validate_serving_score(
        score_path, expected_index, expected_columns, expected_finite)
    if not weak_path.is_file() or not meta_path.is_file():
        raise FileNotFoundError(f"serving weak/meta 缺失: {weak_path}, {meta_path}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    checkpoint_path = _ckpt_path(year, seed)
    expected_meta = {
        "schema_version": SERVING_SCHEMA_VERSION,
        "path": PATH_NAME, "variant": VARIANT,
        "model_year": year, "seed": seed,
        "code_sha256": _code_sha256(),
        "pack_sha256": pack["pack_sha256"],
        "checkpoint_sha256": _sha256_file(checkpoint_path),
    }
    for key, value in expected_meta.items():
        if meta.get(key) != value:
            raise ValueError(f"serving meta {key}={meta.get(key)!r} != {value!r}")
    if meta.get("score_sha256") != _sha256_file(score_path):
        raise ValueError("serving score_sha256 不匹配")
    if meta.get("weak_sha256") != _sha256_file(weak_path):
        raise ValueError("serving weak_sha256 不匹配")
    with np.load(weak_path, allow_pickle=False) as weak:
        required = {
            "weak", "dates", "symbols", "alpha_dim", "risk_dim", "path",
            "variant", "year", "seed", "code_sha256_json", "pack_sha256",
            "checkpoint_sha256",
        }
        missing = required - set(weak.files)
        if missing:
            raise ValueError(f"weak 缺字段 {sorted(missing)}")
        weak_identity = (
            str(weak["path"].item()), str(weak["variant"].item()),
            int(weak["year"].item()), int(weak["seed"].item()),
            json.loads(str(weak["code_sha256_json"].item())),
            str(weak["pack_sha256"].item()),
            str(weak["checkpoint_sha256"].item()),
        )
        expected_identity = (
            PATH_NAME, VARIANT, year, seed, _code_sha256(),
            pack["pack_sha256"], _sha256_file(checkpoint_path),
        )
        if weak_identity != expected_identity:
            raise ValueError("weak identity 不匹配")
        if (int(weak["alpha_dim"].item()), int(weak["risk_dim"].item())) != (
                ALPHA_COUNT, RISK_COUNT):
            raise ValueError("weak alpha/risk 维度不匹配")
        values = np.asarray(weak["weak"])
        expected_shape = score.shape + (ALPHA_COUNT + RISK_COUNT,)
        if values.shape != expected_shape:
            raise ValueError(f"weak shape={values.shape} != {expected_shape}")
        expected_weak_finite = np.broadcast_to(expected_finite[:, :, None], values.shape)
        if np.isinf(values).any() or not np.array_equal(
                np.isfinite(values), expected_weak_finite):
            raise ValueError("weak finite mask 不匹配")
        expected_dates = expected_index.strftime("%Y%m%d").to_numpy()
        if not np.array_equal(np.asarray(weak["dates"]).astype(str), expected_dates):
            raise ValueError("weak dates 不匹配")
        if not pd.Index(np.asarray(weak["symbols"]).astype(str)).equals(expected_columns):
            raise ValueError("weak symbols 不匹配")
        alpha_mean = values[:, :, :ALPHA_COUNT].mean(axis=2)
        np.testing.assert_allclose(
            score.to_numpy(), alpha_mean, rtol=1e-5, atol=1e-6, equal_nan=True)
    return score


def cmd_infer(args) -> int:
    _reject_head_ablation("infer")
    requested_years = _parse_years(args.years)
    _validate_model_years(requested_years, allow_partial=True)
    pack = load_pack()
    _verify_checkpoints(requested_years, list(FM.SEEDS), pack, require_no_resume=True)
    device = _device(args)
    symbols = np.asarray(pack["symbols"]).astype(str)
    feature = np.asarray(pack["feature_eligibility"], dtype=bool)
    use_gpu = device.type == "cuda"
    gpu_pack = _GpuPack(pack, device) if use_gpu else None
    for year in requested_years:
        positions, expected_index, expected_columns = _expected_serving_axes(pack, year)
        expected_finite = feature[positions]
        for seed in FM.SEEDS:
            score_path, weak_path, meta_path = _serving_paths(year, seed)
            existing = [path.exists() for path in (score_path, weak_path, meta_path)]
            if any(existing):
                if not all(existing):
                    raise RuntimeError(
                        f"serving 部分产物存在，拒绝覆盖: {year}/seed={seed} {existing}"
                    )
                _read_validate_serving_pair(
                    year, seed, pack, expected_index, expected_columns, expected_finite)
                _log(f"verified serving 已存在，跳过: {year}/seed={seed}")
                continue
            checkpoint = _validate_checkpoint(
                _ckpt_path(year, seed), year, seed, pack)
            checkpoint_sha = _sha256_file(_ckpt_path(year, seed))
            model = MODEL.UsAbcmModel(
                path=PATH_NAME,
                alpha_count=ALPHA_COUNT,
                hidden_dim=HIDDEN_DIM,
                dropout=DROPOUT,
                lookback=LOOKBACK if HEAD_ABLATION_ID is not None else None,
                risk_count=RISK_COUNT,
            ).to(device).float()
            model.load_state_dict(checkpoint["state_dict"], strict=True)
            model.eval()
            score_rows: list[np.ndarray] = []
            weak_rows: list[np.ndarray] = []
            for t in positions:
                if use_gpu:
                    batch = _batch_gpu(gpu_pack, t)
                    if batch is None:
                        raise RuntimeError(f"infer GPU batch None at t={t}")
                    x, _, feature_mask, _, _, _, _ = batch
                    mask_np = feature_mask.cpu().numpy()
                else:
                    x_np, _ = FM.build_feature_path_sample(
                        pack["fields"], pack["close_adj"], t, pack["scaler"],
                        path=PATH_NAME,
                        lookback=LOOKBACK if HEAD_ABLATION_ID is not None else None,
                    )
                    x = torch.from_numpy(x_np).to(device)
                    mask_np = feature[t]
                if not np.array_equal(mask_np, feature[t]):
                    raise RuntimeError(f"infer feature mask 漂移 at t={t}")
                with torch.no_grad():
                    output = model(x)
                score = output["alpha_pred"].detach().cpu().numpy().astype(np.float32)
                weak = output["all_factors"].detach().cpu().numpy().astype(np.float32)
                score[~mask_np] = np.nan
                weak[~mask_np] = np.nan
                score_rows.append(score)
                weak_rows.append(weak)
            score_frame = pd.DataFrame(
                np.stack(score_rows), index=expected_index, columns=expected_columns)
            weak_values = np.stack(weak_rows)
            _atomic_parquet(score_frame, score_path)
            _atomic_npz(
                weak_path, weak=weak_values.astype(np.float32),
                dates=expected_index.strftime("%Y%m%d").to_numpy(dtype="U8"),
                symbols=symbols, alpha_dim=ALPHA_COUNT, risk_dim=RISK_COUNT,
                path=PATH_NAME, variant=VARIANT, year=year, seed=seed,
                code_sha256_json=json.dumps(_code_sha256(), sort_keys=True),
                pack_sha256=pack["pack_sha256"], checkpoint_sha256=checkpoint_sha,
            )
            meta = {
                "schema_version": SERVING_SCHEMA_VERSION,
                "path": PATH_NAME, "variant": VARIANT,
                "model_year": year, "seed": seed,
                "code_sha256": _code_sha256(),
                "pack_sha256": pack["pack_sha256"],
                "checkpoint_sha256": checkpoint_sha,
                "score_sha256": _sha256_file(score_path),
                "weak_sha256": _sha256_file(weak_path),
                "dates_start": str(expected_index[0].date()),
                "dates_end": str(expected_index[-1].date()),
                "symbols": len(expected_columns),
                "eligibility_policy": "feature_eligibility only; no forward label/KNN gate",
            }
            _atomic_json_dump(meta, meta_path)
            _read_validate_serving_pair(
                year, seed, pack, expected_index, expected_columns, expected_finite)
            _log(f"infer {year}/seed={seed}: {score_frame.shape} PASS")
    return 0


def _diagnostic_paths(year: int, seed: int) -> tuple[Path, Path]:
    root = DIAGNOSTIC_ROOT / str(year)
    return (
        root / f"seed_{seed}_score.parquet",
        root / f"seed_{seed}_meta.json",
    )


def _diagnostic_summary_paths(
        year: int, seeds: list[int],
) -> tuple[Path, Path]:
    if seeds != [CANONICAL_DIAGNOSTIC_SEED]:
        raise ValueError(
            f"2019 diagnostic 只允许 S1={[CANONICAL_DIAGNOSTIC_SEED]}，收到 {seeds}"
        )
    root = DIAGNOSTIC_ROOT / str(year)
    seed_token = "_".join(str(seed) for seed in seeds)
    score_path, _ = _diagnostic_paths(year, seeds[0])
    return score_path, root / f"diagnostic_summary_seed_{seed_token}.json"


def _cross_sectional_ic(
        score: np.ndarray, target: np.ndarray, mask: np.ndarray,
) -> float:
    valid = (
        np.asarray(mask, dtype=bool)
        & np.isfinite(score)
        & np.isfinite(target)
    )
    if np.count_nonzero(valid) < FM.MIN_CROSS_SECTION:
        return float("nan")
    x = np.asarray(score[valid], dtype=np.float64)
    y = np.asarray(target[valid], dtype=np.float64)
    x = x - x.mean()
    y = y - y.mean()
    denominator = float(np.sqrt(np.dot(x, x) * np.dot(y, y)))
    if not np.isfinite(denominator) or denominator <= 1e-12:
        return float("nan")
    return float(np.dot(x, y) / denominator)


def _metric_summary(values: list[float]) -> dict[str, float | int | None]:
    finite = np.asarray([value for value in values if np.isfinite(value)], dtype=np.float64)
    if not len(finite):
        return {
            "valid_days": 0,
            "mean": None,
            "median": None,
            "minimum": None,
            "maximum": None,
            "positive_rate": None,
        }
    return {
        "valid_days": int(len(finite)),
        "mean": float(finite.mean()),
        "median": float(np.median(finite)),
        "minimum": float(finite.min()),
        "maximum": float(finite.max()),
        "positive_rate": float(np.mean(finite > 0)),
    }


def _group_signal_dates(
        index: pd.DatetimeIndex, mode: str,
) -> pd.DatetimeIndex:
    dates = pd.DatetimeIndex(pd.to_datetime(index)).normalize()
    if (
        dates.hasnans
        or dates.has_duplicates
        or (len(dates) > 1 and not dates.is_monotonic_increasing)
    ):
        raise ValueError("diagnostic score 日期轴必须唯一、递增且无 NaT")
    step = DIAGNOSTIC_GROUP_MODE_STEPS.get(mode)
    if step is None:
        raise ValueError(f"未知 diagnostic group mode={mode!r}")
    if int(step) < 1:
        raise ValueError(f"{mode} 持有步长必须 >= 1, 得到 {step!r}")
    # 每 step 个交易日出一次信号; 持有区间由下一个建仓日封闭,
    # 因此持有长度恰好等于对应的标签窗 (SPEC 0.3.32)。
    return dates[:: int(step)]


def _group_names() -> list[str]:
    return [
        f"G{group_id:02d}"
        for group_id in range(1, DIAGNOSTIC_GROUP_COUNT + 1)
    ]


def _diagnostic_group_targets(
        score: np.ndarray,
        market_cap: np.ndarray,
        identity_support: np.ndarray,
        symbols: np.ndarray,
) -> tuple[np.ndarray, pd.DataFrame, np.ndarray]:
    score = np.asarray(score, dtype=np.float64)
    market_cap = np.asarray(market_cap, dtype=np.float64)
    identity_support = np.asarray(identity_support, dtype=bool)
    symbols = np.asarray(symbols).astype(str)
    valid = (
        identity_support
        & np.isfinite(score)
        & np.isfinite(market_cap)
        & (market_cap > 0)
    )
    eligible = np.flatnonzero(valid)
    if len(eligible) < DIAGNOSTIC_GROUP_COUNT:
        raise RuntimeError(
            f"20 组截面不足: eligible={len(eligible)} "
            f"< groups={DIAGNOSTIC_GROUP_COUNT}"
        )
    order = np.lexsort((symbols[eligible], score[eligible]))
    members = eligible[order]
    group_ids = (
        np.arange(len(members), dtype=np.int64)
        * DIAGNOSTIC_GROUP_COUNT
        // len(members)
    )
    # SPEC 0.3.35: 组内**等权**。原 log1p(cap/median) 加权在交易层没有可执行对应物 ——
    # 它既不是等权也不是市值权, 是一个无法实现的中间态; 其压制微盘的动机已由 0.3.34
    # 的 rank_cdf 标签承担。0.3.30 的"市值加权 20 组"与后续"双口径"分析一并撤销。
    raw_weight = np.ones(len(members), dtype=np.float64)
    targets = np.zeros(
        (DIAGNOSTIC_GROUP_COUNT, len(symbols)), dtype=np.float64
    )
    target_weight = np.empty(len(members), dtype=np.float64)
    group_sizes = np.bincount(
        group_ids, minlength=DIAGNOSTIC_GROUP_COUNT
    ).astype(np.int64)
    for group_id in range(DIAGNOSTIC_GROUP_COUNT):
        local = group_ids == group_id
        denominator = float(raw_weight[local].sum())
        if group_sizes[group_id] <= 0 or denominator <= 0:
            raise RuntimeError(f"G{group_id + 1:02d} 无有效权重")
        target_weight[local] = raw_weight[local] / denominator
        targets[group_id, members[local]] = target_weight[local]
    if not np.allclose(targets.sum(axis=1), 1.0, atol=1e-12, rtol=0):
        raise RuntimeError("20 组目标权重未归一")
    membership = pd.DataFrame({
        "_position": members,
        "symbol": symbols[members],
        "group": np.asarray(_group_names(), dtype=str)[group_ids],
        "score": score[members],
        "market_cap": market_cap[members],   # 只读诊断维度, 不参与加权
        "raw_weight": raw_weight,            # 恒为 1 (0.3.35 等权)
        "target_weight": target_weight,
    })
    return targets, membership, group_sizes


def _simulate_logcap_group_mode(
        score_frame: pd.DataFrame,
        pack: dict,
        *,
        year: int,
        mode: str,
) -> dict[str, object]:
    if year != FIRST_MODEL_YEAR:
        raise ValueError(f"分组诊断只允许 {FIRST_MODEL_YEAR}，收到 {year}")
    group_names = _group_names()
    score_dates = pd.DatetimeIndex(
        pd.to_datetime(score_frame.index)
    ).normalize()
    pack_dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize()
    symbols = np.asarray(pack["symbols"]).astype(str)
    if not pd.Index(score_frame.columns.astype(str)).equals(pd.Index(symbols)):
        raise ValueError("分组诊断 score 与 pack symbol 轴不一致")
    if (
        pack_dates.hasnans
        or pack_dates.has_duplicates
        or not pack_dates.is_monotonic_increasing
    ):
        raise ValueError("pack 日期轴必须唯一、递增且无 NaT")
    if not np.all(score_dates.year == year):
        raise ValueError("分组诊断 score 含目标年外日期")
    score_positions = pack_dates.get_indexer(score_dates)
    if np.any(score_positions < 0):
        raise ValueError("分组诊断 score 日期不在 pack 官方 session 轴")
    year_positions = np.flatnonzero(pack_dates.year == year)
    if not len(year_positions):
        raise ValueError(f"pack 不含 {year} session")
    final_position = int(year_positions[-1])
    final_date = pack_dates[final_position]

    signal_dates_all = _group_signal_dates(score_dates, mode)
    signal_positions_all = pack_dates.get_indexer(signal_dates_all)
    keep = (
        (signal_positions_all >= 0)
        & (signal_positions_all + 1 < len(pack_dates))
        & (pack_dates[np.minimum(
            signal_positions_all + 1, len(pack_dates) - 1
        )].year == year)
        # SPEC 0.3.32: 固定步长持有档下, 建仓日可能正好落在年末最后一个交易日,
        # 此时没有任何持有时间, 且会与净值事件轴的收尾日重复。日历档因为取
        # 期末最后一日再 +1 不会撞上, 固定步长会, 故显式要求建仓日严格早于收尾日。
        & (signal_positions_all + 1 < final_position)
    )
    signal_dates = signal_dates_all[keep]
    signal_positions = signal_positions_all[keep]
    entry_positions = signal_positions + 1
    if not len(signal_dates):
        raise RuntimeError(f"{mode} 没有可在 {year} 内 T+1 建仓的信号")
    entry_dates = pack_dates[entry_positions]
    if entry_dates.has_duplicates or not entry_dates.is_monotonic_increasing:
        raise RuntimeError(f"{mode} T+1 建仓日期轴异常")
    exit_positions = np.r_[entry_positions[1:], final_position]
    exit_dates = pack_dates[exit_positions]
    if np.any(exit_positions < entry_positions):
        raise RuntimeError(f"{mode} 持有区间倒置")

    close = np.asarray(pack["close_adj"], dtype=np.float64)
    support = np.asarray(pack["identity_support"], dtype=bool)
    market_cap = np.asarray(pack["market_cap"], dtype=np.float64)
    expected_shape = (len(pack_dates), len(symbols))
    if any(
        value.shape != expected_shape
        for value in (close, support, market_cap)
    ):
        raise ValueError("分组诊断 pack 二维字段 shape 不一致")

    planned_targets: list[np.ndarray] = []
    executed_targets: list[np.ndarray] = []
    membership_frames: list[pd.DataFrame] = []
    group_sizes_by_period: list[np.ndarray] = []
    eligible_counts: list[int] = []
    entry_valid_by_period: list[np.ndarray] = []
    exit_valid_by_period: list[np.ndarray] = []

    for period_id, (
        signal_date, signal_pos, entry_pos, exit_pos, entry_date, exit_date,
    ) in enumerate(zip(
        signal_dates, signal_positions, entry_positions, exit_positions,
        entry_dates, exit_dates, strict=True,
    )):
        score_row = score_frame.loc[signal_date].to_numpy(dtype=np.float64)
        targets, membership, group_sizes = _diagnostic_group_targets(
            score_row, market_cap[signal_pos], support[signal_pos], symbols
        )
        entry_close = close[entry_pos]
        exit_close = close[exit_pos]
        entry_valid = np.isfinite(entry_close) & (entry_close > 0)
        exit_valid = np.isfinite(exit_close) & (exit_close > 0)
        executed = targets.copy()
        executed[:, ~entry_valid] = 0.0
        positions = membership["_position"].to_numpy(dtype=np.int64)
        executable = entry_valid[positions]
        priced = exit_valid[positions]
        asset_return = np.zeros(len(positions), dtype=np.float64)
        return_valid = executable & priced
        asset_return[return_valid] = (
            exit_close[positions[return_valid]]
            / entry_close[positions[return_valid]]
            - 1.0
        )
        membership.insert(0, "period_id", period_id)
        membership.insert(1, "signal_date", signal_date)
        membership.insert(2, "entry_date", entry_date)
        membership.insert(3, "exit_date", exit_date)
        membership["executed_weight"] = membership[
            "target_weight"
        ].to_numpy(dtype=np.float64) * executable.astype(np.float64)
        membership["entry_close"] = entry_close[positions]
        membership["exit_close"] = exit_close[positions]
        membership["asset_return"] = asset_return
        membership["entry_executable"] = executable
        membership["exit_priced"] = priced
        membership_frames.append(
            membership.drop(columns=["_position"])
        )
        planned_targets.append(targets)
        executed_targets.append(executed)
        group_sizes_by_period.append(group_sizes)
        eligible_counts.append(len(membership))
        entry_valid_by_period.append(entry_valid)
        exit_valid_by_period.append(exit_valid)

    period_count = len(signal_dates)
    executed_array = np.stack(executed_targets)
    gross_returns = np.zeros(
        (period_count, DIAGNOSTIC_GROUP_COUNT), dtype=np.float64
    )
    unpriced_exit_weight = np.zeros_like(gross_returns)
    drifted_weights: list[np.ndarray] = []
    for period_id, (entry_pos, exit_pos) in enumerate(zip(
        entry_positions, exit_positions, strict=True,
    )):
        weights = executed_array[period_id]
        entry_close = close[entry_pos]
        exit_close = close[exit_pos]
        ratio = np.ones(len(symbols), dtype=np.float64)
        priced = (
            np.isfinite(entry_close)
            & (entry_close > 0)
            & np.isfinite(exit_close)
            & (exit_close > 0)
        )
        ratio[priced] = exit_close[priced] / entry_close[priced]
        values = weights * ratio[None, :]
        cash = 1.0 - weights.sum(axis=1)
        gross_factor = cash + values.sum(axis=1)
        if np.any(~np.isfinite(gross_factor)) or np.any(gross_factor <= 0):
            raise RuntimeError(f"{mode} 第 {period_id} 段组合价值无效")
        gross_returns[period_id] = gross_factor - 1.0
        drifted_weights.append(values / gross_factor[:, None])
        unpriced_exit_weight[period_id] = weights[:, ~exit_valid_by_period[
            period_id
        ]].sum(axis=1)

    turnover_events = np.zeros(
        (period_count + 1, DIAGNOSTIC_GROUP_COUNT), dtype=np.float64
    )
    turnover_events[0] = executed_array[0].sum(axis=1)
    for period_id in range(1, period_count):
        turnover_events[period_id] = np.abs(
            executed_array[period_id] - drifted_weights[period_id - 1]
        ).sum(axis=1)
    turnover_events[-1] = np.abs(drifted_weights[-1]).sum(axis=1)

    gross_events = np.zeros_like(turnover_events)
    gross_events[1:] = gross_returns
    net_events = (
        gross_events
        - DIAGNOSTIC_SINGLE_SIDE_COST * turnover_events
    )
    event_dates = pd.DatetimeIndex([*entry_dates, final_date])
    if event_dates.has_duplicates or not event_dates.is_monotonic_increasing:
        raise RuntimeError(f"{mode} 净值事件日期重复或非递增")
    group_returns = pd.DataFrame(
        net_events, index=event_dates, columns=group_names
    )
    group_returns.index.name = "event_date"
    group_nav = (1.0 + group_returns).cumprod()
    group_nav.index.name = "event_date"

    turnover = pd.DataFrame(
        turnover_events, index=event_dates, columns=group_names
    )
    turnover.index.name = "event_date"
    turnover["long"] = turnover[group_names[-1]]
    turnover["short"] = turnover[group_names[0]]
    turnover["long_short"] = turnover["long"] + turnover["short"]

    top = DIAGNOSTIC_GROUP_COUNT - 1
    bottom = 0
    long_short_returns = pd.DataFrame(index=event_dates)
    long_short_returns.index.name = "event_date"
    long_short_returns["long_gross"] = gross_events[:, top]
    long_short_returns["short_gross"] = -gross_events[:, bottom]
    long_short_returns["long_short_gross"] = (
        gross_events[:, top] - gross_events[:, bottom]
    )
    long_short_returns["long_cost"] = (
        DIAGNOSTIC_SINGLE_SIDE_COST * turnover_events[:, top]
    )
    long_short_returns["short_cost"] = (
        DIAGNOSTIC_SINGLE_SIDE_COST * turnover_events[:, bottom]
    )
    long_short_returns["long_short_cost"] = (
        long_short_returns["long_cost"]
        + long_short_returns["short_cost"]
    )
    long_short_returns["long"] = (
        long_short_returns["long_gross"]
        - long_short_returns["long_cost"]
    )
    long_short_returns["short"] = (
        long_short_returns["short_gross"]
        - long_short_returns["short_cost"]
    )
    long_short_returns["long_short"] = (
        long_short_returns["long_short_gross"]
        - long_short_returns["long_short_cost"]
    )
    long_short_nav = (
        1.0 + long_short_returns[["long", "short", "long_short"]]
    ).cumprod()
    long_short_nav.index.name = "event_date"
    if not np.allclose(
        long_short_nav["long"].to_numpy(),
        group_nav[group_names[-1]].to_numpy(),
        atol=1e-12,
        rtol=0,
    ):
        raise RuntimeError(f"{mode} long 与 G20 净值不一致")

    audit_rows: list[dict[str, object]] = []
    for period_id in range(period_count):
        sizes = group_sizes_by_period[period_id]
        for group_id, group_name in enumerate(group_names):
            audit_rows.append({
                "period_id": period_id,
                "signal_date": signal_dates[period_id],
                "entry_date": entry_dates[period_id],
                "exit_date": exit_dates[period_id],
                "group": group_name,
                "eligible_count": eligible_counts[period_id],
                "group_size": int(sizes[group_id]),
                "planned_weight": float(
                    planned_targets[period_id][group_id].sum()
                ),
                "executed_weight": float(
                    executed_array[period_id, group_id].sum()
                ),
                "entry_cash_weight": float(
                    1.0 - executed_array[period_id, group_id].sum()
                ),
                "unpriced_exit_weight": float(
                    unpriced_exit_weight[period_id, group_id]
                ),
                "gross_return": float(
                    gross_returns[period_id, group_id]
                ),
                "entry_turnover": float(
                    turnover_events[period_id, group_id]
                ),
                "entry_fee": float(
                    DIAGNOSTIC_SINGLE_SIDE_COST
                    * turnover_events[period_id, group_id]
                ),
                "exit_event_turnover": float(
                    turnover_events[period_id + 1, group_id]
                ),
                "exit_event_fee": float(
                    DIAGNOSTIC_SINGLE_SIDE_COST
                    * turnover_events[period_id + 1, group_id]
                ),
                "exit_event_net_return": float(
                    net_events[period_id + 1, group_id]
                ),
                "nav_after_entry": float(
                    group_nav.iloc[period_id, group_id]
                ),
                "nav_after_exit_event": float(
                    group_nav.iloc[period_id + 1, group_id]
                ),
            })
    period_audit = pd.DataFrame(audit_rows)
    membership = pd.concat(membership_frames, ignore_index=True)
    final_group_nav = {
        name: float(group_nav[name].iloc[-1]) for name in group_names
    }
    summary = {
        "mode": mode,
        "signal_count": period_count,
        "event_count": len(event_dates),
        "first_signal_date": str(signal_dates[0].date()),
        "first_entry_date": str(entry_dates[0].date()),
        "last_exit_date": str(final_date.date()),
        "eligible_count_min": int(min(eligible_counts)),
        "eligible_count_max": int(max(eligible_counts)),
        "group_size_min": int(min(
            sizes.min() for sizes in group_sizes_by_period
        )),
        "group_size_max": int(max(
            sizes.max() for sizes in group_sizes_by_period
        )),
        "final_group_nav": final_group_nav,
        "g20_minus_g01_final_nav": float(
            final_group_nav[group_names[-1]]
            - final_group_nav[group_names[0]]
        ),
        "final_long_nav": float(long_short_nav["long"].iloc[-1]),
        "final_short_nav": float(long_short_nav["short"].iloc[-1]),
        "final_long_short_nav": float(
            long_short_nav["long_short"].iloc[-1]
        ),
        "total_long_short_turnover": float(
            turnover["long_short"].sum()
        ),
        "unpriced_exit_weight_sum": float(
            unpriced_exit_weight.sum()
        ),
        "entry_cash_weight_mean": float(
            period_audit["entry_cash_weight"].mean()
        ),
    }
    return {
        "group_nav": group_nav,
        "group_returns": group_returns,
        "long_short_nav": long_short_nav,
        "long_short_returns": long_short_returns,
        "turnover": turnover,
        "period_audit": period_audit,
        "membership": membership,
        "summary": summary,
    }


def _group_artifact_names() -> tuple[str, ...]:
    return (
        "group_nav",
        "group_returns",
        "long_short_nav",
        "long_short_returns",
        "turnover",
        "period_audit",
        "membership",
    )


def _read_validate_group_diagnostics(
        root: Path,
        *,
        year: int,
        seed: int,
        pack_sha256: str,
        score_sha256: str,
) -> dict:
    summary_path = root / "summary.json"
    if not summary_path.is_file() or summary_path.stat().st_size == 0:
        raise FileNotFoundError(f"分组诊断 summary 缺失/为空: {summary_path}")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    expected = {
        "schema_version": DIAGNOSTIC_GROUP_SCHEMA_VERSION,
        "artifact_kind": "research_group_diagnostic_non_serving",
        "formal_eligible": False,
        "model_year": year,
        "seed": seed,
        "path": PATH_NAME,
        "variant": VARIANT,
        "pack_sha256": pack_sha256,
        "score_sha256": score_sha256,
        "group_count": DIAGNOSTIC_GROUP_COUNT,
        "single_side_cost": DIAGNOSTIC_SINGLE_SIDE_COST,
        "modes": list(DIAGNOSTIC_GROUP_MODES),
    }
    for key, value in expected.items():
        if summary.get(key) != value:
            raise ValueError(
                f"group diagnostic {key}={summary.get(key)!r} != {value!r}"
            )
    mode_summaries = summary.get("mode_summaries")
    if not isinstance(mode_summaries, dict) or set(mode_summaries) != set(
        DIAGNOSTIC_GROUP_MODES
    ):
        raise ValueError("group diagnostic mode_summaries 字段漂移")
    for mode in DIAGNOSTIC_GROUP_MODES:
        mode_summary = mode_summaries[mode]
        files = mode_summary.get("files")
        if not isinstance(files, dict) or set(files) != set(
            _group_artifact_names()
        ):
            raise ValueError(f"{mode} group diagnostic files 字段漂移")
        for artifact, digest in files.items():
            _require_sha256(digest, field=f"{mode}.{artifact}.sha256")
            path = root / mode / f"{artifact}.parquet"
            if not path.is_file() or path.stat().st_size == 0:
                raise FileNotFoundError(f"分组诊断产物缺失/为空: {path}")
            if _sha256_file(path) != digest:
                raise ValueError(f"分组诊断 SHA 漂移: {path}")
        group_nav = pd.read_parquet(root / mode / "group_nav.parquet")
        group_returns = pd.read_parquet(
            root / mode / "group_returns.parquet"
        )
        long_short_nav = pd.read_parquet(
            root / mode / "long_short_nav.parquet"
        )
        if list(group_nav.columns) != _group_names():
            raise ValueError(f"{mode} group_nav 列不是 G01...G20")
        if not group_nav.index.equals(group_returns.index):
            raise ValueError(f"{mode} group_nav/group_returns 日期轴不一致")
        if list(long_short_nav.columns) != [
            "long", "short", "long_short"
        ]:
            raise ValueError(f"{mode} long_short_nav 列漂移")
        if not group_nav.index.equals(long_short_nav.index):
            raise ValueError(f"{mode} group/long-short 日期轴不一致")
        if not np.allclose(
            group_nav.to_numpy(),
            (1.0 + group_returns).cumprod().to_numpy(),
            atol=1e-12,
            rtol=0,
        ):
            raise ValueError(f"{mode} group NAV 无法由 return 复算")
    return summary


def _build_group_diagnostics(
        score_frame: pd.DataFrame,
        pack: dict,
        *,
        year: int,
        seed: int,
        score_path: Path,
) -> tuple[Path, dict]:
    if not _is_market_cap_early_stop_experiment():
        raise RuntimeError("20 组诊断只允许正股+市值实验")
    root = DIAGNOSTIC_ROOT / str(year) / "group_diagnostics"
    score_sha256 = _sha256_file(score_path)
    if root.exists():
        return root, _read_validate_group_diagnostics(
            root,
            year=year,
            seed=seed,
            pack_sha256=pack["pack_sha256"],
            score_sha256=score_sha256,
        )
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".group_diagnostics.", dir=root.parent
    ) as temp_name:
        build_root = Path(temp_name) / root.name
        build_root.mkdir()
        mode_summaries: dict[str, dict] = {}
        for mode in DIAGNOSTIC_GROUP_MODES:
            result = _simulate_logcap_group_mode(
                score_frame, pack, year=year, mode=mode
            )
            mode_root = build_root / mode
            mode_root.mkdir()
            files: dict[str, str] = {}
            for artifact in _group_artifact_names():
                path = mode_root / f"{artifact}.parquet"
                _atomic_parquet(result[artifact], path)
                files[artifact] = _sha256_file(path)
            mode_summaries[mode] = {
                **result["summary"],
                "files": files,
            }
        summary = {
            "schema_version": DIAGNOSTIC_GROUP_SCHEMA_VERSION,
            "artifact_kind": "research_group_diagnostic_non_serving",
            "formal_eligible": False,
            "model_year": year,
            "seed": seed,
            "path": PATH_NAME,
            "variant": VARIANT,
            "pack_sha256": pack["pack_sha256"],
            "score_sha256": score_sha256,
            "group_count": DIAGNOSTIC_GROUP_COUNT,
            "single_side_cost": DIAGNOSTIC_SINGLE_SIDE_COST,
            "modes": list(DIAGNOSTIC_GROUP_MODES),
            "weighting": (
                "equal weight inside each score group (SPEC 0.3.35)"
            ),
            "execution": (
                "T signal; next official session close entry; adjusted-close "
                "holding return; invalid entry stays cash; unpriced exit "
                "return=0 with audited weight; no survivor renormalization"
            ),
            "boundary": (
                "2019 NON_PIT research diagnostic only; not RQAlpha, "
                "not serving, not formal"
            ),
            "mode_summaries": mode_summaries,
        }
        _atomic_json_dump(summary, build_root / "summary.json")
        os.replace(build_root, root)
    verified = _read_validate_group_diagnostics(
        root,
        year=year,
        seed=seed,
        pack_sha256=pack["pack_sha256"],
        score_sha256=score_sha256,
    )
    return root, verified


def _read_validate_diagnostic_pair(
        year: int, seed: int, pack: dict,
        expected_index: pd.DatetimeIndex, expected_columns: pd.Index,
        expected_finite: np.ndarray,
) -> tuple[pd.DataFrame, dict]:
    score_path, meta_path = _diagnostic_paths(year, seed)
    score = _read_validate_serving_score(
        score_path, expected_index, expected_columns, expected_finite
    )
    if not meta_path.is_file() or meta_path.stat().st_size == 0:
        raise FileNotFoundError(f"diagnostic meta 缺失/为空: {meta_path}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    checkpoint_path = _ckpt_path(year, seed)
    expected = {
        "schema_version": _diagnostic_schema_version(),
        "artifact_kind": "research_diagnostic_non_serving",
        "formal_eligible": False,
        "path": PATH_NAME,
        "variant": VARIANT,
        "model_year": year,
        "seed": seed,
        "code_sha256": _code_sha256(),
        "pack_sha256": pack["pack_sha256"],
        "checkpoint_sha256": _sha256_file(checkpoint_path),
        "score_sha256": _sha256_file(score_path),
        **(
            {
                "alpha_count": ALPHA_COUNT,
                "risk_count": RISK_COUNT,
                **_experiment_manifest_fields(),
            }
            if HEAD_ABLATION_ID is not None
            else {}
        ),
    }
    for key, value in expected.items():
        if meta.get(key) != value:
            raise ValueError(
                f"diagnostic meta {key}={meta.get(key)!r} != {value!r}"
            )
    metrics = meta.get("metrics")
    if not isinstance(metrics, dict) or set(metrics) != _diagnostic_metric_keys():
        raise ValueError("diagnostic metrics 缺失或字段漂移")
    return score, meta


def cmd_diagnostic_infer(args) -> int:
    """2019-only 后验诊断；物理隔离，绝不生成 serving/formal。"""
    year = int(args.year)
    if year != FIRST_MODEL_YEAR:
        raise ValueError(
            f"diagnostic-infer 只允许 pre-roll {FIRST_MODEL_YEAR}，收到 {year}"
        )
    seeds, seed_stage = _parse_diagnostic_seeds(getattr(args, "seeds", None))
    _assert_head_ablation_scope(year, seeds[0])
    pack = load_pack()
    _verify_checkpoints([year], seeds, pack, require_no_resume=True)
    positions, expected_index, expected_columns = _expected_inference_axes(
        pack, year, allow_preroll_diagnostic=True
    )
    device = _device(args)
    use_gpu = device.type == "cuda"
    gpu_pack = _GpuPack(pack, device) if use_gpu else None
    feature = np.asarray(pack["feature_eligibility"], dtype=bool)
    y_eval = np.asarray(pack["y_eval"], dtype=np.float32)
    symbols = np.asarray(pack["symbols"]).astype(str)
    expected_finite = feature[positions]
    seed_frames: list[pd.DataFrame] = []
    per_seed: dict[str, dict] = {}

    for seed in seeds:
        score_path, meta_path = _diagnostic_paths(year, seed)
        existing = (score_path.exists(), meta_path.exists())
        if any(existing):
            if not all(existing):
                raise RuntimeError(
                    f"diagnostic 部分产物存在，拒绝覆盖: {year}/seed={seed} {existing}"
                )
            score_frame, meta = _read_validate_diagnostic_pair(
                year, seed, pack, expected_index, expected_columns, expected_finite
            )
            seed_frames.append(score_frame)
            per_seed[str(seed)] = meta["metrics"]
            _log(f"verified diagnostic 已存在，跳过: {year}/seed={seed}")
            continue

        checkpoint_path = _ckpt_path(year, seed)
        checkpoint = _validate_checkpoint(checkpoint_path, year, seed, pack)
        checkpoint_sha = _sha256_file(checkpoint_path)
        model = MODEL.UsAbcmModel(
            path=PATH_NAME,
            alpha_count=ALPHA_COUNT,
            hidden_dim=HIDDEN_DIM,
            dropout=DROPOUT,
            lookback=LOOKBACK if HEAD_ABLATION_ID is not None else None,
            risk_count=RISK_COUNT,
        ).to(device).float()
        model.load_state_dict(checkpoint["state_dict"], strict=True)
        model.eval()
        score_rows: list[np.ndarray] = []
        r2_values: list[float] = []
        equal_r2_values: list[float] = []
        ic_values: list[float] = []

        for t in positions:
            if use_gpu:
                batch = _batch_gpu(gpu_pack, t)
                if batch is None:
                    raise RuntimeError(f"diagnostic GPU batch None at t={t}")
                x, _, feature_mask, _, _, ye, _ye_raw = batch
                with torch.no_grad():
                    output = model(x)
                    eval_mask = feature_mask & torch.isfinite(ye)
                    equal_r2_value = _eval_rsquare_gpu(
                        output["alpha"], output["risk"], ye, eval_mask
                    )
                    r2_value = (
                        _eval_rsquare_gpu(
                            output["alpha"], output["risk"], ye, eval_mask,
                            market_cap=gpu_pack.market_cap[t],
                        )
                        if _is_market_cap_early_stop_experiment()
                        else equal_r2_value
                    )
                mask_np = feature_mask.detach().cpu().numpy()
                r2_values.append(float(r2_value.detach().cpu()))
                equal_r2_values.append(float(equal_r2_value.detach().cpu()))
            else:
                x_np, _ = FM.build_feature_path_sample(
                    pack["fields"], pack["close_adj"], t, pack["scaler"],
                    path=PATH_NAME,
                    lookback=LOOKBACK if HEAD_ABLATION_ID is not None else None,
                )
                x = torch.from_numpy(x_np).to(device)
                mask_np = feature[t]
                eval_mask_np = mask_np & np.isfinite(y_eval[t])
                with torch.no_grad():
                    output = model(x)
                alpha_np = output["alpha"].detach().numpy()
                risk_np = output["risk"].detach().numpy()
                equal_r2_value = MODEL.eval_rsquare(
                    alpha_np, risk_np, y_eval[t], eval_mask_np
                )
                equal_r2_values.append(equal_r2_value)
                r2_values.append(equal_r2_value)   # SPEC 0.3.35: 恒等权
            if not np.array_equal(mask_np, feature[t]):
                raise RuntimeError(f"diagnostic feature mask 漂移 at t={t}")
            score = output["alpha_pred"].detach().cpu().numpy().astype(np.float32)
            score[~mask_np] = np.nan
            score_rows.append(score)
            ic_values.append(_cross_sectional_ic(
                score, y_eval[t], mask_np & np.isfinite(y_eval[t])
            ))

        score_frame = pd.DataFrame(
            np.stack(score_rows), index=expected_index, columns=expected_columns
        )
        _atomic_parquet(score_frame, score_path)
        metrics = {
            "oos_r2": _metric_summary(r2_values),
            "ic_long": _metric_summary(ic_values),
        }
        if _is_market_cap_early_stop_experiment():
            metrics["oos_r2_equal_weight"] = _metric_summary(
                equal_r2_values
            )
        meta = {
            "schema_version": _diagnostic_schema_version(),
            "artifact_kind": "research_diagnostic_non_serving",
            "formal_eligible": False,
            "path": PATH_NAME,
            "variant": VARIANT,
            "model_year": year,
            "seed": seed,
            "alpha_count": ALPHA_COUNT,
            "risk_count": RISK_COUNT,
            "code_sha256": _code_sha256(),
            "pack_sha256": pack["pack_sha256"],
            "checkpoint_sha256": checkpoint_sha,
            "checkpoint_train_asof": checkpoint["manifest"]["train_asof"],
            "score_sha256": _sha256_file(score_path),
            "dates_start": str(expected_index[0].date()),
            "dates_end": str(expected_index[-1].date()),
            "symbols": len(expected_columns),
            "evaluation_mask": (
                "feature_eligibility & finite(raw_fwd_long); "
                "market-cap experiment additionally requires finite positive "
                "T-date repaired market cap only for weighted R2; "
                "labels used only after inference"
            ),
            "early_stop_policy": _early_stop_policy(),
            "metrics": metrics,
            **_experiment_manifest_fields(),
        }
        _atomic_json_dump(meta, meta_path)
        score_frame, meta = _read_validate_diagnostic_pair(
            year, seed, pack, expected_index, expected_columns, expected_finite
        )
        seed_frames.append(score_frame)
        per_seed[str(seed)] = meta["metrics"]
        equal_metrics = metrics.get(
            "oos_r2_equal_weight", metrics["oos_r2"]
        )
        _log(
            f"diagnostic {year}/seed={seed}: "
            f"R2={metrics['oos_r2']['mean']} "
            f"equal_R2={equal_metrics['mean']} "
            f"IC_long={metrics['ic_long']['mean']} PASS"
        )

    if len(seed_frames) != len(seeds):
        raise RuntimeError(f"diagnostic {year}: seed 不足 {len(seeds)}")
    selected_score = seed_frames[0].copy()
    selected_ic = [
        _cross_sectional_ic(
            selected_score.iloc[row].to_numpy(),
            y_eval[t],
            expected_finite[row] & np.isfinite(y_eval[t]),
        )
        for row, t in enumerate(positions)
    ]
    selected_score_path, summary_path = _diagnostic_summary_paths(year, seeds)
    _read_validate_serving_score(
        selected_score_path, expected_index, expected_columns, expected_finite
    )
    group_diagnostic_ref: dict[str, object] | None = None
    if _is_market_cap_early_stop_experiment():
        group_root, group_summary = _build_group_diagnostics(
            selected_score,
            pack,
            year=year,
            seed=seeds[0],
            score_path=selected_score_path,
        )
        group_diagnostic_ref = {
            "root": str(group_root.relative_to(ROUND_DIR)),
            "summary_sha256": _sha256_file(
                group_root / "summary.json"
            ),
            "schema_version": group_summary["schema_version"],
            "mode_summaries": group_summary["mode_summaries"],
        }
    aggregation_kind = "selected_seed"
    summary = {
        "schema_version": _diagnostic_summary_schema_version(),
        "artifact_kind": "research_diagnostic_non_serving",
        "formal_eligible": False,
        "path": PATH_NAME,
        "variant": VARIANT,
        "model_year": year,
        "seed_stage": seed_stage,
        "seeds": seeds,
        "alpha_count": ALPHA_COUNT,
        "risk_count": RISK_COUNT,
        "code_sha256": _code_sha256(),
        "pack_sha256": pack["pack_sha256"],
        "selected_score_sha256": _sha256_file(selected_score_path),
        "dates_start": str(expected_index[0].date()),
        "dates_end": str(expected_index[-1].date()),
        "symbols": len(symbols),
        "per_seed": per_seed,
        "aggregation": {
            "kind": aggregation_kind,
            "ic_long": _metric_summary(selected_ic),
        },
        "early_stop_policy": _early_stop_policy(),
        **(
            {"group_diagnostics": group_diagnostic_ref}
            if group_diagnostic_ref is not None else {}
        ),
        "boundary": (
            "2019 research diagnostic only; not serving, not formal, "
            "does not authorize 2020 training"
        ),
        **_experiment_manifest_fields(),
    }
    _atomic_json_dump(summary, summary_path)
    _log(
        f"diagnostic-infer {PATH_NAME}/{year}: "
        f"{aggregation_kind}_IC_long={summary['aggregation']['ic_long']['mean']} PASS"
    )
    return 0


def _paired_block_bootstrap(
    values: np.ndarray,
    *,
    block_days: int = 20,
    repetitions: int = 2000,
    seed: int = CANONICAL_DIAGNOSTIC_SEED,
) -> dict[str, float | int | None]:
    """Deterministic circular-block bootstrap for one paired daily contrast."""
    finite = np.asarray(values, dtype=np.float64)
    finite = finite[np.isfinite(finite)]
    if not len(finite):
        return {
            "paired_days": 0,
            "mean_difference": None,
            "ci_2_5": None,
            "ci_97_5": None,
            "block_days": int(block_days),
            "repetitions": int(repetitions),
        }
    n = len(finite)
    block = min(int(block_days), n)
    blocks_per_draw = int(np.ceil(n / block))
    offsets = np.arange(block, dtype=np.int64)
    rng = np.random.RandomState(seed % (2 ** 31))
    estimates = np.empty(repetitions, dtype=np.float64)
    for draw in range(repetitions):
        starts = rng.randint(0, n, size=blocks_per_draw)
        indices = ((starts[:, None] + offsets[None, :]) % n).reshape(-1)[:n]
        estimates[draw] = float(finite[indices].mean())
    return {
        "paired_days": int(n),
        "mean_difference": float(finite.mean()),
        "ci_2_5": float(np.quantile(estimates, 0.025)),
        "ci_97_5": float(np.quantile(estimates, 0.975)),
        "block_days": int(block),
        "repetitions": int(repetitions),
    }


def _candidate_contrast_report(
    series: dict[str, np.ndarray], weights: dict[str, float],
) -> dict[str, float | int | None]:
    ordered = tuple(
        candidate for candidate, weight in weights.items()
        if float(weight) != 0.0
    )
    if not ordered:
        raise ValueError("contrast 至少需要一个非零权重")
    stacked = np.stack([series[candidate] for candidate in ordered])
    common = np.all(np.isfinite(stacked), axis=0)
    contrast = np.full(stacked.shape[1], np.nan, dtype=np.float64)
    if np.any(common):
        contrast[common] = sum(
            float(weights[candidate]) * series[candidate][common]
            for candidate in ordered
        )
    return _paired_block_bootstrap(contrast)


def _read_json_object(path: Path, *, label: str) -> dict:
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"{label} 缺失/为空: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"{label} JSON 不可读: {path}") from exc
    if not isinstance(payload, dict):
        raise TypeError(f"{label} 必须是 JSON object: {path}")
    return payload


def _frozen_baseline_paths() -> dict[str, Path]:
    variant = FM.PATH_VARIANTS["daily"]
    checkpoint_root = (
        ROUND_DIR / "checkpoints" / "stage1_diagnostic"
        / FROZEN_BASELINE_SUITE / FROZEN_BASELINE_ABLATION_ID
        / variant / str(FIRST_MODEL_YEAR)
    )
    diagnostic_root = (
        ROUND_DIR / "results" / "stage1_diagnostic"
        / FROZEN_BASELINE_SUITE / FROZEN_BASELINE_ABLATION_ID
        / variant / str(FIRST_MODEL_YEAR)
    )
    seed = CANONICAL_DIAGNOSTIC_SEED
    return {
        "pack": (
            ROUND_DIR / "cache" / FROZEN_BASELINE_SUITE
            / f"pack_{variant}.pt"
        ),
        "checkpoint": checkpoint_root / f"seed_{seed}.pt",
        "resume": checkpoint_root / f"seed_{seed}.resume.pt",
        "epoch_metrics": checkpoint_root / f"seed_{seed}.epoch_metrics.jsonl",
        "score": diagnostic_root / f"seed_{seed}_score.parquet",
        "meta": diagnostic_root / f"seed_{seed}_meta.json",
        "summary": diagnostic_root / f"diagnostic_summary_seed_{seed}.json",
    }


def _frozen_baseline_reference(
) -> tuple[
    dict, str, np.ndarray, np.ndarray, pd.DatetimeIndex, pd.Index,
]:
    """Validate and read v0.3.21 16/16 without rewriting its identity."""
    if PATH_NAME != "daily" or HEAD_ABLATION_ID is not None:
        raise RuntimeError("冻结 16/16 基线只能在 daily、无当前 ablation 身份时读取")
    paths = _frozen_baseline_paths()
    missing = [
        f"{name}={path}" for name, path in paths.items()
        if name != "resume" and (not path.is_file() or path.stat().st_size == 0)
    ]
    if missing:
        raise FileNotFoundError(f"冻结 16/16 基线产物不完整: {missing}")
    if paths["resume"].exists():
        raise RuntimeError(f"冻结 16/16 仍有 resume，拒绝引用: {paths['resume']}")

    try:
        pack = torch.load(paths["pack"], map_location="cpu", weights_only=False)
    except Exception as exc:
        raise ValueError(f"冻结 16/16 pack 不可读: {paths['pack']}") from exc
    if not isinstance(pack, dict):
        raise TypeError("冻结 16/16 pack payload 非 dict")
    pack_identity = (
        pack.get("schema_version"),
        pack.get("path"),
        pack.get("variant"),
    )
    expected_pack_identity = (
        4,
        "daily",
        FM.PATH_VARIANTS["daily"],
    )
    if pack_identity != expected_pack_identity:
        raise ValueError(
            f"冻结 16/16 pack identity={pack_identity} != {expected_pack_identity}"
        )
    historical_code_sha = pack.get("code_sha256")
    # 注: 这里校验的是 0.3.21 历史冻结 pack 的指纹字段名, 属只读兼容路径,
    # 与 r6 无关, 故保持旧文件名不改。
    required_code_files = {"train_r1.py", "factor_r1.py", "factor.py"}
    if (
        not isinstance(historical_code_sha, dict)
        or set(historical_code_sha) != required_code_files
    ):
        raise ValueError("冻结 16/16 pack code_sha256 字段漂移")
    for name, digest in historical_code_sha.items():
        _require_sha256(digest, field=f"frozen.pack.code_sha256.{name}")
    pack_sha = _require_sha256(
        pack.get("pack_sha256"), field="frozen.pack.pack_sha256"
    )
    if pack.get("feature_contract") != FM.FEATURE_CONTRACT:
        raise ValueError("冻结 16/16 pack feature_contract 漂移")
    if tuple(np.asarray(pack.get("feature_names")).astype(str)) != FM.FIELDS:
        raise ValueError("冻结 16/16 pack feature_names/order 漂移")
    if tuple(
        np.asarray(pack.get("research_excluded_symbols")).astype(str)
    ) != FM.RESEARCH_EXCLUDED_SYMBOLS:
        raise ValueError("冻结 16/16 pack ATRI 排除契约漂移")
    shape = (len(pack["dates"]), len(pack["symbols"]))
    for key in ("y_eval", "feature_eligibility"):
        if np.asarray(pack.get(key)).shape != shape:
            raise ValueError(f"冻结 16/16 pack {key} shape 漂移")
    if np.asarray(pack.get("scaler")).shape != (
        4, FM.DAILY_LOOKBACK, len(FM.FIELDS)
    ):
        raise ValueError("冻结 16/16 pack scaler shape 漂移")
    FM.validate_research_symbol_axis(np.asarray(pack["symbols"]))

    try:
        checkpoint = torch.load(
            paths["checkpoint"], map_location="cpu", weights_only=False
        )
    except Exception as exc:
        raise ValueError(
            f"冻结 16/16 checkpoint 不可读: {paths['checkpoint']}"
        ) from exc
    if not isinstance(checkpoint, dict) or not isinstance(
        checkpoint.get("manifest"), dict
    ):
        raise TypeError("冻结 16/16 checkpoint/manifest 非 dict")
    manifest = checkpoint["manifest"]
    expected_manifest = {
        "schema_version": 4,
        "path": "daily",
        "variant": FM.PATH_VARIANTS["daily"],
        "model_year": FIRST_MODEL_YEAR,
        "seed": CANONICAL_DIAGNOSTIC_SEED,
        "alpha_count": FM.N_ALPHA,
        "risk_count": FM.N_RISK,
        "experiment_kind": FROZEN_BASELINE_EXPERIMENT_KIND,
        "ablation_id": FROZEN_BASELINE_ABLATION_ID,
        "initial_warm_start": f"cold-start@{FIRST_MODEL_YEAR}",
        "previous_checkpoint": None,
        "pack_sha256": pack_sha,
        "code_sha256": historical_code_sha,
    }
    for key, value in expected_manifest.items():
        if manifest.get(key) != value:
            raise ValueError(
                f"冻结 16/16 checkpoint {key}={manifest.get(key)!r} != {value!r}"
            )
    checkpoint_sha = _sha256_file(paths["checkpoint"])
    MODEL.validate_model_state_dict(
        checkpoint.get("state_dict"),
        context="frozen v0.3.21 16/16 checkpoint",
        path="daily",
        alpha_count=FM.N_ALPHA,
        risk_count=FM.N_RISK,
        hidden_dim=FM.HIDDEN_DIM,
        dropout=FM.DROPOUT,
        lookback=FM.DAILY_LOOKBACK,
    )
    epoch_rows = _read_epoch_metrics(paths["epoch_metrics"])
    epoch_metrics_sha = _require_sha256(
        manifest.get("epoch_metrics_sha256"),
        field="frozen.checkpoint.epoch_metrics_sha256",
    )
    if manifest.get("epoch_metrics_path") != (
        f"{FIRST_MODEL_YEAR}/seed_{CANONICAL_DIAGNOSTIC_SEED}"
        ".epoch_metrics.jsonl"
    ):
        raise ValueError("冻结 16/16 epoch_metrics_path 漂移")
    if epoch_metrics_sha != _sha256_file(paths["epoch_metrics"]):
        raise ValueError("冻结 16/16 epoch metrics 哈希漂移")
    best_epoch = int(manifest.get("best_epoch", 0))
    best_val_r2 = float(manifest.get("best_val_r2", float("nan")))
    if (
        best_epoch < 1
        or best_epoch > len(epoch_rows)
        or int(epoch_rows[best_epoch - 1].get("epoch", -1)) != best_epoch
        or not np.isfinite(best_val_r2)
    ):
        raise ValueError("冻结 16/16 best epoch/R² 与 epoch metrics 不一致")
    best_row = epoch_rows[best_epoch - 1]

    meta = _read_json_object(paths["meta"], label="冻结 16/16 diagnostic meta")
    summary = _read_json_object(
        paths["summary"], label="冻结 16/16 diagnostic summary"
    )
    score_sha = _sha256_file(paths["score"])
    expected_meta = {
        "schema_version": 1,
        "artifact_kind": "research_diagnostic_non_serving",
        "formal_eligible": False,
        "path": "daily",
        "variant": FM.PATH_VARIANTS["daily"],
        "model_year": FIRST_MODEL_YEAR,
        "seed": CANONICAL_DIAGNOSTIC_SEED,
        "alpha_count": FM.N_ALPHA,
        "risk_count": FM.N_RISK,
        "experiment_kind": FROZEN_BASELINE_EXPERIMENT_KIND,
        "ablation_id": FROZEN_BASELINE_ABLATION_ID,
        "code_sha256": historical_code_sha,
        "pack_sha256": pack_sha,
        "checkpoint_sha256": checkpoint_sha,
        "score_sha256": score_sha,
    }
    for key, value in expected_meta.items():
        if meta.get(key) != value:
            raise ValueError(
                f"冻结 16/16 diagnostic meta {key}={meta.get(key)!r} != {value!r}"
            )
    expected_summary = {
        "schema_version": 2,
        "artifact_kind": "research_diagnostic_non_serving",
        "formal_eligible": False,
        "path": "daily",
        "variant": FM.PATH_VARIANTS["daily"],
        "model_year": FIRST_MODEL_YEAR,
        "seed_stage": "S1",
        "seeds": [CANONICAL_DIAGNOSTIC_SEED],
        "alpha_count": FM.N_ALPHA,
        "risk_count": FM.N_RISK,
        "experiment_kind": FROZEN_BASELINE_EXPERIMENT_KIND,
        "ablation_id": FROZEN_BASELINE_ABLATION_ID,
        "code_sha256": historical_code_sha,
        "pack_sha256": pack_sha,
        "selected_score_sha256": score_sha,
    }
    for key, value in expected_summary.items():
        if summary.get(key) != value:
            raise ValueError(
                f"冻结 16/16 summary {key}={summary.get(key)!r} != {value!r}"
            )
    if (
        summary.get("aggregation", {}).get("kind") != "selected_seed"
        or summary.get("per_seed", {}).get(
            str(CANONICAL_DIAGNOSTIC_SEED)
        ) != meta.get("metrics")
        or summary.get("aggregation", {}).get("ic_long")
        != meta.get("metrics", {}).get("ic_long")
    ):
        raise ValueError("冻结 16/16 summary 与 meta metrics 不一致")

    positions, index, columns = _expected_inference_axes(
        pack, FIRST_MODEL_YEAR, allow_preroll_diagnostic=True
    )
    finite = np.asarray(pack["feature_eligibility"], dtype=bool)[positions]
    score = _read_validate_serving_score(
        paths["score"], index, columns, finite
    )
    expected_dates = (
        str(index[0].date()), str(index[-1].date()), len(columns)
    )
    for payload, label in ((meta, "meta"), (summary, "summary")):
        actual_dates = (
            payload.get("dates_start"),
            payload.get("dates_end"),
            payload.get("symbols"),
        )
        if actual_dates != expected_dates:
            raise ValueError(
                f"冻结 16/16 {label} 日期/股票轴={actual_dates} != {expected_dates}"
            )

    y_eval = np.asarray(pack["y_eval"], dtype=np.float64)
    score_values = score.to_numpy(dtype=np.float64)
    ic_values: list[float] = []
    rankic_values: list[float] = []
    for row, t in enumerate(positions):
        mask = finite[row] & np.isfinite(y_eval[t])
        ic_values.append(
            _cross_sectional_ic(score_values[row], y_eval[t], mask)
        )
        rankic_values.append(
            MODEL.rank_ic(score_values[row], y_eval[t], mask)
        )
    if _metric_summary(ic_values) != summary["aggregation"]["ic_long"]:
        raise ValueError("冻结 16/16 score 重算 IC_long 与 summary 不一致")

    record = {
        "axis": "baseline",
        "config": _runtime_config_identity(),
        "training_source": "historical_frozen_v0321",
        "retrained": False,
        "source_identity": {
            "suite": FROZEN_BASELINE_SUITE,
            "ablation_id": FROZEN_BASELINE_ABLATION_ID,
            "experiment_kind": FROZEN_BASELINE_EXPERIMENT_KIND,
        },
        "source_paths": {
            name: path.relative_to(ROUND_DIR).as_posix()
            for name, path in paths.items()
            if name != "resume"
        },
        "pack_sha256": pack_sha,
        "checkpoint_sha256": checkpoint_sha,
        "epoch_metrics_sha256": epoch_metrics_sha,
        "score_sha256": score_sha,
        "summary_sha256": _sha256_file(paths["summary"]),
        "best_epoch": best_epoch,
        "best_faithful_val_r2": best_val_r2,
        "stopped_after_epoch": int(epoch_rows[-1]["epoch"]),
        "best_epoch_metrics": best_row,
        "diagnostic": meta["metrics"],
        "diagnostic_rankic_long": _metric_summary(rankic_values),
    }
    return (
        record,
        pack_sha,
        np.asarray(ic_values, dtype=np.float64),
        np.asarray(rankic_values, dtype=np.float64),
        index,
        columns,
    )


def cmd_ablation_report(args) -> int:
    """Compare nine new daily/S1 candidates with frozen v0.3.21 16/16."""
    if HEAD_ABLATION_ID is not None:
        raise ValueError("ablation-report 本身不要传 --ablation")
    requested_path = PATH_NAME
    requested_round = ROUND_NAME
    if requested_path != "daily":
        raise ValueError("SPEC 0.3.25 ablation-report 只允许 daily")
    new_candidate_order = list(HEAD_ABLATION_CONFIGS)
    candidate_order = [FROZEN_BASELINE_REPORT_ID, *new_candidate_order]
    candidate_records: dict[str, dict] = {}
    pack_sha256_by_candidate: dict[str, str] = {}
    daily_ic_long: dict[str, np.ndarray] = {}
    daily_rankic_long: dict[str, np.ndarray] = {}
    report_path: Path | None = None
    try:
        configure_runtime(requested_path, requested_round)
        (
            frozen_record,
            frozen_pack_sha,
            frozen_ic_long,
            frozen_rankic_long,
            reference_index,
            reference_columns,
        ) = _frozen_baseline_reference()
        candidate_records[FROZEN_BASELINE_REPORT_ID] = frozen_record
        pack_sha256_by_candidate[FROZEN_BASELINE_REPORT_ID] = frozen_pack_sha
        daily_ic_long[FROZEN_BASELINE_REPORT_ID] = frozen_ic_long
        daily_rankic_long[FROZEN_BASELINE_REPORT_ID] = frozen_rankic_long

        for candidate in new_candidate_order:
            configure_runtime(requested_path, requested_round, candidate)
            pack = load_pack()
            pack_sha256_by_candidate[candidate] = pack["pack_sha256"]
            year = FIRST_MODEL_YEAR
            seed = CANONICAL_DIAGNOSTIC_SEED
            checkpoint_path = _ckpt_path(year, seed)
            checkpoint = _validate_checkpoint(checkpoint_path, year, seed, pack)
            if _resume_path(year, seed).exists():
                raise RuntimeError(f"候选仍有 resume，拒绝汇总: {candidate}")
            positions, index, columns = _expected_inference_axes(
                pack, year, allow_preroll_diagnostic=True
            )
            if not index.equals(reference_index) or not columns.equals(
                reference_columns
            ):
                raise RuntimeError(f"{candidate} 诊断轴与冻结 16/16 不一致")
            finite = np.asarray(pack["feature_eligibility"], dtype=bool)[positions]
            score, diagnostic_meta = _read_validate_diagnostic_pair(
                year, seed, pack, index, columns, finite
            )
            epoch_rows = _read_epoch_metrics(_epoch_metrics_path(year, seed))
            best_epoch = int(checkpoint["manifest"]["best_epoch"])
            if best_epoch > len(epoch_rows):
                raise RuntimeError(
                    f"{candidate} best_epoch={best_epoch} 超出 metrics={len(epoch_rows)}"
                )
            best_row = epoch_rows[best_epoch - 1]
            if int(best_row["epoch"]) != best_epoch:
                raise RuntimeError(f"{candidate} best epoch metrics 错位")
            y_eval = np.asarray(pack["y_eval"], dtype=np.float64)
            score_values = score.to_numpy(dtype=np.float64)
            ic_values: list[float] = []
            rankic_values: list[float] = []
            for row, t in enumerate(positions):
                mask = finite[row] & np.isfinite(y_eval[t])
                ic_values.append(
                    _cross_sectional_ic(score_values[row], y_eval[t], mask)
                )
                rankic_values.append(
                    MODEL.rank_ic(score_values[row], y_eval[t], mask)
                )
            daily_ic_long[candidate] = np.asarray(ic_values, dtype=np.float64)
            daily_rankic_long[candidate] = np.asarray(rankic_values, dtype=np.float64)
            candidate_records[candidate] = {
                "axis": HEAD_ABLATION_CONFIGS[candidate]["axis"],
                "config": _runtime_config_identity(),
                "training_source": HEAD_ABLATION_SUITE,
                "retrained": True,
                "pack_sha256": pack["pack_sha256"],
                "checkpoint_sha256": _sha256_file(checkpoint_path),
                "best_epoch": best_epoch,
                "best_faithful_val_r2": float(
                    checkpoint["manifest"]["best_val_r2"]
                ),
                "stopped_after_epoch": int(epoch_rows[-1]["epoch"]),
                "best_epoch_metrics": best_row,
                "diagnostic": diagnostic_meta["metrics"],
                "diagnostic_rankic_long": _metric_summary(rankic_values),
            }

        contrasts = {
            f"{candidate}_minus_baseline": {
                FROZEN_BASELINE_REPORT_ID: -1.0,
                candidate: 1.0,
            }
            for candidate in new_candidate_order
        }
        report = {
            "schema": "aqh.us_abcm.hyperparam_ablation_report.v3",
            "artifact_kind": "research_diagnostic_non_serving",
            "formal_eligible": False,
            "path": requested_path,
            "variant": FM.PATH_VARIANTS[requested_path],
            "model_year": FIRST_MODEL_YEAR,
            "seed": CANONICAL_DIAGNOSTIC_SEED,
            "candidate_order": candidate_order,
            "new_training_candidates": new_candidate_order,
            "frozen_reference_candidates": [FROZEN_BASELINE_REPORT_ID],
            "head_policy": {
                "economic_identity": "r = beta * lambda + alpha",
                "required_invariant": "alpha_count == risk_count",
                "retained_versions": ["8/8", "16/16"],
                "newly_trained": ["8/8"],
                "frozen_historical": ["16/16"],
                "excluded": ["8/16", "16/8", "12/12", "24/24"],
            },
            "pack_sha256_by_candidate": pack_sha256_by_candidate,
            "candidates": candidate_records,
            "paired_ic_long_contrasts": {
                name: _candidate_contrast_report(daily_ic_long, weights)
                for name, weights in contrasts.items()
            },
            "paired_rankic_long_contrasts": {
                name: _candidate_contrast_report(daily_rankic_long, weights)
                for name, weights in contrasts.items()
            },
            "selection_boundary": (
                "2019 is a repeatedly-used development set; single-seed "
                "hyperparameter evidence only; historical 16/16 is read-only "
                "and not retrained; no seed-stability claim, no serving/formal "
                "eligibility, no automatic 2020 continuation"
            ),
        }
        report_path = (
            ROUND_DIR / "results" / "stage1_diagnostic" / HEAD_ABLATION_SUITE
            / "comparison" / FM.PATH_VARIANTS[requested_path]
            / "ablation_report.json"
        )
        output = getattr(args, "output", None)
        if output:
            report_path = Path(output)
        _atomic_json_dump(report, report_path)
    finally:
        configure_runtime(requested_path, requested_round)
    if report_path is None:
        raise RuntimeError("ablation report 未生成")
    _log(f"ablation-report: {report_path}")
    return 0


def cmd_head_ablation_report(args) -> int:
    """Backward-compatible command alias for v0.3.21 launch artifacts."""
    return cmd_ablation_report(args)


def cmd_verify_serving(args) -> int:
    _reject_head_ablation("verify-serving")
    years = _parse_years(args.years)
    _validate_model_years(years, allow_partial=True)
    seeds = _parse_seeds(args.seeds)
    pack = load_pack()
    errors: list[str] = []
    valid = 0
    for year in years:
        try:
            positions, index, columns = _expected_serving_axes(pack, year)
            finite = np.asarray(pack["feature_eligibility"], dtype=bool)[positions]
        except Exception as exc:
            errors.append(f"{year}: 无法建立 exact axes ({exc})")
            continue
        for seed in seeds:
            try:
                _read_validate_serving_pair(year, seed, pack, index, columns, finite)
            except Exception as exc:
                errors.append(f"{year}/seed={seed}: {exc}")
                continue
            valid += 3
    if errors:
        preview = "\n".join(f"  - {item}" for item in errors[:30])
        raise RuntimeError(f"serving 验证失败 ({len(errors)} 项):\n{preview}")
    _log(f"verify-serving: {valid} 个文件 PASS")
    return 0


def cmd_formal(args) -> int:
    """严格 2020-2026 × 5 seed 等权，并原子落 formal + manifest。"""
    _reject_head_ablation("formal")
    years = _parse_years(args.years)
    expected_years = list(range(FIRST_FORMAL_YEAR, LAST_FORMAL_YEAR + 1))
    if years != expected_years:
        raise ValueError(f"formal 年份必须精确为 {FIRST_FORMAL_YEAR}-{LAST_FORMAL_YEAR}")
    pack = load_pack()
    frames: list[pd.DataFrame] = []
    expected_indices: list[pd.DatetimeIndex] = []
    serving_meta_sha256: dict[str, dict[str, str]] = {}
    formal_columns: pd.Index | None = None
    for year in years:
        positions, index, columns = _expected_serving_axes(pack, year)
        finite = np.asarray(pack["feature_eligibility"], dtype=bool)[positions]
        if formal_columns is None:
            formal_columns = columns
        elif not formal_columns.equals(columns):
            raise RuntimeError("formal pack 股票轴跨年漂移")
        seed_frames: list[pd.DataFrame] = []
        serving_meta_sha256[str(year)] = {}
        for seed in FM.SEEDS:
            score = _read_validate_serving_pair(
                year, seed, pack, index, columns, finite)
            seed_frames.append(score)
            serving_meta_sha256[str(year)][str(seed)] = _sha256_file(
                _serving_paths(year, seed)[2])
        # SPEC 0.6.0: 门与 FM.SEEDS **解耦**。旧写法 len(FM.SEEDS) 会让 r5 (SEEDS 改为
        # 单 seed) 静默放行一个"单 seed 的 formal"; formal 的语义是多 seed 集成,
        # 最小 seed 数是独立常量。r5 在此**必然失败, 这是设计** —— 其 score 走
        # diagnostic 口径 (SPEC round_r5_score_path)。
        if len(seed_frames) < FM.FORMAL_MIN_SEEDS:
            raise RuntimeError(
                f"formal {year}: seed 数 {len(seed_frames)} < FORMAL_MIN_SEEDS "
                f"{FM.FORMAL_MIN_SEEDS} —— formal 是多 seed 等权集成, 单/双 seed 不构成 formal。"
                "若这是 r5 单 seed 轮, 请改用 diagnostic 口径出分, 不要放宽本门。"
            )
        combined = seed_frames[0].copy()
        for frame in seed_frames[1:]:
            combined = combined + frame
        frames.append(combined / len(seed_frames))
        expected_indices.append(index)
    formal = pd.concat(frames).sort_index()
    expected_index = expected_indices[0]
    for index in expected_indices[1:]:
        expected_index = expected_index.append(index)
    expected_index = expected_index.sort_values()
    if expected_index.has_duplicates or not formal.index.equals(expected_index):
        raise RuntimeError("formal 日期轴不等于 serving exact axes")
    if formal.index.min() < pd.Timestamp(f"{FIRST_FORMAL_YEAR}-01-01"):
        raise RuntimeError("formal 含 2020 前 pre-roll 行")
    if formal_columns is None or not formal.columns.equals(formal_columns):
        raise RuntimeError("formal 股票轴漂移")
    formal_root = ROUND_DIR / "results" / "formal" / VARIANT
    out = formal_root / "formal_factor.parquet"
    meta_path = formal_root / "formal_factor.meta.json"
    _atomic_parquet(formal, out)
    manifest = {
        "schema_version": SERVING_SCHEMA_VERSION,
        "path": PATH_NAME, "variant": VARIANT,
        "model_years": years, "seeds": list(FM.SEEDS),
        "code_sha256": _code_sha256(),
        "pack_sha256": pack["pack_sha256"],
        "serving_meta_sha256": serving_meta_sha256,
        "formal_sha256": _sha256_file(out),
        "start": str(formal.index.min().date()),
        "end": str(formal.index.max().date()),
        "aggregation": "exact five-seed arithmetic mean",
    }
    _atomic_json_dump(manifest, meta_path)
    pd.testing.assert_frame_equal(pd.read_parquet(out), formal, check_exact=True)
    if json.loads(meta_path.read_text(encoding="utf-8")) != manifest:
        raise RuntimeError("formal manifest readback 不一致")
    _log(f"formal: {formal.shape} → {out}")
    return 0


# ══════════════════════════════════════════════════════════════════════════
# dag / smoke / selftest
# ══════════════════════════════════════════════════════════════════════════

def _device(args) -> torch.device:
    if getattr(args, "device", None):
        return torch.device(args.device)
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def _parse_years(spec: str) -> list[int]:
    raw = str(spec).strip()
    if not raw:
        raise ValueError("年份列表不能为空")
    years: list[int] = []
    for token in (part.strip() for part in raw.split(",")):
        if not token:
            raise ValueError(f"年份表达式含空项: {spec!r}")
        if "-" in token:
            bounds = token.split("-")
            if len(bounds) != 2:
                raise ValueError(f"年份范围非法: {token!r}")
            start, end = map(int, bounds)
            if start > end:
                raise ValueError(f"年份范围必须升序: {token!r}")
            years.extend(range(start, end + 1))
        else:
            years.append(int(token))
    if len(set(years)) != len(years):
        raise ValueError(f"年份不允许重复: {years}")
    return years


def _parse_seeds(spec: str | None) -> list[int]:
    seeds = (
        list(FM.SEEDS) if spec is None
        else [int(part.strip()) for part in spec.split(",") if part.strip()]
    )
    if not seeds:
        raise ValueError("seed 列表不能为空")
    if len(set(seeds)) != len(seeds):
        raise ValueError(f"seed 不允许重复: {seeds}")
    invalid = [seed for seed in seeds if seed not in FM.SEEDS]
    if invalid:
        raise ValueError(f"seed 必须来自固定集 {FM.SEEDS}，收到 {invalid}")
    return seeds


def _parse_diagnostic_seeds(spec: str | None) -> tuple[list[int], str]:
    """SPEC 0.3.21: 2019 hyperparameter diagnostics are permanently S1-only."""
    seeds = [CANONICAL_DIAGNOSTIC_SEED] if spec is None else _parse_seeds(spec)
    if seeds == [CANONICAL_DIAGNOSTIC_SEED]:
        return seeds, "S1"
    raise ValueError(
        f"diagnostic seeds 只允许 S1={[CANONICAL_DIAGNOSTIC_SEED]}，收到 {seeds}"
    )


def _validate_model_years(years: list[int], *, allow_partial: bool) -> None:
    if not years:
        raise ValueError("model years 不能为空")
    if years != sorted(years) or len(set(years)) != len(years):
        raise ValueError(f"model years 必须严格升序且不重复: {years}")
    if years != list(range(years[0], years[-1] + 1)):
        raise ValueError(f"warm-start 年链必须连续: {years}")
    if years[0] < FIRST_MODEL_YEAR or years[-1] > LAST_MODEL_YEAR:
        raise ValueError(
            f"model years 必须在 {FIRST_MODEL_YEAR}-{LAST_MODEL_YEAR}: {years}"
        )
    expected = list(range(FIRST_MODEL_YEAR, LAST_MODEL_YEAR + 1))
    if not allow_partial and years != expected:
        raise ValueError(f"必须精确覆盖完整年链 {expected}")


def cmd_train_stage1(args) -> int:
    _assert_head_ablation_scope(args.year, args.seed)
    if not os.environ.get("AQH_US_ABCM_ALLOW_TRAINING") and not args.allow_local:
        _log(
            "本地正式训练被禁止 "
            "(设 AQH_US_ABCM_ALLOW_TRAINING=1 或显式 --allow-local)"
        )
        return 2
    pack = load_pack()
    train_one(pack, args.year, args.seed, _device(args),
              max_epochs=args.max_epochs, max_train_days=args.max_train_days)
    return 0


def _parse_gpu_ids(spec: str | None) -> list[int]:
    if not spec:
        return []
    ids = [int(part.strip()) for part in spec.split(",") if part.strip()]
    if not ids or any(gpu_id < 0 for gpu_id in ids):
        raise ValueError(f"--gpu-ids 必须是非负整数列表，收到 {spec!r}")
    if len(set(ids)) != len(ids):
        raise ValueError(f"--gpu-ids 不允许重复，收到 {spec!r}")
    return ids


def cmd_dag(args) -> int:
    """seed 链并行；显式 GPU affinity 下每张卡同时最多一条链。"""
    years = _parse_years(args.years)
    _validate_model_years(years, allow_partial=True)
    seeds = _parse_seeds(args.seeds)
    if HEAD_ABLATION_ID is not None:
        if years != [FIRST_MODEL_YEAR] or seeds != [CANONICAL_DIAGNOSTIC_SEED]:
            raise ValueError("head 消融 dag 只允许 2019/S1=990203")
    if years[0] > FIRST_MODEL_YEAR:
        pack = load_pack()
        _verify_checkpoints([years[0] - 1], seeds, pack, require_no_resume=True)
    if args.max_parallel < 1:
        raise ValueError("--max-parallel 必须 >= 1")
    gpu_ids = _parse_gpu_ids(getattr(args, "gpu_ids", None))
    if gpu_ids and args.max_parallel > len(gpu_ids):
        raise ValueError(
            f"max_parallel={args.max_parallel} 超过显式 GPU 数 {len(gpu_ids)}；"
            "禁止同卡静默超卖"
        )
    if gpu_ids and args.device not in (None, "cuda", "cuda:0"):
        raise ValueError(
            "使用 --gpu-ids 时不要再指定物理 --device；"
            "子进程统一使用可见卡 cuda:0"
        )
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    py = sys.executable
    active_slots: list[int | None] = (
        list(gpu_ids[:args.max_parallel]) if gpu_ids
        else [None] * args.max_parallel
    )
    free_slots = list(active_slots)
    procs: dict[int, tuple[subprocess.Popen, object, int | None]] = {}
    queue = list(seeds)
    fails: list[str] = []
    run_id = time.strftime("%Y%m%dT%H%M%S")
    schedule_path = LOG_DIR / f"dag_{VARIANT}_schedule.jsonl"

    def _schedule_event(event: str, **payload) -> None:
        row = {
            "run_id": run_id,
            "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "event": event,
            "round": ROUND_NAME,
            "path": PATH_NAME,
            "variant": VARIANT,
            "alpha_count": ALPHA_COUNT,
            "risk_count": RISK_COUNT,
            **_experiment_manifest_fields(),
            **payload,
        }
        with schedule_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _chain_cmd(seed: int, child_device: str | None) -> list[str]:
        common = (
            f" --path {shlex.quote(PATH_NAME)}"
            f" --round {shlex.quote(ROUND_NAME)}"
            # ★ SPEC 0.8.0 (r6) 必须透传标签变体 —— dag fork 出的子进程会重新解析
            # 命令行, 不带这个参数就退回默认值 "baseline", 于是所有变体都去写
            # baseline 的 checkpoint 目录并互相抢 owner.lock。
            # 2026-09-08 实测: 变体 A/B 启动 10 秒即因
            # "checkpoint ownership 已被占用 ...label_baseline/2019/seed_990203.owner.lock"
            # 而 rc=1, 只有 baseline 因默认值恰好匹配才存活。
            f" --label-variant {shlex.quote(LABEL_VARIANT)}"
        )
        if HEAD_ABLATION_ID is not None:
            common += f" --ablation {shlex.quote(HEAD_ABLATION_ID)}"
        script = " && ".join(
            f"{shlex.quote(py)} {shlex.quote(str(Path(__file__).resolve()))} "
            f"train-stage1{common} --year {year} --seed {seed}"
            + (f" --device {shlex.quote(child_device)}" if child_device else "")
            for year in years
        )
        return ["bash", "-lc", script]

    base_env = dict(os.environ, AQH_US_ABCM_ALLOW_TRAINING="1")
    _schedule_event(
        "dag_start", years=years, seeds=seeds, gpu_ids=gpu_ids,
        max_parallel=args.max_parallel,
    )
    try:
        while queue or procs:
            while queue and free_slots:
                seed = queue.pop(0)
                gpu_id = free_slots.pop(0)
                child_env = dict(base_env)
                child_device = args.device
                if gpu_id is not None:
                    child_env["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"
                    child_env["CUDA_VISIBLE_DEVICES"] = str(gpu_id)
                    child_device = "cuda:0"
                gpu_tag = f"gpu{gpu_id}" if gpu_id is not None else "auto"
                logf = (LOG_DIR / f"dag_{VARIANT}_seed{seed}_{gpu_tag}.log").open(
                    "a", encoding="utf-8"
                )
                proc = subprocess.Popen(
                    _chain_cmd(seed, child_device), stdout=logf,
                    stderr=subprocess.STDOUT, env=child_env,
                    start_new_session=True,
                )
                procs[seed] = (proc, logf, gpu_id)
                _schedule_event("seed_start", seed=seed, gpu_id=gpu_id, pid=proc.pid)
                _log(
                    f"dag: 启动 seed={seed} 链 ({years[0]}→{years[-1]}) "
                    f"gpu={gpu_id if gpu_id is not None else 'auto'} pid={proc.pid}"
                )
            for seed, (proc, logf, gpu_id) in list(procs.items()):
                if proc.poll() is None:
                    continue
                logf.close()
                if proc.returncode != 0:
                    fails.append(f"seed{seed}@gpu{gpu_id} rc={proc.returncode}")
                _schedule_event(
                    "seed_end", seed=seed, gpu_id=gpu_id,
                    returncode=proc.returncode,
                )
                _log(
                    f"dag: seed={seed} 链结束 gpu="
                    f"{gpu_id if gpu_id is not None else 'auto'} rc={proc.returncode}"
                )
                free_slots.append(gpu_id)
                del procs[seed]
            if queue or procs:
                time.sleep(5)
    except BaseException:
        for seed, (proc, logf, gpu_id) in procs.items():
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait(timeout=10)
            logf.close()
            _schedule_event(
                "seed_interrupted", seed=seed, gpu_id=gpu_id, pid=proc.pid,
            )
        raise
    _schedule_event("dag_end", failures=fails)
    _log(f"dag 完成; 失败: {fails or '无'}")
    return 1 if fails else 0


def cmd_smoke(args) -> int:
    """截断真数据端到端冒烟，checkpoint 落独立 smoke 树。"""
    global CKPT_ROOT
    pack = load_pack()
    if args.max_symbols and len(pack["symbols"]) > args.max_symbols:
        n = args.max_symbols
        if n < FM.MIN_CROSS_SECTION:
            raise ValueError(
                f"smoke max_symbols={n} < MIN_CROSS_SECTION={FM.MIN_CROSS_SECTION}"
            )
        slice_keys = [
            "fields", "close_adj", "y_mse", "y_rsq", "y_eval", "y_eval_raw",
            "base_train_mask", "feature_eligibility",
        ]
        slice_keys.append("identity_support")  # SPEC 0.3.36: 所有 pack 都带
        slice_keys.append("liquidity_support")  # SPEC 0.5.0
        if _is_market_cap_early_stop_experiment():
            slice_keys.append("market_cap")
        for key in slice_keys:
            pack[key] = pack[key][:, :n, ...]
        pack["symbols"] = pack["symbols"][:n]
        pack["pack_sha256"] = _pack_content_sha256(
            {key: value for key, value in pack.items() if key != "pack_sha256"}
        )
    smoke_root = ROUND_DIR / "checkpoints_smoke"
    if HEAD_ABLATION_ID is not None:
        smoke_root = smoke_root / ACTIVE_EXPERIMENT_SUITE / HEAD_ABLATION_ID
    CKPT_ROOT = smoke_root / VARIANT / f"n{len(pack['symbols'])}"
    year = args.year or FIRST_MODEL_YEAR
    _validate_model_years([year], allow_partial=True)
    res = train_one(pack, year, FM.SEEDS[0], _device(args),
                    max_epochs=args.max_epochs, max_train_days=args.max_train_days,
                    log_prefix="[smoke] ")
    _log(f"smoke 完成: {res}")
    return 0


def cmd_selftest(args) -> int:
    """合成自测：resume/原子写/双 mask，并真实走 1 epoch 训练闭环。"""
    global CKPT_ROOT
    _log("selftest: resume + atomic write + label-free serving mask")
    with tempfile.TemporaryDirectory(prefix="us_abcm_selftest_") as tmp_name:
        tmp = Path(tmp_name)
        pack_identity = {"pack_sha256": "a" * 64}
        model = torch.nn.Linear(3, 2)
        optimizer = torch.optim.Adam(model.parameters(), lr=1e-4)
        loss = model(torch.ones(4, 3)).square().mean()
        loss.backward()
        optimizer.step()
        optimizer.zero_grad(set_to_none=True)
        saved_model = {
            key: value.detach().clone() for key, value in model.state_dict().items()
        }
        saved_step = next(iter(optimizer.state.values()))["step"].detach().clone()
        best_state = {key: value.clone() for key, value in saved_model.items()}
        rng = np.random.RandomState(20260713)
        expected_rng = np.random.RandomState()
        expected_rng.set_state(rng.get_state())
        expected_next = int(expected_rng.randint(0, 2 ** 31))
        resume_path = tmp / "state.resume.pt"
        resume_metrics = {
            "schema": "aqh.us_abcm.epoch_metrics.v5",
            "round": ROUND_NAME,
            "path": PATH_NAME,
            "variant": VARIANT,
            "model_year": FIRST_MODEL_YEAR,
            "seed": FM.SEEDS[0],
            "epoch": 1,
        }
        _save_resume(
            resume_path, model, optimizer, 1, best_state, 0.125, 1, 0,
            model_year=FIRST_MODEL_YEAR, seed=FM.SEEDS[0], pack=pack_identity,
            initial_warm_start=f"cold-start@{FIRST_MODEL_YEAR}",
            previous_checkpoint=None, previous_checkpoint_sha256=None, rng=rng,
            epoch_metrics=resume_metrics,
        )
        with torch.no_grad():
            for parameter in model.parameters():
                parameter.add_(100.0)
        rng.randint(0, 2 ** 31, size=8)
        start, loaded_best, best_r2, best_epoch, patience, resume_epoch = _load_resume(
            resume_path, model, optimizer,
            model_year=FIRST_MODEL_YEAR, seed=FM.SEEDS[0], pack=pack_identity,
            expected_initial_warm_start=f"cold-start@{FIRST_MODEL_YEAR}",
            expected_previous_checkpoint=None, expected_previous_sha256=None,
            rng=rng,
        )
        assert (start, best_r2, best_epoch, patience, resume_epoch) == (
            2, 0.125, 1, 0, 1,
        )
        assert int(rng.randint(0, 2 ** 31)) == expected_next
        for key, expected in saved_model.items():
            torch.testing.assert_close(model.state_dict()[key], expected)
            torch.testing.assert_close(loaded_best[key], expected)
        torch.testing.assert_close(
            next(iter(optimizer.state.values()))["step"], saved_step,
        )

        stable = tmp / "atomic.pt"
        _atomic_torch_save({"state": "stable"}, stable)
        stable_bytes = stable.read_bytes()
        original_torch_save = torch.save

        def _failing_save(payload, path, **kwargs):
            Path(path).write_bytes(b"partial")
            raise RuntimeError("injected atomic-write failure")

        torch.save = _failing_save
        try:
            try:
                _atomic_torch_save({"state": "new"}, stable)
            except RuntimeError as exc:
                assert "injected" in str(exc)
            else:
                raise AssertionError("未注入 atomic-write 失败")
        finally:
            torch.save = original_torch_save
        assert stable.read_bytes() == stable_bytes
        assert not list(tmp.glob("atomic.pt.tmp.*"))

    total = LOOKBACK + 3
    symbols = FM.MIN_CROSS_SECTION + 7
    t = LOOKBACK
    fields = np.ones((total, symbols, len(FM.FIELDS)), dtype=np.float32)
    close = np.full((total, symbols), 10.0, dtype=np.float32)
    fields[:, :, 3] = close
    base_train_mask = np.zeros((total, symbols), dtype=bool)
    feature_eligibility = np.zeros((total, symbols), dtype=bool)
    base_train_mask[t, :FM.MIN_CROSS_SECTION] = True
    feature_eligibility[t, -FM.MIN_CROSS_SECTION:] = True
    scaler = np.zeros((4, LOOKBACK, len(FM.FIELDS)), dtype=np.float32)
    scaler[0] = -1.0e6
    scaler[1] = 1.0e6
    scaler[3] = 1.0
    synthetic_pack = {
        "dates": pd.bdate_range("2020-01-02", periods=total).to_numpy(),
        "symbols": np.asarray([f"S{idx:04d}" for idx in range(symbols)]),
        "fields": fields, "close_adj": close,
        "y_mse": np.zeros((total, symbols), dtype=np.float32),
        "y_rsq": np.zeros((total, symbols), dtype=np.float32),
        "y_eval": np.full((total, symbols), np.nan, dtype=np.float32),
        "y_eval_raw": np.full((total, symbols), np.nan, dtype=np.float32),
        "base_train_mask": base_train_mask,
        "feature_eligibility": feature_eligibility,
        "scaler": scaler,
    }
    gpu_pack = _GpuPack(synthetic_pack, torch.device("cpu"))
    batch = _batch_gpu(gpu_pack, t)
    assert batch is not None
    _, train_mask, serving_mask, _, _, label, _label_raw = batch
    np.testing.assert_array_equal(train_mask.numpy(), base_train_mask[t])
    np.testing.assert_array_equal(serving_mask.numpy(), feature_eligibility[t])
    assert not np.array_equal(train_mask.numpy(), serving_mask.numpy())
    assert torch.isnan(label).all()
    positions, _, _ = _expected_serving_axes(synthetic_pack, 2020)
    assert t in positions, "serving 不应被 y_eval=NaN 或 KNN train mask 阻断"

    # 真实走过 train_one 的训练/验证/原子 checkpoint 路径，但仅各 1 个有效日。
    dates = pd.bdate_range("2007-01-02", "2019-12-31").to_numpy()
    total = len(dates)
    symbols = FM.MIN_CROSS_SECTION + 1
    years = _year_of(dates)
    train_t = int(np.flatnonzero(years == 2017)[-1])
    val_t = int(np.flatnonzero(years == 2018)[0])
    fields = np.ones((total, symbols, len(FM.FIELDS)), dtype=np.float32)
    close = np.full((total, symbols), 10.0, dtype=np.float32)
    fields[:, :, FM.PRICE_FIELD_INDICES] = close[:, :, None]
    fields[:, :, FM.VOLUME_FIELD_INDEX] = 1_000_000.0
    base = np.zeros((total, symbols), dtype=bool)
    feature = np.zeros((total, symbols), dtype=bool)
    base[[train_t, val_t]] = True
    feature[[train_t, val_t]] = True
    y_mse = np.full((total, symbols), np.nan, dtype=np.float32)
    y_rsq = np.full((total, symbols), np.nan, dtype=np.float32)
    y_eval = np.full((total, symbols), np.nan, dtype=np.float32)
    y_mse[[train_t, val_t]] = np.linspace(0.01, 0.99, symbols, dtype=np.float32)
    y_rsq[[train_t, val_t]] = np.linspace(0.99, 0.01, symbols, dtype=np.float32)
    y_eval[val_t] = np.linspace(-0.2, 0.2, symbols, dtype=np.float32)
    scaler = np.zeros((4, LOOKBACK, len(FM.FIELDS)), dtype=np.float32)
    scaler[0] = -1.0e6
    scaler[1] = 1.0e6
    scaler[3] = 1.0
    training_pack = {
        "lookback": LOOKBACK,
        "sequence_steps": SEQUENCE_STEPS,
        "group_size": GROUP_SIZE,
        "schema_version": PACK_SCHEMA_VERSION,
        "path": PATH_NAME,
        "variant": VARIANT,
        "feature_contract": FM.FEATURE_CONTRACT,
        "feature_names": np.asarray(FM.FIELDS, dtype=str),
        "price_field_indices": np.asarray(FM.PRICE_FIELD_INDICES, dtype=np.int16),
        "research_excluded_symbols": np.asarray(FM.RESEARCH_EXCLUDED_SYMBOLS, dtype=str),
        "dates": dates,
        "symbols": np.asarray([f"T{idx:04d}" for idx in range(symbols)]),
        "fields": fields,
        "close_adj": close,
        "y_mse": y_mse,
        "y_rsq": y_rsq,
        "y_eval": y_eval,
        "y_eval_raw": y_eval,
        "base_train_mask": base,
        "feature_eligibility": feature,
        "scaler": scaler,
        "code_sha256": _code_sha256(),
    }
    # SPEC 0.3.36: 合成 pack 也必须带 universe 字段, 否则 _pack_content_sha256
    # 与 load_pack 的无条件校验在 selftest 路径上取不到键。
    training_pack.update({
        "identity_support": np.ones((total, symbols), dtype=bool),
        "liquidity_support": np.ones((total, symbols), dtype=bool),   # SPEC 0.5.0
        "universe_policy": (
            MARKET_CAP_UNIVERSE_POLICY
            if _is_market_cap_early_stop_experiment()
            else UNIVERSE_POLICY
        ),
    })
    if _is_market_cap_early_stop_experiment():
        training_pack.update({
            "market_cap": np.broadcast_to(
                np.geomspace(1.0e7, 1.0e12, symbols, dtype=np.float32),
                (total, symbols),
            ).copy(),
            "market_cap_weighting": MARKET_CAP_WEIGHTING_POLICY,
        })
    training_pack["pack_sha256"] = _pack_content_sha256(training_pack)
    original_ckpt_root = CKPT_ROOT
    with tempfile.TemporaryDirectory(prefix="us_abcm_trainloop_") as tmp_name:
        CKPT_ROOT = Path(tmp_name) / "checkpoints" / VARIANT
        try:
            result = train_one(
                training_pack, FIRST_MODEL_YEAR, FM.SEEDS[0],
                torch.device("cpu"), max_epochs=1, max_train_days=1,
                log_prefix="[selftest-train] ", allow_cpu_fallback=True,
            )
            checkpoint = _ckpt_path(FIRST_MODEL_YEAR, FM.SEEDS[0])
            assert checkpoint.is_file()
            assert not _resume_path(FIRST_MODEL_YEAR, FM.SEEDS[0]).exists()
            assert result["best_epoch"] == 1 and np.isfinite(result["best_val_r2"])
            _validate_checkpoint(
                checkpoint, FIRST_MODEL_YEAR, FM.SEEDS[0], training_pack,
            )
        finally:
            CKPT_ROOT = original_ckpt_root

    _selftest_two_path_sampling(training_pack)
    _log("selftest: ALL PASS")
    return 0


def _selftest_two_path_sampling(pack: dict) -> None:
    """SPEC 0.6.0 (r5) G2 — GPU/CPU 两路采样一致性回归。

    ⑭ 的缺陷之所以潜伏 4 个 round, 正是因为**没有任何回归项比对两条采样路径**:
    训练/serving 走 `_batch_gpu` (float32), 而 `factor.py` 生产推理走
    `FM.build_feature_path_sample` (float64 中间量), 两者在退化 scaler 位置
    相差 2.98 而无人发现。本门把「两路必须逐元素一致」变成硬回归。

    判据 max_diff = 0 (而非 1e-5): 修复后两路对末日 close 位置都走除法,
    IEEE 754 保证 x/x 精确为 1.0, 该位置两路都是精确的 (mu=1 时差为 0)。
    其余位置在 CPU 上以 float64 计算后转 float32, 与 GPU 的 float32 逐元素
    一致 —— 实测参照 [[us_rnn_research]] feature.py cmd_verify_pack 的同名检查。
    若本门 FAIL, 说明又出现了一处「两路运算不同」, 必须查明而非放宽阈值。
    """
    device = torch.device("cpu")
    gp = _GpuPack(pack, device)
    fields = pack["fields"]
    close = pack["close_adj"]
    scaler = pack["scaler"]
    n_dates = fields.shape[0]
    probes = [t for t in (n_dates - 1, n_dates - 2, LOOKBACK + 1) if LOOKBACK <= t < n_dates]
    if not probes:
        _log("selftest G2: 样本日不足, 跳过")
        return
    worst = 0.0
    for t_idx in probes:
        batch = _batch_gpu(gp, t_idx)
        if batch is None:
            continue
        x_gpu = batch[0].detach().cpu().numpy()
        # ★ SPEC 0.8.0 (r6) 硬门: 推理路径输入张量通道数恒为 6。
        # 市值与波动率只是标签构造的中间量, 一旦有人误把它们加进 fields, 这里立刻失败。
        if x_gpu.shape[2] != 6:
            raise RuntimeError(
                f"r6 推理输入通道数 = {x_gpu.shape[2]} != 6 —— "
                "市值/波动率等标签侧输入不得进入 fields 特征张量 (SPEC 0.8.0 ⑰)"
            )
        x_cpu, _ = FM.build_feature_path_sample(
            fields, close, t_idx, scaler, path=PATH_NAME, lookback=LOOKBACK,
        )
        if x_gpu.shape != x_cpu.shape:
            raise RuntimeError(
                f"G2 两路采样形状不一致: gpu={x_gpu.shape} cpu={x_cpu.shape}"
            )
        diff = np.abs(x_gpu - x_cpu)
        worst = max(worst, float(diff.max()) if diff.size else 0.0)
        if diff.size and diff.max() > 0.0:
            pos = np.unravel_index(int(np.argmax(diff)), diff.shape)
            field_name = FM.FIELDS[int(pos[2])]
            raise RuntimeError(
                f"G2 GPU/CPU 两路采样一致性 FAIL: t={t_idx} max_diff={diff.max():.6g} "
                f"at (symbol={pos[0]}, step={pos[1]}, field={field_name}, pos_in_group={pos[3]}); "
                "两路必须逐元素相同 —— 这正是 SPEC ⑭ 缺陷的检出方式, "
                "禁止放宽阈值绕过, 应查明哪一路的运算与另一路不同。"
            )
    _log(f"selftest G2 两路采样一致 PASS: {len(probes)} 个截面日, max_diff={worst:.6g}")


def _add_runtime_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--path", choices=("daily", "weekly"), default="weekly")
    # SPEC 0.6.0 (r5): 本代码只服务 r5 (d_in=14); r3/r4 冻结只读, 见 configure_runtime
    parser.add_argument("--round", dest="round_name", choices=("r6",), default="r6")
    # SPEC 0.8.0 (r6): 五个标签变体共用一个 pack, 由本参数选定训练/推理用哪一套。
    # build-pack 会一次性构造全部五套, 故 build-pack 时本参数只影响日志与 VARIANT 名。
    parser.add_argument(
        "--label-variant", dest="label_variant",
        choices=FM.LABEL_VARIANTS, default="baseline",
        help="r6 标签变体: baseline(=r3口径) / A 市值残差 / B 事前Sharpe / "
             "C 事前波动率残差 / D 未来Sharpe / E 未来波动率残差",
    )
    parser.add_argument(
        "--ablation", "--head-ablation",
        choices=tuple(DIAGNOSTIC_EXPERIMENT_CONFIGS),
        default=None,
        dest="head_ablation",
        help="隔离的 daily/2019/S1 超参或 v0.3.29 市值早停实验",
    )


def _add_preflight_scope_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--require-start", default=str(PREFLIGHT_START.date()))
    parser.add_argument("--require-through", default=str(PREFLIGHT_THROUGH.date()))


def main() -> int:
    ap = argparse.ArgumentParser(description="us_abcm_research 0.3.29 daily/weekly r3 trainer")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("data-preflight")
    _add_runtime_args(p)
    _add_preflight_scope_args(p)
    p.set_defaults(fn=cmd_data_preflight)

    p = sub.add_parser("knn-parity")
    _add_runtime_args(p)
    _add_preflight_scope_args(p)
    p.add_argument("--end", default="2018-12-31")
    p.add_argument("--days", type=int, default=520)
    p.add_argument("--max-symbols", type=int, default=300)
    p.add_argument("--corr-window", type=int, default=240)
    p.add_argument("--top-k", type=int, default=30)
    p.set_defaults(fn=cmd_knn_parity)

    p = sub.add_parser("build-pack")
    _add_runtime_args(p)
    _add_preflight_scope_args(p)
    p.add_argument("--end", default=None)
    p.add_argument("--max-symbols", type=int, default=0)
    p.add_argument("--knn-device", default="auto", choices=("auto", "cpu", "cuda"))
    p.add_argument("--allow-cpu-knn", action="store_true")
    p.set_defaults(fn=cmd_build_pack)

    p = sub.add_parser("verify-pack")
    _add_runtime_args(p)
    p.add_argument("--output", default=None)
    p.set_defaults(fn=cmd_verify_pack)

    p = sub.add_parser("train-stage1")
    _add_runtime_args(p)
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--max-epochs", type=int, default=FM.MAX_EPOCHS)
    p.add_argument("--max-train-days", type=int, default=0)
    p.add_argument("--device", default=None)
    p.add_argument("--allow-local", action="store_true")
    p.set_defaults(fn=cmd_train_stage1)

    p = sub.add_parser("dag")
    _add_runtime_args(p)
    p.add_argument("--years", default="2019-2026")
    p.add_argument("--seeds", default=None)
    p.add_argument("--max-parallel", type=int, default=2)
    p.add_argument("--device", default=None)
    p.add_argument(
        "--gpu-ids", default=None,
        help="逗号分隔的物理 GPU ID；每个子进程通过 CUDA_VISIBLE_DEVICES 独占一张卡",
    )
    p.set_defaults(fn=cmd_dag)

    p = sub.add_parser("verify")
    _add_runtime_args(p)
    p.add_argument("--years", default="2019-2026")
    p.add_argument("--seeds", default=None)
    p.add_argument("--allow-resume", action="store_true")
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("infer")
    _add_runtime_args(p)
    p.add_argument("--years", default="2020-2026")
    p.add_argument("--device", default=None)
    p.set_defaults(fn=cmd_infer)

    p = sub.add_parser("diagnostic-infer")
    _add_runtime_args(p)
    p.add_argument("--year", type=int, default=FIRST_MODEL_YEAR)
    p.add_argument(
        "--seeds", default=str(FM.SEEDS[0]),
        help="诊断固定为 S1=990203；不接受 S3/S5 或任意多 seed",
    )
    p.add_argument("--device", default=None)
    p.set_defaults(fn=cmd_diagnostic_infer)

    p = sub.add_parser("head-ablation-report")
    _add_runtime_args(p)
    p.add_argument("--output", default=None)
    p.set_defaults(fn=cmd_head_ablation_report)

    p = sub.add_parser("ablation-report")
    _add_runtime_args(p)
    p.add_argument("--output", default=None)
    p.set_defaults(fn=cmd_ablation_report)

    p = sub.add_parser("verify-serving")
    _add_runtime_args(p)
    p.add_argument("--years", default="2020-2026")
    p.add_argument("--seeds", default=None)
    p.set_defaults(fn=cmd_verify_serving)

    p = sub.add_parser("formal")
    _add_runtime_args(p)
    p.add_argument("--years", default="2020-2026")
    p.set_defaults(fn=cmd_formal)

    p = sub.add_parser("smoke")
    _add_runtime_args(p)
    p.add_argument("--year", type=int, default=None)
    p.add_argument("--max-symbols", type=int, default=300)
    p.add_argument("--max-epochs", type=int, default=2)
    p.add_argument("--max-train-days", type=int, default=60)
    p.add_argument("--device", default=None)
    p.set_defaults(fn=cmd_smoke)

    p = sub.add_parser("selftest")
    _add_runtime_args(p)
    p.set_defaults(fn=cmd_selftest)

    args = ap.parse_args()
    configure_runtime(
        args.path, args.round_name, args.head_ablation,
        label_variant=getattr(args, "label_variant", "baseline"),
    )
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
