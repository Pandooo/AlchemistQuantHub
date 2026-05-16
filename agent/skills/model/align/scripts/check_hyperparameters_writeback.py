#!/usr/bin/env python3
"""check_hyperparameters_writeback.py — TRAIN_REPORT vs model.py hyperparameters 一致性.

train skill 跑完应该:
  1. SearchRunner 选 best point
  2. quant_core.model.write_hyperparameters 把 best.coef 写到 model.py 类属性
  3. TRAIN_REPORT.md 记录 best.weights + hyperparameters.json 落盘

本脚本验证 (3) 与 (2) 一致, 防回写漏掉 / 部分回写 / TRAIN_REPORT 与代码 drift.

用法:
    .venv/bin/python3 agent/skills/model/align/scripts/check_hyperparameters_writeback.py \\
        --model-path model/research/<user>/<name>/exploration/model.py \\
        --hyperparameters-json rounds/r{N}/results/hyperparameters.json \\
        --output rounds/r{N}/results/writeback_check.json

退出码: 0 PASS / 1 FAIL / 2 输入缺失
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


REL_TOL = 1e-6


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model-path", required=True)
    p.add_argument("--hyperparameters-json", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()

    model_path = Path(args.model_path)
    hp_path = Path(args.hyperparameters_json)
    if not model_path.exists():
        print(f"[FAIL] model.py 不存在: {model_path}", file=sys.stderr)
        return 2
    if not hp_path.exists():
        print(f"[FAIL] hyperparameters.json 不存在 (跑 /auto-model:train 先): {hp_path}", file=sys.stderr)
        return 2

    from quant_core.model.hyperparameters import read_hyperparameters

    code_hp = read_hyperparameters(model_path)
    report_hp = json.loads(hp_path.read_text(encoding="utf-8"))
    code_w = code_hp.get("weights", {})
    report_w = report_hp.get("weights", {})

    diffs: list[str] = []

    # 1. 因子集一致
    code_keys = set(code_w.keys())
    report_keys = set(report_w.keys())
    if code_keys != report_keys:
        diffs.append(
            f"weights keys 不一致: model.py={sorted(code_keys)} vs TRAIN_REPORT={sorted(report_keys)}"
        )
    common = code_keys & report_keys

    # 2. 每个权重数值一致 (浮点容忍)
    for k in common:
        cv = float(code_w[k])
        rv = float(report_w[k])
        if abs(cv - rv) > max(abs(cv), abs(rv), 1.0) * REL_TOL:
            diffs.append(
                f"weight[{k}] drift: model.py={cv} vs TRAIN_REPORT={rv} (abs diff={abs(cv-rv):.6g})"
            )

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {"code_weights": code_w, "report_weights": report_w, "diffs": diffs},
            ensure_ascii=False, indent=2,
        ),
        encoding="utf-8",
    )

    if diffs:
        print(f"[FAIL] {len(diffs)} 项 drift:", file=sys.stderr)
        for d in diffs:
            print(f"  - {d}", file=sys.stderr)
        return 1
    print(f"[OK] hyperparameters writeback 一致 — {len(common)} 个权重")
    return 0


if __name__ == "__main__":
    sys.exit(main())
