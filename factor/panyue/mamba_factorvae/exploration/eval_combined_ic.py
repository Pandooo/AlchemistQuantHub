"""
全量 3 频合成因子年度 IC 评估 (goal 核心: 每年完整因子合成 + 对比 v3)。

合成 = daily/weekly/intraday 三个子因子各自 N-seed 集成 → 截面 zscore → 逆方差加权
(SPEC §4.4 ①, 与 factor.py Factor.calc 确定性合成口径一致, 无需单独训练 Stage-2)。

用法:
    python eval_combined_ic.py --year 2018 \
        --daily-tag seq250v9 --weekly-tag seq250weekly --intraday-tag seq250intraday \
        --seq-len 250 --eval-years 2016,2017,2018 --calib-out /tmp/calib_combined.json

只读 checkpoint, 不训练。某子因子 tag 缺失则跳过该频, 用可用频合成 (并打印警告)。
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
    p.add_argument("--year", type=int, required=True, help="bar_year = 加载哪年 checkpoint")
    p.add_argument("--eval-years", default=None, help="逗号分隔评估年份 (默认=--year)")
    p.add_argument("--daily-tag", default=None, help="daily 子因子 checkpoint tag (如 seq250v9)")
    p.add_argument("--weekly-tag", default=None)
    p.add_argument("--intraday-tag", default=None)
    p.add_argument("--seq-len", type=int, default=None)
    p.add_argument("--top-k", type=int, default=0, help="每子因子按 val_ic 取前 K seed (0=全部)")
    p.add_argument("--synth", default="invvar", choices=["invvar", "lightgbm"],
                   help="合成方式: invvar=逆方差线性加权(默认); lightgbm=非线性树合成(华源系列101 rank6)")
    p.add_argument("--lgb-train-years", type=int, default=3, help="lightgbm 用 eval年前 N 年样本训练 (时间隔离防泄露)")
    p.add_argument("--v3-path", default=None)
    p.add_argument("--calib-out", default=None)
    return p.parse_args()


def main():
    args = _parse_args()
    if args.seq_len:
        os.environ["MFVAE_SEQ_LEN"] = str(args.seq_len)

    import torch  # noqa

    _AQH_ROOT = os.environ.get("AQH_ROOT", os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")))
    sys.path.insert(0, _AQH_ROOT)

    import importlib.util
    _FACTOR_PY = os.path.join(os.path.dirname(__file__), "factor.py")
    _spec = importlib.util.spec_from_file_location("_mfvae_factor", _FACTOR_PY)
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)

    _log = _mod._log
    SEQ_LEN = _mod.SEQ_LEN
    PRED_HORIZON = _mod.PRED_HORIZON

    from quant_core.data.adapter import MatrixAdapter
    adapter = MatrixAdapter()

    # 三频特征构建函数 + 所需 matrix 字段
    OHLCV = [_mod.OPEN, _mod.HIGH, _mod.LOW, _mod.CLOSE, _mod.VOLUME,
             _mod.VWAP, _mod.TURNOVER, _mod.ADJ, _mod.MARKET_CAP, _mod.AMOUNT]
    DATASET_SPECS = {
        "daily": (args.daily_tag, _mod._build_daily_features, OHLCV),
        "weekly": (args.weekly_tag, _mod._build_weekly_features, OHLCV),
        "intraday": (args.intraday_tag, _mod._build_intraday_features,
                     list(_mod._INTRADAY_FIELDS) + [_mod.CLOSE, _mod.ADJ]),
    }

    def _load_matrices(fields):
        data = {}
        for name in fields:
            try:
                df = adapter.get_matrix(name)
            except Exception as e:
                _log(f"  matrix 缺失 {name}: {e}")
                return None
            if isinstance(df.index, pd.MultiIndex):
                df = df.droplevel(0)
                df = df[~df.index.duplicated(keep="last")]
            df.index = pd.to_datetime(df.index)
            data[name] = df.sort_index()
        return data

    # 为每个可用子因子构建: models, scaled panel, dates, symbols
    t0 = time.time()
    subs = {}  # name -> dict(models, scaled, dates, symbols, date_idx)
    close_adj_ref = None
    for name, (tag, build_fn, fields) in DATASET_SPECS.items():
        if not tag:
            _log(f"[{name}] 无 tag, 跳过")
            continue
        data = _load_matrices(fields)
        if data is None:
            _log(f"[{name}] matrix 不全, 跳过")
            continue
        built = build_fn(data)
        if built is None or built[0] is None:
            _log(f"[{name}] 特征构建失败, 跳过")
            continue
        frames, close_adj, symbols = built
        raw_panel, dates = _mod._stack_panel(frames, symbols)
        ckpt_dataset = f"{name}_{tag}"
        input_dim = raw_panel.shape[-1]
        ckpts = _mod._load_all_seed_ckpts(ckpt_dataset, args.year, input_dim)
        if not ckpts:
            _log(f"[{name}] 无 checkpoint ({ckpt_dataset} year={args.year}), 跳过")
            continue
        seed_ics = sorted([(s, meta.get("best_val_ic", float("nan"))) for s, _, meta, _ in ckpts],
                          key=lambda x: -x[1] if np.isfinite(x[1]) else float("inf"))
        if args.top_k > 0 and args.top_k < len(ckpts):
            keep = {s for s, _ in seed_ics[:args.top_k]}
            ckpts = [(s, m, meta, sc) for s, m, meta, sc in ckpts if s in keep]
        ckpt_scaler = next((sc for _, _, _, sc in ckpts if sc is not None), None)
        scaler = ckpt_scaler if ckpt_scaler is not None else _mod._fit_scaler(raw_panel, dates)
        scaled = _mod._apply_scaler(raw_panel, scaler)
        models = [m.to(_mod.DEVICE).eval() for _, m, _, _ in ckpts]
        subs[name] = {
            "models": models, "scaled": scaled, "dates": dates, "symbols": symbols,
            "date_idx": {pd.Timestamp(dt): i for i, dt in enumerate(dates)},
            "n_seeds": len(models),
            "val_ic_mean": float(np.nanmean([v for _, v in seed_ics])),
        }
        if name == "daily":
            close_adj_ref = close_adj
        elif close_adj_ref is None:
            close_adj_ref = close_adj
        _log(f"[{name}] {len(models)} seed, panel={raw_panel.shape}, "
             f"seed_val_ic_mean={subs[name]['val_ic_mean']:.4f}")

    if not subs:
        _log("ERROR: 无任何可用子因子, 退出")
        return
    _log(f"可用子因子: {list(subs.keys())} (载入 {time.time()-t0:.1f}s)")

    # v3 benchmark
    v3_path = args.v3_path or os.path.join(
        _AQH_ROOT, ".data/factor/result/other/remote_hy_scores_v3/score.parquet")
    v3 = None
    common_syms_v3 = None
    if os.path.exists(v3_path):
        v3 = pd.read_parquet(v3_path)
        v3.index = pd.to_datetime(v3.index)

    def _cs_z(arr):
        finite = np.isfinite(arr)
        if finite.sum() < 10:
            return np.zeros_like(arr)
        m, s = np.nanmean(arr[finite]), np.nanstd(arr[finite])
        if s < 1e-9:
            return np.zeros_like(arr)
        out = (arr - m) / s
        out[~finite] = 0.0
        return out

    def _combined_score_for_date(target_dt):
        """三频逆方差加权合成 → (combined_score dict by symbol)."""
        per_sub = {}
        for name, sub in subs.items():
            i = sub["date_idx"].get(target_dt)
            if i is None or i < SEQ_LEN - 1:
                continue
            panel_slice = sub["scaled"][i - SEQ_LEN + 1: i + 1]
            alpha, var = _mod._infer(sub["models"], panel_slice, sub["symbols"])
            per_sub[name] = pd.Series(alpha, index=sub["symbols"]), pd.Series(var, index=sub["symbols"])
        if not per_sub:
            return None
        common = None
        for s_alpha, _ in per_sub.values():
            idx = set(s_alpha.dropna().index)
            common = idx if common is None else (common & idx)
        common = sorted(common) if common else []
        if not common:
            return None
        f_cols, v_cols = [], []
        for name in per_sub:
            s_alpha, s_var = per_sub[name]
            f_cols.append(_cs_z(s_alpha.reindex(common).to_numpy(dtype=np.float64)))
            v = s_var.reindex(common).fillna(1.0).clip(lower=1e-6).to_numpy(dtype=np.float64)
            v_cols.append(v)
        f_vals = np.stack(f_cols, axis=-1)
        v_vals = np.stack(v_cols, axis=-1)
        weights = (1.0 / v_vals) / (1.0 / v_vals).sum(axis=-1, keepdims=True)
        combined = (f_vals * weights).sum(axis=-1)
        return pd.Series(combined, index=common)

    # 固定子因子列顺序 (lightgbm 特征列一致性)
    SUB_ORDER = [n for n in ("daily", "weekly", "intraday") if n in subs]

    def _date_features(target_dt, with_label=False):
        """返回 (common_syms, X[N, n_sub] 各子因子截面zscore特征, y_fwdret或None). 仅在所有子因子都有该日期时返回."""
        cols = {}
        for name in SUB_ORDER:
            sub = subs[name]
            i = sub["date_idx"].get(target_dt)
            if i is None or i < SEQ_LEN - 1:
                return None
            panel_slice = sub["scaled"][i - SEQ_LEN + 1: i + 1]
            alpha, _ = _mod._infer(sub["models"], panel_slice, sub["symbols"])
            cols[name] = pd.Series(alpha, index=sub["symbols"])
        common = None
        for s in cols.values():
            idx = set(s.dropna().index)
            common = idx if common is None else (common & idx)
        common = sorted(common) if common else []
        if len(common) < 30:
            return None
        X = np.stack([_cs_z(cols[n].reindex(common).to_numpy(dtype=np.float64)) for n in SUB_ORDER], axis=-1)
        y = None
        if with_label:
            di = subs.get("daily", {}).get("date_idx", {}).get(target_dt)
            if di is None:
                return None
            y = _mod._label_y(close_adj_ref, di, common)
        return common, X, y

    def _lightgbm_annual_ic(eval_year, train_years):
        """华源系列101: LightGBM 非线性合成. 用 eval年前 train_years 年样本训练, 预测 eval年 (时间隔离)."""
        try:
            import lightgbm as lgb
        except ImportError:
            _log("  lightgbm 未安装, 退回 invvar")
            return None
        # 收集训练样本 (eval_year 之前的年份)
        train_mask = (ref_years >= eval_year - train_years) & (ref_years < eval_year)
        Xtr, ytr = [], []
        for i in np.flatnonzero(train_mask):
            feat = _date_features(pd.Timestamp(ref_dates[int(i)]), with_label=True)
            if feat is None:
                continue
            _, X, y = feat
            m = np.isfinite(y)
            if m.sum() < 30:
                continue
            yr = pd.Series(y[m]).rank(pct=True).to_numpy()  # 截面 rank 标签
            Xtr.append(X[m]); ytr.append(yr)
        if not Xtr:
            _log(f"  lightgbm eval_year={eval_year} 无训练样本, 跳过")
            return None
        Xtr = np.concatenate(Xtr); ytr = np.concatenate(ytr)
        model = lgb.LGBMRegressor(num_leaves=15, n_estimators=200, learning_rate=0.05,
                                  reg_lambda=1.0, reg_alpha=0.5, min_child_samples=100,
                                  subsample=0.8, colsample_bytree=0.8, verbose=-1)
        model.fit(Xtr, ytr)
        # 预测 eval_year
        ics = []
        for i in np.flatnonzero(ref_years == eval_year):
            feat = _date_features(pd.Timestamp(ref_dates[int(i)]), with_label=True)
            if feat is None:
                continue
            syms, X, y = feat
            pred = model.predict(X)
            ic = _mod._eval_rank_ic(pred, y)
            if np.isfinite(ic):
                ics.append(ic)
        if not ics:
            return np.nan, np.nan, 0
        a = float(np.mean(ics))
        return a, (a / np.std(ics) if np.std(ics) > 0 else np.nan), len(ics)

    ref_dates = subs.get("daily", next(iter(subs.values())))["dates"]
    ref_years = pd.to_datetime(ref_dates).year.to_numpy()

    def _combined_annual_ic(eval_year):
        ics = []
        for i in np.flatnonzero(ref_years == eval_year):
            dt = pd.Timestamp(ref_dates[int(i)])
            comb = _combined_score_for_date(dt)
            if comb is None:
                continue
            di = subs.get("daily", {}).get("date_idx", {}).get(dt)
            if di is None:
                continue
            y = _mod._label_y(close_adj_ref, di, list(comb.index))
            ic = _mod._eval_rank_ic(comb.to_numpy(dtype=np.float64), y)
            if np.isfinite(ic):
                ics.append(ic)
        if not ics:
            return np.nan, np.nan, 0
        a = float(np.mean(ics))
        return a, (a / np.std(ics) if np.std(ics) > 0 else np.nan), len(ics)

    def _v3_annual_ic(eval_year):
        if v3 is None or close_adj_ref is None:
            return np.nan
        nonlocal_syms = sorted(set(v3.columns) & set(close_adj_ref.columns))
        ics = []
        for dt in v3.index[v3.index.year == eval_year]:
            if dt not in close_adj_ref.index:
                continue
            di = close_adj_ref.index.get_loc(dt)
            if di + PRED_HORIZON >= len(close_adj_ref):
                continue
            p0 = close_adj_ref.iloc[di + 1].reindex(nonlocal_syms)
            p1 = close_adj_ref.iloc[di + PRED_HORIZON].reindex(nonlocal_syms)
            fwd = (p1 / p0.replace(0, np.nan) - 1).to_numpy()
            sc = v3.loc[dt, nonlocal_syms].to_numpy()
            m = np.isfinite(sc) & np.isfinite(fwd)
            if m.sum() < 30:
                continue
            ics.append(float(np.corrcoef(pd.Series(sc[m]).rank().to_numpy(),
                                         pd.Series(fwd[m]).rank().to_numpy())[0, 1]))
        return float(np.mean(ics)) if ics else np.nan

    eval_years = ([int(y) for y in args.eval_years.split(",")] if args.eval_years else [args.year])
    sub_val_mean = float(np.nanmean([s["val_ic_mean"] for s in subs.values()]))
    _log(f"\n=== 合成 ({'+'.join(subs.keys())}) ckpt_year={args.year} 子因子val_ic均值={sub_val_mean:.4f} ===")
    _log(f"{'eval_year':>10} {'role':>10} {'comb_IC':>9} {'ICIR':>7} {'v3_IC':>9} {'ratio':>8} {'gate':>8} {'PASS':>5}")
    rows = []
    _log(f"合成方式: {args.synth}" + (f" (train {args.lgb_train_years}y)" if args.synth == "lightgbm" else ""))
    for ey in eval_years:
        role = ("train_IS" if ey < args.year - 1 else "val" if ey == args.year - 1 else "deploy_OOS")
        if args.synth == "lightgbm":
            res = _lightgbm_annual_ic(ey, args.lgb_train_years)
            c_ic, c_icir, n = res if res is not None else _combined_annual_ic(ey)
        else:
            c_ic, c_icir, n = _combined_annual_ic(ey)
        v3_ic = _v3_annual_ic(ey)
        gate_pct = 0.70 if ey < 2020 else 0.90
        gate = v3_ic * gate_pct if np.isfinite(v3_ic) else np.nan
        ratio = (c_ic / v3_ic) if (np.isfinite(v3_ic) and v3_ic > 0) else np.nan
        passed = "YES" if (np.isfinite(gate) and c_ic >= gate) else "NO"
        _log(f"{ey:>10} {role:>10} {c_ic*100:>8.2f}% {c_icir:>7.2f} {v3_ic*100:>8.2f}% "
             f"{ratio*100 if np.isfinite(ratio) else float('nan'):>7.1f}% "
             f"{gate*100 if np.isfinite(gate) else float('nan'):>7.2f}% {passed:>5}  (n={n})")
        rows.append({"eval_year": ey, "role": role, "subs": list(subs.keys()),
                     "combined_ic": c_ic, "icir": c_icir, "v3_ic": v3_ic, "ratio": ratio,
                     "gate": gate, "passed": passed, "n_dates": n, "sub_val_ic_mean": sub_val_mean})

    if args.calib_out:
        import json
        existing = []
        if os.path.exists(args.calib_out):
            try:
                with open(args.calib_out) as f:
                    existing = json.load(f)
            except Exception:
                existing = []
        existing.extend(rows)
        with open(args.calib_out, "w") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)
        _log(f"\n合成评估结果已写入 {args.calib_out}")

    for sub in subs.values():
        for m in sub["models"]:
            m.cpu()
    torch.cuda.empty_cache()
    _log(f"\ntotal time: {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
