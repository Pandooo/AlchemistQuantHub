#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any

from _committee_report import build_committee_report


def _read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: str | Path, data: Any) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _date_in_range(date: str, start: str | None, end: str | None) -> bool:
    if start and date < start:
        return False
    if end and date > end:
        return False
    return True


def _run_one(
    *,
    round_dir: Path,
    prompt_dir: Path,
    provider: str,
    rounds: int,
    timeout_seconds: int,
    codex_sandbox: str,
    resume_existing: bool,
) -> dict[str, Any]:
    rebalance_date = prompt_dir.name
    execution_dir = prompt_dir / "executed"
    feature_pack_path = round_dir / "feature_packs" / f"{rebalance_date}.json"
    diagnostics_path = round_dir / "post_selection_diagnostics" / f"{rebalance_date}.json"
    runner = Path(__file__).with_name("run_direct_p_committee.py")
    command = [
        sys.executable,
        str(runner),
        "--prompt-dir",
        str(prompt_dir),
        "--execution-dir",
        str(execution_dir),
        "--provider",
        provider,
        "--rounds",
        str(rounds),
        "--timeout-seconds",
        str(timeout_seconds),
        "--codex-sandbox",
        codex_sandbox,
        "--feature-pack",
        str(feature_pack_path),
        "--post-selection-diagnostics-output",
        str(diagnostics_path),
    ]
    if resume_existing:
        command.append("--resume-existing")
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    manifest_path = execution_dir / "execution_manifest.json"
    item: dict[str, Any] = {
        "rebalance_date": rebalance_date,
        "prompt_dir": str(prompt_dir),
        "execution_dir": str(execution_dir),
        "execution_manifest": str(manifest_path),
        "runner_exit_code": result.returncode,
        "runner_stdout": result.stdout,
        "runner_stderr": result.stderr,
    }
    if result.returncode != 0:
        item["status"] = "execution_failed"
        return item
    if not manifest_path.exists():
        item["status"] = "missing_execution_manifest"
        return item
    execution_manifest = _read_json(manifest_path)
    final_response_path = execution_manifest.get("final_response_path")
    manager_raw = Path(final_response_path) if final_response_path else execution_dir / "99_manager_final.json"
    report_path = round_dir / "committee_reports" / f"{rebalance_date}.json"
    if not manager_raw.exists():
        item["status"] = "missing_manager_json"
        return item
    report = build_committee_report(
        feature_pack=_read_json(feature_pack_path),
        raw_response=_read_json(manager_raw),
        provider=provider,
        model="direct-p-strict",
        rounds_requested=rounds,
        prompt_hash=execution_manifest.get("prompt_bundle_hash"),
    )
    _write_json(report_path, report)
    item.update({
        "status": "ok",
        "committee_report": str(report_path),
        "prompt_bundle_hash": execution_manifest.get("prompt_bundle_hash"),
        "response_count": execution_manifest.get("response_count"),
    })
    return item


def main() -> int:
    parser = argparse.ArgumentParser(description="Run strict monthly direct Codex/Claude committee meetings")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--provider", choices=["codex", "claude"], default="codex")
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--end-date", default=None)
    parser.add_argument("--timeout-seconds", type=int, default=900)
    parser.add_argument("--codex-sandbox", default="read-only", choices=["read-only", "workspace-write", "danger-full-access"])
    parser.add_argument("--resume-existing", action="store_true")
    parser.add_argument("--stop-on-failure", action="store_true")
    parser.add_argument("--max-parallel-months", type=int, default=1)
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    results_dir = round_dir / "results"
    prompt_root = round_dir / "prompts"
    artifacts: list[dict[str, Any]] = []
    exit_code = 0
    prompt_dirs = [
        path
        for path in sorted(prompt_root.iterdir())
        if path.is_dir() and _date_in_range(path.name, args.start_date, args.end_date)
    ]

    def write_summary() -> None:
        summary_path = results_dir / "strict_committee_run_summary.json"
        _write_json(summary_path, {
            "schema_version": "ai_committee_strict_run_summary.v1",
            "round_dir": str(round_dir),
            "provider": args.provider,
            "rounds": args.rounds,
            "max_parallel_months": args.max_parallel_months,
            "n_attempted": len(artifacts),
            "artifacts": artifacts,
        })

    if args.max_parallel_months <= 1:
        for prompt_dir in prompt_dirs:
            item = _run_one(
                round_dir=round_dir,
                prompt_dir=prompt_dir,
                provider=args.provider,
                rounds=args.rounds,
                timeout_seconds=args.timeout_seconds,
                codex_sandbox=args.codex_sandbox,
                resume_existing=args.resume_existing,
            )
            artifacts.append(item)
            write_summary()
            if item.get("status") != "ok":
                exit_code = 1
                if args.stop_on_failure:
                    break
    else:
        max_workers = max(1, args.max_parallel_months)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            pending = iter(prompt_dirs)
            futures: dict[Any, Path] = {}

            def submit_next() -> bool:
                try:
                    prompt_dir = next(pending)
                except StopIteration:
                    return False
                futures[executor.submit(
                    _run_one,
                    round_dir=round_dir,
                    prompt_dir=prompt_dir,
                    provider=args.provider,
                    rounds=args.rounds,
                    timeout_seconds=args.timeout_seconds,
                    codex_sandbox=args.codex_sandbox,
                    resume_existing=args.resume_existing,
                )] = prompt_dir
                return True

            for _ in range(max_workers):
                if not submit_next():
                    break

            while futures:
                done, _ = wait(futures, return_when=FIRST_COMPLETED)
                future = next(iter(done))
                futures.pop(future)
                item = future.result()
                artifacts.append(item)
                artifacts.sort(key=lambda x: str(x.get("rebalance_date")))
                write_summary()
                if item.get("status") != "ok":
                    exit_code = 1
                    if args.stop_on_failure:
                        break
                submit_next()
    print(results_dir / "strict_committee_run_summary.json")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
