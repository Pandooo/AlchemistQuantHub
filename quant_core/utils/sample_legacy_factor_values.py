#!/usr/bin/env python3
"""Package legacy factor CSV files for local smoke tests.

This script is intentionally standalone so it can be copied to the legacy
remote machine. It expects legacy factor values in this layout:

    <source_root>/<factor_name>/<dialect>/<YYYYMMDD>.csv

Example:

    python3 sample_legacy_factor_values.py /remote/factor/root \
        -o legacy_factor_samples \
        --chunk-size 48M

By default it packages all historical YYYYMMDD.csv files for all factor
folders and all dialect folders. Use --factors / --dialects to restrict the
selection by folder name. Use --date-mode window to sample 5 trading days
ending at the first trading day on or after each anchor date:

    python3 sample_legacy_factor_values.py /remote/factor/root \
        -o legacy_factor_samples \
        --date-mode window \
        --calendar-file trade_dates.txt

    2015/07/02, 2018/07/02, 2020/07/02, 2025/07/02

The archive contains:

    trans/<factor_name>/<dialect>/<YYYYMMDD>.csv
    <prefix>.sample_manifest.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import sys
import tarfile
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Iterable


DEFAULT_ANCHORS = ("2015/07/02", "2018/07/02", "2020/07/02", "2025/07/02")
DEFAULT_CHUNK_SIZE = "48M"
ALL_SELECTOR = "all"
BUFFER_SIZE = 1024 * 1024
DATE_TOKEN_RE = re.compile(r"\b(\d{4})[-/]?(\d{2})[-/]?(\d{2})\b")
CSV_DATE_RE = re.compile(r"^\d{8}$")
SIZE_UNITS = {
    "": 1,
    "B": 1,
    "K": 1024,
    "KB": 1024,
    "KI": 1024,
    "KIB": 1024,
    "M": 1024**2,
    "MB": 1024**2,
    "MI": 1024**2,
    "MIB": 1024**2,
    "G": 1024**3,
    "GB": 1024**3,
    "GI": 1024**3,
    "GIB": 1024**3,
}


@dataclass
class WindowPlan:
    anchor: str
    target_date: str
    selected_date: str
    sample_dates: list[str]


@dataclass
class CopyStats:
    path: str
    factor: str
    dialect: str
    date: str
    size: int
    rows: int
    sha256: str


def parse_size(value: str) -> int:
    text = value.strip().upper()
    if not text:
        raise argparse.ArgumentTypeError("size must not be empty")

    number: list[str] = []
    unit: list[str] = []
    for char in text:
        if char.isdigit() or char == ".":
            if unit:
                raise argparse.ArgumentTypeError(f"invalid size: {value}")
            number.append(char)
        else:
            unit.append(char)

    if not number:
        raise argparse.ArgumentTypeError(f"invalid size: {value}")
    unit_text = "".join(unit)
    if unit_text not in SIZE_UNITS:
        raise argparse.ArgumentTypeError(f"unsupported size unit: {unit_text}")

    size = int(float("".join(number)) * SIZE_UNITS[unit_text])
    if size <= 0:
        raise argparse.ArgumentTypeError("size must be positive")
    return size


def parse_date_token(value: str) -> date:
    match = DATE_TOKEN_RE.search(value.strip())
    if not match:
        raise argparse.ArgumentTypeError(f"invalid date: {value}")
    year, month, day = (int(part) for part in match.groups())
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date: {value}") from exc


def date_text(value: date) -> str:
    return value.strftime("%Y%m%d")


def read_name_file(path: Path) -> list[str]:
    names: list[str] = []
    for raw_line in path.expanduser().read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        names.extend(split_name_tokens([line]))
    return names


def split_name_tokens(values: Iterable[str]) -> list[str]:
    names: list[str] = []
    for value in values:
        for token in value.split(","):
            name = token.strip()
            if name:
                names.append(name)
    return names


def has_all_selector(values: Iterable[str]) -> bool:
    return any(value.lower() == ALL_SELECTOR for value in values)


def unique_preserve_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            result.append(value)
            seen.add(value)
    return result


def discover_factor_names(source_root: Path) -> list[str]:
    return sorted(
        path.name
        for path in source_root.iterdir()
        if path.is_dir() and not path.name.startswith(".")
    )


def resolve_factor_names(
    source_root: Path,
    factor_args: Iterable[str] | None,
    factor_list: Path | None,
) -> list[str]:
    requested = split_name_tokens(factor_args or [])
    if factor_list is not None:
        requested.extend(read_name_file(factor_list))

    if not requested or has_all_selector(requested):
        return discover_factor_names(source_root)
    return unique_preserve_order(requested)


def discover_dialects_for_factor(factor_dir: Path) -> list[str]:
    if not factor_dir.is_dir():
        return []
    return sorted(
        path.name
        for path in factor_dir.iterdir()
        if path.is_dir() and not path.name.startswith(".")
    )


def discover_all_dialects(source_root: Path, factors: Iterable[str]) -> list[str]:
    dialects: set[str] = set()
    for factor in factors:
        dialects.update(discover_dialects_for_factor(source_root / factor))
    return sorted(dialects)


def resolve_dialect_names(
    dialect_args: Iterable[str] | None,
    *,
    all_dialects: bool,
) -> list[str] | None:
    requested = split_name_tokens(dialect_args or [])
    if all_dialects or not requested or has_all_selector(requested):
        return None
    return unique_preserve_order(requested)


def parse_csv_date(path: Path) -> date | None:
    if path.suffix.lower() != ".csv":
        return None
    if not CSV_DATE_RE.match(path.stem):
        return None
    return parse_date_token(path.stem)


def list_csv_date_files(dialect_dir: Path) -> list[Path]:
    dated_paths: list[tuple[date, Path]] = []
    for child in dialect_dir.iterdir():
        parsed = parse_csv_date(child)
        if parsed is not None and child.is_file():
            dated_paths.append((parsed, child))
    return [path for _, path in sorted(dated_paths, key=lambda item: (item[0], item[1].name))]


def load_calendar_file(path: Path) -> list[date]:
    dates: set[date] = set()
    text = path.expanduser().read_text(encoding="utf-8")
    for match in DATE_TOKEN_RE.finditer(text):
        dates.add(parse_date_token("".join(match.groups())))
    if not dates:
        raise ValueError(f"no dates found in calendar file: {path}")
    return sorted(dates)


def infer_calendar_dates(
    source_root: Path,
    factors: Iterable[str],
    dialects: Iterable[str] | None,
) -> list[date]:
    dates: set[date] = set()
    for factor in factors:
        factor_dir = source_root / factor
        if not factor_dir.is_dir():
            continue
        dialect_names = list(dialects) if dialects is not None else discover_dialects_for_factor(factor_dir)
        for dialect in dialect_names:
            dialect_dir = factor_dir / dialect
            if not dialect_dir.is_dir():
                continue
            for child in dialect_dir.iterdir():
                parsed = parse_csv_date(child)
                if parsed is not None:
                    dates.add(parsed)
    if not dates:
        raise ValueError("no YYYYMMDD.csv files found for calendar inference")
    return sorted(dates)


def choose_anchor_date(calendar: list[date], target: date, policy: str) -> date:
    if policy == "on-or-after":
        for item in calendar:
            if item >= target:
                return item
        raise ValueError(f"no trading date on or after {date_text(target)}")
    if policy == "on-or-before":
        for item in reversed(calendar):
            if item <= target:
                return item
        raise ValueError(f"no trading date on or before {date_text(target)}")
    if policy == "nearest":
        return min(calendar, key=lambda item: (abs((item - target).days), 0 if item >= target else 1))
    raise ValueError(f"unsupported anchor policy: {policy}")


def build_windows(
    anchors: Iterable[str],
    calendar: list[date],
    *,
    window: int,
    policy: str,
    allow_short_window: bool,
) -> list[WindowPlan]:
    if window <= 0:
        raise ValueError("window must be positive")
    if not calendar:
        raise ValueError("calendar must not be empty")

    index_by_date = {item: index for index, item in enumerate(calendar)}
    plans: list[WindowPlan] = []
    for anchor in anchors:
        target = parse_date_token(anchor)
        selected = choose_anchor_date(calendar, target, policy)
        selected_index = index_by_date[selected]
        start_index = selected_index - window + 1
        if start_index < 0:
            if not allow_short_window:
                raise ValueError(
                    f"not enough prior trading dates for anchor {anchor}: "
                    f"need {window}, have {selected_index + 1}"
                )
            start_index = 0
        sample_dates = [date_text(item) for item in calendar[start_index : selected_index + 1]]
        plans.append(
            WindowPlan(
                anchor=anchor,
                target_date=date_text(target),
                selected_date=date_text(selected),
                sample_dates=sample_dates,
            )
        )
    return plans


def copy_file_with_stats(source: Path, target: Path) -> CopyStats:
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    rows = 0
    last_byte = b""

    with source.open("rb") as src, target.open("wb") as dst:
        while True:
            block = src.read(BUFFER_SIZE)
            if not block:
                break
            dst.write(block)
            digest.update(block)
            size += len(block)
            rows += block.count(b"\n")
            last_byte = block[-1:]

    if size and last_byte != b"\n":
        rows += 1

    parts = target.parts
    factor, dialect, day = parts[-3], parts[-2], target.stem
    return CopyStats(
        path=str(Path(factor) / dialect / target.name),
        factor=factor,
        dialect=dialect,
        date=day,
        size=size,
        rows=rows,
        sha256=digest.hexdigest(),
    )


def copy_or_describe_csv(
    source: Path,
    staging_root: Path | None,
    *,
    archive_root_name: str,
    factor: str,
    dialect: str,
) -> dict[str, object]:
    if staging_root is None:
        return {
            "path": str(Path(factor) / dialect / source.name),
            "factor": factor,
            "dialect": dialect,
            "date": source.stem,
            "size": source.stat().st_size,
            "rows": None,
            "sha256": None,
        }

    target = staging_root / archive_root_name / factor / dialect / source.name
    return asdict(copy_file_with_stats(source, target))


def collect_or_copy_samples(
    source_root: Path,
    staging_root: Path | None,
    *,
    archive_root_name: str,
    factors: list[str],
    dialects: list[str] | None,
    sample_dates: list[str],
) -> tuple[list[dict[str, object]], list[dict[str, str]], int]:
    copied: list[dict[str, object]] = []
    missing: list[dict[str, str]] = []
    expected = 0

    for factor in factors:
        factor_dir = source_root / factor
        if dialects is None:
            dialect_names = discover_dialects_for_factor(factor_dir)
            if not dialect_names:
                missing.append(
                    {
                        "factor": factor,
                        "dialect": "",
                        "date": "",
                        "path": str(factor_dir),
                        "reason": "factor directory missing or has no dialect directories",
                    }
                )
                continue
        else:
            dialect_names = dialects

        for dialect in dialect_names:
            dialect_dir = factor_dir / dialect
            for sample_date in sample_dates:
                expected += 1
                source = dialect_dir / f"{sample_date}.csv"
                if not source.is_file():
                    missing.append(
                        {
                            "factor": factor,
                            "dialect": dialect,
                            "date": sample_date,
                            "path": str(source),
                            "reason": "missing csv",
                        }
                    )
                    continue

                copied.append(
                    copy_or_describe_csv(
                        source,
                        staging_root,
                        archive_root_name=archive_root_name,
                        factor=factor,
                        dialect=dialect,
                    )
                )

    return copied, missing, expected


def collect_or_copy_all_history(
    source_root: Path,
    staging_root: Path | None,
    *,
    archive_root_name: str,
    factors: list[str],
    dialects: list[str] | None,
) -> tuple[list[dict[str, object]], list[dict[str, str]], int, list[str]]:
    copied: list[dict[str, object]] = []
    missing: list[dict[str, str]] = []
    expected = 0
    dates: set[str] = set()

    for factor in factors:
        factor_dir = source_root / factor
        if dialects is None:
            dialect_names = discover_dialects_for_factor(factor_dir)
            if not dialect_names:
                missing.append(
                    {
                        "factor": factor,
                        "dialect": "",
                        "date": "",
                        "path": str(factor_dir),
                        "reason": "factor directory missing or has no dialect directories",
                    }
                )
                continue
        else:
            dialect_names = dialects

        for dialect in dialect_names:
            dialect_dir = factor_dir / dialect
            if not dialect_dir.is_dir():
                missing.append(
                    {
                        "factor": factor,
                        "dialect": dialect,
                        "date": "",
                        "path": str(dialect_dir),
                        "reason": "dialect directory missing",
                    }
                )
                continue

            csv_files = list_csv_date_files(dialect_dir)
            if not csv_files:
                missing.append(
                    {
                        "factor": factor,
                        "dialect": dialect,
                        "date": "",
                        "path": str(dialect_dir),
                        "reason": "no YYYYMMDD.csv files",
                    }
                )
                continue

            for source in csv_files:
                expected += 1
                dates.add(source.stem)
                copied.append(
                    copy_or_describe_csv(
                        source,
                        staging_root,
                        archive_root_name=archive_root_name,
                        factor=factor,
                        dialect=dialect,
                    )
                )

    return copied, missing, expected, sorted(dates)


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(BUFFER_SIZE)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def create_archive(
    staging_root: Path,
    archive_root_name: str,
    manifest_path: Path,
    archive_path: Path,
    *,
    overwrite: bool,
) -> Path:
    if archive_path.exists() and not overwrite:
        raise FileExistsError(f"archive exists, pass --overwrite to replace: {archive_path}")
    if archive_path.exists():
        archive_path.unlink()

    with tarfile.open(archive_path, "w:gz", compresslevel=9) as tar:
        tar.add(staging_root / archive_root_name, arcname=archive_root_name)
        tar.add(manifest_path, arcname=manifest_path.name)
    return archive_path


def split_archive(
    source: Path,
    output_dir: Path,
    *,
    chunk_size: int,
    prefix: str,
    overwrite: bool,
) -> tuple[list[dict[str, object]], str]:
    source_size = source.stat().st_size
    part_count = max(1, math.ceil(source_size / chunk_size))
    part_width = max(3, len(str(part_count)))
    expected_outputs = [
        output_dir / f"{prefix}.part{i:0{part_width}d}.bin" for i in range(1, part_count + 1)
    ]
    existing = [path for path in expected_outputs if path.exists()]
    if existing and not overwrite:
        names = ", ".join(path.name for path in existing[:5])
        more = "" if len(existing) <= 5 else f", ... ({len(existing)} files)"
        raise FileExistsError(f"split output exists, pass --overwrite to replace: {names}{more}")

    source_hash = hashlib.sha256()
    parts: list[dict[str, object]] = []
    with source.open("rb") as src:
        for part_index in range(1, part_count + 1):
            part_path = output_dir / f"{prefix}.part{part_index:0{part_width}d}.bin"
            remaining = min(chunk_size, source_size - (part_index - 1) * chunk_size)
            part_hash = hashlib.sha256()
            written = 0
            with part_path.open("wb") as dst:
                while remaining > 0:
                    block = src.read(min(BUFFER_SIZE, remaining))
                    if not block:
                        break
                    dst.write(block)
                    source_hash.update(block)
                    part_hash.update(block)
                    written += len(block)
                    remaining -= len(block)
            parts.append(
                {
                    "index": part_index,
                    "path": part_path.name,
                    "size": written,
                    "sha256": part_hash.hexdigest(),
                }
            )
    return parts, source_hash.hexdigest()


def write_json(path: Path, payload: dict[str, object]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def format_values(values: Iterable[str], *, limit: int = 20) -> str:
    items = list(values)
    if not items:
        return ""
    if len(items) <= limit:
        return ", ".join(items)

    head_count = max(1, limit // 2)
    tail_count = max(1, limit - head_count)
    head = ", ".join(items[:head_count])
    tail = ", ".join(items[-tail_count:])
    return f"{head}, ... ({len(items) - limit} more), {tail}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Package legacy factor values into a trans-like tree.",
    )
    parser.add_argument(
        "source_root",
        type=Path,
        help="Legacy root containing <factor>/<dialect>/<YYYYMMDD>.csv",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=Path("./legacy_factor_sample_packages"),
        help="Package output directory",
    )
    parser.add_argument(
        "--staging-dir",
        type=Path,
        default=None,
        help="Temporary staging directory, defaults under output-dir",
    )
    parser.add_argument(
        "--date-mode",
        choices=["all", "window"],
        default="all",
        help="Date selection mode: all copies every historical CSV; window uses anchors/window sampling",
    )
    parser.add_argument(
        "--all-history",
        dest="date_mode",
        action="store_const",
        const="all",
        help="Copy every historical YYYYMMDD.csv file (default)",
    )
    parser.add_argument(
        "--sample-window",
        dest="date_mode",
        action="store_const",
        const="window",
        help="Compatibility shortcut for --date-mode window",
    )
    parser.add_argument(
        "--anchors",
        nargs="+",
        default=list(DEFAULT_ANCHORS),
        help="Anchor dates for --date-mode window, supports YYYYMMDD, YYYY-MM-DD, or YYYY/MM/DD",
    )
    parser.add_argument(
        "--window",
        type=int,
        default=5,
        help="Number of trading dates to keep per anchor in --date-mode window",
    )
    parser.add_argument(
        "--anchor-policy",
        choices=["on-or-after", "on-or-before", "nearest"],
        default="on-or-after",
        help="How to map an anchor to a trading date",
    )
    parser.add_argument(
        "--calendar-file",
        type=Path,
        default=None,
        help="Optional trading calendar file for --date-mode window. If omitted, infer dates from CSV names",
    )
    parser.add_argument(
        "--factors",
        nargs="+",
        default=None,
        help="Factor folder names, comma or space separated. Use all or omit for every factor directory",
    )
    parser.add_argument(
        "--factor-list",
        type=Path,
        default=None,
        help="Optional text file with one factor name per line",
    )
    parser.add_argument(
        "--dialects",
        nargs="+",
        default=None,
        help="Dialect folder names, comma or space separated. Use all or omit for every dialect directory",
    )
    parser.add_argument(
        "--all-dialects",
        action="store_true",
        help="Compatibility alias for --dialects all",
    )
    parser.add_argument(
        "--archive-root-name",
        default="trans",
        help="Top-level directory name inside the archive",
    )
    parser.add_argument(
        "--prefix",
        default=None,
        help="Output file prefix, defaults to legacy_factor_sample_<timestamp>",
    )
    parser.add_argument(
        "--chunk-size",
        type=parse_size,
        default=parse_size(DEFAULT_CHUNK_SIZE),
        help=f"Split size, supports K/M/G suffixes (default: {DEFAULT_CHUNK_SIZE})",
    )
    parser.add_argument(
        "--max-mb",
        type=int,
        default=None,
        help="Compatibility alias for --chunk-size, in MB. Overrides --chunk-size",
    )
    parser.add_argument(
        "--split",
        choices=["auto", "always", "never"],
        default="auto",
        help="Split archive mode. auto splits only when archive exceeds chunk-size",
    )
    parser.add_argument("--keep-archive", action="store_true", help="Keep tar.gz after splitting")
    parser.add_argument("--keep-staging", action="store_true", help="Keep staging directory")
    parser.add_argument("--allow-short-window", action="store_true", help="Allow fewer dates near calendar start")
    parser.add_argument("--strict", action="store_true", help="Abort packaging if any expected CSV is missing")
    parser.add_argument("--dry-run", action="store_true", help="Show plan without copying or packaging")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing outputs for the same prefix")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    source_root = args.source_root.expanduser().resolve()
    if not source_root.is_dir():
        parser.error(f"source_root does not exist or is not a directory: {source_root}")

    prefix = args.prefix or f"legacy_factor_sample_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    output_dir = args.output_dir.expanduser().resolve()
    staging_dir = (
        args.staging_dir.expanduser().resolve()
        if args.staging_dir is not None
        else output_dir / f"{prefix}_staging"
    )
    chunk_size = args.max_mb * 1024 * 1024 if args.max_mb is not None else args.chunk_size

    factors = resolve_factor_names(source_root, args.factors, args.factor_list)
    if not factors:
        parser.error(f"no factor directories found under {source_root}")

    dialects = resolve_dialect_names(args.dialects, all_dialects=args.all_dialects)
    if dialects is None:
        discovered = discover_all_dialects(source_root, factors)
        if not discovered:
            parser.error("no dialect directories found")
        print(f"[dialects] using all discovered dialects: {format_values(discovered)}")

    staging_root = None if args.dry_run else staging_dir
    if staging_root is not None:
        if staging_root.exists():
            if not args.overwrite:
                parser.error(f"staging directory exists, pass --overwrite to replace: {staging_root}")
            shutil.rmtree(staging_root)
        staging_root.mkdir(parents=True)
        output_dir.mkdir(parents=True, exist_ok=True)

    if args.date_mode == "window":
        if args.calendar_file is not None:
            calendar = load_calendar_file(args.calendar_file)
            calendar_source = str(args.calendar_file.expanduser().resolve())
        else:
            calendar = infer_calendar_dates(source_root, factors, dialects)
            calendar_source = "inferred-from-csv-names"

        windows = build_windows(
            args.anchors,
            calendar,
            window=args.window,
            policy=args.anchor_policy,
            allow_short_window=args.allow_short_window,
        )
        sample_dates = unique_preserve_order(day for plan in windows for day in plan.sample_dates)
        copied, missing, expected = collect_or_copy_samples(
            source_root,
            staging_root,
            archive_root_name=args.archive_root_name,
            factors=factors,
            dialects=dialects,
            sample_dates=sample_dates,
        )
        calendar_dates = len(calendar)
        calendar_start = date_text(calendar[0])
        calendar_end = date_text(calendar[-1])
    else:
        windows = []
        calendar_source = "discovered-from-selected-csv-files"
        copied, missing, expected, sample_dates = collect_or_copy_all_history(
            source_root,
            staging_root,
            archive_root_name=args.archive_root_name,
            factors=factors,
            dialects=dialects,
        )
        if expected == 0:
            parser.error("no YYYYMMDD.csv files found for selected factors/dialects")
        calendar_dates = len(sample_dates)
        calendar_start = sample_dates[0] if sample_dates else None
        calendar_end = sample_dates[-1] if sample_dates else None

    manifest: dict[str, object] = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "source_root": str(source_root),
        "archive_root_name": args.archive_root_name,
        "date_mode": args.date_mode,
        "calendar": {
            "source": calendar_source,
            "dates": calendar_dates,
            "start": calendar_start,
            "end": calendar_end,
        },
        "anchors": list(args.anchors) if args.date_mode == "window" else [],
        "anchor_policy": args.anchor_policy if args.date_mode == "window" else None,
        "window": args.window if args.date_mode == "window" else None,
        "windows": [asdict(item) for item in windows],
        "sample_dates": sample_dates,
        "factor_count": len(factors),
        "factors": factors,
        "dialects": "per-factor-discovered" if dialects is None else dialects,
        "expected_files": expected,
        "copied_files": len(copied),
        "missing_files": len(missing),
        "files": copied,
        "missing": missing,
    }

    print("=" * 72)
    print("Legacy factor sample plan")
    print(f"source_root: {source_root}")
    print(f"date_mode: {args.date_mode}")
    print(f"calendar: {calendar_dates} dates ({calendar_start}..{calendar_end}), {calendar_source}")
    print(f"factors: {len(factors)}")
    print(f"dates: {format_values(sample_dates)}")
    for plan in windows:
        print(f"  anchor {plan.anchor} -> {plan.selected_date}: {format_values(plan.sample_dates)}")
    print(f"expected_files: {expected}")
    print(f"available_files: {len(copied)}")
    print(f"missing_files: {len(missing)}")
    if missing:
        print("missing preview:")
        for item in missing[:20]:
            print(f"  {item['factor']}/{item['dialect']}/{item['date']}.csv")
        if len(missing) > 20:
            print(f"  ... {len(missing) - 20} more")

    if args.dry_run:
        print("[dry-run] no files written")
        return 2 if args.strict and missing else 0

    sample_manifest_path = staging_dir / f"{prefix}.sample_manifest.json"
    write_json(sample_manifest_path, manifest)
    external_sample_manifest_path = output_dir / f"{prefix}.sample_manifest.json"
    if external_sample_manifest_path.exists() and not args.overwrite:
        parser.error(f"manifest exists, pass --overwrite to replace: {external_sample_manifest_path}")
    write_json(external_sample_manifest_path, manifest)

    if args.strict and missing:
        print("[strict] missing files found; package was not created")
        if not args.keep_staging:
            shutil.rmtree(staging_dir)
        return 2

    archive_path = output_dir / f"{prefix}.tar.gz"
    create_archive(
        staging_dir,
        args.archive_root_name,
        sample_manifest_path,
        archive_path,
        overwrite=args.overwrite,
    )
    archive_size = archive_path.stat().st_size
    should_split = args.split == "always" or (args.split == "auto" and archive_size > chunk_size)

    parts: list[dict[str, object]] = []
    archive_sha256 = hash_file(archive_path)
    if should_split:
        parts, archive_sha256 = split_archive(
            archive_path,
            output_dir,
            chunk_size=chunk_size,
            prefix=prefix,
            overwrite=args.overwrite,
        )
        if not args.keep_archive:
            archive_path.unlink()

    package_manifest: dict[str, object] = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "archive": {
            "path": archive_path.name,
            "size": archive_size,
            "sha256": archive_sha256,
            "kept": archive_path.exists(),
        },
        "chunk_size": chunk_size,
        "split_mode": args.split,
        "part_count": len(parts),
        "parts": parts,
        "sample_manifest": external_sample_manifest_path.name,
        "reassemble": f"cat {prefix}.part*.bin > {prefix}.tar.gz" if parts else None,
    }
    package_manifest_path = output_dir / f"{prefix}.package_manifest.json"
    if package_manifest_path.exists() and not args.overwrite:
        parser.error(f"package manifest exists, pass --overwrite to replace: {package_manifest_path}")
    write_json(package_manifest_path, package_manifest)

    if not args.keep_staging:
        shutil.rmtree(staging_dir)

    print("=" * 72)
    print("Package complete")
    print(f"output_dir: {output_dir}")
    print(f"sample_manifest: {external_sample_manifest_path.name}")
    print(f"package_manifest: {package_manifest_path.name}")
    if parts:
        total_part_size = sum(int(part["size"]) for part in parts)
        print(f"parts: {len(parts)}, total {total_part_size / 1024 / 1024:.1f} MB")
        for part in parts:
            print(f"  {part['path']} ({int(part['size']) / 1024 / 1024:.1f} MB)")
    else:
        print(f"archive: {archive_path.name} ({archive_size / 1024 / 1024:.1f} MB)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
