"""_build_r6_panel.py — r6 全因子池 panel 构建 (exnav/rawnav series + swing).

与 r1 _build_fsr_panel.py 区别:
- 不建 cross-section panel (strategy 直接从 .data/factor/result/ 读 score)
- 因子池: 全部标准因子 (~597) 而非 43 AI 因子
- series 构建: 直接 pd.read_parquet 读 score, 提取月末截面
- 只建 exnav/rawnav (TRI 机制不需要 cumic/icma, 省 ~50% 计算时间)

产物 (rounds/r6/):
  factor_list.json                             因子清单
  results/panel/series/{exnav,rawnav}.parquet  日频因子 NAV 序列 (date × factor)
  results/panel/swing/{kind}_score.parquet     月末 swing 打分 (PIT)
  results/panel/swing/{kind}_state.parquet     月末 RGM 相位状态
  results/panel/swing/{kind}_pivots.parquet    摆动点明细 (审计)

Usage: .venv/bin/python3 exploration/_build_r6_panel.py [sections]
  sections: list / series / swing / all (default all)
"""

from __future__ import annotations

import json
import sys
import time
from bisect import bisect_right
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))

RESULT_DIR = PROJECT_ROOT / ".data" / "factor" / "result"
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"
STRATEGY_DIR = Path(__file__).resolve().parents[1]
ROUND_DIR = STRATEGY_DIR / "rounds" / "r6"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _swing_lib import detect_pivots, pivots_to_frame, swing_score_at  # noqa: E402

MIN_START = pd.Timestamp("2017-01-01")
MAX_END = pd.Timestamp("2026-12-31")
TOP_I = 30
RWPD_W = 20
MIN_SWING_HISTORY = 4
EV_AMP_QUANTILE = 0.75
MIN_AVAIL = 12

SERIES_KINDS = {"exnav": True, "rawnav": True}


def _col_to_obid(c: str) -> str:
    return c.replace(".SZ", ".XSHE").replace(".SH", ".XSHG")


def _load_wide(path: Path) -> pd.DataFrame:
    df = pd.read_parquet(path)
    if isinstance(df.index, pd.MultiIndex):
        df = df.droplevel(0)
    df.index = pd.DatetimeIndex(df.index)
    return df


def _period_ends(cal: pd.DatetimeIndex, freq: str) -> pd.DatetimeIndex:
    pe = cal.to_series().groupby(cal.to_period(freq)).max()
    ends = pd.DatetimeIndex(pe.values)
    return ends[(ends >= MIN_START) & (ends <= MAX_END)]


# ════════════════════════════════════════════════════════════════════
#  Section 1 — 扫描全因子池
# ════════════════════════════════════════════════════════════════════

def scan_factors(month_ends: pd.DatetimeIndex) -> list[str]:
    out_dir = ROUND_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    keys, skipped = [], []
    for cat_dir in sorted(RESULT_DIR.iterdir()):
        if not cat_dir.is_dir():
            continue
        cat = cat_dir.name
        for fac_dir in sorted(cat_dir.iterdir()):
            if not fac_dir.is_dir():
                continue
            sp = fac_dir / "score.parquet"
            if not sp.exists():
                continue
            fkey = f"{cat}/{fac_dir.name}"
            try:
                df = _load_wide(sp)
            except Exception as e:
                skipped.append(f"{fkey} (read error: {e})")
                continue
            avail = df.index.intersection(month_ends)
            if len(avail) < MIN_AVAIL:
                skipped.append(f"{fkey} (avail={len(avail)}<{MIN_AVAIL})")
                continue
            keys.append(fkey)
    meta = {"factors": keys, "skipped": skipped, "pool": "all",
            "n_factors": len(keys)}
    json.dump(meta, open(out_dir / "factor_list.json", "w"),
              ensure_ascii=False, indent=1)
    print(f"[list] {len(keys)} factors kept, {len(skipped)} skipped")
    return keys


# ════════════════════════════════════════════════════════════════════
#  Section 2 — 日频 NAV 序列 (EXNAV / RAWNAV)
# ════════════════════════════════════════════════════════════════════

def _long_leg_returns(close: pd.DataFrame, member: pd.DataFrame,
                      month_ends: pd.DatetimeIndex,
                      factor_keys: list[str]) -> pd.DataFrame:
    ret = close.pct_change(fill_method=None)
    mem = member.reindex(close.index, method="ffill")
    out = {}
    t0 = time.time()
    for i, fkey in enumerate(factor_keys):
        cat, name = fkey.split("/", 1)
        sp = RESULT_DIR / cat / name / "score.parquet"
        fp = _load_wide(sp)
        fp.columns = [_col_to_obid(c) for c in fp.columns]
        me = fp.index.intersection(month_ends)
        leg_ret = pd.Series(np.nan, index=close.index)
        for j, tm in enumerate(me):
            if tm not in mem.index:
                continue
            row_mem = mem.loc[tm]
            uni = row_mem[row_mem == 1.0].index
            row = fp.loc[tm].reindex(uni).dropna()
            if len(row) < TOP_I:
                continue
            names = row.nlargest(TOP_I).index
            t_next = me[j + 1] if j + 1 < len(me) else close.index[-1]
            window = close.index[(close.index > tm) & (close.index <= t_next)]
            if len(window) == 0:
                continue
            leg_ret.loc[window] = ret.loc[window, names].mean(axis=1)
        out[fkey] = leg_ret
        if (i + 1) % 50 == 0 or i == len(factor_keys) - 1:
            elapsed = time.time() - t0
            print(f"  [series] {i+1}/{len(factor_keys)} factors "
                  f"({elapsed:.0f}s, {elapsed/(i+1):.1f}s/factor)")
    return pd.DataFrame(out)


def build_series(cal: pd.DatetimeIndex, close: pd.DataFrame,
                 factor_keys: list[str]) -> None:
    out_dir = ROUND_DIR / "results" / "panel" / "series"
    out_dir.mkdir(parents=True, exist_ok=True)
    month_ends = _period_ends(cal, "M")

    from quant_core.matrix import MatrixAdapter
    _adapter = MatrixAdapter()
    member = _adapter.load_panel(
        "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member")
    member.columns = [_col_to_obid(c) for c in member.columns]

    t0 = time.time()
    leg = _long_leg_returns(close, member, month_ends, factor_keys)
    rawnav = (1.0 + leg.fillna(0.0)).cumprod().where(leg.notna().cummax())
    rawnav.astype(np.float32).to_parquet(out_dir / "rawnav.parquet")

    idx = _adapter.load_panel(
        "ricequant_cn_eq_index_quote_1d_close", universe=["000300.SH"])
    if isinstance(idx.index, pd.MultiIndex):
        idx = idx.droplevel(0)
    bmk_col = "000300.XSHG" if "000300.XSHG" in idx.columns else "000300.SH"
    bmk = idx[bmk_col].reindex(close.index).ffill()
    bmk_nav = bmk / bmk.iloc[0]
    exnav = rawnav.div(bmk_nav, axis=0)
    exnav.astype(np.float32).to_parquet(out_dir / "exnav.parquet")
    print(f"[series] rawnav/exnav done ({time.time()-t0:.0f}s, "
          f"{len(factor_keys)} factors)")


# ════════════════════════════════════════════════════════════════════
#  Section 3 — RWPD 摆动检测 + 月末 swing 打分 (PIT)
# ════════════════════════════════════════════════════════════════════

def build_swing(cal: pd.DatetimeIndex, w: int = RWPD_W) -> None:
    series_dir = ROUND_DIR / "results" / "panel" / "series"
    out_dir = ROUND_DIR / "results" / "panel" / "swing"
    out_dir.mkdir(parents=True, exist_ok=True)
    month_ends = _period_ends(cal, "M")
    score_ends = month_ends[month_ends >= pd.Timestamp("2019-06-01")]

    for kind, log_scale in SERIES_KINDS.items():
        panel = pd.read_parquet(series_dir / f"{kind}.parquet")
        scores = pd.DataFrame(np.nan, index=score_ends, columns=panel.columns)
        evs = pd.DataFrame(False, index=score_ends, columns=panel.columns)
        states = pd.DataFrame(np.nan, index=score_ends, columns=panel.columns)
        pivot_frames = []
        t0 = time.time()
        for idx, fkey in enumerate(panel.columns):
            s = panel[fkey].dropna()
            if len(s) <= w:
                continue
            pv = detect_pivots(s, w)
            if not pv:
                continue
            pf = pivots_to_frame(pv)
            pf.insert(0, "factor", fkey)
            pivot_frames.append(pf)
            conf_times = [p.confirmed_at for p in pv]
            for T in score_ends:
                if T < s.index[0]:
                    continue
                sc, ev = swing_score_at(
                    s, pv, T, log_scale=log_scale,
                    min_swing_history=MIN_SWING_HISTORY,
                    ev_amp_quantile=EV_AMP_QUANTILE)
                scores.loc[T, fkey] = sc
                evs.loc[T, fkey] = ev
                k = bisect_right(conf_times, T)
                if k > 0:
                    states.loc[T, fkey] = 1.0 if pv[k - 1].kind == "H" else -1.0
            if (idx + 1) % 100 == 0 or idx == len(panel.columns) - 1:
                print(f"  [swing:{kind}] {idx+1}/{len(panel.columns)} "
                      f"({time.time()-t0:.0f}s)")
        scores.astype(np.float32).to_parquet(out_dir / f"{kind}_score.parquet")
        evs.to_parquet(out_dir / f"{kind}_ev.parquet")
        states.astype(np.float32).to_parquet(out_dir / f"{kind}_state.parquet")
        if pivot_frames:
            pd.concat(pivot_frames, ignore_index=True).to_parquet(
                out_dir / f"{kind}_pivots.parquet")
        n_pv = sum(len(f) for f in pivot_frames)
        cov = scores.notna().mean(axis=1)
        print(f"[swing:{kind} W={w}] {n_pv} pivots; coverage "
              f"2020-01: {cov.loc[cov.index >= '2020-01-01'].iloc[0]:.0%} → "
              f"end: {cov.iloc[-1]:.0%}")


# ════════════════════════════════════════════════════════════════════

def main() -> None:
    sections = set(sys.argv[1:]) or {"all"}
    from quant_core.matrix import MatrixAdapter
    _adapter = MatrixAdapter()
    close = _adapter.load_panel("ricequant_cn_eq_stock_quote_1d_close_adj")
    close.columns = [_col_to_obid(c) for c in close.columns]
    close = close.loc[close.index >= MIN_START - pd.Timedelta(days=40)]
    cal = close.index
    month_ends = _period_ends(cal, "M")

    if sections & {"list", "all"}:
        scan_factors(month_ends)
    factor_keys = json.load(open(ROUND_DIR / "factor_list.json"))["factors"]
    if sections & {"series", "all"}:
        build_series(cal, close, factor_keys)
    if sections & {"swing", "all"}:
        build_swing(cal)
    print("done.")


if __name__ == "__main__":
    main()
