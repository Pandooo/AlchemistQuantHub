"""check_contract — quant_core Public Interfaces 影响范围扫描.

输入: REPO_ROOT
输出: dict (含 public symbols 集合 + 反查上层引用清单)

策略:
  1. parse quant_core/__init__.py + 子模块 __init__.py 抽 public symbols
  2. parse quant_core/README.md "Public Interfaces" 章节 (在 ## ## 之间) 抽 declared 符号
  3. grep factor/standard / strategy/standard / agent/skills / quant_core/<其它> 中对各符号的引用次数
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

QUANT_CORE_SUBMODULES = (
    "attribution", "data", "factor", "optimizer",
    "runtime", "scorer", "spec", "strategy", "version",
)


def _public_symbols_from_init(init_path: Path) -> set[str]:
    if not init_path.exists():
        return set()
    try:
        tree = ast.parse(init_path.read_text(encoding="utf-8"))
    except Exception:
        return set()
    syms: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "__all__":
                    if isinstance(node.value, (ast.List, ast.Tuple)):
                        for el in node.value.elts:
                            if isinstance(el, ast.Constant) and isinstance(el.value, str):
                                syms.add(el.value)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                name = alias.asname or alias.name
                if not name.startswith("_") and name != "*":
                    syms.add(name)
    return syms


def _declared_in_readme(readme_path: Path) -> set[str]:
    if not readme_path.exists():
        return set()
    text = readme_path.read_text(encoding="utf-8", errors="ignore")
    m = re.search(r"##\s+Public Interfaces.*?\n(.*?)(?=\n##\s)", text, re.DOTALL)
    if not m:
        return set()
    block = m.group(1)
    syms: set[str] = set()
    for match in re.finditer(r"\bfrom\s+quant_core\.[\w.]+\s+import\s+([^\n]+)", block):
        for sym in match.group(1).split(","):
            sym = sym.strip()
            if sym:
                syms.add(sym.split(" as ")[0].strip())
    return syms


def _grep_count(repo_root: Path, symbol: str) -> int:
    """统计 symbol 在上层 (factor / strategy / agent/skills) 的字面引用次数."""
    cnt = 0
    for sub in ("factor", "strategy", "agent/skills", "data"):
        sub_dir = repo_root / sub
        if not sub_dir.exists():
            continue
        for path in sub_dir.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            cnt += len(re.findall(rf"\b{re.escape(symbol)}\b", text))
    return cnt


def run(repo_root: Path) -> dict:
    qc_root = repo_root / "quant_core"
    top_init = qc_root / "__init__.py"
    readme = qc_root / "README.md"

    top_syms = _public_symbols_from_init(top_init)
    sub_syms: dict[str, set[str]] = {}
    for sub in QUANT_CORE_SUBMODULES:
        sub_init = qc_root / sub / "__init__.py"
        sub_syms[sub] = _public_symbols_from_init(sub_init)

    declared_syms = _declared_in_readme(readme)
    all_syms = top_syms.union(*sub_syms.values()).union(declared_syms)

    usage = {sym: _grep_count(repo_root, sym) for sym in sorted(all_syms)}
    high_impact = {s: c for s, c in usage.items() if c >= 5}

    return {
        "summary": f"{len(all_syms)} public symbols, {len(high_impact)} 高影响 (>=5 处引用)",
        "top_symbols": sorted(top_syms),
        "submodule_symbols": {k: sorted(v) for k, v in sub_syms.items()},
        "readme_declared": sorted(declared_syms),
        "usage": usage,
        "high_impact": high_impact,
    }
