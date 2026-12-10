"""r17–r19 共用 (总课题 SPEC.4.31): 统一到 7 月底的截断口径; 因子在全市场的月度表现 (秩相关、头尾 10% 超额); 按月滚动的风格标签。
只在延伸模式下使用 (STYLE_LIVE=1): 读延伸面板与延伸因子缓存, 产物落 live/rounds/。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import enh_lib as EL  # noqa: E402
import port_lib as PL  # noqa: E402
from port_lib import CN, STY  # noqa: E402,F401

assert PL.L.LIVE, "r17–r19 用统一到 7 月底的延伸样本: 先设 STYLE_LIVE=1"
CUT = pd.Timestamp("2026-07-31")                       # 数据截止日 (SPEC.4.31)
T0 = EL.T0                                             # 第一个可以选因子的信号月序号 (前 60 个月评估 + 隔一期)
H2 = pd.Timestamp("2021-01-01")                        # 前后两段的分界 (按信号月末)
TOP_PCT, MIN_STOCKS = 0.10, 500
RESID_R2, LAB_WIN = 0.2, 60


def cut_index(sig: pd.DatetimeIndex) -> tuple[int, int]:
    """返回 (信号月末个数 TS, 已实现持有期个数 TR)。TS−1 号截面 (7 月末) 只用于「当前」, 不计收益。"""
    ts = int((sig <= CUT).sum())
    return ts, ts - 1


def factor_monthly(C: PL.Ctx, FA: EL.Factors, TR: int):
    """因子在全市场的月度秩相关、头部 10% 超额、尾部 10% 超额 (相对全市场等权), 各 因子 × 月。与第三轮同一算法, 输入换成排序分位缓存。"""
    F = FA.F
    IC, TOP, BOT = (np.full((F, C.T), np.nan, dtype=np.float32) for _ in range(3))
    for t in range(TR):
        idx = np.flatnonzero(C.U[t] & ~np.isnan(C.RET[t]))
        y = C.RET[t, idx]; ew = y.mean()
        X = FA.R[:, t, idx].astype(np.float32)
        ok = ~np.isnan(X); cnt = ok.sum(axis=1)
        Xr = pd.DataFrame(X).rank(axis=1).values
        yr_full = pd.Series(y).rank().values
        # 秩相关: 每个因子只在它有值的股票上重排收益
        Xz = np.where(ok, Xr, 0.0)
        with np.errstate(invalid="ignore", divide="ignore"):
            for_y = np.where(ok, yr_full[None, :], np.nan)
            yr = pd.DataFrame(for_y).rank(axis=1).values                     # 收益在该因子有值的股票里的名次
            yz = np.where(ok, yr, 0.0)
            mx, my = Xz.sum(axis=1) / cnt, yz.sum(axis=1) / cnt
            cov = (Xz * yz).sum(axis=1) / cnt - mx * my
            vx, vy = (Xz ** 2).sum(axis=1) / cnt - mx ** 2, (yz ** 2).sum(axis=1) / cnt - my ** 2
            ic = cov / np.sqrt(vx * vy)
        # 头尾 10%: 按名次排序后取两端
        order = np.argsort(np.where(ok, Xr, np.inf), axis=1, kind="stable")
        ys = np.where(np.take_along_axis(ok, order, axis=1), y[order], 0.0)
        cs = np.concatenate([np.zeros((F, 1)), np.cumsum(ys, axis=1)], axis=1)
        q = np.maximum((cnt * TOP_PCT).astype(int), 30)
        rows = np.arange(F)
        cnt_c = np.minimum(cnt, cs.shape[1] - 1)
        top = (cs[rows, cnt_c] - cs[rows, np.maximum(cnt_c - q, 0)]) / q - ew
        bot = cs[rows, np.minimum(q, cnt_c)] / q - ew
        bad = cnt < MIN_STOCKS
        ic[bad] = np.nan; top[bad] = np.nan; bot[bad] = np.nan
        IC[:, t], TOP[:, t], BOT[:, t] = ic, top, bot
    return IC, TOP, BOT


def style_hold_excess(C: PL.Ctx, TR: int) -> np.ndarray:
    """各风格指数 (六条) 各持有期的超额 (相对中证全指全收益), 期 × 风格。取风格子项目延伸产物的日收益, 按本面板的换仓日切。"""
    sd = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
    ent, ext = C.P["entry"], C.P["exit"]
    out = np.full((C.T, len(STY)), np.nan)
    for k in range(TR):
        seg = sd.loc[(sd.index > ent[k]) & (sd.index <= ext[k])]
        h = (1 + seg).prod() - 1
        out[k] = (h[STY] - h["bench"]).values
    return out


def fit_labels(ICw: np.ndarray, TOPw: np.ndarray, BOTw: np.ndarray, SXw: np.ndarray):
    """用一个窗口 (月 × ·) 给全部因子打标。ICw/TOPw/BOTw: 因子 × 月; SXw: 月 × 5。
    返回 方向 / 五个系数 / 标准化系数 / 解释比例 / 标签 (0–4 = 主导风格, −1 = 残差型, −9 = 数据不足) / 主导风格上的符号。"""
    F, n = ICw.shape
    with np.errstate(invalid="ignore"):
        direction = np.where(np.nan_to_num(np.nanmean(ICw, axis=1)) >= 0, 1.0, -1.0)
    Y = np.where(direction[:, None] > 0, TOPw, BOTw)                       # 因子 × 月: 按方向取的多头超额
    nv = (~np.isnan(Y)).sum(axis=1)
    valid = nv >= int(n * 0.8)
    B, SB, R2 = np.full((F, len(STY)), np.nan), np.full((F, len(STY)), np.nan), np.full(F, np.nan)
    X1 = np.hstack([np.ones((n, 1)), SXw])
    for j in np.flatnonzero(valid):
        ok = ~np.isnan(Y[j]); y = Y[j, ok]; Xj = X1[ok]
        b, *_ = np.linalg.lstsq(Xj, y, rcond=None); res = y - Xj @ b
        if y.var() <= 0:
            valid[j] = False; continue
        B[j] = b[1:]; R2[j] = 1 - res.var() / y.var(); SB[j] = b[1:] * SXw[ok].std(axis=0) / y.std()
    dom = np.where(valid, np.argmax(np.abs(np.nan_to_num(SB)), axis=1), -9)
    sgn = np.where(valid, np.sign(np.take_along_axis(np.nan_to_num(SB), np.clip(dom, 0, len(STY) - 1)[:, None], axis=1)[:, 0]), 0)
    lab = np.where(valid, np.where(R2 >= RESID_R2, dom, -1), -9)
    return direction, B, SB, R2, lab, sgn


def rolling_labels(IC, TOP, BOT, SX, TS: int, win: int = LAB_WIN):
    """每个信号月 t (T0 ≤ t < TS) 用第 t−win−1 至 t−2 期打标。返回各量的 月 × 因子 数组 (前 T0 行为空)。"""
    F = IC.shape[0]
    out = {"dir": np.zeros((TS, F)), "B": np.full((TS, F, len(STY)), np.nan), "SB": np.full((TS, F, len(STY)), np.nan), "R2": np.full((TS, F), np.nan),
           "lab": np.full((TS, F), -9, dtype=int), "sgn": np.zeros((TS, F))}
    for t in range(T0, TS):
        lo, hi = t - 2 - win + 1, t - 2
        d, B, SB, R2, lab, sgn = fit_labels(IC[:, lo:hi + 1], TOP[:, lo:hi + 1], BOT[:, lo:hi + 1], SX[lo:hi + 1])
        out["dir"][t], out["B"][t], out["SB"][t], out["R2"][t], out["lab"][t], out["sgn"][t] = d, B, SB, R2, lab, sgn
    return out


def ic_stats(ic: pd.Series) -> dict:
    ic = ic.dropna()
    if len(ic) < 6:
        return {"秩相关均值": np.nan, "信息比率": np.nan, "月胜率%": np.nan, "月数": int(len(ic))}
    return {"秩相关均值": float(ic.mean()), "信息比率": float(ic.mean() / ic.std() * np.sqrt(12)), "月胜率%": float((ic > 0).mean() * 100), "月数": int(len(ic))}


def rel_metrics(net: pd.Series, bnet: pd.Series) -> tuple[dict, pd.Series]:
    """增强 ÷ 基准 的相对净值的各项统计 (同 r16 的口径)。"""
    x = (np.log1p(net) - np.log1p(bnet)).dropna()
    v = np.exp(x.cumsum()); peak = np.maximum.accumulate(np.maximum(v.values, 1.0))
    yr = x.groupby(x.index.year).sum(); longest = cur = 0
    for u in (v.values < peak):
        cur = cur + 1 if u else 0; longest = max(longest, cur)
    m = {"年化相对%": float(x.mean() * 1200), "相对最大回撤%": float((v.values / peak - 1).min() * 100), "月度跑赢%": float((x > 0).mean() * 100), "跑输的年份": int((yr < 0).sum()),
         "直线拟合优度": float(np.corrcoef(np.arange(len(v)), np.log(v.values))[0, 1] ** 2), "最长水下月数": int(longest), "跟踪误差%": float(x.std() * np.sqrt(12) * 100),
         "信息比率": float(x.mean() / x.std() * np.sqrt(12)) if x.std() > 0 else np.nan, "月数": int(len(x))}
    return m, v


def strat_keep(T: int, n: int, items: dict, buf: float = 0.25) -> np.ndarray:
    """分层保留 (r17c 的成分内构造、r18 的全市场构造共用)。items[t] = (股票序号, 层内分配用的权重 b, 层号 g, 合成分 sc, 每行所在层的保留只数 k, 每行所在层的目标权重 gw)。
    每层里已持有且名次仍在 k × (1 + 缓冲) 以内的继续持有, 其余按名次补足 k 只; 层内权重按 b 的比例, 层权重 = gw; 最后归一。"""
    W = np.zeros((T, n), dtype=np.float32); held = np.zeros(n, dtype=bool)
    for t, (idx, b, g, sc, k, gw) in items.items():
        d = pd.DataFrame({"g": g, "s": sc, "b": b, "h": held[idx], "k": k, "gw": gw})
        d["rk"] = d.groupby("g")["s"].rank(ascending=False, method="first")
        stay = d["h"] & (d["rk"] <= d["k"] * (1 + buf))
        d["rk2"] = pd.Series(np.where(stay, -1.0, d["rk"])).groupby(d["g"]).rank(method="first")
        kept = (d["rk2"] <= d["k"]).values
        kw = d["b"].where(kept, 0.0); ks = kw.groupby(d["g"]).transform("sum")
        w = (d["gw"] * kw / ks.where(ks > 0)).fillna(0.0).values
        if w.sum() > 0:
            W[t, idx] = w / w.sum()
        held[:] = False; held[idx[kept]] = True
    return W


def ksize(g, q):
    return np.maximum(1, np.round(pd.Series(g).groupby(g).transform("size").values * q))


def gsum(g, b):
    return pd.Series(b).groupby(g).transform("sum").values
