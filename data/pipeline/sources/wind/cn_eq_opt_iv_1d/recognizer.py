"""Wind cn_eq_opt_iv_1d — Recognizer.

职责: 读取 wind_import.py 导入后的原始年度 parquet,
      验证 schema 与 COPTIONIMPLIEDVOLATILITY DDL 对齐,
      返回基本统计信息供 CLI 展示和 structurer 前置校验。

期望原始列 (Wind 导出后经 _post_process 小写化):
    contract_id, s_info_sccode, volatility_type, term,
    w_anal_underlyingimpliedvol, apply_model, source1, trade_dt

注意:
- OBJECT_ID / OPDATE / OPMODE 已在 wind_export.py 的 _post_process 中剔除
- trade_dt 由 wind_export.py _convert_dates 自动转为 datetime (YYYYMMDD → datetime64)
- volatility_type 为 NUMBER(9,0), _post_process 后可能是 float64 (含 NaN)
- w_anal_underlyingimpliedvol 单位待确认: 若 mean > 1.0 则为百分比形式
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

# 核心必需列 (导出后小写列名)
CORE_COLS = {
    "contract_id",
    "s_info_sccode",
    "volatility_type",
    "term",
    "w_anal_underlyingimpliedvol",
    "apply_model",
    "source1",
    "trade_dt",
}


def recognize(path: Path) -> dict:
    """读取 parquet, 校验 schema, 返回统计摘要。

    Returns:
        dict with keys:
            row_count, col_count, schema, trade_dt_min, trade_dt_max,
            contract_count, missing_core_cols, extra_cols,
            vol_type_counts, term_counts, apply_model_counts, source1_counts,
            iv_null_pct, iv_min, iv_max, iv_mean
    """
    df = pd.read_parquet(path)

    actual_cols = set(df.columns.tolist())
    missing_core = CORE_COLS - actual_cols
    extra_cols = actual_cols - CORE_COLS

    # trade_dt 范围
    trade_dt_col = "trade_dt" if "trade_dt" in df.columns else None
    trade_dt_min = trade_dt_max = None
    if trade_dt_col:
        valid = df[trade_dt_col].dropna()
        if not valid.empty:
            trade_dt_min = str(valid.min())
            trade_dt_max = str(valid.max())

    # 合约覆盖数
    contract_count = 0
    if "contract_id" in df.columns:
        contract_count = df["contract_id"].nunique()

    # 枚举字段 value_counts (top 20)
    def _vcounts(col: str) -> dict:
        if col not in df.columns:
            return {}
        return df[col].value_counts(dropna=False).head(20).to_dict()

    vol_type_counts = _vcounts("volatility_type")
    term_counts = _vcounts("term")
    apply_model_counts = _vcounts("apply_model")
    source1_counts = _vcounts("source1")

    # iv 字段统计
    iv_null_pct = 0.0
    iv_min = iv_max = iv_mean = None
    if "w_anal_underlyingimpliedvol" in df.columns:
        iv_col = df["w_anal_underlyingimpliedvol"]
        iv_null_pct = round(iv_col.isnull().mean() * 100, 2)
        valid_iv = iv_col.dropna()
        if not valid_iv.empty:
            iv_min = round(float(valid_iv.min()), 6)
            iv_max = round(float(valid_iv.max()), 6)
            iv_mean = round(float(valid_iv.mean()), 6)

    result = {
        "row_count": len(df),
        "col_count": len(df.columns),
        "schema": {col: str(df[col].dtype) for col in df.columns},
        "trade_dt_min": trade_dt_min,
        "trade_dt_max": trade_dt_max,
        "contract_count": contract_count,
        "missing_core_cols": sorted(missing_core),
        "extra_cols": sorted(extra_cols),
        "vol_type_counts": {str(k): int(v) for k, v in vol_type_counts.items()},
        "term_counts": {str(k): int(v) for k, v in term_counts.items()},
        "apply_model_counts": {str(k): int(v) for k, v in apply_model_counts.items()},
        "source1_counts": {str(k): int(v) for k, v in source1_counts.items()},
        "iv_null_pct": iv_null_pct,
        "iv_min": iv_min,
        "iv_max": iv_max,
        "iv_mean": iv_mean,
    }

    if missing_core:
        import warnings
        warnings.warn(
            f"[recognizer] 缺少核心列: {sorted(missing_core)}. "
            "可能是导出脚本未包含全字段或 _post_process 列名映射差异。",
            UserWarning,
            stacklevel=2,
        )

    return result
