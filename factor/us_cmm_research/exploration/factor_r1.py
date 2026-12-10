"""us_cmm_research — 因子构建层 (construct SKILL §4.8 三文件之 factor_r{N}.py; 文件名 _r1 是代码谱系, 轮次由 resolve_round_dir 决定).

SPEC: factor/panyue/us_cmm_research/SPEC.md (v0.2.0)

职责: 模型结构 (nn.Module) / 损失 / 纯函数算子层 (universe 判定, 形成期收益, 26 个市场特征,
截面排名映射, softmax 加权信号) / 批次 (vintage) 选择契约 / 代码指纹。
不该出现的东西: I/O、训练循环、matrix 装载、BaseFactor 类。

训练侧 (feature_r1.py) 与服务侧 (factor.py) 都只调用本文件的纯函数, 训练/服务特征
一致性由"同一函数 + 同一窗口切片"保证 (SPEC.4.3 / SPEC.9 R3)。
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn

# ---------------------------------------------------------------------------
# SPEC.3 常量 (名称与 SPEC.3 参数词汇表一致)
# ---------------------------------------------------------------------------
D_MIN = 22                      # 📖 p3 Eq.(1)-(3): 形成期最近端 (剔最近一个月)
D_MAX = 252                     # 📖 p3: 形成期最远端
N_FORMATION = D_MAX - D_MIN + 1  # 231
MIN_VALID_DAYS = 208            # [用户裁定 2026-09-11] 231 × 0.90 → 208
PRICE_WINDOW = 274              # 252 + 22 (r_{T-252} 需 T-253; seas_1_1an 需 T-273)
ACTIVE_WINDOW = 1260            # age 特征 (60 月封顶)
MIN_LISTED_DAYS = 365           # [用户裁定] 自然日
MIN_CROSS_SECTION = 300         # [假设]
MIN_OBS = {21: 15, 126: 60, 252: 120}   # [借鉴值·待核] JKP &__min 未公开, 数值为 [假设]
AGE_CAP_MONTHS = 60

FFN_LAYERS = (32, 16, 8)        # 📖 GKX p2244 NN3
SEEDS = (990201, 990202, 990203, 990204, 990205)   # [假设] 5 seed 等权
LR = 1e-3                       # [借鉴值·待核]
BATCH_SIZE = 4096               # [假设]
MAX_EPOCHS = 100                # [借鉴值·待核]
PATIENCE = 5                    # [借鉴值·待核]
L1_PENALTY = 0.0                # [假设] 论文未提; GKX 有 L1 (A8 消融开关)

TRAIN_START_MONTH = "2010-01"   # SPEC.3.4 [用户裁定 2026-09-12] 0.3.0/r3 (会计数据 2010 起); r1/r2 为 "2000-01"
FIRST_LABEL_CUTOFF = "2019-12"  # 首窗 2010-01 ~ 2019-11 信号 (标签 ≤ 2019-12); r1/r2 为 "2009-12"
REFIT_EVERY_MONTHS = 24         # 📖 p4 每 2 年重估
VALIDATION_SHARE = 0.30         # 📖 p4 末 30% 月份
TARGET_NORM = "rank_normal"     # SPEC.3.3 TARGET_NORM [用户裁定 2026-09-12]: 训练标签逐月截面变换; "zscore" = 0.1.x/r1 字面读法, "rank_normal" = 0.2.0/r2 (📖 fn4 两读均可)

UNIVERSE_POLICY_ID = "pit_active_seasoned365_formation90pct_v0101"
PACK_SCHEMA_VERSION = 1
CHECKPOINT_SCHEMA_VERSION = 1
VARIANT = "us_cmm_r3"           # pack 标签 (0.3.0: 市场 26 + 会计 50 特征, 训练月自 2010-01)

# ---------------------------------------------------------------------------
# SPEC.5 数据合约 (gild chain_id 轴)
# ---------------------------------------------------------------------------
MX_CLOSE = "gild_us_eq_stock_1d_close"
MX_ADJ = "gild_us_eq_stock_1d_adj_factor"
MX_VOLUME = "gild_us_eq_stock_1d_volume"
MX_HIGH = "gild_us_eq_stock_1d_high"
MX_LOW = "gild_us_eq_stock_1d_low"
MX_MARKET_CAP = "gild_us_eq_stock_1d_market_cap"
MX_IS_ACTIVE = "gild_us_eq_stock_1d_is_active"
PRICE_FIELDS = (MX_CLOSE, MX_ADJ, MX_VOLUME, MX_HIGH, MX_LOW, MX_MARKET_CAP)

# SPEC.3.2 特征清单 (顺序即模型输入通道顺序, 不可漂移)
CHAR_NAMES = (
    "market_equity", "prc",
    "dolvol_126d", "dolvol_var_126d", "turnover_126d", "turnover_var_126d",
    "zero_trades_252d", "ami_126d", "bidaskhl_21d",
    "rvol_21d", "rvol_252d", "ivol_capm_252d", "beta_252d", "betadown_252d",
    "rskew_21d", "coskew_21d", "rmax1_21d", "rmax5_rvol_21d",
    "ret_1_0", "ret_3_1", "ret_6_1", "ret_12_1", "ret_12_7", "seas_1_1an",
    "prc_highprc_252d", "age",
)
N_CHARS = len(CHAR_NAMES)
assert N_CHARS == 26

# ---------------------------------------------------------------------------
# SPEC.3.2b 会计特征 (0.3.0 / r3, 仅 US_CMM_MA) — 输入 = SPEC.5.1 月末 as-of 消费层 matrix
# ---------------------------------------------------------------------------
STALE_DAYS = 400                # M15: 报表龄 > 400 天 → 该报表派生特征 NaN
MIN_SU_OBS = 6                  # SUR: 前 8 个同比变化至少 6 个有效
_F = "gild_us_eq_stock_fininfo_1m_"
MX_ACC = {                       # 输入键 → matrix 名 (SPEC.3.2b 记号)
    "AT": _F + "total_assets_last", "BE": _F + "common_equity_last", "TE": _F + "total_equity_last",
    "REC": _F + "receivables_last", "INV": _F + "inventories_last",
    "LT": _F + "total_liabilities_last", "CR": _F + "current_ratio_last", "QR": _F + "quick_ratio_last",
    "DBTP": _F + "total_debt_pct_assets_last",
    "SALE": _F + "sales_ttm", "NI": _F + "net_income_ttm", "NIX": _F + "net_income_incl_disc_ttm",
    "COGS": _F + "cogs_ttm", "OCF": _F + "ocf_ttm", "NIC": _F + "ni_avail_common_ttm",
    "SALEQ": _F + "sales_q", "NIQ": _F + "net_income_q",
    "AGE_BS": _F + "bs_age_days", "AGE_IS": _F + "is_age_days", "AGE_DER": _F + "derived_age_days",
}
ACC_FIELDS = tuple(MX_ACC.values())
ACC_STATEMENT = {                # 输入键 → 报表龄键 (过期规则 M15)
    "AT": "AGE_BS", "BE": "AGE_BS", "TE": "AGE_BS", "REC": "AGE_BS", "INV": "AGE_BS",
    "SALE": "AGE_IS", "NI": "AGE_IS", "NIX": "AGE_IS", "SALEQ": "AGE_IS", "NIQ": "AGE_IS",
    "LT": "AGE_DER", "CR": "AGE_DER", "QR": "AGE_DER", "DBTP": "AGE_DER", "COGS": "AGE_DER", "OCF": "AGE_DER", "NIC": "AGE_DER",
}
ACC_CHAR_NAMES = (               # SPEC.3.2b #27–#76 顺序 (模型输入通道顺序, 不可漂移)
    "assets", "sales", "book_equity", "net_income",
    "be_me", "at_me", "sale_me", "ni_me", "ocf_me", "nix_me", "debt_me",
    "ni_be", "ni_at", "gp_at", "ocf_at", "sale_be", "at_be", "gp_atl1", "ocf_at_chg1",
    "at_gr1", "sale_gr1", "be_gr1", "lt_gr1", "inv_gr1", "at_gr3", "sale_gr3",
    "inv_gr1a", "rec_gr1a", "be_gr1a", "gp_gr1a", "ocf_gr1a", "ni_gr1a",
    "oaccruals_at",
    "at_turnover", "inv_turnover", "rec_turnover",
    "ca_cl", "caliq_cl", "debt_at", "debt_be",
    "niq_be", "niq_at", "niq_be_chg1", "saleq_gr1", "niq_su", "saleq_su", "ni_inc8q",
    "dsale_dinv", "dsale_drec", "dgp_dsale",
)
N_ACC_CHARS = len(ACC_CHAR_NAMES)
assert N_ACC_CHARS == 50
ALL_CHAR_NAMES = CHAR_NAMES + ACC_CHAR_NAMES
VARIANT_CHARS = {"mkt": CHAR_NAMES, "ma": ALL_CHAR_NAMES}   # SPEC.3.5 VARIANTS: US_CMM_MKT / US_CMM_MA


def variant_column_index(char_names, variant: str) -> list[int]:
    """pack / 特征矩阵列名 → 变体所需列的位置 (顺序 = VARIANT_CHARS[variant]); 缺列即报错 (不静默降维)。"""
    names = list(char_names)
    want = VARIANT_CHARS[variant]
    missing = [n for n in want if n not in names]
    if missing:
        raise ValueError(f"变体 {variant!r} 缺特征列 {missing[:5]}{'…' if len(missing) > 5 else ''}")
    return [names.index(n) for n in want]

_CS_CONST = 3.0 - 2.0 * np.sqrt(2.0)   # Corwin-Schultz (2012) 分母常数


# ---------------------------------------------------------------------------
# 纯函数算子
# ---------------------------------------------------------------------------
class _quiet:
    """屏蔽 numpy 全 NaN 列的 'Mean of empty slice' 类 RuntimeWarning (结果按 min_obs 门处理为 NaN)。"""

    def __enter__(self):
        import warnings as _w
        self._cm = _w.catch_warnings()
        self._cm.__enter__()
        _w.simplefilter("ignore", RuntimeWarning)
        self._err = np.errstate(invalid="ignore", divide="ignore", over="ignore")
        self._err.__enter__()
        return self

    def __exit__(self, *exc):
        self._err.__exit__(*exc)
        self._cm.__exit__(*exc)
        return False


def _nan_mean(a: np.ndarray, min_obs: int) -> np.ndarray:
    n = np.isfinite(a).sum(axis=0)
    with _quiet():
        out = np.nanmean(np.where(np.isfinite(a), a, np.nan), axis=0)
    out = np.where(n >= min_obs, out, np.nan)
    return out


def _nan_std(a: np.ndarray, min_obs: int) -> np.ndarray:
    n = np.isfinite(a).sum(axis=0)
    with _quiet():
        out = np.nanstd(a, axis=0, ddof=1)
    return np.where(n >= min_obs, out, np.nan)


def _safe_log(a: np.ndarray) -> np.ndarray:
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.log(np.where(a > 0, a, np.nan))
    return out


def _capm_stats(r: np.ndarray, m: np.ndarray, min_obs: int) -> dict[str, np.ndarray]:
    """逐列 OLS r = a + b m (只用 r、m 同时有效的行)。返回 beta / ivol(sqrt(SSE/(n-1))) / resid / n。"""
    valid = np.isfinite(r) & np.isfinite(m)[:, None]
    n = valid.sum(axis=0)
    rr = np.where(valid, r, 0.0)
    mm = np.where(valid, m[:, None], 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        n_safe = np.where(n > 0, n, np.nan)
        r_bar = rr.sum(axis=0) / n_safe
        m_bar = mm.sum(axis=0) / n_safe
        r_dm = np.where(valid, rr - r_bar, 0.0)
        m_dm = np.where(valid, mm - m_bar, 0.0)
        s_mm = (m_dm * m_dm).sum(axis=0)
        beta = (r_dm * m_dm).sum(axis=0) / np.where(s_mm > 0, s_mm, np.nan)
        resid = np.where(valid, r_dm - beta * m_dm, np.nan)
        sse = np.nansum(resid * resid, axis=0)
        ivol = np.sqrt(sse / np.where(n > 1, n - 1, np.nan))
    ok = n >= min_obs
    return {
        "beta": np.where(ok, beta, np.nan),
        "ivol": np.where(ok, ivol, np.nan),
        "resid": resid,
        "m_dm": m_dm,
        "valid": valid,
        "n": n,
    }


def _skewness(a: np.ndarray, min_obs: int) -> np.ndarray:
    n = np.isfinite(a).sum(axis=0)
    with _quiet():
        mu = np.nanmean(a, axis=0)
        d = a - mu
        m2 = np.nanmean(d * d, axis=0)
        m3 = np.nanmean(d * d * d, axis=0)
        out = m3 / np.power(m2, 1.5)
    return np.where((n >= min_obs) & (m2 > 0), out, np.nan)


def _corwin_schultz(high_adj: np.ndarray, low_adj: np.ndarray, min_obs: int) -> np.ndarray:
    """Corwin & Schultz (2012) 高低价买卖价差估计, 对最后 (rows-1) 个相邻日对求均值, 负值截 0。"""
    with np.errstate(invalid="ignore", divide="ignore"):
        hl = _safe_log(high_adj / low_adj)
        hl2 = hl * hl
        beta = hl2[1:] + hl2[:-1]
        h2 = np.maximum(high_adj[1:], high_adj[:-1])
        l2 = np.minimum(low_adj[1:], low_adj[:-1])
        gamma = _safe_log(h2 / l2) ** 2
        alpha = (np.sqrt(2.0 * beta) - np.sqrt(beta)) / _CS_CONST - np.sqrt(gamma / _CS_CONST)
        spread = 2.0 * (np.exp(alpha) - 1.0) / (1.0 + np.exp(alpha))
        spread = np.where(np.isfinite(spread), np.maximum(spread, 0.0), np.nan)
    return _nan_mean(spread, min_obs)


def formation_block(log_ret: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """log_ret: (PRICE_WINDOW-1, N) 日对数收益 (行 k = ln P[k+1]/P[k])。
    返回形成期收益 r (N × 231, 列序 d = 252..22 即时间正序) 与有效掩码。"""
    if log_ret.shape[0] != PRICE_WINDOW - 1:
        raise ValueError(f"log_ret 行数 {log_ret.shape[0]} != {PRICE_WINDOW - 1}")
    block = log_ret[-(D_MAX + 1):-D_MIN]            # 行 20..250 (含) → 231 行
    if block.shape[0] != N_FORMATION:
        raise ValueError(f"形成期行数 {block.shape[0]} != {N_FORMATION}")
    r = np.ascontiguousarray(block.T, dtype=np.float32)
    mask = np.isfinite(r)
    return np.where(mask, r, 0.0).astype(np.float32), mask


def seasoned_row_index(active_dates: pd.DatetimeIndex, T: pd.Timestamp) -> int | None:
    """≤ T−365 自然日的最后一个交易日在 active 窗口内的行号; 窗口内没有则 None。"""
    cutoff = pd.Timestamp(T) - pd.Timedelta(days=MIN_LISTED_DAYS)
    pos = active_dates.searchsorted(cutoff, side="right") - 1
    return int(pos) if pos >= 0 else None


def universe_mask(
    active: np.ndarray,
    active_dates: pd.DatetimeIndex,
    T: pd.Timestamp,
    valid_count: np.ndarray,
    close_T: np.ndarray,
) -> np.ndarray:
    """SPEC.3.4 UNIVERSE: is_active(T)=1 ∧ is_active(τ)=1 ∧ 形成期有效日 ≥ 208 ∧ 名义 close 有限。"""
    act = np.nan_to_num(active, nan=0.0)
    active_T = act[-1] > 0.5
    tau = seasoned_row_index(active_dates, T)
    active_tau = act[tau] > 0.5 if tau is not None else np.zeros_like(active_T)
    return active_T & active_tau & (valid_count >= MIN_VALID_DAYS) & np.isfinite(close_T)


def market_proxy(log_ret: np.ndarray, pool: np.ndarray) -> np.ndarray:
    """M7: 信号日 universe 成员在窗口内各日的等权日对数收益均值 (N_pool < 30 的日为 NaN)。"""
    sub = log_ret[:, pool]
    cnt = np.isfinite(sub).sum(axis=1)
    with _quiet():
        m = np.nanmean(sub, axis=1)
    return np.where(cnt >= 30, m, np.nan)


def compute_characteristics(
    close: np.ndarray,
    adj: np.ndarray,
    volume: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    mcap: np.ndarray,
    active: np.ndarray,
    log_ret: np.ndarray,
    market: np.ndarray,
) -> np.ndarray:
    """26 个市场特征 (SPEC.3.2), 输入均为 rows=dates × cols=symbols 的数组 (价格类 274 行, active ≤1260 行)。
    只用 ≤ T 的数据; 返回 (N × 26) 原始值 (未排名), 缺失为 NaN。"""
    padj = close * adj
    n_sym = close.shape[1]
    out = np.full((n_sym, N_CHARS), np.nan, dtype=np.float64)
    col = {name: i for i, name in enumerate(CHAR_NAMES)}

    with _quiet():
        # --- 规模 / 价格 ---
        out[:, col["market_equity"]] = _safe_log(mcap[-1])
        out[:, col["prc"]] = _safe_log(close[-1])

        # --- 流动性 ---
        dolvol = close * volume
        dv126 = dolvol[-126:]
        out[:, col["dolvol_126d"]] = _nan_mean(dv126, MIN_OBS[126])
        out[:, col["dolvol_var_126d"]] = _nan_std(dv126, MIN_OBS[126]) / _nan_mean(dv126, MIN_OBS[126])
        shares = np.where(close > 0, mcap / close, np.nan)
        turnover = np.where(shares > 0, volume / shares, np.nan)
        to126 = turnover[-126:]
        to_mean = _nan_mean(to126, MIN_OBS[126])
        out[:, col["turnover_126d"]] = to_mean
        out[:, col["turnover_var_126d"]] = _nan_std(to126, MIN_OBS[126]) / to_mean
        v252 = volume[-252:]
        zero_days = np.where(np.isfinite(v252), v252 == 0, False).sum(axis=0).astype(np.float64)
        n_v252 = np.isfinite(v252).sum(axis=0)
        to252 = _nan_mean(turnover[-252:], MIN_OBS[252])
        tie = np.where(np.isfinite(to252) & (to252 > 0), 1.0 / (to252 * 1e6), 0.0)
        out[:, col["zero_trades_252d"]] = np.where(n_v252 >= MIN_OBS[252], zero_days + tie, np.nan)
        simple_ret = np.exp(log_ret) - 1.0                         # 273 × N
        dv_ret = dolvol[1:]                                        # 与 log_ret 行对齐 (行 k ↔ 日 k+1)
        ami_daily = np.where(dv_ret > 0, np.abs(simple_ret) / dv_ret, np.nan)
        out[:, col["ami_126d"]] = _nan_mean(ami_daily[-126:], MIN_OBS[126]) * 1e6
        out[:, col["bidaskhl_21d"]] = _corwin_schultz((high * adj)[-22:], (low * adj)[-22:], MIN_OBS[21])

        # --- 风险 ---
        r21 = log_ret[-21:]
        r252 = log_ret[-252:]
        rvol252 = _nan_std(r252, MIN_OBS[252])
        out[:, col["rvol_21d"]] = _nan_std(r21, MIN_OBS[21])
        out[:, col["rvol_252d"]] = rvol252
        capm = _capm_stats(r252, market[-252:], MIN_OBS[252])
        out[:, col["ivol_capm_252d"]] = capm["ivol"]
        out[:, col["beta_252d"]] = capm["beta"]
        m252 = market[-252:]
        down = np.isfinite(m252) & (m252 < 0)
        r_down = np.where(down[:, None], r252, np.nan)
        capm_down = _capm_stats(r_down, np.where(down, m252, np.nan), MIN_OBS[252] // 2)
        out[:, col["betadown_252d"]] = capm_down["beta"]
        out[:, col["rskew_21d"]] = _skewness(r21, MIN_OBS[21])
        c21 = _capm_stats(r21, market[-21:], MIN_OBS[21])
        eps = c21["resid"]
        m_dm2 = c21["m_dm"] ** 2
        num = np.nanmean(np.where(c21["valid"], eps * m_dm2, np.nan), axis=0)
        den = np.sqrt(np.nanmean(np.where(c21["valid"], eps * eps, np.nan), axis=0)) * \
            np.nanmean(np.where(c21["valid"], m_dm2, np.nan), axis=0)
        out[:, col["coskew_21d"]] = np.where((c21["n"] >= MIN_OBS[21]) & (den > 0), num / den, np.nan)
        sr21 = simple_ret[-21:]
        n_sr21 = np.isfinite(sr21).sum(axis=0)
        rmax1 = np.where(n_sr21 >= MIN_OBS[21], np.nanmax(np.where(np.isfinite(sr21), sr21, -np.inf), axis=0), np.nan)
        out[:, col["rmax1_21d"]] = rmax1
        top5 = np.sort(np.where(np.isfinite(sr21), sr21, -np.inf), axis=0)[-5:]
        top5 = np.where(np.isfinite(top5), top5, np.nan)
        rmax5 = np.where(n_sr21 >= MIN_OBS[21], np.nanmean(top5, axis=0), np.nan)
        out[:, col["rmax5_rvol_21d"]] = rmax5 / rvol252

        # --- 动量 / 反转 / 季节性 (📖 JKP Table 8, 21 交易日 ≈ 1 月) ---
        out[:, col["ret_1_0"]] = padj[-1] / padj[-22] - 1.0
        out[:, col["ret_3_1"]] = padj[-22] / padj[-64] - 1.0
        out[:, col["ret_6_1"]] = padj[-22] / padj[-127] - 1.0
        out[:, col["ret_12_1"]] = padj[-22] / padj[-253] - 1.0
        out[:, col["ret_12_7"]] = padj[-148] / padj[-253] - 1.0
        out[:, col["seas_1_1an"]] = padj[-253] / padj[-274] - 1.0
        p252 = padj[-252:]
        n_p252 = np.isfinite(p252).sum(axis=0)
        pmax = np.nanmax(np.where(np.isfinite(p252), p252, -np.inf), axis=0)
        out[:, col["prc_highprc_252d"]] = np.where(n_p252 >= MIN_OBS[252], padj[-1] / pmax, np.nan)

        # --- 上市年龄 (is_active 窗口内首个活跃行, 60 月封顶) ---
        act = np.nan_to_num(active, nan=0.0) > 0.5
        any_active = act.any(axis=0)
        first_idx = np.argmax(act, axis=0)
        months = (act.shape[0] - first_idx) / 21.0
        out[:, col["age"]] = np.where(any_active, np.minimum(months, AGE_CAP_MONTHS), np.nan)

    out[~np.isfinite(out)] = np.nan
    return out


# ---------------------------------------------------------------------------
# SPEC.3.2b 会计特征: 月末 as-of 面板 (dates, values) → 50 个原始值 (未排名)
# ---------------------------------------------------------------------------
def asof_row(dates: np.ndarray, values: np.ndarray, T: pd.Timestamp) -> np.ndarray | None:
    """月末面板在 ≤ T 的最后一行 (dates 升序 datetime64[ns]); 无则 None。两条路径 (pack / calc) 共用。"""
    pos = int(np.searchsorted(dates, np.datetime64(pd.Timestamp(T), "ns"), side="right")) - 1
    return values[pos] if pos >= 0 else None


def _lag_date(T: pd.Timestamp, months: int) -> pd.Timestamp:
    return (pd.Timestamp(T) - pd.DateOffset(months=months)) if months else pd.Timestamp(T)


def compute_accounting_characteristics(acc: dict[str, tuple[np.ndarray, np.ndarray]], T: pd.Timestamp,
                                       mcap_T: np.ndarray) -> np.ndarray:
    """SPEC.3.2b #27–#76。acc[key] = (dates, values[dates × symbols]) 为 MX_ACC 各 matrix 的月末 as-of 面板
    (列轴已对齐到 symbols); mcap_T = T 日总市值 (名义美元)。只读 ≤ T 的行 (含滞后取值亦为当时 as-of 行, R13)。
    返回 (N × 50) float64, 缺失 NaN (排名映射后为 0)。"""
    n_sym = int(mcap_T.shape[0])
    nan_row = np.full(n_sym, np.nan)

    def val(key: str, lag: int = 0) -> np.ndarray:
        if key not in acc:
            return nan_row
        dates, values = acc[key]
        D = _lag_date(T, lag)
        row = asof_row(dates, values, D)
        if row is None:
            return nan_row
        out = np.asarray(row, dtype=np.float64).copy()
        age_key = ACC_STATEMENT.get(key)
        if age_key and age_key in acc:                    # M15 过期: 当时的报表龄 > 400 天 → 缺失
            age = asof_row(acc[age_key][0], acc[age_key][1], D)
            if age is not None:
                out[~(np.asarray(age, dtype=np.float64) <= STALE_DAYS)] = np.nan
        return out

    with np.errstate(all="ignore"):
        def pos_div(a, b):            # 分母必须 > 0 (📖 JKP fn5 增长率; 比率类同)
            b = np.asarray(b, dtype=np.float64)
            return np.where(b > 0, a / np.where(b > 0, b, 1.0), np.nan)

        def gr(x, x_lag):
            return pos_div(x, x_lag) - 1.0

        def chg_to_exp(x, x12, x24):  # 📖 JKP Table 4 helper: 相对 (t−12, t−24) 均值的变化
            base = (x12 + x24) / 2.0
            return pos_div(x, base) - 1.0

        AT, BE, TE, REC, INV = val("AT"), val("BE"), val("TE"), val("REC"), val("INV")
        LT, CR, QR, DBTP = val("LT"), val("CR"), val("QR"), val("DBTP")
        SALE, NI, NIX, COGS, OCF = val("SALE"), val("NI"), val("NIX"), val("COGS"), val("OCF")
        ME = np.asarray(mcap_T, dtype=np.float64)
        ME = np.where(ME > 0, ME, np.nan)
        DBT = DBTP / 100.0 * AT
        GP = SALE - COGS
        AT12, BE12, REC12, INV12, LT12 = val("AT", 12), val("BE", 12), val("REC", 12), val("INV", 12), val("LT", 12)
        SALE12, NI12, COGS12, OCF12 = val("SALE", 12), val("NI", 12), val("COGS", 12), val("OCF", 12)
        GP12 = SALE12 - COGS12
        AT36, SALE36 = val("AT", 36), val("SALE", 36)
        SALE24, INV24, REC24, COGS24 = val("SALE", 24), val("INV", 24), val("REC", 24), val("COGS", 24)
        GP24 = SALE24 - COGS24
        BE3, AT3 = val("BE", 3), val("AT", 3)
        BE15, AT15 = val("BE", 15), val("AT", 15)
        NIQ, SALEQ = val("NIQ"), val("SALEQ")
        NIQ12, SALEQ12 = val("NIQ", 12), val("SALEQ", 12)

        def sur_and_inc(key: str) -> tuple[np.ndarray, np.ndarray]:
            # 季度点 X_{−3k}, k = 0..12; 同比变化 d_k = X_{−3k} − X_{−3k−12}, k = 0..8
            pts = [val(key, 3 * k) for k in range(13)]
            d = np.stack([pts[k] - pts[k + 4] for k in range(9)], axis=0)      # (9, N)
            hist = d[1:]                                                         # k = 1..8
            n_ok = np.isfinite(hist).sum(axis=0)
            mu = np.nanmean(hist, axis=0)
            sd = np.nanstd(hist, axis=0, ddof=1)
            su = np.where((n_ok >= MIN_SU_OBS) & (sd > 0), (d[0] - mu) / np.where(sd > 0, sd, 1.0), np.nan)
            pos = d[:8] > 0                                                      # k = 0..7 连续为正的个数
            valid = np.isfinite(d[:8])
            run = np.zeros(n_sym); alive = np.ones(n_sym, dtype=bool)
            for k in range(8):
                alive &= valid[k] & pos[k]
                run += alive
            inc = np.where(np.isfinite(d[0]), run, np.nan)
            return su, inc

        niq_su, ni_inc8q = sur_and_inc("NIQ")
        saleq_su, _ = sur_and_inc("SALEQ")

        cols = {
            "assets": np.where(AT > 0, np.log(np.where(AT > 0, AT, 1.0)), np.nan),
            "sales": np.where(SALE > 0, np.log(np.where(SALE > 0, SALE, 1.0)), np.nan),
            "book_equity": np.where(BE > 0, np.log(np.where(BE > 0, BE, 1.0)), np.nan),
            "net_income": NI,
            "be_me": pos_div(BE, ME), "at_me": pos_div(AT, ME), "sale_me": pos_div(SALE, ME), "ni_me": pos_div(NI, ME),
            "ocf_me": pos_div(OCF, ME), "nix_me": pos_div(NIX, ME), "debt_me": pos_div(DBT, ME),
            "ni_be": pos_div(NI, BE), "ni_at": pos_div(NI, AT), "gp_at": pos_div(GP, AT), "ocf_at": pos_div(OCF, AT),
            "sale_be": pos_div(SALE, BE), "at_be": pos_div(AT, BE), "gp_atl1": pos_div(GP, AT12),
            "ocf_at_chg1": pos_div(OCF, AT) - pos_div(OCF12, AT12),
            "at_gr1": gr(AT, AT12), "sale_gr1": gr(SALE, SALE12), "be_gr1": gr(BE, BE12), "lt_gr1": gr(LT, LT12),
            "inv_gr1": gr(INV, INV12), "at_gr3": gr(AT, AT36), "sale_gr3": gr(SALE, SALE36),
            "inv_gr1a": pos_div(INV - INV12, AT), "rec_gr1a": pos_div(REC - REC12, AT), "be_gr1a": pos_div(BE - BE12, AT),
            "gp_gr1a": pos_div(GP - GP12, AT), "ocf_gr1a": pos_div(OCF - OCF12, AT), "ni_gr1a": pos_div(NI - NI12, AT),
            "oaccruals_at": pos_div(NI - OCF, AT),
            "at_turnover": pos_div(SALE, (AT + AT12) / 2.0), "inv_turnover": pos_div(COGS, (INV + INV12) / 2.0),
            "rec_turnover": pos_div(SALE, (REC + REC12) / 2.0),
            "ca_cl": CR, "caliq_cl": QR, "debt_at": DBTP / 100.0, "debt_be": pos_div(DBT, BE),
            "niq_be": pos_div(NIQ, BE3), "niq_at": pos_div(NIQ, AT3),
            "niq_be_chg1": pos_div(NIQ, BE3) - pos_div(NIQ12, BE15),
            "saleq_gr1": gr(SALEQ, SALEQ12), "niq_su": niq_su, "saleq_su": saleq_su, "ni_inc8q": ni_inc8q,
            "dsale_dinv": chg_to_exp(SALE, SALE12, SALE24) - chg_to_exp(INV, INV12, INV24),
            "dsale_drec": chg_to_exp(SALE, SALE12, SALE24) - chg_to_exp(REC, REC12, REC24),
            "dgp_dsale": chg_to_exp(GP, GP12, GP24) - chg_to_exp(SALE, SALE12, SALE24),
        }
    out = np.column_stack([cols[name] for name in ACC_CHAR_NAMES]).astype(np.float64)
    out[~np.isfinite(out)] = np.nan
    return out


def rank_to_unit(chars: np.ndarray, pool: np.ndarray) -> np.ndarray:
    """📖 GKX fn29/fn30: universe 内逐特征截面排名映射到 [−1, 1] (均值并列), 缺失 → 0。
    返回 (N × C) float32 (C = 输入列数: 26 市场 或 76 市场+会计); 非 universe 行全 0。"""
    n_sym, n_char = chars.shape
    out = np.zeros((n_sym, n_char), dtype=np.float32)
    idx = np.where(pool)[0]
    if idx.size == 0:
        return out
    sub = pd.DataFrame(chars[idx])
    ranks = sub.rank(axis=0, method="average")          # NaN 保持 NaN
    counts = ranks.count(axis=0).to_numpy(dtype=np.float64)
    denom = np.where(counts > 1, counts - 1.0, np.nan)
    mapped = 2.0 * (ranks.to_numpy(dtype=np.float64) - 1.0) / denom - 1.0
    mapped = np.where(np.isfinite(mapped), mapped, 0.0)
    out[idx] = mapped.astype(np.float32)
    return out


def sm_signal(r: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """标准动量 SM (📖 Eq.(1)): 有效日等权均值 = ẑ ≡ 0 的 CMM。"""
    cnt = mask.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        s = (r * mask).sum(axis=1) / cnt
    return np.where(cnt > 0, s, np.nan)


def cmm_signal(zhat: torch.Tensor, r: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    """📖 Eq.(8)-(9) + M3 有效日内归一: w = softmax_{d∈valid}(ẑ·r_d); CMM = Σ w_d r_d。
    zhat (N,), r (N, 231) 缺失位为 0, mask (N, 231) bool。"""
    score = zhat.unsqueeze(1) * r
    score = score.masked_fill(~mask, float("-inf"))
    w = torch.softmax(score, dim=1)
    w = torch.nan_to_num(w, nan=0.0)
    return (w * r).sum(dim=1)


def cmm_signal_numpy(zhat: np.ndarray, r: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """cmm_signal 的 numpy 参考实现 (selftest / CPU 路径对拍)。"""
    score = zhat[:, None].astype(np.float64) * r.astype(np.float64)
    score = np.where(mask, score, -np.inf)
    mx = np.max(score, axis=1, keepdims=True)
    e = np.exp(score - mx)
    e = np.where(mask, e, 0.0)
    denom = e.sum(axis=1, keepdims=True)
    w = np.where(denom > 0, e / np.where(denom > 0, denom, 1.0), 0.0)
    return (w * r).sum(axis=1)


ZHAT_SCALE = 1.0   # 输出尺度 κ: ẑ = κ · FFN(z)。1.0 = 论文字面 (无缩放); 诊断/消融可改, 值随 checkpoint 落盘 (buffer)


class CMMNet(nn.Module):
    """📖 p4 Eq.(6)-(7) + fn2: 三隐层 FFN (GKX NN3 32/16/8) + BatchNorm + GELU, 线性输出标量 ẑ。

    `zhat_scale` (κ) 是固定常数 (不可训练, 存为 buffer 随 state_dict 落盘/加载): 线性输出层可吸收任意尺度,
    故 κ 不改变函数族, 只改变优化动力学 (默认 1.0 = 论文字面)。"""

    def __init__(self, n_in: int = N_CHARS, layers: tuple[int, ...] = FFN_LAYERS, zhat_scale: float = ZHAT_SCALE) -> None:
        super().__init__()
        blocks: list[nn.Module] = []
        d = n_in
        for h in layers:
            blocks += [nn.Linear(d, h), nn.BatchNorm1d(h), nn.GELU()]
            d = h
        blocks.append(nn.Linear(d, 1))
        self.net = nn.Sequential(*blocks)
        self.register_buffer("zhat_scale", torch.tensor(float(zhat_scale)))

    def forward(self, z: torch.Tensor) -> torch.Tensor:
        return self.net(z).squeeze(-1) * self.zhat_scale


def cmm_loss(model: nn.Module, x: torch.Tensor, r: torch.Tensor, mask: torch.Tensor, y: torch.Tensor,
             l1_penalty: float = L1_PENALTY, loss_kind: str = "mse") -> torch.Tensor:
    """📖 p4: MSE(标签, CMM 信号); 可选 L1 (默认 0)。

    loss_kind:
      - "mse"  (论文字面, 默认): mean((y − CMM)²), CMM 为原始加权平均日对数收益 (M2 选项 a)
      - "corr" (A8 消融 M2b): 先把 CMM 在 batch 内 z-score 再做 MSE, 等价于最大化 batch 内相关 (尺度无关);
               只作对照, 不入 standard
    """
    zhat = model(x)
    pred = cmm_signal(zhat, r, mask)
    if loss_kind == "corr":
        pred = (pred - pred.mean()) / (pred.std(unbiased=False) + 1e-12)
        y = (y - y.mean()) / (y.std(unbiased=False) + 1e-12)
    elif loss_kind != "mse":
        raise ValueError(f"未知 loss_kind={loss_kind!r}")
    loss = torch.mean((y - pred) ** 2)
    if l1_penalty > 0:
        loss = loss + l1_penalty * sum(p.abs().sum() for n, p in model.named_parameters() if n.endswith("weight"))
    return loss


# ---------------------------------------------------------------------------
# 批次 (vintage) 契约 — SPEC.3.4 VINTAGES / M9
# ---------------------------------------------------------------------------
def vintage_cutoffs(last_signal_month: str | pd.Period) -> list[pd.Period]:
    """标签截止月序列: 2009-12, 2011-12, ... ≤ last_signal_month。"""
    last = pd.Period(last_signal_month, freq="M")
    c = pd.Period(FIRST_LABEL_CUTOFF, freq="M")
    out: list[pd.Period] = []
    while c <= last:
        out.append(c)
        c = c + REFIT_EVERY_MONTHS
    return out


def vintage_dirname(cutoff: pd.Period) -> str:
    return f"vintage_{cutoff.strftime('%Y-%m')}"


def parse_vintage_dirname(name: str) -> pd.Period | None:
    if not name.startswith("vintage_"):
        return None
    try:
        return pd.Period(name[len("vintage_"):], freq="M")
    except Exception:  # noqa: BLE001
        return None


def select_vintage(T: pd.Timestamp, cutoffs: list[pd.Period]) -> pd.Period | None:
    """信号日 T 只能用 label_cutoff ≤ T 所在月 的最新批次 (M9)。"""
    tp = pd.Period(pd.Timestamp(T), freq="M")
    eligible = [c for c in cutoffs if c <= tp]
    return max(eligible) if eligible else None


def training_month_range(cutoff: pd.Period) -> tuple[pd.Period, pd.Period]:
    """批次 cutoff 的训练信号月区间: [TRAIN_START, cutoff − 1 月] (标签月 ≤ cutoff)。"""
    return pd.Period(TRAIN_START_MONTH, freq="M"), cutoff - 1


def split_train_val(months: list[pd.Period]) -> tuple[list[pd.Period], list[pd.Period]]:
    """📖 p4: 估计窗内最后 30% 月份做验证 (按月切, 不打散)。"""
    n = len(months)
    n_val = max(1, int(round(n * VALIDATION_SHARE)))
    return months[: n - n_val], months[n - n_val:]


# ---------------------------------------------------------------------------
# 代码指纹 (pack / checkpoint 身份的一部分)
# ---------------------------------------------------------------------------
def code_sha256(extra: tuple[Path, ...] = ()) -> dict[str, str]:
    here = Path(__file__).resolve()
    paths = (here, here.with_name("feature_r1.py"), here.with_name("train_r1.py"), *extra)
    out: dict[str, str] = {}
    for p in paths:
        if p.is_file():
            out[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


# ---------------------------------------------------------------------------
# SPEC.3.5 ROUND_DIR / PACK_REUSE: 轮次目录与训练 pack 的解析 (纯路径逻辑, 不做 I/O 以外的事)
# ---------------------------------------------------------------------------
PACK_FILENAME = "pack_us_cmm_r3.pt"   # 0.3.0: x = 26 市场 + 50 会计特征, 训练月自 2010-01 (r1/r2 的 pack_us_cmm_r1.pt 不通用); 标签读法在训练装载时施加


def _numbered_rounds(research_dir: Path) -> list[Path]:
    rounds = Path(research_dir) / "rounds"
    cands = [p for p in rounds.glob("r[0-9]*") if p.is_dir() and p.name[1:].isdigit()]
    return sorted(cands, key=lambda p: int(p.name[1:]))


def resolve_round_dir(research_dir: Path) -> Path:
    """SPEC.3.5 ROUND_DIR: `AQH_FACTOR_ROUND_DIR` 显式覆盖 > rounds/ 下编号最大的 r{N} > rounds/r1。"""
    env = os.environ.get("AQH_FACTOR_ROUND_DIR")
    if env:
        return Path(env)
    cands = _numbered_rounds(research_dir)
    return cands[-1] if cands else Path(research_dir) / "rounds" / "r1"


def resolve_pack_path(research_dir: Path, round_dir: Path) -> Path:
    """SPEC.3.5 PACK_REUSE: 当前轮次 cache → 更早轮次 cache (编号降序); 都没有则返回当前轮次路径 (供 build-pack 落盘)。"""
    here = Path(round_dir) / "cache" / PACK_FILENAME
    if here.exists():
        return here
    for p in reversed(_numbered_rounds(research_dir)):
        cand = p / "cache" / PACK_FILENAME
        if cand.exists():
            return cand
    return here
