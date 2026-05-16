#!/usr/bin/env python3
"""sanity_check_model.py — model evaluate 后业务嗅探 (类比 factor sanity_check).

4 函数 → SUSPECT 标注 (与 model_evaluation_protocol.md 判定语义对齐):

1. check_peer_delta_threshold      peer_delta_ic_top3 ≤ 0 → SUSPECT (model 不如 factor baseline)
2. check_train_eval_degradation    (ic_train - ic_eval)/|ic_train| > 0.5 → SUSPECT 过拟合
3. check_ic_temporal_stability     IC 时序 rolling-std 突增 → SUSPECT 不稳定
4. check_score_concentration       score 集中度 (top1 - top10 占比) 过高 → SUSPECT 退化为单股

输入: model-evaluate / model-train 落的 eval_metrics.json + (可选) train_metrics.json
输出: sanity_report.json + 注入 EVAL_REPORT.md 的 SUSPECT 段

用法:
    .venv/bin/python3 agent/skills/model/evaluate/scripts/sanity_check_model.py \\
        --eval-metrics model/research/<user>/<name>/rounds/r{N}/results/eval_metrics.json \\
        [--train-metrics rounds/r{N}/results/search_log.json] \\
        --output rounds/r{N}/results/sanity_report.json

退出码: 0 全 OK / 1 ≥1 个 SUSPECT / 2 严重 SUSPECT (≥3 个 / 含 peer_delta ≤ 0) / 3 输入缺失
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path


# 阈值常量 — 与 references/model_evaluation_protocol.md 同步
SUSPECT_PEER_DELTA_LE = 0.0
WARN_PEER_DELTA_LE = 0.002
DEGRADATION_SUSPECT = 0.5
DEGRADATION_WARN = 0.3
IC_STABILITY_ROLL_RATIO = 3.0  # 后半段 std / 前半段 std > 3 → 标 SUSPECT
CONCENTRATION_TOP1_THRESHOLD = 0.10  # 平均最高单股 score 占比 > 10% → SUSPECT


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--eval-metrics", required=True)
    p.add_argument("--train-metrics", default=None,
                   help="可选: search_log.json 取训练窗 IC, 算 degradation")
    p.add_argument("--output", required=True, help="sanity_report.json 路径")
    p.add_argument("--eval-report-md", default=None,
                   help="可选: 追加 SUSPECT 段到 EVAL_REPORT.md")
    args = p.parse_args()

    eval_path = Path(args.eval_metrics)
    if not eval_path.exists():
        print(f"[FAIL] eval_metrics 不存在: {eval_path}", file=sys.stderr)
        return 3
    try:
        eval_m = json.loads(eval_path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] eval_metrics 解析: {e}", file=sys.stderr)
        return 3

    train_log: list[dict] = []
    if args.train_metrics:
        train_path = Path(args.train_metrics)
        if train_path.exists():
            try:
                train_log = json.loads(train_path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                train_log = []

    checks: list[dict] = []

    # ── Check 1: peer_delta_threshold ──
    checks.append(check_peer_delta_threshold(eval_m))

    # ── Check 2: train_eval_degradation ──
    if train_log:
        checks.append(check_train_eval_degradation(eval_m, train_log))
    else:
        checks.append({
            "check": "train_eval_degradation",
            "status": "SKIPPED",
            "reason": "无 train_metrics, 无法算 degradation",
        })

    # ── Check 3: ic_temporal_stability — 需要 ic_series, eval_metrics 当前不存; SKIP ──
    checks.append({
        "check": "ic_temporal_stability",
        "status": "SKIPPED",
        "reason": "ic_series 未在 eval_metrics.json (需 run_evaluate 后续扩展 dump)",
    })

    # ── Check 4: score_concentration — 需要 scores DataFrame, eval_metrics 不存; SKIP ──
    checks.append({
        "check": "score_concentration",
        "status": "SKIPPED",
        "reason": "scores 未在 eval_metrics.json (需 run_evaluate 后续扩展 dump topk_ratio)",
    })

    # ── 汇总 ──
    suspect_checks = [c for c in checks if c.get("status") == "SUSPECT"]
    warn_checks = [c for c in checks if c.get("status") == "WARN"]
    severe = any(
        c["check"] == "peer_delta_threshold"
        and c.get("worst_value") is not None
        and c["worst_value"] <= SUSPECT_PEER_DELTA_LE
        for c in checks
    )

    report = {
        "model_code": eval_m.get("model_code"),
        "model_version": eval_m.get("model_version"),
        "evaluator": eval_m.get("evaluator"),
        "checks": checks,
        "summary": {
            "n_suspect": len(suspect_checks),
            "n_warn": len(warn_checks),
            "severe": severe,
        },
    }

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] sanity_report → {output}")
    print(f"     SUSPECT={len(suspect_checks)}, WARN={len(warn_checks)}, severe={severe}")
    for c in checks:
        emoji = {"OK": "✓", "WARN": "⚠", "SUSPECT": "✗", "SKIPPED": "⏭"}.get(c.get("status"), "?")
        print(f"     {emoji} {c['check']}: {c.get('status')} - {c.get('message', c.get('reason', ''))}")

    if args.eval_report_md:
        _append_to_eval_report(Path(args.eval_report_md), report)

    if severe or len(suspect_checks) >= 3:
        return 2
    if suspect_checks:
        return 1
    return 0


def check_peer_delta_threshold(eval_m: dict) -> dict:
    """peer_delta_ic_top3 阈值检查 — model 域核心硬指标."""
    peer = eval_m.get("peer_delta_ic_top3", {})
    if not peer:
        return {
            "check": "peer_delta_threshold",
            "status": "SKIPPED",
            "reason": "peer_delta_ic_top3 字典空",
        }
    values: list[tuple[str, float]] = []
    for h, v in peer.items():
        if v is None:
            continue
        try:
            fv = float(v)
            if not math.isnan(fv):
                values.append((str(h), fv))
        except (TypeError, ValueError):
            continue
    if not values:
        return {
            "check": "peer_delta_threshold",
            "status": "SKIPPED",
            "reason": "peer_delta 全 NaN (evaluator=unavailable 时常见)",
        }
    worst_h, worst_v = min(values, key=lambda kv: kv[1])
    if worst_v <= SUSPECT_PEER_DELTA_LE:
        return {
            "check": "peer_delta_threshold",
            "status": "SUSPECT",
            "worst_horizon": worst_h,
            "worst_value": worst_v,
            "message": f"horizon={worst_h} 上 peer_delta_ic_top3={worst_v:.6f} ≤ 0 — model 不如 source factor top3 baseline",
        }
    if worst_v <= WARN_PEER_DELTA_LE:
        return {
            "check": "peer_delta_threshold",
            "status": "WARN",
            "worst_horizon": worst_h,
            "worst_value": worst_v,
            "message": f"horizon={worst_h} peer_delta_ic_top3={worst_v:.6f} 接近 0 — 边缘可接受, 建议加 source factor",
        }
    return {
        "check": "peer_delta_threshold",
        "status": "OK",
        "worst_horizon": worst_h,
        "worst_value": worst_v,
        "message": f"min peer_delta={worst_v:.6f} > {WARN_PEER_DELTA_LE}",
    }


def check_train_eval_degradation(eval_m: dict, train_log: list[dict]) -> dict:
    """(ic_train - ic_eval) / |ic_train| > 0.5 → SUSPECT 过拟合."""
    ic_eval_map = eval_m.get("ic_mean", {})
    ic_evals = [float(v) for v in ic_eval_map.values() if v is not None]
    if not ic_evals:
        return {"check": "train_eval_degradation", "status": "SKIPPED", "reason": "ic_eval 全 NaN"}
    ic_eval_best = max(ic_evals, key=abs)
    train_ic_vals = [
        row.get("ic_train") for row in train_log
        if row.get("ic_train") is not None
    ]
    if not train_ic_vals:
        return {"check": "train_eval_degradation", "status": "SKIPPED", "reason": "search_log 无 ic_train"}
    ic_train_best = max(train_ic_vals)
    denom = max(abs(ic_train_best), 1e-6)
    degradation = (ic_train_best - ic_eval_best) / denom
    if degradation > DEGRADATION_SUSPECT:
        return {
            "check": "train_eval_degradation",
            "status": "SUSPECT",
            "ic_train": ic_train_best,
            "ic_eval": ic_eval_best,
            "degradation": degradation,
            "message": f"degradation={degradation:.2%} > {DEGRADATION_SUSPECT:.0%} — 过拟合嫌疑",
        }
    if degradation > DEGRADATION_WARN:
        return {
            "check": "train_eval_degradation",
            "status": "WARN",
            "ic_train": ic_train_best,
            "ic_eval": ic_eval_best,
            "degradation": degradation,
            "message": f"degradation={degradation:.2%} 中等衰减",
        }
    if degradation < -0.1:
        return {
            "check": "train_eval_degradation",
            "status": "WARN",
            "ic_train": ic_train_best,
            "ic_eval": ic_eval_best,
            "degradation": degradation,
            "message": f"degradation={degradation:.2%} 负 (eval 比 train 还好), 警惕样本偶然性",
        }
    return {
        "check": "train_eval_degradation",
        "status": "OK",
        "ic_train": ic_train_best,
        "ic_eval": ic_eval_best,
        "degradation": degradation,
        "message": f"degradation={degradation:.2%} ≤ {DEGRADATION_WARN:.0%}, 泛化稳健",
    }


def _append_to_eval_report(report_md: Path, sanity: dict) -> None:
    if not report_md.exists():
        return
    text = report_md.read_text(encoding="utf-8")
    if "## Sanity Check" in text:
        return  # already appended
    lines: list[str] = ["", "## Sanity Check (业务嗅探)", ""]
    lines.append(f"- SUSPECT: {sanity['summary']['n_suspect']}")
    lines.append(f"- WARN: {sanity['summary']['n_warn']}")
    lines.append(f"- severe: {sanity['summary']['severe']}")
    lines.append("")
    lines.append("| check | status | message |")
    lines.append("|---|---|---|")
    for c in sanity["checks"]:
        msg = c.get("message", c.get("reason", "")).replace("|", "\\|")
        lines.append(f"| {c['check']} | {c.get('status')} | {msg} |")
    if sanity["summary"]["severe"]:
        lines.append("")
        lines.append("> ⚠ **严重**: 含 peer_delta_ic_top3 ≤ 0 — model 不如单因子 baseline, "
                     "align skill hard gate 必 FAIL. 处置: 调超参重训 / 加 source factor / 放弃此 model.")
    report_md.write_text(text + "\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
