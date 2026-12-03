"""r5 本机评估 (SPEC.4.23): 候选版本与标杆 (华源 V3 / 主复现 r2 / r4e) 同口径并排。在 AQH 根目录运行 (PYTHONPATH=项目根)。

打分名 (下称 "名字"):
  轮次名            rounds/<轮次>/preds/h05_l20/style6/ 下的逐种子预测 s<k>.parquet → 截面秩均值集成 (写 oos_ensemble.parquet)
  s5:<名字>         rounds/r5/scores/<名字>.parquet (本脚本 combine 生成的多路合成)
  v3                华源 V3 (rounds/r2_lib/inputs/ai_factors/REMOTE_HY_SCORES_V3.parquet)
  r2                主复现完整预测
  <轮次>@<头>        多周期辅助头作因子值 (r5 多周期版本): 头 = h5 (主头) / h10 / h20, 可用 + 连接取秩平均, 如 r5_a_mh@h5+h20
  <名字>#ind<比例>   事后行业中性 (r5b): 打分的截面秩 − 比例% × 行业内均值, 如 s5:final_e30#ind50; 行业取 rounds/r5/inputs/barra_hs300.parquet
                    主目标不是 5 日的版本直接写预测列名: pred (主头) / pred_h4 (5 日辅助头) / pred_h9 (10 日), 如 r5_a_h20mh@pred+pred_h4

子命令:
  report <名字...> [--seeds 0 1] [--no-bt]   逐日指标 (IC / ICIR / 头部与尾部 5 日超额) + 本机按月调仓回测 (2018 起, 另切 2021 / 2024 起)
                                           + 稳定性门槛 (有训练日志的轮次); 默认附带 v3 / r2 / r4e_m 三条标杆
  combine <新名字> <名字...>                 多路打分按截面秩等权合成 → rounds/r5/scores/<新名字>.parquet
  pairs <A> <B> [--seeds 0 1]              两个轮次逐 (模型年, 种子) 配对比较单种子测试 IC 与头部超额
  versus <名字...> [--base r2] [--no-bt]     r5b (SPEC.4.24) 三项指标对比: 前 10% 的年化超额 / 信息比率 / 相对回撤, 标准月度回测与全相位 (20 个相位均值,
                                           及逐相位对基准占优的个数) 并列
  phases <名字...> [--seeds 0 1]            全相位检验: 每 20 个交易日调仓一次, 起点依次错开 0…19 天各算一遍前 10% 相对域内等权的年化超额 (扣费),
                                           报 20 个相位的均值 / 最差 / 最好 / 标准差 —— 月末单相位回测噪声大时用它判断
  screen <基准> <名字...> [--seeds 0 1]      筛选表: 各版本同种子集成的逐日指标, 与基准的逐月配对差 (IC / 头部超额) 及 t 值, 稳定性门槛
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROUNDS = Path(__file__).resolve().parents[1] / "rounds"
SP = ("preds", "h05_l20", "style6")
OUT = ROUNDS / "r5"
BT_START = "2018-01-01"
WINDOWS = {"2018 起": "2018-01-01", "2021 起": "2021-01-01", "2024 起": "2024-01-01"}
BENCH = ("v3", "r2", "r4e_m")
GATES = {"训练总损失回升轮次占比": 0.10, "验证量化损失最大值": 0.10, "早停轮中位数(下限)": 4, "验证减测试 IC": 0.015, "验证 IC 逐轮波动": 0.010}
_LABEL = None


def label_frame() -> pd.DataFrame:
    """沪深300 逐日成分与未来收益: ret = 主标签 (C_{t+5}/C_{t+1} − 1), ret_10d / ret_20d = C_{t+10 / t+20}/C_{t+1} − 1。
    由云端沪深300 训练包导出 (logs/runs/prism_r5_labels.py → rounds/r5/inputs/labels_hs300.parquet)。"""
    global _LABEL
    if _LABEL is None:
        _LABEL = pd.read_parquet(OUT / "inputs" / "labels_hs300.parquet").rename(columns={"ret_5d": "ret"})
    return _LABEL


HEADS = {"h5": "pred", "h10": "pred_h9", "h20": "pred_h19"}


def split_name(name: str) -> tuple[str, list[str]]:
    """<轮次>@h5+h20 → (轮次, [预测列...]); 不带 @ 即主头。"""
    rnd, _, spec = name.partition("@")
    return rnd, [x if x.startswith("pred") else HEADS[x] for x in spec.split("+")] if spec else ["pred"]


def _own_round(rnd: str) -> bool:
    """本对话自己训练的轮次 (r5_* / r6_* …): 一律由本机逐种子预测现算, 回测目录按种子命名。主对话的 r2* / r3* 与 r4* 读已有的集成文件。"""
    return rnd[:1] == "r" and rnd[1:2].isdigit() and int(rnd[1:2]) >= 5 and "_" in rnd


DEFAULT_SEEDS = (0, 1, 2, 3, 4)      # 用户 2026-12-02: 一律用种子 0–4 (与主复现、论文一致); 5–9 只在显式指定时读 (此前的复核批次)


def seed_files(rnd: str, seeds=None) -> dict[int, list[Path]]:
    seeds = DEFAULT_SEEDS if seeds is None else seeds
    d = ROUNDS.joinpath(rnd, *SP)
    out = {}
    for f in sorted(d.glob("Y20*/s*.parquet")):
        k = int(f.stem[1:])
        if seeds is None or k in seeds:
            out.setdefault(k, []).append(f)
    return out


def ensemble(rnd: str, seeds=None, cols=("pred",)) -> pd.DataFrame:
    """逐种子预测 → 每日截面百分位秩 → 种子 (及多个预测列) 平均。只用各模型年都齐的种子。"""
    files = seed_files(rnd, seeds)
    assert files, f"{rnd}: 本机没有逐种子预测"
    n_year = max(len(v) for v in files.values())
    use = sorted(k for k, v in files.items() if len(v) == n_year)
    parts = []
    for k in use:
        s = pd.concat([pd.read_parquet(f, columns=["date", "symbol", *cols]) for f in files[k]], ignore_index=True)
        for col in cols:
            parts.append(s.groupby("date")[col].rank(pct=True).set_axis(pd.MultiIndex.from_frame(s[["date", "symbol"]])).rename(f"s{k}_{col}"))
    ens = pd.concat(parts, axis=1).mean(axis=1).rename("pred").reset_index()
    ens.attrs["seeds"] = use
    return ens


_IND = None


def industry_neutral(s: pd.DataFrame, lam: float) -> pd.DataFrame:
    """打分的截面秩 (−0.5 ~ 0.5) 减去 lam × 当日同行业均值。行业 = Barra CNE5S 32 类, 滞后一日 (SPEC.4.24)。"""
    global _IND
    if _IND is None:
        _IND = pd.read_parquet(OUT / "inputs" / "barra_hs300.parquet", columns=["date", "symbol", "industry"])
    df = s.merge(_IND, on=["date", "symbol"], how="left").dropna(subset=["pred", "industry"])
    y = df.groupby("date")["pred"].rank(pct=True) - 0.5
    df["pred"] = y - lam * y.groupby([df["date"], df["industry"]]).transform("mean")
    return df[["date", "symbol", "pred"]]


def score(name: str, seeds=None) -> pd.DataFrame:
    """返回 (date, symbol, pred)。轮次名在给定 seeds 或本机无集成文件时由逐种子预测现算。"""
    if "#ind" in name:
        base, _, lam = name.partition("#ind")
        return industry_neutral(score(base, seeds), int(lam) / 100)
    if name == "v3":
        w = pd.read_parquet(ROUNDS / "r2_lib" / "inputs" / "ai_factors" / "REMOTE_HY_SCORES_V3.parquet").dropna(how="all")
        s = w.stack().rename("pred").reset_index()
        s.columns = ["date", "symbol", "pred"]
        return s
    if name.startswith("s5:"):
        return pd.read_parquet(OUT / "scores" / f"{name[3:]}.parquet", columns=["date", "symbol", "pred"])
    rnd, cols = split_name(name)
    f = ROUNDS.joinpath(rnd, *SP) / "oos_ensemble.parquet"
    if seeds is None and cols == ["pred"] and f.exists() and not _own_round(rnd):
        return pd.read_parquet(f, columns=["date", "symbol", "pred"])
    return ensemble(rnd, seeds, cols)       # r5 各轮次一律由本机逐种子预测现算 (种子会陆续补, 不读可能过期的集成文件)


def daily_series(s: pd.DataFrame, start: str | None = None, end: str | None = None) -> pd.DataFrame:
    """逐日: 秩 IC (对 5 / 10 / 20 日收益)、头部 10% / 第 9 组 / 尾部 10% 的 5 日超额与头部 20 日超额 (相对当日成分等权)、当日只数。"""
    df = label_frame().merge(s, on=["date", "symbol"], how="left").dropna(subset=["ret", "pred"])
    if start:
        df = df[df["date"] >= start]
    if end:
        df = df[df["date"] <= end]
    if df.empty:
        return pd.DataFrame()
    g = df.groupby("date")
    r = pd.DataFrame({"p": g["pred"].rank(pct=True), "y": g["ret"].rank(pct=True), "date": df["date"], "ex": df["ret"] - g["ret"].transform("mean")})
    ic = r.groupby("date")[["p", "y"]].apply(lambda x: x["p"].corr(x["y"])).dropna()
    r["y10"], r["y20"] = g["ret_10d"].rank(pct=True), g["ret_20d"].rank(pct=True)
    r["ex20"] = df["ret_20d"] - g["ret_20d"].transform("mean")
    return pd.DataFrame({"ic": ic, "ic10": r.groupby("date")[["p", "y10"]].apply(lambda x: x["p"].corr(x["y10"])),
                         "ic20": r.groupby("date")[["p", "y20"]].apply(lambda x: x["p"].corr(x["y20"])),
                         "top20": r[r["p"] > 0.9].groupby("date")["ex20"].mean(),
                         "top": r[r["p"] > 0.9].groupby("date")["ex"].mean(),
                         "d9": r[(r["p"] > 0.8) & (r["p"] <= 0.9)].groupby("date")["ex"].mean(),
                         "bot": r[r["p"] <= 0.1].groupby("date")["ex"].mean(), "n": g.size()})


def daily_stats(s: pd.DataFrame, start: str | None = None, end: str | None = None) -> dict:
    t = daily_series(s, start, end)
    if t.empty:
        return {}
    k = 252 / 5
    return {"IC": t["ic"].mean(), "ICIR": t["ic"].mean() / t["ic"].std(), "头部": t["top"].mean() * k, "第9组": t["d9"].mean() * k,
            "尾部": t["bot"].mean() * k, "多空": (t["top"].mean() - t["bot"].mean()) * k, "只数": t["n"].mean(),
            "IC10": t["ic10"].mean(), "IC20": t["ic20"].mean(), "头部20": t["top20"].mean() * 252 / 20}


def bt_dir(name: str) -> Path:
    tag = {"v3": "fac_REMOTE_HY_SCORES_V3"}.get(name, name).replace(":", "_")
    return OUT / "bt" / "domains" / f"{tag}_from{BT_START.replace('-', '')}" / "hs300" / "g10"


def run_bt(name: str, seeds=None) -> Path:
    """本机回测。带 @ / # 的名字、指定种子的集成、以及所有 r5 轮次, 先落成 rounds/r5/scores/ 下的合成打分再按 s5:<名字> 回测;
    r5 轮次的回测目录按实际用到的种子命名 (种子补齐后不会读到旧结果)。"""
    base = name.partition("#")[0].partition("@")[0]
    if seeds is None and _own_round(base):
        seeds = score(name.partition("#")[0]).attrs.get("seeds")
    if "#" in name or (("@" in name or seeds is not None) and not name.startswith("s5:") and name not in ("v3", "r2")):
        tag = name.replace("s5:", "").replace("@", "_").replace("+", "_").replace("#", "_") + ("_s" + "".join(map(str, seeds)) if seeds is not None else "")
        f = OUT / "scores" / f"{tag}.parquet"
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            score(name, seeds).to_parquet(f, index=False)
        name = f"s5:{tag}"
    d = bt_dir(name)
    if not (d / "summary.parquet").exists():
        import backtest_r4
        backtest_r4.run({"v3": "fac_REMOTE_HY_SCORES_V3"}.get(name, name), "沪深300", BT_START, (10,), "r5")
    return d


def _ann(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.iloc[-1] / x.iloc[0]) ** (252 / max(len(x) - 1, 1)) - 1


def _from(x: pd.Series, start: str) -> pd.Series:
    k = max(int((x.index < pd.Timestamp(start)).sum()) - 1, 0)
    return x.iloc[k:]


def bt_stats(d: Path) -> dict:
    ln = pd.read_parquet(d / "long_nav.parquet")
    moved = ln["long_nav"].ne(1.0) | ln["benchmark_nav"].ne(1.0)
    ln = ln.iloc[max(ln.index.get_loc(moved.idxmax()) - 1, 0):]
    rel = ln["long_nav"] / ln["benchmark_nav"]
    out = {}
    for w, st in WINDOWS.items():
        x = _from(rel, st)
        if len(x) < 60:
            continue
        x = x / x.iloc[0]
        dr = x.pct_change().dropna()
        out[f"超额 {w}"] = _ann(x)
        out[f"回撤 {w}"] = float((x / x.cummax() - 1).min())
        out[f"信息比率 {w}"] = _ann(x) / (dr.std() * np.sqrt(252))
        out[f"多空 {w}"] = _ann(_from(ln["long_short_nav"], st))
    ic = pd.read_parquet(d / "ic_series.parquet").iloc[:, 0].dropna()
    out["月度 IC"] = ic.mean()
    gs = pd.read_parquet(d / "group_nav.parquet").loc[ln.index[0]:]
    g_ann = np.array([_ann(gs[c]) for c in gs.columns])
    out["十组"] = np.round(((1 + g_ann) / (1 + _ann(ln["benchmark_nav"])) - 1) * 100, 1).tolist()
    out["_rel"] = rel
    return out


def _target_label(rnd: str) -> str:
    """该版本主目标对应的收益列 (换了主目标周期的版本, 验证 IC 是对 10 / 20 日收益算的, 测试 IC 也要用同一周期才可比)。"""
    f = Path(__file__).resolve().parent / "r5_arms.json"
    h = (json.loads(f.read_text(encoding="utf-8")).get(rnd, {}) if f.exists() else {}).get("target_h")
    return {9: "ret_10d", 19: "ret_20d"}.get(h, "ret")


def _seed_test_ic(f: Path, label: str) -> float:
    df = label_frame()[["date", "symbol", label]].merge(pd.read_parquet(f, columns=["date", "symbol", "pred"]), on=["date", "symbol"]).dropna()
    r = df.groupby("date")[["pred", label]].rank()
    r["date"] = df["date"]
    return float(r.groupby("date")[["pred", label]].apply(lambda x: x["pred"].corr(x[label])).mean())


def stability(rnd: str, seeds=None) -> dict:
    """有训练日志 (stage2_s*.jsonl + *_diag.jsonl) 的端到端轮次: 稳定性门槛各项。"""
    rows, rnd = [], rnd.partition("@")[0].partition("#")[0]
    seeds = DEFAULT_SEEDS if seeds is None else seeds
    label = _target_label(rnd)
    for yd in sorted(ROUNDS.joinpath(rnd, "logs", "h05_l20", "style6").glob("Y20*")):
        for f in sorted(yd.glob("stage2_s?.jsonl")):
            k = int(f.stem[-1])
            if seeds is not None and k not in seeds:
                continue
            dg, sj = yd / f"stage2_s{k}_diag.jsonl", ROUNDS.joinpath(rnd, *SP) / yd.name / f"s{k}.json"
            if not (dg.exists() and sj.exists()):
                continue
            h = [json.loads(x) for x in f.read_text().splitlines()]
            d = [json.loads(x) for x in dg.read_text().splitlines()]
            if len(h) != len(d) or "val_alpha_rank_ic" not in d[0]:
                continue
            be = h[-1]["best_epoch"]
            ic = np.array([x["val_alpha_rank_ic"] for x in d])
            tot = np.array([x["train"][0] for x in h])
            te_ic = json.loads(sj.read_text())["rank_ic"] if label == "ret" else _seed_test_ic(sj.with_suffix(".parquet"), label)
            atr = np.array([x["train"][2] for x in h])
            rows.append({"轮数": len(h), "早停轮": be, "验证 IC": ic[be - 1], "测试 IC": te_ic,
                         "α 回升占比": float((np.diff(atr) > 0).mean()) if len(atr) > 1 else 0.0,
                         "回升占比": float((np.diff(tot) > 0).mean()) if len(tot) > 1 else 0.0,
                         "量化损失最大": max(x.get("val_vq", 0.0) for x in d), "IC 波动": float(np.diff(ic).std()) if len(ic) > 2 else 0.0,
                         "验证损失最低轮": int(np.argmin([x["val_l_alpha"] for x in d])) + 1,
                         "末轮训练 α 损失": h[-1]["train"][2], "末轮验证 α 损失": d[-1]["val_l_alpha"]})
    if not rows:
        return {}
    t = pd.DataFrame(rows)
    s = {"任务数": len(t), "早停轮中位数": t["早停轮"].median(), "训练总损失回升轮次占比": t["回升占比"].mean(), "验证量化损失最大值": t["量化损失最大"].mean(),
         "α 训练损失回升轮次占比": t["α 回升占比"].mean(), "验证 IC(早停轮)": t["验证 IC"].mean(), "单种子测试 IC": t["测试 IC"].mean(), "验证减测试 IC": (t["验证 IC"] - t["测试 IC"]).mean(),
         "验证 IC 逐轮波动": t["IC 波动"].mean(), "验证损失最低轮(中位)": t["验证损失最低轮"].median(),
         "末轮训练 α 损失": t["末轮训练 α 损失"].mean(), "末轮验证 α 损失": t["末轮验证 α 损失"].mean()}
    fails = [k for k, lim in GATES.items() if k != "早停轮中位数(下限)" and s[k] > lim]
    if s["早停轮中位数"] < GATES["早停轮中位数(下限)"]:
        fails.append("早停轮中位数")
    s["门槛"] = "通过" if not fails else "未过: " + "、".join(fails)
    return s


def cmd_report(a) -> int:
    names = list(dict.fromkeys([*a.names, *([] if a.no_bench else BENCH)]))
    rows, st_rows = [], []
    for n in names:
        seeds = a.seeds if n in a.names and not n.startswith("s5:") and n not in ("v3", "r2") else None
        s = score(n, seeds)
        if n not in ("v3", "r2") and not n.startswith("s5:") and "@" not in n and seeds is None \
                and not (ROUNDS.joinpath(n, *SP) / "oos_ensemble.parquet").exists():
            s.to_parquet(ROUNDS.joinpath(n, *SP) / "oos_ensemble.parquet", index=False)      # 全部种子的集成落盘, 供回测读取
        row = {"打分": n + (f" [种子 {','.join(map(str, s.attrs.get('seeds', [])))}]" if s.attrs.get("seeds") else "")}
        for w, st in WINDOWS.items():
            d = daily_stats(s, st)
            row.update({f"IC {w}": d.get("IC"), f"ICIR {w}": d.get("ICIR"), f"头部 {w}": d.get("头部"), f"尾部 {w}": d.get("尾部"),
                        f"IC20 {w}": d.get("IC20"), f"头部20 {w}": d.get("头部20")})
        if not a.no_bt:
            b = bt_stats(run_bt(n, seeds))
            row.update({k: v for k, v in b.items() if not k.startswith("_") and k != "十组"})
            row["十组 (2018 起, 相对等权 %)"] = b["十组"]
        rows.append(row)
        if n not in ("v3", "r2") and not n.startswith("s5:"):
            sb = stability(n, a.seeds if n in a.names else None)
            if sb:
                st_rows.append({"轮次": n, **sb})
    t = pd.DataFrame(rows)
    pd.set_option("display.width", 320)
    pd.set_option("display.max_columns", 60)
    pd.set_option("display.max_colwidth", 80)
    c1 = ["打分"] + [c for c in t.columns if c.startswith(("IC ", "ICIR ", "头部 ", "尾部 ", "IC20 ", "头部20 "))]
    print("== 逐日 (沪深300; IC / 头部 / 尾部 对 5 日收益, IC20 / 头部20 对 20 日收益; 头部 / 尾部 = 前后 10% 的超额年化)")
    print(t[c1].round(3).to_string(index=False))
    c2 = ["打分"] + [c for c in t.columns if c.startswith(("超额 ", "多空 ", "回撤 ", "信息比率 ")) or c == "月度 IC"]
    if len(c2) > 1:
        print("== 本机按月调仓回测 (前 10% 相对域内等权, 已扣费)")
        print(t[c2].round(3).to_string(index=False))
        print(t[["打分", "十组 (2018 起, 相对等权 %)"]].to_string(index=False))
    if st_rows:
        print("== 稳定性门槛")
        print(pd.DataFrame(st_rows).round(4).T.to_string())
    if a.tag:
        (OUT / "report").mkdir(parents=True, exist_ok=True)
        t.to_csv(OUT / "report" / f"{a.tag}_scores.csv", index=False, encoding="utf-8")
        if st_rows:
            pd.DataFrame(st_rows).to_csv(OUT / "report" / f"{a.tag}_stability.csv", index=False, encoding="utf-8")
    return 0


def cmd_combine(a) -> int:
    parts = []
    for n in a.names:
        s = score(n, a.seeds if not n.startswith("s5:") and n not in ("v3", "r2") else None)
        s["r"] = s.groupby("date")["pred"].rank(pct=True)
        parts.append(s.set_index(["date", "symbol"])["r"].rename(n))
    w = pd.concat(parts, axis=1)
    if a.intersect:
        w = w.dropna()
    ens = w.mean(axis=1).rename("pred").reset_index()
    (OUT / "scores").mkdir(parents=True, exist_ok=True)
    ens.to_parquet(OUT / "scores" / f"{a.new}.parquet", index=False)
    c = w.groupby(level="date").corr(method="spearman") if len(a.names) <= 4 else None
    print(f"合成 {a.new}: {len(ens)} 行, {ens['date'].min().date()} ~ {ens['date'].max().date()}")
    if c is not None:
        print("各路打分的日均截面秩相关:")
        print(c.groupby(level=1).mean().round(3).to_string())
    return 0


def cmd_pairs(a) -> int:
    lab = label_frame()
    rows = []
    for rnd in (a.a, a.b):
        for k, files in seed_files(rnd, a.seeds).items():
            for f in files:
                s = pd.read_parquet(f, columns=["date", "symbol", "pred"])
                d = daily_stats(s)
                rows.append({"轮次": rnd, "年": int(f.parent.name[1:]), "种子": k, "IC": d["IC"], "头部": d["头部"], "多空": d["多空"]})
    t = pd.DataFrame(rows)
    p = t.pivot_table(index=["年", "种子"], columns="轮次", values=["IC", "头部", "多空"]).dropna()
    out = []
    for m in ("IC", "头部", "多空"):
        dlt = p[(m, a.b)] - p[(m, a.a)]
        out.append({"指标": m, a.a: p[(m, a.a)].mean(), a.b: p[(m, a.b)].mean(), "差 (B − A)": dlt.mean(),
                    "配对 t": dlt.mean() / dlt.std(ddof=1) * np.sqrt(len(dlt)), "B 占优比例": (dlt > 0).mean(), "配对数": len(dlt)})
    pd.set_option("display.width", 220)
    print(pd.DataFrame(out).round(4).to_string(index=False))
    by = (p["IC"][a.b] - p["IC"][a.a]).groupby(level="年").mean()
    print("逐年 IC 差 (B − A):", by.round(3).to_dict())
    return 0


def phase_stats(s: pd.DataFrame, start: str = BT_START, step: int = 20, fee: float = 0.0015) -> dict:
    """全相位的 "每 step 日调仓、持有前 10%" 检验。收益用 ret_20d (C_{t+20}/C_{t+1} − 1, 即 T 日出信号、T+1 收盘成交、持有到 T+20 收盘);
    基准 = 当日成分 (有打分且有收益) 等权; 换手 = 新进股票占比, 费用 = 换手 × 2 × 单边千 1.5 (首期按全额买入)。"""
    df = label_frame()[["date", "symbol", "ret_20d"]].merge(s, on=["date", "symbol"]).dropna()
    df = df[df["date"] >= start]
    days = np.sort(df["date"].unique())
    g = {d: x for d, x in df.groupby("date")}
    out, turn = [], []
    irs, mdds = [], []
    for k in range(step):
        rel, prev, xs = 1.0, None, []
        picks = days[k::step]
        for d in picks:
            x = g[d]
            n = max(int(round(len(x) * 0.1)), 1)
            top = x.nlargest(n, "pred")
            cur = set(top["symbol"])
            to = 1.0 if prev is None else 1 - len(cur & prev) / len(cur)
            turn.append(to)
            xs.append((1 + top["ret_20d"].mean() - to * 2 * fee) / (1 + x["ret_20d"].mean()) - 1)
            rel *= 1 + xs[-1]
            prev = cur
        out.append(rel ** (252 / (step * len(picks))) - 1)
        xs = np.array(xs)
        nav = np.cumprod(1 + xs)
        irs.append(xs.mean() / xs.std() * np.sqrt(252 / step))            # 每期 (20 日) 超额的均值 ÷ 标准差, 年化
        mdds.append(float((nav / np.maximum.accumulate(nav) - 1).min()))    # 相对净值 (每期一个点) 的最大回撤
    out = np.array(out)
    return {"均值": out.mean(), "最差相位": out.min(), "最好相位": out.max(), "相位间标准差": out.std(ddof=1), "平均换手": float(np.mean(turn)),
            "相位": [round(float(v) * 100, 1) for v in out], "_超额": out, "_信息比率": np.array(irs), "_回撤": np.array(mdds)}


def cmd_phases(a) -> int:
    rows = []
    for n in a.names:
        sd = a.seeds if not n.startswith("s5:") and n not in ("v3", "r2") else None
        for w, st in WINDOWS.items():
            if w != "2018 起" and not a.all_windows:
                continue
            r = phase_stats(score(n, sd), st)
            rows.append({"打分": n, "窗口": w, **{k: v for k, v in r.items() if k != "相位" and not k.startswith("_")}, "各相位 (%)": r["相位"]})
    t = pd.DataFrame(rows)
    pd.set_option("display.width", 330)
    pd.set_option("display.max_colwidth", 140)
    print(t.round(4).to_string(index=False))
    if a.tag:
        (OUT / "report").mkdir(parents=True, exist_ok=True)
        t.to_csv(OUT / "report" / f"{a.tag}_phases.csv", index=False, encoding="utf-8")
    return 0


def cmd_versus(a) -> int:
    """r5b (SPEC.4.24): 多头超额 / 超额稳定性 / 回撤 三项, 标准月度回测与全相位并列, 逐相位与基准比。"""
    rows = []
    for st_name, st in WINDOWS.items():
        if st_name != "2018 起" and not a.all_windows:
            continue
        b = phase_stats(score(a.base), st)
        for n in [a.base, *[x for x in a.names if x != a.base]]:
            sd = a.seeds if not n.startswith("s5:") and n.partition("#")[0] not in ("v3", "r2") else None
            r = b if n == a.base else phase_stats(score(n, sd), st)
            row = {"打分": n, "窗口": st_name, "全相位 超额": r["均值"], "全相位 信息比率": r["_信息比率"].mean(), "全相位 回撤": r["_回撤"].mean(),
                   "最差相位 超额": r["最差相位"], "最差相位 回撤": r["_回撤"].min(),
                   "占优相位 (超额/信息比率/回撤)": "—" if n == a.base else
                   f"{int((r['_超额'] > b['_超额']).sum())}/{int((r['_信息比率'] > b['_信息比率']).sum())}/{int((r['_回撤'] > b['_回撤']).sum())}"}
            if not a.no_bt:
                t = bt_stats(run_bt(n, sd))
                row.update({"标准回测 超额": t.get(f"超额 {st_name}"), "标准回测 信息比率": t.get(f"信息比率 {st_name}"), "标准回测 回撤": t.get(f"回撤 {st_name}")})
            rows.append(row)
    t = pd.DataFrame(rows)
    pd.set_option("display.width", 330)
    pd.set_option("display.max_columns", 40)
    print(t.round(3).to_string(index=False))
    if a.tag:
        (OUT / "report").mkdir(parents=True, exist_ok=True)
        t.to_csv(OUT / "report" / f"{a.tag}_versus.csv", index=False, encoding="utf-8")
    return 0


def cmd_screen(a) -> int:
    """筛选表 (SPEC.4.23 筛选流程): 同一组种子的集成, 全期 (2016 起) 与 2018 起的逐日指标; 与基准的差按月聚合后算 t (逐日值因 5 日收益重叠而自相关)。"""
    def one(n):
        sd = a.seeds if not n.startswith("s5:") and n not in ("v3", "r2") else None
        return daily_series(score(n, sd))
    base = one(a.base)
    k, rows = 252 / 5, []
    for n in [a.base, *a.names]:
        t = base if n == a.base else one(n)
        j = t.join(base, rsuffix="_b", how="inner")
        row = {"版本": n, "IC 全期": t["ic"].mean(), "ICIR": t["ic"].mean() / t["ic"].std(), "头部": t["top"].mean() * k, "尾部": t["bot"].mean() * k,
               "IC20": t["ic20"].mean(), "头部20": t["top20"].mean() * 252 / 20,
               "IC 2018 起": t.loc["2018":, "ic"].mean(), "头部 2018 起": t.loc["2018":, "top"].mean() * k,
               "IC20 2018 起": t.loc["2018":, "ic20"].mean(), "头部20 2018 起": t.loc["2018":, "top20"].mean() * 252 / 20}
        if a.bt:
            sd = a.seeds if not n.startswith("s5:") and n not in ("v3", "r2") else None
            b = bt_stats(run_bt(n, sd))
            row.update({"回测超额 2018 起": b["超额 2018 起"], "信息比率": b["信息比率 2018 起"], "回撤": b["回撤 2018 起"], "月度 IC": b["月度 IC"]})
        if n != a.base:
            for m, lab, mul in (("ic", "IC", 1.0), ("top", "头部", k), ("ic20", "IC20", 1.0), ("top20", "头部20", 252 / 20)):
                d = (j[m] - j[f"{m}_b"]).groupby(j.index.to_period("M")).mean()
                row[f"{lab}差"] = d.mean() * mul
                row[f"{lab}差 t"] = d.mean() / d.std(ddof=1) * np.sqrt(len(d))
            dy = (j["ic"] - j["ic_b"]).groupby(j.index.year).mean()
            row["IC 占优年数"] = f"{int((dy > 0).sum())}/{len(dy)}"
        sb = stability(n, a.seeds) if not n.startswith("s5:") and n not in ("v3", "r2") else {}
        row.update({"早停轮": sb.get("早停轮中位数"), "验证−测试": sb.get("验证减测试 IC"), "回升占比": sb.get("训练总损失回升轮次占比"),
                    "α 回升占比": sb.get("α 训练损失回升轮次占比"), "量化损失": sb.get("验证量化损失最大值"),
                    "IC 波动": sb.get("验证 IC 逐轮波动"), "任务": sb.get("任务数"), "门槛": sb.get("门槛")})
        rows.append(row)
    t = pd.DataFrame(rows)
    pd.set_option("display.width", 330)
    pd.set_option("display.max_columns", 60)
    print(t.round(4).to_string(index=False))
    if a.tag:
        (OUT / "report").mkdir(parents=True, exist_ok=True)
        t.to_csv(OUT / "report" / f"{a.tag}_screen.csv", index=False, encoding="utf-8")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("report")
    p.add_argument("names", nargs="*")
    p.add_argument("--seeds", type=int, nargs="+", default=None, help="只用这些种子 (筛选阶段); 给了则不落盘集成、不回测")
    p.add_argument("--no-bt", action="store_true")
    p.add_argument("--no-bench", action="store_true")
    p.add_argument("--tag", default=None, help="把表存到 rounds/r5/report/<tag>_*.csv")
    p = sub.add_parser("combine")
    p.add_argument("new")
    p.add_argument("names", nargs="+")
    p.add_argument("--intersect", action="store_true", help="只保留各路都有打分的 (日期, 股票)")
    p.add_argument("--seeds", type=int, nargs="+", default=None, help="轮次只用这些种子 (筛选阶段)")
    p = sub.add_parser("versus")
    p.add_argument("names", nargs="+")
    p.add_argument("--base", default="r2")
    p.add_argument("--seeds", type=int, nargs="+", default=None)
    p.add_argument("--no-bt", action="store_true")
    p.add_argument("--all-windows", action="store_true")
    p.add_argument("--tag", default=None)
    p = sub.add_parser("phases")
    p.add_argument("names", nargs="+")
    p.add_argument("--seeds", type=int, nargs="+", default=None)
    p.add_argument("--all-windows", action="store_true")
    p.add_argument("--tag", default=None)
    p = sub.add_parser("screen")
    p.add_argument("base")
    p.add_argument("names", nargs="*")
    p.add_argument("--seeds", type=int, nargs="+", default=None)
    p.add_argument("--bt", action="store_true", help="同时跑本机回测 (每个版本约 1 分钟)")
    p.add_argument("--tag", default=None)
    p = sub.add_parser("pairs")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--seeds", type=int, nargs="+", default=None)
    a = ap.parse_args(argv)
    return {"report": cmd_report, "combine": cmd_combine, "pairs": cmd_pairs, "screen": cmd_screen, "phases": cmd_phases, "versus": cmd_versus}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
