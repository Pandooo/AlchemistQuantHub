#!/usr/bin/env python3
"""本地构建对齐纯聚源 GILD 底包的 30 分钟 6 维原始量价离线包 (RiceQuant 30m + GILD ratioadjustingfactor)。

说明:
- 聚源 PolarDB 不含分钟行情, 因此 30 分钟原始量价使用本地米筐 matrix
  (.data/matrix/ricequant_cn_cs_quote_30m_{open,high,low,close,amount,avgprice}_slot{0..7}),
  但日期轴 (4,189 日: 2009-09-01 ~ 2026-12-02)、股票轴 (5,503 只)、后复权比例因子
  (GILD ratioadjustingfactor) 与停牌/无效日掩码 100% 严格对齐云端纯 GILD 底包 pack_gild/base。
- 输出:
    <out_dir>/feat_m30_raw.npy  shape=[4189*8=33512, 5503, 6] float32 (high, open, low, close, vwap, volume)
    <out_dir>/meta.json         含 dates, symbols, non_nan_ratio, close_reconcile, sha256
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import feature_r2_mf as FMF  # noqa: E402


def _log(msg: str) -> None:
    print(f"[build-m30-gild {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            buf = fh.read(8 * 1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description="构建对齐纯 GILD 底包的 30m 6ch 训练包")
    ap.add_argument("--gild-ref-npz", type=Path, required=True, help="从云端导出的 dates/symbols/adj_factor/is_dead/close_adj npz")
    ap.add_argument("--matrix-root", type=Path, default=Path(".data/matrix"))
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    t0 = time.time()
    z = np.load(args.gild_ref_npz)
    dates = [str(d) for d in z["dates"]]
    symbols = [str(s) for s in z["symbols"]]
    adj_full = z["adj_factor"].astype(np.float64)    # [D, S]
    is_dead = z["is_dead"].astype(bool)              # [D, S]
    gild_close_adj = z["close_adj"].astype(np.float64) if "close_adj" in z else None

    d_len, s_len = len(dates), len(symbols)
    _log(f"加载 GILD 参照轴完成: D={d_len} ({dates[0]}~{dates[-1]}), S={s_len}, dead_ratio={is_dead.mean():.4f}")

    tasks = [
        (slot, str(args.matrix_root), dates, symbols, adj_full, is_dead)
        for slot in range(FMF.SLOTS)
    ]
    cube = np.full((d_len, FMF.SLOTS, s_len, 6), np.nan, dtype=np.float32)

    with ProcessPoolExecutor(max_workers=min(args.workers, FMF.SLOTS)) as ex:
        for slot, arr in ex.map(FMF._load_one_slot, tasks):
            cube[:, slot, :, :] = arr
            _log(f"  slot {slot}/7 完成, non_nan={float(np.isfinite(arr).mean()):.4f} ({time.time()-t0:.1f}s)")

    # 对账: 尾盘 slot7 close_adj 与 GILD 日线 close_adj 核验 (2016+ 活跃样本)
    rec = {}
    if gild_close_adj is not None:
        d2016 = next(i for i, d in enumerate(dates) if d >= "2016-01-01")
        m30_c7 = cube[d2016:, 7, :, 3].astype(np.float64)
        g_c = gild_close_adj[d2016:]
        both = np.isfinite(m30_c7) & np.isfinite(g_c) & (g_c > 0)
        rel = np.abs(m30_c7[both] - g_c[both]) / g_c[both]
        rec = {
            "n_compared": int(both.sum()),
            "median_rel_diff": round(float(np.median(rel)), 6),
            "p95_rel_diff": round(float(np.percentile(rel, 95)), 6),
            "p99_rel_diff": round(float(np.percentile(rel, 99)), 6),
            "gt_1pct_ratio": round(float((rel > 0.01).mean()), 6),
        }
        _log(f"30m slot7 vs GILD 日线 close_adj 对账 (2016+): {rec}")
        assert rec["median_rel_diff"] < 1e-3, f"slot7 vs GILD 收盘价中位偏差过大: {rec}"

    feat_m30 = cube.reshape(d_len * FMF.SLOTS, s_len, 6)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_npy = args.out_dir / "feat_m30_raw.npy"
    np.save(out_npy, feat_m30)
    sha = _sha256_file(out_npy)

    meta = {
        "round": "r5_m30_l480_6ch",
        "freq": "m30",
        "bars_per_day": FMF.SLOTS,
        "seq_len_bars": 480,
        "fut_len_bars": 160,
        "source_intraday": "ricequant_cn_cs_quote_30m_slot0..7",
        "source_adj_and_labels": "pure_gild_normal_quant",
        "dates": dates,
        "symbols": symbols,
        "n_days_base": d_len,
        "n_bars_total": int(feat_m30.shape[0]),
        "n_symbols": s_len,
        "n_features": 6,
        "feature_names": list(FMF.FEATURE_NAMES),
        "non_nan_ratio": round(float(np.isfinite(feat_m30).mean()), 6),
        "slot7_vs_gild_close_reconcile": rec,
        "files_sha256": {"feat_m30_raw.npy": sha},
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    meta_path = args.out_dir / "meta.json"
    tmp = meta_path.with_name(meta_path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, meta_path)
    _log(
        f"DONE ({time.time()-t0:.1f}s) -> {out_npy} ({out_npy.stat().st_size/1024**3:.2f} GiB) "
        f"sha256={sha[:16]} non_nan={meta['non_nan_ratio']:.4f}"
    )


if __name__ == "__main__":
    main()
