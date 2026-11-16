"""试算结果的稳健性复核 (事后分析, 不改变 SPEC §8 的预设判定)。

疑点: 「某类席位金额 ÷ 当日成交额」同时含两层意思 —— 前五席位合计占成交多大比例 (集中度), 以及前五里各类席位怎么分 (构成)。
「其他营业部」在前五里占大头, 它的占比近似于前五集中度本身, 与订单的集中度特征相关可能是半机械的。两种拆法:

  A. 原标签不变, 控制变量里再加「同侧前五合计占成交额」
  B. 标签换成构成: 该类席位金额 ÷ 同侧前五合计金额

从项目根运行 (需先跑完 features.py):
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/robust.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import features as F  # noqa: E402


def main() -> None:
    bags = pd.read_parquet(F.OUT / "bags.parquet")
    feat = pd.read_parquet(F.OUT / "features.parquet")
    wide = feat.pivot(index=["date", "thscode"], columns="side")
    wide.columns = [f"{s}__{c}" for c, s in wide.columns]
    df = bags.merge(wide.reset_index(), on=["date", "thscode"], how="left")
    lst = df[df["is_listed"]].copy()
    for s in ("buy", "sell"):
        lst[f"top5_{s}"] = lst[[f"share_{g}_{s}" for g in F.GROUPS]].sum(axis=1)
        for g in F.GROUPS:
            lst[f"comp_{g}_{s}"] = lst[f"share_{g}_{s}"] / lst[f"top5_{s}"].where(lst[f"top5_{s}"] > 0)
    rng = np.random.default_rng(F.SEED)
    base_controls = list(F.CONTROLS)
    rows = []
    for hyp, label, side, f, sign in F.HYPOTHESES:
        col = f"{side}__{f}"
        F.CONTROLS[:] = base_controls
        o = F.partial_test(lst, col, label, rng)
        F.CONTROLS[:] = base_controls + [f"top5_{side}"]
        a = F.partial_test(lst, col, label, rng)
        a6 = F.partial_test(lst[lst["month"] == "2024-06"], col, label, rng)
        a10 = F.partial_test(lst[lst["month"] == "2024-10"], col, label, rng)
        F.CONTROLS[:] = base_controls
        comp = label.replace("share_", "comp_")
        b = F.partial_test(lst, col, comp, rng)
        b6 = F.partial_test(lst[lst["month"] == "2024-06"], col, comp, rng)
        b10 = F.partial_test(lst[lst["month"] == "2024-10"], col, comp, rng)
        ok = lambda r, r6, r10: f"{'成立' if np.sign(r['coef']) == sign and r['p'] < 0.05 else '不成立'}{'·两月同号' if np.sign(r6['coef']) == sign and np.sign(r10['coef']) == sign else ''}"
        rows.append({"假设": hyp, "标签": label.replace("share_", ""), "特征": f"{side}:{f}", "预期": "+" if sign > 0 else "−",
                     "原系数": o["coef"], "原p": o["p"],
                     "A加控前五集中度": a["coef"], "A_p": a["p"], "A_6月": a6["coef"], "A_10月": a10["coef"], "A判定": ok(a, a6, a10),
                     "B构成标签": b["coef"], "B_p": b["p"], "B_6月": b6["coef"], "B_10月": b10["coef"], "B判定": ok(b, b6, b10)})
    t = pd.DataFrame(rows)
    t.to_csv(F.OUT / "tests_robust.csv", index=False)
    pd.set_option("display.width", 260)
    print(t.round(4).to_string(index=False))
    for k in ("A判定", "B判定"):
        print(k, "成立", int(t[k].str.startswith("成立").sum()), "/ 9; 其中两月同号", int((t[k] == "成立·两月同号").sum()))

    # 构成标签下的全量披露 (特征 × 席位类别), 仅供观察
    allr = []
    for side in ("buy", "sell"):
        for f in F.FEATS:
            for g in F.GROUPS:
                r = F.partial_test(lst, f"{side}__{f}", f"comp_{g}_{side}", rng)
                r6 = F.partial_test(lst[lst["month"] == "2024-06"], f"{side}__{f}", f"comp_{g}_{side}", rng)
                r10 = F.partial_test(lst[lst["month"] == "2024-10"], f"{side}__{f}", f"comp_{g}_{side}", rng)
                allr.append({"方向": side, "特征": f, "席位": g, "系数": r["coef"], "p": r["p"], "6月": r6["coef"], "10月": r10["coef"]})
    a = pd.DataFrame(allr)
    a.to_csv(F.OUT / "tests_all_comp.csv", index=False)
    a["稳"] = (np.sign(a["6月"]) == np.sign(a["10月"])) & (a["p"] < 0.05)
    print(f"\n构成标签全量: 80 个组合里 p<0.05 的 {int((a['p'] < 0.05).sum())} 个, 其中两月同号 {int(a['稳'].sum())} 个")
    print(a.pivot_table(index=["方向", "特征"], columns="席位", values="系数").round(3).to_string())
    top = a[a["稳"]].reindex(a[a["稳"]]["系数"].abs().sort_values(ascending=False).index).head(14)
    print("\n两月同号且显著、系数绝对值最大的 14 个 (构成标签):")
    print(top.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
