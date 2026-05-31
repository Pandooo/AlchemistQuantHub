from __future__ import annotations

import json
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
build_committee_report = committee_report.build_committee_report
build_decision_process_record = process_log.build_decision_process_record
build_feature_pack = feature_pack_impl.build_feature_pack
composite_alpha = portfolio_builder.composite_alpha
hash_json = ledger_schema.hash_json
optimize_index_enhancement_weights = portfolio_builder.optimize_index_enhancement_weights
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
        }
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
    assert result.metrics["n_rebalances_applied"] == 1
    assert metrics["final_benchmark_nav"] == pytest.approx(1.1025)
    assert metrics["final_excess_nav"] == pytest.approx(1.21 / 1.1025)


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
    assert "99_manager_final.md" in prompts
    assert "只能使用 asof_date" in prompts["00_initial_growth.md"]
    assert '"asof_date": "2024-01-03"' in prompts["99_manager_final.md"]
    assert '"factor_weights"' in prompts["99_manager_final.md"]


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

    record = build_decision_process_record(
        feature_pack_path=feature_path,
        prompt_dir=prompt_dir,
    )

    assert record["asof_date"] == "2024-01-03"
    assert record["prompt_count"] == 2
    assert record["response_count"] == 2
    assert record["prompts"][0]["response_parse_status"] == "json"
    assert record["transcript"][0]["role"] == "growth"
    assert any(item["role"] == "large_cap" for item in record["transcript"])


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
            (prompt_dir / f"{round_no:02d}_round_{round_no}_{researcher}.md").write_text(
                "{{PRIOR_SPEECHES_JSON}}",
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
    assert manifest["execution_mode"] == "researchers_parallel_within_stage__stages_serial"
    assert len(manifest["stage_groups"]) == 4
    assert len(manifest["steps"]) == 13
    assert "{{PRIOR_SPEECHES_JSON}}" not in (execution_dir / "01_round_1_growth.md").read_text(encoding="utf-8")
    assert "{{PRIOR_SPEECHES_JSON}}" not in (execution_dir / "02_round_2_growth.md").read_text(encoding="utf-8")
    assert "{{COMMITTEE_TRANSCRIPT_JSON}}" not in (execution_dir / "99_manager_final.md").read_text(encoding="utf-8")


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
