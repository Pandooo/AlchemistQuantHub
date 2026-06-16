"""Build 22 daily microstructure matrices from RiceQuant A-share 1min bars.

This is an internal derived-data pipeline for the RNN multifrequency factor
family. It reads the RiceQuant cn_cs_quote_1m raw dataset and writes final
matrices only through MatrixBuilder.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from quant_core.data.matrix import MatrixBuilder, rebuild_catalog


ROOT = Path(__file__).resolve().parents[5]
RAW_DATASET = "cn_cs_quote_1m"
RAW_ROOT = ROOT / ".data/raw/ricequant" / RAW_DATASET
TMP_ROOT = Path(os.environ.get("AQH_RNN_MS_TMP", "/private/tmp/aqh_rq_ms_features"))
PIPELINE_REL_PATH = "data/pipeline/sources/internal/cn_eq_stock_ms_1d/build_ms_matrices.py"
MATRIX_PREFIX = "manual_cn_eq_stock_ms_1d"
RAW_COLUMNS = [
    "secu_code",
    "datetime",
    "open",
    "close",
    "high",
    "low",
    "volume",
    "total_turnover",
]

FEATURES = (
    "ret_mean",
    "ret_std",
    "ret_skew",
    "ret_kurt",
    "intraday_ret",
    "overnight_ret",
    "high_low_range",
    "upper_shadow",
    "lower_shadow",
    "body_pct",
    "volume_mean",
    "volume_std",
    "volume_morning_pct",
    "volume_close_pct",
    "vwap_close_ratio",
    "corr_ret_vol",
    "corr_ret_dvol",
    "up_vol_ratio",
    "extreme_ret_sum",
    "jump_count",
    "sdvhhi",
    "sdvvol",
)


def _safe_div(num: pd.Series, den: pd.Series) -> pd.Series:
    den = den.replace(0, np.nan)
    out = num / den
    return out.replace([np.inf, -np.inf], np.nan)


def _corr_from_means(
    ex: pd.Series,
    ey: pd.Series,
    exy: pd.Series,
    ex2: pd.Series,
    ey2: pd.Series,
) -> pd.Series:
    vx = (ex2 - ex * ex).clip(lower=0)
    vy = (ey2 - ey * ey).clip(lower=0)
    cov = exy - ex * ey
    return cov / np.sqrt(vx * vy).replace(0, np.nan)


def _process_intraday_frame(df: pd.DataFrame) -> pd.DataFrame:
    df = df.dropna(subset=["secu_code", "datetime"])
    if df.empty:
        return pd.DataFrame()

    df = df.sort_values(["secu_code", "datetime"], kind="mergesort").reset_index(drop=True)
    df["date"] = pd.to_datetime(df["datetime"]).dt.strftime("%Y-%m-%d")

    group_keys = ["secu_code", "date"]
    g = df.groupby(group_keys, sort=False)
    ret = g["close"].pct_change().replace([np.inf, -np.inf], np.nan)
    dvol = g["volume"].diff().replace([np.inf, -np.inf], np.nan)
    pos_vol = df["volume"].where(ret > 0, 0.0)
    row_no = g.cumcount()
    row_count = g["close"].transform("size")
    morning_vol = df["volume"].where(row_no < 120, 0.0)
    close_vol = df["volume"].where(row_no >= (row_count - 30), 0.0)

    vol_sum = g["volume"].transform("sum").replace(0, np.nan)
    ret_std_row = ret.groupby([df["secu_code"], df["date"]], sort=False).transform("std")
    extreme_mask = ret.abs() > (3.0 * ret_std_row)

    work = pd.DataFrame(
        {
            "secu_code": df["secu_code"],
            "date": df["date"],
            "ret": ret,
            "ret2": ret * ret,
            "ret3": ret * ret * ret,
            "ret4": ret * ret * ret * ret,
            "volume": df["volume"],
            "vol2": df["volume"] * df["volume"],
            "dvol": dvol,
            "dvol2": dvol * dvol,
            "ret_vol": ret * df["volume"],
            "ret_dvol": ret * dvol,
            "vol_for_ret": df["volume"].where(ret.notna()),
            "vol2_for_ret": (df["volume"] * df["volume"]).where(ret.notna()),
            "dvol_for_ret": dvol.where(ret.notna()),
            "dvol2_for_ret": (dvol * dvol).where(ret.notna()),
            "pos_vol": pos_vol,
            "morning_vol": morning_vol,
            "close_vol": close_vol,
            "extreme_ret": ret.where(extreme_mask, 0.0),
            "jump": extreme_mask.astype("float32"),
            "vol_share2": (df["volume"] / vol_sum) ** 2,
        }
    )

    base = g.agg(
        open_first=("open", "first"),
        close_last=("close", "last"),
        high_max=("high", "max"),
        low_min=("low", "min"),
        volume_sum=("volume", "sum"),
        volume_mean=("volume", "mean"),
        volume_std_raw=("volume", "std"),
        amount_sum=("total_turnover", "sum"),
    )
    stats = work.groupby(group_keys, sort=False).mean(numeric_only=True)
    sums = work.groupby(group_keys, sort=False)[
        ["pos_vol", "morning_vol", "close_vol", "extreme_ret", "jump", "vol_share2"]
    ].sum()
    out = base.join(stats, how="left").join(sums, rsuffix="_sum", how="left")

    mu = out["ret"]
    m2 = (out["ret2"] - mu * mu).clip(lower=0)
    m3 = out["ret3"] - 3 * mu * out["ret2"] + 2 * mu * mu * mu
    m4 = out["ret4"] - 4 * mu * out["ret3"] + 6 * mu * mu * out["ret2"] - 3 * mu**4
    ret_std = np.sqrt(m2)

    price_open = out["open_first"].replace(0, np.nan)
    price_range = (out["high_max"] - out["low_min"]).replace(0, np.nan)
    max_oc = pd.concat([out["open_first"], out["close_last"]], axis=1).max(axis=1)
    min_oc = pd.concat([out["open_first"], out["close_last"]], axis=1).min(axis=1)
    vwap = _safe_div(out["amount_sum"], out["volume_sum"])

    result = pd.DataFrame(index=out.index)
    result["ret_mean"] = mu
    result["ret_std"] = ret_std
    result["ret_skew"] = m3 / (m2 ** 1.5).replace(0, np.nan)
    result["ret_kurt"] = m4 / (m2 * m2).replace(0, np.nan) - 3.0
    result["intraday_ret"] = _safe_div(out["close_last"], out["open_first"]) - 1.0
    result["high_low_range"] = _safe_div(out["high_max"] - out["low_min"], price_open)
    result["upper_shadow"] = _safe_div(out["high_max"] - max_oc, price_open)
    result["lower_shadow"] = _safe_div(min_oc - out["low_min"], price_open)
    result["body_pct"] = _safe_div((out["close_last"] - out["open_first"]).abs(), price_range)
    result["volume_mean"] = out["volume_mean"]
    result["volume_std"] = _safe_div(out["volume_std_raw"], out["volume_mean"])
    result["volume_morning_pct"] = _safe_div(out["morning_vol_sum"], out["volume_sum"])
    result["volume_close_pct"] = _safe_div(out["close_vol_sum"], out["volume_sum"])
    result["vwap_close_ratio"] = _safe_div(vwap, out["close_last"]) - 1.0
    result["corr_ret_vol"] = _corr_from_means(
        out["ret"], out["vol_for_ret"], out["ret_vol"], out["ret2"], out["vol2_for_ret"]
    )
    result["corr_ret_dvol"] = _corr_from_means(
        out["ret"], out["dvol_for_ret"], out["ret_dvol"], out["ret2"], out["dvol2_for_ret"]
    )
    result["up_vol_ratio"] = _safe_div(out["pos_vol_sum"], out["volume_sum"])
    result["extreme_ret_sum"] = out["extreme_ret_sum"]
    result["jump_count"] = out["jump_sum"]
    result["sdvhhi"] = out["vol_share2_sum"]
    result["sdvvol"] = _safe_div(dvol.groupby([df["secu_code"], df["date"]], sort=False).std(), out["volume_mean"])
    result["_open_first"] = out["open_first"]
    result["_close_last"] = out["close_last"]

    result = result.reset_index()
    numeric = [c for c in result.columns if c not in ("date", "secu_code")]
    result[numeric] = result[numeric].astype("float32")
    return result.replace([np.inf, -np.inf], np.nan)


def _year_path(year: int) -> Path:
    return RAW_ROOT / f"{year}.parquet"


def _split_complete_symbols(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    if df.empty:
        return df, df
    last_code = df["secu_code"].iloc[-1]
    tail_mask = df["secu_code"].eq(last_code)
    return df.loc[~tail_mask].copy(), df.loc[tail_mask].copy()


def _build_year(year: int, batch_size: int) -> pd.DataFrame:
    path = _year_path(year)
    if not path.exists():
        return pd.DataFrame()

    frames: list[pd.DataFrame] = []
    carry = pd.DataFrame()
    pf = pq.ParquetFile(path)

    for i, batch in enumerate(pf.iter_batches(columns=RAW_COLUMNS, batch_size=batch_size), start=1):
        df = batch.to_pandas()
        if not carry.empty:
            df = pd.concat([carry, df], ignore_index=True)
        df = df.dropna(subset=["secu_code", "datetime"])
        if df.empty:
            carry = df
            continue
        df = df.sort_values(["secu_code", "datetime"], kind="mergesort").reset_index(drop=True)
        complete, carry = _split_complete_symbols(df)
        if not complete.empty:
            frames.append(_process_intraday_frame(complete))
        if i % 20 == 0:
            print(f"  {year}: {i} batches", flush=True)

    if not carry.empty:
        frames.append(_process_intraday_frame(carry))

    if not frames:
        return pd.DataFrame()

    year_df = pd.concat(frames, ignore_index=True)
    year_df["date"] = pd.to_datetime(year_df["date"])
    return year_df.sort_values(["date", "secu_code"], kind="mergesort").reset_index(drop=True)


def build_year_parts(years: list[int], batch_size: int, force: bool) -> list[Path]:
    out_dir = TMP_ROOT / "year_parts"
    out_dir.mkdir(parents=True, exist_ok=True)
    prev_close: pd.Series | None = None
    part_paths: list[Path] = []

    for year in years:
        out_path = out_dir / f"{year}.parquet"
        if out_path.exists() and not force:
            df_tail = pd.read_parquet(out_path, columns=["date", "secu_code", "_close_last"])
            if not df_tail.empty:
                last_date = df_tail["date"].max()
                prev_close = df_tail.loc[df_tail["date"] == last_date].set_index("secu_code")["_close_last"]
            part_paths.append(out_path)
            print(f"[skip] {year} feature part exists: {out_path}", flush=True)
            continue

        print(f"[build] {year}", flush=True)
        year_df = _build_year(year, batch_size)
        if year_df.empty:
            continue

        shifted = year_df.groupby("secu_code", sort=False)["_close_last"].shift(1)
        if prev_close is not None and not prev_close.empty:
            first_mask = shifted.isna()
            shifted.loc[first_mask] = year_df.loc[first_mask, "secu_code"].map(prev_close)
        year_df["overnight_ret"] = (
            year_df["_open_first"] / shifted.replace(0, np.nan) - 1.0
        ).astype("float32")

        last_date = year_df["date"].max()
        prev_close = year_df.loc[year_df["date"] == last_date].set_index("secu_code")["_close_last"]
        year_df["date"] = year_df["date"].dt.strftime("%Y-%m-%d")
        year_df.to_parquet(out_path, index=False)
        part_paths.append(out_path)
        print(f"[write] {out_path} rows={len(year_df):,}", flush=True)
    return part_paths


def _patch_md(md_path: Path) -> None:
    if not md_path.exists():
        return
    text = md_path.read_text(encoding="utf-8")
    text = text.replace(
        "> 上游: [[raw/ricequant/cn_cs_quote_1m/README|cn_cs_quote_1m]]",
        "> 上游: [[raw/ricequant/cn_cs_quote_1m/README|cn_cs_quote_1m]] · 下游: [[matrix/CATALOG|Matrix CATALOG]]",
    )
    text = text.replace(
        "- 来源 raw: .data/raw/ricequant/cn_cs_quote_1m",
        "- 来源 raw: [[raw/ricequant/cn_cs_quote_1m/README|cn_cs_quote_1m]]",
    )
    md_path.write_text(text, encoding="utf-8")


def convert_features(part_paths: list[Path], force: bool) -> None:
    matrix_root = ROOT / ".data/matrix"
    builder = MatrixBuilder(matrix_root)
    for feature in FEATURES:
        matrix_name = f"{MATRIX_PREFIX}_{feature}"
        matrix_path = Path(builder.route(matrix_name)["parquet_path"])
        if matrix_path.exists() and not force:
            print(f"[skip] matrix exists: {matrix_name}", flush=True)
            continue
        print(f"[convert] {matrix_name}", flush=True)
        raw_df = pd.concat(
            (pd.read_parquet(p, columns=["date", "secu_code", feature]) for p in part_paths),
            ignore_index=True,
        )
        raw_df = raw_df.dropna(subset=["date", "secu_code"])
        builder.build_from_raw(
            raw_df=raw_df,
            matrix_name=matrix_name,
            form="OTV",
            fields_spec={"date_col": "date", "symbol_col": "secu_code", "field": feature},
            md_meta={
                "matrix_source": "ricequant cn_cs_quote_1m",
                "transform_desc": f"1min daily aggregation to ms feature {feature}",
                "raw_path": ".data/raw/ricequant/cn_cs_quote_1m",
                "raw_fields": [
                    "secu_code",
                    "datetime",
                    "open",
                    "close",
                    "high",
                    "low",
                    "volume",
                    "total_turnover",
                ],
                "extract_snippet": PIPELINE_REL_PATH,
                "scope": "A股全市场",
                "frequency": "1d",
                "adjusted": "不复权; 特征为日内结构, factor.py 与 day rawbar 分开标准化",
                "known_limitations": [
                    "matrix name keeps the legacy manual prefix for downstream Dependency compatibility",
                    "cn_cs_quote_1m is mixed true RiceQuant and translated historical minute bars; read raw README before use",
                    "feature list is a report-informed r1 reconstruction of disclosed ms feature families",
                ],
            },
            user="codex",
            version="r1",
        )
        _patch_md(Path(builder.route(matrix_name)["md_path"]))


def parse_years(value: str) -> list[int]:
    if "-" in value:
        lo, hi = value.split("-", 1)
        return list(range(int(lo), int(hi) + 1))
    return [int(x) for x in value.split(",") if x.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build legacy manual_cn_eq_stock_ms_1d_* matrices from RiceQuant 1min raw bars."
    )
    parser.add_argument("--years", default="2005-2026")
    parser.add_argument("--batch-size", type=int, default=2_000_000)
    parser.add_argument("--workers", type=int, default=None, help="Deprecated; kept for old CLI compatibility.")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--parts-only", action="store_true")
    parser.add_argument("--convert-only", action="store_true")
    args = parser.parse_args()

    years = parse_years(args.years)
    if args.convert_only:
        part_paths = [TMP_ROOT / "year_parts" / f"{y}.parquet" for y in years]
        missing = [p for p in part_paths if not p.exists()]
        if missing:
            raise FileNotFoundError(f"missing feature parts: {missing[:5]}")
    else:
        part_paths = build_year_parts(years, batch_size=args.batch_size, force=args.force)
    if not args.parts_only:
        convert_features(part_paths, force=args.force)
        print(f"[catalog] {rebuild_catalog(ROOT / '.data/matrix')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
