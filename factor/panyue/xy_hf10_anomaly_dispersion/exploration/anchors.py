"""中间验证锚点 A1-A8 (SPEC §8.2) — 只读 matrix 类落下的日级缓存, 不读 raw。

用法: .venv/bin/python3 factor/panyue/xy_hf10_anomaly_dispersion/exploration/anchors.py [--out rounds/r1/results/anchors.json]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.runtime.paths import misc_cache_root

STAGE_ROOT = misc_cache_root() / "panyue_matrix_xyhf10_minute_anomaly"
STAGE = STAGE_ROOT / "v3"   # --stage 覆盖 (v2 = 开盘价口径首分钟, v3 = 含隔夜跳空)
WIN_QR = ("2025-01-01", "2025-05-31")       # 📖 p8 图 4
WIN_EVT = ("2026-01-01", "2026-06-30")      # 📖 p19 / p23-24 表 15


def _load(lo: str, hi: str, cols: list[str]) -> pd.DataFrame:
    files = [p for p in sorted(STAGE.glob("*.parquet")) if lo <= p.stem <= hi]
    if not files:
        return pd.DataFrame(columns=["secu_code", "date", *cols])
    return pd.concat([pd.read_parquet(p, columns=["secu_code", "date", *cols]) for p in files], ignore_index=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--stage", default="v3", help="日级缓存版本 (v2 / v3)")
    args = ap.parse_args()
    global STAGE
    STAGE = STAGE_ROOT / args.stage
    res: dict = {"stage_dir": str(STAGE)}

    qc = [f"diag_{k}corr_vol_eps{q}" for k in ("r", "") for q in (20, 80, 50)]
    q = _load(*WIN_QR, qc)
    if len(q):
        daily = q.groupby("date")[qc].mean().mean()
        for tag, qq, paper, rng in (("A1", 20, 0.89, [0.80, 0.95]), ("A2", 80, 0.54, [0.40, 0.68]), ("A2b", 50, 0.75, None)):
            res[f"{tag}_corr_vol_q{qq}"] = {"spearman": round(float(daily[f"diag_rcorr_vol_eps{qq}"]), 4),
                                           "pearson": round(float(daily[f"diag_corr_vol_eps{qq}"]), 4),
                                           "paper": paper, "range": rng, "days": int(q["date"].nunique())}

    cols = ["diag_n_H", "diag_h_H", "diag_n_L", "diag_h_L", "diag_n_disp", "diag_n_cons",
            *[f"dday_{k}_{g}" for k in ("m", "s2", "vnoise", "kappa") for g in ("H", "L")]]
    e = _load(*WIN_EVT, cols)
    if len(e):
        g = e.groupby("date")
        res["A3_n_high_median"] = {"value": float(g["diag_n_H"].median().median()), "paper": 34, "range": [25, 45], "days": int(g.ngroups)}
        res["A4_high_activation_pooled"] = {"value": round(float(e["diag_h_H"].sum() / e["diag_n_H"].sum()), 4), "paper": 0.387, "range": [0.30, 0.48]}
        res["A5_n_low_median"] = {"value": float(g["diag_n_L"].median().median()), "paper": 42, "range": [32, 52]}
        day = g[[c for c in cols if c.startswith("dday_")]].first()
        share = {}
        for k in ("H", "L"):
            s2, vn = day[f"dday_s2_{k}"], day[f"dday_vnoise_{k}"]
            share[k] = (np.maximum(s2 - vn, 0) / s2).replace([np.inf, -np.inf], np.nan)
        res["A6_true_hetero_share_high"] = {"value": round(float(share["H"].median()), 4), "paper": 0.4734, "range": [0.35, 0.60]}
        res["A7_true_hetero_share_low"] = {"value": round(float(share["L"].median()), 4), "paper": 0.6153, "range": [0.50, 0.75],
                                           "frac_days_low_gt_high": round(float((share["L"] > share["H"]).mean()), 4)}
        res["kappa_at_bounds"] = {k: round(float(((day[f"dday_kappa_{k}"] <= 5) | (day[f"dday_kappa_{k}"] >= 200)).mean()), 4) for k in ("H", "L")}

    a = _load("2017-01-01", "2099-12-31", ["diag_n_disp", "diag_n_cons"])
    if len(a):
        res["A8_n_disp"] = {"median": float(a["diag_n_disp"].median()), "mean": round(float(a["diag_n_disp"].mean()), 2),
                            "n_cons_median": float(a["diag_n_cons"].median()), "stock_days": int(len(a))}

    for k, v in res.items():
        print(k, v)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
