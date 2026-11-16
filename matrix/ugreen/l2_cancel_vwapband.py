"""撤单价相对日内 VWAP 的偏离分档 matrix (owner: factor/panyue/l2_cancel_rhythm 第三章 VWAP 组)。

上游 raw: ``.data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband/`` (4 时段 × 5 体量 × 8 偏离档 × 2 指标)。

用户 2026-09-17 提出的研究路径: 建日内 VWAP 线 → 挑出「VWAP 附近」的撤单 → 做成因子 → 回测。
这里把 8 个细档聚合成 5 个可用档 (附近 / 近邻 / 远离 / 高于 / 低于), 每档取全天与开盘 / 尾盘三个口径。

★ 消费端必读:
- 偏离 = (委托价 − **撤单时刻**的日内累计 VWAP) ÷ 该 VWAP; VWAP 取撤单时刻所在分钟**已收盘**的最后一根 bar, 无未来信息。
- 09:31 之前的撤单没有可用 VWAP (归 raw 的 `novwap` 档), **不进**这里的任何聚合档 —— 各档相加**小于**该时段该体量的全部撤单笔数。
- 市价 / 本方最优委托的委托价是占位价, 会落在最远的两档, 是量级口径。
- 时段按下单时刻划分; 沪市逐笔委托自 2021-07-23 起才有。
"""
from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW = "derived/cn_eq_stock_l2_unknow_cancel_vwapband"
_NOTE = (
    "偏离基于撤单时刻已收盘分钟 bar 的累计 VWAP, 无未来信息; 09:31 前撤单不进任何聚合档",
    "市价/本方最优委托的占位价会落在最远两档, 属量级口径",
    "时段按下单时刻划分, 体量按委托价×原始委托量分档",
    "沪市逐笔委托自 2021-07-23 起才有, 之前仅深市",
    "上游为本地 rsync 副本 .data/raw/derived (NAS 事实源待同步)",
)


class _Base(BaseMatrix):
    """共享: 从偏离分档表取若干列求和后 pivot 成 PIT matrix。"""

    source = "ugreen"
    author = "panyue"
    scope = "A 股 + ETF, 2020-01-02 起 (受上游 level2 加工覆盖限制)"
    frequency = "1d"
    known_limitations = _NOTE
    raw_table = _RAW
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_vwapband"
    cols: tuple[str, ...] = ()

    def build(self, ctx):
        expr = " + ".join(self.cols)
        df = ctx.sql(f"SELECT date, symbol, CAST(({expr}) AS DOUBLE) AS v FROM t", t=self.raw_table)
        return ctx.to_pit(df, symbol="symbol", value="v", ann_date="date")


class L2CancelVWTinyVwAtCnt(_Base):
    """全天小单 (<4 万) 委托价VWAP 附近 (±0.1%) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_vw_at_cnt"
    cols = ("auc_tiny_at_cnt", "open_tiny_at_cnt", "mid_tiny_at_cnt", "close_tiny_at_cnt")
    transform_desc = "偏离分档表 4 列求和: 全天小单 (<4 万) 委托价VWAP 附近 (±0.1%) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_at_cnt", "open_tiny_at_cnt", "mid_tiny_at_cnt", "close_tiny_at_cnt")),)


class L2CancelVWTinyVwAtAmt(_Base):
    """全天小单 (<4 万) 委托价VWAP 附近 (±0.1%) 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_vw_at_amt"
    cols = ("auc_tiny_at_amt", "open_tiny_at_amt", "mid_tiny_at_amt", "close_tiny_at_amt")
    transform_desc = "偏离分档表 4 列求和: 全天小单 (<4 万) 委托价VWAP 附近 (±0.1%) 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_at_amt", "open_tiny_at_amt", "mid_tiny_at_amt", "close_tiny_at_amt")),)


class L2CancelVWOpenTinyVwAtCnt(_Base):
    """开盘 9:30-10:00 小单 委托价VWAP 附近 (±0.1%) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_vw_at_cnt"
    cols = ("open_tiny_at_cnt",)
    transform_desc = "偏离分档表 1 列求和: 开盘 9:30-10:00 小单 委托价VWAP 附近 (±0.1%) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_at_cnt")),)


class L2CancelVWCloseTinyVwAtCnt(_Base):
    """尾盘 14:30-15:00 小单 委托价VWAP 附近 (±0.1%) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_vw_at_cnt"
    cols = ("close_tiny_at_cnt",)
    transform_desc = "偏离分档表 1 列求和: 尾盘 14:30-15:00 小单 委托价VWAP 附近 (±0.1%) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_at_cnt")),)


class L2CancelVWTinyVwNearCnt(_Base):
    """全天小单 (<4 万) 委托价VWAP 近邻 (±0.3%) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_vw_near_cnt"
    cols = ("auc_tiny_near_lo_cnt", "auc_tiny_at_cnt", "auc_tiny_near_hi_cnt", "open_tiny_near_lo_cnt", "open_tiny_at_cnt", "open_tiny_near_hi_cnt", "mid_tiny_near_lo_cnt", "mid_tiny_at_cnt", "mid_tiny_near_hi_cnt", "close_tiny_near_lo_cnt", "close_tiny_at_cnt", "close_tiny_near_hi_cnt")
    transform_desc = "偏离分档表 12 列求和: 全天小单 (<4 万) 委托价VWAP 近邻 (±0.3%) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_near_lo_cnt", "auc_tiny_at_cnt", "auc_tiny_near_hi_cnt", "open_tiny_near_lo_cnt", "open_tiny_at_cnt", "open_tiny_near_hi_cnt", "mid_tiny_near_lo_cnt", "mid_tiny_at_cnt", "mid_tiny_near_hi_cnt", "close_tiny_near_lo_cnt", "close_tiny_at_cnt", "close_tiny_near_hi_cnt")),)


class L2CancelVWTinyVwNearAmt(_Base):
    """全天小单 (<4 万) 委托价VWAP 近邻 (±0.3%) 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_vw_near_amt"
    cols = ("auc_tiny_near_lo_amt", "auc_tiny_at_amt", "auc_tiny_near_hi_amt", "open_tiny_near_lo_amt", "open_tiny_at_amt", "open_tiny_near_hi_amt", "mid_tiny_near_lo_amt", "mid_tiny_at_amt", "mid_tiny_near_hi_amt", "close_tiny_near_lo_amt", "close_tiny_at_amt", "close_tiny_near_hi_amt")
    transform_desc = "偏离分档表 12 列求和: 全天小单 (<4 万) 委托价VWAP 近邻 (±0.3%) 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_near_lo_amt", "auc_tiny_at_amt", "auc_tiny_near_hi_amt", "open_tiny_near_lo_amt", "open_tiny_at_amt", "open_tiny_near_hi_amt", "mid_tiny_near_lo_amt", "mid_tiny_at_amt", "mid_tiny_near_hi_amt", "close_tiny_near_lo_amt", "close_tiny_at_amt", "close_tiny_near_hi_amt")),)


class L2CancelVWOpenTinyVwNearCnt(_Base):
    """开盘 9:30-10:00 小单 委托价VWAP 近邻 (±0.3%) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_vw_near_cnt"
    cols = ("open_tiny_near_lo_cnt", "open_tiny_at_cnt", "open_tiny_near_hi_cnt")
    transform_desc = "偏离分档表 3 列求和: 开盘 9:30-10:00 小单 委托价VWAP 近邻 (±0.3%) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_near_lo_cnt", "open_tiny_at_cnt", "open_tiny_near_hi_cnt")),)


class L2CancelVWCloseTinyVwNearCnt(_Base):
    """尾盘 14:30-15:00 小单 委托价VWAP 近邻 (±0.3%) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_vw_near_cnt"
    cols = ("close_tiny_near_lo_cnt", "close_tiny_at_cnt", "close_tiny_near_hi_cnt")
    transform_desc = "偏离分档表 3 列求和: 尾盘 14:30-15:00 小单 委托价VWAP 近邻 (±0.3%) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_near_lo_cnt", "close_tiny_at_cnt", "close_tiny_near_hi_cnt")),)


class L2CancelVWTinyVwFarCnt(_Base):
    """全天小单 (<4 万) 委托价远离 VWAP (|偏离|>1%) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_vw_far_cnt"
    cols = ("auc_tiny_far_lo_cnt", "auc_tiny_far_hi_cnt", "open_tiny_far_lo_cnt", "open_tiny_far_hi_cnt", "mid_tiny_far_lo_cnt", "mid_tiny_far_hi_cnt", "close_tiny_far_lo_cnt", "close_tiny_far_hi_cnt")
    transform_desc = "偏离分档表 8 列求和: 全天小单 (<4 万) 委托价远离 VWAP (|偏离|>1%) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_far_lo_cnt", "auc_tiny_far_hi_cnt", "open_tiny_far_lo_cnt", "open_tiny_far_hi_cnt", "mid_tiny_far_lo_cnt", "mid_tiny_far_hi_cnt", "close_tiny_far_lo_cnt", "close_tiny_far_hi_cnt")),)


class L2CancelVWTinyVwFarAmt(_Base):
    """全天小单 (<4 万) 委托价远离 VWAP (|偏离|>1%) 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_vw_far_amt"
    cols = ("auc_tiny_far_lo_amt", "auc_tiny_far_hi_amt", "open_tiny_far_lo_amt", "open_tiny_far_hi_amt", "mid_tiny_far_lo_amt", "mid_tiny_far_hi_amt", "close_tiny_far_lo_amt", "close_tiny_far_hi_amt")
    transform_desc = "偏离分档表 8 列求和: 全天小单 (<4 万) 委托价远离 VWAP (|偏离|>1%) 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_far_lo_amt", "auc_tiny_far_hi_amt", "open_tiny_far_lo_amt", "open_tiny_far_hi_amt", "mid_tiny_far_lo_amt", "mid_tiny_far_hi_amt", "close_tiny_far_lo_amt", "close_tiny_far_hi_amt")),)


class L2CancelVWOpenTinyVwFarCnt(_Base):
    """开盘 9:30-10:00 小单 委托价远离 VWAP (|偏离|>1%) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_vw_far_cnt"
    cols = ("open_tiny_far_lo_cnt", "open_tiny_far_hi_cnt")
    transform_desc = "偏离分档表 2 列求和: 开盘 9:30-10:00 小单 委托价远离 VWAP (|偏离|>1%) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_far_lo_cnt", "open_tiny_far_hi_cnt")),)


class L2CancelVWCloseTinyVwFarCnt(_Base):
    """尾盘 14:30-15:00 小单 委托价远离 VWAP (|偏离|>1%) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_vw_far_cnt"
    cols = ("close_tiny_far_lo_cnt", "close_tiny_far_hi_cnt")
    transform_desc = "偏离分档表 2 列求和: 尾盘 14:30-15:00 小单 委托价远离 VWAP (|偏离|>1%) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_far_lo_cnt", "close_tiny_far_hi_cnt")),)


class L2CancelVWTinyVwAboveCnt(_Base):
    """全天小单 (<4 万) 委托价委托价高于 VWAP 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_vw_above_cnt"
    cols = ("auc_tiny_near_hi_cnt", "auc_tiny_mid_hi_cnt", "auc_tiny_far_hi_cnt", "open_tiny_near_hi_cnt", "open_tiny_mid_hi_cnt", "open_tiny_far_hi_cnt", "mid_tiny_near_hi_cnt", "mid_tiny_mid_hi_cnt", "mid_tiny_far_hi_cnt", "close_tiny_near_hi_cnt", "close_tiny_mid_hi_cnt", "close_tiny_far_hi_cnt")
    transform_desc = "偏离分档表 12 列求和: 全天小单 (<4 万) 委托价委托价高于 VWAP 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_near_hi_cnt", "auc_tiny_mid_hi_cnt", "auc_tiny_far_hi_cnt", "open_tiny_near_hi_cnt", "open_tiny_mid_hi_cnt", "open_tiny_far_hi_cnt", "mid_tiny_near_hi_cnt", "mid_tiny_mid_hi_cnt", "mid_tiny_far_hi_cnt", "close_tiny_near_hi_cnt", "close_tiny_mid_hi_cnt", "close_tiny_far_hi_cnt")),)


class L2CancelVWTinyVwAboveAmt(_Base):
    """全天小单 (<4 万) 委托价委托价高于 VWAP 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_vw_above_amt"
    cols = ("auc_tiny_near_hi_amt", "auc_tiny_mid_hi_amt", "auc_tiny_far_hi_amt", "open_tiny_near_hi_amt", "open_tiny_mid_hi_amt", "open_tiny_far_hi_amt", "mid_tiny_near_hi_amt", "mid_tiny_mid_hi_amt", "mid_tiny_far_hi_amt", "close_tiny_near_hi_amt", "close_tiny_mid_hi_amt", "close_tiny_far_hi_amt")
    transform_desc = "偏离分档表 12 列求和: 全天小单 (<4 万) 委托价委托价高于 VWAP 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_near_hi_amt", "auc_tiny_mid_hi_amt", "auc_tiny_far_hi_amt", "open_tiny_near_hi_amt", "open_tiny_mid_hi_amt", "open_tiny_far_hi_amt", "mid_tiny_near_hi_amt", "mid_tiny_mid_hi_amt", "mid_tiny_far_hi_amt", "close_tiny_near_hi_amt", "close_tiny_mid_hi_amt", "close_tiny_far_hi_amt")),)


class L2CancelVWOpenTinyVwAboveCnt(_Base):
    """开盘 9:30-10:00 小单 委托价委托价高于 VWAP 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_vw_above_cnt"
    cols = ("open_tiny_near_hi_cnt", "open_tiny_mid_hi_cnt", "open_tiny_far_hi_cnt")
    transform_desc = "偏离分档表 3 列求和: 开盘 9:30-10:00 小单 委托价委托价高于 VWAP 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_near_hi_cnt", "open_tiny_mid_hi_cnt", "open_tiny_far_hi_cnt")),)


class L2CancelVWCloseTinyVwAboveCnt(_Base):
    """尾盘 14:30-15:00 小单 委托价委托价高于 VWAP 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_vw_above_cnt"
    cols = ("close_tiny_near_hi_cnt", "close_tiny_mid_hi_cnt", "close_tiny_far_hi_cnt")
    transform_desc = "偏离分档表 3 列求和: 尾盘 14:30-15:00 小单 委托价委托价高于 VWAP 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_near_hi_cnt", "close_tiny_mid_hi_cnt", "close_tiny_far_hi_cnt")),)


class L2CancelVWTinyVwBelowCnt(_Base):
    """全天小单 (<4 万) 委托价委托价低于 VWAP 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_vw_below_cnt"
    cols = ("auc_tiny_far_lo_cnt", "auc_tiny_mid_lo_cnt", "auc_tiny_near_lo_cnt", "open_tiny_far_lo_cnt", "open_tiny_mid_lo_cnt", "open_tiny_near_lo_cnt", "mid_tiny_far_lo_cnt", "mid_tiny_mid_lo_cnt", "mid_tiny_near_lo_cnt", "close_tiny_far_lo_cnt", "close_tiny_mid_lo_cnt", "close_tiny_near_lo_cnt")
    transform_desc = "偏离分档表 12 列求和: 全天小单 (<4 万) 委托价委托价低于 VWAP 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_far_lo_cnt", "auc_tiny_mid_lo_cnt", "auc_tiny_near_lo_cnt", "open_tiny_far_lo_cnt", "open_tiny_mid_lo_cnt", "open_tiny_near_lo_cnt", "mid_tiny_far_lo_cnt", "mid_tiny_mid_lo_cnt", "mid_tiny_near_lo_cnt", "close_tiny_far_lo_cnt", "close_tiny_mid_lo_cnt", "close_tiny_near_lo_cnt")),)


class L2CancelVWTinyVwBelowAmt(_Base):
    """全天小单 (<4 万) 委托价委托价低于 VWAP 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_vw_below_amt"
    cols = ("auc_tiny_far_lo_amt", "auc_tiny_mid_lo_amt", "auc_tiny_near_lo_amt", "open_tiny_far_lo_amt", "open_tiny_mid_lo_amt", "open_tiny_near_lo_amt", "mid_tiny_far_lo_amt", "mid_tiny_mid_lo_amt", "mid_tiny_near_lo_amt", "close_tiny_far_lo_amt", "close_tiny_mid_lo_amt", "close_tiny_near_lo_amt")
    transform_desc = "偏离分档表 12 列求和: 全天小单 (<4 万) 委托价委托价低于 VWAP 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_far_lo_amt", "auc_tiny_mid_lo_amt", "auc_tiny_near_lo_amt", "open_tiny_far_lo_amt", "open_tiny_mid_lo_amt", "open_tiny_near_lo_amt", "mid_tiny_far_lo_amt", "mid_tiny_mid_lo_amt", "mid_tiny_near_lo_amt", "close_tiny_far_lo_amt", "close_tiny_mid_lo_amt", "close_tiny_near_lo_amt")),)


class L2CancelVWOpenTinyVwBelowCnt(_Base):
    """开盘 9:30-10:00 小单 委托价委托价低于 VWAP 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_vw_below_cnt"
    cols = ("open_tiny_far_lo_cnt", "open_tiny_mid_lo_cnt", "open_tiny_near_lo_cnt")
    transform_desc = "偏离分档表 3 列求和: 开盘 9:30-10:00 小单 委托价委托价低于 VWAP 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_far_lo_cnt", "open_tiny_mid_lo_cnt", "open_tiny_near_lo_cnt")),)


class L2CancelVWCloseTinyVwBelowCnt(_Base):
    """尾盘 14:30-15:00 小单 委托价委托价低于 VWAP 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_vw_below_cnt"
    cols = ("close_tiny_far_lo_cnt", "close_tiny_mid_lo_cnt", "close_tiny_near_lo_cnt")
    transform_desc = "偏离分档表 3 列求和: 尾盘 14:30-15:00 小单 委托价委托价低于 VWAP 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwapband", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_far_lo_cnt", "close_tiny_mid_lo_cnt", "close_tiny_near_lo_cnt")),)
