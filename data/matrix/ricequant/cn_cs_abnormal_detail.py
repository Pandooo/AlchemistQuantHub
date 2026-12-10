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
            "同一张榜内该类席位全部求和 (「机构专用」常有多席); 同一票-日因多种单日异常类型重复上榜时, 取各类型合计中的最大值。"
            "当日上了单日榜但该类席位未进前五 = 0; 当日未上单日榜 = 空。"
        ),
    }


def _single_day_rows(ctx, deps) -> pd.DataFrame:
    """单日榜的席位明细行: 一行 = (股票, 日期, 异常类型, 榜, 排名) 一个席位, amount = 上榜侧金额。"""
    detail = ctx.load_raw(deps[0])
    summary = ctx.load_raw(deps[1])
    key = ["secu_code", "date", "type"]
    single = summary.loc[summary["abnormal_s_date"] == summary["abnormal_e_date"], key].drop_duplicates()
    d = detail.loc[detail["side"].isin(["buy", "sell"])].merge(single, on=key, how="inner")
    d["amount"] = d["buy_value"].where(d["side"] == "buy", d["sell_value"]).astype("float64")
    d["agency"] = d["agency"].fillna("")
    return d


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
        "④ 按席位名关键词归类, 同一张榜 (股票, 日期, 异常类型, 榜) 内同类席位求和; ⑤ 同一票-日多种单日异常类型重复上榜时, 取各类型合计的最大值; "
        "⑥ 上了单日榜的票-日四类齐全, 缺的类别填 0。 [2026-11-17 修正: 此前按席位名去重, 同一榜上多个「机构专用」只计了最大的一个]"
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
        d = _single_day_rows(ctx, self.dependencies)
        group = pd.Series("other", index=d.index)
        group = group.mask(d["agency"].str.contains("拉萨"), "lasa")
        group = group.mask(d["agency"].str.contains("股通专用"), "connect")
        group = group.mask(d["agency"].str.contains("机构专用"), "inst")
        d["group"] = group
        # 同一张榜 (股票, 日期, 异常类型, 榜) 内同类席位求和 —— 「机构专用」常有多席同名, 不能按席位名去重;
        # 同一票-日因多种单日异常类型重复上榜: 各类型的合计取最大 (各类型的前五基本相同, 不能相加)
        per_type = d.groupby(["secu_code", "date", "type", "side", "group"])["amount"].sum()
        agg = per_type.groupby(level=["secu_code", "date", "side", "group"]).max().unstack("group")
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
            "同一票-日因多种单日异常类型重复上榜时, 取各类型合计中的最大值。"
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
        "④ 同一张榜内席位全称等于两个量化通道之一的求和; ⑤ 同一票-日多种单日异常类型重复上榜时取各类型合计的最大值; "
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
        d = _single_day_rows(ctx, self.dependencies)
        d["value"] = d["amount"].where(d["agency"].isin(_QUANT_AGENCIES), 0.0)
        per_type = d.groupby(["secu_code", "date", "type", "side"])["value"].sum()
        agg = per_type.groupby(level=["secu_code", "date", "side"]).max().reset_index()

        frames = {}
        for s, _, _ in _SIDES:
            part = agg.loc[agg["side"] == s, ["secu_code", "date", "value"]]
            frames[f"ricequant_cn_eq_stock_abnormal_seat_1d_quant_{s}_amount"] = ctx.to_pit(
                part, symbol="secu_code", value="value", ann_date="date", agg="sum"
            )
        return frames


def _md_last(side_cn: str, verb: str) -> dict:
    return {
        "transform_desc": (
            f"单日榜{side_cn}披露的席位中, {verb}金额最小的一个席位的{verb}金额 (元) —— 即榜上最后一名 (披露满五席时为第五名)。"
            "同一票-日因多种单日异常类型重复上榜时, 取各榜最小值中的最小。"
            "当日未上单日榜 = 空。"
        ),
    }


class RicequantCnEqStockAbnormalSeatLastAmountMatrix(BaseMatrix):
    """龙虎榜单日榜: 买卖榜各自「榜上最后一名」的上榜侧金额 (未进前五的席位金额的上限)。"""

    matrix_name = "ricequant_cn_eq_stock_abnormal_seat_1d_last_buy_amount"
    matrix_class = "source_normalized"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    matrix_source = "ricequant.cn_cs_abnormal_detail + cn_cs_abnormal - 龙虎榜榜上最后一名的金额"
    transform_desc = "单日榜买入榜 / 卖出榜披露席位中金额最小的一个席位的上榜侧金额"
    derivation = (
        "① 汇总表里异常区间起止同日的 (股票, 日期, 类型) 记为单日榜; ② 席位明细只取买入榜/卖出榜 "
        "(剔除 side=cum); ③ 买入榜取 buy_value、卖出榜取 sell_value 作为上榜侧金额; "
        "④ 每张榜 (股票, 日期, 异常类型, 榜) 取各席位金额的最小值; ⑤ 多种单日异常类型重复上榜时取各榜最小值中的最小。"
    )
    scope = "A 股全市场, 仅上榜票-日有值"
    adjusted = "不复权"
    frequency = "1d (事件驱动, 仅上榜日)"
    known_limitations = (
        "用途: 某类席位未进该侧前五时, 其中任何一个席位的金额都不超过本值 (上限); 多个同类席位的合计可以超过本值。",
        "同一票-日因多种单日异常类型上榜、各类型的前五不完全相同时, 本值取各榜最后一名里最小的 (最紧的上限)。",
        "交易所只披露买卖各前五席位; 龙虎榜在当日收盘后公布, 只能用于 T 日收盘后的判断; 三日累计榜不在本表。",
    )
    # 产出名必须是字符串字面量 (类注册按 AST 扫描)
    outputs = (
        MatrixOutput(matrix_name="ricequant_cn_eq_stock_abnormal_seat_1d_last_buy_amount", md_overrides=_md_last("买入榜", "买入")),
        MatrixOutput(matrix_name="ricequant_cn_eq_stock_abnormal_seat_1d_last_sell_amount", md_overrides=_md_last("卖出榜", "卖出")),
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
        d = _single_day_rows(ctx, self.dependencies)
        # 每张榜取金额最小的一个席位; 多种单日异常类型重复上榜时取各榜最小值中的最小 (上限取最紧的)
        per_type = d.groupby(["secu_code", "date", "type", "side"])["amount"].min()
        agg = per_type.groupby(level=["secu_code", "date", "side"]).min().rename("value").reset_index()

        frames = {}
        for s, _, _ in _SIDES:
            part = agg.loc[agg["side"] == s, ["secu_code", "date", "value"]]
            frames[f"ricequant_cn_eq_stock_abnormal_seat_1d_last_{s}_amount"] = ctx.to_pit(
                part, symbol="secu_code", value="value", ann_date="date", agg="sum"
            )
        return frames


# ───────────────────────── 营业部级席位长表 (2026-11-18, lhb_l2_fingerprint SPEC §4.28) ─────────────────────────
# 营业部名称规范化 (用户 2026-11-18 确认的改名清单: factor/panyue/lhb_l2_fingerprint/exploration/agency_rename_candidates.md)
_BROKER_RENAMES = (   # (旧券商全称, 新券商全称): 旧券商名 + 分支名 → 新券商名 + 同一分支名 (新名在数据里出现过才映射)
    ("国泰君安证券股份有限公司", "国泰海通证券股份有限公司"), ("海通证券股份有限公司", "国泰海通证券股份有限公司"),
    ("安信证券股份有限公司", "国投证券股份有限公司"), ("国联证券股份有限公司", "国联民生证券股份有限公司"),
    ("新时代证券股份有限公司", "诚通证券股份有限公司"), ("华融证券股份有限公司", "国新证券股份有限公司"),
    ("财富证券有限责任公司", "财信证券股份有限公司"), ("财信证券有限责任公司", "财信证券股份有限公司"),
    ("首创证券有限责任公司", "首创证券股份有限公司"), ("联储证券有限责任公司", "联储证券股份有限公司"),
    ("华宝证券有限责任公司", "华宝证券股份有限公司"), ("恒泰证券股份有限公司", "金融街证券股份有限公司"),
    ("宏信证券有限责任公司", "天府证券有限责任公司"), ("九州证券股份有限公司", "华源证券股份有限公司"),
    ("中国中投证券有限责任公司", "中国中金财富证券有限公司"), ("西藏东方财富证券股份有限公司", "东方财富证券股份有限公司"),
    ("联讯证券股份有限公司", "粤开证券股份有限公司"), ("广州证券股份有限公司", "中信证券华南股份有限公司"),
)
_BRANCH_RENAMES = {   # 同一券商内加区名 / 迁址 (旧名 → 新名, 均为券商更名之后的名称)
    "国泰海通证券股份有限公司上海江苏路证券营业部": "国泰海通证券股份有限公司上海长宁区江苏路证券营业部",
    "国泰海通证券股份有限公司上海松江中山东路证券营业部": "国泰海通证券股份有限公司上海松江区中山东路证券营业部",
    "华泰证券股份有限公司上海牡丹江路证券营业部": "华泰证券股份有限公司上海宝山区牡丹江路证券营业部",
    "华鑫证券有限责任公司上海凯旋北路证券营业部": "华鑫证券有限责任公司上海普陀区凯旋北路证券营业部",
    "国泰海通证券股份有限公司上海新闸路证券营业部": "国泰海通证券股份有限公司上海静安区新闸路证券营业部",
    "国泰海通证券股份有限公司上海海阳西路证券营业部": "国泰海通证券股份有限公司上海浦东新区海阳西路证券营业部",
    "中信证券股份有限公司上海漕溪北路证券营业部": "中信证券股份有限公司上海徐汇区漕溪北路证券营业部",
    "国泰海通证券股份有限公司上海陆家嘴东路证券营业部": "国泰海通证券股份有限公司上海浦东新区陆家嘴东路证券营业部",
    "国联民生证券股份有限公司上海飞虹路证券营业部": "国联民生证券股份有限公司上海虹口区飞虹路证券营业部",
    "国泰海通证券股份有限公司上海江场路证券营业部": "国泰海通证券股份有限公司上海静安区江场路证券营业部",
    "华鑫证券有限责任公司上海松江证券营业部": "华鑫证券有限责任公司上海新松江路证券营业部",
    "国泰海通证券股份有限公司上海黄陂南路证券营业部": "国泰海通证券股份有限公司上海黄浦区黄陂南路证券营业部",
    "中信建投证券股份有限公司上海徐家汇路证券营业部": "中信建投证券股份有限公司上海黄浦区徐家汇路证券营业部",
    "中信证券股份有限公司上海红宝石路证券营业部": "中信证券股份有限公司上海长宁区红宝石路证券营业部",
    "中信证券股份有限公司上海淮海中路证券营业部": "中信证券股份有限公司上海黄浦区淮海中路证券营业部",
    "方正证券股份有限公司上海延安西路证券营业部": "方正证券股份有限公司上海长宁区延安西路证券营业部",
    "中信建投证券股份有限公司上海华灵路证券营业部": "中信建投证券股份有限公司上海宝山区华灵路证券营业部",
    "国泰海通证券股份有限公司上海天山路证券营业部": "国泰海通证券股份有限公司上海长宁区天山路证券营业部",
    "国泰海通证券股份有限公司上海宛平南路证券营业部": "国泰海通证券股份有限公司上海徐汇区宛平南路证券营业部",
    "广发证券股份有限公司上海杨树浦路证券营业部": "广发证券股份有限公司上海虹口区杨树浦路证券营业部",
    "长城证券股份有限公司上海延安西路证券营业部": "长城证券股份有限公司上海长宁区延安西路证券营业部",
    "东海证券股份有限公司上海浦东新区东方路证券营业部": "东海证券股份有限公司上海浦东新区东方路分公司",
    "长江证券股份有限公司上海仙霞路证券营业部": "长江证券股份有限公司上海长宁区仙霞路证券营业部",
    "国泰海通证券股份有限公司上海四平路证券营业部": "国泰海通证券股份有限公司上海杨浦区四平路证券营业部",
}
_CONNECT = {"沪股通专用": "沪深股通专用", "深股通专用": "沪深股通专用"}
_COMPLETE_END = ("营业部", "分公司", "总部", "）")


def branch_canonical_map(names) -> dict:
    """原始营业部名 → 规范名 (SPEC §4.28 一): 括号 → 券商更名 → 截断 → 同券商改名 → 股通合并。只依赖名称集合, 结果确定。"""
    raw = sorted({str(n) for n in names})
    paren = {n: n.replace("(", "（").replace(")", "）").strip() for n in raw}
    pset = set(paren.values())
    def broker(s: str) -> str:
        for old, new in _BROKER_RENAMES:
            if s.startswith(old) and len(s) > len(old) and (new + s[len(old):]) in pset:
                return new + s[len(old):]
        return s
    step2 = {n: broker(p) for n, p in paren.items()}
    s2 = sorted(set(step2.values()))
    trunc = {}
    for a in s2:
        if a.endswith(_COMPLETE_END):
            continue
        longer = [b for b in s2 if b != a and b.startswith(a)]
        if len(longer) == 1:
            trunc[a] = longer[0]
    out = {}
    for n, v in step2.items():
        v = trunc.get(v, v)
        v = _BRANCH_RENAMES.get(v, v)
        out[n] = _CONNECT.get(v, v)
    return out


class RicequantCnEqStockAbnormalSeatBranchEventMatrix(BaseMatrix):
    """龙虎榜单日榜: 营业部级席位金额事件长表 (一行 = 票-日 × 侧 × 规范化后的营业部)。"""

    matrix_name = "ricequant_cn_eq_stock_abnormal_seat_branch_event"
    # 事件长表 (一行一条席位记录), 不是「公告日 × 业务日」宽表 —— 走类级逃生口, 跳过双索引校验 (同 dividend_event)。
    pit_strict = False
    matrix_class = "source_normalized"
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.cn_cs_abnormal_detail + cn_cs_abnormal - 龙虎榜营业部级席位金额 (名称规范化)"
    transform_desc = (
        "事件长表: 单日榜买入榜 / 卖出榜的每个席位, 营业部名称规范化 (括号统一 / 券商整体更名 / 截断名补全 / 同券商改名 / 沪深股通合并) 后, "
        "同一张榜内规范名相同的金额求和, 多种单日异常类型重复上榜时取最大值。列: date / secu_code (米筐代码) / side / branch / amount / raw_names / n_seats。"
    )
    derivation = (
        "① 异常区间起止同日 = 单日榜; ② 只取 side ∈ {buy, sell}; ③ 上榜侧金额 (买入榜 buy_value / 卖出榜 sell_value); ④ branch_canonical_map 规范名; "
        "⑤ (股票, 日期, 异常类型, 侧, 规范名) 求和; ⑥ (股票, 日期, 侧, 规范名) 取各类型最大; 去掉北交所。"
    )
    scope = "沪深 A 股, 仅上榜票-日的前五席位"
    adjusted = "不复权"
    frequency = "1d (事件驱动, 仅上榜日)"
    time_range_col = "date"
    known_limitations = (
        "「机构专用」是多家机构的合并称谓, 同一张榜上的多个机构专用席位已求和为一条。",
        "「沪股通专用」「深股通专用」合并为「沪深股通专用」; 国泰君安与海通同街两个营业部合并为一个名字后, 合并前两者也算同一主体 (用户 2026-11-18 裁定)。",
        "拆成「第一 / 第二」营业部的未映射; 编号被截断的「招商证券交易单元（」未处理; 改名映射之外的改名未识别。",
        "交易所只披露买卖各前五席位; 当日收盘后公布, 只能用于 T 日收盘后的判断。",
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
        d = _single_day_rows(ctx, self.dependencies)
        d = d[~d["secu_code"].str[0].isin(["4", "8", "9"])]
        cmap = branch_canonical_map(d["agency"].unique())
        d["branch"] = d["agency"].map(cmap)
        per_type = d.groupby(["secu_code", "date", "type", "side", "branch"], as_index=False).agg(
            amount=("amount", "sum"), n_seats=("amount", "size"), raw_names=("agency", lambda x: ";".join(sorted(set(x)))))
        best = per_type.sort_values("amount").groupby(["secu_code", "date", "side", "branch"], as_index=False).tail(1)
        best["secu_code"] = best["secu_code"].str.replace(".SZ", ".XSHE", regex=False).str.replace(".SH", ".XSHG", regex=False)
        cols = ["date", "secu_code", "side", "branch", "amount", "n_seats", "raw_names"]
        return best[cols].sort_values(["date", "secu_code", "side", "amount"], ascending=[True, True, True, False]).reset_index(drop=True)
