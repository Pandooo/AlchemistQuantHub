"""raw 落地: ``.data/raw/style/macro_style/{score,index_ret,constituent}/{year}.parquet`` + ``_manifest.json``。

三张表 (长表, 按年分区, 原子写 tmp → replace):

- score       (signal_date, order_book_id, lvd, micro, valq, growth, nation, big)  按 signal_date 的年份分区
- index_ret   (date, style, ret_gross, ret_net)                                    按 date 的年份分区
- constituent (signal_date, entry_date, exit_date, style, order_book_id, weight_start, weight_end)  按 signal_date 的年份分区

score 只存股票范围内的格子 (范围外六个得分全为缺失, 不落行); 末期持有期未走完时, 该期成分的
exit_date / weight_end 为空, 下一次 update 在持有期走完后补上 (只填这两列, 其余字节不变)。
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.runtime.paths import data_root

from . import constants as K

TABLES = ("score", "index_ret", "constituent")
DATE_COL = {"score": "signal_date", "index_ret": "date", "constituent": "signal_date"}
KEYS = {"score": ["signal_date", "order_book_id"], "index_ret": ["date", "style"],
        "constituent": ["signal_date", "style", "order_book_id"]}
_STYLE_ORDER = {s: i for i, s in enumerate(K.STYLES)}


def dataset_root() -> Path:
    return data_root() / "raw" / "style" / "macro_style"


def code_fingerprint() -> str:
    h = hashlib.sha256()
    for f in sorted(Path(__file__).parent.glob("*.py")):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()


# ════════════════════════ 计算结果 → 三张表 ════════════════════════


def build_tables(P: dict, S: dict[str, pd.DataFrame], books: dict) -> dict[str, pd.DataFrame]:
    sig, cols = P["sig"], np.asarray(P["cols"], dtype=object)
    U = P["univ"].values
    ti, ci = np.nonzero(U)
    score = pd.DataFrame({"signal_date": sig.values[ti], "order_book_id": cols[ci]})
    for s in K.STYLES:
        score[s] = S[s].values[ti, ci].astype("float32")

    idx = pd.concat([pd.DataFrame({"date": books[s].gross.index.values, "style": s,
                                   "ret_gross": books[s].gross.values, "ret_net": books[s].net.values})
                     for s in K.STYLES], ignore_index=True)
    idx = _sort(idx, "index_ret")

    rows = []
    n = len(sig)
    for s in K.STYLES:
        bk = books[s]
        for k in range(n):
            p = bk.picks[k]
            done = k < n - 1 or P["last_complete"]
            rows.append(pd.DataFrame({
                "signal_date": sig[k], "entry_date": P["entry"][k], "exit_date": P["exit"][k] if done else pd.NaT,
                "style": s, "order_book_id": cols[p], "weight_start": bk.w0[k],
                "weight_end": bk.wend[k] if done else np.full(len(p), np.nan)}))
    con = pd.concat(rows, ignore_index=True)
    for c in ("signal_date", "entry_date", "exit_date"):
        con[c] = pd.to_datetime(con[c]).astype("datetime64[ns]")
    return {"score": _sort(score, "score"), "index_ret": idx, "constituent": _sort(con, "constituent")}


def _sort(df: pd.DataFrame, table: str) -> pd.DataFrame:
    keys = KEYS[table]
    tmp = df.assign(_o=df["style"].map(_STYLE_ORDER)) if "style" in df.columns else df
    by = [("_o" if k == "style" else k) for k in keys]
    out = tmp.sort_values(by, kind="stable").drop(columns=[c for c in ("_o",) if c in tmp.columns])
    return out.reset_index(drop=True)


# ════════════════════════ 读写 ════════════════════════


def table_dir(table: str, root: Path | None = None) -> Path:
    return (root or dataset_root()) / table


def read_table(table: str, root: Path | None = None) -> pd.DataFrame:
    d = table_dir(table, root)
    files = sorted(d.glob("*.parquet")) if d.exists() else []
    if not files:
        return pd.DataFrame()
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def _atomic_parquet(frame: pd.DataFrame, path: Path) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    frame.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def write_partitions(table: str, df: pd.DataFrame, years: set[int] | None = None, root: Path | None = None) -> list[Path]:
    """把 df 中属于 years 的年份分区整份写出 (years=None: 全部年份)。"""
    d = table_dir(table, root)
    d.mkdir(parents=True, exist_ok=True)
    yr = df[DATE_COL[table]].dt.year
    out = []
    for y, part in df.groupby(yr):
        if years is not None and int(y) not in years:
            continue
        p = d / f"{int(y)}.parquet"
        _atomic_parquet(part.reset_index(drop=True), p)
        out.append(p)
    return out


def write_manifest(table: str, df: pd.DataFrame, info: dict, root: Path | None = None) -> None:
    d = table_dir(table, root)
    dc = DATE_COL[table]
    m = {
        "dataset": f"style_macro_style_{table}",
        "table": table,
        "rows": int(len(df)),
        "date_col": dc,
        "date_min": str(df[dc].min().date()),
        "date_max": str(df[dc].max().date()),
        "n_dates": int(df[dc].nunique()),
        "partitions": sorted(p.name for p in d.glob("*.parquet")),
        "columns": list(df.columns),
        "styles": list(K.STYLES),
        "written_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **info,
    }
    tmp = d / "_manifest.json.tmp"
    tmp.write_text(json.dumps(m, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, d / "_manifest.json")


# ════════════════════════ 比对 ════════════════════════


def compare(new: dict[str, pd.DataFrame], old: dict[str, pd.DataFrame]) -> dict:
    """新算的三张表 vs 已落地 (只比两边都有的日期); 返回漂移报告 (不改任何文件)。"""
    rep: dict = {}
    a, b = new["score"], old["score"]
    common = sorted(set(a["signal_date"]) & set(b["signal_date"]))
    a_, b_ = a[a["signal_date"].isin(common)], b[b["signal_date"].isin(common)]
    m = a_.merge(b_, on=KEYS["score"], how="outer", suffixes=("_new", "_old"), indicator=True)
    r = {"common_signals": len(common), "rows_only_new": int((m["_merge"] == "left_only").sum()),
         "rows_only_old": int((m["_merge"] == "right_only").sum())}
    both = m[m["_merge"] == "both"]
    for s in K.STYLES:
        x, y = both[f"{s}_new"].values, both[f"{s}_old"].values
        nan_mis = int((np.isnan(x) != np.isnan(y)).sum())
        ok = ~np.isnan(x) & ~np.isnan(y)
        r[s] = {"cells_diff": int((x[ok] != y[ok]).sum()) + nan_mis, "nan_mismatch": nan_mis,
                "max_abs_diff": float(np.abs(x[ok].astype(float) - y[ok].astype(float)).max()) if ok.any() else 0.0}
    rep["score"] = r

    a, b = new["index_ret"], old["index_ret"]
    m = a.merge(b, on=KEYS["index_ret"], how="inner", suffixes=("_new", "_old"))
    rep["index_ret"] = {"common_rows": int(len(m)),
                        "max_abs_diff_gross": float((m["ret_gross_new"] - m["ret_gross_old"]).abs().max()) if len(m) else 0.0,
                        "max_abs_diff_net": float((m["ret_net_new"] - m["ret_net_old"]).abs().max()) if len(m) else 0.0}

    a, b = new["constituent"], old["constituent"]
    common = sorted(set(a["signal_date"]) & set(b["signal_date"]))
    a_, b_ = a[a["signal_date"].isin(common)], b[b["signal_date"].isin(common)]
    m = a_.merge(b_, on=KEYS["constituent"], how="outer", suffixes=("_new", "_old"), indicator=True)
    both = m[m["_merge"] == "both"]
    fin = both["weight_end_old"].notna() & both["weight_end_new"].notna()
    rep["constituent"] = {"common_signals": len(common), "rows_only_new": int((m["_merge"] == "left_only").sum()),
                          "rows_only_old": int((m["_merge"] == "right_only").sum()),
                          "max_abs_diff_weight_start": float((both["weight_start_new"] - both["weight_start_old"]).abs().max()) if len(both) else 0.0,
                          "max_abs_diff_weight_end": float((both.loc[fin, "weight_end_new"] - both.loc[fin, "weight_end_old"]).abs().max()) if fin.any() else 0.0,
                          "date_mismatch": int(((both["entry_date_new"] != both["entry_date_old"])
                                                | (fin & (both["exit_date_new"] != both["exit_date_old"]))).sum())}
    rep["clean"] = bool(
        rep["score"]["rows_only_new"] == 0 and rep["score"]["rows_only_old"] == 0
        and all(rep["score"][s]["cells_diff"] == 0 for s in K.STYLES)
        and rep["index_ret"]["max_abs_diff_gross"] < 1e-12 and rep["index_ret"]["max_abs_diff_net"] < 1e-12
        and rep["constituent"]["rows_only_new"] == 0 and rep["constituent"]["rows_only_old"] == 0
        and rep["constituent"]["max_abs_diff_weight_start"] < 1e-12 and rep["constituent"]["max_abs_diff_weight_end"] < 1e-12
        and rep["constituent"]["date_mismatch"] == 0)
    return rep


# ════════════════════════ 增量 ════════════════════════


def plan_update(new: dict[str, pd.DataFrame], old: dict[str, pd.DataFrame]) -> tuple[dict[str, pd.DataFrame], dict[str, set[int]], dict]:
    """→ (合并后的三张表, 每张表要重写的年份, 说明)。已落地的行一律取旧文件的值, 只追加新键;
    唯一的原地改动: 上次未走完的末期成分, 在持有期走完后补 exit_date / weight_end
    (前提: 新算出的该期成分与期初权重与已落地的逐位一致, 否则拒绝并要求先 check)。"""
    merged, years, note = {}, {}, {}
    for t in ("score", "index_ret"):
        dc = DATE_COL[t]
        last = old[t][dc].max()
        add = new[t][new[t][dc] > last]
        merged[t] = _sort(pd.concat([old[t], add], ignore_index=True), t)
        years[t] = set(add[dc].dt.year.astype(int))
        ad = sorted(add[dc].unique())
        note[t] = {"old_last": str(last.date()), "added_rows": int(len(add)), "added_dates": len(ad),
                   "added_range": [str(pd.Timestamp(ad[0]).date()), str(pd.Timestamp(ad[-1]).date())] if ad else None}
    oc, nc = old["constituent"], new["constituent"]
    last = oc["signal_date"].max()
    add = nc[nc["signal_date"] > last]
    con = oc.copy()
    years["constituent"] = set(add["signal_date"].dt.year.astype(int))
    pend = con["exit_date"].isna()
    fin_note = None
    if pend.any():
        sd = con.loc[pend, "signal_date"].unique()
        if len(sd) != 1 or sd[0] != last:
            raise RuntimeError(f"未走完的成分期不止一期或不是最后一期: {sd}")
        cand = nc[nc["signal_date"] == last]
        if cand["exit_date"].notna().all():
            o = con.loc[pend].merge(cand, on=KEYS["constituent"], how="outer", suffixes=("", "_n"), indicator=True)
            if (o["_merge"] != "both").any() or (o["weight_start"].values != o["weight_start_n"].values).any() \
                    or (o["entry_date"] != o["entry_date_n"]).any():
                raise RuntimeError(f"信号日 {pd.Timestamp(last).date()} 的成分/期初权重与已落地不一致 (上游数据被修订?); "
                                   "先跑 check 查明, 再决定是否 rebuild")
            fill = cand.set_index(KEYS["constituent"])[["exit_date", "weight_end"]]
            key = pd.MultiIndex.from_frame(con.loc[pend, KEYS["constituent"]])
            con.loc[pend, "exit_date"] = fill.reindex(key)["exit_date"].values
            con.loc[pend, "weight_end"] = fill.reindex(key)["weight_end"].values
            years["constituent"].add(int(pd.Timestamp(last).year))
            fin_note = str(pd.Timestamp(last).date())
    merged["constituent"] = _sort(pd.concat([con, add], ignore_index=True), "constituent")
    note["constituent"] = {"old_last": str(pd.Timestamp(last).date()), "added_rows": int(len(add)),
                           "added_signals": sorted(str(d.date()) for d in add["signal_date"].unique()), "finalized_signal": fin_note}
    return merged, years, note
