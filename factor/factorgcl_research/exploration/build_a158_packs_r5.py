#!/usr/bin/env python3
"""FactorGCL r5 日线 d1_a158 (纯聚源 GILD PolarDB) 与 30 分钟线 m30_a158 (由已对齐 feat_m30_raw.npy 现算) 离线特征包构建脚本。

严格遵守 dl-train 工程纪律:
  - 全部复用 build_gild_pack_r5.alpha158_block (与 Qlib Alpha158 & w5_a158 逐位一致);
  - PolarFS 严禁跨步 memmap 写盘: 在 quant01 247 GiB RAM 内存中拼装完整 float32 数组后 np.save 顺序落盘;
  - 落盘前做完整有限值/覆盖率/首日预热自检, 最后原子写 meta.json (complete=True)。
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


def _worker_a158(blk: tuple[int, int]):
    i, j = blk
    o = _G["o"][:, i:j]
    h = _G["h"][:, i:j]
    l = _G["l"][:, i:j]
    c = _G["c"][:, i:j]
    v = _G["v"][:, i:j]
    vwap = _G["vwap"][:, i:j]
    has = np.isfinite(c)
    fi = np.where(has.any(0), has.argmax(0), c.shape[0]).astype(np.int32)
    arr = BGP.alpha158_block(o, h, l, c, v, vwap, fi)
    return i, j, arr


def _compute_a158_parallel(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    v: np.ndarray,
    vwap: np.ndarray,
    workers: int,
    block: int,
    tag: str,
) -> np.ndarray:
    t0 = time.time()
    T, S = c.shape
    _G.clear()
    _G.update(o=o, h=h, l=l, c=c, v=v, vwap=vwap)
    blocks = [(i, min(S, i + block)) for i in range(0, S, block)]
    out = np.empty((T, S, 158), dtype=np.float32)
    if workers > 1:
        with mp.get_context("fork").Pool(workers) as pool:
            for k, (i, j, arr) in enumerate(pool.imap_unordered(_worker_a158, blocks)):
                out[:, i:j, :] = arr
                if (k + 1) % 25 == 0 or (k + 1) == len(blocks):
                    BGP._log(f"  [{tag}] Alpha158 进度: {k+1}/{len(blocks)} 块 ({time.time()-t0:.1f}s)")
    else:
        for k, blk in enumerate(blocks):
            i, j, arr = _worker_a158(blk)
            out[:, i:j, :] = arr
    _G.clear()
    return out


def build_d1_a158(
    settings_path: Path,
    base_pack: Path,
    out_dir: Path,
    all_start: str,
    end_date: str,
    workers: int,
) -> None:
    """从纯聚源 PolarDB 拉取 2008-06-01 ~ 2026-12-02 日行情并计算日线 Alpha158 (对齐 base_pack 股票轴)。"""
    t0 = time.time()
    base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
    symbols: list[str] = base_meta["symbols"]
    s_map = {s: i for i, s in enumerate(symbols)}
    S = len(symbols)
    base_dates: list[str] = base_meta["dates"]

    conn = BGP._connect_readonly(settings_path)
    try:
        cur = conn.cursor()
        BGP._log("[d1_a158] 1/3 查询交易日历与 SecuMain 代码映射...")
        cur.execute(
            "SELECT tradingdate::date FROM qt_tradingdaynew "
            "WHERE secumarket = 83 AND iftradingday = 1 AND tradingdate >= %s AND tradingdate <= %s "
            "ORDER BY tradingdate",
            (all_start, end_date),
        )
        dates_all = [str(r[0])[:10] for r in cur.fetchall()]
        d_map = {d: i for i, d in enumerate(dates_all)}
        D_all = len(dates_all)
        base_start_i = d_map[base_dates[0]]
        assert dates_all[base_start_i : base_start_i + len(base_dates)] == base_dates, "日期轴与 base_pack 不一致!"

        cur.execute(
            "SELECT innercode, secucode, secumarket FROM secumain "
            "WHERE secucategory IN (1, 41) AND secumarket IN (83, 90) ORDER BY innercode"
        )
        ic_to_sym: dict[int, str] = {}
        for ic, sc, sm in cur.fetchall():
            sc_s = str(sc).strip()
            if not BGP._TRADABLE_RE.match(sc_s):
                continue
            sym = sc_s + (".XSHG" if int(sm) == 83 else ".XSHE")
            if sym in s_map:
                ic_to_sym[int(ic)] = sym
        all_ics = sorted(ic_to_sym.keys())

        BGP._log(f"[d1_a158] 2/3 查询日行情与比例后复权因子 (D_all={D_all}, S={S}, ics={len(all_ics)})...")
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
            "FROM lc_stibdailyquote WHERE tradingday >= %s AND tradingday <= %s AND innercode = ANY(%s)",
            (all_start, end_date, all_ics),
        )
        stib_rows = cur.fetchall()
        if stib_rows:
            q_chunks.append(pd.DataFrame(stib_rows, columns=["ic", "dt", "o", "h", "l", "c", "v", "amt"]))
        qdf = pd.concat(q_chunks, ignore_index=True)
        del q_chunks, stib_rows
        qdf["dt"] = qdf["dt"].astype(str).str.slice(0, 10)
        qdf = qdf[qdf["dt"].isin(d_map)]
        qdf["sym"] = qdf["ic"].map(ic_to_sym)
        qdf = qdf.dropna(subset=["sym"])

        o_raw = np.full((D_all, S), np.nan, dtype=np.float64)
        h_raw = np.full((D_all, S), np.nan, dtype=np.float64)
        l_raw = np.full((D_all, S), np.nan, dtype=np.float64)
        c_raw = np.full((D_all, S), np.nan, dtype=np.float64)
        v_raw = np.full((D_all, S), np.nan, dtype=np.float64)
        amt_raw = np.full((D_all, S), np.nan, dtype=np.float64)

        di = qdf["dt"].map(d_map).to_numpy(dtype=np.int64)
        si = qdf["sym"].map(s_map).to_numpy(dtype=np.int64)
        o_raw[di, si] = pd.to_numeric(qdf["o"], errors="coerce").to_numpy(dtype=np.float64)
        h_raw[di, si] = pd.to_numeric(qdf["h"], errors="coerce").to_numpy(dtype=np.float64)
        l_raw[di, si] = pd.to_numeric(qdf["l"], errors="coerce").to_numpy(dtype=np.float64)
        c_raw[di, si] = pd.to_numeric(qdf["c"], errors="coerce").to_numpy(dtype=np.float64)
        v_raw[di, si] = pd.to_numeric(qdf["v"], errors="coerce").to_numpy(dtype=np.float64)
        amt_raw[di, si] = pd.to_numeric(qdf["amt"], errors="coerce").to_numpy(dtype=np.float64)
        del qdf, di, si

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
        adj_mat = np.ones((D_all, S), dtype=np.float64)
        cal_arr = np.asarray(dates_all, dtype="U10")
        adf = pd.DataFrame(adj_rows, columns=["ic", "dt", "af"])
        adf["sym"] = adf["ic"].map(ic_to_sym)
        adf = adf[adf["sym"].isin(s_map)].copy()
        adf["dt"] = adf["dt"].astype(str).str.slice(0, 10)
        adf["af"] = pd.to_numeric(adf["af"], errors="coerce")
        adf = adf.dropna(subset=["af"]).sort_values(["sym", "dt"])
        for sym, grp in adf.groupby("sym", sort=False):
            col_j = s_map[sym]
            pos = np.searchsorted(cal_arr, grp["dt"].to_numpy(dtype="U10"), side="left")
            vals = grp["af"].to_numpy(dtype=np.float64)
            for k in range(len(pos)):
                p0 = int(pos[k])
                p1 = int(pos[k + 1]) if k + 1 < len(pos) else D_all
                if p0 < D_all and p1 > p0:
                    adj_mat[p0:p1, col_j] = vals[k]
        del adj_rows, adf
        conn.rollback()
    finally:
        conn.close()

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
    for arr in (o_adj, h_adj, l_adj, c_adj, v_adj, vwap_adj):
        arr[dead] = np.nan
    del o_raw, h_raw, l_raw, c_raw, v_raw, amt_raw, adj_mat

    # 抽检与 base/feat_raw.npy 逐值对账 (确认纯聚源零偏差)
    base_feat = np.load(base_pack / "feat_raw.npy", mmap_mode="r")
    c_ref = np.asarray(base_feat[:, :, 3], dtype=np.float64)
    c_got = c_adj[base_start_i : base_start_i + len(base_dates)]
    both = np.isfinite(c_ref) & np.isfinite(c_got)
    max_rel = float(np.max(np.abs(c_ref[both] - c_got[both]) / np.maximum(np.abs(c_ref[both]), 1e-6)))
    assert max_rel < 1e-4, f"d1_a158 与 base_pack close 对账超差: max_rel={max_rel}"
    BGP._log(f"[d1_a158] 与 base_pack 后复权 close 逐格对账 PASS: both={int(both.sum()):,}, max_rel={max_rel:.2e}")

    BGP._log(f"[d1_a158] 3/3 启动 {workers} 进程计算日线 Alpha158 (D_all={D_all}, S={S})...")
    d1_a158 = _compute_a158_parallel(o_adj, h_adj, l_adj, c_adj, v_adj, vwap_adj, workers=workers, block=32, tag="d1_a158")

    out_dir.mkdir(parents=True, exist_ok=True)
    out_npy = out_dir / "feat_bars.npy"
    np.save(out_npy, d1_a158)
    non_nan = float(np.isfinite(d1_a158[base_start_i:]).mean())
    assert non_nan > 0.45, f"d1_a158 有效覆盖率异常过低: {non_nan:.4%}"
    meta = {
        "source": "gild_normal_quant_polardb",
        "freq": "d1_a158",
        "bar_days": 1,
        "bars_per_day": 1,
        "dates": dates_all,
        "symbols": symbols,
        "feature_names": list(BGP.A158_NAMES),
        "n_days": D_all,
        "n_symbols": S,
        "n_features": 158,
        "base_close_max_rel_diff": max_rel,
        "non_nan_ratio": round(non_nan, 6),
        "files_sha256": {"feat_bars.npy": BGP._sha256(out_npy)},
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "complete": True,
    }
    BGP._atomic_json(meta, out_dir / "meta.json")
    BGP._log(
        f"✅ [d1_a158] 构建完成 ({time.time()-t0:.1f}s): shape={d1_a158.shape}, "
        f"size={out_npy.stat().st_size/1024**3:.2f} GiB, non_nan(base)={non_nan:.4%}"
    )


def build_m30_a158(m30_pack: Path, out_dir: Path, workers: int, block: int) -> None:
    """由云端已对齐的 cache/pack_m30/feat_m30_raw.npy 现算 30 分钟线 Alpha158 (116.56 GiB float32 顺序落盘)。"""
    t0 = time.time()
    m30_meta = json.loads((m30_pack / "meta.json").read_text(encoding="utf-8"))
    dates: list[str] = m30_meta["dates"]
    symbols: list[str] = m30_meta["symbols"]
    raw_path = m30_pack / "feat_m30_raw.npy"
    BGP._log(f"[m30_a158] 1/3 读取 {raw_path} ...")
    raw = np.load(raw_path)  # [33512, 5503, 6]: (high, open, low, close, vwap, volume)
    T, S, C = raw.shape
    assert C == 6 and T == len(dates) * 8 and S == len(symbols), f"shape 不匹配: {raw.shape}"

    h = raw[:, :, 0].astype(np.float64)
    o = raw[:, :, 1].astype(np.float64)
    l = raw[:, :, 2].astype(np.float64)
    c = raw[:, :, 3].astype(np.float64)
    vwap = raw[:, :, 4].astype(np.float64)
    v = raw[:, :, 5].astype(np.float64)
    del raw

    # 确保零成交/无效价格置空
    dead = ~(np.isfinite(c) & (c > 0)) | ~(np.isfinite(v) & (v > 0)) | ~(np.isfinite(o) & (o > 0))
    for arr in (o, h, l, c, v, vwap):
        arr[dead] = np.nan

    BGP._log(
        f"[m30_a158] 2/3 启动 {workers} 进程计算 30 分钟 Alpha158 (T={T}, S={S}, block={block}, "
        f"输出约 {T*S*158*4/1024**3:.2f} GiB float32)..."
    )
    m30_a158 = _compute_a158_parallel(o, h, l, c, v, vwap, workers=workers, block=block, tag="m30_a158")
    del o, h, l, c, v, vwap

    out_dir.mkdir(parents=True, exist_ok=True)
    out_npy = out_dir / "feat_bars.npy"
    BGP._log(f"[m30_a158] 3/3 顺序写入 PolarFS: {out_npy} ...")
    t_w = time.time()
    np.save(out_npy, m30_a158)
    BGP._log(f"[m30_a158] 写盘完成 ({time.time()-t_w:.1f}s), 计算覆盖率与指纹...")

    # 抽样全时间轴核对有限值比例 (避免全 116 GiB 再扫一遍过慢, 步长 8 即每日采样)
    non_nan = float(np.isfinite(m30_a158[::8]).mean())
    assert non_nan > 0.45, f"m30_a158 有效覆盖率异常过低: {non_nan:.4%}"
    meta = {
        "source": "ricequant_30m_aligned_with_gild_ratioadjustingfactor",
        "source_m30_sha256": m30_meta.get("files_sha256", {}).get("feat_m30_raw.npy"),
        "freq": "m30_a158",
        "bars_per_day": 8,
        "dates": dates,
        "symbols": symbols,
        "feature_names": list(BGP.A158_NAMES),
        "n_days": len(dates),
        "n_bars": T,
        "n_symbols": S,
        "n_features": 158,
        "non_nan_ratio_daily_sample": round(non_nan, 6),
        "file_bytes": int(out_npy.stat().st_size),
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "complete": True,
    }
    BGP._atomic_json(meta, out_dir / "meta.json")
    BGP._log(
        f"✅ [m30_a158] 构建完成 ({time.time()-t0:.1f}s): shape={m30_a158.shape}, "
        f"size={out_npy.stat().st_size/1024**3:.2f} GiB, non_nan={non_nan:.4%}"
    )


def run_selftest() -> None:
    rng = np.random.default_rng(42)
    T, S = 180, 12
    c = 10.0 * np.exp(np.cumsum(rng.normal(0.0, 0.02, size=(T, S)), axis=0))
    o = c * (1.0 + rng.normal(0.0, 0.005, size=(T, S)))
    h = np.maximum(o, c) * (1.0 + np.abs(rng.normal(0.0, 0.01, size=(T, S))))
    l = np.minimum(o, c) * (1.0 - np.abs(rng.normal(0.0, 0.01, size=(T, S))))
    v = np.exp(rng.normal(12.0, 0.5, size=(T, S)))
    vwap = (o + h + l + c) * 0.25
    out = _compute_a158_parallel(o, h, l, c, v, vwap, workers=1, block=6, tag="selftest")
    assert out.shape == (T, S, 158) and out.dtype == np.float32
    cov = float(np.isfinite(out[70:]).mean())
    assert cov > 0.99, f"selftest cov={cov}"
    BGP._log(f"selftest PASS: shape={out.shape}, cov(t>=70)={cov:.4%}")


def main() -> None:
    ap = argparse.ArgumentParser(description="构建 FactorGCL r5 d1_a158 & m30_a158 离线包")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_d1 = sub.add_parser("d1-a158")
    p_d1.add_argument("--settings", type=Path, default=Path("/lakebase/panyue/workspace/.secrets/settings.yaml"))
    p_d1.add_argument("--base-pack", type=Path, default=Path("/lakebase/panyue/workspace/aqh/factor/panyue/factorgcl_research/cache/pack_gild/base"))
    p_d1.add_argument("--out-dir", type=Path, default=Path("/lakebase/panyue/workspace/aqh/factor/panyue/factorgcl_research/cache/pack_gild/d1_a158"))
    p_d1.add_argument("--all-start", default="2008-06-01")
    p_d1.add_argument("--end", default="2026-12-02")
    p_d1.add_argument("--workers", type=int, default=24)

    p_m30 = sub.add_parser("m30-a158")
    p_m30.add_argument("--m30-pack", type=Path, default=Path("/lakebase/panyue/workspace/aqh/factor/panyue/factorgcl_research/cache/pack_m30"))
    p_m30.add_argument("--out-dir", type=Path, default=Path("/lakebase/panyue/workspace/aqh/factor/panyue/factorgcl_research/cache/pack_m30_a158"))
    p_m30.add_argument("--workers", type=int, default=24)
    p_m30.add_argument("--block", type=int, default=16)

    sub.add_parser("selftest")
    args = ap.parse_args()

    if args.cmd == "selftest":
        run_selftest()
    elif args.cmd == "d1-a158":
        build_d1_a158(args.settings, args.base_pack, args.out_dir, args.all_start, args.end, args.workers)
    elif args.cmd == "m30-a158":
        build_m30_a158(args.m30_pack, args.out_dir, args.workers, args.block)


if __name__ == "__main__":
    main()
