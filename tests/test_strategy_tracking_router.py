from __future__ import annotations

import json
import os
from pathlib import Path

from web.backend.routers import strategy as strategy_router


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_tracking_round_prefers_latest_symlink_even_before_nav(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    r3 = strategy_dir / "rounds" / "r3"
    r4 = strategy_dir / "rounds" / "r4"
    (r3 / "results").mkdir(parents=True)
    (r3 / "decision_ledger").mkdir()
    (r3 / "committee_reports").mkdir()
    (r3 / "results" / "nav_2024_2025.csv").write_text("date,strategy_nav,benchmark_nav,excess_nav\n", encoding="utf-8")
    _write_json(
        r4 / "feature_packs" / "2024-01-31.json",
        {"asof_date": "2024-01-30", "rebalance_date": "2024-01-31", "feature_pack_hash": "abc"},
    )
    (strategy_dir / "rounds" / "latest").symlink_to("r4")

    assert strategy_router._find_tracking_round(strategy_dir) == r4

    records = strategy_router._load_tracking_records(r4)
    assert records[0]["rebalance_date"] == "2024-01-31"
    assert records[0]["_record_kind"] == "feature_pack"


def test_tracking_records_merge_ledgers_reports_and_feature_packs(tmp_path: Path) -> None:
    round_dir = tmp_path / "rounds" / "r4"
    _write_json(
        round_dir / "decision_ledger" / "2024-01-31__abc.json",
        {"rebalance_date": "2024-01-31", "factor_weights": {"A": 1.0}},
    )
    _write_json(
        round_dir / "committee_reports" / "2024-02-29.json",
        {"rebalance_date": "2024-02-29", "factor_weights": {"B": 1.0}},
    )
    _write_json(
        round_dir / "feature_packs" / "2024-03-29.json",
        {"asof_date": "2024-03-28", "rebalance_date": "2024-03-29", "feature_pack_hash": "def"},
    )

    records = strategy_router._load_tracking_records(round_dir)

    assert [r["rebalance_date"] for r in records] == ["2024-01-31", "2024-02-29", "2024-03-29"]
    assert [r["_record_kind"] for r in records] == ["decision_ledger", "committee_report", "feature_pack"]


def test_tracking_uses_latest_ledger_revision_by_mtime(tmp_path: Path) -> None:
    round_dir = tmp_path / "rounds" / "r4"
    old_path = round_dir / "decision_ledger" / "2024-01-31__zzzz.json"
    new_path = round_dir / "decision_ledger" / "2024-01-31__aaaa.json"
    _write_json(old_path, {"rebalance_date": "2024-01-31", "decision_id": "old"})
    _write_json(new_path, {"rebalance_date": "2024-01-31", "decision_id": "new"})
    os.utime(old_path, ns=(1, 1))
    os.utime(new_path, ns=(2, 2))

    records = strategy_router._load_tracking_records(round_dir)
    paths = strategy_router._event_artifact_paths(round_dir, "2024-01-31")

    assert len(records) == 1
    assert records[0]["decision_id"] == "new"
    assert paths["ledger"] == new_path


def test_tracking_nav_prefers_full_nav_over_partial(tmp_path: Path) -> None:
    round_dir = tmp_path / "rounds" / "r4"
    results_dir = round_dir / "results"
    results_dir.mkdir(parents=True)
    (results_dir / "nav_partial.csv").write_text(
        "date,strategy_nav,benchmark_nav,excess_nav\n2024-01-31,1,1,1\n",
        encoding="utf-8",
    )
    (results_dir / "nav_2024_2025.csv").write_text(
        "date,strategy_nav,benchmark_nav,excess_nav\n2024-01-31,2,1,2\n",
        encoding="utf-8",
    )
    _write_json(results_dir / "nav_2024_2025_metrics.json", {"end_date": "2025-12-31"})

    nav, metrics, nav_path, _metrics_path = strategy_router._load_tracking_nav(round_dir)

    assert nav_path.name == "nav_2024_2025.csv"
    assert strategy_router._tracking_nav_scope(nav_path) == "full"
    assert float(nav["strategy_nav"].iloc[0]) == 2.0
    assert metrics["end_date"] == "2025-12-31"


def test_tracking_nav_uses_partial_when_full_is_absent(tmp_path: Path) -> None:
    round_dir = tmp_path / "rounds" / "r4"
    results_dir = round_dir / "results"
    results_dir.mkdir(parents=True)
    (results_dir / "nav_partial.csv").write_text(
        "date,strategy_nav,benchmark_nav,excess_nav\n2024-01-31,1.1,1,1.1\n",
        encoding="utf-8",
    )
    _write_json(results_dir / "nav_partial_metrics.json", {"end_date": "2024-01-31"})

    nav, metrics, nav_path, _metrics_path = strategy_router._load_tracking_nav(round_dir)

    assert nav_path.name == "nav_partial.csv"
    assert strategy_router._tracking_nav_scope(nav_path) == "partial"
    assert float(nav["strategy_nav"].iloc[0]) == 1.1
    assert metrics["end_date"] == "2024-01-31"


def test_tracking_effective_end_stops_before_next_rebalance() -> None:
    event_dates = ["2025-06-30", "2025-07-31", "2025-08-29"]
    nav_dates = ["2025-06-30", "2025-07-01", "2025-07-30", "2025-07-31"]

    assert strategy_router._tracking_effective_end(event_dates, 0, nav_dates) == "2025-07-30"
    assert strategy_router._tracking_effective_end(event_dates, 1, nav_dates) == "2025-07-31"
    assert strategy_router._tracking_effective_end(event_dates, 2, nav_dates) == "2025-08-29"


def test_model_chat_classifies_diagnostics_manager_stage(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(strategy_router, "PROJECT_ROOT", tmp_path)
    prompt = tmp_path / "rounds" / "r4" / "prompts" / "2024-01-31" / "executed" / "98_manager_after_diagnostics.md"
    response = prompt.with_suffix(".json")
    prompt.parent.mkdir(parents=True)
    prompt.write_text("prompt", encoding="utf-8")
    _write_json(
        response,
        {
            "manager_decision": {"rationale": "ok", "selected_factors": ["A"]},
            "factor_weights": {"A": 1.0},
        },
    )

    chat = strategy_router._build_model_chat({
        "prompts": [
            {
                "stage": "unknown",
                "round": None,
                "role": "98_manager_after_diagnostics",
                "prompt_path": str(prompt.relative_to(tmp_path)),
                "response_path": str(response.relative_to(tmp_path)),
                "response_parse_status": "json",
            }
        ]
    })

    assert chat[0]["key"] == "manager_diagnostics"
    assert chat[0]["label"] == "基金经理决策(诊断后)"
    assert chat[0]["outputs"][0]["agent"] == "manager"
    assert chat[0]["outputs"][0]["response"]["factor_weights"] == {"A": 1.0}
