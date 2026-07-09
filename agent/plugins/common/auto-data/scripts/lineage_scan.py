#!/usr/bin/env python3
"""Read-only global lineage scanner for data-pipeline-update.

The scanner discovers matrix -> raw lineage from matrix metadata, compares raw
business watermarks with matrix watermarks, and emits a governance summary.
Raw file modification time is recorded only as diagnostic information; it is
not a freshness decision input. The scanner never writes matrix/cache/state
files.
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
from quant_core.matrix import store

WIKI_RAW_RE = re.compile(r"\[\[raw/([^|\]]+)")
PLAIN_RAW_RE = re.compile(r"(\.data/raw/[^\s,;，；]+)")
MARKET_WATERMARK_FALLBACKS = {
    "ricequant_cn_eq_stock_quote_1d_close",
    "wind_cn_eq_stock_mktinfo_1d_s_dq_close",
    "gild_cn_eq_stock_quote_1d_close",
}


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


def _read_md_text(md_path: Path) -> str:
    try:
        return md_path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _is_deprecated_matrix_md(md_path: Path) -> bool:
    text = _read_md_text(md_path)
    if not text:
        return False
    payload = _frontmatter_payload(text)
    alias = payload.get("matrix_alias")
    if isinstance(alias, dict) and str(alias.get("status", "")).lower() == "deprecated":
        return True
    if str(payload.get("status", "")).lower() == "deprecated":
        return True
    return "MATRIX_GOVERNANCE_DEPRECATION_START" in text


def _maintenance_scope(md_path: Path | None) -> dict[str, str]:
    if md_path is None:
        return {"scope": "raw_matrix", "reason": ""}
    text = _read_md_text(md_path)
    lowered = text.lower()
    matrix_class = ""
    owner_code = ""
    rebuild_hint = ""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("- matrix 类型:"):
            matrix_class = stripped.split(":", 1)[1].strip().split()[0]
        elif stripped.startswith("- owner_code:"):
            owner_code = stripped.split(":", 1)[1].strip().strip("`")
        elif stripped.startswith("- rebuild_hint:"):
            rebuild_hint = stripped.split(":", 1)[1].strip().strip("`")

    if matrix_class in {"factor", "temp_matrix"} or owner_code or rebuild_hint:
        return {
            "scope": "owner_pipeline",
            "reason": f"matrix_class={matrix_class or 'unknown'} owner={owner_code}".strip(),
            "owner_code": owner_code,
            "rebuild_hint": rebuild_hint,
        }
    if "strategy-derived" in lowered or "策略派生矩阵" in text or "不是基础 raw-state matrix" in text:
        return {
            "scope": "consumer_pipeline",
            "reason": "consumer/strategy derived matrix; not raw-to-matrix base maintenance",
            "owner_code": "",
            "rebuild_hint": "",
        }
    return {"scope": "raw_matrix", "reason": "", "owner_code": "", "rebuild_hint": ""}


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
    path = Path(path_text)
    if path.is_dir():
        value = store.watermark(path)  # 目录式 O(1): max 日文件名, 不读数据
    else:
        value = _matrix_watermark(path)  # 迁移窗口 legacy 单文件
    return value.date().isoformat() if value is not None else None


def _matrix_data_mtime(matrix_path: Path) -> float:
    """matrix 数据 mtime: 目录式取日文件 max, legacy 单文件取自身。"""
    if matrix_path.is_dir():
        files = store.list_data_files(matrix_path)
        if files:
            return max(f.stat().st_mtime for f in files)
    return matrix_path.stat().st_mtime


@lru_cache(maxsize=None)
def _cached_raw_watermark(path_text: str) -> str | None:
    value = _raw_watermark(Path(path_text))
    return value.date().isoformat() if value is not None else None


@lru_cache(maxsize=None)
def _cached_mtime(path_text: str) -> float | None:
    return _latest_mtime(Path(path_text))


@lru_cache(maxsize=None)
def _calendar_watermark_through_today(path_text: str) -> str | None:
    path = Path(path_text)
    try:
        df = store.read_all(path) if path.is_dir() else pd.read_parquet(path)
    except Exception:  # noqa: BLE001
        return None
    if isinstance(df.index, pd.MultiIndex):
        level = "biz_date" if "biz_date" in df.index.names else df.index.names[-1]
        raw_dates = df.index.get_level_values(level)
    else:
        raw_dates = df.index
    dates = pd.DatetimeIndex(pd.to_datetime(raw_dates, errors="coerce")).dropna().unique()
    if len(dates) == 0:
        return None
    today = pd.Timestamp.today().normalize()
    dates = pd.DatetimeIndex(dates)
    dates = dates[dates <= today]
    if len(dates) == 0:
        return None
    return dates.max().date().isoformat()


def _matrix_storage_path(matrix_root: Path, name: str) -> Path | None:
    """目录式 (新) 优先, 迁移窗口旧单文件 fallback; 均不存在返回 None。"""
    matrix_dir = store.matrix_dir(matrix_root, name)
    if store.exists(matrix_dir):
        return matrix_dir
    legacy = matrix_root / f"{name}.parquet"
    if legacy.exists():
        return legacy
    return None


def _latest_market_data_watermark(project_root: Path) -> str | None:
    matrix_root = project_root / ".data" / "matrix"
    for name in (
        "ricequant_cn_all_market_trading_calendar_1d_is_open",
        "wind_cn_all_market_trading_calendar_1d_is_open",
    ):
        path = _matrix_storage_path(matrix_root, name)
        if path is not None:
            try:
                watermark = _calendar_watermark_through_today(str(path))
                if watermark:
                    return watermark
            except Exception:  # noqa: BLE001
                continue
    for name in (
        "ricequant_cn_eq_stock_quote_1d_close",
        "wind_cn_eq_stock_mktinfo_1d_s_dq_close",
        "gild_cn_eq_stock_quote_1d_close",
    ):
        path = _matrix_storage_path(matrix_root, name)
        if path is not None:
            try:
                return _cached_matrix_watermark(str(path))
            except Exception:  # noqa: BLE001
                continue
    return None


def _stale_issues(
    *,
    matrix_name: str,
    matrix_path: Path,
    matrix_watermark: str | None,
    raw_paths: list[Path],
    project_root: Path,
    include_watermark: bool,
    latest_market_watermark: str | None,
) -> tuple[list[str], list[dict[str, Any]]]:
    issues: list[str] = []
    raw_stats: list[dict[str, Any]] = []
    matrix_mtime = _matrix_data_mtime(matrix_path)
    matrix_wm = pd.Timestamp(matrix_watermark) if matrix_watermark else None

    for raw_path in raw_paths:
        raw_info: dict[str, Any] = {
            "path": _rel(raw_path, project_root),
            "exists": raw_path.exists(),
            "watermark": None,
            "effective_watermark": None,
            "mtime": None,
        }
        if not raw_path.exists():
            issues.append(f"raw_missing:{_rel(raw_path, project_root)}")
            raw_stats.append(raw_info)
            continue

        raw_mtime = _cached_mtime(str(raw_path))
        raw_info["mtime"] = raw_mtime
        if raw_mtime is not None and raw_mtime > matrix_mtime:
            issues.append(f"raw_mtime_after_matrix_info:{_rel(raw_path, project_root)}")

        if include_watermark:
            raw_watermark = _cached_raw_watermark(str(raw_path))
            raw_info["watermark"] = raw_watermark
            if raw_watermark and matrix_wm is not None:
                raw_wm = pd.Timestamp(raw_watermark)
                effective_wm = raw_wm
                if latest_market_watermark and matrix_name not in MARKET_WATERMARK_FALLBACKS:
                    latest_market_wm = pd.Timestamp(latest_market_watermark)
                    if raw_wm > latest_market_wm:
                        effective_wm = latest_market_wm
                raw_info["effective_watermark"] = effective_wm.date().isoformat()
                if effective_wm > matrix_wm:
                    issues.append(
                        f"raw_watermark_gt_matrix:{_rel(raw_path, project_root)}:"
                        f"{raw_info['effective_watermark']}>{matrix_watermark}"
                    )
                elif raw_wm > matrix_wm:
                    issues.append(
                        f"raw_watermark_after_market_bound_info:{_rel(raw_path, project_root)}:"
                        f"{raw_watermark}>{matrix_watermark};effective={raw_info['effective_watermark']}"
                    )
        raw_stats.append(raw_info)
    return issues, raw_stats


def scan(project_root: Path, *, include_watermark: bool = True) -> dict[str, Any]:
    matrix_root = project_root / ".data" / "matrix"
    parquets = {
        name: store.matrix_dir(matrix_root, name)
        for name in store.list_matrices(matrix_root)
        if not name.startswith("temp_")
    }
    for path in matrix_root.glob("*.parquet"):  # 迁移窗口 legacy (目录式优先)
        if not path.stem.startswith("temp_"):
            parquets.setdefault(path.stem, path)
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
    latest_market_watermark = _latest_market_data_watermark(project_root) if include_watermark else None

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
            scope = {"scope": "raw_matrix", "reason": ""}
        else:
            scope = _maintenance_scope(md_path)
            raw_paths, parse_errors = _parse_raw_paths(md_path, project_root)
            issues.extend(parse_errors)

        matrix_watermark = None
        raw_stats: list[dict[str, Any]] = []
        if matrix_path is not None and scope["scope"] == "raw_matrix":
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
                latest_market_watermark=latest_market_watermark,
            )
            issues.extend(stale_issues)
        elif matrix_path is not None and include_watermark:
            try:
                matrix_watermark = _cached_matrix_watermark(str(matrix_path))
            except Exception as exc:  # noqa: BLE001
                issues.append(f"matrix_watermark_error:{type(exc).__name__}")

        category = "ok"
        if scope["scope"] != "raw_matrix":
            category = "owner_pipeline"
        elif any(issue.startswith("raw_watermark_gt_matrix") for issue in issues):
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
                "maintenance_scope": scope["scope"],
                "maintenance_reason": scope["reason"],
                "owner_code": scope.get("owner_code", ""),
                "rebuild_hint": scope.get("rebuild_hint", ""),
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
        "latest_market_watermark": latest_market_watermark,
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
        "owner_pipeline": [row for row in rows if row["category"] == "owner_pipeline"],
        "metadata_issues": [row for row in rows if row["category"] == "metadata"],
    }


def _print_text(payload: dict[str, Any], *, top: int) -> None:
    counts = payload["category_counts"]
    print(
        "matrix=%s parquet=%s md=%s watermark_checked=%s latest_market=%s ok=%s stale=%s owner_pipeline=%s metadata=%s"
        % (
            payload["total_matrix_names"],
            payload["parquet_count"],
            payload["md_count"],
            payload["watermark_checked"],
            payload.get("latest_market_watermark"),
            counts.get("ok", 0),
            counts.get("stale", 0),
            counts.get("owner_pipeline", 0),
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
