"""
Strategy: FSR_300_TRI_VOTE2_K15_W20 (standard 入库单类版, SPEC v0.5.0)

三信号融合因子轮动 (SPEC.8 r5): 月末 ICCALMAR 动量 + RAWNAV/EXNAV 摆动反转
(RWPD W20) 各 top15 → ≥2 票过滤 (并集平均秩补齐满员) → MKTZ IC 加权共识 →
hs300 top30 SW + BM1.5 缓冲 + W10 周度微调, T+1 close (P13)。

★ P5 standalone: 全链路 (RWPD 状态机 / 序列构造 / 打分 / 共识) 单文件内联,
零 research 目录依赖 — prepare() 从 matrix 与 factor result 域现算全部面板
(warm-up 自 2017 年起, 现算 ~1-2 分钟), 与研究版预计算面板数值等价
(r5 rounds 回测为对齐事实源)。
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

# ── SPEC.3 冻结参数 (v0.5.0) ──────────────────────────────────────────
K = 15                    # top-K 因子
N = 30                    # 共识 top-N 股
LB = 12                   # IC/fret 回看月数
RWPD_W = 20               # RWPD 确认窗口 (交易日, H/L 对称 — r4 证伪分离)
BLEND_ALPHA = 0.3         # ICCALMAR = α·ICIR + (1-α)·多空Calmar
BUFFER_MULT = 1.5         # BM 缓冲带
WEEKLY_N_PCT = 0.10       # W10 周度微调上限
TOP_I = 30                # 序列构造: 因子内多头组合股数
MIN_IC_STOCKS = 50        # IC 截面最少样本
MIN_SWING_HISTORY = 4     # 最少已确认摆动数
SERIES_WARMUP = "2017-01-01"

_M_CLOSE_ADJ = "ricequant_cn_eq_stock_quote_1d_close_adj"
_M_MEMBER = "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member"
_M_INDEX_CLOSE = "ricequant_cn_eq_index_quote_1d_close"
_BMK_COL = "000300.XSHG"  # MatrixAdapter.load_panel 规范化后的列名 (raw 为 .SH)

# 43 AI 因子槽位 + 12 替换 (对齐 factor_momentum_tracking SPEC §5.1a / FSR SPEC.5.1)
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


# ══════════════════════════════════════════════════════════════════════
#  RWPD 状态机 (内联自 SPEC.4.2, 与研究版 _swing_lib 同源)
# ══════════════════════════════════════════════════════════════════════

# kind: 'H'/'L'; confirmed_at 是 PIT 过滤唯一合法键 (SPEC.10 #1)
# (namedtuple 而非 dataclass — verify 的 exec_module 加载环境不注册 sys.modules)
_Pivot = namedtuple("_Pivot", ["pivot_time", "price", "kind", "confirmed_at"])


def _detect_pivots(series: pd.Series, w: int) -> list[_Pivot]:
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
            temporal = (i - pend_i) >= w
            if spatial or temporal:
                confirmed.append(_Pivot(idx[pend_i], float(pend_p), "H", t))
                anchor_p = pend_p
                if spatial:
                    pend_i, pend_p, pend_k = i, p, "L"
                else:  # 时间确认: (idx_p, i] 内最小点
                    seg = vals[pend_i + 1: i + 1]
                    j = pend_i + 1 + int(np.argmin(seg))
                    pend_i, pend_p, pend_k = j, vals[j], "L"
        else:
            if p < pend_p:
                pend_i, pend_p = i, p
                continue
            spatial = p > anchor_p
            temporal = (i - pend_i) >= w
            if spatial or temporal:
                confirmed.append(_Pivot(idx[pend_i], float(pend_p), "L", t))
                anchor_p = pend_p
                if spatial:
                    pend_i, pend_p, pend_k = i, p, "H"
                else:  # 时间确认: (idx_p, i] 内最大点
                    seg = vals[pend_i + 1: i + 1]
                    j = pend_i + 1 + int(np.argmax(seg))
                    pend_i, pend_p, pend_k = j, vals[j], "H"
    return confirmed


def _swing_score_at(series: pd.Series, pivots: list[_Pivot], T: pd.Timestamp,
                    log_scale: bool) -> float:
    """T 截面归一回撤深度 (SPEC.4.3); 只用 confirmed_at <= T (PIT)."""
    conf_times = [p.confirmed_at for p in pivots]
    k = bisect_right(conf_times, T)
    vis = pivots[:k]
    if len(vis) < MIN_SWING_HISTORY + 1:
        return np.nan
    sv = series.dropna().loc[:T]
    if sv.empty:
        return np.nan
    p_now = float(sv.iloc[-1])
    _val = (lambda x: float(np.log(x))) if log_scale else float
    if log_scale and (p_now <= 0 or any(p.price <= 0 for p in vis)):
        return np.nan
    amps = np.array([abs(_val(vis[i + 1].price) - _val(vis[i].price))
                     for i in range(len(vis) - 1)])
    amp_med = float(np.median(amps))
    if amp_med <= 1e-12:
        return np.nan
    last_h = next((p for p in reversed(vis) if p.kind == "H"), None)
    if last_h is None:
        return np.nan
    return (_val(last_h.price) - _val(p_now)) / amp_med


class Strategy(StrategyBase):
    strategy_code = "FSR_300_TRI_VOTE2_K15_W20"
    strategy_name = "三信号融合因子轮动-沪深300"
    author = "panyue"
    version = "1.0.0"
    category = "rotation"
    market = "CN_STOCK"
    frequency = "1d"
    description = (
        "三信号融合: ICCALMAR动量+RAWNAV/EXNAV摆动反转各top15, >=2票过滤, "
        "IC加权MKTZ共识top30 SW+BM+W10周度微调"
    )
    origin = "self_research"
    tags = {"horizon": "M", "asset": "stock", "turnover": "high",
            "universe": "hs300", "pool": "ai43", "mechanism": "TRI_VOTE2"}
    benchmark_code = "000300.SH"
    benchmark_field = _M_INDEX_CLOSE
    benchmark_name = "沪深300"

    # ── prepare: matrix + factor result 域现算全部面板 (P5 standalone) ──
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

        # 因子月末/周末截面 panel (资格门 IC + 共识用) — result 域自由读 (P3)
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
            we = df.index.intersection(week_ends)
            weekly_panel[key] = df.loc[we].astype(np.float32)
            del df

        self._fp = factor_panel
        self._fkeys = list(factor_panel)
        sample_me = pd.DatetimeIndex(
            sorted(set().union(*[p.index for p in factor_panel.values()])))
        self._me = sample_me
        self._wp = weekly_panel
        close_me = close.reindex(self._me).dropna(how="all")
        self._mr = close_me.pct_change(fill_method=None)
        self._mem = member.reindex(self._me, method="ffill")
        self._mem_weekly = member.reindex(week_ends, method="ffill")
        self._close = close

        obids: set[str] = set()
        for d in self._me:
            if d in self._mem.index:
                row = self._mem.loc[d]
                obids.update(row[row == 1.0].index)
        self._universe_obids = sorted(obids)

        # ── 序列现算: RAWNAV / EXNAV (SPEC.4.1) + RWPD swing 面板 ──
        ret = close.pct_change(fill_method=None)
        mem_daily = member.reindex(close.index, method="ffill")
        swing_panels = {}
        for kind in ("rawnav", "exnav"):
            swing_panels[kind] = {}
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
                swing_panels[kind][fkey] = (s, pv)
        self._swing = swing_panels

        # 时间参数化 (incremental_ready): StrategyRunner spec_params 优先, 环境变量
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
        self._frozen_factors: dict = {}
        self._frozen_ic_weights: dict = {}
        self._cur_holdings: set = set()
        self._pending_target = None
        self._pending_swap = None

    def init(self, context) -> None:
        context.last_rebal = None

    # ── 月度 IC / 多空收益 (R12 同口径, anti-lookahead: score[t]×ret[t+1]) ──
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

    def _eligible(self, fkey: str, T_idx: int) -> "np.ndarray | None":
        ics_raw = [self._compute_ic(fkey, t) for t in range(T_idx - LB, T_idx)]
        ics = np.array([x for x in ics_raw if not np.isnan(x)])
        return ics if len(ics) >= max(3, LB // 3) else None

    # ── 三原子信号 (SPEC.8 r5) ──
    def _sig_iccalmar(self, T_idx: int) -> dict:
        out = {}
        for fkey in self._fkeys:
            ics = self._eligible(fkey, T_idx)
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

    def _sig_swing(self, T_idx: int, kind: str) -> dict:
        T = self._me[T_idx]
        log_scale = True  # rawnav/exnav 均为净值量纲
        out = {}
        for fkey in self._fkeys:
            if self._eligible(fkey, T_idx) is None:
                continue
            s, pv = self._swing[kind][fkey]
            if not pv:
                continue
            sc = _swing_score_at(s, pv, T, log_scale)
            if pd.notna(sc):
                out[fkey] = float(sc)
        return out

    def _select_factors(self, T_idx: int) -> dict:
        """VOTE2 融合: ≥2 票优先 (票数→平均秩), 并集平均秩补齐满员."""
        signals = [s for s in (self._sig_iccalmar(T_idx),
                               self._sig_swing(T_idx, "rawnav"),
                               self._sig_swing(T_idx, "exnav")) if s]
        if not signals:
            return {}
        rankpct: dict = {}
        tops = []
        for s in signals:
            order = sorted(s, key=s.get, reverse=True)
            tops.append(set(order[:K]))
            n = len(order)
            for i, f in enumerate(order):
                rankpct.setdefault(f, []).append(1.0 - i / n)
        avg_rank = {f: float(np.mean(v)) for f, v in rankpct.items()}
        votes: dict = {}
        for t in tops:
            for f in t:
                votes[f] = votes.get(f, 0) + 1
        cand = sorted((f for f, v in votes.items() if v >= 2),
                      key=lambda f: (-votes[f], -avg_rank[f]))
        picked = cand[:K]
        if len(picked) < K:
            rest = [f for f in sorted(avg_rank, key=avg_rank.get, reverse=True)
                    if f not in picked]
            picked += rest[:K - len(picked)]
        return {f: avg_rank[f] for f in picked}

    # ── IC 加权 MKTZ 共识 (R12 同款) ──
    def _consensus_weights(self, T_idx: int, factors: dict) -> dict:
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
        if self._close is not None and date in self._close.index:
            close_row = self._close.loc[date]
            delisted = set(close_row[close_row.isna()].index)
            consensus = consensus.drop(consensus.index.intersection(delisted))
        return consensus if not consensus.empty else None

    # ── 执行 (T+1 close 递延, P13) ──
    def _execute_target(self, context, bar_dict, target: dict) -> None:
        tset = set(target)
        for obid in list(context.portfolio.positions.keys()):
            if obid not in tset:
                order_target_percent(obid, 0.0)
        for obid, w in target.items():
            order_target_percent(obid, w)

    def _execute_swap(self, context, bar_dict, swap: tuple) -> None:
        sell, buy_w = swap
        for obid in sell:
            order_target_percent(obid, 0.0)
        for obid, w in buy_w.items():
            order_target_percent(obid, w)

    def handle_bar(self, context, bar_dict) -> None:
        trade_date = pd.Timestamp(context.now).normalize()
        if self._pending_target is not None:
            self._execute_target(context, bar_dict, self._pending_target)
            self._pending_target = None
        elif self._pending_swap is not None:
            self._execute_swap(context, bar_dict, self._pending_swap)
            self._pending_swap = None

        if trade_date in self._rebal_set:
            if context.last_rebal == trade_date:
                return
            context.last_rebal = trade_date
        elif trade_date in self._week_set and self._frozen_factors:
            if getattr(context, "last_weekly", None) == trade_date:
                return
            context.last_weekly = trade_date
            self._weekly_adjust(trade_date)
            return
        else:
            return

        T_idx = self._me_idx.get(trade_date)
        if T_idx is None or T_idx < LB:
            return
        selected = self._select_factors(T_idx)
        if not selected:
            self._frozen_factors = {}
            self._cur_holdings = set()
            if context.portfolio.positions:
                self._pending_target = {}
            return
        weights_ic = self._consensus_weights(T_idx, selected)
        consensus = self._build_consensus(self._me[T_idx], selected, weights_ic)
        if consensus is None:
            return
        self._frozen_factors = selected
        self._frozen_ic_weights = weights_ic

        tradable_pool = set(self.filter_tradable(consensus.index.tolist()))
        consensus = consensus.loc[consensus.index.isin(tradable_pool)]
        if consensus.empty:
            return
        if self._cur_holdings:
            entry = list(consensus.nlargest(N).index)
            keep_zone = set(consensus.nlargest(int(N * BUFFER_MULT)).index)
            kept = [s for s in entry if s in self._cur_holdings] \
                + [s for s in self._cur_holdings if s in keep_zone and s not in entry]
            fill = [s for s in entry if s not in kept]
            top_n = consensus.reindex((kept + fill)[:N]).dropna()
        else:
            top_n = consensus.nlargest(N)
        tradable = top_n.index.tolist()
        if not tradable:
            return
        raw_w = {s: max(float(top_n[s]), 0.0) for s in tradable}
        total = sum(raw_w.values())
        weights = ({s: v / total for s, v in raw_w.items()} if total > 0
                   else {s: 1.0 / len(tradable) for s in tradable})
        self._cur_holdings = set(tradable)
        self._pending_target = weights

    def _buffer_band_swap(self, consensus, cap_pct: float):
        held = self._cur_holdings
        if not held:
            return None
        entry = set(consensus.nlargest(N).index)
        exit_keep = set(consensus.nlargest(int(N * BUFFER_MULT)).index)
        drop_cand = [s for s in held if s in consensus.index and s not in exit_keep]
        drop_cand += [s for s in held if s not in consensus.index]
        add_cand = [s for s in entry if s not in held]
        if not drop_cand or not add_cand:
            return None
        k_max = max(1, int(N * cap_pct))
        drop_rank = {s: consensus.get(s, -1.0) for s in drop_cand}
        drop = sorted(drop_cand, key=lambda s: drop_rank[s])[:k_max]
        add = sorted(add_cand, key=lambda s: consensus[s], reverse=True)[:len(drop)]
        if not add:
            return None
        sell = self.filter_tradable([s for s in drop if s in held]) if drop else []
        buy = self.filter_tradable(add) if add else []
        n_swap = min(len(sell), len(buy))
        if n_swap == 0:
            return None
        sell, buy = sell[:n_swap], buy[:n_swap]
        freed = n_swap / N
        raw = {b: max(float(consensus.get(b, 0.0)), 0.0) for b in buy}
        tot = sum(raw.values())
        buy_w = ({b: freed * raw[b] / tot for b in buy} if tot > 1e-12
                 else {b: 1.0 / N for b in buy})
        return sell, buy_w

    def _weekly_adjust(self, trade_date) -> None:
        consensus = self._build_consensus(
            trade_date, self._frozen_factors, self._frozen_ic_weights, mode="weekly")
        if consensus is None:
            return
        swap = self._buffer_band_swap(consensus, WEEKLY_N_PCT)
        if swap is None:
            return
        self._pending_swap = swap
        for obid in swap[0]:
            self._cur_holdings.discard(obid)
        for obid in swap[1]:
            self._cur_holdings.add(obid)
