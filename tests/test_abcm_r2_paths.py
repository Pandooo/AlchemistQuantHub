"""ABCM faithful weekly/daily/intraday 路径的确定性契约回归。"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch

ROOT = Path(__file__).resolve().parents[1]
EXPLORATION = ROOT / "factor" / "panyue" / "abcm_research" / "exploration"
CLOUD_DEPLOY = ROOT / "factor" / "panyue" / "abcm_research" / "cloud_deploy"
if str(EXPLORATION) not in sys.path:
    sys.path.insert(0, str(EXPLORATION))
if str(CLOUD_DEPLOY) not in sys.path:
    sys.path.insert(0, str(CLOUD_DEPLOY))

import factor_r2 as fm  # noqa: E402
import repair_r3_checkpoint_lineage as lineage_repair  # noqa: E402
import train_r2 as trainer  # noqa: E402


@pytest.fixture(autouse=True)
def _restore_weekly_runtime():
    yield
    trainer.configure_runtime("weekly", "r2")


def _identity_stats(recipe: fm.PathRecipe) -> np.ndarray:
    shape = (4, recipe.sequence_steps, recipe.in_channels, recipe.width)
    stats = np.zeros(shape, dtype=np.float32)
    stats[0] = -1e6
    stats[1] = 1e6
    stats[3] = 1.0
    if recipe.kind == "daily_blocks":
        return stats.transpose(0, 1, 3, 2).reshape(4, recipe.lookback, recipe.in_channels)
    return stats


def _serving_gate_fixture(tmp_path: Path, monkeypatch):
    """构造超过 weekly lookback 的小 pack，并把产物根隔离到 tmp_path。"""
    trainer.configure_runtime("weekly", "r3")
    dates = pd.bdate_range("2016-06-01", periods=180).to_numpy(dtype="datetime64[ns]")
    symbols = np.array([f"{i:06d}.XSHE" for i in range(1, 33)])
    pack = {
        "dates": dates,
        "symbols": symbols,
        "feature_eligibility": np.ones((len(dates), len(symbols)), dtype=bool),
    }
    monkeypatch.setattr(trainer, "SERVING_ROOT", tmp_path / "serving")
    monkeypatch.setattr(trainer, "ROUND_DIR", tmp_path / "round")
    monkeypatch.setattr(trainer, "load_pack", lambda: pack)
    _, index, columns = trainer._expected_serving_axes(pack, 2017)
    return pack, index, columns


def _write_serving_pair(
        year: int, seed: int, index: pd.DatetimeIndex, columns: pd.Index,
        *, value: float = 1.0, score_index: pd.DatetimeIndex | None = None,
        score_columns: pd.Index | None = None, weak_dates: np.ndarray | None = None,
        weak_symbols: np.ndarray | None = None,
        weak_shape: tuple[int, int, int] | None = None,
        identity_seed: int | None = None,
        weak_alpha_value: float | None = None,
        weak_all_nan: bool = False) -> None:
    score_index = score_index if score_index is not None else index
    score_columns = score_columns if score_columns is not None else columns
    out_dir = trainer.SERVING_ROOT / str(year)
    out_dir.mkdir(parents=True, exist_ok=True)
    score = pd.DataFrame(
        np.full((len(score_index), len(score_columns)), value, dtype=np.float32),
        index=score_index,
        columns=score_columns,
    )
    score.to_parquet(out_dir / f"seed_{seed}_score.parquet")
    shape = weak_shape or (
        len(index), len(columns), fm.N_ALPHA + fm.N_RISK,
    )
    weak_values = (
        np.full(shape, np.nan, dtype=np.float32)
        if weak_all_nan else np.zeros(shape, dtype=np.float32)
    )
    if not weak_all_nan and shape[2] >= fm.N_ALPHA:
        weak_values[:, :, :fm.N_ALPHA] = (
            value if weak_alpha_value is None else weak_alpha_value
        )
    np.savez_compressed(
        out_dir / f"seed_{seed}_weak.npz",
        weak=weak_values,
        dates=np.asarray(
            weak_dates if weak_dates is not None
            else index.strftime("%Y%m%d").to_numpy(),
            dtype=str,
        ),
        symbols=np.asarray(
            weak_symbols if weak_symbols is not None
            else columns.to_numpy(),
            dtype=str,
        ),
        alpha_dim=fm.N_ALPHA,
        risk_dim=fm.N_RISK,
        variant=trainer.VARIANT,
        path=trainer.RECIPE.path,
        seed=seed if identity_seed is None else identity_seed,
        year=year,
    )


def test_serving_gate_validates_five_seed_pairs_and_exact_formal_readback(
        tmp_path, monkeypatch):
    _, index, columns = _serving_gate_fixture(tmp_path, monkeypatch)
    for value, seed in enumerate(fm.SEEDS, start=1):
        _write_serving_pair(2017, seed, index, columns, value=float(value))

    args = argparse.Namespace(years="2017", seeds=None)
    assert trainer.cmd_verify_serving(args) == 0
    assert trainer.cmd_formal(args) == 0

    out = (trainer.ROUND_DIR / "results" / "stage2_tree_subset"
           / f"formal_{trainer.VARIANT}_factor.parquet")
    formal = pd.read_parquet(out)
    expected = pd.DataFrame(
        np.full((len(index), len(columns)), 3.0, dtype=np.float32),
        index=index,
        columns=columns,
    )
    pd.testing.assert_frame_equal(formal, expected, check_exact=True)
    assert not list(out.parent.glob(f"{out.name}.tmp.*"))


def test_verify_serving_rejects_valid_parquet_with_wrong_year_axis(
        tmp_path, monkeypatch):
    _, index, columns = _serving_gate_fixture(tmp_path, monkeypatch)
    for seed in fm.SEEDS:
        kwargs = {}
        if seed == fm.SEEDS[0]:
            kwargs["score_index"] = index + pd.DateOffset(years=1)
        _write_serving_pair(2017, seed, index, columns, **kwargs)

    with pytest.raises(RuntimeError, match="年份轴"):
        trainer.cmd_verify_serving(argparse.Namespace(years="2017", seeds=None))


@pytest.mark.parametrize(
    "drift",
    ["score_shape", "score_symbol", "weak_shape", "weak_dates",
     "weak_symbols", "identity", "value", "all_nan", "inf"],
)
def test_verify_serving_rejects_score_weak_axis_shape_or_identity_drift(
        tmp_path, monkeypatch, drift):
    _, index, columns = _serving_gate_fixture(tmp_path, monkeypatch)
    target = fm.SEEDS[0]
    for seed in fm.SEEDS:
        kwargs = {}
        if seed == target and drift == "score_shape":
            kwargs["score_index"] = index[:-1]
        elif seed == target and drift == "score_symbol":
            changed = columns.to_list()
            changed[0] = "999999.XSHE"
            kwargs["score_columns"] = pd.Index(changed)
        elif seed == target and drift == "weak_shape":
            kwargs["weak_shape"] = (
                len(index) - 1, len(columns), fm.N_ALPHA + fm.N_RISK)
        elif seed == target and drift == "weak_dates":
            changed = index.strftime("%Y%m%d").to_numpy().copy()
            changed[0] = "20170131"
            kwargs["weak_dates"] = changed
        elif seed == target and drift == "weak_symbols":
            kwargs["weak_symbols"] = columns.to_numpy()[::-1]
        elif seed == target and drift == "identity":
            kwargs["identity_seed"] = 123456
        elif seed == target and drift == "value":
            kwargs["weak_alpha_value"] = 9.0
        elif seed == target and drift == "all_nan":
            kwargs["value"] = np.nan
            kwargs["weak_all_nan"] = True
        elif seed == target and drift == "inf":
            kwargs["value"] = np.inf
            kwargs["weak_alpha_value"] = np.inf
        _write_serving_pair(2017, seed, index, columns, **kwargs)

    with pytest.raises(RuntimeError, match="serving 完整性验证失败"):
        trainer.cmd_verify_serving(argparse.Namespace(years="2017", seeds=None))


@pytest.mark.parametrize("drift", ["date", "symbol"])
def test_formal_rejects_cross_seed_label_union_before_write(
        tmp_path, monkeypatch, drift):
    _, index, columns = _serving_gate_fixture(tmp_path, monkeypatch)
    for seed in fm.SEEDS:
        kwargs = {}
        if seed == fm.SEEDS[-1]:
            if drift == "date":
                changed = index.to_numpy().copy()
                changed[-1] += np.timedelta64(1, "D")
                kwargs["score_index"] = pd.DatetimeIndex(changed)
            else:
                changed = columns.to_list()
                changed[-1] = "999999.XSHG"
                kwargs["score_columns"] = pd.Index(changed)
        _write_serving_pair(2017, seed, index, columns, **kwargs)

    out = (trainer.ROUND_DIR / "results" / "stage2_tree_subset"
           / f"formal_{trainer.VARIANT}_factor.parquet")
    with pytest.raises(ValueError, match="日期轴|股票轴"):
        trainer.cmd_formal(argparse.Namespace(years="2017", seeds=None))
    assert not out.exists()


@pytest.mark.parametrize(
    ("path", "shape"),
    [
        ("weekly", (31, 30, 6, 5)),
        ("daily", (31, 6, 6, 5)),
        ("intraday", (31, 30, 6, 8)),
    ],
)
def test_three_models_share_heads_and_honor_geometry(path: str, shape: tuple[int, ...]):
    torch.manual_seed(7)
    model = fm.build_model(path).eval()
    with torch.no_grad():
        out = model(torch.randn(*shape))
    assert out["alpha"].shape == (31, fm.N_ALPHA)
    assert out["risk"].shape == (31, fm.N_RISK)
    assert out["alpha_pred"].shape == (31,)
    assert out["all_factors"].shape == (31, fm.N_ALPHA + fm.N_RISK)


def test_weekly_compat_wrapper_keeps_state_dict_contract():
    assert list(fm.WeekFaithfulModel().state_dict()) == list(fm.build_model("weekly").state_dict())


def test_daily_sample_is_six_chronological_five_day_blocks():
    recipe = fm.DAILY_RECIPE
    t, n = 39, 2
    fields = np.zeros((40, n, 6), dtype=np.float32)
    fields[:, :, 0] = np.arange(40, dtype=np.float32)[:, None]
    close = np.ones((40, n), dtype=np.float32)
    labels = np.zeros((40, n), dtype=np.float32)
    x, _ = fm.build_image_sample(
        fields, close, t, _identity_stats(recipe), labels, recipe="daily")
    expected = np.arange(10, 40, dtype=np.float32).reshape(6, 5)
    np.testing.assert_array_equal(x[0, :, 0, :], expected)


def test_daily_gpu_pack_builder_matches_cpu_pure_function():
    trainer.configure_runtime("daily", "r2")
    rng = np.random.default_rng(11)
    t_count, n, t = 40, 7, 35
    fields = rng.normal(size=(t_count, n, 6)).astype(np.float32)
    close = np.ones((t_count, n), dtype=np.float32)
    labels = rng.normal(size=(t_count, n)).astype(np.float32)
    base = rng.random((t_count, n)) > 0.2
    feature = rng.random((t_count, n)) > 0.3
    pack = {
        "fields": fields,
        "close_adj": close,
        "y_mse": labels,
        "y_rsq": labels,
        "y_eval": labels,
        "base_train_mask": base,
        "feature_eligibility": feature,
        "scaler": _identity_stats(fm.DAILY_RECIPE),
    }
    gp = trainer._GpuPack(pack, torch.device("cpu"), y_eval_override=labels + 1)
    x_gpu, train_mask, feature_mask, _, _, y_eval = trainer._batch_gpu(gp, t)
    x_cpu, _ = fm.build_image_sample(
        fields, close, t, pack["scaler"], labels, recipe="daily")
    np.testing.assert_allclose(x_gpu.numpy(), x_cpu, rtol=0, atol=1e-6)
    np.testing.assert_array_equal(train_mask.numpy(), base[t])
    np.testing.assert_array_equal(feature_mask.numpy(), feature[t])
    np.testing.assert_allclose(y_eval.numpy(), labels[t] + 1)


def test_intraday_normalization_sample_and_gpu_pack_match():
    trainer.configure_runtime("intraday", "r2")
    rng = np.random.default_rng(17)
    t_count, n, t = 36, 5, 35
    raw = rng.uniform(1, 10, size=(t_count, n, 6, 8)).astype(np.float32)
    previous = fm.minute_prev_close(raw)
    market_value = np.full((t_count, n), 100.0, dtype=np.float32)
    rel = fm.normalize_intraday(raw, previous, market_value)
    labels = rng.normal(size=(t_count, n)).astype(np.float32)
    base = rng.random((t_count, n)) > 0.2
    feature = rng.random((t_count, n)) > 0.3
    scaler = _identity_stats(fm.INTRADAY_RECIPE)
    pack = {
        "bars_rel": rel,
        "close_adj": np.ones((t_count, n), dtype=np.float32),
        "y_mse": labels,
        "y_rsq": labels,
        "y_eval": labels,
        "base_train_mask": base,
        "feature_eligibility": feature,
        "scaler": scaler,
    }
    gp = trainer._GpuPack(pack, torch.device("cpu"))
    x_gpu, train_mask, feature_mask, *_ = trainer._batch_gpu(gp, t)
    x_cpu, _ = fm.build_intraday_sample(rel, t, scaler, labels)
    np.testing.assert_allclose(x_gpu.numpy(), x_cpu, rtol=0, atol=1e-6)
    np.testing.assert_array_equal(train_mask.numpy(), base[t])
    np.testing.assert_array_equal(feature_mask.numpy(), feature[t])


def test_server_knn240_availability_is_literal_and_respects_daily_gate():
    rng = np.random.default_rng(23)
    t_count, n = 245, 8
    returns = rng.normal(0, 0.01, size=(t_count - 1, n))
    close = np.vstack([np.ones((1, n)), np.cumprod(1 + returns, axis=0)])
    fwd10 = rng.normal(size=(t_count, n))
    daily = np.ones((t_count, n), dtype=bool)
    daily[243, 0] = False
    mask = trainer._server_knn240_availability(
        close, fwd10, daily, device_name="cpu", allow_cpu_large=True,
        corr_window=240, top_k=3)
    assert not mask[:241].any()
    assert mask[241:].sum() == (t_count - 241) * n - 1
    assert not mask[243, 0]


def test_server_daily_returns_preserve_original_pct_change_pad_semantics():
    close = np.array([[1.0], [np.nan], [np.nan], [2.0]], dtype=np.float64)
    got = trainer._server_daily_returns(close)[:, 0]
    np.testing.assert_allclose(got[1:], [0.0, 0.0, 1.0])


def test_feat_day_availability_ffills_only_five_days():
    rng = np.random.default_rng(29)
    t_count, n = 120, 2
    raw = rng.uniform(1.0, 3.0, size=(t_count, n, 6))
    raw[110:113, 0, :] = np.nan
    raw[110:117, 1, :] = np.nan
    dates = np.arange(
        np.datetime64("2016-01-01"),
        np.datetime64("2016-01-01") + np.timedelta64(t_count, "D"),
    )
    available = trainer._server_feat_day_availability(raw, dates)
    assert available[112, 0]
    assert available[114, 1]
    assert not available[115, 1]


def test_intraday_pack_fails_loudly_without_canonical_48_matrices(tmp_path, monkeypatch):
    monkeypatch.setattr(trainer, "ROOT", tmp_path)
    with pytest.raises(FileNotFoundError, match="48-slot matrix"):
        trainer._load_intraday_bars(
            np.array([np.datetime64("2020-01-02")]), ["000001.XSHE"])


def test_intraday_data_preflight_requires_daily_plus_exact_48_slots():
    required = trainer._required_matrix_names("intraday")
    assert required[:len(trainer.DAILY_MATRIX_NAMES)] == trainer.DAILY_MATRIX_NAMES
    slots = required[len(trainer.DAILY_MATRIX_NAMES):]
    assert len(slots) == 48
    assert len(set(slots)) == 48
    assert slots[0] == "ricequant_cn_cs_quote_30m_high_slot0"
    assert slots[-1] == "ricequant_cn_cs_quote_30m_avgprice_slot7"


def test_data_preflight_reads_four_section_metadata_and_requires_parquet(
        tmp_path, monkeypatch):
    trainer.configure_runtime("weekly", "r3")
    monkeypatch.setattr(trainer, "ROOT", tmp_path)
    matrix_root = tmp_path / ".data" / "matrix"
    matrix_root.mkdir(parents=True)
    metadata = "\n".join(
        ["# test", "## 1. 来源信息", "## 2. raw 使用描述",
         "## 3. 使用限制 + 数据局限", "## 4. 数据替代方向"]
    )
    dates = pd.to_datetime(["2005-01-04", "2026-01-05"])
    for name in trainer.DAILY_MATRIX_NAMES:
        (matrix_root / f"{name}.md").write_text(metadata, encoding="utf-8")
        partition_dir = matrix_root / name
        partition_dir.mkdir()
        pd.DataFrame({"000001.XSHE": [1.0]}, index=dates[:1]).to_parquet(
            partition_dir / "2005.parquet"
        )
        pd.DataFrame({"000001.XSHE": [2.0]}, index=dates[1:]).to_parquet(
            partition_dir / "2026.parquet"
        )

    assert trainer.cmd_data_preflight(argparse.Namespace()) == 0

    broken = trainer.DAILY_MATRIX_NAMES[-1]
    (matrix_root / broken / "2005.parquet").unlink()
    (matrix_root / broken / "2026.parquet").unlink()
    with pytest.raises(FileNotFoundError, match="缺 parquet 1 个"):
        trainer.cmd_data_preflight(argparse.Namespace())


def test_data_preflight_fails_before_pack_when_intraday_slots_are_absent(
        tmp_path, monkeypatch):
    trainer.configure_runtime("intraday", "r3")
    monkeypatch.setattr(trainer, "ROOT", tmp_path)
    with pytest.raises(FileNotFoundError, match="缺 metadata 56 个"):
        trainer.cmd_data_preflight(argparse.Namespace())


@pytest.mark.parametrize("fake_kind", ["junk_name", "zero_byte", "directory"])
def test_data_preflight_rejects_non_store_or_corrupt_partitions(
        tmp_path, monkeypatch, fake_kind):
    trainer.configure_runtime("weekly", "r3")
    monkeypatch.setattr(trainer, "ROOT", tmp_path)
    matrix_root = tmp_path / ".data" / "matrix"
    matrix_root.mkdir(parents=True)
    metadata = "\n".join(
        ["# test", "## 1. 来源信息", "## 2. raw 使用描述",
         "## 3. 使用限制 + 数据局限", "## 4. 数据替代方向"]
    )
    for name in trainer.DAILY_MATRIX_NAMES:
        (matrix_root / f"{name}.md").write_text(metadata, encoding="utf-8")
        (matrix_root / name).mkdir()
    target = matrix_root / trainer.DAILY_MATRIX_NAMES[0]
    if fake_kind == "junk_name":
        (target / "junk.parquet").touch()
    elif fake_kind == "zero_byte":
        (target / "2005.parquet").touch()
    else:
        (target / "2005.parquet").mkdir()
    with pytest.raises(FileNotFoundError):
        trainer.cmd_data_preflight(argparse.Namespace())


def test_data_preflight_accepts_valid_legacy_single_files(tmp_path, monkeypatch):
    trainer.configure_runtime("weekly", "r3")
    monkeypatch.setattr(trainer, "ROOT", tmp_path)
    matrix_root = tmp_path / ".data" / "matrix"
    matrix_root.mkdir(parents=True)
    metadata = "\n".join(
        ["# test", "## 1. 来源信息", "## 2. raw 使用描述",
         "## 3. 使用限制 + 数据局限", "## 4. 数据替代方向"]
    )
    frame = pd.DataFrame(
        {"000001.XSHE": [1.0, 2.0]},
        index=pd.to_datetime(["2005-01-04", "2026-01-05"]),
    )
    for name in trainer.DAILY_MATRIX_NAMES:
        (matrix_root / f"{name}.md").write_text(metadata, encoding="utf-8")
        frame.to_parquet(matrix_root / f"{name}.parquet")
    assert trainer.cmd_data_preflight(argparse.Namespace()) == 0


def test_build_pack_has_an_internal_preflight_gate(tmp_path, monkeypatch):
    trainer.configure_runtime("weekly", "r3")
    monkeypatch.setattr(trainer, "ROOT", tmp_path)
    monkeypatch.setattr(
        trainer, "_load_wide",
        lambda _name: pytest.fail("data load must not run before preflight"),
    )
    args = argparse.Namespace(
        end=None, max_symbols=0, knn_device="cuda", allow_cpu_knn=False,
    )
    with pytest.raises(FileNotFoundError, match="data-preflight 失败"):
        trainer.cmd_build_pack(args)


def test_weekly_r3_runtime_is_isolated_from_r2():
    trainer.configure_runtime("weekly", "r3")
    assert trainer.VARIANT == "weekly_r3_server_aligned"
    assert trainer.ROUND_DIR.name == "r3"
    assert "r3" in trainer.PACK_PATH.parts
    assert "weekly_r3_server_aligned" in trainer.PACK_PATH.name


@pytest.mark.parametrize(
    ("path", "variant"),
    [
        ("weekly", "weekly_r3_server_aligned"),
        ("daily", "daily_r3_faithful"),
        ("intraday", "intraday30m_r3_faithful"),
    ],
)
def test_r3_three_paths_share_clean_round_guards(path: str, variant: str):
    trainer.configure_runtime(path, "r3")
    assert trainer._is_clean_r3_round()
    assert trainer.ROUND_DIR.name == "r3"
    assert trainer.VARIANT == variant


def test_gpu_ids_reject_duplicates_and_negative_values():
    assert trainer._parse_gpu_ids("0,1") == [0, 1]
    with pytest.raises(ValueError, match="重复"):
        trainer._parse_gpu_ids("0,0")
    with pytest.raises(ValueError, match="非负"):
        trainer._parse_gpu_ids("0,-1")


def test_dag_binds_five_seed_chains_across_two_gpus(tmp_path, monkeypatch):
    trainer.configure_runtime("daily", "r3")
    monkeypatch.setattr(trainer, "LOG_DIR", tmp_path)
    monkeypatch.setattr(trainer.time, "sleep", lambda _seconds: None)
    launches: list[dict] = []

    class FakePopen:
        next_pid = 1000

        def __init__(self, cmd, stdout, stderr, env):
            self.cmd = cmd
            self.returncode = 0
            self.pid = FakePopen.next_pid
            FakePopen.next_pid += 1
            launches.append({"cmd": cmd, "env": env.copy(), "pid": self.pid})

        def poll(self):
            return self.returncode

        def terminate(self):
            self.returncode = -15

    monkeypatch.setattr(trainer.subprocess, "Popen", FakePopen)
    args = argparse.Namespace(
        years="2017",
        seeds=None,
        max_parallel=2,
        device=None,
        gpu_ids="0,1",
    )

    assert trainer.cmd_dag(args) == 0
    assert [item["env"]["CUDA_VISIBLE_DEVICES"] for item in launches] == [
        "0", "1", "0", "1", "0",
    ]
    assert all("--device cuda:0" in item["cmd"][2] for item in launches)
    assert all(item["env"]["AQH_R2_ALLOW_TRAINING"] == "1" for item in launches)

    schedule = tmp_path / "dag_daily_r3_faithful_schedule.jsonl"
    rows = [json.loads(line) for line in schedule.read_text().splitlines()]
    starts = [row for row in rows if row["event"] == "seed_start"]
    assert [(row["seed"], row["gpu_id"]) for row in starts] == [
        (990203, 0), (3407, 1), (1729, 0), (1447, 1), (42, 0),
    ]


def test_r3_checkpoint_verifier_proves_identity_chain_and_atomic_files(tmp_path, monkeypatch):
    trainer.configure_runtime("daily", "r3")
    monkeypatch.setattr(trainer, "CKPT_ROOT", tmp_path / "checkpoints")
    seed = 990203

    for year in (2017, 2018):
        path = trainer._ckpt_path(year, seed)
        manifest = {
            "variant": trainer.VARIANT,
            "path": "daily",
            "model_year": year,
            "seed": seed,
            "best_val_r2": 0.12,
            "best_epoch": 3,
            "warm_start": (
                "cold-start@2017" if year == 2017
                else f"warm-start←seed_{seed}.pt(42t)"
            ),
            "train_asof": f"{year - 1}-12-31",
            "label_cutoff": f"{year - 1}-12-31",
            "serving_start": f"{year}-01-01",
            "serving_end": f"{year}-12-31",
            "eligibility_policy": "server literal",
            "recipe": "faithful",
            "code_sha256": trainer._code_sha256(),
        }
        trainer._atomic_torch_save(
            {"state_dict": {"weight": torch.ones(1)}, "manifest": manifest}, path)
        assert not list(path.parent.glob(f"{path.name}.tmp.*"))

    assert trainer._verify_checkpoints([2017, 2018], [seed]) == 2

    bad = torch.load(trainer._ckpt_path(2018, seed), weights_only=False)
    bad["manifest"]["seed"] = 42
    trainer._atomic_torch_save(bad, trainer._ckpt_path(2018, seed))
    with pytest.raises(RuntimeError, match="manifest 身份不匹配"):
        trainer._verify_checkpoints([2017, 2018], [seed])


def test_r3_resume_lineage_repair_is_dry_run_first_and_tensor_preserving(tmp_path):
    trainer.configure_runtime("daily", "r3")
    seed = 42
    variant = trainer.VARIANT
    code_files = (EXPLORATION / "train_r2.py", EXPLORATION / "factor_r2.py")
    code_sha256 = trainer._code_sha256()
    root = tmp_path / "checkpoints" / "stage1" / variant

    def write_checkpoint(year: int, warm_start: str, value: float) -> Path:
        path = root / str(year) / f"seed_{seed}.pt"
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "state_dict": {
                "weight": torch.full((2, 3), value),
                "bias": torch.full((2,), -value),
            },
            "manifest": {
                "variant": variant,
                "path": "daily",
                "model_year": year,
                "seed": seed,
                "best_val_r2": 0.12,
                "best_epoch": 3,
                "warm_start": warm_start,
                "train_asof": f"{year - 1}-12-31",
                "label_cutoff": f"{year - 1}-12-31",
                "serving_start": f"{year}-01-01",
                "serving_end": f"{year}-12-31",
                "eligibility_policy": "server literal",
                "recipe": "faithful",
                "code_sha256": code_sha256,
            },
        }
        torch.save(payload, path)
        return path

    previous = write_checkpoint(2019, f"warm-start←seed_{seed}.pt(2t)", 1.0)
    target = write_checkpoint(2020, "resume@ep1", 2.0)
    original = torch.load(target, weights_only=False)
    original_bytes = target.read_bytes()

    dry_run = lineage_repair.repair_checkpoint(
        target, code_files=code_files, apply=False)
    assert dry_run["status"] == "validated"
    assert dry_run["previous_checkpoint"] == str(previous.resolve())
    assert dry_run["matched_tensor_count"] == 2
    assert target.read_bytes() == original_bytes
    assert not target.with_name(f"{target.name}.pre_lineage_repair").exists()

    applied = lineage_repair.repair_checkpoint(
        target, code_files=code_files, apply=True)
    assert applied["status"] == "repaired"
    repaired = torch.load(target, weights_only=False)
    assert repaired["manifest"]["warm_start"] == (
        f"warm-start←seed_{seed}.pt(2t;recovered-resume@ep1)"
    )
    assert repaired["manifest"]["lineage_repair"]["original_warm_start"] == (
        "resume@ep1"
    )
    assert repaired["manifest"]["code_sha256"] == code_sha256
    for key, value in original["state_dict"].items():
        assert torch.equal(repaired["state_dict"][key], value)
    backup = target.with_name(f"{target.name}.pre_lineage_repair")
    audit = target.with_name(f"{target.name}.lineage_repair.json")
    assert backup.read_bytes() == original_bytes
    assert json.loads(audit.read_text(encoding="utf-8"))["applied"] is True

    repeated = lineage_repair.repair_checkpoint(
        target, code_files=code_files, apply=True)
    assert repeated["status"] == "already_repaired"
    assert repeated["applied"] is False


def test_atomic_pack_save_uses_large_object_protocol_and_never_exposes_partial_file(
        tmp_path, monkeypatch):
    target = tmp_path / "pack_intraday.pt"
    calls = []

    def fake_save(payload, path, **kwargs):
        calls.append((payload, Path(path), kwargs))
        Path(path).write_bytes(b"complete")

    monkeypatch.setattr(trainer.torch, "save", fake_save)
    trainer._atomic_torch_save({"bars_rel": "synthetic"}, target, pickle_protocol=4)

    assert target.read_bytes() == b"complete"
    assert calls[0][2] == {"pickle_protocol": 4}
    assert not list(tmp_path.glob("pack_intraday.pt.tmp.*"))

    target.write_bytes(b"previous-good-pack")

    def failing_save(_payload, path, **_kwargs):
        Path(path).write_bytes(b"partial")
        raise OverflowError("synthetic large-object failure")

    monkeypatch.setattr(trainer.torch, "save", failing_save)
    with pytest.raises(OverflowError, match="large-object"):
        trainer._atomic_torch_save({"bars_rel": "synthetic"}, target, pickle_protocol=4)
    assert target.read_bytes() == b"previous-good-pack"
    assert not list(tmp_path.glob("pack_intraday.pt.tmp.*"))


def test_r3_launcher_assigns_all_15_seed_chains_once_across_two_h20():
    launcher = (
        ROOT / "factor/panyue/abcm_research/cloud_deploy/run_r3.sh"
    ).read_text(encoding="utf-8")
    normalized = launcher.replace("\\\n", " ")
    matches = re.findall(
        r'dag --path (weekly|daily|intraday) --round r3 --years "\$TRAIN_YEARS"\s*'
        r'--seeds ([0-9,]+) --max-parallel 1 --gpu-ids ([01])',
        normalized,
    )
    assert len(matches) == 9
    expected = set(fm.SEEDS)
    assigned: dict[str, dict[int, set[int]]] = {
        path: {0: set(), 1: set()} for path in ("weekly", "daily", "intraday")
    }
    for path, seeds, gpu in matches:
        subset = {int(seed) for seed in seeds.split(",")}
        assert not (assigned[path][0] | assigned[path][1]) & subset
        assigned[path][int(gpu)].update(subset)
    for path in assigned:
        assert assigned[path][0] | assigned[path][1] == expected
    assert sum(len(assigned[path][0]) for path in assigned) == 7
    assert sum(len(assigned[path][1]) for path in assigned) == 8
    assert "gpu0_worker0" in launcher and "gpu0_worker1" in launcher
    assert "gpu1_worker0" in launcher and "gpu1_worker1" in launcher
    assert "GPU 型号不是 H20" in launcher
    assert ".data 必须是 Lakebase 数据根软链接" in launcher
    assert 'export PYTHONPATH="$AQH_COMPAT_DIR:$PWD' in launcher
    assert "datetime.UTC is datetime.timezone.utc" in launcher
    assert "environment.txt" in launcher
    assert "TRAIN_YEARS=2017-2026" in launcher
    assert "FORMAL_YEARS=2018-2026" in launcher
    assert 'formal --path "$path" --round r3 --years "$FORMAL_YEARS"' in normalized
    assert 'verify --path "$path" --round r3 --years "$TRAIN_YEARS"' in normalized
    assert launcher.index("data-preflight --path") < launcher.index("nvidia-smi")
    assert launcher.index("data-preflight --path") < launcher.index("build-pack --path")
    assert launcher.index("build-pack --path") < launcher.index("dag --path")


def test_r3_launcher_fail_closes_dq_audit_and_final_artifact_gate():
    launcher = (
        ROOT / "factor/panyue/abcm_research/cloud_deploy/run_r3.sh"
    ).read_text(encoding="utf-8")

    audit_run = launcher.index('"$PY" -m quant_core.matrix --json audit')
    audit_parse = launcher.index('report.get("ok") is True')
    dq_run = launcher.index('"$PY" "$DQ_VALIDATOR" --matrix-root .data/matrix')
    gpu_probe = launcher.index("nvidia-smi")
    pack_build = launcher.index("build-pack --path")
    assert audit_run < audit_parse < dq_run < gpu_probe < pack_build
    assert '"$DQ_VALIDATOR" --matrix-root .data/matrix --report-root logs/dq_reports/dq' in launcher
    assert "set -euo pipefail" in launcher

    assert "expected_checkpoints" in launcher
    assert "expected_serving" in launcher
    assert "expected_formals" in launcher
    assert "pd.read_parquet(path)" in launcher
    assert "counts != (150, 300, 3)" in launcher
    assert "present_years != expected_years" in launcher
    assert 'frame.index.min() < pd.Timestamp("2018-01-01")' in launcher
    final_gate = launcher.index("final artifact gate PASS")
    complete = launcher.index("COMPLETE: 150 checkpoints + 300 serving files + 3 formal parquets")
    assert final_gate < complete


def test_aliyuncs_matrix_builder_is_personal_overlay_and_fail_closed():
    script = (
        ROOT / "factor/panyue/abcm_research/cloud_deploy/build_required_matrices.sh"
    ).read_text(encoding="utf-8")
    assert "set -euo pipefail" in script
    assert "build_required_matrices.lock" in script
    assert "AQH_EXPECTED_DATA_ROOT:-/lakebase/panyue/aqh-data" in script
    assert "ricequant_cn_cs_quote_30m_high_slot0 --force" in script.replace("\\\n", " ")
    assert "data-preflight --path intraday" in script
    assert "matrix_audit_after_build.json" in script
    assert "/lakebase/data" not in script
