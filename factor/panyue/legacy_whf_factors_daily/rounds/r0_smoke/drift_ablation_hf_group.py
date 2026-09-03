"""
Batch 7 消融 — HF 组 (3 个)
HF_PRICE_SPIKE_MOMENT_STD_5, HF_VOL_PERIOD_MEAN_5, HF_VOL_PERIOD_STD_5

公式追溯 (high_frequency.py):
  先前用 Pearson 相关性测试, min 分别为 0.893/0.884/0.854, 未达 0.90。
  本次用 Spearman + 三层漂移分解重新检验。
  计算逻辑迁移到 RiceQuant cn_cs_quote_1m 年度 parquet 口径。
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.stats import spearmanr

PROJ = Path("/Users/panyue/Projects/AlchemistQuantHub")
LEGACY_ROOT = Path.home() / "Downloads" / "trans"
RAW_ROOT = PROJ / ".data/raw/ricequant/cn_cs_quote_1m"
DAILY_ROOT = PROJ / ".data/raw/ricequant/cn_cs_quote_1d"
RAW_COLUMNS = ["secu_code", "datetime", "close", "high", "low", "volume", "total_turnover"]

TEST_DATES = [
    "20150626", "20150629", "20150630", "20150701", "20150702",
    "20180626", "20180627", "20180628", "20180629", "20180702",
    "20200624", "20200629", "20200630", "20200701", "20200702",
    "20250626", "20250627", "20250630", "20250701", "20250702",
]

THRESHOLD = 0.90
LOOKBACK = 5

FACTORS = {
    "HF_PRICE_SPIKE_MOMENT_STD_5_SLHTZB": ("price_spike", "std"),
    "HF_VOL_PERIOD_MEAN_5_SLHTZB": ("vol_period", "mean"),
    "HF_VOL_PERIOD_STD_5_SLHTZB": ("vol_period", "std"),
}


def available_raw_days():
    days = []
    for path in sorted(DAILY_ROOT.glob("[0-9][0-9][0-9][0-9].parquet")):
        frame = pd.read_parquet(path, columns=["date"])
        days.extend(pd.to_datetime(frame["date"]).dt.strftime("%Y%m%d").unique().tolist())
    return sorted(set(days))


def last_n_days(all_days, compact, n):
    days = [d for d in all_days if d <= compact]
    if len(days) < n:
        return None
    return days[-n:]


def _to_wind_code(ts_code):
    text = str(ts_code)
    if text.endswith(".SZ") or text.endswith(".SH") or text.endswith(".BJ"):
        return text
    return text


_raw_cache = {}
_loaded_years = set()
_needed_by_year = {}


def set_needed_raw_days(days):
    _needed_by_year.clear()
    for day in days:
        _needed_by_year.setdefault(day[:4], set()).add(day)


def ensure_year_loaded(year):
    if year in _loaded_years:
        return
    needed = _needed_by_year.get(year, set())
    if not needed:
        _loaded_years.add(year)
        return

    path = RAW_ROOT / f"{year}.parquet"
    if not path.exists():
        _loaded_years.add(year)
        return

    buckets = {day: [] for day in needed}
    parquet = pq.ParquetFile(path)
    for i, batch in enumerate(parquet.iter_batches(columns=RAW_COLUMNS, batch_size=2_000_000), start=1):
        frame = batch.to_pandas()
        trade_time = pd.to_datetime(frame["datetime"])
        compact = trade_time.dt.strftime("%Y%m%d")
        mask = compact.isin(needed)
        if not mask.any():
            continue

        sub = frame.loc[mask].copy()
        sub_trade_time = trade_time.loc[mask]
        sub["stock_code"] = sub["secu_code"].map(_to_wind_code)
        sub["time"] = (
            sub_trade_time.dt.hour * 10000
            + sub_trade_time.dt.minute * 100
            + sub_trade_time.dt.second
        ).astype(int)
        sub["vol"] = sub["volume"]
        sub["amount"] = sub["total_turnover"]
        sub["_compact"] = compact.loc[mask].to_numpy()
        keep = ["stock_code", "time", "close", "high", "low", "vol", "amount", "_compact"]
        for day, day_frame in sub[keep].groupby("_compact", sort=False):
            buckets[str(day)].append(day_frame.drop(columns=["_compact"]))
        if i % 20 == 0:
            print(f"  loaded {year}: {i} batches", flush=True)

    for day, frames in buckets.items():
        if frames:
            _raw_cache[day] = (
                pd.concat(frames, ignore_index=True)
                .sort_values(["stock_code", "time"], kind="mergesort")
                .reset_index(drop=True)
            )
    _loaded_years.add(year)


def load_1min_raw(compact):
    if compact in _raw_cache:
        return _raw_cache[compact]
    ensure_year_loaded(compact[:4])
    return _raw_cache.get(compact)


def spike_score(compact, value_col):
    data = load_1min_raw(compact)
    if data is None:
        return pd.Series(dtype="float64")
    signal = data.pivot(index="time", columns="stock_code", values=value_col)
    signal = signal.loc[93500:145500].fillna(0.0)
    signal_diff = (signal - signal.shift(1)).dropna()
    indicator = (signal_diff > (signal_diff.mean() + signal_diff.std())).astype(float).replace(0.0, np.nan)
    close = data.pivot(index="time", columns="stock_code", values="close")
    ret = (close / close.shift(1) - 1.0).dropna(how="all")
    future_vol = ret.rolling(5).std().shift(-5).dropna(how="all")
    selected = (future_vol * indicator).mean()
    return selected - selected.median()


def vol_period_score(compact):
    data = load_1min_raw(compact)
    if data is None:
        return pd.Series(dtype="float64")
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


def compute_daily(kind, compact):
    if kind == "price_spike":
        return spike_score(compact, "close")
    elif kind == "vol_period":
        return vol_period_score(compact)
    else:
        raise ValueError(f"unsupported kind: {kind}")


def compute_factor(kind, method, selected_days):
    daily = [compute_daily(kind, d) for d in selected_days]
    daily = [d for d in daily if d is not None and not d.empty]
    if not daily:
        return pd.Series(dtype="float64")
    frame = pd.concat(daily, axis=1)
    if method == "mean":
        return frame.mean(axis=1)
    elif method == "std":
        return frame.std(axis=1)
    else:
        raise ValueError(f"unsupported method: {method}")


def load_legacy(factor_name, dt):
    path = LEGACY_ROOT / factor_name / "n_raw" / f"{dt}.csv"
    if not path.exists():
        return pd.Series(dtype="float64")
    df = pd.read_csv(path, header=None, names=["code", "value"])
    return df.set_index("code")["value"].astype(float).dropna()


def decompose(legacy_vals, new_vals):
    common = legacy_vals.index.intersection(new_vals.index)
    L = legacy_vals.reindex(common)
    N = new_vals.reindex(common)
    both_valid = L.notna() & N.notna()
    L = L[both_valid]
    N = N[both_valid]
    n = len(L)
    if n < 30:
        return {"n": n, "spearman": np.nan, "no_flip": np.nan, "exact": np.nan,
                "n_flip": 0, "n_changed": 0}
    sp_all, _ = spearmanr(L, N)
    sign_L = np.sign(L.values)
    sign_N = np.sign(N.values)
    flipped = (sign_L != sign_N) & (sign_L != 0) & (sign_N != 0)
    n_flip = int(flipped.sum())
    no_flip_mask = ~flipped
    sp_nf = np.nan
    if no_flip_mask.sum() >= 30:
        sp_nf, _ = spearmanr(L[no_flip_mask], N[no_flip_mask])
    rel_diff = np.abs(L.values - N.values) / (np.abs(L.values) + 1e-20)
    changed = rel_diff > 0.05
    n_changed = int(changed.sum())
    exact_mask = ~changed
    sp_ex = np.nan
    if exact_mask.sum() >= 30:
        sp_ex, _ = spearmanr(L[exact_mask], N[exact_mask])
    return {"n": n, "spearman": round(sp_all, 6),
            "no_flip": round(sp_nf, 6) if not np.isnan(sp_nf) else None,
            "exact": round(sp_ex, 6) if not np.isnan(sp_ex) else None,
            "n_flip": n_flip, "n_changed": n_changed}


# ── Main ──
print("Scanning available 1min raw days...")
all_days = available_raw_days()
print(f"  {len(all_days)} raw trading days available")

needed_days = set()
for dt in TEST_DATES:
    selected = last_n_days(all_days, dt, LOOKBACK)
    if selected is not None:
        needed_days.update(selected)
set_needed_raw_days(needed_days)

results = {}

for factor_code, (kind, method) in FACTORS.items():
    print(f"\n{'#'*60}")
    print(f"Factor: {factor_code} (kind={kind}, method={method})")
    print(f"{'#'*60}")

    factor_results = {}

    for dt in TEST_DATES:
        selected = last_n_days(all_days, dt, LOOKBACK)
        if selected is None:
            print(f"  {dt}: SKIP — insufficient raw days")
            factor_results[dt] = {"n": 0, "spearman": np.nan, "passed": "SKIP"}
            continue

        new_vals = compute_factor(kind, method, selected)
        legacy = load_legacy(factor_code, dt)

        d = decompose(legacy, new_vals)
        passed = "PASS" if d["spearman"] is not None and not np.isnan(d["spearman"]) and d["spearman"] >= THRESHOLD else "FAIL"
        print(f"  {dt}: Spearman={d['spearman']} [{passed}]  n={d['n']}  flip={d['n_flip']}({d['n_flip']/max(d['n'],1)*100:.1f}%)  changed={d['n_changed']}  no_flip={d['no_flip']}  exact={d['exact']}")
        factor_results[dt] = {**d, "passed": passed}

    results[factor_code] = factor_results

# ── Summary ──
print(f"\n{'='*60}")
print("SUMMARY")
print(f"{'='*60}")

for factor_code in FACTORS:
    fr = results[factor_code]
    spears = [fr[dt]["spearman"] for dt in TEST_DATES
              if fr[dt]["spearman"] is not None and not np.isnan(fr[dt]["spearman"])]
    passed = sum(1 for s in spears if s >= THRESHOLD)
    sp_min = min(spears) if spears else None
    sp_med = float(np.median(spears)) if spears else None
    print(f"{factor_code}: {passed}/{len(TEST_DATES)} PASS  min={sp_min}  median={sp_med}")

out_path = PROJ / "factor/panyue/legacy_whf_factors_daily/rounds/r0_smoke/drift_ablation_hf_group_results.json"
with open(out_path, "w") as f:
    json.dump(results, f, indent=2, default=str)
print(f"\nResults saved to {out_path}")
