"""因子合成增强的共用部件 (总课题 SPEC.4.21 / 4.22): 读因子月末排序分位缓存; 算因子在任意股票池内的月度秩相关;
只用已走完的持有期选因子; 合成打分; 在池内按合成分取头部。r12 (风格增强) 与 r13 (分域增强) 共用。"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[5]
LIVE = os.environ.get("STYLE_LIVE") == "1"                                                    # 延伸模式 (SPEC.4.30): 用行追加出来的延伸缓存
CACHE = ROOT / ".data" / "cache" / ("panyue_macro_factor_monthend_live" if LIVE else "panyue_macro_factor_monthend")
WIN, GAP, MIN_VALID, T_MIN = 60, 2, 48, 2.0            # 评估窗 60 个月; 第 t−1 期月末尚未走完, 所以止于 t−2
T0 = WIN + GAP                                         # 第一个可以选因子的月份序号


class Factors:
    def __init__(self):
        self.R = np.load(CACHE / "rank_f16.npy")                       # 因子 × 月末 × 股票, 股票范围内的排序分位
        self.meta = pd.read_parquet(CACHE / "meta.parquet").sort_index()
        self.codes = self.meta["code"].values
        self.model = self.meta["model_type"].values.astype(bool)
        self.F, self.T, self.n = self.R.shape
        self.shape = json.loads((CACHE / "shape.json").read_text(encoding="utf-8"))

    def domain_ic(self, dom: np.ndarray, RET: np.ndarray, min_n: int = 100) -> np.ndarray:
        """因子在股票池内的月度秩相关 (因子 × 月)。dom: 月 × 股票 的布尔阵。因子覆盖不足池内一半的月份记缺失。"""
        IC = np.full((self.F, self.T), np.nan, dtype=np.float32)
        for t in range(self.T):
            idx = np.flatnonzero(dom[t] & ~np.isnan(RET[t]))
            if len(idx) < min_n:
                continue
            X = pd.DataFrame(self.R[:, t, idx].astype(np.float32)).rank(axis=1).values          # 池内重排 (缺失保留)
            y = pd.Series(RET[t, idx]).rank().values
            ok = ~np.isnan(X); cnt = ok.sum(axis=1)
            Xz = np.where(ok, X, 0.0); yz = np.where(ok, y[None, :], 0.0)
            with np.errstate(invalid="ignore", divide="ignore"):
                mx, my = Xz.sum(axis=1) / cnt, yz.sum(axis=1) / cnt
                cov = (Xz * yz).sum(axis=1) / cnt - mx * my
                vx, vy = (Xz ** 2).sum(axis=1) / cnt - mx ** 2, (yz ** 2).sum(axis=1) / cnt - my ** 2
                ic = cov / np.sqrt(vx * vy)
            ic[cnt < len(idx) * 0.5] = np.nan
            IC[:, t] = ic
        return IC

    @staticmethod
    def tstat(IC: np.ndarray, t: int) -> np.ndarray:
        """月末 t 可用的 t 值: 第 t−61 至 t−2 期。"""
        w = IC[:, t - GAP - WIN + 1: t - GAP + 1]
        cnt = (~np.isnan(w)).sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            ts = np.nanmean(w, axis=1) / np.nanstd(w, axis=1, ddof=1) * np.sqrt(cnt)
        ts[cnt < MIN_VALID] = np.nan
        return ts

    def select(self, IC: np.ndarray, t: int, n_factors: int, exclude: np.ndarray | None = None):
        ts = self.tstat(IC, t)
        if exclude is not None:
            ts = np.where(exclude, np.nan, ts)
        cand = np.flatnonzero(np.abs(np.nan_to_num(ts)) >= T_MIN)
        cand = cand[np.argsort(-np.abs(ts[cand]), kind="stable")][:n_factors]
        return cand, np.sign(ts[cand])

    def composite(self, t: int, fidx: np.ndarray, signs: np.ndarray, idx: np.ndarray) -> np.ndarray:
        """池内股票 idx 的合成分: 入选因子排序分位 (按方向) 的等权平均; 可用因子不足一半的记缺失。"""
        if len(fidx) == 0:
            return np.full(len(idx), np.nan)
        X = self.R[fidx, t][:, idx].astype(np.float32)
        ok = ~np.isnan(X)
        s = np.where(ok, (X - 0.5) * signs[:, None], 0.0).sum(axis=0) / np.maximum(ok.sum(axis=0), 1)
        s[ok.sum(axis=0) < max(1, len(fidx) / 2)] = np.nan
        return s


def top_by_score(idx: np.ndarray, score: np.ndarray, k: int) -> np.ndarray:
    ok = ~np.isnan(score)
    o = np.argsort(score[ok], kind="stable")[-k:]
    return idx[ok][o]
