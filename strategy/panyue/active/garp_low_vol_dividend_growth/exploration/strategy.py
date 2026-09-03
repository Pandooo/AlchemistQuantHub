"""
Strategy: GARP_LOW_VOL_DIVIDEND_GROWTH_V1
低波红利成长 GARP 组合 — 7 步漏斗月调 50 只等权.
SPEC: (see SPEC.md)
"""

from __future__ import annotations

import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件仍使用旧 matrix 入口或直接 matrix parquet 路径。"
    " 单独维护、调整或跑通前必须迁移到 quant_core.data.matrix.MatrixAdapter/MatrixBuilder "
    "或 /auto-data:matrix CLI。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 旧入口仅作历史 research 兼容；维护时必须迁移到 quant_core.data.matrix。

import numpy as np
import pandas as pd
from rqalpha.apis import order_target_percent

from quant_core.data.adapter import MatrixAdapter
from quant_core.strategy import StrategyBase

# matrix 名常量
_M_LISTED = "ricequant_cn_cs_basicinfo_listed_date"
_M_ST = "ricequant_cn_cs_st"
_M_MV = "ricequant_cn_eq_stock_valuation_1d_a_share_market_val"
_M_TURNOVER = "ricequant_cn_eq_stock_quote_1d_total_turnover"
_M_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
_M_ADJ = "ricequant_cn_eq_stock_quote_1d_adj_factor"
_M_DVD_Y = "ricequant_cn_eq_stock_dividend_y_sum"
_M_NP_TTM = "wind_cn_eq_stock_fininfo_is_ttm_net_profit"
_M_NP_Q = "wind_cn_eq_stock_fininfo_is_q_net_profit"
_M_SE = "wind_cn_eq_stock_fininfo_bs_mrq_se"
# Legacy derived matrix: FY1/90D consensus DPS selection belongs in this
# consumer. Use wind_cn_eq_stock_consensus_90d_fy1_dps_avg as the raw-state input.
_M_FCST_DPS = "wind_cn_eq_stock_consensus_dps_avg_fy1_90d"


class Strategy(StrategyBase):
    strategy_code = "GARP_LOW_VOL_DIVIDEND_GROWTH_V1"
    strategy_name = "低波红利成长 GARP 组合"
    author = "panyue"
    version = "0.1.0"
    category = "active"
    market = "CN_STOCK"
    frequency = "1d"
    description = "7步漏斗 (流动/连续分红/盈利/低波/高分红/单季ROE增速) 选50只等权月调"
    origin = "research_replication"
    tags = {
        "horizon": "M",
        "asset": "stock",
        "turnover": "mid",
    }

    def prepare(self, context: dict) -> None:
        matrix_root = context.get("matrix_root") or ".data/matrix"
        self._ma = MatrixAdapter(matrix_root)

        self._listed = self._ma.get_matrix(_M_LISTED)
        self._close = self._ma.load_panel(_M_CLOSE)
        self._adj = self._ma.load_panel(_M_ADJ)
        self._mv = self._ma.load_panel(_M_MV)
        self._turnover = self._ma.load_panel(_M_TURNOVER)
        self._st = self._ma.load_panel(_M_ST)

    def init(self, context):
        # commission: 单边 0.15% (双边千三), 通过 StrategyRunner commission_multiplier=1.875 配置
        context.last_rebal_month = None

    def handle_bar(self, context, bar_dict):
        from rqalpha.apis import get_next_trading_date

        T = context.now
        nd = get_next_trading_date(T)
        is_month_end = nd.month != T.month
        cur_ym = (T.year, T.month)
        if is_month_end and cur_ym != context.last_rebal_month:
            context.last_rebal_month = cur_ym
            self._rebalance(context, bar_dict, T)

    # ---- 7 步漏斗 ----

    def _rebalance(self, context, bar_dict, T: pd.Timestamp):
        u = self._step1_universe(T)
        u = self._step2_liquidity(u, T)
        u = self._step3_dividend_continuous(u, T)
        u = self._step4_profit(u, T)
        u = self._step5_low_vol(u, T)
        u = self._step6_dividend_yield(u, T)
        selected = self._step7_roe_growth(u, T, n=50)

        selected = self.filter_tradable(selected)
        if not selected:
            return

        w = 1.0 / len(selected)
        target = set(selected)
        current = set(context.portfolio.positions.keys())
        for obid in current - target:
            order_target_percent(obid, 0.0)
        for obid in selected:
            order_target_percent(obid, w)

    def _step1_universe(self, T: pd.Timestamp) -> list[str]:
        """上市满 6 月 + 非 ST + 3 月内未 ST."""
        cutoff = T - pd.DateOffset(months=6)
        listed_row = self._listed.iloc[0]
        listed_dates = pd.to_datetime(listed_row, errors="coerce")
        eligible = listed_dates[listed_dates <= cutoff].dropna().index.tolist()

        st_panel = self._st.loc[self._st.index <= T]
        if st_panel.empty:
            return eligible
        st_now = st_panel.iloc[-1]
        is_st_now = set(st_now[st_now == 1.0].index)

        st_3m_start = T - pd.DateOffset(months=3)
        st_3m = st_panel.loc[st_panel.index >= st_3m_start]
        if not st_3m.empty:
            was_st_3m = set(st_3m.max(axis=0).pipe(lambda s: s[s >= 1.0]).index)
        else:
            was_st_3m = set()

        bad = is_st_now | was_st_3m
        return [s for s in eligible if s not in bad]

    def _step2_liquidity(self, u: list[str], T: pd.Timestamp) -> list[str]:
        """剔除日均总市值或日均成交金额后 20%. 窗口 [T-252, T-1] 不含 T."""
        cols = [c for c in u if c in self._mv.columns and c in self._turnover.columns]

        mv_slice = self._mv[cols].loc[self._mv.index < T].tail(252)
        to_slice = self._turnover[cols].loc[self._turnover.index < T].tail(252)

        mv_avg = mv_slice.mean(axis=0).dropna()
        to_avg = to_slice.mean(axis=0).dropna()
        common = mv_avg.index.intersection(to_avg.index)
        if len(common) == 0:
            return u

        n = len(common)
        mv_rank = mv_avg[common].rank(ascending=True)
        to_rank = to_avg[common].rank(ascending=True)
        bad = set(common[(mv_rank <= 0.20 * n) | (to_rank <= 0.20 * n)])
        return [s for s in u if s in common and s not in bad]

    def _step3_dividend_continuous(self, u: list[str], T: pd.Timestamp) -> list[str]:
        """过去 3 个完整自然年度每年现金分红 > 0."""
        year_now = T.year
        required_years = [year_now - 3, year_now - 2, year_now - 1]

        dvd_raw = self._ma.get_matrix(_M_DVD_Y, T=T)
        if dvd_raw.empty:
            return u

        cols_in = [c for c in u if c in dvd_raw.columns]
        dvd_panel = dvd_raw[cols_in]
        biz_dates = dvd_panel.index

        passed = []
        for s in cols_in:
            count = 0
            for y in required_years:
                target = pd.Timestamp(f"{y}-12-31")
                mask = biz_dates == target
                if mask.any():
                    val = dvd_panel.loc[mask, s].iloc[-1]
                    if pd.notna(val) and val > 0:
                        count += 1
            if count >= 3:
                passed.append(s)
        return passed

    def _step4_profit(self, u: list[str], T: pd.Timestamp) -> list[str]:
        """净利润 TTM > 0 (PIT)."""
        np_ttm = self._ma.state_at(_M_NP_TTM, T)
        cols = [c for c in u if c in np_ttm.index]
        return [s for s in cols if pd.notna(np_ttm[s]) and np_ttm[s] > 0]

    def _step5_low_vol(self, u: list[str], T: pd.Timestamp) -> list[str]:
        """过去 252 日日收益率标准差升序取低波 50%. 窗口 [T-252, T-1] 不含 T."""
        cols = [c for c in u if c in self._close.columns and c in self._adj.columns]

        close = self._close[cols].loc[self._close.index < T].tail(253)
        adj = self._adj[cols].loc[self._adj.index < T].tail(253)

        close_adj = close * adj.reindex(close.index)
        ret = close_adj.pct_change().iloc[1:]
        valid_count = ret.notna().sum(axis=0)
        vol = ret.std().dropna()
        vol = vol[valid_count >= 151]
        if len(vol) == 0:
            return u

        n = len(vol)
        rank = vol.rank(ascending=True)
        keep = set(rank[rank <= 0.50 * n].index)
        return [s for s in u if s in keep]

    def _step6_dividend_yield(self, u: list[str], T: pd.Timestamp) -> list[str]:
        """预期股息率降序取前 50% (📖 p3 step6).

        yield = E_DPS (一致预期每股股利) / close_T
        """
        e_dps = self._ma.state_at(_M_FCST_DPS, T)
        close_slice = self._close.loc[self._close.index <= T]
        if close_slice.empty:
            return u
        close_T = close_slice.iloc[-1]

        dvd_yield = pd.Series(dtype="float64")
        for s in u:
            dps = e_dps.get(s, np.nan) if s in e_dps.index else np.nan
            price = close_T.get(s, np.nan) if s in close_T.index else np.nan
            if pd.isna(dps) or dps <= 0 or pd.isna(price) or price <= 0:
                continue
            dvd_yield[s] = dps / price

        if len(dvd_yield) == 0:
            return u
        n = len(dvd_yield)
        rank = dvd_yield.rank(ascending=False)
        keep = set(rank[rank <= 0.50 * n].index)
        return [s for s in u if s in keep]

    def _step7_roe_growth(self, u: list[str], T: pd.Timestamp, n: int = 50) -> list[str]:
        """单季 ROE YoY 增速降序取前 n 只.
        Wind IS/Q 已是单季净利润 (预算好的差分), 直接使用.
        """
        np_q_pit = self._ma.get_matrix(_M_NP_Q, T=T)
        se_pit = self._ma.get_matrix(_M_SE, T=T)

        roe_growth = pd.Series(dtype="float64")
        for s in u:
            if s not in np_q_pit.columns or s not in se_pit.columns:
                continue

            np_ser = np_q_pit[s].dropna()
            se_ser = se_pit[s].dropna()
            if len(np_ser) < 2 or len(se_ser) == 0:
                continue

            biz_latest = np_ser.index[-1]
            q_now = (biz_latest.month - 1) // 3 + 1
            yr_now = biz_latest.year

            sq_now = self._qval(np_ser, yr_now, q_now)
            sq_prev = self._qval(np_ser, yr_now - 1, q_now)
            if pd.isna(sq_now) or pd.isna(sq_prev):
                continue

            se_now = self._qval(se_ser, yr_now, q_now)
            se_prev = self._qval(se_ser, yr_now - 1, q_now)
            if pd.isna(se_now) or pd.isna(se_prev):
                continue
            if abs(se_now) < 1e-6 or abs(se_prev) < 1e-6:
                continue

            roe_now = sq_now / se_now
            roe_prev = sq_prev / se_prev

            roe_growth[s] = roe_now - roe_prev

        if len(roe_growth) == 0:
            return list(u[:n]) if len(u) > 0 else []

        roe_growth = roe_growth.replace([np.inf, -np.inf], np.nan).dropna()
        ranked = roe_growth.sort_values(ascending=False)
        return ranked.head(n).index.tolist()

    @staticmethod
    def _qval(ser: pd.Series, year: int, quarter: int) -> float:
        """按 (year, quarter) 从 biz_date 索引 Series 中取值."""
        month = quarter * 3
        mask = (ser.index.year == year) & (ser.index.month == month)
        matches = ser[mask]
        if matches.empty:
            return np.nan
        return matches.iloc[-1]
