"""l2_cancel_rhythm 的时段 × 节拍输入 matrix (owner: factor/panyue/l2_cancel_rhythm)。

上游 raw: ``.data/raw/ugreen/cn_eq_stock_l2_unknow_cancel_sessrhythm/`` —— 每标的每日
按**下单时刻**切成集合竞价 / 开盘 30 分 / 盘中 / 尾盘 30 分四段, 每段内再按撤单间隔
的节拍族计数。它本身已是 date × symbol 日频面板, 每列一个 matrix, 机械 pivot, 不改语义。

为什么要这一层 (整数秒底表只有时段总笔数, 没有时段内的节奏形状):
- 集合竞价的整数秒尖峰只出现在 1/2/3/5 秒 (抬升 4.5/9.8/9.9/7.3), 6 秒以后完全变平
  (1.17–1.48); 连续竞价时段 1–9 秒处处有峰。该时段没有连续撮合, 挂单不会即时成交,
  依赖成交回报的亚秒轮询失去意义, 只剩"挂上去立刻复核一次"的动作。
- 开盘与尾盘的节拍份额差呈单调: 3/6/9 秒 开/尾 = 1.414 > 非 3 倍整数秒 1.229 >
  半秒 1.115 > 四分之一秒 1.090。越"机构"的节拍, 尾盘掉得越多。
- 开盘减尾盘的份额差中, 3.00 秒单格贡献最大 (占总差异 3.35%); 按每格差异密度,
  3/6/9 秒族是无节拍零散格的 21 倍。

★ 消费端必读:
- ``auc_*`` 的时段按**下单时刻**划定, 但交易所只在 9:15–9:20 接受撤单; 挂在集合竞价却
  撤于连续竞价的单子占九成, 二者行为不同。要纯集合竞价行为请用 ``auc_incall_*``。
- 各节拍族为**精确落格** (10 ms 分辨率, 无容差), 与整数秒底表的群体特征同定义。
- 沪市逐笔委托自 2021-07-23 才接入, 之前只有深市; 跨该日的时序比较须留意截面构成变化。
- 市价委托与本方最优委托的委托价是交易所占位价 (深市为涨跌停价), 金额分档是量级口径;
  集合竞价时段该类委托占比高于连续竞价, 此处影响更大。

为什么不在这里做差值 (开盘减尾盘等): "哪两段相减、用笔数差还是占比差"是研究假设,
属于 factor.py; matrix 层只承载可观测量, 让 align/standard 能审计假设本身。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW = "ugreen/cn_eq_stock_l2_unknow_cancel_sessrhythm"
_RAW_REF = ".data/raw/" + _RAW
_UPSTREAM_NOTE = (
    "auc_* 按下单时刻划段, 但交易所仅 9:15–9:20 接受撤单; 纯集合竞价行为用 auc_incall_*",
    "节拍族为精确落格 (10 ms 分辨率, 无容差), 与整数秒底表群体特征同定义",
    "沪市逐笔委托自 2021-07-23 起才有, 之前仅深市, 截面构成中途扩张",
    "市价/本方最优委托的委托价为交易所占位价, 金额分档是量级口径, 集合竞价段影响更大",
)


class _L2CancelSessRhythmBase(BaseMatrix):
    """共享: 从时段×节拍日频面板取一列 pivot 成 PIT matrix。子类只定 matrix_name + 列名。"""

    source = "ugreen"
    author = "panyue"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessrhythm"
    scope = "A 股 + ETF, 2020-01-02 起 (受上游 level2 加工覆盖限制)"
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


class L2CancelSRAucCnt(_L2CancelSessRhythmBase):
    """集合竞价时段(按下单时刻 9:15–9:30)的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_cnt"
    raw_column = "auc_cnt"
    transform_desc = "取 raw 列 auc_cnt (集合竞价时段(按下单时刻 9:15–9:30)的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_cnt")),)


class L2CancelSRAucAmt(_L2CancelSessRhythmBase):
    """同上, 委托金额合计 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_amt"
    raw_column = "auc_amt"
    transform_desc = "取 raw 列 auc_amt (同上, 委托金额合计 (元)) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_amt")),)


class L2CancelSRAucBuyCnt(_L2CancelSessRhythmBase):
    """集合竞价买单撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_buy_cnt"
    raw_column = "auc_buy_cnt"
    transform_desc = "取 raw 列 auc_buy_cnt (集合竞价买单撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_buy_cnt")),)


class L2CancelSRAucSellCnt(_L2CancelSessRhythmBase):
    """集合竞价卖单撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_sell_cnt"
    raw_column = "auc_sell_cnt"
    transform_desc = "取 raw 列 auc_sell_cnt (集合竞价卖单撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_sell_cnt")),)


class L2CancelSRAucIncallCnt(_L2CancelSessRhythmBase):
    """下单与撤单**都在** 9:15–9:30 之内的撤单笔数 (纯集合竞价行为)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_incall_cnt"
    raw_column = "auc_incall_cnt"
    transform_desc = "取 raw 列 auc_incall_cnt (下单与撤单**都在** 9:15–9:30 之内的撤单笔数 (纯集合竞价行为)) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_incall_cnt")),)


class L2CancelSRAucIncallBuy(_L2CancelSessRhythmBase):
    """同上, 买单。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_incall_buy"
    raw_column = "auc_incall_buy"
    transform_desc = "取 raw 列 auc_incall_buy (同上, 买单) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_incall_buy")),)


class L2CancelSRAucIncallSell(_L2CancelSessRhythmBase):
    """同上, 卖单。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_incall_sell"
    raw_column = "auc_incall_sell"
    transform_desc = "取 raw 列 auc_incall_sell (同上, 卖单) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_incall_sell")),)


class L2CancelSRAucLe3s(_L2CancelSessRhythmBase):
    """集合竞价挂单中, 下单到撤单间隔 ≤3 秒的笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_le3s"
    raw_column = "auc_le3s"
    transform_desc = "取 raw 列 auc_le3s (集合竞价挂单中, 下单到撤单间隔 ≤3 秒的笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_le3s")),)


class L2CancelSRAucInt123(_L2CancelSessRhythmBase):
    """集合竞价挂单中, 间隔恰好 1/2/3 秒的笔数 (该时段唯一存在的节拍位置)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_int123"
    raw_column = "auc_int123"
    transform_desc = "取 raw 列 auc_int123 (集合竞价挂单中, 间隔恰好 1/2/3 秒的笔数 (该时段唯一存在的节拍位置)) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_int123")),)


class L2CancelSRAucSub500(_L2CancelSessRhythmBase):
    """集合竞价挂单中, 间隔 <0.5 秒的笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_sub500"
    raw_column = "auc_sub500"
    transform_desc = "取 raw 列 auc_sub500 (集合竞价挂单中, 间隔 <0.5 秒的笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_sub500")),)


class L2CancelSRAucTiny(_L2CancelSessRhythmBase):
    """集合竞价撤单中委托金额 <4 万的笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_tiny"
    raw_column = "auc_tiny"
    transform_desc = "取 raw 列 auc_tiny (集合竞价撤单中委托金额 <4 万的笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny")),)


class L2CancelSRAucSmall(_L2CancelSessRhythmBase):
    """集合竞价撤单中委托金额 4–20 万的笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_small"
    raw_column = "auc_small"
    transform_desc = "取 raw 列 auc_small (集合竞价撤单中委托金额 4–20 万的笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_small")),)


class L2CancelSRAucMid(_L2CancelSessRhythmBase):
    """集合竞价撤单中委托金额 20–100 万的笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_mid"
    raw_column = "auc_mid"
    transform_desc = "取 raw 列 auc_mid (集合竞价撤单中委托金额 20–100 万的笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_mid")),)


class L2CancelSRAucBig(_L2CancelSessRhythmBase):
    """集合竞价撤单中委托金额 100–500 万的笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_big"
    raw_column = "auc_big"
    transform_desc = "取 raw 列 auc_big (集合竞价撤单中委托金额 100–500 万的笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_big")),)


class L2CancelSRAucHuge(_L2CancelSessRhythmBase):
    """集合竞价撤单中委托金额 ≥500 万的笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_huge"
    raw_column = "auc_huge"
    transform_desc = "取 raw 列 auc_huge (集合竞价撤单中委托金额 ≥500 万的笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_huge")),)


class L2CancelSRAucHugeAmt(_L2CancelSessRhythmBase):
    """同上的委托金额合计 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_huge_amt"
    raw_column = "auc_huge_amt"
    transform_desc = "取 raw 列 auc_huge_amt (同上的委托金额合计 (元)) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "auc_huge_amt")),)


class L2CancelSROpenCnt(_L2CancelSessRhythmBase):
    """开盘 30 分钟 (9:30–10:00)内, 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_cnt"
    raw_column = "open_cnt"
    transform_desc = "取 raw 列 open_cnt (开盘 30 分钟 (9:30–10:00)内, 撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "open_cnt")),)


class L2CancelSROpenSub500(_L2CancelSessRhythmBase):
    """开盘 30 分钟 (9:30–10:00)内, 间隔 <0.5 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_sub500"
    raw_column = "open_sub500"
    transform_desc = "取 raw 列 open_sub500 (开盘 30 分钟 (9:30–10:00)内, 间隔 <0.5 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "open_sub500")),)


class L2CancelSROpenInt(_L2CancelSessRhythmBase):
    """开盘 30 分钟 (9:30–10:00)内, 间隔恰好 1–10 整数秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_int"
    raw_column = "open_int"
    transform_desc = "取 raw 列 open_int (开盘 30 分钟 (9:30–10:00)内, 间隔恰好 1–10 整数秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "open_int")),)


class L2CancelSROpenM369(_L2CancelSessRhythmBase):
    """开盘 30 分钟 (9:30–10:00)内, 间隔恰好 3/6/9 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_m369"
    raw_column = "open_m369"
    transform_desc = "取 raw 列 open_m369 (开盘 30 分钟 (9:30–10:00)内, 间隔恰好 3/6/9 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "open_m369")),)


class L2CancelSROpenNonm3(_L2CancelSessRhythmBase):
    """开盘 30 分钟 (9:30–10:00)内, 间隔恰好 1/2/4/5/7/8/10 秒 (非 3 倍整数秒) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_nonm3"
    raw_column = "open_nonm3"
    transform_desc = "取 raw 列 open_nonm3 (开盘 30 分钟 (9:30–10:00)内, 间隔恰好 1/2/4/5/7/8/10 秒 (非 3 倍整数秒) 的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "open_nonm3")),)


class L2CancelSROpenHalf(_L2CancelSessRhythmBase):
    """开盘 30 分钟 (9:30–10:00)内, 间隔恰好 x.5 秒 (非整秒) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_half"
    raw_column = "open_half"
    transform_desc = "取 raw 列 open_half (开盘 30 分钟 (9:30–10:00)内, 间隔恰好 x.5 秒 (非整秒) 的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "open_half")),)


class L2CancelSROpenQuarter(_L2CancelSessRhythmBase):
    """开盘 30 分钟 (9:30–10:00)内, 间隔恰好 x.25/x.75 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_quarter"
    raw_column = "open_quarter"
    transform_desc = "取 raw 列 open_quarter (开盘 30 分钟 (9:30–10:00)内, 间隔恰好 x.25/x.75 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "open_quarter")),)


class L2CancelSRMidCnt(_L2CancelSessRhythmBase):
    """盘中 (10:00–14:30)内, 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mid_cnt"
    raw_column = "mid_cnt"
    transform_desc = "取 raw 列 mid_cnt (盘中 (10:00–14:30)内, 撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "mid_cnt")),)


class L2CancelSRMidSub500(_L2CancelSessRhythmBase):
    """盘中 (10:00–14:30)内, 间隔 <0.5 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mid_sub500"
    raw_column = "mid_sub500"
    transform_desc = "取 raw 列 mid_sub500 (盘中 (10:00–14:30)内, 间隔 <0.5 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "mid_sub500")),)


class L2CancelSRMidInt(_L2CancelSessRhythmBase):
    """盘中 (10:00–14:30)内, 间隔恰好 1–10 整数秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mid_int"
    raw_column = "mid_int"
    transform_desc = "取 raw 列 mid_int (盘中 (10:00–14:30)内, 间隔恰好 1–10 整数秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "mid_int")),)


class L2CancelSRMidM369(_L2CancelSessRhythmBase):
    """盘中 (10:00–14:30)内, 间隔恰好 3/6/9 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mid_m369"
    raw_column = "mid_m369"
    transform_desc = "取 raw 列 mid_m369 (盘中 (10:00–14:30)内, 间隔恰好 3/6/9 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "mid_m369")),)


class L2CancelSRMidNonm3(_L2CancelSessRhythmBase):
    """盘中 (10:00–14:30)内, 间隔恰好 1/2/4/5/7/8/10 秒 (非 3 倍整数秒) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mid_nonm3"
    raw_column = "mid_nonm3"
    transform_desc = "取 raw 列 mid_nonm3 (盘中 (10:00–14:30)内, 间隔恰好 1/2/4/5/7/8/10 秒 (非 3 倍整数秒) 的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "mid_nonm3")),)


class L2CancelSRMidHalf(_L2CancelSessRhythmBase):
    """盘中 (10:00–14:30)内, 间隔恰好 x.5 秒 (非整秒) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mid_half"
    raw_column = "mid_half"
    transform_desc = "取 raw 列 mid_half (盘中 (10:00–14:30)内, 间隔恰好 x.5 秒 (非整秒) 的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "mid_half")),)


class L2CancelSRMidQuarter(_L2CancelSessRhythmBase):
    """盘中 (10:00–14:30)内, 间隔恰好 x.25/x.75 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mid_quarter"
    raw_column = "mid_quarter"
    transform_desc = "取 raw 列 mid_quarter (盘中 (10:00–14:30)内, 间隔恰好 x.25/x.75 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "mid_quarter")),)


class L2CancelSRCloseCnt(_L2CancelSessRhythmBase):
    """尾盘 30 分钟 (14:30–15:00)内, 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_cnt"
    raw_column = "close_cnt"
    transform_desc = "取 raw 列 close_cnt (尾盘 30 分钟 (14:30–15:00)内, 撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "close_cnt")),)


class L2CancelSRCloseSub500(_L2CancelSessRhythmBase):
    """尾盘 30 分钟 (14:30–15:00)内, 间隔 <0.5 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_sub500"
    raw_column = "close_sub500"
    transform_desc = "取 raw 列 close_sub500 (尾盘 30 分钟 (14:30–15:00)内, 间隔 <0.5 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "close_sub500")),)


class L2CancelSRCloseInt(_L2CancelSessRhythmBase):
    """尾盘 30 分钟 (14:30–15:00)内, 间隔恰好 1–10 整数秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_int"
    raw_column = "close_int"
    transform_desc = "取 raw 列 close_int (尾盘 30 分钟 (14:30–15:00)内, 间隔恰好 1–10 整数秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "close_int")),)


class L2CancelSRCloseM369(_L2CancelSessRhythmBase):
    """尾盘 30 分钟 (14:30–15:00)内, 间隔恰好 3/6/9 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_m369"
    raw_column = "close_m369"
    transform_desc = "取 raw 列 close_m369 (尾盘 30 分钟 (14:30–15:00)内, 间隔恰好 3/6/9 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "close_m369")),)


class L2CancelSRCloseNonm3(_L2CancelSessRhythmBase):
    """尾盘 30 分钟 (14:30–15:00)内, 间隔恰好 1/2/4/5/7/8/10 秒 (非 3 倍整数秒) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_nonm3"
    raw_column = "close_nonm3"
    transform_desc = "取 raw 列 close_nonm3 (尾盘 30 分钟 (14:30–15:00)内, 间隔恰好 1/2/4/5/7/8/10 秒 (非 3 倍整数秒) 的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "close_nonm3")),)


class L2CancelSRCloseHalf(_L2CancelSessRhythmBase):
    """尾盘 30 分钟 (14:30–15:00)内, 间隔恰好 x.5 秒 (非整秒) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_half"
    raw_column = "close_half"
    transform_desc = "取 raw 列 close_half (尾盘 30 分钟 (14:30–15:00)内, 间隔恰好 x.5 秒 (非整秒) 的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "close_half")),)


class L2CancelSRCloseQuarter(_L2CancelSessRhythmBase):
    """尾盘 30 分钟 (14:30–15:00)内, 间隔恰好 x.25/x.75 秒的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_quarter"
    raw_column = "close_quarter"
    transform_desc = "取 raw 列 close_quarter (尾盘 30 分钟 (14:30–15:00)内, 间隔恰好 x.25/x.75 秒的撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=_RAW_REF, ref_type="raw",
                                     fields=("date", "symbol", "close_quarter")),)
