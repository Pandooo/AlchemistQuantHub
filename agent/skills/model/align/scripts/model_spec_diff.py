#!/usr/bin/env python3
"""model_spec_diff.py — SPEC §4.3 锚点期望 vs eval_metrics.json peer_delta_ic_top3 对账.

类比 factor align/spec_diff.py — 终态硬指标比对, **缺产物 exit(2) 不 fallback re-run**.

判定阈值 (与 references/model_evaluation_protocol.md §2 同步):
- peer_delta_ic_top3 ≤ 0     → ❌ SUSPECT
- peer_delta_ic_top3 < 期望  → ⬇️ below
- 期望 (1 ± 容忍) 范围内       → ✅ within
- peer_delta_ic_top3 > 期望  → ⬆️ above

用法:
    .venv/bin/python3 agent/skills/model/align/scripts/model_spec_diff.py \\
        --spec model/research/<user>/<name>/SPEC.md \\
        --eval-metrics model/research/<user>/<name>/rounds/r{N}/results/eval_metrics.json \\
        --output rounds/r{N}/results/spec_diff.json

退出码: 0 全 within / 1 ≥1 below / 2 缺产物 / 3 ≥1 SUSPECT
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--spec", required=True)
    p.add_argument("--eval-metrics", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()

    spec_path = Path(args.spec)
    eval_path = Path(args.eval_metrics)
    if not spec_path.exists():
        print(f"[FAIL] SPEC 不存在: {spec_path}", file=sys.stderr)
        return 2
    if not eval_path.exists():
        print(f"[FAIL] eval_metrics 不存在 (跑 /auto-model:evaluate 先): {eval_path}", file=sys.stderr)
        return 2

    anchors = _parse_anchors(spec_path.read_text(encoding="utf-8"))
    if not anchors:
        print(f"[FAIL] SPEC §4.3 未找到 peer_delta_ic_top3 锚点期望表", file=sys.stderr)
        return 2

    try:
        eval_m = json.loads(eval_path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] eval_metrics 解析: {e}", file=sys.stderr)
        return 2

    actual = eval_m.get("peer_delta_ic_top3", {})

    diffs: list[dict] = []
    for h, expected_min, tolerance in anchors:
        actual_v = actual.get(str(h))
        if actual_v is None or (isinstance(actual_v, float) and actual_v != actual_v):
            diffs.append({
                "horizon": h,
                "expected_min": expected_min,
                "actual": None,
                "judgment": "MISSING",
                "message": "evaluator NaN / 未跑出",
            })
            continue
        actual_v = float(actual_v)
        if actual_v <= 0:
            diffs.append({
                "horizon": h,
                "expected_min": expected_min,
                "actual": actual_v,
                "judgment": "SUSPECT",
                "message": f"peer_delta_ic_top3={actual_v:.6f} ≤ 0 — model 不如 source factor top3 baseline",
            })
            continue
        lower = expected_min * (1 - tolerance)
        upper = expected_min * (1 + tolerance)
        if actual_v < lower:
            judgment = "below"
            symbol = "⬇️"
        elif actual_v > upper:
            judgment = "above"
            symbol = "⬆️"
        else:
            judgment = "within"
            symbol = "✅"
        diffs.append({
            "horizon": h,
            "expected_min": expected_min,
            "tolerance_pct": tolerance,
            "actual": actual_v,
            "judgment": judgment,
            "symbol": symbol,
            "message": f"actual={actual_v:.6f} vs expected_min={expected_min} ± {tolerance:.0%}",
        })

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"anchors": anchors, "diffs": diffs}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] spec_diff → {output}")

    suspect = [d for d in diffs if d["judgment"] == "SUSPECT"]
    below = [d for d in diffs if d["judgment"] == "below"]
    missing = [d for d in diffs if d["judgment"] == "MISSING"]
    for d in diffs:
        s = d.get("symbol", "?")
        print(f"     {s} h={d['horizon']}: {d['message']}")
    if suspect:
        return 3
    if below or missing:
        return 1
    return 0


def _parse_anchors(spec_md: str) -> list[tuple[int, float, float]]:
    """从 SPEC §4.3 表格提取 (horizon, expected_min, tolerance_pct).

    表格形态:
        | h | peer_delta_ic_top3 期望 | 偏差容忍 |
        |---|---|---|
        | 1 | ≥ 0.005 | ±50% |
        | 5 | ≥ 0.008 | ±30% |
    """
    sec_m = re.search(r"§4\.3.*?\n", spec_md)
    if not sec_m:
        sec_m = re.search(r"peer_delta_ic_top3.*?\n", spec_md)
    if not sec_m:
        return []
    end_m = re.search(r"^#{2,4}", spec_md[sec_m.end():], re.MULTILINE)
    section = spec_md[sec_m.end():sec_m.end() + end_m.start()] if end_m else spec_md[sec_m.end():]
    out: list[tuple[int, float, float]] = []
    row = re.compile(
        r"^\|\s*(?P<h>\d+)\s*\|\s*[≥>]?\s*(?P<exp>[\d.]+)\s*\|\s*±?\s*(?P<tol>[\d.]+)\s*%?\s*\|",
        re.MULTILINE,
    )
    for m in row.finditer(section):
        h = int(m.group("h"))
        exp = float(m.group("exp"))
        tol = float(m.group("tol")) / 100  # 50 → 0.5
        out.append((h, exp, tol))
    return out


if __name__ == "__main__":
    sys.exit(main())
