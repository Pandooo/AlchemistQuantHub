"""check_standard — factor/standard + strategy/standard 包必备文件齐 + sha256 ↔ MANIFEST."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

REQUIRED_FILES = {
    "factor": ("factor.py", "MANIFEST.json"),
    "strategy": ("strategy.py", "SPEC.md", "tags.yaml", "metrics.json", "MANIFEST.json"),
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _check_pkg(pkg_dir: Path, kind: str) -> list[str]:
    violations: list[str] = []
    required = REQUIRED_FILES[kind]
    for fname in required:
        if not (pkg_dir / fname).exists():
            violations.append(f"{pkg_dir.relative_to(pkg_dir.parents[3])} 缺 {fname}")

    manifest_path = pkg_dir / "MANIFEST.json"
    if not manifest_path.exists():
        return violations
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        violations.append(f"{pkg_dir.relative_to(pkg_dir.parents[3])}/MANIFEST.json 解析失败: {exc}")
        return violations
    files = manifest.get("files", {})
    for fname, declared_sha in files.items():
        target = pkg_dir / fname
        if not target.exists():
            violations.append(f"{pkg_dir.relative_to(pkg_dir.parents[3])}/MANIFEST.json 列出但缺文件: {fname}")
            continue
        actual = _sha256(target)
        if actual != declared_sha:
            violations.append(
                f"{pkg_dir.relative_to(pkg_dir.parents[3])}/{fname} sha256 不一致: 实 {actual[:12]} ≠ MANIFEST {str(declared_sha)[:12]}"
            )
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
            if cat_dir.name == "catalog.yaml":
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
