"""大单贴市异动选股 → 沪深300 增强 结果页 (SPEC 实验 E26) → logs/runs/hs300_enh_review{_data.json,.html} (模板 hs300_enh_review.html)

输入: rounds r73 (周频: 6 因子, week_end / 5) 与 r74 (双周: W10 分数隔周取两个相位 PA / PB, week_end / 10), 沪深300 域 10 组 (每组 30 只), 2021-09-01 起, 单边千 1.5。
每个「因子 × 频率」: 10 组相对沪深300 年化与单调性 / 事件最多 30 只 (第 10 组) 与最少 30 只 (第 1 组) 相对沪深300 的净值、回撤、逐年超额 / 累计 IC /
  稀疏度 (每期成分股里事件数为 0 的占比, 读 CNT 分数) / 风格诊断 (沪深300 域内与波动率·换手率·流通市值·近 20 日涨幅的秩相关, 剔除后的残差 IC, 前 30 只的风格百分位)。
用法 (项目根): .venv/bin/python3 factor/panyue/l2_cancel_rhythm/exploration/selection/hs300_enh_review.py
"""
from __future__ import annotations

import json
import pathlib
import sys
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[5]
RD = ROOT / "factor/panyue/l2_cancel_rhythm/rounds"
OUT = ROOT / "logs/runs"
sys.path.insert(0, str(ROOT))
from quant_core.matrix.matrix_query import MatrixAdapter                                  # noqa: E402

START = "2021-09-01"
NORM = {"CNT": "原始笔数", "TURN": "÷ 成交额", "SHARE": "÷ 开盘大单快撤"}
RUNS = [("W5", "r73", "", "周频 · 近 5 日"), ("W10", "r73", "", "周频 · 近 10 日"),
        ("W10", "r74", "_PA", "双周 · 相位 A"), ("W10", "r74", "_PB", "双周 · 相位 B")]
ANN = 244


def ann(nav: pd.Series) -> float:
    nav = nav.dropna()
    return float(nav.iloc[-1] / nav.iloc[0]) ** (ANN / max(len(nav) - 1, 1)) - 1 if len(nav) > 1 else np.nan


def mdd(nav: pd.Series) -> float:
    return float((nav / nav.cummax() - 1).min())


def one(code: str, rnd: str) -> dict | None:
    d = RD / rnd / "factors" / code
    if not (d / "group_nav.parquet").exists():
        return None
    g = pd.read_parquet(d / "group_nav.parquet"); g.index = pd.to_datetime(g.index); g = g.loc[START:]
    ln = pd.read_parquet(d / "long_nav.parquet"); ln.index = pd.to_datetime(ln.index); b = ln["benchmark_nav"].loc[START:]
    g, b = g / g.iloc[0], b / b.iloc[0]
    rel = g.div(b, axis=0)
    ga = [ann(rel[c]) for c in rel.columns]
    x = np.arange(len(ga))
    mono = float(pd.Series(ga).corr(pd.Series(x), method="spearman"))
    ic = pd.read_parquet(d / "ic_series.parquet").iloc[:, 0]; ic.index = pd.to_datetime(ic.index); ic = ic.loc[START:]
    top, bot = rel.iloc[:, -1], rel.iloc[:, 0]
    yrs = sorted(set(rel.index.year))
    yr = {}
    for y in yrs:
        s = rel.index.year == y
        prev = rel.index[rel.index.year < y]

        def yret(v):                                                                          # 当年收益: 上年末 → 当年末 (首年从起点算)
            base = v.loc[prev[-1]] if len(prev) else v[s].iloc[0]
            return float(v[s].iloc[-1] / base - 1)
        yr[str(y)] = dict(top=yret(top), bot=yret(bot), bench=yret(b))
    wk = rel.index[rel.index.to_series().dt.isocalendar().week.diff().fillna(1) != 0]          # 每周第一个交易日取点, 压缩时序
    wk = wk.union([rel.index[-1]])
    return dict(ga=[round(v * 100, 2) for v in ga], mono=round(mono, 3), ic=round(float(ic.mean()), 4), icw=round(float((ic > 0).mean()), 3),
                top_ann=round(ga[-1] * 100, 2), bot_ann=round(ga[0] * 100, 2), top_mdd=round(mdd(top) * 100, 2), bot_mdd=round(mdd(bot) * 100, 2),
                top_abs=round(ann(g.iloc[:, -1]) * 100, 2), bot_abs=round(ann(g.iloc[:, 0]) * 100, 2), bench_ann=round(ann(b) * 100, 2), yr=yr,
                dates=[t.strftime("%Y-%m-%d") for t in wk], top=[round(float(v), 4) for v in top.loc[wk]], bot=[round(float(v), 4) for v in bot.loc[wk]],
                gabs_top=[round(float(v), 4) for v in g.iloc[:, -1].loc[wk]], gabs_bot=[round(float(v), 4) for v in g.iloc[:, 0].loc[wk]],
                bench=[round(float(v), 4) for v in b.loc[wk]], cic=[round(float(v), 3) for v in ic.fillna(0).cumsum().reindex(wk, method="ffill").fillna(0)])


def sparsity() -> dict:
    """每期 (周末) 沪深300 成分股的事件稀疏度, 近 5 日 / 近 10 日 (读 CNT 分数)。

    回测分组按 rank(method="first") 切 (quant_core.factor.backtest._group_labels), 并列值按列顺序 (= 股票代码) 破同分:
    事件数为 0 的成分股会按代码顺序填满中下部各组, 那几组实为按板块切, 不可解读。
    tie_seats = 前 30 个席位里由代码顺序决出的个数 (原始笔数: 边界值并列; 两个比值版: 只有 0 并列, = max(0, 30 − 非零数))。
    """
    mem = MatrixAdapter().load_panel("ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member", start=START, end="2026-03-31")
    mem.index = pd.to_datetime(mem.index); mem = mem.fillna(0) > 0
    out = {}
    for w in ("W5", "W10"):
        s = pd.read_parquet(RD / "r73/factors" / f"L2C8_VXNM_CNT_{w}" / "score.parquet"); s.index = pd.to_datetime(s.index)
        s = s.loc[START:]; s = s[s.notna().any(axis=1)]
        z = []
        for t in s.index:
            if t not in mem.index:
                continue
            m = mem.columns[mem.loc[t].values]
            v = s.loc[t].reindex(m).dropna()
            if len(v) < 30:
                continue
            cut = float(v.sort_values(ascending=False).iloc[29])
            above, tied = int((v > cut).sum()), int((v == cut).sum())
            tie_cnt = 30 - above if tied > 30 - above else 0
            npos = int((v > 0).sum())
            z.append((t.strftime("%Y-%m-%d"), round(float((v == 0).mean()), 3), npos, round(cut, 1), tie_cnt, max(0, 30 - npos)))
        out[w] = dict(series=z, zero_mean=round(float(np.mean([r[1] for r in z])), 3), npos_med=float(np.median([r[2] for r in z])),
                      top30_cut=round(float(np.median([r[3] for r in z])), 1), tie_cnt_mean=round(float(np.mean([r[4] for r in z])), 1),
                      tie_ratio_mean=round(float(np.mean([r[5] for r in z])), 1), short_weeks=round(float(np.mean([r[2] < 30 for r in z])), 3))
    return out


STYLE = {"vol": "近 20 日波动率", "to": "近 20 日换手率", "mv": "流通市值", "mom": "近 20 日涨幅"}


def style() -> dict:
    """沪深300 域内 (周频 r73 六个因子): 分数与四个风格的截面秩相关; 剔除四个风格后的残差 IC;
    事件最多 30 只 (按引擎同口径 rank(method="first") 取前 30) 在四个风格上的平均百分位 (0.5 = 成分股中位)。"""
    ma = MatrixAdapter()
    ld = lambda n: (lambda p: p.set_axis(pd.to_datetime(p.index)))(ma.load_panel(n, start="2021-06-01", end="2026-04-30"))   # noqa: E731
    ca, to, mv = ld("ricequant_cn_eq_stock_quote_1d_close_adj"), ld("ricequant_cn_eq_stock_turnover_1d_today"), ld("gild_cn_eq_stock_valuation_1d_negotiablemv")
    mem = ld("ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member").fillna(0) > 0
    feat = {"vol": ca.pct_change().rolling(20, min_periods=15).std(), "to": to.rolling(20, min_periods=15).mean(), "mv": mv, "mom": ca / ca.shift(20) - 1}
    days = ca.index
    out = {}
    for norm in NORM:
        for w in ("W5", "W10"):
            code = f"L2C8_VXNM_{norm}_{w}"
            s = pd.read_parquet(RD / "r73/factors" / code / "score.parquet"); s.index = pd.to_datetime(s.index)
            s = s.loc[START:]; s = s[s.notna().any(axis=1)]
            sd = [t for t in s.index if t in days and t in mem.index]
            acc = {k: [] for k in ("ic", "ic_res", *(f"c_{f}" for f in STYLE), *(f"p_{f}" for f in STYLE))}
            for t0, t1 in zip(sd[:-1], sd[1:]):
                k0, k1 = days.get_loc(t0), days.get_loc(t1)
                if k1 + 1 >= len(days):
                    break
                m = mem.columns[mem.loc[t0].values]
                X = pd.DataFrame({"f": s.loc[t0].reindex(m), "r": (ca.iloc[k1 + 1] / ca.iloc[k0 + 1] - 1).reindex(m),
                                  **{f: feat[f].loc[t0].reindex(m) for f in STYLE}}).dropna()
                if len(X) < 200:
                    continue
                R = X.rank(pct=True)
                acc["ic"].append(R.f.corr(R.r))
                A = np.column_stack([np.ones(len(R)), *(R[f] for f in STYLE)])
                acc["ic_res"].append((R.f - A @ np.linalg.lstsq(A, R.f, rcond=None)[0]).corr(R.r))
                top = X.f.rank(method="first").nlargest(30).index
                for f in STYLE:
                    acc[f"c_{f}"].append(R.f.corr(R[f])); acc[f"p_{f}"].append(float(R.loc[top, f].mean()))
            ir = lambda x: round(float(np.mean(x) / np.std(x) * np.sqrt(52 if w == "W5" else 26)), 2)   # noqa: E731
            out[code] = dict(n=len(acc["ic"]), ic=round(float(np.mean(acc["ic"])), 4), ir=ir(acc["ic"]),
                             ic_res=round(float(np.mean(acc["ic_res"])), 4), ir_res=ir(acc["ic_res"]),
                             corr={f: round(float(np.mean(acc[f"c_{f}"])), 3) for f in STYLE},
                             top_pct={f: round(float(np.mean(acc[f"p_{f}"])), 3) for f in STYLE})
            print(code, out[code], flush=True)
    return out


def main() -> int:
    rows = {}
    for norm in NORM:
        for w, rnd, ph, lab in RUNS:
            code = f"L2C8_VXNM_{norm}_{w}{ph}"
            r = one(code, rnd)
            if r is None:
                print("缺回测:", rnd, code); continue
            rows[f"{norm}|{lab}"] = dict(norm=norm, norm_name=NORM[norm], run=lab, code=code, round=rnd, **r)
    sp = sparsity()
    sty = style()
    blob = dict(rows=rows, norms=NORM, runs=[r[3] for r in RUNS], sparsity=sp, style=sty, style_names=STYLE, start=START)
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    data = json.dumps(clean(blob), ensure_ascii=False, separators=(",", ":"), default=float, allow_nan=False)
    (OUT / "hs300_enh_review_data.json").write_text(data)
    tpl = (pathlib.Path(__file__).parent / "hs300_enh_review.html").read_text()
    assert "</script>" not in data and "DATA_BLOB" in tpl
    (OUT / "hs300_enh_review.html").write_text(tpl.replace("DATA_BLOB", data))
    print(f"写出 {OUT / 'hs300_enh_review.html'} · {len(rows)} 个组合 · 稀疏度 {sp['W5']['zero_mean']} / {sp['W10']['zero_mean']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
