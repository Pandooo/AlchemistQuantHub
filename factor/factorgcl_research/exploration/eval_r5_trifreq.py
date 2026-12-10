#!/usr/bin/env python3
"""FactorGCL r5 周(w5_l30_6ch) + 日(d1_l60_6ch) + 30分(m30_l480_6ch) 完整 20d Alpha 模型合成与全四池纯 GILD P13 评测。

职责:
  1. 对三频 r5 模型 (w5_l30_6ch / d1_l60_6ch / m30_l480_6ch) 的 alpha_20d、alpha_10d、pred_20d 做统一纯 GILD 评估;
  2. 构建并落盘完整三频合成 20d Alpha 模型 (rounds/r5_trifreq/preds/oos_trifreq_ensemble.parquet):
     - trifreq_a20       = 等权截面秩均值 (w5_l30__a20, d1_l60__a20, m30_l480__a20)
     - trifreq_p20       = 等权截面秩均值 (w5_l30__p20, d1_l60__p20, m30_l480__p20)
     - trifreq_a20_w433  = 0.4*w5_l30__a20 + 0.3*d1_l60__a20 + 0.3*m30_l480__a20
     - trifreq_p20_w433  = 0.4*w5_l30__p20 + 0.3*d1_l60__p20 + 0.3*m30_l480__p20
     - trifreq_a20_plus_a158 = 四模型等权 (w5_l30__a20, d1_l60__a20, m30_l480__a20, w5_l20_a158__a20)
     - trifreq_p20_plus_a158 = 四模型等权 (w5_l30__p20, d1_l60__p20, m30_l480__p20, w5_l20_a158__p20)
  3. 全四池 (all_market / hs300 / csi500 / csi1000) 纯 GILD P13 回测:
     - 2020+ 21相位 (P21) / 11年月末 (ME11y) / 2020+ 月末 (ME20) / 2020+ 现实约束 (REAL20) / 2020+ 双周10日 (BW10);
     - 对照历史基线 (r2_m30_60d / base_w5 / r4_mp_w5_a158 / PRISM_VQ_MIX)。
"""

from __future__ import annotations

import argparse
import hashlib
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
    print(f"[eval-trifreq {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _weighted_rank_blend(panels: list[pd.DataFrame], weights: list[float]) -> pd.DataFrame:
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
    out = sum((w / wsum) * p.where(ok).rank(axis=1, pct=True) for p, w in zip(aligned, weights))
    return out


def _save_trifreq_parquet(named_panels: dict[str, pd.DataFrame], out_path: Path) -> str:
    """将合成因子面板按 (date, symbol) 长表落盘为标准 parquet 并返回 SHA-256。"""
    keys = list(named_panels.keys())
    ref = named_panels[keys[0]]
    # 用首列非 NaN 掩码定义有效 (date, symbol)
    valid_mask = ref.notna().to_numpy()
    di, si = np.nonzero(valid_mask)
    dates_s = ref.index.strftime("%Y-%m-%d").to_numpy()
    syms_s = ref.columns.to_numpy(dtype=str)
    data: dict[str, Any] = {"date": dates_s[di], "symbol": syms_s[si]}
    for k in keys:
        arr = named_panels[k].reindex(index=ref.index, columns=ref.columns).to_numpy(dtype=np.float32)
        data[k] = arr[di, si]
    df = pd.DataFrame(data)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".parquet.tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(out_path)
    return hashlib.sha256(out_path.read_bytes()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL r5 周+日+30分 完整 20d Alpha 模型合成与全四池纯 GILD P13 评测")
    ap.add_argument("--rounds-root", type=Path, default=E5.PROJECT / "rounds")
    ap.add_argument("--bundle-path", type=Path, default=E5.PROJECT / "rounds/r5_eval/gild_bt_bundle.npz")
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--prism-dir", type=Path, default=E5.PRISM_SCORES)
    args = ap.parse_args()

    t0 = time.time()
    rounds_root = args.rounds_root
    out_dir = args.out_dir or (rounds_root / "r5_trifreq")
    (out_dir / "preds").mkdir(parents=True, exist_ok=True)
    (out_dir / "eval").mkdir(parents=True, exist_ok=True)

    loader, px_adj, masks_full = E5._build_gild_loader(args.bundle_path)

    sources = {
        "w5_l30": rounds_root / "r5_w5_l30_6ch/preds/oos_ensemble.parquet",
        "d1_l60": rounds_root / "r5_d1_l60_6ch/preds/oos_ensemble.parquet",
        "m30_l480": rounds_root / "r5_m30_l480_6ch/preds/oos_ensemble.parquet",
        "w5_a158": rounds_root / "r5_w5_l20_a158/preds/oos_ensemble.parquet",
    }
    panels: dict[str, pd.DataFrame] = {}
    for name, pq in sources.items():
        assert pq.exists(), f"缺失集成预测: {pq}"
        _log(f"加载 {name}: {pq}")
        for col, tag in (("alpha_20d", "a20"), ("alpha_10d", "a10"), ("pred_20d", "p20")):
            panels[f"{name}__{tag}"] = E5._load_score_panel(pq, col)

    ref_idx = panels["w5_l30__a20"].index
    ref_cols = panels["w5_l30__a20"].columns
    for k in list(panels.keys()):
        panels[k] = panels[k].reindex(index=ref_idx, columns=ref_cols)

    # 构建完整周+日+30分合成模型
    panels["trifreq_a20"] = _weighted_rank_blend(
        [panels["w5_l30__a20"], panels["d1_l60__a20"], panels["m30_l480__a20"]], [1.0, 1.0, 1.0]
    )
    panels["trifreq_p20"] = _weighted_rank_blend(
        [panels["w5_l30__p20"], panels["d1_l60__p20"], panels["m30_l480__p20"]], [1.0, 1.0, 1.0]
    )
    panels["trifreq_a20_w433"] = _weighted_rank_blend(
        [panels["w5_l30__a20"], panels["d1_l60__a20"], panels["m30_l480__a20"]], [0.4, 0.3, 0.3]
    )
    panels["trifreq_p20_w433"] = _weighted_rank_blend(
        [panels["w5_l30__p20"], panels["d1_l60__p20"], panels["m30_l480__p20"]], [0.4, 0.3, 0.3]
    )
    # 混合头试探: 50% trifreq_a20 + 50% trifreq_p20 (平衡高 ICIR 去风格与定价总预测多头爆发力)
    panels["trifreq_mix_ap20"] = _weighted_rank_blend([panels["trifreq_a20"], panels["trifreq_p20"]], [0.5, 0.5])
    # 四模型对照 (+ w5_l20_a158 增强沪深300)
    panels["quad_a20"] = _weighted_rank_blend(
        [panels["w5_l30__a20"], panels["d1_l60__a20"], panels["m30_l480__a20"], panels["w5_a158__a20"]],
        [1.0, 1.0, 1.0, 1.0],
    )
    panels["quad_p20"] = _weighted_rank_blend(
        [panels["w5_l30__p20"], panels["d1_l60__p20"], panels["m30_l480__p20"], panels["w5_a158__p20"]],
        [1.0, 1.0, 1.0, 1.0],
    )

    # 落盘最终三频合成因子 parquet
    save_cols = {
        "trifreq_alpha_20d": panels["trifreq_a20"],
        "trifreq_pred_20d": panels["trifreq_p20"],
        "trifreq_mix_ap20": panels["trifreq_mix_ap20"],
        "w5_l30_a20": panels["w5_l30__a20"],
        "d1_l60_a20": panels["d1_l60__a20"],
        "m30_l480_a20": panels["m30_l480__a20"],
        "w5_l30_p20": panels["w5_l30__p20"],
        "d1_l60_p20": panels["d1_l60__p20"],
        "m30_l480_p20": panels["m30_l480__p20"],
    }
    ens_pq = out_dir / "preds/oos_trifreq_ensemble.parquet"
    ens_sha = _save_trifreq_parquet(save_cols, ens_pq)
    _log(f"三频合成因子已落盘 -> {ens_pq} (sha256={ens_sha[:16]})")

    # 历史对照基线 (仅在本地或云端存在时加载)
    for k, rel in (
        ("r2_m30_60d", "r2_m30_60d/preds/oos_ensemble.parquet"),
        ("base_w5", "r2_w5/preds/oos_ensemble.parquet"),
        ("r4_a158", "r4_mp_w5_a158/preds/oos_ensemble.parquet"),
    ):
        p = rounds_root / rel
        if p.exists():
            panels[k] = E5._load_score_panel(p, "pred_20d").reindex(index=ref_idx, columns=ref_cols)

    masks = {
        pool: (m.reindex(index=ref_idx, columns=ref_cols, fill_value=False) if m is not None else None)
        for pool, m in masks_full.items()
    }
    prism = {
        pool: E5._load_score_panel(args.prism_dir / fn, "pred").reindex(index=ref_idx, columns=ref_cols)
        for pool, fn in (
            ("all_market", "PRISM_VQ_MIX_allA.parquet"),
            ("hs300", "PRISM_VQ_MIX_csi300.parquet"),
            ("csi500", "PRISM_VQ_MIX_csi500.parquet"),
            ("csi1000", "PRISM_VQ_MIX_csi1000.parquet"),
        )
        if args.prism_dir is not None and (args.prism_dir / fn).exists()
    }

    # 1) 衰减与自相关
    _log("1/4 计算衰减曲线与自相关...")
    decay_keys = [
        "w5_l30__a20", "d1_l60__a20", "m30_l480__a20", "m30_l480__a10",
        "w5_l30__p20", "d1_l60__p20", "m30_l480__p20",
        "trifreq_a20", "trifreq_p20", "trifreq_mix_ap20", "quad_p20", "r2_m30_60d",
    ]
    decay_stats = {}
    for k in decay_keys:
        if k in panels:
            decay_stats[k] = {
                "ac5_2020": E5._signal_autocorr(panels[k], 5, "2020-01-01"),
                "ac21_2020": E5._signal_autocorr(panels[k], 21, "2020-01-01"),
                "decay_2020": E5._weekly_decay(panels[k], px_adj, "2020-01-01"),
                "decay_full": E5._weekly_decay(panels[k], px_adj, "2016-01-04"),
            }

    # 2) 四池相关性 & IC/ICIR & 逐年 RankIC
    _log("2/4 计算四池相关性、IC/ICIR 与逐年 RankIC...")
    pools = ("all_market", "hs300", "csi500", "csi1000")
    ret_20d = (px_adj.shift(-21) / px_adj.shift(-1) - 1.0).reindex(index=ref_idx, columns=ref_cols)
    ret_10d = (px_adj.shift(-11) / px_adj.shift(-1) - 1.0).reindex(index=ref_idx, columns=ref_cols)

    ic_keys = [
        "w5_l30__a20", "d1_l60__a20", "m30_l480__a20", "m30_l480__a10",
        "w5_l30__p20", "d1_l60__p20", "m30_l480__p20",
        "trifreq_a20", "trifreq_p20", "trifreq_a20_w433", "trifreq_p20_w433",
        "trifreq_mix_ap20", "quad_a20", "quad_p20",
        "r2_m30_60d", "base_w5", "r4_a158",
    ]
    ic_keys = [k for k in ic_keys if k in panels]

    ic_ir: dict[str, dict[str, Any]] = {}
    yearly_ic: dict[str, dict[str, Any]] = {}
    corrs: dict[str, dict[str, float]] = {}
    for pool in pools:
        m = masks[pool]
        corrs[pool] = {
            "w5_vs_d1_a20": round(E5._cs_spearman_mean(panels["w5_l30__a20"], panels["d1_l60__a20"], m), 4),
            "w5_vs_m30_a20": round(E5._cs_spearman_mean(panels["w5_l30__a20"], panels["m30_l480__a20"], m), 4),
            "d1_vs_m30_a20": round(E5._cs_spearman_mean(panels["d1_l60__a20"], panels["m30_l480__a20"], m), 4),
            "w5_vs_d1_p20": round(E5._cs_spearman_mean(panels["w5_l30__p20"], panels["d1_l60__p20"], m), 4),
            "w5_vs_m30_p20": round(E5._cs_spearman_mean(panels["w5_l30__p20"], panels["m30_l480__p20"], m), 4),
            "d1_vs_m30_p20": round(E5._cs_spearman_mean(panels["d1_l60__p20"], panels["m30_l480__p20"], m), 4),
        }
        if "r2_m30_60d" in panels:
            corrs[pool]["m30_r5_vs_r2"] = round(E5._cs_spearman_mean(panels["m30_l480__p20"], panels["r2_m30_60d"], m), 4)
        if pool in prism:
            corrs[pool]["trifreq_a20_vs_prism"] = round(E5._cs_spearman_mean(panels["trifreq_a20"], prism[pool], m), 4)
            corrs[pool]["trifreq_p20_vs_prism"] = round(E5._cs_spearman_mean(panels["trifreq_p20"], prism[pool], m), 4)

        r20_rk = (ret_20d.where(m) if m is not None else ret_20d).rank(axis=1)
        r10_rk = (ret_10d.where(m) if m is not None else ret_10d).rank(axis=1)
        ic_ir[pool] = {}
        yearly_ic[pool] = {}
        cands_ic = [(k, panels[k]) for k in ic_keys] + ([("prism_vq_mix", prism[pool])] if pool in prism else [])
        for cname, sc in cands_ic:
            s_rk = (sc.where(m) if m is not None else sc).rank(axis=1)
            c20 = s_rk.corrwith(r20_rk, axis=1).dropna()
            c10 = s_rk.corrwith(r10_rk, axis=1).dropna()
            c20_20 = c20.loc[c20.index >= "2020-01-01"]
            c10_20 = c10.loc[c10.index >= "2020-01-01"]
            ic_ir[pool][cname] = {
                "ric20_11y": round(float(c20.mean()), 4), "ir20_11y": round(float(c20.mean() / c20.std()), 3),
                "ric20_2020": round(float(c20_20.mean()), 4), "ir20_2020": round(float(c20_20.mean() / c20_20.std()), 3),
                "ric10_2020": round(float(c10_20.mean()), 4), "ir10_2020": round(float(c10_20.mean() / c10_20.std()), 3),
            }
            if cname in ("m30_l480__a20", "m30_l480__p20", "trifreq_a20", "trifreq_p20", "trifreq_mix_ap20", "quad_p20", "prism_vq_mix"):
                yearly_ic[pool][cname] = E5._yearly_rankic(sc, ret_20d, m)

    # 3) 官方纯 GILD P13 全四池回测
    _log("3/4 运行全四池纯 GILD P13 回测 (P21 / ME11y / ME20 / REAL20 / BW10)...")
    bt_keys = [
        "w5_l30__a20", "w5_l30__p20",
        "d1_l60__a20", "d1_l60__p20",
        "m30_l480__a20", "m30_l480__a10", "m30_l480__p20",
        "trifreq_a20", "trifreq_p20", "trifreq_a20_w433", "trifreq_p20_w433",
        "trifreq_mix_ap20", "quad_a20", "quad_p20",
        "r2_m30_60d", "base_w5",
    ]
    bt_keys = [k for k in bt_keys if k in panels]

    bt_res: dict[str, Any] = {}
    for pool in pools:
        bt_res[pool] = {}
        cands = [(k, panels[k]) for k in bt_keys] + ([("prism_vq_mix", prism[pool])] if pool in prism else [])
        for cname, sc in cands:
            p21 = E5._run_bt(sc, out_dir / "eval/bt/p21" / pool / cname, pool, masks[pool], loader, "2020-01-01", "optimistic", "fixed_interval", 21, True)
            mef = E5._run_bt(sc, out_dir / "eval/bt/mef" / pool / cname, pool, masks[pool], loader, "2016-01-04", "optimistic", "month_end", 21, False, include_yearly=True)
            me2 = E5._run_bt(sc, out_dir / "eval/bt/me2" / pool / cname, pool, masks[pool], loader, "2020-01-01", "optimistic", "month_end", 21, False)
            rl2 = E5._run_bt(sc, out_dir / "eval/bt/rl2" / pool / cname, pool, masks[pool], loader, "2020-01-01", "realistic", "month_end", 21, False)
            bw10 = (
                E5._run_bt(sc, out_dir / "eval/bt/bw10" / pool / cname, pool, masks[pool], loader, "2020-01-01", "optimistic", "fixed_interval", 10, True)
                if cname in ("m30_l480__a20", "m30_l480__a10", "m30_l480__p20", "trifreq_a20", "trifreq_p20", "trifreq_mix_ap20")
                else None
            )
            bt_res[pool][cname] = {"p21": p21, "me_full": mef, "me_2020": me2, "real_2020": rl2, "bw10_2020": bw10}
            t30, g10 = p21["top30"], p21["group_top"]
            rt30, rg10 = rl2["top30"], rl2["group_top"]
            _log(
                f"  [{pool:10s}] {cname:18s} | P21 T30={t30['rel_ann']:+.4f}({t30['ir']:.2f},{t30['rel_mdd']:.3f}) G10={g10['rel_ann']:+.4f}({g10['ir']:.2f}) "
                f"| ME11y={mef['top30']['rel_ann']:+.4f}({mef['top30']['ir']:.2f}) | REAL20 T30={rt30['rel_ann']:+.4f}({rt30['ir']:.2f}) G10={rg10['rel_ann']:+.4f}({rg10['ir']:.2f})"
            )

    report = {
        "data_source": "pure_gild_normal_quant_daily_weekly_plus_rq30m_gild_adj",
        "trifreq_ensemble_parquet": str(ens_pq),
        "trifreq_ensemble_sha256": ens_sha,
        "decay_and_autocorr": decay_stats,
        "cross_sectional_rank_corr": corrs,
        "ic_ir_summary": ic_ir,
        "yearly_rankic_20d": yearly_ic,
        "backtest": bt_res,
        "elapsed_sec": round(time.time() - t0, 1),
    }
    out_json = out_dir / "eval/r5_trifreq_gild_report.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    _log(f"4/4 ✅ 完整三频评测落盘 -> {out_json} ({time.time()-t0:.1f}s)")


if __name__ == "__main__":
    main()
