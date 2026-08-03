from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from factor.panyue.abcm_research.exploration import backtest_r3 as bt


def _panel(
    dates: pd.DatetimeIndex,
    symbols: list[str],
    value: float,
) -> pd.DataFrame:
    return pd.DataFrame(value, index=dates, columns=symbols, dtype=float)


def _market_data(
    dates: pd.DatetimeIndex,
    symbols: list[str],
) -> bt.MarketData:
    return bt.MarketData(
        close=_panel(dates, symbols, 10.0),
        adj_factor=_panel(dates, symbols, 1.0),
        all_market=_panel(dates, symbols, 1.0),
        tradeable=_panel(dates, symbols, 1.0),
        listed_days=_panel(dates, symbols, 500.0),
        st=_panel(dates, symbols, 0.0),
        suspended=_panel(dates, symbols, 0.0),
    )


def _fake_runner(calls: list[dict[str, object]]):
    def runner(
        score: pd.DataFrame,
        output_dir: Path,
        params: object,
        **kwargs: object,
    ) -> SimpleNamespace:
        calls.append(
            {
                "score": score.copy(),
                "params": params.to_dict(),
                "kwargs": kwargs,
            }
        )
        dates = pd.DatetimeIndex(score.index)
        long_nav = pd.DataFrame(
            {
                "long_nav": np.linspace(1.0, 1.03, len(dates)),
                "benchmark_nav": np.linspace(1.0, 1.015, len(dates)),
            },
            index=dates,
        )
        frames = {
            "summary.parquet": pd.DataFrame(
                [{"long_cumulative_return": 0.03, "benchmark_cumulative_return": 0.015}]
            ),
            "summary_by_year.parquet": pd.DataFrame(
                [{"year": int(dates[0].year), "long_cumulative_return": 0.03}]
            ),
            "group_nav.parquet": pd.DataFrame(
                {
                    f"group_{group}": [1.0]
                    for group in range(int(params.n_groups))
                },
                index=dates[:1],
            ),
            "long_nav.parquet": long_nav,
            "long_short_returns.parquet": pd.DataFrame(
                {"long_short_return": np.zeros(len(dates))}, index=dates
            ),
            "ic_series.parquet": pd.DataFrame({"ic": np.zeros(len(dates))}, index=dates),
            "coverage.parquet": pd.DataFrame(
                {"target_coverage": np.ones(len(dates))}, index=dates
            ),
            "drawdown.parquet": pd.DataFrame(
                {"long_drawdown": np.zeros(len(dates))}, index=dates
            ),
            "group_summary.parquet": pd.DataFrame([{"group": 1, "return": 0.03}]),
            "long_method_summary.parquet": pd.DataFrame(
                [{"method": "group_top", "return": 0.03}]
            ),
        }
        for name, frame in frames.items():
            frame.to_parquet(output_dir / name)
        (output_dir / "params.json").write_text(
            json.dumps(params.to_dict()), encoding="utf-8"
        )
        (output_dir / "warnings.json").write_text("[]", encoding="utf-8")
        return SimpleNamespace(long_nav=long_nav)

    return runner


def _candidate(
    label: str,
    path: Path,
    dates: pd.DatetimeIndex,
    symbols: list[str],
    *,
    value: float,
) -> bt.CandidateSpec:
    _panel(dates, symbols, value).to_parquet(path)
    return bt.CandidateSpec(
        label=label,
        family="test",
        role="baseline" if label in bt.BASELINE_LABELS else "r3",
        paths=(path,),
    )


def test_fair_mask_is_cellwise_finite_and_p13_market_filtered() -> None:
    dates = pd.date_range("2024-01-02", periods=3, freq="B", name="date")
    symbols = [f"{number:06d}.XSHE" for number in range(40)]
    score_a = _panel(dates, symbols, 1.0)
    score_b = _panel(dates, symbols, 2.0)
    all_market = _panel(dates, symbols, 1.0)
    listed_days = _panel(dates, symbols, 500.0)
    st = _panel(dates, symbols, 0.0)
    suspended = _panel(dates, symbols, 0.0)
    tradeable = _panel(dates, symbols, 1.0)

    # 第一天逐项命中七种过滤，剩 33 只，仍可评价。
    score_a.loc[dates[0], symbols[0]] = np.inf
    score_b.loc[dates[0], symbols[1]] = np.nan
    all_market.loc[dates[0], symbols[2]] = 0.0
    listed_days.loc[dates[0], symbols[3]] = 364.0
    st.loc[dates[0], symbols[4]] = 1.0
    suspended.loc[dates[0], symbols[5]] = 1.0
    tradeable.loc[dates[0], symbols[6]] = 0.0

    # 第二天只剩 29 只，整日必须清空；第三天稀疏状态 NaN 表示非 ST。
    tradeable.loc[dates[1], symbols[:11]] = 0.0
    st.loc[dates[2], symbols[0]] = np.nan

    mask = bt.build_fair_mask(
        {"a": score_a, "b": score_b},
        all_market,
        listed_days,
        st,
        suspended,
        tradeable,
    )

    assert all(pd.api.types.is_bool_dtype(dtype) for dtype in mask.dtypes)
    assert int(mask.loc[dates[0]].sum()) == 33
    assert not mask.loc[dates[0], symbols[:7]].any()
    assert not mask.loc[dates[1]].any()
    assert int(mask.loc[dates[2]].sum()) == 40


def test_fair_mask_uses_score_and_dense_market_axis_intersection() -> None:
    dates = pd.date_range("2024-02-01", periods=4, freq="B", name="date")
    score_a = _panel(dates[:3], ["A", "B", "C"], 1.0)
    score_b = _panel(dates[1:], ["B", "C", "D"], 1.0)
    all_market = _panel(dates[:3], ["B", "C", "E"], 1.0)
    listed_days = _panel(dates[1:], ["A", "B", "C"], 500.0)
    tradeable = _panel(dates[1:], ["B", "C", "F"], 1.0)

    # ST/停牌是稀疏状态表，其稀疏轴不能截断评价轴。
    sparse_st = pd.DataFrame(0.0, index=[dates[0]], columns=["X"])
    sparse_suspended = pd.DataFrame(0.0, index=[dates[3]], columns=["Y"])
    mask = bt.build_fair_mask(
        {"a": score_a, "b": score_b},
        all_market,
        listed_days,
        sparse_st,
        sparse_suspended,
        tradeable,
        min_stocks=1,
    )

    assert mask.index.equals(pd.DatetimeIndex(dates[1:3], name="date"))
    assert list(mask.columns) == ["B", "C"]
    assert mask.to_numpy().all()


def test_normalize_score_supports_yyyymmdd_and_wind_symbols() -> None:
    frame = pd.DataFrame(
        [[1.0, 2.0], [3.0, 4.0]],
        index=pd.Index([20180102, 20180103], name="trade_dt"),
        columns=["000001.SZ", "600000.SH"],
    )
    normalized = bt.normalize_score_frame(frame)
    assert normalized.index.tolist() == [pd.Timestamp("2018-01-02"), pd.Timestamp("2018-01-03")]
    assert list(normalized.columns) == ["000001.XSHE", "600000.XSHG"]


@pytest.mark.parametrize(
    ("mode", "rebalance_mode", "period"),
    [("monthly", "month_end", 20), ("weekly", "week_end", 5)],
)
def test_backtest_params_are_current_p13_contract(
    mode: str,
    rebalance_mode: str,
    period: int,
) -> None:
    params = bt.build_backtest_params(
        mode,
        start="2018-01-01",
        end="2026-06-24",
    )
    assert params.rebalance_mode == rebalance_mode
    assert params.rebalance_period == period
    assert params.benchmark == "equal_weight"
    assert params.n_groups == 20
    assert params.entry_lag == 1
    assert params.direction == "high"
    assert params.standardize == "rank_pct"
    assert params.winsorize_sigma is None
    assert params.fuzzy_rebalance_start is False
    assert params.min_listing_days == 365
    assert params.exclude_st is True
    assert params.exclude_suspended is True
    assert params.exclude_untradeable is True
    assert params.long_methods == ("group_top",)
    assert params.write_processed_score is False
    assert params.close_field == bt.CLOSE_FIELD
    assert params.adj_factor_field == bt.ADJ_FACTOR_FIELD
    assert params.tradeable_field == bt.ALL_MARKET_FIELD


def test_shared_benchmark_hash_gate_accepts_one_identity_and_rejects_drift() -> None:
    assert bt.verify_shared_benchmark_hash({"a": "same", "b": "same"}) == "same"
    with pytest.raises(RuntimeError, match="benchmark NAV SHA 不一致"):
        bt.verify_shared_benchmark_hash({"a": "sha-a", "b": "sha-b"})


def test_dynamic_intervals_split_three_party_and_r3_v3_long() -> None:
    ranges = {
        "stage1_weekly_seed_990203": ("2018-01-01", "2026-06-24"),
        "server_single_tree_combined": ("2019-01-01", "2025-12-31"),
        "v3": ("2017-12-29", "2026-06-24"),
        "r2_weekly": ("2018-01-01", "2024-12-31"),
    }
    intervals = bt.dynamic_comparison_intervals(ranges)
    primary = intervals["primary_three_party"]
    long_interval = intervals["r3_v3_long"]
    assert primary["start"] == pd.Timestamp("2019-01-01")
    assert primary["end"] == pd.Timestamp("2024-12-31")
    assert long_interval["start"] == pd.Timestamp("2019-01-01")
    assert long_interval["end"] == pd.Timestamp("2025-12-31")
    assert "r2_weekly" not in long_interval["candidates"]
    assert "stage1_weekly_seed_990203" not in primary["candidates"]
    assert "stage1_weekly_seed_990203" not in long_interval["candidates"]


def test_expected_candidate_labels_cover_all_28_semantic_candidates() -> None:
    labels = bt.expected_candidate_labels()
    assert len(labels) == 28
    assert len(set(labels)) == 28
    assert sum(label.startswith("stage1_") and "_seed_" in label for label in labels) == 15
    assert sum(label.endswith("_ensemble") and label.startswith("stage1_") for label in labels) == 3
    assert "server_single_tree_combined" in labels
    assert "huayuan_long_ensemble_combined" in labels
    assert sum(label.endswith("_diagnostic") for label in labels) == 6
    assert labels[-2:] == ("v3", "r2_weekly")


def test_formal_core_labels_and_task_matrix_are_exact_7_40_50() -> None:
    formal = bt.formal_backtest_candidate_labels()
    assert formal == bt.FORMAL_BACKTEST_CANDIDATE_LABELS
    assert formal == (
        "stage1_weekly_ensemble",
        "stage1_daily_ensemble",
        "stage1_intraday_ensemble",
        "server_single_tree_combined",
        "huayuan_long_ensemble_combined",
        "v3",
        "r2_weekly",
    )
    assert len(formal) == 7
    assert set(formal) < set(bt.EXPECTED_CANDIDATE_LABELS)

    views = (bt.NATIVE_VIEW, bt.FAIR_ALL_VIEW, bt.FAIR_LONG_VIEW)
    tasks = bt.expected_backtest_tasks(
        formal,
        requested_views=views,
        modes=bt.BACKTEST_MODES,
    )
    assert len(tasks) == 40
    assert len(set(tasks)) == 40
    assert sum(task[0] == bt.NATIVE_VIEW for task in tasks) == 14
    assert sum(task[0] == bt.FAIR_ALL_VIEW for task in tasks) == 14
    assert sum(task[0] == bt.FAIR_LONG_VIEW for task in tasks) == 12
    assert not any(
        view == bt.FAIR_LONG_VIEW and candidate == "r2_weekly"
        for view, _mode, candidate in tasks
    )

    pairs = bt.expected_relative_comparison_pairs(
        formal,
        requested_views=views,
        modes=bt.BACKTEST_MODES,
    )
    assert len(pairs) == 50
    assert len(set(pairs)) == 50
    assert sum(pair[0] == bt.NATIVE_VIEW for pair in pairs) == 20
    assert sum(pair[0] == bt.FAIR_ALL_VIEW for pair in pairs) == 20
    assert sum(pair[0] == bt.FAIR_LONG_VIEW for pair in pairs) == 10

    with pytest.raises(ValueError, match="diagnostic"):
        bt.expected_backtest_tasks(
            (*formal, "stage1_weekly_seed_42"),
            requested_views=views,
            modes=bt.BACKTEST_MODES,
        )


def test_postprocess_manifest_accepts_parts_and_semantic_tree_fields(tmp_path: Path) -> None:
    server = tmp_path / "server_weekly.parquet"
    huayuan_a = tmp_path / "huayuan_a.parquet"
    huayuan_b = tmp_path / "huayuan_b.parquet"
    for path in (server, huayuan_a, huayuan_b):
        path.touch()
    manifest = tmp_path / "scores.json"
    manifest.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "tree_variant": "server_single_tree",
                        "path_name": "weekly",
                        "score_path": server.name,
                    },
                    {
                        "label": "huayuan_long_ensemble_combined",
                        "parts": [huayuan_a.name, huayuan_b.name],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    specs = bt._manifest_candidate_specs(manifest)
    assert set(specs) == {
        "server_single_tree_weekly_diagnostic",
        "huayuan_long_ensemble_combined",
    }
    assert specs["huayuan_long_ensemble_combined"].paths == (huayuan_a, huayuan_b)


def test_default_discovery_matches_real_postprocess_directory_layout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result_root = tmp_path / "rounds/r3/results/source_tree_compare_v3_r2"
    v3_path = tmp_path / ".data/factor/result/other/remote_hy_scores_v3/score.parquet"
    r2_path = tmp_path / "rounds/r2/results/stage2_tree_subset/formal_weekly_r2_faithful_factor.parquet"

    def touch(path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    for path_name in bt.PATH_VARIANTS:
        for seed in bt.SEEDS:
            touch(result_root / "stage1" / path_name / f"seed_{seed}_score.parquet")
        touch(result_root / "stage1" / path_name / "path_ensemble_score.parquet")
    for tree_mode in bt.TREE_VARIANTS:
        for candidate in ("combined", *bt.PATH_VARIANTS):
            touch(result_root / tree_mode / candidate / "formal_score.parquet")
    touch(v3_path)
    touch(r2_path)

    monkeypatch.setattr(bt, "OUTPUT_ROOT", result_root)
    monkeypatch.setattr(bt, "V3_CANONICAL", v3_path)
    monkeypatch.setattr(bt, "R2_CANONICAL", r2_path)

    candidates = bt.discover_candidates()
    by_label = {candidate.label: candidate for candidate in candidates}
    assert tuple(by_label) == bt.EXPECTED_CANDIDATE_LABELS
    assert len(by_label) == 28
    assert by_label["server_single_tree_combined"].paths == (
        result_root / "server_single_tree/combined/formal_score.parquet",
    )
    assert by_label["huayuan_long_ensemble_intraday_diagnostic"].paths == (
        result_root / "huayuan_long_ensemble/intraday/formal_score.parquet",
    )
    assert bt.validate_candidate_inventory(candidates, allow_partial=False)["complete"]


def test_actual_postprocess_manifests_without_top_level_score_path_are_parsed(
    tmp_path: Path,
) -> None:
    stage1_root = tmp_path / "stage1"
    seed_score = stage1_root / "weekly/seed_42_score.parquet"
    ensemble_score = stage1_root / "weekly/path_ensemble_score.parquet"
    seed_score.parent.mkdir(parents=True)
    seed_score.touch()
    ensemble_score.touch()
    stage1_manifest = stage1_root / "manifest.json"
    stage1_manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "outputs": {
                    "weekly": {
                        "seeds": {
                            "42": {"path": str(seed_score), "sha256": "seed-sha"}
                        },
                        "ensemble": {
                            "path": str(ensemble_score),
                            "sha256": "ensemble-sha",
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    stage1_specs = bt._manifest_candidate_specs(stage1_manifest)
    assert stage1_specs["stage1_weekly_seed_42"].paths == (seed_score,)
    assert stage1_specs["stage1_weekly_ensemble"].paths == (ensemble_score,)

    tree_root = tmp_path / "huayuan_long_ensemble/combined"
    formal_score = tree_root / "formal_score.parquet"
    tree_root.mkdir(parents=True)
    formal_score.touch()
    tree_manifest = tree_root / "manifest.json"
    tree_manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "mode": "huayuan_long_ensemble",
                "candidate": "combined",
                "years": list(range(2018, 2027)),
                "formal_score_sha256": "formal-sha",
            }
        ),
        encoding="utf-8",
    )
    tree_specs = bt._manifest_candidate_specs(tree_manifest)
    assert tree_specs["huayuan_long_ensemble_combined"].paths == (formal_score,)


def test_backtest_manifest_does_not_overwrite_postprocess_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_labels = ("server_single_tree_combined", "v3")
    monkeypatch.setattr(bt, "EXPECTED_CANDIDATE_LABELS", expected_labels)
    postprocess_manifest = tmp_path / bt.POSTPROCESS_MANIFEST_NAME
    postprocess_manifest.write_text('{"owner":"postprocess"}', encoding="utf-8")
    original = postprocess_manifest.read_bytes()
    dates = pd.date_range("2024-01-02", periods=4, name="date")
    symbols = [f"{number:06d}.XSHE" for number in range(40)]
    market = _market_data(dates, symbols)
    candidates = [
        _candidate(label, tmp_path / f"{label}.parquet", dates, symbols, value=idx + 1.0)
        for idx, label in enumerate(expected_labels)
    ]
    status = bt.validate_candidate_inventory(candidates, allow_partial=False)
    bt.write_inventory(candidates, status, output_root=tmp_path)
    bt.prepare_masks(candidates, market, end=None, output_root=tmp_path)
    fair_mask = pd.read_parquet(
        tmp_path / "masks" / f"{bt.FAIR_ALL_VIEW}.parquet"
    ).astype(bool)
    calls: list[dict[str, object]] = []
    runner = _fake_runner(calls)
    for candidate in candidates:
        bt.run_backtest_task(
            candidate,
            view=bt.FAIR_ALL_VIEW,
            mode="monthly",
            mask=fair_mask,
            market=market,
            end=None,
            output_root=tmp_path,
            runner=runner,
        )

    manifest = bt.aggregate_results(
        output_root=tmp_path,
        requested_views=(bt.FAIR_ALL_VIEW,),
        modes=("monthly",),
        end=None,
    )
    assert postprocess_manifest.read_bytes() == original
    assert (tmp_path / bt.BACKTEST_MANIFEST_NAME).exists()
    assert not (tmp_path / "manifest.json").exists()
    assert manifest["schema_version"] == 2
    gate = manifest["benchmark_gates"][f"{bt.FAIR_ALL_VIEW}/monthly"]
    assert gate["expected_candidates"] == list(expected_labels)
    assert set(gate["candidate_hashes"]) == set(expected_labels)


def test_parallel_task_scheduler_uses_one_shared_executor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_labels = ("server_single_tree_combined", "v3", "r2_weekly")
    monkeypatch.setattr(bt, "EXPECTED_CANDIDATE_LABELS", expected_labels)
    dates = pd.date_range("2024-01-02", periods=4, name="date")
    symbols = [f"{number:06d}.XSHE" for number in range(40)]
    market = _market_data(dates, symbols)
    candidates = [
        _candidate(label, tmp_path / f"{label}.parquet", dates, symbols, value=idx + 1.0)
        for idx, label in enumerate(expected_labels)
    ]
    status = bt.validate_candidate_inventory(candidates, allow_partial=False)
    bt.write_inventory(candidates, status, output_root=tmp_path)
    bt.prepare_masks(candidates, market, end=None, output_root=tmp_path)
    calls: list[dict[str, object]] = []

    payload = bt.run_backtests(
        candidates,
        market,
        end=None,
        output_root=tmp_path,
        matrix_root=tmp_path / "matrix",
        skip_existing=False,
        max_workers=2,
        task_workers=2,
        runner=_fake_runner(calls),
    )

    # native/fair_all: 3 candidates × 2 modes each; fair_long excludes r2.
    assert len(payload["markers"]) == 16
    assert len(calls) == 16
    executors = {id(call["kwargs"]["executor"]) for call in calls}
    assert len(executors) == 1
    benchmark_caches = {
        id(call["kwargs"]["equal_weight_cache"]) for call in calls
    }
    assert len(benchmark_caches) == 1
    assert list(payload["benchmark_gates"]) == [
        f"{bt.FAIR_ALL_VIEW}/monthly",
        f"{bt.FAIR_ALL_VIEW}/weekly",
        f"{bt.FAIR_LONG_VIEW}/monthly",
        f"{bt.FAIR_LONG_VIEW}/weekly",
    ]


def test_core40_keeps_28_inventory_but_only_runs_and_aggregates_formal_core(
    tmp_path: Path,
) -> None:
    dates = pd.date_range("2024-01-02", periods=4, name="date")
    symbols = [f"{number:06d}.XSHE" for number in range(40)]
    market = _market_data(dates, symbols)
    candidates = [
        _candidate(
            label,
            tmp_path / f"{label}.parquet",
            dates,
            symbols,
            value=float(position + 1),
        )
        for position, label in enumerate(bt.EXPECTED_CANDIDATE_LABELS)
    ]

    # Diagnostic 故意全 NaN；它应留在 inventory/lineage，但不得收窄
    # core fair mask，也不得生成 native/20-group 回测。
    diagnostic = next(
        candidate
        for candidate in candidates
        if candidate.label == "stage1_weekly_seed_990203"
    )
    _panel(dates, symbols, np.nan).to_parquet(diagnostic.paths[0])

    status = bt.validate_candidate_inventory(candidates, allow_partial=False)
    inventory = bt.write_inventory(candidates, status, output_root=tmp_path)
    assert len(inventory["expected_labels"]) == 28
    assert inventory["formal_backtest_labels"] == list(
        bt.FORMAL_BACKTEST_CANDIDATE_LABELS
    )

    masks = bt.prepare_masks(candidates, market, end=None, output_root=tmp_path)
    fair_all = pd.read_parquet(
        tmp_path / "masks" / f"{bt.FAIR_ALL_VIEW}.parquet"
    ).astype(bool)
    assert fair_all.to_numpy().all()
    assert masks[bt.FAIR_ALL_VIEW]["candidate_labels"] == list(
        bt.FORMAL_BACKTEST_CANDIDATE_LABELS
    )
    assert masks[bt.FAIR_LONG_VIEW]["candidate_labels"] == [
        label
        for label in bt.FORMAL_BACKTEST_CANDIDATE_LABELS
        if label != "r2_weekly"
    ]
    native_masks = sorted(
        path.stem for path in (tmp_path / "masks" / bt.NATIVE_VIEW).glob("*.parquet")
    )
    assert native_masks == sorted(bt.FORMAL_BACKTEST_CANDIDATE_LABELS)
    assert diagnostic.label not in native_masks

    calls: list[dict[str, object]] = []
    run_manifest = bt.run_backtests(
        candidates,
        market,
        end=None,
        output_root=tmp_path,
        matrix_root=tmp_path / "matrix",
        skip_existing=False,
        max_workers=None,
        task_workers=1,
        runner=_fake_runner(calls),
    )
    assert run_manifest["formal_backtest_labels"] == list(
        bt.FORMAL_BACKTEST_CANDIDATE_LABELS
    )
    assert len(run_manifest["expected_tasks"]) == 40
    assert len(run_manifest["markers"]) == 40
    assert len(calls) == 40
    assert not any(marker["candidate"] == diagnostic.label for marker in run_manifest["markers"])

    final_manifest = bt.aggregate_results(output_root=tmp_path, end=None)
    assert len(final_manifest["completed_tasks"]) == 40
    policy = final_manifest["comparison_policy"]
    assert policy["formal_backtest_labels"] == list(
        bt.FORMAL_BACKTEST_CANDIDATE_LABELS
    )
    assert policy["expected_task_count"] == 40
    assert policy["expected_relative_pair_count"] == 50
    assert len(final_manifest["benchmark_gates"]) == 4
    for key, gate in final_manifest["benchmark_gates"].items():
        expected = 6 if key.startswith(f"{bt.FAIR_LONG_VIEW}/") else 7
        assert len(gate["expected_candidates"]) == expected
        assert len(gate["candidate_hashes"]) == expected
    assert pd.read_parquet(tmp_path / "summary.parquet").shape[0] == 40
    paired_ci = pd.read_parquet(tmp_path / "paired_daily_return_ci.parquet")
    assert paired_ci.shape[0] == 50
    assert paired_ci[["view", "mode", "candidate", "baseline"]].drop_duplicates().shape[0] == 50

    active_diagnostic_marker = (
        tmp_path
        / "backtests"
        / bt.FAIR_ALL_VIEW
        / "monthly"
        / diagnostic.label
        / "_SUCCESS.json"
    )
    active_diagnostic_marker.parent.mkdir(parents=True)
    active_diagnostic_marker.write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="回测任务矩阵不完整"):
        bt.aggregate_results(output_root=tmp_path, end=None)


def test_persisted_mask_has_content_and_file_sha(tmp_path: Path) -> None:
    dates = pd.date_range("2024-03-01", periods=2, name="date")
    mask = pd.DataFrame(
        [[True, False], [True, True]],
        index=dates,
        columns=["A", "B"],
    )
    path = tmp_path / "fair.parquet"
    metadata = bt.persist_mask(mask, path, candidate_labels=["a", "b"], view="fair")
    disk = pd.read_parquet(path).astype(bool)
    sidecar = json.loads(path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert disk.equals(mask)
    assert metadata["mask_sha256"] == bt.frame_content_sha256(mask)
    assert sidecar["parquet_sha256"] == bt.sha256_file(path)
    assert not list(tmp_path.glob("*.tmp-*"))


def test_paired_ci_is_descriptive_without_threshold_label() -> None:
    dates = pd.date_range("2024-01-01", periods=5)
    candidate = pd.Series([1.0, 1.01, 1.02, 1.01, 1.04], index=dates)
    baseline = pd.Series([1.0, 1.00, 1.01, 1.01, 1.02], index=dates)
    result = bt.paired_daily_return_ci(candidate, baseline)
    assert result["n"] == 4
    assert {"ci95_lower", "ci95_upper", "mean_daily_return_diff"} <= set(result)
    assert result["method"] == "descriptive_iid_normal_95"
    assert result["descriptive_only"] is True
    assert result["strict_inference"] is False
    assert "autocorrelation not adjusted" in result["assumption"]
    assert not ({"win", "verdict", "pass"} & set(result))


def test_skip_existing_invalidates_when_score_values_change_but_finite_mask_does_not(
    tmp_path: Path,
) -> None:
    dates = pd.date_range("2024-01-02", periods=4, name="date")
    symbols = [f"{number:06d}.XSHE" for number in range(40)]
    score_path = tmp_path / "candidate.parquet"
    candidate = _candidate(
        "server_single_tree_combined",
        score_path,
        dates,
        symbols,
        value=1.0,
    )
    market = _market_data(dates, symbols)
    mask = pd.DataFrame(True, index=dates, columns=symbols, dtype=bool)
    calls: list[dict[str, object]] = []
    runner = _fake_runner(calls)

    first = bt.run_backtest_task(
        candidate,
        view=bt.FAIR_ALL_VIEW,
        mode="monthly",
        mask=mask,
        market=market,
        end=None,
        output_root=tmp_path,
        skip_existing=False,
        runner=runner,
    )
    # finite pattern 完全不变，只有数值变化；旧 marker 仍必须失效。
    _panel(dates, symbols, 2.0).to_parquet(score_path)
    second = bt.run_backtest_task(
        candidate,
        view=bt.FAIR_ALL_VIEW,
        mode="monthly",
        mask=mask,
        market=market,
        end=None,
        output_root=tmp_path,
        skip_existing=True,
        runner=runner,
    )

    assert len(calls) == 2
    assert first["mask_sha256"] == second["mask_sha256"]
    assert first["candidate_score_sha256"] != second["candidate_score_sha256"]
    assert first["run_identity_sha256"] != second["run_identity_sha256"]


def test_skip_existing_rejects_pre_core40_backtest_code_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dates = pd.date_range("2024-01-02", periods=4, name="date")
    symbols = [f"{number:06d}.XSHE" for number in range(40)]
    candidate = _candidate(
        "server_single_tree_combined",
        tmp_path / "candidate.parquet",
        dates,
        symbols,
        value=1.0,
    )
    market = _market_data(dates, symbols)
    mask = pd.DataFrame(True, index=dates, columns=symbols, dtype=bool)
    calls: list[dict[str, object]] = []
    runner = _fake_runner(calls)
    current = bt.runtime_contract_identity()
    state = {"backtest_r3_sha": "a" * 64}

    def runtime_identity() -> dict[str, object]:
        return {
            **current,
            "code_sha256": {
                **current["code_sha256"],
                "backtest_r3": state["backtest_r3_sha"],
            },
        }

    monkeypatch.setattr(bt, "runtime_contract_identity", runtime_identity)
    first = bt.run_backtest_task(
        candidate,
        view=bt.FAIR_ALL_VIEW,
        mode="monthly",
        mask=mask,
        market=market,
        end=None,
        output_root=tmp_path,
        runner=runner,
    )
    state["backtest_r3_sha"] = "b" * 64
    second = bt.run_backtest_task(
        candidate,
        view=bt.FAIR_ALL_VIEW,
        mode="monthly",
        mask=mask,
        market=market,
        end=None,
        output_root=tmp_path,
        skip_existing=True,
        runner=runner,
    )

    assert len(calls) == 2
    assert first["run_identity_sha256"] != second["run_identity_sha256"]


def test_aggregate_rejects_partial_task_matrix_and_ignores_hidden_tmp_markers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_labels = ("server_single_tree_combined", "v3")
    monkeypatch.setattr(bt, "EXPECTED_CANDIDATE_LABELS", expected_labels)
    dates = pd.date_range("2024-01-02", periods=2, name="date")
    symbols = ["000001.XSHE"]
    candidates = [
        _candidate(label, tmp_path / f"{label}.parquet", dates, symbols, value=idx + 1.0)
        for idx, label in enumerate(expected_labels)
    ]
    bt.write_inventory(
        candidates,
        bt.validate_candidate_inventory(candidates, allow_partial=False),
        output_root=tmp_path,
    )
    real_marker = (
        tmp_path
        / "backtests"
        / bt.FAIR_ALL_VIEW
        / "monthly"
        / expected_labels[0]
        / "_SUCCESS.json"
    )
    real_marker.parent.mkdir(parents=True)
    real_marker.write_text("{}", encoding="utf-8")
    hidden_marker = (
        tmp_path
        / "backtests"
        / bt.FAIR_ALL_VIEW
        / "monthly"
        / f".{expected_labels[1]}.tmp-dead"
        / "_SUCCESS.json"
    )
    hidden_marker.parent.mkdir(parents=True)
    hidden_marker.write_text("{}", encoding="utf-8")

    with pytest.raises(RuntimeError, match="回测任务矩阵不完整"):
        bt.aggregate_results(
            output_root=tmp_path,
            requested_views=(bt.FAIR_ALL_VIEW,),
            modes=("monthly",),
            end=None,
        )


def test_mask_reuse_validates_scope_score_end_inventory_and_file_sha(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    label = "server_single_tree_combined"
    monkeypatch.setattr(bt, "EXPECTED_CANDIDATE_LABELS", (label,))
    dates = pd.date_range("2024-01-02", periods=3, name="date")
    symbols = [f"{number:06d}.XSHE" for number in range(40)]
    candidate = _candidate(
        label,
        tmp_path / "candidate.parquet",
        dates,
        symbols,
        value=1.0,
    )
    candidates = [candidate]
    bt.write_inventory(
        candidates,
        bt.validate_candidate_inventory(candidates, allow_partial=False),
        output_root=tmp_path,
    )
    market = _market_data(dates, symbols)
    bt.prepare_masks(candidates, market, end=dates[-1], output_root=tmp_path)
    inventory = bt.validate_inventory_file(
        output_root=tmp_path,
        expected_candidates=candidates,
        require_complete=False,
    )
    mask_path = tmp_path / "masks" / f"{bt.FAIR_ALL_VIEW}.parquet"

    loaded = bt._load_validated_mask(
        mask_path,
        view=bt.FAIR_ALL_VIEW,
        candidate_labels=[label],
        inventory=inventory,
        end=dates[-1],
    )
    assert loaded.to_numpy().all()

    with pytest.raises(RuntimeError, match="mask provenance 漂移"):
        bt._load_validated_mask(
            mask_path,
            view=bt.FAIR_ALL_VIEW,
            candidate_labels=[],
            inventory=inventory,
            end=dates[-1],
        )

    score_drift = dict(inventory)
    score_drift["score_sha256"] = {label: "different-score-sha"}
    with pytest.raises(RuntimeError, match="candidate_score_sha256"):
        bt._load_validated_mask(
            mask_path,
            view=bt.FAIR_ALL_VIEW,
            candidate_labels=[label],
            inventory=score_drift,
            end=dates[-1],
        )

    inventory_drift = dict(inventory)
    inventory_drift["inventory_sha256"] = "different-inventory-sha"
    with pytest.raises(RuntimeError, match="inventory_sha256"):
        bt._load_validated_mask(
            mask_path,
            view=bt.FAIR_ALL_VIEW,
            candidate_labels=[label],
            inventory=inventory_drift,
            end=dates[-1],
        )

    with pytest.raises(RuntimeError, match="requested_end"):
        bt._load_validated_mask(
            mask_path,
            view=bt.FAIR_ALL_VIEW,
            candidate_labels=[label],
            inventory=inventory,
            end=dates[-2],
        )

    bt.atomic_write_parquet(~loaded, mask_path)
    with pytest.raises(RuntimeError, match="parquet_sha256"):
        bt._load_validated_mask(
            mask_path,
            view=bt.FAIR_ALL_VIEW,
            candidate_labels=[label],
            inventory=inventory,
            end=dates[-1],
        )


def test_comparison_interval_uses_active_mask_not_raw_score_boundaries() -> None:
    dates = pd.date_range("2024-01-02", periods=4, name="date")
    symbols = [f"{number:06d}.XSHE" for number in range(40)]
    mask = pd.DataFrame(False, index=dates, columns=symbols, dtype=bool)
    mask.loc[dates[1:3], :] = True
    intervals = bt.mask_comparison_intervals(
        mask,
        None,
        all_candidate_labels=["r3", "v3", "r2_weekly"],
        long_candidate_labels=["r3", "v3"],
    )
    primary = intervals["primary_three_party"]
    assert primary["start"] == dates[1].date().isoformat()
    assert primary["end"] == dates[2].date().isoformat()
    assert primary["source"] == "persisted_mask_active_dates"


def test_r3_prepublication_dates_are_rejected_before_clip_but_v3_is_allowed(
    tmp_path: Path,
) -> None:
    dates = pd.DatetimeIndex(["2017-12-29", "2018-01-02"], name="date")
    path = tmp_path / "score.parquet"
    pd.DataFrame({"000001.XSHE": [1.0, 2.0]}, index=dates).to_parquet(path)
    r3 = bt.CandidateSpec(
        label="server_single_tree_combined",
        family="test",
        role="r3",
        paths=(path,),
    )
    with pytest.raises(RuntimeError, match="正式边界前日期"):
        bt.load_candidate_score(r3)

    v3 = bt.CandidateSpec(
        label="v3",
        family="test",
        role="baseline",
        paths=(path,),
    )
    loaded = bt.load_candidate_score(v3)
    assert loaded.index.tolist() == [pd.Timestamp("2018-01-02")]


def test_fair_mask_excludes_nonfinite_close_or_adj_and_keeps_shared_ew_sha(
    tmp_path: Path,
) -> None:
    dates = pd.date_range("2024-01-02", periods=4, name="date")
    symbols = [f"{number:06d}.XSHE" for number in range(40)]
    close = _panel(dates, symbols, 10.0)
    adj_factor = _panel(dates, symbols, 1.0)
    all_market = _panel(dates, symbols, 1.0)
    close.loc[dates[0], symbols[0]] = np.nan
    adj_factor.loc[dates[0], symbols[1]] = np.inf
    tradeable = bt.derive_tradeable_panel(all_market, close, adj_factor)
    market = bt.MarketData(
        close=close,
        adj_factor=adj_factor,
        all_market=all_market,
        tradeable=tradeable,
        listed_days=_panel(dates, symbols, 500.0),
        st=_panel(dates, symbols, 0.0),
        suspended=_panel(dates, symbols, 0.0),
    )
    score_a = _panel(dates, symbols, 1.0)
    score_b = _panel(dates, symbols, 2.0)
    fair = bt.build_fair_mask(
        {"a": score_a, "b": score_b},
        market.all_market,
        market.listed_days,
        market.st,
        market.suspended,
        market.tradeable,
    )

    assert not fair.loc[dates[0], symbols[0]]
    assert not fair.loc[dates[0], symbols[1]]
    assert int(fair.loc[dates[0]].sum()) == 38
    assert fair.loc[dates[1:]].to_numpy().all()

    candidates = [
        _candidate(
            label,
            tmp_path / f"{label}.parquet",
            dates,
            symbols,
            value=float(idx + 1),
        )
        for idx, label in enumerate(
            ("server_single_tree_combined", "huayuan_long_ensemble_combined")
        )
    ]
    calls: list[dict[str, object]] = []
    runner = _fake_runner(calls)
    markers = [
        bt.run_backtest_task(
            candidate,
            view=bt.FAIR_ALL_VIEW,
            mode="monthly",
            mask=fair,
            market=market,
            end=None,
            output_root=tmp_path,
            runner=runner,
        )
        for candidate in candidates
    ]
    shared_sha = bt.verify_shared_benchmark_hash(
        {marker["candidate"]: marker["benchmark_nav_sha256"] for marker in markers}
    )
    assert shared_sha == markers[0]["benchmark_nav_sha256"]
    assert markers[0]["benchmark_nav_sha256"] == markers[1]["benchmark_nav_sha256"]
    assert calls[0]["kwargs"]["target_universe"].equals(
        calls[1]["kwargs"]["target_universe"]
    )


def test_load_market_data_derives_tradeable_without_price_forward_fill(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dates = pd.date_range("2024-01-02", periods=3, name="date")
    symbols = ["000001.XSHE", "000002.XSHE"]
    close = _panel(dates, symbols, 10.0)
    adj_factor = _panel(dates, symbols, 1.0)
    close.loc[dates[1], symbols[0]] = np.nan
    adj_factor.loc[dates[2], symbols[1]] = np.inf
    matrices = {
        bt.CLOSE_FIELD: close,
        bt.ADJ_FACTOR_FIELD: adj_factor,
        bt.ALL_MARKET_FIELD: _panel(dates, symbols, 1.0),
        bt.ST_FIELD: _panel(dates, symbols, 0.0),
        bt.SUSPENDED_FIELD: _panel(dates, symbols, 0.0),
        bt.LISTED_DATE_FIELD: pd.DataFrame(
            [[pd.Timestamp("2010-01-01")] * len(symbols)],
            index=[pd.Timestamp("2010-01-01")],
            columns=symbols,
        ),
    }

    class FakeAdapter:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def get_matrix(self, field_name: str, **_kwargs: object) -> pd.DataFrame:
            return matrices[field_name].copy()

    monkeypatch.setattr(bt, "MatrixAdapter", FakeAdapter)
    market = bt.load_market_data(
        matrix_root=tmp_path,
        start=dates[0],
        end=dates[-1],
        symbols=symbols,
    )

    assert market.tradeable.loc[dates[0]].all()
    assert not market.tradeable.loc[dates[1], symbols[0]]
    assert market.tradeable.loc[dates[1], symbols[1]]
    assert market.tradeable.loc[dates[2], symbols[0]]
    assert not market.tradeable.loc[dates[2], symbols[1]]


def test_runtime_contract_code_paths_exist_locally_and_are_bound() -> None:
    paths = bt.runtime_contract_code_paths()
    assert paths
    assert all(path.is_file() for path in paths.values())
    assert {
        "matrix_preload",
        "matrix_query",
        "rqalpha_bridge_mod",
        "rqalpha_runner",
    } <= set(paths)
    identity = bt.runtime_contract_identity()
    assert set(identity["code_sha256"]) == set(paths)
    assert set(identity["code_paths"]) == set(paths)


def test_r3_preload_excludes_unused_prev_close_under_optimistic_constraints() -> None:
    assert bt.STOCK_FIELDS["prev_close"] not in bt.R3_MATRIX_PRELOAD_NAMES
    assert {
        bt.STOCK_FIELDS[field_name]
        for field_name in (
            "open",
            "high",
            "low",
            "close",
            "volume",
            "total_turnover",
            "adj_factor",
        )
    } <= set(bt.R3_MATRIX_PRELOAD_NAMES)


def test_preload_random_transport_identity_does_not_invalidate_resume(
    tmp_path: Path,
) -> None:
    dates = pd.date_range("2024-01-02", periods=4, name="date")
    symbols = [f"{number:06d}.XSHE" for number in range(40)]
    candidate = _candidate(
        "server_single_tree_combined",
        tmp_path / "candidate.parquet",
        dates,
        symbols,
        value=1.0,
    )
    market = _market_data(dates, symbols)
    mask = pd.DataFrame(True, index=dates, columns=symbols, dtype=bool)
    calls: list[dict[str, object]] = []
    runner = _fake_runner(calls)
    deterministic = {
        "identity": {
            "schema_version": 2,
            "matrix_root": "/lakebase/data/matrix",
            "frame_source_identities_sha256": "source-snapshot",
            "frame_semantics_sha256": "semantic-snapshot",
        },
        "frame_source_identities": {
            bt.CLOSE_FIELD: {
                "size_bytes": 123,
                "mtime": 456.0,
            }
        },
        "frame_semantics": {
            bt.CLOSE_FIELD: {
                "index_nlevels": 2,
                "watermark": "2026-06-24",
                "event_state_snapshot": False,
                "non_pit": False,
                "non_pit_warning": None,
            }
        },
        "verify_hashes": False,
    }
    first_preload = {
        **deterministic,
        "root": str(tmp_path / "bundle-first-random-id"),
        "manifest_sha256": "ephemeral-manifest-a",
        "bundle_id": "random-a",
        "created_at": "2026-07-14T01:00:00Z",
    }
    second_preload = {
        **deterministic,
        "root": str(tmp_path / "bundle-second-random-id"),
        "manifest_sha256": "ephemeral-manifest-b",
        "bundle_id": "random-b",
        "created_at": "2026-07-14T02:00:00Z",
    }

    first = bt.run_backtest_task(
        candidate,
        view=bt.FAIR_ALL_VIEW,
        mode="monthly",
        mask=mask,
        market=market,
        end=None,
        output_root=tmp_path,
        matrix_preload=first_preload,
        runner=runner,
    )
    second = bt.run_backtest_task(
        candidate,
        view=bt.FAIR_ALL_VIEW,
        mode="monthly",
        mask=mask,
        market=market,
        end=None,
        output_root=tmp_path,
        matrix_preload=second_preload,
        skip_existing=True,
        runner=runner,
    )

    assert len(calls) == 1
    assert second == first
    preload_identity = first["run_identity"]["runtime"]["matrix_preload"]
    assert preload_identity["identity"] == deterministic["identity"]
    assert preload_identity["transport_contract"] == "local_readonly_mmap_v2"
    assert preload_identity["frame_source_identities_sha256"] == (
        bt.json_content_sha256(deterministic["frame_source_identities"])
    )
    assert preload_identity["frame_semantics_sha256"] == (
        bt.json_content_sha256(deterministic["frame_semantics"])
    )
    assert not {
        "root",
        "manifest_sha256",
        "bundle_id",
        "created_at",
    } & set(preload_identity)


@pytest.mark.parametrize("failure", ["group_count", "benchmark_nav"])
def test_backtest_completion_gate_rejects_partial_rqalpha_outputs(
    tmp_path: Path,
    failure: str,
) -> None:
    dates = pd.date_range("2024-01-02", periods=4, name="date")
    symbols = [f"{number:06d}.XSHE" for number in range(40)]
    candidate = _candidate(
        "server_single_tree_combined",
        tmp_path / "candidate.parquet",
        dates,
        symbols,
        value=1.0,
    )
    market = _market_data(dates, symbols)
    mask = pd.DataFrame(True, index=dates, columns=symbols, dtype=bool)
    base_runner = _fake_runner([])

    def incomplete_runner(
        score: pd.DataFrame,
        output_dir: Path,
        params: object,
        **kwargs: object,
    ) -> SimpleNamespace:
        result = base_runner(score, output_dir, params, **kwargs)
        if failure == "group_count":
            pd.DataFrame(
                {
                    f"group_{group}": [1.0]
                    for group in range(int(params.n_groups) - 1)
                },
                index=dates[:1],
            ).to_parquet(output_dir / "group_nav.parquet")
        else:
            pd.DataFrame(
                {"long_nav": np.linspace(1.0, 1.03, len(dates))},
                index=dates,
            ).to_parquet(output_dir / "long_nav.parquet")
        return result

    with pytest.raises(RuntimeError, match="completion gate"):
        bt.run_backtest_task(
            candidate,
            view=bt.FAIR_ALL_VIEW,
            mode="monthly",
            mask=mask,
            market=market,
            end=None,
            output_root=tmp_path,
            runner=incomplete_runner,
        )

    output_dir = (
        tmp_path
        / "backtests"
        / bt.FAIR_ALL_VIEW
        / "monthly"
        / candidate.label
    )
    assert not (output_dir / "_SUCCESS.json").exists()
    assert not list(output_dir.parent.glob(f".{candidate.label}.tmp-*"))


def _install_main_preload_fakes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fail_backtest: bool = False,
) -> tuple[SimpleNamespace, dict[str, object]]:
    dates = pd.DatetimeIndex(["2024-01-02"], name="date")
    candidate = bt.CandidateSpec(
        label="server_single_tree_combined",
        family="test",
        role="r3",
        paths=(tmp_path / "candidate.parquet",),
    )
    state: dict[str, object] = {"cleaned": False}
    fake_bundle = SimpleNamespace(root=tmp_path / "preload-parent/bundle-random")
    fake_preload = SimpleNamespace(
        bundle=fake_bundle,
        spec={
            "root": str(fake_bundle.root),
            "identity": {"snapshot": "stable"},
            "frame_source_identities": {bt.CLOSE_FIELD: {"size": 1}},
            "frame_semantics": {
                bt.CLOSE_FIELD: {
                    "index_nlevels": 2,
                    "watermark": "2024-01-02",
                    "event_state_snapshot": False,
                    "non_pit": False,
                    "non_pit_warning": None,
                }
            },
            "verify_hashes": False,
        },
    )

    def cleanup() -> None:
        state["cleaned"] = True

    fake_preload.cleanup = cleanup
    monkeypatch.setattr(bt, "OUTPUT_ROOT", tmp_path / "output")
    monkeypatch.setattr(bt, "discover_candidates", lambda *_args: [candidate])
    monkeypatch.setattr(
        bt,
        "validate_candidate_inventory",
        lambda *_args, **_kwargs: {"complete": True},
    )
    monkeypatch.setattr(
        bt,
        "_candidate_axes",
        lambda *_args, **_kwargs: (dates, pd.Index(["000001.XSHE"]), {}),
    )
    monkeypatch.setattr(bt, "dynamic_comparison_intervals", lambda _ranges: {})

    def fake_build(**kwargs: object) -> SimpleNamespace:
        state["build_kwargs"] = kwargs
        return fake_preload

    def fake_load_market_data(**kwargs: object) -> SimpleNamespace:
        state["load_kwargs"] = kwargs
        return SimpleNamespace()

    def fake_run_backtests(*_args: object, **kwargs: object) -> dict[str, object]:
        state["run_kwargs"] = kwargs
        if fail_backtest:
            raise RuntimeError("simulated backtest failure")
        return {}

    monkeypatch.setattr(bt, "build_r3_matrix_preload", fake_build)
    monkeypatch.setattr(bt, "load_market_data", fake_load_market_data)
    monkeypatch.setattr(bt, "run_backtests", fake_run_backtests)
    return fake_preload, state


def test_main_preload_lifecycle_and_running_total_cli_are_explicit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    default_args = bt.build_parser().parse_args([])
    assert default_args.preload_parent is None
    assert default_args.use_running_total_optimization is False

    fake_preload, state = _install_main_preload_fakes(tmp_path, monkeypatch)
    preload_parent = tmp_path / "preload-parent"
    matrix_root = tmp_path / "matrix"
    assert bt.main(
        [
            "--stage",
            "backtest",
            "--matrix-root",
            str(matrix_root),
            "--preload-parent",
            str(preload_parent),
            "--use-running-total-optimization",
        ]
    ) == 0

    assert state["build_kwargs"] == {
        "matrix_root": str(matrix_root),
        "preload_parent": str(preload_parent),
    }
    assert state["load_kwargs"]["preload_bundle"] is fake_preload.bundle
    assert state["run_kwargs"]["matrix_preload"] is fake_preload.spec
    assert state["run_kwargs"]["use_running_total_optimization"] is True
    assert state["cleaned"] is True


def test_main_cleans_preload_when_backtest_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_preload, state = _install_main_preload_fakes(
        tmp_path,
        monkeypatch,
        fail_backtest=True,
    )
    with pytest.raises(RuntimeError, match="simulated backtest failure"):
        bt.main(
            [
                "--stage",
                "backtest",
                "--preload-parent",
                str(tmp_path / "preload-parent"),
            ]
        )
    assert state["run_kwargs"]["use_running_total_optimization"] is False
    assert state["cleaned"] is True


def test_ecs_launcher_uses_global_60_core40_preload_and_opt_in_running_total() -> None:
    launcher = (
        bt.RESEARCH_ROOT / "rounds/r3/deployment/postprocess_ecs.sh"
    ).read_text(encoding="utf-8")

    assert "AQH_R3_BACKTEST_PROCESS_WORKERS:-60" in launcher
    assert "AQH_R3_BACKTEST_TASK_WORKERS:-40" in launcher
    assert "BACKTEST_PROCESS_WORKERS <= 60" in launcher
    assert "BACKTEST_TASK_WORKERS <= 40" in launcher
    assert "len(completed) != 40" in launcher
    assert "len(summary) != 40" in launcher
    assert "共享同一进程池，不相乘" in launcher
    assert "AQH_R3_BACKTEST_PRELOAD_PARENT:-/dev/shm" in launcher
    assert '--preload-parent "$BACKTEST_PRELOAD_PARENT"' in launcher
    assert "AQH_R3_BACKTEST_RUNNING_TOTAL_OPTIMIZATION:-0" in launcher
    assert "1) BACKTEST_ARGS+=(--use-running-total-optimization)" in launcher
