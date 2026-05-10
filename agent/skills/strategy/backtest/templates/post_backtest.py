"""
post_backtest.py — 回测后处理模板
职责: Phase A 输出 → 标准化统计 + 图表 + 报告
生成方式: agent 复制此模板到 rounds/r{N}/, 仅需定制标 [CUSTOMIZE] 的函数

== 禁止自写 matplotlib 画图 ==
图表必须调用 quant_core.report.blocks.* 标准积木, 不得绕过。
generate_charts() 已开箱即用, agent 无需修改图表部分。

输入: _nav_table.csv, _backtest_config.json,
      position_weights.parquet, benchmark_nav.csv, factor.parquet(因子策略)
输出: nav.csv, statistic_*.csv, daily_returns.csv, charts/*.png,
      BACKTEST_REPORT.md, _metadata.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve()
while not (ROOT / "quant_core").exists():
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from quant_core.factor.ops.engine.metrics import compute_annual_metrics, compute_metrics
from quant_core.factor.ops.report.blocks.equity import combined_nav_chart, short_nav_chart, long_short_nav_chart
from quant_core.factor.ops.report.blocks.factor import cumulative_ic_chart, groups_nav_chart, groups_cumulative_bar
from quant_core.factor.ops.report.blocks.table import annual_heatmap, annual_table_actual, annual_table_diff
from quant_core.factor.ops.report.blocks.diagnostic import funnel_chart

ROUND_DIR = Path(__file__).resolve().parent


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 加载 Phase A 输出 (不需要修改)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def load_config() -> dict:
    with open(ROUND_DIR / "_backtest_config.json") as f:
        return json.load(f)


def load_nav_table() -> pd.DataFrame:
    return pd.read_csv(ROUND_DIR / "_nav_table.csv", index_col=0, parse_dates=True)


def load_benchmark() -> pd.Series | None:
    bm_path = ROUND_DIR / "benchmark_nav.csv"
    if not bm_path.exists():
        return None
    bm = pd.read_csv(bm_path, parse_dates=["date"], index_col="date")
    col = "nav" if "nav" in bm.columns else bm.columns[0]
    s = bm[col].astype(float)
    return s / s.iloc[0]


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# [CUSTOMIZE] nav.csv 生成 — agent 根据策略类型适配
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def generate_nav_csv(nav_table: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """
    [CUSTOMIZE] 从引擎 nav_table 生成标准 nav.csv。

    因子策略: 需含 long_cost, long_gross, short_cost, short_gross, ls_cost, ls_gross 列
    择时策略: 需含 long_cost 列, short/ls 列可选

    默认实现: 从 nav_table 的 nav 列生成 long_cost, 其余列如有则透传。
    Agent 按策略类型定制此函数。
    """
    out = pd.DataFrame(index=nav_table.index)
    out.index.name = "date"

    if "long_cost" in nav_table.columns:
        out["long_cost"] = nav_table["long_cost"]
    elif "nav" in nav_table.columns:
        out["long_cost"] = nav_table["nav"]
    else:
        out["long_cost"] = nav_table.iloc[:, 0]

    for col in ["long_gross", "short_cost", "short_gross", "ls_cost", "ls_gross"]:
        if col in nav_table.columns:
            out[col] = nav_table[col]

    out.to_csv(ROUND_DIR / "nav.csv")
    return out


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 通用统计 (不需要修改)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def generate_statistics(nav_series: pd.Series, ic_df: pd.DataFrame | None, cfg: dict):
    m = compute_metrics(nav_series)
    ann = compute_annual_metrics(nav_series)

    stat_all = {
        "ann_ret": round(m["ann_ret"], 4),
        "total_ret": round(m.get("total_ret", m.get("final_equity", 1) - 1), 4),
        "max_dd": round(m["max_dd"], 4),
        "sharp": round(m["sharpe"], 2),
        "carlmar": round(m["calmar"], 2),
        "n_years": round(m["n_years"], 1),
        "ann_vol": round(m["ann_vol"], 4),
        "rank_ic": round(ic_df["rank_ic"].mean(), 4) if ic_df is not None else None,
        "rank_icir": round(
            ic_df["rank_ic"].mean() / ic_df["rank_ic"].std(), 4
        ) if ic_df is not None and ic_df["rank_ic"].std() > 0 else None,
        "win_rate": round(m.get("win_rate", 0), 4),
    }
    pd.DataFrame([stat_all]).to_csv(ROUND_DIR / "statistic_all.csv", index=False)

    ann_out = pd.DataFrame({
        "year": ann.index,
        "total_ret": ann["ann_ret"].round(4),
        "max_dd": ann["max_dd"].round(4),
        "sharp": ann["sharpe"].round(2),
        "carlmar": ann["calmar"].round(2),
        "ann_vol": ann.get("ann_vol", pd.Series(dtype=float)).round(4),
    })
    if ic_df is not None:
        try:
            ic_dated = ic_df.set_index("date") if "date" in ic_df.columns else ic_df
            ic_by_year = ic_dated.groupby(ic_dated.index.year)["rank_ic"].mean()
            ann_out["rank_ic"] = ann_out["year"].map(ic_by_year).round(4)
        except Exception:
            pass
    ann_out.to_csv(ROUND_DIR / "statistic_by_year.csv", index=False)


def generate_daily_returns(nav_table: pd.DataFrame, cfg: dict):
    bm_nav = load_benchmark()

    nav_col = "nav" if "nav" in nav_table.columns else nav_table.columns[0]
    long_ret = nav_table[nav_col].pct_change()
    daily = pd.DataFrame({"date": long_ret.index, "long_ret": long_ret.round(6).values})
    daily = daily.iloc[1:].reset_index(drop=True)

    if bm_nav is not None:
        bm_ret = bm_nav.pct_change()
        daily["benchmark_ret"] = bm_ret.reindex(long_ret.index).iloc[1:].round(6).values
        daily["excess_ret"] = (daily["long_ret"] - daily["benchmark_ret"]).round(6)

    daily.to_csv(ROUND_DIR / "daily_returns.csv", index=False)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# [CUSTOMIZE] 因子策略专属 — agent 填充分组回测和 IC 计算
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def generate_factor_outputs(nav_table: pd.DataFrame, cfg: dict):
    """
    [CUSTOMIZE] 因子策略: groups, ic_series, period_returns, factor_ic_stats。
    Agent 需从 factor.parquet + prices 计算分组净值和 IC 时序。
    """
    pass  # agent 填充


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# [CUSTOMIZE] 择时策略专属
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def generate_timing_outputs(nav_table: pd.DataFrame, cfg: dict):
    """[CUSTOMIZE] 择时策略: turnover, position_summary, signal。"""
    weights_path = ROUND_DIR / "position_weights.parquet"
    if not weights_path.exists():
        return

    weights = pd.read_parquet(weights_path)
    turnover = weights.diff().abs().sum(axis=1) / 2
    turnover.to_frame("turnover").to_csv(ROUND_DIR / "turnover.csv")

    pos_summary = pd.DataFrame({
        "date": weights.index,
        "n_positions": (weights.abs() > 1e-10).sum(axis=1).values,
        "top1_weight": weights.abs().max(axis=1).values.round(4),
        "gross_exposure": weights.abs().sum(axis=1).values.round(4),
        "net_exposure": weights.sum(axis=1).values.round(4),
    })
    pos_summary.to_csv(ROUND_DIR / "position_summary.csv", index=False)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 图表 — 开箱即用, 禁止修改, 禁止自写 matplotlib
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def generate_charts(nav_table: pd.DataFrame, cfg: dict):
    """
    生成标准图表, 调用 quant_core.report.blocks.* 积木函数。

    ★ 禁止修改此函数  ★ 禁止自写 matplotlib 画图 ★

    固定输出 (详见 block_presets.yaml):
      通用必选: long_nav.png, short_nav.png, long_short_nav.png,
               funnel.png, annual_table_actual.png,
               annual_table_diff.png, annual_heatmap.png
      因子额外: groups_nav.png, groups_cum.png, cumulative_ic.png
      择时额外: pool_size.png, position_timeline.png
    """
    charts_dir = ROUND_DIR / "charts"
    charts_dir.mkdir(exist_ok=True)

    nav_col = "nav" if "nav" in nav_table.columns else nav_table.columns[0]
    nav_series = nav_table[nav_col]
    bm_series = load_benchmark()
    is_end = cfg.get("is_end")
    strategy_name = cfg.get("strategy_name", "")
    bm_name = cfg.get("benchmark_code", "")

    # 加载 nav.csv 读取多空净值 (如果存在)
    nav_csv_path = ROUND_DIR / "nav.csv"
    long_equity = nav_series
    short_equity = None
    ls_equity = None
    if nav_csv_path.exists():
        nav_df = pd.read_csv(nav_csv_path, index_col=0, parse_dates=True)
        if "long_cost" in nav_df.columns:
            long_equity = nav_df["long_cost"]
        if "short_cost" in nav_df.columns:
            short_equity = nav_df["short_cost"]
        if "ls_cost" in nav_df.columns:
            ls_equity = nav_df["ls_cost"]

    # ── 1. 多头合并净值图 (long_nav.png) ──────────────────────
    #   主图: 多头净值(左轴) + 基准(左轴) + 超额收益(右轴)
    #   副图: 多头回撤面积
    combined_nav_chart(
        equity=long_equity,
        benchmark=bm_series,
        strategy_name=strategy_name,
        benchmark_name=bm_name,
        is_end=is_end,
        out_path=charts_dir / "long_nav.png",
    )

    # ── 2. 空头净值图 (short_nav.png) ────────────────────────
    #   有空头数据: 主图+副图同 long_nav 样式
    #   无空头: 输出空白占位图
    short_nav_chart(
        short_equity=short_equity,
        benchmark=bm_series,
        strategy_name=strategy_name,
        benchmark_name=bm_name,
        is_end=is_end,
        out_path=charts_dir / "short_nav.png",
    )

    # ── 3. 多空对比图 (long_short_nav.png) ────────────────────
    #   有空头: 主图三线(多头红/空头蓝/多空深色), 副图多空回撤
    #   无空头: 输出空白占位图
    long_short_nav_chart(
        long_equity=long_equity,
        short_equity=short_equity,
        ls_equity=ls_equity,
        strategy_name=strategy_name,
        is_end=is_end,
        out_path=charts_dir / "long_short_nav.png",
    )

    # ── 4. 选股漏斗 (funnel.png) ──────────────────────────────
    layer_counts = generate_funnel_data(cfg)
    if layer_counts:
        funnel_chart(layer_counts, is_end=is_end, out_path=charts_dir / "funnel.png")

    # ── 5. 年度实际业绩表 (annual_table_actual.png) ───────────
    stat_by_year_path = ROUND_DIR / "statistic_by_year.csv"
    stat_all_path = ROUND_DIR / "statistic_all.csv"
    if stat_by_year_path.exists():
        stat_by_year = pd.read_csv(stat_by_year_path)
        stat_all = pd.read_csv(stat_all_path) if stat_all_path.exists() else None
        annual_table_actual(
            stat_by_year, stat_all=stat_all,
            benchmark_name=bm_name,
            is_end=is_end,
            title=f"{strategy_name} — 年度实际业绩表",
            out_path=charts_dir / "annual_table_actual.png",
        )

    # ── 6. 差距矩阵 (annual_table_diff.png) ──────────────────
    spec_by_year = generate_spec_comparison_data(cfg)
    if stat_by_year_path.exists() and spec_by_year is not None:
        stat_by_year = pd.read_csv(stat_by_year_path)
        annual_table_diff(
            stat_by_year, spec_by_year=spec_by_year,
            title=f"{strategy_name} — 差距矩阵 (实际 vs SPEC)",
            out_path=charts_dir / "annual_table_diff.png",
        )

    # ── 7. 月度收益热力图 (annual_heatmap.png) ────────────────
    daily_ret_path = ROUND_DIR / "daily_returns.csv"
    if daily_ret_path.exists():
        dr = pd.read_csv(daily_ret_path, parse_dates=["date"])
        ret_col = "long_ret" if "long_ret" in dr.columns else dr.columns[1]
        ret_series = pd.Series(dr[ret_col].values, index=dr["date"])
        annual_heatmap(
            ret_series,
            title=f"{strategy_name} 月度收益热力图",
            out_path=charts_dir / "annual_heatmap.png",
        )

    # ── 因子额外 ─────────────────────────────────────────────
    if cfg.get("strategy_type") == "factor":
        # groups_nav.png — 分组净值 (combined_nav 样式, 颜色深浅)
        for n in [10, 5, 20]:
            gp = ROUND_DIR / f"groups_{n}.csv"
            if gp.exists():
                groups = pd.read_csv(gp, index_col=0, parse_dates=True)
                groups_nav_chart(
                    groups,
                    benchmark=bm_series,
                    benchmark_name=bm_name,
                    is_end=is_end,
                    strategy_name=strategy_name,
                    out_path=charts_dir / "groups_nav.png",
                )
                # groups_cum.png — 分组累计收益柱状图
                groups_cumulative_bar(
                    groups,
                    title=f"{strategy_name} {n}分组累计收益",
                    out_path=charts_dir / "groups_cum.png",
                )
                break

        # cumulative_ic.png
        ic_path = ROUND_DIR / "ic_series.csv"
        if ic_path.exists():
            ic = pd.read_csv(ic_path, parse_dates=["date"])
            ic_col = "rank_ic" if "rank_ic" in ic.columns else ic.columns[-1]
            cumulative_ic_chart(
                pd.Series(ic[ic_col].values, index=ic["date"]),
                out_path=charts_dir / "cumulative_ic.png",
            )

    # ── 择时额外 ─────────────────────────────────────────────
    if cfg.get("strategy_type") in ("timing", "hybrid"):
        from quant_core.factor.ops.report.blocks.diagnostic import pool_size_chart, position_timeline_chart

        pool_data = generate_pool_size_data(cfg)
        if pool_data:
            pool_size_chart(**pool_data, out_path=charts_dir / "pool_size.png")

        pos_data = generate_position_timeline_data(cfg)
        if pos_data:
            position_timeline_chart(**pos_data, out_path=charts_dir / "position_timeline.png")


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# [CUSTOMIZE] 策略专属数据提取 — agent 按需填充
# 返回 None 表示跳过该图表
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def generate_funnel_data(cfg: dict) -> dict[str, pd.Series] | None:
    """[CUSTOMIZE] 返回漏斗各层股票数时序, 如 {"L0 上市池": series, "L1 流动性": series}"""
    return None


def generate_spec_comparison_data(cfg: dict) -> pd.DataFrame | None:
    """[CUSTOMIZE] 返回 SPEC 预期分年度统计 DataFrame (需含 year, spec_total_ret 等列)"""
    return None


def generate_pool_size_data(cfg: dict) -> dict | None:
    """[CUSTOMIZE] 返回 {"pool_total": series, "selected": series, "target_n": int}"""
    return None


def generate_position_timeline_data(cfg: dict) -> dict | None:
    """[CUSTOMIZE] 返回 {"position_level": series, "signal_data": {名称: series}}"""
    return None


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 报告 — 开箱即用
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def generate_report(nav_series: pd.Series, cfg: dict):
    """生成 BACKTEST_REPORT.md, 嵌入所有已生成的图表。"""
    m = compute_metrics(nav_series)
    charts_dir = ROUND_DIR / "charts"
    chart_files = sorted(charts_dir.glob("*.png")) if charts_dir.exists() else []

    strategy_name = cfg.get("strategy_name", "unknown")
    lines = [
        f"# BACKTEST_REPORT — {strategy_name}",
        "",
        f"> 生成时间: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M')}",
        f"> 策略类型: {cfg.get('strategy_type', '')}",
        f"> 回测区间: {cfg.get('backtest_start', '')} ~ {cfg.get('backtest_end', '')}",
        f"> 基准: {cfg.get('benchmark_code', '')}",
        f"> 费率: {cfg.get('fee_bps', '')} bps",
        "",
        "## 核心指标",
        "",
        "| 指标 | 值 |",
        "|------|-----|",
        f"| 年化收益 | {m['ann_ret']:.2%} |",
        f"| 年化波动 | {m['ann_vol']:.2%} |",
        f"| Sharpe | {m['sharpe']:.2f} |",
        f"| Calmar | {m['calmar']:.2f} |",
        f"| 最大回撤 | {m['max_dd']:.2%} |",
        f"| 胜率 | {m.get('win_rate', 0):.2%} |",
        "",
    ]

    for chart in chart_files:
        label = chart.stem.replace("_", " ").title()
        lines.append(f"## {label}")
        lines.append("")
        lines.append(f"![{label}](charts/{chart.name})")
        lines.append("")

    stat_all_path = ROUND_DIR / "statistic_all.csv"
    if stat_all_path.exists():
        lines.append("## 全区间统计")
        lines.append("")
        lines.append(pd.read_csv(stat_all_path).to_markdown(index=False))
        lines.append("")

    stat_by_year_path = ROUND_DIR / "statistic_by_year.csv"
    if stat_by_year_path.exists():
        lines.append("## 分年度统计")
        lines.append("")
        lines.append(pd.read_csv(stat_by_year_path).to_markdown(index=False))
        lines.append("")

    output_files = sorted(f.name for f in ROUND_DIR.iterdir()
                          if f.is_file() and f.suffix in (".csv", ".parquet", ".json", ".md", ".py"))
    lines.append("## 输出文件")
    lines.append("")
    for f in output_files:
        lines.append(f"- `{f}`")
    if charts_dir.exists():
        for f in sorted(charts_dir.glob("*.png")):
            lines.append(f"- `charts/{f.name}`")

    (ROUND_DIR / "BACKTEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 元数据
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def update_metadata(cfg: dict):
    meta_path = ROUND_DIR / "_metadata.json"
    existing = {}
    if meta_path.exists():
        with open(meta_path) as f:
            existing = json.load(f)

    existing.update({
        "strategy_type": cfg.get("strategy_type", ""),
        "benchmark_code": cfg.get("benchmark_code", ""),
        "rebalance_freq": cfg.get("rebalance_freq", ""),
        "backtest_start": cfg.get("backtest_start", ""),
        "backtest_end": cfg.get("backtest_end", ""),
    })
    existing.setdefault("phases", {})["backtest"] = "done"

    with open(meta_path, "w") as f:
        json.dump(existing, f, indent=2, ensure_ascii=False)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 主流程
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def main():
    cfg = load_config()
    nav_table = load_nav_table()

    nav_col = "nav" if "nav" in nav_table.columns else nav_table.columns[0]
    nav_series = nav_table[nav_col]

    # 1. nav.csv
    generate_nav_csv(nav_table, cfg)

    # 2. 通用统计
    ic_df = None
    if cfg.get("strategy_type") == "factor" and (ROUND_DIR / "ic_series.csv").exists():
        ic_df = pd.read_csv(ROUND_DIR / "ic_series.csv", parse_dates=["date"])
    generate_statistics(nav_series, ic_df, cfg)
    generate_daily_returns(nav_table, cfg)

    # 3. 策略类型专属
    if cfg.get("strategy_type") == "factor":
        generate_factor_outputs(nav_table, cfg)
    elif cfg.get("strategy_type") in ("timing", "hybrid"):
        generate_timing_outputs(nav_table, cfg)

    # 4. 图表 (开箱即用, 调用标准积木)
    generate_charts(nav_table, cfg)

    # 5. 报告
    generate_report(nav_series, cfg)

    # 6. 元数据
    update_metadata(cfg)

    print(f"post_backtest 完成: {ROUND_DIR}")
    files = list(ROUND_DIR.glob("*.csv")) + list(ROUND_DIR.glob("*.parquet"))
    charts = list((ROUND_DIR / "charts").glob("*.png")) if (ROUND_DIR / "charts").exists() else []
    print(f"  输出文件: {len(files)} 个, 图表: {len(charts)} 张")


if __name__ == "__main__":
    main()
