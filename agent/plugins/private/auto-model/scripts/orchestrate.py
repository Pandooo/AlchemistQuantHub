#!/usr/bin/env python3
"""orchestrate.py — auto-model 总控 (类比 /auto-factor-replicate:factor 扫状态自动路由).

扫 model/research/<user>/<name>/, 状态机式判定每个 model 当前在哪个 phase, 给出下一步路由
建议. 不自动执行, 输出表格 + 建议 CLI.

状态机 (顺序判定):
    SPEC_DRAFT       → 有 SPEC.md
    SPEC_VALIDATED   → SPEC validate_model_spec PASS
    CONSTRUCTED      → model.py + CP0 validate_model PASS
    TRAINED          → rounds/r{latest}/TRAIN_REPORT.md (或 ROLLING_TRAIN_REPORT.md) 存在
    EVALUATED        → rounds/r{latest}/EVAL_REPORT.md + eval_metrics.json
    ALIGNED          → rounds/r{latest}/ALIGN_REPORT.md 且 Hard Gate PASS
    STANDARDIZED     → model/standard/<cat>/<name_lower>/v*/MANIFEST.json 存在 +
                       model/catalog.yaml.models[<MODEL_CODE>] 有条目

用法:
    .venv/bin/python3 agent/plugins/private/auto-model/scripts/orchestrate.py \\
        [--user <user>]           # 默认扫全部 user
        [--format table|json]     # 默认 table

退出码: 0 always (本身只是巡检, 不阻塞)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))


PHASES = (
    "SPEC_DRAFT", "SPEC_VALIDATED", "CONSTRUCTED",
    "TRAINED", "EVALUATED", "ALIGNED", "STANDARDIZED",
)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--user", default=None)
    p.add_argument("--format", choices=("table", "json"), default="table")
    args = p.parse_args()

    research = ROOT / "model" / "research"
    if not research.exists():
        print("[INFO] model/research/ 不存在", file=sys.stderr)
        return 0

    catalog_entries = _load_catalog()

    rows: list[dict] = []
    for user_dir in sorted(research.iterdir()):
        if not user_dir.is_dir():
            continue
        if args.user and user_dir.name != args.user:
            continue
        for model_dir in sorted(user_dir.iterdir()):
            if not model_dir.is_dir():
                continue
            row = _inspect_model(model_dir, catalog_entries)
            rows.append(row)

    if args.format == "json":
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        _print_table(rows)

    return 0


def _load_catalog() -> dict:
    cat = ROOT / "model" / "catalog.yaml"
    if not cat.exists():
        return {}
    try:
        import yaml
        return (yaml.safe_load(cat.read_text(encoding="utf-8")) or {}).get("models", {})
    except Exception:  # noqa: BLE001
        return {}


def _inspect_model(model_dir: Path, catalog: dict) -> dict:
    user = model_dir.parent.name
    name = model_dir.name
    model_code = name.upper()
    spec_md = model_dir / "SPEC.md"
    model_py = model_dir / "exploration" / "model.py"
    rounds_dir = model_dir / "rounds"

    info: dict = {
        "user": user, "name": name, "model_code": model_code,
        "phase": "MISSING",
        "spec_exists": spec_md.exists(),
        "model_py_exists": model_py.exists(),
        "latest_round": None,
        "in_standard_catalog": model_code in catalog,
        "next_action": "",
    }

    # SPEC_DRAFT / SPEC_VALIDATED
    if spec_md.exists():
        info["phase"] = "SPEC_DRAFT"
        if _spec_validates(spec_md):
            info["phase"] = "SPEC_VALIDATED"

    # CONSTRUCTED
    if model_py.exists() and _cp0_passes(model_py):
        info["phase"] = "CONSTRUCTED"

    # 最新 round 检查
    latest = None
    if rounds_dir.exists():
        round_dirs = sorted([d for d in rounds_dir.iterdir() if d.is_dir() and d.name.startswith("r")])
        if round_dirs:
            latest = round_dirs[-1]
            info["latest_round"] = latest.name

    if latest is not None:
        # TRAINED
        train_md = latest / "TRAIN_REPORT.md"
        rolling_md = latest / "ROLLING_TRAIN_REPORT.md"
        if train_md.exists() or rolling_md.exists():
            info["phase"] = "TRAINED"
        # EVALUATED
        eval_md = latest / "EVAL_REPORT.md"
        eval_json = latest / "results" / "eval_metrics.json"
        if eval_md.exists() and eval_json.exists():
            info["phase"] = "EVALUATED"
        # ALIGNED
        align_md = latest / "ALIGN_REPORT.md"
        if align_md.exists():
            if _align_pass(align_md):
                info["phase"] = "ALIGNED"
            else:
                info["align_fail"] = True

    # STANDARDIZED
    if info["in_standard_catalog"]:
        info["phase"] = "STANDARDIZED"

    info["next_action"] = _suggest_next(info)
    return info


def _spec_validates(spec_md: Path) -> bool:
    """轻量本地校验 — 不实际跑 validate_model_spec.py (避免每个 model 启子进程).

    检查: 含 §2.1 / §2.2 / §3 / §4 章节标题 + model_code/theme/sub_logic 字段.
    """
    text = spec_md.read_text(encoding="utf-8")
    must_have = ["§2.1", "§2.2", "§3", "§4"]
    for s in must_have:
        if s not in text:
            return False
    must_fields = ["model_code", "theme", "sub_logic"]
    return all(f in text for f in must_fields)


def _cp0_passes(model_py: Path) -> bool:
    """快速版 CP0: load_model_class + validate_model FAIL 级."""
    try:
        from quant_core.model import load_model_class, validate_model
        cls = load_model_class(model_py)
        ok, _ = validate_model(cls)
        return ok
    except Exception:  # noqa: BLE001
        return False


def _align_pass(align_md: Path) -> bool:
    text = align_md.read_text(encoding="utf-8")
    # 容忍 "PASS w/ WARN" 也算 PASS
    if re.search(r"^>\s*✅\s*\*\*PASS\*\*", text, re.MULTILINE):
        return True
    if "❌ **FAIL**" in text or "**FAIL (severe)**" in text:
        return False
    return False


def _suggest_next(info: dict) -> str:
    phase = info["phase"]
    name = info["name"]
    user = info["user"]
    base = f"model/research/{user}/{name}"
    code = info["model_code"]

    mapping = {
        "MISSING":
            f"创建 SPEC: `mkdir -p {base} && cp agent/skills/model/spec/templates/model_spec_header.md {base}/SPEC.md`",
        "SPEC_DRAFT":
            f"跑 validate: `python3 agent/skills/model/spec/scripts/validate_model_spec.py {base}/SPEC.md`",
        "SPEC_VALIDATED":
            f"渲染 model.py + CP: `python3 agent/skills/model/construct/scripts/scaffold_model.py {base}/SPEC.md`",
        "CONSTRUCTED":
            f"跑 train: `python3 agent/skills/model/train/scripts/run_train.py {base}/exploration/model.py --train-start ... --train-end ... --output-dir {base}/rounds/r1/`",
        "TRAINED":
            f"跑 evaluate: `python3 agent/skills/model/evaluate/scripts/run_evaluate.py {base}/exploration/model.py --start ... --end ... --output-dir {base}/rounds/{info.get('latest_round', 'r1')}/`",
        "EVALUATED":
            f"跑 align: `python3 agent/skills/model/align/scripts/run_align.py --spec {base}/SPEC.md --model-path {base}/exploration/model.py --round-dir {base}/rounds/{info.get('latest_round', 'r1')}/`",
        "ALIGNED":
            f"跑 standard: `python3 agent/skills/model/standard/scripts/standardize_model.py --model-path {base}/exploration/model.py --version v1 --round-dir {base}/rounds/{info.get('latest_round', 'r1')}/`",
        "STANDARDIZED":
            f"已入库 ✓ — catalog `{code}`. 后续: 沉淀经验 `python3 agent/skills/model/experience/scripts/bootstrap_experience.py --user {user}`",
    }
    if info.get("align_fail"):
        return f"align FAIL — 修后重跑或回 train 调参 (见 ALIGN_REPORT.md '路由建议')"
    return mapping.get(phase, "")


def _print_table(rows: list[dict]) -> None:
    if not rows:
        print("[INFO] 无 model — 创建第一个: `mkdir -p model/research/<user>/<name>/`")
        return
    headers = ["user", "name", "model_code", "phase", "latest_round", "next_action"]
    widths = {h: max(len(h), max((len(str(r.get(h, ""))[:60]) for r in rows), default=0)) for h in headers}
    sep = "  "
    print(sep.join(h.ljust(widths[h]) for h in headers))
    print(sep.join("-" * widths[h] for h in headers))
    for r in rows:
        line = sep.join(str(r.get(h, ""))[:60].ljust(widths[h]) for h in headers[:-1])
        print(line)
        print(f"  → {r.get('next_action', '')}")
        print()
    print(f"\n[OK] 巡检完成 — {len(rows)} model. Phase 分布:")
    phase_count: dict = {}
    for r in rows:
        phase_count[r["phase"]] = phase_count.get(r["phase"], 0) + 1
    for p in PHASES + ("MISSING",):
        if p in phase_count:
            print(f"  {p}: {phase_count[p]}")


if __name__ == "__main__":
    sys.exit(main())
