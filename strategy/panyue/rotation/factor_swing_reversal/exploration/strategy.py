"""
Strategy: FSR_300_{EXNAV|RAWNAV|CUMIC|ICMA}_{XS|EV|HY}_K15_W20 (r1 消融矩阵 12 类)
SPEC: (see SPEC.md)

因子摆动反转轮动 — RWPD 摆动点检测因子有效性序列, 买入极端下跌因子 (SPEC.4).
架构: 与同族 factor_momentum_tracking r8+ 同款"类内计算"——prepare 一次性加载
共享 panel (月末/周末因子截面 + swing 打分面板), handle_bar 控时间边界:
月末选因子 (swing 打分, 替换 R12 的 ICCALMAR 动量 — 唯一算法差异) → MKTZ 共识
(IC 加权 + CSN) → hs300 top30 (SW 得分加权 + BM1.5 月度缓冲) → 周度 W10 微调;
信号 T → T+1 close 递延执行 (P13).

swing 打分面板由 exploration/_build_fsr_panel.py 预计算 (RWPD confirmed_at <= T
PIT 过滤在预计算内完成, 见 _swing_lib.swing_score_at); 本文件按月末 T 查表.
"""

from __future__ import annotations

import json as _json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from rqalpha.apis import order_target_percent

from quant_core.strategy import StrategyBase
from quant_core.matrix import MatrixAdapter

_STRATEGY_DIR = Path(__file__).resolve().parents[1]
_PROJECT = Path(__file__).resolve().parents[5]
_RESULT_DIR = _PROJECT / ".data" / "factor" / "result"
_ROUND = os.environ.get("FSR_ROUND", "r1")
_PANEL_ROOT = _STRATEGY_DIR / "rounds" / _ROUND / "results"
_ADAPTER = MatrixAdapter()


def _find_factor_list() -> Path:
    for p in [
        _STRATEGY_DIR / "rounds" / _ROUND / "factor_list.json",
        _PANEL_ROOT / "panel" / "factor_list.json",
    ]:
        if p.exists():
            return p
    raise FileNotFoundError(f"factor_list.json not found for round {_ROUND}")

_shared_cache: dict = {}
_weekly_panel_cache: dict = {}
_ic_cache: dict = {}
_fret_cache: dict = {}


def _col_to_obid(c: str) -> str:
    return c.replace(".SZ", ".XSHE").replace(".SH", ".XSHG")


def _load_wide(path: Path) -> pd.DataFrame:
    df = pd.read_parquet(path)
    if isinstance(df.index, pd.MultiIndex):
        df = df.droplevel(0)
    df.index = pd.DatetimeIndex(df.index)
    return df


def _get_weekly_factor(fkey: str):
    """Return pre-loaded 周末截面 panel (W10 微调共识用)."""
    wp = _shared_cache.get("weekly_panel")
    if wp is not None:
        return wp.get(fkey)
    return None


def _load_shared() -> dict:
    """Load heavy data once, cache at module level (12 类共享).

    因子截面 panel (via MatrixAdapter.get_factor_score) / swing 打分面板 /
    000300 membership / close_adj / ST."""
    if "data" in _shared_cache:
        return _shared_cache["data"]

    # 1. close_adj → calendar → month_ends / week_ends
    close = _ADAPTER.load_panel("ricequant_cn_eq_stock_quote_1d_close_adj")
    close.columns = [_col_to_obid(c) for c in close.columns]
    cal = close.index
    month_ends = pd.DatetimeIndex(
        cal.to_series().groupby(cal.to_period("M")).max())
    week_ends = pd.DatetimeIndex(
        cal.to_series().groupby(cal.to_period("W")).max())
    close_me = close.reindex(month_ends).dropna(how="all")
    monthly_returns = close_me.pct_change(fill_method=None)

    # 2. 因子 score (每因子读一次, 同时提取月末 + 周末截面)
    flist_path = _find_factor_list()
    factor_keys: list[str] = _json.load(open(flist_path))["factors"]
    print(f"[fsr] loading {len(factor_keys)} factor panels (round={_ROUND}) ...")
    factor_panel: dict[str, pd.DataFrame] = {}
    weekly_panel: dict[str, pd.DataFrame] = {}
    me_set = set(month_ends)
    we_set = set(week_ends)
    for i, fkey in enumerate(factor_keys):
        full = _ADAPTER.get_factor_score(fkey)
        factor_panel[fkey] = full.loc[
            full.index.intersection(me_set)].astype(np.float32)
        weekly_panel[fkey] = full.loc[
            full.index.intersection(we_set)].astype(np.float32)
        del full
        if (i + 1) % 100 == 0 or i == len(factor_keys) - 1:
            print(f"  [fsr] {i+1}/{len(factor_keys)} factors loaded")

    # 3. swing 面板 (kind, W_L, W_H) → 预计算查表
    swing: dict[tuple[str, int, int], dict[str, pd.DataFrame]] = {}
    swing_dir = _PANEL_ROOT / "panel" / "swing"

    def _load_swing_entry(kind: str, suffix: str):
        spath = swing_dir / f"{kind}_score{suffix}.parquet"
        if not spath.exists():
            return None
        entry = {
            "score": pd.read_parquet(spath),
            "ev": pd.read_parquet(swing_dir / f"{kind}_ev{suffix}.parquet"),
        }
        stpath = swing_dir / f"{kind}_state{suffix}.parquet"
        if stpath.exists():
            entry["state"] = pd.read_parquet(stpath)
        pvpath = swing_dir / f"{kind}_pivots{suffix}.parquet"
        if pvpath.exists():
            pv = pd.read_parquet(pvpath)
            pv["confirmed_at"] = pd.to_datetime(pv["confirmed_at"])
            entry["pivots"] = pv
        return entry

    for kind in ("exnav", "rawnav", "cumic", "icma"):
        for w in (10, 20, 40):
            entry = _load_swing_entry(kind, "" if w == 20 else f"_w{w}")
            if entry:
                swing[(kind, w, w)] = entry
        for wh in (10,):
            entry = _load_swing_entry(kind, f"_wh{wh}")
            if entry:
                swing[(kind, 20, wh)] = entry

    # 4. membership
    member = _ADAPTER.load_panel(
        "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member")
    member.columns = [_col_to_obid(c) for c in member.columns]
    membership = member.reindex(month_ends, method="ffill")

    all_members: set[str] = set()
    for d in month_ends:
        if d in membership.index:
            row = membership.loc[d]
            all_members.update(row[row == 1.0].index)

    # 5. ST matrix
    st_matrix = None
    try:
        st_matrix = _ADAPTER.load_panel("ricequant_cn_cs_st")
        st_matrix.columns = [_col_to_obid(c) for c in st_matrix.columns]
    except Exception as e:
        print(f"[fsr] WARN: ST matrix load failed ({e}); ST filter disabled")

    membership_weekly = member.reindex(week_ends, method="ffill")

    print(f"[fsr] loaded: {len(factor_keys)} factors, {len(month_ends)} month-ends, "
          f"{len(all_members)} hs300-ever members, {len(week_ends)} week-ends")

    _shared_cache["weekly_panel"] = weekly_panel
    _shared_cache["data"] = {
        "factor_panel": factor_panel,
        "factor_keys": factor_keys,
        "month_ends": month_ends,
        "monthly_returns": monthly_returns,
        "membership": membership,
        "membership_weekly": membership_weekly,
        "all_members": sorted(all_members),
        "week_ends": week_ends,
        "close": close,
        "st_matrix": st_matrix,
        "swing": swing,
    }
    return _shared_cache["data"]


def _make_fsr_cls(
    code: str,
    name: str,
    desc: str,
    *,
    price_series: str,          # exnav / rawnav / cumic / icma (SPEC.3.2 消融维度 1)
    mechanism: str,             # XS / EV / HY / RGM / TRI (SPEC.8 r3 相位切换 / r5 三信号融合)
    k: int = 15,
    n: int = 30,
    lb: int = 12,
    w: int = 20,                # RWPD 确认窗口 (SPEC.3.2; r2 网格 {10,20,40})
    n_pct: float = 0.10,
    buffer_mult: float = 1.5,
    consensus_weighting: str = "ic",   # ic / swing (SPEC.3.2 r3 #1 SWWT)
    hveto: bool = False,               # H 确认剪除 (SPEC.3.2 r3 #4)
    regime_theta: float = 0.5,         # RGM 相位阈值 (SPEC.3.2 r3 #5)
    blend_alpha: float = 0.3,          # RGM 动量相位 ICCALMAR α (对齐 R12)
    round_tag: str = "",               # tags.round 显式覆盖 (r3+)
    w_h: "int | None" = None,          # H 型时间确认窗口 (SPEC.3.2 r4; None = 对称 w)
    score_gate: "float | None" = None, # 分数软门 (SPEC.3.2 r4; 不足 K 按比例降仓)
    tri_rule: str = "vote2",           # TRI 融合规则 (SPEC.8 r5): vote2 / union
    pool_tag: str = "ai43",            # 因子池标签 (r6 用 "all597")
):
    """FSR 工厂: swing 打分 + R12 共识框架 (固定 MKTZ + CSN + IC加权 + SW + BM +
    W10 周度微调 + hs300, 对齐 R12_300_ICCALMAR_SW_K15_BM_W10 除打分算子外全部口径)."""
    _series = price_series
    _mech = mechanism
    _k = k
    _n = n
    _lb = lb
    _w = w
    _n_pct = n_pct
    _buffer_mult = buffer_mult
    _cw = consensus_weighting
    _hveto = hveto
    _theta = regime_theta
    _alpha = blend_alpha
    _w_h = w if w_h is None else w_h
    _gate = score_gate
    _tri_rule = tri_rule

    class _Cls(StrategyBase):
        strategy_code = code
        strategy_name = name
        author = "panyue"
        version = "0.1.0"
        category = "rotation"
        market = "CN_STOCK"
        frequency = "1d"
        description = desc
        origin = "self_research"
        tags = {"round": round_tag or ("r1" if _w == 20 and _k == 15 else "r2"),
                "series": _series, "mechanism": _mech,
                "k": str(_k), "w": str(_w), "universe": "csi300", "horizon": "M",
                "asset": "stock", "turnover": "high", "pool": pool_tag,
                "cw": _cw, "hveto": str(_hveto), "wh": str(_w_h),
                "gate": str(_gate)}
        benchmark_code = "000300.SH"
        benchmark_field = "ricequant_cn_eq_index_quote_1d_close"
        benchmark_name = "沪深300"
        backtest_start_date = "2020-01-01"
        backtest_end_date = "2026-06-12"
        _factor_log: list = []

        # ── prepare ──────────────────────────────────────────────
        def prepare(self, context: dict) -> None:
            data = _load_shared()
            self._fp = data["factor_panel"]
            self._fkeys = data["factor_keys"]
            self._me = data["month_ends"]
            self._mr = data["monthly_returns"]
            self._mem = data["membership"]
            self._mem_weekly = data["membership_weekly"]
            self._universe_obids = data["all_members"]
            self._close = data["close"]
            self._st = data["st_matrix"]
            if (_series, _w, _w_h) not in data["swing"]:
                raise FileNotFoundError(
                    f"swing 面板缺失 ({_series}, W_L={_w}, W_H={_w_h}) — 先跑 "
                    f"exploration/_build_fsr_panel.py swing -w{_w} / -wh{_w_h}")
            entry = data["swing"][(_series, _w, _w_h)]
            if _mech == "TRI":  # r5: rawnav + exnav 双摆动面板 (SPEC.8 v0.5.0)
                self._tri_swing = {
                    kind: data["swing"][(kind, _w, _w_h)]["score"]
                    for kind in ("rawnav", "exnav")}
            self._swing_score = entry["score"]
            self._swing_ev = entry["ev"]
            self._swing_state = entry.get("state")       # RGM frac_down (r3)
            self._pivots = entry.get("pivots")           # HVETO H 确认查询 (r3)
            if _mech == "RGM" and self._swing_state is None:
                raise FileNotFoundError(
                    f"state 面板缺失 ({_series}, W={_w}) — 重跑 _build_fsr_panel.py swing")
            if _hveto and self._pivots is None:
                raise FileNotFoundError(f"pivots 表缺失 ({_series}, W={_w})")

            spec = context.get("spec_params") or {}
            start = pd.Timestamp(spec.get("start_date", "2020-01-01"))
            end = pd.Timestamp(spec.get("end_date", "2026-06-12"))

            rebal = self._me[(self._me >= start) & (self._me <= end)]
            self._rebal_set = set(rebal.normalize())
            self._me_idx = {d.normalize(): i for i, d in enumerate(self._me)}
            self._ic_cache = _ic_cache

            self._frozen_factors: dict[str, float] = {}
            self._cur_holdings: set[str] = set()
            self._week_set: set = set()
            # T+1 close: 信号 bar T 决策递延到 T+1 close 成交 (P13)
            self._pending_target: "dict | None" = None
            self._pending_swap: "tuple | None" = None
            self._last_signal_date: "pd.Timestamp | None" = None  # HVETO 窗口左端
            self._regime_log: list = []                            # RGM 相位记录
            we = data["week_ends"]
            if we is not None:
                wk = we[(we >= start) & (we <= end)]
                self._week_set = set(wk.normalize()) - self._rebal_set

        # ── init ─────────────────────────────────────────────────
        def init(self, context) -> None:
            context.last_rebal = None

        # ── IC (月度, 全市场) — 资格门 + 共识 IC 加权, 与 R12 同口径 ──
        def _compute_ic(self, fkey: str, tidx: int) -> float:
            """IC at month tidx = corr(rank(score[tidx]), rank(ret[tidx+1])).

            Anti-lookahead: at rebalance T, scoring window = [T-lb, T-1];
            IC[T-1] uses ret[T-1→T] (known at T). IC[T] excluded."""
            cache = self._ic_cache.setdefault(fkey, {})
            if tidx in cache:
                return cache[tidx]
            if tidx + 1 >= len(self._me):
                cache[tidx] = np.nan
                return np.nan
            date_t, date_t1 = self._me[tidx], self._me[tidx + 1]
            fp = self._fp[fkey]
            if date_t not in fp.index or date_t1 not in self._mr.index:
                cache[tidx] = np.nan
                return np.nan
            scores = fp.loc[date_t]
            rets = self._mr.loc[date_t1]
            valid = scores.dropna().index.intersection(rets.dropna().index)
            if len(valid) < 50:
                cache[tidx] = np.nan
                return np.nan
            ic = float(scores.loc[valid].rank().corr(rets.loc[valid].rank()))
            cache[tidx] = ic
            return ic

        # ── 因子月度多空收益 (RGM 动量相位 ICCALMAR 用, R12 同口径) ──
        def _compute_factor_return(self, fkey: str, tidx: int) -> float:
            """Long-short return at month tidx = mean(top20%) - mean(bot20%).
            Anti-lookahead 同 _compute_ic: score[tidx] × ret[tidx+1]."""
            cache = _fret_cache.setdefault(fkey, {})
            if tidx in cache:
                return cache[tidx]
            if tidx + 1 >= len(self._me):
                cache[tidx] = np.nan
                return np.nan
            date_t, date_t1 = self._me[tidx], self._me[tidx + 1]
            fp = self._fp[fkey]
            if date_t not in fp.index or date_t1 not in self._mr.index:
                cache[tidx] = np.nan
                return np.nan
            scores = fp.loc[date_t].dropna()
            rets = self._mr.loc[date_t1]
            valid = scores.index.intersection(rets.dropna().index)
            if len(valid) < 50:
                cache[tidx] = np.nan
                return np.nan
            s, r = scores.loc[valid], rets.loc[valid]
            fret = float(r[s >= s.quantile(0.8)].mean()) - float(r[s <= s.quantile(0.2)].mean())
            cache[tidx] = fret
            return fret

        # ── RGM 状态变量: 池级摆动相位占比 (SPEC.3.2 frac_down, PIT) ──
        def _frac_down(self, T) -> float:
            """资格池内'最近确认点为 H (处于下行摆动段)'因子占比; NaN 池为空."""
            if T not in self._swing_state.index:
                return np.nan
            row = self._swing_state.loc[T].dropna()
            if row.empty:
                return np.nan
            return float((row == 1.0).mean())

        # ── ICCALMAR 打分 (RGM 动量相位, R12 blend_calmar 同款) ──
        def _score_factors_iccalmar(self, T_idx: int) -> dict[str, float]:
            result: dict[str, float] = {}
            for fkey in self._fkeys:
                ics_raw = [self._compute_ic(fkey, t) for t in range(T_idx - _lb, T_idx)]
                ics = np.array([x for x in ics_raw if not np.isnan(x)])
                if len(ics) < max(3, _lb // 3):
                    continue
                frets_raw = [self._compute_factor_return(fkey, t)
                             for t in range(T_idx - _lb, T_idx)]
                frets = np.array([x for x in frets_raw if not np.isnan(x)])
                if len(frets) < max(3, _lb // 3):
                    continue
                ic_std = float(ics.std())
                icir_v = float(ics.mean() / ic_std) if ic_std > 1e-10 else 0.0
                cum = np.cumsum(frets)
                mdd = float(np.abs((cum - np.maximum.accumulate(cum)).min()))
                ret_metric = float(frets.mean()) / mdd if mdd > 1e-10 else 0.0
                result[fkey] = _alpha * icir_v + (1.0 - _alpha) * ret_metric
            return result

        # ── TRI: 三信号融合 (SPEC.8 r5) ────────────────────────────
        def _swing_signal(self, T_idx: int, kind: str) -> dict[str, float]:
            """单摆动信号打分 (资格门 IC 点数 + swing 面板查表, XS 语义)."""
            T = self._me[T_idx]
            panel = self._tri_swing[kind]
            if T not in panel.index:
                return {}
            srow = panel.loc[T]
            result = {}
            for fkey in self._fkeys:
                ics_raw = [self._compute_ic(fkey, t) for t in range(T_idx - _lb, T_idx)]
                ics = np.array([x for x in ics_raw if not np.isnan(x)])
                if len(ics) < max(3, _lb // 3):
                    continue
                sc = srow.get(fkey, np.nan)
                if pd.notna(sc):
                    result[fkey] = float(sc)
            return result

        def _score_factors_tri(self, T_idx: int) -> dict[str, float]:
            """三原子信号 (ICCALMAR 动量 / RAWNAV swing / EXNAV swing) 各 top-K
            → 因子层融合 (SPEC.8 r5):
            vote2 — ≥2 票优先 (票数→平均秩), 不足 K 由并集平均秩补齐满员;
            union — 并集平均秩 top-K。返回 {fkey: 平均秩 pct}。"""
            signals = [s for s in (
                self._score_factors_iccalmar(T_idx),
                self._swing_signal(T_idx, "rawnav"),
                self._swing_signal(T_idx, "exnav")) if s]
            if not signals:
                return {}
            rankpct: dict[str, list] = {}
            tops = []
            for s in signals:
                order = sorted(s, key=s.get, reverse=True)
                tops.append(set(order[:_k]))
                n = len(order)
                for i, f in enumerate(order):
                    rankpct.setdefault(f, []).append(1.0 - i / n)
            avg_rank = {f: float(np.mean(v)) for f, v in rankpct.items()}
            if _tri_rule == "vote2":
                votes: dict[str, int] = {}
                for t in tops:
                    for f in t:
                        votes[f] = votes.get(f, 0) + 1
                cand = sorted((f for f, v in votes.items() if v >= 2),
                              key=lambda f: (-votes[f], -avg_rank[f]))
                picked = cand[:_k]
                if len(picked) < _k:  # 并集补齐满员 (r4 教训: 不留现金)
                    rest = [f for f in sorted(avg_rank, key=avg_rank.get, reverse=True)
                            if f not in picked]
                    picked += rest[:_k - len(picked)]
                return {f: avg_rank[f] for f in picked}
            top = sorted(avg_rank, key=avg_rank.get, reverse=True)[:_k]
            return {f: avg_rank[f] for f in top}

        # ── swing 打分 (SPEC.4.3, 替换 R12 ICCALMAR 的唯一差异点) ──
        def _score_factors(self, T_idx: int) -> dict[str, float]:
            """月末 T 摆动反转打分: 资格门 (IC 点数, 对齐 R12) + swing 面板查表
            + XS/EV/HY 机制. 返回 {fkey: swing_score} (已按机制过滤/编序)."""
            if T_idx < _lb:
                return {}
            T = self._me[T_idx]

            if _mech == "TRI":  # r5 三信号融合 (已含 top-K 语义)
                return self._score_factors_tri(T_idx)

            # RGM 相位分派 (SPEC.8 r3 #5): frac_down >= theta → 反转 (swing XS);
            # < theta → 动量 (ICCALMAR); 池无摆动信息 (NaN, warm-up) → 动量默认
            if _mech == "RGM":
                fd = self._frac_down(T)
                phase = "reversal" if (fd == fd and fd >= _theta) else "momentum"
                self._regime_log.append(
                    {"month_end": T.strftime("%Y-%m-%d"),
                     "frac_down": None if fd != fd else round(fd, 4),
                     "phase": phase})
                if phase == "momentum":
                    return self._score_factors_iccalmar(T_idx)
                # reversal 相位 → 落入下方 swing XS 公共路径

            if T not in self._swing_score.index:
                return {}
            srow = self._swing_score.loc[T]
            evrow = self._swing_ev.loc[T]

            result: dict[str, float] = {}
            ev_set: set[str] = set()
            for fkey in self._fkeys:
                # 资格门 1 (对齐 R12): 过去 lb 月 IC 点数 >= max(3, lb//3)
                ics_raw = [self._compute_ic(fkey, t) for t in range(T_idx - _lb, T_idx)]
                ics = np.array([x for x in ics_raw if not np.isnan(x)])
                if len(ics) < max(3, _lb // 3):
                    continue
                # 资格门 2 (SPEC.3.2 min_swing_history): swing 面板 NaN = 摆动史不足
                sc = srow.get(fkey, np.nan)
                if pd.isna(sc):
                    continue
                result[fkey] = float(sc)
                if bool(evrow.get(fkey, False)):
                    ev_set.add(fkey)

            if _mech in ("XS", "RGM"):
                return result                       # 全资格池, select 层取 top K
            if _mech == "EV":
                return {f: s for f, s in result.items() if f in ev_set}  # 动态 K_eff
            # HY: EV 候选优先 (offset 编序), 不足由全池排序补齐至 K
            return {f: (s + 1e6 if f in ev_set else s) for f, s in result.items()}

        def select_factors(self, T_idx: int) -> dict[str, float]:
            """打分 + top-K. 返回选中因子的原始 swing_score (共识 IC 加权用 |score|,
            HY 的 offset 仅用于排序, 返回前还原)."""
            fscores = self._score_factors(T_idx)
            if not fscores:
                return {}
            sorted_f = sorted(fscores.items(), key=lambda x: x[1], reverse=True)
            picked = dict(sorted_f[:_k])
            if _mech == "HY":
                picked = {f: (s - 1e6 if s > 5e5 else s) for f, s in picked.items()}
            return picked

        # ── 共识构建 (完全沿用 R12: MKTZ 全市场 zscore + IC 加权) ──
        def _consensus_weights(self, T_idx: int, factors: dict) -> dict[str, float]:
            """因子共识合成权重.

            ic (基线, R12 ic_weighted 口径): w = |过去 lb 月 IC 均值|;
            swing (r3 #1 SWWT): w = max(swing_score, 0.05) — 反转信念贯穿权重层,
            下限 0.05 防非正权重 [SPEC.3.2 假设]。"""
            if _cw == "swing":
                return {f: max(float(s), 0.05) for f, s in factors.items()}
            w = {}
            for fkey in factors:
                ics_raw = [self._compute_ic(fkey, t) for t in range(T_idx - _lb, T_idx)]
                ics = np.array([x for x in ics_raw if not np.isnan(x)])
                w[fkey] = abs(float(ics.mean())) if len(ics) else 0.0
            return w

        # ── HVETO: H 确认剪除 (SPEC.3.2 r3 #4) ────────────────────
        def _apply_hveto(self, T) -> None:
            """周末信号日: frozen 因子在 (上一信号日, T] 内新确认 H 型摆动点
            (confirmed_at ∈ 窗口, PIT) → 剔除出共识因子集。反转持仓语义 =
            回归完成获利了结; RGM 动量相位语义 = 拥挤到顶逃顶。"""
            if self._last_signal_date is None or not self._frozen_factors:
                return
            pv = self._pivots
            mask = ((pv["kind"] == "H")
                    & (pv["confirmed_at"] > self._last_signal_date)
                    & (pv["confirmed_at"] <= T))
            vetoed = set(pv.loc[mask, "factor"]) & set(self._frozen_factors)
            for f in vetoed:
                self._frozen_factors.pop(f, None)

        def _build_consensus(self, date, factors: dict, weights: dict,
                             mode: str = "monthly"):
            """MKTZ 全市场 zscore 共识 (IC 加权), hs300 成分过滤 + ST/退市过滤.
            与 R12 _build_consensus(consensus_mode=mkt_zscore, ic_weighted) 同款."""
            ranks_dict = {}
            for fkey in factors:
                fp = _get_weekly_factor(fkey) if mode == "weekly" else self._fp.get(fkey)
                if fp is None or date not in fp.index:
                    continue
                row = fp.loc[date].dropna()
                sd = float(row.std())
                ranks_dict[fkey] = (row - row.mean()) / sd if sd > 1e-12 else row * 0.0
            if not ranks_dict:
                return None

            ranks_df = pd.DataFrame(ranks_dict)
            w_ser = pd.Series({f: weights.get(f, 0.0) for f in ranks_df.columns})
            weighted_sum = ranks_df.mul(w_ser).sum(axis=1)
            weight_total = ranks_df.notna().astype(float).mul(w_ser).sum(axis=1)
            # 个股共识覆盖门 (R12 同款 max(3, K//3)); FSR 的 EV/CUMIC 场景 K_eff
            # 可能 <3, cap 在实际因子数 (K15 满额时 =5, 与 R12 行为完全一致)
            min_factors = min(max(3, len(factors) // 3), len(factors))
            factor_count = ranks_df.notna().sum(axis=1)
            eligible = (weight_total > 0) & (factor_count >= min_factors)
            consensus = (weighted_sum / weight_total).where(eligible)

            mem = self._mem_weekly if mode == "weekly" else self._mem
            if date in mem.index:
                mem_row = mem.loc[date]
            else:
                earlier = mem.index[mem.index <= date]
                if len(earlier) == 0:
                    return None
                mem_row = mem.loc[earlier[-1]]
            csi300 = set(mem_row[mem_row == 1.0].index)
            consensus_csi = consensus.reindex(
                consensus.index.intersection(csi300)).dropna()
            if consensus_csi.empty:
                return None
            if self._st is not None:
                st_date = self._st.index[self._st.index <= date]
                if len(st_date):
                    st_row = self._st.loc[st_date[-1]]
                    st_stocks = set(st_row[st_row == 1.0].index)
                    consensus_csi = consensus_csi.drop(
                        consensus_csi.index.intersection(st_stocks))
            if self._close is not None and date in self._close.index:
                close_row = self._close.loc[date]
                delisted = set(close_row[close_row.isna()].index)
                consensus_csi = consensus_csi.drop(
                    consensus_csi.index.intersection(delisted))
            return consensus_csi if not consensus_csi.empty else None

        # ── 执行 helpers (T+1 close 递延) ─────────────────────────
        def _execute_target(self, context, bar_dict, target: dict) -> None:
            tset = set(target.keys())
            for obid in list(context.portfolio.positions.keys()):
                if obid not in tset:
                    order_target_percent(obid, 0.0)
            for obid, w in target.items():
                order_target_percent(obid, w)

        def _execute_swap(self, context, bar_dict, swap: tuple) -> None:
            sell, buy_w = swap
            for obid in sell:
                order_target_percent(obid, 0.0)
            for obid, w in buy_w.items():
                order_target_percent(obid, w)

        # ── handle_bar ───────────────────────────────────────────
        def handle_bar(self, context, bar_dict) -> None:
            trade_date = pd.Timestamp(context.now).normalize()

            # T+1 close: 前一信号 bar 的决策在今日 close 成交
            if self._pending_target is not None:
                self._execute_target(context, bar_dict, self._pending_target)
                self._pending_target = None
            elif self._pending_swap is not None:
                self._execute_swap(context, bar_dict, self._pending_swap)
                self._pending_swap = None

            if trade_date in self._rebal_set:
                if context.last_rebal == trade_date:
                    return
                context.last_rebal = trade_date
            elif trade_date in self._week_set and self._frozen_factors:
                if getattr(context, "last_weekly", None) == trade_date:
                    return
                context.last_weekly = trade_date
                if _hveto:
                    self._apply_hveto(trade_date)
                    self._last_signal_date = trade_date
                    if not self._frozen_factors:
                        return  # 全部被 veto → 本周不微调, 持仓待下月末重置
                self._weekly_adjust(context, bar_dict, trade_date)
                return
            else:
                return

            T_idx = self._me_idx.get(trade_date)
            if T_idx is None:
                return

            # 1-2. swing 打分 + top-K
            selected = self.select_factors(T_idx)
            # r4 分数软门 (SPEC.3.2 score_gate): 门内掐尖, 不足 K15 按 K_eff/K
            # 比例降仓留现金 (软门, 区别于 EV 事件硬门的全额参与度损失)
            self._gate_scale = 1.0
            if _gate is not None and selected:
                selected = {f: s for f, s in selected.items() if s >= _gate}
                self._gate_scale = len(selected) / _k
            if not selected:
                # EV 空仓语义 (SPEC.4.4 #6): 无极端下跌摆动候选 → 清仓至下一信号日;
                # XS/HY 打分面板未就绪 (warm-up) → 同样不持仓
                self._frozen_factors = {}
                self._cur_holdings = set()
                if context.portfolio.positions:
                    self._pending_target = {}
                return

            _entry = {
                "month_end": trade_date.strftime("%Y-%m-%d"),
                "top_k": _json.dumps(list(selected.keys())),
                "top_k_score": _json.dumps(
                    {f: round(v, 4) for f, v in selected.items()}),
            }
            if _mech == "RGM" and self._regime_log:
                _entry["phase"] = self._regime_log[-1]["phase"]
                _entry["frac_down"] = self._regime_log[-1]["frac_down"]
            _Cls._factor_log.append(_entry)

            # 3-4. IC 加权 MKTZ 共识 + hs300 过滤
            weights_ic = self._consensus_weights(T_idx, selected)
            consensus_csi = self._build_consensus(self._me[T_idx], selected, weights_ic)
            if consensus_csi is None:
                return

            self._frozen_factors = selected
            self._frozen_ic_weights = weights_ic

            # 4.5 可交易预过滤
            tradable_pool = set(self.filter_tradable(consensus_csi.index.tolist()))
            consensus_csi = consensus_csi.loc[consensus_csi.index.isin(tradable_pool)]
            if consensus_csi.empty:
                return

            # 5. Top-N (BM 月度缓冲带: 在位且未跌出 buffer_mult×N 区不强制调出)
            if self._cur_holdings:
                entry = list(consensus_csi.nlargest(_n).index)
                keep_zone = set(consensus_csi.nlargest(int(_n * _buffer_mult)).index)
                kept = [s for s in entry if s in self._cur_holdings] \
                    + [s for s in self._cur_holdings
                       if s in keep_zone and s not in entry]
                fill = [s for s in entry if s not in kept]
                target = (kept + fill)[:_n]
                top_n = consensus_csi.reindex(target).dropna()
            else:
                top_n = consensus_csi.nlargest(_n)
            tradable = top_n.index.tolist()
            if not tradable:
                return

            # 6. SW 得分加权 (负共识分截断为 0, 与 R12 同款); gate 降仓月 × K_eff/K
            scale = getattr(self, "_gate_scale", 1.0)
            if len(tradable) > 1:
                raw_w = {s: max(float(top_n[s]), 0.0) for s in tradable}
                total = sum(raw_w.values())
                if total > 0:
                    weights = {s: v / total * scale for s, v in raw_w.items()}
                else:
                    weights = {s: scale / len(tradable) for s in tradable}
            else:
                weights = {s: scale for s in tradable}

            self._cur_holdings = set(tradable)
            self._pending_target = weights
            self._last_signal_date = trade_date  # HVETO 窗口左端复位

        # ── W10 周度缓冲带微调 (frozen 因子共识, 不重新打分) ──────
        def _buffer_band_swap(self, consensus, cap_pct: float):
            held = self._cur_holdings
            if not held:
                return None
            entry = set(consensus.nlargest(_n).index)
            exit_keep = set(consensus.nlargest(int(_n * _buffer_mult)).index)
            drop_cand = [s for s in held if s in consensus.index and s not in exit_keep]
            drop_cand += [s for s in held if s not in consensus.index]
            add_cand = [s for s in entry if s not in held]
            if not drop_cand or not add_cand:
                return None
            k_max = max(1, int(_n * cap_pct))
            drop_rank = {s: consensus.get(s, -1.0) for s in drop_cand}
            drop = sorted(drop_cand, key=lambda s: drop_rank[s])[:k_max]
            add = sorted(add_cand, key=lambda s: consensus[s], reverse=True)[:len(drop)]
            if not add:
                return None
            sell = self.filter_tradable([s for s in drop if s in held]) if drop else []
            buy = self.filter_tradable(add) if add else []
            n_swap = min(len(sell), len(buy))
            if n_swap == 0:
                return None
            sell, buy = sell[:n_swap], buy[:n_swap]
            # 微调调入权重: SW 按 consensus score 加权分配腾出仓位 (R12 v0.7.0 口径);
            # gate 降仓月 freed 同比例缩放
            freed = n_swap / _n * getattr(self, "_gate_scale", 1.0)
            raw = {b: max(float(consensus.get(b, 0.0)), 0.0) for b in buy}
            tot = sum(raw.values())
            if tot > 1e-12:
                buy_w = {b: freed * raw[b] / tot for b in buy}
            else:
                buy_w = {b: 1.0 / _n for b in buy}
            return sell, buy_w

        def _weekly_adjust(self, context, bar_dict, trade_date) -> None:
            consensus = self._build_consensus(
                trade_date, self._frozen_factors,
                getattr(self, "_frozen_ic_weights", {}), mode="weekly")
            if consensus is None:
                return
            swap = self._buffer_band_swap(consensus, _n_pct)
            if swap is None:
                return
            self._pending_swap = swap
            for obid in swap[0]:
                self._cur_holdings.discard(obid)
            for obid in swap[1]:
                self._cur_holdings.add(obid)

    _Cls.__name__ = _Cls.__qualname__ = code
    return _Cls


# ══════════════════════════════════════════════════════════════════════
#  r1 消融矩阵: 4 价格序列 × 3 机制 = 12 类 (SPEC.8)
#  共享: hs300 / W20 / K15 / N30 / LB12 / MKTZ / CSN / IC加权 / SW / BM1.5 / W10
# ══════════════════════════════════════════════════════════════════════

_SERIES_TAGS = [("EXNAV", "exnav"), ("RAWNAV", "rawnav"),
                ("CUMIC", "cumic"), ("ICMA", "icma")]
_MECH_TAGS = ["XS", "EV", "HY"]

_FSR_GRID = []
for _s_tag, _s_kind in _SERIES_TAGS:
    for _m_tag in _MECH_TAGS:
        _code = f"FSR_300_{_s_tag}_{_m_tag}_K15_W20"
        _FSR_GRID.append((_code, _s_kind, _m_tag))

for _fsr_code, _fsr_series, _fsr_mech in _FSR_GRID:
    globals()[_fsr_code] = _make_fsr_cls(
        _fsr_code, _fsr_code,
        f"RWPD摆动反转 {_fsr_series}序列/{_fsr_mech}机制 hs300 K15 W20",
        price_series=_fsr_series, mechanism=_fsr_mech)
# 主类 (SPEC header) = FSR_300_EXNAV_XS_K15_W20 (registry 扫全部类, 不做别名)


# ══════════════════════════════════════════════════════════════════════
#  r2 参数网格 (SPEC.8 v0.2.0): {RAWNAV, EXNAV} × XS 固定,
#  W{10,20,40} × K{5,10,15} = 18 类; K15_W20 两个与 r1 重叠 (上方已定义, 跳过)
# ══════════════════════════════════════════════════════════════════════

for _s_tag, _s_kind in [("RAWNAV", "rawnav"), ("EXNAV", "exnav")]:
    for _k_val in (5, 10, 15):
        for _w_val in (10, 20, 40):
            _code = f"FSR_300_{_s_tag}_XS_K{_k_val}_W{_w_val}"
            if _code in globals():
                continue  # r1 重叠配置 (K15_W20)
            globals()[_code] = _make_fsr_cls(
                _code, _code,
                f"RWPD摆动反转 {_s_kind}序列/XS机制 hs300 K{_k_val} W{_w_val} (r2网格)",
                price_series=_s_kind, mechanism="XS", k=_k_val, w=_w_val)


# ══════════════════════════════════════════════════════════════════════
#  r3 单一策略增强 (SPEC.8 v0.3.0): 基座 XS/K15/W20, 7 类
#  SWWT = swing 加权共识 (#1) / HVETO = H 确认剪除 (#4) /
#  SWHV = 两者组合 / RGM = 相位硬切换 + 动量相位 H veto (#5)
# ══════════════════════════════════════════════════════════════════════

for _s_tag, _s_kind in [("RAWNAV", "rawnav"), ("EXNAV", "exnav")]:
    globals()[f"FSR_300_{_s_tag}_XS_K15_W20_SWWT"] = _make_fsr_cls(
        f"FSR_300_{_s_tag}_XS_K15_W20_SWWT", f"FSR_300_{_s_tag}_XS_K15_W20_SWWT",
        f"摆动反转 {_s_kind}/XS + swing加权共识 (反转信念贯穿权重层)",
        price_series=_s_kind, mechanism="XS",
        consensus_weighting="swing", round_tag="r3")
    globals()[f"FSR_300_{_s_tag}_XS_K15_W20_HVETO"] = _make_fsr_cls(
        f"FSR_300_{_s_tag}_XS_K15_W20_HVETO", f"FSR_300_{_s_tag}_XS_K15_W20_HVETO",
        f"摆动反转 {_s_kind}/XS + H确认剪除 (回归完成获利了结)",
        price_series=_s_kind, mechanism="XS", hveto=True, round_tag="r3")
    globals()[f"FSR_300_{_s_tag}_RGM_K15_W20"] = _make_fsr_cls(
        f"FSR_300_{_s_tag}_RGM_K15_W20", f"FSR_300_{_s_tag}_RGM_K15_W20",
        f"动量-反转相位硬切换 {_s_kind} (frac_down>=0.5反转/否则ICCALMAR动量+Hveto)",
        price_series=_s_kind, mechanism="RGM", hveto=True, round_tag="r3")

globals()["FSR_300_RAWNAV_XS_K15_W20_SWHV"] = _make_fsr_cls(
    "FSR_300_RAWNAV_XS_K15_W20_SWHV", "FSR_300_RAWNAV_XS_K15_W20_SWHV",
    "摆动反转 rawnav/XS + swing加权 + H确认剪除 (增强正交性检验)",
    price_series="rawnav", mechanism="XS",
    consensus_weighting="swing", hveto=True, round_tag="r3")


# ══════════════════════════════════════════════════════════════════════
#  r4 结构修复 + 稳健性 (SPEC.8 v0.4.0): 8 类
#  WH10 = H/L 分离 (W_H=10, veto 及时化) / GATE = 分数软门 0.5 (掐尖失真修复)
#  W10/W40 = 终局配置 W 邻域方向稳定性微扰
# ══════════════════════════════════════════════════════════════════════

_R4_DEFS = [
    ("FSR_300_RAWNAV_XS_K15_W20_HVETO_WH10",
     dict(price_series="rawnav", mechanism="XS", hveto=True, w_h=10),
     "路线A + H/L分离 (W_H=10 veto及时化)"),
    ("FSR_300_RAWNAV_XS_K15_W20_HVETO_GATE",
     dict(price_series="rawnav", mechanism="XS", hveto=True, score_gate=0.5),
     "路线A + 分数软门0.5 (掐尖失真修复, 不足降仓)"),
    ("FSR_300_RAWNAV_XS_K15_W20_HVETO_WH10_GATE",
     dict(price_series="rawnav", mechanism="XS", hveto=True, w_h=10, score_gate=0.5),
     "路线A + WH10 + GATE 叠加 (正交性)"),
    ("FSR_300_EXNAV_RGM_K15_W20_WH10",
     dict(price_series="exnav", mechanism="RGM", hveto=True, w_h=10),
     "路线B + H/L分离 (动量相位veto及时化)"),
    ("FSR_300_RAWNAV_XS_K15_W10_HVETO",
     dict(price_series="rawnav", mechanism="XS", hveto=True, w=10),
     "路线A @ W10 (稳健性微扰)"),
    ("FSR_300_RAWNAV_XS_K15_W40_HVETO",
     dict(price_series="rawnav", mechanism="XS", hveto=True, w=40),
     "路线A @ W40 (稳健性微扰)"),
    ("FSR_300_EXNAV_RGM_K15_W10",
     dict(price_series="exnav", mechanism="RGM", hveto=True, w=10),
     "路线B @ W10 (稳健性微扰)"),
    ("FSR_300_EXNAV_RGM_K15_W40",
     dict(price_series="exnav", mechanism="RGM", hveto=True, w=40),
     "路线B @ W40 (稳健性微扰)"),
]
for _r4_code, _r4_kw, _r4_desc in _R4_DEFS:
    globals()[_r4_code] = _make_fsr_cls(
        _r4_code, _r4_code, _r4_desc, round_tag="r4", **_r4_kw)


# ══════════════════════════════════════════════════════════════════════
#  r5 三信号融合 (SPEC.8 v0.5.0): ICCALMAR + RAWNAV_swing + EXNAV_swing
#  因子层融合 → IC 加权个股共识 → W10 周度微调 (框架默认)
# ══════════════════════════════════════════════════════════════════════

for _tri_tag, _tri_r in [("VOTE2", "vote2"), ("UNION", "union")]:
    _code = f"FSR_300_TRI_{_tri_tag}_K15_W20"
    globals()[_code] = _make_fsr_cls(
        _code, _code,
        f"三信号融合 {_tri_r} (ICCALMAR动量+RAWNAV/EXNAV摆动反转) + IC加权共识 + W10",
        price_series="exnav", mechanism="TRI", tri_rule=_tri_r, round_tag="r5")


# ══════════════════════════════════════════════════════════════════════
#  r6 全因子池 TRI (SPEC.8 v0.6.0 实验变体): r5 参数 + 597 全因子池
#  策略参数完全沿用 r5 (K15, W20, TRI vote2/union), 仅因子池从 ai43 → all
# ══════════════════════════════════════════════════════════════════════

for _tri_tag, _tri_r in [("VOTE2", "vote2"), ("UNION", "union")]:
    _code = f"FSR_300_TRI_{_tri_tag}_K15_W20_R6"
    globals()[_code] = _make_fsr_cls(
        _code, _code,
        f"三信号融合 {_tri_r} (全因子池 r6) + IC加权共识 + W10",
        price_series="exnav", mechanism="TRI", tri_rule=_tri_r,
        round_tag="r6", pool_tag="all597")
