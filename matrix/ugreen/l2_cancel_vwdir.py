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


# ── 细分距离档 (vgf) 与 十秒内高频撤单 (vgh) 两族, 2026-09-19 生成 ─────────────
# 与上面的 vg_* 四档族并存: 四档族已被 848 个因子消费, 不能改其含义。
# ★ 两族末档命名不对称: 细分族是 `fnv`, 高频族是 `h8` —— raw 侧 FINE 显式写了 'fnv',
#   而 HF 由 f"h{i}" 批量生成所以是 h0..h8。消费端按 raw 实际列名走, 勿想当然写 hnv。
# 体量只出 消费端要用的两档 (小单 / 大单 >100 万); 距离九档中 fall/hall 是全距离合计 (含无 VWAP),
# 作为「占全天…比」的分母 —— 与四档族同约定, 八个距离档相加**小于**它。

class L2CancelVGFBDayVSF0C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f0_c"
    cols = ("b_auc_tiny_f0_c", "b_open_tiny_f0_c", "b_mid_tiny_f0_c", "b_close_tiny_f0_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f0_c", "b_open_tiny_f0_c", "b_mid_tiny_f0_c", "b_close_tiny_f0_c",)),)

class L2CancelVGFBDayVSF0A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f0_a"
    cols = ("b_auc_tiny_f0_a", "b_open_tiny_f0_a", "b_mid_tiny_f0_a", "b_close_tiny_f0_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f0_a", "b_open_tiny_f0_a", "b_mid_tiny_f0_a", "b_close_tiny_f0_a",)),)

class L2CancelVGFBDayVSF1C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f1_c"
    cols = ("b_auc_tiny_f1_c", "b_open_tiny_f1_c", "b_mid_tiny_f1_c", "b_close_tiny_f1_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f1_c", "b_open_tiny_f1_c", "b_mid_tiny_f1_c", "b_close_tiny_f1_c",)),)

class L2CancelVGFBDayVSF1A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f1_a"
    cols = ("b_auc_tiny_f1_a", "b_open_tiny_f1_a", "b_mid_tiny_f1_a", "b_close_tiny_f1_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f1_a", "b_open_tiny_f1_a", "b_mid_tiny_f1_a", "b_close_tiny_f1_a",)),)

class L2CancelVGFBDayVSF2C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f2_c"
    cols = ("b_auc_tiny_f2_c", "b_open_tiny_f2_c", "b_mid_tiny_f2_c", "b_close_tiny_f2_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f2_c", "b_open_tiny_f2_c", "b_mid_tiny_f2_c", "b_close_tiny_f2_c",)),)

class L2CancelVGFBDayVSF2A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f2_a"
    cols = ("b_auc_tiny_f2_a", "b_open_tiny_f2_a", "b_mid_tiny_f2_a", "b_close_tiny_f2_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f2_a", "b_open_tiny_f2_a", "b_mid_tiny_f2_a", "b_close_tiny_f2_a",)),)

class L2CancelVGFBDayVSF3C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f3_c"
    cols = ("b_auc_tiny_f3_c", "b_open_tiny_f3_c", "b_mid_tiny_f3_c", "b_close_tiny_f3_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f3_c", "b_open_tiny_f3_c", "b_mid_tiny_f3_c", "b_close_tiny_f3_c",)),)

class L2CancelVGFBDayVSF3A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f3_a"
    cols = ("b_auc_tiny_f3_a", "b_open_tiny_f3_a", "b_mid_tiny_f3_a", "b_close_tiny_f3_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f3_a", "b_open_tiny_f3_a", "b_mid_tiny_f3_a", "b_close_tiny_f3_a",)),)

class L2CancelVGFBDayVSF4C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f4_c"
    cols = ("b_auc_tiny_f4_c", "b_open_tiny_f4_c", "b_mid_tiny_f4_c", "b_close_tiny_f4_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f4_c", "b_open_tiny_f4_c", "b_mid_tiny_f4_c", "b_close_tiny_f4_c",)),)

class L2CancelVGFBDayVSF4A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f4_a"
    cols = ("b_auc_tiny_f4_a", "b_open_tiny_f4_a", "b_mid_tiny_f4_a", "b_close_tiny_f4_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f4_a", "b_open_tiny_f4_a", "b_mid_tiny_f4_a", "b_close_tiny_f4_a",)),)

class L2CancelVGFBDayVSF5C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f5_c"
    cols = ("b_auc_tiny_f5_c", "b_open_tiny_f5_c", "b_mid_tiny_f5_c", "b_close_tiny_f5_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f5_c", "b_open_tiny_f5_c", "b_mid_tiny_f5_c", "b_close_tiny_f5_c",)),)

class L2CancelVGFBDayVSF5A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f5_a"
    cols = ("b_auc_tiny_f5_a", "b_open_tiny_f5_a", "b_mid_tiny_f5_a", "b_close_tiny_f5_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f5_a", "b_open_tiny_f5_a", "b_mid_tiny_f5_a", "b_close_tiny_f5_a",)),)

class L2CancelVGFBDayVSF6C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f6_c"
    cols = ("b_auc_tiny_f6_c", "b_open_tiny_f6_c", "b_mid_tiny_f6_c", "b_close_tiny_f6_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f6_c", "b_open_tiny_f6_c", "b_mid_tiny_f6_c", "b_close_tiny_f6_c",)),)

class L2CancelVGFBDayVSF6A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f6_a"
    cols = ("b_auc_tiny_f6_a", "b_open_tiny_f6_a", "b_mid_tiny_f6_a", "b_close_tiny_f6_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f6_a", "b_open_tiny_f6_a", "b_mid_tiny_f6_a", "b_close_tiny_f6_a",)),)

class L2CancelVGFBDayVSF7C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f7_c"
    cols = ("b_auc_tiny_f7_c", "b_open_tiny_f7_c", "b_mid_tiny_f7_c", "b_close_tiny_f7_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f7_c", "b_open_tiny_f7_c", "b_mid_tiny_f7_c", "b_close_tiny_f7_c",)),)

class L2CancelVGFBDayVSF7A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_f7_a"
    cols = ("b_auc_tiny_f7_a", "b_open_tiny_f7_a", "b_mid_tiny_f7_a", "b_close_tiny_f7_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f7_a", "b_open_tiny_f7_a", "b_mid_tiny_f7_a", "b_close_tiny_f7_a",)),)

class L2CancelVGFBDayVSFALLC(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_fall_c"
    cols = ("b_auc_tiny_f0_c", "b_auc_tiny_f1_c", "b_auc_tiny_f2_c", "b_auc_tiny_f3_c", "b_auc_tiny_f4_c", "b_auc_tiny_f5_c", "b_auc_tiny_f6_c", "b_auc_tiny_f7_c", "b_auc_tiny_fnv_c", "b_open_tiny_f0_c", "b_open_tiny_f1_c", "b_open_tiny_f2_c", "b_open_tiny_f3_c", "b_open_tiny_f4_c", "b_open_tiny_f5_c", "b_open_tiny_f6_c", "b_open_tiny_f7_c", "b_open_tiny_fnv_c", "b_mid_tiny_f0_c", "b_mid_tiny_f1_c", "b_mid_tiny_f2_c", "b_mid_tiny_f3_c", "b_mid_tiny_f4_c", "b_mid_tiny_f5_c", "b_mid_tiny_f6_c", "b_mid_tiny_f7_c", "b_mid_tiny_fnv_c", "b_close_tiny_f0_c", "b_close_tiny_f1_c", "b_close_tiny_f2_c", "b_close_tiny_f3_c", "b_close_tiny_f4_c", "b_close_tiny_f5_c", "b_close_tiny_f6_c", "b_close_tiny_f7_c", "b_close_tiny_fnv_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 买单 全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f0_c", "b_auc_tiny_f1_c", "b_auc_tiny_f2_c", "b_auc_tiny_f3_c", "b_auc_tiny_f4_c", "b_auc_tiny_f5_c", "b_auc_tiny_f6_c", "b_auc_tiny_f7_c", "b_auc_tiny_fnv_c", "b_open_tiny_f0_c", "b_open_tiny_f1_c", "b_open_tiny_f2_c", "b_open_tiny_f3_c", "b_open_tiny_f4_c", "b_open_tiny_f5_c", "b_open_tiny_f6_c", "b_open_tiny_f7_c", "b_open_tiny_fnv_c", "b_mid_tiny_f0_c", "b_mid_tiny_f1_c", "b_mid_tiny_f2_c", "b_mid_tiny_f3_c", "b_mid_tiny_f4_c", "b_mid_tiny_f5_c", "b_mid_tiny_f6_c", "b_mid_tiny_f7_c", "b_mid_tiny_fnv_c", "b_close_tiny_f0_c", "b_close_tiny_f1_c", "b_close_tiny_f2_c", "b_close_tiny_f3_c", "b_close_tiny_f4_c", "b_close_tiny_f5_c", "b_close_tiny_f6_c", "b_close_tiny_f7_c", "b_close_tiny_fnv_c",)),)

class L2CancelVGFBDayVSFALLA(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vs_fall_a"
    cols = ("b_auc_tiny_f0_a", "b_auc_tiny_f1_a", "b_auc_tiny_f2_a", "b_auc_tiny_f3_a", "b_auc_tiny_f4_a", "b_auc_tiny_f5_a", "b_auc_tiny_f6_a", "b_auc_tiny_f7_a", "b_auc_tiny_fnv_a", "b_open_tiny_f0_a", "b_open_tiny_f1_a", "b_open_tiny_f2_a", "b_open_tiny_f3_a", "b_open_tiny_f4_a", "b_open_tiny_f5_a", "b_open_tiny_f6_a", "b_open_tiny_f7_a", "b_open_tiny_fnv_a", "b_mid_tiny_f0_a", "b_mid_tiny_f1_a", "b_mid_tiny_f2_a", "b_mid_tiny_f3_a", "b_mid_tiny_f4_a", "b_mid_tiny_f5_a", "b_mid_tiny_f6_a", "b_mid_tiny_f7_a", "b_mid_tiny_fnv_a", "b_close_tiny_f0_a", "b_close_tiny_f1_a", "b_close_tiny_f2_a", "b_close_tiny_f3_a", "b_close_tiny_f4_a", "b_close_tiny_f5_a", "b_close_tiny_f6_a", "b_close_tiny_f7_a", "b_close_tiny_fnv_a",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 买单 全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_f0_a", "b_auc_tiny_f1_a", "b_auc_tiny_f2_a", "b_auc_tiny_f3_a", "b_auc_tiny_f4_a", "b_auc_tiny_f5_a", "b_auc_tiny_f6_a", "b_auc_tiny_f7_a", "b_auc_tiny_fnv_a", "b_open_tiny_f0_a", "b_open_tiny_f1_a", "b_open_tiny_f2_a", "b_open_tiny_f3_a", "b_open_tiny_f4_a", "b_open_tiny_f5_a", "b_open_tiny_f6_a", "b_open_tiny_f7_a", "b_open_tiny_fnv_a", "b_mid_tiny_f0_a", "b_mid_tiny_f1_a", "b_mid_tiny_f2_a", "b_mid_tiny_f3_a", "b_mid_tiny_f4_a", "b_mid_tiny_f5_a", "b_mid_tiny_f6_a", "b_mid_tiny_f7_a", "b_mid_tiny_fnv_a", "b_close_tiny_f0_a", "b_close_tiny_f1_a", "b_close_tiny_f2_a", "b_close_tiny_f3_a", "b_close_tiny_f4_a", "b_close_tiny_f5_a", "b_close_tiny_f6_a", "b_close_tiny_f7_a", "b_close_tiny_fnv_a",)),)

class L2CancelVGFBDayVXF0C(_Base):
    """全天 (四时段) 大单 >100 万 买单 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f0_c"
    cols = ("b_auc_vx_f0_c", "b_open_vx_f0_c", "b_mid_vx_f0_c", "b_close_vx_f0_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f0_c", "b_open_vx_f0_c", "b_mid_vx_f0_c", "b_close_vx_f0_c",)),)

class L2CancelVGFBDayVXF0A(_Base):
    """全天 (四时段) 大单 >100 万 买单 VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f0_a"
    cols = ("b_auc_vx_f0_a", "b_open_vx_f0_a", "b_mid_vx_f0_a", "b_close_vx_f0_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f0_a", "b_open_vx_f0_a", "b_mid_vx_f0_a", "b_close_vx_f0_a",)),)

class L2CancelVGFBDayVXF1C(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f1_c"
    cols = ("b_auc_vx_f1_c", "b_open_vx_f1_c", "b_mid_vx_f1_c", "b_close_vx_f1_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f1_c", "b_open_vx_f1_c", "b_mid_vx_f1_c", "b_close_vx_f1_c",)),)

class L2CancelVGFBDayVXF1A(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f1_a"
    cols = ("b_auc_vx_f1_a", "b_open_vx_f1_a", "b_mid_vx_f1_a", "b_close_vx_f1_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f1_a", "b_open_vx_f1_a", "b_mid_vx_f1_a", "b_close_vx_f1_a",)),)

class L2CancelVGFBDayVXF2C(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f2_c"
    cols = ("b_auc_vx_f2_c", "b_open_vx_f2_c", "b_mid_vx_f2_c", "b_close_vx_f2_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f2_c", "b_open_vx_f2_c", "b_mid_vx_f2_c", "b_close_vx_f2_c",)),)

class L2CancelVGFBDayVXF2A(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f2_a"
    cols = ("b_auc_vx_f2_a", "b_open_vx_f2_a", "b_mid_vx_f2_a", "b_close_vx_f2_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f2_a", "b_open_vx_f2_a", "b_mid_vx_f2_a", "b_close_vx_f2_a",)),)

class L2CancelVGFBDayVXF3C(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f3_c"
    cols = ("b_auc_vx_f3_c", "b_open_vx_f3_c", "b_mid_vx_f3_c", "b_close_vx_f3_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f3_c", "b_open_vx_f3_c", "b_mid_vx_f3_c", "b_close_vx_f3_c",)),)

class L2CancelVGFBDayVXF3A(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f3_a"
    cols = ("b_auc_vx_f3_a", "b_open_vx_f3_a", "b_mid_vx_f3_a", "b_close_vx_f3_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f3_a", "b_open_vx_f3_a", "b_mid_vx_f3_a", "b_close_vx_f3_a",)),)

class L2CancelVGFBDayVXF4C(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f4_c"
    cols = ("b_auc_vx_f4_c", "b_open_vx_f4_c", "b_mid_vx_f4_c", "b_close_vx_f4_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f4_c", "b_open_vx_f4_c", "b_mid_vx_f4_c", "b_close_vx_f4_c",)),)

class L2CancelVGFBDayVXF4A(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f4_a"
    cols = ("b_auc_vx_f4_a", "b_open_vx_f4_a", "b_mid_vx_f4_a", "b_close_vx_f4_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f4_a", "b_open_vx_f4_a", "b_mid_vx_f4_a", "b_close_vx_f4_a",)),)

class L2CancelVGFBDayVXF5C(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f5_c"
    cols = ("b_auc_vx_f5_c", "b_open_vx_f5_c", "b_mid_vx_f5_c", "b_close_vx_f5_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f5_c", "b_open_vx_f5_c", "b_mid_vx_f5_c", "b_close_vx_f5_c",)),)

class L2CancelVGFBDayVXF5A(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f5_a"
    cols = ("b_auc_vx_f5_a", "b_open_vx_f5_a", "b_mid_vx_f5_a", "b_close_vx_f5_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f5_a", "b_open_vx_f5_a", "b_mid_vx_f5_a", "b_close_vx_f5_a",)),)

class L2CancelVGFBDayVXF6C(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f6_c"
    cols = ("b_auc_vx_f6_c", "b_open_vx_f6_c", "b_mid_vx_f6_c", "b_close_vx_f6_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f6_c", "b_open_vx_f6_c", "b_mid_vx_f6_c", "b_close_vx_f6_c",)),)

class L2CancelVGFBDayVXF6A(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f6_a"
    cols = ("b_auc_vx_f6_a", "b_open_vx_f6_a", "b_mid_vx_f6_a", "b_close_vx_f6_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f6_a", "b_open_vx_f6_a", "b_mid_vx_f6_a", "b_close_vx_f6_a",)),)

class L2CancelVGFBDayVXF7C(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f7_c"
    cols = ("b_auc_vx_f7_c", "b_open_vx_f7_c", "b_mid_vx_f7_c", "b_close_vx_f7_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f7_c", "b_open_vx_f7_c", "b_mid_vx_f7_c", "b_close_vx_f7_c",)),)

class L2CancelVGFBDayVXF7A(_Base):
    """全天 (四时段) 大单 >100 万 买单 偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_f7_a"
    cols = ("b_auc_vx_f7_a", "b_open_vx_f7_a", "b_mid_vx_f7_a", "b_close_vx_f7_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f7_a", "b_open_vx_f7_a", "b_mid_vx_f7_a", "b_close_vx_f7_a",)),)

class L2CancelVGFBDayVXFALLC(_Base):
    """全天 (四时段) 大单 >100 万 买单 全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_fall_c"
    cols = ("b_auc_vx_f0_c", "b_auc_vx_f1_c", "b_auc_vx_f2_c", "b_auc_vx_f3_c", "b_auc_vx_f4_c", "b_auc_vx_f5_c", "b_auc_vx_f6_c", "b_auc_vx_f7_c", "b_auc_vx_fnv_c", "b_open_vx_f0_c", "b_open_vx_f1_c", "b_open_vx_f2_c", "b_open_vx_f3_c", "b_open_vx_f4_c", "b_open_vx_f5_c", "b_open_vx_f6_c", "b_open_vx_f7_c", "b_open_vx_fnv_c", "b_mid_vx_f0_c", "b_mid_vx_f1_c", "b_mid_vx_f2_c", "b_mid_vx_f3_c", "b_mid_vx_f4_c", "b_mid_vx_f5_c", "b_mid_vx_f6_c", "b_mid_vx_f7_c", "b_mid_vx_fnv_c", "b_close_vx_f0_c", "b_close_vx_f1_c", "b_close_vx_f2_c", "b_close_vx_f3_c", "b_close_vx_f4_c", "b_close_vx_f5_c", "b_close_vx_f6_c", "b_close_vx_f7_c", "b_close_vx_fnv_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 买单 全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f0_c", "b_auc_vx_f1_c", "b_auc_vx_f2_c", "b_auc_vx_f3_c", "b_auc_vx_f4_c", "b_auc_vx_f5_c", "b_auc_vx_f6_c", "b_auc_vx_f7_c", "b_auc_vx_fnv_c", "b_open_vx_f0_c", "b_open_vx_f1_c", "b_open_vx_f2_c", "b_open_vx_f3_c", "b_open_vx_f4_c", "b_open_vx_f5_c", "b_open_vx_f6_c", "b_open_vx_f7_c", "b_open_vx_fnv_c", "b_mid_vx_f0_c", "b_mid_vx_f1_c", "b_mid_vx_f2_c", "b_mid_vx_f3_c", "b_mid_vx_f4_c", "b_mid_vx_f5_c", "b_mid_vx_f6_c", "b_mid_vx_f7_c", "b_mid_vx_fnv_c", "b_close_vx_f0_c", "b_close_vx_f1_c", "b_close_vx_f2_c", "b_close_vx_f3_c", "b_close_vx_f4_c", "b_close_vx_f5_c", "b_close_vx_f6_c", "b_close_vx_f7_c", "b_close_vx_fnv_c",)),)

class L2CancelVGFBDayVXFALLA(_Base):
    """全天 (四时段) 大单 >100 万 买单 全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_day_vx_fall_a"
    cols = ("b_auc_vx_f0_a", "b_auc_vx_f1_a", "b_auc_vx_f2_a", "b_auc_vx_f3_a", "b_auc_vx_f4_a", "b_auc_vx_f5_a", "b_auc_vx_f6_a", "b_auc_vx_f7_a", "b_auc_vx_fnv_a", "b_open_vx_f0_a", "b_open_vx_f1_a", "b_open_vx_f2_a", "b_open_vx_f3_a", "b_open_vx_f4_a", "b_open_vx_f5_a", "b_open_vx_f6_a", "b_open_vx_f7_a", "b_open_vx_fnv_a", "b_mid_vx_f0_a", "b_mid_vx_f1_a", "b_mid_vx_f2_a", "b_mid_vx_f3_a", "b_mid_vx_f4_a", "b_mid_vx_f5_a", "b_mid_vx_f6_a", "b_mid_vx_f7_a", "b_mid_vx_fnv_a", "b_close_vx_f0_a", "b_close_vx_f1_a", "b_close_vx_f2_a", "b_close_vx_f3_a", "b_close_vx_f4_a", "b_close_vx_f5_a", "b_close_vx_f6_a", "b_close_vx_f7_a", "b_close_vx_fnv_a",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 买单 全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_f0_a", "b_auc_vx_f1_a", "b_auc_vx_f2_a", "b_auc_vx_f3_a", "b_auc_vx_f4_a", "b_auc_vx_f5_a", "b_auc_vx_f6_a", "b_auc_vx_f7_a", "b_auc_vx_fnv_a", "b_open_vx_f0_a", "b_open_vx_f1_a", "b_open_vx_f2_a", "b_open_vx_f3_a", "b_open_vx_f4_a", "b_open_vx_f5_a", "b_open_vx_f6_a", "b_open_vx_f7_a", "b_open_vx_fnv_a", "b_mid_vx_f0_a", "b_mid_vx_f1_a", "b_mid_vx_f2_a", "b_mid_vx_f3_a", "b_mid_vx_f4_a", "b_mid_vx_f5_a", "b_mid_vx_f6_a", "b_mid_vx_f7_a", "b_mid_vx_fnv_a", "b_close_vx_f0_a", "b_close_vx_f1_a", "b_close_vx_f2_a", "b_close_vx_f3_a", "b_close_vx_f4_a", "b_close_vx_f5_a", "b_close_vx_f6_a", "b_close_vx_f7_a", "b_close_vx_fnv_a",)),)

class L2CancelVGFBOpenVSF0C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f0_c"
    cols = ("b_open_tiny_f0_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f0_c",)),)

class L2CancelVGFBOpenVSF0A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f0_a"
    cols = ("b_open_tiny_f0_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f0_a",)),)

class L2CancelVGFBOpenVSF1C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f1_c"
    cols = ("b_open_tiny_f1_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f1_c",)),)

class L2CancelVGFBOpenVSF1A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f1_a"
    cols = ("b_open_tiny_f1_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f1_a",)),)

class L2CancelVGFBOpenVSF2C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f2_c"
    cols = ("b_open_tiny_f2_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f2_c",)),)

class L2CancelVGFBOpenVSF2A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f2_a"
    cols = ("b_open_tiny_f2_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f2_a",)),)

class L2CancelVGFBOpenVSF3C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f3_c"
    cols = ("b_open_tiny_f3_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f3_c",)),)

class L2CancelVGFBOpenVSF3A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f3_a"
    cols = ("b_open_tiny_f3_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f3_a",)),)

class L2CancelVGFBOpenVSF4C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f4_c"
    cols = ("b_open_tiny_f4_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f4_c",)),)

class L2CancelVGFBOpenVSF4A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f4_a"
    cols = ("b_open_tiny_f4_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f4_a",)),)

class L2CancelVGFBOpenVSF5C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f5_c"
    cols = ("b_open_tiny_f5_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f5_c",)),)

class L2CancelVGFBOpenVSF5A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f5_a"
    cols = ("b_open_tiny_f5_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f5_a",)),)

class L2CancelVGFBOpenVSF6C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f6_c"
    cols = ("b_open_tiny_f6_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f6_c",)),)

class L2CancelVGFBOpenVSF6A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f6_a"
    cols = ("b_open_tiny_f6_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f6_a",)),)

class L2CancelVGFBOpenVSF7C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f7_c"
    cols = ("b_open_tiny_f7_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f7_c",)),)

class L2CancelVGFBOpenVSF7A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_f7_a"
    cols = ("b_open_tiny_f7_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f7_a",)),)

class L2CancelVGFBOpenVSFALLC(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_fall_c"
    cols = ("b_open_tiny_f0_c", "b_open_tiny_f1_c", "b_open_tiny_f2_c", "b_open_tiny_f3_c", "b_open_tiny_f4_c", "b_open_tiny_f5_c", "b_open_tiny_f6_c", "b_open_tiny_f7_c", "b_open_tiny_fnv_c",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f0_c", "b_open_tiny_f1_c", "b_open_tiny_f2_c", "b_open_tiny_f3_c", "b_open_tiny_f4_c", "b_open_tiny_f5_c", "b_open_tiny_f6_c", "b_open_tiny_f7_c", "b_open_tiny_fnv_c",)),)

class L2CancelVGFBOpenVSFALLA(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vs_fall_a"
    cols = ("b_open_tiny_f0_a", "b_open_tiny_f1_a", "b_open_tiny_f2_a", "b_open_tiny_f3_a", "b_open_tiny_f4_a", "b_open_tiny_f5_a", "b_open_tiny_f6_a", "b_open_tiny_f7_a", "b_open_tiny_fnv_a",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_f0_a", "b_open_tiny_f1_a", "b_open_tiny_f2_a", "b_open_tiny_f3_a", "b_open_tiny_f4_a", "b_open_tiny_f5_a", "b_open_tiny_f6_a", "b_open_tiny_f7_a", "b_open_tiny_fnv_a",)),)

class L2CancelVGFBOpenVXF0C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f0_c"
    cols = ("b_open_vx_f0_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f0_c",)),)

class L2CancelVGFBOpenVXF0A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f0_a"
    cols = ("b_open_vx_f0_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f0_a",)),)

class L2CancelVGFBOpenVXF1C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f1_c"
    cols = ("b_open_vx_f1_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f1_c",)),)

class L2CancelVGFBOpenVXF1A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f1_a"
    cols = ("b_open_vx_f1_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f1_a",)),)

class L2CancelVGFBOpenVXF2C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f2_c"
    cols = ("b_open_vx_f2_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f2_c",)),)

class L2CancelVGFBOpenVXF2A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f2_a"
    cols = ("b_open_vx_f2_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f2_a",)),)

class L2CancelVGFBOpenVXF3C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f3_c"
    cols = ("b_open_vx_f3_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f3_c",)),)

class L2CancelVGFBOpenVXF3A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f3_a"
    cols = ("b_open_vx_f3_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f3_a",)),)

class L2CancelVGFBOpenVXF4C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f4_c"
    cols = ("b_open_vx_f4_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f4_c",)),)

class L2CancelVGFBOpenVXF4A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f4_a"
    cols = ("b_open_vx_f4_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f4_a",)),)

class L2CancelVGFBOpenVXF5C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f5_c"
    cols = ("b_open_vx_f5_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f5_c",)),)

class L2CancelVGFBOpenVXF5A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f5_a"
    cols = ("b_open_vx_f5_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f5_a",)),)

class L2CancelVGFBOpenVXF6C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f6_c"
    cols = ("b_open_vx_f6_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f6_c",)),)

class L2CancelVGFBOpenVXF6A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f6_a"
    cols = ("b_open_vx_f6_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f6_a",)),)

class L2CancelVGFBOpenVXF7C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f7_c"
    cols = ("b_open_vx_f7_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f7_c",)),)

class L2CancelVGFBOpenVXF7A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_f7_a"
    cols = ("b_open_vx_f7_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f7_a",)),)

class L2CancelVGFBOpenVXFALLC(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_fall_c"
    cols = ("b_open_vx_f0_c", "b_open_vx_f1_c", "b_open_vx_f2_c", "b_open_vx_f3_c", "b_open_vx_f4_c", "b_open_vx_f5_c", "b_open_vx_f6_c", "b_open_vx_f7_c", "b_open_vx_fnv_c",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 大单 >100 万 买单 全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f0_c", "b_open_vx_f1_c", "b_open_vx_f2_c", "b_open_vx_f3_c", "b_open_vx_f4_c", "b_open_vx_f5_c", "b_open_vx_f6_c", "b_open_vx_f7_c", "b_open_vx_fnv_c",)),)

class L2CancelVGFBOpenVXFALLA(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_b_open_vx_fall_a"
    cols = ("b_open_vx_f0_a", "b_open_vx_f1_a", "b_open_vx_f2_a", "b_open_vx_f3_a", "b_open_vx_f4_a", "b_open_vx_f5_a", "b_open_vx_f6_a", "b_open_vx_f7_a", "b_open_vx_fnv_a",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 大单 >100 万 买单 全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_f0_a", "b_open_vx_f1_a", "b_open_vx_f2_a", "b_open_vx_f3_a", "b_open_vx_f4_a", "b_open_vx_f5_a", "b_open_vx_f6_a", "b_open_vx_f7_a", "b_open_vx_fnv_a",)),)

class L2CancelVGFSDayVSF0C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f0_c"
    cols = ("s_auc_tiny_f0_c", "s_open_tiny_f0_c", "s_mid_tiny_f0_c", "s_close_tiny_f0_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f0_c", "s_open_tiny_f0_c", "s_mid_tiny_f0_c", "s_close_tiny_f0_c",)),)

class L2CancelVGFSDayVSF0A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f0_a"
    cols = ("s_auc_tiny_f0_a", "s_open_tiny_f0_a", "s_mid_tiny_f0_a", "s_close_tiny_f0_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f0_a", "s_open_tiny_f0_a", "s_mid_tiny_f0_a", "s_close_tiny_f0_a",)),)

class L2CancelVGFSDayVSF1C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f1_c"
    cols = ("s_auc_tiny_f1_c", "s_open_tiny_f1_c", "s_mid_tiny_f1_c", "s_close_tiny_f1_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f1_c", "s_open_tiny_f1_c", "s_mid_tiny_f1_c", "s_close_tiny_f1_c",)),)

class L2CancelVGFSDayVSF1A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f1_a"
    cols = ("s_auc_tiny_f1_a", "s_open_tiny_f1_a", "s_mid_tiny_f1_a", "s_close_tiny_f1_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f1_a", "s_open_tiny_f1_a", "s_mid_tiny_f1_a", "s_close_tiny_f1_a",)),)

class L2CancelVGFSDayVSF2C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f2_c"
    cols = ("s_auc_tiny_f2_c", "s_open_tiny_f2_c", "s_mid_tiny_f2_c", "s_close_tiny_f2_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f2_c", "s_open_tiny_f2_c", "s_mid_tiny_f2_c", "s_close_tiny_f2_c",)),)

class L2CancelVGFSDayVSF2A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f2_a"
    cols = ("s_auc_tiny_f2_a", "s_open_tiny_f2_a", "s_mid_tiny_f2_a", "s_close_tiny_f2_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f2_a", "s_open_tiny_f2_a", "s_mid_tiny_f2_a", "s_close_tiny_f2_a",)),)

class L2CancelVGFSDayVSF3C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f3_c"
    cols = ("s_auc_tiny_f3_c", "s_open_tiny_f3_c", "s_mid_tiny_f3_c", "s_close_tiny_f3_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f3_c", "s_open_tiny_f3_c", "s_mid_tiny_f3_c", "s_close_tiny_f3_c",)),)

class L2CancelVGFSDayVSF3A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f3_a"
    cols = ("s_auc_tiny_f3_a", "s_open_tiny_f3_a", "s_mid_tiny_f3_a", "s_close_tiny_f3_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f3_a", "s_open_tiny_f3_a", "s_mid_tiny_f3_a", "s_close_tiny_f3_a",)),)

class L2CancelVGFSDayVSF4C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f4_c"
    cols = ("s_auc_tiny_f4_c", "s_open_tiny_f4_c", "s_mid_tiny_f4_c", "s_close_tiny_f4_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f4_c", "s_open_tiny_f4_c", "s_mid_tiny_f4_c", "s_close_tiny_f4_c",)),)

class L2CancelVGFSDayVSF4A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f4_a"
    cols = ("s_auc_tiny_f4_a", "s_open_tiny_f4_a", "s_mid_tiny_f4_a", "s_close_tiny_f4_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f4_a", "s_open_tiny_f4_a", "s_mid_tiny_f4_a", "s_close_tiny_f4_a",)),)

class L2CancelVGFSDayVSF5C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f5_c"
    cols = ("s_auc_tiny_f5_c", "s_open_tiny_f5_c", "s_mid_tiny_f5_c", "s_close_tiny_f5_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f5_c", "s_open_tiny_f5_c", "s_mid_tiny_f5_c", "s_close_tiny_f5_c",)),)

class L2CancelVGFSDayVSF5A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f5_a"
    cols = ("s_auc_tiny_f5_a", "s_open_tiny_f5_a", "s_mid_tiny_f5_a", "s_close_tiny_f5_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f5_a", "s_open_tiny_f5_a", "s_mid_tiny_f5_a", "s_close_tiny_f5_a",)),)

class L2CancelVGFSDayVSF6C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f6_c"
    cols = ("s_auc_tiny_f6_c", "s_open_tiny_f6_c", "s_mid_tiny_f6_c", "s_close_tiny_f6_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f6_c", "s_open_tiny_f6_c", "s_mid_tiny_f6_c", "s_close_tiny_f6_c",)),)

class L2CancelVGFSDayVSF6A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f6_a"
    cols = ("s_auc_tiny_f6_a", "s_open_tiny_f6_a", "s_mid_tiny_f6_a", "s_close_tiny_f6_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f6_a", "s_open_tiny_f6_a", "s_mid_tiny_f6_a", "s_close_tiny_f6_a",)),)

class L2CancelVGFSDayVSF7C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f7_c"
    cols = ("s_auc_tiny_f7_c", "s_open_tiny_f7_c", "s_mid_tiny_f7_c", "s_close_tiny_f7_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f7_c", "s_open_tiny_f7_c", "s_mid_tiny_f7_c", "s_close_tiny_f7_c",)),)

class L2CancelVGFSDayVSF7A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_f7_a"
    cols = ("s_auc_tiny_f7_a", "s_open_tiny_f7_a", "s_mid_tiny_f7_a", "s_close_tiny_f7_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f7_a", "s_open_tiny_f7_a", "s_mid_tiny_f7_a", "s_close_tiny_f7_a",)),)

class L2CancelVGFSDayVSFALLC(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_fall_c"
    cols = ("s_auc_tiny_f0_c", "s_auc_tiny_f1_c", "s_auc_tiny_f2_c", "s_auc_tiny_f3_c", "s_auc_tiny_f4_c", "s_auc_tiny_f5_c", "s_auc_tiny_f6_c", "s_auc_tiny_f7_c", "s_auc_tiny_fnv_c", "s_open_tiny_f0_c", "s_open_tiny_f1_c", "s_open_tiny_f2_c", "s_open_tiny_f3_c", "s_open_tiny_f4_c", "s_open_tiny_f5_c", "s_open_tiny_f6_c", "s_open_tiny_f7_c", "s_open_tiny_fnv_c", "s_mid_tiny_f0_c", "s_mid_tiny_f1_c", "s_mid_tiny_f2_c", "s_mid_tiny_f3_c", "s_mid_tiny_f4_c", "s_mid_tiny_f5_c", "s_mid_tiny_f6_c", "s_mid_tiny_f7_c", "s_mid_tiny_fnv_c", "s_close_tiny_f0_c", "s_close_tiny_f1_c", "s_close_tiny_f2_c", "s_close_tiny_f3_c", "s_close_tiny_f4_c", "s_close_tiny_f5_c", "s_close_tiny_f6_c", "s_close_tiny_f7_c", "s_close_tiny_fnv_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f0_c", "s_auc_tiny_f1_c", "s_auc_tiny_f2_c", "s_auc_tiny_f3_c", "s_auc_tiny_f4_c", "s_auc_tiny_f5_c", "s_auc_tiny_f6_c", "s_auc_tiny_f7_c", "s_auc_tiny_fnv_c", "s_open_tiny_f0_c", "s_open_tiny_f1_c", "s_open_tiny_f2_c", "s_open_tiny_f3_c", "s_open_tiny_f4_c", "s_open_tiny_f5_c", "s_open_tiny_f6_c", "s_open_tiny_f7_c", "s_open_tiny_fnv_c", "s_mid_tiny_f0_c", "s_mid_tiny_f1_c", "s_mid_tiny_f2_c", "s_mid_tiny_f3_c", "s_mid_tiny_f4_c", "s_mid_tiny_f5_c", "s_mid_tiny_f6_c", "s_mid_tiny_f7_c", "s_mid_tiny_fnv_c", "s_close_tiny_f0_c", "s_close_tiny_f1_c", "s_close_tiny_f2_c", "s_close_tiny_f3_c", "s_close_tiny_f4_c", "s_close_tiny_f5_c", "s_close_tiny_f6_c", "s_close_tiny_f7_c", "s_close_tiny_fnv_c",)),)

class L2CancelVGFSDayVSFALLA(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vs_fall_a"
    cols = ("s_auc_tiny_f0_a", "s_auc_tiny_f1_a", "s_auc_tiny_f2_a", "s_auc_tiny_f3_a", "s_auc_tiny_f4_a", "s_auc_tiny_f5_a", "s_auc_tiny_f6_a", "s_auc_tiny_f7_a", "s_auc_tiny_fnv_a", "s_open_tiny_f0_a", "s_open_tiny_f1_a", "s_open_tiny_f2_a", "s_open_tiny_f3_a", "s_open_tiny_f4_a", "s_open_tiny_f5_a", "s_open_tiny_f6_a", "s_open_tiny_f7_a", "s_open_tiny_fnv_a", "s_mid_tiny_f0_a", "s_mid_tiny_f1_a", "s_mid_tiny_f2_a", "s_mid_tiny_f3_a", "s_mid_tiny_f4_a", "s_mid_tiny_f5_a", "s_mid_tiny_f6_a", "s_mid_tiny_f7_a", "s_mid_tiny_fnv_a", "s_close_tiny_f0_a", "s_close_tiny_f1_a", "s_close_tiny_f2_a", "s_close_tiny_f3_a", "s_close_tiny_f4_a", "s_close_tiny_f5_a", "s_close_tiny_f6_a", "s_close_tiny_f7_a", "s_close_tiny_fnv_a",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_f0_a", "s_auc_tiny_f1_a", "s_auc_tiny_f2_a", "s_auc_tiny_f3_a", "s_auc_tiny_f4_a", "s_auc_tiny_f5_a", "s_auc_tiny_f6_a", "s_auc_tiny_f7_a", "s_auc_tiny_fnv_a", "s_open_tiny_f0_a", "s_open_tiny_f1_a", "s_open_tiny_f2_a", "s_open_tiny_f3_a", "s_open_tiny_f4_a", "s_open_tiny_f5_a", "s_open_tiny_f6_a", "s_open_tiny_f7_a", "s_open_tiny_fnv_a", "s_mid_tiny_f0_a", "s_mid_tiny_f1_a", "s_mid_tiny_f2_a", "s_mid_tiny_f3_a", "s_mid_tiny_f4_a", "s_mid_tiny_f5_a", "s_mid_tiny_f6_a", "s_mid_tiny_f7_a", "s_mid_tiny_fnv_a", "s_close_tiny_f0_a", "s_close_tiny_f1_a", "s_close_tiny_f2_a", "s_close_tiny_f3_a", "s_close_tiny_f4_a", "s_close_tiny_f5_a", "s_close_tiny_f6_a", "s_close_tiny_f7_a", "s_close_tiny_fnv_a",)),)

class L2CancelVGFSDayVXF0C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f0_c"
    cols = ("s_auc_vx_f0_c", "s_open_vx_f0_c", "s_mid_vx_f0_c", "s_close_vx_f0_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f0_c", "s_open_vx_f0_c", "s_mid_vx_f0_c", "s_close_vx_f0_c",)),)

class L2CancelVGFSDayVXF0A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f0_a"
    cols = ("s_auc_vx_f0_a", "s_open_vx_f0_a", "s_mid_vx_f0_a", "s_close_vx_f0_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f0_a", "s_open_vx_f0_a", "s_mid_vx_f0_a", "s_close_vx_f0_a",)),)

class L2CancelVGFSDayVXF1C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f1_c"
    cols = ("s_auc_vx_f1_c", "s_open_vx_f1_c", "s_mid_vx_f1_c", "s_close_vx_f1_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f1_c", "s_open_vx_f1_c", "s_mid_vx_f1_c", "s_close_vx_f1_c",)),)

class L2CancelVGFSDayVXF1A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f1_a"
    cols = ("s_auc_vx_f1_a", "s_open_vx_f1_a", "s_mid_vx_f1_a", "s_close_vx_f1_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f1_a", "s_open_vx_f1_a", "s_mid_vx_f1_a", "s_close_vx_f1_a",)),)

class L2CancelVGFSDayVXF2C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f2_c"
    cols = ("s_auc_vx_f2_c", "s_open_vx_f2_c", "s_mid_vx_f2_c", "s_close_vx_f2_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f2_c", "s_open_vx_f2_c", "s_mid_vx_f2_c", "s_close_vx_f2_c",)),)

class L2CancelVGFSDayVXF2A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f2_a"
    cols = ("s_auc_vx_f2_a", "s_open_vx_f2_a", "s_mid_vx_f2_a", "s_close_vx_f2_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f2_a", "s_open_vx_f2_a", "s_mid_vx_f2_a", "s_close_vx_f2_a",)),)

class L2CancelVGFSDayVXF3C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f3_c"
    cols = ("s_auc_vx_f3_c", "s_open_vx_f3_c", "s_mid_vx_f3_c", "s_close_vx_f3_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f3_c", "s_open_vx_f3_c", "s_mid_vx_f3_c", "s_close_vx_f3_c",)),)

class L2CancelVGFSDayVXF3A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f3_a"
    cols = ("s_auc_vx_f3_a", "s_open_vx_f3_a", "s_mid_vx_f3_a", "s_close_vx_f3_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f3_a", "s_open_vx_f3_a", "s_mid_vx_f3_a", "s_close_vx_f3_a",)),)

class L2CancelVGFSDayVXF4C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f4_c"
    cols = ("s_auc_vx_f4_c", "s_open_vx_f4_c", "s_mid_vx_f4_c", "s_close_vx_f4_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f4_c", "s_open_vx_f4_c", "s_mid_vx_f4_c", "s_close_vx_f4_c",)),)

class L2CancelVGFSDayVXF4A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f4_a"
    cols = ("s_auc_vx_f4_a", "s_open_vx_f4_a", "s_mid_vx_f4_a", "s_close_vx_f4_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f4_a", "s_open_vx_f4_a", "s_mid_vx_f4_a", "s_close_vx_f4_a",)),)

class L2CancelVGFSDayVXF5C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f5_c"
    cols = ("s_auc_vx_f5_c", "s_open_vx_f5_c", "s_mid_vx_f5_c", "s_close_vx_f5_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f5_c", "s_open_vx_f5_c", "s_mid_vx_f5_c", "s_close_vx_f5_c",)),)

class L2CancelVGFSDayVXF5A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f5_a"
    cols = ("s_auc_vx_f5_a", "s_open_vx_f5_a", "s_mid_vx_f5_a", "s_close_vx_f5_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f5_a", "s_open_vx_f5_a", "s_mid_vx_f5_a", "s_close_vx_f5_a",)),)

class L2CancelVGFSDayVXF6C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f6_c"
    cols = ("s_auc_vx_f6_c", "s_open_vx_f6_c", "s_mid_vx_f6_c", "s_close_vx_f6_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f6_c", "s_open_vx_f6_c", "s_mid_vx_f6_c", "s_close_vx_f6_c",)),)

class L2CancelVGFSDayVXF6A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f6_a"
    cols = ("s_auc_vx_f6_a", "s_open_vx_f6_a", "s_mid_vx_f6_a", "s_close_vx_f6_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f6_a", "s_open_vx_f6_a", "s_mid_vx_f6_a", "s_close_vx_f6_a",)),)

class L2CancelVGFSDayVXF7C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f7_c"
    cols = ("s_auc_vx_f7_c", "s_open_vx_f7_c", "s_mid_vx_f7_c", "s_close_vx_f7_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f7_c", "s_open_vx_f7_c", "s_mid_vx_f7_c", "s_close_vx_f7_c",)),)

class L2CancelVGFSDayVXF7A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_f7_a"
    cols = ("s_auc_vx_f7_a", "s_open_vx_f7_a", "s_mid_vx_f7_a", "s_close_vx_f7_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f7_a", "s_open_vx_f7_a", "s_mid_vx_f7_a", "s_close_vx_f7_a",)),)

class L2CancelVGFSDayVXFALLC(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_fall_c"
    cols = ("s_auc_vx_f0_c", "s_auc_vx_f1_c", "s_auc_vx_f2_c", "s_auc_vx_f3_c", "s_auc_vx_f4_c", "s_auc_vx_f5_c", "s_auc_vx_f6_c", "s_auc_vx_f7_c", "s_auc_vx_fnv_c", "s_open_vx_f0_c", "s_open_vx_f1_c", "s_open_vx_f2_c", "s_open_vx_f3_c", "s_open_vx_f4_c", "s_open_vx_f5_c", "s_open_vx_f6_c", "s_open_vx_f7_c", "s_open_vx_fnv_c", "s_mid_vx_f0_c", "s_mid_vx_f1_c", "s_mid_vx_f2_c", "s_mid_vx_f3_c", "s_mid_vx_f4_c", "s_mid_vx_f5_c", "s_mid_vx_f6_c", "s_mid_vx_f7_c", "s_mid_vx_fnv_c", "s_close_vx_f0_c", "s_close_vx_f1_c", "s_close_vx_f2_c", "s_close_vx_f3_c", "s_close_vx_f4_c", "s_close_vx_f5_c", "s_close_vx_f6_c", "s_close_vx_f7_c", "s_close_vx_fnv_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 卖单 全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f0_c", "s_auc_vx_f1_c", "s_auc_vx_f2_c", "s_auc_vx_f3_c", "s_auc_vx_f4_c", "s_auc_vx_f5_c", "s_auc_vx_f6_c", "s_auc_vx_f7_c", "s_auc_vx_fnv_c", "s_open_vx_f0_c", "s_open_vx_f1_c", "s_open_vx_f2_c", "s_open_vx_f3_c", "s_open_vx_f4_c", "s_open_vx_f5_c", "s_open_vx_f6_c", "s_open_vx_f7_c", "s_open_vx_fnv_c", "s_mid_vx_f0_c", "s_mid_vx_f1_c", "s_mid_vx_f2_c", "s_mid_vx_f3_c", "s_mid_vx_f4_c", "s_mid_vx_f5_c", "s_mid_vx_f6_c", "s_mid_vx_f7_c", "s_mid_vx_fnv_c", "s_close_vx_f0_c", "s_close_vx_f1_c", "s_close_vx_f2_c", "s_close_vx_f3_c", "s_close_vx_f4_c", "s_close_vx_f5_c", "s_close_vx_f6_c", "s_close_vx_f7_c", "s_close_vx_fnv_c",)),)

class L2CancelVGFSDayVXFALLA(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_day_vx_fall_a"
    cols = ("s_auc_vx_f0_a", "s_auc_vx_f1_a", "s_auc_vx_f2_a", "s_auc_vx_f3_a", "s_auc_vx_f4_a", "s_auc_vx_f5_a", "s_auc_vx_f6_a", "s_auc_vx_f7_a", "s_auc_vx_fnv_a", "s_open_vx_f0_a", "s_open_vx_f1_a", "s_open_vx_f2_a", "s_open_vx_f3_a", "s_open_vx_f4_a", "s_open_vx_f5_a", "s_open_vx_f6_a", "s_open_vx_f7_a", "s_open_vx_fnv_a", "s_mid_vx_f0_a", "s_mid_vx_f1_a", "s_mid_vx_f2_a", "s_mid_vx_f3_a", "s_mid_vx_f4_a", "s_mid_vx_f5_a", "s_mid_vx_f6_a", "s_mid_vx_f7_a", "s_mid_vx_fnv_a", "s_close_vx_f0_a", "s_close_vx_f1_a", "s_close_vx_f2_a", "s_close_vx_f3_a", "s_close_vx_f4_a", "s_close_vx_f5_a", "s_close_vx_f6_a", "s_close_vx_f7_a", "s_close_vx_fnv_a",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 卖单 全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_f0_a", "s_auc_vx_f1_a", "s_auc_vx_f2_a", "s_auc_vx_f3_a", "s_auc_vx_f4_a", "s_auc_vx_f5_a", "s_auc_vx_f6_a", "s_auc_vx_f7_a", "s_auc_vx_fnv_a", "s_open_vx_f0_a", "s_open_vx_f1_a", "s_open_vx_f2_a", "s_open_vx_f3_a", "s_open_vx_f4_a", "s_open_vx_f5_a", "s_open_vx_f6_a", "s_open_vx_f7_a", "s_open_vx_fnv_a", "s_mid_vx_f0_a", "s_mid_vx_f1_a", "s_mid_vx_f2_a", "s_mid_vx_f3_a", "s_mid_vx_f4_a", "s_mid_vx_f5_a", "s_mid_vx_f6_a", "s_mid_vx_f7_a", "s_mid_vx_fnv_a", "s_close_vx_f0_a", "s_close_vx_f1_a", "s_close_vx_f2_a", "s_close_vx_f3_a", "s_close_vx_f4_a", "s_close_vx_f5_a", "s_close_vx_f6_a", "s_close_vx_f7_a", "s_close_vx_fnv_a",)),)

class L2CancelVGFSOpenVSF0C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f0_c"
    cols = ("s_open_tiny_f0_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f0_c",)),)

class L2CancelVGFSOpenVSF0A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f0_a"
    cols = ("s_open_tiny_f0_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f0_a",)),)

class L2CancelVGFSOpenVSF1C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f1_c"
    cols = ("s_open_tiny_f1_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f1_c",)),)

class L2CancelVGFSOpenVSF1A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f1_a"
    cols = ("s_open_tiny_f1_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f1_a",)),)

class L2CancelVGFSOpenVSF2C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f2_c"
    cols = ("s_open_tiny_f2_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f2_c",)),)

class L2CancelVGFSOpenVSF2A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f2_a"
    cols = ("s_open_tiny_f2_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f2_a",)),)

class L2CancelVGFSOpenVSF3C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f3_c"
    cols = ("s_open_tiny_f3_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f3_c",)),)

class L2CancelVGFSOpenVSF3A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f3_a"
    cols = ("s_open_tiny_f3_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f3_a",)),)

class L2CancelVGFSOpenVSF4C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f4_c"
    cols = ("s_open_tiny_f4_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f4_c",)),)

class L2CancelVGFSOpenVSF4A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f4_a"
    cols = ("s_open_tiny_f4_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f4_a",)),)

class L2CancelVGFSOpenVSF5C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f5_c"
    cols = ("s_open_tiny_f5_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f5_c",)),)

class L2CancelVGFSOpenVSF5A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f5_a"
    cols = ("s_open_tiny_f5_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f5_a",)),)

class L2CancelVGFSOpenVSF6C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f6_c"
    cols = ("s_open_tiny_f6_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f6_c",)),)

class L2CancelVGFSOpenVSF6A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f6_a"
    cols = ("s_open_tiny_f6_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f6_a",)),)

class L2CancelVGFSOpenVSF7C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f7_c"
    cols = ("s_open_tiny_f7_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f7_c",)),)

class L2CancelVGFSOpenVSF7A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_f7_a"
    cols = ("s_open_tiny_f7_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f7_a",)),)

class L2CancelVGFSOpenVSFALLC(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_fall_c"
    cols = ("s_open_tiny_f0_c", "s_open_tiny_f1_c", "s_open_tiny_f2_c", "s_open_tiny_f3_c", "s_open_tiny_f4_c", "s_open_tiny_f5_c", "s_open_tiny_f6_c", "s_open_tiny_f7_c", "s_open_tiny_fnv_c",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f0_c", "s_open_tiny_f1_c", "s_open_tiny_f2_c", "s_open_tiny_f3_c", "s_open_tiny_f4_c", "s_open_tiny_f5_c", "s_open_tiny_f6_c", "s_open_tiny_f7_c", "s_open_tiny_fnv_c",)),)

class L2CancelVGFSOpenVSFALLA(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vs_fall_a"
    cols = ("s_open_tiny_f0_a", "s_open_tiny_f1_a", "s_open_tiny_f2_a", "s_open_tiny_f3_a", "s_open_tiny_f4_a", "s_open_tiny_f5_a", "s_open_tiny_f6_a", "s_open_tiny_f7_a", "s_open_tiny_fnv_a",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_f0_a", "s_open_tiny_f1_a", "s_open_tiny_f2_a", "s_open_tiny_f3_a", "s_open_tiny_f4_a", "s_open_tiny_f5_a", "s_open_tiny_f6_a", "s_open_tiny_f7_a", "s_open_tiny_fnv_a",)),)

class L2CancelVGFSOpenVXF0C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f0_c"
    cols = ("s_open_vx_f0_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f0_c",)),)

class L2CancelVGFSOpenVXF0A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f0_a"
    cols = ("s_open_vx_f0_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f0_a",)),)

class L2CancelVGFSOpenVXF1C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f1_c"
    cols = ("s_open_vx_f1_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f1_c",)),)

class L2CancelVGFSOpenVXF1A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f1_a"
    cols = ("s_open_vx_f1_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f1_a",)),)

class L2CancelVGFSOpenVXF2C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f2_c"
    cols = ("s_open_vx_f2_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f2_c",)),)

class L2CancelVGFSOpenVXF2A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f2_a"
    cols = ("s_open_vx_f2_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f2_a",)),)

class L2CancelVGFSOpenVXF3C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f3_c"
    cols = ("s_open_vx_f3_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f3_c",)),)

class L2CancelVGFSOpenVXF3A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f3_a"
    cols = ("s_open_vx_f3_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f3_a",)),)

class L2CancelVGFSOpenVXF4C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f4_c"
    cols = ("s_open_vx_f4_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f4_c",)),)

class L2CancelVGFSOpenVXF4A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f4_a"
    cols = ("s_open_vx_f4_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f4_a",)),)

class L2CancelVGFSOpenVXF5C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f5_c"
    cols = ("s_open_vx_f5_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f5_c",)),)

class L2CancelVGFSOpenVXF5A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f5_a"
    cols = ("s_open_vx_f5_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f5_a",)),)

class L2CancelVGFSOpenVXF6C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f6_c"
    cols = ("s_open_vx_f6_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f6_c",)),)

class L2CancelVGFSOpenVXF6A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f6_a"
    cols = ("s_open_vx_f6_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f6_a",)),)

class L2CancelVGFSOpenVXF7C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f7_c"
    cols = ("s_open_vx_f7_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f7_c",)),)

class L2CancelVGFSOpenVXF7A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_f7_a"
    cols = ("s_open_vx_f7_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f7_a",)),)

class L2CancelVGFSOpenVXFALLC(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_fall_c"
    cols = ("s_open_vx_f0_c", "s_open_vx_f1_c", "s_open_vx_f2_c", "s_open_vx_f3_c", "s_open_vx_f4_c", "s_open_vx_f5_c", "s_open_vx_f6_c", "s_open_vx_f7_c", "s_open_vx_fnv_c",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f0_c", "s_open_vx_f1_c", "s_open_vx_f2_c", "s_open_vx_f3_c", "s_open_vx_f4_c", "s_open_vx_f5_c", "s_open_vx_f6_c", "s_open_vx_f7_c", "s_open_vx_fnv_c",)),)

class L2CancelVGFSOpenVXFALLA(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgf_s_open_vx_fall_a"
    cols = ("s_open_vx_f0_a", "s_open_vx_f1_a", "s_open_vx_f2_a", "s_open_vx_f3_a", "s_open_vx_f4_a", "s_open_vx_f5_a", "s_open_vx_f6_a", "s_open_vx_f7_a", "s_open_vx_fnv_a",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_f0_a", "s_open_vx_f1_a", "s_open_vx_f2_a", "s_open_vx_f3_a", "s_open_vx_f4_a", "s_open_vx_f5_a", "s_open_vx_f6_a", "s_open_vx_f7_a", "s_open_vx_fnv_a",)),)

class L2CancelVGHBDayVSH0C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h0_c"
    cols = ("b_auc_tiny_h0_c", "b_open_tiny_h0_c", "b_mid_tiny_h0_c", "b_close_tiny_h0_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h0_c", "b_open_tiny_h0_c", "b_mid_tiny_h0_c", "b_close_tiny_h0_c",)),)

class L2CancelVGHBDayVSH0A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h0_a"
    cols = ("b_auc_tiny_h0_a", "b_open_tiny_h0_a", "b_mid_tiny_h0_a", "b_close_tiny_h0_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h0_a", "b_open_tiny_h0_a", "b_mid_tiny_h0_a", "b_close_tiny_h0_a",)),)

class L2CancelVGHBDayVSH1C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h1_c"
    cols = ("b_auc_tiny_h1_c", "b_open_tiny_h1_c", "b_mid_tiny_h1_c", "b_close_tiny_h1_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h1_c", "b_open_tiny_h1_c", "b_mid_tiny_h1_c", "b_close_tiny_h1_c",)),)

class L2CancelVGHBDayVSH1A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h1_a"
    cols = ("b_auc_tiny_h1_a", "b_open_tiny_h1_a", "b_mid_tiny_h1_a", "b_close_tiny_h1_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h1_a", "b_open_tiny_h1_a", "b_mid_tiny_h1_a", "b_close_tiny_h1_a",)),)

class L2CancelVGHBDayVSH2C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h2_c"
    cols = ("b_auc_tiny_h2_c", "b_open_tiny_h2_c", "b_mid_tiny_h2_c", "b_close_tiny_h2_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h2_c", "b_open_tiny_h2_c", "b_mid_tiny_h2_c", "b_close_tiny_h2_c",)),)

class L2CancelVGHBDayVSH2A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h2_a"
    cols = ("b_auc_tiny_h2_a", "b_open_tiny_h2_a", "b_mid_tiny_h2_a", "b_close_tiny_h2_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h2_a", "b_open_tiny_h2_a", "b_mid_tiny_h2_a", "b_close_tiny_h2_a",)),)

class L2CancelVGHBDayVSH3C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h3_c"
    cols = ("b_auc_tiny_h3_c", "b_open_tiny_h3_c", "b_mid_tiny_h3_c", "b_close_tiny_h3_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h3_c", "b_open_tiny_h3_c", "b_mid_tiny_h3_c", "b_close_tiny_h3_c",)),)

class L2CancelVGHBDayVSH3A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h3_a"
    cols = ("b_auc_tiny_h3_a", "b_open_tiny_h3_a", "b_mid_tiny_h3_a", "b_close_tiny_h3_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h3_a", "b_open_tiny_h3_a", "b_mid_tiny_h3_a", "b_close_tiny_h3_a",)),)

class L2CancelVGHBDayVSH4C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h4_c"
    cols = ("b_auc_tiny_h4_c", "b_open_tiny_h4_c", "b_mid_tiny_h4_c", "b_close_tiny_h4_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h4_c", "b_open_tiny_h4_c", "b_mid_tiny_h4_c", "b_close_tiny_h4_c",)),)

class L2CancelVGHBDayVSH4A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h4_a"
    cols = ("b_auc_tiny_h4_a", "b_open_tiny_h4_a", "b_mid_tiny_h4_a", "b_close_tiny_h4_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h4_a", "b_open_tiny_h4_a", "b_mid_tiny_h4_a", "b_close_tiny_h4_a",)),)

class L2CancelVGHBDayVSH5C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h5_c"
    cols = ("b_auc_tiny_h5_c", "b_open_tiny_h5_c", "b_mid_tiny_h5_c", "b_close_tiny_h5_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h5_c", "b_open_tiny_h5_c", "b_mid_tiny_h5_c", "b_close_tiny_h5_c",)),)

class L2CancelVGHBDayVSH5A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h5_a"
    cols = ("b_auc_tiny_h5_a", "b_open_tiny_h5_a", "b_mid_tiny_h5_a", "b_close_tiny_h5_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h5_a", "b_open_tiny_h5_a", "b_mid_tiny_h5_a", "b_close_tiny_h5_a",)),)

class L2CancelVGHBDayVSH6C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h6_c"
    cols = ("b_auc_tiny_h6_c", "b_open_tiny_h6_c", "b_mid_tiny_h6_c", "b_close_tiny_h6_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h6_c", "b_open_tiny_h6_c", "b_mid_tiny_h6_c", "b_close_tiny_h6_c",)),)

class L2CancelVGHBDayVSH6A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h6_a"
    cols = ("b_auc_tiny_h6_a", "b_open_tiny_h6_a", "b_mid_tiny_h6_a", "b_close_tiny_h6_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h6_a", "b_open_tiny_h6_a", "b_mid_tiny_h6_a", "b_close_tiny_h6_a",)),)

class L2CancelVGHBDayVSH7C(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h7_c"
    cols = ("b_auc_tiny_h7_c", "b_open_tiny_h7_c", "b_mid_tiny_h7_c", "b_close_tiny_h7_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h7_c", "b_open_tiny_h7_c", "b_mid_tiny_h7_c", "b_close_tiny_h7_c",)),)

class L2CancelVGHBDayVSH7A(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_h7_a"
    cols = ("b_auc_tiny_h7_a", "b_open_tiny_h7_a", "b_mid_tiny_h7_a", "b_close_tiny_h7_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h7_a", "b_open_tiny_h7_a", "b_mid_tiny_h7_a", "b_close_tiny_h7_a",)),)

class L2CancelVGHBDayVSHALLC(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_hall_c"
    cols = ("b_auc_tiny_h0_c", "b_auc_tiny_h1_c", "b_auc_tiny_h2_c", "b_auc_tiny_h3_c", "b_auc_tiny_h4_c", "b_auc_tiny_h5_c", "b_auc_tiny_h6_c", "b_auc_tiny_h7_c", "b_auc_tiny_h8_c", "b_open_tiny_h0_c", "b_open_tiny_h1_c", "b_open_tiny_h2_c", "b_open_tiny_h3_c", "b_open_tiny_h4_c", "b_open_tiny_h5_c", "b_open_tiny_h6_c", "b_open_tiny_h7_c", "b_open_tiny_h8_c", "b_mid_tiny_h0_c", "b_mid_tiny_h1_c", "b_mid_tiny_h2_c", "b_mid_tiny_h3_c", "b_mid_tiny_h4_c", "b_mid_tiny_h5_c", "b_mid_tiny_h6_c", "b_mid_tiny_h7_c", "b_mid_tiny_h8_c", "b_close_tiny_h0_c", "b_close_tiny_h1_c", "b_close_tiny_h2_c", "b_close_tiny_h3_c", "b_close_tiny_h4_c", "b_close_tiny_h5_c", "b_close_tiny_h6_c", "b_close_tiny_h7_c", "b_close_tiny_h8_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h0_c", "b_auc_tiny_h1_c", "b_auc_tiny_h2_c", "b_auc_tiny_h3_c", "b_auc_tiny_h4_c", "b_auc_tiny_h5_c", "b_auc_tiny_h6_c", "b_auc_tiny_h7_c", "b_auc_tiny_h8_c", "b_open_tiny_h0_c", "b_open_tiny_h1_c", "b_open_tiny_h2_c", "b_open_tiny_h3_c", "b_open_tiny_h4_c", "b_open_tiny_h5_c", "b_open_tiny_h6_c", "b_open_tiny_h7_c", "b_open_tiny_h8_c", "b_mid_tiny_h0_c", "b_mid_tiny_h1_c", "b_mid_tiny_h2_c", "b_mid_tiny_h3_c", "b_mid_tiny_h4_c", "b_mid_tiny_h5_c", "b_mid_tiny_h6_c", "b_mid_tiny_h7_c", "b_mid_tiny_h8_c", "b_close_tiny_h0_c", "b_close_tiny_h1_c", "b_close_tiny_h2_c", "b_close_tiny_h3_c", "b_close_tiny_h4_c", "b_close_tiny_h5_c", "b_close_tiny_h6_c", "b_close_tiny_h7_c", "b_close_tiny_h8_c",)),)

class L2CancelVGHBDayVSHALLA(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vs_hall_a"
    cols = ("b_auc_tiny_h0_a", "b_auc_tiny_h1_a", "b_auc_tiny_h2_a", "b_auc_tiny_h3_a", "b_auc_tiny_h4_a", "b_auc_tiny_h5_a", "b_auc_tiny_h6_a", "b_auc_tiny_h7_a", "b_auc_tiny_h8_a", "b_open_tiny_h0_a", "b_open_tiny_h1_a", "b_open_tiny_h2_a", "b_open_tiny_h3_a", "b_open_tiny_h4_a", "b_open_tiny_h5_a", "b_open_tiny_h6_a", "b_open_tiny_h7_a", "b_open_tiny_h8_a", "b_mid_tiny_h0_a", "b_mid_tiny_h1_a", "b_mid_tiny_h2_a", "b_mid_tiny_h3_a", "b_mid_tiny_h4_a", "b_mid_tiny_h5_a", "b_mid_tiny_h6_a", "b_mid_tiny_h7_a", "b_mid_tiny_h8_a", "b_close_tiny_h0_a", "b_close_tiny_h1_a", "b_close_tiny_h2_a", "b_close_tiny_h3_a", "b_close_tiny_h4_a", "b_close_tiny_h5_a", "b_close_tiny_h6_a", "b_close_tiny_h7_a", "b_close_tiny_h8_a",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_h0_a", "b_auc_tiny_h1_a", "b_auc_tiny_h2_a", "b_auc_tiny_h3_a", "b_auc_tiny_h4_a", "b_auc_tiny_h5_a", "b_auc_tiny_h6_a", "b_auc_tiny_h7_a", "b_auc_tiny_h8_a", "b_open_tiny_h0_a", "b_open_tiny_h1_a", "b_open_tiny_h2_a", "b_open_tiny_h3_a", "b_open_tiny_h4_a", "b_open_tiny_h5_a", "b_open_tiny_h6_a", "b_open_tiny_h7_a", "b_open_tiny_h8_a", "b_mid_tiny_h0_a", "b_mid_tiny_h1_a", "b_mid_tiny_h2_a", "b_mid_tiny_h3_a", "b_mid_tiny_h4_a", "b_mid_tiny_h5_a", "b_mid_tiny_h6_a", "b_mid_tiny_h7_a", "b_mid_tiny_h8_a", "b_close_tiny_h0_a", "b_close_tiny_h1_a", "b_close_tiny_h2_a", "b_close_tiny_h3_a", "b_close_tiny_h4_a", "b_close_tiny_h5_a", "b_close_tiny_h6_a", "b_close_tiny_h7_a", "b_close_tiny_h8_a",)),)

class L2CancelVGHBDayVXH0C(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h0_c"
    cols = ("b_auc_vx_h0_c", "b_open_vx_h0_c", "b_mid_vx_h0_c", "b_close_vx_h0_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h0_c", "b_open_vx_h0_c", "b_mid_vx_h0_c", "b_close_vx_h0_c",)),)

class L2CancelVGHBDayVXH0A(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h0_a"
    cols = ("b_auc_vx_h0_a", "b_open_vx_h0_a", "b_mid_vx_h0_a", "b_close_vx_h0_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h0_a", "b_open_vx_h0_a", "b_mid_vx_h0_a", "b_close_vx_h0_a",)),)

class L2CancelVGHBDayVXH1C(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h1_c"
    cols = ("b_auc_vx_h1_c", "b_open_vx_h1_c", "b_mid_vx_h1_c", "b_close_vx_h1_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h1_c", "b_open_vx_h1_c", "b_mid_vx_h1_c", "b_close_vx_h1_c",)),)

class L2CancelVGHBDayVXH1A(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h1_a"
    cols = ("b_auc_vx_h1_a", "b_open_vx_h1_a", "b_mid_vx_h1_a", "b_close_vx_h1_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h1_a", "b_open_vx_h1_a", "b_mid_vx_h1_a", "b_close_vx_h1_a",)),)

class L2CancelVGHBDayVXH2C(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h2_c"
    cols = ("b_auc_vx_h2_c", "b_open_vx_h2_c", "b_mid_vx_h2_c", "b_close_vx_h2_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h2_c", "b_open_vx_h2_c", "b_mid_vx_h2_c", "b_close_vx_h2_c",)),)

class L2CancelVGHBDayVXH2A(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h2_a"
    cols = ("b_auc_vx_h2_a", "b_open_vx_h2_a", "b_mid_vx_h2_a", "b_close_vx_h2_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h2_a", "b_open_vx_h2_a", "b_mid_vx_h2_a", "b_close_vx_h2_a",)),)

class L2CancelVGHBDayVXH3C(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h3_c"
    cols = ("b_auc_vx_h3_c", "b_open_vx_h3_c", "b_mid_vx_h3_c", "b_close_vx_h3_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h3_c", "b_open_vx_h3_c", "b_mid_vx_h3_c", "b_close_vx_h3_c",)),)

class L2CancelVGHBDayVXH3A(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h3_a"
    cols = ("b_auc_vx_h3_a", "b_open_vx_h3_a", "b_mid_vx_h3_a", "b_close_vx_h3_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h3_a", "b_open_vx_h3_a", "b_mid_vx_h3_a", "b_close_vx_h3_a",)),)

class L2CancelVGHBDayVXH4C(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h4_c"
    cols = ("b_auc_vx_h4_c", "b_open_vx_h4_c", "b_mid_vx_h4_c", "b_close_vx_h4_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h4_c", "b_open_vx_h4_c", "b_mid_vx_h4_c", "b_close_vx_h4_c",)),)

class L2CancelVGHBDayVXH4A(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h4_a"
    cols = ("b_auc_vx_h4_a", "b_open_vx_h4_a", "b_mid_vx_h4_a", "b_close_vx_h4_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h4_a", "b_open_vx_h4_a", "b_mid_vx_h4_a", "b_close_vx_h4_a",)),)

class L2CancelVGHBDayVXH5C(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h5_c"
    cols = ("b_auc_vx_h5_c", "b_open_vx_h5_c", "b_mid_vx_h5_c", "b_close_vx_h5_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h5_c", "b_open_vx_h5_c", "b_mid_vx_h5_c", "b_close_vx_h5_c",)),)

class L2CancelVGHBDayVXH5A(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h5_a"
    cols = ("b_auc_vx_h5_a", "b_open_vx_h5_a", "b_mid_vx_h5_a", "b_close_vx_h5_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h5_a", "b_open_vx_h5_a", "b_mid_vx_h5_a", "b_close_vx_h5_a",)),)

class L2CancelVGHBDayVXH6C(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h6_c"
    cols = ("b_auc_vx_h6_c", "b_open_vx_h6_c", "b_mid_vx_h6_c", "b_close_vx_h6_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h6_c", "b_open_vx_h6_c", "b_mid_vx_h6_c", "b_close_vx_h6_c",)),)

class L2CancelVGHBDayVXH6A(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h6_a"
    cols = ("b_auc_vx_h6_a", "b_open_vx_h6_a", "b_mid_vx_h6_a", "b_close_vx_h6_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h6_a", "b_open_vx_h6_a", "b_mid_vx_h6_a", "b_close_vx_h6_a",)),)

class L2CancelVGHBDayVXH7C(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h7_c"
    cols = ("b_auc_vx_h7_c", "b_open_vx_h7_c", "b_mid_vx_h7_c", "b_close_vx_h7_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h7_c", "b_open_vx_h7_c", "b_mid_vx_h7_c", "b_close_vx_h7_c",)),)

class L2CancelVGHBDayVXH7A(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_h7_a"
    cols = ("b_auc_vx_h7_a", "b_open_vx_h7_a", "b_mid_vx_h7_a", "b_close_vx_h7_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h7_a", "b_open_vx_h7_a", "b_mid_vx_h7_a", "b_close_vx_h7_a",)),)

class L2CancelVGHBDayVXHALLC(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_hall_c"
    cols = ("b_auc_vx_h0_c", "b_auc_vx_h1_c", "b_auc_vx_h2_c", "b_auc_vx_h3_c", "b_auc_vx_h4_c", "b_auc_vx_h5_c", "b_auc_vx_h6_c", "b_auc_vx_h7_c", "b_auc_vx_h8_c", "b_open_vx_h0_c", "b_open_vx_h1_c", "b_open_vx_h2_c", "b_open_vx_h3_c", "b_open_vx_h4_c", "b_open_vx_h5_c", "b_open_vx_h6_c", "b_open_vx_h7_c", "b_open_vx_h8_c", "b_mid_vx_h0_c", "b_mid_vx_h1_c", "b_mid_vx_h2_c", "b_mid_vx_h3_c", "b_mid_vx_h4_c", "b_mid_vx_h5_c", "b_mid_vx_h6_c", "b_mid_vx_h7_c", "b_mid_vx_h8_c", "b_close_vx_h0_c", "b_close_vx_h1_c", "b_close_vx_h2_c", "b_close_vx_h3_c", "b_close_vx_h4_c", "b_close_vx_h5_c", "b_close_vx_h6_c", "b_close_vx_h7_c", "b_close_vx_h8_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h0_c", "b_auc_vx_h1_c", "b_auc_vx_h2_c", "b_auc_vx_h3_c", "b_auc_vx_h4_c", "b_auc_vx_h5_c", "b_auc_vx_h6_c", "b_auc_vx_h7_c", "b_auc_vx_h8_c", "b_open_vx_h0_c", "b_open_vx_h1_c", "b_open_vx_h2_c", "b_open_vx_h3_c", "b_open_vx_h4_c", "b_open_vx_h5_c", "b_open_vx_h6_c", "b_open_vx_h7_c", "b_open_vx_h8_c", "b_mid_vx_h0_c", "b_mid_vx_h1_c", "b_mid_vx_h2_c", "b_mid_vx_h3_c", "b_mid_vx_h4_c", "b_mid_vx_h5_c", "b_mid_vx_h6_c", "b_mid_vx_h7_c", "b_mid_vx_h8_c", "b_close_vx_h0_c", "b_close_vx_h1_c", "b_close_vx_h2_c", "b_close_vx_h3_c", "b_close_vx_h4_c", "b_close_vx_h5_c", "b_close_vx_h6_c", "b_close_vx_h7_c", "b_close_vx_h8_c",)),)

class L2CancelVGHBDayVXHALLA(_Base):
    """全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_day_vx_hall_a"
    cols = ("b_auc_vx_h0_a", "b_auc_vx_h1_a", "b_auc_vx_h2_a", "b_auc_vx_h3_a", "b_auc_vx_h4_a", "b_auc_vx_h5_a", "b_auc_vx_h6_a", "b_auc_vx_h7_a", "b_auc_vx_h8_a", "b_open_vx_h0_a", "b_open_vx_h1_a", "b_open_vx_h2_a", "b_open_vx_h3_a", "b_open_vx_h4_a", "b_open_vx_h5_a", "b_open_vx_h6_a", "b_open_vx_h7_a", "b_open_vx_h8_a", "b_mid_vx_h0_a", "b_mid_vx_h1_a", "b_mid_vx_h2_a", "b_mid_vx_h3_a", "b_mid_vx_h4_a", "b_mid_vx_h5_a", "b_mid_vx_h6_a", "b_mid_vx_h7_a", "b_mid_vx_h8_a", "b_close_vx_h0_a", "b_close_vx_h1_a", "b_close_vx_h2_a", "b_close_vx_h3_a", "b_close_vx_h4_a", "b_close_vx_h5_a", "b_close_vx_h6_a", "b_close_vx_h7_a", "b_close_vx_h8_a",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_h0_a", "b_auc_vx_h1_a", "b_auc_vx_h2_a", "b_auc_vx_h3_a", "b_auc_vx_h4_a", "b_auc_vx_h5_a", "b_auc_vx_h6_a", "b_auc_vx_h7_a", "b_auc_vx_h8_a", "b_open_vx_h0_a", "b_open_vx_h1_a", "b_open_vx_h2_a", "b_open_vx_h3_a", "b_open_vx_h4_a", "b_open_vx_h5_a", "b_open_vx_h6_a", "b_open_vx_h7_a", "b_open_vx_h8_a", "b_mid_vx_h0_a", "b_mid_vx_h1_a", "b_mid_vx_h2_a", "b_mid_vx_h3_a", "b_mid_vx_h4_a", "b_mid_vx_h5_a", "b_mid_vx_h6_a", "b_mid_vx_h7_a", "b_mid_vx_h8_a", "b_close_vx_h0_a", "b_close_vx_h1_a", "b_close_vx_h2_a", "b_close_vx_h3_a", "b_close_vx_h4_a", "b_close_vx_h5_a", "b_close_vx_h6_a", "b_close_vx_h7_a", "b_close_vx_h8_a",)),)

class L2CancelVGHBOpenVSH0C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h0_c"
    cols = ("b_open_tiny_h0_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h0_c",)),)

class L2CancelVGHBOpenVSH0A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h0_a"
    cols = ("b_open_tiny_h0_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h0_a",)),)

class L2CancelVGHBOpenVSH1C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h1_c"
    cols = ("b_open_tiny_h1_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h1_c",)),)

class L2CancelVGHBOpenVSH1A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h1_a"
    cols = ("b_open_tiny_h1_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h1_a",)),)

class L2CancelVGHBOpenVSH2C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h2_c"
    cols = ("b_open_tiny_h2_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h2_c",)),)

class L2CancelVGHBOpenVSH2A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h2_a"
    cols = ("b_open_tiny_h2_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h2_a",)),)

class L2CancelVGHBOpenVSH3C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h3_c"
    cols = ("b_open_tiny_h3_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h3_c",)),)

class L2CancelVGHBOpenVSH3A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h3_a"
    cols = ("b_open_tiny_h3_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h3_a",)),)

class L2CancelVGHBOpenVSH4C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h4_c"
    cols = ("b_open_tiny_h4_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h4_c",)),)

class L2CancelVGHBOpenVSH4A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h4_a"
    cols = ("b_open_tiny_h4_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h4_a",)),)

class L2CancelVGHBOpenVSH5C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h5_c"
    cols = ("b_open_tiny_h5_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h5_c",)),)

class L2CancelVGHBOpenVSH5A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h5_a"
    cols = ("b_open_tiny_h5_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h5_a",)),)

class L2CancelVGHBOpenVSH6C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h6_c"
    cols = ("b_open_tiny_h6_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h6_c",)),)

class L2CancelVGHBOpenVSH6A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h6_a"
    cols = ("b_open_tiny_h6_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h6_a",)),)

class L2CancelVGHBOpenVSH7C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h7_c"
    cols = ("b_open_tiny_h7_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h7_c",)),)

class L2CancelVGHBOpenVSH7A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_h7_a"
    cols = ("b_open_tiny_h7_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h7_a",)),)

class L2CancelVGHBOpenVSHALLC(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_hall_c"
    cols = ("b_open_tiny_h0_c", "b_open_tiny_h1_c", "b_open_tiny_h2_c", "b_open_tiny_h3_c", "b_open_tiny_h4_c", "b_open_tiny_h5_c", "b_open_tiny_h6_c", "b_open_tiny_h7_c", "b_open_tiny_h8_c",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h0_c", "b_open_tiny_h1_c", "b_open_tiny_h2_c", "b_open_tiny_h3_c", "b_open_tiny_h4_c", "b_open_tiny_h5_c", "b_open_tiny_h6_c", "b_open_tiny_h7_c", "b_open_tiny_h8_c",)),)

class L2CancelVGHBOpenVSHALLA(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vs_hall_a"
    cols = ("b_open_tiny_h0_a", "b_open_tiny_h1_a", "b_open_tiny_h2_a", "b_open_tiny_h3_a", "b_open_tiny_h4_a", "b_open_tiny_h5_a", "b_open_tiny_h6_a", "b_open_tiny_h7_a", "b_open_tiny_h8_a",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 小单 ≤4 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_tiny_h0_a", "b_open_tiny_h1_a", "b_open_tiny_h2_a", "b_open_tiny_h3_a", "b_open_tiny_h4_a", "b_open_tiny_h5_a", "b_open_tiny_h6_a", "b_open_tiny_h7_a", "b_open_tiny_h8_a",)),)

class L2CancelVGHBOpenVXH0C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h0_c"
    cols = ("b_open_vx_h0_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h0_c",)),)

class L2CancelVGHBOpenVXH0A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h0_a"
    cols = ("b_open_vx_h0_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h0_a",)),)

class L2CancelVGHBOpenVXH1C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h1_c"
    cols = ("b_open_vx_h1_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h1_c",)),)

class L2CancelVGHBOpenVXH1A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h1_a"
    cols = ("b_open_vx_h1_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h1_a",)),)

class L2CancelVGHBOpenVXH2C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h2_c"
    cols = ("b_open_vx_h2_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h2_c",)),)

class L2CancelVGHBOpenVXH2A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h2_a"
    cols = ("b_open_vx_h2_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h2_a",)),)

class L2CancelVGHBOpenVXH3C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h3_c"
    cols = ("b_open_vx_h3_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h3_c",)),)

class L2CancelVGHBOpenVXH3A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h3_a"
    cols = ("b_open_vx_h3_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h3_a",)),)

class L2CancelVGHBOpenVXH4C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h4_c"
    cols = ("b_open_vx_h4_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h4_c",)),)

class L2CancelVGHBOpenVXH4A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h4_a"
    cols = ("b_open_vx_h4_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h4_a",)),)

class L2CancelVGHBOpenVXH5C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h5_c"
    cols = ("b_open_vx_h5_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h5_c",)),)

class L2CancelVGHBOpenVXH5A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h5_a"
    cols = ("b_open_vx_h5_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h5_a",)),)

class L2CancelVGHBOpenVXH6C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h6_c"
    cols = ("b_open_vx_h6_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h6_c",)),)

class L2CancelVGHBOpenVXH6A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h6_a"
    cols = ("b_open_vx_h6_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h6_a",)),)

class L2CancelVGHBOpenVXH7C(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h7_c"
    cols = ("b_open_vx_h7_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h7_c",)),)

class L2CancelVGHBOpenVXH7A(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_h7_a"
    cols = ("b_open_vx_h7_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h7_a",)),)

class L2CancelVGHBOpenVXHALLC(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_hall_c"
    cols = ("b_open_vx_h0_c", "b_open_vx_h1_c", "b_open_vx_h2_c", "b_open_vx_h3_c", "b_open_vx_h4_c", "b_open_vx_h5_c", "b_open_vx_h6_c", "b_open_vx_h7_c", "b_open_vx_h8_c",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h0_c", "b_open_vx_h1_c", "b_open_vx_h2_c", "b_open_vx_h3_c", "b_open_vx_h4_c", "b_open_vx_h5_c", "b_open_vx_h6_c", "b_open_vx_h7_c", "b_open_vx_h8_c",)),)

class L2CancelVGHBOpenVXHALLA(_Base):
    """开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_b_open_vx_hall_a"
    cols = ("b_open_vx_h0_a", "b_open_vx_h1_a", "b_open_vx_h2_a", "b_open_vx_h3_a", "b_open_vx_h4_a", "b_open_vx_h5_a", "b_open_vx_h6_a", "b_open_vx_h7_a", "b_open_vx_h8_a",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 大单 >100 万 买单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_open_vx_h0_a", "b_open_vx_h1_a", "b_open_vx_h2_a", "b_open_vx_h3_a", "b_open_vx_h4_a", "b_open_vx_h5_a", "b_open_vx_h6_a", "b_open_vx_h7_a", "b_open_vx_h8_a",)),)

class L2CancelVGHSDayVSH0C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h0_c"
    cols = ("s_auc_tiny_h0_c", "s_open_tiny_h0_c", "s_mid_tiny_h0_c", "s_close_tiny_h0_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h0_c", "s_open_tiny_h0_c", "s_mid_tiny_h0_c", "s_close_tiny_h0_c",)),)

class L2CancelVGHSDayVSH0A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h0_a"
    cols = ("s_auc_tiny_h0_a", "s_open_tiny_h0_a", "s_mid_tiny_h0_a", "s_close_tiny_h0_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h0_a", "s_open_tiny_h0_a", "s_mid_tiny_h0_a", "s_close_tiny_h0_a",)),)

class L2CancelVGHSDayVSH1C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h1_c"
    cols = ("s_auc_tiny_h1_c", "s_open_tiny_h1_c", "s_mid_tiny_h1_c", "s_close_tiny_h1_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h1_c", "s_open_tiny_h1_c", "s_mid_tiny_h1_c", "s_close_tiny_h1_c",)),)

class L2CancelVGHSDayVSH1A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h1_a"
    cols = ("s_auc_tiny_h1_a", "s_open_tiny_h1_a", "s_mid_tiny_h1_a", "s_close_tiny_h1_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h1_a", "s_open_tiny_h1_a", "s_mid_tiny_h1_a", "s_close_tiny_h1_a",)),)

class L2CancelVGHSDayVSH2C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h2_c"
    cols = ("s_auc_tiny_h2_c", "s_open_tiny_h2_c", "s_mid_tiny_h2_c", "s_close_tiny_h2_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h2_c", "s_open_tiny_h2_c", "s_mid_tiny_h2_c", "s_close_tiny_h2_c",)),)

class L2CancelVGHSDayVSH2A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h2_a"
    cols = ("s_auc_tiny_h2_a", "s_open_tiny_h2_a", "s_mid_tiny_h2_a", "s_close_tiny_h2_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h2_a", "s_open_tiny_h2_a", "s_mid_tiny_h2_a", "s_close_tiny_h2_a",)),)

class L2CancelVGHSDayVSH3C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h3_c"
    cols = ("s_auc_tiny_h3_c", "s_open_tiny_h3_c", "s_mid_tiny_h3_c", "s_close_tiny_h3_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h3_c", "s_open_tiny_h3_c", "s_mid_tiny_h3_c", "s_close_tiny_h3_c",)),)

class L2CancelVGHSDayVSH3A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h3_a"
    cols = ("s_auc_tiny_h3_a", "s_open_tiny_h3_a", "s_mid_tiny_h3_a", "s_close_tiny_h3_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h3_a", "s_open_tiny_h3_a", "s_mid_tiny_h3_a", "s_close_tiny_h3_a",)),)

class L2CancelVGHSDayVSH4C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h4_c"
    cols = ("s_auc_tiny_h4_c", "s_open_tiny_h4_c", "s_mid_tiny_h4_c", "s_close_tiny_h4_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h4_c", "s_open_tiny_h4_c", "s_mid_tiny_h4_c", "s_close_tiny_h4_c",)),)

class L2CancelVGHSDayVSH4A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h4_a"
    cols = ("s_auc_tiny_h4_a", "s_open_tiny_h4_a", "s_mid_tiny_h4_a", "s_close_tiny_h4_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h4_a", "s_open_tiny_h4_a", "s_mid_tiny_h4_a", "s_close_tiny_h4_a",)),)

class L2CancelVGHSDayVSH5C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h5_c"
    cols = ("s_auc_tiny_h5_c", "s_open_tiny_h5_c", "s_mid_tiny_h5_c", "s_close_tiny_h5_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h5_c", "s_open_tiny_h5_c", "s_mid_tiny_h5_c", "s_close_tiny_h5_c",)),)

class L2CancelVGHSDayVSH5A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h5_a"
    cols = ("s_auc_tiny_h5_a", "s_open_tiny_h5_a", "s_mid_tiny_h5_a", "s_close_tiny_h5_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h5_a", "s_open_tiny_h5_a", "s_mid_tiny_h5_a", "s_close_tiny_h5_a",)),)

class L2CancelVGHSDayVSH6C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h6_c"
    cols = ("s_auc_tiny_h6_c", "s_open_tiny_h6_c", "s_mid_tiny_h6_c", "s_close_tiny_h6_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h6_c", "s_open_tiny_h6_c", "s_mid_tiny_h6_c", "s_close_tiny_h6_c",)),)

class L2CancelVGHSDayVSH6A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h6_a"
    cols = ("s_auc_tiny_h6_a", "s_open_tiny_h6_a", "s_mid_tiny_h6_a", "s_close_tiny_h6_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h6_a", "s_open_tiny_h6_a", "s_mid_tiny_h6_a", "s_close_tiny_h6_a",)),)

class L2CancelVGHSDayVSH7C(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h7_c"
    cols = ("s_auc_tiny_h7_c", "s_open_tiny_h7_c", "s_mid_tiny_h7_c", "s_close_tiny_h7_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h7_c", "s_open_tiny_h7_c", "s_mid_tiny_h7_c", "s_close_tiny_h7_c",)),)

class L2CancelVGHSDayVSH7A(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_h7_a"
    cols = ("s_auc_tiny_h7_a", "s_open_tiny_h7_a", "s_mid_tiny_h7_a", "s_close_tiny_h7_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h7_a", "s_open_tiny_h7_a", "s_mid_tiny_h7_a", "s_close_tiny_h7_a",)),)

class L2CancelVGHSDayVSHALLC(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_hall_c"
    cols = ("s_auc_tiny_h0_c", "s_auc_tiny_h1_c", "s_auc_tiny_h2_c", "s_auc_tiny_h3_c", "s_auc_tiny_h4_c", "s_auc_tiny_h5_c", "s_auc_tiny_h6_c", "s_auc_tiny_h7_c", "s_auc_tiny_h8_c", "s_open_tiny_h0_c", "s_open_tiny_h1_c", "s_open_tiny_h2_c", "s_open_tiny_h3_c", "s_open_tiny_h4_c", "s_open_tiny_h5_c", "s_open_tiny_h6_c", "s_open_tiny_h7_c", "s_open_tiny_h8_c", "s_mid_tiny_h0_c", "s_mid_tiny_h1_c", "s_mid_tiny_h2_c", "s_mid_tiny_h3_c", "s_mid_tiny_h4_c", "s_mid_tiny_h5_c", "s_mid_tiny_h6_c", "s_mid_tiny_h7_c", "s_mid_tiny_h8_c", "s_close_tiny_h0_c", "s_close_tiny_h1_c", "s_close_tiny_h2_c", "s_close_tiny_h3_c", "s_close_tiny_h4_c", "s_close_tiny_h5_c", "s_close_tiny_h6_c", "s_close_tiny_h7_c", "s_close_tiny_h8_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h0_c", "s_auc_tiny_h1_c", "s_auc_tiny_h2_c", "s_auc_tiny_h3_c", "s_auc_tiny_h4_c", "s_auc_tiny_h5_c", "s_auc_tiny_h6_c", "s_auc_tiny_h7_c", "s_auc_tiny_h8_c", "s_open_tiny_h0_c", "s_open_tiny_h1_c", "s_open_tiny_h2_c", "s_open_tiny_h3_c", "s_open_tiny_h4_c", "s_open_tiny_h5_c", "s_open_tiny_h6_c", "s_open_tiny_h7_c", "s_open_tiny_h8_c", "s_mid_tiny_h0_c", "s_mid_tiny_h1_c", "s_mid_tiny_h2_c", "s_mid_tiny_h3_c", "s_mid_tiny_h4_c", "s_mid_tiny_h5_c", "s_mid_tiny_h6_c", "s_mid_tiny_h7_c", "s_mid_tiny_h8_c", "s_close_tiny_h0_c", "s_close_tiny_h1_c", "s_close_tiny_h2_c", "s_close_tiny_h3_c", "s_close_tiny_h4_c", "s_close_tiny_h5_c", "s_close_tiny_h6_c", "s_close_tiny_h7_c", "s_close_tiny_h8_c",)),)

class L2CancelVGHSDayVSHALLA(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vs_hall_a"
    cols = ("s_auc_tiny_h0_a", "s_auc_tiny_h1_a", "s_auc_tiny_h2_a", "s_auc_tiny_h3_a", "s_auc_tiny_h4_a", "s_auc_tiny_h5_a", "s_auc_tiny_h6_a", "s_auc_tiny_h7_a", "s_auc_tiny_h8_a", "s_open_tiny_h0_a", "s_open_tiny_h1_a", "s_open_tiny_h2_a", "s_open_tiny_h3_a", "s_open_tiny_h4_a", "s_open_tiny_h5_a", "s_open_tiny_h6_a", "s_open_tiny_h7_a", "s_open_tiny_h8_a", "s_mid_tiny_h0_a", "s_mid_tiny_h1_a", "s_mid_tiny_h2_a", "s_mid_tiny_h3_a", "s_mid_tiny_h4_a", "s_mid_tiny_h5_a", "s_mid_tiny_h6_a", "s_mid_tiny_h7_a", "s_mid_tiny_h8_a", "s_close_tiny_h0_a", "s_close_tiny_h1_a", "s_close_tiny_h2_a", "s_close_tiny_h3_a", "s_close_tiny_h4_a", "s_close_tiny_h5_a", "s_close_tiny_h6_a", "s_close_tiny_h7_a", "s_close_tiny_h8_a",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_h0_a", "s_auc_tiny_h1_a", "s_auc_tiny_h2_a", "s_auc_tiny_h3_a", "s_auc_tiny_h4_a", "s_auc_tiny_h5_a", "s_auc_tiny_h6_a", "s_auc_tiny_h7_a", "s_auc_tiny_h8_a", "s_open_tiny_h0_a", "s_open_tiny_h1_a", "s_open_tiny_h2_a", "s_open_tiny_h3_a", "s_open_tiny_h4_a", "s_open_tiny_h5_a", "s_open_tiny_h6_a", "s_open_tiny_h7_a", "s_open_tiny_h8_a", "s_mid_tiny_h0_a", "s_mid_tiny_h1_a", "s_mid_tiny_h2_a", "s_mid_tiny_h3_a", "s_mid_tiny_h4_a", "s_mid_tiny_h5_a", "s_mid_tiny_h6_a", "s_mid_tiny_h7_a", "s_mid_tiny_h8_a", "s_close_tiny_h0_a", "s_close_tiny_h1_a", "s_close_tiny_h2_a", "s_close_tiny_h3_a", "s_close_tiny_h4_a", "s_close_tiny_h5_a", "s_close_tiny_h6_a", "s_close_tiny_h7_a", "s_close_tiny_h8_a",)),)

class L2CancelVGHSDayVXH0C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h0_c"
    cols = ("s_auc_vx_h0_c", "s_open_vx_h0_c", "s_mid_vx_h0_c", "s_close_vx_h0_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h0_c", "s_open_vx_h0_c", "s_mid_vx_h0_c", "s_close_vx_h0_c",)),)

class L2CancelVGHSDayVXH0A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h0_a"
    cols = ("s_auc_vx_h0_a", "s_open_vx_h0_a", "s_mid_vx_h0_a", "s_close_vx_h0_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h0_a", "s_open_vx_h0_a", "s_mid_vx_h0_a", "s_close_vx_h0_a",)),)

class L2CancelVGHSDayVXH1C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h1_c"
    cols = ("s_auc_vx_h1_c", "s_open_vx_h1_c", "s_mid_vx_h1_c", "s_close_vx_h1_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h1_c", "s_open_vx_h1_c", "s_mid_vx_h1_c", "s_close_vx_h1_c",)),)

class L2CancelVGHSDayVXH1A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h1_a"
    cols = ("s_auc_vx_h1_a", "s_open_vx_h1_a", "s_mid_vx_h1_a", "s_close_vx_h1_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h1_a", "s_open_vx_h1_a", "s_mid_vx_h1_a", "s_close_vx_h1_a",)),)

class L2CancelVGHSDayVXH2C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h2_c"
    cols = ("s_auc_vx_h2_c", "s_open_vx_h2_c", "s_mid_vx_h2_c", "s_close_vx_h2_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h2_c", "s_open_vx_h2_c", "s_mid_vx_h2_c", "s_close_vx_h2_c",)),)

class L2CancelVGHSDayVXH2A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h2_a"
    cols = ("s_auc_vx_h2_a", "s_open_vx_h2_a", "s_mid_vx_h2_a", "s_close_vx_h2_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h2_a", "s_open_vx_h2_a", "s_mid_vx_h2_a", "s_close_vx_h2_a",)),)

class L2CancelVGHSDayVXH3C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h3_c"
    cols = ("s_auc_vx_h3_c", "s_open_vx_h3_c", "s_mid_vx_h3_c", "s_close_vx_h3_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h3_c", "s_open_vx_h3_c", "s_mid_vx_h3_c", "s_close_vx_h3_c",)),)

class L2CancelVGHSDayVXH3A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h3_a"
    cols = ("s_auc_vx_h3_a", "s_open_vx_h3_a", "s_mid_vx_h3_a", "s_close_vx_h3_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h3_a", "s_open_vx_h3_a", "s_mid_vx_h3_a", "s_close_vx_h3_a",)),)

class L2CancelVGHSDayVXH4C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h4_c"
    cols = ("s_auc_vx_h4_c", "s_open_vx_h4_c", "s_mid_vx_h4_c", "s_close_vx_h4_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h4_c", "s_open_vx_h4_c", "s_mid_vx_h4_c", "s_close_vx_h4_c",)),)

class L2CancelVGHSDayVXH4A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h4_a"
    cols = ("s_auc_vx_h4_a", "s_open_vx_h4_a", "s_mid_vx_h4_a", "s_close_vx_h4_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h4_a", "s_open_vx_h4_a", "s_mid_vx_h4_a", "s_close_vx_h4_a",)),)

class L2CancelVGHSDayVXH5C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h5_c"
    cols = ("s_auc_vx_h5_c", "s_open_vx_h5_c", "s_mid_vx_h5_c", "s_close_vx_h5_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h5_c", "s_open_vx_h5_c", "s_mid_vx_h5_c", "s_close_vx_h5_c",)),)

class L2CancelVGHSDayVXH5A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h5_a"
    cols = ("s_auc_vx_h5_a", "s_open_vx_h5_a", "s_mid_vx_h5_a", "s_close_vx_h5_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h5_a", "s_open_vx_h5_a", "s_mid_vx_h5_a", "s_close_vx_h5_a",)),)

class L2CancelVGHSDayVXH6C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h6_c"
    cols = ("s_auc_vx_h6_c", "s_open_vx_h6_c", "s_mid_vx_h6_c", "s_close_vx_h6_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h6_c", "s_open_vx_h6_c", "s_mid_vx_h6_c", "s_close_vx_h6_c",)),)

class L2CancelVGHSDayVXH6A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h6_a"
    cols = ("s_auc_vx_h6_a", "s_open_vx_h6_a", "s_mid_vx_h6_a", "s_close_vx_h6_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h6_a", "s_open_vx_h6_a", "s_mid_vx_h6_a", "s_close_vx_h6_a",)),)

class L2CancelVGHSDayVXH7C(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h7_c"
    cols = ("s_auc_vx_h7_c", "s_open_vx_h7_c", "s_mid_vx_h7_c", "s_close_vx_h7_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h7_c", "s_open_vx_h7_c", "s_mid_vx_h7_c", "s_close_vx_h7_c",)),)

class L2CancelVGHSDayVXH7A(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_h7_a"
    cols = ("s_auc_vx_h7_a", "s_open_vx_h7_a", "s_mid_vx_h7_a", "s_close_vx_h7_a",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h7_a", "s_open_vx_h7_a", "s_mid_vx_h7_a", "s_close_vx_h7_a",)),)

class L2CancelVGHSDayVXHALLC(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_hall_c"
    cols = ("s_auc_vx_h0_c", "s_auc_vx_h1_c", "s_auc_vx_h2_c", "s_auc_vx_h3_c", "s_auc_vx_h4_c", "s_auc_vx_h5_c", "s_auc_vx_h6_c", "s_auc_vx_h7_c", "s_auc_vx_h8_c", "s_open_vx_h0_c", "s_open_vx_h1_c", "s_open_vx_h2_c", "s_open_vx_h3_c", "s_open_vx_h4_c", "s_open_vx_h5_c", "s_open_vx_h6_c", "s_open_vx_h7_c", "s_open_vx_h8_c", "s_mid_vx_h0_c", "s_mid_vx_h1_c", "s_mid_vx_h2_c", "s_mid_vx_h3_c", "s_mid_vx_h4_c", "s_mid_vx_h5_c", "s_mid_vx_h6_c", "s_mid_vx_h7_c", "s_mid_vx_h8_c", "s_close_vx_h0_c", "s_close_vx_h1_c", "s_close_vx_h2_c", "s_close_vx_h3_c", "s_close_vx_h4_c", "s_close_vx_h5_c", "s_close_vx_h6_c", "s_close_vx_h7_c", "s_close_vx_h8_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h0_c", "s_auc_vx_h1_c", "s_auc_vx_h2_c", "s_auc_vx_h3_c", "s_auc_vx_h4_c", "s_auc_vx_h5_c", "s_auc_vx_h6_c", "s_auc_vx_h7_c", "s_auc_vx_h8_c", "s_open_vx_h0_c", "s_open_vx_h1_c", "s_open_vx_h2_c", "s_open_vx_h3_c", "s_open_vx_h4_c", "s_open_vx_h5_c", "s_open_vx_h6_c", "s_open_vx_h7_c", "s_open_vx_h8_c", "s_mid_vx_h0_c", "s_mid_vx_h1_c", "s_mid_vx_h2_c", "s_mid_vx_h3_c", "s_mid_vx_h4_c", "s_mid_vx_h5_c", "s_mid_vx_h6_c", "s_mid_vx_h7_c", "s_mid_vx_h8_c", "s_close_vx_h0_c", "s_close_vx_h1_c", "s_close_vx_h2_c", "s_close_vx_h3_c", "s_close_vx_h4_c", "s_close_vx_h5_c", "s_close_vx_h6_c", "s_close_vx_h7_c", "s_close_vx_h8_c",)),)

class L2CancelVGHSDayVXHALLA(_Base):
    """全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_day_vx_hall_a"
    cols = ("s_auc_vx_h0_a", "s_auc_vx_h1_a", "s_auc_vx_h2_a", "s_auc_vx_h3_a", "s_auc_vx_h4_a", "s_auc_vx_h5_a", "s_auc_vx_h6_a", "s_auc_vx_h7_a", "s_auc_vx_h8_a", "s_open_vx_h0_a", "s_open_vx_h1_a", "s_open_vx_h2_a", "s_open_vx_h3_a", "s_open_vx_h4_a", "s_open_vx_h5_a", "s_open_vx_h6_a", "s_open_vx_h7_a", "s_open_vx_h8_a", "s_mid_vx_h0_a", "s_mid_vx_h1_a", "s_mid_vx_h2_a", "s_mid_vx_h3_a", "s_mid_vx_h4_a", "s_mid_vx_h5_a", "s_mid_vx_h6_a", "s_mid_vx_h7_a", "s_mid_vx_h8_a", "s_close_vx_h0_a", "s_close_vx_h1_a", "s_close_vx_h2_a", "s_close_vx_h3_a", "s_close_vx_h4_a", "s_close_vx_h5_a", "s_close_vx_h6_a", "s_close_vx_h7_a", "s_close_vx_h8_a",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_h0_a", "s_auc_vx_h1_a", "s_auc_vx_h2_a", "s_auc_vx_h3_a", "s_auc_vx_h4_a", "s_auc_vx_h5_a", "s_auc_vx_h6_a", "s_auc_vx_h7_a", "s_auc_vx_h8_a", "s_open_vx_h0_a", "s_open_vx_h1_a", "s_open_vx_h2_a", "s_open_vx_h3_a", "s_open_vx_h4_a", "s_open_vx_h5_a", "s_open_vx_h6_a", "s_open_vx_h7_a", "s_open_vx_h8_a", "s_mid_vx_h0_a", "s_mid_vx_h1_a", "s_mid_vx_h2_a", "s_mid_vx_h3_a", "s_mid_vx_h4_a", "s_mid_vx_h5_a", "s_mid_vx_h6_a", "s_mid_vx_h7_a", "s_mid_vx_h8_a", "s_close_vx_h0_a", "s_close_vx_h1_a", "s_close_vx_h2_a", "s_close_vx_h3_a", "s_close_vx_h4_a", "s_close_vx_h5_a", "s_close_vx_h6_a", "s_close_vx_h7_a", "s_close_vx_h8_a",)),)

class L2CancelVGHSOpenVSH0C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h0_c"
    cols = ("s_open_tiny_h0_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h0_c",)),)

class L2CancelVGHSOpenVSH0A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h0_a"
    cols = ("s_open_tiny_h0_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h0_a",)),)

class L2CancelVGHSOpenVSH1C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h1_c"
    cols = ("s_open_tiny_h1_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h1_c",)),)

class L2CancelVGHSOpenVSH1A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h1_a"
    cols = ("s_open_tiny_h1_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h1_a",)),)

class L2CancelVGHSOpenVSH2C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h2_c"
    cols = ("s_open_tiny_h2_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h2_c",)),)

class L2CancelVGHSOpenVSH2A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h2_a"
    cols = ("s_open_tiny_h2_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h2_a",)),)

class L2CancelVGHSOpenVSH3C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h3_c"
    cols = ("s_open_tiny_h3_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h3_c",)),)

class L2CancelVGHSOpenVSH3A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h3_a"
    cols = ("s_open_tiny_h3_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h3_a",)),)

class L2CancelVGHSOpenVSH4C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h4_c"
    cols = ("s_open_tiny_h4_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h4_c",)),)

class L2CancelVGHSOpenVSH4A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h4_a"
    cols = ("s_open_tiny_h4_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h4_a",)),)

class L2CancelVGHSOpenVSH5C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h5_c"
    cols = ("s_open_tiny_h5_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h5_c",)),)

class L2CancelVGHSOpenVSH5A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h5_a"
    cols = ("s_open_tiny_h5_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h5_a",)),)

class L2CancelVGHSOpenVSH6C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h6_c"
    cols = ("s_open_tiny_h6_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h6_c",)),)

class L2CancelVGHSOpenVSH6A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h6_a"
    cols = ("s_open_tiny_h6_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h6_a",)),)

class L2CancelVGHSOpenVSH7C(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h7_c"
    cols = ("s_open_tiny_h7_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h7_c",)),)

class L2CancelVGHSOpenVSH7A(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_h7_a"
    cols = ("s_open_tiny_h7_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h7_a",)),)

class L2CancelVGHSOpenVSHALLC(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_hall_c"
    cols = ("s_open_tiny_h0_c", "s_open_tiny_h1_c", "s_open_tiny_h2_c", "s_open_tiny_h3_c", "s_open_tiny_h4_c", "s_open_tiny_h5_c", "s_open_tiny_h6_c", "s_open_tiny_h7_c", "s_open_tiny_h8_c",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h0_c", "s_open_tiny_h1_c", "s_open_tiny_h2_c", "s_open_tiny_h3_c", "s_open_tiny_h4_c", "s_open_tiny_h5_c", "s_open_tiny_h6_c", "s_open_tiny_h7_c", "s_open_tiny_h8_c",)),)

class L2CancelVGHSOpenVSHALLA(_Base):
    """开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vs_hall_a"
    cols = ("s_open_tiny_h0_a", "s_open_tiny_h1_a", "s_open_tiny_h2_a", "s_open_tiny_h3_a", "s_open_tiny_h4_a", "s_open_tiny_h5_a", "s_open_tiny_h6_a", "s_open_tiny_h7_a", "s_open_tiny_h8_a",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 小单 ≤4 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_tiny_h0_a", "s_open_tiny_h1_a", "s_open_tiny_h2_a", "s_open_tiny_h3_a", "s_open_tiny_h4_a", "s_open_tiny_h5_a", "s_open_tiny_h6_a", "s_open_tiny_h7_a", "s_open_tiny_h8_a",)),)

class L2CancelVGHSOpenVXH0C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h0_c"
    cols = ("s_open_vx_h0_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h0_c",)),)

class L2CancelVGHSOpenVXH0A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h0_a"
    cols = ("s_open_vx_h0_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的VWAP ±0.1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h0_a",)),)

class L2CancelVGHSOpenVXH1C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h1_c"
    cols = ("s_open_vx_h1_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h1_c",)),)

class L2CancelVGHSOpenVXH1A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h1_a"
    cols = ("s_open_vx_h1_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.1–0.3% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h1_a",)),)

class L2CancelVGHSOpenVXH2C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h2_c"
    cols = ("s_open_vx_h2_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h2_c",)),)

class L2CancelVGHSOpenVXH2A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h2_a"
    cols = ("s_open_vx_h2_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.3–0.5% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h2_a",)),)

class L2CancelVGHSOpenVXH3C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h3_c"
    cols = ("s_open_vx_h3_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h3_c",)),)

class L2CancelVGHSOpenVXH3A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h3_a"
    cols = ("s_open_vx_h3_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 0.5–1% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h3_a",)),)

class L2CancelVGHSOpenVXH4C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h4_c"
    cols = ("s_open_vx_h4_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h4_c",)),)

class L2CancelVGHSOpenVXH4A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 1–2% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h4_a"
    cols = ("s_open_vx_h4_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 1–2% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h4_a",)),)

class L2CancelVGHSOpenVXH5C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h5_c"
    cols = ("s_open_vx_h5_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 2–4% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h5_c",)),)

class L2CancelVGHSOpenVXH5A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 2–4% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h5_a"
    cols = ("s_open_vx_h5_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 2–4% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h5_a",)),)

class L2CancelVGHSOpenVXH6C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h6_c"
    cols = ("s_open_vx_h6_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 4–8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h6_c",)),)

class L2CancelVGHSOpenVXH6A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 4–8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h6_a"
    cols = ("s_open_vx_h6_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 4–8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h6_a",)),)

class L2CancelVGHSOpenVXH7C(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 >8% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h7_c"
    cols = ("s_open_vx_h7_c",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 >8% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h7_c",)),)

class L2CancelVGHSOpenVXH7A(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 >8% 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_h7_a"
    cols = ("s_open_vx_h7_a",)
    transform_desc = "网格表 1 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的偏离 >8% 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h7_a",)),)

class L2CancelVGHSOpenVXHALLC(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_hall_c"
    cols = ("s_open_vx_h0_c", "s_open_vx_h1_c", "s_open_vx_h2_c", "s_open_vx_h3_c", "s_open_vx_h4_c", "s_open_vx_h5_c", "s_open_vx_h6_c", "s_open_vx_h7_c", "s_open_vx_h8_c",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h0_c", "s_open_vx_h1_c", "s_open_vx_h2_c", "s_open_vx_h3_c", "s_open_vx_h4_c", "s_open_vx_h5_c", "s_open_vx_h6_c", "s_open_vx_h7_c", "s_open_vx_h8_c",)),)

class L2CancelVGHSOpenVXHALLA(_Base):
    """开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vgh_s_open_vx_hall_a"
    cols = ("s_open_vx_h0_a", "s_open_vx_h1_a", "s_open_vx_h2_a", "s_open_vx_h3_a", "s_open_vx_h4_a", "s_open_vx_h5_a", "s_open_vx_h6_a", "s_open_vx_h7_a", "s_open_vx_h8_a",)
    transform_desc = "网格表 9 列求和: 开盘 09:30–10:00 大单 >100 万 卖单 存活 ≤10 秒的全距离合计 (含无 VWAP) 的委托金额。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_open_vx_h0_a", "s_open_vx_h1_a", "s_open_vx_h2_a", "s_open_vx_h3_a", "s_open_vx_h4_a", "s_open_vx_h5_a", "s_open_vx_h6_a", "s_open_vx_h7_a", "s_open_vx_h8_a",)),)


# ── 第五轮: 存活档 × 距离时点 (vg5, 2026-09-19) ──────────────────────────────
# 只出消费端要用的切面: 时段固定全天 (四时段求和), 指标固定撤单笔数 —— 这一轮是围绕
# 用户挑中的「全天 · 小单 · 占全天撤单比」做受控对照, 只让 口径/时点/平滑 变。
# 距离 9 档中 *all 是全距离合计 (含无 VWAP 档), 作占比分母。

class L2CancelVG5BVSG10(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g10_c"
    cols = ("b_auc_tiny_g10_c", "b_open_tiny_g10_c", "b_mid_tiny_g10_c", "b_close_tiny_g10_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g10_c", "b_open_tiny_g10_c", "b_mid_tiny_g10_c", "b_close_tiny_g10_c",)),)

class L2CancelVG5BVSG11(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g11_c"
    cols = ("b_auc_tiny_g11_c", "b_open_tiny_g11_c", "b_mid_tiny_g11_c", "b_close_tiny_g11_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g11_c", "b_open_tiny_g11_c", "b_mid_tiny_g11_c", "b_close_tiny_g11_c",)),)

class L2CancelVG5BVSG12(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g12_c"
    cols = ("b_auc_tiny_g12_c", "b_open_tiny_g12_c", "b_mid_tiny_g12_c", "b_close_tiny_g12_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g12_c", "b_open_tiny_g12_c", "b_mid_tiny_g12_c", "b_close_tiny_g12_c",)),)

class L2CancelVG5BVSG13(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g13_c"
    cols = ("b_auc_tiny_g13_c", "b_open_tiny_g13_c", "b_mid_tiny_g13_c", "b_close_tiny_g13_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g13_c", "b_open_tiny_g13_c", "b_mid_tiny_g13_c", "b_close_tiny_g13_c",)),)

class L2CancelVG5BVSG14(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g14_c"
    cols = ("b_auc_tiny_g14_c", "b_open_tiny_g14_c", "b_mid_tiny_g14_c", "b_close_tiny_g14_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g14_c", "b_open_tiny_g14_c", "b_mid_tiny_g14_c", "b_close_tiny_g14_c",)),)

class L2CancelVG5BVSG15(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g15_c"
    cols = ("b_auc_tiny_g15_c", "b_open_tiny_g15_c", "b_mid_tiny_g15_c", "b_close_tiny_g15_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g15_c", "b_open_tiny_g15_c", "b_mid_tiny_g15_c", "b_close_tiny_g15_c",)),)

class L2CancelVG5BVSG16(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g16_c"
    cols = ("b_auc_tiny_g16_c", "b_open_tiny_g16_c", "b_mid_tiny_g16_c", "b_close_tiny_g16_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g16_c", "b_open_tiny_g16_c", "b_mid_tiny_g16_c", "b_close_tiny_g16_c",)),)

class L2CancelVG5BVSG17(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g17_c"
    cols = ("b_auc_tiny_g17_c", "b_open_tiny_g17_c", "b_mid_tiny_g17_c", "b_close_tiny_g17_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g17_c", "b_open_tiny_g17_c", "b_mid_tiny_g17_c", "b_close_tiny_g17_c",)),)

class L2CancelVG5BVSG1ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g1all_c"
    cols = ("b_auc_tiny_g10_c", "b_auc_tiny_g11_c", "b_auc_tiny_g12_c", "b_auc_tiny_g13_c", "b_auc_tiny_g14_c", "b_auc_tiny_g15_c", "b_auc_tiny_g16_c", "b_auc_tiny_g17_c", "b_auc_tiny_g18_c", "b_open_tiny_g10_c", "b_open_tiny_g11_c", "b_open_tiny_g12_c", "b_open_tiny_g13_c", "b_open_tiny_g14_c", "b_open_tiny_g15_c", "b_open_tiny_g16_c", "b_open_tiny_g17_c", "b_open_tiny_g18_c", "b_mid_tiny_g10_c", "b_mid_tiny_g11_c", "b_mid_tiny_g12_c", "b_mid_tiny_g13_c", "b_mid_tiny_g14_c", "b_mid_tiny_g15_c", "b_mid_tiny_g16_c", "b_mid_tiny_g17_c", "b_mid_tiny_g18_c", "b_close_tiny_g10_c", "b_close_tiny_g11_c", "b_close_tiny_g12_c", "b_close_tiny_g13_c", "b_close_tiny_g14_c", "b_close_tiny_g15_c", "b_close_tiny_g16_c", "b_close_tiny_g17_c", "b_close_tiny_g18_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g10_c", "b_auc_tiny_g11_c", "b_auc_tiny_g12_c", "b_auc_tiny_g13_c", "b_auc_tiny_g14_c", "b_auc_tiny_g15_c", "b_auc_tiny_g16_c", "b_auc_tiny_g17_c", "b_auc_tiny_g18_c", "b_open_tiny_g10_c", "b_open_tiny_g11_c", "b_open_tiny_g12_c", "b_open_tiny_g13_c", "b_open_tiny_g14_c", "b_open_tiny_g15_c", "b_open_tiny_g16_c", "b_open_tiny_g17_c", "b_open_tiny_g18_c", "b_mid_tiny_g10_c", "b_mid_tiny_g11_c", "b_mid_tiny_g12_c", "b_mid_tiny_g13_c", "b_mid_tiny_g14_c", "b_mid_tiny_g15_c", "b_mid_tiny_g16_c", "b_mid_tiny_g17_c", "b_mid_tiny_g18_c", "b_close_tiny_g10_c", "b_close_tiny_g11_c", "b_close_tiny_g12_c", "b_close_tiny_g13_c", "b_close_tiny_g14_c", "b_close_tiny_g15_c", "b_close_tiny_g16_c", "b_close_tiny_g17_c", "b_close_tiny_g18_c",)),)

class L2CancelVG5BVXG10(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g10_c"
    cols = ("b_auc_vx_g10_c", "b_open_vx_g10_c", "b_mid_vx_g10_c", "b_close_vx_g10_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g10_c", "b_open_vx_g10_c", "b_mid_vx_g10_c", "b_close_vx_g10_c",)),)

class L2CancelVG5BVXG11(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g11_c"
    cols = ("b_auc_vx_g11_c", "b_open_vx_g11_c", "b_mid_vx_g11_c", "b_close_vx_g11_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g11_c", "b_open_vx_g11_c", "b_mid_vx_g11_c", "b_close_vx_g11_c",)),)

class L2CancelVG5BVXG12(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g12_c"
    cols = ("b_auc_vx_g12_c", "b_open_vx_g12_c", "b_mid_vx_g12_c", "b_close_vx_g12_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g12_c", "b_open_vx_g12_c", "b_mid_vx_g12_c", "b_close_vx_g12_c",)),)

class L2CancelVG5BVXG13(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g13_c"
    cols = ("b_auc_vx_g13_c", "b_open_vx_g13_c", "b_mid_vx_g13_c", "b_close_vx_g13_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g13_c", "b_open_vx_g13_c", "b_mid_vx_g13_c", "b_close_vx_g13_c",)),)

class L2CancelVG5BVXG14(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g14_c"
    cols = ("b_auc_vx_g14_c", "b_open_vx_g14_c", "b_mid_vx_g14_c", "b_close_vx_g14_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g14_c", "b_open_vx_g14_c", "b_mid_vx_g14_c", "b_close_vx_g14_c",)),)

class L2CancelVG5BVXG15(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g15_c"
    cols = ("b_auc_vx_g15_c", "b_open_vx_g15_c", "b_mid_vx_g15_c", "b_close_vx_g15_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g15_c", "b_open_vx_g15_c", "b_mid_vx_g15_c", "b_close_vx_g15_c",)),)

class L2CancelVG5BVXG16(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g16_c"
    cols = ("b_auc_vx_g16_c", "b_open_vx_g16_c", "b_mid_vx_g16_c", "b_close_vx_g16_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g16_c", "b_open_vx_g16_c", "b_mid_vx_g16_c", "b_close_vx_g16_c",)),)

class L2CancelVG5BVXG17(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g17_c"
    cols = ("b_auc_vx_g17_c", "b_open_vx_g17_c", "b_mid_vx_g17_c", "b_close_vx_g17_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g17_c", "b_open_vx_g17_c", "b_mid_vx_g17_c", "b_close_vx_g17_c",)),)

class L2CancelVG5BVXG1ALL(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g1all_c"
    cols = ("b_auc_vx_g10_c", "b_auc_vx_g11_c", "b_auc_vx_g12_c", "b_auc_vx_g13_c", "b_auc_vx_g14_c", "b_auc_vx_g15_c", "b_auc_vx_g16_c", "b_auc_vx_g17_c", "b_auc_vx_g18_c", "b_open_vx_g10_c", "b_open_vx_g11_c", "b_open_vx_g12_c", "b_open_vx_g13_c", "b_open_vx_g14_c", "b_open_vx_g15_c", "b_open_vx_g16_c", "b_open_vx_g17_c", "b_open_vx_g18_c", "b_mid_vx_g10_c", "b_mid_vx_g11_c", "b_mid_vx_g12_c", "b_mid_vx_g13_c", "b_mid_vx_g14_c", "b_mid_vx_g15_c", "b_mid_vx_g16_c", "b_mid_vx_g17_c", "b_mid_vx_g18_c", "b_close_vx_g10_c", "b_close_vx_g11_c", "b_close_vx_g12_c", "b_close_vx_g13_c", "b_close_vx_g14_c", "b_close_vx_g15_c", "b_close_vx_g16_c", "b_close_vx_g17_c", "b_close_vx_g18_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g10_c", "b_auc_vx_g11_c", "b_auc_vx_g12_c", "b_auc_vx_g13_c", "b_auc_vx_g14_c", "b_auc_vx_g15_c", "b_auc_vx_g16_c", "b_auc_vx_g17_c", "b_auc_vx_g18_c", "b_open_vx_g10_c", "b_open_vx_g11_c", "b_open_vx_g12_c", "b_open_vx_g13_c", "b_open_vx_g14_c", "b_open_vx_g15_c", "b_open_vx_g16_c", "b_open_vx_g17_c", "b_open_vx_g18_c", "b_mid_vx_g10_c", "b_mid_vx_g11_c", "b_mid_vx_g12_c", "b_mid_vx_g13_c", "b_mid_vx_g14_c", "b_mid_vx_g15_c", "b_mid_vx_g16_c", "b_mid_vx_g17_c", "b_mid_vx_g18_c", "b_close_vx_g10_c", "b_close_vx_g11_c", "b_close_vx_g12_c", "b_close_vx_g13_c", "b_close_vx_g14_c", "b_close_vx_g15_c", "b_close_vx_g16_c", "b_close_vx_g17_c", "b_close_vx_g18_c",)),)

class L2CancelVG5SVSG10(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g10_c"
    cols = ("s_auc_tiny_g10_c", "s_open_tiny_g10_c", "s_mid_tiny_g10_c", "s_close_tiny_g10_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g10_c", "s_open_tiny_g10_c", "s_mid_tiny_g10_c", "s_close_tiny_g10_c",)),)

class L2CancelVG5SVSG11(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g11_c"
    cols = ("s_auc_tiny_g11_c", "s_open_tiny_g11_c", "s_mid_tiny_g11_c", "s_close_tiny_g11_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g11_c", "s_open_tiny_g11_c", "s_mid_tiny_g11_c", "s_close_tiny_g11_c",)),)

class L2CancelVG5SVSG12(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g12_c"
    cols = ("s_auc_tiny_g12_c", "s_open_tiny_g12_c", "s_mid_tiny_g12_c", "s_close_tiny_g12_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g12_c", "s_open_tiny_g12_c", "s_mid_tiny_g12_c", "s_close_tiny_g12_c",)),)

class L2CancelVG5SVSG13(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g13_c"
    cols = ("s_auc_tiny_g13_c", "s_open_tiny_g13_c", "s_mid_tiny_g13_c", "s_close_tiny_g13_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g13_c", "s_open_tiny_g13_c", "s_mid_tiny_g13_c", "s_close_tiny_g13_c",)),)

class L2CancelVG5SVSG14(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g14_c"
    cols = ("s_auc_tiny_g14_c", "s_open_tiny_g14_c", "s_mid_tiny_g14_c", "s_close_tiny_g14_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g14_c", "s_open_tiny_g14_c", "s_mid_tiny_g14_c", "s_close_tiny_g14_c",)),)

class L2CancelVG5SVSG15(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g15_c"
    cols = ("s_auc_tiny_g15_c", "s_open_tiny_g15_c", "s_mid_tiny_g15_c", "s_close_tiny_g15_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g15_c", "s_open_tiny_g15_c", "s_mid_tiny_g15_c", "s_close_tiny_g15_c",)),)

class L2CancelVG5SVSG16(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g16_c"
    cols = ("s_auc_tiny_g16_c", "s_open_tiny_g16_c", "s_mid_tiny_g16_c", "s_close_tiny_g16_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g16_c", "s_open_tiny_g16_c", "s_mid_tiny_g16_c", "s_close_tiny_g16_c",)),)

class L2CancelVG5SVSG17(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g17_c"
    cols = ("s_auc_tiny_g17_c", "s_open_tiny_g17_c", "s_mid_tiny_g17_c", "s_close_tiny_g17_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g17_c", "s_open_tiny_g17_c", "s_mid_tiny_g17_c", "s_close_tiny_g17_c",)),)

class L2CancelVG5SVSG1ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g1all_c"
    cols = ("s_auc_tiny_g10_c", "s_auc_tiny_g11_c", "s_auc_tiny_g12_c", "s_auc_tiny_g13_c", "s_auc_tiny_g14_c", "s_auc_tiny_g15_c", "s_auc_tiny_g16_c", "s_auc_tiny_g17_c", "s_auc_tiny_g18_c", "s_open_tiny_g10_c", "s_open_tiny_g11_c", "s_open_tiny_g12_c", "s_open_tiny_g13_c", "s_open_tiny_g14_c", "s_open_tiny_g15_c", "s_open_tiny_g16_c", "s_open_tiny_g17_c", "s_open_tiny_g18_c", "s_mid_tiny_g10_c", "s_mid_tiny_g11_c", "s_mid_tiny_g12_c", "s_mid_tiny_g13_c", "s_mid_tiny_g14_c", "s_mid_tiny_g15_c", "s_mid_tiny_g16_c", "s_mid_tiny_g17_c", "s_mid_tiny_g18_c", "s_close_tiny_g10_c", "s_close_tiny_g11_c", "s_close_tiny_g12_c", "s_close_tiny_g13_c", "s_close_tiny_g14_c", "s_close_tiny_g15_c", "s_close_tiny_g16_c", "s_close_tiny_g17_c", "s_close_tiny_g18_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g10_c", "s_auc_tiny_g11_c", "s_auc_tiny_g12_c", "s_auc_tiny_g13_c", "s_auc_tiny_g14_c", "s_auc_tiny_g15_c", "s_auc_tiny_g16_c", "s_auc_tiny_g17_c", "s_auc_tiny_g18_c", "s_open_tiny_g10_c", "s_open_tiny_g11_c", "s_open_tiny_g12_c", "s_open_tiny_g13_c", "s_open_tiny_g14_c", "s_open_tiny_g15_c", "s_open_tiny_g16_c", "s_open_tiny_g17_c", "s_open_tiny_g18_c", "s_mid_tiny_g10_c", "s_mid_tiny_g11_c", "s_mid_tiny_g12_c", "s_mid_tiny_g13_c", "s_mid_tiny_g14_c", "s_mid_tiny_g15_c", "s_mid_tiny_g16_c", "s_mid_tiny_g17_c", "s_mid_tiny_g18_c", "s_close_tiny_g10_c", "s_close_tiny_g11_c", "s_close_tiny_g12_c", "s_close_tiny_g13_c", "s_close_tiny_g14_c", "s_close_tiny_g15_c", "s_close_tiny_g16_c", "s_close_tiny_g17_c", "s_close_tiny_g18_c",)),)

class L2CancelVG5SVXG10(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g10_c"
    cols = ("s_auc_vx_g10_c", "s_open_vx_g10_c", "s_mid_vx_g10_c", "s_close_vx_g10_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g10_c", "s_open_vx_g10_c", "s_mid_vx_g10_c", "s_close_vx_g10_c",)),)

class L2CancelVG5SVXG11(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g11_c"
    cols = ("s_auc_vx_g11_c", "s_open_vx_g11_c", "s_mid_vx_g11_c", "s_close_vx_g11_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g11_c", "s_open_vx_g11_c", "s_mid_vx_g11_c", "s_close_vx_g11_c",)),)

class L2CancelVG5SVXG12(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g12_c"
    cols = ("s_auc_vx_g12_c", "s_open_vx_g12_c", "s_mid_vx_g12_c", "s_close_vx_g12_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g12_c", "s_open_vx_g12_c", "s_mid_vx_g12_c", "s_close_vx_g12_c",)),)

class L2CancelVG5SVXG13(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g13_c"
    cols = ("s_auc_vx_g13_c", "s_open_vx_g13_c", "s_mid_vx_g13_c", "s_close_vx_g13_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g13_c", "s_open_vx_g13_c", "s_mid_vx_g13_c", "s_close_vx_g13_c",)),)

class L2CancelVG5SVXG14(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g14_c"
    cols = ("s_auc_vx_g14_c", "s_open_vx_g14_c", "s_mid_vx_g14_c", "s_close_vx_g14_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g14_c", "s_open_vx_g14_c", "s_mid_vx_g14_c", "s_close_vx_g14_c",)),)

class L2CancelVG5SVXG15(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g15_c"
    cols = ("s_auc_vx_g15_c", "s_open_vx_g15_c", "s_mid_vx_g15_c", "s_close_vx_g15_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g15_c", "s_open_vx_g15_c", "s_mid_vx_g15_c", "s_close_vx_g15_c",)),)

class L2CancelVG5SVXG16(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g16_c"
    cols = ("s_auc_vx_g16_c", "s_open_vx_g16_c", "s_mid_vx_g16_c", "s_close_vx_g16_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g16_c", "s_open_vx_g16_c", "s_mid_vx_g16_c", "s_close_vx_g16_c",)),)

class L2CancelVG5SVXG17(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g17_c"
    cols = ("s_auc_vx_g17_c", "s_open_vx_g17_c", "s_mid_vx_g17_c", "s_close_vx_g17_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g17_c", "s_open_vx_g17_c", "s_mid_vx_g17_c", "s_close_vx_g17_c",)),)

class L2CancelVG5SVXG1ALL(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g1all_c"
    cols = ("s_auc_vx_g10_c", "s_auc_vx_g11_c", "s_auc_vx_g12_c", "s_auc_vx_g13_c", "s_auc_vx_g14_c", "s_auc_vx_g15_c", "s_auc_vx_g16_c", "s_auc_vx_g17_c", "s_auc_vx_g18_c", "s_open_vx_g10_c", "s_open_vx_g11_c", "s_open_vx_g12_c", "s_open_vx_g13_c", "s_open_vx_g14_c", "s_open_vx_g15_c", "s_open_vx_g16_c", "s_open_vx_g17_c", "s_open_vx_g18_c", "s_mid_vx_g10_c", "s_mid_vx_g11_c", "s_mid_vx_g12_c", "s_mid_vx_g13_c", "s_mid_vx_g14_c", "s_mid_vx_g15_c", "s_mid_vx_g16_c", "s_mid_vx_g17_c", "s_mid_vx_g18_c", "s_close_vx_g10_c", "s_close_vx_g11_c", "s_close_vx_g12_c", "s_close_vx_g13_c", "s_close_vx_g14_c", "s_close_vx_g15_c", "s_close_vx_g16_c", "s_close_vx_g17_c", "s_close_vx_g18_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g10_c", "s_auc_vx_g11_c", "s_auc_vx_g12_c", "s_auc_vx_g13_c", "s_auc_vx_g14_c", "s_auc_vx_g15_c", "s_auc_vx_g16_c", "s_auc_vx_g17_c", "s_auc_vx_g18_c", "s_open_vx_g10_c", "s_open_vx_g11_c", "s_open_vx_g12_c", "s_open_vx_g13_c", "s_open_vx_g14_c", "s_open_vx_g15_c", "s_open_vx_g16_c", "s_open_vx_g17_c", "s_open_vx_g18_c", "s_mid_vx_g10_c", "s_mid_vx_g11_c", "s_mid_vx_g12_c", "s_mid_vx_g13_c", "s_mid_vx_g14_c", "s_mid_vx_g15_c", "s_mid_vx_g16_c", "s_mid_vx_g17_c", "s_mid_vx_g18_c", "s_close_vx_g10_c", "s_close_vx_g11_c", "s_close_vx_g12_c", "s_close_vx_g13_c", "s_close_vx_g14_c", "s_close_vx_g15_c", "s_close_vx_g16_c", "s_close_vx_g17_c", "s_close_vx_g18_c",)),)

class L2CancelVG5BVSG20(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g20_c"
    cols = ("b_auc_tiny_g20_c", "b_open_tiny_g20_c", "b_mid_tiny_g20_c", "b_close_tiny_g20_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g20_c", "b_open_tiny_g20_c", "b_mid_tiny_g20_c", "b_close_tiny_g20_c",)),)

class L2CancelVG5BVSG21(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g21_c"
    cols = ("b_auc_tiny_g21_c", "b_open_tiny_g21_c", "b_mid_tiny_g21_c", "b_close_tiny_g21_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g21_c", "b_open_tiny_g21_c", "b_mid_tiny_g21_c", "b_close_tiny_g21_c",)),)

class L2CancelVG5BVSG22(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g22_c"
    cols = ("b_auc_tiny_g22_c", "b_open_tiny_g22_c", "b_mid_tiny_g22_c", "b_close_tiny_g22_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g22_c", "b_open_tiny_g22_c", "b_mid_tiny_g22_c", "b_close_tiny_g22_c",)),)

class L2CancelVG5BVSG23(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g23_c"
    cols = ("b_auc_tiny_g23_c", "b_open_tiny_g23_c", "b_mid_tiny_g23_c", "b_close_tiny_g23_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g23_c", "b_open_tiny_g23_c", "b_mid_tiny_g23_c", "b_close_tiny_g23_c",)),)

class L2CancelVG5BVSG24(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g24_c"
    cols = ("b_auc_tiny_g24_c", "b_open_tiny_g24_c", "b_mid_tiny_g24_c", "b_close_tiny_g24_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g24_c", "b_open_tiny_g24_c", "b_mid_tiny_g24_c", "b_close_tiny_g24_c",)),)

class L2CancelVG5BVSG25(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g25_c"
    cols = ("b_auc_tiny_g25_c", "b_open_tiny_g25_c", "b_mid_tiny_g25_c", "b_close_tiny_g25_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g25_c", "b_open_tiny_g25_c", "b_mid_tiny_g25_c", "b_close_tiny_g25_c",)),)

class L2CancelVG5BVSG26(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g26_c"
    cols = ("b_auc_tiny_g26_c", "b_open_tiny_g26_c", "b_mid_tiny_g26_c", "b_close_tiny_g26_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g26_c", "b_open_tiny_g26_c", "b_mid_tiny_g26_c", "b_close_tiny_g26_c",)),)

class L2CancelVG5BVSG27(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g27_c"
    cols = ("b_auc_tiny_g27_c", "b_open_tiny_g27_c", "b_mid_tiny_g27_c", "b_close_tiny_g27_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g27_c", "b_open_tiny_g27_c", "b_mid_tiny_g27_c", "b_close_tiny_g27_c",)),)

class L2CancelVG5BVSG2ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g2all_c"
    cols = ("b_auc_tiny_g20_c", "b_auc_tiny_g21_c", "b_auc_tiny_g22_c", "b_auc_tiny_g23_c", "b_auc_tiny_g24_c", "b_auc_tiny_g25_c", "b_auc_tiny_g26_c", "b_auc_tiny_g27_c", "b_auc_tiny_g28_c", "b_open_tiny_g20_c", "b_open_tiny_g21_c", "b_open_tiny_g22_c", "b_open_tiny_g23_c", "b_open_tiny_g24_c", "b_open_tiny_g25_c", "b_open_tiny_g26_c", "b_open_tiny_g27_c", "b_open_tiny_g28_c", "b_mid_tiny_g20_c", "b_mid_tiny_g21_c", "b_mid_tiny_g22_c", "b_mid_tiny_g23_c", "b_mid_tiny_g24_c", "b_mid_tiny_g25_c", "b_mid_tiny_g26_c", "b_mid_tiny_g27_c", "b_mid_tiny_g28_c", "b_close_tiny_g20_c", "b_close_tiny_g21_c", "b_close_tiny_g22_c", "b_close_tiny_g23_c", "b_close_tiny_g24_c", "b_close_tiny_g25_c", "b_close_tiny_g26_c", "b_close_tiny_g27_c", "b_close_tiny_g28_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g20_c", "b_auc_tiny_g21_c", "b_auc_tiny_g22_c", "b_auc_tiny_g23_c", "b_auc_tiny_g24_c", "b_auc_tiny_g25_c", "b_auc_tiny_g26_c", "b_auc_tiny_g27_c", "b_auc_tiny_g28_c", "b_open_tiny_g20_c", "b_open_tiny_g21_c", "b_open_tiny_g22_c", "b_open_tiny_g23_c", "b_open_tiny_g24_c", "b_open_tiny_g25_c", "b_open_tiny_g26_c", "b_open_tiny_g27_c", "b_open_tiny_g28_c", "b_mid_tiny_g20_c", "b_mid_tiny_g21_c", "b_mid_tiny_g22_c", "b_mid_tiny_g23_c", "b_mid_tiny_g24_c", "b_mid_tiny_g25_c", "b_mid_tiny_g26_c", "b_mid_tiny_g27_c", "b_mid_tiny_g28_c", "b_close_tiny_g20_c", "b_close_tiny_g21_c", "b_close_tiny_g22_c", "b_close_tiny_g23_c", "b_close_tiny_g24_c", "b_close_tiny_g25_c", "b_close_tiny_g26_c", "b_close_tiny_g27_c", "b_close_tiny_g28_c",)),)

class L2CancelVG5BVXG20(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g20_c"
    cols = ("b_auc_vx_g20_c", "b_open_vx_g20_c", "b_mid_vx_g20_c", "b_close_vx_g20_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g20_c", "b_open_vx_g20_c", "b_mid_vx_g20_c", "b_close_vx_g20_c",)),)

class L2CancelVG5BVXG21(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g21_c"
    cols = ("b_auc_vx_g21_c", "b_open_vx_g21_c", "b_mid_vx_g21_c", "b_close_vx_g21_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g21_c", "b_open_vx_g21_c", "b_mid_vx_g21_c", "b_close_vx_g21_c",)),)

class L2CancelVG5BVXG22(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g22_c"
    cols = ("b_auc_vx_g22_c", "b_open_vx_g22_c", "b_mid_vx_g22_c", "b_close_vx_g22_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g22_c", "b_open_vx_g22_c", "b_mid_vx_g22_c", "b_close_vx_g22_c",)),)

class L2CancelVG5BVXG23(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g23_c"
    cols = ("b_auc_vx_g23_c", "b_open_vx_g23_c", "b_mid_vx_g23_c", "b_close_vx_g23_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g23_c", "b_open_vx_g23_c", "b_mid_vx_g23_c", "b_close_vx_g23_c",)),)

class L2CancelVG5BVXG24(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g24_c"
    cols = ("b_auc_vx_g24_c", "b_open_vx_g24_c", "b_mid_vx_g24_c", "b_close_vx_g24_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g24_c", "b_open_vx_g24_c", "b_mid_vx_g24_c", "b_close_vx_g24_c",)),)

class L2CancelVG5BVXG25(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g25_c"
    cols = ("b_auc_vx_g25_c", "b_open_vx_g25_c", "b_mid_vx_g25_c", "b_close_vx_g25_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g25_c", "b_open_vx_g25_c", "b_mid_vx_g25_c", "b_close_vx_g25_c",)),)

class L2CancelVG5BVXG26(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g26_c"
    cols = ("b_auc_vx_g26_c", "b_open_vx_g26_c", "b_mid_vx_g26_c", "b_close_vx_g26_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g26_c", "b_open_vx_g26_c", "b_mid_vx_g26_c", "b_close_vx_g26_c",)),)

class L2CancelVG5BVXG27(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g27_c"
    cols = ("b_auc_vx_g27_c", "b_open_vx_g27_c", "b_mid_vx_g27_c", "b_close_vx_g27_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g27_c", "b_open_vx_g27_c", "b_mid_vx_g27_c", "b_close_vx_g27_c",)),)

class L2CancelVG5BVXG2ALL(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g2all_c"
    cols = ("b_auc_vx_g20_c", "b_auc_vx_g21_c", "b_auc_vx_g22_c", "b_auc_vx_g23_c", "b_auc_vx_g24_c", "b_auc_vx_g25_c", "b_auc_vx_g26_c", "b_auc_vx_g27_c", "b_auc_vx_g28_c", "b_open_vx_g20_c", "b_open_vx_g21_c", "b_open_vx_g22_c", "b_open_vx_g23_c", "b_open_vx_g24_c", "b_open_vx_g25_c", "b_open_vx_g26_c", "b_open_vx_g27_c", "b_open_vx_g28_c", "b_mid_vx_g20_c", "b_mid_vx_g21_c", "b_mid_vx_g22_c", "b_mid_vx_g23_c", "b_mid_vx_g24_c", "b_mid_vx_g25_c", "b_mid_vx_g26_c", "b_mid_vx_g27_c", "b_mid_vx_g28_c", "b_close_vx_g20_c", "b_close_vx_g21_c", "b_close_vx_g22_c", "b_close_vx_g23_c", "b_close_vx_g24_c", "b_close_vx_g25_c", "b_close_vx_g26_c", "b_close_vx_g27_c", "b_close_vx_g28_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g20_c", "b_auc_vx_g21_c", "b_auc_vx_g22_c", "b_auc_vx_g23_c", "b_auc_vx_g24_c", "b_auc_vx_g25_c", "b_auc_vx_g26_c", "b_auc_vx_g27_c", "b_auc_vx_g28_c", "b_open_vx_g20_c", "b_open_vx_g21_c", "b_open_vx_g22_c", "b_open_vx_g23_c", "b_open_vx_g24_c", "b_open_vx_g25_c", "b_open_vx_g26_c", "b_open_vx_g27_c", "b_open_vx_g28_c", "b_mid_vx_g20_c", "b_mid_vx_g21_c", "b_mid_vx_g22_c", "b_mid_vx_g23_c", "b_mid_vx_g24_c", "b_mid_vx_g25_c", "b_mid_vx_g26_c", "b_mid_vx_g27_c", "b_mid_vx_g28_c", "b_close_vx_g20_c", "b_close_vx_g21_c", "b_close_vx_g22_c", "b_close_vx_g23_c", "b_close_vx_g24_c", "b_close_vx_g25_c", "b_close_vx_g26_c", "b_close_vx_g27_c", "b_close_vx_g28_c",)),)

class L2CancelVG5SVSG20(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g20_c"
    cols = ("s_auc_tiny_g20_c", "s_open_tiny_g20_c", "s_mid_tiny_g20_c", "s_close_tiny_g20_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g20_c", "s_open_tiny_g20_c", "s_mid_tiny_g20_c", "s_close_tiny_g20_c",)),)

class L2CancelVG5SVSG21(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g21_c"
    cols = ("s_auc_tiny_g21_c", "s_open_tiny_g21_c", "s_mid_tiny_g21_c", "s_close_tiny_g21_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g21_c", "s_open_tiny_g21_c", "s_mid_tiny_g21_c", "s_close_tiny_g21_c",)),)

class L2CancelVG5SVSG22(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g22_c"
    cols = ("s_auc_tiny_g22_c", "s_open_tiny_g22_c", "s_mid_tiny_g22_c", "s_close_tiny_g22_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g22_c", "s_open_tiny_g22_c", "s_mid_tiny_g22_c", "s_close_tiny_g22_c",)),)

class L2CancelVG5SVSG23(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g23_c"
    cols = ("s_auc_tiny_g23_c", "s_open_tiny_g23_c", "s_mid_tiny_g23_c", "s_close_tiny_g23_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g23_c", "s_open_tiny_g23_c", "s_mid_tiny_g23_c", "s_close_tiny_g23_c",)),)

class L2CancelVG5SVSG24(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g24_c"
    cols = ("s_auc_tiny_g24_c", "s_open_tiny_g24_c", "s_mid_tiny_g24_c", "s_close_tiny_g24_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g24_c", "s_open_tiny_g24_c", "s_mid_tiny_g24_c", "s_close_tiny_g24_c",)),)

class L2CancelVG5SVSG25(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g25_c"
    cols = ("s_auc_tiny_g25_c", "s_open_tiny_g25_c", "s_mid_tiny_g25_c", "s_close_tiny_g25_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g25_c", "s_open_tiny_g25_c", "s_mid_tiny_g25_c", "s_close_tiny_g25_c",)),)

class L2CancelVG5SVSG26(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g26_c"
    cols = ("s_auc_tiny_g26_c", "s_open_tiny_g26_c", "s_mid_tiny_g26_c", "s_close_tiny_g26_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g26_c", "s_open_tiny_g26_c", "s_mid_tiny_g26_c", "s_close_tiny_g26_c",)),)

class L2CancelVG5SVSG27(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g27_c"
    cols = ("s_auc_tiny_g27_c", "s_open_tiny_g27_c", "s_mid_tiny_g27_c", "s_close_tiny_g27_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g27_c", "s_open_tiny_g27_c", "s_mid_tiny_g27_c", "s_close_tiny_g27_c",)),)

class L2CancelVG5SVSG2ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g2all_c"
    cols = ("s_auc_tiny_g20_c", "s_auc_tiny_g21_c", "s_auc_tiny_g22_c", "s_auc_tiny_g23_c", "s_auc_tiny_g24_c", "s_auc_tiny_g25_c", "s_auc_tiny_g26_c", "s_auc_tiny_g27_c", "s_auc_tiny_g28_c", "s_open_tiny_g20_c", "s_open_tiny_g21_c", "s_open_tiny_g22_c", "s_open_tiny_g23_c", "s_open_tiny_g24_c", "s_open_tiny_g25_c", "s_open_tiny_g26_c", "s_open_tiny_g27_c", "s_open_tiny_g28_c", "s_mid_tiny_g20_c", "s_mid_tiny_g21_c", "s_mid_tiny_g22_c", "s_mid_tiny_g23_c", "s_mid_tiny_g24_c", "s_mid_tiny_g25_c", "s_mid_tiny_g26_c", "s_mid_tiny_g27_c", "s_mid_tiny_g28_c", "s_close_tiny_g20_c", "s_close_tiny_g21_c", "s_close_tiny_g22_c", "s_close_tiny_g23_c", "s_close_tiny_g24_c", "s_close_tiny_g25_c", "s_close_tiny_g26_c", "s_close_tiny_g27_c", "s_close_tiny_g28_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g20_c", "s_auc_tiny_g21_c", "s_auc_tiny_g22_c", "s_auc_tiny_g23_c", "s_auc_tiny_g24_c", "s_auc_tiny_g25_c", "s_auc_tiny_g26_c", "s_auc_tiny_g27_c", "s_auc_tiny_g28_c", "s_open_tiny_g20_c", "s_open_tiny_g21_c", "s_open_tiny_g22_c", "s_open_tiny_g23_c", "s_open_tiny_g24_c", "s_open_tiny_g25_c", "s_open_tiny_g26_c", "s_open_tiny_g27_c", "s_open_tiny_g28_c", "s_mid_tiny_g20_c", "s_mid_tiny_g21_c", "s_mid_tiny_g22_c", "s_mid_tiny_g23_c", "s_mid_tiny_g24_c", "s_mid_tiny_g25_c", "s_mid_tiny_g26_c", "s_mid_tiny_g27_c", "s_mid_tiny_g28_c", "s_close_tiny_g20_c", "s_close_tiny_g21_c", "s_close_tiny_g22_c", "s_close_tiny_g23_c", "s_close_tiny_g24_c", "s_close_tiny_g25_c", "s_close_tiny_g26_c", "s_close_tiny_g27_c", "s_close_tiny_g28_c",)),)

class L2CancelVG5SVXG20(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g20_c"
    cols = ("s_auc_vx_g20_c", "s_open_vx_g20_c", "s_mid_vx_g20_c", "s_close_vx_g20_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g20_c", "s_open_vx_g20_c", "s_mid_vx_g20_c", "s_close_vx_g20_c",)),)

class L2CancelVG5SVXG21(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g21_c"
    cols = ("s_auc_vx_g21_c", "s_open_vx_g21_c", "s_mid_vx_g21_c", "s_close_vx_g21_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g21_c", "s_open_vx_g21_c", "s_mid_vx_g21_c", "s_close_vx_g21_c",)),)

class L2CancelVG5SVXG22(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g22_c"
    cols = ("s_auc_vx_g22_c", "s_open_vx_g22_c", "s_mid_vx_g22_c", "s_close_vx_g22_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g22_c", "s_open_vx_g22_c", "s_mid_vx_g22_c", "s_close_vx_g22_c",)),)

class L2CancelVG5SVXG23(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g23_c"
    cols = ("s_auc_vx_g23_c", "s_open_vx_g23_c", "s_mid_vx_g23_c", "s_close_vx_g23_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g23_c", "s_open_vx_g23_c", "s_mid_vx_g23_c", "s_close_vx_g23_c",)),)

class L2CancelVG5SVXG24(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g24_c"
    cols = ("s_auc_vx_g24_c", "s_open_vx_g24_c", "s_mid_vx_g24_c", "s_close_vx_g24_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g24_c", "s_open_vx_g24_c", "s_mid_vx_g24_c", "s_close_vx_g24_c",)),)

class L2CancelVG5SVXG25(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g25_c"
    cols = ("s_auc_vx_g25_c", "s_open_vx_g25_c", "s_mid_vx_g25_c", "s_close_vx_g25_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g25_c", "s_open_vx_g25_c", "s_mid_vx_g25_c", "s_close_vx_g25_c",)),)

class L2CancelVG5SVXG26(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g26_c"
    cols = ("s_auc_vx_g26_c", "s_open_vx_g26_c", "s_mid_vx_g26_c", "s_close_vx_g26_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g26_c", "s_open_vx_g26_c", "s_mid_vx_g26_c", "s_close_vx_g26_c",)),)

class L2CancelVG5SVXG27(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g27_c"
    cols = ("s_auc_vx_g27_c", "s_open_vx_g27_c", "s_mid_vx_g27_c", "s_close_vx_g27_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g27_c", "s_open_vx_g27_c", "s_mid_vx_g27_c", "s_close_vx_g27_c",)),)

class L2CancelVG5SVXG2ALL(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g2all_c"
    cols = ("s_auc_vx_g20_c", "s_auc_vx_g21_c", "s_auc_vx_g22_c", "s_auc_vx_g23_c", "s_auc_vx_g24_c", "s_auc_vx_g25_c", "s_auc_vx_g26_c", "s_auc_vx_g27_c", "s_auc_vx_g28_c", "s_open_vx_g20_c", "s_open_vx_g21_c", "s_open_vx_g22_c", "s_open_vx_g23_c", "s_open_vx_g24_c", "s_open_vx_g25_c", "s_open_vx_g26_c", "s_open_vx_g27_c", "s_open_vx_g28_c", "s_mid_vx_g20_c", "s_mid_vx_g21_c", "s_mid_vx_g22_c", "s_mid_vx_g23_c", "s_mid_vx_g24_c", "s_mid_vx_g25_c", "s_mid_vx_g26_c", "s_mid_vx_g27_c", "s_mid_vx_g28_c", "s_close_vx_g20_c", "s_close_vx_g21_c", "s_close_vx_g22_c", "s_close_vx_g23_c", "s_close_vx_g24_c", "s_close_vx_g25_c", "s_close_vx_g26_c", "s_close_vx_g27_c", "s_close_vx_g28_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g20_c", "s_auc_vx_g21_c", "s_auc_vx_g22_c", "s_auc_vx_g23_c", "s_auc_vx_g24_c", "s_auc_vx_g25_c", "s_auc_vx_g26_c", "s_auc_vx_g27_c", "s_auc_vx_g28_c", "s_open_vx_g20_c", "s_open_vx_g21_c", "s_open_vx_g22_c", "s_open_vx_g23_c", "s_open_vx_g24_c", "s_open_vx_g25_c", "s_open_vx_g26_c", "s_open_vx_g27_c", "s_open_vx_g28_c", "s_mid_vx_g20_c", "s_mid_vx_g21_c", "s_mid_vx_g22_c", "s_mid_vx_g23_c", "s_mid_vx_g24_c", "s_mid_vx_g25_c", "s_mid_vx_g26_c", "s_mid_vx_g27_c", "s_mid_vx_g28_c", "s_close_vx_g20_c", "s_close_vx_g21_c", "s_close_vx_g22_c", "s_close_vx_g23_c", "s_close_vx_g24_c", "s_close_vx_g25_c", "s_close_vx_g26_c", "s_close_vx_g27_c", "s_close_vx_g28_c",)),)

class L2CancelVG5BVSG30(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g30_c"
    cols = ("b_auc_tiny_g30_c", "b_open_tiny_g30_c", "b_mid_tiny_g30_c", "b_close_tiny_g30_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g30_c", "b_open_tiny_g30_c", "b_mid_tiny_g30_c", "b_close_tiny_g30_c",)),)

class L2CancelVG5BVSG31(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g31_c"
    cols = ("b_auc_tiny_g31_c", "b_open_tiny_g31_c", "b_mid_tiny_g31_c", "b_close_tiny_g31_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g31_c", "b_open_tiny_g31_c", "b_mid_tiny_g31_c", "b_close_tiny_g31_c",)),)

class L2CancelVG5BVSG32(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g32_c"
    cols = ("b_auc_tiny_g32_c", "b_open_tiny_g32_c", "b_mid_tiny_g32_c", "b_close_tiny_g32_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g32_c", "b_open_tiny_g32_c", "b_mid_tiny_g32_c", "b_close_tiny_g32_c",)),)

class L2CancelVG5BVSG33(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g33_c"
    cols = ("b_auc_tiny_g33_c", "b_open_tiny_g33_c", "b_mid_tiny_g33_c", "b_close_tiny_g33_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g33_c", "b_open_tiny_g33_c", "b_mid_tiny_g33_c", "b_close_tiny_g33_c",)),)

class L2CancelVG5BVSG34(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g34_c"
    cols = ("b_auc_tiny_g34_c", "b_open_tiny_g34_c", "b_mid_tiny_g34_c", "b_close_tiny_g34_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g34_c", "b_open_tiny_g34_c", "b_mid_tiny_g34_c", "b_close_tiny_g34_c",)),)

class L2CancelVG5BVSG35(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g35_c"
    cols = ("b_auc_tiny_g35_c", "b_open_tiny_g35_c", "b_mid_tiny_g35_c", "b_close_tiny_g35_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g35_c", "b_open_tiny_g35_c", "b_mid_tiny_g35_c", "b_close_tiny_g35_c",)),)

class L2CancelVG5BVSG36(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g36_c"
    cols = ("b_auc_tiny_g36_c", "b_open_tiny_g36_c", "b_mid_tiny_g36_c", "b_close_tiny_g36_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g36_c", "b_open_tiny_g36_c", "b_mid_tiny_g36_c", "b_close_tiny_g36_c",)),)

class L2CancelVG5BVSG37(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g37_c"
    cols = ("b_auc_tiny_g37_c", "b_open_tiny_g37_c", "b_mid_tiny_g37_c", "b_close_tiny_g37_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g37_c", "b_open_tiny_g37_c", "b_mid_tiny_g37_c", "b_close_tiny_g37_c",)),)

class L2CancelVG5BVSG3ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_g3all_c"
    cols = ("b_auc_tiny_g30_c", "b_auc_tiny_g31_c", "b_auc_tiny_g32_c", "b_auc_tiny_g33_c", "b_auc_tiny_g34_c", "b_auc_tiny_g35_c", "b_auc_tiny_g36_c", "b_auc_tiny_g37_c", "b_auc_tiny_g38_c", "b_open_tiny_g30_c", "b_open_tiny_g31_c", "b_open_tiny_g32_c", "b_open_tiny_g33_c", "b_open_tiny_g34_c", "b_open_tiny_g35_c", "b_open_tiny_g36_c", "b_open_tiny_g37_c", "b_open_tiny_g38_c", "b_mid_tiny_g30_c", "b_mid_tiny_g31_c", "b_mid_tiny_g32_c", "b_mid_tiny_g33_c", "b_mid_tiny_g34_c", "b_mid_tiny_g35_c", "b_mid_tiny_g36_c", "b_mid_tiny_g37_c", "b_mid_tiny_g38_c", "b_close_tiny_g30_c", "b_close_tiny_g31_c", "b_close_tiny_g32_c", "b_close_tiny_g33_c", "b_close_tiny_g34_c", "b_close_tiny_g35_c", "b_close_tiny_g36_c", "b_close_tiny_g37_c", "b_close_tiny_g38_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_g30_c", "b_auc_tiny_g31_c", "b_auc_tiny_g32_c", "b_auc_tiny_g33_c", "b_auc_tiny_g34_c", "b_auc_tiny_g35_c", "b_auc_tiny_g36_c", "b_auc_tiny_g37_c", "b_auc_tiny_g38_c", "b_open_tiny_g30_c", "b_open_tiny_g31_c", "b_open_tiny_g32_c", "b_open_tiny_g33_c", "b_open_tiny_g34_c", "b_open_tiny_g35_c", "b_open_tiny_g36_c", "b_open_tiny_g37_c", "b_open_tiny_g38_c", "b_mid_tiny_g30_c", "b_mid_tiny_g31_c", "b_mid_tiny_g32_c", "b_mid_tiny_g33_c", "b_mid_tiny_g34_c", "b_mid_tiny_g35_c", "b_mid_tiny_g36_c", "b_mid_tiny_g37_c", "b_mid_tiny_g38_c", "b_close_tiny_g30_c", "b_close_tiny_g31_c", "b_close_tiny_g32_c", "b_close_tiny_g33_c", "b_close_tiny_g34_c", "b_close_tiny_g35_c", "b_close_tiny_g36_c", "b_close_tiny_g37_c", "b_close_tiny_g38_c",)),)

class L2CancelVG5BVXG30(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g30_c"
    cols = ("b_auc_vx_g30_c", "b_open_vx_g30_c", "b_mid_vx_g30_c", "b_close_vx_g30_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g30_c", "b_open_vx_g30_c", "b_mid_vx_g30_c", "b_close_vx_g30_c",)),)

class L2CancelVG5BVXG31(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g31_c"
    cols = ("b_auc_vx_g31_c", "b_open_vx_g31_c", "b_mid_vx_g31_c", "b_close_vx_g31_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g31_c", "b_open_vx_g31_c", "b_mid_vx_g31_c", "b_close_vx_g31_c",)),)

class L2CancelVG5BVXG32(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g32_c"
    cols = ("b_auc_vx_g32_c", "b_open_vx_g32_c", "b_mid_vx_g32_c", "b_close_vx_g32_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g32_c", "b_open_vx_g32_c", "b_mid_vx_g32_c", "b_close_vx_g32_c",)),)

class L2CancelVG5BVXG33(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g33_c"
    cols = ("b_auc_vx_g33_c", "b_open_vx_g33_c", "b_mid_vx_g33_c", "b_close_vx_g33_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g33_c", "b_open_vx_g33_c", "b_mid_vx_g33_c", "b_close_vx_g33_c",)),)

class L2CancelVG5BVXG34(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g34_c"
    cols = ("b_auc_vx_g34_c", "b_open_vx_g34_c", "b_mid_vx_g34_c", "b_close_vx_g34_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g34_c", "b_open_vx_g34_c", "b_mid_vx_g34_c", "b_close_vx_g34_c",)),)

class L2CancelVG5BVXG35(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g35_c"
    cols = ("b_auc_vx_g35_c", "b_open_vx_g35_c", "b_mid_vx_g35_c", "b_close_vx_g35_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g35_c", "b_open_vx_g35_c", "b_mid_vx_g35_c", "b_close_vx_g35_c",)),)

class L2CancelVG5BVXG36(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g36_c"
    cols = ("b_auc_vx_g36_c", "b_open_vx_g36_c", "b_mid_vx_g36_c", "b_close_vx_g36_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g36_c", "b_open_vx_g36_c", "b_mid_vx_g36_c", "b_close_vx_g36_c",)),)

class L2CancelVG5BVXG37(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g37_c"
    cols = ("b_auc_vx_g37_c", "b_open_vx_g37_c", "b_mid_vx_g37_c", "b_close_vx_g37_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g37_c", "b_open_vx_g37_c", "b_mid_vx_g37_c", "b_close_vx_g37_c",)),)

class L2CancelVG5BVXG3ALL(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_g3all_c"
    cols = ("b_auc_vx_g30_c", "b_auc_vx_g31_c", "b_auc_vx_g32_c", "b_auc_vx_g33_c", "b_auc_vx_g34_c", "b_auc_vx_g35_c", "b_auc_vx_g36_c", "b_auc_vx_g37_c", "b_auc_vx_g38_c", "b_open_vx_g30_c", "b_open_vx_g31_c", "b_open_vx_g32_c", "b_open_vx_g33_c", "b_open_vx_g34_c", "b_open_vx_g35_c", "b_open_vx_g36_c", "b_open_vx_g37_c", "b_open_vx_g38_c", "b_mid_vx_g30_c", "b_mid_vx_g31_c", "b_mid_vx_g32_c", "b_mid_vx_g33_c", "b_mid_vx_g34_c", "b_mid_vx_g35_c", "b_mid_vx_g36_c", "b_mid_vx_g37_c", "b_mid_vx_g38_c", "b_close_vx_g30_c", "b_close_vx_g31_c", "b_close_vx_g32_c", "b_close_vx_g33_c", "b_close_vx_g34_c", "b_close_vx_g35_c", "b_close_vx_g36_c", "b_close_vx_g37_c", "b_close_vx_g38_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_g30_c", "b_auc_vx_g31_c", "b_auc_vx_g32_c", "b_auc_vx_g33_c", "b_auc_vx_g34_c", "b_auc_vx_g35_c", "b_auc_vx_g36_c", "b_auc_vx_g37_c", "b_auc_vx_g38_c", "b_open_vx_g30_c", "b_open_vx_g31_c", "b_open_vx_g32_c", "b_open_vx_g33_c", "b_open_vx_g34_c", "b_open_vx_g35_c", "b_open_vx_g36_c", "b_open_vx_g37_c", "b_open_vx_g38_c", "b_mid_vx_g30_c", "b_mid_vx_g31_c", "b_mid_vx_g32_c", "b_mid_vx_g33_c", "b_mid_vx_g34_c", "b_mid_vx_g35_c", "b_mid_vx_g36_c", "b_mid_vx_g37_c", "b_mid_vx_g38_c", "b_close_vx_g30_c", "b_close_vx_g31_c", "b_close_vx_g32_c", "b_close_vx_g33_c", "b_close_vx_g34_c", "b_close_vx_g35_c", "b_close_vx_g36_c", "b_close_vx_g37_c", "b_close_vx_g38_c",)),)

class L2CancelVG5SVSG30(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g30_c"
    cols = ("s_auc_tiny_g30_c", "s_open_tiny_g30_c", "s_mid_tiny_g30_c", "s_close_tiny_g30_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g30_c", "s_open_tiny_g30_c", "s_mid_tiny_g30_c", "s_close_tiny_g30_c",)),)

class L2CancelVG5SVSG31(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g31_c"
    cols = ("s_auc_tiny_g31_c", "s_open_tiny_g31_c", "s_mid_tiny_g31_c", "s_close_tiny_g31_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g31_c", "s_open_tiny_g31_c", "s_mid_tiny_g31_c", "s_close_tiny_g31_c",)),)

class L2CancelVG5SVSG32(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g32_c"
    cols = ("s_auc_tiny_g32_c", "s_open_tiny_g32_c", "s_mid_tiny_g32_c", "s_close_tiny_g32_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g32_c", "s_open_tiny_g32_c", "s_mid_tiny_g32_c", "s_close_tiny_g32_c",)),)

class L2CancelVG5SVSG33(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g33_c"
    cols = ("s_auc_tiny_g33_c", "s_open_tiny_g33_c", "s_mid_tiny_g33_c", "s_close_tiny_g33_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g33_c", "s_open_tiny_g33_c", "s_mid_tiny_g33_c", "s_close_tiny_g33_c",)),)

class L2CancelVG5SVSG34(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g34_c"
    cols = ("s_auc_tiny_g34_c", "s_open_tiny_g34_c", "s_mid_tiny_g34_c", "s_close_tiny_g34_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g34_c", "s_open_tiny_g34_c", "s_mid_tiny_g34_c", "s_close_tiny_g34_c",)),)

class L2CancelVG5SVSG35(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g35_c"
    cols = ("s_auc_tiny_g35_c", "s_open_tiny_g35_c", "s_mid_tiny_g35_c", "s_close_tiny_g35_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g35_c", "s_open_tiny_g35_c", "s_mid_tiny_g35_c", "s_close_tiny_g35_c",)),)

class L2CancelVG5SVSG36(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g36_c"
    cols = ("s_auc_tiny_g36_c", "s_open_tiny_g36_c", "s_mid_tiny_g36_c", "s_close_tiny_g36_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g36_c", "s_open_tiny_g36_c", "s_mid_tiny_g36_c", "s_close_tiny_g36_c",)),)

class L2CancelVG5SVSG37(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g37_c"
    cols = ("s_auc_tiny_g37_c", "s_open_tiny_g37_c", "s_mid_tiny_g37_c", "s_close_tiny_g37_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g37_c", "s_open_tiny_g37_c", "s_mid_tiny_g37_c", "s_close_tiny_g37_c",)),)

class L2CancelVG5SVSG3ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_g3all_c"
    cols = ("s_auc_tiny_g30_c", "s_auc_tiny_g31_c", "s_auc_tiny_g32_c", "s_auc_tiny_g33_c", "s_auc_tiny_g34_c", "s_auc_tiny_g35_c", "s_auc_tiny_g36_c", "s_auc_tiny_g37_c", "s_auc_tiny_g38_c", "s_open_tiny_g30_c", "s_open_tiny_g31_c", "s_open_tiny_g32_c", "s_open_tiny_g33_c", "s_open_tiny_g34_c", "s_open_tiny_g35_c", "s_open_tiny_g36_c", "s_open_tiny_g37_c", "s_open_tiny_g38_c", "s_mid_tiny_g30_c", "s_mid_tiny_g31_c", "s_mid_tiny_g32_c", "s_mid_tiny_g33_c", "s_mid_tiny_g34_c", "s_mid_tiny_g35_c", "s_mid_tiny_g36_c", "s_mid_tiny_g37_c", "s_mid_tiny_g38_c", "s_close_tiny_g30_c", "s_close_tiny_g31_c", "s_close_tiny_g32_c", "s_close_tiny_g33_c", "s_close_tiny_g34_c", "s_close_tiny_g35_c", "s_close_tiny_g36_c", "s_close_tiny_g37_c", "s_close_tiny_g38_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_g30_c", "s_auc_tiny_g31_c", "s_auc_tiny_g32_c", "s_auc_tiny_g33_c", "s_auc_tiny_g34_c", "s_auc_tiny_g35_c", "s_auc_tiny_g36_c", "s_auc_tiny_g37_c", "s_auc_tiny_g38_c", "s_open_tiny_g30_c", "s_open_tiny_g31_c", "s_open_tiny_g32_c", "s_open_tiny_g33_c", "s_open_tiny_g34_c", "s_open_tiny_g35_c", "s_open_tiny_g36_c", "s_open_tiny_g37_c", "s_open_tiny_g38_c", "s_mid_tiny_g30_c", "s_mid_tiny_g31_c", "s_mid_tiny_g32_c", "s_mid_tiny_g33_c", "s_mid_tiny_g34_c", "s_mid_tiny_g35_c", "s_mid_tiny_g36_c", "s_mid_tiny_g37_c", "s_mid_tiny_g38_c", "s_close_tiny_g30_c", "s_close_tiny_g31_c", "s_close_tiny_g32_c", "s_close_tiny_g33_c", "s_close_tiny_g34_c", "s_close_tiny_g35_c", "s_close_tiny_g36_c", "s_close_tiny_g37_c", "s_close_tiny_g38_c",)),)

class L2CancelVG5SVXG30(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g30_c"
    cols = ("s_auc_vx_g30_c", "s_open_vx_g30_c", "s_mid_vx_g30_c", "s_close_vx_g30_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g30_c", "s_open_vx_g30_c", "s_mid_vx_g30_c", "s_close_vx_g30_c",)),)

class L2CancelVG5SVXG31(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g31_c"
    cols = ("s_auc_vx_g31_c", "s_open_vx_g31_c", "s_mid_vx_g31_c", "s_close_vx_g31_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g31_c", "s_open_vx_g31_c", "s_mid_vx_g31_c", "s_close_vx_g31_c",)),)

class L2CancelVG5SVXG32(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g32_c"
    cols = ("s_auc_vx_g32_c", "s_open_vx_g32_c", "s_mid_vx_g32_c", "s_close_vx_g32_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g32_c", "s_open_vx_g32_c", "s_mid_vx_g32_c", "s_close_vx_g32_c",)),)

class L2CancelVG5SVXG33(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g33_c"
    cols = ("s_auc_vx_g33_c", "s_open_vx_g33_c", "s_mid_vx_g33_c", "s_close_vx_g33_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g33_c", "s_open_vx_g33_c", "s_mid_vx_g33_c", "s_close_vx_g33_c",)),)

class L2CancelVG5SVXG34(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g34_c"
    cols = ("s_auc_vx_g34_c", "s_open_vx_g34_c", "s_mid_vx_g34_c", "s_close_vx_g34_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g34_c", "s_open_vx_g34_c", "s_mid_vx_g34_c", "s_close_vx_g34_c",)),)

class L2CancelVG5SVXG35(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g35_c"
    cols = ("s_auc_vx_g35_c", "s_open_vx_g35_c", "s_mid_vx_g35_c", "s_close_vx_g35_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g35_c", "s_open_vx_g35_c", "s_mid_vx_g35_c", "s_close_vx_g35_c",)),)

class L2CancelVG5SVXG36(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g36_c"
    cols = ("s_auc_vx_g36_c", "s_open_vx_g36_c", "s_mid_vx_g36_c", "s_close_vx_g36_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g36_c", "s_open_vx_g36_c", "s_mid_vx_g36_c", "s_close_vx_g36_c",)),)

class L2CancelVG5SVXG37(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g37_c"
    cols = ("s_auc_vx_g37_c", "s_open_vx_g37_c", "s_mid_vx_g37_c", "s_close_vx_g37_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g37_c", "s_open_vx_g37_c", "s_mid_vx_g37_c", "s_close_vx_g37_c",)),)

class L2CancelVG5SVXG3ALL(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_g3all_c"
    cols = ("s_auc_vx_g30_c", "s_auc_vx_g31_c", "s_auc_vx_g32_c", "s_auc_vx_g33_c", "s_auc_vx_g34_c", "s_auc_vx_g35_c", "s_auc_vx_g36_c", "s_auc_vx_g37_c", "s_auc_vx_g38_c", "s_open_vx_g30_c", "s_open_vx_g31_c", "s_open_vx_g32_c", "s_open_vx_g33_c", "s_open_vx_g34_c", "s_open_vx_g35_c", "s_open_vx_g36_c", "s_open_vx_g37_c", "s_open_vx_g38_c", "s_mid_vx_g30_c", "s_mid_vx_g31_c", "s_mid_vx_g32_c", "s_mid_vx_g33_c", "s_mid_vx_g34_c", "s_mid_vx_g35_c", "s_mid_vx_g36_c", "s_mid_vx_g37_c", "s_mid_vx_g38_c", "s_close_vx_g30_c", "s_close_vx_g31_c", "s_close_vx_g32_c", "s_close_vx_g33_c", "s_close_vx_g34_c", "s_close_vx_g35_c", "s_close_vx_g36_c", "s_close_vx_g37_c", "s_close_vx_g38_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 撤单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_g30_c", "s_auc_vx_g31_c", "s_auc_vx_g32_c", "s_auc_vx_g33_c", "s_auc_vx_g34_c", "s_auc_vx_g35_c", "s_auc_vx_g36_c", "s_auc_vx_g37_c", "s_auc_vx_g38_c", "s_open_vx_g30_c", "s_open_vx_g31_c", "s_open_vx_g32_c", "s_open_vx_g33_c", "s_open_vx_g34_c", "s_open_vx_g35_c", "s_open_vx_g36_c", "s_open_vx_g37_c", "s_open_vx_g38_c", "s_mid_vx_g30_c", "s_mid_vx_g31_c", "s_mid_vx_g32_c", "s_mid_vx_g33_c", "s_mid_vx_g34_c", "s_mid_vx_g35_c", "s_mid_vx_g36_c", "s_mid_vx_g37_c", "s_mid_vx_g38_c", "s_close_vx_g30_c", "s_close_vx_g31_c", "s_close_vx_g32_c", "s_close_vx_g33_c", "s_close_vx_g34_c", "s_close_vx_g35_c", "s_close_vx_g36_c", "s_close_vx_g37_c", "s_close_vx_g38_c",)),)

class L2CancelVG5BVSK00(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k00_c"
    cols = ("b_auc_tiny_k00_c", "b_open_tiny_k00_c", "b_mid_tiny_k00_c", "b_close_tiny_k00_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k00_c", "b_open_tiny_k00_c", "b_mid_tiny_k00_c", "b_close_tiny_k00_c",)),)

class L2CancelVG5BVSK01(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k01_c"
    cols = ("b_auc_tiny_k01_c", "b_open_tiny_k01_c", "b_mid_tiny_k01_c", "b_close_tiny_k01_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k01_c", "b_open_tiny_k01_c", "b_mid_tiny_k01_c", "b_close_tiny_k01_c",)),)

class L2CancelVG5BVSK02(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k02_c"
    cols = ("b_auc_tiny_k02_c", "b_open_tiny_k02_c", "b_mid_tiny_k02_c", "b_close_tiny_k02_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k02_c", "b_open_tiny_k02_c", "b_mid_tiny_k02_c", "b_close_tiny_k02_c",)),)

class L2CancelVG5BVSK03(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k03_c"
    cols = ("b_auc_tiny_k03_c", "b_open_tiny_k03_c", "b_mid_tiny_k03_c", "b_close_tiny_k03_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k03_c", "b_open_tiny_k03_c", "b_mid_tiny_k03_c", "b_close_tiny_k03_c",)),)

class L2CancelVG5BVSK04(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k04_c"
    cols = ("b_auc_tiny_k04_c", "b_open_tiny_k04_c", "b_mid_tiny_k04_c", "b_close_tiny_k04_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k04_c", "b_open_tiny_k04_c", "b_mid_tiny_k04_c", "b_close_tiny_k04_c",)),)

class L2CancelVG5BVSK05(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k05_c"
    cols = ("b_auc_tiny_k05_c", "b_open_tiny_k05_c", "b_mid_tiny_k05_c", "b_close_tiny_k05_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k05_c", "b_open_tiny_k05_c", "b_mid_tiny_k05_c", "b_close_tiny_k05_c",)),)

class L2CancelVG5BVSK06(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k06_c"
    cols = ("b_auc_tiny_k06_c", "b_open_tiny_k06_c", "b_mid_tiny_k06_c", "b_close_tiny_k06_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k06_c", "b_open_tiny_k06_c", "b_mid_tiny_k06_c", "b_close_tiny_k06_c",)),)

class L2CancelVG5BVSK07(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k07_c"
    cols = ("b_auc_tiny_k07_c", "b_open_tiny_k07_c", "b_mid_tiny_k07_c", "b_close_tiny_k07_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k07_c", "b_open_tiny_k07_c", "b_mid_tiny_k07_c", "b_close_tiny_k07_c",)),)

class L2CancelVG5BVSK0ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k0all_c"
    cols = ("b_auc_tiny_k00_c", "b_auc_tiny_k01_c", "b_auc_tiny_k02_c", "b_auc_tiny_k03_c", "b_auc_tiny_k04_c", "b_auc_tiny_k05_c", "b_auc_tiny_k06_c", "b_auc_tiny_k07_c", "b_auc_tiny_k08_c", "b_open_tiny_k00_c", "b_open_tiny_k01_c", "b_open_tiny_k02_c", "b_open_tiny_k03_c", "b_open_tiny_k04_c", "b_open_tiny_k05_c", "b_open_tiny_k06_c", "b_open_tiny_k07_c", "b_open_tiny_k08_c", "b_mid_tiny_k00_c", "b_mid_tiny_k01_c", "b_mid_tiny_k02_c", "b_mid_tiny_k03_c", "b_mid_tiny_k04_c", "b_mid_tiny_k05_c", "b_mid_tiny_k06_c", "b_mid_tiny_k07_c", "b_mid_tiny_k08_c", "b_close_tiny_k00_c", "b_close_tiny_k01_c", "b_close_tiny_k02_c", "b_close_tiny_k03_c", "b_close_tiny_k04_c", "b_close_tiny_k05_c", "b_close_tiny_k06_c", "b_close_tiny_k07_c", "b_close_tiny_k08_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 买单 全部撤单 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k00_c", "b_auc_tiny_k01_c", "b_auc_tiny_k02_c", "b_auc_tiny_k03_c", "b_auc_tiny_k04_c", "b_auc_tiny_k05_c", "b_auc_tiny_k06_c", "b_auc_tiny_k07_c", "b_auc_tiny_k08_c", "b_open_tiny_k00_c", "b_open_tiny_k01_c", "b_open_tiny_k02_c", "b_open_tiny_k03_c", "b_open_tiny_k04_c", "b_open_tiny_k05_c", "b_open_tiny_k06_c", "b_open_tiny_k07_c", "b_open_tiny_k08_c", "b_mid_tiny_k00_c", "b_mid_tiny_k01_c", "b_mid_tiny_k02_c", "b_mid_tiny_k03_c", "b_mid_tiny_k04_c", "b_mid_tiny_k05_c", "b_mid_tiny_k06_c", "b_mid_tiny_k07_c", "b_mid_tiny_k08_c", "b_close_tiny_k00_c", "b_close_tiny_k01_c", "b_close_tiny_k02_c", "b_close_tiny_k03_c", "b_close_tiny_k04_c", "b_close_tiny_k05_c", "b_close_tiny_k06_c", "b_close_tiny_k07_c", "b_close_tiny_k08_c",)),)

class L2CancelVG5BVXK00(_Base):
    """全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k00_c"
    cols = ("b_auc_vx_k00_c", "b_open_vx_k00_c", "b_mid_vx_k00_c", "b_close_vx_k00_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k00_c", "b_open_vx_k00_c", "b_mid_vx_k00_c", "b_close_vx_k00_c",)),)

class L2CancelVG5BVXK01(_Base):
    """全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k01_c"
    cols = ("b_auc_vx_k01_c", "b_open_vx_k01_c", "b_mid_vx_k01_c", "b_close_vx_k01_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k01_c", "b_open_vx_k01_c", "b_mid_vx_k01_c", "b_close_vx_k01_c",)),)

class L2CancelVG5BVXK02(_Base):
    """全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k02_c"
    cols = ("b_auc_vx_k02_c", "b_open_vx_k02_c", "b_mid_vx_k02_c", "b_close_vx_k02_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k02_c", "b_open_vx_k02_c", "b_mid_vx_k02_c", "b_close_vx_k02_c",)),)

class L2CancelVG5BVXK03(_Base):
    """全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k03_c"
    cols = ("b_auc_vx_k03_c", "b_open_vx_k03_c", "b_mid_vx_k03_c", "b_close_vx_k03_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k03_c", "b_open_vx_k03_c", "b_mid_vx_k03_c", "b_close_vx_k03_c",)),)

class L2CancelVG5BVXK04(_Base):
    """全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k04_c"
    cols = ("b_auc_vx_k04_c", "b_open_vx_k04_c", "b_mid_vx_k04_c", "b_close_vx_k04_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k04_c", "b_open_vx_k04_c", "b_mid_vx_k04_c", "b_close_vx_k04_c",)),)

class L2CancelVG5BVXK05(_Base):
    """全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k05_c"
    cols = ("b_auc_vx_k05_c", "b_open_vx_k05_c", "b_mid_vx_k05_c", "b_close_vx_k05_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k05_c", "b_open_vx_k05_c", "b_mid_vx_k05_c", "b_close_vx_k05_c",)),)

class L2CancelVG5BVXK06(_Base):
    """全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k06_c"
    cols = ("b_auc_vx_k06_c", "b_open_vx_k06_c", "b_mid_vx_k06_c", "b_close_vx_k06_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k06_c", "b_open_vx_k06_c", "b_mid_vx_k06_c", "b_close_vx_k06_c",)),)

class L2CancelVG5BVXK07(_Base):
    """全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k07_c"
    cols = ("b_auc_vx_k07_c", "b_open_vx_k07_c", "b_mid_vx_k07_c", "b_close_vx_k07_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k07_c", "b_open_vx_k07_c", "b_mid_vx_k07_c", "b_close_vx_k07_c",)),)

class L2CancelVG5BVXK0ALL(_Base):
    """全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k0all_c"
    cols = ("b_auc_vx_k00_c", "b_auc_vx_k01_c", "b_auc_vx_k02_c", "b_auc_vx_k03_c", "b_auc_vx_k04_c", "b_auc_vx_k05_c", "b_auc_vx_k06_c", "b_auc_vx_k07_c", "b_auc_vx_k08_c", "b_open_vx_k00_c", "b_open_vx_k01_c", "b_open_vx_k02_c", "b_open_vx_k03_c", "b_open_vx_k04_c", "b_open_vx_k05_c", "b_open_vx_k06_c", "b_open_vx_k07_c", "b_open_vx_k08_c", "b_mid_vx_k00_c", "b_mid_vx_k01_c", "b_mid_vx_k02_c", "b_mid_vx_k03_c", "b_mid_vx_k04_c", "b_mid_vx_k05_c", "b_mid_vx_k06_c", "b_mid_vx_k07_c", "b_mid_vx_k08_c", "b_close_vx_k00_c", "b_close_vx_k01_c", "b_close_vx_k02_c", "b_close_vx_k03_c", "b_close_vx_k04_c", "b_close_vx_k05_c", "b_close_vx_k06_c", "b_close_vx_k07_c", "b_close_vx_k08_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 买单 全部撤单 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k00_c", "b_auc_vx_k01_c", "b_auc_vx_k02_c", "b_auc_vx_k03_c", "b_auc_vx_k04_c", "b_auc_vx_k05_c", "b_auc_vx_k06_c", "b_auc_vx_k07_c", "b_auc_vx_k08_c", "b_open_vx_k00_c", "b_open_vx_k01_c", "b_open_vx_k02_c", "b_open_vx_k03_c", "b_open_vx_k04_c", "b_open_vx_k05_c", "b_open_vx_k06_c", "b_open_vx_k07_c", "b_open_vx_k08_c", "b_mid_vx_k00_c", "b_mid_vx_k01_c", "b_mid_vx_k02_c", "b_mid_vx_k03_c", "b_mid_vx_k04_c", "b_mid_vx_k05_c", "b_mid_vx_k06_c", "b_mid_vx_k07_c", "b_mid_vx_k08_c", "b_close_vx_k00_c", "b_close_vx_k01_c", "b_close_vx_k02_c", "b_close_vx_k03_c", "b_close_vx_k04_c", "b_close_vx_k05_c", "b_close_vx_k06_c", "b_close_vx_k07_c", "b_close_vx_k08_c",)),)

class L2CancelVG5SVSK00(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k00_c"
    cols = ("s_auc_tiny_k00_c", "s_open_tiny_k00_c", "s_mid_tiny_k00_c", "s_close_tiny_k00_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k00_c", "s_open_tiny_k00_c", "s_mid_tiny_k00_c", "s_close_tiny_k00_c",)),)

class L2CancelVG5SVSK01(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k01_c"
    cols = ("s_auc_tiny_k01_c", "s_open_tiny_k01_c", "s_mid_tiny_k01_c", "s_close_tiny_k01_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k01_c", "s_open_tiny_k01_c", "s_mid_tiny_k01_c", "s_close_tiny_k01_c",)),)

class L2CancelVG5SVSK02(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k02_c"
    cols = ("s_auc_tiny_k02_c", "s_open_tiny_k02_c", "s_mid_tiny_k02_c", "s_close_tiny_k02_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k02_c", "s_open_tiny_k02_c", "s_mid_tiny_k02_c", "s_close_tiny_k02_c",)),)

class L2CancelVG5SVSK03(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k03_c"
    cols = ("s_auc_tiny_k03_c", "s_open_tiny_k03_c", "s_mid_tiny_k03_c", "s_close_tiny_k03_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k03_c", "s_open_tiny_k03_c", "s_mid_tiny_k03_c", "s_close_tiny_k03_c",)),)

class L2CancelVG5SVSK04(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k04_c"
    cols = ("s_auc_tiny_k04_c", "s_open_tiny_k04_c", "s_mid_tiny_k04_c", "s_close_tiny_k04_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k04_c", "s_open_tiny_k04_c", "s_mid_tiny_k04_c", "s_close_tiny_k04_c",)),)

class L2CancelVG5SVSK05(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k05_c"
    cols = ("s_auc_tiny_k05_c", "s_open_tiny_k05_c", "s_mid_tiny_k05_c", "s_close_tiny_k05_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k05_c", "s_open_tiny_k05_c", "s_mid_tiny_k05_c", "s_close_tiny_k05_c",)),)

class L2CancelVG5SVSK06(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k06_c"
    cols = ("s_auc_tiny_k06_c", "s_open_tiny_k06_c", "s_mid_tiny_k06_c", "s_close_tiny_k06_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k06_c", "s_open_tiny_k06_c", "s_mid_tiny_k06_c", "s_close_tiny_k06_c",)),)

class L2CancelVG5SVSK07(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k07_c"
    cols = ("s_auc_tiny_k07_c", "s_open_tiny_k07_c", "s_mid_tiny_k07_c", "s_close_tiny_k07_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k07_c", "s_open_tiny_k07_c", "s_mid_tiny_k07_c", "s_close_tiny_k07_c",)),)

class L2CancelVG5SVSK0ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k0all_c"
    cols = ("s_auc_tiny_k00_c", "s_auc_tiny_k01_c", "s_auc_tiny_k02_c", "s_auc_tiny_k03_c", "s_auc_tiny_k04_c", "s_auc_tiny_k05_c", "s_auc_tiny_k06_c", "s_auc_tiny_k07_c", "s_auc_tiny_k08_c", "s_open_tiny_k00_c", "s_open_tiny_k01_c", "s_open_tiny_k02_c", "s_open_tiny_k03_c", "s_open_tiny_k04_c", "s_open_tiny_k05_c", "s_open_tiny_k06_c", "s_open_tiny_k07_c", "s_open_tiny_k08_c", "s_mid_tiny_k00_c", "s_mid_tiny_k01_c", "s_mid_tiny_k02_c", "s_mid_tiny_k03_c", "s_mid_tiny_k04_c", "s_mid_tiny_k05_c", "s_mid_tiny_k06_c", "s_mid_tiny_k07_c", "s_mid_tiny_k08_c", "s_close_tiny_k00_c", "s_close_tiny_k01_c", "s_close_tiny_k02_c", "s_close_tiny_k03_c", "s_close_tiny_k04_c", "s_close_tiny_k05_c", "s_close_tiny_k06_c", "s_close_tiny_k07_c", "s_close_tiny_k08_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 卖单 全部撤单 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k00_c", "s_auc_tiny_k01_c", "s_auc_tiny_k02_c", "s_auc_tiny_k03_c", "s_auc_tiny_k04_c", "s_auc_tiny_k05_c", "s_auc_tiny_k06_c", "s_auc_tiny_k07_c", "s_auc_tiny_k08_c", "s_open_tiny_k00_c", "s_open_tiny_k01_c", "s_open_tiny_k02_c", "s_open_tiny_k03_c", "s_open_tiny_k04_c", "s_open_tiny_k05_c", "s_open_tiny_k06_c", "s_open_tiny_k07_c", "s_open_tiny_k08_c", "s_mid_tiny_k00_c", "s_mid_tiny_k01_c", "s_mid_tiny_k02_c", "s_mid_tiny_k03_c", "s_mid_tiny_k04_c", "s_mid_tiny_k05_c", "s_mid_tiny_k06_c", "s_mid_tiny_k07_c", "s_mid_tiny_k08_c", "s_close_tiny_k00_c", "s_close_tiny_k01_c", "s_close_tiny_k02_c", "s_close_tiny_k03_c", "s_close_tiny_k04_c", "s_close_tiny_k05_c", "s_close_tiny_k06_c", "s_close_tiny_k07_c", "s_close_tiny_k08_c",)),)

class L2CancelVG5SVXK00(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k00_c"
    cols = ("s_auc_vx_k00_c", "s_open_vx_k00_c", "s_mid_vx_k00_c", "s_close_vx_k00_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k00_c", "s_open_vx_k00_c", "s_mid_vx_k00_c", "s_close_vx_k00_c",)),)

class L2CancelVG5SVXK01(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k01_c"
    cols = ("s_auc_vx_k01_c", "s_open_vx_k01_c", "s_mid_vx_k01_c", "s_close_vx_k01_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k01_c", "s_open_vx_k01_c", "s_mid_vx_k01_c", "s_close_vx_k01_c",)),)

class L2CancelVG5SVXK02(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k02_c"
    cols = ("s_auc_vx_k02_c", "s_open_vx_k02_c", "s_mid_vx_k02_c", "s_close_vx_k02_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k02_c", "s_open_vx_k02_c", "s_mid_vx_k02_c", "s_close_vx_k02_c",)),)

class L2CancelVG5SVXK03(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k03_c"
    cols = ("s_auc_vx_k03_c", "s_open_vx_k03_c", "s_mid_vx_k03_c", "s_close_vx_k03_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k03_c", "s_open_vx_k03_c", "s_mid_vx_k03_c", "s_close_vx_k03_c",)),)

class L2CancelVG5SVXK04(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k04_c"
    cols = ("s_auc_vx_k04_c", "s_open_vx_k04_c", "s_mid_vx_k04_c", "s_close_vx_k04_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k04_c", "s_open_vx_k04_c", "s_mid_vx_k04_c", "s_close_vx_k04_c",)),)

class L2CancelVG5SVXK05(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k05_c"
    cols = ("s_auc_vx_k05_c", "s_open_vx_k05_c", "s_mid_vx_k05_c", "s_close_vx_k05_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k05_c", "s_open_vx_k05_c", "s_mid_vx_k05_c", "s_close_vx_k05_c",)),)

class L2CancelVG5SVXK06(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k06_c"
    cols = ("s_auc_vx_k06_c", "s_open_vx_k06_c", "s_mid_vx_k06_c", "s_close_vx_k06_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k06_c", "s_open_vx_k06_c", "s_mid_vx_k06_c", "s_close_vx_k06_c",)),)

class L2CancelVG5SVXK07(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k07_c"
    cols = ("s_auc_vx_k07_c", "s_open_vx_k07_c", "s_mid_vx_k07_c", "s_close_vx_k07_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k07_c", "s_open_vx_k07_c", "s_mid_vx_k07_c", "s_close_vx_k07_c",)),)

class L2CancelVG5SVXK0ALL(_Base):
    """全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k0all_c"
    cols = ("s_auc_vx_k00_c", "s_auc_vx_k01_c", "s_auc_vx_k02_c", "s_auc_vx_k03_c", "s_auc_vx_k04_c", "s_auc_vx_k05_c", "s_auc_vx_k06_c", "s_auc_vx_k07_c", "s_auc_vx_k08_c", "s_open_vx_k00_c", "s_open_vx_k01_c", "s_open_vx_k02_c", "s_open_vx_k03_c", "s_open_vx_k04_c", "s_open_vx_k05_c", "s_open_vx_k06_c", "s_open_vx_k07_c", "s_open_vx_k08_c", "s_mid_vx_k00_c", "s_mid_vx_k01_c", "s_mid_vx_k02_c", "s_mid_vx_k03_c", "s_mid_vx_k04_c", "s_mid_vx_k05_c", "s_mid_vx_k06_c", "s_mid_vx_k07_c", "s_mid_vx_k08_c", "s_close_vx_k00_c", "s_close_vx_k01_c", "s_close_vx_k02_c", "s_close_vx_k03_c", "s_close_vx_k04_c", "s_close_vx_k05_c", "s_close_vx_k06_c", "s_close_vx_k07_c", "s_close_vx_k08_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 卖单 全部撤单 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k00_c", "s_auc_vx_k01_c", "s_auc_vx_k02_c", "s_auc_vx_k03_c", "s_auc_vx_k04_c", "s_auc_vx_k05_c", "s_auc_vx_k06_c", "s_auc_vx_k07_c", "s_auc_vx_k08_c", "s_open_vx_k00_c", "s_open_vx_k01_c", "s_open_vx_k02_c", "s_open_vx_k03_c", "s_open_vx_k04_c", "s_open_vx_k05_c", "s_open_vx_k06_c", "s_open_vx_k07_c", "s_open_vx_k08_c", "s_mid_vx_k00_c", "s_mid_vx_k01_c", "s_mid_vx_k02_c", "s_mid_vx_k03_c", "s_mid_vx_k04_c", "s_mid_vx_k05_c", "s_mid_vx_k06_c", "s_mid_vx_k07_c", "s_mid_vx_k08_c", "s_close_vx_k00_c", "s_close_vx_k01_c", "s_close_vx_k02_c", "s_close_vx_k03_c", "s_close_vx_k04_c", "s_close_vx_k05_c", "s_close_vx_k06_c", "s_close_vx_k07_c", "s_close_vx_k08_c",)),)

class L2CancelVG5BVSK10(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k10_c"
    cols = ("b_auc_tiny_k10_c", "b_open_tiny_k10_c", "b_mid_tiny_k10_c", "b_close_tiny_k10_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k10_c", "b_open_tiny_k10_c", "b_mid_tiny_k10_c", "b_close_tiny_k10_c",)),)

class L2CancelVG5BVSK11(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k11_c"
    cols = ("b_auc_tiny_k11_c", "b_open_tiny_k11_c", "b_mid_tiny_k11_c", "b_close_tiny_k11_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k11_c", "b_open_tiny_k11_c", "b_mid_tiny_k11_c", "b_close_tiny_k11_c",)),)

class L2CancelVG5BVSK12(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k12_c"
    cols = ("b_auc_tiny_k12_c", "b_open_tiny_k12_c", "b_mid_tiny_k12_c", "b_close_tiny_k12_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k12_c", "b_open_tiny_k12_c", "b_mid_tiny_k12_c", "b_close_tiny_k12_c",)),)

class L2CancelVG5BVSK13(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k13_c"
    cols = ("b_auc_tiny_k13_c", "b_open_tiny_k13_c", "b_mid_tiny_k13_c", "b_close_tiny_k13_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k13_c", "b_open_tiny_k13_c", "b_mid_tiny_k13_c", "b_close_tiny_k13_c",)),)

class L2CancelVG5BVSK14(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k14_c"
    cols = ("b_auc_tiny_k14_c", "b_open_tiny_k14_c", "b_mid_tiny_k14_c", "b_close_tiny_k14_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k14_c", "b_open_tiny_k14_c", "b_mid_tiny_k14_c", "b_close_tiny_k14_c",)),)

class L2CancelVG5BVSK15(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k15_c"
    cols = ("b_auc_tiny_k15_c", "b_open_tiny_k15_c", "b_mid_tiny_k15_c", "b_close_tiny_k15_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k15_c", "b_open_tiny_k15_c", "b_mid_tiny_k15_c", "b_close_tiny_k15_c",)),)

class L2CancelVG5BVSK16(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k16_c"
    cols = ("b_auc_tiny_k16_c", "b_open_tiny_k16_c", "b_mid_tiny_k16_c", "b_close_tiny_k16_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k16_c", "b_open_tiny_k16_c", "b_mid_tiny_k16_c", "b_close_tiny_k16_c",)),)

class L2CancelVG5BVSK17(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k17_c"
    cols = ("b_auc_tiny_k17_c", "b_open_tiny_k17_c", "b_mid_tiny_k17_c", "b_close_tiny_k17_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k17_c", "b_open_tiny_k17_c", "b_mid_tiny_k17_c", "b_close_tiny_k17_c",)),)

class L2CancelVG5BVSK1ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k1all_c"
    cols = ("b_auc_tiny_k10_c", "b_auc_tiny_k11_c", "b_auc_tiny_k12_c", "b_auc_tiny_k13_c", "b_auc_tiny_k14_c", "b_auc_tiny_k15_c", "b_auc_tiny_k16_c", "b_auc_tiny_k17_c", "b_auc_tiny_k18_c", "b_open_tiny_k10_c", "b_open_tiny_k11_c", "b_open_tiny_k12_c", "b_open_tiny_k13_c", "b_open_tiny_k14_c", "b_open_tiny_k15_c", "b_open_tiny_k16_c", "b_open_tiny_k17_c", "b_open_tiny_k18_c", "b_mid_tiny_k10_c", "b_mid_tiny_k11_c", "b_mid_tiny_k12_c", "b_mid_tiny_k13_c", "b_mid_tiny_k14_c", "b_mid_tiny_k15_c", "b_mid_tiny_k16_c", "b_mid_tiny_k17_c", "b_mid_tiny_k18_c", "b_close_tiny_k10_c", "b_close_tiny_k11_c", "b_close_tiny_k12_c", "b_close_tiny_k13_c", "b_close_tiny_k14_c", "b_close_tiny_k15_c", "b_close_tiny_k16_c", "b_close_tiny_k17_c", "b_close_tiny_k18_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 买单 10秒–1分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k10_c", "b_auc_tiny_k11_c", "b_auc_tiny_k12_c", "b_auc_tiny_k13_c", "b_auc_tiny_k14_c", "b_auc_tiny_k15_c", "b_auc_tiny_k16_c", "b_auc_tiny_k17_c", "b_auc_tiny_k18_c", "b_open_tiny_k10_c", "b_open_tiny_k11_c", "b_open_tiny_k12_c", "b_open_tiny_k13_c", "b_open_tiny_k14_c", "b_open_tiny_k15_c", "b_open_tiny_k16_c", "b_open_tiny_k17_c", "b_open_tiny_k18_c", "b_mid_tiny_k10_c", "b_mid_tiny_k11_c", "b_mid_tiny_k12_c", "b_mid_tiny_k13_c", "b_mid_tiny_k14_c", "b_mid_tiny_k15_c", "b_mid_tiny_k16_c", "b_mid_tiny_k17_c", "b_mid_tiny_k18_c", "b_close_tiny_k10_c", "b_close_tiny_k11_c", "b_close_tiny_k12_c", "b_close_tiny_k13_c", "b_close_tiny_k14_c", "b_close_tiny_k15_c", "b_close_tiny_k16_c", "b_close_tiny_k17_c", "b_close_tiny_k18_c",)),)

class L2CancelVG5BVXK10(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k10_c"
    cols = ("b_auc_vx_k10_c", "b_open_vx_k10_c", "b_mid_vx_k10_c", "b_close_vx_k10_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k10_c", "b_open_vx_k10_c", "b_mid_vx_k10_c", "b_close_vx_k10_c",)),)

class L2CancelVG5BVXK11(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k11_c"
    cols = ("b_auc_vx_k11_c", "b_open_vx_k11_c", "b_mid_vx_k11_c", "b_close_vx_k11_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k11_c", "b_open_vx_k11_c", "b_mid_vx_k11_c", "b_close_vx_k11_c",)),)

class L2CancelVG5BVXK12(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k12_c"
    cols = ("b_auc_vx_k12_c", "b_open_vx_k12_c", "b_mid_vx_k12_c", "b_close_vx_k12_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k12_c", "b_open_vx_k12_c", "b_mid_vx_k12_c", "b_close_vx_k12_c",)),)

class L2CancelVG5BVXK13(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k13_c"
    cols = ("b_auc_vx_k13_c", "b_open_vx_k13_c", "b_mid_vx_k13_c", "b_close_vx_k13_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k13_c", "b_open_vx_k13_c", "b_mid_vx_k13_c", "b_close_vx_k13_c",)),)

class L2CancelVG5BVXK14(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k14_c"
    cols = ("b_auc_vx_k14_c", "b_open_vx_k14_c", "b_mid_vx_k14_c", "b_close_vx_k14_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k14_c", "b_open_vx_k14_c", "b_mid_vx_k14_c", "b_close_vx_k14_c",)),)

class L2CancelVG5BVXK15(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k15_c"
    cols = ("b_auc_vx_k15_c", "b_open_vx_k15_c", "b_mid_vx_k15_c", "b_close_vx_k15_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k15_c", "b_open_vx_k15_c", "b_mid_vx_k15_c", "b_close_vx_k15_c",)),)

class L2CancelVG5BVXK16(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k16_c"
    cols = ("b_auc_vx_k16_c", "b_open_vx_k16_c", "b_mid_vx_k16_c", "b_close_vx_k16_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k16_c", "b_open_vx_k16_c", "b_mid_vx_k16_c", "b_close_vx_k16_c",)),)

class L2CancelVG5BVXK17(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k17_c"
    cols = ("b_auc_vx_k17_c", "b_open_vx_k17_c", "b_mid_vx_k17_c", "b_close_vx_k17_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k17_c", "b_open_vx_k17_c", "b_mid_vx_k17_c", "b_close_vx_k17_c",)),)

class L2CancelVG5BVXK1ALL(_Base):
    """全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k1all_c"
    cols = ("b_auc_vx_k10_c", "b_auc_vx_k11_c", "b_auc_vx_k12_c", "b_auc_vx_k13_c", "b_auc_vx_k14_c", "b_auc_vx_k15_c", "b_auc_vx_k16_c", "b_auc_vx_k17_c", "b_auc_vx_k18_c", "b_open_vx_k10_c", "b_open_vx_k11_c", "b_open_vx_k12_c", "b_open_vx_k13_c", "b_open_vx_k14_c", "b_open_vx_k15_c", "b_open_vx_k16_c", "b_open_vx_k17_c", "b_open_vx_k18_c", "b_mid_vx_k10_c", "b_mid_vx_k11_c", "b_mid_vx_k12_c", "b_mid_vx_k13_c", "b_mid_vx_k14_c", "b_mid_vx_k15_c", "b_mid_vx_k16_c", "b_mid_vx_k17_c", "b_mid_vx_k18_c", "b_close_vx_k10_c", "b_close_vx_k11_c", "b_close_vx_k12_c", "b_close_vx_k13_c", "b_close_vx_k14_c", "b_close_vx_k15_c", "b_close_vx_k16_c", "b_close_vx_k17_c", "b_close_vx_k18_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 买单 10秒–1分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k10_c", "b_auc_vx_k11_c", "b_auc_vx_k12_c", "b_auc_vx_k13_c", "b_auc_vx_k14_c", "b_auc_vx_k15_c", "b_auc_vx_k16_c", "b_auc_vx_k17_c", "b_auc_vx_k18_c", "b_open_vx_k10_c", "b_open_vx_k11_c", "b_open_vx_k12_c", "b_open_vx_k13_c", "b_open_vx_k14_c", "b_open_vx_k15_c", "b_open_vx_k16_c", "b_open_vx_k17_c", "b_open_vx_k18_c", "b_mid_vx_k10_c", "b_mid_vx_k11_c", "b_mid_vx_k12_c", "b_mid_vx_k13_c", "b_mid_vx_k14_c", "b_mid_vx_k15_c", "b_mid_vx_k16_c", "b_mid_vx_k17_c", "b_mid_vx_k18_c", "b_close_vx_k10_c", "b_close_vx_k11_c", "b_close_vx_k12_c", "b_close_vx_k13_c", "b_close_vx_k14_c", "b_close_vx_k15_c", "b_close_vx_k16_c", "b_close_vx_k17_c", "b_close_vx_k18_c",)),)

class L2CancelVG5SVSK10(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k10_c"
    cols = ("s_auc_tiny_k10_c", "s_open_tiny_k10_c", "s_mid_tiny_k10_c", "s_close_tiny_k10_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k10_c", "s_open_tiny_k10_c", "s_mid_tiny_k10_c", "s_close_tiny_k10_c",)),)

class L2CancelVG5SVSK11(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k11_c"
    cols = ("s_auc_tiny_k11_c", "s_open_tiny_k11_c", "s_mid_tiny_k11_c", "s_close_tiny_k11_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k11_c", "s_open_tiny_k11_c", "s_mid_tiny_k11_c", "s_close_tiny_k11_c",)),)

class L2CancelVG5SVSK12(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k12_c"
    cols = ("s_auc_tiny_k12_c", "s_open_tiny_k12_c", "s_mid_tiny_k12_c", "s_close_tiny_k12_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k12_c", "s_open_tiny_k12_c", "s_mid_tiny_k12_c", "s_close_tiny_k12_c",)),)

class L2CancelVG5SVSK13(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k13_c"
    cols = ("s_auc_tiny_k13_c", "s_open_tiny_k13_c", "s_mid_tiny_k13_c", "s_close_tiny_k13_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k13_c", "s_open_tiny_k13_c", "s_mid_tiny_k13_c", "s_close_tiny_k13_c",)),)

class L2CancelVG5SVSK14(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k14_c"
    cols = ("s_auc_tiny_k14_c", "s_open_tiny_k14_c", "s_mid_tiny_k14_c", "s_close_tiny_k14_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k14_c", "s_open_tiny_k14_c", "s_mid_tiny_k14_c", "s_close_tiny_k14_c",)),)

class L2CancelVG5SVSK15(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k15_c"
    cols = ("s_auc_tiny_k15_c", "s_open_tiny_k15_c", "s_mid_tiny_k15_c", "s_close_tiny_k15_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k15_c", "s_open_tiny_k15_c", "s_mid_tiny_k15_c", "s_close_tiny_k15_c",)),)

class L2CancelVG5SVSK16(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k16_c"
    cols = ("s_auc_tiny_k16_c", "s_open_tiny_k16_c", "s_mid_tiny_k16_c", "s_close_tiny_k16_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k16_c", "s_open_tiny_k16_c", "s_mid_tiny_k16_c", "s_close_tiny_k16_c",)),)

class L2CancelVG5SVSK17(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k17_c"
    cols = ("s_auc_tiny_k17_c", "s_open_tiny_k17_c", "s_mid_tiny_k17_c", "s_close_tiny_k17_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k17_c", "s_open_tiny_k17_c", "s_mid_tiny_k17_c", "s_close_tiny_k17_c",)),)

class L2CancelVG5SVSK1ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k1all_c"
    cols = ("s_auc_tiny_k10_c", "s_auc_tiny_k11_c", "s_auc_tiny_k12_c", "s_auc_tiny_k13_c", "s_auc_tiny_k14_c", "s_auc_tiny_k15_c", "s_auc_tiny_k16_c", "s_auc_tiny_k17_c", "s_auc_tiny_k18_c", "s_open_tiny_k10_c", "s_open_tiny_k11_c", "s_open_tiny_k12_c", "s_open_tiny_k13_c", "s_open_tiny_k14_c", "s_open_tiny_k15_c", "s_open_tiny_k16_c", "s_open_tiny_k17_c", "s_open_tiny_k18_c", "s_mid_tiny_k10_c", "s_mid_tiny_k11_c", "s_mid_tiny_k12_c", "s_mid_tiny_k13_c", "s_mid_tiny_k14_c", "s_mid_tiny_k15_c", "s_mid_tiny_k16_c", "s_mid_tiny_k17_c", "s_mid_tiny_k18_c", "s_close_tiny_k10_c", "s_close_tiny_k11_c", "s_close_tiny_k12_c", "s_close_tiny_k13_c", "s_close_tiny_k14_c", "s_close_tiny_k15_c", "s_close_tiny_k16_c", "s_close_tiny_k17_c", "s_close_tiny_k18_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 卖单 10秒–1分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k10_c", "s_auc_tiny_k11_c", "s_auc_tiny_k12_c", "s_auc_tiny_k13_c", "s_auc_tiny_k14_c", "s_auc_tiny_k15_c", "s_auc_tiny_k16_c", "s_auc_tiny_k17_c", "s_auc_tiny_k18_c", "s_open_tiny_k10_c", "s_open_tiny_k11_c", "s_open_tiny_k12_c", "s_open_tiny_k13_c", "s_open_tiny_k14_c", "s_open_tiny_k15_c", "s_open_tiny_k16_c", "s_open_tiny_k17_c", "s_open_tiny_k18_c", "s_mid_tiny_k10_c", "s_mid_tiny_k11_c", "s_mid_tiny_k12_c", "s_mid_tiny_k13_c", "s_mid_tiny_k14_c", "s_mid_tiny_k15_c", "s_mid_tiny_k16_c", "s_mid_tiny_k17_c", "s_mid_tiny_k18_c", "s_close_tiny_k10_c", "s_close_tiny_k11_c", "s_close_tiny_k12_c", "s_close_tiny_k13_c", "s_close_tiny_k14_c", "s_close_tiny_k15_c", "s_close_tiny_k16_c", "s_close_tiny_k17_c", "s_close_tiny_k18_c",)),)

class L2CancelVG5SVXK10(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k10_c"
    cols = ("s_auc_vx_k10_c", "s_open_vx_k10_c", "s_mid_vx_k10_c", "s_close_vx_k10_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k10_c", "s_open_vx_k10_c", "s_mid_vx_k10_c", "s_close_vx_k10_c",)),)

class L2CancelVG5SVXK11(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k11_c"
    cols = ("s_auc_vx_k11_c", "s_open_vx_k11_c", "s_mid_vx_k11_c", "s_close_vx_k11_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k11_c", "s_open_vx_k11_c", "s_mid_vx_k11_c", "s_close_vx_k11_c",)),)

class L2CancelVG5SVXK12(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k12_c"
    cols = ("s_auc_vx_k12_c", "s_open_vx_k12_c", "s_mid_vx_k12_c", "s_close_vx_k12_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k12_c", "s_open_vx_k12_c", "s_mid_vx_k12_c", "s_close_vx_k12_c",)),)

class L2CancelVG5SVXK13(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k13_c"
    cols = ("s_auc_vx_k13_c", "s_open_vx_k13_c", "s_mid_vx_k13_c", "s_close_vx_k13_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k13_c", "s_open_vx_k13_c", "s_mid_vx_k13_c", "s_close_vx_k13_c",)),)

class L2CancelVG5SVXK14(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k14_c"
    cols = ("s_auc_vx_k14_c", "s_open_vx_k14_c", "s_mid_vx_k14_c", "s_close_vx_k14_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k14_c", "s_open_vx_k14_c", "s_mid_vx_k14_c", "s_close_vx_k14_c",)),)

class L2CancelVG5SVXK15(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k15_c"
    cols = ("s_auc_vx_k15_c", "s_open_vx_k15_c", "s_mid_vx_k15_c", "s_close_vx_k15_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k15_c", "s_open_vx_k15_c", "s_mid_vx_k15_c", "s_close_vx_k15_c",)),)

class L2CancelVG5SVXK16(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k16_c"
    cols = ("s_auc_vx_k16_c", "s_open_vx_k16_c", "s_mid_vx_k16_c", "s_close_vx_k16_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k16_c", "s_open_vx_k16_c", "s_mid_vx_k16_c", "s_close_vx_k16_c",)),)

class L2CancelVG5SVXK17(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k17_c"
    cols = ("s_auc_vx_k17_c", "s_open_vx_k17_c", "s_mid_vx_k17_c", "s_close_vx_k17_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k17_c", "s_open_vx_k17_c", "s_mid_vx_k17_c", "s_close_vx_k17_c",)),)

class L2CancelVG5SVXK1ALL(_Base):
    """全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k1all_c"
    cols = ("s_auc_vx_k10_c", "s_auc_vx_k11_c", "s_auc_vx_k12_c", "s_auc_vx_k13_c", "s_auc_vx_k14_c", "s_auc_vx_k15_c", "s_auc_vx_k16_c", "s_auc_vx_k17_c", "s_auc_vx_k18_c", "s_open_vx_k10_c", "s_open_vx_k11_c", "s_open_vx_k12_c", "s_open_vx_k13_c", "s_open_vx_k14_c", "s_open_vx_k15_c", "s_open_vx_k16_c", "s_open_vx_k17_c", "s_open_vx_k18_c", "s_mid_vx_k10_c", "s_mid_vx_k11_c", "s_mid_vx_k12_c", "s_mid_vx_k13_c", "s_mid_vx_k14_c", "s_mid_vx_k15_c", "s_mid_vx_k16_c", "s_mid_vx_k17_c", "s_mid_vx_k18_c", "s_close_vx_k10_c", "s_close_vx_k11_c", "s_close_vx_k12_c", "s_close_vx_k13_c", "s_close_vx_k14_c", "s_close_vx_k15_c", "s_close_vx_k16_c", "s_close_vx_k17_c", "s_close_vx_k18_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 卖单 10秒–1分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k10_c", "s_auc_vx_k11_c", "s_auc_vx_k12_c", "s_auc_vx_k13_c", "s_auc_vx_k14_c", "s_auc_vx_k15_c", "s_auc_vx_k16_c", "s_auc_vx_k17_c", "s_auc_vx_k18_c", "s_open_vx_k10_c", "s_open_vx_k11_c", "s_open_vx_k12_c", "s_open_vx_k13_c", "s_open_vx_k14_c", "s_open_vx_k15_c", "s_open_vx_k16_c", "s_open_vx_k17_c", "s_open_vx_k18_c", "s_mid_vx_k10_c", "s_mid_vx_k11_c", "s_mid_vx_k12_c", "s_mid_vx_k13_c", "s_mid_vx_k14_c", "s_mid_vx_k15_c", "s_mid_vx_k16_c", "s_mid_vx_k17_c", "s_mid_vx_k18_c", "s_close_vx_k10_c", "s_close_vx_k11_c", "s_close_vx_k12_c", "s_close_vx_k13_c", "s_close_vx_k14_c", "s_close_vx_k15_c", "s_close_vx_k16_c", "s_close_vx_k17_c", "s_close_vx_k18_c",)),)

class L2CancelVG5BVSK20(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k20_c"
    cols = ("b_auc_tiny_k20_c", "b_open_tiny_k20_c", "b_mid_tiny_k20_c", "b_close_tiny_k20_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k20_c", "b_open_tiny_k20_c", "b_mid_tiny_k20_c", "b_close_tiny_k20_c",)),)

class L2CancelVG5BVSK21(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k21_c"
    cols = ("b_auc_tiny_k21_c", "b_open_tiny_k21_c", "b_mid_tiny_k21_c", "b_close_tiny_k21_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k21_c", "b_open_tiny_k21_c", "b_mid_tiny_k21_c", "b_close_tiny_k21_c",)),)

class L2CancelVG5BVSK22(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k22_c"
    cols = ("b_auc_tiny_k22_c", "b_open_tiny_k22_c", "b_mid_tiny_k22_c", "b_close_tiny_k22_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k22_c", "b_open_tiny_k22_c", "b_mid_tiny_k22_c", "b_close_tiny_k22_c",)),)

class L2CancelVG5BVSK23(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k23_c"
    cols = ("b_auc_tiny_k23_c", "b_open_tiny_k23_c", "b_mid_tiny_k23_c", "b_close_tiny_k23_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k23_c", "b_open_tiny_k23_c", "b_mid_tiny_k23_c", "b_close_tiny_k23_c",)),)

class L2CancelVG5BVSK24(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k24_c"
    cols = ("b_auc_tiny_k24_c", "b_open_tiny_k24_c", "b_mid_tiny_k24_c", "b_close_tiny_k24_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k24_c", "b_open_tiny_k24_c", "b_mid_tiny_k24_c", "b_close_tiny_k24_c",)),)

class L2CancelVG5BVSK25(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k25_c"
    cols = ("b_auc_tiny_k25_c", "b_open_tiny_k25_c", "b_mid_tiny_k25_c", "b_close_tiny_k25_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k25_c", "b_open_tiny_k25_c", "b_mid_tiny_k25_c", "b_close_tiny_k25_c",)),)

class L2CancelVG5BVSK26(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k26_c"
    cols = ("b_auc_tiny_k26_c", "b_open_tiny_k26_c", "b_mid_tiny_k26_c", "b_close_tiny_k26_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k26_c", "b_open_tiny_k26_c", "b_mid_tiny_k26_c", "b_close_tiny_k26_c",)),)

class L2CancelVG5BVSK27(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k27_c"
    cols = ("b_auc_tiny_k27_c", "b_open_tiny_k27_c", "b_mid_tiny_k27_c", "b_close_tiny_k27_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k27_c", "b_open_tiny_k27_c", "b_mid_tiny_k27_c", "b_close_tiny_k27_c",)),)

class L2CancelVG5BVSK2ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k2all_c"
    cols = ("b_auc_tiny_k20_c", "b_auc_tiny_k21_c", "b_auc_tiny_k22_c", "b_auc_tiny_k23_c", "b_auc_tiny_k24_c", "b_auc_tiny_k25_c", "b_auc_tiny_k26_c", "b_auc_tiny_k27_c", "b_auc_tiny_k28_c", "b_open_tiny_k20_c", "b_open_tiny_k21_c", "b_open_tiny_k22_c", "b_open_tiny_k23_c", "b_open_tiny_k24_c", "b_open_tiny_k25_c", "b_open_tiny_k26_c", "b_open_tiny_k27_c", "b_open_tiny_k28_c", "b_mid_tiny_k20_c", "b_mid_tiny_k21_c", "b_mid_tiny_k22_c", "b_mid_tiny_k23_c", "b_mid_tiny_k24_c", "b_mid_tiny_k25_c", "b_mid_tiny_k26_c", "b_mid_tiny_k27_c", "b_mid_tiny_k28_c", "b_close_tiny_k20_c", "b_close_tiny_k21_c", "b_close_tiny_k22_c", "b_close_tiny_k23_c", "b_close_tiny_k24_c", "b_close_tiny_k25_c", "b_close_tiny_k26_c", "b_close_tiny_k27_c", "b_close_tiny_k28_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 买单 1–5分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k20_c", "b_auc_tiny_k21_c", "b_auc_tiny_k22_c", "b_auc_tiny_k23_c", "b_auc_tiny_k24_c", "b_auc_tiny_k25_c", "b_auc_tiny_k26_c", "b_auc_tiny_k27_c", "b_auc_tiny_k28_c", "b_open_tiny_k20_c", "b_open_tiny_k21_c", "b_open_tiny_k22_c", "b_open_tiny_k23_c", "b_open_tiny_k24_c", "b_open_tiny_k25_c", "b_open_tiny_k26_c", "b_open_tiny_k27_c", "b_open_tiny_k28_c", "b_mid_tiny_k20_c", "b_mid_tiny_k21_c", "b_mid_tiny_k22_c", "b_mid_tiny_k23_c", "b_mid_tiny_k24_c", "b_mid_tiny_k25_c", "b_mid_tiny_k26_c", "b_mid_tiny_k27_c", "b_mid_tiny_k28_c", "b_close_tiny_k20_c", "b_close_tiny_k21_c", "b_close_tiny_k22_c", "b_close_tiny_k23_c", "b_close_tiny_k24_c", "b_close_tiny_k25_c", "b_close_tiny_k26_c", "b_close_tiny_k27_c", "b_close_tiny_k28_c",)),)

class L2CancelVG5BVXK20(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k20_c"
    cols = ("b_auc_vx_k20_c", "b_open_vx_k20_c", "b_mid_vx_k20_c", "b_close_vx_k20_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k20_c", "b_open_vx_k20_c", "b_mid_vx_k20_c", "b_close_vx_k20_c",)),)

class L2CancelVG5BVXK21(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k21_c"
    cols = ("b_auc_vx_k21_c", "b_open_vx_k21_c", "b_mid_vx_k21_c", "b_close_vx_k21_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k21_c", "b_open_vx_k21_c", "b_mid_vx_k21_c", "b_close_vx_k21_c",)),)

class L2CancelVG5BVXK22(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k22_c"
    cols = ("b_auc_vx_k22_c", "b_open_vx_k22_c", "b_mid_vx_k22_c", "b_close_vx_k22_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k22_c", "b_open_vx_k22_c", "b_mid_vx_k22_c", "b_close_vx_k22_c",)),)

class L2CancelVG5BVXK23(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k23_c"
    cols = ("b_auc_vx_k23_c", "b_open_vx_k23_c", "b_mid_vx_k23_c", "b_close_vx_k23_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k23_c", "b_open_vx_k23_c", "b_mid_vx_k23_c", "b_close_vx_k23_c",)),)

class L2CancelVG5BVXK24(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k24_c"
    cols = ("b_auc_vx_k24_c", "b_open_vx_k24_c", "b_mid_vx_k24_c", "b_close_vx_k24_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k24_c", "b_open_vx_k24_c", "b_mid_vx_k24_c", "b_close_vx_k24_c",)),)

class L2CancelVG5BVXK25(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k25_c"
    cols = ("b_auc_vx_k25_c", "b_open_vx_k25_c", "b_mid_vx_k25_c", "b_close_vx_k25_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k25_c", "b_open_vx_k25_c", "b_mid_vx_k25_c", "b_close_vx_k25_c",)),)

class L2CancelVG5BVXK26(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k26_c"
    cols = ("b_auc_vx_k26_c", "b_open_vx_k26_c", "b_mid_vx_k26_c", "b_close_vx_k26_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k26_c", "b_open_vx_k26_c", "b_mid_vx_k26_c", "b_close_vx_k26_c",)),)

class L2CancelVG5BVXK27(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k27_c"
    cols = ("b_auc_vx_k27_c", "b_open_vx_k27_c", "b_mid_vx_k27_c", "b_close_vx_k27_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k27_c", "b_open_vx_k27_c", "b_mid_vx_k27_c", "b_close_vx_k27_c",)),)

class L2CancelVG5BVXK2ALL(_Base):
    """全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k2all_c"
    cols = ("b_auc_vx_k20_c", "b_auc_vx_k21_c", "b_auc_vx_k22_c", "b_auc_vx_k23_c", "b_auc_vx_k24_c", "b_auc_vx_k25_c", "b_auc_vx_k26_c", "b_auc_vx_k27_c", "b_auc_vx_k28_c", "b_open_vx_k20_c", "b_open_vx_k21_c", "b_open_vx_k22_c", "b_open_vx_k23_c", "b_open_vx_k24_c", "b_open_vx_k25_c", "b_open_vx_k26_c", "b_open_vx_k27_c", "b_open_vx_k28_c", "b_mid_vx_k20_c", "b_mid_vx_k21_c", "b_mid_vx_k22_c", "b_mid_vx_k23_c", "b_mid_vx_k24_c", "b_mid_vx_k25_c", "b_mid_vx_k26_c", "b_mid_vx_k27_c", "b_mid_vx_k28_c", "b_close_vx_k20_c", "b_close_vx_k21_c", "b_close_vx_k22_c", "b_close_vx_k23_c", "b_close_vx_k24_c", "b_close_vx_k25_c", "b_close_vx_k26_c", "b_close_vx_k27_c", "b_close_vx_k28_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 买单 1–5分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k20_c", "b_auc_vx_k21_c", "b_auc_vx_k22_c", "b_auc_vx_k23_c", "b_auc_vx_k24_c", "b_auc_vx_k25_c", "b_auc_vx_k26_c", "b_auc_vx_k27_c", "b_auc_vx_k28_c", "b_open_vx_k20_c", "b_open_vx_k21_c", "b_open_vx_k22_c", "b_open_vx_k23_c", "b_open_vx_k24_c", "b_open_vx_k25_c", "b_open_vx_k26_c", "b_open_vx_k27_c", "b_open_vx_k28_c", "b_mid_vx_k20_c", "b_mid_vx_k21_c", "b_mid_vx_k22_c", "b_mid_vx_k23_c", "b_mid_vx_k24_c", "b_mid_vx_k25_c", "b_mid_vx_k26_c", "b_mid_vx_k27_c", "b_mid_vx_k28_c", "b_close_vx_k20_c", "b_close_vx_k21_c", "b_close_vx_k22_c", "b_close_vx_k23_c", "b_close_vx_k24_c", "b_close_vx_k25_c", "b_close_vx_k26_c", "b_close_vx_k27_c", "b_close_vx_k28_c",)),)

class L2CancelVG5SVSK20(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k20_c"
    cols = ("s_auc_tiny_k20_c", "s_open_tiny_k20_c", "s_mid_tiny_k20_c", "s_close_tiny_k20_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k20_c", "s_open_tiny_k20_c", "s_mid_tiny_k20_c", "s_close_tiny_k20_c",)),)

class L2CancelVG5SVSK21(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k21_c"
    cols = ("s_auc_tiny_k21_c", "s_open_tiny_k21_c", "s_mid_tiny_k21_c", "s_close_tiny_k21_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k21_c", "s_open_tiny_k21_c", "s_mid_tiny_k21_c", "s_close_tiny_k21_c",)),)

class L2CancelVG5SVSK22(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k22_c"
    cols = ("s_auc_tiny_k22_c", "s_open_tiny_k22_c", "s_mid_tiny_k22_c", "s_close_tiny_k22_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k22_c", "s_open_tiny_k22_c", "s_mid_tiny_k22_c", "s_close_tiny_k22_c",)),)

class L2CancelVG5SVSK23(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k23_c"
    cols = ("s_auc_tiny_k23_c", "s_open_tiny_k23_c", "s_mid_tiny_k23_c", "s_close_tiny_k23_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k23_c", "s_open_tiny_k23_c", "s_mid_tiny_k23_c", "s_close_tiny_k23_c",)),)

class L2CancelVG5SVSK24(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k24_c"
    cols = ("s_auc_tiny_k24_c", "s_open_tiny_k24_c", "s_mid_tiny_k24_c", "s_close_tiny_k24_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k24_c", "s_open_tiny_k24_c", "s_mid_tiny_k24_c", "s_close_tiny_k24_c",)),)

class L2CancelVG5SVSK25(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k25_c"
    cols = ("s_auc_tiny_k25_c", "s_open_tiny_k25_c", "s_mid_tiny_k25_c", "s_close_tiny_k25_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k25_c", "s_open_tiny_k25_c", "s_mid_tiny_k25_c", "s_close_tiny_k25_c",)),)

class L2CancelVG5SVSK26(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k26_c"
    cols = ("s_auc_tiny_k26_c", "s_open_tiny_k26_c", "s_mid_tiny_k26_c", "s_close_tiny_k26_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k26_c", "s_open_tiny_k26_c", "s_mid_tiny_k26_c", "s_close_tiny_k26_c",)),)

class L2CancelVG5SVSK27(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k27_c"
    cols = ("s_auc_tiny_k27_c", "s_open_tiny_k27_c", "s_mid_tiny_k27_c", "s_close_tiny_k27_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k27_c", "s_open_tiny_k27_c", "s_mid_tiny_k27_c", "s_close_tiny_k27_c",)),)

class L2CancelVG5SVSK2ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k2all_c"
    cols = ("s_auc_tiny_k20_c", "s_auc_tiny_k21_c", "s_auc_tiny_k22_c", "s_auc_tiny_k23_c", "s_auc_tiny_k24_c", "s_auc_tiny_k25_c", "s_auc_tiny_k26_c", "s_auc_tiny_k27_c", "s_auc_tiny_k28_c", "s_open_tiny_k20_c", "s_open_tiny_k21_c", "s_open_tiny_k22_c", "s_open_tiny_k23_c", "s_open_tiny_k24_c", "s_open_tiny_k25_c", "s_open_tiny_k26_c", "s_open_tiny_k27_c", "s_open_tiny_k28_c", "s_mid_tiny_k20_c", "s_mid_tiny_k21_c", "s_mid_tiny_k22_c", "s_mid_tiny_k23_c", "s_mid_tiny_k24_c", "s_mid_tiny_k25_c", "s_mid_tiny_k26_c", "s_mid_tiny_k27_c", "s_mid_tiny_k28_c", "s_close_tiny_k20_c", "s_close_tiny_k21_c", "s_close_tiny_k22_c", "s_close_tiny_k23_c", "s_close_tiny_k24_c", "s_close_tiny_k25_c", "s_close_tiny_k26_c", "s_close_tiny_k27_c", "s_close_tiny_k28_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 卖单 1–5分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k20_c", "s_auc_tiny_k21_c", "s_auc_tiny_k22_c", "s_auc_tiny_k23_c", "s_auc_tiny_k24_c", "s_auc_tiny_k25_c", "s_auc_tiny_k26_c", "s_auc_tiny_k27_c", "s_auc_tiny_k28_c", "s_open_tiny_k20_c", "s_open_tiny_k21_c", "s_open_tiny_k22_c", "s_open_tiny_k23_c", "s_open_tiny_k24_c", "s_open_tiny_k25_c", "s_open_tiny_k26_c", "s_open_tiny_k27_c", "s_open_tiny_k28_c", "s_mid_tiny_k20_c", "s_mid_tiny_k21_c", "s_mid_tiny_k22_c", "s_mid_tiny_k23_c", "s_mid_tiny_k24_c", "s_mid_tiny_k25_c", "s_mid_tiny_k26_c", "s_mid_tiny_k27_c", "s_mid_tiny_k28_c", "s_close_tiny_k20_c", "s_close_tiny_k21_c", "s_close_tiny_k22_c", "s_close_tiny_k23_c", "s_close_tiny_k24_c", "s_close_tiny_k25_c", "s_close_tiny_k26_c", "s_close_tiny_k27_c", "s_close_tiny_k28_c",)),)

class L2CancelVG5SVXK20(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k20_c"
    cols = ("s_auc_vx_k20_c", "s_open_vx_k20_c", "s_mid_vx_k20_c", "s_close_vx_k20_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k20_c", "s_open_vx_k20_c", "s_mid_vx_k20_c", "s_close_vx_k20_c",)),)

class L2CancelVG5SVXK21(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k21_c"
    cols = ("s_auc_vx_k21_c", "s_open_vx_k21_c", "s_mid_vx_k21_c", "s_close_vx_k21_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k21_c", "s_open_vx_k21_c", "s_mid_vx_k21_c", "s_close_vx_k21_c",)),)

class L2CancelVG5SVXK22(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k22_c"
    cols = ("s_auc_vx_k22_c", "s_open_vx_k22_c", "s_mid_vx_k22_c", "s_close_vx_k22_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k22_c", "s_open_vx_k22_c", "s_mid_vx_k22_c", "s_close_vx_k22_c",)),)

class L2CancelVG5SVXK23(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k23_c"
    cols = ("s_auc_vx_k23_c", "s_open_vx_k23_c", "s_mid_vx_k23_c", "s_close_vx_k23_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k23_c", "s_open_vx_k23_c", "s_mid_vx_k23_c", "s_close_vx_k23_c",)),)

class L2CancelVG5SVXK24(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k24_c"
    cols = ("s_auc_vx_k24_c", "s_open_vx_k24_c", "s_mid_vx_k24_c", "s_close_vx_k24_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k24_c", "s_open_vx_k24_c", "s_mid_vx_k24_c", "s_close_vx_k24_c",)),)

class L2CancelVG5SVXK25(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k25_c"
    cols = ("s_auc_vx_k25_c", "s_open_vx_k25_c", "s_mid_vx_k25_c", "s_close_vx_k25_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k25_c", "s_open_vx_k25_c", "s_mid_vx_k25_c", "s_close_vx_k25_c",)),)

class L2CancelVG5SVXK26(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k26_c"
    cols = ("s_auc_vx_k26_c", "s_open_vx_k26_c", "s_mid_vx_k26_c", "s_close_vx_k26_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k26_c", "s_open_vx_k26_c", "s_mid_vx_k26_c", "s_close_vx_k26_c",)),)

class L2CancelVG5SVXK27(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k27_c"
    cols = ("s_auc_vx_k27_c", "s_open_vx_k27_c", "s_mid_vx_k27_c", "s_close_vx_k27_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k27_c", "s_open_vx_k27_c", "s_mid_vx_k27_c", "s_close_vx_k27_c",)),)

class L2CancelVG5SVXK2ALL(_Base):
    """全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k2all_c"
    cols = ("s_auc_vx_k20_c", "s_auc_vx_k21_c", "s_auc_vx_k22_c", "s_auc_vx_k23_c", "s_auc_vx_k24_c", "s_auc_vx_k25_c", "s_auc_vx_k26_c", "s_auc_vx_k27_c", "s_auc_vx_k28_c", "s_open_vx_k20_c", "s_open_vx_k21_c", "s_open_vx_k22_c", "s_open_vx_k23_c", "s_open_vx_k24_c", "s_open_vx_k25_c", "s_open_vx_k26_c", "s_open_vx_k27_c", "s_open_vx_k28_c", "s_mid_vx_k20_c", "s_mid_vx_k21_c", "s_mid_vx_k22_c", "s_mid_vx_k23_c", "s_mid_vx_k24_c", "s_mid_vx_k25_c", "s_mid_vx_k26_c", "s_mid_vx_k27_c", "s_mid_vx_k28_c", "s_close_vx_k20_c", "s_close_vx_k21_c", "s_close_vx_k22_c", "s_close_vx_k23_c", "s_close_vx_k24_c", "s_close_vx_k25_c", "s_close_vx_k26_c", "s_close_vx_k27_c", "s_close_vx_k28_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 卖单 1–5分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k20_c", "s_auc_vx_k21_c", "s_auc_vx_k22_c", "s_auc_vx_k23_c", "s_auc_vx_k24_c", "s_auc_vx_k25_c", "s_auc_vx_k26_c", "s_auc_vx_k27_c", "s_auc_vx_k28_c", "s_open_vx_k20_c", "s_open_vx_k21_c", "s_open_vx_k22_c", "s_open_vx_k23_c", "s_open_vx_k24_c", "s_open_vx_k25_c", "s_open_vx_k26_c", "s_open_vx_k27_c", "s_open_vx_k28_c", "s_mid_vx_k20_c", "s_mid_vx_k21_c", "s_mid_vx_k22_c", "s_mid_vx_k23_c", "s_mid_vx_k24_c", "s_mid_vx_k25_c", "s_mid_vx_k26_c", "s_mid_vx_k27_c", "s_mid_vx_k28_c", "s_close_vx_k20_c", "s_close_vx_k21_c", "s_close_vx_k22_c", "s_close_vx_k23_c", "s_close_vx_k24_c", "s_close_vx_k25_c", "s_close_vx_k26_c", "s_close_vx_k27_c", "s_close_vx_k28_c",)),)

class L2CancelVG5BVSK30(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k30_c"
    cols = ("b_auc_tiny_k30_c", "b_open_tiny_k30_c", "b_mid_tiny_k30_c", "b_close_tiny_k30_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k30_c", "b_open_tiny_k30_c", "b_mid_tiny_k30_c", "b_close_tiny_k30_c",)),)

class L2CancelVG5BVSK31(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k31_c"
    cols = ("b_auc_tiny_k31_c", "b_open_tiny_k31_c", "b_mid_tiny_k31_c", "b_close_tiny_k31_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k31_c", "b_open_tiny_k31_c", "b_mid_tiny_k31_c", "b_close_tiny_k31_c",)),)

class L2CancelVG5BVSK32(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k32_c"
    cols = ("b_auc_tiny_k32_c", "b_open_tiny_k32_c", "b_mid_tiny_k32_c", "b_close_tiny_k32_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k32_c", "b_open_tiny_k32_c", "b_mid_tiny_k32_c", "b_close_tiny_k32_c",)),)

class L2CancelVG5BVSK33(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k33_c"
    cols = ("b_auc_tiny_k33_c", "b_open_tiny_k33_c", "b_mid_tiny_k33_c", "b_close_tiny_k33_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k33_c", "b_open_tiny_k33_c", "b_mid_tiny_k33_c", "b_close_tiny_k33_c",)),)

class L2CancelVG5BVSK34(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k34_c"
    cols = ("b_auc_tiny_k34_c", "b_open_tiny_k34_c", "b_mid_tiny_k34_c", "b_close_tiny_k34_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k34_c", "b_open_tiny_k34_c", "b_mid_tiny_k34_c", "b_close_tiny_k34_c",)),)

class L2CancelVG5BVSK35(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k35_c"
    cols = ("b_auc_tiny_k35_c", "b_open_tiny_k35_c", "b_mid_tiny_k35_c", "b_close_tiny_k35_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k35_c", "b_open_tiny_k35_c", "b_mid_tiny_k35_c", "b_close_tiny_k35_c",)),)

class L2CancelVG5BVSK36(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k36_c"
    cols = ("b_auc_tiny_k36_c", "b_open_tiny_k36_c", "b_mid_tiny_k36_c", "b_close_tiny_k36_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k36_c", "b_open_tiny_k36_c", "b_mid_tiny_k36_c", "b_close_tiny_k36_c",)),)

class L2CancelVG5BVSK37(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k37_c"
    cols = ("b_auc_tiny_k37_c", "b_open_tiny_k37_c", "b_mid_tiny_k37_c", "b_close_tiny_k37_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k37_c", "b_open_tiny_k37_c", "b_mid_tiny_k37_c", "b_close_tiny_k37_c",)),)

class L2CancelVG5BVSK3ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vs_k3all_c"
    cols = ("b_auc_tiny_k30_c", "b_auc_tiny_k31_c", "b_auc_tiny_k32_c", "b_auc_tiny_k33_c", "b_auc_tiny_k34_c", "b_auc_tiny_k35_c", "b_auc_tiny_k36_c", "b_auc_tiny_k37_c", "b_auc_tiny_k38_c", "b_open_tiny_k30_c", "b_open_tiny_k31_c", "b_open_tiny_k32_c", "b_open_tiny_k33_c", "b_open_tiny_k34_c", "b_open_tiny_k35_c", "b_open_tiny_k36_c", "b_open_tiny_k37_c", "b_open_tiny_k38_c", "b_mid_tiny_k30_c", "b_mid_tiny_k31_c", "b_mid_tiny_k32_c", "b_mid_tiny_k33_c", "b_mid_tiny_k34_c", "b_mid_tiny_k35_c", "b_mid_tiny_k36_c", "b_mid_tiny_k37_c", "b_mid_tiny_k38_c", "b_close_tiny_k30_c", "b_close_tiny_k31_c", "b_close_tiny_k32_c", "b_close_tiny_k33_c", "b_close_tiny_k34_c", "b_close_tiny_k35_c", "b_close_tiny_k36_c", "b_close_tiny_k37_c", "b_close_tiny_k38_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 买单 5–30分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_k30_c", "b_auc_tiny_k31_c", "b_auc_tiny_k32_c", "b_auc_tiny_k33_c", "b_auc_tiny_k34_c", "b_auc_tiny_k35_c", "b_auc_tiny_k36_c", "b_auc_tiny_k37_c", "b_auc_tiny_k38_c", "b_open_tiny_k30_c", "b_open_tiny_k31_c", "b_open_tiny_k32_c", "b_open_tiny_k33_c", "b_open_tiny_k34_c", "b_open_tiny_k35_c", "b_open_tiny_k36_c", "b_open_tiny_k37_c", "b_open_tiny_k38_c", "b_mid_tiny_k30_c", "b_mid_tiny_k31_c", "b_mid_tiny_k32_c", "b_mid_tiny_k33_c", "b_mid_tiny_k34_c", "b_mid_tiny_k35_c", "b_mid_tiny_k36_c", "b_mid_tiny_k37_c", "b_mid_tiny_k38_c", "b_close_tiny_k30_c", "b_close_tiny_k31_c", "b_close_tiny_k32_c", "b_close_tiny_k33_c", "b_close_tiny_k34_c", "b_close_tiny_k35_c", "b_close_tiny_k36_c", "b_close_tiny_k37_c", "b_close_tiny_k38_c",)),)

class L2CancelVG5BVXK30(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k30_c"
    cols = ("b_auc_vx_k30_c", "b_open_vx_k30_c", "b_mid_vx_k30_c", "b_close_vx_k30_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k30_c", "b_open_vx_k30_c", "b_mid_vx_k30_c", "b_close_vx_k30_c",)),)

class L2CancelVG5BVXK31(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k31_c"
    cols = ("b_auc_vx_k31_c", "b_open_vx_k31_c", "b_mid_vx_k31_c", "b_close_vx_k31_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k31_c", "b_open_vx_k31_c", "b_mid_vx_k31_c", "b_close_vx_k31_c",)),)

class L2CancelVG5BVXK32(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k32_c"
    cols = ("b_auc_vx_k32_c", "b_open_vx_k32_c", "b_mid_vx_k32_c", "b_close_vx_k32_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k32_c", "b_open_vx_k32_c", "b_mid_vx_k32_c", "b_close_vx_k32_c",)),)

class L2CancelVG5BVXK33(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k33_c"
    cols = ("b_auc_vx_k33_c", "b_open_vx_k33_c", "b_mid_vx_k33_c", "b_close_vx_k33_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k33_c", "b_open_vx_k33_c", "b_mid_vx_k33_c", "b_close_vx_k33_c",)),)

class L2CancelVG5BVXK34(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k34_c"
    cols = ("b_auc_vx_k34_c", "b_open_vx_k34_c", "b_mid_vx_k34_c", "b_close_vx_k34_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k34_c", "b_open_vx_k34_c", "b_mid_vx_k34_c", "b_close_vx_k34_c",)),)

class L2CancelVG5BVXK35(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k35_c"
    cols = ("b_auc_vx_k35_c", "b_open_vx_k35_c", "b_mid_vx_k35_c", "b_close_vx_k35_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k35_c", "b_open_vx_k35_c", "b_mid_vx_k35_c", "b_close_vx_k35_c",)),)

class L2CancelVG5BVXK36(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k36_c"
    cols = ("b_auc_vx_k36_c", "b_open_vx_k36_c", "b_mid_vx_k36_c", "b_close_vx_k36_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k36_c", "b_open_vx_k36_c", "b_mid_vx_k36_c", "b_close_vx_k36_c",)),)

class L2CancelVG5BVXK37(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k37_c"
    cols = ("b_auc_vx_k37_c", "b_open_vx_k37_c", "b_mid_vx_k37_c", "b_close_vx_k37_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k37_c", "b_open_vx_k37_c", "b_mid_vx_k37_c", "b_close_vx_k37_c",)),)

class L2CancelVG5BVXK3ALL(_Base):
    """全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_b_day_vx_k3all_c"
    cols = ("b_auc_vx_k30_c", "b_auc_vx_k31_c", "b_auc_vx_k32_c", "b_auc_vx_k33_c", "b_auc_vx_k34_c", "b_auc_vx_k35_c", "b_auc_vx_k36_c", "b_auc_vx_k37_c", "b_auc_vx_k38_c", "b_open_vx_k30_c", "b_open_vx_k31_c", "b_open_vx_k32_c", "b_open_vx_k33_c", "b_open_vx_k34_c", "b_open_vx_k35_c", "b_open_vx_k36_c", "b_open_vx_k37_c", "b_open_vx_k38_c", "b_mid_vx_k30_c", "b_mid_vx_k31_c", "b_mid_vx_k32_c", "b_mid_vx_k33_c", "b_mid_vx_k34_c", "b_mid_vx_k35_c", "b_mid_vx_k36_c", "b_mid_vx_k37_c", "b_mid_vx_k38_c", "b_close_vx_k30_c", "b_close_vx_k31_c", "b_close_vx_k32_c", "b_close_vx_k33_c", "b_close_vx_k34_c", "b_close_vx_k35_c", "b_close_vx_k36_c", "b_close_vx_k37_c", "b_close_vx_k38_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 买单 5–30分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_vx_k30_c", "b_auc_vx_k31_c", "b_auc_vx_k32_c", "b_auc_vx_k33_c", "b_auc_vx_k34_c", "b_auc_vx_k35_c", "b_auc_vx_k36_c", "b_auc_vx_k37_c", "b_auc_vx_k38_c", "b_open_vx_k30_c", "b_open_vx_k31_c", "b_open_vx_k32_c", "b_open_vx_k33_c", "b_open_vx_k34_c", "b_open_vx_k35_c", "b_open_vx_k36_c", "b_open_vx_k37_c", "b_open_vx_k38_c", "b_mid_vx_k30_c", "b_mid_vx_k31_c", "b_mid_vx_k32_c", "b_mid_vx_k33_c", "b_mid_vx_k34_c", "b_mid_vx_k35_c", "b_mid_vx_k36_c", "b_mid_vx_k37_c", "b_mid_vx_k38_c", "b_close_vx_k30_c", "b_close_vx_k31_c", "b_close_vx_k32_c", "b_close_vx_k33_c", "b_close_vx_k34_c", "b_close_vx_k35_c", "b_close_vx_k36_c", "b_close_vx_k37_c", "b_close_vx_k38_c",)),)

class L2CancelVG5SVSK30(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k30_c"
    cols = ("s_auc_tiny_k30_c", "s_open_tiny_k30_c", "s_mid_tiny_k30_c", "s_close_tiny_k30_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k30_c", "s_open_tiny_k30_c", "s_mid_tiny_k30_c", "s_close_tiny_k30_c",)),)

class L2CancelVG5SVSK31(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k31_c"
    cols = ("s_auc_tiny_k31_c", "s_open_tiny_k31_c", "s_mid_tiny_k31_c", "s_close_tiny_k31_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k31_c", "s_open_tiny_k31_c", "s_mid_tiny_k31_c", "s_close_tiny_k31_c",)),)

class L2CancelVG5SVSK32(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k32_c"
    cols = ("s_auc_tiny_k32_c", "s_open_tiny_k32_c", "s_mid_tiny_k32_c", "s_close_tiny_k32_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k32_c", "s_open_tiny_k32_c", "s_mid_tiny_k32_c", "s_close_tiny_k32_c",)),)

class L2CancelVG5SVSK33(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k33_c"
    cols = ("s_auc_tiny_k33_c", "s_open_tiny_k33_c", "s_mid_tiny_k33_c", "s_close_tiny_k33_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k33_c", "s_open_tiny_k33_c", "s_mid_tiny_k33_c", "s_close_tiny_k33_c",)),)

class L2CancelVG5SVSK34(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k34_c"
    cols = ("s_auc_tiny_k34_c", "s_open_tiny_k34_c", "s_mid_tiny_k34_c", "s_close_tiny_k34_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k34_c", "s_open_tiny_k34_c", "s_mid_tiny_k34_c", "s_close_tiny_k34_c",)),)

class L2CancelVG5SVSK35(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k35_c"
    cols = ("s_auc_tiny_k35_c", "s_open_tiny_k35_c", "s_mid_tiny_k35_c", "s_close_tiny_k35_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k35_c", "s_open_tiny_k35_c", "s_mid_tiny_k35_c", "s_close_tiny_k35_c",)),)

class L2CancelVG5SVSK36(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k36_c"
    cols = ("s_auc_tiny_k36_c", "s_open_tiny_k36_c", "s_mid_tiny_k36_c", "s_close_tiny_k36_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k36_c", "s_open_tiny_k36_c", "s_mid_tiny_k36_c", "s_close_tiny_k36_c",)),)

class L2CancelVG5SVSK37(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k37_c"
    cols = ("s_auc_tiny_k37_c", "s_open_tiny_k37_c", "s_mid_tiny_k37_c", "s_close_tiny_k37_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k37_c", "s_open_tiny_k37_c", "s_mid_tiny_k37_c", "s_close_tiny_k37_c",)),)

class L2CancelVG5SVSK3ALL(_Base):
    """全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vs_k3all_c"
    cols = ("s_auc_tiny_k30_c", "s_auc_tiny_k31_c", "s_auc_tiny_k32_c", "s_auc_tiny_k33_c", "s_auc_tiny_k34_c", "s_auc_tiny_k35_c", "s_auc_tiny_k36_c", "s_auc_tiny_k37_c", "s_auc_tiny_k38_c", "s_open_tiny_k30_c", "s_open_tiny_k31_c", "s_open_tiny_k32_c", "s_open_tiny_k33_c", "s_open_tiny_k34_c", "s_open_tiny_k35_c", "s_open_tiny_k36_c", "s_open_tiny_k37_c", "s_open_tiny_k38_c", "s_mid_tiny_k30_c", "s_mid_tiny_k31_c", "s_mid_tiny_k32_c", "s_mid_tiny_k33_c", "s_mid_tiny_k34_c", "s_mid_tiny_k35_c", "s_mid_tiny_k36_c", "s_mid_tiny_k37_c", "s_mid_tiny_k38_c", "s_close_tiny_k30_c", "s_close_tiny_k31_c", "s_close_tiny_k32_c", "s_close_tiny_k33_c", "s_close_tiny_k34_c", "s_close_tiny_k35_c", "s_close_tiny_k36_c", "s_close_tiny_k37_c", "s_close_tiny_k38_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 小单 ≤4 万 卖单 5–30分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_tiny_k30_c", "s_auc_tiny_k31_c", "s_auc_tiny_k32_c", "s_auc_tiny_k33_c", "s_auc_tiny_k34_c", "s_auc_tiny_k35_c", "s_auc_tiny_k36_c", "s_auc_tiny_k37_c", "s_auc_tiny_k38_c", "s_open_tiny_k30_c", "s_open_tiny_k31_c", "s_open_tiny_k32_c", "s_open_tiny_k33_c", "s_open_tiny_k34_c", "s_open_tiny_k35_c", "s_open_tiny_k36_c", "s_open_tiny_k37_c", "s_open_tiny_k38_c", "s_mid_tiny_k30_c", "s_mid_tiny_k31_c", "s_mid_tiny_k32_c", "s_mid_tiny_k33_c", "s_mid_tiny_k34_c", "s_mid_tiny_k35_c", "s_mid_tiny_k36_c", "s_mid_tiny_k37_c", "s_mid_tiny_k38_c", "s_close_tiny_k30_c", "s_close_tiny_k31_c", "s_close_tiny_k32_c", "s_close_tiny_k33_c", "s_close_tiny_k34_c", "s_close_tiny_k35_c", "s_close_tiny_k36_c", "s_close_tiny_k37_c", "s_close_tiny_k38_c",)),)

class L2CancelVG5SVXK30(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 VWAP ±0.1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k30_c"
    cols = ("s_auc_vx_k30_c", "s_open_vx_k30_c", "s_mid_vx_k30_c", "s_close_vx_k30_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 VWAP ±0.1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k30_c", "s_open_vx_k30_c", "s_mid_vx_k30_c", "s_close_vx_k30_c",)),)

class L2CancelVG5SVXK31(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k31_c"
    cols = ("s_auc_vx_k31_c", "s_open_vx_k31_c", "s_mid_vx_k31_c", "s_close_vx_k31_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 0.1–0.3% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k31_c", "s_open_vx_k31_c", "s_mid_vx_k31_c", "s_close_vx_k31_c",)),)

class L2CancelVG5SVXK32(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k32_c"
    cols = ("s_auc_vx_k32_c", "s_open_vx_k32_c", "s_mid_vx_k32_c", "s_close_vx_k32_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 0.3–0.5% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k32_c", "s_open_vx_k32_c", "s_mid_vx_k32_c", "s_close_vx_k32_c",)),)

class L2CancelVG5SVXK33(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 0.5–1% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k33_c"
    cols = ("s_auc_vx_k33_c", "s_open_vx_k33_c", "s_mid_vx_k33_c", "s_close_vx_k33_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 0.5–1% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k33_c", "s_open_vx_k33_c", "s_mid_vx_k33_c", "s_close_vx_k33_c",)),)

class L2CancelVG5SVXK34(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 1–2% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k34_c"
    cols = ("s_auc_vx_k34_c", "s_open_vx_k34_c", "s_mid_vx_k34_c", "s_close_vx_k34_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 1–2% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k34_c", "s_open_vx_k34_c", "s_mid_vx_k34_c", "s_close_vx_k34_c",)),)

class L2CancelVG5SVXK35(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 2–4% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k35_c"
    cols = ("s_auc_vx_k35_c", "s_open_vx_k35_c", "s_mid_vx_k35_c", "s_close_vx_k35_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 2–4% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k35_c", "s_open_vx_k35_c", "s_mid_vx_k35_c", "s_close_vx_k35_c",)),)

class L2CancelVG5SVXK36(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 4–8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k36_c"
    cols = ("s_auc_vx_k36_c", "s_open_vx_k36_c", "s_mid_vx_k36_c", "s_close_vx_k36_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 4–8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k36_c", "s_open_vx_k36_c", "s_mid_vx_k36_c", "s_close_vx_k36_c",)),)

class L2CancelVG5SVXK37(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 >8% 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k37_c"
    cols = ("s_auc_vx_k37_c", "s_open_vx_k37_c", "s_mid_vx_k37_c", "s_close_vx_k37_c",)
    transform_desc = "网格表 4 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 偏离 >8% 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k37_c", "s_open_vx_k37_c", "s_mid_vx_k37_c", "s_close_vx_k37_c",)),)

class L2CancelVG5SVXK3ALL(_Base):
    """全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vg5_s_day_vx_k3all_c"
    cols = ("s_auc_vx_k30_c", "s_auc_vx_k31_c", "s_auc_vx_k32_c", "s_auc_vx_k33_c", "s_auc_vx_k34_c", "s_auc_vx_k35_c", "s_auc_vx_k36_c", "s_auc_vx_k37_c", "s_auc_vx_k38_c", "s_open_vx_k30_c", "s_open_vx_k31_c", "s_open_vx_k32_c", "s_open_vx_k33_c", "s_open_vx_k34_c", "s_open_vx_k35_c", "s_open_vx_k36_c", "s_open_vx_k37_c", "s_open_vx_k38_c", "s_mid_vx_k30_c", "s_mid_vx_k31_c", "s_mid_vx_k32_c", "s_mid_vx_k33_c", "s_mid_vx_k34_c", "s_mid_vx_k35_c", "s_mid_vx_k36_c", "s_mid_vx_k37_c", "s_mid_vx_k38_c", "s_close_vx_k30_c", "s_close_vx_k31_c", "s_close_vx_k32_c", "s_close_vx_k33_c", "s_close_vx_k34_c", "s_close_vx_k35_c", "s_close_vx_k36_c", "s_close_vx_k37_c", "s_close_vx_k38_c",)
    transform_desc = "网格表 36 列求和: 全天 (四时段) 大单 >100 万 卖单 5–30分 下单时刻 的 全距离合计 (含无 VWAP) 撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "s_auc_vx_k30_c", "s_auc_vx_k31_c", "s_auc_vx_k32_c", "s_auc_vx_k33_c", "s_auc_vx_k34_c", "s_auc_vx_k35_c", "s_auc_vx_k36_c", "s_auc_vx_k37_c", "s_auc_vx_k38_c", "s_open_vx_k30_c", "s_open_vx_k31_c", "s_open_vx_k32_c", "s_open_vx_k33_c", "s_open_vx_k34_c", "s_open_vx_k35_c", "s_open_vx_k36_c", "s_open_vx_k37_c", "s_open_vx_k38_c", "s_mid_vx_k30_c", "s_mid_vx_k31_c", "s_mid_vx_k32_c", "s_mid_vx_k33_c", "s_mid_vx_k34_c", "s_mid_vx_k35_c", "s_mid_vx_k36_c", "s_mid_vx_k37_c", "s_mid_vx_k38_c", "s_close_vx_k30_c", "s_close_vx_k31_c", "s_close_vx_k32_c", "s_close_vx_k33_c", "s_close_vx_k34_c", "s_close_vx_k35_c", "s_close_vx_k36_c", "s_close_vx_k37_c", "s_close_vx_k38_c",)),)


# ═══ 滚动 15 分钟 VWAP 族 (2026-10-13, SPEC E19) ═══════════════════════════════════════════
# raw 列 `{方向}_{时段}_{体量}_w{时点}{存活}{档}_c` (vwdir 原地扩列的 1920 列)。这里买卖合计、四时段合计 (全天),
# 体量出小单 vs / 大单 vx (big + huge); 分子 = 某距离档, 分母 = 同体量全天全部撤单 (六档合计, 含无参照)。
# 参照价 = 过去 15 根交易分钟 bar 的成交额 ÷ 成交量, 取测量时刻已收盘 bar; 距离档 0.2 / 0.5 / 1 / 2 %。


class L2CancelVRDayVSWOA0(_Base):
    """全天 小单 <4 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa0_c"
    cols = ("b_auc_tiny_woa0_c", "b_open_tiny_woa0_c", "b_mid_tiny_woa0_c", "b_close_tiny_woa0_c", "s_auc_tiny_woa0_c", "s_open_tiny_woa0_c", "s_mid_tiny_woa0_c", "s_close_tiny_woa0_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_woa0_c", "b_open_tiny_woa0_c", "b_mid_tiny_woa0_c", "b_close_tiny_woa0_c", "s_auc_tiny_woa0_c", "s_open_tiny_woa0_c", "s_mid_tiny_woa0_c", "s_close_tiny_woa0_c")),)


class L2CancelVRDayVSWOA1(_Base):
    """全天 小单 <4 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa1_c"
    cols = ("b_auc_tiny_woa1_c", "b_open_tiny_woa1_c", "b_mid_tiny_woa1_c", "b_close_tiny_woa1_c", "s_auc_tiny_woa1_c", "s_open_tiny_woa1_c", "s_mid_tiny_woa1_c", "s_close_tiny_woa1_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_woa1_c", "b_open_tiny_woa1_c", "b_mid_tiny_woa1_c", "b_close_tiny_woa1_c", "s_auc_tiny_woa1_c", "s_open_tiny_woa1_c", "s_mid_tiny_woa1_c", "s_close_tiny_woa1_c")),)


class L2CancelVRDayVSWOA2(_Base):
    """全天 小单 <4 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa2_c"
    cols = ("b_auc_tiny_woa2_c", "b_open_tiny_woa2_c", "b_mid_tiny_woa2_c", "b_close_tiny_woa2_c", "s_auc_tiny_woa2_c", "s_open_tiny_woa2_c", "s_mid_tiny_woa2_c", "s_close_tiny_woa2_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_woa2_c", "b_open_tiny_woa2_c", "b_mid_tiny_woa2_c", "b_close_tiny_woa2_c", "s_auc_tiny_woa2_c", "s_open_tiny_woa2_c", "s_mid_tiny_woa2_c", "s_close_tiny_woa2_c")),)


class L2CancelVRDayVSWOA3(_Base):
    """全天 小单 <4 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa3_c"
    cols = ("b_auc_tiny_woa3_c", "b_open_tiny_woa3_c", "b_mid_tiny_woa3_c", "b_close_tiny_woa3_c", "s_auc_tiny_woa3_c", "s_open_tiny_woa3_c", "s_mid_tiny_woa3_c", "s_close_tiny_woa3_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_woa3_c", "b_open_tiny_woa3_c", "b_mid_tiny_woa3_c", "b_close_tiny_woa3_c", "s_auc_tiny_woa3_c", "s_open_tiny_woa3_c", "s_mid_tiny_woa3_c", "s_close_tiny_woa3_c")),)


class L2CancelVRDayVSWOA4(_Base):
    """全天 小单 <4 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa4_c"
    cols = ("b_auc_tiny_woa4_c", "b_open_tiny_woa4_c", "b_mid_tiny_woa4_c", "b_close_tiny_woa4_c", "s_auc_tiny_woa4_c", "s_open_tiny_woa4_c", "s_mid_tiny_woa4_c", "s_close_tiny_woa4_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_woa4_c", "b_open_tiny_woa4_c", "b_mid_tiny_woa4_c", "b_close_tiny_woa4_c", "s_auc_tiny_woa4_c", "s_open_tiny_woa4_c", "s_mid_tiny_woa4_c", "s_close_tiny_woa4_c")),)


class L2CancelVRDayVSWOH0(_Base):
    """全天 小单 <4 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh0_c"
    cols = ("b_auc_tiny_woh0_c", "b_open_tiny_woh0_c", "b_mid_tiny_woh0_c", "b_close_tiny_woh0_c", "s_auc_tiny_woh0_c", "s_open_tiny_woh0_c", "s_mid_tiny_woh0_c", "s_close_tiny_woh0_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_woh0_c", "b_open_tiny_woh0_c", "b_mid_tiny_woh0_c", "b_close_tiny_woh0_c", "s_auc_tiny_woh0_c", "s_open_tiny_woh0_c", "s_mid_tiny_woh0_c", "s_close_tiny_woh0_c")),)


class L2CancelVRDayVSWOH1(_Base):
    """全天 小单 <4 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh1_c"
    cols = ("b_auc_tiny_woh1_c", "b_open_tiny_woh1_c", "b_mid_tiny_woh1_c", "b_close_tiny_woh1_c", "s_auc_tiny_woh1_c", "s_open_tiny_woh1_c", "s_mid_tiny_woh1_c", "s_close_tiny_woh1_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_woh1_c", "b_open_tiny_woh1_c", "b_mid_tiny_woh1_c", "b_close_tiny_woh1_c", "s_auc_tiny_woh1_c", "s_open_tiny_woh1_c", "s_mid_tiny_woh1_c", "s_close_tiny_woh1_c")),)


class L2CancelVRDayVSWOH2(_Base):
    """全天 小单 <4 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh2_c"
    cols = ("b_auc_tiny_woh2_c", "b_open_tiny_woh2_c", "b_mid_tiny_woh2_c", "b_close_tiny_woh2_c", "s_auc_tiny_woh2_c", "s_open_tiny_woh2_c", "s_mid_tiny_woh2_c", "s_close_tiny_woh2_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_woh2_c", "b_open_tiny_woh2_c", "b_mid_tiny_woh2_c", "b_close_tiny_woh2_c", "s_auc_tiny_woh2_c", "s_open_tiny_woh2_c", "s_mid_tiny_woh2_c", "s_close_tiny_woh2_c")),)


class L2CancelVRDayVSWOH3(_Base):
    """全天 小单 <4 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh3_c"
    cols = ("b_auc_tiny_woh3_c", "b_open_tiny_woh3_c", "b_mid_tiny_woh3_c", "b_close_tiny_woh3_c", "s_auc_tiny_woh3_c", "s_open_tiny_woh3_c", "s_mid_tiny_woh3_c", "s_close_tiny_woh3_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_woh3_c", "b_open_tiny_woh3_c", "b_mid_tiny_woh3_c", "b_close_tiny_woh3_c", "s_auc_tiny_woh3_c", "s_open_tiny_woh3_c", "s_mid_tiny_woh3_c", "s_close_tiny_woh3_c")),)


class L2CancelVRDayVSWOH4(_Base):
    """全天 小单 <4 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh4_c"
    cols = ("b_auc_tiny_woh4_c", "b_open_tiny_woh4_c", "b_mid_tiny_woh4_c", "b_close_tiny_woh4_c", "s_auc_tiny_woh4_c", "s_open_tiny_woh4_c", "s_mid_tiny_woh4_c", "s_close_tiny_woh4_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_woh4_c", "b_open_tiny_woh4_c", "b_mid_tiny_woh4_c", "b_close_tiny_woh4_c", "s_auc_tiny_woh4_c", "s_open_tiny_woh4_c", "s_mid_tiny_woh4_c", "s_close_tiny_woh4_c")),)


class L2CancelVRDayVSWCA0(_Base):
    """全天 小单 <4 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca0_c"
    cols = ("b_auc_tiny_wca0_c", "b_open_tiny_wca0_c", "b_mid_tiny_wca0_c", "b_close_tiny_wca0_c", "s_auc_tiny_wca0_c", "s_open_tiny_wca0_c", "s_mid_tiny_wca0_c", "s_close_tiny_wca0_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_wca0_c", "b_open_tiny_wca0_c", "b_mid_tiny_wca0_c", "b_close_tiny_wca0_c", "s_auc_tiny_wca0_c", "s_open_tiny_wca0_c", "s_mid_tiny_wca0_c", "s_close_tiny_wca0_c")),)


class L2CancelVRDayVSWCA1(_Base):
    """全天 小单 <4 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca1_c"
    cols = ("b_auc_tiny_wca1_c", "b_open_tiny_wca1_c", "b_mid_tiny_wca1_c", "b_close_tiny_wca1_c", "s_auc_tiny_wca1_c", "s_open_tiny_wca1_c", "s_mid_tiny_wca1_c", "s_close_tiny_wca1_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_wca1_c", "b_open_tiny_wca1_c", "b_mid_tiny_wca1_c", "b_close_tiny_wca1_c", "s_auc_tiny_wca1_c", "s_open_tiny_wca1_c", "s_mid_tiny_wca1_c", "s_close_tiny_wca1_c")),)


class L2CancelVRDayVSWCA2(_Base):
    """全天 小单 <4 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca2_c"
    cols = ("b_auc_tiny_wca2_c", "b_open_tiny_wca2_c", "b_mid_tiny_wca2_c", "b_close_tiny_wca2_c", "s_auc_tiny_wca2_c", "s_open_tiny_wca2_c", "s_mid_tiny_wca2_c", "s_close_tiny_wca2_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_wca2_c", "b_open_tiny_wca2_c", "b_mid_tiny_wca2_c", "b_close_tiny_wca2_c", "s_auc_tiny_wca2_c", "s_open_tiny_wca2_c", "s_mid_tiny_wca2_c", "s_close_tiny_wca2_c")),)


class L2CancelVRDayVSWCA3(_Base):
    """全天 小单 <4 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca3_c"
    cols = ("b_auc_tiny_wca3_c", "b_open_tiny_wca3_c", "b_mid_tiny_wca3_c", "b_close_tiny_wca3_c", "s_auc_tiny_wca3_c", "s_open_tiny_wca3_c", "s_mid_tiny_wca3_c", "s_close_tiny_wca3_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_wca3_c", "b_open_tiny_wca3_c", "b_mid_tiny_wca3_c", "b_close_tiny_wca3_c", "s_auc_tiny_wca3_c", "s_open_tiny_wca3_c", "s_mid_tiny_wca3_c", "s_close_tiny_wca3_c")),)


class L2CancelVRDayVSWCA4(_Base):
    """全天 小单 <4 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca4_c"
    cols = ("b_auc_tiny_wca4_c", "b_open_tiny_wca4_c", "b_mid_tiny_wca4_c", "b_close_tiny_wca4_c", "s_auc_tiny_wca4_c", "s_open_tiny_wca4_c", "s_mid_tiny_wca4_c", "s_close_tiny_wca4_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_wca4_c", "b_open_tiny_wca4_c", "b_mid_tiny_wca4_c", "b_close_tiny_wca4_c", "s_auc_tiny_wca4_c", "s_open_tiny_wca4_c", "s_mid_tiny_wca4_c", "s_close_tiny_wca4_c")),)


class L2CancelVRDayVSWCH0(_Base):
    """全天 小单 <4 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch0_c"
    cols = ("b_auc_tiny_wch0_c", "b_open_tiny_wch0_c", "b_mid_tiny_wch0_c", "b_close_tiny_wch0_c", "s_auc_tiny_wch0_c", "s_open_tiny_wch0_c", "s_mid_tiny_wch0_c", "s_close_tiny_wch0_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_wch0_c", "b_open_tiny_wch0_c", "b_mid_tiny_wch0_c", "b_close_tiny_wch0_c", "s_auc_tiny_wch0_c", "s_open_tiny_wch0_c", "s_mid_tiny_wch0_c", "s_close_tiny_wch0_c")),)


class L2CancelVRDayVSWCH1(_Base):
    """全天 小单 <4 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch1_c"
    cols = ("b_auc_tiny_wch1_c", "b_open_tiny_wch1_c", "b_mid_tiny_wch1_c", "b_close_tiny_wch1_c", "s_auc_tiny_wch1_c", "s_open_tiny_wch1_c", "s_mid_tiny_wch1_c", "s_close_tiny_wch1_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_wch1_c", "b_open_tiny_wch1_c", "b_mid_tiny_wch1_c", "b_close_tiny_wch1_c", "s_auc_tiny_wch1_c", "s_open_tiny_wch1_c", "s_mid_tiny_wch1_c", "s_close_tiny_wch1_c")),)


class L2CancelVRDayVSWCH2(_Base):
    """全天 小单 <4 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch2_c"
    cols = ("b_auc_tiny_wch2_c", "b_open_tiny_wch2_c", "b_mid_tiny_wch2_c", "b_close_tiny_wch2_c", "s_auc_tiny_wch2_c", "s_open_tiny_wch2_c", "s_mid_tiny_wch2_c", "s_close_tiny_wch2_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_wch2_c", "b_open_tiny_wch2_c", "b_mid_tiny_wch2_c", "b_close_tiny_wch2_c", "s_auc_tiny_wch2_c", "s_open_tiny_wch2_c", "s_mid_tiny_wch2_c", "s_close_tiny_wch2_c")),)


class L2CancelVRDayVSWCH3(_Base):
    """全天 小单 <4 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch3_c"
    cols = ("b_auc_tiny_wch3_c", "b_open_tiny_wch3_c", "b_mid_tiny_wch3_c", "b_close_tiny_wch3_c", "s_auc_tiny_wch3_c", "s_open_tiny_wch3_c", "s_mid_tiny_wch3_c", "s_close_tiny_wch3_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_wch3_c", "b_open_tiny_wch3_c", "b_mid_tiny_wch3_c", "b_close_tiny_wch3_c", "s_auc_tiny_wch3_c", "s_open_tiny_wch3_c", "s_mid_tiny_wch3_c", "s_close_tiny_wch3_c")),)


class L2CancelVRDayVSWCH4(_Base):
    """全天 小单 <4 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch4_c"
    cols = ("b_auc_tiny_wch4_c", "b_open_tiny_wch4_c", "b_mid_tiny_wch4_c", "b_close_tiny_wch4_c", "s_auc_tiny_wch4_c", "s_open_tiny_wch4_c", "s_mid_tiny_wch4_c", "s_close_tiny_wch4_c",)
    transform_desc = "滚动 VWAP 族 8 列求和: 全天 小单 <4 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_wch4_c", "b_open_tiny_wch4_c", "b_mid_tiny_wch4_c", "b_close_tiny_wch4_c", "s_auc_tiny_wch4_c", "s_open_tiny_wch4_c", "s_mid_tiny_wch4_c", "s_close_tiny_wch4_c")),)


class L2CancelVRDayVSAll(_Base):
    """全天 小单 <4 万 买卖合计 全部撤单笔数 (滚动 VWAP 六档合计, 含无参照; 滚动族占比的分母)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"
    cols = ("b_auc_tiny_woa0_c", "b_auc_tiny_woa1_c", "b_auc_tiny_woa2_c", "b_auc_tiny_woa3_c", "b_auc_tiny_woa4_c", "b_auc_tiny_woan_c", "b_open_tiny_woa0_c", "b_open_tiny_woa1_c", "b_open_tiny_woa2_c", "b_open_tiny_woa3_c", "b_open_tiny_woa4_c", "b_open_tiny_woan_c", "b_mid_tiny_woa0_c", "b_mid_tiny_woa1_c", "b_mid_tiny_woa2_c", "b_mid_tiny_woa3_c", "b_mid_tiny_woa4_c", "b_mid_tiny_woan_c", "b_close_tiny_woa0_c", "b_close_tiny_woa1_c", "b_close_tiny_woa2_c", "b_close_tiny_woa3_c", "b_close_tiny_woa4_c", "b_close_tiny_woan_c", "s_auc_tiny_woa0_c", "s_auc_tiny_woa1_c", "s_auc_tiny_woa2_c", "s_auc_tiny_woa3_c", "s_auc_tiny_woa4_c", "s_auc_tiny_woan_c", "s_open_tiny_woa0_c", "s_open_tiny_woa1_c", "s_open_tiny_woa2_c", "s_open_tiny_woa3_c", "s_open_tiny_woa4_c", "s_open_tiny_woan_c", "s_mid_tiny_woa0_c", "s_mid_tiny_woa1_c", "s_mid_tiny_woa2_c", "s_mid_tiny_woa3_c", "s_mid_tiny_woa4_c", "s_mid_tiny_woan_c", "s_close_tiny_woa0_c", "s_close_tiny_woa1_c", "s_close_tiny_woa2_c", "s_close_tiny_woa3_c", "s_close_tiny_woa4_c", "s_close_tiny_woan_c",)
    transform_desc = "滚动 VWAP 族 48 列求和: 全天 小单 <4 万 买卖合计 全部撤单笔数 (滚动 VWAP 六档合计, 含无参照; 滚动族占比的分母)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_tiny_woa0_c", "b_auc_tiny_woa1_c", "b_auc_tiny_woa2_c", "b_auc_tiny_woa3_c", "b_auc_tiny_woa4_c", "b_auc_tiny_woan_c", "b_open_tiny_woa0_c", "b_open_tiny_woa1_c", "b_open_tiny_woa2_c", "b_open_tiny_woa3_c", "b_open_tiny_woa4_c", "b_open_tiny_woan_c", "b_mid_tiny_woa0_c", "b_mid_tiny_woa1_c", "b_mid_tiny_woa2_c", "b_mid_tiny_woa3_c", "b_mid_tiny_woa4_c", "b_mid_tiny_woan_c", "b_close_tiny_woa0_c", "b_close_tiny_woa1_c", "b_close_tiny_woa2_c", "b_close_tiny_woa3_c", "b_close_tiny_woa4_c", "b_close_tiny_woan_c", "s_auc_tiny_woa0_c", "s_auc_tiny_woa1_c", "s_auc_tiny_woa2_c", "s_auc_tiny_woa3_c", "s_auc_tiny_woa4_c", "s_auc_tiny_woan_c", "s_open_tiny_woa0_c", "s_open_tiny_woa1_c", "s_open_tiny_woa2_c", "s_open_tiny_woa3_c", "s_open_tiny_woa4_c", "s_open_tiny_woan_c", "s_mid_tiny_woa0_c", "s_mid_tiny_woa1_c", "s_mid_tiny_woa2_c", "s_mid_tiny_woa3_c", "s_mid_tiny_woa4_c", "s_mid_tiny_woan_c", "s_close_tiny_woa0_c", "s_close_tiny_woa1_c", "s_close_tiny_woa2_c", "s_close_tiny_woa3_c", "s_close_tiny_woa4_c", "s_close_tiny_woan_c")),)


class L2CancelVRDayVXWOA0(_Base):
    """全天 大单 ≥100 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa0_c"
    cols = ("b_auc_big_woa0_c", "b_auc_huge_woa0_c", "b_open_big_woa0_c", "b_open_huge_woa0_c", "b_mid_big_woa0_c", "b_mid_huge_woa0_c", "b_close_big_woa0_c", "b_close_huge_woa0_c", "s_auc_big_woa0_c", "s_auc_huge_woa0_c", "s_open_big_woa0_c", "s_open_huge_woa0_c", "s_mid_big_woa0_c", "s_mid_huge_woa0_c", "s_close_big_woa0_c", "s_close_huge_woa0_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_woa0_c", "b_auc_huge_woa0_c", "b_open_big_woa0_c", "b_open_huge_woa0_c", "b_mid_big_woa0_c", "b_mid_huge_woa0_c", "b_close_big_woa0_c", "b_close_huge_woa0_c", "s_auc_big_woa0_c", "s_auc_huge_woa0_c", "s_open_big_woa0_c", "s_open_huge_woa0_c", "s_mid_big_woa0_c", "s_mid_huge_woa0_c", "s_close_big_woa0_c", "s_close_huge_woa0_c")),)


class L2CancelVRDayVXWOA1(_Base):
    """全天 大单 ≥100 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa1_c"
    cols = ("b_auc_big_woa1_c", "b_auc_huge_woa1_c", "b_open_big_woa1_c", "b_open_huge_woa1_c", "b_mid_big_woa1_c", "b_mid_huge_woa1_c", "b_close_big_woa1_c", "b_close_huge_woa1_c", "s_auc_big_woa1_c", "s_auc_huge_woa1_c", "s_open_big_woa1_c", "s_open_huge_woa1_c", "s_mid_big_woa1_c", "s_mid_huge_woa1_c", "s_close_big_woa1_c", "s_close_huge_woa1_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_woa1_c", "b_auc_huge_woa1_c", "b_open_big_woa1_c", "b_open_huge_woa1_c", "b_mid_big_woa1_c", "b_mid_huge_woa1_c", "b_close_big_woa1_c", "b_close_huge_woa1_c", "s_auc_big_woa1_c", "s_auc_huge_woa1_c", "s_open_big_woa1_c", "s_open_huge_woa1_c", "s_mid_big_woa1_c", "s_mid_huge_woa1_c", "s_close_big_woa1_c", "s_close_huge_woa1_c")),)


class L2CancelVRDayVXWOA2(_Base):
    """全天 大单 ≥100 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa2_c"
    cols = ("b_auc_big_woa2_c", "b_auc_huge_woa2_c", "b_open_big_woa2_c", "b_open_huge_woa2_c", "b_mid_big_woa2_c", "b_mid_huge_woa2_c", "b_close_big_woa2_c", "b_close_huge_woa2_c", "s_auc_big_woa2_c", "s_auc_huge_woa2_c", "s_open_big_woa2_c", "s_open_huge_woa2_c", "s_mid_big_woa2_c", "s_mid_huge_woa2_c", "s_close_big_woa2_c", "s_close_huge_woa2_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_woa2_c", "b_auc_huge_woa2_c", "b_open_big_woa2_c", "b_open_huge_woa2_c", "b_mid_big_woa2_c", "b_mid_huge_woa2_c", "b_close_big_woa2_c", "b_close_huge_woa2_c", "s_auc_big_woa2_c", "s_auc_huge_woa2_c", "s_open_big_woa2_c", "s_open_huge_woa2_c", "s_mid_big_woa2_c", "s_mid_huge_woa2_c", "s_close_big_woa2_c", "s_close_huge_woa2_c")),)


class L2CancelVRDayVXWOA3(_Base):
    """全天 大单 ≥100 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa3_c"
    cols = ("b_auc_big_woa3_c", "b_auc_huge_woa3_c", "b_open_big_woa3_c", "b_open_huge_woa3_c", "b_mid_big_woa3_c", "b_mid_huge_woa3_c", "b_close_big_woa3_c", "b_close_huge_woa3_c", "s_auc_big_woa3_c", "s_auc_huge_woa3_c", "s_open_big_woa3_c", "s_open_huge_woa3_c", "s_mid_big_woa3_c", "s_mid_huge_woa3_c", "s_close_big_woa3_c", "s_close_huge_woa3_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_woa3_c", "b_auc_huge_woa3_c", "b_open_big_woa3_c", "b_open_huge_woa3_c", "b_mid_big_woa3_c", "b_mid_huge_woa3_c", "b_close_big_woa3_c", "b_close_huge_woa3_c", "s_auc_big_woa3_c", "s_auc_huge_woa3_c", "s_open_big_woa3_c", "s_open_huge_woa3_c", "s_mid_big_woa3_c", "s_mid_huge_woa3_c", "s_close_big_woa3_c", "s_close_huge_woa3_c")),)


class L2CancelVRDayVXWOA4(_Base):
    """全天 大单 ≥100 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa4_c"
    cols = ("b_auc_big_woa4_c", "b_auc_huge_woa4_c", "b_open_big_woa4_c", "b_open_huge_woa4_c", "b_mid_big_woa4_c", "b_mid_huge_woa4_c", "b_close_big_woa4_c", "b_close_huge_woa4_c", "s_auc_big_woa4_c", "s_auc_huge_woa4_c", "s_open_big_woa4_c", "s_open_huge_woa4_c", "s_mid_big_woa4_c", "s_mid_huge_woa4_c", "s_close_big_woa4_c", "s_close_huge_woa4_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 全部撤单 下单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_woa4_c", "b_auc_huge_woa4_c", "b_open_big_woa4_c", "b_open_huge_woa4_c", "b_mid_big_woa4_c", "b_mid_huge_woa4_c", "b_close_big_woa4_c", "b_close_huge_woa4_c", "s_auc_big_woa4_c", "s_auc_huge_woa4_c", "s_open_big_woa4_c", "s_open_huge_woa4_c", "s_mid_big_woa4_c", "s_mid_huge_woa4_c", "s_close_big_woa4_c", "s_close_huge_woa4_c")),)


class L2CancelVRDayVXWOH0(_Base):
    """全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh0_c"
    cols = ("b_auc_big_woh0_c", "b_auc_huge_woh0_c", "b_open_big_woh0_c", "b_open_huge_woh0_c", "b_mid_big_woh0_c", "b_mid_huge_woh0_c", "b_close_big_woh0_c", "b_close_huge_woh0_c", "s_auc_big_woh0_c", "s_auc_huge_woh0_c", "s_open_big_woh0_c", "s_open_huge_woh0_c", "s_mid_big_woh0_c", "s_mid_huge_woh0_c", "s_close_big_woh0_c", "s_close_huge_woh0_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_woh0_c", "b_auc_huge_woh0_c", "b_open_big_woh0_c", "b_open_huge_woh0_c", "b_mid_big_woh0_c", "b_mid_huge_woh0_c", "b_close_big_woh0_c", "b_close_huge_woh0_c", "s_auc_big_woh0_c", "s_auc_huge_woh0_c", "s_open_big_woh0_c", "s_open_huge_woh0_c", "s_mid_big_woh0_c", "s_mid_huge_woh0_c", "s_close_big_woh0_c", "s_close_huge_woh0_c")),)


class L2CancelVRDayVXWOH1(_Base):
    """全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh1_c"
    cols = ("b_auc_big_woh1_c", "b_auc_huge_woh1_c", "b_open_big_woh1_c", "b_open_huge_woh1_c", "b_mid_big_woh1_c", "b_mid_huge_woh1_c", "b_close_big_woh1_c", "b_close_huge_woh1_c", "s_auc_big_woh1_c", "s_auc_huge_woh1_c", "s_open_big_woh1_c", "s_open_huge_woh1_c", "s_mid_big_woh1_c", "s_mid_huge_woh1_c", "s_close_big_woh1_c", "s_close_huge_woh1_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_woh1_c", "b_auc_huge_woh1_c", "b_open_big_woh1_c", "b_open_huge_woh1_c", "b_mid_big_woh1_c", "b_mid_huge_woh1_c", "b_close_big_woh1_c", "b_close_huge_woh1_c", "s_auc_big_woh1_c", "s_auc_huge_woh1_c", "s_open_big_woh1_c", "s_open_huge_woh1_c", "s_mid_big_woh1_c", "s_mid_huge_woh1_c", "s_close_big_woh1_c", "s_close_huge_woh1_c")),)


class L2CancelVRDayVXWOH2(_Base):
    """全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh2_c"
    cols = ("b_auc_big_woh2_c", "b_auc_huge_woh2_c", "b_open_big_woh2_c", "b_open_huge_woh2_c", "b_mid_big_woh2_c", "b_mid_huge_woh2_c", "b_close_big_woh2_c", "b_close_huge_woh2_c", "s_auc_big_woh2_c", "s_auc_huge_woh2_c", "s_open_big_woh2_c", "s_open_huge_woh2_c", "s_mid_big_woh2_c", "s_mid_huge_woh2_c", "s_close_big_woh2_c", "s_close_huge_woh2_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_woh2_c", "b_auc_huge_woh2_c", "b_open_big_woh2_c", "b_open_huge_woh2_c", "b_mid_big_woh2_c", "b_mid_huge_woh2_c", "b_close_big_woh2_c", "b_close_huge_woh2_c", "s_auc_big_woh2_c", "s_auc_huge_woh2_c", "s_open_big_woh2_c", "s_open_huge_woh2_c", "s_mid_big_woh2_c", "s_mid_huge_woh2_c", "s_close_big_woh2_c", "s_close_huge_woh2_c")),)


class L2CancelVRDayVXWOH3(_Base):
    """全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh3_c"
    cols = ("b_auc_big_woh3_c", "b_auc_huge_woh3_c", "b_open_big_woh3_c", "b_open_huge_woh3_c", "b_mid_big_woh3_c", "b_mid_huge_woh3_c", "b_close_big_woh3_c", "b_close_huge_woh3_c", "s_auc_big_woh3_c", "s_auc_huge_woh3_c", "s_open_big_woh3_c", "s_open_huge_woh3_c", "s_mid_big_woh3_c", "s_mid_huge_woh3_c", "s_close_big_woh3_c", "s_close_huge_woh3_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_woh3_c", "b_auc_huge_woh3_c", "b_open_big_woh3_c", "b_open_huge_woh3_c", "b_mid_big_woh3_c", "b_mid_huge_woh3_c", "b_close_big_woh3_c", "b_close_huge_woh3_c", "s_auc_big_woh3_c", "s_auc_huge_woh3_c", "s_open_big_woh3_c", "s_open_huge_woh3_c", "s_mid_big_woh3_c", "s_mid_huge_woh3_c", "s_close_big_woh3_c", "s_close_huge_woh3_c")),)


class L2CancelVRDayVXWOH4(_Base):
    """全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh4_c"
    cols = ("b_auc_big_woh4_c", "b_auc_huge_woh4_c", "b_open_big_woh4_c", "b_open_huge_woh4_c", "b_mid_big_woh4_c", "b_mid_huge_woh4_c", "b_close_big_woh4_c", "b_close_huge_woh4_c", "s_auc_big_woh4_c", "s_auc_huge_woh4_c", "s_open_big_woh4_c", "s_open_huge_woh4_c", "s_mid_big_woh4_c", "s_mid_huge_woh4_c", "s_close_big_woh4_c", "s_close_huge_woh4_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 下单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_woh4_c", "b_auc_huge_woh4_c", "b_open_big_woh4_c", "b_open_huge_woh4_c", "b_mid_big_woh4_c", "b_mid_huge_woh4_c", "b_close_big_woh4_c", "b_close_huge_woh4_c", "s_auc_big_woh4_c", "s_auc_huge_woh4_c", "s_open_big_woh4_c", "s_open_huge_woh4_c", "s_mid_big_woh4_c", "s_mid_huge_woh4_c", "s_close_big_woh4_c", "s_close_huge_woh4_c")),)


class L2CancelVRDayVXWCA0(_Base):
    """全天 大单 ≥100 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca0_c"
    cols = ("b_auc_big_wca0_c", "b_auc_huge_wca0_c", "b_open_big_wca0_c", "b_open_huge_wca0_c", "b_mid_big_wca0_c", "b_mid_huge_wca0_c", "b_close_big_wca0_c", "b_close_huge_wca0_c", "s_auc_big_wca0_c", "s_auc_huge_wca0_c", "s_open_big_wca0_c", "s_open_huge_wca0_c", "s_mid_big_wca0_c", "s_mid_huge_wca0_c", "s_close_big_wca0_c", "s_close_huge_wca0_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_wca0_c", "b_auc_huge_wca0_c", "b_open_big_wca0_c", "b_open_huge_wca0_c", "b_mid_big_wca0_c", "b_mid_huge_wca0_c", "b_close_big_wca0_c", "b_close_huge_wca0_c", "s_auc_big_wca0_c", "s_auc_huge_wca0_c", "s_open_big_wca0_c", "s_open_huge_wca0_c", "s_mid_big_wca0_c", "s_mid_huge_wca0_c", "s_close_big_wca0_c", "s_close_huge_wca0_c")),)


class L2CancelVRDayVXWCA1(_Base):
    """全天 大单 ≥100 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca1_c"
    cols = ("b_auc_big_wca1_c", "b_auc_huge_wca1_c", "b_open_big_wca1_c", "b_open_huge_wca1_c", "b_mid_big_wca1_c", "b_mid_huge_wca1_c", "b_close_big_wca1_c", "b_close_huge_wca1_c", "s_auc_big_wca1_c", "s_auc_huge_wca1_c", "s_open_big_wca1_c", "s_open_huge_wca1_c", "s_mid_big_wca1_c", "s_mid_huge_wca1_c", "s_close_big_wca1_c", "s_close_huge_wca1_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_wca1_c", "b_auc_huge_wca1_c", "b_open_big_wca1_c", "b_open_huge_wca1_c", "b_mid_big_wca1_c", "b_mid_huge_wca1_c", "b_close_big_wca1_c", "b_close_huge_wca1_c", "s_auc_big_wca1_c", "s_auc_huge_wca1_c", "s_open_big_wca1_c", "s_open_huge_wca1_c", "s_mid_big_wca1_c", "s_mid_huge_wca1_c", "s_close_big_wca1_c", "s_close_huge_wca1_c")),)


class L2CancelVRDayVXWCA2(_Base):
    """全天 大单 ≥100 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca2_c"
    cols = ("b_auc_big_wca2_c", "b_auc_huge_wca2_c", "b_open_big_wca2_c", "b_open_huge_wca2_c", "b_mid_big_wca2_c", "b_mid_huge_wca2_c", "b_close_big_wca2_c", "b_close_huge_wca2_c", "s_auc_big_wca2_c", "s_auc_huge_wca2_c", "s_open_big_wca2_c", "s_open_huge_wca2_c", "s_mid_big_wca2_c", "s_mid_huge_wca2_c", "s_close_big_wca2_c", "s_close_huge_wca2_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_wca2_c", "b_auc_huge_wca2_c", "b_open_big_wca2_c", "b_open_huge_wca2_c", "b_mid_big_wca2_c", "b_mid_huge_wca2_c", "b_close_big_wca2_c", "b_close_huge_wca2_c", "s_auc_big_wca2_c", "s_auc_huge_wca2_c", "s_open_big_wca2_c", "s_open_huge_wca2_c", "s_mid_big_wca2_c", "s_mid_huge_wca2_c", "s_close_big_wca2_c", "s_close_huge_wca2_c")),)


class L2CancelVRDayVXWCA3(_Base):
    """全天 大单 ≥100 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca3_c"
    cols = ("b_auc_big_wca3_c", "b_auc_huge_wca3_c", "b_open_big_wca3_c", "b_open_huge_wca3_c", "b_mid_big_wca3_c", "b_mid_huge_wca3_c", "b_close_big_wca3_c", "b_close_huge_wca3_c", "s_auc_big_wca3_c", "s_auc_huge_wca3_c", "s_open_big_wca3_c", "s_open_huge_wca3_c", "s_mid_big_wca3_c", "s_mid_huge_wca3_c", "s_close_big_wca3_c", "s_close_huge_wca3_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_wca3_c", "b_auc_huge_wca3_c", "b_open_big_wca3_c", "b_open_huge_wca3_c", "b_mid_big_wca3_c", "b_mid_huge_wca3_c", "b_close_big_wca3_c", "b_close_huge_wca3_c", "s_auc_big_wca3_c", "s_auc_huge_wca3_c", "s_open_big_wca3_c", "s_open_huge_wca3_c", "s_mid_big_wca3_c", "s_mid_huge_wca3_c", "s_close_big_wca3_c", "s_close_huge_wca3_c")),)


class L2CancelVRDayVXWCA4(_Base):
    """全天 大单 ≥100 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca4_c"
    cols = ("b_auc_big_wca4_c", "b_auc_huge_wca4_c", "b_open_big_wca4_c", "b_open_huge_wca4_c", "b_mid_big_wca4_c", "b_mid_huge_wca4_c", "b_close_big_wca4_c", "b_close_huge_wca4_c", "s_auc_big_wca4_c", "s_auc_huge_wca4_c", "s_open_big_wca4_c", "s_open_huge_wca4_c", "s_mid_big_wca4_c", "s_mid_huge_wca4_c", "s_close_big_wca4_c", "s_close_huge_wca4_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 全部撤单 撤单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_wca4_c", "b_auc_huge_wca4_c", "b_open_big_wca4_c", "b_open_huge_wca4_c", "b_mid_big_wca4_c", "b_mid_huge_wca4_c", "b_close_big_wca4_c", "b_close_huge_wca4_c", "s_auc_big_wca4_c", "s_auc_huge_wca4_c", "s_open_big_wca4_c", "s_open_huge_wca4_c", "s_mid_big_wca4_c", "s_mid_huge_wca4_c", "s_close_big_wca4_c", "s_close_huge_wca4_c")),)


class L2CancelVRDayVXWCH0(_Base):
    """全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch0_c"
    cols = ("b_auc_big_wch0_c", "b_auc_huge_wch0_c", "b_open_big_wch0_c", "b_open_huge_wch0_c", "b_mid_big_wch0_c", "b_mid_huge_wch0_c", "b_close_big_wch0_c", "b_close_huge_wch0_c", "s_auc_big_wch0_c", "s_auc_huge_wch0_c", "s_open_big_wch0_c", "s_open_huge_wch0_c", "s_mid_big_wch0_c", "s_mid_huge_wch0_c", "s_close_big_wch0_c", "s_close_huge_wch0_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP ≤0.2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_wch0_c", "b_auc_huge_wch0_c", "b_open_big_wch0_c", "b_open_huge_wch0_c", "b_mid_big_wch0_c", "b_mid_huge_wch0_c", "b_close_big_wch0_c", "b_close_huge_wch0_c", "s_auc_big_wch0_c", "s_auc_huge_wch0_c", "s_open_big_wch0_c", "s_open_huge_wch0_c", "s_mid_big_wch0_c", "s_mid_huge_wch0_c", "s_close_big_wch0_c", "s_close_huge_wch0_c")),)


class L2CancelVRDayVXWCH1(_Base):
    """全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch1_c"
    cols = ("b_auc_big_wch1_c", "b_auc_huge_wch1_c", "b_open_big_wch1_c", "b_open_huge_wch1_c", "b_mid_big_wch1_c", "b_mid_huge_wch1_c", "b_close_big_wch1_c", "b_close_huge_wch1_c", "s_auc_big_wch1_c", "s_auc_huge_wch1_c", "s_open_big_wch1_c", "s_open_huge_wch1_c", "s_mid_big_wch1_c", "s_mid_huge_wch1_c", "s_close_big_wch1_c", "s_close_huge_wch1_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP 0.2–0.5% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_wch1_c", "b_auc_huge_wch1_c", "b_open_big_wch1_c", "b_open_huge_wch1_c", "b_mid_big_wch1_c", "b_mid_huge_wch1_c", "b_close_big_wch1_c", "b_close_huge_wch1_c", "s_auc_big_wch1_c", "s_auc_huge_wch1_c", "s_open_big_wch1_c", "s_open_huge_wch1_c", "s_mid_big_wch1_c", "s_mid_huge_wch1_c", "s_close_big_wch1_c", "s_close_huge_wch1_c")),)


class L2CancelVRDayVXWCH2(_Base):
    """全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch2_c"
    cols = ("b_auc_big_wch2_c", "b_auc_huge_wch2_c", "b_open_big_wch2_c", "b_open_huge_wch2_c", "b_mid_big_wch2_c", "b_mid_huge_wch2_c", "b_close_big_wch2_c", "b_close_huge_wch2_c", "s_auc_big_wch2_c", "s_auc_huge_wch2_c", "s_open_big_wch2_c", "s_open_huge_wch2_c", "s_mid_big_wch2_c", "s_mid_huge_wch2_c", "s_close_big_wch2_c", "s_close_huge_wch2_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP 0.5–1% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_wch2_c", "b_auc_huge_wch2_c", "b_open_big_wch2_c", "b_open_huge_wch2_c", "b_mid_big_wch2_c", "b_mid_huge_wch2_c", "b_close_big_wch2_c", "b_close_huge_wch2_c", "s_auc_big_wch2_c", "s_auc_huge_wch2_c", "s_open_big_wch2_c", "s_open_huge_wch2_c", "s_mid_big_wch2_c", "s_mid_huge_wch2_c", "s_close_big_wch2_c", "s_close_huge_wch2_c")),)


class L2CancelVRDayVXWCH3(_Base):
    """全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch3_c"
    cols = ("b_auc_big_wch3_c", "b_auc_huge_wch3_c", "b_open_big_wch3_c", "b_open_huge_wch3_c", "b_mid_big_wch3_c", "b_mid_huge_wch3_c", "b_close_big_wch3_c", "b_close_huge_wch3_c", "s_auc_big_wch3_c", "s_auc_huge_wch3_c", "s_open_big_wch3_c", "s_open_huge_wch3_c", "s_mid_big_wch3_c", "s_mid_huge_wch3_c", "s_close_big_wch3_c", "s_close_huge_wch3_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP 1–2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_wch3_c", "b_auc_huge_wch3_c", "b_open_big_wch3_c", "b_open_huge_wch3_c", "b_mid_big_wch3_c", "b_mid_huge_wch3_c", "b_close_big_wch3_c", "b_close_huge_wch3_c", "s_auc_big_wch3_c", "s_auc_huge_wch3_c", "s_open_big_wch3_c", "s_open_huge_wch3_c", "s_mid_big_wch3_c", "s_mid_huge_wch3_c", "s_close_big_wch3_c", "s_close_huge_wch3_c")),)


class L2CancelVRDayVXWCH4(_Base):
    """全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch4_c"
    cols = ("b_auc_big_wch4_c", "b_auc_huge_wch4_c", "b_open_big_wch4_c", "b_open_huge_wch4_c", "b_mid_big_wch4_c", "b_mid_huge_wch4_c", "b_close_big_wch4_c", "b_close_huge_wch4_c", "s_auc_big_wch4_c", "s_auc_huge_wch4_c", "s_open_big_wch4_c", "s_open_huge_wch4_c", "s_mid_big_wch4_c", "s_mid_huge_wch4_c", "s_close_big_wch4_c", "s_close_huge_wch4_c",)
    transform_desc = "滚动 VWAP 族 16 列求和: 全天 大单 ≥100 万 买卖合计 存活 ≤10 秒 撤单时刻离滚动 15 分钟 VWAP >2% 的撤单笔数。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_wch4_c", "b_auc_huge_wch4_c", "b_open_big_wch4_c", "b_open_huge_wch4_c", "b_mid_big_wch4_c", "b_mid_huge_wch4_c", "b_close_big_wch4_c", "b_close_huge_wch4_c", "s_auc_big_wch4_c", "s_auc_huge_wch4_c", "s_open_big_wch4_c", "s_open_huge_wch4_c", "s_mid_big_wch4_c", "s_mid_huge_wch4_c", "s_close_big_wch4_c", "s_close_huge_wch4_c")),)


class L2CancelVRDayVXAll(_Base):
    """全天 大单 ≥100 万 买卖合计 全部撤单笔数 (滚动 VWAP 六档合计, 含无参照; 滚动族占比的分母)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"
    cols = ("b_auc_big_woa0_c", "b_auc_big_woa1_c", "b_auc_big_woa2_c", "b_auc_big_woa3_c", "b_auc_big_woa4_c", "b_auc_big_woan_c", "b_auc_huge_woa0_c", "b_auc_huge_woa1_c", "b_auc_huge_woa2_c", "b_auc_huge_woa3_c", "b_auc_huge_woa4_c", "b_auc_huge_woan_c", "b_open_big_woa0_c", "b_open_big_woa1_c", "b_open_big_woa2_c", "b_open_big_woa3_c", "b_open_big_woa4_c", "b_open_big_woan_c", "b_open_huge_woa0_c", "b_open_huge_woa1_c", "b_open_huge_woa2_c", "b_open_huge_woa3_c", "b_open_huge_woa4_c", "b_open_huge_woan_c", "b_mid_big_woa0_c", "b_mid_big_woa1_c", "b_mid_big_woa2_c", "b_mid_big_woa3_c", "b_mid_big_woa4_c", "b_mid_big_woan_c", "b_mid_huge_woa0_c", "b_mid_huge_woa1_c", "b_mid_huge_woa2_c", "b_mid_huge_woa3_c", "b_mid_huge_woa4_c", "b_mid_huge_woan_c", "b_close_big_woa0_c", "b_close_big_woa1_c", "b_close_big_woa2_c", "b_close_big_woa3_c", "b_close_big_woa4_c", "b_close_big_woan_c", "b_close_huge_woa0_c", "b_close_huge_woa1_c", "b_close_huge_woa2_c", "b_close_huge_woa3_c", "b_close_huge_woa4_c", "b_close_huge_woan_c", "s_auc_big_woa0_c", "s_auc_big_woa1_c", "s_auc_big_woa2_c", "s_auc_big_woa3_c", "s_auc_big_woa4_c", "s_auc_big_woan_c", "s_auc_huge_woa0_c", "s_auc_huge_woa1_c", "s_auc_huge_woa2_c", "s_auc_huge_woa3_c", "s_auc_huge_woa4_c", "s_auc_huge_woan_c", "s_open_big_woa0_c", "s_open_big_woa1_c", "s_open_big_woa2_c", "s_open_big_woa3_c", "s_open_big_woa4_c", "s_open_big_woan_c", "s_open_huge_woa0_c", "s_open_huge_woa1_c", "s_open_huge_woa2_c", "s_open_huge_woa3_c", "s_open_huge_woa4_c", "s_open_huge_woan_c", "s_mid_big_woa0_c", "s_mid_big_woa1_c", "s_mid_big_woa2_c", "s_mid_big_woa3_c", "s_mid_big_woa4_c", "s_mid_big_woan_c", "s_mid_huge_woa0_c", "s_mid_huge_woa1_c", "s_mid_huge_woa2_c", "s_mid_huge_woa3_c", "s_mid_huge_woa4_c", "s_mid_huge_woan_c", "s_close_big_woa0_c", "s_close_big_woa1_c", "s_close_big_woa2_c", "s_close_big_woa3_c", "s_close_big_woa4_c", "s_close_big_woan_c", "s_close_huge_woa0_c", "s_close_huge_woa1_c", "s_close_huge_woa2_c", "s_close_huge_woa3_c", "s_close_huge_woa4_c", "s_close_huge_woan_c",)
    transform_desc = "滚动 VWAP 族 96 列求和: 全天 大单 ≥100 万 买卖合计 全部撤单笔数 (滚动 VWAP 六档合计, 含无参照; 滚动族占比的分母)。 按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", "b_auc_big_woa0_c", "b_auc_big_woa1_c", "b_auc_big_woa2_c", "b_auc_big_woa3_c", "b_auc_big_woa4_c", "b_auc_big_woan_c", "b_auc_huge_woa0_c", "b_auc_huge_woa1_c", "b_auc_huge_woa2_c", "b_auc_huge_woa3_c", "b_auc_huge_woa4_c", "b_auc_huge_woan_c", "b_open_big_woa0_c", "b_open_big_woa1_c", "b_open_big_woa2_c", "b_open_big_woa3_c", "b_open_big_woa4_c", "b_open_big_woan_c", "b_open_huge_woa0_c", "b_open_huge_woa1_c", "b_open_huge_woa2_c", "b_open_huge_woa3_c", "b_open_huge_woa4_c", "b_open_huge_woan_c", "b_mid_big_woa0_c", "b_mid_big_woa1_c", "b_mid_big_woa2_c", "b_mid_big_woa3_c", "b_mid_big_woa4_c", "b_mid_big_woan_c", "b_mid_huge_woa0_c", "b_mid_huge_woa1_c", "b_mid_huge_woa2_c", "b_mid_huge_woa3_c", "b_mid_huge_woa4_c", "b_mid_huge_woan_c", "b_close_big_woa0_c", "b_close_big_woa1_c", "b_close_big_woa2_c", "b_close_big_woa3_c", "b_close_big_woa4_c", "b_close_big_woan_c", "b_close_huge_woa0_c", "b_close_huge_woa1_c", "b_close_huge_woa2_c", "b_close_huge_woa3_c", "b_close_huge_woa4_c", "b_close_huge_woan_c", "s_auc_big_woa0_c", "s_auc_big_woa1_c", "s_auc_big_woa2_c", "s_auc_big_woa3_c", "s_auc_big_woa4_c", "s_auc_big_woan_c", "s_auc_huge_woa0_c", "s_auc_huge_woa1_c", "s_auc_huge_woa2_c", "s_auc_huge_woa3_c", "s_auc_huge_woa4_c", "s_auc_huge_woan_c", "s_open_big_woa0_c", "s_open_big_woa1_c", "s_open_big_woa2_c", "s_open_big_woa3_c", "s_open_big_woa4_c", "s_open_big_woan_c", "s_open_huge_woa0_c", "s_open_huge_woa1_c", "s_open_huge_woa2_c", "s_open_huge_woa3_c", "s_open_huge_woa4_c", "s_open_huge_woan_c", "s_mid_big_woa0_c", "s_mid_big_woa1_c", "s_mid_big_woa2_c", "s_mid_big_woa3_c", "s_mid_big_woa4_c", "s_mid_big_woan_c", "s_mid_huge_woa0_c", "s_mid_huge_woa1_c", "s_mid_huge_woa2_c", "s_mid_huge_woa3_c", "s_mid_huge_woa4_c", "s_mid_huge_woan_c", "s_close_big_woa0_c", "s_close_big_woa1_c", "s_close_big_woa2_c", "s_close_big_woa3_c", "s_close_big_woa4_c", "s_close_big_woan_c", "s_close_huge_woa0_c", "s_close_huge_woa1_c", "s_close_huge_woa2_c", "s_close_huge_woa3_c", "s_close_huge_woa4_c", "s_close_huge_woan_c")),)


# ═══════ 小单 贴市 × 近 5 分钟涨跌族 (2026-10-14, 研究 SPEC E25; raw 列 t_{时段}_tiny_mk{距离档}{涨跌档}_{c|a}, 买卖合计) ═══════
# 贴市距离 = |委托价 − 下单所在分钟的成交均价| / 均价 (右闭: 0 ≤0.1% / 1 0.1–0.5% / 2 >0.5% / n 无参照或占位价);
# 涨跌 = 下单前近 5 分钟股价涨跌幅绝对值 (只用已收盘分钟线; 右闭: 0 ≤0.5% / 1 0.5–1% / 2 >1% / n 无参照)。
# 小单 = 委托金额 <4 万 (含占位价委托, 同正式因子); 存活不限。每个时段 16 格之和 = 该时段小单全部撤单。
_MK_NOTE = _NOTE + (
    "贴市距离用下单所在分钟的成交均价 (含下单后几十秒成交, 只用于给订单分类, 信号收盘后才用); 涨跌只用已收盘分钟线, 开盘不足 5 根用第一根",
    "09:31 前下单没有已收盘分钟线, 距离与涨跌都归无参照 n; 占位价委托 (深市市价 / 本方最优 / 委托价 <=0) 距离归 n",
)


class _MkBase(_Base):
    known_limitations = _MK_NOTE


class L2CancelMkNearDayC(_MkBase):
    """小单 · 贴市 (委托价离下单所在分钟均价 ≤0.1%) · 全天撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_near_day_c"
    cols = ('t_auc_tiny_mk00_c', 't_auc_tiny_mk01_c', 't_auc_tiny_mk02_c', 't_auc_tiny_mk0n_c', 't_open_tiny_mk00_c', 't_open_tiny_mk01_c', 't_open_tiny_mk02_c', 't_open_tiny_mk0n_c', 't_mid_tiny_mk00_c', 't_mid_tiny_mk01_c', 't_mid_tiny_mk02_c', 't_mid_tiny_mk0n_c', 't_close_tiny_mk00_c', 't_close_tiny_mk01_c', 't_close_tiny_mk02_c', 't_close_tiny_mk0n_c')
    transform_desc = "贴市 × 涨跌族 16 列求和: 小单 · 贴市 (委托价离下单所在分钟均价 ≤0.1%) · 全天撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkNearDayA(_MkBase):
    """小单 · 贴市 (委托价离下单所在分钟均价 ≤0.1%) · 全天被撤委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_near_day_a"
    cols = ('t_auc_tiny_mk00_a', 't_auc_tiny_mk01_a', 't_auc_tiny_mk02_a', 't_auc_tiny_mk0n_a', 't_open_tiny_mk00_a', 't_open_tiny_mk01_a', 't_open_tiny_mk02_a', 't_open_tiny_mk0n_a', 't_mid_tiny_mk00_a', 't_mid_tiny_mk01_a', 't_mid_tiny_mk02_a', 't_mid_tiny_mk0n_a', 't_close_tiny_mk00_a', 't_close_tiny_mk01_a', 't_close_tiny_mk02_a', 't_close_tiny_mk0n_a')
    transform_desc = "贴市 × 涨跌族 16 列求和: 小单 · 贴市 (委托价离下单所在分钟均价 ≤0.1%) · 全天被撤委托金额。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkNearOpenC(_MkBase):
    """小单 · 贴市 (委托价离下单所在分钟均价 ≤0.1%) · 开盘 9:30–10:00 下单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_near_open_c"
    cols = ('t_open_tiny_mk00_c', 't_open_tiny_mk01_c', 't_open_tiny_mk02_c', 't_open_tiny_mk0n_c')
    transform_desc = "贴市 × 涨跌族 4 列求和: 小单 · 贴市 (委托价离下单所在分钟均价 ≤0.1%) · 开盘 9:30–10:00 下单的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkNearCloseC(_MkBase):
    """小单 · 贴市 (委托价离下单所在分钟均价 ≤0.1%) · 尾盘 14:30–15:00 下单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_near_close_c"
    cols = ('t_close_tiny_mk00_c', 't_close_tiny_mk01_c', 't_close_tiny_mk02_c', 't_close_tiny_mk0n_c')
    transform_desc = "贴市 × 涨跌族 4 列求和: 小单 · 贴市 (委托价离下单所在分钟均价 ≤0.1%) · 尾盘 14:30–15:00 下单的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkFarDayC(_MkBase):
    """小单 · 非贴市 (离下单所在分钟均价 >0.1%, 不含无参照与占位价) · 全天撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_far_day_c"
    cols = ('t_auc_tiny_mk10_c', 't_auc_tiny_mk11_c', 't_auc_tiny_mk12_c', 't_auc_tiny_mk1n_c', 't_auc_tiny_mk20_c', 't_auc_tiny_mk21_c', 't_auc_tiny_mk22_c', 't_auc_tiny_mk2n_c', 't_open_tiny_mk10_c', 't_open_tiny_mk11_c', 't_open_tiny_mk12_c', 't_open_tiny_mk1n_c', 't_open_tiny_mk20_c', 't_open_tiny_mk21_c', 't_open_tiny_mk22_c', 't_open_tiny_mk2n_c', 't_mid_tiny_mk10_c', 't_mid_tiny_mk11_c', 't_mid_tiny_mk12_c', 't_mid_tiny_mk1n_c', 't_mid_tiny_mk20_c', 't_mid_tiny_mk21_c', 't_mid_tiny_mk22_c', 't_mid_tiny_mk2n_c', 't_close_tiny_mk10_c', 't_close_tiny_mk11_c', 't_close_tiny_mk12_c', 't_close_tiny_mk1n_c', 't_close_tiny_mk20_c', 't_close_tiny_mk21_c', 't_close_tiny_mk22_c', 't_close_tiny_mk2n_c')
    transform_desc = "贴市 × 涨跌族 32 列求和: 小单 · 非贴市 (离下单所在分钟均价 >0.1%, 不含无参照与占位价) · 全天撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkFarDayA(_MkBase):
    """小单 · 非贴市 (离下单所在分钟均价 >0.1%, 不含无参照与占位价) · 全天被撤委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_far_day_a"
    cols = ('t_auc_tiny_mk10_a', 't_auc_tiny_mk11_a', 't_auc_tiny_mk12_a', 't_auc_tiny_mk1n_a', 't_auc_tiny_mk20_a', 't_auc_tiny_mk21_a', 't_auc_tiny_mk22_a', 't_auc_tiny_mk2n_a', 't_open_tiny_mk10_a', 't_open_tiny_mk11_a', 't_open_tiny_mk12_a', 't_open_tiny_mk1n_a', 't_open_tiny_mk20_a', 't_open_tiny_mk21_a', 't_open_tiny_mk22_a', 't_open_tiny_mk2n_a', 't_mid_tiny_mk10_a', 't_mid_tiny_mk11_a', 't_mid_tiny_mk12_a', 't_mid_tiny_mk1n_a', 't_mid_tiny_mk20_a', 't_mid_tiny_mk21_a', 't_mid_tiny_mk22_a', 't_mid_tiny_mk2n_a', 't_close_tiny_mk10_a', 't_close_tiny_mk11_a', 't_close_tiny_mk12_a', 't_close_tiny_mk1n_a', 't_close_tiny_mk20_a', 't_close_tiny_mk21_a', 't_close_tiny_mk22_a', 't_close_tiny_mk2n_a')
    transform_desc = "贴市 × 涨跌族 32 列求和: 小单 · 非贴市 (离下单所在分钟均价 >0.1%, 不含无参照与占位价) · 全天被撤委托金额。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkFarOpenC(_MkBase):
    """小单 · 非贴市 (离下单所在分钟均价 >0.1%, 不含无参照与占位价) · 开盘 9:30–10:00 下单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_far_open_c"
    cols = ('t_open_tiny_mk10_c', 't_open_tiny_mk11_c', 't_open_tiny_mk12_c', 't_open_tiny_mk1n_c', 't_open_tiny_mk20_c', 't_open_tiny_mk21_c', 't_open_tiny_mk22_c', 't_open_tiny_mk2n_c')
    transform_desc = "贴市 × 涨跌族 8 列求和: 小单 · 非贴市 (离下单所在分钟均价 >0.1%, 不含无参照与占位价) · 开盘 9:30–10:00 下单的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkFarCloseC(_MkBase):
    """小单 · 非贴市 (离下单所在分钟均价 >0.1%, 不含无参照与占位价) · 尾盘 14:30–15:00 下单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_far_close_c"
    cols = ('t_close_tiny_mk10_c', 't_close_tiny_mk11_c', 't_close_tiny_mk12_c', 't_close_tiny_mk1n_c', 't_close_tiny_mk20_c', 't_close_tiny_mk21_c', 't_close_tiny_mk22_c', 't_close_tiny_mk2n_c')
    transform_desc = "贴市 × 涨跌族 8 列求和: 小单 · 非贴市 (离下单所在分钟均价 >0.1%, 不含无参照与占位价) · 尾盘 14:30–15:00 下单的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkCalmDayC(_MkBase):
    """小单 · 平静 (下单前近 5 分钟涨跌 ≤0.5%) · 全天撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_calm_day_c"
    cols = ('t_auc_tiny_mk00_c', 't_auc_tiny_mk10_c', 't_auc_tiny_mk20_c', 't_auc_tiny_mkn0_c', 't_open_tiny_mk00_c', 't_open_tiny_mk10_c', 't_open_tiny_mk20_c', 't_open_tiny_mkn0_c', 't_mid_tiny_mk00_c', 't_mid_tiny_mk10_c', 't_mid_tiny_mk20_c', 't_mid_tiny_mkn0_c', 't_close_tiny_mk00_c', 't_close_tiny_mk10_c', 't_close_tiny_mk20_c', 't_close_tiny_mkn0_c')
    transform_desc = "贴市 × 涨跌族 16 列求和: 小单 · 平静 (下单前近 5 分钟涨跌 ≤0.5%) · 全天撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkCalmDayA(_MkBase):
    """小单 · 平静 (下单前近 5 分钟涨跌 ≤0.5%) · 全天被撤委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_calm_day_a"
    cols = ('t_auc_tiny_mk00_a', 't_auc_tiny_mk10_a', 't_auc_tiny_mk20_a', 't_auc_tiny_mkn0_a', 't_open_tiny_mk00_a', 't_open_tiny_mk10_a', 't_open_tiny_mk20_a', 't_open_tiny_mkn0_a', 't_mid_tiny_mk00_a', 't_mid_tiny_mk10_a', 't_mid_tiny_mk20_a', 't_mid_tiny_mkn0_a', 't_close_tiny_mk00_a', 't_close_tiny_mk10_a', 't_close_tiny_mk20_a', 't_close_tiny_mkn0_a')
    transform_desc = "贴市 × 涨跌族 16 列求和: 小单 · 平静 (下单前近 5 分钟涨跌 ≤0.5%) · 全天被撤委托金额。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkCalmOpenC(_MkBase):
    """小单 · 平静 (下单前近 5 分钟涨跌 ≤0.5%) · 开盘 9:30–10:00 下单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_calm_open_c"
    cols = ('t_open_tiny_mk00_c', 't_open_tiny_mk10_c', 't_open_tiny_mk20_c', 't_open_tiny_mkn0_c')
    transform_desc = "贴市 × 涨跌族 4 列求和: 小单 · 平静 (下单前近 5 分钟涨跌 ≤0.5%) · 开盘 9:30–10:00 下单的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkCalmCloseC(_MkBase):
    """小单 · 平静 (下单前近 5 分钟涨跌 ≤0.5%) · 尾盘 14:30–15:00 下单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_calm_close_c"
    cols = ('t_close_tiny_mk00_c', 't_close_tiny_mk10_c', 't_close_tiny_mk20_c', 't_close_tiny_mkn0_c')
    transform_desc = "贴市 × 涨跌族 4 列求和: 小单 · 平静 (下单前近 5 分钟涨跌 ≤0.5%) · 尾盘 14:30–15:00 下单的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkMv05DayC(_MkBase):
    """小单 · 波动 (下单前近 5 分钟涨跌 >0.5%) · 全天撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_mv05_day_c"
    cols = ('t_auc_tiny_mk01_c', 't_auc_tiny_mk02_c', 't_auc_tiny_mk11_c', 't_auc_tiny_mk12_c', 't_auc_tiny_mk21_c', 't_auc_tiny_mk22_c', 't_auc_tiny_mkn1_c', 't_auc_tiny_mkn2_c', 't_open_tiny_mk01_c', 't_open_tiny_mk02_c', 't_open_tiny_mk11_c', 't_open_tiny_mk12_c', 't_open_tiny_mk21_c', 't_open_tiny_mk22_c', 't_open_tiny_mkn1_c', 't_open_tiny_mkn2_c', 't_mid_tiny_mk01_c', 't_mid_tiny_mk02_c', 't_mid_tiny_mk11_c', 't_mid_tiny_mk12_c', 't_mid_tiny_mk21_c', 't_mid_tiny_mk22_c', 't_mid_tiny_mkn1_c', 't_mid_tiny_mkn2_c', 't_close_tiny_mk01_c', 't_close_tiny_mk02_c', 't_close_tiny_mk11_c', 't_close_tiny_mk12_c', 't_close_tiny_mk21_c', 't_close_tiny_mk22_c', 't_close_tiny_mkn1_c', 't_close_tiny_mkn2_c')
    transform_desc = "贴市 × 涨跌族 32 列求和: 小单 · 波动 (下单前近 5 分钟涨跌 >0.5%) · 全天撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkMv05DayA(_MkBase):
    """小单 · 波动 (下单前近 5 分钟涨跌 >0.5%) · 全天被撤委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_mv05_day_a"
    cols = ('t_auc_tiny_mk01_a', 't_auc_tiny_mk02_a', 't_auc_tiny_mk11_a', 't_auc_tiny_mk12_a', 't_auc_tiny_mk21_a', 't_auc_tiny_mk22_a', 't_auc_tiny_mkn1_a', 't_auc_tiny_mkn2_a', 't_open_tiny_mk01_a', 't_open_tiny_mk02_a', 't_open_tiny_mk11_a', 't_open_tiny_mk12_a', 't_open_tiny_mk21_a', 't_open_tiny_mk22_a', 't_open_tiny_mkn1_a', 't_open_tiny_mkn2_a', 't_mid_tiny_mk01_a', 't_mid_tiny_mk02_a', 't_mid_tiny_mk11_a', 't_mid_tiny_mk12_a', 't_mid_tiny_mk21_a', 't_mid_tiny_mk22_a', 't_mid_tiny_mkn1_a', 't_mid_tiny_mkn2_a', 't_close_tiny_mk01_a', 't_close_tiny_mk02_a', 't_close_tiny_mk11_a', 't_close_tiny_mk12_a', 't_close_tiny_mk21_a', 't_close_tiny_mk22_a', 't_close_tiny_mkn1_a', 't_close_tiny_mkn2_a')
    transform_desc = "贴市 × 涨跌族 32 列求和: 小单 · 波动 (下单前近 5 分钟涨跌 >0.5%) · 全天被撤委托金额。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkMv05OpenC(_MkBase):
    """小单 · 波动 (下单前近 5 分钟涨跌 >0.5%) · 开盘 9:30–10:00 下单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_mv05_open_c"
    cols = ('t_open_tiny_mk01_c', 't_open_tiny_mk02_c', 't_open_tiny_mk11_c', 't_open_tiny_mk12_c', 't_open_tiny_mk21_c', 't_open_tiny_mk22_c', 't_open_tiny_mkn1_c', 't_open_tiny_mkn2_c')
    transform_desc = "贴市 × 涨跌族 8 列求和: 小单 · 波动 (下单前近 5 分钟涨跌 >0.5%) · 开盘 9:30–10:00 下单的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkMv05CloseC(_MkBase):
    """小单 · 波动 (下单前近 5 分钟涨跌 >0.5%) · 尾盘 14:30–15:00 下单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_mv05_close_c"
    cols = ('t_close_tiny_mk01_c', 't_close_tiny_mk02_c', 't_close_tiny_mk11_c', 't_close_tiny_mk12_c', 't_close_tiny_mk21_c', 't_close_tiny_mk22_c', 't_close_tiny_mkn1_c', 't_close_tiny_mkn2_c')
    transform_desc = "贴市 × 涨跌族 8 列求和: 小单 · 波动 (下单前近 5 分钟涨跌 >0.5%) · 尾盘 14:30–15:00 下单的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkMv10DayC(_MkBase):
    """小单 · 大幅波动 (下单前近 5 分钟涨跌 >1%) · 全天撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_mv10_day_c"
    cols = ('t_auc_tiny_mk02_c', 't_auc_tiny_mk12_c', 't_auc_tiny_mk22_c', 't_auc_tiny_mkn2_c', 't_open_tiny_mk02_c', 't_open_tiny_mk12_c', 't_open_tiny_mk22_c', 't_open_tiny_mkn2_c', 't_mid_tiny_mk02_c', 't_mid_tiny_mk12_c', 't_mid_tiny_mk22_c', 't_mid_tiny_mkn2_c', 't_close_tiny_mk02_c', 't_close_tiny_mk12_c', 't_close_tiny_mk22_c', 't_close_tiny_mkn2_c')
    transform_desc = "贴市 × 涨跌族 16 列求和: 小单 · 大幅波动 (下单前近 5 分钟涨跌 >1%) · 全天撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkMv10DayA(_MkBase):
    """小单 · 大幅波动 (下单前近 5 分钟涨跌 >1%) · 全天被撤委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_mv10_day_a"
    cols = ('t_auc_tiny_mk02_a', 't_auc_tiny_mk12_a', 't_auc_tiny_mk22_a', 't_auc_tiny_mkn2_a', 't_open_tiny_mk02_a', 't_open_tiny_mk12_a', 't_open_tiny_mk22_a', 't_open_tiny_mkn2_a', 't_mid_tiny_mk02_a', 't_mid_tiny_mk12_a', 't_mid_tiny_mk22_a', 't_mid_tiny_mkn2_a', 't_close_tiny_mk02_a', 't_close_tiny_mk12_a', 't_close_tiny_mk22_a', 't_close_tiny_mkn2_a')
    transform_desc = "贴市 × 涨跌族 16 列求和: 小单 · 大幅波动 (下单前近 5 分钟涨跌 >1%) · 全天被撤委托金额。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkMv10OpenC(_MkBase):
    """小单 · 大幅波动 (下单前近 5 分钟涨跌 >1%) · 开盘 9:30–10:00 下单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_mv10_open_c"
    cols = ('t_open_tiny_mk02_c', 't_open_tiny_mk12_c', 't_open_tiny_mk22_c', 't_open_tiny_mkn2_c')
    transform_desc = "贴市 × 涨跌族 4 列求和: 小单 · 大幅波动 (下单前近 5 分钟涨跌 >1%) · 开盘 9:30–10:00 下单的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkMv10CloseC(_MkBase):
    """小单 · 大幅波动 (下单前近 5 分钟涨跌 >1%) · 尾盘 14:30–15:00 下单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_mv10_close_c"
    cols = ('t_close_tiny_mk02_c', 't_close_tiny_mk12_c', 't_close_tiny_mk22_c', 't_close_tiny_mkn2_c')
    transform_desc = "贴市 × 涨跌族 4 列求和: 小单 · 大幅波动 (下单前近 5 分钟涨跌 >1%) · 尾盘 14:30–15:00 下单的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkAllDayC(_MkBase):
    """小单 · 全部小单 (16 格合计, 对照) · 全天撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_all_day_c"
    cols = ('t_auc_tiny_mk00_c', 't_auc_tiny_mk01_c', 't_auc_tiny_mk02_c', 't_auc_tiny_mk0n_c', 't_auc_tiny_mk10_c', 't_auc_tiny_mk11_c', 't_auc_tiny_mk12_c', 't_auc_tiny_mk1n_c', 't_auc_tiny_mk20_c', 't_auc_tiny_mk21_c', 't_auc_tiny_mk22_c', 't_auc_tiny_mk2n_c', 't_auc_tiny_mkn0_c', 't_auc_tiny_mkn1_c', 't_auc_tiny_mkn2_c', 't_auc_tiny_mknn_c', 't_open_tiny_mk00_c', 't_open_tiny_mk01_c', 't_open_tiny_mk02_c', 't_open_tiny_mk0n_c', 't_open_tiny_mk10_c', 't_open_tiny_mk11_c', 't_open_tiny_mk12_c', 't_open_tiny_mk1n_c', 't_open_tiny_mk20_c', 't_open_tiny_mk21_c', 't_open_tiny_mk22_c', 't_open_tiny_mk2n_c', 't_open_tiny_mkn0_c', 't_open_tiny_mkn1_c', 't_open_tiny_mkn2_c', 't_open_tiny_mknn_c', 't_mid_tiny_mk00_c', 't_mid_tiny_mk01_c', 't_mid_tiny_mk02_c', 't_mid_tiny_mk0n_c', 't_mid_tiny_mk10_c', 't_mid_tiny_mk11_c', 't_mid_tiny_mk12_c', 't_mid_tiny_mk1n_c', 't_mid_tiny_mk20_c', 't_mid_tiny_mk21_c', 't_mid_tiny_mk22_c', 't_mid_tiny_mk2n_c', 't_mid_tiny_mkn0_c', 't_mid_tiny_mkn1_c', 't_mid_tiny_mkn2_c', 't_mid_tiny_mknn_c', 't_close_tiny_mk00_c', 't_close_tiny_mk01_c', 't_close_tiny_mk02_c', 't_close_tiny_mk0n_c', 't_close_tiny_mk10_c', 't_close_tiny_mk11_c', 't_close_tiny_mk12_c', 't_close_tiny_mk1n_c', 't_close_tiny_mk20_c', 't_close_tiny_mk21_c', 't_close_tiny_mk22_c', 't_close_tiny_mk2n_c', 't_close_tiny_mkn0_c', 't_close_tiny_mkn1_c', 't_close_tiny_mkn2_c', 't_close_tiny_mknn_c')
    transform_desc = "贴市 × 涨跌族 64 列求和: 小单 · 全部小单 (16 格合计, 对照) · 全天撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkAllDayA(_MkBase):
    """小单 · 全部小单 (16 格合计, 对照) · 全天被撤委托金额。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_all_day_a"
    cols = ('t_auc_tiny_mk00_a', 't_auc_tiny_mk01_a', 't_auc_tiny_mk02_a', 't_auc_tiny_mk0n_a', 't_auc_tiny_mk10_a', 't_auc_tiny_mk11_a', 't_auc_tiny_mk12_a', 't_auc_tiny_mk1n_a', 't_auc_tiny_mk20_a', 't_auc_tiny_mk21_a', 't_auc_tiny_mk22_a', 't_auc_tiny_mk2n_a', 't_auc_tiny_mkn0_a', 't_auc_tiny_mkn1_a', 't_auc_tiny_mkn2_a', 't_auc_tiny_mknn_a', 't_open_tiny_mk00_a', 't_open_tiny_mk01_a', 't_open_tiny_mk02_a', 't_open_tiny_mk0n_a', 't_open_tiny_mk10_a', 't_open_tiny_mk11_a', 't_open_tiny_mk12_a', 't_open_tiny_mk1n_a', 't_open_tiny_mk20_a', 't_open_tiny_mk21_a', 't_open_tiny_mk22_a', 't_open_tiny_mk2n_a', 't_open_tiny_mkn0_a', 't_open_tiny_mkn1_a', 't_open_tiny_mkn2_a', 't_open_tiny_mknn_a', 't_mid_tiny_mk00_a', 't_mid_tiny_mk01_a', 't_mid_tiny_mk02_a', 't_mid_tiny_mk0n_a', 't_mid_tiny_mk10_a', 't_mid_tiny_mk11_a', 't_mid_tiny_mk12_a', 't_mid_tiny_mk1n_a', 't_mid_tiny_mk20_a', 't_mid_tiny_mk21_a', 't_mid_tiny_mk22_a', 't_mid_tiny_mk2n_a', 't_mid_tiny_mkn0_a', 't_mid_tiny_mkn1_a', 't_mid_tiny_mkn2_a', 't_mid_tiny_mknn_a', 't_close_tiny_mk00_a', 't_close_tiny_mk01_a', 't_close_tiny_mk02_a', 't_close_tiny_mk0n_a', 't_close_tiny_mk10_a', 't_close_tiny_mk11_a', 't_close_tiny_mk12_a', 't_close_tiny_mk1n_a', 't_close_tiny_mk20_a', 't_close_tiny_mk21_a', 't_close_tiny_mk22_a', 't_close_tiny_mk2n_a', 't_close_tiny_mkn0_a', 't_close_tiny_mkn1_a', 't_close_tiny_mkn2_a', 't_close_tiny_mknn_a')
    transform_desc = "贴市 × 涨跌族 64 列求和: 小单 · 全部小单 (16 格合计, 对照) · 全天被撤委托金额。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkAllOpenC(_MkBase):
    """小单 · 全部小单 (16 格合计, 对照) · 开盘 9:30–10:00 下单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_all_open_c"
    cols = ('t_open_tiny_mk00_c', 't_open_tiny_mk01_c', 't_open_tiny_mk02_c', 't_open_tiny_mk0n_c', 't_open_tiny_mk10_c', 't_open_tiny_mk11_c', 't_open_tiny_mk12_c', 't_open_tiny_mk1n_c', 't_open_tiny_mk20_c', 't_open_tiny_mk21_c', 't_open_tiny_mk22_c', 't_open_tiny_mk2n_c', 't_open_tiny_mkn0_c', 't_open_tiny_mkn1_c', 't_open_tiny_mkn2_c', 't_open_tiny_mknn_c')
    transform_desc = "贴市 × 涨跌族 16 列求和: 小单 · 全部小单 (16 格合计, 对照) · 开盘 9:30–10:00 下单的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkAllCloseC(_MkBase):
    """小单 · 全部小单 (16 格合计, 对照) · 尾盘 14:30–15:00 下单的撤单笔数。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mk_all_close_c"
    cols = ('t_close_tiny_mk00_c', 't_close_tiny_mk01_c', 't_close_tiny_mk02_c', 't_close_tiny_mk0n_c', 't_close_tiny_mk10_c', 't_close_tiny_mk11_c', 't_close_tiny_mk12_c', 't_close_tiny_mk1n_c', 't_close_tiny_mk20_c', 't_close_tiny_mk21_c', 't_close_tiny_mk22_c', 't_close_tiny_mk2n_c', 't_close_tiny_mkn0_c', 't_close_tiny_mkn1_c', 't_close_tiny_mkn2_c', 't_close_tiny_mknn_c')
    transform_desc = "贴市 × 涨跌族 16 列求和: 小单 · 全部小单 (16 格合计, 对照) · 尾盘 14:30–15:00 下单的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


# ═══════ 大单 贴市 × 近 5 分钟涨跌族 (2026-10-14, 研究 SPEC E26 沪深300 增强; raw 列 t_{时段}_vx_mk{距离档}{涨跌档}{存活}_c) ═══════
class L2CancelMkvxOpenNearMv05H(_MkBase):
    """大单 ≥100 万 · 开盘 9:30–10:00 下单 · 存活 ≤10 秒 · 贴市 ≤0.1% · 下单前近 5 分钟涨跌 >0.5% 的撤单笔数 (买卖合计; 占位价与 09:31 前下单不计)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mkvx_open_near_mv05_h_c"
    cols = ('t_open_vx_mk01h_c', 't_open_vx_mk02h_c')
    transform_desc = "大单贴市 × 涨跌族 2 列求和: ≥100 万 · 开盘 · ≤10 秒 · 贴市 ≤0.1% · 近 5 分钟涨跌 >0.5% 的撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)


class L2CancelMkvxOpenAllH(_MkBase):
    """大单 ≥100 万 · 开盘 9:30–10:00 下单 · 存活 ≤10 秒 的全部撤单笔数 (16 格合计, 含无参照与占位价)。"""

    matrix_name = "ugreen_cn_eq_stock_l2cancel_1d_mkvx_open_all_h_c"
    cols = ('t_open_vx_mk00h_c', 't_open_vx_mk01h_c', 't_open_vx_mk02h_c', 't_open_vx_mk0nh_c', 't_open_vx_mk10h_c', 't_open_vx_mk11h_c', 't_open_vx_mk12h_c', 't_open_vx_mk1nh_c', 't_open_vx_mk20h_c', 't_open_vx_mk21h_c', 't_open_vx_mk22h_c', 't_open_vx_mk2nh_c', 't_open_vx_mkn0h_c', 't_open_vx_mkn1h_c', 't_open_vx_mkn2h_c', 't_open_vx_mknnh_c')
    transform_desc = "大单贴市 × 涨跌族 16 列求和: ≥100 万 · 开盘 · ≤10 秒 的全部撤单笔数。按 date x symbol pivot"
    dependencies = (MatrixDependency(ref=".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir", ref_type="raw",
                                     fields=("date", "symbol", *cols)),)

