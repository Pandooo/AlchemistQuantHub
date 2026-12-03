"""r2: 第二轮 10 个候选 (SPEC.4.6, 0.2.0 事前登记)。结构固定独立打分; E1–E4 逐风格递进 × {普通, 规模分层} + D0 / D1 的规模分层对照。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402

OUT = L.PROJ / "rounds" / "r2" / "results"
OUT.mkdir(parents=True, exist_ok=True)
P = L.build_cache()
E = L.Engine(P)
zc: dict = {}
cands = [("D0", L.DESIGNS["D0"], "ind"), ("D0", L.DESIGNS["D0"], "ind_sn"), ("D1", L.DESIGNS["D1"], "ind_sn")]
for k, d in L.DESIGNS_R2.items():
    cands += [(k, d, "ind"), (k, d, "ind_sn")]
rows, full = [], {}
for dn, design, stn in cands:
    S = L.style_scores(P, design, zc)
    r = E.evaluate(S, stn)
    m = r["metrics"]
    name = f"{dn}-{stn}"
    full[name] = m
    r["idx"].assign(bench=E.bench).to_csv(OUT / f"index_ret_daily_{name}.csv", encoding="utf-8")
    rows.append({"候选": name, "选股": L.STRUCT_CN[stn], "通过项": m["n_pass"], "①截面解释力比": round(m["c1_xs_ratio"], 2), "②宽基": round(m["c2_broad_median"], 2),
                 "③行业": round(m["c3_sw_median"], 2), "⑤最大相关": round(m["c5_max_pair_corr"], 2), "⑥行业归属": m["c6_industry_hits"],
                 "⑦阶段命中": f"{m['c7_stage_hit']}/{m['c7_stage_total']}", "⑧最差估值漂移": round(m["c8_min_val_drift"], 1),
                 "⑧辅_相对全域最差": min(m["aux_val_drift_vs_universe"].values()), "⑨最差加权一致": round(m["c9_min_weight_consistency"], 2),
                 "未过": "".join(k[1] for k, v in m["pass"].items() if not v)})
    print(rows[-1], flush=True)
T = pd.DataFrame(rows)
T.to_csv(OUT / "candidates_table.csv", index=False, encoding="utf-8")
(OUT / "r2_summary.json").write_text(json.dumps(full, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 250)
print("\n" + T.to_string(index=False))
for k in ("D0-ind", "E4-ind", "E4-ind_sn"):
    m = full[k]
    print(f"\n{k}\n  相关 {m['pair_corr']}\n  加权一致 {m['weight_consistency']}\n  估值漂移 {m['val_drift']} 相对全域 {m['aux_val_drift_vs_universe']}\n  表现 {m['perf']}\n  锚点 {m['anchors']}\n  宽基 {m['broad']}\n  未命中 {m['stage_miss']}\n  行业 { {a: b['实际'] for a, b in m['industry'].items()} }")
