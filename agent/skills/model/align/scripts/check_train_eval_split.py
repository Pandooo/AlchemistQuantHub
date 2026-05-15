#!/usr/bin/env python3
"""check_train_eval_split.py — 训练窗 / 评估窗 时间合规检查.

3 项:
1. 训练窗 / 评估窗 都已声明 (从 SPEC §4 或 TRAIN_REPORT / EVAL_REPORT 提取)
2. 训练窗结束日 < 评估窗起始日 (不交叉 → 防未来信息)
3. 评估窗至少 60 个交易日 (≥ 3 个月, 否则 IC 样本量不足)

用法:
    .venv/bin/python3 agent/skills/model/align/scripts/check_train_eval_split.py \\
        --spec model/research/<user>/<name>/SPEC.md \\
        --train-report rounds/r{N}/TRAIN_REPORT.md \\
        --eval-report rounds/r{N}/EVAL_REPORT.md \\
        --output rounds/r{N}/results/split_check.json

退出码: 0 PASS / 1 FAIL / 2 输入缺失
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path


MIN_EVAL_DAYS = 60


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--spec", required=True)
    p.add_argument("--train-report", default=None)
    p.add_argument("--eval-report", default=None)
    p.add_argument("--output", required=True)
    args = p.parse_args()

    spec_path = Path(args.spec)
    if not spec_path.exists():
        print(f"[FAIL] SPEC 不存在: {spec_path}", file=sys.stderr)
        return 2

    spec_md = spec_path.read_text(encoding="utf-8")
    train_start, train_end = _extract_window(spec_md, "训练窗")
    eval_start, eval_end = _extract_window(spec_md, "评估窗")

    # 备份: 从 TRAIN/EVAL_REPORT 取 (若 SPEC 没标)
    if (not train_start or not train_end) and args.train_report:
        rep = Path(args.train_report)
        if rep.exists():
            ts, te = _extract_window(rep.read_text(encoding="utf-8"), "训练窗")
            train_start = train_start or ts
            train_end = train_end or te
    if (not eval_start or not eval_end) and args.eval_report:
        rep = Path(args.eval_report)
        if rep.exists():
            es, ee = _extract_window(rep.read_text(encoding="utf-8"), "评估窗")
            eval_start = eval_start or es
            eval_end = eval_end or ee

    results: dict = {
        "train_start": train_start,
        "train_end": train_end,
        "eval_start": eval_start,
        "eval_end": eval_end,
        "checks": [],
    }
    fails: list[str] = []

    # Check 1
    if not (train_start and train_end and eval_start and eval_end):
        msg = f"训练 / 评估窗未完整声明: train=[{train_start}~{train_end}], eval=[{eval_start}~{eval_end}]"
        fails.append(msg)
        results["checks"].append({"check": "windows_declared", "status": "FAIL", "message": msg})
    else:
        results["checks"].append({"check": "windows_declared", "status": "PASS"})

        # Check 2: 训练 < 评估
        try:
            t_end = datetime.strptime(train_end, "%Y-%m-%d").date()
            e_start = datetime.strptime(eval_start, "%Y-%m-%d").date()
            if t_end < e_start:
                results["checks"].append({"check": "non_overlap", "status": "PASS",
                                          "message": f"train_end={t_end} < eval_start={e_start}"})
            else:
                msg = f"train_end={t_end} ≥ eval_start={e_start} — 时间交叉, 未来信息泄漏风险"
                fails.append(msg)
                results["checks"].append({"check": "non_overlap", "status": "FAIL", "message": msg})

            # Check 3: 评估窗 ≥ 60 交易日 (粗略用日历日 / 1.4 估)
            e_end = datetime.strptime(eval_end, "%Y-%m-%d").date()
            cal_days = (e_end - e_start).days
            est_trade_days = int(cal_days / 1.4)  # 工作日比例约 5/7
            if est_trade_days < MIN_EVAL_DAYS:
                msg = f"评估窗约 {est_trade_days} 个交易日 (< {MIN_EVAL_DAYS}) — IC 样本量不足, 结果不稳健"
                fails.append(msg)
                results["checks"].append({"check": "eval_size", "status": "FAIL", "message": msg})
            else:
                results["checks"].append({"check": "eval_size", "status": "PASS",
                                          "message": f"评估窗约 {est_trade_days} 交易日 ≥ {MIN_EVAL_DAYS}"})
        except ValueError as e:
            fails.append(f"日期解析: {e}")

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    for c in results["checks"]:
        emoji = {"PASS": "✓", "FAIL": "✗"}.get(c["status"], "?")
        print(f"  {emoji} {c['check']}: {c.get('message', c['status'])}")
    if fails:
        return 1
    print(f"\n[OK] train/eval 窗 PASS")
    return 0


def _extract_window(text: str, label: str) -> tuple[str | None, str | None]:
    """匹配如:
        - **训练窗**: `2018-01-01` ~ `2022-12-31`
        - 训练窗: 2018-01-01 ~ 2022-12-31
    """
    pat = re.compile(
        rf"-\s*\*{{0,2}}{label}\*{{0,2}}\s*:\s*`?(?P<s>\d{{4}}-\d{{2}}-\d{{2}})`?\s*[~～-]+\s*`?(?P<e>\d{{4}}-\d{{2}}-\d{{2}})`?",
    )
    m = pat.search(text)
    if not m:
        return None, None
    return m.group("s"), m.group("e")


if __name__ == "__main__":
    sys.exit(main())
