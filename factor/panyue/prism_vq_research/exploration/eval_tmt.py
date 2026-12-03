"""SPEC.4.37: 三集等权在 TMT (科技域) 上 —— 三版域内重训后的评价 (本机)。

线 (打分落 rounds/r5/scores/tmt_*.parquet, 都截到 [START, END]):
  三集等权       tmt_d / tmt_m30 / tmt_w5 三版各自 5 种子集成 → 截面百分位等权平均 (同 SPEC.8.39)
  日线 / 30 分钟线 / 周线   三版各自的 5 种子集成
  参照           PRISM-VQ 主复现 (R2) 的科技域内训练版: 有延伸版 r3_tech_e (另一分支会话补到 12 月) 就用它, 否则用 r3_tech (SPEC.4.12, 只到 2026-08-17)
回测: backtest_r4 (域 "科技", 起点 START, 10 组), 基准 = 域内等权; 前 10% = 第 10 组, 前 30 只 = 引擎的 top30 多头。
全相位与逐日指标的未来收益取自科技域训练包 tmt_px 的标签 (C_{t+h}/C_{t+1} − 1), 基准 = 当日有打分且有收益的股票等权。

在 AQH 根目录运行 (PYTHONPATH=项目根):
  python factor/panyue/prism_vq_research/exploration/eval_tmt.py scores   # 落打分 + 两两截面秩相关
  python .../eval_tmt.py bt        # 科技域标准月度回测 (已有则跳过)
  python .../eval_tmt.py stats     # 前 10% / 前 30 只: 标准回测 / 全相位 / 逐日指标 / 逐月差 (对三集等权) / 逐年 → rounds/r5/report/tmt_*.csv
  python .../eval_tmt.py plot      # → rounds/r5/report/tmt_overview.png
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

START, END = "2018-01-01", "2026-12-01"
WINDOWS = {"2018起": "2018-01-01", "2020起": "2020-01-01", "2021起": "2021-01-01", "2024起": "2024-01-01", "2026起": "2026-01-01"}
SC, REP = E.OUT / "scores", E.OUT / "report"
SEEDS = (0, 1, 2, 3, 4)
SRC = {"d": "tmt_d", "m": "tmt_m30", "w": "tmt_w5"}
LINES = {"ew": ("三集等权", "tmt_ew3"), "d": ("日线", "tmt_d_ens"), "m": ("30 分钟线", "tmt_m30_ens"),
         "w": ("周线", "tmt_w5_ens"), "ref": ("参照: 主复现科技域版", "tmt_ref_r3tech")}
_REF_E = E.ROUNDS / "r3_tech_e" / E.SP[0] / E.SP[1] / E.SP[2] / "oos_ensemble.parquet"
_REF_O = E.ROUNDS / "r3_tech" / E.SP[0] / E.SP[1] / E.SP[2] / "oos_ensemble.parquet"
_REF_SHARED = SC / "tmt_r2e.parquet"                 # 另一分支会话 (SPEC.4.41) 已落的延伸版打分与回测: 只读, 不重写不重跑
if _REF_SHARED.exists():
    LINES["ref"] = ("参照: 主复现科技域版", "tmt_r2e")
elif _REF_E.exists():                                # 延伸版另起打分与回测目录, 不复用只到 8 月的旧回测
    LINES["ref"] = ("参照: 主复现科技域版 (延伸)", "tmt_ref_r3tech_e")


def ref_end() -> pd.Timestamp:
    """参照线的末日 (打分文件里的最后一天, 不超过 END): 延伸版到 12 月, 原版到 2026-08-17。"""
    f = SC / f"{LINES['ref'][1]}.parquet"
    last = pd.read_parquet(f, columns=["date"])["date"].max() if f.exists() else pd.Timestamp("2026-08-17")
    return min(pd.Timestamp(last), pd.Timestamp(END))
COLORS = {"ew": "#1f3a5f", "d": "#2a78d6", "m": "#1baf7a", "w": "#eda100", "ref": "#9aa3ad"}
FEE, N_TOP, STEP = 0.0015, 30, 20
PACK = E.ROUNDS / "tmt_px" / "cache" / "pack"


def _cut(s: pd.DataFrame) -> pd.DataFrame:
    return s[(s["date"] >= pd.Timestamp(START)) & (s["date"] <= pd.Timestamp(END))].reset_index(drop=True)


def _rank(s: pd.DataFrame) -> pd.Series:
    return s.groupby("date")["pred"].rank(pct=True).set_axis(pd.MultiIndex.from_frame(s[["date", "symbol"]]))


def cmd_scores(_a) -> None:
    ens = {}
    for k, rnd in SRC.items():
        e = E.ensemble(rnd, SEEDS)
        assert e.attrs["seeds"] == list(SEEDS), (rnd, e.attrs)
        yrs = sorted(e["date"].dt.year.unique())
        assert yrs == list(range(2016, 2027)), f"{rnd} 模型年不全: {yrs}"
        ens[k] = _cut(e)
    w = pd.concat([_rank(e).rename(k) for k, e in ens.items()], axis=1)
    miss = w.isna().any(axis=1)
    assert not miss.any(), f"三版在 [{START}, {END}] 内覆盖不一致 ({int(miss.sum())} 行)"
    out = {"ew": w.mean(axis=1).rename("pred").reset_index(), **ens}
    if LINES["ref"][1] == "tmt_r2e":
        out["ref"] = pd.read_parquet(_REF_SHARED, columns=["date", "symbol", "pred"])     # 只读, 不写回
        print(f"参照线来自 {_REF_SHARED.relative_to(E.ROUNDS)} (另一分支会话已落盘)")
    else:
        src = _REF_E if _REF_E.exists() else _REF_O
        ref = pd.read_parquet(src, columns=["date", "symbol", "pred"])
        out["ref"] = _cut(ref)
        print(f"参照线来自 {src.relative_to(E.ROUNDS)}")
    for k, s in out.items():
        if LINES[k][1] != "tmt_r2e":
            s.to_parquet(SC / f"{LINES[k][1]}.parquet", index=False)
        print(f"{LINES[k][0]}: {len(s)} 行, {s['date'].min().date()} ~ {s['date'].max().date()}, 日均 {s.groupby('date').size().mean():.0f} 只")
    rk = pd.concat([_rank(out[k]).rename(k) for k in ("ew", "d", "m", "w")], axis=1).dropna()
    rows = []
    for a, b in (("d", "m"), ("d", "w"), ("m", "w"), ("ew", "d")):
        cc = rk.groupby(level="date").apply(lambda g: g[a].corr(g[b]))
        rows.append({"组合": f"{LINES[a][0]} × {LINES[b][0]}", "全期": cc.mean(), **{str(y): v for y, v in cc.groupby(cc.index.year).mean().items()}})
    t = pd.DataFrame(rows)
    t.to_csv(REP / "tmt_rankcorr.csv", index=False, encoding="utf-8")
    print(t.round(3).to_string(index=False))


def _bt_dir(k: str) -> Path:
    return E.OUT / "bt" / "domains" / f"s5_{LINES[k][1]}_from{START.replace('-', '')}" / "tech" / "g10"


def cmd_bt(_a) -> None:
    import backtest_r4
    for k in LINES:
        if not (_bt_dir(k) / "summary.parquet").exists():
            backtest_r4.run(f"s5:{LINES[k][1]}", "科技", START, (10,), "r5")
        print(LINES[k][0], "→", _bt_dir(k).relative_to(E.OUT), flush=True)


def _rel(k: str, kind: str) -> pd.Series:
    """kind: top10 = 第 10 组相对域内等权; top30 = 前 30 只相对域内等权。"""
    ln = pd.read_parquet(_bt_dir(k) / "long_nav.parquet")
    long, bench = (ln["long_nav"], ln["benchmark_nav"]) if kind == "top10" else (ln["top30_long_nav"], ln["top30_benchmark_nav"])
    moved = long.ne(1.0) | bench.ne(1.0)
    ln = ln.iloc[max(ln.index.get_loc(moved.idxmax()) - 1, 0):]
    long, bench = (ln["long_nav"], ln["benchmark_nav"]) if kind == "top10" else (ln["top30_long_nav"], ln["top30_benchmark_nav"])
    rel = long / bench
    return rel[rel.index <= pd.Timestamp(END)]


def _monthly(x: pd.Series) -> pd.Series:
    return x.resample("ME").last().pct_change().dropna()


def _t(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.mean() / x.std(ddof=1) * np.sqrt(len(x))) if len(x) > 2 else np.nan


# ── 科技域的未来收益 (训练包 tmt_px 标签): 供全相位与逐日指标, 接到 eval_r5 的 label_frame ──
def tmt_labels() -> pd.DataFrame:
    meta = json.loads((PACK / "meta.json").read_text(encoding="utf-8"))
    dates, syms = pd.to_datetime(meta["dates"]), meta["symbols"]
    i0 = int(dates.searchsorted(pd.Timestamp("2015-12-01")))      # 覆盖模型年 2016 起的测试期 (收敛体检要算各年测试 IC)
    lab = np.load(PACK / "labels.npy", mmap_mode="r")
    parts = {}
    for name, h in (("ret", 4), ("ret_10d", 9), ("ret_20d", 19)):          # labels[..., h] = C_{t+h+1}/C_{t+1} − 1
        parts[name] = pd.DataFrame(np.asarray(lab[i0:, :, h]), index=dates[i0:], columns=syms).stack(future_stack=True)
    df = pd.DataFrame(parts).dropna(subset=["ret"])
    df.index.names = ["date", "symbol"]
    return df.reset_index()


def _use_tmt_labels() -> None:
    if E._LABEL is None or "tmt" not in E._LABEL.attrs:
        E._LABEL = tmt_labels()
        E._LABEL.attrs["tmt"] = True


def phase_top30(s: pd.DataFrame, start: str) -> dict:
    """全相位 (前 30 只): 每 20 个交易日调仓、持有前 30 只等权, 收益 C_{t+20}/C_{t+1} − 1, 基准 = 当日有打分且有收益的股票等权; 换手费用同 eval_r5.phase_stats。"""
    df = E.label_frame()[["date", "symbol", "ret_20d"]].merge(s, on=["date", "symbol"]).dropna()
    df = df[df["date"] >= start]
    days = np.sort(df["date"].unique())
    g = {d: x for d, x in df.groupby("date")}
    out, irs, mdds = [], [], []
    for k in range(STEP):
        prev, xs = None, []
        picks = days[k::STEP]
        for d in picks:
            x = g[d]
            top = x.nlargest(N_TOP, "pred")
            cur = set(top["symbol"])
            to = 1.0 if prev is None else 1 - len(cur & prev) / len(cur)
            xs.append((1 + top["ret_20d"].mean() - to * 2 * FEE) / (1 + x["ret_20d"].mean()) - 1)
            prev = cur
        xs = np.array(xs)
        nav = np.cumprod(1 + xs)
        out.append(nav[-1] ** (252 / (STEP * len(picks))) - 1)
        irs.append(xs.mean() / xs.std() * np.sqrt(252 / STEP))
        mdds.append(float((nav / np.maximum.accumulate(nav) - 1).min()))
    return {"_超额": np.array(out), "_信息比率": np.array(irs), "_回撤": np.array(mdds)}


def cmd_stats(_a) -> None:
    _use_tmt_labels()
    scores = {k: E.score(f"s5:{LINES[k][1]}") for k in LINES}
    rows, drows = [], []
    for kind, lab in (("top10", "前 10%"), ("top30", "前 30 只")):
        for w, st in WINDOWS.items():
            base = E._from(_rel("ew", kind), st)
            base_m = _monthly(base / base.iloc[0])
            bph = E.phase_stats(scores["ew"], st) if kind == "top10" else phase_top30(scores["ew"], st)
            for k in LINES:
                if k == "ref" and pd.Timestamp(st) >= ref_end() - pd.Timedelta(days=180):
                    continue
                rel = E._from(_rel(k, kind), st)
                if k == "ref":
                    rel = rel[rel.index <= ref_end()]
                rel = rel / rel.iloc[0]
                dr = rel.pct_change().dropna()
                m = _monthly(rel)
                d = (m - base_m).dropna()
                s = scores[k][scores[k]["date"] <= ref_end()] if k == "ref" else scores[k]
                ph = bph if k == "ew" else (E.phase_stats(s, st) if kind == "top10" else phase_top30(s, st))
                row = {"口径": lab, "打分": LINES[k][0], "窗口": w,
                       "标准回测 超额": E._ann(rel), "标准回测 信息比率": E._ann(rel) / (dr.std() * np.sqrt(252)),
                       "标准回测 相对回撤": float((rel / rel.cummax() - 1).min()), "跟踪波动 (逐月)": m.std(ddof=1) * np.sqrt(12),
                       "逐月差均值 (对三集等权, 个点)": d.mean() * 100 if k != "ew" else np.nan, "逐月差 t": _t(d) if k != "ew" else np.nan,
                       "全相位 超额": float(np.mean(ph["_超额"])), "全相位 信息比率": float(np.mean(ph["_信息比率"])), "全相位 回撤": float(np.mean(ph["_回撤"])),
                       "占优相位 (超额/信息比率/回撤, 对三集等权)": "—" if k == "ew" else
                       f"{int((ph['_超额'] > bph['_超额']).sum())}/{int((ph['_信息比率'] > bph['_信息比率']).sum())}/{int((ph['_回撤'] > bph['_回撤']).sum())}"}
                if kind == "top10":
                    ds = E.daily_stats(s, st, END)
                    row.update({"5日IC": ds["IC"], "20日IC": ds["IC20"], "头部5日超额(年化)": ds["头部"], "头部20日超额(年化)": ds["头部20"]})
                rows.append(row)
    t = pd.DataFrame(rows)
    t.to_csv(REP / "tmt_versus.csv", index=False, encoding="utf-8")
    yrows = []
    for kind, lab in (("top10", "前 10%"), ("top30", "前 30 只")):
        for k in LINES:
            rel = _rel(k, kind)
            if k == "ref":
                rel = rel[rel.index <= ref_end()]
            ye = pd.concat([rel.iloc[:1], rel.resample("YE").last()])
            yrows.append({"口径": lab, "打分": LINES[k][0], **{str(i.year): v for i, v in ye.pct_change().dropna().items()}})
    yt = pd.DataFrame(yrows)
    yt.to_csv(REP / "tmt_yearly.csv", index=False, encoding="utf-8")
    pd.set_option("display.width", 400)
    pd.set_option("display.max_columns", 40)
    for x in (t, yt):
        print(x.round(3).to_string(index=False))


# ── 训练收敛体检 (用户 2026-12-03: 数据集变了, 要看损失收敛是否正常, 防过拟合 / 欠拟合 / 过抖) ──
PAIR = {"tmt_d": "r5_n_fd2_h20eq", "tmt_w5": "r8_w5", "tmt_m30": "r7_m30"}      # 科技域版本 → 沪深300 同设定版本
MAX_EP = 40


def task_rows(rnd: str) -> pd.DataFrame:
    """逐任务 (模型年 × 种子) 的收敛指标; 含尚在训练的任务 (按已有轮次算, 测试 IC 留空)。定义与 eval_r5.stability 一致, 另加过拟合 / 欠拟合的辅助项。"""
    rows = []
    for yd in sorted(E.ROUNDS.joinpath(rnd, "logs", "h05_l20", "style6").glob("Y20*")):
        for f in sorted(yd.glob("stage2_s?.jsonl")):
            k = int(f.stem[-1])
            dg = yd / f"stage2_s{k}_diag.jsonl"
            if not dg.exists():
                continue
            h = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
            d = [json.loads(x) for x in dg.read_text().splitlines() if x.strip()]
            n = min(len(h), len(d))
            if n < 2:
                continue
            h, d = h[:n], d[:n]
            sj = E.ROUNDS.joinpath(rnd, *E.SP) / yd.name / f"s{k}.json"
            done = sj.exists()
            be = json.loads(sj.read_text())["best_epoch"] if done else h[-1]["best_epoch"]
            ic = np.array([x["val_alpha_rank_ic"] for x in d])
            tot, atr = np.array([x["train"][0] for x in h]), np.array([x["train"][2] for x in h])
            vla = np.array([x["val_l_alpha"] for x in d])
            te = E._seed_test_ic(sj.with_suffix(".parquet"), "ret_20d") if done else np.nan
            rows.append({"版本": rnd, "模型年": int(yd.name[1:]), "种子": k, "完成": done, "轮数": n, "早停轮": be,
                         "训练总损失回升占比": float((np.diff(tot) > 0).mean()), "α训练损失回升占比": float((np.diff(atr) > 0).mean()),
                         # 明显回升: 升幅超过上一轮的 0.2% (平台期千分之几的小起伏不算抖)
                         "训练总损失明显回升占比": float((np.diff(tot) > 0.002 * np.abs(tot[:-1])).mean()),
                         "α训练损失明显回升占比": float((np.diff(atr) > 0.002 * np.abs(atr[:-1])).mean()),
                         "验证IC逐轮波动": float(np.diff(ic).std()) if n > 2 else np.nan, "验证量化损失最大": max(x.get("val_vq", 0.0) for x in d),
                         "早停轮验证量化损失": float(d[be - 1].get("val_vq", 0.0)),
                         "验证IC(早停轮)": float(ic[be - 1]), "测试IC(20日)": te, "验证减测试IC": float(ic[be - 1]) - te if done else np.nan,
                         "早停后验证IC回落": float(ic[be - 1] - ic[be:].mean()) if n > be else 0.0,
                         "训练α损失降幅(首轮→早停轮)": float(atr[0] - atr[be - 1]), "早停轮验证α损失减训练α损失": float(vla[be - 1] - atr[be - 1]),
                         "末轮验证α损失减训练α损失": float(vla[-1] - atr[-1]), "顶到轮数上限": bool(done and be >= MAX_EP - 2)})
    return pd.DataFrame(rows)


def task_flags(t: pd.DataFrame, b: pd.DataFrame) -> list[tuple[str, str]]:
    """逐任务异常 (相对沪深300 同版本全部任务的分布, 且不宽于 SPEC.4.23 门槛): 返回 [(任务, 说明)]。"""
    q = lambda c, p: float(b[c].quantile(p)) if len(b) else np.nan          # noqa: E731
    out = []
    for _, r in t.iterrows():
        tid = f"{r['版本']} Y{r['模型年']} s{r['种子']}"
        if r["完成"]:
            if r["早停轮"] >= MAX_EP - 2:
                out.append((tid, f"欠拟合: 早停轮 {r['早停轮']} 顶到上限 {MAX_EP}"))
            if r["训练α损失降幅(首轮→早停轮)"] < 0.5 * q("训练α损失降幅(首轮→早停轮)", 0.1):
                out.append((tid, f"欠拟合: 训练 α 损失只降了 {r['训练α损失降幅(首轮→早停轮)']:.4f} (沪深300 第 10 百分位 {q('训练α损失降幅(首轮→早停轮)', 0.1):.4f})"))
            lim = max(E.GATES["验证减测试 IC"], q("验证减测试IC", 0.9))
            if r["验证减测试IC"] > lim:
                out.append((tid, f"过拟合: 验证减测试 IC {r['验证减测试IC']:.4f} > {lim:.4f}"))
            lim = 1.5 * q("早停后验证IC回落", 0.9)
            if r["轮数"] >= r["早停轮"] + 5 and r["早停后验证IC回落"] > lim:
                out.append((tid, f"过拟合: 早停后验证 IC 回落 {r['早停后验证IC回落']:.4f} > {lim:.4f}"))
            lim = max(0.1, q("早停轮验证量化损失", 0.9))
            if r["早停轮验证量化损失"] > lim:
                out.append((tid, f"码本: 早停轮验证量化损失 {r['早停轮验证量化损失']:.4f} > {lim:.4f}"))
        if r["轮数"] >= 10 or r["完成"]:
            lim = max(E.GATES["训练总损失回升轮次占比"], q("α训练损失明显回升占比", 0.9))
            if r["α训练损失明显回升占比"] > lim:
                out.append((tid, f"过抖: α 训练损失明显回升轮次占比 {r['α训练损失明显回升占比']:.3f} > {lim:.3f}"))
            lim = max(E.GATES["训练总损失回升轮次占比"], q("训练总损失明显回升占比", 0.9))
            if r["训练总损失明显回升占比"] > lim:
                out.append((tid, f"总损失抖动 (含码本与辅助头): 明显回升轮次占比 {r['训练总损失明显回升占比']:.3f} > {lim:.3f}"))
            lim = max(E.GATES["验证 IC 逐轮波动"], q("验证IC逐轮波动", 0.9))
            if r["验证IC逐轮波动"] > lim:
                out.append((tid, f"过抖: 验证 IC 逐轮波动 {r['验证IC逐轮波动']:.4f} > {lim:.4f}"))
    done = t[t["完成"]]
    if len(done) >= 10 and done["早停轮"].median() < E.GATES["早停轮中位数(下限)"]:
        out.append((f"{t['版本'].iloc[0]} 整体", f"早停轮中位数 {done['早停轮'].median():.1f} < 4"))
    return out


def cmd_health(a) -> None:
    if getattr(a, "flags", False):                       # 训练期间自动检查: 只输出新出现的异常 (已报过的记在 tmt_health_seen.txt)
        seen_f = REP / "tmt_health_seen.txt"
        seen = set(seen_f.read_text(encoding="utf-8").splitlines()) if seen_f.exists() else set()
        new, n_done = [], {}
        for rnd, base in PAIR.items():
            E._LABEL = None
            b = task_rows(base)
            _use_tmt_labels()
            t = task_rows(rnd)
            if t.empty:
                continue
            n_done[rnd] = int(t["完成"].sum())
            for tid, msg in task_flags(t, b):
                key = f"{tid} | {msg.split(':')[0]}"
                if key not in seen:
                    seen.add(key)
                    new.append(f"{tid} {msg}")
        seen_f.write_text("\n".join(sorted(seen)), encoding="utf-8")
        print(f"体检 {time.strftime('%H:%M')}: 完成 {n_done}; 新异常 {len(new)} 条")
        for x in new:
            print("  " + x)
        return
    out = []
    for rnd, base in PAIR.items():
        E._LABEL = None                                    # 沪深300 版用沪深300 标签算测试 IC
        b = task_rows(base)
        _use_tmt_labels()
        t = task_rows(rnd)
        if t.empty:
            print(f"{rnd}: 还没有训练日志")
            continue
        out += [t, b]
        done = t[t["完成"]]
        key = ["模型年", "种子"]
        bb = b.merge(done[key], on=key) if not done.empty else b.iloc[:0]
        cols = ["轮数", "早停轮", "训练总损失回升占比", "α训练损失回升占比", "验证IC逐轮波动", "验证量化损失最大", "早停轮验证量化损失", "验证IC(早停轮)", "测试IC(20日)", "验证减测试IC",
                "早停后验证IC回落", "训练α损失降幅(首轮→早停轮)", "早停轮验证α损失减训练α损失", "末轮验证α损失减训练α损失"]
        cmp = pd.DataFrame({f"科技域 {rnd} (完成 {len(done)} 个)": done[cols].median(numeric_only=True),
                            f"沪深300 {base} 同任务": bb[cols].median(numeric_only=True),
                            f"沪深300 {base} 全部 {len(b)} 个": b[cols].median(numeric_only=True)})
        print(f"\n== {rnd} vs {base} (中位数; 早停轮上限 {MAX_EP}, 耐心 15) ==")
        print(cmp.round(4).to_string())
        flags = []
        if len(done):
            if (done["顶到轮数上限"]).any():
                flags.append(f"顶到轮数上限 {int(done['顶到轮数上限'].sum())} 个 (欠拟合迹象)")
            if done["早停轮"].median() < E.GATES["早停轮中位数(下限)"]:
                flags.append("早停轮中位数 < 4 (过早停, 过拟合或验证噪声大)")
            for c, lim in (("训练总损失回升占比", E.GATES["训练总损失回升轮次占比"]), ("验证量化损失最大", E.GATES["验证量化损失最大值"]),
                           ("验证减测试IC", E.GATES["验证减测试 IC"]), ("验证IC逐轮波动", E.GATES["验证 IC 逐轮波动"])):
                v = done[c].mean()
                bv = bb[c].mean() if len(bb) else np.nan
                if v > lim:
                    flags.append(f"{c} 均值 {v:.4f} 超门槛 {lim} (沪深300 同任务 {bv:.4f})")
        run = t[~t["完成"]]
        if len(run):
            print(f"  训练中 {len(run)} 个: 轮数 {run['轮数'].min()}–{run['轮数'].max()}, 早停轮 (至今) 中位 {run['早停轮'].median():.0f}, "
                  f"训练总损失回升占比均值 {run['训练总损失回升占比'].mean():.3f}, 验证 IC 逐轮波动均值 {run['验证IC逐轮波动'].mean():.4f}")
        print("  门槛检查: " + ("; ".join(flags) if flags else "通过 (按已完成任务)"))
    if out:
        pd.concat(out, ignore_index=True).to_csv(REP / "tmt_health.csv", index=False, encoding="utf-8")


def _cn_dates(loc):
    import matplotlib.dates as mdates
    return mdates.ConciseDateFormatter(loc, formats=["%Y", "%-m月", "%-d日", "%H:%M", "%H:%M", "%S.%f"],
                                       zero_formats=["", "%Y", "%-m月", "%-m月%-d日", "%H:%M", "%H:%M"],
                                       offset_formats=["", "%Y", "%Y-%m", "%Y-%m-%d", "%Y-%m-%d", "%Y-%m-%d %H:%M"])


def cmd_plot(_a) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    plt.rcParams["font.family"] = ["Hiragino Sans GB"]
    plt.rcParams["axes.unicode_minus"] = False
    fig = plt.figure(figsize=(15, 15))
    gs = fig.add_gridspec(3, 2, height_ratios=[1.2, 1.2, 1], hspace=0.32, wspace=0.2)

    def nav_panel(ax, kind, st, title, legend):
        for k in ("ref", "w", "m", "d", "ew"):
            rel = E._from(_rel(k, kind), st)
            if k == "ref":
                rel = rel[rel.index <= ref_end()]
                if len(rel) < 5:
                    continue
            rel = rel / rel.iloc[0]
            ax.plot(rel.index, rel.values, color=COLORS[k], lw=2.6 if k == "ew" else 1.3, ls="--" if k == "ref" else "-", label=LINES[k][0], zorder=5 if k == "ew" else 2)
        ax.axhline(1, color="#999", lw=0.8)
        ax.set_title(title, fontsize=11)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.2f}"))
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=9))
        ax.xaxis.set_major_formatter(_cn_dates(ax.xaxis.get_major_locator()))
        ax.grid(alpha=0.3)
        if legend:
            ax.legend(fontsize=9, loc="upper left")

    nav_panel(fig.add_subplot(gs[0, 0]), "top10", "2018-01-01", f"前 10% 相对域内等权净值 (2018 起, 截至 {END}, 标准月度回测扣费)", True)
    nav_panel(fig.add_subplot(gs[0, 1]), "top30", "2018-01-01", f"前 30 只相对域内等权净值 (2018 起, 截至 {END})", False)
    nav_panel(fig.add_subplot(gs[1, 0]), "top10", "2024-01-01", "前 10% 相对域内等权净值 (2024 起)", False)
    nav_panel(fig.add_subplot(gs[1, 1]), "top30", "2024-01-01", "前 30 只相对域内等权净值 (2024 起)", False)
    yt = pd.read_csv(REP / "tmt_yearly.csv")
    ax = fig.add_subplot(gs[2, :])
    yrs = [c for c in yt.columns if c.isdigit()]
    x = np.arange(len(yrs))
    bars = [("前 10%", "ew", "#1f3a5f"), ("前 30 只", "ew", "#6b8fbf"), ("前 10%", "d", "#2a78d6"), ("前 10%", "m", "#1baf7a"), ("前 10%", "w", "#eda100")]
    bw = 0.8 / len(bars)
    for j, (lab, k, c) in enumerate(bars):
        v = yt[(yt["口径"] == lab) & (yt["打分"] == LINES[k][0])][yrs].to_numpy().ravel() * 100
        ax.bar(x + (j - (len(bars) - 1) / 2) * bw, v, width=bw, color=c, label=f"{LINES[k][0]} · {lab}")
    ax.set_xticks(x, [y if y != END[:4] else f"{y}\n(至 {END[5:]})" for y in yrs])
    ax.axhline(0, color="#999", lw=0.8)
    ax.set_title("逐年相对域内等权收益 (%; 标准月度回测)", fontsize=11)
    ax.grid(alpha=0.3, axis="y")
    ax.legend(fontsize=9, ncol=5, loc="upper left")
    fig.suptitle(f"三集等权在 TMT (科技域) 上: 日线 / 30 分钟线 / 周线三版域内重训后合成 (基准域内等权, 2018-01 ~ {END})", fontsize=13, y=0.95)
    out = REP / "tmt_overview.png"
    fig.savefig(out, dpi=130, bbox_inches="tight")
    print(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["scores", "bt", "stats", "plot", "health"])
    ap.add_argument("--flags", action="store_true", help="health: 只输出新出现的逐任务异常 (训练期间自动检查用)")
    a = ap.parse_args(argv)
    {"scores": cmd_scores, "bt": cmd_bt, "stats": cmd_stats, "plot": cmd_plot, "health": cmd_health}[a.cmd](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
