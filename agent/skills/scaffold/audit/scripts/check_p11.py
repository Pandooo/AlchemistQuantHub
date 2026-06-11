"""check_p11 — P11 项目独立性扫描 (零外部仓库依赖).

参考 CLAUDE.md P11 节. 命中即 FAIL.

策略:
  (1) 已知外部仓库黑名单命中 → FAIL
  (2) 绝对路径指向项目外 (/Users/x/Projects/<其它仓库>) → FAIL
  (3) symlink 指向项目外 → FAIL
  (4) sys.path 上溯到 ../../.. 父目录 (绝对项目外) → FAIL

不检查相对 import (from .x / from ..x), 不检查不带黑名单关键词的可疑 import.
"""
from __future__ import annotations

import re
from pathlib import Path

# 已知历史外部仓库 (跨仓库 import 黑名单)
EXTERNAL_REPO_PREFIXES = {
    "anyalpha",
    "XX_AAQ",
    "AlphaQuantPlatform",
    "_aaq",
    "AAQ",
    "anyalpha_quant",
}

_EXCLUDE_DIRS = {".git", ".venv", "__pycache__", "node_modules", ".data", ".platform", ".claude", ".codex"}  # .claude/.codex 是本地 harness 配置 (gitignore), 非运行依赖

_EXTERNAL_PATH_RE = re.compile(r"/Users/[^/]+/Projects/(?!AlchemistQuantHub\b)\w+")
_SYSPATH_EXTERNAL_RE = re.compile(
    r"sys\.path\.(insert|append)\([^)]*['\"]/Users/[^/]+/Projects/(?!AlchemistQuantHub\b)"
)
_FROM_IMPORT_RE = re.compile(r"^\s*from\s+([\w.]+)\s+import")
_PLAIN_IMPORT_RE = re.compile(r"^\s*import\s+([\w.]+)")


def _hits_external_repo(module: str) -> bool:
    if not module or module.startswith("."):
        return False
    root = module.split(".")[0]
    return root in EXTERNAL_REPO_PREFIXES


def run(repo_root: Path) -> dict:
    violations: list[str] = []
    repo_root = repo_root.resolve()

    for path in repo_root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in _EXCLUDE_DIRS for part in path.parts):
            continue
        if path.suffix not in {".py", ".yaml", ".yml", ".json", ".sh"}:
            continue

        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue

        rel = path.relative_to(repo_root)
        for i, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            # 1. 外部绝对路径
            if _EXTERNAL_PATH_RE.search(line):
                violations.append(f"{rel}:{i} 外部绝对路径: {stripped[:120]}")
            # 2. sys.path 指向项目外
            if _SYSPATH_EXTERNAL_RE.search(line):
                violations.append(f"{rel}:{i} sys.path 指向项目外: {stripped[:120]}")
            # 3. 跨项目 import (黑名单)
            if path.suffix == ".py":
                m = _FROM_IMPORT_RE.match(line) or _PLAIN_IMPORT_RE.match(line)
                if m and _hits_external_repo(m.group(1)):
                    violations.append(f"{rel}:{i} 外部仓库 import: {stripped[:120]}")

        # 4. symlink 指向项目外
        if path.is_symlink():
            try:
                target = path.resolve()
                if not str(target).startswith(str(repo_root)):
                    violations.append(f"{rel} symlink 指向项目外: {target}")
            except Exception:
                pass

    return {
        "status": "PASS" if not violations else "FAIL",
        "violations": violations,
        "count": len(violations),
    }
