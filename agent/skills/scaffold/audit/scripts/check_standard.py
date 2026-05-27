"""check_standard — factor/standard + strategy/standard 包必备文件齐."""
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
            violations.append(f"{pkg_dir.relative_to(pkg_dir.parents[3])} 缺 {fname}")
    return violations


def run(repo_root: Path) -> dict:
    violations: list[str] = []
    pkg_count = 0

    for kind in ("factor", "strategy"):
        std_root = repo_root / kind / "standard"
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
