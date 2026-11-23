"""cn_eq_stock_l2_minute_der 加工核心: NAS al2_store 分钟线 → 逐股逐日 通联 H2L 分钟派生指标 (DER)。

公式来源: 内部 FAA 包 h2l_standalone/h2l_der_engine.py (DerEngine.compute_der_day, 2026-11-21 提供;
包内记录与其事实源 der_repro_all_v2 逐列 corr=1.00000)。本文件**逐行移植**, 数值口径不改, 只做两处拆分:
  · 不依赖股本 / 日成交量的 23 列直接算出;
  · TRVOL / TR_1H..TR_4H / BCVP 需要流通 A 股股本 (FS) 与当日总成交量 (DV, 含集合竞价), 这里只落分钟侧原料
    (vol_std / vol_h1..vol_h4 / vol_last6 / vol_sum), 由 matrix 层 (matrix/ugreen/tonglian_h2l_der.py) 结合
    米筐流通股本与日成交量合成, 与引擎公式代数等价:
        TRVOL   = std(vol / FS) × 1e8      = vol_std / FS × 1e8      (numpy std, ddof=0)
        TR_xH   = Σ vol[第 x 小时] / FS × 1e4 = vol_hx / FS × 1e4
        BCVP    = (Σ vol[-6:] + max(DV − V, 0)) / (DV if DV > 0 else V)
    TRSKEW = skew(vol / FS) 对正数 FS 与 skew(vol) 相同, 直接在这里算。

输入: 分钟线 ``al2_store/derived/minute_bar/minute_bar_<日>.parquet`` (thscode, k 0–239, px = 分钟成交均价, volume, amount;
15:00 收盘集合竞价不在网格内, 第一根含开盘集合竞价)。只保留恰好 240 根的标的 (同引擎)。
上游只读: SMB 挂载 /Volumes/market, DuckDB 按列读 (约 25 MB/日)。
研究项目: factor/panyue/tonglian_factors (SPEC §11)。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
DATASET = "cn_eq_stock_l2_minute_der"
LOCAL_DIR = PROJECT_ROOT / ".data" / "raw" / "derived" / DATASET
SMB_AL2 = Path("/Volumes/market/al2_store/derived")
NAS_AL2 = "/volume2/market/al2_store/derived"
FIRST_DAY = "20200102"

# 引擎 DER_COLS 里不依赖股本 / 日成交量的 23 列 (直接产出)
DER_DIRECT = (
    "INTRADAY_CORR", "RV_CORR", "RVOL", "VWCE", "RSJ_RATIO", "BCVP15MIN", "TRAJ_LIQ",
    "INTRADAY_MOMENTUM_1H", "INTRADAY_MOMENTUM_2H", "INTRADAY_MOMENTUM_3H", "INTRADAY_MOMENTUM_4H",
    "RET_INTRADAY", "IMPROVED_REVERSE", "TRSKEW", "AMP_VOLATILITY", "OCVP", "OBCVP_ORI", "FUZZY_VOV",
    "VWCR", "IVOL_MIN", "ISKEW_MIN", "INTRADAY_BETA", "REVERSE_VOLUME",
)
# 需要股本 / 日成交量合成的 6 列所用的分钟侧原料
AUX = ("vol_std", "vol_h1", "vol_h2", "vol_h3", "vol_h4", "vol_last6", "vol_sum")


def _z2(x):
    m = x.mean(axis=1, keepdims=True)
    s = x.std(axis=1, keepdims=True)
    return (x - m) / np.where(s > 0, s, np.nan)


def _skew(arr):
    m = np.nanmean(arr, axis=1, keepdims=True)
    s = np.nanstd(arr, axis=1, keepdims=True)
    with np.errstate(all="ignore"):
        return np.nanmean(((arr - m) / np.where(s > 0, s, np.nan)) ** 3, axis=1)


def load_minute(src: Path):
    """分钟线 → (px, vol, amt, codes); 同引擎 _load_minute: 按 (代码, k) 排序, 只留恰好 240 根的标的。"""
    con = duckdb.connect()
    con.execute("SET threads=4")
    mb = con.execute(f"SELECT thscode, k, px, volume, amount FROM read_parquet('{src}') ORDER BY thscode, k").df()
    con.close()
    cnt = mb.groupby("thscode")["k"].transform("count")
    mb = mb[cnt == 240].reset_index(drop=True)
    n_s = mb["thscode"].nunique()
    if n_s == 0:
        return None
    px = mb["px"].to_numpy(dtype=np.float64).reshape(n_s, 240)
    vol = mb["volume"].to_numpy(dtype=np.float64).reshape(n_s, 240)
    amt = mb["amount"].to_numpy(dtype=np.float64).reshape(n_s, 240)
    codes = mb["thscode"].to_numpy()[::240]
    return px, vol, amt, codes


def compute_day(px, vol, amt, codes) -> pd.DataFrame:
    """逐行移植 DerEngine.compute_der_day (股本 / 日成交量相关的 6 列改为落原料)。"""
    with np.errstate(all="ignore"):
        V = vol.sum(axis=1); A = amt.sum(axis=1)
        V2 = np.where(V > 0, V, 1); A2 = np.where(A > 0, A, 1)
        r = np.zeros_like(px); r[:, 1:] = px[:, 1:] / px[:, :-1] - 1
        dP = np.diff(px, axis=1)
        p_amt = amt / A2.reshape(-1, 1)
        H_amt = -(p_amt * np.log(np.where(p_amt > 0, p_amt, 1))).sum(axis=1)
        rv = (r ** 2).sum(axis=1); rvp = np.where(r > 0, r ** 2, 0).sum(axis=1)
        r1 = r[:, 1:]; v1 = vol[:, 1:]
        px_c = px[:, 239]
        to1 = v1 / V2[:, None]
        q75 = np.nanquantile(np.where(np.isfinite(px), px, np.nan), .75, axis=1)
        q25 = np.nanquantile(np.where(np.isfinite(px), px, np.nan), .25, axis=1)

        out = {"thscode": codes}
        out["INTRADAY_CORR"] = (_z2(px) * _z2(vol)).sum(axis=1) / 239
        out["RV_CORR"] = (_z2(r) * _z2(vol)).sum(axis=1) / 239
        out["RVOL"] = r.std(axis=1) * 1e8
        out["VWCE"] = H_amt
        out["RSJ_RATIO"] = (rvp - (rv - rvp)) / np.where(rv > 0, rv, 1)
        out["BCVP15MIN"] = vol[:, -19:].sum(axis=1) / V2
        out["TRAJ_LIQ"] = np.abs(dP).sum(axis=1) / A2
        out["INTRADAY_MOMENTUM_1H"] = px[:, 59] / px[:, 0] - 1
        out["INTRADAY_MOMENTUM_2H"] = px[:, 119] / px[:, 59] - 1
        out["INTRADAY_MOMENTUM_3H"] = px[:, 179] / px[:, 119] - 1
        out["INTRADAY_MOMENTUM_4H"] = px_c / px[:, 179] - 1
        out["RET_INTRADAY"] = px_c / px[:, 0] - 1
        out["IMPROVED_REVERSE"] = px_c / px[:, 30] - 1
        out["TRSKEW"] = _skew(vol)                      # = skew(vol / FS), 正数缩放不变
        out["AMP_VOLATILITY"] = np.nanstd(np.abs(r1), axis=1) * 1e4
        out["OCVP"] = vol[:, 0] / V2
        out["OBCVP_ORI"] = (vol[:, :3].sum(axis=1) + vol[:, -6:].sum(axis=1)) / V2 * 1e4
        out["FUZZY_VOV"] = np.nanstd(r1, axis=1)
        out["VWCR"] = ((amt * (px > q75.reshape(-1, 1))).sum(axis=1)
                       - (amt * (px < q25.reshape(-1, 1))).sum(axis=1)) / A2
        out["IVOL_MIN"] = np.sqrt((r1 ** 2).sum(axis=1)) * 1e4
        out["ISKEW_MIN"] = _skew(r1)
        mkt = np.nanmean(r1, axis=0)                    # 市场 = 当日全部 240 根标的的逐分钟等权均值 (同引擎)
        r1c = r1 - np.nanmean(r1, axis=1, keepdims=True)
        mkc = mkt - np.nanmean(mkt)
        denom = np.sqrt(np.nansum(r1c ** 2, axis=1)) * np.sqrt(np.nansum(mkc ** 2))
        beta = np.nansum(r1c * mkc[None, :], axis=1) / denom
        out["INTRADAY_BETA"] = np.where(denom > 0, beta, np.nan)
        out["REVERSE_VOLUME"] = (r1 * to1).sum(axis=1) * 1e4
        # 股本 / 日成交量相关列的分钟侧原料
        out["vol_std"] = vol.std(axis=1)
        out["vol_h1"] = vol[:, 0:60].sum(axis=1)
        out["vol_h2"] = vol[:, 60:120].sum(axis=1)
        out["vol_h3"] = vol[:, 120:180].sum(axis=1)
        out["vol_h4"] = vol[:, 180:240].sum(axis=1)
        out["vol_last6"] = vol[:, -6:].sum(axis=1)
        out["vol_sum"] = V
    return pd.DataFrame(out)


def al2_days(first: str = FIRST_DAY, last: str = "99991231") -> list[str]:
    from data.pipeline.sources.ugreen.l2_minute_flow.build import ssh
    r = ssh(f"ls {NAS_AL2}/minute_bar", capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"NAS 列目录失败: {r.stderr[-200:]}")
    days = {x[len("minute_bar_"):-8] for x in r.stdout.split() if x.startswith("minute_bar_") and x.endswith(".parquet")}
    return sorted(d for d in days if first <= d <= last)


def local_days() -> list[str]:
    return sorted(p.stem for p in LOCAL_DIR.glob("*.parquet"))


def build_day(date: str) -> dict:
    """加工一个交易日 → LOCAL_DIR/<date>.parquet + <date>.qc.json (原子写)。"""
    if not SMB_AL2.exists():
        raise RuntimeError("NAS SMB 未挂载 (/Volumes/market), 先走 /auto-data:ugreen 复链")
    src = SMB_AL2 / "minute_bar" / f"minute_bar_{date}.parquet"
    t0 = time.time()
    loaded = load_minute(src)
    if loaded is None:
        raise RuntimeError(f"{date} 无 240 根完整标的")
    t1 = time.time()
    df = compute_day(*loaded)
    num = df.columns.drop("thscode")
    df[num] = df[num].astype("float64").replace([np.inf, -np.inf], np.nan)
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    out = LOCAL_DIR / f"{date}.parquet"
    tmp = out.with_name(out.name + ".tmp")
    df.to_parquet(tmp, index=False, compression="zstd")
    tmp.replace(out)
    mk = df["thscode"].str[-2:]
    qc = {"date": date, "dataset": DATASET, "upstream": f"{NAS_AL2}/minute_bar/minute_bar_{date}.parquet",
          "markets": {m: {"n_symbols": int((mk == m).sum()), "vol_sum": float(df.loc[mk == m, "vol_sum"].sum())} for m in sorted(mk.unique())},
          "run": {"read_sec": round(t1 - t0, 1), "calc_sec": round(time.time() - t1, 1), "n_rows": len(df)}}
    q = out.with_suffix(".qc.json")
    qt = q.with_name(q.name + ".tmp")
    qt.write_text(json.dumps(qc, ensure_ascii=False, indent=1), encoding="utf-8")
    qt.replace(q)
    return {"date": date, **qc["run"]}
