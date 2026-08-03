from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch

from factor.panyue.abcm_research.exploration import (
    backtest_pairwise as pairwise,
)

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "factor" / "panyue" / "abcm_research" / "rounds" / "r4" / "deployment" / "compare_ecs.sh"
LAUNCHER_71B = ROOT / "factor" / "panyue" / "abcm_research" / "rounds" / "r4" / "deployment" / "compare_ecs_71b.sh"
R4_LABEL = "r4_weekly_8x8"
R3_LABEL = "r3_weekly_16x16"
VIEW = "fair_r4_r3"
MODES = ("monthly", "weekly")


def _abcm_state_dict(alpha_dim: int, risk_dim: int) -> dict[str, torch.Tensor]:
    state = {
        "alpha_head.fc.weight": torch.zeros(alpha_dim, 128),
        "alpha_head.fc.bias": torch.zeros(alpha_dim),
        "risk_head.project_X.weight": torch.zeros(risk_dim, 128),
        "risk_head.project_X.bias": torch.zeros(risk_dim),
    }
    for layer in ("fc_m1", "fc_m2", "fc_m3", "fc_out"):
        state[f"risk_head.{layer}.weight"] = torch.zeros(risk_dim, risk_dim)
        state[f"risk_head.{layer}.bias"] = torch.zeros(risk_dim)
    return state


def _checkpoint_payload(
    alpha_dim: int,
    risk_dim: int,
    *,
    manifest_dims: tuple[int, int] | None,
) -> dict[str, object]:
    manifest: dict[str, object] = {}
    if manifest_dims is not None:
        manifest["alpha_count"], manifest["risk_count"] = manifest_dims
    return {
        "state_dict": _abcm_state_dict(alpha_dim, risk_dim),
        "manifest": manifest,
    }


def test_checkpoint_head_gate_accepts_legacy_r3_tensor_schema() -> None:
    payload = _checkpoint_payload(16, 16, manifest_dims=None)

    assert pairwise.validate_abcm_checkpoint_head_dimensions(
        payload,
        expected=(16, 16),
        require_manifest_dimensions=False,
    ) == (16, 16)


def test_checkpoint_head_gate_requires_explicit_r4_manifest_dimensions() -> None:
    payload = _checkpoint_payload(8, 8, manifest_dims=None)

    with pytest.raises(RuntimeError, match="缺少显式"):
        pairwise.validate_abcm_checkpoint_head_dimensions(
            payload,
            expected=(8, 8),
            require_manifest_dimensions=True,
        )


@pytest.mark.parametrize("drift", ("manifest", "half_manifest", "risk_shape", "missing"))
def test_checkpoint_head_gate_fails_closed_on_schema_drift(drift: str) -> None:
    payload = _checkpoint_payload(8, 8, manifest_dims=(8, 8))
    manifest = payload["manifest"]
    state_dict = payload["state_dict"]
    assert isinstance(manifest, dict)
    assert isinstance(state_dict, dict)
    if drift == "manifest":
        manifest["risk_count"] = 16
    elif drift == "half_manifest":
        manifest.pop("risk_count")
    elif drift == "risk_shape":
        state_dict["risk_head.fc_m2.weight"] = torch.zeros(7, 8)
    else:
        state_dict.pop("alpha_head.fc.bias")

    with pytest.raises(RuntimeError):
        pairwise.validate_abcm_checkpoint_head_dimensions(
            payload,
            expected=(8, 8),
            require_manifest_dimensions=True,
        )


def _write_score(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path)


def _candidate_specs(
    tmp_path: Path,
    candidate: pd.DataFrame,
    baseline: pd.DataFrame,
):
    candidate_path = tmp_path / "r4.parquet"
    baseline_path = tmp_path / "r3.parquet"
    _write_score(candidate_path, candidate)
    _write_score(baseline_path, baseline)
    return pairwise.candidate_specs(
        candidate_label=R4_LABEL,
        candidate_score=candidate_path,
        baseline_label=R3_LABEL,
        baseline_score=baseline_path,
    )


def _base_score() -> pd.DataFrame:
    return pd.DataFrame(
        [[1.0, np.nan], [2.0, 3.0]],
        index=pd.DatetimeIndex(["2018-01-02", "2018-01-03"], name="date"),
        columns=["000001.XSHE", "600000.XSHG"],
    )


def test_exact_axis_and_finite_mask_gate_accepts_only_controlled_pair(
    tmp_path: Path,
) -> None:
    candidate = _base_score()
    baseline = candidate * 10.0
    specs = _candidate_specs(tmp_path, candidate, baseline)

    scores, identity = pairwise.validate_score_pair(
        *specs,
        end=None,
        required_years=(2018,),
        require_identical_axis_mask=True,
    )

    assert set(scores) == {R4_LABEL, R3_LABEL}
    assert identity["index_equal"] is True
    assert identity["columns_equal"] is True
    assert identity["finite_mask_equal"] is True
    assert identity["finite_mask_sha256"]
    assert identity["common_shape"] == [2, 2]


@pytest.mark.parametrize(
    ("drift", "message"),
    [
        ("date", "index_equal=False"),
        ("symbol", "columns_equal=False"),
        ("finite", "finite_equal=False"),
    ],
)
def test_exact_axis_and_finite_mask_gate_fails_closed(
    tmp_path: Path,
    drift: str,
    message: str,
) -> None:
    candidate = _base_score()
    baseline = candidate * 10.0
    if drift == "date":
        baseline.index = pd.DatetimeIndex(["2018-01-02", "2018-01-04"], name="date")
    elif drift == "symbol":
        baseline.columns = ["000001.XSHE", "600001.XSHG"]
    else:
        baseline.iloc[0, 1] = 4.0
    specs = _candidate_specs(tmp_path, candidate, baseline)

    with pytest.raises(RuntimeError, match=message):
        pairwise.validate_score_pair(
            *specs,
            end=None,
            required_years=(2018,),
            require_identical_axis_mask=True,
        )


def test_execution_matrix_is_two_r4_tasks_and_four_comparison_inputs() -> None:
    labels = (R4_LABEL, R3_LABEL)

    executed = pairwise.expected_tasks(view=VIEW, modes=MODES, labels=labels)
    comparison = pairwise.expected_comparison_inputs(
        view=VIEW,
        modes=MODES,
        labels=labels,
    )

    assert executed == (
        (VIEW, "monthly", R4_LABEL),
        (VIEW, "weekly", R4_LABEL),
    )
    assert comparison == (
        (VIEW, "monthly", R4_LABEL),
        (VIEW, "monthly", R3_LABEL),
        (VIEW, "weekly", R4_LABEL),
        (VIEW, "weekly", R3_LABEL),
    )


@pytest.mark.parametrize(
    ("mode", "rebalance_mode", "period"),
    [("monthly", "month_end", 20), ("weekly", "week_end", 5)],
)
def test_pairwise_reuses_current_p13_contract_without_market_reference(
    mode: str,
    rebalance_mode: str,
    period: int,
) -> None:
    params = pairwise.build_r4_backtest_params(
        mode,
        start="2018-01-01",
        end="2026-06-24",
    )

    assert params.rebalance_mode == rebalance_mode
    assert params.rebalance_period == period
    assert params.entry_lag == 1
    assert params.benchmark is None
    assert params.benchmark_field is None
    assert params.n_groups == 20
    assert params.direction == "high"
    assert params.standardize == "rank_pct"
    assert params.winsorize_sigma is None
    assert params.fuzzy_rebalance_start is False
    assert params.min_listing_days == 365
    assert params.exclude_st is True
    assert params.exclude_suspended is True
    assert params.exclude_untradeable is True
    assert params.long_methods == ("group_top",)
    assert pairwise.shared.SINGLE_SIDE_COST == pytest.approx(0.0015)


@pytest.mark.parametrize(
    "variant",
    [
        "weekly_r4_alpha8_risk8",
        "daily_r4_alpha8_risk8",
        "intraday30m_r4_alpha8_risk8",
        "weekly_r3_server_aligned",
        "daily_r3_faithful",
        "intraday30m_r3_faithful",
        "huayuan_long_ensemble",
        "huayuan_short_ensemble",
    ],
)
def test_pairwise_accepts_known_identity_variants(
    tmp_path: Path,
    variant: str,
) -> None:
    specs = pairwise.candidate_specs(
        candidate_label="r4_x",
        candidate_score=tmp_path / "r4.parquet",
        candidate_variant=variant,
        baseline_label="r3_x",
        baseline_score=tmp_path / "r3.parquet",
        baseline_variant=variant,
    )
    assert specs[0].metadata["variant"] == variant
    assert specs[1].metadata["variant"] == variant


@pytest.mark.parametrize("variant", ["weekly_r4_alpha16_risk16", "unknown", "r4_daily_8x8"])
def test_pairwise_rejects_unknown_variants(tmp_path: Path, variant: str) -> None:
    with pytest.raises(ValueError, match="variant 必须是已知身份"):
        pairwise.candidate_specs(
            candidate_label=R4_LABEL,
            candidate_score=tmp_path / "r4.parquet",
            candidate_variant=variant,
            baseline_label=R3_LABEL,
            baseline_score=tmp_path / "r3.parquet",
        )
    with pytest.raises(ValueError, match="variant 必须是已知身份"):
        pairwise.candidate_specs(
            candidate_label=R4_LABEL,
            candidate_score=tmp_path / "r4.parquet",
            baseline_label=R3_LABEL,
            baseline_score=tmp_path / "r3.parquet",
            baseline_variant=variant,
        )


def test_pairwise_binds_weekly_head_lineage_and_fixed_experiment_counts(
    tmp_path: Path,
) -> None:
    specs = pairwise.candidate_specs(
        candidate_label=R4_LABEL,
        candidate_score=tmp_path / "r4.parquet",
        candidate_variant="weekly_r4_alpha8_risk8",
        candidate_alpha_dim=8,
        candidate_risk_dim=8,
        baseline_label=R3_LABEL,
        baseline_score=tmp_path / "r3.parquet",
        baseline_variant="weekly_r3_server_aligned",
        baseline_alpha_dim=16,
        baseline_risk_dim=16,
    )
    assert specs[0].metadata["head_dimensions"] == {
        "alpha": 8,
        "risk": 8,
        "weak": 16,
    }
    assert specs[1].metadata["head_dimensions"] == {
        "alpha": 16,
        "risk": 16,
        "weak": 32,
    }

    args = pairwise.build_parser().parse_args(
        [
            "--candidate-label",
            R4_LABEL,
            "--candidate-score",
            str(tmp_path / "r4.parquet"),
            "--baseline-label",
            R3_LABEL,
            "--baseline-score",
            str(tmp_path / "r3.parquet"),
            "--baseline-results-root",
            str(tmp_path / "r3-results"),
            "--output-root",
            str(tmp_path / "out"),
            "--modes",
            "monthly",
            "--expected-executed-task-count",
            "2",
            "--expected-reused-baseline-task-count",
            "2",
            "--expected-comparison-input-count",
            "4",
            "--expected-relative-pair-count",
            "2",
        ]
    )
    with pytest.raises(RuntimeError, match="执行任务数不符合固定实验设计"):
        pairwise.run_pairwise(args)


def test_ecs_launcher_locks_r4_r3_weekly_comparison_contract() -> None:
    source = LAUNCHER.read_text(encoding="utf-8")

    assert ('R4_SCORE="$R4/results/stage1_formal/formal_weekly_r4_alpha8_risk8_factor.parquet"') in source
    assert ('R3_SCORE="$R3/results/stage2_tree_subset/formal_weekly_r3_server_aligned_factor.parquet"') in source
    for fragment in (
        "--candidate-label r4_weekly_8x8",
        "--candidate-variant weekly_r4_alpha8_risk8",
        "--candidate-alpha-dim 8",
        "--candidate-risk-dim 8",
        "--baseline-label r3_weekly_16x16",
        "--baseline-variant weekly_r3_server_aligned",
        "--baseline-alpha-dim 16",
        "--baseline-risk-dim 16",
        "--baseline-results-root \"$R3_BASELINE_RESULTS\"",
        "--baseline-source-label stage1_weekly_ensemble",
        "--baseline-source-view native",
        "--view fair_r4_r3",
        "--modes monthly,weekly",
        "--required-years 2018-2026",
        "--require-identical-axis-mask",
        "--skip-existing",
        "--expected-executed-task-count 2",
        "--expected-reused-baseline-task-count 2",
        "--expected-comparison-input-count 4",
        "--expected-relative-pair-count 2",
        "--validate-only",
        "PROCESS_WORKERS=20",
        "TASK_WORKERS=2",
        "AQH_EXPECTED_RAW_ROOT:-/lakebase/data/raw",
        "executed R4=2, reused R3=2, comparison inputs=4, relative pairs=2",
        "weekly_r3_reuse_comparison",
        "run_r4_compare_reuse_ecs.lock",
    ):
        assert fragment in source
    assert '[[ "$(cat "$R4/run_r4.exitcode"' in source
    assert "final artifact gate PASS" in source
    assert "verify_r4_weekly_lineage" in source
    assert "for worker in gpu0_worker0 gpu0_worker1 gpu1_worker0 gpu1_worker1" in source
    assert '"$R4/logs/$worker.exitcode"' in source
    assert "'*.resume.pt'" in source
    assert "-name 'stage2*'" in source
    assert "run_r4.sh" not in source
    assert "--expected-task-count" not in source


def test_ecs_launcher_locks_71b_experiment_matrix_contract() -> None:
    source = LAUNCHER_71B.read_text(encoding="utf-8")

    assert "usage: compare_ecs_71b.sh <daily|intraday|long|short|weekly-recut>" in source
    assert "HORIZON_END=2026-06-01" in source
    assert '--end "$HORIZON_END"' in source
    assert "aqh.abcm.r4.stage2_gate.v3" in source
    for fragment in (
        # daily 消融
        'R4_SCORE="$R4/results/stage1_formal/formal_daily_r4_alpha8_risk8_factor.parquet"',
        'R3_SCORE="$R3/results/stage2_tree_subset/formal_daily_r3_faithful_factor.parquet"',
        "CANDIDATE_LABEL=r4_daily_8x8",
        "CANDIDATE_VARIANT=daily_r4_alpha8_risk8",
        "BASELINE_LABEL=r3_daily_16x16",
        "BASELINE_VARIANT=daily_r3_faithful",
        "BASELINE_SOURCE_LABEL=stage1_daily_ensemble",
        'OUTPUT="$R4/results/daily_r3_reuse_comparison"',
        # intraday 消融
        'R4_SCORE="$R4/results/stage1_formal/formal_intraday30m_r4_alpha8_risk8_factor.parquet"',
        'R3_SCORE="$R3/results/stage2_tree_subset/formal_intraday30m_r3_faithful_factor.parquet"',
        "CANDIDATE_LABEL=r4_intraday_8x8",
        "CANDIDATE_VARIANT=intraday30m_r4_alpha8_risk8",
        "BASELINE_VARIANT=intraday30m_r3_faithful",
        "BASELINE_SOURCE_LABEL=stage1_intraday_ensemble",
        'OUTPUT="$R4/results/intraday_r3_reuse_comparison"',
        # weekly 06-01 重切
        'R4_SCORE="$R4/results/stage1_formal/formal_weekly_r4_alpha8_risk8_factor.parquet"',
        "CANDIDATE_LABEL=r4_weekly_8x8",
        "BASELINE_SOURCE_LABEL=stage1_weekly_ensemble",
        'OUTPUT="$R4/results/weekly_r3_reuse_comparison_2026h1"',
        # long 树 vs R3 同名复用
        'R4_SCORE="$R4/results/stage2_huayuan/huayuan_long_ensemble/combined/formal_score.parquet"',
        'R3_SCORE="$R3_BASELINE_RESULTS/huayuan_long_ensemble/combined/formal_score.parquet"',
        "CANDIDATE_LABEL=r4_huayuan_long_8x8",
        "CANDIDATE_VARIANT=huayuan_long_ensemble",
        "BASELINE_SOURCE_LABEL=huayuan_long_ensemble_combined",
        'OUTPUT="$R4/results/stage2_tree_comparison/long"',
        # short 树 R4-only
        'R4_SCORE="$R4/results/stage2_huayuan/huayuan_short_ensemble/combined/formal_score.parquet"',
        "CANDIDATE_LABEL=r4_huayuan_short_8x8",
        "CANDIDATE_VARIANT=huayuan_short_ensemble",
        "VIEW=native_r4_only",
        'OUTPUT="$R4/results/stage2_tree_comparison/short"',
        # 公共契约
        "--modes monthly,weekly",
        "--required-years 2018-2026",
        "--require-identical-axis-mask",
        "--no-baseline",
        "--skip-existing",
        "--expected-executed-task-count",
        "--expected-reused-baseline-task-count",
        "--expected-comparison-input-count",
        "--expected-relative-pair-count",
        "--validate-only",
        "PROCESS_WORKERS=20",
        "TASK_WORKERS=2",
        "run_r4_compare_71b_ecs.lock",
        "EXPECTED=(2 2 4 2)",
        "EXPECTED=(2 0 2 0)",
        "run_r4_daily_intraday_h20.exitcode",
        "run_r4_daily_intraday_rtx5000.exitcode",
        "run_r4_postprocess_h20.exitcode",
        "aqh.abcm.r4.stage2_gate.v3",
        "'*.resume.pt'",
    ):
        assert fragment in source
    # short 树禁止任何 R3 复用参数
    short_block = source.split("short)")[1].split(";;")[0]
    assert "R3_SCORE=" in short_block
    assert "BASELINE_SOURCE_LABEL=" in short_block
    assert "-name 'stage2*'" not in source


def _write_backtest_files(
    directory: Path,
    *,
    params,
    dates: pd.DatetimeIndex,
    slope: float,
) -> pd.DataFrame:
    directory.mkdir(parents=True, exist_ok=True)
    long_nav = pd.DataFrame(
        {
            "long_nav": np.linspace(1.0, 1.0 + slope, len(dates)),
            "benchmark_nav": np.linspace(1.0, 1.01, len(dates)),
            "long_relative_nav": np.linspace(1.0, 1.02, len(dates)),
            "group_top_long_nav": np.linspace(1.0, 1.0 + slope, len(dates)),
            "group_top_benchmark_nav": np.linspace(1.0, 1.01, len(dates)),
            "group_top_relative_nav": np.linspace(1.0, 1.02, len(dates)),
        },
        index=dates,
    )
    (directory / "params.json").write_text(
        json.dumps(params.to_dict()),
        encoding="utf-8",
    )
    (directory / "warnings.json").write_text("[]", encoding="utf-8")
    pd.DataFrame(
        [{"long_cumulative_return": slope, "long_relative_return": 0.02}]
    ).to_parquet(directory / "summary.parquet")
    pd.DataFrame(
        [{"year": int(dates[0].year), "long_cumulative_return": slope, "long_relative_return": 0.02}]
    ).to_parquet(directory / "summary_by_year.parquet")
    pd.DataFrame(
        {number: np.linspace(1.0, 1.01 + number / 1000.0, len(dates)) for number in range(20)},
        index=dates,
    ).to_parquet(directory / "group_nav.parquet")
    long_nav.to_parquet(directory / "long_nav.parquet")
    pd.DataFrame(
        {"long_short_return": np.zeros(len(dates))},
        index=dates,
    ).to_parquet(directory / "long_short_returns.parquet")
    period = 20 if params.rebalance_mode == "month_end" else 5
    pd.DataFrame(
        {f"ic_{period}d": np.linspace(0.01, 0.03, len(dates))},
        index=dates,
    ).to_parquet(directory / "ic_series.parquet")
    pd.DataFrame(
        {"target_coverage": np.ones(len(dates))},
        index=dates,
    ).to_parquet(directory / "coverage.parquet")
    pd.DataFrame(
        {
            "long_drawdown": np.zeros(len(dates)),
            "benchmark_drawdown": np.zeros(len(dates)),
        },
        index=dates,
    ).to_parquet(directory / "drawdown.parquet")
    pd.DataFrame([{"group": "G20", "annualized_return": 0.1}]).to_parquet(
        directory / "group_summary.parquet"
    )
    pd.DataFrame(
        [{"long_method": "group_top", "annualized_return": 0.1, "relative_return": 0.02}]
    ).to_parquet(directory / "long_method_summary.parquet")
    return long_nav


def _build_reused_r3_fixture(
    tmp_path: Path,
    *,
    baseline_frame: pd.DataFrame,
    mask: pd.DataFrame,
    market_identity: dict[str, object],
) -> Path:
    root = tmp_path / "r3-results"
    score_path = root / "stage1" / "weekly" / "path_ensemble_score.parquet"
    _write_score(score_path, baseline_frame)
    source_spec = pairwise.shared.CandidateSpec(
        label="stage1_weekly_ensemble",
        family="stage1_path_ensemble",
        role="r3",
        paths=(score_path,),
        metadata={"path": "weekly", "n_seeds": 5},
    )
    source_score_sha = pairwise.shared.candidate_score_sha256(source_spec)
    inventory_path = pairwise.shared.atomic_write_json(
        {
            "schema_version": 2,
            "formal_backtest_labels": [source_spec.label],
            "candidates": [
                {
                    "label": source_spec.label,
                    "family": source_spec.family,
                    "role": source_spec.role,
                    "paths": [pairwise.shared._display_path(score_path)],
                    "metadata": dict(source_spec.metadata),
                    "score_sha256": source_score_sha,
                    "complete": True,
                    "missing_paths": [],
                }
            ],
        },
        root / "inventory.json",
    )
    mask_path = root / "masks" / "native" / f"{source_spec.label}.parquet"
    pairwise.shared.persist_mask(
        mask.astype(bool),
        mask_path,
        candidate_labels=[source_spec.label],
        view="native",
        provenance={
            "inventory_sha256": pairwise.shared.sha256_file(inventory_path),
            "candidate_score_sha256": {source_spec.label: source_score_sha},
        },
    )

    completed = []
    runtime = pairwise.shared.runtime_contract_identity()
    for mode in MODES:
        directory = root / "backtests" / "native" / mode / source_spec.label
        params = pairwise.shared.build_backtest_params(
            mode,
            start=mask.index.min(),
            end=mask.index.max(),
        )
        long_nav = _write_backtest_files(
            directory,
            params=params,
            dates=pd.DatetimeIndex(mask.index),
            slope=0.02,
        )
        run_identity = pairwise.shared.build_run_identity(
            candidate=source_spec,
            candidate_score_sha256_value=source_score_sha,
            mask=mask,
            params=params,
            market_identity=market_identity,
            runtime_identity=runtime,
        )
        marker = {
            "schema_version": 2,
            "view": "native",
            "mode": mode,
            "candidate": source_spec.label,
            "candidate_score_sha256": source_score_sha,
            "mask_sha256": pairwise.shared.frame_content_sha256(mask.astype(bool)),
            "benchmark_nav_sha256": pairwise.shared.series_content_sha256(
                pairwise.shared.benchmark_nav_series(long_nav)
            ),
            "start": pd.Timestamp(mask.index.min()).date().isoformat(),
            "end": pd.Timestamp(mask.index.max()).date().isoformat(),
            "params": params.to_dict(),
            "params_sha256": run_identity["params_sha256"],
            "runtime_contract_sha256": pairwise.shared.json_content_sha256(runtime),
            "market_identity_sha256": pairwise.shared.json_content_sha256(market_identity),
            "run_identity": run_identity,
            "run_identity_sha256": pairwise.shared.json_content_sha256(run_identity),
            "write_legacy": False,
        }
        pairwise.shared.atomic_write_json(marker, directory / "_SUCCESS.json")
        completed.append(marker)
    pairwise.shared.atomic_write_json(
        {
            "schema_version": 2,
            "expected_task_count": 2,
            "formal_backtest_labels": [source_spec.label],
            "completed_tasks": completed,
        },
        root / pairwise.shared.BACKTEST_MANIFEST_NAME,
    )
    return root


def test_r3_reuse_gate_is_read_only_and_matches_score_mask_p13_market(
    tmp_path: Path,
) -> None:
    candidate = _base_score()
    baseline = candidate * 10.0
    candidates = _candidate_specs(tmp_path, candidate, baseline)
    mask = candidate.notna()
    market_identity = {"synthetic_fixture": True}
    baseline_root = _build_reused_r3_fixture(
        tmp_path,
        baseline_frame=baseline,
        mask=mask,
        market_identity=market_identity,
    )
    source_files = sorted(path for path in baseline_root.rglob("*") if path.is_file())
    before = {path: pairwise._file_identity(path) for path in source_files}

    bundle = pairwise._validate_baseline_sources(
        baseline=candidates[1],
        baseline_results_root=baseline_root,
        source_label="stage1_weekly_ensemble",
        source_view="native",
        modes=MODES,
        mask=mask,
        market_identity=market_identity,
        end=None,
    )

    after = {path: pairwise._file_identity(path) for path in source_files}
    assert before == after
    assert set(bundle["sources"]) == set(MODES)
    assert bundle["score_reference"]["normalized_score_content_sha256"]
    assert all(item["view"] == "native" for item in bundle["sources"].values())


def test_r4_output_sanitizer_removes_market_reference_columns(tmp_path: Path) -> None:
    dates = pd.date_range("2018-01-02", periods=4, name="date")
    params = pairwise.build_r4_backtest_params(
        "weekly",
        start=dates.min(),
        end=dates.max(),
    )
    directory = tmp_path / "r4-task"
    _write_backtest_files(directory, params=params, dates=dates, slope=0.03)

    pairwise._sanitize_r4_outputs(directory, mode="weekly")

    for path in directory.glob("*.parquet"):
        columns = [str(column).lower() for column in pd.read_parquet(path).columns]
        assert not any(
            token in column
            for column in columns
            for token in ("benchmark", "relative", "excess")
        )
    identity = pairwise._driver_runtime_identity(
        view=VIEW,
        modes=MODES,
        require_identical_axis_mask=True,
        baseline_source_label="stage1_weekly_ensemble",
        baseline_source_view="native",
    )
    assert "equal_weight" not in json.dumps(identity, sort_keys=True).lower()


def test_no_baseline_specs_and_matrices_are_single_candidate(tmp_path: Path) -> None:
    specs = pairwise.candidate_specs(
        candidate_label="r4_huayuan_short_8x8",
        candidate_score=tmp_path / "r4.parquet",
        candidate_variant="huayuan_short_ensemble",
        candidate_alpha_dim=8,
        candidate_risk_dim=8,
    )
    assert len(specs) == 1
    assert specs[0].metadata["variant"] == "huayuan_short_ensemble"

    labels = [spec.label for spec in specs]
    executed = pairwise.expected_tasks(view=VIEW, modes=MODES, labels=labels)
    comparison = pairwise.expected_comparison_inputs(view=VIEW, modes=MODES, labels=labels)
    assert executed == (
        (VIEW, "monthly", "r4_huayuan_short_8x8"),
        (VIEW, "weekly", "r4_huayuan_short_8x8"),
    )
    assert comparison == executed


def test_no_baseline_cli_is_mutually_exclusive_with_baseline_args(tmp_path: Path) -> None:
    argv = [
        "--candidate-label",
        "r4_huayuan_short_8x8",
        "--candidate-score",
        str(tmp_path / "r4.parquet"),
        "--no-baseline",
        "--output-root",
        str(tmp_path / "out"),
    ]
    with pytest.raises(SystemExit, match="互斥"):
        pairwise.main([*argv, "--baseline-label", R3_LABEL])
    with pytest.raises(SystemExit, match="互斥"):
        pairwise.main([*argv, "--baseline-results-root", str(tmp_path / "r3-results")])


def test_baseline_cli_requires_baseline_paths(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="必须提供"):
        pairwise.main(
            [
                "--candidate-label",
                R4_LABEL,
                "--candidate-score",
                str(tmp_path / "r4.parquet"),
                "--output-root",
                str(tmp_path / "out"),
            ]
        )


def test_validate_score_single_identity_is_axis_only(tmp_path: Path) -> None:
    frame = _base_score()
    (spec,) = pairwise.candidate_specs(
        candidate_label="r4_huayuan_short_8x8",
        candidate_score=tmp_path / "r4.parquet",
    )
    _write_score(tmp_path / "r4.parquet", frame)

    scores, identity = pairwise.validate_score_single(
        spec,
        end=None,
        required_years=(2018,),
    )

    assert set(scores) == {"r4_huayuan_short_8x8"}
    assert identity["index_equal"] is True
    assert identity["baseline_shape"] is None
    assert identity["baseline_index_sha256"] is None
    assert identity["common_shape"] == [2, 2]
    assert identity["finite_mask_sha256"]

    with pytest.raises(RuntimeError, match="formal 年份不匹配"):
        pairwise.validate_score_single(spec, end=None, required_years=(2019,))


@pytest.mark.parametrize(
    ("source_label", "accepted"),
    [
        ("stage1_weekly_ensemble", True),
        ("stage1_daily_ensemble", True),
        ("stage1_intraday_ensemble", True),
        ("huayuan_long_ensemble_combined", True),
        ("huayuan_short_ensemble_combined", False),
        ("stage2_tree", False),
    ],
)
def test_baseline_source_allowlist(
    tmp_path: Path,
    source_label: str,
    accepted: bool,
) -> None:
    candidate = _base_score()
    baseline = candidate * 10.0
    candidates = _candidate_specs(tmp_path, candidate, baseline)
    mask = candidate.notna()
    kwargs = {
        "baseline": candidates[1],
        "baseline_results_root": tmp_path / "r3-results",
        "source_label": source_label,
        "source_view": "native",
        "modes": MODES,
        "mask": mask,
        "market_identity": {"synthetic_fixture": True},
        "end": None,
    }
    if accepted:
        with pytest.raises(RuntimeError, match="inventory"):
            pairwise._validate_baseline_sources(**kwargs)
    else:
        with pytest.raises(RuntimeError, match="只读复用源必须在"):
            pairwise._validate_baseline_sources(**kwargs)


def test_trim_aware_reuse_accepts_left_aligned_shorter_window(tmp_path: Path) -> None:
    dates = pd.DatetimeIndex(
        ["2018-01-02", "2018-01-03", "2018-01-04", "2018-01-05"], name="date"
    )
    source_mask = pd.DataFrame(
        True, index=dates, columns=["000001.XSHE", "600000.XSHG"]
    )
    baseline = pd.DataFrame(
        1.0, index=dates, columns=["000001.XSHE", "600000.XSHG"]
    )
    market_identity = {"synthetic_fixture": True}
    baseline_root = _build_reused_r3_fixture(
        tmp_path,
        baseline_frame=baseline,
        mask=source_mask,
        market_identity=market_identity,
    )
    pairwise_mask = source_mask.loc[:"2018-01-03"]
    (baseline_spec,) = pairwise.candidate_specs(
        candidate_label=R3_LABEL,
        candidate_score=tmp_path / "r3.parquet",
    )
    _write_score(tmp_path / "r3.parquet", baseline)

    bundle = pairwise._validate_baseline_sources(
        baseline=baseline_spec,
        baseline_results_root=baseline_root,
        source_label="stage1_weekly_ensemble",
        source_view="native",
        modes=MODES,
        mask=pairwise_mask,
        market_identity=market_identity,
        end=None,
    )

    for mode in MODES:
        assert bundle["data"][mode]["long_nav"].index.max() == pd.Timestamp("2018-01-03")
        assert len(bundle["data"][mode]["long_nav"]) == 2

    with pytest.raises(RuntimeError, match="左对齐前缀"):
        pairwise._validate_baseline_sources(
            baseline=baseline_spec,
            baseline_results_root=baseline_root,
            source_label="stage1_weekly_ensemble",
            source_view="native",
            modes=MODES,
            mask=source_mask.loc["2018-01-03":],
            market_identity=market_identity,
            end=None,
        )
