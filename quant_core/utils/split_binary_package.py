"""Split a binary archive into numbered part files with a JSON manifest.

Usage:
    python -m quant_core.utils.split_binary_package export.tar.gz --chunk-size 48M
    python quant_core/utils/split_binary_package.py export.zip -o parts --prefix export

The script is intentionally standalone: it does not import AQH data/factor
modules and can be copied to an offline machine if needed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime
from pathlib import Path


DEFAULT_CHUNK_SIZE = "48M"
BUFFER_SIZE = 1024 * 1024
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


def parse_size(value: str) -> int:
    text = value.strip().upper()
    if not text:
        raise argparse.ArgumentTypeError("size must not be empty")

    number = []
    unit = []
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


def default_prefix(path: Path) -> str:
    name = path.name
    for suffix in (".tar.gz", ".tar.zst", ".tar.bz2", ".tar.xz"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return path.stem


def split_file(
    source: Path,
    output_dir: Path,
    *,
    chunk_size: int,
    prefix: str | None = None,
    suffix: str = ".bin",
    overwrite: bool = False,
) -> Path:
    source = source.expanduser().resolve()
    output_dir = output_dir.expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"source archive does not exist: {source}")

    prefix = prefix or default_prefix(source)
    if not suffix.startswith("."):
        suffix = f".{suffix}"

    source_size = source.stat().st_size
    part_count = max(1, math.ceil(source_size / chunk_size))
    part_width = max(3, len(str(part_count)))
    manifest_path = output_dir / f"{prefix}.manifest.json"
    output_dir.mkdir(parents=True, exist_ok=True)

    expected_outputs = [
        output_dir / f"{prefix}.part{i:0{part_width}d}{suffix}"
        for i in range(1, part_count + 1)
    ] + [manifest_path]
    existing = [path for path in expected_outputs if path.exists()]
    if existing and not overwrite:
        names = ", ".join(path.name for path in existing[:5])
        more = "" if len(existing) <= 5 else f", ... ({len(existing)} files)"
        raise FileExistsError(f"output exists, pass --overwrite to replace: {names}{more}")

    source_hash = hashlib.sha256()
    parts: list[dict[str, object]] = []

    with source.open("rb") as src:
        for part_index in range(1, part_count + 1):
            part_path = output_dir / f"{prefix}.part{part_index:0{part_width}d}{suffix}"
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

    manifest = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "source": {
            "name": source.name,
            "path": str(source),
            "size": source_size,
            "sha256": source_hash.hexdigest(),
        },
        "chunk_size": chunk_size,
        "part_count": part_count,
        "parts": parts,
        "reassemble": f"cat {prefix}.part*{suffix} > {source.name}",
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Split a binary archive into numbered .bin parts.",
    )
    parser.add_argument("source", type=Path, help="Archive file to split")
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=None,
        help="Output directory, defaults to source parent",
    )
    parser.add_argument(
        "--chunk-size",
        type=parse_size,
        default=parse_size(DEFAULT_CHUNK_SIZE),
        help=f"Part size, supports K/M/G suffixes (default: {DEFAULT_CHUNK_SIZE})",
    )
    parser.add_argument("--prefix", help="Output file prefix, defaults to archive basename")
    parser.add_argument("--suffix", default=".bin", help="Part file suffix (default: .bin)")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing outputs")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    source = args.source
    output_dir = args.output_dir or source.expanduser().resolve().parent
    manifest_path = split_file(
        source,
        output_dir,
        chunk_size=args.chunk_size,
        prefix=args.prefix,
        suffix=args.suffix,
        overwrite=args.overwrite,
    )
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    print(
        f"split {data['source']['name']} -> {data['part_count']} parts, "
        f"manifest: {manifest_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
