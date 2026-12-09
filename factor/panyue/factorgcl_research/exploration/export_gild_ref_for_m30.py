#!/usr/bin/env python3
"""从云端 pack_gild/base 与 PolarDB gild_normal_quant 导出供本机 30m 构包对齐用的 GILD 复权参照 npz。"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg2
import yaml


def _read_gild_url(settings_path: Path) -> str:
    cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8"))
    if isinstance(cfg, dict):
        if "gild_db" in cfg and isinstance(cfg["gild_db"], dict) and cfg["gild_db"].get("url"):
            return str(cfg["gild_db"]["url"])
        if "database" in cfg and isinstance(cfg["database"], dict):
            for k in ("gild_read_url", "gild_url", "url"):
                if cfg["database"].get(k):
                    return str(cfg["database"][k])
        if "databases" in cfg and isinstance(cfg["databases"], dict):
            for k in ("gild_normal_quant", "gild"):
                sub = cfg["databases"].get(k)
                if isinstance(sub, dict) and sub.get("url"):
                    return str(sub["url"])
                if isinstance(sub, dict) and sub.get("host"):
                    return (
                        f"postgresql://{sub['user']}:{sub['password']}@{sub['host']}:{sub.get('port', 5432)}"
                        f"/{sub['dbname']}?sslmode={sub.get('sslmode', 'disable')}"
                    )
    raise KeyError("未在 settings.yaml 中找到聚源数据库连接配置")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-pack", type=Path, required=True)
    ap.add_argument("--settings", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    t0 = time.time()
    meta = json.loads((args.base_pack / "meta.json").read_text(encoding="utf-8"))
    dates = meta["dates"]
    symbols = meta["symbols"]
    D, S = len(dates), len(symbols)
    cal_arr = np.asarray(dates, dtype="U10")
    s_map = {s: i for i, s in enumerate(symbols)}

    feat = np.load(args.base_pack / "feat_raw.npy")  # [D, S, 6] (H, O, L, C, VWAP, V)
    close_adj = feat[:, :, 3].astype(np.float32)
    is_dead = ~np.isfinite(close_adj)
    del feat

    pg = yaml.safe_load(args.settings.read_text(encoding="utf-8"))["data_sources"]["gild"]["aliyun_pg"]
    conn = psycopg2.connect(
        host=pg["host"], port=int(pg["port"]), dbname=pg["database"],
        user=pg["username"], password=pg["password"], sslmode=pg.get("sslmode", "disable"),
        options="-c default_transaction_read_only=on -c statement_timeout=180000",
    )
    try:
        cur = conn.cursor()
        cur.execute("BEGIN READ ONLY")
        cur.execute("SELECT innercode, secucode, secumarket FROM secumain WHERE secucategory IN (1, 41) AND secumarket IN (83, 90)")
        ic_to_sym: dict[int, str] = {}
        all_ics: list[int] = []
        for ic, sc, mk in cur.fetchall():
            suf = ".XSHG" if int(mk) == 83 else ".XSHE"
            sym = str(sc).strip().zfill(6) + suf
            if sym in s_map:
                ic_to_sym[int(ic)] = sym
                all_ics.append(int(ic))

        cur.execute(
            "SELECT innercode, exdividate::date, ratioadjustingfactor FROM qt_adjustingfactor "
            "WHERE innercode = ANY(%s) AND ratioadjustingfactor IS NOT NULL",
            (all_ics,),
        )
        adj_rows = cur.fetchall()
        cur.execute(
            "SELECT innercode, exdividate::date, ratioadjustingfactor FROM lc_stibadjustingfactor "
            "WHERE innercode = ANY(%s) AND ratioadjustingfactor IS NOT NULL",
            (all_ics,),
        )
        adj_rows.extend(cur.fetchall())

        adj_mat = np.ones((D, S), dtype=np.float32)
        adf = pd.DataFrame(adj_rows, columns=["ic", "dt", "af"])
        adf["sym"] = adf["ic"].map(ic_to_sym)
        adf = adf.dropna(subset=["sym", "af"]).copy()
        adf["dt"] = adf["dt"].astype(str).str.slice(0, 10)
        adf["af"] = pd.to_numeric(adf["af"], errors="coerce")
        adf = adf.dropna(subset=["af"]).sort_values(["sym", "dt"])
        for sym, grp in adf.groupby("sym", sort=False):
            cj = s_map[sym]
            dts = grp["dt"].to_numpy(dtype="U10")
            vals = grp["af"].to_numpy(dtype=np.float32)
            pos = np.searchsorted(cal_arr, dts, side="left")
            for k in range(len(pos)):
                p0 = int(pos[k])
                p1 = int(pos[k + 1]) if k + 1 < len(pos) else D
                if p0 < D and p1 > p0:
                    adj_mat[p0:p1, cj] = vals[k]
        conn.rollback()
    finally:
        conn.close()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        args.out,
        dates=cal_arr,
        symbols=np.asarray(symbols, dtype="U16"),
        adj_factor=adj_mat,
        is_dead=is_dead,
        close_adj=close_adj,
    )
    sha = hashlib.sha256(args.out.read_bytes()).hexdigest()
    print(f"EXPORTED {args.out} ({args.out.stat().st_size/1024**2:.1f} MiB, {time.time()-t0:.1f}s) sha256={sha}", flush=True)


if __name__ == "__main__":
    main()
