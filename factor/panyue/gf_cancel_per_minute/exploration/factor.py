"""
Factor: GFREP_CANCEL_PER_MINUTE
SPEC: factor/panyue/gf_cancel_per_minute/SPEC.md (v0.1.0)

Artifact commands: None by default (非模型类因子, 无 handle_artifacts)

复现对象: 广发因子库表 gf_factors.gf_factor_rel_count_per_active_minute。广发只给因子值
不给公式 (元表 gf_factor_info 124 条说明里没有这张表), 定义由逆向消融确定, 见 SPEC.4.4。

计算 (SPEC.4.1):
  因子 = 当日撤单总笔数 / 当日有撤单委托下单的不同分钟格数

★ 这个定义是**逐点精确解**, 不是"最贴近的候选" (SPEC.4.4②): 在 2021-08-02 / 2023-01-03 /
  2025-01-02 三日全截面 (4406 / 4898 / 5105 只) 上, 本式与广发真值**每一只每一位都相同**,
  截面秩相关 1.000000。改用撤单时刻落分钟格则逐点相等率掉到 2%。

★ 分母不是"撤单笔数"也不是"委托笔数", 是**时间覆盖度** —— 当天有多少个不同的分钟里
  发生过"后来被撤掉的委托"。它把"这只票一天里有多少时间在被交易"扣掉, 使因子度量的是
  单位活跃时间内的撤改强度, 而不是规模。上限随交易时段变化 (2020 年 247, 2021 年起 250)。

★ 方向是 low 不是 high (SPEC.4.5): 真值实测 IC −0.1057 / ICIR −2.4375, 低值做多。
  r43 跑真值时统一用了 high, 等于做多了最差的一组, 本 SPEC 已纠正 —— 复现版与真值重跑
  时两边都要用 low 才可对读。

★ 风格暴露是必测项而非诊断 (SPEC.7.2.2): 本因子是强度量, 与换手/流动性同源, 必须先排除
  "它只是市值或流动性的代理"这一解释。

前视: 只读 data 切片 (调用方已切到 bar 及之前); 无 shift(-k) / bfill; 无跨日窗口。
"""

from __future__ import annotations

import pandas as pd

from quant_core.factor import BaseFactor, Dependency

_MX = "ugreen_cn_eq_stock_l2cancel_1d_{}"
CANCELS = _MX.format("cancel_count")
MINUTES = _MX.format("active_min_order")
MIN_DENOM = 1.0             # SPEC.3 min_denom: 零活跃分钟 → 无强度可言, 置 NaN


def _bar(data: dict, field: str) -> pd.Series:
    """取当 bar 截面。window=1 时 data[field] 只有一行, 直接 iloc[-1]。"""
    return data[field].iloc[-1].astype("float64")


class Factor(BaseFactor):
    """每分钟撤单笔数 — 当日撤单总笔数 除以 当日有撤单委托下单的不同分钟格数。"""

    factor_code = "GFREP_CANCEL_PER_MINUTE"
    factor_name = "每分钟撤单笔数"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "当日撤单总笔数 除以 当日有撤单委托下单的不同分钟格数"
    origin = "research_replication"

    dependencies = (
        Dependency(CANCELS, window=1),
        Dependency(MINUTES, window=1),
    )

    def calc(self, data: dict) -> pd.Series:
        cancels, minutes = (_bar(data, f) for f in (CANCELS, MINUTES))
        return cancels / minutes.where(minutes >= MIN_DENOM)
