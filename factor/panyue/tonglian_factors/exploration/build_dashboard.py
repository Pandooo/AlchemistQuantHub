"""通联因子多域看板 (SPEC §12 / §13): 全部因子 × 8 个评价域 × 正反两个方向的月度分组回测, 汇总成 HTML 看板数据。

    D=factor/panyue/tonglian_factors/exploration/build_dashboard.py
    TLF_ROUND=r6 .venv/bin/python3 $D run --shard 0/4      # 各开一个进程并行; 已有产物跳过, 可续跑
    TLF_SKIP=<代码清单文件> 可让这些因子暂不跑 (分数还在重算时用)
    TLF_ROUND=r6 .venv/bin/python3 $D export               # 产物 → rounds/<轮>/dashboard/data/*.json (默认 r6; r5 为 34 因子版)

run: 逐 (域, 方向, 因子) 调平台 run_score_backtest (lightbacktest, 其余参数同 r4 = SPEC §7.2), 产物落
     rounds/r5/results/<域>/<方向>/<因子>/。行情 matrix 经带缓存的取数函数只读一次 (同进程复用)。
     指数域成分 = 聚源成分表 (生效日准确), 成分表截止日之后沿用最后一天 (指数半年调一次, 6 月调整已含在内)。
export: 读产物 → 周频采样净值 + 月末 IC + 指标; 不重算回测数值, 只做采样与汇总统计。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
PROJ = HERE.parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))
ROUNDS = PROJ / "rounds"
ROUND = os.environ.get("TLF_ROUND", "r6")
RES = ROUNDS / ROUND / "results"
DASH = ROUNDS / ROUND / "dashboard"

# (键, 中文名, 成分 matrix, 基准指数, 分组数)
DOMAINS = [
    ("all", "全市场", None, "000985.XSHG", 10),
    ("000300", "沪深300", "gild_cn_eq_stock_universe_1d_hs300_member", "000300.XSHG", 10),
    ("000905", "中证500", "gild_cn_eq_stock_universe_1d_csi500_member", "000905.XSHG", 10),
    ("000852", "中证1000", "gild_cn_eq_stock_universe_1d_csi1000_member", "000852.XSHG", 10),
    ("932000", "中证2000", "gild_cn_eq_stock_universe_1d_csi2000_member", "932000.INDX", 10),
    ("000016", "上证50", "gild_cn_eq_stock_universe_1d_sse50_member", "000016.XSHG", 5),
    ("399006", "创业板指", "gild_cn_eq_stock_universe_1d_index_399006_member", "399006.XSHE", 5),
    ("000688", "科创50", "gild_cn_eq_stock_universe_1d_index_000688_member", "000688.XSHG", 5),
]
DIRS = ("high", "low")
OUT_ITEMS = ["summary", "summary_by_year", "group_nav", "long_nav", "long_short_returns", "ic_series", "group_summary"]
INDEX_CLOSE = "ricequant_cn_eq_index_quote_1d_close"


def factors() -> list[dict]:
    """factor.py 里的因子 + 分数所在轮次 + SPEC 方向 + 对通联真值的一致度 (r6 起取 _factor_specs.csv)。"""
    from quant_core.factor.factor_class_registry import load_factor_classes
    specs = {}
    sp = HERE / "_factor_specs.csv"
    if ROUND != "r5" and sp.exists():
        specs = pd.read_csv(sp).set_index("code").to_dict("index")
    out = []
    for c in load_factor_classes(HERE / "factor.py"):
        code = c.factor_code
        tail = code.startswith("L2_TAIL")
        if ROUND == "r5":
            score_round = "r4" if tail else "r2"
        else:
            score_round = ROUND if (ROUNDS / ROUND / "factors" / code / "score.parquet").exists() else "r4"
        score = ROUNDS / score_round / "factors" / code / "score.parquet"
        if not score.exists():
            continue
        direction = None
        if code in specs:
            direction = specs[code]["direction"]
        else:
            for rnd in ("r4", "r3", "r2"):
                p = ROUNDS / rnd / "factors" / code / "params.json"
                if p.exists():
                    direction = json.loads(p.read_text(encoding="utf-8"))["direction"]
                    break
        sp_ = specs.get(code, {})
        if tail:
            family = "尾盘小单"
        elif code.startswith("DER_AUC_") or code.startswith("AUC_"):
            family = "集合竞价"
        elif code.startswith("DER_"):
            family = "DER 逐笔" if "tlder" in str(sp_.get("matrix", "")) else "DER 分钟线"
        else:
            family = "H2L"
        out.append({"code": code, "name": c.factor_name, "family": family, "category": getattr(c, "category", ""),
                    "score": str(score), "spec_dir": direction or "high",
                    "truth": None if not sp_ else {"abs": sp_.get("abs_corr"), "status": sp_.get("status")}})
    return out


# ───────────────────────────── run ─────────────────────────────

_CACHE: dict[str, pd.DataFrame] = {}


def _loader(name: str) -> pd.DataFrame:
    if name not in _CACHE:
        from quant_core.matrix import MatrixAdapter
        _CACHE[name] = MatrixAdapter().get_matrix(name, start="2019-11-01", end="2026-12-31", warn_stale=False)
    return _CACHE[name]


def _flat(m: pd.DataFrame) -> pd.DataFrame:
    if isinstance(m.index, pd.MultiIndex):
        m = m.groupby(level=-1).last()
    m.index = pd.to_datetime(m.index)
    return m.sort_index()


_MEMBERS: dict[str, pd.DataFrame] = {}


def _members(matrix: str) -> pd.DataFrame:
    if matrix not in _MEMBERS:
        cal = _flat(_loader("ricequant_cn_eq_stock_quote_1d_close").copy()).index
        m = _flat(_loader(matrix).copy())
        _MEMBERS[matrix] = m.reindex(cal, method="ffill").fillna(0).ne(0)
    return _MEMBERS[matrix]


def _base_params() -> dict:
    p = json.loads((ROUNDS / "r4" / "factors" / "L2_TAIL_HCVOLES2" / "params.json").read_text(encoding="utf-8"))
    p.update(output_items=OUT_ITEMS, barra_fields=None, write_processed_score=False, long_methods=["group_top"],
             start="2020-01-02", end="2026-10-30")
    return p


def run(shard: str) -> None:
    from quant_core.factor.backtest import run_score_backtest
    i, n = (int(x) for x in shard.split("/"))
    facs = factors()
    skip = os.environ.get("TLF_SKIP")   # 可选: 每行一个因子代码的文件, 这些因子暂不跑 (如分数还在重算)
    if skip:
        drop = {ln.strip() for ln in Path(skip).read_text(encoding="utf-8").splitlines() if ln.strip()}
        facs = [f for f in facs if f["code"] not in drop]
    tasks = [(d, dr, f) for f in facs for d in DOMAINS for dr in DIRS]
    # 同一分数族 (尾盘 / H2L 列集合相同) 连着跑, 行情面板缓存命中
    tasks.sort(key=lambda t: (t[2]["family"], t[0][0], t[1], t[2]["code"]))
    tasks = tasks[i::n]
    base = _base_params()
    idx_close = _flat(_loader(INDEX_CLOSE).copy())
    log = RES / f"_run_{i}of{n}.jsonl"
    RES.mkdir(parents=True, exist_ok=True)
    done = 0
    for (dk, dname, mx, bench, ng), dr, f in tasks:
        out = RES / dk / dr / f["code"]
        if (out / "summary.parquet").exists():
            continue
        t0 = time.time()
        p = dict(base)
        p.update(direction=dr, n_groups=ng, benchmark=bench, universe="all_market" if mx is None else bench)
        try:
            run_score_backtest(f["score"], out, p, target_universe=None if mx is None else _members(mx),
                               benchmark_close=idx_close[bench], data_loader=_loader, write_charts=False)
            st = "ok"
        except Exception as e:  # noqa: BLE001 - 单个失败记下来继续
            st = f"fail: {type(e).__name__}: {str(e)[:300]}"
            traceback.print_exc()
        done += 1
        rec = {"domain": dk, "dir": dr, "code": f["code"], "status": st, "sec": round(time.time() - t0, 1), "ts": time.strftime("%T")}
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(json.dumps(rec, ensure_ascii=False), flush=True)
    print(f"shard {shard} done, ran {done}")


# ───────────────────────────── export ─────────────────────────────

def _month_ends(idx: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.Series(idx, index=idx).groupby(idx.to_period("M")).max().values)


def _week_ends(idx: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.Series(idx, index=idx).groupby(idx.to_period("W-FRI")).max().values)


def _tstat(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.mean() / x.std() * np.sqrt(len(x))) if len(x) > 2 and x.std() > 0 else float("nan")


def _mdd(nav: pd.Series) -> float:
    return float((nav / nav.cummax() - 1).min())


def _r(v, k=4):
    return None if v is None or not np.isfinite(v) else round(float(v), k)


def _load_run(d: Path) -> dict | None:
    if not (d / "summary.parquet").exists():
        return None
    gn = pd.read_parquet(d / "group_nav.parquet")
    gn.index = pd.to_datetime(gn.index)
    ln = pd.read_parquet(d / "long_nav.parquet")
    ln.index = pd.to_datetime(ln.index)
    ls = pd.read_parquet(d / "long_short_returns.parquet")["group_top_long_short_return"]
    ls.index = pd.to_datetime(ls.index)
    ic = pd.read_parquet(d / "ic_series.parquet").iloc[:, 0]
    ic.index = pd.to_datetime(ic.index)
    gs = pd.read_parquet(d / "group_summary.parquet")
    sm = pd.read_parquet(d / "summary.parquet").iloc[0]
    return {"gn": gn, "ln": ln, "ls": ls, "ic": ic, "gs": gs, "sm": sm}


def _eff_start(gn: pd.DataFrame) -> pd.Timestamp:
    """净值第一次变动的前一天 (尾盘三因子在纯沪市域 2021-07 前无持仓, 平的那段不计入统计)。"""
    moved = gn.pct_change().abs().sum(axis=1)
    nz = moved[moved > 0].index
    return gn.index[max(gn.index.get_loc(nz[0]) - 1, 0)] if len(nz) else gn.index[0]


def _metrics(r: dict, months: pd.DatetimeIndex) -> dict:
    t0 = _eff_start(r["gn"])
    ic = r["ic"].reindex(months).dropna()
    ls = r["ls"].fillna(0)
    ls = ls[ls.index > t0]
    ls_nav = (1 + ls).cumprod()
    yrs = len(ls) / 252
    ls_ann = ls_nav.iloc[-1] ** (1 / yrs) - 1 if yrs > 0 else np.nan
    ls_year = (1 + ls).groupby(ls.index.year).prod() - 1
    ls_year = ls_year[ls.groupby(ls.index.year).size() >= 60]          # 不足一个季度的年份不计稳定性
    top = r["gn"].iloc[:, -1].loc[t0:]
    bench = r["ln"]["benchmark_nav"].reindex(top.index).ffill()
    top, bench = top / top.iloc[0], bench / bench.iloc[0]
    rel = top / bench
    n = max(len(top) - 1, 1)
    ga = r["gs"]["annualized_return"].to_numpy(dtype=float)
    mono = pd.Series(ga).corr(pd.Series(np.arange(len(ga))), method="spearman") if len(ga) > 2 else np.nan
    return {
        "ic": _r(ic.mean()), "ic_t": _r(_tstat(ic), 2), "ic_win": _r((ic > 0).mean(), 3), "n_months": int(len(ic)),
        "long_ann": _r(top.iloc[-1] ** (252 / n) - 1), "long_rel_ann": _r(rel.iloc[-1] ** (252 / n) - 1),
        "long_rel_mdd": _r(_mdd(rel)), "start": t0.strftime("%Y-%m-%d"),
        "ls_ann": _r(ls_ann), "ls_sharpe": _r(ls.mean() / ls.std() * np.sqrt(252) if ls.std() > 0 else np.nan, 2),
        "ls_mdd": _r(_mdd(ls_nav)), "ls_year_win": _r((ls_year > 0).mean(), 3), "ls_years": int(len(ls_year)),
        "mono": _r(mono, 3), "group_ann": [_r(x) for x in ga],
        "pf_long_ann": _r(r["sm"].get("long_annualized_return")), "pf_long_rel_ann": _r(r["sm"].get("long_relative_annualized_return")),
    }


def _series(r: dict, weeks: pd.DatetimeIndex) -> dict:
    gn = r["gn"]
    t0 = _eff_start(gn)
    w = weeks[(weeks >= t0) & (weeks <= gn.index[-1])]
    g = gn.loc[t0:]
    g = (g / g.iloc[0]).reindex(w, method="ffill")
    ls = r["ls"].fillna(0)
    ls = ls[ls.index > t0]
    ls_nav = (1 + ls).cumprod().reindex(w, method="ffill").fillna(1.0)
    bench = r["ln"]["benchmark_nav"].loc[t0:]
    bench = (bench / bench.iloc[0]).reindex(w, method="ffill")
    ls_year = (1 + ls).groupby(ls.index.year).prod() - 1
    to_int = lambda s: [None if not np.isfinite(v) else int(round(v * 10000)) for v in s.to_numpy(dtype=float)]  # noqa: E731
    return {"start": int(weeks.get_loc(w[0])), "g": [to_int(g[c]) for c in g.columns], "ls": to_int(ls_nav),
            "bench": to_int(bench), "ls_year": {str(k): _r(v) for k, v in ls_year.items()}}


def export() -> None:
    facs = factors()
    neutral = {}
    npath = RES / "neutral_ic.csv"
    if npath.exists():
        for _, row in pd.read_csv(npath).iterrows():
            neutral[row["因子"]] = {"ic": _r(row["中性IC"]), "t": _r(row["中性t"], 2), "raw_t": _r(row["原始t"], 2),
                                   "keep": _r(row["保留比例"], 3)}
    (DASH / "data").mkdir(parents=True, exist_ok=True)
    index = {"generated": time.strftime("%Y-%m-%d %H:%M"), "domains": [], "factors": [], "metrics": {}}
    for f in facs:
        index["factors"].append({k: f[k] for k in ("code", "name", "family", "category", "spec_dir", "truth")} | {"neutral": neutral.get(f["code"])})
    for dk, dname, mx, bench, ng in DOMAINS:
        any_run = next((d for d in (RES / dk).glob("*/*") if (d / "group_nav.parquet").exists()), None) if (RES / dk).exists() else None
        if any_run is None:
            continue
        cal = pd.to_datetime(pd.read_parquet(any_run / "group_nav.parquet").index)
        months, weeks = _month_ends(cal), _week_ends(cal)
        dom = {"key": dk, "name": dname, "bench": bench, "n_groups": ng,
               "months": [d.strftime("%Y-%m") for d in months], "weeks": [d.strftime("%Y-%m-%d") for d in weeks], "factors": {}}
        index["metrics"][dk] = {}
        for f in facs:
            item, mets = {}, {}
            for dr in DIRS:
                r = _load_run(RES / dk / dr / f["code"])
                if r is None:
                    continue
                mets[dr] = _metrics(r, months)
                item[dr] = _series(r, weeks)
                if dr == "high":
                    ic = r["ic"].reindex(months)
                    item["ic"] = [_r(v) for v in ic.to_numpy(dtype=float)]
            if item:
                dom["factors"][f["code"]] = item
                index["metrics"][dk][f["code"]] = mets
        index["domains"].append({k: dom[k] for k in ("key", "name", "bench", "n_groups")} | {"n_factors": len(dom["factors"])})
        (DASH / "data" / f"{dk}.json").write_text(json.dumps(dom, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(dk, len(dom["factors"]), "factors", round((DASH / "data" / f"{dk}.json").stat().st_size / 1e6, 2), "MB")
    (DASH / "data" / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(DASH / "data" / "index.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("run")
    pr.add_argument("--shard", default="0/1")
    sub.add_parser("export")
    a = ap.parse_args()
    run(a.shard) if a.cmd == "run" else export()
