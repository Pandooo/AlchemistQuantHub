"""回看周期与特征数量的复核 (SPEC §4.15 一 / 二, E11)。只读已有的时段特征, 不取新数。

lookback  3 / 6 / 12 个月 / 全部历史 四档回看: 样本外 AUC、权重稳定性、市场级序列在月初的台阶 → e11_lookback_*.csv
kcurve    前向选择在 2024 年上走到 15 个, 留出段 (2025-01 起) 逐个前缀评价 → e11_kcurve.csv

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/market_checks.py lookback
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/market_checks.py kcurve
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import intraday as I  # noqa: E402
import market as M  # noqa: E402

OUT = M.OUT
WINDOWS = (3, 6, 12, "all")
DIM = {**{f: "撤单节拍" for f in I.BEAT}, **{f: "存活时长" for f in I.LIFE}, **{f: "委托金额" for f in I.SIZE}, **{f: "成交结局" for f in I.FILL},
       **{f: "撤单占比" for f in I.CANC}, **{f: "挂单价位" for f in I.PRICE}, **{f: "对手结构" for f in I.HIT}}


def train_months(months: list[str], tm: str, win, lag: int = 0) -> list[str] | None:
    prev = [m for m in months if m < M.month_add(tm, -lag)]
    if win == "all":
        return prev if len(prev) >= 3 else None
    return prev[-win:] if len(prev) >= win else None


def lookback() -> None:
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
    narrow = json.loads((OUT / "e10_select.json").read_text(encoding="utf-8"))["narrow"]
    bags, wide = M.load([I.DAY])
    day = wide.xs(I.DAY, level="w")
    months = sorted(bags["month"].unique())
    auc_rows, coef_rows, mk = [], [], []
    for win in WINDOWS:
        for tm in [m for m in months if m >= M.FIRST_TEST]:
            tr0, tr1 = train_months(months, tm, win), train_months(months, tm, win, 1)
            if tr0 is None:
                continue
            f0 = M.Frame(bags, wide, day, tm, tr_months=tr0)
            f1 = M.Frame(bags, wide, day, tm, tr_months=tr1) if tr1 is not None else None
            te_l, xl = f0.x_day()
            ctrl = f0.te[~f0.te["is_listed"]]
            fw = day.reindex(ctrl.index)
            x0 = f0.x(ctrl.index, fw); x1 = f1.x(ctrl.index, fw) if f1 is not None else None
            cur = pd.DataFrame({"date": ctrl["date"].to_numpy()})
            for (g, s_), t in zip(M.TG, M.TN):
                c = M.cols(s_, narrow)
                m0 = M.lr(f0.xtr[:, c], f0.ytr[t]); yte = te_l[f"has_{t}"].to_numpy()
                auc_rows.append({"回看": str(win), "检验月": tm, "目标": t, "训练票日": len(f0.tr), "完整模型": M.auc(yte, m0.decision_function(xl[:, c])),
                                 "仅委托特征": M.auc(yte, xl[:, c[M.NS:]] @ m0.coef_[0][M.NS:])})
                coef_rows.append({"回看": str(win), "检验月": tm, "目标": t, **dict(zip(narrow, m0.coef_[0][M.NS:]))})
                ok = fw[f"{s_}__n_ord"].to_numpy() >= I.MIN_ORDERS
                cur[f"a_{t}"] = np.where(ok, x0[:, c[M.NS:]] @ m0.coef_[0][M.NS:], np.nan)
                if f1 is not None:
                    cur[f"b_{t}"] = np.where(ok, x1[:, c[M.NS:]] @ M.lr(f1.xtr[:, c], f1.ytr[t]).coef_[0][M.NS:], np.nan)
            d = cur.groupby("date").mean().reset_index(); d.insert(0, "回看", str(win)); mk.append(d)
        print(f"回看 {win} 完成", flush=True)
    a = pd.DataFrame(auc_rows); a.to_csv(OUT / "e11_lookback_auc.csv", index=False)
    co = pd.DataFrame(coef_rows); co.to_csv(OUT / "e11_lookback_coef.csv", index=False)
    mk = pd.concat(mk, ignore_index=True); mk.to_parquet(OUT / "e11_lookback_series.parquet", index=False)

    for name, lo, wins in (("27 个检验月 (2024-01 起): 3 对 6 对 全部历史", "2024-01", ["3", "6", "all"]), ("21 个检验月 (2024-07 起): 四档", "2024-07", ["3", "6", "12", "all"])):
        sub = a[(a["检验月"] >= lo) & a["回看"].isin(wins)]
        print(f"\n==== 样本外 AUC, {name} ====")
        for col in ("完整模型", "仅委托特征"):
            t = sub.pivot_table(index="目标", columns="回看", values=col).reindex(M.TN)[wins]; t.loc["平均"] = t.mean()
            print(f"[{col}]"); print(t.round(3).to_string())
        base = sub[sub["回看"] == "3"].set_index(["检验月", "目标"])["完整模型"]
        for w in wins[1:]:
            d = (sub[sub["回看"] == w].set_index(["检验月", "目标"])["完整模型"] - base).groupby("检验月").mean()
            print(f"回看 {w} − 回看 3 (完整模型, 逐月 8 目标平均): {d.mean():+.4f}, t {M.tstat(d):.1f}, 为正月数 {int((d > 0).sum())}/{len(d)}")
    print("\n==== 权重稳定性 (2024-07 起 21 个月; 7 个特征 × 8 个目标 共 56 个权重) ====")
    rows = []
    for w in ("3", "6", "12", "all"):
        c = co[(co["回看"] == w) & (co["检验月"] >= "2024-07")]
        g = c.groupby("目标")[narrow]
        same = g.apply(lambda d: (np.sign(d) == np.sign(d.mean())).mean())
        rows.append({"回看": w, "同号月份占比_平均": same.to_numpy().mean(), "全部月份同号的权重数": int((same.to_numpy() == 1).sum()), "同号不足 80% 的权重数": int((same.to_numpy() < 0.8).sum()),
                     "逐月标准差_平均": g.std().to_numpy().mean(), "相邻两月权重变动_平均": c.sort_values("检验月").groupby("目标")[narrow].diff().abs().to_numpy()[~np.isnan(c.sort_values("检验月").groupby("目标")[narrow].diff().to_numpy())].mean()})
    print(pd.DataFrame(rows).round(3).to_string(index=False))
    print("\n==== 月初换模型的台阶 (单模型拼接; 每月头 5 个交易日 |当月模型 − 上月模型| 的中位数 ÷ 序列逐日变动标准差; 2024-07 起) ====")
    rows = {}
    for w in ("3", "6", "12", "all"):
        d = mk[(mk["回看"] == w) & (mk["date"] >= "2024-07-01")].set_index("date").sort_index()
        month = pd.Series(d.index.strftime("%Y-%m"), index=d.index)
        head = month.groupby(month).head(5).index
        rows[w] = {t: ((d[f"a_{t}"] - d[f"b_{t}"]).reindex(head).abs().median() / d[f"a_{t}"].diff().std()) for t in M.TN}
    jt = pd.DataFrame(rows); jt.loc["超过 0.5 的条数"] = (jt > 0.5).sum(); jt.to_csv(OUT / "e11_lookback_jump.csv")
    print(jt.round(2).to_string())
    print("\n各档序列与 3 个月档的相关 (逐日水平, 2024-07 起):")
    piv = {w: mk[(mk["回看"] == w) & (mk["date"] >= "2024-07-01")].set_index("date") for w in ("3", "6", "12", "all")}
    print(pd.DataFrame({w: {t: piv["3"][f"a_{t}"].corr(piv[w][f"a_{t}"]) for t in M.TN} for w in ("6", "12", "all")}).round(2).to_string())
    print("\n各档序列的年均值 (看跨年漂移): 量化买 / 机构买 / 拉萨系买")
    for t in ("quant_buy", "inst_buy", "lasa_buy"):
        print(t, {w: piv[w][f"a_{t}"].groupby(piv[w].index.year).mean().round(2).to_dict() for w in ("3", "6", "12", "all")})


def kcurve() -> None:
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
    bags, wide = M.load([I.DAY])
    day = wide.xs(I.DAY, level="w")
    frames = {}
    for tm in [m for m in M.test_months(bags) if m >= M.FIRST_TEST]:
        f = M.Frame(bags, wide, day, tm)
        te, xte = f.x_day()
        frames[tm] = (f, xte, {t: te[f"has_{t}"].to_numpy() for t in M.TN})

    def score(feats: list[str], ms: list[str]) -> pd.DataFrame:
        rows = []
        for tm in ms:
            f, xte, yte = frames[tm]
            for (g, s_), t in zip(M.TG, M.TN):
                c = M.cols(s_, feats)
                rows.append({"检验月": tm, "目标": t, "auc": M.auc(yte[t], M.lr(f.xtr[:, c], f.ytr[t]).decision_function(xte[:, c]))})
        return pd.DataFrame(rows)

    sel = [m for m in frames if m in M.SEL]; hold = [m for m in frames if m >= "2025-01"]
    chosen = json.loads((OUT / "e10_select.json").read_text(encoding="utf-8"))["narrow"]     # 前 7 个沿用已定的顺序
    cur = score(chosen, sel)["auc"].mean()
    while len(chosen) < 15:
        cand = {f: score(chosen + [f], sel)["auc"].mean() for f in I.FEATS if f not in chosen}
        best = max(cand, key=cand.get)
        print(f"第 {len(chosen) + 1} 个: {best} ({DIM[best]}), 选择段增益 {cand[best] - cur:+.4f}", flush=True)
        chosen.append(best); cur = cand[best]
    rows = []
    base_h = None
    for k in list(range(0, 16)) + [len(I.FEATS)]:
        feats = chosen[:k] if k <= 15 else list(I.FEATS)
        s_, h_ = score(feats, sel), score(feats, hold)
        ht = h_.groupby("目标")["auc"].mean().reindex(M.TN)
        if k == 7:
            base_h, base_m = ht, h_.groupby("检验月")["auc"].mean()
        rows.append({"k": k, "新进特征": "(只用日线基准量)" if k == 0 else chosen[k - 1] if k <= 15 else "(全部)", "维度": "" if k == 0 or k > 15 else DIM[chosen[k - 1]],
                     "选择段": s_["auc"].mean(), "留出段": h_["auc"].mean(), **{t: ht[t] for t in M.TN},
                     "_m": h_.groupby("检验月")["auc"].mean()})
    t = pd.DataFrame(rows)
    t["相对7个"] = t["留出段"] - float(t.loc[t["k"] == 7, "留出段"].iloc[0])
    t["提升的目标数"] = [int((pd.Series({x: r[x] for x in M.TN}) > base_h).sum()) for _, r in t.iterrows()]
    t["逐月t"] = [M.tstat(r["_m"] - base_m) if r["k"] != 7 else np.nan for _, r in t.iterrows()]
    t = t.drop(columns="_m"); t.to_csv(OUT / "e11_kcurve.csv", index=False)
    print("\n==== 特征数量曲线 (样本外平均 AUC; 留出段 = 2025-01 起 15 个月) ====")
    print(t.round(4).to_string(index=False))
    ok = t[(t["k"] > 7) & (t["相对7个"] >= 0.005) & (t["提升的目标数"] >= 6)]
    print(f"\n预设判定: 留出段相对 7 个提升 ≥ 0.005 且至少 6 个目标提升的 k: {ok['k'].tolist() or '无'} ⇒ {'扩到 ' + str(int(ok['k'].min())) + ' 个' if len(ok) else '维持 7 个'}")
    print("7 个里各维度的个数:", pd.Series([DIM[f] for f in chosen[:7]]).value_counts().to_dict(), "| 候选 29 个各维度:", pd.Series(list(DIM.values())).value_counts().to_dict())


if __name__ == "__main__":
    {"lookback": lookback, "kcurve": kcurve}[sys.argv[1]]()
