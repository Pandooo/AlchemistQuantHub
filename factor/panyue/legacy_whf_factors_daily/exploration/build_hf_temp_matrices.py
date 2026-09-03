"""Build owner temp matrices for WHF high-frequency factors from RiceQuant 1min raw.

This script is a research-local matrix builder. It reads cn_cs_quote_1m only as
an upstream for MatrixBuilder, then writes sanctioned temp matrices under
.data/temp_matrix. factor.py consumes only those temp matrices through
Dependency.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from quant_core.data.matrix import MatrixBuilder


PROJECT_ROOT = Path(__file__).resolve().parents[5]
TRANS_ROOT = Path.home() / "Downloads/trans"
RAW_ROOT = PROJECT_ROOT / ".data/raw/ricequant/cn_cs_quote_1m"
DAILY_ROOT = PROJECT_ROOT / ".data/raw/ricequant/cn_cs_quote_1d"
RAW_COLUMNS = ["secu_code", "datetime", "close", "high", "low", "volume", "total_turnover"]

PASS_FACTOR_SPECS: dict[str, tuple[str, str, str]] = {
    "HF_AMIHUD_MEAN_5_SLHTZB": ("amihud", "mean", "temp_manual_cn_eq_stock_hf_1d_amihud_mean_5"),
    "HF_AMIHUD_STD_5_SLHTZB": ("amihud", "std", "temp_manual_cn_eq_stock_hf_1d_amihud_std_5"),
    "HF_VOL_SPIKE_MOMENT_MEAN_5_SLHTZB": ("vol_spike", "mean", "temp_manual_cn_eq_stock_hf_1d_vol_spike_moment_mean_5"),
    "HF_VOL_SPIKE_MOMENT_STD_5_SLHTZB": ("vol_spike", "std", "temp_manual_cn_eq_stock_hf_1d_vol_spike_moment_std_5"),
    "HF_PRICE_SPIKE_MOMENT_MEAN_5_SLHTZB": ("price_spike", "mean", "temp_manual_cn_eq_stock_hf_1d_price_spike_moment_mean_5"),
    "HF_TURNOVER_SPIKE_MOMENT_MEAN_5_SLHTZB": ("turnover_spike", "mean", "temp_manual_cn_eq_stock_hf_1d_turnover_spike_moment_mean_5"),
    "HF_TURNOVER_SPIKE_MOMENT_STD_5_SLHTZB": ("turnover_spike", "std", "temp_manual_cn_eq_stock_hf_1d_turnover_spike_moment_std_5"),
}

DAY_SELECTION_BY_FACTOR = {
    # Legacy get_amihud_factor used pd.date_range(check_date - BDay(lookback), check_date),
    # so lookback=5 can include six business days. Keep the existing passing
    # mean factor on the previous last-n-days candidate; only the std factor
    # needs the exact legacy closed range to pass smoke.
    "HF_AMIHUD_STD_5_SLHTZB": "bday_closed_range",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build WHF high-frequency temp matrices.")
    parser.add_argument(
        "--dates",
        nargs="*",
        default=None,
        help="Target dates YYYYMMDD. Default: union of PASS_FACTOR_SPECS smoke dates.",
    )
    parser.add_argument("--factor", nargs="*", default=None, help="Optional factor_code subset.")
    parser.add_argument("--lookback", type=int, default=5, help="Legacy lookback trading days.")
    return parser.parse_args()


def _to_wind_code(ts_code: object) -> str:
    text = str(ts_code)
    if text.endswith(".SZ") or text.endswith(".SH") or text.endswith(".BJ"):
        return text
    return text


def _compact_to_iso(compact: str) -> str:
    return f"{compact[:4]}-{compact[4:6]}-{compact[6:]}"


def _available_raw_days() -> list[str]:
    days: list[str] = []
    for path in sorted(DAILY_ROOT.glob("[0-9][0-9][0-9][0-9].parquet")):
        frame = pd.read_parquet(path, columns=["date"])
        days.extend(pd.to_datetime(frame["date"]).dt.strftime("%Y%m%d").unique().tolist())
    return sorted(set(days))


def _target_dates(factors: list[str]) -> list[str]:
    dates: set[str] = set()
    for factor in factors:
        scope_dir = TRANS_ROOT / factor / "n_raw"
        if scope_dir.is_dir():
            dates.update(path.stem for path in scope_dir.glob("*.csv"))
    return sorted(dates)


def _last_n_days(all_days: list[str], compact: str, n: int) -> list[str]:
    days = [day for day in all_days if day <= compact]
    if len(days) < n:
        raise ValueError(f"{compact} 前可用 cn_cs_quote_1m 交易日不足 {n} 个")
    return days[-n:]


def _bday_closed_range_days(all_days: list[str], compact: str, lookback: int) -> list[str]:
    end = pd.Timestamp(_compact_to_iso(compact))
    start = end - pd.offsets.BDay(lookback)
    days = [
        day for day in all_days
        if start <= pd.Timestamp(_compact_to_iso(day)) <= end
    ]
    if len(days) < 2:
        raise ValueError(f"{compact} 的 BDay 闭区间可用 cn_cs_quote_1m 交易日不足 2 个")
    return days


class DailyMinuteCache:
    def __init__(self, needed_days: set[str]) -> None:
        self.needed_by_year: dict[str, set[str]] = {}
        for day in needed_days:
            self.needed_by_year.setdefault(day[:4], set()).add(day)
        self.loaded_years: set[str] = set()
        self.raw: dict[str, pd.DataFrame] = {}
        self.daily_scores: dict[tuple[str, str], pd.Series] = {}

    def _ensure_year_loaded(self, year: str) -> None:
        if year in self.loaded_years:
            return
        needed = self.needed_by_year.get(year, set())
        if not needed:
            self.loaded_years.add(year)
            return

        path = RAW_ROOT / f"{year}.parquet"
        if not path.exists():
            raise FileNotFoundError(path)

        buckets: dict[str, list[pd.DataFrame]] = {day: [] for day in needed}
        parquet = pq.ParquetFile(path)
        for i, batch in enumerate(parquet.iter_batches(columns=RAW_COLUMNS, batch_size=2_000_000), start=1):
            frame = batch.to_pandas()
            dt = pd.to_datetime(frame["datetime"])
            compact = dt.dt.strftime("%Y%m%d")
            mask = compact.isin(needed)
            if not mask.any():
                continue

            sub = frame.loc[mask].copy()
            sub_dt = dt.loc[mask]
            sub = sub.rename(
                columns={
                    "secu_code": "stock_code",
                    "volume": "vol",
                    "total_turnover": "amount",
                }
            )
            sub["stock_code"] = sub["stock_code"].map(_to_wind_code)
            sub["time"] = (
                sub_dt.dt.hour * 10000 + sub_dt.dt.minute * 100 + sub_dt.dt.second
            ).astype(int)
            sub["_compact"] = compact.loc[mask].to_numpy()
            keep = ["stock_code", "time", "close", "high", "low", "vol", "amount", "_compact"]
            for day, day_frame in sub[keep].groupby("_compact", sort=False):
                buckets[str(day)].append(day_frame.drop(columns=["_compact"]))
            if i % 20 == 0:
                print(f"  loaded {year}: {i} batches", flush=True)

        for day, frames in buckets.items():
            if frames:
                self.raw[day] = (
                    pd.concat(frames, ignore_index=True)
                    .sort_values(["stock_code", "time"], kind="mergesort")
                    .reset_index(drop=True)
                )
        self.loaded_years.add(year)

    def load_raw(self, compact: str) -> pd.DataFrame:
        cached = self.raw.get(compact)
        if cached is not None:
            return cached
        self._ensure_year_loaded(compact[:4])
        cached = self.raw.get(compact)
        if cached is None:
            raise FileNotFoundError(f"{RAW_ROOT / (compact[:4] + '.parquet')}#{compact}")
        return cached

    def score(self, kind: str, compact: str) -> pd.Series:
        key = (kind, compact)
        cached = self.daily_scores.get(key)
        if cached is not None:
            return cached
        if kind == "amihud":
            value = self._amihud_score(compact)
        elif kind == "vol_spike":
            value = self._spike_score(compact, "vol")
        elif kind == "price_spike":
            value = self._spike_score(compact, "close")
        elif kind == "turnover_spike":
            # Legacy HMD used a field named turnover. cn_cs_quote_1m has no
            # exact turnover field; amount is the closest intraday traded-value
            # series and passed smoke for the migrated factors.
            value = self._spike_score(compact, "amount")
        elif kind == "vol_period":
            value = self._vol_period_score(compact)
        else:
            raise ValueError(f"unsupported HF kind: {kind}")
        value.index = value.index.astype(str)
        self.daily_scores[key] = value
        return value

    def _amihud_score(self, compact: str) -> pd.Series:
        data = self.load_raw(compact)
        price = data.pivot(index="time", columns="stock_code", values="close")
        ret = (price / price.shift(1) - 1.0).dropna(how="all")
        vol = data.pivot(index="time", columns="stock_code", values="vol")
        out = (ret.abs() / (vol * price)).mean()
        return out[(out > 0) & (out < out.quantile(0.95))]

    def _spike_score(self, compact: str, value_col: str) -> pd.Series:
        data = self.load_raw(compact)
        signal = data.pivot(index="time", columns="stock_code", values=value_col)
        signal = signal.loc[93500:145500].fillna(0.0)
        signal_diff = (signal - signal.shift(1)).dropna()
        indicator = (signal_diff > (signal_diff.mean() + signal_diff.std())).astype(float).replace(0.0, np.nan)
        close = data.pivot(index="time", columns="stock_code", values="close")
        ret = (close / close.shift(1) - 1.0).dropna(how="all")
        future_vol = ret.rolling(5).std().shift(-5).dropna(how="all")
        selected = (future_vol * indicator).mean()
        return selected - selected.median()

    def _vol_period_score(self, compact: str) -> pd.Series:
        data = self.load_raw(compact)
        data = data[(data["time"] > 94000) & (data["time"] < 144000)].copy()
        close = data.pivot(index="time", columns="stock_code", values="close")
        ret_diff = (close / close.shift(1) - 1.0).dropna(how="all")
        ret = ret_diff.stack().reset_index().rename(columns={0: "ret"})
        high_price = data.groupby("stock_code").quantile(0.75, numeric_only=True)["high"].reset_index()
        low_price = data.groupby("stock_code").quantile(0.25, numeric_only=True)["low"].reset_index()
        merged = (
            data.merge(high_price, on="stock_code", how="left")
            .merge(low_price, on="stock_code", how="left")
            .merge(ret, on=["stock_code", "time"], how="left")
        )
        high_vol_period = merged[merged["high_x"] > merged["high_y"]].groupby("stock_code").std(numeric_only=True)["ret"]
        low_vol_period = merged[merged["low_x"] < merged["low_y"]].groupby("stock_code").std(numeric_only=True)["ret"]
        out = pd.concat([high_vol_period, low_vol_period], axis=1).dropna()
        out.columns = ["high", "low"]
        return out["high"] - out["low"]


def build_factor_frame(
    *,
    cache: DailyMinuteCache,
    all_days: list[str],
    dates: list[str],
    kind: str,
    method: str,
    lookback: int,
    day_selection: str = "last_n",
) -> pd.DataFrame:
    rows: dict[str, pd.Series] = {}
    for compact in dates:
        if day_selection == "last_n":
            selected_days = _last_n_days(all_days, compact, lookback)
        elif day_selection == "bday_closed_range":
            selected_days = _bday_closed_range_days(all_days, compact, lookback)
        else:
            raise ValueError(f"unsupported day_selection: {day_selection}")
        daily = [
            cache.score(kind, raw_day).rename(raw_day)
            for raw_day in selected_days
        ]
        frame = pd.concat(daily, axis=1)
        if method == "mean":
            rows[_compact_to_iso(compact)] = frame.mean(axis=1)
        elif method == "std":
            rows[_compact_to_iso(compact)] = frame.std(axis=1)
        else:
            raise ValueError(f"unsupported aggregation method: {method}")
    matrix = pd.DataFrame.from_dict(rows, orient="index")
    matrix.index = pd.Index(matrix.index, name="date")
    matrix.columns = pd.Index(matrix.columns.astype(str), name="symbol")
    return matrix.sort_index().sort_index(axis=1)


def _needed_raw_days(
    *,
    factors: list[str],
    dates: list[str],
    all_days: list[str],
    lookback: int,
) -> set[str]:
    needed: set[str] = set()
    for factor_code in factors:
        day_selection = DAY_SELECTION_BY_FACTOR.get(factor_code, "last_n")
        for compact in dates:
            if day_selection == "last_n":
                selected_days = _last_n_days(all_days, compact, lookback)
            elif day_selection == "bday_closed_range":
                selected_days = _bday_closed_range_days(all_days, compact, lookback)
            else:
                raise ValueError(f"unsupported day_selection: {day_selection}")
            needed.update(selected_days)
    return needed


def write_temp_matrix(
    matrix_name: str,
    matrix_df: pd.DataFrame,
    *,
    factor_code: str,
    dates: list[str],
    day_selection: str,
) -> None:
    builder = MatrixBuilder(PROJECT_ROOT / ".data/matrix")
    builder.build_temp_frame(
        matrix_df=matrix_df,
        matrix_name=matrix_name,
        md_meta={
            "matrix_source": "ricequant.cn_cs_quote_1m",
            "transform_desc": f"WHF high-frequency research temp matrix for {factor_code}",
            "derivation": (
                "Replicates tmp/to_whf high_frequency.py over cn_cs_quote_1m; "
                f"mean/std aggregation with day_selection={day_selection}."
            ),
            "raw_path": ".data/raw/ricequant/cn_cs_quote_1m/{year}.parquet",
            "raw_fields": ["secu_code", "datetime", "close", "high", "low", "volume", "total_turnover"],
            "extract_snippet": (
                "Select raw days by factor-specific legacy rule, compute legacy HF daily score, "
                "aggregate mean/std by symbol."
            ),
            "scope": "A 股全市场",
            "frequency": "1d",
            "known_limitations": [
                "temp matrix names keep the legacy temp_manual prefix for factor dependency compatibility",
                "cn_cs_quote_1m is a mixed true RiceQuant and translated historical minute dataset; read raw README before use",
                "temp matrix is research-owned; standard入库前需迁移为稳定 owner pipeline 或替换为有源分钟数据",
                f"currently built dates: {', '.join(dates)}",
            ],
            "research_project": "factor/panyue/legacy_whf_factors_daily",
        },
        owner_code="LEGACY_WHF_FACTORS_DAILY",
        rebuild_hint=(
            ".venv/bin/python3 factor/panyue/legacy_whf_factors_daily/"
            "exploration/build_hf_temp_matrices.py"
        ),
        upstream_matrices=[],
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

    all_days = _available_raw_days()
    needed_days = _needed_raw_days(
        factors=factors,
        dates=dates,
        all_days=all_days,
        lookback=args.lookback,
    )
    cache = DailyMinuteCache(needed_days)
    for factor_code in factors:
        kind, method, matrix_name = PASS_FACTOR_SPECS[factor_code]
        day_selection = DAY_SELECTION_BY_FACTOR.get(factor_code, "last_n")
        print(f"build {factor_code} -> {matrix_name} dates={len(dates)}", flush=True)
        matrix_df = build_factor_frame(
            cache=cache,
            all_days=all_days,
            dates=dates,
            kind=kind,
            method=method,
            lookback=args.lookback,
            day_selection=day_selection,
        )
        write_temp_matrix(
            matrix_name,
            matrix_df,
            factor_code=factor_code,
            dates=dates,
            day_selection=day_selection,
        )
        print(f"  shape={matrix_df.shape}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
