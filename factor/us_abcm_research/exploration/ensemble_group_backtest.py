#!/usr/bin/env python3
"""5 seed alpha 头均值作为因子值 → 全期 20 分组回测 + 纳指基准 + 逐年风险收益表。

与 `train_r1.py` 内 SPEC 锁定的 2019 单 seed 分组诊断
(`_simulate_logcap_group_mode`) 的关系:

- **沿用它的全部口径**: 每 step 个交易日出信号 (hold_short=5 / hold_long=10);
  T0 出信号、**T+1 收盘建仓** (`entry = signal + 1`, P13); 持有区间收盘到收盘;
  组内等权; 费率按 turnover 事件扣 **单边 0.0015** (P13, 含印花税、买卖对称);
  多头 = 得分最高组 G20, 空头 = 最低组 G01。
- **不复用那个函数本身**: 它硬锁 `year == FIRST_MODEL_YEAR` 且只接受单 seed,
  是 SPEC 定义的 2019 诊断产物。本脚本要的是 5 seed 均值 + 2019-2026 连续全期,
  属于另一个交付物, 故独立实现而不去改动 SPEC 锁定的代码路径。

因子值 = 各年该年模型的 `alpha_pred` 在 5 个 seed 上取均值 (walk-forward:
每年用当年模型的 serving 输出, 跨年拼接成连续序列)。

用法:
    python ensemble_group_backtest.py --output-dir <dir> [--modes hold_short,hold_long]
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
# SPEC 0.5.0: 评估脚本按 round 切换 (环境变量 US_ABCM_ROUND, 缺省 r3 保持既有行为)。
#   r3 = 0.4.x 宽域 (可建模池全体), 变体 *_r3_ohlcv_ohlc4_ex_atri
#   r4 = 0.5.0 流动性域 (ADV252 ≥ $1M ∨ 前 80%), 变体 *_r4_ohlcv_ohlc4_liq1m
ROUND = os.environ.get("US_ABCM_ROUND", "r3")
VARIANT_SUFFIX = {"r3": "r3_ohlcv_ohlc4_ex_atri", "r4": "r4_ohlcv_ohlc4_liq1m"}[ROUND]
ROUND_DIR = REPO / f"factor/panyue/us_abcm_research/rounds/{ROUND}"
PACK_PATH = ROUND_DIR / f"cache/pack_us_abcm_weekly_{VARIANT_SUFFIX}.pt"
# 与 train_r1.py:73 一致 —— serving 落在 results/stage1_serving 下, 非 serving/
SERVING_ROOT = ROUND_DIR / f"results/stage1_serving/us_abcm_weekly_{VARIANT_SUFFIX}"
DAILY_SERVING_ROOT = ROUND_DIR / f"results/stage1_serving/us_abcm_daily_{VARIANT_SUFFIX}"
PREROLL_SERVING_ROOT = ROUND_DIR / "results/stage1_serving_preroll"

# SPEC 0.4.0: 5 -> 3 seed (用户 2026-09-04)
SEEDS = (990203, 3407, 1729)
YEARS = tuple(range(2020, 2027))   # 2019 是模型冷启动设定年, 不进回测 (用户 2026-09-04)
GROUP_COUNT = 20
SINGLE_SIDE_COST = 0.0015          # P13, 与 DIAGNOSTIC_SINGLE_SIDE_COST 一致
MODE_STEPS = {"hold_short": 5, "hold_long": 10}
LEG_SIZE = 30          # 多头/空头各固定持有 30 只 (用户 2026-09-04)
# SPEC 0.4.0: 剔除清单**清空**。原 6 只 (ASTI/CYRN/JE/SNMP/XTKG/ZSAN) 是 FMP 复权价
# 未调整拆股残留的尺度台阶, 属源缺陷; gild 链路下同类缺陷已在 **matrix 层**整链剔除
# (100 条: 复权价陈旧 8 + 未复权拆股 94), 池标志 gild_us_eq_stock_static_is_modelable
# 已把它们排除在 7,335 的可建模池之外, factor 侧不需要也不应该再维护第二份清单。
# ⚠ 该 matrix 层剔除**带前视信息** (SPEC 0.4.0 §9), 故本回测结果偏乐观。
EXCLUDE_SYMBOLS: tuple[str, ...] = ()
MDL_CLOSE = "gild_us_eq_stock_1d_close"
MDL_FACTOR = "gild_us_eq_stock_1d_adj_factor"
BENCH_MATRIX = "fmp_global_benchmark_dividend_adjusted_eod_1d_close"
BENCH_TICKER = "^IXIC"             # 纳斯达克综合指数 (股息调整口径, 与 close_adj 可比)
TRADING_DAYS = 252


# ── 因子值: 5 seed 均值 ────────────────────────────────────────
def load_ensemble_scores(years=YEARS, seeds=SEEDS, serving_root=None) -> tuple[pd.DataFrame, dict]:
    """逐年读各 seed 的 serving score, 取均值, 跨年拼接。

    serving_root 缺省为当前 round 的 weekly 变体; daily 变体传 `DAILY_SERVING_ROOT`
    (round 由环境变量 US_ABCM_ROUND 决定, 见文件头)。"""
    root = Path(serving_root) if serving_root is not None else SERVING_ROOT
    frames, meta = [], {}
    for year in years:
        per_seed = []
        for seed in seeds:
            p = root / str(year) / f"seed_{seed}_score.parquet"
            if not p.is_file():
                raise SystemExit(f"缺 serving score: {p}\n先跑 train_r1.py infer --years {years[0]}-{years[-1]}")
            per_seed.append(pd.read_parquet(p))
        base = per_seed[0]
        for f in per_seed[1:]:
            if not f.index.equals(base.index) or not f.columns.equals(base.columns):
                raise SystemExit(f"{year} 各 seed 的 score 轴不一致")
        # nanmean: 某 seed 在个别 (日, 标的) 上为 NaN 时不拖累整格
        stack = np.stack([f.to_numpy(dtype="float64") for f in per_seed])
        with np.errstate(invalid="ignore"):
            mean = np.nanmean(stack, axis=0)
        n_ok = np.isfinite(stack).sum(axis=0)
        mean[n_ok == 0] = np.nan
        meta[year] = {
            "dates": len(base.index),
            "symbols": len(base.columns),
            "full_seed_cells": int((n_ok == len(seeds)).sum()),
            "partial_seed_cells": int(((n_ok > 0) & (n_ok < len(seeds))).sum()),
            "empty_cells": int((n_ok == 0).sum()),
        }
        frames.append(pd.DataFrame(mean, index=base.index, columns=base.columns))
    out = pd.concat(frames).sort_index()
    if out.index.has_duplicates:
        raise SystemExit("拼接后日期轴有重复")
    return out, meta


# ── 20 分组模拟 (口径见模块 docstring) ─────────────────────────
def simulate(scores: pd.DataFrame, dates: pd.DatetimeIndex,
             symbols: np.ndarray, close: np.ndarray, *, step: int) -> dict:
    score_dates = pd.DatetimeIndex(pd.to_datetime(scores.index)).normalize()
    pos_all = dates.get_indexer(score_dates)
    if np.any(pos_all < 0):
        raise SystemExit("score 日期不在 pack session 轴上")

    signal_pos = pos_all[::step]
    signal_pos = signal_pos[signal_pos + 1 < len(dates)]
    entry_pos = signal_pos + 1
    exit_pos = np.r_[entry_pos[1:], len(dates) - 1]
    keep = exit_pos > entry_pos
    signal_pos, entry_pos, exit_pos = signal_pos[keep], entry_pos[keep], exit_pos[keep]

    n_per = len(entry_pos)
    executed = np.zeros((n_per, GROUP_COUNT, len(symbols)))
    sizes, elig = [], []
    for i, (sp, ep, xp) in enumerate(zip(signal_pos, entry_pos, exit_pos, strict=True)):
        s = scores.loc[dates[sp]].to_numpy(dtype="float64")
        ok = np.isfinite(s) & np.isfinite(close[ep]) & (close[ep] > 0)
        idx = np.flatnonzero(ok)
        elig.append(len(idx))
        if len(idx) < GROUP_COUNT:
            sizes.append([0] * GROUP_COUNT)
            continue
        order = idx[np.argsort(s[idx], kind="stable")]          # 升序: G01 最低分
        parts = np.array_split(order, GROUP_COUNT)
        sizes.append([len(p) for p in parts])
        for g, members in enumerate(parts):
            if len(members):
                executed[i, g, members] = 1.0 / len(members)     # 组内等权

    # ── 固定 30 只的多空腿 (与 20 组同一套建仓/持有/费率口径) ──
    leg_w = np.zeros((n_per, 2, len(symbols)))     # [:, 0]=空头(最低分), [:, 1]=多头(最高分)
    for i, (sp, ep) in enumerate(zip(signal_pos, entry_pos, strict=True)):
        sc = scores.loc[dates[sp]].to_numpy(dtype="float64")
        ok = np.isfinite(sc) & np.isfinite(close[ep]) & (close[ep] > 0)
        idx = np.flatnonzero(ok)
        if len(idx) < 2 * LEG_SIZE:
            continue
        order = idx[np.argsort(sc[idx], kind="stable")]
        leg_w[i, 0, order[:LEG_SIZE]] = 1.0 / LEG_SIZE
        leg_w[i, 1, order[-LEG_SIZE:]] = 1.0 / LEG_SIZE

    leg_gross = np.zeros((n_per, 2))
    leg_drift = []
    for i, (ep, xp) in enumerate(zip(entry_pos, exit_pos, strict=True)):
        w = leg_w[i]
        e, x = close[ep], close[xp]
        ratio = np.ones(len(symbols))
        pr = np.isfinite(e) & (e > 0) & np.isfinite(x) & (x > 0)
        ratio[pr] = x[pr] / e[pr]
        vals = w * ratio[None, :]
        gf = (1.0 - w.sum(axis=1)) + vals.sum(axis=1)
        leg_gross[i] = gf - 1.0
        leg_drift.append(vals / np.where(gf[:, None] > 0, gf[:, None], 1.0))
    leg_turn = np.zeros((n_per + 1, 2))
    leg_turn[0] = leg_w[0].sum(axis=1)
    for i in range(1, n_per):
        leg_turn[i] = np.abs(leg_w[i] - leg_drift[i - 1]).sum(axis=1)
    leg_turn[-1] = np.abs(leg_drift[-1]).sum(axis=1)
    leg_gross_ev = np.zeros_like(leg_turn); leg_gross_ev[1:] = leg_gross
    leg_net = leg_gross_ev - SINGLE_SIDE_COST * leg_turn

    gross = np.zeros((n_per, GROUP_COUNT))
    drifted = []
    for i, (ep, xp) in enumerate(zip(entry_pos, exit_pos, strict=True)):
        w = executed[i]
        e, x = close[ep], close[xp]
        ratio = np.ones(len(symbols))
        priced = np.isfinite(e) & (e > 0) & np.isfinite(x) & (x > 0)
        ratio[priced] = x[priced] / e[priced]
        vals = w * ratio[None, :]
        cash = 1.0 - w.sum(axis=1)
        gf = cash + vals.sum(axis=1)
        if np.any(~np.isfinite(gf)) or np.any(gf <= 0):
            raise SystemExit(f"第 {i} 段组合价值无效")
        gross[i] = gf - 1.0
        drifted.append(vals / gf[:, None])

    # turnover: 首期全额建仓, 中间为 |新权重 − 漂移后旧权重|, 末期全额清仓
    turn = np.zeros((n_per + 1, GROUP_COUNT))
    turn[0] = executed[0].sum(axis=1)
    for i in range(1, n_per):
        turn[i] = np.abs(executed[i] - drifted[i - 1]).sum(axis=1)
    turn[-1] = np.abs(drifted[-1]).sum(axis=1)

    gross_ev = np.zeros_like(turn)
    gross_ev[1:] = gross
    net = gross_ev - SINGLE_SIDE_COST * turn

    ev_dates = pd.DatetimeIndex([*dates[entry_pos], dates[exit_pos[-1]]])
    names = [f"G{i:02d}" for i in range(1, GROUP_COUNT + 1)]
    ret = pd.DataFrame(net, index=ev_dates, columns=names)
    ret.index.name = "event_date"

    long_, short_ = names[-1], names[0]
    ls = pd.DataFrame(index=ev_dates)
    ls["group_long"] = ret[long_]      # 整组 G20 (~N/20 只), 供与分组图对照
    ls["group_short"] = ret[short_]    # 整组 G01
    ls["long"] = leg_net[:, 1]         # 固定 30 只多头
    ls["short"] = leg_net[:, 0]        # 固定 30 只空头 (该组合自身净值, 非做空收益)
    # ★ 多空按**做空实现**计算, 不是简单收益差:
    #   资金一半做多、一半做空, 空头贡献 = -r_short。单期组合收益
    #   = 0.5*r_long + 0.5*(-r_short) = (r_long - r_short) / 2, 天然 > -100%,
    #   净值不会穿零。原写法直接把 (r_long - r_short) 当组合收益 cumprod,
    #   空头单期涨超 100% 时 1+r < 0, 净值穿零后累乘无意义 (实测出现终值 -0.123
    #   与 MaxDD -182.6% 这类不成立的数)。
    ls["long_short"] = 0.5 * ls["long"] - 0.5 * ls["short"]
    return {
        "group_returns": ret,
        "group_nav": (1.0 + ret).cumprod(),
        "ls_returns": ls,
        "ls_nav": (1.0 + ls).cumprod(),
        "turnover": pd.DataFrame(turn, index=ev_dates, columns=names),
        "leg_turnover": pd.DataFrame(leg_turn, index=ev_dates, columns=["short", "long"]),
        "leg_size": LEG_SIZE,
        "group_sizes": pd.DataFrame(sizes, index=ev_dates[:-1], columns=names),
        "eligible": pd.Series(elig, index=ev_dates[:-1], name="eligible"),
        "periods": n_per,
        "periods_per_year": TRADING_DAYS / step,
    }


# ── 指标 ───────────────────────────────────────────────────────
def max_drawdown(nav: pd.Series) -> float:
    return float((nav / nav.cummax() - 1.0).min())


def metrics(rets: pd.Series, ppy: float, bench: pd.Series | None = None) -> dict:
    r = rets.dropna()
    if r.empty:
        return {}
    nav = (1.0 + r).cumprod()
    n_years = len(r) / ppy
    total = float(nav.iloc[-1] - 1.0)
    ann = float(nav.iloc[-1] ** (1.0 / n_years) - 1.0) if n_years > 0 else float("nan")
    vol = float(r.std(ddof=1) * np.sqrt(ppy)) if len(r) > 1 else float("nan")
    out = {
        "total_return": total,
        "ann_return": ann,
        "ann_vol": vol,
        "sharpe": float(ann / vol) if vol and np.isfinite(vol) and vol > 0 else float("nan"),
        "max_drawdown": max_drawdown(nav),
        "win_rate": float((r > 0).mean()),
        "periods": int(len(r)),
    }
    if bench is not None:
        b = bench.reindex(r.index).dropna()
        if not b.empty:
            bn = (1.0 + b).cumprod()
            by = len(b) / ppy
            b_ann = float(bn.iloc[-1] ** (1.0 / by) - 1.0) if by > 0 else float("nan")
            out["bench_ann_return"] = b_ann
            out["excess_ann_return"] = out["ann_return"] - b_ann
            out["bench_max_drawdown"] = max_drawdown(bn)
            common = r.index.intersection(b.index)
            if len(common) > 1:
                d = (r.reindex(common) - b.reindex(common)).dropna()
                te = float(d.std(ddof=1) * np.sqrt(ppy))
                out["tracking_error"] = te
                out["info_ratio"] = float(out["excess_ann_return"] / te) if te > 0 else float("nan")
    return out


def yearly_table(rets: pd.Series, ppy: float, bench: pd.Series) -> pd.DataFrame:
    # 索引统一为字符串 —— 混用 int 年份与 "全期" 会让 parquet 写入失败
    # (pyarrow 无法为 object 索引推断单一类型)
    rows = {}
    for year, grp in rets.groupby(rets.index.year):
        rows[str(year)] = metrics(grp, ppy, bench)
    rows["全期"] = metrics(rets, ppy, bench)
    out = pd.DataFrame(rows).T
    out.index.name = "period"
    return out


# ── 基准 ───────────────────────────────────────────────────────
def load_benchmark(event_dates: pd.DatetimeIndex) -> tuple[pd.Series, dict]:
    from quant_core.data.matrix import MatrixAdapter
    d = MatrixAdapter().get_matrix(BENCH_MATRIX)
    if isinstance(d.index, pd.MultiIndex):
        d.index = d.index.get_level_values("biz_date")
    s = d[BENCH_TICKER].sort_index().dropna()
    s.index = pd.DatetimeIndex(s.index).normalize()
    # 事件日对齐: 取事件日或其之前最近一个有值日 (基准轴可能短于池轴)
    aligned = s.reindex(event_dates, method="ffill")
    info = {
        "ticker": BENCH_TICKER, "matrix": BENCH_MATRIX,
        "bench_start": str(s.index[0].date()), "bench_end": str(s.index[-1].date()),
        "event_end": str(event_dates[-1].date()),
        "truncated": bool(event_dates[-1] > s.index[-1]),
        "ffill_events": int((~event_dates.isin(s.index)).sum()),
    }
    return aligned.pct_change(), info


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--modes", default="hold_short,hold_long")
    args = ap.parse_args()
    out = Path(args.output_dir); out.mkdir(parents=True, exist_ok=True)

    import torch
    pack = torch.load(PACK_PATH, map_location="cpu", weights_only=False)
    dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize()
    symbols = np.asarray(pack["symbols"]).astype(str)

    # ★ 价格源取自 **matrix 层现值**, 不用 pack["close_adj"] ——
    # 用户 2026-09-04 裁定"修 close_adj 的台阶, 训练和推理都不重跑, 先拿正确的
    # 复权价做回测"。pack 是推理前构建的, 其 close_adj 含拆股裸台阶 (根因: 清洗
    # 规则 R2 删掉 < $0.005 的 bar, 正是反向拆股事件验证所需的证据, 导致事件被
    # 否决、因子不生成台阶)。matrix 层修复后现算 `名义价 × 全收益因子`, 与
    # build_pack 的构造一致 (SPEC 0.3.37: 复权在消费层做)。
    # ⚠ 因子值 (score) 仍来自修复前的 pack 特征 —— 信号未重算, 只有**评估收益**
    # 用了修好的价格。这个不一致是裁定的直接结果, 报告中须显式声明。
    from quant_core.data.matrix import MatrixAdapter
    _a = MatrixAdapter()

    def _wide(name: str) -> pd.DataFrame:
        d = _a.get_matrix(name)
        if isinstance(d.index, pd.MultiIndex):
            d.index = d.index.get_level_values("biz_date")
        return d.sort_index()

    nom = _wide(MDL_CLOSE).reindex(index=dates, columns=symbols)
    fac = _wide(MDL_FACTOR).reindex(index=dates, columns=symbols)
    close = (nom.to_numpy(dtype="float64") * fac.to_numpy(dtype="float64"))
    stale = np.asarray(pack["close_adj"], dtype=np.float64)
    both = np.isfinite(close) & np.isfinite(stale) & (stale > 0)
    if both.any():
        dev = np.abs(close[both] / stale[both] - 1.0)
        print(f"价格源: matrix 现值 (vs pack 旧值: 共同有效 {both.sum():,} 格, "
              f"偏差>1% 的 {int((dev>0.01).sum()):,} 格, 最大 {dev.max():.4g})")

    scores, score_meta = load_ensemble_scores()
    if not pd.Index(scores.columns.astype(str)).equals(pd.Index(symbols)):
        raise SystemExit("score 与 pack 的 symbol 轴不一致")
    # 剔除标的: score 置 NaN 即退出 eligibility (保留列以维持与 close 的轴对齐)
    dropped = [s for s in EXCLUDE_SYMBOLS if s in scores.columns]
    scores[dropped] = np.nan
    print(f"剔除 {len(dropped)} 只异常标的: {dropped}")
    print(f"因子值: {scores.shape[0]} 日 × {scores.shape[1]} 标的  "
          f"({scores.index[0].date()} → {scores.index[-1].date()})")

    payload = {"score_meta": score_meta, "modes": {}}
    for mode in args.modes.split(","):
        mode = mode.strip()
        step = MODE_STEPS[mode]
        res = simulate(scores, dates, symbols, close, step=step)
        bench_ret, bench_info = load_benchmark(res["ls_nav"].index)
        ppy = res["periods_per_year"]

        grp_stats = pd.DataFrame({
            g: metrics(res["group_returns"][g], ppy) for g in res["group_returns"].columns
        }).T
        tables = {
            k: yearly_table(res["ls_returns"][k], ppy, bench_ret)
            for k in ("long", "short", "long_short", "group_long", "group_short")
        }
        bench_nav = (1.0 + bench_ret).cumprod()

        for name, obj in (("group_nav", res["group_nav"]), ("group_returns", res["group_returns"]),
                          ("ls_nav", res["ls_nav"]), ("ls_returns", res["ls_returns"]),
                          ("turnover", res["turnover"]), ("group_stats", grp_stats)):
            obj.to_parquet(out / f"{mode}__{name}.parquet")
        bench_nav.rename("bench_nav").to_frame().to_parquet(out / f"{mode}__bench_nav.parquet")
        for k, t in tables.items():
            t.to_parquet(out / f"{mode}__yearly_{k}.parquet")

        payload["modes"][mode] = {
            "step_days": step, "periods": res["periods"], "periods_per_year": ppy,
            "event_start": str(res["ls_nav"].index[0].date()),
            "event_end": str(res["ls_nav"].index[-1].date()),
            "benchmark": bench_info,
            "leg_size": res["leg_size"],
            "eligible_min": int(res["eligible"].min()),
            "eligible_median": int(res["eligible"].median()),
            "group_stats": json.loads(grp_stats.to_json(orient="index")),
            "yearly": {k: json.loads(t.to_json(orient="index")) for k, t in tables.items()},
            "final_nav": {k: float(v) for k, v in res["ls_nav"].iloc[-1].items()},
            "bench_final_nav": float(bench_nav.iloc[-1]),
        }
        print(f"\n[{mode}] step={step}d  {res['periods']} 期  "
              f"{res['ls_nav'].index[0].date()} → {res['ls_nav'].index[-1].date()}")
        for k in ("long", "short", "long_short", "group_long", "group_short"):
            m = tables[k].loc["全期"]
            print(f"  {k:<11} 年化 {m['ann_return']:+7.2%}  波动 {m['ann_vol']:6.2%}  "
                  f"Sharpe {m['sharpe']:+6.2f}  MaxDD {m['max_drawdown']:+7.2%}  "
                  f"终值 {res['ls_nav'][k].iloc[-1]:.3f}")
        print(f"  {'^IXIC':<11} 年化 {tables['long'].loc['全期','bench_ann_return']:+7.2%}"
              f"{'':>16}{'':>14}  MaxDD {tables['long'].loc['全期','bench_max_drawdown']:+7.2%}  "
              f"终值 {bench_nav.iloc[-1]:.3f}")

    (out / "summary.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n写出 {out}/summary.json 及各 mode 的 parquet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
