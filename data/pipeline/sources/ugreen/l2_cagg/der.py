"""第二层 (d 聚合) · 通联 DER 逐笔 / 快照 / 竞价类日值: 只读第一层 (cn_eq_stock_l2c_*) + 米筐日线 (前收 / 涨跌停价) → 每股每日一行。

产出 `.data/raw/derived/cn_eq_stock_tonglian_der_l2c/<yyyymmdd>.parquet` (symbol = 000001.XSHE 风格 + 各列)。
口径与对通联真值的一致度见 factor/panyue/tonglian_factors SPEC §13.9 / §13.10; STATUS 记 (状态, 抽样日截面秩相关)。
2026-11-25 对 195 个真值日全量核对 (factor/panyue/tonglian_factors/rounds/r6/align/der_l2c_vs_truth.csv, SPEC §13.13), 档位变动的列已改为全量值; 收录等级以全量核对表为准。
替代旧的 tonglian_der/build_l2.py (al2 成交配对口径, 看不到全天挂单)。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from data.pipeline.sources.ugreen.l2_cagg.build import DERIVED, out_path

DATASET = "cn_eq_stock_tonglian_der_l2c"
OUT_DIR = DERIVED / DATASET
MS = lambda h, m, s=0: ((h * 60 + m) * 60 + s) * 1000  # noqa: E731
# 委托金额档 → 通联大小单 (小 < 4 万 / 中 4~20 万 / 大 20~100 万 / 特大 ≥ 100 万); 档号见 flow.EDGES
CLS = {"S": (0, 1, 2), "M": (3, 4, 5), "L": (6, 7, 8), "X": (9, 10, 11)}

STATUS = {
    # 竞价阶段成交 / 撤单 (全量委托, 逐值精确)
    **{c: ("ok", 1.0) for c in ["T_OR_OP1", "BUY_T_OR_OP1", "SELL_T_OR_OP1", "T_OR_OP2", "BUY_T_OR_OP2", "SELL_T_OR_OP2", "T_OR_CP", "BUY_T_OR_CP",
                                "SELL_T_OR_CP", "W_OR_OP1", "BUY_W_OR_OP1", "SELL_W_OR_OP1"]},
    # 市价 / 限价 (只有深市)
    **{c: ("ok", 1.0) for c in ["MARKET_OR", "MARKET_LIMIT_OR", "MARKET_BUY_MARKET_OR", "MARKET_B_LIMIT_B_OR", "MARKET_S_LIMIT_S_OR",
                                "MARKET_B_LIMIT_S_OR", "MARKET_S_LIMIT_B_OR"]},
    "LIMIT_BUY_LIMIT_OR": ("ok", 0.999), "TRADE_CBUY_RATIO": ("ok", 0.999), "TRADE_CSELL_RATIO": ("ok", 0.999), "TRADE_CRATIO": ("ok", 0.999),
    "S_ORDER_RATIO": ("ok", 0.972), "M_ORDER_RATIO": ("ok", 0.968), "L_ORDER_RATIO": ("ok", 0.975), "XLS_ORDER_RATIO": ("ok", 0.990),
    "ORDER_ISLAND_BUY_MU": ("ok", 0.998), "ORDER_ISLAND_BUY_SD": ("ok", 0.995), "ORDER_ISLAND_SELL_MU": ("ok", 0.998), "ORDER_ISLAND_SELL_SD": ("ok", 0.994),
    # 成交类 (沿用 §13.6 已定口径, 改由全量逐笔算)
    "ACT": ("ok", 0.973), "S_ACT": ("ok", 0.9975), "M_ACT": ("ok", 0.992), "L_ACT": ("ok", 0.979), "X_ACT": ("partial", 0.936),  # 全量
    "NET_ACTIVE_INT_OPEN": ("ok", 0.955), "INTENT_RATIO_OPEN": ("ok", 0.972), "INTENT_INT_OPEN": ("partial", 0.919),
    "ACTIVE_NET_BUY_INT_OPEN": ("ok", 0.955), "ACTIVE_NET_BUY_INT_INTRA": ("ok", 0.957),  # 全量 (抽样 0.949 / 0.941)
    "BUY_NUMBER": ("ok", 1.0), "SELL_NUMBER": ("ok", 0.9999), "SELL_PLUS_BUY": ("ok", 0.998), "WEIGHTED_PRICE": ("ok", 1.0),
    "BUY_CONCENTRATE": ("ok", 0.968), "SELL_CONCENTRATE": ("ok", 0.968), "ORDER_CONCENTRATE": ("ok", 0.974), "APT_EIGHTY": ("ok", 0.966),
    "BUYSELL_SHEET": ("partial", 0.902), "NET_BUY_RATIO_L": ("partial", 0.865),
    "BUY_RATIO_L": ("partial", 0.853), "SELL_RATIO_L": ("partial", 0.853), "ORDER_RATIO_L": ("partial", 0.830),
    # B 组 (SPEC §13.10; 数值 = 破解时 6~20 个真值日中位, 全量核对后更新)
    "BUY_ACTIVE_RATE": ("ok", 0.998), "ACTIVE_BUY_RATIO_INTRA": ("ok", 0.998), "EARLY_BUY_SELL_RATIO": ("ok", 1.0), "SELL_SUB_BUY": ("ok", 0.9997),
    "BIGBUY_BIGSELL_1P0": ("ok", 0.998), "BIGBUY_1P0_AFO": ("ok", 0.997), "BIG_B_BIG_S_1P0_AFO": ("ok", 0.997), "BIG_B_BIG_S_1P0_BFC": ("ok", 0.991),
    "LMS": ("ok", 0.984), "RL_OBC_ORDER_RATIO": ("ok", 0.959), "TRADE_IMB_FOLLOW": ("ok", 0.952), "TRADE_IMB_ISOLATE": ("ok", 0.979),
    "NET_INFLOW_L_RATIO_L": ("partial", 0.868), "TOX": ("partial", 0.920),
    # B 组第二轮 (SPEC §13.10; 长短 = 委托成交跨度 ≥ 同方向均值 + 1σ, 第一层第 4 版; 数值 = 6 个抽样日中位, 全量核对后更新)
    "BB_SB_BS_LS": ("ok", 0.989), "BB_SB_BS_SS": ("ok", 0.986), "BB_SB_SS_LS": ("ok", 0.978), "SB_SB_BS_LS_BFC": ("ok", 0.989),
    "SB_SB_SS_LS": ("ok", 0.985), "SHORT_B_LONG_S_1P0": ("ok", 0.987), "BUY_RATIO_L_TRANS_O": ("ok", 0.988),
    # 快照类
    "OIR": ("ok", 0.984), "PRESSURE": ("ok", 0.965), "PRSI": ("ok", 0.991), "CPQSI": ("partial", 0.945),  # 全量 (抽样 0.965)
    "VOI": ("partial", 0.906), "DEAL_AMOUNT_VOL": ("partial", 0.924), "ESI": ("todo", 0.797),  # 全量 (抽样 0.837), 低于 0.80 不收录
    # 开盘集合竞价 (快照虚拟价); 2026-11-23 起最后一分钟 / 半分钟 / 隔夜按交易所分截止时点 (A 组发现), 数值为 10 个真值月各 1 天中位
    "STAGE_TWO_CLOSE": ("ok", 1.0), "STAGE_ONE_RET": ("ok", 1.0), "STAGE_TWO_RET": ("partial", 0.927), "LAST_MINUTE_RET": ("partial", 0.912),
    "LAST_HALF_MINUTE_RET": ("partial", 0.883), "JUMP_RET": ("partial", 0.803), "OVERNIGHT_RET": ("ok", 0.976),  # JUMP_RET 为全量值 (抽样 0.794)
    # A 组 (SPEC §13.11, exploration/crack_A.py; 数值 = 10 个真值月各 1 天中位, 行为情绪为第一层段表单日; 全量核对后更新)
    "STAGE_TWO_LEAVE_RATIO": ("ok", 0.985), "VOLUME_RATIO_AUCTION": ("ok", 0.958), "BEHAVIOR_SENTIMENT": ("ok", 0.996),
    "LAST_QUARTER_MINUTE_RET": ("partial", 0.869), "STAGE_TWO_LAST_UP": ("partial", 0.837), "STAGE_ONE_COMMISSION": ("partial", 0.827),
    "STAGE_TWO_COMMISSION": ("partial", 0.817),
    # 涨跌停 0/1 标记: 值为全量逐值命中率
    "STAGE_ONE_UP_LIMIT": ("ok", 0.999), "STAGE_ONE_DOWN_LIMIT": ("ok", 0.999), "UP_LIMIT": ("ok", 0.999), "DOWN_LIMIT": ("ok", 1.0),
}
# 与上表某列截面排序 (几乎) 相同 / 相反的列: 不单独出值, 记别名 (列 → (来源列, 符号))
ALIAS = {"AUCTION_CANCEL_RATIO": ("W_OR_OP1", 1), "SPREAD_DATE": ("OIR", 1), "MCI_IMB": ("OIR", -1),
         "SELL_ACTIVE_RATE": ("BUY_ACTIVE_RATE", -1)}      # 真值逐值 = 1 − BUY_ACTIVE_RATE


def _x(idx: pd.Index) -> pd.Index:
    s = pd.Series(idx.astype(str))
    return pd.Index(s.str[:6] + s.str[-2:].map({"SZ": ".XSHE", "SH": ".XSHG"}))


def _read(key: str, date: str) -> pd.DataFrame:
    p = out_path(key, date)
    return pd.read_parquet(p) if p.exists() else pd.DataFrame()


def _rq_daily(date: str) -> pd.DataFrame:
    import duckdb

    from data.pipeline.sources.ugreen.l2_cagg.build import PROJECT_ROOT

    f = PROJECT_ROOT / ".data/raw/ricequant/cn_cs_quote_1d" / f"{date[:4]}.parquet"
    q = duckdb.sql(f"SELECT secu_code, prev_close, limit_up, limit_down FROM '{f}' WHERE date = '{date[:4]}-{date[4:6]}-{date[6:]}'").df()
    q["symbol"] = q.secu_code.str.replace(".SZ", ".XSHE", regex=False).str.replace(".SH", ".XSHG", regex=False)
    return q.set_index("symbol")[["prev_close", "limit_up", "limit_down"]]


def _rq_vol5(date: str) -> pd.Series:
    """过去 5 个交易日 (不含当日; 交易日 = 米筐日线出现过的日期) 的平均日成交量 (股), 停牌日不计。"""
    import duckdb

    from data.pipeline.sources.ugreen.l2_cagg.build import PROJECT_ROOT

    fs = [f for y in (int(date[:4]) - 1, int(date[:4])) if (f := PROJECT_ROOT / ".data/raw/ricequant/cn_cs_quote_1d" / f"{y}.parquet").exists()]
    d = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    q = duckdb.sql(f"""WITH t AS (SELECT DISTINCT date FROM read_parquet({[str(f) for f in fs]}) WHERE date < '{d}' ORDER BY date DESC LIMIT 5)
        SELECT secu_code, avg(volume) v FROM read_parquet({[str(f) for f in fs]}) WHERE date IN (SELECT date FROM t) AND volume > 0 GROUP BY 1""").df()
    q["symbol"] = q.secu_code.str.replace(".SZ", ".XSHE", regex=False).str.replace(".SH", ".XSHG", regex=False)
    return q.set_index("symbol").v


def _flow(date: str) -> pd.DataFrame:
    fd, os_, fm, tp = _read("flow_day", date), _read("ord_size", date), _read("flow_min", date), _read("trd_pair", date)
    tb = _read("trd_big", date)   # 第一层第 3 版新表; 旧天为空
    if fd.empty:
        return pd.DataFrame()
    fd = fd.set_index("wind")
    o = pd.DataFrame(index=fd.index)
    g = lambda c: fd[c] if c in fd.columns else pd.Series(np.nan, index=fd.index)  # noqa: E731
    with np.errstate(all="ignore"):
        # ---- 竞价阶段: 委托量 (委托金额分档表按时段汇总, 含市价) / 撤单量 (分钟流量表 09:15~09:19) ----
        q = os_.groupby(["wind", "seg", "side"]).q.sum().unstack(["seg", "side"])
        qs = lambda seg, sd: q[(seg, sd)].reindex(fd.index) if (seg, sd) in q.columns else pd.Series(np.nan, index=fd.index)  # noqa: E731
        v1 = g("v_open1s").fillna(0)
        for ph in ("OP1", "OP2"):
            b, s = qs(ph, "B"), qs(ph, "S")
            o[f"T_OR_{ph}"] = 2e4 * v1 / (b.fillna(0) + s.fillna(0))
            o[f"BUY_T_OR_{ph}"], o[f"SELL_T_OR_{ph}"] = 1e4 * v1 / b, 1e4 * v1 / s
        b, s, vca = qs("CP", "B"), qs("CP", "S"), g("v_ca").fillna(0)
        o["T_OR_CP"], o["BUY_T_OR_CP"], o["SELL_T_OR_CP"] = 2 * vca / (b.fillna(0) + s.fillna(0)), vca / b, vca / s
        c1 = fm[(fm.k >= -15) & (fm.k <= -11)].groupby(["wind", "side"]).q_cxl.sum().unstack("side").reindex(fd.index)
        cb, cs_ = c1.get("B", pd.Series(np.nan, index=fd.index)).fillna(0), c1.get("S", pd.Series(np.nan, index=fd.index)).fillna(0)
        b1, s1 = qs("OP1", "B"), qs("OP1", "S")
        o["W_OR_OP1"] = 1e4 * (cb + cs_) / (b1.fillna(0) + s1.fillna(0))
        o["BUY_W_OR_OP1"], o["SELL_W_OR_OP1"] = 1e4 * cb / b1, 1e4 * cs_ / s1
        # ---- 市价 / 限价 (只有深市有委托类型) ----
        mb, ms_ = g("q_mkt_B"), g("q_mkt_S")
        ab, as_ = g("q_add_B"), g("q_add_S")
        m, lb, ls = mb.fillna(0) + ms_.fillna(0), ab - mb.fillna(0), as_ - ms_.fillna(0)
        sz = fd.index.str.endswith(".SZ")
        mk = pd.DataFrame({"MARKET_OR": m / (ab + as_), "MARKET_LIMIT_OR": m / (lb + ls), "MARKET_BUY_MARKET_OR": mb / m,
                           "MARKET_B_LIMIT_B_OR": mb / lb, "MARKET_S_LIMIT_S_OR": ms_ / ls, "MARKET_B_LIMIT_S_OR": mb / ls, "MARKET_S_LIMIT_B_OR": ms_ / lb}) * 1e8
        mk["MARKET_BUY_MARKET_OR"] /= 1e8
        o = o.join(mk.where(pd.Series(sz, index=fd.index), np.nan, axis=0))
        o["LIMIT_BUY_LIMIT_OR"] = lb / (lb + ls)
        v = g("v")
        o["TRADE_CBUY_RATIO"], o["TRADE_CSELL_RATIO"] = g("q_cxl_B") / v, g("q_cxl_S") / v
        o["TRADE_CRATIO"] = g("q_cxl_B").add(g("q_cxl_S"), fill_value=0) / v   # 两侧都缺 (沪市 2021-07-23 前无委托流) 记缺失
        # ---- 委托金额分档占比 (全天新增委托, 有价格的) ----
        a = os_[os_.b >= 0].assign(cls=lambda x: x.b.map({b_: c for c, bs in CLS.items() for b_ in bs})).groupby(["wind", "cls"]).a.sum().unstack("cls").reindex(fd.index)
        tot = a.sum(1, min_count=1)
        for c, nm in (("S", "S_ORDER_RATIO"), ("M", "M_ORDER_RATIO"), ("L", "L_ORDER_RATIO"), ("X", "XLS_ORDER_RATIO")):
            o[nm] = a.get(c, pd.Series(0.0, index=fd.index)).fillna(0) / tot
        # ---- 委托孤岛 ----
        for sd, sign in (("B", 1), ("S", -1)):
            n, s1_, s2 = g(f"isl_n_{sd}_day"), g(f"isl_s1_{sd}_day"), g(f"isl_s2_{sd}_day")
            o[f"ORDER_ISLAND_{'BUY' if sd == 'B' else 'SELL'}_MU"] = sign * s1_ / n
            o[f"ORDER_ISLAND_{'BUY' if sd == 'B' else 'SELL'}_SD"] = np.sqrt((s2 - s1_ ** 2 / n) / (n - 1))
        # ---- 主动成交按主动方委托档 (成交双方分档表) ----
        tk = tp.assign(cb=np.where(tp.tk == 1, tp.bb, tp.sb))
        tk = tk.assign(cls=tk.cb.map({b_: c for c, bs in CLS.items() for b_ in bs}))
        cont = tk.seg.isin(["AM1", "AM2", "AM3", "PM1", "PM2", "PM3"])
        ag = tk[cont].groupby(["wind", "cls", "tk"]).a.sum().unstack(["cls", "tk"])
        t_ = lambda c, s_: ag[(c, s_)].reindex(fd.index) if (c, s_) in ag.columns else pd.Series(np.nan, index=fd.index)  # noqa: E731
        net = lambda bb, ss: (bb - ss) / (bb + ss)  # noqa: E731
        for c in "SMLX":
            o[f"{c}_ACT"] = net(t_(c, 1), t_(c, -1))
        o["ACT"] = net(sum(t_(c, 1).fillna(0) for c in "MLX"), sum(t_(c, -1).fillna(0) for c in "MLX"))
        # ---- 开盘半小时 / 盘中 主动净买 (分钟流量表) ----
        fmm = fm.set_index("wind")
        def win(k0, k1):
            x = fm[(fm.k >= k0) & (fm.k < k1)].groupby(["wind", "side"]).a_tk.sum().unstack("side").reindex(fd.index)
            return x.get("B", pd.Series(np.nan, index=fd.index)), x.get("S", pd.Series(np.nan, index=fd.index))
        del fmm
        b30, s30 = win(0, 30)
        o["NET_ACTIVE_INT_OPEN"] = o["INTENT_RATIO_OPEN"] = o["INTENT_INT_OPEN"] = (b30 - s30) / (b30.fillna(0) + s30.fillna(0))
        b29, s29 = win(0, 29)
        o["ACTIVE_NET_BUY_INT_OPEN"] = (b29 - s29) / (b29.fillna(0) + s29.fillna(0))
        bi, si = win(30, 206)
        o["ACTIVE_NET_BUY_INT_INTRA"] = (bi - si) / (bi.fillna(0) + si.fillna(0))
        # ---- 委托成交额分布 ----
        o["BUY_NUMBER"], o["SELL_NUMBER"] = g("n_oall_B"), g("n_oall_S")
        o["SELL_PLUS_BUY"] = o["BUY_NUMBER"] + o["SELL_NUMBER"]
        o["WEIGHTED_PRICE"] = g("amt") / v
        o["BUY_CONCENTRATE"], o["SELL_CONCENTRATE"] = g("top500_B") / g("s1_B"), g("top500_S") / g("s1_S")
        o["ORDER_CONCENTRATE"] = (g("top500_B") + g("top500_S")) / (g("s1_B") + g("s1_S"))
        o["APT_EIGHTY"] = g("apt80_all")
        o["BUYSELL_SHEET"] = g("n_oS") - g("n_oB")                     # 近似: 不归一化最好 (0.90; ÷√和 0.886)
        o["NET_BUY_RATIO_L"] = g("w2_B") / g("s1_B") - g("w2_S") / g("s1_S")
        o["BUY_RATIO_L"], o["SELL_RATIO_L"] = g("top500_B") / g("s1_B"), g("top500_S") / g("s1_S")
        o["ORDER_RATIO_L"] = (o["BUY_RATIO_L"] + o["SELL_RATIO_L"]) / 2
        # ---- B 组 (SPEC §13.10, exploration/crack_B.py) ----
        # 主动买入率 = 逐分钟 主动买量 ÷ (主动买 + 主动卖) 的分钟均值 (不是全天加总后相除)
        act = fm[fm.n_tk.notna()].pivot_table(index=["wind", "k"], columns="side", values="q_tk", aggfunc="sum").fillna(0)
        if "B" in act.columns and "S" in act.columns:
            r = (act["B"] / (act["B"] + act["S"])).rename("r").reset_index()
            mm = lambda k0, k1: r[(r.k >= k0) & (r.k <= k1)].groupby("wind").r.mean().reindex(fd.index)  # noqa: E731
            o["BUY_ACTIVE_RATE"] = mm(0, 239)                         # [09:30, 15:00]; SELL_ACTIVE_RATE = 1 − 本列 (见 ALIAS)
            o["ACTIVE_BUY_RATIO_INTRA"] = mm(30, 205)                 # [10:00, 14:26)
        e = fm[(fm.k >= 0) & (fm.k <= 59)].groupby(["wind", "side"])[["n_add", "q_add"]].sum().unstack("side").reindex(fd.index)
        if ("q_add", "B") in e.columns and ("q_add", "S") in e.columns:
            o["EARLY_BUY_SELL_RATIO"] = np.log((e[("q_add", "B")] / e[("n_add", "B")]) / (e[("q_add", "S")] / e[("n_add", "S")]))
        o["SELL_SUB_BUY"] = g("n_oall_S") - g("n_oall_B")
        aa = fm.assign(a=fm.a_tk.fillna(0))
        o["RL_OBC_ORDER_RATIO"] = (-aa[(aa.k >= -15) & (aa.k <= 29)].groupby("wind").a.sum().reindex(fd.index)
                                   / aa[(aa.k >= 0) & (aa.k <= 236)].groupby("wind").a.sum().reindex(fd.index))   # 排序口径
        o["TOX"] = 1 / fm.groupby("wind").n_add.sum().reindex(fd.index)   # 近似: 代理量 1 ÷ 全天新增委托笔数, 不是公式
        o["BUY_RATIO_L_TRANS_O"] = fm[(fm.k >= 0) & (fm.k <= 29)].groupby("wind").n_tk.sum().reindex(fd.index)   # 09:30~10:00 成交笔数 (排序口径)
        if "osgn_p1" in fd.columns:   # 第一层第 3 版
            m = g("osgn_ss") / g("osgn_n")
            o["LMS"] = sum((g(f"osgn_p{k}") / g(f"osgn_c{k}") - m ** 2) / (1 - m ** 2) for k in range(1, 11)) / 10
            # 孤立 = 与前后相邻主动委托都不在同一毫秒, 第 5 版起再要求该主动委托只成交 1 笔 (0.946 → 0.979); 旧天退回只看时间孤立
            iso = ("aggr_iso1_B", "aggr_iso1_S") if "aggr_iso1_B" in fd.columns else ("aggr_iso_B", "aggr_iso_S")
            o["TRADE_IMB_ISOLATE"] = (g(iso[0]) - g(iso[1])) / (g(iso[0]) + g(iso[1]))
            o["TRADE_IMB_FOLLOW"] = (g("aggr_fol_B") - g("aggr_fol_S")) / (g("aggr_fol_B") + g("aggr_fol_S"))
        if not tb.empty:              # 大单: 委托全天成交额 ≥ 同方向均值 + 1σ
            def big(segs, cond):
                w = tb.seg.isin(segs)
                num = tb[w & cond(tb)].groupby("wind").a.sum()
                den = tb[w].groupby("wind").a.sum()
                return (num.reindex(den.index).fillna(0) / den).reindex(fd.index)
            afo = ["OP1", "OP2", "OP3", "AM1"]
            o["BIGBUY_BIGSELL_1P0"] = big(list(tb.seg.unique()), lambda x: x.bb & x.sb)
            o["BIGBUY_1P0_AFO"] = big(afo, lambda x: x.bb)
            o["BIG_B_BIG_S_1P0_AFO"] = big(afo, lambda x: x.bb & x.sb)
            o["BIG_B_BIG_S_1P0_BFC"] = big(["PM3"], lambda x: x.bb & x.sb)
            if "bl" in tb.columns:    # 第一层第 4 版: 名字每方两位 = 大 / 小 (B/S) + 短 / 长 (S/L), 依次买方、卖方; 分母 = 同时段全部成交额
                segs_all = list(tb.seg.unique())
                o["BB_SB_BS_LS"] = big(segs_all, lambda x: x.bb & ~x.bl & x.sb & x.sl)
                o["BB_SB_BS_SS"] = big(segs_all, lambda x: x.bb & ~x.bl & x.sb & ~x.sl)
                o["BB_SB_SS_LS"] = big(segs_all, lambda x: x.bb & ~x.bl & ~x.sb & x.sl)
                o["SB_SB_BS_LS_BFC"] = big(["PM3"], lambda x: ~x.bb & ~x.bl & x.sb & x.sl)
                o["SB_SB_SS_LS"] = big(segs_all, lambda x: ~x.bb & ~x.bl & ~x.sb & x.sl)
                o["SHORT_B_LONG_S_1P0"] = big(segs_all, lambda x: ~x.bl & x.sl)
        if "a_tk_bb" in fm.columns:   # 大单净流入: 按分钟大单成交额选前 30% 分钟, (上涨分钟额 − 下跌分钟额) ÷ 全天成交额
            sm = _read("snap_min", date)
            if not sm.empty:
                x = fm[(fm.k >= 0) & (fm.k <= 236)].groupby(["wind", "k"])[["a_tk", "a_tk_bb", "a_tk_sb"]].sum().reset_index()
                sm = sm[(sm.k >= 0) & (sm.k <= 236)][["symbol", "k", "o", "c"]].rename(columns={"symbol": "wind"})
                x = x.merge(sm.astype({"wind": str, "k": x.k.dtype}), on=["wind", "k"])
                x["top"] = (x.a_tk_bb + x.a_tk_sb).groupby(x.wind).rank(pct=True, ascending=False) <= 0.3
                x["s"] = np.sign(x.c.astype(float) / x.o.astype(float) - 1) * x.a_tk
                o["NET_INFLOW_L_RATIO_L"] = (x[x.top].groupby("wind").s.sum() / x.groupby("wind").a_tk.sum()).reindex(fd.index)
    o.index = _x(o.index)
    return o.replace([np.inf, -np.inf], np.nan)


def _snap(date: str, rq: pd.DataFrame) -> pd.DataFrame:
    sm, sa, sd = _read("snap_min", date), _read("snap_auc", date), _read("snap_day", date)
    if sm.empty:
        return pd.DataFrame()
    sm = sm[(sm.k >= 0) & (sm.k <= 236)]
    o = pd.DataFrame(index=pd.Index(sd.symbol.astype(str).unique()))
    with np.errstate(all="ignore"):
        g = sm.groupby("symbol", sort=False, observed=True)
        o["OIR"] = g.oir5.mean()
        o["PRESSURE"] = sm[sm.k >= 180].groupby("symbol", observed=True).oir5.mean()
        w = sm.n_snap.astype(float)
        spr_m = (sm.spr.astype(float) * w).groupby(sm.symbol, observed=True).sum() / w.groupby(sm.symbol, observed=True).sum()
        nsn, amt = w.groupby(sm.symbol, observed=True).sum(), sm.amt.astype(float).groupby(sm.symbol, observed=True).sum()
        o["PRSI"] = spr_m / (amt / nsn)
        o["CPQSI"] = spr_m / amt
        if "voi5" in sm.columns:
            o["VOI"] = g.voi5.sum() / nsn
        if "es" in sm.columns:
            o["ESI"] = (g.es.sum() / g.mpb_n.sum()) / (amt / nsn)
        o["DEAL_AMOUNT_VOL"] = g.amt.std()
        # ---- 开盘集合竞价虚拟价 ----
        a = sa[(sa.t_ms >= MS(9, 15)) & (sa.t_ms < MS(9, 30)) & (sa.ip > 0)].sort_values(["symbol", "t_ms"])
        ga = a.groupby("symbol", observed=True)

        def asof(T, lo=MS(9, 15)):
            return a[(a.t_ms <= T) & (a.t_ms >= lo)].groupby("symbol", observed=True).ip.last()
        o["STAGE_TWO_CLOSE"] = a[a.t_ms < MS(9, 25)].groupby("symbol", observed=True).ip.last()
        o["STAGE_ONE_RET"] = asof(MS(9, 20)) / a[a.t_ms < MS(9, 20)].groupby("symbol", observed=True).ip.first() - 1
        o["STAGE_TWO_RET"] = asof(MS(9, 24, 33)) / asof(MS(9, 20, 14)) - 1
        # A 组: 阶段二「最后一张」按交易所分 —— 深市 09:24:36、沪市 09:24:33 (含) 之前最后一张 (通联时钟比本地晚约 25 秒)
        sz = a.symbol.astype(str).str.endswith("SZ").to_numpy()

        def asof2(t_sz, t_sh, col="ip", x=None):
            x = a if x is None else x
            s_ = sz if x is a else x.symbol.astype(str).str.endswith("SZ").to_numpy()
            return x[x.t_ms <= np.where(s_, t_sz, t_sh)].groupby("symbol", observed=True)[col].last()
        END = (MS(9, 24, 36), MS(9, 24, 33))
        o["LAST_MINUTE_RET"] = asof2(*END) / asof2(END[0] - 60000, END[1] - 60000) - 1
        o["LAST_HALF_MINUTE_RET"] = asof2(*END) / asof2(END[0] - 30000, END[1] - 30000) - 1
        o["JUMP_RET"] = asof(MS(9, 24, 33)) / asof(MS(9, 24, 27)) - 1
        o["LAST_QUARTER_MINUTE_RET"] = asof2(*END) / asof2(MS(9, 24, 27), MS(9, 24, 20)) - 1
        o["STAGE_TWO_LEAVE_RATIO"] = asof2(*END, col="imb", x=a.assign(imb=(a.bv2.astype(float) - a.av2.astype(float)) / a.av1.astype(float)))
        vv = asof2(*END, col="av1").astype(float)
        s2 = a[(a.t_ms >= MS(9, 20)) & (a.t_ms <= np.where(sz, END[0], END[1]))].groupby("symbol", observed=True).ip
        e2, f2 = s2.last(), s2.first()
        o["STAGE_TWO_LAST_UP"] = ((e2 >= s2.max()) & (e2 > f2)).astype(float)   # 二值, 收于阶段二最高且高于阶段二首张

        def unm(t0, t1):   # 买方未成交量对数变化 − 卖方未成交量对数变化
            f = (a.groupby("symbol", observed=True)[["bv2", "av2"]].first() if t0 is None
                 else pd.DataFrame({c: asof2(*t0, col=c) for c in ("bv2", "av2")}))
            e_ = pd.DataFrame({c: asof2(*t1, col=c) for c in ("bv2", "av2")}).astype(float)
            f = f.reindex(e_.index).astype(float)
            return np.log1p(e_.bv2) - np.log1p(f.bv2) - np.log1p(e_.av2) + np.log1p(f.av2)
        o["STAGE_ONE_COMMISSION"] = unm(None, (MS(9, 20), MS(9, 20)))
        o["STAGE_TWO_COMMISSION"] = unm((MS(9, 20), MS(9, 20)), END)
        # 连续竞价主买 / 主卖 (第一层快照第 4 版段表): 最新价 ≥ 上一张卖一 的成交量 ÷ 最新价 ≤ 上一张买一 的成交量
        sg = _read("snap_seg", date)
        if not sg.empty:
            b_ = sg.groupby("symbol", observed=True)[["vol_b", "vol_s"]].sum()
            o["BEHAVIOR_SENTIMENT"] = b_.vol_b / b_.vol_s
        del ga
    o.index = _x(o.index)
    pre = rq["prev_close"].reindex(o.index)
    o["OVERNIGHT_RET"] = _x_series(asof2(*END)).reindex(o.index) / pre - 1
    o["VOLUME_RATIO_AUCTION"] = _x_series(vv).reindex(o.index) / _rq_vol5(date).reindex(o.index) * 240   # ÷ (过去 5 日均量 ÷ 240)
    lu, ld = rq["limit_up"].reindex(o.index), rq["limit_down"].reindex(o.index)
    a = a.assign(symbol=_x(pd.Index(a.symbol.astype(str))))
    def hit(t0, t1, up=True):
        x = a[(a.t_ms >= t0) & (a.t_ms <= t1)]
        ref = (lu if up else ld).reindex(x.symbol).to_numpy()
        h = (x.ip.to_numpy() >= ref - 1e-6) if up else (x.ip.to_numpy() <= ref + 1e-6)
        return pd.Series(h, index=x.symbol).groupby(level=0).max().reindex(o.index).astype(float)
    o["STAGE_ONE_UP_LIMIT"], o["STAGE_ONE_DOWN_LIMIT"] = hit(MS(9, 15), MS(9, 20)), hit(MS(9, 15), MS(9, 20), up=False)
    o["UP_LIMIT"], o["DOWN_LIMIT"] = hit(MS(9, 20), MS(9, 24, 30)), hit(MS(9, 20), MS(9, 24, 30), up=False)
    return o.replace([np.inf, -np.inf], np.nan)


def _x_series(s: pd.Series) -> pd.Series:
    s = s.copy()
    s.index = _x(s.index)
    return s


def compute(date: str) -> pd.DataFrame:
    rq = _rq_daily(date)
    f, s = _flow(date), _snap(date, rq)
    df = f.join(s, how="outer") if not f.empty else s
    return df.rename_axis("symbol").reset_index()


def build(date: str, overwrite: bool = False) -> Path | None:
    p = OUT_DIR / f"{date}.parquet"
    if p.exists() and not overwrite:
        return p
    df = compute(date)
    if df.empty:
        return None
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(p)
    return p
