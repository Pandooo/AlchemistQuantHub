#!/usr/bin/env python3
"""FactorGCL 30 分钟线 60 日回看窗口消融 (r2_m30_60d) 本地 P13 综合评测脚本。

对比对象:
- m30_7d   : 原版 30m (60 根 = 7.5 交易日回看, rounds/r2_m30)
- m30_60d  : 本次消融 30m (480 根 = 60 交易日回看 + 日内轻量卷积压缩, rounds/r2_m30_60d)
- d1_60d   : 日线原版 (60 交易日回看, rounds/r2)
- w5_100d  : 滚动周线原版 (20 周 = 100 交易日回看, rounds/r2_w5)
- mix_old  : 原三频等权 (d1 + w5 + m30_7d)
- mix_new  : 升级三频等权 (d1 + w5 + m30_60d)
- w5_m3060 : 双频等权 (w5 + m30_60d)
- r4_champ : 过夜单模型冠军 (r4_mp_w5_a158) 及 r4_champ + m30_60d 等权融合
- prism_vq : PRISM_VQ_MIX 对标基线
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
for _p in (str(ROOT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from eval_r2_tri_freq import (
    BARRA_CNE5,
    PRISM_SCORES,
    PROJECT,
    _cs_spearman_mean,
    _drop_ann,
    _extract_bt_metrics,
    _load_pool_masks,
    _load_score_panel,
    _loader,
    _yearly_rankic,
)
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest


def _log(msg: str) -> None:
    print(f"[eval-m30-60d {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _rank_blend(panels: list[pd.DataFrame], mask: pd.DataFrame | None = None) -> pd.DataFrame:
    common_idx = panels[0].index
    common_cols = panels[0].columns
    for p in panels[1:]:
        common_idx = common_idx.intersection(p.index)
        common_cols = common_cols.intersection(p.columns)
    aligned = [p.reindex(index=common_idx, columns=common_cols) for p in panels]
    ok = aligned[0].notna()
    for p in aligned[1:]:
        ok = ok & p.notna()
    if mask is not None:
        ok = ok & mask.reindex(index=common_idx, columns=common_cols, fill_value=False)
    ranks = [p.where(ok).rank(axis=1, pct=True) for p in aligned]
    out = sum(ranks) / float(len(ranks))
    return out


def _signal_autocorr(panel: pd.DataFrame, lag: int, start: str = "2020-01-01") -> float:
    sub = panel.loc[panel.index >= pd.Timestamp(start)]
    vals = []
    dates = sub.index
    for i in range(lag, len(dates)):
        a = sub.iloc[i]
        b = sub.iloc[i - lag]
        ok = a.notna() & b.notna()
        if int(ok.sum()) >= 50:
            vals.append(float(a[ok].corr(b[ok], method="spearman")))
    return round(float(np.mean(vals)), 4) if vals else float("nan")


def _weekly_decay_rankic(
    panel: pd.DataFrame,
    px_adj: pd.DataFrame,
    mask: pd.DataFrame | None = None,
    start: str = "2020-01-01",
) -> dict[str, float]:
    sc = panel.where(mask) if mask is not None else panel
    sc = sc.loc[sc.index >= pd.Timestamp(start)]
    px = px_adj.reindex(index=panel.index, columns=panel.columns)
    horizons = {
        "W1_1_5d": px.shift(-6) / px.shift(-1) - 1.0,
        "W2_6_10d": px.shift(-11) / px.shift(-6) - 1.0,
        "W3_11_15d": px.shift(-16) / px.shift(-11) - 1.0,
        "W4_16_20d": px.shift(-21) / px.shift(-16) - 1.0,
        "M1_1_20d": px.shift(-21) / px.shift(-1) - 1.0,
    }
    out: dict[str, float] = {}
    for hname, ret_df in horizons.items():
        vals = []
        for dt in sc.index:
            if dt not in ret_df.index:
                continue
            s = sc.loc[dt]
            r = ret_df.loc[dt]
            ok = s.notna() & r.notna()
            if int(ok.sum()) >= 50:
                vals.append(float(s[ok].corr(r[ok], method="spearman")))
        out[hname] = round(float(np.mean(vals)), 4) if vals else float("nan")
    w1 = out.get("W1_1_5d", float("nan"))
    w4 = out.get("W4_16_20d", float("nan"))
    out["W4_over_W1_ratio"] = round(w4 / w1, 4) if (np.isfinite(w1) and abs(w1) > 1e-8 and np.isfinite(w4)) else float("nan")
    return out


def _run_bt(
    sc_df: pd.DataFrame,
    out_dir: Path,
    pool: str,
    mask: pd.DataFrame | None,
    start_dt: str,
    constraints: str = "optimistic",
    rebalance_mode: str = "month_end",
    rebalance_period: int = 21,
    fuzzy: bool = False,
    want_barra: bool = False,
    include_yearly: bool = False,
) -> dict[str, Any]:
    min_list = None if constraints == "optimistic" else 90
    std_mode = "rank_pct" if constraints == "optimistic" else "none"
    items: tuple[str, ...] = ("summary", "group_summary", "long_nav", "long_short_returns", "long_method_summary", "ic_series")
    if want_barra:
        items = items + ("barra_correlation",)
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
        min_listing_days=min_list,
        exclude_st=True,
        exclude_suspended=True,
        exclude_untradeable=True,
        long_methods=("group_top", "top30"),
        barra_fields=BARRA_CNE5 if want_barra else None,
        output_items=items,
        write_processed_score=False,
        engine="lightbacktest",
        constraints=constraints,
    )
    run_score_backtest(
        sc_df,
        out_dir,
        params,
        target_universe=mask,
        data_loader=_loader,
        write_charts=False,
    )
    return _extract_bt_metrics(out_dir, include_yearly=include_yearly)


def main() -> None:
    out_dir = PROJECT / "rounds/r2_m30_60d/eval"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 预热常用矩阵
    for mname in (
        "ricequant_cn_eq_stock_quote_1d_close",
        "ricequant_cn_eq_stock_quote_1d_adj_factor",
        "ricequant_cn_cs_st",
        "ricequant_cn_eq_stock_quote_1d_suspended",
        "ricequant_cn_eq_stock_universe_1d_all_market_member",
        "ricequant_cn_cs_basicinfo_listed_date",
    ):
        _loader(mname)

    paths = {
        "m30_60d": PROJECT / "rounds/r2_m30_60d/preds/oos_ensemble.parquet",
        "m30_7d": PROJECT / "rounds/r2_m30/preds/oos_ensemble.parquet",
        "d1_60d": PROJECT / "rounds/r2/preds/oos_ensemble.parquet",
        "w5_100d": PROJECT / "rounds/r2_w5/preds/oos_ensemble.parquet",
        "mix_old": PROJECT / "rounds/r2_mix/preds/oos_ensemble.parquet",
        "r4_champ": PROJECT / "rounds/r4_mp_w5_a158/preds/oos_ensemble.parquet",
    }
    panels: dict[str, pd.DataFrame] = {}
    for k, p in paths.items():
        if p.exists():
            _log(f"加载 {k}: {p}")
            panels[k] = _load_score_panel(p, "pred_20d")
        else:
            _log(f"[WARN] 缺失 {k}: {p}")
    assert "m30_60d" in panels, "未找到 rounds/r2_m30_60d/preds/oos_ensemble.parquet"

    ref_idx = panels["d1_60d"].index
    ref_cols = panels["d1_60d"].columns
    for k in list(panels.keys()):
        panels[k] = panels[k].reindex(index=ref_idx, columns=ref_cols)

    # 合成组合
    panels["mix_new"] = _rank_blend([panels["d1_60d"], panels["w5_100d"], panels["m30_60d"]])
    panels["w5_m30_60d"] = _rank_blend([panels["w5_100d"], panels["m30_60d"]])
    if "r4_champ" in panels:
        panels["r4_plus_m30_60d"] = _rank_blend([panels["r4_champ"], panels["m30_60d"]])

    masks = _load_pool_masks(ref_idx, ref_cols)
    prism_map = {
        "all_market": PRISM_SCORES / "PRISM_VQ_MIX_allA.parquet",
        "hs300": PRISM_SCORES / "PRISM_VQ_MIX_csi300.parquet",
        "csi500": PRISM_SCORES / "PRISM_VQ_MIX_csi500.parquet",
        "csi1000": PRISM_SCORES / "PRISM_VQ_MIX_csi1000.parquet",
    }
    prism_panels = {
        pool: _load_score_panel(pp, "pred").reindex(index=ref_idx, columns=ref_cols)
        for pool, pp in prism_map.items()
        if pp.exists()
    }

    # 1. 云端 4-horizon Pearson IC 摘要对比
    cloud_ic: dict[str, Any] = {}
    for k, rel in (
        ("m30_7d", "rounds/r2_m30/metrics/ic_summary.json"),
        ("m30_60d", "rounds/r2_m30_60d/metrics/ic_summary.json"),
        ("d1_60d", "rounds/r2/metrics/ic_summary.json"),
        ("w5_100d", "rounds/r2_w5/metrics/ic_summary.json"),
    ):
        p = PROJECT / rel
        if p.exists():
            raw_d = json.loads(p.read_text(encoding="utf-8"))
            cloud_ic[k] = raw_d.get("horizons") or raw_d.get("metrics") or raw_d

    # 2. 复权收盘价 -> 周度衰减 RankIC & 信号自相关
    _log("计算信号衰减 (W1~W4) 与周/月自相关...")
    close = _drop_ann(_loader("ricequant_cn_eq_stock_quote_1d_close"))
    adj = _drop_ann(_loader("ricequant_cn_eq_stock_quote_1d_adj_factor")).ffill()
    px_adj = close * adj
    ret_20d = (px_adj.shift(-21) / px_adj.shift(-1) - 1.0).reindex(index=ref_idx, columns=ref_cols)

    decay_stats: dict[str, Any] = {}
    for k in ("m30_7d", "m30_60d", "d1_60d", "w5_100d", "mix_old", "mix_new", "w5_m30_60d"):
        if k not in panels:
            continue
        decay_stats[k] = {
            "autocorr_5d_from2020": _signal_autocorr(panels[k], 5, "2020-01-01"),
            "autocorr_21d_from2020": _signal_autocorr(panels[k], 21, "2020-01-01"),
            "autocorr_21d_full": _signal_autocorr(panels[k], 21, "2016-01-04"),
            "weekly_rankic_from2020": _weekly_decay_rankic(panels[k], px_adj, None, "2020-01-01"),
            "weekly_rankic_full": _weekly_decay_rankic(panels[k], px_adj, None, "2016-01-04"),
        }

    # 3. 逐年 20 日 RankIC & 截面相关性
    _log("计算四池逐年 20 日 RankIC 与截面秩相关性...")
    pools = ("all_market", "hs300", "csi500", "csi1000")
    yearly_ic: dict[str, dict[str, dict[str, float]]] = {}
    corr_report: dict[str, dict[str, float]] = {}
    base_keys = [k for k in ("m30_7d", "m30_60d", "d1_60d", "w5_100d", "mix_old", "mix_new", "w5_m30_60d", "r4_champ", "r4_plus_m30_60d") if k in panels]

    for pool in pools:
        yearly_ic[pool] = {}
        for k in base_keys:
            yearly_ic[pool][k] = _yearly_rankic(panels[k], ret_20d, masks[pool])
        if pool in prism_panels:
            yearly_ic[pool]["prism_vq_mix"] = _yearly_rankic(prism_panels[pool], ret_20d, masks[pool])

        corr_report[pool] = {}
        for other in ("m30_7d", "d1_60d", "w5_100d", "r4_champ"):
            if other in panels:
                corr_report[pool][f"m30_60d_vs_{other}"] = round(_cs_spearman_mean(panels["m30_60d"], panels[other], masks[pool]), 4)
        if pool in prism_panels:
            corr_report[pool]["m30_60d_vs_prism_vq"] = round(_cs_spearman_mean(panels["m30_60d"], prism_panels[pool], masks[pool]), 4)

    # 4. 官方 P13 回测 (month_end optimistic full/from2020, month_end realistic from2020, 21-phase optimistic from2020)
    bt_models = [k for k in ("m30_7d", "m30_60d", "d1_60d", "w5_100d", "mix_old", "mix_new", "w5_m30_60d", "r4_champ", "r4_plus_m30_60d") if k in panels]
    bt_res: dict[str, Any] = {"month_end_optimistic": {}, "month_end_realistic_2020": {}, "phase21_optimistic_2020": {}}

    for pool in pools:
        bt_res["month_end_optimistic"][pool] = {"full": {}, "from2020": {}}
        bt_res["month_end_realistic_2020"][pool] = {}
        bt_res["phase21_optimistic_2020"][pool] = {}
        cands = [(k, panels[k]) for k in bt_models]
        if pool in prism_panels:
            cands.append(("prism_vq_mix", prism_panels[pool]))

        for cname, sc in cands:
            for win_name, start_dt in (("full", "2016-01-04"), ("from2020", "2020-01-01")):
                want_barra = (pool == "all_market" and win_name == "full" and cname in ("m30_7d", "m30_60d", "d1_60d", "w5_100d"))
                res = _run_bt(
                    sc, out_dir / "bt/opt_me" / pool / win_name / cname, pool, masks[pool], start_dt,
                    constraints="optimistic", rebalance_mode="month_end", rebalance_period=21, fuzzy=False,
                    want_barra=want_barra, include_yearly=(win_name == "full"),
                )
                bt_res["month_end_optimistic"][pool][win_name][cname] = res
                t30 = res.get("top30", {})
                _log(f"  [ME-OPT] {pool}/{win_name}/{cname}: rel={t30.get('rel_ann')} IR={t30.get('ir')} rMDD={t30.get('rel_mdd')}")

            res_r = _run_bt(
                sc, out_dir / "bt/real_me_2020" / pool / cname, pool, masks[pool], "2020-01-01",
                constraints="realistic", rebalance_mode="month_end", rebalance_period=21, fuzzy=False,
            )
            bt_res["month_end_realistic_2020"][pool][cname] = res_r

            res_p21 = _run_bt(
                sc, out_dir / "bt/opt_p21_2020" / pool / cname, pool, masks[pool], "2020-01-01",
                constraints="optimistic", rebalance_mode="fixed_interval", rebalance_period=21, fuzzy=True,
            )
            bt_res["phase21_optimistic_2020"][pool][cname] = res_p21
            t30 = res_p21.get("top30", {})
            g10 = res_p21.get("group_top", {})
            _log(f"  [P21-2020] {pool}/{cname}: top30 rel={t30.get('rel_ann')} IR={t30.get('ir')} rMDD={t30.get('rel_mdd')} | g10 rel={g10.get('rel_ann')} IR={g10.get('ir')}")

    # 5. 全市场周频 / 双周频调仓对比: m30_7d vs m30_60d
    cadence_res: dict[str, Any] = {}
    for k, p in (("m30_7d", paths["m30_7d"]), ("m30_60d", paths["m30_60d"])):
        cadence_res[k] = {}
        for cname, col, mode, period in (("week_5d", "pred_5d", "week_end", 5), ("biweek_10d", "pred_10d", "fixed_interval", 10)):
            sc_c = _load_score_panel(p, col).reindex(index=ref_idx, columns=ref_cols)
            cadence_res[k][cname] = _run_bt(
                sc_c, out_dir / "bt/cadence" / k / cname, "all_market", None, "2020-01-01",
                constraints="optimistic", rebalance_mode=mode, rebalance_period=period, fuzzy=False,
            )

    report = {
        "cloud_4horizon_pearson_ic": cloud_ic,
        "decay_and_autocorr": decay_stats,
        "yearly_rankic_20d": yearly_ic,
        "cross_sectional_rank_corr": corr_report,
        "backtest": bt_res,
        "cadence_2020": cadence_res,
    }
    out_json = out_dir / "m30_60d_ablation_report.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    _log(f"✅ 评测完成 -> {out_json}")


if __name__ == "__main__":
    main()
