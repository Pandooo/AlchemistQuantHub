from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from factor.panyue.agent_market_research_training.exploration.config import (
    ConfigBound,
    ConfigError,
    load_project_config,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def test_v1_config_loads_frozen_baseline_and_transfer_is_single_variable() -> None:
    baseline = load_project_config(CONFIG, experiment="flash_baseline")
    transfer = load_project_config(CONFIG, experiment="glm_5_2_transfer")

    assert baseline.get("network.layers") == 2
    assert baseline.get("network.nodes_per_layer") == 8
    assert baseline.get("project.spec_version") == "1.6.1"
    assert baseline.get("initializer.seed_spec_version") == "1.5.0"
    assert baseline.get(
        "initializer.specialization_probe.gate_version"
    ) == "initialization_trainability_g0.v3"
    assert baseline.get(
        "training.replay_shortage_policy"
    ) == "attribution_only_no_step"
    assert baseline.get("project.study_horizon.sealed_years") == (
        2022,
        2023,
        2024,
    )
    assert baseline.get("project.study_horizon.end_exclusive") == (
        "2025-01-01 00:00:00"
    )
    assert baseline.get("project.study_horizon.latest_news_as_of") == (
        "2024-12-31"
    )
    assert baseline.get("loss.weights") == {"fit": 1.0, "residual": 1.0, "orth": 1.0}
    assert baseline.get("models.workspace.model") == "DeepSeek-V4-Flash"
    assert baseline.get("models.workspace.max_attempts") == 12
    assert baseline.get("models.workspace.retry_feedback") == {
        "enabled": True,
        "schema_version": "qoder_retry_feedback.v1",
        "source": "previous_attempt_only",
        "error_detail_policy": "validator_message_or_status",
        "include_failed_payload": False,
        "include_tool_result_body": False,
        "reset_tool_state_each_attempt": True,
        "redact_source_document_ids": True,
        "redact_urls": True,
        "redact_paths": True,
        "redact_long_hashes": True,
        "redact_long_numeric_identifiers": True,
        "max_error_chars": 512,
    }
    assert baseline.get("models.workspace.max_model_request_retries") == 1
    assert baseline.get("models.decoder.max_attempts") == 2
    assert baseline.get("models.decoder.retry_feedback") == baseline.get(
        "models.workspace.retry_feedback"
    )
    assert baseline.get("models.decoder.max_model_request_retries") == 1
    assert tuple(baseline.get("data.matrices")) == (
        "title",
        "body",
        "summary",
        "reference",
    )
    assert baseline.get("data.market_tools.smartag_news.contains_full_body") is False
    assert baseline.get("data.market_tools.smartag_news.topic_tagging") is False
    assert baseline.get("data.market_tools.smartag_news.auto_inject_into_context") is False
    assert baseline.get(
        "data.market_tools.smartag_news.source_adapters.smartag.status"
    ) == "ready_with_declared_gaps"
    assert baseline.get(
        "data.market_tools.smartag_news.source_adapters.smartag.available_end_date"
    ) == "2024-06-30"
    assert baseline.get(
        "data.market_tools.smartag_news.source_adapters.smartag.known_delivery_gaps"
    ) == (
        {"start_date": "2023-01-01", "end_date": "2023-01-30"},
        {"start_date": "2024-07-01", "end_date": "2024-07-31"},
    )
    assert baseline.get(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.start_date"
    ) == "2024-07-01"
    assert baseline.get(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.status"
    ) == "ready_for_frozen_study_horizon"
    assert baseline.get(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.desired_end"
    ) == "frozen_study_horizon"
    assert baseline.get("safety.passive_market_data_mcp_allowed") is True
    assert baseline.get("models.workspace.tools") == (
        "Bash",
        "mcp__aqh_market_data__search_market_news",
    )
    assert baseline.get("network.alpha_head_count") == 4
    assert baseline.get("network.beta_head_count") == 4
    assert baseline.get("models.workspace.workers") == 8
    assert baseline.get("network.execution.layer_mode") == "barrier_parallel"
    assert baseline.get("network.execution.layer_workers") == 8
    assert baseline.get(
        "network.execution.require_full_layer_before_next"
    ) is True
    assert baseline.get("network.execution.head_mode") == (
        "dense_vectorized_parallel_batch"
    )
    assert baseline.get("network.execution.head_parallel_count") == 4
    assert baseline.get("network.beta_projection.affinity_centering") == (
        "per_node_mean_across_heads"
    )
    assert baseline.get("network.beta_projection.node_axis_standardization") == (
        "population_zscore_ddof0"
    )
    assert baseline.get("network.beta_projection.beta_residual_anchor") == (
        "unit_train_only_prototype"
    )
    assert baseline.get("network.beta_projection.beta_residual_scale") == 1.0
    dense_nodes = tuple(f"layer2_node{index:02d}" for index in range(1, 9))
    assert baseline.get("network.layer_2_head_membership") == {
        f"H{index:02d}": dense_nodes for index in range(1, 5)
    }
    assert transfer.get("models.workspace.model") == "GLM-5.2"
    assert baseline.config_hash != transfer.config_hash
    assert baseline.corpus_config_hash == transfer.corpus_config_hash
    assert isinstance(baseline.get("safety.immutable_keys"), tuple)


def test_frozen_embedding_selection_rejects_model_drift(
    tmp_path: Path,
) -> None:
    baseline = load_project_config(CONFIG)
    assert baseline.get("models.embedding.model") == "Qwen/Qwen3-Embedding-0.6B"
    data = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    data["models"]["embedding"]["model"] = "BAAI/bge-m3"
    data["models"]["embedding"]["revision"] = "5617a9f61b028005a4858fdac845db406aefb181"
    path = tmp_path / "config.yaml"
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="models.embedding.model"):
        load_project_config(path)


def test_v1_config_rejects_disabled_fail_closed_gate(tmp_path: Path) -> None:
    data = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    data["safety"]["fail_closed"] = False
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")

    with pytest.raises(ConfigError, match="safety.fail_closed"):
        load_project_config(path)


def test_v1_config_rejects_less_than_eight_workspace_workers(
    tmp_path: Path,
) -> None:
    data = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    data["models"]["workspace"]["workers"] = 7
    path = tmp_path / "config.yaml"
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="models.workspace.workers"):
        load_project_config(path)


def test_v1_config_rejects_study_horizon_drift(tmp_path: Path) -> None:
    data = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    data["project"]["study_horizon"]["end_exclusive"] = (
        "2026-01-01 00:00:00"
    )
    path = tmp_path / "config.yaml"
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="project.study_horizon.end_exclusive"):
        load_project_config(path)


def test_v1_config_rejects_news_coverage_before_frozen_boundary(
    tmp_path: Path,
) -> None:
    data = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    data["data"]["market_tools"]["smartag_news"]["source_adapters"][
        "ricequant_stock_news"
    ]["available_end_date"] = "2024-11-30"
    path = tmp_path / "config.yaml"
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="available_end_date"):
        load_project_config(path)


def test_config_bound_rejects_mixed_run_hash() -> None:
    baseline = load_project_config(CONFIG, experiment="flash_baseline")
    transfer = load_project_config(CONFIG, experiment="kimi_k3_transfer")
    bound = ConfigBound(baseline)

    bound.require_config(baseline)
    with pytest.raises(ConfigError, match="config_hash"):
        bound.require_config(transfer)
