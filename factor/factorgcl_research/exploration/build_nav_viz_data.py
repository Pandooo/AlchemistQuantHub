#!/usr/bin/env python3
"""合并云端 r5_trifreq 净值曲线与本地 r5_eval 基线净值曲线，生成看板数据 JSON。"""
from __future__ import annotations

import json
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path("/Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/rounds")
CLOUD_JSON = ROOT / "r5_trifreq/eval/trifreq_nav_cloud.json"
TRIFREQ_REPORT = ROOT / "r5_trifreq/eval/r5_trifreq_gild_report.json"
EVAL_REPORT = ROOT / "r5_eval/r5_gild_ablation_report.json"
EVAL_BT = ROOT / "r5_eval/bt"
OUT_JSON = ROOT / "r5_trifreq/eval/trifreq_nav_viz_data.json"

POOLS = ["all_market", "hs300", "csi500", "csi1000"]
MODES = ["p21", "mef", "rl2"]

MODE_TO_TRIFREQ_KEY = {"p21": "p21", "mef": "me_full", "rl2": "real_2020"}
MODE_TO_EVAL_KEY = {
    "p21": "phase21_optimistic_2020",
    "mef": "month_end_optimistic",
    "rl2": "month_end_realistic_2020",
}

LOCAL_BASELINES = [
    ("r5_w5_l20_a158__a20", "w5_l20_a158"),
    ("prism_vq_mix", "prism_vq_mix"),
    ("base_w5", "base_w5"),
]

MODEL_META = [
    {"id": "quad_p20", "label": "四频合体 (三频6ch+周158)", "short": "quad_p20", "group": "ensemble", "defaultOn": True, "colorVar": "--chart-1", "width": 2.6, "dash": []},
    {"id": "trifreq_p20", "label": "三频合体 6ch (p20)", "short": "trifreq_p20", "group": "ensemble", "defaultOn": True, "colorVar": "--chart-2", "width": 2.6, "dash": []},
    {"id": "trifreq_mix_ap20", "label": "三频混合 (a20+p20)", "short": "trifreq_mix", "group": "ensemble", "defaultOn": False, "colorVar": "--chart-3", "width": 2.0, "dash": []},
    {"id": "trifreq_a20", "label": "三频纯特质 (a20)", "short": "trifreq_a20", "group": "ensemble", "defaultOn": True, "colorVar": "--chart-4", "width": 2.0, "dash": []},
    {"id": "w5_l30__p20", "label": "单周线 150d (6ch)", "short": "w5_l30", "group": "single", "defaultOn": True, "colorVar": "--chart-5", "width": 1.6, "dash": [5, 3]},
    {"id": "d1_l60__p20", "label": "单日线 60d (6ch)", "short": "d1_l60", "group": "single", "defaultOn": False, "colorVar": "--chart-6", "width": 1.5, "dash": [5, 3]},
    {"id": "m30_l480__p20", "label": "单30分 60d (6ch)", "short": "m30_l480", "group": "single", "defaultOn": False, "colorVar": "--chart-3", "width": 1.5, "dash": [3, 3]},
    {"id": "w5_l20_a158", "label": "单周线 100d (Alpha158)", "short": "w5_a158", "group": "single", "defaultOn": True, "colorVar": "--chart-4", "width": 1.7, "dash": [4, 2]},
    {"id": "prism_vq_mix", "label": "PRISM_VQ_MIX 标杆", "short": "PRISM_VQ", "group": "baseline", "defaultOn": True, "colorVar": "--muted-foreground", "width": 1.8, "dash": [6, 4]},
    {"id": "base_w5", "label": "原版单周线 base_w5", "short": "base_w5", "group": "baseline", "defaultOn": False, "colorVar": "--muted-foreground", "width": 1.3, "dash": [2, 3]},
]


def _pick_indices(n: int, step: int = 2) -> list[int]:
    idx = list(range(0, n, step))
    if idx[-1] != n - 1:
        idx.append(n - 1)
    return idx


def _extract_nav_metrics(nav: np.ndarray, dates: list[str]) -> dict:
    n = len(nav)
    if n < 2:
        return {}
    peak = np.maximum.accumulate(nav)
    dd = nav / peak - 1.0
    rel_mdd = float(np.min(dd))
    # Approximate annualized excess from daily nav ratio using 242 trading days
    years = max((n - 1) / 242.0, 1e-6)
    rel_ann = float(nav[-1] ** (1.0 / years) - 1.0)
    rets = nav[1:] / np.maximum(nav[:-1], 1e-9) - 1.0
    ir = float(np.mean(rets) / (np.std(rets, ddof=1) + 1e-12) * np.sqrt(242.0))
    return {"rel_ann": round(rel_ann, 4), "ir": round(ir, 4), "rel_mdd": round(rel_mdd, 4)}


def _local_nav_path(mode: str, pool: str, src_name: str) -> Path:
    if mode == "p21":
        return EVAL_BT / "opt_p21_2020" / pool / src_name / "long_nav.parquet"
    if mode == "mef":
        return EVAL_BT / "opt_me" / pool / "full" / src_name / "long_nav.parquet"
    return EVAL_BT / "real_me_2020" / pool / src_name / "long_nav.parquet"


def main() -> None:
    cloud = json.loads(CLOUD_JSON.read_text())
    trifreq_rep = json.loads(TRIFREQ_REPORT.read_text())
    eval_rep = json.loads(EVAL_REPORT.read_text())

    out: dict = {
        "meta": {
            "title": "FactorGCL r5 三频定价模型 · 纯聚源 P13 回测净值可视化",
            "data_source": "纯聚源 gild_normal_quant (30m 为米筐+聚源复权零差对齐) · P13 口径 (T+1 收盘调仓, 单边千 1.5)",
            "generated_at": "2026-12-09",
            "models": MODEL_META,
            "pools": [
                {"id": "all_market", "label": "全市场 (All Market)"},
                {"id": "hs300", "label": "沪深 300 (HS300)"},
                {"id": "csi500", "label": "中证 500 (CSI500)"},
                {"id": "csi1000", "label": "中证 1000 (CSI1000)"},
            ],
            "modes": [
                {"id": "p21", "label": "P21 21相位 (2020+)", "desc": "21 个月度相位等权滚动，消除单月择时噪音，2020-01 至 2026-12"},
                {"id": "mef", "label": "ME11y 11年全样本 (2016–2026)", "desc": "11 年全样本月末调仓，完整穿越 2016–2026 多轮牛熊周期"},
                {"id": "rl2", "label": "REAL20 现实约束 (2020+)", "desc": "剔除涨跌停/停牌/低流动性等可交易约束的月末调仓，2020-01 至 2026-12"},
            ],
        },
        "dates": {},
        "series": {},
        "metrics": {},
        "ic": {},
    }

    # Build IC lookup per pool & model
    for pool in POOLS:
        out["ic"][pool] = {}
        for m, vals in trifreq_rep.get("ic_ir_summary", {}).get(pool, {}).items():
            out["ic"][pool][m] = {
                "ric_11y": round(float(vals["ric20_11y"]), 4) if vals.get("ric20_11y") is not None else None,
                "ir_11y": round(float(vals["ir20_11y"]), 3) if vals.get("ir20_11y") is not None else None,
                "ric_2020": round(float(vals["ric20_2020"]), 4) if vals.get("ric20_2020") is not None else None,
                "ir_2020": round(float(vals["ir20_2020"]), 3) if vals.get("ir20_2020") is not None else None,
            }
        for src_name, dst_name in LOCAL_BASELINES:
            vals = eval_rep.get("ic_ir_summary", {}).get(pool, {}).get(src_name, {})
            r11 = vals.get("ric20_11y", vals.get("ric20_full"))
            i11 = vals.get("ir20_11y", vals.get("ir20_full"))
            out["ic"][pool][dst_name] = {
                "ric_11y": round(float(r11), 4) if r11 is not None else None,
                "ir_11y": round(float(i11), 3) if i11 is not None else None,
                "ric_2020": round(float(vals["ric20_2020"]), 4) if vals.get("ric20_2020") is not None else None,
                "ir_2020": round(float(vals["ir20_2020"]), 3) if vals.get("ir20_2020") is not None else None,
            }

    for mode in MODES:
        out["dates"][mode] = {}
        out["series"][mode] = {}
        out["metrics"][mode] = {}
        t_mode_key = MODE_TO_TRIFREQ_KEY[mode]
        e_mode_key = MODE_TO_EVAL_KEY[mode]

        for pool in POOLS:
            full_dates: list[str] = cloud["dates"][mode][pool]
            idx = _pick_indices(len(full_dates), step=2)
            sampled_dates = [full_dates[i] for i in idx]
            out["dates"][mode][pool] = sampled_dates
            out["series"][mode][pool] = {}
            out["metrics"][mode][pool] = {}

            # 1. Cloud models
            for m, sdict in cloud["series"][mode][pool].items():
                t30_full = np.array(sdict["top30"], dtype=float)
                g10_full = np.array(sdict["g10"], dtype=float)
                out["series"][mode][pool][m] = {
                    "top30": [round(float(t30_full[i]), 4) for i in idx],
                    "g10": [round(float(g10_full[i]), 4) for i in idx],
                }
                mrep = trifreq_rep.get("backtest", {}).get(pool, {}).get(m, {}).get(t_mode_key, {})
                out["metrics"][mode][pool][m] = {
                    "top30": {
                        "rel_ann": mrep.get("top30", {}).get("rel_ann"),
                        "ir": mrep.get("top30", {}).get("ir"),
                        "rel_mdd": mrep.get("top30", {}).get("rel_mdd"),
                        "abs_ann": mrep.get("top30", {}).get("abs_ann"),
                        "yearly_rel": mrep.get("top30", {}).get("yearly_rel"),
                    },
                    "g10": {
                        "rel_ann": mrep.get("group_top", {}).get("rel_ann"),
                        "ir": mrep.get("group_top", {}).get("ir"),
                        "rel_mdd": mrep.get("group_top", {}).get("rel_mdd"),
                        "abs_ann": mrep.get("group_top", {}).get("abs_ann"),
                        "yearly_rel": mrep.get("group_top", {}).get("yearly_rel"),
                    },
                    "group_ann": mrep.get("group_ann"),
                }

            # 2. Local baselines
            ref_dt_idx = pd.to_datetime(full_dates)
            for src_name, dst_name in LOCAL_BASELINES:
                p = _local_nav_path(mode, pool, src_name)
                if not p.exists():
                    continue
                df = pd.read_parquet(p).sort_index()
                df = df.reindex(ref_dt_idx).ffill().bfill()
                t30 = df["top30_relative_nav"].to_numpy(dtype=float)
                g10 = df["group_top_relative_nav"].to_numpy(dtype=float)
                if np.isfinite(t30[0]) and t30[0] > 0:
                    t30 = t30 / t30[0]
                if np.isfinite(g10[0]) and g10[0] > 0:
                    g10 = g10 / g10[0]
                out["series"][mode][pool][dst_name] = {
                    "top30": [round(float(t30[i]), 4) for i in idx],
                    "g10": [round(float(g10[i]), 4) for i in idx],
                }
                if mode == "mef":
                    mrep = eval_rep.get("backtest", {}).get(e_mode_key, {}).get(pool, {}).get("full", {}).get(src_name, {})
                else:
                    mrep = eval_rep.get("backtest", {}).get(e_mode_key, {}).get(pool, {}).get(src_name, {})
                out["metrics"][mode][pool][dst_name] = {
                    "top30": {
                        "rel_ann": mrep.get("top30", {}).get("rel_ann"),
                        "ir": mrep.get("top30", {}).get("ir"),
                        "rel_mdd": mrep.get("top30", {}).get("rel_mdd"),
                        "abs_ann": mrep.get("top30", {}).get("abs_ann"),
                        "yearly_rel": mrep.get("top30", {}).get("yearly_rel"),
                    },
                    "g10": {
                        "rel_ann": mrep.get("group_top", {}).get("rel_ann"),
                        "ir": mrep.get("group_top", {}).get("ir"),
                        "rel_mdd": mrep.get("group_top", {}).get("rel_mdd"),
                        "abs_ann": mrep.get("group_top", {}).get("abs_ann"),
                        "yearly_rel": mrep.get("group_top", {}).get("yearly_rel"),
                    },
                    "group_ann": mrep.get("group_ann"),
                }

    OUT_JSON.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
    print(f"SAVED {OUT_JSON} ({OUT_JSON.stat().st_size / 1024:.1f} KiB)")
    # Sanity print
    for pool in POOLS:
        m = out["metrics"]["p21"][pool]["quad_p20"]["top30"]
        m2 = out["metrics"]["p21"][pool]["trifreq_p20"]["top30"]
        m3 = out["metrics"]["p21"][pool]["prism_vq_mix"]["top30"]
        print(f"  {pool:10s} | quad_p20={m['rel_ann']} IR={m['ir']} | trifreq_p20={m2['rel_ann']} IR={m2['ir']} | prism={m3['rel_ann']} IR={m3['ir']}")


if __name__ == "__main__":
    main()
