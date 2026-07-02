"""ricequant cn_macro_shibor Shibor 银行间同业拆放利率 matrix (raw_direct, 宽表 melt 后 OTV pivot)。

产出: ricequant_cn_macro_shibor_1d_tenor (dtlc_rl market_env#8 国内流动性消费, ON 列)。

考证源: 研究期一次性建库 (2026-06-29, dtlc_rl 数据缺口④), 源脚本未留存; 本类按
``.data/matrix/ricequant_cn_macro_shibor_1d_tenor.md`` §1/§2 + 状态库 matrix_contract
草稿 ``auto_ricequant_cn_macro_shibor_1d_tenor`` (fields_spec: date/tenor/rate,
ann==biz=date) 记载配方重建, 装载方式对齐同构已发布契约 ``zhang_macro_yield_tenor``
(同为宽表期限列 melt):

- melt(id_vars=['date'], value_vars=[ON..1Y 8 期限列], var_name='tenor',
  value_name='rate') + dropna(subset=['rate']);
- OTVHandler.fit (ann==biz=date, dedup keep last — raw 年度分区存在重复日行) +
  normalize_columns (tenor 标签透传) + float32。

parity 结论 (2026-07-02): raw 在 matrix 建后有增量 (2026-06-30 刷新追加
2026-06-26/06-29 两日), 全量重建多 2 行 (尾端 raw 漂移); 现存窗口
(2006-10-08 - 2026-06-25, 4923 x 8) 切片逐字节一致 (assert_frame_equal
check_exact) — 配方考证成立, PASS(existing-window)。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_TENORS = ("ON", "1W", "2W", "1M", "3M", "6M", "9M", "1Y")


class MacroShiborTenorMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_macro_shibor_1d_tenor"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.cn_macro_shibor (Shibor 银行间同业拆放利率)"
    transform_desc = "宽表期限列 melt 为长表后 OTV pivot; tenor 当 symbol 维"
    scope = "中国银行间同业拆放利率全期限 (隔夜~1年), 2006-10 至今"
    adjusted = "不适用 (利率数据)"
    frequency = "1d"
    known_limitations = (
        "利率为年化百分比 (1.85 = 1.85%/年), 使用时按需 /100 转小数; 数据始于 "
        "2006-10-08 (Shibor 正式发布日), 此前无数据; 9M 期限部分年份存在空值 "
        "(流动性差报价不稳定); tenor 维是期限标签非证券代码, 不参与 universe/复权语义",
    )

    form = "OTV"
    raw_cache_dir = "ricequant/cn_macro_shibor"
    date_col = "date"
    fields_spec = {  # noqa: RUF012 — BaseMatrix 类级声明契约
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "tenor",
        "field": "rate",
    }
    loader = {  # noqa: RUF012 — BaseMatrix 类级声明契约
        "melt": {
            "id_col": "date",
            "var_col": "tenor",
            "value_col": "rate",
            "value_columns": list(_TENORS),
        },
        "dropna_subset": ["rate"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_macro_shibor",
            ref_type="raw",
            fields=("date", *_TENORS),
        ),
    )
