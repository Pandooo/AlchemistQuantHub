"""Model checkpoint registry helpers.

The registry is a deterministic inventory for model-based factors. It records
which year/seed checkpoints exist, pairs them with year-level manifests, and
reports missing seeds before a factor is treated as reproducible.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

CHECKPOINT_SUFFIXES = {".pt", ".pth", ".ckpt"}
CHECKPOINT_RE = re.compile(
    r"(?:^|[_-])(?:year[_-]?)?(?P<year>20\d{2}|19\d{2})[_-].*?seed[_-]?(?P<seed>\d+)",
    re.IGNORECASE,
)
MANIFEST_RE = re.compile(
    r"(?:^|[_-])(?:year[_-]?)?(?P<year>20\d{2}|19\d{2})[_-]?manifest\.json$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ModelCheckpointRecord:
    factor_code: str
    dataset: str
    mode: str
    year: int
    seed: int
    path: str
    manifest_path: str
    size_bytes: int
    mtime_iso: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MissingCheckpointSeed:
    dataset: str
    mode: str
    year: int
    missing_seeds: list[int]


@dataclass(frozen=True)
class CheckpointRegistryReport:
    status: str
    root: str
    expected_seed_count: int | None
    records: list[ModelCheckpointRecord]
    missing: list[MissingCheckpointSeed] = field(default_factory=list)
    generated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "root": self.root,
            "expected_seed_count": self.expected_seed_count,
            "records": [asdict(record) for record in self.records],
            "missing": [asdict(item) for item in self.missing],
            "generated_at": self.generated_at,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)


def _utc_iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def parse_checkpoint_filename(path: str | Path) -> dict[str, int | str] | None:
    """Parse known year/seed checkpoint and year manifest filenames."""

    p = Path(path)
    if p.suffix.lower() in CHECKPOINT_SUFFIXES:
        match = CHECKPOINT_RE.search(p.name)
        if match:
            return {"kind": "checkpoint", "year": int(match.group("year")), "seed": int(match.group("seed"))}
    match = MANIFEST_RE.search(p.name)
    if match:
        return {"kind": "manifest", "year": int(match.group("year"))}
    return None


def _infer_dataset_mode(root: Path, checkpoint_path: Path) -> tuple[str, str]:
    rel_parent = checkpoint_path.relative_to(root).parent
    parts = rel_parent.parts
    if len(parts) >= 2:
        return parts[-2], parts[-1]
    if len(parts) == 1:
        return parts[0], ""
    return "", ""


def _manifest_summary(path: Path) -> dict[str, Any]:
    if not path.exists() or path.stat().st_size > 2_000_000:
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(payload, dict):
        return {}
    scalar_types = (str, int, float, bool, type(None))
    summary: dict[str, Any] = {}
    for key, value in payload.items():
        if isinstance(value, scalar_types):
            summary[key] = value
        elif isinstance(value, dict):
            nested = {k: v for k, v in value.items() if isinstance(v, scalar_types)}
            if nested:
                summary[key] = nested
    return summary


def scan_checkpoint_dir(
    root: str | Path,
    *,
    expected_seed_count: int | None = 3,
    factor_code: str = "",
) -> CheckpointRegistryReport:
    """Scan a checkpoint directory and report reproducibility coverage."""

    root_path = Path(root).resolve()
    if expected_seed_count is not None and expected_seed_count <= 0:
        raise ValueError("expected_seed_count must be positive or None")
    if not root_path.exists():
        raise FileNotFoundError(root_path)

    manifests: dict[tuple[str, str, int], Path] = {}
    checkpoint_paths: list[Path] = []
    for path in sorted(root_path.rglob("*")):
        if not path.is_file():
            continue
        parsed = parse_checkpoint_filename(path)
        if not parsed:
            continue
        dataset, mode = _infer_dataset_mode(root_path, path)
        if parsed["kind"] == "manifest":
            manifests[(dataset, mode, int(parsed["year"]))] = path
        else:
            checkpoint_paths.append(path)

    records: list[ModelCheckpointRecord] = []
    seen: dict[tuple[str, str, int], set[int]] = {}
    for path in checkpoint_paths:
        parsed = parse_checkpoint_filename(path)
        if not parsed or parsed["kind"] != "checkpoint":
            continue
        dataset, mode = _infer_dataset_mode(root_path, path)
        year = int(parsed["year"])
        seed = int(parsed["seed"])
        manifest_path = manifests.get((dataset, mode, year))
        stat = path.stat()
        key = (dataset, mode, year)
        seen.setdefault(key, set()).add(seed)
        records.append(
            ModelCheckpointRecord(
                factor_code=factor_code,
                dataset=dataset,
                mode=mode,
                year=year,
                seed=seed,
                path=str(path),
                manifest_path=str(manifest_path) if manifest_path else "",
                size_bytes=int(stat.st_size),
                mtime_iso=_utc_iso(stat.st_mtime),
                metadata=_manifest_summary(manifest_path) if manifest_path else {},
            )
        )

    missing: list[MissingCheckpointSeed] = []
    if expected_seed_count is not None:
        expected = set(range(int(expected_seed_count)))
        for (dataset, mode, year), seeds in sorted(seen.items()):
            miss = sorted(expected.difference(seeds))
            if miss:
                missing.append(
                    MissingCheckpointSeed(dataset=dataset, mode=mode, year=year, missing_seeds=miss)
                )
    status = "PASS"
    if missing:
        status = "WARN"
    if not records:
        status = "FAIL"
    return CheckpointRegistryReport(
        status=status,
        root=str(root_path),
        expected_seed_count=expected_seed_count,
        records=records,
        missing=missing,
        generated_at=datetime.now(tz=timezone.utc).isoformat(timespec="seconds"),
    )


def write_checkpoint_registry(
    root: str | Path,
    *,
    output: str | Path | None = None,
    expected_seed_count: int | None = 3,
    factor_code: str = "",
) -> CheckpointRegistryReport:
    report = scan_checkpoint_dir(root, expected_seed_count=expected_seed_count, factor_code=factor_code)
    output_path = Path(output) if output else Path(root) / "checkpoint_registry.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report.to_json(), encoding="utf-8")
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan model checkpoints and write checkpoint_registry.json.")
    parser.add_argument("root", help="Checkpoint root directory.")
    parser.add_argument("--output", default="", help="Output JSON path. Default: <root>/checkpoint_registry.json")
    parser.add_argument("--expected-seeds", type=int, default=3, help="Expected seed count per year/mode. Use 0 to skip.")
    parser.add_argument("--factor-code", default="", help="Optional factor_code label stored in each record.")
    parser.add_argument("--fail-on-missing", action="store_true", help="Return non-zero if expected seeds are missing.")
    args = parser.parse_args(argv)

    expected_seed_count = None if args.expected_seeds == 0 else int(args.expected_seeds)
    report = write_checkpoint_registry(
        args.root,
        output=args.output or None,
        expected_seed_count=expected_seed_count,
        factor_code=args.factor_code,
    )
    print(report.to_json())
    if report.status == "FAIL":
        return 2
    if args.fail_on_missing and report.missing:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
