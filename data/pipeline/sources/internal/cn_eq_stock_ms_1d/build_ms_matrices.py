"""Build 22 daily microstructure matrices from manual A-share 1min raw bars.

This is an internal derived-data pipeline for the RNN multifrequency factor
family. It reads the frozen manual raw snapshot and writes final matrices only
through raw_to_matrix.convert.
"""

from __future__ import annotations

import argparse
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.data.adapter.catalog_builder import rebuild as rebuild_catalog
from quant_core.data.adapter.raw_to_matrix import convert


ROOT = Path(__file__).resolve().parents[5]
RAW_ROOT = ROOT / ".data/raw/manual/cn_eq_stock_mktinfo_1min"
TMP_ROOT = Path(os.environ.get("AQH_RNN_MS_TMP", "/private/tmp/aqh_rnn_ms_features"))
PIPELINE_REL_PATH = "data/pipeline/sources/internal/cn_eq_stock_ms_1d/build_ms_matrices.py"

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


def _process_day(path_str: str) -> pd.DataFrame:
    path = Path(path_str)
    date = pd.Timestamp(path.stem).strftime("%Y-%m-%d")
    df = pd.read_parquet(
        path,
        columns=["ts_code", "open", "close", "high", "low", "vol", "amount"],
    )
    df = df.dropna(subset=["ts_code"])
    if df.empty:
        return pd.DataFrame()

    g = df.groupby("ts_code", sort=False)
    ret = g["close"].pct_change().replace([np.inf, -np.inf], np.nan)
    dvol = g["vol"].diff().replace([np.inf, -np.inf], np.nan)
    pos_vol = df["vol"].where(ret > 0, 0.0)
    row_no = g.cumcount()
    row_count = g["close"].transform("size")
    morning_vol = df["vol"].where(row_no < 120, 0.0)
    close_vol = df["vol"].where(row_no >= (row_count - 30), 0.0)

    vol_sum = g["vol"].transform("sum").replace(0, np.nan)
    ret_std_row = ret.groupby(df["ts_code"], sort=False).transform("std")
    extreme_mask = ret.abs() > (3.0 * ret_std_row)

    work = pd.DataFrame(
        {
            "ts_code": df["ts_code"],
            "ret": ret,
            "ret2": ret * ret,
            "ret3": ret * ret * ret,
            "ret4": ret * ret * ret * ret,
            "vol": df["vol"],
            "vol2": df["vol"] * df["vol"],
            "dvol": dvol,
            "dvol2": dvol * dvol,
            "ret_vol": ret * df["vol"],
            "ret_dvol": ret * dvol,
            "vol_for_ret": df["vol"].where(ret.notna()),
            "vol2_for_ret": (df["vol"] * df["vol"]).where(ret.notna()),
            "dvol_for_ret": dvol.where(ret.notna()),
            "dvol2_for_ret": (dvol * dvol).where(ret.notna()),
            "pos_vol": pos_vol,
            "morning_vol": morning_vol,
            "close_vol": close_vol,
            "extreme_ret": ret.where(extreme_mask, 0.0),
            "jump": extreme_mask.astype("float32"),
            "vol_share2": (df["vol"] / vol_sum) ** 2,
        }
    )

    base = g.agg(
        open_first=("open", "first"),
        close_last=("close", "last"),
        high_max=("high", "max"),
        low_min=("low", "min"),
        volume_sum=("vol", "sum"),
        volume_mean=("vol", "mean"),
        volume_std_raw=("vol", "std"),
        amount_sum=("amount", "sum"),
    )
    stats = work.groupby("ts_code", sort=False).mean(numeric_only=True)
    sums = work.groupby("ts_code", sort=False)[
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
    result["date"] = date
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
    result["sdvvol"] = _safe_div(dvol.groupby(df["ts_code"], sort=False).std(), out["volume_mean"])
    result["_open_first"] = out["open_first"]
    result["_close_last"] = out["close_last"]

    result = result.reset_index().rename(columns={"index": "ts_code"})
    numeric = [c for c in result.columns if c not in ("date", "ts_code")]
    result[numeric] = result[numeric].astype("float32")
    return result.replace([np.inf, -np.inf], np.nan)


def _year_paths(year: int) -> list[Path]:
    return sorted((RAW_ROOT / str(year)).glob("*.parquet"))


def _build_year(year: int, workers: int) -> pd.DataFrame:
    paths = _year_paths(year)
    if not paths:
        return pd.DataFrame()
    frames: list[pd.DataFrame] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_process_day, str(p)): p for p in paths}
        for i, fut in enumerate(as_completed(futures), start=1):
            frames.append(fut.result())
            if i % 20 == 0 or i == len(futures):
                print(f"  {year}: {i}/{len(futures)} days", flush=True)
    year_df = pd.concat(frames, ignore_index=True)
    year_df["date"] = pd.to_datetime(year_df["date"])
    return year_df.sort_values(["date", "ts_code"], kind="mergesort").reset_index(drop=True)


def build_year_parts(years: list[int], workers: int, force: bool) -> list[Path]:
    out_dir = TMP_ROOT / "year_parts"
    out_dir.mkdir(parents=True, exist_ok=True)
    prev_close: pd.Series | None = None
    part_paths: list[Path] = []

    for year in years:
        out_path = out_dir / f"{year}.parquet"
        if out_path.exists() and not force:
            df_tail = pd.read_parquet(out_path, columns=["date", "ts_code", "_close_last"])
            if not df_tail.empty:
                last_date = df_tail["date"].max()
                prev_close = df_tail.loc[df_tail["date"] == last_date].set_index("ts_code")["_close_last"]
            part_paths.append(out_path)
            print(f"[skip] {year} feature part exists: {out_path}", flush=True)
            continue

        print(f"[build] {year}", flush=True)
        year_df = _build_year(year, workers)
        if year_df.empty:
            continue

        shifted = year_df.groupby("ts_code", sort=False)["_close_last"].shift(1)
        if prev_close is not None and not prev_close.empty:
            first_mask = shifted.isna()
            shifted.loc[first_mask] = year_df.loc[first_mask, "ts_code"].map(prev_close)
        year_df["overnight_ret"] = (
            year_df["_open_first"] / shifted.replace(0, np.nan) - 1.0
        ).astype("float32")

        last_date = year_df["date"].max()
        prev_close = year_df.loc[year_df["date"] == last_date].set_index("ts_code")["_close_last"]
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
        "> 上游: [[raw/manual/cn_eq_stock_mktinfo_1min/README|cn_eq_stock_mktinfo_1min]]",
        "> 上游: [[raw/manual/cn_eq_stock_mktinfo_1min/README|cn_eq_stock_mktinfo_1min]] · 下游: [[matrix/CATALOG|Matrix CATALOG]]",
    )
    text = text.replace(
        "- 来源 raw: .data/raw/manual/cn_eq_stock_mktinfo_1min",
        "- 来源 raw: [[raw/manual/cn_eq_stock_mktinfo_1min/README|cn_eq_stock_mktinfo_1min]]",
    )
    md_path.write_text(text, encoding="utf-8")


def convert_features(part_paths: list[Path], force: bool) -> None:
    matrix_root = ROOT / ".data/matrix"
    for feature in FEATURES:
        matrix_name = f"manual_cn_eq_stock_ms_1d_{feature}"
        matrix_path = matrix_root / f"{matrix_name}.parquet"
        if matrix_path.exists() and not force:
            print(f"[skip] matrix exists: {matrix_name}", flush=True)
            continue
        print(f"[convert] {matrix_name}", flush=True)
        raw_df = pd.concat(
            (pd.read_parquet(p, columns=["date", "ts_code", feature]) for p in part_paths),
            ignore_index=True,
        )
        raw_df = raw_df.dropna(subset=["date", "ts_code"])
        convert(
            raw_df=raw_df,
            matrix_name=matrix_name,
            form="OTV",
            fields_spec={"date_col": "date", "symbol_col": "ts_code", "field": feature},
            md_meta={
                "matrix_source": "manual cn_eq_stock_mktinfo_1min",
                "transform_desc": f"1min daily aggregation to ms feature {feature}",
                "raw_path": ".data/raw/manual/cn_eq_stock_mktinfo_1min",
                "raw_fields": ["ts_code", "trade_time", "open", "close", "high", "low", "vol", "amount"],
                "extract_snippet": PIPELINE_REL_PATH,
                "scope": "A股全市场",
                "frequency": "1d",
                "adjusted": "不复权; 特征为日内结构, factor.py 与 day rawbar 分开标准化",
                "known_limitations": [
                    "manual frozen snapshot, no programmatic refresh",
                    "feature list is a report-informed r1 reconstruction of disclosed ms feature families",
                    "raw starts from 2010, later than the report's 2006 stated start for day/ms",
                ],
            },
            user="codex",
            version="r1",
        )
        _patch_md(matrix_root / f"{matrix_name}.md")


def parse_years(value: str) -> list[int]:
    if "-" in value:
        lo, hi = value.split("-", 1)
        return list(range(int(lo), int(hi) + 1))
    return [int(x) for x in value.split(",") if x.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build manual_cn_eq_stock_ms_1d_* matrices from manual 1min raw bars."
    )
    parser.add_argument("--years", default="2010-2026")
    parser.add_argument("--workers", type=int, default=max(1, min(4, (os.cpu_count() or 2) - 1)))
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
        part_paths = build_year_parts(years, workers=args.workers, force=args.force)
    if not args.parts_only:
        convert_features(part_paths, force=args.force)
        print(f"[catalog] {rebuild_catalog(ROOT / '.data/matrix')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
