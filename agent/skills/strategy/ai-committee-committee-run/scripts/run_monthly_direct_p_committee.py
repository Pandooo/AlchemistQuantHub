#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from _committee_report import build_committee_report


def _read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: str | Path, data: Any) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _skill_strategy_dir() -> Path:
    return Path(__file__).resolve().parents[2]


def _first_completed_rebalance_date(round_dir: Path) -> str | None:
    dates = {
        path.stem
        for path in (round_dir / "committee_reports").glob("*.json")
        if path.is_file() and not path.name.endswith(".raw.json")
    }
    dates.update(
        path.stem
        for path in (round_dir / "feature_packs").glob("*.json")
        if path.is_file()
    )
    return min(dates) if dates else None


def _feature_pack_rebalance_dates(round_dir: Path) -> list[str]:
    return sorted(
        path.stem
        for path in (round_dir / "feature_packs").glob("*.json")
        if path.is_file()
    )


def _infer_partial_nav_replay_end_date(round_dir: Path, latest_report_date: str) -> str:
    """Replay latest weights through the next scheduled rebalance boundary."""
    next_dates = [
        rebalance_date
        for rebalance_date in _feature_pack_rebalance_dates(round_dir)
        if rebalance_date > latest_report_date
    ]
    if not next_dates:
        return latest_report_date
    return (date.fromisoformat(next_dates[0]) - timedelta(days=1)).isoformat()


def _run_refresh_step(command: list[str]) -> dict[str, Any]:
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    return {
        "command": command,
        "exit_code": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }


def _refresh_partial_nav(
    *,
    round_dir: Path,
    end_date: str,
    nav_start_date: str | None,
    portfolio_mode: str,
    output_stem: str,
) -> dict[str, Any]:
    """Refresh deterministic downstream artifacts after one committee report.

    The committee report remains the LLM boundary. Everything in this helper is
    deterministic: target weight construction, append-only ledger, process
    manifest, and close-to-close NAV replay.
    """
    start_date = nav_start_date or _first_completed_rebalance_date(round_dir)
    if not start_date:
        return {"status": "skipped", "reason": "no completed committee reports"}
    replay_end_date = _infer_partial_nav_replay_end_date(round_dir, end_date)

    strategy_dir = _skill_strategy_dir()
    committee_scripts = Path(__file__).resolve().parent
    ledger_script = strategy_dir / "ai-committee-decision-ledger" / "scripts" / "append_monthly_ledgers.py"
    replay_script = strategy_dir / "ai-committee-construct" / "scripts" / "replay_ledger_nav.py"
    results_dir = round_dir / "results"
    commands = [
        [
            sys.executable,
            str(committee_scripts / "build_monthly_target_weights.py"),
            "--round-dir",
            str(round_dir),
            "--end-date",
            end_date,
            "--portfolio-mode",
            portfolio_mode,
            "--stop-on-failure",
        ],
        [
            sys.executable,
            str(ledger_script),
            "--round-dir",
            str(round_dir),
            "--end-date",
            end_date,
            "--require-target-weights",
            "--stop-on-failure",
        ],
        [
            sys.executable,
            str(committee_scripts / "record_monthly_decision_process.py"),
            "--round-dir",
            str(round_dir),
            "--end-date",
            end_date,
            "--stop-on-failure",
        ],
        [
            sys.executable,
            str(replay_script),
            "--ledger-dir",
            str(round_dir / "decision_ledger"),
            "--start-date",
            start_date,
            "--end-date",
            replay_end_date,
            "--output-csv",
            str(results_dir / f"{output_stem}.csv"),
            "--output-json",
            str(results_dir / f"{output_stem}_metrics.json"),
        ],
    ]

    steps: list[dict[str, Any]] = []
    for command in commands:
        step = _run_refresh_step(command)
        steps.append(step)
        if step["exit_code"] != 0:
            return {
                "status": "failed",
                "start_date": start_date,
                "end_date": end_date,
                "steps": steps,
            }
    return {
        "status": "ok",
        "start_date": start_date,
        "end_date": replay_end_date,
        "ledger_end_date": end_date,
        "replay_end_date": replay_end_date,
        "nav_csv": str(results_dir / f"{output_stem}.csv"),
        "metrics_json": str(results_dir / f"{output_stem}_metrics.json"),
        "steps": steps,
    }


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
    parser.add_argument("--refresh-partial-nav", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--partial-nav-output-stem", default="nav_partial")
    parser.add_argument("--partial-nav-start-date", default=None)
    parser.add_argument("--partial-nav-portfolio-mode", default="active_long_only", choices=["active_long_only", "index_enhancement"])
    parser.add_argument("--strict-partial-nav-refresh", action="store_true")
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
            if item.get("status") == "ok" and args.refresh_partial_nav:
                item["partial_nav_refresh"] = _refresh_partial_nav(
                    round_dir=round_dir,
                    end_date=str(item["rebalance_date"]),
                    nav_start_date=args.partial_nav_start_date,
                    portfolio_mode=args.partial_nav_portfolio_mode,
                    output_stem=args.partial_nav_output_stem,
                )
            artifacts.append(item)
            write_summary()
            if item.get("partial_nav_refresh", {}).get("status") not in (None, "ok") and args.strict_partial_nav_refresh:
                exit_code = 1
                if args.stop_on_failure:
                    break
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
                if item.get("status") == "ok" and args.refresh_partial_nav:
                    item["partial_nav_refresh"] = _refresh_partial_nav(
                        round_dir=round_dir,
                        end_date=str(item["rebalance_date"]),
                        nav_start_date=args.partial_nav_start_date,
                        portfolio_mode=args.partial_nav_portfolio_mode,
                        output_stem=args.partial_nav_output_stem,
                    )
                artifacts.append(item)
                artifacts.sort(key=lambda x: str(x.get("rebalance_date")))
                write_summary()
                if item.get("partial_nav_refresh", {}).get("status") not in (None, "ok") and args.strict_partial_nav_refresh:
                    exit_code = 1
                    if args.stop_on_failure:
                        break
                if item.get("status") != "ok":
                    exit_code = 1
                    if args.stop_on_failure:
                        break
                submit_next()
    print(results_dir / "strict_committee_run_summary.json")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
