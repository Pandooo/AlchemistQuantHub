"""通联 DER · B 组 (逐笔成交 / 逐笔委托类) 公式反推结果 (2026-11-23, 任务书 exploration/crack_briefs.md「B 组」)。

结果总表: rounds/r6/align/crack_B.csv (列 / 状态 / 秩相关中位数 / 最小 / 天数 / 中文口径 / 第一层所需字段 / 备注)。
验收: 与通联 DER 真值逐日截面秩相关中位数 ≥ 0.95 = ok; 0.80~0.95 = partial (近似); < 0.80 = todo (未破)。

两类写法:
1. **第一层现有字段即可算** —— 函数, 输入与 l2_cagg/der.py 的 _flow() 同构:
     fm = 第一层 cn_eq_stock_l2c_flow_min (wind k side n_add q_add n_cxl q_cxl n_tk q_tk a_tk)
     fd = 第一层 cn_eq_stock_l2c_flow_day (index = wind)
   分钟号 k: [09:30,09:31) → 0 … [14:56,14:57) → 236, 收盘竞价 237~239, ≥15:00 → 240, 开盘竞价 −15~−1 (见 l2_cagg/README)。
2. **需要第一层新增字段** —— SQL (DuckDB, 视图 t = 逐笔成交: sym ms seq q a sd(主动方 1 买 / −1 卖) boid soid;
   视图 o = 有成交的委托: sym side oid fa(该委托当日累计成交额)), 新增字段的定义写在 NEEDS, 由主会话接入 l2_cagg/flow.py。

★ 本组确认的通联口径 (对真值反推):
- 「主动买入率」类 = **逐分钟**主动买量 ÷ (主动买量 + 主动卖量), 再对分钟**取均值** (不是全天加总后相除; 这就是字典把它标成「分钟 K 线」层的原因)。
- 「大单 1P0」= 该委托**全天**累计成交额 ≥ **同方向** (买单 / 卖单分开) 全部有成交委托成交额的 均值 + 1.0 × 标准差;
  时段版 (AFO = 开盘竞价 + 09:30~10:00, BFC = 14:30~14:57) 仍用全天口径判大单, 只按成交时刻筛成交 (在时段内重算均值 / 标准差反而只有 0.6)。
- 「孤立 / 跟随成交」按**主动委托**计数 (同一主动委托的多笔成交合并为一个, 时刻 = 首笔成交): 孤立 = 与前后相邻主动委托都不在同一毫秒; 跟随 = 与前或后一个主动委托在同一秒。
- 「早盘买卖比」= [09:30, 10:30) 内 买方新增委托平均单笔量 ÷ 卖方新增委托平均单笔量, 取对数 (逐值相等)。
- 真值内部恒等: SELL_SUB_BUY = SELL_NUMBER − BUY_NUMBER (逐值); NET_BUY_CONCENTRATE = BUY_CONCENTRATE − SELL_CONCENTRATE (误差 1e-8);
  SELL_ACTIVE_RATE = 1 − BUY_ACTIVE_RATE (逐值); NET_BUY_RATIO_L ≈ BUY_RATIO_L − SELL_RATIO_L (0.986)。
"""
from __future__ import annotations

import numpy as np
import pandas as pd


# ---------------------------------------------------------------- 第一层现有字段
def _act_pivot(fm: pd.DataFrame, k0: int, k1: int) -> pd.DataFrame:
    x = fm[fm.n_tk.notna() & (fm.k >= k0) & (fm.k <= k1)]
    return x.pivot_table(index=["wind", "k"], columns="side", values="q_tk", aggfunc="sum").fillna(0)


def minute_active_buy_share(fm: pd.DataFrame, k0: int, k1: int) -> pd.Series:
    """逐分钟 主动买量 / (主动买 + 主动卖), 对 [k0, k1] 分钟取均值 (无成交分钟不计)。"""
    y = _act_pivot(fm, k0, k1)
    return (y["B"] / (y["B"] + y["S"])).groupby("wind").mean()


def buy_active_rate(fm, fd=None):            # [09:30, 15:00]
    return minute_active_buy_share(fm, 0, 239)


def sell_active_rate(fm, fd=None):
    return 1 - minute_active_buy_share(fm, 0, 239)


def active_buy_ratio_intra(fm, fd=None):     # [10:00, 14:26)
    return minute_active_buy_share(fm, 30, 205)


def early_buy_sell_ratio(fm, fd=None):
    """[09:30, 10:30) 买方新增委托平均单笔量 ÷ 卖方, 取对数 (逐值相等)。"""
    g = fm[(fm.k >= 0) & (fm.k <= 59)].groupby(["wind", "side"])[["n_add", "q_add"]].sum().unstack("side")
    return np.log((g[("q_add", "B")] / g[("n_add", "B")]) / (g[("q_add", "S")] / g[("n_add", "S")]))


def sell_sub_buy(fm, fd):
    """= SELL_NUMBER − BUY_NUMBER (有成交的不同委托数, 含竞价成交)。"""
    return fd.n_oall_S - fd.n_oall_B


def rl_obc_order_ratio(fm, fd=None):
    """−(开盘竞价 + 09:30~10:00 成交额) ÷ 连续竞价成交额。只到排序口径 (秩 0.959); 真值 ≈ 0.8 − 1.8 × 该占比, 精确变换未破。"""
    a = fm.assign(a=fm.a_tk.fillna(0))
    o = a[(a.k >= -15) & (a.k <= 29)].groupby("wind").a.sum()
    t = a[(a.k >= 0) & (a.k <= 236)].groupby("wind").a.sum()
    return -o / t


def buysell_sheet(fm, fd):
    """近似 (0.90): 连续竞价有成交的 卖单数 − 买单数 (不归一化最好; 真值量级 1e-4~1e-2, 分母未破)。"""
    return fd.n_oS - fd.n_oB


def buy_ratio_l(fm, fd):
    """近似 (0.85~0.87): 前 500 大买单成交额占比 (= 现 BUY_CONCENTRATE 口径)。真值约 8% 股票为空 (成交额 < 1000 万几乎全空, 科创板多空)。"""
    return fd.top500_B / fd.s1_B


def sell_ratio_l(fm, fd):
    return fd.top500_S / fd.s1_S


def net_buy_ratio_l(fm, fd):
    """近似 (0.81 前 500; 前 1000 为 0.86, 需第一层加 top1000)。"""
    return fd.top500_B / fd.s1_B - fd.top500_S / fd.s1_S


def order_ratio_l(fm, fd):
    """近似 (0.85): 买卖两侧前 500 大占比的平均。"""
    return (fd.top500_B / fd.s1_B + fd.top500_S / fd.s1_S) / 2


def net_buy_concentrate(fm, fd):
    """真值恒等 = BUY_CONCENTRATE − SELL_CONCENTRATE; 但本地两侧集中度只是排序对上 (0.97), 数值不对, 相减后只剩 0.76。"""
    return fd.top500_B / fd.s1_B - fd.top500_S / fd.s1_S


def lms_lag1_from_islands(fm, fd):
    """LMS 的第一层可算近似 (0.917, 14 天): 由委托孤岛游程数换算的方向序列一阶自相关 (去均值)。正式口径见 SQL_LMS (1~10 阶均值, 0.98)。"""
    nb, ns = fd.isl_s1_B_day, fd.isl_s1_S_day
    n, r = nb + ns, fd.isl_n_B_day + fd.isl_n_S_day
    m = (nb - ns) / n
    return ((1 - 2 * (r - 1) / (n - 1)) - m ** 2) / (1 - m ** 2)


# ---------------------------------------------------------------- 需第一层新增字段 (SQL)
# 大单旗标: 同方向全天 1σ
SQL_BIG_FLAG = """CREATE TEMP TABLE ob AS
    SELECT o.sym, o.side, o.oid, coalesce(o.fa >= s.mu + s.sd, false) big
    FROM o JOIN (SELECT sym, side, avg(fa) mu, stddev_samp(fa) sd FROM o GROUP BY 1, 2) s ON o.sym = s.sym AND o.side = s.side"""

# 每标的 × 时段 × 主动方 × 买方大 × 卖方大 的成交额 (第一层新表 trd_big 的建议形态; 时段与 trd_pair 相同的粗时段)
SQL_TRD_BIG = """SELECT t.sym, {seg} seg, t.sd tk, b.big bb, s.big sb, sum(t.a) a, sum(t.q) q, count(*) n
    FROM t JOIN (SELECT sym, oid, big FROM ob WHERE side = 1) b ON t.sym = b.sym AND t.boid = b.oid
           JOIN (SELECT sym, oid, big FROM ob WHERE side = -1) s ON t.sym = s.sym AND t.soid = s.oid GROUP BY ALL"""


def _big_share(tb: pd.DataFrame, segs: list[str], cond) -> pd.Series:
    """tb = SQL_TRD_BIG 结果; segs = 粗时段; cond(tb) → 分子行掩码。"""
    w = tb.seg.isin(segs)
    return tb[w & cond(tb)].groupby("sym").a.sum().reindex(tb[w].sym.unique()).fillna(0) / tb[w].groupby("sym").a.sum()


ALL_SEGS = ["OP1", "OP2", "OP3", "AM1", "AM2", "AM3", "PM1", "PM2", "PM3", "CP", "AFT"]


def bigbuy_bigsell_1p0(tb):        # 全天 (含竞价) 双方都是大单的成交额占比 — 0.998
    return _big_share(tb, ALL_SEGS, lambda x: x.bb & x.sb)


def big_b_big_s_1p0_afo(tb):       # 开盘竞价 + 09:30~10:00 — 0.997
    return _big_share(tb, ["OP1", "OP2", "OP3", "AM1"], lambda x: x.bb & x.sb)


def bigbuy_1p0_afo(tb):            # 开盘竞价 + 09:30~10:00 买方是大单的成交额占比 — 0.998
    return _big_share(tb, ["OP1", "OP2", "OP3", "AM1"], lambda x: x.bb)


def big_b_big_s_1p0_bfc(tb):       # 14:30~14:57 (不含收盘竞价) — 0.991
    return _big_share(tb, ["PM3"], lambda x: x.bb & x.sb)


# 主动委托序列 (连续竞价): 同一主动委托的成交合并, 按首笔成交 (时刻, 成交序号) 排序
SQL_AGGR_SEQ = """WITH x AS (SELECT sym, sd, CASE WHEN sd = 1 THEN boid ELSE soid END aoid, min(ms) ms, min(seq) seq FROM t
                           WHERE ms >= 34200000 AND ms < 53820000 GROUP BY 1, 2, 3),
     y AS (SELECT *, ms - lag(ms) OVER w gap, lead(ms) OVER w - ms ngap, ms // 1000 sec, lag(ms // 1000) OVER w psec, lead(ms // 1000) OVER w nsec
           FROM x WINDOW w AS (PARTITION BY sym ORDER BY ms, seq))
SELECT sym,
       count(CASE WHEN gap > 0 AND ngap > 0 AND sd = 1 THEN 1 END) iso_b, count(CASE WHEN gap > 0 AND ngap > 0 AND sd = -1 THEN 1 END) iso_s,
       count(CASE WHEN (sec = psec OR sec = nsec) AND sd = 1 THEN 1 END) fol_b, count(CASE WHEN (sec = psec OR sec = nsec) AND sd = -1 THEN 1 END) fol_s
FROM y GROUP BY 1"""


def trade_imb_isolate(sq):         # 0.946 (6 天最小 0.944)
    return (sq.iso_b - sq.iso_s) / (sq.iso_b + sq.iso_s)


def trade_imb_follow(sq):          # 0.952 (2022 年后 0.956~0.970, 2020~2021 0.84~0.91)
    return (sq.fol_b - sq.fol_s) / (sq.fol_b + sq.fol_s)


# 新增委托方向序列 (全天新增委托, 按 (委托时刻, 委托号) 排序, 买 +1 / 卖 −1) 的 1~10 阶自相关 (去均值) 的均值
SQL_LMS = """WITH x AS (SELECT sym, ms, oid, CASE WHEN side = 'B' THEN 1 ELSE -1 END s FROM orders_new),
     z AS (SELECT *, {lags} FROM x WINDOW w AS (PARTITION BY sym ORDER BY ms, oid))
SELECT sym, count(*) n, sum(s) ss, {prods} FROM z GROUP BY 1"""     # lags = lag(s, k) OVER w lk; prods = sum(s * lk) pk, count(lk) ck, k = 1..10


def lms(sq):
    m = sq.ss / sq.n
    return sum(((sq[f"p{k}"] / sq[f"c{k}"]) - m ** 2) / (1 - m ** 2) for k in range(1, 11)) / 10


def tox_proxy(fm, fd=None):
    """近似 (0.92) — 代理量, 不是公式: 1 ÷ 全天新增委托笔数。字面「毒性」VPIN (50 桶) 只有 0.69~0.70。"""
    return 1 / fm.groupby("wind").n_add.sum()


# 分钟级大单成交额 (股票 × 分钟; 大单旗标同 SQL_BIG_FLAG), 分钟号同 flow_min
SQL_MIN_BIG = """SELECT t.sym, {kmin} k, sum(t.a) a, sum(CASE WHEN b.big THEN t.a ELSE 0 END) bb, sum(CASE WHEN s.big THEN t.a ELSE 0 END) sb
    FROM t JOIN (SELECT sym, oid, big FROM ob WHERE side = 1) b ON t.sym = b.sym AND t.boid = b.oid
           JOIN (SELECT sym, oid, big FROM ob WHERE side = -1) s ON t.sym = s.sym AND t.soid = s.oid GROUP BY 1, 2"""


def net_inflow_l_ratio_l(mb: pd.DataFrame, r: pd.DataFrame) -> pd.Series:
    """近似 (0.868): mb = SQL_MIN_BIG (连续竞价分钟 0~236); r = 分钟单根收益 (snap_min c/o − 1, 列 sym k r)。
    按 大单成交额 (bb + sb) 选当日前 30% 的分钟, (上涨分钟成交额 − 下跌分钟成交额) ÷ 全天成交额。"""
    x = mb[(mb.k >= 0) & (mb.k <= 236)].merge(r, on=["sym", "k"])
    x["score"] = x.bb + x.sb
    x["top"] = x.groupby("sym")["score"].rank(pct=True, ascending=False) <= 0.3
    x["s"] = np.sign(x.r) * x.a
    return x[x.top].groupby("sym").s.sum() / x.groupby("sym").a.sum()


NEEDS = {
    "trd_big": "成交按 (粗时段, 主动方, 买方是否大单, 卖方是否大单) 汇总的成交额 / 量 / 笔数; 大单 = 委托全天成交额 ≥ 同方向 均值 + 1σ (SQL_BIG_FLAG / SQL_TRD_BIG)。"
               "来源列: 逐笔成交 (时刻 / 量 / 价 / 买卖委托号 / 主动方) + 由此聚合的委托全天成交额。服务 BIGBUY_BIGSELL_1P0 / BIGBUY_1P0_AFO / BIG_B_BIG_S_1P0_AFO / _BFC。",
    "flow_day.aggr_iso / aggr_fol": "主动委托序列 (SQL_AGGR_SEQ) 的 孤立 / 跟随 主动委托 买卖数 (4 列)。服务 TRADE_IMB_ISOLATE / TRADE_IMB_FOLLOW。",
    "flow_day.osgn_p1..p10 / c1..c10 / n / ss": "全天新增委托方向序列 1~10 阶滞后积和与对数 (SQL_LMS)。服务 LMS。来源列: 逐笔委托 (时刻 / 委托号 / 方向, 剔除沪市 D 撤单行与量为 0 的终止行)。",
    "flow_day.top1000_B / top1000_S": "可选: 前 1000 大委托成交额之和, NET_BUY_RATIO_L 由 0.81 提到 0.86 (仍是近似)。",
    "min_big": "可选: 分钟级大单成交额 (SQL_MIN_BIG, 股票 × 分钟 × {成交额, 买方大单额, 卖方大单额}), 服务 NET_INFLOW_L_RATIO_L (近似 0.868)。",
}

# 列 → (状态, 秩相关中位数, 实现)
FORMULAS = {
    "BUY_ACTIVE_RATE": ("ok", 0.998, buy_active_rate),
    "SELL_ACTIVE_RATE": ("ok", 0.998, sell_active_rate),
    "ACTIVE_BUY_RATIO_INTRA": ("ok", 0.998, active_buy_ratio_intra),
    "EARLY_BUY_SELL_RATIO": ("ok", 1.000, early_buy_sell_ratio),
    "SELL_SUB_BUY": ("ok", 0.9997, sell_sub_buy),
    "BIGBUY_BIGSELL_1P0": ("ok", 0.998, bigbuy_bigsell_1p0),
    "BIGBUY_1P0_AFO": ("ok", 0.997, bigbuy_1p0_afo),
    "BIG_B_BIG_S_1P0_AFO": ("ok", 0.997, big_b_big_s_1p0_afo),
    "BIG_B_BIG_S_1P0_BFC": ("ok", 0.991, big_b_big_s_1p0_bfc),
    "RL_OBC_ORDER_RATIO": ("ok", 0.959, rl_obc_order_ratio),
    "TRADE_IMB_FOLLOW": ("ok", 0.952, trade_imb_follow),
    "TRADE_IMB_ISOLATE": ("partial", 0.946, trade_imb_isolate),
    "LMS": ("ok", 0.984, lms),
    "BUYSELL_SHEET": ("partial", 0.902, buysell_sheet),
    "BUY_RATIO_L": ("partial", 0.869, buy_ratio_l),
    "SELL_RATIO_L": ("partial", 0.856, sell_ratio_l),
    "NET_BUY_RATIO_L": ("partial", 0.812, net_buy_ratio_l),        # 前 1000 版 0.864 (需 top1000)
    "ORDER_RATIO_L": ("partial", 0.845, order_ratio_l),
    "NET_INFLOW_L_RATIO_L": ("partial", 0.868, net_inflow_l_ratio_l),
    "BB_SB_BS_SS": ("partial", 0.824, bigbuy_bigsell_1p0),         # 与 BIGBUY_BIGSELL_1P0 同构, 名字里「短 / 长」维度未破
    "TOX": ("partial", 0.920, tox_proxy),                          # 代理量, 是否接受由主会话定
    "NET_BUY_CONCENTRATE": ("todo", 0.764, net_buy_concentrate),
}


# ================================================================ 第二轮 (2026-11-23, 主会话转发的 11 列 + C 组转来 2 列)
# ★ 「长 / 短」= 委托的**成交跨度** (该委托末笔成交时刻 − 首笔成交时刻, 全天, 含竞价成交) ≥ **同方向**全部有成交委托跨度的 均值 + 1 倍样本标准差;
#   名字里每方两个字母: 第一个 B / S = 大 / 小 (大单同 SQL_BIG_FLAG), 第二个 S / L = 短 / 长; 依次是 买方两位、卖方两位。
#   (「挂单时长」= 委托时刻起算的三种定义都判负, 最高 0.51; 改用成交跨度后 6 列 0.978~0.989, 6 个抽样日)
SQL_BIG_LONG_FLAG = """CREATE TEMP TABLE ob AS
    WITH x AS (SELECT sym, side, oid, fa, t1 - t0 sp FROM o)            -- o: 有成交的委托, fa 全天成交额, t0 / t1 首 / 末笔成交时刻 (毫秒)
    SELECT x.sym, x.side, x.oid,
           coalesce(x.fa >= s.mu + s.sd, false) big, coalesce(x.sp >= s.m + s.sg, false) lng
    FROM x JOIN (SELECT sym, side, avg(fa) mu, stddev_samp(fa) sd, avg(sp) m, stddev_samp(sp) sg FROM x GROUP BY 1, 2) s USING (sym, side)"""

# 大单分档表第 4 版建议形态: 第 3 版 (粗时段, 主动方, 买方大, 卖方大) 再加 买方长 bl / 卖方长 sl 两个键
SQL_TRD_BIG_V4 = """SELECT t.sym, {seg} seg, t.sd tk, b.big bb, s.big sb, b.lng bl, s.lng sl, count(*) n, sum(t.q) q, sum(t.a) a
    FROM t JOIN (SELECT * FROM ob WHERE side = 1) b ON t.sym = b.sym AND t.boid = b.oid
           JOIN (SELECT * FROM ob WHERE side = -1) s ON t.sym = s.sym AND t.soid = s.oid GROUP BY ALL"""


def _ls_share(tb: pd.DataFrame, segs: list[str], bb, bl, sb, sl) -> pd.Series:
    """tb = SQL_TRD_BIG_V4 结果; bb/bl/sb/sl ∈ {True, False, None (不限)}; 成交额 ÷ 同时段全部成交额。"""
    w = tb.seg.isin(segs)
    m = w.copy()
    for col, v in (("bb", bb), ("bl", bl), ("sb", sb), ("sl", sl)):
        if v is not None:
            m &= tb[col] == v
    den = tb[w].groupby("sym").a.sum()
    return tb[m].groupby("sym").a.sum().reindex(den.index).fillna(0) / den


def bb_sb_bs_ls(tb):        # 买方大且短, 卖方大且长 — 0.989
    return _ls_share(tb, ALL_SEGS, True, False, True, True)


def bb_sb_bs_ss(tb):        # 买方大且短, 卖方大且短 — 0.986 (第一轮记为 BIGBUY_BIGSELL_1P0 的近似别名 0.824, 有第 4 版字段后可升为正式列)
    return _ls_share(tb, ALL_SEGS, True, False, True, False)


def bb_sb_ss_ls(tb):        # 买方大且短, 卖方小且长 — 0.978
    return _ls_share(tb, ALL_SEGS, True, False, False, True)


def sb_sb_bs_ls_bfc(tb):    # 14:30~14:57: 买方小且短, 卖方大且长 — 0.989
    return _ls_share(tb, ["PM3"], False, False, True, True)


def sb_sb_ss_ls(tb):        # 买方小且短, 卖方小且长 — 0.985
    return _ls_share(tb, ALL_SEGS, False, False, False, True)


def short_b_long_s_1p0(tb):  # 买方短, 卖方长 (不限大小) — 0.987
    return _ls_share(tb, ALL_SEGS, None, False, None, True)


def buy_ratio_l_trans_o(fm, fd=None):
    """09:30~10:00 的成交笔数 (排序口径 0.988; 真值 ≈ 笔数 × 0.0025, 缩放还有约 15% 的个股差异未解释)。第一层现有字段即可。"""
    return fm[(fm.k >= 0) & (fm.k <= 29)].groupby("wind").n_tk.sum()


NEEDS_R2 = {
    "trd_big 第 4 版 (bl / sl 两键)": "大单分档表加 买方长 / 卖方长 两个分组键 (SQL_BIG_LONG_FLAG / SQL_TRD_BIG_V4); 长 = 委托成交跨度 (末笔 − 首笔成交毫秒, 全天) ≥ 同方向均值 + 1σ。"
                                      "来源列: 逐笔成交 时刻 / 量 / 价 / 买卖委托号 / 主动方; 现 flow.py 成交双方分档那步的 fb / fs 委托汇总再加 min(ms) / max(ms) 即可。"
                                      "服务 BB_SB_BS_LS / BB_SB_BS_SS / BB_SB_SS_LS / SB_SB_BS_LS_BFC / SB_SB_SS_LS / SHORT_B_LONG_S_1P0。"
                                      "2024-05-20 实测 30 万 → 55 万行, zstd9 约 6 MB/天 (第 3 版约 3 MB/天)。",
    "flow_day.sec_av_n / sec_av_l1..l4 (验证型, 可选)": "SECTVAL_KURT (H2L, 秒级平均交易额峰度) 的候选日值: 连续竞价每秒 (成交额 ÷ 成交笔数) 取对数后的 1~4 阶和与秒数。"
                                      "本地凑不出 20 日窗口, 单日值对 H2L 真值只有 0.29 (峰度) / 0.59 (偏度), 需全历史字段才能定 20 日变换; 每股每天 5 个数, 不到 1 MB/天。",
}

FORMULAS_R2 = {
    "BB_SB_BS_LS": ("ok", 0.989, bb_sb_bs_ls),
    "BB_SB_BS_SS": ("ok", 0.986, bb_sb_bs_ss),
    "BB_SB_SS_LS": ("ok", 0.978, bb_sb_ss_ls),
    "SB_SB_BS_LS_BFC": ("ok", 0.989, sb_sb_bs_ls_bfc),
    "SB_SB_SS_LS": ("ok", 0.985, sb_sb_ss_ls),
    "SHORT_B_LONG_S_1P0": ("ok", 0.987, short_b_long_s_1p0),
    "BUY_RATIO_L_TRANS_O": ("ok", 0.988, buy_ratio_l_trans_o),
}


# ---------------------------------------------------------------- 第二轮续: TRADE_IMB_ISOLATE 过 0.95 (0.946 → 0.979)
# 孤立 = 与前后相邻主动委托都不在同一毫秒 **且该主动委托只成交 1 笔**; 只看时间孤立 0.946, 加「单笔成交」后 0.979 (6 天, 最小 0.974)。
# (同样给跟随加「单笔 / 多笔」条件反而更差, TRADE_IMB_FOLLOW 维持第一轮口径 0.952)
SQL_AGGR_ISO1 = """WITH x AS (SELECT sym, sd, CASE WHEN sd = 1 THEN boid ELSE soid END aoid, min(ms) ms, min(seq) seq, count(*) nt FROM t
                           WHERE ms >= 34200000 AND ms < 53820000 GROUP BY 1, 2, 3),
     y AS (SELECT *, ms - lag(ms) OVER w gap, lead(ms) OVER w - ms ngap FROM x WINDOW w AS (PARTITION BY sym ORDER BY ms, seq))
SELECT sym, count(CASE WHEN gap > 0 AND ngap > 0 AND nt = 1 AND sd = 1 THEN 1 END) iso1_b,
            count(CASE WHEN gap > 0 AND ngap > 0 AND nt = 1 AND sd = -1 THEN 1 END) iso1_s
FROM y GROUP BY 1"""


def trade_imb_isolate_v2(sq):
    return (sq.iso1_b - sq.iso1_s) / (sq.iso1_b + sq.iso1_s)


NEEDS_R2["flow_day.aggr_iso1_B / aggr_iso1_S"] = ("主动委托序列那步 (flow.py 第 3 版 aggr 查询) 的 x 里加 count(*) nt (该主动委托成交笔数), "
                                                "再数 gap > 0 AND ngap > 0 AND nt = 1 的主动买 / 卖委托数, 2 个整数列, 体积可忽略。服务 TRADE_IMB_ISOLATE (0.946 → 0.979)。")
FORMULAS_R2["TRADE_IMB_ISOLATE"] = ("ok", 0.979, trade_imb_isolate_v2)
