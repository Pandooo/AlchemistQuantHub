"""风格配置研究的公共底座 (第五十二轮起): 月度日历、风格指数持有段对齐、个股层面合并计费、统计指标。

- 信号: 每月最后一个交易日; 换仓: 次月首个交易日收盘; 持有到再下个月首个交易日收盘 (P13)。
- 风格指数毛日收益与存档逐日一致 (style_index_net.style_books 核对); 信号只应使用信号日及之前的毛日收益。
- 个股层面合并计费: 各风格成分按配置权重合成一个股票组合 (可另加一块中证全指), 按权重变动 (含持有期漂移) 计换手, 单边千 1.5。
用法: 须在延伸样本上运行 (STYLE_LIVE=1)。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1] / "style_index_monitor" / "exploration"))
import eval_lib as EV  # noqa: E402
import style_index_net as SN  # noqa: E402
import style_lib as L  # noqa: E402

STY = ["lvd", "micro", "valq", "growth", "nation", "big"]
CN = dict(zip(STY, ["低波红利", "小微", "价值", "成长", "国家", "大市值"]))
SRC = HERE.parents[1] / "style_index_monitor" / "live" / "rounds" / "r13" / "results"
C1, HIST, LOOK, START = SN.C1, 24, 63, pd.Timestamp("2013-01-01")
EW = np.full(6, 1 / 6)


class Ctx:
    def __init__(self):
        self.P = P = L.build_cache(); self.E = E = L.Engine(P)
        self.BK = BK = SN.style_books(P, E, SRC, STY)
        RD = pd.DataFrame({s: BK[s].gross for s in STY}); RD["bench"] = E.bench.reindex(RD.index)
        assert RD.notna().all().all()
        self.RD, self.DAYS = RD, RD.index
        sig = self.DAYS.to_series().groupby(self.DAYS.to_period("M")).max()
        self.SIG = SIG = pd.DatetimeIndex(sig[sig.dt.to_period("M") < self.DAYS[-1].to_period("M")].to_numpy())
        self.POS = POS = self.DAYS.get_indexer(SIG); self.NK = NK = len(SIG)
        jof = {d: j for j, d in enumerate(pd.DatetimeIndex(P["sig"]))}
        self.J = J = np.array([jof.get(d, -1) for d in SIG])
        for k in range(NK - 1):
            if J[k] >= 0:
                assert P["entry"][J[k]] == self.DAYS[POS[k] + 1] and P["exit"][J[k]] == self.DAYS[POS[k + 1] + 1], SIG[k]
        self.A = A = RD.to_numpy()
        nav = np.cumprod(1 + A, axis=0); self.REL = nav[POS][:, :6] / nav[POS][:, [6]]
        self.HG = np.full((NK, 7), np.nan)                       # 持有段毛收益 (六风格 + 基准)
        for k in range(NK - 1):
            self.HG[k] = np.prod(1 + A[POS[k] + 2: POS[k + 1] + 2], axis=0) - 1
        AN = pd.DataFrame({s: BK[s].net for s in STY}).reindex(self.DAYS).to_numpy()
        self.HN = np.full((NK, 6), np.nan)                       # 持有段净收益 (扣指数内部调成分费)
        for k in range(NK - 1):
            self.HN[k] = np.prod(1 + AN[POS[k] + 2: POS[k + 1] + 2], axis=0) - 1
        self.EVAL = (SIG >= START) & np.isfinite(self.HG[:, 6]) & (J >= 0)
        self.IDX = SIG[self.EVAL]; self.KE = np.flatnonzero(self.EVAL); self.NS = len(P["cols"])
        self.EWW = np.tile(EW, (NK, 1))

    # ── 波动 (只用信号日及之前 n 个交易日) ──
    def vol(self, k: int, daily: np.ndarray, n: int = LOOK) -> float:
        """daily: 与 DAYS 对齐的日收益序列 (一维)。"""
        if self.POS[k] + 1 < n:
            return np.nan
        w = daily[self.POS[k] + 1 - n: self.POS[k] + 1]
        return np.std(w, ddof=1) * np.sqrt(252) if np.isfinite(w).all() else np.nan

    def lam_from(self, sig_: np.ndarray, base: str = "all") -> np.ndarray:
        lam = np.ones(len(sig_))
        for k in range(len(sig_)):
            h = sig_[:k][np.isfinite(sig_[:k])]
            if base == "roll60":
                h = h[-60:]
            if np.isfinite(sig_[k]) and len(h) >= HIST:
                lam[k] = min(1.0, np.median(h) / sig_[k])
        return lam

    # ── 个股层面合并计费 ──
    def stock_level(self, W: np.ndarray, mult: float = 1.0, keep: bool = False, wb: np.ndarray | None = None) -> dict:
        """W: NK × 6 风格配置权重; wb: NK 中证全指权重 (可选, 与 W 合计为 1)。返回月度对数超额 (净)、每期单边换手。"""
        wb = np.zeros(self.NK) if wb is None else wb
        prev_u = prev_b = None; net, turn, trades = [], [], {}
        for k in range(self.NK - 1):
            j = self.J[k]
            if j < 0:
                prev_u = None; continue
            R = self.HG[k, :6]; v = np.zeros(self.NS); u = np.zeros(self.NS)
            for i, s in enumerate(STY):
                if W[k, i] > 0:
                    np.add.at(v, self.BK[s].picks[j], W[k, i] * self.BK[s].w0[j])
                    np.add.at(u, self.BK[s].picks[j], W[k, i] * (1 + R[i]) * self.BK[s].wend[j])
            ub = wb[k] * (1 + self.HG[k, 6]); tot = u.sum() + ub
            if prev_u is None:
                t = 1.0
            else:
                t = 0.5 * (np.abs(v - prev_u).sum() + abs(wb[k] - prev_b))
                if keep:
                    trades[k] = np.abs(v - prev_u)
            prev_u, prev_b = u / tot, ub / tot
            if self.EVAL[k]:
                g = float(W[k] @ R + wb[k] * self.HG[k, 6]); n = (1 + g) * (1 - 2 * t * C1 * mult) - 1
                net.append(np.log1p(n) - np.log1p(self.HG[k, 6])); turn.append(t)
        return {"x": pd.Series(net, index=self.IDX), "turn": np.array(turn), "trades": trades}

    # ── 指数层面计费 (诊断用, 快): 指数内部调成分费 + 配置换手费 ──
    def index_level(self, W: np.ndarray) -> pd.Series:
        Wv = W[self.EVAL]; turn = np.r_[0.0, np.abs(np.diff(Wv, axis=0)).sum(1) / 2]
        net = (Wv * self.HN[self.EVAL]).sum(1) - turn * 2 * C1
        return pd.Series(np.log1p(net) - np.log1p(self.HG[self.EVAL, 6]), index=self.IDX)


def stats(x: pd.Series) -> dict:
    nav = x.cumsum(); n5 = int(np.ceil(0.05 * len(x)))
    return {"年化%": x.mean() * 1200, "跟踪误差%": x.std() * np.sqrt(12) * 100, "信息比率": x.mean() / x.std() * np.sqrt(12),
            "最大回撤%": float((nav - nav.cummax()).min() * 100), "最差12月%": float(x.rolling(12).sum().min() * 100),
            "最差5%月均%": float(np.sort(x.to_numpy())[:n5].mean() * 100), "月胜率%": float((x > 0).mean() * 100)}


KEYS = ["最大回撤", "最差12月", "最差5%月均"]


def risk(x: pd.Series) -> dict:
    nav = x.cumsum(); n5 = int(np.ceil(0.05 * len(x)))
    return {"最大回撤": float((nav - nav.cummax()).min()), "最差12月": float(x.rolling(12).sum().min()),
            "最差5%月均": float(np.sort(x.to_numpy())[:n5].mean())}


def halves_dd(x: pd.Series):
    f = lambda s: float((s.cumsum() - s.cumsum().cummax()).min())  # noqa: E731
    return f(x[x.index < EV.H2]), f(x[x.index >= EV.H2])
