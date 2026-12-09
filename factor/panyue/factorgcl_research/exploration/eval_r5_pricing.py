#!/usr/bin/env python3
"""FactorGCL r5 (纯 GILD 数据 + BiGRU + 多周期定价损失) 三模型本地 P13 综合评测脚本。

评测对象 (3 个模型 × 各回测 20 日 α 因子与 10 日 α 因子 + 总预测对照):
  - r5_w5_l20_6ch  : 周线 20 根 (100 日), 6 通道原始量价
  - r5_w5_l30_6ch  : 周线 30 根 (150 日), 6 通道原始量价
  - r5_w5_l20_a158 : 周线 20 根 (100 日), Alpha158 158 维特征
对照基线:
  - base_w5 (r2_w5 原版周线 20 根), r4_mp_w5_a158 (过夜双先验周线 A158), m30_60d, PRISM_VQ_MIX

回测数据源: 100% 纯聚源 GILD (gild_bt_bundle.npz: 不复权收盘、ratioadjustingfactor、PIT ST/停牌/上市日及 PIT 沪深300/中证500/中证1000 成分, 完整覆盖 2016-01-04 ~ 2026-12-02), 零米筐依赖。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
for _p in (str(ROOT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from eval_r2_tri_freq import (
    PRISM_SCORES,
    PROJECT,
    _cs_spearman_mean,
    _extract_bt_metrics,
    _load_score_panel,
    _yearly_rankic,
)
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest


def _log(msg: str) -> None:
    print(f"[eval-r5 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _build_gild_loader(bundle_path: Path):
    """基于纯聚源 gild_bt_bundle.npz 构造供 run_score_backtest 使用的 data_loader 与四池掩码。"""
    z = np.load(bundle_path)
    dates = pd.DatetimeIndex(pd.to_datetime([str(d) for d in z["dates"]]))
    syms = [str(s) for s in z["symbols"]]

    def _otv(arr: np.ndarray, dtype=None) -> pd.DataFrame:
        df = pd.DataFrame(arr.astype(dtype) if dtype is not None else arr, index=dates, columns=syms)
        df.index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
        return df

    close_df = _otv(z["close_raw"], np.float64)
    prev_close_df = _otv(z["prev_close_raw"], np.float64) if "prev_close_raw" in z else None
    vol_df = _otv(z["vol_raw"], np.float64) if "vol_raw" in z else None
    adj_df = _otv(z["adj_factor"], np.float64)
    st_df = _otv(z["is_st"], np.float64)
    susp_df = _otv(z["is_suspended"], np.float64)
    all_mem_df = _otv(~z["is_suspended"], np.float64)

    # listed_date: [1, S] static/OTV dataframe with datetime values
    ld_vals = [pd.Timestamp(str(x)) if str(x) else pd.NaT for x in z["listed_date"]]
    ld_df = pd.DataFrame([ld_vals], index=pd.DatetimeIndex([dates[0]]), columns=syms)
    ld_df.index = pd.MultiIndex.from_arrays([ld_df.index, ld_df.index], names=["ann_date", "biz_date"])

    table = {
        "ricequant_cn_eq_stock_quote_1d_close": close_df,
        "ricequant_cn_eq_stock_quote_1d_adj_factor": adj_df,
        "ricequant_cn_cs_st": st_df,
        "ricequant_cn_eq_stock_quote_1d_suspended": susp_df,
        "ricequant_cn_eq_stock_universe_1d_all_market_member": all_mem_df,
        "ricequant_cn_cs_basicinfo_listed_date": ld_df,
    }
    if prev_close_df is not None:
        table["ricequant_cn_eq_stock_quote_1d_prev_close"] = prev_close_df
    if vol_df is not None:
        table["ricequant_cn_eq_stock_quote_1d_volume"] = vol_df

    def _loader(name: str) -> pd.DataFrame:
        if name in table:
            return table[name]
        raise KeyError(f"GILD loader 未映射矩阵: {name}")

    px_adj = pd.DataFrame(z["close_raw"].astype(np.float64) * z["adj_factor"].astype(np.float64), index=dates, columns=syms)
    px_adj[z["is_suspended"]] = np.nan
    masks = {
        "all_market": None,
        "hs300": pd.DataFrame(z["hs300"].astype(bool), index=dates, columns=syms),
        "csi500": pd.DataFrame(z["csi500"].astype(bool), index=dates, columns=syms),
        "csi1000": pd.DataFrame(z["csi1000"].astype(bool), index=dates, columns=syms),
    }
    return _loader, px_adj, masks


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
    return sum(p.where(ok).rank(axis=1, pct=True) for p in aligned) / float(len(aligned))


def _signal_autocorr(panel: pd.DataFrame, lag: int, start: str = "2020-01-01") -> float:
    sub = panel.loc[panel.index >= pd.Timestamp(start)]
    vals = []
    for i in range(lag, len(sub.index)):
        a, b = sub.iloc[i], sub.iloc[i - lag]
        ok = a.notna() & b.notna()
        if int(ok.sum()) >= 50:
            vals.append(float(a[ok].corr(b[ok], method="spearman")))
    return round(float(np.mean(vals)), 4) if vals else float("nan")


def _weekly_decay(panel: pd.DataFrame, px_adj: pd.DataFrame, start: str = "2020-01-01") -> dict[str, float]:
    sc = panel.loc[panel.index >= pd.Timestamp(start)]
    px = px_adj.reindex(index=panel.index, columns=panel.columns)
    hs = {
        "W1_1_5d": px.shift(-6) / px.shift(-1) - 1.0,
        "W2_6_10d": px.shift(-11) / px.shift(-6) - 1.0,
        "W3_11_15d": px.shift(-16) / px.shift(-11) - 1.0,
        "W4_16_20d": px.shift(-21) / px.shift(-16) - 1.0,
        "H10_1_10d": px.shift(-11) / px.shift(-1) - 1.0,
        "M1_1_20d": px.shift(-21) / px.shift(-1) - 1.0,
    }
    out = {}
    for k, rdf in hs.items():
        vals = []
        for dt in sc.index:
            if dt not in rdf.index:
                continue
            s, r = sc.loc[dt], rdf.loc[dt]
            ok = s.notna() & r.notna()
            if int(ok.sum()) >= 50:
                vals.append(float(s[ok].corr(r[ok], method="spearman")))
        out[k] = round(float(np.mean(vals)), 4) if vals else float("nan")
    return out


def _run_bt(
    sc_df: pd.DataFrame,
    out_dir: Path,
    pool: str,
    mask: pd.DataFrame | None,
    loader,
    start_dt: str,
    constraints: str = "optimistic",
    rebalance_mode: str = "month_end",
    rebalance_period: int = 21,
    fuzzy: bool = False,
    include_yearly: bool = False,
) -> dict[str, Any]:
    min_list = None if constraints == "optimistic" else 90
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
        min_listing_days=min_list,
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
    return _extract_bt_metrics(out_dir, include_yearly=include_yearly)


def main() -> None:
    out_dir = PROJECT / "rounds/r5_eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_p = PROJECT / "rounds/r5_eval/gild_bt_bundle.npz"
    assert bundle_p.exists(), f"缺失纯 GILD 回测包: {bundle_p}"
    loader, px_adj, masks_full = _build_gild_loader(bundle_p)

    # 加载 3 个 r5 模型 (各加载 alpha_20d, alpha_10d, pred_20d)
    arms = ("r5_w5_l20_6ch", "r5_w5_l30_6ch", "r5_w5_l20_a158")
    panels: dict[str, pd.DataFrame] = {}
    cloud_ic: dict[str, Any] = {}
    for arm in arms:
        pq = PROJECT / "rounds" / arm / "preds/oos_ensemble.parquet"
        assert pq.exists(), f"缺失 {pq}"
        _log(f"加载 {arm} (alpha_20d / alpha_10d / pred_20d)...")
        panels[f"{arm}__a20"] = _load_score_panel(pq, "alpha_20d")
        panels[f"{arm}__a10"] = _load_score_panel(pq, "alpha_10d")
        panels[f"{arm}__p20"] = _load_score_panel(pq, "pred_20d")
        ic_p = PROJECT / "rounds" / arm / "metrics/ic_summary.json"
        if ic_p.exists():
            cloud_ic[arm] = json.loads(ic_p.read_text(encoding="utf-8")).get("metrics", {})

    ref_idx = panels["r5_w5_l20_6ch__a20"].index
    ref_cols = panels["r5_w5_l20_6ch__a20"].columns

    # 对照历史基线 (全部重对齐到纯 GILD 回测面板与同一日期/代码轴)
    for k, rel in (
        ("base_w5", "rounds/r2_w5/preds/oos_ensemble.parquet"),
        ("r4_mp_w5_a158", "rounds/r4_mp_w5_a158/preds/oos_ensemble.parquet"),
        ("m30_60d", "rounds/r2_m30_60d/preds/oos_ensemble.parquet"),
    ):
        p = PROJECT / rel
        if p.exists():
            panels[k] = _load_score_panel(p, "pred_20d").reindex(index=ref_idx, columns=ref_cols)

    # 关键合成试探: r5 6ch (l30) + r5 a158 (l20), 以及联合 30m 60日分支
    panels["r5_blend_l30_a158__a20"] = _rank_blend([panels["r5_w5_l30_6ch__a20"], panels["r5_w5_l20_a158__a20"]])
    panels["r5_blend_l20_a158__a20"] = _rank_blend([panels["r5_w5_l20_6ch__a20"], panels["r5_w5_l20_a158__a20"]])
    if "m30_60d" in panels:
        panels["r5_blend_l30_m30__a20"] = _rank_blend([panels["r5_w5_l30_6ch__a20"], panels["m30_60d"]])
        panels["r5_blend_l30_a158_m30__a20"] = _rank_blend([
            panels["r5_w5_l30_6ch__a20"], panels["r5_w5_l20_a158__a20"], panels["m30_60d"]
        ])

    masks = {
        pool: (m.reindex(index=ref_idx, columns=ref_cols, fill_value=False) if m is not None else None)
        for pool, m in masks_full.items()
    }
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

    # 1. 信号衰减 & 自相关 (2020+)
    _log("计算衰减曲线 (W1~W4 / 10d / 20d) 与 5d/21d 自相关...")
    ret_20d = (px_adj.shift(-21) / px_adj.shift(-1) - 1.0).reindex(index=ref_idx, columns=ref_cols)
    ret_10d = (px_adj.shift(-11) / px_adj.shift(-1) - 1.0).reindex(index=ref_idx, columns=ref_cols)
    decay_stats = {}
    for k in (
        "r5_w5_l20_6ch__a20", "r5_w5_l20_6ch__a10",
        "r5_w5_l30_6ch__a20", "r5_w5_l30_6ch__a10",
        "r5_w5_l20_a158__a20", "r5_w5_l20_a158__a10",
        "base_w5", "r4_mp_w5_a158",
    ):
        if k in panels:
            decay_stats[k] = {
                "autocorr_5d_2020": _signal_autocorr(panels[k], 5, "2020-01-01"),
                "autocorr_21d_2020": _signal_autocorr(panels[k], 21, "2020-01-01"),
                "decay_2020": _weekly_decay(panels[k], px_adj, "2020-01-01"),
                "decay_full": _weekly_decay(panels[k], px_adj, "2016-01-04"),
            }

    # 2. 四池逐年 RankIC (20d 收益 & 10d 收益) 与截面相关性
    _log("计算四池逐年 RankIC 与截面相关性...")
    pools = ("all_market", "hs300", "csi500", "csi1000")
    yearly_ic_20d: dict[str, dict[str, Any]] = {}
    yearly_ic_10d: dict[str, dict[str, Any]] = {}
    corr_rep: dict[str, dict[str, float]] = {}

    eval_keys = [
        "r5_w5_l20_6ch__a20", "r5_w5_l20_6ch__a10", "r5_w5_l20_6ch__p20",
        "r5_w5_l30_6ch__a20", "r5_w5_l30_6ch__a10", "r5_w5_l30_6ch__p20",
        "r5_w5_l20_a158__a20", "r5_w5_l20_a158__a10", "r5_w5_l20_a158__p20",
        "r5_blend_l30_a158__a20", "r5_blend_l20_a158__a20",
    ]
    for b in ("r5_blend_l30_m30__a20", "r5_blend_l30_a158_m30__a20", "base_w5", "r4_mp_w5_a158", "m30_60d"):
        if b in panels:
            eval_keys.append(b)

    ic_ir_summary: dict[str, dict[str, Any]] = {}
    for pool in pools:
        yearly_ic_20d[pool] = {k: _yearly_rankic(panels[k], ret_20d, masks[pool]) for k in eval_keys}
        yearly_ic_10d[pool] = {k: _yearly_rankic(panels[k], ret_10d, masks[pool]) for k in eval_keys if k.endswith("__a10") or k.endswith("__a20")}
        if pool in prism_panels:
            yearly_ic_20d[pool]["prism_vq_mix"] = _yearly_rankic(prism_panels[pool], ret_20d, masks[pool])

        ic_ir_summary[pool] = {}
        m = masks[pool]
        r20_m = ret_20d.where(m) if m is not None else ret_20d
        r10_m = ret_10d.where(m) if m is not None else ret_10d
        r20_rk, r10_rk = r20_m.rank(axis=1), r10_m.rank(axis=1)
        ic_cands = [(k, panels[k]) for k in eval_keys] + ([("prism_vq_mix", prism_panels[pool])] if pool in prism_panels else [])
        for cname, sc in ic_cands:
            s = (sc.where(m) if m is not None else sc).rank(axis=1)
            c20 = s.corrwith(r20_rk, axis=1).dropna()
            c10 = s.corrwith(r10_rk, axis=1).dropna()
            c20_20 = c20.loc[c20.index >= "2020-01-01"]
            c10_20 = c10.loc[c10.index >= "2020-01-01"]
            ic_ir_summary[pool][cname] = {
                "ric20_full": round(float(c20.mean()), 4), "ir20_full": round(float(c20.mean() / c20.std()), 3),
                "ric20_2020": round(float(c20_20.mean()), 4), "ir20_2020": round(float(c20_20.mean() / c20_20.std()), 3),
                "ric10_2020": round(float(c10_20.mean()), 4), "ir10_2020": round(float(c10_20.mean() / c10_20.std()), 3),
            }

        corr_rep[pool] = {
            "l20_a20_vs_l30_a20": round(_cs_spearman_mean(panels["r5_w5_l20_6ch__a20"], panels["r5_w5_l30_6ch__a20"], masks[pool]), 4),
            "l20_a20_vs_a158_a20": round(_cs_spearman_mean(panels["r5_w5_l20_6ch__a20"], panels["r5_w5_l20_a158__a20"], masks[pool]), 4),
            "l30_a20_vs_a158_a20": round(_cs_spearman_mean(panels["r5_w5_l30_6ch__a20"], panels["r5_w5_l20_a158__a20"], masks[pool]), 4),
            "l20_a20_vs_a10": round(_cs_spearman_mean(panels["r5_w5_l20_6ch__a20"], panels["r5_w5_l20_6ch__a10"], masks[pool]), 4),
            "a158_a20_vs_a10": round(_cs_spearman_mean(panels["r5_w5_l20_a158__a20"], panels["r5_w5_l20_a158__a10"], masks[pool]), 4),
        }
        if "base_w5" in panels:
            corr_rep[pool]["l20_a20_vs_base_w5"] = round(_cs_spearman_mean(panels["r5_w5_l20_6ch__a20"], panels["base_w5"], masks[pool]), 4)
        if pool in prism_panels:
            corr_rep[pool]["a158_a20_vs_prism"] = round(_cs_spearman_mean(panels["r5_w5_l20_a158__a20"], prism_panels[pool], masks[pool]), 4)

    # 3. 官方 P13 回测 (纯 GILD 数据源): 月末 full & 2020+, realistic 2020+, 21相位 2020+, 以及双周频 (10日) 2020+
    bt_res: dict[str, Any] = {
        "month_end_optimistic": {},
        "month_end_realistic_2020": {},
        "phase21_optimistic_2020": {},
        "biweekly_10d_optimistic_2020": {},
    }
    bt_keys = [k for k in eval_keys if not k.endswith("__p20")]  # 三个模型的 a20 & a10 + 合成 + 基线
    for pool in pools:
        bt_res["month_end_optimistic"][pool] = {"full": {}, "from2020": {}}
        bt_res["month_end_realistic_2020"][pool] = {}
        bt_res["phase21_optimistic_2020"][pool] = {}
        bt_res["biweekly_10d_optimistic_2020"][pool] = {}

        cands = [(k, panels[k]) for k in bt_keys]
        if pool in prism_panels:
            cands.append(("prism_vq_mix", prism_panels[pool]))

        for cname, sc in cands:
            for win_name, start_dt in (("full", "2016-01-04"), ("from2020", "2020-01-01")):
                res = _run_bt(
                    sc, out_dir / "bt/opt_me" / pool / win_name / cname, pool, masks[pool], loader, start_dt,
                    constraints="optimistic", rebalance_mode="month_end", rebalance_period=21, fuzzy=False,
                    include_yearly=(win_name == "full"),
                )
                bt_res["month_end_optimistic"][pool][win_name][cname] = res
            bt_res["month_end_realistic_2020"][pool][cname] = _run_bt(
                sc, out_dir / "bt/real_me_2020" / pool / cname, pool, masks[pool], loader, "2020-01-01",
                constraints="realistic", rebalance_mode="month_end", rebalance_period=21, fuzzy=False,
            )
            res_p21 = _run_bt(
                sc, out_dir / "bt/opt_p21_2020" / pool / cname, pool, masks[pool], loader, "2020-01-01",
                constraints="optimistic", rebalance_mode="fixed_interval", rebalance_period=21, fuzzy=True,
            )
            bt_res["phase21_optimistic_2020"][pool][cname] = res_p21
            t30, g10 = res_p21.get("top30", {}), res_p21.get("group_top", {})
            _log(f"  [P21-2020 GILD] {pool}/{cname}: T30 rel={t30.get('rel_ann')} IR={t30.get('ir')} rMDD={t30.get('rel_mdd')} | G10 rel={g10.get('rel_ann')} IR={g10.get('ir')}")

            # 对 3 个 r5 模型的 a20 与 a10 额外测试 10 日双周频 (fuzzy 10相位均值, 公平检验 10d α 因子!)
            if cname.startswith("r5_w5_"):
                res_bw = _run_bt(
                    sc, out_dir / "bt/opt_bw10_2020" / pool / cname, pool, masks[pool], loader, "2020-01-01",
                    constraints="optimistic", rebalance_mode="fixed_interval", rebalance_period=10, fuzzy=True,
                )
                bt_res["biweekly_10d_optimistic_2020"][pool][cname] = res_bw

    # 额外在四池对比三个 r5 模型的 pred_total (y_common + y_alpha) vs alpha (y_alpha)
    decomp_cmp = {}
    for pool in pools:
        decomp_cmp[pool] = {}
        for arm in arms:
            decomp_cmp[pool][arm] = {}
            for tag in ("a20", "a10", "p20"):
                k = f"{arm}__{tag}"
                if tag in ("a20", "a10"):
                    decomp_cmp[pool][arm][tag] = bt_res["phase21_optimistic_2020"][pool][k]
                else:
                    decomp_cmp[pool][arm][tag] = _run_bt(
                        panels[k], out_dir / "bt/decomp_p21" / pool / k, pool, masks[pool], loader, "2020-01-01",
                        constraints="optimistic", rebalance_mode="fixed_interval", rebalance_period=21, fuzzy=True,
                    )

    report = {
        "data_source": "pure_gild_normal_quant_2016_2026_12_02",
        "cloud_ic_summary": cloud_ic,
        "ic_ir_summary": ic_ir_summary,
        "decay_and_autocorr": decay_stats,
        "yearly_rankic_20d": yearly_ic_20d,
        "yearly_rankic_10d": yearly_ic_10d,
        "cross_sectional_rank_corr": corr_rep,
        "backtest": bt_res,
        "alpha_vs_total_p21_all_pools": decomp_cmp,
    }
    out_json = out_dir / "r5_gild_ablation_report.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    _log(f"✅ r5 纯 GILD 评测完成 -> {out_json}")


if __name__ == "__main__":
    main()
