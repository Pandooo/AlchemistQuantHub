#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from run_monthly_direct_p_committee import _infer_partial_nav_replay_end_date, _refresh_partial_nav


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _completed_report_dates(round_dir: Path) -> list[str]:
    dates: list[str] = []
    for path in sorted((round_dir / "committee_reports").glob("*.json")):
        if path.name.endswith(".raw.json"):
            continue
        try:
            report = _read_json(path)
        except Exception:  # noqa: BLE001
            continue
        dates.append(str(report.get("rebalance_date") or path.stem))
    return sorted(set(dates))


def _current_partial_nav_state(round_dir: Path, output_stem: str) -> dict[str, str | None]:
    metrics_path = round_dir / "results" / f"{output_stem}_metrics.json"
    if not metrics_path.exists():
        return {"nav_end_date": None, "last_rebalance_date": None}
    try:
        metrics = _read_json(metrics_path)
    except Exception:  # noqa: BLE001
        return {"nav_end_date": None, "last_rebalance_date": None}
    nav_end_date = metrics.get("end_date")
    last_rebalance_date = metrics.get("last_rebalance_date")
    return {
        "nav_end_date": str(nav_end_date) if nav_end_date else None,
        "last_rebalance_date": str(last_rebalance_date) if last_rebalance_date else None,
    }


def refresh_once(
    *,
    round_dir: Path,
    nav_start_date: str | None,
    portfolio_mode: str,
    output_stem: str,
    force: bool,
) -> dict[str, Any]:
    report_dates = _completed_report_dates(round_dir)
    if not report_dates:
        return {"status": "skipped", "reason": "no completed committee reports"}
    latest_report_date = report_dates[-1]
    target_nav_end_date = _infer_partial_nav_replay_end_date(round_dir, latest_report_date)
    current_state = _current_partial_nav_state(round_dir, output_stem)
    if (
        not force
        and current_state["last_rebalance_date"] == latest_report_date
        and current_state["nav_end_date"] == target_nav_end_date
    ):
        return {
            "status": "up_to_date",
            "latest_report_date": latest_report_date,
            "current_end_date": current_state["nav_end_date"],
            "current_rebalance_end_date": current_state["last_rebalance_date"],
            "target_nav_end_date": target_nav_end_date,
            "report_count": len(report_dates),
        }
    result = _refresh_partial_nav(
        round_dir=round_dir,
        end_date=latest_report_date,
        nav_start_date=nav_start_date,
        portfolio_mode=portfolio_mode,
        output_stem=output_stem,
    )
    result.update(
        {
            "latest_report_date": latest_report_date,
            "previous_end_date": current_state["nav_end_date"],
            "previous_rebalance_end_date": current_state["last_rebalance_date"],
            "target_nav_end_date": target_nav_end_date,
            "report_count": len(report_dates),
        }
    )
    _write_json(round_dir / "results" / f"{output_stem}_refresh_summary.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh AI committee partial NAV from completed reports")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--partial-nav-start-date", default=None)
    parser.add_argument("--portfolio-mode", default="active_long_only", choices=["active_long_only", "index_enhancement"])
    parser.add_argument("--output-stem", default="nav_partial")
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--interval-seconds", type=int, default=30)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    while True:
        try:
            result = refresh_once(
                round_dir=round_dir,
                nav_start_date=args.partial_nav_start_date,
                portfolio_mode=args.portfolio_mode,
                output_stem=args.output_stem,
                force=args.force,
            )
            result["checked_at"] = datetime.now(timezone.utc).isoformat()
            print(json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)
        except Exception as exc:  # noqa: BLE001
            print(
                json.dumps(
                    {
                        "status": "failed",
                        "error": f"{type(exc).__name__}: {exc}",
                        "checked_at": datetime.now(timezone.utc).isoformat(),
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                flush=True,
            )
        if not args.watch:
            break
        time.sleep(max(5, args.interval_seconds))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
