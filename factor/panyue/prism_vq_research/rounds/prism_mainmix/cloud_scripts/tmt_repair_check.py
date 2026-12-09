"""Consistency gate for the MIX tech three-version repair: new inference (repaired member) against the original 2026 predictions."""
import json
import sys
from pathlib import Path

import pandas as pd

R = Path(sys.argv[1])
out = Path(sys.argv[2])
SP = Path("preds/h05_l20/style6/Y2026")
report, ok = {}, True
for src in ("tmt_d", "tmt_m30", "tmt_w5"):
    rep = {}
    for s in range(5):
        o = pd.read_parquet(R / src / SP / f"s{s}.parquet").set_index(["date", "symbol"])
        n = pd.read_parquet(R / (src + "_r") / SP / f"s{s}.parquet").set_index(["date", "symbol"])
        add, rem = n.index.difference(o.index), o.index.difference(n.index)
        ok &= set(add.get_level_values(0)) == {pd.Timestamp("2026-07-09")} and len(rem) > 0 and rem.get_level_values(0).min() >= pd.Timestamp("2026-11-19")
        m = o.join(n, lsuffix="_o", rsuffix="_n", how="inner")
        early = m.index.get_level_values(0) < pd.Timestamp("2026-11-19")
        d = (m["pred_o"] - m["pred_n"]).abs()
        ok &= float(d[early].max()) <= 1e-5
        rep[f"s{s}"] = {"rows_new": len(n), "added_0709": len(add), "removed": len(rem), "shared": len(m),
                         "max_abs_diff_through_1118": float(d[early].max()), "max_abs_diff_after": float(d[~early].max()) if (~early).any() else None}
    oe = pd.concat([pd.read_parquet(R / src / SP / f"s{s}.parquet").set_index(["date", "symbol"])["pred"].rank() for s in range(5)], axis=1).mean(axis=1)
    ne = pd.concat([pd.read_parquet(R / (src + "_r") / SP / f"s{s}.parquet").set_index(["date", "symbol"])["pred"].rank() for s in range(5)], axis=1).mean(axis=1)
    j = pd.concat([oe.rename("o"), ne.rename("n")], axis=1, join="inner")
    rc = j.groupby(level="date").apply(lambda g: g["o"].rank().corr(g["n"].rank()))
    ok &= float(rc[rc.index < pd.Timestamp("2026-11-19")].min()) >= 0.999
    me = j.index.get_level_values(0).to_series().groupby(j.index.get_level_values(0).to_period("M")).max().unique()
    hold = {str(pd.Timestamp(d).date()): len(set(j.loc[d].nlargest(30, "o").index) & set(j.loc[d].nlargest(30, "n").index)) for d in sorted(me)}
    rep["ensemble"] = {"rank_corr_min_through_1118": float(rc[rc.index < pd.Timestamp("2026-11-19")].min()),
                       "rank_corr_min_after": float(rc[rc.index >= pd.Timestamp("2026-11-19")].min()), "month_end_top30_overlap": hold}
    report[src] = rep
    print(src, json.dumps(rep, ensure_ascii=False)[:900])
print("一致性门:", "通过" if ok else "未通过 —— 停, 不组装")
out.write_text(json.dumps({"pass": bool(ok), "detail": report}, ensure_ascii=False, indent=1), encoding="utf-8")
sys.exit(0 if ok else 1)
