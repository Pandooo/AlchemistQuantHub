#!/usr/bin/env python3
"""Create a fresh factor research round for backtest reruns.

Use this when construct output is still valid but the research flow needs a
new backtest round, for example to compare SPEC.7 parameter variants without
overwriting the prior ``rounds/rN`` artifacts.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.utils.round_manager import (  # noqa: E402
    get_current_round_dir,
    next_round_dir,
    save_round_metadata,
)


def _resolve_research_dir(research_dir: str, spec_md: str) -> Path:
    if research_dir:
        return Path(research_dir)
    if spec_md:
        spec_path = Path(spec_md)
        if spec_path.name != "SPEC.md":
            raise ValueError("--spec-md must point to SPEC.md when --research-dir is omitted")
        return spec_path.parent
    raise ValueError("must provide --research-dir or --spec-md")


def _resolve_source_round(research_dir: Path, value: str) -> Path | None:
    if value:
        if value == "latest":
            return get_current_round_dir(research_dir)
        path = Path(value)
        if not path.is_absolute():
            path = research_dir / "rounds" / value if value.startswith("r") else Path(value)
        return path if path.exists() else None
    return get_current_round_dir(research_dir)


def _read_source_summary(source_round: Path | None) -> dict[str, Any]:
    if source_round is None:
        return {}
    meta_path = source_round / "_metadata.json"
    if not meta_path.exists():
        return {"source_round": str(source_round)}
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"source_round": str(source_round), "source_metadata_error": str(exc)}
    return {
        "source_round": str(source_round),
        "source_phases": meta.get("phases", {}),
        "source_factor_codes": meta.get("factor_codes", []),
        "source_spec_version": meta.get("spec_version"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a new factor backtest round")
    parser.add_argument("--research-dir", default="", help="factor/research/{user}/{name}")
    parser.add_argument("--spec-md", default="", help="factor/research/{user}/{name}/SPEC.md")
    parser.add_argument("--from-round", default="", help="source round path, rN, or latest")
    parser.add_argument(
        "--purpose",
        default="backtest_variant",
        choices=["backtest_variant", "recompute", "construct_followup", "manual"],
        help="why this round is being created",
    )
    parser.add_argument("--note", default="")
    parser.add_argument("--print-path", action="store_true")
    args = parser.parse_args()

    research_dir = _resolve_research_dir(args.research_dir, args.spec_md)
    source_round = _resolve_source_round(research_dir, args.from_round)
    round_dir = next_round_dir(research_dir)
    (round_dir / "factors").mkdir(parents=True, exist_ok=True)

    save_round_metadata(
        round_dir,
        phases={"factor_scores": "pending", "backtest_factors": "pending"},
        round_role=args.purpose,
        initialized_by="agent/skills/factor/backtest/scripts/init_round.py",
        note=args.note,
        **_read_source_summary(source_round),
    )

    if args.print_path:
        print(round_dir)
    else:
        print(f"[init_round] created {round_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
