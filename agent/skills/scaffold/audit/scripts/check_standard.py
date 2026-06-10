"""check_standard — standard code 域 (.data/{factor,strategy}/code/) 包必备文件齐."""
from __future__ import annotations

from pathlib import Path

REQUIRED_FILES = {
    "factor": ("factor.py",),
    "strategy": ("strategy.py", "SPEC.md", "tags.yaml", "metrics.json"),
}


def _check_pkg(pkg_dir: Path, kind: str) -> list[str]:
    violations: list[str] = []
    required = REQUIRED_FILES[kind]
    for fname in required:
        if not (pkg_dir / fname).exists():
            violations.append(f"{pkg_dir.parents[2].name}/{pkg_dir.parents[1].name}/{pkg_dir.parent.name}/{pkg_dir.name} 缺 {fname}")
    return violations


def _code_root(repo_root: Path, kind: str) -> Path:
    import sys
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from quant_core.runtime.paths import factor_code_root, strategy_code_root
    return factor_code_root() if kind == "factor" else strategy_code_root()


def run(repo_root: Path) -> dict:
    violations: list[str] = []
    pkg_count = 0

    for kind in ("factor", "strategy"):
        std_root = _code_root(repo_root, kind)
        if not std_root.exists():
            continue
        for cat_dir in std_root.iterdir():
            if not cat_dir.is_dir() or cat_dir.name.startswith(("_", ".")):
                continue
            for name_dir in cat_dir.iterdir():
                if not name_dir.is_dir():
                    continue
                for v_dir in name_dir.iterdir():
                    if not v_dir.is_dir() or not v_dir.name.startswith("v"):
                        continue
                    if v_dir.is_symlink():  # latest -> v{N}
                        continue
                    pkg_count += 1
                    violations.extend(_check_pkg(v_dir, kind))

    return {
        "status": "PASS" if not violations else "FAIL",
        "violations": violations,
        "package_count": pkg_count,
    }
