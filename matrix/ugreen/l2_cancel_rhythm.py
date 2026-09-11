"""l2_cancel_rhythm 因子的 12 个输入 matrix (owner: factor/panyue/l2_cancel_rhythm)。

上游 raw: ``.data/raw/ugreen/cn_eq_stock_l2_unknow_cancel_intsec/`` —— 每标的每日
「下单到撤单间隔恰好等于 N 秒」的撤单笔数 (N=1..30) + 当日委托/撤单总数。
它本身已是 date × symbol 日频面板, 每列一个 matrix, 机械 pivot, 不改语义。

产出 (MultiIndex(ann_date, biz_date) × symbol, ann == biz == 交易日, int64 → float64):

- ``ugreen_cn_eq_stock_l2cancel_1d_intsec01`` … ``intsec10``  间隔恰好 N 秒的撤单笔数
- ``ugreen_cn_eq_stock_l2cancel_1d_order_count``              当日委托总笔数 (占比分母)
- ``ugreen_cn_eq_stock_l2cancel_1d_cancel_count``             当日撤单总笔数 (诊断用)

★ 消费端必读 (来自 raw README「使用限制」):
- ``order_count`` 两市口径不同 (沪市只含进簿委托), 以它为分母的比率必须**分交易所**标准化
- 12 天委托流缺口日、10 天缺 ETF 日的清单在上游撤单对 README

为什么不在这里做聚合 (3 的倍数求和等): 「哪些秒归为一组」是研究假设, 属于 factor.py,
matrix 层只承载可观测量, 让 align/standard 能审计假设本身。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW = "ugreen/cn_eq_stock_l2_unknow_cancel_intsec"
_RAW_REF = ".data/raw/" + _RAW
_UPSTREAM_NOTE = (
    "order_count 两市口径不同: 沪市只含进簿委托 (主动方 91.5% 缺失), 深市全量; "
    "以其为分母的比率须分交易所标准化",
    "12 天委托流缺口 (最大 2025-09-25 32.4%) 与 10 天缺 ETF 日清单见上游 "
    "cn_eq_stock_l2_unknow_cancel_pair README",
    "时间戳分辨率 10 ms; 整数秒计数为间隔恰好 = N*1000 ms, 无容差",
)


class _L2CancelIntsecBase(BaseMatrix):
    """共享: 从 intsec 日频面板取一列 pivot 成 PIT matrix。子类只定 matrix_name + 列名。"""

    source = "ugreen"
    author = "panyue"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_intsec"
    scope = "A 股 + ETF, 2025-01-02 起 (受上游 level2 加工覆盖限制)"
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


class L2CancelIntsec01(_L2CancelIntsecBase):
    """间隔恰好 1 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_intsec01"
    raw_column = "sec_01"
    transform_desc = "取 raw 列 sec_01 (间隔恰好 1 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "sec_01")),)


class L2CancelIntsec02(_L2CancelIntsecBase):
    """间隔恰好 2 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_intsec02"
    raw_column = "sec_02"
    transform_desc = "取 raw 列 sec_02 (间隔恰好 2 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "sec_02")),)


class L2CancelIntsec03(_L2CancelIntsecBase):
    """间隔恰好 3 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_intsec03"
    raw_column = "sec_03"
    transform_desc = "取 raw 列 sec_03 (间隔恰好 3 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "sec_03")),)


class L2CancelIntsec04(_L2CancelIntsecBase):
    """间隔恰好 4 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_intsec04"
    raw_column = "sec_04"
    transform_desc = "取 raw 列 sec_04 (间隔恰好 4 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "sec_04")),)


class L2CancelIntsec05(_L2CancelIntsecBase):
    """间隔恰好 5 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_intsec05"
    raw_column = "sec_05"
    transform_desc = "取 raw 列 sec_05 (间隔恰好 5 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "sec_05")),)


class L2CancelIntsec06(_L2CancelIntsecBase):
    """间隔恰好 6 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_intsec06"
    raw_column = "sec_06"
    transform_desc = "取 raw 列 sec_06 (间隔恰好 6 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "sec_06")),)


class L2CancelIntsec07(_L2CancelIntsecBase):
    """间隔恰好 7 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_intsec07"
    raw_column = "sec_07"
    transform_desc = "取 raw 列 sec_07 (间隔恰好 7 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "sec_07")),)


class L2CancelIntsec08(_L2CancelIntsecBase):
    """间隔恰好 8 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_intsec08"
    raw_column = "sec_08"
    transform_desc = "取 raw 列 sec_08 (间隔恰好 8 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "sec_08")),)


class L2CancelIntsec09(_L2CancelIntsecBase):
    """间隔恰好 9 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_intsec09"
    raw_column = "sec_09"
    transform_desc = "取 raw 列 sec_09 (间隔恰好 9 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "sec_09")),)


class L2CancelIntsec10(_L2CancelIntsecBase):
    """间隔恰好 10 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_intsec10"
    raw_column = "sec_10"
    transform_desc = "取 raw 列 sec_10 (间隔恰好 10 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "sec_10")),)


class L2CancelOrderCount(_L2CancelIntsecBase):
    """当日委托总笔数 —— 占比因子的分母。★ 沪市只含进簿委托, 分母口径两市不同。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_order_count"
    raw_column = "order_count"
    transform_desc = "取 raw 列 order_count (当日委托总笔数, 源自 order_daily.orders) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "order_count")),)


class L2CancelCancelCount(_L2CancelIntsecBase):
    """当日撤单总笔数 (含间隔 > 60 s 的), 诊断 / 备用分母。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_cancel_count"
    raw_column = "cancels_total"
    transform_desc = "取 raw 列 cancels_total (当日全部撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "cancels_total")),)
