"""Build owner temp matrices for WHF SPREAD_BIAS factors.

This is a research-local builder for the F2 replication project. It reconstructs
legacy SPREAD_BIAS over smoke anchor dates using RQ stock prices, Gild CITICS
2019 level-3 industry membership, and Wind CITICS level-3 industry index closes.
The output is written as sanctioned temp matrices through MatrixBuilder; factor.py
only consumes the resulting daily temp matrix snapshots.
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.data.matrix import MatrixAdapter, MatrixBuilder


PROJECT_ROOT = Path(__file__).resolve().parents[5]
PROJECT = PROJECT_ROOT / "factor/research/panyue/legacy_whf_factors_daily"
TRANS_ROOT = Path.home() / "Downloads/trans"
GILD_INDUSTRY_RAW = PROJECT_ROOT / ".data/raw/gild/cn_eq_stock_industry/classification.parquet"
WIND_INDEX_BASIC_RAW = PROJECT_ROOT / ".data/raw/wind/cn_eq_index_basicinfo/all.parquet"

RQ_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
RQ_PREV_CLOSE = "ricequant_cn_eq_stock_quote_1d_prev_close"
WIND_CITICS_INDEX_CLOSE = "wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_close"

PASS_FACTOR_SPECS: dict[str, tuple[int, str]] = {
    "SPREAD_BIAS_5_SLHTZB": (5, "temp_gild_wind_cn_eq_stock_spread_bias_1d_5"),
    "SPREAD_BIAS_20_SLHTZB": (20, "temp_gild_wind_cn_eq_stock_spread_bias_1d_20"),
    "SPREAD_BIAS_60_SLHTZB": (60, "temp_gild_wind_cn_eq_stock_spread_bias_1d_60"),
    "SPREAD_BIAS_120_SLHTZB": (120, "temp_gild_wind_cn_eq_stock_spread_bias_1d_120"),
    "SPREAD_BIAS_180_SLHTZB": (180, "temp_gild_wind_cn_eq_stock_spread_bias_1d_180"),
    "SPREAD_BIAS_250_SLHTZB": (250, "temp_gild_wind_cn_eq_stock_spread_bias_1d_250"),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build WHF SPREAD_BIAS temp matrices.")
    parser.add_argument(
        "--dates",
        nargs="*",
        default=None,
        help="Target dates YYYYMMDD. Default: union of PASS_FACTOR_SPECS smoke dates.",
    )
    parser.add_argument("--factor", nargs="*", default=None, help="Optional factor_code subset.")
    return parser.parse_args()


def _compact_to_iso(compact: str) -> str:
    return f"{compact[:4]}-{compact[4:6]}-{compact[6:]}"


def _date_index_to_iso(index: pd.Index) -> pd.Index:
    dates = pd.to_datetime(index, errors="coerce")
    return pd.Index([ts.strftime("%Y-%m-%d") for ts in dates], name="date")


def _target_dates(factors: list[str]) -> list[str]:
    dates: set[str] = set()
    for factor in factors:
        scope_dir = TRANS_ROOT / factor / "n_raw"
        if scope_dir.is_dir():
            dates.update(path.stem for path in scope_dir.glob("*.csv"))
    return sorted(dates)


def _rq_to_legacy_symbol(symbol: object) -> str:
    text = str(symbol)
    if text.endswith(".XSHE"):
        return text[:6] + ".SZ"
    if text.endswith(".XSHG"):
        return text[:6] + ".SH"
    if text.endswith(".XBEI"):
        return text[:6] + ".BJ"
    return text


def _gild_to_legacy_symbol(secucode: object, exchange: object) -> str:
    code = str(secucode).zfill(6)
    exch = str(exchange).upper()
    if exch in {"SZ", "SH", "BJ"}:
        return f"{code}.{exch}"
    return code


def _to_float_frame(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.apply(pd.to_numeric, errors="coerce")
    return out.astype(float, copy=False)


def _last_n_dates(all_dates: list[str], current: str, n: int) -> list[str]:
    dates = [date for date in all_dates if date <= current]
    if len(dates) < n:
        raise ValueError(f"{current} 前可用 RQ 交易日不足 {n} 个")
    return dates[-n:]


def _normalize_industry_name(value: object) -> str:
    text = str(value or "").strip()
    text = re.sub(r"[（(]\s*中信\s*[）)]", "", text)
    text = re.sub(r"[（(]\s*退市\s*[）)]", "", text)
    text = re.sub(r"\s+", "", text)
    return text


def _load_rq_panel(adapter: MatrixAdapter, matrix_name: str) -> pd.DataFrame:
    frame = adapter.get_matrix(matrix_name, warn_stale=False).copy()
    frame.index = _date_index_to_iso(frame.index)
    frame.columns = pd.Index([_rq_to_legacy_symbol(col) for col in frame.columns], name="symbol")
    frame = frame.loc[:, ~frame.columns.duplicated(keep="last")]
    return frame.sort_index().sort_index(axis=1)


def _load_index_close(adapter: MatrixAdapter) -> pd.DataFrame:
    frame = adapter.get_matrix(WIND_CITICS_INDEX_CLOSE, warn_stale=False).copy()
    frame.index = _date_index_to_iso(frame.index)
    frame.columns = pd.Index([str(col) for col in frame.columns], name="wind_code")
    frame = frame.loc[:, ~frame.columns.duplicated(keep="last")]
    return frame.sort_index().sort_index(axis=1)


def _load_code_to_wind_index() -> tuple[dict[str, str], int]:
    industry = pd.read_parquet(
        GILD_INDUSTRY_RAW,
        columns=[
            "secucode",
            "exchange",
            "infopubldate",
            "standard",
            "ifperformed",
            "thirdindustrycode",
            "thirdindustryname",
        ],
    )
    industry = industry[
        industry["standard"].eq(37)
        & industry["thirdindustrycode"].notna()
        & industry["thirdindustryname"].notna()
    ].copy()
    active = industry[industry["ifperformed"].eq(1)].copy()
    active = active.sort_values(["thirdindustrycode", "infopubldate"])
    current_name_by_code = (
        active.drop_duplicates("thirdindustrycode", keep="last")
        .set_index("thirdindustrycode")["thirdindustryname"]
        .map(_normalize_industry_name)
        .to_dict()
    )

    basic = pd.read_parquet(
        WIND_INDEX_BASIC_RAW,
        columns=[
            "wind_code",
            "s_info_name",
            "s_info_publisher",
            "s_info_indexstyle",
            "s_info_listdate",
            "expire_date",
        ],
    )
    basic = basic[
        basic["s_info_publisher"].astype(str).str.contains("中信证券", na=False)
        & basic["s_info_indexstyle"].astype(str).str.contains("三级行业指数", na=False)
        & basic["s_info_name"].notna()
        & basic["wind_code"].notna()
    ].copy()
    basic["norm_name"] = basic["s_info_name"].map(_normalize_industry_name)
    basic["is_expired"] = basic["expire_date"].notna()
    basic["listdate_rank"] = pd.to_numeric(basic["s_info_listdate"], errors="coerce").fillna(0)
    # WHF legacy index_list/AIndexDescription was maintained before/around the
    # CITICS 2019 remap. For duplicated normalized level-3 names, preferring the
    # old/expired Wind index code matches long-window legacy smoke anchors.
    basic = basic.sort_values(
        ["norm_name", "is_expired", "listdate_rank"],
        ascending=[True, False, True],
    )
    name_to_wind = basic.drop_duplicates("norm_name", keep="first").set_index("norm_name")["wind_code"].to_dict()

    code_to_wind: dict[str, str] = {}
    for code, name in current_name_by_code.items():
        wind_code = name_to_wind.get(name)
        if wind_code:
            code_to_wind[str(code)] = str(wind_code)
    return code_to_wind, len(current_name_by_code)


@dataclass
class IndustryState:
    history: pd.DataFrame
    code_to_wind: dict[str, str]
    mapped_codes: int
    total_codes: int

    @classmethod
    def load(cls) -> "IndustryState":
        code_to_wind, total_codes = _load_code_to_wind_index()
        history = pd.read_parquet(
            GILD_INDUSTRY_RAW,
            columns=[
                "secucode",
                "exchange",
                "infopubldate",
                "standard",
                "canceldate",
                "thirdindustrycode",
            ],
        )
        history = history[
            history["standard"].eq(37)
            & history["thirdindustrycode"].notna()
            & history["infopubldate"].notna()
        ].copy()
        history["symbol"] = [
            _gild_to_legacy_symbol(code, exch)
            for code, exch in zip(history["secucode"], history["exchange"])
        ]
        history["infopubldate"] = pd.to_datetime(history["infopubldate"])
        history["canceldate"] = pd.to_datetime(history["canceldate"])
        history["thirdindustrycode"] = history["thirdindustrycode"].astype(str)
        history = history.sort_values(["symbol", "infopubldate"])
        return cls(
            history=history,
            code_to_wind=code_to_wind,
            mapped_codes=len(code_to_wind),
            total_codes=total_codes,
        )

    def wind_code_at(self, date: str, symbols: list[str]) -> pd.Series:
        current_ts = pd.Timestamp(date)
        active = self.history[
            (self.history["infopubldate"] <= current_ts)
            & (self.history["canceldate"].isna() | (self.history["canceldate"] > current_ts))
        ]
        active = active.drop_duplicates("symbol", keep="last")
        mapping = active.set_index("symbol")["thirdindustrycode"].map(self.code_to_wind)
        return mapping.reindex(symbols).dropna()


class SpreadBiasBuilder:
    def __init__(self) -> None:
        adapter = MatrixAdapter()
        self.close = _load_rq_panel(adapter, RQ_CLOSE)
        self.prev_close = _load_rq_panel(adapter, RQ_PREV_CLOSE)
        common_cols = self.close.columns.intersection(self.prev_close.columns)
        self.close = self.close.loc[:, common_cols]
        self.prev_close = self.prev_close.loc[:, common_cols]
        self.index_close = _load_index_close(adapter)
        self.industry = IndustryState.load()
        self.trading_dates = list(self.close.index)

    def build_frame(self, dates: list[str], window: int) -> pd.DataFrame:
        rows: dict[str, pd.Series] = {}
        for compact in dates:
            iso_date = _compact_to_iso(compact)
            rows[iso_date] = self.score_date(iso_date, window)
        matrix = pd.DataFrame.from_dict(rows, orient="index")
        matrix.index = pd.Index(matrix.index, name="date")
        matrix.columns = pd.Index(matrix.columns.astype(str), name="symbol")
        return matrix.sort_index().sort_index(axis=1)

    def score_date(self, date: str, window: int) -> pd.Series:
        dates = _last_n_dates(self.trading_dates, date, window)
        close = _to_float_frame(self.close.loc[dates])
        prev_close = _to_float_frame(self.prev_close.loc[dates])
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = close / prev_close
            adj_factor = ratio.iloc[::-1].cumprod().iloc[::-1]
            adj_close = close.iloc[-1] / adj_factor
        adjusted_body = adj_close.iloc[1:].copy()
        adjusted_body.index = pd.Index(dates[:-1], name="date")
        stock_prices = pd.concat([adjusted_body, close.iloc[[-1]]], axis=0)
        stock_prices = stock_prices.loc[dates]
        stock_prices = stock_prices.where(stock_prices > 0.0)

        industry_codes = self.industry.wind_code_at(date, list(stock_prices.columns))
        if industry_codes.empty:
            return pd.Series(dtype=float)
        wind_codes = sorted(set(industry_codes.values))
        index_prices = _to_float_frame(self.index_close.reindex(index=dates, columns=wind_codes))
        index_prices = index_prices.where(index_prices > 0.0)

        values: list[pd.Series] = []
        for wind_code, symbols in industry_codes.groupby(industry_codes).groups.items():
            symbols = [symbol for symbol in symbols if symbol in stock_prices.columns]
            if wind_code not in index_prices or not symbols:
                continue
            index_series = index_prices[str(wind_code)]
            spread = np.log(stock_prices.loc[:, symbols]).sub(np.log(index_series), axis=0)
            std = spread.std(axis=0, ddof=0).replace(0.0, np.nan)
            score = (spread.iloc[-1] - spread.mean(axis=0)) / std
            values.append(score)
        if not values:
            return pd.Series(dtype=float)
        out = pd.concat(values).sort_index()
        return out[np.isfinite(out)]


def write_temp_matrix(
    matrix_name: str,
    matrix_df: pd.DataFrame,
    *,
    factor_code: str,
    dates: list[str],
    mapped_codes: int,
    total_codes: int,
) -> None:
    builder = MatrixBuilder(PROJECT_ROOT / ".data/matrix")
    builder.build_temp_frame(
        matrix_df=matrix_df,
        matrix_name=matrix_name,
        md_meta={
            "matrix_source": (
                "gild.cn_eq_stock_industry + wind.cn_eq_index_basicinfo + "
                "wind.cn_eq_index_wind_industries_mktinfo_1d + ricequant.cn_cs_quote_1d"
            ),
            "transform_desc": f"WHF SPREAD_BIAS research temp matrix for {factor_code}",
            "derivation": (
                "Replicates tmp/to_whf technical.py SPREAD_BIAS using RQ raw close/prev_close "
                "adjustment, Gild Standard=37 CITICS 2019 level-3 industry state, and Wind "
                "CITICS level-3 industry index close. Duplicated normalized Wind level-3 "
                "index names prefer legacy old/expired index codes to match WHF index_list "
                "around the CITICS 2019 remap."
            ),
            "raw_path": ".data/raw/gild/cn_eq_stock_industry",
            "raw_fields": [
                "gild: secucode, exchange, infopubldate, canceldate, standard, thirdindustrycode, thirdindustryname",
                "wind basicinfo: wind_code, s_info_name, s_info_publisher, s_info_indexstyle, s_info_listdate, expire_date",
            ],
            "extract_snippet": (
                "For each T, take the last N RQ trading days, rebuild legacy adjusted stock close "
                "from close/prev_close, map each stock to active CITICS level-3 Wind index, then "
                "return (last(log(stock)-log(index))-mean)/std(ddof=0)."
            ),
            "scope": "A 股全市场",
            "frequency": "1d",
            "known_limitations": [
                "Gild Standard=37 uses infopubldate as both effective date and visible date because local RQ CITICS 2019 historical raw is not landed.",
                f"Wind CITICS level-3 index mapping coverage at build time: {mapped_codes}/{total_codes} current Gild thirdindustrycode values.",
                "Duplicated normalized Wind level-3 names prefer old/expired index codes; this approximates WHF legacy index_list/AIndexDescription before current Wind marks old indices as 退市.",
                "temp matrix is research-owned; standard入库前需迁移为稳定 owner pipeline 或改为直接可审计数据依赖。",
                f"currently built dates: {', '.join(dates)}",
            ],
            "research_project": "factor/research/panyue/legacy_whf_factors_daily",
        },
        owner_code="LEGACY_WHF_FACTORS_DAILY",
        rebuild_hint=(
            ".venv/bin/python3 factor/research/panyue/legacy_whf_factors_daily/"
            "exploration/build_spread_bias_temp_matrices.py"
        ),
        upstream_matrices=[RQ_CLOSE, RQ_PREV_CLOSE, WIND_CITICS_INDEX_CLOSE],
        user="agent",
        version="v1",
    )


def main() -> int:
    args = parse_args()
    factors = sorted(args.factor or PASS_FACTOR_SPECS)
    unknown = sorted(set(factors) - set(PASS_FACTOR_SPECS))
    if unknown:
        raise ValueError(f"unsupported factors: {unknown}")
    dates = sorted(args.dates or _target_dates(factors))
    if not dates:
        raise ValueError("no target dates")

    calc = SpreadBiasBuilder()
    print(
        f"CITICS level-3 Wind index mapping: "
        f"{calc.industry.mapped_codes}/{calc.industry.total_codes}",
        flush=True,
    )
    for factor_code in factors:
        window, matrix_name = PASS_FACTOR_SPECS[factor_code]
        print(f"build {factor_code} -> {matrix_name} dates={len(dates)}", flush=True)
        matrix_df = calc.build_frame(dates, window)
        write_temp_matrix(
            matrix_name,
            matrix_df,
            factor_code=factor_code,
            dates=dates,
            mapped_codes=calc.industry.mapped_codes,
            total_codes=calc.industry.total_codes,
        )
        print(f"  shape={matrix_df.shape}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
