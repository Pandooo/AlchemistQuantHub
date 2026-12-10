"""MKT 内部个股风格打分 (回放) 与内部风格指数行情。

  mkt_cn_eq_stock_stylelabel_1m_ootv_long  ← MKT.CN_EQ_OTHER_LABELREPLAY   每月末 × 个股 × 风格标签 × 相关窗口 的三项打分 (长表)
  mkt_cn_eq_index_styleindex_1d_close      ← MKT.CN_EQ_INDEX_MKTINFO       内部风格指数 6 个 + 沪深 300 + 中证 1000 的日收盘 (宽表)

内部风格的打分逻辑 (用户 2026-11-25 口述): 个股先按财务等基本面标签打一个分 (score_factor), 再按与市场公认风格指数的
相关性打一个分 (score_mkt), 合成总分。实测 score_total = (2 × score_mkt + score_factor) ÷ 3 逐行成立; 三个分都是
0.1–1.0 的十档。八个标签: 价值 / 低估值 / 高估值 / 成长 / 动量 / 反转 / 大盘 / 小盘, 各对应一个指数
(VALUE / LOWPB / HIGHPB / GROWTH / MOMENTUM / REVERSAL / 000300.SH / 000852.SH)。

为什么打分是长表: 同一 (月末, 个股) 下有 8 个标签 × 3–4 个相关窗口, 且每个组合带 5 个数值; 铺成宽表要么拆成上百张,
要么丢掉窗口维度。保留长表, 透视放在消费侧 (MatrixAdapter.load_frame)。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.symbol_normalize import normalize_symbol_series

_LABEL = ".data/raw/mkt/cn_eq_other_labelreplay"
_INDEX = ".data/raw/mkt/cn_eq_index_mktinfo"
_LABEL_COLS = ("symbol", "label", "n_length", "benchmark", "correlation", "pvalue", "score_mkt", "score_factor", "score_total")


class StockStyleLabelOotvLongMatrix(BaseMatrix):
    matrix_name = "mkt_cn_eq_stock_stylelabel_1m_ootv_long"
    matrix_class = "raw_state"
    source = "mkt"
    author = "panyue"
    raw_cache_dir = "mkt/cn_eq_other_labelreplay"
    matrix_source = "MKT.CN_EQ_OTHER_LABELREPLAY (内部个股风格打分, 回放)"
    transform_desc = (
        "OOTV-long: one row per (month-end, stock, style label, correlation window); index=MultiIndex(ann_date=biz_date=trade_date); "
        "trade_code normalized; columns = symbol, label, n_length, benchmark, correlation, pvalue, score_mkt, score_factor, score_total"
    )
    scope = "上市个股; 8 个风格标签 (价值 / 低估值 / 高估值 / 成长 / 动量 / 反转 / 大盘 / 小盘); 相关窗口 6 / 12 / 36 / 60 个月"
    frequency = "1m"
    adjusted = "不适用"
    pit_strict = False                      # 长表: 同一月末下每只股票 × 标签 × 窗口一行
    known_limitations = (
        "长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径; 用 MatrixAdapter.load_frame / iter_frame_batches",
        "「回放」数据: 历史各月的打分是否只用了当时已知的数据 (财务披露时点、风格指数成分) 没有核实, 做历史检验时按可能含前视对待",
        "日期是日历月末, 不一定是交易日; 当月打分何时生成未知, 消费时按月末可得、次月生效处理",
        "股票覆盖不全: 2015–2020 年每月约 2,400–3,200 只, 2024 年起约 4,700–4,800 只, 少于当时的全部 A 股",
        "score_total = (2 × score_mkt + score_factor) ÷ 3; 三个分都是 0.1–1.0 的十档, score_mkt 约 76% 的行是最低档 0.1",
        "correlation 是个股与对应风格指数的相关系数 (对收益还是对超额收益未核实); pvalue 的含义未核实",
        "n_length = 60 只有少量行; 大盘 / 小盘两个标签对应的是沪深 300 / 中证 1000",
    )
    dependencies = (
        MatrixDependency(ref=_LABEL, ref_type="raw", fields=("trade_date", "trade_code", "n_length", "v_type_label", "benchmark", "n_correlation", "n_pvalue",
                                                            "score_mkt", "score_factor", "score_total")),
    )

    def build(self, ctx):
        df = ctx.sql(
            """
            SELECT trade_date, trade_code AS symbol, v_type_label AS label, CAST(n_length AS SMALLINT) AS n_length, benchmark,
                   n_correlation AS correlation, n_pvalue AS pvalue, score_mkt, score_factor, score_total
            FROM lab WHERE trade_date IS NOT NULL AND trade_code IS NOT NULL
            """,
            lab="mkt/cn_eq_other_labelreplay",
        )
        dt = pd.to_datetime(df.pop("trade_date"), errors="coerce").dt.normalize()
        df["symbol"] = normalize_symbol_series(df["symbol"])
        for c in ("label", "benchmark"):
            df[c] = df[c].astype("category")
        df.index = pd.MultiIndex.from_arrays([dt, dt], names=["ann_date", "biz_date"])
        df = df[df.index.get_level_values(0).notna()]
        return df[list(_LABEL_COLS)].sort_index(kind="stable")


class StyleIndexCloseMatrix(BaseMatrix):
    matrix_name = "mkt_cn_eq_index_styleindex_1d_close"
    matrix_class = "raw_direct"
    source = "mkt"
    author = "panyue"
    raw_cache_dir = "mkt/cn_eq_index_mktinfo"
    matrix_source = "MKT.CN_EQ_INDEX_MKTINFO (子集: 内部风格指数 6 个 + 沪深 300 + 中证 1000)"
    transform_desc = "pivot n_close to wide: index=MultiIndex(ann_date=biz_date=trade_date), columns=index code as in source"
    scope = "8 个指数: VALUE / GROWTH / LOWPB / HIGHPB / MOMENTUM / REVERSAL (内部自定义, 等权, 全收益) 与 000300.SH / 000852.SH (价格指数)"
    frequency = "1d"
    adjusted = "指数点位; 内部风格指数为全收益口径, 沪深 300 与中证 1000 为价格指数 (不含分红)"
    known_limitations = (
        "列名是来源库里的指数代码, 不是平台的指数代码格式 (内部风格指数没有交易所代码)",
        "6 个内部风格指数是等权、全收益指数; 沪深 300 与中证 1000 是价格指数 —— 两类直接比收益时后者每年少掉分红",
        "各指数起始日不同: 风格指数 2000-01-04 (行业动量 2001-12-31), 沪深 300 2002-01-04, 中证 1000 2004-12-31; 之前为空",
        "风格指数的成分与编制细则不在数据里, 只有名称、加权方式与口径 (见 raw 的 cn_eq_index_basicinfo)",
    )
    dependencies = (MatrixDependency(ref=_INDEX, ref_type="raw", fields=("trade_code", "trade_date", "n_close")),)

    def build(self, ctx):
        df = ctx.sql("SELECT trade_date, trade_code, n_close FROM idx WHERE n_close IS NOT NULL", idx="mkt/cn_eq_index_mktinfo")
        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce").dt.normalize()
        wide = df.pivot_table(index="trade_date", columns="trade_code", values="n_close", aggfunc="last").sort_index()
        wide.columns.name = None
        wide.index = pd.MultiIndex.from_arrays([wide.index, wide.index], names=["ann_date", "biz_date"])
        return wide
