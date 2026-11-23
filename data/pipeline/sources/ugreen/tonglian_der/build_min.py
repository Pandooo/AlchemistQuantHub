"""cn_eq_stock_tonglian_der_min — 通联 DER 分钟线类日频特征 (公式见 formulas_min.py)。

输入 (全部本地米筐 raw, 不读 NAS):
  - 1 分钟线 `.data/raw/ricequant/cn_cs_quote_1m/<年>.parquet` (09:31..15:00 共 240 根; 首根含开盘集合竞价, 末根 = 收盘集合竞价)
  - 日线 `cn_cs_quote_1d` (开收高低 / 前收 / 成交量额; 昨日成交量取上一交易日)
  - 流通 A 股 `cn_cs_shares_1d.circulation_a` (按时点向前沿用)
  - 开盘集合竞价 `cn_cs_open_auction` (volume / total_turnover)
输出: `.data/raw/derived/cn_eq_stock_tonglian_der_min/<yyyymmdd>.parquet` (symbol + 各 DER 列, 米筐代码转 XSHG / XSHE)
"""
from __future__ import annotations

import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from data.pipeline.sources.ugreen.tonglian_der.formulas_min import FORMULAS

PROJECT_ROOT = Path(__file__).resolve().parents[5]
DATASET = "cn_eq_stock_tonglian_der_min"
OUT_DIR = PROJECT_ROOT / ".data" / "raw" / "derived" / DATASET
RQ = PROJECT_ROOT / ".data" / "raw" / "ricequant"
FIRST_DAY = "2020-01-02"
DAILY = ["open", "close", "high", "low", "prev_close", "volume", "total_turnover"]


def _sym(s: pd.Series) -> pd.Series:
    return s.str.replace(".SZ", ".XSHE", regex=False).str.replace(".SH", ".XSHG", regex=False)


def trading_days(start: str, end: str) -> list[pd.Timestamp]:
    import duckdb

    con = duckdb.connect()
    days = set()
    for y in range(pd.Timestamp(start).year, pd.Timestamp(end).year + 1):
        f = RQ / "cn_cs_quote_1d" / f"{y}.parquet"
        if f.exists():
            days |= {pd.Timestamp(x[0]) for x in con.execute(
                f"SELECT DISTINCT date FROM '{f}' WHERE date BETWEEN '{start}' AND '{end}'").fetchall()}
    con.close()
    return sorted(days)


def local_days() -> set[str]:
    return {p.stem for p in OUT_DIR.glob("*.parquet")}


def _daily_ctx(days: list[pd.Timestamp]) -> dict[pd.Timestamp, pd.DataFrame]:
    """日线 / 昨日量 / 股本 / 开盘竞价 → {日: DataFrame(index=symbol)}。"""
    d0, d1 = days[0], days[-1]
    q = pd.concat([pd.read_parquet(RQ / "cn_cs_quote_1d" / f"{y}.parquet", columns=["date", "secu_code", *DAILY])
                   for y in range(d0.year - 1, d1.year + 1) if (RQ / "cn_cs_quote_1d" / f"{y}.parquet").exists()])
    q = q[(q["date"] >= d0 - pd.Timedelta(days=40)) & (q["date"] <= d1)]
    q["symbol"] = _sym(q["secu_code"])
    q = q.sort_values(["symbol", "date"])
    q["prev_volume"] = q.groupby("symbol")["volume"].shift(1)
    q["prev_turnover"] = q.groupby("symbol")["total_turnover"].shift(1)
    sh = pd.concat([pd.read_parquet(RQ / "cn_cs_shares_1d" / f"{y}.parquet", columns=["date", "secu_code", "circulation_a"])
                    for y in range(d0.year - 2, d1.year + 1) if (RQ / "cn_cs_shares_1d" / f"{y}.parquet").exists()])
    sh["symbol"] = _sym(sh["secu_code"])
    sh = sh[sh["date"] <= d1].sort_values("date")
    oa = pd.concat([pd.read_parquet(RQ / "cn_cs_open_auction" / f"{y}.parquet", columns=["date", "secu_code", "volume", "total_turnover"])
                    for y in range(d0.year, d1.year + 1) if (RQ / "cn_cs_open_auction" / f"{y}.parquet").exists()])
    oa["day"] = oa["date"].dt.normalize()
    oa["symbol"] = _sym(oa["secu_code"])
    out = {}
    for day in days:
        x = q[q["date"] == day].set_index("symbol")[[*DAILY, "prev_volume", "prev_turnover"]]
        s = sh[sh["date"] <= day].groupby("symbol")["circulation_a"].last().rename("shares_circulation_a")
        a = oa[oa["day"] == day].groupby("symbol")[["volume", "total_turnover"]].last().rename(columns={"volume": "oa_v", "total_turnover": "oa_a"})
        out[day] = x.join(s, how="left").join(a, how="left")
    return out


def month_bars(y: int, m: int):
    """一个自然月的米筐 1 分钟线 → 逐日 DataFrame (已按 symbol, datetime 排序)。"""
    import duckdb

    f = RQ / "cn_cs_quote_1m" / f"{y}.parquet"
    a = pd.Timestamp(y, m, 1)
    b = a + pd.offsets.MonthBegin(1)
    con = duckdb.connect()
    con.execute("SET threads=4")
    con.execute("SET memory_limit='4GB'")
    df = con.execute(f"""
        SELECT secu_code, datetime, open, high, low, close, volume, total_turnover, num_trades FROM '{f}'
        WHERE datetime >= '{a:%Y-%m-%d}' AND datetime < '{b:%Y-%m-%d}' ORDER BY secu_code, datetime""").df()
    con.close()
    df["day"] = df["datetime"].dt.normalize()
    return {day: g for day, g in df.groupby("day")}


def day_inputs(bars: pd.DataFrame, ctx: pd.DataFrame) -> dict:
    """单日分钟线 + 日线上下文 → 公式输入 d (标的 × 240 数组)。"""
    bars = bars.assign(symbol=_sym(bars["secu_code"]))
    bars = bars[bars["symbol"].str.contains(r"\.X", regex=True)]
    hm = bars["datetime"].dt.hour * 60 + bars["datetime"].dt.minute
    k = np.where(hm <= 690, hm - 571, hm - 661)
    ok = (k >= 0) & (k < 240)
    bars, k = bars[ok], k[ok]
    idx = pd.Index(np.sort(bars["symbol"].unique()))
    si = idx.get_indexer(bars["symbol"])
    d = {"symbols": idx}
    for src, key in (("open", "o"), ("high", "h"), ("low", "l"), ("close", "c"), ("volume", "v"), ("total_turnover", "a"), ("num_trades", "n")):
        arr = np.full((len(idx), 240), np.nan)
        arr[si, k] = bars[src].to_numpy(float)
        d[key] = arr
    ctx = ctx.reindex(idx)
    for c in ctx.columns:
        d[c] = ctx[c].to_numpy(float)
    return d


def compute_day(d: dict) -> pd.DataFrame:
    out = {"symbol": d["symbols"]}
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        for col, (_, _, fn) in FORMULAS.items():
            if fn is None:
                continue
            v = np.asarray(fn(d), dtype=float)
            out[col] = np.where(np.isfinite(v), v, np.nan)
    return pd.DataFrame(out)


def compute_cols(d: dict, cols) -> pd.DataFrame:
    out = {"symbol": d["symbols"]}
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        for col in cols:
            v = np.asarray(FORMULAS[col][2](d), dtype=float)
            out[col] = np.where(np.isfinite(v), v, np.nan)
    return pd.DataFrame(out)


def _extended(p: Path, cols) -> bool:
    import pyarrow.parquet as pq

    have = set(pq.ParquetFile(p).schema_arrow.names)
    return all(c in have for c in cols if c != "INTRADAY_MOMENTUM")   # 日内动量是改口径 (原有列), 以其余新列是否齐全判定


def extend_month(y: int, m: int, cols=None, write: bool = True, days: list | None = None) -> dict:
    """原地扩列 (列 append): 逐日读已有产出 + 只算 cols + 按 symbol 横向拼 (同名列以新值替换) + 临时文件原子替换。
    已含全部新列的天跳过 (可续跑); 中途停机只是部分日子有新列, 旧列原样保留。write=False 时只返回拼好的表 (核对用)。"""
    from data.pipeline.sources.ugreen.tonglian_der.formulas_min import C_GROUP_NEW

    cols = tuple(cols or C_GROUP_NEW)
    t0 = time.time()
    month_days = [d for d in trading_days(f"{y}-{m:02d}-01", f"{(pd.Timestamp(y, m, 1) + pd.offsets.MonthEnd(0)):%Y-%m-%d}")]
    if days is not None:
        month_days = [d for d in month_days if f"{d:%Y%m%d}" in days]
    todo = [d for d in month_days if (OUT_DIR / f"{d:%Y%m%d}.parquet").exists()
            and (not write or not _extended(OUT_DIR / f"{d:%Y%m%d}.parquet", cols))]
    if not todo:
        return {"month": f"{y}-{m:02d}", "done": 0, "skip": len(month_days)}
    bars = month_bars(y, m)
    ctx = _daily_ctx(todo)
    t1 = time.time()
    n, out = 0, {}
    for day in todo:
        if day not in bars:
            continue
        p = OUT_DIR / f"{day:%Y%m%d}.parquet"
        old = pd.read_parquet(p)
        new = compute_cols(day_inputs(bars[day], ctx[day]), cols)
        merged = old.drop(columns=[c for c in cols if c in old.columns]).merge(new, on="symbol", how="left")
        if len(merged) != len(old):
            raise RuntimeError(f"{day:%Y%m%d} 扩列后行数 {len(merged)} ≠ 原 {len(old)}")
        if not write:
            out[f"{day:%Y%m%d}"] = merged
            continue
        tmp = OUT_DIR / f".{day:%Y%m%d}.parquet.tmp"
        merged.to_parquet(tmp, index=False)
        tmp.replace(p)
        n += 1
    if not write:
        return out
    return {"month": f"{y}-{m:02d}", "done": n, "read_sec": round(t1 - t0, 1), "calc_sec": round(time.time() - t1, 1)}


def build_month(y: int, m: int, overwrite: bool = False, start: str = FIRST_DAY, end: str = "2099-12-31") -> dict:
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    days_all = [d for d in trading_days(f"{y}-{m:02d}-01", f"{(pd.Timestamp(y, m, 1) + pd.offsets.MonthEnd(0)):%Y-%m-%d}")
                if pd.Timestamp(start) <= d <= pd.Timestamp(end)]
    todo = [d for d in days_all if overwrite or f"{d:%Y%m%d}" not in local_days()]
    if not todo:
        return {"month": f"{y}-{m:02d}", "done": 0, "skip": len(days_all)}
    bars = month_bars(y, m)
    ctx = _daily_ctx(todo)
    t1 = time.time()
    n = 0
    for day in todo:
        if day not in bars:
            continue
        df = compute_day(day_inputs(bars[day], ctx[day]))
        tmp = OUT_DIR / f".{day:%Y%m%d}.parquet.tmp"
        df.to_parquet(tmp, index=False)
        tmp.replace(OUT_DIR / f"{day:%Y%m%d}.parquet")
        n += 1
    return {"month": f"{y}-{m:02d}", "done": n, "read_sec": round(t1 - t0, 1), "calc_sec": round(time.time() - t1, 1)}
