"""通联 C 组 (分钟线类 DER + H2L 低一致度) 反推结果 — 任务书 crack_briefs.md「C 组」, 2026-11-23。

输入 d 与 data/pipeline/sources/ugreen/tonglian_der/formulas_min.py 同构 (build_min.day_inputs / der_lab.Lab.day):
  o h l c v a n = 标的 × 240 根米筐 1 分钟线 (09:31..15:00, 首根含开盘集合竞价, 末根 = 收盘集合竞价);
  日线 open close high low prev_close volume total_turnover; 流通股本 shares_circulation_a; 开盘集合竞价量 oa_v。

FORMULAS = {列名: (状态, 抽样日 / 采样月截面秩相关中位数, 日值函数 d -> 标的数组)}; 状态 ok ≥ 0.95 / partial 0.80~0.95 / todo < 0.80。
H2L 列另见 H2L = {列名: (状态, 秩相关, 日值名, 滚动变换)}; 日值以 D_ 前缀登记 (SPEC §13.8)。
主会话照搬时: DER 段并入 formulas_min.FORMULAS; H2L 日值并入同文件 D_ 段, 变换写入 _factor_specs。
"""
from __future__ import annotations

import numpy as np
from scipy.stats import norm

from data.pipeline.sources.ugreen.tonglian_der.formulas_min import body_ratio, r_co, rowcorr  # noqa: F401


# ---------------- DER 分钟线 (6 个抽样日 2020-01-14 … 2025-03-17) ----------------
def intraday_momentum(d):
    """隔夜 + 第 1~4 小时收益的固定加权和 (权重对 6 天全样本 OLS, R² 0.9994; 取整权重 −0.5/−0.6/0.75/1.5/1.0 秩相关 0.9995)。"""
    c = d["c"]
    pts = [d["prev_close"], d["open"], c[:, 59], c[:, 119], c[:, 179], c[:, 239]]
    w = (-0.476, -0.588, 0.76, 1.5, 1.0)
    return sum(w[i] * (pts[i + 1] / pts[i] - 1) for i in range(5))


def _cons_share(d, flat: bool, mid: bool):
    """实体占振幅 ≥ 95% 的 K 线 (可选: 一字 K 线也算) 成交量 ÷ 全天成交量。mid=True 只看第 2~239 根。"""
    br = body_ratio(d)
    cons = np.abs(np.nan_to_num(br)) >= 0.95
    if flat:
        cons |= (d["h"] - d["l"]) == 0
    m = np.zeros_like(d["v"], bool)
    m[:, 1:239 if mid else 240] = True
    if not mid:
        m[:, 0] = True
    return np.nansum(np.where(cons & m, d["v"], 0), 1) / d["volume"]


def tcv(d):
    """= 1 − PCV_GE − NCV_GE (真值层逐值恒等, 误差 0)。"""
    return 1 - _cons_share(d, flat=False, mid=True)


def tcv_l(d):
    """全部 240 根; 一字 K 线 (最高 = 最低) 也算一致。"""
    return 1 - _cons_share(d, flat=True, mid=False)


def _bvc_buy(d):
    r = r_co(d)
    return norm.cdf(r / np.nanstd(r, 1, keepdims=True))


def _body_buy(d):
    rng = d["h"] - d["l"]
    return np.where(rng > 0, (d["c"] - d["o"]) / np.where(rng > 0, rng, 1) * 0.5 + 0.5, 0.5)


def active_sell_open(d):
    """开盘 30 根: −(估计主动买量 ÷ 同时段量); 主动买比例 = 正态切分 (BVC) 与 K 线实体位置的平均。只到近似。"""
    b = 0.5 * _bvc_buy(d) + 0.5 * _body_buy(d)
    return -np.nansum((d["v"] * b)[:, :30], 1) / np.nansum(d["v"][:, :30], 1)


def vwpin(d):
    """成交量加权的分钟收益六次方均值 (经验近似; 对数回归指数不稳定, 结构未定)。"""
    return np.nansum(np.abs(r_co(d)) ** 6 * d["v"], 1) / np.nansum(d["v"], 1) * 1e16


FORMULAS = {
    "INTRADAY_MOMENTUM": ("ok", 0.9996, intraday_momentum),
    "TCV": ("ok", 0.9911, tcv),
    "TCV_L": ("ok", 0.9908, tcv_l),
    "VWPIN": ("partial", 0.938, vwpin),
    "ACTIVE_SELL_OPEN": ("partial", 0.819, active_sell_open),
    # 以下未破 (秩相关为最佳候选): 公式见 crack_C.csv 的 note
    "ACTIVE_BUY_CLOSE": ("todo", 0.634, None),
    "VARIANCE_RATIO": ("todo", 0.751, None),
    "REVERSE_STRUCTURE": ("todo", 0.636, None),
    "DP_POS_P_CORR": ("todo", 0.7714, None),   # 序列前补开盘价最好; 快照分钟线复算不升
    "DP_NEG_P_CORR": ("todo", 0.7801, None),
}

# ---------------- H2L (10 个采样月逐日, 对 H2L 真值 |秩相关| 中位; 宽表 = 日期 × 标的) ----------------
def _r20(w, minp=10):
    return w.rolling(20, min_periods=minp).mean()


def cs_logresid(y, x):
    """逐日横截面 OLS: log(y) = a + b·log(x) + e, 返回残差 e (宽表)。"""
    import pandas as pd

    out = {}
    for d in y.index:
        a = np.log(y.loc[d].where(y.loc[d] > 0))
        b = np.log(x.loc[d].reindex(a.index).where(x.loc[d] > 0))
        m = a.notna() & b.notna()
        if m.sum() < 100:
            continue
        A = np.c_[b[m].values, np.ones(m.sum())]
        coef = np.linalg.lstsq(A, a[m].values, rcond=None)[0]
        out[d] = pd.Series(a[m].values - A @ coef, index=a[m].index)
    return pd.DataFrame(out).T


def tr_pure(tr_h: dict, k: int):
    """纯净换手 (第 k 小时, 0 = 开盘集合竞价): 先各自 20 日均值, 再 log(第 k 小时换手) 对 log(全天换手) 横截面回归取残差。
    tr_h = {0..4: DER TR_0H..TR_4H 宽表}; 全天换手 = 五段之和。通联值与本残差同号 (k = 1~3) / 反号 (k = 0, 4)。"""
    tot = sum(tr_h[j].fillna(0) for j in range(5))
    return cs_logresid(_r20(tr_h[k]), _r20(tot))


TR_PURE_REFORM_W = (-0.243, -0.213, 1.0, 0.957, -1.209)   # 对 186 个真值日逐日回归的中位权重 (按第 2 小时归一; 逐日变异见 csv)


def tr_pure_reform(tr_h: dict):
    return sum(TR_PURE_REFORM_W[k] * tr_pure(tr_h, k) for k in range(5))


def cdpp(dp_pos_p_corr, dp_neg_p_corr):
    """价格单差分相关合成 = DPP_P_CORR − DPN_P_CORR 的日值差, 20 日均值 (窗口须满 20 天)。上限受两列 DER 的分钟线差异限制。"""
    return (dp_pos_p_corr - dp_neg_p_corr).rolling(20, min_periods=20).mean()


# ---- H2L 日值 (D_ 前缀, 分钟线管线逐日算; 米筐分钟笔数 2020~2021 年为空, 依赖笔数的列这两年缺) ----
def _apt(d):
    n = d["n"]
    has_n = np.nansum(n, 1) > 0
    return np.where((n > 0) & has_n[:, None], d["a"] / np.where(n > 0, n, 1), np.nan)


def d_n_sd(d):
    """分钟成交笔数的日内标准差 (APD_STD 取其 20 日变异系数)。"""
    has_n = np.nansum(d["n"], 1) > 0
    return np.where(has_n, np.nanstd(d["n"], 1), np.nan)


def d_mts(d):
    """corr(分钟平均单笔成交额, 分钟成交量) (主力交易强度)。"""
    return rowcorr(_apt(d), d["v"])


def d_r_mean(d):
    """分钟收益 (收盘 / 开盘 − 1) 的日内均值 (短期跳价均值)。"""
    return np.nanmean(r_co(d), 1)


def d_apt_q50_mean(d):
    """分钟平均单笔成交额的中位数 ÷ 均值 (分位数类, 只到近似)。"""
    apt = _apt(d)
    return np.nanquantile(apt, 0.5, axis=1) / np.nanmean(apt, 1)


def d_ret_apt_top(d, q=0.8):
    """分钟平均单笔成交额前 20% 的分钟收益之和 (单笔成交量结构化动量, 只到近似)。"""
    apt = _apt(d)
    top = apt >= np.nanquantile(apt, q, axis=1, keepdims=True)
    return np.where(np.nansum(d["n"], 1) > 0, np.nansum(np.where(top, r_co(d), 0), 1), np.nan)


def d_amihud(d):
    """|收盘 / 开盘 − 1| ÷ 成交额 (买 / 卖单非流动性的分钟线近似; 原列属快照数据层)。"""
    return np.abs(d["close"] / d["open"] - 1) / d["total_turnover"]


def cv20(w):
    r = w.rolling(20, min_periods=10)
    return r.std() / r.mean().abs()


H2L = {
    # 列: (状态, |秩相关| 全部采样日中位, 实现)
    "APD_STD": ("ok", 0.9967, "cv20(D_N_SD)"),                 # 2022+ 0.997; 原 TRVOL 20 日标准差 0.71
    "MINTVAL_MTS": ("ok", 0.9636, "r20m(D_MTS)"),              # 2022+ 0.963
    "GMM_MEAN": ("ok", 0.954, "r20m(D_R_MEAN)"),               # 2022+ 0.957; 通联值与之反号
    "GMM_DMEAN": ("partial", 0.8436, "r20m(D_R_MEAN)"),        # 真值 ≈ 0.5·GMM_MEAN + c·60 日均值 (R² 0.91), 疑为短期 − 长期 (> 60 日) 均值差, 本地历史不够长未定
    "MINTVAL_QUA": ("partial", 0.8765, "r20m(D_APT_Q50_MEAN)"),
    "RET_APT_C": ("todo", 0.7998, "r20m(D_RET_APT_TOP)"),     # 0.7998 低于近似线, 记未破
    "BUY_ILLIQ": ("partial", 0.938, "rolling(40).mean(D_AMIHUD)"),    # 快照类, 分钟线近似
    "SELL_ILLIQ": ("partial", 0.914, "rolling(40).mean(D_AMIHUD)"),   # 同上
    "TR_PURE_1H": ("ok", 0.9694, "tr_pure(tr_h, 1)"),
    "TR_PURE_2H": ("ok", 0.9841, "tr_pure(tr_h, 2)"),     # 原 D_TRP2 20 日均值 0.848
    "TR_PURE_3H": ("ok", 0.9939, "tr_pure(tr_h, 3)"),
    "TR_PURE_4H": ("partial", 0.941, "tr_pure(tr_h, 4)"),
    "TR_PURE_0H": ("partial", 0.9411, "tr_pure(tr_h, 0)"),   # 现以 OCVP 20 日均值作别名 0.9365, 改用此式略好
    "TR_PURE_REFORM": ("ok", 0.9706, "tr_pure_reform(tr_h)"),
    "CDPP": ("partial", 0.8628, "cdpp(DP_POS_P_CORR, DP_NEG_P_CORR)"),
}
