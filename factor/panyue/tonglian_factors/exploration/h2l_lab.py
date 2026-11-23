"""H2L 实验台: 2020 年后 10 个采样月逐日算候选日值 (米筐 1 分钟线, 与管线 build_min 同输入), 滚动后对 H2L 真值。

用法:
    from h2l_lab import run_pass, evaluate
    vals = run_pass({"name": fn(d) -> array}, tag="batch1")     # 一次算完所有候选日值, 缓存 .data/tmp/tonglian_lab/h2l_<tag>.parquet
    evaluate(vals, "MOVP", ["name1", "name2"], windows=(20,), stats=("mean", "std"))
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from data.pipeline.sources.ugreen.tonglian_der import build_min as BM  # noqa: E402

LAB = ROOT / ".data/tmp/tonglian_lab"
TRUTH = ROOT / ".data/tmp/tonglian_truth"
MONTHS = [(2020, 1), (2020, 11), (2021, 3), (2022, 5), (2022, 7), (2023, 1), (2024, 5), (2024, 6), (2024, 9), (2025, 3)]


def _months_needed():
    """采样月 + 前一个月 (滚动窗口要用到采样月之前的交易日)。"""
    out = set()
    for y, m in MONTHS:
        out.add((y, m))
        p = pd.Timestamp(y, m, 1) - pd.offsets.MonthBegin(1)
        out.add((p.year, p.month))
    return sorted(out)


def run_pass(cands: dict, tag: str, overwrite: bool = False) -> pd.DataFrame:
    f = LAB / f"h2l_{tag}.parquet"
    if f.exists() and not overwrite:
        return pd.read_parquet(f)
    rows = []
    for y, m in _months_needed():
        bars = BM.month_bars(y, m)
        days = sorted(bars)
        ctx = BM._daily_ctx(days)
        for day in days:
            d = BM.day_inputs(bars[day], ctx[day])
            out = {"date": day, "symbol": d["symbols"]}
            with warnings.catch_warnings(), np.errstate(all="ignore"):
                warnings.simplefilter("ignore")
                for k, fn in cands.items():
                    try:
                        v = np.asarray(fn(d), dtype=float)
                        out[k] = np.where(np.isfinite(v), v, np.nan)
                    except Exception as e:  # noqa: BLE001
                        print("候选出错", k, e)
                        out[k] = np.nan
            rows.append(pd.DataFrame(out))
        print("ok", y, m, flush=True)
    df = pd.concat(rows, ignore_index=True)
    df.to_parquet(f, index=False)
    return df


_truth = {}


def truth(col: str) -> pd.DataFrame:
    if col not in _truth:
        import pyarrow.parquet as pq

        for p in sorted(TRUTH.glob("EQU_H2L_FACTOR_T*.parquet")):
            if col in pq.ParquetFile(p).schema_arrow.names:
                t = pd.read_parquet(p, columns=["date", "symbol", col])
                _truth[col] = t[t["date"] >= "2020-01-01"].pivot_table(index="date", columns="symbol", values=col, aggfunc="last")
                break
    return _truth[col]


def evaluate(vals: pd.DataFrame, col: str, names: list[str], windows=(20,), stats=("mean", "std"), min_frac=0.5, top=5, show=True):
    y = truth(col)
    res = []
    for nm in names:
        w = vals.pivot_table(index="date", columns="symbol", values=nm, aggfunc="last").sort_index()
        for win in windows:
            r = w.rolling(win, min_periods=max(2, int(win * min_frac)))
            for st in stats:
                x = getattr(r, st)()
                sps = []
                for d in y.index.intersection(x.index):
                    j = pd.concat([x.loc[d].rename("a"), y.loc[d].rename("b")], axis=1).dropna()
                    if len(j) > 200:
                        sps.append(j.a.rank().corr(j.b.rank()))
                if sps:
                    s = np.array(sps)
                    res.append((round(float(np.median(np.abs(s))), 4), int(np.sign(np.median(s))), f"{nm}|{st}{win}", len(s)))
    res.sort(key=lambda z: -z[0])
    if show:
        print(col, res[:top], flush=True)
    return res
