"""H2L 因子层对照: 本地 DER matrix → 20 日变换 → 对通联 H2L 真值 (2020 年后 10 个采样月) 逐日截面秩相关。

用法: .venv/bin/python3 factor/panyue/tonglian_factors/exploration/h2l_align.py [映射 csv]
  映射 csv 列: h2l, der (可为 A+B+C 组合), tf (r20m / r20s / r20m_combo)
输出 rounds/r6/align/h2l_vs_truth.csv
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[4]
PROJ = Path(__file__).resolve().parents[1]
ALIGN = PROJ / "rounds/r6/align"
TRUTH = ROOT / ".data/tmp/tonglian_truth"
PREFIXES = ["ugreen_cn_eq_stock_h2lder_1d_", "ugreen_cn_eq_stock_tlder_1d_"]
_cache: dict[str, pd.DataFrame] = {}


def der_matrix(col: str) -> pd.DataFrame | None:
    if col in _cache:
        return _cache[col]
    from quant_core.matrix import MatrixAdapter

    for pre in PREFIXES:
        name = pre + col.lower()
        if (ROOT / ".data/matrix" / name).exists() or (ROOT / ".data/matrix" / f"{name}.parquet").exists():
            m = MatrixAdapter().get_matrix(name, start="2019-10-01", end="2025-04-30", warn_stale=False)
            if isinstance(m.index, pd.MultiIndex):
                m = m.groupby(level=-1).last()
            m.index = pd.to_datetime(m.index)
            _cache[col] = m
            return m
    _cache[col] = None
    return None


def transform(m: pd.DataFrame, tf: str) -> pd.DataFrame:
    r = m.rolling(20, min_periods=10)
    return r.std() if tf.endswith("s") else r.mean()


def h2l_truth(col: str) -> pd.DataFrame:
    import pyarrow.parquet as pq

    for p in sorted(TRUTH.glob("EQU_H2L_FACTOR_T*.parquet")):
        if col in pq.ParquetFile(p).schema_arrow.names:
            df = pd.read_parquet(p, columns=["date", "symbol", col])
            df = df[df["date"] >= "2020-01-01"]
            return df.pivot_table(index="date", columns="symbol", values=col, aggfunc="last")
    raise KeyError(col)


def score(x: pd.DataFrame, y: pd.DataFrame) -> tuple[float, float, int]:
    sps = []
    for d in y.index.intersection(x.index):
        a, b = x.loc[d], y.loc[d]
        j = pd.concat([a.rename("a"), b.rename("b")], axis=1).dropna()
        if len(j) > 200:
            sps.append(j.a.rank().corr(j.b.rank()))
    if not sps:
        return np.nan, np.nan, 0
    s = np.array(sps)
    sign = np.sign(np.median(s))
    return float(np.median(np.abs(s))), float(sign), len(s)


def candidate(der: str, tf: str) -> pd.DataFrame | None:
    parts = der.split("+")
    mats = [der_matrix(p.strip()) for p in parts]
    if any(m is None for m in mats):
        return None
    base = mats[0]
    for m in mats[1:]:
        base = base.add(m, fill_value=np.nan)
    return transform(base, tf)


if __name__ == "__main__":
    mp = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else ALIGN / "h2l_der_map_from_readme.csv")
    rows = []
    for r in mp.itertuples():
        try:
            y = h2l_truth(r.h2l)
        except KeyError:
            continue
        x = candidate(r.der, r.tf)
        if x is None:
            rows.append({"h2l": r.h2l, "der": r.der, "tf": r.tf, "status": "缺 DER"})
            continue
        s, sign, n = score(x, y)
        alt = candidate(r.der, "r20s" if not r.tf.endswith("s") else "r20m")
        s2, _, _ = score(alt, y) if alt is not None else (np.nan, 0, 0)
        rows.append({"h2l": r.h2l, "der": r.der, "tf": r.tf, "abs_spearman": round(s, 4), "sign": sign, "days": n, "alt_tf_abs": round(s2, 4), "status": "ok"})
        print(rows[-1], flush=True)
    out = pd.DataFrame(rows)
    out.to_csv(ALIGN / "h2l_vs_truth.csv", index=False)
    print("写出", ALIGN / "h2l_vs_truth.csv")
