"""FMP us_acs_info — 美股基础信息 matrix (静态快照字段)。

raw: .data/raw/fmp/us_acs_info/snapshot.parquet
非时序快照字段 (listed_date 等) 用于 universe 过滤。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency


class FmpUsAcsInfoStaticListedDateMatrix(BaseMatrix):
    """美股 IPO 日期 (上市日), 静态快照, 用于 universe 过滤 (上市≥N日)。"""

    matrix_name = "fmp_us_acs_info_static_listed_date"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_info"
    matrix_source = "fmp.us_acs_info - ipoDate"
    transform_desc = "Static snapshot pivot: ipoDate per symbol"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "不复权"
    frequency = "static"
    known_limitations = (
        "ipoDate primarily sourced from delisted-companies endpoint; may be approximate for some symbols.",
        "delistedDate not included in this matrix; delisting handled by absence in EOD data.",
    )
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build fmp_us_acs_info_static_listed_date"
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_info",
            ref_type="raw",
            fields=("symbol", "ipoDate"),
        ),
    )

    def build(self, ctx):
        raw = pd.read_parquet(".data/raw/fmp/us_acs_info/snapshot.parquet",
                              columns=["symbol", "ipoDate"])
        if raw.empty:
            raise ValueError("empty us_acs_info snapshot")
        df = raw[["symbol", "ipoDate"]].copy()
        df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
        df["ipoDate"] = pd.to_datetime(df["ipoDate"], errors="coerce").dt.normalize()
        df = df.dropna(subset=["symbol"])
        df = df.drop_duplicates("symbol", keep="first")
        df["date"] = df["ipoDate"]
        return df[["symbol", "date"]]
