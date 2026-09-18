"""撤单 方向 × 时段 × 体量 × VWAP距离 网格 matrix (owner: factor/panyue/l2_cancel_rhythm 第三章 VWAP 网格)。

上游 raw: ``.data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir/`` (方向 2 × 时段 4 × 体量 5 × 距离 5 × 指标 2 = 400 列)。

用户 2026-09-18 指定的网格底座。这里做三件事:
  1. **体量合并**: raw 的 100–500 万 (big) 与 ≥500 万 (huge) 合并成「大单 >100 万」(vx), 其余三档一一对应
  2. **按方向分开落 matrix** (买 b / 卖 s), 总撤单 / 净买单 / 买卖失衡由 factor 层组合, 不在 matrix 里预设
  3. 出三类量: 格子量 (时段 × 体量 × 距离)、时段分母 (时段 × 体量, 全距离)、全天分母 (体量, 全时段全距离)

★ 消费端必读:
- 偏离 = (委托价 − **撤单时刻**的日内累计 VWAP) ÷ 该 VWAP, 取绝对值分档; VWAP 取撤单时刻所在分钟**已收盘**的最后一根 bar, 无未来信息。
- 09:31 之前的撤单没有可用 VWAP (raw 的 `nv` 档), **不进**四个距离档 —— 四档相加**小于**该 时段×体量 的全部撤单笔数。
- 指标 `q` = 撤单金额 (委托价 × **实际撤单量**), 与 `a` (委托价 × 原始委托量) 的差是撤单前已成交那部分。
- 时段分母与全天分母**含 `nv`**, 即该 时段/全天 的全部撤单笔数 (与 sessband 对得上)。
- 全天 = 四个时段 (含集合竞价); 网格上的时段取 全天 / 开盘 / 尾盘 (用户 2026-09-18 定)。
- 时段按下单时刻划分; 沪市逐笔委托自 2021-07-23 起才有。
"""
from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW = "derived/cn_eq_stock_l2_unknow_cancel_vwdir"
_NOTE = (
    "偏离基于撤单时刻已收盘分钟 bar 的累计 VWAP, 无未来信息; 09:31 前撤单归 nv 档不进四个距离档",
    "体量 vx = raw 的 big + huge 合并 (>100 万); 其余三档与 sessband 同档",
    "时段/全天分母含 nv, 即该时段/全天的全部撤单笔数",
    "时段按下单时刻划分; 沪市逐笔委托自 2021-07-23 起才有",
    "上游为本地 rsync 副本 .data/raw/derived (NAS 事实源待同步)",
)


class _Base(BaseMatrix):
    """共享: 从方向×时段×体量×距离表取若干列求和后 pivot 成 PIT matrix。"""

    source = "ugreen"
    author = "panyue"
    scope = "A 股 + ETF, 2020-01-02 起 (受上游 level2 加工覆盖限制)"
    frequency = "1d"
    known_limitations = _NOTE
    raw_table = _RAW
    matrix_source = "ugreen.cn_eq_stock_l2_unknow_cancel_vwdir"
    cols: tuple[str, ...] = ()

    def build(self, ctx):
        expr = " + ".join(self.cols)
        df = ctx.sql(f"SELECT date, symbol, CAST(({expr}) AS DOUBLE) AS v FROM t", t=self.raw_table)
        return ctx.to_pit(df, symbol="symbol", value="v", ann_date="date")


class L2CancelVGBDayVsD0C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_d0_c"
    cols = ("b_auc_tiny_d0_c", "b_open_tiny_d0_c", "b_mid_tiny_d0_c", "b_close_tiny_d0_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d0_c", "b_open_tiny_d0_c", "b_mid_tiny_d0_c", "b_close_tiny_d0_c")),)


class L2CancelVGBDayVsD1C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_d1_c"
    cols = ("b_auc_tiny_d1_c", "b_open_tiny_d1_c", "b_mid_tiny_d1_c", "b_close_tiny_d1_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d1_c", "b_open_tiny_d1_c", "b_mid_tiny_d1_c", "b_close_tiny_d1_c")),)


class L2CancelVGBDayVsD2C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_d2_c"
    cols = ("b_auc_tiny_d2_c", "b_open_tiny_d2_c", "b_mid_tiny_d2_c", "b_close_tiny_d2_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d2_c", "b_open_tiny_d2_c", "b_mid_tiny_d2_c", "b_close_tiny_d2_c")),)


class L2CancelVGBDayVsD3C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_d3_c"
    cols = ("b_auc_tiny_d3_c", "b_open_tiny_d3_c", "b_mid_tiny_d3_c", "b_close_tiny_d3_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d3_c", "b_open_tiny_d3_c", "b_mid_tiny_d3_c", "b_close_tiny_d3_c")),)


class L2CancelVGBDayVmD0C(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_d0_c"
    cols = ("b_auc_small_d0_c", "b_open_small_d0_c", "b_mid_small_d0_c", "b_close_small_d0_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d0_c", "b_open_small_d0_c", "b_mid_small_d0_c", "b_close_small_d0_c")),)


class L2CancelVGBDayVmD1C(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_d1_c"
    cols = ("b_auc_small_d1_c", "b_open_small_d1_c", "b_mid_small_d1_c", "b_close_small_d1_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d1_c", "b_open_small_d1_c", "b_mid_small_d1_c", "b_close_small_d1_c")),)


class L2CancelVGBDayVmD2C(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_d2_c"
    cols = ("b_auc_small_d2_c", "b_open_small_d2_c", "b_mid_small_d2_c", "b_close_small_d2_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d2_c", "b_open_small_d2_c", "b_mid_small_d2_c", "b_close_small_d2_c")),)


class L2CancelVGBDayVmD3C(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_d3_c"
    cols = ("b_auc_small_d3_c", "b_open_small_d3_c", "b_mid_small_d3_c", "b_close_small_d3_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d3_c", "b_open_small_d3_c", "b_mid_small_d3_c", "b_close_small_d3_c")),)


class L2CancelVGBDayVlD0C(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_d0_c"
    cols = ("b_auc_mid_d0_c", "b_open_mid_d0_c", "b_mid_mid_d0_c", "b_close_mid_d0_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d0_c", "b_open_mid_d0_c", "b_mid_mid_d0_c", "b_close_mid_d0_c")),)


class L2CancelVGBDayVlD1C(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_d1_c"
    cols = ("b_auc_mid_d1_c", "b_open_mid_d1_c", "b_mid_mid_d1_c", "b_close_mid_d1_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d1_c", "b_open_mid_d1_c", "b_mid_mid_d1_c", "b_close_mid_d1_c")),)


class L2CancelVGBDayVlD2C(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_d2_c"
    cols = ("b_auc_mid_d2_c", "b_open_mid_d2_c", "b_mid_mid_d2_c", "b_close_mid_d2_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d2_c", "b_open_mid_d2_c", "b_mid_mid_d2_c", "b_close_mid_d2_c")),)


class L2CancelVGBDayVlD3C(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_d3_c"
    cols = ("b_auc_mid_d3_c", "b_open_mid_d3_c", "b_mid_mid_d3_c", "b_close_mid_d3_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d3_c", "b_open_mid_d3_c", "b_mid_mid_d3_c", "b_close_mid_d3_c")),)


class L2CancelVGBDayVxD0C(_Base):
    """全天 (四时段) 大单 >100 万 买单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_d0_c"
    cols = ("b_auc_big_d0_c", "b_auc_huge_d0_c", "b_open_big_d0_c", "b_open_huge_d0_c", "b_mid_big_d0_c", "b_mid_huge_d0_c", "b_close_big_d0_c", "b_close_huge_d0_c")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 买单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d0_c", "b_auc_huge_d0_c", "b_open_big_d0_c", "b_open_huge_d0_c", "b_mid_big_d0_c", "b_mid_huge_d0_c", "b_close_big_d0_c", "b_close_huge_d0_c")),)


class L2CancelVGBDayVxD1C(_Base):
    """全天 (四时段) 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_d1_c"
    cols = ("b_auc_big_d1_c", "b_auc_huge_d1_c", "b_open_big_d1_c", "b_open_huge_d1_c", "b_mid_big_d1_c", "b_mid_huge_d1_c", "b_close_big_d1_c", "b_close_huge_d1_c")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d1_c", "b_auc_huge_d1_c", "b_open_big_d1_c", "b_open_huge_d1_c", "b_mid_big_d1_c", "b_mid_huge_d1_c", "b_close_big_d1_c", "b_close_huge_d1_c")),)


class L2CancelVGBDayVxD2C(_Base):
    """全天 (四时段) 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_d2_c"
    cols = ("b_auc_big_d2_c", "b_auc_huge_d2_c", "b_open_big_d2_c", "b_open_huge_d2_c", "b_mid_big_d2_c", "b_mid_huge_d2_c", "b_close_big_d2_c", "b_close_huge_d2_c")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d2_c", "b_auc_huge_d2_c", "b_open_big_d2_c", "b_open_huge_d2_c", "b_mid_big_d2_c", "b_mid_huge_d2_c", "b_close_big_d2_c", "b_close_huge_d2_c")),)


class L2CancelVGBDayVxD3C(_Base):
    """全天 (四时段) 大单 >100 万 买单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_d3_c"
    cols = ("b_auc_big_d3_c", "b_auc_huge_d3_c", "b_open_big_d3_c", "b_open_huge_d3_c", "b_mid_big_d3_c", "b_mid_huge_d3_c", "b_close_big_d3_c", "b_close_huge_d3_c")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 买单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d3_c", "b_auc_huge_d3_c", "b_open_big_d3_c", "b_open_huge_d3_c", "b_mid_big_d3_c", "b_mid_huge_d3_c", "b_close_big_d3_c", "b_close_huge_d3_c")),)


class L2CancelVGBOpenVsD0C(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vs_d0_c"
    cols = ("b_open_tiny_d0_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_d0_c")),)


class L2CancelVGBOpenVsD1C(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vs_d1_c"
    cols = ("b_open_tiny_d1_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_d1_c")),)


class L2CancelVGBOpenVsD2C(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vs_d2_c"
    cols = ("b_open_tiny_d2_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_d2_c")),)


class L2CancelVGBOpenVsD3C(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vs_d3_c"
    cols = ("b_open_tiny_d3_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_d3_c")),)


class L2CancelVGBOpenVmD0C(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vm_d0_c"
    cols = ("b_open_small_d0_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_small_d0_c")),)


class L2CancelVGBOpenVmD1C(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vm_d1_c"
    cols = ("b_open_small_d1_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_small_d1_c")),)


class L2CancelVGBOpenVmD2C(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vm_d2_c"
    cols = ("b_open_small_d2_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_small_d2_c")),)


class L2CancelVGBOpenVmD3C(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vm_d3_c"
    cols = ("b_open_small_d3_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_small_d3_c")),)


class L2CancelVGBOpenVlD0C(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vl_d0_c"
    cols = ("b_open_mid_d0_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_mid_d0_c")),)


class L2CancelVGBOpenVlD1C(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vl_d1_c"
    cols = ("b_open_mid_d1_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_mid_d1_c")),)


class L2CancelVGBOpenVlD2C(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vl_d2_c"
    cols = ("b_open_mid_d2_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_mid_d2_c")),)


class L2CancelVGBOpenVlD3C(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vl_d3_c"
    cols = ("b_open_mid_d3_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_mid_d3_c")),)


class L2CancelVGBOpenVxD0C(_Base):
    """开盘 9:30-10:00 大单 >100 万 买单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vx_d0_c"
    cols = ("b_open_big_d0_c", "b_open_huge_d0_c")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 买单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_big_d0_c", "b_open_huge_d0_c")),)


class L2CancelVGBOpenVxD1C(_Base):
    """开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vx_d1_c"
    cols = ("b_open_big_d1_c", "b_open_huge_d1_c")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_big_d1_c", "b_open_huge_d1_c")),)


class L2CancelVGBOpenVxD2C(_Base):
    """开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vx_d2_c"
    cols = ("b_open_big_d2_c", "b_open_huge_d2_c")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_big_d2_c", "b_open_huge_d2_c")),)


class L2CancelVGBOpenVxD3C(_Base):
    """开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vx_d3_c"
    cols = ("b_open_big_d3_c", "b_open_huge_d3_c")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_big_d3_c", "b_open_huge_d3_c")),)


class L2CancelVGBCloseVsD0C(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vs_d0_c"
    cols = ("b_close_tiny_d0_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_tiny_d0_c")),)


class L2CancelVGBCloseVsD1C(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vs_d1_c"
    cols = ("b_close_tiny_d1_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_tiny_d1_c")),)


class L2CancelVGBCloseVsD2C(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vs_d2_c"
    cols = ("b_close_tiny_d2_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_tiny_d2_c")),)


class L2CancelVGBCloseVsD3C(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vs_d3_c"
    cols = ("b_close_tiny_d3_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_tiny_d3_c")),)


class L2CancelVGBCloseVmD0C(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vm_d0_c"
    cols = ("b_close_small_d0_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_small_d0_c")),)


class L2CancelVGBCloseVmD1C(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vm_d1_c"
    cols = ("b_close_small_d1_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_small_d1_c")),)


class L2CancelVGBCloseVmD2C(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vm_d2_c"
    cols = ("b_close_small_d2_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_small_d2_c")),)


class L2CancelVGBCloseVmD3C(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vm_d3_c"
    cols = ("b_close_small_d3_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_small_d3_c")),)


class L2CancelVGBCloseVlD0C(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vl_d0_c"
    cols = ("b_close_mid_d0_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_mid_d0_c")),)


class L2CancelVGBCloseVlD1C(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vl_d1_c"
    cols = ("b_close_mid_d1_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_mid_d1_c")),)


class L2CancelVGBCloseVlD2C(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vl_d2_c"
    cols = ("b_close_mid_d2_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_mid_d2_c")),)


class L2CancelVGBCloseVlD3C(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vl_d3_c"
    cols = ("b_close_mid_d3_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_mid_d3_c")),)


class L2CancelVGBCloseVxD0C(_Base):
    """尾盘 14:30-15:00 大单 >100 万 买单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vx_d0_c"
    cols = ("b_close_big_d0_c", "b_close_huge_d0_c")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 买单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_big_d0_c", "b_close_huge_d0_c")),)


class L2CancelVGBCloseVxD1C(_Base):
    """尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vx_d1_c"
    cols = ("b_close_big_d1_c", "b_close_huge_d1_c")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_big_d1_c", "b_close_huge_d1_c")),)


class L2CancelVGBCloseVxD2C(_Base):
    """尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vx_d2_c"
    cols = ("b_close_big_d2_c", "b_close_huge_d2_c")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_big_d2_c", "b_close_huge_d2_c")),)


class L2CancelVGBCloseVxD3C(_Base):
    """尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vx_d3_c"
    cols = ("b_close_big_d3_c", "b_close_huge_d3_c")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_big_d3_c", "b_close_huge_d3_c")),)


class L2CancelVGBDayVsAllC(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全部撤单笔数 (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_all_c"
    cols = ("b_auc_tiny_d0_c", "b_auc_tiny_d1_c", "b_auc_tiny_d2_c", "b_auc_tiny_d3_c", "b_auc_tiny_nv_c", "b_open_tiny_d0_c", "b_open_tiny_d1_c", "b_open_tiny_d2_c", "b_open_tiny_d3_c", "b_open_tiny_nv_c", "b_mid_tiny_d0_c", "b_mid_tiny_d1_c", "b_mid_tiny_d2_c", "b_mid_tiny_d3_c", "b_mid_tiny_nv_c", "b_close_tiny_d0_c", "b_close_tiny_d1_c", "b_close_tiny_d2_c", "b_close_tiny_d3_c", "b_close_tiny_nv_c")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 小单 ≤4 万 买单 全部撤单笔数 (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d0_c", "b_auc_tiny_d1_c", "b_auc_tiny_d2_c", "b_auc_tiny_d3_c", "b_auc_tiny_nv_c", "b_open_tiny_d0_c", "b_open_tiny_d1_c", "b_open_tiny_d2_c", "b_open_tiny_d3_c", "b_open_tiny_nv_c", "b_mid_tiny_d0_c", "b_mid_tiny_d1_c", "b_mid_tiny_d2_c", "b_mid_tiny_d3_c", "b_mid_tiny_nv_c", "b_close_tiny_d0_c", "b_close_tiny_d1_c", "b_close_tiny_d2_c", "b_close_tiny_d3_c", "b_close_tiny_nv_c")),)


class L2CancelVGBDayVmAllC(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 全部撤单笔数 (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_all_c"
    cols = ("b_auc_small_d0_c", "b_auc_small_d1_c", "b_auc_small_d2_c", "b_auc_small_d3_c", "b_auc_small_nv_c", "b_open_small_d0_c", "b_open_small_d1_c", "b_open_small_d2_c", "b_open_small_d3_c", "b_open_small_nv_c", "b_mid_small_d0_c", "b_mid_small_d1_c", "b_mid_small_d2_c", "b_mid_small_d3_c", "b_mid_small_nv_c", "b_close_small_d0_c", "b_close_small_d1_c", "b_close_small_d2_c", "b_close_small_d3_c", "b_close_small_nv_c")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 中小单 4–20 万 买单 全部撤单笔数 (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d0_c", "b_auc_small_d1_c", "b_auc_small_d2_c", "b_auc_small_d3_c", "b_auc_small_nv_c", "b_open_small_d0_c", "b_open_small_d1_c", "b_open_small_d2_c", "b_open_small_d3_c", "b_open_small_nv_c", "b_mid_small_d0_c", "b_mid_small_d1_c", "b_mid_small_d2_c", "b_mid_small_d3_c", "b_mid_small_nv_c", "b_close_small_d0_c", "b_close_small_d1_c", "b_close_small_d2_c", "b_close_small_d3_c", "b_close_small_nv_c")),)


class L2CancelVGBDayVlAllC(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 全部撤单笔数 (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_all_c"
    cols = ("b_auc_mid_d0_c", "b_auc_mid_d1_c", "b_auc_mid_d2_c", "b_auc_mid_d3_c", "b_auc_mid_nv_c", "b_open_mid_d0_c", "b_open_mid_d1_c", "b_open_mid_d2_c", "b_open_mid_d3_c", "b_open_mid_nv_c", "b_mid_mid_d0_c", "b_mid_mid_d1_c", "b_mid_mid_d2_c", "b_mid_mid_d3_c", "b_mid_mid_nv_c", "b_close_mid_d0_c", "b_close_mid_d1_c", "b_close_mid_d2_c", "b_close_mid_d3_c", "b_close_mid_nv_c")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 中大单 20–100 万 买单 全部撤单笔数 (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d0_c", "b_auc_mid_d1_c", "b_auc_mid_d2_c", "b_auc_mid_d3_c", "b_auc_mid_nv_c", "b_open_mid_d0_c", "b_open_mid_d1_c", "b_open_mid_d2_c", "b_open_mid_d3_c", "b_open_mid_nv_c", "b_mid_mid_d0_c", "b_mid_mid_d1_c", "b_mid_mid_d2_c", "b_mid_mid_d3_c", "b_mid_mid_nv_c", "b_close_mid_d0_c", "b_close_mid_d1_c", "b_close_mid_d2_c", "b_close_mid_d3_c", "b_close_mid_nv_c")),)


class L2CancelVGBDayVxAllC(_Base):
    """全天 (四时段) 大单 >100 万 买单 全部撤单笔数 (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_all_c"
    cols = ("b_auc_big_d0_c", "b_auc_big_d1_c", "b_auc_big_d2_c", "b_auc_big_d3_c", "b_auc_big_nv_c", "b_auc_huge_d0_c", "b_auc_huge_d1_c", "b_auc_huge_d2_c", "b_auc_huge_d3_c", "b_auc_huge_nv_c", "b_open_big_d0_c", "b_open_big_d1_c", "b_open_big_d2_c", "b_open_big_d3_c", "b_open_big_nv_c", "b_open_huge_d0_c", "b_open_huge_d1_c", "b_open_huge_d2_c", "b_open_huge_d3_c", "b_open_huge_nv_c", "b_mid_big_d0_c", "b_mid_big_d1_c", "b_mid_big_d2_c", "b_mid_big_d3_c", "b_mid_big_nv_c", "b_mid_huge_d0_c", "b_mid_huge_d1_c", "b_mid_huge_d2_c", "b_mid_huge_d3_c", "b_mid_huge_nv_c", "b_close_big_d0_c", "b_close_big_d1_c", "b_close_big_d2_c", "b_close_big_d3_c", "b_close_big_nv_c", "b_close_huge_d0_c", "b_close_huge_d1_c", "b_close_huge_d2_c", "b_close_huge_d3_c", "b_close_huge_nv_c")
    transform_desc = "网格表 40 列求和: 全天 (四时段) 大单 >100 万 买单 全部撤单笔数 (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d0_c", "b_auc_big_d1_c", "b_auc_big_d2_c", "b_auc_big_d3_c", "b_auc_big_nv_c", "b_auc_huge_d0_c", "b_auc_huge_d1_c", "b_auc_huge_d2_c", "b_auc_huge_d3_c", "b_auc_huge_nv_c", "b_open_big_d0_c", "b_open_big_d1_c", "b_open_big_d2_c", "b_open_big_d3_c", "b_open_big_nv_c", "b_open_huge_d0_c", "b_open_huge_d1_c", "b_open_huge_d2_c", "b_open_huge_d3_c", "b_open_huge_nv_c", "b_mid_big_d0_c", "b_mid_big_d1_c", "b_mid_big_d2_c", "b_mid_big_d3_c", "b_mid_big_nv_c", "b_mid_huge_d0_c", "b_mid_huge_d1_c", "b_mid_huge_d2_c", "b_mid_huge_d3_c", "b_mid_huge_nv_c", "b_close_big_d0_c", "b_close_big_d1_c", "b_close_big_d2_c", "b_close_big_d3_c", "b_close_big_nv_c", "b_close_huge_d0_c", "b_close_huge_d1_c", "b_close_huge_d2_c", "b_close_huge_d3_c", "b_close_huge_nv_c")),)


class L2CancelVGBDayVsD0A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_d0_a"
    cols = ("b_auc_tiny_d0_a", "b_open_tiny_d0_a", "b_mid_tiny_d0_a", "b_close_tiny_d0_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d0_a", "b_open_tiny_d0_a", "b_mid_tiny_d0_a", "b_close_tiny_d0_a")),)


class L2CancelVGBDayVsD1A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_d1_a"
    cols = ("b_auc_tiny_d1_a", "b_open_tiny_d1_a", "b_mid_tiny_d1_a", "b_close_tiny_d1_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d1_a", "b_open_tiny_d1_a", "b_mid_tiny_d1_a", "b_close_tiny_d1_a")),)


class L2CancelVGBDayVsD2A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_d2_a"
    cols = ("b_auc_tiny_d2_a", "b_open_tiny_d2_a", "b_mid_tiny_d2_a", "b_close_tiny_d2_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d2_a", "b_open_tiny_d2_a", "b_mid_tiny_d2_a", "b_close_tiny_d2_a")),)


class L2CancelVGBDayVsD3A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_d3_a"
    cols = ("b_auc_tiny_d3_a", "b_open_tiny_d3_a", "b_mid_tiny_d3_a", "b_close_tiny_d3_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d3_a", "b_open_tiny_d3_a", "b_mid_tiny_d3_a", "b_close_tiny_d3_a")),)


class L2CancelVGBDayVmD0A(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_d0_a"
    cols = ("b_auc_small_d0_a", "b_open_small_d0_a", "b_mid_small_d0_a", "b_close_small_d0_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d0_a", "b_open_small_d0_a", "b_mid_small_d0_a", "b_close_small_d0_a")),)


class L2CancelVGBDayVmD1A(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_d1_a"
    cols = ("b_auc_small_d1_a", "b_open_small_d1_a", "b_mid_small_d1_a", "b_close_small_d1_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d1_a", "b_open_small_d1_a", "b_mid_small_d1_a", "b_close_small_d1_a")),)


class L2CancelVGBDayVmD2A(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_d2_a"
    cols = ("b_auc_small_d2_a", "b_open_small_d2_a", "b_mid_small_d2_a", "b_close_small_d2_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d2_a", "b_open_small_d2_a", "b_mid_small_d2_a", "b_close_small_d2_a")),)


class L2CancelVGBDayVmD3A(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_d3_a"
    cols = ("b_auc_small_d3_a", "b_open_small_d3_a", "b_mid_small_d3_a", "b_close_small_d3_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d3_a", "b_open_small_d3_a", "b_mid_small_d3_a", "b_close_small_d3_a")),)


class L2CancelVGBDayVlD0A(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_d0_a"
    cols = ("b_auc_mid_d0_a", "b_open_mid_d0_a", "b_mid_mid_d0_a", "b_close_mid_d0_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d0_a", "b_open_mid_d0_a", "b_mid_mid_d0_a", "b_close_mid_d0_a")),)


class L2CancelVGBDayVlD1A(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_d1_a"
    cols = ("b_auc_mid_d1_a", "b_open_mid_d1_a", "b_mid_mid_d1_a", "b_close_mid_d1_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d1_a", "b_open_mid_d1_a", "b_mid_mid_d1_a", "b_close_mid_d1_a")),)


class L2CancelVGBDayVlD2A(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_d2_a"
    cols = ("b_auc_mid_d2_a", "b_open_mid_d2_a", "b_mid_mid_d2_a", "b_close_mid_d2_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d2_a", "b_open_mid_d2_a", "b_mid_mid_d2_a", "b_close_mid_d2_a")),)


class L2CancelVGBDayVlD3A(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_d3_a"
    cols = ("b_auc_mid_d3_a", "b_open_mid_d3_a", "b_mid_mid_d3_a", "b_close_mid_d3_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d3_a", "b_open_mid_d3_a", "b_mid_mid_d3_a", "b_close_mid_d3_a")),)


class L2CancelVGBDayVxD0A(_Base):
    """全天 (四时段) 大单 >100 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_d0_a"
    cols = ("b_auc_big_d0_a", "b_auc_huge_d0_a", "b_open_big_d0_a", "b_open_huge_d0_a", "b_mid_big_d0_a", "b_mid_huge_d0_a", "b_close_big_d0_a", "b_close_huge_d0_a")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d0_a", "b_auc_huge_d0_a", "b_open_big_d0_a", "b_open_huge_d0_a", "b_mid_big_d0_a", "b_mid_huge_d0_a", "b_close_big_d0_a", "b_close_huge_d0_a")),)


class L2CancelVGBDayVxD1A(_Base):
    """全天 (四时段) 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_d1_a"
    cols = ("b_auc_big_d1_a", "b_auc_huge_d1_a", "b_open_big_d1_a", "b_open_huge_d1_a", "b_mid_big_d1_a", "b_mid_huge_d1_a", "b_close_big_d1_a", "b_close_huge_d1_a")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d1_a", "b_auc_huge_d1_a", "b_open_big_d1_a", "b_open_huge_d1_a", "b_mid_big_d1_a", "b_mid_huge_d1_a", "b_close_big_d1_a", "b_close_huge_d1_a")),)


class L2CancelVGBDayVxD2A(_Base):
    """全天 (四时段) 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_d2_a"
    cols = ("b_auc_big_d2_a", "b_auc_huge_d2_a", "b_open_big_d2_a", "b_open_huge_d2_a", "b_mid_big_d2_a", "b_mid_huge_d2_a", "b_close_big_d2_a", "b_close_huge_d2_a")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d2_a", "b_auc_huge_d2_a", "b_open_big_d2_a", "b_open_huge_d2_a", "b_mid_big_d2_a", "b_mid_huge_d2_a", "b_close_big_d2_a", "b_close_huge_d2_a")),)


class L2CancelVGBDayVxD3A(_Base):
    """全天 (四时段) 大单 >100 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_d3_a"
    cols = ("b_auc_big_d3_a", "b_auc_huge_d3_a", "b_open_big_d3_a", "b_open_huge_d3_a", "b_mid_big_d3_a", "b_mid_huge_d3_a", "b_close_big_d3_a", "b_close_huge_d3_a")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d3_a", "b_auc_huge_d3_a", "b_open_big_d3_a", "b_open_huge_d3_a", "b_mid_big_d3_a", "b_mid_huge_d3_a", "b_close_big_d3_a", "b_close_huge_d3_a")),)


class L2CancelVGBOpenVsD0A(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vs_d0_a"
    cols = ("b_open_tiny_d0_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_d0_a")),)


class L2CancelVGBOpenVsD1A(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vs_d1_a"
    cols = ("b_open_tiny_d1_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_d1_a")),)


class L2CancelVGBOpenVsD2A(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vs_d2_a"
    cols = ("b_open_tiny_d2_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_d2_a")),)


class L2CancelVGBOpenVsD3A(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vs_d3_a"
    cols = ("b_open_tiny_d3_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_d3_a")),)


class L2CancelVGBOpenVmD0A(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vm_d0_a"
    cols = ("b_open_small_d0_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_small_d0_a")),)


class L2CancelVGBOpenVmD1A(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vm_d1_a"
    cols = ("b_open_small_d1_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_small_d1_a")),)


class L2CancelVGBOpenVmD2A(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vm_d2_a"
    cols = ("b_open_small_d2_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_small_d2_a")),)


class L2CancelVGBOpenVmD3A(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vm_d3_a"
    cols = ("b_open_small_d3_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_small_d3_a")),)


class L2CancelVGBOpenVlD0A(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vl_d0_a"
    cols = ("b_open_mid_d0_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_mid_d0_a")),)


class L2CancelVGBOpenVlD1A(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vl_d1_a"
    cols = ("b_open_mid_d1_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_mid_d1_a")),)


class L2CancelVGBOpenVlD2A(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vl_d2_a"
    cols = ("b_open_mid_d2_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_mid_d2_a")),)


class L2CancelVGBOpenVlD3A(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vl_d3_a"
    cols = ("b_open_mid_d3_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_mid_d3_a")),)


class L2CancelVGBOpenVxD0A(_Base):
    """开盘 9:30-10:00 大单 >100 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vx_d0_a"
    cols = ("b_open_big_d0_a", "b_open_huge_d0_a")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_big_d0_a", "b_open_huge_d0_a")),)


class L2CancelVGBOpenVxD1A(_Base):
    """开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vx_d1_a"
    cols = ("b_open_big_d1_a", "b_open_huge_d1_a")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_big_d1_a", "b_open_huge_d1_a")),)


class L2CancelVGBOpenVxD2A(_Base):
    """开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vx_d2_a"
    cols = ("b_open_big_d2_a", "b_open_huge_d2_a")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_big_d2_a", "b_open_huge_d2_a")),)


class L2CancelVGBOpenVxD3A(_Base):
    """开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vx_d3_a"
    cols = ("b_open_big_d3_a", "b_open_huge_d3_a")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_big_d3_a", "b_open_huge_d3_a")),)


class L2CancelVGBCloseVsD0A(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vs_d0_a"
    cols = ("b_close_tiny_d0_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_tiny_d0_a")),)


class L2CancelVGBCloseVsD1A(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vs_d1_a"
    cols = ("b_close_tiny_d1_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_tiny_d1_a")),)


class L2CancelVGBCloseVsD2A(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vs_d2_a"
    cols = ("b_close_tiny_d2_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_tiny_d2_a")),)


class L2CancelVGBCloseVsD3A(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vs_d3_a"
    cols = ("b_close_tiny_d3_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_tiny_d3_a")),)


class L2CancelVGBCloseVmD0A(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vm_d0_a"
    cols = ("b_close_small_d0_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_small_d0_a")),)


class L2CancelVGBCloseVmD1A(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vm_d1_a"
    cols = ("b_close_small_d1_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_small_d1_a")),)


class L2CancelVGBCloseVmD2A(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vm_d2_a"
    cols = ("b_close_small_d2_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_small_d2_a")),)


class L2CancelVGBCloseVmD3A(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vm_d3_a"
    cols = ("b_close_small_d3_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_small_d3_a")),)


class L2CancelVGBCloseVlD0A(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vl_d0_a"
    cols = ("b_close_mid_d0_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_mid_d0_a")),)


class L2CancelVGBCloseVlD1A(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vl_d1_a"
    cols = ("b_close_mid_d1_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_mid_d1_a")),)


class L2CancelVGBCloseVlD2A(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vl_d2_a"
    cols = ("b_close_mid_d2_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_mid_d2_a")),)


class L2CancelVGBCloseVlD3A(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vl_d3_a"
    cols = ("b_close_mid_d3_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_mid_d3_a")),)


class L2CancelVGBCloseVxD0A(_Base):
    """尾盘 14:30-15:00 大单 >100 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vx_d0_a"
    cols = ("b_close_big_d0_a", "b_close_huge_d0_a")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 买单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_big_d0_a", "b_close_huge_d0_a")),)


class L2CancelVGBCloseVxD1A(_Base):
    """尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vx_d1_a"
    cols = ("b_close_big_d1_a", "b_close_huge_d1_a")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_big_d1_a", "b_close_huge_d1_a")),)


class L2CancelVGBCloseVxD2A(_Base):
    """尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vx_d2_a"
    cols = ("b_close_big_d2_a", "b_close_huge_d2_a")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_big_d2_a", "b_close_huge_d2_a")),)


class L2CancelVGBCloseVxD3A(_Base):
    """尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vx_d3_a"
    cols = ("b_close_big_d3_a", "b_close_huge_d3_a")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_big_d3_a", "b_close_huge_d3_a")),)


class L2CancelVGBDayVsAllA(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_all_a"
    cols = ("b_auc_tiny_d0_a", "b_auc_tiny_d1_a", "b_auc_tiny_d2_a", "b_auc_tiny_d3_a", "b_auc_tiny_nv_a", "b_open_tiny_d0_a", "b_open_tiny_d1_a", "b_open_tiny_d2_a", "b_open_tiny_d3_a", "b_open_tiny_nv_a", "b_mid_tiny_d0_a", "b_mid_tiny_d1_a", "b_mid_tiny_d2_a", "b_mid_tiny_d3_a", "b_mid_tiny_nv_a", "b_close_tiny_d0_a", "b_close_tiny_d1_a", "b_close_tiny_d2_a", "b_close_tiny_d3_a", "b_close_tiny_nv_a")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 小单 ≤4 万 买单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d0_a", "b_auc_tiny_d1_a", "b_auc_tiny_d2_a", "b_auc_tiny_d3_a", "b_auc_tiny_nv_a", "b_open_tiny_d0_a", "b_open_tiny_d1_a", "b_open_tiny_d2_a", "b_open_tiny_d3_a", "b_open_tiny_nv_a", "b_mid_tiny_d0_a", "b_mid_tiny_d1_a", "b_mid_tiny_d2_a", "b_mid_tiny_d3_a", "b_mid_tiny_nv_a", "b_close_tiny_d0_a", "b_close_tiny_d1_a", "b_close_tiny_d2_a", "b_close_tiny_d3_a", "b_close_tiny_nv_a")),)


class L2CancelVGBDayVmAllA(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_all_a"
    cols = ("b_auc_small_d0_a", "b_auc_small_d1_a", "b_auc_small_d2_a", "b_auc_small_d3_a", "b_auc_small_nv_a", "b_open_small_d0_a", "b_open_small_d1_a", "b_open_small_d2_a", "b_open_small_d3_a", "b_open_small_nv_a", "b_mid_small_d0_a", "b_mid_small_d1_a", "b_mid_small_d2_a", "b_mid_small_d3_a", "b_mid_small_nv_a", "b_close_small_d0_a", "b_close_small_d1_a", "b_close_small_d2_a", "b_close_small_d3_a", "b_close_small_nv_a")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 中小单 4–20 万 买单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d0_a", "b_auc_small_d1_a", "b_auc_small_d2_a", "b_auc_small_d3_a", "b_auc_small_nv_a", "b_open_small_d0_a", "b_open_small_d1_a", "b_open_small_d2_a", "b_open_small_d3_a", "b_open_small_nv_a", "b_mid_small_d0_a", "b_mid_small_d1_a", "b_mid_small_d2_a", "b_mid_small_d3_a", "b_mid_small_nv_a", "b_close_small_d0_a", "b_close_small_d1_a", "b_close_small_d2_a", "b_close_small_d3_a", "b_close_small_nv_a")),)


class L2CancelVGBDayVlAllA(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_all_a"
    cols = ("b_auc_mid_d0_a", "b_auc_mid_d1_a", "b_auc_mid_d2_a", "b_auc_mid_d3_a", "b_auc_mid_nv_a", "b_open_mid_d0_a", "b_open_mid_d1_a", "b_open_mid_d2_a", "b_open_mid_d3_a", "b_open_mid_nv_a", "b_mid_mid_d0_a", "b_mid_mid_d1_a", "b_mid_mid_d2_a", "b_mid_mid_d3_a", "b_mid_mid_nv_a", "b_close_mid_d0_a", "b_close_mid_d1_a", "b_close_mid_d2_a", "b_close_mid_d3_a", "b_close_mid_nv_a")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 中大单 20–100 万 买单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d0_a", "b_auc_mid_d1_a", "b_auc_mid_d2_a", "b_auc_mid_d3_a", "b_auc_mid_nv_a", "b_open_mid_d0_a", "b_open_mid_d1_a", "b_open_mid_d2_a", "b_open_mid_d3_a", "b_open_mid_nv_a", "b_mid_mid_d0_a", "b_mid_mid_d1_a", "b_mid_mid_d2_a", "b_mid_mid_d3_a", "b_mid_mid_nv_a", "b_close_mid_d0_a", "b_close_mid_d1_a", "b_close_mid_d2_a", "b_close_mid_d3_a", "b_close_mid_nv_a")),)


class L2CancelVGBDayVxAllA(_Base):
    """全天 (四时段) 大单 >100 万 买单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_all_a"
    cols = ("b_auc_big_d0_a", "b_auc_big_d1_a", "b_auc_big_d2_a", "b_auc_big_d3_a", "b_auc_big_nv_a", "b_auc_huge_d0_a", "b_auc_huge_d1_a", "b_auc_huge_d2_a", "b_auc_huge_d3_a", "b_auc_huge_nv_a", "b_open_big_d0_a", "b_open_big_d1_a", "b_open_big_d2_a", "b_open_big_d3_a", "b_open_big_nv_a", "b_open_huge_d0_a", "b_open_huge_d1_a", "b_open_huge_d2_a", "b_open_huge_d3_a", "b_open_huge_nv_a", "b_mid_big_d0_a", "b_mid_big_d1_a", "b_mid_big_d2_a", "b_mid_big_d3_a", "b_mid_big_nv_a", "b_mid_huge_d0_a", "b_mid_huge_d1_a", "b_mid_huge_d2_a", "b_mid_huge_d3_a", "b_mid_huge_nv_a", "b_close_big_d0_a", "b_close_big_d1_a", "b_close_big_d2_a", "b_close_big_d3_a", "b_close_big_nv_a", "b_close_huge_d0_a", "b_close_huge_d1_a", "b_close_huge_d2_a", "b_close_huge_d3_a", "b_close_huge_nv_a")
    transform_desc = "网格表 40 列求和: 全天 (四时段) 大单 >100 万 买单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d0_a", "b_auc_big_d1_a", "b_auc_big_d2_a", "b_auc_big_d3_a", "b_auc_big_nv_a", "b_auc_huge_d0_a", "b_auc_huge_d1_a", "b_auc_huge_d2_a", "b_auc_huge_d3_a", "b_auc_huge_nv_a", "b_open_big_d0_a", "b_open_big_d1_a", "b_open_big_d2_a", "b_open_big_d3_a", "b_open_big_nv_a", "b_open_huge_d0_a", "b_open_huge_d1_a", "b_open_huge_d2_a", "b_open_huge_d3_a", "b_open_huge_nv_a", "b_mid_big_d0_a", "b_mid_big_d1_a", "b_mid_big_d2_a", "b_mid_big_d3_a", "b_mid_big_nv_a", "b_mid_huge_d0_a", "b_mid_huge_d1_a", "b_mid_huge_d2_a", "b_mid_huge_d3_a", "b_mid_huge_nv_a", "b_close_big_d0_a", "b_close_big_d1_a", "b_close_big_d2_a", "b_close_big_d3_a", "b_close_big_nv_a", "b_close_huge_d0_a", "b_close_huge_d1_a", "b_close_huge_d2_a", "b_close_huge_d3_a", "b_close_huge_nv_a")),)


class L2CancelVGSDayVsD0C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_d0_c"
    cols = ("s_auc_tiny_d0_c", "s_open_tiny_d0_c", "s_mid_tiny_d0_c", "s_close_tiny_d0_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d0_c", "s_open_tiny_d0_c", "s_mid_tiny_d0_c", "s_close_tiny_d0_c")),)


class L2CancelVGSDayVsD1C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_d1_c"
    cols = ("s_auc_tiny_d1_c", "s_open_tiny_d1_c", "s_mid_tiny_d1_c", "s_close_tiny_d1_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d1_c", "s_open_tiny_d1_c", "s_mid_tiny_d1_c", "s_close_tiny_d1_c")),)


class L2CancelVGSDayVsD2C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_d2_c"
    cols = ("s_auc_tiny_d2_c", "s_open_tiny_d2_c", "s_mid_tiny_d2_c", "s_close_tiny_d2_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d2_c", "s_open_tiny_d2_c", "s_mid_tiny_d2_c", "s_close_tiny_d2_c")),)


class L2CancelVGSDayVsD3C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_d3_c"
    cols = ("s_auc_tiny_d3_c", "s_open_tiny_d3_c", "s_mid_tiny_d3_c", "s_close_tiny_d3_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d3_c", "s_open_tiny_d3_c", "s_mid_tiny_d3_c", "s_close_tiny_d3_c")),)


class L2CancelVGSDayVmD0C(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_d0_c"
    cols = ("s_auc_small_d0_c", "s_open_small_d0_c", "s_mid_small_d0_c", "s_close_small_d0_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d0_c", "s_open_small_d0_c", "s_mid_small_d0_c", "s_close_small_d0_c")),)


class L2CancelVGSDayVmD1C(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_d1_c"
    cols = ("s_auc_small_d1_c", "s_open_small_d1_c", "s_mid_small_d1_c", "s_close_small_d1_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d1_c", "s_open_small_d1_c", "s_mid_small_d1_c", "s_close_small_d1_c")),)


class L2CancelVGSDayVmD2C(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_d2_c"
    cols = ("s_auc_small_d2_c", "s_open_small_d2_c", "s_mid_small_d2_c", "s_close_small_d2_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d2_c", "s_open_small_d2_c", "s_mid_small_d2_c", "s_close_small_d2_c")),)


class L2CancelVGSDayVmD3C(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_d3_c"
    cols = ("s_auc_small_d3_c", "s_open_small_d3_c", "s_mid_small_d3_c", "s_close_small_d3_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d3_c", "s_open_small_d3_c", "s_mid_small_d3_c", "s_close_small_d3_c")),)


class L2CancelVGSDayVlD0C(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_d0_c"
    cols = ("s_auc_mid_d0_c", "s_open_mid_d0_c", "s_mid_mid_d0_c", "s_close_mid_d0_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d0_c", "s_open_mid_d0_c", "s_mid_mid_d0_c", "s_close_mid_d0_c")),)


class L2CancelVGSDayVlD1C(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_d1_c"
    cols = ("s_auc_mid_d1_c", "s_open_mid_d1_c", "s_mid_mid_d1_c", "s_close_mid_d1_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d1_c", "s_open_mid_d1_c", "s_mid_mid_d1_c", "s_close_mid_d1_c")),)


class L2CancelVGSDayVlD2C(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_d2_c"
    cols = ("s_auc_mid_d2_c", "s_open_mid_d2_c", "s_mid_mid_d2_c", "s_close_mid_d2_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d2_c", "s_open_mid_d2_c", "s_mid_mid_d2_c", "s_close_mid_d2_c")),)


class L2CancelVGSDayVlD3C(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_d3_c"
    cols = ("s_auc_mid_d3_c", "s_open_mid_d3_c", "s_mid_mid_d3_c", "s_close_mid_d3_c")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d3_c", "s_open_mid_d3_c", "s_mid_mid_d3_c", "s_close_mid_d3_c")),)


class L2CancelVGSDayVxD0C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_d0_c"
    cols = ("s_auc_big_d0_c", "s_auc_huge_d0_c", "s_open_big_d0_c", "s_open_huge_d0_c", "s_mid_big_d0_c", "s_mid_huge_d0_c", "s_close_big_d0_c", "s_close_huge_d0_c")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d0_c", "s_auc_huge_d0_c", "s_open_big_d0_c", "s_open_huge_d0_c", "s_mid_big_d0_c", "s_mid_huge_d0_c", "s_close_big_d0_c", "s_close_huge_d0_c")),)


class L2CancelVGSDayVxD1C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_d1_c"
    cols = ("s_auc_big_d1_c", "s_auc_huge_d1_c", "s_open_big_d1_c", "s_open_huge_d1_c", "s_mid_big_d1_c", "s_mid_huge_d1_c", "s_close_big_d1_c", "s_close_huge_d1_c")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d1_c", "s_auc_huge_d1_c", "s_open_big_d1_c", "s_open_huge_d1_c", "s_mid_big_d1_c", "s_mid_huge_d1_c", "s_close_big_d1_c", "s_close_huge_d1_c")),)


class L2CancelVGSDayVxD2C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_d2_c"
    cols = ("s_auc_big_d2_c", "s_auc_huge_d2_c", "s_open_big_d2_c", "s_open_huge_d2_c", "s_mid_big_d2_c", "s_mid_huge_d2_c", "s_close_big_d2_c", "s_close_huge_d2_c")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d2_c", "s_auc_huge_d2_c", "s_open_big_d2_c", "s_open_huge_d2_c", "s_mid_big_d2_c", "s_mid_huge_d2_c", "s_close_big_d2_c", "s_close_huge_d2_c")),)


class L2CancelVGSDayVxD3C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_d3_c"
    cols = ("s_auc_big_d3_c", "s_auc_huge_d3_c", "s_open_big_d3_c", "s_open_huge_d3_c", "s_mid_big_d3_c", "s_mid_huge_d3_c", "s_close_big_d3_c", "s_close_huge_d3_c")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d3_c", "s_auc_huge_d3_c", "s_open_big_d3_c", "s_open_huge_d3_c", "s_mid_big_d3_c", "s_mid_huge_d3_c", "s_close_big_d3_c", "s_close_huge_d3_c")),)


class L2CancelVGSOpenVsD0C(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vs_d0_c"
    cols = ("s_open_tiny_d0_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_d0_c")),)


class L2CancelVGSOpenVsD1C(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vs_d1_c"
    cols = ("s_open_tiny_d1_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_d1_c")),)


class L2CancelVGSOpenVsD2C(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vs_d2_c"
    cols = ("s_open_tiny_d2_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_d2_c")),)


class L2CancelVGSOpenVsD3C(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vs_d3_c"
    cols = ("s_open_tiny_d3_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_d3_c")),)


class L2CancelVGSOpenVmD0C(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vm_d0_c"
    cols = ("s_open_small_d0_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_small_d0_c")),)


class L2CancelVGSOpenVmD1C(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vm_d1_c"
    cols = ("s_open_small_d1_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_small_d1_c")),)


class L2CancelVGSOpenVmD2C(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vm_d2_c"
    cols = ("s_open_small_d2_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_small_d2_c")),)


class L2CancelVGSOpenVmD3C(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vm_d3_c"
    cols = ("s_open_small_d3_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_small_d3_c")),)


class L2CancelVGSOpenVlD0C(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vl_d0_c"
    cols = ("s_open_mid_d0_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_mid_d0_c")),)


class L2CancelVGSOpenVlD1C(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vl_d1_c"
    cols = ("s_open_mid_d1_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_mid_d1_c")),)


class L2CancelVGSOpenVlD2C(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vl_d2_c"
    cols = ("s_open_mid_d2_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_mid_d2_c")),)


class L2CancelVGSOpenVlD3C(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vl_d3_c"
    cols = ("s_open_mid_d3_c",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_mid_d3_c")),)


class L2CancelVGSOpenVxD0C(_Base):
    """开盘 9:30-10:00 大单 >100 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vx_d0_c"
    cols = ("s_open_big_d0_c", "s_open_huge_d0_c")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_big_d0_c", "s_open_huge_d0_c")),)


class L2CancelVGSOpenVxD1C(_Base):
    """开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vx_d1_c"
    cols = ("s_open_big_d1_c", "s_open_huge_d1_c")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_big_d1_c", "s_open_huge_d1_c")),)


class L2CancelVGSOpenVxD2C(_Base):
    """开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vx_d2_c"
    cols = ("s_open_big_d2_c", "s_open_huge_d2_c")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_big_d2_c", "s_open_huge_d2_c")),)


class L2CancelVGSOpenVxD3C(_Base):
    """开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vx_d3_c"
    cols = ("s_open_big_d3_c", "s_open_huge_d3_c")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_big_d3_c", "s_open_huge_d3_c")),)


class L2CancelVGSCloseVsD0C(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vs_d0_c"
    cols = ("s_close_tiny_d0_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_tiny_d0_c")),)


class L2CancelVGSCloseVsD1C(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vs_d1_c"
    cols = ("s_close_tiny_d1_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_tiny_d1_c")),)


class L2CancelVGSCloseVsD2C(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vs_d2_c"
    cols = ("s_close_tiny_d2_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_tiny_d2_c")),)


class L2CancelVGSCloseVsD3C(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vs_d3_c"
    cols = ("s_close_tiny_d3_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_tiny_d3_c")),)


class L2CancelVGSCloseVmD0C(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vm_d0_c"
    cols = ("s_close_small_d0_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_small_d0_c")),)


class L2CancelVGSCloseVmD1C(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vm_d1_c"
    cols = ("s_close_small_d1_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_small_d1_c")),)


class L2CancelVGSCloseVmD2C(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vm_d2_c"
    cols = ("s_close_small_d2_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_small_d2_c")),)


class L2CancelVGSCloseVmD3C(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vm_d3_c"
    cols = ("s_close_small_d3_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_small_d3_c")),)


class L2CancelVGSCloseVlD0C(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vl_d0_c"
    cols = ("s_close_mid_d0_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_mid_d0_c")),)


class L2CancelVGSCloseVlD1C(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vl_d1_c"
    cols = ("s_close_mid_d1_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_mid_d1_c")),)


class L2CancelVGSCloseVlD2C(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vl_d2_c"
    cols = ("s_close_mid_d2_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_mid_d2_c")),)


class L2CancelVGSCloseVlD3C(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vl_d3_c"
    cols = ("s_close_mid_d3_c",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_mid_d3_c")),)


class L2CancelVGSCloseVxD0C(_Base):
    """尾盘 14:30-15:00 大单 >100 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vx_d0_c"
    cols = ("s_close_big_d0_c", "s_close_huge_d0_c")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 卖单 委托价 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_big_d0_c", "s_close_huge_d0_c")),)


class L2CancelVGSCloseVxD1C(_Base):
    """尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vx_d1_c"
    cols = ("s_close_big_d1_c", "s_close_huge_d1_c")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_big_d1_c", "s_close_huge_d1_c")),)


class L2CancelVGSCloseVxD2C(_Base):
    """尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vx_d2_c"
    cols = ("s_close_big_d2_c", "s_close_huge_d2_c")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_big_d2_c", "s_close_huge_d2_c")),)


class L2CancelVGSCloseVxD3C(_Base):
    """尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| >1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vx_d3_c"
    cols = ("s_close_big_d3_c", "s_close_huge_d3_c")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| >1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_big_d3_c", "s_close_huge_d3_c")),)


class L2CancelVGSDayVsAllC(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全部撤单笔数 (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_all_c"
    cols = ("s_auc_tiny_d0_c", "s_auc_tiny_d1_c", "s_auc_tiny_d2_c", "s_auc_tiny_d3_c", "s_auc_tiny_nv_c", "s_open_tiny_d0_c", "s_open_tiny_d1_c", "s_open_tiny_d2_c", "s_open_tiny_d3_c", "s_open_tiny_nv_c", "s_mid_tiny_d0_c", "s_mid_tiny_d1_c", "s_mid_tiny_d2_c", "s_mid_tiny_d3_c", "s_mid_tiny_nv_c", "s_close_tiny_d0_c", "s_close_tiny_d1_c", "s_close_tiny_d2_c", "s_close_tiny_d3_c", "s_close_tiny_nv_c")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全部撤单笔数 (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d0_c", "s_auc_tiny_d1_c", "s_auc_tiny_d2_c", "s_auc_tiny_d3_c", "s_auc_tiny_nv_c", "s_open_tiny_d0_c", "s_open_tiny_d1_c", "s_open_tiny_d2_c", "s_open_tiny_d3_c", "s_open_tiny_nv_c", "s_mid_tiny_d0_c", "s_mid_tiny_d1_c", "s_mid_tiny_d2_c", "s_mid_tiny_d3_c", "s_mid_tiny_nv_c", "s_close_tiny_d0_c", "s_close_tiny_d1_c", "s_close_tiny_d2_c", "s_close_tiny_d3_c", "s_close_tiny_nv_c")),)


class L2CancelVGSDayVmAllC(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 全部撤单笔数 (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_all_c"
    cols = ("s_auc_small_d0_c", "s_auc_small_d1_c", "s_auc_small_d2_c", "s_auc_small_d3_c", "s_auc_small_nv_c", "s_open_small_d0_c", "s_open_small_d1_c", "s_open_small_d2_c", "s_open_small_d3_c", "s_open_small_nv_c", "s_mid_small_d0_c", "s_mid_small_d1_c", "s_mid_small_d2_c", "s_mid_small_d3_c", "s_mid_small_nv_c", "s_close_small_d0_c", "s_close_small_d1_c", "s_close_small_d2_c", "s_close_small_d3_c", "s_close_small_nv_c")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 中小单 4–20 万 卖单 全部撤单笔数 (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d0_c", "s_auc_small_d1_c", "s_auc_small_d2_c", "s_auc_small_d3_c", "s_auc_small_nv_c", "s_open_small_d0_c", "s_open_small_d1_c", "s_open_small_d2_c", "s_open_small_d3_c", "s_open_small_nv_c", "s_mid_small_d0_c", "s_mid_small_d1_c", "s_mid_small_d2_c", "s_mid_small_d3_c", "s_mid_small_nv_c", "s_close_small_d0_c", "s_close_small_d1_c", "s_close_small_d2_c", "s_close_small_d3_c", "s_close_small_nv_c")),)


class L2CancelVGSDayVlAllC(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 全部撤单笔数 (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_all_c"
    cols = ("s_auc_mid_d0_c", "s_auc_mid_d1_c", "s_auc_mid_d2_c", "s_auc_mid_d3_c", "s_auc_mid_nv_c", "s_open_mid_d0_c", "s_open_mid_d1_c", "s_open_mid_d2_c", "s_open_mid_d3_c", "s_open_mid_nv_c", "s_mid_mid_d0_c", "s_mid_mid_d1_c", "s_mid_mid_d2_c", "s_mid_mid_d3_c", "s_mid_mid_nv_c", "s_close_mid_d0_c", "s_close_mid_d1_c", "s_close_mid_d2_c", "s_close_mid_d3_c", "s_close_mid_nv_c")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 中大单 20–100 万 卖单 全部撤单笔数 (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d0_c", "s_auc_mid_d1_c", "s_auc_mid_d2_c", "s_auc_mid_d3_c", "s_auc_mid_nv_c", "s_open_mid_d0_c", "s_open_mid_d1_c", "s_open_mid_d2_c", "s_open_mid_d3_c", "s_open_mid_nv_c", "s_mid_mid_d0_c", "s_mid_mid_d1_c", "s_mid_mid_d2_c", "s_mid_mid_d3_c", "s_mid_mid_nv_c", "s_close_mid_d0_c", "s_close_mid_d1_c", "s_close_mid_d2_c", "s_close_mid_d3_c", "s_close_mid_nv_c")),)


class L2CancelVGSDayVxAllC(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全部撤单笔数 (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_all_c"
    cols = ("s_auc_big_d0_c", "s_auc_big_d1_c", "s_auc_big_d2_c", "s_auc_big_d3_c", "s_auc_big_nv_c", "s_auc_huge_d0_c", "s_auc_huge_d1_c", "s_auc_huge_d2_c", "s_auc_huge_d3_c", "s_auc_huge_nv_c", "s_open_big_d0_c", "s_open_big_d1_c", "s_open_big_d2_c", "s_open_big_d3_c", "s_open_big_nv_c", "s_open_huge_d0_c", "s_open_huge_d1_c", "s_open_huge_d2_c", "s_open_huge_d3_c", "s_open_huge_nv_c", "s_mid_big_d0_c", "s_mid_big_d1_c", "s_mid_big_d2_c", "s_mid_big_d3_c", "s_mid_big_nv_c", "s_mid_huge_d0_c", "s_mid_huge_d1_c", "s_mid_huge_d2_c", "s_mid_huge_d3_c", "s_mid_huge_nv_c", "s_close_big_d0_c", "s_close_big_d1_c", "s_close_big_d2_c", "s_close_big_d3_c", "s_close_big_nv_c", "s_close_huge_d0_c", "s_close_huge_d1_c", "s_close_huge_d2_c", "s_close_huge_d3_c", "s_close_huge_nv_c")
    transform_desc = "网格表 40 列求和: 全天 (四时段) 大单 >100 万 卖单 全部撤单笔数 (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d0_c", "s_auc_big_d1_c", "s_auc_big_d2_c", "s_auc_big_d3_c", "s_auc_big_nv_c", "s_auc_huge_d0_c", "s_auc_huge_d1_c", "s_auc_huge_d2_c", "s_auc_huge_d3_c", "s_auc_huge_nv_c", "s_open_big_d0_c", "s_open_big_d1_c", "s_open_big_d2_c", "s_open_big_d3_c", "s_open_big_nv_c", "s_open_huge_d0_c", "s_open_huge_d1_c", "s_open_huge_d2_c", "s_open_huge_d3_c", "s_open_huge_nv_c", "s_mid_big_d0_c", "s_mid_big_d1_c", "s_mid_big_d2_c", "s_mid_big_d3_c", "s_mid_big_nv_c", "s_mid_huge_d0_c", "s_mid_huge_d1_c", "s_mid_huge_d2_c", "s_mid_huge_d3_c", "s_mid_huge_nv_c", "s_close_big_d0_c", "s_close_big_d1_c", "s_close_big_d2_c", "s_close_big_d3_c", "s_close_big_nv_c", "s_close_huge_d0_c", "s_close_huge_d1_c", "s_close_huge_d2_c", "s_close_huge_d3_c", "s_close_huge_nv_c")),)


class L2CancelVGSDayVsD0A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_d0_a"
    cols = ("s_auc_tiny_d0_a", "s_open_tiny_d0_a", "s_mid_tiny_d0_a", "s_close_tiny_d0_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d0_a", "s_open_tiny_d0_a", "s_mid_tiny_d0_a", "s_close_tiny_d0_a")),)


class L2CancelVGSDayVsD1A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_d1_a"
    cols = ("s_auc_tiny_d1_a", "s_open_tiny_d1_a", "s_mid_tiny_d1_a", "s_close_tiny_d1_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d1_a", "s_open_tiny_d1_a", "s_mid_tiny_d1_a", "s_close_tiny_d1_a")),)


class L2CancelVGSDayVsD2A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_d2_a"
    cols = ("s_auc_tiny_d2_a", "s_open_tiny_d2_a", "s_mid_tiny_d2_a", "s_close_tiny_d2_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d2_a", "s_open_tiny_d2_a", "s_mid_tiny_d2_a", "s_close_tiny_d2_a")),)


class L2CancelVGSDayVsD3A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_d3_a"
    cols = ("s_auc_tiny_d3_a", "s_open_tiny_d3_a", "s_mid_tiny_d3_a", "s_close_tiny_d3_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d3_a", "s_open_tiny_d3_a", "s_mid_tiny_d3_a", "s_close_tiny_d3_a")),)


class L2CancelVGSDayVmD0A(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_d0_a"
    cols = ("s_auc_small_d0_a", "s_open_small_d0_a", "s_mid_small_d0_a", "s_close_small_d0_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d0_a", "s_open_small_d0_a", "s_mid_small_d0_a", "s_close_small_d0_a")),)


class L2CancelVGSDayVmD1A(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_d1_a"
    cols = ("s_auc_small_d1_a", "s_open_small_d1_a", "s_mid_small_d1_a", "s_close_small_d1_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d1_a", "s_open_small_d1_a", "s_mid_small_d1_a", "s_close_small_d1_a")),)


class L2CancelVGSDayVmD2A(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_d2_a"
    cols = ("s_auc_small_d2_a", "s_open_small_d2_a", "s_mid_small_d2_a", "s_close_small_d2_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d2_a", "s_open_small_d2_a", "s_mid_small_d2_a", "s_close_small_d2_a")),)


class L2CancelVGSDayVmD3A(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_d3_a"
    cols = ("s_auc_small_d3_a", "s_open_small_d3_a", "s_mid_small_d3_a", "s_close_small_d3_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d3_a", "s_open_small_d3_a", "s_mid_small_d3_a", "s_close_small_d3_a")),)


class L2CancelVGSDayVlD0A(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_d0_a"
    cols = ("s_auc_mid_d0_a", "s_open_mid_d0_a", "s_mid_mid_d0_a", "s_close_mid_d0_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d0_a", "s_open_mid_d0_a", "s_mid_mid_d0_a", "s_close_mid_d0_a")),)


class L2CancelVGSDayVlD1A(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_d1_a"
    cols = ("s_auc_mid_d1_a", "s_open_mid_d1_a", "s_mid_mid_d1_a", "s_close_mid_d1_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d1_a", "s_open_mid_d1_a", "s_mid_mid_d1_a", "s_close_mid_d1_a")),)


class L2CancelVGSDayVlD2A(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_d2_a"
    cols = ("s_auc_mid_d2_a", "s_open_mid_d2_a", "s_mid_mid_d2_a", "s_close_mid_d2_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d2_a", "s_open_mid_d2_a", "s_mid_mid_d2_a", "s_close_mid_d2_a")),)


class L2CancelVGSDayVlD3A(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_d3_a"
    cols = ("s_auc_mid_d3_a", "s_open_mid_d3_a", "s_mid_mid_d3_a", "s_close_mid_d3_a")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d3_a", "s_open_mid_d3_a", "s_mid_mid_d3_a", "s_close_mid_d3_a")),)


class L2CancelVGSDayVxD0A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_d0_a"
    cols = ("s_auc_big_d0_a", "s_auc_huge_d0_a", "s_open_big_d0_a", "s_open_huge_d0_a", "s_mid_big_d0_a", "s_mid_huge_d0_a", "s_close_big_d0_a", "s_close_huge_d0_a")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d0_a", "s_auc_huge_d0_a", "s_open_big_d0_a", "s_open_huge_d0_a", "s_mid_big_d0_a", "s_mid_huge_d0_a", "s_close_big_d0_a", "s_close_huge_d0_a")),)


class L2CancelVGSDayVxD1A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_d1_a"
    cols = ("s_auc_big_d1_a", "s_auc_huge_d1_a", "s_open_big_d1_a", "s_open_huge_d1_a", "s_mid_big_d1_a", "s_mid_huge_d1_a", "s_close_big_d1_a", "s_close_huge_d1_a")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d1_a", "s_auc_huge_d1_a", "s_open_big_d1_a", "s_open_huge_d1_a", "s_mid_big_d1_a", "s_mid_huge_d1_a", "s_close_big_d1_a", "s_close_huge_d1_a")),)


class L2CancelVGSDayVxD2A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_d2_a"
    cols = ("s_auc_big_d2_a", "s_auc_huge_d2_a", "s_open_big_d2_a", "s_open_huge_d2_a", "s_mid_big_d2_a", "s_mid_huge_d2_a", "s_close_big_d2_a", "s_close_huge_d2_a")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d2_a", "s_auc_huge_d2_a", "s_open_big_d2_a", "s_open_huge_d2_a", "s_mid_big_d2_a", "s_mid_huge_d2_a", "s_close_big_d2_a", "s_close_huge_d2_a")),)


class L2CancelVGSDayVxD3A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_d3_a"
    cols = ("s_auc_big_d3_a", "s_auc_huge_d3_a", "s_open_big_d3_a", "s_open_huge_d3_a", "s_mid_big_d3_a", "s_mid_huge_d3_a", "s_close_big_d3_a", "s_close_huge_d3_a")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d3_a", "s_auc_huge_d3_a", "s_open_big_d3_a", "s_open_huge_d3_a", "s_mid_big_d3_a", "s_mid_huge_d3_a", "s_close_big_d3_a", "s_close_huge_d3_a")),)


class L2CancelVGSOpenVsD0A(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vs_d0_a"
    cols = ("s_open_tiny_d0_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_d0_a")),)


class L2CancelVGSOpenVsD1A(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vs_d1_a"
    cols = ("s_open_tiny_d1_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_d1_a")),)


class L2CancelVGSOpenVsD2A(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vs_d2_a"
    cols = ("s_open_tiny_d2_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_d2_a")),)


class L2CancelVGSOpenVsD3A(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vs_d3_a"
    cols = ("s_open_tiny_d3_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_d3_a")),)


class L2CancelVGSOpenVmD0A(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vm_d0_a"
    cols = ("s_open_small_d0_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_small_d0_a")),)


class L2CancelVGSOpenVmD1A(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vm_d1_a"
    cols = ("s_open_small_d1_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_small_d1_a")),)


class L2CancelVGSOpenVmD2A(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vm_d2_a"
    cols = ("s_open_small_d2_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_small_d2_a")),)


class L2CancelVGSOpenVmD3A(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vm_d3_a"
    cols = ("s_open_small_d3_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_small_d3_a")),)


class L2CancelVGSOpenVlD0A(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vl_d0_a"
    cols = ("s_open_mid_d0_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_mid_d0_a")),)


class L2CancelVGSOpenVlD1A(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vl_d1_a"
    cols = ("s_open_mid_d1_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_mid_d1_a")),)


class L2CancelVGSOpenVlD2A(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vl_d2_a"
    cols = ("s_open_mid_d2_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_mid_d2_a")),)


class L2CancelVGSOpenVlD3A(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vl_d3_a"
    cols = ("s_open_mid_d3_a",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_mid_d3_a")),)


class L2CancelVGSOpenVxD0A(_Base):
    """开盘 9:30-10:00 大单 >100 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vx_d0_a"
    cols = ("s_open_big_d0_a", "s_open_huge_d0_a")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_big_d0_a", "s_open_huge_d0_a")),)


class L2CancelVGSOpenVxD1A(_Base):
    """开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vx_d1_a"
    cols = ("s_open_big_d1_a", "s_open_huge_d1_a")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_big_d1_a", "s_open_huge_d1_a")),)


class L2CancelVGSOpenVxD2A(_Base):
    """开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vx_d2_a"
    cols = ("s_open_big_d2_a", "s_open_huge_d2_a")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_big_d2_a", "s_open_huge_d2_a")),)


class L2CancelVGSOpenVxD3A(_Base):
    """开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vx_d3_a"
    cols = ("s_open_big_d3_a", "s_open_huge_d3_a")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_big_d3_a", "s_open_huge_d3_a")),)


class L2CancelVGSCloseVsD0A(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vs_d0_a"
    cols = ("s_close_tiny_d0_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_tiny_d0_a")),)


class L2CancelVGSCloseVsD1A(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vs_d1_a"
    cols = ("s_close_tiny_d1_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_tiny_d1_a")),)


class L2CancelVGSCloseVsD2A(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vs_d2_a"
    cols = ("s_close_tiny_d2_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_tiny_d2_a")),)


class L2CancelVGSCloseVsD3A(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vs_d3_a"
    cols = ("s_close_tiny_d3_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_tiny_d3_a")),)


class L2CancelVGSCloseVmD0A(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vm_d0_a"
    cols = ("s_close_small_d0_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_small_d0_a")),)


class L2CancelVGSCloseVmD1A(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vm_d1_a"
    cols = ("s_close_small_d1_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_small_d1_a")),)


class L2CancelVGSCloseVmD2A(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vm_d2_a"
    cols = ("s_close_small_d2_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_small_d2_a")),)


class L2CancelVGSCloseVmD3A(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vm_d3_a"
    cols = ("s_close_small_d3_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_small_d3_a")),)


class L2CancelVGSCloseVlD0A(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vl_d0_a"
    cols = ("s_close_mid_d0_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_mid_d0_a")),)


class L2CancelVGSCloseVlD1A(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vl_d1_a"
    cols = ("s_close_mid_d1_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_mid_d1_a")),)


class L2CancelVGSCloseVlD2A(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vl_d2_a"
    cols = ("s_close_mid_d2_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_mid_d2_a")),)


class L2CancelVGSCloseVlD3A(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vl_d3_a"
    cols = ("s_close_mid_d3_a",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_mid_d3_a")),)


class L2CancelVGSCloseVxD0A(_Base):
    """尾盘 14:30-15:00 大单 >100 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vx_d0_a"
    cols = ("s_close_big_d0_a", "s_close_huge_d0_a")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 卖单 委托价 VWAP ±0.1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_big_d0_a", "s_close_huge_d0_a")),)


class L2CancelVGSCloseVxD1A(_Base):
    """尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vx_d1_a"
    cols = ("s_close_big_d1_a", "s_close_huge_d1_a")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_big_d1_a", "s_close_huge_d1_a")),)


class L2CancelVGSCloseVxD2A(_Base):
    """尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vx_d2_a"
    cols = ("s_close_big_d2_a", "s_close_huge_d2_a")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_big_d2_a", "s_close_huge_d2_a")),)


class L2CancelVGSCloseVxD3A(_Base):
    """尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vx_d3_a"
    cols = ("s_close_big_d3_a", "s_close_huge_d3_a")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| >1% 的被撤订单委托金额 (元)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_big_d3_a", "s_close_huge_d3_a")),)


class L2CancelVGSDayVsAllA(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_all_a"
    cols = ("s_auc_tiny_d0_a", "s_auc_tiny_d1_a", "s_auc_tiny_d2_a", "s_auc_tiny_d3_a", "s_auc_tiny_nv_a", "s_open_tiny_d0_a", "s_open_tiny_d1_a", "s_open_tiny_d2_a", "s_open_tiny_d3_a", "s_open_tiny_nv_a", "s_mid_tiny_d0_a", "s_mid_tiny_d1_a", "s_mid_tiny_d2_a", "s_mid_tiny_d3_a", "s_mid_tiny_nv_a", "s_close_tiny_d0_a", "s_close_tiny_d1_a", "s_close_tiny_d2_a", "s_close_tiny_d3_a", "s_close_tiny_nv_a")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d0_a", "s_auc_tiny_d1_a", "s_auc_tiny_d2_a", "s_auc_tiny_d3_a", "s_auc_tiny_nv_a", "s_open_tiny_d0_a", "s_open_tiny_d1_a", "s_open_tiny_d2_a", "s_open_tiny_d3_a", "s_open_tiny_nv_a", "s_mid_tiny_d0_a", "s_mid_tiny_d1_a", "s_mid_tiny_d2_a", "s_mid_tiny_d3_a", "s_mid_tiny_nv_a", "s_close_tiny_d0_a", "s_close_tiny_d1_a", "s_close_tiny_d2_a", "s_close_tiny_d3_a", "s_close_tiny_nv_a")),)


class L2CancelVGSDayVmAllA(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_all_a"
    cols = ("s_auc_small_d0_a", "s_auc_small_d1_a", "s_auc_small_d2_a", "s_auc_small_d3_a", "s_auc_small_nv_a", "s_open_small_d0_a", "s_open_small_d1_a", "s_open_small_d2_a", "s_open_small_d3_a", "s_open_small_nv_a", "s_mid_small_d0_a", "s_mid_small_d1_a", "s_mid_small_d2_a", "s_mid_small_d3_a", "s_mid_small_nv_a", "s_close_small_d0_a", "s_close_small_d1_a", "s_close_small_d2_a", "s_close_small_d3_a", "s_close_small_nv_a")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 中小单 4–20 万 卖单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d0_a", "s_auc_small_d1_a", "s_auc_small_d2_a", "s_auc_small_d3_a", "s_auc_small_nv_a", "s_open_small_d0_a", "s_open_small_d1_a", "s_open_small_d2_a", "s_open_small_d3_a", "s_open_small_nv_a", "s_mid_small_d0_a", "s_mid_small_d1_a", "s_mid_small_d2_a", "s_mid_small_d3_a", "s_mid_small_nv_a", "s_close_small_d0_a", "s_close_small_d1_a", "s_close_small_d2_a", "s_close_small_d3_a", "s_close_small_nv_a")),)


class L2CancelVGSDayVlAllA(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_all_a"
    cols = ("s_auc_mid_d0_a", "s_auc_mid_d1_a", "s_auc_mid_d2_a", "s_auc_mid_d3_a", "s_auc_mid_nv_a", "s_open_mid_d0_a", "s_open_mid_d1_a", "s_open_mid_d2_a", "s_open_mid_d3_a", "s_open_mid_nv_a", "s_mid_mid_d0_a", "s_mid_mid_d1_a", "s_mid_mid_d2_a", "s_mid_mid_d3_a", "s_mid_mid_nv_a", "s_close_mid_d0_a", "s_close_mid_d1_a", "s_close_mid_d2_a", "s_close_mid_d3_a", "s_close_mid_nv_a")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 中大单 20–100 万 卖单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d0_a", "s_auc_mid_d1_a", "s_auc_mid_d2_a", "s_auc_mid_d3_a", "s_auc_mid_nv_a", "s_open_mid_d0_a", "s_open_mid_d1_a", "s_open_mid_d2_a", "s_open_mid_d3_a", "s_open_mid_nv_a", "s_mid_mid_d0_a", "s_mid_mid_d1_a", "s_mid_mid_d2_a", "s_mid_mid_d3_a", "s_mid_mid_nv_a", "s_close_mid_d0_a", "s_close_mid_d1_a", "s_close_mid_d2_a", "s_close_mid_d3_a", "s_close_mid_nv_a")),)


class L2CancelVGSDayVxAllA(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_all_a"
    cols = ("s_auc_big_d0_a", "s_auc_big_d1_a", "s_auc_big_d2_a", "s_auc_big_d3_a", "s_auc_big_nv_a", "s_auc_huge_d0_a", "s_auc_huge_d1_a", "s_auc_huge_d2_a", "s_auc_huge_d3_a", "s_auc_huge_nv_a", "s_open_big_d0_a", "s_open_big_d1_a", "s_open_big_d2_a", "s_open_big_d3_a", "s_open_big_nv_a", "s_open_huge_d0_a", "s_open_huge_d1_a", "s_open_huge_d2_a", "s_open_huge_d3_a", "s_open_huge_nv_a", "s_mid_big_d0_a", "s_mid_big_d1_a", "s_mid_big_d2_a", "s_mid_big_d3_a", "s_mid_big_nv_a", "s_mid_huge_d0_a", "s_mid_huge_d1_a", "s_mid_huge_d2_a", "s_mid_huge_d3_a", "s_mid_huge_nv_a", "s_close_big_d0_a", "s_close_big_d1_a", "s_close_big_d2_a", "s_close_big_d3_a", "s_close_big_nv_a", "s_close_huge_d0_a", "s_close_huge_d1_a", "s_close_huge_d2_a", "s_close_huge_d3_a", "s_close_huge_nv_a")
    transform_desc = "网格表 40 列求和: 全天 (四时段) 大单 >100 万 卖单 全部被撤订单委托金额 (元) (分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d0_a", "s_auc_big_d1_a", "s_auc_big_d2_a", "s_auc_big_d3_a", "s_auc_big_nv_a", "s_auc_huge_d0_a", "s_auc_huge_d1_a", "s_auc_huge_d2_a", "s_auc_huge_d3_a", "s_auc_huge_nv_a", "s_open_big_d0_a", "s_open_big_d1_a", "s_open_big_d2_a", "s_open_big_d3_a", "s_open_big_nv_a", "s_open_huge_d0_a", "s_open_huge_d1_a", "s_open_huge_d2_a", "s_open_huge_d3_a", "s_open_huge_nv_a", "s_mid_big_d0_a", "s_mid_big_d1_a", "s_mid_big_d2_a", "s_mid_big_d3_a", "s_mid_big_nv_a", "s_mid_huge_d0_a", "s_mid_huge_d1_a", "s_mid_huge_d2_a", "s_mid_huge_d3_a", "s_mid_huge_nv_a", "s_close_big_d0_a", "s_close_big_d1_a", "s_close_big_d2_a", "s_close_big_d3_a", "s_close_big_nv_a", "s_close_huge_d0_a", "s_close_huge_d1_a", "s_close_huge_d2_a", "s_close_huge_d3_a", "s_close_huge_nv_a")),)


class L2CancelVGBDayVsD0Q(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_d0_q"
    cols = ("b_auc_tiny_d0_q", "b_open_tiny_d0_q", "b_mid_tiny_d0_q", "b_close_tiny_d0_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d0_q", "b_open_tiny_d0_q", "b_mid_tiny_d0_q", "b_close_tiny_d0_q")),)


class L2CancelVGBDayVsD1Q(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_d1_q"
    cols = ("b_auc_tiny_d1_q", "b_open_tiny_d1_q", "b_mid_tiny_d1_q", "b_close_tiny_d1_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d1_q", "b_open_tiny_d1_q", "b_mid_tiny_d1_q", "b_close_tiny_d1_q")),)


class L2CancelVGBDayVsD2Q(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_d2_q"
    cols = ("b_auc_tiny_d2_q", "b_open_tiny_d2_q", "b_mid_tiny_d2_q", "b_close_tiny_d2_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d2_q", "b_open_tiny_d2_q", "b_mid_tiny_d2_q", "b_close_tiny_d2_q")),)


class L2CancelVGBDayVsD3Q(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_d3_q"
    cols = ("b_auc_tiny_d3_q", "b_open_tiny_d3_q", "b_mid_tiny_d3_q", "b_close_tiny_d3_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d3_q", "b_open_tiny_d3_q", "b_mid_tiny_d3_q", "b_close_tiny_d3_q")),)


class L2CancelVGBDayVmD0Q(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_d0_q"
    cols = ("b_auc_small_d0_q", "b_open_small_d0_q", "b_mid_small_d0_q", "b_close_small_d0_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d0_q", "b_open_small_d0_q", "b_mid_small_d0_q", "b_close_small_d0_q")),)


class L2CancelVGBDayVmD1Q(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_d1_q"
    cols = ("b_auc_small_d1_q", "b_open_small_d1_q", "b_mid_small_d1_q", "b_close_small_d1_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d1_q", "b_open_small_d1_q", "b_mid_small_d1_q", "b_close_small_d1_q")),)


class L2CancelVGBDayVmD2Q(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_d2_q"
    cols = ("b_auc_small_d2_q", "b_open_small_d2_q", "b_mid_small_d2_q", "b_close_small_d2_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d2_q", "b_open_small_d2_q", "b_mid_small_d2_q", "b_close_small_d2_q")),)


class L2CancelVGBDayVmD3Q(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_d3_q"
    cols = ("b_auc_small_d3_q", "b_open_small_d3_q", "b_mid_small_d3_q", "b_close_small_d3_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d3_q", "b_open_small_d3_q", "b_mid_small_d3_q", "b_close_small_d3_q")),)


class L2CancelVGBDayVlD0Q(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_d0_q"
    cols = ("b_auc_mid_d0_q", "b_open_mid_d0_q", "b_mid_mid_d0_q", "b_close_mid_d0_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d0_q", "b_open_mid_d0_q", "b_mid_mid_d0_q", "b_close_mid_d0_q")),)


class L2CancelVGBDayVlD1Q(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_d1_q"
    cols = ("b_auc_mid_d1_q", "b_open_mid_d1_q", "b_mid_mid_d1_q", "b_close_mid_d1_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d1_q", "b_open_mid_d1_q", "b_mid_mid_d1_q", "b_close_mid_d1_q")),)


class L2CancelVGBDayVlD2Q(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_d2_q"
    cols = ("b_auc_mid_d2_q", "b_open_mid_d2_q", "b_mid_mid_d2_q", "b_close_mid_d2_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d2_q", "b_open_mid_d2_q", "b_mid_mid_d2_q", "b_close_mid_d2_q")),)


class L2CancelVGBDayVlD3Q(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_d3_q"
    cols = ("b_auc_mid_d3_q", "b_open_mid_d3_q", "b_mid_mid_d3_q", "b_close_mid_d3_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d3_q", "b_open_mid_d3_q", "b_mid_mid_d3_q", "b_close_mid_d3_q")),)


class L2CancelVGBDayVxD0Q(_Base):
    """全天 (四时段) 大单 >100 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_d0_q"
    cols = ("b_auc_big_d0_q", "b_auc_huge_d0_q", "b_open_big_d0_q", "b_open_huge_d0_q", "b_mid_big_d0_q", "b_mid_huge_d0_q", "b_close_big_d0_q", "b_close_huge_d0_q")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d0_q", "b_auc_huge_d0_q", "b_open_big_d0_q", "b_open_huge_d0_q", "b_mid_big_d0_q", "b_mid_huge_d0_q", "b_close_big_d0_q", "b_close_huge_d0_q")),)


class L2CancelVGBDayVxD1Q(_Base):
    """全天 (四时段) 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_d1_q"
    cols = ("b_auc_big_d1_q", "b_auc_huge_d1_q", "b_open_big_d1_q", "b_open_huge_d1_q", "b_mid_big_d1_q", "b_mid_huge_d1_q", "b_close_big_d1_q", "b_close_huge_d1_q")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d1_q", "b_auc_huge_d1_q", "b_open_big_d1_q", "b_open_huge_d1_q", "b_mid_big_d1_q", "b_mid_huge_d1_q", "b_close_big_d1_q", "b_close_huge_d1_q")),)


class L2CancelVGBDayVxD2Q(_Base):
    """全天 (四时段) 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_d2_q"
    cols = ("b_auc_big_d2_q", "b_auc_huge_d2_q", "b_open_big_d2_q", "b_open_huge_d2_q", "b_mid_big_d2_q", "b_mid_huge_d2_q", "b_close_big_d2_q", "b_close_huge_d2_q")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d2_q", "b_auc_huge_d2_q", "b_open_big_d2_q", "b_open_huge_d2_q", "b_mid_big_d2_q", "b_mid_huge_d2_q", "b_close_big_d2_q", "b_close_huge_d2_q")),)


class L2CancelVGBDayVxD3Q(_Base):
    """全天 (四时段) 大单 >100 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_d3_q"
    cols = ("b_auc_big_d3_q", "b_auc_huge_d3_q", "b_open_big_d3_q", "b_open_huge_d3_q", "b_mid_big_d3_q", "b_mid_huge_d3_q", "b_close_big_d3_q", "b_close_huge_d3_q")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d3_q", "b_auc_huge_d3_q", "b_open_big_d3_q", "b_open_huge_d3_q", "b_mid_big_d3_q", "b_mid_huge_d3_q", "b_close_big_d3_q", "b_close_huge_d3_q")),)


class L2CancelVGBOpenVsD0Q(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vs_d0_q"
    cols = ("b_open_tiny_d0_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_d0_q")),)


class L2CancelVGBOpenVsD1Q(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vs_d1_q"
    cols = ("b_open_tiny_d1_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_d1_q")),)


class L2CancelVGBOpenVsD2Q(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vs_d2_q"
    cols = ("b_open_tiny_d2_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_d2_q")),)


class L2CancelVGBOpenVsD3Q(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vs_d3_q"
    cols = ("b_open_tiny_d3_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_d3_q")),)


class L2CancelVGBOpenVmD0Q(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vm_d0_q"
    cols = ("b_open_small_d0_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_small_d0_q")),)


class L2CancelVGBOpenVmD1Q(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vm_d1_q"
    cols = ("b_open_small_d1_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_small_d1_q")),)


class L2CancelVGBOpenVmD2Q(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vm_d2_q"
    cols = ("b_open_small_d2_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_small_d2_q")),)


class L2CancelVGBOpenVmD3Q(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vm_d3_q"
    cols = ("b_open_small_d3_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_small_d3_q")),)


class L2CancelVGBOpenVlD0Q(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vl_d0_q"
    cols = ("b_open_mid_d0_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_mid_d0_q")),)


class L2CancelVGBOpenVlD1Q(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vl_d1_q"
    cols = ("b_open_mid_d1_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_mid_d1_q")),)


class L2CancelVGBOpenVlD2Q(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vl_d2_q"
    cols = ("b_open_mid_d2_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_mid_d2_q")),)


class L2CancelVGBOpenVlD3Q(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vl_d3_q"
    cols = ("b_open_mid_d3_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_mid_d3_q")),)


class L2CancelVGBOpenVxD0Q(_Base):
    """开盘 9:30-10:00 大单 >100 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vx_d0_q"
    cols = ("b_open_big_d0_q", "b_open_huge_d0_q")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_big_d0_q", "b_open_huge_d0_q")),)


class L2CancelVGBOpenVxD1Q(_Base):
    """开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vx_d1_q"
    cols = ("b_open_big_d1_q", "b_open_huge_d1_q")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_big_d1_q", "b_open_huge_d1_q")),)


class L2CancelVGBOpenVxD2Q(_Base):
    """开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vx_d2_q"
    cols = ("b_open_big_d2_q", "b_open_huge_d2_q")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_big_d2_q", "b_open_huge_d2_q")),)


class L2CancelVGBOpenVxD3Q(_Base):
    """开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_open_vx_d3_q"
    cols = ("b_open_big_d3_q", "b_open_huge_d3_q")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_big_d3_q", "b_open_huge_d3_q")),)


class L2CancelVGBCloseVsD0Q(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vs_d0_q"
    cols = ("b_close_tiny_d0_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_tiny_d0_q")),)


class L2CancelVGBCloseVsD1Q(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vs_d1_q"
    cols = ("b_close_tiny_d1_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_tiny_d1_q")),)


class L2CancelVGBCloseVsD2Q(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vs_d2_q"
    cols = ("b_close_tiny_d2_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_tiny_d2_q")),)


class L2CancelVGBCloseVsD3Q(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vs_d3_q"
    cols = ("b_close_tiny_d3_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_tiny_d3_q")),)


class L2CancelVGBCloseVmD0Q(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vm_d0_q"
    cols = ("b_close_small_d0_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_small_d0_q")),)


class L2CancelVGBCloseVmD1Q(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vm_d1_q"
    cols = ("b_close_small_d1_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_small_d1_q")),)


class L2CancelVGBCloseVmD2Q(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vm_d2_q"
    cols = ("b_close_small_d2_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_small_d2_q")),)


class L2CancelVGBCloseVmD3Q(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vm_d3_q"
    cols = ("b_close_small_d3_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_small_d3_q")),)


class L2CancelVGBCloseVlD0Q(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vl_d0_q"
    cols = ("b_close_mid_d0_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_mid_d0_q")),)


class L2CancelVGBCloseVlD1Q(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vl_d1_q"
    cols = ("b_close_mid_d1_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_mid_d1_q")),)


class L2CancelVGBCloseVlD2Q(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vl_d2_q"
    cols = ("b_close_mid_d2_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_mid_d2_q")),)


class L2CancelVGBCloseVlD3Q(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vl_d3_q"
    cols = ("b_close_mid_d3_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_mid_d3_q")),)


class L2CancelVGBCloseVxD0Q(_Base):
    """尾盘 14:30-15:00 大单 >100 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vx_d0_q"
    cols = ("b_close_big_d0_q", "b_close_huge_d0_q")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 买单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_big_d0_q", "b_close_huge_d0_q")),)


class L2CancelVGBCloseVxD1Q(_Base):
    """尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vx_d1_q"
    cols = ("b_close_big_d1_q", "b_close_huge_d1_q")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_big_d1_q", "b_close_huge_d1_q")),)


class L2CancelVGBCloseVxD2Q(_Base):
    """尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vx_d2_q"
    cols = ("b_close_big_d2_q", "b_close_huge_d2_q")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_big_d2_q", "b_close_huge_d2_q")),)


class L2CancelVGBCloseVxD3Q(_Base):
    """尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_close_vx_d3_q"
    cols = ("b_close_big_d3_q", "b_close_huge_d3_q")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 买单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_close_big_d3_q", "b_close_huge_d3_q")),)


class L2CancelVGBDayVsAllQ(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全部撤单金额 (元, 分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vs_all_q"
    cols = ("b_auc_tiny_d0_q", "b_auc_tiny_d1_q", "b_auc_tiny_d2_q", "b_auc_tiny_d3_q", "b_auc_tiny_nv_q", "b_open_tiny_d0_q", "b_open_tiny_d1_q", "b_open_tiny_d2_q", "b_open_tiny_d3_q", "b_open_tiny_nv_q", "b_mid_tiny_d0_q", "b_mid_tiny_d1_q", "b_mid_tiny_d2_q", "b_mid_tiny_d3_q", "b_mid_tiny_nv_q", "b_close_tiny_d0_q", "b_close_tiny_d1_q", "b_close_tiny_d2_q", "b_close_tiny_d3_q", "b_close_tiny_nv_q")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 小单 ≤4 万 买单 全部撤单金额 (元, 分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_d0_q", "b_auc_tiny_d1_q", "b_auc_tiny_d2_q", "b_auc_tiny_d3_q", "b_auc_tiny_nv_q", "b_open_tiny_d0_q", "b_open_tiny_d1_q", "b_open_tiny_d2_q", "b_open_tiny_d3_q", "b_open_tiny_nv_q", "b_mid_tiny_d0_q", "b_mid_tiny_d1_q", "b_mid_tiny_d2_q", "b_mid_tiny_d3_q", "b_mid_tiny_nv_q", "b_close_tiny_d0_q", "b_close_tiny_d1_q", "b_close_tiny_d2_q", "b_close_tiny_d3_q", "b_close_tiny_nv_q")),)


class L2CancelVGBDayVmAllQ(_Base):
    """全天 (四时段) 中小单 4–20 万 买单 全部撤单金额 (元, 分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vm_all_q"
    cols = ("b_auc_small_d0_q", "b_auc_small_d1_q", "b_auc_small_d2_q", "b_auc_small_d3_q", "b_auc_small_nv_q", "b_open_small_d0_q", "b_open_small_d1_q", "b_open_small_d2_q", "b_open_small_d3_q", "b_open_small_nv_q", "b_mid_small_d0_q", "b_mid_small_d1_q", "b_mid_small_d2_q", "b_mid_small_d3_q", "b_mid_small_nv_q", "b_close_small_d0_q", "b_close_small_d1_q", "b_close_small_d2_q", "b_close_small_d3_q", "b_close_small_nv_q")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 中小单 4–20 万 买单 全部撤单金额 (元, 分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_small_d0_q", "b_auc_small_d1_q", "b_auc_small_d2_q", "b_auc_small_d3_q", "b_auc_small_nv_q", "b_open_small_d0_q", "b_open_small_d1_q", "b_open_small_d2_q", "b_open_small_d3_q", "b_open_small_nv_q", "b_mid_small_d0_q", "b_mid_small_d1_q", "b_mid_small_d2_q", "b_mid_small_d3_q", "b_mid_small_nv_q", "b_close_small_d0_q", "b_close_small_d1_q", "b_close_small_d2_q", "b_close_small_d3_q", "b_close_small_nv_q")),)


class L2CancelVGBDayVlAllQ(_Base):
    """全天 (四时段) 中大单 20–100 万 买单 全部撤单金额 (元, 分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vl_all_q"
    cols = ("b_auc_mid_d0_q", "b_auc_mid_d1_q", "b_auc_mid_d2_q", "b_auc_mid_d3_q", "b_auc_mid_nv_q", "b_open_mid_d0_q", "b_open_mid_d1_q", "b_open_mid_d2_q", "b_open_mid_d3_q", "b_open_mid_nv_q", "b_mid_mid_d0_q", "b_mid_mid_d1_q", "b_mid_mid_d2_q", "b_mid_mid_d3_q", "b_mid_mid_nv_q", "b_close_mid_d0_q", "b_close_mid_d1_q", "b_close_mid_d2_q", "b_close_mid_d3_q", "b_close_mid_nv_q")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 中大单 20–100 万 买单 全部撤单金额 (元, 分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_mid_d0_q", "b_auc_mid_d1_q", "b_auc_mid_d2_q", "b_auc_mid_d3_q", "b_auc_mid_nv_q", "b_open_mid_d0_q", "b_open_mid_d1_q", "b_open_mid_d2_q", "b_open_mid_d3_q", "b_open_mid_nv_q", "b_mid_mid_d0_q", "b_mid_mid_d1_q", "b_mid_mid_d2_q", "b_mid_mid_d3_q", "b_mid_mid_nv_q", "b_close_mid_d0_q", "b_close_mid_d1_q", "b_close_mid_d2_q", "b_close_mid_d3_q", "b_close_mid_nv_q")),)


class L2CancelVGBDayVxAllQ(_Base):
    """全天 (四时段) 大单 >100 万 买单 全部撤单金额 (元, 分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_b_day_vx_all_q"
    cols = ("b_auc_big_d0_q", "b_auc_big_d1_q", "b_auc_big_d2_q", "b_auc_big_d3_q", "b_auc_big_nv_q", "b_auc_huge_d0_q", "b_auc_huge_d1_q", "b_auc_huge_d2_q", "b_auc_huge_d3_q", "b_auc_huge_nv_q", "b_open_big_d0_q", "b_open_big_d1_q", "b_open_big_d2_q", "b_open_big_d3_q", "b_open_big_nv_q", "b_open_huge_d0_q", "b_open_huge_d1_q", "b_open_huge_d2_q", "b_open_huge_d3_q", "b_open_huge_nv_q", "b_mid_big_d0_q", "b_mid_big_d1_q", "b_mid_big_d2_q", "b_mid_big_d3_q", "b_mid_big_nv_q", "b_mid_huge_d0_q", "b_mid_huge_d1_q", "b_mid_huge_d2_q", "b_mid_huge_d3_q", "b_mid_huge_nv_q", "b_close_big_d0_q", "b_close_big_d1_q", "b_close_big_d2_q", "b_close_big_d3_q", "b_close_big_nv_q", "b_close_huge_d0_q", "b_close_huge_d1_q", "b_close_huge_d2_q", "b_close_huge_d3_q", "b_close_huge_nv_q")
    transform_desc = "网格表 40 列求和: 全天 (四时段) 大单 >100 万 买单 全部撤单金额 (元, 分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_d0_q", "b_auc_big_d1_q", "b_auc_big_d2_q", "b_auc_big_d3_q", "b_auc_big_nv_q", "b_auc_huge_d0_q", "b_auc_huge_d1_q", "b_auc_huge_d2_q", "b_auc_huge_d3_q", "b_auc_huge_nv_q", "b_open_big_d0_q", "b_open_big_d1_q", "b_open_big_d2_q", "b_open_big_d3_q", "b_open_big_nv_q", "b_open_huge_d0_q", "b_open_huge_d1_q", "b_open_huge_d2_q", "b_open_huge_d3_q", "b_open_huge_nv_q", "b_mid_big_d0_q", "b_mid_big_d1_q", "b_mid_big_d2_q", "b_mid_big_d3_q", "b_mid_big_nv_q", "b_mid_huge_d0_q", "b_mid_huge_d1_q", "b_mid_huge_d2_q", "b_mid_huge_d3_q", "b_mid_huge_nv_q", "b_close_big_d0_q", "b_close_big_d1_q", "b_close_big_d2_q", "b_close_big_d3_q", "b_close_big_nv_q", "b_close_huge_d0_q", "b_close_huge_d1_q", "b_close_huge_d2_q", "b_close_huge_d3_q", "b_close_huge_nv_q")),)


class L2CancelVGSDayVsD0Q(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_d0_q"
    cols = ("s_auc_tiny_d0_q", "s_open_tiny_d0_q", "s_mid_tiny_d0_q", "s_close_tiny_d0_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d0_q", "s_open_tiny_d0_q", "s_mid_tiny_d0_q", "s_close_tiny_d0_q")),)


class L2CancelVGSDayVsD1Q(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_d1_q"
    cols = ("s_auc_tiny_d1_q", "s_open_tiny_d1_q", "s_mid_tiny_d1_q", "s_close_tiny_d1_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d1_q", "s_open_tiny_d1_q", "s_mid_tiny_d1_q", "s_close_tiny_d1_q")),)


class L2CancelVGSDayVsD2Q(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_d2_q"
    cols = ("s_auc_tiny_d2_q", "s_open_tiny_d2_q", "s_mid_tiny_d2_q", "s_close_tiny_d2_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d2_q", "s_open_tiny_d2_q", "s_mid_tiny_d2_q", "s_close_tiny_d2_q")),)


class L2CancelVGSDayVsD3Q(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_d3_q"
    cols = ("s_auc_tiny_d3_q", "s_open_tiny_d3_q", "s_mid_tiny_d3_q", "s_close_tiny_d3_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d3_q", "s_open_tiny_d3_q", "s_mid_tiny_d3_q", "s_close_tiny_d3_q")),)


class L2CancelVGSDayVmD0Q(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_d0_q"
    cols = ("s_auc_small_d0_q", "s_open_small_d0_q", "s_mid_small_d0_q", "s_close_small_d0_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d0_q", "s_open_small_d0_q", "s_mid_small_d0_q", "s_close_small_d0_q")),)


class L2CancelVGSDayVmD1Q(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_d1_q"
    cols = ("s_auc_small_d1_q", "s_open_small_d1_q", "s_mid_small_d1_q", "s_close_small_d1_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d1_q", "s_open_small_d1_q", "s_mid_small_d1_q", "s_close_small_d1_q")),)


class L2CancelVGSDayVmD2Q(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_d2_q"
    cols = ("s_auc_small_d2_q", "s_open_small_d2_q", "s_mid_small_d2_q", "s_close_small_d2_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d2_q", "s_open_small_d2_q", "s_mid_small_d2_q", "s_close_small_d2_q")),)


class L2CancelVGSDayVmD3Q(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_d3_q"
    cols = ("s_auc_small_d3_q", "s_open_small_d3_q", "s_mid_small_d3_q", "s_close_small_d3_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中小单 4–20 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d3_q", "s_open_small_d3_q", "s_mid_small_d3_q", "s_close_small_d3_q")),)


class L2CancelVGSDayVlD0Q(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_d0_q"
    cols = ("s_auc_mid_d0_q", "s_open_mid_d0_q", "s_mid_mid_d0_q", "s_close_mid_d0_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d0_q", "s_open_mid_d0_q", "s_mid_mid_d0_q", "s_close_mid_d0_q")),)


class L2CancelVGSDayVlD1Q(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_d1_q"
    cols = ("s_auc_mid_d1_q", "s_open_mid_d1_q", "s_mid_mid_d1_q", "s_close_mid_d1_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d1_q", "s_open_mid_d1_q", "s_mid_mid_d1_q", "s_close_mid_d1_q")),)


class L2CancelVGSDayVlD2Q(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_d2_q"
    cols = ("s_auc_mid_d2_q", "s_open_mid_d2_q", "s_mid_mid_d2_q", "s_close_mid_d2_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d2_q", "s_open_mid_d2_q", "s_mid_mid_d2_q", "s_close_mid_d2_q")),)


class L2CancelVGSDayVlD3Q(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_d3_q"
    cols = ("s_auc_mid_d3_q", "s_open_mid_d3_q", "s_mid_mid_d3_q", "s_close_mid_d3_q")
    transform_desc = "网格表 4 列求和: 全天 (四时段) 中大单 20–100 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d3_q", "s_open_mid_d3_q", "s_mid_mid_d3_q", "s_close_mid_d3_q")),)


class L2CancelVGSDayVxD0Q(_Base):
    """全天 (四时段) 大单 >100 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_d0_q"
    cols = ("s_auc_big_d0_q", "s_auc_huge_d0_q", "s_open_big_d0_q", "s_open_huge_d0_q", "s_mid_big_d0_q", "s_mid_huge_d0_q", "s_close_big_d0_q", "s_close_huge_d0_q")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d0_q", "s_auc_huge_d0_q", "s_open_big_d0_q", "s_open_huge_d0_q", "s_mid_big_d0_q", "s_mid_huge_d0_q", "s_close_big_d0_q", "s_close_huge_d0_q")),)


class L2CancelVGSDayVxD1Q(_Base):
    """全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_d1_q"
    cols = ("s_auc_big_d1_q", "s_auc_huge_d1_q", "s_open_big_d1_q", "s_open_huge_d1_q", "s_mid_big_d1_q", "s_mid_huge_d1_q", "s_close_big_d1_q", "s_close_huge_d1_q")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d1_q", "s_auc_huge_d1_q", "s_open_big_d1_q", "s_open_huge_d1_q", "s_mid_big_d1_q", "s_mid_huge_d1_q", "s_close_big_d1_q", "s_close_huge_d1_q")),)


class L2CancelVGSDayVxD2Q(_Base):
    """全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_d2_q"
    cols = ("s_auc_big_d2_q", "s_auc_huge_d2_q", "s_open_big_d2_q", "s_open_huge_d2_q", "s_mid_big_d2_q", "s_mid_huge_d2_q", "s_close_big_d2_q", "s_close_huge_d2_q")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d2_q", "s_auc_huge_d2_q", "s_open_big_d2_q", "s_open_huge_d2_q", "s_mid_big_d2_q", "s_mid_huge_d2_q", "s_close_big_d2_q", "s_close_huge_d2_q")),)


class L2CancelVGSDayVxD3Q(_Base):
    """全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_d3_q"
    cols = ("s_auc_big_d3_q", "s_auc_huge_d3_q", "s_open_big_d3_q", "s_open_huge_d3_q", "s_mid_big_d3_q", "s_mid_huge_d3_q", "s_close_big_d3_q", "s_close_huge_d3_q")
    transform_desc = "网格表 8 列求和: 全天 (四时段) 大单 >100 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d3_q", "s_auc_huge_d3_q", "s_open_big_d3_q", "s_open_huge_d3_q", "s_mid_big_d3_q", "s_mid_huge_d3_q", "s_close_big_d3_q", "s_close_huge_d3_q")),)


class L2CancelVGSOpenVsD0Q(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vs_d0_q"
    cols = ("s_open_tiny_d0_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_d0_q")),)


class L2CancelVGSOpenVsD1Q(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vs_d1_q"
    cols = ("s_open_tiny_d1_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_d1_q")),)


class L2CancelVGSOpenVsD2Q(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vs_d2_q"
    cols = ("s_open_tiny_d2_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_d2_q")),)


class L2CancelVGSOpenVsD3Q(_Base):
    """开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vs_d3_q"
    cols = ("s_open_tiny_d3_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 小单 ≤4 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_d3_q")),)


class L2CancelVGSOpenVmD0Q(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vm_d0_q"
    cols = ("s_open_small_d0_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_small_d0_q")),)


class L2CancelVGSOpenVmD1Q(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vm_d1_q"
    cols = ("s_open_small_d1_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_small_d1_q")),)


class L2CancelVGSOpenVmD2Q(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vm_d2_q"
    cols = ("s_open_small_d2_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_small_d2_q")),)


class L2CancelVGSOpenVmD3Q(_Base):
    """开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vm_d3_q"
    cols = ("s_open_small_d3_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中小单 4–20 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_small_d3_q")),)


class L2CancelVGSOpenVlD0Q(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vl_d0_q"
    cols = ("s_open_mid_d0_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_mid_d0_q")),)


class L2CancelVGSOpenVlD1Q(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vl_d1_q"
    cols = ("s_open_mid_d1_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_mid_d1_q")),)


class L2CancelVGSOpenVlD2Q(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vl_d2_q"
    cols = ("s_open_mid_d2_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_mid_d2_q")),)


class L2CancelVGSOpenVlD3Q(_Base):
    """开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vl_d3_q"
    cols = ("s_open_mid_d3_q",)
    transform_desc = "网格表 1 列求和: 开盘 9:30-10:00 中大单 20–100 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_mid_d3_q")),)


class L2CancelVGSOpenVxD0Q(_Base):
    """开盘 9:30-10:00 大单 >100 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vx_d0_q"
    cols = ("s_open_big_d0_q", "s_open_huge_d0_q")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_big_d0_q", "s_open_huge_d0_q")),)


class L2CancelVGSOpenVxD1Q(_Base):
    """开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vx_d1_q"
    cols = ("s_open_big_d1_q", "s_open_huge_d1_q")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_big_d1_q", "s_open_huge_d1_q")),)


class L2CancelVGSOpenVxD2Q(_Base):
    """开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vx_d2_q"
    cols = ("s_open_big_d2_q", "s_open_huge_d2_q")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_big_d2_q", "s_open_huge_d2_q")),)


class L2CancelVGSOpenVxD3Q(_Base):
    """开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_open_vx_d3_q"
    cols = ("s_open_big_d3_q", "s_open_huge_d3_q")
    transform_desc = "网格表 2 列求和: 开盘 9:30-10:00 大单 >100 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_big_d3_q", "s_open_huge_d3_q")),)


class L2CancelVGSCloseVsD0Q(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vs_d0_q"
    cols = ("s_close_tiny_d0_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_tiny_d0_q")),)


class L2CancelVGSCloseVsD1Q(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vs_d1_q"
    cols = ("s_close_tiny_d1_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_tiny_d1_q")),)


class L2CancelVGSCloseVsD2Q(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vs_d2_q"
    cols = ("s_close_tiny_d2_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_tiny_d2_q")),)


class L2CancelVGSCloseVsD3Q(_Base):
    """尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vs_d3_q"
    cols = ("s_close_tiny_d3_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 小单 ≤4 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_tiny_d3_q")),)


class L2CancelVGSCloseVmD0Q(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vm_d0_q"
    cols = ("s_close_small_d0_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_small_d0_q")),)


class L2CancelVGSCloseVmD1Q(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vm_d1_q"
    cols = ("s_close_small_d1_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_small_d1_q")),)


class L2CancelVGSCloseVmD2Q(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vm_d2_q"
    cols = ("s_close_small_d2_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_small_d2_q")),)


class L2CancelVGSCloseVmD3Q(_Base):
    """尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vm_d3_q"
    cols = ("s_close_small_d3_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中小单 4–20 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_small_d3_q")),)


class L2CancelVGSCloseVlD0Q(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vl_d0_q"
    cols = ("s_close_mid_d0_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_mid_d0_q")),)


class L2CancelVGSCloseVlD1Q(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vl_d1_q"
    cols = ("s_close_mid_d1_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_mid_d1_q")),)


class L2CancelVGSCloseVlD2Q(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vl_d2_q"
    cols = ("s_close_mid_d2_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_mid_d2_q")),)


class L2CancelVGSCloseVlD3Q(_Base):
    """尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vl_d3_q"
    cols = ("s_close_mid_d3_q",)
    transform_desc = "网格表 1 列求和: 尾盘 14:30-15:00 中大单 20–100 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_mid_d3_q")),)


class L2CancelVGSCloseVxD0Q(_Base):
    """尾盘 14:30-15:00 大单 >100 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vx_d0_q"
    cols = ("s_close_big_d0_q", "s_close_huge_d0_q")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 卖单 委托价 VWAP ±0.1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_big_d0_q", "s_close_huge_d0_q")),)


class L2CancelVGSCloseVxD1Q(_Base):
    """尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vx_d1_q"
    cols = ("s_close_big_d1_q", "s_close_huge_d1_q")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| 0.1–0.3% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_big_d1_q", "s_close_huge_d1_q")),)


class L2CancelVGSCloseVxD2Q(_Base):
    """尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vx_d2_q"
    cols = ("s_close_big_d2_q", "s_close_huge_d2_q")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| 0.3–1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_big_d2_q", "s_close_huge_d2_q")),)


class L2CancelVGSCloseVxD3Q(_Base):
    """尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_close_vx_d3_q"
    cols = ("s_close_big_d3_q", "s_close_huge_d3_q")
    transform_desc = "网格表 2 列求和: 尾盘 14:30-15:00 大单 >100 万 卖单 委托价 |偏离| >1% 的撤单金额 (元, 委托价×实际撤单量)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_close_big_d3_q", "s_close_huge_d3_q")),)


class L2CancelVGSDayVsAllQ(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全部撤单金额 (元, 分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vs_all_q"
    cols = ("s_auc_tiny_d0_q", "s_auc_tiny_d1_q", "s_auc_tiny_d2_q", "s_auc_tiny_d3_q", "s_auc_tiny_nv_q", "s_open_tiny_d0_q", "s_open_tiny_d1_q", "s_open_tiny_d2_q", "s_open_tiny_d3_q", "s_open_tiny_nv_q", "s_mid_tiny_d0_q", "s_mid_tiny_d1_q", "s_mid_tiny_d2_q", "s_mid_tiny_d3_q", "s_mid_tiny_nv_q", "s_close_tiny_d0_q", "s_close_tiny_d1_q", "s_close_tiny_d2_q", "s_close_tiny_d3_q", "s_close_tiny_nv_q")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全部撤单金额 (元, 分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_d0_q", "s_auc_tiny_d1_q", "s_auc_tiny_d2_q", "s_auc_tiny_d3_q", "s_auc_tiny_nv_q", "s_open_tiny_d0_q", "s_open_tiny_d1_q", "s_open_tiny_d2_q", "s_open_tiny_d3_q", "s_open_tiny_nv_q", "s_mid_tiny_d0_q", "s_mid_tiny_d1_q", "s_mid_tiny_d2_q", "s_mid_tiny_d3_q", "s_mid_tiny_nv_q", "s_close_tiny_d0_q", "s_close_tiny_d1_q", "s_close_tiny_d2_q", "s_close_tiny_d3_q", "s_close_tiny_nv_q")),)


class L2CancelVGSDayVmAllQ(_Base):
    """全天 (四时段) 中小单 4–20 万 卖单 全部撤单金额 (元, 分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vm_all_q"
    cols = ("s_auc_small_d0_q", "s_auc_small_d1_q", "s_auc_small_d2_q", "s_auc_small_d3_q", "s_auc_small_nv_q", "s_open_small_d0_q", "s_open_small_d1_q", "s_open_small_d2_q", "s_open_small_d3_q", "s_open_small_nv_q", "s_mid_small_d0_q", "s_mid_small_d1_q", "s_mid_small_d2_q", "s_mid_small_d3_q", "s_mid_small_nv_q", "s_close_small_d0_q", "s_close_small_d1_q", "s_close_small_d2_q", "s_close_small_d3_q", "s_close_small_nv_q")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 中小单 4–20 万 卖单 全部撤单金额 (元, 分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_small_d0_q", "s_auc_small_d1_q", "s_auc_small_d2_q", "s_auc_small_d3_q", "s_auc_small_nv_q", "s_open_small_d0_q", "s_open_small_d1_q", "s_open_small_d2_q", "s_open_small_d3_q", "s_open_small_nv_q", "s_mid_small_d0_q", "s_mid_small_d1_q", "s_mid_small_d2_q", "s_mid_small_d3_q", "s_mid_small_nv_q", "s_close_small_d0_q", "s_close_small_d1_q", "s_close_small_d2_q", "s_close_small_d3_q", "s_close_small_nv_q")),)


class L2CancelVGSDayVlAllQ(_Base):
    """全天 (四时段) 中大单 20–100 万 卖单 全部撤单金额 (元, 分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vl_all_q"
    cols = ("s_auc_mid_d0_q", "s_auc_mid_d1_q", "s_auc_mid_d2_q", "s_auc_mid_d3_q", "s_auc_mid_nv_q", "s_open_mid_d0_q", "s_open_mid_d1_q", "s_open_mid_d2_q", "s_open_mid_d3_q", "s_open_mid_nv_q", "s_mid_mid_d0_q", "s_mid_mid_d1_q", "s_mid_mid_d2_q", "s_mid_mid_d3_q", "s_mid_mid_nv_q", "s_close_mid_d0_q", "s_close_mid_d1_q", "s_close_mid_d2_q", "s_close_mid_d3_q", "s_close_mid_nv_q")
    transform_desc = "网格表 20 列求和: 全天 (四时段) 中大单 20–100 万 卖单 全部撤单金额 (元, 分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_mid_d0_q", "s_auc_mid_d1_q", "s_auc_mid_d2_q", "s_auc_mid_d3_q", "s_auc_mid_nv_q", "s_open_mid_d0_q", "s_open_mid_d1_q", "s_open_mid_d2_q", "s_open_mid_d3_q", "s_open_mid_nv_q", "s_mid_mid_d0_q", "s_mid_mid_d1_q", "s_mid_mid_d2_q", "s_mid_mid_d3_q", "s_mid_mid_nv_q", "s_close_mid_d0_q", "s_close_mid_d1_q", "s_close_mid_d2_q", "s_close_mid_d3_q", "s_close_mid_nv_q")),)


class L2CancelVGSDayVxAllQ(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全部撤单金额 (元, 分母, 含无 VWAP)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg_s_day_vx_all_q"
    cols = ("s_auc_big_d0_q", "s_auc_big_d1_q", "s_auc_big_d2_q", "s_auc_big_d3_q", "s_auc_big_nv_q", "s_auc_huge_d0_q", "s_auc_huge_d1_q", "s_auc_huge_d2_q", "s_auc_huge_d3_q", "s_auc_huge_nv_q", "s_open_big_d0_q", "s_open_big_d1_q", "s_open_big_d2_q", "s_open_big_d3_q", "s_open_big_nv_q", "s_open_huge_d0_q", "s_open_huge_d1_q", "s_open_huge_d2_q", "s_open_huge_d3_q", "s_open_huge_nv_q", "s_mid_big_d0_q", "s_mid_big_d1_q", "s_mid_big_d2_q", "s_mid_big_d3_q", "s_mid_big_nv_q", "s_mid_huge_d0_q", "s_mid_huge_d1_q", "s_mid_huge_d2_q", "s_mid_huge_d3_q", "s_mid_huge_nv_q", "s_close_big_d0_q", "s_close_big_d1_q", "s_close_big_d2_q", "s_close_big_d3_q", "s_close_big_nv_q", "s_close_huge_d0_q", "s_close_huge_d1_q", "s_close_huge_d2_q", "s_close_huge_d3_q", "s_close_huge_nv_q")
    transform_desc = "网格表 40 列求和: 全天 (四时段) 大单 >100 万 卖单 全部撤单金额 (元, 分母, 含无 VWAP)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_big_d0_q", "s_auc_big_d1_q", "s_auc_big_d2_q", "s_auc_big_d3_q", "s_auc_big_nv_q", "s_auc_huge_d0_q", "s_auc_huge_d1_q", "s_auc_huge_d2_q", "s_auc_huge_d3_q", "s_auc_huge_nv_q", "s_open_big_d0_q", "s_open_big_d1_q", "s_open_big_d2_q", "s_open_big_d3_q", "s_open_big_nv_q", "s_open_huge_d0_q", "s_open_huge_d1_q", "s_open_huge_d2_q", "s_open_huge_d3_q", "s_open_huge_nv_q", "s_mid_big_d0_q", "s_mid_big_d1_q", "s_mid_big_d2_q", "s_mid_big_d3_q", "s_mid_big_nv_q", "s_mid_huge_d0_q", "s_mid_huge_d1_q", "s_mid_huge_d2_q", "s_mid_huge_d3_q", "s_mid_huge_nv_q", "s_close_big_d0_q", "s_close_big_d1_q", "s_close_big_d2_q", "s_close_big_d3_q", "s_close_big_nv_q", "s_close_huge_d0_q", "s_close_huge_d1_q", "s_close_huge_d2_q", "s_close_huge_d3_q", "s_close_huge_nv_q")),)
