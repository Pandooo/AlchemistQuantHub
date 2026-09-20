"""
Factor: GFREP_CANCEL_SPEC_SHARE (主口径) + GFREP_CANCEL_SPEC_SHARE_LE60 (对照口径)
SPEC: factor/panyue/gf_cancel_spec_share/SPEC.md (v0.1.0)

Artifact commands: None by default (非模型类因子, 无 handle_artifacts)

复现对象: 广发因子库表 gf_factors.gf_factor_spec_share_within_normal_count。广发只给因子值
不给公式 (元表 gf_factor_info 124 条说明里没有这张表), 定义由逆向消融确定, 见 SPEC.4.4。

计算 (SPEC.4.1):
  主口径  = 间隔落在整数秒 ±10ms 内且 ≤30 秒的撤单笔数 / 当日全部撤单笔数
  对照口径= 同上但间隔上限放宽到 60 秒

★ "特殊"就是整数秒 (SPEC.4.4①②): 算法下单程序"挂 N 秒没成交就撤", 使撤单存活时长精确
  落在整数秒上, 实测尖峰是邻域基线的 4.3–10.8 倍。250 个候选字段 × 19 个分母的全组合扫描
  里这一族排第一。**判定必须用间隔而不是时刻** —— 撤单时刻落整秒的口径秩相关只有
  0.34 / 0.04 / −0.16 (三年), 完全判负: 算法是"挂 N 秒后撤", 不是"每到整秒轮询一次"。

★ 容差 ±10ms 是分辨率决定的, 不是调出来的 (SPEC.4.4③): 归档时间戳分辨率就是 10 ms,
  真实间隔恰好 N 秒的撤单, 两个时刻各自落格后会散到 {N−10, N, N+10} 三格。证据是值偏离
  的单调穿零 —— 无容差 −0.0344 (少数), ±10ms +0.0032 (归零), ±20ms +0.0264 (多数)。
  选点判据是值偏离而非秩相关: ±20ms 的秩相关略高 (0.9489 vs 0.9455) 但偏离大一个数量级,
  这与姊妹因子 gf_cancel_time_share SPEC.4.4② 的判据一致。

★ 约 5% 的秩相关缺口不可消除 (SPEC.4.4④): 真实间隔 N 秒 ±5ms (本不是整数秒) 的笔也会被
  舍进同一格, 窗口内稳定混入一到两成杂质。残差在横截面上几乎不随标的规模变化
  (相对误差 16.3% → 12.9%), 时间上也平稳 (2023 全年逐月 0.934–0.957) —— 排除了随机误判,
  坐实是分辨率差异。继续放宽容差只会让偏离恶化而不改善排序, 属过拟合逆向, 已停止追
  (用户 2026-09-16 裁定接受, A1 目标下调为 0.94)。

★ 方向未定 (SPEC.4.5): 本表真值从未回测过, r1 先用 high 跑, 由实测 IC 符号决定终值。
  **不从姊妹因子外推** —— 同族内 gf_cancel_algo_ratio 的 IC 为正、gf_cancel_per_minute 为负。

前视: 只读 data 切片 (调用方已切到 bar 及之前); 无 shift(-k) / bfill; 无跨日窗口。
"""

from __future__ import annotations

import pandas as pd

from quant_core.factor import BaseFactor, Dependency

_MX = "ugreen_cn_eq_stock_l2cancel_1d_{}"
ALGO_30 = _MX.format("algo_t10_le30")
ALGO_60 = _MX.format("algo_t10_le60")
CANCELS = _MX.format("cancel_count")
MIN_DENOM = 1.0             # SPEC.3: 全天零撤单 → 无占比可言, 置 NaN


def _bar(data: dict, field: str) -> pd.Series:
    """取当 bar 截面。window=1 时 data[field] 只有一行, 直接 iloc[-1]。"""
    return data[field].iloc[-1].astype("float64")


class Factor(BaseFactor):
    """算法撤单占比 — 整数秒(±10ms)且 ≤30 秒的撤单笔数 占 当日全部撤单笔数的比例。"""

    factor_code = "GFREP_CANCEL_SPEC_SHARE"
    factor_name = "算法撤单占比"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "间隔落在整数秒(±10ms)且不超过30秒的撤单笔数 占 当日全部撤单笔数的比例"
    origin = "research_replication"

    dependencies = (
        Dependency(ALGO_30, window=1),
        Dependency(CANCELS, window=1),
    )

    def calc(self, data: dict) -> pd.Series:
        algo, total = (_bar(data, f) for f in (ALGO_30, CANCELS))
        return algo / total.where(total >= MIN_DENOM)


class FactorLe60(BaseFactor):
    """算法撤单占比·60秒口径 — 对照口径 (SPEC.4.4③): 间隔上限放宽到 60 秒。"""

    factor_code = "GFREP_CANCEL_SPEC_SHARE_LE60"
    factor_name = "算法撤单占比·60秒口径"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "间隔落在整数秒(±10ms)且不超过60秒的撤单笔数 占 当日全部撤单笔数的比例"
    origin = "research_replication"

    dependencies = (
        Dependency(ALGO_60, window=1),
        Dependency(CANCELS, window=1),
    )

    def calc(self, data: dict) -> pd.Series:
        algo, total = (_bar(data, f) for f in (ALGO_60, CANCELS))
        return algo / total.where(total >= MIN_DENOM)
