"""MAPLE 打分拼接与原文口径对账 (SPEC.4.1 (六), SPEC.7.2.2); 只依赖 numpy / pandas, 可在无 torch 的跳板机运行。

子命令 (AQH 根目录):
  stitch     各模型年 × 各种子的 24 个 alpha 打分 → rounds/<轮次>/preds/score.parquet (平台综合打分: 24 alpha × 5 种子截面百分位秩平均)
             + oos_rank_ic.csv (综合打分与各种子的逐年日度 RankIC, 标签同训练 C_{t+5}/C_t − 1) + alpha_corr.csv
  reconcile  原文口径 (附录 A.4): 每个 alpha 前 5 只 softmax 加权、当日收盘成交、5 个相位、AR=252×日均; 不计费与按原文沪深300 费率两版;
             5 个种子各算后取平均 (原文报告口径) + 5 种子 × 24 alpha 子组合合成另报 → reconcile.csv
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parents[1]
EPS = 1e-8
PAPER_COST = 0.00006 + 0.00056          # 原文 C.1 沪深300 买 0.006% + 卖 0.056%, 每次形成按 100% 换手扣


def paper_protocol_np(scores: np.ndarray, mask: np.ndarray, ret1: np.ndarray, k: int = 5, w: int = 5,
                      cost_round_trip: float = 0.0, return_series: bool = False):
    """numpy 版原文口径 (与 maple_model.paper_protocol 逐项一致, 自测核对)。scores [B, S, A], mask [B, S], ret1 [B, S]。"""
    b, s, a = scores.shape
    k = min(k, int(mask.sum(1).min()))
    sc = np.where(mask[..., None], scores, -np.inf)
    top_i = np.argsort(-sc, axis=1, kind="stable")[:, :k, :]                   # [B, k, A]
    top_v = np.take_along_axis(sc, top_i, 1)
    wt = np.exp(top_v - top_v.max(1, keepdims=True))
    wt /= wt.sum(1, keepdims=True)
    r = np.where(mask, np.nan_to_num(ret1, nan=0.0), 0.0)
    rpad = np.concatenate([r, np.zeros((w, s))], 0)
    port = np.zeros((b, w))
    for t in range(w):
        g = np.take_along_axis(np.broadcast_to(rpad[t: t + b, :, None], (b, s, a)), top_i, 1)   # [B, k, A]
        port[:, t] = (g * wt).sum(1).mean(-1)
    if cost_round_trip:
        port[:, 0] -= cost_round_trip
    res = {"AR": [], "SR": [], "MDD": [], "CR": []}
    series = []
    for ph in range(min(w, b - 1)):
        t = np.arange(ph, b)
        q = port[ph + ((t - ph) // w) * w, (t - ph) % w]
        ar = 252 * q.mean()
        sr = math.sqrt(252) * q.mean() / (q.std(ddof=1) + EPS)
        cum = q.cumsum()
        mdd = (np.maximum.accumulate(cum) - cum).max()
        res["AR"].append(ar)
        res["SR"].append(sr)
        res["MDD"].append(mdd)
        res["CR"].append(ar / (mdd + EPS))
        series.append(pd.Series(q, index=t))
    out = {kk: float(np.mean(v)) for kk, v in res.items()}
    return (out, series) if return_series else out


def _pack(rnd: str):
    p = PROJECT / "rounds" / rnd / "cache" / "pack"
    meta = json.loads((p / "meta.json").read_text(encoding="utf-8"))
    dates = pd.to_datetime(meta["dates"])
    lab = pd.DataFrame(np.load(p / "label.npy"), index=dates, columns=meta["symbols"])
    r1 = pd.DataFrame(np.load(p / "ret1.npy"), index=dates, columns=meta["symbols"])
    return lab, r1


def _preds(rnd: str) -> dict[int, pd.DataFrame]:
    """{种子: 各模型年拼接的 (date, symbol, a00..a23)}。"""
    root = PROJECT / "rounds" / rnd / "preds"
    out = {}
    for f in sorted(root.glob("Y*/s*.parquet")):
        if f.name.endswith(".tmp.parquet"):
            continue
        s = int(f.stem[1:])
        out.setdefault(s, []).append(pd.read_parquet(f))
    return {s: pd.concat(v, ignore_index=True).sort_values(["date", "symbol"]) for s, v in out.items()}


def _daily_ic(score: pd.DataFrame, lab: pd.DataFrame) -> pd.Series:
    """score 宽表 [date × symbol] 与标签同形对齐后的逐日秩相关。"""
    l2 = lab.reindex(index=score.index, columns=score.columns)
    s, l = score.where(l2.notna()), l2.where(score.notna())
    return s.rank(axis=1).corrwith(l.rank(axis=1), axis=1).dropna()


def cmd_stitch(a) -> int:
    rnd = PROJECT / "rounds" / a.round
    lab, _ = _pack(a.round)
    pr = _preds(a.round)
    alphas = None
    ranks = []
    rows = []
    corr_rows = []
    for s, df in pr.items():
        alphas = [c for c in df.columns if c.startswith("a")]
        g = df.groupby("date")[alphas].rank(pct=True)
        g[["date", "symbol"]] = df[["date", "symbol"]]
        seed_score = g.assign(v=g[alphas].mean(1)).pivot(index="date", columns="symbol", values="v")
        ranks.append(g)
        ic = _daily_ic(seed_score, lab)
        rows.append({"打分": f"种子 {s}", "全段": ic.mean(), **ic.groupby(ic.index.year).mean().to_dict()})
        # alpha 两两秩相关 (每日截面, 取均值)
        sample = df[df["date"].isin(df["date"].drop_duplicates().iloc[::5])]
        cc = sample.groupby("date")[alphas].apply(lambda x: x.rank().corr().to_numpy()[np.triu_indices(len(alphas), 1)].mean())
        corr_rows.append({"种子": s, "alpha 两两秩相关均值": cc.mean(), **cc.groupby(cc.index.year).mean().to_dict()})
    allr = pd.concat(ranks, ignore_index=True)
    ens = allr.groupby(["date", "symbol"])[alphas].mean().mean(1).rename("score").reset_index()
    tmp = rnd / "preds" / "score.tmp.parquet"
    ens.to_parquet(tmp, index=False)
    tmp.replace(rnd / "preds" / "score.parquet")
    ic = _daily_ic(ens.pivot(index="date", columns="symbol", values="score"), lab)
    rows.insert(0, {"打分": "综合 (24 alpha × 全部种子)", "全段": ic.mean(), "ICIR": ic.mean() / ic.std(),
                    **ic.groupby(ic.index.year).mean().to_dict()})
    tab = pd.DataFrame(rows)
    tab.to_csv(rnd / "oos_rank_ic.csv", index=False, encoding="utf-8")
    pd.DataFrame(corr_rows).to_csv(rnd / "alpha_corr.csv", index=False, encoding="utf-8")
    print(tab.round(4).to_string(index=False))
    print(pd.DataFrame(corr_rows).round(3).to_string(index=False))
    return 0


def cmd_reconcile(a) -> int:
    rnd = PROJECT / "rounds" / a.round
    _, r1 = _pack(a.round)
    pr = _preds(a.round)
    rows = []
    per_seed = {}
    for s, df in pr.items():
        df = df[(df["date"] >= a.start) & (df["date"] <= a.end)]
        alphas = [c for c in df.columns if c.startswith("a")]
        dates = np.sort(df["date"].unique())
        syms = np.sort(df["symbol"].unique())
        cube = np.full((len(dates), len(syms), len(alphas)), np.nan)
        di = np.searchsorted(dates, df["date"].to_numpy())
        si = np.searchsorted(syms, df["symbol"].to_numpy())
        cube[di, si] = df[alphas].to_numpy()
        mask = np.isfinite(cube[..., 0])
        rr = r1.reindex(index=pd.DatetimeIndex(dates), columns=syms).to_numpy()
        rr[-1] = 0.0                                                    # 评估期最后一天的下一日收益落在期外
        per_seed[s] = (cube, mask, rr)
        for cost, tag in ((0.0, "不计费"), (PAPER_COST, "原文费率")):
            m = paper_protocol_np(np.nan_to_num(cube), mask, rr, cost_round_trip=cost)
            rows.append({"口径": tag, "打分": f"种子 {s}", **m})
    for cost, tag in ((0.0, "不计费"), (PAPER_COST, "原文费率")):
        sub = [r for r in rows if r["口径"] == tag]
        rows.append({"口径": tag, "打分": "5 种子平均 (原文报告口径)", **{k: float(np.mean([r[k] for r in sub]))
                                                                for k in ("AR", "SR", "MDD", "CR")}})
        cubes = list(per_seed.values())
        cube = np.concatenate([np.nan_to_num(c[0]) for c in cubes], -1)   # 全部种子 × alpha 子组合合成
        m = paper_protocol_np(cube, cubes[0][1], cubes[0][2], cost_round_trip=cost)
        rows.append({"口径": tag, "打分": "种子 × alpha 子组合合成", **m})
    tab = pd.DataFrame(rows)
    tab.to_csv(rnd / f"reconcile_{a.start[:4]}_{a.end[:4]}.csv", index=False, encoding="utf-8")
    print(tab.round(3).to_string(index=False))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("stitch")
    p.add_argument("--round", default="r1")
    p = sub.add_parser("reconcile")
    p.add_argument("--round", default="r1")
    p.add_argument("--start", default="2021-01-01")
    p.add_argument("--end", default="2024-12-31")
    a = ap.parse_args(argv)
    return {"stitch": cmd_stitch, "reconcile": cmd_reconcile}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
