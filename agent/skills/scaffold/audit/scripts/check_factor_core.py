"""check_factor_core — factor 工作流是否收敛到 quant_core.factor 单一路径."""
from __future__ import annotations

import re
from pathlib import Path


# These legacy strings are forbidden probes, not accepted parameters. Keep them
# here so the audit gate catches regressions in public factor execution surfaces.
FORBIDDEN_LEGACY_PATTERNS = {
    "web/backend/executor/sandbox.py": [
        r"\bhorizons\b",
        r"available_horizons",
        r"--horizon\b",
        r"Phase A",
    ],
    "web/backend/routers/factor.py": [
        r"available_horizons",
        r"--horizon\b",
        r"\bhorizon\s*:\s*int",
        r"Phase A",
    ],
    "web/frontend/src/pages/Factor/_components/FactorQuickCheck.tsx": [
        r"available_horizons",
        r"HORIZON_OPTIONS",
        r"draftHorizon",
        r"report\.horizon",
        r"p\.set\('horizon'",
        r"Phase A",
    ],
    "data/pipeline/sources/factor_standard/cli.py": [
        r"--horizon\b",
        r"legacy_names",
        r"args\.horizon",
        r"Phase A",
    ],
    "data/pipeline/sources/factor_standard/README.md": [
        r"--horizon\b",
        r"Phase A",
    ],
    "agent/skills/factor/construct/SKILL.md": [r"Phase A"],
    "agent/skills/factor/construct/templates/construct_summary.md": [r"Phase A"],
    "agent/skills/factor/construct/scripts/run_checkpoints.py": [r"Phase A"],
    "web/backend/routers/literature.py": [r"Phase A"],
}

REQUIRED_SNIPPETS = {
    "web/backend/executor/sandbox.py": [
        "rebalance_period",
        "reads factor_standard artifacts; no Web-side calculation",
    ],
    "web/backend/routers/factor.py": [
        "rebalance_period",
        "available_rebalance_periods",
        "factor_standard 标准产物",
    ],
    "web/frontend/src/pages/Factor/_components/FactorQuickCheck.tsx": [
        "rebalance_period",
        "available_rebalance_periods",
        "REBALANCE_PERIOD_OPTIONS",
    ],
    "data/pipeline/sources/factor_standard/cli.py": [
        "--backtest-period",
        "--backtest-groups",
    ],
}


def _line_hits(text: str, patterns: list[str]) -> list[str]:
    hits: list[str] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for pattern in patterns:
            if re.search(pattern, line):
                hits.append(f"L{lineno}: /{pattern}/ -> {line.strip()[:160]}")
    return hits


def run(repo_root: Path) -> dict:
    violations: list[str] = []
    warnings: list[str] = []

    for rel, patterns in FORBIDDEN_LEGACY_PATTERNS.items():
        path = repo_root / rel
        if not path.exists():
            warnings.append(f"{rel} 不存在, 跳过 factor_core 收敛检查")
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for hit in _line_hits(text, patterns):
            violations.append(f"{rel}: {hit}")

    for rel, snippets in REQUIRED_SNIPPETS.items():
        path = repo_root / rel
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for snippet in snippets:
            if snippet not in text:
                violations.append(f"{rel}: 缺少必需片段 {snippet!r}")

    return {
        "status": "PASS" if not violations else "FAIL",
        "violations": violations,
        "warnings": warnings,
        "checked_files": len(FORBIDDEN_LEGACY_PATTERNS),
    }
