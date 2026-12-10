"""第二层逐笔 / 快照 / 竞价类 DER (data/pipeline/sources/ugreen/l2_cagg/der.py) 对通联真值核对 → rounds/r6/align/der_l2c_vs_truth.csv。

只用第一层已完整 (快照 + 逐笔) 的真值日; 每列逐日截面秩相关, 报中位 / 最小 / 天数。0/1 标记列报逐值命中率。
    .venv/bin/python3 factor/panyue/tonglian_factors/exploration/der_l2c_align.py [--max-days 40]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from data.pipeline.sources.ugreen.l2_cagg import der  # noqa: E402
from data.pipeline.sources.ugreen.l2_cagg.build import FLOW_SETS, SNAP_SETS, done  # noqa: E402
from der_lab import TRUTH  # noqa: E402

FLAGS = {"STAGE_ONE_UP_LIMIT", "STAGE_ONE_DOWN_LIMIT", "UP_LIMIT", "DOWN_LIMIT"}


def truth_frame(cols: list[str]) -> pd.DataFrame:
    import pyarrow.parquet as pq

    out = []
    tabs = sorted(TRUTH.glob("HF_DAILY_DER_TABLE_*.parquet")) + [TRUTH / "HF_DAILY_AUCTION_TABLE.parquet"]
    left = set(cols)
    for p in tabs:
        names = pq.ParquetFile(p).schema_arrow.names
        ren = {"VOLUME_RATIO": "VOLUME_RATIO_AUCTION"} if p.name == "HF_DAILY_AUCTION_TABLE.parquet" else {}   # 竞价表 VOLUME_RATIO 与 T7 同名, 字典叫 VOLUME_RATIO_AUCTION
        have = [c for c in names if ren.get(c, c) in left]
        if have:
            out.append(pd.read_parquet(p, columns=["date", "symbol", *have]).rename(columns=ren).set_index(["date", "symbol"]))
            left -= {ren.get(c, c) for c in have}
    return pd.concat(out, axis=1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-days", type=int, default=60)
    x = ap.parse_args()
    cols = list(der.STATUS)
    tr = truth_frame(cols + list(der.ALIAS))
    days = sorted({d.strftime("%Y%m%d") for d in tr.index.get_level_values(0)})
    days = [d for d in days if done(d, SNAP_SETS) and done(d, FLOW_SETS)][: x.max_days]
    print("可核对真值日", len(days), days[:3], "...", flush=True)
    rows = []
    res = {c: [] for c in cols + list(der.ALIAS)}
    for d in days:
        loc = der.compute(d).set_index("symbol")
        t = tr.loc[pd.Timestamp(d)]
        for c in res:
            src, sign = der.ALIAS.get(c, (c, 1))
            if src not in loc.columns or c not in t.columns:
                continue
            xx, yy = sign * loc[src].reindex(t.index), t[c]
            m = xx.notna() & yy.notna()
            if m.sum() < 50:
                continue
            v = (np.abs(xx[m] - yy[m]) < 1e-9).mean() if c in FLAGS else xx[m].rank().corr(yy[m].rank())
            res[c].append((v, int(m.sum()), int(yy.notna().sum())))
    for c, r in res.items():
        if r:
            a = np.array([z[0] for z in r])
            st = der.STATUS.get(der.ALIAS.get(c, (c, 1))[0], ("", np.nan))
            rows.append({"col": c, "status": st[0], "lab": st[1],
                         "median": np.nanmedian(a), "min": np.nanmin(a), "days": len(r), "cover": sum(z[1] for z in r) / max(1, sum(z[2] for z in r))})
    df = pd.DataFrame(rows).sort_values("median")
    out = HERE.parent / "rounds/r6/align/der_l2c_vs_truth.csv"
    df.to_csv(out, index=False)
    pd.set_option("display.width", 200)
    print(df.to_string(index=False, float_format=lambda v: f"{v:.4f}"))


if __name__ == "__main__":
    main()
