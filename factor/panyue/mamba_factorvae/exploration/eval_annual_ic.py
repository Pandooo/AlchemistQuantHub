"""
Evaluate annual IC for trained checkpoints vs v3 benchmark.
Loads all seed checkpoints for a given year, runs inference on every trading date,
computes daily RankIC against 21-day forward returns, and compares with v3.

Usage:
    python eval_annual_ic.py --dataset daily --year 2018 --tag seq60
    python eval_annual_ic.py --dataset daily --year 2018 --tag seq60 --v3-path .data/factor/result/other/remote_hy_scores_v3/score.parquet
"""
from __future__ import annotations
import argparse
import os
import sys
import time
import numpy as np
import pandas as pd

os.environ.setdefault("MFVAE_PHASE", "infer_only")
os.environ.setdefault("PYTHONUNBUFFERED", "1")


def _parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--dataset", default="daily", choices=["daily", "weekly", "intraday"])
    p.add_argument("--year", type=int, required=True, help="bar_year = 加载哪年 checkpoint (训练截止年的下一年)")
    p.add_argument("--eval-years", default=None,
                   help="逗号分隔的评估年份 (默认=--year). 用于 IS/OOS 校准: 如 2015,2017,2018 = 训练年/验证年/部署年")
    p.add_argument("--tag", default=None)
    p.add_argument("--seq-len", type=int, default=None)
    p.add_argument("--v3-path", default=None, help="path to v3 score.parquet")
    p.add_argument("--top-k", type=int, default=0, help="use only top-K seeds by val_ic (0=all)")
    p.add_argument("--calib-out", default=None, help="把 (eval_year, our_ic, v3_ic, ratio) 三元组追加写入此 JSON 供校准")
    return p.parse_args()


def main():
    args = _parse_args()

    if args.seq_len:
        os.environ["MFVAE_SEQ_LEN"] = str(args.seq_len)

    import torch

    _AQH_ROOT = os.environ.get("AQH_ROOT", os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")))
    sys.path.insert(0, _AQH_ROOT)

    import importlib.util
    _FACTOR_PY = os.path.join(os.path.dirname(__file__), "factor.py")
    _spec = importlib.util.spec_from_file_location("_mfvae_factor", _FACTOR_PY)
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)

    _build_daily_features = _mod._build_daily_features
    _build_weekly_features = _mod._build_weekly_features
    _stack_panel = _mod._stack_panel
    _fit_scaler = _mod._fit_scaler
    _apply_scaler = _mod._apply_scaler
    _load_all_seed_ckpts = _mod._load_all_seed_ckpts
    _infer = _mod._infer
    _label_y = _mod._label_y
    _eval_rank_ic = _mod._eval_rank_ic
    _log = _mod._log

    SEQ_LEN = _mod.SEQ_LEN
    PRED_HORIZON = _mod.PRED_HORIZON
    DEVICE = _mod.DEVICE

    BUILD_FN = {
        "daily": (_build_daily_features,
                  [_mod.OPEN, _mod.HIGH, _mod.LOW, _mod.CLOSE, _mod.VOLUME,
                   _mod.VWAP, _mod.TURNOVER, _mod.ADJ, _mod.MARKET_CAP, _mod.AMOUNT]),
        "weekly": (_build_weekly_features,
                   [_mod.OPEN, _mod.HIGH, _mod.LOW, _mod.CLOSE, _mod.VOLUME,
                    _mod.VWAP, _mod.TURNOVER, _mod.ADJ, _mod.MARKET_CAP, _mod.AMOUNT]),
    }

    tag = args.tag or (f"seq{args.seq_len}" if args.seq_len else "")
    ckpt_dataset = f"{args.dataset}_{tag}" if tag else args.dataset
    year = args.year

    _log(f"=== eval_annual_ic: {ckpt_dataset} year={year} SEQ_LEN={SEQ_LEN} ===")

    # Load data
    from quant_core.data.adapter import MatrixAdapter
    adapter = MatrixAdapter()

    build_fn, fields = BUILD_FN[args.dataset]
    t0 = time.time()
    data = {}
    for name in fields:
        df = adapter.get_matrix(name)
        if isinstance(df.index, pd.MultiIndex):
            df = df.droplevel(0)
            df = df[~df.index.duplicated(keep="last")]
        df.index = pd.to_datetime(df.index)
        data[name] = df.sort_index()
    _log(f"matrices loaded in {time.time() - t0:.1f}s")

    frames, close_adj, symbols = build_fn(data)
    raw_panel, dates = _stack_panel(frames, symbols)
    refit_scaler = _fit_scaler(raw_panel, dates)
    _log(f"panel: {raw_panel.shape}, dates: {len(dates)}")

    # Load checkpoints
    input_dim = raw_panel.shape[-1]
    ckpts = _load_all_seed_ckpts(ckpt_dataset, year, input_dim)
    if not ckpts:
        _log(f"ERROR: no checkpoints found for {ckpt_dataset} year={year}")
        return

    # ★ 用 checkpoint 训练时存的 scaler (与训练严格一致), 而非重拟合; 缺失才 fallback 重拟合
    ckpt_scaler = next((sc for _, _, _, sc in ckpts if sc is not None), None)
    if ckpt_scaler is not None:
        # 诊断: ckpt scaler vs 重拟合 scaler 的差异
        try:
            for k in ("med", "mad", "mean", "std"):
                if k in ckpt_scaler and k in refit_scaler:
                    d = float(np.nanmax(np.abs(
                        np.asarray(ckpt_scaler[k]) - np.asarray(refit_scaler[k]))))
                    _log(f"  scaler[{k}] ckpt-vs-refit max|Δ|={d:.4g}")
        except Exception as e:
            _log(f"  scaler diff check skipped: {e}")
        scaler = ckpt_scaler
        _log("使用 checkpoint 存储的训练 scaler (一致性优先)")
    else:
        scaler = refit_scaler
        _log("checkpoint 无存储 scaler, fallback 重拟合 (2016 锚定)")
    scaled = _apply_scaler(raw_panel, scaler)

    # Report per-seed val_ic and optionally select top-K
    seed_ics = [(s, meta.get("best_val_ic", float("nan"))) for s, _, meta, _ in ckpts]
    seed_ics.sort(key=lambda x: -x[1] if np.isfinite(x[1]) else float("inf"))
    _log(f"seed val_ic ranking:")
    for s, vic in seed_ics:
        _log(f"  seed={s} val_ic={vic:.4f}")

    if args.top_k > 0 and args.top_k < len(ckpts):
        top_seeds = {s for s, _ in seed_ics[:args.top_k]}
        ckpts = [(s, m, meta, sc) for s, m, meta, sc in ckpts if s in top_seeds]
        _log(f"using top-{args.top_k} seeds: {sorted(top_seeds)}")

    models = [m.to(DEVICE).eval() for _, m, _, _ in ckpts]
    _log(f"loaded {len(models)} seed models")
    seed_mean_val_ic = float(np.nanmean([v for _, v in seed_ics])) if seed_ics else float("nan")

    date_years = pd.to_datetime(dates).year.to_numpy()

    # v3 benchmark 加载一次, 多年复用
    v3_path = args.v3_path or os.path.join(
        _AQH_ROOT, ".data/factor/result/other/remote_hy_scores_v3/score.parquet")
    v3 = None
    common_syms = None
    if os.path.exists(v3_path):
        v3 = pd.read_parquet(v3_path)
        v3.index = pd.to_datetime(v3.index)
        common_syms = sorted(set(v3.columns) & set(symbols))
        _log(f"v3 loaded, common symbols: {len(common_syms)}")
    else:
        _log(f"v3 path not found: {v3_path}")

    def _our_annual_ic(eval_year: int):
        year_indices = np.flatnonzero(date_years == eval_year)
        daily_ics = []
        for idx in year_indices:
            i = int(idx)
            if i < SEQ_LEN - 1 or i + PRED_HORIZON >= len(dates):
                continue
            panel_slice = scaled[i - SEQ_LEN + 1: i + 1]
            alpha, _ = _infer(models, panel_slice, symbols)
            y = _label_y(close_adj, i, symbols)
            ic = _eval_rank_ic(alpha, y)
            if np.isfinite(ic):
                daily_ics.append(ic)
        if not daily_ics:
            return np.nan, np.nan, np.nan, 0
        a_ic = float(np.mean(daily_ics))
        a_std = float(np.std(daily_ics))
        return a_ic, a_std, (a_ic / a_std if a_std > 0 else np.nan), len(daily_ics)

    def _v3_annual_ic(eval_year: int):
        if v3 is None or not common_syms:
            return np.nan
        close_df = close_adj
        v3_ics = []
        for dt in v3.index[v3.index.year == eval_year]:
            if dt not in close_df.index:
                continue
            dt_idx = close_df.index.get_loc(dt)
            if dt_idx + PRED_HORIZON >= len(close_df):
                continue
            p0 = close_df.iloc[dt_idx + 1].reindex(common_syms)
            p1 = close_df.iloc[dt_idx + PRED_HORIZON].reindex(common_syms)
            fwd_ret = (p1 / p0.replace(0, np.nan) - 1).to_numpy()
            v3_scores = v3.loc[dt, common_syms].to_numpy()
            mask = np.isfinite(v3_scores) & np.isfinite(fwd_ret)
            if mask.sum() < 30:
                continue
            a = pd.Series(v3_scores[mask]).rank(pct=True).to_numpy()
            b = pd.Series(fwd_ret[mask]).rank(pct=True).to_numpy()
            v3_ics.append(float(np.corrcoef(a, b)[0, 1]))
        return float(np.mean(v3_ics)) if v3_ics else np.nan

    # 评估年份: 默认 = bar_year (部署年); 校准时传 训练年,验证年,部署年
    eval_years = ([int(y) for y in args.eval_years.split(",")]
                  if args.eval_years else [year])
    calib_rows = []
    _log(f"\n=== {ckpt_dataset} ckpt_year={year} seed_mean_val_ic={seed_mean_val_ic:.4f} ===")
    _log(f"{'eval_year':>10} {'role':>8} {'our_IC':>9} {'ICIR':>7} {'v3_IC':>9} {'ratio':>8} {'gate':>8} {'PASS':>5}")
    for ey in eval_years:
        role = ("train_IS" if ey < year - 1 else "val" if ey == year - 1 else "deploy_OOS")
        our_ic, our_std, our_icir, n = _our_annual_ic(ey)
        v3_ic = _v3_annual_ic(ey)
        gate_pct = 0.70 if ey < 2020 else 0.90
        gate = v3_ic * gate_pct if np.isfinite(v3_ic) else np.nan
        ratio = (our_ic / v3_ic) if (np.isfinite(v3_ic) and v3_ic > 0) else np.nan
        passed = "YES" if (np.isfinite(gate) and our_ic >= gate) else "NO"
        _log(f"{ey:>10} {role:>8} {our_ic*100:>8.2f}% {our_icir:>7.2f} {v3_ic*100:>8.2f}% "
             f"{ratio*100 if np.isfinite(ratio) else float('nan'):>7.1f}% {gate*100 if np.isfinite(gate) else float('nan'):>7.2f}% {passed:>5}  (n={n})")
        calib_rows.append({
            "ckpt_dataset": ckpt_dataset, "ckpt_year": year, "eval_year": ey, "role": role,
            "n_seeds": len(models), "seed_mean_val_ic": seed_mean_val_ic,
            "our_annual_ic": our_ic, "our_icir": our_icir, "v3_annual_ic": v3_ic,
            "ratio": ratio, "gate_pct": gate_pct, "gate": gate, "passed": passed, "n_dates": n,
        })

    if args.calib_out:
        import json
        existing = []
        if os.path.exists(args.calib_out):
            try:
                with open(args.calib_out) as f:
                    existing = json.load(f)
            except Exception:
                existing = []
        existing.extend(calib_rows)
        with open(args.calib_out, "w") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)
        _log(f"\n校准三元组已追加写入 {args.calib_out} ({len(calib_rows)} 行)")

    for m in models:
        m.cpu()
    torch.cuda.empty_cache()
    _log(f"\ntotal time: {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
