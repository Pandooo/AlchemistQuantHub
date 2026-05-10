"""Wind cn_eq_strange_trade_1d — Recognizer.

职责: 读取 wind_import.py 导入后的原始 parquet,
      验证 schema 与 ASHARESTRANGETRADE DDL 对齐,
      返回基本统计信息供 CLI 展示和 structurer 前置校验。

期望原始列 (Wind 导出后经 _post_process 小写化):
    wind_code, s_strange_bgdate, s_strange_enddate, s_strange_range,
    s_strange_volume, s_strange_amount, s_strange_tradername,
    s_strange_traderamount, s_strange_buyamount, s_strange_sellamount,
    s_variant_type

注意:
- OBJECT_ID / OPDATE / OPMODE 已在 wind_export.py 的 _post_process 中剔除
- S_STRANGE_BGDATE / ENDDATE 在此阶段仍为字符串 'YYYYMMDD' (structurer 负责转换)
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

# 期望出现的列 (小写, 对应 ASHARESTRANGETRADE 全字段去掉 Wind 内部管理列)
EXPECTED_COLS = {
    "wind_code",           # S_INFO_WINDCODE
    "s_strange_bgdate",    # S_STRANGE_BGDATE (YYYYMMDD 字符串)
    "s_strange_enddate",   # S_STRANGE_ENDDATE (YYYYMMDD 字符串)
    "s_strange_range",     # 涨跌幅 (%)
    "s_strange_volume",    # 总成交量 (万股)
    "s_strange_amount",    # 总成交金额
    "s_strange_tradername",    # 营业部名称
    "s_strange_traderamount",  # 营业部买卖金额
    "s_strange_buyamount",     # 买入金额 (元)
    "s_strange_sellamount",    # 卖出金额 (元)
    "s_variant_type",          # 异动类型码
}


def recognize(path: Path) -> dict:
    """读取 parquet, 校验 schema, 返回统计摘要。

    Returns:
        dict with keys:
            row_count, col_count, schema, enddate_min, enddate_max,
            variant_type_count, variant_types, missing_cols, extra_cols
    """
    df = pd.read_parquet(path)

    actual_cols = set(df.columns.tolist())
    missing_cols = EXPECTED_COLS - actual_cols
    extra_cols = actual_cols - EXPECTED_COLS

    # enddate 统计 (字符串 YYYYMMDD 可直接比较)
    enddate_col = "s_strange_enddate" if "s_strange_enddate" in df.columns else None
    enddate_min = enddate_max = None
    if enddate_col:
        valid = df[enddate_col].dropna()
        if not valid.empty:
            enddate_min = str(valid.min())
            enddate_max = str(valid.max())

    # S_VARIANT_TYPE 枚举
    variant_types: list[str] = []
    if "s_variant_type" in df.columns:
        variant_types = sorted(df["s_variant_type"].dropna().unique().tolist())

    result = {
        "row_count": len(df),
        "col_count": len(df.columns),
        "schema": {col: str(df[col].dtype) for col in df.columns},
        "enddate_min": enddate_min,
        "enddate_max": enddate_max,
        "variant_type_count": len(variant_types),
        "variant_types": variant_types,
        "missing_cols": sorted(missing_cols),
        "extra_cols": sorted(extra_cols),
    }

    if missing_cols:
        import warnings
        warnings.warn(
            f"[recognizer] 缺少期望列: {sorted(missing_cols)}. "
            "可能是 wind_export.py 未包含全字段或列名映射差异。",
            UserWarning,
            stacklevel=2,
        )

    return result
