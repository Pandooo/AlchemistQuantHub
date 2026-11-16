"""全周期扩展的四项检验 (SPEC §4.9, E5)。检验月分三段: 留出段 (主结论) / 选择段 (2024 年选清单用过) / 过渡段。

A  清单留出验证: 特征清单冻结为 E4 的 58 个 (取自 2024 年的备份, 不重选), 看留出段上相对「只用状态」与「E3 的 44 个」的样本外 AUC。
B  清单稳定性: 留出段上重跑单特征筛选, 与选择段比 (单特征增量的秩相关 / 两段都通过的个数 / 选择段前 10 在留出段的排名)。
C  方向稳定性: E4 方向表里的特征, 逐月偏秩相关与 2024 年方向同号的月数 (2024 年以外的月份单列)。
D  逐步前向选择: 只在选择段上选 (每步加入使四个目标平均 AUC 最高的特征, 单步提升 < 0.002 即停), 拿到留出段评价。

输入: logs/runs/lhb_l2_trial/{bags.parquet, e2_base.parquet, e2_f9f10.parquet, dims_<日>.parquet, dims2_<日>.parquet, snapshot_2024/e4_*.csv}
从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/full.py            # A B C D 全部
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/full.py A C        # 只跑指定项
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/{e5_merged.csv, e5_single_monthly.csv, e5_single.csv, e5_directions.csv, e5_forward_steps.csv, e5_forward.csv}
"""

from __future__ import annotations

import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import QuantileTransformer

sys.path.insert(0, str(Path(__file__).parent))
import dims_eval as D  # noqa: E402
import features as F  # noqa: E402
import rolling as R  # noqa: E402
import screen as S  # noqa: E402

warnings.filterwarnings("ignore")
OUT = F.OUT
SNAP = OUT / "snapshot_2024"
TG = S.TG
STATE = list(R.STATE)
SEL = [f"2024-{m:02d}" for m in range(4, 13)]
TRANS = ["2024-01", "2024-02", "2024-03"]
SEGS = ["留出段", "选择段", "过渡段"]
MIN_GAIN, MAX_STEPS = 0.002, 30

E2_COLS = [f"{s}__{f}" for s in ("buy", "sell") for f in F.FEATS]
E3_COLS = E2_COLS + [c for dim in D.DIMS for c in D.cols_of(dim)]
ALL_COLS = STATE + [c for f in S.FAMILY_OF for c in S.cols_of(f)]


def seg_of(m: str) -> str:
    return "选择段" if m in SEL else "过渡段" if m in TRANS else "留出段"


class Month:
    """一个检验月: 缩放只在训练窗上学 (逐列分位数变换, 与 screen.fit_auc 逐值相同), 变换后的列缓存起来反复用。"""

    def __init__(self, tm: str, tr: pd.DataFrame, te: pd.DataFrame):
        self.tm, self.seg, self.n_tr, self.n_te = tm, seg_of(tm), len(tr), len(te)
        med = tr[ALL_COLS].median().fillna(0.0)
        qt = QuantileTransformer(n_quantiles=min(200, len(tr)), output_distribution="uniform", random_state=0)
        self.xtr = qt.fit_transform(tr[ALL_COLS].fillna(med).to_numpy(dtype=float)) - 0.5
        self.xte = qt.transform(te[ALL_COLS].fillna(med).to_numpy(dtype=float)) - 0.5
        self.ix = {c: i for i, c in enumerate(ALL_COLS)}
        self.ytr = {t: tr[f"has_{t}"].to_numpy() for t in TG}
        self.yte = {t: te[f"has_{t}"].to_numpy() for t in TG}

    def auc(self, cols: list[str]) -> dict:
        j = [self.ix[c] for c in cols]
        a, b = self.xtr[:, j], self.xte[:, j]
        return {t: roc_auc_score(self.yte[t], LogisticRegression(C=1.0, max_iter=3000).fit(a, self.ytr[t]).predict_proba(b)[:, 1]) for t in TG}


def load() -> tuple[pd.DataFrame, pd.DataFrame, list[Month]]:
    extra = D.load_dims().merge(S.load_dims2(), on=["date", "thscode"], how="inner")
    base_days = set(pd.read_parquet(OUT / "e2_base.parquet", columns=["date"])["date"].unique())
    days = sorted(set(extra["date"].unique()) & base_days)
    bags = pd.read_parquet(OUT / "bags.parquet")
    bags = bags[bags["date"].isin(days)]
    per_m = bags.groupby("month")["date"].nunique()
    print(f"交易日 {len(days)}; 票-日 {len(bags)} (上榜 {int(bags['is_listed'].sum())}); 月份 {per_m.index[0]} ~ {per_m.index[-1]} ({len(per_m)} 个)", flush=True)
    months = [Month(tm, tr, te) for tm, tr, te in S.frames(bags, extra)]
    cnt = pd.Series([m.seg for m in months]).value_counts()
    print(f"检验月 {months[0].tm} ~ {months[-1].tm} 共 {len(months)} 个: " + ", ".join(f"{k} {cnt.get(k, 0)}" for k in SEGS), flush=True)
    return bags, extra, months


def seg_table(m: pd.DataFrame, value: str = "AUC") -> pd.DataFrame:
    piv = m.pivot_table(index=["段", "模型"], columns="目标", values=value, sort=False)[TG]
    piv["平均"] = piv.mean(axis=1)
    return piv.reindex(SEGS, level=0)


def diff_line(m: pd.DataFrame, a: str, b: str, seg: str) -> str:
    if not (m["段"] == seg).any():
        return f"  {seg}: 没有检验月"
    x = m[(m["段"] == seg)].pivot_table(index=["检验月", "目标"], columns="模型", values="AUC")
    d =(x[a] - x[b]).unstack("目标")[TG]
    avg = d.mean(axis=1)
    return (f"  {seg} ({len(d)} 个月) 「{a}」−「{b}」: " + "  ".join(f"{t} {d[t].mean():+.4f} (t {S.tstat(d[t]):.1f}, 正 {int((d[t] > 0).sum())}/{len(d)})" for t in TG)
            + f"  | 四目标平均 {avg.mean():+.4f} (t {S.tstat(avg):.1f})")


def part_a(months: list[Month]) -> None:
    kept = pd.read_csv(SNAP / "e4_kept.csv")
    kept = list(kept.loc[kept["保留"], "特征"])
    specs = {"只用状态": STATE, "E2 的 10 个": STATE + E2_COLS, "E3 的 44 个": STATE + E3_COLS,
             f"E4 保留的 {len(kept)} 个": STATE + [c for f in kept for c in S.cols_of(f)]}
    k58 = f"E4 保留的 {len(kept)} 个"
    rows = []
    for mo in months:
        for name, cols in specs.items():
            a = mo.auc(cols)
            rows += [{"检验月": mo.tm, "段": mo.seg, "模型": name, "目标": t, "AUC": a[t], "检验n": mo.n_te} for t in TG]
    m = pd.DataFrame(rows)
    m.to_csv(OUT / "e5_merged.csv", index=False)
    print("\n==== A 清单留出验证: 样本外 AUC (各段检验月平均; 清单冻结为 2024 年选出的那批) ====")
    print(seg_table(m).round(4).to_string())
    for seg in SEGS:
        print(diff_line(m, k58, "只用状态", seg))
    for seg in SEGS:
        print(diff_line(m, k58, "E3 的 44 个", seg))
    for seg in SEGS:
        print(diff_line(m, "E3 的 44 个", "只用状态", seg))
    old = pd.read_csv(SNAP / "e4_merged.csv")
    oldp = old.pivot_table(index="模型", columns="目标", values="AUC", sort=False)[TG]
    newp = m[m["段"] == "选择段"].pivot_table(index="模型", columns="目标", values="AUC", sort=False)[TG]
    print("\n抽样口径改动的核对 —— 选择段四目标平均 AUC: 本次 " + ", ".join(f"{k} {v:.4f}" for k, v in newp.mean(axis=1).items())
          + " | E4 记录 " + ", ".join(f"{k[:12]} {v:.4f}" for k, v in oldp.mean(axis=1).items()))
    piv = m[m["模型"].isin(["只用状态", k58])].pivot_table(index="检验月", columns=["模型", "目标"], values="AUC")
    print("\n逐月样本外 AUC:"); print(piv.round(3).to_string())


def part_b(months: list[Month]) -> None:
    rows = []
    t0 = time.time()
    for mo in months:
        base = mo.auc(STATE)
        for f in S.FAMILY_OF:
            a = mo.auc(STATE + S.cols_of(f))
            rows += [{"检验月": mo.tm, "段": mo.seg, "特征": f, "目标": t, "增量": a[t] - base[t]} for t in TG]
        print(f"单特征筛选 {mo.tm} 完成 ({time.time() - t0:.0f} 秒)", flush=True)
    m = pd.DataFrame(rows)
    m.to_csv(OUT / "e5_single_monthly.csv", index=False)
    out = {}
    for seg in ("选择段", "留出段"):
        recs = []
        for f, g in m[m["段"] == seg].groupby("特征", sort=False):
            inc = {t: g.loc[g["目标"] == t, "增量"] for t in TG}
            n_ok = sum(int(x.mean() > 0 and S.tstat(x) > 2) for x in inc.values())
            recs.append({"特征": f, "家族": S.FAMILY_OF[f], f"{seg}_平均增量": float(np.mean([x.mean() for x in inc.values()])), f"{seg}_显著目标数": n_ok, f"{seg}_通过": n_ok >= 2})
        out[seg] = pd.DataFrame(recs).set_index("特征")
    s = out["选择段"].join(out["留出段"].drop(columns="家族"))
    for seg in ("选择段", "留出段"):
        s[f"{seg}_排名"] = s[f"{seg}_平均增量"].rank(ascending=False).astype(int)
    kept = pd.read_csv(SNAP / "e4_kept.csv")
    s["在58个清单里"] = s.index.isin(kept.loc[kept["保留"], "特征"])
    s.to_csv(OUT / "e5_single.csv")
    rho = spearmanr(s["选择段_平均增量"], s["留出段_平均增量"]).correlation
    both = int((s["选择段_通过"] & s["留出段_通过"]).sum())
    print("\n==== B 清单稳定性: 单特征筛选在选择段与留出段的对比 ====")
    print(f"107 个特征的单特征增量, 两段之间的秩相关 {rho:.3f}")
    print(f"通过个数: 选择段 {int(s['选择段_通过'].sum())}, 留出段 {int(s['留出段_通过'].sum())}, 两段都通过 {both}; 只在选择段通过 {int((s['选择段_通过'] & ~s['留出段_通过']).sum())}, 只在留出段通过 {int((~s['选择段_通过'] & s['留出段_通过']).sum())}")
    k = s[s["在58个清单里"]]
    print(f"58 个清单里, 留出段仍通过的 {int(k['留出段_通过'].sum())} 个; 留出段平均增量 ≤ 0 的 {int((k['留出段_平均增量'] <= 0).sum())} 个")
    fam = s.groupby("家族", sort=False).agg(特征数=("选择段_通过", "size"), 选择段通过=("选择段_通过", "sum"), 留出段通过=("留出段_通过", "sum"),
                                          选择段最好=("选择段_平均增量", "max"), 留出段最好=("留出段_平均增量", "max"))
    print("\n按家族:"); print(fam.round(4).to_string())
    cols = ["家族", "选择段_平均增量", "选择段_排名", "留出段_平均增量", "留出段_排名", "留出段_显著目标数", "留出段_通过"]
    print("\n选择段排名前 15 的特征在留出段:"); print(s.sort_values("选择段_排名")[cols].head(15).round(4).to_string())
    print("\n留出段排名前 15 的特征:"); print(s.sort_values("留出段_排名")[cols].head(15).round(4).to_string())


def part_c(bags: pd.DataFrame, extra: pd.DataFrame) -> None:
    ref = pd.read_csv(SNAP / "e4_directions.csv")
    lst = R.labels(bags[bags["is_listed"]].merge(R.wide_features(R.FULL), on=["date", "thscode"], how="left").merge(extra, on=["date", "thscode"], how="left"))
    months = sorted(lst["month"].unique())
    out_of_2024 = np.array([not m.startswith("2024") for m in months])
    rows = []
    for _, r in ref.iterrows():
        f = r["特征"]
        for g in ("inst", "lasa"):
            for side in ("buy", "sell"):
                col = f"bag__{f}" if f in S.BAG_LEVEL else f"{side}__{f}"
                mc = D.monthly(lst, col, f"comp_{g}_{side}")
                ok = np.isfinite(mc) & out_of_2024
                sign = np.sign(r[f"{g}_{side}"])
                rows.append({"家族": r["家族"], "特征": f, "目标": f"{g}_{side}", "2024年系数": r[f"{g}_{side}"],
                             "2024年以外月均系数": float(np.nanmean(mc[ok])) if ok.any() else np.nan,
                             "2024年以外同号月": int((np.sign(mc[ok]) == sign).sum()), "2024年以外月数": int(ok.sum())})
    t = pd.DataFrame(rows)
    t["同号占比"] = t["2024年以外同号月"] / t["2024年以外月数"]
    t.to_csv(OUT / "e5_directions.csv", index=False)
    strong = t[t["2024年系数"].abs() >= 0.1]
    print("\n==== C 方向稳定性: 2024 年定下的方向, 在 2024 年以外的月份是否同号 ====")
    print(f"2024 年系数绝对值 ≥ 0.1 的 (特征, 目标) 共 {len(strong)} 对: 2024 年以外同号月占比 ≥ 八成的 {int((strong['同号占比'] >= 0.8).sum())} 对, 全部同号的 {int((strong['同号占比'] == 1).sum())} 对, 不足一半的 {int((strong['同号占比'] < 0.5).sum())} 对")
    piv = t.pivot_table(index=["家族", "特征"], columns="目标", values=["2024年系数", "2024年以外月均系数", "同号占比"], sort=False)
    top = list(ref["特征"].head(20))
    show = piv.loc[[i for i in piv.index if i[1] in top]]
    pd.set_option("display.width", 300)
    print("\n2024 年单特征增量最大的 20 个 (2024 年系数 / 2024 年以外月均系数 / 同号占比):"); print(show.round(2).to_string())
    weak = strong[strong["同号占比"] < 0.5]
    if len(weak):
        print("\n方向没站住的:"); print(weak.round(3).to_string(index=False))


def part_d(months: list[Month]) -> None:
    sel = [m for m in months if m.seg == "选择段"]

    def score(cols: list[str]) -> float:
        return float(np.mean([v for m in sel for v in m.auc(cols).values()]))

    chosen, cur, best, steps = [], list(STATE), None, []
    best = score(cur)
    print(f"\n==== D 逐步前向选择 (只在选择段上选; 起点只用状态 {best:.4f}) ====", flush=True)
    t0 = time.time()
    while len(chosen) < MAX_STEPS:
        cand = {f: score(cur + S.cols_of(f)) for f in S.FAMILY_OF if f not in chosen}
        f = max(cand, key=cand.get)
        gain = cand[f] - best
        if gain < MIN_GAIN:
            print(f"  第 {len(chosen) + 1} 步最好的是 {f} (+{gain:.4f}) < {MIN_GAIN}, 停", flush=True)
            break
        chosen.append(f); cur += S.cols_of(f); best = cand[f]
        steps.append({"步": len(chosen), "特征": f, "家族": S.FAMILY_OF[f], "选择段平均AUC": best, "单步提升": gain})
        print(f"  第 {len(chosen)} 步 + {f} ({S.FAMILY_OF[f]}) → {best:.4f} (+{gain:.4f}) [{time.time() - t0:.0f} 秒]", flush=True)
    pd.DataFrame(steps).to_csv(OUT / "e5_forward_steps.csv", index=False)

    kept = pd.read_csv(SNAP / "e4_kept.csv")
    kept = list(kept.loc[kept["保留"], "特征"])
    specs = {"只用状态": STATE, f"前向选出的 {len(chosen)} 个": list(cur)}
    for k in (3, 5, 10):
        if k < len(chosen):
            specs[f"前向的前 {k} 个"] = STATE + [c for f in chosen[:k] for c in S.cols_of(f)]
    specs["E3 的 44 个"] = STATE + E3_COLS
    specs[f"E4 保留的 {len(kept)} 个"] = STATE + [c for f in kept for c in S.cols_of(f)]
    rows = []
    for mo in months:
        for name, cols in specs.items():
            a = mo.auc(cols)
            rows += [{"检验月": mo.tm, "段": mo.seg, "模型": name, "目标": t, "AUC": a[t]} for t in TG]
    m = pd.DataFrame(rows)
    m.to_csv(OUT / "e5_forward.csv", index=False)
    print("\n前向清单的样本外 AUC (选择只用了选择段, 留出段只看这一次):")
    print(seg_table(m).round(4).to_string())
    for seg in ("留出段", "过渡段"):
        print(diff_line(m, f"前向选出的 {len(chosen)} 个", f"E4 保留的 {len(kept)} 个", seg))
        print(diff_line(m, f"前向选出的 {len(chosen)} 个", "只用状态", seg))


def main() -> None:
    parts = [a for a in sys.argv[1:] if a in "ABCD"] or list("ABCD")
    pd.set_option("display.width", 300); pd.set_option("display.max_rows", 300); pd.set_option("display.max_columns", 60)
    bags, extra, months = load()
    if "A" in parts:
        part_a(months)
    if "B" in parts:
        part_b(months)
    if "C" in parts:
        part_c(bags, extra)
    if "D" in parts:
        part_d(months)


if __name__ == "__main__":
    main()
