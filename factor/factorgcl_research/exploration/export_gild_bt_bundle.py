#!/usr/bin/env python3
"""从云端聚源 gild_normal_quant 导出本机 P13 回测用纯 GILD 紧凑面板 (2015-06-01 ~ 2026-12-04)。

包含:
  - dates (交易日历), symbols (A 股+CDR)
  - close_raw [D, S] float32 (不复权收盘价)
  - adj_factor [D, S] float32 (ratioadjustingfactor 比例后复权因子)
  - is_st [D, S] bool (lc_specialtrade PIT ST 状态)
  - is_suspended [D, S] bool (无成交/停牌)
  - listed_date [S] str (secumain.listeddate)
  - hs300 / csi500 / csi1000 [D, S] bool (lc_indexcomponent PIT 动态历史成分)
"""

from __future__ import annotations

import argparse
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg2
import yaml

ST_ON_TYPES = {1, 3, 5, 7, 8, 9, 10, 12, 14}
ST_OFF_TYPES = {2, 4, 6, 11, 13, 15}
_TRADABLE_RE = re.compile(r"^\d{6}$")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--settings", type=Path, default=Path("/lakebase/panyue/workspace/.secrets/settings.yaml"))
    ap.add_argument("--out", type=Path, default=Path("/lakebase/panyue/workspace/aqh/factor/panyue/factorgcl_research/cache/pack_gild/gild_bt_bundle.npz"))
    ap.add_argument("--start", default="2015-06-01")
    ap.add_argument("--end", default="2026-12-04")
    args = ap.parse_args()

    t0 = time.time()
    pg = yaml.safe_load(args.settings.read_text(encoding="utf-8"))["data_sources"]["gild"]["aliyun_pg"]
    conn = psycopg2.connect(
        host=pg["host"], port=int(pg["port"]), dbname=pg["database"],
        user=pg["username"], password=pg["password"], sslmode=pg.get("sslmode", "disable"),
        options="-c default_transaction_read_only=on -c statement_timeout=180000",
    )
    conn.set_session(readonly=True, autocommit=False)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT tradingdate::date FROM qt_tradingdaynew WHERE secumarket=83 AND iftradingday=1 "
            "AND tradingdate >= %s AND tradingdate <= %s ORDER BY tradingdate",
            (args.start, args.end),
        )
        dates = [str(r[0])[:10] for r in cur.fetchall()]
        d_map = {d: i for i, d in enumerate(dates)}
        cal_arr = np.asarray(dates, dtype="U10")
        D = len(dates)

        cur.execute(
            "SELECT innercode, secucode, secumarket, listeddate::date FROM secumain "
            "WHERE secucategory IN (1, 41) AND secumarket IN (83, 90) ORDER BY innercode"
        )
        ic_to_sym, sym_listed = {}, {}
        for ic, sc, sm, ld in cur.fetchall():
            sc_s = str(sc).strip()
            if not _TRADABLE_RE.match(sc_s):
                continue
            sym = sc_s + (".XSHG" if int(sm) == 83 else ".XSHE")
            ic_to_sym[int(ic)] = sym
            sym_listed[sym] = str(ld)[:10] if ld is not None else ""
        all_ics = sorted(ic_to_sym.keys())

        q_chunks = []
        for yr in range(2015, 2027):
            cur.execute(
                "SELECT innercode, tradingday::date, closeprice, prevcloseprice, turnovervolume FROM qt_dailyquote "
                "WHERE tradingday >= %s AND tradingday <= %s AND innercode = ANY(%s)",
                (f"{yr}-01-01", f"{yr}-12-31", all_ics),
            )
            rr = cur.fetchall()
            if rr:
                q_chunks.append(pd.DataFrame(rr, columns=["ic", "dt", "c", "pc", "v"]))
        cur.execute(
            "SELECT innercode, tradingday::date, closeprice, prevcloseprice, turnovervolume FROM lc_stibdailyquote "
            "WHERE tradingday >= %s AND tradingday <= %s AND innercode = ANY(%s)",
            (args.start, args.end, all_ics),
        )
        rr = cur.fetchall()
        if rr:
            q_chunks.append(pd.DataFrame(rr, columns=["ic", "dt", "c", "pc", "v"]))
        qdf = pd.concat(q_chunks, ignore_index=True)
        qdf["dt"] = qdf["dt"].astype(str).str.slice(0, 10)
        qdf = qdf[qdf["dt"].isin(d_map)]
        qdf["sym"] = qdf["ic"].map(ic_to_sym)
        qdf = qdf.dropna(subset=["sym"])
        symbols = sorted(qdf["sym"].unique().tolist())
        s_map = {s: i for i, s in enumerate(symbols)}
        S = len(symbols)

        close_raw = np.full((D, S), np.nan, dtype=np.float32)
        prev_close_raw = np.full((D, S), np.nan, dtype=np.float32)
        vol_raw = np.full((D, S), np.nan, dtype=np.float32)
        di = qdf["dt"].map(d_map).to_numpy(dtype=np.int64)
        si = qdf["sym"].map(s_map).to_numpy(dtype=np.int64)
        close_raw[di, si] = pd.to_numeric(qdf["c"], errors="coerce").to_numpy(dtype=np.float32)
        prev_close_raw[di, si] = pd.to_numeric(qdf["pc"], errors="coerce").to_numpy(dtype=np.float32)
        vol_raw[di, si] = pd.to_numeric(qdf["v"], errors="coerce").to_numpy(dtype=np.float32)
        is_suspended = ~(np.isfinite(close_raw) & (close_raw > 0) & np.isfinite(vol_raw) & (vol_raw > 0))
        del qdf, di, si

        # ratioadjustingfactor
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
        adf = adf[adf["sym"].isin(s_map)].copy()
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

        # ST
        cur.execute(
            "SELECT innercode, specialtradetime::date, specialtradetype FROM lc_specialtrade "
            "WHERE innercode = ANY(%s) AND specialtradetime IS NOT NULL ORDER BY innercode, specialtradetime, id",
            (all_ics,),
        )
        is_st = np.zeros((D, S), dtype=bool)
        st_df = pd.DataFrame(cur.fetchall(), columns=["ic", "dt", "tp"])
        st_df["sym"] = st_df["ic"].map(ic_to_sym)
        st_df = st_df[st_df["sym"].isin(s_map)].copy()
        st_df["dt"] = st_df["dt"].astype(str).str.slice(0, 10)
        for sym, grp in st_df.groupby("sym", sort=False):
            cj = s_map[sym]
            cur_st, prev_p = False, 0
            for dt_s, tp in zip(grp["dt"].to_numpy(), grp["tp"].to_numpy()):
                p = int(np.searchsorted(cal_arr, dt_s, side="left"))
                if p > prev_p and prev_p < D:
                    is_st[prev_p : min(p, D), cj] = cur_st
                tp_i = int(tp)
                if tp_i in ST_ON_TYPES:
                    cur_st = True
                elif tp_i in ST_OFF_TYPES:
                    cur_st = False
                prev_p = min(p, D)
            if prev_p < D:
                is_st[prev_p:D, cj] = cur_st

        # Index constituents (lc_indexcomponent): 3145=HS300, 4978=CSI500, 39144=CSI1000
        idx_masks = {}
        for pname, idx_ic in (("hs300", 3145), ("csi500", 4978), ("csi1000", 39144)):
            cur.execute(
                "SELECT secuinnercode, indate::date, outdate::date FROM lc_indexcomponent "
                "WHERE indexinnercode = %s AND indate IS NOT NULL",
                (idx_ic,),
            )
            m = np.zeros((D, S), dtype=bool)
            for sic, indt, outdt in cur.fetchall():
                sym = ic_to_sym.get(int(sic))
                if sym is None or sym not in s_map:
                    continue
                cj = s_map[sym]
                s_dt = str(indt)[:10]
                e_dt = str(outdt)[:10] if outdt is not None else "9999-12-31"
                p0 = int(np.searchsorted(cal_arr, s_dt, side="left"))
                p1 = int(np.searchsorted(cal_arr, e_dt, side="left"))
                if p0 < D and p1 > p0:
                    m[p0 : min(p1, D), cj] = True
            idx_masks[pname] = m
            print(f"  {pname}: median_n={int(np.median(m.sum(axis=1)))}, last_day_n={int(m[-1].sum())}", flush=True)
        conn.rollback()
    finally:
        conn.close()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    listed_arr = np.asarray([sym_listed.get(s, "") for s in symbols], dtype="U10")
    np.savez_compressed(
        args.out,
        dates=cal_arr,
        symbols=np.asarray(symbols, dtype="U16"),
        close_raw=close_raw,
        prev_close_raw=prev_close_raw,
        vol_raw=vol_raw,
        adj_factor=adj_mat,
        is_st=is_st,
        is_suspended=is_suspended,
        listed_date=listed_arr,
        hs300=idx_masks["hs300"],
        csi500=idx_masks["csi500"],
        csi1000=idx_masks["csi1000"],
    )
    print(f"EXPORTED GILD BT BUNDLE -> {args.out} ({args.out.stat().st_size/1024**2:.1f} MiB, {time.time()-t0:.1f}s)", flush=True)


if __name__ == "__main__":
    main()
