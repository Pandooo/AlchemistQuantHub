"""撤单因子稳健复选 (用户 2026-10-12 方向): 条件够粗、样本够大, 再看多头收益 / 分组单调稳定 / IC。
→ logs/runs/robust_review_data.json + logs/runs/robust_review.html (模板 robust_review.html, 占位符 DATA_BLOB)

筛选口径 (候选批次 = 同一口径格任一平滑档满足 ①②③):
  ① 样本: 分子涉及的撤单事件, 每只股票每天笔数的中位数 ≥ 100 (差值型取较小一侧)
  ② 条件: 体量 / 时段 / 存活或节拍 三类筛选条件里最多用两类
  ③ 质量: 两域 (全市场 r65 / 中证1000 r66, 20 组月度) 单调性 |ρ| ≥ 0.8 且同向, 两域覆盖率 > 80%, 全市场 |IC| ≥ 0.03
另报 (不作门槛): 前后半段单调、逐年单调、多头组名次、与股价/流通市值的截面秩相关、剔除股价后的月度秩 IC。
对照组 = 2026-09-21 版正式五因子所在口径格。

样本量: 24 个季初交易日 (2020Q1–2025Q4), 仅 A 股。★ 直接读 .data/raw/derived 撤单聚合表 (对应笔数 matrix 已在
2026-09-21 清理时删除); 只作诊断统计, 不进入任何因子计算。
用法 (项目根): .venv/bin/python3 factor/panyue/l2_cancel_rhythm/exploration/selection/robust_review.py
"""
from __future__ import annotations

import importlib
import inspect
import json
import pathlib
import re
import warnings

import duckdb
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[5]
EXP = ROOT / "factor/panyue/l2_cancel_rhythm/exploration"
RD = ROOT / "factor/panyue/l2_cancel_rhythm/rounds"
RAW = ROOT / ".data/raw/derived"
OUT = ROOT / "logs/runs"
MED_MIN, NCOND_MAX, MONO_MIN, COV_MIN, IC_MIN = 100, 2, 0.8, 0.8, 0.03
OFFICIAL_0921 = {"L2C3_NORHY_AVGAMT_N5": "原正式②", "L2C3_SV_DIFF_M10_30": "原正式④", "L2C3_SV_SHARE_S30_60_N5": "原正式⑤",
                 "L2C3_CLOSE_TINY_SUB100_ALL_N1": "原正式①", "L2C3_SV_DIFFAMT_S10_30_N5": "原正式③"}
VOL = ("小单", "中小单", "中大单")
SESS = ("集合竞价", "开盘", "尾盘", "隔夜")
LAT = ("前100ms", "四分之一秒", "半秒", "3秒", "6秒", "整数秒", "非节拍", "节拍", "<1秒", "1–10秒", "10–30秒", "30–60秒",
       "1–10分", "10–30分", "≥30分", "其余存活段")


def ncond(name: str) -> int:
    body = name.split("·", 1)[1].rsplit("·", 1)[0]
    return sum(int(any(k in body for k in ks)) for ks in (VOL, SESS, LAT))


def family(cell: str) -> str:
    if "AVGAMT" in cell:
        return "单笔委托额"
    if "DIFF" in cell:
        return "开盘减尾盘"
    if re.search(r"_AMTSHARE_|_SHARE_|_OWN$|_ALL$", cell):
        return "占比"
    if re.search(r"_AMT(_|$)", cell):
        return "委托金额"
    return "其他"


# ---------------------------------------------------------------- 样本量
def sample_sizes(cells: list[str]) -> pd.DataFrame:
    reg = {}
    for m in ["l2_cancel_sessband", "l2_cancel_survival", "l2_cancel_norhythm", "l2_cancel_rhythm", "l2_cancel_sessrhythm"]:
        mod = importlib.import_module(f"matrix.ugreen.{m}")
        for _, c in inspect.getmembers(mod, inspect.isclass):
            mn = getattr(c, "matrix_name", None)
            if not mn or "l2cancel_1d" not in str(mn):
                continue
            tbl = getattr(c, "raw_table", "") or "derived/" + str(getattr(c, "matrix_source", "")).split(".", 1)[-1]
            cols = getattr(c, "cols", ()) or ((c.raw_column,) if getattr(c, "raw_column", None) else ())
            if cols:
                reg[mn] = (tbl.split("/", 1)[-1], tuple(cols))
    src = (EXP / "factor_grid_full.py").read_text() + (EXP / "factor_smooth_variants.py").read_text()
    deps = {}
    for b in re.split(r"\nclass ", src):
        m = re.search(r'factor_code = "(L2C3_[0-9A-Z_]+)"', b)
        if not m:
            continue
        cell = m.group(1) if m.group(1) in cells else re.sub(r"_N[15]$", "", m.group(1))
        if cell in cells and cell not in deps:
            deps[cell] = re.findall(r'(?:Dependency\("|_MX_C3\.format\(")(ugreen_cn_eq_stock_l2cancel_1d_[a-z0-9_]+|[a-z0-9_]+)"', b)
    def full(x):
        return x if x.startswith("ugreen_") else f"ugreen_cn_eq_stock_l2cancel_1d_{x}"
    def cnt_sib(mn):
        for a, z in (("_fillcnt", "_cnt"), ("_fill", "_cnt"), ("_amt", "_cnt"), ("amt", "")):
            if mn.endswith(a) and mn[: -len(a)] + z in reg:
                return mn[: -len(a)] + z
        return mn if not re.search(r"(amt|fill)$", mn) else None
    ev = {c: [s for s in (cnt_sib(full(x)) for x in ds) if s] for c, ds in deps.items()}
    days = sorted(p.stem for p in (RAW / "cn_eq_stock_l2_unknow_cancel_sessband").glob("*.parquet"))
    pick = sorted({next(x for x in days if x[:6] >= f"{y}{q:02d}") for y in range(2020, 2026) for q in (1, 4, 7, 10)})
    stock = "(symbol LIKE '60%' OR symbol LIKE '68%' OR symbol LIKE '00%' OR symbol LIKE '30%')"
    need: dict[str, set] = {}
    for c in ev.values():
        for s in c:
            need.setdefault(reg[s][0], set()).add(s)
    med = {}
    con = duckdb.connect()
    for tbl, mns in need.items():
        files = [str(RAW / tbl / f"{x}.parquet") for x in pick if (RAW / tbl / f"{x}.parquet").exists()]
        sel = ", ".join(f'CAST(({" + ".join(reg[mn][1])}) AS DOUBLE) AS "{mn}"' for mn in sorted(mns))
        df = con.execute(f"SELECT date, symbol, {sel} FROM read_parquet({files}) WHERE {stock}").df()
        for mn in mns:
            g = df.groupby("date")[mn]
            med[mn] = (float(g.median().median()), float(g.quantile(0.1).median()))
    # 「其余存活段」= 尾盘小单 − 节拍 − 非节拍, 不能取依赖里最小的那列
    sb = [str(RAW / "cn_eq_stock_l2_unknow_cancel_sessband" / f"{x}.parquet") for x in pick]
    nr = [str(RAW / "cn_eq_stock_l2_unknow_cancel_norhythm" / f"{x}.parquet") for x in pick]
    o = con.execute(f"""SELECT s.date, s.close_tiny_cnt - coalesce(n.close_tiny_rhy, 0) - coalesce(n.close_tiny_norhy, 0) AS v
        FROM read_parquet({sb}) s LEFT JOIN read_parquet({nr}) n USING (date, symbol) WHERE {stock.replace('symbol', 's.symbol')}""").df()
    other = (float(o.groupby("date").v.median().median()), float(o.groupby("date").v.quantile(0.1).median()))
    rows = []
    for c in cells:
        if c == "L2C3_OTHER_DIFF_OC":
            rows.append((c, *other))
        elif ev.get(c):
            k = min(ev[c], key=lambda s: med[s][0])
            rows.append((c, *med[k]))
    return pd.DataFrame(rows, columns=["cell", "med", "p10"]).set_index("cell")


# ---------------------------------------------------------------- 分组形状
def shapes(bench: dict) -> pd.DataFrame:
    dates = pd.to_datetime(bench["dates"])
    yrs = (dates[-1] - dates[0]).days / 365.25
    yb = [0] + [i for i in range(1, len(dates)) if dates[i].year != dates[i - 1].year] + [len(dates) - 1]
    years = [dates[yb[i]].year for i in range(len(yb) - 1)]
    x = np.arange(20)
    rows = []
    for code, v in bench["fac"].items():
        if v["f"] != "twap" or not v["m"].get("A") or not v["m"].get("B"):
            continue
        sgn = np.sign(v["m"]["A"]["mono"]) or 1.0
        r = dict(code=code, cell=v["cell"], sm=v["sm"])
        for dk in ("A", "B"):
            g = np.array(v["s"][dk]["g"], float)
            ann = (g[:, -1] / g[:, 0]) ** (1 / yrs) - 1
            r[f"mono{dk}"] = spearmanr(x, ann)[0]
            r[f"lo{dk}"] = sgn * spearmanr(x[:10], ann[:10])[0]
            r[f"hi{dk}"] = sgn * spearmanr(x[10:], ann[10:])[0]
            yr = [sgn * spearmanr(x, g[:, yb[i + 1]] / g[:, yb[i]])[0] for i in range(len(yb) - 1)]
            r[f"yr{dk}"] = {str(y): (None if not np.isfinite(val) else round(float(val), 3)) for y, val in zip(years, yr)}
            r[f"yrok{dk}"] = sum(1 for y, val in zip(years, yr) if y <= 2025 and np.isfinite(val) and val >= 0.5)
        rows.append(r)
    return pd.DataFrame(rows).set_index("code")


# ---------------------------------------------------------------- 与股价 / 市值, 剔除股价后的 IC
def price_checks(codes: list[str]) -> dict:
    from quant_core.matrix.matrix_query import MatrixAdapter
    ma = MatrixAdapter()
    px = ma.load_panel("ricequant_cn_eq_stock_quote_1d_close", start="2020-01-01", end="2026-03-31")
    ca = ma.load_panel("ricequant_cn_eq_stock_quote_1d_close_adj", start="2020-01-01", end="2026-03-31")
    mv = ma.load_panel("gild_cn_eq_stock_valuation_1d_negotiablemv", start="2020-01-01", end="2026-03-31")
    days = ca.index
    me = pd.Series(days, index=days).groupby(days.to_period("M")).max().values
    out = {}
    for c in codes:
        s = pd.read_parquet(RD / "r65" / "factors" / c / "score.parquet")
        s.index = pd.to_datetime(s.index)
        cp, cm, ic, icr = [], [], [], []
        for i in range(len(me) - 1):
            t0 = me[i]
            if t0 not in s.index:
                continue
            k0, k1 = days.get_loc(t0), days.get_loc(me[i + 1])
            if k1 + 1 >= len(days):
                break
            ret = ca.iloc[k1 + 1] / ca.iloc[k0 + 1] - 1                     # T+1 收盘建仓 → 下个信号日 T+1 收盘
            f, p = s.loc[t0].reindex(ret.index), px.loc[t0].reindex(ret.index)
            ok = f.notna() & ret.notna() & p.notna()
            if ok.sum() < 500:
                continue
            fr, pr, rr = f[ok].rank(), p[ok].rank(), ret[ok].rank()
            ic.append(fr.corr(rr))
            b = np.polyfit(pr, fr, 1)
            icr.append((fr - np.polyval(b, pr)).corr(rr))                   # 秩空间对股价回归后的残差
            if i % 3 == 0:
                cp.append(fr.corr(pr))
                m = mv.loc[t0].reindex(ret.index)[ok] if t0 in mv.index else None
                if m is not None and m.notna().sum() > 500:
                    cm.append(fr.corr(m.rank()))
        ic, icr = np.array(ic), np.array(icr)
        out[c] = dict(corr_px=round(float(np.mean(cp)), 3), corr_mv=round(float(np.mean(cm)), 3) if cm else None,
                      ic_m=round(float(ic.mean()), 4), ir_m=round(float(ic.mean() / ic.std() * np.sqrt(12)), 2),
                      ic_res=round(float(icr.mean()), 4), ir_res=round(float(icr.mean() / icr.std() * np.sqrt(12)), 2))
    return out


def corr_matrix(codes: list[str]) -> list[list[float]]:
    S = {}
    for c in codes:
        s = pd.read_parquet(RD / "r65" / "factors" / c / "score.parquet")
        s.index = pd.to_datetime(s.index)
        S[c] = s
    dates = sorted(set.intersection(*[set(s.index) for s in S.values()]))[::10]
    acc = cnt = None
    for dt in dates:
        C = pd.DataFrame({c: S[c].loc[dt] for c in codes}).rank().corr(min_periods=100).values
        g = np.isfinite(C)
        acc = np.where(g, C, 0) if acc is None else acc + np.where(g, C, 0)
        cnt = g.astype(int) if cnt is None else cnt + g.astype(int)
    return np.round(acc / np.maximum(cnt, 1), 3).tolist()


def main() -> int:
    bench = json.loads((OUT / "bench_data.json").read_text())
    names = {}
    for f in ("factor_grid_full.py", "factor_smooth_variants.py"):
        names.update(dict(re.findall(r'factor_code = "(L2C[0-9A-Z_]+)"\s*\n\s*factor_name = "([^"]+)"', (EXP / f).read_text())))
    sh = shapes(bench)
    cells = sorted(sh.cell.unique())
    samp = sample_sizes(cells)
    t = sh.join(samp, on="cell")
    for c in t.index:
        v = bench["fac"][c]
        t.loc[c, "name"] = names.get(c, v["n"])
        t.loc[c, "cov"] = min(v["m"]["A"]["cov"] or 0, v["m"]["B"]["cov"] or 0)
        t.loc[c, "icA"] = v["m"]["A"]["ic"]
        t.loc[c, "rkA"], t.loc[c, "rkB"] = v["m"]["A"]["rk"], v["m"]["B"]["rk"]
    t["ncond"] = t.name.map(ncond)
    t["g_samp"] = t.med >= MED_MIN
    t["g_cond"] = t.ncond <= NCOND_MAX
    t["g_mono"] = (t.monoA.abs() >= MONO_MIN) & (t.monoB.abs() >= MONO_MIN) & (np.sign(t.monoA) == np.sign(t.monoB))
    t["g_half"] = (t[["loA", "hiA", "loB", "hiB"]] >= 0.5).all(axis=1)
    t["g_year"] = (t.yrokA >= 5) & (t.yrokB >= 4)
    t["g_top"] = (t.rkA == 1) & (t.rkB == 1)
    t["screen"] = t.g_samp & t.g_cond & t.g_mono & (t["cov"] > COV_MIN) & (t.icA.abs() >= IC_MIN)
    funnel = []
    m = pd.Series(True, index=t.index)
    for lab, col in (("样本量 ≥100 笔/股/天", "g_samp"), ("条件 ≤2 类", "g_cond"), ("两域单调 |ρ|≥0.8 同向", "g_mono")):
        m &= t[col]
        funnel.append([lab, int(m.sum()), int(t[m].cell.nunique())])
    m &= (t["cov"] > COV_MIN) & (t.icA.abs() >= IC_MIN)
    funnel.append(["覆盖率 >80% · |IC|≥0.03", int(m.sum()), int(t[m].cell.nunique())])
    batch_cells = sorted(t[t.screen].cell.unique())
    ref_cells = sorted({t.loc[c, "cell"] for c in OFFICIAL_0921} - set(batch_cells))
    show = t[t.cell.isin(batch_cells + ref_cells)].copy()

    def pick(cell):                                                       # 卡片默认平滑档: 批次取最稳, 对照取原正式档
        g = show[show.cell == cell]
        off = [c for c in g.index if c in OFFICIAL_0921]
        if cell in ref_cells and off:
            return off[0]
        g = g[g.screen] if g.screen.any() else g
        return (g[["monoA", "monoB"]].abs().min(axis=1) + 0.05 * (g.yrokA + g.yrokB)).idxmax()
    default = {c: pick(c) for c in batch_cells + ref_cells}
    order = sorted(batch_cells, key=lambda c: -(show.loc[default[c], ["monoA", "monoB"]].abs().min()))
    pc = price_checks(list(show.index))
    reps = [default[c] for c in order + ref_cells]
    fac = {}
    for c in show.index:
        r, v = show.loc[c], bench["fac"][c]
        fac[c] = dict(n=r["name"], cell=r.cell, sm=int(r.sm), fam=family(r.cell), med=round(float(r.med), 1), p10=round(float(r.p10), 1),
                      nc=int(r.ncond), tag=OFFICIAL_0921.get(c), screen=bool(r.screen),
                      gates={k: bool(r[f"g_{k}"]) for k in ("samp", "cond", "mono", "half", "year", "top")},
                      half={k: round(float(r[k]), 2) for k in ("loA", "hiA", "loB", "hiB")},
                      yr={"A": r.yrA, "B": r.yrB}, **pc[c], m=v["m"], s=v["s"])
    blob = dict(dates=bench["dates"], funnel=funnel, n_total=int(len(t)), n_cells=len(cells),
                batch=order, ref=ref_cells, default=default, fac=fac, reps=reps, corr=corr_matrix(reps),
                cells={c: sorted(show[show.cell == c].index, key=lambda k: int(show.loc[k, "sm"])) for c in order + ref_cells})
    (OUT / "robust_review_data.json").write_text(json.dumps(blob, ensure_ascii=False, separators=(",", ":")))
    tpl = (pathlib.Path(__file__).parent / "robust_review.html").read_text()
    data = json.dumps(blob, ensure_ascii=False, separators=(",", ":"))
    assert "</script>" not in data and "DATA_BLOB" in tpl
    (OUT / "robust_review.html").write_text(tpl.replace("DATA_BLOB", data))
    print("漏斗:", funnel)
    print(f"候选批次 {len(order)} 个口径格 · 对照 {len(ref_cells)} 个 · 页面因子 {len(fac)} 个 → {OUT / 'robust_review.html'}")
    for c in order + ref_cells:
        d = default[c]
        print(f"  {d:32s} {fac[d]['n']:34s} 样本 {fac[d]['med']:>7.1f}  ρ {show.loc[d,'monoA']:+.2f}/{show.loc[d,'monoB']:+.2f}  "
              f"股价相关 {fac[d]['corr_px']:+.2f}  剔股价 IC {fac[d]['ic_res']:+.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
