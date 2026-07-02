"""ricequant cn_indx_turnover 宽基指数日换手率 matrix (raw_direct, OTV 直转 pivot)。

产出: ricequant_cn_indx_turnover_1d_rate (dtlc_rl beta_liq / market_env#4 消费)。

考证源: 研究期一次性建库 (2026-06-29, dtlc_rl 数据缺口①), 源脚本未留存; 本类按
``.data/matrix/ricequant_cn_indx_turnover_1d_rate.md`` §1/§2 + 状态库 matrix_contract
草稿 ``auto_ricequant_cn_indx_turnover_1d_rate`` (fields_spec: date/symbol/
turnover_rate, ann==biz=date) 记载配方重建:

- turnover_rate 为 raw 侧预派生列 (raw 构建时 get_price(total_turnover) /
  index_indicator(circulation_market_value), cmv<=0 -> NaN), matrix 层为机械 pivot;
- ``dropna_subset=["turnover_rate"]`` — 当日未结算 cmv=0 的最新交易日全 NaN 行
  剔除 (与现存产物尾端一致: raw 到 2026-06-29 而 matrix 止于 2026-06-26);
- 声明式 raw_direct: convert 内 OTVHandler.fit + normalize_columns
  (000300.XSHG -> 000300.SH) + float32。

parity 结论 (2026-07-02, 同当前 raw): 全量重建 vs 现存 parquet 逐字节一致
(assert_frame_equal check_exact + 落盘 filecmp), shape 4000 x 4。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class IndxTurnoverRateMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_indx_turnover_1d_rate"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.cn_indx_turnover (指数日换手率, 派生)"
    transform_desc = (
        "turnover_rate = get_price(total_turnover) / index_indicator(circulation_market_value); "
        "OTV pivot, 指数代码当 symbol"
    )
    scope = "宽基指数 (中证全指/沪深300/中证1000/中证500) 日换手率, 2010 至今"
    adjusted = "不适用 (换手率)"
    frequency = "1d"
    known_limitations = (
        "turnover_rate 为日换手率 (成交额/流通市值), 典型值 ~0.01-0.03 (1%-3%/日); "
        "000852 中证1000 2014-10-31 发布前无 cmv, 000985 中证全指 2011-08-31 前无 cmv "
        "-> 换手率 NaN; 当日未结算 cmv=0 的最新交易日换手率为 NaN (全 NaN 日整行剔除); "
        "symbol 为指数代码 (Wind 格式), 不参与个股 universe/复权语义",
    )

    form = "OTV"
    raw_cache_dir = "ricequant/cn_indx_turnover"
    date_col = "date"
    fields_spec = {  # noqa: RUF012 — BaseMatrix 类级声明契约
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "turnover_rate",
    }
    loader = {  # noqa: RUF012 — BaseMatrix 类级声明契约
        "select_columns": ["date", "symbol", "turnover_rate"],
        "dropna_subset": ["turnover_rate"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_indx_turnover",
            ref_type="raw",
            fields=("date", "symbol", "total_turnover", "circulation_market_value", "turnover_rate"),
        ),
    )
