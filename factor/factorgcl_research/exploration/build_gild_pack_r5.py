#!/usr/bin/env python3
"""FactorGCL r5 纯聚源 (GILD PolarDB gild_normal_quant) 离线训练包构建脚本。

在云端 quant01 (32 vCPU / 247 GiB RAM) 上使用 ~/.venvs/aqh-cpu/bin/python 运行:
  - 仅以 BEGIN READ ONLY 只读事务查询 PolarDB gild_normal_quant, 完全剥离米筐日/周线依赖;
  - 产出三套严格对齐的纯 GILD 离线包 (落盘 /lakebase/panyue/workspace/aqh/factor/panyue/factorgcl_research/cache/pack_gild/):
      1) base/    : 2009-09-01 ~ 2026-12-02 (与 r1/r2/r4 逐日对齐):
                    feat_raw.npy [D,S,6], labels_raw.npy [D,S,4], labels_std.npy [D,S,4],
                    member.npy [D,S], sw2_code.npy [D,S], meta.json (complete=true)
      2) w5_6ch/  : 2009-01-05 ~ 2026-12-02 (base_offset>=160, 支撑 20bar=100d 与 30bar=150d 零截断):
                    feat_w5_raw.npy [D_w5,S,6], meta.json (complete=true)
      3) w5_a158/ : 2008-06-02 ~ 2026-12-02 (5 日滑动周线 5 相位 Qlib Alpha158):
                    feat_bars.npy [D_all,S,158] float32 顺序落盘, meta.json (complete=true)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import os
import re
import time
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
from numpy.lib.stride_tricks import sliding_window_view

EPS = 1e-12
WINDOWS = (5, 10, 20, 30, 60)
ROLL_OPS = (
    "ROC", "MA", "STD", "BETA", "RSQR", "RESI", "MAX", "MIN", "QTLU", "QTLD", "RANK", "RSV",
    "IMAX", "IMIN", "IMXD", "CORR", "CORD", "CNTP", "CNTN", "CNTD", "SUMP", "SUMN", "SUMD",
    "VMA", "VSTD", "WVMA", "VSUMP", "VSUMN", "VSUMD",
)
KBAR = ("KMID", "KLEN", "KMID2", "KUP", "KUP2", "KLOW", "KLOW2", "KSFT", "KSFT2")
PRICE = ("OPEN0", "HIGH0", "LOW0", "VWAP0")
A158_NAMES = KBAR + PRICE + tuple(f"{op}{d}" for op in ROLL_OPS for d in WINDOWS)
assert len(A158_NAMES) == 158

ST_ON_TYPES = {1, 3, 5, 7, 8, 9, 10, 12, 14}
ST_OFF_TYPES = {2, 4, 6, 11, 13, 15}
SW_PRIORITY = {9: 1, 24: 2, 38: 3, 41: 4}
_TRADABLE_RE = re.compile(r"^\d{6}$")
_G: dict[str, Any] = {}


def _log(msg: str) -> None:
    print(f"[gild-pack {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for blk in iter(lambda: fh.read(8 * 1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _atomic_json(obj: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _connect_readonly(settings_path: Path):
    import psycopg2

    cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8"))
    pg = cfg["data_sources"]["gild"]["aliyun_pg"]
    conn = psycopg2.connect(
        host=pg["host"],
        port=int(pg["port"]),
        dbname=pg["database"],
        user=pg["username"],
        password=pg["password"],
        sslmode=pg.get("sslmode", "disable"),
        options="-c default_transaction_read_only=on -c statement_timeout=180000",
    )
    conn.set_session(readonly=True, autocommit=False)
    return conn


# ---------------------------------------------------------------------------
# Alpha158 核心算子 (与 PRISM-VQ build_pack.py / build_pack_weekly.py 逐位一致)
# ---------------------------------------------------------------------------
def _win(x: np.ndarray, d: int) -> np.ndarray:
    pad = np.full((d - 1, x.shape[1]), np.nan)
    return sliding_window_view(np.vstack([pad, x]), d, axis=0)


def _df(x: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame(x)


def r_mean(x, d):
    return _df(x).rolling(d, min_periods=1).mean().to_numpy()


def r_std(x, d):
    return _df(x).rolling(d, min_periods=1).std().to_numpy()


def r_sum(x, d):
    s = _df(x).rolling(d, min_periods=1).sum().to_numpy(copy=True)
    cnt = _df(~np.isnan(x)).rolling(d, min_periods=1).sum().to_numpy()
    s[cnt == 0] = np.nan
    return s


def r_max(x, d):
    return _df(x).rolling(d, min_periods=1).max().to_numpy()


def r_min(x, d):
    return _df(x).rolling(d, min_periods=1).min().to_numpy()


def r_quantile(x, d, q):
    return _df(x).rolling(d, min_periods=1).quantile(q).to_numpy()


def r_rank(x, d):
    out = _df(x).rolling(d, min_periods=1).rank(pct=True).to_numpy(copy=True)
    out[np.isnan(x)] = np.nan
    return out


def r_corr(a, b, d):
    wa, wb = _win(a, d), _win(b, d)
    valid = ~(np.isnan(wa) | np.isnan(wb))
    n = valid.sum(-1).astype(float)
    xa, xb = np.where(valid, wa, 0.0), np.where(valid, wb, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        ma, mb = xa.sum(-1) / n, xb.sum(-1) / n
        da, db = np.where(valid, wa - ma[..., None], 0.0), np.where(valid, wb - mb[..., None], 0.0)
        cov = (da * db).sum(-1)
        va, vb = (da * da).sum(-1), (db * db).sum(-1)
        out = cov / np.sqrt(va * vb)
    out[(n < 2) | (va <= 1e-20) | (vb <= 1e-20)] = np.nan
    return out


def r_regression(y, d):
    w = _win(y, d)
    valid = ~np.isnan(w)
    pos = np.arange(d, dtype=float)
    n = valid.sum(-1).astype(float)
    yv = np.where(valid, w, 0.0)
    xv = np.where(valid, pos, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mx, my = xv.sum(-1) / n, yv.sum(-1) / n
        dx = np.where(valid, pos - mx[..., None], 0.0)
        dy = np.where(valid, w - my[..., None], 0.0)
        sxx, sxy, syy = (dx * dx).sum(-1), (dx * dy).sum(-1), (dy * dy).sum(-1)
        slope = sxy / sxx
        r2 = sxy * sxy / (sxx * syy)
        intercept = my - slope * mx
        resi = y - (intercept + slope * (d - 1))
    bad = (n < 2) | (sxx <= 0)
    slope[bad] = np.nan
    resi[bad] = np.nan
    r2[bad | (syy <= 1e-20)] = np.nan
    return slope, r2, resi


def r_idx(x, d, first_idx, fn):
    w = _win(x, d)
    allnan = np.isnan(w).all(-1)
    filled = np.where(np.isnan(w), -np.inf if fn == "max" else np.inf, w)
    pos = (filled.argmax(-1) if fn == "max" else filled.argmin(-1)).astype(float)
    t = np.arange(x.shape[0])[:, None]
    lead = np.clip(first_idx[None, :] - (t - d + 1), 0, None)
    out = pos + 1.0 - lead
    out[allnan] = np.nan
    return out


def _nan_before_first(x: np.ndarray, first_idx: np.ndarray) -> np.ndarray:
    t = np.arange(x.shape[0])[:, None]
    return np.where(t < first_idx[None, :], np.nan, x)


def alpha158_block(o, h, l, c, v, vwap, first_idx) -> np.ndarray:
    feats: dict[str, np.ndarray] = {}
    hl = h - l + EPS
    feats["KMID"] = (c - o) / o
    feats["KLEN"] = (h - l) / o
    feats["KMID2"] = (c - o) / hl
    feats["KUP"] = (h - np.fmax(o, c)) / o
    feats["KUP2"] = (h - np.fmax(o, c)) / hl
    feats["KLOW"] = (np.fmin(o, c) - l) / o
    feats["KLOW2"] = (np.fmin(o, c) - l) / hl
    feats["KSFT"] = (2 * c - h - l) / o
    feats["KSFT2"] = (2 * c - h - l) / hl
    feats["OPEN0"], feats["HIGH0"], feats["LOW0"], feats["VWAP0"] = o / c, h / c, l / c, vwap / c

    c1 = np.vstack([np.full((1, c.shape[1]), np.nan), c[:-1]])
    v1 = np.vstack([np.full((1, v.shape[1]), np.nan), v[:-1]])
    dc = c - c1
    dv = v - v1
    up = _nan_before_first(np.where(np.isnan(dc), np.nan, np.fmax(dc, 0.0)), first_idx)
    dn = _nan_before_first(np.where(np.isnan(dc), np.nan, np.fmax(-dc, 0.0)), first_idx)
    absdc = np.abs(dc)
    vup = np.where(np.isnan(dv), np.nan, np.fmax(dv, 0.0))
    vdn = np.where(np.isnan(dv), np.nan, np.fmax(-dv, 0.0))
    absdv = np.abs(dv)
    with np.errstate(invalid="ignore"):
        gt = _nan_before_first((c > c1).astype(float), first_idx)
        lt = _nan_before_first((c < c1).astype(float), first_idx)
        logv = np.log(v + 1)
        ret1 = c / c1
        logvr = np.log(v / v1 + 1)
        wv = np.abs(c / c1 - 1) * v

    for d in WINDOWS:
        feats[f"ROC{d}"] = np.vstack([np.full((d, c.shape[1]), np.nan), c[:-d]]) / c
        feats[f"MA{d}"] = r_mean(c, d) / c
        feats[f"STD{d}"] = r_std(c, d) / c
        slope, r2, resi = r_regression(c, d)
        feats[f"BETA{d}"], feats[f"RSQR{d}"], feats[f"RESI{d}"] = slope / c, r2, resi / c
        hmax, lmin = r_max(h, d), r_min(l, d)
        feats[f"MAX{d}"], feats[f"MIN{d}"] = hmax / c, lmin / c
        feats[f"QTLU{d}"] = r_quantile(c, d, 0.8) / c
        feats[f"QTLD{d}"] = r_quantile(c, d, 0.2) / c
        feats[f"RANK{d}"] = r_rank(c, d)
        feats[f"RSV{d}"] = (c - lmin) / (hmax - lmin + EPS)
        imax, imin = r_idx(h, d, first_idx, "max"), r_idx(l, d, first_idx, "min")
        feats[f"IMAX{d}"], feats[f"IMIN{d}"], feats[f"IMXD{d}"] = imax / d, imin / d, (imax - imin) / d
        feats[f"CORR{d}"] = r_corr(c, logv, d)
        feats[f"CORD{d}"] = r_corr(ret1, logvr, d)
        cntp, cntn = r_mean(gt, d), r_mean(lt, d)
        feats[f"CNTP{d}"], feats[f"CNTN{d}"], feats[f"CNTD{d}"] = cntp, cntn, cntp - cntn
        sabs = r_sum(absdc, d) + EPS
        sp, sn = r_sum(up, d), r_sum(dn, d)
        feats[f"SUMP{d}"], feats[f"SUMN{d}"], feats[f"SUMD{d}"] = sp / sabs, sn / sabs, (sp - sn) / sabs
        feats[f"VMA{d}"] = r_mean(v, d) / (v + EPS)
        feats[f"VSTD{d}"] = r_std(v, d) / (v + EPS)
        feats[f"WVMA{d}"] = r_std(wv, d) / (r_mean(wv, d) + EPS)
        vabs = r_sum(absdv, d) + EPS
        vsp, vsn = r_sum(vup, d), r_sum(vdn, d)
        feats[f"VSUMP{d}"], feats[f"VSUMN{d}"], feats[f"VSUMD{d}"] = vsp / vabs, vsn / vabs, (vsp - vsn) / vabs

    out = np.stack([feats[n] for n in A158_NAMES], axis=-1).astype(np.float32)
    out[~np.isfinite(out)] = np.nan
    t = np.arange(out.shape[0])[:, None]
    out[t < first_idx[None, :]] = np.nan
    return out


def aggregate_bars(o, h, l, c, v, amt, n: int):
    D, S = c.shape

    def win(x):
        pad = np.vstack([np.full((n - 1, S), np.nan), x])
        return sliding_window_view(pad, n, axis=0)

    cw = win(c)
    valid = np.isfinite(cw)
    anyv = valid.any(-1)
    first = valid.argmax(-1)
    last = n - 1 - valid[..., ::-1].argmax(-1)
    take = lambda x, pos: np.take_along_axis(win(x), pos[..., None], axis=-1)[..., 0]
    with np.errstate(invalid="ignore", divide="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        ow, cl = take(o, first), take(c, last)
        hw, lw = np.nanmax(win(h), axis=-1), np.nanmin(win(l), axis=-1)
        vw = np.nansum(np.where(valid, win(v), np.nan), axis=-1)
        aw = np.nansum(np.where(valid, win(amt), np.nan), axis=-1)
        vwap = np.where(vw > 0, aw / vw, cl)
    out = [ow, hw, lw, cl, vw, vwap]
    for x in out:
        x[~anyv] = np.nan
    return out


def _a158_worker(blk: tuple[int, int]):
    i, j = blk
    o, h, l, c, v, amt = (_G[k][:, i:j] for k in ("o", "h", "l", "c", "v", "amt"))
    n = _G["n"]
    ow, hw, lw, cw, vw, vwapw = aggregate_bars(o, h, l, c, v, amt, n)
    D, B = cw.shape
    a158 = np.full((D, B, 158), np.nan, dtype=np.float32)
    for p in range(n):
        rows = np.arange(p, D, n)
        if not len(rows):
            continue
        cp = cw[rows]
        has = np.isfinite(cp)
        fi = np.where(has.any(0), has.argmax(0), len(rows)).astype(np.int32)
        a158[rows] = alpha158_block(ow[rows], hw[rows], lw[rows], cp, vw[rows], vwapw[rows], fi)
    # 6ch channel order matching feature_r2_mf: (high, open, low, close, vwap, volume)
    w5_6ch = np.stack([hw, ow, lw, cw, vwapw, vw], axis=-1).astype(np.float32)
    return i, j, w5_6ch, a158


def main() -> None:
    ap = argparse.ArgumentParser(description="从云端聚源 gild_normal_quant 构建 FactorGCL r5 纯 GILD 离线包")
    ap.add_argument("--settings", type=Path, default=Path("/lakebase/panyue/workspace/.secrets/settings.yaml"))
    ap.add_argument("--out-root", type=Path, default=Path("/lakebase/panyue/workspace/aqh/factor/panyue/factorgcl_research/cache/pack_gild"))
    ap.add_argument("--all-start", default="2008-06-01")
    ap.add_argument("--w5-start", default="2009-01-05")
    ap.add_argument("--base-start", default="2009-09-01")
    ap.add_argument("--end", default="2026-12-02")
    ap.add_argument("--workers", type=int, default=24)
    args = ap.parse_args()

    t0 = time.time()
    conn = _connect_readonly(args.settings)
    try:
        cur = conn.cursor()

        # 1) 交易日历 (上交所 83)
        _log("1/6 查询交易日历 qt_tradingdaynew 与 A 股代码轴 secumain...")
        cur.execute(
            "SELECT tradingdate::date FROM qt_tradingdaynew "
            "WHERE secumarket = 83 AND iftradingday = 1 AND tradingdate >= %s AND tradingdate <= '2026-12-31' "
            "ORDER BY tradingdate",
            (args.all_start,),
        )
        cal_ext = [str(r[0])[:10] for r in cur.fetchall()]
        cal_end_idx = max(i for i, d in enumerate(cal_ext) if d <= args.end)
        dates_all = cal_ext[: cal_end_idx + 1]
        # 保留末端额外几个交易日用于标签前瞻 (若有)
        dates_with_fut = cal_ext[: min(len(cal_ext), cal_end_idx + 25)]
        d_map_fut = {d: i for i, d in enumerate(dates_with_fut)}
        D_fut = len(dates_with_fut)
        D_all = len(dates_all)
        base_start_i = next(i for i, d in enumerate(dates_all) if d >= args.base_start)
        w5_start_i = next(i for i, d in enumerate(dates_all) if d >= args.w5_start)
        dates_base = dates_all[base_start_i:]
        dates_w5 = dates_all[w5_start_i:]
        D_base = len(dates_base)
        _log(
            f"日历: all={D_all} ({dates_all[0]}~{dates_all[-1]}), "
            f"w5={len(dates_w5)} (base_offset={base_start_i - w5_start_i}), "
            f"base={D_base} ({dates_base[0]}~{dates_base[-1]}), fut_ext={D_fut}"
        )

        # 2) SecuMain: A 股 + 科创板 CDR (沪深 83/90, 6 位纯数字)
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
            if not _TRADABLE_RE.match(sc_s):
                continue
            sym = sc_s + (".XSHG" if int(sm) == 83 else ".XSHE")
            ic_to_sym[int(ic)] = sym
            if cc is not None:
                comp_to_syms.setdefault(int(cc), []).append(sym)
            sym_listed[sym] = str(ld)[:10] if ld is not None else None
        all_ics = sorted(ic_to_sym.keys())
        _log(f"SecuMain A 股+CDR 有效代码: {len(all_ics)}")

        # 3) 逐年拉取 qt_dailyquote + 全量拉取 lc_stibdailyquote
        _log("2/6 查询日行情 qt_dailyquote ∪ lc_stibdailyquote (2008~2026)...")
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
        _log(f"行情合并完成: {len(qdf):,} 行, 活跃股票数 S={S} ({time.time()-t0:.1f}s)")

        # 填充 [D_fut, S] 原始行情矩阵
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

        # 4) 后复权因子 ratioadjustingfactor (qt_adjustingfactor ∪ lc_stibadjustingfactor)
        _log("3/6 查询比例后复权因子 qt_adjustingfactor ∪ lc_stibadjustingfactor...")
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
            dts = grp["dt"].to_numpy(dtype="U10")
            vals = grp["af"].to_numpy(dtype=np.float64)
            pos = np.searchsorted(cal_fut_arr, dts, side="left")
            # 沿日历分段赋值 (最后一个 <= d 的 exdividate 生效)
            for k in range(len(pos)):
                p0 = int(pos[k])
                p1 = int(pos[k + 1]) if k + 1 < len(pos) else D_fut
                if p0 < D_fut and p1 > p0:
                    adj_mat[p0:p1, col_j] = vals[k]
        del adj_rows, adf

        # 5) ST 特别处理状态机 (lc_specialtrade)
        _log("4/6 查询 ST 状态 lc_specialtrade 与 PIT 申万二级行业...")
        cur.execute(
            "SELECT innercode, specialtradetime::date, specialtradetype FROM lc_specialtrade "
            "WHERE innercode = ANY(%s) AND specialtradetime IS NOT NULL ORDER BY innercode, specialtradetime, id",
            (all_ics,),
        )
        st_rows = cur.fetchall()
        is_st = np.zeros((D_fut, S), dtype=bool)
        st_df = pd.DataFrame(st_rows, columns=["ic", "dt", "tp"])
        st_df["sym"] = st_df["ic"].map(ic_to_sym)
        st_df = st_df[st_df["sym"].isin(s_map)].copy()
        st_df["dt"] = st_df["dt"].astype(str).str.slice(0, 10)
        for sym, grp in st_df.groupby("sym", sort=False):
            col_j = s_map[sym]
            cur_st = False
            prev_p = 0
            for dt_s, tp in zip(grp["dt"].to_numpy(), grp["tp"].to_numpy()):
                p = int(np.searchsorted(cal_fut_arr, dt_s, side="left"))
                if p > prev_p and prev_p < D_fut:
                    is_st[prev_p : min(p, D_fut), col_j] = cur_st
                tp_i = int(tp)
                if tp_i in ST_ON_TYPES:
                    cur_st = True
                elif tp_i in ST_OFF_TYPES:
                    cur_st = False
                prev_p = min(p, D_fut)
            if prev_p < D_fut:
                is_st[prev_p:D_fut, col_j] = cur_st
        del st_rows, st_df

        # 6) PIT 申万二级行业 (lc_exgindustry ∪ lc_stibexgindustry standard 9/24/38 + lc_exgindchange standard 41)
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
        ind_df["prio"] = ind_df["std"].astype(int).map(SW_PRIORITY).fillna(0).astype(int)
        ind_df["s_dt"] = ind_df["s_dt"].astype(str).str.slice(0, 10)
        ind_df["e_dt"] = ind_df["e_dt"].apply(lambda x: str(x)[:10] if x is not None and pd.notna(x) else "9999-12-31")
        ind_df["sw2_str"] = ind_df["sw2"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)

        sw2_vocab = sorted(ind_df["sw2_str"].unique().tolist())
        sw2_vmap = {code: idx for idx, code in enumerate(sw2_vocab)}
        sw2_base = np.full((D_base, S), -1, dtype=np.int32)
        cal_base_arr = np.asarray(dates_base, dtype="U10")
        ind_df = ind_df.sort_values(["prio", "s_dt"])  # 低优先级先写, 高优先级(如41)覆盖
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

    # -----------------------------------------------------------------------
    # 构造后复权行情、可投掩码 member、4 周期 VWAP 标签与 6ch/Alpha158 离线包
    # -----------------------------------------------------------------------
    _log("5/6 计算后复权行情、member 掩码与 4 周期 VWAP 标准化标签...")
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

    # 上市满 60 交易日判定 (使用 secumain.listeddate 或首个有效行情日)
    first_valid_q = np.where((~dead).any(axis=0), (~dead).argmax(axis=0), D_fut)
    listed_ok = np.zeros((D_fut, S), dtype=bool)
    for j, sym in enumerate(symbols):
        ld = sym_listed.get(sym)
        if ld is not None and ld < dates_with_fut[0]:
            listed_ok[:, j] = True
        else:
            p0 = int(np.searchsorted(cal_fut_arr, ld, side="left")) if ld is not None else int(first_valid_q[j])
            p0 = min(p0, int(first_valid_q[j]))
            if p0 + 60 < D_fut:
                listed_ok[p0 + 60 :, j] = True

    member_fut = listed_ok & (~dead) & (~is_st)
    member_base = member_fut[base_start_i : base_start_i + D_base]

    # 4 周期前瞻 VWAP 收益标签: ret_h[t] = vwap_adj[t+1+h] / vwap_adj[t+1] - 1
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
            r_clean = np.where(ok, ret, np.nan)
            lab_raw[d_rel, :, hi] = r_clean.astype(np.float32)
            m_ok = member_base[d_rel] & ok
            if int(m_ok.sum()) >= 20:
                vals = r_clean[m_ok]
                mu = float(np.mean(vals))
                sd = float(np.std(vals))
                if sd > 1e-12:
                    z = np.clip((vals - mu) / sd, -10.0, 10.0)
                    lab_std[d_rel, m_ok, hi] = z.astype(np.float32)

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

    # 并行计算 5 日滑动周线 6ch + 5 相位周线 Alpha158
    _log(f"6/6 启动 {args.workers} 进程计算 5 日滑动周线 6ch 与 158 维周线 Alpha158 (D_all={D_all}, S={S})...")
    t_a158 = time.time()
    _G.update(
        o=o_adj[:D_all],
        h=h_adj[:D_all],
        l=l_adj[:D_all],
        c=c_adj[:D_all],
        v=v_adj[:D_all],
        amt=amt_clean[:D_all],
        n=5,
    )
    block = 32
    blocks = [(i, min(S, i + block)) for i in range(0, S, block)]
    w5_6ch_all = np.empty((D_all, S, 6), dtype=np.float32)
    w5_a158_all = np.empty((D_all, S, 158), dtype=np.float32)
    with mp.get_context("fork").Pool(args.workers) as pool:
        for k, (i, j, arr6, arr158) in enumerate(pool.imap_unordered(_a158_worker, blocks)):
            w5_6ch_all[:, i:j, :] = arr6
            w5_a158_all[:, i:j, :] = arr158
            if (k + 1) % 30 == 0 or (k + 1) == len(blocks):
                _log(f"  周线 Alpha158 进度: {k+1}/{len(blocks)} 块 ({time.time()-t_a158:.1f}s)")

    # 顺序落盘三套离线包 (dl-train 纪律: PolarFS 严禁跨步 memmap, 内存拼好后 np.save 顺序写盘)
    out_base = args.out_root / "base"
    out_w5 = args.out_root / "w5_6ch"
    out_a158 = args.out_root / "w5_a158"
    for d in (out_base, out_w5, out_a158):
        d.mkdir(parents=True, exist_ok=True)

    _log("顺序写盘 base / w5_6ch / w5_a158...")
    np.save(out_base / "feat_raw.npy", feat_d1_base)
    np.save(out_base / "labels_raw.npy", lab_raw)
    np.save(out_base / "labels_std.npy", lab_std)
    np.save(out_base / "member.npy", member_base)
    np.save(out_base / "sw2_code.npy", sw2_base)

    mem_cnt = member_base.sum(axis=1)
    sw2_cov = float((sw2_base[member_base] >= 0).mean()) if member_base.any() else 0.0
    lab_cov = {f"{h}d": round(float(np.isfinite(lab_std[:, :, hi])[member_base].mean()), 6) for hi, h in enumerate(horizons)}
    base_meta = {
        "source": "gild_normal_quant_polardb",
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
            "sw2_coverage_in_member": round(sw2_cov, 6),
            "label_coverage_in_member": lab_cov,
            "st_ratio_in_trading": round(float(is_st[base_start_i : base_start_i + D_base][~dead[base_start_i : base_start_i + D_base]].mean()), 6),
        },
        "files_sha256": {
            fn: _sha256(out_base / fn)
            for fn in ("feat_raw.npy", "labels_raw.npy", "labels_std.npy", "member.npy", "sw2_code.npy")
        },
        "complete": True,
    }
    _atomic_json(base_meta, out_base / "meta.json")

    w5_slice = np.ascontiguousarray(w5_6ch_all[w5_start_i:], dtype=np.float32)
    np.save(out_w5 / "feat_w5_raw.npy", w5_slice)
    w5_meta = {
        "source": "gild_normal_quant_polardb",
        "freq": "w5",
        "bar_days": 5,
        "base_offset": int(base_start_i - w5_start_i),
        "dates_ext": dates_w5,
        "dates": dates_base,
        "symbols": symbols,
        "n_days_ext": len(dates_w5),
        "n_days_base": D_base,
        "n_symbols": S,
        "non_nan_ratio": round(float(np.isfinite(w5_slice).mean()), 6),
        "files_sha256": {"feat_w5_raw.npy": _sha256(out_w5 / "feat_w5_raw.npy")},
        "complete": True,
    }
    _atomic_json(w5_meta, out_w5 / "meta.json")

    np.save(out_a158 / "feat_bars.npy", w5_a158_all)
    a158_meta = {
        "source": "gild_normal_quant_polardb",
        "freq": "w5_a158",
        "bar_days": 5,
        "dates": dates_all,
        "symbols": symbols,
        "feature_names": list(A158_NAMES),
        "n_days": D_all,
        "n_symbols": S,
        "n_features": 158,
        "non_nan_ratio": round(float(np.isfinite(w5_a158_all[base_start_i:]).mean()), 6),
        "files_sha256": {"feat_bars.npy": _sha256(out_a158 / "feat_bars.npy")},
        "complete": True,
    }
    _atomic_json(a158_meta, out_a158 / "meta.json")

    _log(
        f"✅ 纯 GILD 离线包构建完成 ({time.time()-t0:.1f}s)!\n"
        f"  base: D={D_base} ({dates_base[0]}~{dates_base[-1]}), S={S}, "
        f"member_med={base_meta['data_stats']['member_median']}, "
        f"sw2_cov={sw2_cov:.4%}, lab_cov={lab_cov}\n"
        f"  w5_6ch: base_offset={w5_meta['base_offset']}, shape={w5_slice.shape}, non_nan={w5_meta['non_nan_ratio']:.4%}\n"
        f"  w5_a158: shape={w5_a158_all.shape}, non_nan(base)={a158_meta['non_nan_ratio']:.4%}"
    )


if __name__ == "__main__":
    main()
