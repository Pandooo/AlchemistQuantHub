"""FMP us_acs_info — 美股基础信息 matrix (静态快照字段)。

raw: .data/raw/fmp/us_acs_info/snapshot.parquet
非时序快照字段 (listed_date / delisted_date) 仅做机械转换。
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


class FmpUsAcsInfoStaticDelistedDateMatrix(BaseMatrix):
    """FMP provider-reported 退市日静态快照；不具备 PIT 语义。"""

    matrix_name = "fmp_us_acs_info_static_delisted_date"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_info"
    matrix_source = "fmp.us_acs_info - provider-reported delistedDate"
    transform_desc = "Static snapshot mechanical projection: delistedDate per symbol"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common-stock candidate snapshot)"
    adjusted = "不适用"
    frequency = "static"
    known_limitations = (
        "NON_PIT: delistedDate is a current FMP provider snapshot, not a historical announcement date.",
        "Missing delistedDate remains NaT; isActivelyTrading and future last-bar dates are not used to infer it.",
        "Any lead-session exit rule belongs to the consuming research driver, not this shared matrix.",
    )
    rebuild_hint = (
        ".venv/bin/python3 -m quant_core.matrix build "
        "fmp_us_acs_info_static_delisted_date"
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_info",
            ref_type="raw",
            fields=("symbol", "delistedDate"),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(
            self.dependencies[0],
            loader={"select_columns": ["symbol", "delistedDate"]},
            unique_key=("symbol",),
        )
        if raw.empty:
            raise ValueError("empty us_acs_info snapshot")
        df = raw.loc[:, ["symbol", "delistedDate"]].copy()
        df["symbol"] = df["symbol"].astype("string").str.strip().str.upper()
        if df["symbol"].isna().any() or df["symbol"].eq("").any():
            raise ValueError("us_acs_info snapshot contains empty symbol")
        if df["symbol"].duplicated().any():
            raise ValueError("us_acs_info snapshot contains duplicate symbol")

        original = df["delistedDate"]
        parsed = pd.to_datetime(original, errors="coerce", format="mixed").dt.normalize()
        invalid = original.notna() & parsed.isna()
        if invalid.any():
            sample = df.loc[invalid, ["symbol", "delistedDate"]].head(20)
            raise ValueError(
                "us_acs_info snapshot contains invalid delistedDate: "
                f"{sample.to_dict('records')}"
            )
        df["date"] = parsed
        return df.loc[:, ["symbol", "date"]].sort_values(
            "symbol", kind="mergesort"
        )
