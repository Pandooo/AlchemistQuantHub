"""华源远端因子 V3 (remote_hy_scores_v3) 基准对比 — 用户决策 2026-07-02.

背景: SPEC.7 原基准 885001.WI (万得全A) 在 wind matrix 中只覆盖到 2019-11-21,
2020 起超额指标失真。用户决定改用华源证券远端因子 V3 的同参数 Top10% 多头组合
净值作为基准线 (竞品对比口径, 非研报锚点口径; 研报表11 A1 锚点仍待 wind 数据修复)。

流程 (P1: 计算全部走 quant_core runner):
1. MatrixAdapter 读 remote_hy_scores_v3 (日频, Wind 代码列) → 对齐 DTLC 的 83 个月末
   截面 → 列名映射 ricequant 格式 (.SZ→.XSHE / .SH→.XSHG)
2. 以 DTLC_RL params.json 同参数 (去 benchmark) 调 run_score_backtest → 产物落
   cache 域 .data/cache/panyue_factor_dtlc_hyv3_bench/
3. HY V3 多头 nav 作基准, 对 6 个 DTLC 因子 long_nav 计算相对净值与逐年超额

用法: .venv/bin/python3 factor/panyue/dtlc_rl_decoupled_contrastive/exploration/hyv3_benchmark_compare.py
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from quant_core.data.adapter import MatrixAdapter
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest
from quant_core.runtime.paths import misc_cache_root

ROOT = Path(__file__).resolve().parents[4]
ROUND = ROOT / "factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r1"
FACTORS = ["BETA_TCN", "ALPHA_TRANSFORMER", "THETA_RESMLP", "DTLC_EQUAL", "DTLC_LINEAR", "DTLC_RL"]
BENCH_CODE = "HY_SCORES_V3"


def _cache_dir() -> Path:
    d = Path(misc_cache_root()) / "panyue_factor_dtlc_hyv3_bench"
    d.mkdir(parents=True, exist_ok=True)
    return d


def build_hyv3_score(dates: pd.DatetimeIndex) -> pd.DataFrame:
    ad = MatrixAdapter()
    # ★ 该 matrix 的 index 是紧凑字符串日期 ('20250102'), 过滤参数必须同格式 (带横杠会因 '-'<'0' 截断 2025+)
    hy = ad.get_matrix("remote_hy_scores_v3", start="20181201", end="20251231", warn_stale=False)
    hy.index = pd.to_datetime(hy.index)
    hy = hy.sort_index()
    # 月末截面: 直接取当日值, 缺失日 asof 回看最多 5 个交易日
    score = hy.reindex(hy.index.union(dates)).ffill(limit=5).loc[dates]
    # 列名对齐 ricequant 格式 (MatrixAdapter 已归一化则原样保留; 否则 Wind → ricequant)
    if not any(c.endswith((".XSHE", ".XSHG")) for c in score.columns):
        mapper = {}
        for c in score.columns:
            if c.endswith(".SZ"):
                mapper[c] = c[:-3] + ".XSHE"
            elif c.endswith(".SH"):
                mapper[c] = c[:-3] + ".XSHG"
        score = score[list(mapper)].rename(columns=mapper)
    return score


def main() -> None:
    cache = _cache_dir()
    params_dict = json.loads((ROUND / "factors/DTLC_RL/params.json").read_text())
    params_dict.update({"benchmark_field": None})  # 885001.WI 数据断供, 基准由本脚本外部对比
    params = FactorScoreBacktestParams(**params_dict)

    ref_score = pd.read_parquet(ROUND / "factors/DTLC_RL/score.parquet")
    ref_score.index = pd.to_datetime(ref_score.index)

    bench_dir = cache / BENCH_CODE
    nav_path = bench_dir / "long_nav.parquet"
    if not nav_path.exists():
        hy_score = build_hyv3_score(ref_score.index)
        cov = hy_score.notna().mean(axis=1).mean()
        print(f"[hyv3] score panel {hy_score.shape}, coverage_mean={cov:.4f}")
        run_score_backtest(hy_score, bench_dir, params, write_legacy=False)
        print(f"[hyv3] 基准回测产物 → {bench_dir}")

    bench_nav = pd.read_parquet(nav_path).iloc[:, 0]
    bench_nav.index = pd.to_datetime(bench_nav.index)

    rows = []
    navs = {"HY_V3(基准)": bench_nav}
    for code in FACTORS:
        f_nav = pd.read_parquet(ROUND / f"factors/{code}/long_nav.parquet").iloc[:, 0]
        f_nav.index = pd.to_datetime(f_nav.index)
        idx = f_nav.index.intersection(bench_nav.index)
        rel = (f_nav.loc[idx] / bench_nav.loc[idx])
        rel = rel / rel.iloc[0]
        navs[code] = f_nav
        years = sorted(set(idx.year))
        yearly = {}
        for y in years:
            seg = rel[rel.index.year == y]
            if len(seg) > 1:
                yearly[y] = seg.iloc[-1] / seg.iloc[0] - 1.0
        n_years = (idx[-1] - idx[0]).days / 365.25
        rows.append({
            "factor": code,
            "rel_cum": rel.iloc[-1] - 1.0,
            "rel_ann": rel.iloc[-1] ** (1.0 / n_years) - 1.0,
            **{f"y{y}": v for y, v in yearly.items()},
        })

    table = pd.DataFrame(rows).set_index("factor")
    table.to_csv(cache / "dtlc_vs_hyv3_excess.csv", float_format="%.4f")
    pd.set_option("display.width", 220)
    print("\n=== DTLC 各因子相对华源V3多头的超额 (同参数 Top10%, 含费率, 2019-01~2025-11) ===")
    print(table.to_string(float_format=lambda x: f"{x*100:+.1f}%"))

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.font_manager import FontProperties

        fig, axes = plt.subplots(2, 1, figsize=(12, 10), sharex=True)
        for name, nav in navs.items():
            style = {"linewidth": 2.2, "color": "black"} if name.startswith("HY_V3") else {"linewidth": 1.2}
            axes[0].plot(nav.index, nav.values, label=name, **style)
        axes[0].set_title("Long NAV: DTLC factors vs HY scores_v3 (same params, top decile)")
        axes[0].legend(fontsize=8)
        axes[0].grid(alpha=0.3)
        for code in FACTORS:
            f_nav = navs[code]
            idx = f_nav.index.intersection(bench_nav.index)
            rel = f_nav.loc[idx] / bench_nav.loc[idx]
            rel = rel / rel.iloc[0]
            axes[1].plot(rel.index, rel.values, label=f"{code}/HY_V3", linewidth=1.2)
        axes[1].axhline(1.0, color="black", linewidth=0.8)
        axes[1].set_title("Relative NAV vs HY_V3 benchmark")
        axes[1].legend(fontsize=8)
        axes[1].grid(alpha=0.3)
        fig.tight_layout()
        fig.savefig(cache / "dtlc_vs_hyv3_nav.png", dpi=130)
        print(f"[hyv3] 对比图 → {cache / 'dtlc_vs_hyv3_nav.png'}")
    except Exception as exc:  # 图失败不阻塞表格结论
        print(f"[hyv3] 绘图跳过: {exc}")


if __name__ == "__main__":
    main()
