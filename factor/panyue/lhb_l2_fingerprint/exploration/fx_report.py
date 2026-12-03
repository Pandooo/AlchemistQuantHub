"""外资投行因子报告 (§4.35 / §6.4, E34): 读 r21–r24 回测产物 + 单家对照 (r18) + 扣风格 → 内嵌数据的单页 HTML。

从项目根运行:  .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/fx_report.py
产物: logs/runs/lhb_l2_trial/e34/index.html (结论手写在同目录 notes.json)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from branch_deep import OUT as BD_OUT, YEARS, tstat  # noqa: E402

HERE = Path(__file__).parent
RD = HERE.parent / "rounds"
OUT = Path("logs/runs/lhb_l2_trial/e34")
TPL = HERE / "fx_report.html"
FX_RES = Path(".data/factor/result/research/panyue/lhb_l2_fingerprint/foreign")
UNI = {"r21": "沪深300", "r22": "中证500", "r23": "中证1000", "r24": "全市场", "r25": "中证1000·中性化", "r26": "全市场·中性化"}   # r25 / r26: §4.36 (E35)
LABEL = {"BUY": "买入强度", "SELL": "卖出强度", "NET": "买卖差", "ALL": "在场 (买+卖)", "SUMB": "单家合成 (分位均值)"}
SINGLE = {"LHBB_BR0018_BUY_N5": "摩根大通·买入·5日", "LHBB_BR0018_SELL_N5": "摩根大通·卖出·5日",
          "LHBB_BR0016_BUY_N5": "瑞银·买入·5日", "LHBB_BR0016_SELL_N5": "瑞银·卖出·5日"}


def f(x, k=4):
    return None if x is None or not np.isfinite(x) else round(float(x), k)


def month_ic(fd: Path) -> pd.Series:
    ic = pd.read_parquet(fd / "ic_series.parquet").iloc[:, 0].dropna()
    ic.index = pd.to_datetime(ic.index)
    return ic.groupby(ic.index.to_period("M")).last()


def name_of(code: str) -> str:
    if code in SINGLE:
        return SINGLE[code]
    _, kind, n = code.split("_")
    return f"{LABEL[kind]}·{'当日' if n == 'N1' else n[1:] + '日'}"


def stat(fd: Path, code: str, uni: str) -> dict:
    me = month_ic(fd)
    sm = pd.read_parquet(fd / "summary.parquet").iloc[0]
    g = pd.read_parquet(fd / "group_summary.parquet")["annualized_return"].to_numpy()
    ys = {y: me[me.index.year == y] for y in YEARS}
    a, b = me[me.index.year <= 2024], me[me.index.year >= 2025]
    return {"code": code, "uni": uni, "name": name_of(code), "months": int(len(me)), "ic": f(me.mean()), "t": f(tstat(me), 2),
            "win": f((me > 0).mean(), 3), "ys": [f(ys[y].mean()) if len(ys[y]) >= 6 else None for y in YEARS],
            "ic_a": f(a.mean()), "t_a": f(tstat(a), 2), "ic_b": f(b.mean()), "t_b": f(tstat(b), 2),
            "lra": f(sm.long_relative_annualized_return), "ls": f(sm.long_short_cumulative_return), "cov": f(sm.coverage, 3),
            "top4": f(g[-4:].mean()), "bot4": f(g[:4].mean()), "rho": f(pd.Series(g).corr(pd.Series(np.arange(len(g))), method="spearman"), 2)}


def navs(fd: Path, step: int = 5) -> dict:
    """20 组相对基准净值 (每 step 个交易日取一个点) + 分组累计收益 + 多头相对净值。"""
    g = pd.read_parquet(fd / "group_nav.parquet")
    ln = pd.read_parquet(fd / "long_nav.parquet")
    rel = g.div(ln["benchmark_nav"], axis=0)
    idx = list(range(0, len(rel), step)) + ([len(rel) - 1] if (len(rel) - 1) % step else [])
    gs = pd.read_parquet(fd / "group_summary.parquet")
    return {"d": [str(x)[:10] for x in rel.index[idx]], "rel": [[f(v, 4) for v in rel.iloc[idx, j]] for j in range(rel.shape[1])],
            "cum": [f(v) for v in gs["annualized_return"]], "long_rel": [f(v, 4) for v in ln["long_relative_nav"].iloc[idx]]}


def build() -> dict:
    rows, nav, cic = [], {}, {}
    for r, uni in UNI.items():
        for fd in sorted((RD / r / "factors").iterdir()):
            if not fd.name.startswith(("LHBFX_", "LHBFXN_")) or not (fd / "summary.parquet").exists():
                continue
            rows.append(stat(fd, fd.name, uni))
            nav[f"{uni}|{fd.name}"] = navs(fd)
            me = month_ic(fd)
            cic[f"{uni}|{fd.name}"] = {"d": [str(p) for p in me.index], "c": [round(float(v), 4) for v in me.cumsum()]}
    for code in SINGLE:                                                            # 单家对照只有沪深300 (r18)
        fd = RD / "r18" / "factors" / code
        rows.append(stat(fd, code, "沪深300"))
        me = month_ic(fd)
        cic[f"沪深300|{code}"] = {"d": [str(p) for p in me.index], "c": [round(float(v), 4) for v in me.cumsum()]}
    # 扣风格: 沪深300 (含单家对照) / 中证1000 / 全市场 (后两者控制变量加创业板、科创板哑变量)
    sty = {}
    st_br = pd.read_parquet(BD_OUT / "style.parquet")
    for uni, fn in [("沪深300", "style_fx"), ("中证1000", "style_fx_000852"), ("全市场", "style_fx_all")]:
        st = pd.read_parquet(BD_OUT / f"{fn}.parquet")
        if uni == "沪深300":
            st = pd.concat([st, st_br.loc[[c for c in SINGLE if c in st_br.index]]])
        sty[uni] = [{"code": code, "name": name_of(code), "t": f(r["原t"], 2), "rt": f(r["扣风格t"], 2), "ric": f(r["扣风格IC"]), "ric_a": f(r["扣风格IC_前三年"]),
                     "ric_b": f(r["扣风格IC_后两年"]), "corr": {k.replace("相关_", ""): f(r[k], 2) for k in r.index if k.startswith("相关_")}} for code, r in st.iterrows()]
    ev = pd.read_parquet(FX_RES / "eval.parquet")
    model = [{k: (f(v, 3) if isinstance(v, float) else (int(v) if isinstance(v, (np.integer, int)) else v)) for k, v in r.items()} for r in ev.to_dict("records")]
    return {"rows": rows, "nav": nav, "cic": cic, "style": sty, "model": model, "years": YEARS, "unis": list(UNI.values())}


if __name__ == "__main__":
    data = build()
    notes = OUT / "notes.json"
    data["notes"] = json.loads(notes.read_text(encoding="utf-8")) if notes.exists() else {}
    html = TPL.read_text(encoding="utf-8").replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    (OUT / "index.html").write_text(html, encoding="utf-8")
    (OUT / "preview.html").write_text('<!doctype html><meta charset="utf-8">' + html, encoding="utf-8")
    print(f"index.html {len(html) / 1e6:.1f} MB; 行 {len(data['rows'])}")
