"""VWAP 网格回测结果导出。

两层产出:
  · 表格层 (全部因子 × 各域): 年化 / 最大回撤 / 单调性ρ / IC / 覆盖率
  · 时序层 (同样是全部因子): 十组净值 / 累计IC / 逐年分组

★ 时序层为什么能全量存: 日期轴、基准净值、年份列表在**域内共享** (原先每个因子各存一份日期
  字符串, 光这一项就占掉大头); 相对净值不存, 由前端用 净值 ÷ 基准 现算; 数值整数编码
  (净值 ×1000, 累计IC ×100, 逐年收益 ×10000)。单因子从约 25 KB 降到约 6 KB。
  这么做是为了修好"表格点行跳图"的联动 —— 之前只有排名靠前的 80 个有曲线, 其余 768 行点了没反应。

★ 落点在 logs/runs/ 而不是 scratchpad: 2026-09-18 OOM 重启后 /private/tmp 被清空, 本脚本丢过一次。

环境变量: VG_DOMAINS=r55 只导某域 · VG_OUT=文件名 · VG_NOTE=报告里的一行状态说明
"""
from __future__ import annotations
import json, os, sys
os.chdir("/Volumes/panyue_ssd/Projects/AlchemistQuantHub")
from pathlib import Path
import numpy as np, pandas as pd

OUT = Path("logs/runs")
FD = Path("factor/panyue/l2_cancel_rhythm/rounds")
DPY, MONO_MIN, NPT = 252, 0.3, 90
MIN_COV = 0.02   # 覆盖率低于此值视为样本过稀, 不参与排名/作图

# 两轮网格共用本脚本: 因子编码都是「前缀 + 五段」, 只是维度字典与轮次不同。
# VG_GRID=c3 (第三轮 848 个, 默认) / c4 (第四轮 192 个)
_GRIDS = {
    "c3": dict(
        prefix="L2C3_VG_", rounds=[("r55", "全市场"), ("r56", "沪深300")],
        period="2020-01-02~2026-03-31",
        dims=dict(
            dirn={"TOT": "总撤单", "BUY": "买单撤单", "SELL": "卖单撤单", "IMB": "买卖失衡", "CQ": "撤单总量"},
            sess={"DAY": "全天", "OPEN": "开盘", "CLOSE": "尾盘"},
            vol={"VS": "小单≤4万", "VM": "中小单4–20万", "VL": "中大单20–100万", "VX": "大单>100万"},
            dist={"D0": "VWAP±0.1%", "D1": "偏离0.1–0.3%", "D2": "偏离0.3–1%", "D3": "偏离>1%"},
            stat={"S0": "失衡本身", "S1": "占全天撤单比", "S3": "占全天资金量比", "S4": "与昨天同口径比",
                  "S5": "与昨天尾盘除时间口径比", "S6": "与今天尾盘同口径比"}),
        dim_labels=("撤单口径", "时段 (按下单时刻)", "订单资金量 (委托价 × 原始委托量)",
                    "VWAP 距离 (取绝对值)", "统计方式"),
    ),
    "c4": dict(
        prefix="L2C4_", rounds=[("r57", "全市场"), ("r58", "沪深300")],
        period="2020-01-02~2026-03-31",
        dims=dict(
            dirn={"ALL": "全部撤单", "HF": "十秒内高频撤单"},
            sess={"DAY": "全天", "OPEN": "开盘"},
            vol={"VS": "小单≤4万", "VX": "大单>100万"},
            dist={"F0": "VWAP±0.1%", "F1": "偏离0.1–0.3%", "F2": "偏离0.3–0.5%", "F3": "偏离0.5–1%",
                  "F4": "偏离1–2%", "F5": "偏离2–4%", "F6": "偏离4–8%", "F7": "偏离>8%"},
            stat={"S1": "占全天撤单比", "S3": "占全天资金量比", "S4": "占比昨日环比"}),
        dim_labels=("撤单口径", "时段 (按下单时刻)", "订单资金量 (委托价 × 原始委托量)",
                    "VWAP 距离 (取绝对值)", "统计方式"),
    ),
    "c5": dict(
        prefix="L2C5_", rounds=[("r59", "全市场"), ("r60", "沪深300")],
        period="2020-01-02~2026-03-31",
        dims=dict(
            dirn={"G1": "10秒–1分·撤单时刻", "G2": "1–5分·撤单时刻", "G3": "5–30分·撤单时刻",
                  "K0": "全部撤单·下单时刻", "K1": "10秒–1分·下单时刻",
                  "K2": "1–5分·下单时刻", "K3": "5–30分·下单时刻"},
            sess={"VS": "小单≤4万", "VX": "大单>100万"},          # 第五轮第 2 段是体量
            vol={f"F{i}": lab for i, lab in enumerate(
                ["VWAP±0.1%", "偏离0.1–0.3%", "偏离0.3–0.5%", "偏离0.5–1%",
                 "偏离1–2%", "偏离2–4%", "偏离4–8%", "偏离>8%"])},   # 第 3 段是距离
            dist={"N5": "5 日平滑", "N10": "10 日平滑"},           # 第 4 段是平滑
            stat={}),
        # ★ 第五轮的段序与三/四轮不同, dims 的键是**错位复用**的 (sess 位装体量、
        # vol 位装距离、dist 位装平滑)。标签必须随 grid 走, 否则报告会把"体量"显示成
        # "时段"、"距离"显示成"资金量" —— 标签错位比没有标签更误导。
        dim_labels=("撤单口径 (存活档 · 计时点)", "订单资金量 (委托价 × 原始委托量)",
                    "VWAP 距离 (取绝对值)", "平滑窗口", ""),
    ),
}
_G = _GRIDS[os.environ.get("VG_GRID", "c3")]
PREFIX = _G["prefix"]
DIRN, SESS, VOL, DIST, STAT = (_G["dims"][k] for k in ("dirn", "sess", "vol", "dist", "stat"))

_ALL_DOM = _G["rounds"]
_pick = os.environ.get("VG_DOMAINS", "").strip()
DOM = [d for d in _ALL_DOM if d[0] in _pick.split(",")] if _pick else _ALL_DOM
r4 = lambda v: None if v is None or not np.isfinite(v) else round(float(v), 4)
r3 = lambda v: None if v is None or not np.isfinite(v) else round(float(v), 3)


def parse(code: str):
    """把因子编码拆成 5 段供筛选器用。第三/四轮是 5 段, 第五轮只有 4 段 (口径·体量·距离·平滑),
    缺的一段补空串 —— 筛选器和名字都按 _G['dims'] 的字典渲染, 空段自然不出现。"""
    p = code[len(PREFIX):].split("_")
    if len(p) == 4:
        return p[0], p[1], p[2], p[3], ""
    return "_".join(p[:-4]), p[-4], p[-3], p[-2], p[-1]


def thin(n, k=NPT):
    if n <= k: return list(range(n))
    s = -(-n // k); ix = list(range(0, n, s))
    if ix[-1] != n - 1: ix.append(n - 1)
    return ix


# ── 各域基准 (2026-09-19 用户指出) ──────────────────────────────────────────
# 回测产物里的 benchmark_nav 是驱动当时硬写的万得全A, 两个域都是。平台其实为每个域定义了
# 自己的基准 (全市场=万得全A 881001.WI, 沪深300=沪深300指数 000300)。相对收益由本脚本
# 自己用 分组净值 ÷ 基准 算, 所以**换基准不需要重跑回测**, 在这里换即可。
# 区间涨跌差别很大 (2020-01~2026-03: 万得全A +44.5% vs 沪深300 +7.2%), 用错会让沪深300
# 域的相对年化系统性高估。
_BENCH_CACHE: dict[str, pd.Series] = {}


def bench_for(dom_label: str, index) -> pd.Series:
    import warnings as _w
    if dom_label not in _BENCH_CACHE:
        from quant_core.factor.analysis_build import UNIVERSE_SPECS
        from quant_core.data.matrix import MatrixAdapter
        uni = {"全市场": "all_market", "沪深300": "hs300", "中证1000": "csi1000", "中证2000": "csi2000"}[dom_label]
        sp = UNIVERSE_SPECS[uni]
        col = sp.get("benchmark_col") or sp["benchmark"]
        with _w.catch_warnings():
            _w.simplefilter("ignore")
            raw = MatrixAdapter().get_matrix(sp["benchmark_field"], columns=[col], warn_stale=False)[col]
        raw.index = pd.to_datetime(raw.index.get_level_values(-1) if raw.index.nlevels > 1 else raw.index)
        raw = raw[~raw.index.duplicated(keep="last")].sort_index().dropna()
        _BENCH_CACHE[dom_label] = raw
        print(f"  基准 {dom_label} = {sp['benchmark']} ({len(raw)} 日)")
    b = _BENCH_CACHE[dom_label].reindex(pd.to_datetime(index)).ffill()
    return b / b.iloc[0]          # 归一到起点 1.0, 与回测的 benchmark_nav 同约定


def read(d: Path, series: bool, dom_label: str = "全市场"):
    if not (d / "summary.parquet").exists():
        # 结构上跑不出回测的格子: 稀疏到凑不出有效调仓日程, run_score_backtest 抛错不落产物
        return {"nobt": True, "sparse": True, "cov": None, "ic": None, "icir": None, "mono": None,
                "dir": False, "long_end": None, "ann_abs": None, "ann_rel": None,
                "mdd_abs": None, "mdd_rel": None, "ls": None, "ic_win": None}
    s = pd.read_parquet(d / "summary.parquet").iloc[0]
    cov = float(getattr(s, "coverage", np.nan))
    ln = pd.read_parquet(d / "long_nav.parquet")
    # 样本过稀: 比值型统计在稀有条件下分子分母凑不齐, 回测无有效调仓点, 基准列都不会生成
    if "benchmark_nav" not in ln.columns or not np.isfinite(cov) or cov < MIN_COV:
        return {"sparse": True, "nobt": False,
                "cov": (None if not np.isfinite(cov) else round(float(cov), 9)),
                "ic": None, "icir": None, "mono": None, "dir": False, "long_end": None,
                "ann_abs": None, "ann_rel": None, "mdd_abs": None, "mdd_rel": None,
                "ls": None, "ic_win": None}
    g = pd.read_parquet(d / "group_summary.parquet").set_index("group")["annualized_return"]
    rho = float(pd.Series(range(len(g))).corr(pd.Series(g.values), method="spearman"))
    if not np.isfinite(rho): rho = 0.0
    directional = abs(rho) >= MONO_MIN
    li = (len(g) - 1) if rho >= 0 else 0
    si = 0 if rho >= 0 else (len(g) - 1)
    gn = pd.read_parquet(d / "group_nav.parquet")
    b = bench_for(dom_label, gn.index); n = len(gn)
    rel = {c: gn[c] / b for c in gn.columns}
    ann = lambda x: float(x.iloc[-1]) ** (DPY / n) - 1
    mdd = lambda x: float((x / x.cummax() - 1).min())
    ics = pd.read_parquet(d / "ic_series.parquet"); icv = ics[ics.columns[0]].dropna()
    rec = {"ic": r4(s.ic), "icir": r3(s.icir), "mono": r3(rho), "dir": bool(directional),
           "long_end": str(g.index[li]),
           "ann_abs": r4(ann(gn[gn.columns[li]])) if directional else None,
           "ann_rel": r4(ann(rel[gn.columns[li]])) if directional else None,
           "mdd_abs": r4(mdd(gn[gn.columns[li]])) if directional else None,
           "mdd_rel": r4(mdd(rel[gn.columns[li]])) if directional else None,
           "ls": r4(ann(rel[gn.columns[li]]) - ann(rel[gn.columns[si]])) if directional else None,
           "ic_win": r4(float((icv > 0).mean())) if len(icv) else None,
           "cov": r4(cov), "sparse": False, "nobt": False}
    if series:
        ix = thin(n)
        rec["nav"] = [[int(round(float(gn[c].iloc[i]) * 1000)) for i in ix] for c in gn.columns]
        rec["labels"] = [str(x) for x in g.index]
        cic = icv.cumsum().reindex(gn.index).ffill()   # 各因子 IC 有效日数不同, 统一贴到净值日期轴
        rec["cum_ic"] = [None if not np.isfinite(v) else int(round(float(v) * 100))
                         for v in cic.iloc[ix].to_numpy()]
        yrs = sorted({pd.Timestamp(x).year for x in gn.index})
        rec["year_groups"] = []
        for y in yrs:
            sub = gn[pd.DatetimeIndex(gn.index).year == y]
            rec["year_groups"].append(
                [int(round(float(sub[c].iloc[-1] / sub[c].iloc[0] - 1) * 10000)) for c in gn.columns])
        rec["_axis"] = {
            "dates": [f"{pd.Timestamp(gn.index[i]):%Y-%m-%d}" for i in ix],
            "bench": [int(round(float(b.iloc[i]) * 1000)) for i in ix],
            "years": [str(y) for y in yrs],
        }
    return rec


def main():
    codes = sorted(d.name for d in (FD / DOM[0][0] / "factors").iterdir()
                   if d.is_dir() and d.name.startswith(PREFIX) and (d / "score.parquet").exists())
    ndone = sum(1 for c in codes if (FD / DOM[0][0] / "factors" / c / "summary.parquet").exists())
    print(f"网格因子 {len(codes)} 个, 其中全市场已回测 {ndone} 个")

    rows, ser, axis = [], {}, {}
    for k, code in enumerate(codes, 1):
        dirn, sess, vol, dist, st = parse(code)
        rec = {"code": code, "dirn": dirn, "sess": sess, "vol": vol, "dist": dist, "stat": st,
               "name": " · ".join(x for x in [DIRN.get(dirn, dirn), SESS.get(sess, sess),
                                   VOL.get(vol, vol), DIST.get(dist, dist),
                                   STAT.get(st, st)] if x), "d": {}}
        for rid, dn in DOM:
            try:
                r = read(FD / rid / "factors" / code, series=True, dom_label=dn)
            except Exception as e:
                print(f"  ! {code}/{dn} 读取失败: {type(e).__name__}: {e}"); continue
            ax = r.pop("_axis", None)
            if ax and dn not in axis:
                axis[dn] = ax
            if not r.get("sparse"):
                ser.setdefault(code, {})[dn] = {kk: r.pop(kk) for kk in
                                                ("nav", "cum_ic", "year_groups", "labels")}
            else:
                for kk in ("nav", "cum_ic", "year_groups", "labels"):
                    r.pop(kk, None)
            rec["d"][dn] = r
        if rec["d"]:
            rows.append(rec)
        if k % 200 == 0:
            print(f"  {k}/{len(codes)}", flush=True)

    def key(r):
        v = [r["d"][d]["ls"] for _, d in DOM
             if d in r["d"] and r["d"][d]["dir"] and r["d"][d]["ls"] is not None]
        return -min(v) if len(v) == len(DOM) and v else 9
    rows.sort(key=key)
    n_nobt = sum(1 for r in rows if all(v.get("nobt") for v in r["d"].values()))
    n_sparse = sum(1 for r in rows if all(v.get("sparse") for v in r["d"].values()))
    print(f"  样本过稀 {n_sparse} 个 (含无法回测 {n_nobt} 个), 不参与作图")
    print(f"  有曲线的因子 {len(ser)} 个")

    out = {"domains": [d for _, d in DOM], "rows": rows, "series": ser, "axis": axis,
           "dict": {"dirn": DIRN, "sess": SESS, "vol": VOL, "dist": DIST, "stat": STAT},
           "dim_labels": list(_G["dim_labels"]),
           "mono_min": MONO_MIN, "min_cov": MIN_COV, "n_sparse": n_sparse, "n_nobt": n_nobt,
           "period": _G["period"], "n_total": len(rows),
           "note": os.environ.get("VG_NOTE", "")}
    p = OUT / (os.environ.get("VG_OUT") or "vg_cross.json")
    p.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"导出 {p} {p.stat().st_size/1e6:.1f} MB; 因子 {len(rows)}, 带曲线 {len(ser)}")


if __name__ == "__main__":
    main()
