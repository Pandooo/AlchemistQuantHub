"""PRISM-VQ 三周期子因子合成探索 (SPEC.4.35 / 4.38): 动态加权 (combo_wt) 与学习式合成 · 20 日目标 (combo_gbm), 基准三集等权。

素材: 日线候选一 / 30 分钟线 / 周线三版 × 种子 0–4 共 15 个子因子 (逐年样本外, 读法同 build_pack_tf15.load_seed), 截到 2026-12-01。
标签: 延伸训练包 r8x 导出的未来 20 日收益 (C_{t+20}/C_{t+1} − 1, 逐日沪深300 成分) → rounds/r5/inputs/combo_labels_r8x.parquet。

在 AQH 根目录运行 (PYTHONPATH=.):
  python factor/panyue/prism_vq_research/exploration/combo.py labels        # 导出延伸标签 (与 labels_hs300 重叠段逐位核对)
  python .../combo.py panel                                                 # 15 个子因子 + 三版集成 + 三集等权 → rounds/r5/inputs/combo_panel.parquet
  python .../combo.py wt                                                    # 动态加权 22 个变体 → rounds/r5/scores/combo_wt_*.parquet + 权重表
  python .../combo.py gbm --cfg <名> [--leaves 15 --min-data 2000 --objective reg --seeds 0 1 2 3 4]
  python .../combo.py ridge                                                 # 线性对照
  python .../combo.py select                                                # 调参汇总 (只看验证期)
  python .../combo.py eval <打分名>...                                      # 标准月度回测 + 全相位 + 逐日 + 逐年, 对三集等权
  python .../combo.py plot                                                  # 总览图 → rounds/r5/report/combo_overview.png
  python .../combo.py lst [--threads 4]                                     # 长短树最小对照 (SPEC.4.39): 每月重训 + 配比合成 → rounds/r5/scores/combo_lst_*.parquet
  python .../combo.py tr <打分名>...                                        # 前 30 只对沪深300 全收益 (主会话 SPEC.4.36 口径)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_r5 as E  # noqa: E402
from build_pack_tf15 import SEEDS, SOURCES, load_seed  # noqa: E402

ROUNDS = E.ROUNDS
SC, REP, INP = E.OUT / "scores", E.OUT / "report", E.OUT / "inputs"
LABF, PANEL = INP / "combo_labels_r8x.parquet", INP / "combo_panel.parquet"
WORK = E.OUT / "combo"
START, END, H = "2020-01-01", "2026-12-01", 20
WINDOWS = {"2020起": "2020-01-01", "2021起": "2021-01-01", "2024起": "2024-01-01"}
VERS = ("D", "M", "W")
BASE = "combo_ew"          # 三集等权 (同 r9_ew3_to2026 的秩), 在本脚本同一口径下重算
SUB = [f"{k}_s{s}" for k in VERS for s in SEEDS]
FEATS = SUB + list(VERS) + ["disp_sd", "disp_rng"]


def _log(msg: str) -> None:
    print(f"[combo {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def _t(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.mean() / x.std(ddof=1) * np.sqrt(len(x))) if len(x) > 2 else np.nan


def use_ext_labels() -> pd.DataFrame:
    """让 eval_r5 的逐日 / 全相位统计改用延伸标签 (到 2026-11-03 的信号日)。"""
    lab = pd.read_parquet(LABF)
    E._LABEL = lab.rename(columns={"ret_5d": "ret"})
    return lab


# ───────────────────────── 数据 ─────────────────────────
def cmd_labels(a) -> int:
    P = ROUNDS / "r8x" / "cache" / "pack"
    meta = json.loads((P / "meta.json").read_text(encoding="utf-8"))
    dates, syms = pd.to_datetime(meta["dates"]), np.array(meta["symbols"])
    lab, mem = np.load(P / "labels.npy", mmap_mode="r"), np.load(P / "member.npy")
    d0 = int(dates.searchsorted(pd.Timestamp("2016-01-01")))
    di, si = np.nonzero(mem[d0:])
    di = di + d0
    out = pd.DataFrame({"date": dates[di], "symbol": syms[si]})
    for h in (4, 9, 19):
        out[f"ret_{h + 1}d"] = np.asarray(lab[:, :, h])[di, si]
    old = pd.read_parquet(INP / "labels_hs300.parquet")
    m = old.merge(out, on=["date", "symbol"], how="left", suffixes=("_o", ""))
    for c in ("ret_5d", "ret_10d", "ret_20d"):
        ok = m[c + "_o"].notna()
        assert np.array_equal(m.loc[ok, c + "_o"].to_numpy(), m.loc[ok, c].to_numpy()), f"{c} 与 labels_hs300 不一致"
    out.to_parquet(LABF, index=False)
    _log(f"标签 {len(out)} 行 ({out['date'].min().date()} ~ {out['date'].max().date()}), 20 日收益可算到 "
         f"{out.dropna(subset=['ret_20d'])['date'].max().date()}; 与 labels_hs300 重叠 {len(old)} 行逐位一致 → {LABF.name}")
    return 0


def _rank(df: pd.DataFrame, col: str) -> pd.Series:
    return df.groupby("date")[col].rank(pct=True)


def cmd_panel(a) -> int:
    parts = []
    for k, (full, _) in SOURCES.items():
        for s in SEEDS:
            d = load_seed(full, s)
            d = d[d["date"] <= pd.Timestamp(END)].copy()
            d["pred"] = _rank(d, "pred")
            parts.append(d.set_index(["date", "symbol"])["pred"].rename(f"{k}_s{s}"))
    n = [len(p) for p in parts]
    x = pd.concat(parts, axis=1, join="inner").reset_index().sort_values(["date", "symbol"], ignore_index=True)
    assert len(x) == max(n) == min(n), f"15 个子因子的 (日期, 股票) 不一致: {min(n)} ~ {max(n)} 行, 交集 {len(x)}"
    for k in VERS:
        x[k] = x[[f"{k}_s{s}" for s in SEEDS]].mean(axis=1)
        x[k] = _rank(x, k)
    x["EW"] = x[list(VERS)].mean(axis=1)
    x["EW"] = _rank(x, "EW")
    x["disp_sd"] = x[list(VERS)].std(axis=1)
    x["disp_rng"] = x[list(VERS)].max(axis=1) - x[list(VERS)].min(axis=1)
    x.to_parquet(PANEL, index=False)
    # 三集等权与主会话 r9_ew3_to2026 (SPEC.8.39) 的一致性
    ref = pd.read_parquet(SC / "r9_ew3_to2026.parquet").merge(x[["date", "symbol", "EW"]], on=["date", "symbol"])
    rc = ref.groupby("date")[["pred", "EW"]].corr(method="spearman").xs("pred", level=1)["EW"]
    _log(f"面板 {len(x)} 行, {x['date'].min().date()} ~ {x['date'].max().date()}, 日均 {x.groupby('date').size().mean():.0f} 只; "
         f"三集等权与 r9_ew3_to2026 逐日秩相关最低 {rc.min():.6f} → {PANEL.name}")
    ew = x.loc[x["date"] >= pd.Timestamp(START), ["date", "symbol", "EW"]].rename(columns={"EW": "pred"})
    ew.to_parquet(SC / f"{BASE}.parquet", index=False)
    return 0


def panel() -> pd.DataFrame:
    return pd.read_parquet(PANEL)


# ───────────────────────── 动态加权 ─────────────────────────
def daily_perf(x: pd.DataFrame, lab: pd.DataFrame) -> pd.DataFrame:
    """逐信号日: 三版对 20 日收益的秩 IC 与前 10% 的 20 日超额 (相对当日成分等权)。"""
    y = x[["date", "symbol", *VERS]].merge(lab[["date", "symbol", "ret_20d"]], on=["date", "symbol"]).dropna(subset=["ret_20d"])
    g = y.groupby("date")
    y["lab"] = g["ret_20d"].rank(pct=True)
    y["ex20"] = y["ret_20d"] - g["ret_20d"].transform("mean")
    out = {}
    for k in VERS:
        y["r"] = g[k].rank(pct=True)
        out[f"ic_{k}"] = y.groupby("date")[["r", "lab"]].corr().xs("r", level=1)["lab"]
        out[f"head_{k}"] = y[y["r"] > 0.9].groupby("date")["ex20"].mean()
    return pd.DataFrame(out)


WT_EST = {"ic": "IC 加权", "head": "头部加权"}
WT_LB = {"20d": 20, "1y": 250, "3y": 750}
WT_FREQ = {"y": "逐年", "m": "逐月", "i20": "不定期 (阈值 0.2)", "i10": "不定期 (阈值 0.1)", "i40": "不定期 (阈值 0.4)"}


def wt_variants() -> list[tuple[str, str, str]]:
    v = [(e, lb, f) for e in WT_EST for lb in WT_LB for f in ("y", "m", "i20")]
    return v + [(e, "1y", f) for e in WT_EST for f in ("i10", "i40")]


def wt_name(e: str, lb: str, f: str) -> str:
    return f"combo_wt_{e}_{lb}_{f}"


def cmd_wt(a) -> int:
    x, lab = panel(), use_ext_labels()
    perf = daily_perf(x, lab)
    dates = pd.DatetimeIndex(np.sort(x["date"].unique()))
    pos = pd.Series(np.arange(len(dates)), index=dates)
    ppos = pos[perf.index].to_numpy()
    s = pd.Series(dates, index=dates)
    month_end = s.groupby(s.dt.to_period("M")).max()
    year_end = s.groupby(s.dt.year).max()
    month_end = month_end[(month_end >= pd.Timestamp("2019-12-01")) & (month_end < pd.Timestamp(END))]
    year_end = year_end[(year_end >= pd.Timestamp("2019-12-01")) & (year_end < pd.Timestamp(END))]
    test = x[x["date"] >= pd.Timestamp(START)]
    wlog = []
    for e, lb, f in wt_variants():
        L = WT_LB[lb]
        upd = (year_end if f == "y" else month_end).to_list()
        thr = {"i20": 0.2, "i10": 0.1, "i40": 0.4}.get(f)
        cur, sched = None, []
        for T in upd:
            ok = ppos + H <= pos[T]                           # 信号日 + 20 日 ≤ T: 20 日收益已兑现
            hist = perf.loc[ok, [f"{e}_{k}" for k in VERS]].dropna().iloc[-L:]
            mu = hist.mean().to_numpy()
            w = np.clip(mu, 0, None)
            w = w / w.sum() if w.sum() > 0 else np.full(3, 1 / 3)
            if cur is None or thr is None or np.abs(w - cur).sum() > thr:
                cur = w
                sched.append((T, cur))
                wlog.append({"变体": wt_name(e, lb, f), "更新日": T.date(), **{f"w_{k}": cur[i] for i, k in enumerate(VERS)},
                             "回看信号日": len(hist), "回看末日": hist.index.max().date()})
        sd = pd.DatetimeIndex([d for d, _ in sched])
        W = np.vstack([w for _, w in sched])
        idx = sd.searchsorted(test["date"].to_numpy(), side="left") - 1    # 严格早于当日的最近一次更新
        assert (idx >= 0).all()
        sc = (test[list(VERS)].to_numpy() * W[idx]).sum(axis=1)
        out = pd.DataFrame({"date": test["date"].to_numpy(), "symbol": test["symbol"].to_numpy(), "pred": sc})
        out["pred"] = _rank(out, "pred")
        out.to_parquet(SC / f"{wt_name(e, lb, f)}.parquet", index=False)
        _log(f"{wt_name(e, lb, f)}: 更新 {len(sched)} 次, 平均权重 日 / 30 分 / 周 = {np.round(W[idx].mean(axis=0), 3)}")
    pd.DataFrame(wlog).to_csv(REP / "combo_wt_weights.csv", index=False, encoding="utf-8")
    perf.to_parquet(WORK / "daily_perf.parquet") if WORK.exists() else None
    return 0


# ───────────────────────── 学习式合成 ─────────────────────────
def gbm_frame() -> pd.DataFrame:
    x, lab = panel(), use_ext_labels()
    x = x.merge(lab[["date", "symbol", "ret_20d"]], on=["date", "symbol"], how="left")
    ok = x["ret_20d"].notna()
    g = x[ok].groupby("date")["ret_20d"]
    x.loc[ok, "lab"] = g.rank(pct=True) - 0.5
    x.loc[ok, "ex20"] = x.loc[ok, "ret_20d"] - g.transform("mean")
    x.loc[ok, "rel"] = np.minimum(((x.loc[ok, "lab"] + 0.5) * 10).astype(int), 9)
    return x.sort_values(["date", "symbol"], ignore_index=True)


def segments(dates: pd.DatetimeIndex, Y: int) -> dict[str, pd.DatetimeIndex]:
    tr = dates[(dates >= pd.Timestamp("2016-01-04")) & (dates <= pd.Timestamp(f"{Y - 2}-12-31"))][:-H]
    va = dates[dates.year == Y - 1][:-H]
    te = dates[(dates.year == Y) & (dates <= pd.Timestamp(END))]
    return {"train": tr, "valid": va, "test": te}


def _group_ic(codes: np.ndarray, r: np.ndarray, y: np.ndarray) -> float:
    n = np.bincount(codes)
    mx, my = np.bincount(codes, r) / n, np.bincount(codes, y) / n
    cov = np.bincount(codes, r * y) / n - mx * my
    vx, vy = np.bincount(codes, r * r) / n - mx ** 2, np.bincount(codes, y * y) / n - my ** 2
    return float(np.nanmean(cov / np.sqrt(vx * vy)))


def _head(df: pd.DataFrame, col: str = "pred") -> float:
    """逐日前 10% 的 20 日超额均值 (年化, %)。"""
    r = df.groupby("date")[col].rank(pct=True)
    return float(df[r > 0.9].groupby("date")["ex20"].mean().mean() * 252 / H * 100)


def _ic(df: pd.DataFrame, col: str = "pred") -> float:
    r = df.groupby("date")[col].rank(pct=True)
    return _group_ic(df["date"].factorize()[0], r.to_numpy(), df["lab"].to_numpy())


def cmd_gbm(a) -> int:
    import lightgbm as lgb
    x = gbm_frame()
    dates = pd.DatetimeIndex(np.sort(x["date"].unique()))
    out_dir = WORK / "gbm" / a.cfg
    out_dir.mkdir(parents=True, exist_ok=True)
    rank = a.objective == "rank"
    base = dict(objective="lambdarank" if rank else "regression", learning_rate=a.lr, num_leaves=a.leaves, min_data_in_leaf=a.min_data,
                lambda_l2=10.0, feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, num_threads=a.threads, verbose=-1, metric="None")
    if rank:
        base.update(lambdarank_truncation_level=30)
    (out_dir / "params.json").write_text(json.dumps({**base, "cfg": a.cfg, "seeds": a.seeds, "years": a.years}, ensure_ascii=False, indent=1), encoding="utf-8")
    for Y in a.years:
        seg = segments(dates, Y)
        tr = x[x["date"].isin(seg["train"])].dropna(subset=["lab"])
        va = x[x["date"].isin(seg["valid"])].dropna(subset=["lab"])
        te = x[x["date"].isin(seg["test"])]
        codes = va["date"].factorize()[0]
        yv = va["lab"].to_numpy()

        def feval(preds, data):
            r = pd.Series(preds).groupby(codes).rank(pct=True).to_numpy()
            return "ic20", _group_ic(codes, r, yv), True

        ytr = tr["rel"].astype(int) if rank else tr["lab"]
        yva = va["rel"].astype(int) if rank else va["lab"]
        kw_tr = {"group": tr.groupby("date").size().to_numpy()} if rank else {}
        kw_va = {"group": va.groupby("date").size().to_numpy()} if rank else {}
        for s in a.seeds:
            f = out_dir / f"Y{Y}_s{s}.parquet"
            if f.exists():
                continue
            t0 = time.time()
            dtr = lgb.Dataset(tr[FEATS], ytr, **kw_tr, free_raw_data=False)
            dva = lgb.Dataset(va[FEATS], yva, reference=dtr, **kw_va)
            bst = lgb.train({**base, "seed": s}, dtr, num_boost_round=3000, valid_sets=[dva], feval=feval,
                            callbacks=[lgb.early_stopping(100, verbose=False)])
            it = bst.best_iteration
            pv = bst.predict(va[FEATS], num_iteration=it)
            pt = bst.predict(te[FEATS], num_iteration=it)
            res = pd.concat([va[["date", "symbol"]].assign(seg="valid", pred=pv), te[["date", "symbol"]].assign(seg="test", pred=pt)])
            res.to_parquet(f, index=False)
            vv = va[["date", "ex20", "lab"]].assign(pred=pv)
            info = {"Y": Y, "seed": s, "best_iter": it, "valid_ic20": _ic(vv), "valid_head20": _head(vv),
                    "train": [str(seg["train"][0].date()), str(seg["train"][-1].date())], "valid": [str(seg["valid"][0].date()), str(seg["valid"][-1].date())],
                    "test": [str(seg["test"][0].date()), str(seg["test"][-1].date())], "n_train": len(tr), "sec": round(time.time() - t0, 1)}
            f.with_suffix(".json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
            _log(f"{a.cfg} Y{Y} s{s}: 最佳轮 {it}, 验证 IC {info['valid_ic20']:.4f}, 验证头部 {info['valid_head20']:.2f}%, {info['sec']}s")
    _stitch(a.cfg, a.seeds)
    return 0


def _stitch(cfg: str, seeds) -> None:
    """测试期: 各种子预测取当日百分位后平均, 再取百分位 → rounds/r5/scores/combo_gbm_<cfg>.parquet; 验证期同法汇总验证指标。"""
    d = WORK / "gbm" / cfg
    files = sorted(d.glob("Y*_s*.parquet"))
    if not files:
        return
    df = pd.concat([pd.read_parquet(f).assign(seed=int(f.stem.split("_s")[1])) for f in files])
    df = df[df["seed"].isin(seeds)]
    df["r"] = df.groupby(["seg", "seed", "date"])["pred"].rank(pct=True)
    m = df.groupby(["seg", "date", "symbol"])["r"].mean().rename("pred").reset_index()
    m["pred"] = m.groupby(["seg", "date"])["pred"].rank(pct=True)
    te = m[(m["seg"] == "test") & (m["date"] >= pd.Timestamp(START))][["date", "symbol", "pred"]]
    years = sorted(te["date"].dt.year.unique())
    te.to_parquet(SC / f"combo_gbm_{cfg}.parquet", index=False)
    _log(f"combo_gbm_{cfg}: 测试期 {te['date'].min().date()} ~ {te['date'].max().date()} (模型年 {years[0]}–{years[-1]}, 种子 {sorted(set(df['seed']))})")


def cmd_ridge(a) -> int:
    from sklearn.linear_model import Ridge
    x = gbm_frame()
    dates = pd.DatetimeIndex(np.sort(x["date"].unique()))
    parts, coefs = [], []
    for Y in range(2020, 2027):
        seg = segments(dates, Y)
        tr = x[x["date"].isin(seg["train"])].dropna(subset=["lab"])
        te = x[x["date"].isin(seg["test"])]
        mdl = Ridge(alpha=1.0).fit(tr[FEATS], tr["lab"])
        parts.append(te[["date", "symbol"]].assign(pred=mdl.predict(te[FEATS])))
        coefs.append({"模型年": Y, **dict(zip(FEATS, np.round(mdl.coef_, 4)))})
    out = pd.concat(parts)
    out["pred"] = _rank(out, "pred")
    out[out["date"] >= pd.Timestamp(START)].to_parquet(SC / "combo_ridge.parquet", index=False)
    pd.DataFrame(coefs).to_csv(REP / "combo_ridge_coef.csv", index=False, encoding="utf-8")
    _log("combo_ridge 完成")
    return 0


def cmd_select(a) -> int:
    """各调参设定的验证期指标 (只用验证期选择, 测试期不参与)。验证指标 = 各模型年 Y−1 的逐日前 10% 20 日超额 / 20 日秩 IC (5 种子或单种子平均)。"""
    x = gbm_frame()[["date", "symbol", "ex20", "lab"]]
    rows = []
    for d in sorted((WORK / "gbm").glob("*")):
        js = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(d.glob("Y*_s*.json"))]
        if not js:
            continue
        j = pd.DataFrame(js)
        df = pd.concat([pd.read_parquet(f).assign(seed=int(f.stem.split("_s")[1])) for f in sorted(d.glob("Y*_s*.parquet"))])
        va = df[df["seg"] == "valid"].copy()
        va["r"] = va.groupby(["seed", "date"])["pred"].rank(pct=True)
        va = va.groupby(["date", "symbol"])["r"].mean().rename("pred").reset_index().merge(x, on=["date", "symbol"])
        per_y = va.groupby(va["date"].dt.year).apply(lambda z: pd.Series({"head": _head(z), "ic": _ic(z)}))
        rows.append({"设定": d.name, "种子": ",".join(map(str, sorted(j["seed"].unique()))), "模型年数": j["Y"].nunique(),
                     "验证头部20日超额(年化%, 各年均值)": per_y["head"].mean(), "验证20日IC(各年均值)": per_y["ic"].mean(),
                     "最佳轮中位": float(j["best_iter"].median()), "最佳轮最小": int(j["best_iter"].min()),
                     **{f"验证头部 {y + 1}模型年": v for y, v in per_y["head"].items()}})
    t = pd.DataFrame(rows)
    t.to_csv(REP / "combo_gbm_select.csv", index=False, encoding="utf-8")
    pd.set_option("display.width", 300)
    pd.set_option("display.max_columns", 30)
    print(t.round(3).to_string(index=False))
    return 0


# ───────────────────────── 评价 ─────────────────────────
def _bt_dir(name: str) -> Path:
    return E.OUT / "bt" / "domains" / f"s5_{name}_from{START.replace('-', '')}" / "hs300" / "g10"


def _rel(name: str) -> pd.Series:
    ln = pd.read_parquet(_bt_dir(name) / "long_nav.parquet")
    moved = ln["long_nav"].ne(1.0) | ln["benchmark_nav"].ne(1.0)
    ln = ln.iloc[max(ln.index.get_loc(moved.idxmax()) - 1, 0):]
    rel = ln["long_nav"] / ln["benchmark_nav"]
    return rel[rel.index <= pd.Timestamp(END)]


def _monthly(rel: pd.Series) -> pd.Series:
    return rel.resample("ME").last().pct_change().dropna()


def cmd_eval(a) -> int:
    import backtest_r4
    use_ext_labels()
    names = [BASE] + [n for n in a.names if n != BASE]
    for n in names:
        if not (_bt_dir(n) / "summary.parquet").exists():
            backtest_r4.run(f"s5:{n}", "沪深300", START, (10,), "r5")
    rows, yrows = [], []
    cache_ph, cache_ds = {}, {}
    for w, st in WINDOWS.items():
        base = E._from(_rel(BASE), st)
        base_m = _monthly(base / base.iloc[0])
        bph = cache_ph.setdefault((BASE, st), E.phase_stats(E.score(f"s5:{BASE}"), st))
        bds = E.daily_series(E.score(f"s5:{BASE}"), st, END).resample("ME").mean()
        for n in names:
            rel = E._from(_rel(n), st)
            rel = rel / rel.iloc[0]
            dr = rel.pct_change().dropna()
            m = _monthly(rel)
            d = (m - base_m).dropna()
            ph = bph if n == BASE else cache_ph.setdefault((n, st), E.phase_stats(E.score(f"s5:{n}"), st))
            ds = E.daily_series(E.score(f"s5:{n}"), st, END).resample("ME").mean()
            dd = (ds - bds).dropna(how="all")
            rows.append({
                "打分": n, "窗口": w,
                "超额": E._ann(rel), "信息比率": E._ann(rel) / (dr.std() * np.sqrt(252)), "相对回撤": float((rel / rel.cummax() - 1).min()),
                "跟踪波动": m.std(ddof=1) * np.sqrt(12),
                "逐月差(个点)": d.mean() * 100 if n != BASE else np.nan, "逐月差t": _t(d) if n != BASE else np.nan,
                "全相位超额": ph["均值"], "全相位信息比率": ph["_信息比率"].mean(), "全相位回撤": ph["_回撤"].mean(),
                "占优相位(超额/IR/回撤)": "—" if n == BASE else
                f"{int((ph['_超额'] > bph['_超额']).sum())}/{int((ph['_信息比率'] > bph['_信息比率']).sum())}/{int((ph['_回撤'] > bph['_回撤']).sum())}",
                "5日IC": ds["ic"].mean(), "20日IC": ds["ic20"].mean(), "头部20日(年化)": ds["top20"].mean() * 252 / 20,
                "20日IC差t": _t(dd["ic20"]) if n != BASE else np.nan, "头部20日差t": _t(dd["top20"]) if n != BASE else np.nan,
            })
    for n in names:
        rel = _rel(n)
        ye = pd.concat([rel.iloc[:1], rel.resample("YE").last()])
        yrows.append({"打分": n, **{str(i.year): v for i, v in ye.pct_change().dropna().items()}})
    t, yt = pd.DataFrame(rows), pd.DataFrame(yrows)
    tag = a.tag or "eval"
    t.to_csv(REP / f"combo_{tag}_versus.csv", index=False, encoding="utf-8")
    yt.to_csv(REP / f"combo_{tag}_yearly.csv", index=False, encoding="utf-8")
    pd.set_option("display.width", 400)
    pd.set_option("display.max_columns", 40)
    pd.set_option("display.max_rows", 400)
    print(t.round(3).to_string(index=False))
    print(yt.round(3).to_string(index=False))
    return 0


def cmd_plot(a) -> int:
    """总览: ① 相对净值 (2020 起) ② 逐月相对收益差的累计 (对三集等权) ③ 动态加权 18 个主变体的逐月差 t ④ 头部加权·回看 1 年·逐月的权重轨迹 ⑤ 逐年。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = ["Hiragino Sans GB"]
    plt.rcParams["axes.unicode_minus"] = False

    def cn_dates(ax):
        loc = mdates.AutoDateLocator(maxticks=8)
        ax.xaxis.set_major_locator(loc)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc, formats=["%Y", "%-m月", "%-d日", "%H:%M", "%H:%M", "%S.%f"],
                                                                 zero_formats=["", "%Y", "%-m月", "%-m月%-d日", "%H:%M", "%H:%M"],
                                                                 offset_formats=["", "%Y", "%Y-%m", "%Y-%m-%d", "%Y-%m-%d", "%Y-%m-%d %H:%M"]))

    lines = {BASE: ("三集等权 (基准)", "#1f3a5f", "-", 2.4),
             "combo_wt_head_1y_m": ("头部加权·回看 1 年·逐月", "#2a9d8f", "-", 1.8),
             "combo_wt_ic_1y_m": ("IC 加权·回看 1 年·逐月", "#8ab17d", "--", 1.3),
             "combo_wt_head_20d_m": ("头部加权·回看 20 日·逐月", "#e9c46a", "--", 1.3),
             "combo_gbm_final_l3": ("梯度提升树 (20 日目标)", "#b8323a", "-", 1.8),
             "combo_ridge": ("岭回归 (线性对照)", "#c47a7f", ":", 1.5)}
    fig = plt.figure(figsize=(16, 15))
    gs = fig.add_gridspec(3, 2, height_ratios=[1.15, 1, 1], hspace=0.38, wspace=0.2, top=0.95)
    ax = fig.add_subplot(gs[0, :])
    for n, (lab, c, ls, lw) in lines.items():
        rel = E._from(_rel(n), START)
        rel = rel / rel.iloc[0]
        ax.plot(rel.index, rel.values, color=c, ls=ls, lw=lw, label=f"{lab}  {E._ann(rel) * 100:.1f}%")
    ax.axhline(1, color="#999", lw=0.8)
    ax.set_title(f"前 10% (30 只) 相对域内等权净值, 沪深300, 标准月度回测扣费, {START[:7]} ~ {END} (图例为年化超额)", fontsize=12)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=10, loc="upper left")
    cn_dates(ax)

    ax = fig.add_subplot(gs[1, 0])
    m = {n: _monthly(_rel(n)) for n in lines}
    for n, (lab, c, ls, lw) in lines.items():
        if n == BASE:
            continue
        cum = (1 + (m[n] - m[BASE]).dropna()).cumprod()
        ax.plot(cum.index, cum.values, color=c, ls=ls, lw=lw, label=lab)
    ax.axhline(1, color="#999", lw=0.8)
    ax.set_title("逐月相对收益差的累计 (对三集等权; 向上 = 跑赢三集等权)", fontsize=11)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8.5, loc="lower left")
    cn_dates(ax)

    ax = fig.add_subplot(gs[1, 1])
    t = pd.read_csv(REP / "combo_wt_versus.csv")
    t = t[t["窗口"] == "2020起"].set_index("打分")
    x = np.arange(3)
    k = 0
    cols = {("ic", "y"): "#cfe1b9", ("ic", "m"): "#8ab17d", ("ic", "i20"): "#4f772d",
            ("head", "y"): "#b9e0dc", ("head", "m"): "#2a9d8f", ("head", "i20"): "#1d6b62"}
    for e in WT_EST:
        for f in ("y", "m", "i20"):
            v = [t.loc[wt_name(e, lb, f), "逐月差t"] for lb in WT_LB]
            ax.bar(x + (k - 2.5) * 0.13, v, width=0.13, color=cols[(e, f)], label=f"{WT_EST[e]}·{WT_FREQ[f].split(' ')[0]}")
            k += 1
    for y0 in (-2, 2):
        ax.axhline(y0, color="#b8323a", lw=0.8, ls="--")
    ax.axhline(0, color="#999", lw=0.8)
    ax.set_xticks(x, ["回看 20 日", "回看 1 年", "回看 3 年"])
    ax.set_title("动态加权 18 个主变体: 对三集等权逐月差的 t (2020 起; 红虚线 = ±2)", fontsize=11)
    ax.legend(fontsize=8, ncol=2, loc="upper left")
    ax.grid(alpha=0.3, axis="y")

    ax = fig.add_subplot(gs[2, 0])
    w = pd.read_csv(REP / "combo_wt_weights.csv")
    w = w[w["变体"] == "combo_wt_head_1y_m"].assign(更新日=lambda d: pd.to_datetime(d["更新日"])).set_index("更新日")
    ax.stackplot(w.index, w["w_D"], w["w_M"], w["w_W"], colors=["#1f3a5f", "#7fa7c9", "#d9a441"], alpha=0.85,
                 labels=["日线", "30 分钟线", "周线"], step="post")
    ax.axhline(1 / 3, color="white", lw=0.8, ls="--")
    ax.axhline(2 / 3, color="white", lw=0.8, ls="--")
    ax.set_ylim(0, 1)
    ax.set_title("头部加权·回看 1 年·逐月: 三版权重 (虚线 = 等权分界)", fontsize=11)
    ax.legend(fontsize=9, loc="upper left")
    cn_dates(ax)

    ax = fig.add_subplot(gs[2, 1])
    yt = pd.concat([pd.read_csv(REP / "combo_wt_yearly.csv"), pd.read_csv(REP / "combo_gbm_yearly.csv")]).drop_duplicates("打分").set_index("打分")
    show = [BASE, "combo_wt_head_1y_m", "combo_gbm_final_l3", "combo_ridge"]
    yrs = list(yt.columns)
    xx = np.arange(len(yrs))
    bw = 0.8 / len(show)
    for j, n in enumerate(show):
        ax.bar(xx + (j - (len(show) - 1) / 2) * bw, yt.loc[n].to_numpy() * 100, width=bw, color=lines[n][1], label=lines[n][0])
    ax.set_xticks(xx, [y if y != END[:4] else f"{y}\n(至 {END[5:]})" for y in yrs])
    ax.axhline(0, color="#999", lw=0.8)
    ax.set_title("逐年前 10% 相对收益 (%; 标准月度回测)", fontsize=11)
    ax.grid(alpha=0.3, axis="y")
    ax.legend(fontsize=8.5)
    fig.suptitle("三周期子因子合成: 动态加权与学习式合成 vs 三集等权 (日线 / 30 分钟线 / 周线 × 5 种子)", fontsize=14, y=0.985)
    out = REP / "combo_overview.png"
    fig.savefig(out, dpi=120, bbox_inches="tight")
    print(out)
    return 0


# ───────────────────────── 长短树最小对照 (SPEC.4.39) ─────────────────────────
STY = [f"{k}_c{s}" for k in VERS for s in SEEDS]          # 风格项 (个股对六风格先验的载荷 × 过去 20 日风格收益)
LST_TREES = {"long": (250, 20, "lab20"), "s5": (20, 5, "lab5"), "s20": (20, 20, "lab20"),
             "exp": (100000, 20, "lab20")}   # 回看信号日数, 标签兑现日数, 标签; exp = 扩展窗口对照 (排查用, 其余同长树)
LST_FS = {"ab": SUB + STY, "a": SUB}                        # α + 风格项 / 只用 α (消融)
LST_RUNS = [("ab", "long"), ("ab", "s5"), ("ab", "s20"), ("a", "long"), ("a", "s5"), ("ab", "exp")]
LST_MIX = {"10": (1, 0), "41": (4, 1), "11": (1, 1), "14": (1, 4), "01": (0, 1)}


def _load_seed_col(rnd: str, seed: int, col: str) -> pd.DataFrame:
    """同 build_pack_tf15.load_seed, 但取任意列 (模型年 y 只取 y 年内日期, 各年拼接, (日期, 股票) 不重复)。"""
    from build_pack_tf15 import SP, YEARS
    parts = []
    for y in YEARS:
        f = ROUNDS.joinpath(rnd, *SP, f"Y{y}", f"s{seed}.parquet")
        df = pd.read_parquet(f, columns=["date", "symbol", col])
        assert (df["date"].dt.year == y).all(), f"{rnd} Y{y} s{seed} 含非测试年日期"
        parts.append(df)
    out = pd.concat(parts, ignore_index=True)
    assert not out.duplicated(["date", "symbol"]).any()
    return out


def lst_frame() -> pd.DataFrame:
    x = panel()
    parts = []
    for k, (full, _) in SOURCES.items():
        for s in SEEDS:
            d = _load_seed_col(full, s, "common")
            d = d[d["date"] <= pd.Timestamp(END)].copy()
            d["v"] = _rank(d, "common")
            parts.append(d.set_index(["date", "symbol"])["v"].rename(f"{k}_c{s}"))
    c = pd.concat(parts, axis=1, join="inner").reset_index()
    n0 = len(x)
    x = x.merge(c, on=["date", "symbol"], how="inner")
    assert len(x) == n0, f"风格项与因子值的 (日期, 股票) 不一致: {n0} → {len(x)}"
    lab = pd.read_parquet(LABF)
    x = x.merge(lab[["date", "symbol", "ret_5d", "ret_20d"]], on=["date", "symbol"], how="left")
    for col, h in (("lab5", "ret_5d"), ("lab20", "ret_20d")):
        ok = x[h].notna()
        x.loc[ok, col] = x[ok].groupby("date")[h].rank(pct=True) - 0.5
    x[SUB + STY] = x[SUB + STY] - 0.5
    return x.sort_values(["date", "symbol"], ignore_index=True)


def cmd_lst(a) -> int:
    import lightgbm as lgb
    x = lst_frame()
    dates = pd.DatetimeIndex(np.sort(x["date"].unique()))
    pos = pd.Series(np.arange(len(dates)), index=dates)
    dpos = pos[x["date"]].to_numpy()
    s = pd.Series(dates, index=dates)
    T = s.groupby(s.dt.to_period("M")).max()
    T = T[(T >= pd.Timestamp("2019-12-01")) & (T <= pd.Timestamp(END))].to_list()
    pT = [int(pos[d]) for d in T] + [len(dates)]
    out_dir = WORK / "lst"
    out_dir.mkdir(parents=True, exist_ok=True)
    base = dict(objective="regression", learning_rate=0.02, num_leaves=3, lambda_l2=10.0, feature_fraction=0.8,
                bagging_fraction=0.8, bagging_freq=1, num_threads=a.threads, verbose=-1)
    log = []
    for fs, tr in LST_RUNS:
        f = out_dir / f"{fs}_{tr}.parquet"
        if f.exists():
            _log(f"{f.name} 已有, 跳过")
            continue
        L, h, labc = LST_TREES[tr]
        feats = LST_FS[fs]
        X, y = x[feats].to_numpy(np.float32), x[labc].to_numpy(np.float64)
        parts, t0 = [], time.time()
        for i, Ti in enumerate(T):
            hi = pT[i] - h                                    # 最近一个已兑现的信号日位置
            m = (dpos <= hi) & (dpos > hi - L) & ~np.isnan(y)
            app = (dpos >= pT[i]) & (dpos < pT[i + 1])
            n = int(m.sum())
            md = min(max(int(round(n * 2000 / 75000)), 20), 2000)   # 叶内最少样本按训练行数同比例 (SPEC.4.39), 上限 2000 (扩展窗口同 SPEC.4.38)
            r = np.zeros(int(app.sum()))
            sub = x.loc[app, ["date", "symbol"]].copy()
            for sd in SEEDS:
                bst = lgb.train({**base, "min_data_in_leaf": md, "seed": sd}, lgb.Dataset(X[m], y[m]), num_boost_round=300)
                sub["p"] = bst.predict(X[app])
                r += sub.groupby("date")["p"].rank(pct=True).to_numpy()
            sub["pred"] = r / len(SEEDS)
            parts.append(sub[["date", "symbol", "pred"]])
            log.append({"特征": fs, "树": tr, "训练日": Ti.date(), "训练行数": n, "训练信号日": f"{dates[max(hi - L + 1, 0)].date()} ~ {dates[hi].date()}",
                        "叶内最少样本": md, "使用期": f"{dates[pT[i]].date()} ~ {dates[pT[i + 1] - 1].date()}"})
        res = pd.concat(parts, ignore_index=True)
        res.to_parquet(f, index=False)
        _log(f"{fs}_{tr}: {len(T)} 次重训, {time.time() - t0:.0f}s → {f.name}")
    if log:
        pd.DataFrame(log).to_csv(REP / "combo_lst_trainlog.csv", index=False, encoding="utf-8",
                                 mode="a" if (REP / "combo_lst_trainlog.csv").exists() else "w",
                                 header=not (REP / "combo_lst_trainlog.csv").exists())
    # 合成: 两棵树各自当日截面标准化后按配比加权, 再取百分位
    names = []

    def z(df):
        g = df.groupby("date")["pred"]
        return (df["pred"] - g.transform("mean")) / g.transform("std")

    for fs, short, mixes in (("ab", "s5", LST_MIX), ("ab", "s20", {k: v for k, v in LST_MIX.items() if k != "10"}),
                             ("a", "s5", {k: LST_MIX[k] for k in ("10", "41", "01")})):
        lo = pd.read_parquet(out_dir / f"{fs}_long.parquet")
        sh = pd.read_parquet(out_dir / f"{fs}_{short}.parquet")
        mm = lo.merge(sh, on=["date", "symbol"], suffixes=("_l", "_s"))
        assert len(mm) == len(lo) == len(sh)
        zl = z(mm.rename(columns={"pred_l": "pred"})[["date", "pred"]])
        zs = z(mm.rename(columns={"pred_s": "pred"})[["date", "pred"]])
        for k, (wl, ws) in mixes.items():
            nm = "combo_lst_" + {"10": "long", "01": short}.get(k, f"{short}_{k}") + ("" if fs == "ab" else "_na")
            o = mm[["date", "symbol"]].assign(pred=wl * zl + ws * zs)
            o["pred"] = _rank(o, "pred")
            o = o[(o["date"] >= pd.Timestamp(START)) & (o["date"] <= pd.Timestamp(END))]
            o.to_parquet(SC / f"{nm}.parquet", index=False)
            names.append(nm)
    if (out_dir / "ab_exp.parquet").exists():
        o = pd.read_parquet(out_dir / "ab_exp.parquet")
        o = o[(o["date"] >= pd.Timestamp(START)) & (o["date"] <= pd.Timestamp(END))]
        o.to_parquet(SC / "combo_lst_exp.parquet", index=False)
        names.append("combo_lst_exp")
    _log("合成打分: " + " ".join(names))
    return 0


def cmd_plot_lst(a) -> int:
    """长短树对照总览: ① 相对净值 ② 逐月差累计 ③ 长 : 短配比剖面 ④ 逐年 20 日 IC ⑤ 逐年相对收益。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = ["Hiragino Sans GB"]
    plt.rcParams["axes.unicode_minus"] = False
    use_ext_labels()

    def cn_dates(ax):
        loc = mdates.AutoDateLocator(maxticks=8)
        ax.xaxis.set_major_locator(loc)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc, formats=["%Y", "%-m月", "%-d日", "%H:%M", "%H:%M", "%S.%f"],
                                                                 zero_formats=["", "%Y", "%-m月", "%-m月%-d日", "%H:%M", "%H:%M"],
                                                                 offset_formats=["", "%Y", "%Y-%m", "%Y-%m-%d", "%Y-%m-%d", "%Y-%m-%d %H:%M"]))

    lines = {BASE: ("三集等权 (基准)", "#1f3a5f", "-", 2.4),
             "combo_lst_exp": ("对照: 同设定改扩展窗口", "#7f8c9a", "--", 1.6),
             "combo_lst_long": ("长树 (回看 1 年)", "#b8323a", "-", 1.8),
             "combo_lst_s5_41": ("长 : 短 = 4 : 1 (短树 5 日标签)", "#e76f51", "-", 1.8),
             "combo_lst_s5": ("短树 (回看 20 日, 5 日标签)", "#e9c46a", "-", 1.4),
             "combo_lst_s5_41_na": ("4 : 1 不含风格项", "#2a9d8f", ":", 1.6)}
    fig = plt.figure(figsize=(16, 15))
    gs = fig.add_gridspec(3, 2, height_ratios=[1.1, 1, 1], hspace=0.38, wspace=0.2, top=0.95)
    ax = fig.add_subplot(gs[0, :])
    for n, (lab, c, ls, lw) in lines.items():
        rel = E._from(_rel(n), START)
        rel = rel / rel.iloc[0]
        ax.plot(rel.index, rel.values, color=c, ls=ls, lw=lw, label=f"{lab}  {E._ann(rel) * 100:.1f}%")
    ax.axhline(1, color="#999", lw=0.8)
    ax.set_title(f"前 10% (30 只) 相对域内等权净值, 沪深300, 标准月度回测扣费, {START[:7]} ~ {END} (图例为年化超额)", fontsize=12)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=10, loc="upper left")
    cn_dates(ax)

    ax = fig.add_subplot(gs[1, 0])
    m = {n: _monthly(_rel(n)) for n in lines}
    for n, (lab, c, ls, lw) in lines.items():
        if n == BASE:
            continue
        cum = (1 + (m[n] - m[BASE]).dropna()).cumprod()
        ax.plot(cum.index, cum.values, color=c, ls=ls, lw=lw, label=lab)
    ax.axhline(1, color="#999", lw=0.8)
    ax.set_title("逐月相对收益差的累计 (对三集等权; 向上 = 跑赢三集等权)", fontsize=11)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8.5, loc="lower left")
    cn_dates(ax)

    ax = fig.add_subplot(gs[1, 1])
    t = pd.read_csv(REP / "combo_lst_versus.csv")
    t = t[t["窗口"] == "2020起"].set_index("打分")
    ratios = ["1 : 0", "4 : 1", "1 : 1", "1 : 4", "0 : 1"]
    fam = {"短树 5 日标签 (含风格项)": (["combo_lst_long", "combo_lst_s5_41", "combo_lst_s5_11", "combo_lst_s5_14", "combo_lst_s5"], "#e76f51", "o-"),
           "短树 20 日标签 (含风格项)": (["combo_lst_long", "combo_lst_s20_41", "combo_lst_s20_11", "combo_lst_s20_14", "combo_lst_s20"], "#9b5de5", "s-"),
           "短树 5 日标签 (不含风格项)": (["combo_lst_long_na", "combo_lst_s5_41_na", None, None, "combo_lst_s5_na"], "#2a9d8f", "^:")}
    for lab, (ns, c, mk) in fam.items():
        xs = [i for i, n in enumerate(ns) if n]
        ax.plot(xs, [t.loc[ns[i], "超额"] * 100 for i in xs], mk, color=c, lw=1.6, ms=6, label=lab)
    ax.axhline(t.loc[BASE, "超额"] * 100, color="#1f3a5f", lw=1.6, label="三集等权")
    ax.axhline(t.loc["combo_lst_exp", "超额"] * 100, color="#7f8c9a", lw=1.2, ls="--", label="扩展窗口对照")
    ax.set_xticks(range(5), ratios)
    ax.set_xlabel("长树 : 短树")
    ax.set_title("配比剖面: 2020 起标准月度回测年化超额 (%)", fontsize=11)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8.5, loc="upper right", bbox_to_anchor=(1.0, 0.93))

    ax = fig.add_subplot(gs[2, 0])
    show = {BASE: "三集等权", "combo_lst_exp": "扩展窗口对照", "combo_lst_long": "长树 (1 年)", "combo_lst_s5": "短树 (20 日)"}
    ic = {n: E.daily_series(E.score(f"s5:{n}"), START, END)["ic20"] for n in show}
    yrs = sorted(ic[BASE].index.year.unique())
    xx = np.arange(len(yrs))
    bw = 0.8 / len(show)
    for j, n in enumerate(show):
        v = ic[n].groupby(ic[n].index.year).mean().reindex(yrs).to_numpy()
        ax.bar(xx + (j - (len(show) - 1) / 2) * bw, v, width=bw, color=lines[n][1], label=show[n])
    ax.set_xticks(xx, [str(y) if y != int(END[:4]) else f"{y}\n(信号日至 11-03)" for y in yrs])
    ax.axhline(0, color="#999", lw=0.8)
    ax.set_title("逐年 20 日秩 IC (沪深300 成分)", fontsize=11)
    ax.grid(alpha=0.3, axis="y")
    ax.legend(fontsize=8.5, ncol=2)

    ax = fig.add_subplot(gs[2, 1])
    yt = pd.read_csv(REP / "combo_lst_yearly.csv").set_index("打分")
    yrs2 = list(yt.columns)
    xx = np.arange(len(yrs2))
    show2 = [BASE, "combo_lst_exp", "combo_lst_long", "combo_lst_s5_41"]
    bw = 0.8 / len(show2)
    for j, n in enumerate(show2):
        ax.bar(xx + (j - (len(show2) - 1) / 2) * bw, yt.loc[n].to_numpy() * 100, width=bw, color=lines[n][1], label=lines[n][0])
    ax.set_xticks(xx, [y if y != END[:4] else f"{y}\n(至 {END[5:]})" for y in yrs2])
    ax.axhline(0, color="#999", lw=0.8)
    ax.set_title("逐年前 10% 相对收益 (%; 标准月度回测)", fontsize=11)
    ax.grid(alpha=0.3, axis="y")
    ax.legend(fontsize=8.5, loc="upper center", bbox_to_anchor=(0.56, 1.0))
    fig.suptitle("长短树最小对照: 长树回看 1 年 + 短树回看 20 日 (特征 = 15 个 α + 15 个风格项) vs 三集等权", fontsize=14, y=0.985)
    out = REP / "combo_lst_overview.png"
    fig.savefig(out, dpi=120, bbox_inches="tight")
    print(out)
    return 0


def cmd_tr(a) -> int:
    """补主会话的口径 (SPEC.4.36 / 8.41): 前 30 只等权对沪深300 全收益指数, 净值截到 2026-11-30; 复用 cmp_hy_top30 的取数函数。"""
    import cmp_hy_top30 as H
    idx = H.index_tr()
    names = [BASE] + [n for n in a.names if n != BASE]
    rows = []
    for w, st in {"2020起": "2020-01-01", "2021起": "2021-01-01", "2024起": "2024-01-01"}.items():
        base_m = None
        for n in names:
            nav = H._top30(n)
            nav = nav[nav.index >= pd.Timestamp(st)]
            nav = nav / nav.iloc[0]
            b = idx.reindex(nav.index).ffill()
            rel = nav / (b / b.iloc[0])
            dr = rel.pct_change().dropna()
            m = H._monthly(rel)
            if n == BASE:
                base_m = m
            d = (m - base_m).dropna()
            rows.append({"打分": n, "窗口": w, "绝对年化": E._ann(nav), "最大回撤": H._mdd(nav),      # 年化同 cmp_hy_top30 (E._ann)
                         "超额(对全收益)": E._ann(rel), "信息比率": E._ann(rel) / (dr.std() * np.sqrt(252)),
                         "相对回撤": H._mdd(rel), "跟踪波动": m.std(ddof=1) * np.sqrt(12),
                         "逐月差(个点)": np.nan if n == BASE else d.mean() * 100, "逐月差t": np.nan if n == BASE else _t(d)})
    t = pd.DataFrame(rows)
    t.to_csv(REP / "combo_tr_versus.csv", index=False, encoding="utf-8")
    pd.set_option("display.width", 300)
    print(t.round(3).to_string(index=False))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("labels")
    sp.add_parser("panel")
    sp.add_parser("wt")
    g = sp.add_parser("gbm")
    g.add_argument("--cfg", required=True)
    g.add_argument("--leaves", type=int, default=15)
    g.add_argument("--min-data", type=int, default=2000)
    g.add_argument("--lr", type=float, default=0.02)
    g.add_argument("--objective", choices=["reg", "rank"], default="reg")
    g.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS))
    g.add_argument("--years", type=int, nargs="+", default=list(range(2020, 2027)))
    g.add_argument("--threads", type=int, default=8)
    sp.add_parser("ridge")
    sp.add_parser("select")
    e = sp.add_parser("eval")
    e.add_argument("names", nargs="*")
    e.add_argument("--tag", default=None)
    sp.add_parser("plot")
    ls = sp.add_parser("lst")
    ls.add_argument("--threads", type=int, default=4)
    sp.add_parser("plot-lst")
    r = sp.add_parser("tr")
    r.add_argument("names", nargs="*")
    a = ap.parse_args(argv)
    WORK.mkdir(parents=True, exist_ok=True)
    return {"labels": cmd_labels, "panel": cmd_panel, "wt": cmd_wt, "gbm": cmd_gbm, "ridge": cmd_ridge,
            "select": cmd_select, "eval": cmd_eval, "plot": cmd_plot, "tr": cmd_tr, "lst": cmd_lst, "plot-lst": cmd_plot_lst}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
