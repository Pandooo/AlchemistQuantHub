"""通联快照类 DER 公式实验台 (§13): 读第一层快照表 (cn_eq_stock_l2c_snap_*) → 候选公式对 DER 真值的截面秩相关。

    from snap_lab import S
    d = S.day("2020-11-16")        # dict: 分钟字段 (标的 × 240) + 日字段 (标的,) + auc (竞价快照长表)
    S.score("OIR", lambda d: np.nanmean(d["oir5"][:, :237], 1))
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from der_lab import ROOT, Lab  # noqa: E402

DER = ROOT / ".data/raw/derived"
DAYS = ["2020-01-14", "2020-01-21", "2020-11-16", "2020-11-25", "2021-03-02", "2021-03-05"]


def _x(s: pd.Series) -> pd.Series:
    s = s.astype(str)
    return s.str[:6] + s.str[-2:].map({"SZ": ".XSHE", "SH": ".XSHG"})


class SnapLab:
    def __init__(self, days: list[str] | None = None):
        self.days = days or DAYS
        self.lab = Lab(days=self.days)

    @lru_cache(maxsize=12)
    def day(self, day: str) -> dict:
        d8 = day.replace("-", "")
        m = pd.read_parquet(DER / "cn_eq_stock_l2c_snap_min" / f"{d8}.parquet")
        dd = pd.read_parquet(DER / "cn_eq_stock_l2c_snap_day" / f"{d8}.parquet")
        m["symbol"], dd["symbol"] = _x(m["symbol"]), _x(dd["symbol"])
        idx = pd.Index(np.sort(dd["symbol"].unique()))
        si, k = idx.get_indexer(m["symbol"]), m["k"].to_numpy()
        out = {"symbols": idx, "date": pd.Timestamp(day)}
        for c in m.columns:
            if c in ("symbol", "k"):
                continue
            a = np.full((len(idx), 240), np.nan)
            a[si, k] = m[c].to_numpy(float)
            out[c] = a
        # 还原矩: dm_s2/3/4
        out["dm_s2"], out["dm_s3"], out["dm_s4"] = out["dm_r2"] ** 2, out["dm_r3"] ** 3, out["dm_r4"] ** 4
        dd = dd.set_index("symbol").reindex(idx)
        for c in dd.columns:
            out["d_" + c] = dd[c].to_numpy(float)
        au = pd.read_parquet(DER / "cn_eq_stock_l2c_snap_auc" / f"{d8}.parquet")
        au["symbol"] = _x(au["symbol"])
        out["auc"] = au
        return out

    def score(self, col: str, fn, verbose: bool = True, days: list[str] | None = None) -> pd.DataFrame:
        t = self.lab.truth(col)
        rows = []
        for day in days or self.days:
            d = self.day(day)
            with np.errstate(all="ignore"):
                v = fn(d)
            x = v if isinstance(v, pd.Series) else pd.Series(np.asarray(v, dtype=float), index=d["symbols"])
            y = t.loc[pd.Timestamp(day)] if pd.Timestamp(day) in t.index else pd.Series(dtype=float)
            x = x.reindex(y.index)
            m = x.notna() & y.notna() & np.isfinite(x)
            n = int(m.sum())
            rows.append({"day": day, "spearman": x[m].rank().corr(y[m].rank()) if n > 50 else np.nan,
                         "pearson": x[m].corr(y[m]) if n > 50 else np.nan, "n": n, "truth_n": int(y.notna().sum()),
                         "scale": (y[m] / x[m]).replace([np.inf, -np.inf], np.nan).median() if n > 50 else np.nan})
        r = pd.DataFrame(rows)
        if verbose:
            print(f"{col:22s} sp {r.spearman.median():+.4f} (min {r.spearman.min():+.4f}) pe {r.pearson.median():+.4f} "
                  f"覆盖 {r.n.sum()}/{r.truth_n.sum()} 比例 {r.scale.median():.4g}", flush=True)
        return r


S = SnapLab()
