#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from _prompt_renderer import write_prompt_bundle


def _load_json(path: str | None):
    if not path:
        return None
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Render codex/claude -p prompts for an AI committee meeting")
    parser.add_argument("--feature-pack", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--meeting-question", required=True)
    parser.add_argument("--resource-manifest-json", default=None)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--provider", choices=["codex", "claude"], default="codex")
    args = parser.parse_args()

    feature_pack_path = Path(args.feature_pack)
    feature_pack = json.loads(feature_pack_path.read_text(encoding="utf-8"))
    meta = write_prompt_bundle(
        feature_pack=feature_pack,
        feature_pack_path=feature_pack_path,
        output_dir=args.output_dir,
        meeting_question=args.meeting_question,
        resource_manifest=_load_json(args.resource_manifest_json),
        resource_manifest_path=args.resource_manifest_json,
        rounds=args.rounds,
        provider=args.provider,
    )
    print(json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
