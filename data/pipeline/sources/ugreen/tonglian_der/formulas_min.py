"""通联 DER 分钟线类公式 (研究项目 factor/panyue/tonglian_factors §13.5 反推所得, 管线 build_min 逐日调用)。

输入 d (build_min.day_inputs 组装; 研究实验台 der_lab.Lab.day 同构): o h l c v a n = 标的 × 240 根米筐 1 分钟线 (09:31..15:00, 首根含开盘集合竞价, 末根 = 收盘集合竞价);
日线 open close high low prev_close volume total_turnover; 流通股本 shares_circulation_a; 开盘集合竞价量 oa_v (米筐 open_auction);
昨日成交量 prev_volume。

★ 已确认的通联口径 (2026-11-22, 6 个抽样日):
- 分钟收益 = 单根 K 线 收盘 / 开盘 − 1 (不是相邻收盘), 首根保留 (开盘价 = 集合竞价价)
- 时段 [a,b] 两端都含 (BCVP [14:55,15:00] = 6 根); 量纲按字典「乘以1e8 / 1e4」
- 高阶矩: 偏度 = c3 / c2^1.5, 峰度 = c4 / c2 (不是标准化峰度); 特质 = 对流通市值加权市场分钟收益回归残差
- 深市开盘价通联取的是 09:30 后最初一两秒的成交价 (非集合竞价价), 依赖开盘价的列在深市有系统偏差, 无法精确复现

STATUS: ok = 抽样日截面秩相关中位 ≥ 0.95; partial = 结构已定但 < 0.95; todo = 未破。
"""
from __future__ import annotations

import numpy as np

# ---------------- 基础量 ----------------
def r_co(d):
    """单根 K 线收益 c/o − 1。"""
    return d["c"] / d["o"] - 1


def r_cc(d):
    """相邻收盘收益, 首根对开盘价。"""
    c = d["c"]
    r = np.full_like(c, np.nan)
    r[:, 1:] = c[:, 1:] / c[:, :-1] - 1
    r[:, 0] = c[:, 0] / d["open"] - 1
    return r


def v_cont(d):
    """连续竞价量: 首根扣开盘竞价量, 末根 (收盘竞价) 记 0。"""
    v = d["v"].copy()
    v[:, 0] = v[:, 0] - np.nan_to_num(d["oa_v"])
    v[:, -1] = 0
    return v


def win(d, a, b, v=None):
    return np.nansum((d["v"] if v is None else v)[:, a:b], 1)


def rowcorr(x, y, mask=None, min_n=3):
    if mask is not None:
        x = np.where(mask, x, np.nan)
        y = np.where(mask, y, np.nan)
    m = np.isfinite(x) & np.isfinite(y)
    n = m.sum(1)
    x = np.where(m, x, np.nan)
    y = np.where(m, y, np.nan)
    xc = x - np.nanmean(x, 1, keepdims=True)
    yc = y - np.nanmean(y, 1, keepdims=True)
    r = np.nansum(xc * yc, 1) / np.sqrt(np.nansum(xc**2, 1) * np.nansum(yc**2, 1))
    return np.where(n >= min_n, r, np.nan)


def _lag(a):
    out = np.full_like(a, np.nan)
    out[:, 1:] = a[:, :-1]
    return out


def _diff(a):
    return np.c_[np.full(a.shape[0], np.nan), np.diff(a, axis=1)]


def lead_corr(x, y, sx, sy=None, min_n=3):
    """先 x 后 y: x_{t-1} 满足符号 sx (且 y_t 满足 sy) 的样本上 corr(x_{t-1}, y_t)。"""
    xl = _lag(x)
    cx = xl > 0 if sx > 0 else xl < 0
    cy = np.ones_like(cx, bool) if sy is None else (y > 0 if sy > 0 else y < 0)
    return rowcorr(xl, y, cx & cy, min_n)


def cmom(x, k):
    mu = np.nanmean(x, 1, keepdims=True)
    return np.nanmean((x - mu) ** k, 1)


def mkt_cap(d, r):
    cap = d["close"] * d["shares_circulation_a"]
    cap = np.where(np.isfinite(cap), cap, 0)
    return np.nansum(r * cap[:, None], 0) / np.nansum(np.where(np.isfinite(r), cap[:, None], 0), 0)


def capm_resid(d):
    r = r_co(d)
    m = mkt_cap(d, r)
    rc = r - np.nanmean(r, 1, keepdims=True)
    mc = m - np.nanmean(m)
    b = np.nansum(rc * mc[None, :], 1) / np.nansum(mc**2)
    return r - np.nanmean(r, 1, keepdims=True) - b[:, None] * mc[None, :]


def path_inner(d):
    o, h, l, c = d["o"], d["h"], d["l"], d["c"]
    return np.nansum(np.minimum(np.abs(o - h) + np.abs(h - l) + np.abs(l - c), np.abs(o - l) + np.abs(l - h) + np.abs(h - c)), 1)


def entropy(x):
    p = x / np.nansum(x, 1, keepdims=True)
    return -np.nansum(p * np.log(np.where(p > 0, p, 1)), 1)


def peaks_local(v, z=1.0):
    mu = np.nanmean(v, 1, keepdims=True)
    sd = np.nanstd(v, 1, keepdims=True)
    loc = (v[:, 1:-1] > v[:, :-2]) & (v[:, 1:-1] > v[:, 2:])
    return np.nansum(loc & (v[:, 1:-1] > mu + z * sd), 1).astype(float)


def semi_up(d):
    r = r_co(d)
    return np.nansum(np.where(r > 0, r**2, 0), 1) / np.nansum(r**2, 1)


def body_ratio(d):
    rng = d["h"] - d["l"]
    return np.where(rng > 0, (d["c"] - d["o"]) / rng, np.nan)


def vshare_mid(d, cond):
    """第 2 ~ 239 根 (去掉首根含开盘竞价、末根收盘竞价) 中满足条件的 K 线成交量 ÷ 全天成交量。"""
    m = np.zeros_like(d["v"], bool)
    m[:, 1:239] = True
    return np.nansum(np.where(np.nan_to_num(cond).astype(bool) & m, d["v"], 0), 1) / d["volume"]


def mvwap(d):
    return d["a"] / np.where(d["v"] > 0, d["v"], np.nan)


def apt_min(d):
    """分钟平均单笔成交额 = 成交额 / 笔数 (米筐分钟笔数 2020~2021 年基本为空 → 空值)。"""
    return d["a"] / np.where(d["n"] > 0, d["n"], np.nan)


def top_q(x, q):
    return x >= np.nanquantile(x, q, axis=1, keepdims=True)


def _has_n(d):
    return np.nansum(d["n"], 1) > 0


def var_ratio(x, k):
    n = x.shape[1] // k * k
    xk = x[:, :n].reshape(x.shape[0], -1, k).sum(2)
    return np.nanvar(xk, 1) / (k * np.nanvar(x, 1))


def r_cc0(d):
    """相邻收盘收益, 首根对开盘价 (同 r_cc)。"""
    return r_cc(d)


SH = "shares_circulation_a"

# col: (status, 抽样日秩相关中位, 公式)
def intraday_momentum(d):
    """隔夜 + 第 1~4 小时收益的固定加权和 [拟合值: 6 个抽样日全样本 OLS, R² 0.9994] (SPEC §13.12)。"""
    c = d["c"]
    pts = [d["prev_close"], d["open"], c[:, 59], c[:, 119], c[:, 179], c[:, 239]]
    w = (-0.476, -0.588, 0.76, 1.5, 1.0)
    return sum(w[i] * (pts[i + 1] / pts[i] - 1) for i in range(5))


def cons_share(d, flat: bool, mid: bool):
    """实体 ÷ 振幅 ≥ 95% 的 K 线 (flat=True 时一字 K 线也算) 成交量 ÷ 全天成交量; mid=True 只看第 2~239 根。"""
    cons = np.abs(np.nan_to_num(body_ratio(d))) >= 0.95
    if flat:
        cons |= (d["h"] - d["l"]) == 0
    m = np.zeros_like(d["v"], bool)
    m[:, 1:239 if mid else 240] = True
    if not mid:
        m[:, 0] = True
    return np.nansum(np.where(cons & m, d["v"], 0), 1) / d["volume"]


def active_sell_open(d):
    """开盘 30 根: −Σ 成交量 × 主动买比例 ÷ 同时段量; 主动买比例 = 0.5·Φ(r ÷ 全天 r 标准差) + 0.5·(实体 ÷ 振幅 × 0.5 + 0.5)。"""
    from scipy.special import ndtr

    r = r_co(d)
    rng = d["h"] - d["l"]
    body = np.where(rng > 0, (d["c"] - d["o"]) / np.where(rng > 0, rng, 1) * 0.5 + 0.5, 0.5)
    b = 0.5 * ndtr(r / np.nanstd(r, 1, keepdims=True)) + 0.5 * body
    return -np.nansum((d["v"] * b)[:, :30], 1) / np.nansum(d["v"][:, :30], 1)


def apt_q50_mean(d):
    apt = np.where(_has_n(d)[:, None], apt_min(d), np.nan)
    return np.nanquantile(apt, 0.5, axis=1) / np.nanmean(apt, 1)


# 2026-11-23 C 组 (SPEC §13.12) 新增的列; build_min.extend_columns 原地扩列只算这些 + 改口径的列
C_GROUP_NEW = ("INTRADAY_MOMENTUM", "TCV", "TCV_L", "VWPIN", "ACTIVE_SELL_OPEN", "D_N_SD", "D_MTS", "D_R_MEAN", "D_APT_Q50_MEAN", "D_AMIHUD")


FORMULAS = {
    # ---- T1 相关 ----
    "INTRADAY_CORR": ("ok", 0.997, lambda d: rowcorr(d["c"], d["v"])),
    "RV_CORR": ("ok", 0.971, lambda d: rowcorr(r_co(d), v_cont(d))),
    "INTRADAY_BETA": ("partial", 0.934, lambda d: rowcorr(r_co(d), np.broadcast_to(mkt_cap(d, r_co(d)), d["c"].shape))),
    "DP_POS_P_CORR": ("partial", 0.757, lambda d: lead_corr(_diff(d["c"]), d["c"], 1)),
    "DP_NEG_P_CORR": ("partial", 0.751, lambda d: lead_corr(_diff(d["c"]), d["c"], -1)),
    "DP_POS_DP_POS_CORR": ("partial", 0.914, lambda d: lead_corr(_diff(d["c"]), _diff(d["c"]), 1, 1)),
    "DP_NEG_DP_NEG_CORR": ("partial", 0.844, lambda d: lead_corr(_diff(d["c"]), _diff(d["c"]), -1, -1)),
    "DV_POS_V_CORR": ("partial", 0.917, lambda d: lead_corr(_diff(d["v"]), d["v"], 1)),
    "DV_NEG_V_CORR": ("ok", 0.982, lambda d: lead_corr(_diff(d["v"]), d["v"], -1)),
    "DV_POS_DV_POS_CORR": ("ok", 0.952, lambda d: lead_corr(_diff(d["v"]), _diff(d["v"]), 1, 1, 2)),
    "DV_POS_DV_NEG_CORR": ("partial", 0.918, lambda d: lead_corr(_diff(d["v"]), _diff(d["v"]), 1, -1, 2)),
    "DV_NEG_DV_NEG_CORR": ("partial", 0.949, lambda d: lead_corr(_diff(d["v"]), _diff(d["v"]), -1, -1, 2)),
    "DV_NEG_DV_POS_CORR": ("ok", 0.982, lambda d: lead_corr(_diff(d["v"]), _diff(d["v"]), -1, 1, 2)),
    "DV_POS_DP_POS_CORR": ("partial", 0.878, lambda d: lead_corr(_diff(d["v"]), _diff(d["c"]), 1, 1, 2)),
    "DV_POS_DP_NEG_CORR": ("partial", 0.831, lambda d: lead_corr(_diff(d["v"]), _diff(d["c"]), 1, -1, 2)),
    "DV_NEG_DP_POS_CORR": ("partial", 0.946, lambda d: lead_corr(_diff(d["v"]), _diff(d["c"]), -1, 1)),
    "DV_NEG_DP_NEG_CORR": ("partial", 0.940, lambda d: lead_corr(_diff(d["v"]), _diff(d["c"]), -1, -1, 2)),
    # ---- T2 流动性 ----
    "TR_INTRADAY": ("ok", 0.999, lambda d: (d["volume"] - d["oa_v"]) / d[SH]),
    "TR_YESTERDAY": ("ok", 0.9985, lambda d: d["prev_volume"] / d[SH]),
    "TRAJ_LIQ_1": ("ok", 0.9998, lambda d: path_inner(d) / d["total_turnover"] * 1e8),
    "TRAJ_LIQ": ("partial", 0.858, lambda d: path_inner(d) / d["close"] / d["volume"]),
    "TR_0H": ("ok", 0.98, lambda d: d["oa_v"] / d[SH] * 1e4),
    "TR_1H": ("ok", 0.999, lambda d: win(d, 0, 60, v_cont(d)) / d[SH] * 1e4),
    "TR_2H": ("ok", 0.999, lambda d: win(d, 60, 120) / d[SH] * 1e4),
    "TR_3H": ("ok", 0.999, lambda d: win(d, 120, 180) / d[SH] * 1e4),
    "TR_4H": ("ok", 0.999, lambda d: win(d, 180, 240) / d[SH] * 1e4),
    # ---- T4 动量 ----
    "RET_INTRADAY": ("ok", 0.988, lambda d: d["close"] / d["open"] - 1),
    "RET_AM": ("ok", 1.000, lambda d: d["c"][:, 119] / d["prev_close"] - 1),
    "RET_PM": ("ok", 1.000, lambda d: d["c"][:, 239] / d["c"][:, 119] - 1),
    "INTRADAY_MOMENTUM_0H": ("partial", 0.947, lambda d: d["open"] / d["prev_close"] - 1),
    "INTRADAY_MOMENTUM_1H": ("ok", 0.979, lambda d: d["c"][:, 59] / d["open"] - 1),
    "INTRADAY_MOMENTUM_2H": ("ok", 1.000, lambda d: d["c"][:, 119] / d["c"][:, 59] - 1),
    "INTRADAY_MOMENTUM_3H": ("ok", 1.000, lambda d: d["c"][:, 179] / d["c"][:, 119] - 1),
    "INTRADAY_MOMENTUM_4H": ("ok", 0.999, lambda d: d["c"][:, 239] / d["c"][:, 179] - 1),
    "IMPROVED_REVERSE": ("ok", 0.9999, lambda d: d["c"][:, 239] / d["c"][:, 29] - 1),
    "OVP": ("ok", 0.973, lambda d: (d["open"] / d["prev_close"] - 1) - (d["close"] / d["c"][:, 119] - 1)),
    "REVERSE_VOLUME": ("ok", 0.9545, lambda d: np.nansum(r_co(d) * d["v"], 1) / np.nansum(d["v"], 1) * 1e4),
    "OV_INTRADAY_REVERSE": ("partial", 0.845, lambda d: (d["close"] / d["c"][:, 29] - 1) + (d["open"] / d["prev_close"] - 1)),
    "REVERSE_VOLUME_CUT": ("partial", 0.881, lambda d: (lambda r, v: np.nansum(np.where(v >= np.nanquantile(v, .8, axis=1, keepdims=True), r, 0), 1))(r_cc(d), d["v"])),
    "INTRADAY_MOMENTUM": ("ok", 0.9996, intraday_momentum),   # [拟合值] 权重; 原「收盘 ÷ 11:30 收盘 − 1」占位 0.663
    "REVERSE_STRUCTURE": ("todo", 0.616, None),
    # ---- T5 ----
    "APB_1D": ("ok", 0.9993, lambda d: np.log(np.nanmean(mvwap(d), 1) / (d["total_turnover"] / d["volume"])) * 1e8),
    "VWAP_1D": ("ok", 1.000, lambda d: d["total_turnover"] / d["volume"]),
    "ARPP_1D": ("ok", 0.9993, lambda d: (np.nanmean(d["c"], 1) - d["low"]) / (d["high"] - d["low"])),
    # ---- T6 波动 ----
    "RVOL": ("ok", 0.9875, lambda d: np.nanstd(r_co(d), 1) * 1e8),
    "PROFIT_WAVE": ("ok", 0.987, lambda d: np.nanstd(r_co(d), 1)),
    "RSKEW": ("partial", 0.875, lambda d: cmom(r_co(d), 3) / cmom(r_co(d), 2) ** 1.5),
    "RKURT": ("partial", 0.941, lambda d: cmom(r_co(d), 4) / cmom(r_co(d), 2) * 1e8),
    "UP_VOL_RATIO": ("partial", 0.930, semi_up),
    "DOWN_VOL_RATIO": ("partial", 0.930, lambda d: 1 - semi_up(d)),
    "RSJ_RATIO": ("partial", 0.930, lambda d: 2 * semi_up(d) - 1),
    "IVOL_MIN": ("ok", 0.985, lambda d: np.nanstd(capm_resid(d), 1) * 1e4),
    "ISKEW_MIN": ("partial", 0.847, lambda d: cmom(capm_resid(d), 3) / cmom(capm_resid(d), 2) ** 1.5),
    "IKURT_MIN": ("partial", 0.933, lambda d: cmom(capm_resid(d), 4) / cmom(capm_resid(d), 2) * 1e4),
    "VVOL": ("ok", 0.9996, lambda d: np.nanstd(d["v"], 1)),
    "VSKEW": ("ok", 0.956, lambda d: cmom(d["v"], 3) / cmom(d["v"], 2) ** 1.5),
    "VKURT": ("ok", 0.994, lambda d: cmom(d["v"], 4) / cmom(d["v"], 2)),
    "TRVOL": ("ok", 0.998, lambda d: np.nanstd(d["v"] / d[SH][:, None], 1) * 1e8),
    "TRSKEW": ("ok", 0.956, lambda d: cmom(d["v"], 3) / cmom(d["v"], 2) ** 1.5),
    "TRKURT": ("ok", 0.988, lambda d: cmom(d["v"] / d[SH][:, None], 4) / cmom(d["v"] / d[SH][:, None], 2) * 1e8),
    "AMP_VOLATILITY": ("ok", 0.994, lambda d: np.nanstd((d["h"] - d["l"]) / d["o"], 1) * 1e4),
    "VWCR": ("ok", 0.997, lambda d: np.nansum(d["c"] * d["v"], 1) / np.nansum(d["v"], 1) / np.nanmean(d["c"], 1) * 1e4),
    "VWCE": ("ok", 0.989, lambda d: entropy(d["a"])),
    "VWTE": ("ok", 0.998, lambda d: entropy(d["v"]) * 1e4),
    "VOLUME_PEAK_COUNT": ("ok", 0.956, lambda d: peaks_local(d["v"], 1.0)),
    "VWCS": ("partial", 0.856, lambda d: cmom(d["c"], 3) / cmom(d["c"], 2) ** 1.5),
    "FUZZY_VOV": ("partial", 0.852, None),
    "VARIANCE_RATIO": ("todo", 0.751, None),
    "RESILIENCY": ("todo", np.nan, None),
    # ---- T7 量比 ----
    "OCVP": ("ok", 0.962, lambda d: d["oa_v"] / d["volume"] * 1e4),
    "BCVP": ("ok", 1.000, lambda d: win(d, 234, 240) / d["volume"] * 1e4),
    "BCVP15MIN": ("ok", 0.971, lambda d: win(d, 221, 240) / d["volume"] * 1e4),
    "OPEN_VOLUME_RATE": ("ok", 1.000, lambda d: win(d, 0, 10) / d["volume"]),
    "CLOSE_VOLUME_RATE": ("ok", 0.996, lambda d: win(d, 210, 240) / d["volume"]),
    "ECV": ("ok", 0.981, lambda d: np.nansum(np.where(np.abs(d["c"] - d["o"]) <= 0.1 * (d["h"] - d["l"]), d["v"], 0), 1) / np.nansum(d["v"], 1)),
    "OBCVP_ORI": ("partial", 0.909, lambda d: d["oa_v"] * win(d, 234, 240) / d["volume"] ** 2),
    "PCV": ("partial", 0.853, lambda d: np.nansum(np.where((d["c"] > d["o"]) & (d["c"] > np.c_[d["open"], d["c"][:, :-1]]), d["v"], 0), 1) / d["volume"]),
    "NCV": ("partial", 0.838, lambda d: np.nansum(np.where((d["c"] < d["o"]) & (d["c"] < np.c_[d["open"], d["c"][:, :-1]]), d["v"], 0), 1) / d["volume"]),
    "TCV": ("ok", 0.991, lambda d: 1 - cons_share(d, flat=False, mid=True)),   # = 1 − PCV_GE − NCV_GE (真值层恒等)
    "TCV_L": ("ok", 0.995, lambda d: 1 - cons_share(d, flat=True, mid=False)),   # 一字 K 线也算一致
    "PCV_GE": ("ok", 0.99, lambda d: vshare_mid(d, body_ratio(d) >= 0.95)),   # 2022+ 抽样日逐值精确命中 86~90%
    "NCV_GE": ("ok", 0.99, lambda d: vshare_mid(d, -body_ratio(d) >= 0.95)),
    "VOLUME_RATIO": ("ok", 1.000, lambda d: win(d, 0, 30) / win(d, 120, 150)),   # 上午 / 下午开盘半小时量比 (= H2L MOVP 的日值)
    # 主动方 (C 组 2026-11-23): 通联用分钟线估计主动方向 (逐笔委托号法反而只有 0.54); BUY / SELL_ACTIVE_RATE 由 B 组按第一层逐分钟主动量破 (见 l2_cagg/der.py)
    "ACTIVE_SELL_OPEN": ("partial", 0.802, active_sell_open),   # 6 个抽样日 0.819, 195 天 0.802
    "ACTIVE_BUY_CLOSE": ("todo", 0.634, None),
    "VWPIN": ("partial", 0.927, lambda d: np.nansum(np.abs(r_co(d)) ** 6 * d["v"], 1) / np.nansum(d["v"], 1) * 1e16),   # 经验近似, 结构未定
    # ---- 快照 + 分钟线 资金流 (米筐分钟笔数; 2020~2021 年无笔数 → 空) ----
    "NET_INFLOW_L_RATIO": ("partial", 0.926, lambda d: np.where(_has_n(d), np.nansum(np.where(top_q(apt_min(d), .8) & (r_co(d) > 0), d["a"], 0)
                                                                - np.where(top_q(apt_min(d), .8) & (r_co(d) < 0), d["a"], 0), 1) / np.nansum(d["a"], 1), np.nan)),
    "MOM_L": ("partial", 0.937, lambda d: np.where(_has_n(d), np.nansum(np.where(top_q(apt_min(d), .7), r_co(d), 0), 1), np.nan)),
    # ---- H2L 直接日值 (D_ 前缀; 对 H2L 真值核, 见 SPEC §13.8) ----
    "D_AOVP5": ("ok", 1.000, lambda d: win(d, 0, 5) / d["volume"]),
    "D_MTE": ("ok", 0.973, lambda d: np.where(_has_n(d), rowcorr(apt_min(d), d["c"]), np.nan)),
    "D_RVOLC": ("ok", 0.979, lambda d: np.nansum(np.where(top_q(d["v"], .8), r_co(d), 0), 1)),
    "D_UPP": ("ok", 0.953, lambda d: np.sqrt(np.nansum(d["v"] * np.where(r_cc(d) > 0, r_cc(d) ** 2, 0), 1) / np.nansum(d["v"], 1))),
    "D_VOLL": ("partial", 0.944, lambda d: np.nanstd(np.where(top_q(d["v"], .9), r_co(d), np.nan), 1)),
    "D_VR30": ("partial", 0.932, lambda d: var_ratio(d["v"], 30)),
    "D_CORR_VPL": ("partial", 0.868, lambda d: rowcorr(d["c"], d["v"], top_q(d["v"], .5))),
    "D_ISKEW_CO": ("partial", 0.871, lambda d: cmom(r_co(d), 3) / cmom(r_co(d), 2)),
    "D_TRP0": ("partial", 0.835, lambda d: d["oa_v"] / d["volume"]),
    "D_TRP2": ("partial", 0.850, lambda d: win(d, 60, 120) / d["volume"]),
    # ---- C 组 (SPEC §13.12) 新日值; 依赖分钟笔数的 2020~2021 年为空 ----
    "D_N_SD": ("ok", 0.9967, lambda d: np.where(_has_n(d), np.nanstd(d["n"], 1), np.nan)),          # APD_STD = cv20
    "D_MTS": ("ok", 0.9636, lambda d: np.where(_has_n(d), rowcorr(apt_min(d), d["v"]), np.nan)),   # MINTVAL_MTS = r20m
    "D_R_MEAN": ("ok", 0.954, lambda d: np.nanmean(r_co(d), 1)),                                    # GMM_MEAN = r20m (GMM_DMEAN 近似同式)
    "D_APT_Q50_MEAN": ("partial", 0.8765, apt_q50_mean),                                            # MINTVAL_QUA = r20m
    "D_AMIHUD": ("partial", 0.938, lambda d: np.abs(d["close"] / d["open"] - 1) / d["total_turnover"]),   # BUY / SELL_ILLIQ = 40 日均值 (快照层列的近似)
}
