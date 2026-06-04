#!/usr/bin/env python3
"""Read-only global lineage scanner for data-pipeline-update.

The scanner discovers matrix -> raw lineage from matrix metadata, compares raw
mtime/watermark with matrix mtime/watermark, and emits a governance summary.
It never writes matrix/cache/state files.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from quant_core.data.adapter.time_consistency import (
    _latest_mtime,
    _matrix_watermark,
    _raw_watermark,
)

WIKI_RAW_RE = re.compile(r"\[\[raw/([^|\]]+)")
PLAIN_RAW_RE = re.compile(r"(\.data/raw/[^\s,;，；]+)")


def _frontmatter_payload(text: str) -> dict[str, Any]:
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


def _is_deprecated_matrix_md(md_path: Path) -> bool:
    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError:
        return False
    payload = _frontmatter_payload(text)
    alias = payload.get("matrix_alias")
    if isinstance(alias, dict) and str(alias.get("status", "")).lower() == "deprecated":
        return True
    if str(payload.get("status", "")).lower() == "deprecated":
        return True
    return "MATRIX_GOVERNANCE_DEPRECATION_START" in text


def _rel(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _parse_raw_paths(md_path: Path, project_root: Path) -> tuple[list[Path], list[str]]:
    raw_root = project_root / ".data" / "raw"
    errors: list[str] = []
    paths: list[Path] = []
    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError as exc:
        return [], [f"md_read_error:{type(exc).__name__}"]

    raw_line_count = 0
    for line in text.splitlines():
        if not line.strip().startswith("- 来源 raw:"):
            continue
        raw_line_count += 1
        payload = line.split(":", 1)[1].strip()
        match = WIKI_RAW_RE.search(payload)
        if match:
            rel_path = match.group(1).removesuffix("/README").strip("/")
            paths.append(raw_root / rel_path)
            continue
        match = PLAIN_RAW_RE.search(payload)
        if match:
            paths.append(project_root / match.group(1).strip().strip("/"))
            continue
        errors.append("raw_line_unparsed")

    if raw_line_count == 0:
        errors.append("raw_line_missing")

    unique_paths: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        key = str(path)
        if key not in seen:
            seen.add(key)
            unique_paths.append(path)
    return unique_paths, errors


@lru_cache(maxsize=None)
def _cached_matrix_watermark(path_text: str) -> str | None:
    value = _matrix_watermark(Path(path_text))
    return value.date().isoformat() if value is not None else None


@lru_cache(maxsize=None)
def _cached_raw_watermark(path_text: str) -> str | None:
    value = _raw_watermark(Path(path_text))
    return value.date().isoformat() if value is not None else None


@lru_cache(maxsize=None)
def _cached_mtime(path_text: str) -> float | None:
    return _latest_mtime(Path(path_text))


def _stale_issues(
    *,
    matrix_name: str,
    matrix_path: Path,
    matrix_watermark: str | None,
    raw_paths: list[Path],
    project_root: Path,
    include_watermark: bool,
) -> tuple[list[str], list[dict[str, Any]]]:
    issues: list[str] = []
    raw_stats: list[dict[str, Any]] = []
    matrix_mtime = matrix_path.stat().st_mtime
    matrix_wm = pd.Timestamp(matrix_watermark) if matrix_watermark else None

    for raw_path in raw_paths:
        raw_info: dict[str, Any] = {
            "path": _rel(raw_path, project_root),
            "exists": raw_path.exists(),
            "watermark": None,
            "mtime": None,
        }
        if not raw_path.exists():
            issues.append(f"raw_missing:{_rel(raw_path, project_root)}")
            raw_stats.append(raw_info)
            continue

        raw_mtime = _cached_mtime(str(raw_path))
        raw_info["mtime"] = raw_mtime
        if raw_mtime is not None and raw_mtime > matrix_mtime:
            issues.append(f"raw_mtime_gt_matrix:{_rel(raw_path, project_root)}")

        if include_watermark:
            raw_watermark = _cached_raw_watermark(str(raw_path))
            raw_info["watermark"] = raw_watermark
            if raw_watermark and matrix_wm is not None:
                raw_wm = pd.Timestamp(raw_watermark)
                if raw_wm > matrix_wm:
                    issues.append(
                        f"raw_watermark_gt_matrix:{_rel(raw_path, project_root)}:"
                        f"{raw_watermark}>{matrix_watermark}"
                    )
        raw_stats.append(raw_info)
    return issues, raw_stats


def scan(project_root: Path, *, include_watermark: bool = True) -> dict[str, Any]:
    matrix_root = project_root / ".data" / "matrix"
    parquets = {
        path.stem: path
        for path in matrix_root.glob("*.parquet")
        if not path.stem.startswith("temp_")
    }
    mds = {
        path.stem: path
        for path in matrix_root.glob("*.md")
        if path.stem.lower() not in {"catalog", "catalogue", "index"}
        and not path.stem.startswith("temp_")
    }
    deprecated_names = {
        name for name, md_path in mds.items() if _is_deprecated_matrix_md(md_path)
    }
    all_names = sorted((set(parquets) | set(mds)) - deprecated_names)

    rows: list[dict[str, Any]] = []
    for name in all_names:
        matrix_path = parquets.get(name)
        md_path = mds.get(name)
        issues: list[str] = []
        raw_paths: list[Path] = []

        if matrix_path is None:
            issues.append("parquet_missing")
        if md_path is None:
            issues.append("md_missing")
        else:
            raw_paths, parse_errors = _parse_raw_paths(md_path, project_root)
            issues.extend(parse_errors)

        matrix_watermark = None
        raw_stats: list[dict[str, Any]] = []
        if matrix_path is not None:
            try:
                if include_watermark:
                    matrix_watermark = _cached_matrix_watermark(str(matrix_path))
            except Exception as exc:  # noqa: BLE001
                issues.append(f"matrix_watermark_error:{type(exc).__name__}")
            stale_issues, raw_stats = _stale_issues(
                matrix_name=name,
                matrix_path=matrix_path,
                matrix_watermark=matrix_watermark,
                raw_paths=raw_paths,
                project_root=project_root,
                include_watermark=include_watermark,
            )
            issues.extend(stale_issues)

        category = "ok"
        if any(issue.startswith(("raw_mtime_gt_matrix", "raw_watermark_gt_matrix")) for issue in issues):
            category = "stale"
        elif any(
            issue in {"md_missing", "parquet_missing", "raw_line_missing", "raw_line_unparsed"}
            or issue.startswith("raw_missing:")
            for issue in issues
        ):
            category = "metadata"

        rows.append(
            {
                "name": name,
                "category": category,
                "matrix_watermark": matrix_watermark,
                "raws": raw_stats,
                "issues": issues,
            }
        )

    category_counts = Counter(row["category"] for row in rows)
    issue_counts: Counter[str] = Counter()
    stale_by_raw: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        for issue in row["issues"]:
            issue_counts[issue.split(":", 1)[0]] += 1
        if row["category"] == "stale":
            for raw in row["raws"]:
                stale_by_raw[str(raw["path"])].append(row["name"])

    return {
        "total_matrix_names": len(rows),
        "parquet_count": len(parquets),
        "md_count": len(mds),
        "deprecated_count": len(deprecated_names),
        "deprecated_names": sorted(deprecated_names),
        "watermark_checked": include_watermark,
        "category_counts": dict(category_counts),
        "issue_counts": dict(issue_counts),
        "stale_by_raw": {
            key: value
            for key, value in sorted(
                stale_by_raw.items(),
                key=lambda item: (-len(item[1]), item[0]),
            )
        },
        "stale": [row for row in rows if row["category"] == "stale"],
        "metadata_issues": [row for row in rows if row["category"] == "metadata"],
    }


def _print_text(payload: dict[str, Any], *, top: int) -> None:
    counts = payload["category_counts"]
    print(
        "matrix=%s parquet=%s md=%s watermark_checked=%s ok=%s stale=%s metadata=%s"
        % (
            payload["total_matrix_names"],
            payload["parquet_count"],
            payload["md_count"],
            payload["watermark_checked"],
            counts.get("ok", 0),
            counts.get("stale", 0),
            counts.get("metadata", 0),
        )
    )
    print("issues=" + json.dumps(payload["issue_counts"], ensure_ascii=False, sort_keys=True))
    print()
    print("top stale raw fanout:")
    for raw_path, matrices in list(payload["stale_by_raw"].items())[:top]:
        print(f"- {raw_path}: {len(matrices)}")
        for matrix in matrices[: min(8, len(matrices))]:
            print(f"  - {matrix}")
        if len(matrices) > 8:
            print(f"  - ... {len(matrices) - 8} more")
    if payload["metadata_issues"]:
        print()
        print("metadata issues:")
        for row in payload["metadata_issues"]:
            print(f"- {row['name']}: {', '.join(row['issues'])}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan matrix raw lineage without writing data.")
    parser.add_argument("--root", default=".", help="AQH project root")
    parser.add_argument("--json", action="store_true", help="emit full JSON payload")
    parser.add_argument("--top", type=int, default=20, help="top raw fanout rows for text output")
    parser.add_argument(
        "--mtime-only",
        action="store_true",
        help="skip parquet date-column scans; faster but misses watermark-only stale cases",
    )
    args = parser.parse_args()

    project_root = Path(args.root).resolve()
    payload = scan(project_root, include_watermark=not args.mtime_only)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        _print_text(payload, top=args.top)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
