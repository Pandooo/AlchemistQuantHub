"""营业部因子回测报告 (SPEC §6.2, E28): 读 r18 的标准回测产物 → 汇总 + 跨因子统计 → 内嵌进 branch_report.html。

口径 (与 factor_report.py 相同): 多头端按全期 IC 符号事后取; 年化按 244 日; 相对同域等权 = 多头端 ÷ 各组平均。
另加三项:
- IC 的 t 值: 每月最后一个交易日取一个 IC (21 日收益窗不重叠), t = 均值 ÷ 标准差 × √月数。
- 前后两半: 以回测区间的中点所在月初为界 (§4.33 后为 2022-01 ~ 2026-10 的中点), 前后两半各自的 IC 均值 —— 跨因子看前半好的后半是否仍好 (「按营业部过去表现选营业部」能否成立)。
- 时序: 累计 IC / 多头端相对基准 / 多空 对全部因子都带 (每 5 个交易日一个点); 各组相对基准的净值只带 |t| 最大的 TOP_FAN 个因子。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/branch_report.py
产出: logs/runs/lhb_l2_trial/branch_report/index.html (+ data.json); 汇总表另存 logs/runs/lhb_l2_trial/amtreg/e28_summary.csv
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
ROOT = HERE.parents[3]
RD = HERE.parent / "rounds" / "r18" / "factors"
SRC = ROOT / ".data/factor/result/research/panyue/lhb_l2_fingerprint/branch"
OUT = ROOT / "logs/runs/lhb_l2_trial/branch_report"
STEP, TOP_FAN = 5, 80
HALF = None   # build() 里按回测区间中点所在月初确定
QUANT = ("中国国际金融股份有限公司上海分公司", "华鑫证券有限责任公司上海分公司")
DEF = {"BUY": ("强度本身", "买"), "SELL": ("强度本身", "卖"), "BUYR": ("去共同成分", "买"), "SELLR": ("去共同成分", "卖"), "NET": ("买卖差", "买卖")}


def kind(name: str) -> str:
    if "机构专用" in name:
        return "机构专用"
    if name == "沪深股通专用":
        return "沪深股通"
    if "拉萨" in name:
        return "拉萨系"
    if name in QUANT:
        return "量化通道"
    return "其他营业部"


def ann(nav: np.ndarray) -> float:
    nav = nav[np.isfinite(nav)]
    return float((nav[-1] / nav[0]) ** (244.0 / max(len(nav) - 1, 1)) - 1) if len(nav) > 1 and nav[0] > 0 else float("nan")


def mdd(nav: np.ndarray) -> float:
    return float((nav / np.maximum.accumulate(nav) - 1).min())


def one(fd: Path) -> tuple[dict, dict, list] | None:
    if not (fd / "summary.parquet").exists():
        return None
    g = pd.read_parquet(fd / "group_nav.parquet")
    l = pd.read_parquet(fd / "long_nav.parquet")
    ic = pd.read_parquet(fd / "ic_series.parquet").iloc[:, 0].dropna()
    cov = float(pd.read_parquet(fd / "summary.parquet").iloc[0].get("coverage", np.nan))
    if len(ic) < 40:
        return None
    G, bench = g.to_numpy(dtype=float), l["benchmark_nav"].to_numpy(dtype=float)
    icm = float(ic.mean())
    hi = icm >= 0
    lg, sh = (G[:, -1], G[:, 0]) if hi else (G[:, 0], G[:, -1])
    ls = np.concatenate([[1.0], np.cumprod(1 + np.diff(lg) / lg[:-1] - np.diff(sh) / sh[:-1])])
    rel, rel_eq = lg / bench, lg / G.mean(axis=1)
    ga = np.array([ann(G[:, k]) for k in range(G.shape[1])])
    me = ic.groupby(ic.index.to_period("M")).last()
    t = float(me.mean() / me.std(ddof=1) * np.sqrt(len(me))) if len(me) > 3 and me.std() > 0 else np.nan
    h1, h2 = ic[ic.index < HALF], ic[ic.index >= HALF]
    s = {"ic": icm, "icwin": float((np.sign(ic) == np.sign(icm)).mean()), "t": t, "months": int(len(me)), "ic1": float(h1.mean()) if len(h1) > 20 else np.nan,
         "ic2": float(h2.mean()) if len(h2) > 20 else np.nan, "longend": "高" if hi else "低", "la": ann(lg), "lra": ann(rel), "lea": ann(rel_eq), "lsa": ann(ls),
         "mdd": mdd(lg), "rmdd": mdd(rel), "rho": float(pd.Series(ga).corr(pd.Series(np.arange(len(ga))), method="spearman")), "cov": cov, "ba": ann(bench)}
    idx = np.unique(np.concatenate([np.arange(0, len(g), STEP), [len(g) - 1]]))
    r3 = lambda a: [None if not np.isfinite(x) else round(float(x), 3) for x in a]   # noqa: E731
    ts = {"cic": r3(ic.reindex(g.index).fillna(0).cumsum().to_numpy()[idx]), "rel": r3(rel[idx]), "releq": r3(rel_eq[idx]), "ls": r3(ls[idx]),
          "lg": r3(lg[idx]), "bm": r3(bench[idx]), "ga": [round(float(x), 4) for x in ga], "fan": [r3((G[:, k] / bench)[idx]) for k in range(G.shape[1])]}
    return s, ts, [str(d.date()) for d in g.index[idx]]


def build() -> dict:
    global HALF
    br = pd.read_parquet(SRC / "branches.parquet").set_index("编号")
    any_g = next(fd for fd in sorted(RD.iterdir()) if (fd / "group_nav.parquet").exists())
    gi = pd.read_parquet(any_g / "group_nav.parquet").index
    HALF = pd.Timestamp(gi[len(gi) // 2]).to_period("M").to_timestamp()
    rows, series, dates = [], {}, None
    for fd in sorted(RD.iterdir()):
        m = re.match(r"LHBB_(BR\d+)_([A-Z]+)_N(\d+)$", fd.name)
        if not m:
            continue
        r = one(fd)
        if r is None:
            continue
        s, ts, dates = r
        bid, d, n = m.group(1), m.group(2), int(m.group(3))
        name = br.loc[bid, "营业部"]
        yrs = [y for y in ("2022", "2023", "2024", "2025", "2026") if (br.loc[bid, f"{y}_buy"] if d.startswith("BUY") else br.loc[bid, f"{y}_sell"] if d.startswith("SELL") else br.loc[bid, f"{y}_buy"] and br.loc[bid, f"{y}_sell"])]
        rows.append({"code": fd.name, "bid": bid, "name": name, "kind": kind(name), "def": DEF[d][0], "side": DEF[d][1], "n": n, "years": "、".join(yrs), "cnt": int(br.loc[bid, "上榜记录数_2020-01起"]), **s})
        series[fd.name] = ts
    t = pd.DataFrame(rows)
    t.drop(columns=[]).to_csv(ROOT / "logs/runs/lhb_l2_trial/amtreg/e28_summary.csv", index=False)
    top = set(t.reindex(t["t"].abs().sort_values(ascending=False).index).head(TOP_FAN)["code"])
    for c in series:
        if c not in top:
            series[c].pop("fan")
    # 跨因子统计
    stats = {}
    for (dname, n), g in t.groupby(["def", "n"]):
        ok = g.dropna(subset=["t"])
        both = g.dropna(subset=["ic1", "ic2"])
        stats[f"{dname}|{n}"] = {"因子数": int(len(ok)), "t绝对值≥2": int((ok["t"].abs() >= 2).sum()), "按运气应有": round(0.0455 * len(ok), 1),
                                 "t≥2": int((ok["t"] >= 2).sum()), "t≤-2": int((ok["t"] <= -2).sum()),
                                 "前后两半IC的秩相关": round(float(both["ic1"].corr(both["ic2"], method="spearman")), 3) if len(both) > 10 else None,
                                 "前后两半IC同号占比": round(float((np.sign(both["ic1"]) == np.sign(both["ic2"])).mean()), 3) if len(both) else None, "两半都有的因子数": int(len(both))}
    clean = lambda v: None if isinstance(v, float) and not np.isfinite(v) else (round(v, 4) if isinstance(v, float) else v)   # noqa: E731
    return {"rows": [{k: clean(v) for k, v in r.items()} for r in t.to_dict("records")], "series": series, "dates": dates, "stats": stats,
            "half": str(HALF.date()), "months": int(t["months"].max())}


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    data = build()
    notes = OUT / "notes.json"
    data["notes"] = json.loads(notes.read_text(encoding="utf-8")) if notes.exists() else {}
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (OUT / "data.json").write_text(payload, encoding="utf-8")
    hp = HALF.to_period("M")
    html = (HERE / "branch_report.html").read_text(encoding="utf-8").replace("/*__DATA__*/null", payload).replace("__RANGE__", f"{data['dates'][0]} 至 {data['dates'][-1]}") \
        .replace("__MONTHS__", str(data["months"])).replace("__HALFTEXT__", f"前半 = {data['dates'][0][:7]} 至 {hp - 1}，后半 = {hp} 至 {data['dates'][-1][:7]}")
    (OUT / "index.html").write_text(html, encoding="utf-8")
    print(f"index.html {len(html) / 1e6:.1f} MB; 因子 {len(data['rows'])} 个", file=sys.stderr)
