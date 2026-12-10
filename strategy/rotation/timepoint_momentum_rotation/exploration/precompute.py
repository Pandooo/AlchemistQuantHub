#!/usr/bin/env python3
"""timepoint_momentum_rotation r1 预计算 (P1: 信号 + 时点动量 + 共识 → targets 查表).

SPEC v0.2.0 §4/§7. 产物 (rounds/r1/results/panel/):
  - signals_timeline.parquet   信号事件 (signal_date, kind, t_meas, n_eligible, ...)
  - momentum_long.parquet      每信号日每槽位 M_f / M_comp (F3 冻结审计源)
  - schedule_tpwt.parquet      TPM_300_TPWT 动作表 (date, action, obid, weight, signal_date)
  - schedule_grp5.parquet      TPM_300_GRP5 动作表 (同结构)

前视纪律 (SPEC §10):
  - F1: S1 状态机为单调前向扫描 (running max/min + 触发即重置), --selftest 跑扩展窗口不变性
  - F3: M_f(s) 在信号日 s 计算并缓存, 复合仅做半衰聚合, 不重算延展窗口
  - 宏观: 只用 gild_cn_macro_price_*_yoy 的 ann_date 层 (发布日), 非交易日顺延
  - score: 按各因子自身 index 消费 (asof ≤T), staleness 22 交易日门, 禁全局 ffill

Usage:
  .venv/bin/python3 strategy/panyue/rotation/timepoint_momentum_rotation/exploration/precompute.py
  .venv/bin/python3 .../precompute.py --selftest   # F1 扩展窗口不变性
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.matrix import MatrixAdapter  # noqa: E402

RESULT_DIR = PROJECT_ROOT / ".data" / "factor" / "result"
ROUND_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r1"
OUT_DIR = ROUND_DIR / "results" / "panel"

# ── SPEC §3 参数 (名称与 SPEC.3 词汇表一致) ──
START_DATE = pd.Timestamp("2020-01-01")
END_DATE = pd.Timestamp("2026-06-12")
BUFFER_START = pd.Timestamp("2017-06-01")   # 250日新高 + ATR60 + 状态机 warm-up (§10 buffer)
ATR_WINDOW = 60
REBOUND_D = -0.05
REBOUND_U = 0.005
TOP_SWITCH_HIGH_N = 3
TOP_SWITCH_DROP_N = 3
INDUSTRY_HIGH_WINDOW = 250
BOX_CHANNEL_WINDOW = 5
BOX_FLAT_BAND = 0.01
BOX_BREAK_RET = 0.01
SIGNAL_MERGE_WINDOW = 10
SIGNAL_HALFLIFE = 10.0
MOMENTUM_LONG_N = 30
TOP_I = 30
HOLDING_DAYS = 20
STALE_THRESHOLD_DAYS = 22
MIN_COVERAGE = 0.5
N_GROUPS = 5

IDX = "000985.CSI"
INDUSTRY_COLS = [f"CI0050{i:02d}.WI" for i in range(1, 31)]

# ── 43 槽位 (slot key → result 域数据源, 与 factor_momentum_tracking r9/SPEC 5.1 一致) ──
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
assert len(_INTERNAL_AI) == 43


# ════════════════════ 信号层 ════════════════════

def _load_index_frames(ma: MatrixAdapter):
    """全指 H/L/C + 30 中信一级行业 close, reindex 到主日历 (close_adj 日历)."""
    close_all = ma.get_matrix("wind_cn_eq_index_1d_s_dq_close")
    if isinstance(close_all.index, pd.MultiIndex):
        close_all.index = pd.DatetimeIndex(close_all.index.get_level_values("biz_date"))
    high = ma.get_matrix("wind_cn_eq_index_mktinfo_1d_s_dq_high")
    low = ma.get_matrix("wind_cn_eq_index_mktinfo_1d_s_dq_low")
    for f in (high, low):
        if isinstance(f.index, pd.MultiIndex):
            f.index = pd.DatetimeIndex(f.index.get_level_values("biz_date"))
    idx_c = close_all[IDX].dropna()
    cal = pd.DatetimeIndex(idx_c.index)
    cal = cal[(cal >= BUFFER_START) & (cal <= END_DATE)]
    return (
        idx_c.reindex(cal),
        high[IDX].reindex(cal),
        low[IDX].reindex(cal),
        close_all.reindex(columns=INDUSTRY_COLS).reindex(cal),
        cal,
    )


def atr60(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    c1 = close.shift(1)
    tr = pd.concat(
        [(high - low) / c1, (high - c1).abs() / c1, (c1 - low).abs() / c1], axis=1
    ).max(axis=1)
    return tr.rolling(ATR_WINDOW).mean()


def _thresholds(atr_t: float) -> tuple[float, float]:
    """ATR 动态调阈 (SPEC §3.1 atr_adj_rule)."""
    if np.isnan(atr_t):
        return REBOUND_D, REBOUND_U
    if atr_t > 0.02:
        adj = math.sqrt(atr_t / 0.02)
    elif atr_t < 0.01:
        adj = math.sqrt(atr_t / 0.01)
    else:
        adj = 1.0
    return REBOUND_D * adj, REBOUND_U * adj


def signal_s1(close: pd.Series, atr: pd.Series) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """下跌反弹状态机 — 单调前向扫描 (F1: running max/min + 触发/破坏即重置).

    返回 [(signal_date, t_low)].
    """
    out: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    p_high = p_low = np.nan
    t_low: pd.Timestamp | None = None
    for t, c in close.items():
        if np.isnan(c):
            continue
        if np.isnan(p_high):
            p_high = p_low = c
            t_low = t
            continue
        d_t, u_t = _thresholds(float(atr.get(t, np.nan)))
        if c >= p_high:                     # 创新高 → 下跌段重置
            p_high = p_low = c
            t_low = t
            continue
        if c <= p_low:                      # 创新低 → 反弹计数自然重置
            p_low = c
            t_low = t
            continue
        rebound = c / p_low - 1.0
        if rebound > u_t:                   # 反弹幅度首次超 U
            if p_low / p_high - 1.0 < d_t:  # 条件①跌幅达标 (②由状态机保证) → 信号
                out.append((t, t_low))
            # 无论触发与否, >U 的回弹都终结当前下跌段 → 从当前点重启追踪
            p_high = p_low = c
            t_low = t
    return out


def signal_s2(ind_close: pd.DataFrame, idx_close: pd.Series, atr: pd.Series) -> list[pd.Timestamp]:
    """顶部切换: T-1 新高行业 ≥3 且 T 较 T-1 减少 ≥3 且全指跌幅 > ATR60."""
    roll_max = ind_close.rolling(INDUSTRY_HIGH_WINDOW, min_periods=INDUSTRY_HIGH_WINDOW).max()
    newhigh = (ind_close >= roll_max).sum(axis=1)
    ret = idx_close.pct_change()
    cond = (
        (newhigh.shift(1) >= TOP_SWITCH_HIGH_N)
        & ((newhigh.shift(1) - newhigh) >= TOP_SWITCH_DROP_N)
        & (ret < 0)
        & (ret.abs() > atr)
    )
    return list(cond.index[cond.fillna(False)])


def signal_s3(idx_high: pd.Series, idx_low: pd.Series, idx_close: pd.Series) -> list[pd.Timestamp]:
    """横盘突破: 通道收敛 + [T-5,T-1] 窄幅 + T 日涨超 1%."""
    width = (
        idx_high.rolling(BOX_CHANNEL_WINDOW).max() - idx_low.rolling(BOX_CHANNEL_WINDOW).min()
    )
    ret = idx_close.pct_change()
    flat = (ret.abs() <= BOX_FLAT_BAND).rolling(BOX_CHANNEL_WINDOW).min().astype(bool)
    cond = (
        (width.shift(1) < width.shift(2))
        & flat.shift(1).fillna(False).astype(bool)   # [T-5, T-1] 五日全部窄幅
        & (ret > BOX_BREAK_RET)
    )
    return list(cond.index[cond.fillna(False)])


def signal_s4(ma: MatrixAdapter, cal: pd.DatetimeIndex) -> list[pd.Timestamp]:
    """宏观披露 (降级口径 B4/D6): CPI 与 PPI 同比均低于各自前值的发布日 (ann_date 层 PIT).

    v0.3.0: 值源 mkt.EDB (% 同比口径), ann_date 为混合锚定发布日 (见 matrix/mkt/edb_macro_price.py)。
    """

    def _events(name: str) -> pd.DataFrame | None:
        try:
            df = ma.get_matrix(name, keep_ann=True)
        except Exception:
            return None
        if df is None or df.empty:
            return None
        ev = df["CN"].reset_index()
        ev.columns = ["ann_date", "biz_date", "value"]
        return ev.dropna().sort_values("biz_date")

    cpi = _events("mkt_cn_macro_edb_cpi_yoy")
    ppi = _events("mkt_cn_macro_edb_ppi_yoy")
    if cpi is None or ppi is None:
        print("  WARN [S4]: mkt EDB CPI/PPI matrix 缺失 (待 G2'+G3') — 宏观披露信号本轮禁用, "
              "backtest 前须补齐并重跑 precompute")
        return []
    out = []
    cpi["prev"] = cpi["value"].shift(1)
    ppi["prev"] = ppi["value"].shift(1)
    merged = pd.merge(
        cpi, ppi, on="biz_date", suffixes=("_cpi", "_ppi"), how="inner"
    ).dropna(subset=["prev_cpi", "prev_ppi"])
    both_down = merged[
        (merged["value_cpi"] < merged["prev_cpi"]) & (merged["value_ppi"] < merged["prev_ppi"])
    ]
    for _, row in both_down.iterrows():
        ann = max(row["ann_date_cpi"], row["ann_date_ppi"])
        pos = cal.searchsorted(ann)          # 非交易日顺延至下一交易日
        if pos < len(cal):
            out.append(cal[pos])
    return sorted(set(out))


# ════════════════════ 因子层 ════════════════════

def _slot_paths() -> list[tuple[str, Path]]:
    return [
        (slot, RESULT_DIR / "other" / _REPLACE.get(slot, slot) / "score.parquet")
        for slot in _INTERNAL_AI
    ]


def _load_slot_sections(needed_dates: set[pd.Timestamp], cal: pd.DatetimeIndex):
    """逐槽位读 score.parquet, 只保留信号相关截面 (asof) — 控峰值内存.

    返回 slot → {"dates": DatetimeIndex(全 index), "rows": {D: Series(该截面 asof 行)}}
    asof 语义: 截面 D 的行 = score.index 中 ≤D 的最后一日 (仅当滞后 ≤STALE_THRESHOLD_DAYS 交易日)。
    """
    sections: dict[str, dict] = {}
    for slot, path in _slot_paths():
        if not path.exists():
            print(f"  WARN: missing score {path}")
            continue
        df = pd.read_parquet(path)
        if isinstance(df.index, pd.MultiIndex):
            df = df.droplevel(0)
        df.index = pd.DatetimeIndex(df.index)
        df = df.sort_index()
        rows: dict[pd.Timestamp, pd.Series] = {}
        for d in needed_dates:
            sub = df.index[df.index <= d]
            if len(sub) == 0:
                continue
            last = sub[-1]
            lag = cal.searchsorted(d) - cal.searchsorted(last)
            if lag > STALE_THRESHOLD_DAYS:   # staleness 门 (SPEC §3.2)
                continue
            rows[d] = df.loc[last]
        sections[slot] = {"dates": df.index, "rows": rows}
        del df
    return sections


def _members_at(members: pd.DataFrame, d: pd.Timestamp) -> pd.Index:
    sub = members.loc[:d]
    if sub.empty:
        return pd.Index([])
    row = sub.iloc[-1]
    return row.index[row == 1.0]


def _zscore_mkt(row: pd.Series) -> pd.Series:
    """全市场截面 zscore (MKTZ, SPEC §3.2 consensus_zscore)."""
    v = row.dropna()
    sd = v.std()
    if not np.isfinite(sd) or sd == 0:
        return row * np.nan
    return (row - v.mean()) / sd


def compute_momentum(
    events: list[dict],
    sections: dict[str, dict],
    close_adj: pd.DataFrame,
    members: pd.DataFrame,
) -> pd.DataFrame:
    """每信号日每槽位 M_f (F3: 此处一次计算, 后续只读). 返回 long df."""
    recs = []
    for ev in events:
        t, t_meas = ev["signal_date"], ev["t_meas"]
        if t not in close_adj.index or t_meas not in close_adj.index:
            continue
        mem = _members_at(members, t_meas)
        px_t = close_adj.loc[t]
        px_m = close_adj.loc[t_meas]
        ret_all = px_t / px_m - 1.0
        bench_ret = ret_all.reindex(mem).mean()
        for slot, sec in sections.items():
            row_m = sec["rows"].get(t_meas)
            if row_m is None:
                continue
            in_univ = row_m.reindex(mem).dropna()
            if len(in_univ) < MOMENTUM_LONG_N:
                continue
            top = in_univ.nlargest(MOMENTUM_LONG_N).index
            m_f = ret_all.reindex(top).mean() - bench_ret
            if np.isfinite(m_f):
                recs.append(
                    {"signal_date": t, "kind": ev["kind"], "slot": slot, "m_f": float(m_f)}
                )
    return pd.DataFrame(recs)


def composite(momentum: pd.DataFrame, cal: pd.DatetimeIndex) -> pd.DataFrame:
    """复合时点动量: (T-10 交易日, T] 窗口内事件的 M_f 半衰加权平均 (D4: 原始值, 非 RANK).

    同日多信号 (如 S3+S4 同日): 各事件独立进窗口累加 (n=0 权重相同), 输出层 per
    (signal_date, slot) 一行 — m_f 取同日多 kind 平均, m_comp 为窗口聚合值。
    """
    if momentum.empty:
        return momentum.assign(m_comp=np.nan)
    sig_dates = sorted(momentum["signal_date"].unique())
    pos = {d: cal.searchsorted(d) for d in sig_dates}
    by_date = {d: g for d, g in momentum.groupby("signal_date")}   # 保留 kind 粒度
    out = []
    for t in sig_dates:
        window = [s for s in sig_dates if 0 <= pos[t] - pos[s] < SIGNAL_MERGE_WINDOW]
        acc: dict[str, float] = {}
        wsum: dict[str, float] = {}
        n_events = 0
        for s in window:
            w = 2.0 ** (-(pos[t] - pos[s]) / SIGNAL_HALFLIFE)
            g_s = by_date[s]
            n_events += g_s["kind"].nunique()
            for row in g_s.itertuples():     # 逐事件逐槽位累加 (同日多 kind 各一项)
                acc[row.slot] = acc.get(row.slot, 0.0) + w * row.m_f
                wsum[row.slot] = wsum.get(row.slot, 0.0) + w
        day_mean = by_date[t].groupby("slot")["m_f"].mean()
        for slot, m_f_day in day_mean.items():   # 只对 T 日有效槽位输出复合值
            out.append(
                {
                    "signal_date": t,
                    "slot": slot,
                    "m_f": float(m_f_day),
                    "m_comp": acc[slot] / wsum[slot],
                    "n_window_signals": n_events,
                }
            )
    return pd.DataFrame(out)


def build_targets(
    comp: pd.DataFrame,
    events: list[dict],
    sections: dict[str, dict],
    close_adj: pd.DataFrame,
    members: pd.DataFrame,
    cal: pd.DatetimeIndex,
) -> tuple[pd.DataFrame, pd.DataFrame, list[dict]]:
    """信号日 T → 两套共识 top30 → schedule (enter T+1 close / exit +20 交易日)."""
    ev_by_date: dict[pd.Timestamp, dict] = {}
    for ev in events:                        # 同日多信号 → kind 合并展示 (timeline 用)
        if ev["signal_date"] in ev_by_date:
            ev_by_date[ev["signal_date"]] = {
                **ev, "kind": ev_by_date[ev["signal_date"]]["kind"] + "+" + ev["kind"],
            }
        else:
            ev_by_date[ev["signal_date"]] = ev
    entries: dict[str, list] = {"tpwt": [], "grp5": []}
    timeline_rows = []
    for t, g in comp.groupby("signal_date"):
        g = g.dropna(subset=["m_comp"])
        ev = ev_by_date[t]
        mem_t = _members_at(members, t)
        # 覆盖率门 (T 截面, SPEC §3.2 min_coverage)
        eligible = []
        for slot in g["slot"]:
            row_t = sections[slot]["rows"].get(t)
            if row_t is None:
                continue
            cov = row_t.reindex(mem_t).notna().mean()
            if cov >= MIN_COVERAGE:
                eligible.append(slot)
        g = g[g["slot"].isin(eligible)]
        pos_t = cal.searchsorted(t)
        exec_date = cal[pos_t + 1] if pos_t + 1 < len(cal) else None
        row = {
            "signal_date": t, "kind": ev["kind"], "t_meas": ev["t_meas"],
            "n_eligible": len(g), "exec_date": exec_date, "tpwt_built": False,
        }
        if exec_date is None or exec_date < START_DATE or exec_date > END_DATE or g.empty:
            timeline_rows.append(row)
            continue
        z_cache = {
            slot: _zscore_mkt(sections[slot]["rows"][t]) for slot in g["slot"]
        }

        def _consensus_top(weights: dict[str, float]) -> list[str]:
            num = None
            den = None
            for slot, w in weights.items():
                z = z_cache[slot]
                zw = z * w
                m = z.notna() * w
                num = zw.fillna(0.0) if num is None else num.add(zw.fillna(0.0), fill_value=0.0)
                den = m if den is None else den.add(m, fill_value=0.0)
            score = num / den.replace(0.0, np.nan)
            in_univ = score.reindex(mem_t).dropna()
            return list(in_univ.nlargest(TOP_I).index)

        # ── TPWT: w = max(m_comp, 0) 归一; 全 ≤0 → 跳过建仓 (维持原状态) ──
        w_raw = {r.slot: max(r.m_comp, 0.0) for r in g.itertuples()}
        w_sum = sum(w_raw.values())
        if w_sum > 0:
            top_tpwt = _consensus_top({k: v / w_sum for k, v in w_raw.items() if v > 0})
            entries["tpwt"].append(
                {"signal_date": t, "exec_date": exec_date, "obids": top_tpwt}
            )
            row["tpwt_built"] = True
        # ── GRP5: m_comp 降序前 ceil(n/5) 组内等权 ──
        ranked = g.sort_values("m_comp", ascending=False)["slot"].tolist()
        grp5 = ranked[: math.ceil(len(ranked) / N_GROUPS)]
        if grp5:
            top_grp5 = _consensus_top({slot: 1.0 / len(grp5) for slot in grp5})
            entries["grp5"].append(
                {"signal_date": t, "exec_date": exec_date, "obids": top_grp5}
            )
        timeline_rows.append(row)

    schedules = {}
    for key, ents in entries.items():
        ents = sorted(ents, key=lambda e: e["exec_date"])
        rows = []
        for i, e in enumerate(ents):
            w = 1.0 / max(len(e["obids"]), 1)
            for obid in e["obids"]:
                rows.append(
                    {"date": e["exec_date"], "action": "enter", "obid": obid,
                     "weight": w, "signal_date": e["signal_date"]}
                )
            pos_x = cal.searchsorted(e["exec_date"]) + HOLDING_DAYS
            exit_date = cal[pos_x] if pos_x < len(cal) else None
            nxt = ents[i + 1]["exec_date"] if i + 1 < len(ents) else None
            # 到期日早于下一建仓日 → 到期清仓; 新信号执行日重合/更早 → 新信号优先 (§10 边界)
            if exit_date is not None and exit_date <= END_DATE and (nxt is None or exit_date < nxt):
                rows.append(
                    {"date": exit_date, "action": "exit", "obid": "", "weight": 0.0,
                     "signal_date": e["signal_date"]}
                )
        schedules[key] = pd.DataFrame(rows)
    return schedules["tpwt"], schedules["grp5"], timeline_rows


# ════════════════════ F1 selftest ════════════════════

def selftest_s1(close: pd.Series, atr: pd.Series) -> None:
    """扩展窗口不变性: 截断重跑 vs 全量, 截断日前触发必须逐日一致 (SPEC §10 F1)."""
    cutoff = close.index[int(len(close) * 0.6)]
    full = [(t, tl) for t, tl in signal_s1(close, atr) if t <= cutoff]
    trunc = signal_s1(close.loc[:cutoff], atr.loc[:cutoff])
    assert full == trunc, f"F1 FAIL: truncated={len(trunc)} vs full-prefix={len(full)}"
    print(f"  F1 selftest PASS (cutoff={cutoff.date()}, signals={len(full)})")


# ════════════════════ main ════════════════════

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    ma = MatrixAdapter()
    print("Loading index frames ...")
    idx_close, idx_high, idx_low, ind_close, cal = _load_index_frames(ma)
    atr = atr60(idx_high, idx_low, idx_close)

    if args.selftest:
        selftest_s1(idx_close, atr)
        return

    print("Computing signals ...")
    s1 = signal_s1(idx_close, atr)
    s2 = signal_s2(ind_close, idx_close, atr)
    s3 = signal_s3(idx_high, idx_low, idx_close)
    s4 = signal_s4(ma, cal)

    events: list[dict] = []
    warmup_end = cal[cal.searchsorted(pd.Timestamp("2019-01-01"))]
    for t, t_low in s1:
        if t >= warmup_end:
            events.append({"signal_date": t, "kind": "S1_rebound", "t_meas": t_low})
    for kind, dates in (("S2_topswitch", s2), ("S3_boxbreak", s3), ("S4_macro", s4)):
        for t in dates:
            if t < warmup_end:
                continue
            pos = cal.searchsorted(t)
            if pos == 0:
                continue
            events.append({"signal_date": t, "kind": kind, "t_meas": cal[pos - 1]})
    events.sort(key=lambda e: e["signal_date"])
    in_bt = [e for e in events if e["signal_date"] >= START_DATE]
    print(f"  signals: S1={len(s1)} S2={len(s2)} S3={len(s3)} S4={len(s4)} "
          f"(buffer 起) → 回测区间内事件 {len(in_bt)} 个")

    print("Loading stock close_adj / hs300 members ...")
    close_adj = ma.get_matrix("ricequant_cn_eq_stock_quote_1d_close_adj")
    if isinstance(close_adj.index, pd.MultiIndex):
        close_adj.index = pd.DatetimeIndex(close_adj.index.get_level_values("biz_date"))
    close_adj = close_adj.loc[BUFFER_START:END_DATE]
    members = ma.get_matrix("ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member")
    if isinstance(members.index, pd.MultiIndex):
        members.index = pd.DatetimeIndex(members.index.get_level_values("biz_date"))

    needed = set()
    for e in events:
        needed.add(e["signal_date"])
        needed.add(e["t_meas"])
    print(f"Loading 43 slot score sections ({len(needed)} cross-sections) ...")
    sections = _load_slot_sections(needed, cal)

    print("Computing per-signal factor momentum (F3 freeze) ...")
    momentum = compute_momentum(events, sections, close_adj, members)
    comp = composite(momentum, cal)
    comp_bt = comp[comp["signal_date"] >= START_DATE - pd.Timedelta(days=30)]

    print("Building consensus targets + schedules ...")
    sched_tpwt, sched_grp5, timeline_rows = build_targets(
        comp[comp["signal_date"] >= START_DATE - pd.Timedelta(days=5)],
        [e for e in events if e["signal_date"] >= START_DATE - pd.Timedelta(days=5)],
        sections, close_adj, members, cal,
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(timeline_rows).to_parquet(OUT_DIR / "signals_timeline.parquet")
    comp_bt.to_parquet(OUT_DIR / "momentum_long.parquet")
    sched_tpwt.to_parquet(OUT_DIR / "schedule_tpwt.parquet")
    sched_grp5.to_parquet(OUT_DIR / "schedule_grp5.parquet")

    n_enter_t = (sched_tpwt["action"] == "enter").sum() if not sched_tpwt.empty else 0
    n_enter_g = (sched_grp5["action"] == "enter").sum() if not sched_grp5.empty else 0
    print(f"Done → {OUT_DIR}")
    print(f"  timeline events={len(timeline_rows)}, momentum rows={len(comp_bt)}")
    print(f"  schedule_tpwt: enter rows={n_enter_t}, exits={(sched_tpwt['action'] == 'exit').sum() if not sched_tpwt.empty else 0}")
    print(f"  schedule_grp5: enter rows={n_enter_g}, exits={(sched_grp5['action'] == 'exit').sum() if not sched_grp5.empty else 0}")


if __name__ == "__main__":
    main()
