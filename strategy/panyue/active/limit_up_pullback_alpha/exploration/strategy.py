"""Strategy: LIMIT_UP_PULLBACK_ALPHA_V1

涨停板首板回调低吸策略 (华安证券研报复现).
SPEC: strategy/research/panyue/active/limit_up_pullback_alpha/SPEC.md

交易生命周期 (全 deferred 撮合: 买=T+1 open, 卖=T+1 open):
  ★ rqalpha 日频硬编码 matching_type=current_bar (next_bar 被忽略, 见 mod.py L60-63).
  买入: open_auction() hook 实现 T+1 open 价撮合:
    handle_bar(T): 信号检测 → 存入 _deferred_buys (不下单)
    open_auction(T+1): 执行 deferred 买入 → rqalpha 用 T+1 open 价撮合 ✓
    handle_bar(T+1): 确认成交 → 进入 _holdings
  卖出: open_auction() hook 实现 T+1 open 价撮合:
    handle_bar(T+N): 检测卖出信号 → 存入 _deferred_sells (不下单)
    open_auction(T+N+1): 执行 deferred 卖出 → rqalpha 用 T+N+1 open 价撮合 ✓
    (📖 原文 "次日卖出" = 信号 T 收盘观察, T+1 开盘执行)

★ r4-r6 历史修复: 见版本记录

★ r13 修复 (align r11-r12 诊断 — 首板信号质量):
  [FACTOR_SPEC] 涨停检测: pct阈值→精确up_limit价格 (gild matrix)
  [FACTOR_SPEC] 连板算法: 一字板参与streak计算但不产生首板信号
  [PORTFOLIO_LOGIC] 新股过滤: 排除上市<60交易日的股票

★ r15 实验 (卖侧跌停约束): orphan 方案 (即时 pop) 最优

★ r16-r17 修复 (align r15 诊断 — matching_type 根因):
  [EXEC_CONSTRAINT] rqalpha 日频不支持 next_bar → open_auction 全 deferred:
    - 买: 信号 T → open_auction(T+1) → fills T+1 open ✓ (📖 "开盘集合竞价买入")
    - 卖: 信号 T+N → open_auction(T+N+1) → fills T+N+1 open ✓ (📖 "次日卖出")

★ r19 修正 (用户确认正确执行模型):
  买 T+1 open, 卖 T+1 open (全 deferred). r18 混合卖=T close 是 front-running,
  原文 "次日卖出" 明确要求信号日后一日执行.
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

import logging
from typing import Any

import numpy as np
import pandas as pd
from rqalpha.apis import order_shares, order_target_percent, order_value

from quant_core.data.adapter import MatrixAdapter
from quant_core.strategy import StrategyBase

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# §3 参数常量 (与 SPEC.md §3 一一对应)
# ---------------------------------------------------------------------------
_PARAMS: dict[str, Any] = {
    # §3.1 信号判定
    "limit_up_pct_main": 0.098,
    "limit_up_pct_gem_star": 0.197,
    "limit_up_pct_bse": 0.295,
    "limit_up_pct_st": 0.048,
    "pullback_lower": -0.07,
    "pullback_upper": 0.03,
    "max_holding_days": 5,
    # §3.2 过滤
    "min_turnover_pct": 2.0,
    "max_market_cap_yuan": 100e8,        # 100 亿元
    "max_close_position": 0.8,
    "min_signal_score": 6,
    "min_industry_heat": 3,
    "max_industry_heat": 10,
    # §3.3 评分 (分箱边界见 _score_* 函数)
    # §3.4 情绪周期
    "sentiment_smooth_window": 3,
    "sentiment_decline_check_days": 3,
    "stoploss": {
        "climax": -0.05, "recovery": -0.04, "expansion": -0.04,
        "decline": -0.03, "ice": -0.02,
    },
    "nav_drawdown_cb": 0.15,
    "cb_cooldown_days": 60,              # ★ r4: CB 冷却期 (交易日)
    # §3.5 仓位 / 成本  ★ r6: 按原文图表4 修正
    "position_per_trade_pct": 0.20,      # ★ r6: 5%→20% (原文 "高潮4仓/回暖5仓" → 1/5=20% 基准)
    "position_multiplier": {
        "climax": 1.0, "recovery": 1.0, "expansion": 1.15,
        "decline": 0.5, "ice": 0.3,
    },
    # ★ r6 新增: 最大并发持仓数 (📖 p7 图表4 "高潮4仓/回暖5仓")
    "max_positions": {
        "climax": 4, "expansion": 5, "recovery": 5,
        "decline": 0, "ice": 2,          # decline=0 = 硬过滤 (📖 "非退潮期")
    },
}


class Strategy(StrategyBase):
    """涨停板首板回调低吸策略 — SPEC §4 信号定义 + §7 rqalpha 集成.

    ★ 全 deferred open_auction 撮合: handle_bar(T) 检测信号 → open_auction(T+1) 以 T+1 open 价撮合.
      rqalpha 日频不支持 next_bar, 但 OPEN_AUCTION 事件使用 open 价格 (matcher.py L96).
      买卖均走 deferred → open_auction → T+1 open 价, 符合原文 "次日卖出" 时序.
    """

    strategy_code = "LIMIT_UP_PULLBACK_ALPHA_V1"
    strategy_name = "涨停板首板回调低吸策略"
    author = "panyue"
    version = "0.8.0"
    category = "active"
    market = "CN_STOCK"
    frequency = "D"
    description = (
        "首板涨停次日回调 [-7%,+3%] T+1 open 买入, "
        "收盘非涨停 T+1 open 卖出, 骑乘连板, 阶段自适应止损 (max 5 天)"
    )
    origin = "research_replication"
    tags = {"horizon": "D", "asset": "stock", "turnover": "high"}

    # ================================================================
    # prepare() — MatrixAdapter 唯一合法落点
    # ================================================================
    def prepare(self, context: dict) -> None:  # noqa: C901
        spec = context["spec_params"]
        ma = MatrixAdapter(context.get("matrix_root") or ".data/matrix")

        start = spec.get("start_date", "2021-01-01")
        end = spec.get("end_date", "2025-12-31")
        self._p = _PARAMS
        self._initial_cash = float(spec.get("initial_cash", 1_000_000))

        # ── 加载行情 panel (ann==biz, dense) ──
        logger.info("[prepare] 加载行情 panel ...")
        self._close = ma.load_panel(
            "ricequant_cn_eq_stock_quote_1d_close", start=start, end=end
        )
        self._open = ma.load_panel(
            "ricequant_cn_eq_stock_quote_1d_open", start=start, end=end
        )
        self._high = ma.load_panel(
            "ricequant_cn_eq_stock_quote_1d_high", start=start, end=end
        )
        self._low = ma.load_panel(
            "ricequant_cn_eq_stock_quote_1d_low", start=start, end=end
        )
        self._volume = ma.load_panel(
            "ricequant_cn_eq_stock_quote_1d_volume", start=start, end=end
        )
        self._prev_close = ma.load_panel(
            "ricequant_cn_eq_stock_quote_1d_prev_close", start=start, end=end
        )
        self._turnover_pct = ma.load_panel(
            "ricequant_cn_eq_stock_turnover_1d_today", start=start, end=end
        )
        self._market_cap = ma.load_panel(
            "ricequant_cn_eq_stock_valuation_1d_market_cap", start=start, end=end
        )

        # ── 精确涨停价 (gild matrix — Wind 官方涨跌停价) ──
        logger.info("[prepare] 加载精确涨停价 (gild up_limit) ...")
        try:
            self._up_limit = ma.load_panel(
                "gild_cn_eq_stock_price_limit_up_limit", start=start, end=end
            )
            logger.info("[prepare] up_limit matrix loaded: %s", self._up_limit.shape)
        except Exception:
            self._up_limit = None
            logger.warning("[prepare] gild up_limit matrix not found, 回退到 pct 阈值")

        # ── 静态 / PIT panel ──
        logger.info("[prepare] 加载静态 + PIT panel ...")
        ind_raw = ma.get_matrix(
            "ricequant_cn_eq_stock_industry_zx_first_industry_name"
        )
        self._industry_map: pd.Series = ind_raw.iloc[0]

        self._st = ma.load_panel(
            "ricequant_cn_cs_st", start=start, end=end
        ).fillna(0)

        # ── 上市日期 (新股过滤用) ──
        listed_raw = ma.get_matrix("ricequant_cn_cs_basicinfo_listed_date")
        self._listed_date: pd.Series = listed_raw.iloc[0] if len(listed_raw) > 0 else pd.Series(dtype="datetime64[ns]")

        # ── 派生计算 ──
        logger.info("[prepare] 预计算涨停 / 首板 / 情绪 / 行业热度 ...")
        self._dates = self._close.index
        self._stocks = self._close.columns

        self._build_board_thresholds()
        self._build_limit_up()
        self._build_first_board()
        self._build_sentiment_phase()
        self._build_industry_heat()
        self._build_close_position()
        self._build_volume_ratio()

        logger.info(
            "[prepare] done — dates=%d  stocks=%d  limit_up_events=%d  first_boards=%d",
            len(self._dates), len(self._stocks),
            int(self._is_limit_up.sum().sum()),
            int(self._is_first_board.sum().sum()),
        )

    # ---------------------------------------------------------------
    # 派生面板 (prepare 内调用)
    # ---------------------------------------------------------------

    def _build_board_thresholds(self) -> None:
        """§4.2 — 按 secu_code 前缀确定涨停阈值."""
        p = self._p
        t = {}
        for col in self._stocks:
            code = col.split(".")[0]
            if code.startswith("688"):
                t[col] = p["limit_up_pct_gem_star"]
            elif code.startswith("300"):
                t[col] = p["limit_up_pct_gem_star"]
            elif code[:2] in ("43", "83", "87", "88", "92"):
                t[col] = p["limit_up_pct_bse"]
            else:
                t[col] = p["limit_up_pct_main"]
        self._board_threshold = pd.Series(t)

    def _build_limit_up(self) -> None:
        """§4.2 — 涨停标记 + 一字板 + 炸板.

        ★ r13: 优先使用精确 up_limit 价格 (gild matrix, Wind 官方涨停价),
        对未覆盖的股票回退到 pct 阈值检测.
        """
        pct = self._close / self._prev_close - 1
        self._pct_change = pct

        self._one_word = (self._high == self._low) & (self._volume > 0)

        # ── pct 阈值面板 (用于 fallback + 炸板检测) ──
        threshold_panel = pd.DataFrame(
            np.tile(self._board_threshold.values, (len(self._dates), 1)),
            index=self._dates,
            columns=self._stocks,
        )
        st_aligned = self._st.reindex(
            index=self._dates, columns=self._stocks, fill_value=0
        )
        threshold_panel = threshold_panel.where(
            st_aligned == 0, self._p["limit_up_pct_st"]
        )
        self._threshold_panel = threshold_panel

        # ── ★ r13: 精确 up_limit 检测 (优先) + pct fallback ──
        if self._up_limit is not None:
            # 对齐 up_limit 到 close 的 index × columns
            ul = self._up_limit.reindex(index=self._dates, columns=self._stocks)
            c = self._close
            # 精确检测: |close - up_limit| < 0.005 (float 精度容差)
            exact_lu = (np.abs(c.values - ul.values) < 0.005) & np.isfinite(ul.values)
            exact_lu_df = pd.DataFrame(exact_lu, index=self._dates, columns=self._stocks)
            # 对 up_limit 缺失 (NaN) 的股票×日期, 回退到 pct 阈值
            pct_lu = pct >= threshold_panel
            has_ul = ul.notna()
            # 合并: 有 up_limit → 用精确检测; 无 up_limit → 用 pct 检测
            is_limit_up_all = exact_lu_df.where(has_ul, pct_lu)
            logger.info(
                "[_build_limit_up] 精确检测覆盖率: %.1f%% (%d/%d)",
                has_ul.sum().sum() / has_ul.size * 100,
                int(has_ul.sum().sum()), has_ul.size,
            )
        else:
            # 无 up_limit matrix → 全部用 pct 阈值
            is_limit_up_all = pct >= threshold_panel

        # ★ r13: is_limit_up_all 包含一字板, 用于 streak 计算
        self._is_limit_up_all = is_limit_up_all

        # 换手板涨停 (排除一字板) — 用于首板信号 + 策略交易
        self._is_limit_up = is_limit_up_all & (~self._one_word)

        # 炸板: 盘中触及涨停价但收盘未封住
        limit_price = self._prev_close * (1 + threshold_panel)
        self._is_break_limit = (self._high >= limit_price) & (~is_limit_up_all)

    def _build_first_board(self) -> None:
        """§4.3 — 首板识别 (连板序号 == 1).

        ★ r13 修复: streak 在全部涨停 (含一字板) 上计算.
        原文 "首板 = 连板序列中的第1板": 连板序列包含所有类型涨停,
        但首板信号池只取换手板 (非一字板). 旧代码在换手板-only 上算 streak,
        导致一字板打断连板 → 虚假首板 (多 2,164 个).
        """
        # ★ streak 在全部涨停 (含一字板) 上计算
        lu = self._is_limit_up_all.astype(int)
        streak = lu.copy()
        for i in range(1, len(streak)):
            prev = streak.iloc[i - 1]
            cur = lu.iloc[i]
            streak.iloc[i] = (prev + cur) * cur
        # ★ 首板 = streak==1 AND 换手板 (非一字板)
        self._is_first_board = (streak == 1) & self._is_limit_up

    def _build_sentiment_phase(self) -> None:
        """§4.5 — 情绪周期五阶段分类.

        ★ r6 修正: Config D — elif 顺序修正 + 阈值校准.
        关键修正 (r5 诊断 [FACTOR_SPEC]):
          1. elif 顺序: climax→expansion→decline→ice→recovery(默认兜底)
             (r4 recovery 条件 ma5/ma20>1.05 在 decline/ice 之前, 吞掉 ~68% 天数)
          2. climax: lu≥80 AND ma5>ma20 (r4 lu≥100 AND ma5/ma20>1.5 太严, 仅 0.7%)
          3. expansion: 连续 2 日 MA5 上升 AND lu∈[50,80) (不依赖 ma5/ma20 比率)
          4. recovery 改为 else 兜底 (不设独立条件, 避免抢占)
        目标分布: climax ~19%, expansion ~13%, recovery ~39%, ice ~10%, decline ~19%.
        """
        n_lu = self._is_limit_up.sum(axis=1)
        n_brk = self._is_break_limit.sum(axis=1)
        eps = 1e-9
        brk_rate = n_brk / (n_lu + n_brk + eps)

        ma5 = n_lu.rolling(5, min_periods=1).mean()
        ma20 = n_lu.rolling(20, min_periods=1).mean()

        phases: list[str] = []
        prev_phase = "recovery"
        recent: list[str] = []

        for i in range(len(self._dates)):
            lu_i = n_lu.iloc[i]
            ma5_i = ma5.iloc[i]
            ma20_i = ma20.iloc[i]
            brk_i = brk_rate.iloc[i]

            # ★ r6 Config D: climax — 涨停数≥80 且短期均线>长期均线
            if lu_i >= 80 and ma5_i > ma20_i:
                raw = "climax"
            # ★ r6 Config D: expansion — 连续 2 日 MA5 上升 + 涨停数 [50, 80)
            elif (
                i >= 2
                and ma5.iloc[i] > ma5.iloc[i - 1]
                and ma5.iloc[i - 1] > ma5.iloc[i - 2]
                and lu_i >= 50
                and lu_i < 80
            ):
                raw = "expansion"
            # ★ r6: decline BEFORE ice/recovery (修正 elif 顺序)
            elif (
                (ma20_i > eps and ma5_i / ma20_i < 0.80)
                or (
                    i >= 3
                    and all(n_lu.iloc[i - j] < n_lu.iloc[i - j - 1] for j in range(3))
                    and brk_i > brk_rate.iloc[i - 1]
                )
            ):
                raw = "decline"
            # ★ r6: ice BEFORE recovery (修正 elif 顺序)
            elif lu_i < 30:
                raw = "ice"
            # ★ r6: recovery = 默认兜底 (不设独立条件)
            else:
                raw = "recovery"

            # 3 日平滑: 若 3 日内变化 >=2 次 → 保持前一阶段
            recent.append(raw)
            if len(recent) > 3:
                recent.pop(0)
            changes = sum(
                1 for j in range(1, len(recent)) if recent[j] != recent[j - 1]
            )
            phase = prev_phase if changes >= 2 else raw
            phases.append(phase)
            prev_phase = phase

        self._sentiment_phase = pd.Series(
            phases, index=self._dates, name="sentiment_phase"
        )

    def _build_industry_heat(self) -> None:
        """§4.4 F2 — 每日各中信一级行业涨停股数."""
        ind = self._industry_map.reindex(self._stocks)
        heat_records: dict[pd.Timestamp, dict[str, int]] = {}

        for date in self._dates:
            lu_day = self._is_limit_up.loc[date]
            lu_stocks = lu_day[lu_day].index
            if lu_stocks.empty:
                heat_records[date] = {}
                continue
            ind_of_lu = ind.reindex(lu_stocks).dropna()
            heat_records[date] = ind_of_lu.value_counts().to_dict()

        self._industry_heat_df = pd.DataFrame(heat_records).T.fillna(0).astype(int)

    def _build_close_position(self) -> None:
        """§4.4 F3 — 日内收盘位置 (close - low) / (high - low)."""
        hl = self._high - self._low
        self._close_pos = ((self._close - self._low) / hl.replace(0, np.nan)).clip(
            0, 1
        )

    def _build_volume_ratio(self) -> None:
        """§4.4 F4 — vol[T] / vol[T-1]."""
        self._vol_ratio = self._volume / self._volume.shift(1)

    # ---------------------------------------------------------------
    # 评分子函数 (SPEC §4.4, 纯标量)
    # ---------------------------------------------------------------

    @staticmethod
    def _score_market_cap(mc_yuan: float) -> float:
        """F1 市值评分 (单位: 元). 📖 p14 图表13 启发."""
        mc_yi = mc_yuan / 1e8
        if mc_yi <= 15:
            return 3.0
        if mc_yi <= 30:
            return 2.0
        if mc_yi <= 50:
            return 1.0
        if mc_yi <= 100:
            return 0.5
        return 0.0

    @staticmethod
    def _score_industry_heat(heat: int) -> float:
        """F2 行业涨停数评分. [假设公式]."""
        if heat >= 5:
            return 3.0
        if heat >= 3:
            return 2.0
        if heat >= 1:
            return 1.0
        return 0.0

    @staticmethod
    def _score_close_pos(pos: float) -> float:
        """F3 收盘位置评分 (低位优先). 📖 p15 图表15."""
        if pos <= 0.2:
            return 4.0
        if pos <= 0.4:
            return 3.0
        if pos <= 0.6:
            return 2.0
        if pos <= 0.8:
            return 1.0
        return 0.0

    @staticmethod
    def _score_vol_ratio(ratio: float) -> float:
        """F4 成交量比评分 (缩量优先). 📖 p14 图表14 启发."""
        if ratio <= 0.5:
            return 2.0
        if ratio <= 0.7:
            return 1.5
        if ratio <= 1.0:
            return 0.5
        return 0.0

    @staticmethod
    def _score_sentiment(phase: str) -> float:
        """F5 情绪阶段评分. 📖 p9 图表7."""
        return {
            "climax": 3.0,
            "expansion": 2.0,
            "recovery": 1.5,
            "ice": 0.5,
            "decline": 0.0,
        }.get(phase, 0.0)

    # ---------------------------------------------------------------
    # 辅助方法
    # ---------------------------------------------------------------

    def _get_close(self, obid: str, date: pd.Timestamp,
                   bar_dict: Any) -> float:
        """获取 close — 优先 panel, bar_dict 补位."""
        v = np.nan
        if obid in self._close.columns and date in self._close.index:
            v = self._close.at[date, obid]
        if (np.isnan(v) or v <= 0) and obid in bar_dict and bar_dict[obid] is not None:
            v = bar_dict[obid].close
        return v

    # ================================================================
    # rqalpha 生命周期
    # ================================================================

    def init(self, context) -> None:
        """rqalpha init — 初始化持仓追踪状态.

        ★ 全 deferred 撮合 (买=T+1 open, 卖=T+1 open):
          handle_bar(T): 检测买入信号 → _deferred_buys; 检测卖出信号 → _deferred_sells
          open_auction(T+1): 执行 _deferred_sells 卖出 + _deferred_buys 买入
                             → rqalpha 用 T+1 open 撮合 ✓
          handle_bar(T+1): 确认 open_auction 成交 → _holdings
        """
        self._holdings: dict[str, dict] = {}          # obid → info (已确认持仓)
        self._deferred_buys: dict[str, dict] = {}     # 买入信号已检测, 待 open_auction 下单
        self._deferred_sells: set[str] = set()        # ★ 卖出信号已检测, 待 open_auction 执行
        self._pending_buys: dict[str, dict] = {}      # open_auction 已下单, 待 handle_bar 确认
        self._nav_peak: float = self._initial_cash
        self._circuit_breaker: bool = False
        self._cb_trigger_idx: int | None = None       # ★ r4: CB 触发时的日期索引

    def open_auction(self, context, bar_dict) -> None:
        """集合竞价阶段 — 先执行 deferred 卖出, 再执行 deferred 买入.

        ★ rqalpha 日频事件顺序: BEFORE_TRADING → OPEN_AUCTION → BAR → AFTER_TRADING
          在 OPEN_AUCTION 阶段下单, matcher 自动用 open 价格 (见 matcher.py L96-97).
          open_auction 阶段 PartialBarObject 无 last 字段, 须用 order_shares (非 order_value).
        ★ 全 deferred: 买卖均经 open_auction → T+1 open 价撮合 (📖 "次日卖出").
        """
        # ── 先执行 deferred 卖出 (释放资金 + 仓位, 供后续买入) ──
        for obid in list(self._deferred_sells):
            try:
                order = order_target_percent(obid, 0)
            except Exception:  # noqa: BLE001
                order = None
            if order is not None:
                if obid in self._holdings:
                    del self._holdings[obid]
                logger.debug("[SELL FILL OA] %s deferred sell executed at open", obid)
            else:
                # 卖出失败 (跌停封死等) — 保留 holdings, 下个 bar 重新评估
                logger.debug("[SELL FAIL OA] %s deferred sell failed, keep holding", obid)
        self._deferred_sells.clear()

        # ── 执行 deferred 买入 — 用 open 价计算股数, open_auction 撮合用 open 价 ──
        for obid, dinfo in list(self._deferred_buys.items()):
            open_px = np.nan
            try:
                open_px = bar_dict[obid].open
            except (KeyError, AttributeError, TypeError):
                pass
            if np.isnan(open_px) or open_px <= 0:
                continue
            shares = int(dinfo["cash"] / open_px / 100) * 100  # A 股 100 股整手
            if shares < 100:
                continue
            try:
                order = order_shares(obid, shares)
            except Exception:  # noqa: BLE001
                order = None
            if order is not None:
                self._pending_buys[obid] = {
                    "score": dinfo["score"],
                    "phase": dinfo["phase"],
                }
        self._deferred_buys.clear()

    def handle_bar(self, context, bar_dict) -> None:  # noqa: C901
        """每日收盘触发.

        ★ 全 deferred: 买=T+1 open (open_auction), 卖=T+1 open (open_auction).
          Phase 0: 确认 open_auction 成交 (买入)
          Phase 1: 检测卖出信号 → _deferred_sells (留给明日 open_auction at T+1 open)
          Phase 2: 检测买入信号 → _deferred_buys (留给明日 open_auction at T+1 open)

        信号时序:
          - T-1 首板涨停 (self._is_first_board[T_m1])
          - T 回调确认 (close[T] / close[T_m1] in [-7%, +3%])
          - T+1 open 买入 (open_auction 撮合)
        卖出时序:
          - T+N close 非涨停 → 存入 _deferred_sells → T+N+1 open 卖出 (📖 "次日卖出")
        """
        T = pd.Timestamp(context.now).normalize()
        t_idx = self._dates.get_indexer([T], method="pad")[0]
        if t_idx < 1:
            return

        T_actual = self._dates[t_idx]
        T_m1 = self._dates[t_idx - 1]  # T-1 (首板涨停日)

        # ================================================================
        # Phase 0: 确认 open_auction 成交
        # ================================================================
        just_confirmed: set[str] = set()   # ★ T+1: 今日买入, 不可当日卖出
        for obid in list(self._pending_buys.keys()):
            pinfo = self._pending_buys[obid]
            pos = context.portfolio.positions.get(obid)
            if pos is not None and pos.quantity > 0:
                self._holdings[obid] = {
                    "entry_date": T_actual,
                    "entry_price": pos.avg_price,   # open_auction 成交价 = T open
                    "entry_phase": pinfo["phase"],
                    "hold_days": 0,  # Phase 1 递增 → 首次 check 时 =1
                    "score": pinfo["score"],
                }
                just_confirmed.add(obid)
                logger.debug("[BUY FILL] %s @ %.2f  score=%.1f",
                             obid, pos.avg_price, pinfo["score"])
            del self._pending_buys[obid]

        # ================================================================
        # Phase 1: 检测卖出信号 → _deferred_sells (T+1 open 撮合)
        # ================================================================
        phase_today = self._sentiment_phase.iloc[t_idx]
        stoploss = self._p["stoploss"].get(phase_today, -0.04)

        for obid, info in list(self._holdings.items()):
            # ★ T+1: 今日 open_auction 买入的股票不可当日卖出
            if obid in just_confirmed:
                info["hold_days"] += 1
                continue

            # ★ 已在 deferred_sells 队列 → 跳过 (等明日 open_auction 执行)
            if obid in self._deferred_sells:
                continue

            info["hold_days"] += 1

            cur_close = self._get_close(obid, T_actual, bar_dict)
            if np.isnan(cur_close) or cur_close <= 0:
                continue

            day_return = cur_close / info["entry_price"] - 1
            should_sell = False

            # 止损 (§4.1: 阶段自适应)
            if day_return <= stoploss:
                should_sell = True
            # 最大持仓天数 (§4.1: max 5 天)
            elif info["hold_days"] >= self._p["max_holding_days"]:
                should_sell = True
            else:
                # 骑乘判定: 今日收盘涨停 → 继续持有; 非涨停 → 卖出
                is_lu_today = False
                if obid in self._is_limit_up.columns and T_actual in self._is_limit_up.index:
                    is_lu_today = bool(self._is_limit_up.at[T_actual, obid])
                if not is_lu_today:
                    should_sell = True

            if should_sell:
                # ★ r19: deferred 卖出 → 明日 open_auction at T+1 open (📖 "次日卖出")
                self._deferred_sells.add(obid)

        # ================================================================
        # Phase 2: 买入
        # ================================================================

        # 2a. 回撤熔断检查 (SPEC §4.1 + ★ r4: 冷却期恢复)
        nav = context.portfolio.total_value
        if nav > self._nav_peak:
            self._nav_peak = nav
        drawdown = (self._nav_peak - nav) / self._nav_peak if self._nav_peak > 0 else 0

        if drawdown > self._p["nav_drawdown_cb"]:
            if not self._circuit_breaker:
                logger.info(
                    "[CB] 回撤熔断触发: dd=%.2f%% > %.0f%%  NAV=%.0f peak=%.0f",
                    drawdown * 100, self._p["nav_drawdown_cb"] * 100, nav,
                    self._nav_peak,
                )
                self._cb_trigger_idx = t_idx
            self._circuit_breaker = True
        elif self._circuit_breaker and drawdown <= self._p["nav_drawdown_cb"]:
            logger.info(
                "[CB] 熔断恢复 (回撤收窄): dd=%.2f%% <= %.0f%%  NAV=%.0f",
                drawdown * 100, self._p["nav_drawdown_cb"] * 100, nav,
            )
            self._circuit_breaker = False
            self._cb_trigger_idx = None

        # ★ r4: 冷却期恢复 — 防止 CB 死锁
        if (
            self._circuit_breaker
            and self._cb_trigger_idx is not None
            and (t_idx - self._cb_trigger_idx) >= self._p["cb_cooldown_days"]
        ):
            logger.info(
                "[CB] 冷却期恢复: %d 交易日后自动解除  dd=%.2f%%  NAV=%.0f",
                t_idx - self._cb_trigger_idx, drawdown * 100, nav,
            )
            self._circuit_breaker = False
            # 重置 peak 到当前 NAV (避免立即再次触发)
            self._nav_peak = nav
            self._cb_trigger_idx = None

        if self._circuit_breaker:
            return

        # ★ r6: 退潮期硬过滤 (📖 p7 图表4 "非退潮期" = decline 期不买入)
        phase_today_str = self._sentiment_phase.iloc[t_idx]
        max_pos = self._p["max_positions"].get(phase_today_str, 5)
        if max_pos == 0:
            # decline=0 → 完全禁止买入
            return

        # ★ r6: 最大并发持仓检查 (📖 p7 图表4 "高潮4仓/回暖5仓")
        # 有效持仓 = 已持仓 - 待卖出 + 待确认 + 待买入
        current_positions = (
            len(self._holdings) - len(self._deferred_sells)
            + len(self._pending_buys) + len(self._deferred_buys)
        )
        if current_positions >= max_pos:
            return

        # 2b. 扫 T-1 首板涨停集 (★ 信号时序偏移: T-1 首板 + T 回调)
        if T_m1 not in self._is_first_board.index:
            return
        fb_tm1 = self._is_first_board.loc[T_m1]
        candidates = fb_tm1[fb_tm1].index.tolist()
        if not candidates:
            return

        # 2c-2d. 逐只检查 T 回调条件 + 评分 (全部 T 日已知数据)
        buy_list: list[tuple[str, float]] = []

        for obid in candidates:
            try:
                if obid not in self._close.columns:
                    continue

                # ★ r13: 新股过滤 — 排除上市<60交易日 (📖 隐含数据预处理)
                if obid in self._listed_date.index:
                    ld = self._listed_date[obid]
                    if pd.notna(ld):
                        ld_ts = pd.Timestamp(ld)
                        if (T_m1 - ld_ts).days < 90:  # ~60 交易日 ≈ 90 日历日
                            continue

                # ★ r13: ST 排除 — 检查 T-1 涨停日 (📖 Figure 5 T-2 条件)
                is_st = False
                if obid in self._st.columns and T_m1 in self._st.index:
                    is_st = self._st.at[T_m1, obid] > 0
                if is_st:
                    continue

                # ★ r13: 市值硬过滤 — 检查 T-1 涨停日 (📖 Figure 5 "市值<100亿")
                mc_tm1 = self._market_cap.at[T_m1, obid] if obid in self._market_cap.columns else np.nan
                if np.isnan(mc_tm1) or mc_tm1 > self._p["max_market_cap_yuan"]:
                    continue

                # T 日收盘 + T-1 日收盘
                close_t = self._close.at[T_actual, obid]
                close_tm1 = self._close.at[T_m1, obid]
                if np.isnan(close_t) or np.isnan(close_tm1) or close_tm1 <= 0:
                    continue

                # --- 回调幅度: close[T] / close[T-1] - 1 (SPEC §4.1) ---
                pullback = close_t / close_tm1 - 1
                if not (self._p["pullback_lower"] <= pullback <= self._p["pullback_upper"]):
                    continue

                # --- 收盘位置 (SPEC §4.4 B3): T 日 ---
                cp = self._close_pos.at[T_actual, obid] if obid in self._close_pos.columns else np.nan
                if np.isnan(cp) or cp > self._p["max_close_position"]:
                    continue

                # --- 换手率 (SPEC §3.2): T 日 ---
                turn = self._turnover_pct.at[T_actual, obid] if obid in self._turnover_pct.columns else np.nan
                if np.isnan(turn) or turn < self._p["min_turnover_pct"]:
                    continue

                # --- 市值评分用 T 日 (已在上方用 T-1 做硬过滤) ---
                mc = self._market_cap.at[T_actual, obid] if obid in self._market_cap.columns else mc_tm1

                # --- 行业热度 (SPEC §3.2): T 日涨停统计 ---
                ind_name = self._industry_map.get(obid)
                heat = 0
                if ind_name and T_actual in self._industry_heat_df.index:
                    heat = int(self._industry_heat_df.at[T_actual, ind_name]) if ind_name in self._industry_heat_df.columns else 0
                if not (self._p["min_industry_heat"] <= heat <= self._p["max_industry_heat"]):
                    continue

                # --- 多因子评分 (SPEC §4.4, T 日数据) ---
                vr = self._vol_ratio.at[T_actual, obid] if obid in self._vol_ratio.columns else np.nan
                phase_t = self._sentiment_phase.iloc[t_idx]

                score = (
                    self._score_market_cap(mc)
                    + self._score_industry_heat(heat)
                    + self._score_close_pos(cp)
                    + (self._score_vol_ratio(vr) if not np.isnan(vr) else 0.0)
                    + self._score_sentiment(phase_t)
                )
                if score < self._p["min_signal_score"]:
                    continue

                # ★ 不再手动检查 T+1 开盘涨停 — rqalpha price_limit 约束自动拒单

                # --- 已持有 / 已挂单 / 已 deferred → 跳过 ---
                if (obid in self._holdings or obid in self._pending_buys
                        or obid in self._deferred_buys):
                    continue

                buy_list.append((obid, score))

            except (KeyError, TypeError):
                continue

        # 2e. 按评分降序, 存入 _deferred_buys → 下一 bar Phase 0b 执行
        buy_list.sort(key=lambda x: -x[1])
        pos_mult = self._p["position_multiplier"].get(phase_today_str, 1.0)
        cash_per_trade = (
            context.portfolio.total_value
            * self._p["position_per_trade_pct"]
            * pos_mult
        )

        # deferred 已承诺的资金
        committed_cash = sum(d["cash"] for d in self._deferred_buys.values())

        for obid, score in buy_list:
            # ★ r6: 买入循环内再次检查仓位上限 (逐只递增)
            active = (
                len(self._holdings) - len(self._deferred_sells)
                + len(self._pending_buys) + len(self._deferred_buys)
            )
            if active >= max_pos:
                break
            available_cash = context.portfolio.cash - committed_cash
            if available_cash < cash_per_trade * 0.5:
                break

            # ★ r16: 不立即下单, 延迟到 T+1 执行 (模拟 next_bar)
            self._deferred_buys[obid] = {
                "score": score,
                "phase": phase_today_str,
                "cash": cash_per_trade,
            }
            committed_cash += cash_per_trade
