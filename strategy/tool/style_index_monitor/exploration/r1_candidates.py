"""r1: 描述符诊断 + 12 个候选 (4 设计 × 3 结构) 的九项判据。规约 SPEC.4.2 / 4.3 (0.1.0, 事前登记)。

用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/style_index_monitor/exploration/r1_candidates.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402

OUT = L.PROJ / "rounds" / "r1" / "results"
OUT.mkdir(parents=True, exist_ok=True)
P = L.build_cache()
E = L.Engine(P)
univ = P["univ"]
print("基准 (中证全指全收益) 年化对数收益 %:", round(float(np.log1p(E.bench_m).mean() * 1200), 2), flush=True)

# ── 描述符诊断 ──
zc: dict = {}
S0 = L.style_scores(P, L.DESIGNS["D0"], zc)
keys = [k for k in L.DESC_SIGN if k != "M3"]
for k in keys:
    L.style_scores(P, {"x": [[k]]}, zc)
diag = []
sub = P["sig"][::6]
for k in keys:
    x = L.get_desc(P, k)
    cov = float((x.where(univ).notna().sum(axis=1) / univ.sum(axis=1)).mean())
    row = {"编号": k, "描述符": L.DESC_CN[k], "方向": "+" if L.DESC_SIGN[k] > 0 else "−", "覆盖率": round(cov, 3)}
    for s in L.STYLES:
        row[f"与初版{L.CN[s]}相关"] = round(float(np.nanmean([zc[k].loc[t].corr(S0[s].loc[t]) for t in sub])), 2)
    diag.append(row)
diag = pd.DataFrame(diag)
diag.to_csv(OUT / "descriptor_diagnostics.csv", index=False, encoding="utf-8")
zmat = {k: zc[k] for k in keys}
cm = pd.DataFrame({a: {b: float(np.nanmean([zmat[a].loc[t].corr(zmat[b].loc[t]) for t in sub[::2]])) for b in keys} for a in keys}).round(2)
cm.to_csv(OUT / "descriptor_corr.csv", encoding="utf-8")
print(diag.to_string(index=False), flush=True)

# ── 12 个候选 ──
rows, full = [], {}
for dn, design in L.DESIGNS.items():
    S = L.style_scores(P, design, zc)
    sc = pd.DataFrame({a: {b: float(np.nanmean([S[a].loc[t].corr(S[b].loc[t]) for t in sub])) for b in L.STYLES} for a in L.STYLES}).round(2)
    for stn in ("ind", "axis", "excl"):
        r = E.evaluate(S, stn)
        m = r["metrics"]
        name = f"{dn}-{stn}"
        full[name] = {**m, "score_corr": sc.to_dict()}
        r["idx"].assign(bench=E.bench).to_csv(OUT / f"index_ret_daily_{name}.csv", encoding="utf-8")
        rows.append({"候选": name, "设计": L.DESIGN_CN[dn], "结构": L.STRUCT_CN[stn], "通过项": m["n_pass"],
                     "①截面解释力比": round(m["c1_xs_ratio"], 2), "②宽基": round(m["c2_broad_median"], 2), "③行业": round(m["c3_sw_median"], 2),
                     "④残差CV": round(m["c4_resid_cv"], 3), "⑤最大相关": round(m["c5_max_pair_corr"], 2), "⑥行业归属": m["c6_industry_hits"],
                     "⑦阶段命中": f"{m['c7_stage_hit']}/{m['c7_stage_total']}", "⑧最差估值漂移": round(m["c8_min_val_drift"], 1),
                     "⑨最差加权一致": round(m["c9_min_weight_consistency"], 2), "残差市值占比": round(m["resid_mv_share_mean"], 2),
                     "未过": "".join(k[1] for k, v in m["pass"].items() if not v)})
        print(rows[-1], flush=True)
T = pd.DataFrame(rows)
T.to_csv(OUT / "candidates_table.csv", index=False, encoding="utf-8")
(OUT / "r1_summary.json").write_text(json.dumps(full, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print("\n" + T.to_string(index=False))
