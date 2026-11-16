"""滚动 VWAP 撤单检验结果页 (SPEC E19 第二阶段) → logs/runs/rolling_review{_data.json,.html} (模板 rolling_review.html, 占位符 DATA_BLOB)

截面: 120 个 `L2C6_*` (rounds r69 全市场 / r70 中证1000, 20 组月度), 数据先由 bench/bench_export.py 导出为 logs/runs/rv_bench_data.json:
  两域 20 组柱状图 / 多头净值 / 20 组净值扇形 / 累计 IC / 逐年单调性 / 样本量 (分子事件每股每天中位数, 读 matrix) /
  与股价 · 流通市值 · 20 日波动率 · 20 日换手率的截面秩相关 / 剔除股价、剔除波动率与换手率后的月度秩 IC / 与两个正式因子的相关。
  对照: 两个正式因子 (r65 / r66, 读 logs/runs/bench_data.json)。
择时: logs/runs/rolling_timing_grid.csv (528 个信号) + 对 4 个代表信号重跑 timing.run 取分档逐年收益与净值。
用法 (项目根): .venv/bin/python3 factor/panyue/l2_cancel_rhythm/exploration/vwap/rolling_review.py
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[5]
EXP = ROOT / "factor/panyue/l2_cancel_rhythm/exploration"
RD = ROOT / "factor/panyue/l2_cancel_rhythm/rounds"
OUT = ROOT / "logs/runs"
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(EXP / "selection")); sys.path.insert(0, str(EXP / "timing"))
import robust_review as RR                                                                # noqa: E402
import rolling_timing as RT                                                               # noqa: E402
import timing as T                                                                        # noqa: E402
from quant_core.matrix.matrix_query import MatrixAdapter                                  # noqa: E402

OFFICIAL = ["L2C3_TINY_ALL_AVGAMT_N5", "L2C3_DIFF_OC_TINY_N5"]
BAND = {"0": "≤0.2%", "1": "0.2–0.5%", "2": "0.5–1%", "3": "1–2%", "4": ">2%"}
VOL = {"VS": "小单", "VX": "大单"}; TP = {"O": "下单时刻", "C": "撤单时刻"}; SV = {"A": "全部撤单", "H": "≤10秒撤单"}
PAT = re.compile(r"L2C6_RV_(V[SX])_([OC])([AH])_B(\d)_N(\d+)")
MA = MatrixAdapter()


def panel(name, start="2020-01-01", end="2026-03-31"):
    p = MA.load_panel(name, start=start, end=end)
    p.index = pd.to_datetime(p.index)
    return p


def sample_sizes(cells: list[str]) -> dict:
    days = None
    out = {}
    for cell in cells:
        vol, tp, sv, b = PAT.match(cell + "_N1").groups()[:4]
        p = panel(f"ugreen_cn_eq_stock_l2cancel_1d_vr_day_{vol.lower()}_w{tp.lower()}{sv.lower()}{b}_c")
        p = p[[c for c in p.columns if c[:2] in ("60", "68", "00", "30")]]
        if days is None:
            days = sorted({p.index[p.index >= f"{y}-{m:02d}-01"][0] for y in range(2020, 2026) for m in (1, 4, 7, 10)})
        s = p.loc[days]
        out[cell] = (round(float(s.median(axis=1).median()), 1), round(float(s.quantile(0.1, axis=1).median()), 1))
    return out


def style_checks(codes: list[str], rnd: str) -> dict:
    px = panel("ricequant_cn_eq_stock_quote_1d_close"); ca = panel("ricequant_cn_eq_stock_quote_1d_close_adj")
    mv = panel("gild_cn_eq_stock_valuation_1d_negotiablemv"); to = panel("ricequant_cn_eq_stock_turnover_1d_today")
    vol20 = ca.pct_change().rolling(20, min_periods=15).std(); to20 = to.rolling(20, min_periods=15).mean()
    days = ca.index
    me = pd.Series(days, index=days).groupby(days.to_period("M")).max().values
    out = {}
    for c in codes:
        s = pd.read_parquet(RD / rnd / "factors" / c / "score.parquet"); s.index = pd.to_datetime(s.index)
        acc = {k: [] for k in ("px", "mv", "vol", "to", "ic", "ic_px", "ic_vt")}
        for i in range(len(me) - 1):
            t0 = me[i]
            if t0 not in s.index:
                continue
            k0, k1 = days.get_loc(t0), days.get_loc(me[i + 1])
            if k1 + 1 >= len(days):
                break
            ret = ca.iloc[k1 + 1] / ca.iloc[k0 + 1] - 1                                  # T+1 收盘建仓 → 下个信号日 T+1 收盘
            X = pd.DataFrame({"f": s.loc[t0], "r": ret, "px": px.loc[t0], "mv": mv.loc[t0] if t0 in mv.index else np.nan,
                              "vol": vol20.loc[t0], "to": to20.loc[t0] if t0 in to20.index else np.nan})
            X = X.dropna(subset=["f", "r", "px", "vol"])
            if len(X) < 500:
                continue
            R = X.rank()
            acc["ic"].append(R.f.corr(R.r))
            b = np.polyfit(R.px, R.f, 1); acc["ic_px"].append((R.f - np.polyval(b, R.px)).corr(R.r))
            Z = R.dropna(subset=["to"])
            A = np.column_stack([np.ones(len(Z)), Z.vol, Z.to]); beta = np.linalg.lstsq(A, Z.f, rcond=None)[0]
            acc["ic_vt"].append((Z.f - A @ beta).corr(Z.r))
            if i % 3 == 0:
                for k in ("px", "mv", "vol", "to"):
                    acc[k].append(R.f.corr(R[k]))
        ir = lambda x: round(float(np.mean(x) / np.std(x) * np.sqrt(12)), 2)              # noqa: E731
        out[c] = dict(corr_px=round(float(np.nanmean(acc["px"])), 3), corr_mv=round(float(np.nanmean(acc["mv"])), 3),
                      corr_vol=round(float(np.nanmean(acc["vol"])), 3), corr_to=round(float(np.nanmean(acc["to"])), 3),
                      ic_m=round(float(np.mean(acc["ic"])), 4), ir_m=ir(acc["ic"]),
                      ic_px=round(float(np.mean(acc["ic_px"])), 4), ir_px=ir(acc["ic_px"]),
                      ic_vt=round(float(np.mean(acc["ic_vt"])), 4), ir_vt=ir(acc["ic_vt"]))
    return out


def corr_official(codes: list[str]) -> dict:
    S = {}
    for c, rnd in [(c, "r69") for c in codes] + [(c, "r65") for c in OFFICIAL]:
        s = pd.read_parquet(RD / rnd / "factors" / c / "score.parquet"); s.index = pd.to_datetime(s.index); S[c] = s
    ds = sorted(set.intersection(*[set(v.index) for v in S.values()]))[::10]
    return {c: [round(float(np.nanmean([S[c].loc[d].rank().corr(S[o].loc[d].rank()) for d in ds])), 3) for o in OFFICIAL] for c in codes}


def timing_part() -> dict:
    G = pd.read_csv(OUT / "rolling_timing_grid.csv")
    R = G[G.组 == "滚动VWAP"]
    band_all = [dict(距离=b, 均值=round(float(R[R.距离 == b].逐年ρ均.mean()), 3), 达标占比=round(float((R[R.距离 == b].逐年ρ均 >= .5).mean()), 3))
                for b in BAND.values()]
    nod = G[G.组 == "不加距离"]
    fam = R[R.体量.isin(["大单100–500万", "大单≥100万"]) & (R.时段 == "开盘9:30–10:00") & (R.存活 == "≤10秒")]
    fam_rows = {f"{v} · {t}": [float(fam[(fam.体量 == v) & (fam.时点 == t) & (fam.距离 == b)].逐年ρ均.iloc[0]) for b in BAND.values()]
                for v in ("大单100–500万", "大单≥100万") for t in ("下单", "撤单")}
    P = pd.read_parquet(RT.CACHE / "panel.parquet"); P.index = pd.to_datetime(P.index)
    old = T.inputs_legacy_from_cache(); den = old.den.reindex(P.index)
    specs = [("滚动 VWAP 1–2% (大单100–500万 · 开盘 · ≤10秒 · 下单时刻)", RT.numerator(P, 3, "open", "h", "o", "3")),
             ("同条件 · 滚动 VWAP ≤0.2%", RT.numerator(P, 3, "open", "h", "o", "0")),
             ("同条件 · 不加距离", RT.numerator(P, 3, "open", "h", "o", "01234n")),
             ("旧信号 · 累计 VWAP ≥4% (早午开盘各 30 分)", old.num.reindex(P.index))]
    sig = []
    for lab, num in specs:
        r = T.run(pd.DataFrame({"num": num, "den": den}).dropna(subset=["den"]))
        sig.append(dict(name=lab, summary=r["summary"], bins=r["bins"], years={y: v for y, v in r["years"].items() if y >= "2021"},
                        nav=r["nav"], daily=round(float(num.loc[T.START:].mean()), 1)))
    return dict(band_all=band_all, nod_mean=round(float(nod.逐年ρ均.mean()), 3), fam=fam_rows, signals=sig, n_signals=int(len(R) + len(nod) + 1))


def main() -> int:
    rv = json.loads((OUT / "rv_bench_data.json").read_text())
    bench = json.loads((OUT / "bench_data.json").read_text())
    sh = RR.shapes(rv)
    shb = RR.shapes(bench).loc[OFFICIAL]
    codes = sorted(rv["fac"])
    cells = sorted({re.sub(r"_N\d+$", "", c) for c in codes})
    print(f"截面 {len(codes)} 个因子 / {len(cells)} 个口径格", flush=True)
    samp = sample_sizes(cells); print("样本量完成", flush=True)
    sty = style_checks(codes, "r69"); sty.update(style_checks(OFFICIAL, "r65")); print("风格检验完成", flush=True)
    co = corr_official([c for c in codes if c.endswith("_N5")]); print("与正式因子相关完成", flush=True)
    fac = {}
    for src, ids, S in ((rv, codes, sh), (bench, OFFICIAL, shb)):
        for c in ids:
            v, r = src["fac"][c], S.loc[c]
            m = PAT.match(c)
            meta = (dict(vol=m[1], tp=m[2], sv=m[3], band=m[4], cell=re.sub(r"_N\d+$", "", c), med=samp[re.sub(r"_N\d+$", "", c)][0],
                         p10=samp[re.sub(r"_N\d+$", "", c)][1], co=co.get(c)) if m else dict(cell=c, official=True))
            fac[c] = dict(n=v["n"], sm=int(v["sm"]), m=v["m"], s=v["s"], yr={"A": r.yrA, "B": r.yrB},
                          half={k: round(float(r[k]), 2) for k in ("loA", "hiA", "loB", "hiB")}, **sty[c], **meta)
    tim = timing_part(); print("择时部分完成", flush=True)
    blob = dict(dates=rv["dates"], fac=fac, cells={cl: sorted([c for c in codes if c.startswith(cl + "_N")], key=lambda k: fac[k]["sm"]) for cl in cells},
                official=OFFICIAL, band=BAND, vol=VOL, tp=TP, sv=SV, timing=tim)
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    data = json.dumps(clean(blob), ensure_ascii=False, separators=(",", ":"), default=float, allow_nan=False)
    (OUT / "rolling_review_data.json").write_text(data)
    tpl = (pathlib.Path(__file__).parent / "rolling_review.html").read_text()
    assert "</script>" not in data and "DATA_BLOB" in tpl
    (OUT / "rolling_review.html").write_text(tpl.replace("DATA_BLOB", data))
    print(f"写出 {OUT / 'rolling_review.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
