#!/usr/bin/env python3
"""云端纯聚源 P13 回测预览: w5_l30_a158 (周线 150d Alpha158) + d1_l60_a158 (日线 60d Alpha158) 及同窗口 6ch 严格对照。

运行于 quant01 CPU (~/.venvs/aqh-cpu/bin/python), 产出:
  rounds/r5_a158_preview/preview_report.json   (全四池 × 四口径完整指标 + 十分组 + 20d RankIC/ICIR)
  rounds/r5_a158_preview/preview_nav.json      (紧凑日频超额净值曲线, 供本地一键生成交互式 Artifact 看板)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_r5_pricing as E5  # noqa: E402


def _log(msg: str) -> None:
    print(f"[preview-a158 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _rank_blend(panels: list[pd.DataFrame], weights: list[float] | None = None) -> pd.DataFrame:
    if weights is None:
        weights = [1.0] * len(panels)
    idx = panels[0].index
    cols = panels[0].columns
    for p in panels[1:]:
        idx = idx.intersection(p.index)
        cols = cols.intersection(p.columns)
    aligned = [p.reindex(index=idx, columns=cols) for p in panels]
    ok = aligned[0].notna()
    for p in aligned[1:]:
        ok = ok & p.notna()
    wsum = float(sum(weights))
    return sum((w / wsum) * p.where(ok).rank(axis=1, pct=True) for p, w in zip(aligned, weights))


def _pick_idx(n: int, step: int = 2) -> list[int]:
    idx = list(range(0, n, step))
    if idx[-1] != n - 1:
        idx.append(n - 1)
    return idx


def main() -> None:
    t0 = time.time()
    rounds_root = Path("/lakebase/panyue/workspace/aqh/factor/panyue/factorgcl_research/rounds")
    bundle_path = Path("/lakebase/panyue/workspace/aqh/factor/panyue/factorgcl_research/cache/pack_gild/gild_bt_bundle.npz")
    out_dir = rounds_root / "r5_a158_preview"
    out_dir.mkdir(parents=True, exist_ok=True)

    loader, px_adj, masks_full = E5._build_gild_loader(bundle_path)

    sources = {
        "w5_l30_a158": rounds_root / "r5_w5_l30_a158/preds/oos_ensemble.parquet",
        "d1_l60_a158": rounds_root / "r5_d1_l60_a158/preds/oos_ensemble.parquet",
        "w5_l20_a158": rounds_root / "r5_w5_l20_a158/preds/oos_ensemble.parquet",
        "w5_l30_6ch": rounds_root / "r5_w5_l30_6ch/preds/oos_ensemble.parquet",
        "d1_l60_6ch": rounds_root / "r5_d1_l60_6ch/preds/oos_ensemble.parquet",
    }
    panels: dict[str, pd.DataFrame] = {}
    for name, pq in sources.items():
        if not pq.exists():
            _log(f"跳过缺失源: {pq}")
            continue
        _log(f"加载 {name}...")
        panels[f"{name}__a20"] = E5._load_score_panel(pq, "alpha_20d")
        panels[f"{name}__p20"] = E5._load_score_panel(pq, "pred_20d")

    ref_idx = panels["w5_l30_a158__p20"].index
    ref_cols = panels["w5_l30_a158__p20"].columns
    for k in list(panels.keys()):
        panels[k] = panels[k].reindex(index=ref_idx, columns=ref_cols)

    # 合成预览组合: 周+日 158 双频 / 周线 6ch+158 双特征 / 周+日 6ch+158 四模
    panels["wd_a158__p20"] = _rank_blend([panels["w5_l30_a158__p20"], panels["d1_l60_a158__p20"]])
    panels["wd_a158__a20"] = _rank_blend([panels["w5_l30_a158__a20"], panels["d1_l60_a158__a20"]])
    panels["w5_l30_both__p20"] = _rank_blend([panels["w5_l30_a158__p20"], panels["w5_l30_6ch__p20"]])

    masks = {
        pool: (m.reindex(index=ref_idx, columns=ref_cols, fill_value=False) if m is not None else None)
        for pool, m in masks_full.items()
    }
    pools = ("all_market", "hs300", "csi500", "csi1000")
    ret_20d = (px_adj.shift(-21) / px_adj.shift(-1) - 1.0).reindex(index=ref_idx, columns=ref_cols)
    ret_10d = (px_adj.shift(-11) / px_adj.shift(-1) - 1.0).reindex(index=ref_idx, columns=ref_cols)

    eval_models = [
        "w5_l30_a158__p20",
        "w5_l30_a158__a20",
        "w5_l20_a158__p20",
        "w5_l20_a158__a20",
        "w5_l30_6ch__p20",
        "d1_l60_a158__p20",
        "d1_l60_a158__a20",
        "d1_l60_6ch__p20",
        "w5_l30_both__p20",
        "wd_a158__p20",
        "wd_a158__a20",
    ]
    eval_models = [m for m in eval_models if m in panels]

    # 1) 四池 IC / ICIR
    _log("1/2 计算四池 20d/10d RankIC 与 ICIR...")
    ic_summary: dict[str, dict[str, Any]] = {}
    for pool in pools:
        m = masks[pool]
        r20_rk = (ret_20d.where(m) if m is not None else ret_20d).rank(axis=1)
        r10_rk = (ret_10d.where(m) if m is not None else ret_10d).rank(axis=1)
        ic_summary[pool] = {}
        for cname in eval_models:
            sc = panels[cname]
            s_rk = (sc.where(m) if m is not None else sc).rank(axis=1)
            c20 = s_rk.corrwith(r20_rk, axis=1).dropna()
            c10 = s_rk.corrwith(r10_rk, axis=1).dropna()
            c20_20 = c20.loc[c20.index >= "2020-01-01"]
            c10_20 = c10.loc[c10.index >= "2020-01-01"]
            ic_summary[pool][cname] = {
                "ric_11y": round(float(c20.mean()), 4),
                "ir_11y": round(float(c20.mean() / c20.std()), 3),
                "ric_2020": round(float(c20_20.mean()), 4),
                "ir_2020": round(float(c20_20.mean() / c20_20.std()), 3),
                "ric10_2020": round(float(c10_20.mean()), 4),
            }

    # 2) 全四池 × 三主口径 (P21 / ME11y / REAL20) 纯 GILD P13 回测 + 提取净值曲线
    _log("2/2 运行全四池 P21 / ME11y / REAL20 纯 GILD P13 回测...")
    mode_specs = [
        ("p21", "2020-01-01", "optimistic", "fixed_interval", 21, True),
        ("mef", "2016-01-04", "optimistic", "month_end", 21, False),
        ("rl2", "2020-01-01", "realistic", "month_end", 21, False),
    ]
    nav_payload: dict[str, Any] = {
        "dates": {mk: {} for mk, *_ in mode_specs},
        "series": {mk: {p: {} for p in pools} for mk, *_ in mode_specs},
        "metrics": {mk: {p: {} for p in pools} for mk, *_ in mode_specs},
        "ic": ic_summary,
    }

    for pool in pools:
        for cname in eval_models:
            sc = panels[cname]
            res_line = []
            for mk, sdt, cons, rmode, rper, fuz in mode_specs:
                bdir = out_dir / "bt" / mk / pool / cname
                mrep = E5._run_bt(sc, bdir, pool, masks[pool], loader, sdt, cons, rmode, rper, fuz, include_yearly=(mk == "mef"))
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
                res_line.append(f"{mk}:T30={mrep['top30']['rel_ann']*100:+.2f}%({mrep['top30']['ir']:.2f})/G10={mrep['group_top']['rel_ann']*100:+.2f}%")
            _log(f"  [{pool:10s}] {cname:18s} | " + " | ".join(res_line))

    out_json = out_dir / "preview_nav.json"
    out_json.write_text(json.dumps(nav_payload, separators=(",", ":"), ensure_ascii=False))
    _log(f"✅ 完成! {out_json} ({out_json.stat().st_size/1024:.1f} KiB), 耗时 {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
