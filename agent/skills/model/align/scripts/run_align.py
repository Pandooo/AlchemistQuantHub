#!/usr/bin/env python3
"""run_align.py — model align skill 一键编排 (5 check + ALIGN_REPORT.md).

按顺序跑:
  1. model_spec_diff      — SPEC §4.3 锚点 vs eval_metrics.peer_delta_ic_top3
  2. check_factor_dependencies — 5 维度 dep 合规 (registry / source / version / cache / 无递归)
  3. check_train_eval_split    — 训练 / 评估窗不交叉 + 评估窗 ≥ 60 交易日
  4. check_hyperparameters_writeback — TRAIN_REPORT.weights vs model.py 一致
  5. (复用 evaluate 阶段产物) sanity_report.json — peer_delta SUSPECT / degradation 过拟合

聚合 → ALIGN_REPORT.md (含 hard gate 判定 + 路由建议).

用法:
    .venv/bin/python3 agent/skills/model/align/scripts/run_align.py \\
        --spec model/research/<user>/<name>/SPEC.md \\
        --model-path model/research/<user>/<name>/exploration/model.py \\
        --round-dir model/research/<user>/<name>/rounds/r{N}/ \\
        [--mode pre-standard]   # 入 standard 前模式 (启用 source=standard / version 锁定)

退出码: 0 PASS (可入 standard) / 1 ≥1 check FAIL / 2 sanity severe (peer_delta ≤ 0) / 3 输入缺失
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
SCRIPTS_DIR = ROOT / "agent/skills/model/align/scripts"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--spec", required=True)
    p.add_argument("--model-path", required=True)
    p.add_argument("--round-dir", required=True)
    p.add_argument("--mode", choices=("research", "pre-standard"), default="research")
    p.add_argument("--skip-registry", action="store_true")
    args = p.parse_args()

    spec = Path(args.spec)
    model_path = Path(args.model_path)
    round_dir = Path(args.round_dir)
    results_dir = round_dir / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    for path in (spec, model_path):
        if not path.exists():
            print(f"[FAIL] 输入缺失: {path}", file=sys.stderr)
            return 3
    eval_metrics = results_dir / "eval_metrics.json"
    sanity_report = results_dir / "sanity_report.json"
    hp_json = results_dir / "hyperparameters.json"
    train_report = round_dir / "TRAIN_REPORT.md"
    eval_report = round_dir / "EVAL_REPORT.md"

    if not eval_metrics.exists():
        print(f"[FAIL] eval_metrics 缺失 (先跑 /auto-model:evaluate): {eval_metrics}", file=sys.stderr)
        return 3

    checks: list[dict] = []

    # 1. model_spec_diff
    checks.append(_run_check(
        "model_spec_diff",
        [sys.executable, str(SCRIPTS_DIR / "model_spec_diff.py"),
         "--spec", str(spec), "--eval-metrics", str(eval_metrics),
         "--output", str(results_dir / "spec_diff.json")],
    ))

    # 2. check_factor_dependencies
    cmd2 = [
        sys.executable, str(SCRIPTS_DIR / "check_factor_dependencies.py"),
        "--model-path", str(model_path),
        "--output", str(results_dir / "dep_check.json"),
        "--mode", args.mode,
    ]
    if args.skip_registry:
        cmd2.append("--skip-registry")
    checks.append(_run_check("check_factor_dependencies", cmd2))

    # 3. check_train_eval_split
    cmd3 = [
        sys.executable, str(SCRIPTS_DIR / "check_train_eval_split.py"),
        "--spec", str(spec), "--output", str(results_dir / "split_check.json"),
    ]
    if train_report.exists():
        cmd3.extend(["--train-report", str(train_report)])
    if eval_report.exists():
        cmd3.extend(["--eval-report", str(eval_report)])
    checks.append(_run_check("check_train_eval_split", cmd3))

    # 4. check_hyperparameters_writeback (仅当 hyperparameters.json 存在)
    if hp_json.exists():
        checks.append(_run_check(
            "check_hyperparameters_writeback",
            [sys.executable, str(SCRIPTS_DIR / "check_hyperparameters_writeback.py"),
             "--model-path", str(model_path), "--hyperparameters-json", str(hp_json),
             "--output", str(results_dir / "writeback_check.json")],
        ))
    else:
        checks.append({"check": "check_hyperparameters_writeback", "status": "SKIPPED",
                       "message": f"hyperparameters.json 不存在 (未跑过 train), 跳过"})

    # 5. 读 sanity_report (evaluate 阶段已落)
    if sanity_report.exists():
        sr = json.loads(sanity_report.read_text(encoding="utf-8"))
        severe = sr.get("summary", {}).get("severe", False)
        n_suspect = sr.get("summary", {}).get("n_suspect", 0)
        checks.append({
            "check": "sanity_check_model",
            "status": "FAIL" if severe else ("WARN" if n_suspect else "PASS"),
            "severe": severe, "n_suspect": n_suspect,
            "message": f"severe={severe}, n_suspect={n_suspect}",
        })
    else:
        checks.append({"check": "sanity_check_model", "status": "SKIPPED",
                       "message": "sanity_report 不存在 (evaluate 未触发 sanity)"})

    # 聚合
    fails = [c for c in checks if c["status"] == "FAIL"]
    suspect_severe = any(c.get("severe") for c in checks)

    summary = {
        "spec": str(spec), "model_path": str(model_path), "round_dir": str(round_dir),
        "mode": args.mode,
        "checks": checks,
        "n_pass": sum(1 for c in checks if c["status"] == "PASS"),
        "n_fail": len(fails),
        "n_warn": sum(1 for c in checks if c["status"] == "WARN"),
        "n_skipped": sum(1 for c in checks if c["status"] == "SKIPPED"),
        "severe": suspect_severe,
    }
    (results_dir / "align_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # ALIGN_REPORT.md 渲染
    (round_dir / "ALIGN_REPORT.md").write_text(_render(summary), encoding="utf-8")

    # 控制台
    print(f"\n=== ALIGN_SUMMARY (mode={args.mode}) ===")
    for c in checks:
        emoji = {"PASS": "✓", "FAIL": "✗", "WARN": "⚠", "SKIPPED": "⏭"}.get(c["status"], "?")
        print(f"  {emoji} {c['check']}: {c.get('message', c['status'])}")
    print(f"\n[OK] ALIGN_REPORT → {round_dir / 'ALIGN_REPORT.md'}")
    print(f"     PASS={summary['n_pass']} FAIL={summary['n_fail']} WARN={summary['n_warn']} SKIPPED={summary['n_skipped']} severe={suspect_severe}")

    if suspect_severe:
        return 2
    if fails:
        return 1
    return 0


def _run_check(name: str, cmd: list[str]) -> dict:
    print(f"=== {name} ===")
    r = subprocess.run(cmd, capture_output=True, text=True)
    print(r.stdout, end="")
    if r.stderr:
        print(r.stderr, end="", file=sys.stderr)
    if r.returncode == 0:
        return {"check": name, "status": "PASS"}
    return {"check": name, "status": "FAIL", "returncode": r.returncode,
            "message": r.stderr.strip().split("\n")[-1] if r.stderr else f"exit {r.returncode}"}


def _render(summary: dict) -> str:
    lines: list[str] = []
    lines.append(f"# ALIGN_REPORT — model align (mode={summary['mode']})")
    lines.append("")
    lines.append(f"- model_path: `{summary['model_path']}`")
    lines.append(f"- round_dir: `{summary['round_dir']}`")
    lines.append(f"- mode: `{summary['mode']}` (research 仅锚点 + 训练 / pre-standard 加 source=standard + version 锁定)")
    lines.append("")
    lines.append(f"## Hard Gate 判定")
    lines.append("")
    if summary["severe"]:
        lines.append("> ❌ **FAIL (severe)** — sanity 含 peer_delta_ic_top3 ≤ 0, model 不如 source factor top3 baseline. **不允许入 standard.**")
    elif summary["n_fail"]:
        lines.append(f"> ❌ **FAIL** — {summary['n_fail']} 项 check 未通过, 需迭代 (调超参 / 改因子集 / 重训) 后再 align.")
    elif summary["n_warn"]:
        lines.append(f"> ⚠ **PASS w/ WARN** — {summary['n_warn']} 项 WARN, 可入 standard 但建议先解决.")
    else:
        lines.append("> ✅ **PASS** — 全部 check 通过, 可走 /auto-model:standard 入库.")
    lines.append("")
    lines.append("## Check 明细")
    lines.append("")
    lines.append("| # | check | status | message |")
    lines.append("|---|---|---|---|")
    for i, c in enumerate(summary["checks"], 1):
        msg = (c.get("message") or "").replace("|", "\\|")
        emoji = {"PASS": "✓", "FAIL": "✗", "WARN": "⚠", "SKIPPED": "⏭"}.get(c["status"], "?")
        lines.append(f"| {i} | {c['check']} | {emoji} {c['status']} | {msg} |")
    lines.append("")
    lines.append("## 路由建议")
    lines.append("")
    if summary["severe"]:
        lines.append("- 不要进 standard, 选项: ① 调超参重训 / ② 加 source factor / ③ 放弃此 model")
    elif summary["n_fail"]:
        lines.append("- 修缺失项后重跑 /auto-model:align")
    else:
        lines.append("- `/auto-model:standard --model-path ... --version v1 --round-dir ...`")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
