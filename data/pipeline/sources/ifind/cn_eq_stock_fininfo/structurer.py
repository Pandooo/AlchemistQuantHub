"""iFinD 财务报表响应解析 — tables → DataFrame。

THS_DS date_sequence 返回格式:
{
  "tables": [
    {"thscode": "600519.SH", "time": ["2024-12-31"], "table": {"ths_xxx_stock": [1234.56], ...}},
    ...
  ]
}

单日期请求时每个 table 只有 1 行数据。
"""

from __future__ import annotations

from typing import Any

import pandas as pd


def tables_to_dataframe(
    tables: list[dict[str, Any]],
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """将 THS_DS tables 列表转为 DataFrame。

    :param tables: API 返回的 tables 数组
    :param columns: 只保留这些列 (可选, 用于过滤)
    :return: DataFrame, 含 thscode + time + 指标列
    """
    rows: list[dict[str, Any]] = []
    for table in tables:
        thscode = table.get("thscode", "")
        time_list = table.get("time", [])
        tdata = table.get("table", {})

        # 单日期请求: time_list 通常只有 1 个元素
        n_rows = len(time_list) if time_list else 1
        for row_idx in range(n_rows):
            row: dict[str, Any] = {"thscode": thscode}
            if time_list:
                row["time"] = time_list[row_idx]

            for col_name, col_vals in tdata.items():
                if col_name in ("thscode", "time"):
                    continue
                if isinstance(col_vals, list) and row_idx < len(col_vals):
                    row[col_name] = col_vals[row_idx]
                elif isinstance(col_vals, list) and col_vals:
                    row[col_name] = col_vals[0]
                else:
                    row[col_name] = None
            rows.append(row)

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    if columns:
        keep = ["thscode", "time"] + [c for c in columns if c in df.columns]
        df = df[[c for c in keep if c in df.columns]]
    return df


def merge_layer_dataframes(
    layer_dfs: dict[str, pd.DataFrame],
) -> dict[str, pd.DataFrame]:
    """合并元数据到各层 DataFrame。

    元数据 (meta) 按 thscode+time 合并到 BS/IS/CF 层。
    """
    meta_df = layer_dfs.pop("meta", None)
    if meta_df is None or meta_df.empty:
        return layer_dfs

    for name, df in layer_dfs.items():
        if df.empty:
            continue
        merge_on = [c for c in ["thscode", "time"] if c in df.columns and c in meta_df.columns]
        if merge_on:
            layer_dfs[name] = df.merge(meta_df, on=merge_on, how="left")

    return layer_dfs
