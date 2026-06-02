#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from _prompt_renderer import write_prompt_bundle


def _read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: str | Path, data: Any) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _meeting_question(feature_pack: dict[str, Any], template: str) -> str:
    return template.format(
        asof_date=feature_pack["asof_date"],
        rebalance_date=feature_pack["rebalance_date"],
        factor_count=len(feature_pack.get("factor_summaries") or {}),
        universe_n=feature_pack.get("universe", {}).get("n_symbols"),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Render monthly AI committee prompt bundles")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--provider", choices=["codex", "claude"], default="codex")
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument(
        "--meeting-question-template",
        default=(
            "请基于{asof_date}之前可见的中证800({universe_n}只)、全标准因子池({factor_count}个)、"
            "CNE5风格暴露、估值/FED/换手/行业状态，为{rebalance_date}月末调仓给出纯股票量化多头因子配置建议，"
            "中证800仅作为样本池和评价基准, 目标相对中证800年化收益10%、最大回撤10%。"
        ),
    )
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    feature_dir = round_dir / "feature_packs"
    manifest_dir = round_dir / "resource_manifests"
    prompt_root = round_dir / "prompts"
    results_dir = round_dir / "results"
    artifacts: list[dict[str, Any]] = []
    for feature_path in sorted(feature_dir.glob("*.json")):
        rebalance_date = feature_path.stem
        manifest_path = manifest_dir / f"{rebalance_date}.json"
        if not manifest_path.exists():
            artifacts.append({
                "rebalance_date": rebalance_date,
                "status": "missing_resource_manifest",
                "feature_pack": str(feature_path),
            })
            continue
        out_dir = prompt_root / rebalance_date
        if (out_dir / "RUNBOOK.md").exists() and not args.force:
            meta = {
                "output_dir": str(out_dir),
                "prompt_count": str(len(list(out_dir.glob("*.md"))) - 1),
            }
            status = "skipped_existing"
        else:
            pack = _read_json(feature_path)
            meta = write_prompt_bundle(
                feature_pack=pack,
                feature_pack_path=feature_path,
                output_dir=out_dir,
                meeting_question=_meeting_question(pack, args.meeting_question_template),
                resource_manifest=_read_json(manifest_path),
                resource_manifest_path=manifest_path,
                rounds=args.rounds,
                provider=args.provider,
            )
            status = "rendered"
        artifacts.append({
            "rebalance_date": rebalance_date,
            "status": status,
            "feature_pack": str(feature_path),
            "resource_manifest": str(manifest_path),
            **meta,
        })

    summary = {
        "schema_version": "ai_committee_monthly_prompt_summary.v1",
        "round_dir": str(round_dir),
        "provider": args.provider,
        "rounds": args.rounds,
        "n_prompt_bundles": len(artifacts),
        "artifacts": artifacts,
    }
    summary_path = results_dir / "prompt_batch_summary.json"
    _write_json(summary_path, summary)
    print(summary_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
