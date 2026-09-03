#!/usr/bin/env python3
"""build_intraday_matrix.py — provisional_matrix_builder

从 ricequant 1m raw (cn_cs_quote_1m) 聚合 22 个日频 intraday 特征 matrix.
SPEC §5.1.C 定义; standard 前迁移到 data pipeline.

向量化实现: groupby + agg, 不逐组循环.

用法:
    .venv/bin/python3 factor/panyue/mamba_factorvae/exploration/build_intraday_matrix.py \
        [--years 2005-2025]
"""
from __future__ import annotations

import argparse
import gc
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from quant_core.data.adapter.form_handlers.otv_handler import OTVHandler
from quant_core.data.adapter.md_generator import (
    AlternativeRefs, Limits, MatrixMd, RawUsage, SourceInfo,
)

RAW_DIR = ROOT / ".data" / "raw" / "ricequant" / "cn_cs_quote_1m"
MATRIX_DIR = ROOT / ".data" / "matrix"

FEATURE_NAMES = [
    "ret_mean", "ret_std", "ret_skew", "ret_kurt",
    "rvol", "rskew",
    "vol_mean", "vol_std", "vol_morning_pct", "vol_close_pct",
    "sdvhhi", "sdvvol", "up_vol_ratio",
    "intraday_ret", "overnight_ret", "high_low_range",
    "body_pct", "upper_shadow", "lower_shadow",
    "extreme_ret_sum", "jump_count", "vwap_close_ratio",
]

MATRIX_PREFIX = "mamba_fvae_intraday_"


def _aggregate_chunk(df: pd.DataFrame) -> pd.DataFrame:
    """聚合一个 1m bar 分片 → (secu_code, date, 21 features). 无跨日依赖."""
    gk = ["secu_code", "date"]

    df["ret_1m"] = df.groupby(gk, sort=False)["close"].pct_change()
    df["ret_1m"] = df["ret_1m"].replace([np.inf, -np.inf], np.nan)
    df["ret2"] = df["ret_1m"] ** 2
    df["ret3"] = df["ret_1m"] ** 3
    df["abs_ret"] = df["ret_1m"].abs()
    df["_up_vol"] = np.where(df["ret_1m"] > 0, df["volume"], 0.0)

    hour = df["datetime"].dt.hour
    minute = df["datetime"].dt.minute
    hhmm = hour * 100 + minute
    df["_morning_vol"] = np.where(hhmm <= 1130, df["volume"], 0.0)
    df["_close30_vol"] = np.where(hhmm >= 1430, df["volume"], 0.0)

    agg = df.groupby(gk, sort=False).agg(
        ret_mean=("ret_1m", "mean"),
        ret_std=("ret_1m", "std"),
        ret_count=("ret_1m", "count"),
        ret2_sum=("ret2", "sum"),
        ret3_sum=("ret3", "sum"),
        vol_mean=("volume", "mean"),
        vol_std=("volume", "std"),
        vol_sum=("volume", "sum"),
        amt_sum=("total_turnover", "sum"),
        day_high=("high", "max"),
        day_low=("low", "min"),
        first_open=("open", "first"),
        last_close=("close", "last"),
        n_bars=("close", "count"),
        up_vol_total=("_up_vol", "sum"),
        morning_vol=("_morning_vol", "sum"),
        close30_vol=("_close30_vol", "sum"),
    ).reset_index()

    df = df.merge(
        agg[["secu_code", "date", "ret_mean", "ret_std"]].rename(
            columns={"ret_mean": "_grp_mean", "ret_std": "_grp_std"}
        ),
        on=gk, how="left",
    )
    df["_dev"] = df["ret_1m"] - df["_grp_mean"]
    df["_dev3"] = df["_dev"] ** 3
    df["_dev4"] = df["_dev"] ** 4

    moment_agg = df.groupby(gk, sort=False).agg(
        dev3_sum=("_dev3", "sum"),
        dev4_sum=("_dev4", "sum"),
    ).reset_index()
    agg = agg.merge(moment_agg, on=gk, how="left")

    n = agg["ret_count"]
    s = agg["ret_std"].replace(0, np.nan)
    agg["ret_skew"] = np.where(
        n > 2,
        (n / ((n - 1) * (n - 2))) * agg["dev3_sum"] / (s ** 3),
        np.nan,
    )
    agg["ret_kurt"] = np.where(
        n > 3,
        (n * (n + 1) / ((n - 1) * (n - 2) * (n - 3))) * agg["dev4_sum"] / (s ** 4)
        - 3 * (n - 1) ** 2 / ((n - 2) * (n - 3)),
        np.nan,
    )

    agg["rvol"] = np.sqrt(agg["ret2_sum"].clip(lower=0))
    agg["rskew"] = np.where(agg["rvol"] > 1e-12, agg["ret3_sum"] / (agg["rvol"] ** 1.5), np.nan)

    agg["vol_morning_pct"] = np.where(agg["vol_sum"] > 0, agg["morning_vol"] / agg["vol_sum"], np.nan)
    agg["vol_close_pct"] = np.where(agg["vol_sum"] > 0, agg["close30_vol"] / agg["vol_sum"], np.nan)
    agg["up_vol_ratio"] = np.where(agg["vol_sum"] > 0, agg["up_vol_total"] / agg["vol_sum"], np.nan)

    agg["intraday_ret"] = np.where(agg["first_open"] > 0, agg["last_close"] / agg["first_open"] - 1, np.nan)
    agg["high_low_range"] = np.where(agg["last_close"] > 0, (agg["day_high"] - agg["day_low"]) / agg["last_close"], np.nan)
    hl_safe = (agg["day_high"] - agg["day_low"]).replace(0, np.nan)
    max_oc = np.maximum(agg["first_open"], agg["last_close"])
    min_oc = np.minimum(agg["first_open"], agg["last_close"])
    agg["body_pct"] = np.abs(agg["first_open"] - agg["last_close"]) / hl_safe
    agg["upper_shadow"] = (agg["day_high"] - max_oc) / hl_safe
    agg["lower_shadow"] = (min_oc - agg["day_low"]) / hl_safe
    agg["vwap_close_ratio"] = np.where(
        (agg["vol_sum"] > 0) & (agg["last_close"] > 0),
        (agg["amt_sum"] / agg["vol_sum"]) / agg["last_close"], np.nan,
    )

    N_B = 8
    df["_rank"] = df.groupby(gk, sort=False).cumcount()
    grp_max = df.groupby(gk, sort=False)["_rank"].transform("max").clip(lower=1)
    df["_bucket"] = ((df["_rank"] * N_B) // grp_max).clip(upper=N_B - 1).astype(np.int8)

    bk = gk + ["_bucket"]
    bvol = df.groupby(bk, sort=False)["volume"].sum()
    bvol_total = bvol.groupby(level=[0, 1]).transform("sum")
    bvol_share_sq = (bvol / bvol_total.replace(0, np.nan)) ** 2
    hhi_vol = bvol_share_sq.groupby(level=[0, 1]).sum().reset_index(name="sdvhhi")
    hhi_vol.columns = ["secu_code", "date", "sdvhhi"]
    agg = agg.merge(hhi_vol, on=gk, how="left")

    bamt = df.groupby(bk, sort=False)["total_turnover"].sum()
    bamt_total = bamt.groupby(level=[0, 1]).transform("sum")
    bamt_share_sq = (bamt / bamt_total.replace(0, np.nan)) ** 2
    hhi_amt = bamt_share_sq.groupby(level=[0, 1]).sum().reset_index(name="sdvvol")
    hhi_amt.columns = ["secu_code", "date", "sdvvol"]
    agg = agg.merge(hhi_amt, on=gk, how="left")

    df["_thresh"] = df["_grp_std"] * 3
    df["_is_extreme"] = df["abs_ret"] > df["_thresh"]
    df["_extreme_abs"] = np.where(df["_is_extreme"], df["abs_ret"], 0.0)
    extreme_agg = df.groupby(gk, sort=False).agg(
        extreme_ret_sum=("_extreme_abs", "sum"),
        jump_count=("_is_extreme", "sum"),
    ).reset_index()
    agg = agg.merge(extreme_agg, on=gk, how="left")

    return agg


def _process_year_vectorized(year: int) -> pd.DataFrame:
    """全向量化处理一年 1m raw → (date, secu_code, 22 features). 按季度分片聚合."""
    path = RAW_DIR / f"{year}.parquet"
    if not path.exists():
        print(f"  [SKIP] {year}.parquet 不存在")
        return pd.DataFrame()

    t0 = time.time()
    print(f"  读取 {year}.parquet ...", end="", flush=True)
    df = pd.read_parquet(
        path, columns=["secu_code", "datetime", "open", "high", "low", "close", "volume", "total_turnover"],
    )
    print(f" {len(df):,} 行, {time.time()-t0:.1f}s", flush=True)

    df = df[df["volume"] > 0].copy()
    if df.empty:
        return pd.DataFrame()

    df["date"] = df["datetime"].dt.normalize()
    df.sort_values(["secu_code", "datetime"], inplace=True)

    print(f"  向量化聚合 ...", end="", flush=True)

    quarter = df["date"].dt.quarter
    parts = []
    for q in sorted(quarter.unique()):
        dfq = df.loc[quarter == q].copy()
        parts.append(_aggregate_chunk(dfq))
        del dfq
    del df
    gc.collect()

    agg = pd.concat(parts, ignore_index=True)
    del parts
    agg["overnight_ret"] = np.nan

    out_cols = ["secu_code", "date"] + FEATURE_NAMES
    result = agg[out_cols].copy()
    elapsed = time.time() - t0
    print(f" {len(result):,} 行, {result['secu_code'].nunique()} 只, {elapsed:.1f}s")
    return result


def _compute_overnight_from_daily(all_data: pd.DataFrame) -> pd.DataFrame:
    """用日线 open/close matrix 计算 overnight_ret = open_today / close_prev - 1."""
    open_path = MATRIX_DIR / "ricequant_cn_eq_stock_quote_1d_open.parquet"
    close_path = MATRIX_DIR / "ricequant_cn_eq_stock_quote_1d_close.parquet"

    if not open_path.exists() or not close_path.exists():
        print("  [WARN] 日线 open/close matrix 不存在, overnight_ret 保持 NaN")
        return all_data

    open_mx = pd.read_parquet(open_path)
    close_mx = pd.read_parquet(close_path)
    if isinstance(open_mx.index, pd.MultiIndex):
        open_mx.index = open_mx.index.get_level_values("biz_date")
    if isinstance(close_mx.index, pd.MultiIndex):
        close_mx.index = close_mx.index.get_level_values("biz_date")

    prev_close = close_mx.shift(1)
    overnight = (open_mx / prev_close - 1).replace([np.inf, -np.inf], np.nan)

    all_data["date"] = pd.to_datetime(all_data["date"])
    dates_needed = all_data["date"].unique()
    syms_needed = all_data["secu_code"].unique()

    overnight_sub = overnight.reindex(index=dates_needed, columns=syms_needed)
    olong = overnight_sub.stack(future_stack=True)
    olong.index.names = ["date", "secu_code"]
    olong = olong.reset_index()
    olong.columns = ["date", "secu_code", "_overnight"]

    n_before = len(all_data)
    all_data = all_data.drop(columns=["overnight_ret"], errors="ignore")
    all_data = all_data.merge(olong, on=["date", "secu_code"], how="left")
    all_data = all_data.rename(columns={"_overnight": "overnight_ret"})
    assert len(all_data) == n_before, "merge 不应改变行数"

    filled = all_data["overnight_ret"].notna().sum()
    print(f"  overnight_ret 填充: {filled}/{n_before} ({filled/n_before*100:.1f}%)")
    return all_data


def _build_and_write(all_data: pd.DataFrame) -> None:
    """将 long-form 聚合数据写入 22 个 OTV matrix."""
    handler = OTVHandler()
    today = datetime.now(UTC).date().isoformat()

    all_data = _compute_overnight_from_daily(all_data)

    for feat_name in FEATURE_NAMES:
        matrix_name = f"{MATRIX_PREFIX}{feat_name}"
        print(f"  写入 {matrix_name} ...", end="", flush=True)

        sub = all_data[["date", "secu_code", feat_name]].dropna(subset=[feat_name]).copy()
        if sub.empty:
            print(" [EMPTY] 跳过")
            continue

        spec = {
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "secu_code",
            "field": feat_name,
        }
        matrix_df = handler.fit(sub, spec)
        handler.validate(matrix_df)
        out_path = handler.write(matrix_df, matrix_name, MATRIX_DIR)
        print(f" shape={matrix_df.shape}, path={out_path}")

        md_meta = MatrixMd(
            matrix_name=matrix_name,
            source_info=SourceInfo(
                matrix_source="ricequant.cn_cs_quote_1m (1分钟行情聚合)",
                transform_desc=f"OTV dual index (ann==biz=date); 1m bars grouped by (symbol, date) -> {feat_name}",
                matrix_class="factor",
                owner_code="MAMBA_FVAE_INTRADAY",
                rebuild_hint="python factor/panyue/mamba_factorvae/exploration/build_intraday_matrix.py",
                derivation=_get_derivation(feat_name),
                initialized_at=today,
                updated_at=today,
                initialized_by="agent",
                version="v1",
                update_reason="初始化 (provisional_matrix_builder)",
            ),
            raw_usage=RawUsage(
                raw_path=".data/raw/ricequant/cn_cs_quote_1m",
                raw_fields=["secu_code", "datetime", "open", "high", "low", "close", "volume", "total_turnover"],
                extract_snippet=f"groupby(secu_code, date) -> {feat_name}; SPEC §5.1.C #{FEATURE_NAMES.index(feat_name)+1}",
            ),
            limits=Limits(
                scope="A 股全市场",
                time_range=f"{all_data['date'].min().strftime('%Y-%m-%d')} - {all_data['date'].max().strftime('%Y-%m-%d')}",
                adjusted="不复权 (1m raw 未复权)",
                frequency="1d",
                known_limitations=[
                    "provisional_matrix_builder: standard 前须迁移到 data pipeline",
                    "1m 转译段 (2010-2025) 有分钱级 bar 边界残差 (不影响日级聚合)",
                    "2005/2006/2008 少量 RQ 1m 空返回导致个别标的缺失",
                    "停牌日 volume=0 已过滤",
                ],
            ),
            alternatives=AlternativeRefs(),
        )
        md_meta.validate_complete()
        md_path = MATRIX_DIR / f"{matrix_name}.md"
        md_path.write_text(md_meta.render(), encoding="utf-8")

    try:
        from quant_core.data.matrix.sync import post_matrix_operation
        post_matrix_operation(MATRIX_DIR, layer="matrix")
        print("  post_matrix_operation 完成")
    except Exception as e:
        print(f"  [WARN] post_matrix_operation 失败: {e}")


def _get_derivation(feat_name: str) -> str:
    return {
        "ret_mean": "mean(close_1m.pct_change())",
        "ret_std": "std(close_1m.pct_change())",
        "ret_skew": "skew(close_1m.pct_change())",
        "ret_kurt": "kurt(close_1m.pct_change())",
        "rvol": "sqrt(sum(ret_1m²))",
        "rskew": "sum(ret_1m³) / rvol^1.5",
        "vol_mean": "mean(volume_1m)",
        "vol_std": "std(volume_1m)",
        "vol_morning_pct": "sum(vol 9:30-11:30) / sum(vol)",
        "vol_close_pct": "sum(vol 14:30-15:00) / sum(vol)",
        "sdvhhi": "HHI(vol_30min_buckets)",
        "sdvvol": "HHI(amt_30min_buckets)",
        "up_vol_ratio": "sum(vol where ret>0) / sum(vol)",
        "intraday_ret": "close_15:00 / open_9:30 - 1",
        "overnight_ret": "open_today / close_yesterday - 1",
        "high_low_range": "(high_max - low_min) / close",
        "body_pct": "abs(open - close) / (high - low)",
        "upper_shadow": "(high - max(open,close)) / (high - low)",
        "lower_shadow": "(min(open,close) - low) / (high - low)",
        "extreme_ret_sum": "sum(abs(ret_1m) where abs(ret_1m) > 3σ)",
        "jump_count": "count(abs(ret_1m) > 3σ)",
        "vwap_close_ratio": "sum(amount) / sum(vol) / close",
    }.get(feat_name, feat_name)


def main():
    parser = argparse.ArgumentParser(description="从 1m raw 聚合 22 个 intraday 特征 matrix")
    parser.add_argument("--years", default="2005-2025", help="年份范围 (默认 2005-2025)")
    args = parser.parse_args()

    y_start, y_end = map(int, args.years.split("-"))
    years = list(range(y_start, y_end + 1))

    print(f"=== build_intraday_matrix: {y_start}-{y_end} ({len(years)} 年) ===")
    t0 = time.time()

    all_parts = []
    for year in years:
        part = _process_year_vectorized(year)
        if not part.empty:
            all_parts.append(part)

    if not all_parts:
        print("无数据, 退出")
        sys.exit(1)

    all_data = pd.concat(all_parts, ignore_index=True)
    print(f"\n合计: {len(all_data):,} 行, {all_data['secu_code'].nunique()} 只, {all_data['date'].nunique()} 日")

    _build_and_write(all_data)

    print(f"\n=== 完成, 总耗时 {time.time()-t0:.0f}s ===")


if __name__ == "__main__":
    main()
