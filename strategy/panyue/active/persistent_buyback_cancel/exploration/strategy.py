"""
Strategy: PERSISTENT_BUYBACK_CANCEL_V1 (+8 子策略网格)
SPEC: (see SPEC.md) — 注销型回购事件池 + 四硬指标过滤 + 回购强度TopN等权月调

九子策略 = 持续口径 {W12N1, W24N2, W36Y3} × universe {ALLA, CSI800, CSI300}
主类 Strategy = W24N2_ALLA。子类仅覆盖超参类属性, 信号管线共用 (模块级共享缓存)。

注销事件 D1v4 聚源结构化口径 (SPEC 4.5 D9 + 补充裁决, 用户拍板 2026-06-12):
- 数据源 gild LC_Buyback (Wind 回购专题断更 + 三源巨潮金标准对账后确立权威生产源)
- write_off_publ_date (注销完成公告日, 真 ann) 坐实 + 事件时点锚定
- 结构化排除: buyback_purpose∉{5 未达激励, 9 业绩补偿} (替代米筐文本匹配)
- event_procedure==1022 (实施完成); H/B 股外币事件**纳入** — 金额用 buyback_money_cny
  (注销公告日历史汇率折算人民币, 折算在 matrix builder 层统一完成)
- 信号层窗口 (lo, S] 比较保证 PIT (禁用快照 notna() 当 T 时点判据)
- ★快照表终态字段纪律: purpose/procedure/金额为终态值, 仅在 write_off_publ_date
  锚定下 PIT 安全 (以 first_publ_date 锚定+终态过滤=结构性前视, 米筐 INT 教训)

单位陷阱 (SPEC 5.3):
- percentage 为小数 (0.005=0.5%), 与米筐 buy_back_percent 同口径
- wind s_val_mv 万元 / CFO_TTM 元 → F4 比率 = cfo/(mv*1e4); buyback_money_cny 人民币元
- 宽表 panel 列 .XSHE/.XSHG, 事件长表 symbol .SZ/.SH → join 前后缀映射
- 交易日历用 trading_calendar matrix (指数 close 表含他市场日期, 不可作 A 股日历)
"""

from __future__ import annotations

import pandas as pd
from rqalpha.apis import order_target_percent

from quant_core.data.matrix import MatrixAdapter  # ★ 仅 prepare() 内调用; handle_bar 禁用
from quant_core.strategy import StrategyBase

# ── 模块级共享缓存 (9 子策略避免重复加载; key=(matrix_root,start,end)) ──
_SHARED: dict = {}

# ⚠ 上游 matrix 已删除 (2026-09-18): `whf_cn_eq_stock_profit_1d_cfo_ttm`, `wind_cn_eq_stock_valinfo_1d_s_val_mv`
#   原建自上一代 wind raw (wind_legacy), 该 raw 已退役删除, matrix 类与产物一并移除。
#   需要这些数据就基于新的 wind 原表镜像 (.data/raw/wind/, 90 张表) 重建 matrix ——
#   不要直接复用旧名字, 旧口径的列轴本身是错的 (旧 raw 导出时做过 WHERE 裁剪)。
_MX = {
    "buy_back": "gild_cn_eq_stock_buyback_event",   # D9 聚源权威源 (0.4.0)
    "pe": "gild_cn_eq_stock_valuation_1d_pe",
    "pb": "gild_cn_eq_stock_valuation_1d_pb",
    "cfo_ttm": "whf_cn_eq_stock_profit_1d_cfo_ttm",
    "liab": "ricequant_cn_eq_stock_fin_bs_all_total_liabilities",
    "assets": "ricequant_cn_eq_stock_fin_bs_all_total_assets",
    "mv": "wind_cn_eq_stock_valinfo_1d_s_val_mv",
    "member_all": "ricequant_cn_eq_stock_universe_1d_all_market_member",
    "member_300": "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member",
    "member_500": "ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member",
    "st": "ricequant_cn_cs_st",
    "suspended": "ricequant_cn_eq_stock_quote_1d_suspended",
    "listed": "ricequant_cn_cs_basicinfo_listed_date",
    "trading_cal": "ricequant_cn_all_market_trading_calendar_1d_is_open",
}

# D1 v4 聚源结构化口径常量 (SPEC 4.1 / 4.5 D9)
_PASSIVE_PURPOSES = (5, 9)   # 5=未达激励条件注销 / 9=业绩补偿注销 (被动, 非主动缩股)
_PROC_DONE = 1022            # event_procedure 实施完成


def _wind_to_obid(symbol: str) -> str:
    """事件长表 .SZ/.SH → panel 列 .XSHE/.XSHG (SPEC 5.3 双轨陷阱)."""
    if symbol.endswith(".SZ"):
        return symbol[:-3] + ".XSHE"
    if symbol.endswith(".SH"):
        return symbol[:-3] + ".XSHG"
    return symbol


def _load_shared(matrix_root: str, start: str, end: str) -> dict:
    """一次性加载 9 子策略共享的全部数据 (prepare 唯一数据入口)."""
    key = (matrix_root, start, end)
    if key in _SHARED:
        return _SHARED[key]

    ma = MatrixAdapter(matrix_root)

    # 1) A 股交易日历 + 月末调仓日 (T) + 信号截面 (S=T-1)
    #    ★不可用指数 close panel 全表 index — 表内含他市场指数, 行含 A 股休市日
    cal_df = ma.get_matrix(_MX["trading_cal"], start="2019-10-01", end=end)
    cal = cal_df[cal_df["cn"] == 1].index.sort_values()
    cal_bt = cal[(cal >= pd.Timestamp(start)) & (cal <= pd.Timestamp(end))]
    rebal_T: list[pd.Timestamp] = [
        cal_bt[i] for i in range(len(cal_bt) - 1)
        if cal_bt[i].month != cal_bt[i + 1].month
    ]  # 月末最后交易日 (区间末月不调仓, 避免无次月持有期)
    sig_S = {T: cal[cal < T][-1] for T in rebal_T}  # T-1 信号截面
    s_dates = pd.DatetimeIndex(sorted(sig_S.values()))

    # 2) 截面型数据 — 仅加载 78 个 S 截面 (calendar 模式, 内存友好)
    pe = ma.load_panel(_MX["pe"], calendar=s_dates)
    pb = ma.load_panel(_MX["pb"], calendar=s_dates)
    mv = ma.load_panel(_MX["mv"], calendar=s_dates)
    member = {
        "ALLA": ma.load_panel(_MX["member_all"], calendar=s_dates),
        "300": ma.load_panel(_MX["member_300"], calendar=s_dates),
        "500": ma.load_panel(_MX["member_500"], calendar=s_dates),
    }
    st = ma.load_panel(_MX["st"], calendar=s_dates)
    susp = ma.load_panel(_MX["suspended"], calendar=s_dates)

    # 3) 财务 PIT — 负债率 state panel (最新已披露报告期, ann<=S)
    liab = ma.load_state_panel(_MX["liab"], calendar=s_dates)
    assets = ma.load_state_panel(_MX["assets"], calendar=s_dates)

    # 4) CFO TTM 三时点 (SPEC 4.1 F3 / 4.5 D5: S, S-12M, S-24M 三截面 PIT)
    s_lag12 = pd.DatetimeIndex([d - pd.DateOffset(months=12) for d in s_dates])
    s_lag24 = pd.DatetimeIndex([d - pd.DateOffset(months=24) for d in s_dates])
    cfo_cal = pd.DatetimeIndex(sorted(set(s_dates) | set(s_lag12) | set(s_lag24)))
    cfo_ttm = ma.load_state_panel(_MX["cfo_ttm"], calendar=cfo_cal)

    # 5) 上市日期 (一行宽表 → Series)
    listed = ma.get_matrix(_MX["listed"]).iloc[0]
    listed = pd.to_datetime(listed, errors="coerce")

    # 6) 聚源回购计划长表 → D1v4 结构化口径 + D2 过滤 (SPEC 4.1 Step1, D9 切源)
    #    事件时点 = write_off_publ_date (注销完成公告日 ann, 公告即可见 — PIT 由信号层
    #    <= S 窗口保证; ★禁用快照 notna() 当 T 时点判据, 见 SPEC.10 #2)
    #    金额 = buyback_money_cny (D9 补充裁决: H/B 股外币事件纳入, 金额已按注销公告日历史汇率折算)
    bb = ma.get_matrix(_MX["buy_back"])
    valid = bb[
        bb["write_off_publ_date"].notna()                   # 注销坐实 (时点过滤在信号层)
        & ~bb["buyback_purpose"].isin(_PASSIVE_PURPOSES)    # 结构化码排除被动注销
        & (bb["event_procedure"] == _PROC_DONE)             # 实施完成 (防御脏行)
        & (bb["percentage"] >= 0.005)
        & bb["buyback_money_cny"].notna() & (bb["buyback_money_cny"] > 0)
    ].copy()
    valid["obid"] = valid["symbol"].map(_wind_to_obid)
    valid["date"] = pd.to_datetime(valid["write_off_publ_date"])  # 事件时点 = 注销完成公告日
    valid["buy_back_value"] = valid["buyback_money_cny"].astype(float)
    events = valid[["obid", "date", "buy_back_value"]].reset_index(drop=True)

    data = {
        "rebal_T": rebal_T, "sig_S": sig_S,
        "pe": pe, "pb": pb, "mv": mv,
        "member": member, "st": st, "susp": susp,
        "liab": liab, "assets": assets,
        "cfo_ttm": cfo_ttm, "listed": listed, "events": events,
    }
    _SHARED[key] = data
    return data


def _persistence_mask(events: pd.DataFrame, S: pd.Timestamp,
                      window_months: int, min_events) -> pd.Series:
    """持续性条件 (SPEC 4.1 Step2): 返回 obid → bool."""
    if min_events == "Y3":  # W36Y3: 3 个连续 12 月段每段 ≥1
        seg_ok = []
        for k in range(3):
            hi = S - pd.DateOffset(months=12 * k)
            lo = S - pd.DateOffset(months=12 * (k + 1))
            seg = events[(events["date"] > lo) & (events["date"] <= hi)]
            seg_ok.append(seg.groupby("obid").size() >= 1)
        ok = pd.concat(seg_ok, axis=1).fillna(False).all(axis=1)
        return ok[ok]
    lo = S - pd.DateOffset(months=window_months)
    win = events[(events["date"] > lo) & (events["date"] <= S)]
    cnt = win.groupby("obid").size()
    return cnt[cnt >= int(min_events)].astype(bool)


def _build_targets(shared: dict, pool: str, window_months: int, min_events,
                   top_n: int, params: dict) -> tuple[dict, list[dict]]:
    """逐调仓日跑漏斗 (SPEC 4.1 Step0-5), 返回 (target_map, funnel_log)."""
    target_map: dict = {}
    funnel_log: list[dict] = []
    ev = shared["events"]

    for T in shared["rebal_T"]:
        S = shared["sig_S"][T]
        # Step0 universe
        if pool == "ALLA":
            mem = shared["member"]["ALLA"].loc[S]
            u0 = set(mem[mem == 1].index)
        elif pool == "CSI800":
            m3 = shared["member"]["300"].loc[S]
            m5 = shared["member"]["500"].loc[S]
            u0 = set(m3[m3 == 1].index) | set(m5[m5 == 1].index)
        else:  # CSI300
            m3 = shared["member"]["300"].loc[S]
            u0 = set(m3[m3 == 1].index)
        listed = shared["listed"]
        u1 = {s for s in u0 if s in listed.index and pd.notna(listed[s])
              and listed[s] <= S - pd.Timedelta(days=params["min_listed_days"])}
        st_row = shared["st"].loc[S]
        u2 = {s for s in u1 if st_row.get(s) != 1}
        susp_row = shared["susp"].loc[S]
        u3 = {s for s in u2 if susp_row.get(s) != 1}

        # Step2 持续性 (ablation: skip_buyback=True 时跳过, 用于"纯因子无回购"对照)
        if params.get("skip_buyback", False):
            u4 = u3
        else:
            persist = _persistence_mask(ev, S, window_months, min_events)
            u4 = u3 & set(persist.index)

        # Step3 四硬指标 (T-1 PIT)
        pe = shared["pe"].loc[S]
        pb = shared["pb"].loc[S]
        mv = shared["mv"].loc[S]
        liab = shared["liab"].loc[S]
        assets = shared["assets"].loc[S]
        # F3: CFO_TTM 三时点 (S / S-12M / S-24M) 全为正 (SPEC 4.5 D5 TTM 口径)
        cfo_panel = shared["cfo_ttm"]
        c0 = cfo_panel.loc[S]
        c1 = cfo_panel.loc[S - pd.DateOffset(months=12)]
        c2 = cfo_panel.loc[S - pd.DateOffset(months=24)]
        cfo_ok = (c0 > 0) & (c1 > 0) & (c2 > 0)
        cfo_ok_syms = set(cfo_ok[cfo_ok].index)

        # 消融开关 (ablation study 用; 主策略默认全开): skip ⊆ {valuation, cfo, fcf, debt}
        skip = params.get("skip", frozenset())
        u5 = set()
        for s in u4:
            pe_v, pb_v = pe.get(s), pb.get(s)
            mv_v = mv.get(s)
            li_v, as_v = liab.get(s), assets.get(s)
            if "valuation" not in skip:
                if not (pd.notna(pe_v) and 0 < pe_v < params["pe_max"]):
                    continue
                if not (pd.notna(pb_v) and 0 < pb_v < params["pb_max"]):
                    continue
            if "cfo" not in skip and s not in cfo_ok_syms:
                continue
            # F4: CFO_TTM(元) / 总市值(万元×1e4) > 3% (SPEC 4.5 D4, 0.3.2 CFO 口径)
            if "fcf" not in skip:
                c0_v = c0.get(s)
                if not (pd.notna(c0_v) and pd.notna(mv_v) and mv_v > 0
                        and c0_v / (mv_v * 1e4) > params["fcf_mv_min"]):
                    continue
            if "debt" not in skip:
                if not (pd.notna(li_v) and pd.notna(as_v) and as_v > 0
                        and li_v / as_v < params["debt_ratio_max"]):
                    continue
            u5.add(s)

        # Step4 排序 top_n 等权 (rank_by: intensity=回购强度默认 / fcf_mv=CFO_TTM/市值, ablation 对照用)
        if params.get("rank_by", "intensity") == "fcf_mv":
            ratio = (c0.reindex(list(u5)) / (mv.reindex(list(u5)) * 1e4)).dropna()
            targets = list(ratio.sort_values(ascending=False).head(top_n).index)
        else:
            lo = S - pd.DateOffset(months=window_months if min_events != "Y3" else 36)
            win_ev = ev[(ev["date"] > lo) & (ev["date"] <= S) & ev["obid"].isin(u5)]
            amt = win_ev.groupby("obid")["buy_back_value"].sum()
            intensity = (amt / (mv.reindex(amt.index) * 1e4)).dropna()
            targets = list(intensity.sort_values(ascending=False).head(top_n).index)

        target_map[T.date()] = targets
        funnel_log.append({
            "T": str(T.date()), "S": str(S.date()),
            "u0": len(u0), "u1": len(u1), "u2": len(u2), "u3": len(u3),
            "u4": len(u4), "u5": len(u5), "n_target": len(targets),
            "flag": "SHORTFALL" if len(u5) < top_n else
                    ("WARN" if len(u5) < 2 * top_n else ""),
        })
    return target_map, funnel_log


class Strategy(StrategyBase):
    """主策略 W24N2_ALLA: 24月窗口≥2次注销回购 / 全A池 / Top30 等权月调."""

    strategy_code = "PERSISTENT_BUYBACK_CANCEL_V1"
    strategy_name = "持续注销回购质量选股"
    author = "panyue"
    version = "0.2.0"
    category = "active"
    market = "CN_STOCK"
    frequency = "D"
    description = "注销型回购事件池+四硬指标过滤+回购强度Top30等权月调"
    origin = "self_designed"
    tags = {
        "horizon": "M",
        "asset": "stock",
        "turnover": "mid",
    }

    # ── 子策略超参 (SPEC.3 / SPEC.8; 子类覆盖) ──
    WINDOW_MONTHS = 24
    MIN_EVENTS: int | str = 2          # int 或 "Y3"
    UNIVERSE_POOL = "ALLA"             # ALLA / CSI800 / CSI300

    # ── per-class 基准声明 (SPEC 9.1; run_backtest attach_declared_benchmark_nav 消费) ──
    benchmark_code = "000985.XSHG"
    benchmark_field = "ricequant_cn_eq_index_quote_1d_close"
    benchmark_name = "中证全指"

    # ── 共享硬指标参数 (SPEC.3) ──
    PARAMS = {
        "pe_max": 20.0,
        "pb_max": 2.0,
        "cfo_years": 3,
        "fcf_mv_min": 0.03,
        "debt_ratio_max": 0.60,
        "min_listed_days": 180,
    }
    TOP_N = 30
    CASH_BUFFER = 0.98                 # SPEC 7.4 预留 2% 现金

    def prepare(self, context: dict) -> None:
        """rqalpha event loop 启动前由 StrategyRunner 调用 — MatrixAdapter 唯一合法落点.

        预计算 {月末调仓日: 目标持仓} 查表 (每个截面只用 ann<=T-1 数据, SPEC 4.1/4.2),
        handle_bar 零数据拉取。
        """
        spec = context["spec_params"]
        matrix_root = context.get("matrix_root") or ".data/matrix"
        start = spec.get("start_date") or "2020-01-01"
        end = spec.get("end_date") or "2026-06-08"
        shared = _load_shared(matrix_root, start, end)
        self._target_map, self._funnel_log = _build_targets(
            shared, self.UNIVERSE_POOL, self.WINDOW_MONTHS, self.MIN_EVENTS,
            self.TOP_N, self.PARAMS,
        )
        n_short = sum(1 for f in self._funnel_log if f["flag"] == "SHORTFALL")
        print(f"[{self.strategy_code}] rebal={len(self._target_map)} "
              f"shortfall={n_short}/{len(self._funnel_log)}")

    def init(self, context):
        """rqalpha 初始化 (数据加载已在 prepare)."""
        context.rebal_dates = set(self._target_map.keys())

    def handle_bar(self, context, bar_dict):
        """月末调仓日: 先清仓未入选, 再等权买入 (SPEC 4.3 / 7.4)."""
        today = context.now.date()
        if today not in context.rebal_dates:
            return
        selected = self.filter_tradable(self._target_map[today])
        keep = set(selected)
        for obid in list(context.portfolio.positions.keys()):
            if obid not in keep:
                order_target_percent(obid, 0)
        if not selected:
            return  # 空仓月 (SPEC 4.1: |U5|=0 全仓现金)
        w = self.CASH_BUFFER / len(selected)
        for obid in selected:
            order_target_percent(obid, w)


# ── SPEC.8 子策略网格 (持续口径 × universe; 仅覆盖超参与元数据) ──

class StrategyW12N1ALLA(Strategy):
    strategy_code = "PBC_W12N1_ALLA_V1"
    strategy_name = "注销回购W12N1全A"
    description = "12月窗口≥1次注销回购/全A池/Top30等权月调"
    WINDOW_MONTHS = 12
    MIN_EVENTS = 1
    UNIVERSE_POOL = "ALLA"


class StrategyW36Y3ALLA(Strategy):
    strategy_code = "PBC_W36Y3_ALLA_V1"
    strategy_name = "注销回购W36Y3全A"
    description = "36月三段各≥1次注销回购/全A池/Top30等权月调"
    WINDOW_MONTHS = 36
    MIN_EVENTS = "Y3"
    UNIVERSE_POOL = "ALLA"


class StrategyW24N2CSI800(Strategy):
    strategy_code = "PBC_W24N2_CSI800_V1"
    strategy_name = "注销回购W24N2中证800"
    description = "24月窗口≥2次注销回购/中证800池/Top30等权月调"
    WINDOW_MONTHS = 24
    MIN_EVENTS = 2
    UNIVERSE_POOL = "CSI800"
    benchmark_code = "000906.XSHG"
    benchmark_name = "中证800"


class StrategyW12N1CSI800(Strategy):
    strategy_code = "PBC_W12N1_CSI800_V1"
    strategy_name = "注销回购W12N1中证800"
    description = "12月窗口≥1次注销回购/中证800池/Top30等权月调"
    WINDOW_MONTHS = 12
    MIN_EVENTS = 1
    UNIVERSE_POOL = "CSI800"
    benchmark_code = "000906.XSHG"
    benchmark_name = "中证800"


class StrategyW36Y3CSI800(Strategy):
    strategy_code = "PBC_W36Y3_CSI800_V1"
    strategy_name = "注销回购W36Y3中证800"
    description = "36月三段各≥1次注销回购/中证800池/Top30等权月调"
    WINDOW_MONTHS = 36
    MIN_EVENTS = "Y3"
    UNIVERSE_POOL = "CSI800"
    benchmark_code = "000906.XSHG"
    benchmark_name = "中证800"


class StrategyW24N2CSI300(Strategy):
    strategy_code = "PBC_W24N2_CSI300_V1"
    strategy_name = "注销回购W24N2沪深300"
    description = "24月窗口≥2次注销回购/沪深300池/Top30等权月调"
    WINDOW_MONTHS = 24
    MIN_EVENTS = 2
    UNIVERSE_POOL = "CSI300"
    benchmark_code = "000300.XSHG"
    benchmark_name = "沪深300"


class StrategyW12N1CSI300(Strategy):
    strategy_code = "PBC_W12N1_CSI300_V1"
    strategy_name = "注销回购W12N1沪深300"
    description = "12月窗口≥1次注销回购/沪深300池/Top30等权月调"
    WINDOW_MONTHS = 12
    MIN_EVENTS = 1
    UNIVERSE_POOL = "CSI300"
    benchmark_code = "000300.XSHG"
    benchmark_name = "沪深300"


class StrategyW36Y3CSI300(Strategy):
    strategy_code = "PBC_W36Y3_CSI300_V1"
    strategy_name = "注销回购W36Y3沪深300"
    description = "36月三段各≥1次注销回购/沪深300池/Top30等权月调"
    WINDOW_MONTHS = 36
    MIN_EVENTS = "Y3"
    UNIVERSE_POOL = "CSI300"
    benchmark_code = "000300.XSHG"
    benchmark_name = "沪深300"
