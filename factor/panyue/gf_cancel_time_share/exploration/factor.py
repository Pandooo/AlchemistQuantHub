"""
Factor: GFREP_CANCEL_TIME_SHARE (主口径) + GFREP_CANCEL_TIME_SHARE_CONT (对照口径)
SPEC: factor/panyue/gf_cancel_time_share/SPEC.md (v0.1.0)

Artifact commands: None by default (非模型类因子, 无 handle_artifacts)

复现对象: 广发因子库表 gf_factors.gf_factor_time_close_minus_open_count_share。
广发只给因子值不给公式 (元表 gf_factor_info 124 条说明里没有这张表), 定义由逆向消融
确定 —— 每个候选与广发真值逐日做截面秩相关, 见 SPEC.4.4。

计算 (SPEC.4.1), 时段按**下单时刻**落段:
  主口径 V3   = [ 尾盘笔数 − 集合竞价笔数 − 开盘笔数 ] / 全天笔数(含集合竞价)
  对照口径 V1 = [ 尾盘笔数 − 开盘笔数 ]              / 连续竞价笔数(不含集合竞价)

★ 为什么主口径把集合竞价算进"开盘"一侧 (SPEC.4.4②): 两者的截面秩相关差别很小
  (V3 中位 0.9942 vs V1 0.9880), 但**因子值本身的系统偏离**差一个数量级 ——
  V3 相对真值的偏离中位 +0.0024, V1 是 +0.0124。把集合竞价并入开盘一侧, 水平几乎
  完全对上, 这是"广发也这么分段"的直接证据。V1 作为对照类保留, 由 r1 回测判定
  两者结论是否一致。

★ 不做标准化 (SPEC.7.2.1): 分组与 IC 都是秩口径, z-score 不改变任何结论; 而广发真值
  在 r43–r46 是原始值直接入回测的, 不做才是与对照组同处理。

前视: 只读 data 切片 (调用方已切到 bar 及之前); 无 shift(-k) / bfill; 无跨日窗口。
"""

from __future__ import annotations

import pandas as pd

from quant_core.factor import BaseFactor, Dependency

_MX = "ugreen_cn_eq_stock_l2cancel_1d_{}"
AUC, OPEN, MID, CLOSE = (_MX.format(x) for x in ("auc_cnt", "open_cnt", "mid_cnt", "close_cnt"))
MIN_DENOM = 1.0             # SPEC.3 min_denom: 全天零撤单 → 无占比可言, 置 NaN


def _bar(data: dict, field: str) -> pd.Series:
    """取当 bar 截面。window=1 时 data[field] 只有一行, 直接 iloc[-1]。"""
    return data[field].iloc[-1].astype("float64")


class Factor(BaseFactor):
    """撤单时段占比差·尾盘减开盘 — 尾盘半小时撤单笔数占全天比 减 开盘段(含集合竞价)占全天比。"""

    factor_code = "GFREP_CANCEL_TIME_SHARE"
    factor_name = "撤单时段占比差·尾盘减开盘"
    author = "panyue"
    version = "0.1.1"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘半小时撤单笔数占全天比 减去 开盘段(含集合竞价)撤单笔数占全天比, 时段按下单时刻划分"
    origin = "research_replication"

    dependencies = (
        Dependency(AUC, window=1),
        Dependency(OPEN, window=1),
        Dependency(MID, window=1),
        Dependency(CLOSE, window=1),
    )

    def calc(self, data: dict) -> pd.Series:
        auc, op, mid, cl = (_bar(data, f) for f in (AUC, OPEN, MID, CLOSE))
        total = auc + op + mid + cl
        return (cl - auc - op) / total.where(total >= MIN_DENOM)


class FactorCont(BaseFactor):
    """撤单时段占比差·尾盘减开盘·仅连续竞价 — 对照口径: 开盘段与分母都不含集合竞价 (SPEC.4.4② 的 V1)。"""

    factor_code = "GFREP_CANCEL_TIME_SHARE_CONT"
    factor_name = "撤单时段占比差·尾盘减开盘·仅连续竞价"
    author = "panyue"
    version = "0.1.1"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘半小时撤单笔数占连续竞价全天比 减去 开盘半小时同口径比, 分母不含集合竞价"
    origin = "research_replication"

    dependencies = (
        Dependency(OPEN, window=1),
        Dependency(MID, window=1),
        Dependency(CLOSE, window=1),
    )

    def calc(self, data: dict) -> pd.Series:
        op, mid, cl = (_bar(data, f) for f in (OPEN, MID, CLOSE))
        total = op + mid + cl
        return (cl - op) / total.where(total >= MIN_DENOM)
