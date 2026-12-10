#!/usr/bin/env python3
"""FactorGCL r6 原版日/周线 (20/60) + 标准股票池 (非停牌+非ST+上市满365自然日) 纯聚源 P13 全四池回测与对比脚本。

严格遵循 dl-train §3 与用户规范:
  - 所有回测模式 (P21 / ME11y / ME20 / REAL20) 统一强制执行 min_listing_days=365 + exclude_st=True + exclude_suspended=True;
  - 并在进入回测前用 pack_gild_ipo365/base/member.npy (与 gild_cn_eq_stock_universe_1d_tradable_ipo365_member 同源) 对打分做显式掩码,
    确保历史对比基线 (如 base_w5 / r5_w5_l30_6ch) 在同一 365d 新股约束下公平对比;
  - 输出完整指标 JSON + 紧凑日频超额净值 JSON (供交互式 Artifact 看板)。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import types
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# 无头云端纯回测环境 (write_charts=False) 缺少 matplotlib 时提供最小占位, 避免 quant_core.factor.__init__ 顶层导入阻塞
if importlib.util.find_spec("matplotlib") is None:
    _mpl = types.ModuleType("matplotlib")
    _mpl.__path__ = []
    _mpl.use = lambda *a, **k: None
    _mpl.rcParams = {}
    sys.modules.setdefault("matplotlib", _mpl)
    for _sub in ("pyplot", "dates", "ticker", "cm", "colors", "gridspec", "patches", "font_manager"):
        _m = types.ModuleType(f"matplotlib.{_sub}")
        setattr(_mpl, _sub, _m)
        sys.modules.setdefault(f"matplotlib.{_sub}", _m)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_r5_pricing as E5  # noqa: E402
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest  # noqa: E402


def _log(msg: str) -> None:
    print(f"[eval-r6-ipo365 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _run_bt_ipo365(
    sc_df: pd.DataFrame,
    out_dir: Path,
    pool: str,
    mask: pd.DataFrame | None,
    loader,
    start_dt: str,
    constraints: str,
    rebalance_mode: str,
    rebalance_period: int,
    fuzzy: bool,
    include_yearly: bool = False,
) -> dict[str, Any]:
    """统一执行 min_listing_days=365 + exclude_st=True + exclude_suspended=True 的标准回测。"""
    if all((out_dir / fn).exists() for fn in ("long_nav.parquet", "summary.parquet", "group_summary.parquet", "long_short_returns.parquet")):
        return E5._extract_bt_metrics(out_dir, include_yearly=include_yearly)
    std_mode = "rank_pct" if constraints == "optimistic" else "none"
    params = FactorScoreBacktestParams(
        rebalance_mode=rebalance_mode,
        rebalance_period=rebalance_period,
        benchmark="equal_weight",
        n_groups=10,
        universe=pool,
        start=start_dt,
        end="2026-12-02",
        entry_lag=1,
        fuzzy_rebalance_start=fuzzy,
        direction="high",
        winsorize_sigma=None,
        standardize=std_mode,
        neutralize_industry=False,
        neutralize_size=False,
        min_listing_days=365,      # ★ 强制 365 自然日, 不论 optimistic 还是 realistic 一律执行!
        exclude_st=True,
        exclude_suspended=True,
        exclude_untradeable=True,
        long_methods=("group_top", "top30"),
        output_items=("summary", "group_summary", "long_nav", "long_short_returns", "long_method_summary", "ic_series"),
        write_processed_score=False,
        engine="lightbacktest",
        constraints=constraints,
    )
    run_score_backtest(
        sc_df,
        out_dir,
        params,
        target_universe=mask,
        data_loader=loader,
        write_charts=False,
    )
    return E5._extract_bt_metrics(out_dir, include_yearly=include_yearly)


def _rank_blend(panels: list[pd.DataFrame]) -> pd.DataFrame:
    idx = panels[0].index
    cols = panels[0].columns
    for p in panels[1:]:
        idx = idx.intersection(p.index)
        cols = cols.intersection(p.columns)
    aligned = [p.reindex(index=idx, columns=cols) for p in panels]
    ok = aligned[0].notna()
    for p in aligned[1:]:
        ok = ok & p.notna()
    return sum((1.0 / len(aligned)) * p.where(ok).rank(axis=1, pct=True) for p in aligned)


def _pick_idx(n: int, step: int = 2) -> list[int]:
    idx = list(range(0, n, step))
    if idx[-1] != n - 1:
        idx.append(n - 1)
    return idx


def _load_or_ensemble_panel(pq_ens: Path, col: str) -> pd.DataFrame | None:
    """优先读 oos_ensemble.parquet；若尚未收官集成但 55/55 种子已齐，则在内存做 5 种子等权秩均值（零写盘不干扰在跑 GPU 作业）。"""
    if pq_ens.exists():
        return E5._load_score_panel(pq_ens, col)
    preds_dir = pq_ens.parent
    splits = [f"y{y}" for y in range(2016, 2027)]
    seeds = [0, 1, 2, 3, 4]
    for sp in splits:
        for sd in seeds:
            if not (preds_dir / f"oos_{sp}_s{sd}.parquet").exists() or not (preds_dir / f"oos_{sp}_s{sd}.done.json").exists():
                return None
    _log(f"  [in-memory ensemble] {preds_dir.parent.name} 55/55 种子已齐, 内存集成 {col}...")
    frames = []
    for sp in splits:
        base_df = None
        acc = None
        for sd in seeds:
            df = pd.read_parquet(preds_dir / f"oos_{sp}_s{sd}.parquet", columns=["date", "symbol", col])
            rk = df.groupby("date", sort=False)[col].rank(pct=True).to_numpy(dtype=np.float64)
            if base_df is None:
                base_df = df[["date", "symbol"]].copy()
                acc = rk
            else:
                acc = acc + rk
        base_df[col] = (acc / float(len(seeds))).astype(np.float32)
        frames.append(base_df)
    ens_df = pd.concat(frames, ignore_index=True)
    ens_df["date"] = pd.to_datetime(ens_df["date"])
    return ens_df.pivot(index="date", columns="symbol", values=col).sort_index()


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL r6 原版日/周线标准股票池纯聚源 P13 回测")
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--only", default="", help="可选逗号分隔模型名过滤 (试回测用)")
    args = ap.parse_args()

    t0 = time.time()
    proj = Path("/lakebase/panyue/workspace/aqh/factor/panyue/factorgcl_research")
    rounds_root = proj / "rounds"
    pack_base = Path("/lakebase/panyue/private/dl_packs/gild_cn_eq_stock_1d_w5_ohlcv6_ipo365_st_v2/base")
    if not pack_base.exists():
        pack_base = Path("/lakebase/panyue/private/features/gild_cn_eq_stock_1d_w5_ohlcv6_ipo365_st_v2/base")
    bundle_path = proj / "cache/pack_gild/gild_bt_bundle.npz"
    out_dir = args.out_dir if args.out_dir is not None else (rounds_root / "r6_orig_eval")
    out_dir.mkdir(parents=True, exist_ok=True)
    only_set = {x.strip() for x in args.only.split(",") if x.strip()}

    base_loader, px_adj, masks_full = E5._build_gild_loader(bundle_path)

    # 加载标准股票池掩码 (非停牌 & 非ST [lc_specialtrade ∪ cs_riskalert] & 上市满365自然日)
    bmeta = json.loads((pack_base / "meta.json").read_text(encoding="utf-8"))
    b_dates = pd.to_datetime(bmeta["dates"])
    b_syms = list(bmeta["symbols"])
    ipo365_mask = pd.DataFrame(np.load(pack_base / "member.npy").astype(bool), index=b_dates, columns=b_syms)

    # 回测引擎内部 ST 矩阵同样并入 lc_specialtrade ∪ cs_riskalert (确保科创板 *ST 100% 剔除)
    is_st_path = pack_base / "is_st.npy"
    st_override: pd.DataFrame | None = None
    if is_st_path.exists():
        st_orig = base_loader("ricequant_cn_cs_st")
        st_new_2d = pd.DataFrame(np.load(is_st_path).astype(bool), index=b_dates, columns=b_syms)
        orig_biz = st_orig.index.get_level_values("biz_date")
        st_aligned = st_new_2d.reindex(index=orig_biz, columns=st_orig.columns, fill_value=False)
        st_aligned.index = st_orig.index
        st_override = ((st_orig.fillna(0.0) > 0.5) | st_aligned).astype(np.float64)
        _log(f"回测 ST 面板已并入 cs_riskalert: ST 标记格数 {int((st_orig.fillna(0.0) > 0.5).sum().sum()):,} → {int((st_override > 0.5).sum().sum()):,}")

    def loader(name: str) -> pd.DataFrame:
        if name == "ricequant_cn_cs_st" and st_override is not None:
            return st_override
        return base_loader(name)

    sources = [
        ("orig_d1_l20", rounds_root / "r6_orig_d1_l20/preds/oos_ensemble.parquet", "pred_20d"),
        ("orig_d1_l60", rounds_root / "r6_orig_d1_l60/preds/oos_ensemble.parquet", "pred_20d"),
        ("orig_w5_l20", rounds_root / "r6_orig_w5_l20/preds/oos_ensemble.parquet", "pred_20d"),
        ("orig_w5_l60", rounds_root / "r6_orig_w5_l60/preds/oos_ensemble.parquet", "pred_20d"),
        # 历史对照 (按同一 365d 新股 + 完整ST 掩码过滤, 公平对照!)
        ("r5_d1_l60_a158_p20", rounds_root / "r5_d1_l60_a158/preds/oos_ensemble.parquet", "pred_20d"),
        ("r5_w5_l30_6ch_p20", rounds_root / "r5_w5_l30_6ch/preds/oos_ensemble.parquet", "pred_20d"),
        ("r5_w5_l30_a158_p20", rounds_root / "r5_w5_l30_a158/preds/oos_ensemble.parquet", "pred_20d"),
    ]
    panels: dict[str, pd.DataFrame] = {}
    for name, pq, col in sources:
        if only_set and name not in only_set:
            continue
        pan = _load_or_ensemble_panel(pq, col)
        if pan is None:
            _log(f"跳过未完成源: {name} ({pq})")
            continue
        _log(f"已加载 {name} ({col}): shape={pan.shape}")
        panels[name] = pan

    ref_idx = panels["orig_d1_l60"].index
    ref_cols = panels["orig_d1_l60"].columns
    ipo365_aligned = ipo365_mask.reindex(index=ref_idx, columns=ref_cols, fill_value=False)

    # 强制用标准股票池 (非停牌+非ST+上市满365自然日) 掩码过滤所有候选因子打分
    for k in list(panels.keys()):
        panels[k] = panels[k].reindex(index=ref_idx, columns=ref_cols).where(ipo365_aligned)

    # 额外合成: 原版日+周 (60d+20w, 60d+60w, 四原版合体)
    if all(k in panels for k in ("orig_d1_l60", "orig_w5_l20")):
        panels["orig_d60_w20"] = _rank_blend([panels["orig_d1_l60"], panels["orig_w5_l20"]])
    if all(k in panels for k in ("orig_d1_l60", "orig_w5_l60")):
        panels["orig_d60_w60"] = _rank_blend([panels["orig_d1_l60"], panels["orig_w5_l60"]])
    if all(k in panels for k in ("orig_d1_l60", "orig_w5_l20", "orig_w5_l60")):
        panels["orig_d60_w20_w60"] = _rank_blend([panels["orig_d1_l60"], panels["orig_w5_l20"], panels["orig_w5_l60"]])

    masks = {
        pool: (
            (m.reindex(index=ref_idx, columns=ref_cols, fill_value=False) & ipo365_aligned)
            if m is not None
            else ipo365_aligned
        )
        for pool, m in masks_full.items()
    }
    pools = ("all_market", "hs300", "csi500", "csi1000")
    ret_20d = (px_adj.shift(-21) / px_adj.shift(-1) - 1.0).reindex(index=ref_idx, columns=ref_cols)
    eval_models = list(panels.keys())

    _log("1/2 计算四池 20d RankIC / ICIR (均在 IPO>=365d + 非ST + 非停牌 标准池内)...")
    ic_summary: dict[str, dict[str, Any]] = {}
    for pool in pools:
        m = masks[pool]
        r20_rk = ret_20d.where(m).rank(axis=1)
        ic_summary[pool] = {}
        for cname in eval_models:
            s_rk = panels[cname].where(m).rank(axis=1)
            c20 = s_rk.corrwith(r20_rk, axis=1).dropna()
            c20_20 = c20.loc[c20.index >= "2020-01-01"]
            ic_summary[pool][cname] = {
                "ric_11y": round(float(c20.mean()), 4),
                "ir_11y": round(float(c20.mean() / c20.std()), 3),
                "ric_2020": round(float(c20_20.mean()), 4),
                "ir_2020": round(float(c20_20.mean() / c20_20.std()), 3),
            }

    _log("2/2 运行全四池 P21 / ME11y / REAL20 纯 GILD P13 回测 (全口径 min_listing_days=365)...")
    mode_specs = [
        ("p21", "2020-01-01", "optimistic", "fixed_interval", 21, True),
        ("mef", "2016-01-04", "optimistic", "month_end", 21, False),
        ("rl2", "2020-01-01", "realistic", "month_end", 21, False),
    ]
    nav_payload: dict[str, Any] = {
        "universe_matrix": "gild_cn_eq_stock_universe_1d_tradable_ipo365_member",
        "min_listing_days": 365,
        "dates": {mk: {} for mk, *_ in mode_specs},
        "series": {mk: {p: {} for p in pools} for mk, *_ in mode_specs},
        "metrics": {mk: {p: {} for p in pools} for mk, *_ in mode_specs},
        "ic": ic_summary,
    }

    for pool in pools:
        # target_universe 传池成分 (全市场传 None 由 min_listing_days=365 + exclude_st + exclude_suspended + 预掩码生效)
        pool_target = masks_full[pool].reindex(index=ref_idx, columns=ref_cols, fill_value=False) if masks_full[pool] is not None else None
        for cname in eval_models:
            sc = panels[cname]
            lines = []
            for mk, sdt, cons, rmode, rper, fuz in mode_specs:
                bdir = out_dir / "bt" / mk / pool / cname
                mrep = _run_bt_ipo365(sc, bdir, pool, pool_target, loader, sdt, cons, rmode, rper, fuz, include_yearly=(mk == "mef"))
                nav_payload["metrics"][mk][pool][cname] = {
                    "top30": {
                        "rel_ann": mrep["top30"]["rel_ann"],
                        "ir": mrep["top30"]["ir"],
                        "rel_mdd": mrep["top30"]["rel_mdd"],
                        "abs_ann": mrep["top30"]["abs_ann"],
                        "yearly_rel": mrep["top30"].get("yearly_rel"),
                    },
                    "g10": {
                        "rel_ann": mrep["group_top"]["rel_ann"],
                        "ir": mrep["group_top"]["ir"],
                        "rel_mdd": mrep["group_top"]["rel_mdd"],
                        "abs_ann": mrep["group_top"]["abs_ann"],
                        "yearly_rel": mrep["group_top"].get("yearly_rel"),
                    },
                    "group_ann": mrep.get("group_ann"),
                }
                df_nav = pd.read_parquet(bdir / "long_nav.parquet").sort_index()
                full_dates = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in df_nav.index]
                idx = _pick_idx(len(full_dates), step=2)
                if pool not in nav_payload["dates"][mk]:
                    nav_payload["dates"][mk][pool] = [full_dates[i] for i in idx]
                t30 = df_nav["top30_relative_nav"].to_numpy(dtype=float)
                g10 = df_nav["group_top_relative_nav"].to_numpy(dtype=float)
                t30 = t30 / t30[0] if t30[0] > 0 else t30
                g10 = g10 / g10[0] if g10[0] > 0 else g10
                nav_payload["series"][mk][pool][cname] = {
                    "top30": [round(float(t30[i]), 4) for i in idx],
                    "g10": [round(float(g10[i]), 4) for i in idx],
                }
                lines.append(f"{mk}:T30={mrep['top30']['rel_ann']*100:+.2f}%({mrep['top30']['ir']:.2f})/G10={mrep['group_top']['rel_ann']*100:+.2f}%")
            _log(f"  [{pool:10s}] {cname:18s} | " + " | ".join(lines))

    out_json = out_dir / "r6_orig_ipo365_nav.json"
    out_json.write_text(json.dumps(nav_payload, separators=(",", ":"), ensure_ascii=False))
    _log(f"✅ 完成! {out_json} ({out_json.stat().st_size/1024:.1f} KiB), 耗时 {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
