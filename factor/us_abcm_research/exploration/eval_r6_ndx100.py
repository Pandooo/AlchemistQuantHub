#!/usr/bin/env python3
"""us_abcm r6 —— NDX100 域内的 2019 vs 2020 专项比较。

为什么这个域要单独做:
  NDX100 日均只有 **94 只**, 标准六件套的 20 组分层每组仅 4-5 只 —— 那个口径下的年化数字
  基本是噪声。本脚本改用适配小样本域的组数 (5/10 组) 与**绝对只数** Top-10/Top-20,
  并把两年的差异拆到**时段**与**单日贡献集中度**上, 判断"IC 跳变"是稳定改善还是少数几天的事。

口径仍是 P13: 月末信号 / T+1 收盘 / 组内等权 / 单边千 1.5 / 基准 ^SP500TR。

用法: python eval_r6_ndx100.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_r6_diag2019 as EV  # noqa: E402  复用装载/域/IC/分组回测, 保证与主评价同源

DOM = "NDX100"
ORDER = ["r3", "A", "B", "C", "D", "E"]
OUT = EV.RESEARCH / "rounds" / "r6" / "eval"

# 2020 的三个市场阶段 (以 S&P500 高点 2/19 与低点 3/23 为界)
SEGMENTS = {
    "2019 全年": ("2019-01-01", "2019-12-31"),
    "2020 崩盘前": ("2020-01-01", "2020-02-19"),
    "2020 崩盘": ("2020-02-20", "2020-03-23"),
    "2020 反弹": ("2020-03-24", "2020-12-31"),
}


def load_all() -> tuple[dict[str, pd.DataFrame], dict]:
    """五变体 + r3 基线, 2019(诊断通道) 与 2020(正式 serving) 拼成两年连续序列。"""
    scores: dict[str, pd.DataFrame] = {}
    for v in EV.VARIANTS:
        parts = []
        for yr in (2019, 2020):
            ch = EV.YEAR_CHANNEL[yr]
            try:
                parts.append(EV.load_scores("r6", f"us_abcm_weekly_r6_label_{v}",
                                            stage=ch["r6_stage"], years=(yr,)))
            except FileNotFoundError:
                pass
        if parts:
            scores[v] = pd.concat(parts).sort_index()
    base = []
    for yr in (2019, 2020):
        ch = EV.YEAR_CHANNEL[yr]
        try:
            base.append(EV.load_scores("r3", "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri",
                                       stage=ch["r3_stage"], years=(yr,)))
        except FileNotFoundError:
            pass
    if base:
        scores["r3"] = pd.concat(base).sort_index()
    ref = scores["A"]
    for k in list(scores):
        scores[k] = scores[k].reindex(index=ref.index, columns=ref.columns)
    panel = EV.load_panel(ref.index, list(ref.columns))
    return scores, panel


def topn_nav(score: np.ndarray, close: np.ndarray, dates: pd.DatetimeIndex,
             dom: np.ndarray, n: int) -> pd.Series:
    """域内取分数最高的 n 只等权 —— 小样本域该看绝对只数, 不是分位组。"""
    T, N = close.shape
    sig = EV._month_end_signals(dates, T)
    ent = sig + 1
    ext = np.r_[ent[1:], T - 1]
    keep = ext > ent
    sig, ent, ext = sig[keep], ent[keep], ext[keep]
    W = []
    for sp, ep in zip(sig, ent, strict=True):
        s = score[sp]
        ok = dom[sp] & np.isfinite(s) & np.isfinite(close[ep]) & (close[ep] > 0)
        idx = np.flatnonzero(ok)
        w = np.zeros(N)
        if len(idx):
            pick = idx[np.argsort(s[idx], kind="stable")][-n:]
            w[pick] = 1.0 / len(pick)
        W.append(w)
    nav, _ = EV._daily_paths(close, W, ent, ext, EV.COST)
    return pd.Series(nav, index=dates[ent[0]:ext[-1] + 1])


def perf(nav: pd.Series, bench: pd.Series) -> dict:
    bm = bench.reindex(nav.index, method="ffill")
    bm = bm / bm.iloc[0]
    return {"绝对年化%": round(EV._ann(nav), 2), "绝对回撤%": round(EV._mdd(nav), 2),
            "相对年化%": round(EV._ann(nav) - EV._ann(bm), 2),
            "相对回撤%": round(EV._mdd(nav / bm), 2)}


def daily_ic(score_df: pd.DataFrame, panel: dict) -> pd.Series:
    fwd = EV._fwd_returns(panel["close"], EV.FWD_H)
    ic = EV._rank_ic(score_df.to_numpy("float64"), fwd, panel["doms"][DOM])
    return pd.Series(ic.to_numpy(), index=score_df.index).dropna()


def main() -> int:
    EV._log(f"=== NDX100 域专项: 2019 vs 2020 (日均 ~94 只) ===")
    scores, panel = load_all()
    dates = scores["A"].index
    close, dom, bench = panel["close"], panel["doms"][DOM], panel["bench"]
    EV._log(f"  两年日期轴 {dates[0].date()} -> {dates[-1].date()} ({len(dates)} 日)")
    EV._log(f"  {DOM} 日均 {dom.sum(axis=1).mean():.1f} 只\n")

    ics = {v: daily_ic(scores[v], panel) for v in ORDER if v in scores}

    # ── ① 组数适配: 5/10/20 组多头 + Top-10/Top-20 绝对只数, 按年分列 ──────
    EV._log("=== ① 组数适配后的多头表现 (NDX100 域, 分年) ===")
    rows = []
    for v in ORDER:
        if v not in scores:
            continue
        sc = scores[v].to_numpy("float64")
        for yr in (2019, 2020):
            ymask = dates.year == yr
            d_y, s_y, c_y = dates[ymask], sc[ymask], close[ymask]
            dm_y = dom[ymask]
            row = {"变体": v, "年": yr}
            for ng in (5, 10, 20):
                navs = EV.group_nav(s_y, c_y, d_y, dm_y, ng)
                p = perf(navs[f"G{ng:02d}"], bench)
                row[f"{ng}组多头_相对年化%"] = p["相对年化%"]
                row[f"{ng}组多头_绝对年化%"] = p["绝对年化%"]
            for n in (10, 20):
                p = perf(topn_nav(s_y, c_y, d_y, dm_y, n), bench)
                row[f"Top{n}_相对年化%"] = p["相对年化%"]
                row[f"Top{n}_绝对年化%"] = p["绝对年化%"]
            row["IC均值"] = round(float(ics[v][ics[v].index.year == yr].mean()), 4)
            row["IC胜率"] = round(float((ics[v][ics[v].index.year == yr] > 0).mean()), 4)
            rows.append(row)
    tab1 = pd.DataFrame(rows)
    cols1 = ["变体", "年", "IC均值", "IC胜率",
             "5组多头_相对年化%", "10组多头_相对年化%", "20组多头_相对年化%",
             "Top10_相对年化%", "Top20_相对年化%"]
    EV._log(tab1[cols1].to_string(index=False))

    # ── ② 分时段 IC (跳变归因的第一层) ────────────────────────────────────
    EV._log("\n=== ② 分时段 IC 均值 (2020 按崩盘前/崩盘/反弹拆) ===")
    seg_rows = []
    for v in ORDER:
        if v not in ics:
            continue
        r = {"变体": v}
        for name, (lo, hi) in SEGMENTS.items():
            s = ics[v][(ics[v].index >= lo) & (ics[v].index <= hi)]
            r[name] = round(float(s.mean()), 4) if len(s) else np.nan
            r[f"{name}_日数"] = len(s)
        seg_rows.append(r)
    tab2 = pd.DataFrame(seg_rows)
    EV._log(tab2[["变体"] + list(SEGMENTS)].to_string(index=False))
    EV._log("  各段有效日数: " + ", ".join(
        f"{k}={tab2[f'{k}_日数'].iloc[0]}" for k in SEGMENTS))

    # ── ③ IC 差的单日集中度 (跳变归因的第二层) ────────────────────────────
    EV._log("\n=== ③ 2020 年 IC 差(变体 − r3)的集中度 ===")
    EV._log("   问: '改进'是全年均匀的, 还是少数几天撑起来的?")
    conc_rows = []
    base_ic = ics["r3"]
    for v in ORDER:
        if v == "r3" or v not in ics:
            continue
        d = (ics[v] - base_ic).dropna()
        d20 = d[d.index.year == 2020]
        tot = float(d20.sum())
        srt = d20.reindex(d20.abs().sort_values(ascending=False).index)
        conc_rows.append({
            "变体": v,
            "全年IC差均值": round(float(d20.mean()), 4),
            "前5日占比%": round(float(srt.iloc[:5].sum() / tot * 100), 1) if tot else np.nan,
            "前10日占比%": round(float(srt.iloc[:10].sum() / tot * 100), 1) if tot else np.nan,
            "前20日占比%": round(float(srt.iloc[:20].sum() / tot * 100), 1) if tot else np.nan,
            "正差日占比%": round(float((d20 > 0).mean() * 100), 1),
            "有效日": len(d20),
        })
    tab3 = pd.DataFrame(conc_rows)
    EV._log(tab3.to_string(index=False))
    EV._log("  参照: 若改进均匀分布, 前5日(约占2%的交易日)应只贡献约2%的总差异。")

    # ── ④ 月度 IC 时序 ────────────────────────────────────────────────────
    EV._log("\n=== ④ 月度 IC 时序 (2019-01 ~ 2020-12) ===")
    mon = pd.DataFrame({v: s.groupby(s.index.to_period("M")).mean()
                        for v, s in ics.items()})[[c for c in ORDER if c in ics]]
    EV._log(mon.round(3).to_string())

    OUT.mkdir(parents=True, exist_ok=True)
    tab1.to_json(OUT / "ndx100_1920_groups.json", orient="records",
                 force_ascii=False, indent=2)
    tab2.to_json(OUT / "ndx100_1920_segments.json", orient="records",
                 force_ascii=False, indent=2)
    tab3.to_json(OUT / "ndx100_1920_concentration.json", orient="records",
                 force_ascii=False, indent=2)
    mon.to_csv(OUT / "ndx100_1920_monthly_ic.csv")
    EV._log(f"\n产物: {OUT}/ndx100_1920_*.{{json,csv}}")
    EV._log("\n★ NDX100 日均 94 只: 20 组每组仅 4-5 只, 该列仅作与主报告对照, 不作结论依据;"
            "\n  Top-10/Top-20 与 5 组是这个域上更可信的口径。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
