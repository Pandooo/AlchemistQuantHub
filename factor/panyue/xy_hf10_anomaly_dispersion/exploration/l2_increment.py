"""SPEC §10.4 增量检验: L2 因子相对原文同族因子有没有新信息 (预登记判据, 不按结果调整)。

(a) 与同族因子的逐日截面秩相关;
(b) 逐日把 L2 因子的截面秩对同族因子的截面秩做最小二乘 (含截距), 取残差, 算残差 IC。
IC 口径与平台一致: T 日因子值 vs T+1 收盘 → T+2 收盘的复权收益, 逐日秩相关后取均值。
平台 IC 另带 ST / 停牌 / 不在市剔除, 本脚本不做, 所以先用同一套代码算原始因子 IC 与平台数字对账 (列「本脚本原始IC」)。

判为「有效增量」(三条同时满足):
  ① 平台 |IC| ≥ 0.01; ② 2022-2025 四个完整年至少 3 年 IC 与全期同号; ③ 残差 IC 与全期 IC 同号且 |残差 IC| ≥ 0.005。

用法:
  .venv/bin/python3 factor/panyue/xy_hf10_anomaly_dispersion/exploration/l2_increment.py --l2-round r3 --family-round r2
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

ROOT = Path(__file__).resolve().parents[1]
START, END = "2021-08-05", "2026-10-22"
YEARS = (2022, 2023, 2024, 2025)

HV = ("BAYES_HIGHVOL_ONSET",)
SR = ("SR_DISPERSION_STDNUMTRADES", "SR_DISPERSION_MEAN_VWAP", "SR_DISPERSION_VOLUME_ABSRET_CORR")
VR = ("VR_QUANTILE_RESID_CORR",)
FAMILY = {
    "L2_TAKERBUY_ONSET": HV, "L2_TAKERSELL_ONSET": HV, "L2_NEWORDER_ONSET": HV, "L2_CANCEL_ONSET": HV,
    "L2_HIGHVOL_BUY_MINUS_SELL_ONSET": HV,
    "L2_DISP_TAKER_IMBALANCE": SR, "L2_DISP_CANCEL_RATIO": SR, "L2_DISP_FASTCANCEL_SHARE": SR,
    "L2_CANCEL_QUANTILE_RESID_CORR": VR, "L2_NEWORDER_QUANTILE_RESID_CORR": VR,
}


def _score(round_name: str, code: str) -> pd.DataFrame:
    s = pd.read_parquet(ROOT / "rounds" / round_name / "factors" / f"XYHF10_{code}" / "score.parquet")
    s.index = pd.DatetimeIndex(pd.to_datetime(s.index), name="date")
    return s.loc[START:END]


def _forward_returns() -> pd.DataFrame:
    ma = MatrixAdapter()
    close = ma.load_panel("ricequant_cn_eq_stock_quote_1d_close", start=START, end="2026-11-17")
    adj = ma.load_panel("ricequant_cn_eq_stock_quote_1d_adj_factor", start=START, end="2026-11-17")
    px = close * adj.reindex(index=close.index, columns=close.columns)
    return (px.shift(-2) / px.shift(-1) - 1.0).loc[START:END]


def _rank(a: np.ndarray) -> np.ndarray:
    return pd.Series(a).rank(pct=True).to_numpy()


def _spearman(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 10:
        return np.nan
    return float(np.corrcoef(_rank(x), _rank(y))[0, 1])


def _platform(round_name: str, code: str) -> tuple[float, dict[int, float]]:
    d = ROOT / "rounds" / round_name / "factors" / f"XYHF10_{code}"
    ic = float(pd.read_parquet(d / "summary.parquet").iloc[0]["ic"])
    y = pd.read_parquet(d / "summary_by_year.parquet").set_index("year")["ic"]
    return ic, {int(k): float(v) for k, v in y.items()}


def run(l2_round: str, family_round: str) -> pd.DataFrame:
    fwd = _forward_returns()
    fam_cache: dict[str, pd.DataFrame] = {}
    rows = []
    for code, fam in FAMILY.items():
        y = _score(l2_round, code)
        xs = [fam_cache.setdefault(f, _score(family_round, f)) for f in fam]
        cols = y.columns.intersection(fwd.columns)
        ic_raw, ic_sub, ic_res, corr = {}, {}, {}, {f: [] for f in fam}
        for dt in y.index.intersection(fwd.index):
            yv = y.loc[dt, cols].to_numpy(float)
            rv = fwd.loc[dt, cols].to_numpy(float)
            ok = np.isfinite(yv) & np.isfinite(rv)
            ic_raw[dt] = _spearman(yv[ok], rv[ok])
            X = np.column_stack([x.reindex(index=[dt], columns=cols).to_numpy(float)[0] for x in xs])
            ok2 = ok & np.isfinite(X).all(1)
            if ok2.sum() < 100:
                continue
            ry = _rank(yv[ok2])
            RX = np.column_stack([_rank(X[ok2, j]) for j in range(X.shape[1])])
            for j, f in enumerate(fam):
                corr[f].append(float(np.corrcoef(ry, RX[:, j])[0, 1]))
            A = np.column_stack([np.ones(len(ry)), RX])
            beta, *_ = np.linalg.lstsq(A, ry, rcond=None)
            resid = ry - A @ beta
            ic_sub[dt] = _spearman(ry, rv[ok2])
            ic_res[dt] = _spearman(resid, rv[ok2])
        ic_raw, ic_sub, ic_res = (pd.Series(v, dtype=float) for v in (ic_raw, ic_sub, ic_res))
        p_ic, p_year = _platform(l2_round, code)
        sign = np.sign(p_ic)
        yrs_same = sum(1 for yr in YEARS if np.sign(p_year.get(yr, np.nan)) == sign)
        res_mean = float(ic_res.mean())
        res_year = ic_res.groupby(ic_res.index.year).mean()
        c1, c2, c3 = abs(p_ic) >= 0.01, yrs_same >= 3, (np.sign(res_mean) == sign and abs(res_mean) >= 0.005)
        rows.append({
            "因子": code, "同族因子": "+".join(fam),
            "平台IC": p_ic, "本脚本原始IC": float(ic_raw.mean()), "残差样本原始IC": float(ic_sub.mean()),
            "残差IC": res_mean, "残差IC逐年": " ".join(f"{int(k)}:{v:+.4f}" for k, v in res_year.items()),
            "2022-25同号年数": yrs_same,
            "与同族秩相关": " ".join(f"{f}:{np.mean(v):.2f}" for f, v in corr.items()),
            "①|IC|≥0.01": c1, "②≥3年同号": c2, "③残差同号且≥0.005": c3, "有效增量": bool(c1 and c2 and c3),
        })
        print(f"{code}: 平台IC {p_ic:+.4f} 本脚本 {ic_raw.mean():+.4f} 残差 {res_mean:+.4f} → {'有效' if rows[-1]['有效增量'] else '否'}", flush=True)
    df = pd.DataFrame(rows)
    out = ROOT / "rounds" / l2_round / "l2_increment.csv"
    df.to_csv(out, index=False, encoding="utf-8")
    print(f"→ {out}")
    return df


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--l2-round", required=True)
    ap.add_argument("--family-round", default="r2")
    a = ap.parse_args()
    run(a.l2_round, a.family_round)
