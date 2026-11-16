"""ricequant 事件流 matrix (raw_state 长表, 非 OTV pivot)。

class-base 迁移自 ``data/pipeline/sources/ricequant/build_event_stream_matrices.py``
(P1 raw_state pilot)。每个 ``build_*`` 函数 → 一个 ``BaseMatrix`` 子类:
transform 逻辑保留在 ``build()``, 元信息上收为类属性, 落盘统一委托 ``MatrixBuilder``
(收编原脚本裸 ``df.to_parquet``)。

产物 (matrix_class=raw_state, 事件长表, 消费端自过滤):
- ricequant_cn_eq_stock_dividend_event   ← raw cn_cs_dividend (rqalpha get_dividend)
- ricequant_cn_eq_stock_split_event      ← raw cn_cs_split    (rqalpha get_split)
- ricequant_cn_eq_stock_buy_back_event   ← raw cn_cs_buy_back (策略 prepare 消费)
"""

from __future__ import annotations

from quant_core.data.adapter.symbol_normalize import normalize_symbol_series
from quant_core.matrix import BaseMatrix, MatrixDependency


class DividendEventMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_dividend_event"
    # 事件长表 (一行一个事件), 不是「公告日 × 业务日」宽表: 回测引擎读取端按 order_book_id / symbol 列
    # 识别长表, 改成宽表会让除权事件静默失效 —— 故走规范里的类级逃生口, 跳过双索引校验。
    pit_strict = False
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.cn_cs_dividend - 分红事件流"
    transform_desc = (
        "事件长表 raw_state (非 OTV pivot): 过滤 ex_dividend_date 非空且 "
        "dividend_cash_before_tax>0, 列映射 declaration_announcement_date→"
        "announcement_date, symbol 归一 Wind 格式。dividend_cash_before_tax 为"
        "每 round_lot(=10) 股口径, 与 rqalpha 入账公式 shares/round_lot*cash 配对。"
    )
    scope = "A 股全市场"
    frequency = "event"
    adjusted = "不复权 (事件流)"
    time_range_col = "ex_dividend_date"
    known_limitations = (
        "rqalpha get_dividend 消费, 事件粒度=每次除息",
        "round_lot=10 为派息基数 (每10股派 cash 元), 非送转比例 — raw README 字段注释有误",
    )
    same_type_diff_source = (
        {
            "path": "matrix/ricequant_cn_eq_stock_dividend_event_cash_before_tax_per_share",
            "diff_desc": "OTV 宽表版 (ann=宣告日/biz=除权日, 每股口径), 信号端用; 本事件流为 rqalpha 入账用",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_dividend",
            ref_type="raw",
            fields=(
                "secu_code",
                "declaration_announcement_date",
                "ex_dividend_date",
                "book_closure_date",
                "payable_date",
                "dividend_cash_before_tax",
                "round_lot",
            ),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(self.dependencies[0])
        df = raw.rename(columns={"declaration_announcement_date": "announcement_date"})
        df = df[df["ex_dividend_date"].notna() & (df["dividend_cash_before_tax"] > 0)]
        df["order_book_id"] = normalize_symbol_series(df["secu_code"], "stock")
        cols = [
            "order_book_id",
            "announcement_date",
            "ex_dividend_date",
            "book_closure_date",
            "payable_date",
            "dividend_cash_before_tax",
            "round_lot",
        ]
        return df[cols].sort_values(["order_book_id", "ex_dividend_date"]).reset_index(drop=True)


class SplitEventMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_split_event"
    # 事件长表 (一行一个事件), 不是「公告日 × 业务日」宽表: 回测引擎读取端按 order_book_id / symbol 列
    # 识别长表, 改成宽表会让除权事件静默失效 —— 故走规范里的类级逃生口, 跳过双索引校验。
    pit_strict = False
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.cn_cs_split - 送转事件流"
    transform_desc = (
        "事件长表 raw_state: 过滤有效送转 (from/to>0, factor≠1), "
        "split_factor=to/from 显式重算 (raw cum_factor 实为单次比例, 不依赖其命名), "
        "ex_dividend_date→ex_date, symbol 归一 Wind 格式。"
    )
    scope = "A 股全市场"
    frequency = "event"
    adjusted = "不复权 (事件流)"
    time_range_col = "ex_date"
    known_limitations = ("rqalpha get_split 消费, split_factor=单次拆股倍数 (持仓股数×factor)",)
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_split",
            ref_type="raw",
            fields=(
                "secu_code",
                "ex_dividend_date",
                "split_coefficient_from",
                "split_coefficient_to",
            ),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(self.dependencies[0])
        df = raw.copy()
        df = df[
            df["ex_dividend_date"].notna()
            & (df["split_coefficient_from"] > 0)
            & (df["split_coefficient_to"] > 0)
        ]
        df["split_factor"] = df["split_coefficient_to"] / df["split_coefficient_from"]
        df = df[df["split_factor"] != 1.0]
        df["order_book_id"] = normalize_symbol_series(df["secu_code"], "stock")
        df = df.rename(columns={"ex_dividend_date": "ex_date"})
        return (
            df[["order_book_id", "ex_date", "split_factor"]]
            .sort_values(["order_book_id", "ex_date"])
            .reset_index(drop=True)
        )


class BuyBackEventMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_buy_back_event"
    # 事件长表 (一行一个事件), 不是「公告日 × 业务日」宽表: 回测引擎读取端按 order_book_id / symbol 列
    # 识别长表, 改成宽表会让除权事件静默失效 —— 故走规范里的类级逃生口, 跳过双索引校验。
    pit_strict = False
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.cn_cs_buy_back (rqdatac.get_buy_back) - A股股份回购事件流"
    transform_desc = (
        "事件长表 raw_state (非 OTV pivot): 保留全部 procedure 阶段行 "
        "(预案/决案/实施中/实施完成/终止 — 通用资产不绑定单一策略过滤), "
        "symbol 归一 Wind 格式, 按 (symbol, date) 排序。ann 语义列=date (公告日)。"
        "消费端按 procedure/purpose/date 自过滤 (如注销型回购: procedure=='实施完成' "
        "且 purpose 含注销语义且 date<=T)。"
    )
    scope = "A 股全市场"
    frequency = "event"
    adjusted = "不复权 (事件流)"
    time_range_col = "date"
    known_limitations = (
        "预案行仅 ~341 条 vs 实施完成 ~14546 条, 无计划 ID — 预案↔完成无法关联, 不支持计划级完成率",
        "purpose 为公告原文自由文本 (非枚举), 注销语义需关键词匹配 + 激励注销排除",
        "buy_back_value/volume/percent 在预案阶段为 NaN, 实施完成后填充",
        "PIT 消费: 按 date (公告日) <= T 过滤; write_off_date 滞后且部分缺失, 不可作信号时点",
    )
    same_type_diff_source = (
        {
            "path": "raw/gild/README",
            "diff_desc": "聚源 LC_SharesRepurchase 专题表 (源端存在未落地, 预案+实施双行可支持计划级完成率, 待接入)",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_buy_back",
            ref_type="raw",
            fields=(
                "secu_code",
                "date",
                "procedure",
                "purpose",
                "buy_back_volume",
                "buy_back_value",
                "buy_back_percent",
                "value_floor",
                "value_ceiling",
                "write_off_date",
            ),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(self.dependencies[0])
        df = raw.copy()
        df = df[df["date"].notna() & df["secu_code"].notna()]
        df["symbol"] = normalize_symbol_series(df["secu_code"], "stock")
        cols = [
            "symbol",
            "date",
            "procedure",
            "purpose",
            "share_type",
            "buy_back_mode",
            "buy_back_volume",
            "buy_back_value",
            "buy_back_percent",
            "volume_floor",
            "volume_ceiling",
            "value_floor",
            "value_ceiling",
            "buy_back_start_date",
            "buy_back_end_date",
            "write_off_date",
        ]
        return df[cols].sort_values(["symbol", "date"]).reset_index(drop=True)
