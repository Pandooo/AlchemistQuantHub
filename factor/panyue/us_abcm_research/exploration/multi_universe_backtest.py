#!/usr/bin/env python3
"""多域多策略: 7 个历史标的池 × 同一因子, 10 组 / 多头 Top20 / 20 日调仓, 各配本域基准。

用户 2026-09-05: "基于因子模型构建多域多策略, 核心是构建历史标的池 universe ... 每个 universe
从 20 年起, 分 10 组回测, 多头 Top20 构建 ... 若池有标准宽基指数则使用指数作为基准,
若没有则等权合成作为基准 ... 池定义规则可以从 arxiv 中找成熟研究结果"。

## 池定义 (成熟惯例 + 数据可得性)

| 池 | 规则 | PIT | 基准 |
|---|---|---|---|
| NASDAQ-100 | 当前 102 只 + 444 条进出事件回滚 | ✓ | `^XNDX` (全收益) |
| S&P 500 | 941 份历史成分快照, 取 `snapshot ≤ T` | ✓ | `^SP500TR` (全收益) |
| Russell 1000 (代理) | 池内**逐月**按市值取前 1000 | ✓ (市值逐日) | `^RUI` |
| TMT | R1000 代理 ∩ FMP sector ∈ {Technology, Communication Services} | ✗ 行业为当前快照 | `^SP500-45` (IT; CommSvc 无独立宽基) |
| 价值 | R1000 代理 ∩ EPS>0 ∩ E/P 前 30% | ✓ | `^RLV` |
| 成长 | R1000 代理 ∩ EPS>0 ∩ E/P 后 30% | ✓ | `^RLG` |
| 高分红 | R1000 代理 ∩ TTM 股息率>0 ∩ 前 30% | ✓ | 池内等权 (无长历史宽基指数) |

**依据**:
- Russell 方法论: R1000 = 美股市值前 1000; 官方年度重构, 本脚本逐月重构以降低与逐日市值面板的偏差。
- Fama-French (1992/1993) 用 B/M 的 30/40/30 断点划分价值/成长 (HML); 本仓库无账面价值,
  按同一断点用 **E/P (盈利收益率)** 代理 —— 负 EPS 无法定义 E/P, 按惯例剔除。
  arXiv 2605.20636 对"growth/technology vs defensive income/value"的 FF5+MOM 归因
  (HML beta −0.552) 印证价值/成长/收益三类是可分离的风格暴露。
- 高分红: S&P High Dividend / DJ Select Dividend 均为"按 TTM 股息率取前 N"; 无长历史指数
  (^SPDVDCC 2024-10 起, ^DJBGIPUP 2023-08 起), 故用池内等权作基准。
- 风格池全部建在 R1000 代理之内: 与 ^RLV / ^RLG 同域可比, 且避免风格池被微盘主导。

## 回测口径

沿用 `ensemble_group_backtest.simulate` (T0 出信号 T+1 收盘建仓, 单边千 1.5, 组内等权),
只改三个常量: `GROUP_COUNT=10`, `LEG_SIZE=20`, `step=20`。因子 = Stage-2 终版
(Stage-1 90% + 树 10% rank aggregation)。

用法:
    python multi_universe_backtest.py --output-dir <dir> [--score-parquet ...]
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ensemble_group_backtest as E  # noqa: E402
import index_domain_backtest as IDB  # noqa: E402
from gild_vs_fmp_backtest import _wide  # noqa: E402

SC = Path("/private/tmp/claude-501/-Volumes-panyue-ssd-Projects-AlchemistQuantHub/"
          "22161a57-763a-4e55-9efb-c615625f2bbd/scratchpad")
DEFAULT_SCORE = ("factor/panyue/us_abcm_research/rounds/r3/stage2_tree/"
                 "blend_s1_treev2_w10.parquet")
N_GROUPS, TOP_N, STEP = 10, 20, 20
R1000_N = 1000
STYLE_PCT = 0.30                 # Fama-French 30% 断点

UNIVERSES = {
    "ndx100": {"label": "NASDAQ-100", "bench": "^XNDX", "bench_label": "NASDAQ-100 全收益",
               "rule": "当前 102 只 + 444 条进出事件回滚重建 PIT 成分"},
    "sp500": {"label": "S&P 500", "bench": "^SP500TR", "bench_label": "S&P 500 全收益",
              "rule": "941 份历史成分快照, 取 snapshot ≤ T"},
    "r1000": {"label": "Russell 1000 (代理)", "bench": "^RUI", "bench_label": "Russell 1000",
              "rule": "池内逐月按市值取前 1000 (Russell 方法论, 官方年度重构→逐月)"},
    "tmt": {"label": "TMT", "bench": "^SP500-45", "bench_label": "S&P 500 IT 板块",
            "rule": "R1000 代理 ∩ FMP sector ∈ {Technology, Communication Services}; 行业为当前快照 (非 PIT)"},
    "value": {"label": "价值", "bench": "^RLV", "bench_label": "Russell 1000 Value",
              "rule": "R1000 代理 ∩ EPS>0 ∩ 盈利收益率 E/P 前 30% (Fama-French 30% 断点, B/M→E/P 代理)"},
    "growth": {"label": "成长", "bench": "^RLG", "bench_label": "Russell 1000 Growth",
               "rule": "R1000 代理 ∩ EPS>0 ∩ 盈利收益率 E/P 后 30% (同上断点)"},
    "highdiv": {"label": "高分红", "bench": None, "bench_label": "池内等权合成",
                "rule": "R1000 代理 ∩ TTM 股息率>0 ∩ 前 30% (S&P High Dividend / DJ Select Dividend 口径); 无长历史宽基指数"},
}


def monthly_topk_mask(panel: pd.DataFrame, k: int, dates: pd.DatetimeIndex) -> np.ndarray:
    """逐月末重构: 每月第一个交易日按上月末市值取前 k, 当月内保持。"""
    p = panel.reindex(index=dates)
    months = dates.to_period("M")
    mask = np.zeros(p.shape, dtype=bool)
    prev_last = None
    for m in months.unique():
        rows = np.flatnonzero(months == m)
        ref = prev_last if prev_last is not None else rows[0]
        v = p.iloc[ref].to_numpy(dtype="float64")
        ok = np.flatnonzero(np.isfinite(v))
        if len(ok) >= k:
            top = ok[np.argsort(v[ok])[::-1][:k]]
            mask[rows[:, None], top[None, :]] = True
        prev_last = rows[-1]
    return mask


def pct_mask(panel: pd.DataFrame, base: np.ndarray, dates: pd.DatetimeIndex,
             top: bool, pct: float) -> np.ndarray:
    """在 base 内按 panel 值逐月取前/后 pct 分位。"""
    p = panel.reindex(index=dates).to_numpy(dtype="float64")
    months = dates.to_period("M")
    mask = np.zeros(p.shape, dtype=bool)
    prev_last = None
    for m in months.unique():
        rows = np.flatnonzero(months == m)
        ref = prev_last if prev_last is not None else rows[0]
        v = np.where(base[ref], p[ref], np.nan)
        ok = np.flatnonzero(np.isfinite(v))
        if len(ok) < 50:
            prev_last = rows[-1]
            continue
        n = max(int(len(ok) * pct), 20)
        order = np.argsort(v[ok])
        pick = ok[order[::-1][:n]] if top else ok[order[:n]]
        mask[rows[:, None], pick[None, :]] = True
        prev_last = rows[-1]
    return mask


def _median_members(mask: np.ndarray, dates: pd.DatetimeIndex) -> int:
    """只在回测窗 (2020+) 内统计 —— pack 日期轴从 2006 起, 早期行天然为空会把中位压成 0。"""
    w = mask[dates >= pd.Timestamp("2020-01-01")]
    return int(np.median(w.sum(1))) if len(w) else 0


def build_masks(dates: pd.DatetimeIndex, symbols: np.ndarray) -> dict[str, tuple[np.ndarray, dict]]:
    mc = pd.read_parquet(SC / "panel_marketcap.parquet").reindex(columns=symbols)
    eps = pd.read_parquet(SC / "panel_epsttm.parquet").reindex(columns=symbols)
    dy = pd.read_parquet(SC / "panel_divyield.parquet").reindex(columns=symbols)
    sec = pd.read_parquet(SC / "chain_sector.parquet")
    close = _wide(E.MDL_CLOSE).reindex(index=dates, columns=symbols)

    out: dict[str, tuple[np.ndarray, dict]] = {}
    m_sp, a_sp = IDB.membership_mask(IDB.sp500_snapshots(), dates, symbols)
    m_nd, a_nd = IDB.membership_mask(IDB.ndx100_snapshots(), dates, symbols)
    out["sp500"] = (m_sp, a_sp)
    out["ndx100"] = (m_nd, a_nd)

    r1000 = monthly_topk_mask(mc, R1000_N, dates)
    out["r1000"] = (r1000, {"median_members_per_day": _median_members(r1000, dates)})

    tmt_cols = sec.index[sec.sector.isin(["Technology", "Communication Services"])]
    tmt_vec = np.isin(symbols, tmt_cols.to_numpy())
    tmt = r1000 & tmt_vec[None, :]
    out["tmt"] = (tmt, {"median_members_per_day": _median_members(tmt, dates),
                        "sector_source": "fmp profile snapshot (non-PIT)"})

    ep = (eps.reindex(index=dates) / close).where(eps.reindex(index=dates) > 0)
    val = pct_mask(ep, r1000, dates, top=True, pct=STYLE_PCT)
    gro = pct_mask(ep, r1000, dates, top=False, pct=STYLE_PCT)
    out["value"] = (val, {"median_members_per_day": _median_members(val, dates)})
    out["growth"] = (gro, {"median_members_per_day": _median_members(gro, dates)})

    dyp = dy.reindex(index=dates).where(dy.reindex(index=dates) > 0)
    hd = pct_mask(dyp, r1000, dates, top=True, pct=STYLE_PCT)
    out["highdiv"] = (hd, {"median_members_per_day": _median_members(hd, dates)})
    return out


def stats(nav: pd.Series, ret: pd.Series, ppy: float) -> dict:
    ret = ret.dropna()
    return {
        "total_return": float(nav.iloc[-1] - 1.0),
        "ann_return": float(nav.iloc[-1] ** (ppy / max(len(ret), 1)) - 1.0) if nav.iloc[-1] > 0 else float("nan"),
        "ann_vol": float(ret.std() * np.sqrt(ppy)),
        "sharpe": float(ret.mean() / ret.std() * np.sqrt(ppy)) if ret.std() > 0 else float("nan"),
        "max_drawdown": float((nav / nav.cummax() - 1.0).min()),
        "win_rate": float((ret > 0).mean()),
    }


def main() -> int:
    warnings.filterwarnings("ignore")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--score-parquet", default=DEFAULT_SCORE)
    ap.add_argument("--score-desc", default=None, help="报告 lede 用的因子描述 (写入 config.score_desc)")
    args = ap.parse_args()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    import torch

    E.GROUP_COUNT, E.LEG_SIZE = N_GROUPS, TOP_N
    pack = torch.load(E.PACK_PATH, map_location="cpu", weights_only=False)
    dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize()
    symbols = np.asarray(pack["symbols"]).astype(str)
    close = (_wide(E.MDL_CLOSE).reindex(index=dates, columns=symbols).to_numpy(dtype="float64")
             * _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols).to_numpy(dtype="float64"))
    scores = pd.read_parquet(args.score_parquet)
    scores.index = pd.DatetimeIndex(pd.to_datetime(scores.index)).normalize()
    scores = scores.reindex(columns=symbols)

    score_dates = pd.DatetimeIndex(scores.index)
    sig = dates.get_indexer(score_dates)[::STEP]
    sig = sig[sig + 1 < len(dates)]
    ent = sig + 1
    ext = np.r_[ent[1:], len(dates) - 1]
    keep = ext > ent
    sig, ent, ext = sig[keep], ent[keep], ext[keep]

    masks = build_masks(dates, symbols)
    payload = {"config": {"n_groups": N_GROUPS, "top_n": TOP_N, "step": STEP,
                          "score": args.score_parquet, "style_pct": STYLE_PCT,
                          "score_desc": args.score_desc},
               "universes": {}}
    for key, cfg in UNIVERSES.items():
        mask, audit = masks[key]
        used = scores.where(pd.DataFrame(mask, index=dates, columns=symbols)
                            .reindex(index=scores.index).to_numpy())
        res = E.simulate(used, dates, symbols, close, step=STEP)
        ppy = res["periods_per_year"]
        ev = res["ls_nav"].index
        eqw_ret = IDB.equal_weight_returns(mask, close, dates, ent, ext, sig)
        eqw_nav = (1.0 + eqw_ret).cumprod()
        if cfg["bench"]:
            b_ret, b_info = IDB.index_returns(cfg["bench"], ev)
            b_nav = (1.0 + b_ret.fillna(0.0)).cumprod()
        else:
            b_nav = eqw_nav.reindex(ev, method="ffill").fillna(1.0)
            b_ret = b_nav.pct_change()
            b_info = {"ticker": "EQW", "note": "池内等权买入持有, 不计费"}
        long_nav, long_ret = res["ls_nav"]["long"], res["ls_returns"]["long"]
        rel = (1.0 + long_ret.fillna(0.0)).cumprod() / b_nav.reindex(long_nav.index).ffill()
        yearly = {}
        for y, g in long_ret.groupby(long_ret.index.year):
            n = (1.0 + g).cumprod(); b = b_ret.reindex(g.index).fillna(0.0)
            yearly[str(y)] = {"long": float(n.iloc[-1] - 1), "bench": float((1 + b).prod() - 1),
                              "excess": float(n.iloc[-1] - 1 - ((1 + b).prod() - 1)),
                              "max_drawdown": float((n / n.cummax() - 1).min())}
        entry = {
            **{k: cfg[k] for k in ("label", "bench", "bench_label", "rule")},
            "membership": audit, "eligible_median": float(res["eligible"].median()),
            "benchmark_info": b_info,
            "long": stats(long_nav, long_ret, ppy), "bench_stats": stats(b_nav, b_ret, ppy),
            "eqw_stats": stats(eqw_nav, eqw_ret, ppy),
            "yearly": yearly,
            "group_total_return": [float(res["group_nav"][c].iloc[-1] - 1) for c in res["group_nav"].columns],
        }
        payload["universes"][key] = entry
        frames = {"long_nav": long_nav, "bench_nav": b_nav.reindex(long_nav.index).ffill(),
                  "relative_nav": rel, "eqw_nav": eqw_nav.reindex(long_nav.index).ffill()}
        pd.DataFrame(frames).to_parquet(out_dir / f"{key}__nav.parquet")
        res["group_nav"].to_parquet(out_dir / f"{key}__group_nav.parquet")
        L, B = entry["long"], entry["bench_stats"]
        pos = sum(1 for r in yearly.values() if r["excess"] > 0)
        print(f"[{cfg['label']:<18}] 成分中位 {audit.get('median_members_per_day', '?'):>5}  "
              f"多头 {L['ann_return']:+7.2%} SR {L['sharpe']:.2f} DD {L['max_drawdown']:+.1%}  |  "
              f"基准 {B['ann_return']:+7.2%}  超额 {L['ann_return']-B['ann_return']:+7.2%}  正 {pos}/7")
    (out_dir / "multi_universe.json").write_bytes(
        json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
    print(f"\n写出 {out_dir}/multi_universe.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
