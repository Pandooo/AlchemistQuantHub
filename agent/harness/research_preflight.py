#!/usr/bin/env python3
"""research_preflight.py — AQH 个人云上研究 9 关口确定性预检闸门。

用法：
  .venv/bin/python3 agent/harness/research_preflight.py factor/<name> --gate <gate> [--record] [--json]
  .venv/bin/python3 agent/harness/research_preflight.py strategy/<cat>/<name> --gate all

支持关口（仅覆盖研究主线，不含主线外 aliyun-submit）：
  spec | data | construct | cloud-smoke | cloud-run | align | experience | all
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DL_CHECKER = ROOT / "agent/skills/compute/dl-train/scripts/check_trainer.py"
CATALOG_JSON = ROOT / ".platform/lakebase_catalog.json"

GATES = ("spec", "data", "construct", "cloud-smoke", "cloud-run", "align", "experience")
_LAYER_KEYWORDS = ("public", "private", "polardb", "aliyun-data-build", "lakebase", "local", ".data/matrix")


def _resolve_project(ref: str) -> Path:
    p = Path(ref)
    cand = p if p.is_absolute() else (ROOT / p)
    if cand.is_dir():
        return cand.resolve()
    raise SystemExit(f"项目目录不存在: {cand}")


def _domain_of(proj: Path) -> str:
    rel = proj.relative_to(ROOT).parts
    if rel and rel[0] in ("factor", "strategy"):
        return rel[0]
    return "factor"


def _check_spec(proj: Path) -> tuple[list[str], list[str]]:
    failures, warnings = [], []
    spec = proj / "SPEC.md"
    if not spec.is_file():
        failures.append("缺少 SPEC.md（关口 1 未完成）")
    else:
        txt = spec.read_text(encoding="utf-8", errors="ignore")
        if len(txt.strip()) < 100:
            failures.append("SPEC.md 内容过短（疑似空壳）")
    if not (proj / "EVOLUTION.jsonl").is_file():
        warnings.append("尚未初始化 EVOLUTION.jsonl（建议运行 `python -m quant_core.evolution init`）")
    return failures, warnings


def _check_data(proj: Path) -> tuple[list[str], list[str]]:
    failures, warnings = [], []
    spec = proj / "SPEC.md"
    if not spec.is_file():
        failures.append("缺少 SPEC.md，无法校验数据合约")
        return failures, warnings
    txt = spec.read_text(encoding="utf-8", errors="ignore").lower()
    if not any(k in txt for k in _LAYER_KEYWORDS):
        warnings.append("SPEC.md 未显式标明数据来源层级（建议标注 public / private / PolarDB / aliyun-data-build）")
    if not CATALOG_JSON.is_file():
        warnings.append("本地云上数据索引缺失，请先运行 `inventory_cloud.py refresh`")
    return failures, warnings


def _check_construct(proj: Path) -> tuple[list[str], list[str]]:
    failures, warnings = _check_spec(proj)
    domain = _domain_of(proj)
    entry = proj / "exploration" / (f"{domain}.py")
    alt_entry = proj / f"{domain}.py"
    code_files = list((proj / "exploration").glob("*.py")) if (proj / "exploration").is_dir() else []
    if not entry.is_file() and not alt_entry.is_file() and not code_files:
        failures.append(f"缺少构建代码: exploration/{domain}.py 或 exploration/*.py")
    for py in code_files:
        src = py.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"['\"]\.data/raw/|/lakebase/[^/]+/private/raw", src):
            failures.append(f"违反 P3 禁止直读原始数据或已废弃云上 private/raw: {py.relative_to(proj)}")
    return failures, warnings


def _check_cloud_smoke(proj: Path) -> tuple[list[str], list[str]]:
    failures, warnings = _check_construct(proj)
    expl = proj / "exploration"
    trainers = sorted(expl.glob("train_*.py")) if expl.is_dir() else []
    if trainers and DL_CHECKER.is_file():
        for tr in trainers:
            proc = subprocess.run(
                [sys.executable, str(DL_CHECKER), str(tr)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                tail = (proc.stdout + "\n" + proc.stderr).strip().splitlines()[-3:]
                warnings.append(f"dl-train 门禁提示 ({tr.name}): {' | '.join(tail)}")
    elif trainers:
        warnings.append("检测到 train_*.py 但未找到 dl-train/scripts/check_trainer.py")
    return failures, warnings


def _check_cloud_run(proj: Path) -> tuple[list[str], list[str]]:
    failures, warnings = _check_cloud_smoke(proj)
    rounds_dir = proj / "rounds"
    if not rounds_dir.is_dir() or not any(p.is_dir() and p.name.startswith("r") for p in rounds_dir.iterdir()):
        failures.append("缺少 rounds/rN/ 轮次目录（请先创建轮次并执行云上冒烟）")
    return failures, warnings


def _check_align(proj: Path) -> tuple[list[str], list[str]]:
    failures, warnings = _check_cloud_run(proj)
    rounds_dir = proj / "rounds"
    if rounds_dir.is_dir():
        has_report = any(rounds_dir.rglob("*REPORT*.md")) or any(rounds_dir.rglob("*.json"))
        if not has_report:
            warnings.append("rounds/ 下尚未回拉轻量报告或指标 JSON（请先完成云上计算与回拉）")
    return failures, warnings


def _check_experience(proj: Path) -> tuple[list[str], list[str]]:
    failures, warnings = _check_align(proj)
    if not (proj / "EVOLUTION.jsonl").is_file():
        warnings.append("建议沉淀经验前先在 EVOLUTION.jsonl 中记录最终试验结论")
    return failures, warnings


_CHECKERS = {
    "spec": _check_spec,
    "data": _check_data,
    "construct": _check_construct,
    "cloud-smoke": _check_cloud_smoke,
    "cloud-run": _check_cloud_run,
    "align": _check_align,
    "experience": _check_experience,
}


def run_gate(proj: Path, gate: str) -> dict[str, Any]:
    failures, warnings = _CHECKERS[gate](proj)
    return {
        "gate": gate,
        "status": "PASS" if not failures else "FAIL",
        "failures": failures,
        "warnings": warnings,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }


def record_gate(proj: Path, result: dict[str, Any]) -> None:
    mf = proj / "manifest.json"
    if not mf.is_file():
        return
    try:
        data = json.loads(mf.read_text(encoding="utf-8"))
    except Exception:
        return
    gates = data.setdefault("gates", {})
    gates[result["gate"]] = {
        "status": result["status"],
        "checked_at": result["checked_at"],
        "warning_count": len(result["warnings"]),
    }
    mf.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="AQH 研究关口确定性预检闸门")
    parser.add_argument("project", help="研究目录路径，例如 factor/prism_vq_research")
    parser.add_argument("--gate", choices=[*GATES, "all"], default="all")
    parser.add_argument("--record", action="store_true", help="将检查结果写入 manifest.json#gates")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    proj = _resolve_project(args.project)
    target_gates = list(GATES) if args.gate == "all" else [args.gate]
    results = [run_gate(proj, g) for g in target_gates]
    if args.record:
        for r in results:
            record_gate(proj, r)

    overall_ok = all(r["status"] == "PASS" for r in results)
    if args.as_json:
        print(json.dumps({"project": str(proj.relative_to(ROOT)), "ok": overall_ok, "results": results}, ensure_ascii=False, indent=2))
    else:
        print(f"=== Research Preflight: {proj.relative_to(ROOT)} ===")
        for r in results:
            icon = "✅" if r["status"] == "PASS" else "❌"
            print(f"  {icon} [{r['gate']}] {r['status']}")
            for f in r["failures"]:
                print(f"      FAIL: {f}")
            for w in r["warnings"]:
                print(f"      WARN: {w}")
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
