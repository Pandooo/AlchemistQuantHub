"""Phase A backtest pipeline — 通用入口脚本.

以 FactorRunner.run_many() 为核心引擎 (拓扑排序 + 共享 data_loader),
通过 on_factor_done 回调完成每个因子的产物落地 + 报告 + 图表.
完成后写 _summary.csv + 更新 _metadata.json.

用法:
    .venv/bin/python3 agent/skills/factor/backtest/scripts/run_pipeline.py \\
        --factor-py factor/research/{user}/{name}/exploration/factor.py \\
        --round-dir factor/research/{user}/{name}/rounds/r{N} \\
        --spec-md   factor/research/{user}/{name}/SPEC.md \\
        [--start 2010-01-01] [--end 2023-12-31] \\
        [--horizons 21,63,126] [--n-groups 10] \\
        [--universe all_market] \\
        [--user panyue] [--factor-name my_factor] \\
        [--stage research] \\
        [--filter MAIN_FACTOR]

    start/end 不传则从 SPEC.md §2.1 自动解析.
    user/factor-name 不传则从 factor-py 路径推断.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.factor.runner import FactorRunner, _parse_spec_dates
from quant_core.factor.registry import load_factor_classes
from quant_core.data.universe import Universe
from quant_core.utils.round_manager import save_round_metadata

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))
from charts import render_factor_charts  # noqa: E402
from sanity_check import run_all_checks, render_markdown_section  # noqa: E402


def _info(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _infer_user_and_name(factor_py: Path) -> tuple[str, str]:
    parts = factor_py.resolve().parts
    try:
        idx = parts.index("research")
        return parts[idx + 1], parts[idx + 2]
    except (ValueError, IndexError):
        return "default", factor_py.stem


def _coerce_universe(name: str) -> Universe:
    mapping = {
        "all_market": Universe.all_market, "all": Universe.all_market,
        "hs300": Universe.hs300, "csi300": Universe.hs300,
        "csi500": Universe.csi500, "csi1000": Universe.csi1000,
    }
    factory = mapping.get(name.lower())
    if factory is None:
        raise ValueError(f"未知 universe: {name!r}; 支持 {list(mapping)}")
    return factory()


# ─────────────────────────────────────────────────────────────
# on_factor_done 回调: 产物落地 + quick_check + sanity + report + charts
# ─────────────────────────────────────────────────────────────


def _save_artifacts(
    result, factor_dir: Path, round_dir: Path, horizons: tuple[int, ...],
) -> None:
    # score.parquet 已由 run_many 内部落地, 这里只保存其余产物
    result.coverage_series.to_frame(name="coverage").to_parquet(
        factor_dir / "coverage_series.parquet"
    )
    for h in horizons:
        if h in result.forward_returns:
            shared = round_dir / f"_shared_forward_returns_{h}d.parquet"
            target = factor_dir / f"forward_returns_{h}d.parquet"
            if not shared.exists():
                result.forward_returns[h].astype("float32").to_parquet(shared)
            if target.exists() or target.is_symlink():
                target.unlink()
            try:
                os.link(shared, target)
            except OSError:
                import shutil
                shutil.copy(shared, target)
        ic_payload = result.ic.get(h, {})
        ic_series = ic_payload.get("ic_series")
        if ic_series is not None:
            ic_series.to_frame(name=f"ic_{h}d").to_parquet(
                factor_dir / f"ic_{h}d.parquet"
            )
        g = result.groups.get(h, {})
        if "group_navs" in g:
            g["group_navs"].to_parquet(factor_dir / f"groups_{h}d_group_navs.parquet")
        if "group_returns" in g:
            g["group_returns"].to_parquet(factor_dir / f"groups_{h}d_group_returns.parquet")
        if "long_short_nav" in g:
            g["long_short_nav"].to_frame(name="long_short_nav").to_parquet(
                factor_dir / f"groups_{h}d_long_short_nav.parquet"
            )
        if "long_short_returns" in g:
            g["long_short_returns"].to_frame(name="long_short_returns").to_parquet(
                factor_dir / f"groups_{h}d_long_short_returns.parquet"
            )


def _compute_summary(result, horizons: tuple[int, ...]) -> dict:
    fv = result.factor_values
    coverage = float(fv.notna().mean().mean())
    avg_ic = {f"{h}d": float(result.ic[h]["ic_mean"]) for h in horizons if h in result.ic}
    icir = {f"{h}d": float(result.ic[h]["ic_ir"]) for h in horizons if h in result.ic}
    icir_ann = {f"{h}d": float(result.annualized_icir[h]) for h in horizons if h in result.annualized_icir}
    h_main = horizons[0]
    ls_nav = result.groups.get(h_main, {}).get("long_short_nav")
    ls_ret = result.groups.get(h_main, {}).get("long_short_returns")
    ls_total = float(ls_nav.iloc[-1] - 1.0) if ls_nav is not None else float("nan")
    n_periods = len(ls_ret) if ls_ret is not None else 0
    ppy = 252.0 / h_main if h_main else 12
    ls_ann_ret = float((1 + ls_total) ** (ppy / max(n_periods, 1)) - 1) if ls_total > -1 else float("nan")
    ls_sharpe = float(ls_ret.mean() / ls_ret.std() * np.sqrt(ppy)) if ls_ret is not None and ls_ret.std() > 0 else float("nan")
    ls_max_dd = float((ls_nav / ls_nav.cummax() - 1).min()) if ls_nav is not None else float("nan")
    ls_calmar = ls_ann_ret / abs(ls_max_dd) if ls_max_dd and abs(ls_max_dd) > 1e-6 else float("nan")
    g_navs = result.groups.get(h_main, {}).get("group_navs")
    long_excess = float("nan")
    if g_navs is not None and g_navs.shape[1] >= 2:
        top_id = result.groups[h_main].get("top_group_id", g_navs.shape[1] - 1)
        long_ret = g_navs.iloc[:, top_id].iloc[-1] - 1.0
        eq_ret = g_navs.mean(axis=1).iloc[-1] - 1.0
        long_excess = float((1 + (long_ret - eq_ret)) ** (ppy / max(n_periods, 1)) - 1)
    return {
        "coverage": coverage, "missing_rate": 1.0 - coverage,
        "factor_min": float(fv.min().min()) if fv.size else float("nan"),
        "factor_max": float(fv.max().max()) if fv.size else float("nan"),
        "factor_mean": float(fv.mean().mean()) if fv.size else float("nan"),
        "avg_window_ic": avg_ic, "icir_window": icir, "annualized_icir": icir_ann,
        "long_short_total_return": ls_total,
        "long_short_annualized_return": ls_ann_ret,
        "long_short_sharpe": ls_sharpe,
        "long_short_max_drawdown": ls_max_dd,
        "long_short_calmar": ls_calmar,
        "long_annualized_excess": long_excess,
    }


def _write_quick_check(
    result, factor_cls, factor_dir: Path,
    horizons: tuple[int, ...], start: str, end: str, n_groups: int,
) -> dict:
    md = factor_cls.metadata()
    summary = _compute_summary(result, horizons)
    fv = result.factor_values
    h_main = horizons[0]

    hist_vals = fv.values.flatten()
    hist_vals = hist_vals[~np.isnan(hist_vals)]
    if len(hist_vals) > 0:
        hist, bins = np.histogram(hist_vals, bins=50)
        histogram = {"bins": bins.tolist(), "counts": hist.tolist()}
    else:
        histogram = {"bins": [], "counts": []}

    last_col = fv.iloc[-1].dropna()
    statistics = {
        "histogram": histogram,
        "coverage_series": {
            "dates": [str(d) for d in result.coverage_series.index],
            "values": result.coverage_series.tolist(),
        },
        "latest_distribution": {
            "top": [[str(s), float(v)] for s, v in last_col.nlargest(10).items()],
            "bottom": [[str(s), float(v)] for s, v in last_col.nsmallest(10).items()],
        },
        "monotonicity": {
            f"{h}d": float(result.groups.get(h, {}).get("monotonicity", float("nan")))
            for h in horizons
        },
    }

    ic_main = result.ic.get(h_main, {})
    ic_series = ic_main.get("ic_series")
    ic_field = {}
    if ic_series is not None:
        ic_field = {
            "horizon": h_main, "label": f"{h_main}日窗口",
            "series": {
                "dates": [str(d) for d in ic_series.index],
                "values": ic_series.tolist(),
                "cumulative": ic_series.cumsum().tolist(),
            },
            "t_stat": float(ic_main.get("ic_t", float("nan"))),
            "n_periods": int(ic_main.get("ic_n", 0)),
        }

    returns_field = {}
    for h in horizons:
        gn = result.groups.get(h, {}).get("group_navs")
        if gn is not None:
            returns_field[f"group_nav_{h}d"] = {
                "dates": [str(d) for d in gn.index],
                "groups_nav": gn.T.values.tolist(),
            }

    performance = {}
    for h in horizons:
        gn = result.groups.get(h, {}).get("group_navs")
        if gn is None:
            continue
        ppy = 252.0 / h
        rows = []
        for i in range(gn.shape[1]):
            nav = gn.iloc[:, i]
            ret = nav.pct_change().dropna()
            ann = float(nav.iloc[-1] ** (ppy / max(len(nav), 1)) - 1) if nav.iloc[-1] > 0 else float("nan")
            sharpe = float(ret.mean() / ret.std() * np.sqrt(ppy)) if ret.std() > 0 else float("nan")
            max_dd = float((nav / nav.cummax() - 1).min())
            calmar = ann / abs(max_dd) if abs(max_dd) > 1e-6 else float("nan")
            rows.append({"group": f"Q{i+1}", "ann_return": ann, "sharpe": sharpe, "max_dd": max_dd, "calmar": calmar})
        performance[f"group_{h}d"] = rows

    qc = {
        "ok": True,
        "metadata": {
            "factor_code": md.factor_code, "factor_name": md.factor_name,
            "category": md.category, "version": md.version,
            "market": md.market, "frequency": md.frequency,
            "author": md.author, "description": md.description,
        },
        "params": {
            "pool": "all_market", "start_date": start, "end_date": end,
            "horizons": list(horizons), "n_groups": n_groups,
            "universe_size": int(fv.shape[1]), "date_count": int(fv.shape[0]),
        },
        "summary": summary, "statistics": statistics,
        "ic": ic_field, "returns": returns_field, "performance": performance,
        "checks": {
            "syntax": "passed", "template": "passed", "shape": "passed",
            "correlation_with_reference_value": None,
            "suspect": False, "suspect_breaches": [],
        },
    }
    (factor_dir / "factor_quick_check.json").write_text(
        json.dumps(qc, ensure_ascii=False, indent=2, default=str)
    )
    return qc


def _run_sanity(result, qc: dict, factor_dir: Path, horizons: tuple[int, ...]) -> str:
    h_main = horizons[0]
    s = qc["summary"]
    metrics = {
        "rank_ic_mean": s["avg_window_ic"].get(f"{h_main}d", float("nan")),
        "rank_icir": s["annualized_icir"].get(f"{h_main}d", float("nan")),
        "ls_annual": s["long_short_annualized_return"],
        "ls_sharpe": s["long_short_sharpe"],
        "ls_calmar": s["long_short_calmar"],
        "long_annual": s["long_annualized_excess"],
    }
    g_navs = result.groups.get(h_main, {}).get("group_navs")
    ic_series = result.ic.get(h_main, {}).get("ic_series")
    if g_navs is None or ic_series is None:
        return "(sanity_check 跳过: 无 groups/ic)"
    report = run_all_checks(group_nav=g_navs, ic_series=ic_series, metrics=metrics, ascending=False)
    md_text = render_markdown_section(report)
    qc["checks"]["suspect"] = report.get("has_suspect", False)
    qc["checks"]["suspect_breaches"] = report.get("suspect_breaches", [])
    (factor_dir / "factor_quick_check.json").write_text(
        json.dumps(qc, ensure_ascii=False, indent=2, default=str)
    )
    return md_text


def _render_report(qc: dict, sanity_md: str, factor_dir: Path, horizons: tuple[int, ...]) -> None:
    md = qc["metadata"]
    s = qc["summary"]
    h_main = horizons[0]
    ic_main = s["avg_window_ic"].get(f"{h_main}d", float("nan"))
    icir_main = s["annualized_icir"].get(f"{h_main}d", float("nan"))

    lines = [
        f"# FACTOR_REPORT — {md['factor_code']}",
        "",
        f"> 因子名: {md['factor_name']}",
        f"> 分类: {md['category']}  频率: {md['frequency']}  作者: {md['author']}",
        f"> 版本: {md['version']}",
        f"> 区间: {qc['params']['start_date']} ~ {qc['params']['end_date']}",
        f"> 调仓日数: {qc['params']['date_count']}  universe: {qc['params']['universe_size']}",
        "",
        f"## §1 核心指标 (h={h_main}d)",
        "",
        "| 指标 | 值 |", "|---|---|",
        f"| IC 均值 | {ic_main:+.4f} |",
        f"| 年化 IC_IR | {icir_main:+.4f} |",
        f"| 多空总收益 | {s['long_short_total_return']:+.4f} |",
        f"| 多空年化 | {s['long_short_annualized_return']:+.4f} |",
        f"| 多空 Sharpe | {s['long_short_sharpe']:+.4f} |",
        f"| 多空最大回撤 | {s['long_short_max_drawdown']:.4f} |",
        f"| 多空 Calmar | {s['long_short_calmar']:+.4f} |",
        f"| 多头年化超额 | {s['long_annualized_excess']:+.4f} |",
        f"| 覆盖率 | {s['coverage']:.4f} |",
        "",
        "## §2 各 horizon IC",
        "",
        "| h | IC 均值 | IC IR | 年化 IC_IR |", "|---|---|---|---|",
    ]
    for h in horizons:
        mean = s["avg_window_ic"].get(f"{h}d", float("nan"))
        ir = s["icir_window"].get(f"{h}d", float("nan"))
        ann = s["annualized_icir"].get(f"{h}d", float("nan"))
        lines.append(f"| {h} | {mean:+.4f} | {ir:+.4f} | {ann:+.4f} |")
    lines += [
        "", "## §3 分组单调性", "",
        "| h | monotonicity |", "|---|---|",
    ]
    for h in horizons:
        m = qc["statistics"]["monotonicity"].get(f"{h}d", float("nan"))
        lines.append(f"| {h} | {m:+.4f} |")
    lines += ["", "## §4 业务嗅探", "", sanity_md, "## §5 charts", ""]
    for name in ("cumulative_ic", "groups_nav", "long_short_nav", "annual_heatmap", "factor_distribution", "coverage_series"):
        lines.append(f"- charts/{name}.png")
    lines.append("")
    (factor_dir / "FACTOR_REPORT.md").write_text("\n".join(lines))


def _fmt_report(value) -> str:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return "-"
    if np.isnan(f):
        return "-"
    return f"{f:+.4f}"


def _render_round_report(
    round_dir: Path,
    summaries: list[dict],
    horizons: tuple[int, ...],
    *,
    has_strategy_py: bool,
    strategy_phase: str,
) -> None:
    """生成 round 顶层 BACKTEST_REPORT.md, 供 validate/align/standard 统一消费."""
    h_main = horizons[0]
    suspect_rows = [r for r in summaries if r.get("suspect")]
    lines = [
        "# BACKTEST_REPORT",
        "",
        "## §1 概览",
        "",
        f"- Phase A 因子数: {len(summaries)}",
        f"- 主 horizon: {h_main}d",
        f"- Phase B: {strategy_phase}",
        "",
        "## §2 因子核心结果",
        "",
        "| factor_code | origin | IC | ICIR | LS 年化 | Sharpe | MaxDD | suspect |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in summaries:
        lines.append(
            f"| [{row['factor_code']}](factors/{row['factor_code']}/FACTOR_REPORT.md) "
            f"| {row.get('origin', '-')} "
            f"| {_fmt_report(row.get('ic_mean'))} "
            f"| {_fmt_report(row.get('icir'))} "
            f"| {_fmt_report(row.get('ls_ann'))} "
            f"| {_fmt_report(row.get('ls_sharpe'))} "
            f"| {_fmt_report(row.get('ls_max_dd'))} "
            f"| {bool(row.get('suspect'))} |"
        )
    lines += [
        "",
        "## §3 业务嗅探",
        "",
    ]
    if suspect_rows:
        lines.append(f"- SUSPECT: {len(suspect_rows)} 个")
        for row in suspect_rows:
            lines.append(f"- {row['factor_code']}: {row.get('suspect_breaches', [])}")
    else:
        lines.append("- 未触发 SUSPECT")
    lines += [
        "",
        "## §4 策略复现结果",
        "",
    ]
    if has_strategy_py:
        lines.append("- 检测到 strategy.py，但 Phase B runner 尚未接入本脚本，状态标记为 pending。")
        lines.append("- 进入 align/standard 前必须补跑策略产物或移除不需要的 strategy.py。")
    else:
        lines.append("- 无 strategy.py，Phase B 合法跳过。")
    lines += [
        "",
        "## §5 下一步",
        "",
    ]
    if suspect_rows:
        lines.append("- 先排查 SUSPECT 因子，再进入 standard。")
    elif has_strategy_py:
        lines.append("- 补齐 Phase B 策略复现后再进入 align/standard。")
    else:
        lines.append("- Phase A 产物齐全后可进入 align 或 standard。")
    lines.append("")
    (round_dir / "BACKTEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def make_on_factor_done(
    round_dir: Path, horizons: tuple[int, ...],
    start: str, end: str, n_groups: int,
    summaries: list[dict],
):
    """构造 on_factor_done 闭包, 供 run_many 回调."""

    def on_factor_done(cls, result):
        fc = cls.factor_code
        t0 = time.time()
        factor_dir = round_dir / "factors" / fc

        _save_artifacts(result, factor_dir, round_dir, horizons)
        qc = _write_quick_check(result, cls, factor_dir, horizons, start, end, n_groups)
        sanity_md = _run_sanity(result, qc, factor_dir, horizons)
        _render_report(qc, sanity_md, factor_dir, horizons)

        try:
            render_factor_charts(round_dir, fc)
        except Exception as e:  # noqa: BLE001
            _info(f"  charts 失败 {fc}: {e}")

        s = qc["summary"]
        h_main = horizons[0]
        row = {
            "factor_code": fc,
            "origin": getattr(cls, "origin", "unknown"),
            "ic_mean": s["avg_window_ic"].get(f"{h_main}d", float("nan")),
            "icir": s["annualized_icir"].get(f"{h_main}d", float("nan")),
            "ls_ann": s["long_short_annualized_return"],
            "ls_sharpe": s["long_short_sharpe"],
            "ls_max_dd": s["long_short_max_drawdown"],
            "suspect": qc["checks"]["suspect"],
            "suspect_breaches": qc["checks"]["suspect_breaches"],
        }
        summaries.append(row)
        elapsed = time.time() - t0
        flag = "SUSPECT" if row["suspect"] else "OK"
        _info(
            f"  {flag:7} {fc:35} "
            f"ic={row['ic_mean']:+.3f} icir={row['icir']:+.2f} "
            f"ls={row['ls_ann']:+.3f} (post {elapsed:.1f}s)"
        )

    return on_factor_done


# ─────────────────────────────────────────────────────────────
# main
# ─────────────────────────────────────────────────────────────


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase A backtest pipeline (通用入口)")
    ap.add_argument("--factor-py", required=True, help="factor.py 路径")
    ap.add_argument("--round-dir", required=True, help="rounds/r{N} 目录")
    ap.add_argument("--spec-md", required=True, help="SPEC.md 路径")
    ap.add_argument("--start", default="", help="回测起始 (空则从 SPEC 解析)")
    ap.add_argument("--end", default="", help="回测截止 (空则从 SPEC 解析)")
    ap.add_argument("--horizons", default="21,63,126", help="IC horizons (逗号分隔)")
    ap.add_argument("--n-groups", type=int, default=10)
    ap.add_argument("--universe", default="all_market")
    ap.add_argument("--user", default="", help="用户名 (空则从路径推断)")
    ap.add_argument("--factor-name", default="", help="因子名 (空则从路径推断)")
    ap.add_argument("--stage", default="research", choices=["research", "standard"])
    ap.add_argument("--filter", default="", help="只跑 factor_code 含此子串的因子")
    args = ap.parse_args()

    factor_py = Path(args.factor_py).resolve()
    round_dir = Path(args.round_dir).resolve()
    spec_md = Path(args.spec_md).resolve()
    horizons = tuple(int(h) for h in args.horizons.split(","))

    if args.user and args.factor_name:
        user, factor_name = args.user, args.factor_name
    else:
        inferred_user, inferred_name = _infer_user_and_name(factor_py)
        user = args.user or inferred_user
        factor_name = args.factor_name or inferred_name

    start, end = args.start, args.end
    if not start or not end:
        spec_start, spec_end = _parse_spec_dates(spec_md)
        start = start or spec_start or ""
        end = end or spec_end or ""
    if not start or not end:
        print(f"ERROR: 无法确定回测区间 (start={start!r}, end={end!r}); "
              f"请通过 --start/--end 或 SPEC.md §2.1 提供", file=sys.stderr)
        return 1

    universe = _coerce_universe(args.universe)
    score_dir = round_dir / "factors"

    classes = load_factor_classes(str(factor_py))
    if args.filter:
        classes = [c for c in classes if args.filter in c.factor_code]
    if not classes:
        print("ERROR: 无匹配的 Factor 类", file=sys.stderr)
        return 1

    _info("=== Phase A Pipeline ===")
    _info(f"factor.py : {factor_py}")
    _info(f"round_dir : {round_dir}")
    _info(f"区间      : {start} ~ {end}")
    _info(f"horizons  : {horizons}  n_groups: {args.n_groups}  universe: {args.universe}")
    _info(f"user      : {user}  factor_name: {factor_name}  stage: {args.stage}")
    _info(f"Factor 类 : {len(classes)}")
    for cls in classes:
        _info(f"  - {cls.__name__:25s} code={cls.factor_code:35s} origin={getattr(cls, 'origin', '?')}")

    summaries: list[dict] = []
    callback = make_on_factor_done(round_dir, horizons, start, end, args.n_groups, summaries)

    runner = FactorRunner(user=user, factor_name=factor_name)

    _info("=== run_many 启动 (拓扑顺序) ===")
    results = runner.run_many(
        factors=classes,
        score_dir=score_dir,
        stage=args.stage,
        start=start, end=end,
        universe=universe,
        horizons=horizons,
        n_groups=args.n_groups,
        spec_md_path=str(spec_md),
        on_factor_done=callback,
    )

    # _summary.csv
    if summaries:
        pd.DataFrame(summaries).to_csv(score_dir / "_summary.csv", index=False)
        _info("已写 factors/_summary.csv")

    # _metadata.json
    suspect_count = sum(1 for r in summaries if r["suspect"])
    has_strategy_py = (round_dir / "strategy.py").exists()
    strategy_phase = "pending" if has_strategy_py else "skipped"
    _render_round_report(
        round_dir,
        summaries,
        horizons,
        has_strategy_py=has_strategy_py,
        strategy_phase=strategy_phase,
    )
    _info("已写 BACKTEST_REPORT.md")
    save_round_metadata(
        round_dir,
        phases={"backtest_factors": "done", "backtest_strategies": strategy_phase},
        factor_codes=[r["factor_code"] for r in summaries],
        backtest_suspect=suspect_count > 0,
        suspect_breaches=[r["factor_code"] for r in summaries if r["suspect"]],
    )
    _info(f"已更新 _metadata.json (suspect: {suspect_count}/{len(summaries)})")
    _info(f"=== 完成: {len(results)} factors, {suspect_count} SUSPECT ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
