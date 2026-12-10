"""通联 DER 日频特征 · 逐笔 / 快照 / 竞价类 (owner: TONGLIAN_H2L_DER; 研究项目 factor/panyue/tonglian_factors SPEC §13.9 ~ §13.13)。

上游 raw ``.data/raw/derived/cn_eq_stock_tonglian_der_l2c/<yyyymmdd>.parquet``
(第二层 data/pipeline/sources/ugreen/l2_cagg/der.py: 只读第一层细颗粒度聚合 cn_eq_stock_l2c_* 与米筐日线; 公式按通联 DER 真值反推)。

2026-11-27 起替换旧上游 cn_eq_stock_tonglian_der_l2 (NAS 成交配对口径, 看不到全天既未成交也未撤的委托);
matrix 名前缀不变 (ugreen_cn_eq_stock_tlder_1d_<列小写>), 旧 43 个按新口径新建 (旧产物此前已删除) + 新增列同前缀。
按数据类别分 5 个类 (一次产出过多 matrix 会占满内存)。收 99 列 = 第二层状态表中复现 + 近似 (ESI 全量 0.797 不收录);
别名列 (AUCTION_CANCEL_RATIO / SPREAD_DATE / MCI_IMB / SELL_ACTIVE_RATE) 不单独建 matrix, 由因子规格表指向源列。
「全量一致度」= 195 个真值日 (2020 年起 10 个样本月) 逐日截面秩相关中位数 (rounds/r6/align/der_l2c_vs_truth.csv); 涨跌停 0/1 标记为逐值命中率。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput

_RAW = ".data/raw/derived/cn_eq_stock_tonglian_der_l2c"
_PREFIX = "ugreen_cn_eq_stock_tlder_1d_"
# 列 → 通联字典分类 · 时段 · 数据来源 · 全量一致度 (逐列公式见 der.py 与 SPEC §13.9 ~ §13.12)
INFO = {
    "T_OR_OP1": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e4 · 全量一致度 1.000",
    "BUY_T_OR_OP1": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e4 · 全量一致度 1.000",
    "SELL_T_OR_OP1": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e4 · 全量一致度 1.000",
    "T_OR_OP2": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e4 · 全量一致度 1.000",
    "BUY_T_OR_OP2": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e4 · 全量一致度 1.000",
    "SELL_T_OR_OP2": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e4 · 全量一致度 1.000",
    "T_OR_CP": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 1.000",
    "BUY_T_OR_CP": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 1.000",
    "SELL_T_OR_CP": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 1.000",
    "W_OR_OP1": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e4 · 全量一致度 1.000",
    "BUY_W_OR_OP1": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e4 · 全量一致度 1.000",
    "SELL_W_OR_OP1": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e4 · 全量一致度 1.000",
    "MARKET_OR": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e8 · 全量一致度 0.985",
    "MARKET_LIMIT_OR": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e8 · 全量一致度 0.985",
    "MARKET_BUY_MARKET_OR": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e8 · 全量一致度 0.970",
    "MARKET_B_LIMIT_B_OR": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e8 · 全量一致度 0.977",
    "MARKET_S_LIMIT_S_OR": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e8 · 全量一致度 0.986",
    "MARKET_B_LIMIT_S_OR": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e8 · 全量一致度 0.978",
    "MARKET_S_LIMIT_B_OR": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e8 · 全量一致度 0.986",
    "LIMIT_BUY_LIMIT_OR": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托; 乘以1e8 · 全量一致度 1.000",
    "TRADE_CBUY_RATIO": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 1.000",
    "TRADE_CSELL_RATIO": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 1.000",
    "TRADE_CRATIO": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 1.000",
    "S_ORDER_RATIO": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 0.995",
    "M_ORDER_RATIO": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 0.990",
    "L_ORDER_RATIO": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 0.991",
    "XLS_ORDER_RATIO": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 0.993",
    "ORDER_ISLAND_BUY_MU": "相关性 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 1.000",
    "ORDER_ISLAND_BUY_SD": "相关性 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 1.000",
    "ORDER_ISLAND_SELL_MU": "相关性 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 1.000",
    "ORDER_ISLAND_SELL_SD": "相关性 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 1.000",
    "ACT": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.967",
    "S_ACT": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.997",
    "M_ACT": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.990",
    "L_ACT": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.974",
    "X_ACT": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.936",
    "NET_ACTIVE_INT_OPEN": "资金流 · 时段 [09:30,10:00] · 逐笔成交 · 全量一致度 0.955",
    "INTENT_RATIO_OPEN": "量比 / 占比 · 时段 [09:30,10:00] · Tick Snapshot,Transaction Data,Minute K-Line · 全量一致度 0.964",
    "INTENT_INT_OPEN": "资金流 · 时段 [09:30,10:00] · Tick Snapshot,Transaction Data,Minute K-Line · 全量一致度 0.902",
    "ACTIVE_NET_BUY_INT_OPEN": "资金流 · 时段 [09:30,09:59] · 逐笔成交 · 全量一致度 0.955",
    "ACTIVE_NET_BUY_INT_INTRA": "资金流 · 时段 [10:00,14:26] · 逐笔成交 · 全量一致度 0.957",
    "BUY_NUMBER": "其他 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 1.000",
    "SELL_NUMBER": "其他 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 1.000",
    "SELL_PLUS_BUY": "其他 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 1.000",
    "WEIGHTED_PRICE": "其他 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 1.000",
    "BUY_CONCENTRATE": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.968",
    "SELL_CONCENTRATE": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.967",
    "ORDER_CONCENTRATE": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.973",
    "APT_EIGHTY": "资金流 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.961",
    "BUYSELL_SHEET": "其他 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.900",
    "NET_BUY_RATIO_L": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.864",
    "BUY_RATIO_L": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.864",
    "SELL_RATIO_L": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.864",
    "ORDER_RATIO_L": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.841",
    "BUY_ACTIVE_RATE": "量比 / 占比 · 时段 [09:30,15:00] · Minute K-Line · 全量一致度 0.998",
    "ACTIVE_BUY_RATIO_INTRA": "量比 / 占比 · 时段 [10:00,14:26] · 逐笔成交 · 全量一致度 0.998",
    "EARLY_BUY_SELL_RATIO": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 1.000",
    "SELL_SUB_BUY": "其他 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 1.000",
    "BIGBUY_BIGSELL_1P0": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.998",
    "BIGBUY_1P0_AFO": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.997",
    "BIG_B_BIG_S_1P0_AFO": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.997",
    "BIG_B_BIG_S_1P0_BFC": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.991",
    "LMS": "相关性 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 0.983",
    "RL_OBC_ORDER_RATIO": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.953",
    "TRADE_IMB_FOLLOW": "其他 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.957",
    "TRADE_IMB_ISOLATE": "其他 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.981",
    "NET_INFLOW_L_RATIO_L": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.851",
    "TOX": "流动性 · 时段 [09:30,15:00] · 逐笔委托 · 全量一致度 0.928",
    "BB_SB_BS_LS": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交; 乘以1e4 · 全量一致度 0.987",
    "BB_SB_BS_SS": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交; 乘以1e4 · 全量一致度 0.987",
    "BB_SB_SS_LS": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交; 乘以1e4 · 全量一致度 0.977",
    "SB_SB_BS_LS_BFC": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交; 乘以1e4 · 全量一致度 0.989",
    "SB_SB_SS_LS": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交; 乘以1e4 · 全量一致度 0.986",
    "SHORT_B_LONG_S_1P0": "量比 / 占比 · 时段 [09:30,15:00] · 逐笔成交 · 全量一致度 0.987",
    "BUY_RATIO_L_TRANS_O": "量比 / 占比 · 时段 [09:30,10:00] · Transaction Data,Minute K-Line · 全量一致度 0.986",
    "OIR": "其他 · 时段 [09:30,15:00] · 十档快照 · 全量一致度 0.978",
    "PRESSURE": "资金流 · 时段 [14:00,15:00] · 十档快照 · 全量一致度 0.961",
    "PRSI": "流动性 · 时段 [09:30,15:00] · 十档快照; 乘以1e8 · 全量一致度 0.997",
    "CPQSI": "流动性 · 时段 [09:30,15:00] · 十档快照; 乘以1e12 · 全量一致度 0.945",
    "VOI": "其他 · 时段 [09:30,15:00] · 十档快照 · 全量一致度 0.895",
    "DEAL_AMOUNT_VOL": "波动 · 时段 [09:30,15:00] · 十档快照 · 全量一致度 0.863",
    "STAGE_TWO_CLOSE": "其他 · 时段 [09:20,09:25) · 十档快照 · 全量一致度 1.000",
    "STAGE_ONE_RET": "动量 · 时段 [09:15,09:20] · 十档快照 · 全量一致度 0.993",
    "STAGE_TWO_RET": "动量 · 时段 [09:20,09:25) · 十档快照 · 全量一致度 0.916",
    "LAST_MINUTE_RET": "动量 · 时段 [09:15,09:25) · 十档快照 · 全量一致度 0.911",
    "LAST_HALF_MINUTE_RET": "动量 · 时段 [09:15,09:25) · 十档快照 · 全量一致度 0.888",
    "JUMP_RET": "动量 · 时段 [09:15,09:25) · 十档快照 · 全量一致度 0.803",
    "OVERNIGHT_RET": "动量 · 时段 [09:15,09:25) · 十档快照 · 全量一致度 0.973",
    "STAGE_TWO_LEAVE_RATIO": "量比 / 占比 · 时段 [09:20,09:25) · 十档快照 · 全量一致度 0.985",
    "VOLUME_RATIO_AUCTION": "量比 / 占比 · 时段 [09:15,09:25) · 十档快照 · 全量一致度 0.951",
    "BEHAVIOR_SENTIMENT": "资金流 · 时段 [09:30,15:00] · 十档快照 · 全量一致度 0.993",
    "LAST_QUARTER_MINUTE_RET": "动量 · 时段 [09:15,09:25) · 十档快照 · 全量一致度 0.876",
    "STAGE_TWO_LAST_UP": "动量 · 时段 [09:20,09:25) · 十档快照 · 全量一致度 0.834",
    "STAGE_ONE_COMMISSION": "资金流 · 时段 [09:15,09:20] · 十档快照 · 全量一致度 0.834",
    "STAGE_TWO_COMMISSION": "资金流 · 时段 [09:20,09:25) · 十档快照 · 全量一致度 0.813",
    "STAGE_ONE_UP_LIMIT": "其他 · 时段 [09:15,09:20] · 十档快照 · 全量一致度 逐值命中 0.999",
    "STAGE_ONE_DOWN_LIMIT": "其他 · 时段 [09:15,09:20] · 十档快照 · 全量一致度 逐值命中 0.999",
    "UP_LIMIT": "其他 · 时段 [09:20,09:25) · 十档快照 · 全量一致度 逐值命中 0.999",
    "DOWN_LIMIT": "其他 · 时段 [09:20,09:25) · 十档快照 · 全量一致度 逐值命中 1.000",
}
GROUPS = {
    "AucOrder": ['T_OR_OP1', 'BUY_T_OR_OP1', 'SELL_T_OR_OP1', 'T_OR_OP2', 'BUY_T_OR_OP2', 'SELL_T_OR_OP2', 'T_OR_CP', 'BUY_T_OR_CP', 'SELL_T_OR_CP', 'W_OR_OP1', 'BUY_W_OR_OP1', 'SELL_W_OR_OP1'],
    "Order": ['MARKET_OR', 'MARKET_LIMIT_OR', 'MARKET_BUY_MARKET_OR', 'MARKET_B_LIMIT_B_OR', 'MARKET_S_LIMIT_S_OR', 'MARKET_B_LIMIT_S_OR', 'MARKET_S_LIMIT_B_OR', 'LIMIT_BUY_LIMIT_OR', 'TRADE_CBUY_RATIO', 'TRADE_CSELL_RATIO', 'TRADE_CRATIO', 'S_ORDER_RATIO', 'M_ORDER_RATIO', 'L_ORDER_RATIO', 'XLS_ORDER_RATIO', 'ORDER_ISLAND_BUY_MU', 'ORDER_ISLAND_BUY_SD', 'ORDER_ISLAND_SELL_MU', 'ORDER_ISLAND_SELL_SD'],
    "Trade": ['ACT', 'S_ACT', 'M_ACT', 'L_ACT', 'X_ACT', 'NET_ACTIVE_INT_OPEN', 'INTENT_RATIO_OPEN', 'INTENT_INT_OPEN', 'ACTIVE_NET_BUY_INT_OPEN', 'ACTIVE_NET_BUY_INT_INTRA', 'BUY_NUMBER', 'SELL_NUMBER', 'SELL_PLUS_BUY', 'WEIGHTED_PRICE', 'BUY_CONCENTRATE', 'SELL_CONCENTRATE', 'ORDER_CONCENTRATE', 'APT_EIGHTY', 'BUYSELL_SHEET', 'NET_BUY_RATIO_L', 'BUY_RATIO_L', 'SELL_RATIO_L', 'ORDER_RATIO_L'],
    "TradeB": ['BUY_ACTIVE_RATE', 'ACTIVE_BUY_RATIO_INTRA', 'EARLY_BUY_SELL_RATIO', 'SELL_SUB_BUY', 'BIGBUY_BIGSELL_1P0', 'BIGBUY_1P0_AFO', 'BIG_B_BIG_S_1P0_AFO', 'BIG_B_BIG_S_1P0_BFC', 'LMS', 'RL_OBC_ORDER_RATIO', 'TRADE_IMB_FOLLOW', 'TRADE_IMB_ISOLATE', 'NET_INFLOW_L_RATIO_L', 'TOX', 'BB_SB_BS_LS', 'BB_SB_BS_SS', 'BB_SB_SS_LS', 'SB_SB_BS_LS_BFC', 'SB_SB_SS_LS', 'SHORT_B_LONG_S_1P0', 'BUY_RATIO_L_TRANS_O'],
    "Snap": ['OIR', 'PRESSURE', 'PRSI', 'CPQSI', 'VOI', 'DEAL_AMOUNT_VOL', 'STAGE_TWO_CLOSE', 'STAGE_ONE_RET', 'STAGE_TWO_RET', 'LAST_MINUTE_RET', 'LAST_HALF_MINUTE_RET', 'JUMP_RET', 'OVERNIGHT_RET', 'STAGE_TWO_LEAVE_RATIO', 'VOLUME_RATIO_AUCTION', 'BEHAVIOR_SENTIMENT', 'LAST_QUARTER_MINUTE_RET', 'STAGE_TWO_LAST_UP', 'STAGE_ONE_COMMISSION', 'STAGE_TWO_COMMISSION', 'STAGE_ONE_UP_LIMIT', 'STAGE_ONE_DOWN_LIMIT', 'UP_LIMIT', 'DOWN_LIMIT'],
}
_KNOWN_LIMITS = (
    "2020-01-02 起; 上交所 2021-07-23 前无逐笔委托 → 委托类列 (竞价委托 / 委托分档 / 孤岛 / 撤单 / 委托方向等) 此前只有深市有值",
    "市价 / 限价委托类只有深市",
    "全量一致度 0.80 ~ 0.95 的列为近似复现 (SPEC §13.2 收录规则), < 0.95 的口径差异见 SPEC §13.10 ~ §13.13",
    "X_ACT (特大单主动净买入) 当日无特大单时为空, 通联真值有值 (疑为 0), 待查",
    "第一层归档格式漂移日已逐日处理并核对 (2020-02-25 / 09-22 / 09-28, 2021-09-06~08 / 11-29, 2024-02-06 / 02-08; 见 l2_cagg README)",
    "上游归档有时段缺失的 41 天保留原值未置空 (清单 factor/panyue/tonglian_factors/rounds/r6/align/l2c_gap_days.csv, 由 exploration/gap_audit.py 生成); "
    "缺失 ≥10 分钟的 15 天全天计数类列偏小: "
    "2020-07-08 / 07-09 / 07-14 (尾盘), 08-03 沪, 2021-04-26 沪, 05-10, 07-06 (尾盘), 07-14, 07-22, 08-09 (快照), 2022-05-26 沪 (快照), 11-09 沪 (快照), "
    "2024-09-27 沪, 2025-09-30 (午后), 12-15; 开盘竞价委托整分钟缺失 17 天 (竞价委托类列偏小), 其中 2026-07-09 / 07-13 / 07-14 / 07-23 / 07-24 / "
    "08-04 / 08-19 / 08-26 这 8 天在 2026 续存归档里集中出现; 2026-08-26 开盘后 10 分钟内逐笔成交缺 7~8 分钟",
    "快照累计成交量 / 额的归档缺陷 (截在 32 位下限 / 32 位绕回 / 定宽截尾, 共 49 天) 已在第一层修复并重建 (快照第 5 版, 见 l2_cagg README「快照累计量缺陷」); "
    "2026-07-07 改用完好的那份归档; 2022-01-10 / 01-13 / 01-14 / 01-27 快照缺收盘前几分钟 (全天量额约为真值 97.4%)、2025-10-09 沪市 27 只快照缺收盘撮合, "
    "快照类列只用连续竞价与开盘竞价, 影响很小, 未处理",
)


def _out(col: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name=f"{_PREFIX}{col.lower()}",
        md_overrides={
            "transform_desc": f"OTV (ann==biz=交易日); 第二层逐股逐日日值 → {col}",
            "derivation": INFO[col],
            "raw_path": _RAW,
            "extract_snippet": f"l2_cagg.der.compute → {col}; SPEC factor/panyue/tonglian_factors §13.9 ~ §13.13",
        },
    )


def _build(ctx, cols: list[str]) -> dict[str, pd.DataFrame]:
    import duckdb

    root = Path(ctx.project_root)
    con = duckdb.connect()
    con.execute("SET threads=6")
    sel = ", ".join(f'"{c}"' for c in cols)
    since = "" if ctx.since is None else f"WHERE date >= DATE '{pd.Timestamp(ctx.since):%Y-%m-%d}'"
    df = con.execute(f"""
        SELECT * FROM (SELECT strptime(regexp_extract(filename, '(\\d{{8}})\\.parquet$', 1), '%Y%m%d')::DATE AS date, symbol, {sel}
                       FROM read_parquet('{root / _RAW}/*.parquet', filename=true, union_by_name=true)) {since}""").df()
    con.close()
    if df.empty:
        raise ValueError(f"raw 为空: {root / _RAW}")
    df["date"] = pd.to_datetime(df["date"])
    days = pd.DatetimeIndex(sorted(df["date"].unique()))
    frames = {}
    for c in cols:
        long = df[["date", "symbol", c]].rename(columns={c: "v"})
        long = long[np.isfinite(long["v"].astype(float))]
        pit = ctx.to_pit(long, symbol="symbol", value="v", ann_date="date")
        full = pd.MultiIndex.from_arrays([days, days], names=pit.index.names)
        frames[f"{_PREFIX}{c.lower()}"] = pit.reindex(full)
    return frames


class _TonglianDerL2Base(BaseMatrix):
    """逐笔 / 快照 / 竞价类 5 组共用属性与构建逻辑。"""

    matrix_class = "source_normalized"
    source = "ugreen"
    author = "panyue"
    owner_code = "TONGLIAN_H2L_DER"
    matrix_source = "raw cn_eq_stock_tonglian_der_l2c (第一层细颗粒度聚合 → 第二层通联 DER 日值)"
    scope = "A 股沪深, 2020-01-02 起 (上交所 2021-07-23 前委托类缺失)"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = _KNOWN_LIMITS
    _group = ""

    def build(self, ctx):
        return _build(ctx, GROUPS[self._group])


class TonglianDerL2AucOrderMatrix(_TonglianDerL2Base):
    """通联 DER 竞价阶段成交 / 撤单 (全量逐笔委托) · 12 列。"""

    matrix_name = "ugreen_cn_eq_stock_tlder_1d_t_or_op1"
    _group = "AucOrder"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.l2_cagg.cli der --start <YYYYMMDD> --end <YYYYMMDD> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_tlder_1d_t_or_op1")
    transform_desc = "OTV (ann==biz=交易日); 第二层逐股逐日日值 → 通联 DER 竞价阶段成交 / 撤单 (全量逐笔委托)"
    derivation = INFO["T_OR_OP1"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["AucOrder"])),)
    outputs = (
        _out("T_OR_OP1"),
        _out("BUY_T_OR_OP1"),
        _out("SELL_T_OR_OP1"),
        _out("T_OR_OP2"),
        _out("BUY_T_OR_OP2"),
        _out("SELL_T_OR_OP2"),
        _out("T_OR_CP"),
        _out("BUY_T_OR_CP"),
        _out("SELL_T_OR_CP"),
        _out("W_OR_OP1"),
        _out("BUY_W_OR_OP1"),
        _out("SELL_W_OR_OP1"),
    )

class TonglianDerL2OrderMatrix(_TonglianDerL2Base):
    """通联 DER 市价 / 限价、委托金额分档、委托孤岛、撤单 · 19 列。"""

    matrix_name = "ugreen_cn_eq_stock_tlder_1d_market_or"
    _group = "Order"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.l2_cagg.cli der --start <YYYYMMDD> --end <YYYYMMDD> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_tlder_1d_market_or")
    transform_desc = "OTV (ann==biz=交易日); 第二层逐股逐日日值 → 通联 DER 市价 / 限价、委托金额分档、委托孤岛、撤单"
    derivation = INFO["MARKET_OR"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["Order"])),)
    outputs = (
        _out("MARKET_OR"),
        _out("MARKET_LIMIT_OR"),
        _out("MARKET_BUY_MARKET_OR"),
        _out("MARKET_B_LIMIT_B_OR"),
        _out("MARKET_S_LIMIT_S_OR"),
        _out("MARKET_B_LIMIT_S_OR"),
        _out("MARKET_S_LIMIT_B_OR"),
        _out("LIMIT_BUY_LIMIT_OR"),
        _out("TRADE_CBUY_RATIO"),
        _out("TRADE_CSELL_RATIO"),
        _out("TRADE_CRATIO"),
        _out("S_ORDER_RATIO"),
        _out("M_ORDER_RATIO"),
        _out("L_ORDER_RATIO"),
        _out("XLS_ORDER_RATIO"),
        _out("ORDER_ISLAND_BUY_MU"),
        _out("ORDER_ISLAND_BUY_SD"),
        _out("ORDER_ISLAND_SELL_MU"),
        _out("ORDER_ISLAND_SELL_SD"),
    )

class TonglianDerL2TradeMatrix(_TonglianDerL2Base):
    """通联 DER 主动成交 / 单数 / 集中度 / 大单 · 23 列。"""

    matrix_name = "ugreen_cn_eq_stock_tlder_1d_act"
    _group = "Trade"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.l2_cagg.cli der --start <YYYYMMDD> --end <YYYYMMDD> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_tlder_1d_act")
    transform_desc = "OTV (ann==biz=交易日); 第二层逐股逐日日值 → 通联 DER 主动成交 / 单数 / 集中度 / 大单"
    derivation = INFO["ACT"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["Trade"])),)
    outputs = (
        _out("ACT"),
        _out("S_ACT"),
        _out("M_ACT"),
        _out("L_ACT"),
        _out("X_ACT"),
        _out("NET_ACTIVE_INT_OPEN"),
        _out("INTENT_RATIO_OPEN"),
        _out("INTENT_INT_OPEN"),
        _out("ACTIVE_NET_BUY_INT_OPEN"),
        _out("ACTIVE_NET_BUY_INT_INTRA"),
        _out("BUY_NUMBER"),
        _out("SELL_NUMBER"),
        _out("SELL_PLUS_BUY"),
        _out("WEIGHTED_PRICE"),
        _out("BUY_CONCENTRATE"),
        _out("SELL_CONCENTRATE"),
        _out("ORDER_CONCENTRATE"),
        _out("APT_EIGHTY"),
        _out("BUYSELL_SHEET"),
        _out("NET_BUY_RATIO_L"),
        _out("BUY_RATIO_L"),
        _out("SELL_RATIO_L"),
        _out("ORDER_RATIO_L"),
    )

class TonglianDerL2TradeBMatrix(_TonglianDerL2Base):
    """通联 DER B 组: 主动买卖率、大单、委托方向自相关、孤立跟随、委托成交跨度长短 · 21 列。"""

    matrix_name = "ugreen_cn_eq_stock_tlder_1d_buy_active_rate"
    _group = "TradeB"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.l2_cagg.cli der --start <YYYYMMDD> --end <YYYYMMDD> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_tlder_1d_buy_active_rate")
    transform_desc = "OTV (ann==biz=交易日); 第二层逐股逐日日值 → 通联 DER B 组: 主动买卖率、大单、委托方向自相关、孤立跟随、委托成交跨度长短"
    derivation = INFO["BUY_ACTIVE_RATE"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["TradeB"])),)
    outputs = (
        _out("BUY_ACTIVE_RATE"),
        _out("ACTIVE_BUY_RATIO_INTRA"),
        _out("EARLY_BUY_SELL_RATIO"),
        _out("SELL_SUB_BUY"),
        _out("BIGBUY_BIGSELL_1P0"),
        _out("BIGBUY_1P0_AFO"),
        _out("BIG_B_BIG_S_1P0_AFO"),
        _out("BIG_B_BIG_S_1P0_BFC"),
        _out("LMS"),
        _out("RL_OBC_ORDER_RATIO"),
        _out("TRADE_IMB_FOLLOW"),
        _out("TRADE_IMB_ISOLATE"),
        _out("NET_INFLOW_L_RATIO_L"),
        _out("TOX"),
        _out("BB_SB_BS_LS"),
        _out("BB_SB_BS_SS"),
        _out("BB_SB_SS_LS"),
        _out("SB_SB_BS_LS_BFC"),
        _out("SB_SB_SS_LS"),
        _out("SHORT_B_LONG_S_1P0"),
        _out("BUY_RATIO_L_TRANS_O"),
    )

class TonglianDerL2SnapMatrix(_TonglianDerL2Base):
    """通联 DER 快照盘口 (失衡 / 压力 / 价差)、开盘集合竞价、涨跌停标记 · 24 列。"""

    matrix_name = "ugreen_cn_eq_stock_tlder_1d_oir"
    _group = "Snap"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.l2_cagg.cli der --start <YYYYMMDD> --end <YYYYMMDD> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_tlder_1d_oir")
    transform_desc = "OTV (ann==biz=交易日); 第二层逐股逐日日值 → 通联 DER 快照盘口 (失衡 / 压力 / 价差)、开盘集合竞价、涨跌停标记"
    derivation = INFO["OIR"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["Snap"])),)
    outputs = (
        _out("OIR"),
        _out("PRESSURE"),
        _out("PRSI"),
        _out("CPQSI"),
        _out("VOI"),
        _out("DEAL_AMOUNT_VOL"),
        _out("STAGE_TWO_CLOSE"),
        _out("STAGE_ONE_RET"),
        _out("STAGE_TWO_RET"),
        _out("LAST_MINUTE_RET"),
        _out("LAST_HALF_MINUTE_RET"),
        _out("JUMP_RET"),
        _out("OVERNIGHT_RET"),
        _out("STAGE_TWO_LEAVE_RATIO"),
        _out("VOLUME_RATIO_AUCTION"),
        _out("BEHAVIOR_SENTIMENT"),
        _out("LAST_QUARTER_MINUTE_RET"),
        _out("STAGE_TWO_LAST_UP"),
        _out("STAGE_ONE_COMMISSION"),
        _out("STAGE_TWO_COMMISSION"),
        _out("STAGE_ONE_UP_LIMIT"),
        _out("STAGE_ONE_DOWN_LIMIT"),
        _out("UP_LIMIT"),
        _out("DOWN_LIMIT"),
    )
