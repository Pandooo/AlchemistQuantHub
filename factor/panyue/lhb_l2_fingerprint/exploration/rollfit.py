"""滚动特征模型 (SPEC §4.19): 异动程度 → 上榜票多期截面回归挑特征 → 逐只股票对异动程度线性拟合 → 验证窗稳定参数 → 检验月输出四类参与者买卖强度。

只读 idio.py 的特异波动缓存与日线 matrix, 不读 NAS、不读逐笔。每个检验月一折: 训练 6 个月 / 验证 3 个月 / 检验 1 个月。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/rollfit.py run SZ      # 12 折, 落强度与逐折指标
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/rollfit.py report      # 两市汇总, 按预先写下的判据 A–D 评价
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/e15_<市场>_{metrics.csv, folds.json, strength.parquet, strength_bar.parquet, event.csv}
"""
from __future__ import annotations

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from quant_core.matrix import MatrixAdapter

sys.path.insert(0, str(Path(__file__).parent))
import idio as Q  # noqa: E402
import intraday as I  # noqa: E402
import market as M  # noqa: E402
import sample as S  # noqa: E402

warnings.filterwarnings("ignore")
OUT = I.OUT
TARGETS = [(g, s) for g in ("inst", "quant", "lasa", "connect") for s in ("buy", "sell")]
TN = [f"{g}_{s}" for g, s in TARGETS]
NAME = {"inst": "机构", "quant": "量化通道", "lasa": "散户 (拉萨系)", "connect": "北向 (沪深股通)", "buy": "买入", "sell": "卖出"}
THR = {0: {"dev": 0.07, "amp": 0.15, "to": 0.20, "d3": 0.20}, 1: {"dev": 0.15, "amp": 0.30, "to": 0.30, "d3": 0.30}}   # 0 主板 / 1 创业板、科创板
INDEX_MATRIX = "ricequant_cn_eq_index_quote_1d_close"
INDEX = {"SZ": ("399107.XSHE", "399102.XSHE"), "SH": ("000001.XSHG", "000680.XSHG")}   # 用户裁定 2026-11-17 (第二次, 以此为准): 深证A指 / 创业板综 / 上证综指 / 科创综指
NOMINAL = {"SZ": True, "SH": False}   # 深市: 收盘在涨跌停价的, 涨跌幅取名义限制比例 (同值按成交额排序); 沪市: 用实际涨跌幅 —— 2024 年对账得出
RNAME = ["r_up", "r_dn", "r_amp", "r_to", "r_3d", "second"]
STATE = ["ret", "amp", "to", "lncap", "hit_limit", "up_day"]
TRAIN_M, VAL_M = 6, 3
TEST_MONTHS = [f"2024-{m:02d}" for m in range(1, 13)]
GRID_S = (2, 4, 6, 8)
N_PERIOD, T_MIN, SIGN_MIN = 12, 2.0, 9
MIN_DAYS, MIN_BARS = 40, 4
STD_REF, STD_MIN, SIG, LAG_D, EVENT = 60, 30, 1.645, 20, 10
TMPL_AUC, TMPL_HIT = 0.95, 0.60


class Panel:
    """某市场: 特异波动的全天量 + 日线状态 + 上榜标签, 全部对齐到 [交易日, 股票]。"""

    def __init__(self, market: str, light: bool = False):
        """light = True 时不读特异波动 (只做规则模型的核对)。"""
        t0 = time.time()
        self.market = market
        self.u, meta = Q.load(market)
        self.days = pd.to_datetime(meta["days"])
        self.codes = np.array(meta["codes"])
        self.feats = meta["feats"]
        D, N, F = len(self.days), len(self.codes), len(self.feats)
        self.U = np.zeros((D, N, 2, F), np.float32)
        self.nb = np.zeros((D, N, 2), np.int8)
        k_act = self.feats.index("ln_n_ord")
        self.clipped = np.zeros((D, N), np.float32)          # 每个票-日: 特异波动触及截尾的占比
        for k in range(0 if not light else D, D):            # 逐日读, 不把整块缓存载入内存
            a = np.asarray(self.u[k]).reshape(N, 2, Q.NB, F)
            self.U[k] = np.nansum(a, axis=2)
            self.nb[k] = np.isfinite(a[..., k_act]).sum(axis=2)
            fin = np.isfinite(a)
            self.clipped[k] = (np.abs(np.nan_to_num(a)) >= Q.CLIP).sum(axis=(1, 2, 3)) / np.maximum(fin.sum(axis=(1, 2, 3)), 1)
        suffix, _, _, board2, _ = S.MARKETS[market]
        rq = [c[:6] + suffix for c in self.codes]
        st, lab = S._read(MatrixAdapter(), str(self.days[0].date()), str(self.days[-1].date()))
        g = lambda df: df.reindex(index=self.days, columns=rq).to_numpy(dtype=float)   # noqa: E731
        close, prev, high, low = g(st["close"]), g(st["prev_close"]), g(st["high"]), g(st["low"])
        amt, shares = g(st["turnover_amt"]), g(st["float_shares"])
        self.traded = (amt > 0) & np.isfinite(close) & (prev > 0)
        ret = np.where(self.traded, close / prev - 1, np.nan)
        amp = np.where(self.traded, (high - low) / prev, np.nan)
        to = np.where(self.traded, g(st["turnover_rate"]) / 100.0, np.nan)
        lncap = np.log(np.where(shares * close > 0, shares * close, np.nan))
        hit = ((high >= g(st["limit_up"]) - 1e-6) | (low <= g(st["limit_down"]) + 1e-6)).astype(float)
        self.state = np.stack([ret, amp, to, lncap, hit, (ret >= 0).astype(float)], axis=2)
        self.second = np.array([c.startswith(board2) for c in self.codes])
        ix = S._wide(MatrixAdapter(), INDEX_MATRIX, str((self.days[0] - pd.Timedelta(days=15)).date()), str(self.days[-1].date()))
        ir = ix[list(INDEX[market])].pct_change().reindex(self.days)                      # 用户指定的对应指数 (主板, 第二板块)
        assert ir.notna().all().all(), "指数行情有缺日"
        lu, ld = g(st["limit_up"]), g(st["limit_down"])
        at_up, at_dn = np.abs(close - lu) < 1e-6, np.abs(close - ld) < 1e-6
        rr = np.where(at_up, np.round(lu / prev - 1, 2), np.where(at_dn, np.round(ld / prev - 1, 2), ret)) if NOMINAL[market] else ret
        dev = np.full_like(ret, np.nan)
        for b, code in zip((False, True), INDEX[market]):
            col = self.second == b
            dev[:, col] = rr[:, col] - ir[code].to_numpy()[:, None]
        self.dev, self.amp, self.to, self.ret, self.amt = dev, amp, to, ret, np.nan_to_num(amt)
        d0 = np.nan_to_num(dev)
        d3 = d0.copy(); d3[1:] += d0[:-1]; d3[2:] += d0[:-2]
        thr = {k: np.where(self.second, THR[1][k], THR[0][k])[None, :] for k in THR[0]}
        self.R = np.stack([np.maximum(dev, 0) / thr["dev"], np.maximum(-dev, 0) / thr["dev"], amp / thr["amp"], to / thr["to"], np.abs(d3) / thr["d3"],
                           np.broadcast_to(self.second.astype(float), ret.shape)], axis=2)
        self.R[~self.traded] = np.nan
        seat = {k: g(v) for k, v in lab.items()}
        self.listed = np.any([np.isfinite(seat[f"{gg}_{s}"]) for gg in S.GROUPS for s in S.SIDES], axis=0)
        self.has = {t: np.nan_to_num(seat[t]) > 0 for t in TN}
        self.month = np.array(self.days.strftime("%Y-%m"))
        have = self.nb.max(axis=2) >= MIN_BARS
        print(f"[{market}] {D} 天 × {N} 只 × {F} 特征; 上榜票-日 {int(self.listed.sum())}; 载入 {time.time() - t0:.0f}s", flush=True)
        print(f"[{market}] 特异波动触及 ±{Q.CLIP:g} 截尾的占比: 上榜票-日 {float(self.clipped[self.listed & have].mean()):.3f}, 其余票-日 {float(self.clipped[~self.listed & have].mean()):.3f}", flush=True)

    def idx(self, months: list[str]) -> np.ndarray:
        return np.flatnonzero(np.isin(self.month, months))


def month_add(m: str, k: int) -> str:
    return str(pd.Period(m, freq="M") + k)


def demean(v: np.ndarray, grp: np.ndarray) -> np.ndarray:
    _, inv = np.unique(grp, return_inverse=True)
    s = np.zeros((inv.max() + 1,) + v.shape[1:]); np.add.at(s, inv, v)
    n = np.bincount(inv).reshape((-1,) + (1,) * (v.ndim - 1))
    return v - (s / n)[inv]


def resid(v: np.ndarray, day: np.ndarray, ctrl: np.ndarray) -> np.ndarray:
    """交易日固定效应 + 控制量之外的部分。"""
    vd, cd = demean(v, day), demean(ctrl, day)
    return vd - cd @ np.linalg.lstsq(cd, vd, rcond=None)[0]


def best_subset(x: np.ndarray, y: np.ndarray, s: int) -> list[int]:
    """最多 s 个非零系数的最小二乘: 前向加入, 再逐对交换直到残差平方和不再下降。"""
    p = x.shape[1]

    def rss(idx: list[int]) -> float:
        a = x[:, idx]
        r = y - a @ np.linalg.lstsq(a, y, rcond=None)[0]
        return float(r @ r)

    cur: list[int] = []
    while len(cur) < min(s, p):
        cur.append(min((j for j in range(p) if j not in cur), key=lambda j: rss(cur + [j])))
    best, moved = rss(cur), True
    while moved:
        moved = False
        for a in list(cur):
            for b in (j for j in range(p) if j not in cur):
                t = [b if j == a else j for j in cur]
                v = rss(t)
                if v < best * (1 - 1e-9):
                    cur, best, moved = t, v, True
                    break
            if moved:
                break
    return cur


def rule_model(P: Panel, tr: np.ndarray, va: np.ndarray) -> tuple[np.ndarray, dict]:
    """上榜判定规则的连续化: 训练窗全部票-日上的 logistic, 取线性部分。"""
    ok = P.traded[tr] & np.isfinite(P.R[tr]).all(axis=2)
    m = LogisticRegression(C=1e4, max_iter=2000).fit(P.R[tr][ok], P.listed[tr][ok])
    z = np.full(P.traded.shape, np.nan)
    good = P.traded & np.isfinite(P.R).all(axis=2)
    z[good] = P.R[good] @ m.coef_[0] + m.intercept_[0]
    okv = good[va]
    auc = M.auc(P.listed[va][okv].astype(int), z[va][okv])
    hits = []
    for d in va:
        n = int(P.listed[d].sum())
        if n:
            top = np.argsort(-np.where(good[d], z[d], -np.inf))[:n]
            hits.append(P.listed[d][top].mean())
    return z, {"coef": dict(zip(RNAME, np.round(m.coef_[0], 3).tolist())), "intercept": round(float(m.intercept_[0]), 3), "val_auc": round(auc, 4), "val_hit": round(float(np.mean(hits)), 4)}


def replicate(P: Panel, top: int = 5) -> pd.DataFrame:
    """按交易所规则直接复算「谁该上单日榜」: 各板块内, 涨幅偏离 / 跌幅偏离 / 振幅 / 换手 四条各取达到门槛的前 top 只。与实际榜单对账。"""
    thr = {k: np.where(P.second, THR[1][k], THR[0][k])[None, :] for k in THR[0]}
    met = {"涨幅偏离": P.dev / thr["dev"], "跌幅偏离": -P.dev / thr["dev"], "振幅": P.amp / thr["amp"], "换手": P.to / thr["to"]}
    pred = np.zeros(P.traded.shape, bool); reach = np.zeros(P.traded.shape, bool)
    by = {}
    for name, r in met.items():
        r = np.where(P.traded, r, np.nan)
        hit = np.zeros_like(pred)
        for b in (False, True):
            col = np.flatnonzero(P.second == b)
            x = np.where(np.round(r[:, col], 6) >= 1, np.round(r[:, col], 6), -np.inf)
            for d in range(len(x)):                           # 同值按成交额排序
                c = np.flatnonzero(np.isfinite(x[d]))
                if len(c):
                    o = np.lexsort((-P.amt[d, col[c]], -x[d, c]))[:top]
                    hit[d, col[c[o]]] = True
        by[name] = hit; pred |= hit; reach |= np.nan_to_num(r) >= 1
    rows = []
    for label, sel in (("全部", np.ones(len(P.days), bool)), ("2023", P.month < "2024-01"), ("2024", P.month >= "2024-01")):
        for board, col in (("主板", ~P.second), ("第二板块", P.second), ("合计", np.ones(len(P.codes), bool))):
            a, p_, q = P.listed[sel][:, col], pred[sel][:, col], reach[sel][:, col]
            rows.append({"区间": label, "板块": board, "实际上榜": int(a.sum()), "规则复算上榜": int(p_.sum()), "两者都有": int((a & p_).sum()),
                         "实际上榜里被复算出来的占比": float((a & p_).sum() / max(a.sum(), 1)), "复算上榜里真上榜的占比": float((a & p_).sum() / max(p_.sum(), 1)),
                         "实际上榜里至少一条达到门槛的占比": float((a & q).sum() / max(a.sum(), 1)), "达到门槛的票-日": int(q.sum())})
    P.by_rule = by
    return pd.DataFrame(rows)


def listed_rows(P: Panel, days: np.ndarray, si: int) -> tuple[np.ndarray, np.ndarray]:
    ok = P.listed[days] & (P.nb[days][:, :, si] >= MIN_BARS) & np.isfinite(P.state[days]).all(axis=2)
    d, i = np.nonzero(ok)
    return days[d], i


def select(P: Panel, tr: np.ndarray, t: str, si: int) -> dict:
    """上榜票-日上的多期截面回归: 单特征 12 期 t 值筛选 → 稀疏挑选 → 方向。"""
    d, i = listed_rows(P, tr, si)
    y = P.has[t][d, i].astype(float)
    x = P.U[d, i, si, :].astype(float)
    scale = x.std(axis=0); scale[scale == 0] = 1.0
    x = x / scale
    ctrl = P.state[d, i]
    period = np.minimum(np.searchsorted(tr, d) * N_PERIOD // len(tr), N_PERIOD - 1)
    coef = np.full((N_PERIOD, x.shape[1]), np.nan)
    for p in range(N_PERIOD):
        r = period == p
        if r.sum() < 40 or y[r].min() == y[r].max():
            continue
        yr, xr = resid(y[r, None], d[r], ctrl[r])[:, 0], resid(x[r], d[r], ctrl[r])
        coef[p] = (xr * yr[:, None]).sum(axis=0) / np.maximum((xr ** 2).sum(axis=0), 1e-12)
    n = np.isfinite(coef).sum(axis=0)
    with np.errstate(all="ignore"):
        tval = np.nanmean(coef, axis=0) / (np.nanstd(coef, axis=0, ddof=1) / np.sqrt(np.maximum(n, 1)))
    same = np.maximum((coef > 0).sum(axis=0), (coef < 0).sum(axis=0))
    keep = np.flatnonzero((np.abs(tval) >= T_MIN) & (same >= SIGN_MIN))
    out = {"n": int(len(y)), "pos": int(y.sum()), "kept": [P.feats[j] for j in keep], "t": {P.feats[j]: round(float(tval[j]), 2) for j in keep}, "sets": {}}
    if len(keep) == 0:
        return out
    yr, xr = resid(y[:, None], d, ctrl)[:, 0], resid(x[:, keep], d, ctrl)
    for s in GRID_S:
        if s > len(keep) and str(len(keep)) in out["sets"]:
            continue
        sub = best_subset(xr, yr, s)
        g = np.linalg.lstsq(xr[:, sub], yr, rcond=None)[0]
        fs = [int(keep[j]) for j in sub]
        out["sets"][str(len(sub))] = {"feat": fs, "sigma": np.sign(g).astype(int).tolist(), "gamma": (g / scale[fs]).tolist()}   # gamma 换回原量纲
    return out


def cs_sign(P: Panel, days: np.ndarray, t: str, si: int, feat: list[int]) -> np.ndarray:
    """某窗口上榜票-日里, 给定特征集联合回归的系数 (原量纲)。"""
    d, i = listed_rows(P, days, si)
    y, x = P.has[t][d, i].astype(float), P.U[d, i, si, :][:, feat].astype(float)
    yr, xr = resid(y[:, None], d, P.state[d, i])[:, 0], resid(x, d, P.state[d, i])
    return np.linalg.lstsq(xr, yr, rcond=None)[0]


def fit_stock(P: Panel, z: np.ndarray, days: np.ndarray, si: int, feat: list[int], sigma: list[int]) -> tuple[np.ndarray, dict]:
    """逐只股票: 异动程度 ~ 截距 + 挑出的特征 (已按截面方向取号); 个股系数向全市场合并系数收缩, 方向不许与截面相反。"""
    x = P.U[days][:, :, si, :][:, :, feat].astype(float) * np.asarray(sigma, float)      # [天, 股票, p]
    y = z[days]
    ok = (P.nb[days][:, :, si] >= MIN_BARS) & np.isfinite(y) & P.traded[days]
    n = ok.sum(axis=0)
    x = np.where(ok[:, :, None], x, 0.0); y = np.where(ok, y, 0.0)
    nn = np.maximum(n, 1)
    xc = np.where(ok[:, :, None], x - x.sum(axis=0) / nn[:, None], 0.0)
    yc = np.where(ok, y - y.sum(axis=0) / nn, 0.0)
    A = np.einsum("dnp,dnq->npq", xc, xc); b = np.einsum("dnp,dn->np", xc, yc); yy = (yc ** 2).sum(axis=0)
    p = len(feat)
    use = n >= MIN_DAYS
    pooled = np.linalg.solve(A[n >= 2].sum(axis=0) + 1e-9 * np.eye(p), b[n >= 2].sum(axis=0))
    ridge = 1e-6 * np.trace(A, axis1=1, axis2=2)[:, None, None] / p * np.eye(p) + 1e-12 * np.eye(p)
    Ainv = np.linalg.inv(np.where(use[:, None, None], A + ridge, np.eye(p)))
    ch = np.einsum("npq,nq->np", Ainv, b)
    s2 = np.maximum(yy - (b * ch).sum(axis=1), 0) / np.maximum(n - p - 1, 1)
    se2 = s2[:, None] * np.diagonal(Ainv, axis1=1, axis2=2)
    c = np.tile(pooled, (len(n), 1))
    wmean = np.zeros(p)
    if use.sum() > 30:
        lo, hi = np.quantile(ch[use], [0.01, 0.99], axis=0)
        tau2 = np.maximum(np.clip(ch[use], lo, hi).var(axis=0, ddof=1) - np.clip(se2[use], 0, np.quantile(se2[use], 0.99, axis=0)).mean(axis=0), 0.0)
        w = tau2 / (tau2 + se2[use] + 1e-300)
        c[use] = w * ch[use] + (1 - w) * pooled
        wmean = w.mean(axis=0)
    neg = c < 0
    c = np.maximum(c, 0.0)
    r2 = 1 - s2[use] * np.maximum(n[use] - p - 1, 1) / np.maximum(yy[use], 1e-12)
    return c, {"pooled": np.round(pooled, 4).tolist(), "w": np.round(wmean, 3).tolist(), "zero_share": round(float(neg[use].mean()), 3) if use.any() else None,
               "stocks": int(use.sum()), "r2_median": round(float(np.median(r2)), 4) if use.any() else None}


def strength(P: Panel, c: np.ndarray, days: np.ndarray, si: int, feat: list[int], sigma: list[int]) -> np.ndarray:
    x = P.U[days][:, :, si, :][:, :, feat].astype(float) * np.asarray(sigma, float)
    g = np.einsum("dnp,np->dn", x, c)
    return np.where((P.nb[days][:, :, si] >= MIN_BARS) & P.traded[days], g, np.nan)


def auc_listed(P: Panel, days: np.ndarray, t: str, si: int, score: np.ndarray) -> tuple[float, int, int]:
    """score = [len(days), 股票]; 在这些交易日的上榜票-日里对「榜上有没有该类席位」的 AUC。"""
    ok = P.listed[days] & (P.nb[days][:, :, si] >= MIN_BARS) & np.isfinite(score)
    y = P.has[t][days][ok].astype(int)
    return M.auc(y, score[ok]), int(ok.sum()), int(y.sum())


def old_learner(P: Panel, fit_days: np.ndarray, te: np.ndarray, t: str, si: int) -> tuple[float, float]:
    """对照: 在滤波后的同方向特征 + 六个日线状态量上直接对席位标签做逻辑回归 (旧学习方式 + 新特征); 以及只用状态量。返回检验月上榜票-日的两个 AUC。"""
    d, i = listed_rows(P, fit_days, si)
    d2, i2 = listed_rows(P, te, si)
    y, y2 = P.has[t][d, i].astype(int), P.has[t][d2, i2].astype(int)
    if y.min() == y.max() or y2.min() == y2.max():
        return np.nan, np.nan
    out = []
    for full in (True, False):
        x = np.hstack([P.U[d, i, si, :], P.state[d, i]]) if full else P.state[d, i]
        x2 = np.hstack([P.U[d2, i2, si, :], P.state[d2, i2]]) if full else P.state[d2, i2]
        mu, sd = x.mean(axis=0), x.std(axis=0); sd[sd == 0] = 1.0
        out.append(M.auc(y2, M.lr((x - mu) / sd, y).decision_function((x2 - mu) / sd)))
    return out[0], out[1]


def standardize(g: np.ndarray) -> np.ndarray:
    """逐只股票: 当日强度相对自己此前 60 日强度的位置。"""
    f = pd.DataFrame(g)
    r = f.shift(1).rolling(STD_REF, min_periods=STD_MIN)
    sd = r.std(ddof=1)
    return ((f - r.mean()) / sd.where(sd > 1e-9)).to_numpy()          # 历史强度恒为零 (系数全被置零) 的股票不给标准化值


def run(market: str) -> None:
    P = Panel(market)
    rows, folds, daily, bars, events = [], {}, [], [], []
    for tm in TEST_MONTHS:
        t0 = time.time()
        tr = P.idx([month_add(tm, -k) for k in range(VAL_M + 1, VAL_M + TRAIN_M + 1)])
        va = P.idx([month_add(tm, -k) for k in range(1, VAL_M + 1)])
        te = P.idx([tm])
        if len(te) == 0 or len(tr) < 100:
            continue
        z, tmpl = rule_model(P, tr, va)
        fold = {"rule": tmpl, "rule_ok": bool(tmpl["val_auc"] >= TMPL_AUC and tmpl["val_hit"] >= TMPL_HIT), "targets": {}}
        span = np.arange(max(te[0] - (STD_REF + LAG_D + EVENT + 5), 0), min(te[-1] + EVENT, len(P.days) - 1) + 1)
        pos = {d: k for k, d in enumerate(span)}
        te_s = np.array([pos[d] for d in te])
        out_d = {"date": np.repeat(P.days[te], len(P.codes)), "thscode": np.tile(P.codes, len(te)), "z": z[te].ravel(), "listed": P.listed[te].ravel()}
        out_b = None
        for t, (g, s) in zip(TN, TARGETS):
            si = S.SIDES.index(s)
            sel = select(P, tr, t, si)
            info = {"n_train": sel["n"], "pos_train": sel["pos"], "kept": sel["kept"], "t": sel["t"]}
            row = {"market": market, "month": tm, "target": t}
            row["auc_lr"], row["auc_state"] = old_learner(P, np.concatenate([tr, va]), te, t, si)
            if not sel["sets"]:
                info["status"] = "训练窗没有通过单特征筛选的特征"
                fold["targets"][t] = info; rows.append(row)
                out_d[t] = np.full(len(te) * len(P.codes), np.nan); out_d[t + "_std"] = out_d[t]
                continue
            val = {}
            for k, v in sel["sets"].items():                 # 验证窗: 选稀疏度
                c, _ = fit_stock(P, z, tr, si, v["feat"], v["sigma"])
                gv = strength(P, c, va, si, v["feat"], v["sigma"])
                a = [auc_listed(P, va[P.month[va] == m], t, si, gv[P.month[va] == m])[0] for m in np.unique(P.month[va])]
                val[k] = float(np.nanmean(a))
            k = max(val, key=lambda q: val[q])
            v = sel["sets"][k]
            gv_sign = np.sign(cs_sign(P, va, t, si, v["feat"]))
            stay = [j for j in range(len(v["feat"])) if gv_sign[j] == v["sigma"][j]]
            info.update({"val_auc": {q: round(x, 4) for q, x in val.items()}, "s": int(k), "picked": [P.feats[f] for f in v["feat"]], "sigma": v["sigma"],
                         "dropped": [P.feats[v["feat"][j]] for j in range(len(v["feat"])) if j not in stay]})
            if not stay:
                info["status"] = "挑出的特征在验证窗方向全部相反"
                fold["targets"][t] = info; rows.append(row)
                out_d[t] = np.full(len(te) * len(P.codes), np.nan); out_d[t + "_std"] = out_d[t]
                continue
            feat, sigma = [v["feat"][j] for j in stay], [v["sigma"][j] for j in stay]
            tv = np.concatenate([tr, va])
            c, st = fit_stock(P, z, tv, si, feat, sigma)                                     # 最终参数: 训练 + 验证 9 个月
            gamma = cs_sign(P, tv, t, si, feat)
            info.update({"final": [P.feats[f] for f in feat], "final_sigma": sigma, "fit": st, "status": "ok"})
            gs = strength(P, c, span, si, feat, sigma)
            zs = standardize(gs)
            g_cs = np.einsum("dnp,p->dn", P.U[span][:, :, si, :][:, :, feat].astype(float), gamma)   # 对照: 不做逐股拟合, 直接用截面系数
            a_g, n_l, n_p = auc_listed(P, te, t, si, gs[te_s])
            a_z = auc_listed(P, te, t, si, z[te])[0]
            a_cs = auc_listed(P, te, t, si, g_cs[te_s])[0]
            a_lag = auc_listed(P, te, t, si, gs[te_s - LAG_D])[0]
            ok = P.listed[te] & np.isfinite(zs[te_s])
            y = P.has[t][te]
            row.update({"n_listed": n_l, "n_pos": n_p, "auc": a_g, "auc_z": a_z, "auc_cs": a_cs, "auc_lag20": a_lag,
                        "sig_pos": float((zs[te_s][ok & y] > SIG).mean()) if (ok & y).any() else np.nan, "n_sig_pos": int((ok & y).sum()),
                        "sig_neg": float((zs[te_s][ok & ~y] > SIG).mean()) if (ok & ~y).any() else np.nan,
                        "sig_unlisted": float((zs[te_s][~P.listed[te] & np.isfinite(zs[te_s])] > SIG).mean()),
                        "zmean_pos": float(np.nanmean(zs[te_s][ok & y])) if (ok & y).any() else np.nan, "zmean_neg": float(np.nanmean(zs[te_s][ok & ~y])) if (ok & ~y).any() else np.nan})
            dd, ii = np.nonzero(P.listed[te])                                                # 上榜日前后各 10 日的标准化强度
            for o in range(-EVENT, EVENT + 1):
                q = te_s[dd] + o
                inb = (q >= 0) & (q < len(span))
                val_o = np.full(len(dd), np.nan); val_o[inb] = zs[q[inb], ii[inb]]
                yy = y[dd, ii]
                events.append({"market": market, "month": tm, "target": t, "offset": o, "sum_pos": float(np.nansum(val_o[yy])), "n_pos": int(np.isfinite(val_o[yy]).sum()),
                               "sum_neg": float(np.nansum(val_o[~yy])), "n_neg": int(np.isfinite(val_o[~yy]).sum())})
            out_d[t], out_d[t + "_std"] = gs[te_s].ravel().astype(np.float32), zs[te_s].ravel().astype(np.float32)
            gb = np.zeros((len(te), len(P.codes), Q.NB), np.float32)                         # 半小时强度: 同一组系数作用在各块的特异波动上
            for kk, dday in enumerate(te):
                a = np.nan_to_num(np.asarray(P.u[dday]).reshape(len(P.codes), 2, Q.NB, len(P.feats))[:, si][:, :, feat]) * np.asarray(sigma, np.float32)
                gb[kk] = np.einsum("nbp,np->nb", a, c)
            if out_b is None:
                out_b = {"date": np.repeat(P.days[te], len(P.codes) * Q.NB), "thscode": np.tile(np.repeat(P.codes, Q.NB), len(te)), "block": np.tile(np.arange(Q.NB, dtype=np.int8), len(te) * len(P.codes))}
            out_b[t] = gb.ravel()
            fold["targets"][t] = info; rows.append(row)
        folds[tm] = fold
        dfd = pd.DataFrame(out_d)
        daily.append(dfd[np.isfinite(dfd["z"])])
        if out_b is not None:
            bars.append(pd.DataFrame(out_b))
        done = [r for r in rows if r["month"] == tm and "auc" in r]
        print(f"[{market}] {tm}: 规则模型 验证 AUC {tmpl['val_auc']} 命中 {tmpl['val_hit']}; {len(done)}/8 个目标有模型, 平均 AUC {np.nanmean([r['auc'] for r in done]) if done else float('nan'):.3f} "
              f"(异动程度 {np.nanmean([max(r['auc_z'], 1 - r['auc_z']) for r in done]) if done else float('nan'):.3f}); {time.time() - t0:.0f}s", flush=True)
    pd.DataFrame(rows).to_csv(OUT / f"e15_{market}_metrics.csv", index=False)
    pd.DataFrame(events).to_csv(OUT / f"e15_{market}_event.csv", index=False)
    (OUT / f"e15_{market}_folds.json").write_text(json.dumps(folds, ensure_ascii=False, indent=1), encoding="utf-8")
    pd.concat(daily, ignore_index=True).to_parquet(OUT / f"e15_{market}_strength.parquet", index=False)
    if bars:
        for col in TN:
            for b in bars:
                if col not in b:
                    b[col] = np.float32(np.nan)
        pd.concat(bars, ignore_index=True).to_parquet(OUT / f"e15_{market}_strength_bar.parquet", index=False)


def e14_auc(market: str) -> pd.DataFrame:
    """对照: 现行水平量模型 (E14) 在同一批 2024 年上榜票-日上的 AUC。"""
    f = OUT / f"e14_{market}_scores.parquet"
    if not f.exists():
        return pd.DataFrame()
    sc = pd.read_parquet(f, columns=["date", "thscode", "w", "is_listed"] + [f"f_{t}" for t in TN], filters=[("w", "==", I.DAY)])
    sc = sc[sc["is_listed"] & (sc["date"] >= "2024-01-01") & (sc["date"] <= "2024-12-31")]
    bags = pd.read_parquet(OUT / "bags500.parquet", columns=["date", "thscode"] + [f"share_{t}" for t in TN])
    sc = sc.merge(bags, on=["date", "thscode"], how="left")
    sc["month"] = sc["date"].dt.strftime("%Y-%m")
    return pd.DataFrame([{"market": market, "month": m, "target": t, "auc_e14": M.auc((g[f"share_{t}"] > 0).to_numpy().astype(int), g[f"f_{t}"].to_numpy())} for m, g in sc.groupby("month") for t in TN])


def report() -> None:
    pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
    for mk in ("SZ", "SH"):
        if not (OUT / f"e15_{mk}_metrics.csv").exists():
            continue
        m = pd.read_csv(OUT / f"e15_{mk}_metrics.csv")
        folds = json.loads((OUT / f"e15_{mk}_folds.json").read_text(encoding="utf-8"))
        e14 = e14_auc(mk)
        if len(e14):
            m = m.merge(e14, on=["market", "month", "target"], how="left")
        ev = pd.read_csv(OUT / f"e15_{mk}_event.csv")
        print(f"\n================ {mk} ================")
        r = pd.DataFrame({k: v["rule"] | {"ok": v["rule_ok"]} for k, v in folds.items()}).T
        print("规则模型 (上榜判定规则的连续化): 验证窗 AUC / 逐日命中率"); print(r[["val_auc", "val_hit", "ok"]].T.to_string())
        print("系数 (12 折平均):", pd.DataFrame([v["rule"]["coef"] for v in folds.values()]).mean().round(2).to_dict())
        m["auc_zbest"] = np.maximum(m["auc_z"], 1 - m["auc_z"])
        g = m.groupby("target", sort=False)
        tab = pd.DataFrame({"有模型的月数": g["auc"].count(), "AUC": g["auc"].mean(), "高于0.5的月数": g["auc"].apply(lambda x: int((x > 0.5).sum())), "异动程度的AUC": g["auc_zbest"].mean(),
                            "截面系数对照": g["auc_cs"].mean(), "20日前的强度": g["auc_lag20"].mean(), "水平量模型E14": g["auc_e14"].mean() if "auc_e14" in m else np.nan,
                            "旧学习器+新特征": g["auc_lr"].mean(), "只用日线状态": g["auc_state"].mean(),
                            "上榜票-日": g["n_listed"].sum(), "其中有该席位": g["n_pos"].sum()})
        w = m.dropna(subset=["sig_pos"])
        sig = w.groupby("target", sort=False).apply(lambda x: pd.Series({"有该席位: 信号占比": np.average(x["sig_pos"], weights=x["n_sig_pos"]), "无该席位: 信号占比": x["sig_neg"].mean(), "未上榜: 信号占比": x["sig_unlisted"].mean(),
                                                                         "有该席位: 平均标准化强度": np.average(x["zmean_pos"], weights=x["n_sig_pos"]), "无该席位: 平均": x["zmean_neg"].mean()}))
        tab = tab.join(sig).reindex(TN)
        print(tab.round(3).to_string())
        A = (tab["有该席位: 信号占比"] >= 0.15) & (tab["有该席位: 信号占比"] > tab["无该席位: 信号占比"])
        B = (tab["AUC"] >= 0.60) & (tab["高于0.5的月数"] >= 9)
        C = tab["AUC"] > tab["异动程度的AUC"]
        Dd = tab["20日前的强度"] < 0.53
        print("判据 (8 个目标里通过的个数; 门槛 6): A 异动信号", int(A.sum()), "| B 认得出是谁", int(B.sum()), "| C 高于异动程度本身", int(C.sum()), "| D 20 日前的强度无效", int(Dd.sum()))
        print(pd.DataFrame({"A": A, "B": B, "C": C, "D": Dd}).T.to_string())
        e = ev.groupby(["target", "offset"])[["sum_pos", "n_pos", "sum_neg", "n_neg"]].sum()
        cur = (e["sum_pos"] / e["n_pos"]).unstack("offset").reindex(TN)
        print("上榜日前后的标准化强度均值 (榜上有该类席位的票-日; 列 = 相对上榜日的交易日数):"); print(cur.round(2).to_string())
        cur0 = (e["sum_neg"] / e["n_neg"]).unstack("offset").reindex(TN)
        print("同上, 榜上没有该类席位的上榜票-日:"); print(cur0[[-5, -1, 0, 1, 5]].round(2).to_string())
        pick: dict = {}
        for v in folds.values():
            for t, x in v["targets"].items():
                for f, sg in zip(x.get("final", []), x.get("final_sigma", [])):
                    pick.setdefault(t, {}).setdefault(f, []).append(sg)
        print("各目标最终用到的特征 (括号 = 12 折里入选次数, 符号 = 方向; 只列入选 ≥ 4 次的):")
        for t in TN:
            it = sorted(pick.get(t, {}).items(), key=lambda kv: -len(kv[1]))
            print(f"  {t}: " + ", ".join(f"{'+' if np.mean(sg) > 0 else '−'}{f}({len(sg)}{'' if abs(np.mean(sg)) == 1 else ' 方向不一'})" for f, sg in it if len(sg) >= 4))
        fit = [(t, x["fit"]) for v in folds.values() for t, x in v["targets"].items() if "fit" in x]
        print("逐只股票拟合: 个股自身权重的均值", round(float(np.mean([np.mean(f["w"]) for _, f in fit])), 3), "| 被方向约束置零的系数占比", round(float(np.mean([f["zero_share"] for _, f in fit])), 3),
              "| 个股回归 R² 中位数", round(float(np.median([f["r2_median"] for _, f in fit])), 4), "| 合并系数为负的占比", round(float(np.mean([np.mean(np.array(f["pooled"]) < 0) for _, f in fit])), 3))
        sd = pd.read_parquet(OUT / f"e15_{mk}_strength.parquet", columns=["z", "listed"] + TN)
        print("8 条强度与异动程度的秩相关 —— 全部票-日:"); print(sd[["z"] + TN].corr(method="spearman").round(2).to_string())
        print("同上 —— 只看上榜票-日:"); print(sd.loc[sd["listed"], ["z"] + TN].corr(method="spearman").round(2).to_string())
        st = pd.Series([x.get("status", "?") for v in folds.values() for x in v["targets"].values()]).value_counts()
        print("各折各目标的状态:", st.to_dict())


def rule(market: str) -> None:
    """只核对规则模型: 按交易所规则复算上榜 + 12 轮的验证窗表现。"""
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
    P = Panel(market, light=True)
    print(replicate(P).round(3).to_string(index=False))
    miss = P.listed & ~np.any(list(P.by_rule.values()), axis=0) & (P.month >= "2024-01")[:, None]
    d, i = np.nonzero(miss)
    if len(d):
        print("2024 年实际上榜但规则没复算出来的票-日, 各分量 ÷ 门槛 的中位数:", {k: round(float(np.nanmedian(v[d, i])), 2) for k, v in
              {"涨幅偏离": P.R[:, :, 0], "跌幅偏离": P.R[:, :, 1], "振幅": P.R[:, :, 2], "换手": P.R[:, :, 3], "三日累计": P.R[:, :, 4]}.items()}, "; 其中四条都没到门槛的占", round(float((np.nanmax(P.R[d, i, :4], axis=1) < 1).mean()), 3))
    n2 = pd.Series(P.listed[:, P.second].sum(axis=1), index=P.month).groupby(level=0).sum()
    print("第二板块每月实际上榜票-日:", n2.to_dict())
    out = []
    for tm in TEST_MONTHS:
        tr = P.idx([month_add(tm, -k) for k in range(VAL_M + 1, VAL_M + TRAIN_M + 1)]); va = P.idx([month_add(tm, -k) for k in range(1, VAL_M + 1)])
        out.append({"检验月": tm} | {k: v for k, v in rule_model(P, tr, va)[1].items() if k != "coef"})
    print(pd.DataFrame(out).set_index("检验月").T.to_string())


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "rule":
        rule(sys.argv[2])
    elif len(sys.argv) >= 3 and sys.argv[1] == "run":
        run(sys.argv[2])
    elif len(sys.argv) >= 2 and sys.argv[1] == "report":
        report()
    else:
        print(__doc__)
