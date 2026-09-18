"""撤单的算法节拍与时间覆盖 matrix (owner: factor/panyue/gf_cancel_* 三个广发复现因子)。

上游 raw: ``.data/raw/derived/cn_eq_stock_l2_unknow_cancel_algomin/`` —— 每标的每日的
「有撤单动作的不同分钟格数」与「带容差整数秒撤单笔数」。它已是 date × symbol 日频面板,
每列一个 matrix, 机械 pivot, 不改语义。

产出 (MultiIndex(ann_date, biz_date) × symbol, ann == biz == 交易日):

- ``ugreen_cn_eq_stock_l2cancel_1d_active_min_order`` / ``_cancel``  当日有撤单动作的不同分钟格数 (按下单 / 撤单时刻)
- ``ugreen_cn_eq_stock_l2cancel_1d_algo_t10_le30``  间隔落在 N 秒 ±10 ms 内、且 ≤ 30 秒的撤单笔数 (+ ``_buy`` / ``_sell``)
- ``ugreen_cn_eq_stock_l2cancel_1d_algo_t10_le60``  同上放宽到 ≤ 60 秒 (对照口径, + ``_buy``)

★ 与既有 ``intsec01..30`` 的关系 —— 两者**不可互换**:

- ``intsec*`` 是「间隔恰好 = N×1000 ms, 无容差」; 本组是「N 秒 ±10 ms」。归档时间戳分辨率
  为 10 ms, 真实间隔恰好 N 秒的撤单在两个时刻各自落格后会散到 {N−10, N, N+10} 三格,
  无容差口径系统性漏掉约两成。±10 ms 是分辨率决定的窗口宽度, 不是调出来的参数。
- 无容差对照列 ``algo_t0_le30`` 与 ``sec_01..sec_30`` 之和**逐值相等** (2023-01-03 全截面
  4904 标的 100% 验证), 是两个数据集的交叉校验锚点; 它不单独建 matrix, 用 intsec 现有列即可。

★ 已知不可消除的残差: 真实间隔 N 秒 ±5 ms (本不是整数秒) 的笔也会被舍进同一格。整数秒尖峰
约为基线的 4–10 倍, 故窗口内约有一到两成杂质, 各标的大致同比例 —— 与广发因子库对账时表现为
秩相关 0.95 左右的系统性稀释, 调参数补不回来 (详见 factor/panyue/gf_cancel_spec_share/SPEC.md §4.4)。

★ ``active_min_*`` 与既有 ``minute`` (coh_minute) 无关: 后者是「撤单落在 5/10/15/20/30 分钟
整点的笔数」(计数), 本列是「出现过撤单的不同分钟数」(覆盖度)。

为什么不在这里做比值 (笔数 ÷ 分钟数 等): 分子分母怎么配是研究假设, 属于 factor.py,
matrix 层只承载可观测量, 让 align/standard 能审计假设本身。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW = "derived/cn_eq_stock_l2_unknow_cancel_algomin"
_RAW_REF = ".data/raw/" + _RAW
_UPSTREAM_NOTE = (
    "时间戳分辨率 10 ms; algo_* 为「间隔落在 N 秒 ±10 ms 内」, 窗口内含约一到两成非整数秒杂质 (不可剔除)",
    "上交所逐笔委托自 2021-07-23 起才有, 此前沪市标的整表缺失 (深市自 2020-01-02 起全量)",
    "12 天委托流缺口 (最大 2025-09-25 32.4%) 与 10 天缺 ETF 日清单见上游 "
    "cn_eq_stock_l2_unknow_cancel_pair README; 这些日的 algo_* 偏低",
    "active_min_* 的上限随交易时段与数据覆盖变化 (2020 年为 247, 2021 年起为 250), 不是固定常数",
)


class _L2CancelAlgominBase(BaseMatrix):
    """共享: 从 algomin 日频面板取一列 pivot 成 PIT matrix。子类只定 matrix_name + 列名。"""

    source = "ugreen"
    author = "panyue"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_algomin"
    scope = "A 股 + ETF, 2020-01-02 起 (沪市自 2021-07-23 起; ETF 自 2024 年进池)"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = _UPSTREAM_NOTE
    raw_column: str = ""            # 子类指定
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol")),)

    def build(self, ctx):
        col = self.raw_column
        df = ctx.sql(
            f"SELECT date, symbol, CAST({col} AS DOUBLE) AS v "
            f"FROM t WHERE {col} IS NOT NULL",
            t=_RAW,
        )
        return ctx.to_pit(df, symbol="symbol", value="v", ann_date="date")


class L2CancelActiveMinOrder(_L2CancelAlgominBase):
    """当日有撤单委托**下单**的不同分钟格数 — 撤单的时间覆盖度, 时间密度指标的分母。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_active_min_order"
    raw_column = "active_minutes_order"
    transform_desc = "取 raw 列 active_minutes_order (当日有撤单委托下单的不同分钟格数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "active_minutes_order")),)


class L2CancelActiveMinCancel(_L2CancelAlgominBase):
    """当日有撤单**发生**的不同分钟格数 — 同上但按撤单时刻落段, 比下单时刻口径少几格 (下单可在集合竞价)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_active_min_cancel"
    raw_column = "active_minutes_cancel"
    transform_desc = "取 raw 列 active_minutes_cancel (当日有撤单发生的不同分钟格数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "active_minutes_cancel")),)


class L2CancelAlgoT10Le30(_L2CancelAlgominBase):
    """算法节拍撤单笔数 (主口径): 间隔落在 N 秒 ±10 ms 内且 ≤ 30 秒。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_algo_t10_le30"
    raw_column = "algo_t10_le30"
    transform_desc = "取 raw 列 algo_t10_le30 (间隔落在 N 秒 ±10 ms 内且 ≤ 30 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "algo_t10_le30")),)


class L2CancelAlgoT10Le30Buy(_L2CancelAlgominBase):
    """算法节拍撤单笔数·买单 (主口径)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_algo_t10_le30_buy"
    raw_column = "algo_t10_le30_buy"
    transform_desc = "取 raw 列 algo_t10_le30_buy (同 algo_t10_le30 的买单部分) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "algo_t10_le30_buy")),)


class L2CancelAlgoT10Le30Sell(_L2CancelAlgominBase):
    """算法节拍撤单笔数·卖单 (主口径)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_algo_t10_le30_sell"
    raw_column = "algo_t10_le30_sell"
    transform_desc = "取 raw 列 algo_t10_le30_sell (同 algo_t10_le30 的卖单部分) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "algo_t10_le30_sell")),)


class L2CancelAlgoT10Le60(_L2CancelAlgominBase):
    """算法节拍撤单笔数 (对照口径, 上限放宽到 60 秒)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_algo_t10_le60"
    raw_column = "algo_t10_le60"
    transform_desc = "取 raw 列 algo_t10_le60 (间隔落在 N 秒 ±10 ms 内且 ≤ 60 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "algo_t10_le60")),)


class L2CancelAlgoT10Le60Buy(_L2CancelAlgominBase):
    """算法节拍撤单笔数·买单 (对照口径)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_algo_t10_le60_buy"
    raw_column = "algo_t10_le60_buy"
    transform_desc = "取 raw 列 algo_t10_le60_buy (同 algo_t10_le60 的买单部分) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "algo_t10_le60_buy")),)
