#!/usr/bin/env python3
"""Stage-2 因子择时 · S&P 500 域统一评估框架。

所有择时策略共用同一记分卡, 保证可比:
  域   = S&P 500 PIT 成分 (941 份历史快照, 日均 497 只)
  组合 = 域内分数 Top-N 等权, T0 出信号 / T+1 收盘建仓 (P13), 持有到下个信号日 T+1
  费率 = 单边千 1.5 按换手计 (P13), 首建仓与期末清算各计一次
  基准 = ^SP500TR (全收益, 与复权价净值同口径)
  相位 = 月末(me) + 20 交易日步长的 4 个起点偏移 (0/5/10/15) —— 经验 rebalance-phase-sensitivity:
         单相位格点全是假象, 必须 5 相位同看

判据 (「稳定跑赢」的操作化定义):
  ① 5 相位超额**全部为正**       ② 最差相位超额 > 0
  ③ 逐年正超额 ≥ 5/7 年          ④ 最差年超额不至于毁掉全期
只报平台不报尖点 (SPEC 0.4.2 尖点纪律)。
"""
from __future__ import annotations
import json, sys, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import index_domain_backtest as IDB          # noqa: E402
from gild_vs_fmp_backtest import _wide       # noqa: E402

COST = 0.0015
PPY = 252
PHASES = ("me", 0, 5, 10, 15)
BENCH = "^SP500TR"


def _daily_paths(close: np.ndarray, weights: list[np.ndarray], entry: np.ndarray,
                 exit_: np.ndarray, cost: float = COST) -> tuple[np.ndarray, np.ndarray]:
    """逐日 NAV + 逐期换手 (口径同 multi_universe_daily.daily_paths)。"""
    T = exit_[-1] - entry[0] + 1
    nav = np.full(T, np.nan); turn = np.zeros(len(entry) + 1)
    level = 1.0; prev = None
    for i, (ep, xp) in enumerate(zip(entry, exit_, strict=True)):
        w = weights[i]
        turn[i] = np.abs(w - prev).sum() if prev is not None else w.sum()
        level *= (1.0 - cost * turn[i])
        px = close[ep:xp + 1]
        p = pd.DataFrame(px).ffill().to_numpy()
        base = p[0]; ok = np.isfinite(base) & (base > 0) & (w > 0)
        ratio = np.ones_like(px); ratio[:, ok] = p[:, ok] / base[ok]
        vals = w[None, :] * ratio
        gross = (1.0 - w.sum()) + vals.sum(axis=1)
        seg = level * gross
        a = ep - entry[0]; nav[a:a + len(seg)] = seg
        level = seg[-1]
        prev = vals[-1] / gross[-1] if gross[-1] > 0 else np.zeros_like(w)
    turn[-1] = np.abs(prev).sum() if prev is not None else 0.0
    nav[-1] *= (1.0 - cost * turn[-1])
    return nav, turn


class SP500Evaluator:
    """加载底座, 提供 `score → 记分卡` 的单一入口。"""

    def __init__(self, base: str | Path):
        b = Path(base)
        ax = np.load(b / "axis.npz", allow_pickle=True)
        self.dates = pd.DatetimeIndex(ax["dates"].astype("datetime64[ns]"))
        self.symbols = np.asarray(ax["symbols"]).astype(str)
        self.sp_mask = ax["sp_mask"]; self.elig = ax["elig"]
        self.close = ax["adj_sp"].astype("float64")
        self.meta = json.loads((b / "meta.json").read_text(encoding="utf-8"))
        self.names = self.meta["names"]
        self.T, self.N = self.close.shape
        self._expo = None
        self.head_ret = pd.read_parquet(b / "head_ret.parquet")
        self.head_ic = pd.read_parquet(b / "head_ic.parquet")
        s = _wide(IDB.BENCH_MATRIX)[BENCH].dropna()
        self.bench = s.reindex(self.dates, method="ffill")
        self.years = sorted({d.year for d in self.dates})

    @property
    def expo(self) -> np.ndarray:
        if self._expo is None:
            self._expo = np.load(Path(self.meta_dir) / "expo.npy", mmap_mode="r") if hasattr(self, "meta_dir") else None
        return self._expo

    def load_expo(self, base: str | Path) -> np.ndarray:
        if self._expo is None:
            self._expo = np.load(Path(base) / "expo.npy")
        return self._expo

    # ── 分数合成 ────────────────────────────────────────────────
    def score_from_weights(self, w: np.ndarray, base: str | Path) -> np.ndarray:
        """w (T,96) 头权重 → (T,N) 截面分数。头暴露已是全池截面 zscore, 直接线性加权。"""
        X = self.load_expo(base)
        assert w.shape == (self.T, X.shape[2]), f"权重形状 {w.shape} != {(self.T, X.shape[2])}"
        Xf = np.where(np.isfinite(X), X, 0.0)
        cnt = np.isfinite(X).astype("float32")
        num = np.einsum("tnh,th->tn", Xf, w.astype("float32"))
        den = np.einsum("tnh,th->tn", cnt, np.abs(w).astype("float32"))
        out = np.where(den > 0, num, np.nan)
        out[~self.elig] = np.nan
        return out

    # ── 单相位回测 ──────────────────────────────────────────────
    def signal_pos(self, phase) -> np.ndarray:
        if phase == "me":
            s = pd.Series(np.arange(self.T), index=self.dates)
            sig = s.groupby(self.dates.to_period("M")).max().to_numpy()
        else:
            sig = np.arange(int(phase), self.T, 20)
        return sig[sig + 1 < self.T]

    def run_phase(self, score: np.ndarray, phase, top_n: int, *, buffer: float = 1.0,
                  cost: float = COST, exposure: np.ndarray | None = None,
                  start: str | None = None, end: str | None = None) -> dict:
        """buffer>1: 换手缓冲带 —— 已持有的票只要仍排在 Top(buffer×N) 内就保留 (先留旧票, 再用新票补齐)。
        exposure: (T,) 逐日目标仓位 ∈ [0,1], 在信号日取值, 余额为现金 (组合层 beta/波动率择时)。"""
        sig = self.signal_pos(phase)
        if start is not None:
            sig = sig[self.dates[sig] >= pd.Timestamp(start)]
        if end is not None:
            sig = sig[self.dates[sig] <= pd.Timestamp(end)]
        ent = sig + 1
        last = self.T - 1 if end is None else int(np.searchsorted(self.dates, pd.Timestamp(end), "right") - 1)
        ext = np.r_[ent[1:], last]
        keep = ext > ent
        sig, ent, ext = sig[keep], ent[keep], ext[keep]
        W, nsel = [], []
        held: np.ndarray = np.array([], dtype=int)
        for sp, ep in zip(sig, ent, strict=True):
            s = score[sp]
            ok = np.isfinite(s) & self.sp_mask[sp] & np.isfinite(self.close[ep]) & (self.close[ep] > 0)
            idx = np.flatnonzero(ok); nsel.append(len(idx))
            w = np.zeros(self.N)
            if len(idx) >= top_n:
                order = idx[np.argsort(s[idx], kind="stable")][::-1]      # 降序: 高分在前
                if buffer > 1.0 and len(held):
                    wide = set(order[:int(round(top_n * buffer))].tolist())
                    keep_ = [i for i in held if i in wide]                # 旧票仍在宽带内 → 留
                    pick = list(keep_)[:top_n]
                    for i in order:
                        if len(pick) >= top_n: break
                        if i not in pick: pick.append(int(i))
                    sel = np.asarray(pick[:top_n], dtype=int)
                else:
                    sel = order[:top_n]
                lev = 1.0 if exposure is None else float(np.clip(exposure[sp], 0.0, 1.0))
                w[sel] = lev / top_n
                held = sel
            W.append(w)
        nav, turn = _daily_paths(self.close, W, ent, ext, cost)
        axis = self.dates[ent[0]:ext[-1] + 1]
        nav = pd.Series(nav, index=axis)
        bm = self.bench.reindex(axis, method="ffill"); bm = bm / bm.iloc[0]
        return self._stats(nav, bm, turn, len(sig), np.mean(nsel))

    def _stats(self, nav: pd.Series, bm: pd.Series, turn: np.ndarray, n_reb: int, n_elig: float) -> dict:
        yrs = (nav.index[-1] - nav.index[0]).days / 365.25
        ann = (nav.iloc[-1] ** (1 / yrs) - 1) * 100
        bann = (bm.iloc[-1] ** (1 / yrs) - 1) * 100
        r = nav.pct_change().dropna(); br = bm.pct_change().dropna()
        ex = (r - br.reindex(r.index)).dropna()
        dd = (nav / nav.cummax() - 1).min() * 100
        ys = {}
        for y in sorted({d.year for d in nav.index}):
            n = nav[nav.index.year == y]; b = bm[bm.index.year == y]
            if len(n) < 5: continue
            ys[y] = ((n.iloc[-1] / n.iloc[0]) - (b.iloc[-1] / b.iloc[0])) * 100
        yv = np.array(list(ys.values()))
        return {"年化%": ann, "基准年化%": bann, "超额%": ann - bann,
                "Sharpe": r.mean() / r.std() * np.sqrt(PPY) if r.std() > 0 else np.nan,
                "IR": ex.mean() / ex.std() * np.sqrt(PPY) if ex.std() > 0 else np.nan,
                "MDD%": dd, "年换手": turn[:-1].mean() * (PPY / 20 if n_reb else 0),
                "正年数": int((yv > 0).sum()), "总年数": len(yv), "最差年%": float(yv.min()) if len(yv) else np.nan,
                "逐年超额": {int(k): round(v, 2) for k, v in ys.items()}, "调仓次数": n_reb, "可选只数": n_elig,
                "nav": nav}

    # ── 十分位分组回测 ──────────────────────────────────────────
    def run_groups(self, score: np.ndarray, phase, n_groups: int = 10, *, cost: float = COST,
                   start: str | None = None) -> dict:
        """域内按分数升序分 n_groups 组 (G01 最低分 → Gn 最高分), 组内等权。

        建仓 / 持有 / 漂移 / 换手计费口径与 run_phase 完全一致 (P13, 千1.5); 因子分层不设零费率。
        """
        sig = self.signal_pos(phase)
        if start is not None:
            sig = sig[self.dates[sig] >= pd.Timestamp(start)]
        ent = sig + 1
        ext = np.r_[ent[1:], self.T - 1]
        keep = ext > ent
        sig, ent, ext = sig[keep], ent[keep], ext[keep]
        WG = [[] for _ in range(n_groups)]
        WEW: list[np.ndarray] = []
        sizes = []
        for sp, ep in zip(sig, ent, strict=True):
            s = score[sp]
            ok = np.isfinite(s) & self.sp_mask[sp] & np.isfinite(self.close[ep]) & (self.close[ep] > 0)
            idx = np.flatnonzero(ok)
            ws = [np.zeros(self.N) for _ in range(n_groups)]
            ew = np.zeros(self.N)
            if len(idx) >= n_groups:
                order = idx[np.argsort(s[idx], kind="stable")]        # 升序
                parts = np.array_split(order, n_groups)
                for g, mem in enumerate(parts):
                    if len(mem):
                        ws[g][mem] = 1.0 / len(mem)
                sizes.append([len(x) for x in parts])
            # 池内等权基准 (域内全部可交易, 同口径计费)
            pool = np.flatnonzero(self.sp_mask[sp] & np.isfinite(self.close[ep]) & (self.close[ep] > 0))
            if len(pool):
                ew[pool] = 1.0 / len(pool)
            for g in range(n_groups):
                WG[g].append(ws[g])
            WEW.append(ew)
        axis = self.dates[ent[0]:ext[-1] + 1]
        out = {}
        for g in range(n_groups):
            nav, turn = _daily_paths(self.close, WG[g], ent, ext, cost)
            out[f"G{g+1:02d}"] = pd.Series(nav, index=axis)
        nav_ew, _ = _daily_paths(self.close, WEW, ent, ext, cost)
        out["EW"] = pd.Series(nav_ew, index=axis)
        bm = self.bench.reindex(axis, method="ffill"); out["BENCH"] = bm / bm.iloc[0]
        yrs = (axis[-1] - axis[0]).days / 365.25
        ann = {k: (v.iloc[-1] ** (1 / yrs) - 1) * 100 for k, v in out.items()}
        cum = {k: (v.iloc[-1] - 1) * 100 for k, v in out.items()}
        gk = [f"G{g+1:02d}" for g in range(n_groups)]
        gv = np.array([ann[k] for k in gk])
        rho = float(pd.Series(gv).corr(pd.Series(np.arange(1, n_groups + 1)), method="spearman"))
        return {"nav": out, "年化%": ann, "累计%": cum, "单调性ρ": rho,
                "多空G10−G01": ann[gk[-1]] - ann[gk[0]],
                "组均只数": float(np.mean([np.mean(x) for x in sizes])) if sizes else float("nan"),
                "调仓次数": len(sig)}

    # ── 全相位记分卡 ────────────────────────────────────────────
    def scorecard(self, score: np.ndarray, name: str, top_n: int = 20, quiet: bool = False, **kw) -> dict:
        rows = {}
        for ph in PHASES:
            rows[ph] = self.run_phase(score, ph, top_n, **kw)
        ex = np.array([rows[p]["超额%"] for p in PHASES])
        card = {"策略": name, "TopN": top_n,
                "超额_月末%": rows["me"]["超额%"], "超额_4相位均%": float(ex[1:].mean()),
                "超额_最差相位%": float(ex.min()), "超额_5相位均%": float(ex.mean()),
                "相位全正": bool((ex > 0).all()),
                "正年数_月末": rows["me"]["正年数"], "总年数": rows["me"]["总年数"],
                "最差年%_月末": rows["me"]["最差年%"], "IR_月末": rows["me"]["IR"],
                "MDD%_月末": rows["me"]["MDD%"], "年换手_月末": rows["me"]["年换手"],
                "逐年超额_月末": rows["me"]["逐年超额"], "_phases": rows}
        if not quiet:
            print(f"  {name:<34s} Top{top_n:<3d} 月末 {card['超额_月末%']:+7.2f}%  "
                  f"5相位均 {card['超额_5相位均%']:+7.2f}%  最差相位 {card['超额_最差相位%']:+7.2f}%  "
                  f"{'全正✓' if card['相位全正'] else '有负✗'}  正年 {card['正年数_月末']}/{card['总年数']}  "
                  f"最差年 {card['最差年%_月末']:+6.1f}%  IR {card['IR_月末']:+.2f}")
        return card


def card_table(cards: list[dict]) -> pd.DataFrame:
    cols = ["策略", "TopN", "超额_月末%", "超额_4相位均%", "超额_最差相位%", "超额_5相位均%",
            "相位全正", "正年数_月末", "总年数", "最差年%_月末", "IR_月末", "MDD%_月末", "年换手_月末"]
    return pd.DataFrame([{k: c[k] for k in cols} for c in cards])
