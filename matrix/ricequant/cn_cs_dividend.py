"""ricequant cn_cs_dividend 每股税前现金分红事件 OTV matrix (class-base)。

产出: ricequant_cn_eq_stock_dividend_event_cash_before_tax_per_share
(source_normalized; F2 DP_TTM 复现依赖 — 除息日过去 365 天税前每股分红滚动和
/ 收盘价, 因子层消费; 与 raw_state 长表 ``ricequant_cn_eq_stock_dividend_event``
[rqalpha 入账用, 见 ``cn_eq_stock_event_stream.py``] 双形态并存)。

考证源: 原始构建脚本为 legacy_whf_factors_daily r0 期一次性 exploration 产物,
未入 git (孤儿消融时磁盘无源码); 本类按现存 ``.data/matrix/*.md`` §1/§2 记载配方
重建, 并以"重建产物 vs 现存 parquet 逐字节一致" (2026-07-02, raw 自 2026-06-03
后未再更新) 作为配方考证 parity 依据:

- cash_before_tax_per_share = dividend_cash_before_tax / 10
  (本地 raw 字段量级为每 10 股口径 → 归一为每股·元);
- ann_date = declaration_announcement_date (缺失回退 ex_dividend_date);
  biz_date = ex_dividend_date;
- 仅保留 ex_dividend_date 非空且现金分红 > 0 的事件;
- ``OTVHandler.fit`` 成形 (dedup keep last / sort / float32) + ``normalize_columns``。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

_RAW_DIVIDEND = ".data/raw/ricequant/cn_cs_dividend"


class DividendCashBeforeTaxPerShareMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_dividend_event_cash_before_tax_per_share"
    matrix_class = "source_normalized"
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.cn_cs_dividend — dividend_cash_before_tax / 10"
    transform_desc = (
        "OTV dividend event matrix; ann_date=declaration announcement date, "
        "biz_date=ex-dividend date, value=tax-before cash dividend per share in yuan"
    )
    derivation = (
        "cash_before_tax_per_share = dividend_cash_before_tax / 10. "
        "ann_date = declaration_announcement_date if present else ex_dividend_date; "
        "biz_date = ex_dividend_date; retain positive cash-dividend events only."
    )
    scope = "A stock full market"
    adjusted = "不复权; cash dividend is tax-before yuan per share"
    frequency = "event"
    known_limitations = (
        "Local cn_cs_dividend raw field magnitude aligns with per-10-share cash dividend, "
        "so this matrix normalizes by /10 to yuan per share.",
        "Only cash dividend events with non-null ex_dividend_date and positive cash "
        "amount are retained.",
        "PIT visibility uses declaration_announcement_date; rows missing that field "
        "fall back to ex_dividend_date.",
    )
    same_source_other = (
        {
            "path": "matrix/ricequant_cn_eq_stock_dividend_event",
            "diff_desc": "raw_state 事件长表版 (rqalpha get_dividend 入账用); 本 OTV 宽表为信号端每股口径",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=_RAW_DIVIDEND,
            ref_type="raw",
            fields=(
                "secu_code",
                "declaration_announcement_date",
                "ex_dividend_date",
                "dividend_cash_before_tax",
            ),
        ),
    )

    def build(self, ctx):
        dep = self.dependencies[0]
        raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
        if raw.empty:
            raise ValueError(f"empty raw after load: {dep.ref}")
        df = raw.copy()
        df["cash_before_tax_per_share"] = (
            pd.to_numeric(df["dividend_cash_before_tax"], errors="coerce") / 10.0
        )
        ann = pd.to_datetime(df["declaration_announcement_date"], errors="coerce")
        ex = pd.to_datetime(df["ex_dividend_date"], errors="coerce")
        df["_ann_visible"] = ann.fillna(ex)
        df = df[ex.notna() & (df["cash_before_tax_per_share"] > 0)]
        fitted = OTVHandler().fit(
            df,
            {
                "date_col": "ex_dividend_date",
                "ann_date_col": "_ann_visible",
                "biz_date_col": "ex_dividend_date",
                "symbol_col": "secu_code",
                "field": "cash_before_tax_per_share",
            },
        )
        return normalize_columns(fitted, parse_asset_cat(self.matrix_name))
