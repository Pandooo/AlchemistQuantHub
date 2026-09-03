from __future__ import annotations

from dataclasses import dataclass
import json
import re
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

import config as CFG


RAW_FIELD_NAMES = (
    "open",
    "high",
    "low",
    "close",
    "avg",
    "volume",
    "open_interest",
    "roll_spread_next_maturity_15m",
    "roll_spread_next_maturity_valid",
    "roll_spread_oi2_15m",
    "roll_spread_oi2_valid",
)
PRICE_COLS = ("open", "high", "low", "close", "avg")


@dataclass
class CommodityIntradayPack:
    dates: np.ndarray
    underlyings: list[str]
    values: np.ndarray
    bar_mask: np.ndarray
    close: np.ndarray
    raw_close: np.ndarray
    adj_factor: np.ndarray
    main_changed: np.ndarray
    meta: dict

    @property
    def n_dates(self) -> int:
        return int(self.values.shape[0])

    @property
    def n_assets(self) -> int:
        return int(self.values.shape[1])

    @property
    def max_bars_per_day(self) -> int:
        return int(self.values.shape[2])


def _json_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))


def save_pack(pack: CommodityIntradayPack, path: Path | None = None, meta_path: Path | None = None) -> None:
    path = path or CFG.pack_path()
    meta_path = meta_path or CFG.pack_meta_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path,
        dates=pack.dates.astype("datetime64[D]"),
        values=pack.values.astype(np.float32),
        bar_mask=pack.bar_mask.astype(bool),
        close=pack.close.astype(np.float32),
        raw_close=pack.raw_close.astype(np.float32),
        adj_factor=pack.adj_factor.astype(np.float32),
        main_changed=pack.main_changed.astype(bool),
    )
    meta = dict(pack.meta)
    meta.update(
        {
            "underlyings": list(pack.underlyings),
            "raw_field_names": list(RAW_FIELD_NAMES),
            "feature_names": list(CFG.FEATURE_NAMES),
            "shape": {
                "dates": int(pack.n_dates),
                "assets": int(pack.n_assets),
                "max_bars_per_day": int(pack.max_bars_per_day),
                "raw_features": int(pack.values.shape[-1]),
            },
        }
    )
    _json_write(meta_path, meta)


def load_pack(path: Path | None = None, meta_path: Path | None = None) -> CommodityIntradayPack:
    path = path or CFG.pack_path()
    meta_path = meta_path or CFG.pack_meta_path()
    meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    data = np.load(path)
    close = data["close"].astype(np.float32)
    raw_close = data["raw_close"].astype(np.float32) if "raw_close" in data.files else close.copy()
    adj_factor = data["adj_factor"].astype(np.float32) if "adj_factor" in data.files else np.ones_like(close, dtype=np.float32)
    return CommodityIntradayPack(
        dates=data["dates"].astype("datetime64[D]"),
        underlyings=list(meta["underlyings"]),
        values=data["values"].astype(np.float32),
        bar_mask=data["bar_mask"].astype(bool),
        close=close,
        raw_close=raw_close,
        adj_factor=adj_factor,
        main_changed=data["main_changed"].astype(bool),
        meta=meta,
    )


def discover_underlyings(raw_root: Path, *, limit: int = 0) -> list[str]:
    items: list[str] = []
    for path in sorted(raw_root.iterdir()):
        if not path.is_dir() or "." not in path.name:
            continue
        exchange = path.name.rsplit(".", 1)[-1]
        if exchange in CFG.COMMODITY_EXCHANGES:
            items.append(path.name)
    return items[:limit] if limit else items


def _read_underlying_years(raw_root: Path, underlying: str, years: Iterable[int]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for year in years:
        file_path = raw_root / underlying / f"{int(year)}.parquet"
        if not file_path.exists():
            continue
        try:
            frame = pd.read_parquet(file_path, columns=list(CFG.RAW_COLUMNS))
        except Exception as exc:
            print(f"[WARN] skip {file_path}: {exc}")
            continue
        if not frame.empty:
            frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=list(CFG.RAW_COLUMNS))
    out = pd.concat(frames, ignore_index=True)
    out["dt"] = pd.to_datetime(out["dt"], errors="coerce")
    out["trading_date"] = pd.to_datetime(out["trading_date"], errors="coerce").dt.date.astype(str)
    return out.dropna(subset=["dt", "trading_date", "contract_code"])


_CONTRACT_RE = re.compile(r"^([A-Z]+)(\d{3,4})\.")


def contract_maturity(contract_code: str) -> int:
    match = _CONTRACT_RE.match(str(contract_code))
    if not match:
        return -1
    digits = match.group(2)
    if len(digits) == 4:
        year = int(digits[:2])
        month = int(digits[2:])
    else:
        year = int(digits[:1])
        month = int(digits[1:])
    century = 2000 if year < 80 else 1900
    return (century + year) * 100 + month


def _weighted_avg(grouped: pd.DataFrame) -> pd.Series:
    volume = grouped["volume"].to_numpy(dtype=float)
    turnover = grouped["total_turnover"].to_numpy(dtype=float)
    avg = grouped["avg"].to_numpy(dtype=float)
    close = grouped["close"].to_numpy(dtype=float)
    vol_sum = np.nansum(volume)
    turn_sum = np.nansum(turnover)
    if np.isfinite(vol_sum) and vol_sum > 0 and np.isfinite(turn_sum) and turn_sum > 0:
        return pd.Series({"avg": turn_sum / vol_sum})
    weighted = np.nansum(avg * volume)
    if np.isfinite(vol_sum) and vol_sum > 0 and np.isfinite(weighted):
        return pd.Series({"avg": weighted / vol_sum})
    return pd.Series({"avg": close[-1] if len(close) else np.nan})


def aggregate_underlying_15m(df: pd.DataFrame, *, bar_minutes: int = CFG.BAR_SIZE_MINUTES) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    work = df.copy()
    work = work.sort_values(["trading_date", "contract_code", "dt"])
    work["bucket"] = work["dt"].dt.floor(f"{int(bar_minutes)}min")
    work["maturity"] = work["contract_code"].map(contract_maturity)
    work["avg_x_volume"] = work["avg"] * work["volume"]

    daily = (
        work.groupby(["trading_date", "contract_code"], sort=False)
        .agg(
            open_interest=("open_interest", "last"),
            volume=("volume", "sum"),
            close=("close", "last"),
            last_dt=("dt", "max"),
            maturity=("maturity", "last"),
        )
        .reset_index()
    )
    daily["_oi_rank"] = daily["open_interest"].fillna(-1.0)
    daily["_vol_rank"] = daily["volume"].fillna(-1.0)
    ranked_daily = daily.sort_values(
        ["trading_date", "_oi_rank", "_vol_rank", "maturity"],
        ascending=[True, False, False, True],
    ).copy()
    candidate = (
        ranked_daily.drop_duplicates("trading_date", keep="first")
        .rename(columns={"contract_code": "candidate_main_contract", "maturity": "candidate_main_maturity"})
        [["trading_date", "candidate_main_contract", "candidate_main_maturity"]]
        .sort_values("trading_date")
        .reset_index(drop=True)
    )
    candidate["main_contract"] = candidate["candidate_main_contract"].shift(2)
    candidate["main_contract"] = candidate["main_contract"].where(candidate["main_contract"].notna(), candidate["candidate_main_contract"])

    main_check = candidate.merge(
        daily[["trading_date", "contract_code", "maturity"]].rename(
            columns={"contract_code": "main_contract", "maturity": "actual_main_maturity"}
        ),
        on=["trading_date", "main_contract"],
        how="left",
    )
    missing_main = main_check["actual_main_maturity"].isna()
    fallback_count = int(missing_main.sum())
    candidate.loc[missing_main.to_numpy(), "main_contract"] = candidate.loc[missing_main.to_numpy(), "candidate_main_contract"]
    main_check = candidate.merge(
        daily[["trading_date", "contract_code", "maturity"]].rename(
            columns={"contract_code": "main_contract", "maturity": "actual_main_maturity"}
        ),
        on=["trading_date", "main_contract"],
        how="left",
    )
    candidate["main_maturity"] = main_check["actual_main_maturity"].where(
        main_check["actual_main_maturity"].notna(),
        candidate["candidate_main_maturity"],
    )

    oi2_ranked = ranked_daily.merge(candidate[["trading_date", "main_contract"]], on="trading_date", how="inner")
    oi2_ranked = oi2_ranked[~oi2_ranked["contract_code"].eq(oi2_ranked["main_contract"])]
    oi2_map = (
        oi2_ranked.drop_duplicates("trading_date", keep="first")[["trading_date", "contract_code"]]
        .rename(columns={"contract_code": "oi2_contract"})
        .reset_index(drop=True)
    )

    adj_rows: list[dict] = []
    adj_factor = 1.0
    prev_main: str | None = None
    adjustment_fallback_count = 0
    daily_close = daily.set_index(["trading_date", "contract_code"])["close"].to_dict()
    for row in candidate.itertuples(index=False):
        date = row.trading_date
        main_contract = str(row.main_contract)
        if prev_main is not None and main_contract != prev_main:
            old_price = float(daily_close.get((date, prev_main), np.nan))
            new_price = float(daily_close.get((date, main_contract), np.nan))
            if np.isfinite(old_price) and old_price > 0 and np.isfinite(new_price) and new_price > 0:
                adj_factor *= old_price / new_price
            else:
                adjustment_fallback_count += 1
        adj_rows.append({"trading_date": date, "adj_factor": float(adj_factor)})
        prev_main = main_contract

    main_map = (
        candidate[["trading_date", "main_contract", "main_maturity"]]
        .merge(oi2_map, on="trading_date", how="left")
        .merge(pd.DataFrame(adj_rows), on="trading_date", how="left")
        .sort_values("trading_date")
    )
    main_map["prev_main_contract"] = main_map["main_contract"].shift(1)
    main_map["main_changed"] = main_map["prev_main_contract"].notna() & main_map["main_contract"].ne(main_map["prev_main_contract"])
    main_map.attrs["fallback_count"] = int(fallback_count)
    main_map.attrs["adjustment_fallback_count"] = int(adjustment_fallback_count)

    agg = (
        work.groupby(["trading_date", "contract_code", "bucket"], sort=False)
        .agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
            open_interest=("open_interest", "last"),
            avg_x_volume=("avg_x_volume", "sum"),
            maturity=("maturity", "last"),
        )
        .reset_index()
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        agg["avg"] = agg["avg_x_volume"] / agg["volume"].replace(0, np.nan)
    agg["avg"] = agg["avg"].where(np.isfinite(agg["avg"]), agg["close"])

    main = agg.merge(main_map, on="trading_date", how="inner")
    main = main[main["contract_code"].eq(main["main_contract"])].copy()
    for col in PRICE_COLS:
        main[f"raw_{col}"] = main[col]

    next_maturity = agg.merge(main_map[["trading_date", "main_contract", "main_maturity"]], on="trading_date", how="inner")
    next_maturity = next_maturity[next_maturity["maturity"].gt(next_maturity["main_maturity"])].copy()
    next_maturity["next_maturity_price"] = next_maturity["avg"].where(np.isfinite(next_maturity["avg"]), next_maturity["close"])
    next_maturity = next_maturity[np.isfinite(next_maturity["next_maturity_price"]) & next_maturity["next_maturity_price"].gt(0)]
    next_maturity = (
        next_maturity.sort_values(["trading_date", "bucket", "maturity"])
        .drop_duplicates(["trading_date", "bucket"], keep="first")
        [["trading_date", "bucket", "contract_code", "next_maturity_price"]]
        .rename(columns={"contract_code": "next_maturity_contract"})
    )

    oi2 = agg.merge(main_map[["trading_date", "oi2_contract"]], on="trading_date", how="inner")
    oi2 = oi2[oi2["contract_code"].eq(oi2["oi2_contract"])].copy()
    oi2["oi2_price"] = oi2["avg"].where(np.isfinite(oi2["avg"]), oi2["close"])
    oi2 = oi2[np.isfinite(oi2["oi2_price"]) & oi2["oi2_price"].gt(0)]
    oi2 = oi2[["trading_date", "bucket", "contract_code", "oi2_price"]].rename(columns={"contract_code": "oi2_contract_at_bucket"})

    main = main.merge(next_maturity, on=["trading_date", "bucket"], how="left")
    main = main.merge(oi2, on=["trading_date", "bucket"], how="left")
    main["main_price"] = main["avg"].where(np.isfinite(main["avg"]), main["close"])
    with np.errstate(divide="ignore", invalid="ignore"):
        main["roll_spread_next_maturity_15m"] = np.log(main["main_price"] / main["next_maturity_price"])
        main["roll_spread_oi2_15m"] = np.log(main["main_price"] / main["oi2_price"])
    main["roll_spread_next_maturity_valid"] = np.isfinite(main["roll_spread_next_maturity_15m"])
    main["roll_spread_oi2_valid"] = np.isfinite(main["roll_spread_oi2_15m"])
    main["roll_spread_next_maturity_15m"] = main["roll_spread_next_maturity_15m"].where(main["roll_spread_next_maturity_valid"], np.nan)
    main["roll_spread_oi2_15m"] = main["roll_spread_oi2_15m"].where(main["roll_spread_oi2_valid"], np.nan)
    for col in PRICE_COLS:
        main[col] = main[col] * main["adj_factor"]
    main = main.sort_values(["trading_date", "bucket"])
    main["bar_ord"] = main.groupby("trading_date").cumcount()
    keep = [
        "trading_date",
        "bucket",
        "bar_ord",
        "main_contract",
        "next_maturity_contract",
        "oi2_contract",
        "main_changed",
        "adj_factor",
        "raw_close",
        "open",
        "high",
        "low",
        "close",
        "avg",
        "volume",
        "open_interest",
        "roll_spread_next_maturity_15m",
        "roll_spread_next_maturity_valid",
        "roll_spread_oi2_15m",
        "roll_spread_oi2_valid",
    ]
    out = main[keep].reset_index(drop=True)
    out.attrs["fallback_count"] = int(fallback_count)
    out.attrs["adjustment_fallback_count"] = int(adjustment_fallback_count)
    return out


def build_pack_from_raw(
    *,
    raw_root: Path = Path(".data/raw/ricequant/cn_fut_contract_quote_1m"),
    start: str = "2010-01-01",
    end: str = "2025-12-31",
    underlyings: list[str] | None = None,
    limit_underlyings: int = 0,
) -> CommodityIntradayPack:
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)
    years = range(start_ts.year, end_ts.year + 1)
    universe = underlyings or discover_underlyings(raw_root, limit=limit_underlyings)
    frames: list[tuple[str, pd.DataFrame]] = []
    max_bars = 0
    all_dates: set[str] = set()
    fallback_count = 0
    adjustment_fallback_count = 0
    for underlying in universe:
        raw = _read_underlying_years(raw_root, underlying, years)
        if raw.empty:
            continue
        raw = raw[(pd.to_datetime(raw["trading_date"]) >= start_ts) & (pd.to_datetime(raw["trading_date"]) <= end_ts)]
        agg = aggregate_underlying_15m(raw)
        if agg.empty:
            continue
        fallback_count += int(agg.attrs.get("fallback_count", 0))
        adjustment_fallback_count += int(agg.attrs.get("adjustment_fallback_count", 0))
        frames.append((underlying, agg))
        all_dates.update(agg["trading_date"].unique().tolist())
        max_bars = max(max_bars, int(agg["bar_ord"].max()) + 1)
        print(
            f"[PACK] {underlying}: dates={agg['trading_date'].nunique()} "
            f"max_bars={int(agg['bar_ord'].max()) + 1} "
            f"fallback={int(agg.attrs.get('fallback_count', 0))} "
            f"adj_fallback={int(agg.attrs.get('adjustment_fallback_count', 0))}",
            flush=True,
        )

    if not frames:
        raise RuntimeError("没有可用商品期货 1m raw 可构建 pack")

    dates = np.asarray(sorted(all_dates), dtype="datetime64[D]")
    underlyings_ok = [item[0] for item in frames]
    values = np.full((len(dates), len(underlyings_ok), max_bars, len(RAW_FIELD_NAMES)), np.nan, dtype=np.float32)
    bar_mask = np.zeros((len(dates), len(underlyings_ok), max_bars), dtype=bool)
    close = np.full((len(dates), len(underlyings_ok)), np.nan, dtype=np.float32)
    raw_close = np.full((len(dates), len(underlyings_ok)), np.nan, dtype=np.float32)
    adj_factor = np.full((len(dates), len(underlyings_ok)), np.nan, dtype=np.float32)
    main_changed = np.zeros((len(dates), len(underlyings_ok)), dtype=bool)
    date_pos = {str(pd.Timestamp(d).date()): i for i, d in enumerate(dates)}

    raw_cols = [
        "open",
        "high",
        "low",
        "close",
        "avg",
        "volume",
        "open_interest",
        "roll_spread_next_maturity_15m",
        "roll_spread_next_maturity_valid",
        "roll_spread_oi2_15m",
        "roll_spread_oi2_valid",
    ]
    for asset_idx, (_underlying, frame) in enumerate(frames):
        for trading_date, group in frame.groupby("trading_date", sort=False):
            if trading_date not in date_pos:
                continue
            date_idx = date_pos[trading_date]
            group = group.sort_values("bar_ord")
            ords = group["bar_ord"].to_numpy(np.int64)
            arr = group[raw_cols].to_numpy(np.float32)
            values[date_idx, asset_idx, ords, :] = arr
            bar_mask[date_idx, asset_idx, ords] = True
            close[date_idx, asset_idx] = float(group["close"].iloc[-1])
            raw_close[date_idx, asset_idx] = float(group["raw_close"].iloc[-1])
            adj_factor[date_idx, asset_idx] = float(group["adj_factor"].iloc[-1])
            main_changed[date_idx, asset_idx] = bool(group["main_changed"].iloc[-1])

    meta = {
        "source": "ricequant/cn_fut_contract_quote_1m",
        "start": str(start_ts.date()),
        "end": str(end_ts.date()),
        "bar_size_minutes": CFG.BAR_SIZE_MINUTES,
        "lookback_days": CFG.LOOKBACK_DAYS,
        "horizon_days": CFG.HORIZON_DAYS,
        "price_adjustment": "ratio back-adjusted continuous main contract; adjusted_price=raw_price*adj_factor",
        "main_contract_rule": "daily max open_interest, volume tie-breaker, maturity tie-breaker; effective main switches two trading days after OI rank change",
        "spread_rule": "same 15m bucket raw log(main_avg_or_close / next_maturity_avg_or_close) and raw log(main_avg_or_close / oi_rank2_avg_or_close)",
        "main_switch_lag_days": 2,
        "main_contract_missing_fallback_count": int(fallback_count),
        "adjustment_fallback_count": int(adjustment_fallback_count),
    }
    return CommodityIntradayPack(
        dates=dates,
        underlyings=underlyings_ok,
        values=values,
        bar_mask=bar_mask,
        close=close,
        raw_close=raw_close,
        adj_factor=adj_factor,
        main_changed=main_changed,
        meta=meta,
    )


def signal_date_for_end_idx(pack: CommodityIntradayPack, end_idx: int) -> np.datetime64:
    return pack.dates[int(end_idx) + 1]


def sample_end_indices(
    pack: CommodityIntradayPack,
    *,
    start: str,
    end: str,
    require_label: bool,
    horizon: int = CFG.HORIZON_DAYS,
) -> list[int]:
    start_d = np.datetime64(pd.Timestamp(start).date())
    end_d = np.datetime64(pd.Timestamp(end).date())
    out: list[int] = []
    last_end = pack.n_dates - 2
    if require_label:
        last_end = min(last_end, pack.n_dates - horizon - 2)
    for end_idx in range(CFG.LOOKBACK_DAYS - 1, last_end + 1):
        signal_date = signal_date_for_end_idx(pack, end_idx)
        if start_d <= signal_date <= end_d:
            out.append(end_idx)
    return out


def _raw_window_to_features(pack: CommodityIntradayPack, end_idx: int, asset_idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    seq = slice(end_idx - CFG.LOOKBACK_DAYS + 1, end_idx + 1)
    raw = pack.values[seq][:, asset_idx, :, :]  # [D,A,B,R]
    mask = pack.bar_mask[seq][:, asset_idx, :]
    changed = pack.main_changed[seq][:, asset_idx]
    raw = np.transpose(raw, (1, 0, 2, 3))       # [A,D,B,R]
    mask = np.transpose(mask, (1, 0, 2))        # [A,D,B]
    changed = np.transpose(changed, (1, 0))     # [A,D]
    ref_close = pack.close[end_idx, asset_idx]

    x = np.zeros((len(asset_idx), CFG.LOOKBACK_DAYS, pack.max_bars_per_day, CFG.D_IN), dtype=np.float32)
    with np.errstate(divide="ignore", invalid="ignore"):
        derived = {
            "open_rel": np.log(raw[..., 0] / ref_close[:, None, None]),
            "high_rel": np.log(raw[..., 1] / ref_close[:, None, None]),
            "low_rel": np.log(raw[..., 2] / ref_close[:, None, None]),
            "close_rel": np.log(raw[..., 3] / ref_close[:, None, None]),
            "avg_rel": np.log(raw[..., 4] / ref_close[:, None, None]),
            "log_volume": np.log1p(np.maximum(raw[..., 5], 0.0)),
            "log_open_interest": np.log1p(np.maximum(raw[..., 6], 0.0)),
            "roll_spread_next_maturity_15m": raw[..., 7],
            "roll_spread_next_maturity_valid": np.where(raw[..., 8] > 0.5, 1.0, 0.0),
            "roll_spread_oi2_15m": raw[..., 9],
            "roll_spread_oi2_valid": np.where(raw[..., 10] > 0.5, 1.0, 0.0),
            "main_changed": changed[:, :, None].astype(np.float32),
            "hl_range": np.log(raw[..., 1] / raw[..., 2]),
            "bar_return": np.log(raw[..., 3] / raw[..., 0]),
            "avg_close_gap": np.log(raw[..., 4] / raw[..., 3]),
            "volume_oi_ratio": np.log1p(np.maximum(raw[..., 5], 0.0))
            - np.log1p(np.maximum(raw[..., 6], 0.0)),
        }
    for out_col, name in enumerate(CFG.FEATURE_NAMES):
        x[..., out_col] = derived[name]
    x[~mask] = 0.0
    x = np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
    return x, mask


def window_sample(
    pack: CommodityIntradayPack,
    end_idx: int,
    *,
    scaler: dict | None = None,
    require_label: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    signal_idx = int(end_idx) + 1
    asset_idx = np.arange(pack.n_assets, dtype=np.int64)
    valid_assets = np.isfinite(pack.close[end_idx]) & pack.bar_mask[end_idx].any(axis=1)
    if require_label and signal_idx + CFG.HORIZON_DAYS < pack.n_dates:
        entry = pack.close[signal_idx + 1]
        exit_ = pack.close[signal_idx + CFG.HORIZON_DAYS]
        with np.errstate(divide="ignore", invalid="ignore"):
            y_all = exit_ / entry - 1.0
        valid_assets &= np.isfinite(y_all)
    else:
        y_all = np.full(pack.n_assets, np.nan, dtype=np.float32)
        if require_label:
            valid_assets &= False
    asset_idx = asset_idx[valid_assets]
    if len(asset_idx) == 0:
        empty_x = np.zeros((0, CFG.LOOKBACK_DAYS, pack.max_bars_per_day, CFG.D_IN), dtype=np.float32)
        empty_m = np.zeros((0, CFG.LOOKBACK_DAYS, pack.max_bars_per_day), dtype=bool)
        return empty_x, empty_m, np.zeros(0, dtype=np.float32), asset_idx, np.zeros(0, dtype=bool)
    x, mask = _raw_window_to_features(pack, end_idx, asset_idx)
    if scaler:
        x = apply_scaler(x, mask, scaler)
    y = y_all[asset_idx].astype(np.float32)
    return x, mask, y, asset_idx, np.isfinite(y)


def apply_scaler(x: np.ndarray, mask: np.ndarray, scaler: dict) -> np.ndarray:
    median = np.asarray(scaler["median"], dtype=np.float32)
    scale = np.asarray(scaler["scale"], dtype=np.float32)
    lower = np.asarray(scaler["lower"], dtype=np.float32)
    upper = np.asarray(scaler["upper"], dtype=np.float32)
    scale = np.where(np.abs(scale) < 1e-6, 1.0, scale)
    y = x.astype(np.float32, copy=True)
    y = np.clip(y, lower.reshape(1, 1, 1, -1), upper.reshape(1, 1, 1, -1))
    y = (y - median.reshape(1, 1, 1, -1)) / scale.reshape(1, 1, 1, -1)
    y[..., list(CFG.BINARY_FEATURE_INDICES)] = x[..., list(CFG.BINARY_FEATURE_INDICES)]
    y[~mask] = 0.0
    return np.nan_to_num(y, nan=0.0, posinf=0.0, neginf=0.0)


def fit_scaler(pack: CommodityIntradayPack, end_indices: list[int], *, sample_every: int = 5, max_rows: int = 2_000_000) -> dict:
    buckets: list[np.ndarray] = []
    rows = 0
    for end_idx in end_indices[:: max(1, sample_every)]:
        x, mask, _y, _asset_idx, _ym = window_sample(pack, end_idx, scaler=None, require_label=False)
        if x.size == 0:
            continue
        flat = x[mask]
        if flat.size == 0:
            continue
        remain = max_rows - rows
        if remain <= 0:
            break
        if len(flat) > remain:
            take = np.linspace(0, len(flat) - 1, remain, dtype=np.int64)
            flat = flat[take]
        buckets.append(flat.astype(np.float32))
        rows += len(flat)
    if not buckets:
        raise RuntimeError("fit_scaler 没有可用真实 bar")
    flat = np.concatenate(buckets, axis=0)
    median = np.zeros(CFG.D_IN, dtype=np.float32)
    scale = np.ones(CFG.D_IN, dtype=np.float32)
    lower = np.zeros(CFG.D_IN, dtype=np.float32)
    upper = np.ones(CFG.D_IN, dtype=np.float32)
    for j in range(CFG.D_IN):
        if j in CFG.BINARY_FEATURE_INDICES:
            median[j], scale[j], lower[j], upper[j] = 0.0, 1.0, 0.0, 1.0
            continue
        v = flat[:, j]
        v = v[np.isfinite(v)]
        if len(v) == 0:
            med, mad = 0.0, 1.0
        else:
            med = float(np.median(v))
            mad = float(np.median(np.abs(v - med)))
            if not np.isfinite(mad) or mad <= 1e-8:
                std = float(np.std(v))
                mad = std / 1.4826 if std > 1e-8 else 1.0
        median[j] = med
        scale[j] = max(1.4826 * mad, 1e-6)
        lower[j] = med - CFG.MAD_K * mad
        upper[j] = med + CFG.MAD_K * mad
    return {
        "median": median.tolist(),
        "scale": scale.tolist(),
        "lower": lower.tolist(),
        "upper": upper.tolist(),
        "feature_names": list(CFG.FEATURE_NAMES),
        "mad_k": CFG.MAD_K,
    }


def synthetic_pack(*, n_dates: int = 320, n_assets: int = 8, max_bars: int = 18, seed: int = 7) -> CommodityIntradayPack:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2019-01-02", periods=n_dates).to_numpy(dtype="datetime64[D]")
    underlyings = [f"SYN{i:02d}.XSGE" for i in range(n_assets)]
    values = np.full((n_dates, n_assets, max_bars, len(RAW_FIELD_NAMES)), np.nan, dtype=np.float32)
    bar_mask = np.zeros((n_dates, n_assets, max_bars), dtype=bool)
    close = np.full((n_dates, n_assets), np.nan, dtype=np.float32)
    raw_close = np.full((n_dates, n_assets), np.nan, dtype=np.float32)
    adj_factor = np.ones((n_dates, n_assets), dtype=np.float32)
    main_changed = rng.random((n_dates, n_assets)) < 0.03
    base = 100.0 + np.cumsum(rng.normal(0, 0.4, size=(n_dates, n_assets)), axis=0)
    for t in range(n_dates):
        for a in range(n_assets):
            n_bars = int(rng.integers(max(6, max_bars // 2), max_bars + 1))
            last = base[t, a]
            intraday = last + np.cumsum(rng.normal(0, 0.08, size=n_bars))
            o = np.r_[last, intraday[:-1]]
            c = intraday
            h = np.maximum(o, c) + np.abs(rng.normal(0, 0.03, size=n_bars))
            l = np.minimum(o, c) - np.abs(rng.normal(0, 0.03, size=n_bars))
            avg = (o + h + l + c) / 4.0
            vol = rng.lognormal(mean=7.0, sigma=0.4, size=n_bars)
            oi = rng.lognormal(mean=9.0, sigma=0.3, size=n_bars)
            spread_next = rng.normal(0.0, 0.01, size=n_bars)
            spread_oi2 = rng.normal(0.0, 0.012, size=n_bars)
            valid_next = rng.random(n_bars) > 0.1
            valid_oi2 = rng.random(n_bars) > 0.1
            values[t, a, :n_bars, :] = np.stack(
                [
                    o,
                    h,
                    l,
                    c,
                    avg,
                    vol,
                    oi,
                    spread_next,
                    valid_next.astype(float),
                    spread_oi2,
                    valid_oi2.astype(float),
                ],
                axis=-1,
            )
            bar_mask[t, a, :n_bars] = True
            close[t, a] = float(c[-1])
            raw_close[t, a] = float(c[-1])
    meta = {
        "source": "synthetic",
        "bar_size_minutes": CFG.BAR_SIZE_MINUTES,
        "lookback_days": CFG.LOOKBACK_DAYS,
        "horizon_days": CFG.HORIZON_DAYS,
        "price_adjustment": "synthetic adjusted close equals raw close",
    }
    return CommodityIntradayPack(
        dates=dates,
        underlyings=underlyings,
        values=values,
        bar_mask=bar_mask,
        close=close,
        raw_close=raw_close,
        adj_factor=adj_factor,
        main_changed=main_changed,
        meta=meta,
    )
