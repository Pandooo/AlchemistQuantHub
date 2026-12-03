"""风格指数: 可选池 (规模下限) → 取得分最高 10% → 流通市值平方根加权 → 持有到下一个换仓日。

复刻研究的指数引擎 (style_lib.Engine 的 pick_pool / picks / _w / _hold) 与扣费口径
(macro_style_framework/exploration/style_index_net.build_index)。月末定成分、次月首个交易日收盘换仓;
换仓日当天的收益属于上一期持有段 (收盘成交), 新成分从换仓日次日起计收益 (P13)。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import constants as K


def pick_pool(univ: np.ndarray, mv: np.ndarray, cover: float = K.POOL_COVER) -> np.ndarray:
    """可选池 (期 × 股票): 可投股票按流通市值从大到小, 累计占比 ≤ cover 的股票加上越过 cover 的那一只 (SPEC.4.47)。"""
    pool = np.zeros_like(univ, dtype=bool)
    for k in range(univ.shape[0]):
        ix = np.flatnonzero(univ[k] & ~np.isnan(mv[k]))
        if not len(ix):
            continue
        o = ix[np.argsort(-mv[k, ix], kind="stable")]
        cs = np.cumsum(mv[k, o]) / mv[k, o].sum()
        pool[k, o[:int(np.searchsorted(cs, cover, side="left")) + 1]] = True
    return pool


@dataclass
class IndexBook:
    picks: list            # 每期成分 (股票列下标, 按得分从低到高)
    w0: list               # 每期期初权重 (与 picks 对齐)
    wend: list             # 每期期末漂移后权重 (归一)
    turn: np.ndarray       # 每期单边换手 (首期记 1)
    gross: pd.Series       # 日收益 (不扣费)
    net: pd.Series         # 日收益 (扣费)


class IndexEngine:
    def __init__(self, P: dict):
        self.px = P["px"].values.astype("float64")
        self.days = P["days"]
        pos = {d: i for i, d in enumerate(self.days)}
        self.e = [pos[d] for d in P["entry"]]
        self.x = [pos[d] for d in P["exit"]]
        self.univ = P["univ"].values
        self.mv = P["mv"].values.astype("float64")
        self.pool = pick_pool(self.univ, self.mv)
        self.n_pool = self.pool.sum(axis=1)
        self.out_days = self.days[self.e[0] + 1: self.x[-1] + 1]

    def picks(self, score: pd.DataFrame) -> list[np.ndarray]:
        R = score.values
        out = []
        for k in range(len(self.e)):
            r = R[k]
            ok = np.flatnonzero(~np.isnan(r) & self.pool[k])
            n = min(max(int(self.n_pool[k] * K.TOP_PCT), K.MIN_PICKS), len(ok))
            out.append(ok[np.argsort(r[ok], kind="stable")[-n:]])
        return out

    def _w(self, k: int, pick: np.ndarray) -> np.ndarray:
        w = np.sqrt(self.mv[k, pick])
        return w / w.sum()

    def _hold(self, k: int, pick: np.ndarray, w0: np.ndarray) -> np.ndarray:
        blk = self.px[self.e[k]: self.x[k] + 1][:, pick]
        val = (blk / blk[0]) @ w0
        return val[1:] / val[:-1] - 1

    def book(self, score: pd.DataFrame, c1: float = K.SINGLE_SIDE_COST) -> IndexBook:
        sg, sn, w0s, wends, turns, prev = [], [], [], [], [], None
        picks = self.picks(score)
        for k, p in enumerate(picks):
            w0 = self._w(k, p)
            seg = self._hold(k, p, w0)
            t = 1.0 if prev is None else 0.5 * pd.Series(w0, index=p).sub(prev, fill_value=0).abs().sum()
            blk = self.px[self.e[k]: self.x[k] + 1][:, p]
            end = w0 * blk[-1] / blk[0]
            end = end / end.sum()
            prev = pd.Series(end, index=p)
            net = seg.copy()
            net[0] = (1 + net[0]) * (1 - 2 * t * c1) - 1
            sg.append(seg); sn.append(net); w0s.append(w0); wends.append(end); turns.append(t)
        return IndexBook(list(picks), w0s, wends, np.array(turns),
                         pd.Series(np.concatenate(sg), index=self.out_days), pd.Series(np.concatenate(sn), index=self.out_days))


def build_books(P: dict, S: dict[str, pd.DataFrame]) -> dict[str, IndexBook]:
    E = IndexEngine(P)
    return {s: E.book(S[s]) for s in K.STYLES}
