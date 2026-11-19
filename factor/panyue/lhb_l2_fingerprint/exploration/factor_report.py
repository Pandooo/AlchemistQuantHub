"""因子回测可视化报告 (SPEC §6 / §7, 实验 E25)。读各轮次的标准回测产物 → 汇总指标 + 抽样后的时序 → 内嵌进 factor_report.html 模板。

口径 (都从产物现算, 不改回测本身):
- 多头端不预设: 全期 IC 均值 ≥ 0 取最高组, 否则取最低组 (事后按符号取, 页面上注明)。
- IC 胜率 = IC 与全期均值同号的交易日占比。
- 年化 = (期末净值 ÷ 期初净值) ^ (244 ÷ 交易日数) − 1; 回撤 = 净值相对此前高点的最大跌幅。
- 相对基准 = 多头端净值 ÷ 基准净值; 相对同域等权 = 多头端净值 ÷ 各组净值的平均 (等权分组对市值加权基准会整体偏离, 后者扣掉这一项)。
- 多空 = 多头端日收益 − 另一端日收益 的累计。
- 单调性 = 各组年化收益与组号的秩相关。
时序每 5 个交易日取一个点; 20 组的配置除沪深300 / 每月外不带各组净值时序 (只带柱状图与多头端时序), 以控制页面体积。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/factor_report.py
产出: logs/runs/lhb_l2_trial/factor_report/index.html (+ data.json 备查)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
ROUNDS = HERE.parent / "rounds"
OUT = Path("logs/runs/lhb_l2_trial/factor_report")
STEP = 5
UNI = {"all_market": "全市场", "hs300": "沪深300", "csi500": "中证500", "csi1000": "中证1000"}
BENCH = {"all_market": "中证全指", "hs300": "沪深300 指数", "csi500": "中证500 指数", "csi1000": "中证1000 指数"}
GRP = {"INST": "机构", "QUANT": "量化通道", "LASA": "散户", "CONNECT": "北向"}
KIND = {"BUY": "买入强度", "SELL": "卖出强度", "NET": "买卖差"}
PRO = {"BUY": "买侧", "SELL": "卖侧", "ALL": "买卖合计"}
FOCUS = "hs300|M|20"   # 用户 2026-11-18 指定只测的配置: 20 组也带各组净值时序


def name_of(code: str) -> tuple[str, str, str]:
    """因子代码 → (基础键, 中文名, 口径)。口径 = N<n> 均值 / CS<n> 累计强度 / CT<n> 累计成交占流通股本 (SPEC §6 / §6.1)。"""
    m = re.match(r"LHBFP_(.+)_((?:N|CS|CT)\d+)$", code)
    base, var = m.group(1), m.group(2)
    a, b = base.split("_")
    cn = f"机构化程度·{PRO[b]}" if a == "PRO" else f"{GRP[a]}·{KIND[b]}"
    return base, cn, var


def ann(nav: np.ndarray) -> float:
    nav = nav[np.isfinite(nav)]
    return float((nav[-1] / nav[0]) ** (244.0 / max(len(nav) - 1, 1)) - 1) if len(nav) > 1 and nav[0] > 0 else float("nan")


def mdd(nav: np.ndarray) -> float:
    return float((nav / np.maximum.accumulate(nav) - 1).min())


def one(fd: Path, with_fan: bool) -> dict | None:
    if not (fd / "summary.parquet").exists():
        return None
    g = pd.read_parquet(fd / "group_nav.parquet")
    l = pd.read_parquet(fd / "long_nav.parquet")
    ic = pd.read_parquet(fd / "ic_series.parquet").iloc[:, 0].dropna()
    sm = pd.read_parquet(fd / "summary.parquet").iloc[0]
    G = g.to_numpy(dtype=float)
    bench = l["benchmark_nav"].to_numpy(dtype=float)
    icm = float(ic.mean())
    hi = icm >= 0
    lg, sh = (G[:, -1], G[:, 0]) if hi else (G[:, 0], G[:, -1])
    eq = G.mean(axis=1)
    rl, rs = np.diff(lg) / lg[:-1], np.diff(sh) / sh[:-1]
    ls = np.concatenate([[1.0], np.cumprod(1 + rl - rs)])
    rel, rel_eq = lg / bench, lg / eq
    ga = np.array([ann(G[:, k]) for k in range(G.shape[1])])
    rho = float(pd.Series(ga).corr(pd.Series(np.arange(len(ga))), method="spearman"))
    idx = np.unique(np.concatenate([np.arange(0, len(g), STEP), [len(g) - 1]]))
    r3 = lambda a: [round(float(x), 3) for x in a]   # noqa: E731
    out = {"ic": round(icm, 4), "icwin": round(float((np.sign(ic) == np.sign(icm)).mean()), 3), "icir": round(float(icm / ic.std()), 3) if ic.std() > 0 else None,
           "side": "高" if hi else "低", "la": round(ann(lg), 4), "lra": round(ann(rel), 4), "lea": round(ann(rel_eq), 4), "lsa": round(ann(ls), 4),
           "mdd": round(mdd(lg), 4), "rmdd": round(mdd(rel), 4), "emdd": round(mdd(rel_eq), 4), "rho": round(rho, 3), "cov": round(float(sm.get("coverage", np.nan)), 3),
           "ba": round(ann(bench), 4), "ga": [round(float(x), 4) for x in ga],
           "t": {"lg": r3(lg[idx]), "bm": r3(bench[idx]), "rel": r3(rel[idx]), "releq": r3(rel_eq[idx]), "ls": r3(ls[idx]),
                 "cic": r3(ic.reindex(g.index).fillna(0).cumsum().to_numpy()[idx])}}
    if with_fan:
        out["t"]["fan"] = [r3((G[:, k] / bench)[idx]) for k in range(G.shape[1])]
    return out, [str(d.date()) for d in g.index[idx]]


def build() -> dict:
    data = {"configs": [], "factors": {}, "dates": {}, "res": {}}
    for rd in sorted(ROUNDS.glob("r*"), key=lambda p: int(p.name[1:])):
        cf = rd / "sweep_config.json"
        if not cf.exists():
            continue
        c = json.loads(cf.read_text(encoding="utf-8"))
        if c["rebalance_mode"] == "fixed_interval":   # r19/r20 机构逐日因子归 inst_report.py, 不进本页
            continue
        key =f"{c['universe']}|{'W' if c['rebalance_mode'] == 'week_end' else 'M'}|{c['n_groups']}"
        res, n_ok = {}, 0
        for fd in sorted((rd / "factors").iterdir()):
            if not fd.name.startswith("LHBFP_"):   # 对照用的非本族因子 (如 CTRL_TURNOVER_SUM20) 不进页面
                continue
            r = one(fd, with_fan=c["n_groups"] == 10 or key == FOCUS)
            if r is None:
                continue
            res[fd.name], dates = r
            data["dates"][key] = dates
            base, cn, var = name_of(fd.name)
            data["factors"][fd.name] = {"base": base, "cn": cn, "var": var}
            n_ok += 1
        if n_ok:   # 同一配置可以分散在多个轮次里 (如沪深300 / 每月 / 20 组: r14 的均值 1·5·20 日 + r17 的新口径), 合并
            data["res"].setdefault(key, {}).update(res)
            old = next((x for x in data["configs"] if x["key"] == key), None)
            if old:
                old["round"] += f" + {rd.name}"; old["n"] = len(data["res"][key])
            else:
                data["configs"].append({"key": key, "round": rd.name, "universe": c["universe"], "ucn": UNI[c["universe"]], "bench": BENCH[c["universe"]],
                                        "freq": "W" if c["rebalance_mode"] == "week_end" else "M", "g": c["n_groups"], "n": n_ok})
        print(f"{rd.name} {key}: {n_ok} 个因子", flush=True)
    return data


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    data = build()
    notes = OUT / "notes.json"
    data["notes"] = json.loads(notes.read_text(encoding="utf-8")) if notes.exists() else {}
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (OUT / "data.json").write_text(payload, encoding="utf-8")
    ds = [d for v in data["dates"].values() for d in (v[0], v[-1])]
    html = (HERE / "factor_report.html").read_text(encoding="utf-8").replace("/*__DATA__*/null", payload).replace("__RANGE__", f"{min(ds)} 至 {max(ds)}")
    (OUT / "index.html").write_text(html, encoding="utf-8")
    print(f"index.html {len(html) / 1e6:.1f} MB; 配置 {len(data['configs'])} 个", file=sys.stderr)
