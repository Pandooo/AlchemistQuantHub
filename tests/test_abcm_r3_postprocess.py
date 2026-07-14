"""ABCM r3 独立 postprocess 的算法语义与原子产物回归。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
EXPLORATION = ROOT / "factor" / "panyue" / "abcm_research" / "exploration"
if str(EXPLORATION) not in sys.path:
    sys.path.insert(0, str(EXPLORATION))

import factor_r2 as fm  # noqa: E402
import postprocess_r3 as post  # noqa: E402
import train_r2 as trainer  # noqa: E402


def test_close_return_recipes_and_knn_numpy_torch_cpu_match():
    close = np.array([
        [10.0, 20.0],
        [11.0, np.nan],
        [np.nan, 22.0],
        [12.0, 24.0],
    ])
    expected_daily = pd.DataFrame(close).ffill().pct_change(
        fill_method=None).to_numpy(dtype=np.float64)
    np.testing.assert_allclose(
        post.daily_returns_ffill(close), expected_daily, equal_nan=True)

    expected_forward = np.full_like(close, np.nan, dtype=np.float64)
    expected_forward[0] = close[3] / close[1] - 1.0
    np.testing.assert_allclose(
        post.forward_returns(close, horizon=2), expected_forward,
        equal_nan=True)

    rng = np.random.default_rng(20260713)
    daily = rng.normal(size=(14, 7)).astype(np.float64)
    fwd = rng.normal(size=(14, 7)).astype(np.float64)
    numpy_label = post.knn240_labels_numpy(
        daily, fwd, corr_window=5, top_k=3)
    torch_label = post.knn240_labels_torch(
        daily, fwd, device="cpu", corr_window=5, top_k=3, log_every=0)
    assert np.array_equal(np.isfinite(numpy_label), np.isfinite(torch_label))
    np.testing.assert_allclose(
        numpy_label, torch_label, rtol=2e-5, atol=2e-6, equal_nan=True)


def test_huayuan_label_is_daily_ddof1_zscore_on_feature_rows():
    raw = np.array([
        [1.0, 2.0, 3.0, 100.0],
        [7.0, 7.0, 7.0, np.nan],
    ], dtype=np.float32)
    eligibility = np.array([
        [True, True, True, False],
        [True, True, True, False],
    ])
    actual = post.cross_section_zscore_ddof1(raw, eligibility)
    np.testing.assert_allclose(
        actual[0, :3], np.array([-1.0, 0.0, 1.0], dtype=np.float32))
    assert np.isnan(actual[0, 3])
    assert np.isnan(actual[1]).all()  # 截面 std=0 与 pandas transform 一致为 NaN


def test_path_column_orders_and_huayuan_outer_fill_zero_are_explicit():
    shape = (2, 3, fm.N_ALPHA + fm.N_RISK)
    blocks = {
        "daily": np.full(shape, 1.0, dtype=np.float32),
        "weekly": np.full(shape, 2.0, dtype=np.float32),
        "intraday": np.full(shape, 3.0, dtype=np.float32),
    }
    eligible = {path: np.ones(shape[:2], dtype=bool) for path in blocks}
    eligible["weekly"][0, 1] = False

    server = post.combine_path_blocks(
        blocks, order=post.SERVER_PATH_ORDER, fill_ineligible=False)
    assert np.all(server[..., :32] == 1.0)
    assert np.all(server[..., 32:64] == 3.0)
    assert np.all(server[..., 64:] == 2.0)

    huayuan = post.combine_path_blocks(
        blocks, order=post.HUAYUAN_PATH_ORDER,
        eligibilities=eligible, fill_ineligible=True)
    assert np.all(huayuan[..., :32] == 1.0)
    assert np.all(huayuan[..., 64:] == 3.0)
    assert np.all(huayuan[0, 1, 32:64] == 0.0)
    assert np.all(huayuan[1, 1, 32:64] == 2.0)


class _SquarePredictor:
    def predict(self, values):
        array = np.asarray(values)
        return array[:, 0] ** 2

    def __repr__(self):
        return "_SquarePredictor()"


def _square_factory(_features, _labels, _params):
    return _SquarePredictor()


def test_seed_mean_before_tree_and_tree_mean_after_prediction_do_not_commute():
    train = [np.full((3, 1), value, dtype=np.float32)
             for value in (1, 2, 3, 4, 5)]
    test = [np.full((2, 1), value, dtype=np.float32)
            for value in (1, 2, 3, 4, 5)]
    labels = np.arange(3, dtype=np.float32)

    server = post.server_seed_first_predict(
        train, test, labels, _square_factory)
    huayuan = post.huayuan_tree_first_predict(
        train, test, labels, _square_factory)
    np.testing.assert_allclose(server, np.full(2, 9.0))
    np.testing.assert_allclose(huayuan, np.full(2, 11.0))
    assert not np.array_equal(server, huayuan)


def test_server_and_huayuan_embargo_preserve_literal_12_vs_11_semantics():
    assert post.server_embargo_mask(20, boundary_year=False).sum() == 20
    server = post.server_embargo_mask(20, boundary_year=True)
    assert server.sum() == 8
    assert server[:8].all() and not server[8:].any()

    dates = pd.bdate_range("2025-01-01", periods=20).to_numpy()
    huayuan, cutoff = post.huayuan_embargo_mask(
        dates, np.ones(20, dtype=bool))
    assert huayuan.sum() == 9  # valid_dates[-12] 本身保留，故实际只丢 11 日
    assert cutoff == pd.Timestamp(dates[8])
    assert huayuan[:9].all() and not huayuan[9:].any()


def test_checkpoint_identity_is_target_year_and_code_sha_specific():
    code = {"train_r2.py": "a", "factor_r2.py": "b"}
    payload = {
        "state_dict": {"weight": object()},
        "manifest": {
            "path": "daily", "variant": "daily_r3_faithful",
            "model_year": 2022, "seed": 42, "code_sha256": code,
        },
    }
    manifest = post.validate_checkpoint_identity(
        payload, path="daily", variant="daily_r3_faithful",
        model_year=2022, seed=42, expected_code_sha256=code)
    assert manifest["model_year"] == 2022

    with pytest.raises(ValueError, match="身份不匹配"):
        post.validate_checkpoint_identity(
            payload, path="daily", variant="daily_r3_faithful",
            model_year=2021, seed=42, expected_code_sha256=code)
    with pytest.raises(ValueError, match="code SHA"):
        post.validate_checkpoint_identity(
            payload, path="daily", variant="daily_r3_faithful",
            model_year=2022, seed=42,
            expected_code_sha256={**code, "train_r2.py": "changed"})


def test_prediction_mask_is_label_independent_and_returns_a_copy():
    feature = np.array([[True, False], [False, True]])
    label_a = np.array([[np.nan, 1.0], [2.0, np.nan]])
    label_b = np.array([[1.0, np.nan], [np.nan, 2.0]])
    mask_a = post.prediction_mask(feature, label_a)
    mask_b = post.prediction_mask(feature, label_b)
    assert np.array_equal(mask_a, feature)
    assert np.array_equal(mask_b, feature)
    mask_a[0, 0] = False
    assert feature[0, 0]  # 不得把调用方 pack mask 原地改写


def _chunk_fixture(tmp_path: Path):
    dates = pd.bdate_range("2020-01-01", periods=2).to_numpy()
    symbols = np.array(["000001.XSHE", "000002.XSHE"])
    path_mask = np.array([[True, False], [True, True]])
    day_mask = np.ones((2, 2), dtype=bool)
    weak = np.arange(2 * 2 * 32, dtype=np.float32).reshape(2, 2, 32)
    identity = {
        "schema_version": post.SCHEMA_VERSION,
        "kind": "test-long",
        "round": "r3",
        "path": "daily",
        "variant": "daily_r3_faithful",
        "model_year": 2020,
        "seed": 42,
        "calendar_year": 2020,
        "raw_unmasked": True,
        "shape": [2, 2, 32],
        "dates_sha256": post._sha256_array(dates),
        "symbols_sha256": post._sha256_array(symbols),
        "path_eligibility_sha256": post._sha256_array(path_mask),
        "day_base_eligibility_sha256": post._sha256_array(day_mask),
    }
    return tmp_path / "calendar_year=2020", identity, weak, dates, symbols, path_mask, day_mask


def test_long_chunk_write_is_atomic_idempotent_and_rejects_content_drift(tmp_path):
    directory, identity, weak, dates, symbols, path_mask, day_mask = \
        _chunk_fixture(tmp_path)
    first = post.write_long_chunk(
        directory, identity=identity, weak=weak, dates=dates, symbols=symbols,
        path_eligibility=path_mask, day_base_eligibility=day_mask)
    second = post.write_long_chunk(
        directory, identity=identity, weak=weak.copy(), dates=dates,
        symbols=symbols, path_eligibility=path_mask,
        day_base_eligibility=day_mask)
    assert first == second
    assert not list(tmp_path.glob("*.tmp.*"))
    assert np.isfinite(np.load(directory / "weak.npy")).all()

    changed = weak.copy()
    changed[0, 0, 0] += 1
    with pytest.raises(RuntimeError, match="请求内容漂移"):
        post.write_long_chunk(
            directory, identity=identity, weak=changed, dates=dates,
            symbols=symbols, path_eligibility=path_mask,
            day_base_eligibility=day_mask)


def test_long_chunk_manifest_rejects_checkpoint_specific_identity_drift(tmp_path):
    directory, identity, weak, dates, symbols, path_mask, day_mask = \
        _chunk_fixture(tmp_path)
    post.write_long_chunk(
        directory, identity=identity, weak=weak, dates=dates, symbols=symbols,
        path_eligibility=path_mask, day_base_eligibility=day_mask)
    with pytest.raises(ValueError, match="model_year"):
        post._validate_chunk_manifest(
            directory, {**identity, "model_year": 2021}, verify_files=False)


def test_verified_long_cache_rehashes_same_size_damaged_chunk(tmp_path):
    directory, identity, weak, dates, symbols, path_mask, day_mask = \
        _chunk_fixture(tmp_path)
    post.write_long_chunk(
        directory, identity=identity, weak=weak, dates=dates, symbols=symbols,
        path_eligibility=path_mask, day_base_eligibility=day_mask)
    post._VERIFIED_LONG_CHUNKS.clear()
    post._validate_chunk_manifest_cached(directory, identity)
    assert str(directory.resolve()) in post._VERIFIED_LONG_CHUNKS

    damaged = np.load(
        directory / "weak.npy", allow_pickle=False, mmap_mode="r+")
    damaged[0, 0, 0] += 0.5
    damaged.flush()
    del damaged

    with pytest.raises(ValueError, match="文件 SHA 漂移"):
        post._validate_chunk_manifest_cached(directory, identity)


def _tree_result_fixture(tmp_path: Path, *, candidate: str = "combined"):
    root = tmp_path / "results"
    score = pd.DataFrame(
        [[1.0, np.nan], [2.0, 3.0]],
        index=pd.DatetimeIndex(
            pd.bdate_range("2020-01-02", periods=2).to_numpy()),
        columns=["000001.XSHE", "000002.XSHE"],
        dtype=np.float32,
    )
    semantics = {
        "history": "fixture expanding history",
        "tree_params": {"num_leaves": 7},
    }
    inputs = [
        {"kind": "long", "calendar_year": 2019, "sha": "a"},
        {"kind": "long", "calendar_year": 2020, "sha": "b"},
    ]
    label_manifest = {"kind": "label-cache", "sha": "label-a"}
    manifest = post._write_tree_result(
        root=root, mode="server_single_tree", candidate=candidate,
        target_year=2020, score=score, model=_SquarePredictor(),
        semantics=semantics, input_manifests=inputs, sample_count=123,
        feature_dim=96 if candidate == "combined" else 32,
        label_manifest=label_manifest,
    )
    expected = post._tree_expected_manifest_fields(
        mode="server_single_tree", candidate=candidate, target_year=2020,
        seed=None, score_shape=score.shape, semantics=semantics,
        input_manifests=inputs, sample_count=123,
        feature_dim=96 if candidate == "combined" else 32,
        label_manifest=label_manifest,
    )
    directory = post._tree_year_dir(
        root=root, mode="server_single_tree", candidate=candidate,
        target_year=2020, seed=None)
    return directory, score, semantics, inputs, label_manifest, manifest, expected


def test_tree_completion_gate_binds_identity_and_rejects_numeric_drift(tmp_path):
    directory, score, _, _, _, manifest, expected = \
        _tree_result_fixture(tmp_path)
    completed = post._tree_completion_gate(directory, expected)
    assert completed.complete
    assert completed.manifest == manifest

    with pytest.raises(RuntimeError, match="sample_count.*漂移"):
        post._tree_completion_gate(
            directory, {**expected, "sample_count": 124})

    drifted = score.copy()
    drifted.iloc[0, 0] += 1.0
    drifted.to_parquet(directory / "score.parquet")
    with pytest.raises(RuntimeError, match="score SHA 漂移"):
        post._tree_completion_gate(directory, expected)


def test_tree_completion_gate_rejects_missing_bound_field_and_artifact(tmp_path):
    directory, _, _, _, _, manifest, expected = \
        _tree_result_fixture(tmp_path, candidate="daily")
    missing_seed = dict(manifest)
    missing_seed.pop("seed")
    (directory / "manifest.json").write_bytes(
        post.json.dumps(
            missing_seed, ensure_ascii=False, sort_keys=True, indent=2,
        ).encode("utf-8")
    )
    with pytest.raises(RuntimeError, match="字段 seed 漂移"):
        post._tree_completion_gate(directory, expected)

    (directory / "manifest.json").write_bytes(
        post.json.dumps(
            manifest, ensure_ascii=False, sort_keys=True, indent=2,
        ).encode("utf-8")
    )
    (directory / "model.txt").unlink()
    with pytest.raises(RuntimeError, match="产物缺失/为空"):
        post._tree_completion_gate(directory, expected)


def test_tree_orphans_from_pre_manifest_crash_are_atomically_replaced(tmp_path):
    root = tmp_path / "results"
    directory = post._tree_year_dir(
        root=root, mode="server_single_tree", candidate="combined",
        target_year=2020, seed=None)
    directory.mkdir(parents=True)
    orphan_score = pd.DataFrame(
        [[-99.0]], index=pd.DatetimeIndex(["2020-01-02"]), columns=["OLD"])
    orphan_score.to_parquet(directory / "score.parquet")
    (directory / "model.txt").write_text("orphan", encoding="utf-8")

    status = post._tree_completion_gate(directory, {})
    assert not status.complete
    assert status.replace_orphans

    score = pd.DataFrame(
        [[1.0, 2.0]], index=pd.DatetimeIndex(["2020-01-03"]),
        columns=["A", "B"], dtype=np.float32)
    semantics = {"history": "recomputed after crash"}
    inputs = [{"kind": "long", "sha": "fresh"}]
    labels = {"kind": "labels", "sha": "fresh"}
    post._write_tree_result(
        root=root, mode="server_single_tree", candidate="combined",
        target_year=2020, score=score, model=_SquarePredictor(),
        semantics=semantics, input_manifests=inputs, sample_count=5,
        feature_dim=96, label_manifest=labels, replace_orphans=True)
    expected = post._tree_expected_manifest_fields(
        mode="server_single_tree", candidate="combined", target_year=2020,
        seed=None, score_shape=score.shape, semantics=semantics,
        input_manifests=inputs, sample_count=5, feature_dim=96,
        label_manifest=labels)
    assert post._tree_completion_gate(directory, expected).complete
    pd.testing.assert_frame_equal(
        pd.read_parquet(directory / "score.parquet"), score)


def test_fit_server_rerun_skips_fully_completed_target_before_training(
        tmp_path, monkeypatch):
    result_root = tmp_path / "results"
    dates_2017 = pd.bdate_range("2017-01-02", periods=13).to_numpy()
    dates_2018 = pd.bdate_range("2018-01-02", periods=2).to_numpy()
    symbols = np.array(["000001.XSHE", "000002.XSHE"])
    label_dates = np.concatenate([dates_2017, dates_2018])
    labels = post.LabelCache(
        dates=label_dates,
        symbols=symbols,
        server_y_neu=np.ones((len(label_dates), 2), dtype=np.float32),
        huayuan_y_neu=np.ones((len(label_dates), 2), dtype=np.float32),
        feature_union=np.ones((len(label_dates), 2), dtype=bool),
        manifest={"kind": "fixture-labels", "sha": "labels"},
    )
    input_manifests = [{"kind": "fixture-long", "sha": "complete"}]

    def chunk(year):
        dates = dates_2017 if year == 2017 else dates_2018
        shape = (len(dates), len(symbols))
        return post.LongChunk(
            directory=tmp_path / f"long-{year}",
            weak=np.zeros(shape + (32,), dtype=np.float32),
            dates=dates,
            symbols=symbols,
            path_eligibility=np.ones(shape, dtype=bool),
            day_base_eligibility=np.ones(shape, dtype=bool),
            manifest=input_manifests[0],
        )

    semantics_base = {
        "path_order": list(post.SERVER_PATH_ORDER),
        "seed_order": "mean raw weak before fitting one tree",
        "history": "expanding prior OOS years from 2017",
        "embargo": "only target-1 chunk drops exact final 12 date rows",
        "label": "raw KNN240 peer-neutral fwd10",
        "tree_params": dict(post.SERVER_TREE_PARAMS),
        "diagnostic_warning": (
            "per-path uses combined tree params and shared day/base sample domain"),
    }
    score = pd.DataFrame(
        np.ones((2, 2), dtype=np.float32),
        index=pd.DatetimeIndex(dates_2018), columns=symbols)
    for candidate in ("combined", *post.SERVER_PATH_ORDER):
        semantics = (semantics_base if candidate == "combined" else
                     {**semantics_base, "per_path_diagnostic": candidate})
        post._write_tree_result(
            root=result_root, mode="server_single_tree", candidate=candidate,
            target_year=2018, score=score, model=_SquarePredictor(),
            semantics=semantics, input_manifests=input_manifests,
            sample_count=2,
            feature_dim=(96 if candidate == "combined" else 32),
            label_manifest=labels.manifest,
        )

    monkeypatch.setattr(post, "_result_root", lambda _round: result_root)
    monkeypatch.setattr(post, "load_label_cache", lambda _round: labels)
    monkeypatch.setattr(
        post, "_collect_server_input_manifests",
        lambda _round, _target, _seeds: input_manifests)
    monkeypatch.setattr(
        post, "load_long_chunk",
        lambda _round, _path, _model_year, _seed, calendar_year: chunk(
            calendar_year))

    def fail_materialize(**_kwargs):
        raise AssertionError("已完整年份不得进入训练 materialization")

    monkeypatch.setattr(post, "_materialize_rows", fail_materialize)
    manifests = post.fit_server(
        round_name="r3", target_years=[2018], seeds=post.SEEDS)
    assert all(len(items) == 1 for items in manifests.values())


def test_fit_huayuan_rerun_skips_each_completed_year_seed_candidate(
        tmp_path, monkeypatch):
    result_root = tmp_path / "results"
    dates = pd.bdate_range("2018-01-02", periods=2).to_numpy()
    symbols = np.array(["000001.XSHE", "000002.XSHE"])
    shape = (len(dates), len(symbols))
    target_manifest = {"kind": "target-long", "sha": "target"}
    target = post.DenseWeakYear(
        dates=dates,
        symbols=symbols,
        blocks={
            path: np.zeros(shape + (32,), dtype=np.float32)
            for path in post.HUAYUAN_PATH_ORDER
        },
        path_eligibility={
            path: np.ones(shape, dtype=bool)
            for path in post.HUAYUAN_PATH_ORDER
        },
        day_base_eligibility=np.ones(shape, dtype=bool),
        input_manifests=[target_manifest],
    )
    labels = post.LabelCache(
        dates=dates, symbols=symbols,
        server_y_neu=np.ones(shape, dtype=np.float32),
        huayuan_y_neu=np.ones(shape, dtype=np.float32),
        feature_union=np.ones(shape, dtype=bool),
        manifest={"kind": "fixture-labels", "sha": "labels"},
    )
    history_manifest = {"kind": "history-long", "sha": "history"}
    cutoff = pd.Timestamp("2017-12-15")
    score = pd.DataFrame(
        np.ones(shape, dtype=np.float32),
        index=pd.DatetimeIndex(dates), columns=symbols)
    for seed in post.SEEDS:
        for candidate in ("combined", *post.HUAYUAN_PATH_ORDER):
            semantics = {
                "path_order": list(post.HUAYUAN_PATH_ORDER),
                "seed_order": "one LONG tree per seed; aggregation deferred",
                "checkpoint_history": "checkpoint Y=2018 re-infers [Y-11,Y]",
                "missing_paths": "outer union; ineligible path block filled with 0",
                "embargo": (
                    "train date <= valid_dates[-12] inclusive; "
                    "actual final 11 dates dropped"),
                "embargo_cutoff": str(cutoff.date()),
                "label": (
                    "KNN240 peer-neutral then daily cs-zscore ddof=1 "
                    "on candidate feature rows"),
                "tree_params": {
                    **post.HUAYUAN_TREE_PARAMS, "seed": int(seed),
                    "num_boost_round": 200,
                },
                "per_path_diagnostic": (
                    candidate if candidate != "combined" else None),
            }
            post._write_tree_result(
                root=result_root, mode="huayuan_long_ensemble",
                candidate=candidate, target_year=2018, seed=int(seed),
                score=score, model=_SquarePredictor(), semantics=semantics,
                input_manifests=[history_manifest, target_manifest],
                sample_count=7,
                feature_dim=(96 if candidate == "combined" else 32),
                label_manifest=labels.manifest,
            )

    monkeypatch.setattr(post, "_result_root", lambda _round: result_root)
    monkeypatch.setattr(post, "load_label_cache", lambda _round: labels)
    monkeypatch.setattr(
        post, "_huayuan_training_plan",
        lambda **_kwargs: ({}, {}, 7, cutoff, [history_manifest]))
    monkeypatch.setattr(
        post, "_load_huayuan_year", lambda *_args, **_kwargs: target)

    def fail_materialize(**_kwargs):
        raise AssertionError("已完整 year×seed×candidate 不得重新训练")

    monkeypatch.setattr(post, "_materialize_rows", fail_materialize)
    manifests = post.fit_huayuan(
        round_name="r3", target_years=[2018], seeds=post.SEEDS)
    assert all(len(items) == len(post.SEEDS) for items in manifests.values())


def test_strict_frame_mean_rejects_axis_or_finite_mask_union():
    index = pd.bdate_range("2020-01-01", periods=2)
    columns = ["A", "B"]
    first = pd.DataFrame([[1.0, np.nan], [2.0, 3.0]],
                         index=index, columns=columns)
    second = pd.DataFrame([[3.0, np.nan], [4.0, 5.0]],
                          index=index, columns=columns)
    expected = pd.DataFrame([[2.0, np.nan], [3.0, 4.0]],
                            index=index, columns=columns)
    pd.testing.assert_frame_equal(
        post._strict_mean_frames([first, second], "test"), expected)

    with pytest.raises(ValueError, match="finite mask"):
        post._strict_mean_frames([first, second.fillna(0.0)], "test")
    with pytest.raises(ValueError, match="股票轴"):
        post._strict_mean_frames([first, second.iloc[:, ::-1]], "test")


def test_postprocess_remains_outside_training_fingerprint():
    fingerprint = trainer._code_sha256()
    assert set(fingerprint) == {"train_r2.py", "factor_r2.py"}
    assert "postprocess_r3.py" not in fingerprint
