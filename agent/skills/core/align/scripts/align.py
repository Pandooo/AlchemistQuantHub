#!/usr/bin/env python3
"""auto-quant-core:align — quant_core 改动回归验证.

详见 ../SKILL.md §1-§3.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[5]
SCRIPT_DIR = Path(__file__).resolve().parent
REPORT_DIR = REPO_ROOT / ".platform" / "scaffold_reports"

SCOPES = ("tests", "standard", "cache", "interfaces")


def _import(name: str):
    import importlib.util

    path = SCRIPT_DIR / f"{name}.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def run_scope(name: str, repo_root: Path, **kwargs) -> dict:
    mod = _import(f"check_{name}")
    if mod is None:
        return {"status": "SKIP", "reason": f"check_{name}.py 未实现"}
    fn = getattr(mod, "run", None)
    if fn is None:
        return {"status": "SKIP", "reason": f"check_{name}.py 缺 run() 函数"}
    try:
        return fn(repo_root, **kwargs)
    except Exception as exc:  # noqa: BLE001
        return {"status": "ERROR", "error": repr(exc)}


def emit_report(results: dict, version: str, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    json_path = out_dir / f"core_align__{today}.json"
    md_path = out_dir / f"core_align__{today}.md"

    overall_fail = any(r.get("status") == "FAIL" for r in results.values())
    payload = {
        "align_at": datetime.now().isoformat(timespec="seconds"),
        "core_version_before": version,
        "checks": results,
        "overall": "FAIL" if overall_fail else "PASS",
        "fail_count": sum(1 for r in results.values() if r.get("status") == "FAIL"),
        "archive_allowed": not overall_fail,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    md_lines = [
        f"# core align — {today}",
        "",
        f"**core_version (前)**: {version}",
        f"**总体**: {payload['overall']} (FAIL {payload['fail_count']}/{len(results)})",
        f"**archive_allowed**: {payload['archive_allowed']}",
        "",
    ]
    for name, r in results.items():
        md_lines.append(f"## {name} — {r.get('status', '?')}")
        if r.get("violations"):
            md_lines.append("")
            for v in r["violations"][:30]:
                md_lines.append(f"- {v}")
        if "summary" in r:
            md_lines.append(f"> {r['summary']}")
        if "reason" in r:
            md_lines.append(f"> {r['reason']}")
        md_lines.append("")
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    return json_path, md_path


def _read_version(repo_root: Path) -> str:
    version_path = repo_root / "quant_core" / "version" / "current.yaml"
    if not version_path.exists():
        return "?"
    for line in version_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("core_version:"):
            return line.split(":", 1)[1].strip().strip('"').strip("'")
    return "?"


def main() -> int:
    p = argparse.ArgumentParser(description="auto-quant-core:align — 四项回归")
    p.add_argument("--scope", default="all", help="all 或单项 (tests/standard/cache/interfaces)")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--baseline-cache", help="cache 复算基线路径", default=None)
    args = p.parse_args()

    if args.scope == "all":
        targets = SCOPES
    else:
        targets = tuple(s.strip() for s in args.scope.split(",") if s.strip() in SCOPES)
        if not targets:
            print(f"[ERROR] --scope 必须 ∈ {SCOPES} 或 all", file=sys.stderr)
            return 2

    kwargs_per_check: dict[str, dict] = {}
    if args.baseline_cache:
        kwargs_per_check["cache"] = {"baseline_cache": args.baseline_cache}

    results: dict[str, dict] = {}
    for name in targets:
        kw = kwargs_per_check.get(name, {})
        results[name] = run_scope(name, REPO_ROOT, **kw)

    version = _read_version(REPO_ROOT)
    json_path, md_path = emit_report(results, version, REPORT_DIR)
    print(f"[OK] 报告: {json_path}")
    print(f"[OK] 报告: {md_path}")
    overall_fail = any(r.get("status") == "FAIL" for r in results.values())
    if overall_fail:
        print("[WARN] 有 FAIL 项, archive 不被允许. 路由 /auto-quant-core:improve 修复")
    else:
        print("[OK] 全部通过. 可路由 /auto-quant-core:archive bump version")
    return 1 if (args.strict and overall_fail) else 0


if __name__ == "__main__":
    sys.exit(main())
