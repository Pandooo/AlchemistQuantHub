"""MAIN 各池前 30 只月度回测 (SPEC.4.42 追加, 用户 2026-12-03 指示)。

在 AQH 根目录运行 (PYTHONPATH=项目根):
  python factor/panyue/prism_vq_research/exploration/bt_main_pools.py scores   # prism_mainmix/scores_cpu → rounds/r5/scores/main13_<池>.parquet
  python .../bt_main_pools.py bt      # 域内月度回测 (backtest_r3 / r4 实现): 全历史 + 2020-01-01 起
  python .../bt_main_pools.py stats   # → rounds/prism_mainmix/bt_main13/*.csv 与 SUMMARY.md
  python .../bt_main_pools.py scores-hy  # 华源全 A 打分按域成分筛到 15 个池 → rounds/r5/scores/main13hy_<版本>_<池>.parquet
  python .../bt_main_pools.py bt-hy       # 15 池 × 6 版本的域内月度回测 (2020-01-01 起), 4 进程
  python .../bt_main_pools.py stats-hy    # 各池 MAIN 对华源 → bt_main13/pools_vs_huayuan.csv + 两张图
回测口径同 SPEC.7.6: 月末信号、次月首个交易日收盘调仓、单边千 1.5、域内前 30 只等权, 相对基准为同池独立等权。
华源对比: 沪深300 池对全收益 H00300 (stats); 全部 15 个池在同池域内等权口径下对比 (stats-hy)。共同窗口到 2026-11-30 (华源真实信号止 11-23)。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_r5 as E  # noqa: E402
from cmp_hy_top30 import HY, _mdd, _monthly, _t, index_tr  # noqa: E402

POOLS = {"csi300": "沪深300", "csi500": "中证500", "csi800": "中证800", "allA": "全市场", "chinext": "创业板",
         "dividend": "红利", "tech": "科技", "pharma": "医药", "consumer": "消费", "newenergy": "新能源",
         "manufacturing": "制造", "resource": "资源周期", "emerging": "新兴产业"}
DERIVED = {"csi1000": "中证1000", "csi2000": "中证2000"}   # 全A 打分按月末域成分筛出, 不重排
LABEL = {"csi300": "沪深300", "csi500": "中证500", "csi800": "中证800", "allA": "全市场", "chinext": "创业板",
         "dividend": "红利", "tech": "科技", "pharma": "医药", "consumer": "消费", "newenergy": "新能源",
         "manufacturing": "制造", "resource": "资源周期", "emerging": "新兴产业", "csi1000": "中证1000 (全A 筛域)",
         "csi2000": "中证2000 (全A 筛域)"}
END, CMP_END = "2026-12-02", "2026-11-30"
WINDOWS = {"全历史": None, "2020起": "2020-01-01"}
SRC = {k: f"main13_{k}" for k in (*POOLS, *DERIVED)}
SCORES = E.ROUNDS / "prism_mainmix" / "scores_cpu"
REP = E.ROUNDS / "prism_mainmix" / "bt_main13"
DOMAINS_BT = E.OUT / "bt" / "domains"
MIX_SRC = {k: f"mix13_{k}" for k in (*POOLS, *DERIVED)}   # 中证1000 / 2000 由全A 打分按月末域成分筛出 (同 MAIN)
MIX_SCORES = E.ROUNDS / "prism_mainmix" / "scores"
COMBO_SRC = {k: f"mixmain31_{k}" for k in POOLS}
COMBO_WEIGHT = {"MIX": 3.0, "MAIN": 1.0}   # 用户 2026-12-07 裁定: 按打分原值 MIX : MAIN = 3 : 1 加权后取前 30
MODEL_SRC = {"MAIN": SRC, "MIX": MIX_SRC, "COMBO": COMBO_SRC}
# 全A 训练打分按月末域成分筛出的打分; 中证1000 / 2000 的筛域打分已存在, 直接沿用
ALLA_KEYS = [k for k in (*POOLS, *DERIVED) if k != "allA"]
ALLA_SRC = {"MAIN": {k: f"mainA_{k}" if k not in DERIVED else SRC[k] for k in ALLA_KEYS},
             "MIX": {k: f"mixA_{k}" if k not in DERIVED else MIX_SRC[k] for k in ALLA_KEYS}}
MODEL_SRC |= {"MAIN_A": ALLA_SRC["MAIN"], "MIX_A": ALLA_SRC["MIX"]}


def out_dir(key: str, start: str | None, src: dict = SRC) -> Path:
    tag = "s5_" + src[key] + (f"_from{start.replace('-', '')}" if start else "")
    return DOMAINS_BT / tag / B_SLUG[key] / "g10"


B_SLUG = {k: v for k, v in zip((*POOLS, *DERIVED), ("hs300", "csi500", "csi800", "all_market", "chinext", "dividend", "tech", "pharma",
                                                      "consumer", "new_energy", "manufacturing", "resources", "emerging", "csi1000", "csi2000"))}


def cmd_scores(a, model: str = "MAIN") -> None:
    for key, src in (SRC if model == "MAIN" else MIX_SRC).items():
        path = (SCORES if model == "MAIN" else MIX_SCORES) / f"PRISM_VQ_{model}_{key}.parquet"
        target = E.OUT / "scores" / f"{src}.parquet"
        if not path.exists():
            print(f"SKIP {key}: {path} 不存在")
            continue
        frame = pd.read_parquet(path)
        assert list(frame.columns) == ["date", "symbol", "pred"] and not isinstance(frame.index, pd.MultiIndex), (key, frame.shape)
        assert not frame.duplicated(["date", "symbol"]).any() and frame["pred"].notna().all()
        assert str(pd.Timestamp(frame["date"].max()).date()) == END, (key, frame["date"].max())
        if target.exists():
            pd.testing.assert_frame_equal(pd.read_parquet(target), frame, check_dtype=False)
        else:
            frame.to_parquet(target, index=False)
        print(f"{target.name}: {len(frame)} 行, {frame['date'].min().date()} ~ {frame['date'].max().date()}")


def cmd_bt(a, model: str = "MAIN") -> None:
    import backtest_r4
    src = MODEL_SRC[model]
    keys = a.keys or [k for k in src if (E.OUT / "scores" / f"{src[k]}.parquet").exists()]
    for key in keys:
        for start in WINDOWS.values():
            print(backtest_r4.run(f"s5:{src[key]}", LABEL[key].split(" (")[0], start, (10,), "r5"), flush=True)


def cmd_stats_mix(a) -> None:
    rows, yrows = [], []
    for key, src in MIX_SRC.items():
        for w, start in WINDOWS.items():
            d = out_dir(key, start, MIX_SRC)
            if not d.exists():
                continue
            info = json.loads((d / "domain.json").read_text(encoding="utf-8"))
            nav, base, rel = (_top30(d, c) for c in ("top30_long_nav", "top30_benchmark_nav", "top30_relative_nav"))
            main = out_dir(key, start)
            m = _top30(main, "top30_relative_nav") if main.exists() else None
            if m is not None and not m.index.equals(rel.index):
                m = None
            row = {"池": LABEL[key], "窗口": w, "起": str(nav.index[0].date()), "止": str(nav.index[-1].date()), "交易日": len(nav),
                   "域内股票中位": info["median_names"], "绝对年化": E._ann(nav), "域内等权年化": E._ann(base),
                   "相对年化": E._ann(rel), "绝对最大回撤": _mdd(nav), "相对最大回撤": _mdd(rel), "信息比率 (对域内等权)": _ir(rel),
                   "MAIN 相对年化 (同窗口)": E._ann(m) if m is not None else np.nan}
            rows.append(row)
            print(f"MIX {row['池']} {w}: 绝对 {row['绝对年化']:+.3f} 相对 {row['相对年化']:+.3f} 相对回撤 {row['相对最大回撤']:.3f}", flush=True)
            if start is None:
                ya, yr = _yearly(nav), _yearly(rel)
                for year in sorted(ya, key=int):
                    yrows.append({"池": LABEL[key], "年": year, "绝对": ya[year], "相对域内等权": yr.get(year)})
    table = pd.DataFrame(rows)
    table.to_csv(REP / "mix_pools_top30.csv", index=False, encoding="utf-8")
    pd.DataFrame(yrows).to_csv(REP / "mix_pools_top30_by_year.csv", index=False, encoding="utf-8")
    both = table.pivot(index="池", columns="窗口", values=["相对年化", "MAIN 相对年化 (同窗口)"])
    both.to_csv(REP / "mix_vs_main.csv", encoding="utf-8")

    # 各池 MIX 对华源 6 个版本: 共同窗口 2020-01-23 ~ 2026-11-30 (华源信号止 11-23), MAIN 同窗口并列
    full = pd.concat([pool_vs_huayuan(k, "MIX", MIX_SRC) for k in MIX_SRC if out_dir(k, "2020-01-01", MIX_SRC).exists()], ignore_index=True)
    full.to_csv(REP / "mix_vs_huayuan.csv", index=False, encoding="utf-8")
    main_hy = pd.read_csv(REP / "pools_vs_huayuan.csv")
    hy = []
    for key, part in full.groupby("池", sort=False):
        mine = part[part["打分"] == "MIX"].iloc[0]
        others = part[part["打分"] != "MIX"]
        best = others.loc[others["相对年化 (对域内等权)"].idxmax()]
        worst = others.loc[others["相对年化 (对域内等权)"].idxmin()]
        main_row = main_hy[(main_hy["池"] == key) & (main_hy["打分"] == "MAIN")]["相对年化 (对域内等权)"]
        hy.append({"池": key, "MIX 相对年化": mine["相对年化 (对域内等权)"], "MAIN 相对年化": float(main_row.iloc[0]) if len(main_row) else np.nan,
                   "华源最强版本": best["打分"], "华源最强相对年化": best["相对年化 (对域内等权)"],
                   "MIX − 华源最强 (个点)": (mine["相对年化 (对域内等权)"] - best["相对年化 (对域内等权)"]) * 100,
                   "MAIN − 华源最强 (个点)": (float(main_row.iloc[0]) - best["相对年化 (对域内等权)"]) * 100 if len(main_row) else np.nan,
                   "华源最弱版本": worst["打分"], "华源最弱相对年化": worst["相对年化 (对域内等权)"],
                   "MIX − 华源最弱 (个点)": (mine["相对年化 (对域内等权)"] - worst["相对年化 (对域内等权)"]) * 100,
                   "MIX 跑赢的华源版本数": int((mine["相对年化 (对域内等权)"] > others["相对年化 (对域内等权)"]).sum()), "华源版本数": len(others),
                   "MIX − 华源最强 逐月差均值 (个点)": -(best[DIFF_COL]) , "MIX − 华源最强 逐月差 t": -best["逐月差 t"]})
    hy = pd.DataFrame(hy)
    hy.to_csv(REP / "mix_vs_huayuan_summary.csv", index=False, encoding="utf-8")
    md = ["# MIX 各池前 30 只月度回测 (SPEC.4.42)", "",
          f"打分到 {END}; 月末信号、次月首个交易日收盘调仓、单边千 1.5; 相对基准为同池独立等权。口径与 MAIN 各池一致。", "",
          "## 各池 (前 30 只等权)", "", table.round(4).to_markdown(index=False), "",
          "## 相对年化: MIX 对 MAIN", "", both.round(4).to_markdown(), "",
          f"## 各池对华源 6 个版本 (共同窗口 2020-01 至 {CMP_END}, 华源信号止 11-23)", "",
          hy.round(4).to_markdown(index=False), "",
          "说明: 同池域内等权口径; 华源打分按月末域成分筛到各池; 逐月差为正表示 MIX 该月相对收益更高。", "",
          "## MIX 逐年 (全历史口径)", "",
          (pd.DataFrame(yrows).pivot(index="池", columns="年", values="绝对").round(3).to_markdown() if yrows else "无"), "",
          "## MIX 相对域内等权 · 逐年", "",
          (pd.DataFrame(yrows).pivot(index="池", columns="年", values="相对域内等权").round(3).to_markdown() if yrows else "无")]
    (REP / "MIX_SUMMARY.md").write_text("\n".join(md), encoding="utf-8")
    print(REP / "MIX_SUMMARY.md")


def _top30(d: Path, col: str) -> pd.Series:
    s = pd.read_parquet(d / "long_nav.parquet")[col]
    moved = s.ne(1.0)
    return s.iloc[max(s.index.get_loc(moved.idxmax()) - 1, 0):]


def _ir(x: pd.Series) -> float:
    r = x.pct_change().dropna()
    return float(E._ann(x) / (r.std(ddof=1) * np.sqrt(252))) if len(r) > 2 else np.nan


def _yearly(x: pd.Series) -> dict:
    y = pd.concat([x.iloc[:1], x.resample("YE").last()]).pct_change().dropna()
    return {str(i.year): v for i, v in y.items()}


def cmd_stats(_a) -> None:
    REP.mkdir(parents=True, exist_ok=True)
    navs = {}
    rows, yrows = [], []
    for key in SRC:
        if not out_dir(key, None).exists() and not out_dir(key, "2020-01-01").exists():
            continue
        for w, start in WINDOWS.items():
            d = out_dir(key, start)
            if not d.exists():
                continue
            info = json.loads((d / "domain.json").read_text(encoding="utf-8"))
            nav, base, rel = (_top30(d, c) for c in ("top30_long_nav", "top30_benchmark_nav", "top30_relative_nav"))
            navs[(key, w)] = nav
            row = {"池": LABEL[key], "窗口": w, "起": str(nav.index[0].date()), "止": str(nav.index[-1].date()), "交易日": len(nav),
                   "域内股票中位": info["median_names"], "绝对年化": E._ann(nav), "域内等权年化": E._ann(base),
                   "相对年化": E._ann(rel), "绝对最大回撤": _mdd(nav), "相对最大回撤": _mdd(rel), "信息比率 (对域内等权)": _ir(rel)}
            rows.append(row)
            print(f"{row['池']} {w}: 绝对 {row['绝对年化']:+.3f} 相对 {row['相对年化']:+.3f} 相对回撤 {row['相对最大回撤']:.3f}", flush=True)
            if start is None:
                ya, yr = _yearly(nav), _yearly(rel)
                for year in sorted(ya, key=int):
                    yrows.append({"池": LABEL[key], "年": year, "绝对": ya[year], "相对域内等权": yr.get(year)})
    pd.DataFrame(rows).to_csv(REP / "main_pools_top30.csv", index=False, encoding="utf-8")
    pd.DataFrame(yrows).to_csv(REP / "main_pools_top30_by_year.csv", index=False, encoding="utf-8")

    # 沪深300: MAIN 对华源 6 个版本, 共同窗口到 11-30, 共同基准全收益指数
    idx = index_tr()
    hy_rows = []

    def line(d: Path) -> pd.Series:
        return _top30(d, "top30_long_nav").loc[:pd.Timestamp(CMP_END)]

    main = {w: line(out_dir("csi300", s)) for w, s in (("2020起", "2020-01-01"), ("2024起", "2024-01-01"))}
    prev = line(DOMAINS_BT / "s5_cmp_r2e_from20200101" / "hs300" / "g10") if (DOMAINS_BT / "s5_cmp_r2e_from20200101" / "hs300" / "g10" / "long_nav.parquet").exists() else None
    if prev is not None:
        ov = prev.index.intersection(main["2020起"].index)
        gap = float(((prev.reindex(ov) / prev.reindex(ov).iloc[0]) / (main["2020起"].reindex(ov) / main["2020起"].reindex(ov).iloc[0]) - 1).abs().max())
        print(f"MAIN 沪深300 与此前延伸回测 cmp_r2e 在 {ov[0].date()} ~ {ov[-1].date()} 的前 30 只净值最大相对差 {gap:.2e}")
        assert gap < 1e-9, "MAIN 沪深300 回测与同打分的既有回测不一致"
    for w in main:
        nav = main[w]
        bench = idx.reindex(nav.index)
        assert bench.notna().all(), "全收益指数缺日"
        nav, bench = nav / nav.iloc[0], bench / bench.iloc[0]
        rel = nav / bench
        mm = _monthly(rel)
        for lab, d in [("MAIN", None)] + [(f"华源 {v.replace('_FAST', ' 快速版').replace('_STYLE', ' 风格版')}", DOMAINS_BT / f"s5_cmp_hy_{v.lower()}_from20200101" / "hs300" / "g10") for v in HY]:
            n = line(d).reindex(nav.index) if d is not None else nav
            assert n.notna().all(), lab
            n = n / n.iloc[0]                     # 每条线各在自己的窗口起点归一
            r = n / bench
            diff = (mm - _monthly(r)).dropna() if d is not None else pd.Series(dtype=float)
            hy_rows.append({"打分": lab, "窗口": w, "绝对年化": E._ann(n), "基准年化": E._ann(bench), "超额年化 (对全收益)": E._ann(r),
                            "信息比率 (对全收益)": _ir(r), "绝对最大回撤": _mdd(n), "相对回撤": _mdd(r),
                            "逐月差均值 (MAIN − 该打分, 个点)": np.nan if d is None else diff.mean() * 100, "逐月差 t": np.nan if d is None else _t(diff)})
    table = pd.DataFrame(hy_rows)
    table.to_csv(REP / "hs300_vs_huayuan.csv", index=False, encoding="utf-8")
    print(table.round(4).to_string(index=False))

    md = ["# MAIN 各池前 30 只月度回测 (SPEC.4.42)", "",
          f"打分到 {END}; 月末信号、次月首个交易日收盘调仓、单边千 1.5; 相对基准为同池独立等权。", "",
          "## 各池 (前 30 只等权)", "", pd.DataFrame(rows).round(4).to_markdown(index=False), "",
          "## 逐年 (全历史口径)", "",
          (pd.DataFrame(yrows).pivot(index="池", columns="年", values="绝对").round(3).to_markdown() if yrows else "无"), "",
          "## 相对域内等权 · 逐年", "",
          (pd.DataFrame(yrows).pivot(index="池", columns="年", values="相对域内等权").round(3).to_markdown() if yrows else "无"), "",
          "## 沪深300: MAIN 对华源 6 个版本 (共同窗口到 2026-11-30, 基准沪深300 全收益)", "",
          table.round(4).to_markdown(index=False), "",
          "说明: 各池的域内等权基准不同, 相对数字不跨池横比; 华源只有沪深300 打分, 真实信号止 2026-11-23。"]
    (REP / "SUMMARY.md").write_text("\n".join(md), encoding="utf-8")
    print(REP / "SUMMARY.md")


# ── 华源 6 个版本 (全 A 打分) 在各池内与 MAIN 并列 (SPEC.4.42 追加 · 华源对比扩到全部池) ──
HY_LABEL = {v: "华源 " + v.replace("_FAST", " 快速版").replace("_STYLE", " 风格版") for v in HY}
HY_KEYS = {**POOLS, "csi1000": "中证1000", "csi2000": "中证2000"}
HY_COLORS = {"MAIN": "#d1495b", **{v: c for v, c in zip(HY, ("#1f3a5f", "#2a78d6", "#6b8fbf", "#008300", "#eda100", "#8a6d3b"))}}


def hy_tag(v: str, key: str) -> str:
    return f"main13hy_{v.lower()}_{key}"


def cmd_scores_mix(a) -> None:
    cmd_scores(a, "MIX")


def cmd_bt_mix(a) -> None:
    cmd_bt(a, "MIX")


def cmd_scores_combo(_a) -> None:
    for key, src in COMBO_SRC.items():
        mix_path, main_path = MIX_SCORES / f"PRISM_VQ_MIX_{key}.parquet", SCORES / f"PRISM_VQ_MAIN_{key}.parquet"
        if not (mix_path.exists() and main_path.exists()):
            print(f"SKIP {key}: MIX 或 MAIN 打分不存在")
            continue
        mix, main = pd.read_parquet(mix_path), pd.read_parquet(main_path)
        both = mix.merge(main, on=["date", "symbol"], suffixes=("_mix", "_main"), validate="one_to_one")
        share = (len(both) / len(mix), len(both) / len(main))
        assert min(share) > 0.98, (key, share)
        both["pred"] = (COMBO_WEIGHT["MIX"] * both["pred_mix"] + COMBO_WEIGHT["MAIN"] * both["pred_main"]) / sum(COMBO_WEIGHT.values())
        frame = both[["date", "symbol", "pred"]].reset_index(drop=True)
        target = E.OUT / "scores" / f"{src}.parquet"
        if target.exists():
            pd.testing.assert_frame_equal(pd.read_parquet(target), frame, check_dtype=False)
        else:
            frame.to_parquet(target, index=False)
        print(f"{target.name}: {len(frame)} 行 (MIX 保留 {share[0]:.4f}, MAIN 保留 {share[1]:.4f}), {frame['date'].min().date()} ~ {frame['date'].max().date()}")


def cmd_stats_combo(_a) -> None:
    rows, hy = [], []
    main_hy = pd.read_csv(REP / "pools_vs_huayuan.csv")
    mix_hy = pd.read_csv(REP / "mix_vs_huayuan.csv")
    for key in COMBO_SRC:
        if not out_dir(key, None, COMBO_SRC).exists():
            continue
        for w, start in WINDOWS.items():
            get = lambda source, col: _top30(out_dir(key, start, source), col)
            rel = {name: get(source, "top30_relative_nav") for name, source in MODEL_SRC.items() if out_dir(key, start, source).exists()}
            assert len({r.index[0] for r in rel.values()}) == 1 and len({r.index[-1] for r in rel.values()}) == 1, (key, w)
            nav, base = get(COMBO_SRC, "top30_long_nav"), get(COMBO_SRC, "top30_benchmark_nav")
            row = {"池": LABEL[key], "窗口": w, "合成 绝对年化": E._ann(nav), "域内等权年化": E._ann(base),
                   "合成 相对年化": E._ann(rel["COMBO"]), "MIX 相对年化": E._ann(rel["MIX"]), "MAIN 相对年化": E._ann(rel["MAIN"]),
                   "合成 信息比率": _ir(rel["COMBO"]), "MIX 信息比率": _ir(rel["MIX"]), "MAIN 信息比率": _ir(rel["MAIN"]),
                   "合成 − MIX (个点)": (E._ann(rel["COMBO"]) - E._ann(rel["MIX"])) * 100, "合成 − MAIN (个点)": (E._ann(rel["COMBO"]) - E._ann(rel["MAIN"])) * 100,
                   "合成 相对回撤": _mdd(rel["COMBO"]), "MIX 相对回撤": _mdd(rel["MIX"]), "MAIN 相对回撤": _mdd(rel["MAIN"])}
            rows.append(row)
            print(f"合成 {row['池']} {w}: 合成 {row['合成 相对年化']:+.3f} MIX {row['MIX 相对年化']:+.3f} MAIN {row['MAIN 相对年化']:+.3f}", flush=True)
        part = pool_vs_huayuan(key, "COMBO", COMBO_SRC)
        mine = part[part["打分"] == "COMBO"].iloc[0]
        others = part[part["打分"] != "COMBO"]
        best = others.loc[others["相对年化 (对域内等权)"].idxmax()]
        pool, col = LABEL[key], "相对年化 (对域内等权)"
        hy.append({"池": pool, "合成 相对年化": mine[col], "MIX 相对年化": float(mix_hy[(mix_hy["池"] == pool) & (mix_hy["打分"] == "MIX")][col].iloc[0]),
                   "MAIN 相对年化": float(main_hy[(main_hy["池"] == pool) & (main_hy["打分"] == "MAIN")][col].iloc[0]),
                   "华源最强版本": best["打分"], "华源最强相对年化": best[col], "合成 − 华源最强 (个点)": (mine[col] - best[col]) * 100,
                   "合成 跑赢的华源版本数": int((mine[col] > others[col]).sum()), "华源版本数": len(others),
                   "合成 − 华源最强 逐月差 t": -best["逐月差 t"]})
    table, hy = pd.DataFrame(rows), pd.DataFrame(hy)
    table.to_csv(REP / "combo_pools_top30.csv", index=False, encoding="utf-8")
    hy.to_csv(REP / "combo_vs_huayuan.csv", index=False, encoding="utf-8")
    md = ["# MAIN 与 MIX 按原值 3 : 1 加权: 各池前 30 只月度回测 (SPEC.4.42)", "",
          f"打分到 {END}; 同池同日 MIX 打分 × 3 + MAIN 打分 × 1 后除以 4 (打分原值, 不再做截面秩); 月末信号、次月首个交易日收盘调仓、单边千 1.5; 相对基准为同池独立等权。", "",
          "## 各池: 合成对 MIX 单独、MAIN 单独", "", table.round(4).to_markdown(index=False), "",
          f"## 各池对华源 6 个版本 (共同窗口 2020-01 至 {CMP_END})", "", hy.round(4).to_markdown(index=False)]
    (REP / "COMBO_SUMMARY.md").write_text("\n".join(md), encoding="utf-8")
    print(REP / "COMBO_SUMMARY.md")


def domain_filter(score: pd.DataFrame, members: pd.DataFrame) -> pd.DataFrame:
    """按月末域成分筛打分: 每日取不晚于当日的最近一个月末成分。"""
    days, syms = pd.DatetimeIndex(score["date"].unique()), pd.Index(score["symbol"].unique())
    m = pd.crosstab(pd.to_datetime(members["date"]), members["symbol"]).astype(bool).reindex(columns=syms, fill_value=False)
    m = m.reindex(m.index.union(days)).ffill().reindex(days).fillna(False).astype(bool)
    keep = m.to_numpy()[days.get_indexer(score["date"]), syms.get_indexer(score["symbol"])] & score["pred"].notna().to_numpy()
    return score[keep]


def cmd_scores_alla(_a) -> None:
    dm = pd.read_parquet(E.ROUNDS / "r3" / "inputs" / "domains_month_end.parquet")
    for model, folder in (("MAIN", SCORES), ("MIX", MIX_SCORES)):
        s = pd.read_parquet(folder / f"PRISM_VQ_{model}_allA.parquet")
        for key in ALLA_KEYS:
            target = E.OUT / "scores" / f"{ALLA_SRC[model][key]}.parquet"
            if target.exists():
                continue
            out = domain_filter(s, dm[dm["domain"] == LABEL[key]])
            assert not out.empty and str(pd.Timestamp(out["date"].max()).date()) == END, (model, key, len(out))
            out.to_parquet(target, index=False)
            print(f"{target.name}: {len(out)} 行, 日均 {out.groupby('date').size().mean():.0f} 只", flush=True)


def _alla_bt_one(model: str, key: str) -> str:
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    import backtest_r4
    backtest_r4.run(f"s5:{ALLA_SRC[model][key]}", LABEL[key].split(" (")[0], None, (10,), "r5")
    backtest_r4.run(f"s5:{ALLA_SRC[model][key]}", LABEL[key].split(" (")[0], "2020-01-01", (10,), "r5")
    return f"{model}/{key}"


def cmd_bt_alla(a) -> None:
    jobs = [(model, key) for model in ALLA_SRC for key in ALLA_KEYS
            if not (DOMAINS_BT / f"s5_{ALLA_SRC[model][key]}" / B_SLUG[key] / "g10" / "summary.parquet").exists()]
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for f in as_completed([ex.submit(_alla_bt_one, model, key) for model, key in jobs]):
            print(f"[{pd.Timestamp.now():%H:%M:%S}] 完成 {f.result()}", flush=True)


def cmd_stats_alla(_a) -> None:
    names = {"全A 训练 MAIN": "MAIN_A", "分域训练 MAIN": "MAIN", "全A 训练 MIX": "MIX_A", "分域训练 MIX": "MIX"}
    rows = []
    for key in ALLA_KEYS:
        for w, start in WINDOWS.items():
            get = lambda source, col: _top30(out_dir(key, start, source), col)
            rel = {name: get(MODEL_SRC[tag], "top30_relative_nav") for name, tag in names.items() if out_dir(key, start, MODEL_SRC[tag]).exists()}
            assert len(rel) == len(names) and len({r.index[0] for r in rel.values()}) == 1 and len({r.index[-1] for r in rel.values()}) == 1, (key, w)
            row = {"池": LABEL[key], "窗口": w}
            for name, r in rel.items():
                row[f"{name} 相对年化"] = E._ann(r)
                row[f"{name} 信息比率"] = _ir(r)
                row[f"{name} 相对回撤"] = _mdd(r)
            rows.append(row)
            print(f"{row['池']} {w}: 全A训练MAIN {row['全A 训练 MAIN 相对年化']:+.3f} 分域MAIN {row['分域训练 MAIN 相对年化']:+.3f} 全A训练MIX {row['全A 训练 MIX 相对年化']:+.3f} 分域MIX {row['分域训练 MIX 相对年化']:+.3f}", flush=True)
    table = pd.DataFrame(rows)
    table.to_csv(REP / "allA_vs_domain_top30.csv", index=False, encoding="utf-8")
    show = ["池", "窗口"] + [f"{n} {c}" for n in names for c in ("相对年化", "信息比率", "相对回撤")]
    md = ["# 全A 训练打分按域筛出 对 分域训练: 各域前 30 只月度回测 (SPEC.4.42)", "",
          f"打分到 {END}; 全A 打分按月末域成分筛到各域后域内取前 30 只; 月末信号、次月首个交易日收盘调仓、单边千 1.5; 相对基准为同域独立等权。", "",
          table[show].round(4).to_markdown(index=False)]
    (REP / "ALLA_VS_DOMAIN_SUMMARY.md").write_text("\n".join(md), encoding="utf-8")
    print(REP / "ALLA_VS_DOMAIN_SUMMARY.md")


def cmd_scores_hy(_a) -> None:
    dm = pd.read_parquet(E.ROUNDS / "r3" / "inputs" / "domains_month_end.parquet")
    for v in HY:
        s = pd.read_parquet(E.OUT / "scores" / f"cmp_hy_{v.lower()}.parquet")
        for key, name in HY_KEYS.items():
            target = E.OUT / "scores" / f"{hy_tag(v, key)}.parquet"
            if target.exists():
                continue
            g = dm[dm["domain"] == name]
            days, syms = pd.DatetimeIndex(s["date"].unique()), pd.Index(s["symbol"].unique())
            m = pd.crosstab(pd.to_datetime(g["date"]), g["symbol"]).astype(bool).reindex(columns=syms, fill_value=False)
            m = m.reindex(m.index.union(days)).ffill().reindex(days).fillna(False).astype(bool)
            keep = m.to_numpy()[days.get_indexer(s["date"]), syms.get_indexer(s["symbol"])] & s["pred"].notna().to_numpy()
            out = s[keep]
            out.to_parquet(target, index=False)
            print(f"{target.name}: {len(out)} 行, {out['date'].min().date()} ~ {out['date'].max().date()}, 日均 {out.groupby('date').size().mean():.0f} 只", flush=True)


def _hy_bt_one(v: str, key: str) -> str:
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    import backtest_r4
    backtest_r4.run(f"s5:{hy_tag(v, key)}", HY_KEYS[key], "2020-01-01", (10,), "r5")
    return f"{v}/{key}"


def cmd_bt_hy(a) -> None:
    keys = a.keys or list(HY_KEYS)
    jobs = [(v, k) for v in HY for k in keys if not (DOMAINS_BT / f"s5_{hy_tag(v, k)}_from20200101" / B_SLUG[k] / "g10" / "summary.parquet").exists()]
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for f in as_completed([ex.submit(_hy_bt_one, v, k) for v, k in jobs]):
            print(f"[{pd.Timestamp.now():%H:%M:%S}] 完成 {f.result()}", flush=True)


def hy_nav(key: str, v: str) -> tuple[pd.Series, pd.Series]:
    d = DOMAINS_BT / f"s5_{hy_tag(v, key)}_from20200101" / B_SLUG[key] / "g10"
    return (_top30(d, "top30_long_nav").loc[:pd.Timestamp(CMP_END)], _top30(d, "top30_benchmark_nav").loc[:pd.Timestamp(CMP_END)])


DIFF_COL = "逐月差均值 (MAIN − 该打分, 个点)"


def pool_vs_huayuan(key: str, model: str = "MAIN", src: dict = SRC) -> pd.DataFrame:
    d = out_dir(key, "2020-01-01", src)
    lines = {model: (_top30(d, "top30_long_nav").loc[:pd.Timestamp(CMP_END)], _top30(d, "top30_benchmark_nav").loc[:pd.Timestamp(CMP_END)])}
    lines |= {v: hy_nav(key, v) for v in HY}
    assert len({n.index[0] for n, _ in lines.values()}) == 1 and len({n.index[-1] for n, _ in lines.values()}) == 1, key
    rels = {k: (n / n.iloc[0]) / (b / b.iloc[0]) for k, (n, b) in lines.items()}
    base_m = _monthly(rels[model])
    rows = []
    for k, (nav, b) in lines.items():
        nav, b, rel = nav / nav.iloc[0], b / b.iloc[0], rels[k]
        diff = pd.Series(dtype=float) if k == model else (base_m - _monthly(rel)).dropna()
        rows.append({"池": LABEL[key], "打分": k if k == model else HY_LABEL[k], "绝对年化": E._ann(nav), "域内等权年化": E._ann(b), "相对年化 (对域内等权)": E._ann(rel),
                     "信息比率": _ir(rel), "相对回撤": _mdd(rel), DIFF_COL: np.nan if k == model else diff.mean() * 100,
                     "逐月差 t": np.nan if k == model else _t(diff)})
    return pd.DataFrame(rows)


def cmd_stats_hy(_a) -> None:
    table = pd.concat([pool_vs_huayuan(k) for k in HY_KEYS], ignore_index=True)
    table.to_csv(REP / "pools_vs_huayuan.csv", index=False, encoding="utf-8")
    show = table.pivot(index="池", columns="打分", values="相对年化 (对域内等权)") [["MAIN", *HY_LABEL.values()]]
    print((show * 100).round(1).to_string())
    best = show.drop(columns="MAIN").idxmax(axis=1)
    t = table.pivot(index="池", columns="打分", values="逐月差 t")
    d = table.pivot(index="池", columns="打分", values=DIFF_COL)
    print("\nMAIN − 各池里最强的华源版本:")
    for pool in show.index:
        print(f"  {pool}: 最强 {best[pool]}; 相对年化差 {show.loc[pool, 'MAIN'] * 100 - show.loc[pool, best[pool]] * 100:+.1f} 个点; 逐月差 {d.loc[pool, best[pool]]:+.2f} 个点 (t {t.loc[pool, best[pool]]:+.2f})")
    hy_cols = HY_LABEL.values()
    print(f"MAIN 对华源 90 个组合: 逐月差为正且 t ≥ 2 的 {int(((d[hy_cols] > 0) & (t[hy_cols] >= 2).to_numpy()).sum().sum())} 个, 为负且 t ≤ −2 的 "
          f"{int(((d[hy_cols] < 0) & (t[hy_cols] <= -2).to_numpy()).sum().sum())} 个; 为正 {int((d[hy_cols] > 0).to_numpy().sum())} 个")
    plot_hy(show, table)


def _fmt(ax):
    import matplotlib.dates as mdates
    from matplotlib.ticker import FuncFormatter
    ax.axhline(1, color="#999", lw=0.8)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.2f}"))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=6))
    ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(ax.xaxis.get_major_locator()))
    ax.grid(alpha=0.25, lw=0.6)


def plot_hy(show: pd.DataFrame, table: pd.DataFrame) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = ["Hiragino Sans GB"]
    plt.rcParams["axes.unicode_minus"] = False
    order = list(HY_KEYS)
    fig = plt.figure(figsize=(19, 24))
    gs = fig.add_gridspec(5, 3, hspace=0.38, wspace=0.16)
    for i, key in enumerate(order):
        ax = fig.add_subplot(gs[i // 3, i % 3])
        d = out_dir(key, "2020-01-01")
        series = {"MAIN": (_top30(d, "top30_long_nav").loc[:pd.Timestamp(CMP_END)], _top30(d, "top30_benchmark_nav").loc[:pd.Timestamp(CMP_END)])}
        series |= {v: hy_nav(key, v) for v in HY}
        for k in ("MAIN", *HY):
            n, b = series[k]
            rel = (n / n.iloc[0]) / (b / b.iloc[0])
            ax.plot(rel.index, rel.values, color=HY_COLORS[k], lw=2.6 if k == "MAIN" else 1.1, alpha=1 if k == "MAIN" else 0.8,
                    label="MAIN" if k == "MAIN" else HY_LABEL[k])
        pool = LABEL[key]
        ax.set_title(f"{pool.replace(' (全A 筛域)', '')} | MAIN {show.loc[pool, 'MAIN'] * 100:+.1f}% / 最强华源 {show.loc[pool].drop('MAIN').max() * 100:+.1f}%", fontsize=11)
        _fmt(ax)
    fig.legend(*ax.get_legend_handles_labels(), loc="upper center", ncol=7, fontsize=10, frameon=False, bbox_to_anchor=(0.5, 0.952))
    fig.suptitle(f"MAIN 与华源 6 个版本: 各池前 30 只相对域内等权净值 (2020-01-23 ~ {CMP_END}, 月末调仓、单边千 1.5)", fontsize=13, y=0.985)
    out = REP / "pools_vs_huayuan_nav.png"
    fig.savefig(out, dpi=120, bbox_inches="tight")
    plt.close(fig)
    print(out)

    fig = plt.figure(figsize=(19, 10))
    gs = fig.add_gridspec(2, 1, height_ratios=[1.3, 1], hspace=0.32)
    x = np.arange(len(order))
    bw = 0.8 / 7
    names = [LABEL[o].replace(" (全A 筛域)", "") for o in order]
    ax = fig.add_subplot(gs[0])
    for j, v in enumerate(("MAIN", *HY)):
        col = "MAIN" if v == "MAIN" else HY_LABEL[v]
        h = show.loc[[LABEL[o] for o in order], col].to_numpy(dtype=float) * 100
        ax.bar(x + (j - 3) * bw, h, bw * 0.92, color=HY_COLORS[v], label=col)
    ax.set_xticks(x, names)
    ax.axhline(0, color="#999", lw=0.8)
    ax.set_title("各池前 30 只相对域内等权年化 (%): MAIN 与华源 6 个版本 (2020-01-23 ~ 2026-11-30)", fontsize=12)
    ax.grid(alpha=0.25, axis="y", lw=0.6)
    ax.legend(fontsize=9, ncol=7, loc="upper left", frameon=False)
    ax = fig.add_subplot(gs[1])
    d = table.pivot(index="池", columns="打分", values=DIFF_COL).loc[[LABEL[o] for o in order]]
    for j, v in enumerate(HY):
        ax.bar(x + (j - 2.5) * bw, d[HY_LABEL[v]].to_numpy(dtype=float), bw * 0.92, color=HY_COLORS[v], alpha=0.85)
    ax.set_xticks(x, names)
    ax.axhline(0, color="#999", lw=0.8)
    ax.set_title("逐月相对收益差均值 (个点 / 月; MAIN − 华源各版本; 向上 = MAIN 更好)", fontsize=12)
    ax.grid(alpha=0.25, axis="y", lw=0.6)
    out = REP / "pools_vs_huayuan_bars.png"
    fig.savefig(out, dpi=120, bbox_inches="tight")
    plt.close(fig)
    print(out)



def cmd_plot(_a) -> None:
    """MAIN 各池全历史相对域内等权净值 (15 图) + 逐年相对收益热力图。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = ["Hiragino Sans GB"]
    plt.rcParams["axes.unicode_minus"] = False
    t = pd.read_csv(REP / "main_pools_top30.csv")
    y = pd.read_csv(REP / "main_pools_top30_by_year.csv")
    ann = t[t["窗口"] == "2020起"].set_index("池")["相对年化"]
    order = list(HY_KEYS)
    fig = plt.figure(figsize=(19, 24))
    gs = fig.add_gridspec(5, 3, hspace=0.36, wspace=0.16)
    for i, key in enumerate(order):
        ax = fig.add_subplot(gs[i // 3, i % 3])
        d = out_dir(key, None)
        nav, base = (_top30(d, c) for c in ("top30_long_nav", "top30_benchmark_nav"))
        rel = (nav / nav.iloc[0]) / (base / base.iloc[0])
        ax.plot(rel.index, rel.values, color="#d1495b", lw=1.8)
        ax.axvline(pd.Timestamp("2020-01-23"), color="#999", lw=0.8, ls="--")
        pool = LABEL[key]
        ax.set_title(f"{pool.replace(' (全A 筛域)', '')} | 全历史 {E._ann(rel) * 100:+.1f}% · 2020起 {ann[pool] * 100:+.1f}% (相对域内等权年化)", fontsize=11)
        _fmt(ax)
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}"))
    fig.suptitle(f"MAIN 各池前 30 只相对域内等权净值 (2016-01-29 ~ {END}; 月末调仓、单边千 1.5; 虚线为 2020-01-23)", fontsize=13, y=0.985)
    out = REP / "main_pools_nav.png"
    fig.savefig(out, dpi=120, bbox_inches="tight")
    plt.close(fig)
    print(out)
    pv = y.pivot(index="池", columns="年", values="相对域内等权").loc[[LABEL[o] for o in order]] * 100
    fig = plt.figure(figsize=(13, 9))
    ax = fig.add_subplot(111)
    lim = float(np.abs(pv.to_numpy()).max())
    im = ax.imshow(pv.to_numpy(), cmap="RdYlGn", vmin=-lim, vmax=lim, aspect="auto")
    ax.set_xticks(range(pv.shape[1]), [c if c != "2026" else "2026\n(至12-02)" for c in pv.columns])
    ax.set_yticks(range(pv.shape[0]), [i.replace(" (全A 筛域)", "") for i in pv.index])
    for r in range(pv.shape[0]):
        for c in range(pv.shape[1]):
            ax.text(c, r, f"{pv.iloc[r, c]:+.0f}", ha="center", va="center", fontsize=9)
    ax.set_title("MAIN 各池前 30 只逐年相对域内等权收益 (%, 月末调仓、单边千 1.5)", fontsize=12)
    fig.colorbar(im, ax=ax, shrink=0.6, label="%")
    out = REP / "main_pools_yearly_heatmap.png"
    fig.savefig(out, dpi=120, bbox_inches="tight")
    plt.close(fig)
    print(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("scores", "bt", "stats", "plot", "scores-hy", "bt-hy", "stats-hy", "scores-mix", "bt-mix", "stats-mix", "scores-combo", "bt-combo", "stats-combo", "scores-alla", "bt-alla", "stats-alla"))
    ap.add_argument("--keys", nargs="+", default=None)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    {"scores": cmd_scores, "bt": cmd_bt, "stats": cmd_stats, "scores-hy": cmd_scores_hy, "bt-hy": cmd_bt_hy, "stats-hy": cmd_stats_hy, "plot": cmd_plot,
           "scores-mix": cmd_scores_mix, "bt-mix": cmd_bt_mix, "stats-mix": cmd_stats_mix,
           "scores-combo": cmd_scores_combo, "bt-combo": lambda a: cmd_bt(a, "COMBO"), "stats-combo": cmd_stats_combo,
           "scores-alla": cmd_scores_alla, "bt-alla": cmd_bt_alla, "stats-alla": cmd_stats_alla}[a.cmd](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
