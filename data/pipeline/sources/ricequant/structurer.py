"""米筐 DataFrame 标准化。"""

from __future__ import annotations

import pandas as pd

EXCHANGE_MAP = {"XSHG": "SH", "XSHE": "SZ"}


def normalize_code(code: str) -> str:
    """000001.XSHE → 000001.SZ"""
    if pd.isna(code):
        return code
    if "." not in str(code):
        return code
    c, ex = str(code).rsplit(".", 1)
    return f"{c}.{EXCHANGE_MAP.get(ex, ex)}"


def normalize_df(df: pd.DataFrame, code_col: str = "order_book_id") -> pd.DataFrame:
    """标准化 DataFrame 中的代码列。"""
    if code_col in df.columns:
        normalized = df[code_col].apply(normalize_code)
        if "secu_code" in df.columns:
            df["secu_code"] = df["secu_code"].where(df["secu_code"].notna(), normalized)
            df["secu_code"] = df["secu_code"].apply(normalize_code)
            df = df.drop(columns=[code_col])
        else:
            df[code_col] = normalized
            df = df.rename(columns={code_col: "secu_code"})
    elif "secu_code" in df.columns:
        df["secu_code"] = df["secu_code"].apply(normalize_code)
    elif code_col in df.index.names:
        idx = df.index.get_level_values(code_col).map(normalize_code)
        df.index = df.index.set_levels(idx, level=code_col)
        df.index = df.index.rename({code_col: "secu_code"})
    return df


class RqStructurer:
    """米筐数据标准化处理器。

    操作:
    1. 多级索引 → 扁平列
    2. order_book_id → secu_code (XSHE→SZ, XSHG→SH)
    3. 日期列名标准化
    4. Mode C 布尔宽转长
    """

    def __init__(self, code_col: str = "order_book_id"):
        self.code_col = code_col

    def structure(
        self,
        df: pd.DataFrame | None,
        rename_columns: dict[str, str] | None = None,
    ) -> pd.DataFrame:
        """标准化 API 返回的 DataFrame。"""
        if df is None or (hasattr(df, "empty") and df.empty):
            return pd.DataFrame()

        if df.index.names != [None]:
            df = df.reset_index()

        if rename_columns:
            pairs = {src: dst for src, dst in rename_columns.items() if src in df.columns and dst not in df.columns}
            if pairs:
                df = df.rename(columns=pairs)

        df = normalize_df(df, self.code_col)
        return df

    def structure_boolean(self, df: pd.DataFrame | None) -> pd.DataFrame:
        """Mode C: 布尔宽表 → 长表，仅保留 True 行。

        输入: index=date, columns=order_book_id, values=bool
        输出: columns=[date, secu_code]
        """
        if df is None or df.empty:
            return pd.DataFrame()

        long = df.stack().reset_index()
        long.columns = ["date", "order_book_id", "value"]
        long = normalize_df(long)
        long = long[long["value"]].drop(columns=["value"])
        return long

    def structure_index_result(self, result, idx_code: str, date_str: str) -> pd.DataFrame | None:
        """Mode F: 标准化指数成分/权重 API 返回值（单日期调用）。

        API 可能返回 list/set/Series/DataFrame，统一转为 DataFrame。
        """
        if result is None:
            return None

        if isinstance(result, (list, set)):
            df = pd.DataFrame({"order_book_id": list(result)})
            df["index_id"] = idx_code
            df["date"] = date_str
        elif isinstance(result, pd.Series):
            df = result.reset_index()
            df.columns = ["order_book_id", "weight"]
            df["index_id"] = idx_code
            df["date"] = date_str
        elif isinstance(result, pd.DataFrame):
            df = result.reset_index() if result.index.names != [None] else result
            if "date" not in df.columns:
                df["date"] = date_str
            if "index_id" not in df.columns:
                df["index_id"] = idx_code
        else:
            return None

        df = normalize_df(df)
        if "index_id" in df.columns:
            df["index_id"] = df["index_id"].apply(normalize_code)
        return df

    def structure_index_range_result(self, result, idx_code: str, month_end_dates: set | None = None) -> list[pd.DataFrame]:
        """Mode F: 标准化指数 API 年度范围调用返回值。

        index_components(start/end) → dict {date: [codes]}
        index_weights(start/end) → DataFrame (MultiIndex: date, order_book_id)
        """
        if result is None:
            return []

        parts = []
        idx_code_norm = normalize_code(idx_code)

        if isinstance(result, dict):
            for dt, codes in result.items():
                if month_end_dates:
                    dt_date = dt.date() if hasattr(dt, "date") else dt
                    if dt_date not in month_end_dates and dt not in month_end_dates:
                        continue
                if not codes:
                    continue
                d_str = dt.strftime("%Y-%m-%d") if hasattr(dt, "strftime") else str(dt)[:10]
                df = pd.DataFrame({"order_book_id": list(codes)})
                df["index_id"] = idx_code_norm
                df["date"] = d_str
                df = normalize_df(df)
                parts.append(df)

        elif isinstance(result, pd.DataFrame):
            if result.empty:
                return []
            df = result.reset_index() if result.index.names != [None] else result
            if "date" not in df.columns and "order_book_id" in (result.index.names or []):
                df = result.reset_index()
            if month_end_dates and "date" in df.columns:
                month_end_set = {d.date() if hasattr(d, "date") else d for d in month_end_dates}
                df["_dt"] = pd.to_datetime(df["date"]).dt.date
                df = df[df["_dt"].isin(month_end_set)].drop(columns=["_dt"])
            if df.empty:
                return []
            df["index_id"] = idx_code_norm
            df = normalize_df(df)
            parts.append(df)

        elif isinstance(result, pd.Series):
            df = result.reset_index()
            df.columns = ["order_book_id", "weight"]
            df["index_id"] = idx_code_norm
            df = normalize_df(df)
            parts.append(df)

        return parts
