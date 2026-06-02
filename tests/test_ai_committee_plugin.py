from __future__ import annotations

import json
import os
import subprocess
import sys
import importlib.util
from pathlib import Path

import pandas as pd
import pytest


ROOT = Path(__file__).resolve().parents[1]


def _load_script_module(name: str, rel_path: str):
    path = ROOT / rel_path
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


feature_pack_impl = _load_script_module(
    "ai_committee_feature_pack_impl",
    "agent/skills/strategy/ai-committee-feature-pack/scripts/_feature_pack_impl.py",
)
feature_pack_schema = _load_script_module(
    "ai_committee_feature_pack_schema",
    "agent/skills/strategy/ai-committee-feature-pack/scripts/_feature_pack_schema.py",
)
committee_report = _load_script_module(
    "ai_committee_committee_report",
    "agent/skills/strategy/ai-committee-committee-run/scripts/_committee_report.py",
)
prompt_renderer = _load_script_module(
    "ai_committee_prompt_renderer",
    "agent/skills/strategy/ai-committee-committee-run/scripts/_prompt_renderer.py",
)
process_log = _load_script_module(
    "ai_committee_process_log",
    "agent/skills/strategy/ai-committee-committee-run/scripts/_process_log.py",
)
portfolio_builder = _load_script_module(
    "ai_committee_portfolio_builder",
    "agent/skills/strategy/ai-committee-committee-run/scripts/_portfolio_builder.py",
)
monthly_target_weights = _load_script_module(
    "ai_committee_monthly_target_weights",
    "agent/skills/strategy/ai-committee-committee-run/scripts/build_monthly_target_weights.py",
)
run_monthly_committee = _load_script_module(
    "ai_committee_run_monthly",
    "agent/skills/strategy/ai-committee-committee-run/scripts/run_monthly_direct_p_committee.py",
)
partial_nav_refresh = _load_script_module(
    "ai_committee_refresh_partial_nav",
    "agent/skills/strategy/ai-committee-committee-run/scripts/refresh_partial_nav.py",
)
post_selection = _load_script_module(
    "ai_committee_post_selection_diagnostics",
    "agent/skills/strategy/ai-committee-committee-run/scripts/build_post_selection_diagnostics.py",
)
nav_replay = _load_script_module(
    "ai_committee_nav_replay",
    "agent/skills/strategy/ai-committee-construct/scripts/replay_ledger_nav.py",
)
ledger_schema = _load_script_module(
    "ai_committee_ledger_schema",
    "agent/skills/strategy/ai-committee-decision-ledger/scripts/_ledger_schema.py",
)
align_impl = _load_script_module(
    "ai_committee_align_impl",
    "agent/skills/strategy/ai-committee-align/scripts/_align_impl.py",
)

append_ledger_record = ledger_schema.append_ledger_record
audit_strategy_source = align_impl.audit_strategy_source
audit_rebalance_decision_gate = align_impl.audit_rebalance_decision_gate
build_committee_report = committee_report.build_committee_report
build_ledger_record = ledger_schema.build_ledger_record
build_decision_process_record = process_log.build_decision_process_record
build_feature_pack = feature_pack_impl.build_feature_pack
build_post_selection_diagnostics = post_selection.build_post_selection_diagnostics
composite_alpha = portfolio_builder.composite_alpha
enforce_max_holdings = portfolio_builder.enforce_max_holdings
hash_json = ledger_schema.hash_json
optimize_index_enhancement_weights = portfolio_builder.optimize_index_enhancement_weights
optimize_active_long_only_weights = portfolio_builder.optimize_active_long_only_weights
target_weights_match_requested_policy = monthly_target_weights._existing_targets_match_requested_policy
infer_partial_nav_replay_end_date = run_monthly_committee._infer_partial_nav_replay_end_date
render_prompt_bundle = prompt_renderer.render_prompt_bundle
replay_nav_from_prices = nav_replay.replay_nav_from_prices
add_benchmark_nav = nav_replay.add_benchmark_nav
metrics_with_benchmark = nav_replay.metrics_with_benchmark
summarize_factor_score = feature_pack_impl.summarize_factor_score
validate_feature_pack = feature_pack_schema.validate_feature_pack
validate_ledger_record = ledger_schema.validate_ledger_record


def _score_panel() -> pd.DataFrame:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    return pd.DataFrame(
        {
            "000001.XSHE": [1.0, 2.0, 999.0],
            "000002.XSHE": [3.0, 4.0, 999.0],
        },
        index=dates,
    )


def test_feature_pack_uses_only_rows_up_to_asof_date() -> None:
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"TOY_FACTOR": _score_panel()},
    )

    issues = validate_feature_pack(pack)
    assert issues == []
    summary = pack["factor_summaries"]["TOY_FACTOR"]
    assert summary["last_observed_date"] == "2024-01-03"
    assert summary["latest_mean"] == 3.0
    assert "feature_pack_hash" in pack


def test_feature_pack_rejects_future_input_metadata() -> None:
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"TOY_FACTOR": _score_panel()},
    )
    pack["inputs"][0]["max_observed_date"] = "2024-01-04"
    issues = validate_feature_pack(pack)
    assert any("future data" in issue for issue in issues)


def test_feature_pack_filters_factor_scores_to_universe() -> None:
    panel = _score_panel()
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"TOY_FACTOR": panel},
        universe_symbols=["000001.XSHE"],
    )

    summary = pack["factor_summaries"]["TOY_FACTOR"]
    assert pack["universe"]["n_symbols"] == 1
    assert summary["n_symbols"] == 1
    assert summary["latest_non_null"] == 1
    assert summary["latest_mean"] == 2.0


def test_factor_summary_accepts_mixed_datetime_index_formats() -> None:
    panel = pd.DataFrame(
        {"000001.XSHE": [1.0, 2.0, 3.0]},
        index=["2024-01-01 00:00:00", "2024-01-02", "2024-01-03 00:00:00"],
    )
    summary = summarize_factor_score("MIXED_DATE", panel, asof_date="2024-01-02")

    assert summary["last_observed_date"] == "2024-01-02"
    assert summary["latest_mean"] == 2.0


def test_feature_pack_research_contract_removes_agent_noise() -> None:
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"TOY_FACTOR": _score_panel()},
        universe_symbols=["000001.XSHE", "000002.XSHE"],
        style_state={
            "growth": {"status": "ok"},
            "value_btop": {"status": "ok"},
            "earnings_yield": {"status": "ok"},
            "size": {"status": "ok"},
            "beta": {"status": "ok"},
        },
        research_input_contract={
            "include": {
                "symbols_sample": False,
                "benchmark_weights": False,
                "factor_correlation_snapshot": False,
            },
            "style_views": ["growth", "value", "large_cap", "small_cap"],
        },
    )

    assert "symbols_sample" not in pack["universe"]
    assert "benchmark_weights" not in pack
    assert "factor_correlation_snapshot" not in pack
    assert sorted(pack["style_state"]["styles"]) == ["growth", "large_cap", "small_cap", "value"]


def test_post_selection_diagnostics_focuses_on_candidate_factors(tmp_path: Path) -> None:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    a = pd.DataFrame(
        {
            "000001.XSHE": [1.0, 1.0],
            "000002.XSHE": [2.0, 2.0],
            "000003.XSHE": [3.0, 3.0],
        },
        index=dates,
    )
    b = a * 2
    a_path = tmp_path / "A.parquet"
    b_path = tmp_path / "B.parquet"
    a.to_parquet(a_path)
    b.to_parquet(b_path)
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"A": a, "B": b},
    )
    pack["factor_summaries"]["A"]["score_path"] = str(a_path)
    pack["factor_summaries"]["B"]["score_path"] = str(b_path)
    diagnostics = build_post_selection_diagnostics(
        feature_pack=pack,
        candidate_factors=["A", "B"],
        high_corr_threshold=0.9,
    )

    assert diagnostics["candidate_factors"] == ["A", "B"]
    assert diagnostics["missing_factors"] == []
    assert diagnostics["factor_correlation"]["high_corr_pairs"][0]["abs_corr"] == pytest.approx(1.0)


def test_committee_fallback_and_ledger_are_stable(tmp_path: Path) -> None:
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"A": _score_panel(), "B": _score_panel() * 2},
    )
    report = build_committee_report(feature_pack=pack, provider="offline", model="fallback")
    record = {
        "decision_id": "2024-01-04__toy",
        "asof_date": report["asof_date"],
        "rebalance_date": report["rebalance_date"],
        "strategy_boundary_hash": hash_json(pack["strategy_boundary"]),
        "feature_pack_hash": pack["feature_pack_hash"],
        "agent_roster": report["agent_roster"],
        "rounds": report["rounds"],
        "manager_decision": report["manager_decision"],
        "factor_weights": report["factor_weights"],
        "risk_budget": report["risk_budget"],
        "portfolio_constraints": report["portfolio_constraints"],
        "llm_provider": report["llm_provider"],
        "model": report["model"],
        "prompt_hash": report["prompt_hash"],
        "response_hash": report["response_hash"],
        "created_at": report["created_at"],
    }

    assert validate_ledger_record(record) == []
    path = append_ledger_record(record, tmp_path)
    assert path.exists()
    assert append_ledger_record(record, tmp_path) == path

    changed = dict(record)
    changed["factor_weights"] = {"A": 1.0}
    with pytest.raises(FileExistsError):
        append_ledger_record(changed, tmp_path)


def test_revised_committee_report_appends_new_ledger_record(tmp_path: Path) -> None:
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"A": _score_panel(), "B": _score_panel() * 2},
    )
    report = build_committee_report(feature_pack=pack, provider="offline", model="fallback")
    first = build_ledger_record(pack, report)
    first_path = append_ledger_record(first, tmp_path)

    revised = dict(report)
    manager_decision = dict(revised["manager_decision"])
    manager_decision["target_weights"] = {"000001.XSHE": 1.0}
    revised["manager_decision"] = manager_decision
    second = build_ledger_record(pack, revised)
    second_path = append_ledger_record(second, tmp_path)

    assert first["decision_id"] != second["decision_id"]
    assert first_path != second_path
    assert first_path.exists()
    assert second_path.exists()


def test_nav_replay_uses_latest_ledger_revision_per_rebalance(tmp_path: Path) -> None:
    old = {
        "decision_id": "2024-01-04__feature",
        "rebalance_date": "2024-01-04",
        "manager_decision": {"target_weights": {"000001.XSHE": 1.0}},
    }
    new = {
        "decision_id": "2024-01-04__feature__report",
        "rebalance_date": "2024-01-04",
        "manager_decision": {"target_weights": {"000002.XSHE": 1.0}},
    }
    old_path = tmp_path / "2024-01-04__zzzz.json"
    new_path = tmp_path / "2024-01-04__aaaa.json"
    old_path.write_text(
        json.dumps(old),
        encoding="utf-8",
    )
    new_path.write_text(
        json.dumps(new),
        encoding="utf-8",
    )
    os.utime(old_path, ns=(1, 1))
    os.utime(new_path, ns=(2, 2))

    records = nav_replay.load_ledger_records(tmp_path)

    assert len(records) == 1
    assert records[0]["decision_id"] == new["decision_id"]
    assert records[0]["manager_decision"]["target_weights"] == {"000002.XSHE": 1.0}


def test_portfolio_optimizer_builds_replayable_target_weights() -> None:
    symbols = ["000001.XSHE", "000002.XSHE", "000003.XSHE"]
    panel = pd.DataFrame(
        {
            "000001.XSHE": [1.0, 2.0],
            "000002.XSHE": [2.0, 1.0],
            "000003.XSHE": [3.0, 3.0],
        },
        index=pd.to_datetime(["2024-01-02", "2024-01-03"]),
    )
    alpha = composite_alpha(
        factor_scores={"A": panel},
        factor_weights={"A": 1.0},
        asof_date="2024-01-03",
        universe_symbols=symbols,
    )
    benchmark = pd.Series(1 / 3, index=symbols)
    sigma = pd.DataFrame(0.0, index=symbols, columns=symbols)
    for symbol in symbols:
        sigma.loc[symbol, symbol] = 0.01

    weights, meta = optimize_index_enhancement_weights(
        alpha=alpha,
        benchmark_weights=benchmark,
        sigma=sigma,
        max_active_weight=0.2,
        te_lambda=1.0,
    )

    assert meta["optimizer_status"] == "optimized"
    assert set(weights.index) == set(symbols)
    assert weights.sum() == pytest.approx(1.0)
    assert (weights >= -1e-9).all()


def test_max_holdings_postprocess_limits_cardinality() -> None:
    weights = pd.Series(
        {
            "000001.XSHE": 0.40,
            "000002.XSHE": 0.30,
            "000003.XSHE": 0.20,
            "000004.XSHE": 0.10,
        }
    )
    trimmed, meta = enforce_max_holdings(weights, 2)

    assert meta["cardinality_policy"] == "top_weight_postprocess"
    assert meta["n_holdings_before"] == 4
    assert meta["n_holdings_after"] == 2
    assert set(trimmed[trimmed > 0].index) == {"000001.XSHE", "000002.XSHE"}
    assert trimmed.sum() == pytest.approx(1.0)


def test_active_long_only_constructor_uses_top_alpha_names() -> None:
    alpha = pd.Series(
        {
            "000001.XSHE": 0.1,
            "000002.XSHE": 1.0,
            "000003.XSHE": 0.5,
        }
    )
    weights, meta = optimize_active_long_only_weights(alpha=alpha, max_holdings=2, max_weight=0.6)

    assert meta["engine"] == "active_long_only"
    assert meta["optimizer_status"] == "active_long_only_convex_optimized_top_alpha"
    assert meta["weighting_policy"] == "convex_alpha_l2_top_alpha"
    assert set(weights[weights > 0].index) == {"000002.XSHE", "000003.XSHE"}
    assert weights.loc["000002.XSHE"] > weights.loc["000003.XSHE"] > 0.0
    assert weights.max() <= 0.6 + 1e-8
    assert weights.sum() == pytest.approx(1.0)


def test_monthly_target_weight_refresh_detects_stale_active_policy() -> None:
    report = {
        "manager_decision": {
            "target_weights": {"000001.XSHE": 1.0},
            "portfolio_build": {
                "status": "active_long_only_equal_weight_top_alpha",
                "weighting_policy": "equal_weight_top_alpha",
            },
        },
        "portfolio_constraints": {"engine": "active_long_only"},
    }
    assert not target_weights_match_requested_policy(report, "active_long_only")

    report["manager_decision"]["portfolio_build"] = {
        "status": "active_long_only_convex_optimized_top_alpha",
        "weighting_policy": "convex_alpha_l2_top_alpha",
    }
    assert target_weights_match_requested_policy(report, "active_long_only")


def test_rebalance_decision_gate_requires_pre_bar_ledger(tmp_path: Path) -> None:
    round_dir = tmp_path / "rounds" / "r1"
    feature_dir = round_dir / "feature_packs"
    ledger_dir = round_dir / "decision_ledger"
    feature_dir.mkdir(parents=True)
    ledger_dir.mkdir(parents=True)
    feature_pack = build_feature_pack(
        asof_date="2024-01-30",
        rebalance_date="2024-01-31",
        factor_scores={"TOY_FACTOR": _score_panel()},
    )
    (feature_dir / "2024-01-31.json").write_text(json.dumps(feature_pack), encoding="utf-8")

    assert any("missing decision ledger" in issue for issue in audit_rebalance_decision_gate(round_dir))

    report = build_committee_report(feature_pack=feature_pack, provider="offline", model="fallback")
    report["manager_decision"]["target_weights"] = {"000001.XSHE": 1.0}
    report["manager_decision"]["portfolio_build"] = {
        "status": "active_long_only_convex_optimized_top_alpha",
        "weighting_policy": "convex_alpha_l2_top_alpha",
    }
    record = build_ledger_record(feature_pack, report)
    append_ledger_record(record, ledger_dir)

    assert audit_rebalance_decision_gate(round_dir) == []


def test_partial_nav_replay_end_extends_to_next_rebalance_boundary(tmp_path: Path) -> None:
    round_dir = tmp_path / "rounds" / "r4"
    (round_dir / "feature_packs").mkdir(parents=True)
    for date in ("2025-10-31", "2025-11-28"):
        (round_dir / "feature_packs" / f"{date}.json").write_text("{}", encoding="utf-8")

    assert infer_partial_nav_replay_end_date(round_dir, "2025-10-31") == "2025-11-27"


def test_refresh_once_compares_nav_end_not_only_rebalance_end(tmp_path: Path, monkeypatch) -> None:
    round_dir = tmp_path / "rounds" / "r4"
    def write_json(path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")

    write_json(round_dir / "committee_reports" / "2025-10-31.json", {"rebalance_date": "2025-10-31"})
    for date in ("2025-10-31", "2025-11-28"):
        write_json(round_dir / "feature_packs" / f"{date}.json", {"rebalance_date": date})
    write_json(
        round_dir / "results" / "nav_partial_metrics.json",
        {"end_date": "2025-10-31", "last_rebalance_date": "2025-10-31"},
    )
    calls: list[str] = []

    def fake_refresh(**kwargs):
        calls.append(kwargs["end_date"])
        return {"status": "ok", "end_date": "2025-11-27"}

    monkeypatch.setattr(partial_nav_refresh, "_refresh_partial_nav", fake_refresh)

    result = partial_nav_refresh.refresh_once(
        round_dir=round_dir,
        nav_start_date=None,
        portfolio_mode="active_long_only",
        output_stem="nav_partial",
        force=False,
    )

    assert calls == ["2025-10-31"]
    assert result["status"] == "ok"
    assert result["previous_end_date"] == "2025-10-31"
    assert result["previous_rebalance_end_date"] == "2025-10-31"
    assert result["target_nav_end_date"] == "2025-11-27"


def test_ledger_nav_replay_applies_rebalance_next_bar() -> None:
    close = pd.DataFrame(
        {
            "000001.XSHE": [100.0, 110.0, 121.0],
            "000002.XSHE": [100.0, 100.0, 100.0],
        },
        index=pd.to_datetime(["2024-01-31", "2024-02-01", "2024-02-02"]),
    )
    records = [
        {
            "decision_id": "toy",
            "rebalance_date": "2024-01-31",
            "manager_decision": {
                "target_weights": {
                    "000001.XSHE": 1.0,
                    "000002.XSHE": 0.0,
                }
            },
        },
        {
            "decision_id": "future",
            "rebalance_date": "2024-03-01",
            "manager_decision": {
                "target_weights": {
                    "000001.XSHE": 0.0,
                    "000002.XSHE": 1.0,
                }
            },
        },
    ]

    result = replay_nav_from_prices(
        close=close,
        records=records,
        start_date="2024-01-31",
        end_date="2024-02-02",
    )
    with_benchmark = add_benchmark_nav(
        nav=result.nav,
        benchmark_close=pd.Series(
            [100.0, 105.0, 110.25],
            index=pd.to_datetime(["2024-01-31", "2024-02-01", "2024-02-02"]),
        ),
        benchmark_name="000906.XSHG",
    )
    metrics = metrics_with_benchmark(with_benchmark, result.metrics)

    assert result.nav.loc[pd.Timestamp("2024-01-31"), "strategy_return"] == pytest.approx(0.0)
    assert result.nav.loc[pd.Timestamp("2024-02-02"), "strategy_nav"] == pytest.approx(1.21)
    assert result.metrics["n_ledger_records"] == 1
    assert result.metrics["n_rebalances_applied"] == 1
    assert result.metrics["last_rebalance_date"] == "2024-01-31"
    assert metrics["final_benchmark_nav"] == pytest.approx(1.1025)
    assert metrics["final_excess_nav"] == pytest.approx(1.21 / 1.1025)


def test_ledger_nav_replay_shifts_non_trading_rebalance_to_next_bar() -> None:
    close = pd.DataFrame(
        {
            "000001.XSHE": [100.0, 110.0, 121.0],
        },
        index=pd.to_datetime(["2024-01-31", "2024-02-02", "2024-02-05"]),
    )
    records = [
        {
            "decision_id": "holiday",
            "rebalance_date": "2024-02-01",
            "manager_decision": {"target_weights": {"000001.XSHE": 1.0}},
        }
    ]

    result = replay_nav_from_prices(
        close=close,
        records=records,
        start_date="2024-01-31",
        end_date="2024-02-05",
    )

    assert result.nav.loc[pd.Timestamp("2024-02-02"), "is_rebalance"]
    assert result.nav.loc[pd.Timestamp("2024-02-02"), "strategy_return"] == pytest.approx(0.0)
    assert result.nav.loc[pd.Timestamp("2024-02-05"), "strategy_nav"] == pytest.approx(1.1)
    assert result.metrics["n_rebalances_applied"] == 1
    assert result.metrics["n_rebalances_shifted_to_trading_dates"] == 1


def test_committee_response_schema_rejects_missing_rounds() -> None:
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"A": _score_panel()},
    )
    with pytest.raises(ValueError):
        build_committee_report(
            feature_pack=pack,
            raw_response={
                "manager_decision": {"status": "ok"},
                "factor_weights": {"A": 1.0},
            },
        )


def test_committee_final_report_requires_next_round_decision() -> None:
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"A": _score_panel()},
    )
    raw = {
        "agent_roster": {"manager": "manager", "researchers": ["growth", "value", "large_cap", "small_cap"]},
        "rounds": [],
        "manager_decision": {"status": "ok", "selected_factors": ["A"]},
        "factor_weights": {"A": 1.0},
    }
    with pytest.raises(ValueError, match="next_round_decision"):
        build_committee_report(feature_pack=pack, raw_response=raw)

    raw["next_round_decision"] = {
        "action": "final_decision",
        "current_round": 0,
        "max_rounds": 2,
        "can_open_next_round": False,
        "next_round_questions": [],
        "reason": "initial research was sufficient",
        "required_response": "none",
    }
    report = build_committee_report(feature_pack=pack, raw_response=raw)
    assert report["rounds"] == []
    assert report["next_round_decision"]["action"] == "final_decision"


def test_direct_p_prompts_embed_pit_boundary_and_json_contract() -> None:
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"A": _score_panel()},
    )
    prompts = render_prompt_bundle(
        feature_pack=pack,
        feature_pack_path="/tmp/feature_pack.json",
        meeting_question="如何配置本期因子?",
        resource_manifest=[{"source_type": "matrix", "name": "toy", "metadata_md": "toy.md"}],
        rounds=1,
    )

    assert "00_initial_growth.md" in prompts
    assert "01_manager_after_initial.md" in prompts
    assert "98_manager_after_diagnostics.md" in prompts
    assert "99_manager_final.md" in prompts
    assert "只能使用 asof_date" in prompts["00_initial_growth.md"]
    assert "价值判断" in prompts["00_initial_growth.md"]
    assert '"research_stage": "value_judgment"' in prompts["00_initial_growth.md"]
    assert '"research_plan"' in prompts["00_initial_growth.md"]
    assert '"resource_audit"' in prompts["00_initial_growth.md"]
    assert '"evidence_map"' in prompts["00_initial_growth.md"]
    assert "价值判断治理" in prompts["01_manager_after_initial.md"]
    assert '"research_dossiers"' in prompts["99_manager_final.md"]
    assert '"asof_date": "2024-01-03"' in prompts["99_manager_final.md"]
    assert '"factor_weights"' in prompts["99_manager_final.md"]
    assert '"continue_discussion"' in prompts["01_manager_after_initial.md"]
    assert '"run_post_selection_diagnostics"' in prompts["01_manager_after_initial.md"]
    assert "{{POST_SELECTION_DIAGNOSTICS_JSON}}" in prompts["98_manager_after_diagnostics.md"]
    assert '"next_round_decision"' in prompts["01_manager_after_initial.md"]
    assert '"next_round_decision"' in prompts["99_manager_final.md"]


def test_decision_process_record_links_prompts_and_raw_responses(tmp_path: Path) -> None:
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"A": _score_panel()},
    )
    feature_path = tmp_path / "feature_pack.json"
    feature_path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
    prompt_dir = tmp_path / "prompts"
    prompt_dir.mkdir()
    prompt = prompt_dir / "00_initial_growth.md"
    prompt.write_text("prompt", encoding="utf-8")
    response = prompt_dir / "00_initial_growth.json"
    response.write_text('{"researcher":"growth","view":"ok"}', encoding="utf-8")
    round_prompt = prompt_dir / "01_round_1_large_cap.md"
    round_prompt.write_text("round prompt", encoding="utf-8")
    round_response = prompt_dir / "01_round_1_large_cap.json"
    round_response.write_text('{"round":1,"researcher":"large_cap","argument":"ok"}', encoding="utf-8")
    diagnostics_prompt = prompt_dir / "98_manager_after_diagnostics.md"
    diagnostics_prompt.write_text("diagnostics prompt", encoding="utf-8")
    diagnostics_response = prompt_dir / "98_manager_after_diagnostics.json"
    diagnostics_response.write_text('{"manager_decision":{"rationale":"ok"}}', encoding="utf-8")

    record = build_decision_process_record(
        feature_pack_path=feature_path,
        prompt_dir=prompt_dir,
    )

    assert record["asof_date"] == "2024-01-03"
    assert record["prompt_count"] == 3
    assert record["response_count"] == 3
    assert record["prompts"][0]["response_parse_status"] == "json"
    assert record["transcript"][0]["role"] == "growth"
    assert any(item["role"] == "large_cap" for item in record["transcript"])
    assert any(item["stage"] == "manager_after_diagnostics" and item["role"] == "manager" for item in record["transcript"])


def test_direct_p_runner_dry_run_injects_transcript_placeholder(tmp_path: Path) -> None:
    prompt_dir = tmp_path / "prompts"
    prompt_dir.mkdir()
    for researcher in ["growth", "value", "large_cap", "small_cap"]:
        (prompt_dir / f"00_initial_{researcher}.md").write_text(
            f'{{"researcher":"{researcher}"}}',
            encoding="utf-8",
        )
    for round_no in range(1, 3):
        for researcher in ["growth", "value", "large_cap", "small_cap"]:
            (prompt_dir / f"{round_no * 2:02d}_round_{round_no}_{researcher}.md").write_text(
                "{{PRIOR_SPEECHES_JSON}}",
                encoding="utf-8",
            )
        if round_no < 2:
            (prompt_dir / f"{round_no * 2 + 1:02d}_manager_after_round_{round_no}.md").write_text(
                "{{COMMITTEE_TRANSCRIPT_JSON}}",
                encoding="utf-8",
            )
    (prompt_dir / "01_manager_after_initial.md").write_text(
        "{{COMMITTEE_TRANSCRIPT_JSON}}",
        encoding="utf-8",
    )
    (prompt_dir / "99_manager_final.md").write_text(
        "{{COMMITTEE_TRANSCRIPT_JSON}}",
        encoding="utf-8",
    )
    execution_dir = tmp_path / "executed"
    script = Path("agent/skills/strategy/ai-committee-committee-run/scripts/run_direct_p_committee.py")

    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--prompt-dir",
            str(prompt_dir),
            "--execution-dir",
            str(execution_dir),
            "--rounds",
            "2",
            "--dry-run",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    manifest = json.loads((execution_dir / "execution_manifest.json").read_text(encoding="utf-8"))
    assert manifest["execution_mode"] == "manager_gated__researchers_parallel_within_stage__stages_serial"
    assert len(manifest["stage_groups"]) == 6
    assert len(manifest["steps"]) == 15
    assert "{{PRIOR_SPEECHES_JSON}}" not in (execution_dir / "02_round_1_growth.md").read_text(encoding="utf-8")
    assert "{{PRIOR_SPEECHES_JSON}}" not in (execution_dir / "04_round_2_growth.md").read_text(encoding="utf-8")
    assert "{{COMMITTEE_TRANSCRIPT_JSON}}" not in (execution_dir / "01_manager_after_initial.md").read_text(encoding="utf-8")
    assert "{{COMMITTEE_TRANSCRIPT_JSON}}" not in (execution_dir / "99_manager_final.md").read_text(encoding="utf-8")


def test_direct_p_runner_rejects_manager_gate_without_next_round_decision(tmp_path: Path) -> None:
    prompt_dir = tmp_path / "prompts"
    execution_dir = tmp_path / "executed"
    prompt_dir.mkdir()
    execution_dir.mkdir()
    for researcher in ["growth", "value", "large_cap", "small_cap"]:
        (prompt_dir / f"00_initial_{researcher}.md").write_text(
            f'{{"researcher":"{researcher}"}}',
            encoding="utf-8",
        )
        (execution_dir / f"00_initial_{researcher}.json").write_text(
            json.dumps({"researcher": researcher, "view": "ok"}),
            encoding="utf-8",
        )
    (prompt_dir / "01_manager_after_initial.md").write_text(
        "{{COMMITTEE_TRANSCRIPT_JSON}}",
        encoding="utf-8",
    )
    (execution_dir / "01_manager_after_initial.json").write_text(
        json.dumps({"decision_status": "continue_discussion", "continue_discussion": True}),
        encoding="utf-8",
    )
    for researcher in ["growth", "value", "large_cap", "small_cap"]:
        (prompt_dir / f"02_round_1_{researcher}.md").write_text(
            "{{PRIOR_SPEECHES_JSON}}",
            encoding="utf-8",
        )
    (prompt_dir / "99_manager_final.md").write_text("{}", encoding="utf-8")
    script = Path("agent/skills/strategy/ai-committee-committee-run/scripts/run_direct_p_committee.py")

    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--prompt-dir",
            str(prompt_dir),
            "--execution-dir",
            str(execution_dir),
            "--rounds",
            "1",
            "--resume-existing",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2
    manifest = json.loads((execution_dir / "execution_manifest.json").read_text(encoding="utf-8"))
    assert manifest["stopped_by"] == "invalid_manager_gate"
    manager_step = manifest["steps"][-1]
    assert manager_step["manager_gate_status"] == "invalid"
    assert any("next_round_decision" in issue for issue in manager_step["manager_gate_issues"])


def test_direct_p_runner_runs_post_selection_diagnostics_before_final(tmp_path: Path) -> None:
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"A": _score_panel()},
        strategy_boundary={"decision_recording": {"require_post_selection_diagnostics": True}},
    )
    expected_diagnostics = build_post_selection_diagnostics(
        feature_pack=pack,
        candidate_factors=["A"],
        high_corr_threshold=0.85,
    )
    feature_path = tmp_path / "feature_pack.json"
    feature_path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
    prompt_dir = tmp_path / "prompts"
    execution_dir = tmp_path / "executed"
    prompt_dir.mkdir()
    execution_dir.mkdir()
    for researcher in ["growth", "value", "large_cap", "small_cap"]:
        (prompt_dir / f"00_initial_{researcher}.md").write_text(
            f'{{"researcher":"{researcher}"}}',
            encoding="utf-8",
        )
        (execution_dir / f"00_initial_{researcher}.json").write_text(
            json.dumps({"researcher": researcher, "view": "ok"}),
            encoding="utf-8",
        )
    (prompt_dir / "01_manager_after_initial.md").write_text(
        "{{COMMITTEE_TRANSCRIPT_JSON}}",
        encoding="utf-8",
    )
    (execution_dir / "01_manager_after_initial.json").write_text(
        json.dumps(
            {
                "next_round_decision": {
                    "action": "run_post_selection_diagnostics",
                    "current_round": 0,
                    "max_rounds": 1,
                    "can_open_next_round": False,
                    "next_round_questions": [],
                    "reason": "candidate pool is ready",
                    "required_response": "post_selection_diagnostics_then_manager_final",
                },
                "decision_status": "run_post_selection_diagnostics",
                "candidate_factors": ["A"],
                "candidate_factor_weights": {"A": 1.0},
            },
        ),
        encoding="utf-8",
    )
    (prompt_dir / "98_manager_after_diagnostics.md").write_text(
        "{{POST_SELECTION_DIAGNOSTICS_JSON}}",
        encoding="utf-8",
    )
    (execution_dir / "98_manager_after_diagnostics.json").write_text(
        json.dumps(
            {
                "next_round_decision": {
                    "action": "final_decision",
                    "current_round": 0,
                    "max_rounds": 1,
                    "can_open_next_round": False,
                    "next_round_questions": [],
                    "reason": "diagnostics reviewed",
                    "required_response": "none",
                },
                "agent_roster": {"manager": "manager", "researchers": ["growth", "value", "large_cap", "small_cap"]},
                "rounds": [],
                "manager_decision": {
                    "status": "ok",
                    "selected_factors": ["A"],
                    "post_selection_diagnostics_review": {
                        "diagnostics_hash": expected_diagnostics["diagnostics_hash"],
                    },
                },
                "factor_weights": {"A": 1.0},
            },
        ),
        encoding="utf-8",
    )
    script = Path("agent/skills/strategy/ai-committee-committee-run/scripts/run_direct_p_committee.py")
    diagnostics_path = tmp_path / "diagnostics.json"

    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--prompt-dir",
            str(prompt_dir),
            "--execution-dir",
            str(execution_dir),
            "--rounds",
            "1",
            "--feature-pack",
            str(feature_path),
            "--post-selection-diagnostics-output",
            str(diagnostics_path),
            "--resume-existing",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    manifest = json.loads((execution_dir / "execution_manifest.json").read_text(encoding="utf-8"))
    assert manifest["stopped_by"] == "manager_final_decision_after_diagnostics"
    assert manifest["final_response_path"].endswith("98_manager_after_diagnostics.json")
    assert diagnostics_path.exists()
    actual_diagnostics = json.loads(diagnostics_path.read_text(encoding="utf-8"))
    assert actual_diagnostics["diagnostics_hash"] == expected_diagnostics["diagnostics_hash"]


def test_direct_p_runner_rejects_required_diagnostics_skip(tmp_path: Path) -> None:
    pack = build_feature_pack(
        asof_date="2024-01-03",
        rebalance_date="2024-01-04",
        factor_scores={"A": _score_panel()},
        strategy_boundary={"decision_recording": {"require_post_selection_diagnostics": True}},
    )
    feature_path = tmp_path / "feature_pack.json"
    feature_path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
    prompt_dir = tmp_path / "prompts"
    execution_dir = tmp_path / "executed"
    prompt_dir.mkdir()
    execution_dir.mkdir()
    for researcher in ["growth", "value", "large_cap", "small_cap"]:
        (prompt_dir / f"00_initial_{researcher}.md").write_text(
            f'{{"researcher":"{researcher}"}}',
            encoding="utf-8",
        )
        (execution_dir / f"00_initial_{researcher}.json").write_text(
            json.dumps({"researcher": researcher, "view": "ok"}),
            encoding="utf-8",
        )
    (prompt_dir / "01_manager_after_initial.md").write_text(
        "{{COMMITTEE_TRANSCRIPT_JSON}}",
        encoding="utf-8",
    )
    (execution_dir / "01_manager_after_initial.json").write_text(
        json.dumps(
            {
                "next_round_decision": {
                    "action": "final_decision",
                    "current_round": 0,
                    "max_rounds": 1,
                    "can_open_next_round": False,
                    "next_round_questions": [],
                    "reason": "try to skip diagnostics",
                    "required_response": "none",
                },
                "agent_roster": {"manager": "manager", "researchers": ["growth", "value", "large_cap", "small_cap"]},
                "rounds": [],
                "manager_decision": {"status": "ok", "selected_factors": ["A"]},
                "factor_weights": {"A": 1.0},
            },
        ),
        encoding="utf-8",
    )
    script = Path("agent/skills/strategy/ai-committee-committee-run/scripts/run_direct_p_committee.py")

    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--prompt-dir",
            str(prompt_dir),
            "--execution-dir",
            str(execution_dir),
            "--rounds",
            "1",
            "--feature-pack",
            str(feature_path),
            "--resume-existing",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2
    manifest = json.loads((execution_dir / "execution_manifest.json").read_text(encoding="utf-8"))
    assert manifest["stopped_by"] == "invalid_manager_gate"
    manager_step = manifest["steps"][-1]
    assert any("post-selection diagnostics are required" in issue for issue in manager_step["manager_gate_issues"])


def test_align_static_audit_catches_handle_bar_side_effects(tmp_path: Path) -> None:
    bad = tmp_path / "bad_strategy.py"
    bad.write_text(
        """
from quant_core.strategy import StrategyBase

class Strategy(StrategyBase):
    def handle_bar(self, context, bar_dict):
        import openai
        import pandas as pd
        pd.read_parquet('.data/matrix/x.parquet')
""",
        encoding="utf-8",
    )
    issues = audit_strategy_source(bad)
    assert any("openai" in issue for issue in issues)
    assert any("read_parquet" in issue for issue in issues)

    good = tmp_path / "good_strategy.py"
    good.write_text(
        """
from quant_core.strategy import StrategyBase

class Strategy(StrategyBase):
    def handle_bar(self, context, bar_dict):
        return None
""",
        encoding="utf-8",
    )
    assert audit_strategy_source(good) == []
