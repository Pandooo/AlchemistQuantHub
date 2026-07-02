"""ricequant cn_indx_valuation 宽基/风格指数日估值 PB matrix (raw_direct, OTV 直转 pivot)。

产出: ricequant_cn_indx_valuation_1d_pb (dtlc_rl market_env#6 相对市净率动量消费)。

考证源: 研究期一次性建库 (2026-06-29, dtlc_rl 数据缺口②), 源脚本未留存; 本类按
``.data/matrix/ricequant_cn_indx_valuation_1d_pb.md`` §1/§2 + 状态库 matrix_contract
草稿 ``auto_ricequant_cn_indx_valuation_1d_pb`` (fields_spec: date/symbol/pb_lyr,
ann==biz=date) 记载配方重建:

- index_indicator(pb_lyr) 机械 OTV pivot, 指数代码当 symbol;
- ``dropna_subset=["pb_lyr"]`` — 最新交易日未结算 pb_lyr 全 NaN 行剔除
  (与现存产物尾端一致: raw 到 2026-06-29 而 matrix 止于 2026-06-26);
- 声明式 raw_direct: convert 内 OTVHandler.fit + normalize_columns
  (000985.XSHG -> 000985.SH) + float32。

parity 结论 (2026-07-02, 同当前 raw): 全量重建 vs 现存 parquet 逐字节一致
(assert_frame_equal check_exact + 落盘 filecmp), shape 3617 x 3。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class IndxValuationPbMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_indx_valuation_1d_pb"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.cn_indx_valuation (指数 PB lyr)"
    transform_desc = "index_indicator(pb_lyr) OTV pivot, 指数代码当 symbol"
    scope = "指数 PB (lyr): 000990.XSHG 成长 / 000991.XSHG 价值 / 000985.XSHG 全指, 2010 至今"
    adjusted = "不适用 (估值)"
    frequency = "1d"
    known_limitations = (
        "pb_lyr = 成分股市值之和 / 最新年报归属母公司净资产之和; ricequant 仅支持部分"
        "市值加权指数估值; 国证 399370/399371 无 PB, 已替换为全指成长/价值 000990/000991; "
        "symbol 为指数代码 (Wind 格式)",
    )

    form = "OTV"
    raw_cache_dir = "ricequant/cn_indx_valuation"
    date_col = "date"
    fields_spec = {  # noqa: RUF012 — BaseMatrix 类级声明契约
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "pb_lyr",
    }
    loader = {  # noqa: RUF012 — BaseMatrix 类级声明契约
        "select_columns": ["date", "symbol", "pb_lyr"],
        "dropna_subset": ["pb_lyr"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_indx_valuation",
            ref_type="raw",
            fields=("date", "symbol", "pb_lyr"),
        ),
    )
