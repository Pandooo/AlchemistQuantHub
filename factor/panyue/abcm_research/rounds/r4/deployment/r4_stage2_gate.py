#!/usr/bin/env python3
"""R4 Stage-2 最终只读门禁。

门禁不导入训练器，也不修改任何研究产物。它从 commit marker（manifest）
反向验证所有直接文件 SHA、上游 manifest 身份、精确坐标集合、五 seed
算术平均及正式发布边界。仅当显式传入 ``--output`` 时原子写一份门禁报告。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

PATHS = ("weekly", "daily", "intraday")
HUAYUAN_PATH_ORDER = ("daily", "weekly", "intraday")
CANDIDATES = ("combined", *HUAYUAN_PATH_ORDER)
MODES = ("huayuan_short_ensemble", "huayuan_long_ensemble")
LABEL_ARRAYS = (
    "dates",
    "symbols",
    "server_y_neu",
    "huayuan_y_neu",
    "feature_union",
)
LONG_FILES = {
    "weak": "weak.npy",
    "dates": "dates.npy",
    "symbols": "symbols.npy",
    "path_eligibility": "path_eligibility.npy",
    "day_base_eligibility": "day_base_eligibility.npy",
}
VARIANTS = {
    "weekly": "weekly_r4_alpha8_risk8",
    "daily": "daily_r4_alpha8_risk8",
    "intraday": "intraday30m_r4_alpha8_risk8",
}
# 语义等价白名单 (用户 2026-07-23 批准): 该版 postprocess 与当前版在 LONG
# chunk 计算语义上完全等价 — 两版差异仅为 _load_huayuan_year 的 2026 加载
# 截断 (消费端口径), 不涉及 chunk 内容/选日/校验。仅 LONG chunk 身份校验
# 接受, 其他产物 (consolidation/label/huayuan) 仍严格绑定当前 sha。
LEGACY_LONG_POSTPROCESS_SHA256_EQUIVALENT = frozenset({
    "816c2858125e109c20a9054c4054d7e9a789ddafaab822f73bd4db2d601e18ef",
})
# 契约 v3 (用户 2026-07-23 批准): r4 声明推理/回测水平截止。原始数据现实 —
# 2026 intraday 分钟轴止于 06-11 (104d), weekly/daily 至 06-29 (115d); 按
# 声明水平截断后三路轴逐位相等 (96d, 已实测五 seed 之一的完整数组)。raw
# chunk / serving 保留全轴事实; target domain / calendar domain 在截断后的
# 公共轴上验证三路一致性 (dates/symbols/day_base 逐位等, path_eligibility
# 允许各路语义差异); serving 对拍按各路原始轴绑定 (其真实血缘)。
R4_CALENDAR_HORIZON_CUTOFFS = {2026: np.datetime64("2026-06-01")}
# 跨设备 serving 年份 (用户 2026-07-23 批准): launch r4-di-20260721T003646Z
# 实测 2019/2020/2023/2024 在 H20 推理, 其余年份在 RTX PRO 5000; Stage-2 LONG
# 全部在 H20 重推理。serving-vs-LONG 对拍按此分档 (见 _serving_parity_rule)。
_R4_RTX_SERVED_MODEL_YEARS = frozenset({2017, 2018, 2021, 2022, 2025, 2026})
HEAD_DIMS = {path: {"alpha_dim": 8, "risk_dim": 8, "weak_dim": 16} for path in PATHS}
HUAYUAN_TREE_PARAMS = {
    "objective": "regression",
    "boosting_type": "gbdt",
    "num_leaves": 200,
    "min_data_in_leaf": 1000,
    "subsample": 0.5,
    "colsample_bytree": 0.8,
    "verbose": -1,
    "learning_rate": 0.1,
}
# LightGBM 4.6.0 model text 会展开所有有效训练参数。除线程数这一纯执行
# 配置外，正式树必须逐项等于源码调用在当前锁定运行时下的规范值；不能只
# 检查显式传入的 7 个参数，否则 max_depth/lambda/quantized 等静默漂移仍
# 会改变树。exact-set 同时令未来 LightGBM 新增参数 fail-closed，需显式审计。
_LGBM_FIXED_MODEL_PARAMETERS = {
    "alpha": "0.9",
    "auc_mu_weights": "",
    "bagging_by_query": "0",
    "bagging_fraction": "0.5",
    "bagging_freq": "0",
    "bin_construct_sample_cnt": "200000",
    "boost_from_average": "1",
    "boosting": "gbdt",
    "cat_l2": "10",
    "cat_smooth": "10",
    "categorical_feature": "",
    "cegb_penalty_feature_coupled": "",
    "cegb_penalty_feature_lazy": "",
    "cegb_penalty_split": "0",
    "cegb_tradeoff": "1",
    "data": "",
    "data_sample_strategy": "bagging",
    "deterministic": "0",
    "device_type": "cpu",
    "drop_rate": "0.1",
    "early_stopping_min_delta": "0",
    "early_stopping_round": "0",
    "enable_bundle": "1",
    "eval_at": "",
    "extra_trees": "0",
    "fair_c": "1",
    "feature_contri": "",
    "feature_fraction": "0.8",
    "feature_fraction_bynode": "1",
    "feature_pre_filter": "1",
    "first_metric_only": "0",
    "force_col_wise": "0",
    "force_row_wise": "0",
    "forcedbins_filename": "",
    "forcedsplits_filename": "",
    "gpu_device_id": "-1",
    "gpu_platform_id": "-1",
    "gpu_use_dp": "0",
    "group_column": "",
    "header": "0",
    "histogram_pool_size": "-1",
    "ignore_column": "",
    "interaction_constraints": "",
    "is_enable_sparse": "1",
    "is_unbalance": "0",
    "label_column": "",
    "label_gain": "",
    "lambda_l1": "0",
    "lambda_l2": "0",
    "lambdarank_norm": "1",
    "lambdarank_position_bias_regularization": "0",
    "lambdarank_truncation_level": "30",
    "learning_rate": "0.1",
    "linear_lambda": "0",
    "linear_tree": "0",
    "local_listen_port": "12400",
    "machine_list_filename": "",
    "machines": "",
    "max_bin": "255",
    "max_bin_by_feature": "",
    "max_cat_threshold": "32",
    "max_cat_to_onehot": "4",
    "max_delta_step": "0",
    "max_depth": "-1",
    "max_drop": "50",
    "metric": "l2",
    "min_data_in_bin": "3",
    "min_data_in_leaf": "1000",
    "min_data_per_group": "100",
    "min_gain_to_split": "0",
    "min_sum_hessian_in_leaf": "0.001",
    "monotone_constraints": "",
    "monotone_constraints_method": "basic",
    "monotone_penalty": "0",
    "multi_error_top_k": "1",
    "neg_bagging_fraction": "1",
    "num_class": "1",
    "num_gpu": "1",
    "num_grad_quant_bins": "4",
    "num_leaves": "200",
    "num_machines": "1",
    "objective": "regression",
    "other_rate": "0.1",
    "parser_config_file": "",
    "path_smooth": "0",
    "poisson_max_delta_step": "0.7",
    "pos_bagging_fraction": "1",
    "pre_partition": "0",
    "precise_float_parser": "0",
    "quant_train_renew_leaf": "0",
    "refit_decay_rate": "0.9",
    "reg_sqrt": "0",
    "saved_feature_importance_type": "0",
    "scale_pos_weight": "1",
    "sigmoid": "1",
    "skip_drop": "0.5",
    "stochastic_rounding": "1",
    "time_out": "120",
    "top_k": "20",
    "top_rate": "0.2",
    "tree_learner": "serial",
    "tweedie_variance_power": "1.5",
    "two_round": "0",
    "uniform_drop": "0",
    "use_missing": "1",
    "use_quantized_grad": "0",
    "valid": "",
    "verbosity": "-1",
    "weight_column": "",
    "xgboost_dart_mode": "0",
    "zero_as_missing": "0",
}
_LGBM_DERIVED_SEED_PARAMETERS = {
    990203: {
        "bagging_seed": "33",
        "feature_fraction_seed": "21776",
        "extra_seed": "20618",
        "drop_seed": "27973",
        "data_random_seed": "22360",
        "objective_seed": "7930",
    },
    3407: {
        "bagging_seed": "25684",
        "feature_fraction_seed": "611",
        "extra_seed": "20822",
        "drop_seed": "1526",
        "data_random_seed": "11164",
        "objective_seed": "23314",
    },
    1729: {
        "bagging_seed": "12258",
        "feature_fraction_seed": "25314",
        "extra_seed": "18137",
        "drop_seed": "8166",
        "data_random_seed": "5684",
        "objective_seed": "16962",
    },
    1447: {
        "bagging_seed": "28631",
        "feature_fraction_seed": "22436",
        "extra_seed": "24911",
        "drop_seed": "16742",
        "data_random_seed": "4763",
        "objective_seed": "24604",
    },
    42: {
        "bagging_seed": "400",
        "feature_fraction_seed": "30056",
        "extra_seed": "12879",
        "drop_seed": "17869",
        "data_random_seed": "175",
        "objective_seed": "16083",
    },
}


class GateError(RuntimeError):
    """R4 Stage-2 产物不满足正式门禁。"""


@dataclass(frozen=True)
class GateContract:
    """默认值是不可变的 R4 正式坐标；测试可注入缩小的同构坐标。"""

    internal_years: tuple[int, ...] = tuple(range(2017, 2027))
    formal_years: tuple[int, ...] = tuple(range(2018, 2027))
    seeds: tuple[int, ...] = (990203, 3407, 1729, 1447, 42)
    min_cross_section: int = 30

    @property
    def stage1_checkpoint_count(self) -> int:
        return len(PATHS) * len(self.internal_years) * len(self.seeds)

    @property
    def stage1_serving_count(self) -> int:
        return self.stage1_checkpoint_count * 2

    @property
    def long_raw_count(self) -> int:
        return len(PATHS) * len(self.internal_years) * len(self.seeds) * 12

    @property
    def long_target_count(self) -> int:
        return len(PATHS) * len(self.internal_years) * len(self.seeds)

    @property
    def long_tree_count(self) -> int:
        return len(CANDIDATES) * len(self.formal_years) * len(self.seeds)

    @property
    def long_aggregate_count(self) -> int:
        return len(CANDIDATES) * len(self.formal_years)

    @property
    def short_schedule_count(self) -> int:
        return len(self.formal_years) * len(self.seeds)


FORMAL_CONTRACT = GateContract()
_FILE_SHA_CACHE: dict[str, tuple[tuple[int, int, int], str]] = {}


@dataclass(frozen=True)
class TargetDomain:
    """一个 ``(model_year, seed)`` 的 feature-only 预测样本域。"""

    dates: np.ndarray
    symbols: np.ndarray
    path_eligibility: Mapping[str, np.ndarray]
    blocks: Mapping[str, np.ndarray] | None = None

    def candidate_mask(self, candidate: str) -> np.ndarray:
        if candidate == "combined":
            result = np.zeros_like(next(iter(self.path_eligibility.values())), dtype=bool)
            for path in HUAYUAN_PATH_ORDER:
                result |= np.asarray(self.path_eligibility[path], dtype=bool)
            return result
        if candidate not in HUAYUAN_PATH_ORDER:
            _fail(f"未知 Huayuan candidate={candidate}")
        return np.asarray(self.path_eligibility[candidate], dtype=bool)

    def candidate_features(
        self,
        candidate: str,
        *,
        row: int,
        selected: np.ndarray,
    ) -> np.ndarray:
        """按正式 Huayuan outer/fill0 语义重建一个截面的已选预测行。"""
        if self.blocks is None:
            _fail("target domain 未携带 weak block，无法重放 tree 预测")
        selector = np.asarray(selected, dtype=bool)
        if selector.shape != (len(self.symbols),):
            _fail(f"tree prediction selector shape 漂移: {selector.shape}")
        if candidate == "combined":
            parts: list[np.ndarray] = []
            for path in HUAYUAN_PATH_ORDER:
                block = np.asarray(self.blocks[path][row, selector], dtype=np.float32)
                eligible = np.asarray(
                    self.path_eligibility[path][row, selector],
                    dtype=bool,
                )
                parts.append(
                    np.where(eligible[:, None], block, np.float32(0.0)).astype(
                        np.float32,
                        copy=False,
                    )
                )
            return np.concatenate(parts, axis=-1)
        if candidate not in HUAYUAN_PATH_ORDER:
            _fail(f"未知 Huayuan candidate={candidate}")
        return np.asarray(self.blocks[candidate][row, selector], dtype=np.float32)


@dataclass(frozen=True)
class LabelDomain:
    dates: np.ndarray
    symbols: np.ndarray
    server_y_neu: np.ndarray


def _fail(message: str) -> None:
    raise GateError(message)


def _horizon_keep(dates: np.ndarray, calendar_year: int) -> np.ndarray:
    """声明水平截断掩码 (契约 v3): 无截止声明的年份为全保留恒等掩码。"""
    cutoff = R4_CALENDAR_HORIZON_CUTOFFS.get(int(calendar_year))
    if cutoff is None:
        return np.ones(len(dates), dtype=bool)
    return np.asarray(dates) <= cutoff


def _sha256_file(path: Path, chunk_size: int = 8 << 20) -> str:
    if not path.is_file() or path.stat().st_size == 0:
        _fail(f"文件缺失或为空: {path}")
    stat = path.stat()
    signature = (int(stat.st_size), int(stat.st_mtime_ns), int(stat.st_ctime_ns))
    cache_key = str(path.absolute())
    cached = _FILE_SHA_CACHE.get(cache_key)
    if cached is not None and cached[0] == signature:
        return cached[1]
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(chunk_size):
            digest.update(block)
    value = digest.hexdigest()
    _FILE_SHA_CACHE[cache_key] = (signature, value)
    return value


def _canonical_json_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _sha256_array(value: np.ndarray) -> str:
    array = np.asarray(value)
    digest = hashlib.sha256()
    digest.update(str(array.dtype).encode("ascii"))
    digest.update(json.dumps(list(array.shape)).encode("ascii"))
    if array.dtype.kind in {"O", "U", "S"}:
        digest.update(
            json.dumps(
                array.astype(str).tolist(),
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        )
    else:
        digest.update(np.ascontiguousarray(array).view(np.uint8).reshape(-1))
    return digest.hexdigest()


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(character in "0123456789abcdef" for character in value)


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.stat().st_size == 0:
        _fail(f"manifest 缺失或为空: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # pragma: no cover - 消息保留原异常
        raise GateError(f"manifest 不可读: {path} ({exc})") from exc
    if not isinstance(payload, dict):
        _fail(f"manifest 顶层必须是 object: {path}")
    return payload


def _assert_fields(
    payload: Mapping[str, Any],
    expected: Mapping[str, Any],
    context: str,
) -> None:
    for key, value in expected.items():
        if payload.get(key) != value:
            _fail(f"{context}: 字段 {key} 漂移: {payload.get(key)!r} != {value!r}")


def _assert_exact_keys(
    payload: Mapping[str, Any],
    expected: Iterable[str],
    context: str,
) -> None:
    wanted = set(expected)
    actual = set(payload)
    if actual != wanted:
        _fail(f"{context}: 字段集合漂移 missing={sorted(wanted - actual)} extra={sorted(actual - wanted)}")


def _assert_exact_paths(
    actual: Iterable[Path],
    expected: Iterable[Path],
    context: str,
) -> None:
    actual_set = set(actual)
    expected_set = set(expected)
    if actual_set != expected_set:
        _fail(
            f"{context}: 精确集合失败 actual={len(actual_set)} "
            f"expected={len(expected_set)} "
            f"missing={[str(path) for path in sorted(expected_set - actual_set)[:5]]} "
            f"extra={[str(path) for path in sorted(actual_set - expected_set)[:5]]}"
        )


def _is_transient_file(path: Path) -> bool:
    """只忽略原子写在崩溃时可能遗留的明确临时文件。"""
    return any(part.startswith(".tmp.") or ".tmp." in part for part in path.parts)


def _assert_exact_committed_files(
    root: Path,
    expected: Iterable[Path],
    context: str,
) -> None:
    if not root.is_dir():
        _fail(f"{context}: 根目录不存在: {root}")
    actual = {path for path in root.rglob("*") if path.is_file() and not _is_transient_file(path.relative_to(root))}
    _assert_exact_paths(actual, expected, context)


def _validate_launch_identity(
    round_dir: Path,
    *,
    launch_id: str,
    h20_exitcode_path: str | Path,
) -> dict[str, Any]:
    if (
        not isinstance(launch_id, str)
        or not 8 <= len(launch_id) <= 80
        or not launch_id[0].isalnum()
        or any(not (character.isalnum() or character in "._-") for character in launch_id)
    ):
        _fail(f"Stage-2 launch_id 非法: {launch_id!r}")
    expected_exit = (round_dir / "run_r4_postprocess_h20.exitcode").resolve()
    exit_path = Path(h20_exitcode_path).resolve()
    if exit_path != expected_exit:
        _fail(f"H20 exit marker 非 canonical path: {exit_path} != {expected_exit}")
    try:
        exit_value = exit_path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise GateError(f"H20 exit marker 不可读: {exit_path} ({exc})") from exc
    if exit_value != "0":
        _fail(f"H20 Stage-2 exit marker 不是 0: {exit_path}")
    launch_paths = {
        "h20": round_dir / "run_r4_postprocess_h20.launch_id",
        "ecs": round_dir / "run_r4_postprocess_ecs.launch_id",
    }
    for plane, path in launch_paths.items():
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise GateError(f"{plane} launch marker 不可读: {path} ({exc})") from exc
        if value != launch_id:
            _fail(f"{plane} Stage-2 launch identity 漂移: {path}")
    return {
        "launch_id": launch_id,
        "h20_exitcode_path": str(exit_path),
        "h20_exitcode_sha256": _sha256_file(exit_path),
        "h20_launch_sha256": _sha256_file(launch_paths["h20"]),
        "ecs_launch_sha256": _sha256_file(launch_paths["ecs"]),
    }


def _read_score(
    path: Path,
    *,
    expected_shape: Sequence[int] | None = None,
    years: Sequence[int] | None = None,
    month: str | None = None,
) -> pd.DataFrame:
    _sha256_file(path)
    try:
        score = pd.read_parquet(path)
    except Exception as exc:  # pragma: no cover - 消息保留原异常
        raise GateError(f"score parquet 不可读: {path} ({exc})") from exc
    if expected_shape is not None and list(score.shape) != list(expected_shape):
        _fail(f"score shape 漂移: {path} {score.shape} != {tuple(expected_shape)}")
    if (
        score.empty
        or not isinstance(score.index, pd.DatetimeIndex)
        or score.index.has_duplicates
        or not score.index.is_monotonic_increasing
        or score.columns.has_duplicates
    ):
        _fail(f"score 日期/股票轴非法: {path}")
    values = score.to_numpy()
    if not all(pd.api.types.is_numeric_dtype(dtype) for dtype in score.dtypes):
        _fail(f"score 必须全为数值列: {path}")
    if np.isinf(values).any():
        _fail(f"score 含 ±inf: {path}")
    if years is not None:
        actual_years = sorted(set(int(value) for value in score.index.year))
        if actual_years != list(years):
            _fail(f"score 年份漂移: {path} {actual_years} != {list(years)}")
    if month is not None:
        expected_period = pd.Period(month, freq="M")
        periods = set(score.index.to_period("M"))
        if periods != {expected_period}:
            _fail(f"score 月份漂移: {path} {sorted(map(str, periods))} != {month}")
    return score


def _validate_lightgbm_model(
    path: Path,
    *,
    expected_feature_dim: int,
    expected_seed: int,
    expected_trees: int = 200,
) -> None:
    try:
        import lightgbm as lgb

        booster = lgb.Booster(model_file=str(path))
    except Exception as exc:  # pragma: no cover - 保留 LightGBM 原始诊断
        raise GateError(f"LightGBM model 不可读: {path} ({exc})") from exc
    actual = (int(booster.num_feature()), int(booster.num_trees()))
    expected = (int(expected_feature_dim), int(expected_trees))
    if actual != expected:
        _fail(f"LightGBM model feature/tree identity 漂移: {path} {actual} != {expected}")
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise GateError(f"LightGBM model text 不可读: {path} ({exc})") from exc
    starts = [index for index, line in enumerate(lines) if line == "parameters:"]
    ends = [index for index, line in enumerate(lines) if line == "end of parameters"]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        _fail(f"LightGBM model parameters block 非唯一/非法: {path}")
    parameters: dict[str, str] = {}
    for line in lines[starts[0] + 1 : ends[0]]:
        if not line:
            continue
        if not (line.startswith("[") and line.endswith("]") and ": " in line):
            _fail(f"LightGBM model parameter 行非法: {path}: {line!r}")
        key, _, value = line[1:-1].partition(": ")
        if not key or key in parameters:
            _fail(f"LightGBM model parameter 重复/空 key: {path}: {key!r}")
        parameters[key] = value
    derived_seeds = _LGBM_DERIVED_SEED_PARAMETERS.get(int(expected_seed))
    if derived_seeds is None:
        _fail(f"LightGBM model seed 不在正式五 seed 合约: {expected_seed}")
    expected_parameters = {
        **_LGBM_FIXED_MODEL_PARAMETERS,
        **derived_seeds,
        "num_iterations": str(int(expected_trees)),
        "seed": str(int(expected_seed)),
    }
    expected_keys = {*expected_parameters, "num_threads"}
    if set(parameters) != expected_keys:
        missing = sorted(expected_keys - set(parameters))
        unexpected = sorted(set(parameters) - expected_keys)
        _fail(
            "LightGBM model parameter exact-set 漂移: "
            f"{path} missing={missing} unexpected={unexpected}"
        )
    for key, value in expected_parameters.items():
        if parameters[key] != value:
            _fail(
                "LightGBM model parameter identity 漂移: "
                f"{path} {key}={parameters[key]!r} != {value!r}"
            )
    try:
        num_threads = int(parameters["num_threads"])
    except (TypeError, ValueError) as exc:
        raise GateError(f"LightGBM model num_threads 非法: {path}") from exc
    if num_threads <= 0:
        _fail(f"LightGBM model num_threads 必须为正数: {path} {num_threads}")
    dumped_objective = str(booster.dump_model().get("objective", "")).split(maxsplit=1)[0]
    if dumped_objective != "regression":
        _fail(f"LightGBM model objective identity 漂移: {path} {dumped_objective!r} != 'regression'")


def _assert_frame_exact(
    actual: pd.DataFrame,
    expected: pd.DataFrame,
    context: str,
) -> None:
    try:
        pd.testing.assert_frame_equal(actual, expected, check_exact=True)
    except AssertionError as exc:
        raise GateError(f"{context}: 数值/轴不等于确定性聚合结果 ({exc})") from exc


def _validate_model_score_replay(
    booster: Any,
    *,
    model_path: Path,
    score: pd.DataFrame,
    target_domain: TargetDomain,
    target_rows: np.ndarray,
    candidate: str,
    rtol: float = 1e-6,
    atol: float = 5e-7,
) -> int:
    """用已提交 target weak 重放 LightGBM，逐位绑定模型与 score。"""
    source_rows = np.flatnonzero(np.asarray(target_rows, dtype=bool))
    expected_mask = target_domain.candidate_mask(candidate)[source_rows]
    score_values = score.to_numpy(dtype=np.float32, copy=False)
    if score_values.shape != expected_mask.shape:
        _fail(
            f"tree model-score replay shape 漂移: "
            f"{score_values.shape} != {expected_mask.shape} ({model_path})"
        )
    checked = 0
    for output_row, source_row in enumerate(source_rows):
        selected = expected_mask[output_row]
        count = int(selected.sum())
        if count == 0:
            continue
        features = target_domain.candidate_features(
            candidate,
            row=int(source_row),
            selected=selected,
        )
        if features.shape != (count, int(booster.num_feature())):
            _fail(
                f"tree model-score replay feature shape 漂移: "
                f"{features.shape} != {(count, int(booster.num_feature()))} "
                f"({model_path})"
            )
        try:
            predicted = np.asarray(
                booster.predict(features, num_threads=1),
                dtype=np.float32,
            ).reshape(-1)
        except Exception as exc:  # pragma: no cover - 保留 LightGBM 原始诊断
            raise GateError(
                f"tree model-score replay 预测失败: {model_path} ({exc})"
            ) from exc
        actual = score_values[output_row, selected]
        if predicted.shape != actual.shape or not bool(np.isfinite(predicted).all()):
            _fail(f"tree model-score replay 输出 shape/finite 漂移: {model_path}")
        if not np.allclose(actual, predicted, rtol=rtol, atol=atol, equal_nan=False):
            delta = np.abs(actual.astype(np.float64) - predicted.astype(np.float64))
            worst = int(np.argmax(delta))
            symbol_position = int(np.flatnonzero(selected)[worst])
            _fail(
                "tree model.predict 与 score.parquet 数值不一致: "
                f"model={model_path}, date={score.index[output_row].date()}, "
                f"symbol={score.columns[symbol_position]}, actual={actual[worst]!r}, "
                f"predicted={predicted[worst]!r}, abs_diff={delta[worst]:.9g}, "
                f"rtol={rtol}, atol={atol}"
            )
        checked += count
    if checked <= 0:
        _fail(f"tree model-score replay 无可核验有限预测: {model_path}")
    return checked


def _strict_mean(paths: Sequence[Path], context: str) -> pd.DataFrame:
    if not paths:
        _fail(f"{context}: 均值输入为空")
    frames = [_read_score(path) for path in paths]
    reference = frames[0]
    reference_finite = np.isfinite(reference.to_numpy())
    for index, frame in enumerate(frames[1:], start=1):
        if not frame.index.equals(reference.index) or not frame.columns.equals(reference.columns):
            _fail(f"{context}: seed[{index}] score 轴漂移")
        if not np.array_equal(np.isfinite(frame.to_numpy()), reference_finite):
            _fail(f"{context}: seed[{index}] finite mask 漂移")
    result = reference.copy()
    for frame in frames[1:]:
        result = result + frame
    return result / len(frames)


def _atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
    ).encode("utf-8")
    temp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        temp.write_bytes(encoded)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _validate_stage1(
    round_dir: Path,
    contract: GateContract,
    *,
    launch_id: str,
) -> dict[str, Any]:
    gate_path = round_dir / "results" / "stage1_gate.json"
    gate = _load_json(gate_path)
    expected_counts = {
        "schema": "aqh.abcm.r4.stage1_gate.v2",
        "launch_id": launch_id,
        "status": "PASS",
        "checkpoint_count": contract.stage1_checkpoint_count,
        "resume_count": 0,
        "serving_score_count": contract.stage1_checkpoint_count,
        "serving_weak_count": contract.stage1_checkpoint_count,
        "serving_total_count": contract.stage1_serving_count,
        "formal_count": 3,
    }
    _assert_fields(gate, expected_counts, str(gate_path))
    benchmark_root = round_dir / "results" / "gpu_benchmark" / launch_id
    expected_plan_paths = {path: benchmark_root / path / "plan.json" for path in ("daily", "intraday")}
    plan_hashes = gate.get("plans")
    if not isinstance(plan_hashes, Mapping) or set(plan_hashes) != set(expected_plan_paths):
        _fail(f"{gate_path}: plans 坐标漂移")
    for path, plan_path in expected_plan_paths.items():
        plan = _load_json(plan_path)
        _assert_fields(
            plan,
            {
                "schema": "aqh.abcm.r4.four_gpu_plan.v2",
                "launch_id": launch_id,
                "path": path,
            },
            str(plan_path),
        )
        if plan_hashes[path] != _sha256_file(plan_path):
            _fail(f"Stage1 {path} plan SHA 漂移: {plan_path}")

    checkpoint_root = round_dir / "checkpoints" / "stage1"
    expected_checkpoints = {
        checkpoint_root / VARIANTS[path] / str(year) / f"seed_{seed}.pt"
        for path in PATHS
        for year in contract.internal_years
        for seed in contract.seeds
    }
    actual_checkpoints = {
        path for path in checkpoint_root.glob("*/*/seed_*.pt") if not path.name.endswith(".resume.pt")
    }
    _assert_exact_paths(actual_checkpoints, expected_checkpoints, "Stage1 checkpoint")
    resumes = set(checkpoint_root.glob("*/*/seed_*.resume.pt"))
    if resumes:
        _fail(f"Stage1 仍有 resume: {[str(path) for path in sorted(resumes)[:5]]}")
    for path in expected_checkpoints:
        _sha256_file(path)

    serving_root = round_dir / "results" / "stage1_serving"
    expected_scores = {
        serving_root / VARIANTS[path] / str(year) / f"seed_{seed}_score.parquet"
        for path in PATHS
        for year in contract.internal_years
        for seed in contract.seeds
    }
    expected_weak = {
        serving_root / VARIANTS[path] / str(year) / f"seed_{seed}_weak.npz"
        for path in PATHS
        for year in contract.internal_years
        for seed in contract.seeds
    }
    _assert_exact_paths(
        serving_root.glob("*/*/seed_*_score.parquet"),
        expected_scores,
        "Stage1 serving score",
    )
    _assert_exact_paths(
        serving_root.glob("*/*/seed_*_weak.npz"),
        expected_weak,
        "Stage1 serving weak",
    )
    for path in expected_scores | expected_weak:
        _sha256_file(path)

    formal_root = round_dir / "results" / "stage1_formal"
    expected_formals = {formal_root / f"formal_{variant}_factor.parquet" for variant in VARIANTS.values()}
    _assert_exact_paths(
        formal_root.glob("formal_*_factor.parquet"),
        expected_formals,
        "Stage1 formal",
    )
    metadata = gate.get("formals")
    if not isinstance(metadata, list) or len(metadata) != 3:
        _fail(f"{gate_path}: formals metadata 必须精确 3 项")
    by_name = {Path(str(item.get("path"))).name: item for item in metadata}
    if set(by_name) != {path.name for path in expected_formals}:
        _fail(f"{gate_path}: formal metadata 文件集合漂移")
    for formal_path in expected_formals:
        meta = by_name[formal_path.name]
        actual_sha = _sha256_file(formal_path)
        if meta.get("sha256") != actual_sha:
            _fail(f"Stage1 formal SHA 漂移: {formal_path}")
        frame = _read_score(formal_path, years=contract.formal_years)
        if meta.get("rows") != len(frame) or meta.get("columns") != len(frame.columns):
            _fail(f"Stage1 formal shape metadata 漂移: {formal_path}")
    return {
        "checkpoint": len(expected_checkpoints),
        "resume": 0,
        "serving": len(expected_scores) + len(expected_weak),
        "formal": len(expected_formals),
    }


def _validate_stage1_consolidation(
    round_dir: Path,
    contract: GateContract,
    postprocess_sha: str,
) -> dict[str, int]:
    root = round_dir / "results" / "stage2_huayuan" / "stage1"
    manifest_path = root / "manifest.json"
    expected_seed_paths = {root / path / f"seed_{seed}_score.parquet" for path in PATHS for seed in contract.seeds}
    expected_ensembles = {root / path / "path_ensemble_score.parquet" for path in PATHS}
    _assert_exact_committed_files(
        root,
        {manifest_path, *expected_seed_paths, *expected_ensembles},
        "Stage1 consolidation",
    )
    manifest = _load_json(manifest_path)
    _assert_exact_keys(
        manifest,
        {
            "schema_version",
            "round",
            "verified_years",
            "formal_years",
            "paths",
            "seeds",
            "outputs",
            "head_dims",
            "postprocess_code_sha256",
            "semantic",
        },
        str(manifest_path),
    )
    _assert_fields(
        manifest,
        {
            "schema_version": 1,
            "round": "r4",
            "verified_years": list(contract.internal_years),
            "formal_years": list(contract.formal_years),
            "paths": list(PATHS),
            "seeds": list(contract.seeds),
            "head_dims": HEAD_DIMS,
            "postprocess_code_sha256": postprocess_sha,
            "semantic": {
                "input": ("150 masked serving pairs (3 paths x 5 seeds x 10 internal years)"),
                "output": "15 formal full-period scores + 3 arithmetic path ensembles",
                "formal_boundary": "2018-01-01 onward; 2017 verified but never published",
                "aggregation": "arithmetic mean; no zscore",
            },
        },
        str(manifest_path),
    )
    outputs = manifest.get("outputs")
    if not isinstance(outputs, Mapping) or set(outputs) != set(PATHS):
        _fail("Stage1 consolidation outputs 三路集合漂移")

    serving_root = round_dir / "results" / "stage1_serving"
    formal_root = round_dir / "results" / "stage1_formal"
    for path in PATHS:
        variant = VARIANTS[path]
        output = outputs[path]
        if not isinstance(output, Mapping):
            _fail(f"Stage1 consolidation {path} output 非 object")
        _assert_exact_keys(
            output,
            {
                "seeds",
                "ensemble",
                "source_sha256",
                "variant",
                "head_dims",
                "pack_code_sha256",
            },
            f"Stage1 consolidation/{path}",
        )
        _assert_fields(
            output,
            {"variant": variant, "head_dims": HEAD_DIMS[path]},
            f"Stage1 consolidation/{path}",
        )
        pack_code = output.get("pack_code_sha256")
        if (
            not isinstance(pack_code, Mapping)
            or not pack_code
            or any(not _is_sha256(value) for value in pack_code.values())
        ):
            _fail(f"Stage1 consolidation/{path}: pack code SHA 非法")

        expected_source_paths = {
            serving_root / variant / str(year) / f"seed_{seed}_{suffix}"
            for year in contract.internal_years
            for seed in contract.seeds
            for suffix in ("score.parquet", "weak.npz")
        }
        source_hashes = output.get("source_sha256")
        if not isinstance(source_hashes, Mapping) or set(source_hashes) != {
            str(item) for item in expected_source_paths
        }:
            _fail(f"Stage1 consolidation/{path}: source SHA 坐标漂移")
        for source in expected_source_paths:
            if source_hashes[str(source)] != _sha256_file(source):
                _fail(f"Stage1 consolidation source SHA 漂移: {source}")

        seed_metadata = output.get("seeds")
        if not isinstance(seed_metadata, Mapping) or set(seed_metadata) != {str(seed) for seed in contract.seeds}:
            _fail(f"Stage1 consolidation/{path}: seed 集合漂移")
        seed_scores: list[Path] = []
        for seed in contract.seeds:
            score_path = root / path / f"seed_{seed}_score.parquet"
            metadata = seed_metadata[str(seed)]
            _assert_exact_keys(
                metadata,
                {"path", "sha256", "shape", "axis_sha256", "finite"},
                f"Stage1 consolidation/{path}/seed={seed}",
            )
            expected_parts = [
                _read_score(
                    serving_root / variant / str(year) / f"seed_{seed}_score.parquet",
                    years=(year,),
                )
                for year in contract.formal_years
            ]
            expected_score = pd.concat(expected_parts).sort_index()
            score = _read_score(
                score_path,
                expected_shape=metadata.get("shape"),
                years=contract.formal_years,
            )
            _assert_fields(
                metadata,
                {
                    "path": str(score_path),
                    "sha256": _sha256_file(score_path),
                    "finite": int(np.isfinite(score.to_numpy()).sum()),
                    "axis_sha256": _canonical_json_sha256(
                        {
                            "dates": _sha256_array(score.index.to_numpy()),
                            "symbols": _sha256_array(score.columns.to_numpy()),
                        }
                    ),
                },
                f"Stage1 consolidation/{path}/seed={seed}",
            )
            _assert_frame_exact(
                score,
                expected_score,
                f"Stage1 consolidation/{path}/seed={seed}",
            )
            seed_scores.append(score_path)

        ensemble_path = root / path / "path_ensemble_score.parquet"
        ensemble_meta = output.get("ensemble")
        _assert_exact_keys(
            ensemble_meta,
            {"path", "sha256", "shape", "finite"},
            f"Stage1 consolidation/{path}/ensemble",
        )
        ensemble = _read_score(
            ensemble_path,
            expected_shape=ensemble_meta.get("shape"),
            years=contract.formal_years,
        )
        _assert_fields(
            ensemble_meta,
            {
                "path": str(ensemble_path),
                "sha256": _sha256_file(ensemble_path),
                "finite": int(np.isfinite(ensemble.to_numpy()).sum()),
            },
            f"Stage1 consolidation/{path}/ensemble",
        )
        _assert_frame_exact(
            ensemble,
            _strict_mean(seed_scores, f"Stage1 consolidation/{path}/five-seed"),
            f"Stage1 consolidation/{path}/ensemble",
        )
        formal_path = formal_root / f"formal_{variant}_factor.parquet"
        _assert_frame_exact(
            ensemble,
            _read_score(formal_path, years=contract.formal_years),
            f"Stage1 consolidation/{path}/formal",
        )
    return {
        "seed_score": len(expected_seed_paths),
        "path_ensemble": len(expected_ensembles),
        "manifest": 1,
    }


def _validate_pack_identity_snapshot(
    snapshot: Mapping[str, Any],
    *,
    path: str,
    context: str,
) -> None:
    _assert_exact_keys(
        snapshot,
        {
            "path",
            "runtime_variant",
            "pack_variant",
            "pack_path",
            "dates_sha256",
            "symbols_sha256",
            "close_adj_sha256",
            "feature_eligibility_sha256",
            "feat_day_available_sha256",
            "base_train_mask_sha256",
            "payload_identity",
        },
        context,
    )
    if snapshot.get("path") != path:
        _fail(f"{context}: path 漂移")
    if not all(
        isinstance(snapshot.get(key), str) and snapshot.get(key)
        for key in ("runtime_variant", "pack_variant", "pack_path")
    ):
        _fail(f"{context}: runtime/pack/path 身份不完整")
    for key in (
        "dates_sha256",
        "symbols_sha256",
        "close_adj_sha256",
        "feature_eligibility_sha256",
        "feat_day_available_sha256",
        "base_train_mask_sha256",
    ):
        if not _is_sha256(snapshot.get(key)):
            _fail(f"{context}: {key} 非 SHA256")
    payload = snapshot.get("payload_identity")
    if not isinstance(payload, Mapping):
        _fail(f"{context}: payload_identity 缺失")
    _assert_exact_keys(
        payload,
        {
            "identity_schema_version",
            "declared_path",
            "declared_pack_variant",
            "arrays",
            "provenance",
            "pack_file_sha256",
            "pack_file_size",
            "identity_sha256",
        },
        f"{context}/payload",
    )
    if (
        payload.get("identity_schema_version") != 2
        or payload.get("declared_path") != path
        or payload.get("declared_pack_variant") != snapshot.get("pack_variant")
        or not _is_sha256(payload.get("pack_file_sha256"))
        or not isinstance(payload.get("pack_file_size"), int)
        or payload["pack_file_size"] <= 0
        or not isinstance(payload.get("provenance"), Mapping)
    ):
        _fail(f"{context}: payload 基本身份漂移")
    arrays = payload.get("arrays")
    if not isinstance(arrays, Mapping) or not arrays:
        _fail(f"{context}: payload arrays 为空")
    for key, metadata in arrays.items():
        if (
            not isinstance(key, str)
            or not isinstance(metadata, Mapping)
            or set(metadata) != {"dtype", "shape", "sha256"}
            or not isinstance(metadata.get("dtype"), str)
            or not isinstance(metadata.get("shape"), list)
            or any(not isinstance(value, int) or value <= 0 for value in metadata["shape"])
            or not _is_sha256(metadata.get("sha256"))
        ):
            _fail(f"{context}: payload array identity 非法: {key!r}")
    unsigned = {key: value for key, value in payload.items() if key != "identity_sha256"}
    if payload.get("identity_sha256") != _canonical_json_sha256(unsigned):
        _fail(f"{context}: payload identity_sha256 漂移")


def _validate_target_source_pack_semantics(pack_identity: Mapping[str, Any]) -> None:
    target = pack_identity["target"]
    source = pack_identity["source"]
    semantic_hashes = (
        "dates_sha256",
        "symbols_sha256",
        "close_adj_sha256",
        "feature_eligibility_sha256",
        "feat_day_available_sha256",
        "base_train_mask_sha256",
    )
    for path in PATHS:
        target_snapshot = target[path]
        source_snapshot = source[path]
        _validate_pack_identity_snapshot(
            target_snapshot,
            path=path,
            context=f"R4 target pack/{path}",
        )
        _validate_pack_identity_snapshot(
            source_snapshot,
            path=path,
            context=f"R3 source pack/{path}",
        )
        if target_snapshot.get("payload_identity") != source_snapshot.get("payload_identity"):
            _fail(f"R4/R3 {path} 完整 payload identity 不同")
        for key in semantic_hashes:
            if target_snapshot.get(key) != source_snapshot.get(key):
                _fail(f"R4/R3 {path} {key} 不同")


def _validate_label_reference(
    round_dir: Path,
    postprocess_sha: str,
) -> tuple[dict[str, Any], str, LabelDomain]:
    label_root = round_dir / "cache" / "postprocess_r4" / "labels" / "knn240_fwd10"
    reference_path = label_root / "manifest.json"
    _assert_exact_committed_files(
        label_root,
        {reference_path},
        "R4 label reference namespace",
    )
    reference = _load_json(reference_path)
    _assert_exact_keys(
        reference,
        {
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
        },
        str(reference_path),
    )
    _assert_fields(
        reference,
        {
            "schema_version": 1,
            "kind": "knn240_fwd10_numeric_labels_reference",
            "round": "r4",
            "source_round": "r3",
            "reuse_policy": "read-only; exact R4/R3 pack identity",
            "corr_window": 240,
            "top_k": 30,
            "head_dims": HEAD_DIMS,
        },
        str(reference_path),
    )
    research_dir = round_dir.parents[1]
    expected_source = (
        research_dir / "rounds" / "r3" / "cache" / "postprocess_r3" / "labels" / "knn240_fwd10" / "manifest.json"
    ).resolve()
    source_path = Path(str(reference.get("source_manifest_path", ""))).resolve()
    if source_path != expected_source:
        _fail(f"R4 label reference 非 R3 canonical path: {source_path}")
    source = _load_json(source_path)
    _assert_fields(
        source,
        {
            "kind": "knn240_fwd10_numeric_labels",
            "round": "r3",
            "schema_version": 1,
            "corr_window": 240,
            "top_k": 30,
        },
        str(source_path),
    )
    source_sha = _sha256_file(source_path)
    if reference.get("source_manifest_sha256") != source_sha:
        _fail("R4 label reference 的 source manifest SHA 漂移")
    arrays = source.get("arrays")
    if not isinstance(arrays, Mapping) or set(arrays) != set(LABEL_ARRAYS):
        _fail("R3 label source arrays 必须精确为五数组")
    if reference.get("source_arrays") != arrays:
        _fail("R4 label reference 的 source arrays 身份漂移")
    if source.get("backend") not in {"numpy", "torch"} or source.get("close_source") not in {"pack", "matrix"}:
        _fail("R3 label source backend/close_source 非法")
    axes = source.get("axes")
    if (
        not isinstance(axes, Mapping)
        or set(axes) != {"shape", "dates_sha256", "symbols_sha256"}
        or reference.get("axes") != axes
        or reference.get("sample_counts") != source.get("sample_counts")
        or reference.get("semantics") != source.get("semantics")
    ):
        _fail("R4 label reference 的 R3 metadata 投影漂移")
    loaded_arrays: dict[str, np.ndarray] = {}
    for key in LABEL_ARRAYS:
        array_path = source_path.parent / f"{key}.npy"
        expected_sha = (arrays.get(key) or {}).get("sha256")
        if expected_sha != _sha256_file(array_path):
            _fail(f"R3 label source 数组 SHA 漂移: {array_path}")
        loaded_arrays[key] = np.load(array_path, allow_pickle=False, mmap_mode="r")
    shape = axes.get("shape")
    if (
        not isinstance(shape, list)
        or len(shape) != 2
        or list(loaded_arrays["server_y_neu"].shape) != shape
        or any(list(loaded_arrays[key].shape) != shape for key in ("huayuan_y_neu", "feature_union"))
        or len(loaded_arrays["dates"]) != shape[0]
        or len(loaded_arrays["symbols"]) != shape[1]
        or axes.get("dates_sha256") != _sha256_array(loaded_arrays["dates"])
        or axes.get("symbols_sha256") != _sha256_array(loaded_arrays["symbols"])
    ):
        _fail("R3 label source axes/数组 shape 或内容 SHA 漂移")
    pack_identity = reference.get("pack_identity")
    if (
        not isinstance(pack_identity, Mapping)
        or set(pack_identity) != {"target", "source"}
        or any(
            not isinstance(pack_identity.get(side), Mapping) or set(pack_identity[side]) != set(PATHS)
            for side in ("target", "source")
        )
    ):
        _fail("R4 label reference 缺完整 target/source 三路 pack identity")
    if reference.get("source_label_pack_identity") != pack_identity["source"]:
        _fail("R4 label reference 的 R3 pack attestation 漂移")
    _validate_target_source_pack_semantics(pack_identity)
    identity_source = reference.get("source_label_pack_identity_source")
    verification = reference.get("source_label_pack_identity_verification")
    verification_sha = reference.get("source_label_pack_identity_verification_sha256")
    if identity_source == "source_manifest_inline":
        if (
            source.get("pack_identity") != pack_identity["source"]
            or verification is not None
            or verification_sha is not None
        ):
            _fail("R4 label reference inline pack identity 来源漂移")
    elif identity_source == "existing_source_sidecar":
        sidecar_path = source_path.parent / "pack_identity_upgrade.json"
        sidecar = _load_json(sidecar_path)
        _assert_exact_keys(
            sidecar,
            {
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
            },
            str(sidecar_path),
        )
        _assert_fields(
            sidecar,
            {
                "schema_version": 1,
                "kind": "knn240_label_pack_identity_upgrade",
                "round": "r3",
                "source_manifest_sha256": source_sha,
                "source_arrays": arrays,
                "pack_identity": pack_identity["source"],
                "verification": ("deterministic recompute; exact equality for all five arrays"),
                "verification_backend": source.get("backend"),
            },
            str(sidecar_path),
        )
        if (
            verification is not None
            or verification_sha is not None
            or not _is_sha256(sidecar.get("created_by_postprocess_code_sha256"))
            or sidecar.get("verification_device") is not None
            and not isinstance(sidecar.get("verification_device"), str)
        ):
            _fail("R4 label reference existing sidecar 来源漂移")
    elif identity_source == "r4_reference_deterministic_recompute":
        expected_attestation_keys = {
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
        if not isinstance(verification, Mapping):
            _fail("R4 label reference 缺 legacy deterministic 重算证明")
        _assert_exact_keys(
            verification,
            expected_attestation_keys,
            "R4 label reference deterministic attestation",
        )
        _assert_fields(
            verification,
            {
                "schema_version": 1,
                "kind": "knn240_label_pack_identity_reference_attestation",
                "source_round": "r3",
                "source_manifest_sha256": source_sha,
                "source_arrays": arrays,
                "pack_identity": pack_identity["source"],
                "verification": ("deterministic recompute; exact equality for all five arrays"),
                "verification_backend": source.get("backend"),
                "storage_policy": ("R4 reference namespace only; R3 source read-only"),
            },
            "R4 label reference deterministic attestation",
        )
        if (
            not _is_sha256(verification_sha)
            or verification_sha != _canonical_json_sha256(verification)
            or verification.get("created_by_postprocess_code_sha256") != postprocess_sha
            or not isinstance(verification.get("verification_device"), str)
            or not verification.get("verification_device")
        ):
            _fail("R4 label reference deterministic attestation SHA/执行身份漂移")
    else:
        _fail(f"R4 label reference pack identity 来源非法: {identity_source!r}")
    if reference.get("postprocess_code_sha256") != postprocess_sha:
        _fail("R4 label reference 与当前 postprocess 代码 SHA 漂移")
    return (
        reference,
        _canonical_json_sha256(reference),
        LabelDomain(
            dates=np.asarray(loaded_arrays["dates"]),
            symbols=np.asarray(loaded_arrays["symbols"]).astype(str),
            server_y_neu=np.asarray(loaded_arrays["server_y_neu"]),
        ),
    )


def _validate_long_chunks(
    round_dir: Path,
    contract: GateContract,
    postprocess_sha: str,
) -> tuple[
    dict[tuple[str, int, int, int], dict[str, Any]],
    int,
    dict[tuple[int, int], TargetDomain],
    dict[tuple[int, int], dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]],
]:
    root = round_dir / "cache" / "postprocess_r4" / "long"
    expected_paths: dict[Path, tuple[str, int, int, int]] = {}
    expected_files: set[Path] = set()
    for path in PATHS:
        for model_year in contract.internal_years:
            for seed in contract.seeds:
                for calendar_year in range(model_year - 11, model_year + 1):
                    manifest_path = (
                        root
                        / path
                        / f"model_year={model_year}"
                        / f"seed={seed}"
                        / f"calendar_year={calendar_year}"
                        / "manifest.json"
                    )
                    expected_paths[manifest_path] = (
                        path,
                        model_year,
                        seed,
                        calendar_year,
                    )
                    expected_files.add(manifest_path)
                    expected_files.update(manifest_path.parent / name for name in LONG_FILES.values())
    _assert_exact_committed_files(
        root,
        expected_files,
        "LONG raw chunk",
    )
    manifests: dict[tuple[str, int, int, int], dict[str, Any]] = {}
    target_parts: dict[
        tuple[int, int],
        dict[
            str,
            tuple[
                np.ndarray,
                np.ndarray,
                np.ndarray,
                np.ndarray,
                np.ndarray,
            ],
        ],
    ] = {}
    target_count = 0
    for manifest_path, coordinate in expected_paths.items():
        path, model_year, seed, calendar_year = coordinate
        manifest = _load_json(manifest_path)
        _assert_fields(
            manifest,
            {
                "schema_version": 1,
                "kind": "abcm_r4_long_raw_weak_calendar_chunk",
                "tree_variants": [
                    "huayuan_short_ensemble",
                    "huayuan_long_ensemble",
                ],
                "round": "r4",
                "path": path,
                "variant": VARIANTS[path],
                "model_year": model_year,
                "seed": seed,
                "calendar_year": calendar_year,
                "infer_start": f"{model_year - 11}-01-01",
                "infer_end": f"{model_year}-12-31",
                "raw_unmasked": True,
                "alpha_dim": 8,
                "risk_dim": 8,
                "weak_dim": 16,
                "prediction_mask_policy": ("feature-only; numerical labels forbidden"),
            },
            str(manifest_path),
        )
        actual_post_sha = manifest.get("postprocess_code_sha256")
        if (
            actual_post_sha != postprocess_sha
            and actual_post_sha not in LEGACY_LONG_POSTPROCESS_SHA256_EQUIVALENT
        ):
            _fail(
                f"{manifest_path}: 字段 postprocess_code_sha256 漂移: "
                f"{actual_post_sha!r} != {postprocess_sha!r}"
            )
        if not _is_sha256(manifest.get("checkpoint_sha256")):
            _fail(f"LONG chunk checkpoint SHA 非法: {manifest_path}")
        checkpoint = round_dir / "checkpoints" / "stage1" / VARIANTS[path] / str(model_year) / f"seed_{seed}.pt"
        if manifest["checkpoint_sha256"] != _sha256_file(checkpoint):
            _fail(f"LONG chunk checkpoint SHA 漂移: {manifest_path}")
        code_sha = manifest.get("code_sha256")
        if (
            not isinstance(code_sha, Mapping)
            or not code_sha
            or any(not _is_sha256(value) for value in code_sha.values())
        ):
            _fail(f"LONG chunk training code SHA 非法: {manifest_path}")
        for key in (
            "dates_sha256",
            "symbols_sha256",
            "path_eligibility_sha256",
            "day_base_eligibility_sha256",
        ):
            if not _is_sha256(manifest.get(key)):
                _fail(f"LONG chunk {key} 非法: {manifest_path}")
        shape = manifest.get("shape")
        if (
            not isinstance(shape, list)
            or len(shape) != 3
            or any(not isinstance(value, int) or value <= 0 for value in shape)
            or shape[-1] != 16
        ):
            _fail(f"LONG chunk shape/16维身份非法: {manifest_path}")
        files = manifest.get("files")
        if not isinstance(files, Mapping) or set(files) != set(LONG_FILES):
            _fail(f"LONG chunk files 字段集合漂移: {manifest_path}")
        for key, name in LONG_FILES.items():
            metadata = files.get(key)
            file_path = manifest_path.parent / name
            if (
                not isinstance(metadata, Mapping)
                or metadata.get("name") != name
                or metadata.get("sha256") != _sha256_file(file_path)
            ):
                _fail(f"LONG chunk 文件 SHA 漂移: {file_path}")
        weak = np.load(
            manifest_path.parent / "weak.npy",
            allow_pickle=False,
            mmap_mode="r",
        )
        dates = np.load(
            manifest_path.parent / "dates.npy",
            allow_pickle=False,
            mmap_mode="r",
        )
        symbols = np.load(
            manifest_path.parent / "symbols.npy",
            allow_pickle=False,
            mmap_mode="r",
        )
        path_mask = np.load(
            manifest_path.parent / "path_eligibility.npy",
            allow_pickle=False,
            mmap_mode="r",
        )
        day_mask = np.load(
            manifest_path.parent / "day_base_eligibility.npy",
            allow_pickle=False,
            mmap_mode="r",
        )
        if (
            list(weak.shape) != shape
            or weak.dtype != np.float32
            or len(dates) != shape[0]
            or len(symbols) != shape[1]
            or tuple(path_mask.shape) != tuple(shape[:2])
            or tuple(day_mask.shape) != tuple(shape[:2])
            or path_mask.dtype != np.bool_
            or day_mask.dtype != np.bool_
        ):
            _fail(f"LONG chunk 数组 shape/dtype 漂移: {manifest_path.parent}")
        if not bool(np.isfinite(weak).all()):
            _fail(f"LONG raw-unmasked weak 含 NaN/inf: {manifest_path.parent}")
        date_years = set(pd.DatetimeIndex(pd.to_datetime(dates)).year)
        if date_years != {calendar_year}:
            _fail(f"LONG chunk 日期不属于 calendar_year: {manifest_path}")
        semantic_hashes = {
            "dates_sha256": _sha256_array(dates),
            "symbols_sha256": _sha256_array(symbols),
            "path_eligibility_sha256": _sha256_array(path_mask),
            "day_base_eligibility_sha256": _sha256_array(day_mask),
        }
        for key, value in semantic_hashes.items():
            if manifest.get(key) != value:
                _fail(f"LONG chunk {key} 与数组内容漂移: {manifest_path}")
        serving_reference = manifest.get("serving_reference_sha256")
        if calendar_year == model_year:
            target_count += 1
            serving = (
                round_dir / "results" / "stage1_serving" / VARIANTS[path] / str(model_year) / f"seed_{seed}_weak.npz"
            )
            if serving_reference != _sha256_file(serving):
                _fail(f"LONG target chunk serving SHA 漂移: {manifest_path}")
            target_parts.setdefault((model_year, seed), {})[path] = (
                np.asarray(dates).copy(),
                np.asarray(symbols).astype(str).copy(),
                np.asarray(path_mask, dtype=bool).copy(),
                np.asarray(day_mask, dtype=bool).copy(),
                weak,
            )
        elif serving_reference is not None:
            _fail(f"LONG history chunk 不得绑定 serving reference: {manifest_path}")
        manifests[coordinate] = manifest
    if len(manifests) != contract.long_raw_count:
        _fail(f"LONG raw count {len(manifests)} != {contract.long_raw_count}")
    if target_count != contract.long_target_count:
        _fail(f"LONG target count {target_count} != {contract.long_target_count}")
    expected_domains = {(year, seed) for year in contract.internal_years for seed in contract.seeds}
    if set(target_parts) != expected_domains:
        _fail("LONG target domain 坐标集合漂移")
    serving_domains: dict[
        tuple[int, int],
        dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]],
    ] = {}
    target_domains: dict[tuple[int, int], TargetDomain] = {}
    for coordinate, per_path in target_parts.items():
        if set(per_path) != set(PATHS):
            _fail(f"LONG target domain 三路不完整: {coordinate}")
        model_year = int(coordinate[0])
        serving_parts = serving_domains.setdefault(coordinate, {})
        truncated: dict[
            str,
            tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray],
        ] = {}
        for path in PATHS:
            dates, symbols, path_mask, day_mask, weak = per_path[path]
            serving_parts[path] = (dates, symbols, path_mask)
            keep = _horizon_keep(dates, model_year)
            if not bool(keep.any()):
                _fail(f"LONG target domain 声明水平截断后为空: {coordinate}/{path}")
            truncated[path] = (
                np.asarray(dates)[keep],
                symbols,
                np.asarray(path_mask, dtype=bool)[keep],
                np.asarray(day_mask, dtype=bool)[keep],
                np.asarray(weak)[keep],
            )
        reference_dates, reference_symbols, _, reference_day, _ = truncated["daily"]
        date_index = pd.DatetimeIndex(pd.to_datetime(reference_dates))
        symbol_index = pd.Index(reference_symbols)
        if date_index.has_duplicates or not date_index.is_monotonic_increasing or symbol_index.has_duplicates:
            _fail(f"LONG target domain 日期/股票轴非法: {coordinate}")
        eligibility: dict[str, np.ndarray] = {}
        blocks: dict[str, np.ndarray] = {}
        for path in PATHS:
            dates, symbols, path_mask, day_mask, weak = truncated[path]
            if (
                not np.array_equal(dates, reference_dates)
                or not np.array_equal(symbols, reference_symbols)
                or not np.array_equal(day_mask, reference_day)
            ):
                _fail(
                    f"LONG target domain 声明水平公共轴/day mask 漂移: {coordinate}/{path}"
                )
            eligibility[path] = path_mask
            blocks[path] = weak
        target_domains[coordinate] = TargetDomain(
            dates=reference_dates,
            symbols=reference_symbols,
            path_eligibility=eligibility,
            blocks=blocks,
        )
    return manifests, target_count, target_domains, serving_domains


def _serving_parity_rule(
    path: str, model_year: int,
) -> tuple[float, float, float, float | None]:
    """serving-vs-LONG 对拍判据 (rtol, atol, 离群比例上限, 离群绝对值上限)。

    与 postprocess_r3._serving_parity_rule 同规 (用户批准的跨设备分档):
    Stage-1 serving 按 model_year 分 plane 计算 (launch r4-di-20260721T003646Z
    实测: 2019/2020/2023/2024 在 H20, 其余年份在 RTX PRO 5000), 而 Stage-2
    LONG 全部在 H20。两种 GPU 卷积内核浮点路径不同, 差异形态为"整体极紧 +
    极个别重尾离群" (实测 daily Y2018 全年 13.7M 元素 1 个离群 max 0.029;
    Y2025 20M 元素 2 个离群 max 0.070-0.149)。跨设备组合主体 1e-2/5e-2 +
    离群比例 ≤1e-6 且 max abs ≤0.25: 实现 bug 会整体偏移分布必被抓,
    硬件尾噪被容忍。同进程同卡重算已验证逐位一致, 排除实现 bug。
    weekly serving 与 LONG 同在 H20, 维持严格档 (不允许任何离群)。
    """
    if path in {"daily", "intraday"} and int(model_year) in _R4_RTX_SERVED_MODEL_YEARS:
        return 1e-2, 5e-2, 1e-6, 0.25
    return 1e-6, 1e-6, 0.0, None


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
            "raw LONG weak 与 masked serving 有效位置不一致: "
            f"violations={violations}/{diff.size} max_abs={max_abs:.6g} "
            f"rule=(rtol={rtol}, atol={atol}, "
            f"outlier_fraction_max={outlier_fraction_max}, "
            f"outlier_abs_max={outlier_abs_max})"
        )


def _validate_serving_against_target_long(
    round_dir: Path,
    contract: GateContract,
    serving_domains: Mapping[
        tuple[int, int],
        Mapping[str, tuple[np.ndarray, np.ndarray, np.ndarray]],
    ],
) -> int:
    """把每个 masked serving pair 按各路原始轴对拍同 checkpoint 的 raw LONG。

    契约 v3: serving 轴绑定各路 raw chunk 轴 (其真实血缘), 不做跨路截断 —
    2026 intraday serving 为 104d 原始轴, weekly/daily 为 115d。数值判据按
    serving 产出设备分档 (_serving_parity_rule): 同设备 1e-6 严格对拍,
    跨设备 (RTX serving vs H20 LONG) 用混合判据容忍硬件尾噪。
    """
    serving_root = round_dir / "results" / "stage1_serving"
    long_root = round_dir / "cache" / "postprocess_r4" / "long"
    verified = 0
    for path in PATHS:
        variant = VARIANTS[path]
        for year in contract.internal_years:
            for seed in contract.seeds:
                raw_dates, raw_symbols, target_mask = serving_domains[(year, seed)][path]
                target_mask = np.asarray(target_mask, dtype=bool)
                serving_rows = target_mask.sum(axis=1) >= contract.min_cross_section
                if not bool(serving_rows.any()):
                    _fail(f"serving {path}/Y={year}/s={seed}: target LONG 无满足最小截面的日期")
                expected_index = pd.DatetimeIndex(pd.to_datetime(raw_dates))[serving_rows]
                expected_columns = pd.Index(np.asarray(raw_symbols).astype(str))
                expected_mask = target_mask[serving_rows]
                score_path = serving_root / variant / str(year) / f"seed_{seed}_score.parquet"
                score = _read_score(
                    score_path,
                    expected_shape=expected_mask.shape,
                    years=(year,),
                )
                dates_equal = np.array_equal(
                    score.index.to_numpy(dtype="datetime64[ns]"),
                    expected_index.to_numpy(dtype="datetime64[ns]"),
                )
                if not dates_equal or not score.columns.equals(expected_columns):
                    _fail(f"serving score 轴未绑定 target LONG: {score_path}")
                if not np.array_equal(
                    np.isfinite(score.to_numpy()),
                    expected_mask,
                ):
                    _fail(f"serving score finite mask 未绑定 target LONG: {score_path}")

                weak_path = serving_root / variant / str(year) / f"seed_{seed}_weak.npz"
                try:
                    with np.load(weak_path, allow_pickle=False) as archive:
                        required = {
                            "weak",
                            "dates",
                            "symbols",
                            "alpha_dim",
                            "risk_dim",
                            "variant",
                            "path",
                            "seed",
                            "year",
                        }
                        if set(archive.files) != required:
                            _fail(f"serving weak 字段集合漂移: {weak_path} {sorted(archive.files)}")
                        identity = (
                            str(archive["path"].item()),
                            str(archive["variant"].item()),
                            int(archive["year"].item()),
                            int(archive["seed"].item()),
                        )
                        if identity != (path, variant, year, seed):
                            _fail(f"serving weak 身份漂移: {weak_path}")
                        dims = (
                            int(archive["alpha_dim"].item()),
                            int(archive["risk_dim"].item()),
                        )
                        if dims != (8, 8):
                            _fail(f"serving weak head dims 漂移: {weak_path}")
                        weak = np.asarray(archive["weak"])
                        weak_dates = np.asarray(archive["dates"]).astype(str)
                        weak_symbols = pd.Index(np.asarray(archive["symbols"]).astype(str))
                except GateError:
                    raise
                except Exception as exc:
                    raise GateError(f"serving weak 不可读: {weak_path} ({exc})") from exc
                expected_weak_shape = expected_mask.shape + (16,)
                if weak.shape != expected_weak_shape or weak.dtype != np.float32:
                    _fail(f"serving weak shape/dtype 漂移: {weak_path}")
                expected_dates = expected_index.strftime("%Y%m%d").to_numpy()
                if (
                    weak_dates.ndim != 1
                    or not np.array_equal(weak_dates, expected_dates)
                    or not weak_symbols.equals(expected_columns)
                ):
                    _fail(f"serving weak 日期/股票轴未绑定 target LONG: {weak_path}")
                expected_finite = np.broadcast_to(
                    expected_mask[..., None],
                    weak.shape,
                )
                if not np.array_equal(np.isfinite(weak), expected_finite):
                    _fail(f"serving weak finite mask 未绑定 target LONG: {weak_path}")
                raw_weak_path = (
                    long_root / path / f"model_year={year}" / f"seed={seed}" / f"calendar_year={year}" / "weak.npy"
                )
                raw_weak = np.load(
                    raw_weak_path,
                    allow_pickle=False,
                    mmap_mode="r",
                )[serving_rows]
                try:
                    _assert_serving_parity(
                        np.asarray(raw_weak[expected_finite], dtype=np.float64),
                        np.asarray(weak[expected_finite], dtype=np.float64),
                        _serving_parity_rule(path, year),
                    )
                    np.testing.assert_allclose(
                        score.to_numpy(),
                        weak[:, :, :8].mean(axis=2),
                        rtol=1e-5,
                        atol=1e-6,
                        equal_nan=True,
                    )
                except AssertionError as exc:
                    raise GateError(f"serving weak/score 与 target LONG 数值对拍失败: {weak_path}") from exc
                verified += 1
    if verified != contract.stage1_checkpoint_count:
        _fail(f"serving pair 对拍计数 {verified} != {contract.stage1_checkpoint_count}")
    return verified


def _load_calendar_domain(
    round_dir: Path,
    *,
    model_year: int,
    seed: int,
    calendar_year: int,
) -> TargetDomain:
    root = round_dir / "cache" / "postprocess_r4" / "long"
    per_path: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    for path in PATHS:
        directory = root / path / f"model_year={model_year}" / f"seed={seed}" / f"calendar_year={calendar_year}"
        per_path[path] = (
            np.load(directory / "dates.npy", allow_pickle=False, mmap_mode="r"),
            np.load(directory / "symbols.npy", allow_pickle=False, mmap_mode="r"),
            np.load(
                directory / "path_eligibility.npy",
                allow_pickle=False,
                mmap_mode="r",
            ),
            np.load(
                directory / "day_base_eligibility.npy",
                allow_pickle=False,
                mmap_mode="r",
            ),
        )
    keep = {
        path: _horizon_keep(np.asarray(dates), calendar_year)
        for path, (dates, _, _, _) in per_path.items()
    }
    reference_dates = np.asarray(per_path["daily"][0])[keep["daily"]]
    reference_symbols = np.asarray(per_path["daily"][1]).astype(str)
    reference_day = np.asarray(per_path["daily"][3], dtype=bool)[keep["daily"]]
    eligibility: dict[str, np.ndarray] = {}
    for path, (dates, symbols, path_mask, day_mask) in per_path.items():
        path_keep = keep[path]
        if (
            not np.array_equal(np.asarray(dates)[path_keep], reference_dates)
            or not np.array_equal(np.asarray(symbols).astype(str), reference_symbols)
            or not np.array_equal(np.asarray(day_mask, dtype=bool)[path_keep], reference_day)
        ):
            _fail(
                f"Huayuan semantic replay 声明水平公共轴/day mask 漂移: Y={model_year}/s={seed}/calendar={calendar_year}/{path}"
            )
        eligibility[path] = np.asarray(path_mask, dtype=bool)[path_keep]
    return TargetDomain(
        dates=reference_dates,
        symbols=reference_symbols,
        path_eligibility=eligibility,
    )


def _dynamic_label_finite(
    labels: LabelDomain,
    domain: TargetDomain,
    candidate: str,
) -> np.ndarray:
    if not np.array_equal(np.asarray(domain.symbols).astype(str), labels.symbols):
        _fail(f"Huayuan semantic replay 股票轴与 R3 label 漂移: {candidate}")
    label_dates = pd.DatetimeIndex(pd.to_datetime(labels.dates))
    wanted = pd.DatetimeIndex(pd.to_datetime(domain.dates))
    positions = label_dates.get_indexer(wanted)
    if (positions < 0).any():
        _fail(f"Huayuan semantic replay 缺 label 日期: {wanted[positions < 0][:5].tolist()}")
    values = np.asarray(labels.server_y_neu[positions], dtype=np.float64)
    eligibility = domain.candidate_mask(candidate)
    mask = np.isfinite(values) & eligibility
    count = mask.sum(axis=1, keepdims=True)
    safe = np.where(mask, values, 0.0)
    mean = safe.sum(axis=1, keepdims=True) / np.maximum(count, 1)
    centered = np.where(mask, values - mean, 0.0)
    variance = (centered * centered).sum(axis=1, keepdims=True) / np.maximum(
        count - 1,
        1,
    )
    valid_rows = (count >= 2) & (np.sqrt(variance) > 0)
    return mask & np.broadcast_to(valid_rows, mask.shape)


def _literal_minus_12_cutoff(
    valid_dates: pd.DatetimeIndex,
    *,
    context: str,
) -> pd.Timestamp:
    """严格执行源码 ``valid_dates[-12]``，样本不足时不得退化。"""
    if len(valid_dates) < 12:
        _fail(
            f"{context} 有效截面不足12，无法执行字面 "
            f"valid_dates[-12]: n={len(valid_dates)}"
        )
    return pd.Timestamp(valid_dates[-12])


def _build_training_expectations(
    round_dir: Path,
    contract: GateContract,
    labels: LabelDomain,
) -> dict[str, dict[tuple[Any, ...], dict[str, Any]]]:
    label_dates = pd.DatetimeIndex(pd.to_datetime(labels.dates))
    if (
        label_dates.has_duplicates
        or not label_dates.is_monotonic_increasing
        or pd.Index(labels.symbols).has_duplicates
        or labels.server_y_neu.shape != (len(label_dates), len(labels.symbols))
    ):
        _fail("R3 label domain 轴/shape 非法，无法重放 Huayuan 样本域")
    long_expected: dict[tuple[Any, ...], dict[str, Any]] = {}
    short_expected: dict[tuple[Any, ...], dict[str, Any]] = {}
    for target_year in contract.formal_years:
        for seed in contract.seeds:
            domains = {
                calendar_year: _load_calendar_domain(
                    round_dir,
                    model_year=target_year,
                    seed=seed,
                    calendar_year=calendar_year,
                )
                for calendar_year in range(target_year - 11, target_year + 1)
            }
            for candidate in CANDIDATES:
                history_dates: list[pd.DatetimeIndex] = []
                history_valid: list[np.ndarray] = []
                for calendar_year in range(target_year - 11, target_year):
                    domain = domains[calendar_year]
                    history_dates.append(pd.DatetimeIndex(pd.to_datetime(domain.dates)))
                    history_valid.append(_dynamic_label_finite(labels, domain, candidate))
                dates = history_dates[0].append(history_dates[1:])
                valid = np.concatenate(history_valid, axis=0)
                if dates.has_duplicates or not dates.is_monotonic_increasing:
                    _fail(f"LONG semantic replay 历史日期轴非法: Y={target_year}/s={seed}/{candidate}")
                valid_dates = dates[valid.any(axis=1)]
                cutoff = _literal_minus_12_cutoff(
                    valid_dates,
                    context=f"LONG semantic replay Y={target_year}/s={seed}/{candidate}",
                )
                keep = np.asarray(dates <= cutoff, dtype=bool)
                sample_count = int((valid & keep[:, None]).sum())
                if sample_count <= 0:
                    _fail("LONG semantic replay embargo 后无样本")
                long_expected[(target_year, seed, candidate)] = {
                    "sample_count": sample_count,
                    "embargo_cutoff": str(pd.Timestamp(cutoff).date()),
                    "label": ("KNN240 peer-neutral then daily cs-zscore ddof=1 on candidate feature rows"),
                }

                short_domains = {year: domains[year] for year in (target_year - 1, target_year)}
                short_dates = pd.DatetimeIndex(np.concatenate([short_domains[year].dates for year in short_domains]))
                short_valid = np.concatenate(
                    [
                        _dynamic_label_finite(
                            labels,
                            short_domains[year],
                            candidate,
                        )
                        for year in short_domains
                    ],
                    axis=0,
                )
                if short_dates.has_duplicates or not short_dates.is_monotonic_increasing:
                    _fail("SHORT semantic replay 日期轴非法")
                target_months = sorted(
                    {
                        period
                        for period in pd.DatetimeIndex(pd.to_datetime(domains[target_year].dates)).to_period("M")
                        if period.year == target_year
                    }
                )
                for period in target_months:
                    window_end = pd.Timestamp(period.start_time)
                    window_start = pd.Timestamp((period - 12).start_time)
                    in_window = np.asarray(
                        (short_dates >= window_start) & (short_dates < window_end),
                        dtype=bool,
                    )
                    valid_dates = short_dates[in_window & short_valid.any(axis=1)]
                    if len(valid_dates) < 12:
                        _fail(f"SHORT semantic replay {period} 有效截面不足12: {len(valid_dates)}")
                    cutoff = valid_dates[-12]
                    keep = in_window & np.asarray(short_dates <= cutoff, dtype=bool)
                    sample_count = int((short_valid & keep[:, None]).sum())
                    if sample_count <= 0:
                        _fail(f"SHORT semantic replay {period} embargo 后无样本")
                    short_expected[(target_year, seed, candidate, str(period))] = {
                        "sample_count": sample_count,
                        "embargo_cutoff": str(pd.Timestamp(cutoff).date()),
                        "window_start": str(window_start.date()),
                        "window_end_exclusive": str(window_end.date()),
                        "label": ("KNN240 peer-neutral then candidate-internal daily cs-zscore ddof=1"),
                    }
            del domains
    return {"long": long_expected, "short": short_expected}


def _input_manifest_ids(
    long_manifests: Mapping[tuple[str, int, int, int], Mapping[str, Any]],
    *,
    model_year: int,
    seed: int,
    calendar_years: Iterable[int],
) -> list[str]:
    return sorted(
        _canonical_json_sha256(long_manifests[(path, model_year, seed, calendar_year)])
        for calendar_year in calendar_years
        for path in HUAYUAN_PATH_ORDER
    )


def _feature_dim(candidate: str) -> int:
    return 48 if candidate == "combined" else 16


def _tree_manifest_keys(mode: str) -> set[str]:
    keys = {
        "schema_version",
        "mode",
        "candidate",
        "target_year",
        "seed",
        "feature_dim",
        "sample_count",
        "score_shape",
        "input_manifest_sha256",
        "label_manifest_sha256",
        "prediction_mask",
        "semantics",
        "postprocess_code_sha256",
        "round",
        "head_dims",
        "score_sha256",
        "model_sha256",
    }
    if mode == "huayuan_short_ensemble":
        keys.add("target_month")
    return keys


def _validate_tree(
    directory: Path,
    *,
    mode: str,
    candidate: str,
    target_year: int,
    seed: int,
    expected_input_ids: Sequence[str],
    label_sha: str,
    postprocess_sha: str,
    target_domain: TargetDomain,
    expected_training: Mapping[str, Any],
    target_month: str | None = None,
) -> tuple[dict[str, Any], pd.DataFrame]:
    manifest_path = directory / "manifest.json"
    manifest = _load_json(manifest_path)
    _assert_exact_keys(manifest, _tree_manifest_keys(mode), str(manifest_path))
    expected = {
        "schema_version": 1,
        "round": "r4",
        "mode": mode,
        "candidate": candidate,
        "target_year": target_year,
        "seed": seed,
        "feature_dim": _feature_dim(candidate),
        "input_manifest_sha256": sorted(expected_input_ids),
        "label_manifest_sha256": label_sha,
        "prediction_mask": "feature-only; numerical label never joined",
        "head_dims": HEAD_DIMS,
        "postprocess_code_sha256": postprocess_sha,
    }
    if target_month is not None:
        expected["target_month"] = target_month
    _assert_fields(manifest, expected, str(manifest_path))
    if manifest.get("sample_count") != expected_training.get("sample_count"):
        _fail(
            f"tree sample_count 未由 LONG masks+R3 labels 重放确认: "
            f"{manifest_path} {manifest.get('sample_count')} != "
            f"{expected_training.get('sample_count')}"
        )
    semantics = manifest.get("semantics")
    if not isinstance(semantics, Mapping):
        _fail(f"tree semantics 缺失: {manifest_path}")
    common_semantic_keys = {
        "path_order",
        "seed_order",
        "checkpoint_history",
        "missing_paths",
        "embargo",
        "embargo_cutoff",
        "label",
        "tree_params",
        "per_path_diagnostic",
    }
    expected_semantic_keys = set(common_semantic_keys)
    if mode == "huayuan_short_ensemble":
        expected_semantic_keys |= {
            "training_window",
            "window_start",
            "window_end_exclusive",
        }
    _assert_exact_keys(semantics, expected_semantic_keys, f"{manifest_path}: semantics")
    _assert_fields(
        semantics,
        {
            "path_order": list(HUAYUAN_PATH_ORDER),
            "missing_paths": "outer union; ineligible path block filled with 0",
            # postprocess_r3 写入模板: LONG 用 "11 dates", SHORT 用 "11 valid dates"
            "embargo": (
                "train date <= valid_dates[-12] inclusive; actual final 11 valid dates dropped"
                if mode == "huayuan_short_ensemble"
                else "train date <= valid_dates[-12] inclusive; actual final 11 dates dropped"
            ),
            "per_path_diagnostic": None if candidate == "combined" else candidate,
        },
        f"{manifest_path}: semantics",
    )
    expected_tree_params = {
        **HUAYUAN_TREE_PARAMS,
        "seed": seed,
        "num_boost_round": 200,
    }
    if semantics.get("tree_params") != expected_tree_params:
        _fail(f"tree params 漂移: {manifest_path}")
    if mode == "huayuan_long_ensemble":
        _assert_fields(
            semantics,
            {
                "seed_order": "one LONG tree per seed; aggregation deferred",
                "checkpoint_history": (f"checkpoint Y={target_year} re-infers [Y-11,Y]"),
                "embargo_cutoff": expected_training["embargo_cutoff"],
                "label": expected_training["label"],
            },
            f"{manifest_path}: LONG semantics",
        )
    else:
        _assert_fields(
            semantics,
            {
                "seed_order": ("one SHORT tree per seed and target month; five-seed aggregation deferred"),
                "checkpoint_history": (
                    f"checkpoint Y={target_year} LONG chunks reused; no additional neural inference"
                ),
                "training_window": ("previous 12 calendar months; target month excluded"),
                "window_start": expected_training["window_start"],
                "window_end_exclusive": expected_training["window_end_exclusive"],
                "embargo_cutoff": expected_training["embargo_cutoff"],
                "label": expected_training["label"],
            },
            f"{manifest_path}: SHORT semantics",
        )
    score_path = directory / "score.parquet"
    model_path = directory / "model.txt"
    if manifest.get("score_sha256") != _sha256_file(score_path):
        _fail(f"tree score SHA 漂移: {score_path}")
    if manifest.get("model_sha256") != _sha256_file(model_path):
        _fail(f"tree model SHA 漂移: {model_path}")
    _validate_lightgbm_model(
        model_path,
        expected_feature_dim=_feature_dim(candidate),
        expected_seed=seed,
    )
    target_dates = pd.DatetimeIndex(pd.to_datetime(target_domain.dates))
    target_rows = np.asarray(target_dates.year == target_year, dtype=bool)
    if not bool(target_rows.all()):
        _fail(f"target LONG chunk 混入非 {target_year} 日期: {directory}")
    if target_month is not None:
        target_rows &= np.asarray(
            target_dates.to_period("M") == pd.Period(target_month, freq="M"),
            dtype=bool,
        )
    expected_index = target_dates[target_rows]
    expected_columns = pd.Index(np.asarray(target_domain.symbols).astype(str))
    expected_mask = target_domain.candidate_mask(candidate)[target_rows]
    expected_score_shape = [len(expected_index), len(expected_columns)]
    if manifest.get("score_shape") != expected_score_shape:
        _fail(
            f"tree score_shape 未绑定 target domain: {manifest_path} "
            f"{manifest.get('score_shape')} != {expected_score_shape}"
        )
    score = _read_score(
        score_path,
        expected_shape=expected_score_shape,
        years=(target_year,),
        month=target_month,
    )
    dates_equal = np.array_equal(
        score.index.to_numpy(dtype="datetime64[ns]"),
        expected_index.to_numpy(dtype="datetime64[ns]"),
    )
    if not dates_equal or not score.columns.equals(expected_columns):
        _fail(f"tree score 轴未逐位绑定 target LONG chunk: {score_path}")
    actual_finite = np.isfinite(score.to_numpy())
    if not np.array_equal(actual_finite, expected_mask):
        _fail(f"tree score finite mask 未逐位绑定 candidate feature mask: {score_path}")
    return manifest, score


def _expected_result_dirs(result_root: Path) -> set[Path]:
    return {result_root / "stage1", *(result_root / mode for mode in MODES)}


def _validate_long_results(
    result_root: Path,
    contract: GateContract,
    long_manifests: Mapping[tuple[str, int, int, int], Mapping[str, Any]],
    target_domains: Mapping[tuple[int, int], TargetDomain],
    training_expectations: Mapping[str, Mapping[tuple[Any, ...], Mapping[str, Any]]],
    label_sha: str,
    postprocess_sha: str,
) -> dict[str, Any]:
    root = result_root / "huayuan_long_ensemble"
    if not root.is_dir():
        _fail(f"LONG result root 不存在: {root}")
    if {path.name for path in root.iterdir() if path.is_dir()} != set(CANDIDATES):
        _fail("LONG candidate 目录必须精确为 combined/daily/weekly/intraday")
    expected_tree_manifests: dict[Path, tuple[str, int, int]] = {}
    expected_aggregate_manifests: dict[Path, tuple[str, int]] = {}
    expected_top = {root / candidate / "manifest.json" for candidate in CANDIDATES}
    for candidate in CANDIDATES:
        for year in contract.formal_years:
            expected_aggregate_manifests[root / candidate / f"year={year}" / "manifest.json"] = (candidate, year)
            for seed in contract.seeds:
                expected_tree_manifests[
                    root / candidate / "per_seed" / f"seed={seed}" / f"year={year}" / "manifest.json"
                ] = (candidate, year, seed)
    expected_files = {
        *expected_top,
        *(path.parent / "formal_score.parquet" for path in expected_top),
        *expected_tree_manifests,
        *(path.parent / "score.parquet" for path in expected_tree_manifests),
        *(path.parent / "model.txt" for path in expected_tree_manifests),
        *expected_aggregate_manifests,
        *(path.parent / "score.parquet" for path in expected_aggregate_manifests),
    }
    _assert_exact_committed_files(
        root,
        expected_files,
        "LONG result",
    )
    trees: dict[tuple[str, int, int], tuple[dict[str, Any], Path]] = {}
    for manifest_path, (candidate, year, seed) in expected_tree_manifests.items():
        input_ids = _input_manifest_ids(
            long_manifests,
            model_year=year,
            seed=seed,
            calendar_years=range(year - 11, year + 1),
        )
        manifest, _ = _validate_tree(
            manifest_path.parent,
            mode="huayuan_long_ensemble",
            candidate=candidate,
            target_year=year,
            seed=seed,
            expected_input_ids=input_ids,
            label_sha=label_sha,
            postprocess_sha=postprocess_sha,
            target_domain=target_domains[(year, seed)],
            expected_training=training_expectations["long"][(year, seed, candidate)],
        )
        trees[(candidate, year, seed)] = (manifest, manifest_path.parent)

    aggregate_scores: dict[tuple[str, int], Path] = {}
    for manifest_path, (candidate, year) in expected_aggregate_manifests.items():
        manifest = _load_json(manifest_path)
        expected_keys = {
            "schema_version",
            "round",
            "mode",
            "candidate",
            "target_year",
            "seeds",
            "aggregation",
            "feature_dim",
            "head_dims",
            "label_manifest_sha256",
            "tree_manifest_sha256",
            "score_sha256",
            "shape",
            "postprocess_code_sha256",
        }
        _assert_exact_keys(manifest, expected_keys, str(manifest_path))
        tree_ids = {str(seed): _canonical_json_sha256(trees[(candidate, year, seed)][0]) for seed in contract.seeds}
        _assert_fields(
            manifest,
            {
                "schema_version": 1,
                "round": "r4",
                "mode": "huayuan_long_ensemble",
                "candidate": candidate,
                "target_year": year,
                "seeds": list(contract.seeds),
                "aggregation": "arithmetic mean of five per-seed trees; no zscore",
                "feature_dim": _feature_dim(candidate),
                "head_dims": HEAD_DIMS,
                "label_manifest_sha256": label_sha,
                "tree_manifest_sha256": tree_ids,
                "postprocess_code_sha256": postprocess_sha,
            },
            str(manifest_path),
        )
        score_path = manifest_path.parent / "score.parquet"
        if manifest.get("score_sha256") != _sha256_file(score_path):
            _fail(f"LONG aggregate score SHA 漂移: {score_path}")
        aggregate = _read_score(
            score_path,
            expected_shape=manifest.get("shape"),
            years=(year,),
        )
        expected_mean = _strict_mean(
            [trees[(candidate, year, seed)][1] / "score.parquet" for seed in contract.seeds], f"LONG/{candidate}/{year}"
        )
        _assert_frame_exact(aggregate, expected_mean, f"LONG/{candidate}/{year}")
        aggregate_scores[(candidate, year)] = score_path

    formal_meta: dict[str, dict[str, Any]] = {}
    for candidate in CANDIDATES:
        manifest_path = root / candidate / "manifest.json"
        manifest = _load_json(manifest_path)
        expected_keys = {
            "schema_version",
            "mode",
            "round",
            "candidate",
            "years",
            "seeds",
            "aggregation",
            "path_order",
            "feature_dim",
            "head_dims",
            "label_manifest_sha256",
            "formal_boundary",
            "inputs_sha256",
            "formal_score_sha256",
            "shape",
            "postprocess_code_sha256",
        }
        _assert_exact_keys(manifest, expected_keys, str(manifest_path))
        inputs = {
            str(path): _sha256_file(path)
            for year in contract.formal_years
            for seed in contract.seeds
            for path in (
                trees[(candidate, year, seed)][1] / "score.parquet",
                trees[(candidate, year, seed)][1] / "manifest.json",
            )
        }
        _assert_fields(
            manifest,
            {
                "schema_version": 1,
                "mode": "huayuan_long_ensemble",
                "round": "r4",
                "candidate": candidate,
                "years": list(contract.formal_years),
                "seeds": list(contract.seeds),
                "aggregation": ("arithmetic mean of five per-seed tree predictions; no zscore"),
                "path_order": list(HUAYUAN_PATH_ORDER),
                "feature_dim": _feature_dim(candidate),
                "head_dims": HEAD_DIMS,
                "label_manifest_sha256": label_sha,
                "formal_boundary": "2018 onward",
                "inputs_sha256": inputs,
                "postprocess_code_sha256": postprocess_sha,
            },
            str(manifest_path),
        )
        formal_path = root / candidate / "formal_score.parquet"
        if manifest.get("formal_score_sha256") != _sha256_file(formal_path):
            _fail(f"LONG formal SHA 漂移: {formal_path}")
        formal = _read_score(
            formal_path,
            expected_shape=manifest.get("shape"),
            years=contract.formal_years,
        )
        expected_formal = pd.concat(
            [_read_score(aggregate_scores[(candidate, year)]) for year in contract.formal_years]
        ).sort_index()
        _assert_frame_exact(formal, expected_formal, f"LONG/{candidate}/formal")
        formal_meta[candidate] = {
            "path": str(formal_path),
            "sha256": manifest["formal_score_sha256"],
            "feature_dim": _feature_dim(candidate),
        }
    return {
        "per_seed_tree": len(expected_tree_manifests),
        "year_aggregate": len(expected_aggregate_manifests),
        "formal": len(expected_top),
        "formals": formal_meta,
    }


def _validate_short_schedules(
    root: Path,
    contract: GateContract,
    long_manifests: Mapping[tuple[str, int, int, int], Mapping[str, Any]],
    target_domains: Mapping[tuple[int, int], TargetDomain],
    postprocess_sha: str,
) -> tuple[dict[int, tuple[str, ...]], set[Path]]:
    schedules: dict[tuple[int, int], tuple[str, ...]] = {}
    expected_paths: set[Path] = set()
    for year in contract.formal_years:
        for seed in contract.seeds:
            manifest_path = root / "_schedules" / f"seed={seed}" / f"year={year}" / "manifest.json"
            expected_paths.add(manifest_path)
            manifest = _load_json(manifest_path)
            _assert_exact_keys(
                manifest,
                {
                    "schema_version",
                    "round",
                    "mode",
                    "seed",
                    "target_year",
                    "target_months",
                    "long_input_manifest_sha256",
                    "head_dims",
                    "postprocess_code_sha256",
                },
                str(manifest_path),
            )
            months = manifest.get("target_months")
            target_dates = pd.DatetimeIndex(pd.to_datetime(target_domains[(year, seed)].dates))
            expected_months = sorted({str(period) for period in target_dates.to_period("M") if period.year == year})
            if (
                not isinstance(months, list)
                or not months
                or months != sorted(set(str(value) for value in months))
                or any(pd.Period(month, freq="M").year != year for month in months)
                or months != expected_months
            ):
                _fail(
                    f"SHORT schedule target_months 未绑定 target LONG dates: "
                    f"{manifest_path} {months!r} != {expected_months!r}"
                )
            input_ids = _input_manifest_ids(
                long_manifests,
                model_year=year,
                seed=seed,
                calendar_years=(year - 1, year),
            )
            _assert_fields(
                manifest,
                {
                    "schema_version": 1,
                    "round": "r4",
                    "mode": "huayuan_short_ensemble",
                    "seed": seed,
                    "target_year": year,
                    "long_input_manifest_sha256": input_ids,
                    "head_dims": HEAD_DIMS,
                    "postprocess_code_sha256": postprocess_sha,
                },
                str(manifest_path),
            )
            schedules[(year, seed)] = tuple(months)
    _assert_exact_paths(
        (root / "_schedules").rglob("manifest.json"),
        expected_paths,
        "SHORT schedules",
    )
    months_by_year: dict[int, tuple[str, ...]] = {}
    for year in contract.formal_years:
        seed_months = {schedules[(year, seed)] for seed in contract.seeds}
        if len(seed_months) != 1:
            _fail(f"SHORT Y={year}: 五 seed 目标月份集合漂移")
        months_by_year[year] = next(iter(seed_months))
    return months_by_year, expected_paths


def _validate_short_results(
    result_root: Path,
    contract: GateContract,
    long_manifests: Mapping[tuple[str, int, int, int], Mapping[str, Any]],
    target_domains: Mapping[tuple[int, int], TargetDomain],
    training_expectations: Mapping[str, Mapping[tuple[Any, ...], Mapping[str, Any]]],
    label_sha: str,
    postprocess_sha: str,
) -> dict[str, Any]:
    root = result_root / "huayuan_short_ensemble"
    if not root.is_dir():
        _fail(f"SHORT result root 不存在: {root}")
    allowed_dirs = {"_schedules", *CANDIDATES}
    if {path.name for path in root.iterdir() if path.is_dir()} != allowed_dirs:
        _fail("SHORT 目录必须精确为 _schedules+四候选")
    months_by_year, schedule_paths = _validate_short_schedules(
        root,
        contract,
        long_manifests,
        target_domains,
        postprocess_sha,
    )
    months = tuple(month for year in contract.formal_years for month in months_by_year[year])
    if len(months) != len(set(months)):
        _fail("SHORT target month 跨年份重复")
    expected_tree_manifests: dict[Path, tuple[str, int, int, str]] = {}
    expected_aggregate_manifests: dict[Path, tuple[str, int, str]] = {}
    expected_top = {root / candidate / "manifest.json" for candidate in CANDIDATES}
    for candidate in CANDIDATES:
        for year in contract.formal_years:
            for month in months_by_year[year]:
                expected_aggregate_manifests[root / candidate / f"year={year}" / f"month={month}" / "manifest.json"] = (
                    candidate,
                    year,
                    month,
                )
                for seed in contract.seeds:
                    expected_tree_manifests[
                        root
                        / candidate
                        / "per_seed"
                        / f"seed={seed}"
                        / f"year={year}"
                        / f"month={month}"
                        / "manifest.json"
                    ] = (candidate, year, seed, month)
    expected_files = {
        *schedule_paths,
        *expected_top,
        *(path.parent / "formal_score.parquet" for path in expected_top),
        *expected_tree_manifests,
        *(path.parent / "score.parquet" for path in expected_tree_manifests),
        *(path.parent / "model.txt" for path in expected_tree_manifests),
        *expected_aggregate_manifests,
        *(path.parent / "score.parquet" for path in expected_aggregate_manifests),
    }
    _assert_exact_committed_files(
        root,
        expected_files,
        "SHORT result",
    )
    trees: dict[tuple[str, str, int], tuple[dict[str, Any], Path]] = {}
    for manifest_path, (candidate, year, seed, month) in expected_tree_manifests.items():
        input_ids = _input_manifest_ids(
            long_manifests,
            model_year=year,
            seed=seed,
            calendar_years=(year - 1, year),
        )
        manifest, _ = _validate_tree(
            manifest_path.parent,
            mode="huayuan_short_ensemble",
            candidate=candidate,
            target_year=year,
            target_month=month,
            seed=seed,
            expected_input_ids=input_ids,
            label_sha=label_sha,
            postprocess_sha=postprocess_sha,
            target_domain=target_domains[(year, seed)],
            expected_training=training_expectations["short"][(year, seed, candidate, month)],
        )
        trees[(candidate, month, seed)] = (manifest, manifest_path.parent)

    aggregate_scores: dict[tuple[str, str], Path] = {}
    for manifest_path, (candidate, _year, month) in expected_aggregate_manifests.items():
        manifest = _load_json(manifest_path)
        expected_keys = {
            "schema_version",
            "round",
            "mode",
            "candidate",
            "target_month",
            "seeds",
            "aggregation",
            "head_dims",
            "feature_dim",
            "label_manifest_sha256",
            "tree_manifest_sha256",
            "inputs_sha256",
            "score_sha256",
            "shape",
            "postprocess_code_sha256",
        }
        _assert_exact_keys(manifest, expected_keys, str(manifest_path))
        tree_ids = {str(seed): _canonical_json_sha256(trees[(candidate, month, seed)][0]) for seed in contract.seeds}
        month_inputs = {
            str(path): _sha256_file(path)
            for seed in contract.seeds
            for path in (
                trees[(candidate, month, seed)][1] / "score.parquet",
                trees[(candidate, month, seed)][1] / "manifest.json",
            )
        }
        _assert_fields(
            manifest,
            {
                "schema_version": 1,
                "round": "r4",
                "mode": "huayuan_short_ensemble",
                "candidate": candidate,
                "target_month": month,
                "seeds": list(contract.seeds),
                "aggregation": "arithmetic mean of five seed trees; no zscore",
                "head_dims": HEAD_DIMS,
                "feature_dim": _feature_dim(candidate),
                "label_manifest_sha256": label_sha,
                "tree_manifest_sha256": tree_ids,
                "inputs_sha256": month_inputs,
                "postprocess_code_sha256": postprocess_sha,
            },
            str(manifest_path),
        )
        score_path = manifest_path.parent / "score.parquet"
        if manifest.get("score_sha256") != _sha256_file(score_path):
            _fail(f"SHORT aggregate score SHA 漂移: {score_path}")
        aggregate = _read_score(
            score_path,
            expected_shape=manifest.get("shape"),
            month=month,
        )
        expected_mean = _strict_mean(
            [trees[(candidate, month, seed)][1] / "score.parquet" for seed in contract.seeds],
            f"SHORT/{candidate}/{month}",
        )
        _assert_frame_exact(aggregate, expected_mean, f"SHORT/{candidate}/{month}")
        aggregate_scores[(candidate, month)] = score_path

    formal_meta: dict[str, dict[str, Any]] = {}
    for candidate in CANDIDATES:
        manifest_path = root / candidate / "manifest.json"
        manifest = _load_json(manifest_path)
        expected_keys = {
            "schema_version",
            "round",
            "mode",
            "candidate",
            "years",
            "months",
            "seeds",
            "aggregation",
            "path_order",
            "head_dims",
            "feature_dim",
            "label_manifest_sha256",
            "formal_boundary",
            "inputs_sha256",
            "formal_score_sha256",
            "shape",
            "postprocess_code_sha256",
        }
        _assert_exact_keys(manifest, expected_keys, str(manifest_path))
        inputs = {
            str(path): _sha256_file(path)
            for month in months
            for seed in contract.seeds
            for path in (
                trees[(candidate, month, seed)][1] / "score.parquet",
                trees[(candidate, month, seed)][1] / "manifest.json",
            )
        }
        _assert_fields(
            manifest,
            {
                "schema_version": 1,
                "round": "r4",
                "mode": "huayuan_short_ensemble",
                "candidate": candidate,
                "years": list(contract.formal_years),
                "months": list(months),
                "seeds": list(contract.seeds),
                "aggregation": (
                    "independent monthly SHORT trees; arithmetic mean of five "
                    "seed predictions; no LONG/SHORT mixing; no zscore"
                ),
                "path_order": list(HUAYUAN_PATH_ORDER),
                "head_dims": HEAD_DIMS,
                "feature_dim": _feature_dim(candidate),
                "label_manifest_sha256": label_sha,
                "formal_boundary": "2018 onward",
                "inputs_sha256": inputs,
                "postprocess_code_sha256": postprocess_sha,
            },
            str(manifest_path),
        )
        formal_path = root / candidate / "formal_score.parquet"
        if manifest.get("formal_score_sha256") != _sha256_file(formal_path):
            _fail(f"SHORT formal SHA 漂移: {formal_path}")
        formal = _read_score(
            formal_path,
            expected_shape=manifest.get("shape"),
            years=contract.formal_years,
        )
        if tuple(sorted(set(formal.index.to_period("M").astype(str)))) != tuple(months):
            _fail(f"SHORT formal 月份集合漂移: {formal_path}")
        expected_formal = pd.concat(
            [_read_score(aggregate_scores[(candidate, month)]) for month in months]
        ).sort_index()
        _assert_frame_exact(formal, expected_formal, f"SHORT/{candidate}/formal")
        formal_meta[candidate] = {
            "path": str(formal_path),
            "sha256": manifest["formal_score_sha256"],
            "feature_dim": _feature_dim(candidate),
        }
    return {
        "months": len(months),
        "schedules": len(schedule_paths),
        "per_seed_tree": len(expected_tree_manifests),
        "month_aggregate": len(expected_aggregate_manifests),
        "formal": len(expected_top),
        "formals": formal_meta,
    }


def validate_r4_stage2(
    round_dir: str | Path,
    *,
    contract: GateContract = FORMAL_CONTRACT,
    launch_id: str | None = None,
    h20_exitcode_path: str | Path | None = None,
) -> dict[str, Any]:
    """完整执行 R4 Stage-2 只读门禁并返回确定性报告。"""
    round_path = Path(round_dir).resolve()
    if round_path.name != "r4":
        _fail(f"门禁只允许 R4 round directory: {round_path}")
    if launch_id is None:
        launch_path = round_path / "run_r4_postprocess_ecs.launch_id"
        try:
            launch_id = launch_path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise GateError(f"ECS launch marker 不可读: {launch_path} ({exc})") from exc
    if h20_exitcode_path is None:
        h20_exitcode_path = round_path / "run_r4_postprocess_h20.exitcode"
    launch = _validate_launch_identity(
        round_path,
        launch_id=launch_id,
        h20_exitcode_path=h20_exitcode_path,
    )
    stage1 = _validate_stage1(
        round_path,
        contract,
        launch_id=launch_id,
    )
    postprocess = round_path.parents[1] / "exploration" / "postprocess_r3.py"
    postprocess_sha = _sha256_file(postprocess)
    stage1_consolidation = _validate_stage1_consolidation(
        round_path,
        contract,
        postprocess_sha,
    )
    label_reference, label_sha, label_domain = _validate_label_reference(
        round_path,
        postprocess_sha,
    )
    long_chunks, target_count, target_domains, serving_domains = _validate_long_chunks(
        round_path,
        contract,
        postprocess_sha,
    )
    serving_pair_count = _validate_serving_against_target_long(
        round_path,
        contract,
        serving_domains,
    )
    training_expectations = _build_training_expectations(
        round_path,
        contract,
        label_domain,
    )
    result_root = round_path / "results" / "stage2_huayuan"
    if not result_root.is_dir():
        _fail(f"R4 Stage-2 result root 不存在: {result_root}")
    actual_result_dirs = {path for path in result_root.iterdir() if path.is_dir()}
    expected_result_dirs = _expected_result_dirs(result_root)
    if actual_result_dirs != expected_result_dirs:
        _fail(
            "R4 Stage-2 mode exact-set 失败（server_single_tree/混合/额外目录均禁止）: "
            f"actual={sorted(path.name for path in actual_result_dirs)} "
            f"expected={sorted(path.name for path in expected_result_dirs)}"
        )
    unexpected_top_files = {
        path
        for path in result_root.iterdir()
        if path.is_file() and not _is_transient_file(path.relative_to(result_root))
    }
    if unexpected_top_files:
        _fail(f"R4 Stage-2 result root 含未提交顶层文件: {sorted(str(path) for path in unexpected_top_files)}")
    long_result = _validate_long_results(
        result_root,
        contract,
        long_chunks,
        target_domains,
        training_expectations,
        label_sha,
        postprocess_sha,
    )
    short_result = _validate_short_results(
        result_root,
        contract,
        long_chunks,
        target_domains,
        training_expectations,
        label_sha,
        postprocess_sha,
    )
    expected_top_formals = {
        result_root / mode / candidate / "formal_score.parquet" for mode in MODES for candidate in CANDIDATES
    }
    _assert_exact_paths(
        result_root.rglob("formal*_score.parquet"),
        expected_top_formals,
        "Stage-2 top-level formal score",
    )

    month_count = int(short_result["months"])
    expected_short_per_seed = len(CANDIDATES) * len(contract.seeds) * month_count
    expected_short_aggregate = 4 * month_count
    exact_counts = {
        "stage1_consolidated_seed_scores": len(PATHS) * len(contract.seeds),
        "stage1_path_ensembles": len(PATHS),
        "stage1_consolidation_manifests": 1,
        "stage1_serving_pairs_revalidated": contract.stage1_checkpoint_count,
        "long_raw_chunk_manifests": contract.long_raw_count,
        "long_target_year_manifests": contract.long_target_count,
        "long_per_seed_tree_manifests": contract.long_tree_count,
        "long_year_aggregate_manifests": contract.long_aggregate_count,
        "long_formals": 4,
        "short_schedules": contract.short_schedule_count,
        "short_months": month_count,
        "short_per_seed_tree_manifests": expected_short_per_seed,
        "short_month_aggregate_manifests": expected_short_aggregate,
        "short_formals": 4,
        "top_level_candidate_manifests": 8,
        "top_level_formal_scores": 8,
    }
    actual_counts = {
        "stage1_consolidated_seed_scores": stage1_consolidation["seed_score"],
        "stage1_path_ensembles": stage1_consolidation["path_ensemble"],
        "stage1_consolidation_manifests": stage1_consolidation["manifest"],
        "stage1_serving_pairs_revalidated": serving_pair_count,
        "long_raw_chunk_manifests": len(long_chunks),
        "long_target_year_manifests": target_count,
        "long_per_seed_tree_manifests": long_result["per_seed_tree"],
        "long_year_aggregate_manifests": long_result["year_aggregate"],
        "long_formals": long_result["formal"],
        "short_schedules": short_result["schedules"],
        "short_months": month_count,
        "short_per_seed_tree_manifests": short_result["per_seed_tree"],
        "short_month_aggregate_manifests": short_result["month_aggregate"],
        "short_formals": short_result["formal"],
        "top_level_candidate_manifests": (long_result["formal"] + short_result["formal"]),
        "top_level_formal_scores": (len(long_result["formals"]) + len(short_result["formals"])),
    }
    if actual_counts != exact_counts:
        _fail(f"R4 Stage-2 最终计数漂移: {actual_counts} != {exact_counts}")

    formal_candidates = [
        {
            "mode": mode,
            "candidate": "combined",
            **(
                short_result["formals"]["combined"]
                if mode == "huayuan_short_ensemble"
                else long_result["formals"]["combined"]
            ),
        }
        for mode in MODES
    ]
    diagnostics = [
        {
            "mode": mode,
            "candidate": candidate,
            **(
                short_result["formals"][candidate]
                if mode == "huayuan_short_ensemble"
                else long_result["formals"][candidate]
            ),
        }
        for mode in MODES
        for candidate in HUAYUAN_PATH_ORDER
    ]
    return {
        "schema": "aqh.abcm.r4.stage2_gate.v3",
        "status": "PASS",
        "round": "r4",
        "launch": launch,
        "contract_v3": {
            "calendar_horizon_cutoffs": {
                str(year): str(cutoff) for year, cutoff in R4_CALENDAR_HORIZON_CUTOFFS.items()
            },
            "target_domain": "声明水平截断后的三路公共轴 (dates/symbols/day_base 逐位等)",
            "serving_binding": "各路原始轴逐位对拍 raw LONG",
        },
        "stage1": stage1,
        "stage1_consolidation": stage1_consolidation,
        "label_reference": {
            "path": str(round_path / "cache" / "postprocess_r4" / "labels" / "knn240_fwd10" / "manifest.json"),
            "manifest_sha256": label_sha,
            "source_round": "r3",
            "reuse_policy": "read-only",
        },
        "counts": actual_counts,
        "head_contract": {
            "combined_feature_dim": 48,
            "per_path_feature_dim": 16,
            "seeds": list(contract.seeds),
            "formal_years": list(contract.formal_years),
        },
        "formal_candidates": formal_candidates,
        "diagnostic_formals": diagnostics,
        "prohibitions": {
            "server_single_tree": "absent",
            "long_short_mixing": "absent",
            "post_aggregation_zscore": "absent",
        },
        "postprocess_code_sha256": postprocess_sha,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    begin = sub.add_parser("begin")
    begin.add_argument("--round-dir", required=True)
    begin.add_argument("--output", required=True)
    begin.add_argument("--launch-id", required=True)
    begin.add_argument("--h20-exitcode", required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("--round-dir", required=True)
    verify.add_argument(
        "--output",
        default=None,
        help="可选：仅把最终 PASS 报告原子写入此路径；不修改受检产物",
    )
    verify.add_argument("--launch-id", required=True)
    verify.add_argument("--h20-exitcode", required=True)
    return parser


def _assert_gate_output_path(round_dir: Path, output: Path) -> Path:
    expected = (round_dir / "results" / "stage2_gate.json").resolve()
    actual = output.resolve()
    if actual != expected:
        _fail(f"Stage-2 gate output 非 canonical path: {actual} != {expected}")
    return actual


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    round_dir = Path(args.round_dir).resolve()
    if round_dir.name != "r4":
        _fail(f"门禁只允许 R4 round directory: {round_dir}")
    if args.command == "begin":
        launch = _validate_launch_identity(
            round_dir,
            launch_id=args.launch_id,
            h20_exitcode_path=args.h20_exitcode,
        )
        output = _assert_gate_output_path(round_dir, Path(args.output))
        result = {
            "schema": "aqh.abcm.r4.stage2_gate.v3",
            "status": "RUNNING",
            "round": "r4",
            "launch": launch,
        }
        _atomic_json(output, result)
    elif args.command == "verify":
        result = validate_r4_stage2(
            round_dir,
            launch_id=args.launch_id,
            h20_exitcode_path=args.h20_exitcode,
        )
        if args.output:
            output = _assert_gate_output_path(round_dir, Path(args.output))
            _atomic_json(output, result)
    else:  # pragma: no cover - argparse 已约束
        raise AssertionError(args.command)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
