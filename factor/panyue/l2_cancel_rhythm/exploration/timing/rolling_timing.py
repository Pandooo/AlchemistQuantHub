"""沪深300 择时 · 滚动 VWAP 版 (SPEC E19 第二阶段, 用户 2026-10-13「重新放开其余条件」)。

面板 (panel): 沪深300 当日成分股, 从 vwdir 滚动 15 分钟 VWAP 族汇总撤单笔数 (买卖合计), 列 = 体量 5 档 × 时段 4 × 时点 2 × 存活 2 × 距离 6 档
  → cache panyue_timing_hs300_rollvwap_daily/panel.parquet, 列名 `v{体量}_{时段}_{时点}{存活}{档}` (体量 0 小单 … 4 特大; 档 0..4 / n)
网格 (grid): 信号 = 分子 5 日均 ÷ 成分股成交额 5 日均, 标准择时算法 (120 日分位 5 档, 每档 T+1 收盘做多沪深300 静止持有 5 根, 逐年单调性),
  算法本体复用 timing.py 的 run()。分子组合 = 体量 6 (五档 + 大单合并 ≥100 万) × 时段 4 (全天 / 开盘 9:30–10:00 / 盘中 / 尾盘)
  × 存活 2 (全部 / ≤10 秒) × 时点 2 (下单 / 撤单) × 滚动 VWAP 距离 5 档 = 480 个; 对照 = 同组合不加距离条件 (48 个) + 旧信号 (累计 VWAP ≥4%)。
  组合多, 有数据挖掘风险: 判读看整族是否同向, 不挑单个最优格。
输出: logs/runs/rolling_timing_grid.{csv,json}
用法 (项目根): .venv/bin/python3 factor/panyue/l2_cancel_rhythm/exploration/timing/rolling_timing.py panel | grid
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
import timing as T                                                                        # noqa: E402
from data.pipeline.sources.ugreen.l2_cancel_pair import vwdir as V                        # noqa: E402
from quant_core.data.adapter import CacheWriter                                           # noqa: E402

VWDIR = ROOT / ".data/raw/derived/cn_eq_stock_l2_unknow_cancel_vwdir"
CACHE = ROOT / ".data/cache/panyue_timing_hs300_rollvwap_daily"
OUT = ROOT / "logs/runs"
VOLN = {0: "小单<4万", 1: "中小单4–20万", 2: "中单20–100万", 3: "大单100–500万", 4: "特大单≥500万", 34: "大单≥100万"}
SESSN = {"day": "全天", "open": "开盘9:30–10:00", "mid": "盘中10:00–14:30", "close": "尾盘14:30–15:00"}
BANDN = {"0": "≤0.2%", "1": "0.2–0.5%", "2": "0.5–1%", "3": "1–2%", "4": ">2%"}


def build_panel() -> pd.DataFrame:
    mem = T.hs300_members()
    cols = {f"v{vi}_{s}_{tp}{sv}{b}": [f"{d}_{s}_{v}_w{tp}{sv}{b}_c" for d in V.DIRS]
            for vi, v in enumerate(V.VOLS) for s, _, _ in V.SESSIONS for tp in "oc" for sv in "ah" for b in V.ROLL_DISTS}
    need = sorted({c for cs in cols.values() for c in cs})
    rows, t0 = {}, time.time()
    files = sorted(VWDIR.glob("*.parquet"))
    for k, f in enumerate(files, 1):
        ts = pd.Timestamp(f.stem)
        if ts not in mem.index or not mem.loc[ts].any():
            continue
        t = pq.read_table(f, columns=need, filters=[("symbol", "in", list(mem.columns[mem.loc[ts].values]))]).to_pandas()
        tot = t.sum()
        rows[ts] = {k_: float(tot[cs].sum()) for k_, cs in cols.items()}
        if k % 200 == 0:
            print(f"  面板 {k}/{len(files)} {time.time() - t0:.0f}s", flush=True)
    P = pd.DataFrame.from_dict(rows, orient="index").rename_axis("date").sort_index()
    w = CacheWriter("panyue", "timing", "hs300_rollvwap_daily", root=CACHE)
    w.write_indicator("panel", P)
    w.write_meta(version="v1", extra={"说明": "沪深300 成分股日汇总 · vwdir 滚动 15 分钟 VWAP 族 撤单笔数 买卖合计 (SPEC E19)",
                                      "上游": str(VWDIR.relative_to(ROOT)), "列": "v{体量0-4}_{auc|open|mid|close}_{o|c}{a|h}{0-4|n}"})
    print(f"面板 {P.shape} → {CACHE}")
    return P


def numerator(P: pd.DataFrame, vol: int, sess: str, sv: str, tp: str, bands: str) -> pd.Series:
    vs = (3, 4) if vol == 34 else (vol,)
    ss = ("auc", "open", "mid", "close") if sess == "day" else (sess,)
    return sum(P[f"v{v}_{s}_{tp}{sv}{b}"] for v in vs for s in ss for b in bands)


def grid() -> None:
    P = pd.read_parquet(CACHE / "panel.parquet")
    P.index = pd.to_datetime(P.index)
    old = T.inputs_legacy_from_cache()
    den = old.den.reindex(P.index)
    raw_close, memo = T.hs300_close, {}

    def cached_close(idx):                                                               # 同一日期轴只取一次指数
        key = (idx[0], idx[-1], len(idx))
        if key not in memo:
            memo[key] = raw_close(idx)
        return memo[key]
    T.hs300_close = cached_close
    specs = [dict(组="旧信号", 体量="大单≥100万", 时段="早午开盘各30分", 存活="≤10秒", 时点="撤单", 距离="累计VWAP≥4%", num=old.num.reindex(P.index))]
    for vol in VOLN:
        for sess in SESSN:
            for sv in "ah":
                specs.append(dict(组="不加距离", 体量=VOLN[vol], 时段=SESSN[sess], 存活="全部" if sv == "a" else "≤10秒", 时点="—", 距离="不限",
                                  num=numerator(P, vol, sess, sv, "o", "01234n")))
                for tp in "oc":
                    for b in "01234":
                        specs.append(dict(组="滚动VWAP", 体量=VOLN[vol], 时段=SESSN[sess], 存活="全部" if sv == "a" else "≤10秒",
                                          时点="下单" if tp == "o" else "撤单", 距离=BANDN[b], num=numerator(P, vol, sess, sv, tp, b)))
    rows, t0 = [], time.time()
    for k, sp in enumerate(specs, 1):
        num = sp.pop("num")
        r = T.run(pd.DataFrame({"num": num, "den": den}).dropna(subset=["den"]))
        yr = {y: r["years"].get(y, {}).get("rho") for y in ("2022", "2023", "2024", "2025")}
        rows.append(dict(sp, 全期ρ=r["summary"]["full_rho"], 逐年ρ均=r["summary"]["yearly_rho_mean_2022_2025"],
                         逐年正号=r["summary"]["yearly_pos"], **{f"ρ{y}": v for y, v in yr.items()},
                         顶底价差=r["summary"]["spread_pct"], t值=r["summary"]["spread_t"], 笔数=r["summary"]["n_trades"],
                         日均分子=round(float(num.loc[T.START:].mean()), 1),
                         档均值=[b_["均值%"] for b_ in r["bins"]]))
        if k % 50 == 0:
            print(f"  网格 {k}/{len(specs)} {time.time() - t0:.0f}s", flush=True)
    G = pd.DataFrame(rows)
    G.to_csv(OUT / "rolling_timing_grid.csv", index=False)
    json.dump(rows, open(OUT / "rolling_timing_grid.json", "w"), ensure_ascii=False, default=float)
    print(f"网格 {len(G)} 个信号 → {OUT / 'rolling_timing_grid.csv'}")


if __name__ == "__main__":
    {"panel": build_panel, "grid": grid}[sys.argv[1]]()
