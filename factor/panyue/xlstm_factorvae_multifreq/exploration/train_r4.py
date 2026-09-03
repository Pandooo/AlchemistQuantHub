#!/usr/bin/env python3
"""r4 Stage-1 训练器 — xLSTM 编码器 + 16α/16risk + joint_loss_r4 双 horizon.

设计来源: rounds/r4/R4_IMPROVEMENT_REPORT.md. 网络/损失/特征均 import 自 factor_r4.py.
对齐华源公共参数: lr 1e-4, grad_clip norm 15, 训练窗 9 年 + 验 1 年 + 上期热启, 早停 val_rankic.
标签: 连续双 horizon (alpha-MSE 用 fwd_ret10, R²重构+RankIC 用 fwd_ret20).
范围: 仅 Stage-1, daily/weekly/intraday; Stage-2 树模型由其他 agent 接入.
本地只许 smoke (--smoke); 正式训练上 Featurize 设 AQH_XLSTM_ALLOW_TRAINING=1.
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import random
import socket
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import torch

RESEARCH_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[4]
FACTOR_R4 = Path(__file__).resolve().parent / "factor_r4.py"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quant_core.data.adapter import MatrixAdapter  # noqa: E402

_spec = importlib.util.spec_from_file_location("factor_r4", FACTOR_R4)
FM = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(FM)

# ── 公共参数 (对齐原作者; CP-6/早停/窗 已定) ──────────────────────────────
LEARNING_RATE = 1e-4          # 原作者 train_abcm_daily.py:156
GRAD_CLIP_NORM = 15.0         # 原作者 :210
TRAIN_WINDOW_YEARS = 9        # 原作者 train_single_period:1986
MAX_EPOCHS = 200
EARLY_STOP_PATIENCE = 20
EARLY_STOP_MIN_EPOCHS = 10     # 2026-06-28: 早停前最少训练 epoch (防 best 锁死在近初始化, 尤其 noisy soft-RankIC 早停)
PREPROCESS_ANCHOR = pd.Timestamp(FM.PREPROCESS_ANCHOR)
SHORT, LONG = FM.SHORT_HORIZON, FM.LONG_HORIZON     # 10 / 20

# 数据集变体: variant -> (base, lookback_days, model_seq)。回看窗口消融 (用户 2026-06-23 / AB-2)。
#   daily/weekly 各出 30/60/90 步; weekly 步=5日块 (lookback_days = steps*5); intraday 固定 240步=30日*8。
#   窗口函数天然泛化: _aggregate_weekly_kline 按 nblk=lookback//5 自动给块数; daily model_seq=lookback。
#   模型 (Stage1ModelR4) seq-len 无关 (encoder 输出 pooled [N,d_model]), 各变体共用同架构, 仅输入步长不同。
DATASET_VARIANTS = {
    "daily":    ("daily", FM.SEQ_LEN_DAILY, FM.SEQ_LEN_DAILY),       # 30 步
    "daily_r1_rgru_astgnn_a5": ("daily", FM.SEQ_LEN_DAILY, FM.SEQ_LEN_DAILY),   # 多频率: daily 频率 + 定型 GRU+astgnn + 5α/5risk (向多频率融合第一步, 用户 2026-06-28)
    "daily60":  ("daily", 60, 60),
    "daily90":  ("daily", 90, 90),
    "weekly":   ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),   # 150日->30块
    "weekly60": ("weekly", 60 * FM.WEEKLY_BLOCK_DAYS, 60),          # 300日->60块
    "weekly90": ("weekly", 90 * FM.WEEKLY_BLOCK_DAYS, 90),          # 450日->90块
    "weekly_r0": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),  # 数据同weekly(30块); 目标函数 rankic=0 实验 (独立checkpoint命名空间), dag 传 --rankic-weight 0 --val-metric r2
    "weekly_r1": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),  # r0 基础上 + 所有前视 horizon 统一 20d (L_mse 短10->20); dag 传 --rankic-weight 0 --val-metric r2 --short-horizon 20
    "weekly_r1_xattn": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),   # #2: 现代多头成对 attention (4头+FFN); dag 传 --rankic-weight 0 --val-metric r2 --short-horizon 20
    "weekly_r1_xattn_slim": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),  # 消解: xattn 1头+去FFN (dropout不变, 测结构变化影响)
    "weekly_r1_astgnn": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),  # 消解: 华源 ABCM 原版单头非对称图 (稠密)
    "weekly_r1_master": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),  # 消解: MASTER 市场引导门控 + inter-stock (稠密)
    "weekly_r1_gatv2": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),   # 消解: GATv2 稠密动态注意力 (严格强于 ASTGNN, 全秩不压扁)
    "weekly_r1_fagcn": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),   # 消解: FAGCN 带符号高通门控 (治本: 高通把表征推开, 直接抗压扁)
    # --- base (xLSTM 编码器自身) 消解: 均用 linear risk 头(无截面混淆), 单因子改一个编码器旋钮, 按 G20 判 ---
    "weekly_r1_xl_pos": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),   # base: m 块加正弦位置编码 (治注意力顺序盲, 0 增参)
    "weekly_r1_xl_h2": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),    # base: n_heads 4->2 (粗粒度注意力)
    "weekly_r1_xl_d2": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),    # base: depth 4->2 block(m,s) (减容量/过平滑)
    "weekly_r1_xl_do2": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),   # base: encoder dropout 0.1->0.2 (适度正则)
    "weekly_r1_xl_gru": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),    # base 决定性: 编码器换 GRU(东方/v3同款2层64), 测 xLSTM<GRU?
    "weekly_r1_rgru_astgnn": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),   # 循环核心对照A: ResNet1D+双向GRU + astgnn risk (忠实ABCM)
    "weekly_r1_rxlstm_astgnn": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY), # 循环核心对照B: ResNet1D+xLSTM + astgnn risk (只换循环主干)
    # --- 风险因子数消解 (用户 2026-06-26): 定型 GRU+astgnn 架构不变, 只改 n_alpha=n_risk 对称头数, 测因子数对因子表现的影响 (基线=rgru_astgnn 16+16) ---
    "weekly_r1_rgru_astgnn_a5": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),   # 5α+5risk (共10因子, 极致压缩)
    "weekly_r1_rgru_astgnn_a6": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),   # 6α+6risk (干净代码因子数复测, 用户 2026-06-28)
    "weekly_r1_rgru_astgnn_a10": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),  # 10α+10risk (共20因子)
    "weekly_r1_rgru_astgnn_a24": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),  # 24α+24risk (共48因子)
    # --- 特征集实验 (用户 2026-06-27): 定型 GRU+astgnn 架构不变, 特征 6→9 维 (加流通换手率/盘前委比5D周均/开盘后半小时换手), 测 alpha 侧特征是否补 v3 gap ---
    "weekly_r1_rgru_astgnn_feat9": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),  # 9维特征 (d_in=9; 见 _featureset_for/DATASET_FEATURESET)
    "weekly_r1_rgru_astgnn_a6f9": ("weekly", FM.WEEKLY_LOOKBACK_DAYS, FM.SEQ_LEN_WEEKLY),  # ★ a6+feat9 真组合 (用户 2026-06-30): a6 头数(6α+6risk) + feat9 特征(9维) + 基线参数, 从头训
    # [退役] weekly_r1_hgraph / weekly_r1_isab: 低秩瓶颈+softmax平均 -> 压扁顶组(IC高但G20弱), 2026-06-25 删出候选池
    "intraday": ("intraday", FM.INTRADAY_DAYS, FM.SEQ_LEN_INTRADAY),     # 30日*8=240步
}

# 数据变体名 -> risk 头架构 (截面层只进 risk 路径). 变体名自动绑定架构, 防止 namespace↔arch 错配.
DATASET_RISK_HEAD = {
    "weekly_r1_xattn": "xattn",
    "weekly_r1_xattn_slim": "xattn_slim",
    "weekly_r1_astgnn": "astgnn",
    "weekly_r1_master": "master",
    "weekly_r1_gatv2": "gatv2",
    "weekly_r1_fagcn": "fagcn",
    "weekly_r1_rgru_astgnn": "astgnn",      # 循环核心对照: astgnn risk 头 held constant
    "weekly_r1_rxlstm_astgnn": "astgnn",
    "weekly_r1_rgru_astgnn_a5": "astgnn",   # 因子数消解: 架构 held constant = astgnn
    "weekly_r1_rgru_astgnn_a6": "astgnn",
    "weekly_r1_rgru_astgnn_a10": "astgnn",  # 因子数消解: 架构 held constant = astgnn
    "weekly_r1_rgru_astgnn_a24": "astgnn",
    "weekly_r1_rgru_astgnn_feat9": "astgnn",  # 特征集实验: 架构 held constant = astgnn
    "weekly_r1_rgru_astgnn_a6f9": "astgnn",   # a6+feat9 组合: astgnn risk (held constant, 同基线)
    "daily_r1_rgru_astgnn_a5": "astgnn",      # 多频率 daily: 架构 held constant = astgnn
}


def _risk_head_for(dataset: str, override: str | None = None) -> str:
    """解析数据变体对应的 risk 头架构; --risk-head 可显式覆盖, 否则按变体名映射, 默认 linear."""
    return override or DATASET_RISK_HEAD.get(dataset, "linear")


# base (xLSTM 编码器自身) 消解: 编码器配置覆盖, 缺省 {} = 当前基座 (不影响既有 astgnn/fagcn 等变体)
DATASET_ENCODER_CFG = {
    "weekly_r1_xl_pos": {"pos_enc": True},              # m 块加正弦位置编码 (治顺序盲)
    "weekly_r1_xl_h2": {"n_heads": 2},                  # n_heads 4->2
    "weekly_r1_xl_d2": {"block_pattern": ("m", "s")},   # depth 4->2
    "weekly_r1_xl_do2": {"dropout": 0.2},               # encoder dropout 0.1->0.2
    "weekly_r1_xl_gru": {"encoder_type": "gru"},        # 编码器换 GRU (决定性测试 xLSTM<GRU)
    "weekly_r1_rgru_astgnn": {"encoder_type": "gru"},            # ResNet1D+双向GRU (循环核心对照A)
    "weekly_r1_rxlstm_astgnn": {"encoder_type": "resnet_xlstm"}, # ResNet1D+xLSTM (循环核心对照B)
    "weekly_r1_rgru_astgnn_a5": {"encoder_type": "gru"},         # 因子数消解: GRU 主干不变
    "weekly_r1_rgru_astgnn_a6": {"encoder_type": "gru"},
    "weekly_r1_rgru_astgnn_a10": {"encoder_type": "gru"},        # 因子数消解: GRU 主干不变
    "weekly_r1_rgru_astgnn_a24": {"encoder_type": "gru"},
    "weekly_r1_rgru_astgnn_feat9": {"encoder_type": "gru", "d_in": 9},  # 特征集实验: GRU 主干 + d_in 6→9 (3 新特征)
    "weekly_r1_rgru_astgnn_a6f9": {"encoder_type": "gru", "d_in": 9},   # a6+feat9 组合: GRU 主干 + feat9 的 d_in=9
    "daily_r1_rgru_astgnn_a5": {"encoder_type": "gru"},                 # 多频率 daily: GRU 主干 (6维特征 d_in 默认)
}

# 风险因子数消解: variant -> (n_alpha, n_risk) 对称头数覆盖; 缺省 = 模型 default (16,16)
DATASET_NHEAD = {
    "weekly_r1_rgru_astgnn_a5": (5, 5),
    "weekly_r1_rgru_astgnn_a6": (6, 6),
    "weekly_r1_rgru_astgnn_a6f9": (6, 6),    # a6+feat9 组合: 沿用 a6 的 6α+6risk 头数
    "weekly_r1_rgru_astgnn_a10": (10, 10),
    "weekly_r1_rgru_astgnn_a24": (24, 24),
    "daily_r1_rgru_astgnn_a5": (5, 5),       # 多频率 daily: 5α/5risk (沿用 weekly a5 最优头数)
}

# 特征集实验: variant -> featureset 标识 (缺省 feat6 = 现 6 维纯量价, 零行为变化).
#   feat9 = 6 维 + 流通换手率 + 盘前委比(5D周均) + 开盘后半小时换手 (见 SPEC §1 特征集实验 / _build_raw_and_labels).
DATASET_FEATURESET = {
    "weekly_r1_rgru_astgnn_feat9": "feat9",
    "weekly_r1_rgru_astgnn_a6f9": "feat9",   # a6+feat9 组合: 用 feat9 的 9 维特征集
}
# feat9 额外上游 matrix (仅 feat9 加载, 6 维变体不动)
FEAT9_EXTRA_FIELDS = (FM.CIRCULATION_A, FM.WEIBI, FM.VOL30)


def _featureset_for(dataset: str) -> str:
    return DATASET_FEATURESET.get(dataset, "feat6")


def _losscfg_for(dataset: str) -> dict:
    """变体绑定的训练口径 (rankic_weight/val_metric/short_horizon), 与 risk_head/encoder/nhead 同构绑定到变体名,
    **杜绝 launcher (fleet 丢 flag / dag 全局 flag) 导致的口径漂移** (2026-06-28 审计 critical bug 修复)。
    所有 *_r1* = 定型口径 rankic_weight0 / val_r2 / short=long=20; weekly_r0 = 0/r2/short=10; 其余 ({}) 回退 CLI args。
    返回的键覆盖 CLI (变体绑定权威, CLI 仅对未绑定变体生效)。"""
    if "_r1" in dataset:        # weekly_r1 / weekly_r1_* / daily_r1_*
        return {"rankic_weight": 0.0, "val_metric": "r2", "short_horizon": LONG}
    if dataset == "weekly_r0":
        return {"rankic_weight": 0.0, "val_metric": "r2", "short_horizon": SHORT}
    return {}


def _encoder_cfg_for(dataset: str) -> dict:
    """base/因子数消解变体的模型 __init__ 覆盖 (编码器配置 + n_alpha/n_risk); 非消解变体返回 {} (零行为变化)."""
    cfg = dict(DATASET_ENCODER_CFG.get(dataset, {}))
    na_nr = DATASET_NHEAD.get(dataset)
    if na_nr is not None:
        cfg["n_alpha"], cfg["n_risk"] = na_nr      # 经 **encoder_cfg 传入 Stage1ModelR4(n_alpha=,n_risk=)
    return cfg


def _base_of(dataset: str) -> str:
    return DATASET_VARIANTS[dataset][0]


# 这里是按“交易日”回看窗口；intraday 会在 _window_norm 中展开为 30*8=240 个模型时间步。
LOOKBACK_DAYS = {k: v[1] for k, v in DATASET_VARIANTS.items()}
MODEL_SEQ = {k: v[2] for k, v in DATASET_VARIANTS.items()}

PRICE_FIELDS = [FM.OPEN, FM.HIGH, FM.LOW, FM.CLOSE, FM.VWAP]      # 5 复权价
BASE_FIELDS = [FM.CLOSE, FM.ADJ, FM.UNIVERSE, FM.ST_FLAG, FM.SUSPENDED, FM.LISTED_DATE,
               FM.OPEN, FM.HIGH, FM.LOW, FM.VWAP, FM.AMOUNT, FM.MARKET_CAP]
INTRADAY_PRICE_NAMES = ("open", "high", "low", "close", "avgprice")


@dataclass
class Pack:
    dataset: str
    dates: pd.DatetimeIndex
    symbols: list[str]
    raw: np.ndarray            # [n_dates, n_sym, 6|9] 原始 (adj OHLCV+vwap+turnover; feat9 再+流通换手率/委比/开盘后半小时换手), 未÷close未scale
    ret_short: np.ndarray      # [n_dates, n_sym]  连续 fwd_ret10
    ret_long: np.ndarray       # [n_dates, n_sym]  连续 fwd_ret20
    tradeable: np.ndarray      # [n_dates, n_sym]  bool
    scaler: dict


def _round_dir(round_name: str) -> Path:
    return RESEARCH_DIR / "rounds" / round_name


def _log(round_name: str, msg: str) -> None:
    line = f"[XLSTM-R4] {time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    p = _round_dir(round_name) / "logs" / "train_r4.log"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _load_matrices(end: str | None = None, *, extra_fields: list[str] | tuple[str, ...] = ()) -> dict[str, pd.DataFrame]:
    adapter = MatrixAdapter(matrix_root=ROOT / ".data" / "matrix")
    out: dict[str, pd.DataFrame] = {}
    for field in sorted(set(BASE_FIELDS) | set(extra_fields)):
        # listed_date 是单行静态快照 (PIT 安全: IPO 日是历史事实), 不随 end 切片,
        # 否则 end < 快照日期会切空 -> 下游 .iloc[-1] 越界.
        field_end = None if field == FM.LISTED_DATE else end
        df = adapter.get_matrix(field, start="2005-01-01", end=field_end, warn_stale=False)
        if not isinstance(df.index, pd.DatetimeIndex):
            df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")
        out[field] = df.sort_index()
    return out


def _common_symbols(frames: list[pd.DataFrame]) -> list[str]:
    syms: set[str] | None = None
    for f in frames:
        cols = set(str(c) for c in f.columns)
        syms = cols if syms is None else syms & cols
    return sorted(syms or [])


def _seasoning_ok_mask(calendar: pd.DatetimeIndex, symbols: list[str], listed: pd.Series) -> np.ndarray:
    """v3 票池上市资格 mask [n_dates, n_sym] (2026-06-28 #5): all_market&~ST&~停牌 之外的上市年限筛 —
    非科创满 SEASON_NONKC_DAYS(365); 科创(688) 年份<KC_SEASON_SWITCH_YEAR 满 730 else 365。"""
    listed_ord = listed.to_numpy(dtype="datetime64[D]").astype("int64")
    date_ord = calendar.to_numpy(dtype="datetime64[D]").astype("int64")
    age = date_ord[:, None] - listed_ord[None, :]                              # [n_dates, n_sym]
    is_kc = np.array([str(s).startswith("688") for s in symbols])             # [n_sym]
    years = np.asarray(calendar.year)
    kc_need = np.where(years < FM.KC_SEASON_SWITCH_YEAR, FM.SEASON_KC_DAYS_BEFORE, FM.SEASON_NONKC_DAYS)  # [n_dates]
    need = np.where(is_kc[None, :], kc_need[:, None], FM.SEASON_NONKC_DAYS)   # [n_dates, n_sym]
    return (age >= need) & listed.notna().to_numpy()[None, :]


def _build_raw_and_labels(data: dict[str, pd.DataFrame], featureset: str = "feat6") -> tuple[pd.DatetimeIndex, list[str], np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    symbols = _common_symbols([data[FM.CLOSE], data[FM.OPEN], data[FM.HIGH], data[FM.LOW],
                               data[FM.VWAP], data[FM.AMOUNT], data[FM.MARKET_CAP], data[FM.UNIVERSE]])
    calendar = pd.DatetimeIndex(data[FM.CLOSE].index)

    def _adj(field):
        return (data[field] * data[FM.ADJ]).reindex(index=calendar, columns=symbols).to_numpy(np.float32)

    adj_open, adj_high, adj_low = _adj(FM.OPEN), _adj(FM.HIGH), _adj(FM.LOW)
    adj_close, adj_vwap = _adj(FM.CLOSE), _adj(FM.VWAP)
    amount = data[FM.AMOUNT].reindex(index=calendar, columns=symbols).to_numpy(np.float32)
    mktcap = data[FM.MARKET_CAP].reindex(index=calendar, columns=symbols).to_numpy(np.float32)
    with np.errstate(divide="ignore", invalid="ignore"):
        turnover = amount / np.where(mktcap > 0, mktcap, np.nan)
    feats = [adj_open, adj_high, adj_low, adj_close, adj_vwap, turnover]
    if featureset == "feat9":     # 特征集实验 (2026-06-27): + 流通换手率/盘前委比(块内5D周均)/开盘后半小时换手
        close_unadj = data[FM.CLOSE].reindex(index=calendar, columns=symbols).to_numpy(np.float32)   # 流通市值用未复权价
        circ = data[FM.CIRCULATION_A].reindex(index=calendar, columns=symbols).to_numpy(np.float32)
        weibi = data[FM.WEIBI].reindex(index=calendar, columns=symbols).to_numpy(np.float32)
        vol30 = data[FM.VOL30].reindex(index=calendar, columns=symbols).to_numpy(np.float32)
        with np.errstate(divide="ignore", invalid="ignore"):
            free_mktcap = circ * close_unadj
            free_turnover = amount / np.where(free_mktcap > 0, free_mktcap, np.nan)   # 流通换手率 = amount/流通市值
            vol30_turn = vol30 / np.where(circ > 0, circ, np.nan)                     # 开盘后半小时换手 = vol30/流通A股
        # 委比 pre-2015 NaN -> _fit_scaler 跳 NaN (拟合 2015+), _apply_scaler nan_to_num 填中性0 (P13(a) 新特征晚启标准处理)
        feats += [free_turnover, weibi, vol30_turn]
    raw = np.stack(feats, axis=-1).astype(np.float32)

    # 连续双 horizon 标签: 入场 T+1, 短=10 日(T+11), 长=20 日(T+21)
    close_df = pd.DataFrame(adj_close, index=calendar, columns=symbols)
    with np.errstate(divide="ignore", invalid="ignore"):
        ret_short = (close_df.shift(-(SHORT + 1)) / close_df.shift(-1) - 1.0).to_numpy(np.float32)
        ret_long = (close_df.shift(-(LONG + 1)) / close_df.shift(-1) - 1.0).to_numpy(np.float32)

    universe = data[FM.UNIVERSE].reindex(index=calendar, columns=symbols).fillna(0).to_numpy() > 0.5
    st = data[FM.ST_FLAG].reindex(index=calendar, columns=symbols).fillna(0).to_numpy() > 0.5
    susp = data[FM.SUSPENDED].reindex(index=calendar, columns=symbols).fillna(0).to_numpy() > 0.5
    listed = pd.to_datetime(data[FM.LISTED_DATE].reindex(columns=symbols).ffill().bfill().iloc[-1], errors="coerce")
    listed_ok = _seasoning_ok_mask(calendar, symbols, listed)   # v3 票池上市资格 (时变科创规则, 替原 >=60d; #5 universe 修复)
    close_ok = np.isfinite(adj_close)
    tradeable = universe & (~st) & (~susp) & listed_ok & close_ok
    return calendar, symbols, raw, ret_short, ret_long, tradeable


def _build_intraday_raw_and_labels(
    data: dict[str, pd.DataFrame],
) -> tuple[pd.DatetimeIndex, list[str], np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """30 日 x 8 根 30m K -> 240 步 x 6 维。

    价格字段按 matrix md 约束除以当日前一日 raw close；amount 除以当日 market_cap 得到 slot turnover。
    标签与可交易过滤仍复用日频 close/adj/universe/ST/suspended/listed_date。
    """
    required = [data[FM.CLOSE], data[FM.MARKET_CAP], data[FM.UNIVERSE]]
    required += [data[f"{FM.INTRADAY_R4_PREFIX}{name}_slot0"] for name in INTRADAY_PRICE_NAMES]
    symbols = _common_symbols(required)
    calendar = pd.DatetimeIndex(data[FM.CLOSE].index)
    n_dates, n_sym = len(calendar), len(symbols)

    raw_close = data[FM.CLOSE].reindex(index=calendar, columns=symbols).astype("float32")
    prev_close = raw_close.shift(1).to_numpy(np.float32)
    prev_close = np.where(prev_close > 0, prev_close, np.nan)
    mktcap = data[FM.MARKET_CAP].reindex(index=calendar, columns=symbols).to_numpy(np.float32)
    mktcap = np.where(mktcap > 0, mktcap, np.nan)

    raw = np.full((n_dates, n_sym, FM.INTRADAY_BARS_PER_DAY, FM.D_IN), np.nan, dtype=np.float32)
    for slot in range(FM.INTRADAY_BARS_PER_DAY):
        for j, name in enumerate(INTRADAY_PRICE_NAMES):
            field = f"{FM.INTRADAY_R4_PREFIX}{name}_slot{slot}"
            arr = data[field].reindex(index=calendar, columns=symbols).to_numpy(np.float32)
            with np.errstate(divide="ignore", invalid="ignore"):
                raw[:, :, slot, j] = arr / prev_close
        amount_field = f"{FM.INTRADAY_R4_PREFIX}amount_slot{slot}"
        amount = data[amount_field].reindex(index=calendar, columns=symbols).to_numpy(np.float32)
        with np.errstate(divide="ignore", invalid="ignore"):
            raw[:, :, slot, 5] = amount / mktcap

    adj_close = (data[FM.CLOSE] * data[FM.ADJ]).reindex(index=calendar, columns=symbols).to_numpy(np.float32)
    close_df = pd.DataFrame(adj_close, index=calendar, columns=symbols)
    with np.errstate(divide="ignore", invalid="ignore"):
        ret_short = (close_df.shift(-(SHORT + 1)) / close_df.shift(-1) - 1.0).to_numpy(np.float32)
        ret_long = (close_df.shift(-(LONG + 1)) / close_df.shift(-1) - 1.0).to_numpy(np.float32)

    universe = data[FM.UNIVERSE].reindex(index=calendar, columns=symbols).fillna(0).to_numpy() > 0.5
    st = data[FM.ST_FLAG].reindex(index=calendar, columns=symbols).fillna(0).to_numpy() > 0.5
    susp = data[FM.SUSPENDED].reindex(index=calendar, columns=symbols).fillna(0).to_numpy() > 0.5
    listed = pd.to_datetime(data[FM.LISTED_DATE].reindex(columns=symbols).ffill().bfill().iloc[-1], errors="coerce")
    listed_ok = _seasoning_ok_mask(calendar, symbols, listed)   # v3 票池上市资格 (时变科创规则, 替原 >=60d; #5 universe 修复)
    close_ok = np.isfinite(adj_close)
    tradeable = universe & (~st) & (~susp) & listed_ok & close_ok
    return calendar, symbols, raw, ret_short, ret_long, tradeable


def _blockwise_nansum_keepnan(slab: np.ndarray) -> np.ndarray:
    """对 5 日块求和但保留全 NaN 块为 NaN.

    np.nansum 把全 NaN 切片塌缩成 0.0 — 对换手率而言会给"整块停牌/上市前"伪造一个
    phantom-0 成交, 污染 _fit_scaler 的量纲统计 (median 被拖到 0, lower bound 出现负值).
    用全 NaN 掩码把这些块还原成 NaN, 让 scaler 只在真实成交上拟合.
    slab: [nblk, WEEKLY_BLOCK_DAYS, n_sym] -> [nblk, n_sym].
    """
    summed = np.nansum(slab, axis=1)
    summed[np.isnan(slab).all(axis=1)] = np.nan
    return summed


def _aggregate_weekly_kline(win: np.ndarray) -> np.ndarray:
    """[150, n_sym, 6] -> [30, n_sym, 6]: 30 根非重叠 5 日周K.

    open=块首日开 / high=块内最高 / low=块内最低 / close=块末日收 / avgprice=5日VWAP均值 / turnover=5日和.
    (原作者 weekly_steps=5 reshape; 东方'每5日一张图片'30张覆盖150日.)
    换手类 (turnover/流通换手/开盘后半小时换手) 走 _blockwise_nansum_keepnan, 全 NaN 块保持 NaN (非 0).
    """
    nblk = win.shape[0] // FM.WEEKLY_BLOCK_DAYS                # 30
    b = win[:nblk * FM.WEEKLY_BLOCK_DAYS].reshape(nblk, FM.WEEKLY_BLOCK_DAYS, win.shape[1], win.shape[2])
    out = np.empty((nblk, win.shape[1], win.shape[2]), dtype=np.float32)
    with np.errstate(divide="ignore", invalid="ignore"):
        out[:, :, 0] = b[:, 0, :, 0]                           # open 块首
        out[:, :, 1] = np.nanmax(b[:, :, :, 1], axis=1)        # high 块高
        out[:, :, 2] = np.nanmin(b[:, :, :, 2], axis=1)        # low 块低
        out[:, :, 3] = b[:, -1, :, 3]                          # close 块末
        out[:, :, 4] = np.nanmean(b[:, :, :, 4], axis=1)       # avgprice 5日vwap均值
        out[:, :, 5] = _blockwise_nansum_keepnan(b[:, :, :, 5])  # turnover 5日和 (全 NaN 块→NaN)
        if win.shape[2] >= 9:                                  # feat9 三新特征块内聚合
            out[:, :, 6] = _blockwise_nansum_keepnan(b[:, :, :, 6])  # 流通换手率 5日和 (全 NaN 块→NaN)
            out[:, :, 7] = np.nanmean(b[:, :, :, 7], axis=1)   # 盘前委比 5日周均值 (用户口径: 周均值=5D)
            out[:, :, 8] = _blockwise_nansum_keepnan(b[:, :, :, 8])  # 开盘后半小时换手 5日和 (全 NaN 块→NaN)
    return out


def _window_norm(raw: np.ndarray, seq_idx: np.ndarray, *, weekly_agg: bool = False) -> np.ndarray:
    """返回 [n_sym, model_seq, 6]。

    daily: raw[30,n_sym,6] -> 5 价 ÷ 末日 adj_close(col3), turnover 原样 (30 步).
    weekly: raw[150,n_sym,6] -> 聚合 30 根 5日周K -> 5 价 ÷ 末日close (30 步, 修正自此前 150 个日步).
    intraday: raw[days,n_sym,8,6] 已按前日 close/市值消量纲，只做 days*8 展开 (240 步).
    """
    win = raw[seq_idx]
    if raw.ndim == 4:
        out = np.transpose(win, (1, 0, 2, 3)).reshape(win.shape[1], -1, win.shape[-1])
        return np.ascontiguousarray(out, dtype=np.float32)
    if weekly_agg:
        win = _aggregate_weekly_kline(win)            # [150,n_sym,6] -> [30,n_sym,6]
    last_close = win[-1, :, 3]                        # [n_sym] 窗口末日复权收盘
    out = win.copy()
    with np.errstate(divide="ignore", invalid="ignore"):
        out[:, :, 0:5] = win[:, :, 0:5] / last_close[None, :, None]
    return np.ascontiguousarray(np.transpose(out, (1, 0, 2)), dtype=np.float32)


def _fit_scaler(pack_raw: np.ndarray, dates: pd.DatetimeIndex, seq_len: int, *, sample_every: int = 5,
                weekly_agg: bool = False) -> dict:
    """在 ≤2016 的窗口归一化特征上拟合 **per-(时间步,特征)** median±MAD_K*MAD (2026-06-28 改 per-feature→per-position, 对齐 ABCM stats.py 逐位置归一化; 稳健 median/MAD)。返回 median/scale/lower/upper 形状 (model_seq, n_feat)。"""
    anchor_idx = [i for i in range(seq_len - 1, len(dates)) if dates[i] <= PREPROCESS_ANCHOR]
    anchor_idx = anchor_idx[::sample_every] or [seq_len - 1]
    buckets: list[np.ndarray] = []
    for i in anchor_idx:
        seq = np.arange(i - seq_len + 1, i + 1)
        x = _window_norm(pack_raw, seq, weekly_agg=weekly_agg)   # [n_sym, model_seq, n_feat]
        if pack_raw.ndim == 4 and x.shape[0] > 1200:
            # intraday 单窗口约 5500*240 行；抽样足以估计分布，避免 scaler 拟合占用数十 GB 内存。
            take = np.linspace(0, x.shape[0] - 1, 1200, dtype=np.int64)
            x = x[take]
        buckets.append(x)                                        # 保留 [n_sym, model_seq, n_feat] (不摊平时间维)
    flat = np.concatenate(buckets, axis=0)           # [total_sym, model_seq, n_feat]
    seq_n, n_feat = flat.shape[1], flat.shape[2]
    median = np.zeros((seq_n, n_feat), np.float32); scale = np.ones((seq_n, n_feat), np.float32)
    lower = np.zeros((seq_n, n_feat), np.float32); upper = np.zeros((seq_n, n_feat), np.float32)
    for s in range(seq_n):
        for j in range(n_feat):
            v = flat[:, s, j]; v = v[np.isfinite(v)]
            if v.size == 0:
                med, mad = 0.0, 1.0
            else:
                med = float(np.median(v)); mad = float(np.median(np.abs(v - med)))
                if not np.isfinite(mad) or mad <= 1e-8:
                    std = float(np.std(v)); mad = std / 1.4826 if std > 1e-8 else 1.0
            median[s, j] = med; scale[s, j] = max(1.4826 * mad, 1e-6)
            lower[s, j] = med - FM.MAD_K * mad; upper[s, j] = med + FM.MAD_K * mad
    return {"median": median.tolist(), "scale": scale.tolist(), "lower": lower.tolist(), "upper": upper.tolist()}


def _build_pack_uncached(dataset: str, end, short_horizon: int, seq_len: int, base: str,
                         featureset: str = "feat6") -> Pack:
    if base == "intraday":
        data = _load_matrices(end=end, extra_fields=FM.INTRADAY_R4_FIELDS)
        calendar, symbols, raw, ret_s, ret_l, tradeable = _build_intraday_raw_and_labels(data)
    else:
        extra = FEAT9_EXTRA_FIELDS if featureset == "feat9" else ()   # feat9 额外加载 circulation_a/weibi/vol30
        data = _load_matrices(end=end, extra_fields=extra)
        calendar, symbols, raw, ret_s, ret_l, tradeable = _build_raw_and_labels(data, featureset=featureset)
    if short_horizon == LONG:
        ret_s = ret_l                      # 短=长=20d: L_mse 与 L_r2/RankIC 同 horizon (weekly_r1: 所有前视参数统一20d)
    elif short_horizon != SHORT:
        raise ValueError(f"short_horizon 仅支持 {SHORT}(默认双horizon) 或 {LONG}(统一长horizon), 收到 {short_horizon}")
    scaler = _fit_scaler(raw, calendar, seq_len, weekly_agg=(base == "weekly"))
    return Pack(dataset, calendar, symbols, raw, ret_s, ret_l, tradeable, scaler)


def _pack_cache_path(base: str, seq_len: int, short_horizon: int, end, featureset: str = "feat6") -> Path:
    """pack 共享缓存路径 (NFS). key=(base,seq,short,end,featureset): 所有 (年,seed) 进程的 pack 对此 key 完全相同.
    feat6 保持旧文件名 (不动既有 6 维缓存); feat9 独立 key (9 列 raw 不能撞 6 列缓存)."""
    fs = "" if featureset == "feat6" else f"_{featureset}"
    return ROOT / ".data" / "cache" / "xlstm_r4_packs" / f"pack_{base}_lb{seq_len}_sh{short_horizon}_{end or 'full'}{fs}.pt"


def build_pack(dataset: str, *, end: str | None = None, short_horizon: int = SHORT) -> Pack:
    """带共享缓存: pack 对 (base,seq,short,end) 相同, 跨所有 (年,seed) 进程 ->
    构建一次落 NFS 缓存, 其余进程直接 load, 消除每进程 ~2min build_pack(load matrix+fit scaler) CPU/IO 尖峰.
    注: matrix 更新后需手工清 .data/cache/xlstm_r4_packs/ (无自动失效)."""
    seq_len = LOOKBACK_DAYS[dataset]
    base = _base_of(dataset)
    featureset = _featureset_for(dataset)
    cache_p = _pack_cache_path(base, seq_len, short_horizon, end, featureset)

    def _load():
        if not cache_p.exists():
            return None
        try:
            pk = torch.load(cache_p, map_location="cpu", weights_only=False)
            pk.dataset = dataset            # 用调用方变体名 (base 相同, 下游只看 base)
            return pk
        except Exception:
            return None

    pk = _load()
    if pk is not None:
        return pk
    cache_p.parent.mkdir(parents=True, exist_ok=True)
    lock = cache_p.with_suffix(".building")
    for _ in range(2):                      # 最多两轮 (第2轮处理陈旧锁)
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode()); os.close(fd)
        except FileExistsError:
            for _ in range(150):            # 等 builder 出缓存 (~5min)
                time.sleep(2)
                pk = _load()
                if pk is not None:
                    return pk
            try: os.unlink(lock)            # 超时 -> 删陈旧锁重试
            except OSError: pass
            continue
        try:
            pk = _build_pack_uncached(dataset, end, short_horizon, seq_len, base, featureset)
            tmp = cache_p.with_suffix(".tmp")
            torch.save(pk, tmp); os.replace(tmp, cache_p)   # 原子写
            return pk
        finally:
            try: os.unlink(lock)
            except OSError: pass
    return _build_pack_uncached(dataset, end, short_horizon, seq_len, base, featureset)   # 兜底


def _window_indices(pack: Pack, model_year: int, seq_len: int) -> tuple[list[int], list[int]]:
    """9 年训 + 1 年验; 标签结束日(长 horizon T+21) <= 上年末, 防前视."""
    train_asof = pd.Timestamp(f"{model_year - 1}-12-31")
    years = np.asarray(pack.dates.year)
    valid = []
    for idx in range(len(pack.dates)):
        if idx - seq_len + 1 < 0:
            continue
        label_end = idx + LONG + 1
        if label_end >= len(pack.dates) or pack.dates[label_end] > train_asof:
            continue
        valid.append(idx)
    train = [i for i in valid if (model_year - TRAIN_WINDOW_YEARS - 1) <= years[i] <= model_year - 2]
    val = [i for i in valid if years[i] == model_year - 1]
    return train, val


def _batch(pack: Pack, idx: int, seq_len: int, *, rng, max_symbols: int = 0):
    seq = np.arange(idx - seq_len + 1, idx + 1)
    valid = pack.tradeable[idx] & np.isfinite(pack.ret_short[idx]) & np.isfinite(pack.ret_long[idx])
    if not valid.any():
        return None
    sym_idx = np.flatnonzero(valid)
    if max_symbols and len(sym_idx) > max_symbols:
        sym_idx = rng.choice(sym_idx, size=max_symbols, replace=False)
    x = _window_norm(pack.raw, seq, weekly_agg=(_base_of(pack.dataset) == "weekly"))[sym_idx]   # [n, model_seq, 6]
    x = FM._apply_scaler(x, pack.scaler)
    rs = pack.ret_short[idx, sym_idx].astype(np.float32)
    rl = pack.ret_long[idx, sym_idx].astype(np.float32)
    return x.astype(np.float32), rs, rl


# ============================================================================
# GPU 窗口化快路径 (用户 2026-06-25): raw 常驻 GPU, 周K聚合/归一化/scaler 全 torch 算子在 GPU 做,
#   消除 per-step CPU 窗口构建 + host→device 传输 (修复 GPU/CPU 交替空转, ~1.4-1.5x).
#   数值镜像 numpy 路径 (float32 epsilon <1e-5, 不影响架构消解结论). intraday(4D) 仍走 numpy _batch.
# ============================================================================
def _aggregate_weekly_kline_t(win: torch.Tensor) -> torch.Tensor:
    """[150,n,6]->[30,n,6] torch 版, 镜像 _aggregate_weekly_kline (open块首/high块高/low块低/close块末/avg均值/turnover和)."""
    nblk = win.shape[0] // FM.WEEKLY_BLOCK_DAYS
    b = win[:nblk * FM.WEEKLY_BLOCK_DAYS].reshape(nblk, FM.WEEKLY_BLOCK_DAYS, win.shape[1], win.shape[2])
    ninf = torch.tensor(float("-inf"), device=win.device)
    pinf = torch.tensor(float("inf"), device=win.device)
    nan = torch.tensor(float("nan"), device=win.device)
    # BUGFIX(2026-06-28): (a) torch.full(nan) 替 torch.empty 防未写通道为未初始化垃圾;
    # (b) 补 feat9 第6/7/8通道 (此前只写0-5 → feat9训练吃垃圾, 实验作废);
    # (c) 全NaN块 high/low 返回 NaN (镜像 numpy nanmax/nanmin), 修 train(±inf→clamp极值)/serve(NaN→0) skew.
    out = torch.full((nblk, win.shape[1], win.shape[2]), float("nan"), dtype=torch.float32, device=win.device)
    allnan_h = torch.isnan(b[:, :, :, 1]).all(dim=1)
    allnan_l = torch.isnan(b[:, :, :, 2]).all(dim=1)
    out[:, :, 0] = b[:, 0, :, 0]
    out[:, :, 1] = torch.where(allnan_h, nan, torch.where(torch.isnan(b[:, :, :, 1]), ninf, b[:, :, :, 1]).amax(dim=1))
    out[:, :, 2] = torch.where(allnan_l, nan, torch.where(torch.isnan(b[:, :, :, 2]), pinf, b[:, :, :, 2]).amin(dim=1))
    out[:, :, 3] = b[:, -1, :, 3]
    out[:, :, 4] = torch.nanmean(b[:, :, :, 4], dim=1)
    # (d) 换手类 sum 全 NaN 块保持 NaN (镜像 numpy _blockwise_nansum_keepnan): nansum 否则塌成 0.0 →
    #     phantom 成交; numpy 拟 scaler 已剔 NaN (median>0), GPU 批不修则 0.0 被标准化成负值, train/scaler skew.
    out[:, :, 5] = torch.where(torch.isnan(b[:, :, :, 5]).all(dim=1), nan, torch.nansum(b[:, :, :, 5], dim=1))
    if win.shape[2] >= 9:                                  # feat9: 流通换手率(sum)/盘前委比(mean=周均)/开盘后半小时换手(sum)
        out[:, :, 6] = torch.where(torch.isnan(b[:, :, :, 6]).all(dim=1), nan, torch.nansum(b[:, :, :, 6], dim=1))
        out[:, :, 7] = torch.nanmean(b[:, :, :, 7], dim=1)
        out[:, :, 8] = torch.where(torch.isnan(b[:, :, :, 8]).all(dim=1), nan, torch.nansum(b[:, :, :, 8], dim=1))
    return out


class _GpuPack:
    """pack 的 GPU 常驻副本 (raw[n日,n股,6] + 双horizon标签 + tradeable + scaler 张量)."""

    def __init__(self, pack: Pack, device: torch.device):
        self.device = device
        self.weekly_agg = (_base_of(pack.dataset) == "weekly")
        self.raw = torch.from_numpy(np.ascontiguousarray(pack.raw, dtype=np.float32)).to(device)
        self.ret_short = torch.from_numpy(np.ascontiguousarray(pack.ret_short, dtype=np.float32)).to(device)
        self.ret_long = torch.from_numpy(np.ascontiguousarray(pack.ret_long, dtype=np.float32)).to(device)
        self.tradeable = torch.from_numpy(pack.tradeable.astype(bool)).to(device)
        sc = pack.scaler or {}
        if sc:
            med = np.asarray(sc["median"], np.float32); scl = np.asarray(sc["scale"], np.float32)
            lo = np.asarray(sc.get("lower", med - FM.MAD_K * scl), np.float32)
            hi = np.asarray(sc.get("upper", med + FM.MAD_K * scl), np.float32)
            sclt = torch.from_numpy(scl).to(device)
            sclt = torch.where(sclt.abs() < 1e-6, torch.ones_like(sclt), sclt)
            self.scaler = (torch.from_numpy(med).to(device), sclt,
                           torch.from_numpy(lo).to(device), torch.from_numpy(hi).to(device))
        else:
            self.scaler = None


def _batch_gpu(gp: _GpuPack, idx: int, seq_len: int, *, gen=None, max_symbols: int = 0):
    """GPU 版 _batch -> (x[n,model_seq,6], rs[n], rl[n]) 全在 GPU; 先切日期+股票再聚合, 避免算无效股."""
    valid = gp.tradeable[idx] & torch.isfinite(gp.ret_short[idx]) & torch.isfinite(gp.ret_long[idx])
    sym_idx = torch.nonzero(valid, as_tuple=False).squeeze(-1)
    if sym_idx.numel() == 0:
        return None
    if max_symbols and sym_idx.numel() > max_symbols:
        sym_idx = sym_idx[torch.randperm(sym_idx.numel(), device=gp.device, generator=gen)[:max_symbols]]
    win = gp.raw[idx - seq_len + 1: idx + 1][:, sym_idx, :]      # [seq, n, 6]
    if gp.weekly_agg:
        win = _aggregate_weekly_kline_t(win)                    # [30, n, 6]
    last_close = win[-1, :, 3]
    out = win.clone()
    out[:, :, 0:5] = win[:, :, 0:5] / last_close[None, :, None]
    x = out.permute(1, 0, 2).contiguous()                       # [n, model_seq, 6]
    if gp.scaler is not None:
        med, scl, lo, hi = gp.scaler                            # per-position (model_seq, n_feat); unsqueeze(0) 广播到 n 股
        x = torch.clamp(x, lo.unsqueeze(0), hi.unsqueeze(0))
        x = (x - med.unsqueeze(0)) / scl.unsqueeze(0)
        x = torch.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
    return x, gp.ret_short[idx, sym_idx], gp.ret_long[idx, sym_idx]


def _evaluate_val(model, pack: Pack, idxs: list[int], seq_len: int, device, *, max_symbols: int = 0,
                  val_metric: str = "rankic", gpack: "_GpuPack | None" = None) -> float:
    """早停指标 = 验证集各日均值. val_metric: 'rankic'(默认, alpha_mean 对 fwd_ret20 截面 RankIC)
    或 'r2'([1,alpha_mean,16risk] OLS 重构 R² 质量, rankic_weight=0 实验分支用). 均越高越好."""
    model.eval()
    amp = (device.type == "cuda")   # bf16 AMP 全数据集 (用户 2026-06-25; 损失 R²/corr 仍 fp32)
    rng = np.random.default_rng(12345)
    prefilt = gpack is not None
    vsum = torch.zeros((), device=device); vcnt = torch.zeros((), device=device)
    with torch.no_grad():
        for idx in idxs:
            if prefilt:
                b = _batch_gpu(gpack, idx, seq_len, max_symbols=max_symbols)
                if b is None:
                    continue
                xt, _rs, rl_t = b                                  # 全在 GPU
            else:
                b = _batch(pack, idx, seq_len, rng=rng, max_symbols=max_symbols)
                if b is None:
                    continue
                x, _rs, rl = b
                xt = torch.from_numpy(x).to(device); rl_t = torch.from_numpy(rl).to(device)
            if amp:
                with torch.autocast("cuda", dtype=torch.bfloat16):
                    _all, alpha, risk = model(xt)
                alpha, risk = alpha.float(), risk.float()
            else:
                _all, alpha, risk = model(xt)
            if val_metric == "r2":
                v = FM.val_r2(alpha, risk, rl_t, prefiltered=prefilt)    # scalar tensor (留 device)
            else:
                v = FM.val_rankic(alpha, rl_t)
            fin = torch.isfinite(v)                                       # GPU 累积, 不 per-batch .cpu()
            vsum = vsum + torch.where(fin, v, torch.zeros_like(v))
            vcnt = vcnt + fin.float()
    c = float(vcnt.detach().cpu())                                        # epoch 末同步一次
    return float((vsum / vcnt).detach().cpu()) if c > 0 else float("nan")


def _checkpoint_path(dataset: str, model_year: int, seed: int, round_name: str) -> Path:
    return _round_dir(round_name) / "checkpoints" / "stage1" / dataset / str(model_year) / f"seed_{seed}.pt"


def _resume_path(dataset: str, model_year: int, seed: int, round_name: str) -> Path:
    ckpt = _checkpoint_path(dataset, model_year, seed, round_name)
    return ckpt.with_name(ckpt.stem + ".resume.pt")        # seed_<s>.resume.pt (ep级中继, 年份训完即删)


def _save_resume(path: Path, model, opt, epoch: int, best_state, best_vic: float, patience_left: int) -> None:
    """ep 级中继 checkpoint (原子写 temp+replace): 含 model+optimizer 状态 + 早停追踪, 中断后从该 ep 续训."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    torch.save({"model": model.state_dict(), "opt": opt.state_dict(), "epoch": int(epoch),
                "best_state": best_state, "best_vic": float(best_vic), "patience_left": int(patience_left)}, tmp)
    os.replace(tmp, path)


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


@contextlib.contextmanager
def _checkpoint_lock(ckpt: Path, *, round_name: str, dataset: str, model_year: int, seed: int):
    lock = Path(str(ckpt) + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    host = socket.gethostname()
    while True:
        if ckpt.exists() and ckpt.stat().st_size > 0:
            _log(round_name, f"train-stage1 skip existing checkpoint: dataset={dataset} "
                             f"seed={seed} year={model_year} path={ckpt}")
            yield False
            return
        payload = {
            "pid": os.getpid(),
            "host": host,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "dataset": dataset,
            "model_year": int(model_year),
            "seed": int(seed),
            "checkpoint": str(ckpt),
        }
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
            break
        except FileExistsError:
            try:
                old = json.loads(lock.read_text(encoding="utf-8"))
            except Exception:
                old = {}
            old_pid = int(old.get("pid") or 0)
            old_host = str(old.get("host") or "")
            if old_host == host and old_pid and not _pid_alive(old_pid):
                lock.unlink(missing_ok=True)
                _log(round_name, f"train-stage1 remove stale lock: {lock}")
                continue
            _log(round_name, f"train-stage1 wait active lock: dataset={dataset} seed={seed} "
                             f"year={model_year} lock={lock}")
            time.sleep(60)
    try:
        yield True
    finally:
        lock.unlink(missing_ok=True)


def _save_checkpoint(model, pack: Pack, model_year: int, seed: int, round_name: str, metrics: dict,
                     *, rankic_weight: float = FM.RANKIC_WEIGHT, val_metric: str = "rankic",
                     short_horizon: int = SHORT) -> Path:
    path = _checkpoint_path(pack.dataset, model_year, seed, round_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({
        "state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
        "config": {**getattr(model, "encoder_cfg",
                             {"d_in": FM.D_IN, "d_model": FM.D_MODEL, "n_heads": FM.N_HEADS,
                              "dropout": FM.DROPOUT, "block_pattern": list(FM.BLOCK_PATTERN), "pos_enc": False}),
                   "n_alpha": getattr(model, "n_alpha", FM.N_ALPHA), "n_risk": getattr(model, "n_risk", FM.N_RISK),
                   "risk_head_type": getattr(model, "risk_head_type", "linear"),
                   # 2026-06-28 provenance: 训练实际口径写入 config, 可事后审计 (修 launcher 口径漂移隐蔽性)
                   "rankic_weight": float(rankic_weight), "val_metric": str(val_metric), "short_horizon": int(short_horizon)},
        "scaler": pack.scaler,
        "metrics": metrics,
        "manifest": {
            "dataset": pack.dataset, "model_year": int(model_year), "seed": int(seed),
            "train_asof": f"{model_year - 1}-12-31", "label_cutoff": f"{model_year - 1}-12-31",
            "serving_start": f"{model_year}-01-01", "serving_end": f"{model_year}-12-31",
            "symbol_universe_asof": f"{model_year - 1}-12-31",
            "eligibility_policy": "universe&~st&~suspended&listed>=60d&close_notna",
            "scaler_path": "embedded:checkpoint.scaler", "label_end": f"{model_year - 1}-12-31",
            "horizons": {"short": int(short_horizon), "long": LONG},
            "loss": f"L_mse(short{short_horizon})+L_r2(long)+L_orth(32f,0.5)+rankic_w{rankic_weight}*L_rankic",
        },
    }, path)
    return path


def _warm_start(model, pack: Pack, model_year: int, seed: int, round_name: str) -> str | None:
    prev = _round_dir(round_name) / "checkpoints" / "stage1" / pack.dataset / str(model_year - 1) / f"seed_{seed}.pt"
    if not prev.exists():
        return None
    payload = torch.load(prev, map_location="cpu", weights_only=False)
    model.load_state_dict(payload["state_dict"], strict=True)
    return str(prev)


def train_one_year(pack: Pack, model_year: int, seed: int, round_name: str, device, *,
                   max_epochs: int, max_dates: int = 0, max_symbols: int = 0, patience: int = EARLY_STOP_PATIENCE,
                   rankic_weight: float = FM.RANKIC_WEIGHT, val_metric: str = "rankic", short_horizon: int = SHORT,
                   risk_head_type: str = "linear", encoder_cfg: dict | None = None) -> dict:
    seq_len = LOOKBACK_DAYS[pack.dataset]
    # AMP bf16: 仅 intraday (240 步最重) 开启, autocast 编码器 forward, 损失/线代回退 fp32 (用户 2026-06-23)
    amp = (device.type == "cuda")   # bf16 AMP 全数据集 (用户 2026-06-25; 损失 R²/corr 仍 fp32)
    _set_seed(seed + model_year * 100)
    train_idx, val_idx = _window_indices(pack, model_year, seq_len)
    if not train_idx or not val_idx:
        raise RuntimeError(f"{pack.dataset} year={model_year} 训练/验证为空: train={len(train_idx)} val={len(val_idx)}")

    model = FM.Stage1ModelR4(risk_head_type=risk_head_type, **(encoder_cfg or {})).to(device)
    opt = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)
    rng = np.random.default_rng(seed + model_year)
    best_state, best_vic, patience_left = None, -np.inf, patience
    start_epoch = 1
    resume_p = _resume_path(pack.dataset, model_year, seed, round_name)
    warm = None
    if resume_p.exists():                          # ep 级中继优先于 warm-start (已含热启+已训状态)
        try:
            rc = torch.load(resume_p, map_location=device, weights_only=False)
            model.load_state_dict(rc["model"]); opt.load_state_dict(rc["opt"])
            start_epoch = int(rc["epoch"]) + 1
            best_state = rc.get("best_state"); best_vic = float(rc.get("best_vic", -np.inf))
            patience_left = int(rc.get("patience_left", patience))
            warm = f"resume@ep{rc['epoch']}"
            _log(round_name, f"resume {pack.dataset} seed={seed} year={model_year} from ep{rc['epoch']} "
                             f"(best_vic={best_vic:.5f} pat={patience_left})")
        except Exception as e:
            _log(round_name, f"resume load FAILED ({e}); fallback warm-start; rm {resume_p}")
            resume_p.unlink(missing_ok=True)
            start_epoch = 1; best_state, best_vic, patience_left = None, -np.inf, patience
    if start_epoch == 1:                           # 无中继 → 正常热启 (上年同 seed)
        warm = _warm_start(model, pack, model_year, seed, round_name)
        if warm:
            _log(round_name, f"warm start {pack.dataset} seed={seed} year={model_year} from {warm}")
    metrics_path = _round_dir(round_name) / "logs" / "train_r4_metrics.jsonl"

    # GPU 窗口化: raw 常驻 GPU, 窗口/scaler 在 GPU 做 (intraday 4D 仍走 numpy _batch)
    use_gpu_batch = (device.type == "cuda" and _base_of(pack.dataset) != "intraday")
    gpack = _GpuPack(pack, device) if use_gpu_batch else None

    for epoch in range(start_epoch, max_epochs + 1):
        model.train()
        ep_idx = np.asarray(train_idx); rng.shuffle(ep_idx)
        if max_dates and len(ep_idx) > max_dates:
            ep_idx = ep_idx[:max_dates]
        tot = {k: torch.zeros((), device=device) for k in ("loss", "mse", "r2", "orth", "rankic")}
        last_grad_t = torch.zeros((), device=device); nb = 0
        prefilt = gpack is not None
        for idx in ep_idx:
            if prefilt:
                b = _batch_gpu(gpack, int(idx), seq_len, max_symbols=max_symbols)
                if b is None:
                    continue
                xt, rst, rlt = b                               # 全在 GPU, 无 host→device 传输
            else:
                b = _batch(pack, int(idx), seq_len, rng=rng, max_symbols=max_symbols)
                if b is None:
                    continue
                x, rs, rl = b
                xt = torch.from_numpy(x).to(device)
                rst = torch.from_numpy(rs).to(device); rlt = torch.from_numpy(rl).to(device)
            if amp:
                with torch.autocast("cuda", dtype=torch.bfloat16):
                    _all, alpha, risk = model(xt)
                alpha, risk = alpha.float(), risk.float()        # 损失 (R² pinverse/corr) 必须 fp32
            else:
                _all, alpha, risk = model(xt)
            loss, parts = FM.joint_loss_r4(alpha, risk, rst, rlt, rankic_weight=rankic_weight, prefiltered=prefilt)
            if not torch.isfinite(loss):                          # 安全门: 跳 NaN loss (唯一保留的 per-batch host 同步)
                continue
            opt.zero_grad(set_to_none=True)
            loss.backward()
            gnorm = torch.nn.utils.clip_grad_norm_(model.parameters(), GRAD_CLIP_NORM)
            opt.step()
            tot["loss"] += loss.detach()                          # GPU tensor 累积, 不 per-batch .cpu()
            for k in ("mse", "r2", "orth", "rankic"):
                tot[k] += parts[k]
            last_grad_t = gnorm.detach(); nb += 1
        tot = {k: float(v.detach().cpu()) for k, v in tot.items()}    # epoch 末同步一次 (tensor -> float)
        last_grad = float(last_grad_t.detach().cpu())
        vic = _evaluate_val(model, pack, val_idx, seq_len, device, max_symbols=max_symbols, val_metric=val_metric, gpack=gpack)
        improved = np.isfinite(vic) and vic > best_vic
        if improved:
            best_vic = vic
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            patience_left = patience
        else:
            patience_left -= 1
        payload = {"ts": datetime.now().isoformat(timespec="seconds"), "dataset": pack.dataset,
                   "model_year": model_year, "seed": seed, "epoch": epoch,
                   "train_loss_mean": tot["loss"] / max(nb, 1),
                   "mse": tot["mse"] / max(nb, 1), "r2": tot["r2"] / max(nb, 1),
                   "orth": tot["orth"] / max(nb, 1), "rankic": tot["rankic"] / max(nb, 1),
                   "train_batches": nb, "val_metric": val_metric, "val_score": vic, "best_val_score": best_vic,
                   "val_rankic": vic, "best_val_rankic": best_vic,    # 历史键别名 (val_metric=r2 时此值实为 R²)
                   "rankic_weight": rankic_weight,
                   "patience_left": patience_left, "grad_norm": last_grad, "lr": LEARNING_RATE}
        metrics_path.parent.mkdir(parents=True, exist_ok=True)
        with metrics_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        _log(round_name, f"{pack.dataset} seed={seed} y={model_year} ep={epoch}/{max_epochs} rw={rankic_weight} "
                         f"loss={payload['train_loss_mean']:.5f} mse={payload['mse']:.4f} r2={payload['r2']:.4f} "
                         f"orth={payload['orth']:.4f} rankic={payload['rankic']:.4f} "
                         f"val_{val_metric}={vic:.5f} best={best_vic:.5f} pat={patience_left}")
        _save_resume(resume_p, model, opt, epoch, best_state, best_vic, patience_left)   # ep 级中继 (中断可续)
        if patience_left <= 0 and epoch >= EARLY_STOP_MIN_EPOCHS:   # warmup: 至少训 EARLY_STOP_MIN_EPOCHS 再允许早停
            break

    if best_state:
        model.load_state_dict(best_state)
    ckpt = _save_checkpoint(model, pack, model_year, seed, round_name,
                            {"best_val_score": float(best_vic), "best_val_rankic": float(best_vic),
                             "epochs_ran": int(epoch), "warm_start_from": warm},
                            rankic_weight=rankic_weight, val_metric=val_metric, short_horizon=short_horizon)
    resume_p.unlink(missing_ok=True)               # 年份训完: 清 ep 中继 (下年走正常 warm-start)
    return {"dataset": pack.dataset, "seed": seed, "model_year": model_year,
            "checkpoint": str(ckpt), "best_val_rankic": float(best_vic), "epochs_ran": int(epoch)}


def _guard_training_allowed():
    if not os.environ.get("AQH_XLSTM_ALLOW_TRAINING"):
        raise SystemExit("正式训练只在 Featurize; 本地 smoke 用 --smoke. 云端设 AQH_XLSTM_ALLOW_TRAINING=1.")


def cmd_smoke(args):
    """本地小样本端到端冒烟: 真实 matrix + 6 维特征 + 双horizon损失 + val_rankic 早停."""
    device = torch.device("cpu")
    dataset = args.dataset
    _log(args.round, f"SMOKE start dataset={dataset} year={args.year}")
    lc = _losscfg_for(dataset)               # 变体绑定口径权威 (smoke 也走真实口径)
    sh = lc.get("short_horizon", getattr(args, "short_horizon", SHORT))
    rw = lc.get("rankic_weight", getattr(args, "rankic_weight", FM.RANKIC_WEIGHT))
    vm = lc.get("val_metric", getattr(args, "val_metric", "rankic"))
    pack = build_pack(dataset, end=args.end, short_horizon=sh)
    _log(args.round, f"pack: dates={len(pack.dates)} symbols={len(pack.symbols)} "
                     f"raw={pack.raw.shape} model_seq={MODEL_SEQ[dataset]} 口径(rw={rw}/val={vm}/short={sh}) "
                     f"scaler_median(末步)={[round(x,3) for x in np.asarray(pack.scaler['median'])[-1]]}")
    res = train_one_year(pack, args.year, args.seed, args.round, device,
                         max_epochs=args.max_epochs, max_dates=args.max_dates, max_symbols=args.max_symbols,
                         patience=args.max_epochs, rankic_weight=rw, val_metric=vm, short_horizon=sh,
                         risk_head_type=_risk_head_for(dataset, getattr(args, "risk_head", None)),
                         encoder_cfg=_encoder_cfg_for(dataset))
    _log(args.round, f"SMOKE done: {res}")
    return 0


def cmd_train_stage1(args):
    _guard_training_allowed()
    ckpt = _checkpoint_path(args.dataset, args.year, args.seed, args.round)
    with _checkpoint_lock(ckpt, round_name=args.round, dataset=args.dataset, model_year=args.year, seed=args.seed) as acquired:
        if not acquired:
            return 0
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        lc = _losscfg_for(args.dataset)          # 变体绑定口径权威 (覆盖 launcher 传入/默认), 见 _losscfg_for
        sh = lc.get("short_horizon", getattr(args, "short_horizon", SHORT))
        rw = lc.get("rankic_weight", args.rankic_weight); vm = lc.get("val_metric", args.val_metric)
        _log(args.round, f"train-stage1 口径 {args.dataset}: rankic_weight={rw} val_metric={vm} short_horizon={sh}"
                         + (" [变体绑定]" if lc else " [CLI]"))
        pack = build_pack(args.dataset, end=args.end, short_horizon=sh)
        res = train_one_year(pack, args.year, args.seed, args.round, device, max_epochs=args.max_epochs,
                             rankic_weight=rw, val_metric=vm, short_horizon=sh,
                             risk_head_type=_risk_head_for(args.dataset, getattr(args, "risk_head", None)),
                             encoder_cfg=_encoder_cfg_for(args.dataset))
        _log(args.round, f"train-stage1 done: {res}")
    return 0


def _parse_concurrency(spec: str, default_par: int) -> dict:
    """'daily:4,weekly:1' -> {'daily':4,'weekly':1}; 缺省回退 default_par."""
    out = {}
    for part in str(spec or "").split(","):
        part = part.strip()
        if ":" in part:
            k, v = part.split(":", 1); out[k.strip()] = int(v)
    return out


def cmd_fleet(args):
    """远端总驱动: 年度串行(warm-start) x 每数据集分相并行 (显存自适应).

    显存实测 (4090, 4951 全市场股): daily seq30 ~2.9GB, weekly seq150 ~14.5GB.
    intraday seq240 预计接近/高于 weekly, 默认单进程。
    因此**按数据集分相**, 每相用各自并发, 不跨数据集同跑 (避免 OOM).
    年内: 先跑完一个数据集所有 seed, 再下一数据集; 全年完成再进下一年 (warm-start 依赖年内完成).
    """
    import subprocess
    _guard_training_allowed()
    years = []
    for part in str(args.years).split(","):
        part = part.strip()
        if "-" in part:
            a, b = map(int, part.split("-")); years += list(range(a, b + 1))
        elif part:
            years.append(int(part))
    datasets = [d.strip() for d in args.datasets.split(",") if d.strip()]
    seeds = [int(s) for s in str(args.seeds).split(",") if str(s).strip()]
    conc = _parse_concurrency(getattr(args, "concurrency", ""), int(args.max_parallel))
    self_py = [sys.executable, str(Path(__file__).resolve())]
    # expandable_segments 抗碎片 (实测 12GB 漂移 -> 干净 2.9GB)
    env_base = dict(os.environ, AQH_XLSTM_ALLOW_TRAINING="1", CUDA_VISIBLE_DEVICES="0",
                    PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True")
    logs_dir = _round_dir(args.round) / "logs"; logs_dir.mkdir(parents=True, exist_ok=True)

    for year in years:
        for dataset in datasets:
            max_par = conc.get(dataset, int(args.max_parallel))
            queue = [(dataset, s) for s in seeds]
            _log(args.round, f"fleet year={year} dataset={dataset}: {len(queue)} seed 并发<= {max_par}")
            running: list[tuple] = []
            while queue or running:
                while queue and len(running) < max_par:
                    d, s = queue.pop(0)
                    lf = (logs_dir / f"fleet_{d}_seed{s}_y{year}.log").open("w")
                    cmd = self_py + ["train-stage1", "--round", args.round, "--dataset", d,
                                     "--seed", str(s), "--year", str(year), "--max-epochs", str(args.max_epochs)]
                    p = subprocess.Popen(cmd, cwd=str(ROOT), env=env_base, stdout=lf, stderr=subprocess.STDOUT)
                    running.append((p, d, s, lf))
                    _log(args.round, f"  launch {d} seed={s} year={year} pid={p.pid}")
                still = []
                for p, d, s, lf in running:
                    rc = p.poll()
                    if rc is None:
                        still.append((p, d, s, lf)); continue
                    lf.close()
                    _log(args.round, f"  {'done' if rc == 0 else f'[FAIL rc={rc}]'} {d} seed={s} year={year}")
                running = still
                if running and (not queue or len(running) >= max_par):
                    time.sleep(5)
        _log(args.round, f"fleet year={year} 完成")
    _log(args.round, "fleet 全部完成")
    return 0


def cmd_dag(args):
    """DAG 调度: 任务 (dataset,year,seed) 只要"上一年同 seed 已完成"即就绪, 允许跨年并行, 填满 GPU.

    替代年度屏障 fleet. 跨机经共享 NFS .lock + skip-existing 协调 (两机各跑一个 dag, 从全局就绪池拉取).
    候选顺序: 按 datasets 给定顺序优先 (如 weekly,daily 则 weekly 先填), 年份升序 (warm-start 友好).
    """
    import subprocess
    _guard_training_allowed()
    years = []
    for part in str(args.years).split(","):
        part = part.strip()
        if "-" in part:
            a, b = map(int, part.split("-")); years += list(range(a, b + 1))
        elif part:
            years.append(int(part))
    years = sorted(set(years))
    datasets = [d.strip() for d in args.datasets.split(",") if d.strip()]
    seeds = [int(s) for s in str(args.seeds).split(",") if str(s).strip()]
    max_par = int(args.max_parallel)
    first_year = years[0]
    self_py = [sys.executable, str(Path(__file__).resolve())]
    env_base = dict(os.environ, AQH_XLSTM_ALLOW_TRAINING="1", CUDA_VISIBLE_DEVICES="0",
                    PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True")
    logs_dir = _round_dir(args.round) / "logs"; logs_dir.mkdir(parents=True, exist_ok=True)

    def _ckpt(d, y, s):
        return _round_dir(args.round) / "checkpoints" / "stage1" / d / str(y) / f"seed_{s}.pt"

    def _done(d, y, s):
        p = _ckpt(d, y, s)
        return p.exists() and p.stat().st_size > 0

    def _locked(d, y, s):
        lock = Path(str(_ckpt(d, y, s)) + ".lock")
        if not lock.exists():
            return False
        # 自愈: 同机死 pid 的 stale 锁 (dag/worker 被杀残留) 直接清除, 视为未锁 → worker 会干净重获;
        # 跨机锁 / 同机活锁保持视为已锁 (等待真正产出方完成)。
        try:
            info = json.loads(lock.read_text(encoding="utf-8"))
            if (str(info.get("host") or "") == socket.gethostname()
                    and int(info.get("pid") or 0) and not _pid_alive(int(info["pid"]))):
                lock.unlink(missing_ok=True)
                _log(args.round, f"dag remove stale lock (same-host dead pid): {lock}")
                return False
        except Exception:
            pass
        return True

    def _ready(d, y, s):
        if _done(d, y, s):
            return False
        if y == first_year:
            return True
        return _done(d, y - 1, s)          # warm-start 依赖: 上一年同 seed 完成

    # 分机动态并发: 优先读 _dag_maxpar_<首数据集> (各机独立, 如 _dag_maxpar_weekly90), 再回退通用 _dag_maxpar, 再 CLI
    maxpar_files = [logs_dir / f"_dag_maxpar_{datasets[0]}", logs_dir / "_dag_maxpar"]

    def _cur_maxpar():
        for f in maxpar_files:
            try:
                return max(1, int(f.read_text().strip()))
            except Exception:
                continue
        return max_par

    def _running_count():
        # 用实际 train-stage1 进程数判并发 (重启 dag 后能识别孤儿子进程, 不过订阅显存)
        try:
            r = subprocess.run(["pgrep", "-fc", f"train-stage1 --round {args.round}"],
                               capture_output=True, text=True)
            return int((r.stdout or "0").strip() or 0)
        except Exception:
            return len(running)

    # 候选顺序: dataset 优先级 (datasets 列表序) -> 年份升序 -> seed
    all_tasks = [(d, y, s) for d in datasets for y in years for s in seeds]
    running: list[tuple] = []
    _log(args.round, f"dag start: datasets={datasets} seeds={seeds} years={years[0]}-{years[-1]} max_parallel={max_par}")
    idle_rounds = 0
    while True:
        run_keys = {(d, y, s) for _, d, y, s, _ in running}
        # 并发上限按实际 train-stage1 进程数 (含孤儿) + 动态读 maxpar; 满 4 则不发起, 逐个完成后补位
        while _running_count() < _cur_maxpar():
            cand = None
            for (d, y, s) in all_tasks:
                if (d, y, s) in run_keys or _done(d, y, s) or _locked(d, y, s) or not _ready(d, y, s):
                    continue
                cand = (d, y, s); break
            if cand is None:
                break
            d, y, s = cand
            lf = (logs_dir / f"fleet_{d}_seed{s}_y{y}.log").open("w")
            cmd = self_py + ["train-stage1", "--round", args.round, "--dataset", d,
                             "--seed", str(s), "--year", str(y), "--max-epochs", str(args.max_epochs),
                             "--rankic-weight", str(args.rankic_weight), "--val-metric", args.val_metric,
                             "--short-horizon", str(args.short_horizon)]
            if getattr(args, "risk_head", None):                # 显式覆盖; 否则子进程按变体名自绑定
                cmd += ["--risk-head", args.risk_head]
            p = subprocess.Popen(cmd, cwd=str(ROOT), env=env_base, stdout=lf, stderr=subprocess.STDOUT)
            running.append((p, d, y, s, lf)); run_keys.add((d, y, s))
            _log(args.round, f"dag launch {d} y{y} s{s} pid={p.pid} (running={_running_count()} max={_cur_maxpar()})")
            time.sleep(3)                  # 让 pgrep 捕获新进程, 避免一轮内过订阅
        still = []
        for p, d, y, s, lf in running:
            rc = p.poll()
            if rc is None:
                still.append((p, d, y, s, lf)); continue
            lf.close()
            _log(args.round, f"dag {'done' if rc == 0 else f'[FAIL rc={rc}]'} {d} y{y} s{s}")
        running = still
        remaining = [t for t in all_tasks if not _done(*t)]
        if not running and not remaining:
            break
        if not running and remaining:
            # 无就绪任务 (等另一机器产出 warm-start 依赖) -> 等待重试
            idle_rounds += 1
            if idle_rounds % 20 == 1:
                _log(args.round, f"dag idle: {len(remaining)} 任务待依赖 (另一机器产出中)")
        else:
            idle_rounds = 0
        time.sleep(8)
    _log(args.round, "dag 全部完成")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command")
    for name, fn in (("smoke", cmd_smoke), ("train-stage1", cmd_train_stage1)):
        sp = sub.add_parser(name)
        sp.add_argument("--round", default="r4")
        sp.add_argument("--dataset", default="daily", choices=list(DATASET_VARIANTS))
        sp.add_argument("--seed", type=int, default=0)
        sp.add_argument("--year", type=int, default=2020)
        sp.add_argument("--end", default=None)
        sp.add_argument("--max-epochs", type=int, default=(2 if name == "smoke" else MAX_EPOCHS))
        sp.add_argument("--max-dates", type=int, default=(8 if name == "smoke" else 0))
        sp.add_argument("--max-symbols", type=int, default=(300 if name == "smoke" else 0))
        sp.add_argument("--rankic-weight", type=float, default=FM.RANKIC_WEIGHT,
                        help="L_rankic 权重; 0 = 去 RankIC (mse+r2+decorr) 锐化多头实验, 默认 1.0")
        sp.add_argument("--val-metric", default="rankic", choices=["rankic", "r2"],
                        help="早停指标; rankic=0 实验应配 r2 (否则早停仍按RankIC选模型抵消实验)")
        sp.add_argument("--short-horizon", type=int, default=FM.SHORT_HORIZON,
                        help=f"L_mse 的短horizon; 默认{FM.SHORT_HORIZON}(双horizon), 传{FM.LONG_HORIZON}则短=长=统一长horizon (weekly_r1)")
        sp.add_argument("--risk-head", default=None,
                        choices=["linear", "astgnn", "xattn", "xattn_slim", "master", "gatv2", "fagcn"],
                        help="risk 头架构; 缺省按数据变体名自动绑定 (weekly_r1_<arch>->arch, 其他->linear)")
        sp.set_defaults(func=fn)
    fl = sub.add_parser("fleet")    # 远端总驱动: 年度串行 x 同年并行
    fl.add_argument("--round", default="r4")
    fl.add_argument("--datasets", default="daily,weekly")
    fl.add_argument("--seeds", default="0,1,2,3,4")
    fl.add_argument("--years", default="2018-2026")
    fl.add_argument("--max-parallel", type=int, default=4)            # 缺省回退 (未在 --concurrency 指定的数据集)
    fl.add_argument("--concurrency", default="daily:4,weekly:1,intraday:1")      # 每数据集并发
    fl.add_argument("--max-epochs", type=int, default=MAX_EPOCHS)
    fl.set_defaults(func=cmd_fleet)
    dg = sub.add_parser("dag")      # 跨年 DAG 调度: 就绪即跑, 填满 GPU, 跨机 lock 协调
    dg.add_argument("--round", default="r4")
    dg.add_argument("--datasets", default="weekly,daily")
    dg.add_argument("--seeds", default="0,1,2,3,4")
    dg.add_argument("--years", default="2018-2026")
    dg.add_argument("--max-parallel", type=int, default=6)
    dg.add_argument("--max-epochs", type=int, default=MAX_EPOCHS)
    dg.add_argument("--rankic-weight", type=float, default=FM.RANKIC_WEIGHT,
                    help="透传给 train-stage1 子进程; 整个 dag 统一 (如 weekly_r0 分支传 0)")
    dg.add_argument("--val-metric", default="rankic", choices=["rankic", "r2"],
                    help="透传给 train-stage1 子进程的早停指标")
    dg.add_argument("--short-horizon", type=int, default=FM.SHORT_HORIZON,
                    help="透传给 train-stage1; weekly_r1 传 20 (短=长统一20d)")
    dg.add_argument("--risk-head", default=None,
                    choices=["linear", "astgnn", "xattn", "xattn_slim", "master", "gatv2", "fagcn"],
                    help="透传给 train-stage1; 缺省按数据变体名自动绑定 (weekly_r1_<arch> 变体无需显式传)")
    dg.set_defaults(func=cmd_dag)
    args = p.parse_args()
    if not getattr(args, "func", None):
        p.print_help()
        return 1
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
