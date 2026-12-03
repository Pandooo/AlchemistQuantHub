"""gild 公募基金净值长表 + 基金档案长表 (raw_state, 非 pivot)。

  gild_cn_fund_nav_equity_mixed_ootv_long  ← MF_NetValue + MF_FundArchives   股票型与混合型 (不含偏债混合) 的逐日净值
  gild_cn_fund_archives_ootv_long          ← MF_FundArchives + CT_SystemConst + SecuMain 全部公募基金的档案 (简称、类型、风格分类、成立日、主份额代码、业绩基准与投资范围原文)

为什么是长表: 净值的可见日 (infopubldate) 与净值日 (enddate) 不同, 且各基金披露时点不一 ——
按 (可见日, 净值日) 做宽表会有 1.28 万行 × 2 万列的稀疏阵; 与同目录的基金持仓表一致, 保留长表, 透视放在消费侧。

范围 (用户 2026-11-24 裁定, 用于后续基金研究): 股票型 + 混合型里「偏股到灵活配置」的部分, **去掉偏债混合**。
聚源没有证监会口径的「偏股 / 偏债混合」二级标签, `investstyle` 是晨星式分类; 其中偏债一侧 = 保守混合型及其沪港深、
封闭式版本, 另有个别被归在混合型下的债券类标签, 一并剔除 (见 _EXCLUDE_STYLES)。目标日期、市场中性策略不属于偏债,
保留在表里, 由消费侧按 `gild_cn_fund_archives_ootv_long` 的分类再筛。

复权: `nvdailygrowthrate` (单位净值日增长率) 已含分红再投资 —— 2025-03-07 两只分红基金的除息日实测: 单位净值 −4.6% / −4.4%,
该字段 −0.17%, 与「累计净值的变动 ÷ 前一日单位净值」逐位一致。消费侧把它连乘即得复权收益; 单位净值本身不复权。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency

_NV = ".data/raw/gild/MF_NetValue"
_ARCH = ".data/raw/gild/MF_FundArchives"
_CONST = ".data/raw/gild/CT_SystemConst"

#: 基金类别代码: 股票型 / 混合型
_EQUITY_MIXED = (1101, 1103)
#: 从混合型里剔除的风格分类 (CT_SystemConst lb=1093): 保守混合型 11 / 保守混合型(封闭) 49 / 沪港深保守混合型 91 /
#: 沪港深保守混合型(封闭) 97, 以及被归在混合型下的 积极债券型 5 / 可转债型 39 / 纯债型 40
_EXCLUDE_STYLES = (11, 49, 91, 97, 5, 39, 40)

_NAV_COLS = ("fundcode", "unitnv", "accumulatedunitnv", "nvdailygrowthrate")
_ARCH_COLS = ("fundcode", "fundabbr", "maincode", "fundtypecode", "fundtype", "investmenttype", "investstyle", "investstyle_name",
              "operation_type", "establishmentdate", "expiredate", "performancebenchmark", "investfield")


class FundNavEquityMixedOotvLongMatrix(BaseMatrix):
    matrix_name = "gild_cn_fund_nav_equity_mixed_ootv_long"
    matrix_class = "raw_state"
    source = "gild"
    author = "panyue"
    raw_cache_dir = "gild/MF_NetValue"
    matrix_source = "gild.MF_NetValue + MF_FundArchives (基金代码与类型)"
    transform_desc = (
        "join MF_FundArchives on InnerCode (fund code + type filter); OOTV-long: one row per fund per NAV date; "
        "index=MultiIndex(ann_date=infopubldate, biz_date=enddate); columns = fundcode, unitnv, accumulatedunitnv, nvdailygrowthrate"
    )
    scope = "股票型与混合型公募基金 (混合型不含偏债混合), 含全部份额类别"
    frequency = "1d/PIT"
    adjusted = "单位净值不复权; nvdailygrowthrate 为含分红再投资的日增长率 (小数)"
    pit_strict = False                      # 长表: 同一 (可见日, 净值日) 下每只基金一行
    known_limitations = (
        "长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径; 用 MatrixAdapter.load_frame / iter_frame_batches",
        "范围按聚源晨星式风格分类剔除保守混合型 (含沪港深、封闭式版本) 与个别债券类标签; 没有证监会口径的偏股 / 偏债二级标签, "
        "需要更严的偏股口径时在消费侧按股票仓位再筛",
        "同一基金的 A / C 等份额各占一个 fundcode; 主份额见 gild_cn_fund_archives_ootv_long 的 maincode",
        "净值可见日一般为净值日的下一个自然日; 少数基金补披露, ann_date 可能晚很多",
        "nvdailygrowthrate 约 0.1% 的行为空 (成立首日等); 复权收益由消费侧连乘, 遇空按 0 处理会低估, 应改用相邻单位净值与分红核对",
    )
    dependencies = (
        MatrixDependency(ref=_NV, ref_type="raw", fields=("innercode", "infopubldate", "enddate", "unitnv", "accumulatedunitnv", "nvdailygrowthrate")),
        MatrixDependency(ref=_ARCH, ref_type="raw", fields=("innercode", "secucode", "fundtypecode", "investstyle")),
    )

    def build(self, ctx):
        df = ctx.sql(
            f"""
            SELECT a.secucode AS fundcode, n.infopubldate, n.enddate, n.unitnv, n.accumulatedunitnv, n.nvdailygrowthrate
            FROM nv n JOIN arch a ON n.innercode = a.innercode
            WHERE a.fundtypecode IN {_EQUITY_MIXED}
              AND NOT (a.fundtypecode = 1103 AND a.investstyle IN {_EXCLUDE_STYLES})
              AND a.secucode IS NOT NULL AND n.infopubldate IS NOT NULL AND n.enddate IS NOT NULL
            """,
            nv="gild/MF_NetValue", arch="gild/MF_FundArchives",
        )
        ann = pd.to_datetime(df.pop("infopubldate"), errors="coerce").dt.normalize()
        biz = pd.to_datetime(df.pop("enddate"), errors="coerce").dt.normalize()
        df["fundcode"] = df["fundcode"].astype(str).str.zfill(6)
        for c in ("unitnv", "accumulatedunitnv", "nvdailygrowthrate"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
        df.index = pd.MultiIndex.from_arrays([ann, biz], names=["ann_date", "biz_date"])
        df = df[df.index.get_level_values(0).notna() & df.index.get_level_values(1).notna()]
        return df[list(_NAV_COLS)].sort_index(kind="stable")


class FundArchivesOotvLongMatrix(BaseMatrix):
    matrix_name = "gild_cn_fund_archives_ootv_long"
    matrix_class = "raw_state"
    source = "gild"
    author = "panyue"
    raw_cache_dir = "gild/MF_FundArchives"
    matrix_source = "gild.MF_FundArchives + CT_SystemConst (风格分类名称)"
    transform_desc = (
        "one row per fund (share class); index=MultiIndex(ann_date=biz_date=establishmentdate); "
        "investstyle decoded with CT_SystemConst lb=1093; type renamed to operation_type"
    )
    scope = "全部公募基金 (各份额类别各一行), 已成立的"
    frequency = "static"
    adjusted = "不适用"
    pit_strict = False                      # 长表: 同一成立日有多只基金
    known_limitations = (
        "长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径; 用 MatrixAdapter.load_frame",
        "档案是导出时点的快照: 类型、风格分类、到期日都是最新值, 不是历史时点值 —— 用它回看历史上的基金分类有前视",
        "investmenttype: 16 = 非指数, 7 = 指数型, 8 = 优化指数型; investstyle 为晨星式分类, 没有证监会口径的偏股 / 偏债混合标签",
        "maincode = 主份额的基金代码 (fundcode == maincode 即主份额)",
        "performancebenchmark = 业绩比较基准的原文, investfield = 基金合同里投资范围的原文 (2026-11-24 追加, 供拆解基金的投资域); 二者都是最新值, 历史上变更过的看不到",
        "未成立 (establishmentdate 为空) 的基金不在表内",
    )
    dependencies = (
        MatrixDependency(ref=_ARCH, ref_type="raw", fields=("innercode", "secucode", "maincode", "fundtypecode", "fundtype", "investmenttype", "investstyle", "type",
                                                           "establishmentdate", "expiredate", "performancebenchmark", "investfield")),
        MatrixDependency(ref=_CONST, ref_type="raw", fields=("lb", "dm", "ms")),
        MatrixDependency(ref=".data/raw/gild/SecuMain", ref_type="raw", fields=("innercode", "secuabbr")),
    )

    def build(self, ctx):
        df = ctx.sql(
            """
            SELECT a.secucode AS fundcode, s.secuabbr AS fundabbr, a.maincode, a.fundtypecode, a.fundtype, a.investmenttype, a.investstyle, c.ms AS investstyle_name,
                   a.type AS operation_type, a.establishmentdate, a.expiredate, a.performancebenchmark, a.investfield
            FROM arch a LEFT JOIN (SELECT dm, any_value(ms) AS ms FROM const WHERE lb = 1093 GROUP BY dm) c ON a.investstyle = c.dm
                        LEFT JOIN (SELECT innercode, any_value(secuabbr) AS secuabbr FROM secu GROUP BY innercode) s ON a.innercode = s.innercode
            WHERE a.secucode IS NOT NULL AND a.establishmentdate IS NOT NULL
            """,
            arch="gild/MF_FundArchives", const="gild/CT_SystemConst", secu="gild/SecuMain",
        )
        for c in ("fundcode", "maincode"):
            df[c] = df[c].astype(str).str.zfill(6)
        for c in ("fundtypecode", "investmenttype", "investstyle", "operation_type"):
            df[c] = pd.to_numeric(df[c], errors="coerce").astype("Int64")
        est = pd.to_datetime(df["establishmentdate"], errors="coerce").dt.normalize()
        df["establishmentdate"] = est
        df["expiredate"] = pd.to_datetime(df["expiredate"], errors="coerce").dt.normalize()
        df = df[est.notna()].sort_values(["establishmentdate", "fundcode"], kind="stable")
        df.index = pd.MultiIndex.from_arrays([df["establishmentdate"], df["establishmentdate"]], names=["ann_date", "biz_date"])
        return df[list(_ARCH_COLS)]
