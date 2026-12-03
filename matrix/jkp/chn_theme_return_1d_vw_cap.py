"""JKP 中国 13 主题日收益 raw-direct matrix。"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

THEMES = (
    "accruals",
    "debt_issuance",
    "investment",
    "low_leverage",
    "low_risk",
    "momentum",
    "profit_growth",
    "profitability",
    "quality",
    "seasonality",
    "short_term_reversal",
    "size",
    "value",
)


class JkpChnThemeReturnMatrix(BaseMatrix):
    matrix_name = "jkp_cn_eq_market_theme_return_1d_vw_cap"
    source = "jkp"
    author = "panyue"
    form = "OTV"
    raw_dataset = "jkp_chn_theme_return_1d_vw_cap"
    raw_cache_dir = "jkp/chn_theme_return_1d_vw_cap"
    matrix_source = "JKP Global Factor Data - [chn]_[all_themes]_[daily]_[vw_cap] 13 theme returns"
    transform_desc = "Wide theme-return columns melt to date × theme OTV; no rescaling, no fill"
    scope = "中国市场 JKP 13 主题多空日收益 (capped value weight)"
    adjusted = "不适用"
    frequency = "1d"
    known_limitations = (
        "官网约每年更新一次; 当前版本截至 2025-12-31, 2026 年无数据。",
        "各主题起点不同 (1993-11 ~ 1996-08); 早期缺失不填充。",
        "数值为当日多空组合收益 (收盘后可得); 许可 CC BY-NC 4.0, 使用须引用 JKP (2023)。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "theme",
        "field": "theme_return",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "melt": {
            "id_col": "date",
            "var_col": "theme",
            "value_col": "theme_return",
            "value_columns": list(THEMES),
        },
        "dropna_subset": ["date", "theme", "theme_return"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/jkp/chn_theme_return_1d_vw_cap",
            ref_type="raw",
            fields=("date", *THEMES),
        ),
    )
