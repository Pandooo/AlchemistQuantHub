#!/usr/bin/env python3
"""ABCM r3 独立 Stage-1 收口、数值标签、LONG 推理与双树 sidecar。

本文件故意不进入 ``train_r2.py::_code_sha256``。训练 pack/checkpoint 的事实源仍是
fingerprinted ``train_r2.py`` + ``factor_r2.py``；本 sidecar 只读取其已验证产物，
并把后处理自己的代码 SHA、输入 SHA、轴 SHA 和算法语义写入 manifest。

正式边界：checkpoint/内部 serving 2017--2026，研究候选只发布 2018--2026。
Stage-2 语义相互独立，不做二次混合：

* ``server_single_tree``：年度 OOS raw weak 先按五 seed 平均，再用固定 seed=42
  的 expanding 单树；仅紧邻训练年丢最后 12 个截面。
* ``huayuan_long_ensemble``：每个 (Y, seed) 用 Y checkpoint 重推 [Y-11, Y]，
  每 seed 一棵 LONG 树，最后五树预测算术平均；源码 ``<= valid_dates[-12]``
  实际丢最后 11 个有效交易日。
* R4 ``huayuan_short_ensemble``：复用上述 LONG chunk，每个目标月、每 seed
  用前 12 个自然月重训，执行同一字面 embargo，五 seed 预测算术平均；与
  LONG 各自发布 formal score。

用法（项目根为 cwd）：

  python factor/panyue/abcm_research/exploration/postprocess_r3.py \
      consolidate-stage1 --round r3
  python factor/panyue/abcm_research/exploration/postprocess_r3.py \
      build-label-cache --round r3 --device cuda:0
  python factor/panyue/abcm_research/exploration/postprocess_r3.py \
      long-infer --round r3 --path daily --model-years 2017-2026 --device cuda:0
  python factor/panyue/abcm_research/exploration/postprocess_r3.py \
      fit-server --round r3
  python factor/panyue/abcm_research/exploration/postprocess_r3.py \
      fit-huayuan --round r3
  python factor/panyue/abcm_research/exploration/postprocess_r3.py \
      aggregate-huayuan --round r3
  python factor/panyue/abcm_research/exploration/postprocess_r3.py \
      build-label-cache --round r4 --reuse-from-round r3
  python factor/panyue/abcm_research/exploration/postprocess_r3.py \
      fit-huayuan-short --round r4
  python factor/panyue/abcm_research/exploration/postprocess_r3.py \
      aggregate-huayuan-short --round r4
"""

from __future__ import annotations

import argparse
import contextlib
import gc
import hashlib
import hmac
import json
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch

EXPLORATION_DIR = Path(__file__).resolve().parent
RESEARCH_DIR = EXPLORATION_DIR.parent
ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(EXPLORATION_DIR) not in sys.path:
    sys.path.insert(0, str(EXPLORATION_DIR))

import factor_r2 as FM  # noqa: E402,N812
import train_r2 as TR  # noqa: E402,N812

SCHEMA_VERSION = 1
INTERNAL_YEARS = tuple(range(2017, 2027))
FORMAL_YEARS = tuple(range(2018, 2027))
SEEDS = tuple(int(seed) for seed in FM.SEEDS)
PATHS = ("weekly", "daily", "intraday")
SERVER_PATH_ORDER = ("daily", "intraday", "weekly")
HUAYUAN_PATH_ORDER = ("daily", "weekly", "intraday")
# 历史 R3 默认值保留给既有纯函数/测试；正式 R4 运行必须走 runtime manifest。
PATH_DIMS = {path: FM.N_ALPHA + FM.N_RISK for path in PATHS}
ALPHA_DIMS = {path: FM.N_ALPHA for path in PATHS}

_STAGE2_ATTESTATION_ENV = "AQH_R4_STAGE2_INPUT_ATTESTATION"
_STAGE2_ATTESTATION_KEY_ENV = "AQH_R4_STAGE2_ATTESTATION_KEY"
_STAGE2_LAUNCH_ID_ENV = "AQH_R4_STAGE2_LAUNCH_ID"
_STAGE2_MASTER_PID_ENV = "AQH_R4_STAGE2_MASTER_PID"
_STAGE2_WORK_ROOT_ENV = "AQH_R4_STAGE2_WORK_ROOT"
_STAGE2_ATTESTATION_KIND = "r4_stage2_parent_input_attestation"


@dataclass(frozen=True)
class HeadDims:
    alpha: int
    risk: int

    def __post_init__(self) -> None:
        if self.alpha <= 0 or self.risk <= 0:
            raise ValueError(f"head dims 必须为正数: {self}")

    @property
    def weak(self) -> int:
        return self.alpha + self.risk

    def as_dict(self) -> dict[str, int]:
        return {
            "alpha_dim": int(self.alpha),
            "risk_dim": int(self.risk),
            "weak_dim": int(self.weak),
        }


def _head_dims_from_manifest(
    manifest: Mapping[str, Any],
    *,
    context: str,
) -> HeadDims:
    """读取逐层 head 契约；仅旧 R3/纯函数 fixture 可回退 16+16。"""
    alpha = manifest.get("alpha_dim")
    risk = manifest.get("risk_dim")
    if alpha is None or risk is None:
        shape = manifest.get("shape")
        legacy_width = int(shape[-1]) if isinstance(shape, Sequence) and shape else None
        if manifest.get("round") == "r4" or legacy_width != FM.N_ALPHA + FM.N_RISK:
            raise ValueError(f"{context}: manifest 缺 alpha_dim/risk_dim")
        dims = HeadDims(FM.N_ALPHA, FM.N_RISK)
    else:
        dims = HeadDims(int(alpha), int(risk))
    weak = manifest.get("weak_dim", dims.weak)
    if int(weak) != dims.weak:
        raise ValueError(f"{context}: weak_dim={weak} != alpha+risk={dims.weak}")
    shape = manifest.get("shape")
    if isinstance(shape, Sequence) and shape and int(shape[-1]) != dims.weak:
        raise ValueError(f"{context}: shape[-1]={shape[-1]} != weak_dim={dims.weak}")
    return dims


def _path_head_dims(round_name: str, path: str) -> HeadDims:
    """从训练器运行时读取头宽；variant/round 绑定由训练器负责 fail-closed。"""
    with _trainer_runtime(path, round_name):
        return HeadDims(int(TR.ALPHA_COUNT), int(TR.RISK_COUNT))


def _round_head_contract(round_name: str) -> dict[str, HeadDims]:
    contract = {path: _path_head_dims(round_name, path) for path in PATHS}
    if len({(dims.alpha, dims.risk) for dims in contract.values()}) != 1:
        raise RuntimeError(f"三路 head dims 不一致: {contract}")
    return contract


def _round_head_dims(round_name: str) -> tuple[int, int]:
    dims = _round_head_contract(round_name)["weekly"]
    return dims.alpha, dims.risk


def _round_path_dims(round_name: str) -> dict[str, int]:
    return {path: dims.weak for path, dims in _round_head_contract(round_name).items()}


SERVER_TREE_PARAMS: dict[str, Any] = {
    "objective": "regression",
    "boosting_type": "gbdt",
    "num_leaves": 200,
    "min_data_in_leaf": 1000,
    "subsample": 0.5,
    "colsample_bytree": 0.8,
    "n_estimators": 200,
    "verbosity": -1,
    "seed": 42,
}
HUAYUAN_TREE_PARAMS: dict[str, Any] = {
    "objective": "regression",
    "boosting_type": "gbdt",
    "num_leaves": 200,
    "min_data_in_leaf": 1000,
    "subsample": 0.5,
    "colsample_bytree": 0.8,
    "verbose": -1,
    "learning_rate": 0.1,
}


def _log(message: str) -> None:
    print(f"[{time.strftime('%m-%d %H:%M:%S')}] {message}", flush=True)


def _round_dir(round_name: str) -> Path:
    override = os.environ.get("AQH_FACTOR_ROUND_DIR")
    if not override:
        return RESEARCH_DIR / "rounds" / round_name
    override_path = Path(override)
    # 单轮 override 常用于云端 launcher。跨轮 R4->R3 只读引用时必须解析到
    # 同一 rounds/ 下的兄弟目录，不能把两个 round 都误指向 override 本身。
    if override_path.name in {"r3", "r4"}:
        return override_path.parent / round_name
    return override_path


def _cache_root(round_name: str) -> Path:
    namespace = "postprocess_r4" if round_name == "r4" else "postprocess_r3"
    return _round_dir(round_name) / "cache" / namespace


def _result_root(round_name: str) -> Path:
    namespace = "stage2_huayuan" if round_name == "r4" else "source_tree_compare_v3_r2"
    return _round_dir(round_name) / "results" / namespace


def _label_root(round_name: str) -> Path:
    return _cache_root(round_name) / "labels" / "knn240_fwd10"


def _sha256_file(path: Path, chunk_size: int = 8 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _sha256_array(value: np.ndarray) -> str:
    array = np.asarray(value)
    digest = hashlib.sha256()
    digest.update(str(array.dtype).encode("ascii"))
    digest.update(json.dumps(list(array.shape)).encode("ascii"))
    if array.dtype.kind in {"O", "U", "S"}:
        encoded = json.dumps(
            array.astype(str).tolist(),
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        digest.update(encoded)
    else:
        contiguous = np.ascontiguousarray(array)
        # datetime64/timedelta64 的 PEP-3118 format 不能直接 cast memoryview；
        # 统一按原始字节视图哈希，同时保留上方 dtype/shape 前缀区分语义。
        digest.update(contiguous.view(np.uint8).reshape(-1))
    return digest.hexdigest()


def _json_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _postprocess_code_sha256() -> str:
    return _sha256_file(Path(__file__))


def _atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    """JSON 原子写；已存在时必须逐字段相等，防静默覆盖身份漂移。"""
    normalized = json.loads(json.dumps(payload, ensure_ascii=False, default=str))
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if existing != normalized:
            raise RuntimeError(f"manifest 已存在但内容漂移，拒绝覆盖: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_bytes(
            json.dumps(
                normalized,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            ).encode("utf-8")
        )
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _assert_frame_exact(actual: pd.DataFrame, expected: pd.DataFrame, context: str) -> None:
    try:
        pd.testing.assert_frame_equal(actual, expected, check_exact=True)
    except AssertionError as exc:
        raise RuntimeError(f"{context} 轴/数值漂移: {exc}") from exc


def _atomic_frame(
    path: Path,
    frame: pd.DataFrame,
    *,
    replace_existing: bool = False,
) -> None:
    """Parquet 幂等原子写；重跑会真读旧产物并逐位核对。"""
    if path.exists() and not replace_existing:
        _assert_frame_exact(pd.read_parquet(path), frame, str(path))
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        frame.to_parquet(tmp)
        _assert_frame_exact(pd.read_parquet(tmp), frame, f"temp {path}")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    _assert_frame_exact(pd.read_parquet(path), frame, f"final {path}")


def _atomic_npy(path: Path, array: np.ndarray) -> None:
    expected = np.asarray(array)
    if path.exists():
        actual = np.load(path, allow_pickle=False, mmap_mode="r")
        if (
            actual.shape != expected.shape
            or actual.dtype != expected.dtype
            or _sha256_array(actual) != _sha256_array(expected)
        ):
            raise RuntimeError(f"npy 已存在但内容漂移，拒绝覆盖: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        with tmp.open("wb") as handle:
            np.save(handle, expected, allow_pickle=False)
        actual = np.load(tmp, allow_pickle=False, mmap_mode="r")
        if actual.shape != expected.shape or actual.dtype != expected.dtype:
            raise RuntimeError(f"npy 临时文件 readback 失败: {tmp}")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def parse_years(spec: str | Sequence[int]) -> list[int]:
    if not isinstance(spec, str):
        years = [int(year) for year in spec]
    elif "-" in spec:
        start, end = spec.split("-", 1)
        years = list(range(int(start), int(end) + 1))
    else:
        years = [int(part) for part in spec.split(",") if part.strip()]
    if not years or years != sorted(set(years)):
        raise ValueError(f"年份必须非空、唯一、递增: {spec!r}")
    return years


def parse_ints(spec: str | None, default: Sequence[int]) -> list[int]:
    values = list(default) if not spec else [int(part) for part in spec.split(",") if part.strip()]
    if not values or len(set(values)) != len(values):
        raise ValueError(f"整数列表必须非空且唯一: {spec!r}")
    return values


@contextlib.contextmanager
def _trainer_runtime(path: str, round_name: str) -> Iterator[None]:
    old = (TR.RECIPE.path, TR.ROUND_NAME, TR.VARIANT)
    TR.configure_runtime(path, round_name)
    try:
        yield
    finally:
        TR.configure_runtime(old[0], old[1], old[2])


def _strict_mean_frames(frames: Sequence[pd.DataFrame], context: str) -> pd.DataFrame:
    if not frames:
        raise ValueError(f"{context}: 无输入 frame")
    reference = frames[0]
    ref_finite = np.isfinite(reference.to_numpy())
    for index, frame in enumerate(frames[1:], start=1):
        if not frame.index.equals(reference.index):
            raise ValueError(f"{context}: frame[{index}] 日期轴漂移")
        if not frame.columns.equals(reference.columns):
            raise ValueError(f"{context}: frame[{index}] 股票轴漂移")
        if not np.array_equal(np.isfinite(frame.to_numpy()), ref_finite):
            raise ValueError(f"{context}: frame[{index}] finite mask 漂移")
    result = reference.copy()
    for frame in frames[1:]:
        result = result + frame
    return result / len(frames)


# ---------------------------------------------------------------------------
# A. masked Stage-1 serving 收口
# ---------------------------------------------------------------------------


def consolidate_stage1(
    *,
    round_name: str = "r3",
    years: Sequence[int] = INTERNAL_YEARS,
    formal_years: Sequence[int] = FORMAL_YEARS,
    paths: Sequence[str] = PATHS,
    seeds: Sequence[int] = SEEDS,
) -> dict[str, Any]:
    years = parse_years(years)
    formal = set(parse_years(formal_years))
    if not formal.issubset(set(years)):
        raise ValueError("formal_years 必须是已验证 serving years 的子集")
    if min(formal) < 2018:
        raise ValueError("r3 formal 严禁包含 2018 年以前日期")
    result_root = _result_root(round_name) / "stage1"
    summary: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "round": round_name,
        "verified_years": years,
        "formal_years": sorted(formal),
        "paths": list(paths),
        "seeds": [int(seed) for seed in seeds],
        "outputs": {},
    }
    for path in paths:
        if path not in PATHS:
            raise ValueError(f"未知 path={path}")
        with _trainer_runtime(path, round_name):
            head_dims = HeadDims(int(TR.ALPHA_COUNT), int(TR.RISK_COUNT))
            pack = TR.load_pack()
            per_seed: dict[int, list[pd.DataFrame]] = {int(seed): [] for seed in seeds}
            source_hashes: dict[str, str] = {}
            year_ensembles: list[pd.DataFrame] = []
            for year in years:
                positions, expected_index, expected_columns = TR._expected_serving_axes(pack, year)
                expected_mask = np.asarray(
                    pack["feature_eligibility"],
                    dtype=bool,
                )[positions]
                seed_frames: list[pd.DataFrame] = []
                for seed in seeds:
                    frame = TR._read_validate_serving_pair(
                        year,
                        int(seed),
                        expected_index,
                        expected_columns,
                        expected_mask,
                    )
                    score_path = TR.SERVING_ROOT / str(year) / f"seed_{int(seed)}_score.parquet"
                    weak_path = TR.SERVING_ROOT / str(year) / f"seed_{int(seed)}_weak.npz"
                    source_hashes[str(score_path)] = _sha256_file(score_path)
                    source_hashes[str(weak_path)] = _sha256_file(weak_path)
                    if year in formal:
                        per_seed[int(seed)].append(frame)
                        seed_frames.append(frame)
                if year in formal:
                    year_ensembles.append(_strict_mean_frames(seed_frames, f"{path}/{year} path ensemble"))

            path_outputs: dict[str, Any] = {"seeds": {}}
            for seed, frames in per_seed.items():
                if len(frames) != len(formal):
                    raise RuntimeError(f"{path}/seed={seed}: formal 年份不完整 {len(frames)} != {len(formal)}")
                score = pd.concat(frames).sort_index()
                if score.index.has_duplicates or score.index.min().year < 2018:
                    raise RuntimeError(f"{path}/seed={seed}: formal 日期边界非法")
                out = result_root / path / f"seed_{seed}_score.parquet"
                _atomic_frame(out, score)
                path_outputs["seeds"][str(seed)] = {
                    "path": str(out),
                    "sha256": _sha256_file(out),
                    "shape": list(score.shape),
                    "axis_sha256": _json_sha256(
                        {
                            "dates": _sha256_array(score.index.to_numpy()),
                            "symbols": _sha256_array(score.columns.to_numpy()),
                        }
                    ),
                    "finite": int(np.isfinite(score.to_numpy()).sum()),
                }

            path_ensemble = pd.concat(year_ensembles).sort_index()
            if path_ensemble.index.min().year < 2018:
                raise RuntimeError(f"{path}: path ensemble 混入 2017")
            ensemble_out = result_root / path / "path_ensemble_score.parquet"
            _atomic_frame(ensemble_out, path_ensemble)
            path_outputs["ensemble"] = {
                "path": str(ensemble_out),
                "sha256": _sha256_file(ensemble_out),
                "shape": list(path_ensemble.shape),
                "finite": int(np.isfinite(path_ensemble.to_numpy()).sum()),
            }
            path_outputs["source_sha256"] = source_hashes
            path_outputs["variant"] = TR.VARIANT
            path_outputs["head_dims"] = head_dims.as_dict()
            path_outputs["pack_code_sha256"] = pack.get("provenance", {}).get("code_sha256")
            summary["outputs"][path] = path_outputs
            del pack, per_seed, year_ensembles
            gc.collect()

    summary["head_dims"] = {path: dict(summary["outputs"][path]["head_dims"]) for path in paths}
    summary["postprocess_code_sha256"] = _postprocess_code_sha256()
    summary["semantic"] = {
        "input": "150 masked serving pairs (3 paths x 5 seeds x 10 internal years)",
        "output": "15 formal full-period scores + 3 arithmetic path ensembles",
        "formal_boundary": "2018-01-01 onward; 2017 verified but never published",
        "aggregation": "arithmetic mean; no zscore",
    }
    _atomic_json(result_root / "manifest.json", summary)
    return summary


# ---------------------------------------------------------------------------
# B. KNN240 数值标签（共享 raw + Huayuan ddof=1 视图）
# ---------------------------------------------------------------------------


def daily_returns_ffill(close_adj: np.ndarray) -> np.ndarray:
    """逐列 ffill 后 no-fill pct_change，镜像 server pandas literal。"""
    return (
        pd.DataFrame(np.asarray(close_adj, dtype=np.float64))
        .ffill()
        .pct_change(fill_method=None)
        .to_numpy(dtype=np.float64)
    )


def forward_returns(close_adj: np.ndarray, horizon: int = 10) -> np.ndarray:
    """T+1 至 T+horizon+1；horizon=10 即 C[t+11]/C[t+1]-1。"""
    close = np.asarray(close_adj, dtype=np.float64)
    total, symbols = close.shape
    out = np.full((total, symbols), np.nan, dtype=np.float64)
    if total <= horizon + 1:
        return out
    with np.errstate(divide="ignore", invalid="ignore"):
        out[: total - horizon - 1] = close[horizon + 1 :] / close[1 : total - horizon] - 1.0
    return out


def knn240_labels_numpy(
    daily_returns: np.ndarray,
    fwd_returns: np.ndarray,
    *,
    corr_window: int = 240,
    top_k: int = 30,
) -> np.ndarray:
    """NumPy float64 权威小样本实现；无逐股 Python 循环。"""
    returns = np.asarray(daily_returns, dtype=np.float64)
    fwd = np.asarray(fwd_returns, dtype=np.float64)
    if returns.shape != fwd.shape or returns.ndim != 2:
        raise ValueError("daily_returns 与 fwd_returns 必须是同 shape 二维数组")
    if corr_window < 1 or top_k < 1:
        raise ValueError("corr_window/top_k 必须为正")
    total, n_symbols = fwd.shape
    out = np.full((total, n_symbols), np.nan, dtype=np.float64)
    for t in range(corr_window, total):
        window = returns[t - corr_window : t]
        valid_columns = ~np.isnan(window).any(axis=0)
        indices = np.where(valid_columns)[0]
        if len(indices) < top_k + 1:
            continue
        values = window[:, indices]
        centered = values - values.mean(axis=0, keepdims=True)
        normalized = centered / np.maximum(centered.std(axis=0, keepdims=True, ddof=0), 1e-12)
        corr = (normalized.T @ normalized) / corr_window
        np.fill_diagonal(corr, -np.inf)
        neighbors = np.argpartition(-corr, top_k, axis=1)[:, :top_k]
        current = fwd[t, indices]
        peers = current[neighbors]
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = np.nanmean(peers, axis=1)
            std = np.nanstd(peers, axis=1, ddof=0)
            ok = (std > 1e-12) & np.isfinite(current)
            values_out = np.where(
                ok,
                (current - mean) / np.where(std > 1e-12, std, 1.0),
                np.nan,
            )
        out[t, indices] = values_out
    return out.astype(np.float32)


def knn240_labels_torch(
    daily_returns: np.ndarray,
    fwd_returns: np.ndarray,
    *,
    device: str | torch.device = "cuda",
    corr_window: int = 240,
    top_k: int = 30,
    log_every: int = 100,
) -> np.ndarray:
    """torch float64 全相关矩阵实现；每个截面只回传最终一行标签。"""
    target = torch.device(device)
    returns_np = np.asarray(daily_returns, dtype=np.float64)
    fwd_np = np.asarray(fwd_returns, dtype=np.float64)
    if returns_np.shape != fwd_np.shape or returns_np.ndim != 2:
        raise ValueError("daily_returns 与 fwd_returns 必须是同 shape 二维数组")
    returns = torch.from_numpy(np.ascontiguousarray(returns_np)).to(target)
    fwd = torch.from_numpy(np.ascontiguousarray(fwd_np)).to(target)
    total, n_symbols = fwd.shape
    output = np.full((total, n_symbols), np.nan, dtype=np.float32)
    with torch.inference_mode():
        for t in range(corr_window, total):
            window = returns[t - corr_window : t]
            valid_columns = torch.isfinite(window).all(dim=0)
            indices = torch.where(valid_columns)[0]
            if int(indices.numel()) < top_k + 1:
                continue
            values = window[:, indices]
            centered = values - values.mean(dim=0, keepdim=True)
            std = torch.sqrt((centered * centered).mean(dim=0, keepdim=True))
            normalized = centered / torch.clamp(std, min=1e-12)
            corr = (normalized.transpose(0, 1) @ normalized) / corr_window
            corr.fill_diagonal_(float("-inf"))
            neighbors = torch.topk(
                corr,
                k=top_k,
                dim=1,
                largest=True,
                sorted=False,
            ).indices
            current = fwd[t, indices]
            peers = current[neighbors]
            peer_finite = torch.isfinite(peers)
            count = peer_finite.sum(dim=1)
            safe_peers = torch.where(peer_finite, peers, torch.zeros_like(peers))
            mean = safe_peers.sum(dim=1) / torch.clamp(count, min=1)
            centered_peer = torch.where(peer_finite, peers - mean[:, None], torch.zeros_like(peers))
            variance = (centered_peer * centered_peer).sum(dim=1) / torch.clamp(count, min=1)
            peer_std = torch.sqrt(variance)
            ok = (peer_std > 1e-12) & torch.isfinite(current)
            row = torch.full_like(current, float("nan"))
            row[ok] = (current[ok] - mean[ok]) / peer_std[ok]
            output[t, indices.cpu().numpy()] = row.float().cpu().numpy()
            if log_every and (t - corr_window + 1) % log_every == 0:
                _log(f"KNN label {t + 1}/{total}")
    del returns, fwd
    if target.type == "cuda":
        torch.cuda.empty_cache()
    return output


def cross_section_zscore_ddof1(
    values: np.ndarray,
    eligibility: np.ndarray | None = None,
) -> np.ndarray:
    """Huayuan ``groupby(date).transform(z_score)`` 的 pandas ddof=1 语义。"""
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 2:
        raise ValueError("values 必须为 date x symbol 二维数组")
    mask = np.isfinite(array)
    if eligibility is not None:
        eligible = np.asarray(eligibility, dtype=bool)
        if eligible.shape != array.shape:
            raise ValueError("eligibility shape 与 values 不一致")
        mask &= eligible
    count = mask.sum(axis=1, keepdims=True)
    safe = np.where(mask, array, 0.0)
    mean = safe.sum(axis=1, keepdims=True) / np.maximum(count, 1)
    centered = np.where(mask, array - mean, 0.0)
    variance = (centered * centered).sum(axis=1, keepdims=True) / np.maximum(count - 1, 1)
    std = np.sqrt(variance)
    valid_rows = (count >= 2) & (std > 0)
    output = np.full(array.shape, np.nan, dtype=np.float64)
    z = (array - mean) / np.where(std > 0, std, 1.0)
    output[mask & np.broadcast_to(valid_rows, mask.shape)] = z[mask & np.broadcast_to(valid_rows, mask.shape)]
    return output.astype(np.float32)


def prediction_mask(feature_eligibility: np.ndarray, _labels: np.ndarray | None = None) -> np.ndarray:
    """预测 mask 只复制 feature eligibility；第二参仅用于反前视回归测试。"""
    return np.asarray(feature_eligibility, dtype=bool).copy()


@dataclass(frozen=True)
class PackSnapshot:
    path: str
    variant: str
    pack_variant: str
    pack_path: str
    pack_file_sha256: str
    pack_file_size: int
    dates: np.ndarray
    symbols: np.ndarray
    close_adj: np.ndarray
    feature_eligibility: np.ndarray
    feat_day_available: np.ndarray
    base_train_mask: np.ndarray
    array_identity: Mapping[str, Mapping[str, Any]]
    provenance: Mapping[str, Any]


_PACK_COMMON_ARRAYS = frozenset(
    {
        "dates",
        "symbols",
        "close_adj",
        "y_mse",
        "y_rsq",
        "y_eval",
        "base_train_mask",
        "feat_day_available",
        "feature_eligibility",
        "scaler",
    }
)
_PACK_PATH_ARRAYS = {
    "weekly": frozenset({"fields"}),
    "daily": frozenset({"fields"}),
    "intraday": frozenset({"bars_rel", "minute_available"}),
}
_PACK_PROVENANCE_KEYS = frozenset(
    {
        "built_at",
        "code_sha256",
        "recipe",
        "matrices",
        "mask_recipe",
    }
)


def _canonical_json_value(value: Any, *, context: str) -> Any:
    """严格 JSON 规范化；身份字段出现隐式 ``str()`` 降级时直接拒绝。"""
    try:
        return json.loads(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{context} 含不可 JSON 序列化值") from exc


def _array_identity(value: Any, *, key: str) -> dict[str, Any]:
    if not isinstance(value, np.ndarray):
        raise ValueError(f"pack[{key!r}] 必须为 NumPy ndarray")
    if value.size == 0:
        raise ValueError(f"pack[{key!r}] 不得为空")
    return {
        "dtype": str(value.dtype),
        "shape": [int(item) for item in value.shape],
        "sha256": _sha256_array(value),
    }


def _pack_payload_identity(snapshot: PackSnapshot) -> dict[str, Any]:
    """排除 R4 runtime variant/path，只比较实际复用的 pack 内容身份。"""
    payload = {
        "identity_schema_version": 2,
        "declared_path": snapshot.path,
        "declared_pack_variant": snapshot.pack_variant,
        "arrays": dict(snapshot.array_identity),
        "provenance": dict(snapshot.provenance),
        "pack_file_sha256": snapshot.pack_file_sha256,
        "pack_file_size": int(snapshot.pack_file_size),
    }
    return {**payload, "identity_sha256": _json_sha256(payload)}


def _pack_snapshot(path: str, round_name: str) -> PackSnapshot:
    with _trainer_runtime(path, round_name):
        pack_path = Path(TR.PACK_PATH)
        before = pack_path.stat()
        pack = TR.load_pack()
        required_arrays = _PACK_COMMON_ARRAYS | _PACK_PATH_ARRAYS[path]
        missing_arrays = required_arrays - set(pack)
        if missing_arrays:
            raise ValueError(f"{round_name}/{path} pack 缺身份数组: {sorted(missing_arrays)}")
        array_keys = sorted(key for key, value in pack.items() if isinstance(value, np.ndarray))
        if not required_arrays.issubset(array_keys):
            invalid = sorted(required_arrays - set(array_keys))
            raise ValueError(f"{round_name}/{path} pack 数组类型非法: {invalid}")
        array_identity = {key: _array_identity(pack[key], key=key) for key in array_keys}
        provenance = pack.get("provenance")
        if not isinstance(provenance, Mapping):
            raise ValueError(f"{round_name}/{path} pack 缺完整 provenance")
        missing_provenance = _PACK_PROVENANCE_KEYS - set(provenance)
        if missing_provenance:
            raise ValueError(f"{round_name}/{path} pack provenance 缺字段: {sorted(missing_provenance)}")
        normalized_provenance = _canonical_json_value(dict(provenance), context=f"{round_name}/{path} pack provenance")
        file_sha256 = _sha256_file(pack_path)
        after = pack_path.stat()
        before_signature = (int(before.st_size), int(before.st_mtime_ns), int(before.st_ctime_ns))
        after_signature = (int(after.st_size), int(after.st_mtime_ns), int(after.st_ctime_ns))
        if before_signature != after_signature:
            raise RuntimeError(f"{round_name}/{path} pack 在身份计算期间发生变化: {pack_path}")
        snapshot = PackSnapshot(
            path=path,
            variant=TR.VARIANT,
            pack_variant=str(pack.get("variant")),
            pack_path=str(pack_path.resolve()),
            pack_file_sha256=file_sha256,
            pack_file_size=int(after.st_size),
            dates=np.asarray(pack["dates"]).copy(),
            symbols=np.asarray(pack["symbols"]).astype(str).copy(),
            close_adj=np.asarray(pack["close_adj"], dtype=np.float32).copy(),
            feature_eligibility=np.asarray(pack["feature_eligibility"], dtype=bool).copy(),
            feat_day_available=np.asarray(pack["feat_day_available"], dtype=bool).copy(),
            base_train_mask=np.asarray(pack["base_train_mask"], dtype=bool).copy(),
            array_identity=array_identity,
            provenance=normalized_provenance,
        )
        del pack
        gc.collect()
        return snapshot


def build_label_cache_from_arrays(
    close_adj: np.ndarray,
    dates: np.ndarray,
    symbols: np.ndarray,
    *,
    feature_union: np.ndarray,
    backend: str = "numpy",
    device: str | torch.device = "cpu",
    corr_window: int = 240,
    top_k: int = 30,
) -> dict[str, np.ndarray]:
    close = np.asarray(close_adj, dtype=np.float64)
    if close.shape != np.asarray(feature_union).shape:
        raise ValueError("close 与 feature_union shape 不一致")
    daily = daily_returns_ffill(close)
    fwd = forward_returns(close, horizon=10)
    if backend == "numpy":
        server = knn240_labels_numpy(daily, fwd, corr_window=corr_window, top_k=top_k)
    elif backend == "torch":
        server = knn240_labels_torch(daily, fwd, device=device, corr_window=corr_window, top_k=top_k)
    else:
        raise ValueError(f"未知 backend={backend}")
    huayuan = cross_section_zscore_ddof1(server, feature_union)
    return {
        "dates": np.asarray(dates),
        "symbols": np.asarray(symbols).astype(str),
        "server_y_neu": server.astype(np.float32, copy=False),
        "huayuan_y_neu": huayuan.astype(np.float32, copy=False),
        "feature_union": np.asarray(feature_union, dtype=bool),
    }


def _validate_label_pack_snapshots(
    snapshots: Mapping[str, PackSnapshot],
) -> PackSnapshot:
    """复用数值标签前，验证三路 pack 的共享轴与日频底座逐位一致。"""
    if set(snapshots) != set(PATHS):
        raise RuntimeError(f"label pack 三路集合漂移: {sorted(snapshots)} != {sorted(PATHS)}")
    daily = snapshots["daily"]
    for path, snapshot in snapshots.items():
        if not np.array_equal(snapshot.dates, daily.dates):
            raise RuntimeError(f"{path} pack 日期轴与 daily 漂移")
        if not np.array_equal(snapshot.symbols, daily.symbols):
            raise RuntimeError(f"{path} pack 股票轴与 daily 漂移")
        if not np.array_equal(snapshot.close_adj, daily.close_adj, equal_nan=True):
            raise RuntimeError(f"{path} pack close_adj 与 daily 漂移")
        if not np.array_equal(snapshot.feat_day_available, daily.feat_day_available):
            raise RuntimeError(f"{path} pack day/base eligibility 漂移")
    return daily


def build_label_cache(
    *,
    round_name: str = "r3",
    backend: str = "torch",
    device: str | torch.device = "cuda",
    corr_window: int = 240,
    top_k: int = 30,
    close_source: str = "matrix",
) -> dict[str, Any]:
    if round_name == "r4":
        raise RuntimeError("R4 禁止重算数值标签；请显式 reuse_label_cache(r4 <- r3)")
    snapshots = {path: _pack_snapshot(path, round_name) for path in PATHS}
    daily = _validate_label_pack_snapshots(snapshots)

    if close_source == "matrix":
        close = TR._load_wide(TR.MX_CLOSE)
        adj = TR._load_wide(TR.MX_ADJ)
        index = pd.DatetimeIndex(daily.dates)
        columns = list(daily.symbols)
        close_adj = close.reindex(index=index, columns=columns).to_numpy(dtype=np.float64) * adj.reindex(
            index=index, columns=columns
        ).to_numpy(dtype=np.float64)
        if not np.array_equal(close_adj.astype(np.float32), daily.close_adj, equal_nan=True):
            raise RuntimeError("matrix 重建 close_adj 与 pack float32 投影不一致")
    elif close_source == "pack":
        close_adj = daily.close_adj.astype(np.float64)
    else:
        raise ValueError("close_source 只接受 matrix/pack")

    union = np.zeros_like(daily.feature_eligibility, dtype=bool)
    for snapshot in snapshots.values():
        union |= snapshot.feature_eligibility

    cache = build_label_cache_from_arrays(
        close_adj,
        daily.dates,
        daily.symbols,
        feature_union=union,
        backend=backend,
        device=device,
        corr_window=corr_window,
        top_k=top_k,
    )
    server = cache["server_y_neu"]
    expected_day_train = np.isfinite(server) & daily.feat_day_available
    for path in ("daily", "weekly"):
        if not np.array_equal(expected_day_train, snapshots[path].base_train_mask):
            raise RuntimeError(f"KNN 数值 finite mask 与 {path} pack base_train_mask 不一致")
    intraday_expected = expected_day_train & snapshots["intraday"].feature_eligibility
    if not np.array_equal(intraday_expected, snapshots["intraday"].base_train_mask):
        raise RuntimeError("KNN 数值 finite mask 与 intraday base_train_mask 不一致")

    root = _label_root(round_name)
    for key in ("dates", "symbols", "server_y_neu", "huayuan_y_neu", "feature_union"):
        _atomic_npy(root / f"{key}.npy", cache[key])
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "kind": "knn240_fwd10_numeric_labels",
        "round": round_name,
        "backend": backend,
        "device": str(device),
        "close_source": close_source,
        "corr_window": corr_window,
        "top_k": top_k,
        "semantics": {
            "daily_returns": "close.ffill().pct_change(fill_method=None)",
            "neighbor_window": "[t-240,t-1], complete columns only",
            "neighbor_select": "exclude self; top30 Pearson corr",
            "server_label": "(fwd10-self - nanmean(peer fwd10))/nanstd(ddof=0)",
            "huayuan_label": "server label daily cs-zscore ddof=1 on three-path feature union",
            "prediction_mask": "feature-only; labels forbidden",
        },
        "axes": {
            "shape": list(server.shape),
            "dates_sha256": _sha256_array(cache["dates"]),
            "symbols_sha256": _sha256_array(cache["symbols"]),
        },
        "arrays": {key: {"sha256": _sha256_file(root / f"{key}.npy")} for key in cache},
        "pack_code_sha256": dict(daily.provenance.get("code_sha256", {})),
        "pack_identity": {path: _snapshot_identity(snapshot) for path, snapshot in snapshots.items()},
        "postprocess_code_sha256": _postprocess_code_sha256(),
        "sample_counts": {
            "server_finite": int(np.isfinite(server).sum()),
            "huayuan_finite": int(np.isfinite(cache["huayuan_y_neu"]).sum()),
        },
    }
    _atomic_json(root / "manifest.json", manifest)
    return manifest


@dataclass(frozen=True)
class LabelCache:
    dates: np.ndarray
    symbols: np.ndarray
    server_y_neu: np.ndarray
    huayuan_y_neu: np.ndarray
    feature_union: np.ndarray
    manifest: Mapping[str, Any]

    def positions(self, dates: np.ndarray) -> np.ndarray:
        source = pd.Index(pd.to_datetime(self.dates))
        wanted = pd.Index(pd.to_datetime(dates))
        positions = source.get_indexer(wanted)
        if (positions < 0).any():
            missing = wanted[positions < 0][:5].tolist()
            raise ValueError(f"label cache 缺日期: {missing}")
        return positions


_LABEL_ARRAY_KEYS = (
    "dates",
    "symbols",
    "server_y_neu",
    "huayuan_y_neu",
    "feature_union",
)


def _snapshot_identity(snapshot: PackSnapshot) -> dict[str, Any]:
    return {
        "path": snapshot.path,
        "runtime_variant": snapshot.variant,
        "pack_variant": snapshot.pack_variant,
        "pack_path": snapshot.pack_path,
        "dates_sha256": _sha256_array(snapshot.dates),
        "symbols_sha256": _sha256_array(snapshot.symbols),
        "close_adj_sha256": _sha256_array(snapshot.close_adj),
        "feature_eligibility_sha256": _sha256_array(snapshot.feature_eligibility),
        "feat_day_available_sha256": _sha256_array(snapshot.feat_day_available),
        "base_train_mask_sha256": _sha256_array(snapshot.base_train_mask),
        "payload_identity": _pack_payload_identity(snapshot),
    }


_LABEL_PACK_IDENTITY_SIDECAR = "pack_identity_upgrade.json"


def _current_pack_identity(round_name: str) -> dict[str, Any]:
    return {path: _snapshot_identity(_pack_snapshot(path, round_name)) for path in PATHS}


def _resolve_label_pack_identity(
    root: Path,
    manifest: Mapping[str, Any],
) -> Mapping[str, Any]:
    """读取 inline v2 身份或既有的不可变迁移 sidecar。

    该读取器不会创建或更新 sidecar。R4 复用旧 R3 label 时若两者都不存在，
    确定性重算证明只能写入 R4 reference manifest，R3 namespace 保持物理只读。
    """
    inline = manifest.get("pack_identity")
    if isinstance(inline, Mapping):
        return inline
    sidecar_path = root / _LABEL_PACK_IDENTITY_SIDECAR
    if not sidecar_path.is_file():
        raise RuntimeError(
            "旧 R3 label manifest 缺完整 pack_identity；不得直接补签。"
            "请通过 R4 reuse 入口在当前 R3 pack 上 deterministic 重算并逐数组验证，"
            "证明只允许落 R4 reference namespace"
        )
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    expected_keys = {
        "schema_version",
        "kind",
        "round",
        "source_manifest_sha256",
        "source_arrays",
        "pack_identity",
        "verification",
        "verification_backend",
        "verification_device",
        "created_by_postprocess_code_sha256",
    }
    if (
        set(sidecar) != expected_keys
        or sidecar.get("schema_version") != SCHEMA_VERSION
        or sidecar.get("kind") != "knn240_label_pack_identity_upgrade"
        or sidecar.get("round") != manifest.get("round")
        or sidecar.get("source_manifest_sha256") != _sha256_file(root / "manifest.json")
        or sidecar.get("source_arrays") != manifest.get("arrays")
        or not isinstance(sidecar.get("pack_identity"), Mapping)
        or sidecar.get("verification") != "deterministic recompute; exact equality for all five arrays"
        or sidecar.get("verification_backend") != manifest.get("backend")
        or sidecar.get("verification_device") is not None
        and not isinstance(sidecar.get("verification_device"), str)
        or not _is_sha256(sidecar.get("created_by_postprocess_code_sha256"))
    ):
        raise RuntimeError(f"label pack identity 迁移 sidecar 身份漂移: {sidecar_path}")
    return sidecar["pack_identity"]


def _assert_pack_identity_current(
    *,
    root: Path,
    manifest: Mapping[str, Any],
    round_name: str,
    current: Mapping[str, Any] | None = None,
) -> Mapping[str, Any]:
    attested = _resolve_label_pack_identity(root, manifest)
    current_identity = _current_pack_identity(round_name) if current is None else current
    if attested != current_identity:
        raise RuntimeError(f"{round_name} label cache 绑定的 pack identity 与当前 pack 漂移")
    return attested


def _legacy_pack_identity_matches_current(
    legacy: Mapping[str, Any],
    current: Mapping[str, Any],
) -> bool:
    """只接受字段完整且逐项匹配当前 pack 的 pre-v2 身份。"""
    if set(legacy) != set(PATHS) or set(current) != set(PATHS):
        return False
    required = {
        "path",
        "pack_path",
        "dates_sha256",
        "symbols_sha256",
        "close_adj_sha256",
        "feature_eligibility_sha256",
        "feat_day_available_sha256",
        "base_train_mask_sha256",
    }
    for path in PATHS:
        old = legacy.get(path)
        now = current.get(path)
        if not isinstance(old, Mapping) or not isinstance(now, Mapping):
            return False
        if "payload_identity" in old or not required.issubset(old):
            return False
        aliases = {
            "variant": "runtime_variant",
        }
        for key, value in old.items():
            current_key = aliases.get(key, key)
            if current_key not in now or value != now[current_key]:
                return False
    return True


def _validate_owned_label_manifest(
    *,
    root: Path,
    manifest: Mapping[str, Any],
    expected_round: str,
) -> None:
    arrays = manifest.get("arrays")
    axes = manifest.get("axes")
    if (
        manifest.get("schema_version") != SCHEMA_VERSION
        or manifest.get("kind") != "knn240_fwd10_numeric_labels"
        or manifest.get("round") != expected_round
        or manifest.get("backend") not in {"numpy", "torch"}
        or manifest.get("close_source") not in {"pack", "matrix"}
        or int(manifest.get("corr_window", -1)) != 240
        or int(manifest.get("top_k", -1)) != 30
        or not isinstance(arrays, Mapping)
        or set(arrays) != set(_LABEL_ARRAY_KEYS)
        or not isinstance(axes, Mapping)
        or set(axes) != {"shape", "dates_sha256", "symbols_sha256"}
    ):
        raise RuntimeError(f"owned label manifest 语义/字段漂移: {root / 'manifest.json'}")
    shape = axes.get("shape")
    if (
        not isinstance(shape, list)
        or len(shape) != 2
        or any(not isinstance(value, int) or value <= 0 for value in shape)
        or not _is_sha256(axes.get("dates_sha256"))
        or not _is_sha256(axes.get("symbols_sha256"))
    ):
        raise RuntimeError(f"owned label manifest axes 非法: {root / 'manifest.json'}")
    for key in _LABEL_ARRAY_KEYS:
        metadata = arrays.get(key)
        if not isinstance(metadata, Mapping) or not _is_sha256(metadata.get("sha256")):
            raise RuntimeError(f"owned label manifest array 身份非法: {key} @ {root}")


def _stage2_attestation_key(value: str) -> bytes:
    if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
        raise RuntimeError("R4 Stage-2 attestation key 必须是 256-bit 小写十六进制")
    return bytes.fromhex(value)


def _stage2_attestation_signature(payload: Mapping[str, Any], key: str) -> str:
    encoded = json.dumps(
        dict(payload),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hmac.new(_stage2_attestation_key(key), encoded, hashlib.sha256).hexdigest()


def _file_stat_token(path: Path) -> dict[str, int]:
    resolved = path.resolve(strict=True)
    if not resolved.is_file():
        raise RuntimeError(f"Stage-2 attestation 输入不是普通文件: {resolved}")
    stat = resolved.stat()
    return {
        "device": int(stat.st_dev),
        "inode": int(stat.st_ino),
        "size": int(stat.st_size),
        "mtime_ns": int(stat.st_mtime_ns),
        "ctime_ns": int(stat.st_ctime_ns),
    }


def _attest_input_file(path: Path, *, role: str, expected_sha256: str) -> dict[str, Any]:
    """在父进程完整语义验证后对单个输入再做一次竞态安全的文件快照。"""
    if not _is_sha256(expected_sha256):
        raise RuntimeError(f"Stage-2 {role} 预期 SHA256 非法")
    resolved = path.resolve(strict=True)
    before = _file_stat_token(resolved)
    actual_sha256 = _sha256_file(resolved)
    after = _file_stat_token(resolved)
    if before != after:
        raise RuntimeError(f"Stage-2 {role} 在 attestation 哈希期间发生变化: {resolved}")
    if actual_sha256 != expected_sha256:
        raise RuntimeError(f"Stage-2 {role} SHA256 与已完整验证的 manifest 不一致: {resolved}")
    return {
        "role": role,
        "path": str(resolved),
        "sha256": actual_sha256,
        "stat": after,
    }


def _verify_attested_input_file(
    record: Mapping[str, Any],
    *,
    role: str,
    expected_sha256: str,
    verify_content_sha256: bool,
) -> Path:
    expected_keys = {"role", "path", "sha256", "stat"}
    if (
        set(record) != expected_keys
        or record.get("role") != role
        or record.get("sha256") != expected_sha256
        or not _is_sha256(record.get("sha256"))
        or not isinstance(record.get("stat"), Mapping)
    ):
        raise RuntimeError(f"Stage-2 attestation {role} SHA token/字段漂移")
    path = Path(str(record["path"]))
    if not path.is_absolute() or str(path.resolve(strict=True)) != str(path):
        raise RuntimeError(f"Stage-2 attestation {role} 路径不是 canonical absolute path")
    expected_stat = record["stat"]
    if set(expected_stat) != {"device", "inode", "size", "mtime_ns", "ctime_ns"}:
        raise RuntimeError(f"Stage-2 attestation {role} stat token 字段漂移")
    if _file_stat_token(path) != expected_stat:
        raise RuntimeError(f"Stage-2 attestation {role} stat token 过期: {path}")
    if verify_content_sha256 and _sha256_file(path) != expected_sha256:
        raise RuntimeError(f"Stage-2 attestation {role} 内容 SHA256 过期: {path}")
    return path


def _stage2_expected_input_files(
    reference_manifest_path: Path,
    reference_manifest: Mapping[str, Any],
) -> tuple[dict[str, tuple[Path, str]], Mapping[str, Any]]:
    source_manifest_path = Path(str(reference_manifest.get("source_manifest_path", "")))
    if not source_manifest_path.is_absolute():
        source_manifest_path = (ROOT / source_manifest_path).resolve(strict=False)
    source_manifest_path = source_manifest_path.resolve(strict=True)
    if _sha256_file(source_manifest_path) != reference_manifest.get("source_manifest_sha256"):
        raise RuntimeError("R4 Stage-2 source label manifest SHA 漂移")
    source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
    _validate_owned_label_manifest(
        root=source_manifest_path.parent,
        manifest=source_manifest,
        expected_round="r3",
    )
    if source_manifest.get("arrays") != reference_manifest.get("source_arrays"):
        raise RuntimeError("R4 Stage-2 source label arrays 投影漂移")

    expected: dict[str, tuple[Path, str]] = {
        "reference_manifest": (
            reference_manifest_path.resolve(strict=True),
            _sha256_file(reference_manifest_path),
        ),
        "source_manifest": (
            source_manifest_path,
            str(reference_manifest["source_manifest_sha256"]),
        ),
    }
    for key in _LABEL_ARRAY_KEYS:
        metadata = source_manifest["arrays"][key]
        expected[f"label_array:{key}"] = (
            source_manifest_path.parent / f"{key}.npy",
            str(metadata["sha256"]),
        )

    pack_identity = reference_manifest.get("pack_identity")
    if not isinstance(pack_identity, Mapping) or set(pack_identity) != {"target", "source"}:
        raise RuntimeError("R4 Stage-2 reference pack identity 漂移")
    for scope in ("target", "source"):
        scoped = pack_identity.get(scope)
        if not isinstance(scoped, Mapping) or set(scoped) != set(PATHS):
            raise RuntimeError(f"R4 Stage-2 reference {scope} pack 集合漂移")
        for path_name in PATHS:
            identity = scoped[path_name]
            payload = identity.get("payload_identity") if isinstance(identity, Mapping) else None
            pack_path = identity.get("pack_path") if isinstance(identity, Mapping) else None
            if (
                not isinstance(payload, Mapping)
                or not isinstance(pack_path, str)
                or not _is_sha256(payload.get("pack_file_sha256"))
                or int(payload.get("pack_file_size", -1)) <= 0
            ):
                raise RuntimeError(f"R4 Stage-2 {scope}/{path_name} pack file identity 非法")
            expected[f"pack:{scope}:{path_name}"] = (
                Path(pack_path),
                str(payload["pack_file_sha256"]),
            )
    return expected, source_manifest


def prepare_stage2_input_attestation(
    *,
    round_name: str,
    launch_id: str,
    master_pid: int,
    work_root: Path,
    output: Path,
    key: str,
    target_years: Sequence[int],
    year_workers: int,
) -> dict[str, Any]:
    """ECS master 一次性完整验证并签发 launch-scoped HMAC 完整性令牌。

    威胁模型是可信代码/worker 下的并发、陈旧状态与磁盘篡改；worker
    逐项核验 stat/SHA token，但本机制不声称防御持有共享 key 的恶意 worker。
    """
    if round_name != "r4":
        raise ValueError("Stage-2 input attestation 仅允许 R4")
    if (
        not launch_id
        or len(launch_id) > 80
        or any(
            character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-"
            for character in launch_id
        )
    ):
        raise ValueError("Stage-2 launch id 非法")
    if int(master_pid) <= 1:
        raise ValueError("Stage-2 master PID 非法")
    try:
        os.kill(int(master_pid), 0)
    except OSError as exc:
        raise RuntimeError(f"Stage-2 master PID 不存在: {master_pid}") from exc
    _stage2_attestation_key(key)
    resolved_work_root = work_root.resolve(strict=True)
    resolved_output = output.resolve(strict=False)
    if not resolved_work_root.is_dir() or resolved_output.parent != resolved_work_root:
        raise RuntimeError("Stage-2 attestation 必须直接写入本次 work root")

    # 这一步仍执行旧的全部严格门禁；快速路径只对随后的 worker 开放。
    labels = load_label_cache(round_name, use_stage2_attestation=False)
    reference_manifest_path = _label_root(round_name) / "manifest.json"
    reference_manifest = json.loads(reference_manifest_path.read_text(encoding="utf-8"))
    if dict(labels.manifest) != reference_manifest:
        raise RuntimeError("R4 Stage-2 父进程验证结果与磁盘 reference manifest 漂移")
    expected_files, source_manifest = _stage2_expected_input_files(reference_manifest_path, reference_manifest)
    records = {
        role: _attest_input_file(path, role=role, expected_sha256=sha256)
        for role, (path, sha256) in sorted(expected_files.items())
    }

    targets = parse_years(target_years)
    if min(targets) < 2018 or year_workers < 1 or year_workers > len(targets):
        raise ValueError("Stage-2 target years/year workers 非法")
    dates = pd.DatetimeIndex(pd.to_datetime(labels.dates))
    symbol_count = int(len(labels.symbols))
    head_dims = reference_manifest.get("head_dims")
    if not isinstance(head_dims, Mapping) or set(head_dims) != set(PATHS):
        raise RuntimeError("R4 Stage-2 head_dims 缺失")
    combined_dim = sum(int(head_dims[path]["weak_dim"]) for path in HUAYUAN_PATH_ORDER)
    if combined_dim != 48:
        raise RuntimeError(f"R4 Stage-2 combined weak width {combined_dim} != 48")
    upper_bytes_by_year: dict[str, int] = {}
    for year in targets:
        history_dates = int(
            np.asarray((dates >= pd.Timestamp(f"{year - 11}-01-01")) & (dates < pd.Timestamp(f"{year}-01-01"))).sum()
        )
        # x float32 + y float32；两个 npy header 给 8 KiB 的保守上界。
        upper_bytes_by_year[str(year)] = history_dates * symbol_count * (combined_dim + 1) * 4 + 8192
    batch_upper_bytes = 0
    for offset in range(0, len(targets), year_workers):
        batch_upper_bytes = max(
            batch_upper_bytes,
            sum(upper_bytes_by_year[str(year)] for year in targets[offset : offset + year_workers]),
        )
    required_bytes = (batch_upper_bytes * 5 + 3) // 4 + (1 << 30)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "kind": _STAGE2_ATTESTATION_KIND,
        "round": round_name,
        "launch_id": launch_id,
        "master_pid": int(master_pid),
        "created_at_ns": int(time.time_ns()),
        "postprocess_code_sha256": _postprocess_code_sha256(),
        "label_manifest_sha256": _json_sha256(dict(reference_manifest)),
        "source_label_manifest_sha256": _json_sha256(dict(source_manifest)),
        "work_root": str(resolved_work_root),
        "files": records,
        "scratch": {
            "target_years": targets,
            "year_workers": int(year_workers),
            "combined_feature_dim": int(combined_dim),
            "symbol_count": symbol_count,
            "memmap_upper_bytes_by_year": upper_bytes_by_year,
            "max_batch_memmap_upper_bytes": int(batch_upper_bytes),
            "required_bytes_with_25pct_margin_and_1g_reserve": int(required_bytes),
        },
    }
    attestation = {**payload, "hmac_sha256": _stage2_attestation_signature(payload, key)}
    _atomic_json(resolved_output, attestation)
    os.chmod(resolved_output, 0o400)
    return attestation


def _load_stage2_attested_label_cache(
    *,
    attestation_path: Path,
    key: str,
    launch_id: str,
    master_pid: int,
    work_root: Path,
    require_node_local: bool,
) -> LabelCache:
    resolved_work_root = work_root.resolve(strict=True)
    if require_node_local and not str(resolved_work_root).startswith("/dev/shm/"):
        raise RuntimeError("R4 Stage-2 work root 必须位于 node-local /dev/shm")
    resolved_attestation = attestation_path.resolve(strict=True)
    if resolved_attestation.parent != resolved_work_root:
        raise RuntimeError("R4 Stage-2 attestation 不属于本次 work root")
    attestation = json.loads(resolved_attestation.read_text(encoding="utf-8"))
    expected_keys = {
        "schema_version",
        "kind",
        "round",
        "launch_id",
        "master_pid",
        "created_at_ns",
        "postprocess_code_sha256",
        "label_manifest_sha256",
        "source_label_manifest_sha256",
        "work_root",
        "files",
        "scratch",
        "hmac_sha256",
    }
    if set(attestation) != expected_keys:
        raise RuntimeError("R4 Stage-2 attestation 字段集漂移")
    signature = attestation.pop("hmac_sha256", None)
    expected_signature = _stage2_attestation_signature(attestation, key)
    if not isinstance(signature, str) or not hmac.compare_digest(signature, expected_signature):
        raise RuntimeError("R4 Stage-2 attestation HMAC 无效")
    if (
        attestation.get("schema_version") != SCHEMA_VERSION
        or attestation.get("kind") != _STAGE2_ATTESTATION_KIND
        or attestation.get("round") != "r4"
        or attestation.get("launch_id") != launch_id
        or int(attestation.get("master_pid", -1)) != int(master_pid)
        or attestation.get("work_root") != str(resolved_work_root)
        or attestation.get("postprocess_code_sha256") != _postprocess_code_sha256()
        or int(attestation.get("created_at_ns", -1)) <= 0
        or int(attestation.get("created_at_ns", -1)) > time.time_ns()
    ):
        raise RuntimeError("R4 Stage-2 attestation launch/PID/code 过期")
    try:
        os.kill(int(master_pid), 0)
    except OSError as exc:
        raise RuntimeError("R4 Stage-2 attestation master PID 已退出") from exc

    files = attestation.get("files")
    if not isinstance(files, Mapping):
        raise RuntimeError("R4 Stage-2 attestation files 非法")
    reference_record = files.get("reference_manifest")
    if not isinstance(reference_record, Mapping):
        raise RuntimeError("R4 Stage-2 attestation 缺 reference manifest")
    reference_path = _verify_attested_input_file(
        reference_record,
        role="reference_manifest",
        expected_sha256=str(reference_record.get("sha256")),
        verify_content_sha256=True,
    )
    reference_manifest = json.loads(reference_path.read_text(encoding="utf-8"))
    if _json_sha256(dict(reference_manifest)) != attestation.get("label_manifest_sha256"):
        raise RuntimeError("R4 Stage-2 reference label manifest token 过期")
    expected_files, source_manifest = _stage2_expected_input_files(reference_path, reference_manifest)
    if _json_sha256(dict(source_manifest)) != attestation.get("source_label_manifest_sha256"):
        raise RuntimeError("R4 Stage-2 source label manifest token 过期")
    if set(files) != set(expected_files):
        raise RuntimeError("R4 Stage-2 attestation 输入文件集漂移")
    for role, (path, expected_sha256) in expected_files.items():
        record = files.get(role)
        if not isinstance(record, Mapping) or str(path.resolve(strict=True)) != record.get("path"):
            raise RuntimeError(f"R4 Stage-2 attestation {role} 路径漂移")
        _verify_attested_input_file(
            record,
            role=role,
            expected_sha256=expected_sha256,
            verify_content_sha256=role in {"reference_manifest", "source_manifest"},
        )
    source_root = Path(str(reference_manifest["source_manifest_path"])).resolve(strict=True).parent
    cache = _load_owned_label_cache(
        source_root,
        source_manifest,
        expected_round="r3",
        attested_files=files,
    )
    return LabelCache(
        dates=cache.dates,
        symbols=cache.symbols,
        server_y_neu=cache.server_y_neu,
        huayuan_y_neu=cache.huayuan_y_neu,
        feature_union=cache.feature_union,
        manifest=reference_manifest,
    )


def _load_owned_label_cache(
    root: Path,
    manifest: Mapping[str, Any],
    *,
    expected_round: str,
    attested_files: Mapping[str, Mapping[str, Any]] | None = None,
) -> LabelCache:
    _validate_owned_label_manifest(root=root, manifest=manifest, expected_round=expected_round)
    arrays_meta = manifest.get("arrays")
    assert isinstance(arrays_meta, Mapping)
    arrays: dict[str, np.ndarray] = {}
    for key in _LABEL_ARRAY_KEYS:
        path = root / f"{key}.npy"
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"label cache 数组缺失/为空: {path}")
        expected_sha = (arrays_meta.get(key) or {}).get("sha256")
        if attested_files is None:
            if expected_sha != _sha256_file(path):
                raise RuntimeError(f"label cache 数组 SHA 漂移: {path}")
        else:
            role = f"label_array:{key}"
            record = attested_files.get(role)
            if not isinstance(record, Mapping):
                raise RuntimeError(f"label cache attestation 缺数组 token: {key}")
            _verify_attested_input_file(
                record,
                role=role,
                expected_sha256=str(expected_sha),
                verify_content_sha256=False,
            )
        arrays[key] = np.load(path, allow_pickle=False, mmap_mode="r")
    shape = tuple(int(value) for value in manifest.get("axes", {}).get("shape", ()))
    if tuple(arrays["server_y_neu"].shape) != shape:
        raise RuntimeError("label cache shape 与 manifest 漂移")
    if any(
        tuple(arrays[key].shape) != tuple(arrays["server_y_neu"].shape) for key in ("huayuan_y_neu", "feature_union")
    ):
        raise RuntimeError("label cache 数值/mask shape 不一致")
    if (
        len(arrays["dates"]) != arrays["server_y_neu"].shape[0]
        or len(arrays["symbols"]) != arrays["server_y_neu"].shape[1]
    ):
        raise RuntimeError("label cache 轴长度与数值 shape 不一致")
    axes = manifest["axes"]
    if (
        _sha256_array(arrays["dates"]) != axes["dates_sha256"]
        or _sha256_array(arrays["symbols"]) != axes["symbols_sha256"]
    ):
        raise RuntimeError("label cache 日期/股票轴 SHA 与 manifest 漂移")
    dates = pd.DatetimeIndex(arrays["dates"])
    symbols = pd.Index(np.asarray(arrays["symbols"]).astype(str))
    if dates.has_duplicates or not dates.is_monotonic_increasing or symbols.has_duplicates:
        raise RuntimeError("label cache 日期/股票轴重复或未排序")
    return LabelCache(manifest=manifest, **arrays)


def _recomputed_label_arrays_for_migration(
    *,
    manifest: Mapping[str, Any],
    snapshots: Mapping[str, PackSnapshot],
    round_name: str,
    device: str | torch.device | None,
) -> dict[str, np.ndarray]:
    """按旧 manifest 的原算法后端重算；仅供 R4 reference 逐数组证明。"""
    daily = snapshots["daily"]
    close_source = manifest.get("close_source")
    if close_source == "pack":
        close_adj = daily.close_adj.astype(np.float64)
    elif close_source == "matrix":
        with _trainer_runtime("daily", round_name):
            close = TR._load_wide(TR.MX_CLOSE)
            adj = TR._load_wide(TR.MX_ADJ)
        index = pd.DatetimeIndex(daily.dates)
        columns = list(daily.symbols)
        close_adj = close.reindex(index=index, columns=columns).to_numpy(dtype=np.float64) * adj.reindex(
            index=index, columns=columns
        ).to_numpy(dtype=np.float64)
        if not np.array_equal(close_adj.astype(np.float32), daily.close_adj, equal_nan=True):
            raise RuntimeError("旧 R3 label 迁移时 matrix close_adj 与当前 pack 漂移")
    else:
        raise RuntimeError(f"旧 R3 label manifest close_source 非法: {close_source!r}")

    backend = manifest.get("backend")
    if backend not in {"numpy", "torch"}:
        raise RuntimeError(f"旧 R3 label manifest backend 非法: {backend!r}")
    actual_device: str | torch.device = "cpu"
    if backend == "torch":
        actual_device = device or manifest.get("device") or "cuda"
        parsed_device = torch.device(actual_device)
        if parsed_device.type == "cuda" and not torch.cuda.is_available():
            raise RuntimeError(
                "旧 R3 label 由 torch/CUDA 构建；reference 逐数组验证需要可用 CUDA 并通过 --device 指定原执行设备"
            )

    union = np.zeros_like(daily.feature_eligibility, dtype=bool)
    for snapshot in snapshots.values():
        union |= snapshot.feature_eligibility
    return build_label_cache_from_arrays(
        close_adj,
        daily.dates,
        daily.symbols,
        feature_union=union,
        backend=str(backend),
        device=actual_device,
        corr_window=int(manifest.get("corr_window", -1)),
        top_k=int(manifest.get("top_k", -1)),
    )


def _attest_legacy_label_pack_identity(
    *,
    root: Path,
    manifest: Mapping[str, Any],
    cache: LabelCache,
    snapshots: Mapping[str, PackSnapshot],
    round_name: str,
    device: str | torch.device | None,
) -> dict[str, Any]:
    """重算五数组逐位相等，返回只落目标 reference 的身份证明。

    ``root`` 仅用于绑定源 manifest SHA；本函数对源目录零写入。这样 R4 可
    严格复用历史 R3 数值标签，同时不在 R3 namespace 补建任何升级文件。
    """
    _validate_label_pack_snapshots(snapshots)
    recomputed = _recomputed_label_arrays_for_migration(
        manifest=manifest, snapshots=snapshots, round_name=round_name, device=device
    )
    existing = {
        "dates": cache.dates,
        "symbols": cache.symbols,
        "server_y_neu": cache.server_y_neu,
        "huayuan_y_neu": cache.huayuan_y_neu,
        "feature_union": cache.feature_union,
    }
    for key in _LABEL_ARRAY_KEYS:
        actual = np.asarray(recomputed[key])
        expected = np.asarray(existing[key])
        equal = (
            np.array_equal(actual, expected, equal_nan=True)
            if actual.dtype.kind in {"f", "c"}
            else np.array_equal(actual, expected)
        )
        if actual.dtype != expected.dtype or actual.shape != expected.shape or not equal:
            raise RuntimeError(f"旧 R3 label {key} 无法由当前 pack 精确重现，拒绝补签")
    pack_identity = {path: _snapshot_identity(snapshot) for path, snapshot in snapshots.items()}
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "knn240_label_pack_identity_reference_attestation",
        "source_round": round_name,
        "source_manifest_sha256": _sha256_file(root / "manifest.json"),
        "source_arrays": manifest.get("arrays"),
        "pack_identity": pack_identity,
        "verification": ("deterministic recompute; exact equality for all five arrays"),
        "verification_backend": manifest.get("backend"),
        "verification_device": (
            str(device or manifest.get("device") or "cuda") if manifest.get("backend") == "torch" else "cpu"
        ),
        "created_by_postprocess_code_sha256": _postprocess_code_sha256(),
        "storage_policy": "R4 reference namespace only; R3 source read-only",
    }


def _validate_reference_pack_attestation(
    *,
    attestation: Mapping[str, Any],
    source_root: Path,
    source_manifest: Mapping[str, Any],
    source_round: str,
    current_identity: Mapping[str, Any],
    expected_sha256: str,
) -> Mapping[str, Any]:
    """验证 R4 reference 内的旧 R3 pack 重算证明，不触碰 R3 文件。"""
    expected_keys = {
        "schema_version",
        "kind",
        "source_round",
        "source_manifest_sha256",
        "source_arrays",
        "pack_identity",
        "verification",
        "verification_backend",
        "verification_device",
        "created_by_postprocess_code_sha256",
        "storage_policy",
    }
    identity = attestation.get("pack_identity")
    verification_device = attestation.get("verification_device")
    if (
        set(attestation) != expected_keys
        or attestation.get("schema_version") != SCHEMA_VERSION
        or _json_sha256(dict(attestation)) != expected_sha256
        or attestation.get("kind") != "knn240_label_pack_identity_reference_attestation"
        or attestation.get("source_round") != source_round
        or attestation.get("source_manifest_sha256") != _sha256_file(source_root / "manifest.json")
        or attestation.get("source_arrays") != source_manifest.get("arrays")
        or not isinstance(identity, Mapping)
        or attestation.get("verification") != "deterministic recompute; exact equality for all five arrays"
        or attestation.get("verification_backend") != source_manifest.get("backend")
        or not isinstance(verification_device, str)
        or not verification_device
        or (source_manifest.get("backend") == "numpy" and verification_device != "cpu")
        or not _is_sha256(attestation.get("created_by_postprocess_code_sha256"))
        or attestation.get("storage_policy") != "R4 reference namespace only; R3 source read-only"
    ):
        raise RuntimeError("label reference 内 R3 pack 重算证明漂移")
    if identity != current_identity:
        raise RuntimeError("label reference R3 source pack attestation 漂移")
    return identity


def _label_reference_roots(
    *,
    round_name: str,
    source_round: str,
) -> tuple[Path, Path]:
    target_root = _label_root(round_name)
    source_root = _label_root(source_round)
    target_round_dir = _round_dir(round_name).resolve(strict=False)
    source_round_dir = _round_dir(source_round).resolve(strict=False)
    if target_round_dir == source_round_dir or target_root.resolve(strict=False) == source_root.resolve(strict=False):
        raise RuntimeError("R4/R3 label reference 路径发生 alias；请取消歧义的 AQH_FACTOR_ROUND_DIR override")
    return target_root, source_root


def reuse_label_cache(
    *,
    round_name: str = "r4",
    source_round: str = "r3",
    migration_device: str | torch.device | None = None,
) -> dict[str, Any]:
    """R4 只读引用 R3 KNN240 标签；所有 pack 数值身份必须逐位一致。"""
    if round_name != "r4" or source_round != "r3":
        raise ValueError("label cache 只允许 r4 显式只读复用 r3")
    target_root, source_root = _label_reference_roots(round_name=round_name, source_round=source_round)
    source_manifest_path = source_root / "manifest.json"
    if not source_manifest_path.is_file():
        raise FileNotFoundError("R3 数值 label cache 不存在")
    source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
    if (
        source_manifest.get("kind") != "knn240_fwd10_numeric_labels"
        or source_manifest.get("round") != source_round
        or int(source_manifest.get("corr_window", -1)) != 240
        or int(source_manifest.get("top_k", -1)) != 30
    ):
        raise RuntimeError("R3 label cache 算法身份不符合 KNN240/top30")
    source = _load_owned_label_cache(source_root, source_manifest, expected_round=source_round)

    target_snapshots = {path: _pack_snapshot(path, round_name) for path in PATHS}
    source_snapshots = {path: _pack_snapshot(path, source_round) for path in PATHS}
    source_current_identity = {path: _snapshot_identity(snapshot) for path, snapshot in source_snapshots.items()}
    source_reference_attestation: Mapping[str, Any] | None = None
    inline_identity = source_manifest.get("pack_identity")
    sidecar_exists = (source_root / _LABEL_PACK_IDENTITY_SIDECAR).is_file()
    needs_reference_recompute = not isinstance(inline_identity, Mapping) and not sidecar_exists
    if not isinstance(inline_identity, Mapping) and sidecar_exists:
        sidecar_identity = _resolve_label_pack_identity(source_root, source_manifest)
        if sidecar_identity == source_current_identity:
            source_attested_identity = sidecar_identity
            source_identity_source = "existing_source_sidecar"
        elif _legacy_pack_identity_matches_current(
            sidecar_identity,
            source_current_identity,
        ):
            needs_reference_recompute = True
        else:
            raise RuntimeError("R3 label cache 旧 pack identity 与当前 pack 漂移")
    if needs_reference_recompute:
        source_reference_attestation = _attest_legacy_label_pack_identity(
            root=source_root,
            manifest=source_manifest,
            cache=source,
            snapshots=source_snapshots,
            round_name=source_round,
            device=migration_device,
        )
        source_attested_identity = source_reference_attestation["pack_identity"]
        if source_attested_identity != source_current_identity:
            raise RuntimeError("R3 legacy label 重算证明与当前 pack identity 漂移")
        source_identity_source = "r4_reference_deterministic_recompute"
    elif isinstance(inline_identity, Mapping):
        source_attested_identity = _assert_pack_identity_current(
            root=source_root, manifest=source_manifest, round_name=source_round, current=source_current_identity
        )
        source_identity_source = "source_manifest_inline"
    for path in PATHS:
        target = target_snapshots[path]
        baseline = source_snapshots[path]
        comparisons = {
            "dates": (target.dates, baseline.dates),
            "symbols": (target.symbols, baseline.symbols),
            "close_adj": (target.close_adj, baseline.close_adj),
            "feature_eligibility": (target.feature_eligibility, baseline.feature_eligibility),
            "feat_day_available": (target.feat_day_available, baseline.feat_day_available),
            "base_train_mask": (target.base_train_mask, baseline.base_train_mask),
        }
        for name, (actual, expected) in comparisons.items():
            actual_array = np.asarray(actual)
            expected_array = np.asarray(expected)
            equal = (
                np.array_equal(actual_array, expected_array, equal_nan=True)
                if actual_array.dtype.kind in {"f", "c"}
                else np.array_equal(actual_array, expected_array)
            )
            if not equal:
                raise RuntimeError(f"R4/R3 {path} pack {name} 不同，拒绝复用 label cache")
        target_payload = _pack_payload_identity(target)
        source_payload = _pack_payload_identity(baseline)
        if target_payload != source_payload:
            target_arrays = target_payload.get("arrays", {})
            source_arrays = source_payload.get("arrays", {})
            drift = next(
                (
                    key
                    for key in sorted(set(target_arrays) | set(source_arrays))
                    if target_arrays.get(key) != source_arrays.get(key)
                ),
                None,
            )
            detail = f"array={drift}" if drift else "provenance/pack-file"
            raise RuntimeError(f"R4/R3 {path} 完整 pack payload identity 不同 ({detail})")

    daily = target_snapshots["daily"]
    union = np.zeros_like(daily.feature_eligibility, dtype=bool)
    for snapshot in target_snapshots.values():
        union |= snapshot.feature_eligibility
    if (
        not np.array_equal(source.dates, daily.dates)
        or not np.array_equal(np.asarray(source.symbols).astype(str), daily.symbols)
        or not np.array_equal(source.feature_union, union)
    ):
        raise RuntimeError("R3 label cache 轴或 feature union 与 R4 pack 漂移")
    expected_day_train = np.isfinite(source.server_y_neu) & daily.feat_day_available
    if not np.array_equal(expected_day_train, target_snapshots["daily"].base_train_mask):
        raise RuntimeError("R4 daily base_train_mask 与复用 KNN 标签不一致")
    if not np.array_equal(expected_day_train, target_snapshots["weekly"].base_train_mask):
        raise RuntimeError("R4 weekly base_train_mask 与复用 KNN 标签不一致")
    if not np.array_equal(
        expected_day_train & target_snapshots["intraday"].feature_eligibility,
        target_snapshots["intraday"].base_train_mask,
    ):
        raise RuntimeError("R4 intraday base_train_mask 与复用 KNN 标签不一致")

    source_arrays = source_manifest.get("arrays")
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "kind": "knn240_fwd10_numeric_labels_reference",
        "round": round_name,
        "source_round": source_round,
        "source_manifest_path": str(source_manifest_path),
        "source_manifest_sha256": _sha256_file(source_manifest_path),
        "source_arrays": source_arrays,
        "reuse_policy": "read-only; exact R4/R3 pack identity",
        "source_label_pack_identity": source_attested_identity,
        "source_label_pack_identity_source": source_identity_source,
        "source_label_pack_identity_verification": (
            dict(source_reference_attestation) if source_reference_attestation is not None else None
        ),
        "source_label_pack_identity_verification_sha256": (
            _json_sha256(dict(source_reference_attestation)) if source_reference_attestation is not None else None
        ),
        "pack_identity": {
            "target": {path: _snapshot_identity(snapshot) for path, snapshot in target_snapshots.items()},
            "source": {path: _snapshot_identity(snapshot) for path, snapshot in source_snapshots.items()},
        },
        "axes": dict(source_manifest.get("axes", {})),
        "sample_counts": dict(source_manifest.get("sample_counts", {})),
        "semantics": dict(source_manifest.get("semantics", {})),
        "corr_window": 240,
        "top_k": 30,
        "head_dims": {path: dims.as_dict() for path, dims in _round_head_contract(round_name).items()},
        "postprocess_code_sha256": _postprocess_code_sha256(),
    }
    _atomic_json(target_root / "manifest.json", manifest)
    return manifest


def load_label_cache(
    round_name: str = "r3",
    *,
    use_stage2_attestation: bool = True,
) -> LabelCache:
    attestation_env = {
        "path": os.environ.get(_STAGE2_ATTESTATION_ENV),
        "key": os.environ.get(_STAGE2_ATTESTATION_KEY_ENV),
        "launch_id": os.environ.get(_STAGE2_LAUNCH_ID_ENV),
        "master_pid": os.environ.get(_STAGE2_MASTER_PID_ENV),
        "work_root": os.environ.get(_STAGE2_WORK_ROOT_ENV),
    }
    if use_stage2_attestation and any(value is not None for value in attestation_env.values()):
        missing = sorted(key for key, value in attestation_env.items() if not value)
        if missing:
            raise RuntimeError(f"R4 Stage-2 attestation 环境不完整: {missing}")
        if round_name != "r4":
            raise RuntimeError("Stage-2 attestation 快速路径不得用于 R3")
        try:
            master_pid = int(str(attestation_env["master_pid"]))
        except ValueError as exc:
            raise RuntimeError("R4 Stage-2 master PID 环境非法") from exc
        return _load_stage2_attested_label_cache(
            attestation_path=Path(str(attestation_env["path"])),
            key=str(attestation_env["key"]),
            launch_id=str(attestation_env["launch_id"]),
            master_pid=master_pid,
            work_root=Path(str(attestation_env["work_root"])),
            require_node_local=True,
        )

    root = _label_root(round_name)
    manifest_path = root / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError("数值 label cache 不存在，请先 build-label-cache")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("kind") == "knn240_fwd10_numeric_labels_reference":
        expected_keys = {
            "schema_version",
            "kind",
            "round",
            "source_round",
            "source_manifest_path",
            "source_manifest_sha256",
            "source_arrays",
            "reuse_policy",
            "source_label_pack_identity",
            "source_label_pack_identity_source",
            "source_label_pack_identity_verification",
            "source_label_pack_identity_verification_sha256",
            "pack_identity",
            "axes",
            "sample_counts",
            "semantics",
            "corr_window",
            "top_k",
            "head_dims",
            "postprocess_code_sha256",
        }
        source_round = str(manifest.get("source_round", ""))
        expected_heads = {path: dims.as_dict() for path, dims in _round_head_contract(round_name).items()}
        if (
            set(manifest) != expected_keys
            or manifest.get("schema_version") != SCHEMA_VERSION
            or manifest.get("round") != round_name
            or round_name != "r4"
            or source_round != "r3"
            or int(manifest.get("corr_window", -1)) != 240
            or int(manifest.get("top_k", -1)) != 30
            or manifest.get("reuse_policy") != "read-only; exact R4/R3 pack identity"
            or manifest.get("head_dims") != expected_heads
            or not isinstance(manifest.get("source_label_pack_identity"), Mapping)
            or not _is_sha256(manifest.get("postprocess_code_sha256"))
        ):
            raise RuntimeError("label reference 顶层语义/字段漂移")
        expected_target_root, source_root = _label_reference_roots(round_name=round_name, source_round=source_round)
        if root.resolve(strict=False) != expected_target_root.resolve(strict=False):
            raise RuntimeError("label reference target root 漂移")
        source_path = source_root / "manifest.json"
        if str(source_path) != manifest.get("source_manifest_path"):
            raise RuntimeError("label reference source path 漂移")
        if _sha256_file(source_path) != manifest.get("source_manifest_sha256"):
            raise RuntimeError("label reference source manifest SHA 漂移")
        source_manifest = json.loads(source_path.read_text(encoding="utf-8"))
        if source_manifest.get("arrays") != manifest.get("source_arrays"):
            raise RuntimeError("label reference source arrays 身份漂移")
        if (
            manifest.get("axes") != source_manifest.get("axes")
            or manifest.get("sample_counts") != source_manifest.get("sample_counts")
            or manifest.get("semantics") != source_manifest.get("semantics")
        ):
            raise RuntimeError("label reference source metadata 投影漂移")
        _validate_owned_label_manifest(root=source_root, manifest=source_manifest, expected_round=source_round)
        current_pack_identity = {
            "target": {path: _snapshot_identity(_pack_snapshot(path, round_name)) for path in PATHS},
            "source": {path: _snapshot_identity(_pack_snapshot(path, source_round)) for path in PATHS},
        }
        if current_pack_identity != manifest.get("pack_identity"):
            raise RuntimeError("label reference R4/R3 pack identity 漂移")
        identity_source = manifest.get("source_label_pack_identity_source")
        if identity_source in {"source_manifest_inline", "existing_source_sidecar"}:
            expected_source = "source_manifest_inline"
            if not isinstance(source_manifest.get("pack_identity"), Mapping):
                expected_source = "existing_source_sidecar"
            if (
                identity_source != expected_source
                or manifest.get("source_label_pack_identity_verification") is not None
                or manifest.get("source_label_pack_identity_verification_sha256") is not None
            ):
                raise RuntimeError("label reference R3 source identity 来源漂移")
            source_attested_identity = _assert_pack_identity_current(
                root=source_path.parent,
                manifest=source_manifest,
                round_name=source_round,
                current=current_pack_identity["source"],
            )
        elif identity_source == "r4_reference_deterministic_recompute":
            verification = manifest.get("source_label_pack_identity_verification")
            if not isinstance(verification, Mapping):
                raise RuntimeError("label reference 缺 R3 pack 重算证明")
            verification_sha256 = manifest.get("source_label_pack_identity_verification_sha256")
            if not _is_sha256(verification_sha256):
                raise RuntimeError("label reference 缺 R3 pack 重算证明 SHA")
            source_attested_identity = _validate_reference_pack_attestation(
                attestation=verification,
                source_root=source_path.parent,
                source_manifest=source_manifest,
                source_round=source_round,
                current_identity=current_pack_identity["source"],
                expected_sha256=verification_sha256,
            )
        else:
            raise RuntimeError("label reference 缺 R3 legacy 重算证明来源")
        if source_attested_identity != manifest.get("source_label_pack_identity"):
            raise RuntimeError("label reference R3 source pack attestation 漂移")
        cache = _load_owned_label_cache(source_path.parent, source_manifest, expected_round=source_round)
        return LabelCache(
            dates=cache.dates,
            symbols=cache.symbols,
            server_y_neu=cache.server_y_neu,
            huayuan_y_neu=cache.huayuan_y_neu,
            feature_union=cache.feature_union,
            manifest=manifest,
        )
    if manifest.get("kind") != "knn240_fwd10_numeric_labels":
        raise RuntimeError(f"未知 label cache kind={manifest.get('kind')!r}")
    if manifest.get("round") != round_name:
        raise RuntimeError("owned label cache round 身份漂移")
    _assert_pack_identity_current(root=root, manifest=manifest, round_name=round_name)
    return _load_owned_label_cache(root, manifest, expected_round=round_name)


# ---------------------------------------------------------------------------
# C. checkpoint-specific [Y-11,Y] raw weak sidecar
# ---------------------------------------------------------------------------


def validate_checkpoint_identity(
    payload: Mapping[str, Any],
    *,
    path: str,
    variant: str,
    model_year: int,
    seed: int,
    expected_code_sha256: Mapping[str, str],
    expected_head_dims: HeadDims | None = None,
) -> Mapping[str, Any]:
    manifest = payload.get("manifest")
    if not isinstance(manifest, Mapping):
        raise ValueError("checkpoint 缺 manifest")
    identity = (
        manifest.get("path"),
        manifest.get("variant"),
        manifest.get("model_year"),
        manifest.get("seed"),
    )
    expected = (path, variant, int(model_year), int(seed))
    if identity != expected:
        raise ValueError(f"checkpoint 身份不匹配: {identity} != {expected}")
    code_sha = manifest.get("code_sha256")
    code_matches = code_sha == dict(expected_code_sha256)
    runtime_matches_arguments = path == TR.RECIPE.path and variant == TR.VARIANT
    expected_is_current = dict(expected_code_sha256) == TR._code_sha256()
    if not code_matches and expected_is_current and runtime_matches_arguments:
        if code_sha == TR.LEGACY_R3_CODE_SHA256:
            code_matches = TR.ROUND_NAME == "r3"
        elif code_sha == TR.LEGACY_R4_WEEKLY_CODE_SHA256:
            code_matches = (
                TR.ROUND_NAME == "r4"
                and path == TR.RECIPE.path == "weekly"
                and variant == TR.VARIANT == TR.R4_VARIANTS["weekly"]
            )
        elif code_sha == TR.LEGACY_R4_DAILY_INTRADAY_CODE_SHA256:
            code_matches = (
                TR.ROUND_NAME == "r4"
                and path == TR.RECIPE.path
                and path in {"daily", "intraday"}
                and variant == TR.VARIANT == TR.R4_VARIANTS[path]
            )
    if not code_matches:
        raise ValueError("checkpoint training code SHA 漂移")
    if expected_head_dims is not None:
        actual_dims = (manifest.get("alpha_count"), manifest.get("risk_count"))
        expected_dims = (expected_head_dims.alpha, expected_head_dims.risk)
        legacy_r3_without_dims = (
            actual_dims == (None, None)
            and TR.ROUND_NAME == "r3"
            and runtime_matches_arguments
            and expected_dims == (FM.N_ALPHA, FM.N_RISK)
        )
        if not legacy_r3_without_dims:
            try:
                normalized_dims = tuple(int(value) for value in actual_dims)
            except (TypeError, ValueError):
                normalized_dims = actual_dims
        else:
            normalized_dims = expected_dims
        if normalized_dims != expected_dims:
            raise ValueError(f"checkpoint head dims 漂移: {actual_dims} != {expected_dims}")
    state = payload.get("state_dict")
    if not isinstance(state, Mapping) or not state:
        raise ValueError("checkpoint state_dict 缺失/为空")
    return manifest


def _long_chunk_dir(
    round_name: str,
    path: str,
    model_year: int,
    seed: int,
    calendar_year: int,
) -> Path:
    return (
        _cache_root(round_name)
        / "long"
        / path
        / f"model_year={model_year}"
        / f"seed={seed}"
        / f"calendar_year={calendar_year}"
    )


def _long_identity(
    *,
    round_name: str,
    path: str,
    variant: str,
    model_year: int,
    seed: int,
    calendar_year: int,
    checkpoint_sha256: str,
    code_sha256: Mapping[str, str],
    dates: np.ndarray,
    symbols: np.ndarray,
    path_eligibility: np.ndarray,
    day_base_eligibility: np.ndarray,
    head_dims: HeadDims | None = None,
    serving_reference_sha256: str | None = None,
) -> dict[str, Any]:
    dims = head_dims or HeadDims(FM.N_ALPHA, FM.N_RISK)
    identity = {
        "schema_version": SCHEMA_VERSION,
        "kind": (
            "abcm_r4_long_raw_weak_calendar_chunk" if round_name == "r4" else "abcm_r3_long_raw_weak_calendar_chunk"
        ),
        "tree_variants": (
            ["huayuan_short_ensemble", "huayuan_long_ensemble"]
            if round_name == "r4"
            else ["server_single_tree", "huayuan_long_ensemble"]
        ),
        "round": round_name,
        "path": path,
        "variant": variant,
        "model_year": int(model_year),
        "seed": int(seed),
        "calendar_year": int(calendar_year),
        "infer_start": f"{model_year - 11}-01-01",
        "infer_end": f"{model_year}-12-31",
        "checkpoint_sha256": checkpoint_sha256,
        "serving_reference_sha256": serving_reference_sha256,
        "code_sha256": dict(code_sha256),
        "postprocess_code_sha256": _postprocess_code_sha256(),
        "raw_unmasked": True,
        "alpha_dim": dims.alpha,
        "risk_dim": dims.risk,
        "shape": [len(dates), len(symbols), dims.weak],
        "dates_sha256": _sha256_array(dates),
        "symbols_sha256": _sha256_array(symbols),
        "path_eligibility_sha256": _sha256_array(path_eligibility),
        "day_base_eligibility_sha256": _sha256_array(day_base_eligibility),
        "prediction_mask_policy": "feature-only; numerical labels forbidden",
    }
    # 历史 R3 manifest 没有 weak_dim；保持其字段集合兼容。R4 从首个
    # sidecar 起逐层显式记录 alpha/risk/weak 三个维度。
    if round_name == "r4":
        identity["weak_dim"] = dims.weak
    return identity


_LONG_CHUNK_FILES = {
    "weak": "weak.npy",
    "dates": "dates.npy",
    "symbols": "symbols.npy",
    "path_eligibility": "path_eligibility.npy",
    "day_base_eligibility": "day_base_eligibility.npy",
}
_VERIFIED_LONG_CHUNKS: dict[str, tuple[tuple[str, int, int, int], ...]] = {}


def _long_chunk_stat_signature(
    directory: Path,
) -> tuple[tuple[str, int, int, int], ...]:
    """缓存键同时含 size/mtime/ctime；Lakebase 文件被改后必须重新做 SHA。"""
    names = ["manifest.json", *_LONG_CHUNK_FILES.values()]
    signature: list[tuple[str, int, int, int]] = []
    for name in names:
        file_path = directory / name
        stat = file_path.stat()
        signature.append((name, int(stat.st_size), int(stat.st_mtime_ns), int(stat.st_ctime_ns)))
    return tuple(signature)


def _serving_parity_rule(
    round_name: str, path: str, model_year: int,
) -> tuple[float, float, float, float | None]:
    """LONG-vs-serving 对拍判据 (rtol, atol, 离群比例上限, 离群绝对值上限)。

    同设备组合保持 1e-6 严格对拍 (不允许任何离群); 跨设备组合用混合判据 —
    Stage-1 serving 按 model_year 分 plane 计算 (launch r4-di-20260721T003646Z
    实测: 2019/2020/2023/2024 在 H20, 其余年份在 RTX PRO 5000), 而 Stage-2
    LONG 全部在 H20。两种 GPU 卷积内核浮点路径不同, 差异形态为"整体极紧 +
    极个别重尾离群" (实测 daily Y2018 全年 13.7M 元素 1 个离群 max 0.029;
    Y2025 20M 元素 2 个离群 max 0.070-0.149)。主体 1e-2/5e-2 + 离群比例
    ≤1e-6 且 max abs ≤0.25: 实现 bug 会整体偏移分布必被抓, 硬件尾噪被容忍。
    同进程同卡重算已验证逐位一致, 排除实现 bug。weekly serving 与 LONG
    同在 H20, 维持严格档。
    """
    if (
        round_name == "r4"
        and path in {"daily", "intraday"}
        and int(model_year) in _R4_RTX_SERVED_MODEL_YEARS
    ):
        return 1e-2, 5e-2, 1e-6, 0.25
    return 1e-6, 1e-6, 0.0, None


_R4_RTX_SERVED_MODEL_YEARS = frozenset({2017, 2018, 2021, 2022, 2025, 2026})


def _assert_serving_parity(
    actual: np.ndarray, desired: np.ndarray, rule: tuple[float, float, float, float | None],
) -> None:
    rtol, atol, outlier_fraction_max, outlier_abs_max = rule
    diff = np.abs(actual - desired)
    limit = atol + rtol * np.abs(desired)
    violations = int((diff > limit).sum())
    max_abs = float(diff.max()) if diff.size else 0.0
    if outlier_abs_max is None:
        failed = violations > 0
    else:
        failed = (
            violations / max(diff.size, 1) > outlier_fraction_max
            or max_abs > outlier_abs_max
        )
    if failed:
        raise AssertionError(
            "LONG target-year raw weak 与 masked serving 有效位置不一致: "
            f"violations={violations}/{diff.size} max_abs={max_abs:.6g} "
            f"rule=(rtol={rtol}, atol={atol}, "
            f"outlier_fraction_max={outlier_fraction_max}, "
            f"outlier_abs_max={outlier_abs_max})"
        )


def _validate_target_chunk_against_serving(
    directory: Path,
    pack: Mapping[str, Any],
    model_year: int,
    seed: int,
) -> None:
    """LONG 的 Y 年切片在 feature mask 内必须等于同 checkpoint masked serving。"""
    positions, expected_index, expected_symbols = TR._expected_serving_axes(dict(pack), model_year)
    serving_path = TR.SERVING_ROOT / str(model_year) / f"seed_{seed}_weak.npz"
    if not serving_path.exists() or serving_path.stat().st_size == 0:
        raise FileNotFoundError(
            f"LONG target-year 对拍缺 masked serving weak: {serving_path}; 请先 infer + consolidate-stage1"
        )
    long_dates = pd.DatetimeIndex(pd.to_datetime(np.load(directory / "dates.npy", allow_pickle=False)))
    long_symbols = pd.Index(np.load(directory / "symbols.npy", allow_pickle=False).astype(str))
    if not long_dates.equals(pd.DatetimeIndex(expected_index)):
        raise RuntimeError("LONG target-year 日期轴与 serving 精确轴漂移")
    if not long_symbols.equals(pd.Index(expected_symbols.astype(str))):
        raise RuntimeError("LONG target-year 股票轴与 serving 精确轴漂移")
    long_weak = np.load(directory / "weak.npy", allow_pickle=False, mmap_mode="r")
    long_path_mask = np.load(directory / "path_eligibility.npy", allow_pickle=False, mmap_mode="r")
    long_day_mask = np.load(directory / "day_base_eligibility.npy", allow_pickle=False, mmap_mode="r")
    with np.load(serving_path, allow_pickle=False) as serving:
        identity = (
            str(serving["path"].item()),
            str(serving["variant"].item()),
            int(serving["year"].item()),
            int(serving["seed"].item()),
        )
        expected_identity = (TR.RECIPE.path, TR.VARIANT, int(model_year), int(seed))
        if identity != expected_identity:
            raise RuntimeError(f"masked serving weak 身份漂移: {identity} != {expected_identity}")
        serving_dims = HeadDims(
            int(serving["alpha_dim"].item()),
            int(serving["risk_dim"].item()),
        )
        expected_dims = HeadDims(int(TR.ALPHA_COUNT), int(TR.RISK_COUNT))
        if serving_dims != expected_dims:
            raise RuntimeError(f"masked serving head dims 漂移: {serving_dims} != {expected_dims}")
        serving_weak = np.asarray(serving["weak"], dtype=np.float32)
    feature_mask = np.asarray(pack["feature_eligibility"], dtype=bool)[positions]
    day_mask = np.asarray(pack["feat_day_available"], dtype=bool)[positions]
    if not np.array_equal(long_path_mask, feature_mask):
        raise RuntimeError("LONG target-year path eligibility 与 serving pack 漂移")
    if not np.array_equal(long_day_mask, day_mask):
        raise RuntimeError("LONG target-year day/base eligibility 与 serving pack 漂移")
    if serving_weak.shape != feature_mask.shape + (expected_dims.weak,):
        raise RuntimeError("masked serving weak shape 与 pack 漂移")
    expected_finite = np.broadcast_to(feature_mask[..., None], serving_weak.shape)
    if not np.array_equal(np.isfinite(serving_weak), expected_finite):
        raise RuntimeError("masked serving weak finite 位置与 feature mask 漂移")
    selected = np.asarray(long_weak)
    _assert_serving_parity(
        np.asarray(selected[expected_finite], dtype=np.float64),
        np.asarray(serving_weak[expected_finite], dtype=np.float64),
        _serving_parity_rule(TR.ROUND_NAME, TR.RECIPE.path, model_year),
    )


def _validate_chunk_manifest(
    directory: Path, expected: Mapping[str, Any], *, verify_files: bool = True, scan_weak_values: bool = True
) -> dict[str, Any]:
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError(f"LONG chunk 不是独立普通目录: {directory}")
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise ValueError(f"LONG chunk 缺 manifest: {directory}")
    before_signature = _long_chunk_stat_signature(directory)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, Mapping):
        raise ValueError(f"LONG chunk manifest 顶层不是对象: {directory}")
    for key, value in expected.items():
        actual_value = manifest.get(key)
        if (
            key == "postprocess_code_sha256"
            and actual_value in _LEGACY_LONG_POSTPROCESS_SHA256_EQUIVALENT
        ):
            continue
        if actual_value != value:
            raise ValueError(f"LONG chunk 身份字段 {key} 漂移: {manifest.get(key)!r} != {value!r}")
    files_meta = manifest.get("files")
    if not isinstance(files_meta, Mapping) or set(files_meta) != set(_LONG_CHUNK_FILES):
        raise ValueError(f"LONG chunk files 集合漂移: {directory}")
    for key, name in _LONG_CHUNK_FILES.items():
        file_path = directory / name
        if not file_path.is_file() or file_path.is_symlink() or file_path.stat().st_size == 0:
            raise ValueError(f"LONG chunk 文件缺失/为空: {file_path}")
        metadata = files_meta.get(key)
        if (
            not isinstance(metadata, Mapping)
            or set(metadata) != {"name", "sha256"}
            or metadata.get("name") != name
            or not _is_sha256(metadata.get("sha256"))
        ):
            raise ValueError(f"LONG chunk 文件 manifest 身份漂移: {file_path}")
        if verify_files and metadata["sha256"] != _sha256_file(file_path):
            raise ValueError(f"LONG chunk 文件 SHA 漂移: {file_path}")

    shape = manifest.get("shape")
    if not isinstance(shape, list) or len(shape) != 3 or any(type(value) is not int or value <= 0 for value in shape):
        raise ValueError(f"LONG chunk shape manifest 非法: {directory}")
    weak = np.load(directory / "weak.npy", allow_pickle=False, mmap_mode="r")
    dates = np.load(directory / "dates.npy", allow_pickle=False, mmap_mode="r")
    symbols = np.load(directory / "symbols.npy", allow_pickle=False, mmap_mode="r")
    path_mask = np.load(directory / "path_eligibility.npy", allow_pickle=False, mmap_mode="r")
    day_mask = np.load(directory / "day_base_eligibility.npy", allow_pickle=False, mmap_mode="r")
    if list(weak.shape) != shape or weak.dtype != np.float32:
        raise ValueError(f"LONG weak shape/dtype 漂移: {directory}")
    if dates.shape != (shape[0],) or dates.dtype.kind != "M":
        raise ValueError(f"LONG dates shape/dtype 漂移: {directory}")
    if symbols.shape != (shape[1],) or symbols.dtype.kind not in {"U", "S"}:
        raise ValueError(f"LONG symbols shape/dtype 漂移: {directory}")
    if path_mask.shape != tuple(shape[:2]) or path_mask.dtype != np.bool_:
        raise ValueError(f"LONG path eligibility shape/dtype 漂移: {directory}")
    if day_mask.shape != tuple(shape[:2]) or day_mask.dtype != np.bool_:
        raise ValueError(f"LONG day/base eligibility shape/dtype 漂移: {directory}")
    if verify_files:
        semantic_arrays = {
            "dates_sha256": dates,
            "symbols_sha256": symbols,
            "path_eligibility_sha256": path_mask,
            "day_base_eligibility_sha256": day_mask,
        }
        for key, value in semantic_arrays.items():
            if not _is_sha256(manifest.get(key)) or manifest[key] != _sha256_array(value):
                raise ValueError(f"LONG chunk {key} 数组身份漂移: {directory}")
    if scan_weak_values and not np.isfinite(weak).all():
        raise ValueError(f"raw-unmasked weak 含 NaN/inf: {directory}")
    after_signature = _long_chunk_stat_signature(directory)
    if before_signature != after_signature:
        raise ValueError(f"LONG chunk 在严格验证期间发生变化: {directory}")
    return manifest


def _validate_chunk_manifest_cached(
    directory: Path,
    expected: Mapping[str, Any],
) -> dict[str, Any]:
    """首次消费逐文件 SHA+全 weak finite；stat 未变时同进程复用验证。"""
    key = str(directory.resolve())
    try:
        signature = _long_chunk_stat_signature(directory)
    except FileNotFoundError:
        _VERIFIED_LONG_CHUNKS.pop(key, None)
        raise
    if _VERIFIED_LONG_CHUNKS.get(key) == signature:
        return _validate_chunk_manifest(directory, expected, verify_files=False, scan_weak_values=False)
    manifest = _validate_chunk_manifest(directory, expected, verify_files=True, scan_weak_values=True)
    _VERIFIED_LONG_CHUNKS[key] = _long_chunk_stat_signature(directory)
    return manifest


def write_long_chunk(
    directory: Path,
    *,
    identity: Mapping[str, Any],
    weak: np.ndarray,
    dates: np.ndarray,
    symbols: np.ndarray,
    path_eligibility: np.ndarray,
    day_base_eligibility: np.ndarray,
) -> dict[str, Any]:
    """小样本/测试用数组入口；正式推理由流式 predictor 入口调用同一落盘核。"""
    weak_array = np.asarray(weak, dtype=np.float32)
    dates_array = np.asarray(dates)
    symbols_array = np.asarray(symbols).astype(str)
    path_mask = np.asarray(path_eligibility, dtype=bool)
    day_mask = np.asarray(day_base_eligibility, dtype=bool)
    dims = _head_dims_from_manifest(identity, context=str(directory))
    expected_shape = (len(dates_array), len(symbols_array), dims.weak)
    if weak_array.shape != expected_shape:
        raise ValueError(f"weak shape {weak_array.shape} != {expected_shape}")
    if path_mask.shape != expected_shape[:2] or day_mask.shape != expected_shape[:2]:
        raise ValueError("eligibility shape 与 weak 轴不一致")
    if not np.isfinite(weak_array).all():
        raise ValueError("raw-unmasked weak 必须全 finite")
    if directory.exists():
        manifest = _validate_chunk_manifest(directory, identity, verify_files=True)
        requested = {
            "weak.npy": weak_array,
            "dates.npy": dates_array,
            "symbols.npy": symbols_array,
            "path_eligibility.npy": path_mask,
            "day_base_eligibility.npy": day_mask,
        }
        for name, expected_array in requested.items():
            existing = np.load(directory / name, allow_pickle=False, mmap_mode="r")
            if (
                existing.shape != expected_array.shape
                or existing.dtype != expected_array.dtype
                or _sha256_array(existing) != _sha256_array(expected_array)
            ):
                raise RuntimeError(f"LONG chunk 已存在但请求内容漂移，拒绝覆盖: {directory / name}")
        return manifest

    directory.parent.mkdir(parents=True, exist_ok=True)
    staged = directory.with_name(f"{directory.name}.tmp.{os.getpid()}.{time.time_ns()}")
    try:
        staged.mkdir()
        for name, array in (
            ("weak.npy", weak_array),
            ("dates.npy", dates_array),
            ("symbols.npy", symbols_array),
            ("path_eligibility.npy", path_mask),
            ("day_base_eligibility.npy", day_mask),
        ):
            with (staged / name).open("wb") as handle:
                np.save(handle, array, allow_pickle=False)
        manifest = dict(identity)
        manifest["files"] = {
            key: {"name": name, "sha256": _sha256_file(staged / name)}
            for key, name in (
                ("weak", "weak.npy"),
                ("dates", "dates.npy"),
                ("symbols", "symbols.npy"),
                ("path_eligibility", "path_eligibility.npy"),
                ("day_base_eligibility", "day_base_eligibility.npy"),
            )
        }
        (staged / "manifest.json").write_bytes(
            json.dumps(
                manifest,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            ).encode("utf-8")
        )
        os.replace(staged, directory)
    finally:
        if staged.exists():
            shutil.rmtree(staged)
    return _validate_chunk_manifest(directory, identity, verify_files=True)


def _r4_long_owner_context(
    identity: Mapping[str, Any],
    *,
    reason: BaseException,
) -> tuple[str, str, int, int, int, str]:
    """验证 launch-scoped wrapper owner，并返回唯一 LONG 坐标。"""
    if identity.get("round") != "r4":
        raise RuntimeError("R3 LONG 严格只读，禁止自动隔离") from reason
    path = str(identity.get("path", ""))
    seed = int(identity.get("seed", -1))
    model_year = int(identity.get("model_year", -1))
    calendar_year = int(identity.get("calendar_year", -1))
    if (
        path not in PATHS
        or seed not in SEEDS
        or model_year not in INTERNAL_YEARS
        or calendar_year not in range(model_year - 11, model_year + 1)
    ):
        raise RuntimeError(
            f"R4 LONG quarantine 坐标非法: {path}/Y={model_year}/seed={seed}/calendar={calendar_year}"
        ) from reason

    owner_token = os.environ.get("AQH_R4_STAGE2_LONG_OWNER", "")
    try:
        worker, owner_path, seed_csv = owner_token.split("|", 2)
        owned_seeds = {int(value) for value in seed_csv.split(",") if value}
    except (TypeError, ValueError) as exc:
        raise RuntimeError("R4 LONG 坏 chunk 缺唯一 owner token，拒绝移动") from exc
    allowed_workers = {"gpu0_worker0", "gpu0_worker1", "gpu1_worker0", "gpu1_worker1"}
    if worker not in allowed_workers or owner_path != path or seed not in owned_seeds:
        raise RuntimeError(
            f"R4 LONG owner token 不覆盖当前坐标: owner={owner_token!r}, chunk={path}/seed={seed}"
        ) from reason
    launch_id = os.environ.get("AQH_R4_LAUNCH_ID", "")
    if (
        not launch_id
        or len(launch_id) > 80
        or any(
            character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-"
            for character in launch_id
        )
    ):
        raise RuntimeError("R4 LONG quarantine 缺合法 launch id") from reason
    return worker, path, seed, model_year, calendar_year, launch_id


def _r4_long_quarantine_parent(
    *,
    launch_id: str,
    worker: str,
    path: str,
    model_year: int,
    seed: int,
) -> Path:
    return (
        _cache_root("r4")
        / "quarantine"
        / "long"
        / launch_id
        / worker
        / path
        / f"model_year={model_year}"
        / f"seed={seed}"
    )


def _quarantine_r4_long_chunk(
    directory: Path,
    *,
    identity: Mapping[str, Any],
    reason: BaseException,
) -> Path:
    """只有 wrapper 显式授权的 path+seed 唯一 owner 可隔离坏 chunk。

    隔离目录与 LONG 位于同一 R4 cache namespace，``os.replace`` 因而是
    同文件系统原子 rename；不删除、不覆盖、不触碰其他 owner。
    """
    worker, path, seed, model_year, calendar_year, launch_id = _r4_long_owner_context(
        identity,
        reason=reason,
    )
    expected_directory = Path(os.path.abspath(_long_chunk_dir("r4", path, model_year, seed, calendar_year)))
    actual_directory = Path(os.path.abspath(directory))
    if actual_directory != expected_directory:
        raise RuntimeError("R4 LONG quarantine 坐标路径与当前 chunk 不一致") from reason

    quarantine_parent = _r4_long_quarantine_parent(
        launch_id=launch_id,
        worker=worker,
        path=path,
        model_year=model_year,
        seed=seed,
    )
    quarantine_parent.mkdir(parents=True, exist_ok=True)
    destination = quarantine_parent / (f"calendar_year={calendar_year}.quarantine.{time.time_ns()}.{os.getpid()}")
    if destination.exists():
        raise RuntimeError(f"R4 LONG quarantine 目标意外存在: {destination}") from reason
    os.replace(directory, destination)
    _VERIFIED_LONG_CHUNKS.pop(str(actual_directory), None)
    quarantine_manifest = (
        destination / "quarantine.json"
        if not destination.is_symlink() and destination.is_dir()
        else destination.with_name(f"{destination.name}.json")
    )
    _atomic_json(
        quarantine_manifest,
        {
            "schema_version": SCHEMA_VERSION,
            "kind": "r4_long_chunk_quarantine",
            "launch_id": launch_id,
            "owner": worker,
            "path": path,
            "model_year": model_year,
            "seed": seed,
            "calendar_year": calendar_year,
            "source_path": str(actual_directory),
            "reason_type": type(reason).__name__,
            "reason": str(reason),
            "quarantined_at_ns": time.time_ns(),
            "postprocess_code_sha256": _postprocess_code_sha256(),
        },
    )
    return destination


def _quarantine_r4_long_staging_orphans(
    directory: Path,
    *,
    identity: Mapping[str, Any],
) -> list[Path]:
    """唯一 owner 在写正式 chunk 前原子隔离 hard-kill 遗留的显式 tmp。"""
    orphans = sorted(directory.parent.glob(f"{directory.name}.tmp.*"))
    if not orphans:
        return []
    reason = RuntimeError("hard-kill 遗留的未提交 LONG staging artifact")
    worker, path, seed, model_year, calendar_year, launch_id = _r4_long_owner_context(
        identity,
        reason=reason,
    )
    quarantine_parent = _r4_long_quarantine_parent(
        launch_id=launch_id,
        worker=worker,
        path=path,
        model_year=model_year,
        seed=seed,
    )
    quarantine_parent.mkdir(parents=True, exist_ok=True)
    moved: list[Path] = []
    for orphan in orphans:
        if orphan.parent != directory.parent or not orphan.name.startswith(f"{directory.name}.tmp."):
            raise RuntimeError(f"R4 LONG staging orphan 路径非法: {orphan}")
        destination = quarantine_parent / f"{orphan.name}.orphan.{time.time_ns()}.{os.getpid()}"
        os.replace(orphan, destination)
        metadata_path = (
            destination / "quarantine.json"
            if not destination.is_symlink() and destination.is_dir()
            else destination.with_name(f"{destination.name}.json")
        )
        _atomic_json(
            metadata_path,
            {
                "schema_version": SCHEMA_VERSION,
                "kind": "r4_long_staging_orphan_quarantine",
                "launch_id": launch_id,
                "owner": worker,
                "path": path,
                "model_year": model_year,
                "seed": seed,
                "calendar_year": calendar_year,
                "source_path": str(orphan),
                "reason": str(reason),
                "quarantined_at_ns": time.time_ns(),
                "postprocess_code_sha256": _postprocess_code_sha256(),
            },
        )
        moved.append(destination)
    return moved


def _write_long_chunk_from_predictor(
    directory: Path,
    *,
    identity: Mapping[str, Any],
    positions: Sequence[int],
    dates: np.ndarray,
    symbols: np.ndarray,
    path_eligibility: np.ndarray,
    day_base_eligibility: np.ndarray,
    predictor: Callable[[int], np.ndarray],
) -> dict[str, Any]:
    if identity.get("round") == "r4":
        _quarantine_r4_long_staging_orphans(directory, identity=identity)
    if directory.exists():
        try:
            return _validate_chunk_manifest(
                directory,
                identity,
                verify_files=True,
                scan_weak_values=True,
            )
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError, UnicodeError, ValueError, EOFError) as exc:
            _quarantine_r4_long_chunk(directory, identity=identity, reason=exc)
    directory.parent.mkdir(parents=True, exist_ok=True)
    staged = directory.with_name(f"{directory.name}.tmp.{os.getpid()}.{time.time_ns()}")
    try:
        staged.mkdir()
        dims = _head_dims_from_manifest(identity, context=str(directory))
        shape = (len(positions), len(symbols), dims.weak)
        weak_map = np.lib.format.open_memmap(staged / "weak.npy", mode="w+", dtype=np.float32, shape=shape)
        for row, position in enumerate(positions):
            predicted = np.asarray(predictor(int(position)), dtype=np.float32)
            if predicted.shape != shape[1:]:
                raise ValueError(f"predictor t={position} shape {predicted.shape} != {shape[1:]}")
            if not np.isfinite(predicted).all():
                raise ValueError(f"predictor t={position} 输出 NaN/inf")
            weak_map[row] = predicted
        weak_map.flush()
        del weak_map
        for name, array in (
            ("dates.npy", dates),
            ("symbols.npy", np.asarray(symbols).astype(str)),
            ("path_eligibility.npy", path_eligibility),
            ("day_base_eligibility.npy", day_base_eligibility),
        ):
            with (staged / name).open("wb") as handle:
                np.save(handle, np.asarray(array), allow_pickle=False)
        manifest = dict(identity)
        manifest["files"] = {
            key: {"name": name, "sha256": _sha256_file(staged / name)}
            for key, name in (
                ("weak", "weak.npy"),
                ("dates", "dates.npy"),
                ("symbols", "symbols.npy"),
                ("path_eligibility", "path_eligibility.npy"),
                ("day_base_eligibility", "day_base_eligibility.npy"),
            )
        }
        (staged / "manifest.json").write_bytes(
            json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
        )
        os.replace(staged, directory)
    finally:
        if staged.exists():
            shutil.rmtree(staged)
    return _validate_chunk_manifest(
        directory,
        identity,
        verify_files=True,
        scan_weak_values=True,
    )


@dataclass(frozen=True)
class LongChunk:
    directory: Path
    weak: np.ndarray
    dates: np.ndarray
    symbols: np.ndarray
    path_eligibility: np.ndarray
    day_base_eligibility: np.ndarray
    manifest: Mapping[str, Any]


def load_long_chunk(
    round_name: str,
    path: str,
    model_year: int,
    seed: int,
    calendar_year: int,
    *,
    strict_hash: bool = True,
) -> LongChunk:
    directory = _long_chunk_dir(round_name, path, model_year, seed, calendar_year)
    expected = {
        "round": round_name,
        "path": path,
        "model_year": int(model_year),
        "seed": int(seed),
        "calendar_year": int(calendar_year),
        "raw_unmasked": True,
    }
    manifest = (
        _validate_chunk_manifest_cached(directory, expected)
        if strict_hash
        else _validate_chunk_manifest(directory, expected, verify_files=False, scan_weak_values=False)
    )
    dims = _head_dims_from_manifest(manifest, context=str(directory))
    expected_dims = _path_head_dims(round_name, path)
    if dims != expected_dims:
        raise ValueError(f"{directory}: head dims {dims} != runtime {expected_dims}")
    return LongChunk(
        directory=directory,
        weak=np.load(directory / "weak.npy", allow_pickle=False, mmap_mode="r"),
        dates=np.load(directory / "dates.npy", allow_pickle=False, mmap_mode="r"),
        symbols=np.load(directory / "symbols.npy", allow_pickle=False, mmap_mode="r"),
        path_eligibility=np.load(directory / "path_eligibility.npy", allow_pickle=False, mmap_mode="r"),
        day_base_eligibility=np.load(directory / "day_base_eligibility.npy", allow_pickle=False, mmap_mode="r"),
        manifest=manifest,
    )


def long_infer(
    *,
    path: str,
    model_years: Sequence[int],
    seeds: Sequence[int] = SEEDS,
    round_name: str = "r3",
    device: str | torch.device = "cuda",
) -> list[dict[str, Any]]:
    if path not in PATHS:
        raise ValueError(f"未知 path={path}")
    years = parse_years(model_years)
    target_device = torch.device(device)
    completed: list[dict[str, Any]] = []
    with _trainer_runtime(path, round_name):
        head_dims = HeadDims(int(TR.ALPHA_COUNT), int(TR.RISK_COUNT))
        pack = TR.load_pack()
        TR._verify_checkpoints(
            years, [int(seed) for seed in seeds], require_no_resume=True,
            expected_pack_identity=TR._validated_pack_identity(pack),
        )
        pack_dates = np.asarray(pack["dates"])
        symbols = np.asarray(pack["symbols"]).astype(str)
        path_mask_all = np.asarray(pack["feature_eligibility"], dtype=bool)
        day_mask_all = np.asarray(pack["feat_day_available"], dtype=bool)
        if path_mask_all.shape != day_mask_all.shape:
            raise ValueError("path/day eligibility shape 漂移")
        gpu_pack = TR._GpuPack(pack, target_device) if target_device.type == "cuda" else None
        dummy_y = np.zeros_like(pack["y_mse"])

        for model_year in years:
            infer_years = range(model_year - 11, model_year + 1)
            for seed in seeds:
                checkpoint = TR._ckpt_path(model_year, int(seed))
                checkpoint_sha = _sha256_file(checkpoint)
                payload = torch.load(checkpoint, map_location="cpu", weights_only=False)
                checkpoint_manifest = validate_checkpoint_identity(
                    payload,
                    path=path,
                    variant=TR.VARIANT,
                    model_year=model_year,
                    seed=int(seed),
                    expected_code_sha256=TR._code_sha256(),
                    expected_head_dims=head_dims,
                )
                model = TR._new_model().to(target_device).float()
                model.load_state_dict(payload["state_dict"])
                model.eval()

                def predictor(position: int, _model: Any = model) -> np.ndarray:
                    if target_device.type == "cuda":
                        batch = TR._batch_gpu(gpu_pack, position)
                        if batch is None:
                            raise RuntimeError(f"t={position} 无法构造 GPU batch")
                        x = batch[0]
                    elif TR.RECIPE.kind == "daily_blocks":
                        x_np, _ = FM.build_image_sample(
                            pack["fields"], pack["close_adj"], position, pack["scaler"], dummy_y, recipe=TR.RECIPE.path
                        )
                        x = torch.from_numpy(x_np).to(target_device)
                    else:
                        x_np, _ = FM.build_intraday_sample(pack["bars_rel"], position, pack["scaler"], dummy_y)
                        x = torch.from_numpy(x_np).to(target_device)
                    with torch.inference_mode():
                        output = _model(x)["all_factors"]
                    return output.detach().float().cpu().numpy()

                pack_years = TR._year_of(pack_dates)
                for calendar_year in infer_years:
                    # 选日口径必须与 serving 精确轴 (_expected_serving_axes,
                    # feature_eligibility) 一致; 用 feat_day_available 会在
                    # 分钟数据断供日 (如 intraday 2026-06-12 起) 多选 11 天,
                    # 导致 target chunk 日期轴与 serving 漂移。
                    positions = [
                        t
                        for t in range(TR.RECIPE.lookback, len(pack_dates))
                        if pack_years[t] == calendar_year and int(path_mask_all[t].sum()) >= FM.MIN_CROSS_SECTION
                    ]
                    if not positions:
                        if model_year == 2017 and calendar_year < 2017:
                            continue
                        raise RuntimeError(
                            f"{path}/Y={model_year}/s={seed}: calendar_year={calendar_year} 无可推理截面"
                        )
                    chunk_dates = pack_dates[positions]
                    path_mask = path_mask_all[positions]
                    day_mask = day_mask_all[positions]
                    serving_reference = None
                    if calendar_year == model_year:
                        serving_path = TR.SERVING_ROOT / str(model_year) / f"seed_{int(seed)}_weak.npz"
                        if not serving_path.exists() or serving_path.stat().st_size == 0:
                            raise FileNotFoundError(
                                f"LONG target-year 必须先有 masked serving weak 供数值对拍: {serving_path}"
                            )
                        serving_reference = _sha256_file(serving_path)
                    identity = _long_identity(
                        round_name=round_name,
                        path=path,
                        variant=TR.VARIANT,
                        model_year=model_year,
                        seed=int(seed),
                        calendar_year=calendar_year,
                        checkpoint_sha256=checkpoint_sha,
                        code_sha256=checkpoint_manifest["code_sha256"],
                        dates=chunk_dates,
                        symbols=symbols,
                        path_eligibility=path_mask,
                        day_base_eligibility=day_mask,
                        head_dims=head_dims,
                        serving_reference_sha256=serving_reference,
                    )
                    directory = _long_chunk_dir(round_name, path, model_year, int(seed), calendar_year)
                    manifest = _write_long_chunk_from_predictor(
                        directory,
                        identity=identity,
                        positions=positions,
                        dates=chunk_dates,
                        symbols=symbols,
                        path_eligibility=path_mask,
                        day_base_eligibility=day_mask,
                        predictor=predictor,
                    )
                    if calendar_year == model_year:
                        _validate_target_chunk_against_serving(directory, pack, model_year, int(seed))
                    completed.append(manifest)
                    _log(f"LONG {path}/Y={model_year}/s={seed}/{calendar_year}: {len(positions)} 日完成")
                del model, payload
                if target_device.type == "cuda":
                    torch.cuda.empty_cache()
        return completed


def verify_long_completion(
    *,
    round_name: str,
    paths: Sequence[str],
    model_years: Sequence[int],
    seeds: Sequence[int],
) -> dict[str, Any]:
    """独立 master 门禁：所有 LONG chunk 逐文件 SHA，逐数组身份与 weak finite。"""
    if round_name != "r4":
        raise ValueError("R4 Stage-2 LONG completion gate 不得用于 R3")
    requested_paths = tuple(paths)
    if set(requested_paths) != set(PATHS) or len(requested_paths) != len(PATHS):
        raise ValueError(f"R4 LONG completion 必须精确覆盖 {PATHS}")
    years = parse_years(model_years)
    expected_years = list(range(2017, 2027))
    if years != expected_years:
        raise ValueError(f"R4 LONG completion 必须精确覆盖 {expected_years}")
    requested_seeds = tuple(int(seed) for seed in seeds)
    if requested_seeds != SEEDS:
        raise ValueError(f"R4 LONG completion 必须使用固定五 seed {SEEDS}")

    expected_count = 1800
    verified = 0
    for path in PATHS:
        with _trainer_runtime(path, round_name):
            head_dims = HeadDims(int(TR.ALPHA_COUNT), int(TR.RISK_COUNT))
            pack = TR.load_pack()
            for model_year in years:
                for seed in SEEDS:
                    checkpoint_path = TR._ckpt_path(model_year, seed)
                    if not checkpoint_path.is_file() or checkpoint_path.stat().st_size == 0:
                        raise FileNotFoundError(f"R4 LONG completion 缺 checkpoint: {checkpoint_path}")
                    checkpoint_sha256 = _sha256_file(checkpoint_path)
                    serving_path = TR.SERVING_ROOT / str(model_year) / f"seed_{seed}_weak.npz"
                    if not serving_path.is_file() or serving_path.stat().st_size == 0:
                        raise FileNotFoundError(f"R4 LONG completion 缺 serving: {serving_path}")
                    serving_sha256 = _sha256_file(serving_path)
                    for calendar_year in range(model_year - 11, model_year + 1):
                        directory = _long_chunk_dir(round_name, path, model_year, seed, calendar_year)
                        expected = {
                            "schema_version": SCHEMA_VERSION,
                            "kind": "abcm_r4_long_raw_weak_calendar_chunk",
                            "tree_variants": ["huayuan_short_ensemble", "huayuan_long_ensemble"],
                            "round": round_name,
                            "path": path,
                            "variant": TR.VARIANT,
                            "model_year": model_year,
                            "seed": seed,
                            "calendar_year": calendar_year,
                            "infer_start": f"{model_year - 11}-01-01",
                            "infer_end": f"{model_year}-12-31",
                            "checkpoint_sha256": checkpoint_sha256,
                            "serving_reference_sha256": (serving_sha256 if calendar_year == model_year else None),
                            "postprocess_code_sha256": _postprocess_code_sha256(),
                            "raw_unmasked": True,
                            "alpha_dim": head_dims.alpha,
                            "risk_dim": head_dims.risk,
                            "weak_dim": head_dims.weak,
                            "prediction_mask_policy": "feature-only; numerical labels forbidden",
                        }
                        manifest = _validate_chunk_manifest_cached(directory, expected)
                        if not TR._code_sha256_matches(manifest.get("code_sha256")):
                            raise RuntimeError(f"R4 LONG training code identity 漂移: {directory}")
                        if _head_dims_from_manifest(manifest, context=str(directory)) != head_dims:
                            raise RuntimeError(f"R4 LONG head dims 漂移: {directory}")
                        if calendar_year == model_year:
                            _validate_target_chunk_against_serving(directory, pack, model_year, seed)
                        verified += 1
            del pack
            gc.collect()

    long_root = _cache_root(round_name) / "long"
    actual_manifest_count = (
        len(
            [
                manifest_path
                for manifest_path in long_root.rglob("manifest.json")
                if not any(".tmp." in part for part in manifest_path.relative_to(long_root).parts)
            ]
        )
        if long_root.is_dir()
        else 0
    )
    actual_chunk_dir_count = (
        len(
            [
                path
                for path in long_root.glob("*/model_year=*/seed=*/calendar_year=*")
                if path.is_dir() and ".tmp." not in path.name
            ]
        )
        if long_root.is_dir()
        else 0
    )
    if (
        verified != expected_count
        or actual_manifest_count != expected_count
        or actual_chunk_dir_count != expected_count
    ):
        raise RuntimeError(
            "R4 LONG exact-set 漂移: "
            f"verified={verified}, manifests={actual_manifest_count}, "
            f"chunk_dirs={actual_chunk_dir_count}, expected={expected_count}"
        )
    return {
        "round": round_name,
        "paths": list(PATHS),
        "model_years": years,
        "seeds": list(SEEDS),
        "verified_chunks": verified,
        "status": "PASS",
        "postprocess_code_sha256": _postprocess_code_sha256(),
    }


# ---------------------------------------------------------------------------
# D/E. 双树共享纯函数、按年 reader 与内存受控训练
# ---------------------------------------------------------------------------


def combine_path_blocks(
    blocks: Mapping[str, np.ndarray],
    *,
    order: Sequence[str],
    eligibilities: Mapping[str, np.ndarray] | None = None,
    fill_ineligible: bool = False,
    path_dims: Mapping[str, int] | None = None,
) -> np.ndarray:
    """按显式列序拼 path；Huayuan 可把各路缺块置 0，server 保留 raw weak。"""
    if set(order) != set(blocks):
        raise ValueError(f"path block 集合与 order 不一致: {set(blocks)} != {set(order)}")
    widths = PATH_DIMS if path_dims is None else path_dims
    if set(order) != set(widths):
        raise ValueError(f"path dims 集合与 order 不一致: {set(widths)} != {set(order)}")
    first_shape: tuple[int, ...] | None = None
    output: list[np.ndarray] = []
    for path in order:
        block = np.asarray(blocks[path], dtype=np.float32)
        if block.ndim < 2 or block.shape[-1] != int(widths[path]):
            raise ValueError(f"{path} weak shape 非法: {block.shape}")
        if first_shape is None:
            first_shape = block.shape[:-1]
        elif block.shape[:-1] != first_shape:
            raise ValueError(f"{path} weak 轴与首路漂移: {block.shape[:-1]} != {first_shape}")
        if fill_ineligible:
            if eligibilities is None or path not in eligibilities:
                raise ValueError(f"{path} 缺 eligibility，不能执行 outer/fill0")
            mask = np.asarray(eligibilities[path], dtype=bool)
            if mask.shape != block.shape[:-1]:
                raise ValueError(f"{path} eligibility shape 漂移")
            block = np.where(mask[..., None], block, 0.0).astype(np.float32, copy=False)
        output.append(block)
    return np.concatenate(output, axis=-1)


def seed_mean_weak(seed_arrays: Sequence[np.ndarray]) -> np.ndarray:
    """server 的 seed-first 算术平均，保持 float32 累加且拒绝缺 seed。"""
    if len(seed_arrays) != len(SEEDS):
        raise ValueError(f"server weak 必须完整五 seed，收到 {len(seed_arrays)}")
    reference = np.asarray(seed_arrays[0], dtype=np.float32)
    total = reference.copy()
    for index, array in enumerate(seed_arrays[1:], start=1):
        current = np.asarray(array, dtype=np.float32)
        if current.shape != reference.shape:
            raise ValueError(f"seed[{index}] weak shape 漂移")
        np.add(total, current, out=total)
    total /= np.float32(len(seed_arrays))
    return total


def server_embargo_mask(n_dates: int, *, boundary_year: bool) -> np.ndarray:
    """server literal ``range(shape[0]-12)``：只在边界年丢精确 12 行。"""
    if n_dates < 0:
        raise ValueError("n_dates 不能为负")
    mask = np.ones(n_dates, dtype=bool)
    if boundary_year:
        mask[max(0, n_dates - FM.VAL_TAIL_TRIM_DAYS) :] = False
    return mask


def huayuan_embargo_mask(
    dates: np.ndarray,
    row_has_training_sample: np.ndarray,
) -> tuple[np.ndarray, pd.Timestamp | None]:
    """源码 ``date <= valid_dates[-12]``：保留倒数第 12 日，实际丢 11 日。"""
    date_index = pd.DatetimeIndex(pd.to_datetime(dates))
    valid = np.asarray(row_has_training_sample, dtype=bool)
    if valid.shape != (len(date_index),):
        raise ValueError("row_has_training_sample shape 与 dates 不一致")
    valid_dates = date_index[valid]
    if len(valid_dates) < 12:
        raise RuntimeError(
            "Huayuan LONG 有效截面不足12，无法执行字面 valid_dates[-12]: "
            f"{len(valid_dates)}"
        )
    cutoff = valid_dates[-12]
    return np.asarray(date_index <= cutoff, dtype=bool), pd.Timestamp(cutoff)


def server_seed_first_predict(
    train_by_seed: Sequence[np.ndarray],
    test_by_seed: Sequence[np.ndarray],
    labels: np.ndarray,
    fit_factory: Callable[[np.ndarray, np.ndarray, Mapping[str, Any]], Any],
) -> np.ndarray:
    """可注入小模型的 server 聚合顺序契约。"""
    x_train = seed_mean_weak(train_by_seed)
    x_test = seed_mean_weak(test_by_seed)
    model = fit_factory(x_train, np.asarray(labels), dict(SERVER_TREE_PARAMS))
    return np.asarray(model.predict(x_test))


def huayuan_tree_first_predict(
    train_by_seed: Sequence[np.ndarray],
    test_by_seed: Sequence[np.ndarray],
    labels: np.ndarray,
    fit_factory: Callable[[np.ndarray, np.ndarray, Mapping[str, Any]], Any],
    seeds: Sequence[int] = SEEDS,
) -> np.ndarray:
    """可注入小模型的 Huayuan 每 seed 一树、预测后平均契约。"""
    if not (len(train_by_seed) == len(test_by_seed) == len(seeds)):
        raise ValueError("Huayuan 必须 train/test/seed 一一对应且完整")
    predictions = []
    for seed, x_train, x_test in zip(seeds, train_by_seed, test_by_seed, strict=True):
        params = dict(HUAYUAN_TREE_PARAMS, seed=int(seed))
        model = fit_factory(np.asarray(x_train), np.asarray(labels), params)
        predictions.append(np.asarray(model.predict(np.asarray(x_test))))
    return np.mean(np.stack(predictions, axis=0), axis=0)


def _assert_long_axes(chunks: Sequence[LongChunk], context: str) -> None:
    if not chunks:
        raise ValueError(f"{context}: 无 LONG chunk")
    reference = chunks[0]
    for index, chunk in enumerate(chunks[1:], start=1):
        if not np.array_equal(chunk.dates, reference.dates):
            raise ValueError(f"{context}: chunk[{index}] 日期轴漂移")
        if not np.array_equal(np.asarray(chunk.symbols).astype(str), np.asarray(reference.symbols).astype(str)):
            raise ValueError(f"{context}: chunk[{index}] 股票轴漂移")
        if not np.array_equal(chunk.day_base_eligibility, reference.day_base_eligibility):
            raise ValueError(f"{context}: chunk[{index}] day/base mask 漂移")


@dataclass
class DenseWeakYear:
    dates: np.ndarray
    symbols: np.ndarray
    blocks: dict[str, np.ndarray]
    path_eligibility: dict[str, np.ndarray]
    day_base_eligibility: np.ndarray
    input_manifests: list[Mapping[str, Any]]
    path_dims: Mapping[str, int] | None = None

    def combined(self, order: Sequence[str], *, fill_ineligible: bool) -> np.ndarray:
        return combine_path_blocks(
            self.blocks,
            order=order,
            eligibilities=self.path_eligibility,
            fill_ineligible=fill_ineligible,
            path_dims=self.path_dims,
        )


def _load_server_oos_year(
    round_name: str,
    calendar_year: int,
    seeds: Sequence[int],
) -> DenseWeakYear:
    if tuple(int(seed) for seed in seeds) != SEEDS:
        raise ValueError(f"server 必须按固定五 seed {SEEDS}，收到 {tuple(seeds)}")
    path_dims = _round_path_dims(round_name)
    blocks: dict[str, np.ndarray] = {}
    eligibilities: dict[str, np.ndarray] = {}
    manifests: list[Mapping[str, Any]] = []
    reference_chunks: list[LongChunk] = []
    for path in SERVER_PATH_ORDER:
        chunks = [load_long_chunk(round_name, path, calendar_year, int(seed), calendar_year) for seed in seeds]
        _assert_long_axes(chunks, f"server/{calendar_year}/{path}/seeds")
        first_path_mask = np.asarray(chunks[0].path_eligibility, dtype=bool)
        for chunk in chunks[1:]:
            if not np.array_equal(chunk.path_eligibility, first_path_mask):
                raise ValueError(f"server/{calendar_year}/{path}: seed 间 path mask 漂移")
        blocks[path] = seed_mean_weak([chunk.weak for chunk in chunks])
        if blocks[path].shape[-1] != path_dims[path]:
            raise ValueError(f"server/{calendar_year}/{path}: weak width 漂移")
        eligibilities[path] = first_path_mask.copy()
        manifests.extend(chunk.manifest for chunk in chunks)
        reference_chunks.extend(chunks[:1])
    _assert_long_axes(reference_chunks, f"server/{calendar_year}/paths")
    reference = reference_chunks[0]
    return DenseWeakYear(
        dates=np.asarray(reference.dates).copy(),
        symbols=np.asarray(reference.symbols).astype(str).copy(),
        blocks=blocks,
        path_eligibility=eligibilities,
        day_base_eligibility=np.asarray(reference.day_base_eligibility, dtype=bool).copy(),
        input_manifests=manifests,
        path_dims=path_dims,
    )


def _collect_server_input_manifests(
    round_name: str,
    target_year: int,
    seeds: Sequence[int],
) -> list[Mapping[str, Any]]:
    """首次消费在这里完成所有历史/目标 LONG SHA；后续候选命中进程缓存。"""
    manifests: list[Mapping[str, Any]] = []
    for calendar_year in range(2017, target_year + 1):
        path_references: list[LongChunk] = []
        for path in SERVER_PATH_ORDER:
            chunks = [load_long_chunk(round_name, path, calendar_year, int(seed), calendar_year) for seed in seeds]
            _assert_long_axes(chunks, f"server/{calendar_year}/{path}/completion")
            reference_mask = np.asarray(chunks[0].path_eligibility, dtype=bool)
            for chunk in chunks[1:]:
                if not np.array_equal(chunk.path_eligibility, reference_mask):
                    raise RuntimeError(f"server/{calendar_year}/{path}: seed path mask 漂移")
            manifests.extend(chunk.manifest for chunk in chunks)
            path_references.append(chunks[0])
        _assert_long_axes(path_references, f"server/{calendar_year}/paths/completion")
    return manifests


# 2026 推理与回测截止日 (用户 2026-07-23 决策): intraday 分钟数据 2026-06-12
# 断供导致三路 2026 日期覆盖分叉 (weekly/daily 到 06-29, intraday 到 06-11)。
# 统一截断至 2026-06-01 (含): 三路径聚合轴对齐, 回测窗口干净。
_R4_CALENDAR_HORIZON_CUTOFFS: dict[int, pd.Timestamp] = {
    2026: pd.Timestamp("2026-06-01"),
}

# 语义等价白名单 (用户 2026-07-23 批准): 该版 postprocess 与当前版在 LONG
# chunk 计算语义上完全等价 — 两版差异仅为 _load_huayuan_year 的 2026 加载
# 截断 (消费端口径), 不涉及 chunk 内容/选日/校验。仅 LONG chunk 身份校验
# 接受, 其他产物 (consolidation/label/huayuan) 仍严格绑定当前 sha。
_LEGACY_LONG_POSTPROCESS_SHA256_EQUIVALENT = frozenset({
    "816c2858125e109c20a9054c4054d7e9a789ddafaab822f73bd4db2d601e18ef",
})


def _slice_long_chunk_before(chunk: LongChunk, cutoff: pd.Timestamp) -> LongChunk:
    dates = pd.DatetimeIndex(pd.to_datetime(chunk.dates))
    keep = np.asarray(dates <= cutoff)
    if not bool(keep.any()):
        raise ValueError(
            f"LONG chunk {chunk.directory} 在截止日 {cutoff.date()} 前无数据"
        )
    return LongChunk(
        directory=chunk.directory,
        weak=np.asarray(chunk.weak)[keep],
        dates=np.asarray(chunk.dates)[keep],
        symbols=chunk.symbols,
        path_eligibility=np.asarray(chunk.path_eligibility, dtype=bool)[keep],
        day_base_eligibility=np.asarray(chunk.day_base_eligibility, dtype=bool)[keep],
        manifest=chunk.manifest,
    )


def _load_huayuan_year(
    round_name: str,
    model_year: int,
    seed: int,
    calendar_year: int,
) -> DenseWeakYear:
    path_dims = _round_path_dims(round_name)
    chunks = [load_long_chunk(round_name, path, model_year, seed, calendar_year) for path in HUAYUAN_PATH_ORDER]
    horizon_cutoff = (
        _R4_CALENDAR_HORIZON_CUTOFFS.get(int(calendar_year))
        if round_name == "r4" else None
    )
    if horizon_cutoff is not None:
        chunks = [_slice_long_chunk_before(chunk, horizon_cutoff) for chunk in chunks]
    _assert_long_axes(chunks, f"huayuan/Y={model_year}/s={seed}/{calendar_year}")
    reference = chunks[0]
    for path, chunk in zip(HUAYUAN_PATH_ORDER, chunks, strict=True):
        if chunk.weak.shape[-1] != path_dims[path]:
            raise ValueError(f"huayuan/Y={model_year}/s={seed}/{calendar_year}/{path}: weak width 漂移")
    return DenseWeakYear(
        dates=np.asarray(reference.dates).copy(),
        symbols=np.asarray(reference.symbols).astype(str).copy(),
        blocks={path: np.asarray(chunk.weak) for path, chunk in zip(HUAYUAN_PATH_ORDER, chunks, strict=True)},
        path_eligibility={
            path: np.asarray(chunk.path_eligibility, dtype=bool)
            for path, chunk in zip(HUAYUAN_PATH_ORDER, chunks, strict=True)
        },
        day_base_eligibility=np.asarray(reference.day_base_eligibility, dtype=bool).copy(),
        input_manifests=[chunk.manifest for chunk in chunks],
        path_dims=path_dims,
    )


def _labels_for_dates(
    cache: LabelCache,
    dates: np.ndarray,
    symbols: np.ndarray,
    *,
    kind: str,
    eligibility: np.ndarray | None = None,
) -> np.ndarray:
    if not np.array_equal(np.asarray(symbols).astype(str), np.asarray(cache.symbols).astype(str)):
        raise ValueError("tree chunk 股票轴与 label cache 漂移")
    positions = cache.positions(dates)
    if kind == "server":
        return np.asarray(cache.server_y_neu[positions], dtype=np.float32)
    if kind == "huayuan_cached":
        return np.asarray(cache.huayuan_y_neu[positions], dtype=np.float32)
    if kind == "huayuan_dynamic":
        raw = np.asarray(cache.server_y_neu[positions], dtype=np.float32)
        if eligibility is None:
            raise ValueError("huayuan_dynamic 需要 candidate eligibility")
        return cross_section_zscore_ddof1(raw, eligibility)
    raise ValueError(f"未知 label kind={kind}")


def _fit_server_default(
    features: np.ndarray,
    labels: np.ndarray,
    params: Mapping[str, Any],
    *,
    n_jobs: int,
) -> Any:
    import lightgbm as lgb

    actual = dict(params)
    actual["n_jobs"] = int(n_jobs)
    model = lgb.LGBMRegressor(**actual)
    model.fit(features, labels)
    return model


def _fit_huayuan_default(
    features: np.ndarray,
    labels: np.ndarray,
    params: Mapping[str, Any],
    *,
    n_jobs: int,
) -> Any:
    import lightgbm as lgb

    actual = dict(params)
    actual["nthread"] = int(n_jobs)
    return lgb.train(
        actual,
        lgb.Dataset(features, label=np.asarray(labels)),
        num_boost_round=200,
    )


def _predict_model(model: Any, features: np.ndarray) -> np.ndarray:
    return np.asarray(model.predict(features), dtype=np.float32).reshape(-1)


def _atomic_model(
    path: Path,
    model: Any,
    *,
    replace_existing: bool = False,
) -> None:
    if path.exists() and path.stat().st_size > 0 and not replace_existing:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        if hasattr(model, "booster_") and hasattr(model.booster_, "save_model"):
            model.booster_.save_model(str(tmp))
        elif hasattr(model, "save_model"):
            model.save_model(str(tmp))
        else:
            tmp.write_text(
                json.dumps(
                    {
                        "class": f"{type(model).__module__}.{type(model).__qualname__}",
                        "repr": repr(model),
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
        if not tmp.exists() or tmp.stat().st_size == 0:
            raise RuntimeError("模型 save_model 未产生非空文件")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _score_frame(
    model: Any,
    features: np.ndarray,
    dates: np.ndarray,
    symbols: np.ndarray,
    feature_mask: np.ndarray,
) -> pd.DataFrame:
    mask = prediction_mask(feature_mask)
    if mask.shape != features.shape[:-1]:
        raise ValueError("prediction feature mask 与 weak 轴不一致")
    score = np.full(mask.shape, np.nan, dtype=np.float32)
    for day in range(features.shape[0]):
        # 模型对完整共同股票轴预测；只在写出时套截至 T 的 feature mask。
        predicted = _predict_model(model, features[day])
        if predicted.shape != (features.shape[1],):
            raise ValueError("tree predict 输出股票数漂移")
        score[day, mask[day]] = predicted[mask[day]]
    return pd.DataFrame(
        score,
        index=pd.DatetimeIndex(pd.to_datetime(dates)),
        columns=pd.Index(np.asarray(symbols).astype(str)),
    )


def _manifest_input_ids(manifests: Iterable[Mapping[str, Any]]) -> list[str]:
    return sorted(_json_sha256(dict(manifest)) for manifest in manifests)


def _tree_year_dir(
    *,
    root: Path,
    mode: str,
    candidate: str,
    target_year: int,
    seed: int | None,
) -> Path:
    directory = root / mode / candidate
    if seed is not None:
        directory = directory / "per_seed" / f"seed={seed}"
    return directory / f"year={target_year}"


def _tree_month_dir(
    *,
    root: Path,
    mode: str,
    candidate: str,
    target_month: str,
    seed: int,
) -> Path:
    period = pd.Period(target_month, freq="M")
    return root / mode / candidate / "per_seed" / f"seed={seed}" / f"year={period.year}" / f"month={period}"


def _tree_expected_manifest_fields(
    *,
    mode: str,
    candidate: str,
    target_year: int,
    seed: int | None,
    score_shape: Sequence[int],
    semantics: Mapping[str, Any],
    input_manifests: Iterable[Mapping[str, Any]],
    sample_count: int,
    feature_dim: int,
    label_manifest: Mapping[str, Any],
    round_name: str | None = None,
    head_contract: Mapping[str, HeadDims] | None = None,
    target_month: str | None = None,
) -> dict[str, Any]:
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "mode": mode,
        "candidate": candidate,
        "target_year": int(target_year),
        "seed": seed,
        "feature_dim": int(feature_dim),
        "sample_count": int(sample_count),
        "score_shape": [int(value) for value in score_shape],
        "input_manifest_sha256": _manifest_input_ids(input_manifests),
        "label_manifest_sha256": _json_sha256(dict(label_manifest)),
        "prediction_mask": "feature-only; numerical label never joined",
        "semantics": json.loads(json.dumps(dict(semantics), ensure_ascii=False, default=str)),
        "postprocess_code_sha256": _postprocess_code_sha256(),
    }
    if round_name is not None:
        manifest["round"] = round_name
    if head_contract is not None:
        manifest["head_dims"] = {path: dims.as_dict() for path, dims in head_contract.items()}
    if target_month is not None:
        period = pd.Period(target_month, freq="M")
        if period.year != int(target_year):
            raise ValueError(f"target_month={period} 不属于 target_year={target_year}")
        manifest["target_month"] = str(period)
    return manifest


@dataclass(frozen=True)
class TreeCompletion:
    complete: bool
    replace_orphans: bool
    manifest: Mapping[str, Any] | None = None


def _tree_completion_gate(
    directory: Path,
    expected: Mapping[str, Any],
) -> TreeCompletion:
    """manifest 是最后提交点；有 manifest 后任何缺件/漂移都必须报错。"""
    score_path = directory / "score.parquet"
    model_path = directory / "model.txt"
    manifest_path = directory / "manifest.json"
    if not manifest_path.exists():
        return TreeCompletion(
            complete=False,
            replace_orphans=score_path.exists() or model_path.exists(),
        )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"tree manifest 不可读: {manifest_path} ({exc})") from exc
    for artifact in (score_path, model_path):
        if not artifact.exists() or artifact.stat().st_size == 0:
            raise RuntimeError(f"tree manifest 已提交但产物缺失/为空，拒绝静默重算: {artifact}")
    for key, value in expected.items():
        if key not in manifest or manifest[key] != value:
            raise RuntimeError(
                f"tree manifest 字段 {key} 漂移，拒绝复用: {manifest.get(key)!r} != {value!r} ({manifest_path})"
            )
    score_sha = _sha256_file(score_path)
    model_sha = _sha256_file(model_path)
    if manifest.get("score_sha256") != score_sha:
        raise RuntimeError(f"tree score SHA 漂移，拒绝复用: {score_path}")
    if manifest.get("model_sha256") != model_sha:
        raise RuntimeError(f"tree model SHA 漂移，拒绝复用: {model_path}")
    try:
        score = pd.read_parquet(score_path)
    except Exception as exc:
        raise RuntimeError(f"tree score parquet 不可读: {score_path} ({exc})") from exc
    if list(score.shape) != list(expected["score_shape"]):
        raise RuntimeError(f"tree score shape 漂移: {list(score.shape)} != {expected['score_shape']} ({score_path})")
    target_year = int(expected["target_year"])
    target_month = expected.get("target_month")
    is_datetime = isinstance(score.index, pd.DatetimeIndex)
    valid_period = np.asarray(score.index.year == target_year) if is_datetime else np.zeros(len(score), dtype=bool)
    if target_month is not None and is_datetime:
        valid_period &= np.asarray(score.index.to_period("M") == pd.Period(target_month, freq="M"))
    if (
        not is_datetime
        or score.index.has_duplicates
        or not score.index.is_monotonic_increasing
        or not bool(valid_period.all())
    ):
        expected_period = target_month or str(target_year)
        raise RuntimeError(f"tree score 日期轴非法或不属于 {expected_period}: {score_path}")
    return TreeCompletion(complete=True, replace_orphans=False, manifest=manifest)


def _write_tree_result(
    *,
    root: Path,
    mode: str,
    candidate: str,
    target_year: int,
    score: pd.DataFrame,
    model: Any,
    semantics: Mapping[str, Any],
    input_manifests: Iterable[Mapping[str, Any]],
    sample_count: int,
    feature_dim: int,
    label_manifest: Mapping[str, Any],
    seed: int | None = None,
    replace_orphans: bool = False,
    round_name: str | None = None,
    head_contract: Mapping[str, HeadDims] | None = None,
    target_month: str | None = None,
) -> dict[str, Any]:
    input_list = list(input_manifests)
    if target_month is None:
        year_dir = _tree_year_dir(root=root, mode=mode, candidate=candidate, target_year=target_year, seed=seed)
    else:
        if seed is None:
            raise ValueError("月度 tree result 必须有 seed")
        year_dir = _tree_month_dir(root=root, mode=mode, candidate=candidate, target_month=target_month, seed=seed)
    score_path = year_dir / "score.parquet"
    model_path = year_dir / "model.txt"
    expected = _tree_expected_manifest_fields(
        mode=mode,
        candidate=candidate,
        target_year=target_year,
        seed=seed,
        score_shape=score.shape,
        semantics=semantics,
        input_manifests=input_list,
        sample_count=sample_count,
        feature_dim=feature_dim,
        label_manifest=label_manifest,
        round_name=round_name,
        head_contract=head_contract,
        target_month=target_month,
    )
    _atomic_frame(score_path, score, replace_existing=replace_orphans)
    _atomic_model(model_path, model, replace_existing=replace_orphans)
    manifest = {
        **expected,
        "score_sha256": _sha256_file(score_path),
        "model_sha256": _sha256_file(model_path),
    }
    _atomic_json(year_dir / "manifest.json", manifest)
    completed = _tree_completion_gate(year_dir, expected)
    if not completed.complete or completed.manifest is None:
        raise RuntimeError(f"tree 产物提交后 completion gate 未通过: {year_dir}")
    return dict(completed.manifest)


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(character in "0123456789abcdef" for character in value)


def _huayuan_input_manifest_ids(
    *,
    round_name: str,
    target_year: int,
    seed: int,
    calendar_years: Iterable[int],
) -> list[str]:
    """从当前 LONG manifest 重建 tree 输入身份，不重读大 weak 数组。"""
    manifests: list[Mapping[str, Any]] = []
    head_contract = _round_head_contract(round_name)
    for calendar_year in calendar_years:
        for path in HUAYUAN_PATH_ORDER:
            directory = _long_chunk_dir(round_name, path, int(target_year), int(seed), int(calendar_year))
            manifest_path = directory / "manifest.json"
            if not manifest_path.is_file():
                raise FileNotFoundError(f"Huayuan 输入 LONG manifest 缺失: {manifest_path}")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            with _trainer_runtime(path, round_name):
                expected_variant = TR.VARIANT
                code_identity_valid = TR._code_sha256_matches(manifest.get("code_sha256"))
            expected_kind = (
                "abcm_r4_long_raw_weak_calendar_chunk" if round_name == "r4" else "abcm_r3_long_raw_weak_calendar_chunk"
            )
            expected = {
                "schema_version": SCHEMA_VERSION,
                "kind": expected_kind,
                "round": round_name,
                "path": path,
                "variant": expected_variant,
                "model_year": int(target_year),
                "seed": int(seed),
                "calendar_year": int(calendar_year),
                "infer_start": f"{int(target_year) - 11}-01-01",
                "infer_end": f"{int(target_year)}-12-31",
                "raw_unmasked": True,
                "prediction_mask_policy": ("feature-only; numerical labels forbidden"),
            }
            for key, value in expected.items():
                if manifest.get(key) != value:
                    raise RuntimeError(f"Huayuan LONG input {key} 漂移: {manifest_path}")
            tree_variants = manifest.get("tree_variants")
            if not isinstance(tree_variants, list) or "huayuan_long_ensemble" not in tree_variants:
                raise RuntimeError(f"Huayuan LONG input tree_variants 漂移: {manifest_path}")
            if not code_identity_valid:
                raise RuntimeError(f"Huayuan LONG input training code identity 漂移: {manifest_path}")
            if not _is_sha256(manifest.get("checkpoint_sha256")):
                raise RuntimeError(f"Huayuan LONG input checkpoint identity 非法: {manifest_path}")
            serving_reference = manifest.get("serving_reference_sha256")
            if int(calendar_year) == int(target_year):
                if not _is_sha256(serving_reference):
                    raise RuntimeError(f"Huayuan LONG target-year serving identity 非法: {manifest_path}")
            elif serving_reference is not None:
                raise RuntimeError(f"Huayuan LONG history serving identity 非空: {manifest_path}")
            if _head_dims_from_manifest(manifest, context=str(manifest_path)) != head_contract[path]:
                raise RuntimeError(f"Huayuan LONG input head dims 漂移: {manifest_path}")
            expected_shape = manifest.get("shape")
            if (
                not isinstance(expected_shape, list)
                or len(expected_shape) != 3
                or any(not isinstance(value, int) or value <= 0 for value in expected_shape)
                or expected_shape[-1] != head_contract[path].weak
            ):
                raise RuntimeError(f"Huayuan LONG input shape identity 非法: {manifest_path}")
            for key in (
                "dates_sha256",
                "symbols_sha256",
                "path_eligibility_sha256",
                "day_base_eligibility_sha256",
            ):
                if not _is_sha256(manifest.get(key)):
                    raise RuntimeError(f"Huayuan LONG input {key} 非法: {manifest_path}")
            files = manifest.get("files")
            if not isinstance(files, Mapping) or any(
                (files.get(key) or {}).get("name") != name or not _is_sha256((files.get(key) or {}).get("sha256"))
                for key, name in _LONG_CHUNK_FILES.items()
            ):
                raise RuntimeError(f"Huayuan LONG input files identity 不完整: {manifest_path}")
            if not _is_sha256(manifest.get("postprocess_code_sha256")):
                raise RuntimeError(f"Huayuan LONG input postprocess identity 非法: {manifest_path}")
            manifests.append(manifest)
    return _manifest_input_ids(manifests)


def _expected_huayuan_feature_dim(
    candidate: str,
    head_contract: Mapping[str, HeadDims],
) -> int:
    if candidate == "combined":
        return sum(dims.weak for dims in head_contract.values())
    if candidate not in HUAYUAN_PATH_ORDER:
        raise ValueError(f"未知 Huayuan candidate={candidate}")
    return head_contract[candidate].weak


def _validate_huayuan_aggregate_input(
    *,
    directory: Path,
    round_name: str,
    mode: str,
    candidate: str,
    target_year: int,
    seed: int,
    expected_feature_dim: int,
    expected_head_contract: Mapping[str, HeadDims],
    expected_label_manifest_sha256: str,
    expected_input_manifest_sha256: Sequence[str],
    target_month: str | None = None,
) -> tuple[pd.DataFrame, Mapping[str, Any]]:
    """聚合前重验 tree commit marker 与全部直接/上游身份。"""
    score_path = directory / "score.parquet"
    model_path = directory / "model.txt"
    manifest_path = directory / "manifest.json"
    for artifact in (score_path, model_path, manifest_path):
        if not artifact.is_file() or artifact.stat().st_size == 0:
            raise FileNotFoundError(f"Huayuan 聚合输入缺失/为空: {artifact}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_identity: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "mode": mode,
        "candidate": candidate,
        "target_year": int(target_year),
        "seed": int(seed),
        "feature_dim": int(expected_feature_dim),
        "label_manifest_sha256": expected_label_manifest_sha256,
        "input_manifest_sha256": sorted(expected_input_manifest_sha256),
        "prediction_mask": "feature-only; numerical label never joined",
    }
    if target_month is not None:
        expected_identity["target_month"] = str(pd.Period(target_month, freq="M"))
    for key, value in expected_identity.items():
        if manifest.get(key) != value:
            raise RuntimeError(f"Huayuan 聚合输入 {key} 漂移: {manifest.get(key)!r} != {value!r} ({manifest_path})")

    head_payload = {path: dims.as_dict() for path, dims in expected_head_contract.items()}
    if round_name == "r4":
        if manifest.get("round") != round_name:
            raise RuntimeError(f"R4 Huayuan tree round 漂移: {manifest_path}")
        if manifest.get("head_dims") != head_payload:
            raise RuntimeError(f"R4 Huayuan tree head dims 漂移: {manifest_path}")
        if manifest.get("postprocess_code_sha256") != _postprocess_code_sha256():
            raise RuntimeError(f"R4 Huayuan tree postprocess identity 漂移: {manifest_path}")
    else:
        # 既有 R3 tree manifest 可无 round/head_dims；显式字段一旦存在必须正确。
        if manifest.get("round", "r3") != "r3":
            raise RuntimeError(f"R3 Huayuan tree round 漂移: {manifest_path}")
        if "head_dims" in manifest and manifest.get("head_dims") != head_payload:
            raise RuntimeError(f"R3 Huayuan tree head dims 漂移: {manifest_path}")
        if not _is_sha256(manifest.get("postprocess_code_sha256")):
            raise RuntimeError(f"R3 Huayuan tree postprocess identity 非法: {manifest_path}")

    if manifest.get("score_sha256") != _sha256_file(score_path):
        raise RuntimeError(f"Huayuan tree score SHA 漂移: {score_path}")
    if manifest.get("model_sha256") != _sha256_file(model_path):
        raise RuntimeError(f"Huayuan tree model SHA 漂移: {model_path}")
    score = pd.read_parquet(score_path)
    if manifest.get("score_shape") != list(score.shape):
        raise RuntimeError(f"Huayuan tree score shape 漂移: {score_path}")
    period_mask = (
        np.asarray(score.index.year == int(target_year), dtype=bool)
        if isinstance(score.index, pd.DatetimeIndex)
        else np.zeros(len(score), bool)
    )
    if target_month is not None and isinstance(score.index, pd.DatetimeIndex):
        period_mask &= np.asarray(score.index.to_period("M") == pd.Period(target_month, freq="M"))
    if (
        not isinstance(score.index, pd.DatetimeIndex)
        or score.index.has_duplicates
        or not score.index.is_monotonic_increasing
        or not bool(period_mask.all())
    ):
        raise RuntimeError(f"Huayuan tree score 日期轴非法: {score_path}")
    return score, manifest


def _materialize_rows(
    *,
    total_rows: int,
    feature_dim: int,
    work_root: Path,
    fill: Callable[[np.memmap, np.memmap], int],
) -> contextlib.AbstractContextManager[tuple[np.ndarray, np.ndarray]]:
    """创建临时 npy memmap；context 退出即释放，避免全历史 Python list。"""

    @contextlib.contextmanager
    def manager() -> Iterator[tuple[np.ndarray, np.ndarray]]:
        if total_rows <= 0:
            raise RuntimeError("tree 训练样本数为 0")
        work_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="tree_rows_", dir=work_root) as temp:
            temp_path = Path(temp)
            x = np.lib.format.open_memmap(
                temp_path / "x.npy", mode="w+", dtype=np.float32, shape=(total_rows, feature_dim)
            )
            y = np.lib.format.open_memmap(temp_path / "y.npy", mode="w+", dtype=np.float32, shape=(total_rows,))
            written = fill(x, y)
            if written != total_rows:
                raise RuntimeError(f"tree memmap 写入数 {written} != 预估 {total_rows}")
            x.flush()
            y.flush()
            yield x, y
            del x, y

    return manager()


def _tree_work_root(round_name: str, *parts: str) -> Path:
    """R4 树训练的 x/y memmap 必须由 launcher 显式定位到 node-local scratch。"""
    if round_name != "r4":
        return _cache_root(round_name) / "tree_work" / Path(*parts)
    configured = os.environ.get(_STAGE2_WORK_ROOT_ENV)
    if not configured:
        raise RuntimeError(f"R4 Stage-2 禁止将 tree memmap 回退到 Lakebase；必须设置 {_STAGE2_WORK_ROOT_ENV}")
    root = Path(configured)
    if not root.is_absolute():
        raise RuntimeError("R4 Stage-2 work root 必须是绝对路径")
    resolved = root.resolve(strict=True)
    if not resolved.is_dir():
        raise RuntimeError("R4 Stage-2 work root 不是目录")
    round_dir = _round_dir(round_name).resolve(strict=False)
    if resolved == round_dir or round_dir in resolved.parents or resolved in round_dir.parents:
        raise RuntimeError("R4 Stage-2 work root 不得位于 Lakebase round 目录内")
    return resolved / f"worker-{os.getpid()}" / "tree_work" / Path(*parts)


# ---------------------------------------------------------------------------
# D. server_single_tree
# ---------------------------------------------------------------------------


def fit_server(
    *,
    round_name: str = "r3",
    target_years: Sequence[int] = FORMAL_YEARS,
    seeds: Sequence[int] = SEEDS,
    n_jobs: int = 16,
    fit_factory: Callable[[np.ndarray, np.ndarray, Mapping[str, Any]], Any] | None = None,
) -> dict[str, Any]:
    targets = parse_years(target_years)
    if min(targets) < 2018:
        raise ValueError("server formal target 必须从 2018 开始")
    head_contract = _round_head_contract(round_name)
    path_dims = {path: dims.weak for path, dims in head_contract.items()}
    manifest_round = round_name if round_name == "r4" else None
    manifest_heads = head_contract if round_name == "r4" else None
    labels = load_label_cache(round_name)
    result_root = _result_root(round_name)
    manifests: dict[str, list[dict[str, Any]]] = {candidate: [] for candidate in ("combined", *SERVER_PATH_ORDER)}
    fitter = fit_factory

    for target_year in targets:
        train_years = list(range(2017, target_year))
        planned_input_manifests = _collect_server_input_manifests(round_name, target_year, seeds)
        counts: dict[int, tuple[int, np.ndarray]] = {}
        total_rows = 0
        for year in train_years:
            probe = load_long_chunk(round_name, "daily", year, int(seeds[0]), year)
            y = _labels_for_dates(labels, probe.dates, probe.symbols, kind="server")
            date_keep = server_embargo_mask(len(probe.dates), boundary_year=(year == target_year - 1))
            valid = np.asarray(probe.day_base_eligibility, dtype=bool) & np.isfinite(y) & date_keep[:, None]
            count = int(valid.sum())
            counts[year] = (count, valid)
            total_rows += count
        if total_rows == 0:
            raise RuntimeError(f"server Y={target_year}: 无训练样本")

        target_probe = load_long_chunk(round_name, "daily", target_year, int(seeds[0]), target_year)
        score_shape = (len(target_probe.dates), len(target_probe.symbols))
        semantics_base = {
            "path_order": list(SERVER_PATH_ORDER),
            "seed_order": "mean raw weak before fitting one tree",
            "history": "expanding prior OOS years from 2017",
            "embargo": "only target-1 chunk drops exact final 12 date rows",
            "label": "raw KNN240 peer-neutral fwd10",
            "tree_params": dict(SERVER_TREE_PARAMS),
            "diagnostic_warning": "per-path uses combined tree params and shared day/base sample domain",
        }
        completion: dict[str, TreeCompletion] = {}
        for candidate in ("combined", *SERVER_PATH_ORDER):
            semantics = (
                semantics_base if candidate == "combined" else {**semantics_base, "per_path_diagnostic": candidate}
            )
            feature_dim = sum(path_dims.values()) if candidate == "combined" else path_dims[candidate]
            expected = _tree_expected_manifest_fields(
                mode="server_single_tree",
                candidate=candidate,
                target_year=target_year,
                seed=None,
                score_shape=score_shape,
                semantics=semantics,
                input_manifests=planned_input_manifests,
                sample_count=total_rows,
                feature_dim=feature_dim,
                label_manifest=labels.manifest,
                round_name=manifest_round,
                head_contract=manifest_heads,
            )
            directory = _tree_year_dir(
                root=result_root, mode="server_single_tree", candidate=candidate, target_year=target_year, seed=None
            )
            completion[candidate] = _tree_completion_gate(directory, expected)
        if all(status.complete for status in completion.values()):
            for candidate, status in completion.items():
                if status.manifest is None:
                    raise RuntimeError("completion gate 返回 complete 但无 manifest")
                manifests[candidate].append(dict(status.manifest))
            _log(f"SKIP server Y={target_year}: combined+3 per-path 全部完整")
            continue

        def fill_rows(
            x_map: np.memmap,
            y_map: np.memmap,
            *,
            _train_years: tuple[int, ...] = tuple(train_years),
            _counts: Mapping[int, tuple[int, np.ndarray]] = counts,
        ) -> int:
            cursor = 0
            for year in _train_years:
                dense = _load_server_oos_year(round_name, year, seeds)
                weak = dense.combined(SERVER_PATH_ORDER, fill_ineligible=False)
                y = _labels_for_dates(labels, dense.dates, dense.symbols, kind="server")
                valid = _counts[year][1]
                for day in range(len(dense.dates)):
                    row_mask = valid[day]
                    n_rows = int(row_mask.sum())
                    if not n_rows:
                        continue
                    x_map[cursor : cursor + n_rows] = weak[day, row_mask]
                    y_map[cursor : cursor + n_rows] = y[day, row_mask]
                    cursor += n_rows
                del dense, weak
                gc.collect()
            return cursor

        work_root = _tree_work_root(round_name, "server")
        with _materialize_rows(
            total_rows=total_rows, feature_dim=sum(path_dims.values()), work_root=work_root, fill=fill_rows
        ) as (x_train, y_train):
            models: dict[str, Any] = {}
            if fitter is None:
                models["combined"] = _fit_server_default(x_train, y_train, SERVER_TREE_PARAMS, n_jobs=n_jobs)
            else:
                models["combined"] = fitter(x_train, y_train, dict(SERVER_TREE_PARAMS))
            offset = 0
            for path in SERVER_PATH_ORDER:
                width = path_dims[path]
                view = x_train[:, offset : offset + width]
                if fitter is None:
                    models[path] = _fit_server_default(view, y_train, SERVER_TREE_PARAMS, n_jobs=n_jobs)
                else:
                    models[path] = fitter(view, y_train, dict(SERVER_TREE_PARAMS))
                offset += width

        target = _load_server_oos_year(round_name, target_year, seeds)
        target_combined = target.combined(SERVER_PATH_ORDER, fill_ineligible=False)
        combined_score = _score_frame(
            models["combined"], target_combined, target.dates, target.symbols, target.day_base_eligibility
        )
        if completion["combined"].complete:
            manifests["combined"].append(dict(completion["combined"].manifest or {}))
        else:
            manifests["combined"].append(
                _write_tree_result(
                    root=result_root,
                    mode="server_single_tree",
                    candidate="combined",
                    target_year=target_year,
                    score=combined_score,
                    model=models["combined"],
                    semantics=semantics_base,
                    input_manifests=planned_input_manifests,
                    sample_count=total_rows,
                    feature_dim=target_combined.shape[-1],
                    label_manifest=labels.manifest,
                    round_name=manifest_round,
                    head_contract=manifest_heads,
                    replace_orphans=completion["combined"].replace_orphans,
                )
            )
        offset = 0
        for path in SERVER_PATH_ORDER:
            width = path_dims[path]
            path_features = target_combined[..., offset : offset + width]
            path_score = _score_frame(
                models[path], path_features, target.dates, target.symbols, target.day_base_eligibility
            )
            if completion[path].complete:
                manifests[path].append(dict(completion[path].manifest or {}))
            else:
                manifests[path].append(
                    _write_tree_result(
                        root=result_root,
                        mode="server_single_tree",
                        candidate=path,
                        target_year=target_year,
                        score=path_score,
                        model=models[path],
                        semantics={**semantics_base, "per_path_diagnostic": path},
                        input_manifests=planned_input_manifests,
                        sample_count=total_rows,
                        feature_dim=width,
                        label_manifest=labels.manifest,
                        round_name=manifest_round,
                        head_contract=manifest_heads,
                        replace_orphans=completion[path].replace_orphans,
                    )
                )
            offset += width
        del target, target_combined, models
        gc.collect()

    # server 每年已是一棵正式树，直接拼正式全期，不再做跨年/截面 zscore。
    for candidate in manifests:
        frames = [
            pd.read_parquet(result_root / "server_single_tree" / candidate / f"year={year}" / "score.parquet")
            for year in targets
        ]
        formal = pd.concat(frames).sort_index()
        if formal.index.has_duplicates or formal.index.min().year < 2018:
            raise RuntimeError(f"server/{candidate}: formal 边界或日期重复")
        _atomic_frame(result_root / "server_single_tree" / candidate / "formal_score.parquet", formal)
    return manifests


# ---------------------------------------------------------------------------
# E. huayuan_long_ensemble：每 seed LONG 树
# ---------------------------------------------------------------------------


def _candidate_view(
    dense: DenseWeakYear,
    candidate: str,
) -> tuple[np.ndarray, np.ndarray, int]:
    eligibility = _candidate_eligibility(dense, candidate)
    if candidate == "combined":
        features = dense.combined(HUAYUAN_PATH_ORDER, fill_ineligible=True)
        return features, eligibility, features.shape[-1]
    if candidate not in HUAYUAN_PATH_ORDER:
        raise ValueError(f"未知 Huayuan candidate={candidate}")
    features = np.where(
        eligibility[..., None],
        dense.blocks[candidate],
        0.0,
    ).astype(np.float32, copy=False)
    path_dims = PATH_DIMS if dense.path_dims is None else dense.path_dims
    return features, eligibility, int(path_dims[candidate])


def _candidate_eligibility(
    dense: DenseWeakYear,
    candidate: str,
) -> np.ndarray:
    """只取样本域，不物化 32/96 维 weak；供 LONG 训练计数第一遍使用。"""
    if candidate == "combined":
        eligibility = np.zeros_like(dense.day_base_eligibility, dtype=bool)
        for path in HUAYUAN_PATH_ORDER:
            eligibility |= dense.path_eligibility[path]
        return eligibility
    if candidate not in HUAYUAN_PATH_ORDER:
        raise ValueError(f"未知 Huayuan candidate={candidate}")
    return np.asarray(dense.path_eligibility[candidate], dtype=bool)


def _huayuan_training_plan(
    *,
    round_name: str,
    target_year: int,
    seed: int,
    candidate: str,
    labels: LabelCache,
) -> tuple[
    dict[int, np.ndarray],
    dict[int, np.ndarray],
    int,
    pd.Timestamp | None,
    list[Mapping[str, Any]],
]:
    years = list(range(target_year - 11, target_year))
    per_year_valid: dict[int, np.ndarray] = {}
    per_year_labels: dict[int, np.ndarray] = {}
    all_dates: list[np.ndarray] = []
    date_has_sample: list[np.ndarray] = []
    input_manifests: list[Mapping[str, Any]] = []
    for year in years:
        dense = _load_huayuan_year(round_name, target_year, seed, year)
        eligibility = _candidate_eligibility(dense, candidate)
        y = _labels_for_dates(labels, dense.dates, dense.symbols, kind="huayuan_dynamic", eligibility=eligibility)
        valid = eligibility & np.isfinite(y)
        per_year_valid[year] = valid
        per_year_labels[year] = y
        all_dates.append(np.asarray(dense.dates))
        date_has_sample.append(valid.any(axis=1))
        input_manifests.extend(dense.input_manifests)
        del dense
    concatenated_dates = np.concatenate(all_dates)
    concatenated_has = np.concatenate(date_has_sample)
    keep, cutoff = huayuan_embargo_mask(concatenated_dates, concatenated_has)
    cursor = 0
    total_rows = 0
    for year, dates in zip(years, all_dates, strict=True):
        local_keep = keep[cursor : cursor + len(dates)]
        per_year_valid[year] &= local_keep[:, None]
        total_rows += int(per_year_valid[year].sum())
        cursor += len(dates)
    return (
        per_year_valid,
        per_year_labels,
        total_rows,
        cutoff,
        input_manifests,
    )


def fit_huayuan(
    *,
    round_name: str = "r3",
    target_years: Sequence[int] = FORMAL_YEARS,
    seeds: Sequence[int] = SEEDS,
    n_jobs: int = 16,
    fit_factory: Callable[[np.ndarray, np.ndarray, Mapping[str, Any]], Any] | None = None,
) -> dict[str, Any]:
    targets = parse_years(target_years)
    if min(targets) < 2018:
        raise ValueError("Huayuan formal target 必须从 2018 开始")
    if tuple(int(seed) for seed in seeds) != SEEDS:
        raise ValueError(f"Huayuan formal 必须完整五 seed {SEEDS}")
    head_contract = _round_head_contract(round_name)
    path_dims = {path: dims.weak for path, dims in head_contract.items()}
    manifest_round = round_name if round_name == "r4" else None
    manifest_heads = head_contract if round_name == "r4" else None
    labels = load_label_cache(round_name)
    result_root = _result_root(round_name)
    fitter = fit_factory
    all_manifests: dict[str, list[dict[str, Any]]] = {candidate: [] for candidate in ("combined", *HUAYUAN_PATH_ORDER)}

    for target_year in targets:
        for seed in seeds:
            for candidate in ("combined", *HUAYUAN_PATH_ORDER):
                (valid_by_year, labels_by_year, total_rows, cutoff, history_input_manifests) = _huayuan_training_plan(
                    round_name=round_name, target_year=target_year, seed=int(seed), candidate=candidate, labels=labels
                )
                feature_dim = sum(path_dims.values()) if candidate == "combined" else path_dims[candidate]
                target = _load_huayuan_year(round_name, target_year, int(seed), target_year)
                planned_input_manifests = [*history_input_manifests, *target.input_manifests]
                target_eligibility = _candidate_eligibility(target, candidate)
                score_shape = (len(target.dates), len(target.symbols))
                semantics = {
                    "path_order": list(HUAYUAN_PATH_ORDER),
                    "seed_order": "one LONG tree per seed; aggregation deferred",
                    "checkpoint_history": f"checkpoint Y={target_year} re-infers [Y-11,Y]",
                    "missing_paths": "outer union; ineligible path block filled with 0",
                    "embargo": "train date <= valid_dates[-12] inclusive; actual final 11 dates dropped",
                    "embargo_cutoff": str(cutoff.date()) if cutoff is not None else None,
                    "label": "KNN240 peer-neutral then daily cs-zscore ddof=1 on candidate feature rows",
                    "tree_params": {**HUAYUAN_TREE_PARAMS, "seed": int(seed), "num_boost_round": 200},
                    "per_path_diagnostic": candidate if candidate != "combined" else None,
                }
                expected = _tree_expected_manifest_fields(
                    mode="huayuan_long_ensemble",
                    candidate=candidate,
                    target_year=target_year,
                    seed=int(seed),
                    score_shape=score_shape,
                    semantics=semantics,
                    input_manifests=planned_input_manifests,
                    sample_count=total_rows,
                    feature_dim=feature_dim,
                    label_manifest=labels.manifest,
                    round_name=manifest_round,
                    head_contract=manifest_heads,
                )
                directory = _tree_year_dir(
                    root=result_root,
                    mode="huayuan_long_ensemble",
                    candidate=candidate,
                    target_year=target_year,
                    seed=int(seed),
                )
                completion = _tree_completion_gate(directory, expected)
                if completion.complete:
                    if completion.manifest is None:
                        raise RuntimeError("completion gate 返回 complete 但无 manifest")
                    all_manifests[candidate].append(dict(completion.manifest))
                    _log(f"SKIP Huayuan Y={target_year}/s={seed}/{candidate}: 完整")
                    del target
                    continue

                def fill_rows(
                    x_map: np.memmap,
                    y_map: np.memmap,
                    *,
                    _target_year: int = target_year,
                    _seed: int = int(seed),
                    _candidate: str = candidate,
                    _valid_by_year: Mapping[int, np.ndarray] = valid_by_year,
                    _labels_by_year: Mapping[int, np.ndarray] = labels_by_year,
                ) -> int:
                    cursor = 0
                    for year in range(_target_year - 11, _target_year):
                        dense = _load_huayuan_year(round_name, _target_year, _seed, year)
                        features, _, _ = _candidate_view(dense, _candidate)
                        valid = _valid_by_year[year]
                        y = _labels_by_year[year]
                        for day in range(len(dense.dates)):
                            row_mask = valid[day]
                            count = int(row_mask.sum())
                            if not count:
                                continue
                            x_map[cursor : cursor + count] = features[day, row_mask]
                            y_map[cursor : cursor + count] = y[day, row_mask]
                            cursor += count
                        del dense, features
                        gc.collect()
                    return cursor

                work_root = _tree_work_root(
                    round_name,
                    "huayuan",
                    f"Y={target_year}",
                    f"seed={seed}",
                    candidate,
                )
                with _materialize_rows(
                    total_rows=total_rows, feature_dim=feature_dim, work_root=work_root, fill=fill_rows
                ) as (x_train, y_train):
                    params = dict(HUAYUAN_TREE_PARAMS, seed=int(seed))
                    if fitter is None:
                        model = _fit_huayuan_default(x_train, y_train, params, n_jobs=n_jobs)
                    else:
                        model = fitter(x_train, y_train, params)

                target_features, checked_target_eligibility, _ = _candidate_view(target, candidate)
                if not np.array_equal(checked_target_eligibility, target_eligibility):
                    raise RuntimeError("Huayuan target eligibility 两次读取漂移")
                score = _score_frame(model, target_features, target.dates, target.symbols, target_eligibility)
                manifest = _write_tree_result(
                    root=result_root,
                    mode="huayuan_long_ensemble",
                    candidate=candidate,
                    target_year=target_year,
                    score=score,
                    model=model,
                    semantics=semantics,
                    input_manifests=planned_input_manifests,
                    sample_count=total_rows,
                    feature_dim=feature_dim,
                    label_manifest=labels.manifest,
                    seed=int(seed),
                    round_name=manifest_round,
                    head_contract=manifest_heads,
                    replace_orphans=completion.replace_orphans,
                )
                all_manifests[candidate].append(manifest)
                del target, target_features, model
                gc.collect()
    return all_manifests


# ---------------------------------------------------------------------------
# F. huayuan_short_ensemble：逐目标月、每 seed 重训
# ---------------------------------------------------------------------------


def huayuan_short_window_mask(
    dates: np.ndarray,
    target_month: str | pd.Period,
    row_has_training_sample: np.ndarray,
) -> tuple[np.ndarray, pd.Timestamp, pd.Timestamp, pd.Timestamp]:
    """前 12 个自然月内执行字面 ``date <= valid_dates[-12]``。"""
    date_index = pd.DatetimeIndex(pd.to_datetime(dates))
    if date_index.has_duplicates or not date_index.is_monotonic_increasing:
        raise ValueError("SHORT 训练日期必须唯一递增")
    valid_rows = np.asarray(row_has_training_sample, dtype=bool)
    if valid_rows.shape != (len(date_index),):
        raise ValueError("SHORT row_has_training_sample shape 与 dates 不一致")
    period = pd.Period(target_month, freq="M")
    window_end = pd.Timestamp(period.start_time)
    window_start = pd.Timestamp((period - 12).start_time)
    in_window = np.asarray((date_index >= window_start) & (date_index < window_end), dtype=bool)
    valid_dates = date_index[in_window & valid_rows]
    if len(valid_dates) < 12:
        raise RuntimeError(f"SHORT {period}: 前12月仅 {len(valid_dates)} 个有效截面，无法执行字面 valid_dates[-12]")
    cutoff = pd.Timestamp(valid_dates[-12])
    keep = in_window & np.asarray(date_index <= cutoff, dtype=bool)
    return keep, cutoff, window_start, window_end


def _huayuan_short_training_plan(
    *,
    dense_by_year: Mapping[int, DenseWeakYear],
    candidate: str,
    labels: LabelCache,
    target_month: str | pd.Period,
    eligibility_by_year: Mapping[int, np.ndarray] | None = None,
    candidate_labels_by_year: Mapping[int, np.ndarray] | None = None,
) -> tuple[
    dict[int, np.ndarray],
    dict[int, np.ndarray],
    int,
    pd.Timestamp,
    pd.Timestamp,
    pd.Timestamp,
    list[Mapping[str, Any]],
]:
    """在已复用的 LONG 年块上构造一个 target month 的严格 SHORT 样本域。"""
    period = pd.Period(target_month, freq="M")
    expected_years = (period.year - 1, period.year)
    if tuple(sorted(dense_by_year)) != expected_years:
        raise ValueError(f"SHORT {period}: dense years={sorted(dense_by_year)} != {expected_years}")
    valid_by_year: dict[int, np.ndarray] = {}
    labels_by_year: dict[int, np.ndarray] = {}
    all_dates: list[np.ndarray] = []
    row_has: list[np.ndarray] = []
    input_manifests: list[Mapping[str, Any]] = []
    for year in expected_years:
        dense = dense_by_year[year]
        eligibility = (
            _candidate_eligibility(dense, candidate)
            if eligibility_by_year is None
            else np.asarray(eligibility_by_year[year], dtype=bool)
        )
        y = (
            _labels_for_dates(labels, dense.dates, dense.symbols, kind="huayuan_dynamic", eligibility=eligibility)
            if candidate_labels_by_year is None
            else np.asarray(candidate_labels_by_year[year], dtype=np.float32)
        )
        if eligibility.shape != y.shape:
            raise ValueError(f"SHORT {period}/{candidate}: label/mask shape 漂移")
        valid = eligibility & np.isfinite(y)
        valid_by_year[year] = valid
        labels_by_year[year] = y
        all_dates.append(np.asarray(dense.dates))
        row_has.append(valid.any(axis=1))
        input_manifests.extend(dense.input_manifests)
    concatenated_dates = np.concatenate(all_dates)
    keep, cutoff, window_start, window_end = huayuan_short_window_mask(
        concatenated_dates, period, np.concatenate(row_has)
    )
    cursor = 0
    total_rows = 0
    for year, dates in zip(expected_years, all_dates, strict=True):
        local_keep = keep[cursor : cursor + len(dates)]
        valid_by_year[year] &= local_keep[:, None]
        total_rows += int(valid_by_year[year].sum())
        cursor += len(dates)
    if total_rows <= 0:
        raise RuntimeError(f"SHORT {period}/{candidate}: embargo 后无训练样本")
    return (
        valid_by_year,
        labels_by_year,
        total_rows,
        cutoff,
        window_start,
        window_end,
        input_manifests,
    )


def fit_huayuan_short(
    *,
    round_name: str = "r4",
    target_years: Sequence[int] = FORMAL_YEARS,
    seeds: Sequence[int] = SEEDS,
    n_jobs: int = 16,
    fit_factory: Callable[[np.ndarray, np.ndarray, Mapping[str, Any]], Any] | None = None,
) -> dict[str, Any]:
    """R4 真正 SHORT：每 (seed, target_month, candidate) 独立训练一棵树。"""
    if round_name != "r4":
        raise ValueError("真正 Huayuan SHORT 仅属于 R4")
    targets = parse_years(target_years)
    if min(targets) < 2018:
        raise ValueError("Huayuan SHORT formal 必须从 2018 开始")
    if tuple(int(seed) for seed in seeds) != SEEDS:
        raise ValueError(f"Huayuan SHORT 必须完整五 seed {SEEDS}")
    head_contract = _round_head_contract(round_name)
    path_dims = {path: dims.weak for path, dims in head_contract.items()}
    labels = load_label_cache(round_name)
    result_root = _result_root(round_name)
    all_manifests: dict[str, list[dict[str, Any]]] = {candidate: [] for candidate in ("combined", *HUAYUAN_PATH_ORDER)}

    for target_year in targets:
        for seed in seeds:
            # 同一 checkpoint Y 的 LONG [Y-11,Y] 块已经存在；SHORT 只读其中
            # Y-1/Y 两块，避免任何重复 ASTGNN 推理。
            dense_by_year = {
                year: _load_huayuan_year(round_name, target_year, int(seed), year)
                for year in (target_year - 1, target_year)
            }
            target_dense = dense_by_year[target_year]
            target_periods = pd.DatetimeIndex(pd.to_datetime(target_dense.dates)).to_period("M")
            months = sorted({period for period in target_periods if period.year == target_year})
            if not months:
                raise RuntimeError(f"SHORT Y={target_year}/s={seed}: 无目标月份")
            schedule_path = (
                result_root
                / "huayuan_short_ensemble"
                / "_schedules"
                / f"seed={seed}"
                / f"year={target_year}"
                / "manifest.json"
            )
            _atomic_json(
                schedule_path,
                {
                    "schema_version": SCHEMA_VERSION,
                    "round": round_name,
                    "mode": "huayuan_short_ensemble",
                    "seed": int(seed),
                    "target_year": int(target_year),
                    "target_months": [str(period) for period in months],
                    "long_input_manifest_sha256": _manifest_input_ids(
                        manifest for dense in dense_by_year.values() for manifest in dense.input_manifests
                    ),
                    "head_dims": {path: dims.as_dict() for path, dims in head_contract.items()},
                    "postprocess_code_sha256": _postprocess_code_sha256(),
                },
            )

            for candidate in ("combined", *HUAYUAN_PATH_ORDER):
                features_by_year: dict[int, np.ndarray] = {}
                eligibility_by_year: dict[int, np.ndarray] = {}
                candidate_labels_by_year: dict[int, np.ndarray] = {}
                for year, dense in dense_by_year.items():
                    features, eligibility, width = _candidate_view(dense, candidate)
                    expected_width = sum(path_dims.values()) if candidate == "combined" else path_dims[candidate]
                    if width != expected_width:
                        raise RuntimeError(f"SHORT {candidate}: feature width {width} != {expected_width}")
                    features_by_year[year] = features
                    eligibility_by_year[year] = eligibility
                    candidate_labels_by_year[year] = _labels_for_dates(
                        labels, dense.dates, dense.symbols, kind="huayuan_dynamic", eligibility=eligibility
                    )
                feature_dim = features_by_year[target_year].shape[-1]

                for period in months:
                    (valid_by_year, labels_by_year, total_rows, cutoff, window_start, window_end, input_manifests) = (
                        _huayuan_short_training_plan(
                            dense_by_year=dense_by_year,
                            candidate=candidate,
                            labels=labels,
                            target_month=period,
                            eligibility_by_year=eligibility_by_year,
                            candidate_labels_by_year=candidate_labels_by_year,
                        )
                    )
                    month_rows = np.asarray(target_periods == period)
                    score_shape = (int(month_rows.sum()), len(target_dense.symbols))
                    semantics = {
                        "path_order": list(HUAYUAN_PATH_ORDER),
                        "seed_order": ("one SHORT tree per seed and target month; five-seed aggregation deferred"),
                        "checkpoint_history": (
                            f"checkpoint Y={target_year} LONG chunks reused; no additional neural inference"
                        ),
                        "training_window": ("previous 12 calendar months; target month excluded"),
                        "window_start": str(window_start.date()),
                        "window_end_exclusive": str(window_end.date()),
                        "missing_paths": ("outer union; ineligible path block filled with 0"),
                        "embargo": ("train date <= valid_dates[-12] inclusive; actual final 11 valid dates dropped"),
                        "embargo_cutoff": str(cutoff.date()),
                        "label": ("KNN240 peer-neutral then candidate-internal daily cs-zscore ddof=1"),
                        "tree_params": {
                            **HUAYUAN_TREE_PARAMS,
                            "seed": int(seed),
                            "num_boost_round": 200,
                        },
                        "per_path_diagnostic": (candidate if candidate != "combined" else None),
                    }
                    expected = _tree_expected_manifest_fields(
                        mode="huayuan_short_ensemble",
                        candidate=candidate,
                        target_year=target_year,
                        target_month=str(period),
                        seed=int(seed),
                        score_shape=score_shape,
                        semantics=semantics,
                        input_manifests=input_manifests,
                        sample_count=total_rows,
                        feature_dim=feature_dim,
                        label_manifest=labels.manifest,
                        round_name=round_name,
                        head_contract=head_contract,
                    )
                    directory = _tree_month_dir(
                        root=result_root,
                        mode="huayuan_short_ensemble",
                        candidate=candidate,
                        target_month=str(period),
                        seed=int(seed),
                    )
                    completion = _tree_completion_gate(directory, expected)
                    if completion.complete:
                        if completion.manifest is None:
                            raise RuntimeError("completion gate 返回 complete 但无 manifest")
                        all_manifests[candidate].append(dict(completion.manifest))
                        continue

                    def fill_rows(
                        x_map: np.memmap,
                        y_map: np.memmap,
                        *,
                        _valid: Mapping[int, np.ndarray] = valid_by_year,
                        _labels: Mapping[int, np.ndarray] = labels_by_year,
                        _features: Mapping[int, np.ndarray] = features_by_year,
                        _years: tuple[int, int] = (target_year - 1, target_year),
                    ) -> int:
                        cursor = 0
                        for year in _years:
                            features = _features[year]
                            valid = _valid[year]
                            y = _labels[year]
                            for day in range(features.shape[0]):
                                row_mask = valid[day]
                                count = int(row_mask.sum())
                                if not count:
                                    continue
                                x_map[cursor : cursor + count] = features[day, row_mask]
                                y_map[cursor : cursor + count] = y[day, row_mask]
                                cursor += count
                        return cursor

                    work_root = _tree_work_root(
                        round_name,
                        "huayuan_short",
                        f"Y={target_year}",
                        f"seed={seed}",
                        candidate,
                        str(period),
                    )
                    with _materialize_rows(
                        total_rows=total_rows, feature_dim=feature_dim, work_root=work_root, fill=fill_rows
                    ) as (x_train, y_train):
                        params = dict(HUAYUAN_TREE_PARAMS, seed=int(seed))
                        if fit_factory is None:
                            model = _fit_huayuan_default(x_train, y_train, params, n_jobs=n_jobs)
                        else:
                            model = fit_factory(x_train, y_train, params)

                    month_features = features_by_year[target_year][month_rows]
                    month_eligibility = eligibility_by_year[target_year][month_rows]
                    score = _score_frame(
                        model,
                        month_features,
                        np.asarray(target_dense.dates)[month_rows],
                        target_dense.symbols,
                        month_eligibility,
                    )
                    manifest = _write_tree_result(
                        root=result_root,
                        mode="huayuan_short_ensemble",
                        candidate=candidate,
                        target_year=target_year,
                        target_month=str(period),
                        seed=int(seed),
                        score=score,
                        model=model,
                        semantics=semantics,
                        input_manifests=input_manifests,
                        sample_count=total_rows,
                        feature_dim=feature_dim,
                        label_manifest=labels.manifest,
                        round_name=round_name,
                        head_contract=head_contract,
                        replace_orphans=completion.replace_orphans,
                    )
                    all_manifests[candidate].append(manifest)
                    del model, month_features
                    gc.collect()
                del (features_by_year, eligibility_by_year, candidate_labels_by_year)
                gc.collect()
            del dense_by_year
            gc.collect()
    return all_manifests


def aggregate_huayuan_short(
    *,
    round_name: str = "r4",
    target_years: Sequence[int] = FORMAL_YEARS,
    seeds: Sequence[int] = SEEDS,
) -> dict[str, Any]:
    """SHORT 每月严格五 seed 算术平均，并独立发布 formal_score。"""
    if round_name != "r4":
        raise ValueError("Huayuan SHORT aggregate 仅属于 R4")
    years = parse_years(target_years)
    if min(years) < 2018:
        raise ValueError("Huayuan SHORT formal 严禁包含 2018 年以前日期")
    if tuple(int(seed) for seed in seeds) != SEEDS:
        raise ValueError(f"Huayuan SHORT aggregate 必须完整五 seed {SEEDS}")
    head_contract = _round_head_contract(round_name)
    head_payload = {path: dims.as_dict() for path, dims in head_contract.items()}
    label_manifest_sha256 = _json_sha256(dict(load_label_cache(round_name).manifest))
    root = _result_root(round_name) / "huayuan_short_ensemble"
    input_identity_cache: dict[tuple[int, int], list[str]] = {}
    summary: dict[str, Any] = {}
    for candidate in ("combined", *HUAYUAN_PATH_ORDER):
        seed_months: dict[int, set[str]] = {}
        for seed in seeds:
            scheduled: set[str] = set()
            for year in years:
                schedule_path = (
                    _result_root(round_name)
                    / "huayuan_short_ensemble"
                    / "_schedules"
                    / f"seed={seed}"
                    / f"year={year}"
                    / "manifest.json"
                )
                if not schedule_path.is_file():
                    raise FileNotFoundError(f"SHORT schedule 缺失: {schedule_path}")
                schedule = json.loads(schedule_path.read_text(encoding="utf-8"))
                coordinate = (int(year), int(seed))
                if coordinate not in input_identity_cache:
                    input_identity_cache[coordinate] = _huayuan_input_manifest_ids(
                        round_name=round_name,
                        target_year=int(year),
                        seed=int(seed),
                        calendar_years=(int(year) - 1, int(year)),
                    )
                expected_input_ids = input_identity_cache[coordinate]
                if (
                    schedule.get("round") != round_name
                    or schedule.get("mode") != "huayuan_short_ensemble"
                    or schedule.get("seed") != int(seed)
                    or schedule.get("target_year") != int(year)
                    or schedule.get("head_dims") != head_payload
                    or schedule.get("long_input_manifest_sha256") != expected_input_ids
                    or schedule.get("postprocess_code_sha256") != _postprocess_code_sha256()
                ):
                    raise RuntimeError(f"SHORT schedule 身份漂移: {schedule_path}")
                scheduled.update(str(value) for value in schedule.get("target_months", []))
            produced = {
                path.parent.name.removeprefix("month=")
                for year in years
                for path in (root / candidate / "per_seed" / f"seed={seed}" / f"year={year}").glob(
                    "month=*/score.parquet"
                )
            }
            if not scheduled:
                raise FileNotFoundError(f"SHORT schedule 为空: seed={seed}")
            if produced != scheduled:
                raise RuntimeError(
                    f"SHORT {candidate}/seed={seed}: produced months {sorted(produced)} != schedule {sorted(scheduled)}"
                )
            seed_months[int(seed)] = scheduled
        reference_months = seed_months[int(seeds[0])]
        for seed, months in seed_months.items():
            if months != reference_months:
                raise RuntimeError(f"SHORT {candidate}: seed={seed} 月份集合漂移")
        expected_months = sorted(month for month in reference_months if pd.Period(month, freq="M").year in years)
        if set(expected_months) != reference_months:
            raise RuntimeError(f"SHORT {candidate}: 含目标年份外月份")

        month_frames: list[pd.DataFrame] = []
        inputs: dict[str, str] = {}
        for month in expected_months:
            period = pd.Period(month, freq="M")
            seed_frames: list[pd.DataFrame] = []
            month_inputs: dict[str, str] = {}
            tree_manifest_ids: dict[str, str] = {}
            for seed in seeds:
                directory = _tree_month_dir(
                    root=_result_root(round_name),
                    mode="huayuan_short_ensemble",
                    candidate=candidate,
                    target_month=month,
                    seed=int(seed),
                )
                score_path = directory / "score.parquet"
                manifest_path = directory / "manifest.json"
                if not score_path.is_file() or not manifest_path.is_file():
                    raise FileNotFoundError(f"SHORT 五树输入不完整: {candidate}/{month}/s={seed}")
                expected_feature_dim = _expected_huayuan_feature_dim(candidate, head_contract)
                expected_input_ids = input_identity_cache[(period.year, int(seed))]
                score, manifest = _validate_huayuan_aggregate_input(
                    directory=directory,
                    round_name=round_name,
                    mode="huayuan_short_ensemble",
                    candidate=candidate,
                    target_year=period.year,
                    target_month=month,
                    seed=int(seed),
                    expected_feature_dim=expected_feature_dim,
                    expected_head_contract=head_contract,
                    expected_label_manifest_sha256=label_manifest_sha256,
                    expected_input_manifest_sha256=expected_input_ids,
                )
                seed_frames.append(score)
                tree_manifest_ids[str(seed)] = _json_sha256(dict(manifest))
                for path in (score_path, manifest_path):
                    month_inputs[str(path)] = _sha256_file(path)
                    inputs[str(path)] = month_inputs[str(path)]
            month_score = _strict_mean_frames(seed_frames, f"huayuan-short/{candidate}/{month}/five-seed")
            output_dir = root / candidate / f"year={period.year}" / f"month={month}"
            score_path = output_dir / "score.parquet"
            _atomic_frame(score_path, month_score)
            _atomic_json(
                output_dir / "manifest.json",
                {
                    "schema_version": SCHEMA_VERSION,
                    "round": round_name,
                    "mode": "huayuan_short_ensemble",
                    "candidate": candidate,
                    "target_month": month,
                    "seeds": [int(seed) for seed in seeds],
                    "aggregation": "arithmetic mean of five seed trees; no zscore",
                    "head_dims": {path: dims.as_dict() for path, dims in head_contract.items()},
                    "feature_dim": _expected_huayuan_feature_dim(candidate, head_contract),
                    "label_manifest_sha256": label_manifest_sha256,
                    "tree_manifest_sha256": tree_manifest_ids,
                    "inputs_sha256": month_inputs,
                    "score_sha256": _sha256_file(score_path),
                    "shape": list(month_score.shape),
                    "postprocess_code_sha256": _postprocess_code_sha256(),
                },
            )
            month_frames.append(month_score)

        formal = pd.concat(month_frames).sort_index()
        if formal.index.has_duplicates or formal.index.min().year < 2018:
            raise RuntimeError(f"huayuan-short/{candidate}: formal 边界或重复")
        formal_path = root / candidate / "formal_score.parquet"
        _atomic_frame(formal_path, formal)
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "round": round_name,
            "mode": "huayuan_short_ensemble",
            "candidate": candidate,
            "years": years,
            "months": expected_months,
            "seeds": [int(seed) for seed in seeds],
            "aggregation": (
                "independent monthly SHORT trees; arithmetic mean of five "
                "seed predictions; no LONG/SHORT mixing; no zscore"
            ),
            "path_order": list(HUAYUAN_PATH_ORDER),
            "head_dims": {path: dims.as_dict() for path, dims in head_contract.items()},
            "feature_dim": _expected_huayuan_feature_dim(candidate, head_contract),
            "label_manifest_sha256": label_manifest_sha256,
            "formal_boundary": "2018 onward",
            "inputs_sha256": inputs,
            "formal_score_sha256": _sha256_file(formal_path),
            "shape": list(formal.shape),
            "postprocess_code_sha256": _postprocess_code_sha256(),
        }
        _atomic_json(root / candidate / "manifest.json", manifest)
        summary[candidate] = manifest
    return summary


# ---------------------------------------------------------------------------
# G. Huayuan LONG 五树预测算术平均（不再 zscore）
# ---------------------------------------------------------------------------


def aggregate_huayuan(
    *,
    round_name: str = "r3",
    target_years: Sequence[int] = FORMAL_YEARS,
    seeds: Sequence[int] = SEEDS,
) -> dict[str, Any]:
    years = parse_years(target_years)
    if min(years) < 2018:
        raise ValueError("Huayuan formal 严禁包含 2018 年以前日期")
    if tuple(int(seed) for seed in seeds) != SEEDS:
        raise ValueError(f"Huayuan aggregate 必须完整五 seed {SEEDS}")
    head_contract = _round_head_contract(round_name)
    label_manifest_sha256 = _json_sha256(dict(load_label_cache(round_name).manifest))
    root = _result_root(round_name) / "huayuan_long_ensemble"
    input_identity_cache: dict[tuple[int, int], list[str]] = {}
    r3_postprocess_identity: str | None = None
    summary: dict[str, Any] = {}
    for candidate in ("combined", *HUAYUAN_PATH_ORDER):
        year_frames: list[pd.DataFrame] = []
        inputs: dict[str, str] = {}
        for year in years:
            seed_frames: list[pd.DataFrame] = []
            tree_manifest_ids: dict[str, str] = {}
            for seed in seeds:
                score_path = root / candidate / "per_seed" / f"seed={seed}" / f"year={year}" / "score.parquet"
                manifest_path = score_path.parent / "manifest.json"
                if not score_path.exists() or not manifest_path.exists():
                    raise FileNotFoundError(f"Huayuan 五树输入不完整: {candidate}/Y={year}/s={seed}")
                coordinate = (int(year), int(seed))
                if coordinate not in input_identity_cache:
                    input_identity_cache[coordinate] = _huayuan_input_manifest_ids(
                        round_name=round_name,
                        target_year=int(year),
                        seed=int(seed),
                        calendar_years=range(int(year) - 11, int(year) + 1),
                    )
                score, tree_manifest = _validate_huayuan_aggregate_input(
                    directory=score_path.parent,
                    round_name=round_name,
                    mode="huayuan_long_ensemble",
                    candidate=candidate,
                    target_year=int(year),
                    seed=int(seed),
                    expected_feature_dim=_expected_huayuan_feature_dim(candidate, head_contract),
                    expected_head_contract=head_contract,
                    expected_label_manifest_sha256=label_manifest_sha256,
                    expected_input_manifest_sha256=input_identity_cache[coordinate],
                )
                if round_name == "r3":
                    tree_code = str(tree_manifest.get("postprocess_code_sha256"))
                    if r3_postprocess_identity is None:
                        r3_postprocess_identity = tree_code
                    elif tree_code != r3_postprocess_identity:
                        raise RuntimeError("R3 Huayuan tree postprocess identity 跨输入漂移")
                seed_frames.append(score)
                tree_manifest_ids[str(seed)] = _json_sha256(dict(tree_manifest))
                inputs[str(score_path)] = _sha256_file(score_path)
                inputs[str(manifest_path)] = _sha256_file(manifest_path)
            year_score = _strict_mean_frames(seed_frames, f"huayuan/{candidate}/{year}/five-tree mean")
            year_path = root / candidate / f"year={year}" / "score.parquet"
            _atomic_frame(year_path, year_score)
            _atomic_json(
                year_path.parent / "manifest.json",
                {
                    "schema_version": SCHEMA_VERSION,
                    "round": round_name,
                    "mode": "huayuan_long_ensemble",
                    "candidate": candidate,
                    "target_year": int(year),
                    "seeds": [int(seed) for seed in seeds],
                    "aggregation": "arithmetic mean of five per-seed trees; no zscore",
                    "feature_dim": _expected_huayuan_feature_dim(candidate, head_contract),
                    "head_dims": {path: dims.as_dict() for path, dims in head_contract.items()},
                    "label_manifest_sha256": label_manifest_sha256,
                    "tree_manifest_sha256": tree_manifest_ids,
                    "score_sha256": _sha256_file(year_path),
                    "shape": list(year_score.shape),
                    "postprocess_code_sha256": _postprocess_code_sha256(),
                },
            )
            year_frames.append(year_score)
        formal = pd.concat(year_frames).sort_index()
        if formal.index.has_duplicates or formal.index.min().year < 2018:
            raise RuntimeError(f"huayuan/{candidate}: formal 边界或日期重复")
        formal_path = root / candidate / "formal_score.parquet"
        _atomic_frame(formal_path, formal)
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "mode": "huayuan_long_ensemble",
            "round": round_name,
            "candidate": candidate,
            "years": years,
            "seeds": [int(seed) for seed in seeds],
            "aggregation": "arithmetic mean of five per-seed tree predictions; no zscore",
            "path_order": list(HUAYUAN_PATH_ORDER),
            "feature_dim": _expected_huayuan_feature_dim(candidate, head_contract),
            "head_dims": {path: dims.as_dict() for path, dims in head_contract.items()},
            "label_manifest_sha256": label_manifest_sha256,
            "formal_boundary": "2018 onward",
            "inputs_sha256": inputs,
            "formal_score_sha256": _sha256_file(formal_path),
            "shape": list(formal.shape),
            "postprocess_code_sha256": _postprocess_code_sha256(),
        }
        _atomic_json(root / candidate / "manifest.json", manifest)
        summary[candidate] = manifest
    return summary


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _device_name(value: str | None) -> str:
    if value:
        return value
    return "cuda" if torch.cuda.is_available() else "cpu"


def _cmd_consolidate(args: argparse.Namespace) -> int:
    consolidate_stage1(
        round_name=args.round_name,
        years=parse_years(args.years),
        formal_years=parse_years(args.formal_years),
        paths=tuple(args.paths.split(",")),
        seeds=parse_ints(args.seeds, SEEDS),
    )
    return 0


def _cmd_labels(args: argparse.Namespace) -> int:
    device = _device_name(args.device)
    if args.reuse_from_round is not None:
        reuse_label_cache(round_name=args.round_name, source_round=args.reuse_from_round, migration_device=device)
        return 0
    backend = args.backend
    if backend == "auto":
        backend = "torch" if torch.device(device).type == "cuda" else "numpy"
    if backend == "numpy" and not args.allow_cpu_large:
        # CLI 的正式全量 CPU 路径容易误开数小时；纯函数仍允许小样本测试。
        snapshot = _pack_snapshot("daily", args.round_name)
        if snapshot.close_adj.shape[1] > args.cpu_symbol_limit:
            raise RuntimeError(
                f"CPU KNN 仅限小样本 <= {args.cpu_symbol_limit} 股；"
                "正式全量请用 --backend torch --device cuda:0，"
                "或显式 --allow-cpu-large"
            )
    build_label_cache(
        round_name=args.round_name,
        backend=backend,
        device=device,
        corr_window=args.corr_window,
        top_k=args.top_k,
        close_source=args.close_source,
    )
    return 0


def _cmd_long(args: argparse.Namespace) -> int:
    long_infer(
        path=args.path,
        model_years=parse_years(args.model_years),
        seeds=parse_ints(args.seeds, SEEDS),
        round_name=args.round_name,
        device=_device_name(args.device),
    )
    return 0


def _cmd_verify_long(args: argparse.Namespace) -> int:
    report = verify_long_completion(
        round_name=args.round_name,
        paths=tuple(value for value in args.paths.split(",") if value),
        model_years=parse_years(args.model_years),
        seeds=parse_ints(args.seeds, SEEDS),
    )
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


def _cmd_prepare_stage2_inputs(args: argparse.Namespace) -> int:
    key = os.environ.get(_STAGE2_ATTESTATION_KEY_ENV)
    if not key:
        raise RuntimeError(f"prepare-stage2-inputs 需要 {_STAGE2_ATTESTATION_KEY_ENV}")
    attestation = prepare_stage2_input_attestation(
        round_name=args.round_name,
        launch_id=args.launch_id,
        master_pid=args.master_pid,
        work_root=Path(args.work_root),
        output=Path(args.output),
        key=key,
        target_years=parse_years(args.target_years),
        year_workers=args.year_workers,
    )
    print(
        json.dumps(
            {
                "kind": attestation["kind"],
                "launch_id": attestation["launch_id"],
                "required_shm_bytes": attestation["scratch"]["required_bytes_with_25pct_margin_and_1g_reserve"],
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


def _cmd_fit_server(args: argparse.Namespace) -> int:
    fit_server(
        round_name=args.round_name,
        target_years=parse_years(args.target_years),
        seeds=SEEDS,
        n_jobs=args.n_jobs,
    )
    return 0


def _cmd_fit_huayuan(args: argparse.Namespace) -> int:
    fit_huayuan(
        round_name=args.round_name,
        target_years=parse_years(args.target_years),
        seeds=SEEDS,
        n_jobs=args.n_jobs,
    )
    return 0


def _cmd_aggregate_huayuan(args: argparse.Namespace) -> int:
    aggregate_huayuan(
        round_name=args.round_name,
        target_years=parse_years(args.target_years),
        seeds=SEEDS,
    )
    return 0


def _cmd_fit_huayuan_short(args: argparse.Namespace) -> int:
    fit_huayuan_short(
        round_name=args.round_name,
        target_years=parse_years(args.target_years),
        seeds=SEEDS,
        n_jobs=args.n_jobs,
    )
    return 0


def _cmd_aggregate_huayuan_short(args: argparse.Namespace) -> int:
    aggregate_huayuan_short(
        round_name=args.round_name,
        target_years=parse_years(args.target_years),
        seeds=SEEDS,
    )
    return 0


def _add_round(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--round", default="r3", dest="round_name")


def main() -> int:
    parser = argparse.ArgumentParser(description="ABCM R3-compatible / R4-dynamic postprocess sidecar")
    sub = parser.add_subparsers(dest="command", required=True)

    command = sub.add_parser("consolidate-stage1")
    _add_round(command)
    command.add_argument("--years", default="2017-2026")
    command.add_argument("--formal-years", default="2018-2026")
    command.add_argument("--paths", default=",".join(PATHS))
    command.add_argument("--seeds", default=None)
    command.set_defaults(function=_cmd_consolidate)

    command = sub.add_parser("build-label-cache")
    _add_round(command)
    command.add_argument("--backend", choices=("auto", "numpy", "torch"), default="auto")
    command.add_argument("--device", default=None)
    command.add_argument("--corr-window", type=int, default=240)
    command.add_argument("--top-k", type=int, default=30)
    command.add_argument("--close-source", choices=("matrix", "pack"), default="matrix")
    command.add_argument("--allow-cpu-large", action="store_true")
    command.add_argument("--cpu-symbol-limit", type=int, default=500)
    command.add_argument(
        "--reuse-from-round",
        choices=("r3",),
        default=None,
        help="R4 只读复用通过 exact pack identity gate 的 R3 label cache",
    )
    command.set_defaults(function=_cmd_labels)

    command = sub.add_parser("long-infer")
    _add_round(command)
    command.add_argument("--path", choices=PATHS, required=True)
    command.add_argument("--model-years", default="2017-2026")
    command.add_argument("--seeds", default=None)
    command.add_argument("--device", default=None)
    command.set_defaults(function=_cmd_long)

    command = sub.add_parser("verify-long-completion")
    _add_round(command)
    command.add_argument("--paths", default=",".join(PATHS))
    command.add_argument("--model-years", default="2017-2026")
    command.add_argument("--seeds", default=None)
    command.set_defaults(function=_cmd_verify_long)

    command = sub.add_parser("prepare-stage2-inputs")
    _add_round(command)
    command.add_argument("--launch-id", required=True)
    command.add_argument("--master-pid", type=int, required=True)
    command.add_argument("--work-root", required=True)
    command.add_argument("--output", required=True)
    command.add_argument("--target-years", default="2018-2026")
    command.add_argument("--year-workers", type=int, default=9)
    command.set_defaults(function=_cmd_prepare_stage2_inputs)

    command = sub.add_parser("fit-server")
    _add_round(command)
    command.add_argument("--target-years", default="2018-2026")
    command.add_argument("--n-jobs", type=int, default=16)
    command.set_defaults(function=_cmd_fit_server)

    command = sub.add_parser("fit-huayuan")
    _add_round(command)
    command.add_argument("--target-years", default="2018-2026")
    command.add_argument("--n-jobs", type=int, default=16)
    command.set_defaults(function=_cmd_fit_huayuan)

    command = sub.add_parser("aggregate-huayuan")
    _add_round(command)
    command.add_argument("--target-years", default="2018-2026")
    command.set_defaults(function=_cmd_aggregate_huayuan)

    command = sub.add_parser("fit-huayuan-short")
    _add_round(command)
    command.add_argument("--target-years", default="2018-2026")
    command.add_argument("--n-jobs", type=int, default=16)
    command.set_defaults(function=_cmd_fit_huayuan_short)

    command = sub.add_parser("aggregate-huayuan-short")
    _add_round(command)
    command.add_argument("--target-years", default="2018-2026")
    command.set_defaults(function=_cmd_aggregate_huayuan_short)

    args = parser.parse_args()
    return int(args.function(args))


if __name__ == "__main__":
    raise SystemExit(main())
