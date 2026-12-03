"""个股层面的纸面组合回测 (总课题 SPEC.4.19 的共同口径), r10–r13 共用。
月末定权重, 次月首个交易日收盘换仓, 持有到再下月首个交易日收盘; 按个股实际换手扣费 (单边千分之 1.5)。
面板与风格得分取自风格子项目 (style_lib / nation_lib), 保证股票范围、换仓日、风格指数与其一致。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
SIM = HERE.parents[2] / "style_index_monitor"
sys.path.insert(0, str(SIM / "exploration"))
import style_lib as L  # noqa: E402
import nation_lib as N  # noqa: E402

#: 延伸模式 (SPEC.4.30; STYLE_LIVE=1): 读风格子项目的延伸产物, 本项目产物落 live/rounds/
SIMR = L.PROJ / "rounds"
ROUNDS = HERE.parents[1] / "live" / "rounds" if L.LIVE else HERE.parents[1] / "rounds"
COST = 0.0015
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]                                 # 六风格 (SPEC.4.66; 大市值 = big)
CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长", "nation": "国家", "big": "大市值"}
COL = {"lvd": "#2a78d6", "micro": "#eb6834", "valq": "#1baf7a", "growth": "#eda100", "nation": "#8a5cd6", "big": "#5b6b7f"}


class Ctx:
    """面板 + 六风格得分 (五风格 + 大市值) + 风格指数的个股权重。"""

    def __init__(self):
        self.P = L.build_cache()
        self.S5, _ = N.five_style(self.P)
        self.S5["big"] = pd.read_parquet(N.R13 / "style_score_big.parquet").reindex(index=self.P["sig"], columns=self.P["cols"])   # 大市值 (风格子项目 SPEC.4.46)
        self.E = L.Engine(self.P)
        P = self.P
        self.sig, self.cols, self.T, self.n = P["sig"], P["cols"], len(P["sig"]), len(P["cols"])
        self.U, self.MV = self.E.univ, self.E.mv
        self.RET = P["ret"].values.astype(float)
        px = P["idx_px"]["H00985.INDX"]
        self.bench = pd.Series(px.reindex(P["exit"]).values / px.reindex(P["entry"]).values - 1, index=self.sig)
        self.exit = P["exit"]

    def weights_from_picks(self, picks, scheme="sqrt_mv"):
        W = np.zeros((self.T, self.n), dtype=np.float32)
        for k, p in enumerate(picks):
            if len(p) == 0:
                continue
            w = np.sqrt(self.MV[k, p]) if scheme == "sqrt_mv" else (self.MV[k, p] if scheme == "mv" else np.ones(len(p)))
            W[k, p] = w / w.sum()
        return W

    def style_weights(self):
        return {s: self.weights_from_picks(self.E.picks(self.S5[s])) for s in STY}

    def run(self, W: np.ndarray, start: int = 0) -> pd.DataFrame:
        """W: T × n 目标权重 (每行和为 1 或全 0)。返回逐期 毛收益 / 换手 (单边) / 净收益。"""
        rows, prev = [], None
        for k in range(start, self.T):
            w = W[k].astype(float)
            if w.sum() <= 0:
                rows.append((np.nan, np.nan, np.nan)); prev = None; continue
            r = np.nan_to_num(self.RET[k])                          # 持有期内无价格的股票按 0 收益 (停牌)
            gross = float((w * r).sum())
            turn = 1.0 if prev is None else float(np.abs(w - prev).sum() / 2)
            rows.append((gross, turn, gross - 2 * COST * turn))
            d = w * (1 + r); prev = d / d.sum()
        return pd.DataFrame(rows, columns=["gross", "turn", "net"], index=self.sig[start:])


def perf(r: pd.Series, b: pd.Series) -> dict:
    r = r.dropna(); b = b.reindex(r.index)
    nav, yrs = (1 + r).cumprod(), len(r) / 12
    x = np.log1p(r) - np.log1p(b); xn = np.exp(x.cumsum())
    return {"年化收益%": float(nav.iloc[-1] ** (1 / yrs) - 1) * 100, "年化波动%": float(r.std() * np.sqrt(12)) * 100, "最大回撤%": float((nav / nav.cummax() - 1).min()) * 100,
            "年化超额%": float(x.mean() * 1200), "跟踪误差%": float(x.std() * np.sqrt(12) * 100), "信息比率": float(x.mean() / x.std() * np.sqrt(12)) if x.std() > 0 else np.nan,
            "超额最大回撤%": float((xn / xn.cummax() - 1).min()) * 100, "超额t": float(x.mean() / x.std() * np.sqrt(len(x))) if x.std() > 0 else np.nan, "月数": int(len(r))}


def diff_t(a: pd.Series, b: pd.Series) -> tuple[float, float]:
    """a 相对 b 的年化对数收益差与 t 值。"""
    x = (np.log1p(a) - np.log1p(b)).dropna()
    return float(x.mean() * 1200), float(x.mean() / x.std() * np.sqrt(len(x))) if x.std() > 0 else np.nan
