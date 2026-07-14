"""US ABCM r2 对齐 A 股 ABCM r3 weekly 的快速确定性契约回归。"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch

ROOT = Path(__file__).resolve().parents[1]
US_EXPLORATION = ROOT / "factor" / "panyue" / "us_abcm_research" / "exploration"
ABCM_EXPLORATION = ROOT / "factor" / "panyue" / "abcm_research" / "exploration"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return module


us_fm = _load_module("_test_us_abcm_factor_r1", US_EXPLORATION / "factor_r1.py")
_previous_factor_r1 = sys.modules.get("factor_r1")
sys.modules["factor_r1"] = us_fm
try:
    trainer = _load_module("_test_us_abcm_train_r1", US_EXPLORATION / "train_r1.py")
    factor_runtime = _load_module(
        "_test_us_abcm_factor_runtime", US_EXPLORATION / "factor.py"
    )
finally:
    if _previous_factor_r1 is None:
        sys.modules.pop("factor_r1", None)
    else:
        sys.modules["factor_r1"] = _previous_factor_r1

r3_fm = _load_module("_test_abcm_r3_factor_r2", ABCM_EXPLORATION / "factor_r2.py")


def _scaler() -> np.ndarray:
    scaler = np.zeros(
        (4, us_fm.LOOKBACK, len(us_fm.FIELDS)), dtype=np.float32
    )
    scaler[0] = -1.0e6
    scaler[1] = 1.0e6
    scaler[3] = 1.0
    return scaler


def _small_pack() -> dict:
    dates = pd.bdate_range("2019-01-02", periods=3).to_numpy(
        dtype="datetime64[ns]"
    )
    symbols = np.asarray(["A", "B", "C"])
    shape = (len(dates), len(symbols))
    fields = np.arange(
        np.prod(shape) * len(us_fm.FIELDS), dtype=np.float32
    ).reshape(shape + (len(us_fm.FIELDS),))
    payload = {
        "schema_version": trainer.PACK_SCHEMA_VERSION,
        "path": trainer.PATH_NAME,
        "variant": trainer.VARIANT,
        "dates": dates,
        "symbols": symbols,
        "fields": fields,
        "close_adj": np.full(shape, 10.0, dtype=np.float32),
        "y_mse": np.full(shape, 0.25, dtype=np.float32),
        "y_rsq": np.full(shape, 0.75, dtype=np.float32),
        "y_eval": np.full(shape, 0.05, dtype=np.float32),
        "base_train_mask": np.ones(shape, dtype=bool),
        "feature_eligibility": np.ones(shape, dtype=bool),
        "scaler": _scaler(),
        "code_sha256": trainer._code_sha256(),
    }
    payload["pack_sha256"] = trainer._pack_content_sha256(payload)
    return payload


def test_weekly_model_state_and_output_match_abcm_r3() -> None:
    torch.manual_seed(20260713)
    expected = r3_fm.WeekFaithfulModel().eval()
    torch.manual_seed(20260713)
    actual = us_fm.UsAbcmModel().eval()

    expected_state = expected.state_dict()
    actual_state = actual.state_dict()
    assert list(actual_state) == list(expected_state)
    assert {
        key: tuple(value.shape) for key, value in actual_state.items()
    } == {
        key: tuple(value.shape) for key, value in expected_state.items()
    }
    for key in expected_state:
        torch.testing.assert_close(actual_state[key], expected_state[key])

    generator = torch.Generator().manual_seed(3407)
    x = torch.randn(
        8, us_fm.SEQ_LEN, len(us_fm.FIELDS), us_fm.GROUP_SIZE,
        generator=generator,
    )
    with torch.no_grad():
        expected_output = expected(x)
        actual_output = actual(x)
    assert set(actual_output) == set(expected_output)
    for key in expected_output:
        torch.testing.assert_close(
            actual_output[key], expected_output[key], rtol=1e-6, atol=1e-7
        )


def test_dual_10_20_label_loss_matches_r3_and_keeps_branches_separate() -> None:
    generator = torch.Generator().manual_seed(1729)
    n = 40
    alpha = torch.randn(n, us_fm.N_ALPHA, generator=generator)
    risk = torch.randn(n, us_fm.N_RISK, generator=generator)
    outputs = {
        "alpha": alpha,
        "risk": risk,
        "alpha_pred": alpha.mean(dim=1),
        "all_factors": torch.cat([alpha, risk], dim=1),
    }
    mask = torch.ones(n, dtype=torch.bool)
    y10 = torch.linspace(0.01, 0.99, n)
    y20 = torch.rand(n, generator=generator)

    actual = us_fm.abcm_loss(outputs, mask, y10, y20)
    expected = r3_fm.abcm_loss(outputs, mask, y10, y20)
    for key in ("total", "mse", "rsq", "orth"):
        assert torch.isfinite(actual[key])
        torch.testing.assert_close(actual[key], expected[key], rtol=1e-5, atol=1e-6)

    short_changed = us_fm.abcm_loss(outputs, mask, y10.flip(0), y20)
    long_changed = us_fm.abcm_loss(outputs, mask, y10, y20.roll(7))
    assert not torch.isclose(actual["mse"], short_changed["mse"])
    torch.testing.assert_close(actual["rsq"], short_changed["rsq"])
    torch.testing.assert_close(actual["orth"], short_changed["orth"])
    torch.testing.assert_close(actual["mse"], long_changed["mse"])
    assert not torch.isclose(actual["rsq"], long_changed["rsq"])
    torch.testing.assert_close(actual["orth"], long_changed["orth"])


def test_train_and_factor_share_code_and_pack_digest_and_reject_tamper(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert trainer._code_sha256() == factor_runtime._current_code_sha256()
    pack = _small_pack()
    assert trainer._pack_content_sha256(pack) == factor_runtime._pack_content_sha256(pack)

    tampered = copy.deepcopy(pack)
    tampered["fields"][0, 0, 0] += 1.0
    assert trainer._pack_content_sha256(tampered) != pack["pack_sha256"]
    assert factor_runtime._pack_content_sha256(tampered) != pack["pack_sha256"]

    pack_path = tmp_path / "tampered.pt"
    torch.save(tampered, pack_path)
    monkeypatch.setattr(trainer, "PACK_PATH", pack_path)
    with pytest.raises(ValueError, match="canonical 内容摘要"):
        trainer.load_pack()

    monkeypatch.setattr(factor_runtime, "PACK_PATH", pack_path)
    monkeypatch.setattr(factor_runtime, "_pack_cache", None)
    with pytest.raises(ValueError, match="canonical 内容摘要"):
        factor_runtime._load_pack()


def test_training_and_serving_masks_are_label_isolated() -> None:
    total = us_fm.LOOKBACK + 1
    symbols = np.asarray(["A", "B", "C", "D"])
    shape = (total, len(symbols))
    t = total - 1
    base = np.zeros(shape, dtype=bool)
    feature = np.zeros(shape, dtype=bool)
    base[t] = [True, False, True, False]
    feature[t] = [False, True, True, False]
    pack = {
        "dates": pd.bdate_range("2018-01-02", periods=total).to_numpy(),
        "symbols": symbols,
        "fields": np.ones(shape + (len(us_fm.FIELDS),), dtype=np.float32),
        "close_adj": np.full(shape, 10.0, dtype=np.float32),
        "y_mse": np.full(shape, np.nan, dtype=np.float32),
        "y_rsq": np.full(shape, np.nan, dtype=np.float32),
        "y_eval": np.full(shape, np.nan, dtype=np.float32),
        "base_train_mask": base,
        "feature_eligibility": feature,
        "scaler": _scaler(),
    }
    batch = trainer._batch_gpu(trainer._GpuPack(pack, torch.device("cpu")), t)
    assert batch is not None
    _, train_mask, serving_mask, _, _, y_eval = batch
    np.testing.assert_array_equal(train_mask.numpy(), base[t])
    np.testing.assert_array_equal(serving_mask.numpy(), feature[t])
    assert torch.isnan(y_eval).all()

    pack["y_mse"][:] = 1.0
    pack["y_rsq"][:] = 2.0
    pack["y_eval"][:] = 3.0
    changed = trainer._batch_gpu(trainer._GpuPack(pack, torch.device("cpu")), t)
    assert changed is not None
    np.testing.assert_array_equal(changed[1].numpy(), base[t])
    np.testing.assert_array_equal(changed[2].numpy(), feature[t])

    runtime_pack = {
        "_dates_day": pack["dates"].astype("datetime64[D]"),
        "_symbol_pos": {symbol: pos for pos, symbol in enumerate(symbols)},
        "_feature_eligibility_bool": feature,
    }
    actual_serving = factor_runtime._serving_eligibility(
        runtime_pack, pd.Timestamp(pack["dates"][t]), symbols.tolist()
    )
    np.testing.assert_array_equal(actual_serving, feature[t])


def _checkpoint_manifest(
        year: int, seed: int, pack: dict, previous: Path | None) -> dict:
    if previous is None:
        warm_start = f"cold-start@{trainer.FIRST_MODEL_YEAR}"
        previous_ref = None
        previous_sha256 = None
    else:
        warm_start = f"warm-start←seed_{seed}.pt(42t)"
        previous_ref = previous.relative_to(trainer.CKPT_ROOT).as_posix()
        previous_sha256 = trainer._sha256_file(previous)
    return {
        "schema_version": trainer.CHECKPOINT_SCHEMA_VERSION,
        "path": trainer.PATH_NAME,
        "variant": trainer.VARIANT,
        "model_year": year,
        "seed": seed,
        "code_sha256": trainer._code_sha256(),
        "pack_sha256": pack["pack_sha256"],
        "best_val_r2": 0.125,
        "best_epoch": 3,
        "initial_warm_start": warm_start,
        "resume_epoch": None,
        "previous_checkpoint": previous_ref,
        "previous_checkpoint_sha256": previous_sha256,
        "train_asof": f"{year - 1}-12-31",
        "label_cutoff": f"{year - 1}-12-31",
        "serving_start": f"{year}-01-01",
        "serving_end": f"{year}-12-31",
        "symbol_universe_asof": "2021-12-31",
        "eligibility_policy": trainer.ELIGIBILITY_POLICY,
        "scaler_path": trainer._stable_pack_reference(),
        "scaler_sha256": trainer._scaler_sha256(pack),
        "recipe": "US ABCM r2 r3-aligned weekly test fixture",
    }


def test_full_checkpoint_manifest_and_warm_start_fail_closed(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    checkpoint_root = tmp_path / "checkpoints"
    monkeypatch.setattr(trainer, "CKPT_ROOT", checkpoint_root)
    monkeypatch.setattr(factor_runtime, "CKPT_ROOT", checkpoint_root)
    seed = us_fm.SEEDS[0]
    scaler = _scaler()
    dates = np.asarray(
        ["2019-12-31", "2020-12-31", "2021-12-31"], dtype="datetime64[ns]"
    )
    pack = {
        "dates": dates,
        "_dates_day": dates.astype("datetime64[D]"),
        "scaler": scaler,
        "pack_sha256": "a" * 64,
    }
    assert trainer._required_checkpoint_manifest() == (
        factor_runtime._required_checkpoint_manifest()
    )

    cold_path = trainer._ckpt_path(trainer.FIRST_MODEL_YEAR, seed)
    cold_manifest = _checkpoint_manifest(
        trainer.FIRST_MODEL_YEAR, seed, pack, previous=None
    )
    trainer._atomic_torch_save(
        {"state_dict": {"weight": torch.ones(1)}, "manifest": cold_manifest},
        cold_path,
    )
    trainer._validate_checkpoint(cold_path, trainer.FIRST_MODEL_YEAR, seed, pack)
    factor_runtime._validate_checkpoint_manifest(
        cold_manifest, trainer.FIRST_MODEL_YEAR, seed, pack, cold_path
    )

    warm_year = trainer.FIRST_MODEL_YEAR + 1
    warm_path = trainer._ckpt_path(warm_year, seed)
    warm_manifest = _checkpoint_manifest(warm_year, seed, pack, previous=cold_path)
    trainer._atomic_torch_save(
        {"state_dict": {"weight": torch.ones(1)}, "manifest": warm_manifest},
        warm_path,
    )
    trainer._validate_checkpoint(warm_path, warm_year, seed, pack)
    factor_runtime._validate_checkpoint_manifest(
        warm_manifest, warm_year, seed, pack, warm_path
    )

    incomplete = dict(warm_manifest)
    incomplete.pop("recipe")
    with pytest.raises(ValueError, match="manifest 缺字段"):
        factor_runtime._validate_checkpoint_manifest(
            incomplete, warm_year, seed, pack, warm_path
        )

    drifted = dict(warm_manifest)
    drifted["initial_warm_start"] = f"cold-start@{warm_year}"
    trainer._atomic_torch_save(
        {"state_dict": {"weight": torch.ones(1)}, "manifest": drifted},
        warm_path,
    )
    with pytest.raises(ValueError, match="warm-start"):
        trainer._validate_checkpoint(warm_path, warm_year, seed, pack)
    with pytest.raises(ValueError, match="未承接"):
        factor_runtime._validate_checkpoint_manifest(
            drifted, warm_year, seed, pack, warm_path
        )


def test_factor_rejects_2019_preroll_at_publication_boundary(
        monkeypatch: pytest.MonkeyPatch) -> None:
    symbols = [f"S{index:03d}" for index in range(us_fm.MIN_CROSS_SECTION)]
    dates = pd.bdate_range(end="2019-12-31", periods=us_fm.LOOKBACK)
    close_frame = pd.DataFrame(10.0, index=dates, columns=symbols)
    fields = np.ones(
        (len(dates), len(symbols), len(us_fm.FIELDS)), dtype=np.float32
    )
    warnings: list[str] = []
    monkeypatch.setattr(factor_runtime, "_load_pack", lambda: {})
    monkeypatch.setattr(
        factor_runtime,
        "_build_fields",
        lambda _data, _pack: (
            fields, close_frame.to_numpy(dtype=np.float32), symbols, dates
        ),
    )
    monkeypatch.setattr(
        factor_runtime,
        "_load_models",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("2019 pre-roll 不应加载发布模型")
        ),
    )
    monkeypatch.setattr(factor_runtime, "_log_warning", warnings.append)

    score = factor_runtime.Factor().calc({us_fm.MX_CLOSE: close_frame})
    assert score.index.tolist() == symbols
    assert score.isna().all()
    assert warnings and "超出发布边界" in warnings[-1]


def test_p14_selftest_passes_via_direct_call() -> None:
    assert trainer.cmd_selftest(argparse.Namespace()) == 0
