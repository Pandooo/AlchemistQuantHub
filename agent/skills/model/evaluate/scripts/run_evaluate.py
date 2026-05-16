"""run_evaluate.py — 跑 ModelRunner + 生成 EVAL_REPORT.md + eval_metrics.json.

Usage:
    .venv/bin/python3 agent/skills/model/evaluate/scripts/run_evaluate.py \\
        model/research/<user>/<name>/exploration/model.py \\
        --start 2023-01-01 --end 2024-12-31 \\
        --horizons 1,5,21 \\
        --universe UNIV.A_ALL \\
        --output-dir model/research/<user>/<name>/rounds/r1/

输出:
    {output_dir}/EVAL_REPORT.md       人读评估报告
    {output_dir}/results/eval_metrics.json  机读数值

退出码:
    0 — 评估成功 + sanity 全 OK
    1 — 加载 / 校验 / 运行失败
    2 — evaluator='unavailable' (依赖缺失) 或 evaluator=ic_score 但 sanity SUSPECT (非 severe)
    3 — evaluator=ic_score 且 sanity severe (peer_delta_ic_top3 ≤ 0 或 ≥3 SUSPECT)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("model_path", help="model.py 路径")
    p.add_argument("--start", required=True, help="评估窗起始 (YYYY-MM-DD)")
    p.add_argument("--end", required=True, help="评估窗结束 (YYYY-MM-DD)")
    p.add_argument("--horizons", default="1,5,21", help="逗号分隔, 默认 1,5,21")
    p.add_argument("--universe", default="UNIV.A_ALL", help="universe 名 (透传 FactorRunner)")
    p.add_argument("--output-dir", required=True, help="EVAL_REPORT + results/ 写入目录")
    p.add_argument("--user", default="default")
    args = p.parse_args()

    from quant_core.model import load_model_class, validate_model, ModelRunner

    model_path = Path(args.model_path)
    if not model_path.exists():
        print(f"[FAIL] model.py 不存在: {model_path}", file=sys.stderr)
        return 1

    try:
        cls = load_model_class(model_path)
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] 加载 model.py: {e}", file=sys.stderr)
        return 1

    ok, errs = validate_model(cls)
    if not ok:
        print(f"[FAIL] validate_model 不通过 ({len(errs)} 项):", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 1

    horizons = tuple(int(h) for h in args.horizons.split(","))
    runner = ModelRunner(model_class=cls, user=args.user)
    try:
        result = runner.run(
            start=args.start,
            end=args.end,
            horizons=horizons,
            universe=args.universe,
        )
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] ModelRunner.run: {type(e).__name__}: {e}", file=sys.stderr)
        return 1

    output_dir = Path(args.output_dir)
    results_dir = output_dir / "results"
    output_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)

    metrics_path = results_dir / "eval_metrics.json"
    metrics_payload = {
        "model_code": cls.model_code,
        "model_version": cls.version,
        "evaluator": result.metrics.get("evaluator"),
        "start": args.start,
        "end": args.end,
        "horizons": list(horizons),
        "universe": args.universe,
        "source_factors": sorted(result.source_factor_values.keys()),
        "ic_mean": {str(h): _f(result.ic.get(h, {}).get("ic_mean")) for h in horizons},
        "ic_std": {str(h): _f(result.ic.get(h, {}).get("ic_std")) for h in horizons},
        "ir": {str(h): _f(result.ir.get(h)) for h in horizons},
        "annualized_icir": {str(h): _f(result.annualized_icir.get(h)) for h in horizons},
        "peer_delta_ic_top3": {str(h): _f(result.peer_delta_ic_top3.get(h)) for h in horizons},
        "metrics_raw": result.metrics,
    }
    metrics_path.write_text(
        json.dumps(metrics_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    report_path = output_dir / "EVAL_REPORT.md"
    report_path.write_text(_render_report(cls, args, horizons, result), encoding="utf-8")

    print(f"[OK] EVAL_REPORT → {report_path}")
    print(f"[OK] eval_metrics → {metrics_path}")
    print(f"     evaluator={metrics_payload['evaluator']}, source_factors={metrics_payload['source_factors']}")

    # ── 自动跑 sanity_check_model (业务嗅探, peer_delta_ic_top3 ≤ 0 强标 SUSPECT) ──
    sanity_script = Path(__file__).parent / "sanity_check_model.py"
    train_metrics_path = results_dir / "search_log.json"
    sanity_cmd = [
        sys.executable, str(sanity_script),
        "--eval-metrics", str(metrics_path),
        "--output", str(results_dir / "sanity_report.json"),
        "--eval-report-md", str(report_path),
    ]
    if train_metrics_path.exists():
        sanity_cmd.extend(["--train-metrics", str(train_metrics_path)])
    import subprocess  # noqa: S404
    sr = subprocess.run(sanity_cmd, capture_output=True, text=True)
    print(sr.stdout, end="")
    if sr.returncode == 2:
        print(f"[SUSPECT-SEVERE] evaluate FAIL (peer_delta_ic_top3 ≤ 0 或 ≥3 SUSPECT) — align skill 必 FAIL")
        return 2 if metrics_payload["evaluator"] != "ic_score" else 3
    if sr.returncode == 1:
        print(f"[SUSPECT] evaluate WARN — 详见 sanity_report.json + EVAL_REPORT.md '## Sanity Check' 段")

    # ── 自动跑 charts (matplotlib 缺则 SKIP, 不阻塞) ──
    charts_script = Path(__file__).parent / "charts.py"
    charts_cmd = [
        sys.executable, str(charts_script),
        "--eval-metrics", str(metrics_path),
        "--output-dir", str(results_dir / "charts"),
    ]
    phase_b_nav = results_dir / "phase_b_nav.csv"
    if phase_b_nav.exists():
        charts_cmd.extend(["--phase-b-nav", str(phase_b_nav)])
    cr = subprocess.run(charts_cmd, capture_output=True, text=True)
    print(cr.stdout, end="")
    if cr.returncode == 1 and cr.stderr:
        print(cr.stderr.strip().split("\n")[0])  # 只 echo "matplotlib 缺失" 一行

    return 0 if metrics_payload["evaluator"] == "ic_score" else 2


def _f(v) -> float | None:
    try:
        x = float(v)
        if x != x:
            return None
        return x
    except (TypeError, ValueError):
        return None


def _render_report(cls, args, horizons, result) -> str:
    lines: list[str] = []
    lines.append(f"# EVAL_REPORT — {cls.model_code} v{cls.version}")
    lines.append("")
    lines.append(f"- **model_name**: {cls.model_name}")
    lines.append(f"- **author**: {cls.author}")
    lines.append(f"- **evaluator**: {result.metrics.get('evaluator')}")
    lines.append(f"- **评估窗**: {args.start} ~ {args.end}")
    lines.append(f"- **horizons**: {list(horizons)}")
    lines.append(f"- **universe**: {args.universe}")
    lines.append(f"- **source_factors**: {sorted(result.source_factor_values.keys())}")
    if result.metrics.get("evaluator") != "ic_score":
        lines.append("")
        lines.append(f"> ⚠ evaluator unavailable — reason: {result.metrics.get('reason')}")
    lines.append("")
    lines.append("## IC / IR / 年化 ICIR")
    lines.append("")
    lines.append("| h | ic_mean | ic_std | ir | annualized_icir |")
    lines.append("|---|---|---|---|---|")
    for h in horizons:
        lines.append(
            f"| {h} | {_fmt(result.ic.get(h, {}).get('ic_mean'))} | "
            f"{_fmt(result.ic.get(h, {}).get('ic_std'))} | "
            f"{_fmt(result.ir.get(h))} | "
            f"{_fmt(result.annualized_icir.get(h))} |"
        )
    lines.append("")
    lines.append("## peer_delta_ic_top3 (model 核心评估维度)")
    lines.append("")
    lines.append("| h | peer_delta_ic_top3 |")
    lines.append("|---|---|")
    for h in horizons:
        lines.append(f"| {h} | {_fmt(result.peer_delta_ic_top3.get(h))} |")
    lines.append("")
    lines.append("> 算法: `peer_delta_ic_top3[h] = ic_model[h].ic_mean − mean(top3 source_factor.ic[h].ic_mean)`")
    lines.append("> 正值表示 model 提供超过 source factors top-3 的增量信息.")
    lines.append("")
    if result.coverage_series is not None:
        try:
            cov_mean = float(result.coverage_series.mean())
            lines.append(f"## Coverage")
            lines.append("")
            lines.append(f"- mean: {cov_mean:.4f}")
            lines.append("")
        except Exception:  # noqa: BLE001
            pass
    lines.append("## 下一步")
    lines.append("")
    lines.append("- align skill 比对本报告 peer_delta_ic_top3 与 SPEC §4.3 锚点 (hard gate)")
    lines.append("- align PASS → standard skill 入库")
    lines.append("- align FAIL → 回 train 调超参 / 回 spec 调整因子集 (新增 round)")
    return "\n".join(lines) + "\n"


def _fmt(v) -> str:
    x = _f(v)
    if x is None:
        return "—"
    return f"{x:.6f}"


if __name__ == "__main__":
    sys.exit(main())
