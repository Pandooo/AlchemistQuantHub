#!/usr/bin/env python3
"""r1 域检验 (S&P 500 / NDX 100) 与相位检验 (fixed_interval 21, 多起点) 汇总 — 只读 eval/ 下的标准产物。
输出: rounds/r1/eval/domains_phase_r1.md
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from analysis_r1 import _ann  # noqa: E402
from train_r1 import DEFAULT_ROUND_DIR  # noqa: E402

R = DEFAULT_ROUND_DIR
CODES = ("US_CMM_MA", "US_CMM_MKT", "US_SM_12_2")


def _row(d: Path, n_groups: int = 10) -> dict:
    qc = json.loads((d / "factor_quick_check.json").read_text())
    ln = pd.read_parquet(d / "long_nav.parquet"); ln.index = pd.to_datetime(ln.index)
    gs = pd.read_parquet(d / "group_summary.parquet")
    ic = pd.read_parquet(d / "ic_series.parquet"); ic_col = [c for c in ic.columns if "ic" in c.lower()][0]
    s = ic[ic_col].dropna()
    ann = gs.set_index("group")["annualized_return"]
    rho = stats.spearmanr(np.arange(len(ann)), ann.values).correlation
    la, ld = _ann(ln["long_nav"]); ra, _ = _ann(ln["long_relative_nav"]); sa, _ = _ann(ln["short_nav"]); lsa, lsd = _ann(ln["long_short_nav"])
    cov = qc.get("summary", {}).get("coverage")
    return {"ic": s.mean(), "ic_win": (s > 0).mean(), "n_ic": len(s), "long_ann": la, "long_dd": ld, "rel_ann": ra, "short_ann": sa,
            "ls_ann": lsa, "ls_dd": lsd, "mono": rho, "g1": ann.iloc[0], "gtop": ann.iloc[-1], "coverage": cov}


def _forward_month_returns(dates: pd.DatetimeIndex) -> pd.DataFrame:
    """信号月末 T → 下一月末 的复权收益 (与 analysis_anchors_r1 同口径), 供域内 RankIC 复算。"""
    from quant_core.matrix import MatrixAdapter

    from analysis_anchors_r1 import _flat

    ad = MatrixAdapter()
    start, end = str((dates[0] - pd.Timedelta(days=5)).date()), "2026-09-02"
    close = _flat(ad.get_matrix("gild_us_eq_stock_1d_close", start=start, end=end))
    adj = _flat(ad.get_matrix("gild_us_eq_stock_1d_adj_factor", start=start, end=end)).reindex(columns=close.columns)
    padj = close * adj
    month_ends = pd.DatetimeIndex(sorted(set(dates) | {padj.index[-1]}))
    pm = padj.reindex(month_ends)
    return (pm.shift(-1) / pm - 1.0).reindex(dates)


def _domain_rank_ic(dom: str, code: str, fwd: pd.DataFrame) -> tuple[float, float, int]:
    """平台域回测 (target-universe-file) 不输出 ic_series; 这里按 域成员掩码 × 月末信号 × 下月收益 复算月频 RankIC。"""
    member = pd.read_parquet(R / "eval" / "domains" / f"{dom}_member.parquet")
    member.index = pd.to_datetime(member.index)
    score = pd.read_parquet(R / "factors" / code / "score.parquet"); score.index = pd.to_datetime(score.index)
    mem = member.reindex(score.index, method="ffill").reindex(columns=score.columns).fillna(0) > 0
    ics = []
    for T in score.index:
        if T not in fwd.index:
            continue
        ok = mem.loc[T] & score.loc[T].notna() & fwd.loc[T].notna()
        if int(ok.sum()) < 30:
            continue
        ics.append(stats.spearmanr(score.loc[T][ok], fwd.loc[T][ok]).correlation)
    arr = np.asarray(ics, dtype=float); arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return float("nan"), float("nan"), 0
    return float(arr.mean()), float((arr > 0).mean()), int(arr.size)


def main() -> None:
    lines = [f"# {R.name} 域检验 / 相位检验 (标准产物只读, NET 千 1.5, 等权 10 组, 基准 ^IXIC 全收益)", ""]
    rows = []
    for dom in ("全域", "sp500", "ndx100"):
        base = R / "factors" if dom == "全域" else R / "eval" / "domains" / dom / "factors"
        for code in CODES:
            d = base / code
            if (d / "group_summary.parquet").exists():
                r = _row(d); r.update({"domain": dom, "factor": code}); rows.append(r)
    df = pd.DataFrame(rows).set_index(["domain", "factor"])
    # 域回测不产 ic_series → 用成员掩码复算域内 RankIC (月末→下月末收益, 与锚点脚本同口径)
    fwd = None
    for (dom, code) in list(df.index):
        if dom == "全域" or (df.loc[(dom, code), "n_ic"] > 0 and np.isfinite(df.loc[(dom, code), "ic"])):
            continue
        if fwd is None:
            sc = pd.read_parquet(R / "factors" / CODES[0] / "score.parquet")
            fwd = _forward_month_returns(pd.to_datetime(sc.index))
        ic, win, n = _domain_rank_ic(dom, code, fwd)
        df.loc[(dom, code), ["ic", "ic_win", "n_ic"]] = [ic, win, n]
    lines.append("> 域内 ic / ic_win / n_ic 由本脚本按 域成员掩码 × 月末信号 × 下月末收益 复算 (平台域回测不输出 ic_series); 全域列来自平台 ic_series。")
    lines.append("")
    pct = ["ic", "ic_win", "long_ann", "long_dd", "rel_ann", "short_ann", "ls_ann", "ls_dd", "g1", "gtop"]
    fmt = df.copy()
    for c in pct: fmt[c] = (fmt[c] * 100).round(2).astype(str) + "%"
    fmt["mono"] = fmt["mono"].round(3)
    lines += ["## 域检验 (A9): 全域 vs S&P 500 vs NDX 100 (成员掩码来自 fmp_us_eq_index_1d_*_member, chain 轴)", "",
              fmt[["ic", "ic_win", "n_ic", "long_ann", "long_dd", "rel_ann", "short_ann", "ls_ann", "ls_dd", "mono", "g1", "gtop"]].to_markdown(), ""]
    # 相位检验
    lines += ["## 相位检验 (A8): fixed_interval=21 多起点 (fuzzy_rebalance_start) 的多头 (G10) 年化 — 同一分数不同调仓相位", ""]
    for code in CODES:
        p = R / "eval" / "phase" / "factors" / code / "start_offset_long_nav.parquet"
        if not p.exists():
            lines.append(f"- {code}: 无 start_offset_long_nav"); continue
        so = pd.read_parquet(p); so.index = pd.to_datetime(so.index)
        cols = [c for c in so.columns if "long_nav" in c and "relative" not in c and "benchmark" not in c and "short" not in c]
        anns = {c: _ann(so[c])[0] for c in cols}
        vals = np.array([v for v in anns.values() if np.isfinite(v)])
        lines.append(f"- {code}: 起点数 {len(vals)}, 多头年化 min {vals.min():.2%} / median {np.median(vals):.2%} / max {vals.max():.2%}, 全部为正: {bool((vals > 0).all())}; "
                     f"逐起点: " + ", ".join(f"{k.replace('_long_nav','')}={v:.1%}" for k, v in list(anns.items())[:8]))
        bench_cols = [c for c in so.columns if "relative" in c]
        if bench_cols:
            rel = np.array([_ann(so[c])[0] for c in bench_cols]); rel = rel[np.isfinite(rel)]
            lines.append(f"    相对 ^IXIC 年化: min {rel.min():.2%} / median {np.median(rel):.2%} / max {rel.max():.2%}, 正超额起点占比 {np.mean(rel > 0):.0%}")
    out = R / "eval" / "domains_phase_r1.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
