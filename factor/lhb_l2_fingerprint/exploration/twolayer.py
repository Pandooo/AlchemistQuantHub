"""两层模型第二版 (SPEC §4.20): 第一层定「异常的量」(半小时层面, 全市场共用权重 + 每只股票一个放大倍数), 第二层定「像谁」(只用上榜票的席位标签), 强度 = 两者相乘。

只读 idio2.py 的特异波动缓存、bar30.py 的半小时行情缓存与日线 matrix, 不读 NAS、不读逐笔。每个检验月一轮: 训练 6 个月 / 验证 3 个月 / 检验 1 个月。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/twolayer.py run SZ
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/twolayer.py report
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/e16_<市场>_{metrics.csv, folds.json, strength.parquet, strength_bar.parquet, event.csv}
"""
from __future__ import annotations

import json
import sys
import time
import warnings
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from quant_core.matrix import MatrixAdapter

sys.path.insert(0, str(Path(__file__).parent))
import idio2 as Q2  # noqa: E402
import intraday as I  # noqa: E402
import market as M  # noqa: E402
import rollfit as R  # noqa: E402
import sample as S  # noqa: E402

warnings.filterwarnings("ignore")
OUT = I.OUT
TN, TARGETS, NAME = R.TN, R.TARGETS, R.NAME
NB, F1 = Q2.NB, Q2.NF                      # 8 个半小时; 每个方向 132 个特征
P2 = 2 * F1                                # 两个方向合计 264
GRID_S = (4, 8, 12, 16)
RIDGE, MIN_BARS_STOCK, M_LO, M_HI = 1e-3, 200, 0.2, 5.0
N_PERIOD, T_MIN, SIGN_MIN, MIN_BARS = R.N_PERIOD, R.T_MIN, R.SIGN_MIN, R.MIN_BARS
ST_MATRIX = "ricequant_cn_cs_st"
BAR_DIR = OUT / "bar30"


class Panel2:
    def __init__(self, market: str, knee: float = 3.0, cap: float | None = None):
        t0 = time.time()
        B = R.Panel(market, light=True)                                   # 日线状态 / 规则分量 / 标签 (指数与排序口径同 §4.19 二)
        u, meta = Q2.load(market)
        assert list(B.codes) == meta["codes"] and len(B.days) == len(meta["days"])
        keep = np.flatnonzero(~B.second) if market == "SH" else np.arange(len(B.codes))   # 沪市暂不含科创板 (席位标签 2024-05-23 之前为空)
        self.market, self.keep, self.days, self.month = market, keep, B.days, B.month
        self.codes, self.second = B.codes[keep], B.second[keep]
        self.traded, self.listed, self.state = B.traded[:, keep], B.listed[:, keep], B.state[:, keep]
        self.has = {t: v[:, keep] for t, v in B.has.items()}
        D, N = len(self.days), len(self.codes)
        suffix = S.MARKETS[market][0]
        rq = [c[:6] + suffix for c in self.codes]
        st = S._wide(MatrixAdapter(), ST_MATRIX, str(self.days[0].date()), str(self.days[-1].date())).reindex(index=self.days, columns=rq).to_numpy(dtype=float)
        self.st = np.nan_to_num(st) > 0
        Rm = B.R[:, keep].copy()
        Rm[:, :, 4] = np.where(self.st & ~self.second[None, :], Rm[:, :, 4] * (0.20 / 0.12), Rm[:, :, 4])   # 主板 ST 的三日累计门槛 12%
        self.R = np.concatenate([Rm, self.st[:, :, None].astype(float)], axis=2)
        self.R[~self.traded] = np.nan
        self.rule = SimpleNamespace(second=self.second, traded=self.traded, listed=self.listed, days=self.days, codes=self.codes, month=self.month,   # 按交易所规则复算上榜用
                                    dev=B.dev[:, keep], amp=B.amp[:, keep], to=B.to[:, keep], amt=B.amt[:, keep], R=self.R)
        del B
        # ── 半小时行情 → 半小时异动分量 (各自减去该股票此前 60 日同一半小时的中位数) ──
        ci, di = pd.Index(self.codes), pd.Index(self.days)
        px = {k: np.full((D, N, NB), np.nan, np.float32) for k in ("close", "high", "low", "amount")}
        for y in sorted({d.year for d in self.days}):
            b = pd.read_parquet(BAR_DIR / f"bar30_{y}.parquet", columns=["date", "secu_code", "slot", "high", "low", "close", "amount"])
            b = b[b["date"] >= self.days[0]]
            i, d = ci.get_indexer(b["secu_code"]), di.get_indexer(b["date"])
            ok = (i >= 0) & (d >= 0)
            for k in px:
                px[k][d[ok], i[ok], b["slot"].to_numpy()[ok]] = b[k].to_numpy(dtype=np.float32)[ok]
            del b
        ret, lncap = self.state[:, :, 0], self.state[:, :, 3]
        prev_day = px["close"][:, :, -1] / (1 + ret)                       # 前收 = 收盘 ÷ (1 + 当日涨跌幅)
        prev_bar = np.concatenate([prev_day[:, :, None], px["close"][:, :, :-1]], axis=2)
        r = px["close"] / prev_bar - 1
        thr = {k: np.where(self.second, R.THR[1][k], R.THR[0][k])[None, :, None] for k in R.THR[0]}
        comp = np.stack([np.maximum(r, 0) / thr["dev"], np.maximum(-r, 0) / thr["dev"], (px["high"] - px["low"]) / prev_day[:, :, None] / thr["amp"],
                         px["amount"] / np.exp(lncap)[:, :, None] / thr["to"]], axis=3).astype(np.float32)           # [天, 股票, 8, 4]
        comp[~self.traded] = np.nan
        self.comp = np.empty_like(comp)
        for b_ in range(NB):
            for c in range(4):
                f = pd.DataFrame(comp[:, :, b_, c])
                self.comp[:, :, b_, c] = (f - f.shift(1).rolling(R.STD_REF, min_periods=Q2.MIN_REF).median()).to_numpy()
        del px, comp
        # ── 特异波动: 压缩后转成 [天, 股票, 8, 264] 落缓存; 同时算全天均值与第一层的充分统计量 ──
        tag = f"k{knee:g}" if cap is None else f"c{cap:g}"
        fx = Q2.OUT / f"x2_{market}_{tag}.npy"
        fresh = not fx.exists()
        self.x2 = np.lib.format.open_memmap(fx, mode="w+", dtype=np.float16, shape=(D, N, NB, P2)) if fresh else np.load(fx, mmap_mode="r")
        self.ubar = np.zeros((D, N, P2), np.float32)
        self.vb = np.zeros((D, N, 2, NB), bool)
        self.G = np.zeros((D, P2 + 1, P2 + 1), np.float32)
        self.H = np.zeros((D, P2 + 1, 4), np.float32)
        k_act = Q2.FEATS.index("ln_n_ord")
        for k in range(D):
            raw = np.asarray(u[k])[keep].reshape(N, 2, NB, F1)
            self.vb[k] = np.isfinite(raw[..., k_act])
            if fresh:
                x = Q2.squash(raw, knee, cap).transpose(0, 2, 1, 3).reshape(N, NB, P2)
                self.x2[k] = x.astype(np.float16)
            else:
                x = np.asarray(self.x2[k], dtype=np.float32)
            nv = np.maximum(self.vb[k].sum(axis=2), 1)                     # [股票, 2] 有效半小时数
            xs = x.sum(axis=1)
            self.ubar[k, :, :F1], self.ubar[k, :, F1:] = xs[:, :F1] / nv[:, :1], xs[:, F1:] / nv[:, 1:]
            ok = self.vb[k].any(axis=1) & np.isfinite(self.comp[k]).all(axis=2)   # [股票, 8]
            xa = np.concatenate([np.ones((int(ok.sum()), 1), np.float32), x[ok]], axis=1)
            self.G[k], self.H[k] = xa.T @ xa, xa.T @ self.comp[k][ok]
            if k % 100 == 0:
                print(f"  [{market}] 读入特异波动 {k + 1}/{D}, {time.time() - t0:.0f}s", flush=True)
        if fresh:
            self.x2.flush()
        self.rowok = self.vb.any(axis=2) & np.isfinite(self.comp).all(axis=3)     # [天, 股票, 8]
        self.nbd = self.vb.sum(axis=3)                                             # [天, 股票, 2]
        print(f"[{market}] {D} 天 × {N} 只; 上榜票-日 {int(self.listed.sum())}; 有效半小时 {int(self.rowok.sum())}; 载入 {time.time() - t0:.0f}s", flush=True)

    def idx(self, months: list[str]) -> np.ndarray:
        return np.flatnonzero(np.isin(self.month, months))


# ───────────────────────── 第一层: 异常的量 ─────────────────────────
def layer1(P: Panel2, days: np.ndarray, w: np.ndarray) -> dict:
    """全市场共用的岭回归权重 + 每只股票一个放大倍数 (奇偶日两半的一致程度决定信几成)。"""
    G, h = P.G[days].astype(np.float64).sum(axis=0), P.H[days].astype(np.float64).sum(axis=0) @ w
    lam = RIDGE * np.trace(G[1:, 1:]) / P2
    pen = np.eye(P2 + 1) * lam; pen[0, 0] = 0
    beta = np.linalg.solve(G + pen, h)
    N = len(P.codes)
    num, den, cnt = np.zeros((2, N)), np.zeros((2, N)), np.zeros((2, N))
    for j, d in enumerate(days):
        q = np.asarray(P.x2[d], dtype=np.float32) @ beta[1:].astype(np.float32) + beta[0]
        y = np.nan_to_num(P.comp[d]) @ w
        ok = P.rowok[d]
        num[j % 2] += (y * q * ok).sum(axis=1); den[j % 2] += (q * q * ok).sum(axis=1); cnt[j % 2] += ok.sum(axis=1)
    use = cnt.sum(axis=0) >= MIN_BARS_STOCK
    with np.errstate(all="ignore"):
        mh, mo, me = num.sum(axis=0) / den.sum(axis=0), num[0] / den[0], num[1] / den[1]
    both = use & np.isfinite(mo) & np.isfinite(me)
    lo, hi = np.quantile(np.r_[mo[both], me[both]], [0.01, 0.99])
    rho = float(np.corrcoef(np.clip(mo[both], lo, hi), np.clip(me[both], lo, hi))[0, 1])
    rel = float(np.clip(2 * rho / (1 + rho), 0, 1)) if rho > -1 else 0.0
    m = np.ones(N)
    m[use] = np.clip(1 + rel * (np.clip(mh[use], lo, hi) - 1), M_LO, M_HI)
    m = np.where(np.isfinite(m), m, 1.0)
    return {"beta": beta, "m": m, "rho": rho, "rel": rel, "m_raw_q": np.round(np.quantile(mh[use], [0.1, 0.5, 0.9]), 3).tolist(), "m_q": np.round(np.quantile(m[use], [0.1, 0.5, 0.9]), 3).tolist(), "stocks": int(use.sum())}


def amounts(P: Panel2, d: int, L1: dict) -> tuple[np.ndarray, np.ndarray]:
    """某日各股票各半小时: (两个方向的异常的量 [2, 股票, 8], 压缩后的特征 [股票, 8, 264])。低于常态记 0。"""
    x = np.asarray(P.x2[d], dtype=np.float32)
    b = L1["beta"][1:].astype(np.float32)
    a = np.stack([x[:, :, :F1] @ b[:F1], x[:, :, F1:] @ b[F1:]]) * L1["m"][None, :, None]
    return np.maximum(a, 0), x


def explained(P: Panel2, days: np.ndarray, w: np.ndarray, L1: dict) -> float:
    sse = 0.0
    ys = []
    for d in days:
        x = np.asarray(P.x2[d], dtype=np.float32)
        q = (x @ L1["beta"][1:].astype(np.float32) + L1["beta"][0]) * L1["m"][:, None]
        y = np.nan_to_num(P.comp[d]) @ w
        ok = P.rowok[d]
        sse += float(((y - q)[ok] ** 2).sum()); ys.append(y[ok])
    yy = np.concatenate(ys)
    return float(1 - sse / ((yy - yy.mean()) ** 2).sum())


# ───────────────────────── 第二层: 像谁 ─────────────────────────
def listed_rows(P: Panel2, days: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ok = P.listed[days] & (P.nbd[days].max(axis=2) >= MIN_BARS)
    d, i = np.nonzero(ok)
    return days[d], i


def select(P: Panel2, tr: np.ndarray, t: str) -> dict:
    """上榜票-日上的 12 期截面回归 (交易日固定效应, 不带日线状态量) → 稀疏挑选。264 个特征一个都不先验剔除。"""
    d, i = listed_rows(P, tr)
    y, x = P.has[t][d, i].astype(float), P.ubar[d, i].astype(float)
    scale = x.std(axis=0); scale[scale == 0] = 1.0
    x = x / scale
    period = np.minimum(np.searchsorted(tr, d) * N_PERIOD // len(tr), N_PERIOD - 1)
    coef = np.full((N_PERIOD, P2), np.nan)
    for p in range(N_PERIOD):
        r = period == p
        if r.sum() < 40 or y[r].min() == y[r].max():
            continue
        yr, xr = R.demean(y[r, None], d[r])[:, 0], R.demean(x[r], d[r])
        coef[p] = (xr * yr[:, None]).sum(axis=0) / np.maximum((xr ** 2).sum(axis=0), 1e-12)
    n = np.isfinite(coef).sum(axis=0)
    with np.errstate(all="ignore"):
        tval = np.nanmean(coef, axis=0) / (np.nanstd(coef, axis=0, ddof=1) / np.sqrt(np.maximum(n, 1)))
    same = np.maximum((coef > 0).sum(axis=0), (coef < 0).sum(axis=0))
    keep = np.flatnonzero((np.abs(np.nan_to_num(tval)) >= T_MIN) & (same >= SIGN_MIN))
    out = {"n": int(len(y)), "pos": int(y.sum()), "kept": int(len(keep)), "sets": {}}
    if len(keep) == 0:
        return out
    order = keep[np.argsort(-np.abs(tval[keep]))][:60]                     # 稀疏挑选的候选: 过筛选的里 |t| 最大的 60 个 (控制计算量)
    yr, xr = R.demean(y[:, None], d)[:, 0], R.demean(x[:, order], d)
    for s in GRID_S:
        if str(min(s, len(order))) in out["sets"]:
            continue
        sub = R.best_subset(xr, yr, s)
        g = np.linalg.lstsq(xr[:, sub], yr, rcond=None)[0]
        out["sets"][str(len(sub))] = {"feat": [int(order[j]) for j in sub], "sign": np.sign(g).astype(int).tolist()}
    return out


def fit_like(P: Panel2, days: np.ndarray, t: str, feat: list[int]) -> dict:
    """在挑出的特征上对席位标签做逻辑回归 → 像的程度。"""
    d, i = listed_rows(P, days)
    y, x = P.has[t][d, i].astype(int), P.ubar[d, i][:, feat].astype(float)
    mu, sd = x.mean(axis=0), x.std(axis=0); sd[sd == 0] = 1.0
    m = LogisticRegression(C=1.0, max_iter=3000).fit((x - mu) / sd, y)
    return {"feat": list(feat), "mu": mu, "sd": sd, "gamma": m.coef_[0], "alpha": float(m.intercept_[0])}


def cs_sign(P: Panel2, days: np.ndarray, t: str, feat: list[int]) -> np.ndarray:
    d, i = listed_rows(P, days)
    y, x = P.has[t][d, i].astype(float), P.ubar[d, i][:, feat].astype(float)
    return np.sign(np.linalg.lstsq(R.demean(x, d), R.demean(y[:, None], d)[:, 0], rcond=None)[0])


def like(x: np.ndarray, mod: dict) -> np.ndarray:
    """x = [..., 264] 压缩后的特异波动 (半小时或全天均值) → 像的程度 (0, 1)。"""
    z = ((x[..., mod["feat"]] - mod["mu"]) / mod["sd"]) @ mod["gamma"] + mod["alpha"]
    return 1 / (1 + np.exp(-z))


def strengths(P: Panel2, days: np.ndarray, L1: dict, mods: dict, bars: bool = False) -> dict:
    """各目标的全天强度 [天, 股票] = Σ_半小时 异常的量 × 像的程度; 另给只看像的程度 (全天均值特征)、只看异常的量。"""
    N = len(P.codes)
    out = {k: np.full((len(days), N), np.nan, np.float32) for k in mods}
    lk = {k: np.full((len(days), N), np.nan, np.float32) for k in mods}
    amt = np.zeros((2, len(days), N), np.float32)
    bar = {k: np.zeros((len(days), N, NB), np.float32) for k in mods} if bars else None
    for j, d in enumerate(days):
        a, x = amounts(P, d, L1)
        amt[:, j] = a.sum(axis=2)
        live = P.traded[d] & (P.nbd[d].max(axis=1) >= MIN_BARS)
        for k, mod in mods.items():
            si = 0 if k.endswith("buy") else 1
            sb = a[si] * like(x, mod)
            out[k][j] = np.where(live, sb.sum(axis=1), np.nan)
            lk[k][j] = np.where(live, like(P.ubar[d], mod), np.nan)
            if bars:
                bar[k][j] = sb
    return {"s": out, "like": lk, "amt": amt, "bar": bar}


def auc_listed(P: Panel2, days: np.ndarray, t: str, score: np.ndarray) -> tuple[float, int, int]:
    ok = P.listed[days] & (P.nbd[days].max(axis=2) >= MIN_BARS) & np.isfinite(score)
    y = P.has[t][days][ok].astype(int)
    return M.auc(y, score[ok]), int(ok.sum()), int(y.sum())


def run(market: str) -> None:
    P = Panel2(market)
    rep = R.replicate(P.rule)
    print(rep[rep["区间"] == "2024"].round(3).to_string(index=False), flush=True)
    rows, folds, daily, bars, events = [], {}, [], [], []
    for tm in R.TEST_MONTHS:
        t0 = time.time()
        tr = P.idx([R.month_add(tm, -k) for k in range(R.VAL_M + 1, R.VAL_M + R.TRAIN_M + 1)])
        va = P.idx([R.month_add(tm, -k) for k in range(1, R.VAL_M + 1)])
        te = P.idx([tm])
        tv = np.concatenate([tr, va])
        z, rule = R.rule_model(P, tr, va)
        w = np.array([rule["coef"][k] for k in ("r_up", "r_dn", "r_amp", "r_to")])
        L1a = layer1(P, tr, w)
        L1 = layer1(P, tv, w)
        fold = {"rule": rule, "w": w.round(3).tolist(), "layer1": {"rho_train": round(L1a["rho"], 3), "rho": round(L1["rho"], 3), "rel": round(L1["rel"], 3), "m_raw_q": L1["m_raw_q"], "m_q": L1["m_q"],
                                                               "explained_val": round(explained(P, va, w, L1a), 4), "explained_test": round(explained(P, te, w, L1), 4)}, "targets": {}}
        # 第二层: 挑特征 → 验证窗定个数 → 剔方向翻转 → 9 个月重估
        mods, cand = {}, {}
        for t in TN:
            sel = select(P, tr, t)
            info = {"n_train": sel["n"], "pos_train": sel["pos"], "kept": sel["kept"]}
            if sel["sets"] and 0 < sel["pos"] < sel["n"]:
                cand[t] = {k: fit_like(P, tr, t, v["feat"]) for k, v in sel["sets"].items()}
                info["_sets"] = sel["sets"]
            fold["targets"][t] = info
        vall = strengths(P, va, L1a, {f"{k}|{t}": mod for t, c in cand.items() for k, mod in c.items()})["s"]   # 一遍算完全部候选 (键以目标名结尾, 方向由此判定)
        vres = {(t, k): vall[f"{k}|{t}"] for t, c in cand.items() for k in c}
        for t, c in cand.items():
            info = fold["targets"][t]
            val = {k: float(np.nanmean([auc_listed(P, va[P.month[va] == m], t, vres[(t, k)][P.month[va] == m])[0] for m in np.unique(P.month[va])])) for k in c}
            k = max(val, key=lambda q: val[q])
            v = info.pop("_sets")[k]
            stay = [j for j, sg in enumerate(cs_sign(P, va, t, v["feat"])) if sg == v["sign"][j]]
            info.update({"val_auc": {q: round(x, 4) for q, x in val.items()}, "s": int(k), "picked": [name_of(f) for f in v["feat"]], "dropped": [name_of(v["feat"][j]) for j in range(len(v["feat"])) if j not in stay]})
            if not stay:
                info["status"] = "挑出的特征在验证窗方向全部翻转"
                continue
            feat = [v["feat"][j] for j in stay]
            mods[t] = fit_like(P, tv, t, feat)
            info.update({"final": [name_of(f) for f in feat], "gamma": np.round(mods[t]["gamma"], 3).tolist(), "status": "ok"})
        for t in TN:
            fold["targets"][t].pop("_sets", None)
            fold["targets"][t].setdefault("status", "训练窗没有通过单特征筛选的特征")
        span = np.arange(max(te[0] - (R.STD_REF + R.LAG_D + R.EVENT + 5), 0), min(te[-1] + R.EVENT, len(P.days) - 1) + 1)
        pos = {d: k for k, d in enumerate(span)}
        te_s = np.array([pos[d] for d in te])
        res = strengths(P, span, L1, mods)
        resb = strengths(P, te, L1, mods, bars=True)
        N = len(P.codes)
        out_d = {"date": np.repeat(P.days[te], N), "thscode": np.tile(P.codes, len(te)), "z": z[te].ravel(), "listed": P.listed[te].ravel(),
                 "amt_buy": res["amt"][0][te_s].ravel(), "amt_sell": res["amt"][1][te_s].ravel()}
        out_b = {"date": np.repeat(P.days[te], N * NB), "thscode": np.tile(np.repeat(P.codes, NB), len(te)), "block": np.tile(np.arange(NB, dtype=np.int8), len(te) * N)}
        for t in TN:
            row = {"market": market, "month": tm, "target": t}
            if t not in mods:
                rows.append(row)
                out_d[t] = out_d[t + "_std"] = out_d[t + "_like"] = np.full(len(te) * N, np.nan, np.float32); out_b[t] = np.full(len(te) * N * NB, np.nan, np.float32)
                continue
            si = 0 if t.endswith("buy") else 1
            gs, lk = res["s"][t], res["like"][t]
            zs = R.standardize(gs)
            a_g, n_l, n_p = auc_listed(P, te, t, gs[te_s])
            ok = P.listed[te] & np.isfinite(zs[te_s])
            y = P.has[t][te]
            row.update({"n_listed": n_l, "n_pos": n_p, "auc": a_g, "auc_z": auc_listed(P, te, t, z[te])[0], "auc_like": auc_listed(P, te, t, lk[te_s])[0],
                        "auc_amt": auc_listed(P, te, t, np.where(np.isfinite(gs[te_s]), res["amt"][si][te_s], np.nan))[0], "auc_lag20": auc_listed(P, te, t, gs[te_s - R.LAG_D])[0],
                        "auc_like_lag20": auc_listed(P, te, t, lk[te_s - R.LAG_D])[0],
                        "sig_pos": float((zs[te_s][ok & y] > R.SIG).mean()) if (ok & y).any() else np.nan, "n_sig_pos": int((ok & y).sum()),
                        "sig_neg": float((zs[te_s][ok & ~y] > R.SIG).mean()) if (ok & ~y).any() else np.nan,
                        "sig_unlisted": float((zs[te_s][~P.listed[te] & np.isfinite(zs[te_s])] > R.SIG).mean()),
                        "zmean_pos": float(np.nanmean(zs[te_s][ok & y])) if (ok & y).any() else np.nan, "zmean_neg": float(np.nanmean(zs[te_s][ok & ~y])) if (ok & ~y).any() else np.nan})
            dd, ii = np.nonzero(P.listed[te])
            for o in range(-R.EVENT, R.EVENT + 1):
                q = te_s[dd] + o
                inb = (q >= 0) & (q < len(span))
                vo = np.full(len(dd), np.nan); vo[inb] = zs[q[inb], ii[inb]]
                yy = y[dd, ii]
                events.append({"market": market, "month": tm, "target": t, "offset": o, "sum_pos": float(np.nansum(vo[yy])), "n_pos": int(np.isfinite(vo[yy]).sum()),
                               "sum_neg": float(np.nansum(vo[~yy])), "n_neg": int(np.isfinite(vo[~yy]).sum())})
            out_d[t], out_d[t + "_std"], out_d[t + "_like"] = gs[te_s].ravel(), zs[te_s].ravel().astype(np.float32), lk[te_s].ravel()
            out_b[t] = resb["bar"][t].ravel()
            rows.append(row)
        folds[tm] = fold
        dfd = pd.DataFrame(out_d)
        daily.append(dfd[np.isfinite(dfd["z"])])
        bars.append(pd.DataFrame(out_b))
        done = [r for r in rows if r["month"] == tm and "auc" in r]
        print(f"[{market}] {tm}: 第一层 样本外解释比例 验证 {fold['layer1']['explained_val']} 检验 {fold['layer1']['explained_test']}, 倍数可信度 {fold['layer1']['rel']}; "
              f"{len(done)}/8 个目标有模型, 强度 {np.nanmean([r['auc'] for r in done]) if done else float('nan'):.3f} / 只看像谁 {np.nanmean([r['auc_like'] for r in done]) if done else float('nan'):.3f}; {time.time() - t0:.0f}s", flush=True)
    pd.DataFrame(rows).to_csv(OUT / f"e16_{market}_metrics.csv", index=False)
    pd.DataFrame(events).to_csv(OUT / f"e16_{market}_event.csv", index=False)
    (OUT / f"e16_{market}_folds.json").write_text(json.dumps(folds, ensure_ascii=False, indent=1), encoding="utf-8")
    pd.concat(daily, ignore_index=True).to_parquet(OUT / f"e16_{market}_strength.parquet", index=False)
    pd.concat(bars, ignore_index=True).to_parquet(OUT / f"e16_{market}_strength_bar.parquet", index=False)


def name_of(f: int) -> str:
    return ("买:" if f < F1 else "卖:") + Q2.FEATS[f % F1]


def report() -> None:
    pd.set_option("display.width", 280); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
    for mk in ("SZ", "SH"):
        if not (OUT / f"e16_{mk}_metrics.csv").exists():
            continue
        m = pd.read_csv(OUT / f"e16_{mk}_metrics.csv")
        folds = json.loads((OUT / f"e16_{mk}_folds.json").read_text(encoding="utf-8"))
        for tag, col in (("e15", "auc"), ("e14", None)):
            if tag == "e15" and (OUT / f"e15_{mk}_metrics.csv").exists():
                e = pd.read_csv(OUT / f"e15_{mk}_metrics.csv")[["month", "target", "auc"]].rename(columns={"auc": "auc_e15"})
                m = m.merge(e, on=["month", "target"], how="left")
            if tag == "e14":
                e = R.e14_auc(mk)
                if len(e):
                    m = m.merge(e, on=["market", "month", "target"], how="left")
        ev = pd.read_csv(OUT / f"e16_{mk}_event.csv")
        print(f"\n================ {mk} ================")
        l1 = pd.DataFrame({k: v["layer1"] for k, v in folds.items()}).T
        print("第一层 (异常的量): 样本外解释比例 验证 / 检验, 奇偶日两半倍数的相关, 倍数可信度"); print(l1[["explained_val", "explained_test", "rho", "rel"]].astype(float).round(3).T.to_string())
        print("倍数分位 (10% / 50% / 90%), 收缩前:", np.round(np.mean([v["layer1"]["m_raw_q"] for v in folds.values()], axis=0), 2).tolist(), "收缩后:", np.round(np.mean([v["layer1"]["m_q"] for v in folds.values()], axis=0), 2).tolist())
        m["auc_zbest"] = np.maximum(m["auc_z"], 1 - m["auc_z"])
        g = m.groupby("target", sort=False)
        tab = pd.DataFrame({"有模型的月数": g["auc"].count(), "强度": g["auc"].mean(), "高于0.5的月数": g["auc"].apply(lambda x: int((x > 0.5).sum())), "只看像谁": g["auc_like"].mean(), "只看异常的量": g["auc_amt"].mean(),
                            "异动程度": g["auc_zbest"].mean(), "20日前的强度": g["auc_lag20"].mean(), "20日前的像谁": g["auc_like_lag20"].mean(),
                            "E15强度": g["auc_e15"].mean() if "auc_e15" in m else np.nan, "水平量模型E14": g["auc_e14"].mean() if "auc_e14" in m else np.nan,
                            "上榜票-日": g["n_listed"].sum(), "其中有该席位": g["n_pos"].sum()})
        wv = m.dropna(subset=["sig_pos"])
        sig = wv.groupby("target", sort=False).apply(lambda x: pd.Series({"有该席位: 信号占比": np.average(x["sig_pos"], weights=x["n_sig_pos"]), "无该席位: 信号占比": x["sig_neg"].mean(), "未上榜: 信号占比": x["sig_unlisted"].mean()}))
        tab = tab.join(sig).reindex(TN)
        print(tab.round(3).to_string())
        A = (tab["有该席位: 信号占比"] >= 0.15) & (tab["有该席位: 信号占比"] > tab["无该席位: 信号占比"])
        Bc = (tab["强度"] >= 0.60) & (tab["高于0.5的月数"] >= 9)
        Cc = tab["强度"] > tab["异动程度"]
        Dc = tab["20日前的强度"] < 0.53
        print("判据 (8 个目标里通过的个数; 门槛 6): A 异动信号", int(A.sum()), "| B 认得出是谁", int(Bc.sum()), "| C 高于异动程度本身", int(Cc.sum()), "| D 20 日前的强度无效", int(Dc.sum()))
        print(pd.DataFrame({"A": A, "B": Bc, "C": Cc, "D": Dc}).T.to_string())
        e = ev.groupby(["target", "offset"])[["sum_pos", "n_pos", "sum_neg", "n_neg"]].sum()
        print("上榜日前后的标准化强度均值 (榜上有该类席位):"); print((e["sum_pos"] / e["n_pos"]).unstack("offset").reindex(TN)[[-10, -5, -2, -1, 0, 1, 2, 5, 10]].round(2).to_string())
        print("同上 (榜上没有该类席位的上榜票-日):"); print((e["sum_neg"] / e["n_neg"]).unstack("offset").reindex(TN)[[-10, -5, -2, -1, 0, 1, 2, 5, 10]].round(2).to_string())
        pick: dict = {}
        for v in folds.values():
            for t, x in v["targets"].items():
                for f, gm in zip(x.get("final", []), x.get("gamma", [])):
                    pick.setdefault(t, {}).setdefault(f, []).append(np.sign(gm))
        print("各目标最终用到的特征 (括号 = 12 轮里入选次数; 只列 ≥ 4 次的):")
        for t in TN:
            it = sorted(pick.get(t, {}).items(), key=lambda kv: -len(kv[1]))
            print(f"  {t}: " + ", ".join(f"{'+' if np.mean(sg) > 0 else '−'}{f}({len(sg)})" for f, sg in it if len(sg) >= 4))
        print("各轮各目标的状态:", pd.Series([x.get("status", "?") for v in folds.values() for x in v["targets"].values()]).value_counts().to_dict(),
              "| 挑出的特征个数均值", round(float(np.mean([len(x.get("final", [])) for v in folds.values() for x in v["targets"].values()])), 1),
              "| 过单特征筛选的个数均值", round(float(np.mean([x["kept"] for v in folds.values() for x in v["targets"].values()])), 1))
        sd = pd.read_parquet(OUT / f"e16_{mk}_strength.parquet", columns=["z", "listed", "amt_buy", "amt_sell"] + TN)
        print("8 条强度与异动程度、异常的量的秩相关 —— 只看上榜票-日:"); print(sd.loc[sd["listed"], ["z", "amt_buy", "amt_sell"] + TN].corr(method="spearman").round(2).to_string())


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "run":
        run(sys.argv[2])
    elif len(sys.argv) >= 2 and sys.argv[1] == "report":
        report()
    else:
        print(__doc__)
