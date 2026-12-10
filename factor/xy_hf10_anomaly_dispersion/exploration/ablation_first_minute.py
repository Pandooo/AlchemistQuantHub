"""对齐消融① — 首分钟收益口径 (SPEC §4.4①) 对早盘 CSAD 回归两因子的影响。

三种口径 (SPEC §4.4① 预登记):
  A: r_1 = C_1 / O_1 − 1         (r1 现行口径; 用来与日级缓存逐值核对, 证明重算链路无误)
  B: r_1 = C_1 / 昨收 − 1        (含隔夜跳空; 昨收 = ricequant_cn_eq_stock_quote_1d_prev_close, 交易所除权调整后的前收)
  C: 首分钟不入早盘回归           (早盘 29 根)

只重算早盘 30 根 (09:31-10:00)。午后 β2 与首分钟无关, 由日级缓存的 (β2_aft − β2_mor_A)
加上本脚本重算的 β2_mor_A 还原。股票集合 = 日级缓存当日的股票, 市场收益 r_m 的构成与 r1 完全相同。

用法 (项目根目录):
  .venv/bin/python3 factor/panyue/xy_hf10_anomaly_dispersion/exploration/ablation_first_minute.py extract --years 2017 2018 ...
  .venv/bin/python3 .../ablation_first_minute.py compute
  .venv/bin/python3 .../ablation_first_minute.py scores --out factor/panyue/xy_hf10_anomaly_dispersion/rounds/r1/align_ablation
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
RAW_1M = ROOT / ".data/raw/ricequant/cn_cs_quote_1m"
STAGE = ROOT / ".data/cache/panyue_matrix_xyhf10_minute_anomaly/v2"
WORK = ROOT / ".data/tmp/xyhf10_ablation"
N_MOR = 30
CSAD_R2_SCALE = 100.0
SMOOTH_DAYS, SMOOTH_MIN = 10, 5
VARIANTS = ("A", "B", "C")
CODES = {"lr_score_mor": "XYHF10_LR_SCORE_MOR", "lr_beta2_aft_minus_mor": "XYHF10_LR_BETA2_AFT_MINUS_MOR"}


def extract(years: list[int]) -> None:
    import duckdb

    WORK.mkdir(parents=True, exist_ok=True)
    for y in years:
        out = WORK / f"mor_{y}.parquet"
        if out.exists():
            print(f"{y}: 已有 {out.name}, 跳过", flush=True)
            continue
        t0 = time.time()
        spill = WORK / f"_spill_{y}"
        spill.mkdir(exist_ok=True)
        con = duckdb.connect()
        con.execute(f"SET memory_limit='{os.environ.get('XYHF10_DUCKDB_MEM', '2GB')}'; SET threads=4; SET temp_directory='{spill}'")
        tmp = out.with_suffix(".parquet.tmp")
        con.execute(
            f"COPY (SELECT secu_code, datetime, open, close FROM read_parquet('{RAW_1M / f'{y}.parquet'}') "
            f"WHERE datetime >= TIMESTAMP '2017-01-01' "
            f"AND CAST(datetime AS TIME) BETWEEN TIME '09:31:00' AND TIME '10:00:00' "
            f"ORDER BY datetime, secu_code) TO '{tmp}' (FORMAT PARQUET, ROW_GROUP_SIZE 500000, COMPRESSION ZSTD)")
        con.close()
        os.replace(tmp, out)
        for p in spill.glob("*"):
            p.unlink()
        spill.rmdir()
        print(f"{y}: 早盘抽取完成 {time.time() - t0:.0f}s, {out.stat().st_size / 1e6:.0f} MB", flush=True)


def _fit(r: np.ndarray, r_m: np.ndarray):
    """CSAD_{i,t} = β0 + β1|r_m| + β2·100·r_m² 逐股 OLS; r: (S, n), r_m: (n,) → (R², β2)。"""
    am = np.abs(r_m)
    X = np.column_stack([np.ones(am.size), am, CSAD_R2_SCALE * am * am])
    Y = np.abs(r - r_m[None, :])
    ok = np.isfinite(Y).all(1)
    r2 = np.full(r.shape[0], np.nan)
    b2 = np.full(r.shape[0], np.nan)
    if ok.any():
        coef, *_ = np.linalg.lstsq(X, Y[ok].T, rcond=None)
        fit = (X @ coef).T
        ssr = ((Y[ok] - fit) ** 2).sum(1)
        sst = ((Y[ok] - Y[ok].mean(1, keepdims=True)) ** 2).sum(1)
        with np.errstate(divide="ignore", invalid="ignore"):
            r2[ok] = np.where(sst > 0, 1 - ssr / sst, np.nan)
        b2[ok] = coef[2]
    return r2, b2


def _to_std(c: pd.Index) -> pd.Index:
    return c.str.replace(".XSHE", ".SZ", regex=False).str.replace(".XSHG", ".SH", regex=False)


def compute() -> None:
    from quant_core.matrix import MatrixAdapter

    pc = MatrixAdapter().load_panel("ricequant_cn_eq_stock_quote_1d_prev_close", start="2016-12-01")
    pc.columns = _to_std(pd.Index(pc.columns))
    pc.index = pd.to_datetime(pc.index).normalize()
    days = sorted(pd.Timestamp(p.stem) for p in STAGE.glob("*.parquet"))
    rows, check = [], []
    t0 = time.time()
    for y in sorted({d.year for d in days}):
        mor = pd.read_parquet(WORK / f"mor_{y}.parquet")
        mor["datetime"] = pd.to_datetime(mor["datetime"]).astype("datetime64[ns]")
        mor["day"] = mor["datetime"].dt.normalize()
        g = dict(tuple(mor.groupby("day", sort=True)))
        del mor
        for d in [d for d in days if d.year == y]:
            st = pd.read_parquet(STAGE / f"{d:%Y-%m-%d}.parquet", columns=["secu_code", "lr_score_mor", "lr_beta2_aft_minus_mor"])
            m = g.get(d)
            if m is None:
                raise RuntimeError(f"{d:%Y-%m-%d}: 早盘抽取缺这一天")
            m = m[m["secu_code"].isin(st["secu_code"])].sort_values(["secu_code", "datetime"], kind="stable")
            cnt = m.groupby("secu_code").size().reindex(st["secu_code"])
            if not (cnt == N_MOR).all():
                raise RuntimeError(f"{d:%Y-%m-%d}: {int((cnt != N_MOR).sum())} 只股票早盘不足 30 根")
            m = m.set_index("secu_code").loc[st["secu_code"]]
            S = len(st)
            O = m["open"].to_numpy(float).reshape(S, N_MOR)
            C = m["close"].to_numpy(float).reshape(S, N_MOR)
            prev = pc.loc[d].reindex(st["secu_code"]).to_numpy(float) if d in pc.index else np.full(S, np.nan)
            r = np.empty_like(C)
            r[:, 0] = C[:, 0] / O[:, 0] - 1.0
            r[:, 1:] = C[:, 1:] / C[:, :-1] - 1.0
            res = {}
            # A
            res["A"] = _fit(r, r.mean(0))
            # B: 首分钟含隔夜跳空; 昨收缺失的股票不参与 r_m 首分钟均值, 自身结果缺失
            rb = r.copy()
            with np.errstate(divide="ignore", invalid="ignore"):
                rb[:, 0] = np.where(prev > 0, C[:, 0] / prev - 1.0, np.nan)
            rm_b = r.mean(0)
            rm_b[0] = np.nanmean(rb[:, 0])
            res["B"] = _fit(rb, rm_b)
            # C: 首分钟不入早盘回归
            res["C"] = _fit(r[:, 1:], r.mean(0)[1:])
            b2_aft = st["lr_beta2_aft_minus_mor"].to_numpy(float) + res["A"][1]
            out = pd.DataFrame({"secu_code": st["secu_code"].to_numpy(), "date": d})
            for v in VARIANTS:
                out[f"lr_score_mor_{v}"] = res[v][0]
                out[f"lr_beta2_aft_minus_mor_{v}"] = b2_aft - res[v][1]
            out["gap_abs"] = np.abs(C[:, 0] / prev - 1.0 - r[:, 0]) if np.isfinite(prev).any() else np.nan
            rows.append(out)
            a = st["lr_score_mor"].to_numpy(float)
            check.append({"date": f"{d:%Y-%m-%d}", "S": S,
                          "max_abs_diff_r2_A": float(np.nanmax(np.abs(res["A"][0] - a))) if np.isfinite(a).any() else np.nan,
                          "prev_close_missing": int((~np.isfinite(prev)).sum())})
        print(f"{y}: 完成 {sum(1 for d in days if d.year == y)} 天, 累计 {time.time() - t0:.0f}s", flush=True)
    daily = pd.concat(rows, ignore_index=True)
    daily.to_parquet(WORK / "daily.parquet", index=False)
    ck = pd.DataFrame(check)
    ck.to_csv(WORK / "check_A_vs_stage.csv", index=False)
    print("A 口径与日级缓存最大绝对差:", ck["max_abs_diff_r2_A"].max(), "| 昨收缺失股票-日:", int(ck["prev_close_missing"].sum()))


def scores(out_dir: Path) -> None:
    daily = pd.read_parquet(WORK / "daily.parquet")
    ref_dir = ROOT / "factor/panyue/xy_hf10_anomaly_dispersion/rounds/r1/factors"
    summary = {}
    for field, code in CODES.items():
        ref = pd.read_parquet(ref_dir / code / "score.parquet")
        cols = ref.columns
        std_cols = _to_std(pd.Index(cols))
        for v in VARIANTS:
            w = daily.pivot(index="date", columns="secu_code", values=f"{field}_{v}").sort_index()
            sm = w.rolling(SMOOTH_DAYS, min_periods=SMOOTH_MIN).mean()
            sm.index = sm.index.strftime("%Y-%m-%d")
            sc = sm.reindex(index=ref.index, columns=std_cols)
            sc.columns = cols
            sc.index.name, sc.columns.name = ref.index.name, ref.columns.name
            fd = out_dir / "factors" / f"{code}__FM_{v}"
            fd.mkdir(parents=True, exist_ok=True)
            sc.to_parquet(fd / "score.parquet")
            if v == "A":
                diff = (sc - ref).abs().max().max()
                both = sc.notna() & ref.notna()
                summary[f"{code}_A_vs_r1_maxabs"] = float(diff)
                summary[f"{code}_A_vs_r1_nan_mismatch"] = int((sc.notna() ^ ref.notna()).sum().sum())
                summary[f"{code}_A_vs_r1_pairs"] = int(both.sum().sum())
    (out_dir / "score_check.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--years", type=int, nargs="+", required=True)
    sub.add_parser("compute")
    s = sub.add_parser("scores")
    s.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.cmd == "extract":
        extract(a.years)
    elif a.cmd == "compute":
        compute()
    else:
        scores(Path(a.out))


if __name__ == "__main__":
    main()
