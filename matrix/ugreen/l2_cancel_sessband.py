"""l2_cancel_rhythm 第三章的输入 matrix: 时段 × 体量 × 节拍 格子的 笔数 / 委托金额 / 已成交金额 / 已成交笔数 (owner: factor/panyue/l2_cancel_rhythm)。

上游 raw (本地 rsync 副本口径, 与 l2_cancel_algomin 一致; NAS 事实源待同步):
  ``.data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband/``        笔数表 327 列 (4 时段 × 5 体量 × 16 指标)
  ``.data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money/``  金额表 422 列 (4 时段 × 5 体量 × 7 节拍族 × 3 金额指标)
两表同键 (date, symbol), 金额表的 all_amt 与笔数表的 amt 逐标的对账 1511 天全部一致 (最大相对差 3e-17)。

这里每个 matrix 是一个「格子」(时段 × 体量 × 节拍族) 的一个指标: 单列直接取, 跨时段 / 跨体量的格子在 SQL 里求和 ——
求和只是把同一格子的四个时段 (或多个体量档) 加起来, 不引入任何研究假设; 占比、对数比、成交率等口径都在 factor.py 里做。

第二章的市场级结论 (为什么要这些格子):
  · 占比与笔数口径符号相反, 同步性来自分母 (笔数 = 活跃度, 占比 ≈ 活跃度倒数); 金额口径与笔数同向且更贴活跃度; 成交率与指数无关
  · 中小单整数秒占比是全表最强的同步量 (对沪深 300 t 4.4), 应归机构侧
  · 2023-09 后 3 秒格的委托金额 77% 来自中单大单, 其撤单前成交率从 15% / 7.9% 降到 0.35% / 0.29%
市场级都是同步/状态关系, 没有领先; 截面上有没有信息由这批 matrix 喂的因子回答 (第三章)。

★ 消费端必读:
- 时段按**下单时刻**划分 (集合竞价 9:15–9:30 / 开盘 9:30–10:00 / 盘中 10:00–14:30 / 尾盘 14:30–15:00), 体量按委托价×原始委托量分档 (4 万 / 20 万 / 100 万 / 500 万)。
- 节拍族为精确落格 (10 ms 分辨率, 无容差); 250 ms 同时计入前半秒与四分之一秒族 (与窄表一致)。广发的整数秒口径是 ±10 ms 容差, 与此处不同。
- 沪市逐笔委托自 2021-07-23 才接入, 之前只有深市; 市价 / 本方最优委托的委托价是交易所占位价 (深市为涨跌停价), 金额是量级口径。
- 已成交金额 = 委托价 × (原始委托量 − 撤单量), 集合竞价内撤掉的单不可能有成交 (auc 格子的 fill 恒为 0)。
- ★ 集合竞价的 3 秒 / 整数秒格子极稀疏 (2026-09-17 实测: 每个交易日只有约 1% 的标的有值, 全体量口径下 3 秒也只有 1–2%, 整数秒 7–32%), 本轮**建了 matrix 但没做成因子** (用户 2026-09-17 裁定: 稀疏就不测); 六个 auc_* 格子 matrix 保留备查。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW_CNT = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
_RAW_MONEY = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
_NOTE = (
    "时段按下单时刻划分, 体量按委托价×原始委托量分档 (占位价问题见 sessrhythm 说明)",
    "节拍族精确落格 (10 ms 无容差), 250 ms 同时计入前半秒与四分之一秒族; 广发口径为 ±10 ms 容差",
    "沪市逐笔委托自 2021-07-23 起才有, 之前仅深市, 截面构成中途扩张",
    "上游为本地 rsync 副本 .data/raw/derived (NAS 事实源待同步), 与 l2_cancel_algomin 同口径",
)


class _L2CancelSessBandBase(BaseMatrix):
    """共享: 从笔数表或金额表取若干列求和后 pivot 成 PIT matrix。子类只定 matrix_name / raw_table / cols。"""

    source = "ugreen"
    author = "panyue"
    scope = "A 股 + ETF, 2020-01-02 起 (受上游 level2 加工覆盖限制)"
    frequency = "1d"
    known_limitations = _NOTE
    raw_table: str = ""
    cols: tuple[str, ...] = ()

    def build(self, ctx):
        expr = " + ".join(self.cols)
        df = ctx.sql(f"SELECT date, symbol, CAST(({expr}) AS DOUBLE) AS v FROM t", t=self.raw_table)
        return ctx.to_pit(df, symbol="symbol", value="v", ann_date="date")


class L2CancelSBOpenTinyCnt(_L2CancelSessBandBase):
    """开盘 30 分钟内小单撤单笔数 (小单开盘格子的占比分母)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("open_tiny_cnt",)
    transform_desc = "笔数表列 open_tiny_cnt 求和 (开盘 30 分钟内小单撤单笔数 (小单开盘格子的占比分母)) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_cnt")),)


class L2CancelSBCloseTinyCnt(_L2CancelSessBandBase):
    """尾盘 30 分钟内小单撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("close_tiny_cnt",)
    transform_desc = "笔数表列 close_tiny_cnt 求和 (尾盘 30 分钟内小单撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_cnt")),)


class L2CancelSBTinyCnt(_L2CancelSessBandBase):
    """全天小单撤单笔数 (四时段之和)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_tiny_cnt", "open_tiny_cnt", "mid_tiny_cnt", "close_tiny_cnt",)
    transform_desc = "笔数表列 auc_tiny_cnt + open_tiny_cnt + mid_tiny_cnt + close_tiny_cnt 求和 (全天小单撤单笔数 (四时段之和)) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_cnt", "open_tiny_cnt", "mid_tiny_cnt", "close_tiny_cnt")),)


class L2CancelSBSmallCnt(_L2CancelSessBandBase):
    """全天中小单撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_small_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_small_cnt", "open_small_cnt", "mid_small_cnt", "close_small_cnt",)
    transform_desc = "笔数表列 auc_small_cnt + open_small_cnt + mid_small_cnt + close_small_cnt 求和 (全天中小单撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_small_cnt", "open_small_cnt", "mid_small_cnt", "close_small_cnt")),)


class L2CancelSBMidbigCnt(_L2CancelSessBandBase):
    """全天中单+大单撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_midbig_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_mid_cnt", "auc_big_cnt", "open_mid_cnt", "open_big_cnt", "mid_mid_cnt", "mid_big_cnt", "close_mid_cnt", "close_big_cnt",)
    transform_desc = "笔数表列 8 列 求和 (全天中单+大单撤单笔数) 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_mid_cnt", "auc_big_cnt", "open_mid_cnt", "open_big_cnt", "mid_mid_cnt", "mid_big_cnt", "close_mid_cnt", "close_big_cnt")),)


class L2CancelSBOpenTinyS03Cnt(_L2CancelSessBandBase):
    """开盘 30 分钟内小单 (<4 万) 恰好 3 秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("open_tiny_s03",)
    transform_desc = "笔数表 1 列求和: 开盘 30 分钟内小单 (<4 万) 恰好 3 秒撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s03")),)


class L2CancelSBOpenTinyS03Amt(_L2CancelSessBandBase):
    """开盘 30 分钟内小单 (<4 万) 恰好 3 秒撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_s03_amt",)
    transform_desc = "金额表 1 列求和: 开盘 30 分钟内小单 (<4 万) 恰好 3 秒撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s03_amt")),)


class L2CancelSBOpenTinyS03Fill(_L2CancelSessBandBase):
    """开盘 30 分钟内小单 (<4 万) 恰好 3 秒撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_s03_fill",)
    transform_desc = "金额表 1 列求和: 开盘 30 分钟内小单 (<4 万) 恰好 3 秒撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s03_fill")),)


class L2CancelSBOpenTinyS03Fillcnt(_L2CancelSessBandBase):
    """开盘 30 分钟内小单 (<4 万) 恰好 3 秒撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_s03_fillcnt",)
    transform_desc = "金额表 1 列求和: 开盘 30 分钟内小单 (<4 万) 恰好 3 秒撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s03_fillcnt")),)


class L2CancelSBOpenTinyS06Cnt(_L2CancelSessBandBase):
    """开盘 30 分钟内小单恰好 6 秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("open_tiny_s06",)
    transform_desc = "笔数表 1 列求和: 开盘 30 分钟内小单恰好 6 秒撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s06")),)


class L2CancelSBOpenTinyS06Amt(_L2CancelSessBandBase):
    """开盘 30 分钟内小单恰好 6 秒撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_s06_amt",)
    transform_desc = "金额表 1 列求和: 开盘 30 分钟内小单恰好 6 秒撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s06_amt")),)


class L2CancelSBOpenTinyS06Fill(_L2CancelSessBandBase):
    """开盘 30 分钟内小单恰好 6 秒撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_s06_fill",)
    transform_desc = "金额表 1 列求和: 开盘 30 分钟内小单恰好 6 秒撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s06_fill")),)


class L2CancelSBOpenTinyS06Fillcnt(_L2CancelSessBandBase):
    """开盘 30 分钟内小单恰好 6 秒撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_s06_fillcnt",)
    transform_desc = "金额表 1 列求和: 开盘 30 分钟内小单恰好 6 秒撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s06_fillcnt")),)


class L2CancelSBCloseTinyS03Cnt(_L2CancelSessBandBase):
    """尾盘 30 分钟内小单恰好 3 秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("close_tiny_s03",)
    transform_desc = "笔数表 1 列求和: 尾盘 30 分钟内小单恰好 3 秒撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_s03")),)


class L2CancelSBCloseTinyS03Amt(_L2CancelSessBandBase):
    """尾盘 30 分钟内小单恰好 3 秒撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("close_tiny_s03_amt",)
    transform_desc = "金额表 1 列求和: 尾盘 30 分钟内小单恰好 3 秒撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_s03_amt")),)


class L2CancelSBCloseTinyS03Fill(_L2CancelSessBandBase):
    """尾盘 30 分钟内小单恰好 3 秒撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("close_tiny_s03_fill",)
    transform_desc = "金额表 1 列求和: 尾盘 30 分钟内小单恰好 3 秒撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_s03_fill")),)


class L2CancelSBCloseTinyS03Fillcnt(_L2CancelSessBandBase):
    """尾盘 30 分钟内小单恰好 3 秒撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("close_tiny_s03_fillcnt",)
    transform_desc = "金额表 1 列求和: 尾盘 30 分钟内小单恰好 3 秒撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_s03_fillcnt")),)


class L2CancelSBTinyS03Cnt(_L2CancelSessBandBase):
    """全天小单恰好 3 秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_tiny_s03", "open_tiny_s03", "mid_tiny_s03", "close_tiny_s03",)
    transform_desc = "笔数表 4 列求和: 全天小单恰好 3 秒撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s03", "open_tiny_s03", "mid_tiny_s03", "close_tiny_s03")),)


class L2CancelSBTinyS03Amt(_L2CancelSessBandBase):
    """全天小单恰好 3 秒撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_s03_amt", "open_tiny_s03_amt", "mid_tiny_s03_amt", "close_tiny_s03_amt",)
    transform_desc = "金额表 4 列求和: 全天小单恰好 3 秒撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s03_amt", "open_tiny_s03_amt", "mid_tiny_s03_amt", "close_tiny_s03_amt")),)


class L2CancelSBTinyS03Fill(_L2CancelSessBandBase):
    """全天小单恰好 3 秒撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_s03_fill", "open_tiny_s03_fill", "mid_tiny_s03_fill", "close_tiny_s03_fill",)
    transform_desc = "金额表 4 列求和: 全天小单恰好 3 秒撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s03_fill", "open_tiny_s03_fill", "mid_tiny_s03_fill", "close_tiny_s03_fill")),)


class L2CancelSBTinyS03Fillcnt(_L2CancelSessBandBase):
    """全天小单恰好 3 秒撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_s03_fillcnt", "open_tiny_s03_fillcnt", "mid_tiny_s03_fillcnt", "close_tiny_s03_fillcnt",)
    transform_desc = "金额表 4 列求和: 全天小单恰好 3 秒撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s03_fillcnt", "open_tiny_s03_fillcnt", "mid_tiny_s03_fillcnt", "close_tiny_s03_fillcnt")),)


class L2CancelSBTinyQuarterCnt(_L2CancelSessBandBase):
    """全天小单四分之一秒族 (250/750/… ms) 撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_tiny_quarter", "open_tiny_quarter", "mid_tiny_quarter", "close_tiny_quarter",)
    transform_desc = "笔数表 4 列求和: 全天小单四分之一秒族 (250/750/… ms) 撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_quarter", "open_tiny_quarter", "mid_tiny_quarter", "close_tiny_quarter")),)


class L2CancelSBTinyQuarterAmt(_L2CancelSessBandBase):
    """全天小单四分之一秒族 (250/750/… ms) 撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_quarter_amt", "open_tiny_quarter_amt", "mid_tiny_quarter_amt", "close_tiny_quarter_amt",)
    transform_desc = "金额表 4 列求和: 全天小单四分之一秒族 (250/750/… ms) 撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_quarter_amt", "open_tiny_quarter_amt", "mid_tiny_quarter_amt", "close_tiny_quarter_amt")),)


class L2CancelSBTinyQuarterFill(_L2CancelSessBandBase):
    """全天小单四分之一秒族 (250/750/… ms) 撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_quarter_fill", "open_tiny_quarter_fill", "mid_tiny_quarter_fill", "close_tiny_quarter_fill",)
    transform_desc = "金额表 4 列求和: 全天小单四分之一秒族 (250/750/… ms) 撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_quarter_fill", "open_tiny_quarter_fill", "mid_tiny_quarter_fill", "close_tiny_quarter_fill")),)


class L2CancelSBTinyQuarterFillcnt(_L2CancelSessBandBase):
    """全天小单四分之一秒族 (250/750/… ms) 撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_quarter_fillcnt", "open_tiny_quarter_fillcnt", "mid_tiny_quarter_fillcnt", "close_tiny_quarter_fillcnt",)
    transform_desc = "金额表 4 列求和: 全天小单四分之一秒族 (250/750/… ms) 撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_quarter_fillcnt", "open_tiny_quarter_fillcnt", "mid_tiny_quarter_fillcnt", "close_tiny_quarter_fillcnt")),)


class L2CancelSBTinySub100Cnt(_L2CancelSessBandBase):
    """全天小单前 100 毫秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_tiny_sub100", "open_tiny_sub100", "mid_tiny_sub100", "close_tiny_sub100",)
    transform_desc = "笔数表 4 列求和: 全天小单前 100 毫秒撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_sub100", "open_tiny_sub100", "mid_tiny_sub100", "close_tiny_sub100")),)


class L2CancelSBTinySub100Amt(_L2CancelSessBandBase):
    """全天小单前 100 毫秒撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_sub100_amt", "open_tiny_sub100_amt", "mid_tiny_sub100_amt", "close_tiny_sub100_amt",)
    transform_desc = "金额表 4 列求和: 全天小单前 100 毫秒撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_sub100_amt", "open_tiny_sub100_amt", "mid_tiny_sub100_amt", "close_tiny_sub100_amt")),)


class L2CancelSBTinySub100Fill(_L2CancelSessBandBase):
    """全天小单前 100 毫秒撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_sub100_fill", "open_tiny_sub100_fill", "mid_tiny_sub100_fill", "close_tiny_sub100_fill",)
    transform_desc = "金额表 4 列求和: 全天小单前 100 毫秒撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_sub100_fill", "open_tiny_sub100_fill", "mid_tiny_sub100_fill", "close_tiny_sub100_fill")),)


class L2CancelSBTinySub100Fillcnt(_L2CancelSessBandBase):
    """全天小单前 100 毫秒撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_sub100_fillcnt", "open_tiny_sub100_fillcnt", "mid_tiny_sub100_fillcnt", "close_tiny_sub100_fillcnt",)
    transform_desc = "金额表 4 列求和: 全天小单前 100 毫秒撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_sub100_fillcnt", "open_tiny_sub100_fillcnt", "mid_tiny_sub100_fillcnt", "close_tiny_sub100_fillcnt")),)


class L2CancelSBOpenTinySub100Cnt(_L2CancelSessBandBase):
    """开盘 30 分钟内小单前 100 毫秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("open_tiny_sub100",)
    transform_desc = "笔数表 1 列求和: 开盘 30 分钟内小单前 100 毫秒撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_sub100")),)


class L2CancelSBOpenTinySub100Amt(_L2CancelSessBandBase):
    """开盘 30 分钟内小单前 100 毫秒撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_sub100_amt",)
    transform_desc = "金额表 1 列求和: 开盘 30 分钟内小单前 100 毫秒撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_sub100_amt")),)


class L2CancelSBOpenTinySub100Fill(_L2CancelSessBandBase):
    """开盘 30 分钟内小单前 100 毫秒撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_sub100_fill",)
    transform_desc = "金额表 1 列求和: 开盘 30 分钟内小单前 100 毫秒撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_sub100_fill")),)


class L2CancelSBOpenTinySub100Fillcnt(_L2CancelSessBandBase):
    """开盘 30 分钟内小单前 100 毫秒撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_sub100_fillcnt",)
    transform_desc = "金额表 1 列求和: 开盘 30 分钟内小单前 100 毫秒撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_sub100_fillcnt")),)


class L2CancelSBCloseTinySub100Cnt(_L2CancelSessBandBase):
    """尾盘 30 分钟内小单前 100 毫秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("close_tiny_sub100",)
    transform_desc = "笔数表 1 列求和: 尾盘 30 分钟内小单前 100 毫秒撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_sub100")),)


class L2CancelSBCloseTinySub100Amt(_L2CancelSessBandBase):
    """尾盘 30 分钟内小单前 100 毫秒撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("close_tiny_sub100_amt",)
    transform_desc = "金额表 1 列求和: 尾盘 30 分钟内小单前 100 毫秒撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_sub100_amt")),)


class L2CancelSBCloseTinySub100Fill(_L2CancelSessBandBase):
    """尾盘 30 分钟内小单前 100 毫秒撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("close_tiny_sub100_fill",)
    transform_desc = "金额表 1 列求和: 尾盘 30 分钟内小单前 100 毫秒撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_sub100_fill")),)


class L2CancelSBCloseTinySub100Fillcnt(_L2CancelSessBandBase):
    """尾盘 30 分钟内小单前 100 毫秒撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("close_tiny_sub100_fillcnt",)
    transform_desc = "金额表 1 列求和: 尾盘 30 分钟内小单前 100 毫秒撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_sub100_fillcnt")),)


class L2CancelSBMidbigHalfCnt(_L2CancelSessBandBase):
    """全天中单+大单 (20–500 万) 半秒族 (500/1500/… ms) 撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_midbig_half_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_mid_half", "auc_big_half", "open_mid_half", "open_big_half", "mid_mid_half", "mid_big_half", "close_mid_half", "close_big_half",)
    transform_desc = "笔数表 8 列求和: 全天中单+大单 (20–500 万) 半秒族 (500/1500/… ms) 撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_mid_half", "auc_big_half", "open_mid_half", "open_big_half", "mid_mid_half", "mid_big_half", "close_mid_half", "close_big_half")),)


class L2CancelSBMidbigHalfAmt(_L2CancelSessBandBase):
    """全天中单+大单 (20–500 万) 半秒族 (500/1500/… ms) 撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_midbig_half_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_mid_half_amt", "auc_big_half_amt", "open_mid_half_amt", "open_big_half_amt", "mid_mid_half_amt", "mid_big_half_amt", "close_mid_half_amt", "close_big_half_amt",)
    transform_desc = "金额表 8 列求和: 全天中单+大单 (20–500 万) 半秒族 (500/1500/… ms) 撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_mid_half_amt", "auc_big_half_amt", "open_mid_half_amt", "open_big_half_amt", "mid_mid_half_amt", "mid_big_half_amt", "close_mid_half_amt", "close_big_half_amt")),)


class L2CancelSBMidbigHalfFill(_L2CancelSessBandBase):
    """全天中单+大单 (20–500 万) 半秒族 (500/1500/… ms) 撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_midbig_half_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_mid_half_fill", "auc_big_half_fill", "open_mid_half_fill", "open_big_half_fill", "mid_mid_half_fill", "mid_big_half_fill", "close_mid_half_fill", "close_big_half_fill",)
    transform_desc = "金额表 8 列求和: 全天中单+大单 (20–500 万) 半秒族 (500/1500/… ms) 撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_mid_half_fill", "auc_big_half_fill", "open_mid_half_fill", "open_big_half_fill", "mid_mid_half_fill", "mid_big_half_fill", "close_mid_half_fill", "close_big_half_fill")),)


class L2CancelSBMidbigHalfFillcnt(_L2CancelSessBandBase):
    """全天中单+大单 (20–500 万) 半秒族 (500/1500/… ms) 撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_midbig_half_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_mid_half_fillcnt", "auc_big_half_fillcnt", "open_mid_half_fillcnt", "open_big_half_fillcnt", "mid_mid_half_fillcnt", "mid_big_half_fillcnt", "close_mid_half_fillcnt", "close_big_half_fillcnt",)
    transform_desc = "金额表 8 列求和: 全天中单+大单 (20–500 万) 半秒族 (500/1500/… ms) 撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_mid_half_fillcnt", "auc_big_half_fillcnt", "open_mid_half_fillcnt", "open_big_half_fillcnt", "mid_mid_half_fillcnt", "mid_big_half_fillcnt", "close_mid_half_fillcnt", "close_big_half_fillcnt")),)


class L2CancelSBSmallIntCnt(_L2CancelSessBandBase):
    """全天中小单 (4–20 万) 1–10 秒整数格撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_small_int_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_small_s01", "auc_small_s02", "auc_small_s03", "auc_small_s04", "auc_small_s05", "auc_small_s06", "auc_small_s07", "auc_small_s08", "auc_small_s09", "auc_small_s10", "open_small_s01", "open_small_s02", "open_small_s03", "open_small_s04", "open_small_s05", "open_small_s06", "open_small_s07", "open_small_s08", "open_small_s09", "open_small_s10", "mid_small_s01", "mid_small_s02", "mid_small_s03", "mid_small_s04", "mid_small_s05", "mid_small_s06", "mid_small_s07", "mid_small_s08", "mid_small_s09", "mid_small_s10", "close_small_s01", "close_small_s02", "close_small_s03", "close_small_s04", "close_small_s05", "close_small_s06", "close_small_s07", "close_small_s08", "close_small_s09", "close_small_s10",)
    transform_desc = "笔数表 40 列求和: 全天中小单 (4–20 万) 1–10 秒整数格撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_small_s01", "auc_small_s02", "auc_small_s03", "auc_small_s04", "auc_small_s05", "auc_small_s06", "auc_small_s07", "auc_small_s08", "auc_small_s09", "auc_small_s10", "open_small_s01", "open_small_s02", "open_small_s03", "open_small_s04", "open_small_s05", "open_small_s06", "open_small_s07", "open_small_s08", "open_small_s09", "open_small_s10", "mid_small_s01", "mid_small_s02", "mid_small_s03", "mid_small_s04", "mid_small_s05", "mid_small_s06", "mid_small_s07", "mid_small_s08", "mid_small_s09", "mid_small_s10", "close_small_s01", "close_small_s02", "close_small_s03", "close_small_s04", "close_small_s05", "close_small_s06", "close_small_s07", "close_small_s08", "close_small_s09", "close_small_s10")),)


class L2CancelSBSmallIntAmt(_L2CancelSessBandBase):
    """全天中小单 (4–20 万) 1–10 秒整数格撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_small_int_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_small_int_amt", "open_small_int_amt", "mid_small_int_amt", "close_small_int_amt",)
    transform_desc = "金额表 4 列求和: 全天中小单 (4–20 万) 1–10 秒整数格撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_small_int_amt", "open_small_int_amt", "mid_small_int_amt", "close_small_int_amt")),)


class L2CancelSBSmallIntFill(_L2CancelSessBandBase):
    """全天中小单 (4–20 万) 1–10 秒整数格撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_small_int_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_small_int_fill", "open_small_int_fill", "mid_small_int_fill", "close_small_int_fill",)
    transform_desc = "金额表 4 列求和: 全天中小单 (4–20 万) 1–10 秒整数格撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_small_int_fill", "open_small_int_fill", "mid_small_int_fill", "close_small_int_fill")),)


class L2CancelSBSmallIntFillcnt(_L2CancelSessBandBase):
    """全天中小单 (4–20 万) 1–10 秒整数格撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_small_int_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_small_int_fillcnt", "open_small_int_fillcnt", "mid_small_int_fillcnt", "close_small_int_fillcnt",)
    transform_desc = "金额表 4 列求和: 全天中小单 (4–20 万) 1–10 秒整数格撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_small_int_fillcnt", "open_small_int_fillcnt", "mid_small_int_fillcnt", "close_small_int_fillcnt")),)


class L2CancelSBAucSub100Cnt(_L2CancelSessBandBase):
    """集合竞价 (按下单时刻 9:15–9:30) 全体量前 100 毫秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_tiny_sub100", "auc_small_sub100", "auc_mid_sub100", "auc_big_sub100", "auc_huge_sub100",)
    transform_desc = "笔数表 5 列求和: 集合竞价 (按下单时刻 9:15–9:30) 全体量前 100 毫秒撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_sub100", "auc_small_sub100", "auc_mid_sub100", "auc_big_sub100", "auc_huge_sub100")),)


class L2CancelSBAucSub100Amt(_L2CancelSessBandBase):
    """集合竞价 (按下单时刻 9:15–9:30) 全体量前 100 毫秒撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_sub100_amt", "auc_small_sub100_amt", "auc_mid_sub100_amt", "auc_big_sub100_amt", "auc_huge_sub100_amt",)
    transform_desc = "金额表 5 列求和: 集合竞价 (按下单时刻 9:15–9:30) 全体量前 100 毫秒撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_sub100_amt", "auc_small_sub100_amt", "auc_mid_sub100_amt", "auc_big_sub100_amt", "auc_huge_sub100_amt")),)


class L2CancelSBAucSub100Fill(_L2CancelSessBandBase):
    """集合竞价 (按下单时刻 9:15–9:30) 全体量前 100 毫秒撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_sub100_fill", "auc_small_sub100_fill", "auc_mid_sub100_fill", "auc_big_sub100_fill", "auc_huge_sub100_fill",)
    transform_desc = "金额表 5 列求和: 集合竞价 (按下单时刻 9:15–9:30) 全体量前 100 毫秒撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_sub100_fill", "auc_small_sub100_fill", "auc_mid_sub100_fill", "auc_big_sub100_fill", "auc_huge_sub100_fill")),)


class L2CancelSBAucSub100Fillcnt(_L2CancelSessBandBase):
    """集合竞价 (按下单时刻 9:15–9:30) 全体量前 100 毫秒撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_sub100_fillcnt", "auc_small_sub100_fillcnt", "auc_mid_sub100_fillcnt", "auc_big_sub100_fillcnt", "auc_huge_sub100_fillcnt",)
    transform_desc = "金额表 5 列求和: 集合竞价 (按下单时刻 9:15–9:30) 全体量前 100 毫秒撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_sub100_fillcnt", "auc_small_sub100_fillcnt", "auc_mid_sub100_fillcnt", "auc_big_sub100_fillcnt", "auc_huge_sub100_fillcnt")),)


class L2CancelSBOpenSub100Cnt(_L2CancelSessBandBase):
    """开盘 30 分钟全体量前 100 毫秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_sub100_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("open_tiny_sub100", "open_small_sub100", "open_mid_sub100", "open_big_sub100", "open_huge_sub100",)
    transform_desc = "笔数表 5 列求和: 开盘 30 分钟全体量前 100 毫秒撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_sub100", "open_small_sub100", "open_mid_sub100", "open_big_sub100", "open_huge_sub100")),)


class L2CancelSBOpenSub100Amt(_L2CancelSessBandBase):
    """开盘 30 分钟全体量前 100 毫秒撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_sub100_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_sub100_amt", "open_small_sub100_amt", "open_mid_sub100_amt", "open_big_sub100_amt", "open_huge_sub100_amt",)
    transform_desc = "金额表 5 列求和: 开盘 30 分钟全体量前 100 毫秒撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_sub100_amt", "open_small_sub100_amt", "open_mid_sub100_amt", "open_big_sub100_amt", "open_huge_sub100_amt")),)


class L2CancelSBOpenSub100Fill(_L2CancelSessBandBase):
    """开盘 30 分钟全体量前 100 毫秒撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_sub100_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_sub100_fill", "open_small_sub100_fill", "open_mid_sub100_fill", "open_big_sub100_fill", "open_huge_sub100_fill",)
    transform_desc = "金额表 5 列求和: 开盘 30 分钟全体量前 100 毫秒撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_sub100_fill", "open_small_sub100_fill", "open_mid_sub100_fill", "open_big_sub100_fill", "open_huge_sub100_fill")),)


class L2CancelSBOpenSub100Fillcnt(_L2CancelSessBandBase):
    """开盘 30 分钟全体量前 100 毫秒撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_sub100_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_sub100_fillcnt", "open_small_sub100_fillcnt", "open_mid_sub100_fillcnt", "open_big_sub100_fillcnt", "open_huge_sub100_fillcnt",)
    transform_desc = "金额表 5 列求和: 开盘 30 分钟全体量前 100 毫秒撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_sub100_fillcnt", "open_small_sub100_fillcnt", "open_mid_sub100_fillcnt", "open_big_sub100_fillcnt", "open_huge_sub100_fillcnt")),)


class L2CancelSBCloseSub100Cnt(_L2CancelSessBandBase):
    """尾盘 30 分钟全体量前 100 毫秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_sub100_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("close_tiny_sub100", "close_small_sub100", "close_mid_sub100", "close_big_sub100", "close_huge_sub100",)
    transform_desc = "笔数表 5 列求和: 尾盘 30 分钟全体量前 100 毫秒撤单的撤单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_sub100", "close_small_sub100", "close_mid_sub100", "close_big_sub100", "close_huge_sub100")),)


class L2CancelSBCloseSub100Amt(_L2CancelSessBandBase):
    """尾盘 30 分钟全体量前 100 毫秒撤单的被撤订单的委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_sub100_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("close_tiny_sub100_amt", "close_small_sub100_amt", "close_mid_sub100_amt", "close_big_sub100_amt", "close_huge_sub100_amt",)
    transform_desc = "金额表 5 列求和: 尾盘 30 分钟全体量前 100 毫秒撤单的被撤订单的委托金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_sub100_amt", "close_small_sub100_amt", "close_mid_sub100_amt", "close_big_sub100_amt", "close_huge_sub100_amt")),)


class L2CancelSBCloseSub100Fill(_L2CancelSessBandBase):
    """尾盘 30 分钟全体量前 100 毫秒撤单的撤单前已成交金额 (元, 委托价×(原始委托量−撤单量))。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_sub100_fill"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("close_tiny_sub100_fill", "close_small_sub100_fill", "close_mid_sub100_fill", "close_big_sub100_fill", "close_huge_sub100_fill",)
    transform_desc = "金额表 5 列求和: 尾盘 30 分钟全体量前 100 毫秒撤单的撤单前已成交金额, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_sub100_fill", "close_small_sub100_fill", "close_mid_sub100_fill", "close_big_sub100_fill", "close_huge_sub100_fill")),)


class L2CancelSBCloseSub100Fillcnt(_L2CancelSessBandBase):
    """尾盘 30 分钟全体量前 100 毫秒撤单的撤单前有过成交的订单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_sub100_fillcnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("close_tiny_sub100_fillcnt", "close_small_sub100_fillcnt", "close_mid_sub100_fillcnt", "close_big_sub100_fillcnt", "close_huge_sub100_fillcnt",)
    transform_desc = "金额表 5 列求和: 尾盘 30 分钟全体量前 100 毫秒撤单的撤单前有过成交的订单笔数, 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_sub100_fillcnt", "close_small_sub100_fillcnt", "close_mid_sub100_fillcnt", "close_big_sub100_fillcnt", "close_huge_sub100_fillcnt")),)


class L2CancelSBAucTinyCnt(_L2CancelSessBandBase):
    """集合竞价 9:15–9:30 内小单撤单笔数 (小单集合竞价格子的占比分母)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_tiny_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_tiny_cnt",)
    transform_desc = "笔数表 1 列求和: 集合竞价 9:15–9:30 内小单撤单笔数 (小单集合竞价格子的占比分母)。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_cnt")),)


class L2CancelSBAucSmallCnt(_L2CancelSessBandBase):
    """集合竞价 9:15–9:30 内中小单 (4–20 万) 撤单笔数 (中小单集合竞价格子的占比分母)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_small_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_small_cnt",)
    transform_desc = "笔数表 1 列求和: 集合竞价 9:15–9:30 内中小单 (4–20 万) 撤单笔数 (中小单集合竞价格子的占比分母)。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_small_cnt")),)


class L2CancelSBAucTinyS03Cnt(_L2CancelSessBandBase):
    """集合竞价 9:15–9:30 内小单恰好 3 秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_tiny_s03_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_tiny_s03",)
    transform_desc = "笔数表 1 列求和: 集合竞价 9:15–9:30 内小单恰好 3 秒撤单的撤单笔数。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s03")),)


class L2CancelSBAucTinyS03Amt(_L2CancelSessBandBase):
    """集合竞价 9:15–9:30 内小单恰好 3 秒撤单的被撤订单委托金额 (元, 委托价×原始委托量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_tiny_s03_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_tiny_s03_amt",)
    transform_desc = "金额表 1 列求和: 集合竞价 9:15–9:30 内小单恰好 3 秒撤单的被撤订单委托金额 (元, 委托价×原始委托量)。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s03_amt")),)


class L2CancelSBAucSmallIntCnt(_L2CancelSessBandBase):
    """集合竞价 9:15–9:30 内中小单 (4–20 万) 整数秒 (1–10 秒精确格) 撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_small_int_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_small_s01", "auc_small_s02", "auc_small_s03", "auc_small_s04", "auc_small_s05", "auc_small_s06", "auc_small_s07", "auc_small_s08", "auc_small_s09", "auc_small_s10")
    transform_desc = "笔数表 10 列求和: 集合竞价 9:15–9:30 内中小单 (4–20 万) 整数秒 (1–10 秒精确格) 撤单的撤单笔数。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_small_s01", "auc_small_s02", "auc_small_s03", "auc_small_s04", "auc_small_s05", "auc_small_s06", "auc_small_s07", "auc_small_s08", "auc_small_s09", "auc_small_s10")),)


class L2CancelSBAucSmallIntAmt(_L2CancelSessBandBase):
    """集合竞价 9:15–9:30 内中小单 (4–20 万) 整数秒 (1–10 秒精确格) 撤单的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_auc_small_int_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("auc_small_int_amt",)
    transform_desc = "金额表 1 列求和: 集合竞价 9:15–9:30 内中小单 (4–20 万) 整数秒 (1–10 秒精确格) 撤单的被撤订单委托金额 (元)。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "auc_small_int_amt")),)


class L2CancelSBDayCnt(_L2CancelSessBandBase):
    """全天全体量撤单笔数 (四时段 × 五体量合计, 差值型因子的分母)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_day_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_tiny_cnt", "auc_small_cnt", "auc_mid_cnt", "auc_big_cnt", "auc_huge_cnt", "open_tiny_cnt", "open_small_cnt", "open_mid_cnt", "open_big_cnt", "open_huge_cnt", "mid_tiny_cnt", "mid_small_cnt", "mid_mid_cnt", "mid_big_cnt", "mid_huge_cnt", "close_tiny_cnt", "close_small_cnt", "close_mid_cnt", "close_big_cnt", "close_huge_cnt")
    transform_desc = "笔数表 20 列求和: 全天全体量撤单笔数 (四时段 × 五体量合计, 差值型因子的分母)。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_cnt", "auc_small_cnt", "auc_mid_cnt", "auc_big_cnt", "auc_huge_cnt", "open_tiny_cnt", "open_small_cnt", "open_mid_cnt", "open_big_cnt", "open_huge_cnt", "mid_tiny_cnt", "mid_small_cnt", "mid_mid_cnt", "mid_big_cnt", "mid_huge_cnt", "close_tiny_cnt", "close_small_cnt", "close_mid_cnt", "close_big_cnt", "close_huge_cnt")),)


class L2CancelSBDayAmt(_L2CancelSessBandBase):
    """全天全体量被撤订单委托金额 (元, 四时段 × 五体量合计)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_day_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_tiny_amt", "auc_small_amt", "auc_mid_amt", "auc_big_amt", "auc_huge_amt", "open_tiny_amt", "open_small_amt", "open_mid_amt", "open_big_amt", "open_huge_amt", "mid_tiny_amt", "mid_small_amt", "mid_mid_amt", "mid_big_amt", "mid_huge_amt", "close_tiny_amt", "close_small_amt", "close_mid_amt", "close_big_amt", "close_huge_amt")
    transform_desc = "笔数表 20 列求和: 全天全体量被撤订单委托金额 (元, 四时段 × 五体量合计)。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_amt", "auc_small_amt", "auc_mid_amt", "auc_big_amt", "auc_huge_amt", "open_tiny_amt", "open_small_amt", "open_mid_amt", "open_big_amt", "open_huge_amt", "mid_tiny_amt", "mid_small_amt", "mid_mid_amt", "mid_big_amt", "mid_huge_amt", "close_tiny_amt", "close_small_amt", "close_mid_amt", "close_big_amt", "close_huge_amt")),)


class L2CancelSBDayS03Cnt(_L2CancelSessBandBase):
    """全天全体量恰好 3 秒撤单的撤单笔数 (四时段 × 五体量合计)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_day_s03_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_tiny_s03", "auc_small_s03", "auc_mid_s03", "auc_big_s03", "auc_huge_s03", "open_tiny_s03", "open_small_s03", "open_mid_s03", "open_big_s03", "open_huge_s03", "mid_tiny_s03", "mid_small_s03", "mid_mid_s03", "mid_big_s03", "mid_huge_s03", "close_tiny_s03", "close_small_s03", "close_mid_s03", "close_big_s03", "close_huge_s03")
    transform_desc = "笔数表 20 列求和: 全天全体量恰好 3 秒撤单的撤单笔数 (四时段 × 五体量合计)。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_s03", "auc_small_s03", "auc_mid_s03", "auc_big_s03", "auc_huge_s03", "open_tiny_s03", "open_small_s03", "open_mid_s03", "open_big_s03", "open_huge_s03", "mid_tiny_s03", "mid_small_s03", "mid_mid_s03", "mid_big_s03", "mid_huge_s03", "close_tiny_s03", "close_small_s03", "close_mid_s03", "close_big_s03", "close_huge_s03")),)


class L2CancelSBDayQuarterCnt(_L2CancelSessBandBase):
    """全天全体量四分之一秒族 (250·750·… ms) 撤单的撤单笔数 (四时段 × 五体量合计)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_day_quarter_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_tiny_quarter", "auc_small_quarter", "auc_mid_quarter", "auc_big_quarter", "auc_huge_quarter", "open_tiny_quarter", "open_small_quarter", "open_mid_quarter", "open_big_quarter", "open_huge_quarter", "mid_tiny_quarter", "mid_small_quarter", "mid_mid_quarter", "mid_big_quarter", "mid_huge_quarter", "close_tiny_quarter", "close_small_quarter", "close_mid_quarter", "close_big_quarter", "close_huge_quarter")
    transform_desc = "笔数表 20 列求和: 全天全体量四分之一秒族 (250·750·… ms) 撤单的撤单笔数 (四时段 × 五体量合计)。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_quarter", "auc_small_quarter", "auc_mid_quarter", "auc_big_quarter", "auc_huge_quarter", "open_tiny_quarter", "open_small_quarter", "open_mid_quarter", "open_big_quarter", "open_huge_quarter", "mid_tiny_quarter", "mid_small_quarter", "mid_mid_quarter", "mid_big_quarter", "mid_huge_quarter", "close_tiny_quarter", "close_small_quarter", "close_mid_quarter", "close_big_quarter", "close_huge_quarter")),)


class L2CancelSBOpenS03Cnt(_L2CancelSessBandBase):
    """开盘 9:30–10:00 全体量恰好 3 秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_s03_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("open_tiny_s03", "open_small_s03", "open_mid_s03", "open_big_s03", "open_huge_s03")
    transform_desc = "笔数表 5 列求和: 开盘 9:30–10:00 全体量恰好 3 秒撤单的撤单笔数。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s03", "open_small_s03", "open_mid_s03", "open_big_s03", "open_huge_s03")),)


class L2CancelSBCloseS03Cnt(_L2CancelSessBandBase):
    """尾盘 14:30–15:00 全体量恰好 3 秒撤单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_s03_cnt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("close_tiny_s03", "close_small_s03", "close_mid_s03", "close_big_s03", "close_huge_s03")
    transform_desc = "笔数表 5 列求和: 尾盘 14:30–15:00 全体量恰好 3 秒撤单的撤单笔数。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_s03", "close_small_s03", "close_mid_s03", "close_big_s03", "close_huge_s03")),)


class L2CancelSBOpenS03Amt(_L2CancelSessBandBase):
    """开盘 9:30–10:00 全体量恰好 3 秒撤单的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_open_s03_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("open_tiny_s03_amt", "open_small_s03_amt", "open_mid_s03_amt", "open_big_s03_amt", "open_huge_s03_amt")
    transform_desc = "金额表 5 列求和: 开盘 9:30–10:00 全体量恰好 3 秒撤单的被撤订单委托金额 (元)。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "open_tiny_s03_amt", "open_small_s03_amt", "open_mid_s03_amt", "open_big_s03_amt", "open_huge_s03_amt")),)


class L2CancelSBCloseS03Amt(_L2CancelSessBandBase):
    """尾盘 14:30–15:00 全体量恰好 3 秒撤单的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_close_s03_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband_money"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband_money"
    cols = ("close_tiny_s03_amt", "close_small_s03_amt", "close_mid_s03_amt", "close_big_s03_amt", "close_huge_s03_amt")
    transform_desc = "金额表 5 列求和: 尾盘 14:30–15:00 全体量恰好 3 秒撤单的被撤订单委托金额 (元)。 按 date×symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband_money", ref_type="raw",
                                     fields=("date", "symbol", "close_tiny_s03_amt", "close_small_s03_amt", "close_mid_s03_amt", "close_big_s03_amt", "close_huge_s03_amt")),)


class L2CancelSBTinyAmt(_L2CancelSessBandBase):
    """全天小单 (<4 万) 被撤订单委托金额 (元, 四时段合计; 金额类占比的分母)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_tiny_amt"
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_sessband"
    raw_table = "derived/cn_eq_stock_l2_unknow_cancel_sessband"
    cols = ("auc_tiny_amt", "open_tiny_amt", "mid_tiny_amt", "close_tiny_amt")
    transform_desc = "笔数表 4 列求和: 全天小单被撤订单委托金额 (元) 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_sessband", ref_type="raw",
                                     fields=("date", "symbol", "auc_tiny_amt", "open_tiny_amt", "mid_tiny_amt", "close_tiny_amt")),)
