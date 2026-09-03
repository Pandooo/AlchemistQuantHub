"""_build_fsr_panel.py — FSR r1 预计算面板 (SPEC.7.5 前置预计算).

产物 (rounds/r1/results/):
  panel/factors/*.parquet          月末截面因子 panel (43 slot, 复刻 r9 ETL 口径)
  panel/factor_list.json
  panel_weekly/factors/*.parquet   周末截面 (W10 微调共识用)
  panel/series/{exnav,rawnav,cumic,icma}.parquet   日频因子"价格"序列 (date × slot)
  panel/swing/{series}_score.parquet               月末 × slot swing_score (PIT)
  panel/swing/{series}_ev.parquet                  月末 × slot EV 极端下跌门 (PIT)
  panel/swing/{series}_pivots.parquet              摆动点明细 (审计, 含 confirmed_at)

口径 (SPEC.4.1):
  EXNAV/RAWNAV — 因子 hs300 内月末 top30 等权多头组合日频 NAV (÷ 000300 基准 / 原始);
                 名单月末刷新 (nav_rebuild), 多头 = 池内 top N (用户口径)
  CUMIC/ICMA   — 全市场日度 rank IC (score(t-1) × ret(t)) 累计和 / 60 日滚动均值;
                 IC = 全 universe, 池内 IC 破坏合法性 (用户口径)
PIT: swing 打分逐月末 T 只用 confirmed_at <= T 摆动点 + expanding 摆幅统计 (SPEC.10 #1/#3).

Usage: .venv/bin/python3 exploration/_build_fsr_panel.py [sections]
  sections: cross / series / swing / all (default all)
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

RESULT_DIR = PROJECT_ROOT / ".data" / "factor" / "result"
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"
ROUND_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r1"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _swing_lib import detect_pivots, pivots_to_frame, swing_score_at  # noqa: E402

# 序列 warm-up 2017 起 (SPEC.7.5); 摆动打分月末从 2019-06 起 (2020-01 回测首信号留 buffer)
MIN_START = pd.Timestamp("2017-01-01")
MAX_END = pd.Timestamp("2026-12-31")

TOP_I = 30          # 因子内多头组合股数 (SPEC.3.1 top_i)
IC_MIN_VALID = 50   # 日度 IC 截面最少有效股数
IC_FFILL_LIMIT = 5  # score 允许 ffill 的最大交易日滞后 (SPEC.4.1 S3)
ICMA_WINDOW = 60    # SPEC.3.2 ic_ma_window
RWPD_W = 20         # SPEC.3.2 W
MIN_SWING_HISTORY = 4
EV_AMP_QUANTILE = 0.75

# ── 43 slot 白名单 + 12 替换 (对齐 factor_momentum_tracking SPEC §5.1a / r9 panel) ──
_INTERNAL_AI = [
    "internal_ai_agru_dailyquote_public", "internal_ai_attn_public",
    "internal_ai_deep_gru", "internal_ai_deep_gru_10d", "internal_ai_deep_gru_20d",
    "internal_ai_deep_gru_only_day", "internal_ai_dl_1_public",
    "internal_ai_factorgcl_public", "internal_ai_factorvae_new_public",
    "internal_ai_factorvae_public", "internal_ai_fimage_public",
    "internal_ai_ftrans9_public", "internal_ai_gru_beta", "internal_ai_gru_beta_20d",
    "internal_ai_gru_growth", "internal_ai_gru_highdiv_20d", "internal_ai_gru_pb",
    "internal_ai_gru_roe", "internal_ai_gru_roe_20d", "internal_ai_hist_public",
    "internal_ai_mamba_10", "internal_ai_mdd_gru", "internal_ai_rnncombbeta",
    "internal_ai_rnncombhs300sz50_public", "internal_ai_rnncombzz500zz1000_public",
    "internal_ai_rnnfund_beta_public", "internal_ai_rnnfund_momentum",
    "internal_ai_rnnfund_public", "internal_ai_rnnfund_t20_public",
    "internal_ai_rnnfundbeta_public", "internal_ai_scores_citic1_hy_public",
    "internal_ai_scores_v0_hy_public", "internal_ai_scores_v0_public",
    "internal_ai_scores_v1_public", "internal_ai_scores_v2_hy_public",
    "internal_ai_scores_v2_public", "internal_ai_scores_v3_hy_public",
    "internal_ai_scores_v3_public", "internal_ai_scores_v4_hy_public",
    "internal_ai_scores_v4_public", "internal_ai_scores_v4_style_hy_public",
    "internal_ai_scores_v4_style_public", "internal_ai_tra_public",
]
assert len(_INTERNAL_AI) == 43

_REPLACE = {
    "internal_ai_scores_v0_hy_public": "remote_hy_scores_v0",
    "internal_ai_scores_v2_hy_public": "remote_hy_scores_v2",
    "internal_ai_scores_v3_hy_public": "remote_hy_scores_v3",
    "internal_ai_scores_v4_public": "remote_hy_scores_v4",
    "internal_ai_scores_v4_hy_public": "remote_hy_scores_v4",
    "internal_ai_scores_v4_style_public": "remote_hy_scores_v4_style",
    "internal_ai_scores_v4_style_hy_public": "remote_hy_scores_v4_style",
    "internal_ai_factorgcl_public": "remote_df_factorgcl",
    "internal_ai_factorvae_public": "remote_df_factorvae",
    "internal_ai_factorvae_new_public": "remote_df_factorvae_new",
    "internal_ai_hist_public": "remote_df_hist",
    "internal_ai_tra_public": "remote_df_tra",
}

SERIES_KINDS = {"exnav": True, "rawnav": True, "cumic": False, "icma": False}
# kind → log_scale (SPEC.4.1 量纲声明: NAV 对数口径 / IC 差值口径)


def _slots() -> list[tuple[str, Path]]:
    return [(f"other/{s}", RESULT_DIR / "other" / _REPLACE.get(s, s) / "score.parquet")
            for s in _INTERNAL_AI]


def _col_to_obid(c: str) -> str:
    return c.replace(".SZ", ".XSHE").replace(".SH", ".XSHG")


def _load_wide(path: Path) -> pd.DataFrame:
    df = pd.read_parquet(path)
    if isinstance(df.index, pd.MultiIndex):
        df = df.droplevel(0)
    df.index = pd.DatetimeIndex(df.index)
    return df


def _load_close_adj() -> pd.DataFrame:
    close = _load_wide(MATRIX_DIR / "ricequant_cn_eq_stock_quote_1d_close_adj.parquet")
    close.columns = [_col_to_obid(c) for c in close.columns]
    return close.loc[close.index >= MIN_START - pd.Timedelta(days=40)]


def _period_ends(cal: pd.DatetimeIndex, freq: str) -> pd.DatetimeIndex:
    pe = cal.to_series().groupby(cal.to_period(freq)).max()
    ends = pd.DatetimeIndex(pe.values)
    return ends[(ends >= MIN_START) & (ends <= MAX_END)]


# ════════════════════════════════════════════════════════════════════
#  Section 1 — 月末/周末截面 panel (复刻 r9 ETL)
# ════════════════════════════════════════════════════════════════════

def build_cross_section(cal: pd.DatetimeIndex) -> None:
    for freq, sub, min_avail in [("M", "panel", 12), ("W", "panel_weekly", 50)]:
        ends = _period_ends(cal, freq)
        out_dir = ROUND_DIR / "results" / sub / "factors"
        out_dir.mkdir(parents=True, exist_ok=True)
        keys, skipped = [], []
        for slot_key, fpath in _slots():
            if not fpath.exists():
                skipped.append(f"{slot_key} (missing)")
                continue
            df = _load_wide(fpath)
            avail = df.index.intersection(ends)
            if len(avail) < min_avail:
                skipped.append(f"{slot_key} (avail={len(avail)}<{min_avail})")
                continue
            df.loc[avail].astype(np.float32).to_parquet(
                out_dir / (slot_key.replace("/", "__") + ".parquet"))
            keys.append(slot_key)
        meta = {"factors": keys, "skipped": skipped, "freq": freq,
                "period_ends": [str(d.date()) for d in ends[:2]] + ["..."],
                "n_period_ends": len(ends)}
        json.dump(meta, open(ROUND_DIR / "results" / sub / "factor_list.json", "w"),
                  ensure_ascii=False, indent=1)
        print(f"[cross:{freq}] {len(keys)} slots kept, {len(skipped)} skipped "
              f"({len(ends)} {sub} ends)")


# ════════════════════════════════════════════════════════════════════
#  Section 2 — 日频价格序列 (EXNAV / RAWNAV / CUMIC / ICMA)
# ════════════════════════════════════════════════════════════════════

def _long_leg_returns(close: pd.DataFrame, member: pd.DataFrame,
                      month_ends: pd.DatetimeIndex) -> pd.DataFrame:
    """因子 hs300 内月末 top30 等权多头组合日收益 (date × slot).

    名单: 月末 T_m 截面 score (月末截面 panel) ∩ hs300 as-of 成员, 降序 top30;
    持有 (T_m, T_{m+1}]; 日收益 = 名单 close_adj 日收益等权均值 (skipna)."""
    ret = close.pct_change(fill_method=None)
    mem = member.reindex(close.index, method="ffill")
    panel_dir = ROUND_DIR / "results" / "panel" / "factors"
    meta = json.load(open(ROUND_DIR / "results" / "panel" / "factor_list.json"))
    out = {}
    for slot_key in meta["factors"]:
        fp = pd.read_parquet(panel_dir / (slot_key.replace("/", "__") + ".parquet"))
        fp.columns = [_col_to_obid(c) for c in fp.columns]
        me = fp.index.intersection(month_ends)
        leg_ret = pd.Series(np.nan, index=close.index)
        for i, tm in enumerate(me):
            if tm not in mem.index:
                continue
            row_mem = mem.loc[tm]
            uni = row_mem[row_mem == 1.0].index
            row = fp.loc[tm].reindex(uni).dropna()
            if len(row) < TOP_I:
                continue
            names = row.nlargest(TOP_I).index
            t_next = me[i + 1] if i + 1 < len(me) else close.index[-1]
            window = close.index[(close.index > tm) & (close.index <= t_next)]
            if len(window) == 0:
                continue
            leg_ret.loc[window] = ret.loc[window, names].mean(axis=1)
        out[slot_key] = leg_ret
    return pd.DataFrame(out)


def _daily_market_ic(close: pd.DataFrame, cal: pd.DatetimeIndex,
                     slots_kept: list[str]) -> pd.DataFrame:
    """全市场日度 rank IC (score(t-1) × ret(t)), 逐因子流式 (date × slot)."""
    ret = close.pct_change(fill_method=None)
    ret_rank = ret.rank(axis=1)
    ret_notna = ret.notna()
    out = {}
    for slot_key in slots_kept:
        src = RESULT_DIR / "other" / _REPLACE.get(
            slot_key.split("/", 1)[1], slot_key.split("/", 1)[1]) / "score.parquet"
        sc = _load_wide(src)
        sc.columns = [_col_to_obid(c) for c in sc.columns]
        sc = sc.reindex(index=cal).ffill(limit=IC_FFILL_LIMIT).shift(1)
        sc = sc.reindex(columns=close.columns)
        both = sc.notna() & ret_notna
        n = both.sum(axis=1)
        a = sc.where(both).rank(axis=1)
        b = ret_rank.where(both)
        am = a.sub(a.mean(axis=1), axis=0)
        bm = b.sub(b.mean(axis=1), axis=0)
        cov = (am * bm).sum(axis=1)
        den = np.sqrt((am ** 2).sum(axis=1) * (bm ** 2).sum(axis=1))
        ic = (cov / den).where((n >= IC_MIN_VALID) & (den > 0))
        out[slot_key] = ic
        del sc, both, a, b, am, bm
    return pd.DataFrame(out)


def build_series(cal: pd.DatetimeIndex, close: pd.DataFrame) -> None:
    out_dir = ROUND_DIR / "results" / "panel" / "series"
    out_dir.mkdir(parents=True, exist_ok=True)
    month_ends = _period_ends(cal, "M")

    member = _load_wide(
        MATRIX_DIR / "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member.parquet")
    member.columns = [_col_to_obid(c) for c in member.columns]

    t0 = time.time()
    leg = _long_leg_returns(close, member, month_ends)
    rawnav = (1.0 + leg.fillna(0.0)).cumprod().where(leg.notna().cummax())
    rawnav.astype(np.float32).to_parquet(out_dir / "rawnav.parquet")

    idx = pd.read_parquet(MATRIX_DIR / "ricequant_cn_eq_index_quote_1d_close.parquet",
                          columns=["000300.SH"])
    if isinstance(idx.index, pd.MultiIndex):
        idx = idx.droplevel(0)
    bmk = idx["000300.SH"].reindex(close.index).ffill()
    bmk_nav = bmk / bmk.iloc[0]
    exnav = rawnav.div(bmk_nav, axis=0)
    exnav.astype(np.float32).to_parquet(out_dir / "exnav.parquet")
    print(f"[series] rawnav/exnav done ({time.time()-t0:.0f}s)")

    t0 = time.time()
    meta = json.load(open(ROUND_DIR / "results" / "panel" / "factor_list.json"))
    ic = _daily_market_ic(close, cal, meta["factors"])
    cumic = ic.apply(lambda s: s.dropna().cumsum().reindex(s.index))
    icma = ic.apply(lambda s: s.dropna().rolling(ICMA_WINDOW).mean().reindex(s.index))
    ic.astype(np.float32).to_parquet(out_dir / "ic_daily.parquet")
    cumic.astype(np.float32).to_parquet(out_dir / "cumic.parquet")
    icma.astype(np.float32).to_parquet(out_dir / "icma.parquet")
    print(f"[series] daily IC / cumic / icma done ({time.time()-t0:.0f}s)")


# ════════════════════════════════════════════════════════════════════
#  Section 3 — RWPD 摆动检测 + 月末 swing 打分面板 (PIT)
# ════════════════════════════════════════════════════════════════════

def build_swing(cal: pd.DatetimeIndex, w: int = RWPD_W,
                w_h: "int | None" = None) -> None:
    """W=20 (r1 基线) 沿用原文件名; 其他 W (r2 网格) 带 _w{W} 后缀;
    H/L 分离 (r4, SPEC.3.2 w_h) 带 _wh{W_H} 后缀 (W_L = w 固定)."""
    series_dir = ROUND_DIR / "results" / "panel" / "series"
    out_dir = ROUND_DIR / "results" / "panel" / "swing"
    out_dir.mkdir(parents=True, exist_ok=True)
    month_ends = _period_ends(cal, "M")
    score_ends = month_ends[month_ends >= pd.Timestamp("2019-06-01")]
    suffix = ("" if w == RWPD_W else f"_w{w}") \
        + (f"_wh{w_h}" if w_h is not None and w_h != w else "")

    for kind, log_scale in SERIES_KINDS.items():
        panel = pd.read_parquet(series_dir / f"{kind}.parquet")
        scores = pd.DataFrame(np.nan, index=score_ends, columns=panel.columns)
        evs = pd.DataFrame(False, index=score_ends, columns=panel.columns)
        # state: 最近确认点类型 (+1 = H, 处于 H 后下行段; -1 = L, 处于 L 后上行段)
        # → RGM 相位状态变量 frac_down 的数据源 (SPEC.3.2, PIT: confirmed_at <= T)
        states = pd.DataFrame(np.nan, index=score_ends, columns=panel.columns)
        pivot_frames = []
        for slot_key in panel.columns:
            s = panel[slot_key].dropna()
            if len(s) <= w:
                continue
            pv = detect_pivots(s, w, w_h=w_h)
            if not pv:
                continue
            pf = pivots_to_frame(pv)
            pf.insert(0, "factor", slot_key)
            pivot_frames.append(pf)
            conf_times = [p.confirmed_at for p in pv]
            from bisect import bisect_right
            for T in score_ends:
                if T < s.index[0]:
                    continue
                sc, ev = swing_score_at(
                    s, pv, T, log_scale=log_scale,
                    min_swing_history=MIN_SWING_HISTORY,
                    ev_amp_quantile=EV_AMP_QUANTILE)
                scores.loc[T, slot_key] = sc
                evs.loc[T, slot_key] = ev
                k = bisect_right(conf_times, T)
                if k > 0:
                    states.loc[T, slot_key] = 1.0 if pv[k - 1].kind == "H" else -1.0
        scores.astype(np.float32).to_parquet(out_dir / f"{kind}_score{suffix}.parquet")
        evs.to_parquet(out_dir / f"{kind}_ev{suffix}.parquet")
        states.astype(np.float32).to_parquet(out_dir / f"{kind}_state{suffix}.parquet")
        if pivot_frames:
            pd.concat(pivot_frames, ignore_index=True).to_parquet(
                out_dir / f"{kind}_pivots{suffix}.parquet")
        n_pv = sum(len(f) for f in pivot_frames)
        cov = scores.notna().mean(axis=1)
        print(f"[swing:{kind} W={w} W_H={w_h or w}] {n_pv} pivots; score coverage "
              f"2020-01: {cov.loc[cov.index >= '2020-01-01'].iloc[0]:.0%} → "
              f"end: {cov.iloc[-1]:.0%}")


def main() -> None:
    argv = sys.argv[1:]
    wh_list = [int(a[3:]) for a in argv if a.startswith("-wh")]  # e.g. -wh10 (W_L=20)
    w_list = [int(a[2:]) for a in argv
              if a.startswith("-w") and not a.startswith("-wh")]
    sections = set(a for a in argv if not a.startswith("-w")) or {"all"}
    close = _load_close_adj()
    cal = close.index
    if sections & {"cross", "all"}:
        build_cross_section(cal)
    if sections & {"series", "all"}:
        build_series(cal, close)
    if sections & {"swing", "all"}:
        for w in (w_list or ([] if wh_list else [RWPD_W])):
            build_swing(cal, w)
        for wh in wh_list:
            build_swing(cal, RWPD_W, w_h=wh)
    print("done.")


if __name__ == "__main__":
    main()
