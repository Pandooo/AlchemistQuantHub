#!/usr/bin/env python3
"""us_cmm_research r1 — 数据整理 + pack 构建 (construct SKILL §4.8 三文件之 feature_r{N}.py).

SPEC: factor/panyue/us_cmm_research/SPEC.md (v0.1.1)

职责: matrix 装载 (MatrixAdapter, exploration 脚本允许) → 逐月末切窗 → 调 factor_r1 纯函数算
universe / 形成期收益 / 26 特征 / 排名映射 → 标签 (下月对数收益, 截面 z-score) → pack 落盘与校验。
不该出现的东西: 训练循环、模型前向、BaseFactor 类。

用法:
  .venv/bin/python3 feature_r1.py build-pack [--end 2026-09-02] [--out rounds/r1/cache/pack_us_cmm_r1.pt] [--limit-months N]
  .venv/bin/python3 feature_r1.py inspect --pack PATH
  .venv/bin/python3 feature_r1.py parity-check --pack PATH [--month 2019-12]   # SM 信号: pack 路径 vs execute_factor 路径
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import factor_r1 as FM  # noqa: E402

RESEARCH_DIR = HERE.parent
PROJECT_ROOT = RESEARCH_DIR.parents[2]
DEFAULT_ROUND_DIR = FM.resolve_round_dir(RESEARCH_DIR)                    # SPEC.3.5 ROUND_DIR
DEFAULT_PACK = FM.resolve_pack_path(RESEARCH_DIR, DEFAULT_ROUND_DIR)     # SPEC.3.5 PACK_REUSE
DATA_START = "1994-06-01"          # 需要 2000-01 前 1260 个交易日的 is_active
PRICE_LOAD_START = "1998-06-01"    # 需要 2000-01 前 274 行价格


def _log(msg: str) -> None:
    print(f"[feature_r1 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _flat(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex):
        df = df.droplevel(0)
    df.index = pd.DatetimeIndex(pd.to_datetime(df.index)).normalize()
    return df.sort_index()


def load_panels(end: str) -> dict[str, pd.DataFrame]:
    """装载 7 个 gild chain 轴 matrix, 统一到 close 的 (dates, columns) 轴。"""
    from quant_core.matrix import MatrixAdapter

    ad = MatrixAdapter()
    close = _flat(ad.get_matrix(FM.MX_CLOSE, start=PRICE_LOAD_START, end=end)).astype(np.float32)
    cols = close.columns
    panels: dict[str, pd.DataFrame] = {FM.MX_CLOSE: close}
    for name in (FM.MX_ADJ, FM.MX_VOLUME, FM.MX_HIGH, FM.MX_LOW, FM.MX_MARKET_CAP):
        df = _flat(ad.get_matrix(name, start=PRICE_LOAD_START, end=end)).reindex(index=close.index, columns=cols)
        panels[name] = df.astype(np.float32)
        _log(f"loaded {name}: {df.shape}")
    act = _flat(ad.get_matrix(FM.MX_IS_ACTIVE, start=DATA_START, end=end)).reindex(columns=cols).fillna(0.0)
    panels[FM.MX_IS_ACTIVE] = act.astype(np.float32)
    _log(f"loaded {FM.MX_IS_ACTIVE}: {act.shape}; close {close.shape} {close.index[0].date()}..{close.index[-1].date()}")
    return panels


def load_acc_panels(cols: pd.Index) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """SPEC.5.1 月末 as-of 会计消费层 (20 个 matrix) → {输入键: (dates[ns], values[月末 × symbols])}, 列轴对齐 close。
    与 factor.py 的 preserve_pit_history 路径读到的是同一批月末行 (ann == biz == 月末)。"""
    from quant_core.matrix import MatrixAdapter

    ad = MatrixAdapter()
    acc: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for key, name in FM.MX_ACC.items():
        df = _flat(ad.get_matrix(name)).reindex(columns=cols)
        acc[key] = (df.index.values.astype("datetime64[ns]"), df.to_numpy(dtype=np.float64))
    _log(f"loaded {len(acc)} accounting panels: {acc['AT'][0][0].astype('datetime64[D]')}..{acc['AT'][0][-1].astype('datetime64[D]')} × {len(cols)}")
    return acc


def month_end_positions(dates: pd.DatetimeIndex, start_month: str, end_date: pd.Timestamp) -> list[int]:
    """gild 交易日历下每个自然月的最后一个交易日的位置 (含 start_month 起)。"""
    per = dates.to_period("M")
    df = pd.DataFrame({"pos": np.arange(len(dates)), "per": per})
    last = df.groupby("per")["pos"].last()
    last = last[(last.index >= pd.Period(start_month, freq="M")) & (dates[last.values] <= end_date)]
    return last.astype(int).tolist()


def build_month(panels: dict[str, pd.DataFrame], pos: int, acc: dict | None = None) -> dict | None:
    """在 close 轴位置 pos (信号日 T) 上, 切窗并调 factor_r1 纯函数。acc 非 None 时追加 SPEC.3.2b 会计特征 (76 列)。"""
    close = panels[FM.MX_CLOSE]
    dates = close.index
    if pos - (FM.PRICE_WINDOW - 1) < 0:
        return None
    T = dates[pos]
    lo = pos - (FM.PRICE_WINDOW - 1)
    sl = slice(lo, pos + 1)
    c = close.values[sl]
    a = panels[FM.MX_ADJ].values[sl]
    v = panels[FM.MX_VOLUME].values[sl]
    h = panels[FM.MX_HIGH].values[sl]
    l_ = panels[FM.MX_LOW].values[sl]
    mc = panels[FM.MX_MARKET_CAP].values[sl]
    act_df = panels[FM.MX_IS_ACTIVE]
    apos = act_df.index.searchsorted(T, side="right") - 1
    a_lo = max(0, apos - (FM.ACTIVE_WINDOW - 1))
    act = act_df.values[a_lo: apos + 1]
    act_dates = act_df.index[a_lo: apos + 1]

    log_ret = np.diff(FM._safe_log(c.astype(np.float64) * a.astype(np.float64)), axis=0)
    r, mask = FM.formation_block(log_ret)
    valid_count = mask.sum(axis=1)
    pool = FM.universe_mask(act, act_dates, T, valid_count, c[-1])
    if pool.sum() == 0:
        return None
    market = FM.market_proxy(log_ret, pool)
    chars = FM.compute_characteristics(c, a, v, h, l_, mc, act, log_ret, market)
    if acc is not None:
        acc_chars = FM.compute_accounting_characteristics(acc, T, mc[-1].astype(np.float64))
        chars = np.concatenate([chars, acc_chars], axis=1)
    x = FM.rank_to_unit(chars, pool)
    missing = np.isnan(chars[pool]).mean(axis=0) if pool.any() else np.full(chars.shape[1], np.nan)
    return {
        "T": T, "pool": pool, "x": x, "r": r, "mask": mask, "chars_missing": missing,
        "log_padj_T": FM._safe_log(c[-1].astype(np.float64) * a[-1].astype(np.float64)),
    }


def build_pack(end: str, out: Path, limit_months: int | None = None, start_month: str = FM.TRAIN_START_MONTH) -> Path:
    t0 = time.time()
    panels = load_panels(end)
    close = panels[FM.MX_CLOSE]
    dates = close.index
    symbols = np.asarray(close.columns, dtype=object)
    acc = load_acc_panels(close.columns)                                   # 0.3.0: 会计特征输入
    positions = month_end_positions(dates, start_month, pd.Timestamp(end))
    if limit_months:
        positions = positions[:limit_months]
    _log(f"signal months: {len(positions)} ({dates[positions[0]].date()} .. {dates[positions[-1]].date()})")

    X, R, M, Y, MID, SID = [], [], [], [], [], []
    months: list[pd.Timestamp] = []
    pool_counts: list[int] = []
    label_stats: list[tuple[float, float, int]] = []
    char_missing: list[np.ndarray] = []
    prev = None
    for k, pos in enumerate(positions):
        blk = build_month(panels, pos, acc)
        if blk is None:
            _log(f"skip {dates[pos].date()}: 窗口不足或池为空")
            continue
        if prev is not None:
            # 上一月的标签 = ln(P^adj_T / P^adj_{T_prev}) 在上一月池内截面 z-score (📖 p4 fn4, M1)
            y_raw = blk["log_padj_T"] - prev["log_padj_T"]
            ppool = prev["pool"]
            yy = y_raw[ppool]
            fin = np.isfinite(yy)
            mu = float(np.nanmean(yy[fin])) if fin.any() else np.nan
            sd = float(np.nanstd(yy[fin], ddof=1)) if fin.sum() > 1 else np.nan
            y_z = np.where(fin & np.isfinite(sd) & (sd > 0), (yy - mu) / sd, np.nan)
            Y[-1] = y_z.astype(np.float32)
            label_stats.append((mu, sd, int(fin.sum())))
        pool = blk["pool"]
        idx = np.where(pool)[0]
        X.append(blk["x"][idx]); R.append(blk["r"][idx]); M.append(blk["mask"][idx])
        Y.append(np.full(idx.size, np.nan, dtype=np.float32))
        MID.append(np.full(idx.size, len(months), dtype=np.int32)); SID.append(idx.astype(np.int32))
        months.append(blk["T"]); pool_counts.append(int(idx.size)); char_missing.append(blk["chars_missing"])
        prev = blk
        if k % 12 == 0:
            _log(f"{blk['T'].date()} pool={idx.size} valid_med={int(np.median(blk['mask'][idx].sum(1)))} "
                 f"elapsed={time.time() - t0:.0f}s")

    pack = {
        "schema_version": FM.PACK_SCHEMA_VERSION,
        "variant": FM.VARIANT,
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "universe_policy": {"id": FM.UNIVERSE_POLICY_ID, "point_in_time": True,
                            "rule": "is_active(T) & is_active(T-365d) & formation_valid>=208 & finite(close_T)"},
        "matrix_names": list(FM.PRICE_FIELDS) + [FM.MX_IS_ACTIVE] + list(FM.ACC_FIELDS),
        "data_end": str(pd.Timestamp(end).date()),
        "char_names": list(FM.ALL_CHAR_NAMES),                              # 26 市场 + 50 会计; 变体训练时按名切列
        "label": "ln(P_adj[next month-end]/P_adj[T]) cross-sectional z-score within pool_T; last month NaN",
        "months": [str(t.date()) for t in months],
        "symbols": symbols.tolist(),
        "pool_counts": pool_counts,
        "label_stats": label_stats,
        "char_missing_rate": np.vstack(char_missing).astype(np.float32),
        "x": torch.from_numpy(np.concatenate(X)),
        "r": torch.from_numpy(np.concatenate(R)),
        "mask": torch.from_numpy(np.concatenate(M)),
        "y": torch.from_numpy(np.concatenate(Y)),
        "month_id": torch.from_numpy(np.concatenate(MID)),
        "sym_id": torch.from_numpy(np.concatenate(SID)),
        "code_sha256": FM.code_sha256(),
    }
    pack["pack_sha256"] = pack_content_sha256(pack)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    torch.save(pack, tmp)
    os.replace(tmp, out)
    n = int(pack["x"].shape[0])
    _log(f"pack saved: {out} samples={n:,} months={len(months)} size={out.stat().st_size / 1e9:.2f} GB "
         f"elapsed={time.time() - t0:.0f}s sha={pack['pack_sha256'][:12]}")
    return out


def pack_content_sha256(pack: dict) -> str:
    d = hashlib.sha256()
    d.update(str(pack["schema_version"]).encode())
    d.update(pack["variant"].encode())
    d.update(json.dumps(pack["universe_policy"], sort_keys=True).encode())
    d.update(json.dumps(pack["months"]).encode())
    d.update(json.dumps(pack["char_names"]).encode())
    for key in ("x", "r", "mask", "y", "month_id", "sym_id"):
        arr = pack[key].numpy()
        d.update(key.encode()); d.update(str(arr.dtype).encode()); d.update(json.dumps(list(arr.shape)).encode())
        d.update(np.ascontiguousarray(arr).view(np.uint8).tobytes())
    return d.hexdigest()


def load_pack(path: Path, verify: bool = True) -> dict:
    pack = torch.load(path, map_location="cpu", weights_only=False)
    if pack.get("schema_version") != FM.PACK_SCHEMA_VERSION:
        raise ValueError(f"pack schema {pack.get('schema_version')} != {FM.PACK_SCHEMA_VERSION}")
    if verify:
        sha = pack_content_sha256(pack)
        if sha != pack.get("pack_sha256"):
            raise ValueError("pack 内容摘要不匹配 (文件损坏或被改写)")
    return pack


def cmd_inspect(pack_path: Path) -> None:
    pack = load_pack(pack_path)
    months = pack["months"]
    print(f"variant={pack['variant']} schema={pack['schema_version']} built={pack['built_at']} sha={pack['pack_sha256'][:12]}")
    print(f"months={len(months)} {months[0]}..{months[-1]} samples={pack['x'].shape[0]:,} chars={len(pack['char_names'])}")
    pc = np.asarray(pack["pool_counts"])
    print(f"pool per month: min={pc.min()} median={int(np.median(pc))} max={pc.max()}")
    y = pack["y"].numpy()
    print(f"label finite share={np.isfinite(y).mean():.3f}")
    miss = pack["char_missing_rate"]
    years = pd.to_datetime(months).year
    df = pd.DataFrame(miss, columns=pack["char_names"]); df["year"] = years
    key = ["market_equity", "turnover_126d", "zero_trades_252d", "bidaskhl_21d", "age"]
    print("缺失率 (按年均值, %):")
    print((df.groupby("year")[key].mean() * 100).round(1).to_string())
    valid = pack["mask"].numpy().sum(1)
    print(f"形成期有效日: min={valid.min()} p05={np.percentile(valid, 5):.0f} median={np.median(valid):.0f}")


def cmd_parity_check(pack_path: Path, month: str | None) -> None:
    """SM 信号在 pack 路径 (feature_r1 切窗) 与 execute_factor 路径 (factor.py FactorSM) 上必须逐位一致。"""
    from quant_core.factor import execute_factor
    import factor as F  # noqa: E402  (exploration/factor.py)

    pack = load_pack(pack_path)
    months = pd.to_datetime(pack["months"])
    if month is None:
        k = len(months) - 1
    else:
        per = pd.Period(month, freq="M")
        k = int(np.where(months.to_period("M") == per)[0][0])
    T = months[k]
    mid = pack["month_id"].numpy() == k
    r = pack["r"].numpy()[mid]; m = pack["mask"].numpy()[mid]
    sids = pack["sym_id"].numpy()[mid]
    symbols = np.asarray(pack["symbols"], dtype=object)[sids]
    sm_pack = pd.Series(FM.sm_signal(r, m), index=symbols)
    fv = execute_factor(F.FactorSM, start=str(T.date()), end=str(T.date()))
    fv.index = pd.to_datetime(fv.index)
    sm_calc = fv.loc[T]
    common = sm_pack.index.intersection(sm_calc.dropna().index)
    diff = (sm_pack.reindex(common) - sm_calc.reindex(common)).abs()
    extra_calc = sm_calc.dropna().index.difference(sm_pack.index)
    print(f"T={T.date()} pack_pool={len(sm_pack)} calc_pool={sm_calc.notna().sum()} common={len(common)} "
          f"max|diff|={diff.max():.3e} calc-only={len(extra_calc)} pack-only={len(sm_pack.index.difference(sm_calc.dropna().index))}")
    ok = len(common) == len(sm_pack) == int(sm_calc.notna().sum()) and (diff.max() < 1e-6)
    print("PARITY", "PASS" if ok else "FAIL")
    if not ok:
        sys.exit(2)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build-pack")
    b.add_argument("--end", default="2026-09-02")
    b.add_argument("--out", default=str(DEFAULT_PACK))
    b.add_argument("--limit-months", type=int, default=None)
    b.add_argument("--start-month", default=FM.TRAIN_START_MONTH)
    i = sub.add_parser("inspect"); i.add_argument("--pack", default=str(DEFAULT_PACK))
    p = sub.add_parser("parity-check"); p.add_argument("--pack", default=str(DEFAULT_PACK)); p.add_argument("--month", default=None)
    args = ap.parse_args()
    if args.cmd == "build-pack":
        build_pack(args.end, Path(args.out), args.limit_months, args.start_month)
    elif args.cmd == "inspect":
        cmd_inspect(Path(args.pack))
    elif args.cmd == "parity-check":
        cmd_parity_check(Path(args.pack), args.month)


if __name__ == "__main__":
    main()
