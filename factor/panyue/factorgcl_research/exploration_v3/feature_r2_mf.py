#!/usr/bin/env python3
"""FactorGCL r2 多频率 (滑动周线 w5 / 30 分钟线 m30) 6 维原始量价构包脚本 (SPEC v0.3.0)。

职责边界 (construct/SKILL.md §4.8):
- 仅负责构建周度 6 维与 30 分钟 6 维原始量价特征数组并落盘 + 重叠日对账；
- 股票轴、日期轴、4 周期 VWAP 标签、T 日可投节点掩码与申万二级 PIT 行业全部复用于
  已校验零缺口的日线底包 (rounds/r1/cache/pack)，确保三频数据 100% 逐日逐股对齐；
- 不含神经网络前向、训练循环或 BaseFactor。

子命令 (在云端 quant01 用 ~/.venvs/aqh-cpu/bin/python 运行):
  build-w5   --base-pack .../r1/cache/pack --pre-dir .../mf_patches --out-dir .../r2_w5/cache/pack
  build-m30  --base-pack .../r1/cache/pack --tail-dir .../mf_patches --matrix-root /lakebase/panyue/aqh-data/matrix --out-dir .../r2_m30/cache/pack --workers 16
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

FEATURE_NAMES = ("high", "open", "low", "close", "vwap", "volume")
SLOTS = 8
FIELDS_30M = ("open", "high", "low", "close", "amount", "avgprice")


def _log(msg: str) -> None:
    print(f"[factorgcl-mf {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _atomic_json(obj: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# 1) 滑动 5 日周线 6 维原始量价 (SPEC.4.30 同口径聚合)
# ---------------------------------------------------------------------------
def aggregate_rolling_n_days(feat_daily: np.ndarray, n: int = 5) -> np.ndarray:
    """日线复权 6 维 [D, S, 6] (high, open, low, close, vwap, volume) -> 每日 n 日滑动 K 线 [D, S, 6]。

    聚合口径严格对齐 PRISM_VQ SPEC.4.30:
      - 有效日 = 当日 close 与 volume 均有限且 > 0
      - high  = 窗口内有效日最高价最大值
      - open  = 窗口内首个有效日开盘价
      - low   = 窗口内有效日最低价最小值
      - close = 窗口内末个有效日收盘价
      - volume = 窗口内有效日复权成交量之和
      - vwap  = sum(vwap_adj * vol_adj) / sum(vol_adj) (成交额加权后复权均价)
      - 窗口内全无有效日 -> 6 通道全 NaN
    """
    d_len, s_len, f_len = feat_daily.shape
    assert f_len == 6
    out = np.full((d_len, s_len, 6), np.nan, dtype=np.float32)

    # 按列分块降低峰值内存 (每块 512 股)
    chunk = 512
    for s0 in range(0, s_len, chunk):
        s1 = min(s_len, s0 + chunk)
        sub = feat_daily[:, s0:s1, :].astype(np.float64, copy=False)  # [D, B, 6]
        pad = np.full((n - 1, s1 - s0, 6), np.nan, dtype=np.float64)
        padded = np.concatenate([pad, sub], axis=0)
        # sliding_window_view -> [D, B, 6, n]
        w = sliding_window_view(padded, n, axis=0)
        wh = w[:, :, 0, :]
        wo = w[:, :, 1, :]
        wl = w[:, :, 2, :]
        wc = w[:, :, 3, :]
        wv = w[:, :, 4, :]
        wvol = w[:, :, 5, :]

        valid = np.isfinite(wc) & (wc > 0) & np.isfinite(wvol) & (wvol > 0)
        any_v = valid.any(axis=-1)
        first_pos = valid.argmax(axis=-1)
        last_pos = (n - 1) - valid[..., ::-1].argmax(axis=-1)

        with np.errstate(invalid="ignore", divide="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            h_agg = np.nanmax(np.where(valid, wh, np.nan), axis=-1)
            l_agg = np.nanmin(np.where(valid, wl, np.nan), axis=-1)
            o_agg = np.take_along_axis(wo, first_pos[..., None], axis=-1)[..., 0]
            c_agg = np.take_along_axis(wc, last_pos[..., None], axis=-1)[..., 0]
            vol_sum = np.nansum(np.where(valid, wvol, np.nan), axis=-1)
            amt_proxy = np.nansum(
                np.where(valid & np.isfinite(wv) & (wv > 0), wv * wvol, np.nan), axis=-1
            )
            vol_for_vwap = np.nansum(
                np.where(valid & np.isfinite(wv) & (wv > 0), wvol, np.nan), axis=-1
            )
            vwap_agg = np.where(vol_for_vwap > 0, amt_proxy / vol_for_vwap, c_agg)

        blk = np.stack([h_agg, o_agg, l_agg, c_agg, vwap_agg, vol_sum], axis=-1)
        blk[~any_v] = np.nan
        out[:, s0:s1, :] = blk.astype(np.float32)

    return out


def build_w5(base_pack: Path, pre_dir: Path, out_dir: Path, bar_days: int = 5) -> Path:
    t0 = time.time()
    base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
    feat_base = np.load(base_pack / "feat_raw.npy")  # [D_base, S, 6]
    pre_arr = np.load(pre_dir / "w5_pre_2009.npy")   # [D_pre, S, 6] (含 2009-09-01 重叠校验日)
    pre_meta = json.loads((pre_dir / "w5_pre_2009.json").read_text(encoding="utf-8"))

    # 严格重叠日对账 (2009-09-01)
    assert pre_meta["dates"][-1] == base_meta["dates"][0], (
        f"重叠日不匹配: {pre_meta['dates'][-1]} != {base_meta['dates'][0]}"
    )
    ov_a, ov_b = pre_arr[-1], feat_base[0]
    assert np.array_equal(np.isnan(ov_a), np.isnan(ov_b)), "重叠日 NaN 掩码不一致!"
    ov_diff = float(np.nanmax(np.abs(ov_a - ov_b))) if np.isfinite(ov_a).any() else 0.0
    assert ov_diff < 1e-5, f"2009-09-01 重叠日最大差过大: {ov_diff}"

    feat_ext = np.concatenate([pre_arr[:-1], feat_base], axis=0)
    dates_ext = pre_meta["dates"][:-1] + base_meta["dates"]
    base_offset = len(pre_meta["dates"]) - 1
    _log(
        f"拼接 2009 预热头完成: ext_days={len(dates_ext)} ({dates_ext[0]} ~ {dates_ext[-1]}), "
        f"base_offset={base_offset}, overlap_diff={ov_diff:.2e}"
    )

    feat_w5 = aggregate_rolling_n_days(feat_ext, n=bar_days)
    out_dir.mkdir(parents=True, exist_ok=True)
    np.save(out_dir / "feat_w5_raw.npy", feat_w5)

    meta = {
        "round": "r2_w5",
        "freq": "w5",
        "bar_days": bar_days,
        "seq_len_bars": 20,      # 20 根滑动周线 = 100 交易日 (对齐 PRISM_VQ 周线)
        "future_seq_bars": 4,    # 4 根滑动周线 = 20 交易日 (精准对齐日线 T'=20)
        "base_pack": str(base_pack),
        "base_offset": base_offset,
        "dates_ext": dates_ext,
        "dates": base_meta["dates"],
        "symbols": base_meta["symbols"],
        "n_days_ext": len(dates_ext),
        "n_days_base": len(base_meta["dates"]),
        "n_symbols": len(base_meta["symbols"]),
        "n_features": 6,
        "n_labels": 4,
        "feature_names": list(FEATURE_NAMES),
        "overlap_20090901_diff": ov_diff,
        "non_nan_ratio": round(float(np.isfinite(feat_w5).mean()), 6),
        "files_sha256": {"feat_w5_raw.npy": _sha256_file(out_dir / "feat_w5_raw.npy")},
        "code_sha256": {Path(__file__).name: _sha256_file(Path(__file__).resolve())},
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    _atomic_json(meta, out_dir / "meta.json")
    _log(
        f"build-w5 完成 ({time.time()-t0:.1f}s) -> {out_dir} | "
        f"shape={feat_w5.shape}, non_nan={meta['non_nan_ratio']:.4f}"
    )
    return out_dir


# ---------------------------------------------------------------------------
# 2) 30 分钟线 6 维原始量价 (云端 2009-09-01~2026-11-17 主体 + 11 日尾段拼接对账)
# ---------------------------------------------------------------------------
def _norm_sym(c: str) -> str:
    s = str(c).strip()
    if s.endswith(".SZ"):
        return s[:-3] + ".XSHE"
    if s.endswith(".SH"):
        return s[:-3] + ".XSHG"
    return s


def _read_matrix_dir_range(
    mat_dir: Path, dates_index: pd.DatetimeIndex, symbols: list[str]
) -> np.ndarray:
    """直接从 matrix 分区目录读取 [start..end] 的 parquet 并对齐到 (dates_index, symbols)。"""
    d_start = dates_index[0]
    d_end = dates_index[-1]
    y_start, y_end = d_start.year, d_end.year
    parts: list[pd.DataFrame] = []
    for p in sorted(mat_dir.glob("*.parquet")):
        stem = p.stem
        # 支持按年分块 YYYY.parquet 与按日分块 YYYY-MM-DD.parquet
        if len(stem) == 4 and stem.isdigit():
            yr = int(stem)
            if yr < y_start or yr > y_end:
                continue
        elif len(stem) == 10 and stem[4] == "-" and stem[7] == "-":
            ts = pd.Timestamp(stem)
            if ts < d_start or ts > d_end:
                continue
        df = pd.read_parquet(p)
        if isinstance(df.index, pd.MultiIndex):
            drop = [n for n in df.index.names if n != "biz_date"]
            if drop:
                df = df.droplevel(drop)
        df.index = pd.to_datetime(df.index)
        sub = df.loc[(df.index >= d_start) & (df.index <= d_end)]
        if len(sub) > 0:
            sub.columns = [_norm_sym(c) for c in sub.columns]
            parts.append(sub)

    if not parts:
        return np.full((len(dates_index), len(symbols)), np.nan, dtype=np.float64)

    full = pd.concat(parts, axis=0)
    full = full[~full.index.duplicated(keep="last")].sort_index()
    full = full.loc[:, ~full.columns.duplicated(keep="last")]
    return full.reindex(index=dates_index, columns=symbols).to_numpy(dtype=np.float64)


def _load_one_slot(args: tuple) -> tuple[int, np.ndarray]:
    """单个 30 分钟时段 (slot 0..7) 并行读取并复权 -> [D_main, S, 6] float32。"""
    slot, matrix_root_s, dates_iso, symbols, adj_main, is_susp_main = args
    matrix_root = Path(matrix_root_s)
    cal = pd.DatetimeIndex(pd.to_datetime(dates_iso))

    def _lm(fld: str) -> np.ndarray:
        return _read_matrix_dir_range(
            matrix_root / f"ricequant_cn_cs_quote_30m_{fld}_slot{slot}", cal, symbols
        )

    so = _lm("open")
    sh = _lm("high")
    sl = _lm("low")
    sc = _lm("close")
    sa = _lm("amount")
    sap = _lm("avgprice")

    with np.errstate(invalid="ignore", divide="ignore"):
        svol = np.where((sap > 0) & np.isfinite(sap) & np.isfinite(sa), sa / sap, np.nan)

    ok = (
        (~is_susp_main)
        & np.isfinite(sc) & (sc > 0)
        & np.isfinite(adj_main) & (adj_main > 0)
        & np.isfinite(svol) & (svol > 0)
        & np.isfinite(sap) & (sap > 0)
    )
    arr = np.stack(
        [
            np.where(ok, sh * adj_main, np.nan),
            np.where(ok, so * adj_main, np.nan),
            np.where(ok, sl * adj_main, np.nan),
            np.where(ok, sc * adj_main, np.nan),
            np.where(ok, sap * adj_main, np.nan),
            np.where(ok, svol / adj_main, np.nan),
        ],
        axis=-1,
    ).astype(np.float32)
    return slot, arr


def build_m30(
    base_pack: Path,
    tail_dir: Path,
    matrix_root: Path,
    out_dir: Path,
    workers: int = 8,
) -> Path:
    t0 = time.time()
    base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
    dates_all: list[str] = base_meta["dates"]
    symbols: list[str] = base_meta["symbols"]
    d_len, s_len = len(dates_all), len(symbols)

    # 加载本机导出的完整 adj_factor + suspended (确保 2026-08-18~12-02 与本机零差异)
    adj_npz = np.load(tail_dir / "adj_susp_full.npz")
    adj_full = adj_npz["adj_factor"].astype(np.float64)     # [D, S]
    is_susp_full = adj_npz["is_suspended"].astype(bool)     # [D, S]
    assert adj_full.shape == (d_len, s_len), f"adj_full shape mismatch: {adj_full.shape}"

    tail_arr = np.load(tail_dir / "m30_tail_20261117_1202.npy")  # [D_tail, 8, S, 6]
    tail_meta = json.loads((tail_dir / "m30_tail_20261117_1202.json").read_text(encoding="utf-8"))
    tail_dates: list[str] = tail_meta["dates"]
    ov_date = tail_dates[0]  # 2026-11-17
    ov_idx = dates_all.index(ov_date)
    assert dates_all[ov_idx:] == tail_dates, "尾段日期与底包末端不对齐!"

    main_dates = dates_all[: ov_idx + 1]  # 2009-09-01 ~ 2026-11-17 (含重叠日)
    _log(
        f"并行读取云端 8 个 30m 时段 ({main_dates[0]} ~ {main_dates[-1]}, {len(main_dates)} 日, workers={workers})..."
    )

    tasks = [
        (slot, str(matrix_root), main_dates, symbols, adj_full[: ov_idx + 1], is_susp_full[: ov_idx + 1])
        for slot in range(SLOTS)
    ]
    cube = np.full((d_len, SLOTS, s_len, 6), np.nan, dtype=np.float32)

    with ProcessPoolExecutor(max_workers=min(workers, SLOTS)) as ex:
        for slot, arr in ex.map(_load_one_slot, tasks):
            cube[: ov_idx + 1, slot, :, :] = arr
            _log(f"  slot {slot}/7 完成, non_nan={np.isfinite(arr).mean():.4f}")

    # 严格重叠日对账 (2026-11-17)
    ov_cloud = cube[ov_idx]   # [8, S, 6]
    ov_local = tail_arr[0]    # [8, S, 6]
    both_fin = np.isfinite(ov_cloud) & np.isfinite(ov_local)
    only_c = int((np.isfinite(ov_cloud) & ~np.isfinite(ov_local)).sum())
    only_l = int((~np.isfinite(ov_cloud) & np.isfinite(ov_local)).sum())
    ov_rel_diff = (
        float(np.max(np.abs(ov_cloud[both_fin] - ov_local[both_fin]) / np.maximum(np.abs(ov_local[both_fin]), 1e-6)))
        if both_fin.any()
        else 0.0
    )
    _log(f"重叠日 {ov_date} 对账: both_fin={int(both_fin.sum())}, only_cloud={only_c}, only_local={only_l}, max_rel_diff={ov_rel_diff:.2e}")
    assert ov_rel_diff < 1e-4, f"重叠日 {ov_date} 数值偏差过大: {ov_rel_diff}"

    # 拼入 2026-11-18 ~ 2026-12-02 尾段
    cube[ov_idx + 1 :] = tail_arr[1:]
    feat_m30 = cube.reshape(d_len * SLOTS, s_len, 6)

    out_dir.mkdir(parents=True, exist_ok=True)
    np.save(out_dir / "feat_m30_raw.npy", feat_m30)

    meta = {
        "round": "r2_m30",
        "freq": "m30",
        "bars_per_day": SLOTS,
        "seq_len_bars": 60,     # 60 根 30 分钟 K 线 = 7.5 交易日 (对齐 FactorGCL T=60)
        "future_seq_bars": 40,  # 40 根 30 分钟 K 线 = 5 交易日 (严格在 22 日隔离带内)
        "base_pack": str(base_pack),
        "dates": dates_all,
        "symbols": symbols,
        "n_days": d_len,
        "n_bars": d_len * SLOTS,
        "n_symbols": s_len,
        "n_features": 6,
        "n_labels": 4,
        "feature_names": list(FEATURE_NAMES),
        "overlap_20261117": {
            "both_fin": int(both_fin.sum()),
            "only_cloud": only_c,
            "only_local": only_l,
            "max_rel_diff": ov_rel_diff,
        },
        "non_nan_ratio": round(float(np.isfinite(feat_m30).mean()), 6),
        "files_sha256": {"feat_m30_raw.npy": _sha256_file(out_dir / "feat_m30_raw.npy")},
        "code_sha256": {Path(__file__).name: _sha256_file(Path(__file__).resolve())},
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    _atomic_json(meta, out_dir / "meta.json")
    _log(
        f"build-m30 完成 ({time.time()-t0:.1f}s) -> {out_dir} | "
        f"shape={feat_m30.shape}, non_nan={meta['non_nan_ratio']:.4f}"
    )
    return out_dir


def main() -> None:
    ap = argparse.ArgumentParser(description="构建 FactorGCL 滑动周线/30分钟线 6 维特征包")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pw = sub.add_parser("build-w5")
    pw.add_argument("--base-pack", type=Path, required=True)
    pw.add_argument("--pre-dir", type=Path, required=True)
    pw.add_argument("--out-dir", type=Path, required=True)
    pw.add_argument("--bar-days", type=int, default=5)

    pm = sub.add_parser("build-m30")
    pm.add_argument("--base-pack", type=Path, required=True)
    pm.add_argument("--tail-dir", type=Path, required=True)
    pm.add_argument("--matrix-root", type=Path, required=True)
    pm.add_argument("--out-dir", type=Path, required=True)
    pm.add_argument("--workers", type=int, default=8)

    args = ap.parse_args()
    if args.cmd == "build-w5":
        build_w5(args.base_pack, args.pre_dir, args.out_dir, bar_days=args.bar_days)
    elif args.cmd == "build-m30":
        build_m30(args.base_pack, args.tail_dir, args.matrix_root, args.out_dir, workers=args.workers)


if __name__ == "__main__":
    main()
