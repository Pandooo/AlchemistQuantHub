"""check_standard — 遍历 standard code 域 (.data/{factor,strategy}/code/) 的 tests/test_contract.py 全部跑一遍."""
from __future__ import annotations

import subprocess
from pathlib import Path


def _find_contract_tests(repo_root: Path) -> list[Path]:
    import sys
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from quant_core.runtime.paths import factor_code_root, strategy_code_root
    tests: list[Path] = []
    for std_root in (factor_code_root(), strategy_code_root()):
        if not std_root.exists():
            continue
        for path in std_root.rglob("tests/test_contract.py"):
            tests.append(path)
    return tests


def run(repo_root: Path) -> dict:
    contract_tests = _find_contract_tests(repo_root)
    if not contract_tests:
        return {
            "status": "PASS",
            "summary": "无 standard 包契约测试 (code 域均空)",
            "tested": 0,
        }

    pytest_bin = repo_root / ".venv" / "bin" / "pytest"
    if not pytest_bin.exists():
        return {"status": "SKIP", "reason": f"pytest 未找到 ({pytest_bin})"}

    failed_pkgs: list[str] = []
    for tpath in contract_tests:
        try:
            proc = subprocess.run(
                [str(pytest_bin), str(tpath), "-q", "--tb=line"],
                capture_output=True,
                text=True,
                timeout=180,
                cwd=str(repo_root),
            )
        except subprocess.TimeoutExpired:
            failed_pkgs.append(f"{tpath.relative_to(repo_root)} TIMEOUT")
            continue
        if proc.returncode != 0:
            failed_pkgs.append(str(tpath.relative_to(repo_root)))

    status = "PASS" if not failed_pkgs else "FAIL"
    return {
        "status": status,
        "summary": f"{len(contract_tests)} 个契约测试, {len(failed_pkgs)} 失败",
        "tested": len(contract_tests),
        "violations": failed_pkgs,
    }
