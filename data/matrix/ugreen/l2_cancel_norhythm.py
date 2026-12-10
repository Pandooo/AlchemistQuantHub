"""节拍 vs 非节拍 对照 matrix (owner: factor/panyue/l2_cancel_rhythm 第三章反证)。

上游 raw: ``.data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm/`` (80 列 = 4 时段 × 5 体量 × 4 指标)。

为什么建这批: 第三章的结论是「节拍越清晰的因子, 域依赖越强、风格载荷越重」, 而全场第一名
(开盘减尾盘小单撤单 ÷ 全天小单撤单) 根本不含节拍条件。用户 2026-09-17 提出反证法 ——
把 10 秒内**不落在任何节拍点 ±10 ms 邻域**的撤单单独拿出来做成因子, 与节拍版同口径对照:
若非节拍版表现相当或更好, 说明信息不在节拍上, 节拍背后是流动性供给行为 (beta) 而非 alpha。

★ 消费端必读:
- 节拍点 = 250 ms 的整数倍 (整数秒 / 半秒 / 四分之一秒), 容差 ±10 ms (广发口径); 只统计存活时间在 [1 秒, 10 秒] 的撤单。
- 按刻度算节拍只占该区间的 12%, 非节拍占 88%; 实际开盘小单里节拍约占 30%, 这个超出就是第一章的节拍凸起。
- 与 sessband 的节拍族口径不同 (那边精确落格无容差), 两表的节拍笔数不可逐值比。
- 时段按**下单时刻**划分; 体量按委托价 × 原始委托量分档 (占位价问题见 sessrhythm 说明)。
- 沪市逐笔委托自 2021-07-23 起才有, 之前仅深市, 截面构成中途扩张。
"""
from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW = "derived/cn_eq_stock_l2_unknow_cancel_norhythm"
_NOTE = (
    "节拍点 = 250 ms 整数倍 (整数秒/半秒/四分之一秒), 容差 ±10 ms; 只含存活 [1 秒, 10 秒] 的撤单",
    "与 sessband 的精确落格节拍族口径不同, 两边节拍笔数不可逐值比",
    "时段按下单时刻划分, 体量按委托价×原始委托量分档",
    "沪市逐笔委托自 2021-07-23 起才有, 之前仅深市",
    "上游为本地 rsync 副本 .data/raw/derived (NAS 事实源待同步)",
)
_SESS = ("auc", "open", "mid", "close")


class _Base(BaseMatrix):
    """共享: 从非节拍表取若干列求和后 pivot 成 PIT matrix。"""

    source = "ugreen"
    author = "panyue"
    scope = "A 股 + ETF, 2020-01-02 起 (受上游 level2 加工覆盖限制)"
    frequency = "1d"
    known_limitations = _NOTE
    raw_table = _RAW
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_norhythm"
    cols: tuple[str, ...] = ()

    def build(self, ctx):
        expr = " + ".join(self.cols)
        df = ctx.sql(f"SELECT date, symbol, CAST(({expr}) AS DOUBLE) AS v FROM t", t=self.raw_table)
        return ctx.to_pit(df, symbol="symbol", value="v", ann_date="date")


class L2CancelNRTinyNorhyCnt(_Base):
    """全天小单 (<4 万) 10 秒内非节拍撤单的撤单笔数 (四时段合计)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_norhy_cnt"
    cols = ("auc_tiny_norhy", "open_tiny_norhy", "mid_tiny_norhy", "close_tiny_norhy")
    transform_desc = "非节拍表 4 列求和: 全天小单 (<4 万) 10 秒内非节拍撤单的撤单笔数 (四时段合计)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_norhy", "open_tiny_norhy", "mid_tiny_norhy", "close_tiny_norhy")),)


class L2CancelNROpenTinyNorhyCnt(_Base):
    """开盘 9:30-10:00 小单 (<4 万) 10 秒内非节拍撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_norhy_cnt"
    cols = ("open_tiny_norhy",)
    transform_desc = "非节拍表 1 列求和: 开盘 9:30-10:00 小单 (<4 万) 10 秒内非节拍撤单的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_norhy")),)


class L2CancelNRCloseTinyNorhyCnt(_Base):
    """尾盘 14:30-15:00 小单 (<4 万) 10 秒内非节拍撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_norhy_cnt"
    cols = ("close_tiny_norhy",)
    transform_desc = "非节拍表 1 列求和: 尾盘 14:30-15:00 小单 (<4 万) 10 秒内非节拍撤单的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_norhy")),)


class L2CancelNRTinyNorhyAmt(_Base):
    """全天小单 (<4 万) 10 秒内非节拍撤单的被撤订单委托金额 (元) (四时段合计)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_norhy_amt"
    cols = ("auc_tiny_norhyamt", "open_tiny_norhyamt", "mid_tiny_norhyamt", "close_tiny_norhyamt")
    transform_desc = "非节拍表 4 列求和: 全天小单 (<4 万) 10 秒内非节拍撤单的被撤订单委托金额 (元) (四时段合计)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_norhyamt", "open_tiny_norhyamt", "mid_tiny_norhyamt", "close_tiny_norhyamt")),)


class L2CancelNROpenTinyNorhyAmt(_Base):
    """开盘 9:30-10:00 小单 (<4 万) 10 秒内非节拍撤单的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_norhy_amt"
    cols = ("open_tiny_norhyamt",)
    transform_desc = "非节拍表 1 列求和: 开盘 9:30-10:00 小单 (<4 万) 10 秒内非节拍撤单的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_norhyamt")),)


class L2CancelNRCloseTinyNorhyAmt(_Base):
    """尾盘 14:30-15:00 小单 (<4 万) 10 秒内非节拍撤单的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_norhy_amt"
    cols = ("close_tiny_norhyamt",)
    transform_desc = "非节拍表 1 列求和: 尾盘 14:30-15:00 小单 (<4 万) 10 秒内非节拍撤单的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_norhyamt")),)


class L2CancelNRTinyRhyCnt(_Base):
    """全天小单 (<4 万) 10 秒内节拍撤单的撤单笔数 (四时段合计)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_rhy_cnt"
    cols = ("auc_tiny_rhy", "open_tiny_rhy", "mid_tiny_rhy", "close_tiny_rhy")
    transform_desc = "非节拍表 4 列求和: 全天小单 (<4 万) 10 秒内节拍撤单的撤单笔数 (四时段合计)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_rhy", "open_tiny_rhy", "mid_tiny_rhy", "close_tiny_rhy")),)


class L2CancelNROpenTinyRhyCnt(_Base):
    """开盘 9:30-10:00 小单 (<4 万) 10 秒内节拍撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_rhy_cnt"
    cols = ("open_tiny_rhy",)
    transform_desc = "非节拍表 1 列求和: 开盘 9:30-10:00 小单 (<4 万) 10 秒内节拍撤单的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_rhy")),)


class L2CancelNRCloseTinyRhyCnt(_Base):
    """尾盘 14:30-15:00 小单 (<4 万) 10 秒内节拍撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_rhy_cnt"
    cols = ("close_tiny_rhy",)
    transform_desc = "非节拍表 1 列求和: 尾盘 14:30-15:00 小单 (<4 万) 10 秒内节拍撤单的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_rhy")),)


class L2CancelNRTinyRhyAmt(_Base):
    """全天小单 (<4 万) 10 秒内节拍撤单的被撤订单委托金额 (元) (四时段合计)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_rhy_amt"
    cols = ("auc_tiny_rhyamt", "open_tiny_rhyamt", "mid_tiny_rhyamt", "close_tiny_rhyamt")
    transform_desc = "非节拍表 4 列求和: 全天小单 (<4 万) 10 秒内节拍撤单的被撤订单委托金额 (元) (四时段合计)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_rhyamt", "open_tiny_rhyamt", "mid_tiny_rhyamt", "close_tiny_rhyamt")),)


class L2CancelNROpenTinyRhyAmt(_Base):
    """开盘 9:30-10:00 小单 (<4 万) 10 秒内节拍撤单的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_rhy_amt"
    cols = ("open_tiny_rhyamt",)
    transform_desc = "非节拍表 1 列求和: 开盘 9:30-10:00 小单 (<4 万) 10 秒内节拍撤单的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_rhyamt")),)


class L2CancelNRCloseTinyRhyAmt(_Base):
    """尾盘 14:30-15:00 小单 (<4 万) 10 秒内节拍撤单的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_rhy_amt"
    cols = ("close_tiny_rhyamt",)
    transform_desc = "非节拍表 1 列求和: 尾盘 14:30-15:00 小单 (<4 万) 10 秒内节拍撤单的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_norhythm", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_rhyamt")),)
