#!/usr/bin/env python3
"""r1 论文锚点复算 (research 用, 论文口径而非平台 P13 口径):
  A1 (近似): 月末按信号分十组 (全池断点, 📖 fn5 全样本断点结论不变), 组内市值加权 / 等权, H−L 月收益 →
             年化均值 / σ / Sharpe / MDD (对照 📖 Table 1 / Table 15 Market CMM)
  A5: SM × CMM 独立五分组 5×5 市值加权月均收益 + H−L (对照 📖 Table 2)
  A6: CMM 的 VW H−L 月收益对 SM 的 VW H−L 回归 (α, t; Newey-West 6 期) 及反向 (对照 📖 Table 10 列 1 / 列 5)
输入: rounds/r1/factors/{US_CMM_MKT,US_SM_12_2}/score.parquet (月末信号) + gild close/adj/market_cap
收益口径: 月末 T 收盘 → 下一月末收盘 (📖 r_{i,t+1m}); 与平台回测 (T+1 收盘执行, 千 1.5 费率) 不同, 只用于锚点对照。
输出: rounds/r1/eval/anchors_r1.md
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.simplefilter("ignore")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from train_r1 import DEFAULT_ROUND_DIR  # noqa: E402

R = DEFAULT_ROUND_DIR
CODES = {"CMM": "US_CMM_MA", "SM": "US_SM_12_2"}   # 0.3.0 默认主线 MA; --cmm-code 可切 US_CMM_MKT


def _flat(df):
    if isinstance(df.index, pd.MultiIndex):
        df = df.droplevel(0)
    df.index = pd.DatetimeIndex(df.index).normalize()
    return df.sort_index()


def _nw_tstat(y: np.ndarray, X: np.ndarray, lags: int = 6) -> tuple[np.ndarray, np.ndarray]:
    """OLS 系数与 Newey-West (Bartlett, lags) t 值。X 已含常数列。"""
    n, k = X.shape
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ beta
    XtX_inv = np.linalg.inv(X.T @ X)
    S = (X * e[:, None]).T @ (X * e[:, None])
    for L in range(1, lags + 1):
        w = 1 - L / (lags + 1)
        G = (X[L:] * e[L:, None]).T @ (X[:-L] * e[:-L, None])
        S += w * (G + G.T)
    V = XtX_inv @ S @ XtX_inv
    return beta, beta / np.sqrt(np.diag(V))


def _perf(monthly: pd.Series) -> dict:
    m = monthly.dropna()
    nav = (1 + m).cumprod()
    return {"ann_mean": m.mean() * 12, "ann_vol": m.std() * np.sqrt(12), "sharpe": m.mean() / m.std() * np.sqrt(12),
            "mdd": float((nav / nav.cummax() - 1).min()), "t": m.mean() / m.std() * np.sqrt(len(m)), "n": len(m)}


def main() -> None:
    import argparse

    from quant_core.matrix import MatrixAdapter

    ap = argparse.ArgumentParser()
    ap.add_argument("--cmm-score", default=None, help="CMM score.parquet 路径覆盖 (消融变体对照用)")
    ap.add_argument("--cmm-code", default=CODES["CMM"], help="CMM 因子代码 (US_CMM_MA / US_CMM_MKT)")
    ap.add_argument("--out", default=str(R / "eval" / "anchors_r1.md"))
    ap.add_argument("--title", default="r1 主线 (κ=1, z-score 标签, MSE)")
    args = ap.parse_args()
    CODES["CMM"] = args.cmm_code

    ad = MatrixAdapter()
    scores = {}
    for k, code in CODES.items():
        path = Path(args.cmm_score) if (k == "CMM" and args.cmm_score) else R / "factors" / code / "score.parquet"
        s = pd.read_parquet(path); s.index = pd.to_datetime(s.index)
        scores[k] = s
    dates = scores["CMM"].index
    start, end = str((dates[0] - pd.Timedelta(days=5)).date()), "2026-09-02"
    close = _flat(ad.get_matrix("gild_us_eq_stock_1d_close", start=start, end=end))
    adj = _flat(ad.get_matrix("gild_us_eq_stock_1d_adj_factor", start=start, end=end)).reindex(columns=close.columns)
    mcap = _flat(ad.get_matrix("gild_us_eq_stock_1d_market_cap", start=start, end=end)).reindex(columns=close.columns)
    padj = (close * adj)
    # 月末 → 下月末 收益 (月末日 = 信号日集合 + 数据末日)
    month_ends = pd.DatetimeIndex(sorted(set(dates) | {padj.index[-1]}))
    pm = padj.reindex(month_ends)
    fwd = (pm.shift(-1) / pm - 1.0).reindex(dates)            # 信号日 T → 下一月末
    cap = mcap.reindex(dates)

    lines = [f"# r1 论文锚点复算 — {args.title} (论文口径: 月末→下月末收益, 无费率, 全池断点)", "",
             f"信号月 {dates[0].date()} .. {dates[-2].date()} (最后一月无下月收益)", ""]

    def decile_hl(score: pd.DataFrame, weight: str) -> tuple[pd.Series, pd.DataFrame]:
        hl, groups = {}, {}
        for T in dates[:-1]:
            s = score.loc[T]; r = fwd.loc[T]; c = cap.loc[T]
            ok = s.notna() & r.notna()
            if weight == "vw":
                ok &= c.notna() & (c > 0)
            if ok.sum() < 200:
                continue
            q = pd.qcut(s[ok].rank(method="first"), 10, labels=False)
            rets = {}
            for g in range(10):
                idx = q.index[q == g]
                if weight == "vw":
                    w = c[idx] / c[idx].sum(); rets[g] = float((r[idx] * w).sum())
                else:
                    rets[g] = float(r[idx].mean())
            groups[T] = rets; hl[T] = rets[9] - rets[0]
        return pd.Series(hl), pd.DataFrame(groups).T

    a1 = {}
    for k in ("CMM", "SM"):
        for wt in ("vw", "ew"):
            hl, grp = decile_hl(scores[k], wt)
            a1[(k, wt)] = (_perf(hl), grp.mean() * 100)
    lines += ["## A1 (近似) 十分组 H−L (📖 Table 15 Market CMM: 13.7% / σ16.2% / SR 0.844 / MDD −62.6%; SM: 13.2% / 26.9% / 0.490 / −80.3%)", "",
              "| 信号 | 加权 | 年化均值 | 年化σ | Sharpe | MDD | t | 月数 |", "|---|---|---:|---:|---:|---:|---:|---:|"]
    for (k, wt), (p, _) in a1.items():
        lines.append(f"| {k} | {wt} | {p['ann_mean']:.1%} | {p['ann_vol']:.1%} | {p['sharpe']:.2f} | {p['mdd']:.1%} | {p['t']:.2f} | {p['n']} |")
    lines += ["", "十分组月均收益 (%, VW): ", "", "| 信号 | " + " | ".join(f"G{g+1}" for g in range(10)) + " |", "|---|" + "---:|" * 10]
    for k in ("CMM", "SM"):
        g = a1[(k, "vw")][1]
        lines.append(f"| {k} | " + " | ".join(f"{g[i]:.2f}" for i in range(10)) + " |")
    lines.append("")

    # A5 双重分组 5×5 (VW): 逐月逐格 nan 感知累加 (不要求 25 格同月齐全 — 早期池小/市值缺失多的月份只贡献有值的格),
    # 并保留每行 (SM 五分组内 CMM H−L) / 每列 (CMM 五分组内 SM H−L) 的月度序列算 t 值 (📖 Table 2 报显著性)
    grid_sum = np.zeros((5, 5)); grid_cnt = np.zeros((5, 5), dtype=int); n_months = 0
    hl_rows: dict[int, list[float]] = {i: [] for i in range(5)}; hl_cols: dict[int, list[float]] = {j: [] for j in range(5)}
    for T in dates[:-1]:
        sm, cm, r, c = scores["SM"].loc[T], scores["CMM"].loc[T], fwd.loc[T], cap.loc[T]
        ok = sm.notna() & cm.notna() & r.notna() & c.notna() & (c > 0)
        if ok.sum() < 300:
            continue
        qs = pd.qcut(sm[ok].rank(method="first"), 5, labels=False); qc = pd.qcut(cm[ok].rank(method="first"), 5, labels=False)
        cell = np.full((5, 5), np.nan)
        for i in range(5):
            for j in range(5):
                idx = qs.index[(qs == i) & (qc == j)]
                if len(idx) >= 5:
                    w = c[idx] / c[idx].sum(); cell[i, j] = float((r[idx] * w).sum())
        fin = np.isfinite(cell)
        if not fin.any():
            continue
        grid_sum[fin] += cell[fin]; grid_cnt[fin] += 1; n_months += 1
        for i in range(5):
            if fin[i, 4] and fin[i, 0]:
                hl_rows[i].append(cell[i, 4] - cell[i, 0])
        for j in range(5):
            if fin[4, j] and fin[0, j]:
                hl_cols[j].append(cell[4, j] - cell[0, j])
    grid = grid_sum / np.maximum(grid_cnt, 1) * 100

    def _hl(series: list[float]) -> str:
        a = np.asarray(series, dtype=float)
        if a.size < 12:
            return "—"
        t = a.mean() / a.std(ddof=1) * np.sqrt(a.size) if a.std(ddof=1) > 0 else np.nan
        return f"{a.mean() * 100:.2f} (t {t:.2f}, n {a.size})"

    lines += [f"## A5 独立双重分组 (SM 行 × CMM 列, VW 月均收益 %, {n_months} 个月参与, 每格月数 {grid_cnt.min()}–{grid_cnt.max()}; "
              "📖 Table 2: SM 各组内 CMM H−L 0.8–1.7 显著, CMM 各组内 SM H−L 不显著)", "",
              "| SM \\ CMM | LOW | 2 | 3 | 4 | HIGH | CMM H−L 行内 (t, n) |", "|---|---:|---:|---:|---:|---:|---|"]
    for i, name in enumerate(["LOW", "2", "3", "4", "HIGH"]):
        lines.append(f"| {name} | " + " | ".join(f"{grid[i, j]:.2f}" for j in range(5)) + f" | {_hl(hl_rows[i])} |")
    lines.append("| SM H−L 列内 (t, n) | " + " | ".join(_hl(hl_cols[j]) for j in range(5)) + " | |")
    lines.append("")

    # A6 生成回归 (VW H−L 月收益)
    y = a1[("CMM", "vw")][0]; _ = y  # perf dict, 需要序列: 重算
    hl_cmm, _ = decile_hl(scores["CMM"], "vw"); hl_sm, _ = decile_hl(scores["SM"], "vw")
    both = pd.concat([hl_cmm.rename("cmm"), hl_sm.rename("sm")], axis=1).dropna()
    X = np.column_stack([np.ones(len(both)), both["sm"].values])
    b1, t1 = _nw_tstat(both["cmm"].values, X)
    X2 = np.column_stack([np.ones(len(both)), both["cmm"].values])
    b2, t2 = _nw_tstat(both["sm"].values, X2)
    lines += ["## A6 生成回归 (VW H−L 月收益, Newey-West 6; 📖 Table 10: CMM~SM α 1.4%/月 t 7.53, β 0.191; SM~CMM 截距不显著)", "",
              f"- CMM = α + β·SM: α = {b1[0]*100:.2f}%/月 (t {t1[0]:.2f}), β = {b1[1]:.3f} (t {t1[1]:.2f}), n={len(both)}",
              f"- SM = α + β·CMM: α = {b2[0]*100:.2f}%/月 (t {t2[0]:.2f}), β = {b2[1]:.3f} (t {t2[1]:.2f})",
              f"- 两个 H−L 月收益相关系数 {both['cmm'].corr(both['sm']):.3f}", ""]
    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
