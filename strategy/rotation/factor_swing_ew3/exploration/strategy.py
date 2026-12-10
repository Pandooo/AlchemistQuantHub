"""
Strategy: FSR_300_EW3_K15_W20 — 三策略等权组合 (动量×反转×相位切换)

三腿持仓层等权 (各 1/3 预算, 月末再平衡), 每腿独立跑完整信号链:
  腿1 R12  — ICCALMAR 动量 (blend_calmar top15, factor_momentum_tracking R12 同款)
  腿2 RGM  — EXNAV 相位硬切换 (frac_down>=0.5 → exnav swing 反转 / 否则 ICCALMAR)
             + H 确认 veto (factor_swing_reversal r3 终局)
  腿3 XS   — RAWNAV 摆动反转 (rawnav swing top15, r2 峰值裸版)
每腿: IC 加权 MKTZ 共识 → hs300 top30 SW + BM1.5 + W10 周度微调; T+1 close (P13)。

依据: 2026-07-07 NAV 层等权分析 (38.9%/夏普1.81/-17.2%/Calmar 2.25, 全维优于单腿) —
三腿超额相关 0.39~0.72, 回撤错峰。持仓层合并与 NAV 等权的差异仅换手净额 (方向有利)。

★ P5 standalone: 全链路单文件内联, prepare 从 matrix + factor result 域现算
(与 factor_swing_reversal standard v1 同源扩展)。
"""

from __future__ import annotations

import os
from bisect import bisect_right
from collections import namedtuple
from pathlib import Path

import numpy as np
import pandas as pd
from rqalpha.apis import order_target_percent

from quant_core.strategy import StrategyBase

# ── 冻结参数 (factor_swing_reversal SPEC v0.5.0 / factor_momentum_tracking R12) ──
K = 15
N = 30
LB = 12
RWPD_W = 20
BLEND_ALPHA = 0.3
BUFFER_MULT = 1.5
WEEKLY_N_PCT = 0.10
TOP_I = 30
MIN_IC_STOCKS = 50
MIN_SWING_HISTORY = 4
REGIME_THETA = 0.5
SERIES_WARMUP = "2017-01-01"
LEGS = ("R12", "RGM", "XS")

_M_CLOSE_ADJ = "ricequant_cn_eq_stock_quote_1d_close_adj"
_M_MEMBER = "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member"
_M_INDEX_CLOSE = "ricequant_cn_eq_index_quote_1d_close"
_BMK_COL = "000300.XSHG"

_INTERNAL_AI = [
    "internal_ai_agru_dailyquote_public", "internal_ai_attn_public",
    "internal_ai_deep_gru", "internal_ai_deep_gru_10d", "internal_ai_deep_gru_20d",
    "internal_ai_deep_gru_only_day", "internal_ai_dl_1_public",
    "internal_ai_factorgcl_public", "internal_ai_factorvae_new_public",
    "internal_ai_factorvae_public", "internal_ai_fimage_public",
    "internal_ai_ftrans9_public", "internal_ai_gru_beta", "internal_ai_gru_beta_20d",
    "internal_ai_gru_growth", "internal_ai_gru_highdiv_20d", "internal_ai_gru_pb",
    "internal_ai_gru_roe", "internal_ai_gru_roe_20d", "internal_ai_hist_public",
    "internal_ai_mamba_10", "internal_ai_mdd_gru", "internal_ai_rnncombbeta",
    "internal_ai_rnncombhs300sz50_public", "internal_ai_rnncombzz500zz1000_public",
    "internal_ai_rnnfund_beta_public", "internal_ai_rnnfund_momentum",
    "internal_ai_rnnfund_public", "internal_ai_rnnfund_t20_public",
    "internal_ai_rnnfundbeta_public", "internal_ai_scores_citic1_hy_public",
    "internal_ai_scores_v0_hy_public", "internal_ai_scores_v0_public",
    "internal_ai_scores_v1_public", "internal_ai_scores_v2_hy_public",
    "internal_ai_scores_v2_public", "internal_ai_scores_v3_hy_public",
    "internal_ai_scores_v3_public", "internal_ai_scores_v4_hy_public",
    "internal_ai_scores_v4_public", "internal_ai_scores_v4_style_hy_public",
    "internal_ai_scores_v4_style_public", "internal_ai_tra_public",
]
_REPLACE = {
    "internal_ai_scores_v0_hy_public": "remote_hy_scores_v0",
    "internal_ai_scores_v2_hy_public": "remote_hy_scores_v2",
    "internal_ai_scores_v3_hy_public": "remote_hy_scores_v3",
    "internal_ai_scores_v4_public": "remote_hy_scores_v4",
    "internal_ai_scores_v4_hy_public": "remote_hy_scores_v4",
    "internal_ai_scores_v4_style_public": "remote_hy_scores_v4_style",
    "internal_ai_scores_v4_style_hy_public": "remote_hy_scores_v4_style",
    "internal_ai_factorgcl_public": "remote_df_factorgcl",
    "internal_ai_factorvae_public": "remote_df_factorvae",
    "internal_ai_factorvae_new_public": "remote_df_factorvae_new",
    "internal_ai_hist_public": "remote_df_hist",
    "internal_ai_tra_public": "remote_df_tra",
}

_Pivot = namedtuple("_Pivot", ["pivot_time", "price", "kind", "confirmed_at"])


def _detect_pivots(series: pd.Series, w: int) -> list:
    """RWPD 状态机 (H/L 交替确认, confirmed_at = PIT 过滤唯一合法键)."""
    s = series.dropna()
    n = len(s)
    if n < w + 1:
        return []
    idx = s.index
    vals = s.to_numpy(dtype=float)
    init = vals[:w]
    i_max, i_min = int(np.argmax(init)), int(np.argmin(init))
    if i_max == i_min:
        return []
    init_t = idx[w - 1]
    if i_max > i_min:
        anchor_p, pend_i, pend_p, pend_k = vals[i_min], i_max, vals[i_max], "H"
        confirmed = [_Pivot(idx[i_min], float(vals[i_min]), "L", init_t)]
    else:
        anchor_p, pend_i, pend_p, pend_k = vals[i_max], i_min, vals[i_min], "L"
        confirmed = [_Pivot(idx[i_max], float(vals[i_max]), "H", init_t)]
    for i in range(w, n):
        p, t = vals[i], idx[i]
        if pend_k == "H":
            if p > pend_p:
                pend_i, pend_p = i, p
                continue
            spatial = p < anchor_p
            if spatial or (i - pend_i) >= w:
                confirmed.append(_Pivot(idx[pend_i], float(pend_p), "H", t))
                anchor_p = pend_p
                if spatial:
                    pend_i, pend_p, pend_k = i, p, "L"
                else:
                    seg = vals[pend_i + 1: i + 1]
                    j = pend_i + 1 + int(np.argmin(seg))
                    pend_i, pend_p, pend_k = j, vals[j], "L"
        else:
            if p < pend_p:
                pend_i, pend_p = i, p
                continue
            spatial = p > anchor_p
            if spatial or (i - pend_i) >= w:
                confirmed.append(_Pivot(idx[pend_i], float(pend_p), "L", t))
                anchor_p = pend_p
                if spatial:
                    pend_i, pend_p, pend_k = i, p, "H"
                else:
                    seg = vals[pend_i + 1: i + 1]
                    j = pend_i + 1 + int(np.argmax(seg))
                    pend_i, pend_p, pend_k = j, vals[j], "H"
    return confirmed


def _swing_score_at(series: pd.Series, pivots: list, T: pd.Timestamp) -> float:
    """归一回撤深度 (log 口径); confirmed_at <= T PIT."""
    conf_times = [p.confirmed_at for p in pivots]
    k = bisect_right(conf_times, T)
    vis = pivots[:k]
    if len(vis) < MIN_SWING_HISTORY + 1:
        return np.nan
    sv = series.dropna().loc[:T]
    if sv.empty:
        return np.nan
    p_now = float(sv.iloc[-1])
    if p_now <= 0 or any(p.price <= 0 for p in vis):
        return np.nan
    amps = np.array([abs(np.log(vis[i + 1].price) - np.log(vis[i].price))
                     for i in range(len(vis) - 1)])
    amp_med = float(np.median(amps))
    if amp_med <= 1e-12:
        return np.nan
    last_h = next((p for p in reversed(vis) if p.kind == "H"), None)
    if last_h is None:
        return np.nan
    return (np.log(last_h.price) - np.log(p_now)) / amp_med


def _state_at(pivots: list, T: pd.Timestamp) -> float:
    """最近确认点类型 (+1=H 下行段 / -1=L 上行段 / nan 无确认); RGM frac_down 用."""
    conf_times = [p.confirmed_at for p in pivots]
    k = bisect_right(conf_times, T)
    if k == 0:
        return np.nan
    return 1.0 if pivots[k - 1].kind == "H" else -1.0


class Strategy(StrategyBase):
    strategy_code = "FSR_300_EW3_K15_W20"
    strategy_name = "三策略等权组合-沪深300"
    author = "panyue"
    version = "1.0.0"
    category = "rotation"
    market = "CN_STOCK"
    frequency = "1d"
    description = (
        "动量(R12 ICCALMAR)×反转(RAWNAV摆动XS)×相位切换(EXNAV RGM+veto) "
        "三腿持仓层等权月末再平衡, 各腿独立共识top30 SW+BM+W10"
    )
    origin = "self_research"
    tags = {"horizon": "M", "asset": "stock", "turnover": "high",
            "universe": "hs300", "pool": "ai43", "mechanism": "EW3"}
    benchmark_code = "000300.SH"
    benchmark_field = _M_INDEX_CLOSE
    benchmark_name = "沪深300"

    # ── prepare: 现算全部面板 (P5 standalone, 同 factor_swing_reversal v1) ──
    def prepare(self, context: dict) -> None:
        from quant_core.data.matrix import MatrixAdapter
        from quant_core.runtime.paths import factor_result_root

        spec = context.get("spec_params") or {}
        matrix_root = context.get("matrix_root") or ".data/matrix"
        ma = MatrixAdapter(str(matrix_root))
        result_root = Path(factor_result_root())

        def _to_obid(c: str) -> str:
            return c.replace(".SZ", ".XSHE").replace(".SH", ".XSHG")

        close = ma.load_panel(_M_CLOSE_ADJ, start=SERIES_WARMUP)
        if isinstance(close.index, pd.MultiIndex):
            close = close.droplevel(0)
        close.columns = [_to_obid(c) for c in close.columns]
        member = ma.load_panel(_M_MEMBER, start=SERIES_WARMUP)
        if isinstance(member.index, pd.MultiIndex):
            member = member.droplevel(0)
        member.columns = [_to_obid(c) for c in member.columns]
        idx_close = ma.load_panel(_M_INDEX_CLOSE, start=SERIES_WARMUP)
        if isinstance(idx_close.index, pd.MultiIndex):
            idx_close = idx_close.droplevel(0)
        bmk = idx_close[_BMK_COL].reindex(close.index).ffill()

        cal = close.index
        pe = cal.to_series().groupby(cal.to_period("M")).max()
        month_ends = pd.DatetimeIndex(sorted(set(pe.values)))
        week_pe = cal.to_series().groupby(cal.to_period("W")).max()
        week_ends = pd.DatetimeIndex(sorted(set(week_pe.values)))

        factor_panel, weekly_panel = {}, {}
        for slot in _INTERNAL_AI:
            src = result_root / "other" / _REPLACE.get(slot, slot) / "score.parquet"
            if not src.exists():
                continue
            df = pd.read_parquet(src)
            if isinstance(df.index, pd.MultiIndex):
                df = df.droplevel(0)
            df.index = pd.DatetimeIndex(df.index)
            me = df.index.intersection(month_ends)
            if len(me) < LB:
                continue
            key = f"other/{slot}"
            factor_panel[key] = df.loc[me].astype(np.float32)
            weekly_panel[key] = df.loc[df.index.intersection(week_ends)].astype(np.float32)
            del df

        self._fp = factor_panel
        self._fkeys = list(factor_panel)
        self._wp = weekly_panel
        self._me = pd.DatetimeIndex(
            sorted(set().union(*[p.index for p in factor_panel.values()])))
        close_me = close.reindex(self._me).dropna(how="all")
        self._mr = close_me.pct_change(fill_method=None)
        self._mem = member.reindex(self._me, method="ffill")
        self._mem_weekly = member.reindex(week_ends, method="ffill")
        self._close = close
        self._st = None
        try:  # ST 剔除 (研究版共识同款; 缺 matrix 时降级跳过)
            st = ma.load_panel("ricequant_cn_cs_st", start=SERIES_WARMUP)
            if isinstance(st.index, pd.MultiIndex):
                st = st.droplevel(0)
            st.columns = [_to_obid(c) for c in st.columns]
            self._st = st
        except Exception:
            pass

        obids: set[str] = set()
        for d in self._me:
            if d in self._mem.index:
                row = self._mem.loc[d]
                obids.update(row[row == 1.0].index)
        self._universe_obids = sorted(obids)

        # 序列 + RWPD (rawnav: XS 腿; exnav: RGM 腿相位/打分/veto)
        ret = close.pct_change(fill_method=None)
        mem_daily = member.reindex(close.index, method="ffill")
        self._swing: dict[str, dict[str, tuple]] = {"rawnav": {}, "exnav": {}}
        for fkey, fp in factor_panel.items():
            fp_ob = fp.copy()
            fp_ob.columns = [_to_obid(c) for c in fp_ob.columns]
            leg = pd.Series(np.nan, index=close.index)
            me = fp_ob.index
            for i, tm in enumerate(me):
                if tm not in mem_daily.index:
                    continue
                mrow = mem_daily.loc[tm]
                uni = mrow[mrow == 1.0].index
                row = fp_ob.loc[tm].reindex(uni).dropna()
                if len(row) < TOP_I:
                    continue
                names = row.nlargest(TOP_I).index
                t_next = me[i + 1] if i + 1 < len(me) else close.index[-1]
                win = close.index[(close.index > tm) & (close.index <= t_next)]
                if len(win):
                    leg.loc[win] = ret.loc[win, names].mean(axis=1)
            rawnav = (1.0 + leg.fillna(0.0)).cumprod().where(leg.notna().cummax())
            exnav = rawnav / (bmk / bmk.iloc[0])
            for kind, s in (("rawnav", rawnav), ("exnav", exnav)):
                pv = _detect_pivots(s.dropna(), RWPD_W)
                if pv:
                    self._swing[kind][fkey] = (s, pv)

        # 时间参数化 (incremental_ready): spec_params 优先, 环境变量
        # AQH_STRATEGY_{START_YEAR,END_YEAR,EVAL_START,EVAL_END} fallback
        env_start = (os.environ.get("AQH_STRATEGY_EVAL_START")
                     or (os.environ.get("AQH_STRATEGY_START_YEAR", "") + "-01-01"
                         if os.environ.get("AQH_STRATEGY_START_YEAR") else None))
        env_end = (os.environ.get("AQH_STRATEGY_EVAL_END")
                   or (os.environ.get("AQH_STRATEGY_END_YEAR", "") + "-12-31"
                       if os.environ.get("AQH_STRATEGY_END_YEAR") else None))
        start = pd.Timestamp(spec.get("start_date") or env_start or "2020-01-01")
        end = pd.Timestamp(spec.get("end_date") or env_end
                           or pd.Timestamp.today().normalize())
        rebal = self._me[(self._me >= start) & (self._me <= end)]
        self._rebal_set = set(rebal.normalize())
        self._me_idx = {d.normalize(): i for i, d in enumerate(self._me)}
        wk = week_ends[(week_ends >= start) & (week_ends <= end)]
        self._week_set = set(wk.normalize()) - self._rebal_set
        self._ic_cache: dict = {}
        self._fret_cache: dict = {}
        # 每腿独立状态
        self._legs = {leg: {"frozen": {}, "weights_ic": {}, "holdings": set(),
                            "target": {}, "last_signal": None}
                      for leg in LEGS}
        self._pending_target = None
        self._pending_diff = None   # 周度增量单 (只动变更股票, 保持未变持仓漂移)

    def init(self, context) -> None:
        context.last_rebal = None

    # ── 共享: IC / fret / 资格门 (R12 同口径) ──
    def _compute_ic(self, fkey: str, tidx: int) -> float:
        cache = self._ic_cache.setdefault(fkey, {})
        if tidx in cache:
            return cache[tidx]
        if tidx + 1 >= len(self._me):
            cache[tidx] = np.nan
            return np.nan
        date_t, date_t1 = self._me[tidx], self._me[tidx + 1]
        fp = self._fp[fkey]
        if date_t not in fp.index or date_t1 not in self._mr.index:
            cache[tidx] = np.nan
            return np.nan
        scores = fp.loc[date_t]
        scores.index = [c.replace(".SZ", ".XSHE").replace(".SH", ".XSHG")
                        for c in scores.index]
        rets = self._mr.loc[date_t1]
        valid = scores.dropna().index.intersection(rets.dropna().index)
        if len(valid) < MIN_IC_STOCKS:
            cache[tidx] = np.nan
            return np.nan
        ic = float(scores.loc[valid].rank().corr(rets.loc[valid].rank()))
        cache[tidx] = ic
        return ic

    def _compute_fret(self, fkey: str, tidx: int) -> float:
        cache = self._fret_cache.setdefault(fkey, {})
        if tidx in cache:
            return cache[tidx]
        if tidx + 1 >= len(self._me):
            cache[tidx] = np.nan
            return np.nan
        date_t, date_t1 = self._me[tidx], self._me[tidx + 1]
        fp = self._fp[fkey]
        if date_t not in fp.index or date_t1 not in self._mr.index:
            cache[tidx] = np.nan
            return np.nan
        scores = fp.loc[date_t].dropna()
        scores.index = [c.replace(".SZ", ".XSHE").replace(".SH", ".XSHG")
                        for c in scores.index]
        rets = self._mr.loc[date_t1]
        valid = scores.index.intersection(rets.dropna().index)
        if len(valid) < MIN_IC_STOCKS:
            cache[tidx] = np.nan
            return np.nan
        s, r = scores.loc[valid], rets.loc[valid]
        fret = float(r[s >= s.quantile(0.8)].mean()) - float(r[s <= s.quantile(0.2)].mean())
        cache[tidx] = fret
        return fret

    def _eligible_ics(self, fkey: str, T_idx: int):
        ics_raw = [self._compute_ic(fkey, t) for t in range(T_idx - LB, T_idx)]
        ics = np.array([x for x in ics_raw if not np.isnan(x)])
        return ics if len(ics) >= max(3, LB // 3) else None

    # ── 腿级打分算子 ──
    def _score_iccalmar(self, T_idx: int) -> dict:
        out = {}
        for fkey in self._fkeys:
            ics = self._eligible_ics(fkey, T_idx)
            if ics is None:
                continue
            frets_raw = [self._compute_fret(fkey, t) for t in range(T_idx - LB, T_idx)]
            frets = np.array([x for x in frets_raw if not np.isnan(x)])
            if len(frets) < max(3, LB // 3):
                continue
            ic_std = float(ics.std())
            icir = float(ics.mean() / ic_std) if ic_std > 1e-10 else 0.0
            cum = np.cumsum(frets)
            mdd = float(np.abs((cum - np.maximum.accumulate(cum)).min()))
            calmar = float(frets.mean()) / mdd if mdd > 1e-10 else 0.0
            out[fkey] = BLEND_ALPHA * icir + (1 - BLEND_ALPHA) * calmar
        return out

    def _score_swing(self, T_idx: int, kind: str) -> dict:
        T = self._me[T_idx]
        out = {}
        for fkey in self._fkeys:
            if self._eligible_ics(fkey, T_idx) is None:
                continue
            entry = self._swing[kind].get(fkey)
            if entry is None:
                continue
            sc = _swing_score_at(entry[0], entry[1], T)
            if pd.notna(sc):
                out[fkey] = float(sc)
        return out

    def _frac_down(self, T: pd.Timestamp) -> float:
        vals = [_state_at(pv, T) for _, pv in self._swing["exnav"].values()]
        vals = [v for v in vals if v == v]
        return float(np.mean([v == 1.0 for v in vals])) if vals else np.nan

    def _select_leg(self, leg: str, T_idx: int) -> dict:
        """腿级选因子 top-K. R12=ICCALMAR / XS=rawnav swing / RGM=相位切换."""
        if leg == "R12":
            scores = self._score_iccalmar(T_idx)
        elif leg == "XS":
            scores = self._score_swing(T_idx, "rawnav")
        else:  # RGM
            fd = self._frac_down(self._me[T_idx])
            if fd == fd and fd >= REGIME_THETA:
                scores = self._score_swing(T_idx, "exnav")
            else:
                scores = self._score_iccalmar(T_idx)
        if not scores:
            return {}
        return dict(sorted(scores.items(), key=lambda x: x[1], reverse=True)[:K])

    def _apply_hveto(self, leg_state: dict, T: pd.Timestamp) -> None:
        """RGM 腿: (上一信号日, T] 内新确认 H 的持有因子剔除 (逃顶/回归完成)."""
        last = leg_state.get("last_signal")
        if last is None or not leg_state["frozen"]:
            return
        vetoed = set()
        for fkey in list(leg_state["frozen"]):
            entry = self._swing["exnav"].get(fkey)
            if entry is None:
                continue
            for p in reversed(entry[1]):
                if p.confirmed_at <= last:
                    break
                if p.confirmed_at <= T and p.kind == "H":
                    vetoed.add(fkey)
                    break
        for f in vetoed:
            leg_state["frozen"].pop(f, None)
            leg_state["weights_ic"].pop(f, None)

    # ── 共识 (IC 加权 MKTZ, 各腿共用) ──
    def _ic_weights(self, T_idx: int, factors: dict) -> dict:
        w = {}
        for fkey in factors:
            ics_raw = [self._compute_ic(fkey, t) for t in range(T_idx - LB, T_idx)]
            ics = np.array([x for x in ics_raw if not np.isnan(x)])
            w[fkey] = abs(float(ics.mean())) if len(ics) else 0.0
        return w

    def _build_consensus(self, date, factors: dict, weights: dict,
                         mode: str = "monthly"):
        def _to_obid(c: str) -> str:
            return c.replace(".SZ", ".XSHE").replace(".SH", ".XSHG")
        ranks_dict = {}
        for fkey in factors:
            fp = self._wp.get(fkey) if mode == "weekly" else self._fp.get(fkey)
            if fp is None or date not in fp.index:
                continue
            row = fp.loc[date].dropna()
            row.index = [_to_obid(c) for c in row.index]
            sd = float(row.std())
            ranks_dict[fkey] = (row - row.mean()) / sd if sd > 1e-12 else row * 0.0
        if not ranks_dict:
            return None
        ranks_df = pd.DataFrame(ranks_dict)
        w_ser = pd.Series({f: weights.get(f, 0.0) for f in ranks_df.columns})
        weighted_sum = ranks_df.mul(w_ser).sum(axis=1)
        weight_total = ranks_df.notna().astype(float).mul(w_ser).sum(axis=1)
        min_factors = min(max(3, len(factors) // 3), len(factors))
        eligible = (weight_total > 0) & (ranks_df.notna().sum(axis=1) >= min_factors)
        consensus = (weighted_sum / weight_total).where(eligible)
        mem = self._mem_weekly if mode == "weekly" else self._mem
        if date in mem.index:
            mem_row = mem.loc[date]
        else:
            earlier = mem.index[mem.index <= date]
            if len(earlier) == 0:
                return None
            mem_row = mem.loc[earlier[-1]]
        csi = set(mem_row[mem_row == 1.0].index)
        consensus = consensus.reindex(consensus.index.intersection(csi)).dropna()
        if consensus.empty:
            return None
        if self._st is not None:
            st_idx = self._st.index[self._st.index <= date]
            if len(st_idx):
                st_row = self._st.loc[st_idx[-1]]
                st_stocks = set(st_row[st_row == 1.0].index)
                consensus = consensus.drop(consensus.index.intersection(st_stocks))
        if self._close is not None and date in self._close.index:
            close_row = self._close.loc[date]
            delisted = set(close_row[close_row.isna()].index)
            consensus = consensus.drop(consensus.index.intersection(delisted))
        return consensus if not consensus.empty else None

    def _leg_top_n(self, consensus, holdings: set) -> dict:
        """腿内 top-N + BM 缓冲 + SW 得分加权 (腿内归一到 1)."""
        tradable_pool = set(self.filter_tradable(consensus.index.tolist()))
        consensus = consensus.loc[consensus.index.isin(tradable_pool)]
        if consensus.empty:
            return {}
        if holdings:
            entry = list(consensus.nlargest(N).index)
            keep_zone = set(consensus.nlargest(int(N * BUFFER_MULT)).index)
            kept = [s for s in entry if s in holdings] \
                + [s for s in holdings if s in keep_zone and s not in entry]
            fill = [s for s in entry if s not in kept]
            top_n = consensus.reindex((kept + fill)[:N]).dropna()
        else:
            top_n = consensus.nlargest(N)
        if top_n.empty:
            return {}
        raw_w = {s: max(float(top_n[s]), 0.0) for s in top_n.index}
        total = sum(raw_w.values())
        if total > 0:
            return {s: v / total for s, v in raw_w.items()}
        return {s: 1.0 / len(raw_w) for s in raw_w}

    def _leg_weekly_swap(self, leg_state: dict, consensus) -> bool:
        """腿内缓冲带配对换股 (cap = N×10%). 返回是否有变更."""
        holdings = set(leg_state["target"])
        if not holdings:
            return False
        entry = set(consensus.nlargest(N).index)
        exit_keep = set(consensus.nlargest(int(N * BUFFER_MULT)).index)
        drop_cand = [s for s in holdings if s in consensus.index and s not in exit_keep]
        drop_cand += [s for s in holdings if s not in consensus.index]
        add_cand = [s for s in entry if s not in holdings]
        if not drop_cand or not add_cand:
            return False
        k_max = max(1, int(N * WEEKLY_N_PCT))
        drop_rank = {s: consensus.get(s, -1.0) for s in drop_cand}
        drop = sorted(drop_cand, key=lambda s: drop_rank[s])[:k_max]
        add = sorted(add_cand, key=lambda s: consensus[s], reverse=True)[:len(drop)]
        if not add:
            return False
        sell = self.filter_tradable([s for s in drop if s in holdings])
        buy = self.filter_tradable(add)
        n_swap = min(len(sell), len(buy))
        if n_swap == 0:
            return False
        sell, buy = sell[:n_swap], buy[:n_swap]
        # 研究版同款语义: freed = n_swap/N 固定比例, swap 后不归一 —
        # 未动持仓权重不变 (保持漂移), 合并 diff 只含 sell+buy 股票
        for s in sell:
            leg_state["target"].pop(s, None)
        freed = n_swap / N
        raw = {b: max(float(consensus.get(b, 0.0)), 0.0) for b in buy}
        tot = sum(raw.values())
        for b in buy:
            leg_state["target"][b] = (freed * raw[b] / tot if tot > 1e-12
                                      else 1.0 / N)
        return True

    def _combine_targets(self) -> dict:
        """三腿持仓层等权合并 (各 1/3 预算)."""
        combined: dict[str, float] = {}
        for leg in LEGS:
            for s, w in self._legs[leg]["target"].items():
                combined[s] = combined.get(s, 0.0) + w / len(LEGS)
        return combined

    # ── 执行 (T+1 close 递延, P13) ──
    def _execute_target(self, context, bar_dict, target: dict) -> None:
        tset = set(target)
        for obid in list(context.portfolio.positions.keys()):
            if obid not in tset:
                order_target_percent(obid, 0.0)
        for obid, w in target.items():
            order_target_percent(obid, w)

    def handle_bar(self, context, bar_dict) -> None:
        trade_date = pd.Timestamp(context.now).normalize()
        if self._pending_target is not None:
            self._execute_target(context, bar_dict, self._pending_target)
            self._pending_target = None
        elif self._pending_diff is not None:
            # 先卖后买 (研究版 _execute_swap 同序) — 先买会因现金不足被拒单
            for obid, w in sorted(self._pending_diff.items(), key=lambda kv: kv[1]):
                order_target_percent(obid, w)
            self._pending_diff = None

        if trade_date in self._rebal_set:
            if context.last_rebal == trade_date:
                return
            context.last_rebal = trade_date
            self._monthly_rebalance(trade_date)
        elif trade_date in self._week_set:
            if getattr(context, "last_weekly", None) == trade_date:
                return
            context.last_weekly = trade_date
            self._weekly_adjust(trade_date)

    def _monthly_rebalance(self, trade_date) -> None:
        T_idx = self._me_idx.get(trade_date)
        if T_idx is None or T_idx < LB:
            return
        changed = False
        for leg in LEGS:
            st = self._legs[leg]
            selected = self._select_leg(leg, T_idx)
            if not selected:
                st["frozen"], st["weights_ic"], st["target"] = {}, {}, {}
                changed = True
                continue
            ic_w = self._ic_weights(T_idx, selected)
            consensus = self._build_consensus(self._me[T_idx], selected, ic_w)
            if consensus is None:
                continue
            target = self._leg_top_n(consensus, set(st["target"]))
            if not target:
                continue
            st["frozen"], st["weights_ic"], st["target"] = selected, ic_w, target
            st["last_signal"] = trade_date
            changed = True
        if changed:
            self._pending_target = self._combine_targets()

    def _weekly_adjust(self, trade_date) -> None:
        """周度: 各腿独立缓冲带 swap → 只对合并权重变化的股票发增量单
        (未变持仓保持漂移, 与单腿研究版 swap 执行语义一致)。"""
        old_combined = self._combine_targets()
        changed = False
        for leg in LEGS:
            st = self._legs[leg]
            if not st["frozen"]:
                continue
            if leg == "RGM":
                self._apply_hveto(st, trade_date)
                st["last_signal"] = trade_date
                if not st["frozen"]:
                    continue
            consensus = self._build_consensus(
                trade_date, st["frozen"], st["weights_ic"], mode="weekly")
            if consensus is None:
                continue
            if self._leg_weekly_swap(st, consensus):
                changed = True
        if not changed:
            return
        new_combined = self._combine_targets()
        diff = {s: w for s, w in new_combined.items()
                if abs(w - old_combined.get(s, 0.0)) > 1e-9}
        diff.update({s: 0.0 for s in old_combined if s not in new_combined})
        if diff:
            self._pending_diff = diff
