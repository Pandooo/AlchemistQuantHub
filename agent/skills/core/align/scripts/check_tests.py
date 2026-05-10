"""check_tests — 跑 quant_core 全单测 (.venv/bin/pytest quant_core/)."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path


def run(repo_root: Path) -> dict:
    qc_root = repo_root / "quant_core"
    if not qc_root.exists():
        return {"status": "SKIP", "reason": "quant_core/ 不存在"}

    pytest_bin = repo_root / ".venv" / "bin" / "pytest"
    cmd = [str(pytest_bin), str(qc_root), "-q", "--tb=line", "--no-header"]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=600, cwd=str(repo_root)
        )
    except FileNotFoundError:
        return {"status": "SKIP", "reason": f"pytest 未找到 ({pytest_bin})"}
    except subprocess.TimeoutExpired:
        return {"status": "FAIL", "reason": "pytest 超时 (>600s)"}

    out = (proc.stdout or "") + (proc.stderr or "")
    passed = re.search(r"(\d+)\s+passed", out)
    failed = re.search(r"(\d+)\s+failed", out)
    error = re.search(r"(\d+)\s+error", out)
    # pytest exit 5 = "no tests collected" — 视为 PASS
    no_tests = (
        "no tests ran" in out.lower()
        or "no tests collected" in out.lower()
        or proc.returncode == 5
    )

    passed_n = int(passed.group(1)) if passed else 0
    failed_n = int(failed.group(1)) if failed else 0
    error_n = int(error.group(1)) if error else 0

    if no_tests:
        return {
            "status": "PASS",
            "summary": "无单测 (quant_core/ 下未发现 test_*.py)",
            "passed": 0,
            "failed": 0,
        }
    status = "PASS" if (proc.returncode == 0 and failed_n == 0 and error_n == 0) else "FAIL"
    return {
        "status": status,
        "summary": f"{passed_n} passed, {failed_n} failed, {error_n} errors (rc={proc.returncode})",
        "passed": passed_n,
        "failed": failed_n,
        "errors": error_n,
        "tail": out.splitlines()[-30:] if status == "FAIL" else None,
    }
