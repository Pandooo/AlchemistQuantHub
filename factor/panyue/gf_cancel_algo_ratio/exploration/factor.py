"""
Factor: GFREP_CANCEL_ALGO_RATIO
SPEC: factor/panyue/gf_cancel_algo_ratio/SPEC.md (v0.1.0)

Artifact commands: None by default (非模型类因子, 无 handle_artifacts)

复现对象: 广发因子库表 gf_factors.gf_factor_buy_cancel_algo_ratio。广发只给因子值不给公式
(元表 gf_factor_info 124 条说明里没有这张表), 定义由逆向消融确定, 见 SPEC.4.4。

计算 (SPEC.4.1):
  因子 = Σ(近10日 买单算法撤单笔数) / Σ(近10日 买单撤单笔数)

★ 是"和之比"不是"比之和" (SPEC.4.4③): Σ A / Σ B ≠ mean(A_s/B_s)。前者按撤单笔数加权,
  实测更贴真值 (0.9630 对 0.9570); 经济上也更合理 —— 撤单只有 3 笔的日子不该与有 3000 笔
  的日子等权。代码里必须先各自 sum 再相除。

★ 10 日累计是因子定义的一部分, 不是后处理 (SPEC.7.2.1): 回测层不得再平滑。
  窗口由逆向消融选出且**单峰** —— 8 日 0.9531 / 10 日 0.9630 / 12 日 0.9569, 不累计只有
  0.8483。发现线索是真值的日间自相关 0.9890, 显著高于同批另两张表 (0.8225 / 0.9039)。

★ 容差 ±10ms 与姊妹因子 gf_cancel_spec_share 完全同构 (SPEC.4.4②), 同样的单调穿零行为:
  无容差 −0.0320 (少数), ±10ms +0.0064 (归零), ±20ms +0.0310 (多数)。选点判据是值偏离。
  两个因子落在同一套整数秒定义上, 本身是定义找对了的旁证。

★ 只看买方: 分子分母都取买单 (SPEC.4.4①)。买单撤改反映建仓意图的反复试探, 卖方撤单更多
  与持仓了结和风控相关, 噪声不同源。

★ 方向 high (SPEC.4.5): 真值 r43 实测 IC +0.0442 / ICIR +1.2099 / 多头端 G10 /
  多头绝对年化 +20.47%, 方向明确。

前视: 只读 data 切片 (调用方已切到 bar 及之前, 切片右端即当 bar); 累计的是 t-9…t,
无 shift(-k) / bfill; 窗口暖机不足时输出 NaN, 不用未来日补足。
"""

from __future__ import annotations

import pandas as pd

from quant_core.factor import BaseFactor, Dependency

_MX = "ugreen_cn_eq_stock_l2cancel_1d_{}"
ALGO_BUY = _MX.format("algo_t10_le30_buy")
CANCEL_BUY = _MX.format("cancel_count_buy")
WINDOW = 10                 # SPEC.3 window: 逆向消融单峰 (8/12 均更低)
MIN_PERIODS = 5             # SPEC.3 min_periods: 窗口一半, 用于起点与长期停牌
MIN_DENOM = 1.0             # 累计买单撤单为 0 → 无占比可言, 置 NaN


class Factor(BaseFactor):
    """买单算法撤单占比·10日 — 近10日累计买单算法撤单笔数 除以 近10日累计买单撤单笔数。"""

    factor_code = "GFREP_CANCEL_ALGO_RATIO"
    factor_name = "买单算法撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "近10个交易日累计的买单算法撤单笔数 除以 近10个交易日累计的买单撤单笔数"
    origin = "research_replication"

    dependencies = (
        Dependency(ALGO_BUY, window=WINDOW),
        Dependency(CANCEL_BUY, window=WINDOW),
    )

    def calc(self, data: dict) -> pd.Series:
        # data[field] 是 WINDOW 行 × 标的 的 DataFrame, 右端即当 bar
        algo = data[ALGO_BUY].astype("float64")
        cancel = data[CANCEL_BUY].astype("float64")
        # 先各自沿日期轴累计, 再相除 (SPEC.4.5: 不是 (algo/cancel).mean())
        num = algo.sum(axis=0, min_count=MIN_PERIODS)
        den = cancel.sum(axis=0, min_count=MIN_PERIODS)
        return num / den.where(den >= MIN_DENOM)
