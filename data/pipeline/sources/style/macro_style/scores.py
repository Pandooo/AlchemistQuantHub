"""六风格得分 (月末 × 股票)。

- 低波红利 / 小微 / 成长 / 价值: 特征按定版方向去极值标准化 → 权重 ∝ 过去 36 个月截面解释力
  (只用已实现收益, 逐月更新; SPEC.4.13 / 4.16 / 4.32) → 加权合成 → 股票范围内等权标准化
  (r6_gap_features.p1_scheme; 价值另见 value_lib.value_score: 银行与非银金融不参与打分, 得分取 0)。
- 国家: 制造业范围内三项特征各自排序标准化后等权 (SPEC.4.33; nation_lib.nation_score)。
- 大市值: Barra 规模暴露在股票范围内等权标准化 (SPEC.4.46; r15_bigcap_style)。

输出 float32, 与研究落盘的 style_score_*.parquet 同一精度。
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import constants as K


def _get(P: dict, key: str) -> pd.DataFrame:
    return P["D"][K.ALIAS.get(key, key)]


def winsor_z(x: pd.DataFrame, mask: pd.DataFrame, k: float = K.WINSOR_MAD) -> pd.DataFrame:
    """截面: 中位数 ± k 倍绝对中位差去极值, 再等权中心化、除以标准差 (style_lib.winsor_z)。"""
    x = x.where(mask)
    med = x.median(axis=1)
    mad = x.sub(med, axis=0).abs().median(axis=1)
    x = x.clip(lower=med - k * mad, upper=med + k * mad, axis=0)
    return x.sub(x.mean(axis=1), axis=0).div(x.std(axis=1).replace(0, np.nan), axis=0)


def standardize(raw: pd.DataFrame, univ: pd.DataFrame) -> pd.DataFrame:
    """股票范围内等权均值 0、等权标准差 1; 范围内缺失填 0, 范围外保持缺失 (SPEC.3 标准化 / 缺失处理)。"""
    raw = raw.where(univ)
    z = raw.sub(raw.mean(axis=1), axis=0).div(raw.std(axis=1).replace(0, np.nan), axis=0)
    return z.fillna(0.0).where(univ)


def feature_z(P: dict, key: str, mask: pd.DataFrame) -> np.ndarray:
    """单个特征的方向化标准分 (float64 数组)。0/1 特征只标准化不去极值 (style_lib.style_scores)。"""
    x = _get(P, key)
    if key in K.BINARY_KEYS:
        xu = x.where(mask)
        zz = xu.sub(xu.mean(axis=1), axis=0).div(xu.std(axis=1).replace(0, np.nan), axis=0)
    else:
        zz = winsor_z(x, mask)
    return (K.SIGN[key] * zz).values.astype(float)


class _Explain:
    """逐月截面: 特征标准分与下一持有期收益的平方根市值加权相关的平方 (= 单变量截面解释力)。"""

    def __init__(self, P: dict):
        self.U = P["univ"].values
        self.R = P["ret"].values.astype(float)
        self.WT = np.sqrt(P["mv"].values.astype(float))

    def r2(self, x: np.ndarray) -> np.ndarray:
        U, y, WT = self.U, self.R, self.WT
        ok = U & ~np.isnan(x) & ~np.isnan(y) & ~np.isnan(WT)
        ww = np.where(ok, WT, 0)
        sw_ = ww.sum(1)
        xm, ym = np.where(ok, x * ww, 0).sum(1) / sw_, np.where(ok, y * ww, 0).sum(1) / sw_
        xc, yc = np.where(ok, x - xm[:, None], 0), np.where(ok, y - ym[:, None], 0)
        return ((xc * yc * ww).sum(1) / np.sqrt((xc ** 2 * ww).sum(1) * (yc ** 2 * ww).sum(1))) ** 2


def rolling_weights(r2s: list[np.ndarray], T: int) -> np.ndarray:
    """第 t 期权重 = 第 t−37 … t−2 期解释力的均值归一 (t−1 期的持有期收益在 t 期末才实现一半, 不用);
    窗口不足 12 期、或任一特征窗口均值非有限、或合计非正时池内等权 (r6_gap_features.w_p1)。"""
    M = np.stack(r2s, axis=1)
    W = np.full((T, len(r2s)), 1.0 / len(r2s))
    for t in range(T):
        idx = np.arange(max(0, t - 1 - K.WEIGHT_WINDOW), t - 1)
        if len(idx) >= K.WEIGHT_MIN_MONTHS:
            m = np.nanmean(M[idx], axis=0)
            if np.isfinite(m).all() and m.sum() > 0:
                W[t] = m / m.sum()
    return W


def pooled(Zs: list[np.ndarray], W: np.ndarray) -> np.ndarray:
    """有值特征按权重归一加权; 有值特征不足 1/3 记缺失 (r6_gap_features.pooled)。"""
    T = Zs[0].shape[0]
    Zs = np.stack(Zs)
    Wt = W.T
    ok = ~np.isnan(Zs)
    num, den = np.where(ok, Zs * Wt[:, :, None], 0).sum(0), np.where(ok, Wt[:, :, None], 0).sum(0)
    assert Wt.shape[1] == T
    return np.where((den > 1e-12) & (ok.sum(0) >= math.ceil(len(Zs) / K.POOL_MIN_FRAC_DEN)), num / np.where(den > 1e-12, den, 1), np.nan)


def rank_z(x: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """逐期在 mask 内取百分位秩, 再中心化、除以标准差 (nation_lib.rank_z)。"""
    out = np.full(x.shape, np.nan)
    for t in range(x.shape[0]):
        m = mask[t] & ~np.isnan(x[t])
        if m.sum() > 1:
            r = pd.Series(x[t][m]).rank(pct=True).values
            out[t][m] = (r - r.mean()) / r.std()
    return out


def style_scores(P: dict, log=print) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    """→ (六风格得分 float32, 四个加权风格的逐月特征权重)。"""
    sig, cols, univ = P["sig"], P["cols"], P["univ"]
    T = len(sig)
    ex = _Explain(P)
    fin = pd.DataFrame(np.isin(P["ind"].values, K.FIN_INDUSTRIES), index=sig, columns=cols)
    masks = {"lvd": univ, "micro": univ, "growth": univ, "valq": univ & ~fin}
    S, Wout = {}, {}
    for s in ("lvd", "micro", "valq", "growth"):
        ks = K.POOL[s]
        Zs = [feature_z(P, k, masks[s]) for k in ks]
        W = rolling_weights([ex.r2(z) for z in Zs], T)
        raw = pd.DataFrame(pooled(Zs, W), index=sig, columns=cols)
        S[s] = standardize(raw, univ).astype("float32")
        Wout[s] = pd.DataFrame(W, index=sig, columns=list(ks))
        log(f"[score] {K.STYLE_CN[s]}: {len(ks)} 个特征")
    U, ind = univ.values, P["ind"].values
    manuU = np.isin(ind, K.MANUFACTURING) & U
    zs = [np.nan_to_num(rank_z(np.where(manuU, P["D"][k].values, np.nan), manuU)) for k in ("N1", "N2", "N3")]
    raw = pd.DataFrame(np.where(manuU, np.mean(zs, axis=0), np.nan), index=sig, columns=cols)
    S["nation"] = standardize(raw, univ).astype("float32")            # 制造业之外与缺失 → 中性值 0
    S["big"] = standardize(P["D"]["M1"], univ).astype("float32")      # 流通市值越大越高
    log("[score] 国家、大市值")
    return {s: S[s] for s in K.STYLES}, Wout
