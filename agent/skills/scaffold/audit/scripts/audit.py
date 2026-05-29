#!/usr/bin/env python3
"""scaffold/audit — 全局健康治理审计.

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

CHECKS = ("p11", "skills", "marketplace", "pool", "matrix", "standard", "cache", "factor_core")


def _import_check(name: str):
    """动态加载 check_<name>.py 的 run() 函数."""
    import importlib.util

    path = SCRIPT_DIR / f"check_{name}.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(f"check_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return getattr(mod, "run", None)


def run_check(name: str, repo_root: Path) -> dict:
    fn = _import_check(name)
    if fn is None:
        return {"status": "SKIP", "reason": f"check_{name}.py 未实现"}
    try:
        return fn(repo_root)
    except Exception as exc:  # noqa: BLE001 — audit 容错
        return {"status": "ERROR", "error": repr(exc)}


def emit_report(results: dict, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    json_path = out_dir / f"audit__{today}.json"
    md_path = out_dir / f"audit__{today}.md"

    payload = {
        "audit_at": datetime.now().isoformat(timespec="seconds"),
        "checks": results,
        "overall": (
            "PASS"
            if all(r.get("status") == "PASS" for r in results.values())
            else "FAIL"
        ),
        "fail_count": sum(1 for r in results.values() if r.get("status") == "FAIL"),
    }
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    md_lines = [f"# scaffold audit — {today}", ""]
    md_lines.append(f"**总体**: {payload['overall']} (FAIL: {payload['fail_count']}/{len(results)})")
    md_lines.append("")
    for name, r in results.items():
        md_lines.append(f"## {name} — {r.get('status', '?')}")
        if r.get("violations"):
            md_lines.append("")
            md_lines.append("**violations** (FAIL 级):")
            for v in r["violations"][:50]:
                md_lines.append(f"- {v}")
            if len(r["violations"]) > 50:
                md_lines.append(f"- ... (省略 {len(r['violations']) - 50} 条)")
        if r.get("warnings"):
            md_lines.append("")
            md_lines.append("**warnings** (建议级, 不影响 PASS):")
            for w in r["warnings"][:50]:
                md_lines.append(f"- {w}")
            if len(r["warnings"]) > 50:
                md_lines.append(f"- ... (省略 {len(r['warnings']) - 50} 条)")
        if "reason" in r:
            md_lines.append(f"> {r['reason']}")
        md_lines.append("")
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    return json_path, md_path


def main() -> int:
    p = argparse.ArgumentParser(description="auto-scaffold:audit — 七项审计")
    p.add_argument("--check", default="all", help="all 或单项 (p11/skills/.../factor_core)")
    p.add_argument("--strict", action="store_true", help="任一 FAIL 即退出 1")
    args = p.parse_args()

    if args.check == "all":
        targets = CHECKS
    else:
        targets = tuple(c.strip() for c in args.check.split(",") if c.strip() in CHECKS)
        if not targets:
            print(f"[ERROR] --check 必须 ∈ {CHECKS} 或 all", file=sys.stderr)
            return 2

    results = {name: run_check(name, REPO_ROOT) for name in targets}
    json_path, md_path = emit_report(results, REPORT_DIR)

    print(f"[OK] 报告: {json_path}")
    print(f"[OK] 报告: {md_path}")
    overall_fail = any(r.get("status") == "FAIL" for r in results.values())
    if overall_fail:
        print("[WARN] 有 FAIL 项, 路由 /auto-scaffold:evolve 处置")
    return 1 if (args.strict and overall_fail) else 0


if __name__ == "__main__":
    sys.exit(main())
