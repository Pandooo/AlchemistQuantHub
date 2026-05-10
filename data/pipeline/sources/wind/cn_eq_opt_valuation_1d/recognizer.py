"""Wind cn_eq_opt_valuation_1d — Recognizer.

职责: 读取 wind_import.py 导入后的原始年度 parquet,
      验证 schema 与 WINDCHINAOPTIONVALUATION JOIN CHINAOPTIONDESCRIPTION 对齐,
      返回基本统计信息供 CLI 展示和 structurer 前置校验。

期望原始列 (wind_export 导出后 _post_process 小写化, s_info_windcode → wind_code):
    trade_dt, wind_code, sccode, name, callput, strike_price,
    maturity_date, maturity_month, first_trade_date, last_trading_date,
    exercising_end, excode, exname, contract_unit, adj_sign,
    iv, theore_price, delta, gamma, vega, theta, rho
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

CORE_COLS = {
    "wind_code",          # _post_process 把 s_info_windcode 重命名为 wind_code
    "trade_dt",
    "sccode",
    "callput",
    "strike_price",
    "maturity_date",
    "iv",
    "delta",
    "gamma",
    "vega",
    "theta",
    "rho",
}


def recognize(path: Path) -> dict:
    """读取 parquet, 校验 schema, 返回统计摘要。"""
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

    contract_count = df["wind_code"].nunique() if "wind_code" in df.columns else 0

    # callput 分布 (确认 1=Call / 2=Put 假设)
    callput_counts = {}
    if "callput" in df.columns:
        callput_counts = {
            str(k): int(v) for k, v in df["callput"].value_counts(dropna=False).head(5).items()
        }

    # 标的系列分布 (sccode)
    sccode_counts = {}
    if "sccode" in df.columns:
        sccode_counts = {
            str(k): int(v) for k, v in df["sccode"].value_counts(dropna=False).head(20).items()
        }

    # IV / Greeks 统计
    def _field_stats(col: str) -> dict:
        if col not in df.columns:
            return {"null_pct": None, "min": None, "max": None, "mean": None}
        s = df[col]
        null_pct = round(s.isnull().mean() * 100, 2)
        valid = s.dropna()
        if valid.empty:
            return {"null_pct": null_pct, "min": None, "max": None, "mean": None}
        return {
            "null_pct": null_pct,
            "min": round(float(valid.min()), 6),
            "max": round(float(valid.max()), 6),
            "mean": round(float(valid.mean()), 6),
        }

    iv_stats = _field_stats("iv")
    delta_stats = _field_stats("delta")
    strike_stats = _field_stats("strike_price")

    result = {
        "row_count": len(df),
        "col_count": len(df.columns),
        "schema": {col: str(df[col].dtype) for col in df.columns},
        "trade_dt_min": trade_dt_min,
        "trade_dt_max": trade_dt_max,
        "contract_count": contract_count,
        "missing_core_cols": sorted(missing_core),
        "extra_cols": sorted(extra_cols),
        "callput_counts": callput_counts,
        "sccode_counts": sccode_counts,
        "iv_stats": iv_stats,
        "delta_stats": delta_stats,
        "strike_stats": strike_stats,
    }

    if missing_core:
        import warnings
        warnings.warn(
            f"[recognizer] 缺少核心列: {sorted(missing_core)}. "
            "可能是导出脚本未包含全字段或 JOIN 失败。",
            UserWarning,
            stacklevel=2,
        )

    return result
