"""r6b (描述性, 不用于挑选): 在第四轮的池上每次只加入一个新特征, 看它单独带来的变化。"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r6_gap_features as R  # noqa: E402  (重跑一次 r6 的全部计算, 约 2 分钟)
import style_lib as L  # noqa: E402
import pool as PL  # noqa: E402

rows = []
base = R.full["第四轮的池 42 个 (按解释力加权)"]
for s in L.STYLES:
    for k in PL.GAP[s]:
        pool = {ss: PL.POOL_R4[ss] + ([k] if ss == s else []) for ss in L.STYLES}
        S, W = R.p1_scheme(pool)
        m = R.E.evaluate({ss: S[ss].iloc[R.K0:] for ss in L.STYLES}, "ind")["metrics"]
        rows.append({"只加入": f"{L.CN[s]}: {L.DESC_CN[k]}", "入池规则": "入池" if k in R.admit[s] else "未入池",
                     "截面解释力比变化": round(m["c1_xs_ratio"] - base["c1_xs_ratio"], 3), "宽基变化": round(m["c2_broad_median"] - base["c2_broad_median"], 3),
                     "行业变化": round(m["c3_sw_median"] - base["c3_sw_median"], 3), "阶段命中": f"{m['c7_stage_hit']}/{m['c7_stage_total']}", "行业归属": m["c6_industry_hits"],
                     "低波红利×成长": m["pair_corr"]["低波红利×成长"], "残差市值占比": round(m["resid_mv_share_mean"], 2),
                     "该风格的锚": {"lvd": m["anchors"]["低波红利"].get("中证红利低波"), "micro": m["anchors"]["高波低流"].get("中证2000"),
                                "valq": m["anchors"]["价值"].get("中证消费"), "growth": m["anchors"]["成长"].get("创业板指")}[s],
                     "该风格超额": m["perf"][L.CN[s]]["年化超额"], "新增未命中": "；".join(x for x in m["stage_miss"] if x not in base["stage_miss"])})
T = pd.DataFrame(rows)
T.to_csv(R.OUT / "one_at_a_time.csv", index=False, encoding="utf-8")
pd.set_option("display.width", 260)
print("\n基准 (第四轮的池): 截面解释力比", round(base["c1_xs_ratio"], 3), "宽基", round(base["c2_broad_median"], 3), "行业", round(base["c3_sw_median"], 3), "阶段命中", f"{base['c7_stage_hit']}/{base['c7_stage_total']}")
print(T.to_string(index=False))
