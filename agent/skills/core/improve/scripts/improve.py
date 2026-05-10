#!/usr/bin/env python3
"""auto-quant-core:improve — quant_core 改动入口.

详见 ../SKILL.md §3.

本脚本不直接改代码 (代码改由 agent + Edit 工具完成), 而是提供:
  1. 子模块路径校验
  2. Public Interfaces 影响范围扫描 (调 check_contract.py)
  3. 单测就绪检查
  4. 版本 bump 提议 (写 _proposed 字段, 不实写 current.yaml)
  5. 输出 improve 报告

archive 才真正写 current.yaml.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[5]
SCRIPT_DIR = Path(__file__).resolve().parent
QUANT_CORE_ROOT = REPO_ROOT / "quant_core"

VALID_SUBMODULES = (
    "attribution", "data", "factor", "optimizer",
    "runtime", "scorer", "spec", "strategy", "version",
)


def _import_check_contract():
    import importlib.util

    path = SCRIPT_DIR / "check_contract.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("check_contract", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _validate_submodule(sub: str) -> bool:
    if sub not in VALID_SUBMODULES:
        print(
            f"[ERROR] 子模块 {sub!r} 不在 quant_core 子模块清单 {VALID_SUBMODULES}",
            file=sys.stderr,
        )
        return False
    if not (QUANT_CORE_ROOT / sub).is_dir():
        print(f"[ERROR] {QUANT_CORE_ROOT / sub} 不存在", file=sys.stderr)
        return False
    return True


def _check_tests_present(sub: str) -> dict:
    sub_dir = QUANT_CORE_ROOT / sub
    tests_dir = sub_dir / "tests"
    test_files: list[str] = []
    if tests_dir.exists():
        test_files = [str(p.relative_to(REPO_ROOT)) for p in tests_dir.glob("test_*.py")]
    return {
        "tests_dir_exists": tests_dir.exists(),
        "test_count": len(test_files),
        "test_files": test_files,
    }


def _read_current_version() -> dict:
    version_path = QUANT_CORE_ROOT / "version" / "current.yaml"
    if not version_path.exists():
        return {}
    try:
        import yaml  # type: ignore

        return yaml.safe_load(version_path.read_text(encoding="utf-8")) or {}
    except ImportError:
        # 简单文本解析
        out: dict = {}
        for line in version_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("#") or ":" not in line:
                continue
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
        return out


def _propose_next_version(current: str, bump: str | None, status: str | None) -> str:
    """简易 bump (实际细化逻辑在 archive/bump_version.py)."""
    if not current:
        return "0.1.0a0"
    if bump is None:
        return current + "_proposed"
    import re

    m = re.match(r"^(\d+)\.(\d+)\.(\d+)([ab])?(\d+)?$", current)
    if not m:
        return current + "_proposed"
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
    pre = m.group(4)
    pre_num = int(m.group(5)) if m.group(5) else 0

    if bump == "major":
        major, minor, patch, pre_num = major + 1, 0, 0, 0
    elif bump == "minor":
        minor, patch, pre_num = minor + 1, 0, 0
    elif bump == "patch":
        if pre is not None:
            pre_num += 1
        else:
            patch += 1

    new_pre = pre or ""
    if status == "alpha":
        new_pre = "a"
    elif status == "beta":
        new_pre = "b"
    elif status == "stable":
        new_pre = ""

    out = f"{major}.{minor}.{patch}"
    if new_pre:
        out += f"{new_pre}{pre_num}"
    return out


def main() -> int:
    p = argparse.ArgumentParser(description="auto-quant-core:improve — quant_core 改动入口")
    p.add_argument("submodule", help=f"目标子模块 ∈ {VALID_SUBMODULES}")
    p.add_argument("--bump", choices=["major", "minor", "patch"])
    p.add_argument("--status", choices=["alpha", "beta", "stable"])
    p.add_argument(
        "--report", default=None, help="改动报告输出路径 (默认 .platform/scaffold_reports/improve__<date>.json)"
    )
    args = p.parse_args()

    if not _validate_submodule(args.submodule):
        return 2

    print(f"[INFO] 目标子模块: quant_core/{args.submodule}/")
    tests = _check_tests_present(args.submodule)
    print(f"[INFO] 单测目录: {'存在' if tests['tests_dir_exists'] else '缺失'} ({tests['test_count']} 个测试文件)")
    if tests["test_count"] == 0:
        print("[WARN] 没有单测 — improve 完成后必须补 tests/test_<feature>.py")

    current = _read_current_version()
    current_ver = current.get("core_version", "?")
    print(f"[INFO] 当前 core_version: {current_ver}")
    proposed = _propose_next_version(current_ver, args.bump, args.status)
    print(f"[INFO] 提议 next core_version: {proposed} (bump={args.bump}, status={args.status})")

    # 跑契约自检 (若可用)
    cc = _import_check_contract()
    contract_report: dict | None = None
    if cc is not None:
        try:
            contract_report = cc.run(REPO_ROOT)
            print(f"[INFO] Public Interfaces: {contract_report.get('summary', '?')}")
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] check_contract 失败: {exc}")

    # 输出报告
    report_path = (
        Path(args.report)
        if args.report
        else REPO_ROOT / ".platform" / "scaffold_reports" / f"improve__{datetime.now().date().isoformat()}.json"
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "improve_at": datetime.now().isoformat(timespec="seconds"),
        "submodule": args.submodule,
        "current_version": current_ver,
        "proposed_version": proposed,
        "bump": args.bump,
        "status": args.status,
        "tests": tests,
        "contract": contract_report,
    }
    report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] 报告: {report_path}")
    print("[next] 改完代码后跑 /auto-quant-core:align --scope all 验证")
    return 0


if __name__ == "__main__":
    sys.exit(main())
