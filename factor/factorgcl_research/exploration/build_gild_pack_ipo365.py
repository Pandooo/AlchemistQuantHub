#!/usr/bin/env python3
"""FactorGCL r6 纯聚源 (GILD PolarDB) + 标准股票池 (非停牌 + 非 ST + 上市满 365 自然日) 离线训练包构建脚本。

严格遵循 dl-train §3 标准股票池硬约束:
  1. 股票池掩码 member 严格与独立 matrix `gild_cn_eq_stock_universe_1d_tradable_ipo365_member` 同源同口径:
       member = (~dead) & (~is_st) & ((trading_day - listed_date).days >= 365)
     (listeddate 缺失时以首有效交易日 + 365 自然日兜底);
  2. 训练前双重生效:
     - 特征准入: member.npy 严格剔除停牌 / ST / 上市不满 365 自然日新股;
     - 标签隔离: labels_raw.npy 与 labels_std.npy 均仅对 member==True 标的保留有效标签,
       截面均值/标准差仅在 member==True 集合内计算, 彻底杜绝次新股极端波动污染训练标签;
  3. 扩展 w5_6ch 起始至 2008-06-01 (base_offset >= 305 交易日), 支撑周线 60w (=300 交易日) 零截断回看;
  4. 落盘到独立目录 cache/pack_gild_ipo365/, 绝不改动标准全 A matrix 或旧缓存。
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_gild_pack_r5 as BGP  # noqa: E402

_G: dict[str, Any] = {}


def _connect_readonly_any(settings_path: Path):
    """只读连接云端 PolarDB (兼容 psycopg v3 与 psycopg2 v2)。"""
    import yaml

    cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8"))
    pg = cfg["data_sources"]["gild"]["aliyun_pg"]
    try:
        import psycopg

        conn = psycopg.connect(
            host=pg["host"],
            port=int(pg["port"]),
            dbname=pg["database"],
            user=pg["username"],
            password=pg["password"],
            sslmode=pg.get("sslmode", "disable"),
            options="-c default_transaction_read_only=on -c statement_timeout=180000",
            autocommit=False,
        )
        return conn
    except ImportError:
        return BGP._connect_readonly(settings_path)


def _w5_6ch_worker(blk: tuple[int, int]):
    i, j = blk
    o, h, l, c, v, amt = (_G[k][:, i:j] for k in ("o", "h", "l", "c", "v", "amt"))
    ow, hw, lw, cw, vw, vwapw = BGP.aggregate_bars(o, h, l, c, v, amt, 5)
    # 通道序严格对齐 factor_r1 / feature_r2_mf: (high, open, low, close, vwap, volume)
    w5_6ch = np.stack([hw, ow, lw, cw, vwapw, vw], axis=-1).astype(np.float32)
    return i, j, w5_6ch


def main() -> None:
    ap = argparse.ArgumentParser(description="构建 FactorGCL r6 纯 GILD + 上市满365自然日标准池离线训练包")
    ap.add_argument("--settings", type=Path, default=Path("/lakebase/panyue/workspace/.secrets/settings.yaml"))
    ap.add_argument("--out-root", type=Path, default=Path("/lakebase/panyue/private/features/gild_cn_eq_stock_1d_w5_ohlcv6_ipo365_st_v2"))
    ap.add_argument("--all-start", default="2008-01-01")
    ap.add_argument("--w5-start", default="2008-06-01")
    ap.add_argument("--base-start", default="2009-09-01")
    ap.add_argument("--end", default="2026-12-02")
    ap.add_argument("--min-listing-days", type=int, default=365)
    ap.add_argument("--workers", type=int, default=24)
    args = ap.parse_args()

    t0 = time.time()
    conn = _connect_readonly_any(args.settings)
    try:
        cur = conn.cursor()
        BGP._log("1/6 查询交易日历 qt_tradingdaynew 与 A 股代码轴 secumain...")
        cur.execute(
            "SELECT tradingdate::date FROM qt_tradingdaynew "
            "WHERE secumarket = 83 AND iftradingday = 1 AND tradingdate >= %s AND tradingdate <= '2026-12-31' "
            "ORDER BY tradingdate",
            (args.all_start,),
        )
        cal_ext = [str(r[0])[:10] for r in cur.fetchall()]
        cal_end_idx = max(i for i, d in enumerate(cal_ext) if d <= args.end)
        dates_all = cal_ext[: cal_end_idx + 1]
        dates_with_fut = cal_ext[: min(len(cal_ext), cal_end_idx + 25)]
        d_map_fut = {d: i for i, d in enumerate(dates_with_fut)}
        D_fut = len(dates_with_fut)
        D_all = len(dates_all)
        base_start_i = next(i for i, d in enumerate(dates_all) if d >= args.base_start)
        w5_start_i = next(i for i, d in enumerate(dates_all) if d >= args.w5_start)
        dates_base = dates_all[base_start_i:]
        dates_w5 = dates_all[w5_start_i:]
        D_base = len(dates_base)
        base_offset = base_start_i - w5_start_i
        assert base_offset >= 300, f"w5 base_offset={base_offset} < 300，不足以支撑周线 60w (300 交易日)!"
        BGP._log(
            f"日历: all={D_all} ({dates_all[0]}~{dates_all[-1]}), "
            f"w5={len(dates_w5)} (base_offset={base_offset}), "
            f"base={D_base} ({dates_base[0]}~{dates_base[-1]})"
        )

        cur.execute(
            "SELECT innercode, companycode, secucode, secumarket, listeddate::date "
            "FROM secumain WHERE secucategory IN (1, 41) AND secumarket IN (83, 90) ORDER BY innercode"
        )
        secu_rows = cur.fetchall()
        ic_to_sym: dict[int, str] = {}
        comp_to_syms: dict[int, list[str]] = {}
        sym_listed: dict[str, str | None] = {}
        for ic, cc, sc, sm, ld in secu_rows:
            sc_s = str(sc).strip()
            if not BGP._TRADABLE_RE.match(sc_s):
                continue
            sym = sc_s + (".XSHG" if int(sm) == 83 else ".XSHE")
            ic_to_sym[int(ic)] = sym
            if cc is not None:
                comp_to_syms.setdefault(int(cc), []).append(sym)
            ld_s = str(ld)[:10] if ld is not None else None
            if ld_s is not None and (sym not in sym_listed or sym_listed[sym] is None or ld_s < str(sym_listed[sym])):
                sym_listed[sym] = ld_s
            elif sym not in sym_listed:
                sym_listed[sym] = None
        all_ics = sorted(ic_to_sym.keys())

        BGP._log("2/6 查询日行情 qt_dailyquote ∪ lc_stibdailyquote (2008~2026)...")
        q_chunks = []
        for yr in range(2008, 2027):
            cur.execute(
                "SELECT innercode, tradingday::date, openprice, highprice, lowprice, closeprice, turnovervolume, turnovervalue "
                "FROM qt_dailyquote WHERE tradingday >= %s AND tradingday <= %s AND innercode = ANY(%s)",
                (f"{yr}-01-01", f"{yr}-12-31", all_ics),
            )
            rows = cur.fetchall()
            if rows:
                q_chunks.append(pd.DataFrame(rows, columns=["ic", "dt", "o", "h", "l", "c", "v", "amt"]))
        cur.execute(
            "SELECT innercode, tradingday::date, openprice, highprice, lowprice, closeprice, turnovervolume, turnovervalue "
            "FROM lc_stibdailyquote WHERE tradingday >= %s AND tradingday <= '2026-12-31' AND innercode = ANY(%s)",
            (args.all_start, all_ics),
        )
        stib_rows = cur.fetchall()
        if stib_rows:
            q_chunks.append(pd.DataFrame(stib_rows, columns=["ic", "dt", "o", "h", "l", "c", "v", "amt"]))
        qdf = pd.concat(q_chunks, ignore_index=True)
        del q_chunks, stib_rows
        qdf["dt"] = qdf["dt"].astype(str).str.slice(0, 10)
        qdf = qdf[qdf["dt"].isin(d_map_fut)]
        qdf["sym"] = qdf["ic"].map(ic_to_sym)
        qdf = qdf.dropna(subset=["sym"])
        symbols = sorted(qdf["sym"].unique().tolist())
        s_map = {s: i for i, s in enumerate(symbols)}
        S = len(symbols)
        BGP._log(f"行情合并完成: {len(qdf):,} 行, S={S} ({time.time()-t0:.1f}s)")

        o_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        h_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        l_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        c_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        v_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        amt_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        di = qdf["dt"].map(d_map_fut).to_numpy(dtype=np.int64)
        si = qdf["sym"].map(s_map).to_numpy(dtype=np.int64)
        o_raw[di, si] = pd.to_numeric(qdf["o"], errors="coerce").to_numpy(dtype=np.float64)
        h_raw[di, si] = pd.to_numeric(qdf["h"], errors="coerce").to_numpy(dtype=np.float64)
        l_raw[di, si] = pd.to_numeric(qdf["l"], errors="coerce").to_numpy(dtype=np.float64)
        c_raw[di, si] = pd.to_numeric(qdf["c"], errors="coerce").to_numpy(dtype=np.float64)
        v_raw[di, si] = pd.to_numeric(qdf["v"], errors="coerce").to_numpy(dtype=np.float64)
        amt_raw[di, si] = pd.to_numeric(qdf["amt"], errors="coerce").to_numpy(dtype=np.float64)
        del qdf, di, si

        BGP._log("3/6 查询比例后复权因子...")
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
        adj_mat = np.ones((D_fut, S), dtype=np.float64)
        cal_fut_arr = np.asarray(dates_with_fut, dtype="U10")
        adf = pd.DataFrame(adj_rows, columns=["ic", "dt", "af"])
        adf["sym"] = adf["ic"].map(ic_to_sym)
        adf = adf[adf["sym"].isin(s_map)].copy()
        adf["dt"] = adf["dt"].astype(str).str.slice(0, 10)
        adf["af"] = pd.to_numeric(adf["af"], errors="coerce")
        adf = adf.dropna(subset=["af"]).sort_values(["sym", "dt"])
        for sym, grp in adf.groupby("sym", sort=False):
            col_j = s_map[sym]
            pos = np.searchsorted(cal_fut_arr, grp["dt"].to_numpy(dtype="U10"), side="left")
            vals = grp["af"].to_numpy(dtype=np.float64)
            for k in range(len(pos)):
                p0 = int(pos[k])
                p1 = int(pos[k + 1]) if k + 1 < len(pos) else D_fut
                if p0 < D_fut and p1 > p0:
                    adj_mat[p0:p1, col_j] = vals[k]
        del adj_rows, adf

        BGP._log("4/6 查询 ST 状态机 (lc_specialtrade ∪ cs_riskalert 覆盖主板+科创板) 与 PIT 申万二级行业...")
        cur.execute(
            "SELECT innercode, specialtradetime::date, specialtradetype FROM lc_specialtrade "
            "WHERE innercode = ANY(%s) AND specialtradetime IS NOT NULL ORDER BY innercode, specialtradetime, id",
            (all_ics,),
        )
        st_rows = cur.fetchall()
        is_st_spec = np.zeros((D_fut, S), dtype=bool)
        st_df = pd.DataFrame(st_rows, columns=["ic", "dt", "tp"])
        st_df["sym"] = st_df["ic"].map(ic_to_sym)
        st_df = st_df[st_df["sym"].isin(s_map)].copy()
        st_df["dt"] = st_df["dt"].astype(str).str.slice(0, 10)
        for sym, grp in st_df.groupby("sym", sort=False):
            col_j = s_map[sym]
            cur_st = False
            prev_p = 0
            for dt_s, tp in zip(grp["dt"].to_numpy(dtype="U10"), grp["tp"].to_numpy()):
                p = int(np.searchsorted(cal_fut_arr, dt_s, side="left"))
                if cur_st and p > prev_p:
                    is_st_spec[prev_p : min(p, D_fut), col_j] = True
                tp_i = int(tp) if tp is not None and pd.notna(tp) else -1
                if tp_i in BGP.ST_ON_TYPES:
                    cur_st = True
                elif tp_i in BGP.ST_OFF_TYPES:
                    cur_st = False
                prev_p = max(prev_p, min(p, D_fut))
            if cur_st and prev_p < D_fut:
                is_st_spec[prev_p:D_fut, col_j] = True
        del st_rows, st_df

        # 补齐 cs_riskalert (全市场风险警示表: 含 ST / *ST / 暂停上市 / PT / 退市整理期, 覆盖 688/689 科创板!)
        cur.execute(
            "SELECT innercode, implementdate::date, removedate::date, riskalerttype FROM cs_riskalert "
            "WHERE innercode = ANY(%s) AND implementdate IS NOT NULL ORDER BY innercode, implementdate, id",
            (all_ics,),
        )
        ra_rows = cur.fetchall()
        is_st_ra = np.zeros((D_fut, S), dtype=bool)
        if ra_rows:
            ra_df = pd.DataFrame(ra_rows, columns=["ic", "s_dt", "e_dt", "tp"])
            ra_df["sym"] = ra_df["ic"].map(ic_to_sym)
            ra_df = ra_df[ra_df["sym"].isin(s_map)].copy()
            ra_df["s_dt"] = ra_df["s_dt"].astype(str).str.slice(0, 10)
            ra_df["e_dt"] = ra_df["e_dt"].apply(
                lambda x: str(x)[:10] if x is not None and pd.notna(x) else "9999-12-31"
            )
            for sym, grp in ra_df.groupby("sym", sort=False):
                col_j = s_map[sym]
                for s_dt, e_dt in zip(grp["s_dt"].to_numpy(dtype="U10"), grp["e_dt"].to_numpy(dtype="U10")):
                    p0 = int(np.searchsorted(cal_fut_arr, s_dt, side="left"))
                    p1 = int(np.searchsorted(cal_fut_arr, e_dt, side="left"))
                    if p0 < D_fut and p1 > p0:
                        is_st_ra[p0 : min(p1, D_fut), col_j] = True
            del ra_df
        del ra_rows

        is_st = is_st_spec | is_st_ra
        st_extra_base = int((is_st_ra & (~is_st_spec))[base_start_i : base_start_i + D_base].sum())
        idx_688 = [j for j, sym in enumerate(symbols) if sym.startswith(("688", "689"))]
        st_688_base = int(is_st[base_start_i : base_start_i + D_base, idx_688].sum()) if idx_688 else 0
        st_688_syms = int(is_st[base_start_i : base_start_i + D_base, idx_688].any(axis=0).sum()) if idx_688 else 0
        BGP._log(
            f"  ST 联合掩码 (lc_specialtrade ∪ cs_riskalert): "
            f"cs_riskalert 净增 {st_extra_base:,} 股·日; 科创板 688/689 ST 共标记 {st_688_base:,} 股·日 ({st_688_syms} 只)"
        )

        ind_frames = []
        for tbl, stds in (
            ("lc_exgindustry", (9, 24, 38)),
            ("lc_stibexgindustry", (9, 24, 38)),
            ("lc_exgindchange", (41,)),
        ):
            cur.execute(
                f"SELECT companycode, infopubldate::date, canceldate::date, standard, secondindustrycode "
                f"FROM {tbl} WHERE standard = ANY(%s) AND secondindustrycode IS NOT NULL AND infopubldate IS NOT NULL",
                (list(stds),),
            )
            rr = cur.fetchall()
            if rr:
                ind_frames.append(pd.DataFrame(rr, columns=["cc", "s_dt", "e_dt", "std", "sw2"]))
        ind_df = pd.concat(ind_frames, ignore_index=True)
        del ind_frames
        ind_df["prio"] = ind_df["std"].astype(int).map(BGP.SW_PRIORITY).fillna(0).astype(int)
        ind_df["s_dt"] = ind_df["s_dt"].astype(str).str.slice(0, 10)
        ind_df["e_dt"] = ind_df["e_dt"].apply(lambda x: str(x)[:10] if x is not None and pd.notna(x) else "9999-12-31")
        ind_df["sw2_str"] = ind_df["sw2"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)

        sw2_vocab = sorted(ind_df["sw2_str"].unique().tolist())
        sw2_vmap = {code: idx for idx, code in enumerate(sw2_vocab)}
        sw2_base = np.full((D_base, S), -1, dtype=np.int32)
        cal_base_arr = np.asarray(dates_base, dtype="U10")
        ind_df = ind_df.sort_values(["prio", "s_dt"])
        for cc, grp in ind_df.groupby("cc", sort=False):
            syms = comp_to_syms.get(int(cc))
            if not syms:
                continue
            cols = [s_map[s] for s in syms if s in s_map]
            if not cols:
                continue
            for s_dt, e_dt, sw2_s in zip(grp["s_dt"].to_numpy(), grp["e_dt"].to_numpy(), grp["sw2_str"].to_numpy()):
                p0 = int(np.searchsorted(cal_base_arr, s_dt, side="left"))
                p1 = int(np.searchsorted(cal_base_arr, e_dt, side="left"))
                if p0 < D_base and p1 > p0:
                    code_id = sw2_vmap[sw2_s]
                    for cj in cols:
                        sw2_base[p0 : min(p1, D_base), cj] = code_id
        del ind_df
        conn.rollback()
    finally:
        conn.close()

    BGP._log(f"5/6 施加标准股票池约束 (非停牌 & 非 ST & 上市满 {args.min_listing_days} 自然日) 并构建标签...")
    dead = (
        ~(np.isfinite(c_raw) & (c_raw > 0))
        | ~(np.isfinite(v_raw) & (v_raw > 0))
        | ~(np.isfinite(o_raw) & (o_raw > 0))
        | ~(np.isfinite(h_raw) & (h_raw > 0))
        | ~(np.isfinite(l_raw) & (l_raw > 0))
    )
    o_adj = o_raw * adj_mat
    h_adj = h_raw * adj_mat
    l_adj = l_raw * adj_mat
    c_adj = c_raw * adj_mat
    with np.errstate(invalid="ignore", divide="ignore"):
        v_adj = v_raw / adj_mat
        vwap_raw = np.where(np.isfinite(amt_raw) & (amt_raw > 0) & (v_raw > 0), amt_raw / v_raw, c_raw)
        vwap_adj = vwap_raw * adj_mat
    amt_clean = np.where(np.isfinite(amt_raw) & (amt_raw > 0), amt_raw, c_raw * v_raw)
    for arr in (o_adj, h_adj, l_adj, c_adj, v_adj, vwap_adj, amt_clean):
        arr[dead] = np.nan

    # ★ 核心修复: 按自然日计算上市满 365 天 (显式用 datetime64[D] 避免 pandas 2/3 ns/us 单位差异)
    cal_fut_days = np.asarray(dates_with_fut, dtype="datetime64[D]").astype(np.int64)
    first_valid_q = np.where((~dead).any(axis=0), (~dead).argmax(axis=0), D_fut)
    listed_ok = np.zeros((D_fut, S), dtype=bool)
    min_days = int(args.min_listing_days)
    for j, sym in enumerate(symbols):
        ld_s = sym_listed.get(sym)
        if ld_s is not None:
            ld_day = int(np.datetime64(ld_s, "D").astype(np.int64))
        elif first_valid_q[j] < D_fut:
            ld_day = int(cal_fut_days[first_valid_q[j]])
        else:
            continue
        listed_ok[:, j] = (cal_fut_days - ld_day) >= min_days

    member_fut = listed_ok & (~dead) & (~is_st)
    member_base = member_fut[base_start_i : base_start_i + D_base]

    # 对照统计: 本次剔除掉的 <365d 新股日股次比例
    non_st_tradable_base = (~dead[base_start_i : base_start_i + D_base]) & (~is_st[base_start_i : base_start_i + D_base])
    ipo_excluded_cnt = int((non_st_tradable_base & (~member_base)).sum())
    ipo_excluded_ratio = ipo_excluded_cnt / max(1, int(non_st_tradable_base.sum()))
    BGP._log(f"  上市不满 {min_days} 自然日新股共剔除 {ipo_excluded_cnt:,} 股·日 (占非ST可交易样本 {ipo_excluded_ratio:.2%})")

    # 4 周期前瞻 VWAP 收益标签: 严格仅在 member_base==True 集合内保留标签并计算截面均值/标准差!
    horizons = (1, 5, 10, 20)
    lab_raw = np.full((D_base, S, 4), np.nan, dtype=np.float32)
    lab_std = np.full((D_base, S, 4), np.nan, dtype=np.float32)
    for hi, h in enumerate(horizons):
        for d_rel in range(D_base):
            t_abs = base_start_i + d_rel
            t1 = t_abs + 1
            t2 = t_abs + 1 + h
            if t2 >= D_fut:
                continue
            p1 = vwap_adj[t1]
            p2 = vwap_adj[t2]
            with np.errstate(invalid="ignore", divide="ignore"):
                ret = p2 / p1 - 1.0
            ok = np.isfinite(ret) & (p1 > 0) & (p2 > 0) & (ret > -0.95) & (ret < 5.0)
            m_ok = member_base[d_rel] & ok
            # 仅对 member_base==True 保留原始与标准化标签, 非成员置 NaN
            lab_raw[d_rel, m_ok, hi] = ret[m_ok].astype(np.float32)
            if int(m_ok.sum()) >= 20:
                vals = ret[m_ok]
                mu = float(np.mean(vals))
                sd = float(np.std(vals))
                if sd > 1e-12:
                    z = np.clip((vals - mu) / sd, -10.0, 10.0)
                    lab_std[d_rel, m_ok, hi] = z.astype(np.float32)

    # 验证非成员格标签 100% 为 NaN
    assert not np.isfinite(lab_std[~member_base]).any(), "BUG: 非成员格存在有限标准化标签!"
    assert not np.isfinite(lab_raw[~member_base]).any(), "BUG: 非成员格存在有限原始标签!"

    # 日线 6 通道 (high, open, low, close, vwap, volume)
    feat_d1_base = np.stack(
        [
            h_adj[base_start_i : base_start_i + D_base],
            o_adj[base_start_i : base_start_i + D_base],
            l_adj[base_start_i : base_start_i + D_base],
            c_adj[base_start_i : base_start_i + D_base],
            vwap_adj[base_start_i : base_start_i + D_base],
            v_adj[base_start_i : base_start_i + D_base],
        ],
        axis=-1,
    ).astype(np.float32)

    BGP._log(f"6/6 启动 {args.workers} 进程计算 5 日滑动周线 6ch (w5_start={dates_w5[0]}, base_offset={base_offset})...")
    _G.clear()
    _G.update(o=o_adj[:D_all], h=h_adj[:D_all], l=l_adj[:D_all], c=c_adj[:D_all], v=v_adj[:D_all], amt=amt_clean[:D_all])
    blocks = [(i, min(S, i + 32)) for i in range(0, S, 32)]
    w5_6ch_all = np.empty((D_all, S, 6), dtype=np.float32)
    with mp.get_context("fork").Pool(args.workers) as pool:
        for i, j, arr6 in pool.imap_unordered(_w5_6ch_worker, blocks):
            w5_6ch_all[:, i:j, :] = arr6
    _G.clear()

    out_base = args.out_root / "base"
    out_w5 = args.out_root / "w5_6ch"
    out_base.mkdir(parents=True, exist_ok=True)
    out_w5.mkdir(parents=True, exist_ok=True)

    np.save(out_base / "feat_raw.npy", feat_d1_base)
    np.save(out_base / "labels_raw.npy", lab_raw)
    np.save(out_base / "labels_std.npy", lab_std)
    np.save(out_base / "member.npy", member_base)
    np.save(out_base / "is_st.npy", is_st[base_start_i : base_start_i + D_base])
    np.save(out_base / "sw2_code.npy", sw2_base)

    mem_cnt = member_base.sum(axis=1)
    sw2_cov = float((sw2_base[member_base] >= 0).mean()) if member_base.any() else 0.0
    lab_cov = {f"{h}d": round(float(np.isfinite(lab_std[:, :, hi])[member_base].mean()), 6) for hi, h in enumerate(horizons)}
    base_meta = {
        "source": "gild_normal_quant_polardb",
        "universe_matrix": "gild_cn_eq_stock_universe_1d_tradable_ipo365_member",
        "universe_rules": {
            "exclude_suspended": True,
            "exclude_st": True,
            "st_sources": "lc_specialtrade ∪ cs_riskalert",
            "min_listing_days_calendar": min_days,
            "label_masked_to_member": True,
        },
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "start": dates_base[0],
        "end": dates_base[-1],
        "n_days": D_base,
        "n_symbols": S,
        "n_features": 6,
        "n_labels": 4,
        "feature_names": ["high", "open", "low", "close", "vwap", "volume"],
        "horizons": list(horizons),
        "sw2_vocab": sw2_vocab,
        "dates": dates_base,
        "symbols": symbols,
        "data_stats": {
            "member_median": int(np.median(mem_cnt[mem_cnt > 0])),
            "member_min_2020_plus": int(mem_cnt[[i for i, d in enumerate(dates_base) if d >= "2020-01-01"]].min()),
            "ipo_lt_365d_excluded_rows": ipo_excluded_cnt,
            "ipo_lt_365d_excluded_ratio": round(ipo_excluded_ratio, 6),
            "cs_riskalert_extra_st_rows": st_extra_base,
            "stib_688_st_rows": st_688_base,
            "stib_688_st_symbols": st_688_syms,
            "sw2_coverage_in_member": round(sw2_cov, 6),
            "label_coverage_in_member": lab_cov,
        },
        "files_sha256": {
            fn: BGP._sha256(out_base / fn)
            for fn in ("feat_raw.npy", "labels_raw.npy", "labels_std.npy", "member.npy", "is_st.npy", "sw2_code.npy")
        },
        "complete": True,
    }
    BGP._atomic_json(base_meta, out_base / "meta.json")

    w5_slice = np.ascontiguousarray(w5_6ch_all[w5_start_i:], dtype=np.float32)
    np.save(out_w5 / "feat_w5_raw.npy", w5_slice)
    w5_meta = {
        "source": "gild_normal_quant_polardb",
        "freq": "w5",
        "bar_days": 5,
        "base_offset": int(base_offset),
        "dates_ext": dates_w5,
        "dates": dates_base,
        "symbols": symbols,
        "n_days_ext": len(dates_w5),
        "n_days_base": D_base,
        "n_symbols": S,
        "non_nan_ratio": round(float(np.isfinite(w5_slice).mean()), 6),
        "files_sha256": {"feat_w5_raw.npy": BGP._sha256(out_w5 / "feat_w5_raw.npy")},
        "complete": True,
    }
    BGP._atomic_json(w5_meta, out_w5 / "meta.json")
    BGP._log(
        f"✅ [pack_gild_ipo365] 构建完成 ({time.time()-t0:.1f}s)!\n"
        f"  base: D={D_base}, S={S}, member_med={base_meta['data_stats']['member_median']}, "
        f"ipo<365d剔除={ipo_excluded_ratio:.2%}, lab_cov={lab_cov}\n"
        f"  w5_6ch: base_offset={base_offset} (>=300 支持 60w 零截断), shape={w5_slice.shape}"
    )


if __name__ == "__main__":
    main()
