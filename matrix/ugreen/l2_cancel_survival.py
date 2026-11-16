"""撤单存活时长分档 matrix (owner: factor/panyue/l2_cancel_rhythm 第三章时长定位)。

上游 raw: ``.data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival/`` (4 时段 × 5 体量 × 7 时长档 × 2 指标)。

为什么建这批 (用户 2026-09-17 指定): 第三章四域最稳的因子是 (开盘小单撤单 − 尾盘小单撤单) ÷ 全天小单撤单笔数。
把 [1,10] 秒切成节拍 / 非节拍后信息大幅流失, 剔掉整个 [1,10] 秒反而更强 (四域最小 +11.8% → +14.2%) ——
但「其余」是 <1 秒与 >10 秒的混合桶, **从混合桶推不出是哪一段在起作用**。这批 matrix 把七个时长档
各自做成因子, 同一构造并排, 才能定位信息在哪个时长段。

★ 消费端必读:
- 时长档左闭右开: <1 秒 / 1–10 秒 / 10–30 秒 / 30–60 秒 / 1–10 分 / 10–30 分 / ≥30 分; 七档笔数相加 = 该时段该体量的全部撤单笔数 (已逐日对账, 差 0)。
- 时段按**下单时刻**划分; 体量按委托价 × 原始委托量分档 (占位价问题见 sessrhythm 说明)。
- 沪市逐笔委托自 2021-07-23 起才有, 之前仅深市, 截面构成中途扩张。
"""
from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW = "derived/cn_eq_stock_l2_unknow_cancel_survival"
_NOTE = (
    "时长档左闭右开; 七档相加 = 该时段该体量的全部撤单笔数 (逐日对账差 0)",
    "时段按下单时刻划分, 体量按委托价×原始委托量分档",
    "沪市逐笔委托自 2021-07-23 起才有, 之前仅深市",
    "上游为本地 rsync 副本 .data/raw/derived (NAS 事实源待同步)",
)


class _Base(BaseMatrix):
    """共享: 从存活时长表取若干列求和后 pivot 成 PIT matrix。"""

    source = "ugreen"
    author = "panyue"
    scope = "A 股 + ETF, 2020-01-02 起 (受上游 level2 加工覆盖限制)"
    frequency = "1d"
    known_limitations = _NOTE
    raw_table = _RAW
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_survival"
    cols: tuple[str, ...] = ()

    def build(self, ctx):
        expr = " + ".join(self.cols)
        df = ctx.sql(f"SELECT date, symbol, CAST(({expr}) AS DOUBLE) AS v FROM t", t=self.raw_table)
        return ctx.to_pit(df, symbol="symbol", value="v", ann_date="date")


class L2CancelSVTinyLt1sCnt(_Base):
    """全天小单 (<4 万) 存活时长 <1秒 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_lt1s_cnt"
    cols = ("auc_tiny_lt1s_cnt", "open_tiny_lt1s_cnt", "mid_tiny_lt1s_cnt", "close_tiny_lt1s_cnt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 <1秒 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_lt1s_cnt", "open_tiny_lt1s_cnt", "mid_tiny_lt1s_cnt", "close_tiny_lt1s_cnt")),)


class L2CancelSVOpenTinyLt1sCnt(_Base):
    """开盘 9:30-10:00 小单 存活时长 <1秒 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_lt1s_cnt"
    cols = ("open_tiny_lt1s_cnt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 <1秒 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_lt1s_cnt")),)


class L2CancelSVCloseTinyLt1sCnt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 <1秒 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_lt1s_cnt"
    cols = ("close_tiny_lt1s_cnt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 <1秒 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_lt1s_cnt")),)


class L2CancelSVTinyS110Cnt(_Base):
    """全天小单 (<4 万) 存活时长 1–10秒 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_cnt"
    cols = ("auc_tiny_s1_10_cnt", "open_tiny_s1_10_cnt", "mid_tiny_s1_10_cnt", "close_tiny_s1_10_cnt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 1–10秒 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s1_10_cnt", "open_tiny_s1_10_cnt", "mid_tiny_s1_10_cnt", "close_tiny_s1_10_cnt")),)


class L2CancelSVOpenTinyS110Cnt(_Base):
    """开盘 9:30-10:00 小单 存活时长 1–10秒 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s1_10_cnt"
    cols = ("open_tiny_s1_10_cnt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 1–10秒 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s1_10_cnt")),)


class L2CancelSVCloseTinyS110Cnt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 1–10秒 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s1_10_cnt"
    cols = ("close_tiny_s1_10_cnt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 1–10秒 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_s1_10_cnt")),)


class L2CancelSVTinyS1030Cnt(_Base):
    """全天小单 (<4 万) 存活时长 10–30秒 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_s10_30_cnt"
    cols = ("auc_tiny_s10_30_cnt", "open_tiny_s10_30_cnt", "mid_tiny_s10_30_cnt", "close_tiny_s10_30_cnt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 10–30秒 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s10_30_cnt", "open_tiny_s10_30_cnt", "mid_tiny_s10_30_cnt", "close_tiny_s10_30_cnt")),)


class L2CancelSVOpenTinyS1030Cnt(_Base):
    """开盘 9:30-10:00 小单 存活时长 10–30秒 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s10_30_cnt"
    cols = ("open_tiny_s10_30_cnt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 10–30秒 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s10_30_cnt")),)


class L2CancelSVCloseTinyS1030Cnt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 10–30秒 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s10_30_cnt"
    cols = ("close_tiny_s10_30_cnt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 10–30秒 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_s10_30_cnt")),)


class L2CancelSVTinyS3060Cnt(_Base):
    """全天小单 (<4 万) 存活时长 30–60秒 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_s30_60_cnt"
    cols = ("auc_tiny_s30_60_cnt", "open_tiny_s30_60_cnt", "mid_tiny_s30_60_cnt", "close_tiny_s30_60_cnt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 30–60秒 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s30_60_cnt", "open_tiny_s30_60_cnt", "mid_tiny_s30_60_cnt", "close_tiny_s30_60_cnt")),)


class L2CancelSVOpenTinyS3060Cnt(_Base):
    """开盘 9:30-10:00 小单 存活时长 30–60秒 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s30_60_cnt"
    cols = ("open_tiny_s30_60_cnt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 30–60秒 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s30_60_cnt")),)


class L2CancelSVCloseTinyS3060Cnt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 30–60秒 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s30_60_cnt"
    cols = ("close_tiny_s30_60_cnt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 30–60秒 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_s30_60_cnt")),)


class L2CancelSVTinyM110Cnt(_Base):
    """全天小单 (<4 万) 存活时长 1–10分 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_m1_10_cnt"
    cols = ("auc_tiny_m1_10_cnt", "open_tiny_m1_10_cnt", "mid_tiny_m1_10_cnt", "close_tiny_m1_10_cnt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 1–10分 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_m1_10_cnt", "open_tiny_m1_10_cnt", "mid_tiny_m1_10_cnt", "close_tiny_m1_10_cnt")),)


class L2CancelSVOpenTinyM110Cnt(_Base):
    """开盘 9:30-10:00 小单 存活时长 1–10分 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m1_10_cnt"
    cols = ("open_tiny_m1_10_cnt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 1–10分 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_m1_10_cnt")),)


class L2CancelSVCloseTinyM110Cnt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 1–10分 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m1_10_cnt"
    cols = ("close_tiny_m1_10_cnt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 1–10分 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_m1_10_cnt")),)


class L2CancelSVTinyM1030Cnt(_Base):
    """全天小单 (<4 万) 存活时长 10–30分 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_m10_30_cnt"
    cols = ("auc_tiny_m10_30_cnt", "open_tiny_m10_30_cnt", "mid_tiny_m10_30_cnt", "close_tiny_m10_30_cnt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 10–30分 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_m10_30_cnt", "open_tiny_m10_30_cnt", "mid_tiny_m10_30_cnt", "close_tiny_m10_30_cnt")),)


class L2CancelSVOpenTinyM1030Cnt(_Base):
    """开盘 9:30-10:00 小单 存活时长 10–30分 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m10_30_cnt"
    cols = ("open_tiny_m10_30_cnt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 10–30分 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_m10_30_cnt")),)


class L2CancelSVCloseTinyM1030Cnt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 10–30分 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m10_30_cnt"
    cols = ("close_tiny_m10_30_cnt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 10–30分 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_m10_30_cnt")),)


class L2CancelSVTinyGt30mCnt(_Base):
    """全天小单 (<4 万) 存活时长 ≥30分 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_gt30m_cnt"
    cols = ("auc_tiny_gt30m_cnt", "open_tiny_gt30m_cnt", "mid_tiny_gt30m_cnt", "close_tiny_gt30m_cnt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 ≥30分 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_gt30m_cnt", "open_tiny_gt30m_cnt", "mid_tiny_gt30m_cnt", "close_tiny_gt30m_cnt")),)


class L2CancelSVOpenTinyGt30mCnt(_Base):
    """开盘 9:30-10:00 小单 存活时长 ≥30分 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_gt30m_cnt"
    cols = ("open_tiny_gt30m_cnt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 ≥30分 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_gt30m_cnt")),)


class L2CancelSVCloseTinyGt30mCnt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 ≥30分 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_gt30m_cnt"
    cols = ("close_tiny_gt30m_cnt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 ≥30分 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_gt30m_cnt")),)


class L2CancelSVTinyLt1sAmt(_Base):
    """全天小单 (<4 万) 存活时长 <1秒 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_lt1s_amt"
    cols = ("auc_tiny_lt1s_amt", "open_tiny_lt1s_amt", "mid_tiny_lt1s_amt", "close_tiny_lt1s_amt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 <1秒 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_lt1s_amt", "open_tiny_lt1s_amt", "mid_tiny_lt1s_amt", "close_tiny_lt1s_amt")),)


class L2CancelSVOpenTinyLt1sAmt(_Base):
    """开盘 9:30-10:00 小单 存活时长 <1秒 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_lt1s_amt"
    cols = ("open_tiny_lt1s_amt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 <1秒 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_lt1s_amt")),)


class L2CancelSVCloseTinyLt1sAmt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 <1秒 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_lt1s_amt"
    cols = ("close_tiny_lt1s_amt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 <1秒 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_lt1s_amt")),)


class L2CancelSVTinyS3060Amt(_Base):
    """全天小单 (<4 万) 存活时长 30-60秒 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_s30_60_amt"
    cols = ("auc_tiny_s30_60_amt", "open_tiny_s30_60_amt", "mid_tiny_s30_60_amt", "close_tiny_s30_60_amt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 30-60秒 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s30_60_amt", "open_tiny_s30_60_amt", "mid_tiny_s30_60_amt", "close_tiny_s30_60_amt")),)


class L2CancelSVOpenTinyS3060Amt(_Base):
    """开盘 9:30-10:00 小单 存活时长 30-60秒 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s30_60_amt"
    cols = ("open_tiny_s30_60_amt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 30-60秒 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s30_60_amt")),)


class L2CancelSVCloseTinyS3060Amt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 30-60秒 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s30_60_amt"
    cols = ("close_tiny_s30_60_amt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 30-60秒 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_s30_60_amt")),)


class L2CancelSVTinyM110Amt(_Base):
    """全天小单 (<4 万) 存活时长 1-10分 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_m1_10_amt"
    cols = ("auc_tiny_m1_10_amt", "open_tiny_m1_10_amt", "mid_tiny_m1_10_amt", "close_tiny_m1_10_amt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 1-10分 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_m1_10_amt", "open_tiny_m1_10_amt", "mid_tiny_m1_10_amt", "close_tiny_m1_10_amt")),)


class L2CancelSVOpenTinyM110Amt(_Base):
    """开盘 9:30-10:00 小单 存活时长 1-10分 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m1_10_amt"
    cols = ("open_tiny_m1_10_amt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 1-10分 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_m1_10_amt")),)


class L2CancelSVCloseTinyM110Amt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 1-10分 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m1_10_amt"
    cols = ("close_tiny_m1_10_amt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 1-10分 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_m1_10_amt")),)


class L2CancelSVTinyM1030Amt(_Base):
    """全天小单 (<4 万) 存活时长 10-30分 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_m10_30_amt"
    cols = ("auc_tiny_m10_30_amt", "open_tiny_m10_30_amt", "mid_tiny_m10_30_amt", "close_tiny_m10_30_amt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 10-30分 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_m10_30_amt", "open_tiny_m10_30_amt", "mid_tiny_m10_30_amt", "close_tiny_m10_30_amt")),)


class L2CancelSVOpenTinyM1030Amt(_Base):
    """开盘 9:30-10:00 小单 存活时长 10-30分 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m10_30_amt"
    cols = ("open_tiny_m10_30_amt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 10-30分 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_m10_30_amt")),)


class L2CancelSVCloseTinyM1030Amt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 10-30分 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m10_30_amt"
    cols = ("close_tiny_m10_30_amt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 10-30分 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_m10_30_amt")),)


class L2CancelSVTinyGt30mAmt(_Base):
    """全天小单 (<4 万) 存活时长 >=30分 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_gt30m_amt"
    cols = ("auc_tiny_gt30m_amt", "open_tiny_gt30m_amt", "mid_tiny_gt30m_amt", "close_tiny_gt30m_amt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 >=30分 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_gt30m_amt", "open_tiny_gt30m_amt", "mid_tiny_gt30m_amt", "close_tiny_gt30m_amt")),)


class L2CancelSVOpenTinyGt30mAmt(_Base):
    """开盘 9:30-10:00 小单 存活时长 >=30分 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_gt30m_amt"
    cols = ("open_tiny_gt30m_amt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 >=30分 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_gt30m_amt")),)


class L2CancelSVCloseTinyGt30mAmt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 >=30分 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_gt30m_amt"
    cols = ("close_tiny_gt30m_amt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 >=30分 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_gt30m_amt")),)


class L2CancelSVTinyS110Amt(_Base):
    """全天小单 (<4 万) 存活时长 1-10秒 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_amt"
    cols = ("auc_tiny_s1_10_amt", "open_tiny_s1_10_amt", "mid_tiny_s1_10_amt", "close_tiny_s1_10_amt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 1-10秒 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s1_10_amt", "open_tiny_s1_10_amt", "mid_tiny_s1_10_amt", "close_tiny_s1_10_amt")),)


class L2CancelSVOpenTinyS110Amt(_Base):
    """开盘 9:30-10:00 小单 存活时长 1-10秒 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s1_10_amt"
    cols = ("open_tiny_s1_10_amt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 1-10秒 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s1_10_amt")),)


class L2CancelSVCloseTinyS110Amt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 1-10秒 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s1_10_amt"
    cols = ("close_tiny_s1_10_amt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 1-10秒 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_s1_10_amt")),)


class L2CancelSVTinyS1030Amt(_Base):
    """全天小单 (<4 万) 存活时长 10-30秒 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_s10_30_amt"
    cols = ("auc_tiny_s10_30_amt", "open_tiny_s10_30_amt", "mid_tiny_s10_30_amt", "close_tiny_s10_30_amt")
    transform_desc = "存活时长表 4 列求和: 全天小单 (<4 万) 存活时长 10-30秒 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s10_30_amt", "open_tiny_s10_30_amt", "mid_tiny_s10_30_amt", "close_tiny_s10_30_amt")),)


class L2CancelSVOpenTinyS1030Amt(_Base):
    """开盘 9:30-10:00 小单 存活时长 10-30秒 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s10_30_amt"
    cols = ("open_tiny_s10_30_amt",)
    transform_desc = "存活时长表 1 列求和: 开盘 9:30-10:00 小单 存活时长 10-30秒 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s10_30_amt")),)


class L2CancelSVCloseTinyS1030Amt(_Base):
    """尾盘 14:30-15:00 小单 存活时长 10-30秒 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s10_30_amt"
    cols = ("close_tiny_s10_30_amt",)
    transform_desc = "存活时长表 1 列求和: 尾盘 14:30-15:00 小单 存活时长 10-30秒 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_survival", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_s10_30_amt")),)
