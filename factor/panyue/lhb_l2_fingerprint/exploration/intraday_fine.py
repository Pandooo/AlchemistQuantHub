"""更短时段的识别检验: 30 分钟 8 个 / 10 分钟 24 个 (SPEC §4.12, E8)。

一  可用率: 各时段买卖至少一个方向委托达到 30 笔的占比。
二  单个时段单独识别: 每个时段自己建模, 样本外 AUC 对比只用状态; 两层各自的通过门槛; 提升保留比例随时段长度的变化。
三  加总契合: 全天模型原样用到各时段, 按委托金额在有效时段内加权平均, 与全天打分比。
四  涨停触板的事件对齐: 以首次触板所在 10 分钟块为零点, 前后各 6 块, 对比该类席位当晚在买入榜与不在的日子。

输入: logs/runs/lhb_l2_trial/{bags.parquet, win_2024<日>.parquet (须已追加更短两层), px_<日>.parquet, e7_by_window.csv}
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/{e8_scores.parquet, e8_by_window.csv, e8_additive.csv, e8_event.csv}
从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/intraday_fine.py [--tests]
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).parent))
import features as F  # noqa: E402
import intraday as I  # noqa: E402
import intraday_test as T  # noqa: E402
import quant as Q  # noqa: E402
import rolling as R  # noqa: E402
import screen as S  # noqa: E402

warnings.filterwarnings("ignore")
OUT = F.OUT
STATE, TG, WCOLS = T.STATE, T.TG, T.WCOLS
LAYERS = {"30 分钟": I.HALF, "10 分钟": I.TEN}
WS = I.HALF + I.TEN
REL = list(range(-6, 7))
CN = {f"{g}_{s}": f"{Q.CN[g]}{'买' if s == 'buy' else '卖'}" for g in Q.GROUPS for s in ("buy", "sell")}


def run(bags: pd.DataFrame, wide: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    months = sorted(bags["month"].unique())
    test_months = [m for m in months if all(R.month_add(m, -k) in months for k in range(1, R.TRAIN_MONTHS + 1))]
    X = lambda idx, k: pd.concat([bags.loc[idx, STATE], wide[k].loc[idx, WCOLS]], axis=1)
    lr = lambda: LogisticRegression(C=1.0, max_iter=3000)
    auc_rows, parts = [], []
    for tm in test_months:
        tr_m = [R.month_add(tm, -k) for k in range(1, R.TRAIN_MONTHS + 1)]
        tr, te = bags[bags["month"].isin(tr_m)], bags[bags["month"] == tm]
        sc = {c: te[c].to_numpy() for c in ["date", "thscode", "symbol", "month", "high", "limit_up"] + [f"has_{t}" for t in TG]}
        tf = T.fit_qt(tr[STATE]); xs_tr, xs_te = tf(tr[STATE]), tf(te[STATE])
        tf = T.fit_qt(X(tr.index, I.DAY)); xd_tr = tf(X(tr.index, I.DAY))
        xd_te = {k: tf(X(te.index, k)) for k in [I.DAY] + WS}
        own = {}
        for k in WS:
            t2 = T.fit_qt(X(tr.index, k)); own[k] = (t2(X(tr.index, k)), t2(X(te.index, k)))
            sc[f"amt{k}"] = wide[k].loc[te.index, "amt"].to_numpy()
            sc[f"ok{k}"] = (wide[k].loc[te.index, "nmax"].to_numpy() >= I.MIN_ORDERS)
        for t in TG:
            ytr, yte = tr[f"has_{t}"].to_numpy(), te[f"has_{t}"].to_numpy()
            ms, md = lr().fit(xs_tr, ytr), lr().fit(xd_tr, ytr)
            sc[f"s_{t}"] = ms.decision_function(xs_te)
            sc[f"zD_{t}"] = md.decision_function(xd_te[I.DAY])
            rec = {"检验月": tm, "目标": t, "只用状态": roc_auc_score(yte, sc[f"s_{t}"]), "全天28个": roc_auc_score(yte, sc[f"zD_{t}"])}
            for k in WS:
                sc[f"z{k}_{t}"] = md.decision_function(xd_te[k])
                sc[f"o{k}_{t}"] = lr().fit(own[k][0], ytr).decision_function(own[k][1])
                rec[k] = roc_auc_score(yte, sc[f"o{k}_{t}"])
            auc_rows.append(rec)
        parts.append(pd.DataFrame(sc))
        print(f"{tm} 完成 (训练 {len(tr)}, 检验 {len(te)})", flush=True)
    return pd.DataFrame(auc_rows), pd.concat(parts, ignore_index=True)


def part1(sc: pd.DataFrame) -> None:
    print("\n==== 一 可用率: 买卖至少一个方向委托达到 30 笔的占比 (检验月上榜票-日) ====")
    for name, ws in LAYERS.items():
        v = pd.Series({I.label(k): sc[f"ok{k}"].mean() for k in ws})
        print(f"[{name}] 平均 {v.mean():.3f}, 最低 {v.min():.3f} ({v.idxmin()})"); print("  " + ", ".join(f"{k} {x:.2f}" for k, x in v.items()))


def part2(a: pd.DataFrame, sc: pd.DataFrame) -> None:
    g = a.groupby("目标", sort=False)
    base, day = g["只用状态"].mean(), g["全天28个"].mean()
    out = []
    for name, ws in LAYERS.items():
        m = g[ws].mean().T
        tt = pd.DataFrame({t: [S.tstat(x[k] - x["只用状态"]) for k in ws] for t, x in g}, index=ws)
        inc = m.sub(base, axis=1)
        nsig = ((inc > 0) & (tt > 2)).sum(axis=1)
        tab = m.rename(columns=CN).round(3)
        tab.insert(0, "时段", [I.label(k) for k in ws]); tab["有效占比"] = [round(sc[f"ok{k}"].mean(), 2) for k in ws]; tab["显著目标数"] = nsig.to_numpy()
        print(f"\n==== 二 单个时段单独识别 [{name}] 样本外 AUC (该时段自己的模型; 只用状态: " + ", ".join(f"{CN[t]} {base[t]:.3f}" for t in TG) + ") ====")
        print(tab.to_string(index=False))
        npass = int((nsig >= 4).sum())
        need = len(ws) if name == "30 分钟" else 18
        print(f"预设判定: 至少 4 个目标显著的时段 {npass} / {len(ws)} (门槛 {need}) ⇒ {'通过' if npass >= need else '未通过'}")
        keep = inc.div(day - base, axis=1)
        # 只在有效时段内评价 (合并 9 个检验月): 该时段自己的模型 对比 只用状态
        cond = {}
        for t in TG:
            r = []
            for k in ws:
                d = sc[sc[f"ok{k}"]]
                y = d[f"has_{t}"]
                r.append(roc_auc_score(y, d[f"o{k}_{t}"]) - roc_auc_score(y, d[f"s_{t}"]))
            cond[t] = float(np.mean(r))
        for t in TG:
            out.append({"层": name, "目标": CN[t], "只用状态": base[t], "全天": day[t], "时段平均AUC": m[t].mean(), "最高": m[t].max(), "最低": m[t].min(),
                        "提升保留比例_平均": keep[t].mean(), "提升保留比例_最高": keep[t].max(), "显著时段数": int(((inc[t] > 0) & (tt[t] > 2)).sum()), "时段数": len(ws),
                        "有效时段内的增量(合并)": cond[t]})
        m.insert(0, "时段", [I.label(k) for k in ws]); m.insert(0, "层", name)
        m.to_csv(OUT / "e8_by_window.csv", index=False, mode="w" if name == "30 分钟" else "a", header=name == "30 分钟")
    e7 = pd.read_csv(OUT / "e7_by_window.csv", index_col=0)
    hr = [I.WINDOWS[k] for k in I.HOURS]
    h = pd.DataFrame({"层": "60 分钟", "目标": [CN[t] for t in e7.index], "只用状态": e7["只用状态"].to_numpy(), "全天": e7["全天"].to_numpy(), "时段平均AUC": e7[hr].mean(axis=1).to_numpy(),
                      "最高": e7[hr].max(axis=1).to_numpy(), "最低": e7[hr].min(axis=1).to_numpy(),
                      "提升保留比例_平均": (e7[hr].sub(e7["只用状态"], axis=0).div(e7["全天"] - e7["只用状态"], axis=0)).mean(axis=1).to_numpy()})
    t = pd.concat([h, pd.DataFrame(out)], ignore_index=True)
    t.to_csv(OUT / "e8_retention.csv", index=False)
    print("\n==== 二 (续) 提升保留比例随时段长度的变化 (单个时段拿到的提升 ÷ 全天拿到的提升; 60 分钟取 E7 的 4 个不重叠小时) ====")
    print(t.round(3).to_string(index=False))


def part3(sc: pd.DataFrame) -> None:
    rows = []
    for name, ws in LAYERS.items():
        ok = sc[[f"ok{k}" for k in ws]].to_numpy()
        amt = np.where(ok, sc[[f"amt{k}" for k in ws]].fillna(0).to_numpy(), 0.0)
        has = amt.sum(axis=1) > 0
        wgt = amt[has] / amt[has].sum(axis=1, keepdims=True)
        d = sc[has]
        for t in TG:
            z = np.where(ok[has], d[[f"z{k}_{t}" for k in ws]].to_numpy(), np.nan)
            zbar = np.nansum(z * wgt, axis=1)
            y, zd = d[f"has_{t}"], d[f"zD_{t}"]
            mon = pd.DataFrame({"m": d["month"].to_numpy(), "a": zbar, "b": zd.to_numpy()}).groupby("m").apply(lambda g: spearmanr(g["a"], g["b"]).correlation)
            rec = {"层": name, "目标": CN[t], "票日": int(has.sum()), "秩相关_加总对全天": spearmanr(zbar, zd).correlation, "逐月最低": mon.min(),
                   "AUC_全天打分": roc_auc_score(y, zd), "AUC_加总打分": roc_auc_score(y, zbar), "AUC_等权平均": roc_auc_score(y, np.nanmean(z, axis=1)),
                   "AUC_最大时段": roc_auc_score(y, np.nanmax(z, axis=1)), "AUC_最小时段": roc_auc_score(y, np.nanmin(z, axis=1))}
            rec["通过"] = bool(rec["秩相关_加总对全天"] >= 0.8 and rec["AUC_加总打分"] >= rec["AUC_全天打分"] - 0.02)
            rows.append(rec)
    t = pd.DataFrame(rows); t.to_csv(OUT / "e8_additive.csv", index=False)
    print("\n==== 三 加总契合: 全天模型用到各时段, 按委托金额在有效时段内加权平均, 与全天打分比 ====")
    print(t.round(3).to_string(index=False))
    for name in LAYERS:
        n = int(t.loc[t["层"] == name, "通过"].sum())
        print(f"预设判定 [{name}] (6 个目标至少 4 个通过): {n} 个 ⇒ {'通过' if n >= 4 else '未通过'}")


def part4(sc: pd.DataFrame, balanced: bool = False) -> None:
    """balanced = 只取首次触板在第 6–17 块的日子 (前后各 6 块都在交易时段内), 前后比的是同一批票-日。"""
    tag = "_balanced" if balanced else ""
    up = sc[sc["high"] >= sc["limit_up"] - 1e-6].copy()
    first = []
    for d, g in up.groupby("date"):
        px = pd.read_parquet(OUT / f"px_{d:%Y%m%d}.parquet", columns=["thscode", "bucket", "last_px"]).merge(g[["thscode", "limit_up"]], on="thscode")
        hit = px[px["last_px"] >= px["limit_up"] - 1e-6].groupby("thscode")["bucket"].min()
        first.append(pd.DataFrame({"date": d, "thscode": hit.index, "hit_blk": (hit.to_numpy() // 200).astype(int)}))
    first = pd.concat(first, ignore_index=True)
    pos = sc.reset_index().merge(first, on=["date", "thscode"], how="inner")
    if balanced:
        pos = pos[(pos["hit_blk"] >= 6) & (pos["hit_blk"] <= 17)]
    idx, hb = pos["index"].to_numpy(), pos["hit_blk"].to_numpy()
    print(f"\n==== 四 涨停触板的事件对齐 (10 分钟块; 零点 = 首次触板所在块){' [平衡样本: 首次触板在 10:30–14:00]' if balanced else ''} ====\n触及涨停的上榜票-日 {len(pos)} 个; 首次触板在开盘后 10 分钟内的 {(hb == 0).mean():.1%}, 30 分钟内 {(hb < 3).mean():.1%}, 一小时内 {(hb < 6).mean():.1%}")
    ok = sc[[f"ok{k}" for k in I.TEN]].to_numpy()
    mon = sc["month"].to_numpy()
    se = lambda x: x.std(ddof=1) / np.sqrt(len(x))
    rows, steps = [], []
    for t in [x for x in TG if x.endswith("buy")]:
        z = np.where(ok, sc[[f"z{k}_{t}" for k in I.TEN]].to_numpy(), np.nan)
        for m in np.unique(mon):                      # 去掉同月同时段的均值 (一天里固有的时段差异)
            z[mon == m] -= np.nanmean(z[mon == m], axis=0)
        z = z - np.nanmean(z, axis=1, keepdims=True)  # 去掉该票-日自己的均值 (这一天整体像谁)
        zu, y = z[idx], (sc[f"has_{t}"].to_numpy()[idx] == 1)
        for r in REL:
            b = hb + r
            inb = (b >= 0) & (b < 24)
            v = np.full(len(b), np.nan); v[inb] = zu[inb, b[inb]]
            a1, a0 = v[y & np.isfinite(v)], v[~y & np.isfinite(v)]
            rows.append({"目标": CN[t], "相对块": r, "在榜_n": len(a1), "不在榜_n": len(a0), "在榜": a1.mean(), "不在榜": a0.mean(), "差": a1.mean() - a0.mean(),
                         "t": (a1.mean() - a0.mean()) / np.sqrt(se(a1) ** 2 + se(a0) ** 2)})
        # 一个数概括: 每个票-日「触板后 (第 1–6 块) 均值 − 触板前 (第 −6 至 −1 块) 均值」, 在榜与不在榜之差
        col = lambda r: np.where((hb + r >= 0) & (hb + r < 24), zu[np.arange(len(hb)), np.clip(hb + r, 0, 23)], np.nan)
        step = np.nanmean(np.column_stack([col(r) for r in range(1, 7)]), axis=1) - np.nanmean(np.column_stack([col(r) for r in range(-6, 0)]), axis=1)
        s1, s0 = step[y & np.isfinite(step)], step[~y & np.isfinite(step)]
        steps.append({"目标": CN[t], "在榜_n": len(s1), "不在榜_n": len(s0), "在榜: 后 − 前": s1.mean(), "不在榜: 后 − 前": s0.mean(), "差": s1.mean() - s0.mean(),
                      "t": (s1.mean() - s0.mean()) / np.sqrt(se(s1) ** 2 + se(s0) ** 2)})
    e = pd.DataFrame(rows); e.to_csv(OUT / f"e8_event{tag}.csv", index=False)
    for c, title in (("差", "在榜 − 不在榜 (对数几率)"), ("t", "差的 t 值"), ("在榜", "在榜的日子 (水平)"), ("不在榜", "不在榜的日子 (水平)")):
        print(f"\n{title}:"); print(e.pivot(index="目标", columns="相对块", values=c).round(2).to_string())
    print("\n触板后一小时均值 − 触板前一小时均值 (只含前后都有有效时段的票-日):"); print(pd.DataFrame(steps).round(3).to_string(index=False))
    print("\n各相对块的样本数 (在榜 / 不在榜):"); print(e.pivot(index="目标", columns="相对块", values="在榜_n").to_string()); print(e.pivot(index="目标", columns="相对块", values="不在榜_n").to_string())


def main() -> None:
    pd.set_option("display.width", 320); pd.set_option("display.max_rows", 200); pd.set_option("display.max_columns", 60)
    if "--tests" in sys.argv:      # 只重跑检验, 复用已存的打分
        sc, a = pd.read_parquet(OUT / "e8_scores.parquet"), pd.read_csv(OUT / "e8_monthly.csv")
    else:
        bags, wide = T.load(tuple(WS) + (I.DAY,))
        a, sc = run(bags, wide)
        sc.to_parquet(OUT / "e8_scores.parquet", index=False)
        a.columns = [str(c) for c in a.columns]; a.to_csv(OUT / "e8_monthly.csv", index=False)
    a.columns = [int(c) if str(c).isdigit() else c for c in a.columns]
    part1(sc); part2(a, sc); part3(sc); part4(sc); part4(sc, balanced=True)


if __name__ == "__main__":
    main()
