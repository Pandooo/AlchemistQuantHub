"""抽查: 平台 score (FactorRunner) vs FAA 脚本口径 (h2l_der_factor_common.run L112-133) 直接从第一层日频值复算。

FAA 口径: 窗口 = 截至 T 的最近 20 个交易日 (交易日历 = 第一层有文件的日子), pivot 后 rolling(20, min_periods=10).mean()/.std();
本地第一层缺时段日已在 matrix 层置空, 这里同样置空后比较 (置空是 SPEC §11.2 的有意差别)。

    .venv/bin/python3 factor/panyue/tonglian_factors/exploration/check_h2l_score.py --round r2
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
RAW = ROOT / ".data/raw/derived/cn_eq_stock_l2_minute_der"
CASES = [("MIN_IRET_SKEW_AVE", "ISKEW_MIN", "r20m"), ("MIN_IRET_SKEW_STD", "ISKEW_MIN", "r20s"),
         ("RSJ_RATIO", "RSJ_RATIO", "r20m"), ("INT_RET", "RET_INTRADAY", "r20m"), ("MIN_RET_STD_STD", "RVOL", "r20s")]
DATES = ["2021-06-30", "2025-06-30", "2025-10-20"]          # 2025-10-20 的窗口含 2025-09-30 (两市缺时段, 置空)


def faa_value(der: str, tr: str, day: pd.Timestamp, gaps: pd.DataFrame) -> pd.Series:
    cal = sorted(pd.Timestamp(p.stem) for p in RAW.glob("*.parquet"))
    win = [d for d in cal if d <= day][-20:]
    frames = []
    for d in win:
        x = pd.read_parquet(RAW / f"{d:%Y%m%d}.parquet", columns=["thscode", der])
        bad = gaps[(gaps["date"] == d) & gaps["gap"]]["mkt"].tolist()
        x = x[~x["thscode"].str[-2:].map({"SH": ".XSHG", "SZ": ".XSHE"}).isin(bad)]
        frames.append(x.assign(d=d))
    hist = pd.concat(frames).dropna(subset=[der]).replace([np.inf, -np.inf], np.nan).dropna(subset=[der])
    mat = hist.pivot(index="d", columns="thscode", values=der).reindex(win)
    roll = mat.rolling(20, min_periods=10)
    v = (roll.mean() if tr == "r20m" else roll.std()).loc[day].dropna()
    v.index = v.index.str[:6] + v.index.str[-2:].map({"SH": ".XSHG", "SZ": ".XSHE"})
    return v


def gap_table() -> pd.DataFrame:
    """与 matrix 层同一判据 (分钟成交量 ÷ 米筐日成交量 < 邻近中位 0.9 倍)。"""
    from matrix.ugreen.tonglian_h2l_der import GAP_RATIO, GAP_WINDOW
    from quant_core.matrix import MatrixAdapter
    import json
    rows = []
    for p in sorted(RAW.glob("*.qc.json")):
        q = json.loads(p.read_text())
        for m, v in q["markets"].items():
            rows.append({"date": pd.Timestamp(q["date"]), "mkt": {"SH": ".XSHG", "SZ": ".XSHE"}[m], "vol": v["vol_sum"]})
    g = pd.DataFrame(rows)
    dv = MatrixAdapter().get_matrix("ricequant_cn_eq_stock_quote_1d_volume", start="2020-01-01", end="2026-10-31")
    if isinstance(dv.index, pd.MultiIndex):
        dv.index = dv.index.get_level_values(-1)
    for suf in (".XSHG", ".XSHE"):
        tot = dv[[c for c in dv.columns if c.endswith(suf)]].sum(1)
        g.loc[g.mkt == suf, "dv"] = g.loc[g.mkt == suf, "date"].map(tot).values
    g["r"] = g["vol"] / g["dv"]
    g = g.sort_values(["mkt", "date"])
    g["ref"] = g.groupby("mkt")["r"].transform(lambda s: s.rolling(GAP_WINDOW, center=True, min_periods=3).median())
    g["gap"] = g["r"] < GAP_RATIO * g["ref"]
    return g


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--round", default="r2")
    a = ap.parse_args()
    rd = Path(__file__).resolve().parents[1] / "rounds" / a.round / "factors"
    gaps = gap_table()
    print("缺时段 (日, 市场):", [(f"{d:%Y-%m-%d}", m) for d, m in gaps.loc[gaps.gap, ["date", "mkt"]].values])
    out = []
    for code, der, tr in CASES:
        sc = pd.read_parquet(rd / code / "score.parquet")
        sc.index = pd.to_datetime(sc.index)
        for ds in DATES:
            d = pd.Timestamp(ds)
            ref = faa_value(der, tr, d, gaps)
            got = sc.loc[d].dropna() if d in sc.index else pd.Series(dtype=float)
            j = pd.concat([ref, got], axis=1, keys=["faa", "platform"]).dropna()
            out.append({"因子": code, "日期": ds, "FAA口径股票数": len(ref), "平台股票数": len(got), "两边都有": len(j),
                        "最大绝对差": float((j.faa - j.platform).abs().max()) if len(j) else np.nan,
                        "只在一边": len(ref.index.symmetric_difference(got.index))})
    print(pd.DataFrame(out).to_string(index=False))


if __name__ == "__main__":
    main()
