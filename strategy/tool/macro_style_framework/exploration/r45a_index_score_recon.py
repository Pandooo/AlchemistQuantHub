"""第四十五轮之一 (SPEC.4.86): 与内部复现项目包对账 —— 风格指数 (锚点 B) 与风格得分 (锚点 A)。纯描述性。
一 六条风格指数与内部日收益相关; 二 在我方成分上复刻内部指数脚本的两处写法 (持有期权重乘后复权价格水平 / 换仓日收益记在新成分), 看相关能否升到 0.99;
三 三个月末六风格得分秩相关 + 可选池前 10% 成分重合。输出 live/rounds/r45/results/ (含复刻写法的指数日收益, 供之二求主导风格)。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r45a_index_score_recon.py"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "style_index_monitor" / "exploration"))
import nation_lib as N  # noqa: E402
import style_lib as L  # noqa: E402

assert L.LIVE, "须 STYLE_LIVE=1"
R45 = HERE.parent / "live" / "rounds" / "r45"; IN, OUT = R45 / "inputs", R45 / "results"; OUT.mkdir(parents=True, exist_ok=True)
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]; CN = dict(zip(STY, ["低波红利", "小微", "价值", "成长", "国家", "大市值"]))

P = L.build_cache(); sig, cols = P["sig"], P["cols"]
S, _ = N.five_style(P)
S["big"] = pd.read_parquet(N.R13 / "style_score_big.parquet").reindex(index=sig, columns=cols)
E = L.Engine(P); px = E.px
CUR = pd.read_csv(N.R13 / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
B = pd.read_csv(IN / "anchor_B_index_daily.csv", encoding="utf-8-sig", index_col=0); B.index = pd.to_datetime(B.index.astype(str))


def hold_internal(k, pick, w0, level, shift):
    """内部 l3_index.py 写法: level → 权重 ∝ w0 × 前一日后复权价格「水平」(正确应为自建仓以来的涨幅);
    shift → 收益日取 换仓日 .. 下次换仓日前一日 (换仓日当天收益记在新成分; 正确应为次日起)。"""
    e, x = E.e[k], E.x[k]
    a, b = (e - 1, x) if shift else (e, x + 1)
    blk = px[a:b][:, pick]
    r = np.where(np.isfinite(blk[1:] / blk[:-1]), blk[1:] / blk[:-1] - 1, 0.0)
    if level:
        wv = w0 * np.where(np.isfinite(blk[:-1]), blk[:-1], 0.0)
    else:
        base = blk[1] if shift else blk[0]
        g = blk[:-1] / base; wv = w0 * np.where(np.isfinite(g), g, 0.0)
        if shift:
            wv[0] = w0
    return (wv * r).sum(1) / wv.sum(1)


def index_internal(picks, level, shift):
    seg = [hold_internal(k, p, E._w(k, p, "sqrt_mv"), level, shift) for k, p in enumerate(picks)]
    return pd.Series(np.concatenate(seg), index=E.days[E.e[0]: E.x[-1]] if shift else E.out_days)


VAR = {"现行": None, "权重乘价格水平": (True, False), "换仓日错位": (False, True), "两处都按内部": (True, True)}
ROWS, VIDX = [], {}
for s in STY:
    pk = E.picks(S[s]); cur = E.index(pk)
    assert float((cur - CUR[s].reindex(cur.index)).abs().max()) < 1e-12          # 现行指数逐位复现
    for lab, f in VAR.items():
        v = cur if f is None else index_internal(pk, *f)
        if lab == "两处都按内部":
            VIDX[s] = v
        j = v.index.intersection(B.index[B[CN[s]].notna()])
        for seg, m in (("全期", j), ("2015 起", j[j >= "2015-01-01"]), ("2021–2023", j[(j >= "2021-01-01") & (j < "2024-01-01")])):
            a, b = v[m], B.loc[m, CN[s]]
            ROWS.append({"风格": CN[s], "写法": lab, "段": seg, "日相关": a.corr(b), "我方年化%": ((1 + a).prod() ** (252 / len(m)) - 1) * 100,
                         "内部年化%": ((1 + b).prod() ** (252 / len(m)) - 1) * 100})
    print("指数", CN[s], flush=True)
T1 = pd.DataFrame(ROWS); T1.round(4).to_csv(OUT / "index_recon.csv", index=False, encoding="utf-8")
VI = pd.DataFrame(VIDX); VI["bench"] = CUR["bench"].reindex(VI.index); VI.to_csv(OUT / "index_daily_internal_writing.csv", encoding="utf-8")

# ── 风格得分 (锚点 A) ──
A_ = pd.read_csv(IN / "anchor_A_scores.csv", encoding="utf-8-sig", dtype={"sig": str}); A_["c6"] = A_["code"].str[:6]
c6 = pd.Index([c[:6] for c in cols]); univ = pd.DataFrame(E.univ, index=sig, columns=c6); pool = pd.DataFrame(E.pool, index=sig, columns=c6)
ROWS = []
for d in sorted(A_["sig"].unique()):
    t = pd.Timestamp(d)
    for s in STY:
        a = A_[(A_["sig"] == d) & (A_["style"] == CN[s])].set_index("c6")["score"]
        o = pd.Series(S[s].loc[t].values, index=c6)[univ.loc[t].values]
        j = a.index.intersection(o.index); m = a[j].notna() & o[j].notna(); j = j[m.values]
        pj = [c for c in j if pool.loc[t, c]]; n = max(int(len(pj) * 0.1), 20)
        top = lambda x: set(x[pj].sort_values(ascending=False, kind="stable").index[:n])  # noqa: E731
        ROWS.append({"月末": d, "风格": CN[s], "内部可投只数": len(a), "我方可投只数": len(o), "共同只数": len(j),
                     "秩相关": a[j].rank().corr(o[j].rank()), "指数成分重合": len(top(a) & top(o)) / n})
T2 = pd.DataFrame(ROWS); T2.round(4).to_csv(OUT / "score_recon.csv", index=False, encoding="utf-8")
pd.set_option("display.width", 220)
print(T1.pivot_table(index=["风格", "段"], columns="写法", values="日相关").round(3).to_string())
print(T1[T1["段"] == "全期"].pivot(index="风格", columns="写法", values="我方年化%").round(1).assign(内部=T1[(T1["段"] == "全期") & (T1["写法"] == "现行")].set_index("风格")["内部年化%"].round(1)).to_string())
print(T2.pivot(index="风格", columns="月末", values="秩相关").round(3).to_string())
print(T2.pivot(index="风格", columns="月末", values="指数成分重合").round(3).to_string())
print("DONE")
