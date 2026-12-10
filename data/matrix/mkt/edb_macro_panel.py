"""mkt EDB 宏观面板 matrix —— 部门资产负债表 / 信贷 / 经济活动 / GDP / 杠杆率。

消费方: strategy/panyue/tool/macro_style_framework (宏观—风格—因子配置框架, SPEC.5.1)。

设计:
  * 一个发布组一张 matrix, 列 = 指标键 (英文 snake), 值 = EDB 原值 (单位见各类 known_limitations)。
    同一发布组内各指标的可见日相同, 才能共用一套 (ann_date, biz_date) 行索引。
  * EDB 结构性限制: EDBDATA.DT = 报告期, 无发布日列 → ann_date 用**保守规则近似**
    (报告期月末/季末 + 固定日历天数), 各组滞后天数取该组实际发布节奏的偏晚一侧。
    需要真实发布日的场景 (拐点择时) 不能依赖本表 —— 见 known_limitations。
  * 选码纪律: 不猜码。每个指标登记 (代码, 精确名称) 一对, 构建时到 edbinfo 字典核对
    该代码的名称与登记名称逐字相等, 不等即报错 (防 Wind 指标改名/代码复用静默错配)。
    之所以不沿用 edb_macro_price 的「按名称断言唯一命中」: 多个指标存在同名多码
    (如「出口金额:当月同比」有 1995 年起与 2014 年起两个 WIND 码), 按名称无法唯一。
  * 只做搬运与对齐, 不做同比/差分/季调等研究变换 (那是消费端的事)。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency

_EDB_DATA_DIR = ".data/raw/mkt/edb/edbdata"
_EDB_INFO = ".data/raw/mkt/edb/edbinfo/snapshot.parquet"


def _parse_report_period(values: pd.Series) -> pd.Series:
    """报告期解析 —— edbdata 跨年分片的 trade_date 类型不一致, 合并读出后同一列里混有
    'YYYYMMDD' 与 'YYYY-MM-DD 00:00:00...' 两种文本 (timestamp 分片被并成字符串)。

    ★ 不能先 pd.to_datetime 再补: 混合文本下它按首个元素推断格式, 另一种形态全部变 NaT,
      2026 年的分片会被整段静默丢掉 (2026-11-23 首次构建时 8 张表全部止于 2025-12 即此因)。
      统一成去掉连字符后的前 8 位再按固定格式解析。
    """
    text = values.astype(str).str.replace("-", "", regex=False).str.slice(0, 8)
    return pd.to_datetime(text, format="%Y%m%d", errors="coerce")


def _build_panel(ctx, specs: tuple[tuple[str, str, str], ...], *, quarterly: bool,
                 lag_days: int) -> pd.DataFrame:
    """specs: ((指标键, EDB 代码, 字典精确名称), ...) → MultiIndex(ann_date, biz_date) × 指标键。"""
    root = ctx.project_root
    info = pd.read_parquet(root / _EDB_INFO).drop_duplicates("trade_code").set_index("trade_code")
    for key, code, name in specs:
        if code not in info.index:
            raise ValueError(f"EDB 选码失败: {key} 的代码 {code} 不在 edbinfo 字典")
        actual = str(info.at[code, "sec_name"])
        if actual != name:
            raise ValueError(
                f"EDB 选码失败: {key} 代码 {code} 的字典名称为「{actual}」, 登记为「{name}」 — 人工确认")
    codes = [c for _, c, _ in specs]
    raw = pd.read_parquet(root / _EDB_DATA_DIR, filters=[("trade_code", "in", codes)])
    raw = raw.dropna(subset=["n_close"])
    period = _parse_report_period(raw["trade_date"])
    anchor = pd.offsets.QuarterEnd(0) if quarterly else pd.offsets.MonthEnd(0)
    raw = raw.assign(biz_date=(period + anchor).dt.normalize(), _period=period).dropna(subset=["biz_date"])
    key_of = {c: k for k, c, _ in specs}
    raw["key"] = raw["trade_code"].map(key_of)
    wide = (raw.sort_values(["biz_date", "_period"])        # 日频指标 (如美债收益率) 取当月最后一个观测
               .pivot_table(index="biz_date", columns="key", values="n_close", aggfunc="last")
               .astype(float)
               .reindex(columns=[k for k, _, _ in specs])
               .sort_index())
    empty = [k for k in wide.columns if wide[k].notna().sum() == 0]
    if empty:
        raise ValueError(f"EDB 数据为空: {empty}")
    ann = (wide.index + pd.Timedelta(days=lag_days)).normalize()
    wide.index = pd.MultiIndex.from_arrays([ann, wide.index], names=["ann_date", "biz_date"])
    wide.columns.name = None
    print(f"  [edb_macro_panel] {len(wide)} 期 × {wide.shape[1]} 指标, "
          f"{wide.index.get_level_values('biz_date').min().date()} ~ "
          f"{wide.index.get_level_values('biz_date').max().date()}, 可见日 = 报告期末 + {lag_days} 天")
    return wide


class _EdbPanelBase(BaseMatrix):
    source = "mkt"
    author = "panyue"
    scope = "中国全国宏观 (列 = 指标键)"
    adjusted = "不复权 (宏观指标)"
    dependencies = (
        MatrixDependency(ref=_EDB_DATA_DIR, ref_type="raw",
                         fields=("trade_code", "trade_date", "n_close")),
        MatrixDependency(ref=".data/raw/mkt/edb/edbinfo", ref_type="raw",
                         fields=("trade_code", "sec_name", "remark")),
    )
    _COMMON_LIMITS = (
        "EDBDATA 无发布日列 (DT=报告期) — ann_date 为保守规则近似 (报告期末 + 固定日历天数), "
        "非真实发布日; 真实发布通常更早, 用于拐点择时会偏慢但不前视",
        "EDB 库存值为当前最新值, 统计局/央行事后修订时非首发值 (修订前视, 无法消除)",
        "只搬运原值, 未做同比/季调/累计拆当月; 1–2 月合并发布的指标 1 月为空",
    )


_PBOC_SPECS = (
    ("total_assets", "M0001689", "货币当局:总资产"),
    ("foreign_assets", "M0001680", "货币当局:国外资产"),
    ("claims_on_government", "M0001684", "货币当局:对政府债权"),
    ("claims_on_banks", "M0001685", "货币当局:对其他存款性公司债权"),
    ("reserve_money", "M0001690", "货币当局:储备货币(基础货币)"),
)


class MktEdbPbocBalanceSheetMatrix(_EdbPanelBase):
    matrix_name = "mkt_cn_macro_edb_pboc_bs_1m_indicator"
    matrix_source = "mkt.EDBDATA (Wind EDB) - 货币当局资产负债表"
    transform_desc = "EDBINFO 代码+名称双重断言选码 → EDBDATA 原值 → 双 index: ann=报告期月末+20 天, biz=报告期月末; 列=指标键"
    frequency = "1m"
    known_limitations = _EdbPanelBase._COMMON_LIMITS + ("单位: 亿元",)

    def build(self, ctx):
        return _build_panel(ctx, _PBOC_SPECS, quarterly=False, lag_days=20)


_ODC_SPECS = (
    ("total_assets", "M0001714", "其他存款性公司:总资产"),
    ("foreign_assets", "M0001703", "其他存款性公司:国外资产"),
    ("reserve_assets", "M0001704", "其他存款性公司:储备资产"),
    ("claims_on_government", "M0001707", "其他存款性公司:对政府债权"),
    ("claims_on_banks", "M0001709", "其他存款性公司:对其他存款性公司债权"),
    ("claims_on_nonbank_fin", "M0001710", "其他存款性公司:对其他金融机构债权"),
    ("claims_on_nonfin_corp", "M0001711", "其他存款性公司:对非金融机构债权"),
    ("claims_on_households", "M0001712", "其他存款性公司:对其他居民部门债权"),
    ("liab_to_nonfin_and_households", "M0001715", "其他存款性公司:对非金融机构及住户负债"),
    ("deposits_corp_demand", "M0001717", "其他存款性公司:纳入广义货币的存款:单位活期存款"),
    ("deposits_corp_time", "M0001718", "其他存款性公司:纳入广义货币的存款:单位定期存款"),
    ("deposits_personal", "M0001719", "其他存款性公司:纳入广义货币的存款:个人存款"),
    ("liab_to_central_bank", "M0001724", "其他存款性公司:对中央银行负债"),
    ("bonds_issued", "M0001729", "其他存款性公司:债券发行"),
    ("paid_in_capital", "M0001730", "其他存款性公司:实收资本"),
)


class MktEdbOdcBalanceSheetMatrix(_EdbPanelBase):
    matrix_name = "mkt_cn_macro_edb_odc_bs_1m_indicator"
    matrix_source = "mkt.EDBDATA (Wind EDB) - 其他存款性公司 (商业银行体系) 资产负债表"
    transform_desc = "EDBINFO 代码+名称双重断言选码 → EDBDATA 原值 → 双 index: ann=报告期月末+20 天, biz=报告期月末; 列=指标键"
    frequency = "1m"
    known_limitations = _EdbPanelBase._COMMON_LIMITS + (
        "单位: 亿元; 总资产/对居民部门债权等科目 2005-03 起, 2006 年前为季度",)

    def build(self, ctx):
        return _build_panel(ctx, _ODC_SPECS, quarterly=False, lag_days=20)


_BANK_ASSET_SPECS = (
    ("all_banks", "M0010157", "总资产:按境内机构:银行业金融机构合计"),
    ("all_banks_yoy", "M0010158", "总资产:按境内机构:银行业金融机构合计:同比"),
    ("large_banks", "M0010163", "总资产:按境内机构:大型商业银行"),
    ("large_banks_yoy", "M0010164", "总资产:按境内机构:大型商业银行:同比"),
    ("joint_stock_banks", "M0010169", "总资产:按境内机构:股份制商业银行"),
    ("joint_stock_banks_yoy", "M0010170", "总资产:按境内机构:股份制商业银行:同比"),
    ("city_banks", "M0010175", "总资产:按境内机构:城市商业银行"),
    ("city_banks_yoy", "M0010176", "总资产:按境内机构:城市商业银行:同比"),
    ("rural_banks", "M0150199", "总资产:按境内机构:农村金融机构"),
    ("rural_banks_yoy", "M0150200", "总资产:按境内机构:农村金融机构:同比"),
)


class MktEdbBankAssetsMatrix(_EdbPanelBase):
    matrix_name = "mkt_cn_macro_edb_bank_assets_1m_indicator"
    matrix_source = "mkt.EDBDATA (Wind EDB) - 银行业金融机构总资产 (按机构类型, 监管口径)"
    transform_desc = "EDBINFO 代码+名称双重断言选码 → EDBDATA 原值 → 双 index: ann=报告期月末+45 天, biz=报告期月末; 列=指标键"
    frequency = "1m"
    known_limitations = _EdbPanelBase._COMMON_LIMITS + (
        "单位: 总资产为亿元, *_yoy 为 %; 早年为季度披露, 后转月度 — 月频序列前段稀疏",
        "大型商业银行口径历史上有调整 (2019 年起含邮储), 同比序列在口径切换处不可比",)

    def build(self, ctx):
        return _build_panel(ctx, _BANK_ASSET_SPECS, quarterly=False, lag_days=45)


_CREDIT_SPECS = (
    ("m1", "M0001382", "M1"),
    ("m1_yoy", "M0001383", "M1:同比"),
    ("m2", "M0001384", "M2"),
    ("m2_yoy", "M0001385", "M2:同比"),
    ("tsf_stock", "M5525755", "社会融资规模存量"),
    ("tsf_stock_yoy", "M5525763", "社会融资规模存量:同比"),
    ("tsf_flow", "M004891015", "社会融资规模增量:当月值"),
    ("loan_balance", "M0009969", "金融机构:各项贷款余额"),
    ("loan_balance_yoy", "M0009970", "金融机构:各项贷款余额:同比"),
    ("new_loans", "M0009973", "金融机构:新增人民币贷款:当月值"),
    ("new_loans_household", "M0009976", "金融机构:新增人民币贷款:居民户:当月值"),
    ("new_loans_household_short", "M0057874", "金融机构:新增人民币贷款:居民户:短期:当月值"),
    ("new_loans_household_long", "M0057875", "金融机构:新增人民币贷款:居民户:中长期:当月值"),
    ("new_loans_corp", "M0009977", "金融机构:新增人民币贷款:非金融性公司及其他部门:当月值"),
    ("new_loans_corp_long", "M0057877", "金融机构:新增人民币贷款:非金融性公司:中长期:当月值"),
    ("household_deposits", "M0001613", "金融机构:人民币:资金来源:各项存款:境内存款:住户存款"),
    # 2026-11-23 列追加 (macro_style_framework SPEC.4.17): 信用周期用中长期贷款刻画, 分企业与住户
    ("mlt_loans", "M0043418", "金融机构:中长期贷款余额"),
    ("corp_mlt_loans", "M0001642", "金融机构:人民币:资金运用:各项贷款:境内贷款:非金融企业及机关团体贷款:中长期贷款"),
    ("household_mlt_loans", "M0251918", "金融机构:人民币:资金运用:各项贷款:境内贷款:住户贷款:中长期贷款"),
)


class MktEdbCreditMatrix(_EdbPanelBase):
    matrix_name = "mkt_cn_macro_edb_credit_1m_indicator"
    matrix_source = "mkt.EDBDATA (Wind EDB + iFinD) - 货币供应 / 社融 / 信贷 / 住户存款"
    transform_desc = "EDBINFO 代码+名称双重断言选码 → EDBDATA 原值 → 双 index: ann=报告期月末+15 天, biz=报告期月末; 列=指标键"
    frequency = "1m"
    known_limitations = _EdbPanelBase._COMMON_LIMITS + (
        "单位: 余额/增量为亿元 (M1/M2 为亿元), *_yoy 为 %",
        "M1 口径 2025-01 起调整 (纳入个人活期存款与非银支付机构备付金), 同比序列在该点不可比",
        "社融存量 2016 年前为年度/季度, 月频自 2016 年起; 社融口径历次扩容 (2018-09 纳入地方专项债, 2019-12 纳入国债与一般债)",
        "中长期贷款三列为余额 (亿元), 同比由消费端计算; 住户中长期贷款 2015-01 起",)

    def build(self, ctx):
        return _build_panel(ctx, _CREDIT_SPECS, quarterly=False, lag_days=15)


_ACTIVITY_SPECS = (
    ("retail_sales", "M0001427", "社会消费品零售总额:当月值"),
    ("retail_sales_yoy", "M0001428", "社会消费品零售总额:当月同比"),
    ("fai_ytd_yoy", "M0000273", "固定资产投资完成额:累计同比"),
    ("fai_manufacturing_ytd_yoy", "M0000357", "固定资产投资完成额:制造业:累计同比"),
    ("property_investment_ytd_yoy", "S0029657", "房地产开发投资完成额:累计同比"),
    ("property_sales_area_ytd_yoy", "S0073300", "商品房销售面积:累计同比"),
    ("exports", "M0000606", "出口金额:当月值"),
    ("exports_yoy", "M0000607", "出口金额:当月同比"),
    ("imports_yoy", "M0000609", "进口金额:当月同比"),
    ("trade_balance", "M0000610", "贸易差额:当月值"),
    ("industrial_output_yoy", "M0000545", "工业增加值:当月同比"),
    ("pmi_manufacturing", "M0017126", "中国:制造业PMI"),
    # 2026-11-23 列追加 (macro_style_framework SPEC.4.17): 投资分项 / 用电与货运 / 外需 / 价格 / 海外
    ("infra_investment_ytd_yoy", "M5440435", "基础设施建设投资:累计同比"),
    ("private_investment_ytd_yoy", "M5438208", "民间固定资产投资完成额:累计同比"),
    ("equipment_investment_ytd_yoy", "M001635299", "固定资产投资额设备工器具购置:累计同比"),
    ("hightech_investment_ytd_yoy", "M006508257", "固定资产投资(不含农户)完成额:高技术产业:累计同比"),
    ("power_generation_yoy", "S0027013", "产量:发电量:当月同比"),
    ("electricity_consumption", "S002825938", "全社会用电量:当月值"),
    ("electricity_secondary_ytd", "S0048391", "全社会用电量:第二产业:累计值"),
    ("pmi_new_orders", "M0017128", "中国:制造业PMI:新订单"),
    ("pmi_new_export_orders", "M0017129", "中国:制造业PMI:新出口订单"),
    ("export_delivery_yoy", "M0007454", "工业企业:出口交货值:当月同比"),
    ("inventory_ytd_yoy", "M0000561", "工业企业:产成品存货:累计同比"),
    ("container_throughput", "S0030504", "中国:集装箱吞吐量:当月值"),
    ("freight_volume_yoy", "S0036033", "货运量总计:当月同比"),
    ("korea_exports_yoy", "G0004042", "韩国:出口总额:同比"),
    ("global_pmi_manufacturing", "G8400010", "全球:摩根大通全球制造业PMI"),
    ("global_semi_sales_yoy", "S009122165", "半导体:销售额:全球:当月同比"),
    ("cpi_yoy", "M0000612", "CPI:当月同比"),
    ("core_cpi_yoy", "M0085932", "CPI:不包括食品和能源(核心CPI):当月同比"),
    ("ppi_yoy", "M0001227", "PPI:全部工业品:当月同比"),
    ("ppi_consumer_goods_yoy", "M0001232", "PPI:生活资料:当月同比"),
    ("house_price_70city_yoy", "S2707411", "70个大中城市新建商品住宅价格指数:当月同比"),
    ("us_10y_yield", "G002600774", "美国:国债收益率:10年"),
)


class MktEdbActivityMatrix(_EdbPanelBase):
    matrix_name = "mkt_cn_macro_edb_activity_1m_indicator"
    matrix_source = "mkt.EDBDATA (Wind EDB) - 消费 / 投资 / 外贸 / 工业 / PMI"
    transform_desc = "EDBINFO 代码+名称双重断言选码 → EDBDATA 原值 → 双 index: ann=报告期月末+20 天, biz=报告期月末; 列=指标键"
    frequency = "1m"
    known_limitations = _EdbPanelBase._COMMON_LIMITS + (
        "单位: 社零为亿元, 出口/贸易差额为亿美元, *_yoy 为 %, PMI 为指数",
        "出口同比为美元计价; 社零/投资/工增 1 月无单月值 (1–2 月合并)",
        "PMI 实际在当月末发布, 本表统一按 +20 天可见, 对 PMI 偏晚约 20 天",
        "2026-11-23 追加列: 用电量 (亿千瓦时, 当月值与第二产业累计值)、集装箱吞吐量 (万标箱, 当月值) 为原值, 同比由消费端计算; "
        "美债 10 年收益率为日频, 取当月最后一个观测 (%); 全球半导体销售额/韩国出口/全球制造业 PMI 的实际发布时点各异, 统一按 +20 天",
        "70 城房价同比 2011-01 起, 核心 CPI 2013-01 起, 高技术产业投资 2015-07 起",)

    def build(self, ctx):
        return _build_panel(ctx, _ACTIVITY_SPECS, quarterly=False, lag_days=20)


_PROFIT_SPECS = (
    ("industrial_profit_ytd", "M0000556", "工业企业:利润总额:累计值"),
    ("industrial_profit_ytd_yoy", "M0000557", "工业企业:利润总额:累计同比"),
    ("consumer_confidence", "M0012303", "消费者信心指数(月)"),
)


class MktEdbProfitMatrix(_EdbPanelBase):
    matrix_name = "mkt_cn_macro_edb_profit_1m_indicator"
    matrix_source = "mkt.EDBDATA (Wind EDB) - 工业企业利润 / 消费者信心 (发布偏晚的月度指标)"
    transform_desc = "EDBINFO 代码+名称双重断言选码 → EDBDATA 原值 → 双 index: ann=报告期月末+35 天, biz=报告期月末; 列=指标键"
    frequency = "1m"
    known_limitations = _EdbPanelBase._COMMON_LIMITS + (
        "单位: 利润累计值为亿元, 同比为 %, 消费者信心为指数",
        "工业利润为规模以上口径, 样本逐年调整, 累计值不可直接跨年相除算同比 (用官方同比列)",)

    def build(self, ctx):
        return _build_panel(ctx, _PROFIT_SPECS, quarterly=False, lag_days=35)


_GDP_SPECS = (
    ("nominal_gdp", "M5567876", "GDP:现价:当季值"),
    ("real_gdp_yoy", "M0039354", "GDP:不变价:当季同比"),
    ("deflator_yoy", "M5439528", "中国:GDP平减指数:当季同比"),
    ("disposable_income_ytd", "M004221868", "居民人均可支配收入:累计值"),
    ("consumption_expenditure_ytd", "M004221876", "居民人均消费支出:累计值"),
    ("capacity_utilization", "M5792266", "工业产能利用率:当季值"),        # 2026-11-23 列追加 (SPEC.4.17), 2013 年起
)


class MktEdbGdpMatrix(_EdbPanelBase):
    matrix_name = "mkt_cn_macro_edb_gdp_1q_indicator"
    matrix_source = "mkt.EDBDATA (Wind EDB + iFinD) - GDP / 平减指数 / 居民收支 (季度)"
    transform_desc = "EDBINFO 代码+名称双重断言选码 → EDBDATA 原值 → 双 index: ann=报告期季末+25 天, biz=报告期季末; 列=指标键"
    frequency = "1q"
    known_limitations = _EdbPanelBase._COMMON_LIMITS + (
        "单位: 名义 GDP 为亿元 (当季值), 同比为 %, 居民人均收支为元 (年内累计值)",
        "居民人均收支 2013 年起 (城乡一体化住户调查口径)",)

    def build(self, ctx):
        return _build_panel(ctx, _GDP_SPECS, quarterly=True, lag_days=25)


_LEVERAGE_SPECS = (
    ("household", "G4902626", "杠杆率:居民部门:中国"),
    ("nonfin_corp", "G4902533", "杠杆率:非金融企业部门:中国"),
    ("government", "G4902727", "杠杆率:政府部门:中国"),
    ("nonfin_total", "G4902967", "杠杆率:非金融部门:中国"),
)


class MktEdbLeverageMatrix(_EdbPanelBase):
    matrix_name = "mkt_cn_macro_edb_leverage_1q_indicator"
    matrix_source = "mkt.EDBDATA (Wind EDB, 国际清算银行口径) - 分部门杠杆率 (季度)"
    transform_desc = "EDBINFO 代码+名称双重断言选码 → EDBDATA 原值 → 双 index: ann=报告期季末+180 天, biz=报告期季末; 列=指标键"
    frequency = "1q"
    known_limitations = _EdbPanelBase._COMMON_LIMITS + (
        "单位: % (债务 / 名义 GDP); 国际清算银行口径发布滞后约两个季度, 按 +180 天可见",)

    def build(self, ctx):
        return _build_panel(ctx, _LEVERAGE_SPECS, quarterly=True, lag_days=180)


# ── 万得一致预测 (2026-11-24 新增, macro_style_framework SPEC.4.56 第二十九轮: 宏观预期驱动的风格轮动) ──
_CONSENSUS_SPECS = (
    ("cpi_yoy_consensus", "M0061676", "万得一致预测:中国:CPI:当月同比"),
    ("ppi_yoy_consensus", "M0061677", "万得一致预测:中国:PPI:当月同比"),
    ("fai_ytd_yoy_consensus", "M0061678", "万得一致预测:中国:固定资产投资:累计同比"),
    ("retail_sales_yoy_consensus", "M0061679", "万得一致预测:中国:社会消费品零售总额:当月同比"),
    ("exports_yoy_consensus", "M0061680", "万得一致预测:中国:出口金额:当月同比"),
    ("imports_yoy_consensus", "M0061681", "万得一致预测:中国:进口金额:当月同比"),
)
_CONSENSUS_LIMITS = (
    "★ 每个报告期只存一个值 = 该期数据发布前最后一次机构预测的均值, 没有历史版本 (看不到同一目标的预测怎么逐月修正)",
    "★ 快照里含尚未到来的报告期的当前预测; 构建时只保留报告期不晚于构建日的行",
    "可见日与对应实际值同组 (报告期末 + 20 / 25 天): 共识在发布前一两周形成, 按此口径偏晚但不前视",
    "2025-10 之后本地快照取数残缺 (部分月份为空)",
)


def _drop_future_periods(frame: pd.DataFrame) -> pd.DataFrame:
    biz = frame.index.get_level_values("biz_date")
    return frame[biz <= pd.Timestamp.today().normalize()]


class MktEdbConsensusMatrix(_EdbPanelBase):
    matrix_name = "mkt_cn_macro_edb_consensus_1m_indicator"
    matrix_source = "mkt.EDBDATA (Wind EDB) - 万得一致预测: CPI / PPI / 固投 / 社零 / 出口 / 进口 (月度)"
    transform_desc = "EDBINFO 代码+名称双重断言选码 → EDBDATA 原值 → 双 index: ann=报告期月末+20 天, biz=报告期月末; 去掉未来报告期; 列=指标键"
    frequency = "1m"
    known_limitations = _EdbPanelBase._COMMON_LIMITS + _CONSENSUS_LIMITS + (
        "单位: %; 对应的实际值在 mkt_cn_macro_edb_activity_1m_indicator (同一可见日规则)",
        "月度预测 2007-12 / 2008 起",)

    def build(self, ctx):
        return _drop_future_periods(_build_panel(ctx, _CONSENSUS_SPECS, quarterly=False, lag_days=20))


_GDP_CONSENSUS_SPECS = (
    ("real_gdp_yoy_consensus", "M0061673", "万得一致预测:中国:GDP:当季同比"),
)


class MktEdbGdpConsensusMatrix(_EdbPanelBase):
    matrix_name = "mkt_cn_macro_edb_consensus_1q_indicator"
    matrix_source = "mkt.EDBDATA (Wind EDB) - 万得一致预测: GDP 当季同比 (季度)"
    transform_desc = "EDBINFO 代码+名称双重断言选码 → EDBDATA 原值 → 双 index: ann=报告期季末+25 天, biz=报告期季末; 去掉未来报告期"
    frequency = "1q"
    known_limitations = _EdbPanelBase._COMMON_LIMITS + _CONSENSUS_LIMITS + (
        "单位: %; 对应实际值为 mkt_cn_macro_edb_gdp_1q_indicator.real_gdp_yoy; 2010 年起",)

    def build(self, ctx):
        return _drop_future_periods(_build_panel(ctx, _GDP_CONSENSUS_SPECS, quarterly=True, lag_days=25))
