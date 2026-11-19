"""营业部深挖报告 (§4.34 / E33): 读 branch_deep.py 的产物 → 内嵌数据的单页 HTML。

从项目根运行:  .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/branch_deep_report.py
产物: logs/runs/lhb_l2_trial/branch_deep/index.html (结论手写在同目录 notes.json)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from branch_deep import OUT, YEARS, monthly_ic  # noqa: E402

TPL = Path(__file__).with_name("branch_deep_report.html")
KIND = {"BUY": ("强度本身", "买"), "SELL": ("强度本身", "卖"), "BUYR": ("去共同成分", "买"), "SELLR": ("去共同成分", "卖"), "NET": ("买卖差", "买卖")}
PROF = ["每年上榜", "金额中位_万", "占当日成交中位", "沪深300占比", "市值分位中位", "创业板占比", "科创板占比", "上榜前5日涨幅中位", "次日超额均值", "后20日超额均值", "后20日超额胜率", "5日内反手卖出占比"]


def short(name: str) -> str:
    for a, b in [("股份有限公司", ""), ("有限责任公司", ""), ("有限公司", ""), ("证券营业部", ""), ("（中国）", "")]:
        name = name.replace(a, b)
    return name


def f(x, k=4):
    return None if x is None or not np.isfinite(x) else round(float(x), k)


def build() -> dict:
    ic = pd.read_parquet(OUT / "ic_table.parquet")
    st = pd.read_parquet(OUT / "style.parquet")
    oos = pd.read_parquet(OUT / "oos_detail.parquet")
    pr = pd.read_parquet(OUT / "lhb_profile.parquet")
    ev = pd.read_parquet(OUT / "lhb_events.parquet", columns=["date", "branch", "side", "ex_fwd20"])

    # 每家营业部一行: 至少 4 年有模型的因子里, 取 |t| 最大的那个 (并标出它是否逐年同向)
    L = ic[ic.n_years >= 4].copy()
    L = L.join(st[["扣风格IC", "扣风格t", "扣风格IC_前三年", "扣风格IC_后两年"] + [c for c in st.columns if c.startswith("相关_")]])
    best = L.loc[L.groupby("bid").t.apply(lambda s: s.abs().idxmax())].copy()
    best["consistent"] = best.agree == best.n_years
    best["pick"] = best.consistent & (best.t.abs() >= 1.5)
    best = best.sort_values("t", key=abs, ascending=False)
    rows = []
    for code, r in best.iterrows():
        d, s = KIND[r.kind]
        rows.append({"code": code, "bid": r.bid, "name": short(r.branch), "full": r.branch, "def": d, "side": s, "n": int(r.n), "n_years": int(r.n_years), "t": f(r.t, 2), "ic": f(r.ic),
                     "ys": [f(r[f"y{y}"]) for y in YEARS], "ic_a": f(r.ic_a), "ic_b": f(r.ic_b), "rt": f(r["扣风格t"], 2), "ric": f(r["扣风格IC"]),
                     "consistent": bool(r.consistent), "pick": bool(r.pick),
                     "corr": {k.replace("相关_", ""): f(r[k], 2) for k in st.columns if k.startswith("相关_")}})

    # 选中营业部的累计 IC (月度)
    series = {}
    for r in rows:
        if r["pick"]:
            me = monthly_ic(r["code"])
            series[r["code"]] = {"d": [str(x.date())[:7] for x in me.index], "c": [round(float(v), 4) for v in me.cumsum()]}

    # 样本外: 原始 IC 与扣风格 IC 各一组
    def oos_stat(a: pd.Series, b: pd.Series, sel: pd.Series) -> dict:
        dirb = b * np.sign(a)
        return {"n": int(len(a)), "rho": f(pd.concat([a, b], axis=1).corr(method="spearman").iloc[0, 1], 3), "n_sel": int(sel.sum()),
                "sel_ic": f(dirb[sel].mean()), "sel_share": f((dirb[sel] > 0).mean(), 3), "rest_ic": f(dirb[~sel].mean()), "rest_share": f((dirb[~sel] > 0).mean(), 3)}
    o_raw = oos_stat(oos.ic_a, oos.ic_b, oos.sel)
    R = st.dropna(subset=["扣风格IC_前三年", "扣风格IC_后两年"])
    o_res = oos_stat(R["扣风格IC_前三年"], R["扣风格IC_后两年"], R["扣风格t_前三年"].abs() >= 2)

    # 画像: 选中营业部的两侧 + 其他营业部中位
    pick_bid = {r["bid"]: ("正向" if r["t"] > 0 else "负向") for r in rows if r["pick"]}
    pr["grp"] = pr["编号"].map(pick_bid).fillna("其他")
    prof = []
    for _, r in pr[pr.grp != "其他"].iterrows():
        prof.append({"name": short(r.branch), "bid": r["编号"], "side": "买" if r.side == "buy" else "卖", "grp": r.grp, **{k: f(r[k]) for k in PROF}})
    for side in ("buy", "sell"):
        q = pr[(pr.grp == "其他") & (pr.side == side)]
        prof.append({"name": f"其他 {len(q)} 家的中位数", "bid": "", "side": "买" if side == "buy" else "卖", "grp": "其他", **{k: f(q[k].median()) for k in PROF}})

    # 跨营业部: 买入强度因子 IC vs 营业部买入上榜前 5 日涨幅
    fb = ic[(ic.kind == "BUY") & (ic.n == 5) & (ic.n_years >= 4)][["bid", "ic", "branch"]]
    m = pr[pr.side == "buy"].merge(fb.rename(columns={"bid": "编号"}), on="编号")
    scatter = [{"x": f(r["上榜前5日涨幅中位"]), "y": f(r.ic), "name": short(r.branch_x)} for _, r in m.iterrows()]
    rho_sc = {k: f(m[["ic", k]].corr(method="spearman").iloc[0, 1], 2) for k in ["上榜前5日涨幅中位", "市值分位中位", "每年上榜", "后20日超额均值"]}

    # 外资两家 vs 其他: 买入上榜后 20 日超额, 逐年
    fo = ev.branch.str.contains("摩根大通|瑞银证券")
    yr = ev.date.dt.year
    yb = {}
    for side in ("buy", "sell"):
        s = ev.side == side
        yb[side] = {"years": sorted(yr[s].unique().tolist()), "fx": [f(ev.ex_fwd20[s & fo & (yr == y)].mean()) for y in sorted(yr[s].unique())],
                    "oth": [f(ev.ex_fwd20[s & ~fo & (yr == y)].mean()) for y in sorted(yr[s].unique())],
                    "n_fx": int((s & fo).sum()), "n_oth": int((s & ~fo).sum())}

    L4 = ic[ic.n_years >= 4]
    exp = float(L4.n_years.map({4: 2 / 16, 5: 2 / 32}).sum())
    head = {"n_all": int(len(ic)), "n_long": int(len(L4)), "n_cons": int((L4.agree == L4.n_years).sum()), "exp_cons": round(exp, 1),
            "n_branch_long": int(L4.bid.nunique()), "n_raw_t2": int((st["原t"].abs() >= 2).sum()), "n_res_t2": int((st["扣风格t"].abs() >= 2).sum()),
            "exp_t2": round(0.0455 * len(st), 1), "n_style": int(len(st))}
    return {"rows": rows, "series": series, "oos_raw": o_raw, "oos_res": o_res, "prof": prof, "prof_cols": PROF, "scatter": scatter, "rho_sc": rho_sc, "yb": yb, "head": head,
            "years": YEARS}


if __name__ == "__main__":
    data = build()
    notes = OUT / "notes.json"
    data["notes"] = json.loads(notes.read_text(encoding="utf-8")) if notes.exists() else {}
    html = TPL.read_text(encoding="utf-8").replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    (OUT / "index.html").write_text(html, encoding="utf-8")
    (OUT / "preview.html").write_text('<!doctype html><meta charset="utf-8">' + html, encoding="utf-8")
    print(f"index.html {len(html) / 1e6:.1f} MB; 营业部 {len(data['rows'])}; 选中 {sum(r['pick'] for r in data['rows'])}")
