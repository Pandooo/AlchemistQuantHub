"""龙虎榜席位 × L2 订单行为 · 各类参与者买卖强度 (owner: LHBFP_TRIAL, 单类 8 产出)。

来源: 研究项目 ``factor/panyue/lhb_l2_fingerprint`` (SPEC §4.27, E24) 的模型输出 ——
以龙虎榜单日榜的席位披露金额为标签 (在榜 = 精确金额, 没进前五 = 低于榜上最后一名的上限观测),
对 L2 逐笔委托 / 成交的总量与占比特征做线性回归; 按年滚动 (过去 2 年训练 → 下一年应用),
应用到全 A 每个票-日。强度 = 该类参与者在该侧的金额占当日成交额比例的估计值。

本类只做直转: 读研究结果域 ``.data/factor/result/research/panyue/lhb_l2_fingerprint/strength_<群体>_<方向>.parquet``
(由 ``exploration/amtreg.py roll`` 经 CacheWriter 写出; 行 = 交易日, 列 = 米筐代码) → 标准 matrix 形态。
上游的 L2 第一层聚合是事件级本地缓存, 不在 matrix 层; 重建强度本身请走 ``amtreg.py rawall → xall → roll``。

群体: inst 机构专用 / quant 量化通道 (中金上海分公司 + 华鑫上海分公司) / lasa 散户 (拉萨系营业部) / connect 北向 (沪深股通专用)。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.runtime.paths import research_result_dir

_GROUP_CN = {"inst": "机构", "quant": "量化通道", "lasa": "散户 (拉萨系)", "connect": "北向 (沪深股通)"}
_SIDE_CN = {"buy": "买入", "sell": "卖出"}


def _md(group: str, side: str) -> dict:
    return {
        "transform_desc": (
            f"{_GROUP_CN[group]}{_SIDE_CN[side]}强度: 模型估计的「{_GROUP_CN[group]}在{_SIDE_CN[side]}一侧的金额占当日成交额的比例」。"
            "由 L2 逐笔委托 / 成交特征经按年滚动的线性模型得出, 模型只用应用年之前的龙虎榜数据训练。"
        ),
    }


class LhbfpStrengthMatrix(BaseMatrix):
    """全 A 每日 8 个买卖强度 = {机构, 量化通道, 散户, 北向} × {买, 卖}。"""

    matrix_name = "lhbfp_cn_eq_stock_strength_1d_inst_buy"
    matrix_class = "factor"
    source = "lhbfp"
    author = "panyue"
    owner_code = "LHBFP_TRIAL"
    form = "OTV"
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build lhbfp_cn_eq_stock_strength_1d_inst_buy --force"
    matrix_source = "factor/panyue/lhb_l2_fingerprint 研究结果域 strength_<群体>_<方向>.parquet (模型输出)"
    transform_desc = "各类参与者买卖强度 (占当日成交额比例的估计), 研究结果直转"
    derivation = (
        "① 龙虎榜单日榜席位披露金额作标签: 在榜取 ln(披露金额 ÷ 当日成交额), 上榜但没进前五作为「低于榜上最后一名」的上限观测; "
        "② 特征 = L2 逐笔委托 / 成交的总量与占比, 取 ln(今天 ÷ 此前 60 日同一半小时的中位数), 全天 8 个半小时加总; "
        "③ 带上限观测的线性回归, 按年滚动 (应用年 Y 的模型只用 Y 之前的数据: 2022 ← 2020~2021 (沪市 2021-07-23 起), 2023 ← 2021~2022, 2024 ← 2022~2023, 2025 ← 2023~2024, 2026 ← 2024~2025; SPEC §4.33); "
        "④ 强度 = exp(预测值)。详见 SPEC §4.24–§4.27。"
    )
    scope = "深市 + 沪市 (含科创板) 全部股票, 不含北交所; 2022-01-04 起 (沪市约 2021-08 下旬起才有可算的票-日, 故 2022 年起两市齐全)"
    adjusted = "不涉及价格 (比例量)"
    frequency = "1d"
    known_limitations = (
        "只在上了龙虎榜的票-日上检验过 (在榜内金额占比的排序相关约 0.4, 区分该类席位在不在前五的猜对率约 0.76); 未上榜票-日的数值是外推, 无真值可验。",
        "只宜用相对高低 (同一天不同股票之间 / 同一股票不同日子之间), 绝对水平不可当真: 在榜票-日上强度中位数约为实际占比的一半。",
        "极少数票-日的值大于 1 (占比不可能超过 100%), 来自特征极端的票-日取指数后的放大, 未截断。",
        "买卖两个方向不足 4 个半小时有值的票-日 (停牌 / 极不活跃 / 上市不足 20 个交易日) 为空。",
        "当日收盘后才能算出 (用到全天逐笔数据): ann_date == biz_date == 交易日, 只能用于 T 日收盘后的判断。",
        "量化通道只含两个营业部席位; 「拉萨系」是散户通道的近似; 机构与北向的强度含一部分「该股近期一直如此」的成分。",
    )
    # 产出名必须是字符串字面量 (类注册按 AST 扫描)
    outputs = (
        MatrixOutput(matrix_name="lhbfp_cn_eq_stock_strength_1d_inst_buy", md_overrides=_md("inst", "buy")),
        MatrixOutput(matrix_name="lhbfp_cn_eq_stock_strength_1d_inst_sell", md_overrides=_md("inst", "sell")),
        MatrixOutput(matrix_name="lhbfp_cn_eq_stock_strength_1d_quant_buy", md_overrides=_md("quant", "buy")),
        MatrixOutput(matrix_name="lhbfp_cn_eq_stock_strength_1d_quant_sell", md_overrides=_md("quant", "sell")),
        MatrixOutput(matrix_name="lhbfp_cn_eq_stock_strength_1d_lasa_buy", md_overrides=_md("lasa", "buy")),
        MatrixOutput(matrix_name="lhbfp_cn_eq_stock_strength_1d_lasa_sell", md_overrides=_md("lasa", "sell")),
        MatrixOutput(matrix_name="lhbfp_cn_eq_stock_strength_1d_connect_buy", md_overrides=_md("connect", "buy")),
        MatrixOutput(matrix_name="lhbfp_cn_eq_stock_strength_1d_connect_sell", md_overrides=_md("connect", "sell")),
    )
    # 模型训练用到的上游 matrix (标签与分母); L2 特征来自事件级本地聚合, 不在 matrix 层
    dependencies = (
        MatrixDependency(ref="ricequant_cn_eq_stock_abnormal_seat_1d_inst_buy_amount", ref_type="matrix"),
        MatrixDependency(ref="ricequant_cn_eq_stock_abnormal_seat_1d_last_buy_amount", ref_type="matrix"),
        MatrixDependency(ref="ricequant_cn_eq_stock_quote_1d_total_turnover", ref_type="matrix"),
    )

    def build(self, ctx):
        src = research_result_dir("factor", "panyue", "lhb_l2_fingerprint")
        frames = {}
        for out in self.outputs:
            key = out.matrix_name.removeprefix("lhbfp_cn_eq_stock_strength_1d_")
            wide = pd.read_parquet(src / f"strength_{key}.parquet")
            wide.index = pd.to_datetime(wide.index)
            long = wide.rename_axis(index="date", columns="secu_code").stack().rename("value").reset_index()   # stack 默认丢掉空值
            frames[out.matrix_name] = ctx.to_pit(long, symbol="secu_code", value="value", ann_date="date")
        return frames
