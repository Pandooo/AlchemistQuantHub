"""未破列的价值筛选: 直接拿通联真值算预测力, 没预测力的按收录规则记「不收录」, 不再花时间反推 (用户 2026-11-23 裁定)。

口径 (P13 时点): 真值日 T 收盘出信号 → T+1 收盘建仓 → 持有 h 个交易日 (h = 5 / 20), 收益用后复权收盘价;
每个真值日算截面秩 IC (股票数 > 300), 再按「月」聚合 (同月内各日持有期重叠, 不能当独立样本): 月均 IC → 跨月均值 / 标准差 / t / 正月占比。
判定 [假设, 本项目口径]: |跨月均值| ≥ 0.02 且 |t| ≥ 2 (h = 5 或 20 任一满足) = 有预测力; 否则不收录。

    .venv/bin/python3 factor/panyue/tonglian_factors/exploration/truth_ic_screen.py --cols A,B,C [--out rounds/r6/align/truth_ic_screen.csv]
    缺省 --cols 读 rounds/r6/align/crack_*.csv 里 status = todo 的列。
"""
from __future__ import annotations

import argparse
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))
TRUTH = ROOT / ".data/tmp/tonglian_truth"
warnings.filterwarnings("ignore")


def truth(col: str) -> pd.DataFrame:
    import pyarrow.parquet as pq

    # DER 表优先, 再竞价表, 最后 H2L 表 (H2L 与 DER 有同名列, 以 DER 为准; 纯 H2L 名如 SECTVAL_KURT 落到 H2L 表)
    tabs = (sorted(TRUTH.glob("HF_DAILY_DER_TABLE_*.parquet")) + [TRUTH / "HF_DAILY_AUCTION_TABLE.parquet"]
            + sorted(TRUTH.glob("EQU_H2L_FACTOR_T*.parquet")))
    c = col.removeprefix("AUC_")
    for p in tabs:
        if c in pq.ParquetFile(p).schema_arrow.names:
            df = pd.read_parquet(p, columns=["date", "symbol", c])
            df["date"] = pd.to_datetime(df["date"])
            return df[df.date >= "2020-01-01"].pivot_table(index="date", columns="symbol", values=c, aggfunc="last")
    raise KeyError(col)


def main() -> None:
    from quant_core.matrix import MatrixAdapter

    ap = argparse.ArgumentParser()
    ap.add_argument("--cols", default="")
    ap.add_argument("--out", default=str(HERE.parent / "rounds/r6/align/truth_ic_screen.csv"))
    a = ap.parse_args()
    if a.cols:
        cols = a.cols.split(",")
    else:
        cols = []
        for f in sorted((HERE.parent / "rounds/r6/align").glob("crack_*.csv")):
            x = pd.read_csv(f, on_bad_lines="skip")
            cols += x[x.status == "todo"].col.tolist()
    px = MatrixAdapter().get_matrix("ricequant_cn_eq_stock_quote_1d_close_adj", start="2019-12-01", end="2025-06-30", warn_stale=False)
    if isinstance(px.index, pd.MultiIndex):
        px = px.groupby(level=-1).last()
    px.index = pd.to_datetime(px.index)
    rows = []
    for col in cols:
        try:
            t = truth(col)
        except KeyError:
            rows.append({"col": col, "note": "真值中无此列"})
            continue
        r = {"col": col, "days": len(t)}
        for h in (5, 20):
            ics = {}
            for d in t.index:
                i = px.index.searchsorted(d)
                if i + 1 + h >= len(px.index) or px.index[i] != d:
                    continue
                fwd = px.iloc[i + 1 + h] / px.iloc[i + 1] - 1
                x = t.loc[d].reindex(fwd.index)
                m = x.notna() & fwd.notna() & np.isfinite(x)
                if m.sum() > 300:
                    ics[d] = x[m].rank().corr(fwd[m].rank())
            s = pd.Series(ics)
            mon = s.groupby(s.index.to_period("M")).mean()
            r[f"ic{h}"] = round(float(mon.mean()), 4)
            r[f"t{h}"] = round(float(mon.mean() / (mon.std(ddof=1) / np.sqrt(len(mon)))), 2) if len(mon) > 2 else np.nan
            r[f"pos{h}"] = round(float((np.sign(mon) == np.sign(mon.mean())).mean()), 2)
            r[f"months{h}"] = len(mon)
        r["predictive"] = any(abs(r.get(f"ic{h}", 0)) >= 0.02 and abs(r.get(f"t{h}", 0)) >= 2 for h in (5, 20))
        rows.append(r)
        print(r, flush=True)
    out = pd.DataFrame(rows)
    out.to_csv(a.out, index=False)
    print(out.to_string(index=False))
    print("写出", a.out)


if __name__ == "__main__":
    main()
