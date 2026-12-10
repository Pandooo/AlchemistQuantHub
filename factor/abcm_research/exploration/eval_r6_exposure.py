#!/usr/bin/env python3
"""r6 是否真的向成长倾斜? —— 因子分数与风格暴露的截面秩相关 (r3 / r5 / r6 三方对照)。

回答的是本轮的命题本身: 「剥掉质量(PB-ROE)与红利后, 因子会不会自然向成长暴露」。
回测只告诉你赚不赚钱, 这里告诉你**钱是从哪个风格上赚的**。

口径:
  · 逐月末截面算 Spearman(因子分数, 暴露), 再对时间取均值 —— 与 IC 同一套秩空间口径。
  · 维度 = CNE5 十风格 + 本轮两个剥离维 (质量 PB-ROE / 红利股息率)。
  · 分数取各轮 factors/<code>/score.parquet 原始分 (未经回测端预处理), 避免中性化重复施加。
  · 暴露当日取用即可 (与训练侧同源同日), 不做滞后 —— 这里量的是同期暴露不是预测。

读法:
  · 成长 (growth) 一列: r6 应显著高于 r3/r5, 否则「剥质量红利→倾成长」的传导不成立。
  · 质量/红利两列: r6 应贴近 0 (训练标签里已剥掉), 但**分数不保证正交** —— 剥的是标签,
    模型仍可从量价里学回来, 这两列的残余值正是「学回来了多少」。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quant_core.matrix import MatrixAdapter  # noqa: E402

ROUNDS = Path(ROOT / "factor/panyue/abcm_research/rounds")

# (标签, score.parquet 路径)
CANDIDATES = [
    ("r6 成长倾斜", ROUNDS / "r6/factors/ABCM_R6_GROWTH_TILT/score.parquet"),
    ("r5 全剥",     ROUNDS / "r5/factors/ABCM_R5_BARRA_NEUTRAL/score.parquet"),
    ("华源 V3",     ROUNDS / "r5/factors/HY_V3_BASELINE/score.parquet"),
]

CNE5 = {
    "growth": "成长", "book_to_price": "账面市值比", "earnings_yield": "盈利收益率",
    "size": "市值", "non_linear_size": "非线性市值", "momentum": "动量",
    "residual_volatility": "残差波动", "liquidity": "流动性", "beta": "beta",
    "leverage": "杠杆",
}
STRIPPED = {"dividend_yield": "红利 (股息率, ★r6 剥离维)"}
PB_ROE_RESULT = ROOT / ".data/factor/result/value/recon_pb_roe/score.parquet"

DIVIDEND_DIRTY_MAX = 100.0  # matrix .md 记载的供应商脏值门限


def _load_exposure(name: str, dates: pd.DatetimeIndex, syms: pd.Index) -> pd.DataFrame | None:
    try:
        m = MatrixAdapter().get_matrix(f"mkt_cn_eq_stock_barra_cne5_1d_{name}")
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] 暴露 {name} 不可用: {exc}")
        return None
    if isinstance(m.index, pd.MultiIndex):
        m = m.droplevel("biz_date")
    m.index = pd.to_datetime(m.index)
    m = m[~m.index.duplicated(keep="last")]
    if name == "dividend_yield":
        m = m.mask(m > DIVIDEND_DIRTY_MAX)
    return m.reindex(index=dates, columns=syms)


def _load_pb_roe(dates: pd.DatetimeIndex, syms: pd.Index) -> pd.DataFrame | None:
    if not PB_ROE_RESULT.exists():
        print(f"[warn] PB-ROE 结果缺失: {PB_ROE_RESULT}")
        return None
    d = pd.read_parquet(PB_ROE_RESULT)
    d.index = pd.to_datetime(d.index)
    # 月末截面 → 日频前向填充 (与训练侧 limit=63 同口径)
    d = d.reindex(index=dates.union(d.index).sort_values()).ffill(limit=63)
    return d.reindex(index=dates, columns=syms)


def _rank_corr(a: pd.DataFrame, b: pd.DataFrame) -> pd.Series:
    """逐行 (截面) Spearman。"""
    out = {}
    for t in a.index:
        x, y = a.loc[t], b.loc[t]
        ok = x.notna() & y.notna()
        if int(ok.sum()) < 100:
            continue
        out[t] = float(x[ok].rank().corr(y[ok].rank()))
    return pd.Series(out)


def main() -> int:
    scores: dict[str, pd.DataFrame] = {}
    for label, path in CANDIDATES:
        if not path.exists():
            print(f"[warn] 缺分数: {label} → {path}")
            continue
        d = pd.read_parquet(path)
        d.index = pd.to_datetime(d.index)
        scores[label] = d
    if not scores:
        print("[FAIL] 无任何候选分数")
        return 1

    # 共同日期轴取月末 (与调仓时点一致), 共同股票轴取并集后逐维 reindex
    common = None
    for d in scores.values():
        common = d.index if common is None else common.intersection(d.index)
    month_end = pd.Series(common, index=common).groupby(
        [common.year, common.month]
    ).last().values
    dates = pd.DatetimeIndex(sorted(month_end))
    syms = pd.Index(sorted(set().union(*[set(d.columns) for d in scores.values()])))
    print(f"截面数 {len(dates)} ({dates[0].date()} → {dates[-1].date()}), 股票轴 {len(syms)}")

    exposures: dict[str, pd.DataFrame] = {}
    for raw, cn in {**CNE5, **STRIPPED}.items():
        e = _load_exposure(raw, dates, syms)
        if e is not None:
            exposures[cn] = e
    pb = _load_pb_roe(dates, syms)
    if pb is not None:
        exposures["质量 PB-ROE (★r6 剥离维)"] = pb

    table = {}
    for label, sc in scores.items():
        sc = sc.reindex(index=dates, columns=syms)
        table[label] = {cn: _rank_corr(sc, e).mean() for cn, e in exposures.items()}

    df = pd.DataFrame(table)
    # 成长与两个剥离维排最前, 其余按 r6 绝对暴露降序
    head = [c for c in ("成长", "质量 PB-ROE (★r6 剥离维)", "红利 (股息率, ★r6 剥离维)")
            if c in df.index]
    tail = [c for c in df.index if c not in head]
    first = df.columns[0]
    tail = sorted(tail, key=lambda c: -abs(df.loc[c, first]))
    df = df.loc[head + tail]

    print("\n因子分数 × 风格暴露 · 截面秩相关的时间均值 (月末截面)")
    print(df.to_string(float_format=lambda v: f"{v:+.4f}"))

    out = ROUNDS / "r6/plots/exposure_rank_corr.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, encoding="utf-8-sig")
    print(f"\n已存 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
