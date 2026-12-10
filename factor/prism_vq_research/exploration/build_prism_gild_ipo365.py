#!/usr/bin/env python3
"""PRISM-VQ r10 纯阿里云聚源 (GILD PolarDB) + Lakebase public 1min + IPO365 标准股票池离线包构建脚本。

核心约束 (严格遵循 dl-train §2/§3 与用户 2026-12-10 裁定):
  1. 零米筐依赖:
     - 日线 (d1) / 5日滑动周线 (w5) / 复权因子 / ST / 上市日期 / PIT 申万一级行业 / 宽基成分全部只读查询
       阿里云 PolarDB `gild_normal_quant`；
     - 30 分钟线 (m30) 预留 `build-m30-from-1min` 与 `verify-1min-sample` 子命令，直接消费 Lakebase 公共
       `/lakebase/public/data/minData/<YYYYMMDD>.parquet` 并结合聚源后复权因子与日线对账；
  2. 标准股票池三项硬约束 (与 FACTORGCL r6 `gild_cn_eq_stock_universe_1d_tradable_ipo365_member` 逐位同源):
     - 非停牌 (`~dead`) & 非 ST/*ST (`~is_st`) & 上市满 365 自然日 (`(biz_date - listed_date).days >= 365`);
     - 训练前双重生效: `member.npy` 剔除三类标的, 且 `labels.npy[~member]` 强制置 `NaN`!
  3. PolarFS 顺序写盘纪律: 全量 float32 特征在主机 RAM 拼装完毕后一次性 `np.save` 顺序落盘，严禁跨步 memmap 写。

子命令:
  build                从 PolarDB 构建 d1 + w5 Alpha158 离线包与纯聚源回测包 gild_bt_bundle.npz
  verify-1min-sample   用 Lakebase public 1min 现有全市场日文件 (如 20261208/20261209) 实测 1min→30m 聚合与聚源日线对账
  build-m30-from-1min  当 Lakebase public 1min 全历史补齐后，按 d1 同一日期×股票轴构建 m30 Alpha158 离线包
  selftest             本地 CPU 合成数据全链路自测 (IPO365 剔除 / 标签隔离 / w5 相位 / 1min→30m 8 时段聚合)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import os
import re
import sys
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
FEATURE_NAMES = KBAR + PRICE + tuple(f"{op}{d}" for op in ROLL_OPS for d in WINDOWS)
assert len(FEATURE_NAMES) == 158

ST_ON_TYPES = {1, 3, 5, 7, 8, 9, 10, 12, 14}
ST_OFF_TYPES = {2, 4, 6, 11, 13, 15}
SW_PRIORITY = {9: 1, 24: 2, 38: 3, 41: 4}
_TRADABLE_RE = re.compile(r"^\d{6}$")
N_LABELS = 20  # RET_1D..RET_20D: labels[..., h] = C_{t+h+1}/C_{t+1} - 1 (h=4->5d, 9->10d, 19->20d)
UNIVERSE_MATRIX_NAME = "gild_cn_eq_stock_universe_1d_tradable_ipo365_member"

# 8 个 30 分钟固定时钟边界 (1min 时间戳 HHMMSS 整数闭区间, 93000 集合竞价并入 slot0)
SLOT_BOUNDS: tuple[tuple[int, int], ...] = (
    (93000, 100000),
    (100001, 103000),
    (103001, 110000),
    (110001, 113000),
    (130000, 133000),
    (133001, 140000),
    (140001, 143000),
    (143001, 150000),
)

_G: dict[str, Any] = {}


def _log(msg: str) -> None:
    print(f"[prism-gild-pack {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for blk in iter(lambda: fh.read(8 * 1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _atomic_json(obj: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _atomic_npy(arr: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.tmp.npy")
    np.save(tmp, arr)
    os.replace(tmp, path)


def _connect_readonly(settings_path: Path):
    """兼容 psycopg (v3) 与 psycopg2 (v2) 的严格只读连接。"""
    cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8"))
    pg = cfg["data_sources"]["gild"]["aliyun_pg"]
    kw = dict(
        host=pg["host"],
        port=int(pg["port"]),
        dbname=pg["database"],
        user=pg["username"],
        password=pg["password"],
        sslmode=pg.get("sslmode", "disable"),
        options="-c default_transaction_read_only=on -c statement_timeout=180000",
    )
    try:
        import psycopg  # type: ignore

        conn = psycopg.connect(**kw)
        conn.read_only = True
        conn.autocommit = False
        return conn
    except ImportError:
        import psycopg2  # type: ignore

        conn = psycopg2.connect(**kw)
        conn.set_session(readonly=True, autocommit=False)
        return conn


# ---------------------------------------------------------------------------
# 核心纯函数: 标准股票池 (IPO365 + ST + 停牌) 与标签隔离
# ---------------------------------------------------------------------------
def compute_ipo365_member(
    dates: list[str],
    symbols: list[str],
    dead: np.ndarray,
    is_st: np.ndarray,
    sym_listed: dict[str, str | None],
    min_listing_days: int = 365,
) -> tuple[np.ndarray, np.ndarray]:
    """返回 (member_ipo365 [D,S] bool, listed_ok [D,S] bool)。显式按 datetime64[D] 计算自然日差。"""
    D, S = dead.shape
    cal_days = np.asarray(dates, dtype="datetime64[D]").astype(np.int64)
    first_valid = np.where((~dead).any(axis=0), (~dead).argmax(axis=0), D)
    listed_ok = np.zeros((D, S), dtype=bool)
    min_d = int(min_listing_days)
    for j, sym in enumerate(symbols):
        ld_s = sym_listed.get(sym)
        if ld_s:
            ld_day = int(np.datetime64(ld_s[:10], "D").astype(np.int64))
        elif first_valid[j] < D:
            ld_day = int(cal_days[first_valid[j]])
        else:
            continue
        listed_ok[:, j] = (cal_days - ld_day) >= min_d
    member = listed_ok & (~dead) & (~is_st)
    return member, listed_ok


def compute_masked_labels(c_adj_fut: np.ndarray, member_base: np.ndarray, n_labels: int = N_LABELS) -> np.ndarray:
    """PRISM-VQ 远期收益 labels[..., h] = C_{t+h+1}/C_{t+1} - 1; 所有 ~member_base 格严格置 NaN!"""
    D_base, S = member_base.shape
    D_fut = c_adj_fut.shape[0]
    labels = np.full((D_base, S, n_labels), np.nan, dtype=np.float32)
    with np.errstate(invalid="ignore", divide="ignore"):
        c1 = c_adj_fut[1 : D_base + 1] if D_base + 1 <= D_fut else None
        for hh in range(n_labels):
            hi_end = min(D_base, D_fut - hh - 1)
            if hi_end <= 0:
                continue
            p1 = c_adj_fut[1 : hi_end + 1]
            p2 = c_adj_fut[hh + 1 : hi_end + hh + 1]
            ret = p2 / p1 - 1.0
            ok = np.isfinite(ret) & (p1 > 0) & (p2 > 0) & (ret > -0.95) & (ret < 5.0)
            m_ok = member_base[:hi_end] & ok
            out_slice = np.full((hi_end, S), np.nan, dtype=np.float32)
            out_slice[m_ok] = ret[m_ok].astype(np.float32)
            labels[:hi_end, :, hh] = out_slice
    assert not np.isfinite(labels[~member_base]).any(), "BUG: 非标准股票池格含有限标签!"
    return labels


# ---------------------------------------------------------------------------
# 自包含 Qlib Alpha158 与 5日滑动周线聚合 (逐位对齐 build_pack.py / build_pack_weekly.py)
# ---------------------------------------------------------------------------
def _win(x: np.ndarray, d: int) -> np.ndarray:
    pad = np.full((d - 1, x.shape[1]), np.nan)
    return sliding_window_view(np.vstack([pad, x]), d, axis=0)


def _df(x: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame(x)


def _r_mean(x, d):
    return _df(x).rolling(d, min_periods=1).mean().to_numpy()


def _r_std(x, d):
    return _df(x).rolling(d, min_periods=1).std().to_numpy()


def _r_sum(x, d):
    s = _df(x).rolling(d, min_periods=1).sum().to_numpy(copy=True)
    cnt = _df(~np.isnan(x)).rolling(d, min_periods=1).sum().to_numpy()
    s[cnt == 0] = np.nan
    return s


def _r_max(x, d):
    return _df(x).rolling(d, min_periods=1).max().to_numpy()


def _r_min(x, d):
    return _df(x).rolling(d, min_periods=1).min().to_numpy()


def _r_quantile(x, d, q):
    return _df(x).rolling(d, min_periods=1).quantile(q).to_numpy()


def _r_rank(x, d):
    out = _df(x).rolling(d, min_periods=1).rank(pct=True).to_numpy(copy=True)
    out[np.isnan(x)] = np.nan
    return out


def _r_corr(a, b, d):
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


def _r_regression(y, d):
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


def _r_idx(x, d, first_idx, fn):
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
        feats[f"MA{d}"] = _r_mean(c, d) / c
        feats[f"STD{d}"] = _r_std(c, d) / c
        slope, r2, resi = _r_regression(c, d)
        feats[f"BETA{d}"], feats[f"RSQR{d}"], feats[f"RESI{d}"] = slope / c, r2, resi / c
        hmax, lmin = _r_max(h, d), _r_min(l, d)
        feats[f"MAX{d}"], feats[f"MIN{d}"] = hmax / c, lmin / c
        feats[f"QTLU{d}"] = _r_quantile(c, d, 0.8) / c
        feats[f"QTLD{d}"] = _r_quantile(c, d, 0.2) / c
        feats[f"RANK{d}"] = _r_rank(c, d)
        feats[f"RSV{d}"] = (c - lmin) / (hmax - lmin + EPS)
        imax, imin = _r_idx(h, d, first_idx, "max"), _r_idx(l, d, first_idx, "min")
        feats[f"IMAX{d}"], feats[f"IMIN{d}"], feats[f"IMXD{d}"] = imax / d, imin / d, (imax - imin) / d
        feats[f"CORR{d}"] = _r_corr(c, logv, d)
        feats[f"CORD{d}"] = _r_corr(ret1, logvr, d)
        cntp, cntn = _r_mean(gt, d), _r_mean(lt, d)
        feats[f"CNTP{d}"], feats[f"CNTN{d}"], feats[f"CNTD{d}"] = cntp, cntn, cntp - cntn
        sabs = _r_sum(absdc, d) + EPS
        sp, sn = _r_sum(up, d), _r_sum(dn, d)
        feats[f"SUMP{d}"], feats[f"SUMN{d}"], feats[f"SUMD{d}"] = sp / sabs, sn / sabs, (sp - sn) / sabs
        feats[f"VMA{d}"] = _r_mean(v, d) / (v + EPS)
        feats[f"VSTD{d}"] = _r_std(v, d) / (v + EPS)
        feats[f"WVMA{d}"] = _r_std(wv, d) / (_r_mean(wv, d) + EPS)
        vabs = _r_sum(absdv, d) + EPS
        vsp, vsn = _r_sum(vup, d), _r_sum(vdn, d)
        feats[f"VSUMP{d}"], feats[f"VSUMN{d}"], feats[f"VSUMD{d}"] = vsp / vabs, vsn / vabs, (vsp - vsn) / vabs

    out = np.stack([feats[n] for n in FEATURE_NAMES], axis=-1).astype(np.float32)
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
    take = lambda x, pos: np.take_along_axis(win(x), pos[..., None], axis=-1)[..., 0]  # noqa: E731
    with np.errstate(invalid="ignore", divide="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        ow, cl = take(o, first), take(c, last)
        hw, lw = np.nanmax(win(h), axis=-1), np.nanmin(win(l), axis=-1)
        vw = np.nansum(np.where(valid, win(v), np.nan), axis=-1)
        aw = np.nansum(np.where(valid, win(amt), np.nan), axis=-1)
        vwap = aw / vw
    out = [ow, hw, lw, cl, vw, vwap]
    for x in out:
        x[~anyv] = np.nan
    return out


def phase_features(o, h, l, c, v, vwap, n: int) -> np.ndarray:
    D, S = c.shape
    out = np.full((D, S, len(FEATURE_NAMES)), np.nan, dtype=np.float32)
    for p in range(n):
        rows = np.arange(p, D, n)
        if not len(rows):
            continue
        cp = c[rows]
        has = np.isfinite(cp)
        fi = np.where(has.any(0), has.argmax(0), len(rows)).astype(np.int32)
        out[rows] = alpha158_block(o[rows], h[rows], l[rows], cp, v[rows], vwap[rows], fi)
    return out


# ---------------------------------------------------------------------------
# 多进程 Alpha158 计算 (主机 RAM 拼装 -> 单次顺序 np.save)
# ---------------------------------------------------------------------------
def _d1_worker(blk: tuple[int, int]):
    i, j = blk
    g = _G
    arr = alpha158_block(
        g["o"][:, i:j],
        g["h"][:, i:j],
        g["l"][:, i:j],
        g["c"][:, i:j],
        g["v"][:, i:j],
        g["vwap"][:, i:j],
        g["first_idx"][i:j],
    ).astype(np.float32, copy=False)
    return i, j, arr


def _w5_worker(blk: tuple[int, int]):
    i, j = blk
    g = _G
    agg = aggregate_bars(
        g["o"][:, i:j],
        g["h"][:, i:j],
        g["l"][:, i:j],
        g["c"][:, i:j],
        g["v"][:, i:j],
        g["amt"][:, i:j],
        5,
    )
    arr = phase_features(*agg, 5).astype(np.float32, copy=False)
    return i, j, arr


def _m30_worker(blk: tuple[int, int]):
    i, j = blk
    g = _G
    arr = alpha158_block(
        g["o"][:, i:j],
        g["h"][:, i:j],
        g["l"][:, i:j],
        g["c"][:, i:j],
        g["v"][:, i:j],
        g["vwap"][:, i:j],
        g["first_idx"][i:j],
    ).astype(np.float32, copy=False)
    return i, j, arr


def _parallel_compute(worker_fn, D_out: int, S: int, workers: int, block: int, label: str) -> np.ndarray:
    feat = np.empty((D_out, S, len(FEATURE_NAMES)), dtype=np.float32)
    blocks = [(i, min(S, i + block)) for i in range(0, S, block)]
    t0 = time.time()
    if workers > 1:
        with mp.get_context("fork").Pool(workers) as pool:
            for k, (i, j, arr) in enumerate(pool.imap_unordered(worker_fn, blocks)):
                feat[:, i:j, :] = arr
                if k % 20 == 0 or k == len(blocks) - 1:
                    _log(f"  [{label}] {k + 1}/{len(blocks)} 块完成 ({time.time() - t0:.1f}s)")
    else:
        for k, (i, j, arr) in enumerate(map(worker_fn, blocks)):
            feat[:, i:j, :] = arr
    return feat


# ---------------------------------------------------------------------------
# Lakebase public 1min -> 8×30m 聚合工具 (预留标准接口)
# ---------------------------------------------------------------------------
def stockid_to_symbol(stock_id: str) -> str | None:
    """将 Lakebase public 1min 的 StockID (如 SH600000 / SZ000002) 映射为 AQH 标准代码。"""
    s = str(stock_id).strip().upper()
    if len(s) == 8 and s[:2] == "SH" and s[2:].isdigit():
        return f"{s[2:]}.XSHG"
    if len(s) == 8 and s[:2] == "SZ" and s[2:].isdigit():
        return f"{s[2:]}.XSHE"
    return None


def _time_to_slot(time_int: np.ndarray) -> np.ndarray:
    """将 1min 时间整数 HHMMSS 映射到 0..7 固定 30m 时段 (不在时段内记 -1)。"""
    slot = np.full(time_int.shape, -1, dtype=np.int8)
    for k, (lo, hi) in enumerate(SLOT_BOUNDS):
        slot[(time_int >= lo) & (time_int <= hi)] = k
    return slot


def aggregate_day_1min_to_30m(
    df_1min: pd.DataFrame,
    s_map: dict[str, int],
    n_symbols: int,
) -> dict[str, np.ndarray]:
    """将单日 Lakebase public 1min DataFrame 聚合为 8 个 30 分钟时段 [8, S] float64 (不复权)。"""
    cols_need = ["StockID", "时间", "开盘价", "最高价", "最低价", "收盘价", "成交量", "成交金额"]
    out = {k: np.full((8, n_symbols), np.nan, dtype=np.float64) for k in ("open", "high", "low", "close", "volume", "amount")}
    if df_1min.empty:
        return out
    sub = df_1min[cols_need].copy()
    sub["sym"] = sub["StockID"].map(stockid_to_symbol)
    sub = sub[sub["sym"].isin(s_map)].copy()
    if sub.empty:
        return out
    t_int = pd.to_numeric(sub["时间"], errors="coerce").fillna(-1).to_numpy(dtype=np.int64)
    sub["slot"] = _time_to_slot(t_int)
    sub = sub[sub["slot"] >= 0].copy()
    if sub.empty:
        return out
    sub["si"] = sub["sym"].map(s_map).to_numpy(dtype=np.int64)
    sub = sub.sort_values(["si", "slot", "时间"], kind="mergesort")
    # 剔除无效价格行后再聚合; 成交量/成交额保留 0
    for c in ("开盘价", "最高价", "最低价", "收盘价", "成交量", "成交金额"):
        sub[c] = pd.to_numeric(sub[c], errors="coerce")
    g = sub.groupby(["slot", "si"], sort=False)
    agg = pd.DataFrame({
        "open": g["开盘价"].first(),
        "high": g["最高价"].max(),
        "low": g["最低价"].min(),
        "close": g["收盘价"].last(),
        "volume": g["成交量"].sum(),
        "amount": g["成交金额"].sum(),
    }).reset_index()
    sl = agg["slot"].to_numpy(dtype=np.int64)
    si = agg["si"].to_numpy(dtype=np.int64)
    for k in out:
        out[k][sl, si] = agg[k].to_numpy(dtype=np.float64)
    return out


# ---------------------------------------------------------------------------
# 子命令 1: build (纯聚源 PolarDB -> d1 + w5 + gild_bt_bundle.npz)
# ---------------------------------------------------------------------------
def cmd_build(args: argparse.Namespace) -> int:
    t0 = time.time()
    conn = _connect_readonly(args.settings)
    try:
        cur = conn.cursor()
        _log("1/6 查询聚源交易日历 qt_tradingdaynew 与最新行情日期...")
        if args.end == "auto":
            cur.execute("SELECT MAX(tradingday::date) FROM qt_dailyquote WHERE tradingday >= '2026-01-01'")
            end_date = str(cur.fetchone()[0])[:10]
        else:
            end_date = args.end
        cur.execute(
            "SELECT tradingdate::date FROM qt_tradingdaynew "
            "WHERE secumarket = 83 AND iftradingday = 1 AND tradingdate >= %s AND tradingdate <= '2027-12-31' "
            "ORDER BY tradingdate",
            (args.start,),
        )
        cal_ext = [str(r[0])[:10] for r in cur.fetchall()]
        end_idx = max(i for i, d in enumerate(cal_ext) if d <= end_date)
        dates = cal_ext[: end_idx + 1]
        dates_fut = cal_ext[: min(len(cal_ext), end_idx + 25)]
        d_map_fut = {d: i for i, d in enumerate(dates_fut)}
        D = len(dates)
        D_fut = len(dates_fut)
        cal_arr = np.asarray(dates, dtype="U10")
        cal_fut_arr = np.asarray(dates_fut, dtype="U10")
        _log(f"交易日历: D={D} ({dates[0]} ~ {dates[-1]}), D_fut={D_fut}")

        cur.execute(
            "SELECT innercode, companycode, secucode, secumarket, listeddate::date "
            "FROM secumain WHERE secucategory IN (1, 41) AND secumarket IN (83, 90) ORDER BY innercode"
        )
        ic_to_sym: dict[int, str] = {}
        comp_to_syms: dict[int, list[str]] = {}
        sym_listed: dict[str, str | None] = {}
        for ic, cc, sc, sm, ld in cur.fetchall():
            sc_s = str(sc).strip()
            if not _TRADABLE_RE.match(sc_s):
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

        _log("2/6 查询日行情 qt_dailyquote ∪ lc_stibdailyquote (含 prevcloseprice)...")
        q_chunks = []
        y0 = int(args.start[:4])
        y1 = int(end_date[:4])
        for yr in range(y0, y1 + 1):
            cur.execute(
                "SELECT innercode, tradingday::date, openprice, highprice, lowprice, closeprice, prevcloseprice, turnovervolume, turnovervalue "
                "FROM qt_dailyquote WHERE tradingday >= %s AND tradingday <= %s AND innercode = ANY(%s)",
                (f"{yr}-01-01", f"{yr}-12-31", all_ics),
            )
            rr = cur.fetchall()
            if rr:
                q_chunks.append(pd.DataFrame(rr, columns=["ic", "dt", "o", "h", "l", "c", "pc", "v", "amt"]))
        cur.execute(
            "SELECT innercode, tradingday::date, openprice, highprice, lowprice, closeprice, prevcloseprice, turnovervolume, turnovervalue "
            "FROM lc_stibdailyquote WHERE tradingday >= %s AND tradingday <= %s AND innercode = ANY(%s)",
            (args.start, dates_fut[-1], all_ics),
        )
        stib_rows = cur.fetchall()
        if stib_rows:
            q_chunks.append(pd.DataFrame(stib_rows, columns=["ic", "dt", "o", "h", "l", "c", "pc", "v", "amt"]))
        qdf = pd.concat(q_chunks, ignore_index=True)
        del q_chunks, stib_rows
        qdf["dt"] = qdf["dt"].astype(str).str.slice(0, 10)
        qdf = qdf[qdf["dt"].isin(d_map_fut)]
        qdf["sym"] = qdf["ic"].map(ic_to_sym)
        qdf = qdf.dropna(subset=["sym"])
        symbols = sorted(qdf["sym"].unique().tolist())
        if args.max_symbols > 0:
            symbols = symbols[: args.max_symbols]
            qdf = qdf[qdf["sym"].isin(symbols)]
        s_map = {s: i for i, s in enumerate(symbols)}
        S = len(symbols)
        _log(f"行情合并完成: {len(qdf):,} 行, S={S} ({time.time() - t0:.1f}s)")

        o_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        h_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        l_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        c_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        pc_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        v_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        amt_raw = np.full((D_fut, S), np.nan, dtype=np.float64)
        di = qdf["dt"].map(d_map_fut).to_numpy(dtype=np.int64)
        si = qdf["sym"].map(s_map).to_numpy(dtype=np.int64)
        o_raw[di, si] = pd.to_numeric(qdf["o"], errors="coerce").to_numpy(dtype=np.float64)
        h_raw[di, si] = pd.to_numeric(qdf["h"], errors="coerce").to_numpy(dtype=np.float64)
        l_raw[di, si] = pd.to_numeric(qdf["l"], errors="coerce").to_numpy(dtype=np.float64)
        c_raw[di, si] = pd.to_numeric(qdf["c"], errors="coerce").to_numpy(dtype=np.float64)
        pc_raw[di, si] = pd.to_numeric(qdf["pc"], errors="coerce").to_numpy(dtype=np.float64)
        v_raw[di, si] = pd.to_numeric(qdf["v"], errors="coerce").to_numpy(dtype=np.float64)
        amt_raw[di, si] = pd.to_numeric(qdf["amt"], errors="coerce").to_numpy(dtype=np.float64)
        del qdf, di, si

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
        adf = pd.DataFrame(adj_rows, columns=["ic", "dt", "af"])
        adf["sym"] = adf["ic"].map(ic_to_sym)
        adf = adf[adf["sym"].isin(s_map)].copy()
        adf["dt"] = adf["dt"].astype(str).str.slice(0, 10)
        adf["af"] = pd.to_numeric(adf["af"], errors="coerce")
        adf = adf.dropna(subset=["af"]).sort_values(["sym", "dt"])
        for sym, grp in adf.groupby("sym", sort=False):
            cj = s_map[sym]
            pos = np.searchsorted(cal_fut_arr, grp["dt"].to_numpy(dtype="U10"), side="left")
            vals = grp["af"].to_numpy(dtype=np.float64)
            for k in range(len(pos)):
                p0 = int(pos[k])
                p1 = int(pos[k + 1]) if k + 1 < len(pos) else D_fut
                if p0 < D_fut and p1 > p0:
                    adj_mat[p0:p1, cj] = vals[k]
        del adj_rows, adf

        _log("4/6 查询 ST 状态机、PIT 申万一级行业 (SW1) 与宽基成分 (HS300/CSI500/CSI1000)...")
        cur.execute(
            "SELECT innercode, specialtradetime::date, specialtradetype FROM lc_specialtrade "
            "WHERE innercode = ANY(%s) AND specialtradetime IS NOT NULL ORDER BY innercode, specialtradetime, id",
            (all_ics,),
        )
        is_st = np.zeros((D_fut, S), dtype=bool)
        st_df = pd.DataFrame(cur.fetchall(), columns=["ic", "dt", "tp"])
        st_df["sym"] = st_df["ic"].map(ic_to_sym)
        st_df = st_df[st_df["sym"].isin(s_map)].copy()
        st_df["dt"] = st_df["dt"].astype(str).str.slice(0, 10)
        for sym, grp in st_df.groupby("sym", sort=False):
            cj = s_map[sym]
            cur_st, prev_p = False, 0
            for dt_s, tp in zip(grp["dt"].to_numpy(dtype="U10"), grp["tp"].to_numpy()):
                p = int(np.searchsorted(cal_fut_arr, dt_s, side="left"))
                if cur_st and p > prev_p:
                    is_st[prev_p : min(p, D_fut), cj] = True
                tp_i = int(tp) if tp is not None and pd.notna(tp) else -1
                if tp_i in ST_ON_TYPES:
                    cur_st = True
                elif tp_i in ST_OFF_TYPES:
                    cur_st = False
                prev_p = max(prev_p, min(p, D_fut))
            if cur_st and prev_p < D_fut:
                is_st[prev_p:D_fut, cj] = True
        del st_df

        # PIT 申万一级行业 (SW1): MIX label_neutral="industry" 的唯一行业来源
        ind_frames = []
        for tbl, stds in (
            ("lc_exgindustry", (9, 24, 38)),
            ("lc_stibexgindustry", (9, 24, 38)),
            ("lc_exgindchange", (41,)),
        ):
            cur.execute(
                f"SELECT companycode, infopubldate::date, canceldate::date, standard, firstindustrycode "
                f"FROM {tbl} WHERE standard = ANY(%s) AND firstindustrycode IS NOT NULL AND infopubldate IS NOT NULL",
                (list(stds),),
            )
            rr = cur.fetchall()
            if rr:
                ind_frames.append(pd.DataFrame(rr, columns=["cc", "s_dt", "e_dt", "std", "sw1"]))
        ind_df = pd.concat(ind_frames, ignore_index=True)
        del ind_frames
        ind_df["prio"] = ind_df["std"].astype(int).map(SW_PRIORITY).fillna(0).astype(int)
        ind_df["s_dt"] = ind_df["s_dt"].astype(str).str.slice(0, 10)
        ind_df["e_dt"] = ind_df["e_dt"].apply(lambda x: str(x)[:10] if x is not None and pd.notna(x) else "9999-12-31")
        ind_df["sw1_str"] = ind_df["sw1"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
        sw1_vocab = sorted(ind_df["sw1_str"].unique().tolist())
        sw1_vmap = {c: i for i, c in enumerate(sw1_vocab)}
        sw1_code = np.full((D, S), -1, dtype=np.int16)
        ind_df = ind_df.sort_values(["prio", "s_dt"])
        for cc, grp in ind_df.groupby("cc", sort=False):
            syms = comp_to_syms.get(int(cc))
            if not syms:
                continue
            cols = [s_map[s] for s in syms if s in s_map]
            if not cols:
                continue
            for s_dt, e_dt, sw1_s in zip(grp["s_dt"].to_numpy(), grp["e_dt"].to_numpy(), grp["sw1_str"].to_numpy()):
                p0 = int(np.searchsorted(cal_arr, s_dt, side="left"))
                p1 = int(np.searchsorted(cal_arr, e_dt, side="left"))
                if p0 < D and p1 > p0:
                    cid = sw1_vmap[sw1_s]
                    for cj in cols:
                        sw1_code[p0 : min(p1, D), cj] = cid
        del ind_df

        # 宽基指数成分 (供纯聚源全A筛域回测使用: HS300/CSI500/CSI1000)
        bt_start_i = next((i for i, d in enumerate(dates) if d >= "2015-06-01"), 0)
        bt_dates = cal_arr[bt_start_i:]
        D_bt = len(bt_dates)
        idx_masks: dict[str, np.ndarray] = {}
        for pname, idx_ic in (("hs300", 3145), ("csi500", 4978), ("csi1000", 39144)):
            cur.execute(
                "SELECT secuinnercode, indate::date, outdate::date FROM lc_indexcomponent "
                "WHERE indexinnercode = %s AND indate IS NOT NULL",
                (idx_ic,),
            )
            m = np.zeros((D_bt, S), dtype=bool)
            for sic, indt, outdt in cur.fetchall():
                sym = ic_to_sym.get(int(sic))
                if sym is None or sym not in s_map:
                    continue
                cj = s_map[sym]
                s_dt = str(indt)[:10]
                e_dt = str(outdt)[:10] if outdt is not None else "9999-12-31"
                p0 = int(np.searchsorted(bt_dates, s_dt, side="left"))
                p1 = int(np.searchsorted(bt_dates, e_dt, side="left"))
                if p0 < D_bt and p1 > p0:
                    m[p0 : min(p1, D_bt), cj] = True
            idx_masks[pname] = m
            _log(f"  指数成分 {pname}: median_n={int(np.median(m.sum(axis=1)))}, last_day_n={int(m[-1].sum())}")
        conn.rollback()
    finally:
        conn.close()

    _log(f"5/6 应用标准股票池三项硬约束 (非停牌 & 非 ST & 上市满 {args.min_listing_days} 自然日) 并构建掩码标签...")
    dead_fut = (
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
        arr[dead_fut] = np.nan

    member_fut, _ = compute_ipo365_member(dates_fut, symbols, dead_fut, is_st, sym_listed, args.min_listing_days)
    member = member_fut[:D]
    dead_base = dead_fut[:D]
    is_st_base = is_st[:D]

    non_st_tradable = (~dead_base) & (~is_st_base)
    ipo_excl_cnt = int((non_st_tradable & (~member)).sum())
    ipo_excl_ratio = ipo_excl_cnt / max(1, int(non_st_tradable.sum()))
    _log(
        f"  标准股票池: member_median={int(np.median(member.sum(axis=1)))}, "
        f"上市不满 {args.min_listing_days} 自然日剔除 {ipo_excl_cnt:,} 股·日 (占比 {ipo_excl_ratio:.2%})"
    )

    labels = compute_masked_labels(c_adj, member, n_labels=N_LABELS)
    has_d1 = ~np.isnan(c_adj[:D])
    first_idx = np.where(has_d1.any(axis=0), has_d1.argmax(axis=0), D).astype(np.int32)

    # 先写回测数据包 + 供未来 m30 对账复权使用的精简日线行情
    args.out_root.mkdir(parents=True, exist_ok=True)
    listed_arr = np.asarray([sym_listed.get(s) or "" for s in symbols], dtype="U10")
    bt_path = args.out_root / "gild_bt_bundle.npz"
    np.savez_compressed(
        bt_path,
        dates=bt_dates,
        symbols=np.asarray(symbols, dtype="U16"),
        close_raw=c_raw[bt_start_i:D].astype(np.float32),
        prev_close_raw=pc_raw[bt_start_i:D].astype(np.float32),
        vol_raw=v_raw[bt_start_i:D].astype(np.float32),
        adj_factor=adj_mat[bt_start_i:D].astype(np.float32),
        is_st=is_st_base[bt_start_i:D],
        is_suspended=dead_base[bt_start_i:D],
        listed_date=listed_arr,
        member_ipo365=member[bt_start_i:D],
        hs300=idx_masks["hs300"],
        csi500=idx_masks["csi500"],
        csi1000=idx_masks["csi1000"],
    )
    _log(f"  导出纯聚源回测包 -> {bt_path} ({bt_path.stat().st_size / 1024**2:.1f} MiB)")

    # 另存全历史精简日线不复权+复权因子 (供未来 build-m30-from-1min 复用与日线对账)
    daily_ref_path = args.out_root / "gild_daily_for_m30.npz"
    np.savez_compressed(
        daily_ref_path,
        dates=cal_arr,
        symbols=np.asarray(symbols, dtype="U16"),
        close_raw=c_raw[:D].astype(np.float32),
        high_raw=h_raw[:D].astype(np.float32),
        low_raw=l_raw[:D].astype(np.float32),
        vol_raw=v_raw[:D].astype(np.float32),
        adj_factor=adj_mat[:D].astype(np.float32),
        dead=dead_base,
    )
    _log(f"  导出全历史日线对账基准 -> {daily_ref_path} ({daily_ref_path.stat().st_size / 1024**2:.1f} MiB)")

    # 释放未来缓冲切片, 只留 [:D] 给 Alpha158 计算
    o_d, h_d, l_d, c_d = o_adj[:D], h_adj[:D], l_adj[:D], c_adj[:D]
    v_d, vwap_d, amt_d = v_adj[:D], vwap_adj[:D], amt_clean[:D]
    del o_raw, h_raw, l_raw, c_raw, pc_raw, v_raw, amt_raw, adj_mat, o_adj, h_adj, l_adj, c_adj, v_adj, vwap_adj, amt_clean

    _log(f"6/6 启动 {args.workers} 进程构建 d1 与 w5 Alpha158 (顺序 np.save 写盘)...")
    out_d1 = args.out_root / "d1"
    out_w5 = args.out_root / "w5"
    out_d1.mkdir(parents=True, exist_ok=True)
    out_w5.mkdir(parents=True, exist_ok=True)

    _G.clear()
    _G.update(o=o_d, h=h_d, l=l_d, c=c_d, v=v_d, vwap=vwap_d, first_idx=first_idx)
    feat_d1 = _parallel_compute(_d1_worker, D, S, args.workers, args.block, "d1_a158")
    t_w = time.time()
    _atomic_npy(feat_d1, out_d1 / "feat_raw.npy")
    _atomic_npy(labels, out_d1 / "labels.npy")
    _atomic_npy(member, out_d1 / "member.npy")
    _atomic_npy(first_idx, out_d1 / "first_idx.npy")
    _atomic_npy(sw1_code, out_d1 / "sw1_code.npy")
    d1_finite = float(np.isfinite(feat_d1).mean())
    d1_bytes = feat_d1.nbytes
    del feat_d1
    _log(f"  d1 写盘完成 ({d1_bytes / 2**30:.2f} GiB, {time.time() - t_w:.1f}s, finite={d1_finite:.2%})")

    mem_cnt = member.sum(axis=1)
    sw1_cov = float((sw1_code[member] >= 0).mean()) if member.any() else 0.0
    lab_cov = {f"{h + 1}d": round(float(np.isfinite(labels[:, :, h])[member].mean()), 6) for h in (4, 9, 19)}
    d1_meta = {
        "source": "gild_normal_quant_polardb",
        "universe_matrix": UNIVERSE_MATRIX_NAME,
        "universe_rules": {
            "exclude_suspended": True,
            "exclude_st": True,
            "min_listing_days_calendar": int(args.min_listing_days),
            "label_masked_to_member": True,
        },
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "start": dates[0],
        "end": dates[-1],
        "n_days": D,
        "n_symbols": S,
        "n_features": len(FEATURE_NAMES),
        "n_labels": N_LABELS,
        "feature_names": list(FEATURE_NAMES),
        "sw1_vocab": sw1_vocab,
        "dates": dates,
        "symbols": symbols,
        "data_stats": {
            "member_median": int(np.median(mem_cnt[mem_cnt > 0])),
            "member_min_2020_plus": int(mem_cnt[[i for i, d in enumerate(dates) if d >= "2020-01-01"]].min())
            if any(d >= "2020-01-01" for d in dates)
            else 0,
            "ipo_lt_365d_excluded_rows": ipo_excl_cnt,
            "ipo_lt_365d_excluded_ratio": round(ipo_excl_ratio, 6),
            "sw1_coverage_in_member": round(sw1_cov, 6),
            "label_coverage_in_member": lab_cov,
            "d1_finite_ratio": round(d1_finite, 6),
        },
        "files_sha256": {
            fn: _sha256_file(out_d1 / fn)
            for fn in ("feat_raw.npy", "labels.npy", "member.npy", "first_idx.npy", "sw1_code.npy")
        },
        "complete": True,
    }
    _atomic_json(d1_meta, out_d1 / "meta.json")

    # 构建 w5 滑动周线 Alpha158
    _G.clear()
    _G.update(o=o_d, h=h_d, l=l_d, c=c_d, v=v_d, amt=amt_d)
    feat_w5 = _parallel_compute(_w5_worker, D, S, args.workers, args.block, "w5_a158")
    _G.clear()
    t_w = time.time()
    _atomic_npy(feat_w5, out_w5 / "feat_bars.npy")
    _atomic_npy(first_idx, out_w5 / "first_idx_bar.npy")
    w5_finite = float(np.isfinite(feat_w5).mean())
    w5_bytes = feat_w5.nbytes
    del feat_w5
    _log(f"  w5 写盘完成 ({w5_bytes / 2**30:.2f} GiB, {time.time() - t_w:.1f}s, finite={w5_finite:.2%})")

    w5_meta = {
        "source": "gild_normal_quant_polardb",
        "freq": "w5",
        "bars_per_day": 1,
        "step_days": 5,
        "universe_matrix": UNIVERSE_MATRIX_NAME,
        "universe_rules": d1_meta["universe_rules"],
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "dates": dates,
        "symbols": symbols,
        "feature_names": list(FEATURE_NAMES),
        "shape": [D, S, len(FEATURE_NAMES)],
        "finite_ratio": round(w5_finite, 6),
        "files_sha256": {
            "feat_bars.npy": _sha256_file(out_w5 / "feat_bars.npy"),
            "first_idx_bar.npy": _sha256_file(out_w5 / "first_idx_bar.npy"),
        },
        "complete": True,
    }
    _atomic_json(w5_meta, out_w5 / "meta.json")
    _log(
        f"✅ [PRISM-VQ 纯聚源 + IPO365 离线包] 构建完成 ({time.time() - t0:.1f}s)!\n"
        f"  d1: D={D}, S={S}, member_med={d1_meta['data_stats']['member_median']}, "
        f"ipo<365d剔除={ipo_excl_ratio:.2%}, sw1_cov={sw1_cov:.2%}, lab_cov={lab_cov}\n"
        f"  w5: D={D}, S={S}, step_days=5, finite={w5_finite:.2%}"
    )
    return 0


# ---------------------------------------------------------------------------
# 子命令 2: verify-1min-sample (实测 Lakebase public 1min 现有全市场日文件对账)
# ---------------------------------------------------------------------------
def cmd_verify_1min_sample(args: argparse.Namespace) -> int:
    min_dir = Path(args.min_dir)
    ref = np.load(args.out_root / "gild_daily_for_m30.npz")
    dates = [str(d) for d in ref["dates"]]
    symbols = [str(s) for s in ref["symbols"]]
    d_map = {d.replace("-", ""): i for i, d in enumerate(dates)}
    s_map = {s: i for i, s in enumerate(symbols)}
    pqs = sorted(min_dir.glob("????????.parquet"))
    if not pqs:
        _log(f"未在 {min_dir} 发现全市场 YYYYMMDD.parquet 文件")
        return 1
    _log(f"发现 {len(pqs)} 个 Lakebase public 1min 全市场日文件: {[p.name for p in pqs[-5:]]}")
    report = []
    for pq in pqs[-args.max_days :]:
        dt_key = pq.stem
        if dt_key not in d_map:
            _log(f"  跳过 {pq.name}: 日期不在 d1 基准轴内")
            continue
        di = d_map[dt_key]
        df = pd.read_parquet(pq, columns=["StockID", "时间", "开盘价", "最高价", "最低价", "收盘价", "成交量", "成交金额"])
        slots = aggregate_day_1min_to_30m(df, s_map, len(symbols))
        c_last = np.full(len(symbols), np.nan)
        for k in range(8):
            c_last = np.where(np.isfinite(slots["close"][k]), slots["close"][k], c_last)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            h_max = np.nanmax(slots["high"], axis=0)
            l_min = np.nanmin(slots["low"], axis=0)
            v_sum = np.nansum(slots["volume"], axis=0)
        dead = ref["dead"][di]
        c_gild = ref["close_raw"][di].astype(np.float64)
        h_gild = ref["high_raw"][di].astype(np.float64)
        l_gild = ref["low_raw"][di].astype(np.float64)
        v_gild = ref["vol_raw"][di].astype(np.float64)
        live = (~dead) & np.isfinite(c_last) & (c_gild > 0)
        rec = {
            "date": f"{dt_key[:4]}-{dt_key[4:6]}-{dt_key[6:]}",
            "live_matched_stocks": int(live.sum()),
            "coverage_vs_gild_live": round(float(live.sum() / max(1, int((~dead).sum()))), 4),
            "close_match_5bp": round(float((np.abs(c_last - c_gild) <= 0.01)[live].mean()), 4),
            "high_match_5bp": round(float((np.abs(h_max - h_gild) <= 0.01)[live].mean()), 4),
            "low_match_5bp": round(float((np.abs(l_min - l_gild) <= 0.01)[live].mean()), 4),
            "vol_ratio_median": round(float(np.nanmedian((v_sum / np.maximum(v_gild, 1.0))[live])), 4),
        }
        report.append(rec)
        _log(f"  [1min→30m 对账 {rec['date']}] {rec}")
    _atomic_json({"min_dir": str(min_dir), "verified_days": report}, args.out_root / "verify_1min_sample.json")
    return 0


# ---------------------------------------------------------------------------
# 子命令 3: build-m30-from-1min (未来 1min 全历史到位后一键补齐 m30)
# ---------------------------------------------------------------------------
def _agg_one_day_file(task: tuple[int, str, dict[str, int], int]):
    di, path_s, s_map, S = task
    df = pd.read_parquet(path_s, columns=["StockID", "时间", "开盘价", "最高价", "最低价", "收盘价", "成交量", "成交金额"])
    return di, aggregate_day_1min_to_30m(df, s_map, S)


def cmd_build_m30(args: argparse.Namespace) -> int:
    min_dir = Path(args.min_dir)
    d1_meta = json.loads((args.out_root / "d1" / "meta.json").read_text(encoding="utf-8"))
    ref = np.load(args.out_root / "gild_daily_for_m30.npz")
    dates: list[str] = d1_meta["dates"]
    symbols: list[str] = d1_meta["symbols"]
    D, S = len(dates), len(symbols)
    s_map = {s: i for i, s in enumerate(symbols)}

    tasks = []
    missing = []
    for di, dt in enumerate(dates):
        p = min_dir / f"{dt.replace('-', '')}.parquet"
        if p.is_file():
            tasks.append((di, str(p), s_map, S))
        else:
            missing.append(dt)
    cov = len(tasks) / max(1, D)
    _log(f"Lakebase public 1min 覆盖: {len(tasks)}/{D} 日 ({cov:.1%}), 缺 {len(missing)} 日")
    if cov < args.min_day_coverage:
        raise SystemExit(
            f"Lakebase public 1min 全市场日文件覆盖率仅 {cov:.1%} (< {args.min_day_coverage:.0%})，"
            f"待公共 1min 历史补齐后再运行 build-m30-from-1min"
        )

    slots = {k: np.full((D, 8, S), np.nan, dtype=np.float64) for k in ("open", "high", "low", "close", "volume", "amount")}
    with mp.get_context("fork").Pool(min(args.workers, 16)) as pool:
        for done_i, (di, day_s) in enumerate(pool.imap_unordered(_agg_one_day_file, tasks)):
            for k in slots:
                slots[k][di] = day_s[k]
            if done_i % 200 == 0 or done_i == len(tasks) - 1:
                _log(f"  聚合 1min→30m: {done_i + 1}/{len(tasks)} 日")

    adj = ref["adj_factor"].astype(np.float64)[:, None, :]
    dead_day = ref["dead"][:, None, :]
    o, h, l, c = (slots[k] * adj for k in ("open", "high", "low", "close"))
    vol, amt = slots["volume"], slots["amount"]
    dead_bar = dead_day | ~(vol > 0) | np.isnan(c)
    with np.errstate(invalid="ignore", divide="ignore"):
        v_adj = vol / adj
        vwap = (amt / vol) * adj
    arrs = [o, h, l, c, v_adj, vwap]
    for x in arrs:
        x[np.broadcast_to(dead_bar, x.shape)] = np.nan
    arrs = [x.reshape(D * 8, S) for x in arrs]
    has = ~np.isnan(arrs[3])
    first_idx_bar = np.where(has.any(axis=0), has.argmax(axis=0), D * 8).astype(np.int32)

    _G.clear()
    _G.update(o=arrs[0], h=arrs[1], l=arrs[2], c=arrs[3], v=arrs[4], vwap=arrs[5], first_idx=first_idx_bar)
    feat_m30 = _parallel_compute(_m30_worker, D * 8, S, args.workers, max(8, args.block // 2), "m30_a158")
    _G.clear()

    out_m30 = args.out_root / "m30"
    out_m30.mkdir(parents=True, exist_ok=True)
    _atomic_npy(feat_m30, out_m30 / "feat_bars.npy")
    _atomic_npy(first_idx_bar, out_m30 / "first_idx_bar.npy")
    m30_meta = {
        "source": "lakebase_public_1min_plus_gild_adj",
        "min_dir": str(min_dir),
        "freq": "m30",
        "bars_per_day": 8,
        "step_days": 1,
        "universe_matrix": UNIVERSE_MATRIX_NAME,
        "universe_rules": d1_meta["universe_rules"],
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "dates": dates,
        "symbols": symbols,
        "feature_names": list(FEATURE_NAMES),
        "shape": [D * 8, S, len(FEATURE_NAMES)],
        "day_coverage": round(cov, 6),
        "finite_ratio": round(float(np.isfinite(feat_m30).mean()), 6),
        "files_sha256": {
            "feat_bars.npy": _sha256_file(out_m30 / "feat_bars.npy"),
            "first_idx_bar.npy": _sha256_file(out_m30 / "first_idx_bar.npy"),
        },
        "complete": True,
    }
    _atomic_json(m30_meta, out_m30 / "meta.json")
    _log(f"✅ [m30 Alpha158] 写盘完成 -> {out_m30}")
    return 0


# ---------------------------------------------------------------------------
# 子命令 4: selftest (本地 CPU 合成数据验证)
# ---------------------------------------------------------------------------
def cmd_selftest(_args: argparse.Namespace) -> int:
    dates = [str(d.date()) for d in pd.bdate_range("2020-01-02", periods=320)]
    syms = ["000001.XSHE", "000002.XSHE", "600000.XSHG", "600519.XSHG"]
    D, S = len(dates), len(syms)
    dead = np.zeros((D, S), dtype=bool)
    is_st = np.zeros((D, S), dtype=bool)
    dead[10, 0] = True
    is_st[20:30, 1] = True
    # sym0: 2010 老股; sym1: 2019-06-01 上市 (2020-06-01 才满365自然日); sym2: 2020-05-01 上市 (全段不满365天? 320工作日≈1.25年)
    sym_listed = {
        "000001.XSHE": "2010-01-01",
        "000002.XSHE": "2019-06-01",
        "600000.XSHG": "2020-05-01",
        "600519.XSHG": None,  # 缺失兜底用首有效交易日 (2020-01-02)
    }
    member, _ = compute_ipo365_member(dates, syms, dead, is_st, sym_listed, 365)
    assert not member[10, 0] and member[11, 0]
    # 2019-06-01 + 365d = 2020-05-31
    i_before = next(i for i, d in enumerate(dates) if d == "2020-05-29")
    i_after = next(i for i, d in enumerate(dates) if d == "2020-06-01")
    assert not member[i_before, 1] and member[i_after, 1]
    assert not member[25, 1]  # ST 剔除
    assert not member[:240, 3].any()  # 缺失上市日兜底至少剔除前 365 自然日

    rng = np.random.default_rng(42)
    c_adj = 10.0 * np.exp(np.cumsum(rng.normal(0, 0.01, (D + 25, S)), axis=0))
    labels = compute_masked_labels(c_adj, member, n_labels=20)
    assert not np.isfinite(labels[~member]).any(), "非成员格存在有限标签"
    assert np.isfinite(labels[member, 19]).mean() > 0.99

    # 1min -> 30m 8 时段聚合验证
    df_1m = pd.DataFrame(
        [
            {"StockID": "SH600000", "时间": 93100, "开盘价": 10.0, "最高价": 10.2, "最低价": 9.9, "收盘价": 10.1, "成交量": 100.0, "成交金额": 1010.0},
            {"StockID": "SH600000", "时间": 100000, "开盘价": 10.1, "最高价": 10.5, "最低价": 10.0, "收盘价": 10.4, "成交量": 200.0, "成交金额": 2080.0},
            {"StockID": "SH600000", "时间": 150000, "开盘价": 10.8, "最高价": 10.9, "最低价": 10.7, "收盘价": 10.85, "成交量": 50.0, "成交金额": 542.5},
            {"StockID": "BJ920000", "时间": 93100, "开盘价": 5.0, "最高价": 5.1, "最低价": 4.9, "收盘价": 5.0, "成交量": 10.0, "成交金额": 50.0},
        ]
    )
    slots = aggregate_day_1min_to_30m(df_1m, {s: i for i, s in enumerate(syms)}, S)
    j = syms.index("600000.XSHG")
    assert np.isclose(slots["open"][0, j], 10.0) and np.isclose(slots["close"][0, j], 10.4)
    assert np.isclose(slots["high"][0, j], 10.5) and np.isclose(slots["low"][0, j], 9.9)
    assert np.isclose(slots["volume"][0, j], 300.0) and np.isclose(slots["amount"][0, j], 3090.0)
    assert np.isclose(slots["close"][7, j], 10.85) and np.isnan(slots["close"][3, j])
    _log("SELFTEST PASS (IPO365自然日剔除 / ST与停牌剔除 / 非成员标签全NaN / 1min→30m 8时段聚合)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="PRISM-VQ 纯聚源 + Lakebase 1min + IPO365 离线包构建工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_b = sub.add_parser("build")
    p_b.add_argument("--settings", type=Path, default=Path("/lakebase/panyue/workspace/.secrets/settings.yaml"))
    p_b.add_argument(
        "--out-root",
        type=Path,
        default=Path("/lakebase/panyue/workspace/aqh/tmp/gild_ipo365_staging"),
    )
    p_b.add_argument("--start", default="2008-01-01")
    p_b.add_argument("--end", default="auto", help="截止交易日 YYYY-MM-DD 或 auto (取库内最新)")
    p_b.add_argument("--min-listing-days", type=int, default=365)
    p_b.add_argument("--workers", type=int, default=24)
    p_b.add_argument("--block", type=int, default=64)
    p_b.add_argument("--max-symbols", type=int, default=0)

    p_v = sub.add_parser("verify-1min-sample")
    p_v.add_argument("--min-dir", type=Path, default=Path("/lakebase/public/data/minData"))
    p_v.add_argument(
        "--out-root",
        type=Path,
        default=Path("/lakebase/panyue/workspace/aqh/tmp/gild_ipo365_staging"),
    )
    p_v.add_argument("--max-days", type=int, default=5)

    p_m = sub.add_parser("build-m30-from-1min")
    p_m.add_argument("--min-dir", type=Path, default=Path("/lakebase/public/data/minData"))
    p_m.add_argument(
        "--out-root",
        type=Path,
        default=Path("/lakebase/panyue/workspace/aqh/tmp/gild_ipo365_staging"),
    )
    p_m.add_argument("--workers", type=int, default=24)
    p_m.add_argument("--block", type=int, default=32)
    p_m.add_argument("--min-day-coverage", type=float, default=0.95)

    sub.add_parser("selftest")

    args = ap.parse_args(argv)
    return {
        "build": cmd_build,
        "verify-1min-sample": cmd_verify_1min_sample,
        "build-m30-from-1min": cmd_build_m30,
        "selftest": cmd_selftest,
    }[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
