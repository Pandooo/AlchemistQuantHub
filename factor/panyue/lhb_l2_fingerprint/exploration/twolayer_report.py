"""两层模型第二版 (SPEC §4.20, E16) 的可视化报告: 读 twolayer.py 的产出, 生成单页 HTML。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/twolayer_report.py
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/e16_report/index.html
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import intraday as I  # noqa: E402
import rollfit as R  # noqa: E402

OUT = I.OUT
DST = OUT / "e16_report"
TN = R.TN
WHO = {"inst": "机构", "quant": "量化通道", "lasa": "散户（拉萨系）", "connect": "北向（沪深股通）"}
SIDE = {"buy": "买入", "sell": "卖出"}
MK = {"SZ": "深市", "SH": "沪市（不含科创板）"}
SZ5 = ["不足 1 万", "1–10 万", "10–100 万", "100–1000 万", "1000 万以上"]
LIFE = {"lt21ms": "不足 21 毫秒", "21_90ms": "21–90 毫秒", "100ms": "约 100 毫秒", "111_240ms": "111–240 毫秒", "250ms": "约 250 毫秒", "261_490ms": "261–490 毫秒", "500ms": "约 500 毫秒",
        "511_990ms": "511–990 毫秒", "sec1": "整 1 秒", "sec2_9": "整 2–9 秒", "sec10_60": "整 10–60 秒", "1_10s_off": "1–10 秒（非整秒）", "10_60s_off": "10–60 秒（非整秒）",
        "1_5min": "1–5 分钟", "5_30min": "5–30 分钟", "gt30min": "30 分钟以上"}
FATE = {"sweep": "一笔吃完", "full": "全部成交", "part_rest": "部分成交未撤", "part_cancel": "部分成交后撤", "all_cancel": "全部撤单"}
PX = ["低于最新价 5% 以上", "低 2–5%", "低 1–2%", "低 0.5–1%", "低 0.2–0.5%", "低 0.2% 以内", "等于最新价", "高 0.2% 以内", "高 0.2–0.5%", "高 0.5–1%", "高 1–2%", "高 2% 以上", "无参考价"]
WAIT = ["主动成交", "等待不足 0.2 秒", "等待 0.2–3 秒", "等待 3 秒–1 分钟", "等待 1–17 分钟", "等待 17 分钟以上"]
NFILL = ["1 笔", "2 笔", "3–4 笔", "5–8 笔", "9–16 笔", "17–32 笔", "33 笔以上"]
AGE = ["不足 10 毫秒", "10–100 毫秒", "0.1–0.3 秒", "0.3–1 秒", "1–3 秒", "3–10 秒", "10–60 秒", "1–10 分钟", "10 分钟以上"]
OLD = {"g16_int_all": "撤单存活恰为整数秒的占比", "g16_b1": "撤单存活恰为 1 秒的占比", "g16_b2": "撤单存活恰为 2 秒的占比", "d1_n_share": "撤单存活恰为 3 秒的占比", "g17_le20ms": "撤单存活不足 20 毫秒的占比",
       "g17_b100": "撤单存活约 100 毫秒的占比", "g17_b250": "撤单存活约 250 毫秒的占比", "g17_b500": "撤单存活约 500 毫秒的占比", "g7_c_lt100": "撤单存活不足 100 毫秒的占比",
       "g7_c_100_1s": "撤单存活 0.1–1 秒的占比", "g7_c_1_10s": "撤单存活 1–10 秒的占比", "g7_c_gt10m": "撤单存活 10 分钟以上的占比", "g7_wait_med": "被动成交的等待时间中位数",
       "F1_size_median": "单笔委托金额中位数", "F2_size_dispersion": "单笔委托金额的离散度", "g8_big1m": "百万以上委托的金额占比", "g8_small1w": "一万以下委托的笔数占比", "g8_p99_p50": "委托金额 99 分位与中位之比",
       "g8_gini": "委托金额的集中度", "g10_partial_cancel": "部分成交后撤的金额占比", "g10_nfill": "一笔委托被拆成几笔成交", "g10_full_fill": "全部成交的金额占比", "g10_sweep": "下单即一笔吃完的金额占比",
       "F6_cancel_share": "撤单金额占比", "F7_fast_cancel_share": "1 秒内撤单的金额占比", "g9_deep": "离市价 2% 以上挂单的占比", "g9_dev_iqr": "委托价相对市价的离散度", "g14_hit_size": "被吃挂单的金额中位数",
       "g14_hit_fresh": "被吃挂单里挂出不到 1 秒的占比", "ln_n_ord": "委托笔数", "ln_w_amt": "委托金额", "fill_ratio": "成交金额 ÷ 委托金额"}


def ord_sz(g: int) -> str:
    lo = 0 if g == 0 else 10 ** (3 + (3 * g - 1) / 8)
    hi = 10 ** (3 + (3 * g + 2) / 8)

    def f(v: float) -> str:
        return f"{v / 1e4:.1f} 万" if v < 1e8 else f"{v / 1e8:.1f} 亿"
    return f"不足 {f(hi)}" if g == 0 else f"{f(lo)}–{f(hi)}"


def cn(name: str) -> str:
    """特征代号 → 大白话。name 形如「买:n_can_life_sec1」。"""
    side, f = name.split(":", 1)
    s = "买方" if side == "买" else "卖方"
    if f in OLD:
        return f"{s}·{OLD[f]}"
    if f.startswith("n_can_life_"):
        return f"{s}·撤单笔数（存活{LIFE[f[11:]]}）"
    if f.startswith("n_can_sz"):
        return f"{s}·撤单笔数（单笔{SZ5[int(f[8:])]}）"
    if f.startswith("n_ord_sz"):
        return f"{s}·委托笔数（单笔 {ord_sz(int(f[8:]))}）"
    if f.startswith("n_fate_"):
        a, k = f[7:].rsplit("_sz", 1)
        return f"{s}·委托笔数（{FATE[a]}，单笔{SZ5[int(k)]}）"
    if f.startswith("n_ord_px"):
        return f"{s}·委托笔数（委托价{PX[int(f[8:])]}）"
    if f.startswith("n_wait"):
        return f"{s}·委托笔数（{WAIT[int(f[6:])]}）"
    if f.startswith("n_fill"):
        return f"{s}·委托笔数（分 {NFILL[int(f[6:])]}成交）"
    if f.startswith("n_hit_age"):
        return f"{s}·吃掉的挂单笔数（已挂出{AGE[int(f[9:])]}）"
    if f.startswith("n_hit_sz"):
        return f"{s}·吃掉的挂单笔数（单笔{SZ5[int(f[8:])]}）"
    return name


def tname(t: str) -> str:
    g, s = t.rsplit("_", 1)
    return f"{WHO[g]}{SIDE[s]}"


def market_data(mk: str) -> dict | None:
    f = OUT / f"e16_{mk}_metrics.csv"
    if not f.exists():
        return None
    m = pd.read_csv(f)
    folds = json.loads((OUT / f"e16_{mk}_folds.json").read_text(encoding="utf-8"))
    ev = pd.read_csv(OUT / f"e16_{mk}_event.csv")
    if (OUT / f"e15_{mk}_metrics.csv").exists():
        m = m.merge(pd.read_csv(OUT / f"e15_{mk}_metrics.csv")[["month", "target", "auc"]].rename(columns={"auc": "auc_e15"}), on=["month", "target"], how="left")
    e14 = R.e14_auc(mk)
    if len(e14):
        m = m.merge(e14, on=["market", "month", "target"], how="left")
    m["auc_zbest"] = np.maximum(m["auc_z"], 1 - m["auc_z"])
    g = m.groupby("target", sort=False)
    r3 = lambda s: [None if not np.isfinite(v) else round(float(v), 3) for v in s.reindex(TN)]   # noqa: E731
    wv = m.dropna(subset=["sig_pos"])
    sig_pos = wv.groupby("target").apply(lambda x: np.average(x["sig_pos"], weights=x["n_sig_pos"]))
    tab = {"auc": g["auc"].mean(), "months_gt": g["auc"].apply(lambda x: int((x > 0.5).sum())), "like": g["auc_like"].mean(), "amt": g["auc_amt"].mean(), "z": g["auc_zbest"].mean(),
           "lag": g["auc_lag20"].mean(), "like_lag": g["auc_like_lag20"].mean(), "e15": g["auc_e15"].mean() if "auc_e15" in m else g["auc"].mean() * np.nan,
           "e14": g["auc_e14"].mean() if "auc_e14" in m else g["auc"].mean() * np.nan, "sig_pos": sig_pos, "sig_neg": g["sig_neg"].mean(), "sig_un": g["sig_unlisted"].mean(),
           "n_listed": g["n_listed"].sum(), "n_pos": g["n_pos"].sum(), "n_month": g["auc"].count()}
    T = pd.DataFrame(tab).reindex(TN)
    A = (T["sig_pos"] >= 0.15) & (T["sig_pos"] > T["sig_neg"])
    B = (T["auc"] >= 0.60) & (T["months_gt"] >= 9)
    Cc = T["auc"] > T["z"]
    Dd = T["lag"] < 0.53
    e = ev.groupby(["target", "offset"])[["sum_pos", "n_pos", "sum_neg", "n_neg"]].sum()
    offs = sorted(ev["offset"].unique().tolist())
    cur = {t: {"pos": [round(float(e.loc[(t, o), "sum_pos"] / max(e.loc[(t, o), "n_pos"], 1)), 3) for o in offs],
               "neg": [round(float(e.loc[(t, o), "sum_neg"] / max(e.loc[(t, o), "n_neg"], 1)), 3) for o in offs]} for t in TN if (t, 0) in e.index}
    pick: dict = {}
    for v in folds.values():
        for t, x in v["targets"].items():
            for fn, gm in zip(x.get("final", []), x.get("gamma", [])):
                pick.setdefault(t, {}).setdefault(fn, []).append(float(np.sign(gm)))
    feats = {t: [{"name": cn(fn), "n": len(sg), "dir": "偏高" if np.mean(sg) > 0 else "偏低", "mixed": bool(abs(np.mean(sg)) < 1)} for fn, sg in sorted(pick.get(t, {}).items(), key=lambda kv: -len(kv[1]))[:6]] for t in TN}
    months = list(folds)
    l1 = {"months": months, "val": [folds[k]["layer1"]["explained_val"] for k in months], "test": [folds[k]["layer1"]["explained_test"] for k in months],
          "rho": [folds[k]["layer1"]["rho"] for k in months], "rel": [folds[k]["layer1"]["rel"] for k in months],
          "m_raw": np.round(np.mean([folds[k]["layer1"]["m_raw_q"] for k in months], axis=0), 2).tolist(), "m": np.round(np.mean([folds[k]["layer1"]["m_q"] for k in months], axis=0), 2).tolist()}
    by_month = {t: [None if not np.isfinite(v) else round(float(v), 3) for v in m[m["target"] == t].set_index("month")["auc"].reindex(months)] for t in TN}
    stat = pd.Series([x.get("status", "?") for v in folds.values() for x in v["targets"].values()]).value_counts().to_dict()
    e18 = induct_data(mk)
    return {"e18": e18, "name": MK[mk], "targets": [tname(t) for t in TN], "auc": r3(T["auc"]), "like": r3(T["like"]), "amt": r3(T["amt"]), "z": r3(T["z"]), "lag": r3(T["lag"]), "like_lag": r3(T["like_lag"]),
            "e15": r3(T["e15"]), "e14": r3(T["e14"]), "sig_pos": r3(T["sig_pos"]), "sig_neg": r3(T["sig_neg"]), "sig_un": r3(T["sig_un"]), "months_gt": [int(v) if np.isfinite(v) else 0 for v in T["months_gt"]],
            "n_listed": [int(v) if np.isfinite(v) else 0 for v in T["n_listed"]], "n_pos": [int(v) if np.isfinite(v) else 0 for v in T["n_pos"]], "n_month": [int(v) if np.isfinite(v) else 0 for v in T["n_month"]],
            "pass": {k: [bool(x) for x in v.fillna(False)] for k, v in (("A", A), ("B", B), ("C", Cc), ("D", Dd))},
            "offs": offs, "curve": {tname(t): c for t, c in cur.items()}, "feats": {tname(t): v for t, v in feats.items()}, "l1": l1, "by_month": {tname(t): v for t, v in by_month.items()}, "months": months,
            "status": {k: int(v) for k, v in stat.items()}, "kept": round(float(np.mean([x["kept"] for v in folds.values() for x in v["targets"].values()])), 1),
            "nfinal": round(float(np.mean([len(x.get("final", [])) for v in folds.values() for x in v["targets"].values()])), 1)}


def induct_data(mk: str) -> dict | None:
    """第三版 (归纳) 的结果: 两个读数、不加权消融、归纳准确率、稳定归纳出的行为。"""
    f = OUT / f"e18_{mk}_metrics.csv"
    if not f.exists():
        return None
    m = pd.read_csv(f)
    folds = json.loads((OUT / f"e18_{mk}_folds.json").read_text(encoding="utf-8"))
    r3 = lambda v: [None if not np.isfinite(x) else round(float(x), 3) for x in v.reindex(TN)]   # noqa: E731
    out = {}
    for key, name in (("A", "contrib"), ("B", "dev")):
        g = m[m["read"] == key].groupby("target")
        out[name] = r3(g["auc"].mean()); out[name + "_lag"] = r3(g["auc_lag20"].mean()); out[name + "_hold"] = r3(g["hold_test"].mean())
        out[name + "_months"] = [int(x) for x in g["auc"].apply(lambda v: int((v > 0.5).sum())).reindex(TN).fillna(0)]
    nw = OUT / f"e18nw_{mk}_metrics.csv"
    if nw.exists():
        x = pd.read_csv(nw)
        out["dev_nw"] = r3(x[x["read"] == "B"].groupby("target")["auc"].mean())
    conf = pd.DataFrame([{"target": t, **{k: x[k] for k in ("n_up", "n_dn", "confirm_up", "confirm_dn")}} for v in folds.values() for t, x in v["targets"].items()]).groupby("target").mean(numeric_only=True).reindex(TN)
    out["confirm_up"], out["confirm_dn"] = r3(conf["confirm_up"]), r3(conf["confirm_dn"])
    out["n_up"], out["n_dn"] = [round(float(v), 1) for v in conf["n_up"]], [round(float(v), 1) for v in conf["n_dn"]]
    pick: dict = {}
    for v in folds.values():
        for t, x in v["targets"].items():
            for fn in x["set_B"]["up"]:
                pick.setdefault(t, {}).setdefault((fn, "偏多"), 0); pick[t][(fn, "偏多")] += 1
            for fn in x["set_B"]["dn"]:
                pick.setdefault(t, {}).setdefault((fn, "偏少"), 0); pick[t][(fn, "偏少")] += 1
    out["feats"] = {tname(t): [{"name": cn(fn), "dir": dr, "n": n} for (fn, dr), n in sorted(pick.get(t, {}).items(), key=lambda kv: -kv[1])[:8]] for t in TN}
    return out


def main() -> None:
    DST.mkdir(parents=True, exist_ok=True)
    data = {mk: d for mk in ("SZ", "SH") if (d := market_data(mk)) is not None}
    if not data:
        raise SystemExit("还没有 e16 的结果")
    notes = DST / "notes.json"                                         # 结论与可信度说明: 看过结果后手写, 不由脚本生成
    html = (Path(__file__).parent / "twolayer_report.html").read_text(encoding="utf-8").replace("/*DATA*/null", json.dumps(data, ensure_ascii=False))
    html = html.replace("/*NOTES*/null", notes.read_text(encoding="utf-8") if notes.exists() else "null")
    (DST / "index.html").write_text(html, encoding="utf-8")
    for mk, d in data.items():
        print(mk, "判据通过个数:", {k: int(sum(v)) for k, v in d["pass"].items()}, "| 强度猜对率", d["auc"], "| 只看像谁", d["like"])
    print("写出", DST / "index.html")


if __name__ == "__main__":
    main()
