"""行情加载: 只经 MatrixAdapter 读 AQH matrix (只读), 统一成 asset_key → 日线 OHLC。

数据合约 (SPEC §4):
- 美股个股: fmp_us_acs_eod_clean_1d_{open,high,low,close} × split_adj_factor (拆股复权, 不含分红)
  —— 池层 *_mdl_* 依赖 gild 校验 (gild 手工导出只到 2026-09-02, 无法追加), 研究标的均为大盘股,
  clean 与 mdl 在重叠期的一致性见 SPEC §4 核对记录。
- 全球指数 / 美元指数: fmp_global_benchmark_eod_1d_*
- 贵金属 / 能源 / 外汇 / 加密 / 韩港个股: fmp_global_multiasset_eod_1d_* (2026-11-16 新建)
- A 股指数: ricequant_cn_indx_quote_1d_close (只有收盘价, OHLC 均以收盘价代替)

时点 (SPEC §3.1): 每类资产给出 bar 的开/收盘 UTC 偏移, 用于把北京时间发帖映射到
「发帖时已收盘的最后一根 bar (T0)」与「发帖后第一根完整 bar」。
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from quant_core.matrix.matrix_query import MatrixAdapter  # noqa: E402

DATA_END = pd.Timestamp("2026-11-13")  # 统一截止: 多资产 11-16 的 bar 为盘中快照, 一律截掉


@dataclass(frozen=True)
class Session:
    open_h: float   # bar 开盘距 bar 日期 00:00 UTC 的小时数 (可为负: 期货前一日晚间开盘)
    close_h: float  # bar 收盘距 bar 日期 00:00 UTC 的小时数


SESSIONS = {
    "us": Session(14.5, 21.0),        # 美东 9:30/16:00 (取夏令时晚值, 偏保守)
    "fx": Session(0.0, 24.0),         # FMP 外汇/现货贵金属: 按 UTC 自然日
    "fut": Session(-1.0, 22.0),       # CME: 前一日 23:00 UTC ~ 当日 22:00 UTC
    "crypto": Session(0.0, 24.0),
    "kr": Session(0.0, 6.5),
    "hk": Session(1.5, 8.0),
    "cn": Session(1.5, 7.0),
}

US_STOCKS = [
    "NVDA", "AAPL", "TSLA", "MSFT", "GOOGL", "AMZN", "META", "INTC", "AMD", "MU", "SNDK", "AVGO", "TSM",
    "ASML", "ORCL", "IBM", "DELL", "MSTR", "CRCL", "PLTR", "NBIS", "LITE", "BE", "GLW", "MP", "SMCI",
    "MRVL", "ZM", "TEM", "LLY", "COIN", "CRWV", "ISRG", "GILD", "MRNA",
]
BENCH = {"^GSPC": "^GSPC", "^IXIC": "^IXIC", "^NDX": "^NDX", "^DJI": "^DJI", "^SOX": "^SOX",
         "^KS11": "^KS11", "^N225": "^N225", "^HSI": "^HSI", "DXY": "DX-Y.NYB"}
MULTI = {"XAUUSD": "fx", "XAGUSD": "fx", "USDCNH": "fx", "USDJPY": "fx", "GCUSD": "fut", "SIUSD": "fut",
         "CLUSD": "fut", "BZUSD": "fut", "HGUSD": "fut", "BTCUSD": "crypto", "ETHUSD": "crypto",
         "000660.KS": "kr", "005930.KS": "kr", "0700.HK": "hk", "1810.HK": "hk", "9988.HK": "hk",
         # 美股 ADR (us_acs 池外, 收在 global_multiasset_eod)
         "ASML": "us", "TSM": "us", "ARM": "us", "NBIS": "us", "NVO": "us", "BIDU": "us", "PDD": "us", "BABA": "us"}
CN_INDEX = ["000001.SH", "000688.SH", "399006.SZ", "000300.SH", "000016.SH", "000905.SH"]

# 博主代称: 「指数」= BTC 且点位按 BTC/10 书写 → 评估时价位 ×10 (见 SPEC §2.6)
BLOGGER_SCALE = {"BTCUSD": 10.0}


def session_of(asset: str) -> str:
    if asset in MULTI:
        return MULTI[asset]
    if asset in CN_INDEX:
        return "cn"
    return "us"


@lru_cache(maxsize=1)
def _ma() -> MatrixAdapter:
    return MatrixAdapter()


def _load(prefix: str, fields: tuple[str, ...], cols: list[str]) -> dict[str, pd.DataFrame]:
    out = {}
    for f in fields:
        df = _ma().get_matrix(f"{prefix}_{f}", columns=cols, start="2009-01-01", warn_stale=False)
        if isinstance(df.index, pd.MultiIndex):
            df = df.groupby(level=-1).last()
        df.index = pd.DatetimeIndex(df.index).normalize()
        out[f] = df.loc[:DATA_END]
    return out


def _stack(frames: dict[str, pd.DataFrame], code_map: dict[str, str]) -> dict[str, pd.DataFrame]:
    res = {}
    for key, col in code_map.items():
        if col not in frames["close"].columns:
            continue
        d = pd.DataFrame({f: frames[f][col] for f in ("open", "high", "low", "close") if f in frames})
        for f in ("open", "high", "low"):
            if f not in d:
                d[f] = d["close"]
        d = d.dropna(subset=["close"])
        # 坏 bar 已被 matrix 隔离为 NaN; 缺 high/low 的 bar 用 open/close 包络补, 不改 close
        d["high"] = d[["high", "open", "close"]].max(axis=1)
        d["low"] = d[["low", "open", "close"]].min(axis=1)
        res[key] = d[["open", "high", "low", "close"]].astype("float64")
    return res


def align_split_factor(fac: pd.Series, close: pd.Series, window: int = 3) -> pd.Series:
    """clean 链 split_adj_factor 的跳变日常比名义价真实跳空晚 1~2 天 (2026-11-16 实测: NVDA 2024-06、
    AAPL 2014-06、TSLA 2020-08、AMZN 2022-06、AVGO 2024-07、MSTR 2024-08、SMCI 2024-10 …),
    复权后出现一对 ±200% 假跳变。消费层修正: 把每次因子跳变挪到 [t-window, t] 内名义价比值
    最接近 1/k 的那天。平台缺陷另行处理 (SPEC §4 已知问题)。"""
    f = fac.ffill().copy()
    c = close.reindex(f.index)
    chg = f.index[(f / f.shift(1)).fillna(1.0).sub(1.0).abs() > 1e-9]
    pos = {d: i for i, d in enumerate(f.index)}
    for d in chg:
        i = pos[d]
        k = f.iloc[i] / f.iloc[i - 1]
        best, best_err = i, np.inf
        for j in range(max(1, i - window), i + 1):
            ratio = c.iloc[j] / c.iloc[j - 1]
            if np.isfinite(ratio) and ratio > 0:
                err = abs(np.log(ratio * k))
                if err < best_err:
                    best, best_err = j, err
        if best != i and best_err < 0.25:
            f.iloc[best:i] = f.iloc[i]
    return f


def load_all() -> dict[str, pd.DataFrame]:
    px: dict[str, pd.DataFrame] = {}
    # 美股: clean 名义价 × 拆股乘数 (对齐跳变日后) / 最新乘数 = 前复权 (锚最新价, 与 TradingView 一致)
    fr = _load("fmp_us_acs_eod_clean_1d", ("open", "high", "low", "close", "split_adj_factor"), US_STOCKS)
    fac = fr.pop("split_adj_factor")
    for s in fac.columns:
        if s in fr["close"].columns:
            a = align_split_factor(fac[s], fr["close"][s])
            last = a.dropna().iloc[-1] if a.notna().any() else np.nan
            fac[s] = a / last
    for f in ("open", "high", "low", "close"):
        fr[f] = fr[f] * fac.reindex_like(fr[f])
    px.update(_stack(fr, {s: s for s in US_STOCKS}))
    px.update(_stack(_load("fmp_global_benchmark_eod_1d", ("open", "high", "low", "close"), list(BENCH.values())), BENCH))
    px.update(_stack(_load("fmp_global_multiasset_eod_1d", ("open", "high", "low", "close"), list(MULTI)), {k: k for k in MULTI}))
    # 米筐 matrix 列名按 code_style 返回 XSHG/XSHE
    rq = {k: k.replace(".SH", ".XSHG").replace(".SZ", ".XSHE") for k in CN_INDEX}
    px.update(_stack(_load("ricequant_cn_indx_quote_1d", ("close",), list(rq.values())), rq))
    return px


def snapshot_path() -> Path:
    return Path(__file__).resolve().parent / "data" / "px_snapshot.parquet"


def build_snapshot() -> pd.DataFrame:
    px = load_all()
    long = pd.concat({k: v for k, v in px.items()}, names=["asset", "date"]).reset_index()
    p = snapshot_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    long.to_parquet(p, index=False)
    return long


@lru_cache(maxsize=1)
def get_px() -> dict[str, pd.DataFrame]:
    p = snapshot_path()
    long = pd.read_parquet(p) if p.exists() else build_snapshot()
    return {a: g.set_index("date")[["open", "high", "low", "close"]].sort_index() for a, g in long.groupby("asset")}


def bar_times(asset: str, dates: pd.DatetimeIndex) -> tuple[pd.DatetimeIndex, pd.DatetimeIndex]:
    s = SESSIONS[session_of(asset)]
    return dates + pd.to_timedelta(s.open_h, "h"), dates + pd.to_timedelta(s.close_h, "h")


def locate(asset: str, post_time_bj: pd.Timestamp) -> tuple[int, int]:
    """返回 (i0, i1): i0 = 发帖时已收盘的最后一根 bar (T0); i1 = 发帖后开盘的第一根 bar。"""
    df = get_px()[asset]
    t = pd.Timestamp(post_time_bj) - pd.Timedelta(hours=8)  # 北京 → UTC (naive)
    op, cl = bar_times(asset, df.index)
    i0 = int(np.searchsorted(cl.values, np.datetime64(t), side="right")) - 1
    i1 = int(np.searchsorted(op.values, np.datetime64(t), side="left"))
    return i0, i1


if __name__ == "__main__":
    long = build_snapshot()
    g = long.groupby("asset").date.agg(["min", "max", "size"])
    print(g.to_string())
