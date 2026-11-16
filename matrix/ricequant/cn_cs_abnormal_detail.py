"""ricequant 龙虎榜席位明细 → 按席位类别汇总的日频金额 matrix (单日榜口径)。

raw: ``cn_cs_abnormal_detail`` (席位明细, 主键 股票×日期×异常类型×买卖榜×排名) +
``cn_cs_abnormal`` (汇总, 用于判定哪些异常类型是单日榜)。

一个类 8 个产出 = 4 类席位 × 买入榜/卖出榜:

- 机构专用        agency 含「机构专用」
- 沪深股通专用    agency 含「股通专用」
- 拉萨系营业部    agency 含「拉萨」(东方财富拉萨各营业部, 散户通道集中地)
- 其他营业部      以上之外的全部营业部

上面四类只用官方或无歧义的席位名做划分, 四类互斥、合计 = 前五全部席位。

另有一个类 2 个产出 = 量化通道席位 × 买入榜/卖出榜 (用户 2026-11-14 定口径):

- 量化通道席位    agency 全称等于「中国国际金融股份有限公司上海分公司」或「华鑫证券有限责任公司上海分公司」

它是「其他营业部」的子集 (不从其他营业部里扣除, 既有 8 张表不变)。「量化席位」没有官方口径, 是市场约定的通道归类:
席位是通道不是一类人 (华鑫上海分公司也有游资在用, 中金上海分公司客户基数大), 且只覆盖深市榜单上常见的两个;
沪市榜单上的量化通道是另一批名字 (券商总部席位等), 未纳入。「游资席位」同样没有官方口径, 仍未归类。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput

_GROUPS = (
    ("inst", "机构专用席位"),
    ("connect", "沪深股通专用席位"),
    ("lasa", "拉萨系营业部 (东方财富拉萨各营业部)"),
    ("other", "其他营业部"),
)
_SIDES = (("buy", "买入榜", "买入"), ("sell", "卖出榜", "卖出"))


def _md(group_cn: str, side_cn: str, verb: str) -> dict:
    return {
        "transform_desc": (
            f"单日榜{side_cn}前五席位中, {group_cn}的{verb}金额合计 (元)。"
            "同一票-日因多种单日异常类型重复上榜时, 同一席位只计一次 (取各类型中的最大值)。"
            "当日上了单日榜但该类席位未进前五 = 0; 当日未上单日榜 = 空。"
        ),
    }


_INST, _CONNECT, _LASA, _OTHER = (cn for _, cn in _GROUPS)


class RicequantCnEqStockAbnormalSeatAmountMatrix(BaseMatrix):
    """龙虎榜单日榜: 四类席位 × 买卖榜 的上榜侧金额。"""

    matrix_name = "ricequant_cn_eq_stock_abnormal_seat_1d_inst_buy_amount"
    matrix_class = "source_normalized"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    matrix_source = "ricequant.cn_cs_abnormal_detail + cn_cs_abnormal - 龙虎榜席位按类别汇总"
    transform_desc = "单日榜前五席位按席位类别 (机构专用/沪深股通专用/拉萨系/其他营业部) 汇总上榜侧金额"
    derivation = (
        "① 汇总表里异常区间起止同日的 (股票, 日期, 类型) 记为单日榜; ② 席位明细只取买入榜/卖出榜 "
        "(剔除 side=cum); ③ 买入榜取 buy_value、卖出榜取 sell_value 作为上榜侧金额; "
        "④ 同一 (股票, 日期, 榜, 席位名) 跨异常类型取最大值去重; ⑤ 按席位名关键词归类后求和; "
        "⑥ 上了单日榜的票-日四类齐全, 缺的类别填 0。"
    )
    scope = "A 股全市场, 仅上榜票-日有值"
    adjusted = "不复权"
    frequency = "1d (事件驱动, 仅上榜日)"
    known_limitations = (
        "交易所只披露买卖各前五席位, 2024-2025 年前五合计约占当日成交额的 10% (中位数); 其余成交无席位信息。",
        "龙虎榜在当日收盘后公布: ann_date == biz_date == 上榜日, 只能用于 T 日收盘后的判断。",
        "三日累计榜 (异常区间跨多日) 不在本表, 其披露金额是三日合计, 不能与单日成交额对比。",
        "「机构专用」是多家机构的合并称谓; 「拉萨系」按营业部名含「拉萨」识别, 是散户通道的近似而非官方分类。",
        "同一席位可同时出现在买入榜和卖出榜; 本表按榜分别计, 买卖两表不可直接相加当净额。",
    )
    # 产出名必须是字符串字面量 (类注册按 AST 扫描)
    outputs = (
        MatrixOutput(matrix_name="ricequant_cn_eq_stock_abnormal_seat_1d_inst_buy_amount", md_overrides=_md(_INST, "买入榜", "买入")),
        MatrixOutput(matrix_name="ricequant_cn_eq_stock_abnormal_seat_1d_inst_sell_amount", md_overrides=_md(_INST, "卖出榜", "卖出")),
        MatrixOutput(matrix_name="ricequant_cn_eq_stock_abnormal_seat_1d_connect_buy_amount", md_overrides=_md(_CONNECT, "买入榜", "买入")),
        MatrixOutput(matrix_name="ricequant_cn_eq_stock_abnormal_seat_1d_connect_sell_amount", md_overrides=_md(_CONNECT, "卖出榜", "卖出")),
        MatrixOutput(matrix_name="ricequant_cn_eq_stock_abnormal_seat_1d_lasa_buy_amount", md_overrides=_md(_LASA, "买入榜", "买入")),
        MatrixOutput(matrix_name="ricequant_cn_eq_stock_abnormal_seat_1d_lasa_sell_amount", md_overrides=_md(_LASA, "卖出榜", "卖出")),
        MatrixOutput(matrix_name="ricequant_cn_eq_stock_abnormal_seat_1d_other_buy_amount", md_overrides=_md(_OTHER, "买入榜", "买入")),
        MatrixOutput(matrix_name="ricequant_cn_eq_stock_abnormal_seat_1d_other_sell_amount", md_overrides=_md(_OTHER, "卖出榜", "卖出")),
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_abnormal_detail",
            ref_type="raw",
            fields=("secu_code", "date", "type", "side", "rank", "agency", "buy_value", "sell_value"),
        ),
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_abnormal",
            ref_type="raw",
            fields=("secu_code", "date", "type", "abnormal_s_date", "abnormal_e_date"),
        ),
    )

    def build(self, ctx):
        detail = ctx.load_raw(self.dependencies[0])
        summary = ctx.load_raw(self.dependencies[1])

        key = ["secu_code", "date", "type"]
        single = summary.loc[summary["abnormal_s_date"] == summary["abnormal_e_date"], key].drop_duplicates()
        d = detail.loc[detail["side"].isin(["buy", "sell"])].merge(single, on=key, how="inner")
        d["amount"] = d["buy_value"].where(d["side"] == "buy", d["sell_value"]).astype("float64")
        d["agency"] = d["agency"].fillna("")
        # 同一票-日多种单日类型重复上榜: 同一席位只计一次
        d = d.groupby(["secu_code", "date", "side", "agency"], as_index=False)["amount"].max()

        group = pd.Series("other", index=d.index)
        group = group.mask(d["agency"].str.contains("拉萨"), "lasa")
        group = group.mask(d["agency"].str.contains("股通专用"), "connect")
        group = group.mask(d["agency"].str.contains("机构专用"), "inst")
        d["group"] = group

        agg = d.groupby(["secu_code", "date", "side", "group"])["amount"].sum().unstack("group")
        agg = agg.reindex(columns=[g for g, _ in _GROUPS]).fillna(0.0).reset_index()

        frames = {}
        for g, _ in _GROUPS:
            for s, _, _ in _SIDES:
                part = agg.loc[agg["side"] == s, ["secu_code", "date", g]].rename(columns={g: "value"})
                frames[f"ricequant_cn_eq_stock_abnormal_seat_1d_{g}_{s}_amount"] = ctx.to_pit(
                    part, symbol="secu_code", value="value", ann_date="date", agg="sum"
                )
        return frames


_QUANT_AGENCIES = ("中国国际金融股份有限公司上海分公司", "华鑫证券有限责任公司上海分公司")


def _md_quant(side_cn: str, verb: str) -> dict:
    return {
        "transform_desc": (
            f"单日榜{side_cn}前五席位中, 量化通道席位 (中金公司上海分公司 + 华鑫证券上海分公司, 按全称精确匹配) 的{verb}金额合计 (元)。"
            "同一票-日因多种单日异常类型重复上榜时, 同一席位只计一次 (取各类型中的最大值)。"
            "当日上了单日榜但这两个席位都未进前五 = 0; 当日未上单日榜 = 空。"
        ),
    }


class RicequantCnEqStockAbnormalSeatQuantAmountMatrix(BaseMatrix):
    """龙虎榜单日榜: 量化通道席位 (中金上海分公司 + 华鑫上海分公司) × 买卖榜 的上榜侧金额。"""

    matrix_name = "ricequant_cn_eq_stock_abnormal_seat_1d_quant_buy_amount"
    matrix_class = "source_normalized"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    matrix_source = "ricequant.cn_cs_abnormal_detail + cn_cs_abnormal - 龙虎榜量化通道席位汇总"
    transform_desc = "单日榜前五席位中量化通道席位 (中金公司上海分公司 + 华鑫证券上海分公司) 的上榜侧金额"
    derivation = (
        "① 汇总表里异常区间起止同日的 (股票, 日期, 类型) 记为单日榜; ② 席位明细只取买入榜/卖出榜 "
        "(剔除 side=cum); ③ 买入榜取 buy_value、卖出榜取 sell_value 作为上榜侧金额; "
        "④ 同一 (股票, 日期, 榜, 席位名) 跨异常类型取最大值去重; ⑤ 席位全称等于两个量化通道之一的求和; "
        "⑥ 上了单日榜的票-日都有值, 两个席位都不在前五填 0。"
    )
    scope = "A 股全市场, 仅上榜票-日有值 (这两个席位主要出现在深市榜单)"
    adjusted = "不复权"
    frequency = "1d (事件驱动, 仅上榜日)"
    known_limitations = (
        "「量化席位」没有官方口径: 这两个营业部是市场约定的量化通道 (用户 2026-11-14 定), 席位是通道不是一类人, 里面也有非量化客户。",
        "是 other_buy_amount / other_sell_amount (其他营业部) 的子集, 不可与四类席位金额相加。",
        "沪市榜单上的量化通道是另一批席位名 (券商总部等), 本表未纳入, 沪市票-日上基本为 0 不代表没有量化资金。",
        "交易所只披露买卖各前五席位; 龙虎榜在当日收盘后公布, 只能用于 T 日收盘后的判断; 三日累计榜不在本表。",
    )
    # 产出名必须是字符串字面量 (类注册按 AST 扫描)
    outputs = (
        MatrixOutput(matrix_name="ricequant_cn_eq_stock_abnormal_seat_1d_quant_buy_amount", md_overrides=_md_quant("买入榜", "买入")),
        MatrixOutput(matrix_name="ricequant_cn_eq_stock_abnormal_seat_1d_quant_sell_amount", md_overrides=_md_quant("卖出榜", "卖出")),
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_abnormal_detail",
            ref_type="raw",
            fields=("secu_code", "date", "type", "side", "rank", "agency", "buy_value", "sell_value"),
        ),
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_abnormal",
            ref_type="raw",
            fields=("secu_code", "date", "type", "abnormal_s_date", "abnormal_e_date"),
        ),
    )

    def build(self, ctx):
        detail = ctx.load_raw(self.dependencies[0])
        summary = ctx.load_raw(self.dependencies[1])

        key = ["secu_code", "date", "type"]
        single = summary.loc[summary["abnormal_s_date"] == summary["abnormal_e_date"], key].drop_duplicates()
        d = detail.loc[detail["side"].isin(["buy", "sell"])].merge(single, on=key, how="inner")
        d["amount"] = d["buy_value"].where(d["side"] == "buy", d["sell_value"]).astype("float64")
        d["agency"] = d["agency"].fillna("")
        d = d.groupby(["secu_code", "date", "side", "agency"], as_index=False)["amount"].max()
        d["value"] = d["amount"].where(d["agency"].isin(_QUANT_AGENCIES), 0.0)
        agg = d.groupby(["secu_code", "date", "side"], as_index=False)["value"].sum()

        frames = {}
        for s, _, _ in _SIDES:
            part = agg.loc[agg["side"] == s, ["secu_code", "date", "value"]]
            frames[f"ricequant_cn_eq_stock_abnormal_seat_1d_quant_{s}_amount"] = ctx.to_pit(
                part, symbol="secu_code", value="value", ann_date="date", agg="sum"
            )
        return frames
