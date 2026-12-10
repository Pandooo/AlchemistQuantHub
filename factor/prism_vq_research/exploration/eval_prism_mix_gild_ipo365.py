#!/usr/bin/env python3
"""PRISM-VQ r10 纯阿里云聚源 + IPO365 标准股票池 P13 全A及宽基筛域回测脚本。

严格遵循新 Harness 云上三层架构 + dl-train §3 + P13 回测口径铁律:
  - 直接消费 /lakebase/panyue/private/matrix/gild_cn_eq_stock_*_<ver>.parquet 与
    /lakebase/panyue/private/pools/{ALL,000300.SH,000905.SH,000852.SH}.parquet (零单项目 cache、零裸 .npz 冗余);
  - 全模式强制执行: exclude_suspended=True, exclude_st=True, exclude_untradeable=True, min_listing_days=365;
  - 月末信号、T+1 收盘调仓 (entry_lag=1)、单边千 1.5 综合费率、域内等权基准;
  - 进入回测前用 pools/ALL.parquet 对打分做显式掩码, 确保训练与回测股票池逐格对齐。
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


def _log(msg: str) -> None:
    print(f"[eval-prism-r10 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _read_otv(path: Path, start: str = "2015-06-01") -> pd.DataFrame:
    df = pd.read_parquet(path)
    if isinstance(df.index, pd.MultiIndex):
        biz = pd.to_datetime(df.index.get_level_values(-1))
        return df.loc[biz >= pd.Timestamp(start)]
    df.index = pd.to_datetime(df.index)
    sub = df.loc[df.index >= pd.Timestamp(start)]
    sub.index = pd.MultiIndex.from_arrays([sub.index, sub.index], names=["ann_date", "biz_date"])
    return sub


def _read_pool_flat(path: Path, start: str = "2015-06-01") -> pd.DataFrame:
    df = pd.read_parquet(path)
    if isinstance(df.index, pd.MultiIndex):
        df = df.droplevel(0)
    df.index = pd.to_datetime(df.index)
    return df.loc[df.index >= pd.Timestamp(start)].astype(bool)


def _build_gild_loader_from_private(private_root: Path, version_tag: str = "v20261209"):
    mat_root = private_root / "matrix"
    pool_root = private_root / "pools"
    v = version_tag

    close_df = _read_otv(mat_root / f"gild_cn_eq_stock_quote_1d_close_{v}.parquet").astype(np.float64)
    adj_df = _read_otv(mat_root / f"gild_cn_eq_stock_quote_1d_adj_factor_{v}.parquet").astype(np.float64)
    vol_df = _read_otv(mat_root / f"gild_cn_eq_stock_quote_1d_volume_{v}.parquet").astype(np.float64)
    susp_df = _read_otv(mat_root / f"gild_cn_eq_stock_quote_1d_suspended_{v}.parquet").astype(np.float64)
    st_df = _read_otv(mat_root / f"gild_cn_eq_stock_special_1d_is_st_{v}.parquet").astype(np.float64)

    prev_close_path = mat_root / f"gild_cn_eq_stock_quote_1d_prev_close_{v}.parquet"
    if prev_close_path.is_file():
        prev_close_df = _read_otv(prev_close_path).astype(np.float64)
    else:
        prev_close_df = close_df.shift(1)

    all_mem_df = (1.0 - susp_df).astype(np.float64)

    ld_raw = pd.read_parquet(mat_root / f"gild_cn_eq_stock_basic_static_listed_date_{v}.parquet")
    ld_vals = [pd.Timestamp(str(x)) if str(x) else pd.NaT for x in ld_raw.iloc[0].tolist()]
    ld_idx = pd.DatetimeIndex([close_df.index.get_level_values(-1)[0]])
    ld_df = pd.DataFrame([ld_vals], index=ld_idx, columns=ld_raw.columns)
    ld_df.index = pd.MultiIndex.from_arrays([ld_idx, ld_idx], names=["ann_date", "biz_date"])

    table = {
        "ricequant_cn_eq_stock_quote_1d_close": close_df,
        "ricequant_cn_eq_stock_quote_1d_prev_close": prev_close_df,
        "ricequant_cn_eq_stock_quote_1d_volume": vol_df,
        "ricequant_cn_eq_stock_quote_1d_adj_factor": adj_df,
        "ricequant_cn_cs_st": st_df,
        "ricequant_cn_eq_stock_quote_1d_suspended": susp_df,
        "ricequant_cn_eq_stock_universe_1d_all_market_member": all_mem_df,
        "ricequant_cn_cs_basicinfo_listed_date": ld_df,
    }

    def _loader(name: str) -> pd.DataFrame:
        if name in table:
            return table[name]
        raise KeyError(f"GILD private matrix loader 未映射矩阵: {name}")

    ipo365_mask = _read_pool_flat(pool_root / "ALL.parquet")
    masks = {
        "ALL": None,
        "000300.SH": _read_pool_flat(pool_root / "000300.SH.parquet"),
        "000905.SH": _read_pool_flat(pool_root / "000905.SH.parquet"),
        "000852.SH": _read_pool_flat(pool_root / "000852.SH.parquet"),
    }
    return _loader, masks, ipo365_mask


def _ann(nav: pd.Series) -> float:
    n = len(nav) - 1
    if n <= 0 or nav.iloc[0] <= 0:
        return float("nan")
    return float((nav.iloc[-1] / nav.iloc[0]) ** (252.0 / n) - 1.0)


def _mdd(nav: pd.Series) -> float:
    return float((nav / nav.cummax() - 1.0).min())


def _ir(rel: pd.Series) -> float:
    r = rel.pct_change().dropna()
    sd = float(r.std(ddof=1)) * np.sqrt(252.0)
    return float(_ann(rel) / sd) if sd > 1e-12 else float("nan")


def main() -> int:
    ap = argparse.ArgumentParser(description="PRISM-VQ r10 纯聚源 + IPO365 全A及宽基筛域回测 (直连 private/{matrix,pools})")
    ap.add_argument(
        "--round-dir",
        type=Path,
        default=Path("/lakebase/panyue/workspace/aqh/factor/prism_vq_research/rounds/r10_gild_ipo365"),
    )
    ap.add_argument("--private-root", type=Path, default=Path("/lakebase/panyue/private"))
    ap.add_argument("--version-tag", default="v20261209")
    ap.add_argument("--arms", default="d1,w5")
    ap.add_argument("--end", default=None)
    args = ap.parse_args()

    from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest

    t0 = time.time()
    loader, masks_full, ipo365_mask = _build_gild_loader_from_private(args.private_root, args.version_tag)
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]

    sources = [
        (f"mix_{'_'.join(arms)}", args.round_dir / "scores" / f"PRISM_VQ_MIX_allA_gild_ipo365_{'_'.join(arms)}.parquet"),
        *[(f"arm_{a}", args.round_dir / f"arm_{a}" / "preds" / "oos_ensemble.parquet") for a in arms],
    ]
    panels: dict[str, pd.DataFrame] = {}
    for name, pq in sources:
        if not pq.exists():
            _log(f"跳过缺失打分: {pq}")
            continue
        df = pd.read_parquet(pq, columns=["date", "symbol", "pred"])
        p = df.pivot(index="date", columns="symbol", values="pred").sort_index()
        p.index = pd.to_datetime(p.index)
        p = p.where(ipo365_mask.reindex(index=p.index, columns=p.columns, fill_value=False))
        panels[name] = p

    assert panels, "未找到任何打分文件"
    end_dt = args.end or str(max(p.index.max() for p in panels.values()).date())
    out_dir = args.round_dir / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)

    pool_bt_map = {"ALL": "all_market", "000300.SH": "hs300", "000905.SH": "csi500", "000852.SH": "csi1000"}
    summary_rows: list[dict[str, Any]] = []
    for pool in ("ALL", "000300.SH", "000905.SH", "000852.SH"):
        for cname, sc in panels.items():
            target_u = (
                masks_full[pool].reindex(index=sc.index, columns=sc.columns, fill_value=False)
                if masks_full[pool] is not None
                else None
            )
            for mk, sdt, cons in (("full_opt", "2016-01-04", "optimistic"), ("2020_opt", "2020-01-01", "optimistic"), ("2020_real", "2020-01-01", "realistic")):
                bdir = out_dir / "bt" / mk / pool.replace(".", "_") / cname
                params = FactorScoreBacktestParams(
                    rebalance_mode="month_end",
                    rebalance_period=21,
                    benchmark="equal_weight",
                    n_groups=10,
                    universe=pool_bt_map[pool],
                    start=sdt,
                    end=end_dt,
                    entry_lag=1,
                    fuzzy_rebalance_start=False,
                    direction="high",
                    winsorize_sigma=None,
                    standardize="rank_pct" if cons == "optimistic" else "none",
                    neutralize_industry=False,
                    neutralize_size=False,
                    min_listing_days=365,       # ★ 强制 365 自然日, 乐观与现实模式一律执行
                    exclude_st=True,
                    exclude_suspended=True,
                    exclude_untradeable=True,
                    long_methods=("group_top", "top30"),
                    output_items=("summary", "group_summary", "long_nav", "long_method_summary", "ic_series"),
                    write_processed_score=False,
                    engine="lightbacktest",
                    constraints=cons,
                )
                run_score_backtest(sc, bdir, params, target_universe=target_u, data_loader=loader, write_charts=False)
                nav = pd.read_parquet(bdir / "long_nav.parquet").sort_index()
                row = {
                    "mode": mk,
                    "pool": pool,
                    "model": cname,
                    "t30_abs_ann": round(_ann(nav["top30_long_nav"]), 4),
                    "t30_rel_ann": round(_ann(nav["top30_relative_nav"]), 4),
                    "t30_ir": round(_ir(nav["top30_relative_nav"]), 3),
                    "t30_rel_mdd": round(_mdd(nav["top30_relative_nav"]), 4),
                    "g10_rel_ann": round(_ann(nav["group_top_relative_nav"]), 4),
                    "g10_ir": round(_ir(nav["group_top_relative_nav"]), 3),
                }
                summary_rows.append(row)
                _log(f"[{mk:9s} | {pool:10s} | {cname:12s}] T30 rel={row['t30_rel_ann']*100:+.2f}% IR={row['t30_ir']:.2f} MDD={row['t30_rel_mdd']*100:.1f}% | G10 rel={row['g10_rel_ann']*100:+.2f}%")

    rep = pd.DataFrame(summary_rows)
    rep.to_csv(out_dir / "summary_ipo365.csv", index=False, encoding="utf-8")
    (out_dir / "summary_ipo365.json").write_text(json.dumps(summary_rows, ensure_ascii=False, indent=2), encoding="utf-8")
    _log(f"✅ 回测评估完成 ({time.time() - t0:.1f}s) -> {out_dir / 'summary_ipo365.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
