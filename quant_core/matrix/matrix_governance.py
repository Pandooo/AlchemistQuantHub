"""Matrix governance helpers (simplified 2026-07-09).

temp_matrix dual-root concept removed — all matrices live in ``.data/matrix``
under a unified pipeline. This module retains only the upstream extraction
utility used by lineage scanning.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml


def _parse_frontmatter(text: str) -> dict[str, Any]:
    if not text.startswith("---"):
        return {}
    try:
        end = text.index("---", 3)
    except ValueError:
        return {}
    try:
        payload = yaml.safe_load(text[3:end]) or {}
    except yaml.YAMLError:
        return {}
    return payload if isinstance(payload, dict) else {}


def extract_upstream_matrices_from_text(text: str) -> tuple[str, ...]:
    names: set[str] = set()
    for match in re.finditer(r"\[\[matrix/([^|\]]+)", text):
        names.add(match.group(1).removesuffix(".md").removesuffix(".parquet"))
    for match in re.finditer(r"(?:^|/)\.data/matrix/([A-Za-z0-9_]+)\.(?:parquet|md)", text):
        names.add(match.group(1))
    return tuple(sorted(names))
