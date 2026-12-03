"""通联 DER · A 组 (快照 / 集合竞价类, 34 列) 公式反推结果 (2026-11-23, 任务书 exploration/crack_briefs.md「A 组」)。

结果总表: rounds/r6/align/crack_A.csv (列 / 状态 / 秩相关中位数 / 最小 / 天数 / 中文口径 / 第一层所需字段 / 备注)。
验收: 与通联真值逐日截面秩相关中位数 (看 |ρ|) ≥ 0.95 = ok; 0.80~0.95 = partial (近似); < 0.80 = todo (未破)。

输入 (与 l2_cagg/der.py 的 _snap() 同源):
  auc = 第一层 cn_eq_stock_l2c_snap_auc 当日 (symbol t_ms ip bp1 av1 bv1 av2 bv2 price cumvol cumamt cumn), symbol 已换成 000001.XSHE 风格
        竞价期: ip = 虚拟成交价, av1 = bv1 = 虚拟成交量, av2 = 卖方未成交量, bv2 = 买方未成交量 (原始竞价快照只有这几样, 第一层全存了)
  vol5 = 过去 5 个交易日 (不含当日) 平均日成交量 (米筐日线 cn_cs_quote_1d.volume, 股)
  sm  = 第一层 cn_eq_stock_l2c_snap_min (加新字段后), 分钟号 0~236 为连续竞价

★ 本组确认的通联口径:
- **竞价取数时点分交易所**: 阶段二「最后一张」= 深市 09:24:36、沪市 09:24:33 (含) 之前最后一张竞价快照
  (深市竞价快照固定每 9 秒一张, 沪市时刻错开; 通联时钟比本地晚约 25 秒)。按此取数 未成交比 逐值相等 96~99.6%,
  其余为逐股接收延迟 (通联那边少一张快照), 规则上补不了 —— 这也是 最后15秒收益 / 阶段二最后上涨 卡在近似的原因。
- **竞价量比** = 阶段二最后一张快照的虚拟成交量 ÷ (过去 5 日平均日成交量 ÷ 240) (标准量比的分钟折算, 比例恰为 240)。
- **行为情绪** = 连续竞价 最新价 ≥ 上一张快照卖一 的成交量 ÷ 最新价 ≤ 上一张快照买一 的成交量 (数值比例 1.001)。
- **行业隔夜收益** = 同行业个股 OVERNIGHT_RET 的等权平均 (2020-11-16 一级 / 三级逐值 100%); 行业用 **申万 2014 版**
  (2020~2025 每天恒为 28 / 104 / 227 组, 通联未切 2021 版)。2024 年部分组差 1e-4 量级 (求平均的成员名单与贴标签的名单略有出入)。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MS = lambda h, m, s=0: ((h * 60 + m) * 60 + s) * 1000  # noqa: E731
END = (MS(9, 24, 36), MS(9, 24, 33))     # 阶段二最后一张 (深, 沪)
E1 = (MS(9, 20, 0), MS(9, 20, 0))        # 阶段一结束
Q_START = (MS(9, 24, 27), MS(9, 24, 20))  # 最后 15 秒起点 (深, 沪)


# ---------------------------------------------------------------- 竞价 (第一层现有字段)
def _auc(auc: pd.DataFrame) -> pd.DataFrame:
    a = auc[(auc.t_ms < MS(9, 25, 1)) & (auc.ip > 0)]
    return a.assign(sz=a.symbol.astype(str).str.endswith("XSHE"))


def asof2(a: pd.DataFrame, t_sz: int, t_sh: int, col: str = "ip") -> pd.Series:
    """深市 / 沪市分别取 T (含) 之前最后一张竞价快照。a 须按 (symbol, t_ms) 排序。"""
    T = np.where(a.sz, t_sz, t_sh)
    return a[a.t_ms <= T].groupby("symbol", observed=True)[col].last()


def stage_two_leave_ratio(auc):
    """(买方未成交量 − 卖方未成交量) ÷ 虚拟成交量, 取阶段二最后一张 — 0.985 (8 天, 最低 0.970; 皮尔逊 0.9999)。"""
    a = _auc(auc)
    a = a.assign(imb=(a.bv2.astype(float) - a.av2.astype(float)) / a.av1.astype(float))
    return asof2(a, *END, col="imb")


def volume_ratio_auction(auc, vol5: pd.Series):
    """阶段二最后一张虚拟成交量 ÷ (过去 5 日平均日成交量 ÷ 240) — 0.962 (8 天, 最低 0.866 为 2023-01-13; 皮尔逊 0.993)。"""
    v = asof2(_auc(auc), *END, col="av1").astype(float)
    return v / vol5.reindex(v.index) * 240


def last_quarter_minute_ret(auc):
    """近似 (0.877): 阶段二最后一张虚拟价 ÷ 深 09:24:27 / 沪 09:24:20 (含) 前最后一张虚拟价 − 1。
    逐值相等 91~96%; 不一致的 172/195 是「真值 0、本地有变动」(逐股接收延迟)。"""
    a = _auc(auc)
    return asof2(a, *END) / asof2(a, *Q_START) - 1


def _stage2(auc) -> pd.DataFrame:
    a = _auc(auc)
    b = a[(a.t_ms >= MS(9, 20)) & (a.t_ms <= np.where(a.sz, END[0], END[1]))]
    g = b.groupby("symbol", observed=True).ip
    return pd.DataFrame({"e": g.last(), "mx": g.max(), "mn": g.min(), "f": g.first()})


def stage_two_last_up(auc):
    """近似 (0.825, 二值): 阶段二收于本阶段最高 且 高于阶段二首张 (逐值一致 93~95%, 真值为 1 的全覆盖)。"""
    s = _stage2(auc)
    return ((s.e >= s.mx) & (s.e > s.f)).astype(float)


def stage_two_last_down(auc):
    """未破 (0.767): 对称写法 收于最低 且 低于首张。"""
    s = _stage2(auc)
    return ((s.e <= s.mn) & (s.e < s.f)).astype(float)


def _unmatched_logchg(auc, t0, t1):
    a = _auc(auc)
    if t0 is None:
        f = a[a.t_ms >= MS(9, 15)].groupby("symbol", observed=True)[["bv2", "av2"]].first()
    else:
        f = pd.DataFrame({c: asof2(a, *t0, col=c) for c in ("bv2", "av2")})
    e = pd.DataFrame({c: asof2(a, *t1, col=c) for c in ("bv2", "av2")})
    f = f.reindex(e.index).astype(float)
    e = e.astype(float)
    return np.log1p(e.bv2) - np.log1p(f.bv2) - np.log1p(e.av2) + np.log1p(f.av2)


def stage_one_commission(auc):
    """近似 (0.825): 阶段一 (首张 → 09:20) 买方未成交量对数变化 − 卖方未成交量对数变化。精确式未破 (14% 真值恰为 0)。"""
    return _unmatched_logchg(auc, None, E1)


def stage_two_commission(auc):
    """近似 (0.814): 同上, 阶段二 (09:20 → 最后一张)。"""
    return _unmatched_logchg(auc, E1, END)


def overnight_ret_ind(overnight_ret: pd.Series, industry: pd.Series):
    """行业隔夜收益 = 同行业 OVERNIGHT_RET 等权平均, 回填到个股。industry = 申万 2014 版 一 / 二 / 三级代码 (本地缺 2021 年后数据)。
    2020-11-16 用通联分组复算逐值 100%; 本地 OVERNIGHT_RET 本身是近似 (der.py 0.918), 行业均值会继承其误差。"""
    ind = industry.reindex(overnight_ret.index)
    return overnight_ret.groupby(ind).transform("mean")


# ---------------------------------------------------------------- 连续竞价 (需第一层新增字段)
def behavior_sentiment(seg: pd.DataFrame):
    """连续竞价主买量合计 ÷ 主卖量合计; 主买 / 主卖 = 有成交快照的最新价 ≥ 上一张卖一 / ≤ 上一张买一。
    输入 = 第一层快照第 4 版半小时段表 cn_eq_stock_l2c_snap_seg (8 段全取)。
    段表 2020-01 五天 0.995 (最低 0.991, 数值比例 1.002) + 原始快照 2020-11-16 单日 0.993。注意: 日值对未来收益无预测力 (真值 IC t < 1)。"""
    g = seg.groupby("symbol", observed=True)
    return g.vol_b.sum() / g.vol_s.sum()


def behavior_sentiment_raw(snap: pd.DataFrame):
    """同上, 直接用原始快照 (wind tms price cumvol ap1 bp1, 按 (wind, tms) 排序, 只含连续竞价)。"""
    new = snap.wind.ne(snap.wind.shift())
    dv = snap.cumvol.diff().where(~new)
    ap_l, bp_l = snap.ap1.shift().where(~new), snap.bp1.shift().where(~new)
    v = dv.where(dv > 0, 0)
    up, dn = snap.price >= ap_l, snap.price <= bp_l
    return (v * up).groupby(snap.wind).sum() / (v * dn).groupby(snap.wind).sum()


NEEDS = {
    "① snap_min 主买/主卖 8 列 (档一, 已验证)": "有成交快照 (累计量增加) 中 最新价 ≥ 上一张卖一 = 主买, ≤ 上一张买一 = 主卖; 每分钟 主买 / 主卖 的 "
        "成交量 vol_b/vol_s · 成交额 amt_b/amt_s · 成交笔数增量 n_b/n_s · 快照数 ns_b/ns_s。来源列 price cumvol cumamt n + 上一张 ap1 bp1。"
        "服务 BEHAVIOR_SENTIMENT; 也是 MPB / 高位成交 / 价位突破 的候选原料。约 4~6 MB/天。",
    "② snap_min 吃穿档数 6 列 (档一, 同族 0.70)": "有成交快照的最新价 ≥ 上一张卖 i 档价 (i = 1..10) 的档数 = 向上吃穿, ≤ 上一张买 i 档价的档数 = 向下吃穿; "
        "每分钟 两方向档数之和 · 有吃穿的快照数 · 最大档数。来源列 price + 上一张 ap1..10 / bp1..10。服务 BREAK_LEVELS。约 2~3 MB/天。",
    "③ 日级表 3 秒成交量频谱集中度 (档一, 同族 0.76~0.89)": "序列 ∈ {快照行成交量, 3 秒网格成交量 (无快照补 0), 快照行成交额}; 振幅降序累计占比 (含 / 不含零频) "
        "与 去均值功率降序累计占比 在 K ∈ {1,2,3,5,10,20,50,100,200,500}; 前 K 个低频的功率占比。服务 CROWD_FFTV5 / 50 / 20_3S。约 2 MB/天。"
        "注意: FFTV50 = 1 的股票都是有成交快照很少的冷门股, 说明通联序列长度可能 ≤ 50~100, 序列定义仍未定, 此表只能覆盖『按快照 / 网格』两种。",
    "④ 新表 价位成交分布 (档二, 通用)": "股票 × 最新价价位: 成交量 · 成交额 · 成交笔数 · 快照数 (停留时长) · 首末出现分钟。服务 HP_DEAL_RATIO / HP_VOL_RATIO / LP_APB_RATIO (未破)。约 5~8 MB/天。",
    "⑤ snap_min 3 秒序列矩约 12 列 (档三, 通用)": "r = 最新价 3 秒收益, v = 3 秒成交量, a = 3 秒成交额, dm = 中间价 3 秒收益: Σr Σr² Σv² Σr·v Σr·a Σ|r|·v "
        "Σr_t·r_t-1 Σv_t·v_t-1 Σdm Σdm·v Σr·dm 及有效计数 (任意时段精确拼相关 / 自相关 / 回归)。服务 CORR_PM / PV / PVPM、MPC_SKEW (未破)。约 15~25 MB/天。",
    "数据需求 (非第一层)": "申万 2014 版 一 / 二 / 三级行业 (28 / 104 / 227 组) 2021 年后的个股归属; 本地 gild 一级 matrix 2021 后为 2021 版 31 行业, "
        "米筐 cn_cs_industry_sws 原始表未落地且只有一级。服务 OVERNIGHT_RET_IND_1ST / 2ND / 3RD。",
}

# 列 → (状态, 秩相关中位数, 实现)
FORMULAS = {
    "STAGE_TWO_LEAVE_RATIO": ("ok", 0.985, stage_two_leave_ratio),
    "VOLUME_RATIO_AUCTION": ("ok", 0.962, volume_ratio_auction),
    "BEHAVIOR_SENTIMENT": ("ok", 0.993, behavior_sentiment),          # 单日, 待新字段 195 天复核
    "LAST_QUARTER_MINUTE_RET": ("partial", 0.877, last_quarter_minute_ret),
    "STAGE_TWO_LAST_UP": ("partial", 0.825, stage_two_last_up),
    "STAGE_ONE_COMMISSION": ("partial", 0.825, stage_one_commission),
    "STAGE_TWO_COMMISSION": ("partial", 0.814, stage_two_commission),
    "STAGE_TWO_LAST_DOWN": ("todo", 0.767, stage_two_last_down),
    "OVERNIGHT_RET_IND_1ST": ("todo", np.nan, overnight_ret_ind),     # 公式已定, 卡申万 2014 版分类数据
    "OVERNIGHT_RET_IND_2ND": ("todo", np.nan, overnight_ret_ind),
    "OVERNIGHT_RET_IND_3RD": ("todo", np.nan, overnight_ret_ind),
}


# ================================================================ 第二轮 (2026-11-23 下午, 主会话转来; 快照第 4 版三张新表)
# 新表当时只补到 2020-01 五天 (20200108~14); 另用原始 3 秒快照 2020-11-16 (三分之一股票) 验证需要逐张快照的假设。
# 结论: 本轮无新破列; BEHAVIOR_SENTIMENT 在段表 5 天复核为复现。下面保留各未破列的「最好尝试」, 供后续扩样本 / 换思路时起步。

def break_levels_best(seg: pd.DataFrame):
    """未破 (段表 5 天 0.764, 深 0.833 / 沪 0.758; 皮尔逊仅 0.23): (向上吃穿档数 − 向下) ÷ 有成交且分主买主卖的快照数。
    比值 / 对数比 / 严格越过 / 盘口断档不对称 均 ≤ 0.76; 真值主体 −0.6~0.3、0.65% 恰为 −10 (疑为缺数据占位)。"""
    g = seg.groupby("symbol", observed=True).sum(numeric_only=True)
    return (g.brk_up - g.brk_dn) / (g.ns_b + g.ns_s)


def mpc_max_best(mid_min: pd.DataFrame):
    """未破 (分钟末中间价, 6 天中位 0.58, 2023~2024 单日 0.74~0.79; 皮尔逊约 0.9): 全天最大回升幅度 = max_t(mid_t ÷ 此前最低 mid − 1)。
    mid_min = 股票 × 分钟 (0~236) 的分钟末 (买一 + 卖一) / 2。真值 ÷ 本地 的倍数逐日变 (2020 约 50, 2023 约 166) → 通联另做了标准化, 小值排序对不上。
    3 秒路径 (0.50)、k 步前瞻变化 (≤ 0.56)、带符号分钟最大变化 (0.68)、滚动波动率最大 (≤ 0.08) 都更差; 取绝对值几乎无关 (0.07) → 只看向上方向。"""
    return (mid_min / mid_min.cummin(axis=1) - 1).max(axis=1)


def reverse_apt_cut_best(c, o, a, n):
    """未破 (米筐分钟线 4 天 0.771, 皮尔逊 0.82, 比例 0.95): 分钟平均单笔成交额 (额 ÷ 笔) 前 20% 的分钟, 单根收益 (收 ÷ 开 − 1) 之和。
    c/o/a/n = 股票 × 240 分钟 的 收盘 / 开盘 / 成交额 / 笔数 (numpy)。前 N 根 / 相对日均倍数 / 金额加权 / 对数收益 / 去首末分钟 均 ≤ 0.77;
    按 3 秒快照切分 ≤ 0.47、按逐笔成交笔数算单笔金额 ≤ 0.66 → 确为分钟级, 切分口径差一点。"""
    r = c / o - 1
    apt = a / n
    thr = np.nanquantile(apt, 0.8, axis=1, keepdims=True)
    return np.nansum(np.where(apt >= thr, r, 0), axis=1)


ROUND2_NOTES = {
    "CROWD_FFTV5 / 50 / 20_3S": "频谱表 5 天复现第一轮 (0.85 / 0.88 / 0.73, 稳定) 但量级差 4~7 倍; 价位成交量分布做变换 ≤ 0.44、按 6 秒~5 分钟时间条合并 ≤ 0.47 (反而变差, 说明按快照行排列是对的)。"
                                "FFTV50 恰为 1 的都是冷门股, 价格变动次数解释不了 (等于 1 的 4~134 次, 小于 1 的最少 26 次) → 通联序列很短, 定义未找到。",
    "CORR_PM / PV / PVPM": "段表拼出的 13 种日级相关 (收益 / 中间价 / 价格水平 × 量 / 额, 及三者自相关) ≤ 0.63; 原始快照按全快照 / 有成交 / 分钟三种取样的价量水平相关 ≤ 0.40;"
                           "与市场 3 秒收益 / 成交量同步 ≤ 0.57。三列互相关 0.81~0.94, 推测 PV / PM = 价格与量 / 额, 但取样或变换不明。",
    "HP_DEAL_RATIO / HP_VOL_RATIO / LP_APB_RATIO": "价位表按价位均值 / 中位 / 排名前 10~30% / 均值 + 0.5~1σ / VWAP / TWAP / 区间中点 划高位 ≤ 0.56; 局部新高 (前 5~400 张) ≤ 0.32;"
                           "高通滤波能量占比 ≤ 0.43 且方向相反。真值与「分钟收盘价 × 成交量相关」0.64~0.70、与均价偏离 −0.63~−0.68。",
    "MPC_MAX / MPC_SKEW": "见 mpc_max_best; 偏度在 3 秒 / 分钟 / k 步 / 路径各口径 ≤ 0.17。",
    "BREAK_LEVELS": "见 break_levels_best。",
    "REVERSE_APT_CUT": "见 reverse_apt_cut_best。",
    "RET_PRED / RET_PRED_0935": "真值内部截面回归 (个股隔夜 + 一 / 二 / 三级行业隔夜 + 竞价其它 6 列) R² 仅 0.3~0.6, 系数逐日变; 逐股时间序列回归 ≤ 0.48;"
                                "今日隔夜收益为 0 时 95% 缺失 → 疑为通联自有模型输出, 未破。",
    "BUY_ILLIQ / SELL_ILLIQ": "H2L 列 (DER 同名日值, 卖方真值为负)。快照口径 DER 日值 (带符号 3 秒中间价收益 ÷ 主买 / 主卖额, 盘口或涨跌划分) ≤ 0.74;"
                              "H2L 需 40 日窗, 新表只有 5 天, 快照口径无法验证 → 维持 C 组分钟 Amihud 近似 (0.938 / 0.914)。",
    "新增快照字段": "本轮不提新字段: 未破列都卡在「定义不明」, 现有三张新表已覆盖能想到的统计量, 而能覆盖任意定义的只有逐张快照原序列 (每天约 60~140 MB, 全历史 100~230 GB, 磁盘不够)。",
}
